"""Cute text-art office simulation (OfficeModel) and Textual widget (OfficeView)."""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from typing import Any

from rich.console import Group, RenderableType
from rich.text import Text
from textual import events
from textual.timer import Timer
from textual.widget import Widget

Cell = tuple[str, str] | None

CHAR_W = 7
CHAR_H = 4
WALL_H = 3
FPS = 6
MOVE_SPEED = 1

FLOOR_BG = "#181825"
FLOOR_DOT = "#2a2b3d"
WALL_BG_CHAR = (" ", "#1e1e2e")
WALL_TRIM_CHAR = ("─", "#313244")
CHAR_BASE_COLOR = "#cdd6f4"
ERROR_COLOR = "#f38ba8"

PASTEL_PALETTE = (
    "#f5c2e7",  # pink
    "#cba6f7",  # mauve
    "#fab387",  # peach
    "#f9e2af",  # yellow
    "#a6e3a1",  # green
    "#94e2d5",  # teal
    "#89dceb",  # sky
    "#89b4fa",  # blue
    "#b4befe",  # lavender
    "#f2cdcd",  # flamingo
)

FURNITURE_COLORS: dict[str, tuple[str, str]] = {
    "desk": ("#c49a6c", "#7f849c"),
    "coffee": ("#fab387", "#9399b2"),
    "whiteboard": ("#cdd6f4", "#6c7086"),
    "door": ("#b4befe", "#7f849c"),
    "plant": ("#a6e3a1", "#d27d56"),
}

FURNITURE_ALIASES: dict[str, tuple[str, ...]] = {
    "desk": ("desk",),
    "coffee": ("coffee", "coffee_machine"),
    "whiteboard": ("whiteboard",),
    "door": ("door",),
    "plant": ("plant",),
}


def agent_color(name: str) -> str:
    """Return a deterministic pastel hex color hashed from an agent's name."""
    digest = hashlib.sha256(name.encode("utf-8")).digest()
    return PASTEL_PALETTE[digest[0] % len(PASTEL_PALETTE)]


shirt_color = agent_color


def _normalize_status(status: str | None) -> str:
    s = (status or "idle").strip().lower()
    if "wait" in s or "perm" in s:
        return "waiting"
    if s in ("working", "waiting", "idle", "error", "stopped"):
        return s
    return "idle"


@dataclass
class OfficeAgent:
    """Simulation state for a single employee in the office (cell coordinates)."""

    name: str
    status: str
    backend: str
    shirt: str
    desk_index: int
    x: int
    y: int
    target_x: int
    target_y: int
    state: str = "walk"
    frame: int = 0
    facing: int = 1
    bob: int = 0
    leaving: bool = False
    pause_ticks: int = 0


