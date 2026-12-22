"""crewtop: a terminal IDE for agent teams. Explorer + tabbed editor + live agents, one command box."""
from __future__ import annotations

import argparse
import asyncio
import difflib
import json
import os
import shutil
import re
import subprocess
import sys
import time
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from rich.style import Style
from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.css.query import NoMatches
from textual.content import Content
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from textual.document._history import EditHistory
from textual.theme import Theme
try:  # optional: never a hard dependency
    import psutil
except ImportError:
    psutil = None
from textual.widgets.option_list import Option
from textual.widgets import Button, Collapsible, DirectoryTree, Input, Label, Markdown, OptionList, Select, Static, TextArea
from textual.widgets.text_area import Selection, TextAreaTheme

from .adapters import AgentAdapter, AgyAdapter, ClaudeCodeAdapter, CodexAdapter, DemoAdapter
from .code import CodeArea, CompletingArea
from .office import OfficeView
from .agent import BACKENDS, REPORT_TAG, STORE, Agent
from .core import Limits, ManagerCore, parse_amount
from .manager import MANAGER_MODE, agy_models, build_prompt, codex_models, parse_block, split_blocks, summarize
from .manager_policy import DEFAULT_MODEL, DEFAULTS
from .notify import toast
from .parser import Event
from .quota import agy_source, codex_source, fetch_agy_quota, from_windows, providers
from .skills import expand, load as load_skills

# warm charcoal + one orange accent, the same look as `crewtop setup`
BG, PANEL, LINE, FG, MUTED = "#141414", "#1c1c1c", "#55504c", "#d4d4d4", "#8a8582"
ACCENT = "#e08a5f"
SPINNER = "·✢✳✶✻✽✻✶✳✢"
BLUE, GREEN, YELLOW, RED, PURPLE, CYAN, ORANGE = "#6ea8fe", "#7ec884", "#e5c07b", "#e06c75", "#b294e0", "#6cc7d6", "#d19a66"
DOT = {"working": YELLOW, "waiting": ORANGE, "idle": GREEN, "error": RED, "stopped": MUTED}
PALETTE = [BLUE, GREEN, YELLOW, "#f778ba", PURPLE, CYAN, RED, ORANGE]
SPARK = "▁▂▃▄▅▆▇█"
GRAPH_COLORS = [GREEN, "#b9f27c", YELLOW, "#e8c07d", ORANGE, RED]  # bottom → top
# claude: Write/Edit/MultiEdit(file_path) · agy: write_file(Path) and friends
EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "write_file", "replace_file_content", "multi_replace_file_content", "edit_file"}
PATH_KEYS = ("file_path", "Path", "TargetFile", "path")
RELOAD_CODE = 3  # exit code that makes the launcher restart the app
LANGS = {".py": "python", ".md": "markdown", ".json": "json", ".toml": "toml", ".yml": "yaml", ".yaml": "yaml",
         ".html": "html", ".css": "css", ".js": "javascript", ".rs": "rust", ".go": "go", ".sql": "sql",
         ".java": "java", ".xml": "xml", ".sh": "bash"}
PLACEHOLDER = ("  ╭──────────────────────────────╮\n  │ ✻ Welcome to crewtop!        │\n  ╰──────────────────────────────╯\n\n  Ctrl+P  open file         F4  dashboard\n  Ctrl+F  find         Ctrl+G  go to line\n  Ctrl+W  close tab       Ctrl+B  explorer\n"
               "  Ctrl+D  agent change (diff)\n\n  A file an agent writes opens here automatically.")
COMMANDS = {"mode", "new", "stop", "resume", "clear", "help", "code", "manager", "manager-model", "compact", "rm", "open", "budget", "agent-limit", "worktree", "eco", "allow", "notify"}
CARD_H = 5  # 4 lines + blank
# one line each for the "/" menu above the command box
COMMAND_HELP = {
    "manager": "create the manager", "new": "open a new agent", "stop": "stop an agent", "resume": "continue where it left off",
    "rm": "remove an agent from the list", "open": "open a file", "mode": "change permission mode", "manager-model": "choose the manager model",
    "compact": "compact the manager context", "clear": "clear the feed", "code": "change the screen layout",
    "agent-limit": "tokens per worker (500k / off)",
    "budget": "set a token limit (500k / off)", "worktree": "separate git worktree per agent (on / off)", "help": "help",
    "eco": "use fewer tokens: tighter limits + project notes (on / off)",
    "allow": "give a waiting agent one step more permission and continue (F8)",
    "notify": "sound + Windows notification when the crew needs you (on / off / test)"}
MAX_FILES = 5000
GIT_COLORS = {"M": YELLOW, "A": GREEN, "U": GREEN, "D": RED, "R": CYAN}
HELP = """\
How to use crewtop

SINGLE COMMAND BOX   Type in the box at the bottom, Enter sends (Shift+Enter / Ctrl+J = newline).
    fix the auth module and write tests  → goes to the MANAGER (if any), which starts sub-agents itself
    @refactor fix the tests               → straight to that agent
    @all report your status               → to everyone
  Tab completes @name and /command. ↑ / ↓ recall earlier commands.
  Without a manager, a message with no @ goes to everyone. Clicking a card puts "@name " in the box.

EDITOR (middle)
  Ctrl+P quick open · Ctrl+F find · Ctrl+G go to line · Ctrl+S save · Ctrl+W close tab
  While typing, a faint suggestion: accept with Tab or →. Enter keeps the indentation.
  Ctrl+B toggle explorer · Ctrl+D diff of the agent's last change · click tabs (× closes)
  When an agent writes a file it opens in a tab, the tab shows ✎ name, and the explorer marks it ✎.
  If you have unsaved edits in that file, the agent does NOT overwrite them; you get a warning.
  If saving would overwrite what the agent wrote, you are warned first (a second Ctrl+S overwrites).
  Git status in the explorer: M modified, U new, D deleted.

MANAGER (♛, F3 or /manager)   agy by default, restricted tools; it plans, delegates and collects the report.
  - It starts sub-agents itself: gemini (agy), codex, or claude (haiku/sonnet, only if you ask). Picks the cheapest model that will do,
    reuses idle agents, stops finished ones. At most one opus sub-agent, no bypass.
  - When the sub-agents finish, the manager gets ONE combined report.
  - /manager-model agy gemini-pro-orchestrator /manager-model codex <model> or /manager-model claude opus changes the next turn.
  - Safety: at most 6 sub-agents, at most 12 automatic manager turns without you typing.
  - Manager and sub-agents start with --strict-mcp-config (no MCP tools loaded, turns ~10x cheaper).

COMMANDS (type in the box)
  /manager             create the manager (F3)      /new          new agent dialog (F2)
  /stop name|all       stop                         /resume name|all   continue where it left off
  /rm name|done        remove agent from the list   /open path    open a file in the editor
  /mode name mode      change permission mode (for an agent that is waiting, e.g. /mode docs auto)
  /agent-limit 500k|off  limit each worker; /resume name grants more, /stop name discards held tasks
  /budget 500k|off     pause automatic manager work after this many tokens (this run)
  /worktree on|off     give each new worker its own git worktree and branch
  /eco on|off          spend fewer tokens: 3 workers, 4 auto turns, fresh worker sessions with a short project note
  /allow [name]        a waiting agent gets one step more permission and continues (F8)
  /notify on|off|test  sound + Windows notification when work ends or an agent needs you
  /clear               clear the feed               /code         change layout (F7)

F4 DASHBOARD (abtop style): context/quota (claude 5h·7d, gemini), tokens, projects, table of all agents,
  tool timeline of the selected agent. Select an agent: Alt+↑/↓ or click its row.
F7 layout: normal → wide agents → editor only.
Shortcuts: F1 help · F2 new agent · F3 manager · F4 dashboard · F5 token graphs · F6 web panel · F7 layout · F8 allow · Ctrl+Q quit
Statuses: ● working  ● waiting (needs permission)  ● idle  ● error  ● stopped

Esc closes this.
"""
# ansi=True is what makes `ansi_default` reach the terminal as "no background" (otherwise Textual paints it opaque)
THEME = Theme(name="crewtop", ansi=True, dark=True, primary=ACCENT, secondary=CYAN, accent=ACCENT, warning=YELLOW, error=RED,
              success=GREEN, foreground=FG, background="ansi_default", surface="ansi_default", panel="ansi_default", boost="ansi_default",
              variables={"ansi-background": LINE, "ansi-foreground": FG, "border-blurred": LINE, "border": ACCENT, "text-muted": MUTED,
                         "block-cursor-background": ACCENT, "block-cursor-foreground": BG,
                         "input-cursor-background": FG, "input-cursor-foreground": BG, "input-cursor-text-style": "none",
                         "input-selection-background": LINE, "input-selection-foreground": FG,
                         "scrollbar": LINE, "scrollbar-hover": MUTED, "scrollbar-active": ACCENT, "scrollbar-background": "ansi_default",
                         "scrollbar-background-hover": "ansi_default", "scrollbar-background-active": "ansi_default",
                         "scrollbar-corner-color": "ansi_default"})
# file-type badges for the explorer, tabs and breadcrumbs (plain text: emoji turn into boxes on many Windows consoles)
BADGES = {".py": ("py", BLUE), ".js": ("js", YELLOW), ".ts": ("ts", BLUE), ".json": ("{}", YELLOW), ".jsonl": ("{}", YELLOW),
          ".md": ("M↓", CYAN), ".html": ("<>", ORANGE), ".css": ("#", PURPLE), ".toml": ("⚙", MUTED), ".yml": ("⚙", PURPLE),
          ".yaml": ("⚙", PURPLE), ".sh": ("$", GREEN), ".sql": ("db", RED), ".svg": ("◇", ORANGE), ".png": ("▣", PURPLE),
          ".jpg": ("▣", PURPLE), ".txt": ("≡", MUTED)}


def badge(name: str) -> tuple[str, str]:
    """(3-cell mark, colour) for a file name."""
    text, color = BADGES.get(Path(name).suffix.lower(), ("·", MUTED))
    return text.ljust(3), color


SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", ".pytest_cache"}


def fmt_tok(n: int) -> str:
    return f"{n/1e6:.1f}M" if n >= 1e6 else f"{n/1e3:.1f}k" if n >= 1e3 else str(n)


def fmt_dur(s: float) -> str:
    s = int(s)
    return f"{s//3600}h{s%3600//60:02d}m" if s >= 3600 else f"{s//60}m{s%60:02d}s"


def fmt_cost(a: Agent, nd: int = 3) -> str:
    return "n/a" if a.backend in ("agy", "codex") else f"${a.cost:.{nd}f}"  # agy reports no cost


def one_line(s: str, n: int) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: max(0, n - 1)] + "…"


def spark(vals) -> str:
    top = max(max(vals), 1)
    return "".join(SPARK[min(7, int(v * 7 / top))] for v in vals)


def graph(vals, width: int, rows: int = 5) -> Text:
    """btop-style filled area graph, rows tall, newest sample on the right."""
    vals = ([0] * width + list(vals))[-width:]
    top = max(max(vals), 1)
    t = Text()
    for r in range(rows - 1, -1, -1):
        style = GRAPH_COLORS[r * len(GRAPH_COLORS) // rows]
        for v in vals:
            t.append(" ▁▂▃▄▅▆▇█"[max(0, min(8, int(v / top * rows * 8) - r * 8))], style=style)
        t.append("\n")
    return t


def bar(frac: float, width: int, color: str) -> Text:
    n = round(max(0.0, min(1.0, frac)) * width)
    return Text("█" * n, style=color) + Text("░" * (width - n), style=LINE)


def task_of(a: Agent) -> str:
    for m in reversed(a.messages):
        if m["role"] == "user" and not m.get("report"):  # show your order, not the auto-report
            return m["text"]
    return "—"


def short_model(m: str) -> str:
    """claude-haiku-4-5-20251001 → haiku-4-5"""
    return re.sub(r"-\d{8}$", "", m.removeprefix("claude-")) or "-"


def tool_arg(m: dict, cwd: str) -> str:
    """The argument worth showing for a tool call; paths relative to the agent's folder."""
    for k in PATH_KEYS:
        if isinstance(v := m["input"].get(k), str):
            return str(Path(v).relative_to(cwd)) if Path(v).is_relative_to(cwd) else v
    return str(m["input"].get("command") or next(iter(m["input"].values()), ""))


# One step more permission per press; never a mode without a sandbox ("bypassPermissions", "bypass", "full-auto").
NEXT_MODE = {"claude": {"manual": "acceptEdits", "plan": "acceptEdits", "dontAsk": "acceptEdits", "acceptEdits": "auto"},
             "agy": {"plan": "accept-edits", "accept-edits": "auto"},
             "codex": {"read-only": "workspace-write"}}


def now_of(a: Agent) -> tuple[str, str]:
    """(text, style): what the agent is doing / writing right now."""
    if a.limit_paused:
        return f"Token limit: /resume {a.name} or /stop {a.name}", ORANGE
    if a.status == "waiting" and a.role != "manager" and (mode := NEXT_MODE[a.backend].get(a.permission_mode)):
        return f"▶ F8: allow ({mode}) and continue", ORANGE
    if a.status == "stopped":
        return "stopped — /resume " + a.name, MUTED
    for m in reversed(a.messages):
        if m["role"] == "tool":
            if m["result"] is None and a.status == "working":
                return f"⚙ {m['name']} {tool_arg(m, a.cwd)}", YELLOW
            break
        if m["role"] in ("assistant", "info"):
            break
    for m in reversed(a.messages):
        if m["role"] == "assistant":
            return "✎ " + m["text"][-160:], GREEN if a.status == "working" else FG
        if m["role"] == "info":
            return "! " + m["text"], ORANGE
        if m["role"] == "user":
            break
    return ("… thinking" if a.status == "working" else "idle"), MUTED


def fmt_reset(epoch: float) -> str:
    s = max(0, int(epoch - time.time()))
    return f"{s // 86400}d {s % 86400 // 3600}h" if s >= 86400 else f"{s // 3600}h {s % 3600 // 60:02d}m"


def col(s, w: int) -> str:
    """A table cell: always ends with a space."""
    return one_line(s, w - 1).ljust(w)


def tool_color(name: str) -> str:
    return BLUE if name in EDIT_TOOLS else YELLOW if name.lower() in ("bash", "run_command", "shell") else GREEN


def git_info(cwd: str) -> tuple[str, int, int] | None:
    """(branch, new files, modified files) under cwd, or None if it isn't in a git repo."""
    try:
        from .workspace import git
        raw, capped = git(Path(cwd), "status", "--porcelain", "--branch", "--untracked-files=normal", "--", ".")
    except OSError:
        return None
    lines = raw.decode("utf-8", "replace").splitlines()
    if capped:
        lines = lines[:-1]
    if not lines:
        return None
    head, *files = lines
    branch = head.removeprefix("## ").removeprefix("No commits yet on ").split("...")[0]
    new = sum(ln.startswith(("??", "A")) for ln in files)
    return branch, new, len(files) - new


def fuzzy(q: str, s: str) -> float | None:
    """Subsequence score (higher = better); None if q is not a subsequence of s."""
    q, s, i, score, last = q.lower(), s.lower(), 0, 0.0, -2
    for ch in q:
        j = s.find(ch, i)
        if j < 0:
            return None
        score += 2 if j == last + 1 else 1  # consecutive characters
        score += 2 if j == 0 or s[j - 1] in "/\\._- " else 0  # word starts
        last, i = j, j + 1
    return score - len(s) * 0.01


def list_files(root: Path, limit: int = MAX_FILES) -> list[Path]:
    out: list[Path] = []
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS and not x.endswith(".egg-info"))
        out += [Path(d) / f for f in sorted(files)]
        if len(out) >= limit:
            break
    return out[:limit]


