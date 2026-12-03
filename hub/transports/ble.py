"""BLE central for the G2-Combo clicker (protocol v2, gatt-combo-demo/PROTOCOL.md).

bleak uses WinRT on Windows and BlueZ on Linux. Any BLE problem (no adapter, Bluetooth off,
BlueZ not running) is reported through core.ble_state / core.ble_error and retried; it never
stops the other modes.
"""

from __future__ import annotations

import asyncio
import logging

from ..core import Core
from ..util import bluetooth_hint

log = logging.getLogger("hub.ble")

DEVICE_NAME = "G2-Combo"
SCAN_SECONDS = 6.0
SERVICE_UUID = "6e0a0101-6b4a-4c1d-9f2a-0c1e2d3f4a5b"
GESTURE_UUID = "6e0a0102-6b4a-4c1d-9f2a-0c1e2d3f4a5b"
LED_UUID = "6e0a0103-6b4a-4c1d-9f2a-0c1e2d3f4a5b"


async def ble_loop(core: Core) -> None:
    try:
        from bleak import BleakClient, BleakScanner
    except ImportError:
        core.set_ble("unavailable", "bleak is not installed (pip install bleak)")
        log.error("bleak is not installed")
        return

    reported = ""
    last_signature: tuple = ()
    while True:
        core.set_ble("scanning")
        try:
            found = await BleakScanner.discover(timeout=SCAN_SECONDS, return_adv=True)
        except Exception as e:  # noqa: BLE001 - no adapter, Bluetooth off, BlueZ down...
            msg = f"{e} | {bluetooth_hint()}"
            core.set_ble("error", msg)
            if msg != reported:
                log.warning("Bluetooth problem: %s", msg)
                reported = msg
            await asyncio.sleep(5)
            continue
        reported = ""
        device, seen = None, []
        for dev, adv in found.values():
            name = adv.local_name or dev.name or ""
            match = name == DEVICE_NAME or SERVICE_UUID in [u.lower() for u in adv.service_uuids]
            if match and device is None:
                device = dev
            seen.append({"name": name, "address": dev.address, "rssi": adv.rssi, "match": match})
        seen.sort(key=lambda d: (not d["match"], not d["name"], -(d["rssi"] or -999)))
        core.ble_seen = seen[:40]
        signature = tuple(sorted(d["name"] or d["address"] for d in seen))
        if signature != last_signature:  # log only when the list of devices around us changes
            last_signature = signature
            named = ", ".join(f"{d['name']} ({d['rssi']} dBm)" for d in seen if d["name"]) or "none"
            log.info("scan: %d BLE devices, named: %s", len(seen), named)
            if device is None:
                log.info("scan: %s not found. Is the clicker powered, close, and running the G2-Combo firmware "
                         "(v1 advertises G2-Clicker)? Only one device can hold it at a time.", DEVICE_NAME)
        if device is None:
            continue

        disconnected = asyncio.Event()

        def on_notify(_char, data: bytearray) -> None:
            if len(data) >= 3:  # [mask_lo, mask_hi, kind]
                core.spawn(core.on_gesture(data[0] | data[1] << 8, data[2]))

        try:
            async with BleakClient(device, disconnected_callback=lambda _c: disconnected.set()) as client:
                core.set_ble(f"connected {device.address}")
                log.info("clicker connected: %s", device.address)
                await client.start_notify(GESTURE_UUID, on_notify)
                has_led = any(c.uuid.lower() == LED_UUID for s in client.services for c in s.characteristics)

                async def write_led(v: int) -> None:
                    await client.write_gatt_char(LED_UUID, bytes([v]), response=False)

                core.led_writer = write_led if has_led else None
                await core.push(force=True)
                await disconnected.wait()
        except Exception as e:  # noqa: BLE001 - keep retrying whatever the BLE stack throws
            log.warning("BLE error: %s", e)
        finally:
            core.led_writer = None
            core.set_ble("disconnected")
            log.info("clicker disconnected, scanning again")
            await asyncio.sleep(1)
