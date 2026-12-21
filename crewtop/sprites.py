"""Cute pastel text-art sprites and cell renderer for the office sim."""

from __future__ import annotations

from collections.abc import Sequence

from rich.text import Text

BODY_CHAR = "▒"

PALETTE: dict[str, str] = {
    # Surfaces & character defaults
    "floor": "#252436",
    "face": "#f5e6e8",
    "body": "#a8d8ea",
    "error": "#f6a6b2",
    # Furniture pastel colors
    "desk": "#e8c8a9",
    "chair": "#c9b6e4",
    "plant": "#a8e6cf",
    "coffee": "#f7c8a0",
    "whiteboard": "#dce8f5",
    "door": "#e2c2b3",
}

CHARACTER: dict[str, list[list[str]]] = {
    "idle": [
        [
            " ╭───╮ ",
            " (^‿^) ",
            " ╭SSS╮ ",
            " ╰─┴─╯ ",
        ],
        [
            "       ",
            " ╭───╮ ",
            " (◠‿◠) ",
            " ╰SSS╯ ",
        ],
    ],
    "walk": [
        [
            " ╭───╮ ",
            " (•‿•) ",
            " ╭SSS╮ ",
            "  ╯ ╰  ",
        ],
        [
            " ╭───╮ ",
            " (•‿•) ",
            " ╭SSS╮ ",
            "  ╰ ╯  ",
        ],
    ],
    "work": [
        [
            " ╭───╮ ",
            " (•ω•) ",
            " ╭SSS╮ ",
            " ╰─┬─╯ ",
        ],
        [
            " ╭───╮ ",
            " (•ω•) ",
            " /SSS\\ ",
            " ╰─┴─╯ ",
        ],
    ],
    "hand_up": [
        [
            " ╭───╮ ",
            " (°o°)/",
            " ╭SSS╯ ",
            " ╰─┴─╯ ",
        ],
    ],
    "error": [
        [
            " ╭───╮ ",
            " (×_×) ",
            " ╭SSS╮ ",
            " ╰─┴─╯ ",
        ],
    ],
}

FURNITURE: dict[str, list[str]] = {
    "desk": [
        "  ╭──────╮  ",
        "  │ >_   │  ",
        "╭─┴─════─┴─╮",
        "│          │",
    ],
    "chair": [
        "╭───╮",
        "│   │",
        "├───┤",
        "╰─┴─╯",
    ],
    "plant": [
        " ╲│╱ ",
        " ─┼─ ",
        "╭───╮",
        "╰───╯",
    ],
    "coffee": [
        "  ~~  ",
        "╭────╮",
        "│╭──╮│",
        "╰┴──┴╯",
    ],
    "whiteboard": [
        "╭──────────╮",
        "│ ─ · ─  ○ │",
        "│ ──  ·  ─ │",
        "╰────┬┬────╯",
    ],
    "door": [
        "╭────╮",
        "│    │",
        "│   °│",
        "│    │",
        "╰────╯",
    ],
}


def colorize(
    art: Sequence[str],
    body_color: str = PALETTE["body"],
    base_color: str = PALETTE["face"],
) -> list[list[tuple[str, str] | None]]:
    """Map text-art rows to (char, fg) cells; space is None and 'S' uses body_color."""
    out: list[list[tuple[str, str] | None]] = []
    for row in art:
        line: list[tuple[str, str] | None] = []
        for ch in row:
            if ch == " ":
                line.append(None)
            elif ch == "S":
                line.append((BODY_CHAR, body_color))
            else:
                line.append((ch, base_color))
        out.append(line)
    return out


def render(
    canvas: Sequence[Sequence[tuple[str, str] | None]],
    bg: str = PALETTE["floor"],
) -> list[Text]:
    """Render a cell canvas as one Rich Text line per row (one cell per terminal cell)."""
    lines: list[Text] = []
    for row in canvas:
        text = Text()
        run_chars: list[str] = []
        run_style: str | None = None
        for cell in row:
            if cell is None:
                ch = " "
                style = f"on {bg}"
            else:
                ch, fg = cell
                style = f"{fg} on {bg}"
            if style == run_style:
                run_chars.append(ch)
            else:
                if run_chars and run_style is not None:
                    text.append("".join(run_chars), style=run_style)
                run_chars = [ch]
                run_style = style
        if run_chars and run_style is not None:
            text.append("".join(run_chars), style=run_style)
        lines.append(text)
    return lines
