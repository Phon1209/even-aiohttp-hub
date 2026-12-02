"""Mode interface (see gatt-demo/WORKFLOW.md): a mode renders the screen and reacts to input."""

from __future__ import annotations

import textwrap
from typing import TYPE_CHECKING, ClassVar

from ..health import Requirement

if TYPE_CHECKING:
    from ..core import Core

LINE_WIDTH = 34  # characters per glasses line that stay clear of the corner box
BODY_LINES = 6   # lines above the corner box (it starts at about line 7)


class Mode:
    id: ClassVar[str] = ""
    title: ClassVar[str] = ""
    summary: ClassVar[str] = ""
    requires: ClassVar[list[Requirement]] = []

    def __init__(self, core: "Core") -> None:
        self.core = core

    # What the glasses show: main text (<= 400 chars) and the corner legend (<= 4 short lines).
    def render(self) -> str:
        return self.title

    def legend(self) -> str:
        return "R+W hold: modes"

    # Clicker gesture: `buttons` like 'yellow' or 'red+white'. Return False if unmapped.
    async def on_gesture(self, buttons: str, long: bool) -> bool:
        return False

    # Glasses input: 'tap' | 'up' | 'down'.
    async def on_key(self, key: str) -> None:
        return None

    def on_remote_press(self, mac: str, now: float) -> None:
        """A new (not duplicate) press from an ESP-NOW remote. Called for every mode, active or not."""
        return None

    async def on_enter(self) -> None:
        return None

    def wants_tick(self) -> bool:
        """True while the screen changes by itself (a running timer)."""
        return False

    def snapshot(self) -> dict:
        return {}


def wrap_lines(text: str, width: int = LINE_WIDTH) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        lines += textwrap.wrap(para, width, break_long_words=True) or [""]
    return lines
