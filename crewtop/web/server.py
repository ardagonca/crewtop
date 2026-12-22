"""Local web panel: aiohttp API over the same adapters/Agent/manager policy the TUI uses. 127.0.0.1 only, token + cookie auth."""
from __future__ import annotations

import asyncio
import errno
import json
import logging
import os
import re
import secrets
import mimetypes
import functools
import gzip
from email.utils import formatdate
from stat import S_ISREG
import shutil
import socket
import sys
import time
from collections import deque
from contextlib import ExitStack
from pathlib import Path

from aiohttp import WSMsgType, web

from ..adapters import AgyAdapter, ClaudeCodeAdapter, CodexAdapter, DemoAdapter
from ..agent import BACKENDS, REPORT_TAG, STORE, Agent
from ..app import CrewtopApp, NEXT_MODE
from .. import uploads
from ..workspace import Workspace, manager_message
from ..manager_policy import ManagerPolicy
from ..office import agent_color
from ..quota import Quota
from ..core import Limits, ManagerCore
from ..manager import REPLACEABLE, agy_models, MANAGER_MODE, build_prompt, codex_models
from ..skills import expand, load as load_skills

STATIC = Path(__file__).parent / "static"
COOKIE = "crewtop_auth"
MODELS = {"claude": ["haiku", "sonnet", "opus"], "agy": [], "codex": []}
NAME_OK = re.compile(r"^[\w.-]{1,24}$")
try:
    import psutil
except ImportError:  # net numbers stay 0
    psutil = None


def flatten(a: Agent) -> list[dict]:
    """Agent messages → feed items {id, role: user|agent|tool|result|error, text, ts}."""
    out = []
    for i, m in enumerate(a.messages):
        out += item(i, m)
    return out


def feed_page(a: Agent | None, query) -> list[dict]:
    """Keep legacy feeds intact; page backwards using exclusive item IDs."""
    limit = query.get("limit")
    before = query.get("before")
    if limit is not None and (not limit.isdecimal() or not 1 <= int(limit) <= 10000):
        raise ValueError("limit must be an integer from 1 to 10000")
    if before is not None and not re.fullmatch(r"[0-9]{1,12}r?", before):
        raise ValueError("before must be a feed item id")
    if a is None:
        return []
    if limit is None and before is None:
        return flatten(a)
    end = min(len(a.messages), int(before.rstrip("r")) + 1) if before else len(a.messages)
    out = []
    for i in range(end - 1, -1, -1):
        for row in reversed(item(i, a.messages[i])):
            if before and i == int(before.rstrip("r")) and (not before.endswith("r") or row["id"] == before):
                continue
            out.append(row)
            if limit is not None and len(out) >= int(limit):
                return out[::-1]
    return out[::-1]


@functools.lru_cache(maxsize=64)
def static_bytes(path: str, mtime: int, size: int):
    data = Path(path).read_bytes()
    return data, gzip.compress(data, mtime=0)


def item(i: int, m: dict) -> list[dict]:
    ts, r = m.get("ts", 0), m["role"]
    if r == "tool":
        s = json.dumps(m["input"], ensure_ascii=False)[:300]
        out = [{"id": str(i), "role": "tool", "text": f"{m['name']} {s}", "ts": ts}]
        if m.get("result") is not None:
            out.append({"id": f"{i}r", "role": "error" if m.get("error") else "result", "text": str(m["result"])[:2000], "ts": m.get("t1", ts)})
        return out
    if r == "info":
        bad = m["text"].startswith(("error", "process exited", "could not", "permission"))
        return [{"id": str(i), "role": "error" if bad else "result", "text": m["text"], "ts": ts}]
    return [{"id": str(i), "role": "agent" if r == "assistant" else "user", "text": m["text"], "ts": ts,
             "attachments": m.get("attachments", [])}]


def permission_view(a: Agent) -> dict:
    if a.status != "waiting" or a.role == "manager":
        a._web_wait = None
        return {}
    # Runtime-only, so a replacement worker never inherits a previous approval.
    key = (a.id, a.turns, a.backend, a.permission_mode)
    wait = getattr(a, "_web_wait", None)
    if not wait or wait[0] != key:
        a._web_wait = wait = (key, secrets.token_urlsafe(24))
    mode = NEXT_MODE.get(a.backend, {}).get(a.permission_mode)
    return {"waiting_id": wait[1], "next_mode": mode,
            "allow_disabled_reason": None if mode else "No safe permission step is available."}


def view(a: Agent, limit: int = 0) -> dict:
    task = next((m["text"] for m in a.messages if m["role"] == "user" and not m.get("report")), "")
    return {**permission_view(a), "name": a.name, "backend": a.backend, "model": a.model, "mode": a.permission_mode, "cwd": a.cwd, "status": a.status,
            "agent_limit": limit, "limit_paused": a.limit_paused, "limit_warned": a.limit_warned,
            "limit_at": a.limit_start + limit if limit else 0, "queued": len(a.queue),
            "tokens": a.total_tokens, "cost": None if a.backend in NO_COST else a.cost, "task": task, "color": agent_color(a.name)}


