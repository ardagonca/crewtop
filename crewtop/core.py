"""Manager turn logic shared by both hosts (the TUI app and the web Hub), plus the opt-in limits.

A host provides: agents, store, spawn(coro), submit(agent, text), manager_policy, find/stop_agent/remove_agent/add_worker
(see manager.run_manager_actions) and the three hooks turns_used(mgr), add_turn(mgr), note(text).
"""
from __future__ import annotations

import json
import subprocess
import uuid
from pathlib import Path

from . import eco
from .agent import REPORT_TAG, Agent
from .manager import MAX_AUTO_TURNS, build_report, run_manager_actions


def parse_amount(text: str) -> int:
    """'500k', '2m', '1500' or 'off' → tokens (0 = no limit). Raises ValueError."""
    text = text.strip().lower()
    if text == "off":
        return 0
    mult = {"k": 1_000, "m": 1_000_000}.get(text[-1:], 1)
    value = float(text[:-1] if mult > 1 else text) * mult
    if not 0 <= value < 1e12:
        raise ValueError("amount out of range")
    return int(value)


class Limits:
    """~/.crewtop/limits.json: budget per run and agent_limit per worker (0 = off), plus user settings."""

    def __init__(self, store: Path, persist: bool = True):
        self.path, self.persist = store / "limits.json", persist
        self.budget, self.worktree, self.eco, self.context_windows = 0, False, False, {}
        self.notify = True
        self.agent_limit = 0
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.budget = max(0, int(data.get("budget", 0)))
            self.worktree = data.get("worktree") is True
            self.eco = data.get("eco") is True
            self.notify = data.get("notify") is not False
            self.context_windows = {str(k): int(v) for k, v in data.get("context_windows", {}).items() if int(v) > 0}
            self.agent_limit = max(0, int(data.get("agent_limit", 0)))
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def save(self) -> None:
        if not self.persist:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"budget": self.budget, "agent_limit": self.agent_limit,
                                         "worktree": self.worktree, "eco": self.eco, "notify": self.notify,
                                         "context_windows": self.context_windows}), encoding="utf-8")


def add_worktree(folder: Path, store: Path, name: str) -> Path:
    """A separate git worktree for one worker, on its own branch. Returns `folder` itself if it is not in a git repo
    with a commit. Nothing is merged or deleted automatically."""
    def git(*args):
        return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=60)
    try:
        top = git("rev-parse", "--show-prefix")
        if top.returncode or git("rev-parse", "--verify", "HEAD").returncode:
            return folder
    except FileNotFoundError:  # git is not installed
        return folder
    label = f"{name.strip('.')}-{uuid.uuid4().hex[:6]}".replace("..", "-")
    target = store.resolve() / "worktrees" / label
    target.parent.mkdir(parents=True, exist_ok=True)
    made = git("worktree", "add", "-b", f"crewtop/{label}", str(target), "HEAD")
    if made.returncode:
        raise OSError(f"git worktree failed: {made.stderr.strip()[-300:]}")
    inside = target / top.stdout.strip()
    inside.mkdir(parents=True, exist_ok=True)  # the sub-folder may hold only uncommitted files
    return inside


