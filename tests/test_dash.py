"""Dashboard (F4): panels render, selection moves, quota is parsed."""
from crewtop.app import CrewtopApp, fmt_reset
from crewtop.parser import parse_line

RL = ('{"type":"rate_limit_event","rate_limit_info":{"unifiedWindows":{"five_hour":{"utilization":0.29,"resetsAt":1797779400},'
      '"seven_day":{"utilization":0.26,"resetsAt":1798034400}}}}')


def test_quota_event_parsed():
    ev = parse_line(RL)[0]
    assert ev.kind == "quota" and ev.data["windows"]["five_hour"] == (0.29, 1797779400)


async def test_dashboard_renders_and_selects(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, scenario="flat")
    async with app.run_test(size=(180, 50)) as pilot:
        await pilot.pause(0.3)
        await pilot.press("f4")
        await pilot.pause(0.5)
        txt = lambda i: app.query_one(i).render().plain  # noqa: E731
        assert app.dash and "CLAUDE" in txt("#d-quota") and "29%" in txt("#d-quota")
        assert "api-refactor" in txt("#d-rows") and "Token Rate" in txt("#d-rate")
        await pilot.press("alt+down")
        assert app.sel == 1 and "Total" in txt("#d-tok")
        await pilot.press("f4")
        assert not app.dash


def test_fmt_reset():
    assert fmt_reset(0) == "0h 00m"
