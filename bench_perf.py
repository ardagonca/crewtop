"""Repeatable isolated panel/TUI measurements; never connects to a live panel."""
import asyncio
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path


async def main():
    from aiohttp.test_utils import TestClient, TestServer
    from crewtop import uploads
    from crewtop.agent import Agent
    from crewtop.web.server import Hub, make_app
    from crewtop.parser import Event
    results = {}
    samples = []
    for _ in range(3):
        t = time.perf_counter()
        subprocess.run([sys.executable, '-c', 'import crewtop.app; import crewtop.web.server'], check=True)
        samples.append((time.perf_counter() - t) * 1000)
    results['import_startup_ms'] = round(statistics.median(samples), 2)
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
        uploads.UPLOADS = Path(folder) / 'uploads'
        hub = Hub(demo=True, store=Path(folder), cwd=folder)
        for n in range(6):
            a = Agent(name=f'w{n}', status='idle', cwd=folder)
            for i in range(2000):
                a.add_message(role='user' if i % 2 == 0 else 'assistant', text='message ' + str(i) + ' x' * 100)
            hub.agents.append(a)
        client = TestClient(TestServer(make_app(hub, 'bench', 8123)))
        await client.start_server()
        headers = {'Host': '127.0.0.1:8123', 'Cookie': 'crewtop_auth=bench'}
        for path in ['/api/agents', '/api/agents/w0/feed', '/api/agents/w0/feed?limit=50', '/api/skills', '/api/quota', '/api/workspace/changes', '/app.js']:
            samples = []
            for _ in range(10):
                t = time.perf_counter()
                async with client.get(path, headers=headers) as r:
                    await r.read()
                samples.append((time.perf_counter() - t) * 1000)
            results[path] = round(statistics.median(samples), 2)
        ws = await client.ws_connect('/ws', headers=headers)
        delays = []
        async def probe():
            for _ in range(100):
                t = time.perf_counter()
                await asyncio.sleep(.01)
                delays.append(max(0, time.perf_counter() - t - .01) * 1000)
        async def stream():
            for _ in range(100):
                for a in hub.agents:
                    hub.handle(a, Event('text', {'text': 'x'}))
                await asyncio.sleep(.01)
        await asyncio.gather(probe(), stream())
        await asyncio.sleep(.15)
        frames = 0
        while True:
            try:
                msg = await asyncio.wait_for(ws.receive_json(), .05)
                frames += msg.get('type') == 'message'
            except asyncio.TimeoutError:
                break
        results['stream_frames_600_chunks'] = frames
        results['loop_delay_p95_ms'] = round(sorted(delays)[94], 2)
        t, cpu = time.perf_counter(), time.process_time()
        await asyncio.sleep(3)
        results['panel_idle_cpu_pct'] = round(100 * (time.process_time() - cpu) / (time.perf_counter() - t), 2)
        await ws.close()
        await client.close()
        from crewtop.app import CrewtopApp
        app = CrewtopApp(demo=True, store=Path(folder), web_port=None)
        app.seed_demo = lambda: None
        t = time.perf_counter()
        async with app.run_test(size=(140, 45)):
            results['tui_mount_ms'] = round((time.perf_counter() - t) * 1000, 2)
            app.agents = hub.agents
            app.refresh_ui()
            await asyncio.sleep(.5)
            t, cpu = time.perf_counter(), time.process_time()
            await asyncio.sleep(5)
            results['tui_idle_cpu_pct'] = round(100 * (time.process_time() - cpu) / (time.perf_counter() - t), 2)
    print(json.dumps(results, indent=2))


if __name__ == '__main__':
    asyncio.run(main())
