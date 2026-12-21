import asyncio
import json
import sys

from crewtop.adapters import CodexAdapter
from crewtop.agent import Agent
from crewtop.manager import check_spawn

FAKE = r'''
import sys, json
args, prompt = sys.argv[1:], sys.stdin.read()
for ev in [{"type": "thread.started", "thread_id": "T1"},
           {"type": "item.started", "item": {"id": "i1", "type": "command_execution", "command": "echo hi"}},
           {"type": "item.completed", "item": {"id": "i1", "type": "command_execution", "aggregated_output": "hi", "exit_code": 0}},
           {"type": "item.completed", "item": {"id": "i2", "type": "agent_message", "text": "ARGS=" + " ".join(args) + " PROMPT=" + prompt}},
           {"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 7}}]:
    print(json.dumps(ev), flush=True)
'''


def run(tmp_path, monkeypatch, mode, model="", turns=("hello",)):
    (tmp_path / "fake.py").write_text(FAKE)
    a = Agent(name="c", cwd=str(tmp_path), backend="codex", permission_mode=mode, model=model)
    ad = CodexAdapter(a, a.apply)
    monkeypatch.setattr(ad, "command", lambda orig=ad.command: [sys.executable, str(tmp_path / "fake.py")] + orig()[2:])

    async def go():
        await ad.start()
        for t in turns:
            await ad.send(t)
            await asyncio.wait_for(ad._tasks[0], 10)
        await ad.stop()
    asyncio.run(go())
    return a


def test_turn_events_and_usage(tmp_path, monkeypatch):
    a = run(tmp_path, monkeypatch, "read-only")
    assert a.session_id == "T1" and a.status == "idle" and a.turns == 1
    assert a.tokens["input"] == 60 and a.tokens["cache_read"] == 40 and a.tokens["output"] == 7
    tool = next(m for m in a.messages if m["role"] == "tool")
    assert tool["name"] == "Bash" and tool["result"] == "hi" and not tool["error"]
    assert "-s read-only" in a.messages[-1]["text"] and "PROMPT=hello" in a.messages[-1]["text"]


def test_followup_resumes_and_modes(tmp_path, monkeypatch):
    a = run(tmp_path, monkeypatch, "full-auto", "gpt-x", turns=("one", "two"))
    t = a.messages[-1]["text"]
    assert "resume T1" in t and 'sandbox_mode="danger-full-access"' in t and "-m gpt-x" in t and "PROMPT=two" in t


def test_spawn_codex_worker():
    mgr = Agent(name="m", role="manager", cwd=".")
    spec, err = check_spawn({"name": "w", "backend": "codex", "task": "x", "mode": "bogus"}, mgr, [mgr])
    assert not err and spec["permission_mode"] == "workspace-write"