def new_spec(d: dict, cwd: str, agents: list[Agent]) -> tuple[dict, Agent | None]:
    """Validate POST /api/agents → (Agent kwargs, finished agent of the same name to replace). Raises ValueError."""
    name, backend = str(d.get("name", "")), d.get("backend", "claude")
    if not NAME_OK.match(name):
        raise ValueError("bad name (letters, digits, - _ . up to 24)")
    if backend not in BACKENDS:
        raise ValueError("bad backend")
    mode = d.get("mode") or BACKENDS[backend][0]
    if mode not in BACKENDS[backend]:
        raise ValueError("bad mode")
    folder = Path(cwd) / Path(d.get("cwd") or ".").expanduser()
    if not folder.is_dir():
        raise ValueError("cwd is not a folder")
    old = next((a for a in agents if a.name.lower() == name.lower()), None)
    if old and (old.role == "manager" or old.limit_paused or old.status not in REPLACEABLE):
        raise ValueError("name exists and is still active")
    return dict(name=name, backend=backend, model=str(d.get("model") or ""), permission_mode=mode, cwd=str(folder.resolve()), status="idle"), old


log = logging.getLogger("crewtop.agents")
_COL = {"error": "31", "idle": "32", "working": "33", "waiting": "35", "stopped": "90"}


def _c(s: str, code: str) -> str:
    return f"\033[{code}m{s}\033[0m" if sys.stdout.isatty() else s


def _short(s, n: int = 120) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1] + "…"


def log_event(a: Agent, ev, before: str) -> None:
    """One concise terminal line per event (state change, output, tool call, result)."""
    k, d, tag = ev.kind, ev.data, _c(f"[{a.name}]", "36")
    if k == "text":
        for ln in d["text"].splitlines():  # streamed chunks: partial lines may split across calls
            if ln.strip():
                log.info("%s %s", tag, _short(ln))
    elif k == "tool_use":
        log.info("%s tool %s %s", tag, d["name"], _short(d["input"], 80))
    elif k == "tool_result" and d["is_error"]:
        log.info("%s tool error %s", tag, _short(d["content"], 80))
    elif k == "result":
        log.info("%s stop tokens=%d cost=$%.4f", tag, a.total_tokens, a.cost)
    if a.status != before:
        log.info("%s state %s -> %s", tag, before, _c(a.status, _COL.get(a.status, "0")))


class Base:
    """What the routes need from a host: agents, find, view, socket push, usage. Hub (standalone) and Bridge (inside the TUI) extend it."""
    agents: list[Agent]

    def __init__(self):
        self.socks: set[web.WebSocketResponse] = set()
        self._stream_pending = {}
        self._stream_timer = None
        self._push_lock = asyncio.Lock()
        self._net0 = psutil.net_io_counters() if psutil else None
        self.quota, self.quota_sent = None, None

    def claude_quota(self) -> tuple[dict, float]:
        """(windows, when) of claude's last rate_limit_event; Hub records it, Bridge reads the TUI's copy."""
        return {}, 0

    async def quota_get(self) -> dict:
        if self.quota is None:
            self.quota = Quota(self.claude_quota, demo=self.demo)
        return await self.quota.get()

    def view(self, a: Agent) -> dict:
        return view(a, self.limits.agent_limit if a.role != "manager" else 0)

    def find(self, name: str) -> Agent | None:
        return next((a for a in self.agents if a.name.lower() == name.lower()), None)

    async def push(self, obj: dict) -> None:
        async with self._push_lock:
            for ws in list(self.socks):
                try:
                    await ws.send_json(obj)
                except ConnectionError:
                    self.socks.discard(ws)

    def flush_stream(self) -> None:
        if self._stream_timer is not None:
            self._stream_timer.cancel()
            self._stream_timer = None
        pending, self._stream_pending = self._stream_pending, {}
        if pending and self.socks:
            async def send():
                for obj in pending.values():
                    await self.push(obj)
            self.spawn(send())

    def emit_stream(self, obj: dict) -> None:
        if not self.socks:
            self.emit(obj)
            return
        self._stream_pending[(obj["name"], obj["msg"]["id"])] = obj
        if self._stream_timer is None:
            self._stream_timer = asyncio.get_running_loop().call_later(.1, self.flush_stream)

    def emit(self, obj: dict) -> None:
        if self.socks:
            self.flush_stream()
            self.spawn(self.push(obj))

    def usage(self) -> dict:
        net = psutil.net_io_counters() if psutil else None
        return {"tokens": sum(a.total_tokens for a in self.agents), "cost": sum(a.cost for a in self.agents),
                "net_down": net.bytes_recv - self._net0.bytes_recv if net else 0, "net_up": net.bytes_sent - self._net0.bytes_sent if net else 0,
                "net_rate": 0}


