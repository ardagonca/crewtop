"""Agent state, event application and JSON persistence (~/.crewtop/)."""
from __future__ import annotations

import json
import os
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar

from .parser import Event

STORE = Path.home() / ".crewtop"
_OLD_STORE = Path.home() / ".ajantop"  # the project's former name: keep using its saved agents and skills
if not STORE.exists() and _OLD_STORE.exists():
    STORE = _OLD_STORE
STATUSES = ("working", "waiting", "idle", "error", "stopped")
PERMISSION_MODES = ("manual", "acceptEdits", "auto", "plan", "dontAsk", "bypassPermissions")  # from `claude --help`
AGY_MODES = ("auto", "accept-edits", "plan", "bypass")  # agy --mode values; "bypass" = --dangerously-skip-permissions
CODEX_MODES = ("workspace-write", "read-only", "full-auto")  # full-auto = danger-full-access sandbox, never asks
BACKENDS = {"claude": PERMISSION_MODES, "agy": AGY_MODES, "codex": CODEX_MODES}
REPORT_TAG = "[crewtop report]"  # header of the combined report crewtop sends to a manager; messages carry report=True


@dataclass
class Agent:
    context_windows: ClassVar[dict[str, int]] = {}
    name: str
    cwd: str = "."
    model: str = ""
    permission_mode: str = "manual"
    backend: str = "claude"
    role: str = "worker"  # "manager" (see manager.py) or "worker"
    parent: str | None = None  # name of the manager that started this worker
    system_prompt: str = ""
    manager_handoff: str = ""
    limit_start: int = 0  # token total at the last user grant
    limit_warned: bool = False
    limit_paused: bool = False
    project: str = ""  # folder crewtop was opened in; only that project loads this agent again
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    session_id: str | None = None
    status: str = "stopped"
    tokens: dict = field(default_factory=lambda: {"input": 0, "output": 0, "cache_read": 0, "cache_creation": 0})
    cost: float = 0.0
    ctx_tokens: int = 0
    turns: int = 0
    duration_ms: int = 0
    created: float = field(default_factory=time.time)
    messages: list = field(default_factory=list)  # {role: user|assistant|tool|info, ...}
    # runtime-only
    queue: list = field(default_factory=list)
    rate: deque = field(default_factory=lambda: deque([0] * 240, maxlen=240))
    out_counter: int = 0
    last_counter: int = 0

    @property
    def ctx_window(self) -> int:
        for part, size in self.context_windows.items():  # from limits.json
            if part in self.model:
                return size
        return 1_000_000 if "[1m]" in self.model else 200_000

    @property
    def ctx_pct(self) -> int:
        return min(100, round(100 * self.ctx_tokens / self.ctx_window))

    @property
    def total_tokens(self) -> int:
        return sum(self.tokens.values())

    def add_message(self, **m) -> dict:
        m.setdefault("ts", time.time())  # shown as HH:MM in the feed
        self.messages.append(m)
        return m

    def apply(self, ev: Event) -> dict | None:
        """Update state from an Event; returns the message dict that changed (if any)."""
        d, k = ev.data, ev.kind
        if k == "init":
            self.session_id = d["session_id"] or self.session_id
            self.model = d.get("model") or self.model
            if self.status in ("stopped", "error"):
                self.status = "idle"
        elif k == "ctx":
            self.ctx_tokens = d["tokens"]
            self.status = "working"
        elif k == "text":
            self.status = "working"
            self.out_counter += max(1, len(d["text"]) // 4)
            last = self.messages[-1] if self.messages else None
            if last and last["role"] == "assistant":
                last["text"] += d["text"]
                return last
            return self.add_message(role="assistant", text=d["text"])
        elif k == "tool_use":
            return self.add_message(role="tool", id=d["id"], name=d["name"], input=d["input"], result=None, error=False, t0=time.time())
        elif k == "tool_result":
            for m in reversed(self.messages):
                if m["role"] == "tool" and m["id"] == d["id"]:
                    m["result"], m["error"], m["t1"] = d["content"], d["is_error"], time.time()
                    return m
        elif k == "result":
            u = d["usage"]
            new = {"input": u.get("input_tokens", 0), "output": u.get("output_tokens", 0),
                   "cache_read": u.get("cache_read_input_tokens", 0), "cache_creation": u.get("cache_creation_input_tokens", 0)}
            for k, v in new.items():  # agy reports conversation totals, claude per-turn usage
                self.tokens[k] = v if d.get("cumulative") else self.tokens[k] + v
            self.cost = d["cost"] or self.cost  # total_cost_usd is session-cumulative
            self.duration_ms += d["duration_ms"]
            self.turns += 1
            self.status = "error" if d["is_error"] else "waiting" if d["denials"] else "idle"
            if d["is_error"]:
                return self.add_message(role="info", text=f"error: {d['text']}")
            if d["denials"]:
                names = ", ".join(x.get("tool_name", "?") for x in d["denials"])
                return self.add_message(role="info", text=f"permission needed: {names}")
        elif k == "exit":
            if self.status == "working":
                self.status = "error"
                return self.add_message(role="info", text=f"process exited ({d.get('code')}): {d.get('stderr', '')[-300:]}")
            self.status = "stopped"
        return None

    # --- persistence -------------------------------------------------
    _SAVED = ("name", "cwd", "model", "permission_mode", "backend", "role", "parent", "system_prompt", "project", "id", "session_id", "tokens", "cost",
              "ctx_tokens", "turns", "duration_ms", "created", "messages", "manager_handoff", "limit_start", "limit_warned")

    def save(self, root: Path = STORE) -> None:
        root.mkdir(parents=True, exist_ok=True)
        tmp = root / f"{self.id}.tmp"  # write + rename: a crash half way must not destroy the saved session
        tmp.write_text(json.dumps({k: getattr(self, k) for k in self._SAVED}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, root / f"{self.id}.json")

    def belongs_to(self, root: Path) -> bool:
        """Saved by an crewtop opened in root? (sessions from before `project` existed: by their own folder)"""
        return Path(self.project or self.cwd).resolve() == root.resolve()

    def delete_file(self, root: Path = STORE) -> None:
        (root / f"{self.id}.json").unlink(missing_ok=True)

    @classmethod
    def load_all(cls, root: Path = STORE) -> list[Agent]:
        out = []
        for p in sorted(root.glob("*.json"), key=lambda p: p.stat().st_mtime):
            try:
                a = cls(**json.loads(p.read_text(encoding="utf-8")))
                a.system_prompt = a.system_prompt.replace("ajantop", "crewtop")  # a saved manager must use the new block tag
                out.append(a)
            except (ValueError, TypeError):
                continue  # skip corrupt/foreign files
        return out
