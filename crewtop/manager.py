"""Manager agent: a claude, agy or codex planner that starts and commands worker agents.

Protocol: the manager writes ```crewtop fenced JSON``` (a list of actions) in its reply; crewtop executes them
and, once the workers are done, sends the manager ONE combined report (so the expensive model is woken once,
not once per worker).
"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import tomllib
import os
from pathlib import Path

from .agent import REPORT_TAG, Agent

MAX_WORKERS = 6
READ_CHARS = 8000
MAX_AUTO_TURNS = 12  # manager turns triggered by reports before it must wait for the user again
MANAGER_MODE = {"claude": "dontAsk", "agy": "plan", "codex": "read-only"}  # a manager only plans
MAX_OPUS = 1  # Opus is for hard problems only: never more than one such worker alive
WORKER_MODES = {"claude": ("acceptEdits", "auto", "plan", "dontAsk", "manual"), "agy": ("auto", "accept-edits", "plan"),
               "codex": ("workspace-write", "read-only")}  # never a mode without a sandbox
DEFAULT_MODE = {"claude": "acceptEdits", "agy": "auto", "codex": "workspace-write"}
DEFAULT_MODEL = {"claude": "sonnet", "agy": "", "codex": ""}
NAME_RE = re.compile(r"^[\w.-]{1,24}$")
OPEN = "```crewtop"
BODY_RE = re.compile(r"[ \t]*\r?\n(.*?)^[ \t]*```[ \t]*\r?$", re.S | re.M)  # only a closing fence on its own line ends the block

PROMPT = """\
You are the MANAGER of a team of coding agents running inside crewtop. Pick each worker with the ROUTING table. \
You have NO tools: you never read or write code \
yourself. You plan, delegate, and report to the user. Answer the user in the user's language, briefly.

WORKERS you can start
- backend "claude": model "haiku" (search, summaries, simple edits), model "sonnet" (real coding), model "opus" (hard problems \
only; at most one alive).
- backend "agy" (Gemini via Antigravity CLI): {agy_models} A lower effort suffix (-low, -medium) is cheaper; use the \
lowest that can do the job. Omit "model" to use the CLI default.
- backend "codex" (OpenAI Codex CLI): omit "model" for the CLI default. Modes: "workspace-write" (default; edits files and runs \
sandboxed commands) or "read-only".
- mode: claude default "acceptEdits" (can edit files, CANNOT run shell commands); agy default "auto" (can edit AND run \
shell commands). If a task must run tests or commands, give it to an agy worker, or a claude worker with mode "auto".

