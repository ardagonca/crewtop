"""Browser checks for the agent office (Node Playwright with Chromium or Edge)."""

import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "crewtop/web/static"


def test_office_in_browser():
    node = shutil.which("node")
    if not node or subprocess.run([node, "-e", "require.resolve('playwright')"],
                                  capture_output=True).returncode:
        pytest.skip("Browser checks require Node with Playwright")
    result = subprocess.run([node, "-"], input=BROWSER, cwd=STATIC, text=True, encoding="utf-8",
                            capture_output=True, timeout=90)
    assert result.returncode == 0, result.stderr


BROWSER = r"""
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const EVIL = '<img src=x onerror=boom()>';

async function check(browser, width) {
  const mobile = width < 768;
  const page = await browser.newPage({viewport: {width, height: 760}});
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  let agents = ['working', 'waiting', 'idle', 'error'].map((status, i) =>
    ({name: i ? 'agent' + i : EVIL, status, task: EVIL, tokens: 1500, color: '#8aa8ff', backend: 'codex', model: 'm'}));
  await page.routeWebSocket('**/ws', () => {});
  await page.route('**/*', route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/agents') { return route.fulfill({json: agents}); }
    if (path === '/api/manager') return route.fulfill({status: 404});
    if (path.endsWith('/feed')) return route.fulfill({json: []});
    if (path.startsWith('/api/')) return route.fulfill({json: {}});
    return route.fulfill({path: path === '/' ? 'index.html' : path.slice(1)});
  });
  await page.goto('http://localhost/');
  const el = selector => page.locator(selector);
  await el('#agent-list .agent-item').first().waitFor();
  const open = () => el(mobile ? '[role=tab][data-tab=office]' : '#office-toggle').click();
  const pixels = () => page.evaluate(() => document.querySelector('#office-canvas').toDataURL());

  await open();
  await page.waitForFunction(() => document.querySelectorAll('.office-chip').length === 4);
  assert.equal(await el('.office-chip-name').first().innerText(), EVIL);
  assert.equal(await page.evaluate(() => document.querySelectorAll('#office-panel img').length), 0);
  const before = await pixels();
  await page.waitForTimeout(700);
  assert.notEqual(await pixels(), before, 'the room should move');
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  if (mobile) assert(await el('.mobile-tabs').isVisible());

  // a much bigger crew gets a bigger room, and leaving agents go away
  agents = Array.from({length: 17}, (_, i) => ({...agents[i % 4], name: 'agent' + i}));
  await page.waitForFunction(() => document.querySelectorAll('.office-chip').length === 17);
  agents = agents.slice(0, 3);
  await page.waitForFunction(() => document.querySelectorAll('.office-chip').length === 3);

  // zoom in, drag the room around (a drag must not select anybody) and go back
  await el('#office-zoom-in').click();
  assert.equal(await el('#office-zoom-fit').isEnabled(), true);
  const box = await el('#office-stage').boundingBox();
  await page.mouse.move(box.x + 100, box.y + 100);
  await page.mouse.down();
  await page.mouse.move(box.x + 160, box.y + 140, {steps: 4});
  await page.mouse.up();
  assert.equal(await el('#office-card').isVisible(), false);
  while (await el('#office-zoom-out').isEnabled()) await el('#office-zoom-out').click();
  assert.equal(await el('#office-zoom-fit').isEnabled(), false);

  // pick an agent, then open its chat
  await el('.office-chip').nth(1).click();
  assert.equal(await el('#office-card strong').innerText(), 'agent1');
  assert.equal(await el('#office-card button').innerText(), 'Answer in chat');
  await el('#office-card button').click();
  await el('#composer-input').waitFor();
  assert.equal(await el('#office-panel').isVisible(), false);
  await el('.agent-header').filter({hasText: 'agent1'}).waitFor();

  // closed: the picture stands still
  await page.waitForTimeout(200);
  const closed = await pixels();
  await page.waitForTimeout(500);
  assert.equal(await pixels(), closed);

  // Close works and keeps the phone tabs in step
  await open();
  await el('.office-close').click();
  assert.equal(await el('#office-panel').isVisible(), false);
  await el('#main-panel').waitFor(); // the toggle event arrives a moment later
  assert.deepEqual(errors, []);
  await page.close();
}

(async () => {
  const browser = await chromium.launch(fs.existsSync(chromium.executablePath()) ? {} : {channel: 'msedge'});
  try {
    for (const width of [390, 1280]) await check(browser, width);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
