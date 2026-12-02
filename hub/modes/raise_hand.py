"""Hand raise: who pressed a remote, in the order the presses arrived at the hub.

Two behaviours in one mode (toggle with red):
  queue       everyone who pressed is listed in order, 1st on top; "next" calls the first one
  first only  a buzzer: the first press wins, later presses are ignored (counted as "late")

Presses are only collected while this mode is active. The order is the order of arrival at the
receiver; two presses within a few milliseconds of each other can swap (radio retries).
"""

from __future__ import annotations

from ..health import Requirement
from ..util import MAX_CHARS
from .base import Mode

SHOWN = 5  # queue lines on the glasses


class RaiseHandMode(Mode):
    id = "raise"
    title = "Hand raise"
    summary = "Who raised a hand, in order (or only the first click)"
    requires = [Requirement("espnow_receiver"), Requirement("espnow_remotes"),
                Requirement("glasses", optional=True), Requirement("web", optional=True)]

    def __init__(self, core) -> None:
        super().__init__(core)
        self.queue: list[dict] = []  # {"mac", "t"} in order of arrival
        self.first_only = False
        self.late = 0                # presses ignored in first-only mode

    # ---- data ------------------------------------------------------------------------------
    def on_remote_press(self, mac: str, now: float) -> None:
        if self.core.active_id != self.id:
            return
        if any(e["mac"] == mac for e in self.queue):
            return  # already has a hand up
        if self.first_only and self.queue:
            self.late += 1
            return
        self.queue.append({"mac": mac, "t": now})

    def next(self) -> None:
        """Call on the first hand: it goes down, the next one is now first."""
        if self.queue:
            self.queue.pop(0)

    def clear(self) -> None:
        self.queue.clear()
        self.late = 0

    def toggle_first_only(self) -> None:
        self.first_only = not self.first_only
        self.clear()  # a new kind of round starts clean

    def _entries(self) -> list[dict]:
        t0 = self.queue[0]["t"] if self.queue else 0.0
        return [{"mac": e["mac"], "name": self.core.remote_name(e["mac"]),
                 "delta": round(e["t"] - t0, 2)} for e in self.queue]

    # ---- mode interface -----------------------------------------------------------------------
    def render(self) -> str:
        entries = self._entries()
        if self.first_only:
            if not entries:
                return "First click\n\nWaiting for the\nfirst click ..."[:MAX_CHARS]
            return f"First click\n\n>>> {entries[0]['name'][:14]} <<<\n\nToo late: {self.late}"[:MAX_CHARS]
        lines = ["Hand raise  (queue)"]
        if not entries:
            return "\n".join(lines + ["", "Waiting for a hand ..."])
        for i, e in enumerate(entries[:SHOWN]):
            lines.append(f"{i + 1}. {e['name'][:12]}" + (f"  +{e['delta']:.2f}s" if i else ""))
        if len(entries) > SHOWN:
            lines[-1] = f"+{len(entries) - SHOWN + 1} more"
        return "\n".join(lines)[:MAX_CHARS]

    def legend(self) -> str:
        first = "Red: queue mode" if self.first_only else "Red: first only"
        return "\n".join(["Yellow: next hand", "White: new round", first, "R+W hold: modes"])

    async def on_gesture(self, buttons: str, long: bool) -> bool:
        if long:
            return False
        if buttons == "yellow":
            self.next()
        elif buttons == "white":
            self.clear()
        elif buttons == "red":
            self.toggle_first_only()
        else:
            return False
        return True

    async def on_key(self, key: str) -> None:
        if key == "tap":
            self.next()
        elif key == "down":
            self.clear()
        elif key == "up":
            self.toggle_first_only()

    def snapshot(self) -> dict:
        return {"first_only": self.first_only, "late": self.late, "queue": self._entries()}
