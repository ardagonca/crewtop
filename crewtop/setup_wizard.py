"""`crewtop setup`: first-run screen that checks the agent CLIs and walks through signing in.

Sign-in is always done by each CLI itself; crewtop never sees or stores credentials.
"""
from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
from dataclasses import dataclass

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

from .logo import HEIGHT, ORANGE, PINK, VIOLET, WIDTH, blend, crew


@dataclass(frozen=True)
class Tool:
    key: str
    label: str
    role: str
    install_win: str
    install_unix: str
    login: tuple[str, ...]          # arguments that start the CLI's own sign-in
    status: tuple[str, ...] | None  # arguments that exit 0 when signed in; None = the CLI has no such check

    @property
    def install(self) -> str:
        return self.install_win if os.name == "nt" else self.install_unix


TOOLS = (
    Tool("claude", "Claude Code", "worker",
         "curl -fsSL https://claude.ai/install.cmd -o install.cmd && install.cmd && del install.cmd",
         "curl -fsSL https://claude.ai/install.sh | bash",
         ("auth", "login"), ("auth", "status")),
    Tool("agy", "Antigravity", "manager or worker",
         "curl -fsSL https://antigravity.google/cli/install.cmd -o install.cmd && install.cmd && del install.cmd",
         "curl -fsSL https://antigravity.google/cli/install.sh | bash",
         (), None),  # plain `agy` asks to sign in on first start
    Tool("codex", "Codex", "manager or worker",
         'powershell -ExecutionPolicy ByPass -c "irm https://chatgpt.com/codex/install.ps1 | iex"',
         "curl -fsSL https://chatgpt.com/codex/install.sh | sh",
         ("login",), ("login", "status")),
)