class ManagerCore:
    spent = 0  # tokens used by all agents since this process started

    def count_tokens(self, a: Agent, before: int) -> None:
        self.spent += max(0, a.total_tokens - before)

    def check_agent_limit(self, a: Agent) -> bool:
        """Check only at turn boundaries. Never interrupt an adapter."""
        limit = self.limits.agent_limit
        if not limit or a.role == "manager":
            a.limit_paused = False
            return False
        if a.status == "working":
            return False
        used = a.total_tokens - a.limit_start
        was_paused = a.limit_paused
        a.limit_paused = used >= limit
        if a.limit_paused and not was_paused:
            self.limit_notice(a, f"Paused at the token limit ({used:,}/{limit:,}). Continue or stop?")
        elif not a.limit_paused and not a.limit_warned and used * 5 >= limit * 4:
            a.limit_warned = True
            self.limit_notice(a, f"80% token warning ({used:,}/{limit:,} used).")
        return a.limit_paused

    def check_between_turns(self, a: Agent) -> bool:
        """A changed setting or a restored session can hit the limit without a result event."""
        was_paused = a.limit_paused
        if self.check_agent_limit(a) and not was_paused and a.parent:
            self.pending.setdefault(a.parent, set()).add(a.id)
            self.flush_reports(a.parent)
        return a.limit_paused

    def queue_task(self, a: Agent, m: dict) -> dict | None:
        if (a.status == "working" or getattr(a, "_delivering", False) or self.manager_policy.busy(a)
                or self.check_between_turns(a)):
            m["queued"] = True
            a.queue.append(m)
            return None
        if a.queue:
            a.queue.append(m)
            return self.pop_task(a)
        return m

    @staticmethod
    def pop_task(a: Agent) -> dict:
        m = a.queue.pop(0)
        m["queued"] = False
        return m

    def next_task(self, a: Agent) -> None:
        if a.queue and not a.limit_paused and a.status != "error":
            self.spawn(self.deliver(a, self.pop_task(a)))

    async def continue_agent(self, a: Agent) -> bool:
        if not a.limit_paused or a.role == "manager":
            return False
        a.limit_start, a.limit_paused = a.total_tokens, False
        if a.status == "stopped":
            a.status = "idle"
        self.save(a)
        if a.queue:
            await self.deliver(a, self.pop_task(a))
        return True

    def over_budget(self) -> bool:
        return bool(self.limits.budget) and self.spent >= self.limits.budget

    def budget_note(self) -> None:
        self.note(f"Token budget reached ({self.spent:,} / {self.limits.budget:,}): automatic manager work is paused. "
                  "Raise it with /budget N or /budget off.")

    def auto_turn(self, mgr: Agent, text: str) -> bool:
        """Send the manager a message the user did not type; False when a limit forbids it."""
        if self.over_budget():
            self.budget_note()
            return False
        cap = eco.MAX_AUTO_TURNS if self.limits.eco else MAX_AUTO_TURNS
        if self.turns_used(mgr) >= cap:
            self.note(f"♛ {mgr.name}: {cap} automatic turns used up. Type something to continue.")
            return False
        self.add_turn(mgr)
        self.spawn(self.submit(mgr, text))
        return True

    async def run_actions(self, mgr: Agent) -> None:
        """Execute the ```crewtop blocks of the manager's latest reply."""
        try:
            if self.over_budget():
                self.budget_note()
                return
            sections = []
            errs = await run_manager_actions(self, mgr, sections)
        finally:
            mgr._manager_actions = False
        if errs:
            sections.append("ACTION ERRORS (the other actions ran):\n- " + "\n- ".join(errs))
        if sections:
            self.auto_turn(mgr, REPORT_TAG + "\n" + "\n".join(sections))
        self.after_actions()
        await self.manager_policy.maybe_compact(mgr)

    def after_actions(self) -> None:
        pass

    # -- eco mode (see eco.py); both hosts call eco_before just before a message is delivered
    notes_text = ""  # demo / unsaved runs keep the project note here

    def project_notes(self) -> str:
        if not self.limits.persist:
            return self.notes_text
        try:
            return eco.path(self.store, self.workspace.path).read_text(encoding="utf-8")
        except OSError:
            return ""

    def keep_notes(self, a: Agent) -> None:
        """Save the NOTES block of the agent's newest reply that has one."""
        found = next((n for m in reversed(a.messages) if m["role"] == "assistant" and (n := eco.extract(m["text"]))), "")
        if not found:
            return
        text = eco.add(self.project_notes(), f"- [{a.name}] {found}")
        if not self.limits.persist:
            self.notes_text = text
            return
        try:
            target = eco.path(self.store, self.workspace.path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        except OSError:
            pass  # a note is a saving, never worth failing a message for

    async def eco_before(self, a: Agent, m: dict) -> None:
        if not self.limits.eco or m.get("compact"):
            return
        text = m.get("send", m["text"])
        if a.role == "manager":
            if not m.get("report") and not text.startswith(eco.MANAGER_HINT):
                m["send"] = eco.MANAGER_HINT + "\n\n" + text
            return
        if m.get("eco"):
            return
        self.keep_notes(a)
        if a.session_id and (a.ctx_pct >= eco.RESET_PCT or a.ctx_tokens >= eco.RESET_TOKENS):
            if ad := self.adapters.pop(a.id, None):
                await ad.stop()
                ad.proc = None  # its late "process ended" must not mark the next message as failed
            a.session_id, a.ctx_tokens = None, 0
            self.note(f"eco: {a.name} starts a fresh session with the project note")
        if not a.session_id and (notes := self.project_notes()):
            text = "Project notes from earlier work (check files before relying on them):\n" + notes + "\n\nTask:\n" + text
        m["send"], m["eco"] = text + "\n\n" + eco.ASK, True

    def flush_reports(self, parent: str) -> None:
        """When no worker of this manager is busy, send it ONE combined report."""
        mgr = next((a for a in self.agents if a.name == parent and a.role == "manager"), None)
        ids = self.pending.get(parent)
        if not mgr or not ids:
            return
        workers = [w for w in self.agents if w.parent == parent]
        if self.limits.eco:
            for w in workers:
                if w.status != "working":
                    self.keep_notes(w)
        # an errored worker's queue will not run by itself, so it must not hold the report back
        if any(w.status == "working" or (w.queue and w.status != "error") or (w.turns == 0 and w.status == "idle")
               for w in workers if not w.limit_paused):
            return
        if self.over_budget():
            self.budget_note()
            return  # keep them pending: they go out once the budget is raised
        self.pending[parent] = set()
        fresh = self.manager_policy.fresh_workers([w for w in workers if w.id in ids])
        if fresh:
            self.auto_turn(mgr, build_report(fresh, self.agents, mgr, eco.REPORT_CHARS if self.limits.eco else 1200))
