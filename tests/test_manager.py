from crewtop.adapters import ClaudeCodeAdapter, AgyAdapter, CodexAdapter
import json
import pytest
from crewtop.agent import Agent
from crewtop.app import CrewtopApp
from crewtop.manager import MAX_AUTO_TURNS, MAX_WORKERS, build_prompt, build_report, check_spawn, parse_actions, turn_text


def mgr(tmp_path):
    return Agent(name="manager", cwd=str(tmp_path), model="opus", role="manager")


def spawn(tmp_path, agents=(), **kw):
    return check_spawn({"do": "spawn", "name": "w1", "task": "t", **kw}, mgr(tmp_path), list(agents))


def test_parse_actions():
    text = 'plan\n```crewtop\n[{"do":"spawn","name":"a"},{"do":"stop","name":"a"}]\n```\nand\n```crewtop\n{"do":"send","to":"a","text":"x"}\n```'
    acts, errs = parse_actions(text)
    assert [a["do"] for a in acts] == ["spawn", "stop", "send"] and not errs
    acts, errs = parse_actions("```crewtop\n[{oops\n```")
    assert not acts and "invalid JSON" in errs[0]
    assert parse_actions("no blocks here") == ([], [])
    assert parse_actions('```crewtop\n["x"]\n```')[1]  # a non-object action is reported


def test_spawn_policy(tmp_path):
    kw, why = spawn(tmp_path, backend="claude", model="haiku")
    assert kw["model"] == "haiku" and kw["permission_mode"] == "acceptEdits" and kw["parent"] == "manager" and not why
    assert spawn(tmp_path)[0]["backend"] == "agy"  # cheap default
    assert spawn(tmp_path, backend="agy")[0]["permission_mode"] == "auto"
    assert spawn(tmp_path, backend="claude", model="opus")[0]["model"] == "opus"
    busy = [Agent(name="big", parent="manager", model="claude-opus-5-6", status="idle")]
    assert "opus" in spawn(tmp_path, agents=busy, backend="claude", model="opus")[1]  # one at a time
    assert spawn(tmp_path, backend="claude", mode="bypassPermissions")[0]["permission_mode"] == "acceptEdits"  # never bypass
    assert spawn(tmp_path, backend="agy", mode="bypass")[0]["permission_mode"] == "auto"
    assert spawn(tmp_path, backend="gpt")[0] is None
    assert spawn(tmp_path, task="  ")[0] is None
    assert spawn(tmp_path, name="bad name!")[0] is None
    assert spawn(tmp_path, agents=[Agent(name="W1", status="working")])[0] is None  # active duplicate, case-insensitive
    assert spawn(tmp_path, cwd="..")[0] is None  # outside the manager's folder
    (tmp_path / "sub").mkdir()
    assert spawn(tmp_path, cwd="sub")[0]["cwd"].endswith("sub")
    full = [Agent(name=f"x{i}", parent="manager", status="idle") for i in range(MAX_WORKERS)]
    assert "limit" in spawn(tmp_path, agents=full)[1]


def test_manager_command_is_lean_and_toolless():
    m = Agent(name="manager", model="opus", role="manager", system_prompt="SYS")
    c = ClaudeCodeAdapter(m, print).command(None)
    assert c[c.index("--tools") + 1] == "" and c[c.index("--permission-mode") + 1] == "dontAsk"
    m.backend = "agy"
    cmd = AgyAdapter(m, print).command(None)
    assert "write_file(*)" in json.loads(cmd[cmd.index("--settings") + 1])["permissions"]["deny"]
    assert "--disable-slash-commands" in cmd
    m.backend = "codex"
    cmd = CodexAdapter(m, print).command()
    assert cmd[cmd.index("-s") + 1] == "read-only"
    assert "features.shell_tool=false" in cmd
    assert "--ignore-user-config" in cmd
    w = Agent(name="w", model="haiku", parent="manager")
    cmd = ClaudeCodeAdapter(w, print).command(None)
    assert "--strict-mcp-config" in cmd and "--tools" not in cmd
    plain = ClaudeCodeAdapter(Agent(name="p"), print).command(None)
    assert "--strict-mcp-config" not in plain  # your own agents keep your MCP tools