def signed_in(tool: Tool, exe: str, run=subprocess.run) -> bool | None:
    """True/False when the CLI can tell, None when it cannot."""
    if tool.status is None:
        return None
    try:
        return run([exe, *tool.status], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return None


def check(which=shutil.which, run=subprocess.run) -> list[tuple[Tool, str | None, bool | None]]:
    rows = []
    for tool in TOOLS:
        exe = which(tool.key)
        rows.append((tool, exe, signed_in(tool, exe, run) if exe else None))
    return rows


BANNER = (
    " ██████╗██████╗ ███████╗██╗    ██╗████████╗ ██████╗ ██████╗ ",
    "██╔════╝██╔══██╗██╔════╝██║    ██║╚══██╔══╝██╔═══██╗██╔══██╗",
    "██║     ██████╔╝█████╗  ██║ █╗ ██║   ██║   ██║   ██║██████╔╝",
    "██║     ██╔══██╗██╔══╝  ██║███╗██║   ██║   ██║   ██║██╔═══╝ ",
    "╚██████╗██║  ██║███████╗╚███╔███╔╝   ██║   ╚██████╔╝██║     ",
    " ╚═════╝╚═╝  ╚═╝╚══════╝ ╚══╝╚══╝    ╚═╝    ╚═════╝ ╚═╝     ",
)
ACCENT, SHINE, OK, WARN, BAD = "#e08a5f", "#ffd9c2", "#7ec884", "#e5c07b", "#e06c75"
SPINNER = "·✢✳✶✻✽✻✶✳✢"


def banner(tick: int) -> Text:
    """The logo types itself in from the left, then a soft highlight sweeps across it now and then."""
    width, shown = len(BANNER[0]), min(len(BANNER[0]), tick * 4)
    glint = tick % 60 * 3 - 12
    text = Text(no_wrap=True, overflow="crop")
    for row, line in enumerate(BANNER):
        for col, ch in enumerate(line):
            lit = shown == width and 0 <= col + row - glint < 6
            text.append(ch if col < shown else " ", style=SHINE if lit else blend((ORANGE, PINK, VIOLET), col / width))
        if row < len(BANNER) - 1:
            text.append("\n")
    return text


def status(tool: Tool, exe: str | None, ok: bool | None, frame: int | None = None) -> Text:
    """One line of the checklist; `frame` set means the check is still running."""
    text = Text(no_wrap=True, overflow="ellipsis")
    if frame is not None:
        text.append(f"  {SPINNER[frame % len(SPINNER)]} ", style=ACCENT)
        text.append(f"{tool.label:<14}")
        text.append("checking…", style="dim")
        return text
    if not exe:
        mark, style, state = "✗", BAD, "not installed"
    elif ok is False:
        mark, style, state = "!", WARN, "installed, not signed in"
    elif ok:
        mark, style, state = "✓", OK, "ready"
    else:
        mark, style, state = "✓", OK, "installed"
    text.append(f"  {mark} ", style=f"bold {style}")
    text.append(f"{tool.label:<14}")
    text.append(f"{state:<26}", style=style)
    text.append(tool.role, style="dim")
    return text


def action(tool: Tool, exe: str | None, ok: bool | None) -> str:
    if not exe:
        return f"Install {tool.label}"
    return f"Switch {tool.label} account" if ok else f"Sign in to {tool.label}"


class Menu(OptionList):
    """Numbered list with a ❯ pointer; number keys choose directly."""

    def __init__(self, items: list[tuple[str, str]], **kw):
        self.items = list(items)
        super().__init__(*[Option(label, id=key) for key, label in self.items], **kw)

    def on_mount(self) -> None:
        self.highlighted = 0
        self.redraw()

    def redraw(self) -> None:
        for n, (key, label) in enumerate(self.items):
            here = n == self.highlighted
            row = Text(no_wrap=True)
            row.append(" ❯ " if here else "   ", style=f"bold {ACCENT}")
            row.append(f"{n + 1}. ", style="dim")
            row.append(label, style=f"bold {ACCENT}" if here else "")
            self.replace_option_prompt(key, row)

    def relabel(self, key: str, label: str) -> None:
        self.items = [(k, label if k == key else old) for k, old in self.items]
        self.redraw()

    def on_option_list_option_highlighted(self) -> None:
        self.redraw()

    def on_key(self, event) -> None:
        if event.character and event.character.isdigit() and 0 < int(event.character) <= len(self.items):
            event.stop()
            self.highlighted = int(event.character) - 1
            self.action_select()


class ConfirmInstall(ModalScreen[bool]):
    BINDINGS = [("escape", "dismiss(False)", "Cancel")]

    def __init__(self, tool: Tool):
        super().__init__()
        self.tool = tool

    def compose(self) -> ComposeResult:
        with Vertical(id="box"):
            yield Static(Text(f"Install {self.tool.label}?", style=f"bold {ACCENT}"))
            yield Static("\nOfficial command that will run:\n")
            yield Static(Text(f"  {self.tool.install}"), id="cmd")
            yield Static("")
            yield Menu([("no", "No, go back"), ("yes", "Yes, install")], id="confirm")
            yield Static(Text("\nEsc to cancel", style="dim"))

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        self.dismiss(event.option.id == "yes")


class SetupApp(App[str]):
    CSS = f"""
    Screen {{ background: #141414; color: #d4d4d4; }}
    #page {{ height: 1fr; padding: 1 2; }}
    #welcome {{ width: 44; border: round {ACCENT}; padding: 0 1; }}
    #mascot {{ width: {WIDTH}; height: {HEIGHT}; margin: 1 0 0 10; }}
    #logo {{ width: 62; height: 6; margin: 1 0; }}
    #checks {{ height: 3; }}
    #ask {{ margin-top: 1; }}
    Menu, Menu:focus {{ height: auto; border: none; padding: 0; margin: 0; background: transparent; }}
    Menu > .option-list--option-highlighted, Menu:focus > .option-list--option-highlighted
        {{ background: transparent; }}
    #keys {{ margin-top: 1; color: #777777; }}
    ConfirmInstall {{ background: #141414; padding: 1 2; }}
    #box {{ height: auto; border: round {ACCENT}; padding: 1 2; }}
    """
    BINDINGS = [("r", "recheck", "Refresh"), ("q,escape", "quit", "Quit")]

    def __init__(self, which=shutil.which, run=subprocess.run):
        super().__init__()
        self.which, self.runner = which, run
        self.rows: list = []
        self.tick = 0

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="page", can_focus=False):
            yield Static(Text.assemble(("✻ ", ACCENT), ("Welcome to crewtop!", "bold")), id="welcome")
            yield Static(crew(0), id="mascot")
            yield Static(banner(0), id="logo")
            yield Static(id="checks")
            yield Static(id="ask")
            yield Menu([(t.key, t.label) for t in TOOLS]
                       + [("start", "Start crewtop"), ("quit", "Quit")], id="menu")
            yield Static("↑↓ or 1-5 to select · Enter to confirm · r refresh · q quit", id="keys")

    def on_mount(self) -> None:
        self.query_one("#menu", Menu).focus()
        self.set_interval(0.1, self.animate_frame)
        self.action_recheck()

    def animate_frame(self) -> None:
        self.tick += 1
        if len(self.screen_stack) > 1 or not self.query("#logo"):
            return
        self.query_one("#logo", Static).update(banner(self.tick))
        self.query_one("#mascot", Static).update(crew(self.tick))
        if not self.rows:
            self.draw_checks()

    def draw_checks(self) -> None:
        rows = self.rows or [(tool, None, None) for tool in TOOLS]
        frame = None if self.rows else self.tick
        self.query_one("#checks", Static).update(
            Text("\n").join(status(*row, frame) for row in rows))

    def action_recheck(self) -> None:
        self.rows = []
        self.draw_checks()
        self.query_one("#ask", Static).update(Text("Checking your setup…", style="dim"))
        self.check_tools()

    @work(thread=True, exclusive=True)
    def check_tools(self) -> None:
        rows = check(self.which, self.runner)
        self.call_from_thread(self.show_rows, rows)

    def show_rows(self, rows: list) -> None:
        self.rows = rows
        self.draw_checks()
        menu = self.query_one("#menu", Menu)
        for row in rows:
            menu.relabel(row[0].key, action(*row))
        found = {tool.key for tool, exe, _ in rows if exe}
        if not found:
            ask, style = "No agent is installed yet. Which one do you want to set up?", WARN
        elif not found & {"agy", "codex"}:
            ask, style = "The manager also needs Antigravity or Codex. What next?", WARN
        else:
            ask, style = "Everything is ready. What do you want to do?", "bold"
        self.query_one("#ask", Static).update(Text(ask, style=style))

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        key = event.option.id
        if key == "start":
            self.exit("start")
        elif key == "quit":
            self.exit()
        elif self.rows:  # ignore Enter while the check is still running
            tool, exe, _ = next(row for row in self.rows if row[0].key == key)
            if exe:
                self.in_terminal(f"Opening the {tool.label} sign-in screen. Exit the tool when done.", [exe, *tool.login])
            else:
                self.push_screen(ConfirmInstall(tool), lambda yes: yes and self.in_terminal(
                    f"Installing {tool.label}…", tool.install, shell=True,
                    after="If it still shows as not installed, close this window and open a new one."))

    def terminal(self):
        """Hand the real terminal to another program for a while."""
        return contextlib.nullcontext() if self.is_headless else self.suspend()

    def in_terminal(self, title: str, cmd, after: str = "", **kw) -> None:
        with self.terminal():
            if not self.is_headless:
                print(f"\n\033[1;36m{title}\033[0m\n")
            try:
                self.runner(cmd, **kw)
            except (OSError, KeyboardInterrupt) as error:
                if not self.is_headless:
                    print(f"\n{error}")
            if not self.is_headless:
                with contextlib.suppress(EOFError, KeyboardInterrupt):
                    input(f"\n{after}\nPress Enter to return to crewtop setup… ")
        self.action_recheck()


def main(which=shutil.which, run=subprocess.run) -> str | None:
    """Returns "start" when the user chose to open crewtop."""
    return SetupApp(which, run).run()
