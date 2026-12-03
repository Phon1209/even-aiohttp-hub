#!/usr/bin/env python3
"""Flash a device with its firmware (Windows, Fedora, Arch). Standard library only.

    python flash.py clicker              G2-Combo BLE clicker   (ESP32-S3, 3 buttons)
    python flash.py receiver             ESP-NOW receiver       (ESP32-C3 SuperMini, USB to the hub)
    python flash.py remote               ESP-NOW student remote (ESP32-C3 SuperMini, 3 buttons)

    python flash.py --list               show the serial ports found
    python flash.py remote --port COM7   choose the port (Linux: /dev/ttyACM0 or /dev/ttyUSB0)
    python flash.py remote --monitor     open the serial monitor after flashing (Ctrl+C to leave)
    python flash.py remote --compile-only    build without a board (checks the sketch)
    python flash.py clicker --native-usb     clicker flashed through the S3's native USB port

Plug in ONE board at a time, so the right port is picked automatically. Wiring: ../hardware/README.md.
First use installs the esp32 board package (about 1 GB, a few minutes) through arduino-cli.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
IS_WINDOWS = sys.platform.startswith("win")
ESP32_CORE = "esp32:esp32"
ESP32_CORE_VERSION = "3.3.12"  # the version the firmware was tested with
ESP32_INDEX_URL = "https://espressif.github.io/arduino-esp32/package_esp32_index.json"

DEVICES = {
    "clicker": {
        "title": "G2-Combo clicker (ESP32-S3)",
        "sketch": "g2_clicker",
        "fqbn": "esp32:esp32:esp32s3",
        "native_fqbn": "esp32:esp32:esp32s3:CDCOnBoot=cdc",
        "after": [
            "The onboard RGB LED blinks blue slowly while it advertises as 'G2-Combo'.",
            "Start the hub (run.py): the LED turns dim green when connected.",
            "Press a button: it flashes yellow / red / white (cyan for a combination).",
            "Use the board's UART/COM USB port. Only one computer can hold the clicker at a time.",
        ],
    },
    "receiver": {
        "title": "ESP-NOW receiver (ESP32-C3 SuperMini)",
        "sketch": "receiver",
        "fqbn": "esp32:esp32:esp32c3:CDCOnBoot=cdc",
        "after": [
            "Leave it plugged into the laptop that runs the hub: it writes 'R <mac> 1' every 5 s.",
            "Check with:  python flash.py receiver --monitor   (you should see R lines).",
            "No wiring is needed. Write its MAC on tape; the hub prints it as 'receiver ready'.",
        ],
    },
    "remote": {
        "title": "ESP-NOW student remote (ESP32-C3 SuperMini)",
        "sketch": "remote",
        "fqbn": "esp32:esp32:esp32c3:CDCOnBoot=cdc",
        "after": [
            "Power it from USB or a power bank. The blue LED blinks slowly (1 s) while it looks for the receiver.",
            "Once paired the LED is off; a press blinks once (delivered) or three times (not delivered).",
            "It remembers the receiver. Flash each remote separately and label it with tape.",
            "Button A is the board's BOOT button: do not hold it while plugging in or resetting.",
        ],
    },
}

DOWNLOAD_MODE_HINT = (
    "If the upload fails with 'Failed to connect' or 'No serial data received', put the chip in download mode: "
    "hold BOOT, tap RESET (RST/EN), release BOOT, then run this again. Afterwards tap RESET once."
)


def die(msg: str, code: int = 1) -> None:
    print(f"\nERROR: {msg}", file=sys.stderr)
    sys.exit(code)


# ---- arduino-cli ---------------------------------------------------------------------------------
def find_cli() -> str:
    candidates = [os.environ.get("ARDUINO_CLI", ""), shutil.which("arduino-cli") or ""]
    if IS_WINDOWS:
        local = os.environ.get("LOCALAPPDATA", "")
        candidates.append(str(Path(local) / "Programs/Arduino IDE/resources/app/lib/backend/resources/arduino-cli.exe"))
    else:
        home = Path.home()
        candidates += [str(home / ".local/bin/arduino-cli"), str(home / "bin/arduino-cli"), "/usr/local/bin/arduino-cli"]
    for c in candidates:
        if c and Path(c).is_file():
            return c
    if IS_WINDOWS:
        how = "Install the Arduino IDE 2 (it includes arduino-cli), or: winget install ArduinoSA.CLI"
    else:
        how = ("Arch:    sudo pacman -S arduino-cli\n"
               "  Fedora:  curl -fsSL https://raw.githubusercontent.com/arduino/arduino-cli/master/install.sh "
               "| BINDIR=~/.local/bin sh\n"
               "  (then make sure ~/.local/bin is on your PATH, or set ARDUINO_CLI=/path/to/arduino-cli)")
    die(f"arduino-cli not found.\n  {how}")
    return ""


def run(cmd: list[str], check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=check, text=True, capture_output=capture)


def ensure_core(cli: str, allow_install: bool) -> None:
    out = run([cli, "core", "list"], check=False, capture=True).stdout
    if any(line.startswith(ESP32_CORE) for line in out.splitlines()):
        return
    if not allow_install:
        die(f"The {ESP32_CORE} board package is not installed (run without --no-install to install it).")
    print(f"Installing the {ESP32_CORE} board package {ESP32_CORE_VERSION} (one time, several minutes) ...", flush=True)
    run([cli, "config", "init"], check=False, capture=True)  # fails harmlessly if a config already exists
    run([cli, "config", "add", "board_manager.additional_urls", ESP32_INDEX_URL], check=False, capture=True)
    run([cli, "core", "update-index"])
    run([cli, "core", "install", f"{ESP32_CORE}@{ESP32_CORE_VERSION}"])


# ---- ports ----------------------------------------------------------------------------------------
def serial_ports(cli: str) -> list[dict]:
    """Serial ports arduino-cli sees, USB ones first. Handles old and new JSON layouts."""
    res = run([cli, "board", "list", "--format", "json"], check=False, capture=True)
    try:
        data = json.loads(res.stdout or "[]")
    except ValueError:
        return []
    entries = data.get("detected_ports", []) if isinstance(data, dict) else data
    ports = []
    for e in entries:
        p = e.get("port", e)
        if p.get("protocol") != "serial":
            continue
        addr = p.get("address", "")
        if addr.upper() == "COM1" or addr.startswith("/dev/ttyS"):
            continue  # built-in ports, never a board
        props = p.get("properties", {}) or {}
        ports.append({"address": addr, "vid": props.get("vid", ""), "pid": props.get("pid", ""),
                      "label": p.get("protocol_label", ""), "usb": bool(props.get("vid"))})
    return sorted(ports, key=lambda p: not p["usb"])


def print_ports(ports: list[dict]) -> None:
    if not ports:
        print("  (no serial ports found)")
    for p in ports:
        ids = f"  USB {p['vid']}:{p['pid']}" if p["usb"] else ""
        print(f"  {p['address']}{ids}")


def pick_port(cli: str, wanted: str | None) -> str:
    if wanted:
        return wanted
    ports = serial_ports(cli)
    if len(ports) == 1:
        return ports[0]["address"]
    if not ports:
        hint = ("Plug in the board with a USB DATA cable (charge-only cables show no port). "
                "On the S3 clicker use the UART/COM port.")
        if not IS_WINDOWS:
            hint += " Linux: if it appears and vanishes at once, brltty may grab it (Arch: sudo pacman -R brltty)."
        die("No serial port found.\n  " + hint)
    print("More than one serial port found:")
    print_ports(ports)
    die("Unplug the other boards (one at a time keeps the right port), or pass --port.")
    return ""


def check_port_access(port: str) -> None:
    """On Linux, opening a port needs the dialout (Fedora) or uucp (Arch) group."""
    if IS_WINDOWS or not port.startswith("/dev/"):
        return
    if Path(port).exists() and not os.access(port, os.R_OK | os.W_OK):
        die(f"No permission to use {port}. Add yourself to the serial group, then log out and in:\n"
            "  Fedora: sudo usermod -aG dialout $USER\n  Arch:   sudo usermod -aG uucp $USER")


# ---- main -------------------------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("device", nargs="?", choices=sorted(DEVICES), help="what to flash")
    ap.add_argument("--port", help="serial port (default: the only one found)")
    ap.add_argument("--list", action="store_true", help="list serial ports and exit")
    ap.add_argument("--monitor", action="store_true", help="open the serial monitor after flashing")
    ap.add_argument("--compile-only", action="store_true", help="build only, no board needed")
    ap.add_argument("--native-usb", action="store_true", help="clicker: flash via the S3's native USB port")
    ap.add_argument("--fqbn", help="override the board type (advanced)")
    ap.add_argument("--no-install", action="store_true", help="do not install the esp32 board package")
    args = ap.parse_args()

    cli = find_cli()
    if args.list:
        print_ports(serial_ports(cli))
        return 0
    if not args.device:
        ap.error("say what to flash: clicker, receiver or remote")

    dev = DEVICES[args.device]
    sketch = HERE / dev["sketch"]
    fqbn = args.fqbn or (dev.get("native_fqbn") if args.native_usb and dev.get("native_fqbn") else dev["fqbn"])
    print(f"== {dev['title']}\n   sketch {sketch.name}, board {fqbn}", flush=True)

    ensure_core(cli, not args.no_install)

    if args.compile_only:
        return run([cli, "compile", "--fqbn", fqbn, str(sketch)], check=False).returncode

    port = pick_port(cli, args.port)
    check_port_access(port)
    print(f"   port {port}\n", flush=True)
    code = run([cli, "compile", "--upload", "-p", port, "--fqbn", fqbn, str(sketch)], check=False).returncode
    if code != 0:
        print(f"\nFlashing failed. {DOWNLOAD_MODE_HINT}", file=sys.stderr)
        return code

    print("\nDone. What to expect:")
    for line in dev["after"]:
        print(f"  - {line}")
    if args.monitor:
        print(f"\nSerial monitor on {port} (115200 baud). Ctrl+C to leave.\n", flush=True)
        try:
            run([cli, "monitor", "-p", port, "-c", "baudrate=115200"], check=False)
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