class Hub(ManagerCore, Base):
    # Run the terminal's F8 flow against this host's adapters, save and submit.
    allow = CrewtopApp.allow
    set_mode = CrewtopApp.set_mode
    say = staticmethod(log.info)

    claude_q: tuple[dict, float] = ({}, 0)

    def claude_quota(self):
        return self.claude_q

    def __init__(self, demo: bool = False, store: Path = STORE, cwd: str | None = None):
        super().__init__()
        self.demo, self.store, self.cwd = demo, store, cwd or os.getcwd()
        self.workspace = Workspace(self.cwd, self.store)
        self.manager_policy = ManagerPolicy(self, self.store)
        self.limits = Limits(self.store, persist=not demo)
        Agent.context_windows = self.limits.context_windows
        self.agents: list[Agent] = []
        self.adapters: dict[str, object] = {}
        self.pending: dict[str, set[str]] = {}
        self.auto = 0
        self.manager: Agent | None = None
        self._tasks: set[asyncio.Task] = set()

    def spawn(self, coro) -> None:
        t = asyncio.create_task(coro)
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    def adapter(self, a: Agent):
        if a.id not in self.adapters:
            cb = lambda ev, a=a: self.handle(a, ev)  # noqa: E731
            cls = {"agy": AgyAdapter, "codex": CodexAdapter}.get(a.backend, ClaudeCodeAdapter)
            self.adapters[a.id] = DemoAdapter(a, cb) if self.demo else cls(a, cb)
        return self.adapters[a.id]

    def save(self, a: Agent) -> None:
        if not self.demo:
            a.project = a.project or self.cwd
            a.save(self.store)

    def handle(self, a: Agent, ev) -> None:
        if ev.kind == "quota":
            self.claude_q = (ev.data["windows"], time.time())
            return
        before, tokens = a.status, a.total_tokens
        m = a.apply(ev)
        self.count_tokens(a, tokens)
        log_event(a, ev, before)
        if a not in self.agents:
            return
        if ev.kind == "result":
            self.check_agent_limit(a)
        if m is not None:
            i = next(i for i in range(len(a.messages) - 1, -1, -1) if a.messages[i] is m)
            for it in item(i, m):
                (self.emit_stream if ev.kind == "text" else self.emit)({"type": "message", "name": a.name, "msg": it})
        if ev.kind != "text":
            self.emit({"type": "agent", "agent": self.view(a)})
        if self.manager_policy.consume(a, ev):
            self.save(a)
            return
        if ev.kind in ("result", "exit"):
            self.save(a)
            if ev.kind == "result":
                self.next_task(a)
        if ev.kind == "result" and a.role == "manager" and a.status != "error":
            a._manager_actions = True
            self.spawn(self.run_actions(a))
        if a.parent and ev.kind in ("result", "exit"):
            if a.status != "stopped":
                self.pending.setdefault(a.parent, set()).add(a.id)
            self.flush_reports(a.parent)

    async def submit(self, a: Agent, text: str, attachments: list[dict] | None = None) -> None:
        m = a.add_message(role="user", text=text)
        if attachments:
            m["attachments"], m["upload_files"] = uploads.public(attachments), attachments
        if text.startswith(REPORT_TAG):
            m["report"] = True
        if (sent := expand(text, load_skills(self.store))) is not None:  # "/review ..." → skill prompt
            m["send"] = sent
        self.emit({"type": "message", "name": a.name, "msg": item(len(a.messages) - 1, m)[0]})
        if (m := self.queue_task(a, m)) is None:
            self.emit({"type": "agent", "agent": self.view(a)})
            return
        await self.deliver(a, m)

    async def deliver(self, a: Agent, m: dict) -> None:
        a._delivering = True
        try:
            await self.manager_policy.prepare(a)
            await self.eco_before(a, m)
            ad = self.adapter(a)
            await self.manager_policy.before(a, m, ad)
            if not ad.running:
                await ad.start(resume=a.session_id)
            a.status = "working"
            self.emit({"type": "agent", "agent": self.view(a)})

            await uploads.deliver(ad, manager_message(a, m.get("send", m["text"]), self.workspace), m.get("upload_files", []))
            self.manager_policy.after(a, m)
        except Exception as e:  # missing CLI / bad cwd: never leave the agent stuck "working"
            a.status = "error"
            message = a.add_message(role="info", text=f"error ({a.backend}): {e}")
            self.emit({"type": "message", "name": a.name, "msg": item(len(a.messages) - 1, message)[0]})
            self.emit({"type": "agent", "agent": self.view(a)})
        finally:
            a._delivering = False

    async def stop_agent(self, a: Agent) -> None:
        a.status, a.queue, a.limit_paused = "stopped", [], False
        if ad := self.adapters.get(a.id):
            await ad.stop()
        self.emit({"type": "agent", "agent": self.view(a)})

    async def remove_agent(self, a: Agent) -> None:
        await self.stop_agent(a)
        self.agents.remove(a)
        self.adapters.pop(a.id, None)
        if not self.demo:
            a.delete_file(self.store)
        self.emit({"type": "removed", "name": a.name})

    async def create(self, d: dict) -> Agent:
        files = uploads.resolve(d.get("attachments", []))
        kw, old = new_spec(d, self.cwd, self.agents)
        if old:
            await self.remove_agent(old)
        a = Agent(**kw)
        self.agents.append(a)
        log.info("%s spawned backend=%s model=%s", _c(f"[{a.name}]", "36"), a.backend, a.model or "default")
        self.save(a)
        self.emit({"type": "agent", "agent": self.view(a)})
        if str(d.get("task", "")).strip() or files:
            self.spawn(self.submit(a, str(d.get("task", "")), files))
        return a

    # -- manager (same protocol as the TUI: ```crewtop blocks, one combined report)
    async def ensure_manager(self) -> Agent:
        if self.manager is None:
            models = [] if self.demo else await asyncio.to_thread(agy_models)
            self.manager_policy.prefer(models)
            self.manager = Agent(name="manager", cwd=self.cwd, backend=self.manager_policy.backend, model=self.manager_policy.model, role="manager", status="idle", permission_mode=MANAGER_MODE[self.manager_policy.backend],
                                 system_prompt=build_prompt(models, self.cwd, [] if self.demo else codex_models()))
            self.agents.insert(0, self.manager)
        return self.manager

    def add_worker(self, kw: dict, act: dict) -> Agent:
        w = Agent(**kw)
        self.agents.append(w)
        self.save(w)
        self.emit({"type": "agent", "agent": self.view(w)})
        return w

    def reset_auto(self) -> None:
        self.auto = 0

    # hooks for ManagerCore (run_actions, flush_reports)
    def turns_used(self, mgr: Agent) -> int:
        return self.auto

    def add_turn(self, mgr: Agent) -> None:
        self.auto += 1

    def limit_notice(self, a: Agent, text: str) -> None:
        log.info("%s: %s", a.name, text)
        self.manager_policy.notice(a, text)

    def note(self, text: str) -> None:
        log.info(text)
        if self.manager:
            self.manager_policy.notice(self.manager, text)

    async def close(self) -> None:
        await asyncio.gather(*(ad.stop() for ad in self.adapters.values()), return_exceptions=True)
        for a in self.agents:
            self.save(a)


