"""A restarted agent must not be marked stopped by its old process."""
import asyncio
import sys

from crewtop.adapters import ClaudeCodeAdapter
from crewtop.agent import Agent


class FakeCli(ClaudeCodeAdapter):
    def command(self, resume):
        return [sys.executable, "-c", "import sys; sys.stdin.read()"]  # runs until stdin closes


async def test_old_process_exit_is_ignored_after_restart(tmp_path):
    events = []
    ad = FakeCli(Agent(name="a", cwd=str(tmp_path)), events.append)
    await ad.start()
    old_reader, old = ad._tasks[0], ad.proc
    old.terminate()
    await ad.start()  # the new process is up before the old one's exit is read
    await asyncio.wait_for(old_reader, 10)
    assert ad.running and not events
    reader = ad._tasks[0]
    await ad.stop()
    await asyncio.wait_for(reader, 10)
    assert [e.kind for e in events] == ["exit"]  # a real stop is still reported
