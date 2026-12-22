/* Agent office: an isometric pixel-art room on #office-canvas; the pictures come from office-art.js.
 * Agents sit at their desks while they work, raise a hand when they need permission and take a break while idle.
 * Nothing runs while the panel is closed or the tab is hidden.
 *
 * Coordinates: c grows to the lower right, r to the lower left; one tile is 64x32 px. */
(function () {
  'use strict';
  var panel = document.getElementById('office-panel');
  var cv = document.getElementById('office-canvas');
  var art = window.crewtopArt;
  if (!panel || !cv || !art) return;
  var ctx = cv.getContext('2d');
  var low = document.createElement('canvas'), g = low.getContext('2d'); // the room at 1x
  var big = document.createElement('canvas'), bg = big.getContext('2d'); // the same in whole steps, see draw()
  var stage = document.getElementById('office-stage');
  var card = document.getElementById('office-card');
  var chips = document.getElementById('office-chips');
  var zoomOut = document.getElementById('office-zoom-out'), zoomAll = document.getElementById('office-zoom-fit');
  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)');

  var HW = art.HW, HH = art.HH, FPS = 12, SPEED = 3; // half a tile, frames/s, tiles/s
  var INK = '#17100e';
  var STATUS = { working: '#6fcf97', waiting: '#f2c14e', error: '#ef6b6b', paused: '#b9a89c', idle: '#f3e9e1' };
  var MARK = { working: '● ', waiting: '✋ ', error: '⚠ ', paused: '⏸ ', idle: '' };
  var agents = [], people = new Map(), planes = [], room = null, hits = [], selected = null, hovered = null;
  var timer = 0, poller = 0, tick = 0, view = { s: 1, n: 1, x: 0, y: 0 }, cat = null;

  function hash(text) { var h = 7; for (var i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) >>> 0; return (h ^ (h >>> 13)) >>> 0; }
  function point(c, r) { return { x: room.ox + (c - r) * HW, y: room.oy + (c + r) * HH }; }
  function put(pic, x, y) { g.drawImage(pic.canvas, Math.round(x) - pic.ax, Math.round(y) - pic.ay); }

  // ---- room layout ---------------------------------------------------------------------------------------------
  // The floor plan: a cubicle for every worker, the manager's own office in the back corner, and to the right of the
  // cubicles a library, a cafe, an arcade, a lounge and a table tennis corner.
  function makeRoom(workers) {
    var slots = Math.max(6, workers), dc = 3, i, x, y;
    for (i = 3; i <= 8; i++) if (3 * i + 4 * Math.ceil(slots / i) < 3 * dc + 4 * Math.ceil(slots / dc)) dc = i;
    var dr = Math.max(2, Math.ceil(slots / dc)), K = 3 * dc + 2, C = K + 6, R = 5 + 4 * dr; // K = first column of the free time side
    slots = dc * dr;
    var r = { C: C, R: R, crew: Math.max(6, workers), ox: R * HW + art.CAP + 2, oy: art.WALL + art.CAP + HH + 3, things: [], desks: [], spots: [],
      blocked: new Set(), walls: new Set(), front: new Map(), door: { c: 0, r: R - 2 }, boss: { c: 2, r: 1, flip: true } };
    r.W = (C + R) * HW + 2 * art.CAP + 4;
    r.H = art.WALL + art.CAP + (C + R) * HH + 18;
    function add(c, rr, kind, n, more) { r.things.push(Object.assign({ c: c, r: rr, kind: kind, n: n || 0 }, more)); }
    function solid(c, rr, kind, n, more) { add(c, rr, kind, n, more); r.blocked.add(c + ',' + rr); }
    function edge(c, rr, side, kind, n, more) { // a wall on the upper left (side c) or upper right (side r) edge of a tile
      if (side === 'c') add(c - 0.5, rr, kind, 10 + n, more); else add(c, rr - 0.5, kind, n, more);
      var a = c + ',' + rr, b = side === 'c' ? c - 1 + ',' + rr : c + ',' + (rr - 1);
      r.walls.add(a + '|' + b); r.walls.add(b + '|' + a);
    }
    function seat(c, rr, act, right, open) { // sit facing the lower left, or the lower right with `right`
      r.spots.push({ c: c, r: rr, flip: !right, act: act });
      r.blocked.add(c + ',' + rr);
      if (!open) r.front.set(c + ',' + rr, right ? [1, 0] : [0, 1]);
    }
    function stand(c, rr, act, left, back) { r.spots.push({ c: c, r: rr, act: act, flip: !!left, back: !!back }); }

    // cubicles: 3x3 tiles each, open towards the aisle in front of them
    for (i = 0; i < slots; i++) {
      x = 1 + 3 * (i % dc); y = 5 + 4 * Math.floor(i / dc);
      var own = { seat: i };
      r.desks.push({ c: x + 1, r: y + 1, flip: true });
      add(x + 1, y + 1, 'podrug', 0, { seat: i, d: -99 });
      for (var k = 0; k < 3; k++) { edge(x + k, y, 'r', 'divider', k === 1 ? 1 + i % 4 : 0, own); edge(x, y + k, 'c', 'divider', k === 1 ? 1 + (i + 2) % 4 : 0, own); }
      solid(x + 1, y + 2, 'desk', i, own);
      solid(x + 2, y, 'own', i);
    }
    // the manager's office
    for (i = 0; i < 4; i++) { edge(i, 4, 'r', 'glass', i === 3 ? 1 : 0); if (i !== 2) edge(4, i, 'c', 'glass', i === 0 ? 1 : 0); }
    solid(2, 2, 'boss', 0); solid(1, 0, 'shelf', 1); solid(0, 0, 'plant', 0); solid(0, 3, 'trophies');
    // library
    solid(5, 0, 'shelf', 2); solid(6, 0, 'shelf', 3); solid(7, 0, 'shelf', 4);
    add(5, 2, 'armchair', 0); seat(5, 2, 'book'); solid(6, 2, 'side'); add(7, 2, 'armchair', 1); seat(7, 2, 'book');
    stand(6, 1, 'read', false, true);
    for (i = 9; i < K - 2; i++) solid(i, 0, i % 2 ? 'plant' : 'shelf', i);
    // cafe
    solid(K - 2, 0, 'coffee'); solid(K - 1, 0, 'counter'); solid(K, 0, 'sink'); solid(K + 1, 0, 'fridge'); solid(K + 2, 0, 'cooler');
    stand(K - 2, 1, 'coffee', false, true); stand(K, 1, 'stand', false, true); stand(K + 2, 1, 'coffee', false, true);
    [K - 1, K + 2].forEach(function (c, n) { solid(c, 3, 'cafe', n); add(c - 1, 3, 'stool'); seat(c - 1, 3, 'cafe', true, true); add(c, 2, 'stool'); seat(c, 2, 'cafe', false, true); });
    // arcade
    solid(K + 3, 0, 'plant', 1); solid(K + 4, 0, 'arcade', 0); solid(K + 5, 0, 'arcade', 1);
    stand(K + 4, 1, 'arcade', false, true); stand(K + 5, 1, 'arcade', false, true);
    // lounge
    for (i = 0; i < 3; i++) { add(K + 1 + i, 5, 'sofa', i); seat(K + 1 + i, 5, 'sit'); }
    solid(K + 4, 5, 'plant', 0); solid(K + 5, 5, 'lamp'); solid(K + 2, 7, 'table');
    add(K, 7, 'armchair', 2, { flip: true }); seat(K, 7, 'sit', true);
    add(K + 4, 7, 'bean', 0); seat(K + 4, 7, 'nap'); add(K + 5, 8, 'bean', 1); seat(K + 5, 8, 'nap');
    // table tennis
    for (i = 0; i < 3; i++) { add(K + 1 + i, 10.5, 'pong', i, { d: K + 1 + i + 11 }); r.blocked.add(K + 1 + i + ',10'); r.blocked.add(K + 1 + i + ',11'); }
    stand(K, 11, 'pong'); stand(K + 4, 10, 'pong', true, true);
    r.bed = { c: K + 5, r: 12 };
    add(r.bed.c, r.bed.r, 'bed');
    for (i = 14; i < R; i += 2) { solid(K + 5, i, 'plant', i / 2); if (i % 4 === 2) { add(K + 2, i, 'armchair', i % 3); seat(K + 2, i, 'book'); } }
    // planters keep the cubicles and the free time side apart
    for (i = 0; i < dr; i++) { solid(K - 1, 6 + 4 * i, 'planter', i); solid(K - 1, 7 + 4 * i, 'planter', i + 1); }
    // along the left wall
    solid(0, 4, 'rack'); solid(0, 8, 'tank'); solid(0, 9, 'crates'); stand(1, 8, 'stand', true, true);
    stand(K - 1, 4, 'stand', true); stand(K, 9, 'stand'); stand(5, 8, 'stand'); stand(8, R - 1, 'stand', true);

    r.zones = [[0, 0, 4, 4, 'dark'], [5, 0.9, 8, 3.9, 'green'], [K - 2, 0, K + 3, 4, 'check'], [K + 3, 0, C, 4, 'arcade'], [K + 0.1, 4.9, C - 0.1, 8.9, 'red'], [K, 4, C, R, 'wood']];
    var windows = [[1, 74, 40, 56, 54], [1, (K - 2) * 32 + 14, 74, 68, 44], [-1, 290, 36, 56, 52]];
    for (i = 300; i + 90 < (K - 2) * 32; i += 110) windows.push([1, i, 60, 58, 54]);
    for (i = 386; i + 60 < (R - 2) * 32 - 6; i += 96) windows.push([-1, i, 48, 56, 52]);
    r.decor = { windows: windows, door: (R - 2) * 32 - 6, board: 164, poster: 22, clock: 262, signs: [[(K + 1) * 32 + 2, 99, 'CAFE', '#ff9a4d'], [(K + 4) * 32 + 4, 96, 'PLAY', '#6fe0ff']] };
    return r;
  }

  function path(from, to) { // breadth-first over free tiles; a seat may be the start or the end but never a shortcut
    var start = from.c + ',' + from.r, goal = to.c + ',' + to.r;
    if (start === goal) return [];
    var seen = new Map([[start, null]]), queue = [from], steps = [[1, 0], [-1, 0], [0, 1], [0, -1]];
    for (var head = 0; head < queue.length; head++) {
      var at = queue[head], here = at.c + ',' + at.r, out = room.front.get(here);
      for (var i = 0; i < 4; i++) {
        var dc = steps[i][0], dr = steps[i][1], c = at.c + dc, r = at.r + dr, k = c + ',' + r, into = room.front.get(k);
        if (c < 0 || r < 0 || c >= room.C || r >= room.R || seen.has(k) || (room.blocked.has(k) && k !== goal) || room.walls.has(here + '|' + k)) continue;
        if ((out && (dc !== out[0] || dr !== out[1])) || (into && (dc !== -into[0] || dr !== -into[1]))) continue; // sofas are used from the front
        seen.set(k, at);
        if (k === goal) {
          var way = [{ c: c, r: r }];
          for (var p = at; p && p.c + ',' + p.r !== start; p = seen.get(p.c + ',' + p.r)) way.unshift(p);
          return way;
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
    send(p, (p.dest !== p.seat && Math.random() < 0.15) || !free.length ? p.seat : free[Math.floor(Math.random() * free.length)]);
    p.next = tick + (9 + Math.random() * 14) * FPS;
  }

  function sync(list) {
    var boss = window.crewtopOffice && window.crewtopOffice.manager();
    var all = (boss ? [Object.assign({}, boss, { name: 'manager', color: '#e08a5f', boss: true })] : [])
      .concat(list.filter(function (a) { return !boss || String(a.name).toLowerCase() !== 'manager'; }));
    var workers = all.length - (boss ? 1 : 0), first = !room;
    if (!room || Math.max(6, workers) !== room.crew) { // a bigger or smaller crew gets a new room
      room = makeRoom(workers);
      people.forEach(function (p, name) { if (p.leaving) people.delete(name); p.fresh = true; });
      cat = { c: room.bed.c, r: room.bed.r, path: [], next: tick + 8 * FPS };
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
          var to = Math.random() < 0.4 ? { c: room.bed.c, r: room.bed.r } : { c: Math.floor(Math.random() * room.C), r: 2 + Math.floor(Math.random() * (room.R - 2)) };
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

  // ---- drawing ---------------------------------------------------------------------------------------------------
  var still = null, stillKey = '';
  function backdrop() { // walls and floor only change with the size of the room and the light outside
    var h = new Date().getHours(), light = h < 6 || h >= 20 ? 'night' : h < 8 || h >= 17 ? 'dusk' : 'day', key = [room.C, room.R, light].join();
    if (key !== stillKey) { still = art.room(room, light); stillKey = key; }
    return still.canvas;
  }
  function wallThings() {
    var notes = [], now = new Date();
    people.forEach(function (p) { if (!p.leaving) notes.push([p.mode === 'idle' ? 0 : p.mode === 'working' ? 1 : 2, p.data.color]); });
    var at = room.decor.board;
    put(art.notes(notes), room.ox - at, room.oy - HH + at / 2);
    at = room.decor.clock;
    put(art.clock(at, now.getHours(), now.getMinutes()), room.ox + at, room.oy - HH + Math.floor((at + 1) / 2) - 88);
  }
  function thing(t) {
    var p = point(t.c, t.r), color = '', seat = t.kind === 'boss' ? room.boss : room.desks[t.seat];
    if (seat) people.forEach(function (o) { // a cubicle wears its owner's colour; the screen is only on while they sit there
      if (o.seat === seat && !o.leaving && ((t.kind !== 'desk' && t.kind !== 'boss') || (!o.path.length && o.act === 'seat'))) color = o.data.color;
    });
    put(art.thing(t.kind, t.n, reduced.matches ? 0 : Math.floor(tick / 3), color, t.flip), p.x, p.y);
  }
  function person(p) {
    var at = point(p.c, p.r), walking = p.path.length > 0, anim = !reduced.matches, beat = function (n) { return anim ? Math.floor(tick / n) % 2 : 0; };
    var desk = p.act === 'seat' && !p.leaving && !walking, sit = desk || (!walking && /^(sit|nap|book|cafe)$/.test(p.act));
    var seat = desk ? 21 : p.act === 'nap' ? 10 : p.act === 'cafe' ? 25 : 18;
    var pose = {
      sit: sit, seat: sit ? seat : 0, back: !!p.back && !sit, flip: !!p.flip, step: walking && anim ? Math.floor(tick / 2) % 4 : 0,
      type: desk && p.mode === 'working' ? 1 + beat(2) : 0, wave: desk && p.mode === 'waiting' ? 1 + beat(4) : 0,
      cup: !walking && (p.act === 'coffee' || p.act === 'cafe'), book: !walking && p.act === 'book', bat: !walking && p.act === 'pong' ? 1 + beat(5) : 0, play: !walking && p.act === 'arcade' ? 1 + beat(3) : 0,
      shut: p.act === 'nap' && !walking || p.mode === 'paused' || (anim && (tick + p.look) % 60 < 2), sad: p.mode === 'error'
    };
    var x = at.x, y = at.y + (sit ? 1 : 0), drop = sit ? 30 - seat : 0, topOf = y - 104 + drop - (p.data.boss ? 6 : 0);
    put(art.avatar(p.look, p.data.color, !!p.data.boss, pose), x, y);
    if (p.mode === 'error' && !walking) { put(art.cloud(anim ? Math.floor(tick / 3) : 3), x, topOf - 10); topOf -= 32; }
    if (p.act === 'nap' && !walking && p.mode === 'idle') put(art.sleep(anim ? Math.floor(tick / 8) : 2), x + 14, topOf + 12);
    hits.push({ name: p.data.name, x: x - 18, y: topOf, w: 36, h: at.y - topOf + 4, head: { x: x, y: topOf } });
  }
  function drawBall() { // only while somebody stands at both ends of the table
    var ends = [];
    people.forEach(function (p) { if (p.act === 'pong' && !p.path.length) ends.push(point(p.c, p.r)); });
    if (ends.length < 2 || reduced.matches) return;
    ends.sort(function (a, b) { return a.x - b.x; });
    var t = tick / 9 % 2, u = t < 1 ? t : 2 - t;
    put(art.ball(), ends[0].x + 16 + (ends[1].x - ends[0].x - 32) * u, ends[0].y + (ends[1].y - ends[0].y) * u - 42 - Math.abs(Math.sin(u * Math.PI * 2)) * 16);
  }
  function drawCat() {
    var at = point(cat.c, cat.r), walk = cat.path.length > 0;
    put(art.cat(walk, reduced.matches ? 0 : Math.floor(tick / (walk ? 2 : 14)) % 2, !!cat.flip), at.x, at.y);
  }
  function drawPlanes() {
    planes.forEach(function (f) {
      var a = people.get(f.from), b = people.get(f.to);
      if (!a || !b) return;
      var from = point(a.c, a.r), to = point(b.c, b.r);
      put(art.plane(to.x < from.x), from.x + (to.x - from.x) * f.t, from.y + (to.y - from.y) * f.t - 70 - Math.sin(f.t * Math.PI) * 46);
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
      var still2 = !p.path.length, words = p.mode === 'waiting' && still2 ? 'Can I get permission?' : tick < p.until ? p.bubble
        : p.mode === 'working' && still2 ? '•••'.slice(0, reduced.matches ? 3 : Math.floor(tick / 5) % 3 + 1) : '';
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
    wallThings();
    var picked = selected && people.get(selected);
    if (picked) { var t = point(picked.c, picked.r); put(art.cursor(), t.x, t.y); }
    var items = room.things.map(function (th) { return { d: th.d === undefined ? th.c + th.r : th.d, f: function () { thing(th); } }; });
    room.desks.concat([room.boss]).forEach(function (s) {
      items.push({ d: s.c + s.r - 0.2, f: function () { thing({ c: s.c, r: s.r, kind: 'chair', n: s === room.boss ? 'boss' : 0 }); } });
    });
    people.forEach(function (p) { if (tick >= p.hold) items.push({ d: p.c + p.r + 0.05, f: function () { person(p); } }); });
    if (cat) items.push({ d: cat.c + cat.r + 0.04, f: drawCat });
    items.sort(function (a, b) { return a.d - b.d; }).forEach(function (it) { it.f(); });
    drawBall();
    drawPlanes();
    ctx.clearRect(0, 0, cv.width, cv.height);
    // Uneven pixels would ruin the art at 1.4x: go up in whole steps first, then smooth down to the real size.
    if (view.n > 1) { bg.imageSmoothingEnabled = false; bg.drawImage(low, 0, 0, big.width, big.height); }
    ctx.imageSmoothingEnabled = view.s < 2 && view.s !== 1;
    ctx.imageSmoothingQuality = view.s < 1 ? 'medium' : 'low'; // from 2x down to 1-2x plain bilinear is enough
    ctx.drawImage(view.n > 1 ? big : low, view.x, view.y, low.width * view.s, low.height * view.s);
    overlay();
  }

  // The camera: `zoom` 1 shows the whole room, camera.x,y is the room point in the middle of the stage.
  var camera = { zoom: 0, x: 0, y: 0 };
  function size() {
    if (!room || !stage.clientWidth || !stage.clientHeight) return;
    var k = window.devicePixelRatio || 1;
    if (low.width !== room.W || low.height !== room.H) { low.width = room.W; low.height = room.H; camera.zoom = 0; }
    var w = Math.round(stage.clientWidth * k), h = Math.round(stage.clientHeight * k);
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    var fit = Math.min(w / room.W, h / room.H);
    if (!camera.zoom) { camera.zoom = Math.max(1, 0.85 * k / fit); camera.x = room.W / 2; camera.y = room.H / 2; } // small screens start closer
    camera.zoom = Math.max(1, Math.min(Math.max(4 * k / fit, 1), camera.zoom));
    var s = fit * camera.zoom;
    if (Math.abs(s - Math.round(s)) < 0.06 && s >= Math.round(s)) s = Math.round(s);
    function place(size2, room2, at) { // keep the room on the stage
      var free = size2 - room2 * s;
      return Math.round(free >= 0 ? free / 2 : Math.max(free, Math.min(0, size2 / 2 - at * s)));
    }
    view = { s: s, n: s > 1 && s < 2 ? 2 : 1, x: place(w, room.W, camera.x), y: place(h, room.H, camera.y) };
    camera.x = (w / 2 - view.x) / s; camera.y = (h / 2 - view.y) / s;
    if (view.n > 1 && (big.width !== low.width * 2 || big.height !== low.height * 2)) { big.width = low.width * 2; big.height = low.height * 2; }
    zoomOut.disabled = zoomAll.disabled = camera.zoom <= 1.001;
  }
  function zoomBy(f, x, y) { // x,y = canvas point that stays where it is
    if (!room) return;
    var before = view.s;
    if (x === undefined) { x = cv.width / 2; y = cv.height / 2; }
    var rx = (x - view.x) / before, ry = (y - view.y) / before;
    camera.zoom = Math.max(1, camera.zoom * f);
    size();
    camera.x = rx + (cv.width / 2 - x) / view.s; camera.y = ry + (cv.height / 2 - y) / view.s;
    size();
    draw();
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
      b.addEventListener('click', function () {
        pick(a.name);
        var p = selected && people.get(selected);
        if (p && camera.zoom > 1) { var at = point(p.c, p.r); camera.x = at.x; camera.y = at.y - 40; size(); draw(); } // bring them into view
      });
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
  var fingers = new Map(), dragged = false;
  function scaleOf() { return cv.width / cv.getBoundingClientRect().width; }
  cv.addEventListener('pointerdown', function (e) {
    if (e.button) return;
    if (!fingers.size) dragged = false;
    fingers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    cv.setPointerCapture(e.pointerId);
  });
  cv.addEventListener('pointermove', function (e) {
    var f = fingers.get(e.pointerId);
    if (!f) { hovered = hitAt(e); cv.style.cursor = hovered ? 'pointer' : ''; return; }
    var dx = e.clientX - f.x, dy = e.clientY - f.y, k = scaleOf();
    if (!dragged && fingers.size === 1 && Math.abs(dx) + Math.abs(dy) < 6) return; // still a click
    dragged = true;
    if (fingers.size === 2) { // pinch
      var other = Array.from(fingers).find(function (o) { return o[0] !== e.pointerId; })[1], box = cv.getBoundingClientRect();
      var was = Math.hypot(f.x - other.x, f.y - other.y), now = Math.hypot(e.clientX - other.x, e.clientY - other.y);
      f.x = e.clientX; f.y = e.clientY;
      if (was > 10) zoomBy(now / was, ((e.clientX + other.x) / 2 - box.left) * k, ((e.clientY + other.y) / 2 - box.top) * k);
      return;
    }
    f.x = e.clientX; f.y = e.clientY;
    camera.x -= dx * k / view.s; camera.y -= dy * k / view.s;
    size();
    draw();
  });
  function lift(e) { fingers.delete(e.pointerId); }
  cv.addEventListener('pointerup', lift);
  cv.addEventListener('pointercancel', lift);
  cv.addEventListener('pointerleave', function () { hovered = null; });
  cv.addEventListener('click', function (e) { if (dragged) return; var name = hitAt(e); if (name !== selected) pick(name); });
  cv.addEventListener('wheel', function (e) {
    e.preventDefault();
    var box = cv.getBoundingClientRect(), k = scaleOf();
    zoomBy(Math.exp(-Math.max(-60, Math.min(60, e.deltaY)) / 300), (e.clientX - box.left) * k, (e.clientY - box.top) * k);
  }, { passive: false });
  document.getElementById('office-zoom-in').addEventListener('click', function () { zoomBy(1.4); });
  zoomOut.addEventListener('click', function () { zoomBy(1 / 1.4); });
  zoomAll.addEventListener('click', function () { camera.zoom = 1; size(); draw(); });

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
    poll().then(function () { if (panel.open) { size(); draw(); } });
    poller = setInterval(poll, 1500);
    timer = setInterval(function () { tick++; step(1 / FPS); draw(); }, 1000 / FPS);
  }
  panel.addEventListener('toggle', start);
  document.addEventListener('visibilitychange', start);
  new ResizeObserver(function () { if (panel.open) { size(); draw(); } }).observe(stage);
})();
