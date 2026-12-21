from pathlib import Path

from crewtop.agent import Agent
from crewtop.app import CrewtopApp, diff_text, fuzzy, git_marks, list_files
from crewtop.parser import Event


def make_app(tmp_path):
    return CrewtopApp(demo=True, store=tmp_path, scenario="none")


def test_fuzzy():
    assert fuzzy("app", "crewtop/app.py") > fuzzy("app", "crewtop/adapters.py") if fuzzy("app", "crewtop/adapters.py") else True
    assert fuzzy("zzz", "app.py") is None
    assert fuzzy("mgr", "crewtop/manager.py") is not None  # subsequence
    assert fuzzy("pa", "parser.py") > fuzzy("pa", "xxxxxxxxxxpxxaxxx")  # consecutive + word start beats scattered


def test_list_files_skips_junk(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "x").write_text("1")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "y.pyc").write_text("1")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("1")
    assert [p.name for p in list_files(tmp_path)] == ["a.py"]


def test_diff_text():
    t = diff_text("a\nb\n", "a\nc\n")
    assert "-b" in t.plain and "+c" in t.plain
    assert "unchanged" in diff_text("x", "x").plain


def test_git_marks_non_repo(tmp_path):
    assert git_marks(tmp_path / "nope") == {}


async def test_tabs_open_switch_close(tmp_path):
    a, b = tmp_path / "a.py", tmp_path / "b.md"
    a.write_text("x = 1\n", encoding="utf-8")
    b.write_text("# hi\n", encoding="utf-8")
    app = make_app(tmp_path)
    async with app.run_test(size=(170, 50)) as pilot:
        app.open_file(a)
        app.open_file(b)
        await pilot.pause()
        assert app.file == b.resolve() and app.editor.text == "# hi\n"
        bar = app.query_one("#tabbar").render().plain
        assert "a.py" in bar and "b.md" in bar
        app.switch_to(a.resolve())
        assert app.editor.text == "x = 1\n" and app.editor.language == "python"
        app.editor.load_text("x = 2\n")  # edit a.py
        app.switch_to(b.resolve())
        app.switch_to(a.resolve())
        assert app.editor.text == "x = 2\n"  # buffer survives tab switches
        await pilot.press("ctrl+w")  # dirty → warns, keeps the tab
        assert a.resolve() in app.docs
        await pilot.press("ctrl+w")  # second press discards
        assert a.resolve() not in app.docs and app.file == b.resolve()
        await pilot.press("ctrl+w")
        assert not app.docs and app.file is None and app.editor.read_only


async def test_tab_click_switches_and_closes(tmp_path):
    a, b = tmp_path / "a.py", tmp_path / "b.py"
    a.write_text("1\n", encoding="utf-8")
    b.write_text("2\n", encoding="utf-8")
    app = make_app(tmp_path)
    async with app.run_test(size=(170, 50)) as pilot:
        app.open_file(a)
        app.open_file(b)
        await pilot.pause()
        bar = app.query_one("#tabbar")
        start, end, close_x, p = bar.spans[0]
        await pilot.click("#tabbar", offset=(start + 2, 0))
        assert app.file == a.resolve()
        await pilot.click("#tabbar", offset=(close_x, 0))  # the × of the first tab
        assert a.resolve() not in app.docs


async def test_find_goto_and_status_bar(tmp_path):
    f = tmp_path / "f.py"
    f.write_text("alpha\nbeta\ngamma beta\n", encoding="utf-8")
    app = make_app(tmp_path)
    async with app.run_test(size=(170, 50)) as pilot:
        app.open_file(f)
        await pilot.press("ctrl+f")
        await pilot.press(*"beta", "enter")
        await pilot.pause()
        assert app.editor.selected_text == "beta" and app.editor.cursor_location[0] == 1
        app.find_next("beta")  # next match is on line 3, then wraps
        assert app.editor.cursor_location[0] == 2
        app.find_next("beta")
        assert app.editor.cursor_location[0] == 1
        await pilot.press("ctrl+g")
        await pilot.press("3", "enter")
        await pilot.pause()
        assert app.editor.cursor_location[0] == 2
        assert "Ln 3" in app.query_one("#status").render().plain and "python" in app.query_one("#status").render().plain


async def test_quick_open_opens_best_match(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "parser.py").write_text("p\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("r\n", encoding="utf-8")
    app = make_app(tmp_path)
    app.root = tmp_path
    async with app.run_test(size=(170, 50)) as pilot:
        await pilot.press("ctrl+p")
        assert app.screen.__class__.__name__ == "QuickOpen"
        await pilot.press(*"pars", "enter")
        await pilot.pause()
        assert app.file == (tmp_path / "src" / "parser.py").resolve()


async def test_agent_edit_opens_file_with_diff_and_marks_it(tmp_path):
    f = tmp_path / "work.py"
    f.write_text("old = 1\n", encoding="utf-8")
    app = make_app(tmp_path)
    async with app.run_test(size=(170, 50)) as pilot:
        agent = Agent(name="bot", status="idle")
        app.agents.append(agent)
        tool = Event("tool_use", {"id": "e1", "name": "Edit", "input": {"file_path": str(f)}})
        app.handle(agent, tool)  # snapshot happens here, before the tool runs
        f.write_text("new = 2\n", encoding="utf-8")  # the agent's tool writes the file
        app.handle(agent, Event("tool_result", {"id": "e1", "content": "ok", "is_error": False}))
        await pilot.pause()
        assert app.file == f.resolve() and app.editor.text == "new = 2\n"
        doc = app.docs[f.resolve()]
        assert doc.by[0] == agent.name and doc.before == "old = 1\n"
        assert agent.name in app.query_one("#tabbar").render().plain and "edited" in app.query_one("#status").render().plain
        await pilot.press("ctrl+d")
        assert app.query_one("#diffbox").display and not app.editor.display
        shown = app.query_one("#diff").render().plain
        assert "-old = 1" in shown and "+new = 2" in shown
        await pilot.press("ctrl+d")
        assert app.editor.display and not app.query_one("#diffbox").display
        assert f.resolve() in app.touched


async def test_agent_edit_never_overwrites_unsaved_work(tmp_path):
    f = tmp_path / "mine.py"
    f.write_text("v1\n", encoding="utf-8")
    app = make_app(tmp_path)
    async with app.run_test(size=(170, 50)) as pilot:
        app.open_file(f)
        app.editor.load_text("my unsaved edit\n")
        await pilot.pause()
        agent = Agent(name="bot", status="idle")
        app.agents.append(agent)
        app.handle(agent, Event("tool_use", {"id": "e2", "name": "Write", "input": {"file_path": str(f)}}))
        f.write_text("agent wrote this\n", encoding="utf-8")
        app.handle(agent, Event("tool_result", {"id": "e2", "content": "ok", "is_error": False}))
        await pilot.pause()
        assert app.editor.text == "my unsaved edit\n"  # untouched


async def test_diff_without_agent_edit_warns(tmp_path):
    f = tmp_path / "p.py"
    f.write_text("1\n", encoding="utf-8")
    app = make_app(tmp_path)
    async with app.run_test(size=(170, 50)) as pilot:
        app.open_file(f)
        await pilot.press("ctrl+d")
        assert not app.query_one("#diffbox").display