class Bridge(Base):
    """The panel's view of a running TUI: the same Agent objects, adapters, manager chat and action policy. The app calls on_event/sync."""

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.workspace = app.workspace
        self.known = {a.id: self.view(a) for a in app.agents}  # last view pushed per agent
        self.seen = {a.id: len(a.messages) for a in app.agents}  # messages already pushed per agent

    limits = property(lambda s: s.app.limits)
    demo = property(lambda s: s.app.demo)
    claude_quota = lambda s: (s.app.quota["claude"], s.app.quota_at)  # noqa: E731
    agents = property(lambda s: s.app.agents)
    manager = property(lambda s: s.app.manager)
    manager_policy = property(lambda s: s.app.manager_policy)
    cwd = property(lambda s: str(s.app.root))
    spawn = property(lambda s: s.app.spawn)

    async def submit(self, a: Agent, text: str, attachments: list[dict] | None = None) -> None:
        if attachments:
            await self.app.submit(a, text, attachments)
        else:
            await self.app.submit(a, text)
        self.sync()

    async def stop_agent(self, a: Agent) -> None:
        await self.app.stop_agent(a)
        self.sync()

    def on_event(self, a: Agent, ev, m: dict | None) -> None:
        """Called by the TUI after it applied an adapter event: push it immediately (sync() catches everything else)."""
        if m is not None and self.socks:
            i = next(i for i in range(len(a.messages) - 1, -1, -1) if a.messages[i] is m)
            for it in item(i, m):
                (self.emit_stream if ev.kind == "text" else self.emit)({"type": "message", "name": a.name, "msg": it})
            self.seen[a.id] = max(self.seen.get(a.id, 0), len(a.messages))
        if ev.kind != "text":
            self.known[a.id] = v = self.view(a)
            self.emit({"type": "agent", "agent": v})

    def sync(self) -> None:
        """Push what the TUI changed on its own (new/removed/stopped agents, messages typed in the TUI)."""
        live = {a.id: a for a in self.app.agents}
        for i in [i for i in self.known if i not in live]:
            self.emit({"type": "removed", "name": self.known.pop(i)["name"]})
            self.seen.pop(i, None)
        for a in live.values():
            if self.known.get(a.id) != (v := self.view(a)):
                self.known[a.id] = v
                self.emit({"type": "agent", "agent": v})
            for i in range(self.seen.get(a.id, 0), len(a.messages)):
                for it in item(i, a.messages[i]):
                    self.emit({"type": "message", "name": a.name, "msg": it})
            self.seen[a.id] = len(a.messages)

    async def create(self, d: dict) -> Agent:
        files = uploads.resolve(d.get("attachments", []))
        kw, old = new_spec(d, self.cwd, self.agents)
        if old:
            await self.remove_agent(old)
        a = Agent(**kw)
        self.app.agents.append(a)
        self.app.save(a)
        self.app.say(f"web: agent created {a.name} [{a.backend}] ({a.cwd})")
        self.app.refresh_ui()
        if str(d.get("task", "")).strip() or files:
            self.spawn(self.submit(a, str(d.get("task", "")), files))
        self.sync()
        return a

    async def remove_agent(self, a: Agent) -> None:
        await self.app.remove_agent(a)
        self.app.refresh_ui()
        self.sync()

    async def ensure_manager(self) -> Agent:
        if not self.app.manager:
            await self.app.make_manager()
        return self.app.manager

    def reset_auto(self) -> None:
        if m := self.app.manager:
            self.app.auto[m.id] = 0

    async def close(self) -> None:  # the app stops its own adapters and saves its agents
        pass


# --- stats --------------------------------------------------------------
NO_COST = ("agy", "codex")  # these CLIs report no cost: null, not 0


