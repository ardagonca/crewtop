"""Manager turn logic shared by both hosts (the TUI app and the web Hub), plus the opt-in limits.

A host provides: agents, store, spawn(coro), submit(agent, text), manager_policy, find/stop_agent/remove_agent/add_worker
(see manager.run_manager_actions) and the three hooks turns_used(mgr), add_turn(mgr), note(text).
"""
from __future__ import annotations

import json
import subprocess
import uuid
from pathlib import Path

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
    """~/.crewtop/limits.json: {"budget": tokens per run (0 = off), "worktree": bool, "context_windows": {model part: tokens}}."""

    def __init__(self, store: Path, persist: bool = True):
        self.path, self.persist = store / "limits.json", persist
        self.budget, self.worktree, self.context_windows = 0, False, {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.budget = max(0, int(data.get("budget", 0)))
            self.worktree = data.get("worktree") is True
            self.context_windows = {str(k): int(v) for k, v in data.get("context_windows", {}).items() if int(v) > 0}
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def save(self) -> None:
        if not self.persist:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"budget": self.budget, "worktree": self.worktree,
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
        if self.turns_used(mgr) >= MAX_AUTO_TURNS:
            self.note(f"♛ {mgr.name}: {MAX_AUTO_TURNS} automatic turns used up. Type something to continue.")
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
            errs = await run_manager_actions(self, mgr)
        finally:
            mgr._manager_actions = False
        if errs:
            self.auto_turn(mgr, REPORT_TAG + "\nACTION ERRORS (the other actions ran):\n- " + "\n- ".join(errs))
        self.after_actions()
        await self.manager_policy.maybe_compact(mgr)

    def after_actions(self) -> None:
        pass

    def flush_reports(self, parent: str) -> None:
        """When no worker of this manager is busy, send it ONE combined report."""
        mgr = next((a for a in self.agents if a.name == parent and a.role == "manager"), None)
        ids = self.pending.get(parent)
        if not mgr or not ids:
            return
        workers = [w for w in self.agents if w.parent == parent]
        # an errored worker's queue will not run by itself, so it must not hold the report back
        if any(w.status == "working" or (w.queue and w.status != "error") or (w.turns == 0 and w.status == "idle")
               for w in workers):
            return
        if self.over_budget():
            self.budget_note()
            return  # keep them pending: they go out once the budget is raised
        self.pending[parent] = set()
        fresh = self.manager_policy.fresh_workers([w for w in workers if w.id in ids])
        if fresh:
            self.auto_turn(mgr, build_report(fresh, self.agents, mgr))
