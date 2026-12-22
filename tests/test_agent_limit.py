import asyncio
import json
import socket
from unittest.mock import AsyncMock, Mock

from crewtop.agent import Agent
from crewtop.core import Limits
from crewtop.manager import run_manager_actions
from crewtop.parser import Event


def result(tokens):
    return Event("result", {"usage": {"output_tokens": tokens}, "cost": 0, "duration_ms": 1,
                            "is_error": False, "denials": [], "text": ""})


def test_limit_settings(tmp_path):
    limits = Limits(tmp_path)
    assert limits.agent_limit == 0
    limits.agent_limit = 100
    limits.save()
    assert Limits(tmp_path).agent_limit == 100


def test_warning_once_and_manager_exempt(tmp_path):
    from crewtop.web.server import Hub
    hub = Hub(demo=True, store=tmp_path)
    hub.limit_notice = Mock()
    worker = Agent("w", status="working")
    hub.agents.append(worker)
    hub.handle(worker, result(79))
    hub.limits.agent_limit = 100
    assert not hub.check_agent_limit(worker)
    hub.limit_notice.assert_not_called()
    hub.handle(worker, result(1))
    hub.handle(worker, result(10))
    hub.limit_notice.assert_called_once()
    assert "80%" in hub.limit_notice.call_args.args[1]
    manager = Agent("manager", role="manager")
    manager.tokens["input"] = 200
    assert not hub.check_agent_limit(manager)
    assert not manager.limit_warned
    hub.limits.agent_limit = 0
    hub.handle(worker, result(1000))
    assert not worker.limit_paused


async def test_hold_until_user_grant(tmp_path):
    from crewtop.web.server import Hub
    hub = Hub(demo=True, store=tmp_path)
    mgr = await hub.ensure_manager()
    worker = hub.add_worker(dict(name="dev", parent=mgr.name, status="working"), {})
    hub.limits.agent_limit = 100
    hub.deliver = AsyncMock()
    hub.auto_turn = Mock()
    await hub.submit(worker, "first")
    assert not worker.limit_paused and worker.status == "working"
    hub.handle(worker, result(140))
    assert worker.limit_paused
    hub.auto_turn.assert_called_once()
    assert "paused by token limit" in hub.auto_turn.call_args.args[1]
    await hub.submit(worker, "second")
    actions = [{"do": "continue", "name": "dev"}, {"do": "stop", "name": "dev"},
               {"do": "spawn", "name": "dev", "task": "replace"},
               {"do": "send", "to": "dev", "text": "third"}]
    mgr.add_message(role="assistant", text="```crewtop\n" + json.dumps(actions) + "\n```")
    errors = await run_manager_actions(hub, mgr)
    await asyncio.sleep(0)
    assert len(errors) == 3 and worker.limit_paused
    assert [m["text"] for m in worker.queue] == ["first", "second", "third"]
    hub.deliver.assert_not_awaited()
    assert await hub.continue_agent(worker)
    assert not await hub.continue_agent(worker)
    hub.deliver.assert_awaited_once()
    assert hub.deliver.call_args.args[1]["text"] == "first"
    assert hub.view(worker)["limit_at"] == 240
    hub.handle(worker, result(99))
    await asyncio.sleep(0)
    assert hub.deliver.call_args.args[1]["text"] == "second"
    hub.handle(worker, result(2))
    assert worker.limit_paused and worker.queue[0]["text"] == "third"
    await hub.stop_agent(worker)
    assert not worker.queue and not worker.limit_paused and worker.status == "stopped"


async def test_continue_requires_login(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer
    from crewtop.web.server import Hub, make_app
    hub = Hub(demo=True, store=tmp_path)
    hub.limits.agent_limit = 100
    worker = Agent("dev", status="working")
    hub.agents.append(worker)
    hub.handle(worker, result(101))
    url = "/api/agents/dev/continue"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    async with TestClient(TestServer(make_app(hub, "token", port), port=port)) as client:
        assert (await client.post(url)).status == 401
        assert worker.limit_paused
        assert (await client.get("/?t=token")).status == 200
        row, = await (await client.get("/api/agents")).json()
        assert row["limit_paused"] and row["agent_limit"] == 100
        assert (await client.post(url)).status == 200
        assert not worker.limit_paused
        assert (await client.post(url)).status == 409


async def test_terminal_controls(tmp_path):
    from crewtop.app import CrewtopApp
    app = CrewtopApp(demo=True, store=tmp_path)
    app.say = app.refresh_ui = app.ring = Mock()
    app.deliver = AsyncMock()
    worker = Agent("dev", status="idle")
    app.agents.append(worker)
    await app.run_command("agent-limit", "1k")
    worker.tokens["input"] = 1100
    worker.queue.append({"text": "held", "queued": True})
    assert app.check_agent_limit(worker)
    await app.run_command("resume", "dev")
    app.deliver.assert_awaited_once()
    assert not worker.limit_paused and worker.limit_start == 1100
    await app.run_command("agent-limit", "off")
    assert not app.limits.agent_limit
