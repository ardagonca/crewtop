"""The crewtop mascot (a crowned manager bot and its two workers) and the short start-up animation."""
from __future__ import annotations

import shutil

from rich.text import Text
from textual.app import App, ComposeResult
from textual.widgets import Static

ORANGE, PINK, VIOLET, BLUE, GREEN = "#e08a5f", "#e87f9a", "#a98ff0", "#7aa2f7", "#7ec884"
GOLD, DIM, FAINT = "#ffd479", "#77716d", "#3f3b39"

_WORKER = ("    •    ", "    │    ", " ▄▄▄█▄▄▄ ", " █ ● ● █ ", " █▄▄▄▄▄█ ", "  ▀   ▀  ")
_BOSS = ("  ▲ ▲ ▲  ", "  █▄█▄█  ", " ▄█████▄ ", " █ ● ● █ ", " █▄▄▄▄▄█ ", "  ▀   ▀  ")
BOT, GAP = 9, 7
WIDTH = 3 * BOT + 2 * GAP
HEIGHT = len(_BOSS) + 2  # one row to hop into, one for the shadows
EYE_ROW = 4


def blend(stops: tuple[str, ...], t: float) -> str:
    """Colour at 0..1 along the gradient `stops`."""
    t = min(max(t, 0.0), 1.0) * (len(stops) - 1)
    i = min(int(t), len(stops) - 2)
    a, b = (tuple(int(c[k:k + 2], 16) for k in (1, 3, 5)) for c in stops[i:i + 2])
    return "#" + "".join(f"{round(x + (y - x) * (t - i)):02x}" for x, y in zip(a, b))


class Canvas:
    def __init__(self, width: int, height: int):
        self.width, self.height = width, height
        self.cells = [[(" ", "")] * width for _ in range(height)]

    def put(self, x: int, y: int, text: str, style: str) -> None:
        for i, ch in enumerate(text):
            if ch != " " and 0 <= x + i < self.width and 0 <= y < self.height:
                self.cells[y][x + i] = (ch, style)

    def render(self) -> Text:
        out = Text(no_wrap=True, overflow="crop")
        for y, row in enumerate(self.cells):
            for ch, style in row:
                out.append(ch, style=style)
            if y < self.height - 1:
                out.append("\n")
        return out


