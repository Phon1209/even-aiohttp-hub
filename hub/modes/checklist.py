"""Checklist: tasks edited on the web page, stepped through and ticked off from the glasses/clicker.

Ported from EvenGlasses-Playground/checklist (tasks used to live only in the phone page).
Tasks now have ids and a done flag, and are saved by the hub.
"""

from __future__ import annotations

from ..health import Requirement
from ..util import MAX_CHARS
from .base import LINE_WIDTH, Mode, wrap_lines

LEGEND = "\n".join(["Yellow: previous", "Red: done / undone", "White: next", "R+W hold: modes"])


class ChecklistMode(Mode):
    id = "checklist"
    title = "Checklist"
    summary = "Tasks from the web page, one at a time on the glasses"
    requires = [Requirement("glasses"), Requirement("web", optional=True), Requirement("clicker", optional=True),
                Requirement("persistence", optional=True)]

    def __init__(self, core) -> None:
        super().__init__(core)
        saved = core.store.get("checklist", {}) or {}
        self.tasks: list[dict] = saved.get("tasks", [])
        self.index: int = saved.get("index", 0)
        self.next_id: int = saved.get("next_id", 1 + max((t["id"] for t in self.tasks), default=0))
        self._clamp()

    # ---- data (used by the web API too) -------------------------------------
    def _clamp(self) -> None:
        self.index = 0 if not self.tasks else max(0, min(self.index, len(self.tasks) - 1))

    def _save(self) -> None:
        self.core.store.set("checklist", {"tasks": self.tasks, "index": self.index, "next_id": self.next_id})

    def add(self, text: str) -> dict | None:
        text = text.strip()
        if not text:
            return None
        task = {"id": self.next_id, "text": text[:200], "done": False}
        self.next_id += 1
        self.tasks.append(task)
        self._save()
        return task

    def remove(self, task_id: int) -> bool:
        for i, t in enumerate(self.tasks):
            if t["id"] == task_id:
                del self.tasks[i]
                if i < self.index:
                    self.index -= 1
                self._clamp()
                self._save()
                return True
        return False

    def set_done(self, task_id: int, done: bool | None = None) -> bool:
        for t in self.tasks:
            if t["id"] == task_id:
                t["done"] = (not t["done"]) if done is None else bool(done)
                self._save()
                return True
        return False

    def step(self, delta: int) -> None:
        if self.tasks:
            self.index = (self.index + delta) % len(self.tasks)
            self._save()

    # ---- mode interface ----------------------------------------------------------
    def render(self) -> str:
        if not self.tasks:
            url = self.core.urls[0] if self.core.urls else "the hub web page"
            return f"Checklist\n\nNo tasks yet.\nAdd some on the web page:\n{url}"[:MAX_CHARS]
        done = sum(1 for t in self.tasks if t["done"])
        t = self.tasks[self.index]
        body = wrap_lines(f"{'[x]' if t['done'] else '[ ]'} {t['text']}", LINE_WIDTH)[:4]
        head = f"Checklist  [{self.index + 1}/{len(self.tasks)}]  {done} done"
        return "\n".join([head, "", *body])[:MAX_CHARS]

    def legend(self) -> str:
        return LEGEND

    async def on_gesture(self, buttons: str, long: bool) -> bool:
        if long:
            return False
        if buttons == "yellow":
            self.step(-1)
        elif buttons == "white":
            self.step(1)
        elif buttons == "red" and self.tasks:
            self.set_done(self.tasks[self.index]["id"])
        else:
            return False
        return True

    async def on_key(self, key: str) -> None:
        if key in ("tap", "down"):
            self.step(1)
        elif key == "up":
            self.step(-1)

    def snapshot(self) -> dict:
        return {"tasks": self.tasks, "index": self.index}
