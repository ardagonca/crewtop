"""The crewtop mascot (a crowned manager bot and its two workers) and the short start-up animation."""
from __future__ import annotations

import shutil

from rich.text import Text
from textual.app import App, ComposeResult
from textual.containers import Vertical
from textual.widgets import Static

ORANGE, BLUE, GREEN = "#e08a5f", "#7aa2f7", "#7ec884"

_WORKER = ("    •    ", "    │    ", " ▄▄▄█▄▄▄ ", " █ ● ● █ ", " █▄▄▄▄▄█ ", "  ▀   ▀  ")
_BOSS = ("  ▲ ▲ ▲  ", "  █▄█▄█  ", " ▄█████▄ ", " █ ● ● █ ", " █▄▄▄▄▄█ ", "  ▀   ▀  ")
HEIGHT = len(_BOSS) + 1  # one spare row to hop into
WIDTH = 3 * 9 + 2 * 3


def crew(tick: int = 0) -> Text:
    """One frame: the bots hop in turn and blink now and then. `tick` advances about 10 times a second."""
    bots = []
    for n, (art, colour) in enumerate(((_WORKER, BLUE), (_BOSS, ORANGE), (_WORKER, GREEN))):
        up = (tick // 3 + n) % 4 == 0
        rows = [*art, " " * 9] if up else [" " * 9, *art]
        if (tick + n * 11) % 37 < 2:
            rows = [row.replace("●", "─") for row in rows]
        bots.append((rows, colour))
    text = Text(no_wrap=True, overflow="crop")
    for line in range(HEIGHT):
        for n, (rows, colour) in enumerate(bots):
            text.append("   " if n else "")
            for ch in rows[line]:
                text.append(ch, style="bold #ffffff" if ch in "●─" else colour)
        if line < HEIGHT - 1:
            text.append("\n")
    return text


class SplashApp(App[None]):
    """Shown once while crewtop starts; any key or about two seconds ends it."""

    CSS = f"""
    Screen {{ background: #141414; color: #d4d4d4; align: center middle; }}
    #splash {{ width: 62; height: auto; }}
    #crew {{ width: {WIDTH}; height: {HEIGHT}; margin-left: 14; }}
    #word {{ width: 62; height: 6; margin-top: 1; }}
    #found {{ width: 62; height: auto; margin-top: 1; text-align: center; }}
    """
    TICKS = 20

    def __init__(self, which=shutil.which):
        super().__init__()
        self.which, self.tick = which, 0

    def compose(self) -> ComposeResult:
        with Vertical(id="splash"):
            yield Static(crew(0), id="crew")
            yield Static(id="word")
            yield Static(id="found")

    def on_mount(self) -> None:
        self.have = {name: bool(self.which(name)) for name in ("claude", "agy", "codex")}
        self.draw()
        self.set_interval(0.1, self.advance)

    def advance(self) -> None:
        self.tick += 1
        if self.tick >= self.TICKS:
            self.exit()
        elif self.query("#crew"):
            self.draw()

    def draw(self) -> None:
        from .setup_wizard import SPINNER, banner
        self.query_one("#crew", Static).update(crew(self.tick))
        self.query_one("#word", Static).update(banner(self.tick * 2))
        line = Text(justify="center")
        for n, (name, found) in enumerate(self.have.items()):
            if self.tick < 4 + n * 4:
                line.append(f"  {SPINNER[self.tick % len(SPINNER)]} {name}  ", style=ORANGE)
            else:
                line.append(f"  {'✓' if found else '✗'} {name}  ", style=GREEN if found else "#777777")
        self.query_one("#found", Static).update(line)

    def on_key(self) -> None:
        self.exit()
