from crewtop.agent import Agent
from crewtop.app import CrewtopApp, FeedView, now_of, task_of


async def wait_all_idle(app, pilot, timeout=20):
    for _ in range(int(timeout / 0.1)):
        await pilot.pause(0.1)
        if all(a.status in ("idle", "waiting") and a.turns > 0 for a in app.agents):
            return
    raise AssertionError([(a.name, a.status, a.turns) for a in app.agents])


def cards_text(app) -> str:
    return app.query_one("#cards").render().plain  # Static.render() → Text


async def say(pilot, text):
    await pilot.press(*text, "enter")
    await pilot.pause(0.2)


async def test_dashboard_shows_every_agent_with_task_and_activity(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, scenario="flat")
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_all_idle(app, pilot)
        txt = cards_text(app)
        for n in ("api-refactor", "test-writer", "docs", "migrator"):
            assert n in txt
        assert "task" in txt and "Refactor the auth module" in txt and "now" in txt
        assert "agy" in txt and "n/a" in txt  # agy agent has no cost


async def test_routing_at_name_and_broadcast(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, scenario="flat")
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_all_idle(app, pilot)
        turns = {a.name: a.turns for a in app.agents}
        await say(pilot, "@docs only for you")
        await wait_all_idle(app, pilot)
        assert {a.name: a.turns for a in app.agents} == {**turns, "docs": turns["docs"] + 1}
        assert task_of(next(a for a in app.agents if a.name == "docs")) == "only for you"
        turns = {a.name: a.turns for a in app.agents}
        await say(pilot, "everyone listen")  # no @ → all agents
        await wait_all_idle(app, pilot)
        assert all(a.turns == turns[a.name] + 1 for a in app.agents)
        await say(pilot, "@ap prefix works")  # unique prefix of api-refactor
        await wait_all_idle(app, pilot)
        assert task_of(app.agents[0]) == "prefix works"


async def test_unknown_agent_sends_nothing(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, scenario="flat")
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_all_idle(app, pilot)
        turns = [a.turns for a in app.agents]
        await say(pilot, "@nobody hi")
        await pilot.pause(1)
        assert [a.turns for a in app.agents] == turns
        feed = app.query_one(FeedView)
        assert any("No such agent" in str(getattr(w, "content", "")) or "No such agent" in str(w.render()) for w in feed.widgets.values())


async def test_queue_while_working(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, scenario="flat")
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_all_idle(app, pilot)
        a = app.agents[2]
        await say(pilot, "@docs first")
        await say(pilot, "@docs second")  # still working → queued
        assert a.queue and "⏳1" in cards_text(app)
        await pilot.pause(6)
        assert not a.queue and task_of(a) == "second"


async def test_stop_and_resume_commands(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, scenario="flat")
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_all_idle(app, pilot)
        await say(pilot, "/stop docs")
        docs = app.agents[2]
        assert docs.status == "stopped" and "stopped" in now_of(docs)[0]
        await say(pilot, "/resume docs")
        assert docs.status == "idle"
        await say(pilot, "/stop all")
        assert all(a.status == "stopped" for a in app.agents)


async def test_card_click_prefills_command_box(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, scenario="flat")
    async with app.run_test(size=(160, 50)) as pilot:
        await pilot.click("#cards", offset=(5, 6))  # second card (5 lines each)
        assert app.query_one("#msg").text == "@test-writer "


async def test_new_agent_by_keyboard_only_and_command_it(tmp_path):
    app = CrewtopApp(store=tmp_path)  # real mode; no prompt → no real claude call
    async with app.run_test(size=(160, 50)) as pilot:
        await pilot.press("f2")
        await pilot.press(*"foo", "enter", "enter", "enter", "enter")  # name, cwd (default), model, prompt
        await pilot.pause(0.3)
        assert [a.name for a in app.agents] == ["foo"]
        assert (tmp_path / f"{app.agents[0].id}.json").exists()
        assert app.query_one("#msg").has_focus
        await pilot.click("#b-new")  # toolbar button works too
        assert app.screen.__class__.__name__ == "NewAgentScreen"


async def test_empty_name_shows_error_in_dialog(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, scenario="flat")
    async with app.run_test(size=(160, 50)) as pilot:
        await pilot.press("f2")
        app.screen.query_one("#cwd").value = "C:/definitely/not/here"
        app.screen.query_one("#name").value = "x"
        await pilot.click("#ok")
        assert app.screen.__class__.__name__ == "NewAgentScreen"
        assert "No such folder" in app.screen.query_one("#err").render().plain


