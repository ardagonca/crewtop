from crewtop import notify
from crewtop.agent import Agent
from crewtop.app import NEXT_MODE, CrewtopApp


def app_for(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, web_port=None, scenario="none")
    app.rung = []
    app.ring = lambda title, body: app.rung.append(title)
    real = app.check_notify  # the app's own 1 s timer must not mix real time into the fake clock
    app.check_notify = lambda now=None: None if now is None else real(now)
    return app


def test_no_step_leads_to_a_mode_without_a_sandbox():
    targets = {m for steps in NEXT_MODE.values() for m in steps.values()}
    assert not targets & {"bypassPermissions", "bypass", "full-auto"}


async def test_allow_raises_one_step_and_continues(tmp_path):
    app = app_for(tmp_path)
    async with app.run_test(size=(150, 45)) as pilot:
        a = Agent(name="docs", status="waiting", permission_mode="manual")
        app.agents.append(a)
        await app.allow()
        await pilot.pause(.2)
        assert a.permission_mode == "acceptEdits"
        assert any(m["role"] == "user" and m["text"].startswith("Permission granted") for m in a.messages)
        await app.allow("nobody")  # says so, changes nothing
        assert a.permission_mode == "acceptEdits"


async def test_rings_once_for_waiting_and_for_a_finished_run(tmp_path):
    app = app_for(tmp_path)
    async with app.run_test(size=(150, 45)):
        a = Agent(name="docs", status="working")
        app.agents.append(a)
        app.check_notify(0)
        a.status = "idle"
        app.check_notify(20)
        app.check_notify(21)
        assert app.rung == []  # not quiet long enough yet
        app.check_notify(24)
        app.check_notify(30)
        assert app.rung == ["crewtop: work finished"]
        a.status = "waiting"
        app.check_notify(31)
        app.check_notify(32)
        assert app.rung[1:] == ["crewtop needs you"]


def test_toast_text_never_becomes_code(monkeypatch):
    calls = []
    monkeypatch.setattr(notify.os, "name", "nt")
    notify.toast("t", "'; Remove-Item x", run=lambda cmd, **kw: calls.append((cmd, kw)))
    cmd, kw = calls[0]
    assert "Remove-Item" not in cmd[-1] and kw["env"]["CREWTOP_BODY"] == "'; Remove-Item x"
