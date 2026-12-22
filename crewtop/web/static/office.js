/* Agent office: an original isometric pixel-art room on #office-canvas. Agents walk to their desks when they work,
 * wander while idle and raise a hand when they need permission. Draws procedurally (no image files) and only while open. */
(function () {
  'use strict';
  var panel = document.getElementById('office-panel');
  var cv = document.getElementById('office-canvas');
  if (!panel || !cv) return;
  var ctx = cv.getContext('2d');
  var low = document.createElement('canvas'); // the room at 1x; scaled up without smoothing
  var g = low.getContext('2d');
  var card = document.getElementById('office-card');
  var chips = document.getElementById('office-chips');
  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)');

  var HW = 16, HH = 8, WALL = 58, FPS = 15, SPEED = 3.2; // half tile, wall height, frames/s, tiles/s
  var INK = '#1c1412';
  var HAIR = ['#2b2118', '#6b4423', '#d8a93a', '#a3432b', '#3a3a52', '#e9e0d2'];
  var SKIN = ['#f6d2b0', '#e8b48c', '#c98d63', '#8d5b3d'];
  var agents = [], people = new Map(), room = null, hits = [], selected = null;
  var timer = 0, poller = 0, tick = 0, view = { s: 1, x: 0, y: 0 };

  function hash(text) { var h = 0; for (var i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) >>> 0; return h; }
  function px(x, y, w, h, c) { g.fillStyle = c; g.fillRect(Math.round(x), Math.round(y), w, h); }
  function shade(hex, k) {
    var n = parseInt(String(hex).slice(1), 16);
    if (!/^#[0-9a-f]{6}$/i.test(hex)) return hex;
    var f = function (v) { return Math.max(0, Math.min(255, Math.round(v * k))); };
    return 'rgb(' + f(n >> 16) + ',' + f((n >> 8) & 255) + ',' + f(n & 255) + ')';
  }

  // Pixel-exact iso box: top diamond lifted by h, two side faces below it (h = 0 is a flat tile).
  function box(cx, cy, hw, hh, h, top, left, right) {
    for (var x = -hw; x < hw; x++) {
      var t = Math.max(1, Math.round(hh * (1 - Math.abs(x + 0.5) / hw)));
      px(cx + x, cy - t - h, 1, 2 * t, top);
      if (h > 0) px(cx + x, cy + t - h, 1, h, x < 0 ? left : right);
    }
  }

  function point(c, r) { return { x: room.ox + (c - r) * HW, y: room.oy + (c + r) * HH }; }

  // ---- room layout -------------------------------------------------------------------------------------------
  function makeRoom(workers) {
    var slots = Math.max(6, workers), dc = Math.max(3, Math.ceil(Math.sqrt(slots))), dr = Math.ceil(slots / dc);
    var C = 2 * dc + 4, R = 4 + 3 * dr + 1;
    var r = { C: C, R: R, dc: dc, slots: slots, ox: R * HW + 4, oy: WALL + HH + 4, blocked: new Set(), things: [],
      door: { c: 0, r: R - 2 }, boss: { c: Math.floor(C / 2) - 1, r: 1 }, desks: [] };
    r.W = (C + R) * HW + 8;
    r.H = WALL + (C + R) * HH + 16;
    function put(c, rr, kind) { r.things.push({ c: c, r: rr, kind: kind }); r.blocked.add(c + ',' + rr); }
    for (var i = 0; i < slots; i++) {
      var seat = { c: 2 + 2 * (i % dc), r: 4 + 3 * Math.floor(i / dc) };
      r.desks.push(seat);
      put(seat.c, seat.r + 1, 'desk');
    }
    put(r.boss.c, r.boss.r + 1, 'boss');
    put(0, 0, 'plant'); put(C - 1, 0, 'plant'); put(0, R - 1, 'plant');
    put(C - 4, 0, 'coffee'); put(C - 3, 0, 'cooler'); put(1, 0, 'shelf'); put(2, 0, 'shelf');
    put(C - 1, 3, 'sofa'); put(C - 1, 4, 'sofa'); put(C - 1, 5, 'sofa'); put(C - 2, 4, 'table');
    r.spots = [[C - 4, 1], [C - 3, 1], [C - 2, 2], [C - 2, 3], [C - 2, 5], [C - 1, 7], [C - 2, 7], [2, 1], [1, 2],
      [1, R - 1], [3, R - 1], [5, R - 1], [7, R - 1], [C - 3, R - 1], [C - 1, R - 2], [1, 5]]
      .filter(function (s) { return s[0] >= 0 && s[0] < C && s[1] < R && !r.blocked.has(s[0] + ',' + s[1]); });
    return r;
  }

  function path(from, to) { // breadth-first over free tiles; the destination itself may be a seat
    var start = from.c + ',' + from.r, goal = to.c + ',' + to.r;
    if (start === goal) return [];
    var seen = new Map([[start, null]]), queue = [from];
    while (queue.length) {
      var at = queue.shift();
      var next = [[1, 0], [-1, 0], [0, 1], [0, -1]];
      for (var i = 0; i < 4; i++) {
        var c = at.c + next[i][0], r = at.r + next[i][1], k = c + ',' + r;
        if (c < 0 || r < 0 || c >= room.C || r >= room.R || seen.has(k) || (room.blocked.has(k) && k !== goal)) continue;
        seen.set(k, at);
        if (k === goal) {
          var out = [{ c: c, r: r }];
          for (var p = at; p && (p.c + ',' + p.r) !== start; p = seen.get(p.c + ',' + p.r)) out.unshift(p);
          return out;
        }
        queue.push({ c: c, r: r });
      }
    }
    return [to];
  }

  // ---- people ------------------------------------------------------------------------------------------------
  function mode(a) {
    if (a.limit_paused) return 'paused';
    var s = String(a.status || '').toLowerCase();
    return s === 'working' || s === 'running' ? 'working' : s === 'waiting' ? 'waiting' : s === 'error' ? 'error' : 'idle';
  }
  function say(p, text, seconds) { p.bubble = String(text).replace(/\s+/g, ' ').slice(0, 42); p.until = tick + seconds * FPS; }
  function send(p, dest) {
    p.dest = dest;
    var from = { c: Math.round(p.c), r: Math.round(p.r) };
    p.path = path(from, dest);
    if (reduced.matches) { p.c = dest.c; p.r = dest.r; p.path = []; }
  }
  function taken(spot) {
    var hit = false;
    people.forEach(function (p) { if (p.dest && p.dest.c === spot[0] && p.dest.r === spot[1]) hit = true; });
    return hit;
  }
  function loiter(p) {
    var free = room.spots.filter(function (s) { return !taken(s); });
    var s = free.length ? free[Math.floor(Math.random() * free.length)] : room.spots[0];
    send(p, { c: s[0], r: s[1] });
    p.next = tick + (6 + Math.random() * 10) * FPS;
  }

  function sync(list) {
    var boss = window.crewtopOffice && window.crewtopOffice.manager();
    var all = (boss ? [Object.assign({}, boss, { name: 'manager', color: '#e08a5f', boss: true })] : []).concat(list);
    var workers = all.filter(function (a) { return !a.boss; });
    var first = !room;
    if (!room || Math.max(6, workers.length) !== room.slots) {
      room = makeRoom(workers.length);
      people.forEach(function (p) { p.dest = null; p.path = []; p.mode = null; });
      size();
    }
    var names = new Set(), desk = 0;
    all.forEach(function (a) {
      names.add(a.name);
      var p = people.get(a.name);
      if (!p) {
        var at = first ? null : room.door;
        p = { c: at ? at.c : 0, r: at ? at.r : 0, path: [], look: hash(a.name), born: !at };
        people.set(a.name, p);
        if (!first) say(p, 'Hi, ' + a.name + ' here!', 4);
      }
      var was = p.mode;
      p.data = a;
      p.seat = a.boss ? room.boss : room.desks[desk++];
      p.mode = mode(a);
      p.leaving = false;
      if (p.mode !== was) {
        if (p.mode === 'idle') { loiter(p); if (was === 'working') say(p, 'Done!', 4); }
        else send(p, p.seat);
        if (p.mode === 'working' && a.task) say(p, a.task, 6);
        if (p.born) { p.born = false; p.c = p.dest.c; p.r = p.dest.r; p.path = []; }
      }
    });
    people.forEach(function (p, name) {
      if (!names.has(name) && !p.leaving) { p.leaving = true; p.mode = 'idle'; say(p, 'Bye!', 3); send(p, room.door); }
    });
    renderChips(all);
    renderCard();
  }

  function step(dt) {
    people.forEach(function (p, name) {
      var left = SPEED * dt;
      while (p.path.length && left > 0) {
        var n = p.path[0], dc = n.c - p.c, dr = n.r - p.r, d = Math.abs(dc) + Math.abs(dr);
        if (d > 0.001) { p.flip = dc - dr < 0; p.back = dc + dr < 0; }
        if (d <= left) { p.c = n.c; p.r = n.r; left -= d; p.path.shift(); }
        else { p.c += dc / d * left; p.r += dr / d * left; left = 0; }
      }
      if (p.path.length) return;
      p.back = false;
      if (p.leaving) people.delete(name);
      else if (p.mode === 'idle' && tick > p.next && !reduced.matches) loiter(p);
    });
  }

  // ---- drawing -----------------------------------------------------------------------------------------------
  function wallColumn(side, i, y0, h, color) { // i = pixels from the back corner along the left (-1) or right (+1) wall
    var x = room.ox + (side < 0 ? -i - 1 : i), base = room.oy - HH + Math.floor((i + 1) / 2);
    px(x, base - y0 - h, 1, h, color);
  }
  function wall(side, length) {
    var main = side < 0 ? '#8c5f48' : '#a87256', trim = side < 0 ? '#5d3d2f' : '#6f4a37';
    for (var i = 0; i < length; i++) {
      wallColumn(side, i, 0, WALL, main);
      wallColumn(side, i, 0, 5, trim);
      wallColumn(side, i, WALL - 4, 4, trim);
      if (i % 24 === 0) wallColumn(side, i, 5, WALL - 9, shade(side < 0 ? '#8c5f48' : '#a87256', 0.93));
    }
  }
  function panelOnWall(side, from, width, y0, h, color, frame) {
    for (var i = from; i < from + width; i++) {
      var edge = i < from + 2 || i >= from + width - 2;
      wallColumn(side, i, y0 - 2, h + 4, frame);
      if (!edge) wallColumn(side, i, y0, h, typeof color === 'function' ? color(i - from) : color);
    }
  }
  function windowPane(side, from) {
    var hour = new Date().getHours(), night = hour < 7 || hour >= 19, sky = night ? '#22305a' : '#9fd8f0';
    panelOnWall(side, from, 30, 20, 24, sky, '#f3e3c8');
    for (var i = 2; i < 28; i++) {
      var h = 4 + (hash('b' + side + from + Math.floor(i / 5)) % 9);
      wallColumn(side, from + i, 20, h, night ? '#141c38' : '#6f9bb5');
      if (night && i % 5 === 2 && h > 6) wallColumn(side, from + i, 23, 2, '#ffd773');
    }
    wallColumn(side, from + 15, 20, 24, '#f3e3c8');
    if (night) wallColumn(side, from + 22, 39, 2, '#fff6cf');
  }

  function walls() {
    var left = room.R * HW, right = room.C * HW;
    wall(-1, left);
    wall(1, right);
    for (var i = 40; i + 40 < right - 70; i += 62) windowPane(1, i);
    for (var j = 30; j + 40 < left - 60; j += 70) windowPane(-1, j);
    var d = (room.door.r) * HW + 2; // door on the left wall
    panelOnWall(-1, d - 6, 26, 0, 40, '#4a3026', '#2d1d17');
    wallColumn(-1, d + 14, 18, 3, '#e8c270');
    var s = right - 56; // team poster: the crowned manager and two helpers
    panelOnWall(1, s, 40, 18, 28, '#241a17', '#e08a5f');
    [[10, '#8aa8ff'], [20, '#e08a5f'], [30, '#7fd08f']].forEach(function (b, n) {
      for (var k = -3; k <= 3; k++) wallColumn(1, s + b[0] + k, 24, n === 1 ? 11 : 8, b[1]);
      wallColumn(1, s + b[0] - 1, 28, 2, INK); wallColumn(1, s + b[0] + 2, 28, 2, INK);
    });
    [-3, 0, 3].forEach(function (k) { wallColumn(1, s + 20 + k, 36, 3, '#ffd34d'); wallColumn(1, s + 21 + k, 35, 2, '#ffd34d'); });
  }

  function floor() {
    for (var r = 0; r < room.R; r++) for (var c = 0; c < room.C; c++) {
      var p = point(c, r), lounge = c >= room.C - 3 && r >= 2 && r <= 6;
      var color = lounge ? ((c + r) % 2 ? '#7a4a52' : '#84525b') : ((c + r) % 2 ? '#c99a6b' : '#c08f60');
      if (Math.abs(c - room.boss.c) <= 1 && r <= 2) color = (c + r) % 2 ? '#a8463c' : '#b24d42';
      box(p.x, p.y, HW, HH, 0, color);
    }
    for (var i = 0; i < room.R; i++) { var a = point(-0.5, i); box(a.x - HW / 2, a.y + HH / 2 + 4, 8, 4, 0, '#4a3026'); }
    for (var j = 0; j < room.C; j++) { var b = point(j, room.R - 0.5); box(b.x + 0, b.y + 3, 8, 4, 3, '#8a6248', '#4a3026', '#5d3d2f'); }
    var door = point(0, room.door.r);
    box(door.x, door.y, 10, 5, 0, '#6f7a4a');
  }

  var still = null, stillKey = ''; // walls and floor only change with the room size or at dawn and dusk
  function backdrop() {
    var key = [room.W, room.H, new Date().getHours()].join();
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

  function thing(t) {
    var p = point(t.c, t.r), x = p.x, y = p.y;
    if (t.kind === 'desk' || t.kind === 'boss') {
      var boss = t.kind === 'boss', hw = boss ? 16 : 14;
      box(x, y + 1, 2, 1, 9, INK, INK, INK);
      box(x, y - 8, hw, hw / 2, 3, boss ? '#8a4b32' : '#e6c08e', boss ? '#5e3122' : '#a9804f', boss ? '#713c28' : '#bf935e');
      px(x - hw + 2, y - 7, 2, 8, INK); px(x + hw - 4, y - 7, 2, 8, INK); px(x - 1, y - 2, 2, 9, INK);
      var seat = owner(t.c, t.r - 1), on = seat && seat.mode === 'working' && !seat.path.length;
      px(x - 9, y - 24, 16, 11, INK); px(x - 8, y - 23, 14, 9, on ? '#3a4b66' : '#35302e');
      px(x - 3, y - 20, 4, 3, on ? seat.data.color : '#5c5350'); px(x - 2, y - 13, 3, 2, INK); px(x - 4, y - 12, 7, 1, INK);
      if (on && tick % 8 < 4) px(x + 3, y - 22, 2, 1, '#bfe3ff');
      px(x + 8, y - 15, 3, 4, '#f4efe6'); px(x + 11, y - 14, 1, 2, '#f4efe6');
      if (boss) { px(x - 14, y - 17, 5, 6, '#ffd34d'); px(x - 14, y - 19, 1, 2, '#ffd34d'); px(x - 12, y - 20, 1, 3, '#ffd34d'); px(x - 10, y - 19, 1, 2, '#ffd34d'); }
    } else if (t.kind === 'plant') {
      box(x, y, 7, 4, 8, '#c4673f', '#8f4527', '#a9552f');
      [[0, -22, 9], [-6, -17, 7], [6, -16, 7], [-2, -29, 7], [3, -25, 6]].forEach(function (l, i) {
        px(x + l[0] - 3, y + l[1], l[2], 8, i % 2 ? '#4f8a4b' : '#63a35a'); px(x + l[0] - 1, y + l[1] - 2, 3, 2, '#7cbd6b');
      });
    } else if (t.kind === 'coffee') {
      box(x, y, 12, 6, 14, '#8b6a55', '#5d4436', '#6f5242');
      px(x - 7, y - 33, 13, 17, INK); px(x - 6, y - 32, 11, 15, '#c9ccd6'); px(x - 4, y - 25, 7, 6, '#2b2b33');
      px(x - 2, y - 30, 2, 2, tick % 20 < 10 ? '#ff6b57' : '#8a2f24'); px(x - 1, y - 22, 3, 3, '#f4efe6');
    } else if (t.kind === 'cooler') {
      box(x, y, 7, 4, 17, '#e8edf2', '#aeb8c4', '#c6cfd9');
      px(x - 5, y - 33, 10, 13, '#6ab7e8'); px(x - 4, y - 32, 2, 10, '#bfe3ff'); px(x - 3, y - 35, 6, 2, '#4a90c2');
      px(x + 2, y - 11, 2, 2, '#e0584a');
    } else if (t.kind === 'shelf') {
      box(x, y, 14, 7, 34, '#8a5b3c', '#5c3a26', '#714830');
      for (var row = 0; row < 3; row++) for (var b = 0; b < 5; b++) {
        var h = 6 + (hash('s' + t.c + row + b) % 3);
        px(x - 12 + b * 2.4, y - 25 + row * 10 - h + 3 - Math.floor((12 - b * 2.4) / 3), 2, h,
          ['#d9694c', '#e0b04a', '#5f93b8', '#76a861', '#b07fb8'][(row + b + t.c) % 5]);
      }
    } else if (t.kind === 'sofa') {
      box(x, y, 14, 7, 8, '#4f8c8a', '#32605f', '#3f7472');
      box(x + 7, y - 4, 7, 4, 17, '#5fa19e', '#32605f', '#3f7472');
    } else if (t.kind === 'table') {
      box(x, y, 2, 1, 7, INK, INK, INK); box(x, y - 7, 11, 6, 2, '#e6c08e', '#a9804f', '#bf935e');
      px(x - 3, y - 13, 6, 3, '#f4efe6'); px(x + 3, y - 11, 4, 2, '#d9694c');
    }
  }

  function owner(c, r) {
    var found = null;
    people.forEach(function (p) { if (p.seat && p.seat.c === c && p.seat.r === r && !p.leaving) found = p; });
    return found;
  }

  function chair(p) {
    var at = point(p.c, p.r);
    box(at.x, at.y + 1, 2, 1, 6, INK, INK, INK);
    box(at.x, at.y - 5, 9, 5, 2, '#5a5470', '#3b3650', '#484260');
    px(at.x - 7, at.y - 24, 14, 17, INK); px(at.x - 6, at.y - 23, 12, 15, '#5a5470');
  }

  // Big-headed little worker with a dark outline; y is the floor point under the feet.
  function person(p) {
    var at = point(p.c, p.r), walking = p.path.length > 0, atSeat = !walking && p.seat && p.c === p.seat.c && p.r === p.seat.r;
    var sit = atSeat && (p.mode === 'working' || p.mode === 'error' || p.mode === 'paused');
    var shirt = p.data.color || '#89b4fa', skin = SKIN[p.look % SKIN.length], hair = HAIR[(p.look >> 3) % HAIR.length];
    var style = (p.look >> 6) % 3, step = walking && !reduced.matches ? Math.floor(tick / 2) % 4 : 0;
    var x = Math.round(at.x), y = Math.round(at.y) - (sit ? 3 : 0) - (step % 2), d = p.flip ? -1 : 1;
    function r(dx, dy, w, h, c) { px(d > 0 ? x + dx : x - dx - w, y + dy, w, h, c); }
    g.fillStyle = 'rgba(30,18,12,.28)'; g.fillRect(x - 7, Math.round(at.y) - 1, 14, 3);
    if (!sit) {
      var a = step === 1 ? -2 : 0, b = step === 3 ? -2 : 0;
      r(-5, -9 + a, 5, 9, INK); r(0, -9 + b, 5, 9, INK);
      r(-4, -8 + a, 3, 6, '#3d4463'); r(1, -8 + b, 3, 6, '#333a57');
      r(-4, -2 + a, 4, 2, '#efe8dc'); r(1, -2 + b, 4, 2, '#efe8dc');
    }
    var top = sit ? -21 : -19; // torso
    r(-7, top, 14, 12, INK); r(-6, top + 1, 12, 10, shirt); r(2, top + 1, 4, 10, shade(shirt, 0.82));
    var swing = walking ? (step === 1 ? 1 : step === 3 ? -1 : 0) : 0, type = sit && p.mode === 'working' && !reduced.matches ? tick % 2 : 0;
    var wave = p.mode === 'waiting' && atSeat;
    r(-9, top + 1 + swing, 3, 8, INK); r(-8, top + 2 + swing, 1, 5, shade(shirt, 0.9)); r(-8, top + 7 + swing - type, 1, 2, skin);
    if (wave) {
      var up = reduced.matches ? 0 : Math.floor(tick / 4) % 2;
      r(6, top - 8 - up, 3, 11, INK); r(7, top - 6 - up, 1, 8, shade(shirt, 0.9)); r(6, top - 10 - up, 3, 3, skin);
    } else { r(6, top + 1 - swing, 3, 8, INK); r(7, top + 2 - swing, 1, 5, shade(shirt, 0.9)); r(7, top + 7 - swing - (1 - type) * (sit ? 1 : 0), 1, 2, skin); }
    var h = top - 14; // head
    r(-7, h, 15, 15, INK); r(-6, h + 1, 13, 13, skin);
    if (p.back) r(-6, h + 1, 13, 11, hair);
    else {
      r(-1, h + 7, 2, 3, INK); r(4, h + 7, 2, 3, INK); r(1, h + 11, 3, 1, p.mode === 'error' ? '#8a2f24' : '#a5634c');
      r(-3, h + 10, 2, 1, 'rgba(230,110,100,.55)');
    }
    r(-7, h, 15, 5, hair); r(-7, h + 4, 3, style === 1 ? 10 : 5, hair); r(-6, h - 1, 13, 1, INK);
    if (style === 2) { r(-3, h - 4, 8, 3, hair); r(-3, h - 5, 8, 1, INK); }
    if (style === 1) r(6, h + 4, 2, 4, hair);
    if (p.data.boss) { r(-4, h - 5, 10, 4, '#ffd34d'); r(-4, h - 8, 2, 3, '#ffd34d'); r(0, h - 9, 2, 4, '#ffd34d'); r(4, h - 8, 2, 3, '#ffd34d'); }
    if (p.mode === 'error') { r(-5, h - 9, 11, 4, '#6d6470'); r(-2, h - 11, 6, 3, '#6d6470'); if (tick % 6 < 3) r(0, h - 5, 2, 3, '#ffd34d'); }
    hits.push({ name: p.data.name, x: x - 10, y: y + h - 2, w: 20, h: -h + 4, head: { x: x, y: y + h } });
  }

  function rounded(x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }

  function overlay() { // names and speech bubbles are drawn at screen resolution so they stay readable
    var k = window.devicePixelRatio || 1;
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    var placed = [];
    hits.slice().sort(function (a, b) { return a.head.y - b.head.y; }).forEach(function (hit) {
      var p = people.get(hit.name);
      if (!p) return;
      var x = view.x + hit.head.x * view.s, y = view.y + (hit.head.y + (p.data.boss ? -10 : -3)) * view.s - 8 * k;
      var mark = p.mode === 'waiting' ? '✋ ' : p.mode === 'error' ? '⚠ ' : p.mode === 'paused' ? '⏸ ' : p.mode === 'working' ? '● ' : '';
      ctx.font = '600 ' + 11 * k + 'px system-ui, sans-serif';
      var text = mark + hit.name, w = ctx.measureText(text).width + 12 * k;
      ctx.fillStyle = hit.name === selected ? '#e08a5f' : 'rgba(23,18,15,.82)';
      rounded(x - w / 2, y - 8 * k, w, 16 * k, 8 * k); ctx.fill();
      ctx.fillStyle = hit.name === selected ? '#17120f' : p.mode === 'waiting' ? '#f2c14e' : p.mode === 'error' ? '#ef6b6b' : p.mode === 'working' ? '#6fcf97' : '#f3e9e1';
      ctx.fillText(text, x, y + 0.5 * k);
      var words = p.mode === 'waiting' ? 'Can I get permission?' : tick < p.until ? p.bubble : '';
      if (!words) return;
      ctx.font = 12 * k + 'px system-ui, sans-serif';
      var bw = ctx.measureText(words).width + 18 * k, bh = 24 * k, by = y - 24 * k;
      var bx = Math.max(4, Math.min(cv.width - bw - 4, x - bw / 2));
      placed.forEach(function (o) { if (bx < o.x + o.w && bx + bw > o.x && by - bh / 2 < o.y + bh / 2 && by + bh / 2 > o.y - bh / 2) by = o.y - bh - 3 * k; });
      by = Math.max(bh / 2 + 2, by);
      placed.push({ x: bx, y: by, w: bw });
      ctx.fillStyle = '#fffdf8'; ctx.strokeStyle = INK; ctx.lineWidth = 2 * k;
      rounded(bx, by - bh / 2, bw, bh, 7 * k); ctx.fill(); ctx.stroke();
      ctx.fillStyle = '#fffdf8'; ctx.beginPath(); ctx.moveTo(x - 4 * k, by + bh / 2 - k); ctx.lineTo(x, by + bh / 2 + 5 * k); ctx.lineTo(x + 4 * k, by + bh / 2 - k); ctx.fill();
      ctx.fillStyle = INK; ctx.fillText(words, bx + bw / 2, by + 0.5 * k);
    });
  }

  function draw() {
    if (!room || !cv.width) return;
    hits = [];
    g.clearRect(0, 0, low.width, low.height);
    g.drawImage(backdrop(), 0, 0);
    var items = room.things.map(function (t) { return { d: t.c + t.r, f: function () { thing(t); } }; });
    room.desks.concat([room.boss]).forEach(function (s) { items.push({ d: s.c + s.r - 0.2, f: function () { chair(s); } }); });
    people.forEach(function (p) { items.push({ d: p.c + p.r + 0.05, f: function () { person(p); } }); });
    items.sort(function (a, b) { return a.d - b.d; }).forEach(function (it) { it.f(); });
    ctx.clearRect(0, 0, cv.width, cv.height);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(low, view.x, view.y, low.width * view.s, low.height * view.s);
    overlay();
  }

  function size() {
    cv.style.width = '';
    if (!room || !cv.clientWidth || !cv.clientHeight) return;
    var k = window.devicePixelRatio || 1;
    low.width = room.W; low.height = room.H;
    cv.width = Math.round(cv.clientWidth * k); cv.height = Math.round(cv.clientHeight * k);
    var s = Math.min(cv.width / room.W, cv.height / room.H);
    if (s >= 1.5) s = Math.floor(s * 2) / 2; // half steps keep the pixels even
    // on a narrow screen the room would be tiny: keep it legible and let the stage scroll sideways
    var min = 1.4 * k;
    if (s < min) {
      s = Math.min(min, cv.height / room.H);
      cv.style.width = Math.ceil(room.W * s / k) + 'px';
      cv.width = Math.round(room.W * s);
      cv.parentNode.scrollLeft = (cv.width / k - cv.parentNode.clientWidth) / 2;
    }
    view = { s: s, x: Math.round((cv.width - room.W * s) / 2), y: Math.round((cv.height - room.H * s) / 2) };
  }

  // ---- details card and keyboard list (text only: agent names and tasks are untrusted) --------------------------
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function pick(name) { selected = selected === name ? null : name; renderCard(); draw(); }
  function renderChips(all) {
    var key = all.map(function (a) { return a.name + ':' + mode(a); }).join('|');
    if (chips.dataset.key === key) return;
    chips.dataset.key = key;
    chips.replaceChildren.apply(chips, all.map(function (a) {
      var b = el('button', 'office-chip', a.name + ' · ' + mode(a));
      b.type = 'button';
      b.style.borderColor = a.color;
      b.addEventListener('click', function () { pick(a.name); });
      return b;
    }));
    if (!all.length) chips.append(el('span', 'office-empty', 'No agents yet. Create one and watch it walk in.'));
  }
  function renderCard() {
    var p = selected && people.get(selected);
    card.hidden = !p;
    if (!p) return;
    var a = p.data, key = [a.name, a.status, a.tokens, a.task, a.model].join('|');
    if (card.dataset.key === key) return;
    card.dataset.key = key;
    var open = el('button', 'btn btn-primary', 'Open chat');
    open.type = 'button';
    open.addEventListener('click', function () { panel.open = false; selected = null; renderCard(); window.crewtopOffice.select(a.boss ? null : a.name); });
    card.replaceChildren(el('strong', '', a.name), el('span', 'office-meta', [a.backend, a.model, mode(a)].filter(Boolean).join(' · ')),
      el('span', 'office-meta', Number(a.tokens || 0).toLocaleString('en-US') + ' tokens'), el('p', 'office-task', a.task || ''), open);
  }

  cv.addEventListener('click', function (e) {
    var box2 = cv.getBoundingClientRect(), k = cv.width / box2.width;
    var x = ((e.clientX - box2.left) * k - view.x) / view.s, y = ((e.clientY - box2.top) * k - view.y) / view.s;
    var hit = hits.slice().reverse().find(function (h) { return x >= h.x && x <= h.x + h.w && y >= h.y && y <= h.y + h.h; });
    selected = hit ? hit.name : null;
    renderCard();
    draw();
  });

  // ---- lifecycle: nothing runs while the office is closed or the tab is hidden ---------------------------------
  async function poll() {
    try {
      var res = await fetch('/api/agents', { credentials: 'same-origin' });
      if (res.ok) agents = await res.json();
    } catch (e) { /* offline: keep the last list */ }
    if (panel.open) sync(agents);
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
  new ResizeObserver(function () { if (panel.open) { size(); draw(); } }).observe(document.getElementById('office-stage'));
})();
