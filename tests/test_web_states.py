"""Agent-state contracts and browser scenarios with intercepted HTTP and WebSocket traffic."""

import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "crewtop/web/static"


def test_status_styles():
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    for status in ("working", "waiting", "idle", "error"):
        assert f'.status-dot[data-status="{status}"]' in css
        assert f'.proc-state[data-status="{status}"]' in css
    assert "border-left: 3px solid var(--st-waiting-dot)" in css
    assert ".sidebar-empty.is-loading::before" in css
    assert "border-left: 3px solid var(--agent-ink)" in css


def test_agent_states_in_browser():
    node = shutil.which("node")
    if not node or subprocess.run([node, "-e", "require.resolve('playwright')"],
                                  capture_output=True).returncode:
        pytest.skip("Browser checks require Node with Playwright")
    result = subprocess.run([node, "-"], input=BROWSER, cwd=STATIC, text=True,
                            capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr


BROWSER = r"""
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');

async function check(browser) {
  const page = await browser.newPage({reducedMotion: 'no-preference'});
  page.setDefaultTimeout(4000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.addInitScript(() => {
    window.rings = 0;
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (...args) {
      if (this.matches('.status-dot')) window.rings++;
      return animate.apply(this, args);
    };
  });
  const worker = {name: 'alpha', status: 'working'};
  const pending = {name: 'ask', status: 'waiting', mode: 'plan', next_mode: 'edit',
    waiting_id: 'first', task: '<img src=x onerror=alert(1)>'};
  const agents = [worker, pending, {name: 'other', status: 'waiting', waiting_id: 'second',
    allow_disabled_reason: 'No next step'}, {name: 'broken', status: 'error'}];
  let socket, releaseList, releaseDecision;
  const posts = [];
  let listGate = new Promise(resolve => releaseList = resolve);
  await page.routeWebSocket('**/ws', ws => { socket = ws; });
  await page.route('**/*', async route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (path === '/api/manager') return route.fulfill({status: 404});
    if (path === '/api/agents') {
      await listGate;
      return route.fulfill({json: agents});
    }
    if (path.endsWith('/permission')) {
      posts.push([req.method(), path, req.postDataJSON()]);
      if (posts.length === 1) {
        await new Promise(resolve => releaseDecision = resolve);
        return route.fulfill({status: 409, body: 'Expired decision'});
      }
      pending.status = 'idle';
      return route.fulfill({json: {agent: pending}});
    }
    if (path.endsWith('/feed')) return route.fulfill({json: path.includes('broken') ?
      [{role: 'error', text: 'Process failed\nmore <b>details</b>'}] :
      [{role: 'agent', id: '1', text: 'Hello'}]});
    if (path.startsWith('/api/')) return route.fulfill({json: {}});
    return route.fulfill({path: path === '/' ? 'index.html' : path.slice(1)});
  });
  const el = selector => page.locator(selector);
  const input = el('#composer-input');
  await page.goto('http://localhost/');
  await el('.sidebar-empty.is-loading').waitFor();
  releaseList();
  await el('#chat-feed .msg-role-tag').waitFor();
  assert.deepEqual(await el('.proc-state').allTextContents(), ['Needs you','Needs you','Working','Error']);
  assert.equal(await el('.agent-error summary').first().innerText(), 'Process failed');
  assert.equal(await el('.operation img, .agent-error b').count(), 0);
  assert(await el('[data-decision=allow]').nth(1).isDisabled());
  const ink = await el('.msg-card').first().evaluate(e => e.style.getPropertyValue('--agent-ink'));
  let hash = 2166136261;
  for (const b of Buffer.from('alpha')) hash = Math.imul(hash ^ b, 16777619);
  assert.equal(ink, 'var(--agent-' + ((hash >>> 0) % 8 + 1) + ')');
  await el('#agent-filter').fill('missing');
  await el('#clear-filters-btn').waitFor();
  await el('#agent-filter').fill('');
  assert.equal(await page.evaluate(() => window.rings), 1);
  await input.fill('preserved');
  await el('[data-agent-name=ask]').click();
  assert.equal(await input.inputValue(), '');
  await input.press('a');
  await input.press('d');
  await input.press('j');
  assert.equal(await input.inputValue(), 'adj');
  await input.blur();
  await page.keyboard.press('Shift+A');
  await page.evaluate(() => {
    for (const options of [{repeat:true}, {isComposing:true}, {ctrlKey:true}])
      document.body.dispatchEvent(new KeyboardEvent('keydown', {key:'a', bubbles:true, ...options}));
  });
  assert.equal(await el('.agent-header [data-decision=allow]:enabled').count(), 1);
  const sent = page.waitForRequest('**/permission');
  await page.keyboard.press('a');
  await sent;
  await el('.agent-header [data-decision=allow]:disabled').waitFor();
  assert.equal(await el('.agent-row').first().locator('button[data-decision]:disabled').count(), 2);
  await page.keyboard.press('d');
  assert.deepEqual(posts, [['POST','/api/agents/ask/permission',{decision:'allow',waiting_id:'first'}]]);
  releaseDecision();
  await el('.agent-header .field-error').waitFor();
  await el('.agent-header [data-decision=deny]:enabled').waitFor();
  await page.keyboard.press('d');
  await el('#active-status-badge[data-status=idle]').waitFor();
  assert.equal(posts[1][2].decision, 'deny');
  assert.match(await el('#sidebar [aria-live=polite].sr-only').textContent(), /ask Idle/);
  await page.keyboard.press('k');
  await el('#active-agent-name').filter({hasText:'alpha'}).waitFor();
  assert.equal(await input.inputValue(), 'preserved');
  await page.keyboard.press('j');
  await el('#active-agent-name').filter({hasText:'ask'}).waitFor();
  assert.equal(await input.inputValue(), 'adj');
  listGate = new Promise(resolve => releaseList = resolve);
  await socket.close({code: 1001});
  await el('.offline-banner').waitFor();
  assert.match(await el('.offline-banner').innerText(), /Retrying in \d+s/);
  assert(await input.isDisabled());
  await el('.offline-banner button').click();
  await el('.offline-banner').filter({hasText:'Refreshing'}).waitFor();
  assert(await input.isDisabled());
  releaseList();
  await el('.offline-banner').waitFor({state:'hidden'});
  assert(await input.isEnabled());
  assert.equal(await input.inputValue(), 'adj');
  assert.equal(posts.length, 2);
  assert.equal(await page.evaluate(() => window.rings), 1);
  socket.send(JSON.stringify({type:'agent',agent:{name:'alpha',status:'idle'}}));
  await el('[data-agent-name=alpha] [data-status=idle]').first().waitFor();
  socket.send(JSON.stringify({type:'agent',agent:worker}));
  await page.waitForFunction(() => window.rings === 2);
  await page.emulateMedia({reducedMotion: 'reduce'});
  socket.send(JSON.stringify({type:'agent',agent:{name:'ask',status:'working'}}));
  await el('#active-status-badge[data-status=working]').waitFor();
  assert.equal(await page.evaluate(() => window.rings), 2);
  await page.keyboard.press('F1');
  await el('#shortcuts-modal').waitFor();
  await page.keyboard.press('k');
  assert.equal(await el('#active-agent-name').innerText(), 'ask');
  await el('#shortcuts-modal input[type=checkbox]').uncheck();
  await page.keyboard.press('Escape');
  await page.keyboard.press('k');
  assert.equal(await el('#active-agent-name').innerText(), 'ask');
  assert.deepEqual(errors, []);
}

(async () => {
  const browser = await chromium.launch(fs.existsSync(chromium.executablePath()) ? {} : {channel: 'msedge'});
  try { await check(browser); } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
