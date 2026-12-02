"""Entry point:  python -m hub [options]   (normally started through run.py)."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

from aiohttp import web

from . import health
from .core import Core
from .server import make_app
from .transports.ble import ble_loop
from .transports.serial_espnow import fake_loop, serial_loop
from .util import lan_addresses

log = logging.getLogger("hub")
DEFAULT_DATA = Path(os.environ.get("G2HUB_DATA", Path(__file__).resolve().parent.parent / "data"))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="hub", description=__doc__)
    p.add_argument("--port", type=int, default=8790, help="HTTP + WebSocket port (default 8790)")
    p.add_argument("--host", default="0.0.0.0", help="address to listen on (default all interfaces)")
    p.add_argument("--mode", help="start in this mode (agenda, tally, raise, checklist, notepad)")
    p.add_argument("--no-ble", action="store_true", help="do not look for the BLE clicker")
    p.add_argument("--serial", default="auto",
                   help="ESP-NOW receiver port: auto (default), none, fake, or a port like COM3 or /dev/ttyACM0")
    p.add_argument("--sim", action="store_true",
                   help="simulate the hardware: no BLE, fake ESP-NOW presses (use POST /gesture for the clicker)")
    p.add_argument("--data-dir", type=Path, default=DEFAULT_DATA, help="where checklist/notepad are saved")
    p.add_argument("--preflight", action="store_true",
                   help="check the equipment, print a PASS/WARN/FAIL table and exit (code 1 on FAIL)")
    p.add_argument("--preflight-wait", type=float, default=None,
                   help="seconds to let devices connect before the preflight (default 9, or 2 with --sim)")
    return p.parse_args(argv)


async def run(args: argparse.Namespace) -> int:
    serial_arg = "fake" if args.sim and args.serial == "auto" else args.serial
    core = Core(args.data_dir, sim=args.sim, ble_enabled=not (args.no_ble or args.sim),
                serial_enabled=serial_arg != "none")
    if args.mode:
        if args.mode not in core.modes:
            print(f"Unknown mode {args.mode!r}. Choose from: {', '.join(core.modes)}", file=sys.stderr)
            return 2
        core.active_id = args.mode

    runner = web.AppRunner(make_app(core))
    await runner.setup()
    try:
        await web.TCPSite(runner, args.host, args.port).start()
    except OSError as e:
        print(f"Cannot listen on port {args.port}: {e}. Is another hub still running?", file=sys.stderr)
        return 1
    core.urls = [f"http://{ip}:{args.port}" for ip in lan_addresses()] or [f"http://localhost:{args.port}"]
    log.info("hub listening on port %d", args.port)
    log.info("  web page:    %s", "  ".join(core.urls + [f"http://localhost:{args.port}"]))
    log.info("  glasses app: ws://<this machine>:%d  (the glasses app finds it by itself in dev mode)", args.port)

    tasks = [asyncio.create_task(core.ticker()), asyncio.create_task(health.watcher(core))]
    if core.ble_enabled:
        tasks.append(asyncio.create_task(ble_loop(core)))
    if core.serial_enabled:
        tasks.append(asyncio.create_task(fake_loop(core) if serial_arg == "fake" else serial_loop(core, serial_arg)))

    await core.set_mode(core.active_id)

    try:
        if args.preflight:
            wait = args.preflight_wait if args.preflight_wait is not None else (2.0 if args.sim else 9.0)
            print(f"Preflight: giving devices {wait:.0f}s to connect ...", flush=True)
            await asyncio.sleep(wait)
            result = await health.preflight(core, [args.mode] if args.mode else None)
            print(health.format_preflight(result))
            return 0 if result["ok"] else 1
        await asyncio.gather(*tasks)
    finally:
        for t in tasks:
            t.cancel()
        await runner.cleanup()
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)  # one line per request is noise
    try:
        return asyncio.run(run(parse_args(argv)))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
