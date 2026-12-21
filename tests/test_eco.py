from types import SimpleNamespace
from unittest.mock import AsyncMock

from crewtop import eco
from crewtop.agent import Agent
from crewtop.core import Limits, ManagerCore


class Host(ManagerCore):
    def __init__(self, tmp_path):
        self.limits, self.store = Limits(tmp_path), tmp_path
        self.workspace = SimpleNamespace(path=tmp_path)
        self.adapters, self.said = {}, []
        self.note = self.said.append


def test_notes_are_read_from_the_reply_and_stay_small():
    assert eco.extract("done\n\nNOTES:\n- app.py changed\n- tests left") == "app.py changed; tests left"
    assert eco.extract("no marker here") == ""
    text = ""
    for i in range(200):
        text = eco.add(text, f"- entry {i}")
    assert len(text) <= eco.NOTES_CHARS and text.endswith("- entry 199")


async def test_off_changes_nothing(tmp_path):
    host, a = Host(tmp_path), Agent(name="w", session_id="s1", ctx_tokens=10**6)
    m = a.add_message(role="user", text="go")
    await host.eco_before(a, m)
    assert a.session_id == "s1" and "send" not in m


async def test_big_worker_starts_fresh_with_the_note(tmp_path):
    host = Host(tmp_path)
    host.limits.eco = True
    a = Agent(name="w", session_id="s1", ctx_tokens=eco.RESET_TOKENS)
    old = AsyncMock()
    host.adapters[a.id] = old
    a.add_message(role="assistant", text="ok\nNOTES:\n- parser.py fixed")
    m = a.add_message(role="user", text="next job")
    await host.eco_before(a, m)
    old.stop.assert_awaited_once()
    assert old.proc is None  # so a late exit from the old process is ignored
    assert a.session_id is None and a.id not in host.adapters
    assert "parser.py fixed" in m["send"] and "next job" in m["send"] and eco.ASK in m["send"]
    assert m["text"] == "next job"  # what you typed is what the feed shows
    assert Limits(tmp_path).eco is False  # only /eco saves the switch


async def test_small_worker_keeps_its_session(tmp_path):
    host = Host(tmp_path)
    host.limits.eco = True
    a = Agent(name="w", session_id="s1", ctx_tokens=100)
    m = a.add_message(role="user", text="more")
    await host.eco_before(a, m)
    assert a.session_id == "s1" and m["send"] == "more\n\n" + eco.ASK


def test_eco_report_keeps_the_answer_not_just_the_notes():
    from crewtop.manager import report_line
    a = Agent(name="w")
    a.add_message(role="user", text="check")
    a.add_message(role="assistant", text="L47: fix this\nL92: and this\nNOTES:\n- read README only")
    line = report_line(a, eco.REPORT_CHARS)
    assert "L47: fix this" in line and "L92" in line and "read README only" not in line
    a.messages[-1]["text"] = "x" * 2000 + "\nNOTES:\n- read README only"
    line = report_line(a, eco.REPORT_CHARS)
    assert "(cut)" in line and "Notes: read README only" in line and len(line) < 1000


async def test_hidden_old_sessions_do_not_hide_the_getting_started_card(tmp_path):
    from crewtop.app import CrewtopApp
    app = CrewtopApp(demo=True, store=tmp_path, web_port=None, scenario="none")
    async with app.run_test(size=(150, 42)):
        app.agents.append(Agent(name="old", status="stopped"))
        card = app.welcome().plain
        assert "Getting started" in card and "1 old session(s) hidden" in card
