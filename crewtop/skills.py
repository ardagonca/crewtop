"""Skills: reusable agent presets (backend, model, mode, role prompt).

Built-ins below; add your own as ~/.crewtop/skills/<name>.json:
  {"description": "...", "prompt": "role/instructions", "backend": "agy", "model": "...", "permission_mode": "auto"}
Use one when creating an agent (F2) or in any message: `/review check auth.py`.
"""
from __future__ import annotations

import json
from pathlib import Path

DEFAULTS = {
    "review": {"description": "strict code reviewer, read-only",
               "prompt": "You are a strict code reviewer. Review the code in the working directory (or the files I name). "
                         "Report bugs, risks and missing tests ranked by severity. Do not modify any files."},
    "test": {"description": "writes and runs tests",
             "prompt": "You are a test engineer. Write focused tests for the code I point at, run them, and fix the tests "
                       "(not the code) until they pass. Report what the tests do not cover."},
    "explain": {"description": "explains code in plain language",
                "prompt": "Explain the code I point at in plain language: what it does, how data flows, and what is risky. "
                          "Do not modify any files."},
}


def load(root: Path) -> dict[str, dict]:
    skills = {k: dict(v) for k, v in DEFAULTS.items()}
    for p in sorted((root / "skills").glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict) and d.get("prompt"):
                skills[p.stem] = d
        except ValueError:
            continue  # ignore broken skill files
    return skills


def expand(text: str, skills: dict[str, dict]) -> str | None:
    """'/review fix auth' → skill prompt + task. None if text isn't a known skill call."""
    if not text.startswith("/"):
        return None
    name, _, rest = text[1:].partition(" ")
    if name not in skills:
        return None
    return skills[name]["prompt"] + (f"\n\nTask: {rest.strip()}" if rest.strip() else "")
