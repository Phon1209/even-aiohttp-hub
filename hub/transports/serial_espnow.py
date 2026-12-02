"""ESP-NOW receiver over USB serial (espnow-demo/PROTOCOL.md): a reader thread feeds the core.

Port choice works on Windows (COMx) and Linux (/dev/ttyACM*, /dev/ttyUSB*):
  --serial PORT   use exactly that port
  --serial auto   (default) probe candidate ports and keep the one that sends the receiver's
                  'R <mac> <channel>' heartbeat. The clicker's ESP32-S3 also shows up as a serial
                  port, so probing (not just the USB id) is what tells them apart.
Opening a port never toggles DTR/RTS, so probing does not reset ESP32 boards.
"""

from __future__ import annotations

import asyncio
import logging
import random
import threading
import time

from ..core import Core
from ..espnow_core import fake_lines
from ..util import IS_WINDOWS, serial_permission_hint

log = logging.getLogger("hub.serial")

PROBE_SECONDS = 7.0  # the receiver sends a heartbeat every 5 s


def candidate_ports(remembered: str | None) -> list[str]:
    from serial.tools import list_ports

    ports = [p for p in list_ports.comports() if not (IS_WINDOWS and p.device.upper() == "COM1")]
    usb = [p for p in ports if p.vid is not None]  # real USB serial devices only (drops /dev/ttyS*)
    pool = usb or ports

    def rank(p) -> tuple[int, int]:
        return (p.device != remembered, 0 if p.vid == 0x303A else 1 if p.vid in (0x1A86, 0x10C4) else 2)

    return [p.device for p in sorted(pool, key=rank)]


def _open(dev: str):
    import serial

    ser = serial.Serial()
    ser.port, ser.baudrate, ser.timeout = dev, 115200, 1
    ser.dtr = ser.rts = False  # set before open(): do not reset the board
    ser.open()
    return ser


def _reader(core: Core, loop: asyncio.AbstractEventLoop, stop: threading.Event, port_arg: str) -> None:
    import serial

    def state(*a, **kw) -> None:
        loop.call_soon_threadsafe(lambda: core.set_serial(*a, **kw))

    def feed(line: str) -> None:
        loop.call_soon_threadsafe(core.handle_espnow_line, line)

    fixed = port_arg not in ("auto", "")
    reported = ""
    while not stop.is_set():
        remembered = core.store.get("serial_port")
        try:
            candidates = [port_arg] if fixed else candidate_ports(remembered)
        except Exception as e:  # noqa: BLE001
            candidates, err = [], str(e)
        else:
            err = ""
        if not candidates:
            msg = err or "no USB serial port found: plug in the receiver"
            state("searching", None, msg)
            if msg != reported:
                log.warning(msg)
                reported = msg
            stop.wait(2)
            continue

        for dev in candidates:
            if stop.is_set():
                return
            try:
                ser = _open(dev)
            except (serial.SerialException, OSError) as e:
                denied = "ermission" in str(e) or getattr(e, "errno", None) == 13
                msg = f"{dev}: {e}" + (f" | {serial_permission_hint()}" if denied else "")
                state("error", dev, msg)
                if msg != reported:
                    log.warning(msg)
                    reported = msg
                continue

            with ser:
                state("probing" if not fixed else "open", dev, None)
                deadline = time.monotonic() + PROBE_SECONDS
                got = fixed
                try:
                    while not stop.is_set():
                        raw = ser.readline()
                        line = raw.decode(errors="replace").strip() if raw else ""
                        if line.startswith("R "):
                            if not got:
                                got = True
                                log.info("receiver found on %s", dev)
                                loop.call_soon_threadsafe(core.store.set, "serial_port", dev)
                            state("open", dev, None)
                        if got and line:
                            feed(line)
                        elif not got and time.monotonic() > deadline:
                            log.info("%s is not the ESP-NOW receiver (no heartbeat)", dev)
                            break
                except (serial.SerialException, OSError) as e:
                    msg = f"{dev}: connection lost ({e})"
                    state("error", dev, msg)
                    log.warning(msg)
                    reported = msg
                    break  # re-scan from the top
            if got:
                break  # was connected: unplugged or stopped, so go back to scanning
        else:
            # nothing answered on any candidate port
            state("searching", None, "no port is sending the receiver's heartbeat")
            stop.wait(3)
            continue
        stop.wait(1)


async def serial_loop(core: Core, port_arg: str = "auto") -> None:
    try:
        import serial  # noqa: F401
    except ImportError:
        core.set_serial("error", None, "pyserial is not installed (pip install pyserial)")
        log.error("pyserial is not installed")
        return
    loop = asyncio.get_running_loop()
    stop = threading.Event()
    thread = threading.Thread(target=_reader, args=(core, loop, stop, port_arg), daemon=True, name="espnow-serial")
    thread.start()
    try:
        await asyncio.Event().wait()
    finally:
        stop.set()


async def fake_loop(core: Core) -> None:
    """--sim: replay made-up receiver lines forever (heartbeat every 5 s, a press every ~2 s)."""
    core.set_serial("open", "fake", None)
    macs = ["aa:00:00:00:00:01", "aa:00:00:00:00:02", "aa:00:00:00:00:03"]
    counters = {m: 0 for m in macs}
    for line in fake_lines():
        core.handle_espnow_line(line)
        await asyncio.sleep(0.05)
    for m in macs:  # continue the counters after the scripted burst
        counters[m] = 100
    last_ready = 0.0
    while True:
        if time.monotonic() - last_ready > 5:
            core.handle_espnow_line("R 40:4c:ca:00:00:00 1")
            last_ready = time.monotonic()
        m = random.choice(macs)
        counters[m] += 1
        core.handle_espnow_line(f"P {m} 9 {counters[m]} {random.choice([1, 2, 4])} 1 100 -55")
        await asyncio.sleep(random.uniform(1.5, 3.0))
