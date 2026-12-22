"""Panel performance guardrails. The legacy Office has its own timers."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "crewtop/web/static"
JS = (STATIC / "app.js").read_text(encoding="utf-8")


def test_panel_render_budget():
    assert "performance.mark('panel-ready')" in JS
    assert "FEED_WINDOW = 300;" in JS and "FEED_PAGE_SIZE = 100;" in JS
    assert "state.streamPending.set(key," in JS
    assert "if (state.streamTimer || state.streamRaf) return;" in JS
    assert "if (sidebarFrame) return;" in JS
    row = JS.split("if (entry.sig !== sig) {", 1)[1].split("\n      }", 1)[0]
    assert "entry.row.dataset.status" in row and "entry.taskEl.textContent" in row
    assert "if (box.signature === signature) return;" in JS


def test_panel_idle_budget():
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert not re.search(r"animation(?:-iteration-count)?\s*:[^;}]*\binfinite\b", css)
    assert not re.search(r"iterations\s*:\s*Infinity", JS)
    # Named frame callbacks must not schedule themselves.
    for callback in re.findall(r"requestAnimationFrame\((\w+)\)", JS):
        body = JS.split(f"function {callback}(", 1)[1].split("\n  }", 1)[0]
        assert f"requestAnimationFrame({callback})" not in body
    timers = JS.split("function syncBackgroundTimers()", 1)[1].split("function startUsagePolling", 1)[0]
    assert "var active = !hidden && !state.unauthorized" in timers
    for timer in ("usageTimer", "clockTimer", "quotaTimer"):
        assert f"clearInterval(state.{timer})" in timers
    visibility = JS.split("addEventListener('visibilitychange'", 1)[1].split("\n    });", 1)[0]
    assert "syncBackgroundTimers();" in visibility
    assert "clearTimeout(state.wsReconnectTimer)" in visibility
    resumed = visibility.split("if (document.hidden)", 1)[1].split("return;", 1)[1]
    assert all(call in resumed for call in ("loadQuota()", "loadStats()", "loadUsage()"))


def test_panel_in_browser():
    node = shutil.which("node")
    if not node or subprocess.run([node, "-e", "require.resolve('playwright')"],
                                  capture_output=True, timeout=10).returncode:
        pytest.skip("Browser checks require Node with Playwright")
    result = subprocess.run([node, "-"], input=BROWSER, cwd=STATIC, text=True,
                            capture_output=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    print(result.stdout)


BROWSER = r"""
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const viewport = {width: 1280, height: 800};
const agents = Array.from({length: 8}, (_, i) => ({name: 'worker' + i, status: 'idle'}));
const history = Array.from({length: 5000}, (_, i) => ({
  id: String(i), role: i % 4 ? 'agent' : 'user', text: '**Message ' + i + '** ' + 'details '.repeat(i % 19)
}));

async function run(browser, exercise) {
  const page = await browser.newPage({viewport});
  page.setDefaultTimeout(5000);
  const errors = [], requests = [];
  let socket;
  page.on('pageerror', err => errors.push(err.message));
  await page.addInitScript(() => {
    window.framesRun = 0;
    const raf = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = fn => raf(time => { window.framesRun++; fn(time); });
  });
  await page.routeWebSocket('**/ws', ws => { socket = ws; });
  await page.route('**/*', route => {
    const {pathname: path, searchParams} = new URL(route.request().url());
    requests.push(path);
    if (path === '/api/manager') return route.fulfill({status: 404});
    if (path === '/api/agents') return route.fulfill({json: agents});
    if (path.endsWith('/feed')) {
      const end = Number(searchParams.get('before') ?? history.length);
      const limit = Number(searchParams.get('limit'));
      return route.fulfill({json: history.slice(Math.max(0, end - limit), end)});
    }
    if (path.startsWith('/api/')) return route.fulfill({json: {}});
    return route.fulfill({path: path === '/' ? 'index.html' : path.slice(1)});
  });
  await page.goto('http://localhost/');
  await page.waitForFunction(() => performance.getEntriesByName('panel-ready').length);
  const elapsed = await page.evaluate(() => performance.getEntriesByName('panel-ready')[0].startTime);
  const cards = page.locator('#chat-feed .msg-card');
  assert.equal(await page.locator('#agent-list .agent-row').count(), 8);
  assert(await page.locator('#composer-input').isEnabled());
  assert.equal(await cards.count(), 100);
  assert.equal(await cards.last().getAttribute('data-msg-id'), '4999');
  assert(!requests.some(path => /scene|three/i.test(path)));
  if (exercise) {
    // Walk all the way back through the fixture, including repeated eviction.
    for (let start = 4800; start >= 0; start -= 100) {
      await page.locator('#chat-feed').evaluate(el => { el.scrollTop = 50; });
      await page.waitForFunction(id => document.querySelector('.msg-card').dataset.msgId === id, String(start));
      assert.equal(await cards.count(), Math.min(300, history.length - start));
    }
    await page.locator('#jump-latest-btn').click();
    await cards.last().filter({hasText:'Message 4999'}).waitFor();
    assert(await cards.count() <= 300);
    await page.evaluate(() => {
      window.changes = 0;
      new MutationObserver(records => { window.changes += records.length; })
        .observe(document.querySelector('.agent-row'), {attributes:true, childList:true, subtree:true});
    });
    socket.send(JSON.stringify({type:'agent', agent:{...agents[1], status:'working'}}));
    await page.locator('.agent-row[data-status=working]').waitFor();
    assert.equal(await page.evaluate(() => window.changes), 0);
    await page.waitForTimeout(250);
    const frames = await page.evaluate(() => window.framesRun);
    await page.waitForTimeout(400);
    assert.equal(await page.evaluate(() => window.framesRun), frames);
    assert.equal(await page.evaluate(() => performance.getEntriesByName('panel-ready').length), 1);

    // Track only the timers started when opening Usage, leaving Office alone.
    const usage = page.waitForResponse('**/api/usage');
    await page.evaluate(() => {
      const start = window.setInterval, stop = window.clearInterval;
      const active = new Set();
      window.setInterval = (...args) => {
        const id = start(...args);
        active.add(id);
        return id;
      };
      window.clearInterval = id => { active.delete(id); stop(id); };
      window.setHidden = hidden => {
        Object.defineProperty(document, 'hidden', {configurable:true, value:hidden});
        document.dispatchEvent(new Event('visibilitychange'));
        return active.size;
      };
      document.querySelector('button[data-view=usage]').click();
    });
    await usage;
    assert.equal(await page.evaluate(() => window.setHidden(true)), 0);
    const resumed = page.waitForRequest('**/api/usage');
    assert(await page.evaluate(() => window.setHidden(false)) > 0);
    await resumed;
  }
  assert.deepEqual(errors, []);
  await page.close();
  return elapsed;
}

(async () => {
  const options = fs.existsSync(chromium.executablePath()) ? {} : {channel:'msedge'};
  const browser = await chromium.launch({...options, timeout: 10000});
  try {
    const times = [];
    for (let i = 0; i < 5; i++) times.push(await run(browser, i === 4));
    times.sort((a,b) => a-b);
    console.log({browser:browser.version(), cpu:os.cpus()[0].model, viewport, agents:agents.length,
      messages:history.length, times, medianMs:times[2], worstMs:times[4]});
    // Keep the local target, allowing an isolated scheduling delay on shared runners.
    assert(times[2] < 1000 && times[4] < 1500, JSON.stringify(times));
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
