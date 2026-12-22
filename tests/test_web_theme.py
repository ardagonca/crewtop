"""Part 1A theme contracts for the local panel stylesheet."""

import re
from pathlib import Path

CSS = (Path(__file__).parents[1] / "crewtop/web/static/app.css").read_text(encoding="utf-8")


def rule(selector, css=CSS):
    match = re.search(r"(?m)^\s*" + re.escape(selector) + r"\s*\{([^{}]*)\}", css)
    assert match, selector
    return match[1]


def luminance(hex_color):
    def linear(byte):
        c = byte / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = map(linear, bytes.fromhex(hex_color[1:]))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def test_dark_palette_and_contrast():
    dark = rule('[data-theme="dark"]')
    colors = dict(re.findall(r"--([\w-]+):\s*(#[\da-f]+);", dark))
    backgrounds = {"bg": "#17120f", "surface": "#211a16", "raised": "#2b221c"}
    inks = {
        "text": "#f3e9e1", "muted": "#b3a294", "accent": "#e08a5f",
        "accent-strong": "#f0a27a", "working": "#6fcf97", "idle": "#8a7d72",
        "idle-text": "#a09286", "waiting": "#f2c14e", "error": "#ef6b6b",
        "agent-1": "#f59880", "agent-2": "#e9b669", "agent-3": "#bdd374",
        "agent-4": "#73d3a5", "agent-5": "#66cdd8", "agent-6": "#90bafa",
        "agent-7": "#baa4ef", "agent-8": "#e39acb",
    }
    for name, expected in {**backgrounds, **inks, "border": "#3a2e26"}.items():
        assert colors[name] == expected
    for ink in inks:
        for bg in backgrounds:
            ratio = (luminance(colors[ink]) + 0.05) / (luminance(colors[bg]) + 0.05)
            assert ratio >= (3 if ink == "idle" else 4.5), (ink, bg, ratio)

    # The accent/background pairs also cover reversed ink on primary buttons.
    for alias, token in {
        "on-accent": "bg", "accent-hover": "accent-strong", "accent-text": "accent-strong",
        "st-idle-dot": "idle", "st-idle-fg": "idle-text", "border-strong": "muted",
        "text-primary": "text", "text-muted": "muted", "text-secondary": "muted",
    }.items():
        assert f"--{alias}: var(--{token});" in dark
    assert "opacity" not in rule("button:disabled")
    assert "opacity: 1;" in rule("::placeholder")


def test_system_type_scale():
    root = rule(":root")
    assert '--font-sans: system-ui, "Segoe UI", sans-serif;' in root
    assert '--font-mono: ui-monospace, "Cascadia Code", Consolas, monospace;' in root
    assert "font: 15px/1.5 var(--font-sans)" in rule("body")
    assert "12px/1.5 var(--font-mono)" in rule(".msg-time")
    assert "13px/1.5 var(--font-mono)" in rule(".tool-pre")
    assert "font-size: 13px" in rule(".form-field label")
    for selector in (".msg-card", ".composer-input"):
        assert "font-size: 15px" in rule(selector)
        assert "line-height: 1.5" in rule(selector)
    assert "font-size: 18px" in rule(".modal-header h2")


def test_keyboard_focus():
    focus = rule(":focus-visible")
    assert "outline: 2px solid var(--accent)" in focus
    assert "outline-offset: 2px" in focus
    assert "0 0 0 2px var(--bg-app)" in focus
    assert "outline: none" not in rule(".composer-input:focus-visible")


def test_reduced_motion():
    media = CSS.split("@media (prefers-reduced-motion: reduce) {", 1)[1].split("\n}", 1)[0]
    targets, declarations = media.split("{", 1)
    assert "::before" in targets and "::after" in targets
    assert ":not(:where(#office-panel, #office-panel *))" in targets
    for prop in ("animation: none", "transition: none", "scroll-behavior: auto"):
        assert f"{prop} !important;" in declarations.split("}", 1)[0]
    assert "box-shadow: none" in rule('.status-dot[data-status="working"]', media)
    assert "infinite" not in CSS
