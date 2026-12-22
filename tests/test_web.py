import json
import asyncio
import socket

import pytest
from aiohttp.test_utils import TestClient, TestServer

from crewtop.web.server import Hub, make_app

TOKEN = "tok"


@pytest.fixture
async def cl(tmp_path):
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        port = k.getsockname()[1]
    hub = Hub(demo=True, store=tmp_path, cwd=str(tmp_path))
    c = TestClient(TestServer(make_app(hub, TOKEN, port), port=port))
    await c.start_server()
    yield c, hub
    await c.close()


H = lambda c: {"Host": f"127.0.0.1:{c.port}"}  # noqa: E731


async def login(c):
    r = await c.get(f"/?t={TOKEN}", headers=H(c))
    assert r.status == 200 and "HttpOnly" in r.headers["Set-Cookie"] and "SameSite=Strict" in r.headers["Set-Cookie"]


async def test_auth_required(cl):
    c, _ = cl
    assert (await c.get("/api/agents", headers=H(c))).status == 401
    assert (await c.get("/api/agents?t=bad", headers=H(c))).status == 401
    await login(c)
    assert (await c.get("/api/agents", headers=H(c))).status == 200


async def test_bad_origin_and_host(cl):
    c, _ = cl
    await login(c)
    assert (await c.get("/api/agents", headers={**H(c), "Origin": "http://evil.com"})).status == 403
    assert (await c.get("/api/agents", headers={"Host": "evil.com"})).status == 403
    assert (await c.get("/api/agents", headers={**H(c), "Origin": f"http://localhost:{c.port}"})).status == 200


async def test_spawn_list_stop(cl, tmp_path):
    c, _ = cl
    await login(c)
    r = await c.post("/api/agents", headers=H(c), json={"name": "w1", "backend": "claude", "model": "haiku", "mode": "plan", "cwd": str(tmp_path), "task": "hi"})
    assert r.status == 201
    for _ in range(100):  # the demo adapter's scripted turn takes a few seconds
        (a,) = await (await c.get("/api/agents", headers=H(c))).json()
        if a["status"] == "idle" and a["tokens"]:
            break
        await asyncio.sleep(0.1)
    (a,) = await (await c.get("/api/agents", headers=H(c))).json()
    assert a["name"] == "w1" and a["task"] == "hi" and a["tokens"] > 0
    feed = await (await c.get("/api/agents/w1/feed", headers=H(c))).json()
    assert feed[0]["role"] == "user" and any(m["role"] == "agent" for m in feed)
    assert (await c.post("/api/agents/w1/stop", headers=H(c))).status == 200
    assert await (await c.get("/api/agents", headers=H(c))).json() == []  # stopped agents are hidden by default
    assert (await (await c.get("/api/agents?stopped=1", headers=H(c))).json())[0]["status"] == "stopped"
    # same name as a stopped agent replaces it
    assert (await c.post("/api/agents", headers=H(c), json={"name": "w1", "cwd": str(tmp_path)})).status == 201
    assert len(await (await c.get("/api/agents", headers=H(c))).json()) == 1
    assert (await c.delete("/api/agents/w1", headers=H(c))).status == 200
    assert await (await c.get("/api/agents", headers=H(c))).json() == []
    meta = await (await c.get("/api/meta", headers=H(c))).json()
    assert "claude" in meta["backends"] and "codex" in meta["modes"]
    assert set(await (await c.get("/api/usage", headers=H(c))).json()) == {"tokens", "cost", "net_down", "net_up", "net_rate"}


async def test_office_assets_served_and_linked(cl, tmp_path):
    c, _ = cl
    await login(c)
    page = await (await c.get("/", headers=H(c))).text()
    assert 'src="office.js"' in page and 'href="office.css"' in page and 'id="office-canvas"' in page
    for f, needle in (("office.js", "office-canvas"), ("office.css", "pixelated")):
        r = await c.get(f"/{f}", headers=H(c))
        assert r.status == 200 and needle in await r.text()
    r = await c.post("/api/agents", headers=H(c), json={"name": "w9", "cwd": str(tmp_path)})
    assert (await r.json())["color"].startswith("#")  # office.agent_color reused for the sprite shirt


