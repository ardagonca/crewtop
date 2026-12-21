import asyncio
import json
import os
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from crewtop.agent import Agent
from crewtop.manager import check_spawn, run_manager_actions
from crewtop.workspace import Workspace, git
from crewtop.web.server import Bridge, Hub, new_spec
from test_web import cl, H, login


def repo(path):
    path.mkdir(exist_ok=True)
    def run(*args):
        return subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)
    run("init")
    (path / "tracked.txt").write_text("old\n")
    run("add", ".")
    run("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", "initial")
    return run


def test_workspace_persistence_and_initial_path(tmp_path):
    one, two, store = tmp_path / "one", tmp_path / "two", tmp_path / "state"
    one.mkdir(); two.mkdir()
    w = Workspace(one, store)
    w.switch(str(two))
    assert json.loads((store / "workspace.json").read_text())["path"] == str(two)
    restarted = Workspace(one, store)
    assert restarted.path == one  # launch folder is always the initial workspace
    assert restarted.recent == [str(one), str(two)]
    for bad in ("", None, str(tmp_path / "missing")):
        with pytest.raises(ValueError):
            w.switch(bad)
    assert w.path == two


async def test_workspace_api_and_defaults(cl, tmp_path):
    c, hub = cl
    await login(c)
    initial = await (await c.get("/api/workspace", headers=H(c))).json()
    assert initial["path"] == str(tmp_path)
    assert initial["name"] == tmp_path.name and "branch" in initial
    old = await hub.create({"name": "old"})
    folder = tmp_path / "project"
    folder.mkdir(); (folder / "sub").mkdir()
    ws = await c.ws_connect("/ws", headers=H(c))
    r = await c.post("/api/workspace", headers=H(c), json={"path": "project"})
    assert r.status == 200
    switched = await r.json()
    while (event := await ws.receive_json(timeout=4))["type"] != "workspace":
        pass
    assert event["workspace"] == switched
    assert hub.cwd == str(folder) and old.cwd == str(tmp_path)
    default = await hub.create({"name": "default"})
    relative = await hub.create({"name": "relative", "cwd": "sub"})
    assert default.cwd == str(folder) and relative.cwd == str(folder / "sub")
    r = await c.post("/api/workspace", headers=H(c), json={"path": "missing"})
    assert r.status == 400 and "error" in await r.json()
    assert hub.cwd == str(folder)
    await ws.close()


@pytest.mark.parametrize("method,url", [("get", "/api/workspace"), ("post", "/api/workspace"),
                                          ("get", "/api/workspace/changes"), ("get", "/api/workspace/diff?path=x")])
async def test_workspace_guards(cl, method, url):
    c, _ = cl
    request = getattr(c, method)
    assert (await request(url, headers=H(c))).status == 401
    await login(c)
    assert (await request(url, headers={"Host": "evil"})).status == 403
    assert (await request(url, headers={**H(c), "Origin": "http://evil"})).status == 403


def test_git_changes_and_diff(tmp_path):
    root = tmp_path / "repo"
    run = repo(root)
    (root / "tracked.txt").write_text("new\nextra\n")
    (root / "newfolder").mkdir()
    (root / "newfolder" / "untracked.txt").write_text("untracked")
    w = Workspace(root, tmp_path / "store")
    data = w.changes()
    assert data["git"] and not data["truncated"]
    tracked = next(f for f in data["files"] if f["path"] == "tracked.txt")
    assert tracked == {"path": "tracked.txt", "status": "M", "added": 2, "removed": 1}
    assert any(f["path"] == "newfolder/" for f in data["files"])
    assert "+untracked" in w.diff("newfolder/untracked.txt")["diff"]
    assert "+new" in w.diff("tracked.txt")["diff"]
    run("add", "tracked.txt")
    assert "+new" in w.diff("tracked.txt")["diff"]  # staged changes included
    assert w.view()["branch"]
    for value in ("../outside", str(tmp_path / "outside")):
        with pytest.raises(ValueError):
            w.diff(value)


def test_git_subfolder_paths(tmp_path):
    root = tmp_path / "repo"
    run = repo(root)
    sub = root / "sub"
    sub.mkdir(); (sub / "nested.txt").write_text("one\n")
    run("add", ".")
    run("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", "sub")
    (sub / "nested.txt").write_text("two\n")
    data = Workspace(sub, tmp_path / "state").changes()
    assert data["files"] == [{"path": "nested.txt", "status": "M", "added": 1, "removed": 1}]


