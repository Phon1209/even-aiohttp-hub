"""Tally: live poll from the per-student ESP-NOW remotes (shared tally lives in core.tally)."""

from __future__ import annotations

import time

from ..health import Requirement
from ..util import MAX_CHARS
from .base import Mode

LEGEND = "\n".join(["White: list/summary", "Red hold: reset", "R+W hold: modes"])


class TallyMode(Mode):
    id = "tally"
    title = "Tally poll"
    summary = "Everyone answers A/B/C: live shared tally"
    requires = [Requirement("espnow_receiver"), Requirement("espnow_remotes"),
                Requirement("glasses", optional=True), Requirement("web", optional=True)]

    def __init__(self, core) -> None:
        super().__init__(core)
        self.view = 0  # 0 summary, 1 remote list

    def render(self) -> str:
        t = self.core.tally
        now = time.monotonic()
        rx = "ok" if t.last_ready and now - t.last_ready < 7 else "none"
        if self.view == 1:
            lines = [f"Remotes  rx {rx}"]
            rem = list(t.remotes.values())
            for r in rem[:5]:
                lines.append(f"{self.core.remote_name(r.mac)[:10]} {r.last_answer} ({r.presses}) {r.rssi}dBm")
            if len(rem) > 5:
                lines[-1] = f"+{len(rem) - 4} more"
            if not rem:
                lines.append("No remotes seen yet")
            return "\n".join(lines)[:MAX_CHARS]
        latest = t.latest()
        now_line = " | ".join(f"{a} {n}" for a, n in sorted(latest.items())) or "-"
        missed = sum(r.missed for r in t.remotes.values())
        answered = sum(1 for r in t.remotes.values() if r.presses)
        lines = [
            f"Tally poll  rx {rx}",
            f"Presses {t.total} | Remotes {answered}/{len(t.remotes)}",
            f"Now: {now_line}",
            f"Dup {t.duplicates} | Missed {missed}",
        ]
        last = max(t.remotes.values(), key=lambda r: r.last_seen, default=None)
        if last and last.presses:
            lines.append(f"Last: {self.core.remote_name(last.mac)[:10]} {last.last_answer}")
        return "\n".join(lines)[:MAX_CHARS]

    def legend(self) -> str:
        return LEGEND

    async def on_gesture(self, buttons: str, long: bool) -> bool:
        if buttons == "white" and not long:
            self.view ^= 1
        elif buttons == "red" and long:
            self.core.tally.reset()
        else:
            return False
        return True

    async def on_key(self, key: str) -> None:
        if key == "tap":
            self.view ^= 1

    def snapshot(self) -> dict:
        return {"view": self.view, "names": self.core.remote_names(), **self.core.tally.snapshot(time.monotonic())}
