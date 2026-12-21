"""Explicit real-manager smoke turn, isolated from saved/live crewtop sessions."""
import asyncio
import tempfile
from pathlib import Path

from crewtop import uploads
from crewtop.manager import turn_text
from crewtop.web.server import Hub


async def main():
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
        root = Path(folder)
        uploads.UPLOADS = root / 'uploads'
        uploads.UPLOADS.mkdir()
        hub = Hub(store=root / 'store', cwd=folder)
        manager = await hub.ensure_manager()
        hub.manager_policy.update({'auto_compact_pct': 0})
        try:
            await hub.submit(manager, 'Do not use tools or start workers. Reply exactly: MANAGER_AGY_OK')
            for _ in range(600):
                if manager.status != 'working':
                    break
                await asyncio.sleep(.1)
            print('backend:', manager.backend, 'model:', manager.model, 'status:', manager.status)
            print('reply:', turn_text(manager))
            for m in manager.messages:
                if m['role'] == 'info':
                    print(m['text'])
            print('tool calls:', sum(m['role'] == 'tool' for m in manager.messages))
        finally:
            await hub.close()
            await asyncio.gather(*list(hub._tasks), return_exceptions=True)


if __name__ == '__main__':
    asyncio.run(main())