def test_symlink_escape(tmp_path):
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir(); outside.mkdir()
    try:
        (root / "link").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlink creation is not permitted on this Windows host")
    with pytest.raises(ValueError):
        Workspace(root, tmp_path / "state").diff("link/secret.txt")


def test_changes_cap_and_no_repo(tmp_path):
    w = Workspace(tmp_path, tmp_path / "state")
    data = w.changes()
    assert data["git"] is False and data["note"]
    repo(tmp_path)
    for i in range(305):
        (tmp_path / f"untracked-{i}.txt").touch()
    data = w.changes()
    assert data["git"] and data["truncated"] and len(data["files"]) == 300


def test_git_timeout_and_output_limit(tmp_path, monkeypatch):
    from crewtop import workspace
    import sys
    original = subprocess.Popen
    def fake(args, **kwargs):
        return original([sys.executable, "-c", "import time; time.sleep(10)"], **kwargs)
    monkeypatch.setattr(workspace.subprocess, "Popen", fake)
    monkeypatch.setattr(workspace, "TIMEOUT", 0.1)
    with pytest.raises(OSError):
        git(tmp_path, "status")
    def noisy(args, **kwargs):
        return original([sys.executable, "-c", "print('x'*10000)"], **kwargs)
    monkeypatch.setattr(workspace.subprocess, "Popen", noisy)
    monkeypatch.setattr(workspace, "TIMEOUT", 2)
    data, capped = git(tmp_path, "status", limit=100)
    assert capped and len(data) == 100


async def test_manager_switch_keeps_session_and_queued_turn(cl, tmp_path):
    _, hub = cl
    manager = await hub.ensure_manager()
    manager.session_id = "keep-session"
    manager.status = "working"
    await hub.submit(manager, "queued")
    folder = tmp_path / "next"
    folder.mkdir()
    hub.workspace.switch(str(folder))
    hub.cwd = str(folder)
    ad = SimpleNamespace(running=True, send=AsyncMock(), stop=AsyncMock())
    hub.adapters[manager.id] = ad
    await hub.deliver(manager, manager.queue.pop())
    assert str(folder) in ad.send.call_args.args[0] and "queued" in ad.send.call_args.args[0]
    assert manager.session_id == "keep-session" and manager.cwd == str(tmp_path)
    manager.add_message(role="assistant", text='```crewtop\n[{"do":"spawn","name":"worker","task":"work"}]\n```')
    hub.submit = AsyncMock()
    assert await run_manager_actions(hub, manager) == []
    assert hub.find("worker").cwd == str(folder)


async def test_changes_poll_only_with_clients(cl, monkeypatch):
    c, hub = cl
    threads = []
    data = {"git": False, "files": [], "truncated": False, "note": "none"}
    def changes():
        threads.append(threading.get_ident())
        return data.copy()
    monkeypatch.setattr(hub.workspace, "changes", changes)
    sent = []
    original_push = hub.push
    async def capture(event):
        sent.append(event)
        await original_push(event)
    monkeypatch.setattr(hub, "push", capture)
    await asyncio.sleep(0.05)
    assert threads == []
    await login(c)
    ws = await c.ws_connect("/ws", headers=H(c))
    while (event := await ws.receive_json(timeout=5))["type"] != "changes":
        pass
    assert event["changes"] == data and len(threads) == 1
    assert threads[0] != threading.get_ident()
    await asyncio.sleep(3.2)
    assert len(threads) == 2
    # Identical results do not produce another changes event.
    assert len([e for e in sent if e["type"] == "changes"]) == 1
    await ws.close()
    count = len(threads)
    await asyncio.sleep(3.1)
    assert len(threads) == count


async def test_tui_workspace_header_and_new_agent(tmp_path):
    from crewtop.app import CrewtopApp, NewAgentScreen
    from textual.widgets import Input, Static
    app = CrewtopApp(demo=True, store=tmp_path, web_port=None)
    folder = tmp_path / "chosen-project"
    folder.mkdir()
    async with app.run_test(size=(160, 50)) as pilot:
        bridge = Bridge(app)
        old = app.agents[-1]
        original = old.cwd
        app.workspace.switch(str(folder))
        app.workspace_switched()
        assert bridge.cwd == str(folder) and old.cwd == original
        assert "chosen-project" in str(app.query_one("#top", Static).content)
        app.action_new()
        await pilot.pause()
        assert isinstance(app.screen, NewAgentScreen)
        assert app.screen.query_one("#cwd", Input).value == str(folder)
