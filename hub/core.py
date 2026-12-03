"""The hub's brain: owns state, the active mode, input routing and pushing to glasses + web."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Coroutine

from aiohttp import web

from . import health
from .espnow_core import Tally, parse_line
from .modes import MODE_CLASSES
from .modes.base import Mode
from .modes.menu import MenuMode
from .store import Store
from .util import CORNER_MAX_CHARS, MAX_CHARS, mask_name

NOTICE_SECONDS = 6.0


@dataclass
class Notice:
    mode_id: str
    until: float


class Core:
    log = logging.getLogger("hub")

    def __init__(self, data_dir: Path, sim: bool = False, ble_enabled: bool = True,
                 serial_enabled: bool = True) -> None:
        self.sim = sim
        self.store = Store(data_dir)
        self.urls: list[str] = []

        # connections
        self.glasses: set[web.WebSocketResponse] = set()
        self.web: set[web.WebSocketResponse] = set()
        self.seq = self.sent_seq = self.acked_seq = 0
        self.sent_at = self.acked_at = 0.0
        self._last_sent: tuple[str, str] | None = None

        # transports (set by transports/*.py)
        self.ble_enabled = ble_enabled
        self.ble_state = "off" if not ble_enabled else "starting"
        self.ble_error: str | None = None
        self.ble_seen: list[dict] = []  # devices from the last scan: name, address, rssi, match
        self.led_writer = None  # async callable(int) while the clicker is connected
        self.last_gesture_at: float | None = None
        self.serial_enabled = serial_enabled
        self.serial_state = "off" if not serial_enabled else "starting"
        self.serial_port: str | None = None
        self.serial_error: str | None = None
        self.tally = Tally()

        # screen state
        self.override: str | None = None  # text from POST /say, until the next input
        self.notice: Notice | None = None
        self.menu_open = False
        self.last_input = "-"

        # health
        self.alerts: dict[str, str] = {}
        self.seen_ok: set[str] = set()
        self.last_preflight: dict | None = None

        self.modes: dict[str, Mode] = {cls.id: cls(self) for cls in MODE_CLASSES}
        saved = self.store.get("last_mode")
        self.active_id = saved if saved in self.modes else MODE_CLASSES[0].id
        self.menu = MenuMode(self)
        self._tasks: set[asyncio.Task] = set()

    # ---- helpers -----------------------------------------------------------------
    @property
    def mode(self) -> Mode:
        return self.modes[self.active_id]

    def spawn(self, coro: Coroutine[Any, Any, Any]) -> None:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)

        def done(t: asyncio.Task) -> None:
            self._tasks.discard(t)
            if not t.cancelled() and t.exception():
                self.log.warning("background task failed: %r", t.exception())

        task.add_done_callback(done)

    def set_ble(self, state: str, error: str | None = None) -> None:
        self.ble_state, self.ble_error = state, error

    def set_serial(self, state: str, port: str | None = None, error: str | None = None) -> None:
        self.serial_state, self.serial_error = state, error
        if port is not None or state in ("searching", "error"):
            self.serial_port = port

    # ---- screen ------------------------------------------------------------------
    def screen(self) -> tuple[str, str]:
        now = time.monotonic()
        if self.menu_open:
            text, legend = self.menu.render(), self.menu.legend()
        else:
            legend = self.mode.legend()
            if self.override is not None:
                text = self.override
            elif self.notice and now < self.notice.until and self.notice.mode_id in self.modes:
                m = self.modes[self.notice.mode_id]
                text = health.notice_text(m, health.mode_items(self, m))
            else:
                text = self.mode.render()
        if self.alerts:
            legend = "\n".join(["! " + "; ".join(self.alerts.values()), *legend.split("\n")])
            legend = "\n".join(legend.split("\n")[:4])
        return text[:MAX_CHARS], legend[:CORNER_MAX_CHARS]

    def message(self, seq: int) -> str:
        text, corner = self.screen()
        return json.dumps({"type": "text", "text": text, "corner": corner, "seq": seq})

    async def push(self, force: bool = False) -> None:
        """Send the screen to the glasses (only when it changed) and the state to every web page."""
        text, corner = self.screen()
        if self.glasses and (force or (text, corner) != self._last_sent):
            self.seq += 1
            self.sent_seq, self.sent_at = self.seq, time.monotonic()
            msg = self.message(self.seq)
            for ws in list(self.glasses):
                try:
                    await ws.send_str(msg)
                except ConnectionError:
                    self.glasses.discard(ws)
        self._last_sent = (text, corner)
        if self.web:
            snap = json.dumps(self.snapshot())
            for ws in list(self.web):
                try:
                    await ws.send_str(snap)
                except ConnectionError:
                    self.web.discard(ws)

    async def send_screen_to(self, ws: web.WebSocketResponse) -> None:
        self.seq += 1
        self.sent_seq, self.sent_at = self.seq, time.monotonic()
        await ws.send_str(self.message(self.seq))

    def on_ack(self, seq: int) -> None:
        self.acked_seq = max(self.acked_seq, seq)
        self.acked_at = time.monotonic()

    async def probe_display(self, timeout: float = 3.0) -> bool:
        """Show a test text and wait for the glasses app to confirm it was written."""
        self.override = "Preflight check\n\nIf you can read this,\nthe glasses display works."
        await self.push(force=True)
        seq, ok = self.sent_seq, False
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.acked_seq >= seq:
                ok = True
                break
            await asyncio.sleep(0.1)
        self.override = None
        await self.push(force=True)
        return ok

    # ---- modes ----------------------------------------------------------------------
    async def set_mode(self, mode_id: str) -> bool:
        if mode_id not in self.modes:
            return False
        self.active_id = mode_id
        self.menu_open = False
        self.override = None
        self.notice = Notice(mode_id, time.monotonic() + NOTICE_SECONDS)
        self.store.set("last_mode", mode_id)
        await self.mode.on_enter()
        items = health.mode_items(self, self.mode)
        self.log.info("mode: %s", self.mode.title)
        for i in items:
            self.log.info("  [%s] %s: %s", i["state"], i["label"], i["detail"])
            if i["state"] in ("warn", "fail"):
                self.log.info("        -> %s", i["hint"])
        health.update_alerts(self)
        await self.push(force=True)
        return True

    async def show_notice(self) -> None:
        self.notice = Notice(self.active_id, time.monotonic() + NOTICE_SECONDS)
        await self.push(force=True)

    async def open_menu(self, open_: bool = True) -> None:
        if open_:
            self.menu.open()
        self.menu_open = open_
        await self.push(force=True)

    # ---- input ----------------------------------------------------------------------
    def _touch(self) -> None:
        self.override = None
        self.notice = None

    async def on_gesture(self, mask: int, kind: int) -> None:
        """A clicker gesture: `mask` is the pressed buttons, kind 1 = short, 2 = long."""
        long = kind == 2
        buttons = mask_name(mask)
        name = f"{buttons}{' long' if long else ''}"
        self.last_gesture_at = time.monotonic()
        self._touch()
        if buttons == "red+white" and long:  # reserved: open/close the mode menu
            await self.open_menu(not self.menu_open)
            self.last_input = name
            return await self.push()
        handled = True
        if self.menu_open:
            if buttons == "yellow" and not long:
                self.menu.move(-1)
            elif buttons == "white" and not long:
                self.menu.move(1)
            elif buttons == "red" and not long:
                await self.set_mode(self.menu.selected())
            elif buttons == "red" and long:
                self.menu_open = False
            else:
                handled = False
        else:
            handled = await self.mode.on_gesture(buttons, long)
        self.log.info("gesture %s%s", name, "" if handled else " (unused)")
        self.last_input = name + ("" if handled else " (unused)")
        await self.push()

    async def on_key(self, key: str) -> None:
        """A glasses input: tap / up / down (double-tap exits the glasses app by itself)."""
        self._touch()
        if self.menu_open:
            if key == "up":
                self.menu.move(-1)
            elif key == "down":
                self.menu.move(1)
            elif key == "tap":
                await self.set_mode(self.menu.selected())
        else:
            await self.mode.on_key(key)
        self.log.info("glasses %s", key)
        self.last_input = f"glasses {key}"
        await self.push()

    # ---- ESP-NOW (called on the event loop thread) --------------------------------
    def handle_espnow_line(self, line: str) -> None:
        ev = parse_line(line)
        if ev is None:
            return
        now = time.monotonic()
        msg = self.tally.apply(ev, now)
        if ev["type"] == "press" and self.tally.last_result not in (None, "dup"):
            for mode in self.modes.values():
                mode.on_remote_press(ev["mac"], now)
        if msg:
            self.log.info("espnow: %s", msg)
        if ev["type"] in ("press", "pairing", "error") or msg:
            self.spawn(self.push())

    # ---- remote names (a teacher can call R3 "Anna") ------------------------------------
    def remote_names(self) -> dict[str, str]:
        return dict(self.store.get("remote_names", {}) or {})

    def remote_name(self, mac: str) -> str:
        name = self.remote_names().get(mac)
        if name:
            return name
        r = self.tally.remotes.get(mac)
        return r.label if r else mac[-5:]

    def set_remote_name(self, mac: str, name: str) -> None:
        names = self.remote_names()
        if name.strip():
            names[mac] = name.strip()[:20]
        else:
            names.pop(mac, None)
        self.store.set("remote_names", names)

    # ---- snapshot for the web page ----------------------------------------------
    def snapshot(self) -> dict[str, Any]:
        text, corner = self.screen()
        modes = []
        for m in self.modes.values():
            items = health.mode_items(self, m)
            modes.append({"id": m.id, "title": m.title, "summary": m.summary, "items": items,
                          "status": health.mode_summary(items)})
        return {
            "mode": self.active_id,
            "menu_open": self.menu_open,
            "screen": {"text": text, "corner": corner},
            "modes": modes,
            "alerts": list(self.alerts.values()),
            "last_input": self.last_input,
            "override": self.override is not None,
            "glasses": len(self.glasses),
            "web": len(self.web),
            "ble": {"enabled": self.ble_enabled, "state": self.ble_state, "error": self.ble_error,
                    "seen": self.ble_seen},
            "serial": {"enabled": self.serial_enabled, "state": self.serial_state,
                       "port": self.serial_port, "error": self.serial_error},
            "urls": self.urls,
            "sim": self.sim,
            "preflight": self.last_preflight,
            "data": {m.id: m.snapshot() for m in self.modes.values()},
        }

    async def ticker(self) -> None:
        """Once a second: timers tick, notices expire, the web page gets fresh health."""
        while True:
            await asyncio.sleep(1)
            try:
                await self.push()
            except Exception:  # noqa: BLE001 - never let the ticker die
                self.log.exception("ticker error")
