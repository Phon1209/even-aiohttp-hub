"""Mode registry. To add a mode: write a Mode subclass and append it to MODE_CLASSES."""

from __future__ import annotations

from .agenda import AgendaMode
from .checklist import ChecklistMode
from .espnow import EspNowMode
from .notepad import NotepadMode

MODE_CLASSES = [AgendaMode, EspNowMode, ChecklistMode, NotepadMode]
