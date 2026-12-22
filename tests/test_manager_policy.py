import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from crewtop.agent import Agent
from crewtop.manager_policy import ManagerPolicy
from crewtop.parser import Event
from crewtop.web.server import Hub
from test_web import cl, H, login


class FakeManager:
    def __init__(self, hub, manager, summary="Goals: build. Decisions: Python only. Open tasks: tests. Live agents: worker.", fail=False):
        self.hub, self.agent, self.summary, self.fail = hub, manager, summary, fail
        self.running = True
        self.starts, self.sent, self.stops = [], [], 0

    async def start(self, resume=None):
        self.starts.append(resume)
        self.running = True
        self.agent.session_id = resume or "fresh-session"

    async def stop(self):
        self.stops += 1
        self.running = False

    async def send(self, text):
        self.sent.append(text)
        if "Write a short handoff" in text:
            if self.summary:
                self.hub.handle(self.agent, Event("text", {"text": self.summary}))
            self.hub.handle(self.agent, Event("result", {"is_error": self.fail, "text": "failed" if self.fail else "", "denials": [],
                "cost": 0, "duration_ms": 1, "usage": {}, "session_id": self.agent.session_id}))


async def setup(tmp_path, **kwargs):
    hub = Hub(demo=True, store=tmp_path, cwd=str(tmp_path))
    manager = await hub.ensure_manager()
    manager.session_id = "old-session"
    manager.add_message(role="user", text="original goal")
    manager.add_message(role="assistant", text="old answer")
    fake = FakeManager(hub, manager, **kwargs)
    hub.adapters[manager.id] = fake
    return hub, manager, fake


def test_settings_persist_validate_and_defaults(tmp_path):
    p = ManagerPolicy(None, tmp_path)
    assert p.view() == {"backend": "agy", "backends": ["claude", "agy", "codex"], "model": "gemini-pro-orchestrator", "models": ["gemini-pro-orchestrator"], "auto_compact_pct": 40}
    p.update({"model": "gemini-fast", "auto_compact_pct": 0})
    assert ManagerPolicy(None, tmp_path).view() == p.view()
    for bad in ({"backend": "claude", "model": "gpt-x"}, {"model": "opus"}, {"auto_compact_pct": -1}, {"auto_compact_pct": 101}, {"auto_compact_pct": True}, {"auto_compact_pct": "40"}):
        with pytest.raises(ValueError):
            p.update(bad)
    assert p.model == "gemini-fast" and p.auto_compact_pct == 0


async def test_model_applies_next_turn_preserving_session(tmp_path):
    hub, m, fake = await setup(tmp_path)
    m.status = "working"
    hub.manager_policy.update({"model": "gemini-test"})
    assert m.model == "gemini-pro-orchestrator" and fake.stops == 0
    await hub.submit(m, "queued")
    assert not fake.sent
    m.status = "idle"
    await hub.deliver(m, m.queue.pop())
    assert fake.starts == ["old-session"] and m.model == "gemini-test"
    assert m.session_id == "old-session"
    m.model = "gemini-resolved-long-id"  # CLI init reports the resolved model id
    m.status = "idle"
    await hub.submit(m, "again")
    assert fake.stops == 1


async def test_compact_preserves_chat_and_seeds_fresh_session(tmp_path):
    hub, m, fake = await setup(tmp_path)
    hub.agents.append(Agent(name="worker", parent=m.name, backend="codex", cwd=str(tmp_path)))
    old = list(m.messages)
    await hub.manager_policy.compact(m)
    assert m.messages[:2] == old and m.session_id is None and m.ctx_tokens == 0
    assert m.manager_handoff == fake.summary
    assert "worker" in fake.sent[0] and "No actions" in fake.sent[0]
    await hub.submit(m, "continue")
    assert fake.starts[-1] is None and m.session_id == "fresh-session"
    assert fake.summary in fake.sent[-1] and "continue" in fake.sent[-1]
    assert not m.manager_handoff and m.system_prompt
    assert any("Manager compacted" in x.get("text", "") for x in m.messages)


@pytest.mark.parametrize("kwargs", [{"fail": True}, {"summary": ""}, {"summary": "```crewtop\n[]\n```"}])
async def test_failed_summary_keeps_session(tmp_path, kwargs):
    hub, m, fake = await setup(tmp_path, **kwargs)
    with pytest.raises(ValueError):
        await hub.manager_policy.compact(m)
    assert m.session_id == "old-session" and not m.manager_handoff
    assert not hub.manager_policy.compacting
    assert fake.stops == 0


async def test_model_change_then_compact_and_failing_send(tmp_path):
    hub, m, fake = await setup(tmp_path)
    hub.manager_policy.update({"model": "gemini-fast"})
    await hub.manager_policy.compact(m)
    assert fake.starts == ["old-session"] and m.manager_handoff
    assert m.model == "gemini-fast"
    hub2, m2, fake2 = await setup(tmp_path / "failure")
    async def broken(text):
        raise OSError("fake send failure")
    fake2.send = broken
    with pytest.raises(ValueError):
        await hub2.manager_policy.compact(m2)
    assert m2.session_id == "old-session" and not hub2.manager_policy.compacting


async def test_auto_compacts_after_result_without_executing_summary_actions(tmp_path):
    hub, m, fake = await setup(tmp_path)
    m.ctx_tokens = 500000
    m.status = "idle"
    await hub.run_actions(m)
    assert m.ctx_tokens == 0 and m.manager_handoff and m.session_id is None
    assert any("Compacting manager" in x.get("text", "") for x in m.messages)