def test_prompt_mentions_models_and_rules():
    p = build_prompt(["gemini-helium-low", "gemini-4-neon-high"], "C:/proj")
    assert "gemini-helium-low" in p and "C:/proj" in p and "ROUTING" in p and "```crewtop" in p
    assert "unavailable" in build_prompt([], "x")
    p = build_prompt(["gemini-4-hydrogen-high", "gemini-4-hydrogen-low"], "x", ["gpt-6.3-astra"])
    assert 'agy "gemini-4-hydrogen-low"' in p and 'codex "gpt-6.3-astra"' in p and "gpt-6.2-sol" not in p


def test_report_and_turn_text():
    w = Agent(name="w", model="haiku", status="idle")
    w.add_message(role="user", text="do it")
    w.add_message(role="assistant", text="all done\nline2")
    w.tokens["output"] = 100
    assert turn_text(w) == "all done\nline2"
    r = build_report([w], [w], mgr("."))
    assert r.startswith("[crewtop report]") and "• w (claude haiku) idle — 100 tok" in r and "all done" in r and "Total all agents: 100 tok" in r


async def wait_team_done(app, pilot, timeout=25):
    for _ in range(int(timeout / 0.1)):
        await pilot.pause(0.1)
        m = app.manager
        ws = [a for a in app.agents if a.parent]
        if m.turns >= 2 and len(ws) == 2 and all(w.turns >= 1 and w.status == "idle" for w in ws) and m.status == "idle":
            return
    raise AssertionError([(a.name, a.status, a.turns) for a in app.agents])


async def test_manager_spawns_workers_and_receives_one_report(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path)  # team scenario
    async with app.run_test(size=(170, 50)) as pilot:
        await wait_team_done(app, pilot)
        m = app.manager
        ws = {a.name: a for a in app.agents if a.parent}
        assert set(ws) == {"refactor", "tests"}
        assert (ws["refactor"].backend, ws["refactor"].model) == ("agy", "gemini-helium-low")
        assert (ws["tests"].backend, ws["tests"].model) == ("agy", "gemini-helium-low")
        reports = [x for x in m.messages if x["role"] == "user" and x["text"].startswith("[crewtop report]")]
        assert len(reports) == 1 and m.turns == 2  # ONE report → one extra Opus turn, not one per worker
        assert "refactor" in reports[0]["text"] and "tests" in reports[0]["text"]
        assert task_text(ws["refactor"]) == "Refactor the auth module"
        txt = app.query_one("#cards").render().plain
        assert "♛" in txt and "↳manager" in txt


def task_text(a):
    return next(m["text"] for m in a.messages if m["role"] == "user")


async def test_plain_message_goes_to_manager_and_all_broadcasts(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path)
    async with app.run_test(size=(170, 50)) as pilot:
        await wait_team_done(app, pilot)
        turns = {a.name: a.turns for a in app.agents}
        await pilot.press(*"hello team", "enter")
        await pilot.pause(2.5)
        assert app.manager.turns == turns["manager"] + 1
        workers_before = {n: t for n, t in turns.items() if n != "manager"}
        assert {a.name: a.turns for a in app.agents if a.parent} == workers_before  # workers untouched
        await pilot.press(*"@all everyone", "enter")
        await pilot.pause(3)
        assert all(a.turns > turns[a.name] for a in app.agents)


async def test_rm_done_removes_idle_workers_only(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path)
    async with app.run_test(size=(170, 50)) as pilot:
        await wait_team_done(app, pilot)
        await pilot.press(*"/rm done", "enter")
        await pilot.pause(0.5)
        assert [a.name for a in app.agents] == ["manager"]


async def test_auto_turn_limit_stops_report_loop(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path)
    async with app.run_test(size=(170, 50)) as pilot:
        await wait_team_done(app, pilot)
        m, turns = app.manager, app.manager.turns
        app.auto[m.id] = MAX_AUTO_TURNS
        app.pending["manager"] = {next(a.id for a in app.agents if a.parent)}
        app.flush_reports("manager")
        await pilot.pause(0.5)
        assert m.turns == turns and not app.pending["manager"]


async def test_manager_command_creates_toolless_manager(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, scenario="flat")
    async with app.run_test(size=(170, 50)) as pilot:
        await pilot.press("f3")
        await pilot.pause(0.5)
        m = app.manager
        assert m and m.backend == "agy" and m.model == "gemini-pro-orchestrator" and m.role == "manager" and "MANAGER" in m.system_prompt and app.agents[0] is m
        await pilot.press("f3")  # only one manager
        await pilot.pause(0.2)
        assert sum(a.role == "manager" for a in app.agents) == 1


