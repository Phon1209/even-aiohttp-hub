"""Mode registry. To add a mode: write a Mode subclass and append it to MODE_CLASSES."""

from __future__ import annotations

from .agenda import AgendaMode
from .checklist import ChecklistMode
from .notepad import NotepadMode
from .raise_hand import RaiseHandMode
from .tally import TallyMode

MODE_CLASSES = [AgendaMode, TallyMode, RaiseHandMode, ChecklistMode, NotepadMode]