class OfficeModel:
    """Pure cell-grid simulation model for the office, testable without sprites."""

    def __init__(
        self,
        width: int = 80,
        height: int = 24,
        *,
        speed: int = MOVE_SPEED,
        seed: int | None = None,
    ) -> None:
        self.width = max(16, width)
        self.height = max(10, height)
        self.speed = max(1, speed)
        self._rng = random.Random(seed)
        self.tick = 0
        self.agents: dict[str, OfficeAgent] = {}
        self.desks: list[tuple[int, int]] = []
        self.door: tuple[int, int] = (1, max(WALL_H, self.height - CHAR_H - 2))
        self.coffee: tuple[int, int] = (max(2, self.width - 12), WALL_H)
        self.whiteboard: tuple[int, int] = (max(2, self.width // 2 - 6), 0)
        self._build_layout()

    def _clamp_pos(self, x: int, y: int) -> tuple[int, int]:
        max_x = max(0, self.width - CHAR_W)
        max_y = max(0, self.height - CHAR_H - 1)
        min_y = min(WALL_H, max_y)
        return max(0, min(max_x, x)), max(min_y, min(max_y, y))

    def _build_layout(self) -> None:
        self.door = self._clamp_pos(1, self.height - CHAR_H - 2)
        self.whiteboard = (max(2, min(self.width - 12, self.width // 2 - 6)), 0)
        self.coffee = (
            max(2, self.width - 12),
            min(WALL_H, max(0, self.height - CHAR_H - 1)),
        )

        desks: list[tuple[int, int]] = []
        start_x = min(12, max(2, self.width - CHAR_W))
        end_x = max(start_x, self.width - 24)
        start_y = min(WALL_H + 2, max(0, self.height - CHAR_H - 1))
        end_y = max(start_y, self.height - CHAR_H - 2)
        step_x = 16
        step_y = 7

        y = start_y
        while y <= end_y:
            x = start_x
            while x <= end_x:
                desks.append(self._clamp_pos(x, y))
                x += step_x
            y += step_y

        if not desks:
            desks.append(self._clamp_pos(self.width // 2, self.height // 2))
        self.desks = desks

    def resize(self, width: int, height: int) -> None:
        width = max(16, width)
        height = max(10, height)
        if width == self.width and height == self.height:
            return
        self.width = width
        self.height = height
        self._build_layout()
        for ag in self.agents.values():
            ag.x, ag.y = self._clamp_pos(ag.x, ag.y)
            if ag.leaving:
                ag.target_x, ag.target_y = self.door
            elif ag.status in ("working", "waiting", "error"):
                ag.target_x, ag.target_y = self.desk_pos(ag.desk_index)
            else:
                ag.target_x, ag.target_y = self._clamp_pos(ag.target_x, ag.target_y)

    def desk_pos(self, desk_index: int) -> tuple[int, int]:
        if desk_index < len(self.desks):
            return self.desks[desk_index]
        base = self.desks[desk_index % len(self.desks)]
        offset = (desk_index // len(self.desks)) * 2
        return self._clamp_pos(base[0] + offset, base[1] + offset)

    @property
    def coffee_spot(self) -> tuple[int, int]:
        return self._clamp_pos(self.coffee[0] - 4, self.coffee[1] + 1)

    @property
    def whiteboard_spot(self) -> tuple[int, int]:
        return self._clamp_pos(self.whiteboard[0] + 2, WALL_H + 1)

    def _allocate_desk(self) -> int:
        used = {ag.desk_index for ag in self.agents.values() if not ag.leaving}
        idx = 0
        while idx in used:
            idx += 1
        return idx

    def _pick_wander_target(self, ag: OfficeAgent) -> tuple[int, int]:
        roll = self._rng.random()
        if roll < 0.30:
            return self.coffee_spot
        if roll < 0.55:
            return self.whiteboard_spot
        if roll < 0.70:
            return self.desk_pos(ag.desk_index)
        max_x = max(2, self.width - CHAR_W - 1)
        min_y = min(WALL_H + 1, max(0, self.height - CHAR_H - 1))
        max_y = max(min_y, self.height - CHAR_H - 2)
        return self._clamp_pos(
            self._rng.randint(2, max_x),
            self._rng.randint(min_y, max_y),
        )

    def _assign_target_for_status(self, ag: OfficeAgent) -> None:
        if ag.leaving:
            ag.target_x, ag.target_y = self.door
        elif ag.status in ("working", "waiting", "error"):
            ag.target_x, ag.target_y = self.desk_pos(ag.desk_index)
        else:
            ag.target_x, ag.target_y = self._pick_wander_target(ag)

    def set_agents(self, agents: list[dict[str, Any]]) -> None:
        """Synchronize the office population from a list of {name, status, backend} dicts."""
        incoming: dict[str, dict[str, Any]] = {}
        for item in agents:
            name = str(item["name"])
            incoming[name] = item

        # Update existing agents or mark removed ones as leaving toward the door.
        for name, ag in self.agents.items():
            if name not in incoming:
                if not ag.leaving:
                    ag.leaving = True
                    ag.target_x, ag.target_y = self.door
                    ag.state = "walk"
                    ag.pause_ticks = 0
                continue

            info = incoming[name]
            new_status = _normalize_status(info.get("status"))
            ag.backend = str(info.get("backend", ag.backend))
            was_leaving = ag.leaving
            ag.leaving = False
            if ag.status != new_status or was_leaving:
                ag.status = new_status
                ag.pause_ticks = 0
                self._assign_target_for_status(ag)

        # Spawn newly added agents at the door.
        for name, info in incoming.items():
            if name in self.agents:
                continue
            status = _normalize_status(info.get("status"))
            desk_idx = self._allocate_desk()
            ag = OfficeAgent(
                name=name,
                status=status,
                backend=str(info.get("backend", "")),
                shirt=agent_color(name),
                desk_index=desk_idx,
                x=self.door[0],
                y=self.door[1],
                target_x=self.door[0],
                target_y=self.door[1],
            )
            self._assign_target_for_status(ag)
            self.agents[name] = ag

    def step(self) -> None:
        """Advance the office simulation by one animation tick."""
        self.tick += 1
        to_remove: list[str] = []

        for name, ag in self.agents.items():
            dx = ag.target_x - ag.x
            dy = ag.target_y - ag.y

            if dx != 0 or dy != 0:
                step_x = max(-self.speed, min(self.speed, dx))
                step_y = max(-self.speed, min(self.speed, dy))
                ag.x += step_x
                ag.y += step_y
                if step_x != 0:
                    ag.facing = 1 if step_x > 0 else -1
                ag.state = "walk"
                ag.frame = self.tick
                ag.bob = -1 if ((self.tick // 2) % 2 == 1) else 0
            else:
                ag.bob = 0

            arrived = (ag.x == ag.target_x and ag.y == ag.target_y)
            if arrived:
                ag.bob = 0
                if ag.leaving:
                    to_remove.append(name)
                    continue
                if ag.status == "working":
                    ag.state = "work"
                    ag.frame = self.tick
                elif ag.status == "waiting":
                    ag.state = "hand_up"
                    ag.frame = self.tick
                elif ag.status == "error":
                    ag.state = "error"
                    ag.frame = self.tick
                else:
                    ag.state = "idle"
                    ag.frame = self.tick
                    if ag.pause_ticks <= 0:
                        ag.pause_ticks = self._rng.randint(4, 12)
                    else:
                        ag.pause_ticks -= 1
                        if ag.pause_ticks == 0:
                            self._assign_target_for_status(ag)

        for name in to_remove:
            del self.agents[name]


def _load_sprites() -> Any:
    from . import sprites  # noqa: PLC0415 - lazy so OfficeModel works without sprites.py

    return sprites


def _get_furniture_art(sprites_mod: Any, name: str) -> Any | None:
    furniture = getattr(sprites_mod, "FURNITURE", {})
    for key in FURNITURE_ALIASES.get(name, (name,)):
        if key in furniture:
            return furniture[key]
    return None


def _get_char_frames(sprites_mod: Any, state: str) -> list[Any]:
    chars = getattr(sprites_mod, "CHARACTER", {})
    for key in (state, "idle", "walk", "work", "hand_up", "error"):
        frames = chars.get(key)
        if frames:
            return frames
    for frames in chars.values():
        if frames:
            return frames
    return []


def _blit(
    canvas: list[list[Cell]],
    color_grid: list[list[Cell]],
    x: int,
    y: int,
) -> None:
    h = len(canvas)
    w = len(canvas[0]) if h else 0
    for ry, row in enumerate(color_grid):
        cy = y + ry
        if not (0 <= cy < h):
            continue
        dst = canvas[cy]
        for rx, cell in enumerate(row):
            if cell is None:
                continue
            cx = x + rx
            if 0 <= cx < w:
                dst[cx] = cell


def _overlay_label(line: Text, start_x: int, label: str, style: str, width: int) -> Text:
    if width <= 0 or not label:
        return line
    label = label[:width]
    start_x = max(0, min(width - len(label), start_x))
    end_x = start_x + len(label)
    if len(line) < width:
        line = line.copy()
        line.append(" " * (width - len(line)))
    return line[:start_x] + Text(label, style=style) + line[end_x:]


class OfficeView(Widget):
    """Textual widget rendering OfficeModel via cute text-art sprites."""

    DEFAULT_CSS = """
    OfficeView {
        width: 1fr;
        height: 1fr;
        overflow: hidden;
    }
    """

    def __init__(
        self,
        *args: Any,
        model: OfficeModel | None = None,
        sprites_mod: Any | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.model = model or OfficeModel()
        self._sprites_mod = sprites_mod
        self._timer: Timer | None = None

    def set_agents(self, agents: list[dict[str, Any]]) -> None:
        self.model.set_agents(agents)
        self.refresh()

    def _is_shown(self) -> bool:
        return bool(self.is_attached and self.display and self.visible)

    def _start_timer(self) -> None:
        if self._timer is None and self._is_shown():
            self._timer = self.set_interval(1.0 / FPS, self._on_tick)

    def _stop_timer(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None

    def _sync_timer(self) -> None:
        if self._is_shown():
            self._start_timer()
        else:
            self._stop_timer()

    def _on_tick(self) -> None:
        if not self._is_shown():
            self._stop_timer()
            return
        self.model.step()
        self.refresh()

    def on_mount(self) -> None:
        if self.size.width > 0 and self.size.height > 0:
            self.model.resize(self.size.width, self.size.height)
        self._sync_timer()

    def on_unmount(self) -> None:
        self._stop_timer()

    def on_show(self, _event: events.Show) -> None:
        self._sync_timer()

    def on_hide(self, _event: events.Hide) -> None:
        self._stop_timer()

    def watch_display(self, _value: Any) -> None:
        self._sync_timer()

    def watch_visible(self, _value: Any) -> None:
        self._sync_timer()

    def on_resize(self, event: events.Resize) -> None:
        if event.size.width > 0 and event.size.height > 0:
            self.model.resize(event.size.width, event.size.height)
            self.refresh()

    def _make_canvas(self, w: int, h: int) -> list[list[Cell]]:
        canvas: list[list[Cell]] = []
        for y in range(h):
            if y < WALL_H - 1:
                canvas.append([WALL_BG_CHAR] * w)
            elif y == WALL_H - 1:
                canvas.append([WALL_TRIM_CHAR] * w)
            else:
                row: list[Cell] = []
                offset = 2 if ((y - WALL_H) % 4) >= 2 else 0
                for x in range(w):
                    if (y - WALL_H) % 2 == 0 and (x + offset) % 4 == 0:
                        row.append(("·", FLOOR_DOT))
                    else:
                        row.append(None)
                canvas.append(row)
        return canvas

    def _label_style(self, ag: OfficeAgent) -> str:
        if ag.status == "error":
            return f"bold {ERROR_COLOR} on {FLOOR_BG}"
        if ag.status == "waiting":
            return f"bold #fab387 on {FLOOR_BG}"
        if ag.status == "working":
            return f"bold #f9e2af on {FLOOR_BG}"
        return f"{ag.shirt} on {FLOOR_BG}"

    def render(self) -> RenderableType:
        w = max(1, self.size.width)
        h = max(1, self.size.height)
        if self.model.width != w or self.model.height != h:
            self.model.resize(w, h)

        sprites_mod = self._sprites_mod or _load_sprites()
        canvas = self._make_canvas(w, h)

        # Draw static office furniture.
        for furn_name, pos in (
            ("door", self.model.door),
            ("whiteboard", self.model.whiteboard),
            ("coffee", self.model.coffee),
        ):
            art = _get_furniture_art(sprites_mod, furn_name)
            if art:
                body_c, base_c = FURNITURE_COLORS[furn_name]
                _blit(canvas, sprites_mod.colorize(art, body_c, base_c), pos[0], pos[1])

        desk_art = _get_furniture_art(sprites_mod, "desk")
        if desk_art:
            body_c, base_c = FURNITURE_COLORS["desk"]
            desk_colors = sprites_mod.colorize(desk_art, body_c, base_c)
            desk_positions = set(self.model.desks)
            for ag in self.model.agents.values():
                desk_positions.add(self.model.desk_pos(ag.desk_index))
            for dx, dy in sorted(desk_positions, key=lambda p: (p[1], p[0])):
                _blit(canvas, desk_colors, dx, dy)

        # Draw characters sorted back-to-front by y coordinate.
        ordered_agents = sorted(self.model.agents.values(), key=lambda a: (a.y, a.name))
        for ag in ordered_agents:
            frames = _get_char_frames(sprites_mod, ag.state)
            if not frames:
                continue
            art = frames[ag.frame % len(frames)]
            color_grid = sprites_mod.colorize(art, ag.shirt, CHAR_BASE_COLOR)
            draw_y = max(0, ag.y + ag.bob)
            _blit(canvas, color_grid, ag.x, draw_y)

        lines: list[Text] = list(sprites_mod.render(canvas, FLOOR_BG))

        # Overlay name labels directly beneath each character.
        if lines:
            for ag in ordered_agents:
                label = ag.name[:12]
                frames = _get_char_frames(sprites_mod, ag.state)
                art = frames[ag.frame % len(frames)] if frames else None
                art_h = len(art) if art else CHAR_H
                art_w = len(art[0]) if art and art[0] else CHAR_W
                label_row = max(0, min(len(lines) - 1, ag.y + art_h))
                start_x = ag.x + art_w // 2 - len(label) // 2
                lines[label_row] = _overlay_label(
                    lines[label_row],
                    start_x,
                    label,
                    self._label_style(ag),
                    w,
                )

        return Group(*lines)
