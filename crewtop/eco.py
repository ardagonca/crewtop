"""/eco: spend fewer tokens. Tighter limits, fresh worker sessions instead of long ones, and a small project note.

A CLI's own history cannot be trimmed from outside, so eco mode starts a new session when a worker's context grows and
hands it the notes earlier workers left behind. The notes cost no extra model call: workers end their replies with them.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

MAX_WORKERS = 3
MAX_AUTO_TURNS = 4
COMPACT_PCT = 20          # manager context % that triggers a handoff
RESET_PCT = 30            # a worker above this share of its window ...
RESET_TOKENS = 60_000     # ... or above this many context tokens (huge windows never reach the share) starts fresh
REPORT_CHARS = 800
NOTES_CHARS = 1500        # the project note handed to a fresh session
ASK = "End your reply with 'NOTES:' and at most 5 short lines: files touched, decisions, what is left."
MANAGER_HINT = ("[eco mode: at most 3 workers, few self-contained tasks, short replies.]")
_NOTES = re.compile(r"^\W{0,4}NOTES\W{0,4}$|^\W{0,4}NOTES:\W*", re.M)


def path(store: Path, project: Path) -> Path:
    key = hashlib.sha1(str(project.resolve()).encode("utf-8")).hexdigest()[:12]
    return store / "notes" / f"{key}.md"


def extract(text: str) -> str:
    """The lines after the last 'NOTES:' marker, on one line."""
    found = list(_NOTES.finditer(text))
    if not found:
        return ""
    lines = [ln.strip(" -*\t") for ln in text[found[-1].end():].splitlines()]
    return "; ".join([ln for ln in lines if ln][:5])[:400]


def without_notes(text: str) -> str:
    found = list(_NOTES.finditer(text))
    return text[:found[-1].start()].strip() if found else text


def add(text: str, entry: str, limit: int = NOTES_CHARS) -> str:
    """Append `entry`, dropping the oldest entries once the note is too long."""
    entries = [e for e in text.splitlines() if e and e != entry] + [entry]
    while len(entries) > 1 and sum(len(e) + 1 for e in entries) > limit:
        entries.pop(0)
    return "\n".join(entries)[-limit:]
