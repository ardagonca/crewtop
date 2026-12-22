import json
from unittest.mock import AsyncMock, Mock

from crewtop.agent import REPORT_TAG, Agent
from crewtop.core import ManagerCore
from crewtop.manager import READ_CHARS, build_prompt, report_line, summarize


async def report(worker, *actions):
    manager = Agent("manager", role="manager")
    manager.add_message(role="assistant", text="```crewtop\n" + json.dumps(actions) + "\n```")
    host = ManagerCore()
    host.limits = Mock(budget=0)
    host.manager_policy = Mock(maybe_compact=AsyncMock())
    host.find = lambda name: worker if name == worker.name else None
    host.auto_turn = Mock()
    host.submit = Mock()
    await host.run_actions(manager)
    host.submit.assert_not_called()
    host.auto_turn.assert_called_once()
    target, text = host.auto_turn.call_args.args
    assert target is manager and text.startswith(REPORT_TAG)
    return text


async def test_read_latest_turn():
    w = Agent("api", parent="manager")
    w.add_message(role="assistant", text="previous")
    w.add_message(role="user", text="new request")
    w.add_message(role="assistant", text="x" * 1500)
    w.add_message(role="info", text="hidden")
    w.add_message(role="assistant", text="last line")
    action = {"do": "read", "name": "api"}
    assert summarize([action]) == "Read api"
    assert '"read"' in build_prompt([], ".")
    assert "(cut)" in report_line(w) and '"read"' in report_line(w)
    text = await report(w, action)
    assert "x" * 1500 + "\nlast line" in text
    assert all(s not in text for s in ("previous", "new request", "hidden", "ACTION ERRORS"))


async def test_read_pages_and_mixed_errors():
    w = Agent("api", parent="manager")
    w.add_message(role="assistant", text="a" * READ_CHARS + "tail")
    action = {"do": "read", "name": "api"}
    first = await report(w, action, dict(action, name="missing"))
    assert "a" * READ_CHARS in first and "tail" not in first
    assert f'4 characters remaining, next "offset": {READ_CHARS}' in first
    assert "ACTION ERRORS" in first and "missing" in first
    last = await report(w, dict(action, offset=READ_CHARS))
    assert last.endswith("tail") and "0 characters remaining" in last


async def test_read_rejects_foreign_workers_and_invalid_offsets():
    w = Agent("api", parent="other")
    w.add_message(role="assistant", text="private")
    action = {"do": "read", "name": "api"}
    text = await report(w, action)
    assert "no such worker" in text and "private" not in text
    w.parent = "manager"
    for offset in (-1, True, 1.5, "1", None):
        text = await report(w, dict(action, offset=offset))
        assert "ACTION ERRORS" in text and "offset" in text and "private" not in text
