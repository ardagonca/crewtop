import asyncio
import gzip
from unittest.mock import AsyncMock

from crewtop.agent import Agent
from crewtop.parser import Event
from crewtop.quota import Quota
from crewtop.web.server import feed_page
from test_web import cl, H, login


async def test_feed_paging_routes_and_tool_cursor(cl):
    c, hub = cl
    await login(c)
    a = Agent(name="paged", status="idle")
    a.messages = [{"role": "user", "text": "start"},
                  {"role": "tool", "name": "Read", "input": {}, "result": "ok"},
                  {"role": "assistant", "text": "done"}]
    hub.agents.append(a)
    full = await (await c.get('/api/agents/paged/feed', headers=H(c))).json()
    assert [m['id'] for m in full] == ['0', '1', '1r', '2']
    page = await (await c.get('/api/agents/paged/feed?limit=2', headers=H(c))).json()
    assert page == full[-2:]
    assert feed_page(a, {'limit': '2', 'before': page[0]['id']}) == full[:2]
    assert feed_page(a, {'before': '1'}) == full[:1]
    assert feed_page(a, {'limit': '1', 'before': '999'}) == full[-1:]
    for query in ('limit=0', 'limit=-1', 'limit=10001', 'limit=x', 'before=bad'):
        assert (await c.get('/api/agents/paged/feed?' + query, headers=H(c))).status == 400
    hub.manager = a
    assert await (await c.get('/api/manager?limit=2', headers=H(c))).json() == page


async def test_stream_coalesces_and_flushes_before_result(cl):
    c, hub = cl
    await login(c)
    ws = await c.ws_connect('/ws', headers=H(c))
    a = Agent(name='stream', status='working')
    hub.agents.append(a)
    hub.push = AsyncMock()
    for _ in range(100):
        hub.handle(a, Event('text', {'text': 'x'}))
    await asyncio.sleep(.15)
    messages = [call.args[0] for call in hub.push.await_args_list if call.args[0]['type'] == 'message']
    assert len(messages) == 1 and messages[0]['msg']['text'] == 'x' * 100
    hub.handle(a, Event('text', {'text': 'tail'}))
    hub.emit({'type': 'agent', 'agent': hub.view(a)})
    await asyncio.sleep(.01)
    assert hub.push.await_args_list[-2].args[0]['msg']['text'].endswith('tail')
    assert hub.push.await_args_list[-1].args[0]['type'] == 'agent'
    await ws.close()


async def test_skills_single_flight_and_workspace_keys(cl, monkeypatch):
    c, hub = cl
    await login(c)
    calls = []
    def discover(cwd):
        calls.append(cwd)
        return {'providers': []}
    monkeypatch.setattr('crewtop.discovery.discover', discover)
    await asyncio.gather(*(c.get('/api/skills', headers=H(c)) for _ in range(5)))
    assert calls == [hub.cwd]
    assert (await c.get('/api/skills?cwd=elsewhere', headers=H(c))).status == 200
    assert calls[-1] == 'elsewhere' and len(calls) == 2


async def test_quota_concurrent_read_is_single_flight():
    calls = []
    def source():
        calls.append(True)
        return [], None, 'unavailable'
    q = Quota(lambda: ({}, 0), codex=source, agy=source)
    results = await asyncio.gather(*(q.get() for _ in range(10)))
    assert len(calls) == 2 and all(r == results[0] for r in results)


async def test_static_gzip_etag_and_head(cl):
    c, _ = cl
    await login(c)
    r = await c.get('/app.js', headers={**H(c), 'Accept-Encoding': 'gzip'}, auto_decompress=False)
    assert r.status == 200 and r.headers['Content-Encoding'] == 'gzip'
    data = gzip.decompress(await r.read())
    tag = r.headers['ETag']
    assert r.headers['Vary'] == 'Accept-Encoding'
    cached = await c.get('/app.js', headers={**H(c), 'If-None-Match': tag})
    assert cached.status == 304 and await cached.read() == b''
    modified = await c.get('/app.js', headers={**H(c), 'If-Modified-Since': r.headers['Last-Modified']})
    assert modified.status == 304
    plain = await c.get('/app.js', headers={**H(c), 'Accept-Encoding': 'gzip;q=0'})
    assert 'Content-Encoding' not in plain.headers and await plain.read() == data
    head = await c.head('/app.js', headers=H(c))
    assert head.status == 200 and await head.read() == b''


def test_empty_report_does_not_wake_manager(tmp_path):
    from crewtop.web.server import Hub
    hub = Hub(demo=True, cwd=str(tmp_path), store=tmp_path)
    a = Agent(name='worker', turns=1, status='idle', parent='manager')
    assert hub.manager_policy.fresh_workers([a]) == []
    a.status = 'error'
    a.add_message(role='info', text='permission denied')
    assert hub.manager_policy.fresh_workers([a]) == [a]


def test_home_changes_cache_and_switch(tmp_path, monkeypatch):
    from crewtop.workspace import Workspace
    from pathlib import Path
    now = [100.0]
    monkeypatch.setattr('crewtop.workspace.time.monotonic', lambda: now[0])
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    ws = Workspace(tmp_path, tmp_path / 'store')
    calls = []
    monkeypatch.setattr(ws, 'changes', lambda: calls.append(True) or {'files': []})
    ws.cached_changes()
    now[0] += 4
    ws.cached_changes()
    assert len(calls) == 1
    now[0] += 30
    ws.cached_changes()
    assert len(calls) == 2
    other = tmp_path / 'other'
    other.mkdir()
    ws.switch(str(other))
    ws.cached_changes()
    assert len(calls) == 3
