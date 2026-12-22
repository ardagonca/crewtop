import json
from unittest.mock import AsyncMock

import pytest

from crewtop.adapters import AgyAdapter, CodexAdapter
from crewtop.manager_policy import DEFAULT_MODEL, ManagerPolicy
from crewtop.web.server import Hub
from test_manager_policy import setup
from test_web import cl, H, login


def test_default_and_legacy_settings_migrate(tmp_path):
    p = ManagerPolicy(None, tmp_path)
    assert (p.backend, p.model) == ('agy', 'gemini-pro-orchestrator')
    for saved in ({'model': 'opus'}, {'auto_compact_pct': 55}):
        (tmp_path / 'manager-settings.json').write_text(json.dumps(saved))
        p = ManagerPolicy(None, tmp_path)
        assert (p.backend, p.model) == ('agy', DEFAULT_MODEL)
        assert json.loads((tmp_path / 'manager-settings.json').read_text())['backend'] == 'agy'
    p.update({'backend': 'codex', 'model': 'gpt-test'})
    assert ManagerPolicy(None, tmp_path).backend == 'codex'
    p.update({'backend': 'claude'})
    assert (p.backend, p.model) == ('claude', 'opus') and ManagerPolicy(None, tmp_path).backend == 'claude'
    with pytest.raises(ValueError, match='Claude'):
        p.update({'backend': 'claude', 'model': 'gemini-4-neon-high'})
    for model in ('claude-opus-4-7', 'Claude-Sonnet', 'haiku'):
        with pytest.raises(ValueError, match='Claude'):
            p.update({'backend': 'agy', 'model': model})


@pytest.mark.parametrize('backend,cls', [('agy', AgyAdapter), ('codex', CodexAdapter)])
async def test_backend_failure_never_falls_back(tmp_path, monkeypatch, backend, cls):
    hub = Hub(store=tmp_path, cwd=str(tmp_path))
    hub.manager_policy.update({'backend': backend, 'model': 'selected-model'})
    # Avoid external model inventory reads; the selected adapter must surface its failure.
    monkeypatch.setattr('crewtop.web.server.agy_models', lambda: [])
    manager = await hub.ensure_manager()
    monkeypatch.setattr(cls, 'start', AsyncMock(side_effect=OSError('chosen CLI failed')))
    await hub.submit(manager, 'hello')
    assert manager.backend == backend and manager.status == 'error'
    assert isinstance(hub.adapters[manager.id], cls)
    assert any('chosen CLI failed' in m.get('text', '') for m in manager.messages)


@pytest.mark.parametrize('backend', ['agy', 'codex'])
async def test_compact_uses_selected_backend(tmp_path, backend):
    hub, m, fake = await setup(tmp_path)
    hub.manager_policy.update({'backend': backend, 'model': 'summary-model'})
    # Fixture represents the selected backend, with no cross-backend session.
    m.backend, m.model = backend, 'summary-model'
    await hub.manager_policy.compact(m)
    assert m.backend == backend and m.manager_handoff == fake.summary
    assert fake.sent and 'Write a short handoff' in fake.sent[0]


async def test_backend_change_clears_foreign_session(tmp_path):
    hub, m, fake = await setup(tmp_path)
    hub.manager_policy.update({'backend': 'codex', 'model': 'gpt-test'})
    await hub.manager_policy.prepare(m)
    assert fake.stops == 1 and m.session_id is None and m.backend == 'codex'
    assert 'original goal' in m.manager_handoff and m.permission_mode == 'read-only'
    hub.demo = False
    assert isinstance(hub.adapter(m), CodexAdapter)


async def test_settings_api_backend_model_roundtrip(cl):
    c, _ = cl
    await login(c)
    r = await c.post('/api/manager/settings', headers=H(c), json={'backend': 'codex', 'model': 'gpt-test'})
    assert r.status == 200 and (await r.json())['backend'] == 'codex'
    d = await (await c.get('/api/manager/settings', headers=H(c))).json()
    assert d['model'] == 'gpt-test' and d['backends'] == ['claude', 'agy', 'codex']
    assert (await c.post('/api/manager/settings', headers=H(c), json={'backend': 'claude', 'model': 'gpt-test'})).status == 400
