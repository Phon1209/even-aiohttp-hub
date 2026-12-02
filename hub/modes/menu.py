"""Mode picker shown on the glasses: a text menu with a '> ' cursor (mirror-friendly, no native list)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .. import health

if TYPE_CHECKING:
    from ..core import Core

LEGEND = "\n".join(["Yellow/White: move", "Red: select", "R+W hold: close"])
STATUS = {"ok": "[ok]", "warn": "[?]", "fail": "[!]"}


class MenuMode:
    """Not a registered mode: the core switches to it while `core.menu_open` is true."""

    def __init__(self, core: "Core") -> None:
        self.core = core
        self.cursor = 0

    def open(self) -> None:
        ids = list(self.core.modes)
        self.cursor = ids.index(self.core.active_id) if self.core.active_id in ids else 0

    def render(self) -> str:
        lines = ["Select mode"]
        for i, mode in enumerate(self.core.modes.values()):
            state = health.mode_summary(health.mode_items(self.core, mode))
            lines.append(f"{'>' if i == self.cursor else ' '} {mode.title:<14}{STATUS[state]}")
        return "\n".join(lines)

    def legend(self) -> str:
        return LEGEND

    def move(self, delta: int) -> None:
        self.cursor = (self.cursor + delta) % len(self.core.modes)

    def selected(self) -> str:
        return list(self.core.modes)[self.cursor]
