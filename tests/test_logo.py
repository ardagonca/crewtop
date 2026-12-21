from crewtop import logo


def test_every_frame_has_the_same_size():
    for tick in range(80):
        lines = logo.crew(tick).plain.split("\n")
        assert len(lines) == logo.HEIGHT and {len(line) for line in lines} == {logo.WIDTH}


async def test_splash_reports_the_tools_and_ends_on_a_key():
    app = logo.SplashApp(which=lambda name: "/bin/x" if name == "agy" else None)
    async with app.run_test(size=(90, 30)) as pilot:
        app.tick = 15
        app.draw()
        assert app.have == {"claude": False, "agy": True, "codex": False}
        await pilot.press("a")


async def test_splash_ends_by_itself():
    app = logo.SplashApp(which=lambda name: None)
    async with app.run_test(size=(90, 30)) as pilot:
        await pilot.pause(2.6)
    assert not app.is_running
