"""Tiny JSON persistence: one file, written atomically, UTF-8, safe on Windows and Linux."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

log = logging.getLogger("hub.store")


class Store:
    def __init__(self, directory: Path) -> None:
        self.dir = Path(directory)
        self.path = self.dir / "state.json"
        self.data: dict[str, Any] = {}
        self.error: str | None = None
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            self.error = str(e)
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                log.warning("could not read %s: %s (starting empty)", self.path, e)

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value
        self.save()

    def save(self) -> None:
        try:
            fd, tmp = tempfile.mkstemp(dir=self.dir, prefix=".state-", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)  # atomic on both Windows and POSIX
            self.error = None
        except OSError as e:
            self.error = str(e)
            log.warning("could not save %s: %s", self.path, e)

    def writable(self) -> bool:
        return self.error is None and os.access(self.dir, os.W_OK)