async def test_ws_requires_cookie_and_pushes(cl, tmp_path):
    c, _ = cl
    r = await c.get("/ws", headers=H(c))
    assert r.status == 401
    await login(c)
    ws = await c.ws_connect("/ws", headers=H(c))
    await c.post("/api/agents", headers=H(c), json={"name": "w2", "cwd": str(tmp_path)})
    assert (await ws.receive_json(timeout=3))["type"] == "agent"
    await ws.close()


@pytest.mark.parametrize("backend,reported,expected", [("agy", 12.5, None), ("codex", 12.5, None), ("claude", 12.5, 12.5), ("claude", 0.0, 0.0)])
async def test_agent_cost_matches_stats_in_rest_and_ws(cl, tmp_path, backend, reported, expected):
    c, hub = cl
    await login(c)
    ws = await c.ws_connect("/ws", headers=H(c))
    try:
        response = await c.post("/api/agents", headers=H(c), json={"name": "cost-check", "backend": backend, "cwd": str(tmp_path)})
        assert response.status == 201
        created = await response.json()
        assert created["cost"] == (0.0 if backend == "claude" else None)
        while (event := await ws.receive_json(timeout=3))["type"] != "agent":
            assert event["type"] == "stats"
        assert event["agent"]["cost"] == created["cost"]

        agent = hub.find("cost-check")
        agent.cost = reported  # even a stale internal value must not become a reported CLI cost
        hub.emit({"type": "agent", "agent": hub.view(agent)})
        while (event := await ws.receive_json(timeout=3))["type"] != "agent":
            assert event["type"] == "stats"
        listed = await (await c.get("/api/agents", headers=H(c))).json()
        stats = await (await c.get("/api/stats", headers=H(c))).json()
        assert event["agent"]["cost"] == listed[0]["cost"] == stats["agents"][0]["cost"] == expected
        assert stats["totals"]["cost"] == expected
    finally:
        await ws.close()


def test_event_logs_terminal_line(caplog):
    from crewtop.agent import Agent
    from crewtop.parser import Event

    caplog.set_level("INFO", logger="crewtop.agents")
    h, a = Hub(demo=True), Agent(name="w1", status="idle")
    h.agents.append(a)
    h.emit = lambda obj: None
    h.handle(a, Event("text", {"text": "hello world"}))
    assert "[w1] hello world" in caplog.text and "idle -> working" in caplog.text


# --- the panel inside the TUI process: one set of agents ------------------
async def tui_panel(app, pilot):
    for _ in range(100):
        if app.web:
            break
        await pilot.pause(0.05)
    assert app.web and app.web_url.startswith("http://127.0.0.1:")
    port = int(app.web_url.split(":")[2].split("/")[0])
    import aiohttp
    s = aiohttp.ClientSession(base_url=f"http://127.0.0.1:{port}", headers={"Host": f"127.0.0.1:{port}"}, cookie_jar=aiohttp.CookieJar(unsafe=True))
    assert (await s.get("/?t=" + app.web_url.split("t=")[1])).status == 200  # sets the cookie
    return s, port


def free_port():
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        return k.getsockname()[1]


