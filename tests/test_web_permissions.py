import socket
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from aiohttp.test_utils import TestClient, TestServer

from crewtop.agent import Agent
from crewtop.app import CrewtopApp
from crewtop.web.server import Bridge, COOKIE, Hub, make_app

URL = "/api/agents/dev/permission"


@pytest.fixture(params=["standalone", "bridge"])
async def panel(request, tmp_path):
    if request.param == "bridge":
        host = CrewtopApp(demo=True, store=tmp_path)
        host.say = host.refresh_ui = Mock()
        hub = Bridge(host)
    else:
        hub = host = Hub(demo=True, store=tmp_path, cwd=str(tmp_path))
    a = Agent("dev", status="waiting")
    host.agents[:] = [a]
    host.submit = AsyncMock()
    hub.emit = Mock()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    async with TestClient(TestServer(make_app(hub, "token", port), port=port)) as client:
        yield client, host, hub, a


async def login(client):
    assert (await client.get("/?t=token")).status == 200
    return (await (await client.get("/api/agents")).json())[0]


async def test_guard(panel):
    client, host, hub, a = panel
    data = {"decision": "allow", "waiting_id": hub.view(a)["waiting_id"]}
    assert (await client.post(URL + "?t=token", json=data)).status == 401
    assert (await client.post(URL, cookies={COOKIE: "bad"}, json=data)).status == 401
    await login(client)
    for headers in ({"Host": "evil.test"}, {"Origin": "https://evil.test"}):
        assert (await client.post(URL, headers=headers, json=data)).status == 403
    assert a.status == "waiting" and a.permission_mode == "manual"
    host.submit.assert_not_awaited()


@pytest.mark.parametrize("backend,mode,target", [
    ("claude", "manual", "acceptEdits"),
    ("agy", "plan", "accept-edits"),
    ("codex", "read-only", "workspace-write"),
])
async def test_allow(panel, backend, mode, target):
    client, host, hub, a = panel
    a.backend, a.permission_mode = backend, mode
    old = host.adapters[a.id] = SimpleNamespace(stop=AsyncMock(), proc=object())
    row = await login(client)
    assert (row["mode"], row["next_mode"]) == (mode, target)
    data = {"decision": "allow", "waiting_id": row["waiting_id"]}
    assert (await client.post(URL, json=data)).status == 200
    assert a.permission_mode == target
    old.stop.assert_awaited_once()
    assert old.proc is None and a.id not in host.adapters
    hub.emit.assert_any_call({"type": "agent", "agent": hub.view(a)})
    assert (await client.post(URL, json=data)).status == 409
    host.submit.assert_awaited_once_with(a, "Permission granted. Continue where you left off.")


async def test_no_safe_step_and_deny(panel):
    client, host, hub, a = panel
    a.permission_mode = "auto"
    row = await login(client)
    assert row["next_mode"] is None and row["allow_disabled_reason"]
    data = {"decision": "allow", "waiting_id": row["waiting_id"]}
    assert (await client.post(URL, json=data)).status == 409
    data["decision"] = "deny"
    assert (await client.post(URL, json=data)).status == 200
    assert a.status == "idle" and a.permission_mode == "auto"
    assert "waiting_id" not in hub.view(a)
    hub.emit.assert_any_call({"type": "agent", "agent": hub.view(a)})
    assert (await client.post(URL, json=data)).status == 409
    host.submit.assert_not_awaited()


async def test_invalid_or_stale_decision(panel):
    client, host, hub, a = panel
    row = await login(client)
    data = {"decision": "allow", "waiting_id": row["waiting_id"]}
    assert (await client.post(URL, json={"decision": "allow"})).status == 400
    assert (await client.post(URL, json={**data, "decision": "yes"})).status == 400
    a.turns += 1
    assert (await client.post(URL, json=data)).status == 409
    data["waiting_id"] = hub.view(a)["waiting_id"]
    replacement = host.agents[0] = Agent("dev", status="waiting", turns=a.turns)
    assert (await client.post(URL, json=data)).status == 409
    data["waiting_id"] = hub.view(replacement)["waiting_id"]
    replacement.status = "working"
    assert (await client.post(URL, json=data)).status == 409
    replacement.status, replacement.role = "waiting", "manager"
    assert (await client.post(URL, json=data)).status == 404
    host.submit.assert_not_awaited()