class Stats:
    """/api/stats: per-agent rows (stopped and removed agents of this run stay), per-backend totals, a bounded token/cost history."""
    MAX_ROWS, MAX_HISTORY = 200, 360

    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.history: deque = deque(maxlen=self.MAX_HISTORY)

    @staticmethod
    def row(a: Agent) -> dict:
        return {"name": a.name, "backend": a.backend, "model": a.model or None, "status": a.status, "tokens": a.total_tokens,
                "cost": None if a.backend in NO_COST else a.cost, "ctx_pct": a.ctx_pct if a.ctx_tokens else None, "turns": a.turns,
                "started_at": a.created, "active_seconds": a.duration_ms / 1000 if a.duration_ms else None}

    def snapshot(self, agents: list[Agent]) -> dict:
        live = {a.id: self.row(a) for a in agents}
        for i, r in self.rows.items():
            if i not in live:
                live[i] = {**r, "status": "stopped"}  # removed from the panel, but it still counted this run
        self.rows = dict(list(live.items())[-self.MAX_ROWS:])
        rows = list(self.rows.values())

        def cost(rs):
            known = [r["cost"] for r in rs if r["cost"] is not None]
            return sum(known) if known else None

        by = [{"backend": b, "agents": len(rs), "tokens": sum(r["tokens"] for r in rs), "cost": cost(rs)}
              for b in sorted({r["backend"] for r in rows}) for rs in [[r for r in rows if r["backend"] == b]]]
        return {"totals": {"tokens": sum(r["tokens"] for r in rows), "cost": cost(rows), "agents": len(rows),
                           "working": sum(r["status"] == "working" for r in rows)},
                "by_backend": by, "agents": rows, "history": list(self.history)}

    def sample(self, st: dict) -> dict:
        """Append a history point when the totals moved."""
        t = st["totals"]
        if not self.history or (self.history[-1]["tokens"], self.history[-1]["cost"]) != (t["tokens"], t["cost"]):
            self.history.append({"ts": time.time(), "tokens": t["tokens"], "cost": t["cost"]})
            st["history"] = list(self.history)
        return st


