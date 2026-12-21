"""Tests for crewtop.office (OfficeModel and OfficeView)."""

from __future__ import annotations

import io
from types import SimpleNamespace

from rich.console import Console
from rich.text import Text
from textual.app import App, ComposeResult

from crewtop.office import PASTEL_PALETTE, OfficeModel, OfficeView, agent_color


def _make_stub_sprites():
    """Minimal sprites module matching the text-art contract."""
    character = {
        "idle": [["  ^ ^  ", " (o.o) ", " /|_|\\ "]],
        "walk": [
            ["  ^ ^  ", " (o.o) ", " /|_|\\ "],
            ["  ^ ^  ", " (o.o) ", " /|_|\\ "],
        ],
        "work": [["  ^ ^  ", " (-.-) ", " /|_|\\ "]],
        "hand_up": [["  ^ ^/ ", " (o.o) ", " /|_|  "]],
        "error": [["  ^ ^  ", " (x_x) ", " /|_|\\ "]],
    }
    furniture = {
        "desk": ["┌────────┐", "│  [__]  │", "└────────┘"],
        "coffee": ["┌────┐", "│ ☕ │", "└────┘"],
        "whiteboard": ["┌──────────┐", "│  ~ ~ ~   │", "└──────────┘"],
        "door": ["┌───┐", "│ . │", "└───┘"],
    }

    def colorize(art, body_color, base_color):
        out = []
        for row in art:
            out.append([None if ch == " " else (ch, body_color if ch in "o^|" else base_color) for ch in row])
        return out

    def render(canvas, bg="#181825"):
        lines = []
        for row in canvas:
            t = Text()
            for cell in row:
                if cell is None:
                    t.append(" ", style=f"on {bg}")
                else:
                    ch, fg = cell
                    t.append(ch, style=f"{fg} on {bg}")
            lines.append(t)
        return lines

    return SimpleNamespace(
        CHARACTER=character,
        FURNITURE=furniture,
        colorize=colorize,
        render=render,
    )


def test_add_and_remove_agents():
    model = OfficeModel(width=80, height=24, seed=1)
    model.set_agents([
        {"name": "alice", "status": "working", "backend": "claude"},
        {"name": "bob", "status": "idle", "backend": "codex"},
    ])
    assert set(model.agents.keys()) == {"alice", "bob"}

    alice = model.agents["alice"]
    bob = model.agents["bob"]
    assert (alice.x, alice.y) == model.door
    assert (bob.x, bob.y) == model.door
    assert alice.desk_index != bob.desk_index
    assert alice.shirt == agent_color("alice")
    assert alice.shirt in PASTEL_PALETTE
    assert bob.shirt == agent_color("bob")

    # Removing bob marks him as leaving toward the door
    model.set_agents([
        {"name": "alice", "status": "working", "backend": "claude"},
    ])
    assert "bob" in model.agents
    assert model.agents["bob"].leaving is True
    assert (model.agents["bob"].target_x, model.agents["bob"].target_y) == model.door


def test_working_agent_reaches_desk_with_gentle_bob():
    model = OfficeModel(width=80, height=24, seed=2)
    model.set_agents([
        {"name": "worker", "status": "working", "backend": "claude"},
    ])
    ag = model.agents["worker"]
    desk = model.desk_pos(ag.desk_index)
    assert (ag.x, ag.y) == model.door
    assert (ag.target_x, ag.target_y) == desk

    bobs_while_walking: set[int] = set()
    for _ in range(100):
        model.step()
        if ag.state == "walk":
            bobs_while_walking.add(ag.bob)
        if (ag.x, ag.y) == desk:
            break

    assert (ag.x, ag.y) == desk
    assert ag.state == "work"
    assert ag.bob == 0
    assert bobs_while_walking == {0, -1}


def test_removed_agent_walks_out_and_exits():
    model = OfficeModel(width=80, height=24, seed=3)
    model.set_agents([
        {"name": "temp", "status": "working", "backend": "claude"},
    ])
    ag = model.agents["temp"]
    desk = model.desk_pos(ag.desk_index)

    for _ in range(100):
        model.step()
        if (ag.x, ag.y) == desk:
            break
    assert (ag.x, ag.y) == desk
    assert (ag.x, ag.y) != model.door

    model.set_agents([])
    assert "temp" in model.agents
    assert model.agents["temp"].leaving is True

    for _ in range(100):
        model.step()
        if "temp" not in model.agents:
            break

    assert "temp" not in model.agents


def test_waiting_permission_and_error_states():
    model = OfficeModel(width=80, height=24, seed=4)
    model.set_agents([
        {"name": "perm_agent", "status": "permission", "backend": "claude"},
        {"name": "err_agent", "status": "error", "backend": "claude"},
    ])

    for _ in range(100):
        model.step()

    perm = model.agents["perm_agent"]
    err = model.agents["err_agent"]
    assert (perm.x, perm.y) == model.desk_pos(perm.desk_index)
    assert perm.state == "hand_up"
    assert (err.x, err.y) == model.desk_pos(err.desk_index)
    assert err.state == "error"


def test_idle_agent_wanders_and_visits_pois():
    model = OfficeModel(width=80, height=24, seed=7)
    model.set_agents([
        {"name": "wanderer", "status": "idle", "backend": "claude"},
    ])
    visited_targets: set[tuple[int, int]] = set()
    for _ in range(400):
        ag = model.agents["wanderer"]
        visited_targets.add((ag.target_x, ag.target_y))
        model.step()

    assert len(visited_targets) > 1
    assert (model.coffee_spot in visited_targets) or (model.whiteboard_spot in visited_targets)


async def test_office_view_renders_cell_canvas_and_pauses_when_hidden():
    stub_sprites = _make_stub_sprites()

    class _TestApp(App[None]):
        def compose(self) -> ComposeResult:
            yield OfficeView(id="office", sprites_mod=stub_sprites)

    app = _TestApp()
    async with app.run_test(size=(80, 24)) as pilot:
        view = app.query_one("#office", OfficeView)
        view.set_agents([
            {"name": "alice", "status": "working", "backend": "claude"},
        ])
        await pilot.pause()

        assert view.model.width == 80
        assert view.model.height == 24
        assert view._timer is not None

        console = Console(width=80, height=24, record=True, file=io.StringIO())
        console.print(view.render())
        rendered = console.export_text()
        assert "alice" in rendered
        assert "·" in rendered

        view.display = False
        await pilot.pause()
        assert view._timer is None

        view.display = True
        await pilot.pause()
        assert view._timer is not None
