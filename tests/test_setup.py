from types import SimpleNamespace

from crewtop import setup_wizard as sw


def runner(calls, code=0):
    def run(cmd, **kw):
        calls.append(cmd)
        return SimpleNamespace(returncode=code)
    return run


async def ready(app, pilot):
    await app.workers.wait_for_complete()
    await pilot.pause()
    return app.query_one("#menu")


def test_check_reports_missing_and_signed_out():
    rows = sw.check(which=lambda k: "/bin/claude" if k == "claude" else None, run=runner([], code=1))
    assert "giriş yapılmamış" in sw.status(*rows[0]).plain
    assert "yüklü değil" in sw.status(*rows[1]).plain


def test_banner_types_in_then_stays_full():
    assert not sw.banner(0).plain.strip()
    assert sw.banner(100).plain == "\n".join(sw.BANNER)


async def test_enter_on_installed_tool_runs_its_own_login():
    calls = []
    app = sw.SetupApp(which=lambda k: f"/bin/{k}", run=runner(calls))
    async with app.run_test(size=(80, 30)) as pilot:
        menu = await ready(app, pilot)
        menu.highlighted = 0
        await pilot.press("enter")
        await ready(app, pilot)
    assert ["/bin/claude", "auth", "login"] in calls


async def test_install_needs_an_explicit_yes():
    calls = []
    app = sw.SetupApp(which=lambda k: None, run=runner(calls))
    async with app.run_test(size=(80, 30)) as pilot:
        menu = await ready(app, pilot)
        await pilot.press("1")
        await pilot.pause()
        await pilot.press("enter")  # the pointer starts on "Hayır"
        await pilot.pause()
        assert calls == []
        await pilot.press("1")
        await pilot.pause()
        await pilot.press("2")
        await ready(app, pilot)
    assert calls == [sw.TOOLS[0].install]


async def test_start_leaves_with_start():
    app = sw.SetupApp(which=lambda k: None, run=runner([]))
    async with app.run_test(size=(80, 30)) as pilot:
        menu = await ready(app, pilot)
        menu.highlighted = menu.get_option_index("start")
        await pilot.press("enter")
    assert app.return_value == "start"