def draw_crew(canvas: Canvas, left: int, top: int, tick: int, entering: bool = False) -> None:
    """The three bots. With `entering` they drop in one by one, then the boss hands out work."""
    landed = True
    for n, (art, colour, start) in enumerate(((_WORKER, BLUE, 3), (_BOSS, ORANGE, 0), (_WORKER, GREEN, 5))):
        x = left + n * (BOT + GAP)
        age = tick - start if entering else 99
        if age < 0:
            landed = False
            continue
        fall = max(0, 8 - age * 2)  # rows still to fall
        landed = landed and not fall
        hop = 0 if fall or (entering and age < 8) else int((tick // 3 + n) % 4 == 0)
        blink = (tick + n * 11) % 37 < 2
        look = ((tick // 14) % 3) - 1  # eyes: left, centre, right
        for row, line in enumerate(art):
            y = top + 1 - hop - fall + row
            if y < top:
                continue
            for col, ch in enumerate(line):
                if ch == "●":
                    continue
                canvas.put(x + col, y, ch, colour)
            if "●" in line:
                eye = "─" if blink else "●"
                canvas.put(x + 3 + (0 if n == 1 else look), y, f"{eye} {eye}", "bold #ffffff")
        if not fall:
            canvas.put(x + (2 if hop else 1), top + HEIGHT - 1, "▔" * (BOT - (4 if hop else 2)), FAINT)
    if landed and (not entering or tick >= 10):
        for n, (x0, step, colour) in enumerate(((left + BOT, -1, BLUE), (left + 2 * BOT + GAP, 1, GREEN))):
            canvas.put(x0, top + EYE_ROW, "·" * GAP, FAINT)
            spot = tick % (GAP + 3)
            if spot < GAP:  # a task travelling from the boss to a worker
                canvas.put(x0 + (spot if step > 0 else GAP - 1 - spot), top + EYE_ROW, "◆", colour)
    if landed and (tick // 4) % 3 == 0:
        canvas.put(left + BOT + GAP + (0 if (tick // 4) % 2 else BOT - 1), top, "✦", GOLD)


def crew(tick: int = 0) -> Text:
    """One settled frame of the crew; `tick` advances about 10 times a second."""
    canvas = Canvas(WIDTH, HEIGHT)
    draw_crew(canvas, 0, 0, tick)
    return canvas.render()


SPLASH_W, SPLASH_H = 72, 23
_STARS = ((3, 1), (12, 5), (7, 9), (66, 2), (60, 7), (69, 11), (2, 16), (70, 18), (17, 1), (55, 0), (9, 20), (63, 21))


def splash_frame(tick: int, have: dict[str, bool], total: int) -> Text:
    from .setup_wizard import BANNER, SPINNER, banner
    canvas = Canvas(SPLASH_W, SPLASH_H)
    for n, (x, y) in enumerate(_STARS):
        phase = (tick // 2 + n * 3) % 10
        canvas.put(x, y, "✦" if phase == 0 else "+" if phase == 1 else "·", GOLD if phase < 2 else FAINT)
    draw_crew(canvas, (SPLASH_W - WIDTH) // 2, 0, tick, entering=True)

    left = (SPLASH_W - len(BANNER[0])) // 2
    word = banner(max(0, tick - 6) * 2)
    for y, line in enumerate(word.split("\n")):
        styles = {(y, i): str(span.style) for span in line.spans for i in range(span.start, span.end)}
        for x, ch in enumerate(line.plain):
            canvas.put(left + x, HEIGHT + 1 + y, ch, styles.get((y, x), ORANGE))

    tagline = "one manager  ·  many agents  ·  your terminal"
    shown = tagline[:max(0, tick - 14) * 4]
    canvas.put((SPLASH_W - len(tagline)) // 2, HEIGHT + 8, shown, DIM)

    x = (SPLASH_W - sum(len(name) + 6 for name in have)) // 2 + 2
    for n, (name, found) in enumerate(have.items()):
        if tick < 10 + n * 6:
            canvas.put(x, HEIGHT + 10, f"{SPINNER[tick % len(SPINNER)]} {name}", ORANGE)
        else:
            canvas.put(x, HEIGHT + 10, f"{'✓' if found else '✗'} {name}", GREEN if found else DIM)
        x += len(name) + 6

    wide = 40
    done = min(1.0, tick / max(1, total - 4))
    at = (SPLASH_W - wide - 5) // 2
    for i in range(wide):
        filled = i < done * wide
        canvas.put(at + i, HEIGHT + 12, "━", blend((ORANGE, PINK, VIOLET, BLUE), i / wide) if filled else FAINT)
    canvas.put(at + wide + 2, HEIGHT + 12, f"{int(done * 100):>3}%", DIM)
    return canvas.render()


class SplashApp(App[None]):
    """Shown once while crewtop starts; any key or about three seconds ends it."""

    CSS = f"""
    Screen {{ background: #141414; color: #d4d4d4; align: center middle; }}
    #frame {{ width: {SPLASH_W}; height: {SPLASH_H}; }}
    """
    TICKS = 38

    def __init__(self, which=shutil.which):
        super().__init__()
        self.which, self.tick = which, 0

    def compose(self) -> ComposeResult:
        yield Static(id="frame")

    def on_mount(self) -> None:
        self.have = {name: bool(self.which(name)) for name in ("claude", "agy", "codex")}
        self.draw()
        self.set_interval(0.08, self.advance)

    def advance(self) -> None:
        self.tick += 1
        if self.tick >= self.TICKS:
            self.exit()
        else:
            self.draw()

    def draw(self) -> None:
        for frame in self.query("#frame"):
            frame.update(splash_frame(self.tick, self.have, self.TICKS))

    def on_key(self) -> None:
        self.exit()
