"""Browser checks for the optional workshop scene."""

import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "crewtop/web/static"


def test_scene_in_browser():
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
  const page = await browser.newPage({deviceScaleFactor:2});
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.pathname === '/') return route.fulfill({contentType:'text/html', body:'<div id="host"></div>'});
    if (url.pathname.includes('three.module') && !url.search) {
      return route.fulfill({contentType:'text/javascript', body:`
        export * from '${url.pathname}?real';
        export class WebGLRenderer {
          setPixelRatio(value) { window.ratio = value; }
          setSize() {}
          render(world) {
            window.times.push(performance.now());
            const stations = world.children.at(-1).children;
            window.points = stations.filter(o => o.isGroup).map(o => o.position.toArray());
            if (stations.some(o => o.isMesh && o.visible && o.scale.x === .29)) window.moving++;
          }
          dispose() { window.disposed++; }
        }`});
    }
    return route.fulfill({path:url.pathname.slice(1)});
  });
  await page.goto('http://localhost/');
  await page.evaluate(async () => {
    window.times = []; window.disposed = window.moving = 0;
    HTMLCanvasElement.prototype.getContext = () => ({});
    const {openScene} = await import('./scene.js');
    window.scene = openScene(document.querySelector('#host'));
    window.agents = ['Manager', 'One', 'Two', 'Three', 'Four'].map(name =>
      ({name, status:'idle', color:'#efac77', signal:'#ffffff'}));
    scene.update(agents);
    window.hide = value => {
      Object.defineProperty(document, 'hidden', {configurable:true, value});
      document.dispatchEvent(new Event('visibilitychange'));
    };
  });
  await page.waitForFunction(() => times.length);
  assert.equal(await page.evaluate(() => ratio), 1.5);
  const points = await page.evaluate(() => window.points);
  assert.equal(points.length, 5);
  assert.equal(points[0][0], 0);
  assert.equal(points[0][2], 0);
  for (const [x,y,z] of points.slice(1)) assert(Math.abs(Math.hypot(x,z)-4.35) < .01);
  async function quiet() {
    const count = await page.evaluate(() => times.length);
    await page.waitForTimeout(160);
    assert.equal(await page.evaluate(() => times.length), count);
  }
  await page.evaluate(() => { scene.update(agents); scene.dispatch('One'); });
  await quiet();
  await page.evaluate(() => { agents[1].status='working'; scene.update(agents); });
  await page.waitForFunction(() => moving >= 3);
  await page.evaluate(() => hide(true));
  await quiet();
  await page.evaluate(() => { hide(false); scene.dispatch('One'); });
  await page.waitForTimeout(1250);
  await quiet();
  const times = await page.evaluate(() => window.times);
  assert(times.length > 6);
  assert(times.every((t,i) => !i || t-times[i-1] >= 30), JSON.stringify(times));
  await page.evaluate(() => {
    scene.dispatch('One');
    agents[1].status='error';
    scene.update(agents);
  });
  await page.waitForTimeout(100);
  await quiet();
  await page.evaluate(() => document.querySelector('canvas').dispatchEvent(new Event('webglcontextlost')));
  assert.equal(await page.locator('#host svg circle').count(), 10);
  assert.equal(await page.evaluate(() => disposed), 1);
  await page.evaluate(async () => {
    scene.close();
    const {openScene} = await import('./scene.js');
    window.scene = openScene(document.querySelector('#host'));
    agents[1].status='working';
    scene.update(agents);
  });
  await page.locator('canvas').waitFor();
  await page.evaluate(() => { scene.dispatch('One'); scene.close(); hide(true); hide(false); });
  await quiet();
  assert.equal(await page.evaluate(() => disposed), 2);
  assert.equal(await page.locator('#host > *').count(), 0);
  assert.deepEqual(errors, []);
}

(async () => {
  const options = fs.existsSync(chromium.executablePath()) ? {} : {channel:'msedge'};
  const browser = await chromium.launch({...options, timeout:10000});
  try { await check(browser); } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
