from pathlib import Path

from crewtop.agent import Agent
from crewtop.parser import parse_line

FIX = Path(__file__).parent / "fixtures"


def events(name):
    out = []
    for line in (FIX / name).read_text(encoding="utf-8-sig").splitlines():
        out += parse_line(line)
    return out


def test_real_tool_run():
    evs = events("real.jsonl")
    kinds = [e.kind for e in evs]
    assert kinds[0] == "init" and kinds[-1] == "result"
    tool = next(e for e in evs if e.kind == "tool_use")
    assert tool.data["name"] == "Bash" and tool.data["input"]["command"] == "echo hi"
    res = next(e for e in evs if e.kind == "tool_result")
    assert res.data["content"] == "hi" and not res.data["is_error"]
    assert "".join(e.data["text"] for e in evs if e.kind == "text").startswith("done")


def test_agent_state_from_real_stream():
    a = Agent(name="t")
    for e in events("real.jsonl"):
        a.apply(e)
    assert a.session_id and a.status == "idle" and a.cost > 0 and a.tokens["output"] > 0 and a.ctx_tokens > 0
    assert [m["role"] for m in a.messages] == ["tool", "assistant"]
    assert a.messages[0]["result"] == "hi"


def test_two_turns_sum_tokens():
    a = Agent(name="t")
    for e in events("two_turns.jsonl"):
        a.apply(e)
    assert a.turns == 2 and a.tokens["output"] == 276 + 162


def test_garbage_line_ignored():
    assert parse_line("not json") == []
