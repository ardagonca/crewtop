import asyncio
import base64
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiohttp import FormData

from crewtop import uploads
from crewtop.adapters import AgyAdapter, ClaudeCodeAdapter, CodexAdapter
from crewtop.agent import Agent
from crewtop.core import Limits
from crewtop.discovery import discover
from crewtop.manager import run_manager_actions
from crewtop.web.server import Bridge, flatten
from test_web import cl, H, login


def stored(name="picture.png", data=b"image"):
    ident = "a" * 32
    folder = uploads.UPLOADS / ident
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)
    (folder / "meta.json").write_text(json.dumps({"name": name}))
    return uploads.resolve([ident])


def multipart(name="picture.png", data=b"image"):
    form = FormData(quote_fields=False)
    form.add_field("file", data, filename=name, content_type="image/png")
    return form


@pytest.mark.parametrize("name", ["../../escape.png", r"..\..\escape.png", "C:\\tmp\\escape.png", "/tmp/escape.png", "meta.json", "META.JSON", "CON", ".."])
async def test_upload_sanitized_and_deleted(cl, name):
    c, _ = cl
    await login(c)
    r = await c.post("/api/uploads", headers=H(c), data=multipart(name))
    assert r.status == 200
    data = await r.json()
    assert set(data) == {"id", "name", "size", "mime"}
    assert data["size"] == 5
    f = uploads.resolve([data["id"]])[0]
    assert Path(f["path"]).parent == uploads.UPLOADS / data["id"]
    assert Path(f["path"]).read_bytes() == b"image"
    assert (await c.delete("/api/uploads/" + data["id"], headers=H(c))).status == 200
    assert not Path(f["path"]).exists()


async def test_size_limit_and_cleanup(cl, monkeypatch):
    c, _ = cl
    await login(c)
    monkeypatch.setattr(uploads, "MAX_UPLOAD", 10)
    assert (await c.post("/api/uploads", headers=H(c), data=multipart(data=b"a" * 10))).status == 200
    r = await c.post("/api/uploads", headers=H(c), data=multipart(data=b"a" * 11))
    assert r.status == 413 and "error" in await r.json()
    assert len(list(uploads.UPLOADS.iterdir())) == 1


@pytest.mark.parametrize("method,url", [("post", "/api/uploads"), ("delete", "/api/uploads/abc"), ("get", "/api/fs"), ("get", "/api/skills")])
async def test_new_routes_guarded(cl, method, url):
    c, _ = cl
    request = getattr(c, method)
    assert (await request(url, headers=H(c))).status == 401
    assert (await request(url + "?t=tok", headers=H(c))).status == 401
    await login(c)
    for headers in ({"Host": "evil"}, {**H(c), "Origin": "http://evil"}):
        assert (await request(url, headers=headers)).status == 403


async def test_unknown_attachments_and_feed(cl):
    c, hub = cl
    await login(c)
    files = stored()
    ident = files[0]["id"]
    for ids in (["b" * 32], ["../bad"], "wrong", [None]):
        r = await c.post("/api/agents", headers=H(c), json={"name": "w", "attachments": ids})
        assert r.status == 400
        assert hub.find("w") is None
    assert (await c.post("/api/agents", headers=H(c), json={"name": "w"})).status == 201
    ad = SimpleNamespace(running=True, send_attachments=AsyncMock(), stop=AsyncMock())
    hub.adapters[hub.find("w").id] = ad
    for url in ("/api/agents/w/send", "/api/manager"):
        assert (await c.post(url, headers=H(c), json={"text": "read", "attachments": ["b" * 32]})).status == 400
    assert (await c.post("/api/agents/w/send", headers=H(c), json={"attachments": [ident]})).status == 200
    await asyncio.sleep(0)
    ad.send_attachments.assert_awaited_once_with("", files)
    feed = await (await c.get("/api/agents/w/feed", headers=H(c))).json()
    assert feed[0]["attachments"] == uploads.public(files)
    assert "path" not in feed[0]["attachments"][0]


async def test_create_manager_and_queue(cl):
    c, hub = cl
    await login(c)
    files = stored()
    # Capture submissions without starting any real CLI.
    hub.submit = AsyncMock()
    for url, data in (("/api/agents", {"name": "w", "task": "read"}), ("/api/manager", {"text": "read"})):
        r = await c.post(url, headers=H(c), json={**data, "attachments": [files[0]["id"]]})
        assert r.status in (200, 201)
        await asyncio.sleep(0)
        assert hub.submit.call_args.args[2] == files
    del hub.submit
    a = hub.find("w")
    a.status = "working"
    await hub.submit(a, "later", files)
    assert a.queue[0]["upload_files"] == files
    ad = SimpleNamespace(running=True, send_attachments=AsyncMock(), stop=AsyncMock())
    hub.adapters[a.id] = ad
    await hub.deliver(a, a.queue.pop())
    ad.send_attachments.assert_awaited_once_with("later", files)