def git_marks(root: Path) -> dict[Path, tuple[str, str]]:
    """{file: (letter, color)} from `git status` for files under root (empty if not a repo)."""
    try:
        from .workspace import git
        top = git(root, "rev-parse", "--show-toplevel", limit=4096)[0].decode("utf-8", "replace").strip()
        raw, capped = git(root, "status", "--porcelain", "-z", "--untracked-files=normal", "--", ".")
        if capped:
            raw = raw.rpartition(b"\0")[0]
        out = raw.decode("utf-8", "replace")
    except OSError:
        return {}
    marks = {}
    entries = iter(out.split("\0"))
    for ln in entries:
        if len(ln) < 4:
            continue
        xy, rel = ln[:2], ln[3:]
        if "R" in xy or "C" in xy:
            next(entries, None)  # renames are followed by the old name
        letter = "U" if xy == "??" else next((c for c in xy if c != " "), "M")
        marks[Path(os.path.abspath(Path(top) / rel))] = (letter, GIT_COLORS.get(letter, YELLOW))
    return marks


def diff_text(before: str, after: str) -> Text:
    t = Text()
    n = 0
    for ln in difflib.unified_diff(before.splitlines(), after.splitlines(), "before", "after (agent)", lineterm="", n=3):
        n += 1
        t.append(ln + "\n", style=GREEN if ln.startswith("+") and not ln.startswith("+++") else
                 RED if ln.startswith("-") and not ln.startswith("---") else CYAN if ln.startswith("@@") else MUTED)
    return t if n else Text("(content unchanged)", style=MUTED)


@dataclass
class Doc:
    path: Path
    text: str  # last known buffer (the editor holds the live one while this doc is active)
    saved: str  # on-disk content at the last read/save
    cursor: tuple = (0, 0)
    by: tuple[str, str] | None = None  # (agent, color) that edited it last
    before: str | None = None  # content before that agent edit
    newline: str = "\n"  # line ending on disk, kept when saving
    mtime: int = 0  # st_mtime_ns at the last read/save, to notice changes made outside the editor
    history: EditHistory | None = None  # undo history while another tab is active


# --- widgets -----------------------------------------------------------
def fmt_bytes(n: float) -> str:
    for u in ("B", "KB", "MB", "GB"):
        if abs(n) < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


class TB(Button, can_focus=False):
    """Toolbar button: clicking never steals focus from the editor / command box."""


class MsgInput(CompletingArea):
    """Enter sends, Shift+Enter (or Ctrl+J, for terminals that can't tell) adds a newline. Tab completes @agent and /command."""

    def complete(self, before: str) -> str:
        head, _, word = before.rpartition(" ")
        if word.startswith("@") and all(w.startswith("@") for w in head.split()):
            names = [a.name for a in self.app.agents] + ["all"]
        elif word.startswith("/") and (not head or head.startswith("@")):
            names = sorted(COMMANDS) + sorted(self.app.skills)
        elif head in ("/stop", "/resume", "/rm", "/mode"):
            names, word = [a.name for a in self.app.agents] + {"/rm": ["done"], "/mode": []}.get(head, ["all"]), "@" + word
        else:
            return ""
        w = word[1:].lower()
        return next((n[len(w):] + " " for n in names if n.lower().startswith(w) and w), "")

    def options(self, before: str) -> list[tuple[str, str]]:
        """(word, description) rows for the menu: commands after "/", agents after "@"."""
        head, _, word = before.rpartition(" ")
        agents = [(a.name, f"{a.backend} · {a.status}") for a in self.app.agents]
        if word.startswith("@") and all(w.startswith("@") for w in head.split()):
            rows, mark = agents + [("all", "all agents")], "@"
        elif word.startswith("/") and (not head or head.startswith("@")):
            rows, mark = list(COMMAND_HELP.items()) + [(n, "skill") for n in sorted(self.app.skills)], "/"
        elif head.startswith("/"):
            cmd, _, given = head.partition(" ")
            rows, mark = self.arg_rows(cmd[1:], given.split()), ""
        else:
            return []
        typed = word[len(mark):].lower()
        return [(mark + name, text) for name, text in rows if name.lower().startswith(typed)]

    def arg_rows(self, cmd: str, given: list[str]) -> list[tuple[str, str]]:
        """What can come next after "/cmd given..."."""
        app = self.app
        agents = [(a.name, f"{a.backend} · {a.status}") for a in app.agents]
        if cmd == "mode" and len(given) == 1:
            a = app.find(given[0])
            return [(m, "current" if m == a.permission_mode else f"{a.backend} mode") for m in BACKENDS[a.backend]] if a else []
        if cmd == "manager-model":
            policy = app.manager_policy
            if given == ["codex"]:
                return [(m, "current" if (policy.backend, policy.model) == ("codex", m) else "Codex") for m in codex_models()]
            if given == ["claude"]:
                return [(m, "current" if (policy.backend, policy.model) == ("claude", m) else "Claude") for m in ("opus", "sonnet")]
            if given not in ([], ["agy"]):
                return []
            names = list(dict.fromkeys([DEFAULT_MODEL, *app.agy_list()]))
            rows = [(n, "current" if (policy.backend, policy.model) == ("agy", n) else
                     "default" if n == DEFAULT_MODEL else "Antigravity") for n in names]
            return rows if given else rows + [(b, "current" if policy.backend == b else f"{label} as the manager")
                                              for b, label in (("claude", "Claude"), ("codex", "Codex"))]
        if given:
            return []
        if cmd in ("stop", "resume", "rm"):
            return agents + [("done", "all finished workers") if cmd == "rm" else ("all", "all agents")]
        if cmd == "mode":
            return agents
        if cmd == "allow":
            return [(a.name, f"{a.backend} · {a.permission_mode}") for a in app.agents if a.status == "waiting" and a.role != "manager"]
        if cmd == "notify":
            return [(v, "send one now" if v == "test" else "current" if (v == "on") == app.limits.notify else f"turn {v}")
                    for v in ("on", "off", "test")]
        if cmd in ("eco", "worktree"):
            now = app.limits.eco if cmd == "eco" else app.limits.worktree
            return [(v, "current" if (v == "on") == now else f"turn {v}") for v in ("on", "off")]
        if cmd in ("budget", "agent-limit"):
            return [(v, "tokens") for v in ("500k", "1m", "2m", "5m")] + [("off", "no limit")]
        if cmd == "open":
            return [(f.relative_to(app.root).as_posix(), "") for f in app.open_choices()]
        return []

    @property
    def menu(self) -> OptionList:
        return self.app.query_one("#suggest", OptionList)

    def suggest(self) -> None:
        row, col = self.cursor_location
        rows = [] if self.text == self.quiet else self.options(self.document.get_line(row)[:col])
        menu = self.menu
        menu.clear_options()
        menu.display = bool(rows)
        for word, text in rows:
            menu.add_option(Option(Text.assemble((f" {word:<28} ", f"bold {ACCENT}"), (text, MUTED)), id=word))
        if rows:
            menu.highlighted = 0
            menu.styles.offset = (0, -min(len(rows) + 2, 8))  # floats above the box: the panes keep their size

    def pick(self) -> None:
        """Replace the word under the cursor with the highlighted row."""
        menu = self.menu
        word = menu.get_option_at_index(menu.highlighted or 0).id
        row, col = self.cursor_location
        start = self.document.get_line(row)[:col].rfind(" ") + 1
        self.replace(word + " ", (row, start), (row, col))
        menu.display = False

    class Send(Message):
        def __init__(self, text: str):
            super().__init__()
            self.text = text

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.sent: list[str] = []
        self.at = 0  # position in sent; len(sent) = the new message
        self.draft = ""
        self.quiet = None  # text recalled from history or dismissed with Esc: no menu for it

    def recall(self, step: int) -> None:
        if self.at == len(self.sent):
            self.draft = self.text
        self.at = max(0, min(len(self.sent), self.at + step))
        self.quiet = self.sent[self.at] if self.at < len(self.sent) else self.draft
        self.load_text(self.quiet)
        self.menu.display = False
        self.move_cursor(self.document.end)

    async def _on_key(self, event: events.Key) -> None:
        row = self.cursor_location[0]
        menu = self.menu
        if menu.display and menu.option_count:
            highlighted = menu.get_option_at_index(menu.highlighted or 0).id
            typed = self.document.get_line(row)[:self.cursor_location[1]].rpartition(" ")[2]
            complete = any(o.id == typed for o in menu.options)  # "/help" + Enter just runs it
            if event.key in ("up", "down", "escape", "tab") or (event.key == "enter" and highlighted != typed and not complete):
                event.stop()
                event.prevent_default()
                if event.key == "up":
                    menu.action_cursor_up()
                elif event.key == "down":
                    menu.action_cursor_down()
                elif event.key == "escape":
                    self.quiet, menu.display = self.text, False
                else:
                    self.pick()
                return
        if (event.key == "up" and row == 0 and self.at > 0) or \
                (event.key == "down" and row == self.document.line_count - 1 and self.at < len(self.sent)):
            event.stop()
            event.prevent_default()
            self.recall(-1 if event.key == "up" else 1)
        elif event.key == "enter":
            event.stop()
            event.prevent_default()
            if self.text.strip():
                self.sent.append(self.text.strip())
                self.at = len(self.sent)
                self.post_message(self.Send(self.text.strip()))
                self.clear()
                menu.display = False
        elif event.key in ("shift+enter", "ctrl+j"):
            event.stop()
            event.prevent_default()
            self.insert("\n")
        else:
            await super()._on_key(event)


