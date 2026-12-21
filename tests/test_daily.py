"""Everyday safety: quitting, files changed outside, undo per tab, command history, permissions, process trees."""
import asyncio
import sys

from crewtop.adapters import ClaudeCodeAdapter
from crewtop.agent import Agent
from crewtop.app import CrewtopApp, FeedView
from crewtop.parser import Event


def make_app(tmp_path):
    return CrewtopApp(demo=True, store=tmp_path, scenario="none")


async def test_quit_warns_once_when_work_would_be_lost(tmp_path):
    f = tmp_path / "a.py"
    f.write_text("x\n", encoding="utf-8")
    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)) as pilot:
        app.open_file(f)
        app.editor.focus()
        await pilot.press("z", "ctrl+q")
        assert app._exit is False
        await pilot.press("ctrl+q")
        assert app._exit is True


async def test_quit_is_immediate_when_nothing_is_lost(tmp_path):
    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)) as pilot:
        await pilot.press("ctrl+q")
        assert app._exit is True


async def test_outside_changes_are_followed_but_never_over_unsaved_work(tmp_path):
    a, b = tmp_path / "a.py", tmp_path / "b.py"
    for f in (a, b):
        f.write_text("one\ntwo\nthree\n", encoding="utf-8")
    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)) as pilot:
        app.open_file(b)
        app.open_file(a)
        app.editor.move_cursor((2, 1))
        for f in (a, b):
            f.write_text("ONE\ntwo\nthree\n", encoding="utf-8")
        app.follow_disk()
        assert app.editor.text.startswith("ONE") and app.editor.cursor_location == (2, 1) and not app.dirty
        app.switch_to(b)
        assert app.editor.text.startswith("ONE")  # background tab too
        app.editor.focus()
        await pilot.press("m")
        mine = app.editor.text
        b.write_text("outside\n", encoding="utf-8")
        app.follow_disk()
        assert app.editor.text == mine and app.dirty


async def test_undo_survives_tab_switch(tmp_path):
    a, b = tmp_path / "a.py", tmp_path / "b.py"
    a.write_text("x\n", encoding="utf-8")
    b.write_text("y\n", encoding="utf-8")
    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)) as pilot:
        app.open_file(a)
        app.editor.focus()
        await pilot.press("q")
        app.open_file(b)
        await pilot.press("ctrl+z")
        assert app.editor.text == "y\n"  # a's undo steps don't leak into b
        app.switch_to(a)
        await pilot.press("ctrl+z")
        assert app.editor.text == "x\n"


async def test_command_history(tmp_path):
    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)) as pilot:
        box = app.query_one("#msg")
        await pilot.press(*"/clear", "enter", *"/code", "enter", *"dra", "up")
        assert box.text == "/code"
        await pilot.press("up", "up")
        assert box.text == "/clear"
        await pilot.press("down", "down")
        assert box.text == "dra"  # the unfinished message comes back


async def test_mode_command_changes_permission_and_restarts_later(tmp_path):
    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)):
        a = Agent(name="docs", status="waiting")
        app.agents.append(a)
        await app.command("/mode docs nonsense")
        assert a.permission_mode == "manual"
        await app.adapter(a).start()
        await app.command("/mode docs auto")
        assert a.permission_mode == "auto" and not app.adapter(a).running


async def test_project_agents_stay_in_their_project(tmp_path):
    here, there = tmp_path / "here", tmp_path / "there"
    here.mkdir(), there.mkdir()
    app = CrewtopApp(store=tmp_path / "store")
    app.root = here
    async with app.run_test():
        a = Agent(name="far", cwd=str(there))  # made here, works elsewhere
        app.agents.append(a)
        app.save(a)
    saved = Agent.load_all(tmp_path / "store")
    assert [x.belongs_to(here) for x in saved] == [True] and not saved[0].belongs_to(there)


class Parent(ClaudeCodeAdapter):
    """A CLI that starts a child which keeps touching a file."""
    def command(self, resume):
        return [sys.executable, "-c", "import subprocess, sys; subprocess.Popen([sys.executable, 'child.py'], stdin=subprocess.DEVNULL); sys.stdin.read()"]


async def test_stop_also_ends_what_the_agent_started(tmp_path):
    (tmp_path / "child.py").write_text(
        "import time, pathlib\nfor i in range(100):\n    pathlib.Path('beat').write_text(str(i))\n    time.sleep(0.1)\n")
    ad = Parent(Agent(name="a", cwd=str(tmp_path)), lambda ev: None)
    await ad.start()
    beat = tmp_path / "beat"
    for _ in range(50):
        await asyncio.sleep(0.1)
        if beat.exists():
            break
    await ad.stop()
    await asyncio.sleep(0.3)
    last = beat.read_text()
    await asyncio.sleep(0.6)
    assert beat.read_text() == last and not ad.running


