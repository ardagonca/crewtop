"""Exercise feed pagination, scroll anchoring and socket batches in a real browser."""

import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "crewtop/web/static"


def test_feed_window_contract():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert "FEED_PAGE_SIZE = 100;" in js
    assert "FEED_WINDOW = 300;" in js
    assert "STREAM_THROTTLE_MS = 100;" in js
    assert "overflow-anchor: none" in css
    assert "color: var(--agent-ink)" in css
    assert "border-left: 3px solid var(--agent-ink)" in css


def test_feed_in_browser():
    node = shutil.which("node")
    if not node or subprocess.run([node, "-e", "require.resolve('playwright')"],
                                  capture_output=True, timeout=10).returncode:
        pytest.skip("Browser checks require Node with Playwright")
    result = subprocess.run([node, "-"], input=BROWSER, cwd=STATIC, text=True,
                            capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr


BROWSER = r"""
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');

async function check(browser) {
  const page = await browser.newPage({viewport: {width: 1060, height: 800}});
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on('pageerror', err => errors.push(err.message));
  const name = 'caf\u00e9';
  const history = Array.from({length: 1000}, (_, i) => ({
    id: i === 900 ? '900r' : String(i), role: i % 5 ? 'agent' : 'result',
    text: 'Row ' + i + ' lorem ipsum'.repeat(i % 17)
  }));
  history[999].text = '<img src=x onerror=alert(1)> [bad](javascript:alert(1)) **safe**';
  history[998].role = 'tool';
  history[998].text = 'Read file\n<script>alert(1)</script>';
  let socket, holdPage, releasePage;
  const queries = [];
  await page.routeWebSocket('**/ws', ws => { socket = ws; });
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    if (path === '/api/manager') return route.fulfill({status: 404});
    if (path === '/api/agents') return route.fulfill({json: [{name, status:'working'}]});
    if (path.endsWith('/feed')) {
      queries.push(url.search);
      const cursor = url.searchParams.get('before');
      if (cursor && holdPage) await holdPage;
      const end = cursor === null ? history.length : history.findIndex(row => row.id === cursor);
      const rows = history.slice(Math.max(0, end - Number(url.searchParams.get('limit'))), end);
      return route.fulfill({json: rows});
    }
    if (path.startsWith('/api/')) return route.fulfill({json:{}});
    return route.fulfill({path: path === '/' ? 'index.html' : path.slice(1)});
  });
  await page.goto('http://localhost/');
  const feed = page.locator('#chat-feed');
  const cards = feed.locator('.msg-card');
  const live = page.locator('.feed-container [aria-live=polite]');
  const pill = page.locator('#jump-latest-btn');
  const send = (id, text, role='agent') => socket.send(JSON.stringify({type:'message', name, msg:{id, role, text}}));
  const scroll = distance => feed.evaluate((e, px) => {
    e.scrollTop = e.scrollHeight - e.clientHeight - px;
    return e.scrollTop;
  }, distance);
  const waitForCount = n => page.waitForFunction(n => document.querySelector('#jump-latest-btn span').textContent === n + ' new', n);
  const waitForBottom = () => page.waitForFunction(() => {
    const e = document.querySelector('#chat-feed');
    return e.scrollHeight - e.scrollTop - e.clientHeight <= 1;
  });
  await cards.last().waitFor();
  assert.equal(await cards.count(), 100);
  assert.equal(await live.innerText(), '');
  assert.equal(await feed.locator('img,script,a[href^="javascript:"]').count(), 0);
  assert.equal(await cards.last().locator('strong').innerText(), 'safe');
  let hash = 0x811c9dc5;
  for (const b of Buffer.from(name)) hash = Math.imul(hash ^ b, 0x01000193);
  assert.equal(await cards.last().evaluate(e => e.style.getPropertyValue('--agent-ink')),
    'var(--agent-' + ((hash >>> 0) % 8 + 1) + ')');
  assert.equal(await cards.last().locator('.msg-role-tag').innerText(), name);
  const tool = feed.locator('[data-msg-id="998"] details');
  assert.equal(await tool.evaluate(e => e.open), false);
  await tool.locator('summary').press('Enter');
  assert.equal(await tool.evaluate(e => e.open), true);
  await tool.locator('summary').press('Enter');

  await scroll(80);
  send('1000', 'At the boundary', 'user');
  await feed.locator('[data-msg-id="1000"]').waitFor();
  await waitForBottom();
  assert(await pill.isHidden());
  const position = await scroll(81);
  send('1001', '**growing');
  await waitForCount(1);
  send('1002', 'same', 'user');
  await waitForCount(2);
  for (let i = 0; i < 30; i++) send('1001', '**growing ' + i + '**');
  await feed.locator('.stream-tail').filter({hasText:'growing 29'}).waitFor();
  assert.equal(await feed.locator('.stream-tail strong').count(), 0);
  assert.equal(await feed.evaluate(e => e.scrollTop), position);
  assert.equal(await live.locator('span').count(), 2);
  assert(!(await live.textContent()).includes('growing'));
  socket.send(JSON.stringify({type:'agent', agent:{name, status:'idle'}}));
  await feed.locator('[data-msg-id="1001"] strong').waitFor();
  assert.equal(await live.locator('span').count(), 3);
  assert((await live.textContent()).includes('growing 29'));
  send('1003', 'same', 'user');
  await waitForCount(3);
  await pill.click();
  await waitForBottom();
  assert(await pill.isHidden());

  const announced = await live.textContent();
  for (let start = 800; start >= 0; start -= 100) {
    const anchor = await feed.evaluate(e => {
      e.scrollTop = 115;
      const y = e.getBoundingClientRect().top;
      const row = [...e.querySelectorAll('.msg-card')].find(r => r.getBoundingClientRect().bottom > y);
      return {id:row.dataset.msgId, top:row.getBoundingClientRect().top};
    });
    await page.waitForFunction(start =>
      document.querySelector('.msg-card').dataset.msgId === String(start), start);
    const top = await feed.locator('[data-msg-id="' + anchor.id + '"]').evaluate(e => e.getBoundingClientRect().top);
    assert(Math.abs(top - anchor.top) <= 1, JSON.stringify({start, anchor, top}));
    assert(await cards.count() <= 300);
    assert.equal(await cards.evaluateAll(rows => new Set(rows.map(e => e.dataset.msgId)).size), await cards.count());
  }
  assert.equal(await live.textContent(), announced);
  assert.deepEqual(queries, ['?limit=100', ...['900r',800,700,600,500,400,300,200,100]
    .map(id => '?limit=100&before=' + id)]);
  send('1004', 'Buffered', 'user');
  await waitForCount(1);
  assert.equal(await cards.first().getAttribute('data-msg-id'), '0');
  assert.equal(await cards.count(), 300);
  // Scrolling forward restores evicted rows from cache at the same pixel offset.
  const bottomRow = feed.locator('[data-msg-id="299"]');
  const before = await bottomRow.evaluate(row => {
    row.parentElement.scrollTop = row.parentElement.scrollHeight;
    return row.getBoundingClientRect().top;
  });
  await feed.locator('[data-msg-id="399"]').waitFor();
  assert(Math.abs(await bottomRow.evaluate(row => row.getBoundingClientRect().top) - before) <= 1);
  assert.equal(await cards.count(), 300);
  await waitForCount(1);
  await pill.click();
  await waitForBottom();
  assert.equal(await cards.last().getAttribute('data-msg-id'), '1004');
  assert(await cards.count() <= 300);
  // A late response must not take the reader back into history.
  await page.reload();
  await cards.last().waitFor();
  holdPage = new Promise(resolve => releasePage = resolve);
  const requested = page.waitForRequest('**/feed?limit=100&before=900r');
  await feed.evaluate(e => e.scrollTop = 70);
  await requested;
  await feed.evaluate(e => e.dispatchEvent(new Event('scroll')));
  await pill.click();
  await waitForBottom();
  releasePage();
  await feed.locator('.feed-load-older button:enabled').waitFor();
  assert.equal(await cards.last().getAttribute('data-msg-id'), '999');
  assert.equal(await cards.count(), 100);
  await waitForBottom();
  await feed.evaluate(e => e.scrollTop = 65);
  await feed.locator('[data-msg-id="800"]').waitFor();
  assert.equal(queries.length, 12);
  assert.deepEqual(errors, []);
}

(async () => {
  const browser = await chromium.launch(fs.existsSync(chromium.executablePath()) ? {} : {channel:'msedge'});
  try { await check(browser); } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