async def test_tui_and_panel_share_agents(tmp_path, monkeypatch):
    from crewtop.agent import Agent
    from crewtop.app import CrewtopApp
    from crewtop.web import server

    monkeypatch.setattr(server, "STORE", tmp_path)
    app = CrewtopApp(demo=True, store=tmp_path, web_port=free_port())
    async with app.run_test(size=(160, 50)) as pilot:
        s, _ = await tui_panel(app, pilot)
        ws = await s.ws_connect("/ws")
        # TUI → web: an agent the TUI creates shows in the panel, pushed over /ws
        tui = Agent(name="from-tui", cwd=str(tmp_path), status="idle")
        app.agents.append(tui)
        names = [a["name"] for a in await (await s.get("/api/agents")).json()]
        assert "from-tui" in names
        while (msg := await ws.receive_json(timeout=5)).get("agent", {}).get("name") != "from-tui":
            assert msg["type"] in ("agent", "message", "stats")  # demo agents keep talking
        assert msg["type"] == "agent"
        # web → TUI: spawn/send/stop/remove act on the TUI's own Agent objects
        r = await s.post("/api/agents", json={"name": "from-web", "cwd": str(tmp_path), "task": "hello"})
        assert r.status == 201
        w = app.find("from-web")
        assert w is not None and w in app.agents
        for _ in range(100):
            if w.turns:
                break
            await pilot.pause(0.1)
        assert w.turns and w.messages[0]["text"] == "hello"
        assert (await s.post("/api/agents/from-tui/send", json={"text": "yo"})).status == 200
        await pilot.pause(0.3)
        assert any(m["text"] == "yo" for m in tui.messages)
        assert (await s.post("/api/agents/from-web/stop")).status == 200 and w.status == "stopped"
        assert (await s.delete("/api/agents/from-web")).status == 200 and w not in app.agents
        # the TUI removing an agent is pushed as well
        await app.remove_agent(tui)
        while (m := await ws.receive_json(timeout=5)) != {"type": "removed", "name": "from-tui"}:
            pass
        await ws.close()
        await s.close()
    await asyncio.sleep(0.1)
    assert app.web_runner is not None and not app.web_runner.addresses  # closed on exit


async def test_stats_endpoint_and_push(tmp_path):
    from crewtop.agent import Agent
    from crewtop.web.server import Hub

    hub = Hub(demo=True, store=tmp_path, cwd=str(tmp_path))
    port = free_port()
    c = TestClient(TestServer(make_app(hub, TOKEN, port), port=port))
    await c.start_server()
    try:
        await login(c)
        cl_, cx = Agent(name="c", backend="claude", model="haiku", status="working", cost=0.5, ctx_tokens=20000, turns=2, duration_ms=3000), \
            Agent(name="x", backend="codex", status="idle", cost=99)
        cl_.tokens["output"], cx.tokens["input"] = 100, 40
        hub.agents += [cl_, cx]
        ws = await c.ws_connect("/ws", headers=H(c))
        st = await (await c.get("/api/stats", headers=H(c))).json()
        assert st["totals"] == {"tokens": 140, "cost": 0.5, "agents": 2, "working": 1}
        rows = {r["name"]: r for r in st["agents"]}
        assert rows["c"]["cost"] == 0.5 and rows["c"]["ctx_pct"] == 10 and rows["c"]["active_seconds"] == 3 and rows["c"]["turns"] == 2
        assert rows["x"]["cost"] is None and rows["x"]["ctx_pct"] is None and rows["x"]["active_seconds"] is None  # never invented
        by = {b["backend"]: b for b in st["by_backend"]}
        assert by["codex"]["cost"] is None and by["claude"]["tokens"] == 100
        assert set(rows["c"]) == {"name", "backend", "model", "status", "tokens", "cost", "ctx_pct", "turns", "started_at", "active_seconds"}
        assert st["history"][-1]["tokens"] == 140

        async def receive_stats():
            async with asyncio.timeout(5):
                while (event := await ws.receive_json())["type"] != "stats":
                    assert event["type"] in ("quota", "changes"), event
                return event["stats"]

        # Synchronize with the initial push before changing the state. Otherwise
        # its queued frame can be mistaken for a repeated, unchanged snapshot.
        pushed = await receive_stats()
        assert pushed == st
        # a removed agent keeps counting as stopped; unchanged stats are not pushed again
        hub.agents.remove(cx)
        st = await (await c.get("/api/stats", headers=H(c))).json()
        assert st["totals"]["agents"] == 2 and {r["name"]: r["status"] for r in st["agents"]}["x"] == "stopped"
        pushed = await receive_stats()
        assert pushed == st
        assert {r["name"]: r["status"] for r in pushed["agents"]}["x"] == "stopped"
        # Quota shares this socket and may arrive just after stats. Only a
        # second stats event would violate unchanged-stats suppression.
        with pytest.raises(asyncio.TimeoutError):
            async with asyncio.timeout(2.5):
                while True:
                    event = await ws.receive_json()
                    assert event["type"] in ("quota", "changes"), event
        cl_.tokens["output"] += 1
        pushed = await receive_stats()
        assert pushed["totals"]["tokens"] == 141
        await ws.close()
    finally:
        await c.close()


