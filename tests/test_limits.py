import asyncio
import subprocess
from unittest.mock import AsyncMock

import pytest

from crewtop.agent import Agent
from crewtop.app import CrewtopApp, FeedView
from crewtop.core import Limits, add_worktree, parse_amount
from crewtop.manager import MAX_AUTO_TURNS, check_spawn
from crewtop.parser import Event
from crewtop.web.server import Hub


def done(error=False, tokens=0):
    return Event("result", {"is_error": error, "cost": 0, "duration_ms": 1, "usage": {"output_tokens": tokens},
                            "denials": [], "text": ""})


async def hub_with_manager(tmp_path):
    hub = Hub(demo=True, store=tmp_path, cwd=str(tmp_path))
    return hub, await hub.ensure_manager()


async def test_broken_action_blocks_stop_at_the_turn_limit(tmp_path):
    hub, m = await hub_with_manager(tmp_path)
    hub.submit = AsyncMock()
    for _ in range(MAX_AUTO_TURNS + 5):
        m.add_message(role="assistant", text="```crewtop\n[oops\n```\n")
        await hub.run_actions(m)
        await asyncio.sleep(0)
    assert hub.submit.await_count == MAX_AUTO_TURNS


async def test_budget_pauses_automatic_turns(tmp_path):
    hub, m = await hub_with_manager(tmp_path)
    hub.submit = AsyncMock()
    hub.limits.budget = 100
    w = hub.add_worker(dict(name="w", parent="manager", status="working"), {})
    w.add_message(role="assistant", text="finished")
    hub.handle(w, done(tokens=150))
    await asyncio.sleep(0)
    assert hub.spent == 150 and hub.submit.await_count == 0 and hub.pending["manager"]
    hub.limits.budget = 0
    hub.flush_reports("manager")
    await asyncio.sleep(0)
    assert hub.submit.await_count == 1


async def test_errored_worker_queue_does_not_block_the_report(tmp_path):
    hub, m = await hub_with_manager(tmp_path)
    hub.submit = AsyncMock()
    w = hub.add_worker(dict(name="w", parent="manager", status="working"), {})
    w.queue.append({"role": "user", "text": "next"})
    hub.handle(w, done(error=True))
    await asyncio.sleep(0)
    assert hub.submit.await_count == 1


async def test_short_lived_notes_each_get_their_own_row(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, scenario="none", web_port=None)
    async with app.run_test(size=(150, 45)) as pilot:
        before = len(app.query_one(FeedView).widgets)
        for i in range(30):
            app.say(f"note {i}")
        await pilot.pause()
        assert len(app.query_one(FeedView).widgets) == before + 30


async def test_web_hub_expands_skills(tmp_path):
    hub = Hub(demo=True, store=tmp_path, cwd=str(tmp_path))
    hub.deliver = AsyncMock()
    a = Agent(name="a", status="idle")
    hub.agents.append(a)
    await hub.submit(a, "/review x.py")
    assert "code reviewer" in a.messages[-1]["send"]


def test_manager_cannot_start_a_sandboxless_worker(tmp_path):
    mgr = Agent(name="manager", cwd=str(tmp_path), role="manager")
    kw, _ = check_spawn({"name": "x", "backend": "codex", "mode": "full-auto", "task": "t"}, mgr, [])
    assert kw["permission_mode"] == "workspace-write"


def test_amounts_and_limits_file(tmp_path):
    assert [parse_amount(x) for x in ("500k", "2m", "1500", "off")] == [500_000, 2_000_000, 1500, 0]
    with pytest.raises(ValueError):
        parse_amount("lots")
    lim = Limits(tmp_path)
    lim.budget, lim.worktree = 7, True
    lim.save()
    assert (Limits(tmp_path).budget, Limits(tmp_path).worktree) == (7, True)


def test_worktree_is_separate_and_non_git_folder_is_left_alone(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    assert add_worktree(plain, tmp_path / "store", "w") == plain
    repo = tmp_path / "repo"
    (repo / "sub").mkdir(parents=True)
    (repo / "sub" / "f.txt").write_text("x")
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True)
    out = add_worktree(repo / "sub", tmp_path / "store", "w")
    assert out != repo / "sub" and out.name == "sub" and (out / "f.txt").read_text() == "x"
