/* Agent office: an original isometric pixel-art room on #office-canvas.
 * Agents sit at their desks while they work, raise a hand when they need permission and take a break while idle.
 * Everything is drawn by code (no image files), and nothing runs while the panel is closed or the tab is hidden.
 *
 * Coordinates: c grows to the lower right, r to the lower left; one tile is 32x16 px. */
(function () {
  'use strict';
  var panel = document.getElementById('office-panel');
  var cv = document.getElementById('office-canvas');
  if (!panel || !cv) return;
  var ctx = cv.getContext('2d');
  var low = document.createElement('canvas'); // the room at 1x; scaled up without smoothing
  var g = low.getContext('2d');
  var stage = document.getElementById('office-stage');
  var card = document.getElementById('office-card');
  var chips = document.getElementById('office-chips');
  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)');

  var HW = 16, HH = 8, WALL = 58, FPS = 15, SPEED = 3.2; // half tile, wall height, frames/s, tiles/s
  var INK = '#1c1412';
  var HAIR = ['#33241b', '#8a5230', '#e0b04a', '#b5482f', '#454a6b', '#ece3d6', '#5b3a63'];
  var SKIN = ['#f8d6b6', '#ecbb93', '#cf9569', '#94613f'];
  var STATUS = { working: '#6fcf97', waiting: '#f2c14e', error: '#ef6b6b', paused: '#b9a89c', idle: '#f3e9e1' };
  var MARK = { working: '● ', waiting: '✋ ', error: '⚠ ', paused: '⏸ ', idle: '' };
  var agents = [], people = new Map(), planes = [], room = null, hits = [], selected = null, hovered = null;
  var timer = 0, poller = 0, tick = 0, view = { s: 1, x: 0, y: 0 }, cat = null;

  function hash(text) { var h = 7; for (var i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) >>> 0; return (h ^ (h >>> 13)) >>> 0; }
  function px(x, y, w, h, c) { g.fillStyle = c; g.fillRect(Math.round(x), Math.round(y), w, h); }
  function shade(hex, k) {
    if (!/^#[0-9a-f]{6}$/i.test(hex)) return hex;
    var n = parseInt(hex.slice(1), 16);
    var f = function (v) { return Math.max(0, Math.min(255, Math.round(v * k))); };
    return 'rgb(' + f(n >> 16) + ',' + f((n >> 8) & 255) + ',' + f(n & 255) + ')';
  }

  // ---- isometric primitives ------------------------------------------------------------------------------------
  // A block centred on x,y: a and b are half sizes along c and r (8 and 8 fill a tile), h its height.
  function upper(a, b, X) { return Math.round(-(a + b) / 2 + Math.abs(X + 0.5 - (b - a)) / 2); }
  function lower(a, b, X) { return Math.round((a + b) / 2 - Math.abs(X + 0.5 - (a - b)) / 2); }
  function slab(x, y, a, b, h, top, left, right, line) {
    x = Math.round(x); y = Math.round(y);
    var X, u, l;
    if (line) for (X = -(a + b) - 1; X <= a + b; X++) {
      var e = Math.max(-(a + b), Math.min(a + b - 1, X)), side = e === X ? 1 : 0;
      u = upper(a, b, e); l = lower(a, b, e);
      px(x + X, y + u - h - side, 1, l - u + h + 2 * side, INK);
    }
    for (X = -(a + b); X < a + b; X++) {
      u = upper(a, b, X); l = lower(a, b, X);
      px(x + X, y + u - h, 1, Math.max(1, l - u), top);
      if (h > 0) px(x + X, y + l - h, 1, h, X < a - b ? left : right);
    }
  }
  // Paint on a side of that block: side -1 is the face towards r (lower left), 1 the face towards c (lower right).
  function face(x, y, a, b, side, i, z, w, h, color) {
    for (var k = i; k < i + w; k++) {
      var X = side < 0 ? k - (a + b) : a - b + k;
      px(x + X, y + lower(a, b, X) - z - h, 1, h, color);
    }
  }
  function block(x, y, a, b, h, color, line) { slab(x, y, a, b, h, color, shade(color, 0.68), shade(color, 0.82), line !== false); }
  function point(c, r) { return { x: room.ox + (c - r) * HW, y: room.oy + (c + r) * HH }; }

  // Still pictures are drawn once and reused; 48,72 inside the picture is the floor point.
  var pictures = new Map();
  function picture(key, x, y, draw) {
    var pic = pictures.get(key);
    if (!pic) {
      if (pictures.size > 900) pictures.clear();
      pic = document.createElement('canvas');
      pic.width = 96; pic.height = 96;
      var main = g;
      g = pic.getContext('2d');
      draw(48, 72);
      g = main;
      pictures.set(key, pic);
    }
    g.drawImage(pic, Math.round(x) - 48, Math.round(y) - 72);
  }

  // ---- room layout ---------------------------------------------------------------------------------------------
  function makeRoom(workers) {
    var slots = Math.max(6, workers), dc = Math.max(3, Math.ceil(Math.sqrt(slots))), dr = Math.ceil(slots / dc);
    var C = 2 * dc + 5, R = 4 + 3 * dr;
    var r = { C: C, R: R, slots: slots, ox: R * HW + 4, oy: WALL + HH + 1, blocked: new Set(), sofa: new Set(), things: [],
      door: { c: 0, r: R - 2, flip: false }, boss: { c: dc, r: 1, flip: true }, desks: [] };
    r.W = (C + R) * HW + 8;
    r.H = WALL + (C + R) * HH + 12;
    function put(c, rr, kind, extra) { r.things.push(Object.assign({ c: c, r: rr, kind: kind }, extra)); r.blocked.add(c + ',' + rr); }
    for (var i = 0; i < slots; i++) {
      var seat = { c: 1 + 2 * (i % dc), r: 4 + 3 * Math.floor(i / dc), flip: true };
      r.desks.push(seat);
      put(seat.c, seat.r + 1, 'desk', { n: i });
    }
    put(r.boss.c, r.boss.r + 1, 'boss');
    put(0, 0, 'plant'); put(C - 1, 0, 'plant'); put(C - 1, R - 1, 'plant');
    put(1, 0, 'shelf', { n: 1 });
    for (var s = r.boss.c + 2; s < C - 5; s++) if (s > r.boss.c + 2) put(s, 0, 'shelf', { n: s });
    put(0, 1, 'rack'); put(0, 3, 'tank');
    put(C - 5, 0, 'coffee'); put(C - 4, 0, 'counter'); put(C - 3, 0, 'cooler'); put(C - 2, 0, 'arcade');
    [C - 4, C - 3, C - 2].forEach(function (c, n) { put(c, 4, 'sofa', { n: n }); r.sofa.add(c + ',4'); });
    put(C - 1, 4, 'lamp'); put(C - 3, 6, 'table');
    put(C - 1, 7, 'bean', { n: 0 }); r.sofa.add(C - 1 + ',7');
    put(C - 4, 8, 'bean', { n: 1 }); r.sofa.add(C - 4 + ',8');
    // where idle agents go: flip = faces left, back = faces away from us
    r.spots = [
      { c: C - 5, r: 1, back: true, act: 'coffee' }, { c: C - 3, r: 1, back: true, act: 'water' }, { c: C - 2, r: 1, back: true, act: 'arcade' },
      { c: C - 4, r: 4, flip: true, act: 'sit' }, { c: C - 3, r: 4, flip: true, act: 'sit' }, { c: C - 2, r: 4, flip: true, act: 'sit' },
      { c: C - 1, r: 7, flip: true, act: 'nap' }, { c: C - 4, r: 8, flip: true, act: 'nap' },
      { c: 1, r: 3, back: true, flip: true, act: 'fish' }, { c: 1, r: 1, back: true, act: 'read' },
      { c: C - 5, r: 6, act: 'stand' }, { c: C - 2, r: R - 1, flip: true, act: 'stand' }, { c: 4, r: R - 1, act: 'stand' },
      { c: 2, r: R - 1, act: 'stand' }, { c: C - 5, r: 3, flip: true, act: 'stand' }];
    return r;
  }

  function path(from, to) { // breadth-first over free tiles; a seat may be the start or the end but never a shortcut
    var start = from.c + ',' + from.r, goal = to.c + ',' + to.r;
    if (start === goal) return [];
    var seen = new Map([[start, null]]), queue = [from], steps = [[1, 0], [-1, 0], [0, 1], [0, -1]];
    while (queue.length) {
      var at = queue.shift(), here = at.c + ',' + at.r;
      for (var i = 0; i < 4; i++) {
        var dr = steps[i][1], c = at.c + steps[i][0], r = at.r + dr, k = c + ',' + r;
        if (c < 0 || r < 0 || c >= room.C || r >= room.R || seen.has(k) || (room.blocked.has(k) && k !== goal)) continue;
        if ((room.sofa.has(here) && dr !== 1) || (room.sofa.has(k) && dr !== -1)) continue; // sofas are used from the front
        seen.set(k, at);
        if (k === goal) {
          var out = [{ c: c, r: r }];
          for (var p = at; p && p.c + ',' + p.r !== start; p = seen.get(p.c + ',' + p.r)) out.unshift(p);
          return out;
        }
        queue.push({ c: c, r: r });
      }
    }
    return [{ c: to.c, r: to.r }];
  }

  // ---- people --------------------------------------------------------------------------------------------------
  function mode(a) {
    if (a.limit_paused) return 'paused';
    var s = String(a.status || '').toLowerCase();
    return s === 'working' || s === 'running' ? 'working' : s === 'waiting' ? 'waiting' : s === 'error' ? 'error' : 'idle';
  }
  function short(text, n) { return text.length > n ? text.slice(0, n - 1) + '…' : text; }
  function say(p, text, seconds) {
    text = String(text || '').replace(/```[\s\S]*?(```|$)/g, ' ').replace(/[*_`#>]+/g, '').replace(/\s+/g, ' ').trim();
    if (text) { p.bubble = short(text, 44); p.until = tick + seconds * FPS; }
  }
  function arrive(p) { p.flip = !!p.dest.flip; p.back = !!p.dest.back; p.act = p.dest.act || 'seat'; }
  function send(p, dest) {
    p.dest = dest;
    p.act = null;
    p.path = path({ c: Math.round(p.c), r: Math.round(p.r) }, dest);
    if (reduced.matches) { p.c = dest.c; p.r = dest.r; p.path = []; }
    if (!p.path.length) arrive(p);
  }
  function loiter(p) {
    var free = room.spots.filter(function (s) {
      var used = false;
      people.forEach(function (o) { if (o !== p && o.dest === s) used = true; });
      return !used && s !== p.dest;
    });
    send(p, free[Math.floor(Math.random() * free.length)] || room.door);
    p.next = tick + (9 + Math.random() * 14) * FPS;
  }

  function sync(list) {
    var boss = window.crewtopOffice && window.crewtopOffice.manager();
    var all = (boss ? [Object.assign({}, boss, { name: 'manager', color: '#e08a5f', boss: true })] : [])
      .concat(list.filter(function (a) { return !boss || String(a.name).toLowerCase() !== 'manager'; }));
    var workers = all.length - (boss ? 1 : 0), first = !room;
    if (!room || Math.max(6, workers) !== room.slots) { // a bigger or smaller crew gets a new room
      room = makeRoom(workers);
      people.forEach(function (p, name) { if (p.leaving) people.delete(name); p.fresh = true; });
      cat = { c: room.C - 5, r: 7, path: [], next: tick + 8 * FPS };
      planes = [];
      hits = [];
      size();
    }
    var names = new Set(), desk = 0, queue = 0;
    all.forEach(function (a) {
      names.add(a.name);
      var p = people.get(a.name);
      if (!p) {
        p = { c: room.door.c, r: room.door.r, path: [], look: hash(a.name), fresh: first, until: 0, hold: first ? 0 : tick + 9 * queue++ };
        people.set(a.name, p);
        if (!first) say(p, 'Hi, I am ' + short(a.name, 20) + '!', 4);
      }
      var was = p.mode, seat = a.boss ? room.boss : room.desks[desk++];
      var moved = p.seat !== seat, back = p.leaving;
      p.data = a;
      p.seat = seat;
      p.mode = mode(a);
      p.leaving = false;
      if (p.mode === was && !p.fresh && !back && !(moved && p.mode !== 'idle')) return;
      if (p.mode === 'idle') loiter(p); else send(p, seat);
      if (p.fresh) { p.fresh = false; p.c = p.dest.c; p.r = p.dest.r; p.path = []; arrive(p); }
      if (was === p.mode) return;
      if (p.mode === 'working' && a.task) say(p, a.task, 6);
      if (p.mode === 'idle' && was === 'working') say(p, 'Done!', 5);
    });
    people.forEach(function (p, name) {
      if (!names.has(name) && !p.leaving) { p.leaving = true; p.mode = 'idle'; say(p, 'Bye!', 3); send(p, room.door); }
    });
    if (selected && !names.has(selected)) selected = null;
    renderChips(all);
    renderCard();
  }

  function move(p, dt, speed) { // true once it stands still
    var left = speed * dt;
    while (p.path.length && left > 0) {
      var n = p.path[0], dc = n.c - p.c, dr = n.r - p.r, d = Math.abs(dc) + Math.abs(dr);
      if (d > 0.001) { p.flip = dc - dr < 0; p.back = dc + dr < 0; }
      if (d <= left) { p.c = n.c; p.r = n.r; left -= d; p.path.shift(); if (!p.path.length) return true; }
      else { p.c += dc / d * left; p.r += dr / d * left; left = 0; }
    }
    return false;
  }
  function step(dt) {
    people.forEach(function (p, name) {
      if (tick < p.hold) return; // newcomers walk in one after the other
      if (p.path.length) { if (move(p, dt, SPEED)) arrive(p); return; }
      if (p.leaving) people.delete(name);
      else if (p.mode === 'idle' && tick > p.next && !reduced.matches) loiter(p);
    });
    planes = planes.filter(function (f) { f.t += dt / 1.3; return f.t < 1 && people.has(f.to); });
    if (cat && !reduced.matches) {
      if (cat.path.length) move(cat, dt, 1.8);
      else if (tick > cat.next) {
        for (var i = 0; i < 12; i++) {
          var to = { c: Math.floor(Math.random() * room.C), r: 2 + Math.floor(Math.random() * (room.R - 2)) };
          if (!room.blocked.has(to.c + ',' + to.r)) { cat.path = path({ c: Math.round(cat.c), r: Math.round(cat.r) }, to); break; }
        }
        cat.next = tick + (14 + Math.random() * 20) * FPS;
      }
    }
  }

  // Live messages from the feed: agents say what they just wrote; a new task flies in as a paper plane.
  document.addEventListener('crewtop-message', function (e) {
    var d = e.detail || {}, p = people.get(d.name);
    if (!panel.open || document.hidden || !p || p.leaving) return;
    if (d.role === 'agent') say(p, d.text, 6);
    else if (d.role === 'error') say(p, d.text, 8);
    else if (d.role === 'user' && d.fresh && !p.data.boss) {
      var boss = people.get('manager');
      if (boss && boss.mode === 'working' && !reduced.matches && planes.length < 8) planes.push({ from: 'manager', to: d.name, t: 0 });
      say(p, d.text, 6);
    }
  });

  // ---- walls and floor (drawn once per room and hour) ------------------------------------------------------------
  function wallColumn(side, i, y0, h, color) { // i = pixels from the back corner along the left (-1) or right (1) wall
    px(room.ox + (side < 0 ? -i - 1 : i), room.oy - HH + Math.floor((i + 1) / 2) - y0 - h, 1, h, color);
  }
  function onWall(side, from, w, y0, h, color, frame) {
    for (var i = from; i < from + w; i++) {
      if (frame) wallColumn(side, i, y0 - 2, h + 4, frame);
      if (!frame || (i > from + 1 && i < from + w - 2)) wallColumn(side, i, y0, h, color);
    }
  }
  function wall(side, length) {
    var paper = side < 0 ? '#a8745a' : '#c18d6d', wood = side < 0 ? '#6b4534' : '#835641';
    for (var i = 0; i < length; i++) {
      wallColumn(side, i, 0, WALL, i % 16 < 8 ? paper : shade(paper, 0.95));
      wallColumn(side, i, 0, 17, i % 16 === 0 ? shade(wood, 0.75) : wood);
      wallColumn(side, i, 17, 2, shade(wood, 1.28));
      wallColumn(side, i, 0, 4, shade(wood, 0.62));
      wallColumn(side, i, WALL - 3, 3, shade(wood, 0.8));
      wallColumn(side, i, WALL, 1, INK);
    }
    wallColumn(side, length - 1, 0, WALL, INK);
  }
  function sky() {
    var h = new Date().getHours();
    return h < 6 || h >= 20 ? 'night' : h < 8 || h >= 17 ? 'dusk' : 'day';
  }
  function pane(side, from, w) {
    var time = sky(), top = { night: '#1d2850', dusk: '#e58f6a', day: '#8fd0ee' }[time], city = { night: '#111938', dusk: '#7c4a5c', day: '#6d9ab5' }[time];
    onWall(side, from, w, 24, 24, top, '#f6e8d0');
    for (var i = 2; i < w - 2; i++) {
      if (time === 'dusk') wallColumn(side, from + i, 24, 11, '#f4bd7c');
      var h = 5 + hash('b' + side + from + Math.floor(i / 5)) % 10;
      wallColumn(side, from + i, 24, h, city);
      if (time === 'night' && i % 5 === 2) for (var z = 26; z < 22 + h; z += 4) if (hash('l' + from + i + z) % 3) wallColumn(side, from + i, z, 2, '#ffd773');
      if (time === 'night' && hash('s' + from + i) % 6 === 0) wallColumn(side, from + i, 41 + hash('t' + i) % 5, 1, '#cfd8ff');
    }
    if (time === 'day') { onWall(side, from + 6, 8, 41, 2, '#ffffff'); onWall(side, from + 8, 4, 43, 1, '#ffffff'); }
    if (time === 'night') onWall(side, from + w - 9, 4, 41, 4, '#fff3c4');
    onWall(side, from + Math.floor(w / 2) - 1, 2, 24, 24, '#f6e8d0');
    onWall(side, from - 1, w + 2, 20, 2, '#d9c3a2');
  }
  function walls() {
    var left = room.R * HW, right = room.C * HW, i, k;
    wall(-1, left);
    wall(1, right);
    pane(1, room.boss.c * HW - 13, 42);
    for (i = (room.boss.c + 2) * HW + 34; i + 40 < (room.C - 6) * HW; i += 60) pane(1, i, 36);
    var door = room.door.r * HW - 2;
    for (i = 92; i + 34 < door - 2; i += 48) pane(-1, i, 30);
    onWall(-1, door - 2, 24, 0, 43, INK);
    onWall(-1, door, 20, 0, 41, '#8f4f36');
    onWall(-1, door + 3, 14, 23, 14, '#a9634a'); onWall(-1, door + 3, 14, 5, 14, '#a9634a');
    onWall(-1, door + 2, 2, 19, 3, '#f0c766');
    // crewtop poster: the crowned manager and two helpers
    var s = (room.C - 5) * HW + 6;
    onWall(1, s, 40, 25, 24, '#241a17', '#e08a5f');
    [[10, '#8aa8ff'], [20, '#e08a5f'], [30, '#7fd08f']].forEach(function (b, n) {
      onWall(1, s + b[0] - 3, 7, 30, n === 1 ? 10 : 7, b[1]);
      onWall(1, s + b[0] - 2, 1, 33, 2, INK); onWall(1, s + b[0] + 2, 1, 33, 2, INK);
    });
    for (k = -3; k <= 3; k++) wallColumn(1, s + 20 + k, 41, k % 3 ? 1 : 4, '#ffd34d');
    onWall(-1, 36, 48, 21, 28, '#f3ece0', '#8a6248'); // task board; its notes are live, see board()
    onWall(-1, 53, 1, 21, 28, '#d6c9b8'); onWall(-1, 68, 1, 21, 28, '#d6c9b8');
    onWall(-1, 40, 11, 44, 2, '#b9a89c'); onWall(-1, 55, 11, 44, 2, STATUS.working); onWall(-1, 70, 11, 44, 2, STATUS.waiting);
  }
  function board() {
    var count = [0, 0, 0];
    people.forEach(function (p) {
      if (p.leaving) return;
      var col = p.mode === 'idle' ? 0 : p.mode === 'working' ? 1 : 2, n = count[col]++;
      if (n < 6) onWall(-1, 40 + col * 15 + (n % 2) * 6, 5, 37 - Math.floor(n / 2) * 6, 5, p.data.color);
    });
  }
  function clock() {
    var now = new Date(), i = (room.C - 6) * HW + 2;
    [[3, 7], [1, 11], [0, 13], [0, 13], [0, 13], [0, 13], [0, 13], [0, 13], [0, 13], [1, 11], [3, 7]].forEach(function (row, n) {
      wallColumn(1, i + n, 31 + row[0], row[1], INK);
      if (n && n < 10) wallColumn(1, i + n, 32 + row[0], row[1] - 2, '#fffaf0');
    });
    [[now.getHours() % 12 / 12 + now.getMinutes() / 720, 2], [now.getMinutes() / 60, 4]].forEach(function (hand) {
      for (var d = 0; d <= hand[1]; d++) wallColumn(1, Math.round(i + 5 + Math.sin(hand[0] * 6.283) * d * 0.8), Math.round(37 + Math.cos(hand[0] * 6.283) * d), 1, INK);
    });
  }

  function floor() {
    var C = room.C, R = room.R, x, y, i;
    var lx = room.ox - R * HW, ly = room.oy - HH + R * HH; // left corner of the floor; its front edges are 9 px thick
    for (i = 0; i < C * HW; i++) { y = ly + Math.floor((i + 1) / 2); px(lx + i, y - 1, 1, 11, INK); px(lx + i, y, 1, 9, '#7d4f39'); px(lx + i, y, 1, 2, '#a26c4e'); }
    for (i = 0; i < R * HW; i++) { x = lx + C * HW + i; y = ly + C * HH - Math.floor((i + 1) / 2); px(x, y - 1, 1, 11, INK); px(x, y, 1, 9, '#93603f'); px(x, y, 1, 2, '#b57d58'); }
    for (var r = 0; r < R; r++) for (var c = 0; c < C; c++) {
      var p = point(c, r), rug = c >= C - 4 && r >= 3 && r <= 7, red = Math.abs(c - room.boss.c) <= 1 && r <= 2;
      var color = rug ? ((c + r) % 2 ? '#5e4a72' : '#67527d') : red ? ((c + r) % 2 ? '#a5443c' : '#b04d43')
        : ['#d3a474', '#cd9d6c', '#d8aa7b', '#c99866'][hash(c + '.' + r) % 4];
      slab(p.x, p.y, 8, 8, 0, color);
      if (!rug && !red) for (i = -16; i < 16; i++) px(p.x + i, p.y + lower(8, 8, i) - 1, 1, 1, shade(color, 0.9));
    }
    rugEdge(C - 4, 3, C - 1, 7, '#8f78ab');
    rugEdge(room.boss.c - 1, 0, room.boss.c + 1, 2, '#e0a45a');
    var mat = point(0, room.door.r);
    slab(mat.x, mat.y, 5, 7, 1, '#7c8a55', '#4d5735', '#5d6940', true);
    if (sky() !== 'day') {
      var lamp = point(C - 2.3, 4.7);
      [14, 11, 8].forEach(function (n) { slab(lamp.x, lamp.y, n, n, 0, 'rgba(255,214,130,.09)'); });
    }
  }
  function rugEdge(c0, r0, c1, r1, color) {
    var a = (c1 - c0 + 1) * 8, b = (r1 - r0 + 1) * 8, mid = point((c0 + c1) / 2, (r0 + r1) / 2);
    for (var X = -(a + b) + 4; X < a + b - 4; X++) { px(mid.x + X, mid.y + upper(a, b, X) + 2, 1, 1, color); px(mid.x + X, mid.y + lower(a, b, X) - 3, 1, 1, color); }
  }
  var still = null, stillKey = '';
  function backdrop() {
    var key = [room.C, room.R, new Date().getHours()].join();
    if (key !== stillKey) {
      stillKey = key;
      still = still || document.createElement('canvas');
      still.width = room.W; still.height = room.H;
      var main = g;
      g = still.getContext('2d');
      walls();
      floor();
      g = main;
    }
    return still;
  }

  // ---- furniture -------------------------------------------------------------------------------------------------
  var STILL = {
    desk: function (x, y, t) {
      block(x + 9, y - 1, 2, 5, 9, '#c4925f'); block(x - 9, y - 1 + 1, 2, 5, 9, '#c4925f');
      slab(x, y - 9, 9, 6, 2, '#efc994', '#b98650', '#d09c66', true);
      if (t.n % 3 === 0) { px(x + 7, y - 16, 4, 5, INK); px(x + 8, y - 15, 2, 3, '#ef6b6b'); }
      if (t.n % 3 === 1) { slab(x + 6, y - 11, 2, 3, 1, '#ffffff', '#d5cdc2', '#e5ddd2'); }
      if (t.n % 3 === 2) { px(x + 6, y - 15, 5, 4, '#c4673f'); px(x + 5, y - 20, 3, 5, '#63a35a'); px(x + 9, y - 19, 3, 4, '#4f8a4b'); px(x + 7, y - 22, 3, 6, '#7cbd6b'); }
    },
    boss: function (x, y) {
      slab(x, y, 11, 6, 10, '#8a4b32', '#6a3825', '#7a422c', true);
      slab(x, y - 10, 12, 7, 2, '#a65f40', '#74402a', '#8a4b32', true);
      face(x, y, 11, 6, -1, 8, 3, 6, 5, '#f0c766');
      px(x + 9, y - 21, 1, 7, INK); px(x + 6, y - 24, 7, 4, '#6fcf97'); px(x + 7, y - 14, 5, 2, INK); // banker's lamp
    },
    plant: function (x, y) {
      block(x, y, 5, 5, 9, '#cf7147');
      slab(x, y - 9, 4, 4, 0, '#4a3026');
      [[-7, -20, 6, 9], [3, -21, 6, 10], [-3, -30, 6, 18], [-10, -27, 5, 8], [6, -28, 5, 8], [-1, -35, 4, 7]].forEach(function (l) { px(x + l[0] - 1, y + l[1] - 1, l[2] + 2, l[3] + 2, INK); });
      [[-7, -20, 6, 9, '#4c8a4c'], [3, -21, 6, 10, '#5a9c55'], [-10, -27, 5, 8, '#5a9c55'], [6, -28, 5, 8, '#4c8a4c'], [-3, -30, 6, 18, '#6cb061'], [-1, -35, 4, 7, '#86c777']]
        .forEach(function (l) { px(x + l[0], y + l[1], l[2], l[3], l[4]); px(x + l[0] + 1, y + l[1] + 1, 1, l[3] - 3, 'rgba(255,255,255,.22)'); });
    },
    shelf: function (x, y, t) {
      x += 4; y -= 2;
      block(x, y, 8, 4, 38, '#9a6542');
      for (var row = 0; row < 3; row++) {
        face(x, y, 8, 4, -1, 2, 3 + row * 12, 12, 10, '#3d2519');
        for (var b = 0; b < 6; b++) face(x, y, 8, 4, -1, 2 + b * 2, 3 + row * 12, 2, 6 + hash('h' + t.n + row + b) % 4, ['#e0694c', '#e8b84a', '#5f9bc4', '#7ab567', '#b985c4', '#efe6d6'][hash('c' + t.n + row + b) % 6]);
      }
    },
    rack: function (x, y) {
      x -= 4; y -= 2;
      block(x, y, 4, 7, 36, '#4a4c5c');
      for (var row = 0; row < 5; row++) { face(x, y, 4, 7, 1, 2, 3 + row * 6, 10, 4, '#1d1f2a'); face(x, y, 4, 7, 1, 3, 4 + row * 6, 4, 1, '#6d7088'); }
    },
    tank: function (x, y) {
      x -= 2; y -= 1;
      block(x, y, 5, 7, 11, '#8a5b3c');
      slab(x, y - 11, 5, 7, 14, '#a5e3f2', '#2f86b0', '#46a6d0', true);
      face(x, y - 11, 5, 7, 1, 1, 0, 12, 2, '#e8cf94'); face(x, y - 11, 5, 7, 1, 10, 2, 1, 7, '#4fa562'); face(x, y - 11, 5, 7, 1, 2, 2, 1, 4, '#4fa562');
    },
    counter: function (x, y) {
      x += 2; y -= 1;
      block(x, y, 8, 6, 13, '#efe3cf'); face(x, y, 8, 6, -1, 0, 0, 16, 11, '#7c9a92'); face(x, y, 8, 6, -1, 7, 1, 1, 9, '#5d7871');
      px(x - 4, y - 19, 4, 5, INK); px(x - 3, y - 18, 2, 3, '#ffffff'); px(x + 2, y - 18, 4, 5, INK); px(x + 3, y - 17, 2, 3, '#e08a5f');
    },
    coffee: function (x, y) {
      x += 2; y -= 1;
      block(x, y, 8, 6, 13, '#efe3cf'); face(x, y, 8, 6, -1, 0, 0, 16, 11, '#7c9a92'); face(x, y, 8, 6, -1, 7, 1, 1, 9, '#5d7871');
      block(x + 1, y - 13, 5, 4, 15, '#d4574a');
      face(x + 1, y - 13, 5, 4, -1, 2, 1, 6, 6, INK); face(x + 1, y - 13, 5, 4, -1, 4, 1, 2, 3, '#ffffff'); face(x + 1, y - 13, 5, 4, -1, 2, 10, 5, 2, '#f7d7cf');
    },
    cooler: function (x, y) {
      x += 2; y -= 1;
      block(x, y, 4, 4, 18, '#f1f4f7');
      px(x - 5, y - 36, 10, 16, INK); px(x - 4, y - 35, 8, 14, '#5fb4e6'); px(x - 3, y - 34, 2, 11, '#c4ebff'); px(x - 4, y - 31, 8, 1, '#8fd0f2');
      face(x, y, 4, 4, -1, 2, 10, 2, 2, '#5fb4e6'); face(x, y, 4, 4, -1, 5, 10, 2, 2, '#ef6b6b');
    },
    arcade: function (x, y) {
      x += 3; y -= 1;
      block(x, y, 6, 5, 36, '#4d3f86');
      face(x, y, 6, 5, -1, 1, 30, 10, 5, '#ffd34d'); face(x, y, 6, 5, -1, 1, 17, 10, 11, INK); face(x, y, 6, 5, -1, 1, 3, 10, 9, '#e0694c');
      slab(x - 5, y - 11, 5, 2, 3, '#7a69c4', '#3b3069', '#5a4c99', true); px(x - 8, y - 18, 2, 3, '#ef6b6b'); px(x - 3, y - 14, 2, 1, '#6fcf97');
    },
    sofa: function (x, y, t) {
      slab(x + 5, y - 2, 8, 3, 18, '#6bb3ae', '#3a6f6d', '#4a8886', true);
      slab(x - 2, y + 1, 8, 5, 8, '#5ba19d', '#35696a', '#468280', true);
      if (t.n === 2) slab(x + 5, y + 5, 2, 7, 12, '#6bb3ae', '#35696a', '#468280', true);
      if (t.n === 0) slab(x - 9, y - 2, 2, 7, 12, '#6bb3ae', '#35696a', '#468280', true);
    },
    table: function (x, y) {
      block(x, y, 2, 2, 6, '#6b4534');
      slab(x, y - 6, 8, 7, 2, '#efc994', '#b98650', '#d09c66', true);
      slab(x + 4, y - 8, 3, 2, 1, '#e0694c', '#a3432b', '#c2553c'); px(x - 6, y - 12, 4, 4, '#ffffff'); px(x - 5, y - 11, 2, 1, '#8a5230');
    },
    bean: function (x, y, t) {
      var c = t.n ? '#e8a04a' : '#d9694c';
      [[-7, -9, 14], [-10, -7, 20], [-12, -5, 24], [-12, -2, 24], [-10, 1, 20]].forEach(function (s) { px(x + s[0] - 1, y + s[1] - 1, s[2] + 2, 5, INK); });
      [[-7, -9, 14, 1.12], [-10, -7, 20, 1.06], [-12, -5, 24, 1], [-12, -2, 24, 0.9], [-10, 1, 20, 0.78]].forEach(function (s) { px(x + s[0], y + s[1], s[2], 3, shade(c, s[3])); });
    },
    lamp: function (x, y) {
      block(x, y, 3, 3, 2, '#4a3026'); px(x - 1, y - 38, 2, 37, INK);
      [[-4, -48, 8], [-5, -45, 10], [-6, -42, 12], [-7, -39, 14]].forEach(function (s) { px(x + s[0] - 1, y + s[1] - 1, s[2] + 2, 5, INK); });
      [[-4, -48, 8], [-5, -45, 10], [-6, -42, 12], [-7, -39, 14]].forEach(function (s, n) { px(x + s[0], y + s[1], s[2], 3, ['#ffe9ad', '#ffe09a', '#ffd883', '#ffcf6e'][n]); });
    },
    chair: function (x, y, t) {
      px(x - 1, y - 5, 2, 6, INK); px(x - 6, y, 12, 2, INK);
      slab(x + 5, y - 4, 6, 1, 17, t.boss ? '#c9584a' : '#7a7396', t.boss ? '#983d33' : '#575173', t.boss ? '#b04a3e' : '#69628a', true);
      slab(x, y - 5, 6, 6, 2, t.boss ? '#b04a3e' : '#69628a', t.boss ? '#7f322a' : '#454060', t.boss ? '#983d33' : '#575173', true);
    }
  };
  function laptop(x, y, seat) { // we see the back of the lid; the logo takes the agent's colour
    var on = seat && !seat.path.length && seat.act === 'seat';
    x -= 1;
    slab(x + 1, y - 11, 5, 4, 1, '#c9ccd6', '#8d909c', '#a5a8b4');
    for (var i = 0; i < 11; i++) { px(x - 9 + i, y - 20 + Math.floor(i / 2), 1, 11, INK); if (i && i < 10) px(x - 9 + i, y - 19 + Math.floor(i / 2), 1, 9, on ? '#dfe2ea' : '#a3a6b2'); }
    px(x - 5, y - 14, 3, 3, on ? seat.data.color : '#7f828e');
  }
  function thing(t) {
    var p = point(t.c, t.r), x = p.x, y = p.y, slow = Math.floor(tick / 5);
    picture(t.kind + (t.n || 0), x, y, function (px0, py0) { STILL[t.kind](px0, py0, t); });
    if (t.kind === 'desk' || t.kind === 'boss') laptop(x, y - (t.kind === 'boss' ? 3 : 2) + 2, owner(t));
    else if (t.kind === 'rack') {
      for (var row = 0; row < 5; row++) for (var l = 0; l < 2; l++) face(x - 4, y - 2, 4, 7, 1, 8 + l * 2, 5 + row * 6, 1, 1, hash('led' + row + l + slow) % 3 ? '#6fcf97' : '#f2c14e');
    } else if (t.kind === 'tank') {
      [[0, 4, '#ff9a4d'], [40, 8, '#ffd34d']].forEach(function (f) {
        var k = Math.abs((slow + f[0]) % 16 - 8);
        face(x - 2, y - 12, 5, 7, 1, 1 + k, f[1], 3, 2, f[2]);
      });
    } else if (t.kind === 'arcade') {
      for (var n = 0; n < 4; n++) face(x + 3, y - 1, 6, 5, -1, 2 + hash('a' + n + slow) % 8, 18 + (n * 3 + slow) % 9, 1, 1, ['#6fcf97', '#ef6b6b', '#8aa8ff', '#ffd34d'][n]);
    } else if (t.kind === 'coffee' && !reduced.matches) {
      for (var s = 0; s < 3; s++) px(x + 3 + (tick / 6 + s & 1), y - 33 - (tick / 4 + s * 4) % 12, 1, 2, 'rgba(255,255,255,.45)');
    }
  }
  function owner(t) {
    var found = null;
    people.forEach(function (p) { if (p.seat && p.seat.c === t.c && p.seat.r === t.r - 1 && !p.leaving) found = p; });
    return found;
  }

  // ---- avatars ---------------------------------------------------------------------------------------------------
  // rows = [dx, width] per pixel row; the outline follows the shape so corners look round
  function person(p) {
    var at = point(p.c, p.r), walking = p.path.length > 0, anim = !reduced.matches;
    var seated = p.act === 'seat' && !p.leaving, sit = !walking && (seated || p.act === 'sit' || p.act === 'nap');
    var lift = !sit ? 0 : seated ? 5 : p.act === 'nap' ? 3 : 7;
    var pose = {
      sit: sit, back: !!p.back && !sit, flip: !!p.flip, step: walking && anim ? Math.floor(tick / 2) % 4 : 0,
      type: seated && p.mode === 'working' && anim ? Math.floor(tick / 2) % 2 + 1 : 0,
      wave: seated && p.mode === 'waiting' ? 1 + (anim ? Math.floor(tick / 4) % 2 : 0) : 0,
      cup: !walking && p.act === 'coffee', play: !walking && p.act === 'arcade' ? 1 + (anim ? Math.floor(tick / 3) % 2 : 0) : 0,
      shut: p.act === 'nap' || p.mode === 'paused' || (anim && (tick + p.look) % 55 < 2), sad: p.mode === 'error'
    };
    var y = at.y - lift - pose.step % 2 + (sit ? 2 : 0), x = at.x + (seated ? 2 : 0);
    g.fillStyle = 'rgba(30,18,12,.25)';
    if (!sit) { g.fillRect(Math.round(x) - 7, Math.round(at.y) - 1, 14, 3); g.fillRect(Math.round(x) - 5, Math.round(at.y) - 2, 10, 5); }
    picture('p' + JSON.stringify([p.look, p.data.color, !!p.data.boss, pose]), x, y, function (cx, cy) { avatar(cx, cy, p.look, p.data.color, p.data.boss, pose); });
    if (p.mode === 'error' && !walking) {
      px(x - 7, y - 47, 14, 5, INK); px(x - 6, y - 46, 12, 3, '#7d7486'); px(x - 3, y - 49, 7, 4, '#7d7486');
      if (tick % 8 < 4 || !anim) { px(x - 3, y - 42, 1, 3, '#8ec5ff'); px(x + 2, y - 41, 1, 3, '#8ec5ff'); }
    }
    hits.push({ name: p.data.name, x: x - 10, y: y - 40, w: 20, h: 42, head: { x: x, y: y - (p.data.boss ? 43 : p.mode === 'error' ? 47 : 36) } });
  }

  function avatar(x, y, look, shirt, boss, o) {
    var d = o.flip ? -1 : 1, skin = SKIN[look % 4], hair = HAIR[(look >>> 2) % 7], style = (look >>> 5) % 7, extra = (look >>> 9) % 6;
    var pants = ['#3f486e', '#4a4038', '#365a5c', '#5b3f56'][(look >>> 12) % 4], dark = shade(shirt || '#89b4fa', 0.78), swing = o.step === 1 ? 1 : o.step === 3 ? -1 : 0;
    shirt = shirt || '#89b4fa';
    function r(dx, dy, w, h, c) { px(d > 0 ? x + dx : x - dx - w, y + dy, w, h, c); }
    function blob(top, rows, color) {
      rows.forEach(function (s, i) { r(s[0] - 1, top + i, s[1] + 2, 1, INK); });
      var a = rows[0], z = rows[rows.length - 1];
      r(a[0], top - 1, a[1], 1, INK); r(z[0], top + rows.length, z[1], 1, INK);
      rows.forEach(function (s, i) { r(s[0], top + i, s[1], 1, color); });
    }
    function many(n, dx, w) { var out = []; while (n--) out.push([dx, w]); return out; }

    // legs
    if (o.sit) {
      blob(-7, many(4, -3, 10), pants); r(-3, -4, 10, 1, shade(pants, 0.8));
      blob(-4, many(6, 3, 4), pants); blob(1, many(2, 3, 6), '#f3ece0');
    } else {
      [[-5, swing], [1, -swing]].forEach(function (leg, i) {
        var up = leg[1] > 0 ? 2 : 0;
        blob(-9 - up, many(7, leg[0], 4), i ? pants : shade(pants, 0.82));
        blob(-2 - up, [[leg[0], 4], [leg[0], o.back ? 4 : 5]], '#f3ece0');
      });
    }
    // far arm, torso, near arm
    var t = o.sit ? -18 : -20, reach = o.type || o.play ? 1 : 0;
    function arm(dx, move, front) {
      if (front && o.wave) return; // the raised arm is drawn over the head
      if (reach) { var tap = (o.type || o.play) === (front ? 1 : 2) ? 1 : 0; blob(t + 3, many(3, dx, front ? 5 : 4), dark); blob(t + 4 - tap, many(3, dx + (front ? 5 : 4), 2), skin); return; }
      blob(t + 1 + move, many(6, dx, 3), dark); blob(t + 7 + move, many(2, dx, 3), skin);
    }
    arm(-8, swing, false);
    blob(t, [[-5, 10], [-6, 12]].concat(many(9, -6, 12)), shirt);
    r(3, t + 1, 3, 10, dark); r(-6, t + 10, 12, 1, dark);
    if (!o.back) {
      if (boss) { r(0, t, 4, 7, '#ffffff'); r(1, t + 1, 2, 6, '#b3372e'); }
      else if (look % 3 === 0) { r(-1, t, 4, 2, skin); r(0, t + 5, 3, 3, 'rgba(255,255,255,.75)'); }
      else if (look % 3 === 1) { r(-6, t + 4, 12, 2, 'rgba(255,255,255,.45)'); r(0, t, 3, 1, skin); }
      else { r(-2, t, 1, 5, '#ffffff'); r(3, t, 1, 5, '#ffffff'); r(-1, t, 4, 1, skin); }
    }
    arm(6, -swing, true);
    if (o.cup) { r(8, t + 5, 4, 4, '#ffffff'); r(9, t + 5, 2, 1, '#8a5230'); }

    // head
    var h = t - 15;
    if (style === 1 || style === 6) blob(h + 4, many(style === 1 ? 14 : 9, style === 1 ? -8 : -10, style === 1 ? 6 : 4), shade(hair, 0.85)); // long hair, ponytail
    blob(h, [[-4, 8], [-6, 12]].concat(many(9, -7, 14), [[-6, 12], [-5, 10], [-3, 7]]), skin);
    if (o.back) {
      blob(h, [[-4, 8], [-6, 12]].concat(many(8, -7, 14), [[-6, 12]]), hair); r(-4, h + 2, 5, 1, shade(hair, 1.35));
    } else {
      r(-6, h + 11, 11, 1, shade(skin, 0.88));
      if (o.shut) { r(0, h + 8, 2, 1, INK); r(4, h + 8, 2, 1, INK); }
      else { r(0, h + 6, 2, 3, INK); r(4, h + 6, 2, 3, INK); r(1, h + 6, 1, 1, '#ffffff'); r(5, h + 6, 1, 1, '#ffffff'); }
      r(-2, h + 9, 2, 1, 'rgba(232,96,88,.5)'); r(6, h + 9, 1, 1, 'rgba(232,96,88,.5)');
      if (o.sad) { r(2, h + 11, 3, 1, '#7c3028'); r(1, h + 12, 1, 1, '#7c3028'); } else { r(2, h + 11, 3, 1, '#a8543f'); r(1, h + 10, 1, 1, '#a8543f'); }
      // hair: cap of hair, sideburn at the back of the head and a fringe
      r(-4, h, 8, 1, hair); r(-6, h + 1, 12, 1, hair); r(-7, h + 2, 14, 2, hair); r(-7, h + 4, style === 2 ? 14 : 5, 1, hair); r(-7, h + 5, 4, style === 1 ? 7 : 3, hair);
      if (style === 0) r(1, h + 4, 6, 1, hair);
      if (style === 4) { r(-1, h + 4, 3, 2, hair); r(4, h + 4, 3, 1, hair); }
      r(-3, h + 1, 5, 1, shade(hair, 1.35));
      if (extra === 0) { // glasses
        [-1, 3].forEach(function (k) { r(k, h + 5, 4, 5, INK); r(k + 1, h + 6, 2, 3, '#e4f2fb'); if (!o.shut) r(k + 2, h + 6, 1, 2, INK); });
        r(-5, h + 6, 4, 1, INK);
      }
      if (extra === 1) { r(-3, h + 10, 9, 3, hair); r(2, h + 11, 3, 1, '#a8543f'); }
    }
    if (style === 3) [[-8, 1], [-9, 4], [-5, -2], [0, -3], [4, -1], [-8, 7]].forEach(function (b, i) { if (i < 5) { blob(h + b[1], many(3, b[0], 4), hair); } else r(b[0], h + b[1], 3, 3, hair); });
    if (style === 5 && !boss) blob(h - 4, [[-2, 4], [-3, 6], [-3, 6], [-2, 4]], hair); // bun
    if (extra === 2 && !boss) { // cap in a contrasting colour
      blob(h - 1, [[-4, 8], [-6, 12], [-7, 14], [-7, 14]], '#f3ece0'); r(-7, h + 2, 14, 1, dark); if (!o.back) blob(h + 3, [[2, 9]], '#d9cdbb');
    }
    if (extra === 3) { blob(h + 5, many(5, -5, 3), '#33303f'); r(-5, h + 6, 1, 3, shirt); if (!boss) r(-3, h - 2, 7, 1, INK); r(-5, h - 1, 2, 6, INK); } // headphones
    if (boss) { blob(h - 4, many(3, -5, 11), '#ffd34d'); [-5, 0, 4].forEach(function (k) { blob(h - 7, many(3, k, 2), '#ffd34d'); }); r(-5, h - 2, 11, 1, '#d99a2b'); r(0, h - 3, 2, 2, '#e0584a'); }
    if (o.wave) { blob(t - 9 - o.wave, many(11, 9, 3), dark); blob(t - 13 - o.wave, many(4, 9, 4), skin); r(7, t + 1, 4, 3, dark); }
  }

  function drawCat() {
    var at = point(cat.c, cat.r), walk = cat.path.length > 0, s = walk ? Math.floor(tick / 2) % 2 : 0;
    picture('cat' + [walk, s, !!cat.flip, !walk && Math.floor(tick / 15) % 2], at.x, at.y, function (x, y) {
      var d = cat.flip ? -1 : 1, breathe = !walk && Math.floor(tick / 15) % 2;
      function r(dx, dy, w, h, c) { px(d > 0 ? x + dx : x - dx - w, y + dy, w, h, c); }
      if (walk) {
        r(-7, -8, 13, 7, INK); r(-6, -3, 3, 4 - s, INK); r(2, -3, 3, 3 + s, INK); r(-9, -13, 3, 7, INK); r(2, -13, 9, 8, INK); r(3, -15, 2, 3, INK); r(8, -15, 2, 3, INK);
        r(-6, -7, 11, 5, '#f0a35c'); r(-5, -7, 2, 3, '#d07f38'); r(-1, -7, 2, 3, '#d07f38'); r(-8, -12, 1, 5, '#f0a35c'); r(3, -12, 7, 6, '#f0a35c'); r(5, -10, 1, 2, INK); r(8, -10, 1, 2, INK); r(6, -8, 3, 1, '#ffe3c4');
      } else { // curled up asleep
        r(-8, -7 - breathe, 16, 8 + breathe, INK); r(-7, -6 - breathe, 14, 6 + breathe, '#f0a35c'); r(-4, -6 - breathe, 2, 3, '#d07f38'); r(0, -6 - breathe, 2, 3, '#d07f38');
        r(2, -7, 8, 7, INK); r(3, -9, 2, 3, INK); r(7, -9, 2, 3, INK); r(3, -6, 6, 5, '#f7b978'); r(4, -4, 1, 1, INK); r(7, -4, 1, 1, INK); r(-7, -1, 9, 1, '#d07f38');
      }
    });
  }

  function drawPlanes() {
    planes.forEach(function (f) {
      var a = people.get(f.from), b = people.get(f.to);
      if (!a || !b) return;
      var from = point(a.c, a.r), to = point(b.c, b.r), d = to.x < from.x ? -1 : 1;
      var x = Math.round(from.x + (to.x - from.x) * f.t), y = Math.round(from.y + (to.y - from.y) * f.t - 30 - Math.sin(f.t * Math.PI) * 26);
      [[0, 9], [1, 8], [3, 6], [4, 3]].forEach(function (s, i) { px(d > 0 ? x - 4 + s[0] - 1 : x + 4 - s[0] - s[1] - 1, y + i - 1, s[1] + 2, 3, INK); });
      [[0, 9], [1, 8], [3, 6], [4, 3]].forEach(function (s, i) { px(d > 0 ? x - 4 + s[0] : x + 4 - s[0] - s[1], y + i, s[1], 1, i > 1 ? '#c9d3e6' : '#ffffff'); });
    });
  }

  // ---- names and speech, drawn at screen resolution so they stay readable ----------------------------------------
  function rounded(x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }
  function overlay() {
    var k = window.devicePixelRatio || 1, placed = [];
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    function fit(b) { // move up until it covers no other label
      b.x = Math.max(3, Math.min(cv.width - b.w - 3, b.x));
      for (var n = 0; n < 12; n++) {
        var o = placed.find(function (q) { return b.x < q.x + q.w && b.x + b.w > q.x && b.y < q.y + q.h && b.y + b.h > q.y; });
        if (!o) break;
        b.y = o.y - b.h - 2 * k;
      }
      b.y = Math.max(3, b.y);
      placed.push(b);
      return b;
    }
    hits.slice().sort(function (a, b) { return b.head.y - a.head.y; }).forEach(function (hit) {
      var p = people.get(hit.name);
      if (!p) return;
      var x = view.x + hit.head.x * view.s, y = view.y + hit.head.y * view.s, on = hit.name === selected || hit.name === hovered;
      ctx.font = '600 ' + 11 * k + 'px system-ui, sans-serif';
      var text = MARK[p.mode] + short(hit.name, 18), w = ctx.measureText(text).width + 12 * k;
      var tag = fit({ x: x - w / 2, y: y - 17 * k, w: w, h: 16 * k });
      ctx.fillStyle = on ? '#e08a5f' : 'rgba(23,18,15,.86)';
      rounded(tag.x, tag.y, tag.w, tag.h, 8 * k); ctx.fill();
      ctx.fillStyle = on ? '#17120f' : STATUS[p.mode];
      ctx.fillText(text, tag.x + w / 2, tag.y + 8.5 * k);
      hit.tag = tag; hit.at = x;
    });
    hits.forEach(function (hit) {
      var p = people.get(hit.name);
      if (!p || !hit.tag) return;
      var still2 = !p.path.length, words = p.mode === 'waiting' ? 'Can I get permission?' : tick < p.until ? p.bubble
        : p.mode === 'working' && still2 ? '•••'.slice(0, reduced.matches ? 3 : Math.floor(tick / 5) % 3 + 1) : still2 && p.act === 'nap' && p.mode === 'idle' ? 'z z z' : '';
      if (!words) return;
      ctx.font = 12 * k + 'px system-ui, sans-serif';
      var w = (words[0] === '•' ? 16 * k : ctx.measureText(words).width) + 16 * k, h = 22 * k;
      var b = fit({ x: hit.at - w / 2, y: hit.tag.y - h - 6 * k, w: w, h: h }), tip = Math.max(b.x + 10 * k, Math.min(b.x + w - 10 * k, hit.at));
      ctx.fillStyle = p.mode === 'waiting' ? '#ffe9b0' : p.mode === 'error' ? '#ffd9d4' : '#fffdf8';
      ctx.strokeStyle = INK; ctx.lineWidth = 2 * k;
      rounded(b.x, b.y, w, h, 7 * k); ctx.stroke(); ctx.fill();
      ctx.beginPath(); ctx.moveTo(tip - 4 * k, b.y + h - k); ctx.lineTo(tip, b.y + h + 5 * k); ctx.lineTo(tip + 4 * k, b.y + h - k); ctx.stroke(); ctx.fill();
      ctx.fillStyle = INK; ctx.fillText(words, b.x + w / 2, b.y + h / 2 + 0.5 * k);
    });
  }

  function draw() {
    if (!room || !cv.width) return;
    hits = [];
    g.clearRect(0, 0, low.width, low.height);
    g.drawImage(backdrop(), 0, 0);
    board();
    clock();
    var picked = selected && people.get(selected);
    if (picked) { var t = point(picked.c, picked.r); slab(t.x, t.y, 8, 8, 0, 'rgba(255,190,120,.75)'); slab(t.x, t.y, 6, 6, 0, 'rgba(224,138,95,.6)'); }
    var items = room.things.map(function (th) { return { d: th.c + th.r, f: function () { thing(th); } }; });
    room.desks.concat([room.boss]).forEach(function (s) {
      var at = point(s.c, s.r), boss = s === room.boss;
      items.push({ d: s.c + s.r - 0.2, f: function () { picture('chair' + boss, at.x, at.y, function (x, y) { STILL.chair(x, y, { boss: boss }); }); } });
    });
    people.forEach(function (p) { items.push({ d: p.c + p.r + 0.05, f: function () { person(p); } }); });
    if (cat) items.push({ d: cat.c + cat.r + 0.04, f: drawCat });
    items.sort(function (a, b) { return a.d - b.d; }).forEach(function (it) { it.f(); });
    drawPlanes();
    ctx.clearRect(0, 0, cv.width, cv.height);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(low, view.x, view.y, low.width * view.s, low.height * view.s);
    overlay();
  }

  function size() {
    cv.style.width = '';
    if (!room || !stage.clientWidth || !stage.clientHeight) return;
    var k = window.devicePixelRatio || 1;
    low.width = room.W; low.height = room.H;
    cv.width = Math.round(stage.clientWidth * k); cv.height = Math.round(stage.clientHeight * k);
    var top = 26 * k; // room for the labels of whoever stands at the back
    var tall = cv.height / room.H, s = Math.min(cv.width / room.W, tall);
    if (s < 1.9 * k) { // narrow screen: keep people legible and let the stage scroll sideways
      s = Math.max(s, Math.min(1.9 * k, tall));
      cv.width = Math.max(cv.width, Math.round(room.W * s));
      cv.style.width = cv.width / k + 'px';
      stage.scrollLeft = (cv.width / k - stage.clientWidth) / 2;
    }
    if (s > 1) s = Math.floor(s * 2) / 2; // half steps keep the pixels even
    var free = cv.height - room.H * s;
    view = { s: s, x: Math.round((cv.width - room.W * s) / 2), y: Math.round(Math.max(Math.min(free, top), free / 2)) };
  }

  // ---- details card and agent list (text only: names and tasks are untrusted) --------------------------------------
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function pick(name) {
    selected = selected === name ? null : name;
    chips.querySelectorAll('button').forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.name === selected)); });
    renderCard();
    draw();
  }
  function renderChips(all) {
    var key = JSON.stringify([selected, all.map(function (a) { return [a.name, a.color, mode(a)]; })]);
    if (chips.dataset.key === key) return;
    chips.dataset.key = key;
    var focused = document.activeElement && document.activeElement.parentNode === chips ? document.activeElement.dataset.name : null;
    chips.replaceChildren.apply(chips, all.map(function (a) {
      var b = el('button', 'office-chip'), dot = el('i');
      b.type = 'button';
      b.dataset.name = a.name;
      b.setAttribute('aria-pressed', String(a.name === selected));
      dot.style.background = a.color;
      b.append(dot, el('span', 'office-chip-name', a.name), el('span', 'office-chip-state', mode(a)));
      b.lastChild.dataset.state = mode(a);
      b.addEventListener('click', function () { pick(a.name); });
      return b;
    }));
    if (focused) chips.querySelectorAll('button').forEach(function (b) { if (b.dataset.name === focused) b.focus({ preventScroll: true }); });
    if (all.length < 2) chips.append(el('span', 'office-empty', all.length ? 'Create an agent and watch it walk in.' : 'No agents yet. Create one and watch it walk in.'));
  }
  function renderCard() {
    var p = selected && people.get(selected);
    card.hidden = !p;
    if (!p) { card.dataset.key = ''; return; }
    var a = p.data, m = mode(a), key = JSON.stringify([a.name, m, a.tokens, a.task, a.model]);
    if (card.dataset.key === key) return;
    var focused = card.contains(document.activeElement);
    card.dataset.key = key;
    var state = el('span', 'office-state', m), open = el('button', 'btn btn-primary', m === 'waiting' ? 'Answer in chat' : 'Open chat');
    state.dataset.state = m;
    open.type = 'button';
    open.addEventListener('click', function () { pick(null); panel.open = false; window.crewtopOffice.select(a.boss ? null : a.name); });
    card.replaceChildren(el('strong', '', a.name), state, el('span', 'office-meta', [a.backend, a.model].filter(Boolean).join(' · ')),
      el('span', 'office-meta', Number(a.tokens || 0).toLocaleString('en-US') + ' tokens'), el('p', 'office-task', a.task || 'No task yet.'), open);
    if (focused) open.focus();
  }

  function hitAt(e) {
    var box = cv.getBoundingClientRect(), k = cv.width / box.width, sx = (e.clientX - box.left) * k, sy = (e.clientY - box.top) * k;
    var x = (sx - view.x) / view.s, y = (sy - view.y) / view.s;
    var hit = hits.slice().reverse().find(function (h) {
      return (x >= h.x && x <= h.x + h.w && y >= h.y && y <= h.y + h.h) || (h.tag && sx >= h.tag.x && sx <= h.tag.x + h.tag.w && sy >= h.tag.y && sy <= h.tag.y + h.tag.h);
    });
    return hit ? hit.name : null;
  }
  cv.addEventListener('click', function (e) { var name = hitAt(e); if (name !== selected) pick(name); });
  cv.addEventListener('mousemove', function (e) { hovered = hitAt(e); cv.style.cursor = hovered ? 'pointer' : ''; });
  cv.addEventListener('mouseleave', function () { hovered = null; });

  // ---- lifecycle: nothing runs while the office is closed or the tab is hidden -------------------------------------
  async function poll() {
    try {
      var res = await fetch('/api/agents', { credentials: 'same-origin' });
      if (res.ok) agents = await res.json();
    } catch (e) { /* offline: keep the last list */ }
    if (panel.open && Array.isArray(agents)) sync(agents);
  }
  function stop() { clearInterval(timer); clearInterval(poller); timer = poller = 0; }
  function start() {
    stop();
    if (!panel.open || document.hidden) return;
    poll().then(function () { size(); draw(); });
    poller = setInterval(poll, 1500);
    timer = setInterval(function () { tick++; step(1 / FPS); draw(); }, 1000 / FPS);
  }
  panel.addEventListener('toggle', start);
  document.addEventListener('visibilitychange', start);
  new ResizeObserver(function () { if (panel.open) { size(); draw(); } }).observe(stage);
})();