async def test_running_panel_state(cl, tmp_path, monkeypatch):
    import json
    import os
    from crewtop.web import server
    c, _ = cl
    monkeypatch.setattr(server, "STORE", tmp_path)
    url = f"http://127.0.0.1:{c.port}/?t={TOKEN}"
    server.write_state(url)
    assert await asyncio.to_thread(server.running_panel) == url
    server.state_file().write_text(json.dumps({"url": url, "pid": 2**22 + 12345}))  # dead pid
    assert await asyncio.to_thread(server.running_panel) is None
    server.clear_state()  # not ours: kept
    assert server.state_file().exists()
    server.write_state(url)
    server.clear_state()
    assert not server.state_file().exists()
    with socket.socket() as k:  # port nobody answers on
        k.bind(("127.0.0.1", 0))
        dead = k.getsockname()[1]
    server.write_state(f"http://127.0.0.1:{dead}/?t=x")
    assert await asyncio.to_thread(server.running_panel) is None


async def test_running_panel_rejects_stale_token(cl, tmp_path, monkeypatch):
    from crewtop.web import server
    c, _ = cl
    monkeypatch.setattr(server, "STORE", tmp_path)
    server.write_state(f"http://127.0.0.1:{c.port}/?t=old-token")
    assert await asyncio.to_thread(server.running_panel) is None


@pytest.mark.parametrize("state", ["{", "[]", "null", '{}',
                                  '{"url":"http://127.0.0.1:8000/?t=x","pid":0}',
                                  '{"url":"http://127.0.0.1:8000/?t=x","pid":-1}'])
def test_running_panel_rejects_invalid_state(tmp_path, monkeypatch, state):
    from crewtop.web import server
    monkeypatch.setattr(server, "STORE", tmp_path)
    server.state_file().write_text(state)
    assert server.running_panel() is None


@pytest.mark.parametrize("open_", [True, False])
def test_serve_opens_running_panel_without_new_server(monkeypatch, open_):
    from crewtop.web import server
    opened = []
    monkeypatch.setattr(server, "running_panel", lambda: "http://127.0.0.1:1/?t=a")
    monkeypatch.setattr(server, "open_browser", opened.append)
    monkeypatch.setattr(server.web, "run_app", lambda *a, **k: pytest.fail("started a second server"))
    server.serve(8000, False, open_)
    assert opened == (["http://127.0.0.1:1/?t=a"] if open_ else [])


@pytest.mark.parametrize("no_open", [False, True])
def test_web_cli_browser_flag(monkeypatch, no_open):
    from crewtop.app import main
    from crewtop.web import server
    calls = []
    monkeypatch.setattr("sys.argv", ["crewtop", "--web", "--demo", "--port", "8123"] + (["--no-open"] if no_open else []))
    monkeypatch.setattr(server, "serve", lambda *args: calls.append(args))
    main()
    assert calls == [(8123, True, not no_open)]


@pytest.mark.parametrize("open_", [True, False])
def test_serve_new_panel_browser_startup(monkeypatch, open_):
    from crewtop.web import server
    opened, served = [], []
    monkeypatch.setattr(server, "running_panel", lambda: None)
    monkeypatch.setattr(server, "open_when_listening", lambda *args: opened.append(args))
    monkeypatch.setattr(server.web, "run_app", lambda *args, **kwargs: served.append(kwargs))
    server.serve(8123, True, open_)
    assert served == [{"host": "127.0.0.1", "port": 8123, "print": None}]
    assert len(opened) == int(open_)
    if open_:
        assert opened[0][0] == 8123 and opened[0][1].startswith("http://127.0.0.1:8123/?t=")


