"""Notepad: text typed on the web page shows on the glasses, scrollable with up/down.

Ported from EvenGlasses-Playground/Notepad (the phone textarea was the only state).
"""

from __future__ import annotations

from ..health import Requirement
from ..util import MAX_CHARS
from .base import BODY_LINES, Mode, wrap_lines

SCROLL_STEP = 3  # lines per scroll


class NotepadMode(Mode):
    id = "notepad"
    title = "Notepad"
    summary = "Text typed on the web page, shown on the glasses"
    requires = [Requirement("glasses"), Requirement("web", optional=True), Requirement("clicker", optional=True),
                Requirement("persistence", optional=True)]

    def __init__(self, core) -> None:
        super().__init__(core)
        self.text: str = (core.store.get("notepad", {}) or {}).get("text", "")
        self.offset = 0  # first visible line

    def set_text(self, text: str) -> None:
        self.text = text[:20000]
        self.offset = min(self.offset, self._max_offset())
        self.core.store.set("notepad", {"text": self.text})

    def _lines(self) -> list[str]:
        return wrap_lines(self.text)

    def _max_offset(self) -> int:
        return max(0, len(self._lines()) - BODY_LINES)

    def scroll(self, delta: int) -> None:
        self.offset = max(0, min(self.offset + delta, self._max_offset()))

    def render(self) -> str:
        if not self.text.strip():
            url = self.core.urls[0] if self.core.urls else "the hub web page"
            return f"Notepad is empty.\n\nType on the web page:\n{url}"
        lines = self._lines()
        self.offset = min(self.offset, self._max_offset())
        return "\n".join(lines[self.offset:self.offset + BODY_LINES])[:MAX_CHARS]

    def legend(self) -> str:
        total = len(self._lines())
        pos = f"line {self.offset + 1}/{max(total, 1)}"
        return "\n".join(["Yellow/White: scroll", pos, "R+W hold: modes"])

    async def on_gesture(self, buttons: str, long: bool) -> bool:
        if long:
            return False
        if buttons == "yellow":
            self.scroll(-SCROLL_STEP)
        elif buttons == "white":
            self.scroll(SCROLL_STEP)
        else:
            return False
        return True

    async def on_key(self, key: str) -> None:
        if key == "down":
            self.scroll(SCROLL_STEP)
        elif key == "up":
            self.scroll(-SCROLL_STEP)
        elif key == "tap":
            self.offset = 0

    def snapshot(self) -> dict:
        return {"text": self.text, "offset": self.offset}