ROUTING (first choice, then fallback; a user's explicit wish wins)
{routing}

TOKEN RULES (this is your main job; every token you or a worker uses costs the user)
1. Delegate anything that needs reading or writing code. Do not paste code in your replies.
2. Pick the cheapest model that can do the job. Use "opus" only for hard bugs, architecture or review, or after a cheaper worker failed.
3. Prefer "send" to an existing idle worker (its context is already loaded) over starting a new one.
4. Task text must be self-contained and short: goal, file paths, done-criteria, and "reply in at most 10 lines". \
Workers cannot see each other or this chat.
5. Run independent tasks in parallel (several actions in one reply). Run dependent ones one after another.
6. Stop workers you no longer need. At most {max_workers} workers alive.
7. Keep your own replies short: you re-read this whole conversation on every turn.

HOW TO ACT: put a JSON list of actions in a fenced block labelled crewtop:
```crewtop
[{{"do": "spawn", "name": "fix-auth", "backend": "agy", "mode": "auto", "cwd": ".", "task": "..."}},
 {{"do": "send", "to": "fix-auth", "text": "..."}},
 {{"do": "stop", "name": "fix-auth"}}]
```
Use {{"do": "read", "name": "fix-auth"}} to get the worker's latest reply without a worker turn. \
For more pages use the returned zero-based character "offset".
"cwd" is relative to {cwd}. After you spawn/send/read, end your reply with ONE short status line for the user, then stop: \
crewtop sends you ONE combined "[crewtop report]" when the workers finish. Do not poll or ask for status. \
When everything is done, answer the user with the result and no crewtop block."""

PROMPT += "\nAttachments include upload ids and absolute paths. Pass attachments: [id, ...] in spawn/send actions when workers need those files. Include their paths in the task as well."


def agy_models() -> list[str]:
    """Model ids from `agy models` (empty if agy is missing or slow)."""
    exe = shutil.which("agy")
    if not exe:
        return []
    try:
        out = subprocess.run([exe, "models"], capture_output=True, text=True, timeout=20, encoding="utf-8").stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [ln.split("\t")[0].strip() for ln in out.splitlines() if "\t" in ln]


def codex_models() -> list[str]:
    """Models your Codex account can use. The CLI has no list command, so read the catalog it caches
    (models_cache.json, undocumented) and put the model from config.toml first; either may be missing."""
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    names = []
    try:
        names.append(tomllib.loads((home / "config.toml").read_text(encoding="utf-8")).get("model"))
    except (OSError, ValueError):
        pass
    try:
        models = json.loads((home / "models_cache.json").read_text(encoding="utf-8"))["models"]
        listed = [m for m in models if isinstance(m, dict) and m.get("visibility") == "list"]
        names += [m.get("slug") for m in sorted(listed, key=lambda m: m["priority"] if isinstance(m.get("priority"), int) else 999)]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return list(dict.fromkeys(n for n in names if isinstance(n, str) and n and " " not in n))


# task kind -> (backend, model) in order of preference; agy and codex entries are offered only if the account lists them
ROUTES = (("writing code", (("claude", "sonnet"), ("codex", "gpt-6.2-sol"))),
          ("hard bug, architecture, review", (("claude", "opus"), ("codex", "gpt-6.3-astra"))),
          ("small or repetitive jobs", (("agy", "gemini-4-hydrogen"), ("codex", "gpt-6-luna"), ("claude", "haiku"))))


def routing(agy: list[str], codex: list[str]) -> str:
    lines = []
    for task, choices in ROUTES:
        found = []
        for backend, model in choices:
            if backend == "agy":  # ids carry an effort suffix: take the cheapest listed
                ids = [m for m in agy if m == model or m.startswith(model + "-")]
                model = min(ids, key=lambda m: next((i for i, e in enumerate(("-low", "-medium")) if m.endswith(e)), 2), default="")
            elif backend == "codex" and model not in codex:
                model = ""
            if model:
                found.append(f'{backend} "{model}"')
        lines.append(f"- {task}: " + (", then ".join(found) or 'any backend, omit "model"'))
    return "\n".join(lines)


def build_prompt(models: list[str], cwd: str, codex: list[str] | None = None) -> str:
    listing = ("models: " + ", ".join(models) + ".") if models else "(model list unavailable)."
    return PROMPT.format(agy_models=listing, routing=routing(models, codex or []), max_workers=MAX_WORKERS, cwd=cwd)


def split_blocks(text: str, final: bool = True) -> list[tuple]:
    """Split a reply into ("text", str) and ("block", raw_json, closed) parts. While streaming (final=False) a trailing partial
    opening fence (a fence split across chunks) is held back from the text."""
    out, pos = [], 0
    while (i := text.find(OPEN, pos)) >= 0:
        end = i + len(OPEN)
        if end < len(text) and not text[end].isspace():  # ```crewtopx is not ours
            out.append(("text", text[pos:end]))
            pos = end
            continue
        out.append(("text", text[pos:i]))
        if m := BODY_RE.match(text, end):
            out.append(("block", m.group(1), True))
            pos = m.end()
        else:
            out.append(("block", text[end:].strip(), False))
            return out
    tail = text[pos:]
    if not final:
        for k in range(len(OPEN) - 1, 0, -1):
            if tail.endswith(OPEN[:k]):
                tail = tail[:-k]
                break
    return out + [("text", tail)]


def parse_block(raw: str) -> tuple[list[dict], list[str]]:
    try:
        data = json.loads(raw)
    except ValueError as e:
        return [], [f"invalid JSON in crewtop block: {e}"]
    acts, errs = [], []
    for a in data if isinstance(data, list) else [data]:
        ok = isinstance(a, dict) and a.get("do")
        (acts if ok else errs).append(a if ok else f"bad action: {a!r}")
    return acts, errs


def parse_actions(text: str) -> tuple[list[dict], list[str]]:
    """(actions, errors) from every ```crewtop block in the manager's reply."""
    acts, errs = [], []
    for kind, *rest in split_blocks(text):
        if kind != "block":
            continue
        if not rest[1]:
            errs.append("unclosed crewtop block (no closing ``` on its own line): its actions were not run")
            continue
        a, e = parse_block(rest[0])
        acts += a
        errs += e
    return acts, errs


