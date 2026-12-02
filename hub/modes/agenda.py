"""Design-jam agenda cards with a tally and a timer (ported from gatt-combo-demo/hub/hub.py)."""

from __future__ import annotations

import asyncio
import time

from ..health import Requirement
from ..util import MAX_CHARS
from .base import Mode

# What each gesture does: (buttons, long?) -> action. Later this comes from per-teacher profiles.
ACTIONS = {
    ("yellow", False): "tally_add",
    ("yellow", True): "tally_reset",
    ("red", False): "timer_toggle",
    ("red", True): "reset_all",
    ("white", False): "next",
    ("white", True): "previous",
    ("red+white", False): "first_block",
}

# (start time, block, minutes) from Notes/TIL/Even-Realities/Design-Jam-Facilitator-Guide.md
AGENDA = [
    ("0:00", "Welcome and ground rules", 10),
    ("0:10", "Pre-jam card wall", 7),
    ("0:17", "Glasses demo, projected preview", 7),
    ("0:24", "Silent ideation, round 1", 5),
    ("0:29", "Silent ideation, round 2", 5),
    ("0:34", "Share in small groups", 12),
    ("0:46", "Cluster and dot vote", 10),
    ("0:56", "Break", 15),
    ("1:11", "Real constraints of the glasses", 10),
    ("1:21", "Prototype: role-play or Wizard of Oz", 30),
    ("1:51", "Group share and feedback", 15),
    ("2:06", "Reflection worksheet and brief share", 10),
]
LOREM = [
    "Lorem ipsum dolor sit amet, consectetur.",
    "Sed do eiusmod tempor incididunt ut labore.",
    "Ut enim ad minim veniam, quis nostrud.",
    "Duis aute irure dolor in reprehenderit.",
]
BODY_LINES = 3  # fixed, so the status line always sits at the same place
CARDS = [(t, f"{s}  ·  {m} min\n{LOREM[i % len(LOREM)]}") for i, (s, t, m) in enumerate(AGENDA)]

LEGEND = "\n".join(["Tally +1 (reset)", "Timer (reset all)", "Next (previous)", "R+W hold: modes"])


class AgendaMode(Mode):
    id = "agenda"
    title = "Agenda"
    summary = "Design-jam agenda cards, tally and timer"
    requires = [Requirement("glasses"), Requirement("clicker", optional=True)]

    def __init__(self, core) -> None:
        super().__init__(core)
        self.card = 0
        self.tally = 0
        self.timer_start: float | None = None

    def render(self) -> str:
        title, body = CARDS[self.card]
        body_lines = body.split("\n")[:BODY_LINES]
        body_lines += [""] * (BODY_LINES - len(body_lines))
        status = [f"Tally {self.tally}"]
        if self.timer_start is not None:
            s = int(time.monotonic() - self.timer_start)
            status.append(f"Timer {s // 60}:{s % 60:02d}")
        status.append(f"last: {self.core.last_input}")
        lines = [f"{title}  [{self.card + 1}/{len(CARDS)}]", "", *body_lines, "  |  ".join(status)]
        return "\n".join(lines)[:MAX_CHARS]

    def legend(self) -> str:
        return LEGEND

    def wants_tick(self) -> bool:
        return self.timer_start is not None

    async def on_gesture(self, buttons: str, long: bool) -> bool:
        action = ACTIONS.get((buttons, long))
        if action is None:
            return False
        self.do(action)
        return True

    def do(self, action: str) -> None:
        if action == "next":
            self.card = (self.card + 1) % len(CARDS)
        elif action == "previous":
            self.card = (self.card - 1) % len(CARDS)
        elif action == "first_block":
            self.card = 0
        elif action == "tally_add":
            self.tally += 1
        elif action == "tally_reset":
            self.tally = 0
        elif action == "timer_toggle":
            self.timer_start = None if self.timer_start is not None else time.monotonic()
        elif action == "reset_all":
            self.tally, self.timer_start = 0, None

    async def on_key(self, key: str) -> None:
        if key == "down":
            self.do("next")
        elif key == "up":
            self.do("previous")
        elif key == "tap":
            self.tally += 1
            if self.core.led_writer:  # blink the clicker LED so the round trip is visible both ways
                self.core.spawn(self.core.led_writer(2))

    def snapshot(self) -> dict:
        return {"card": self.card, "cards": len(CARDS), "title": CARDS[self.card][0],
                "tally": self.tally, "timer_running": self.timer_start is not None}