class Cards(Static):
    def on_click(self, e: events.Click) -> None:
        self.app.prefill(e.y // CARD_H)


class SessList(Static):
    """Dashboard session table: 1 header line, then 2 lines per agent."""
    def on_click(self, e: events.Click) -> None:
        if e.y >= 1:
            self.app.select((e.y - 1) // 2)


class TabBar(Static):
    """Editor tabs. Click a tab to switch, × to close."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.spans: list[tuple[int, int, int, Path]] = []  # (start, end, close_x, path)

    def show(self, docs: dict[Path, Doc], active: Path | None, dirty: bool) -> None:
        t, self.spans, x = Text(), [], 0
        for p, d in docs.items():
            on = p == active
            is_dirty = dirty if on else d.text != d.saved
            seg = Text(" ")
            seg.append(*badge(p.name))
            seg.append(p.name, style=f"bold {FG}" if on else MUTED)
            if d.by:
                seg.append(f" ✎{d.by[0]}", style=d.by[1])
            seg.append(" ●" if is_dirty else " ", style=YELLOW)
            close_x = x + len(seg.plain)
            seg.append("×", style=RED if on else LINE)
            seg.append(" ")
            if on:
                seg.stylize("on #2d2d2d")
            t.append_text(seg)
            t.append(" ")
            self.spans.append((x, x + len(seg.plain), close_x, p))
            x += len(seg.plain) + 1
        # too many tabs: scroll left ones out so the active tab is always visible
        active_end = next((end for _, end, _, p in self.spans if p == active), 0)
        cut = next((s for s, *_ in self.spans if active_end - s + 2 <= max(self.size.width, 20)), 0)
        if cut:
            t = Text.assemble(("‹ ", BLUE), t[cut:])
            self.spans = [(a - cut + 2, b - cut + 2, c - cut + 2, p) for a, b, c, p in self.spans if a >= cut]
        self.update(t if docs else Text("  no tabs", style=MUTED))

    def on_click(self, e: events.Click) -> None:
        for start, end, close_x, p in self.spans:
            if start <= e.x < end:
                self.app.close_tab(p) if e.x >= close_x else self.app.switch_to(p)
                return


class FileTree(DirectoryTree):
    """Explorer with VS Code-style markers: git status letters and ✎ for files an agent edited."""

    marks: dict[Path, tuple[str, str]] = {}
    ICON_NODE, ICON_NODE_EXPANDED, ICON_FILE = "› ", "⌄ ", ""

    def on_mount(self) -> None:
        self.show_root = False  # the folder name is the header above the tree
        self.guide_depth = 2

    def filter_paths(self, paths):
        return [p for p in paths if p.name not in SKIP_DIRS and not p.name.endswith(".egg-info")]

    def render_label(self, node, base_style, style):
        label = super().render_label(node, base_style, style)
        if not node.allow_expand:
            label = Text.assemble(badge(str(node._label)), label)
        if node.data is not None and (m := self.marks.get(Path(os.path.abspath(node.data.path)))):
            label.append(f" {m[0]}", style=f"bold {m[1]}")
        return label


def clip(s: str, n: int) -> str:
    return s if len(s) <= n else s[:n] + f"… (truncated, {len(s)} chars)"


def stamp(m: dict) -> str:
    return time.strftime("%H:%M", time.localtime(m.get("ts") or time.time()))


class ToolBox(Collapsible):
    """A tool call: collapsed to a one-line summary, input and result inside."""
    def __init__(self, m: dict, who: tuple[str, str] | None):
        self.body = Static("")
        self.who = who
        super().__init__(self.body, title="", collapsed=True)
        self.set(m)

    def set(self, m: dict) -> None:
        arg = next(iter(m["input"].values()), "") if m["input"] else ""
        mark = "…" if m["result"] is None else "✗" if m["error"] else "✓"
        prefix = f"[{self.who[0]}] " if self.who else ""
        summary = f"  → {one_line(m['result'], 50)}" if m["result"] else ""
        # Content, not str: a str is parsed as markup and an argument like "[/x]" would crash the app
        self.title = Content(f"{stamp(m)} {prefix}{mark} {m['name']}  {one_line(arg, 70) if arg else ''}{summary}")
        self.set_class(m["error"], "toolerr")
        txt = Text.assemble(("▸ call\n", f"bold {YELLOW}"), clip(json.dumps(m["input"], ensure_ascii=False, indent=1), 1500))
        if m["result"] is not None:
            c = RED if m["error"] else GREEN
            txt.append("\n◂ error\n" if m["error"] else "\n◂ result\n", style=f"bold {c}")
            txt.append(clip(m["result"], 3000), style=c if m["error"] else "")
        self.body.update(txt)


class AgentMsg(Vertical):
    """Assistant text rendered as Markdown. Streaming re-renders are throttled; plain text if Markdown fails.
    The manager's ```crewtop action block is never shown raw: one collapsed line (summary), expandable to the JSON."""
    FLUSH = 0.25  # seconds between Markdown re-renders (~4/s)

    def __init__(self, m: dict, who):
        super().__init__(classes="msg assistant")
        self.text, self.at, self.timer, self.final = m["text"], 0.0, None, False
        self.head = Static(FeedView.head(m, who))
        self.md = Markdown(self.visible(self.text)[0])
        self.plain = Static("")
        self.plain.display = False
        self.raw = Static("")
        self.act = Collapsible(self.raw, title="Assigning tasks…", collapsed=True, classes="actions")
        self.act.display = False
        if who:
            self.styles.border_left = ("outer", who[1])

    def compose(self) -> ComposeResult:
        yield self.head
        yield self.md
        yield self.plain
        yield self.act

    def on_mount(self) -> None:
        self.flush()

    def visible(self, text: str) -> tuple[str, str, str]:
        """(markdown text without action blocks, collapsible title, collapsible body); title "" when there is no block."""
        parts = split_blocks(text, self.final)
        md = "".join(p[1] for p in parts if p[0] == "text").strip()
        blocks = [p for p in parts if p[0] == "block"]
        if not blocks:
            return md, "", ""
        acts, errs, raws = [], [], []
        for _, raw, closed in blocks:
            raws.append(raw)
            if closed:
                a, e = parse_block(raw)
                acts += a
                errs += e
            elif self.final:
                errs.append("unclosed crewtop block (the reply ended without a closing ``` line): its actions were not run")
        streaming = any(not b[2] for b in blocks) and not self.final
        title = "Assigning tasks…" if streaming else summarize(acts) or "Action block"
        if errs and not streaming:
            title += f"  ⚠ {len(errs)} error{'s' * (len(errs) > 1)}"
        return md, title, "\n".join([*(f"error: {e}" for e in errs), *raws])

    def set_text(self, text: str, final: bool = False) -> None:
        self.text, self.final = text, self.final or final
        if self.timer is None:  # else a flush is already queued and will pick up the latest text
            wait = self.at + self.FLUSH - time.monotonic()
            if wait <= 0 or final:
                self.flush()
            else:
                self.timer = self.set_timer(wait, self.flush)

    def flush(self) -> None:
        self.timer, self.at = None, time.monotonic()
        md, title, body = self.visible(self.text)
        self.act.display = bool(title)
        if title:
            self.act.title, self.raw.display = title, bool(body)
            self.raw.update(Text(body))
        try:
            self.md.display = bool(md) or not title
            self.md.update(md)
        except Exception:  # broken Markdown must never take the feed down
            self.md.display, self.plain.display = False, True
            self.plain.update(Text(md))


ERROR_PREFIXES = ("error", "could not", "process exited")


class FeedView(VerticalScroll):
    """Live feed of every agent plus the commands you typed."""
    MAX = 300

    def on_mount(self) -> None:
        self.widgets: dict[int, object] = {}
        self.order: list[int] = []
        self.anchor()  # stays at the bottom as content grows (also late Markdown renders) until the user scrolls up

    def _make(self, m: dict, who):
        if m["role"] == "tool":
            w = ToolBox(m, who)
            w.add_class("tool")
            return w
        if m["role"] == "assistant":
            return AgentMsg(m, who)
        err = m["role"] == "info" and m["text"].startswith(ERROR_PREFIXES)
        return Static(self._text(m, who), classes=f"msg {m['role']}" + " error" * err)

    @staticmethod
    def head(m: dict, who) -> Text:
        name = (f"● {who[0]}  ", f"bold {who[1]}") if who else ("", "")
        return Text.assemble(name, (stamp(m), MUTED))

    @staticmethod
    def _text(m: dict, who) -> Text:
        r, ts = m["role"], (stamp(m) + " ", MUTED)
        tag = Text(f"[{who[0]}] ", style=f"bold {who[1]}") if who else Text()
        if r == "user":
            return Text.assemble(ts, ("you ", f"bold {CYAN}"), (f"→ {who[0]} " if who else "", MUTED), ("› ", f"bold {CYAN}"), (m["text"], CYAN))
        err = m["text"].startswith(ERROR_PREFIXES)
        return Text.assemble(ts, tag, (f"! {m['text']}", RED) if err else (m["text"], MUTED))

    def upsert(self, m: dict, who=None) -> None:
        w = self.widgets.get(id(m))
        if w is None:
            w = self._make(m, who)
            w.msg = m  # keep m alive: a freed dict's id() is reused and would overwrite this row
            self.widgets[id(m)] = w
            self.order.append(id(m))
            self.mount(w)
            if len(self.order) > self.MAX:
                self.remove_children([self.widgets.pop(k) for k in self.order[:50]])  # one batch, not 50 removals
                self.order = self.order[50:]
        elif isinstance(w, ToolBox):
            w.set(m)
        elif isinstance(w, AgentMsg):
            w.set_text(m["text"])  # only this last widget is touched while streaming
        else:
            w.update(self._text(m, who))
        if m["role"] == "user" and m is not getattr(self, "_jumped", None):  # your own command: back to the bottom
            self._jumped = m
            self.anchor()

    def finish(self, m: dict) -> None:
        """The turn ended: an action block still open is now an error."""
        if isinstance(w := self.widgets.get(id(m)), AgentMsg):
            w.set_text(m["text"], final=True)

    def reset(self) -> None:
        self.remove_children()
        self.widgets, self.order = {}, []


class HelpScreen(ModalScreen[None]):
    def __init__(self, text: str = HELP):
        super().__init__()
        self.text = text

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="dlg wide"):  # scrolls with ↑↓ / PgDn when the terminal is short
            yield Static(Text(self.text))

    def on_mount(self) -> None:
        self.query_one(VerticalScroll).focus()

    def key_escape(self) -> None:
        self.dismiss(None)


class ConfirmScreen(ModalScreen[bool]):
    def __init__(self, text: str):
        super().__init__()
        self.text = text

    def compose(self) -> ComposeResult:
        with Vertical(classes="dlg"):
            yield Static(self.text)
            with Horizontal():
                yield Button("Reload", id="ok", variant="warning")
                yield Button("Cancel", id="no")

    def on_button_pressed(self, e: Button.Pressed) -> None:
        e.stop()
        self.dismiss(e.button.id == "ok")

    def key_escape(self) -> None:
        self.dismiss(False)


class PromptScreen(ModalScreen[str | None]):
    def __init__(self, title: str, value: str = ""):
        super().__init__()
        self.title_, self.value = title, value

    def compose(self) -> ComposeResult:
        with Vertical(classes="dlg"):
            yield Label(self.title_)
            yield Input(value=self.value)

    def on_mount(self) -> None:
        self.query_one(Input).focus()

    def on_input_submitted(self, e: Input.Submitted) -> None:
        self.dismiss(e.value)

    def key_escape(self) -> None:
        self.dismiss(None)


class QuickOpen(ModalScreen[Path | None]):
    """Ctrl+P: fuzzy file finder."""

    def __init__(self, root: Path):
        super().__init__()
        self.root = root
        self.files = list_files(root)
        self.hits: list[Path] = []

    def compose(self) -> ComposeResult:
        with Vertical(classes="dlg wide"):
            yield Input(placeholder="type a file name…  (↑↓ select, Enter open, Esc close)", id="q")
            yield OptionList(id="hits")

    def on_mount(self) -> None:
        self.query_one("#q").focus()
        self.rank("")

    def rank(self, q: str) -> None:
        scored = []
        for p in self.files:
            rel = str(p.relative_to(self.root)) if p.is_relative_to(self.root) else str(p)
            s = fuzzy(q, rel) if q else 0.0
            if s is not None:
                s2 = fuzzy(q, p.name) if q else 0.0
                scored.append(((s2 + 5) if s2 is not None else s, rel, p))  # basename matches win
        scored.sort(key=lambda x: (-x[0], x[1]))
        self.hits = [p for _, _, p in scored[:15]]
        ol = self.query_one("#hits", OptionList)
        ol.clear_options()
        ol.add_options([Text(r) for _, r, _ in scored[:15]] or [Text("(no match)", style=MUTED)])
        if self.hits:
            ol.highlighted = 0

    def on_input_changed(self, e: Input.Changed) -> None:
        self.rank(e.value.strip())

    def on_key(self, e: events.Key) -> None:
        ol = self.query_one("#hits", OptionList)
        if e.key == "down":
            ol.action_cursor_down()
        elif e.key == "up":
            ol.action_cursor_up()
        else:
            return
        e.stop()

    def on_input_submitted(self, e: Input.Submitted) -> None:
        i = self.query_one("#hits", OptionList).highlighted
        self.dismiss(self.hits[i] if self.hits and i is not None and i < len(self.hits) else None)

    def on_option_list_option_selected(self, e: OptionList.OptionSelected) -> None:
        self.dismiss(self.hits[e.option_index] if e.option_index < len(self.hits) else None)

    def key_escape(self) -> None:
        self.dismiss(None)


class NewAgentScreen(ModalScreen[dict | None]):
    def __init__(self, skills: dict[str, dict], cwd: str | None = None):
        super().__init__()
        self.skills = skills
        self.cwd = cwd or os.getcwd()

    def compose(self) -> ComposeResult:
        with Vertical(classes="dlg"):
            yield Label("New agent")
            yield Label("", id="err")
            yield Input(placeholder="name (defaults to the skill name)", id="name")
            yield Select([(b, b) for b in BACKENDS], value="claude", allow_blank=False, id="backend")
            yield Select([(f"{k} — {v.get('description', '')}", k) for k, v in self.skills.items()],
                         prompt="no skill (plain agent)", id="skill")
            yield Input(value=self.cwd, placeholder="working directory", id="cwd")
            yield Input(placeholder="model (empty = default; claude: sonnet/opus/haiku · agy: gemini-4-neon-high ...)", id="model")
            yield Select([(m, m) for m in BACKENDS["claude"]], value=BACKENDS["claude"][0], allow_blank=False, id="perm")
            yield Input(placeholder="initial prompt (optional)", id="prompt")
            with Horizontal():
                yield Button("Create", id="ok", variant="success")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self.query_one("#name").focus()

    def _perm_for(self, backend: str, want: str | None = None) -> None:
        perm, opts = self.query_one("#perm", Select), BACKENDS[backend]
        perm.set_options([(m, m) for m in opts])
        perm.value = want if want in opts else opts[0]

    def on_select_changed(self, e: Select.Changed) -> None:
        if e.select.id == "backend":  # keep the chosen mode if the new backend knows it
            self._perm_for(e.value, self.query_one("#perm", Select).value)
        elif e.select.id == "skill" and isinstance(e.value, str):  # a skill pre-fills backend/model/mode
            sk = self.skills[e.value]
            if sk.get("backend") in BACKENDS:
                self.query_one("#backend", Select).value = sk["backend"]
                self._perm_for(sk["backend"], sk.get("permission_mode"))
            elif sk.get("permission_mode"):
                self._perm_for(self.query_one("#backend", Select).value, sk["permission_mode"])
            if sk.get("model"):
                self.query_one("#model", Input).value = sk["model"]

    def on_input_submitted(self, e: Input.Submitted) -> None:
        if e.input.id == "prompt":
            self._ok()
        else:  # Enter moves to the next text field (the Selects are skipped)
            nxt = {"name": "cwd", "cwd": "model", "model": "prompt"}[e.input.id]
            self.query_one(f"#{nxt}").focus()

    def on_button_pressed(self, e: Button.Pressed) -> None:
        e.stop()
        self._ok() if e.button.id == "ok" else self.dismiss(None)

    def key_escape(self) -> None:
        self.dismiss(None)

    def _ok(self) -> None:
        g = lambda i: self.query_one(f"#{i}", Input).value.strip()  # noqa: E731
        skill = self.query_one("#skill", Select).value
        skill = skill if isinstance(skill, str) else None
        name = (g("name") or skill or "").replace(" ", "-")  # names are addressed as @name
        folder = (Path(self.cwd) / Path(g("cwd") or ".").expanduser()).resolve()
        if not name or not folder.is_dir():
            msg = "Name cannot be empty" if not name else "No such folder: " + g("cwd")
            self.query_one("#err", Label).update(Text("⚠ " + msg, style=f"bold {RED}"))
            return
        self.dismiss({"name": name, "cwd": str(folder), "model": g("model"), "backend": self.query_one("#backend", Select).value,
                      "permission_mode": self.query_one("#perm", Select).value, "skill": skill, "prompt": g("prompt")})


# --- app ---------------------------------------------------------------
class CrewtopApp(ManagerCore, App):
    CSS = f"""
    Screen {{ background: ansi_default; color: {FG}; }}
    * {{ scrollbar-size: 1 1; }}
    #top {{ height: 1; background: ansi_default; color: {MUTED}; }}
    #toolbar {{ height: 1; background: ansi_default; }}
    #toolbar Button {{ margin-right: 1; min-width: 0; }}
    #status {{ height: 1; background: {ACCENT}; color: {BG}; }}
    #main {{ height: 1fr; }}
    #explorer {{ width: 28; border-right: solid {LINE}; background: ansi_default; }}
    #explorer-head {{ height: 1; padding: 0 2; color: {MUTED}; text-style: bold; }}
    #explorer-root {{ height: 1; padding: 0 1; color: {FG}; text-style: bold; background: #262626; }}
    #tree {{ background: ansi_default; color: {FG}; scrollbar-size: 0 1; padding: 0 0 0 1; }}
    #tree > .tree--guides, #tree:focus > .tree--guides {{ color: {LINE}; }}
    #tree > .tree--guides-hover, #tree > .tree--guides-selected {{ color: {MUTED}; }}
    #tree > .tree--cursor, #tree:focus > .tree--cursor {{ background: #37373d; color: {FG}; text-style: none; }}
    #tree > .directory-tree--folder, #tree > .directory-tree--file {{ text-style: none; }}
    #tree > .directory-tree--extension {{ text-style: none; }}
    #tree > .directory-tree--hidden {{ color: {MUTED}; text-style: none; }}
    #center {{ width: 1fr; }}
    #tabbar {{ height: 1; background: ansi_default; overflow: hidden; }}
    #crumbs {{ height: 1; color: {MUTED}; background: ansi_default; padding: 0 1; border-bottom: none; }}
    #editor {{ height: 1fr; border: none; padding: 0; }}
    #diffbox {{ height: 1fr; border: round {LINE}; border-title-color: {ACCENT}; background: ansi_default; display: none; }}
    #side {{ width: 44%; min-width: 46; max-width: 96; }}
    #cardsbox {{ height: 40%; border: round {LINE}; border-title-color: {ACCENT}; background: ansi_default; }}
    #feed {{ height: 1fr; border: round {LINE}; border-title-color: {ACCENT}; padding: 0 1; background: ansi_default; }}
    #msg {{ height: auto; min-height: 3; max-height: 9; border: round {LINE}; border-title-color: {ACCENT}; background: ansi_default; }}
    #usage {{ height: 8; display: none; }}
    #usage.show {{ display: block; }}
    #usage.dashed {{ display: none; }}  /* the dashboard has its own token panels */
    #suggest {{ display: none; overlay: screen; width: 100%; height: auto; max-height: 8; border: round {ACCENT}; background: #262626; padding: 0; }}
    #suggest > .option-list--option-highlighted {{ background: #37373d; }}
    #graph {{ width: 1fr; border: round {LINE}; border-title-color: {ACCENT}; background: ansi_default; }}
    #breakdown {{ height: 100%; width: 44; border: round {LINE}; border-title-color: {ACCENT}; background: ansi_default; }}
    #all {{ height: 100%; width: 42; border: round {LINE}; border-title-color: {ACCENT}; background: ansi_default; }}
    #office {{ display: none; width: 35%; border: round {LINE}; border-title-color: {ACCENT}; background: ansi_default; }}
    #main.office #office {{ display: block; }}
    #dash {{ display: none; height: 1fr; }}
    #main.dash #dash {{ display: block; }}
    #main.dash #explorer, #main.dash #center, #main.dash #side {{ display: none; }}
    #d-ctx {{ height: 7; border: round {LINE}; border-title-color: {ACCENT}; background: ansi_default; }}
    #d-rate {{ width: 1fr; }}
    #d-ctxbars {{ width: 58; }}
    #d-mid {{ height: 8; }}
    #d-quota {{ height: 100%; width: 1fr; border: round {LINE}; border-title-color: {ACCENT}; background: ansi_default; }}
    #d-tok {{ height: 100%; width: 1fr; border: round {LINE}; border-title-color: {ACCENT}; background: ansi_default; }}
    #d-proj {{ height: 100%; width: 1fr; border: round {LINE}; border-title-color: {ACCENT}; background: ansi_default; }}
    #d-sess {{ height: auto; min-height: 5; max-height: 45%; border: round {LINE}; border-title-color: {ACCENT}; background: ansi_default; }}
    #d-detail {{ height: 1fr; border: round {LINE}; border-title-color: {ACCENT}; background: ansi_default; }}
    #d-head {{ height: 2; }}
    #d-kids {{ width: 42; }}
    #d-tl {{ width: 1fr; }}
    #main.agents #explorer, #main.agents #center {{ display: none; }}
    #main.agents #side {{ width: 1fr; }}
    #main.zen #explorer, #main.zen #side {{ display: none; }}
    #main.noexp #explorer {{ display: none; }}
    #msg:focus, #cardsbox:focus-within, #feed:focus-within {{ border: round {ACCENT}; }}
    .msg {{ height: auto; margin-bottom: 1; padding: 0 1; border-left: outer {MUTED}; }}
    .user {{ border-left: outer {ACCENT}; background: #33302e; }}
    .info {{ border-left: outer {LINE}; }}
    .error {{ border-left: outer {RED}; }}
    .assistant Markdown {{ padding: 0; margin: 0; background: ansi_default; }}
    .assistant MarkdownBlock:last-child {{ margin-bottom: 0; }}
    .tool {{ border: none; border-left: outer {LINE}; padding: 0; color: {MUTED}; background: ansi_default; }}
    .toolerr {{ border-left: outer {RED}; color: {RED}; }}
    CollapsibleTitle {{ color: {MUTED}; background: ansi_default; padding: 0 1; }}
    .toolerr CollapsibleTitle {{ color: {RED}; }}
    ModalScreen {{ align: center middle; }}
    .dlg {{ width: 70; height: auto; max-height: 96%; overflow-y: auto; border: round {ACCENT}; background: ansi_default; padding: 1 2; }}
    .wide {{ width: 110; }}
    .dlg Horizontal {{ height: auto; }}
    #hits {{ height: 16; background: ansi_default; }}
    TextArea .text-area--suggestion {{ color: {MUTED}; text-style: italic; }}
    /* small terminals (Windows Terminal opens at 120x30): give the room to the editor / session table */
    .-short #usage.show, .-short #d-ctx {{ display: none; }}
    .-short .dlg {{ padding: 0 1; max-height: 100%; }}
    .-narrow #explorer {{ width: 24; }}
    .-narrow #side {{ width: 44%; min-width: 40; }}
    .-tiny #explorer, .-mini #explorer {{ display: none; }}
    .-mini #side {{ display: none; }}  /* F7 shows the agents */
    .-mini #main.agents #side {{ display: block; }}
    """
    BINDINGS = [
        Binding("f1", "help", priority=True), Binding("f2", "new", priority=True), Binding("f3", "mgr", priority=True),
        Binding("f5", "usage", priority=True), Binding("f6", "web", priority=True), Binding("f7", "layout", priority=True), Binding("f8", "allow", priority=True), Binding("f4", "dash", priority=True),
        Binding("alt+up", "sel(-1)", priority=True), Binding("alt+down", "sel(1)", priority=True),
        Binding("ctrl+s", "save", priority=True),
        Binding("ctrl+p", "quick_open", priority=True), Binding("ctrl+f", "find", priority=True),
        Binding("ctrl+g", "goto", priority=True), Binding("ctrl+w", "close_tab", priority=True),
        Binding("o", "office", "Office"), Binding("h", "toggle_stopped", "Show stopped"), Binding("ctrl+r", "reload", "Reload", priority=True), Binding("ctrl+b", "toggle_explorer", priority=True), Binding("ctrl+d", "diff", priority=True),
    ]
    ENABLE_COMMAND_PALETTE = False
    HORIZONTAL_BREAKPOINTS = [(0, "-mini"), (80, "-tiny"), (100, "-narrow"), (150, "-normal")]
    VERTICAL_BREAKPOINTS = [(0, "-short"), (42, "-tall")]

    def __init__(self, demo: bool = False, store: Path = STORE, scenario: str = "team", web_port: int | None = None):
        super().__init__()
        self.register_theme(THEME)
        self.spin = 0
        self.theme = "crewtop"
        self.demo, self.store, self.scenario = demo, store, scenario
        self.limits = Limits(store, persist=not demo)
        Agent.context_windows = self.limits.context_windows
        self.web_port, self.web, self.web_runner, self.web_url = web_port, None, None, ""  # web panel inside this process (web/server.py)
        from .workspace import Workspace
        self.workspace = Workspace(Path.cwd(), store)
        from .manager_policy import ManagerPolicy
        self.manager_policy = ManagerPolicy(self, store)
        self.root = self.workspace.path
        self.auto: dict[str, int] = {}  # manager id → report-triggered turns since the user last spoke
        self.pending: dict[str, set[str]] = {}  # manager name → worker ids with an unreported result
        self.agents: list[Agent] = []
        self.show_stopped = False  # old (stopped) sessions are hidden in the card list until toggled with h
        self.adapters: dict[str, AgentAdapter] = {}
        self.docs: dict[Path, Doc] = {}
        self.file: Path | None = None
        self.snap: dict[Path, str] = {}  # file content just before an agent's edit tool ran
        self.touched: dict[Path, tuple[str, str]] = {}
        self.last_find = ""
        self.close_warned: Path | None = None
        self.save_warned: Path | None = None
        self.quit_warned = 0.0
        self.layout = 0
        self.ticks, self.net_rate = 0, 0
        self.dash = False  # abtop-style dashboard (F4)
        self.sel = 0  # selected agent in the dashboard
        self.quota: dict[str, dict] = {"claude": {}, "agy": {}}  # name → (used 0..1, resets_at epoch) per window
        self.quota_at = 0.0
        self.codex_q = ([], None, "no codex session data yet")  # quota.codex_source()
        self.gitinfo: dict[str, tuple[str, int, int]] = {}  # cwd → (branch, new files, modified files)
        self.skills: dict[str, dict] = {}
        self._tasks: set[asyncio.Task] = set()
        self._closing = False
        self._snaps: dict[str, tuple] = {}  # last rendered snapshot per tick-refreshed section

    # -- helpers
    def show_root_name(self) -> None:
        self.query_one("#explorer-root", Static).update(Text(f"⌄ {self.root.name.upper()}", no_wrap=True, overflow="ellipsis"))

    def workspace_switched(self) -> None:
        self.root = self.workspace.path
        try:
            self.query_one("#tree", FileTree).path = str(self.root)
            self.show_root_name()
        except NoMatches:
            pass
        self.refresh_ui()

    def spawn(self, coro) -> None:
        t = asyncio.create_task(coro)
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    def save(self, a: Agent) -> None:
        if not self.demo:
            a.project = a.project or str(self.root)
            a.save(self.store)

    def who(self, a: Agent) -> tuple[str, str]:
        return a.name, PALETTE[self.agents.index(a) % len(PALETTE)]

    def find(self, name: str) -> Agent | None:
        n = name.lower()
        exact = [a for a in self.agents if a.name.lower() == n]
        pre = [a for a in self.agents if a.name.lower().startswith(n)]
        return exact[0] if exact else pre[0] if len(pre) == 1 else None

    @property
    def manager(self) -> Agent | None:
        return next((a for a in self.agents if a.role == "manager"), None)

    def adapter(self, a: Agent) -> AgentAdapter:
        if a.id not in self.adapters:
            cb = lambda ev, a=a: self.handle(a, ev)  # noqa: E731
            cls = {"agy": AgyAdapter, "codex": CodexAdapter}.get(a.backend, ClaudeCodeAdapter)
            self.adapters[a.id] = DemoAdapter(a, cb, deny=a.name == "migrator") if self.demo else cls(a, cb)
        return self.adapters[a.id]

    def notify(self, message: str, *, markup: bool = False, **kw) -> None:
        super().notify(message, markup=markup, **kw)  # messages contain file names and errors, never markup

    def feed_upsert(self, m: dict, who=None) -> None:
        try:
            self.query_one(FeedView).upsert(m, who)
        except NoMatches:  # the UI is being torn down while a background task still reports
            pass

    def say(self, text: str) -> None:
        """A note from crewtop itself in the feed."""
        self.feed_upsert({"role": "info", "text": text})

    def replay(self, last: int = 12) -> None:
        """Show the end of every saved conversation after a restart."""
        for a in self.agents:
            shown = [m for m in a.messages if not m.get("report")][-last:]
            if shown:
                self.say(f"— {a.name}: last {len(shown)} messages from the previous session —")
            for m in shown:
                self.feed_upsert(m, self.who(a))

    # -- layout
    def compose(self) -> ComposeResult:
        yield Static(id="top")
        with Horizontal(id="toolbar"):
            for i, label, var in (("new", "＋ Agent F2", "success"), ("mgr", "♛ Manager F3", "warning"), ("stop", "■ Stop", "error"),
                                  ("rm", "✕ Remove", "error"), ("dash", "▦ Dashboard F4", "primary"), ("help", "? Help F1", "default")):
                yield TB(label, id=f"b-{i}", variant=var, compact=True)
        with Horizontal(id="main"):
            with Vertical(id="dash"):
                with Horizontal(id="d-ctx"):
                    yield Static(id="d-rate")
                    yield Static(id="d-ctxbars")
                with Horizontal(id="d-mid"):
                    yield Static(id="d-quota")
                    yield Static(id="d-tok")
                    yield Static(id="d-proj")
                with VerticalScroll(id="d-sess", can_focus=False):
                    yield SessList(id="d-rows")
                with Vertical(id="d-detail"):
                    yield Static(id="d-head")
                    with Horizontal():
                        yield Static(id="d-kids")
                        yield Static(id="d-tl")
            with Vertical(id="explorer"):
                yield Static("EXPLORER", id="explorer-head")
                yield Static(id="explorer-root")
                yield FileTree(str(self.root), id="tree")
            with Vertical(id="center"):
                yield TabBar(id="tabbar")
                yield Static(id="crumbs")
                yield CodeArea(PLACEHOLDER, id="editor", show_line_numbers=True, read_only=True)
                with VerticalScroll(id="diffbox"):
                    yield Static(id="diff")
            with Vertical(id="side"):
                with VerticalScroll(id="cardsbox"):
                    yield Cards(id="cards")
                yield FeedView(id="feed")
            yield OfficeView(id="office")
        yield OptionList(id="suggest")
        yield MsgInput(id="msg", soft_wrap=True)
        with Horizontal(id="usage"):
            yield Static(id="graph")
            yield Static(id="breakdown")
            yield Static(id="all")
        yield Static(id="status")

    def on_resize(self) -> None:
        self.call_after_refresh(self.show_tabs)  # which tabs fit depends on the width

    def on_mount(self) -> None:
        for sel, title in (("#cardsbox", "◈ agents"), ("#feed", "✦ live feed"), ("#office", "▣ office"),
                           ("#editor", "editor"), ("#diffbox", "± agent change"), ("#breakdown", "▮ usage (total)"),
                           ("#all", "tokens / agent"), ("#d-ctx", "¹context"), ("#d-quota", "²quota"), ("#d-tok", "³tokens"),
                           ("#d-proj", "⁴projects"), ("#d-sess", "⁵sessions  (alt+↑↓ / click: select)"), ("#d-detail", "selected agent"),
                           ("#msg", "❯ command  (manager delegates · @name task · @all everyone · Enter send · Shift+Enter newline)")):
            self.query_one(sel).border_title = title
        self.set_interval(0.15, self.spin_star)
        self.set_interval(1, self.check_notify)
        self.show_root_name()
        base = TextAreaTheme.get_builtin_theme("vscode_dark")  # same colours, but no background → the terminal shows through
        ed = self.query_one("#editor", TextArea)
        ed.register_theme(TextAreaTheme(name="clear", base_style=Style(color="#cccccc"), gutter_style=Style(color="#6e7681"),
                                        cursor_line_style=Style(bgcolor="#262220"), cursor_line_gutter_style=Style(color="#cccccc", bgcolor="#262220"),
                                        selection_style=base.selection_style, cursor_style=base.cursor_style, syntax_styles=base.syntax_styles))
        ed.theme = "clear"
        self.skills = load_skills(self.store)
        saved = [] if self.demo else Agent.load_all(self.store)
        self.agents = [a for a in saved if a.belongs_to(self.root)]
        self.replay()
        if others := sorted({a.project or a.cwd for a in saved if a not in self.agents}):
            self.say(f"{len(saved) - len(self.agents)} agent(s) saved in other folders, not loaded here: {', '.join(others[:5])}")
        if self.demo:
            self.seed_demo()
        elif not self.agents:
            self.say("Welcome. Press F3 to create an agy manager, then describe the work: it starts the sub-agents. F2 for a manual agent. /help")
        self.set_interval(1, self.tick)
        if self.web_port is not None:
            self.spawn(self.start_web())
        self.refresh_ui()
        self.show_tabs()
        self.spawn(self.refresh_git())
        self.query_one("#msg").focus()

    def seed_demo(self) -> None:
        root = str(self.root)
        if self.scenario == "none":  # empty workspace (tests)
            return
        soon = time.time()
        self.quota = {"claude": {"five_hour": (0.29, soon + 10800), "seven_day": (0.62, soon + 400000)},
                      "agy": {"five_hour": (0.01, soon + 17000), "seven_day": (0.06, soon + 170000)}}
        self.quota_at = soon - 10
        if self.scenario == "team":  # one Opus manager that starts its own workers
            for name in ("pyproject.toml", "crewtop/parser.py", "README.md", "crewtop/manager.py"):  # tabs so the editor isn't empty
                self.open_file(self.root / name)
            m = Agent(name="manager", cwd=root, backend=self.manager_policy.backend, model=self.manager_policy.model, role="manager", status="idle")
            m.ctx_tokens, m.cost = 8000, 0.05
            self.agents.append(m)
            self.set_timer(0.5, lambda: self.spawn(self.command("Refactor the auth module and write tests for the parser")))
            return
        specs = [("api-refactor", "sonnet", "Refactor the auth module"), ("test-writer", "haiku", "Write tests for parser.py"),
                 ("docs", "opus", "Update the README"), ("migrator", "sonnet", "Migrate the DB schema")]
        for i, (n, mod, prompt) in enumerate(specs):
            a = Agent(name=n, cwd=root, model=mod, status="idle", backend="agy" if n == "test-writer" else "claude")
            a.ctx_tokens, a.tokens["output"], a.cost = 20000 * (i + 1), 1500 * (i + 1), 0.03 * (i + 1)
            a.tokens["cache_read"] = 40000 * (i + 1)
            self.agents.append(a)
            self.set_timer(0.3 + i * 0.7, lambda n=n, p=prompt: self.spawn(self.command(f"@{n} {p}")))

    # -- commands from the single input
    async def command(self, text: str) -> None:
        self.feed_upsert({"role": "user", "text": text})
        head, _, arg = text[1:].partition(" ") if text.startswith("/") else ("", "", "")
        if head in COMMANDS:
            await self.run_command(head, arg.strip())
            return
        if re.fullmatch(r"[\w-]+", head) and head not in self.skills:  # a typo must not cost a turn of every agent
            near = difflib.get_close_matches(head, [*COMMANDS, *self.skills], 1)
            self.say(f"No such command: /{head}." + (f" Did you mean /{near[0]}?" if near else " /help")
                     + f" If it is the agent's own command: @name /{head}")
            return
        names = []
        while text.startswith("@"):
            tok, _, text = text.partition(" ")
            names.append(tok[1:])
            text = text.lstrip()
        if not self.agents:
            self.say("No agents — press F3 for a manager or F2 for an agent.")
            return
        if not text:
            self.say("Empty message. Example: @name task")
            return
        everyone = any(n.lower() == "all" for n in names)
        targets = []
        for n in names:
            if n.lower() == "all":
                continue
            a = self.find(n)
            if a is None:
                many = [x.name for x in self.agents if x.name.lower().startswith(n.lower())]
                self.say(f"@{n} matches several agents: {', '.join(many)}" if many else
                         f"No such agent: @{n} (agents: {', '.join(x.name for x in self.agents)})")
                return
            if a not in targets:
                targets.append(a)
        if everyone:
            targets = list(self.agents)
        elif not names:  # no @ → the manager coordinates; without one, everybody gets it
            targets = [self.manager] if self.manager else list(self.agents)
        for a in targets:
            if a.role == "manager":
                self.auto[a.id] = 0  # the user spoke: reset the auto-turn budget
            self.spawn(self.submit(a, text))

    async def run_command(self, head: str, arg: str) -> None:
        if head in ("manager-model", "mode", "open") and not arg.strip():
            box = self.query_one("#msg", MsgInput)
            box.load_text(f"/{head} ")
            box.move_cursor(box.document.end)
            box.quiet = None
            box.suggest()
            return
        if head == "manager-model":
            try:
                backend, sep, model = arg.partition(" ")
                if arg.strip() in DEFAULTS:  # the backend alone: its default model
                    backend, sep, model = arg.strip(), " ", DEFAULTS[arg.strip()]
                self.manager_policy.update({"backend": backend, "model": model} if sep else {"model": arg})
                self.say(f"Manager model: {arg} (from the next turn)")
            except (ValueError, OSError) as e:
                self.say(str(e))
        elif head == "compact":
            if not self.manager:
                self.say("No manager to compact")
            else:
                try:
                    await self.manager_policy.compact(self.manager)
                except ValueError as e:
                    self.say(str(e))
        elif head == "new":
            self.action_new()
        elif head == "help":
            self.action_help()
        elif head == "code":
            self.action_layout()
        elif head == "clear":
            self.query_one(FeedView).reset()
        elif head == "manager":
            self.action_mgr()
        elif head == "agent-limit":
            try:
                if arg and (limit := parse_amount(arg)) != self.limits.agent_limit:
                    self.limits.agent_limit = limit
                    self.limits.save()
                    for worker in self.agents:
                        paused = worker.limit_paused
                        if worker.status == "stopped" and not paused:
                            continue
                        if not self.check_between_turns(worker) and paused:
                            self.next_task(worker)
                    self.refresh_ui()
                self.say(f"Token limit per worker: {self.limits.agent_limit or 'off'}")
            except (ValueError, OSError):
                self.say("Usage: /agent-limit 500k|2m|off")
        elif head == "budget":
            try:
                if arg:
                    self.limits.budget = parse_amount(arg)
                    self.limits.save()
                    for name in list(self.pending):
                        self.flush_reports(name)
                self.say(f"Token budget: {self.limits.budget or 'off'}; used since start: {self.spent:,}")
            except (ValueError, OSError):
                self.say("Usage: /budget 500k|2m|off")
        elif head == "worktree":
            if arg in ("on", "off"):
                self.limits.worktree = arg == "on"
                self.limits.save()
            elif arg:
                self.say("Usage: /worktree on|off")
                return
            self.say(f"Separate git worktree per new worker: {'on' if self.limits.worktree else 'off'}")
        elif head == "eco":
            if arg in ("on", "off"):
                self.limits.eco = arg == "on"
                self.limits.save()
            elif arg:
                self.say("Usage: /eco on|off")
                return
            self.say("Eco mode on: up to 3 workers, 4 automatic turns, a bloated agent restarts with the project notes."
                     if self.limits.eco else "Eco mode off.")
            self.refresh_ui()
        elif head == "allow":
            await self.allow(arg.strip().lstrip("@"))
        elif head == "notify":
            if arg == "test":
                self.ring("crewtop", "Notifications work.")
                self.say("Sent a test notification.")
                return
            if arg in ("on", "off"):
                self.limits.notify = arg == "on"
                self.limits.save()
            elif arg:
                self.say("Usage: /notify on|off|test")
                return
            self.say("Notifications on." if self.limits.notify else "Notifications off.")
        elif head == "open":
            p = (self.root / arg).resolve() if arg else None
            self.open_file(p) if p and p.is_file() else self.say("Usage: /open path/file.py")
        elif head == "mode":
            await self.set_mode(arg)
        elif head == "rm":
            idle = ("idle", "stopped", "error", "waiting")
            targets = [a for a in self.agents if a.role != "manager" and a.status in idle] if arg == "done" \
                else [a] if arg and (a := self.find(arg)) else []
            if not targets:
                self.say("Usage: /rm name|done")
            for a in targets:
                await self.remove_agent(a)
            self.refresh_ui()
        else:  # stop / resume
            targets = self.agents if arg == "all" else [a] if arg and (a := self.find(arg)) else []
            if not targets:
                self.say(f"Usage: /{head} name|all")
                return
            for a in targets:
                if head == "stop":
                    await self.stop_agent(a)
                elif await self.continue_agent(a):
                    self.say(f"{a.name}: granted {self.limits.agent_limit:,} more tokens.")
                    self.refresh_ui()
                else:
                    await self.restart(a)

    async def remove_agent(self, a: Agent) -> None:
        await self.stop_agent(a)
        self.agents.remove(a)
        self.adapters.pop(a.id, None)
        if not self.demo:
            a.delete_file(self.store)

    async def set_mode(self, arg: str) -> None:
        """/mode name mode: how a user grants an agent that is `waiting` the permission it lacks."""
        name, _, mode = arg.partition(" ")
        a = self.find(name) if name else None
        if a is None or mode.strip() not in BACKENDS[a.backend]:
            self.say(f"Usage: /mode name mode   ({a.name}: {' | '.join(BACKENDS[a.backend])})" if a else "Usage: /mode name mode")
            return
        if a.status == "working":
            self.say(f"{a.name} is working; wait for it to finish or /stop {a.name} first.")
            return
        a.permission_mode = mode.strip()
        if a.id in self.adapters:
            await self.stop_agent(a)  # the mode is a start-up flag: the next message starts it again with the same session
        self.save(a)
        self.say(f"{a.name} is now in {a.permission_mode} mode. To continue where it left off: @{a.name} continue")

    # -- events from adapters
    def handle(self, a: Agent, ev: Event) -> None:
        if ev.kind == "quota":
            self.quota["claude"], self.quota_at = ev.data["windows"], time.time()
            return
        before = a.total_tokens
        m = a.apply(ev)
        self.count_tokens(a, before)
        if self._closing or a not in self.agents:  # /rm: a late exit event must not save the deleted session again
            return
        if ev.kind == "result":
            self.check_agent_limit(a)
        if self.web:
            self.web.on_event(a, ev, m)
        if self.manager_policy.consume(a, ev):
            self.save(a)
            self.refresh_ui()
            return
        if ev.kind in ("result", "exit"):
            self.save(a)
            if (last := next((x for x in reversed(a.messages) if x["role"] == "assistant"), None)) and "```crewtop" in last["text"]:
                try:
                    self.query_one(FeedView).finish(last)
                except NoMatches:
                    pass
            if ev.kind == "result":
                self.next_task(a)
        if ev.kind == "result" and a.role == "manager" and a.status != "error":
            a._manager_actions = True
            self.spawn(self.run_actions(a))
        if a.parent and (ev.kind == "result" or ev.kind == "exit"):
            if a.status != "stopped":
                self.pending.setdefault(a.parent, set()).add(a.id)
            self.flush_reports(a.parent)
        if ev.kind == "result" and a.status == "waiting":
            mode = NEXT_MODE[a.backend].get(a.permission_mode) if a.role != "manager" else None
            self.say(f"{a.name} is waiting for permission. " + (f"F8 allows it ({mode}) and continues." if mode
                     else f"See /mode {a.name} for the other modes."))
        if m:
            self.feed_upsert(m, self.who(a))
            if m["role"] == "tool" and m["name"] in EDIT_TOOLS:
                if fp := next((m["input"][k] for k in PATH_KEYS if k in m["input"]), None):
                    self.on_agent_edit(a, Path(os.path.abspath(fp)), m)
        if ev.kind != "text":  # text deltas are frequent; the 1s tick refreshes the panels
            self.refresh_ui()

    def on_agent_edit(self, a: Agent, p: Path, m: dict) -> None:
        """Snapshot the file before the edit tool runs; open it (with a diff) once it succeeded."""
        if m["result"] is None:
            try:
                self.snap[p] = p.read_text(encoding="utf-8") if p.is_file() else ""
            except (OSError, ValueError):
                pass
        elif not m["error"]:
            self.touched[p] = self.who(a)
            self.open_file(p, follow=True, by=self.who(a), before=self.snap.pop(p, None))
            self.spawn(self.refresh_git())

    async def submit(self, a: Agent, text: str, attachments: list[dict] | None = None) -> None:
        from . import uploads
        m = a.add_message(role="user", text=text)
        if attachments:
            m["attachments"], m["upload_files"] = uploads.public(attachments), attachments
        if text.startswith(REPORT_TAG):
            m["report"] = True  # replay/task display skip these by field, not by wording
        if (sent := expand(text, self.skills)) is not None:  # "/review ..." → skill prompt
            m["send"] = sent
        if (m := self.queue_task(a, m)) is None:
            self.refresh_ui()
            return
        await self.deliver(a, m)

    async def deliver(self, a: Agent, m: dict) -> None:
        a._delivering = True
        try:
            await self.manager_policy.prepare(a)
            await self.eco_before(a, m)
            ad = self.adapter(a)
            await self.manager_policy.before(a, m, ad)
            if not ad.running:
                await ad.start(resume=a.session_id)
            a.status = "working"
            self.refresh_ui()
            from .uploads import deliver
            from .workspace import manager_message
            await deliver(ad, manager_message(a, m.get("send", m["text"]), self.workspace), m.get("upload_files", []))
            self.manager_policy.after(a, m)
        except Exception as e:  # missing CLI / bad cwd / broken pipe / anything else: never leave the agent stuck "working"
            a.status = "error"
            info = a.add_message(role="info", text=f"could not talk to agent: {e}")
            self.feed_upsert(info, self.who(a))
            self.notify(f"{a.name}: {e}", severity="error")
        finally:
            a._delivering = False
        self.save(a)
        self.refresh_ui()

    # -- editor: tabs, files, diff
    @property
    def editor(self) -> TextArea:
        return self.query_one("#editor", TextArea)

    @property
    def dirty(self) -> bool:
        return self.file is not None and self.editor.text != self.docs[self.file].saved

    def _stash(self) -> None:
        """Remember the live buffer + cursor of the active doc before switching away."""
        if self.file in self.docs:
            d = self.docs[self.file]
            ed = self.editor
            d.text, d.cursor, d.history = ed.text, tuple(ed.cursor_location), ed.history
            ed.history = EditHistory(d.history.max_checkpoints, d.history.checkpoint_timer, d.history.checkpoint_max_characters)

    def open_file(self, p: Path, follow: bool = False, by=None, before: str | None = None) -> None:
        p = Path(os.path.abspath(p))
        try:
            if p.stat().st_size > 1_000_000:
                raise ValueError("file is larger than 1 MB")
            text = p.read_text(encoding="utf-8")
            newline = "\r\n" if b"\r\n" in p.read_bytes() else "\n"
        except (OSError, ValueError) as e:
            self.notify(f"Could not open: {e}", severity="error")
            return
        doc, mtime = self.docs.get(p), p.stat().st_mtime_ns
        if doc and follow:
            live = self.editor.text if p == self.file else doc.text
            if live != doc.saved:  # the user has unsaved work here: never overwrite it
                self.notify(f"An agent changed {p.name}; you have unsaved changes, so I left it alone.", severity="warning")
                doc.mtime = mtime  # already told
                return
        if doc is None:
            doc = self.docs[p] = Doc(p, text, text)
        else:
            if text != doc.text:
                doc.history = None  # undo steps of the old content don't fit the new one
            doc.text = doc.saved = text
        doc.newline, doc.mtime = newline, mtime
        if by:
            doc.by, doc.before = by, before
        if follow and self.dirty and p != self.file:
            self.show_tabs()  # don't pull the user away from a file they are typing in
            return
        self.switch_to(p, reload=True)

    def switch_to(self, p: Path, reload: bool = False) -> None:
        if p not in self.docs:
            return
        if p != self.file or reload:
            if p != self.file:
                self._stash()
            d, ed = self.docs[p], self.editor
            if p == self.file:
                d.cursor = tuple(ed.cursor_location)  # reloading: stay where you are (setting the language resets it)
            ed.read_only = False
            lang = LANGS.get(p.suffix.lower())
            ed.language = lang if lang in ed.available_languages else None
            ed.load_text(d.text)
            if d.history:
                ed.history, d.history = d.history, None
            ed.move_cursor(d.cursor)
            self.file = p
        self.query_one("#diffbox").display = False
        self.editor.display = True
        self.show_tabs()

    def close_tab(self, p: Path | None = None) -> None:
        p = p or self.file
        if p is None or p not in self.docs:
            return
        if p == self.file:
            self._stash()
        d = self.docs[p]
        if d.text != d.saved and self.close_warned != p:  # first Ctrl+W warns, second discards
            self.close_warned = p
            self.notify(f"{p.name}: unsaved changes. Ctrl+S to save, or Ctrl+W again to close anyway.", severity="warning")
            return
        self.close_warned = None
        order = list(self.docs)
        del self.docs[p]
        if p == self.file:
            self.file = None
            if self.docs:
                i = order.index(p)
                self.switch_to(order[i - 1] if i > 0 else order[1])
            else:
                ed = self.editor
                ed.load_text(PLACEHOLDER)
                ed.read_only = True
                ed.language = None
                self.query_one("#diffbox").display = False
                ed.display = True
        self.show_tabs()

    def show_tabs(self) -> None:
        if self._closing:
            return
        self.query_one(TabBar).show(self.docs, self.file, self.dirty)
        if self.file and self.file.is_relative_to(self.root):
            parts = self.file.relative_to(self.root).parts
        else:
            parts = self.file.parts[-3:] if self.file else ("—",)
        crumbs = Text(" " + "".join(f"{part} › " for part in parts[:-1]), style=MUTED)
        if self.file:
            crumbs.append(*badge(parts[-1]))
        crumbs.append(parts[-1], style=FG if self.file else MUTED)
        self.query_one("#crumbs", Static).update(crumbs)
        self.editor.border_title = Content(f"{self.file.name if self.file else 'editor'}{' ●' if self.dirty else ''}")
        self.refresh_status()

    def on_option_list_option_selected(self, e: OptionList.OptionSelected) -> None:
        if e.option_list.id == "suggest":  # mouse click on a row
            box = self.query_one("#msg", MsgInput)
            e.option_list.highlighted = e.option_index
            box.pick()
            box.focus()

    def on_text_area_changed(self, e: TextArea.Changed) -> None:
        if e.text_area.id == "msg" and not self._closing:
            e.text_area.suggest()
        if e.text_area.id == "editor" and not self._closing:
            self.show_tabs()

    def on_text_area_selection_changed(self, e: TextArea.SelectionChanged) -> None:
        if e.text_area.id == "editor" and not self._closing:
            self.refresh_status()

    def on_directory_tree_file_selected(self, e: DirectoryTree.FileSelected) -> None:
        self.open_file(Path(e.path))

    def action_save(self) -> None:
        if not self.file:
            return
        text, d = self.editor.text, self.docs[self.file]
        try:
            changed = self.file.is_file() and self.file.read_text(encoding="utf-8") != d.saved
            if changed and self.save_warned != self.file:
                self.save_warned = self.file
                self.notify(f"{self.file.name} changed on disk (an agent may have written it). Ctrl+S again to overwrite.", severity="warning")
                return
            self.file.write_text(text, encoding="utf-8", newline=d.newline)
        except (OSError, ValueError) as e:
            self.notify(f"Kaydedilemedi: {e}", severity="error")
            return
        self.save_warned = None
        d.text = d.saved = text
        d.mtime = self.file.stat().st_mtime_ns
        self.show_tabs()
        self.notify(f"{self.file.name} kaydedildi")
        self.spawn(self.refresh_git())

    def follow_disk(self) -> None:
        """Reload open files that something else changed (an agent's shell command, git, another editor)."""
        for p, d in list(self.docs.items()):
            try:
                mtime = p.stat().st_mtime_ns
                if mtime == d.mtime:
                    continue
                d.mtime, text = mtime, p.read_text(encoding="utf-8")
            except (OSError, ValueError):  # deleted or being written: keep what is open
                continue
            if text == d.saved:
                continue
            if (self.dirty if p == self.file else d.text != d.saved):
                self.notify(f"{p.name} changed on disk; you have unsaved changes, so I left it alone.", severity="warning")
                continue
            d.text = d.saved = text
            d.history = None
            if p == self.file:
                showing_diff = self.query_one("#diffbox").display
                self.switch_to(p, reload=True)
                if showing_diff:
                    self.action_diff()

    async def action_quit(self) -> None:
        """Ctrl+Q: the first press warns if something would be lost."""
        lost = [p.name for p, d in self.docs.items() if (self.dirty if p == self.file else d.text != d.saved)]
        busy = [a.name for a in self.agents if a.status == "working"]
        if (lost or busy) and time.time() - self.quit_warned > 5:
            self.quit_warned = time.time()
            why = [f"unsaved: {', '.join(lost)}"] * bool(lost) + [f"running agents will stop: {', '.join(busy)}"] * bool(busy)
            self.notify(" · ".join(why) + ". Press Ctrl+Q again within 5 s to quit anyway.", severity="warning")
            return
        self.exit()

    def action_reload(self) -> None:
        """Ctrl+R: exit with RELOAD_CODE; the launcher (main) starts a fresh process with the latest code."""
        busy = sum(a.status == "working" for a in self.agents)
        if busy:
            self.push_screen(ConfirmScreen(f"{busy} agent{'s' * (busy != 1)} running will be stopped. Reload?"),
                             lambda ok: ok and self.exit(return_code=RELOAD_CODE))
        else:
            self.exit(return_code=RELOAD_CODE)  # on_unmount stops adapters and saves agents

    def action_diff(self) -> None:
        box = self.query_one("#diffbox")
        if box.display:
            if self.file:
                self.switch_to(self.file)
            return
        d = self.docs.get(self.file) if self.file else None
        if not d or d.before is None:
            self.notify("No agent change in this file.", severity="warning")
            return
        now = self.editor.text if self.file == d.path else d.text
        box.border_title = Content(f"± {d.path.name} — {d.by[0] if d.by else 'agent'} change (Ctrl+D to close)")
        self.query_one("#diff", Static).update(diff_text(d.before, now))
        self.editor.display = False
        box.display = True

    _agy_models: list[str] | None = None
    _open_choices: tuple[float, Path, list[Path]] | None = None

    def agy_list(self) -> list[str]:
        """`agy models`, asked once in the background; the menu redraws when the answer arrives."""
        if self._agy_models is None:
            self._agy_models = []
            if not self.demo:
                self.run_worker(self.load_agy_models())
        return self._agy_models

    async def load_agy_models(self) -> None:
        self._agy_models = await asyncio.to_thread(agy_models)
        box = self.query_one("#msg", MsgInput)
        if box.text.startswith("/manager-model "):
            box.suggest()

    def open_choices(self) -> list[Path]:
        cached = self._open_choices  # walking the folder on every keystroke would lag
        if not cached or cached[1] != self.root or time.monotonic() - cached[0] > 5:
            self._open_choices = cached = (time.monotonic(), self.root, list_files(self.root))
        return cached[2]

    def action_quick_open(self) -> None:
        self.push_screen(QuickOpen(self.root), lambda p: p and self.open_file(p))

    def action_find(self) -> None:
        if not self.file:
            return

        def done(q: str | None) -> None:
            if q:
                self.last_find = q
                self.find_next(q)
        self.push_screen(PromptScreen("Find (Enter: next match)", self.last_find), done)

    def find_next(self, q: str) -> None:
        ed, text = self.editor, self.editor.text
        row, col = ed.cursor_location
        start = sum(len(x) + 1 for x in text.split("\n")[:row]) + col
        i = text.lower().find(q.lower(), start + 1)
        if i < 0:
            i = text.lower().find(q.lower())  # wrap around
        if i < 0:
            self.notify(f"Not found: {q}", severity="warning")
            return
        r, c = text.count("\n", 0, i), i - (text.rfind("\n", 0, i) + 1)
        ed.selection = Selection((r, c), (r, c + len(q)))
        ed.scroll_cursor_visible()

    def action_goto(self) -> None:
        if not self.file:
            return

        def done(v: str | None) -> None:
            if v and v.strip().isdigit():
                n = max(1, min(int(v), self.editor.document.line_count))
                self.editor.move_cursor((n - 1, 0))
                self.editor.scroll_cursor_visible()
        self.push_screen(PromptScreen("Go to line (1-%d)" % self.editor.document.line_count), done)

    def action_close_tab(self) -> None:
        self.close_tab()

    def action_toggle_explorer(self) -> None:
        self.query_one("#main").toggle_class("noexp")

    async def refresh_git(self) -> None:
        if self._closing:
            return
        marks = {} if self.demo else await asyncio.to_thread(git_marks, self.root)
        try:
            tree = self.query_one(FileTree)
        except NoMatches:  # closed while git was running
            return
        marks = {**marks, **{p: ("✎", c) for p, (_, c) in self.touched.items()}}
        if marks != tree.marks:
            tree.marks = marks
            tree._invalidate()  # re-render labels (no public API for a label-only refresh)

    # -- rendering
    def shown(self) -> list[Agent]:
        return [a for a in self.agents if self.show_stopped or a.limit_paused or a.status != "stopped"]

    def action_usage(self) -> None:
        """F5: show or hide the token graphs."""
        self.query_one("#usage").toggle_class("show")
        self.call_after_refresh(self.refresh_ui)

    def action_toggle_stopped(self) -> None:
        self.show_stopped = not self.show_stopped
        self.say("stopped agents " + ("shown" if self.show_stopped else "hidden"))
        self.refresh_ui()

    def prefill(self, idx: int) -> None:
        """Clicking a card puts '@name ' into the command box."""
        shown = self.shown()
        if 0 <= idx < len(shown):
            self.sel = self.agents.index(shown[idx])  # the Stop / Remove buttons act on the last clicked card
            box = self.query_one("#msg", MsgInput)
            box.load_text(f"@{shown[idx].name} ")
            box.focus()
            box.move_cursor(box.document.end)

    def refresh_ui(self, force: bool = True) -> None:
        if self._closing:
            return
        try:
            self._refresh_ui(force)
        except NoMatches:  # torn down
            pass

    def _changed(self, name: str, snap) -> bool:
        """True (and remember it) when a section's snapshot differs from the last render."""
        if self._snaps.get(name) == snap:
            return False
        self._snaps[name] = snap
        return True

    def _refresh_ui(self, force: bool = True) -> None:
        A, sec = self.agents, int(time.time())
        state = tuple((a.name, a.status, a.limit_paused, a.role, a.parent, a.backend, a.model, a.ctx_pct, a.total_tokens, a.cost, a.turns, len(a.queue), len(a.messages),
                       len(a.messages[-1].get("text") or "") + len(str(a.messages[-1].get("result") or "")) if a.messages else 0) for a in A)
        rates = tuple(tuple(a.rate) for a in A)
        working = any(a.status == "working" for a in A)  # running tool timers tick every second
        if force:
            self._snaps.clear()
        self.draw_top()
        clocks = tuple(fmt_dur(time.time() - a.created) for a in A)
        if self._changed("cards", (self.show_stopped, state, rates, self.query_one("#cards").size.width, clocks)):
            self.refresh_cards()
        if self._changed("usage", (state, rates, self.query_one("#graph").size.width)):
            self.refresh_usage()
        if self.query_one("#main").has_class("office") and self._changed("office", state):
            self.query_one("#office", OfficeView).set_agents([{"name": a.name, "status": a.status, "backend": a.backend} for a in A])
        self.refresh_status()
        if self._changed("dash", (state, rates, self.sel, self.dash, repr(self.gitinfo), repr(self.quota), repr(self.codex_q), self.quota_at, self.size,
                                  sec if working or self.quota_at else 0)):
            self.refresh_dash()

    def draw_top(self) -> None:
        work = sum(a.status == "working" for a in self.agents)
        star = SPINNER[self.spin % len(SPINNER)] if work else "✻"
        self.query_one("#top", Static).update(
            Text.assemble((f" {star} crewtop ", f"bold {ACCENT}"), ("│ eco " if self.limits.eco else "", GREEN), (f"│ {self.root.name} ", FG), (f"│ agents {len(self.shown())} ", MUTED), (f"({work} working) ", YELLOW if work else MUTED),
                          (f"│ tokens {fmt_tok(sum(a.total_tokens for a in self.agents))} │ cost ${sum(a.cost for a in self.agents):.3f} │ ", MUTED),
                          (time.strftime("%H:%M:%S"), FG)))

    def spin_star(self) -> None:
        if len(self.screen_stack) == 1 and self.query("#top") and any(a.status == "working" for a in self.agents):
            self.spin += 1
            self.draw_top()

    def refresh_status(self) -> None:
        work = sum(a.status == "working" for a in self.agents)
        left = f" ✻ {'♛ ' if self.manager else ''}{len(self.shown())} agents · {work} working " + (f"· web :{self.web_url.split(':')[2].split('/')[0]} F6 " if self.web_url else "")
        d = self.docs.get(self.file) if self.file else None
        if self.file:
            row, col = self.editor.cursor_location
            lang = LANGS.get(self.file.suffix.lower(), "plain")
            right = f"Ln {row + 1}, Col {col + 1}   {lang}   UTF-8   {'● unsaved ' if self.dirty else ''}"
            if d and d.by:
                right = f"✎ {d.by[0]} edited{' · Ctrl+D diff' if d.before is not None else ''}   " + right
        else:
            right = "no file · Ctrl+P to open "
        w = max(self.size.width, 40)
        if self._changed("status", (left, right, w)):
            bar_ = Text(left + " " * max(1, w - len(left) - len(right)) + right, no_wrap=True)
            bar_.stylize("bold", 0, len(left))
            self.query_one("#status", Static).update(bar_)

    def refresh_cards(self) -> None:
        w = (self.query_one("#cards").size.width or 56) - 3
        t = Text()
        for i, a in enumerate(self.shown()):
            color = PALETTE[i % len(PALETTE)]
            side = ("▌", color)
            right = f" {a.status} "
            head = ("♛ " if a.role == "manager" else f"↳{a.parent} " if a.parent else "") + f"{a.backend} {short_model(a.model)}"
            t.append(*side)
            t.append(a.name, style=f"bold {color}")
            t.append(f" {one_line(head, max(4, w - len(a.name) - len(right) - 6))}".ljust(max(1, w - len(a.name) - len(right) - 1)),
                     style=BLUE if a.backend == "agy" else MUTED)
            t.append(right + "\n", style=f"bold {BG} on {DOT[a.status]}")
            t.append(*side)
            t.append(" task ", style=MUTED)
            t.append(one_line(task_of(a), w - 8) + "\n")
            now, style = now_of(a)
            t.append(*side)
            t.append(" now ", style=MUTED)
            t.append(one_line(now, w - 8) + "\n", style=style)
            ctx = GREEN if a.ctx_pct < 60 else YELLOW if a.ctx_pct < 85 else RED
            last = Text.assemble(side, (" ctx ", MUTED), bar(a.ctx_pct / 100, 8, ctx))
            if a.queue:
                last.append(f" ⏳{len(a.queue)}", style=ORANGE)
            last.append(f" {a.ctx_pct:>2}% {fmt_tok(a.total_tokens)} {fmt_cost(a)} {fmt_dur(time.time() - a.created)} ", style=MUTED)
            last.append(spark(list(a.rate)[-10:]), style=YELLOW if a.status == "working" else LINE)
            last.truncate(w + 2)  # a wrapped line would break the click → card mapping
            t += last
            t.append("\n\n")
        self.query_one("#cards", Static).update(t if t.plain else self.welcome())

    def welcome(self) -> Text:
        """Shown instead of the cards while there is no agent to show."""
        t = Text()
        t.append("✻ Getting started\n\n", style=f"bold {ACCENT}")
        for key, what in (("F3", "create a manager to split the work"), ("❯", "type your task in the box below, Enter"),
                          ("F2", "or open a single agent"), ("/", "see the commands"), ("F1", "help")):
            t.append(f"  {key:<4}", style=f"bold {ACCENT}")
            t.append(what + "\n")
        if not self.demo:
            have = {name for name in ("claude", "agy", "codex") if shutil.which(name)}
            missing = "" if have else "No agent CLI is installed."
            if missing:
                t.append(f"\n  ! {missing}\n    Quit and run 'crewtop setup'.", style=YELLOW)
        if self.agents:
            t.append(f"\n  {len(self.agents)} old session(s) hidden (h shows them).", style=MUTED)
        return t

    def net_line(self) -> str:
        """'Net ↓ X ↑ Y (↓ rate)' since start (psutil, if installed), else estimated agent I/O bytes."""
        if psutil:
            n = psutil.net_io_counters()
            b = self._net0 = getattr(self, "_net0", n)
            return f"Net ↓ {fmt_bytes(n.bytes_recv - b.bytes_recv)} ↑ {fmt_bytes(n.bytes_sent - b.bytes_sent)} (↓ {fmt_bytes(self.net_rate)}/s)"
        return f"agent I/O ~{fmt_bytes(sum(a.out_counter for a in self.agents) * 4)}"

    def refresh_usage(self) -> None:
        g, bd, al = self.query_one("#graph", Static), self.query_one("#breakdown", Static), self.query_one("#all", Static)
        w = max(10, g.size.width - 2)
        total = [sum(col) for col in zip(*[a.rate for a in self.agents])] if self.agents else []
        g.border_title = "▁▃▅ output tok/s (estimated) — all agents"
        g.border_subtitle = f"max {max(total[-w:] + [0])}/s"
        g.update(graph(total, w))
        tok = {k: sum(a.tokens[k] for a in self.agents) for k in ("input", "output", "cache_read", "cache_creation")}
        tot = max(sum(tok.values()), 1)
        out = Text()
        for label, key, color in (("input ", "input", BLUE), ("output", "output", GREEN),
                                  ("cache↓", "cache_read", PURPLE), ("cache↑", "cache_creation", YELLOW)):
            out += Text(f"{label} ") + bar(tok[key] / tot, 16, color) + Text(f" {fmt_tok(tok[key]):>6}\n")
        hot = max(self.agents, key=lambda a: a.ctx_pct, default=None)
        out += Text(f"cost ${sum(a.cost for a in self.agents):.4f} · {sum(a.turns for a in self.agents)} turns · ", style=MUTED)
        out += Text(f"fullest ctx: {hot.name} {hot.ctx_pct}%" if hot else "", style=MUTED)
        out += Text("\n" + self.net_line(), style=MUTED)
        bd.update(out)
        top = max([x.total_tokens for x in self.agents] + [1])
        rows = Text()
        for x in self.agents[:6]:
            rows.append("● ", style=DOT[x.status])
            rows.append(f"{x.name[:12]:<12} ")
            rows += bar(x.total_tokens / top, 12, BLUE)
            rows.append(f" {fmt_tok(x.total_tokens):>6}\n")
        al.update(rows)

    # -- abtop-style dashboard (F4)
    def select(self, i: int) -> None:
        if self.agents:
            self.sel = max(0, min(len(self.agents) - 1, i))
            self.refresh_dash()
            self.query_one("#d-sess").scroll_to(y=max(0, self.sel * 2 - 2), animate=False)

    def action_sel(self, d: int) -> None:
        self.select(self.sel + d)

    def action_dash(self) -> None:
        self.dash = not self.dash
        self.query_one("#main").set_class(self.dash, "dash")
        self.query_one("#usage").set_class(self.dash, "dashed")  # a class, so leaving does not force the F5 panel open
        if self.dash:
            self.spawn(self.refresh_dash_data())
        self.refresh_dash()

    async def refresh_dash_data(self) -> None:
        for cwd in {a.cwd for a in self.agents}:
            if (g := await asyncio.to_thread(git_info, cwd)) is not None:
                self.gitinfo[cwd] = g
        if not self.demo and (q := await asyncio.to_thread(fetch_agy_quota)):
            self.quota["agy"] = q
        if not self.demo:
            self.codex_q = await asyncio.to_thread(codex_source)
        self.refresh_dash()

    def refresh_dash(self) -> None:
        if not self.dash or self._closing:
            return
        try:
            self._refresh_dash()
        except NoMatches:
            pass

    def _refresh_dash(self) -> None:
        A = self.agents
        self.sel = max(0, min(self.sel, len(A) - 1))
        cur = A[self.sel] if A else None
        q = self.query_one
        # 1 context: token rate + per-agent context bars
        rate = [sum(c) for c in zip(*[a.rate for a in A])] if A else []
        w = max(10, q("#d-rate").size.width)
        t = Text.assemble(("Token Rate (est.)  ", MUTED), (f"{fmt_tok(sum(rate[-60:]))}/min", f"bold {BLUE}"), "\n")
        t += graph(rate, w, 3)
        t.append(f"{fmt_tok(sum(a.total_tokens for a in A))} total", style=MUTED)
        q("#d-rate", Static).update(t)
        t = Text(f"{'Agent':<14}{'Context':<19}{'':<6}Window\n", style=f"bold {FG}")
        for a in sorted(A, key=lambda a: -a.ctx_pct)[:4]:  # the fullest ones
            c = GREEN if a.ctx_pct < 60 else YELLOW if a.ctx_pct < 85 else RED
            t.append(col(a.name, 14))
            t += bar(a.ctx_pct / 100, 16, c)
            t.append(f" {a.ctx_pct:>3}%{'⚠' if a.ctx_pct >= 85 else ' '} {fmt_tok(a.ctx_window)}\n", style=c)
        q("#d-ctxbars", Static).update(t)
        # 2 quota: remaining plan windows per backend (quota.py): claude rate_limit_event, codex session files, `agy usage`
        t = Text()
        for p in providers(from_windows(self.quota["claude"], self.quota_at, "after the first turn"), self.codex_q,
                           from_windows(self.quota["agy"], self.quota_at, "agy usage: no data")):
            title = {"claude": "CLAUDE", "codex": "CODEX", "agy": "GEMINI"}[p["backend"]]
            if not p["available"]:
                t.append(f"{title:<7}", style=f"bold {FG}")
                t.append(f"no data: {p['note']}\n", style=MUTED)
                continue
            for i, w in enumerate(p["windows"]):
                used, c = w["used_pct"] / 100, GREEN if w["used_pct"] < 60 else YELLOW if w["used_pct"] < 85 else RED
                t.append(f"{title if not i else '':<7}", style=f"bold {FG}")
                t.append(f"{w['label']:<3}")
                t += bar(used, 10, c)
                t.append(f" {w['used_pct']:>3.0f}%", style=c)
                t.append(f" {fmt_reset(w['resets_at'])}\n" if w["resets_at"] else "\n", style=MUTED)
        t.rstrip()
        q("#d-quota", Static).update(t)
        # 3 tokens of the selected agent
        t = Text()
        if cur:
            q("#d-tok").border_title = Content(f"³tokens ({cur.name})")
            t.append(f"Total: {fmt_tok(cur.total_tokens)}\n", style=f"bold {FG}")
            top = max(cur.total_tokens, 1)
            for label, key, c in (("Input ", "input", BLUE), ("Output", "output", ORANGE), ("CacheR", "cache_read", PURPLE), ("CacheW", "cache_creation", YELLOW)):
                t.append(f"{label} ")
                t += bar(cur.tokens[key] / top, 14, c)
                t.append(f" {fmt_tok(cur.tokens[key]):>6}\n", style=c)
            t.append(spark(list(cur.rate)[-24:]) + " out tok/s", style=YELLOW if cur.status == "working" else MUTED)
        q("#d-tok", Static).update(t)
        # 4 projects
        t = Text()
        for cwd in dict.fromkeys(a.cwd for a in A):
            t.append(Path(cwd).name or cwd, style=f"bold {FG}")
            g = self.gitinfo.get(cwd)
            t.append(f"\n  {g[0]} " if g else "\n  (no git)", style=MUTED)
            if g:
                t.append(f"+{g[1]} ", style=BLUE)
                t.append(f"~{g[2]}", style=ORANGE)
            t.append("\n")
        q("#d-proj", Static).update(t)
        # 5 sessions
        sw = max(30, q("#d-rows").size.width)
        fixed = 2 + 5 + 13 + 8 + 12 + 6 + 8 + 5
        sm = max(8, sw - fixed)
        t = Text()
        t.append(f"{'':2}{'AI':<5}{'Agent':<13}{'Summary':<{sm}}{'Status':<8}{'Model':<12}{'Ctx':<6}{'Tokens':<8}{'Turn':<5}\n", style=f"bold {MUTED}")
        lab = {"working": "Work", "waiting": "Wait", "idle": "Idle", "error": "Error", "stopped": "Stop"}
        for i, a in enumerate(A):
            if a.status == "stopped" and not self.show_stopped:
                continue
            ai = ("♛" if a.role == "manager" else "*") + ("AG" if a.backend == "agy" else "CC")
            row = Text(("▶ " if i == self.sel else "  ") + col(ai, 5))
            row.append(col(a.name, 13), style=f"bold {PALETTE[i % len(PALETTE)]}")
            row.append(col(task_of(a), sm))
            row.append("● ", style=DOT[a.status])
            row.append(col(lab[a.status], 6), style=DOT[a.status])
            row.append(col(short_model(a.model), 12) + col(f"{a.ctx_pct}%", 6) + col(fmt_tok(a.total_tokens), 8) + col(a.turns, 5))
            if i == self.sel:
                row.stylize(f"on {LINE}")
            now, style = now_of(a)
            t += row
            t.append("\n   └ ", style=MUTED)
            t.append(one_line(now, sw - 6) + "\n", style=style)
        t.rstrip()
        q("#d-rows", Static).update(t)
        # selected agent: header, children, tool timeline
        if not cur:
            for i in ("#d-head", "#d-kids", "#d-tl"):
                q(i, Static).update("")
            q("#d-rows", Static).update(Text("no agents — F3 manager · F2 agent", style=MUTED))
            return
        q("#d-head", Static).update(Text.assemble(("SESSION ", f"bold {FG}"), (f"({cur.session_id or '-'} · {cur.cwd})\n", MUTED),
                                                  ("task ", MUTED), one_line(task_of(cur), 150)))
        kids = [x for x in A if x.parent == cur.name]
        t = Text("SUBAGENTS\n", style=f"bold {FG}")
        for x in kids:
            t.append("✓ " if x.status == "idle" else "● ", style=DOT[x.status])
            t.append(f"{col(x.name, 14)} {fmt_tok(x.total_tokens):>7}  {x.status}\n", style="not bold")
        if not kids:
            t.append("  none", style=f"not bold {MUTED}")
        q("#d-kids", Static).update(t)
        self._refresh_timeline(cur)

    def _refresh_timeline(self, a: Agent) -> None:
        box, now = self.query_one("#d-tl", Static), time.time()
        calls = [m for m in a.messages if m["role"] == "tool" and m.get("t0")]  # sessions saved by older versions have no times
        running = [m for m in calls if m["result"] is None and a.status == "working"]
        end = lambda m: m.get("t1") or (now if m in running else m["t0"])  # noqa: E731
        t = Text(f"TIMELINE ({len(calls)} calls, {sum(end(m) - m['t0'] for m in calls):.1f}s, {len(running)} running)\n", style=f"bold {FG}")
        shown = calls[-max(1, box.size.height - 1):]
        if not shown:
            t.append("  no tool calls yet", style=f"not bold {MUTED}")
        start = min((m["t0"] for m in shown), default=0)
        span = max([end(m) - start for m in shown] + [0.5])
        bw = max(8, box.size.width - 46)
        for m in shown:
            color = RED if m["error"] else tool_color(m["name"])
            off = min(bw - 1, int((m["t0"] - start) / span * bw))
            n = min(bw - off, max(1, round((end(m) - m["t0"]) / span * bw)))
            t.append(col(m["name"], 11), style=color)
            t.append(col(tool_arg(m, a.cwd), 25) + " ", style="not bold")
            t.append("·" * off, style=LINE)
            t.append("█" * n, style=color)
            t.append("·" * (bw - off - n), style=LINE)
            took = end(m) - m["t0"]
            t.append(f" {took:>6.1f}s\n" if took >= 1 else f" {took * 1000:>5.0f}ms\n", style="not bold")
        box.update(t)

    def tick(self) -> None:
        if self._closing:
            return
        for a in self.agents:
            a.rate.append(a.out_counter - a.last_counter)
            a.last_counter = a.out_counter
        self.ticks += 1
        if psutil:
            n = psutil.net_io_counters().bytes_recv
            self.net_rate, self._net_last = n - getattr(self, "_net_last", n), n
        self.follow_disk()
        if self.web:
            self.web.sync()
        if self.dash and self.ticks % 30 == 0:
            self.spawn(self.refresh_dash_data())
        self.refresh_ui(force=False)

    # -- actions
    def check_action(self, action: str, parameters) -> bool | None:
        if action == "quit":
            return True
        return not isinstance(self.screen, ModalScreen) and (action != "sel" or self.dash)

    def _on_selected(self, cmd: str) -> None:
        if self.agents:
            self.spawn(self.run_command(cmd, self.agents[min(self.sel, len(self.agents) - 1)].name))
        else:
            self.say("No agents.")

    def action_stop(self) -> None:
        self._on_selected("stop")

    def action_rm(self) -> None:
        self._on_selected("rm")

    def action_office(self) -> None:
        main = self.query_one("#main")
        main.toggle_class("office")
        self._snaps.pop("office", None)
        self.refresh_ui(force=False)

    def action_help(self) -> None:
        sk = "\n".join(f"  /{k:<10} {v.get('description', '')}" for k, v in self.skills.items())
        self.push_screen(HelpScreen(HELP + "\nSkills (start a message with /name, or pick one in F2; add your own as ~/.crewtop/skills/<name>.json):\n" + sk
                                    + "\n  example: @docs /review check README.md"))

    def action_layout(self) -> None:
        """F7: normal → agents wide → editor only."""
        if self.dash:
            self.action_dash()
        self.layout = (self.layout + 1) % 3
        main = self.query_one("#main")
        main.set_class(self.layout == 1, "agents")
        main.set_class(self.layout == 2, "zen")
        if self.layout == 2:
            self.editor.focus()
        elif self.layout == 1:
            self.query_one("#msg").focus()

    def action_mgr(self) -> None:
        if self.manager:
            self.notify("A manager already exists: plain messages go to it.", severity="warning")
            return
        self.spawn(self.make_manager())

    async def make_manager(self) -> None:
        self.say("♛ preparing manager (reading the agy model list)…")
        models = [] if self.demo else await asyncio.to_thread(agy_models)
        cwd = str(self.root)
        self.manager_policy.prefer(models)
        m = Agent(name="manager", cwd=cwd, backend=self.manager_policy.backend, model=self.manager_policy.model, role="manager", status="idle", permission_mode=MANAGER_MODE[self.manager_policy.backend],
                  system_prompt=build_prompt(models, cwd, [] if self.demo else codex_models()))
        self.agents.insert(0, m)
        self.save(m)
        self.say(f"♛ manager ready ({m.model}, no tools). Every command without @ now goes to it; it delegates to sub-agents.")
        self.query_one("#msg").focus()
        self.refresh_ui()

    def action_new(self) -> None:
        def done(r: dict | None) -> None:
            if not r:
                return
            prompt, skill = r.pop("prompt"), r.pop("skill")
            if self.find(r["name"]) and self.find(r["name"]).name.lower() == r["name"].lower():
                self.notify(f"An agent named {r['name']} already exists", severity="error")
                return
            a = Agent(**r, status="idle")
            self.agents.append(a)
            self.save(a)
            self.say(f"Agent created: {a.name} [{a.backend}] ({a.cwd}). Give it work: @{a.name} task")
            if skill:  # "/skill task": submit() expands it; the dashboard shows just "/skill task"
                prompt = f"/{skill} {prompt}".strip()
            self.query_one("#msg").focus()
            self.refresh_ui()
            if prompt:
                self.spawn(self.submit(a, prompt))
        self.push_screen(NewAgentScreen(self.skills, str(self.root)), done)

    def add_worker(self, kw: dict, act: dict) -> Agent:
        w = Agent(**kw)
        self.agents.append(w)
        self.save(w)
        self.say(f"♛ {kw['parent']} → {w.name} [{w.backend} {w.model or 'default'}]: {one_line(act['task'], 80)}")
        return w

    # hooks for ManagerCore (run_actions, flush_reports)
    def turns_used(self, mgr: Agent) -> int:
        return self.auto.get(mgr.id, 0)

    def add_turn(self, mgr: Agent) -> None:
        self.auto[mgr.id] = self.turns_used(mgr) + 1

    def limit_notice(self, a: Agent, text: str) -> None:
        if a.limit_paused:
            text += f" /resume {a.name} or /stop {a.name}"
        self.say(f"{a.name}: {text}")
        if self.limits.notify:
            self.ring(f"crewtop: {a.name}", text)

    def note(self, text: str) -> None:
        self.say(text)

    def after_actions(self) -> None:
        self.refresh_ui()

    async def allow(self, name: str = "") -> None:
        """F8 / /allow: the user's one-key answer to a `waiting` agent."""
        waiting = [a for a in self.agents if a.status == "waiting" and a.role != "manager"]
        a = self.find(name) if name else (waiting[0] if waiting else None)
        if a is None or a not in waiting:
            self.say(f"No worker named {name} is waiting." if name else "No agent is waiting for permission.")
            return
        mode = NEXT_MODE[a.backend].get(a.permission_mode)
        if not mode:
            self.say(f"{a.name} is already in {a.permission_mode} mode; there is no safe step above it.")
            return
        await self.set_mode(f"{a.name} {mode}")
        if ad := self.adapters.pop(a.id, None):  # a fresh one: the old process's late exit must not fail the next turn
            if hasattr(ad, "proc"):
                ad.proc = None
        await self.submit(a, "Permission granted. Continue where you left off.")

    def action_allow(self) -> None:
        self.spawn(self.allow())

    def check_notify(self, now: float | None = None) -> None:
        """Ring when an agent starts waiting or fails, and when a run that took a while has gone quiet."""
        now = time.monotonic() if now is None else now
        seen = self._seen_status
        fresh = [a for a in self.agents if a.status in ("waiting", "error") and seen.get(a.id) not in (None, a.status)]
        self._seen_status = {a.id: a.status for a in self.agents}
        if any(a.status == "working" or (a.queue and not a.limit_paused) for a in self.agents):
            self._busy_since, self._quiet_since = now if self._busy_since is None else self._busy_since, None
        elif self._busy_since is not None:
            self._quiet_since = now if self._quiet_since is None else self._quiet_since
        title = body = ""
        if fresh:
            title = "crewtop needs you" if fresh[0].status == "waiting" else "crewtop: an agent failed"
            body = f"{fresh[0].name} is waiting for permission" if fresh[0].status == "waiting" else fresh[0].name
        # 3 quiet seconds: a manager's report turn starts right after its workers finish
        if self._quiet_since is not None and now - self._quiet_since >= 3:
            if not title and self._quiet_since - self._busy_since >= 10:
                title, body = "crewtop: work finished", "All agents are idle."
            self._busy_since = self._quiet_since = None
        if title and self.limits.notify:
            self.ring(title, body)

    _seen_status: dict[str, str] = {}
    _busy_since: float | None = None
    _quiet_since: float | None = None

    def ring(self, title: str, body: str) -> None:
        self.bell()
        if not self.demo:
            toast(title, body)

    async def stop_agent(self, a: Agent) -> None:
        a.status, a.queue, a.limit_paused = "stopped", [], False
        ad = self.adapters.get(a.id)
        if ad:
            await ad.stop()
        self.refresh_ui()

    async def restart(self, a: Agent) -> None:
        ad = self.adapter(a)
        if ad.running:
            a.status = "stopped"
            await ad.stop()
        try:
            await ad.start(resume=a.session_id)
            a.status = "idle"
        except OSError as e:
            a.status = "error"
            self.feed_upsert(a.add_message(role="info", text=f"could not start: {e}"), self.who(a))
        self.refresh_ui()

    def on_button_pressed(self, e: Button.Pressed) -> None:
        if (e.button.id or "").startswith("b-"):
            getattr(self, "action_" + e.button.id[2:])()

    async def on_msg_input_send(self, e: MsgInput.Send) -> None:
        await self.command(e.text)

    async def start_web(self) -> None:
        try:
            from .web.server import start_panel, write_state
        except ImportError:  # aiohttp is an optional extra
            return
        try:
            self.web_runner, self.web, self.web_url = await start_panel(self, self.web_port)
        except OSError as e:
            self.say(f"web panel not started: {e}")
            return
        try:
            if not self.demo:
                write_state(self.web_url)
        except OSError:
            pass  # only lets `crewtop --web` find this panel
        self.say(f"web panel:{self.web_url}  (F6 opens it in the browser)")
        self.refresh_ui()

    def action_web(self) -> None:
        if self.web_url:
            webbrowser.open(self.web_url)
        else:
            self.notify("Web panel is off (pip install -e \".[web]\", and no --no-web).", severity="warning")

    async def on_unmount(self) -> None:
        self._closing = True
        if self.web_runner:
            self.web = None
            from .web.server import clear_state
            if not self.demo:
                clear_state()
            try:
                await asyncio.wait_for(self.web_runner.cleanup(), 5)
            except (asyncio.TimeoutError, OSError):
                pass
        await asyncio.gather(*(ad.stop() for ad in self.adapters.values()))
        for a in self.agents:
            self.save(a)


def run_loop(argv: list[str], call=None) -> int:
    """Launcher: run the app in a child process and start it again whenever it exits with RELOAD_CODE."""
    call = call or (lambda cmd: subprocess.call(cmd, env={**os.environ, "CREWTOP_CHILD": "1"}))
    while (code := call([sys.executable, "-m", "crewtop", *argv])) == RELOAD_CODE:
        pass
    return code


def serve_web(host: str, port: int, demo: bool) -> None:
    try:
        from textual_serve.server import Server
    except ImportError:
        sys.exit('--web needs the optional extra: pip install "crewtop[web]"  (from a checkout: pip install -e ".[web]")')
    if host not in ("127.0.0.1", "localhost", "::1"):
        print(f"WARNING: serving on {host}:{port}. Anyone who can reach it can run commands on this machine.", file=sys.stderr)
    os.environ["CREWTOP_CHILD"] = "1"  # sessions run the app directly; Reload just ends the session
    cmd = f'"{sys.executable}" -m crewtop' + (" --demo" if demo else "")
    Server(cmd, host=host, port=port, title="crewtop").serve()


def main() -> None:
    p = argparse.ArgumentParser(prog="crewtop", description="A terminal IDE for agent teams")
    p.add_argument("command", nargs="?", choices=["setup"], help="setup: check the agent CLIs, install and sign in")
    p.add_argument("--demo", action="store_true", help="fake agents, no claude/agy calls, nothing saved")
    p.add_argument("--web", action="store_true", help="serve the web panel on 127.0.0.1 (needs: pip install -e \".[web]\")")
    p.add_argument("--web-tui", action="store_true", help="serve this terminal UI in a browser (needs the web extra)")
    p.add_argument("--no-open", action="store_true", help="--web: do not open the browser")
    p.add_argument("--no-web",action="store_true", help="do not serve the web panel from the terminal UI")
    p.add_argument("--host", default="127.0.0.1", help="--web bind address (default 127.0.0.1)")
    p.add_argument("--port", type=int, help="--web port (default 8000)")
    p.add_argument("--no-splash", action="store_true", help="start without the opening animation")
    args = p.parse_args()
    if args.port is None and not (args.web and args.demo):
        args.port = 8000
    from_setup = args.command == "setup"
    if args.command == "setup":
        from . import setup_wizard
        if setup_wizard.main() != "start":
            return
        sys.argv.remove("setup")
        args.command = None
    if args.web:
        try:
            from .web.server import serve
        except ImportError:
            sys.exit('--web needs the optional extra: pip install "crewtop[web]"')
        return serve(args.port, args.demo, not args.no_open)
    if args.web_tui:
        return serve_web(args.host, args.port, args.demo)
    if not os.environ.get("CREWTOP_CHILD"):
        if not (from_setup or args.no_splash) and sys.stdout.isatty():
            from .logo import SplashApp
            SplashApp().run()  # once here, not in the child, so a reload does not replay it
        try:
            sys.exit(run_loop(sys.argv[1:]))
        except KeyboardInterrupt:
            sys.exit(130)
    app = CrewtopApp(demo=args.demo, web_port=None if args.no_web else args.port)
    app.run()
    sys.exit(app.return_code or 0)
