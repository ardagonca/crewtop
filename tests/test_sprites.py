"""Tests for crewtop.sprites."""

from __future__ import annotations

import re
import unicodedata

from rich.cells import cell_len
from rich.text import Text

from crewtop.sprites import BODY_CHAR, CHARACTER, FURNITURE, PALETTE, colorize, render

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _assert_single_width_cells(grid: list[str], label: str) -> None:
    assert len(grid) > 0, f"{label} is empty"
    widths = {len(row) for row in grid}
    assert len(widths) == 1, f"{label} has inconsistent row widths: {widths}"
    for r, row in enumerate(grid):
        for c, ch in enumerate(row):
            assert unicodedata.combining(ch) == 0, (
                f"{label}[{r}][{c}] {ch!r} is a combining mark"
            )
            assert cell_len(ch) == 1, (
                f"{label}[{r}][{c}] {ch!r} has cell_len={cell_len(ch)}, expected 1"
            )


def test_palette_has_pastel_furniture_face_and_floor():
    required = {"desk", "chair", "plant", "coffee", "whiteboard", "door", "face", "floor"}
    assert required.issubset(PALETTE.keys())
    for key, value in PALETTE.items():
        assert isinstance(value, str) and HEX_RE.match(value), (
            f"bad hex color for {key!r}: {value!r}"
        )


def test_character_contract():
    expected_states = {"idle", "walk", "work", "hand_up", "error"}
    assert set(CHARACTER.keys()) == expected_states
    assert len(CHARACTER["idle"]) >= 2
    assert len(CHARACTER["walk"]) == 2
    assert len(CHARACTER["work"]) == 2
    assert len(CHARACTER["hand_up"]) >= 1
    assert len(CHARACTER["error"]) >= 1

    for state, frames in CHARACTER.items():
        for i, frame in enumerate(frames):
            assert 3 <= len(frame) <= 4, f"{state}[{i}] height {len(frame)} not in 3..4"
            _assert_single_width_cells(frame, f"{state}[{i}]")
            assert len(frame[0]) == 7, f"{state}[{i}] width {len(frame[0])}, expected 7"


def test_furniture_contract():
    expected_items = {"desk", "chair", "plant", "coffee", "whiteboard", "door"}
    assert set(FURNITURE.keys()) == expected_items
    for name, grid in FURNITURE.items():
        assert 1 <= len(grid) <= 5, f"{name} height {len(grid)} exceeds max 5"
        _assert_single_width_cells(grid, name)
        assert 1 <= len(grid[0]) <= 12, f"{name} width {len(grid[0])} exceeds max 12"


def test_colorize_body_base_and_transparent():
    assert cell_len(BODY_CHAR) == 1
    assert unicodedata.combining(BODY_CHAR) == 0

    art = [" ╭S╮", "╰─S "]
    colored = colorize(art, body_color="#a8d8ea", base_color="#f5e6e8")
    assert colored == [
        [None, ("╭", "#f5e6e8"), (BODY_CHAR, "#a8d8ea"), ("╮", "#f5e6e8")],
        [("╰", "#f5e6e8"), ("─", "#f5e6e8"), (BODY_CHAR, "#a8d8ea"), None],
    ]


def test_render_one_line_per_row():
    assert render([], bg="#252436") == []

    for state, frames in CHARACTER.items():
        for frame in frames:
            canvas = colorize(frame, "#a8d8ea", PALETTE["face"])
            lines = render(canvas, bg=PALETTE["floor"])
            assert len(lines) == len(frame), f"{state} line count mismatch"
            for row, line in zip(frame, lines):
                assert isinstance(line, Text)
                assert len(line.plain) == len(row)
                assert cell_len(line.plain) == len(row)

    for name, grid in FURNITURE.items():
        canvas = colorize(grid, PALETTE[name], PALETTE[name])
        lines = render(canvas, bg=PALETTE["floor"])
        assert len(lines) == len(grid), f"{name} line count mismatch"
        for row, line in zip(grid, lines):
            assert isinstance(line, Text)
            assert line.plain == row
            assert cell_len(line.plain) == len(row)
