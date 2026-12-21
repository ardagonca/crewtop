"""`crewtop setup`: first-run screen that checks the agent CLIs and walks through signing in.

Sign-in is always done by each CLI itself; crewtop never sees or stores credentials.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from typing import Callable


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
    Tool("claude", "Claude Code", "alt ajan",
         "curl -fsSL https://claude.ai/install.cmd -o install.cmd && install.cmd && del install.cmd",
         "curl -fsSL https://claude.ai/install.sh | bash",
         ("auth", "login"), ("auth", "status")),
    Tool("agy", "Antigravity", "manager veya alt ajan",
         "curl -fsSL https://antigravity.google/cli/install.cmd -o install.cmd && install.cmd && del install.cmd",
         "curl -fsSL https://antigravity.google/cli/install.sh | bash",
         (), None),  # plain `agy` asks to sign in on first start
    Tool("codex", "Codex", "manager veya alt ajan",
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


def show(rows, say: Callable[[str], None] = print) -> None:
    say("\ncrewtop kurulum\n" + "-" * 60)
    for n, (tool, exe, ok) in enumerate(rows, 1):
        if not exe:
            state = "KURULU DEĞİL"
        else:
            state = {True: "hazır", False: "kurulu, giriş yapılmamış", None: "kurulu (giriş durumu bilinmiyor)"}[ok]
        say(f" {n}) {tool.label:<12} {state:<34} {tool.role}")
    say("-" * 60)
    found = {tool.key for tool, exe, _ in rows if exe}
    if not found:
        say("Henüz hiçbiri kurulu değil. En az birini kur.")
    elif not found & {"agy", "codex"}:
        say("Alt ajanlar hazır. Manager için Antigravity ya da Codex de lazım.")


def main(which=shutil.which, run=subprocess.run, ask: Callable[[str], str] = input,
         say: Callable[[str], None] = print) -> int:
    try:
        while True:
            rows = check(which, run)
            show(rows, say)
            choice = ask("\nNumara seç (kur / giriş yap), Enter = yenile, q = çık: ").strip().lower()
            if choice == "q":
                return 0
            if choice not in [str(n) for n in range(1, len(rows) + 1)]:
                continue
            tool, exe, _ = rows[int(choice) - 1]
            if exe:
                say(f"\n{tool.label} kendi giriş ekranını açıyor. Bitince çık, buraya dönersin.")
                run([exe, *tool.login])
                continue
            say(f"\n{tool.label} kurmak için resmi komut:\n\n  {tool.install}\n")
            if ask("Şimdi çalıştırayım mı? [e/H]: ").strip().lower() == "e":
                run(tool.install, shell=True)
                say("\nKurulum bittiyse ve hâlâ 'KURULU DEĞİL' görünüyorsa bu pencereyi kapatıp yeniden aç (PATH yenilensin).")
    except (KeyboardInterrupt, EOFError):
        say("")
        return 0
