"""Shell contracts and browser checks using Node Playwright with Chromium or Edge."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "crewtop/web/static"


def test_shell_assets_and_controls():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert (STATIC / "logo.svg").read_bytes() == (ROOT / "docs/logo.svg").read_bytes()
    assert re.search(r'<img src="logo.svg"[^>]*alt="">crewtop', html)
    ids = re.findall(r'\bid="([^"]+)"', html)
    assert len(ids) == len(set(ids))
    assert {"sidebar", "main-panel", "agent-list", "composer-input", "chat-feed",
            "office-panel", "office-open-btn", "office-canvas", "scene-panel"} <= set(ids)
    assert 'href="office.css"' in html and 'src="office.js"' in html
    assert "scene.js" not in html


def test_shell_reserves_space():
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert "--sidebar-w: 280px" in css
    assert "grid-template-rows: auto minmax(0, 1fr) auto" in css
    assert "env(safe-area-inset-bottom)" in css
    assert "@media (max-width: 767px)" in css
    assert "window.visualViewport" in (STATIC / "app.js").read_text(encoding="utf-8")


def test_shell_in_browser():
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

async function check(browser, width) {
  const page = await browser.newPage({viewport: {width, height: 720}});
  page.setDefaultTimeout(4000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const agents = [{name: 'worker', status: 'working'}, {name: 'x'.repeat(140), status: 'idle'}];
  const messages = Array.from({length: 32}, (_, id) => ({
    id, role: 'assistant', text: 'https://example.org/' + 'q'.repeat(150)
  }));
  const api = {
    '/api/agents': agents, '/api/agents/worker/feed': messages,
    '/api/workspace': {path: '/example', branch: 'b'.repeat(120)},
    '/api/stats': {totals: {tokens: 321, cost: 1.25}, agents: agents.map(a => ({...a, cost: 1})), history: [], by_backend: []}
  };
  await page.routeWebSocket('**/ws', () => {});
  await page.route('**/*', route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/manager') return route.fulfill({status: 404});
    if (path.startsWith('/api/')) return route.fulfill({json: api[path] || {}});
    return route.fulfill({path: path === '/' ? 'index.html' : path.slice(1)});
  });
  await page.goto('http://localhost/');
  const el = selector => page.locator(selector);
  const mobile = width < 768;
  await el('#agent-list .agent-item').first().waitFor();
  assert.equal(await el('.mobile-tabs').isVisible(), mobile);
  assert.equal((await el('#sidebar').boundingBox()).width, mobile ? width : 280);
  assert.equal(await el('#sidebar').evaluate(e => e.scrollWidth <= e.clientWidth), true);
  await el('#agent-filter').fill('xxx');
  assert.equal(await el('#header-working').innerText(), '1');
  await el('#agent-filter').fill('');
  await el('#agent-list .agent-item').first().click();
  await el('#chat-feed .msg-card').last().waitFor();
  assert.equal(await el('#header-tokens').innerText(), '321');
  assert.equal(await el('#header-cost').innerText(), '$1.25');
  const draft = 'line\n'.repeat(5);
  await el('#composer-input').fill(draft);
  const feed = el('#chat-feed');
  await feed.evaluate(e => e.scrollTop = 250);
  await page.waitForFunction(() => document.querySelector('#chat-feed').scrollTop === 250);
  if (mobile) {
    await el('[role=tab][data-tab=agents]').click();
    await page.keyboard.press('ArrowLeft');
    assert(await el('#scene-panel').isVisible());
    assert.equal(await page.evaluate(() => performance.getEntriesByType('resource').some(r => r.name.includes('/vendor/'))), false);
    await page.keyboard.press('ArrowLeft');
    assert.equal(await el('#composer-input').inputValue(), draft);
    assert.equal(await feed.evaluate(e => e.scrollTop), 250);
    assert(!(await el('#sidebar').isVisible()));
  }
  const overflow = await page.evaluate(() =>
    [...document.querySelectorAll('html, .workspace, .workspace-bar, .agent-stage, .chat-feed, .composer')]
      .filter(e => e.scrollWidth > e.clientWidth).map(e => e.className || e.tagName));
  assert.deepEqual(overflow, [], 'overflow at ' + width + ': ' + overflow);
  for (const button of await el('.mobile-tabs button:visible, .composer button:visible, .agent-header button:visible').all()) {
    const box = await button.boundingBox();
    assert(box.width >= 44 && box.height >= 44);
  }
  const composer = await el('#composer-form').boundingBox();
  const bottom = mobile ? (await el('.mobile-tabs').boundingBox()).y : 720;
  assert(Math.abs(composer.y + composer.height - bottom) < 1);
  await feed.evaluate(e => e.scrollTop = e.scrollHeight);
  const last = await el('#chat-feed .msg-card').last().boundingBox();
  assert(last.y + last.height <= composer.y);
  if (mobile) {
    await el('#composer-input').focus();
    await page.setViewportSize({width, height: 340});
    await page.waitForFunction(() => document.querySelector('#app-shell').clientHeight === 340);
    const box = await el('#composer-form').boundingBox();
    assert(box.y > 0 && box.y + box.height <= (await el('.mobile-tabs').boundingBox()).y);
    await page.setViewportSize({width, height: 720});
    await el('[role=tab][data-tab=agents]').click();
    await el('#more-btn').click();
    await el('button[data-view=usage]').click();
    await el('#stats-rows tr').first().waitFor();
    for (const selector of ['#usage-view', '.stats-table-wrap:has(.stats-table)']) {
      assert(await el(selector).evaluate(e => e.scrollWidth <= e.clientWidth), selector);
    }
  }
  assert.deepEqual(errors, []);
  await page.close();
}

(async () => {
  const browser = await chromium.launch(fs.existsSync(chromium.executablePath()) ? {} : {channel: 'msedge'});
  try {
    for (const width of [320, 767, 768]) await check(browser, width);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""