def test_open_browser_failure_prints_url(monkeypatch, capsys):
    import webbrowser
    from crewtop.web import server
    monkeypatch.setattr(webbrowser, "open", lambda u: False)
    server.open_browser("http://x/")
    assert "http://x/" in capsys.readouterr().out


def _rollout(root, ts, rl):
    d = root / "2026" / "12" / "21"
    d.mkdir(parents=True, exist_ok=True)
    f = d / "rollout-x.jsonl"
    f.write_text("\n".join([json.dumps({"timestamp": "2026-12-21T09:00:00.000Z", "type": "session_meta", "payload": {}}),
                            json.dumps({"timestamp": ts, "type": "event_msg", "payload": {"type": "token_count", "rate_limits": rl}})]))


def test_codex_source_reads_rate_limits(tmp_path):
    from crewtop.quota import codex_source
    _rollout(tmp_path, "2026-12-21T09:26:15.266Z", {"primary": {"used_percent": 23.0, "window_minutes": 300, "resets_at": 2000},
                                                    "secondary": {"used_percent": 7.0, "window_minutes": 10080, "resets_at": 500}})
    ws, at, note = codex_source(tmp_path, now=1000)  # secondary already reset: dropped, not guessed
    assert [(w["label"], w["used_pct"], w["remaining_pct"], w["resets_at"]) for w in ws] == [("5h", 23.0, 77.0, 2000)]
    assert at and not note
    ws, at, note = codex_source(tmp_path, now=3000)
    assert ws == [] and "already reset" in note
    assert codex_source(tmp_path / "none")[0] == []


async def test_api_quota_and_ws_push(cl, tmp_path):
    from crewtop.quota import Quota, codex_source
    c, hub = cl
    hub.demo = False  # exercise the real providers with fake sources
    _rollout(tmp_path, "2026-12-21T09:26:15.266Z", {"primary": {"used_percent": 10, "window_minutes": 300, "resets_at": 2**40}})
    box = {"agy": {"five_hour": (0.07, 5000.0)}}
    hub.quota = Quota(lambda: ({"five_hour": (0.29, 4000.0)}, 123.0), codex=lambda: codex_source(tmp_path), agy=lambda: from_agy(box["agy"]), every=0)
    await login(c)
    d = await (await c.get("/api/quota", headers=H(c))).json()
    by = {p["backend"]: p for p in d["providers"]}
    assert list(by) == ["claude", "codex", "agy"]
    assert by["claude"]["windows"][0] == {"label": "5h", "used_pct": 29.0, "remaining_pct": 71.0, "resets_at": 4000.0} and by["claude"]["updated_at"] == 123.0
    assert by["codex"]["windows"][0]["used_pct"] == 10.0 and by["agy"]["windows"][0]["remaining_pct"] == 93.0
    hub.quota.claude = lambda: ({}, 0)  # nothing known: unavailable with a note, never a guess
    by = {p["backend"]: p for p in (await (await c.get("/api/quota", headers=H(c))).json())["providers"]}
    assert by["claude"]["available"] is False and by["claude"]["windows"] == [] and by["claude"]["note"] and by["claude"]["updated_at"] is None
    ws = await c.ws_connect("/ws", headers=H(c))
    got = {}
    while got.get("type") != "quota":
        got = await asyncio.wait_for(ws.receive_json(), 6)
    assert [p["backend"] for p in got["quota"]["providers"]] == ["claude", "codex", "agy"]
    await ws.close()


def from_agy(raw):
    from crewtop.quota import from_windows
    return from_windows(raw, 1.0, "none")


async def test_demo_quota_unavailable(cl):
    c, hub = cl
    await login(c)
    d = await (await c.get("/api/quota", headers=H(c))).json()
    assert all(not p["available"] and p["windows"] == [] and p["note"] for p in d["providers"])
