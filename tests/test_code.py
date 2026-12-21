"""Code editor: lazy highlighting, completion, auto-indent, safe saving."""
import asyncio

from crewtop.agent import Agent
from crewtop.app import CrewtopApp, git_info, git_marks, short_model, tool_arg
from crewtop.parser import Event


def make_app(tmp_path):
    return CrewtopApp(demo=True, store=tmp_path, scenario="none")


async def open_in(app, pilot, f, text):
    f.write_bytes(text.encode())
    app.open_file(f)
    app.editor.focus()
    await pilot.pause()
    return app.editor


async def test_highlight_matches_full_query_and_is_lazy(tmp_path):
    src = "".join(f'def f{i}(a):\n    """doc\n    more"""\n    return "x" + str(a)  # c\n' for i in range(100))
    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)) as pilot:
        ed = await open_in(app, pilot, tmp_path / "a.py", src)
        colors = {str(s.style.color.name) for s in ed.render_line(0) if s.style and s.style.color}
        assert len(colors) > 2  # really coloured on screen
        assert 350 not in ed._highlights  # far lines are not computed yet
        want = {}
        for name, nodes in ed.document.query_syntax_tree(ed._highlight_query).items():
            for n in nodes:
                (r0, c0), (r1, c1) = n.start_point, n.end_point
                for row in range(r0, r1 + 1):
                    want.setdefault(row, []).append((c0 if row == r0 else 0, c1 if row == r1 else None, name))
        for row in range(ed.document.line_count):
            assert sorted(ed._highlights[row], key=str) == sorted(want.get(row, []), key=str), row


async def test_completion_tab_and_indent(tmp_path):
    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)) as pilot:
        ed = await open_in(app, pilot, tmp_path / "a.py", "customer_name = 1\n")
        ed.move_cursor((1, 0))
        await pilot.press(*"if cus")
        assert ed.suggestion == "tomer_name"
        await pilot.press("tab", ":", "enter", "x")
        assert ed.text == "customer_name = 1\nif customer_name:\n    x"
        await pilot.press("enter", "y")
        assert ed.text.endswith("\n    x\n    y")
        ed.move_cursor((1, 5))  # middle of a word: nothing to insert there
        await pilot.pause()
        assert ed.suggestion == ""


async def test_command_box_completes_agents_and_commands(tmp_path):
    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)) as pilot:
        app.agents.append(Agent(name="refactor", status="idle"))
        box = app.query_one("#msg")
        await pilot.press(*"@ref", "tab")
        assert box.text == "@refactor "
        box.clear()
        await pilot.press(*"/st", "tab", *"re", "tab")
        assert box.text == "/stop refactor "


async def test_save_keeps_line_endings(tmp_path):
    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)) as pilot:
        for name, nl in (("lf.py", b"\n"), ("crlf.py", b"\r\n")):
            ed = await open_in(app, pilot, tmp_path / name, "a" + nl.decode() + "b" + nl.decode())
            assert not app.dirty
            await pilot.press("z", "ctrl+s")
            assert (tmp_path / name).read_bytes() == b"za" + nl + b"b" + nl


async def test_save_warns_before_overwriting_agents_work(tmp_path):
    f = tmp_path / "a.py"
    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)) as pilot:
        await open_in(app, pilot, f, "v1\n")
        await pilot.press("m")
        f.write_text("agent\n", encoding="utf-8")
        await pilot.press("ctrl+s")
        assert f.read_text(encoding="utf-8") == "agent\n" and app.dirty
        await pilot.press("ctrl+s")
        assert f.read_text(encoding="utf-8") == "mv1\n" and not app.dirty


async def test_removed_agent_is_not_saved_again(tmp_path):
    app = CrewtopApp(store=tmp_path)
    async with app.run_test():
        a = Agent(name="gone", cwd=str(tmp_path))
        app.agents.append(a)
        app.save(a)
        await app.command("/rm gone")
        app.handle(a, Event("exit", {"code": 0}))  # the process reports its end a moment later
        assert not list(tmp_path.glob("*.json"))


async def test_active_tab_visible_and_clickable_when_narrow(tmp_path):
    app = make_app(tmp_path)
    async with app.run_test(size=(110, 30)) as pilot:
        for i in range(8):
            await open_in(app, pilot, tmp_path / f"long_name_{i}.py", "x\n")
        bar = app.query_one("#tabbar")
        start, end, _, p = next(s for s in bar.spans if s[3] == app.file)
        assert bar.render().plain[start:end].strip().startswith("py long_name_7.py") and end <= bar.size.width
        first = bar.spans[0]
        await pilot.click("#tabbar", offset=(first[0] + 2, 0))
        assert app.file == first[3]


async def test_background_is_the_terminals_own(tmp_path):
    app = make_app(tmp_path)
    async with app.run_test(size=(150, 45)) as pilot:
        await pilot.pause()
        assert app.native_ansi_color  # otherwise Textual replaces ansi_default by an opaque colour
        for sel in ("#editor", "#tree", "#feed", "#msg"):
            bg = app.query_one(sel).styles.background
            assert bg.ansi == -1 or bg.a == 0, sel


async def test_git_marks_and_info_in_a_real_repo(tmp_path):
    async def git(*a):
        p = await asyncio.create_subprocess_exec("git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com", *a,
                                                 stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        assert await p.wait() == 0
    await git("init", "-b", "trunk")
    assert git_info(str(tmp_path)) == ("trunk", 0, 0)  # no commit yet
    for n in ("mod.py", "old.py", "del.py"):
        (tmp_path / n).write_text(n * 20, encoding="utf-8")
    await git("add", ".")
    await git("commit", "-m", "x")
    (tmp_path / "mod.py").write_text("2", encoding="utf-8")
    (tmp_path / "del.py").unlink()
    await git("mv", "old.py", "new.py")
    (tmp_path / "çığ dosya.py").write_text("3", encoding="utf-8")
    got = {p.name: m[0] for p, m in git_marks(tmp_path).items()}
    assert got == {"mod.py": "M", "del.py": "D", "new.py": "R", "çığ dosya.py": "U"}
    assert git_info(str(tmp_path)) == ("trunk", 1, 3)


def test_labels(tmp_path):
    assert short_model("claude-haiku-4-5-20251001") == "haiku-4-5" and short_model("") == "-"
    assert tool_arg({"input": {"file_path": str(tmp_path / "a" / "b.py")}}, str(tmp_path)).replace("\\", "/") == "a/b.py"
    assert tool_arg({"input": {"description": "d", "command": "ls"}}, str(tmp_path)) == "ls"
