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
  const page = await browser.newPage({viewport:{width:1280,height:800}});
  page.setDefaultTimeout(5000);
  const errors = [], requests = [];
  let socket, mode = 'normal';
  await page.addInitScript(() => {
    window.sceneFrames = 0;
    if (!window.WebGL2RenderingContext) return;
    const gl = WebGL2RenderingContext.prototype;
    const clear = gl.clear;
    gl.clear = function(mask) {
      if (this.canvas.closest('#scene-panel')) window.sceneFrames++;
      return clear.call(this, mask);
    };
  });
  const name = 'Ember';
  const hostile = '<img src=x onerror=alert(1)>' + 'z'.repeat(80);
  page.on('pageerror', error => errors.push(error.message));
  await page.routeWebSocket('**/ws', ws => { socket = ws; });
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    requests.push(path);
    if (path === '/api/manager') return route.fulfill({status:404});
    if (path === '/api/agents') return route.fulfill({json:[{name,status:'idle'}, {name:hostile,status:'waiting'}]});
    if (path.endsWith('/feed')) return route.fulfill({json:[{id:'1',role:'agent',text:'Hello'}]});
    if (path.startsWith('/api/')) return route.fulfill({json:{}});
    if (path === '/scene.js' && mode === 'module') return route.abort();
    if (path.startsWith('/vendor/') && mode === 'vendor') return route.abort();
    return route.fulfill({path:path === '/' ? 'index.html' : path.slice(1)});
  });
  const toggle = page.locator('#scene-toggle');
  const panel = page.locator('#scene-panel');
  const map = panel.locator('.scene-map');
  const composer = page.locator('#composer-input');
  const loaded = () => page.locator('.msg-card').first().waitFor({state:'attached'});
  const vendor = () => requests.some(path => path.startsWith('/vendor/'));
  const flat = () => map.locator('svg ellipse').waitFor();
  await page.goto('http://localhost/');
  await loaded();
  assert(!vendor() && !requests.includes('/scene.js'));
  assert.equal(await toggle.getAttribute('aria-pressed'), 'false');
  await composer.fill('Preserve this draft');
  await toggle.press('Enter');
  await map.locator('canvas, svg ellipse').first().waitFor();
  assert.equal(await toggle.getAttribute('aria-pressed'), 'true');
  assert.deepEqual(await panel.locator('strong').allTextContents(), ['Manager',name,hostile]);
  assert.equal(await panel.locator('img').count(), 0);
  const hasCanvas = await map.locator('canvas').count();
  if (hasCanvas) {
    assert(vendor());
    console.log('WebGL canvas mounted');
  } else console.log('SVG fallback active');
  const baseline = await page.evaluate(() => window.sceneFrames);
  socket.send(JSON.stringify({type:'message',name,msg:{role:'user',id:'2',text:'Build'}}));
  socket.send(JSON.stringify({type:'agent',agent:{name,status:'working'}}));
  await panel.locator('li').filter({hasText:'Working'}).waitFor();
  if (hasCanvas) await page.waitForFunction(n => window.sceneFrames >= n + 3, baseline);
  assert.equal(await composer.inputValue(), 'Preserve this draft');
  await page.reload();
  await loaded();
  await map.locator('canvas, svg ellipse').first().waitFor();
  await toggle.press('Space');
  assert.equal(await map.locator('*').count(), 0);
  assert(await composer.isEnabled());
  await page.setViewportSize({width:390,height:844});
  await page.emulateMedia({reducedMotion:'reduce'});
  requests.length = 0;
  await page.reload();
  await loaded();
  await page.locator('[role=tab][data-tab=scene]').click();
  await flat();
  assert(!vendor());
  assert(await page.evaluate(() => [document.documentElement,document.querySelector('#scene-panel')]
    .every(el => el.scrollWidth <= el.clientWidth)));
  await page.locator('[role=tab][data-tab=feed]').click();
  assert.equal(await map.locator('*').count(), 0);
  await page.setViewportSize({width:1040,height:800});
  await page.emulateMedia({reducedMotion:'no-preference'});
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function(type,...args) {
      if (type === 'webgl2') return location.search === '?missing' ? null : {};
      return original.call(this,type,...args);
    };
  });
  requests.length = 0;
  await page.goto('http://localhost/?missing');
  await loaded();
  await toggle.click();
  await flat();
  assert(!vendor());
  mode = 'vendor';
  await page.goto('http://localhost/');
  await flat();
  assert(vendor());
  mode = 'module';
  await page.reload();
  await loaded();
  await panel.locator('.scene-error button').waitFor();
  assert.equal(await map.locator('circle').count(), 3);
  await composer.fill('Still usable');
  mode = 'normal';
  await page.emulateMedia({reducedMotion:'reduce'});
  await panel.locator('.scene-error button').click();
  await flat();
  assert.equal(await composer.inputValue(), 'Still usable');
  await toggle.click();
  assert(await panel.isHidden());
  assert.deepEqual(errors, []);
}

(async () => {
  const options = fs.existsSync(chromium.executablePath()) ? {} : {channel:'msedge'};
  const browser = await chromium.launch({...options, timeout:10000});
  try { await check(browser); } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