async def test_skill_creates_agy_agent_and_slash_expands(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, scenario="flat")
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_all_idle(app, pilot)
        await pilot.press("f2")
        scr = app.screen
        scr.query_one("#backend").value = "agy"
        await pilot.pause(0.1)
        assert scr.query_one("#perm").value == "auto"  # agy's default mode, not claude's "manual"
        scr.query_one("#skill").value = "review"
        await pilot.pause(0.1)
        await pilot.click("#ok")
        await pilot.pause(0.3)
        a = next(x for x in app.agents if x.name == "review")
        assert a.backend == "agy" and a.permission_mode == "auto"
        assert a.messages[0]["text"] == "/review" and "code reviewer" in a.messages[0]["send"]
        await wait_all_idle(app, pilot)
        await say(pilot, "@review /test foo")
        user = [m for m in a.messages if m["role"] == "user"][-1]
        assert user["text"] == "/test foo" and "test engineer" in user["send"]


async def test_editor_follows_any_agent_and_saves(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, scenario="flat")
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_all_idle(app, pilot)
        assert app.file and app.file.name == "pyproject.toml"  # opened by an agent's Edit tool call
        f = tmp_path / "x.py"
        f.write_text("a = 1\n", encoding="utf-8")
        app.open_file(f)
        ed = app.query_one("#editor")
        ed.load_text("a = 2\n")
        await pilot.pause()
        assert app.dirty
        app.open_file(f, follow=True)  # agent edit must not clobber unsaved work
        assert ed.text == "a = 2\n"
        await pilot.press("ctrl+s")
        assert f.read_text(encoding="utf-8") == "a = 2\n" and not app.dirty


async def test_layout_cycle_help_and_toolbar(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, scenario="flat")
    async with app.run_test(size=(170, 50)) as pilot:
        main = app.query_one("#main")
        assert app.query_one("#center").display and app.query_one("#side").display and app.query_one("#explorer").display
        await pilot.press("f7")  # agents wide: editor + explorer hidden
        assert main.has_class("agents") and not app.query_one("#center").display
        await pilot.press("f7")  # zen: only the editor
        assert main.has_class("zen") and not app.query_one("#side").display and app.query_one("#center").display
        await pilot.click("#msg") if False else None
        await pilot.press("f7")  # back to normal
        assert not main.has_class("agents") and not main.has_class("zen")
        await pilot.press("ctrl+b")
        assert not app.query_one("#explorer").display
        await pilot.click("#b-help")
        assert app.screen.__class__.__name__ == "HelpScreen"


async def test_persistence_roundtrip(tmp_path):
    a = Agent(name="saved", cwd=str(tmp_path), session_id="abc")
    a.add_message(role="user", text="hi")
    a.save(tmp_path)
    Agent(name="elsewhere", cwd=str(tmp_path.parent)).save(tmp_path)
    app = CrewtopApp(store=tmp_path)
    app.root = tmp_path  # opened in this folder
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.2)
        feed = "\n".join(w.render().plain for w in app.query_one(FeedView).widgets.values())
        assert "you → saved › hi" in feed and "1 agent(s) saved in other folders" in feed
        assert [x.name for x in app.agents] == ["saved"]
        assert app.agents[0].session_id == "abc" and app.agents[0].status == "stopped"


def test_fmt_bytes():
    from crewtop.app import fmt_bytes
    assert fmt_bytes(0) == "0 B" and fmt_bytes(1536) == "1.5 KB" and fmt_bytes(5 * 1024**2) == "5.0 MB"


def test_run_loop_restarts_on_reload_code_only():
    from crewtop.app import RELOAD_CODE, run_loop
    codes, calls = iter([RELOAD_CODE, RELOAD_CODE, 0]), []
    assert run_loop(["--demo"], lambda cmd: calls.append(cmd) or next(codes)) == 0
    assert len(calls) == 3 and calls[0][-1] == "--demo"
    assert run_loop([], lambda cmd: 5) == 5


async def test_manager_action_summary_streams_and_expands():
    from textual.app import App
    from crewtop.app import AgentMsg
    from crewtop.manager import OPEN

    raw = '[{"do":"spawn","name":"web-api","task":"use ```py code```"}]'
    text = "Planning.\n" + OPEN + "\n" + raw + "\n```\nReady."
    widget = AgentMsg({"role": "assistant", "text": text}, None)

    class Chat(App):
        def compose(self):
            yield widget

    async with Chat().run_test() as pilot:
        # Existing messages must show their summary on the first mount too.
        assert widget.act.display and widget.act.collapsed
        assert widget.act.title == "Started web-api"
        assert widget.md.source == "Planning.\n\nReady."
        assert widget.raw.render().plain == raw + "\n"
        await pilot.click("CollapsibleTitle")
        assert not widget.act.collapsed and widget.raw.region.height > 0
        widget.act.collapsed = True
        for length in range(1, len(OPEN)):
            widget.set_text("Planning.\n" + OPEN[:length])
            widget.flush()
            assert widget.md.source == "Planning." and not widget.act.display
        for length in range(len(raw) + 1):
            widget.set_text("Planning.\n" + OPEN + "\n" + raw[:length])
            widget.flush()
            assert widget.act.display and widget.act.collapsed
            assert widget.act.title == "Assigning tasks…"
            assert widget.md.source == "Planning."
        widget.set_text(text, final=True)
        widget.flush()
        assert widget.act.title == "Started web-api" and widget.act.collapsed


