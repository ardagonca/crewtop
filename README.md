<p align="center"><img src="docs/logo.svg" alt="crewtop mascot" width="330"></p>

<h1 align="center">crewtop</h1>

<p align="center">Run Claude Code, Antigravity and Codex CLI agents as one team, from your terminal.</p>

![crewtop opening animation](docs/splash.gif)

crewtop is a terminal app for working with several coding agents at once. You type a task, a manager agent splits it up, worker agents do the jobs, and you watch everything in one screen next to a built-in code editor. It is written in Python with [Textual](https://textual.textualize.io/) and needs no tmux or WSL.

![crewtop main screen](docs/main.png)

## Features

- **Manager and workers:** a Claude, Antigravity or Codex manager plans, starts workers and collects one combined report
- **One command box:** talk to a single agent, several agents, or all of them
- **Live view:** replies, tool calls, status, context usage and tokens for every agent
- **Built-in editor:** VS Code style explorer and tabs, syntax highlighting, quick open, git status and agent diffs
- **Token controls:** a total budget, a limit per worker and an eco mode
- **Safety:** separate git worktrees (optional) and step-by-step permission approval
- **Notifications:** a sound and a Windows notification when the crew needs you
- **Guided setup:** checks, installs and signs in to each CLI
- **Extras:** dashboard, reusable skills and resumable sessions
- **Web panel (optional):** the same crew in your browser, with a pixel-art [agent office](#agent-office)

## Requirements

- Python 3.11 or newer
- At least one agent CLI: Claude Code (`claude`), Antigravity (`agy`) or Codex (`codex`)
- The manager runs on any of the three; choose with `/manager-model`

## Installation

```bash
git clone https://github.com/ardagonca/crewtop.git
cd crewtop
python -m venv .venv
```

Activate the environment (`.venv\Scripts\Activate.ps1` on Windows PowerShell, `source .venv/bin/activate` on Linux and macOS), then:

```bash
pip install -e .
crewtop setup     # check the CLIs, install and sign in
crewtop           # start
```

To look around without any CLI, run `crewtop --demo`. Demo agents are fake and nothing is saved. Use `--no-splash` to skip the opening animation.

## Using crewtop

Write in the box at the bottom and press Enter. `Shift+Enter` or `Ctrl+J` adds a new line.

```text
refactor the auth module and add tests     goes to the manager (without one, to everyone)
@api fix the failing test                  goes to that agent
@docs @tests update the README             goes to both
@all report your status                    goes to everyone
```

Typing `/` or `@` opens a list of suggestions, including the values a command accepts.

![command menu](docs/commands.png)

### Commands

| Command | What it does |
|---|---|
| `/manager` | create the manager |
| `/manager-model` | choose the manager's backend and model |
| `/new` | open a new agent |
| `/stop`, `/resume`, `/rm` | stop, continue or remove agents |
| `/allow [name]` | give a waiting agent one step more permission and continue |
| `/mode name mode` | set an agent's permission mode |
| `/budget 500k\|off` | pause automatic manager work after this many tokens |
| `/agent-limit 500k\|off` | pause a worker after this many tokens |
| `/eco on\|off` | use fewer tokens |
| `/worktree on\|off` | give each new worker its own git worktree |
| `/notify on\|off\|test` | notifications |
| `/compact` | compact the manager's context |
| `/open path`, `/clear`, `/code`, `/help` | open a file, clear the feed, change layout, help |

### Keyboard shortcuts

| Key | Action | Key | Action |
|---|---|---|---|
| `F1` | help | `Ctrl+P` | quick open |
| `F2` | new agent | `Ctrl+F` | find in file |
| `F3` | manager | `Ctrl+G` | go to line |
| `F4` | dashboard | `Ctrl+S` | save |
| `F5` | token graphs | `Ctrl+W` | close tab |
| `F6` | web panel | `Ctrl+B` | show or hide explorer |
| `F7` | layout | `Ctrl+D` | diff of the last agent change |
| `F8` | allow and continue | `Ctrl+Q` | quit |

If you have unsaved edits in a file, an agent's change does not overwrite them in the editor; you get a warning instead.

## Manager and workers

The manager runs with restricted tools: it does not read or write code. It plans, starts workers, sends them tasks and summarizes the result. It is asked to pick the cheapest model that can do the job and to reuse idle workers.

Limits enforced by crewtop:

- At most 6 workers, and at most 12 automatic manager turns without a message from you
- At most one Opus worker at a time (for hard problems); no worker runs in a mode without a sandbox
- Workers stay inside the manager's folder
- Claude workers start without your MCP servers, which keeps their turns much cheaper

## Token controls

- **Budget:** `/budget 500k` pauses automatic manager work once that many tokens (cache reads included) have been used since crewtop started. Running agents are not cut off and your own messages still go through.
- **Limit per worker:** `/agent-limit 500k` warns at 80% and pauses a worker at the limit once its turn ends. `/resume name` grants it the same amount again, `/stop name` stops it and drops its held tasks.
- **Eco mode:** `/eco on` limits the crew to 3 workers and 4 automatic turns, shortens reports and compacts the manager at 20% context. A worker whose context has grown large restarts in a fresh session with a short project note left by earlier workers. Savings depend on the task.

## Permissions and safety

- An agent that needs permission is shown as `waiting`. `F8` raises its permission by one step and lets it continue. It never selects a mode without a sandbox.
- With `/worktree on`, each new worker gets its own git worktree and `crewtop/...` branch under `~/.crewtop/worktrees/`. Uncommitted changes are not visible there, and you merge the results yourself.
- Sign-in is handled by each CLI. crewtop does not see or store your credentials.

## Dashboard

`F4` shows context usage, quotas, tokens, projects, all sessions and the tool timeline of the selected agent.

![dashboard](docs/dashboard.png)

## Setup screen

![setup screen](docs/setup.png)

## Backends

| | Claude Code | Antigravity | Codex |
|---|---|---|---|
| Command | `claude` | `agy` | `codex` |
| Role | worker | manager or worker | manager or worker |
| Permission modes | `manual`, `acceptEdits`, `auto`, `plan`, `dontAsk`, `bypassPermissions` | `auto`, `accept-edits`, `plan`, `bypass` | `workspace-write`, `read-only`, `full-auto` |

To add another backend, implement `AgentAdapter` in `crewtop/adapters.py`. `ClaudeCodeAdapter` and `DemoAdapter` are examples.

## Skills

A skill is a reusable agent template: backend, model, mode and role prompt. `review`, `test` and `explain` are built in. Use one in any message (`@docs /review check auth.py`) or pick it in the new agent dialog.

Add your own as `~/.crewtop/skills/<name>.json`:

```json
{"description": "short description", "prompt": "role and instructions", "backend": "agy", "permission_mode": "auto"}
```

## Web panel

Install with `pip install -e ".[web]"`.

- The terminal app starts the panel by itself and `F6` opens it. Disable it with `--no-web`.
- `crewtop --web` runs only the panel. It binds to `127.0.0.1` and requires a token.
- `crewtop --web-tui` serves the terminal interface in a browser. **It has no token: anyone who can reach the address can run commands on your machine.** Keep it on `127.0.0.1` and use an SSH tunnel for remote access.

![web panel](docs/web.png)

### Agent office

Press **Office** in the web panel (a tab on phones) to see the crew in an isometric pixel-art room.

![agent office](docs/office.png)

- Every worker has a cubicle in its own colour, and the manager has a glass office. Working agents type at their desks.
- Idle agents go to the cafe, the library, the lounge, the arcade machines or the table tennis table.
- An agent that needs permission raises a hand, and one with an error sits under a rain cloud.
- Speech bubbles show the latest task or reply. The board on the wall sorts everyone into idle, working and needs attention.
- Click an agent for its status, tokens and task, and to open its chat. Scroll or pinch to zoom, drag to look around.

It is drawn in the browser without image files or libraries, and stops completely while closed.

## Where data is stored

Sessions, settings, skills and project notes live in `~/.crewtop/`. Agents belong to the folder crewtop was started in and resume on their next message.

## Development

```bash
pip install -e ".[web,test]"
pytest
```

## Known limitations

- Headless `claude -p` cannot ask for permission interactively. The tool is denied and the agent shows as `waiting`.
- The Codex model list is read from the CLI's own cache file, which is not a documented interface.
- A few dashboard features depend on what each CLI reports, so cost and quota are not available for every backend.
