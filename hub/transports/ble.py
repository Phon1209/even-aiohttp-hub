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
    while True:
        core.set_ble("scanning")
        try:
            device = await BleakScanner.find_device_by_filter(
                lambda d, ad: d.name == DEVICE_NAME
                or ad.local_name == DEVICE_NAME
                or SERVICE_UUID in [u.lower() for u in ad.service_uuids],
                timeout=10.0,
            )
        except Exception as e:  # noqa: BLE001 - no adapter, Bluetooth off, BlueZ down...
            msg = f"{e} | {bluetooth_hint()}"
            core.set_ble("error", msg)
            if msg != reported:
                log.warning("Bluetooth problem: %s", msg)
                reported = msg
            await asyncio.sleep(5)
            continue
        reported = ""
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