async def test_manager_unclosed_action_summary():
    from textual.app import App
    from crewtop.app import AgentMsg

    widget = AgentMsg({"role": "assistant", "text": '```crewtop\n[{"do":"stop"'}, None)

    class Chat(App):
        def compose(self):
            yield widget

    async with Chat().run_test():
        assert widget.act.title == "Assigning tasks…"
        widget.set_text(widget.text, final=True)
        widget.flush()
        assert "1 error" in widget.act.title and widget.act.collapsed
        assert not widget.md.display and "unclosed" in widget.raw.render().plain


async def test_slash_menu_picks_and_exact_command_still_sends(tmp_path):
    from crewtop.app import CrewtopApp
    app = CrewtopApp(demo=True, store=tmp_path, web_port=None, scenario="none")
    async with app.run_test(size=(150, 45)) as pilot:
        box, menu = app.query_one("#msg"), app.query_one("#suggest")
        box.focus()
        await pilot.press("slash", "m")
        await pilot.pause()
        assert menu.display and menu.get_option_at_index(0).id == "/manager"
        second = menu.get_option_at_index(1).id
        await pilot.press("down", "enter")
        await pilot.pause()
        assert box.text == f"{second} " and not menu.display
        box.clear()
        await pilot.press("slash", "h", "e", "l", "p")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        assert box.text == "" and type(app.screen).__name__ == "HelpScreen"


async def test_usage_graphs_are_off_until_f5(tmp_path):
    from crewtop.app import CrewtopApp
    app = CrewtopApp(demo=True, store=tmp_path, web_port=None)
    async with app.run_test(size=(150, 45)) as pilot:
        assert not app.query_one("#usage").display
        await pilot.press("f5")
        assert app.query_one("#usage").display


async def test_menu_offers_what_can_follow_a_command(tmp_path, monkeypatch):
    monkeypatch.setattr("crewtop.app.codex_models", lambda: ["gpt-test"])
    app = CrewtopApp(demo=True, store=tmp_path, web_port=None, scenario="team")
    async with app.run_test(size=(150, 42)) as pilot:
        box = app.query_one("#msg")
        rows = lambda text: [w for w, _ in box.options(text)]
        app._agy_models = ["gemini-a", "gemini-b"]
        assert rows("/manager-model ")[-4:] == ["gemini-a", "gemini-b", "claude", "codex"]
        assert rows("/manager-model claude ") == ["opus", "sonnet"]
        assert rows("/manager-model gemini-b") == ["gemini-b"]
        assert rows("/manager-model codex ") == ["gpt-test"]
        assert rows("/eco ") == ["on", "off"] and rows("/worktree of") == ["off"]
        assert "off" in rows("/budget ")
        name = app.agents[0].name
        assert name in rows("/mode ") and rows(f"/mode {name} ")
        assert rows(f"/stop {name} ") == []
        box.focus()
        box.load_text("/manager-model")
        box.quiet = box.text  # menu closed, as if the command was recalled
        await pilot.press("enter")
        await pilot.pause()
        assert box.text == "/manager-model " and box.menu.display


def test_codex_models_come_from_config_and_cache(tmp_path, monkeypatch):
    from crewtop.app import codex_models
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    assert codex_models() == []
    (tmp_path / "config.toml").write_text('model = "b"\n', encoding="utf-8")
    (tmp_path / "models_cache.json").write_text(
        '{"models":[{"slug":"c","visibility":"list","priority":2},{"slug":"x","visibility":"hide","priority":0},'
        '{"slug":"a","visibility":"list","priority":1},{"slug":"b","visibility":"list","priority":3}]}', encoding="utf-8")
    assert codex_models() == ["b", "a", "c"]
    (tmp_path / "models_cache.json").write_text("[]", encoding="utf-8")
    assert codex_models() == ["b"]


async def test_suggestions_float_over_the_panes(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, web_port=None)
    async with app.run_test(size=(120, 30)) as p:
        await p.pause()
        box, menu, feed = app.query_one("#msg"), app.query_one("#suggest"), app.query_one("#feed")
        before = feed.region, box.region
        box.focus()
        await p.press("slash")
        await p.pause()
        assert menu.display and (feed.region, box.region) == before
        assert menu.region.bottom == box.region.y  # sits right on top of the input


async def test_leaving_dashboard_keeps_usage_panel_as_it_was(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, web_port=None)
    async with app.run_test(size=(160, 50)) as p:
        await p.pause()
        usage = app.query_one("#usage")
        for keys, shown in ((("f4", "f4"), False), (("f5",), True), (("f4",), False), (("f4",), True)):
            await p.press(*keys)
            await p.pause()
            assert usage.display is shown, keys
