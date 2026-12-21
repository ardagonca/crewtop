"""Agent backends. Add new CLIs (e.g. Antigravity) by subclassing AgentAdapter."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import signal
from pathlib import Path
from abc import ABC, abstractmethod
from typing import Callable

from .agent import AGY_MODES, CODEX_MODES, REPORT_TAG, Agent
from .parser import AgyParser, Event, parse_line
from . import uploads

OnEvent = Callable[[Event], None]
# POSIX: each CLI leads its own process group, so stopping it also stops what it started (Windows uses taskkill /T)
OWN_GROUP = {} if os.name == "nt" else {"start_new_session": True}


def _signal_group(pid: int, sig: int) -> None:
    try:
        os.killpg(pid, sig)
    except (OSError, AttributeError):  # already gone / Windows
        pass


class AgentAdapter(ABC):
    def __init__(self, agent: Agent, on_event: OnEvent):
        self.agent, self.on_event = agent, on_event

    @property
    @abstractmethod
    def running(self) -> bool: ...

    @abstractmethod
    async def start(self, resume: str | None = None) -> None:
        """Start the backend; emit Events through on_event."""

    @abstractmethod
    async def send(self, text: str) -> None:
        """Send one user message."""

    @abstractmethod
    async def stop(self) -> None: ...

    async def send_attachments(self, text: str, files: list[dict]) -> None:
        await self.send(uploads.prompt(text, files))


class ClaudeCodeAdapter(AgentAdapter):
    def __init__(self, agent: Agent, on_event: OnEvent):
        super().__init__(agent, on_event)
        self.proc: asyncio.subprocess.Process | None = None
        self._tasks: list[asyncio.Task] = []
        self._stderr: list[str] = []

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.returncode is None

    def parse(self, line: str) -> list[Event]:
        return parse_line(line)

    def message(self, text: str) -> dict:
        return {"type": "user", "message": {"role": "user", "content": text}}

    def command(self, resume: str | None) -> list[str]:
        if self.agent.role == "manager":
            raise ValueError("Claude cannot be used as the manager backend")
        exe = shutil.which("claude") or "claude"
        cmd = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
               "--verbose", "--include-partial-messages", "--permission-mode", self.agent.permission_mode]
        if self.agent.model:
            cmd += ["--model", self.agent.model]
        cmd += ["--add-dir", str(uploads.UPLOADS.resolve())]
        if self.agent.role == "manager":
            cmd += ["--tools", ""]  # the manager plans only; "" must be followed by another flag (variadic option)
        if self.agent.role == "manager" or self.agent.parent:
            cmd.append("--strict-mcp-config")  # skip the user's MCP servers: ~10x cheaper turns
        if self.agent.system_prompt:
            cmd += ["--append-system-prompt", self.agent.system_prompt]
        if resume:
            cmd += ["--resume", resume]
        return cmd

    async def start(self, resume: str | None = None) -> None:
        self._stderr.clear()
        self.proc = None  # from here on an old process's exit is stale, even while the new one is still being created
        self.proc = await asyncio.create_subprocess_exec(
            *self.command(resume), cwd=self.agent.cwd, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, limit=1 << 24, **OWN_GROUP)
        self._tasks = [asyncio.create_task(self._read_out(self.proc)), asyncio.create_task(self._read_err(self.proc))]

    async def _read_err(self, proc) -> None:
        async for line in proc.stderr:
            self._stderr.append(line.decode(errors="replace"))

    async def _read_out(self, proc) -> None:
        async for line in proc.stdout:
            for ev in self.parse(line.decode("utf-8", errors="replace")):
                self.on_event(ev)
        code = await proc.wait()
        if proc is not self.proc:  # restarted meanwhile: the old process must not mark the new one as stopped
            return
        self.on_event(Event("exit", {"code": code, "stderr": "".join(self._stderr)}))

    async def send(self, text: str) -> None:
        self.proc.stdin.write((json.dumps(self.message(text)) + "\n").encode())
        await self.proc.stdin.drain()

    async def send_attachments(self, text: str, files: list[dict]) -> None:
        content = await asyncio.to_thread(uploads.claude_content, text, files)
        self.proc.stdin.write((json.dumps({"type": "user", "message": {
            "role": "user", "content": content}}) + "\n").encode())
        await self.proc.stdin.drain()

    async def stop(self) -> None:
        if self.running:
            if os.name == "nt":  # terminate() would leave the commands the agent started (servers, tests) running
                try:
                    killer = await asyncio.create_subprocess_exec("taskkill", "/T", "/F", "/PID", str(self.proc.pid),
                                                                  stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
                    await killer.wait()
                except OSError:  # no taskkill / no usable std handles: fall back to terminate()
                    pass
            if os.name != "nt":
                _signal_group(self.proc.pid, signal.SIGTERM)
            if self.running:
                try:
                    self.proc.terminate()
                except OSError:  # already gone (Windows: WinError 5/6/50)
                    pass
            try:
                await asyncio.wait_for(self.proc.wait(), 3)
            except asyncio.TimeoutError:
                self.proc.kill()
            if os.name != "nt":
                _signal_group(self.proc.pid, signal.SIGKILL)  # whatever ignored SIGTERM


class AgyAdapter(ClaudeCodeAdapter):
    """Antigravity CLI: `agy -p= --input-format stream-json --output-format stream-json`.

    `-p=` (empty value) is required: a bare `-p` swallows the next flag as its prompt.
    """

    def __init__(self, agent: Agent, on_event: OnEvent):
        super().__init__(agent, on_event)
        self.parser = AgyParser()

    def parse(self, line: str) -> list[Event]:
        return self.parser.feed(line)

    def message(self, text: str) -> dict:
        if self.agent.role == "manager":
            text = self.agent.system_prompt + "\n\n" + text
        return {"event": "user", "message": {"content": text}}

    async def send_attachments(self, text: str, files: list[dict]) -> None:
        # agy's text stream protocol has no documented native image block.
        await self.send(uploads.prompt(text, files))

    def command(self, resume: str | None) -> list[str]:
        cmd = [shutil.which("agy") or "agy", "-p=", "--input-format", "stream-json", "--output-format", "stream-json"]
        mode = self.agent.permission_mode
        if self.agent.role == "manager":
            mode = "plan"
            cmd += ["--no-server", "--disable-slash-commands", "--settings", json.dumps({"permissions": {
                "allow": [], "ask": [], "deny": [f"{action}(*)" for action in
                    ("read_file", "write_file", "command", "mcp", "read_url", "execute_url")]}})]
        if mode == "bypass":
            cmd.append("--dangerously-skip-permissions")
        elif mode in AGY_MODES:
            cmd += ["--mode", mode]
        if self.agent.model:
            cmd += ["--model", self.agent.model]
        cmd += ["--add-dir", str(uploads.UPLOADS.resolve())]
        if resume:
            cmd += ["--conversation", resume]
        return cmd


class CodexAdapter(AgentAdapter):
    """OpenAI Codex CLI: one `codex exec --json` process per turn, follow-ups via `codex exec resume <thread>`.

    Modes: read-only | workspace-write (edits, sandboxed commands) | full-auto (no sandbox). Approvals are always
    "never" because exec cannot ask.
    """

    def __init__(self, agent: Agent, on_event: OnEvent):
        super().__init__(agent, on_event)
        self.proc: asyncio.subprocess.Process | None = None
        self.alive = False
        self.thread: str | None = None
        self._tasks: list[asyncio.Task] = []
        self._done = False  # saw turn.completed / turn.failed in the current turn
        self._attachments: list[dict] = []

    @property
    def running(self) -> bool:
        return self.alive

    def command(self) -> list[str]:
        mode = self.agent.permission_mode
        if self.agent.role == "manager":
            mode = "read-only"
        sandbox = {"full-auto": "danger-full-access"}.get(mode, mode if mode in CODEX_MODES else "workspace-write")
        cmd = [shutil.which("codex") or "codex", "exec"]
        if self.thread:
            cmd += ["resume", self.thread, "-c", f'sandbox_mode="{sandbox}"']  # resume has no -s
        else:
            cmd += ["-s", sandbox]
        cmd += ["--json", "--skip-git-repo-check", "-c", 'approval_policy="never"']
        if self.agent.role == "manager":
            cmd += ["--ignore-user-config", "--no-subagents", "-c", "features.shell_tool=false",
                    "-c", "mcp_servers={}", "-c", "plugins={}", "-c", "apps._default.enabled=false"]
        if self.agent.model:
            cmd += ["-m", self.agent.model]
        for f in self._attachments:
            if f["mime"] in uploads.IMAGES:
                cmd += ["--image", f["path"]]
        # Codex's sandbox permits file reads by default. Do not grant writes
        # with --add-dir (that flag means writable directories in Codex).
        return cmd + ["-"]  # prompt on stdin: no quoting, no leading-dash trouble

    def parse(self, line: str) -> list[Event]:
        try:
            d = json.loads(line.lstrip("\ufeff"))
        except ValueError:
            return []  # log noise
        t, it = d.get("type"), d.get("item", {})
        if t == "thread.started":
            self.thread = d.get("thread_id")
            return [Event("init", {"session_id": self.thread, "model": self.agent.model or None, "cwd": self.agent.cwd})]
        if t == "item.completed" and it.get("type") == "agent_message":
            return [Event("text", {"text": it.get("text", "")})]
        kind = it.get("type")
        if kind in (None, "agent_message", "reasoning", "tool_call"):
            pass
        elif t == "item.started" or (t == "item.completed" and kind == "file_change"):
            name, inp = ("Bash", {"command": it.get("command", "")}) if kind == "command_execution" else (kind, it)
            out = [Event("tool_use", {"id": it["id"], "name": name, "input": inp})]
            if t == "item.completed":
                out.append(Event("tool_result", {"id": it["id"], "content": "ok", "is_error": it.get("status") == "failed"}))
            return out
        elif t == "item.completed":
            bad = it.get("status") == "failed" or bool(it.get("exit_code"))
            return [Event("tool_result", {"id": it["id"], "content": it.get("aggregated_output") or it.get("status", "ok"), "is_error": bad})]
        if t in ("turn.completed", "turn.failed", "error"):
            if t == "error":
                return []  # turn.failed follows
            self._done = True
            u = d.get("usage", {})
            err = d.get("error", {}).get("message", "") if t == "turn.failed" else ""
            return [Event("result", {
                "is_error": t == "turn.failed", "cost": 0.0, "duration_ms": 0,
                "usage": {"input_tokens": u.get("input_tokens", 0) - u.get("cached_input_tokens", 0),
                          "output_tokens": u.get("output_tokens", 0), "cache_read_input_tokens": u.get("cached_input_tokens", 0)},
                "denials": [], "text": err, "session_id": self.thread})]
        return []

    async def start(self, resume: str | None = None) -> None:
        self.thread, self.alive = resume or self.thread, True
        if self.thread:
            self.on_event(Event("init", {"session_id": self.thread, "model": self.agent.model or None, "cwd": self.agent.cwd}))

    async def send(self, text: str) -> None:
        self._done = False
        if self.agent.role == "manager":
            text = self.agent.system_prompt + "\n\n" + text
        proc = self.proc = await asyncio.create_subprocess_exec(
            *self.command(), cwd=self.agent.cwd, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, limit=1 << 24, **OWN_GROUP)
        proc.stdin.write(text.encode())
        proc.stdin.close()
        self._tasks = [asyncio.create_task(self._read_out(proc)), asyncio.create_task(self._read_err(proc))]

    async def send_attachments(self, text: str, files: list[dict]) -> None:
        self._attachments = files
        try:
            await self.send(uploads.prompt(text, files))
        finally:
            self._attachments = []

    async def _read_err(self, proc) -> None:
        self._stderr = [l.decode(errors="replace") async for l in proc.stderr]

    async def _read_out(self, proc) -> None:
        async for line in proc.stdout:
            for ev in self.parse(line.decode("utf-8", errors="replace")):
                self.on_event(ev)
        code = await proc.wait()
        if proc is self.proc and self.alive and not self._done:  # died without finishing the turn
            await asyncio.sleep(0)  # let _read_err finish
            self.on_event(Event("exit", {"code": code, "stderr": "".join(getattr(self, "_stderr", []))}))

    async def stop(self) -> None:
        self.alive = False
        p = self.proc
        if p and p.returncode is None:
            if os.name == "nt":
                try:
                    k = await asyncio.create_subprocess_exec("taskkill", "/T", "/F", "/PID", str(p.pid),
                                                             stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
                    await k.wait()
                except OSError:
                    pass
            if os.name != "nt":
                _signal_group(p.pid, signal.SIGTERM)
            if p.returncode is None:
                try:
                    p.terminate()
                except OSError:
                    pass
            try:
                await asyncio.wait_for(p.wait(), 3)
            except asyncio.TimeoutError:
                p.kill()
            if os.name != "nt":
                _signal_group(p.pid, signal.SIGKILL)


class DemoAdapter(AgentAdapter):
    """Fake backend: streams scripted events, never calls claude."""

    def __init__(self, agent: Agent, on_event: OnEvent, deny: bool = False):
        super().__init__(agent, on_event)
        self._run = False
        self._task: asyncio.Task | None = None
        self.deny = deny

    @property
    def running(self) -> bool:
        return self._run

    async def start(self, resume: str | None = None) -> None:
        self._run = True
        self.on_event(Event("init", {"session_id": resume or f"demo-{self.agent.id}", "model": self.agent.model or "demo", "cwd": self.agent.cwd}))

    async def send(self, text: str) -> None:
        self._task = asyncio.create_task(self._reply(text))

    async def _manager_reply(self, text: str) -> None:
        e = self.on_event
        e(Event("ctx", {"tokens": self.agent.ctx_tokens + 2500}))
        if text.startswith(REPORT_TAG):
            reply = "Done: both workers finished. Summary: the refactor and the tests are in place."
        elif self.agent.turns > 0:  # the workers already exist: just answer
            reply = f"Noted: {text[:60]}"
        else:
            reply = ('Plan: two gemini workers for the refactor and tests.\n```crewtop\n'
                     '[{"do":"spawn","name":"refactor","backend":"agy","model":"gemini-helium-low","task":"Refactor the auth module"},'
                     '{"do":"spawn","name":"tests","backend":"agy","model":"gemini-helium-low","task":"Write tests for the parser"}]\n```\n'
                     "Started 2 workers.")
        for i in range(0, len(reply), 8):
            e(Event("text", {"text": reply[i:i + 8]}))
            await asyncio.sleep(0.02)
        e(Event("result", {"is_error": False, "cost": self.agent.cost + 0.05, "duration_ms": 1500,
                           "usage": {"input_tokens": 30, "output_tokens": len(reply) // 4, "cache_read_input_tokens": 2500,
                                     "cache_creation_input_tokens": 200}, "denials": [], "text": "", "session_id": None}))

    async def _reply(self, text: str) -> None:
        if self.agent.role == "manager":
            return await self._manager_reply(text)
        e = self.on_event
        e(Event("ctx", {"tokens": self.agent.ctx_tokens + 3000 + len(text) * 4}))
        await asyncio.sleep(0.4)
        tid = f"t{self.agent.turns}"
        e(Event("tool_use", {"id": tid, "name": "Edit", "input": {"file_path": str(Path(self.agent.cwd) / "pyproject.toml")}}))
        await asyncio.sleep(0.6)
        e(Event("tool_result", {"id": tid, "content": "edited", "is_error": False}))
        reply = f"Demo reply to: {text!r}. I looked around the project and everything seems fine. " * 3
        for i in range(0, len(reply), 6):
            e(Event("text", {"text": reply[i:i + 6]}))
            await asyncio.sleep(0.03)
        e(Event("result", {"is_error": False, "cost": self.agent.cost + 0.012, "duration_ms": 2500,
                           "usage": {"input_tokens": 40, "output_tokens": len(reply) // 4, "cache_read_input_tokens": 2000,
                                     "cache_creation_input_tokens": 300},
                           "denials": [{"tool_name": "Write"}] if self.deny else [], "text": "", "session_id": None}))

    async def stop(self) -> None:
        self._run = False
        if self._task:
            self._task.cancel()
        self.on_event(Event("exit", {"code": 0}))