def test_stopped_workers_do_not_count_toward_limit(tmp_path):
    full = [Agent(name=f"x{i}", cwd=str(tmp_path), parent="manager", status="working") for i in range(MAX_WORKERS)]
    assert spawn(tmp_path, full)[0] is None
    full[0].status = "stopped"
    assert spawn(tmp_path, full)[0]


class FakeHost:
    """Minimal host for run_manager_actions: records what the shared runner did."""
    def __init__(self, boom=None):
        self.agents, self.boom, self.sent = [], boom, []

    def find(self, name):
        return next((a for a in self.agents if a.name == name), None)

    def spawn(self, coro):
        coro.close()

    async def submit(self, a, text):
        self.sent.append((a.name, text))

    async def stop_agent(self, a):
        a.status = "stopped"

    async def remove_agent(self, a):
        self.agents.remove(a)

    def add_worker(self, kw, act):
        if self.boom and kw["backend"] == self.boom[0]:
            raise self.boom[1]
        w = Agent(**kw)
        self.agents.append(w)
        return w


def run_batch(tmp_path, host):
    import asyncio
    import json

    from crewtop.manager import run_manager_actions
    m = mgr(tmp_path)
    host.agents.append(m)
    acts = [{"do": "spawn", "name": "web-design", "backend": "claude", "mode": "auto", "task": "a"},
            {"do": "spawn", "name": "api", "backend": "codex", "mode": "workspace-write", "task": "b"}]
    m.add_message(role="assistant", text="```crewtop\n" + json.dumps(acts) + "\n```")
    return asyncio.run(run_manager_actions(host, m))


def test_mixed_claude_codex_batch_spawns_both(tmp_path):
    host = FakeHost()
    assert run_batch(tmp_path, host) == []
    assert {(a.name, a.permission_mode) for a in host.agents if a.parent} == {("web-design", "auto"), ("api", "workspace-write")}


def test_action_errors_name_agent_and_exception_type(tmp_path):
    host = FakeHost(boom=("claude", KeyError("input")))
    assert run_batch(tmp_path, host) == ["spawn web-design: KeyError: input"]
    assert host.find("api") is not None  # the other action still ran
    host = FakeHost(boom=("codex", ValueError("nope")))
    assert run_batch(tmp_path, host) == ["spawn api: ValueError: nope"]


def test_backticks_in_json_string_do_not_end_block():
    from crewtop.manager import split_blocks, summarize
    text = 'x\n```crewtop\n[{"do":"send","to":"a","text":"use ```py code``` here"}]\n```\nbye'
    acts, errs = parse_actions(text)
    assert acts == [{"do": "send", "to": "a", "text": "use ```py code``` here"}] and not errs
    assert [p[0] for p in split_blocks(text)] == ["text", "block", "text"] and "crewtop" not in "".join(p[1] for p in split_blocks(text) if p[0] == "text")
    assert parse_actions("```crewtop\n[]\n```")[1] == []
    acts = [{"do": "spawn", "name": "web-api"}, {"do": "spawn", "name": "b"}, {"do": "send", "to": "web-design"}]
    assert summarize(acts) == "Started web-api, b, messaged web-design"


def test_split_blocks_streaming_and_unclosed():
    from crewtop.manager import OPEN, split_blocks
    for k in range(1, len(OPEN)):  # fence split across chunks: the partial fence never shows
        assert split_blocks("hello " + OPEN[:k], final=False) == [("text", "hello ")]
    assert split_blocks(OPEN + '\n[{"do":"st', final=False) == [("text", ""), ("block", '[{"do":"st', False)]
    assert parse_actions(OPEN + '\n[{"do":"stop","name":"a"}]')[1]  # unclosed: reported, not run
    assert parse_actions(OPEN + '\n[{"do":"stop","name":"a"}]')[0] == []
    assert split_blocks("```crewtopx\n", final=True) == [("text", "```crewtop"), ("text", "x\n")]


def test_action_fences_require_their_own_line_with_lf_or_crlf():
    import json
    for newline in ("\n", "\r\n"):
        action = {"do": "send", "to": "a", "text": 'quote " then ``` and a newline\n```\nend'}
        raw = json.dumps([action])
        text = newline.join(["```crewtop", raw, "  ``` \t", "After"])
        assert parse_actions(text) == ([action], [])
        actions, errors = parse_actions(newline.join(["```crewtop", raw, "``` trailing text"]))
        assert not actions and "unclosed" in errors[0]