def summarize(acts: list[dict]) -> str:
    """'Started web-api, messaged web-design' from parsed actions."""
    verbs = {"spawn": ("Started", "name"), "send": ("messaged", "to"), "stop": ("stopped", "name"),
             "read": ("read", "name")}
    parts = []
    for do, (verb, key) in verbs.items():
        names = [str(a.get(key) or a.get("name") or "?") for a in acts if a["do"] == do]
        if names:
            parts.append(f"{verb} {', '.join(names)}")
    if other := [a["do"] for a in acts if a["do"] not in verbs]:
        parts.append(f"unknown action {', '.join(map(str, other))}")
    s = ", ".join(parts)
    return s[:1].upper() + s[1:]


REPLACEABLE = ("idle", "stopped", "error", "waiting")  # finished: a spawn with the same name replaces it


def check_spawn(act: dict, mgr: Agent, agents: list[Agent], workspace: str | Path | None = None,
                max_workers: int = MAX_WORKERS) -> tuple[dict | None, str]:
    """Validate a spawn action against the policy. Returns (Agent kwargs, "") or (None, reason)."""
    name = str(act.get("name", ""))
    backend = act.get("backend", "agy")
    model = str(act.get("model") or DEFAULT_MODEL.get(backend, ""))
    if not NAME_RE.match(name):
        return None, f"spawn: bad name {name!r} (use letters, digits, - _ . up to 24 chars)"
    old = next((a for a in agents if a.name.lower() == name.lower()), None)
    if old and (old.role == "manager" or old.limit_paused or old.status not in REPLACEABLE):
        return None, f"spawn: name {name!r} already exists and is still active (use send to reuse it)"
    agents = [a for a in agents if a is not old]  # a finished agent is replaced by the caller, so it doesn't count
    if backend not in WORKER_MODES:
        return None, f"spawn {name}: backend must be claude, agy or codex"
    if "opus" in model.lower() and sum(a.parent == mgr.name and "opus" in a.model.lower() and a.status not in ("stopped", "error")
                                       for a in agents) >= MAX_OPUS:
        return None, f"spawn {name}: only {MAX_OPUS} opus worker at a time; use sonnet, or stop the other one first"
    if sum(a.parent == mgr.name and a.status not in ("stopped", "error") for a in agents) >= max_workers:  # finished ones are free
        return None, f"spawn {name}: worker limit {max_workers} reached; stop one first"
    if not str(act.get("task", "")).strip():
        return None, f"spawn {name}: empty task"
    base = Path(workspace or mgr.cwd).resolve()
    cwd = (base / str(act.get("cwd") or ".")).resolve()
    if not cwd.is_dir() or not cwd.is_relative_to(base):
        return None, f"spawn {name}: cwd must be an existing folder inside {base}"
    mode = act.get("mode") if act.get("mode") in WORKER_MODES[backend] else DEFAULT_MODE[backend]  # never bypass
    return {"name": name, "backend": backend, "model": model, "permission_mode": mode, "cwd": str(cwd),
            "role": "worker", "parent": mgr.name, "status": "idle"}, ""


def action_error(act: dict, e: Exception) -> str:
    """'spawn web-design: KeyError: input' — which action, on which agent, and what kind of failure."""
    who = act.get("name") or act.get("to") or ""
    return f"{act.get('do')}{' ' + str(who) if who else ''}: {type(e).__name__}: {e.args[0] if isinstance(e, KeyError) and e.args else e}"