async def test_pending_actions_and_delivery_are_busy(tmp_path):
    hub, m, fake = await setup(tmp_path)
    for field in ("_manager_actions", "_delivering"):
        setattr(m, field, True)
        with pytest.raises(ValueError):
            await hub.manager_policy.compact(m)
        setattr(m, field, False)
    assert fake.sent == []


async def test_cancelled_compaction_keeps_old_session(tmp_path):
    hub, m, fake = await setup(tmp_path)
    entered = asyncio.Event()
    async def stalled(text):
        entered.set()
    fake.send = stalled
    task = asyncio.create_task(hub.manager_policy.compact(m))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not hub.manager_policy.compacting and m.session_id == "old-session"
    assert fake.stops == 1


async def test_compact_busy_and_concurrent_messages(tmp_path):
    hub, m, fake = await setup(tmp_path)
    m.status = "working"
    with pytest.raises(ValueError):
        await hub.manager_policy.compact(m)
    assert not fake.sent
    m.status = "idle"
    original_send = fake.send
    entered, release = asyncio.Event(), asyncio.Event()
    async def send(text):
        entered.set()
        await release.wait()
        await original_send(text)
    fake.send = send
    task = asyncio.create_task(hub.manager_policy.compact(m))
    await entered.wait()
    await hub.submit(m, "during-summary")
    with pytest.raises(ValueError):
        await hub.manager_policy.compact(m)
    release.set()
    await task
    await asyncio.sleep(0)
    assert "during-summary" in fake.sent[-1] and fake.summary in fake.sent[-1]


async def test_auto_threshold_once_per_crossing_and_off(tmp_path, monkeypatch):
    hub, m, _ = await setup(tmp_path)
    p = hub.manager_policy
    p.compact = AsyncMock(side_effect=ValueError("summary failed"))
    m.ctx_tokens = 410000
    await p.maybe_compact(m)
    await p.maybe_compact(m)
    assert p.compact.await_count == 1
    m.ctx_tokens = 1000
    await p.maybe_compact(m)
    m.ctx_tokens = 450000
    await p.maybe_compact(m)
    assert p.compact.await_count == 2
    p.update({"auto_compact_pct": 0})
    await p.maybe_compact(m)
    assert p.compact.await_count == 2


async def test_report_duplicates_do_not_wake_manager(tmp_path):
    hub, m, _ = await setup(tmp_path)
    worker = Agent(name="worker", status="idle", turns=1, parent=m.name)
    worker.add_message(role="assistant", text="done")
    hub.agents.append(worker)
    hub.submit = AsyncMock()
    for _ in range(2):
        hub.pending[m.name] = {worker.id}
        hub.flush_reports(m.name)
        await asyncio.sleep(0)
    assert hub.submit.await_count == 1 and hub.auto == 1
    worker.tokens["output"] += 10  # accounting alone adds no task information
    hub.pending[m.name] = {worker.id}
    hub.flush_reports(m.name)
    await asyncio.sleep(0)
    assert hub.submit.await_count == 1
    worker.add_message(role="assistant", text="new finding")
    hub.pending[m.name] = {worker.id}
    hub.flush_reports(m.name)
    await asyncio.sleep(0)
    assert hub.submit.await_count == 2


async def test_manager_settings_routes_and_auth(cl):
    c, hub = cl
    for method, path in (("get", "/api/manager/settings"), ("post", "/api/manager/settings"), ("post", "/api/manager/compact")):
        request = getattr(c, method)
        assert (await request(path, headers=H(c))).status == 401
        assert (await request(path, headers={"Host": "evil"})).status == 403
    await login(c)
    assert (await c.post("/api/manager/settings", headers={**H(c), "Origin": "http://evil"}, json={})).status == 403
    assert (await (await c.get("/api/manager/settings", headers=H(c))).json())["model"] == "gemini-pro-orchestrator"
    r = await c.post("/api/manager/settings", headers=H(c), json={"model": "gemini-fast", "auto_compact_pct": 20})
    assert r.status == 200 and (await r.json())["model"] == "gemini-fast"
    m = await hub.ensure_manager()
    assert m.model == "gemini-fast"
    m.session_id = "old-session"
    fake = FakeManager(hub, m)
    hub.adapters[m.id] = fake
    m.status = "working"
    assert (await c.post("/api/manager/compact", headers=H(c))).status == 409
    m.status = "idle"
    assert (await c.post("/api/manager/compact", headers=H(c))).status == 200


async def test_tui_commands_and_persisted_handoff(tmp_path):
    from crewtop.app import CrewtopApp
    app = CrewtopApp(demo=True, store=tmp_path, web_port=None)
    app.say = lambda text: None
    await app.run_command("manager-model", "gemini-test")
    assert app.manager_policy.model == "gemini-test"
    m = Agent(name="manager", role="manager", manager_handoff="Goals and open tasks")
    m.save(tmp_path)
    loaded = Agent.load_all(tmp_path)
    assert next(a for a in loaded if a.name == "manager").manager_handoff == m.manager_handoff
    app.agents.append(m)
    app.manager_policy.compact = AsyncMock()
    await app.run_command("compact", "")
    app.manager_policy.compact.assert_awaited_once_with(m)


def test_preferred_model_only_without_a_saved_choice(tmp_path):
    p = ManagerPolicy(None, tmp_path)
    p.prefer(["gemini-4-neon-high"])
    assert p.model == "gemini-4-neon-high"
    p.update({"model": "gemini-pro-orchestrator"})
    p.prefer(["gemini-4-neon-high"])
    assert p.model == "gemini-pro-orchestrator"