# --- HTTP ---------------------------------------------------------------
def make_app(hub: Hub, token: str, port: int) -> web.Application:
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    workspace_lock = asyncio.Lock()

    @web.middleware
    async def guard(req: web.Request, handler):
        if req.headers.get("Host") not in hosts:
            raise web.HTTPForbidden(text="bad host")
        if (o := req.headers.get("Origin")) is not None and o not in {f"http://{h}" for h in hosts}:
            raise web.HTTPForbidden(text="bad origin")
        fresh = req.query.get("t")
        if req.path == "/" and req.method == "GET" and fresh and secrets.compare_digest(fresh, token):
            resp = await handler(req)
            resp.set_cookie(COOKIE, token, httponly=True, samesite="Strict", path="/")
            return resp
        if req.path.startswith(("/api", "/ws")):
            if not secrets.compare_digest(req.cookies.get(COOKIE, ""), token):
                raise web.HTTPUnauthorized(text="unauthorized")
        elif not secrets.compare_digest(req.cookies.get(COOKIE, ""), token):
            raise web.HTTPUnauthorized(text="open the URL printed by crewtop (with ?t=...)")  # static files need the cookie too
        return await handler(req)

    @web.middleware
    async def json_errors(req, handler):
        try:
            return await handler(req)
        except web.HTTPException as e:
            if req.path.startswith("/api/"):
                return web.json_response({"error": e.text}, status=e.status)
            raise
        except (ValueError, TypeError) as e:
            if req.path.startswith("/api/"):
                return web.json_response({"error": str(e)}, status=400)
            raise

    async def upload(req):
        if req.content_type != "multipart/form-data":
            raise web.HTTPBadRequest(text="multipart/form-data with a file field is required")
        reader = await req.multipart()
        folder = None
        result = None
        try:
            async for part in reader:
                if part.name != "file" or not part.filename or result is not None:
                    raise web.HTTPBadRequest(text="expected one multipart file field named file")
                ident, name = secrets.token_hex(16), uploads.safe_name(part.filename)
                folder = uploads.UPLOADS / ident
                folder.mkdir(parents=True, exist_ok=False)
                size = 0
                with (folder / name).open("xb") as stream:
                    while chunk := await part.read_chunk(64 * 1024):
                        size += len(chunk)
                        if size > uploads.MAX_UPLOAD:
                            raise web.HTTPRequestEntityTooLarge(max_size=uploads.MAX_UPLOAD, actual_size=size)
                        stream.write(chunk)
                result = {"id": ident, "name": name, "size": size,
                          "mime": mimetypes.guess_type(name)[0] or "application/octet-stream"}
                (folder / "meta.json").write_text(json.dumps(result), encoding="utf-8")
            if result is None:
                raise web.HTTPBadRequest(text="missing multipart file field")
            return web.json_response(result)
        except BaseException:
            if folder is not None:
                shutil.rmtree(folder)
            raise

    async def upload_delete(req):
        ident = req.match_info["id"]
        uploads.resolve([ident])
        shutil.rmtree(uploads.UPLOADS / ident)
        return web.json_response({"ok": True})

    async def fs(req):
        return await asyncio.to_thread(fs_sync, req)

    def fs_sync(req):
        try:
            path = Path(req.query.get("path") or Path.home()).expanduser().resolve()
            dirs = sorted(({"name": p.name, "path": str(p.resolve())} for p in path.iterdir() if p.is_dir()),
                          key=lambda p: p["name"].casefold())
            drives = [f"{c}:/" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if Path(f"{c}:/").is_dir()] if os.name == "nt" else ["/"]
            return web.json_response({"path": str(path), "parent": str(path.parent) if path.parent != path else None,
                                      "dirs": dirs, "drives": drives})
        except FileNotFoundError:
            raise web.HTTPNotFound(text="folder does not exist")
        except NotADirectoryError:
            raise web.HTTPBadRequest(text="path is not a folder")
        except PermissionError:
            raise web.HTTPForbidden(text="folder access denied")
        except OSError:
            raise web.HTTPBadRequest(text="cannot list folder")

    async def skills(req):
        from ..discovery import discover
        cwd = req.query.get("cwd") or hub.cwd
        async with skills_lock:
            if cwd not in skills_cache or time.monotonic() - skills_cache[cwd][0] >= 60:
                data = await asyncio.to_thread(discover, cwd)
                if len(skills_cache) >= 16:
                    skills_cache.pop(next(iter(skills_cache)))
                skills_cache[cwd] = (time.monotonic(), data)
            return web.json_response(skills_cache[cwd][1])

    async def workspace_get(req):
        return web.json_response(await asyncio.to_thread(hub.workspace.view))

    async def workspace_post(req):
        d = await body(req)
        async with workspace_lock:
            try:
                await asyncio.to_thread(hub.workspace.switch, d.get("path"))
            except OSError:
                raise web.HTTPBadRequest(text="could not persist workspace")
            if isinstance(hub, Bridge):
                hub.app.workspace_switched()
            else:
                hub.cwd = str(hub.workspace.path)
            workspace = await asyncio.to_thread(hub.workspace.view)
            await hub.push({"type": "workspace", "workspace": workspace})
        return web.json_response(workspace)

    async def workspace_changes(req):
        return web.json_response(await asyncio.to_thread(hub.workspace.cached_changes))

    async def workspace_diff(req):
        try:
            data = await asyncio.to_thread(hub.workspace.diff, req.query.get("path", ""))
        except OSError:
            raise web.HTTPBadRequest(text="Git diff unavailable; folder may not be a Git repository")
        return web.json_response(data)

    async def body(req) -> dict:
        try:
            d = await req.json()
        except ValueError:
            raise web.HTTPBadRequest(text="bad json")
        if not isinstance(d, dict):
            raise web.HTTPBadRequest(text="object expected")
        return d

    def agent_or_404(req) -> Agent:
        a = hub.find(req.match_info["name"])
        if a is None or a.role == "manager":
            raise web.HTTPNotFound()
        return a

    async def meta(req):
        models = {**MODELS, "agy": await asyncio.to_thread(agy_models) if not hub.demo else []}
        return web.json_response({"backends": models, "modes": {b: list(m) for b, m in BACKENDS.items()}})

    async def agents(req):
        return web.json_response([hub.view(a) for a in hub.agents if a.role != "manager" and (a.limit_paused or a.status != "stopped" or req.query.get("stopped") == "1")])

    async def create(req):
        try:
            a = await hub.create(await body(req))
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e))
        return web.json_response(hub.view(a), status=201)

    async def send(req):
        a, d = agent_or_404(req), await body(req)
        files = uploads.resolve(d.get("attachments", []))
        if not str(d.get("text", "")).strip() and not files:
            raise web.HTTPBadRequest(text="empty text")
        hub.spawn(hub.submit(a, str(d.get("text", "")), files))
        return web.json_response({"ok": True})

    async def permission(req):
        d = await body(req)
        a = agent_or_404(req)
        decision, waiting_id = d.get("decision"), d.get("waiting_id")
        if decision not in ("allow", "deny") or not isinstance(waiting_id, str) or not waiting_id:
            raise web.HTTPBadRequest(text="expected allow or deny and a waiting_id")
        pending = permission_view(a)
        if pending.get("waiting_id") != waiting_id:
            raise web.HTTPConflict(text="worker is no longer waiting for this decision")
        if decision == "allow" and not pending["next_mode"]:
            raise web.HTTPConflict(text=pending["allow_disabled_reason"])

        # Consume before the first await, including while the old adapter stops.
        a._web_wait = None
        host = hub.app if isinstance(hub, Bridge) else hub
        if decision == "allow":
            await host.allow(a.name)
        else:
            a.status = "idle"
            host.save(a)
        if isinstance(hub, Bridge):
            host.refresh_ui()
            hub.sync()
        else:
            hub.emit({"type": "agent", "agent": hub.view(a)})
        return web.json_response({"ok": True, "agent": hub.view(a)})

    async def continue_agent(req):
        a = agent_or_404(req)
        host = hub.app if isinstance(hub, Bridge) else hub
        if not await host.continue_agent(a):
            raise web.HTTPConflict(text="agent is not paused by the token limit")
        if isinstance(hub, Bridge):
            host.refresh_ui()
            hub.sync()
        else:
            hub.emit({"type": "agent", "agent": hub.view(a)})
        return web.json_response({"ok": True, "agent": hub.view(a)})

    async def stop(req):
        await hub.stop_agent(agent_or_404(req))
        return web.json_response({"ok": True})

    async def delete(req):
        await hub.remove_agent(agent_or_404(req))
        return web.json_response({"ok": True})

    async def feed(req):
        return web.json_response(feed_page(agent_or_404(req), req.query))

    async def usage(req):
        return web.json_response(hub.usage())

    async def quota_route(req):
        return web.json_response(await hub.quota_get())

    async def stats_get(req):
        return web.json_response(stats.sample(stats.snapshot(hub.agents)))

    async def mgr_get(req):
        return web.json_response(feed_page(hub.manager, req.query))

    async def mgr_post(req):
        d = await body(req)
        files = uploads.resolve(d.get("attachments", []))
        if not str(d.get("text", "")).strip() and not files:
            raise web.HTTPBadRequest(text="empty text")
        m = await hub.ensure_manager()
        hub.reset_auto()
        hub.spawn(hub.submit(m, str(d.get("text", "")), files))
        return web.json_response({"ok": True})

    async def manager_settings_get(req):
        return web.json_response(hub.manager_policy.view())

    async def manager_settings_post(req):
        data = await body(req)
        return web.json_response(hub.manager_policy.update(data))

    async def manager_compact(req):
        manager = hub.manager
        if manager is None:
            raise web.HTTPBadRequest(text="no manager")
        if hub.manager_policy.busy(manager) or getattr(manager, "_manager_actions", False) or manager.status == "working" or manager.queue:
            raise web.HTTPConflict(text="manager is busy; compact only between turns")
        host = hub.app if isinstance(hub, Bridge) else hub
        try:
            await host.manager_policy.compact(manager)
        except ValueError as e:
            raise web.HTTPBadGateway(text=str(e))
        if isinstance(hub, Bridge):
            hub.sync()
        return web.json_response({"ok": True})

    async def ws(req):
        s = web.WebSocketResponse(heartbeat=30)
        await s.prepare(req)
        hub.socks.add(s)
        try:
            async for msg in s:
                if msg.type == WSMsgType.ERROR:
                    break
        finally:
            hub.socks.discard(s)
        return s

    async def index(req):
        path = (STATIC / (req.match_info.get("asset") or "index.html")).resolve()
        if not path.is_relative_to(STATIC.resolve()):
            raise web.HTTPNotFound()
        try:
            stat = await asyncio.to_thread(path.stat)
            if not S_ISREG(stat.st_mode):
                raise web.HTTPNotFound()
            if "Range" in req.headers:
                return web.FileResponse(path)
            data, compressed = await asyncio.to_thread(static_bytes, str(path), stat.st_mtime_ns, stat.st_size)
        except OSError:
            raise web.HTTPNotFound()
        encodings = [v.strip().split(";") for v in req.headers.get("Accept-Encoding", "").lower().split(",")]
        compress = any(v[0] == "gzip" and not any(re.fullmatch(r"q=0(?:\.0*)?", p.strip()) for p in v[1:]) for v in encodings)
        tag = f"{stat.st_mtime_ns:x}-{stat.st_size:x}" + ("-gzip" if compress else "")
        headers = {"ETag": f'"{tag}"', "Vary": "Accept-Encoding",
                   "Last-Modified": formatdate(stat.st_mtime, usegmt=True)}
        if req.if_none_match and any(t.value in (tag, "*") for t in req.if_none_match):
            return web.Response(status=304, headers=headers)
        if not req.if_none_match and req.if_modified_since and req.if_modified_since.timestamp() >= int(stat.st_mtime):
            return web.Response(status=304, headers=headers)
        if compress:
            headers["Content-Encoding"] = "gzip"
        return web.Response(body=compressed if compress else data, headers=headers,
                            content_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")

    stats = Stats()
    skills_cache = {}
    skills_lock = asyncio.Lock()

    async def stats_loop(app):
        async def changes_run():
            last = None
            while True:
                if hub.socks:
                    revision = hub.workspace.revision
                    changes = await asyncio.to_thread(hub.workspace.cached_changes)
                    if revision == hub.workspace.revision and changes != last and hub.socks:
                        last = changes
                        await hub.push({"type": "changes", "changes": changes})
                else:
                    last = None
                await asyncio.sleep(3)
        async def run():  # push {type: stats} at most every 2 s, only when it changed
            last = None
            while True:
                st = stats.sample(stats.snapshot(hub.agents))
                if st != last and hub.socks:
                    last = st
                    await hub.push({"type": "stats", "stats": st})
                await asyncio.sleep(2)
        async def quota_run():  # push {type: quota} when it changed; Quota re-reads codex/agy at most once a minute, off-loop
            while True:
                q = await hub.quota_get()
                key = [(p["available"], p["windows"], p["note"]) for p in q["providers"]]  # not updated_at: agy's changes every fetch
                if key != hub.quota_sent and hub.socks:
                    hub.quota_sent = key
                    await hub.push({"type": "quota", "quota": q})
                await asyncio.sleep(2)  # cheap: Quota caches the slow sources for 60 s
        t, t2, t3 = asyncio.create_task(run()), asyncio.create_task(quota_run()), asyncio.create_task(changes_run())
        yield
        t.cancel()
        t2.cancel()
        t3.cancel()
        await asyncio.gather(t, t2, t3, return_exceptions=True)

    # Establish the upload-only workspace before any streaming CLI starts,
    # including agents that receive their first attachment on a later turn.
    uploads.UPLOADS.mkdir(parents=True, exist_ok=True)
    app = web.Application(middlewares=[json_errors, guard])
    app.cleanup_ctx.append(stats_loop)
    app.add_routes([
        web.get("/api/manager/settings", manager_settings_get), web.post("/api/manager/settings", manager_settings_post),
        web.post("/api/manager/compact", manager_compact),
        web.get("/api/workspace", workspace_get), web.post("/api/workspace", workspace_post),
        web.get("/api/workspace/changes", workspace_changes), web.get("/api/workspace/diff", workspace_diff),
        web.post("/api/uploads", upload), web.delete("/api/uploads/{id}", upload_delete),
        web.get("/api/fs", fs), web.get("/api/skills", skills),
        web.get("/api/meta", meta), web.get("/api/agents", agents), web.post("/api/agents", create),
        web.post("/api/agents/{name}/send", send), web.post("/api/agents/{name}/stop", stop),
        web.post("/api/agents/{name}/permission", permission),
        web.post("/api/agents/{name}/continue", continue_agent),
        web.delete("/api/agents/{name}", delete), web.get("/api/agents/{name}/feed", feed), web.get("/api/usage", usage), web.get("/api/quota", quota_route), web.get("/api/stats", stats_get),
        web.get("/api/manager", mgr_get), web.post("/api/manager", mgr_post), web.get("/ws", ws), web.get("/", index),
        web.get("/{asset:.*}", index)])
    async def down(_):
        if hub._stream_timer is not None:
            hub._stream_timer.cancel()
            hub._stream_timer = None
        hub._stream_pending.clear()
        await asyncio.gather(*(w.close() for w in list(hub.socks)), return_exceptions=True)
        await hub.close()
    app.on_shutdown.append(down)
    return app


async def start_panel(app, port: int = 8000) -> tuple[web.AppRunner, Bridge, str]:
    """Serve the panel inside the running TUI (its loop, its agents) on the first free port from `port`; returns (runner, bridge, url)."""
    token, bridge = secrets.token_urlsafe(24), Bridge(app)
    for p in range(port, port + 50):
        runner = web.AppRunner(make_app(bridge, token, p), shutdown_timeout=1)
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", p).start()
        except OSError:  # busy
            await runner.cleanup()
            continue
        return runner, bridge, f"http://127.0.0.1:{p}/?t={token}"
    raise OSError(f"no free port in {port}-{port + 49}")


def state_file() -> Path:
    return STORE / "panel.json"


def write_state(url: str) -> None:
    STORE.mkdir(parents=True, exist_ok=True)
    state_file().write_text(json.dumps({"url": url, "pid": os.getpid()}))


def clear_state() -> None:
    """Delete the state file, but only if it is ours (a later TUI may have replaced it)."""
    try:
        if json.loads(state_file().read_text()).get("pid") == os.getpid():
            state_file().unlink()
    except (OSError, ValueError):
        pass


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":  # os.kill(pid, 0) would terminate the process on Windows
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if h:
            ctypes.windll.kernel32.CloseHandle(h)
        return bool(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        pass  # exists, not ours
    return True


def running_panel() -> str | None:
    """URL of a live TUI-hosted panel from the state file, else None (stale: dead pid, or the port is not crewtop)."""
    import urllib.error
    import urllib.request
    from urllib.parse import parse_qs, urlsplit
    try:
        st = json.loads(state_file().read_text())
        url, pid = str(st["url"]), int(st["pid"])
        u = urlsplit(url)
        token = parse_qs(u.query).get("t", [""])[0]
        if u.scheme != "http" or u.hostname != "127.0.0.1" or not u.port or not token or not pid_alive(pid):
            return None
        # A restarted panel can own the same port with a different token.
        # Verify the saved credentials as well as the process and endpoint.
        opener = urllib.request.build_opener()
        probe = urllib.request.Request(f"http://127.0.0.1:{u.port}/api/agents",
                                       headers={"Cookie": f"{COOKIE}={token}"})
        with opener.open(probe, timeout=2) as response:
            return url if response.status == 200 and isinstance(json.load(response), list) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def open_browser(url: str) -> None:
    import webbrowser
    try:
        ok = webbrowser.open(url)
    except Exception:
        ok = False
    if not ok:
        print(f"could not open a browser; open this URL: {url}", flush=True)


def open_when_listening(port: int, url: str) -> None:
    import threading

    def run():
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close()
                return open_browser(url)
            except OSError:
                time.sleep(0.1)
        print(f"server did not come up; URL: {url}", flush=True)
    threading.Thread(target=run, daemon=True).start()


def serve(port: int | None = None, demo: bool = False, open_: bool = False) -> None:
    if not demo and (url := running_panel()):
        print(f"crewtop panel already running: {url}", flush=True)
        if open_:
            open_browser(url)
        return
    if not log.handlers:
        h = logging.StreamHandler(sys.stdout)
        h.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
        h.flush = sys.stdout.flush
        log.addHandler(h)
        log.setLevel(logging.INFO)
        log.propagate = False
    token = secrets.token_urlsafe(24)
    hub = Hub(demo=demo)
    if not demo:
        hub.agents = [a for a in Agent.load_all(STORE) if a.role != "manager" and a.belongs_to(Path(hub.cwd))]
        for a in hub.agents:
            a.status = "stopped"
    with ExitStack() as stack:
        if demo and port in (None, 0):
            # Keep the port reserved through startup so the URL and Host guard match the listener.
            sock = stack.enter_context(socket.socket())
            try:
                sock.bind(("127.0.0.1", 8000 if port is None else 0))
            except OSError as exc:
                if port is not None or exc.errno not in (errno.EADDRINUSE, errno.EACCES):
                    raise
                sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            bind = {"sock": sock}
        else:
            port = 8000 if port is None else port
            bind = {"host": "127.0.0.1", "port": port}
        url = f"http://127.0.0.1:{port}/?t={token}"
        print(f"crewtop panel: {url}", flush=True)
        if open_:
            open_when_listening(port, url)
        web.run_app(make_app(hub, token, port), **bind, print=None)