async def run_manager_actions(host, mgr: Agent, reads: list[str] | None = None) -> list[str]:
    """Execute the manager's actions, collecting requested pages in reads and returning errors.

    host needs: agents, find(name), spawn(coro), submit(a, text), stop_agent(a), remove_agent(a), add_worker(kw, act) -> Agent.
    """
    acts, errs = parse_actions(turn_text(mgr))
    for act in acts:
        try:  # one failing action must not cancel the rest of the batch
            do = act.get("do")
            from .uploads import resolve
            files = resolve(act.get("attachments", []))
            if do == "spawn":
                workspace = getattr(host, "workspace", None)
                limits = getattr(host, "limits", None)
                from .eco import MAX_WORKERS as ECO_WORKERS
                cap = ECO_WORKERS if limits and limits.eco else MAX_WORKERS
                kw, why = check_spawn(act, mgr, host.agents, workspace.path if workspace else None, cap)
                if kw is None:
                    errs.append(why)
                    continue
                if old := next((a for a in host.agents if a.name.lower() == kw["name"].lower()), None):
                    await host.remove_agent(old)  # same name as a finished agent: replace, no duplicate
                if limits and limits.worktree:
                    from .core import add_worktree
                    kw["cwd"] = str(await asyncio.to_thread(add_worktree, Path(kw["cwd"]), host.store, kw["name"]))
                w = host.add_worker(kw, act)
                if "worktrees" in Path(w.cwd).parts:  # absolute paths in the task would point at the main folder
                    act["task"] = (f"Work only inside your current directory, a separate git worktree at {w.cwd}. "
                                   f"Read and write project files there, not at their original paths.\n\n{act['task']}")
                host.spawn(host.submit(w, str(act["task"]), files) if files else host.submit(w, str(act["task"])))
                continue
            w = host.find(str(act.get("to") or act.get("name") or ""))
            if do not in ("send", "stop", "read") or w is None or w.parent != mgr.name:
                errs.append(f"{do}: unknown action or no such worker of yours ({act.get('to') or act.get('name')!r})")
            elif do == "read":
                offset = act.get("offset", 0)
                if type(offset) is not int or offset < 0:
                    errs.append(f"read {w.name}: offset must be a non-negative integer")
                    continue
                body = turn_text(w)
                end = min(offset + READ_CHARS, len(body))
                more = f', next "offset": {end}' if end < len(body) else ""
                if reads is not None:
                    reads.append(f"Read {w.name} ({len(body) - end} characters remaining{more}):\n"
                                 + (body[offset:end] or "(no text)"))
            elif do == "send":
                host.spawn(host.submit(w, str(act.get("text", "")), files) if files else host.submit(w, str(act.get("text", ""))))
                if w.limit_paused and reads is not None:
                    reads.append(f"{w.name} paused by token limit. Task held until the user continues.")
            elif w.limit_paused:
                errs.append(f"stop {w.name}: paused by token limit. Only the user can continue or stop it.")
            else:
                await host.stop_agent(w)
        except Exception as e:
            errs.append(action_error(act, e))
    return errs


def turn_text(a: Agent) -> str:
    """Assistant text of the agent's latest turn."""
    out = []
    for m in reversed(a.messages):
        if m["role"] == "user" and not m.get("queued"):
            break
        if m["role"] == "assistant":
            out.append(m["text"])
    return "\n".join(reversed(out)).strip()


def report_line(a: Agent, limit: int = 1200) -> str:
    head = f"• {a.name} ({a.backend} {a.model or 'default'}) {a.status} — {a.total_tokens} tok, ctx {a.ctx_pct}%"
    if a.backend == "claude":
        head += f", ${a.cost:.3f}"
    if "worktrees" in Path(a.cwd).parts:
        head += f" — separate worktree (changes are NOT in the main folder): {a.cwd}"
    body = turn_text(a)
    if a.limit_paused:
        head += " — paused by token limit. Only the user can continue or stop this worker"
    if a.status in ("waiting", "error"):
        info = next((m["text"] for m in reversed(a.messages) if m["role"] == "info"), "")
        body = (info + "\n" + body).strip()
    notes = ""
    if limit < 1200:  # eco: keep the answer itself; the NOTES block only matters when the answer is cut
        from .eco import extract, without_notes
        notes, body = extract(body), without_notes(body) or body
    if len(body) > limit:
        body = body[:limit] + f'… (cut) use {{"do":"read","name":"{a.name}"}}' + (f"\nNotes: {notes}" if notes else "")
    return head + ":\n  " + (body.replace("\n", "\n  ") or "(no text)")


def build_report(workers: list[Agent], everyone: list[Agent], mgr: Agent, limit: int = 1200) -> str:
    total = sum(x.total_tokens for x in everyone)
    cost = sum(x.cost for x in everyone)
    tail = f"Total all agents: {total} tok, ${cost:.3f}. Your own context: {mgr.ctx_pct}%."
    if mgr.ctx_pct >= 70:
        tail += " Your context is filling up: keep replies minimal."
    return REPORT_TAG + "\n" + "\n".join(report_line(w, limit) for w in workers) + "\n" + tail