async def test_native_and_path_delivery(monkeypatch):
    files = stored()
    pdf = {**files[0], "mime": "application/pdf"}
    agent = Agent(name="a", role="manager")
    claude = ClaudeCodeAdapter(agent, lambda e: None)
    sink = SimpleNamespace(write=lambda data: writes.append(json.loads(data)), drain=AsyncMock())
    writes = []
    claude.proc = SimpleNamespace(stdin=sink)
    await claude.send_attachments("read", files + [pdf])
    content = writes[0]["message"]["content"]
    assert [c["type"] for c in content] == ["text", "image", "document"]
    assert base64.b64decode(content[1]["source"]["data"]) == b"image"
    assert files[0]["path"] in content[0]["text"].replace("\\\\", "\\")
    command = claude.command(None)
    assert command[command.index("--tools") + 1] == ""  # a Claude manager gets no tools
    agy = AgyAdapter(agent, lambda e: None)
    agy.send = AsyncMock()
    await agy.send_attachments("read", files + [pdf])
    assert files[0]["path"] in agy.send.call_args.args[0].replace("\\\\", "\\")
    cmd = agy.command(None)
    assert cmd[cmd.index("--add-dir") + 1] == str(uploads.UPLOADS.resolve())
    codex = CodexAdapter(agent, lambda e: None)
    commands = []
    async def send(text):
        commands.append((codex.command(), text))
    codex.send = send
    for thread in (None, "thread"):
        codex.thread = thread
        await codex.send_attachments("read", files + [pdf])
        cmd, text = commands[-1]
        assert cmd.count("--image") == 1 and files[0]["path"] in cmd
        assert "--add-dir" not in cmd
        assert files[0]["path"] in text.replace("\\\\", "\\")
    assert "--image" not in codex.command()


async def test_fs_and_skills_routes(cl, tmp_path, monkeypatch):
    c, _ = cl
    await login(c)
    (tmp_path / "folder").mkdir()
    (tmp_path / "secret.txt").write_text("hidden")
    r = await c.get("/api/fs", headers=H(c), params={"path": str(tmp_path)})
    d = await r.json()
    assert "folder" in [f["name"] for f in d["dirs"]]
    assert "secret.txt" not in json.dumps(d)
    assert d["path"] == str(tmp_path.resolve()) and isinstance(d["drives"], list)
    for path, status in ((tmp_path / "missing", 404), (tmp_path / "secret.txt", 400)):
        r = await c.get("/api/fs", headers=H(c), params={"path": str(path)})
        assert r.status == status and "error" in await r.json()
    r = await c.get("/api/skills", headers=H(c), params={"cwd": str(tmp_path)})
    assert {p["backend"] for p in (await r.json())["providers"]} == {"claude", "codex", "agy"}


async def test_fs_home_and_denied(cl, tmp_path, monkeypatch):
    c, _ = cl
    await login(c)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    d = await (await c.get("/api/fs", headers=H(c))).json()
    assert d["path"] == str(tmp_path.resolve())
    original = Path.iterdir
    def denied(path):
        if path == tmp_path:
            raise PermissionError("denied")
        return original(path)
    monkeypatch.setattr(Path, "iterdir", denied)
    r = await c.get("/api/fs", headers=H(c))
    assert r.status == 403 and "denied" in (await r.json())["error"]


def test_discovery_metadata_only(tmp_path):
    home, project = tmp_path / "home", tmp_path / "project"
    for parent in (home / ".claude", project / ".agents", project / ".agent"):
        folder = parent / "skills" / "sample"
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text('---\nname: sample\ndescription: "A useful skill"\n---\nBODY_SECRET')
    folder = home / ".claude" / "plugins"
    folder.mkdir()
    plugin = project / "plugin"
    (plugin / ".claude-plugin").mkdir(parents=True)
    (plugin / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "test", "description": "Plugin", "version": "1", "env": "ENV_SECRET"}))
    (folder / "installed_plugins.json").write_text(json.dumps({"plugins": {"test@local": [{"installPath": str(plugin), "version": "1"}]}}))
    (folder.parent / "settings.json").write_text(json.dumps({"enabledPlugins": {"test@local": True}, "env": "CONFIG_SECRET"}))
    data = discover(str(project), home)
    for provider in data["providers"]:
        assert any(s["description"] == "A useful skill" for s in provider["skills"])
    assert data["providers"][0]["plugins"] == [{"name": "test", "description": "Plugin", "version": "1", "enabled": True}]
    assert "SECRET" not in json.dumps(data)


async def test_manager_forwards_upload_ids(cl):
    _, hub = cl
    files = stored()
    mgr = await hub.ensure_manager()
    mgr.add_message(role="assistant", text='```crewtop\n' + json.dumps([{"do": "spawn", "name": "reader", "task": "read", "attachments": [files[0]["id"]]}]) + '\n```')
    hub.submit = AsyncMock()
    assert await run_manager_actions(hub, mgr) == []
    await asyncio.sleep(0)
    assert hub.submit.call_args.args[2] == files


async def test_bridge_preserves_uploads():
    files = stored()
    a = Agent(name="a")
    from crewtop.workspace import Workspace
    store = uploads.UPLOADS.parent
    app = SimpleNamespace(agents=[a], submit=AsyncMock(), workspace=Workspace(Path.cwd(), store),
                          limits=Limits(store, persist=False))
    bridge = Bridge(app)
    bridge.sync = lambda: None
    await bridge.submit(a, "read", files)
    app.submit.assert_awaited_once_with(a, "read", files)


async def test_tui_attachment_delivery(tmp_path, monkeypatch):
    from crewtop.app import CrewtopApp
    app = CrewtopApp(demo=True, store=tmp_path, web_port=0)
    files = stored()
    a = Agent(name="reader", status="working")
    app.refresh_ui = lambda: None
    app.save = lambda a: None
    ad = SimpleNamespace(running=True, send_attachments=AsyncMock())
    app.adapter = lambda a: ad
    await app.submit(a, "read", files)
    assert flatten(a)[0]["attachments"] == uploads.public(files)
    assert a.queue[0]["upload_files"] == files
    await app.deliver(a, a.queue.pop())
    ad.send_attachments.assert_awaited_once_with("read", files)
