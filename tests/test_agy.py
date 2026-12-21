import json
from pathlib import Path

from crewtop.adapters import AgyAdapter, ClaudeCodeAdapter
from crewtop.agent import Agent
from crewtop.parser import AgyParser
from crewtop.skills import DEFAULTS, expand, load

FIX = Path(__file__).parent / "fixtures"


def feed(lines):
    p, out = AgyParser(), []
    for line in lines:
        out += p.feed(line if isinstance(line, str) else json.dumps(line))
    return out


def test_real_agy_run():
    evs = feed((FIX / "agy.jsonl").read_text(encoding="utf-8-sig").splitlines())
    assert [e.kind for e in evs if e.kind in ("init", "tool_use", "tool_result", "result")] == ["init", "tool_use", "tool_result", "result"]
    tool = next(e for e in evs if e.kind == "tool_use")
    assert tool.data["name"] == "run_command" and tool.data["input"]["CommandLine"] == "echo hi"
    assert "hi" in next(e for e in evs if e.kind == "tool_result").data["content"]
    a = Agent(name="g", backend="agy")
    for e in evs:
        a.apply(e)
    assert a.session_id and a.status == "idle" and a.cost == 0 and a.tokens["output"] == 91 and a.ctx_tokens > 0
    assert a.messages[-1]["role"] == "assistant" and a.messages[-1]["text"].startswith("done")


def test_cumulative_usage_is_replaced_not_added():
    a = Agent(name="g", backend="agy")
    for out in (100, 130):  # agy reports conversation totals
        a.apply(feed([{"event": "result", "result": {"status": "SUCCESS", "usage": {"output_tokens": out}, "conversation_id": "c"}}])[0])
    assert a.tokens["output"] == 130 and a.turns == 2


def test_permission_denial_makes_agent_waiting():
    step = {"event": "step_update", "step_update": {"conversation_id": "c", "step_index": 3, "state": "ERROR", "step_type": "tool",
            "tool_name": "run_command", "tool_info": {"parameters": {"CommandLine": "ls"}, "error": {"message": "permission check failed: user denied"}}}}
    res = {"event": "result", "result": {"status": "SUCCESS", "usage": {}, "conversation_id": "c"}}
    a = Agent(name="g", backend="agy")
    for e in feed([step, res]):
        a.apply(e)
    assert a.status == "waiting" and a.messages[0]["error"] and "permission needed" in a.messages[-1]["text"]


def test_agy_noise_and_errors():
    assert feed(["jetski: no output produced"]) == []
    e = feed([{"event": "result", "result": {"status": "ERROR", "error": "boom", "usage": {}}}])[0]
    assert e.data["is_error"] and e.data["text"] == "boom"


def test_commands():
    a = Agent(name="g", backend="agy", model="gemini-4-neon-high", permission_mode="auto")
    cmd = AgyAdapter(a, print).command("conv-1")
    assert cmd[1:6] == ["-p=", "--input-format", "stream-json", "--output-format", "stream-json"]
    assert ["--mode", "auto"] == cmd[6:8] and cmd[-2:] == ["--conversation", "conv-1"] and "--model" in cmd
    a.permission_mode = "bypass"
    assert "--dangerously-skip-permissions" in AgyAdapter(a, print).command(None)
    assert AgyAdapter(a, print).message("x") == {"event": "user", "message": {"content": "x"}}
    c = Agent(name="c", model="haiku", permission_mode="acceptEdits")
    assert ["--resume", "s"] == ClaudeCodeAdapter(c, print).command("s")[-2:]


def test_skills(tmp_path):
    sk = load(tmp_path)
    assert set(DEFAULTS) <= set(sk)
    assert expand("/review check auth.py", sk).endswith("Task: check auth.py")
    assert expand("/review", sk) == DEFAULTS["review"]["prompt"]
    assert expand("/nope hi", sk) is None and expand("hello", sk) is None
    (tmp_path / "skills").mkdir()
    (tmp_path / "skills" / "mine.json").write_text('{"prompt": "be nice", "backend": "agy"}', encoding="utf-8")
    (tmp_path / "skills" / "bad.json").write_text("{nope", encoding="utf-8")
    assert load(tmp_path)["mine"]["backend"] == "agy" and "bad" not in load(tmp_path)


def test_last_piece_of_text_comes_with_the_done_step():
    p = AgyParser()
    step = lambda state, text, **kw: json.dumps({"event": "step_update", "step_update": {  # noqa: E731
        "step_type": "agent_response", "state": state, "text_delta": text, **kw}})
    evs = p.feed(step("ACTIVE", "file is ")) + p.feed(step("DONE", "ready", usage={"input_tokens": 5, "cache_read_tokens": 2}))
    assert "".join(e.data["text"] for e in evs if e.kind == "text") == "file is ready"
    assert evs[-1].kind == "ctx" and evs[-1].data["tokens"] == 7
