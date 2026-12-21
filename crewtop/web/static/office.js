/* Isometric pixel-art "agent office". Self-contained: polls GET /api/agents, draws procedurally on #office-canvas. */
(function () {
  'use strict';
  var cv = document.getElementById('office-canvas');
  if (!cv) return;
  var ctx = cv.getContext('2d');
  var panel = document.getElementById('office-panel');
  var agents = [];
  var tick = 0;
  var HW = 16, HH = 8, OY = 44; // tile half-width/height, top margin for labels
  var DESK = ['#b98a5a', '#8f6a42', '#a37a4c'];
  var HAIR = ['#2b2118', '#6b4423', '#c9a227', '#8a3b2a', '#3a3a52'];

  function px(x, y, w, h, c) { ctx.fillStyle = c; ctx.fillRect(Math.round(x), Math.round(y), w, h); }

  // Pixel-exact iso box: top diamond lifted by h, side faces below it (h=0 -> flat tile).
  function box(cx, cy, hw, hh, h, top, left, right) {
    for (var x = -hw; x < hw; x++) {
      var t = Math.round(hh * (1 - Math.abs(x + 0.5) / hw));
      px(cx + x, cy - t - h, 1, 2 * t, top);
      if (h > 0) px(cx + x, cy + t - h, 1, h, x < 0 ? left : right);
    }
  }

  function layout(n) {
    var dc = Math.max(1, Math.ceil(Math.sqrt(n))), dr = Math.max(1, Math.ceil(n / dc));
    return { dc: dc, C: 2 * dc + 1, R: 3 + 2 * dr };
  }
  function pos(L, c, r) { return { x: L.R * HW + (c - r) * HW, y: OY + (c + r) * HH }; }

  function working(a) { var s = String(a.status || '').toLowerCase(); return s === 'working' || s === 'running' || s === 'waiting' || s.indexOf('perm') >= 0; }

  function hairOf(name) { var h = 0; for (var i = 0; i < name.length; i++) h += name.charCodeAt(i); return HAIR[h % HAIR.length]; }

  // y = top of head. sit hides legs (the desk is drawn over them).
  function person(x, y, a, sit) {
    var shirt = a.color || '#89b4fa', skin = '#f1c9a5';
    px(x - 3, y, 6, 2, hairOf(a.name || '')); px(x - 2, y + 2, 4, 3, skin);
    px(x - 2, y + 3, 1, 1, '#222'); px(x + 1, y + 3, 1, 1, '#222');
    px(x - 3, y + 5, 6, 5, shirt); px(x - 4, y + 5, 1, 4, shirt); px(x + 3, y + 5, 1, 4, shirt);
    if (!sit) { px(x - 2, y + 10, 2, 4, '#33384d'); px(x, y + 10, 2, 4, '#33384d'); }
  }

  function steamCup(x, y) { // cup in the right hand + two rising steam pixels
    px(x + 4, y + 7, 3, 3, '#f4f1ea'); px(x + 4, y + 8, 3, 1, '#7a4a2a'); px(x + 7, y + 8, 1, 1, '#f4f1ea');
    var s = tick % 4;
    px(x + 5 - (s % 2), y + 5 - (s >> 1), 1, 1, 'rgba(255,255,255,.85)');
    px(x + 5 + (s % 2), y + 3 - (s >> 1), 1, 1, 'rgba(255,255,255,.5)');
  }

  function bubble(x, y) { // red '!' speech bubble, 7x9 + tail
    px(x - 3, y, 7, 9, '#fff'); px(x - 3, y, 7, 1, '#c0392b'); px(x - 3, y + 8, 7, 1, '#c0392b');
    px(x - 3, y, 1, 9, '#c0392b'); px(x + 3, y, 1, 9, '#c0392b'); px(x, y + 9, 1, 2, '#c0392b');
    px(x, y + 2, 1, 4, '#d62d20'); px(x, y + 7, 1, 1, '#d62d20');
  }

  function label(x, y, a) {
    ctx.textAlign = 'center'; ctx.textBaseline = 'alphabetic';
    var lines = [[String(a.name || '').slice(0, 14), '#fff', '8px monospace'], [String(a.model || a.backend || '').slice(0, 14), '#b9c0d8', '7px monospace']];
    for (var i = 0; i < 2; i++) {
      ctx.font = lines[i][2];
      ctx.fillStyle = '#000'; ctx.fillText(lines[i][0], Math.round(x) + 1, y - 9 + i * 8 + 1);
      ctx.fillStyle = lines[i][1]; ctx.fillText(lines[i][0], Math.round(x), y - 9 + i * 8);
    }
  }

  function draw() {
    var n = agents.length, L = layout(n), W = (L.C + L.R) * HW, H = OY + (L.C + L.R) * HH;
    if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
    ctx.imageSmoothingEnabled = false;
    ctx.clearRect(0, 0, W, H);
    var c, r, p;
    for (r = 0; r < L.R; r++) for (c = 0; c < L.C; c++) {
      p = pos(L, c, r);
      box(p.x, p.y, HW, HH, 0, (c + r) % 2 ? '#2b3042' : '#333a50');
    }
    var items = [], labels = [], slot = 0;
    p = pos(L, 0, 0); // coffee machine
    items.push({ d: 0, f: function () {
      box(p.x, p.y, 8, 4, 12, '#9aa0b4', '#6c7288', '#80869c');
      px(p.x - 2, p.y - 11, 4, 2, '#222'); px(p.x - 1, p.y - 4, 2, 2, tick % 8 < 4 ? '#e74c3c' : '#7a2a20');
    } });
    agents.forEach(function (a, i) {
      var dc = 1 + 2 * (i % L.dc), dr = 3 + 2 * Math.floor(i / L.dc), dp = pos(L, dc, dr), d = dc + dr;
      var sit = working(a) || a.status === 'error', err = a.status === 'error', top;
      items.push({ d: d, f: function () { box(dp.x, dp.y, 12, 6, 7, DESK[0], DESK[1], DESK[2]); } });
      if (sit) {
        top = dp.y - 24;
        items.push({ d: d - 0.5, f: function () { person(dp.x, top, a, true); } });
        items.push({ d: d + 0.1, f: function () {
          var go = !err && tick % 2;
          px(dp.x + 4, dp.y - 20, 6, 5, '#1b1e2b');
          px(dp.x + 5, dp.y - 19, 4, 3, err ? '#e74c3c' : (tick % 2 ? '#7bed9f' : '#2ecc71'));
          if (!err) { px(dp.x - 3, dp.y - 12 + go, 2, 1, '#f1c9a5'); px(dp.x, dp.y - 12 + (1 - go), 2, 1, '#f1c9a5'); }
        } });
        labels.push({ x: dp.x, y: top - 1, a: a, err: err });
      } else {
        // shortcut: idle spots are 3 rows x (C-1) tiles; more than that overlap, fine up to ~36 agents
        var cols = L.C - 1, sc = 1 + slot % cols, sr = Math.floor(slot / cols) % 3, sp = pos(L, sc, sr);
        slot++;
        top = sp.y - 14;
        items.push({ d: sc + sr, f: function () { person(sp.x, top, a, false); steamCup(sp.x, top); } });
        labels.push({ x: sp.x, y: top - 1, a: a, err: false });
      }
    });
    items.sort(function (a, b) { return a.d - b.d; }).forEach(function (it) { it.f(); });
    labels.forEach(function (l) { label(l.x, l.y, l.a); if (l.err) bubble(l.x, l.y - 30); });
  }

  async function poll() {
    try {
      var res = await fetch('/api/agents', { credentials: 'same-origin' });
      if (res.ok) agents = await res.json();
    } catch (e) { /* offline: keep last frame */ }
  }

  function running() { return !document.hidden && (!panel || panel.open); }
  setInterval(function () { if (running()) { tick++; draw(); } }, 250);
  setInterval(function () { if (running()) poll(); }, 2000);
  poll().then(draw);
})();
