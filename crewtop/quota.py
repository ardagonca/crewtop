"""Remaining subscription usage per backend, from local CLI output / session data only (never estimated, no credentials read).

claude: `rate_limit_event` in its stream-json output (appears after the first turn).  codex: the newest `rate_limits` record in
~/.codex/sessions/**/rollout-*.jsonl.  agy: `agy usage`.  Every source is (windows, updated_at, note); windows are
{label, used_pct, remaining_pct, resets_at}."""
from __future__ import annotations

import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

BACKENDS = ("claude", "codex", "agy")
LABELS = {"five_hour": "5h", "seven_day": "7d"}
Source = tuple[list, "float | None", str]


def window(label: str, used_frac: float, resets_at: float | None) -> dict:
    used = min(100.0, max(0.0, used_frac * 100))
    return {"label": label, "used_pct": round(used, 1), "remaining_pct": round(100 - used, 1), "resets_at": resets_at or None}


def from_windows(raw: dict, at: float | None, none_note: str) -> Source:
    """{"five_hour": (used 0..1, resets_at epoch), ...} as kept by the TUI → source."""
    ws = [window(LABELS.get(k, k), u, r) for k, (u, r) in raw.items()]
    return (ws, at or None, "") if ws else ([], None, none_note)


def fetch_agy_quota() -> dict:
    """`agy usage` → {"five_hour": (used 0..1, resets_at epoch), "seven_day": ...} for Gemini; {} if unavailable."""
    try:
        out = subprocess.run(["agy", "usage"], capture_output=True, text=True, timeout=20, encoding="utf-8").stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    res = {}
    for ln in out.splitlines():
        p = ln.split("\t")
        if len(p) < 3 or not p[0].startswith("Gemini") or not p[2].endswith("%"):
            continue
        try:
            reset = datetime.fromisoformat(p[3].replace("Z", "+00:00")).timestamp() if len(p) > 3 and p[3] else 0
            res["five_hour" if "Five" in p[1] else "seven_day"] = (1 - float(p[2][:-1]) / 100, reset)
        except ValueError:
            continue
    return res


def agy_source(fetch=fetch_agy_quota) -> Source:
    return from_windows(fetch(), time.time(), "`agy usage` returned no Gemini limits (agy missing or not signed in)")


def _minutes(m: int) -> str:
    return f"{m // 10080}w" if m % 10080 == 0 else f"{m // 1440}d" if m % 1440 == 0 else f"{m // 60}h" if m % 60 == 0 else f"{m}m"


def codex_source(root: Path | None = None, now: float | None = None) -> Source:
    """Newest `rate_limits` record in the codex session files. Windows that already reset are dropped (their usage is unknown now)."""
    root = root or Path.home() / ".codex" / "sessions"
    now = now or time.time()
    try:
        files = sorted(root.rglob("rollout-*.jsonl"), key=lambda f: f.stat().st_mtime, reverse=True)[:5]
    except OSError:
        files = []
    if not files:
        return [], None, "no codex session files yet (run a codex turn first)"
    for f in files:
        try:
            with f.open("rb") as fh:
                fh.seek(0, 2)
                fh.seek(max(0, fh.tell() - 262144))
                lines = fh.read().decode("utf-8", "replace").splitlines()
        except OSError:
            continue
        for ln in reversed(lines):
            if '"rate_limits"' not in ln:
                continue
            try:
                d = json.loads(ln)
                rl = d["payload"]["rate_limits"]
                at = datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp()
            except (ValueError, KeyError, TypeError):
                continue
            if not isinstance(rl, dict):
                continue
            ws = []
            for k in ("primary", "secondary"):
                w = rl.get(k)
                if isinstance(w, dict) and isinstance(w.get("used_percent"), (int, float)) and (w.get("resets_at") or 0) > now:
                    ws.append(window(_minutes(int(w.get("window_minutes") or 0)) if w.get("window_minutes") else k, w["used_percent"] / 100, w["resets_at"]))
            if ws:
                return ws, at, ""
            return [], at, "last recorded codex limits have already reset; they refresh after the next codex turn"
    return [], None, "codex session files contain no rate-limit data yet"


def providers(claude: Source, codex: Source, agy: Source) -> list[dict]:
    return [{"backend": b, "available": bool(s[0]), "windows": s[0], "updated_at": s[1], "note": s[2]}
            for b, s in zip(BACKENDS, (claude, codex, agy))]


class Quota:
    """Web side: claude is read live from `claude()` (cheap); codex/agy are re-read in a thread at most once per `every` seconds."""

    def __init__(self, claude, demo: bool = False, codex=codex_source, agy=agy_source, every: float = 60):
        self.claude, self.demo, self._codex, self._agy, self.every = claude, demo, codex, agy, every
        self.at, self.slow = 0.0, None
        self._lock = None

    async def get(self) -> dict:
        import asyncio
        if self._lock is None:
            self._lock = asyncio.Lock()
        async with self._lock:
            return await self._get()

    async def _get(self) -> dict:
        import asyncio
        if self.slow is None or time.time() - self.at >= self.every:
            if self.demo:
                no = ([], None, "demo mode: no real usage data")
                self.slow = (no, no)
            else:
                self.slow = tuple(await asyncio.gather(asyncio.to_thread(self._codex), asyncio.to_thread(self._agy)))
            self.at = time.time()
        raw, at = self.claude()
        return {"providers": providers(from_windows(raw, at, "claude reports its limits after the first turn of a session"), *self.slow)}
