"""Manager settings, handoffs, and quota-saving turn policy shared by both hosts."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from .manager import MANAGER_MODE, turn_text

DEFAULT_BACKEND, DEFAULT_MODEL = "agy", "gemini-pro-orchestrator"
MODELS = (DEFAULT_MODEL,)
BACKENDS = ("claude", "agy", "codex")
DEFAULTS = {"claude": "opus", "agy": DEFAULT_MODEL, "codex": ""}
CLAUDE_MODELS = ("opus", "sonnet", "haiku")
PREFERRED_MODEL = "gemini-4-neon-high"  # used when the account has it and the user never chose a model
SUMMARY = """Write a short handoff for a fresh manager session, at most 600 words.
Include goals, decisions, open tasks, live agents (names, backend, cwd, status),
important file/upload paths and unresolved questions. No actions or crewtop blocks.
This turn is for summarizing only. Live agents now:\n"""


class ManagerPolicy:
    def __init__(self, host, store: Path):
        self.host, self.store = host, store
        self.backend, self.model, self.auto_compact_pct = DEFAULT_BACKEND, DEFAULT_MODEL, 40
        self.compacting = False
        self.summarizing = False
        self.future = None
        self.above = False
        self.reports = {}
        try:
            data = json.loads((store / "manager-settings.json").read_text(encoding="utf-8"))
            if isinstance(data, dict) and "backend" not in data:  # written before there was a choice
                self.update({"backend": DEFAULT_BACKEND, "model": DEFAULT_MODEL,
                             "auto_compact_pct": data.get("auto_compact_pct", 40)})
            else:
                self.validate(data)
        except (OSError, ValueError, TypeError):
            pass

    def prefer(self, models):
        """Move off the built-in default to PREFERRED_MODEL; a saved choice (/manager-model) always wins."""
        if not (self.store / "manager-settings.json").exists() and self.backend == "agy" and PREFERRED_MODEL in models:
            self.model = PREFERRED_MODEL

    def view(self):
        return {"backend": self.backend, "backends": list(BACKENDS), "model": self.model,
                "models": list(dict.fromkeys([self.model, *{"agy": MODELS, "claude": CLAUDE_MODELS}.get(self.backend, ())])),
                "auto_compact_pct": self.auto_compact_pct}

    def validate(self, data):
        if not isinstance(data, dict):
            raise ValueError("settings must be an object")
        backend = data.get("backend", self.backend)
        model = data.get("model", self.model if backend == self.backend else DEFAULTS.get(backend, ""))
        pct = data.get("auto_compact_pct", self.auto_compact_pct)
        if backend not in BACKENDS:
            raise ValueError("manager backend must be claude, agy or codex")
        claude_named = isinstance(model, str) and any(name in model.casefold() for name in ("claude", *CLAUDE_MODELS))
        if not isinstance(model, str) or len(model) > 256 or (backend != "codex" and not model.strip()) \
                or claude_named != (backend == "claude"):
            raise ValueError("choose a model for the manager's backend (Claude models only with the claude backend)")
        if type(pct) is not int or not 0 <= pct <= 100:
            raise ValueError("auto_compact_pct must be an integer from 0 to 100")
        self.backend, self.model, self.auto_compact_pct = backend, model.strip(), pct

    def update(self, data):
        old = self.backend, self.model, self.auto_compact_pct
        try:
            self.validate(data)
            self.store.mkdir(parents=True, exist_ok=True)
            temp = self.store / "manager-settings.tmp"
            temp.write_text(json.dumps(self.view()), encoding="utf-8")
            temp.replace(self.store / "manager-settings.json")
        except Exception:
            self.backend, self.model, self.auto_compact_pct = old
            raise
        if old[2] != self.auto_compact_pct:
            self.above = False
        return self.view()

    def busy(self, a):
        return a.role == "manager" and (self.compacting or getattr(a, "_delivering", False))

    async def prepare(self, a):
        """Select before looking up an adapter; sessions cannot cross backends."""
        if a.role != "manager":
            return
        if a.backend != self.backend:
            if ad := self.host.adapters.pop(a.id, None):
                await ad.stop()
            if a.messages and not a.manager_handoff:
                a.manager_handoff = "Previous manager context:\n" + "\n".join(
                    m.get("text", "") for m in a.messages[-20:] if m["role"] in ("user", "assistant"))[-12000:]
            a.backend, a.model, a.session_id, a.ctx_tokens = self.backend, self.model, None, 0
        a.permission_mode = MANAGER_MODE[self.backend]

    def notice(self, a, text):
        m = a.add_message(role="info", text=text)
        if hasattr(self.host, "emit"):
            self.host.emit({"type": "message", "name": a.name, "msg": {
                "id": str(len(a.messages) - 1), "role": "result", "text": text, "ts": m["ts"]}})
        else:
            self.host.feed_upsert(m, self.host.who(a))
        self.host.save(a)

    async def before(self, a, m, ad):
        if a.role != "manager":
            return
        if getattr(ad, "_manager_model", a.model) != self.model:
            session = a.session_id
            if ad.running:
                await ad.stop()  # idle CLI only; resume the same conversation
            a.session_id, a.model = session, self.model
        ad._manager_model = self.model
        if m.get("compact"):
            self.summarizing = True
        if (handoff := getattr(a, "manager_handoff", "")) and not m.get("handoff"):
            m["send"] = "Manager handoff from the previous session:\n" + handoff + "\n\n" + m.get("send", m["text"])
            m["handoff"] = True

    def after(self, a, m):
        if m.get("handoff"):
            a.manager_handoff = ""

    def consume(self, a, ev):
        if a.role == "manager" and self.compacting and ev.kind in ("result", "exit"):
            if self.summarizing and self.future and not self.future.done():
                if ev.kind == "result" and not ev.data.get("is_error") and not ev.data.get("denials"):
                    self.future.set_result(turn_text(a))
                else:
                    self.future.set_exception(ValueError("manager handoff failed; old session retained"))
            return True
        return False

    async def compact(self, a):
        if self.busy(a) or getattr(a, "_manager_actions", False) or a.status == "working" or a.queue:
            raise ValueError("manager is busy; compact only between turns")
        await self.prepare(a)
        self.compacting = True
        self.summarizing = False
        self.future = asyncio.get_running_loop().create_future()
        old_session, old_status = a.session_id, a.status
        success = False
        try:
            self.notice(a, "Compacting manager context: preparing a handoff…")
            agents = [{k: getattr(w, k) for k in ("name", "backend", "cwd", "status")} for w in self.host.agents if w.parent == a.name]
            m = a.add_message(role="user", text=SUMMARY + json.dumps(agents), compact=True)
            await self.host.deliver(a, m)
            if a.status == "error":
                raise ValueError("could not send handoff request")
            summary = await asyncio.wait_for(self.future, 120)
            if not summary.strip() or len(summary) > 12000 or "```crewtop" in summary:
                raise ValueError("invalid handoff; old session retained")
            ad = self.host.adapter(a)
            await ad.stop()
            a.session_id, a.ctx_tokens, a.status = None, 0, "idle"
            a.manager_handoff = summary
            self.above = False
            success = True
            self.notice(a, "Manager compacted; the next turn starts a fresh session with the handoff.")
        except (Exception, asyncio.CancelledError) as e:
            a.session_id = old_session
            # A timed-out summarizer may still be running. Close only that CLI;
            # resuming the saved session preserves the conversation.
            if a.status == "working":
                await self.host.adapter(a).stop()
            a.status = old_status if old_status != "working" else "idle"
            self.notice(a, f"Manager compaction failed; old session retained: {e}")
            if isinstance(e, asyncio.CancelledError):
                raise
            raise ValueError(str(e)) from e
        finally:
            self.compacting, self.summarizing, self.future = False, False, None
            self.host.save(a)
            if a.queue and (success or a.status != "working"):
                self.host.spawn(self.host.deliver(a, a.queue.pop(0)))

    async def maybe_compact(self, a):
        pct = self.auto_compact_pct
        if pct and getattr(getattr(self.host, "limits", None), "eco", False) is True:
            from .eco import COMPACT_PCT
            pct = min(pct, COMPACT_PCT)
        if not pct or a.ctx_pct < pct:
            self.above = False
            return
        if self.above or self.compacting or a.status == "working" or a.queue:
            return
        self.above = True
        try:
            await self.compact(a)
        except ValueError:
            pass  # visible notice already recorded; retry only after a crossing

    def fresh_workers(self, workers):
        fresh = []
        for a in workers:
            # Billing/context counters and duplicate result/exit events add no
            # task information. Full text is compared before report truncation.
            info = next((m.get("text", "") for m in reversed(a.messages) if m["role"] == "info"), "") if a.status in ("waiting", "error") else ""
            value = (a.name, a.backend, a.model, a.cwd, a.status, a.limit_paused, turn_text(a), info)
            if not a.limit_paused and not value[-2] and not info.strip():
                continue
            if self.reports.get(a.id) != value:
                self.reports[a.id] = value
                fresh.append(a)
        return fresh
