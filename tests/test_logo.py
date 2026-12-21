from crewtop import logo


def test_every_frame_has_the_same_size():
    for tick in range(80):
        lines = logo.crew(tick).plain.split("\n")
        assert len(lines) == logo.HEIGHT and {len(line) for line in lines} == {logo.WIDTH}


async def test_splash_reports_the_tools_and_ends_on_a_key():
    app = logo.SplashApp(which=lambda name: "/bin/x" if name == "agy" else None)
    async with app.run_test(size=(90, 30)) as pilot:
        app.tick = 30
        app.draw()
        assert app.have == {"claude": False, "agy": True, "codex": False}
        await pilot.press("a")


async def test_splash_ends_by_itself():
    app = logo.SplashApp(which=lambda name: None)
    async with app.run_test(size=(90, 30)) as pilot:
        await pilot.pause(4.2)
    assert not app.is_running


def test_splash_frames_keep_their_size_and_bots_drop_in():
    have = {"claude": True, "agy": False, "codex": True}
    first = logo.splash_frame(0, have, 38).plain
    last = logo.splash_frame(38, have, 38).plain
    for frame in (first, last):
        lines = frame.split("\n")
        assert len(lines) == logo.SPLASH_H and {len(line) for line in lines} == {logo.SPLASH_W}
    assert "✓ claude" in last and "✗ agy" in last and "100%" in last
    assert last.count("●") + last.count("─") >= 6 > first.count("●")