async def test_brackets_in_tool_calls_and_names_are_plain_text(tmp_path):
    f = tmp_path / "[id].py"
    f.write_text("x\n", encoding="utf-8")
    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)) as pilot:
        a = Agent(name="[/b]", status="idle")
        app.agents.append(a)
        app.handle(a, Event("tool_use", {"id": "1", "name": "Bash", "input": {"command": "grep '[/red]' [a-z]"}}))
        app.handle(a, Event("tool_result", {"id": "1", "content": "[/nope]", "is_error": False}))
        app.open_file(f)
        app.open_file(tmp_path / "[/missing]")  # error notification
        await pilot.press("f4")
        await pilot.pause(0.3)
        assert "[id].py" in str(app.editor.border_title)
        box = list(app.query_one(FeedView).widgets.values())[0]
        assert "grep '[/red]' [a-z]" in str(box.title)


async def test_mistyped_command_is_not_sent_to_agents(tmp_path):
    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)) as pilot:
        app.agents += [Agent(name="test-a", status="idle"), Agent(name="test-b", status="idle")]
        feed = lambda: list(app.query_one(FeedView).widgets.values())[-1].render().plain  # noqa: E731
        await app.command("/reveiw auth.py")
        assert "Did you mean /review?" in feed()
        await app.command("@test hello")
        assert "matches several agents" in feed()
        await pilot.pause(0.1)
        assert not any(a.messages for a in app.agents)
        await app.command("/usr/bin/python nerede?")  # a path is an ordinary message
        await pilot.pause(0.1)
        assert all(a.messages for a in app.agents)


async def test_toolbar_stop_and_remove_buttons(tmp_path):
    app = make_app(tmp_path)
    async with app.run_test(size=(180, 45)) as pilot:
        app.agents += [Agent(name="x", status="idle"), Agent(name="y", status="idle")]
        app.sel = 1
        await pilot.click("#b-stop")
        await pilot.pause(0.2)
        assert [a.status for a in app.agents] == ["idle", "stopped"]
        await pilot.click("#b-rm")
        await pilot.pause(0.2)
        assert [a.name for a in app.agents] == ["x"]


async def test_deliver_survives_any_exception(tmp_path):
    class Boom:
        running = True

        async def send(self, text):
            raise RuntimeError("boom")

        async def stop(self):
            pass

    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)):
        a = Agent(name="x", status="idle")
        app.agents.append(a)
        app.adapters[a.id] = Boom()
        await app.deliver(a, a.add_message(role="user", text="hi"))
        assert a.status == "error" and "boom" in a.messages[-1]["text"]


async def test_feed_evicts_in_one_batch_and_truncation_is_marked(tmp_path):
    from crewtop.app import clip
    assert clip("a" * 10, 5) == "aaaaa… (truncated, 10 chars)" and clip("abc", 5) == "abc"
    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)) as pilot:
        feed = app.query_one(FeedView)
        msgs = [{"role": "info", "text": str(i)} for i in range(FeedView.MAX + 1)]  # kept alive: the feed keys on id()
        for m in msgs:
            feed.upsert(m)
        await pilot.pause()
        assert len(feed.order) == FeedView.MAX + 1 - 50 and len(feed.widgets) == len(feed.order)


async def test_feed_renders_markdown_throttled_and_styles_roles(tmp_path):
    from textual.widgets import Markdown
    from crewtop.app import AgentMsg, ToolBox
    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)) as pilot:
        a = Agent(name="x", status="idle")
        app.agents.append(a)
        app.handle(a, Event("text", {"text": "# Title\n\n- one\n"}))
        await pilot.pause(0.1)
        w = list(app.query_one(FeedView).widgets.values())[-1]
        assert isinstance(w, AgentMsg) and w.query(Markdown) and w.has_class("assistant")
        renders = []
        w.md.update = lambda t: renders.append(t)  # count Markdown re-renders
        for i in range(50):  # a burst of stream deltas
            app.handle(a, Event("text", {"text": f"w{i} "}))
        await pilot.pause(0.6)
        assert 1 <= len(renders) <= 3 and "w49" in renders[-1]  # throttled, and the last text still arrives
        app.handle(a, Event("tool_use", {"id": "1", "name": "Bash", "input": {"command": "ls"}}))
        app.handle(a, Event("tool_result", {"id": "1", "content": "boom", "is_error": True}))
        app.say("error: x")
        await pilot.pause(0.1)
        ws = list(app.query_one(FeedView).widgets.values())
        assert isinstance(ws[-2], ToolBox) and ws[-2].has_class("toolerr") and ws[-1].has_class("error")


async def test_manager_action_block_is_hidden_and_summarised():
    from crewtop.app import AgentMsg
    from textual.widgets import Collapsible
    m = {"role": "assistant", "text": "Plan\n``", "ts": 0}
    w = AgentMsg(m, ("manager", "#fff"))
    assert w.visible("Plan\n``")[0] == "Plan" and w.visible("Plan\n```crewtop\n[{\"do\"")[1:] == ("Assigning tasks…", '[{"do"')
    md, title, body = w.visible('Plan\n```crewtop\n[{"do":"spawn","name":"web-api","task":"t"},{"do":"send","to":"web-design","text":"x"}]\n```')
    assert md == "Plan" and title == "Started web-api, messaged web-design" and "web-api" in body
    assert "error" in w.visible("```crewtop\n[{oops\n```")[2] and "⚠" in w.visible("```crewtop\n[{oops\n```")[1]
    w.final = True
    assert "unclosed" in w.visible("```crewtop\n[")[2] and w.visible("```crewtop\n[")[1].endswith("1 error")
