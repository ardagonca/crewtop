/* Pixel art for the agent office, drawn by code at 64x32 px per floor tile. Original artwork, no image files.
 * window.crewtopArt hands finished pictures to office.js: {canvas, ax, ay} with ax,ay the floor point inside the picture.
 *
 * Coordinates on furniture: c runs to the lower right, r to the lower left, z up. A tile is 32 units along c and r. */
(function () {
  'use strict';
  var HH = 16, WALL = 122, CAP = 9;
  var S = null; // the sheet being drawn on

  // ---- colours are 32 bit numbers in canvas byte order -----------------------------------------------------------
  function rgb(r, g, b) { return ((255 << 24) | (b << 16) | (g << 8) | r) >>> 0; }
  var known = new Map();
  function hex(text) {
    var v = known.get(text);
    if (v === undefined) {
      var m = /^#([0-9a-f]{6})$/i.exec(text), n = m ? parseInt(m[1], 16) : 0x89b4fa;
      known.set(text, v = rgb(n >> 16, (n >> 8) & 255, n & 255));
    }
    return v;
  }
  function tone(c, k) { // k < 1 darkens, k > 1 moves towards white
    var r = c & 255, g = (c >> 8) & 255, b = (c >> 16) & 255;
    if (k <= 1) return rgb(r * k | 0, g * k | 0, b * k | 0);
    k -= 1;
    return rgb(r + (255 - r) * k | 0, g + (255 - g) * k | 0, b + (255 - b) * k | 0);
  }
  function mix(a, b, t) {
    return rgb((a & 255) * (1 - t) + (b & 255) * t | 0, (a >> 8 & 255) * (1 - t) + (b >> 8 & 255) * t | 0, (a >> 16 & 255) * (1 - t) + (b >> 16 & 255) * t | 0);
  }
  function rnd(a, b) { var n = Math.imul(a | 0, 374761393) + Math.imul(b | 0, 668265263) | 0; n = Math.imul(n ^ n >>> 13, 1274126177); return ((n ^ n >>> 16) >>> 0) / 4294967296; }
  var INK = hex('#17100e'), WHITE = hex('#ffffff'), GOLD = hex('#ffcf3f');

  // ---- sheets ----------------------------------------------------------------------------------------------------
  function Sheet(w, h, ax, ay) { this.w = w; this.h = h; this.ax = ax; this.ay = ay; this.d = new Uint32Array(w * h); }
  function dot(x, y, c) {
    x = Math.floor(x) + S.ax; y = Math.floor(y) + S.ay;
    if (x >= 0 && y >= 0 && x < S.w && y < S.h) S.d[y * S.w + x] = c;
  }
  function blend(x, y, c, t) {
    x = Math.floor(x) + S.ax; y = Math.floor(y) + S.ay;
    if (x < 0 || y < 0 || x >= S.w || y >= S.h) return;
    var i = y * S.w + x;
    if (S.d[i]) S.d[i] = mix(S.d[i], c, t);
  }
  function rect(x, y, w, h, c) { for (var j = 0; j < h; j++) for (var i = 0; i < w; i++) dot(x + i, y + j, c); }
  function outline(c) {
    var d = S.d, w = S.w, n = d.length, edge = [];
    for (var i = 0; i < n; i++) {
      if (d[i]) continue;
      var x = i % w;
      if ((x && d[i - 1]) || (x < w - 1 && d[i + 1]) || (i >= w && d[i - w]) || (i < n - w && d[i + w])) edge.push(i);
    }
    edge.forEach(function (k) { d[k] = c; });
  }
  function layer(line, draw) { // draw something on its own, line it and put it on top
    var under = S;
    S = new Sheet(under.w, under.h, under.ax, under.ay);
    draw();
    if (line) outline(line);
    for (var i = 0; i < S.d.length; i++) if (S.d[i]) under.d[i] = S.d[i];
    S = under;
  }
  function finish(sheet, flip) {
    var cv = document.createElement('canvas'), img = new ImageData(sheet.w, sheet.h), out = new Uint32Array(img.data.buffer);
    cv.width = sheet.w; cv.height = sheet.h;
    if (flip) for (var y = 0; y < sheet.h; y++) for (var x = 0; x < sheet.w; x++) out[y * sheet.w + x] = sheet.d[y * sheet.w + sheet.w - 1 - x];
    else out.set(sheet.d);
    cv.getContext('2d').putImageData(img, 0, 0);
    return { canvas: cv, ax: flip ? sheet.w - sheet.ax : sheet.ax, ay: sheet.ay };
  }
  var cache = new Map();
  function picture(key, w, h, ax, ay, draw, opt) {
    var pic = cache.get(key);
    if (pic) return pic;
    if (cache.size > 700) cache.clear();
    opt = opt || {};
    S = new Sheet(w, h, ax, ay);
    draw();
    if (opt.line !== false) outline(INK);
    if (opt.shadow) { // soft floor shadow behind everything
      var s = opt.shadow;
      for (var y = -s[3]; y <= s[3]; y++) for (var x = -s[2]; x <= s[2]; x++) {
        var i = (y + s[1] + ay) * w + x + s[0] + ax;
        if (x * x / (s[2] * s[2]) + y * y / (s[3] * s[3]) <= 1 && !S.d[i]) S.d[i] = 0x46100a08;
      }
    }
    pic = finish(S, opt.flip);
    cache.set(key, pic);
    return pic;
  }

  // ---- shapes ----------------------------------------------------------------------------------------------------
  function upper(a, b, X) { return Math.round(-(a + b) / 2 + Math.abs(X + 0.5 - (b - a)) / 2); }
  function lower(a, b, X) { return Math.round((a + b) / 2 - Math.abs(X + 0.5 - (a - b)) / 2); }
  function val(c, i, j) { return typeof c === 'function' ? c(i, j) : c; }
  // A box centred on floor point c,r at height z; a and b are half its size along c and r. Light comes from the left.
  function prism(c, r, z, a, b, h, m) {
    var x = Math.round(c - r), y = Math.round((c + r) / 2) - z, X, Y, k, u, l, v;
    for (X = -(a + b); X < a + b; X++) {
      u = upper(a, b, X); l = lower(a, b, X);
      for (Y = u; Y < l; Y++) {
        v = val(m.top, Math.floor(Y + 0.5 + (X + 0.5) / 2 + a), Math.floor(Y + 0.5 - (X + 0.5) / 2 + b));
        dot(x + X, y + Y - h, h > 1 && Y === l - 1 ? tone(v, 1.3) : v);
      }
      for (k = 0; k < h; k++) {
        v = X < a - b ? val(m.left, X + a + b, k) : val(m.right, X - a + b, k);
        dot(x + X, y + l - 1 - k, X === a - b - 1 && h > 3 ? tone(v, 1.18) : v);
      }
    }
  }
  // Paint on that box: side -1 is the face to the lower left, 1 the face to the lower right; i,k start at its lower left corner.
  function paint(c, r, z, a, b, side, i, k, w, h, color) {
    var x = Math.round(c - r), y = Math.round((c + r) / 2) - z;
    for (var n = 0; n < w; n++) {
      var X = side < 0 ? n + i - (a + b) : a - b + n + i, l = lower(a, b, X);
      for (var j = 0; j < h; j++) dot(x + X, y + l - 1 - k - j, val(color, n, j));
    }
  }
  function drawer(c, r, z, a, b, side, i, k, w, h, color, knob) {
    paint(c, r, z, a, b, side, i, k, w, h, tone(color, 0.55));
    paint(c, r, z, a, b, side, i + 1, k + 1, w - 2, h - 2, function (n, j) { return tone(color, (j === h - 3 ? 1.22 : 1) * (0.95 + 0.08 * rnd(j, n >> 3))); });
    if (knob !== false) { paint(c, r, z, a, b, side, i + (w >> 1) - 3, k + (h >> 1), 6, 2, hex('#2b2522')); paint(c, r, z, a, b, side, i + (w >> 1) - 3, k + (h >> 1) + 1, 6, 1, hex('#8d8580')); }
  }
  function solid(text, k) { var c = tone(hex(text), k || 1); return { top: c, left: tone(c, 0.84), right: tone(c, 0.62) }; }
  function wood(text, seed) {
    var c = hex(text);
    function grain(i, j) {
      var row = j >> 1, k = 0.93 + 0.09 * rnd(row, seed);
      return k - (rnd(i + row * 23 >> 4, row + seed * 7) > 0.8 ? 0.13 : 0) + (rnd(i + row * 11 >> 5, row + seed) > 0.85 ? 0.1 : 0);
    }
    return { top: function (i, j) { return tone(c, grain(i, j) + 0.06); }, left: function (i, k) { return tone(c, grain(i, k) * 0.84); }, right: function (i, k) { return tone(c, grain(i, k) * 0.62); } };
  }
  // keys = [y, left, right] from top to bottom; rows between them are interpolated and shaded like a round body
  function form(keys, color, how) {
    for (var n = 0; n < keys.length - 1; n++) {
      var p = keys[n], q = keys[n + 1];
      for (var y = p[0]; y < q[0] || (n === keys.length - 2 && y === q[0]); y++) {
        var t = (y - p[0]) / (q[0] - p[0]), x0 = Math.round(p[1] + (q[1] - p[1]) * t), x1 = Math.round(p[2] + (q[2] - p[2]) * t);
        for (var x = x0; x <= x1; x++) {
          var s = (x - x0 + 0.5) / (x1 - x0 + 1), k = s < 0.16 ? 1.14 : s > 0.72 ? 0.8 : 1;
          dot(x, y, tone(color, how ? how(x, y, s, k) : k));
        }
      }
    }
  }
  function ball(cx, cy, rx, ry, color) {
    for (var y = -ry; y <= ry; y++) for (var x = -rx; x <= rx; x++) {
      if (x * x / ((rx + 0.3) * (rx + 0.3)) + y * y / ((ry + 0.3) * (ry + 0.3)) > 1) continue;
      var l = (x / rx + y * 1.4 / ry);
      dot(cx + x, cy + y, tone(color, l < -1.15 ? 1.3 : l < -0.5 ? 1.12 : l > 0.9 ? 0.72 : l > 0.35 ? 0.86 : 1));
    }
  }
  function limb(points, w0, w1, color) { // a round, shaded stroke through the points
    [[0, 0.76, 0], [1, 1, 0.5], [2, 1.16, 1.2]].forEach(function (pass) {
      for (var n = 0; n < points.length - 1; n++) {
        var p = points[n], q = points[n + 1], len = Math.max(Math.abs(q[0] - p[0]), Math.abs(q[1] - p[1]), 1) * 2;
        for (var i = 0; i <= len; i++) {
          var t = (n + i / len) / (points.length - 1), w = w0 + (w1 - w0) * t - pass[0] * 1.5;
          if (w < 0.9) continue;
          var x = p[0] + (q[0] - p[0]) * i / len - pass[2], y = p[1] + (q[1] - p[1]) * i / len - pass[2] * 0.5;
          for (var dy = Math.floor(-w / 2); dy <= w / 2; dy++) for (var dx = Math.floor(-w / 2); dx <= w / 2; dx++) if (dx * dx + dy * dy <= w * w / 4) dot(Math.round(x + dx), Math.round(y + dy), tone(color, pass[1]));
        }
      }
    });
  }

  // ---- plants, cups and other small things -------------------------------------------------------------------------
  function pot(x, y, w, h, color) {
    layer(tone(color, 0.35), function () {
      form([[y - h, x - w, x + w], [y - h + 3, x - w, x + w], [y - h + 4, x - w + 1, x + w - 1], [y - 2, x - w + 3, x + w - 3], [y, x - w + 5, x + w - 5]], color);
      for (var i = -w + 2; i <= w - 2; i++) dot(x + i, y - h, hex('#3b2618'));
      for (i = -w; i <= w; i++) dot(x + i, y - h + 4, tone(color, 0.62));
    });
  }
  function leaves(x, y, list, w, green) {
    list.forEach(function (l, n) {
      var c = tone(green, [1, 0.82, 1.14][n % 3]);
      layer(tone(green, 0.36), function () {
        var pts = [], i;
        for (i = 0; i <= 6; i++) { var t = i / 6; pts.push([x + l[0] * t, y - l[1] * Math.sin(t * Math.PI * (l[2] || 0.5)) / Math.sin(Math.PI * Math.min(0.5, l[2] || 0.5))]); }
        limb([pts[0], pts[1], pts[2]], 2, w, c);
        limb(pts.slice(2), w, 1.5, c);
        pts.slice(1, 6).forEach(function (p) { dot(Math.round(p[0]), Math.round(p[1]), tone(c, 1.35)); });
      });
    });
  }
  var PLANT = [
    function (x, y) { // tall palm in a red pot
      pot(x, y, 11, 19, hex('#b8403a'));
      limb([[x, y - 18], [x + 1, y - 34]], 4, 3, hex('#7a5633'));
      leaves(x, y - 32, [[-22, 14, 0.8], [22, 13, 0.8], [-15, 28, 0.62], [16, 27, 0.62], [-24, 2, 0.9], [23, 0.5, 0.9], [-7, 38, 0.5], [8, 36, 0.5]], 5, hex('#6fa83f'));
    },
    function (x, y) { // broad leaves in a grey pot
      pot(x, y, 12, 16, hex('#8d949c'));
      leaves(x, y - 14, [[-19, 16, 0.6], [19, 17, 0.6], [-14, 27, 0.55], [14, 28, 0.55], [-21, 7, 0.75], [21, 7, 0.75], [-5, 36, 0.5], [6, 33, 0.5], [0, 24, 0.5]], 9, hex('#3f8f4a'));
    },
    function (x, y) { // cactus in terracotta
      pot(x, y, 11, 16, hex('#c96f43'));
      [[[-1, -14], [-1, -50]], [[-3, -26], [-12, -28], [-13, -40]], [[2, -31], [11, -33], [12, -44]]].forEach(function (p, n) {
        layer(hex('#1d4a2c'), function () { limb(p.map(function (q) { return [x + q[0], y + q[1]]; }), n ? 7 : 13, n ? 7 : 11, hex('#4da35a')); });
      });
      for (var i = 0; i < 9; i++) dot(x - 5 + i % 3 * 4, y - 46 + i * 3, hex('#d9f0c0'));
      ball(x - 1, y - 52, 3, 2, hex('#f07aa0'));
    }
  ];
  function herb(x, y, color, green) {
    leaves(x, y - 7, [[-9, 8, 0.6], [9, 8, 0.6], [-6, 14, 0.55], [6, 15, 0.55], [0, 18, 0.5]], 4, green || hex('#56a14c'));
    pot(x, y, 6, 8, color);
  }
  function mug(x, y, color) { layer(tone(color, 0.35), function () { form([[y - 7, x - 3, x + 3], [y, x - 3, x + 3]], color); rect(x + 4, y - 5, 2, 1, color); rect(x + 5, y - 4, 1, 2, color); rect(x + 4, y - 2, 2, 1, color); }); rect(x - 2, y - 7, 5, 1, hex('#5a3620')); }

  // ---- furniture -----------------------------------------------------------------------------------------------------
  var OAK = '#c98f52', WALNUT = '#8a5531', GREEN = '#7d8b55';
  function screenBack(c, r, z, color) { // a monitor from behind
    layer(hex('#0c0e12'), function () {
      prism(c, r, z, 6, 4, 1, solid('#3a3e47'));
      prism(c, r, z + 1, 2, 2, 6, solid('#30343c'));
      prism(c, r, z + 6, 14, 1, 20, solid('#454a55'));
      paint(c, r, z + 6, 14, 1, -1, 2, 2, 24, 16, hex('#33373f'));
      paint(c, r, z + 6, 14, 1, -1, 3, 14, 22, 3, function (i) { return i % 3 ? hex('#33373f') : hex('#20232a'); });
      paint(c, r, z + 6, 14, 1, -1, 11, 6, 6, 6, color ? hex(color) : hex('#5b606b'));
      if (color) { paint(c, r, z + 6, 14, 1, -1, 12, 10, 3, 1, tone(hex(color), 1.5)); for (var i = 0; i < 28; i++) paint(c, r, z + 6, 14, 1, -1, i, 19, 1, 1, hex('#bfe9ff')); }
    });
  }
  var DRAW = {
    desk: function (o) {
      var w = wood(OAK, 3 + o.n), n = o.n % 4;
      prism(3, -9, 0, 16, 1, 25, solid('#6b4526'));
      prism(-14, 0, 0, 8, 11, 25, w);
      [1, 9, 17].forEach(function (k) { drawer(-14, 0, 0, 8, 11, -1, 1, k, 14, 7, hex('#b87f45')); });
      prism(20, 0, 0, 2, 11, 25, w);
      layer(INK, function () { prism(0, 0, 25, 24, 12, 3, wood('#dda566', 5 + o.n)); });
      layer(hex('#5a5f68'), function () { prism(-1, -6, 28, 8, 3, 1, { top: function (i, j) { return i % 2 || j % 2 ? hex('#e8e9ec') : hex('#aeb2ba'); }, left: hex('#9a9ea8'), right: hex('#7c808a') }); });
      screenBack(-1, 4, 28, o.color);
      if (n === 0) { mug(20, -20, hex('#d9553f')); layer(hex('#7a7466'), function () { prism(-18, 2, 28, 4, 6, 3, { top: hex('#ffffff'), left: function (i, k) { return k % 2 ? hex('#cfcabd') : hex('#f3efe6'); }, right: hex('#b9b3a5') }); }); }
      if (n === 1) { herb(19, -20, hex('#c96f43')); }
      if (n === 2) { lampSmall(-17, -34, hex('#2f6f9f')); mug(18, -20, hex('#f0ece2')); }
      if (n === 3) { [['#b5443a', 0], ['#3f7f6a', 3], ['#e0b04a', 6]].forEach(function (b) { layer(INK, function () { prism(17, 0, 28 + b[1], 4, 7, 2, solid(b[0])); }); }); }
      if (o.n % 3 === 0) layer(INK, function () { form([[7, 28, 38], [18, 30, 37]], hex('#9aa1ab')); rect(29, 7, 9, 1, hex('#4a4f58')); }); // bin
    },
    boss: function (o) {
      var w = wood(WALNUT, 2);
      prism(-17, 0, 0, 9, 12, 26, w); prism(0, -9, 0, 12, 1, 26, solid('#4d2f1b')); prism(17, 0, 0, 9, 12, 26, w);
      [-17, 17].forEach(function (c) { [1, 13].forEach(function (k) { drawer(c, 0, 0, 9, 12, -1, 2, k, 14, 11, hex('#7b4a29')); }); });
      drawer(17, 0, 0, 9, 12, 1, 3, 3, 18, 19, hex('#5f3a20'), false);
      layer(INK, function () { prism(0, 0, 26, 28, 14, 4, wood('#a3683c', 9)); });
      layer(hex('#22412f'), function () { prism(0, -3, 30, 14, 8, 1, solid('#3f7a58')); });
      screenBack(-3, 6, 30, o.color);
      lampSmall(-20, -38, hex('#c9a03c'));
      layer(hex('#8a5a10'), function () { prism(17, 9, 30, 8, 1, 5, solid('#ffcf3f')); });
      layer(hex('#7a7466'), function () { prism(16, -4, 30, 5, 7, 4, { top: hex('#ffffff'), left: function (i, k) { return k % 2 ? hex('#cfcabd') : hex('#f3efe6'); }, right: hex('#b9b3a5') }); });
    },
    chair: function (o) {
      var c = o.boss ? '#7a2f2a' : '#30343d', light = tone(hex(c), 1.22);
      [[-12, 1], [12, 1], [-7, 7], [8, 7], [1, -4]].forEach(function (f) { layer(INK, function () { limb([[0, -5], [f[0], f[1] - 2]], 3, 3, hex('#8d939d')); }); ball(f[0], f[1], 2, 2, hex('#22252c')); });
      limb([[0, -17], [0, -5]], 4, 4, hex('#9aa1ab'));
      layer(INK, function () { // the back stands behind the seat, padded in rows
        prism(0, -12, o.boss ? 20 : 22, 10, 2, o.boss ? 40 : 32, {
          top: light, right: tone(hex(c), 0.6),
          left: function (i, k) { var pad = k % 8; return tone(hex(c), (pad === 0 ? 0.6 : pad > 5 ? 1.25 : 1) * (i < 3 ? 1.1 : i > 16 ? 0.85 : 1)); }
        });
      });
      layer(INK, function () { prism(0, 0, 16, 11, 11, 5, { top: function (i, j) { return tone(hex(c), i < 2 || j < 2 || i > 19 || j > 19 ? 0.9 : 1.14); }, left: hex(c), right: tone(hex(c), 0.7) }); });
    },
    plant: function (o) { PLANT[o.n % 3](0, 2); },
    shelf: function (o) {
      var w = wood(OAK, 11);
      prism(0, -8, 0, 16, 7, 84, w);
      var books = ['#c94f3d', '#e0a93c', '#3f7fa8', '#5f9a55', '#8d5fa8', '#e9dfc9', '#2f4f6f', '#d9784a'];
      for (var s = 0; s < 4; s++) {
        var k = 4 + s * 20;
        paint(0, -8, 0, 16, 7, -1, 2, k, 28, 17, function (i, j) { return tone(hex('#5b3a20'), j > 13 ? 0.6 : 0.85); });
        for (var i = 3; i < 28;) {
          var id = rnd(i + s * 40, o.n + 5), bw = 2 + Math.floor(id * 3), bh = 9 + Math.floor(rnd(i, s + o.n) * 6), col = hex(books[Math.floor(rnd(i * 3, s + 9) * 8)]);
          if (s === 2 && i > 16) break;
          if (i + bw > 29) break;
          (function (cc, ww, hh) { paint(0, -8, 0, 16, 7, -1, i, k, ww, hh, function (n, j) { return tone(cc, j === 2 || j === hh - 3 ? 1.4 : n === ww - 1 ? 0.65 : 1); }); })(col, bw, bh);
          i += bw;
        }
      }
      herb(17, -33, hex('#e9e2d3'), hex('#5fae5a'));
      layer(INK, function () { prism(6, -8, 84, 7, 5, 9, wood('#a8733e', 4)); });
      drawer(6, -8, 84, 7, 5, -1, 1, 1, 12, 7, hex('#a8733e'));
    },
    crates: function () { // a stack of wooden drawers
      [0, 21, 42].forEach(function (z, n) {
        layer(INK, function () { prism(0, -6, z, 14, 9, 21, wood(n % 2 ? '#b97f45' : OAK, 20 + n)); });
        drawer(0, -6, z, 14, 9, -1, 2, 2, 24, 8, hex('#b87f45')); drawer(0, -6, z, 14, 9, -1, 2, 11, 24, 8, hex('#b87f45'));
      });
      layer(INK, function () { prism(-2, -6, 63, 9, 7, 9, solid('#555b66')); }); // printer
      paint(-2, -6, 63, 9, 7, -1, 3, 3, 12, 2, hex('#1e2127')); paint(-2, -6, 63, 9, 7, -1, 12, 6, 2, 1, hex('#6fe08f'));
      layer(hex('#8a8478'), function () { prism(-2, -9, 72, 6, 1, 8, solid('#ffffff')); });
    },
    rack: function (o) {
      prism(-6, 0, 0, 9, 14, 80, solid('#3b404c'));
      for (var s = 0; s < 6; s++) {
        paint(-6, 0, 0, 9, 14, 1, 2, 4 + s * 12, 24, 10, hex('#14161c'));
        paint(-6, 0, 0, 9, 14, 1, 3, 6 + s * 12, 13, 6, function (i, j) { return j % 2 ? hex('#2a2e38') : hex('#525866'); });
        for (var l = 0; l < 3; l++) paint(-6, 0, 0, 9, 14, 1, 18 + l * 2, 6 + s * 12 + (l + o.f) % 3 * 2, 1, 2, hex(rnd(s * 3 + l, o.f) > 0.35 ? '#5df08a' : '#ffc23f'));
      }
      paint(-6, 0, 0, 9, 14, -1, 3, 8, 12, 62, function (i, j) { return j % 4 === 0 ? hex('#23262e') : hex('#4b515f'); });
    },
    tank: function (o) {
      prism(-4, 0, 0, 11, 15, 24, wood(WALNUT, 6)); drawer(-4, 0, 0, 11, 15, 1, 2, 3, 13, 18, hex('#7b4a29')); drawer(-4, 0, 0, 11, 15, 1, 15, 3, 13, 18, hex('#7b4a29'));
      layer(hex('#123a4d'), function () {
        var water = function (k) { return function (i, z) { return z < 4 ? tone(hex('#d9bd84'), 0.85 + 0.3 * rnd(i, z)) : z > 25 ? hex('#d5f5ff') : tone(mix(hex('#1f7fae'), hex('#59c6e6'), z / 26), k * (i + z === 20 || i + z === 21 ? 1.25 : 1)); }; };
        prism(-4, 0, 24, 11, 15, 30, { top: function (i, j) { return (i + j + o.f) % 9 < 2 ? hex('#d9f8ff') : hex('#86dcf2'); }, left: water(0.9), right: water(1.05) });
        [[4, 14], [6, 10], [24, 16], [26, 9]].forEach(function (w) { for (var z = 0; z < w[1]; z++) paint(-4, 0, 24, 11, 15, 1, w[0] + (Math.sin(z / 2 + o.f / 3) > 0 ? 1 : 0), 4 + z, 2, 1, hex(z % 3 ? '#3f9a55' : '#6fce6b')); });
        [[0, 12, '#ff8a3c'], [9, 18, '#ffd34d'], [17, 8, '#ff5f7a']].forEach(function (f) {
          var t = (o.f + f[0]) % 32, i = t < 16 ? 5 + t : 37 - t, back = t >= 16;
          paint(-4, 0, 24, 11, 15, 1, i, f[1], 5, 3, hex(f[2])); paint(-4, 0, 24, 11, 15, 1, i + (back ? 5 : -2), f[1] - 1, 2, 5, tone(hex(f[2]), 0.8)); paint(-4, 0, 24, 11, 15, 1, i + (back ? 1 : 3), f[1] + 1, 1, 1, INK);
        });
      });
      layer(INK, function () { prism(-4, 0, 54, 12, 16, 3, solid('#2b2f38')); });
    },
    counter: function () {
      cabinet();
      layer(INK, function () { form([[-47, 2, 22], [-44, 3, 21], [-39, 8, 16], [-38, 8, 16]], hex('#e8e2d5')); }); // fruit bowl
      [[6, -49, '#e0483a'], [13, -51, '#f2b63c'], [19, -49, '#7fb84a']].forEach(function (f) { layer(tone(hex(f[2]), 0.4), function () { ball(f[0], f[1], 4, 4, hex(f[2])); }); });
      mug(-9, -34, hex('#f5f1e8')); mug(-1, -30, hex('#e08a5f'));
    },
    coffee: function (o) { // espresso machine
      cabinet();
      layer(INK, function () { prism(0, -2, 32, 12, 9, 5, solid('#2f333b')); prism(0, -7, 37, 12, 4, 12, solid('#3a3f49')); prism(0, -2, 49, 12, 9, 11, solid('#c9ced6')); });
      paint(0, -2, 49, 12, 9, -1, 2, 2, 20, 7, hex('#2f333b')); paint(0, -2, 49, 12, 9, -1, 4, 5, 2, 2, hex('#ff5a45')); paint(0, -2, 49, 12, 9, -1, 8, 5, 2, 2, hex('#6fe08f')); paint(0, -2, 49, 12, 9, -1, 14, 3, 5, 5, hex('#f4f1ea')); paint(0, -2, 49, 12, 9, -1, 16, 5, 1, 2, INK);
      rect(-9, -46, 5, 3, hex('#8d939d')); rect(2, -41, 5, 3, hex('#8d939d'));
      mug(-7, -33, hex('#ffffff')); mug(4, -28, hex('#ffffff'));
      [-8, 0, 8].forEach(function (c) { layer(hex('#8a8478'), function () { var x = c + 2, y = -65 + c / 2; form([[y - 4, x - 3, x + 3], [y, x - 2, x + 2]], WHITE); }); });
      for (var s = 0; s < 3; s++) { var y = -46 - (o.f * 2 + s * 5) % 16; blendUp(-8 + Math.round(Math.sin(o.f / 2 + s) * 2), y); }
    },
    cooler: function () {
      prism(0, -2, 0, 9, 9, 42, solid('#eef0f2'));
      paint(0, -2, 0, 9, 9, -1, 3, 22, 12, 14, hex('#c3c9d1')); paint(0, -2, 0, 9, 9, -1, 5, 27, 3, 4, hex('#3f8fd0')); paint(0, -2, 0, 9, 9, -1, 10, 27, 3, 4, hex('#e0483a')); paint(0, -2, 0, 9, 9, -1, 3, 22, 12, 2, hex('#7d8590'));
      layer(hex('#174a6b'), function () {
        form([[-77, -7, 10], [-74, -9, 12], [-68, -9, 12], [-67, -8, 11], [-64, -8, 11], [-63, -9, 12], [-52, -9, 12], [-48, -5, 8], [-44, -4, 7]], hex('#58b4e8'), function (x, y, s, k) { return s > 0.14 && s < 0.28 ? 1.65 : y > -72 && y < -70 ? 1.4 : k; });
      });
    },
    arcade: function (o) {
      var c = o.n ? '#a83a4a' : '#4a3a8c';
      prism(0, -6, 0, 12, 9, 84, solid(c));
      paint(0, -6, 0, 12, 9, 1, 3, 10, 12, 60, function (i, j) { return (i + j >> 2) % 4 === 0 ? hex('#ff7a4d') : (i + j >> 2) % 4 === 2 ? hex('#ffcf3f') : hex('#2b2158'); });
      paint(0, -6, 0, 12, 9, -1, 1, 72, 22, 10, hex('#ffcf3f')); paint(0, -6, 0, 12, 9, -1, 3, 74, 18, 6, function (i, j) { return rnd(i >> 1, j >> 1) > 0.45 ? hex('#d9453a') : hex('#ffe58a'); });
      paint(0, -6, 0, 12, 9, -1, 1, 42, 22, 27, hex('#0c0a18'));
      paint(0, -6, 0, 12, 9, -1, 3, 44, 18, 23, function (i, j) { return rnd(i * 7 + 1, j * 3 + (o.f >> 2)) > 0.96 ? WHITE : hex('#16204a'); });
      [0, 1, 2, 3, 4, 5].forEach(function (n) { paint(0, -6, 0, 12, 9, -1, 5 + n % 3 * 5 + o.f % 3, 59 - (n > 2 ? 5 : 0), 3, 2, hex(n > 2 ? '#ff6f91' : '#6fe08f')); });
      paint(0, -6, 0, 12, 9, -1, 4 + (o.f * 2) % 14, 46, 4, 2, hex('#8fd8ff')); paint(0, -6, 0, 12, 9, -1, 6 + (o.f * 5) % 12, 48 + (o.f * 3) % 9, 1, 2, WHITE);
      layer(INK, function () { prism(0, 6, 30, 12, 5, 6, solid(o.n ? '#d9604c' : '#6a57b8')); });
      [[-13, -31, '#e0483a'], [-2, -27, '#6fe08f'], [2, -25, '#ffcf3f']].forEach(function (b, n) { if (!n) { rect(b[0], b[1] - 5, 1, 6, INK); ball(b[0], b[1] - 6, 2, 2, hex(b[2])); } else rect(b[0], b[1], 3, 2, hex(b[2])); });
      paint(0, -6, 0, 12, 9, -1, 6, 8, 12, 14, hex('#2b2158')); paint(0, -6, 0, 12, 9, -1, 11, 12, 2, 5, hex('#ffcf3f'));
    },
    sofa: function (o) {
      var g = hex(GREEN);
      function tuft(i, k) { var row = Math.floor(k / 8), u = (i + row % 2 * 5 + o.n * 32) % 11, v = k % 8; return u === 5 && v === 4 ? tone(g, 0.45) : tone(g, Math.abs(u - 5) === Math.abs(v - 4) + 1 ? 0.74 : u < 5 && v > 4 ? 1.12 : 0.92); }
      prism(0, -10, 0, 16, 5, 42, { top: function (i, j) { return tone(g, j > 6 ? 1.25 : 1.1); }, left: tuft, right: tone(g, 0.6) });
      if (o.n === 0) layer(INK, function () { arm(-14, g); });
      layer(INK, function () { prism(0, 4, 0, 16, 11, 13, { top: tone(g, 0.8), left: function (i, k) { return k < 3 ? hex('#4a2f1c') : tone(g, 0.72); }, right: tone(g, 0.55) }); });
      layer(tone(g, 0.32), function () { prism(0, 4, 13, 15, 10, 5, { top: function (i, j) { return tone(g, i < 2 || j < 2 || i > 27 || j > 17 ? 1 : 1.17 + 0.04 * rnd(i, j)); }, left: tone(g, 0.9), right: tone(g, 0.66) }); });
      if (o.n === 1) layer(hex('#6b2c1c'), function () { form([[-41, 6, 13], [-39, 3, 18], [-30, 3, 19], [-26, 5, 16]], hex('#d9784a'), function (x, y, s, k) { return (x + y) % 6 === 0 ? 1.3 : k; }); });
      if (o.n === 2) layer(INK, function () { arm(14, g); });
    },
    table: function () {
      [[-14, -10], [14, -10], [-14, 10], [14, 10]].forEach(function (l) { layer(INK, function () { prism(l[0], l[1], 0, 2, 2, 13, wood(WALNUT, 2)); }); });
      layer(INK, function () { prism(0, 0, 13, 18, 14, 3, wood('#b5763f', 14)); });
      layer(INK, function () { prism(-6, 3, 16, 5, 7, 1, solid('#e0584a')); }); layer(INK, function () { prism(-4, 1, 17, 5, 7, 1, { top: function (i, j) { return j < 5 ? hex('#3f9ac0') : j === 7 ? WHITE : hex('#ffe08a'); }, left: hex('#cfcabd'), right: hex('#9d978a') }); });
      mug(14, -12, hex('#f5f1e8'));
      layer(hex('#3a5a7a'), function () { form([[-31, 0, 5], [-27, -1, 6], [-22, -1, 6], [-20, 1, 4]], hex('#9fc4df')); });
      [[-3, -40], [3, -44], [8, -39]].forEach(function (f, n) { limb([[2, -30], [f[0], f[1]]], 1.2, 1.2, hex('#4f8f45')); layer(hex('#7a4a10'), function () { ball(f[0], f[1], 3, 3, hex(['#ffd34d', '#ff8fa8', '#ffffff'][n])); }); dot(f[0], f[1], hex('#e08a2f')); });
    },
    divider: function (o) { // cubicle wall in its owner's colour; n < 10 stands along c, the others along r
      var side = o.n < 10 ? -1 : 1, a = side < 0 ? 16 : 2, b = side < 0 ? 2 : 16, n = o.n % 10;
      var cloth = mix(o.color ? hex(o.color) : hex('#9a968c'), hex('#5d5a58'), 0.38), frame = wood('#a8733e', 5);
      function weave(k) { return function (i, z) { return tone(cloth, k * ((i + z) % 2 ? 0.95 : 1.04)); }; }
      prism(0, 0, 0, a, b, 44, { top: frame.top, left: weave(0.96), right: weave(0.8) });
      paint(0, 0, 0, a, b, side, 0, 0, 32, 5, side < 0 ? frame.left : frame.right);
      prism(0, 0, 44, a, b, 3, frame);
      function pin(i, k, w, h, c) { paint(0, 0, 0, a, b, side, i, k, w, h, tone(hex(c), 0.55)); paint(0, 0, 0, a, b, side, i + 1, k + 1, w - 2, h - 2, hex(c)); }
      if (n === 1) { pin(4, 22, 11, 14, '#fff6d8'); pin(18, 26, 9, 9, '#ffe066'); paint(0, 0, 0, a, b, side, 6, 28, 7, 1, hex('#8a8478')); paint(0, 0, 0, a, b, side, 6, 31, 7, 1, hex('#8a8478')); paint(0, 0, 0, a, b, side, 6, 25, 5, 1, hex('#8a8478')); }
      if (n === 2) { pin(7, 18, 18, 18, '#7ec4e8'); paint(0, 0, 0, a, b, side, 8, 19, 16, 6, hex('#5f9a55')); paint(0, 0, 0, a, b, side, 18, 29, 4, 4, hex('#ffe066')); }
      if (n === 3) { pin(5, 24, 9, 9, '#ff9ab0'); pin(16, 21, 9, 9, '#a8e6a1'); pin(19, 32, 8, 8, '#fff6d8'); }
      if (n === 4) { pin(10, 17, 13, 20, '#2f2a38'); paint(0, 0, 0, a, b, side, 13, 24, 7, 7, hex('#e08a5f')); paint(0, 0, 0, a, b, side, 13, 20, 7, 1, WHITE); }
    },
    glass: function (o) { // office partition: wooden foot, dark frame, see-through panes
      var side = o.n < 10 ? -1 : 1, end = o.n % 10;
      for (var i = 0; i < 32; i++) {
        var x = side < 0 ? i - 16 : i - 16, y = side < 0 ? Math.floor((i + 1) / 2) - 8 : 8 - Math.floor((i + 1) / 2);
        for (var z = 0; z < 82; z++) {
          var foot = z < 14, bar = z > 78 || z === 14 || z === 15 || i % 32 < 2 || (end && i > 29) || z === 56;
          dot(x, y - z, foot ? tone(hex('#8a5531'), (side < 0 ? 0.95 : 0.7) * (z === 13 ? 1.25 : 1)) : bar ? hex(side < 0 ? '#3f444e' : '#2f333b') : (i + z) % 40 < 5 ? 0x66ffffff : 0x30ffe9cf);
        }
        dot(x, y - 82, hex('#6d7480')); dot(x, y - 83, hex('#565c67'));
      }
    },
    podrug: function (o) {
      var c = o.color ? mix(hex(o.color), hex('#8a857a'), 0.35) : hex('#a5a196');
      prism(0, 0, 0, 45, 45, 1, { top: function (i, j) { var d = Math.min(i, j, 89 - i, 89 - j); return d < 1 ? tone(c, 0.5) : d > 4 && d < 7 ? tone(c, 1.5) : tone(c, 0.9 + ((i >> 1) + (j >> 1)) % 2 * 0.06); }, left: tone(c, 0.5), right: tone(c, 0.5) });
    },
    own: function (o) { // what somebody keeps in the corner of their own place
      var n = o.n % 6;
      if (n === 0) return PLANT[1](0, 2);
      if (n === 1) { // guitar on a stand
        layer(INK, function () { limb([[-6, 2], [0, -14], [7, 2]], 2, 2, hex('#3a3e47')); });
        layer(INK, function () { ball(0, -14, 10, 9, hex('#c9783a')); ball(0, -27, 7, 7, hex('#c9783a')); }); ball(0, -20, 3, 3, hex('#3b2618'));
        layer(INK, function () { limb([[0, -30], [1, -62]], 4, 3, hex('#5a3620')); form([[-70, -2, 5], [-62, -1, 4]], hex('#3b2618')); }); rect(-3, -11, 7, 2, hex('#3b2618')); for (var y = -60; y < -11; y += 1) dot(1, y, hex('#d9cdbb'));
        return;
      }
      if (n === 2) { // drawers with a trophy
        prism(0, 0, 0, 13, 11, 30, wood(OAK, 31)); [2, 16].forEach(function (k) { drawer(0, 0, 0, 13, 11, -1, 2, k, 22, 12, hex('#b87f45')); });
        layer(hex('#7a5208'), function () { form([[-52, -7, 7], [-46, -6, 6], [-42, -2, 2], [-38, -2, 2], [-36, -5, 5]], GOLD); limb([[-7, -50], [-11, -47], [-6, -44]], 2, 2, GOLD); limb([[7, -50], [11, -47], [6, -44]], 2, 2, GOLD); }); return;
      }
      if (n === 3) return PLANT[0](0, 2);
      if (n === 4) { // record player on a cabinet
        prism(0, 0, 0, 14, 11, 26, wood(WALNUT, 33)); drawer(0, 0, 0, 14, 11, -1, 2, 3, 24, 20, hex('#7b4a29'));
        layer(INK, function () { prism(0, 0, 26, 11, 9, 6, solid('#c94f3d')); }); layer(0, function () { ball(-1, -34, 11, 5, hex('#22222a')); ball(-1, -34, 3, 1, hex('#ffcf3f')); }); limb([[11, -36], [6, -33]], 1.5, 1.5, hex('#d9dde3')); return;
      }
      PLANT[2](0, 2);
    },
    trophies: function () { // glass cabinet against the left wall
      prism(-6, 0, 0, 9, 15, 78, wood(WALNUT, 41));
      for (var k = 0; k < 3; k++) {
        paint(-6, 0, 0, 9, 15, 1, 2, 6 + k * 24, 26, 20, hex('#3a2415'));
        (function (kk) { [[4, '#ffcf3f'], [12, '#c9ced6'], [20, '#d98a4a']].forEach(function (t, n) { if ((n + kk) % 3 === 2) { paint(-6, 0, 0, 9, 15, 1, t[0], 6 + kk * 24, 6, 9, hex(['#c94f3d', '#3f7fa8', '#5f9a55'][kk])); return; } paint(-6, 0, 0, 9, 15, 1, t[0] + 1, 6 + kk * 24, 4, 2, tone(hex(t[1]), 0.7)); paint(-6, 0, 0, 9, 15, 1, t[0] + 2, 8 + kk * 24, 2, 4, hex(t[1])); paint(-6, 0, 0, 9, 15, 1, t[0], 12 + kk * 24, 6, 5, hex(t[1])); }); })(k);
      }
      herb(-6, -82, hex('#e9e2d3'));
    },
    fridge: function () {
      prism(0, -2, 0, 14, 12, 84, solid('#d9574a'));
      drawer(0, -2, 0, 14, 12, -1, 1, 3, 26, 48, hex('#e0685a'), false); drawer(0, -2, 0, 14, 12, -1, 1, 53, 26, 28, hex('#e0685a'), false);
      paint(0, -2, 0, 14, 12, -1, 22, 34, 2, 12, hex('#f1f4f7')); paint(0, -2, 0, 14, 12, -1, 22, 56, 2, 10, hex('#f1f4f7'));
      [[5, 38, '#ffe066'], [10, 30, '#8fd8ff'], [6, 66, '#a8e6a1']].forEach(function (m) { paint(0, -2, 0, 14, 12, -1, m[0], m[1], 6, 6, hex(m[2])); });
      layer(INK, function () { prism(-2, -4, 84, 9, 7, 8, wood('#b5763f', 6)); });
    },
    sink: function () {
      cabinet();
      paintTop(6, 4, 22, 16, hex('#8f9692')); paintTop(8, 6, 18, 12, hex('#5f6663'));
      limb([[2, -44], [2, -56], [-5, -57], [-6, -50]], 3, 2, hex('#d5dae0'));
      herb(20, -31, hex('#3f7fa8'));
    },
    cafe: function (o) { // small round table
      layer(INK, function () { ball(0, 1, 9, 4, hex('#3a3e47')); }); limb([[0, 0], [0, -30]], 4, 4, hex('#5a606c'));
      layer(INK, function () { ball(0, -30, 21, 11, hex('#8a5531')); }); layer(0, function () { ball(0, -32, 21, 11, hex(o.n ? '#e8dcc6' : '#dda566')); });
      layer(INK, function () { ball(0, -32, 21, 11, hex(o.n ? '#f3ead8' : '#dda566')); });
      mug(-10, -33, hex('#e08a5f')); if (o.n) { layer(tone(hex('#c98f52'), 0.4), function () { ball(7, -33, 6, 3, hex('#f5f1e8')); ball(7, -36, 4, 2, hex('#c9783a')); }); } else { layer(hex('#3a5a7a'), function () { form([[-44, 4, 8], [-36, 3, 9], [-34, 4, 8]], hex('#9fc4df')); }); ball(6, -48, 3, 3, hex('#ff8fa8')); limb([[6, -45], [6, -42]], 1, 1, hex('#4f8f45')); }
    },
    stool: function (o) {
      [[-8, 1], [8, 1], [0, 5], [0, -3]].forEach(function (f) { layer(INK, function () { limb([[f[0] * 0.5, -20 + f[1] * 0.5], [f[0], f[1]]], 3, 3, hex('#8a5531')); }); });
      layer(INK, function () { ball(0, -20, 11, 6, hex('#7a2f2a')); }); layer(0, function () { ball(0, -22, 11, 6, hex('#c94f3d')); });
      layer(INK, function () { ball(0, -22, 11, 6, hex('#d9604c')); });
    },
    armchair: function (o) {
      var g = hex(['#d9973a', '#4f8fa8', '#b85a4a'][o.n % 3]);
      prism(0, -9, 0, 15, 5, 44, { top: tone(g, 1.25), left: function (i, k) { return tone(g, i % 10 === 0 ? 0.72 : k > 38 ? 1.12 : 0.95); }, right: tone(g, 0.6) });
      layer(INK, function () { arm(-13, g); });
      layer(INK, function () { prism(0, 3, 0, 11, 11, 12, { top: g, left: function (i, k) { return k < 3 ? hex('#4a2f1c') : tone(g, 0.76); }, right: tone(g, 0.55) }); });
      layer(tone(g, 0.35), function () { prism(0, 3, 12, 10, 10, 6, { top: tone(g, 1.2), left: tone(g, 0.95), right: tone(g, 0.68) }); });
      layer(INK, function () { arm(13, g); });
    },
    side: function () { // side table with books
      layer(INK, function () { ball(0, 0, 9, 4, hex('#5a3620')); }); limb([[0, -1], [0, -20]], 3, 3, hex('#5a3620'));
      layer(INK, function () { ball(0, -21, 14, 7, hex('#b5763f')); });
      layer(INK, function () { prism(-3, -3, 22, 7, 5, 3, solid('#3f7fa8')); }); layer(INK, function () { prism(-3, -3, 25, 6, 5, 3, solid('#e0a93c')); }); mug(8, -19, hex('#f5f1e8'));
    },
    planter: function (o) {
      prism(0, 0, 0, 9, 16, 17, wood('#a8733e', 50 + o.n)); prism(0, 0, 17, 8, 15, 1, solid('#3b2618'));
      [[7, -12], [0, -17], [-7, -22]].forEach(function (q, n) { var x = -q[0], y = q[1] - 2; leaves(-x, -20 - (n - 1) * 4, [[-10, 12, 0.6], [10, 12, 0.6], [-5, 21, 0.55], [6, 22, 0.55], [0, 27, 0.5]], 6, hex(['#4f9a4a', '#6fa83f', '#3f8f5a'][(n + o.n) % 3])); });
      [[-6, -40], [5, -46], [9, -36]].forEach(function (f, n) { if (o.n % 2) layer(hex('#6b2440'), function () { ball(f[0], f[1], 3, 3, hex(['#ff8fa8', '#ffd34d', '#ffffff'][n])); }); });
    },
    pong: function (o) { // one third of a table tennis table, two tiles deep
      var n = o.n;
      if (n !== 1) [-24, 24].forEach(function (r) { layer(INK, function () { prism(n ? 6 : -6, r, 0, 2, 2, 24, solid('#5a606c')); }); });
      prism(0, 0, 24, 16, 28, 3, {
        top: function (i, j) { return j < 2 || j > 53 || (n === 0 && i < 2) || (n === 2 && i > 29) || Math.abs(j - 27.5) < 1 ? WHITE : tone(hex('#2f8f6a'), 0.96 + 0.06 * rnd(i >> 2, j >> 2)); },
        left: hex('#1d5a42'), right: hex('#164534')
      });
      if (n === 1) for (var j = -30; j < 30; j++) for (var z = 0; z < 9; z++) dot(-j, Math.floor(j / 2) - 28 - z, z === 8 ? WHITE : (j + z) % 2 ? 0xccffffff : 0x55ffffff);
    },
    boxes: function () { // moving boxes nobody has unpacked
      layer(INK, function () { prism(0, 0, 0, 13, 11, 20, solid('#c79a63')); });
      paint(0, 0, 0, 13, 11, -1, 11, 0, 4, 20, hex('#e3c795')); paint(0, 0, 0, 13, 11, 1, 3, 12, 8, 4, hex('#8a6236')); paint(0, 0, 0, 13, 11, -1, 3, 4, 5, 5, hex('#8a6236'));
      layer(INK, function () { prism(-2, -2, 20, 8, 8, 12, solid('#d3a970')); });
      paint(-2, -2, 20, 8, 8, -1, 6, 0, 3, 12, hex('#ecd3a6'));
      layer(hex('#8a8478'), function () { limb([[0, -38], [6, -54]], 5, 5, hex('#f4efe2')); limb([[5, -36], [13, -49]], 5, 5, hex('#a9cbe3')); });
    },
    bed: function () { // for the cat
      layer(INK, function () { ball(0, 2, 24, 12, hex('#c96f5a')); });
      layer(tone(hex('#c96f5a'), 0.45), function () { ball(0, 0, 18, 8, hex('#f3e2c8')); });
      rect(-13, 9, 7, 2, hex('#ffe3b0'));
    },
    bean: function (o) {
      var c = hex(o.n ? '#d9784a' : '#4f8fa8');
      layer(INK, function () {
        form([[-30, 6, 18], [-27, 2, 23], [-20, -3, 27], [-12, -14, 28], [-4, -23, 27], [4, -25, 24], [9, -22, 18], [12, -14, 8]], c, function (x, y, s, k) { return (y > 5 ? 0.74 : s > 0.75 ? 0.78 : s < 0.2 ? 1.2 : 1.04) * (Math.abs(x - 14 - (y + 30) * -0.35) < 1 ? 0.8 : 1); });
        ball(-4, -5, 15, 6, tone(c, 1.1));
      });
    },
    lamp: function () {
      layer(INK, function () { ball(0, 2, 10, 5, hex('#3a3e47')); });
      layer(INK, function () { limb([[0, 0], [0, -88]], 2, 2, hex('#8d939d')); });
      layer(hex('#8a6420'), function () { form([[-112, -8, 8], [-110, -9, 9], [-88, -16, 16], [-86, -16, 16]], hex('#ffe3a0'), function (x, y, s) { return y > -88 || y < -110 ? 0.8 : s < 0.2 ? 1 : s > 0.75 ? 0.9 : 1.35; }); });
    }
  };
  function paintTop(i0, j0, w, h, c) { // on the counter top, 32 high
    for (var i = i0; i < i0 + w; i++) for (var j = j0; j < j0 + h; j++) { var u = i - 16, v = j - 15; dot(u - v, Math.floor((u + v) / 2) - 32, c); dot(u - v + 1, Math.floor((u + v) / 2) - 32, c); }
  }
  function arm(c, g) {
    prism(c, 4, 0, 3, 13, 27, { top: function (i) { return tone(g, i < 3 ? 1.25 : 1.08); }, left: tone(g, 0.95), right: function (i, k) { return k > 20 ? tone(g, 0.8) : tone(g, (i + k) % 9 === 0 ? 0.5 : 0.62); } });
  }
  function cabinet() {
    prism(0, -2, 0, 16, 12, 28, wood(OAK, 8));
    drawer(0, -2, 0, 16, 12, -1, 1, 2, 15, 24, hex('#b87f45')); drawer(0, -2, 0, 16, 12, -1, 16, 2, 15, 24, hex('#b87f45'));
    layer(INK, function () { prism(0, -2, 28, 16, 13, 4, { top: function (i, j) { return tone(hex('#dfe3df'), 0.96 + 0.05 * rnd(i >> 1, j)); }, left: hex('#b9bfbb'), right: hex('#8f9692') }); });
  }
  function lampSmall(x, y, color) {
    layer(INK, function () { ball(x, y + 8, 5, 2, color); });
    limb([[x, y + 7], [x - 3, y - 4], [x + 4, y - 13]], 2, 2, tone(color, 0.8));
    layer(INK, function () { form([[y - 17, x + 3, x + 8], [y - 12, x + 1, x + 13], [y - 9, x + 3, x + 14]], color); });
    rect(x + 4, y - 8, 9, 2, hex('#fff2b8'));
  }
  function blendUp(x, y) { for (var i = 0; i < 3; i++) { var a = Math.floor(x + (i % 2)) + S.ax, b = y - i + S.ay; if (b >= 0) S.d[b * S.w + a] = 0x99ffffff; } }

  // ---- avatars -------------------------------------------------------------------------------------------------------
  // Drawn facing the lower right (or the upper right when o.back); the other two directions are mirrored.
  var SKIN = ['#f7d3b0', '#eab88c', '#c98d5f', '#8f5d3b', '#6d4630'], HAIR = ['#2f2220', '#6b3f22', '#b8742f', '#e8bf55', '#b8402c', '#5d3a86', '#3f7f9a', '#e9e4da', '#d9689a'];
  var PANTS = ['#3f5480', '#3b3a44', '#6b5a42', '#4d6b52', '#7a3f3f'], SHOES = ['#f1ede4', '#2b2a30', '#c9483a', '#5a3b26'];
  function bits(look, n, size) { return Math.floor(rnd(look, n * 77 + 5) * size); }

  function avatar(look, color, boss, o) {
    var shirt = hex(color), skin = hex(SKIN[bits(look, 1, 5)]), hair = hex(HAIR[bits(look, 2, 9)]), style = [0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 6, 6, 7, 7, 8, 9][bits(look, 3, 17)], top = bits(look, 4, 5), extra = bits(look, 5, 7);
    var pants = hex(PANTS[bits(look, 6, 5)]), shoe = hex(SHOES[bits(look, 7, 4)]), skirt = !boss && (style === 1 || style === 2 || style === 5 || style === 6) && bits(look, 8, 2);
    var sleeve = boss || top === 1 || top === 3, line = tone(skin, 0.42);
    if (boss) { skin = hex(SKIN[1]); line = tone(skin, 0.42); hair = hex('#4a2f22'); style = 0; extra = 9; top = 9; pants = hex('#33323c'); shoe = hex('#2b2320'); }
    var hs = o.seat || 0, D = o.sit ? 30 - hs : 0, bob = o.step % 2 ? -1 : 0;
    function up(y) { return y + D + bob; }
    function limbs(list, w0, w1, c, l) { layer(l || tone(c, 0.38), function () { limb(list, w0, w1, c); }); }
    function foot(x, y) {
      layer(tone(shoe, 0.3), function () {
        if (o.back) form([[y - 6, x - 3, x + 4], [y - 3, x - 4, x + 5], [y, x - 4, x + 4]], shoe); else form([[y - 6, x - 4, x + 2], [y - 4, x - 4, x + 5], [y - 2, x - 4, x + 8], [y, x - 4, x + 8]], shoe);
        for (var i = -4; i <= (o.back ? 4 : 8); i++) dot(x + i, y, tone(shoe, shoe === hex(SHOES[0]) ? 0.7 : 1.7));
      });
    }

    // legs
    function legs() {
      var cloth = skirt ? skin : pants;
      if (o.sit) {
        var H = -hs - 5;
        [[6, -3], [-4, 2]].forEach(function (s) {
          foot(s[0] + 16, s[1] + 8);
          limbs([[s[0] + 15, H + s[1] + 9], [s[0] + 15, s[1] + 2]], 8, 6, cloth);
          limbs([[s[0] - 2, H + s[1]], [s[0] + 14, H + s[1] + 8]], 10, 9, skirt ? shirt : pants);
        });
        return;
      }
      var stride = o.step === 1 ? 7 : o.step === 3 ? -7 : 0, u = o.back ? -0.5 : 0.5;
      [[5, -3, -stride], [-5, 1, stride]].forEach(function (s) {
        var x = s[0] + s[2], y = s[1] + Math.round(s[2] * u) - (s[2] < 0 ? 2 : 0);
        foot(x, y);
        limbs([[s[0], -33 + bob], [s[0] + s[2] * 0.6, -18], [x, y - 5]], 9, 7, cloth);
      });
      if (skirt) layer(tone(pants, 0.35), function () { form([[-41 + bob, -9, 9], [-24 + bob, -14, 13], [-22 + bob, -13, 11]], pants, function (x, y, s, k) { return (x + 40) % 6 === 0 ? 0.7 : k; }); });
    }
    function hand(x, y) { layer(line, function () { ball(x, y, 3, 3, skin); }); }
    function armTo(near, elbow, end) {
      var from = near ? [-11, up(-54)] : [10, up(-55)];
      hand(end[0], end[1]);
      limbs([elbow, end], 6, 5, sleeve ? shirt : skin, sleeve ? 0 : line);
      limbs([from, elbow], 8, 7, shirt);
      if (!sleeve) limbs([elbow, [elbow[0] + (end[0] - elbow[0]) * 0.2, elbow[1] + (end[1] - elbow[1]) * 0.2]], 6, 6, skin, 0);
    }
    function farArm() {
      if (o.book) return armTo(false, [14, up(-44)], [17, up(-43)]);
      if (o.type) return armTo(false, [13, up(-45)], [23, up(-42) - (o.type === 2 ? 2 : 0)]);
      if (o.play) return armTo(false, [15, up(-47)], [20, up(-52) - (o.play === 2 ? 2 : 0)]);
      if (o.sit) return armTo(false, [13, up(-44)], [16, up(-36)]);
      armTo(false, [13, up(-45)], [13 - swing, up(-35)]);
    }
    function nearArm() {
      if (o.wave) return armTo(true, [-21, up(-60)], [-24 + o.wave * 2, up(-80)]);
      if (o.book) return armTo(true, [-12, up(-43)], [3, up(-39)]);
      if (o.bat) { bat = [7, up(-50) - o.bat * 3]; return armTo(true, [-10, up(-43)], [3, up(-45) - o.bat * 3]); }
      if (o.type) return armTo(true, [-10, up(-43)], [6, up(-36) - (o.type === 1 ? 2 : 0)]);
      if (o.cup) { mugAt = [3, up(-48)]; return armTo(true, [-13, up(-43)], [0, up(-47)]); }
      if (o.sit) return armTo(true, [-12, up(-43)], [2, up(-34)]);
      armTo(true, [-14, up(-44)], [-13 + swing, up(-33)]);
    }
    var swing = o.step === 1 ? -5 : o.step === 3 ? 5 : 0, mugAt = null, bat = null;

    function torso() {
      layer(tone(shirt, 0.34), function () {
        form([[up(-60), -6, 6], [up(-58), -10, 9], [up(-50), -11, 10], [up(-40), -9, 9], [up(-31), -9, 9]], shirt, function (x, y, s, k) { return y === up(-32) ? 0.7 : k; });
      });
      function p(x, y, w, h, c) { rect(x, up(y), w, h, c); }
      if (o.back) { if (top === 1) layer(tone(shirt, 0.34), function () { form([[up(-61), -7, 7], [up(-56), -8, 8], [up(-52), -4, 4]], tone(shirt, 0.9)); }); return; }
      if (boss) { // blazer, shirt and tie
        layer(0, function () { form([[up(-60), -1, 7], [up(-46), 2, 5], [up(-42), 3, 4]], WHITE); });
        p(3, -60, 2, 3, hex('#b3372e')); p(2, -57, 4, 10, hex('#b3372e')); p(3, -47, 2, 3, hex('#b3372e'));
        p(-3, -60, 2, 4, tone(shirt, 0.6)); p(-1, -56, 2, 5, tone(shirt, 0.6)); p(1, -51, 2, 6, tone(shirt, 0.6)); p(7, -58, 1, 8, tone(shirt, 0.5)); p(3, -40, 2, 2, GOLD); p(-7, -51, 4, 1, WHITE);
      } else if (top === 0) { p(-1, -60, 7, 2, skin); p(0, -52, 7, 7, tone(shirt, 1.6)); p(2, -50, 3, 3, tone(shirt, 0.55)); }
      else if (top === 1) { // hoodie
        layer(tone(shirt, 0.34), function () { form([[up(-62), -7, 9], [up(-58), -8, 9], [up(-56), -4, 7]], tone(shirt, 0.88)); });
        p(1, -56, 1, 8, WHITE); p(6, -56, 1, 7, WHITE); layer(tone(shirt, 0.4), function () { form([[up(-43), -3, 7], [up(-36), -5, 8]], tone(shirt, 0.92)); });
      } else if (top === 2) { p(-1, -60, 7, 2, skin); [-54, -47, -40].forEach(function (y) { for (var x = -10; x < 10; x++) { blend(x, up(y), WHITE, 0.75); blend(x, up(y + 1), WHITE, 0.75); blend(x, up(y + 2), WHITE, 0.55); } }); }
      else if (top === 3) { // open jacket
        layer(0, function () { form([[up(-59), -1, 6], [up(-33), 0, 7]], hex('#f4efe4')); }); p(-2, -58, 1, 26, tone(shirt, 0.45)); p(8, -57, 1, 24, tone(shirt, 0.45)); p(-7, -42, 4, 1, tone(shirt, 0.5));
      } else { p(-1, -60, 7, 3, WHITE); p(2, -57, 1, 14, tone(shirt, 0.6)); p(2, -54, 1, 1, WHITE); p(2, -49, 1, 1, WHITE); p(-7, -53, 5, 5, tone(shirt, 0.8)); }
    }

    // hair: strands and a shine band
    function hairForm(keys, c) {
      c = c || hair;
      var t0 = keys[0][0];
      form(keys, c, function (x, y, s, k) { return y > t0 + 4 + s * 5 && y < t0 + 7 + s * 5 && s > 0.16 && s < 0.6 ? 1.28 : k * ((x + (y >> 3) + 60) % 5 === 0 ? 0.84 : 1); });
    }
    function H(draw, c) { layer(tone(c || hair, 0.34), draw); }
    function y(v) { return up(v); }
    function dome(low) { return [[y(-99), -5, 5], [y(-97), -9, 9], [y(-94), -12, 12], [y(-90), -14, 13], [y(low), -14, 13]]; }
    function behind() { // hair that falls behind the shoulders
      if (style === 1) H(function () { hairForm([[y(-92), -14, 10], [y(-74), -18, 13], [y(-54), -18, 11], [y(-46), -15, 7], [y(-43), -11, 2]]); });
      if (style === 2) H(function () { hairForm([[y(-92), -14, 13], [y(-74), -18, 16], [y(-62), -18, 15], [y(-59), -14, 11]]); });
      if (style === 6) H(function () { limb([[-11, y(-88)], [-22, y(-82)], [-24, y(-68)], [-19, y(-54)]], 9, 3, hair); });
    }
    function head() {
      layer(line, function () { form([[up(-66), -4, 5], [up(-58), -4, 5]], tone(skin, 0.8)); });
      layer(line, function () { form([[y(-92), -7, 8], [y(-90), -10, 11], [y(-85), -12, 12], [y(-74), -12, 12], [y(-70), -11, 12], [y(-66), -8, 10], [y(-63), -3, 7]], skin, function (x, yy, s, k) { return s < 0.16 ? 0.9 : yy > y(-65) ? 0.86 : s > 0.94 ? 0.9 : 1; }); });
      if (o.back) return;
      function p(dx, dy, w, h, c) { rect(dx, y(dy), w, h, c); }
      var brow = tone(hair, 0.55), lip = tone(skin, 0.5);
      if (o.shut) { p(-2, -75, 5, 1, line); p(7, -75, 4, 1, line); p(-2, -74, 1, 1, line); p(10, -74, 1, 1, line); }
      else {
        p(-2, -79, 5, 1, INK); p(7, -79, 4, 1, INK);
        p(-2, -78, 4, 4, WHITE); p(7, -78, 3, 4, WHITE); p(0, -78, 2, 4, hex('#2a2430')); p(8, -78, 2, 4, hex('#2a2430')); p(0, -78, 1, 1, WHITE); p(8, -78, 1, 1, WHITE);
      }
      if (o.sad) { p(-2, -82, 3, 1, brow); p(1, -83, 2, 1, brow); p(7, -83, 2, 1, brow); p(9, -82, 2, 1, brow); } else { p(-2, -83, 5, 1, brow); p(7, -83, 4, 1, brow); }
      p(6, -75, 1, 3, tone(skin, 0.7)); p(5, -72, 2, 1, tone(skin, 0.6));
      blend(-4, y(-71), hex('#f0566a'), 0.35); [[-5, -72], [-4, -72], [-3, -72], [-5, -71], [-4, -71], [-3, -71], [10, -72], [11, -72], [10, -71]].forEach(function (q) { blend(q[0], y(q[1]), hex('#f0566a'), 0.28); });
      if (o.sad) { p(3, -68, 4, 1, lip); p(2, -67, 1, 1, lip); p(7, -67, 1, 1, lip); }
      else if (o.wave) { p(2, -69, 6, 1, lip); p(2, -68, 6, 2, hex('#7c2430')); p(3, -68, 4, 1, WHITE); }
      else { p(2, -68, 6, 1, lip); p(1, -69, 1, 1, lip); p(8, -69, 1, 1, lip); p(3, -67, 4, 1, tone(skin, 0.82)); }
    }
    function sweep() { H(function () { hairForm(dome(-88)); hairForm([[y(-88), -14, 13], [y(-86), -14, 9], [y(-84), -14, 3], [y(-83), -14, -3], [y(-78), -14, -8], [y(-71), -13, -9]]); }); }
    function ear() { layer(line, function () { form([[y(-78), -11, -8], [y(-72), -11, -8], [y(-70), -10, -9]], skin); }); }
    function hairFront() {
      if (o.back) {
        if (style === 9) return;
        H(function () { hairForm([[y(-99), -5, 5], [y(-97), -9, 9], [y(-94), -12, 12], [y(-90), -14, 13]].concat(
          style === 1 ? [[y(-72), -16, 15], [y(-56), -15, 14], [y(-49), -11, 11], [y(-46), -5, 6]] : style === 2 ? [[y(-68), -17, 16], [y(-62), -16, 15], [y(-60), -12, 11]] : [[y(-74), -14, 13], [y(-68), -11, 10], [y(-66), -7, 6]])); });
        if (style === 6) H(function () { limb([[0, y(-88)], [-2, y(-74)], [-1, y(-56)]], 9, 4, hair); });
      } else if (style === 1) H(function () { hairForm(dome(-87)); hairForm([[y(-87), -14, 2], [y(-82), -15, -4], [y(-60), -16, -9], [y(-54), -14, -10]]); hairForm([[y(-87), 7, 13], [y(-80), 11, 14], [y(-66), 12, 15]]); });
      else if (style === 2) H(function () { hairForm(dome(-84)); hairForm([[y(-84), -15, -6], [y(-66), -17, -9], [y(-62), -15, -10]]); hairForm([[y(-84), 11, 14], [y(-66), 12, 16]]); for (var x = -6; x < 12; x += 3) rect(x, y(-83), 2, 2, hair); });
      else if (style === 4) { ear(); H(function () { hairForm([[y(-94), -11, 11], [y(-88), -14, 13], [y(-86), -14, 12], [y(-80), -14, -9], [y(-74), -13, -10]]); [[-19, -92, -9], [-15, -102, -6], [-5, -106, -1], [5, -106, 3], [14, -101, 7], [17, -93, 9]].forEach(function (s) { limb([[s[2], y(-90)], [s[0], y(s[1])]], 9, 1.5, hair); }); [[-3, -83], [3, -84], [9, -85]].forEach(function (s) { limb([[s[0] - 1, y(-89)], [s[0], y(s[1])]], 5, 1.5, hair); }); }); }
      else if (style === 8 || style === 9) ear();
      else { if (style === 0 || style === 5) ear(); sweep(); }
      if (style === 3) [[-13, -78], [-15, -86], [-12, -94], [-5, -99], [4, -100], [11, -96], [14, -89], [-2, -91], [6, -92]].forEach(function (b) { H(function () { ball(b[0], y(b[1]), 6, 5, hair); }); });
      if (style === 5) H(function () { ball(-3, y(-104), 7, 6, hair); });
      if (style === 8) { // buzz cut and beard
        H(function () { form([[y(-94), -7, 8], [y(-91), -11, 11], [y(-86), -13, 12], [y(-84), -13, o.back ? 12 : -2], [y(-74), -13, o.back ? 12 : -9]], hair, function (x, yy, s, k) { return rnd(x, yy) > 0.7 ? 1.15 : k; }); });
        if (!o.back) layer(0, function () { form([[y(-72), -11, -6], [y(-69), -10, 10], [y(-66), -8, 9], [y(-62), -3, 7]], hair); rect(2, y(-68), 6, 1, tone(skin, 0.6)); });
      }
      if (boss) { // crown
        layer(hex('#6b4408'), function () { form([[y(-98), -10, 10], [y(-93), -11, 11]], GOLD); [[-10, -106], [-4, -103], [0, -109], [5, -103], [10, -106]].forEach(function (s) { limb([[s[0] * 0.9, y(-96)], [s[0], y(s[1])]], 5, 2, GOLD); }); });
        rect(-1, y(-97), 3, 3, hex('#d9364a')); rect(-8, y(-96), 2, 2, hex('#4fb0e0')); rect(7, y(-96), 2, 2, hex('#4fb0e0'));
      } else if (style === 7) { // beanie
        var knit = mix(shirt, hex('#2f2a38'), 0.45);
        H(function () { form([[y(-106), -3, 4], [y(-103), -9, 9], [y(-97), -13, 13], [y(-90), -15, 14]], knit, function (x, yy, s, k) { return (x + 60) % 4 === 0 ? 0.75 : k; }); }, knit);
        H(function () { form([[y(-91), -15, 14], [y(-85), -15, 14]], tone(knit, 1.25), function (x, yy, s, k) { return x % 3 === 0 ? 0.7 : k; }); }, knit); H(function () { ball(0, y(-108), 4, 4, tone(knit, 1.4)); }, knit);
      }
      if (extra === 0 && !o.back) { // glasses
        layer(0, function () { [[-4, 8], [6, 7]].forEach(function (g) { rect(g[0], y(-80), g[1], 1, INK); rect(g[0], y(-73), g[1], 1, INK); rect(g[0], y(-80), 1, 8, INK); rect(g[0] + g[1] - 1, y(-80), 1, 8, INK); }); rect(3, y(-78), 4, 1, INK); rect(-10, y(-78), 6, 1, INK); });
        blend(-2, y(-78), WHITE, 0.6);
      }
      if (extra === 1) { // headphones
        layer(INK, function () { limb([[-12, y(-80)], [-13, y(-94)], [-6, y(-102)], [4, y(-103)], [12, y(-95)]], 3, 3, hex('#5a6070')); });
        layer(INK, function () { form([[y(-84), -16, -9], [y(-82), -17, -8], [y(-73), -17, -8], [y(-71), -16, -9]], hex('#3a3f4c')); }); layer(0, function () { ball(-12, y(-77), 2, 3, shirt); });
      }
    }

    if (!o.back) behind();
    farArm();
    if (o.sit) { torso(); legs(); } else { legs(); torso(); }
    if (!o.wave) nearArm();
    head(); hairFront();
    if (o.wave) nearArm();
    if (mugAt) mug(mugAt[0] + 2, mugAt[1] + 1, WHITE);
    if (bat) layer(INK, function () { limb([[bat[0] - 4, bat[1] + 5], [bat[0], bat[1]]], 3, 3, hex('#c98f52')); ball(bat[0] + 2, bat[1] - 4, 5, 5, hex('#d9364a')); });
    if (o.book) { var bx = 9, by = up(-44); layer(INK, function () { form([[by - 7, bx - 9, bx - 1], [by + 5, bx - 8, bx]], hex('#c94f3d')); form([[by - 5, bx, bx + 8], [by + 7, bx, bx + 8]], hex('#b0402f')); }); }
  }

  // ---- the room ----------------------------------------------------------------------------------------------------------
  function wallDot(side, i, z, c) { dot(side < 0 ? -i - 1 : i, Math.floor((i + 1) / 2) - 1 - z, c); }
  function wallRect(side, i, z, w, h, c) { for (var n = 0; n < w; n++) for (var j = 0; j < h; j++) { var v = val(c, n, j); if (v) wallDot(side, i + n, z + j, v); } }
  function framed(side, i, z, w, h, frame, c) {
    wallRect(side, i - 1, z - 1, w + 2, h + 2, INK); wallRect(side, i, z, w, h, frame);
    wallRect(side, i + 4, z + 4, w - 8, h - 8, INK); wallRect(side, i + 5, z + 5, w - 10, h - 10, c);
  }
  var SKY = { night: ['#0e1636', '#2b3a72', '#0a0f26'], dusk: ['#5a4a8c', '#ffae6b', '#4a3357'], day: ['#59b4ea', '#d5f1ff', '#7f9fb8'] };
  function pane(side, i, z, w, h, time) {
    var s = SKY[time], a = hex(s[0]), b = hex(s[1]), city = hex(s[2]);
    wallRect(side, i - 5, z - 6, w + 10, 6, function (n, j) { return j === 0 ? INK : tone(hex(OAK), (side < 0 ? 0.8 : 1) * (j === 5 ? 1.2 : 0.9)); });
    wallRect(side, i - 1, z - 1, w + 2, h + 2, INK);
    wallRect(side, i, z, w, h, function (n, j) {
      if (n < 3 || j < 3 || n >= w - 3 || j >= h - 3 || n % Math.round(w / 3) < 2 || Math.abs(j - h * 0.62) < 1) return hex(n % 3 ? '#3b3f48' : '#555b66');
      var block = Math.floor((n + side * 3) / 9), roof = 9 + rnd(block, i + side) * h * 0.38;
      if (j < roof) return time !== 'day' && n % 3 === 1 && j % 4 === 1 && rnd(n, j + block) > (time === 'night' ? 0.4 : 0.6) ? hex('#ffd36b') : tone(city, 0.85 + 0.3 * rnd(block, 3));
      var glare = (n + j) % 46;
      if (time === 'night' && rnd(n * 3 + 1, j * 7) > 0.985) return WHITE;
      return tone(mix(b, a, j / h), glare > 3 && glare < 9 ? 1.16 : 1);
    });
    wallRect(side, i - 2, z + h - 10, w + 4, 12, function (n, j) { return j === 11 ? INK : j === 0 ? hex('#8f7a55') : tone(hex('#e9d9b4'), (side < 0 ? 0.88 : 1) * (j % 3 ? 1 : 0.88)); }); // roller blind
    [i - 12, i + w + 1].forEach(function (from) { // curtains
      wallRect(side, from, z - 10, 11, h + 14, function (n, j) { return n === 0 || n === 10 || j === 0 || j === h + 13 ? INK : tone(hex('#6f8a4f'), (side < 0 ? 0.85 : 1) * (n % 5 === 0 ? 0.68 : n % 5 === 2 ? 1.2 : 1)); });
    });
  }

  function room(R0, time) {
    var C = R0.C, R = R0.R, left = R * 32, right = C * 32, i, z, t;
    S = new Sheet(R0.W, R0.H, R0.ox, R0.oy - HH);
    var paper = hex('#e3cfa9'), plank = hex('#94603a');
    [[-1, left], [1, right]].forEach(function (w) {
      var side = w[0], k = side < 0 ? 0.84 : 1;
      for (i = 0; i < w[1]; i++) for (z = 0; z < WALL; z++) {
        var c;
        if (z < 6) c = tone(plank, (z === 5 ? 0.9 : 0.55) * k);
        else if (z < 40) c = i % 16 === 0 ? tone(plank, 0.5 * k) : tone(plank, k * ((i % 16 === 1 ? 1.12 : 0.94) + 0.1 * rnd(i, z >> 4) - (rnd(i, (z + i * 5 >> 4) + 9) > 0.86 ? 0.12 : 0)));
        else if (z < 45) c = tone(plank, k * [0.6, 1.02, 1.12, 1.24, 0.72][z - 40]);
        else { var row = Math.floor(z / 4), u = (i + row % 2 * 5) % 10; c = tone(paper, k * (z % 4 === 0 ? 0.88 : u === 0 ? 0.84 : u < 3 ? 1.03 : 0.98) * (z > WALL - 8 ? 0.9 : 1)); }
        if (i < 3) c = tone(c, 0.82);
        wallDot(side, i, z, c);
      }
      // the wall has thickness: light cap on top, a plain end towards us
      for (i = 0; i < w[1]; i++) for (z = 0; z <= CAP; z++) wallDot(side, i, WALL + z, z === CAP ? INK : z === 0 ? hex('#7f8488') : hex(side < 0 ? '#c4c8c9' : '#dfe2e2'));
      for (t = 0; t < CAP; t++) {
        var x = side < 0 ? -w[1] - t - 1 : w[1] + t, foot = Math.floor((w[1] + 1) / 2) - 1 - (t >> 1), z1 = WALL + CAP - t;
        for (z = 0; z <= z1; z++) dot(x, foot - z, z === 0 || z === z1 || t === CAP - 1 ? INK : z >= WALL ? hex(side < 0 ? '#c4c8c9' : '#dfe2e2') : z === WALL - 1 ? hex('#7f8488') : tone(plank, (side < 0 ? 0.95 : 0.55) * (z % 24 === 0 ? 0.6 : 1)));
      }
    });
    var plan = R0.decor;
    plan.windows.forEach(function (w) { pane(w[0], w[1], w[2], w[3], w[4], time); });
    var door = plan.door;
    // door
    wallRect(-1, door, 0, 46, 94, INK); wallRect(-1, door + 1, 0, 44, 93, tone(plank, 0.62)); wallRect(-1, door + 5, 0, 36, 88, INK);
    wallRect(-1, door + 6, 0, 34, 87, function (n, j) { return tone(hex('#b0683a'), 0.86 + 0.1 * rnd(n, j >> 4)); });
    [[10, 8, 26, 30], [10, 44, 26, 36]].forEach(function (p) { wallRect(-1, door + p[0], p[1], p[2], p[3], hex('#6e3d20')); wallRect(-1, door + p[0] + 1, p[1] + 1, p[2] - 2, p[3] - 2, function (n, j) { return j === 0 ? hex('#d08a55') : tone(hex('#a05c32'), 0.94 + 0.1 * rnd(n, j >> 4)); }); });
    wallRect(-1, door + 8, 40, 3, 6, GOLD); wallRect(-1, door + 8, 39, 3, 1, hex('#8a5a10'));
    wallRect(-1, door + 12, 97, 22, 10, INK); wallRect(-1, door + 13, 98, 20, 8, hex('#2f8f5b')); wallRect(-1, door + 16, 101, 14, 2, WHITE);
    // task board (its notes are live)
    var bo = plan.board; framed(-1, bo, 50, 96, 58, hex('#a9703f'), hex('#f4efe2')); [bo + 33, bo + 63].forEach(function (n) { wallRect(-1, n, 56, 1, 46, hex('#cdbf9f')); });
    [['#a89a8c', bo + 8], ['#4fb878', bo + 38], ['#eab03c', bo + 68]].forEach(function (h) { wallRect(-1, h[1], 96, 20, 4, hex(h[0])); });
    // poster of the crewtop bots
    var s = plan.poster, ps = -1;
    framed(ps, s, 72, 74, 44, hex('#e08a5f'), function (n, j) { return tone(hex('#2a1d1a'), j > 25 ? 1.05 : 1); });
    [[14, '#8aa8ff', 14], [31, '#e08a5f', 20], [50, '#7fd08f', 14]].forEach(function (p) { wallRect(ps, s + p[0], 80, 13, p[2], hex(p[1])); wallRect(ps, s + p[0] + 3, 87, 2, 3, INK); wallRect(ps, s + p[0] + 8, 87, 2, 3, INK); wallRect(ps, s + p[0] + 6, 80 + p[2], 1, 4, hex(p[1])); });
    [31, 37, 42].forEach(function (n) { wallRect(ps, s + n, 100, 2, 5, GOLD); });
    plan.signs.forEach(function (g) { sign(g[0], g[1], g[2], hex(g[3])); });
    floor(R0, time);
    return finish(S);
  }

  var FONT = { A: '0110 1001 1111 1001 1001', C: '0111 1000 1000 1000 0111', E: '1111 1000 1110 1000 1111', F: '1111 1000 1110 1000 1000', L: '1000 1000 1000 1000 1111', P: '1110 1001 1110 1000 1000', Y: '1001 1001 0111 0001 0110' };
  function sign(i, z, text, c) { // a neon sign on the right wall
    var w = text.length * 11 + 7;
    wallRect(1, i - 1, z - 1, w + 2, 20, INK); wallRect(1, i, z, w, 18, function (n, j) { return n < 2 || j < 2 || n >= w - 2 || j > 15 ? tone(c, 0.7) : hex('#241c2b'); });
    text.split('').forEach(function (ch, k) { FONT[ch].split(' ').forEach(function (row, y) { row.split('').forEach(function (b, x) { if (b === '1') wallRect(1, i + 5 + k * 11 + x * 2, z + 12 - y * 2, 2, 2, tone(c, 1.35)); }); }); });
  }

  function floor(R0, time) {
    var C = R0.C, R = R0.R, x, y, i, k, stone = hex('#d3d5ca');
    var lx = -R * 32, ly = R * 16;
    for (i = 0; i < C * 32; i++) { y = ly + Math.floor((i + 1) / 2); for (k = 0; k < 13; k++) dot(lx + i, y + k - 1, k === 12 ? INK : tone(hex('#9aa09a'), k < 3 ? 1.25 : i % 32 === 0 ? 0.6 : 0.88)); }
    for (i = 0; i < R * 32; i++) { x = lx + C * 32 + i; y = ly + C * 16 - Math.floor((i + 1) / 2); for (k = 0; k < 13; k++) dot(x, y + k - 1, k === 12 ? INK : tone(hex('#9aa09a'), k < 3 ? 1 : i % 32 === 0 ? 0.45 : 0.62)); }
    var SIZE = { desk: [0.8, 0.5], boss: [0.95, 0.5], lamp: [0.3, 0.3], cafe: [0.42, 0.42], stool: [0.25, 0.25], planter: [0.36, 0.55], side: [0.35, 0.35], pong: [0.55, 0.95], glass: 0, divider: 0, podrug: 0, bed: 0 };
    var solidThings = R0.things.filter(function (t) { return SIZE[t.kind] !== 0; }).map(function (t) { return [t.c, t.r].concat(SIZE[t.kind] || [0.55, 0.52]); });
    var beam = time === 'night' ? 0 : time === 'dusk' ? 0.2 : 0.16, warm = hex(time === 'dusk' ? '#ffb070' : '#fff6cf'), g = hex('#87945c'), cream = hex('#e6dcc3'), lamps = R0.things.filter(function (t) { return t.kind === 'lamp'; });
    for (y = 0; y < (C + R) * 16; y++) for (x = -R * 32; x < C * 32; x++) {
      var c = (y + 0.5 + (x + 0.5) / 2) / 32, r = (y + 0.5 - (x + 0.5) / 2) / 32;
      if (c < 0 || r < 0 || c >= C || r >= R) continue;
      var fc = c % 1, fr = r % 1, u = Math.floor(c * 32), v = Math.floor(r * 32), col;
      var type = 'stone', z0 = null;
      for (i = 0; i < R0.zones.length; i++) { var q = R0.zones[i]; if (c >= q[0] && r >= q[1] && c < q[2] && r < q[3]) { type = q[4]; z0 = q; break; } }
      if (type === 'stone') {
        var m = Math.sin(c * 2.6 + Math.sin(r * 3.1) * 1.4) + Math.sin(r * 4.7 + c * 1.3 + Math.sin(c * 5) * 0.8);
        col = tone(stone, 0.97 + 0.022 * m + 0.05 * rnd(Math.floor(c), Math.floor(r) + 40));
        if (fc < 0.04 || fr < 0.04) col = tone(stone, 0.8); else if (fc < 0.075 || fr < 0.075) col = tone(stone, 1.35);
      } else if (type === 'wood' || type === 'dark') { // boards along c
        var row = v >> 3, off = u + Math.floor(rnd(row, 7) * 90), board = Math.floor(off / 90), base = hex(type === 'wood' ? '#c4915c' : '#7d5034');
        col = v % 8 === 0 || off % 90 === 0 ? tone(base, 0.66) : tone(base, 0.88 + 0.16 * rnd(board, row) + (rnd(u >> 3, v) > 0.8 ? -0.07 : 0.02));
      } else if (type === 'check') {
        col = (Math.floor(c * 2) + Math.floor(r * 2)) % 2 ? hex('#f1e7d2') : hex('#c9694a');
        if (c * 2 % 1 < 0.06 || r * 2 % 1 < 0.06) col = tone(col, 0.82); else if (c * 2 % 1 < 0.12 || r * 2 % 1 < 0.12) col = tone(col, 1.25);
      } else if (type === 'arcade') {
        col = tone(hex('#332c52'), 0.95 + 0.1 * rnd(u >> 1, v >> 1)); var st = rnd(u >> 3, v >> 3); if (st > 0.84 && u % 8 < 3 && v % 8 < 3) col = hex(['#ff7a9a', '#6fe0d0', '#ffd34d'][Math.floor(st * 100) % 3]);
      } else { // rug with a border
        var ed = Math.min(c - z0[0], r - z0[1], z0[2] - c, z0[3] - r), rc = type === 'red' ? hex('#a5493c') : g;
        col = ed < 0.035 ? tone(rc, 0.45) : ed > 0.2 && ed < 0.27 ? cream : ed > 0.32 && ed < 0.36 ? tone(rc, 0.6) : tone(rc, ((u + v) % 4 < 2 ? 1 : 0.93) + 0.05 * rnd(u, v));
      }
      var mat = Math.min(c - 0.08, 0.92 - c, r - (R - 2) - 0.05, R - 1.05 - r);
      if (mat >= 0) col = mat < 0.06 ? hex('#4a3626') : tone(hex('#a87d4a'), 0.85 + 0.25 * rnd(u, v));
      if (beam) for (i = 0; i < R0.decor.windows.length; i++) { // sunlight through the windows of the right wall
        var win = R0.decor.windows[i]; if (win[0] < 0) continue;
        var sun = (c + r * 0.28 - win[1] / 32) * 96 / win[2]; if (sun > 0.05 && sun < 2.95 && r < 5 && sun % 1 > 0.06) col = mix(col, warm, beam * (1.2 - r / 5));
      }
      if (c < 0.3 || r < 0.3) col = tone(col, 0.86 + 0.45 * Math.min(c, r));
      for (i = 0; i < solidThings.length; i++) { var t = solidThings[i], dc = Math.abs(c - t[0] - 0.5 - 0.08), dr = Math.abs(r - t[1] - 0.5 - 0.06); if (dc < t[2] && dr < t[3]) { col = tone(col, 0.72); break; } }
      if (time !== 'day') for (i = 0; i < lamps.length; i++) { var lx2 = c - lamps[i].c - 0.3, ly2 = r - lamps[i].r - 0.9, d2 = lx2 * lx2 + ly2 * ly2; if (d2 < 3.6) col = mix(col, hex('#ffd98a'), 0.32 * (1 - d2 / 3.6)); }
      dot(x, y, col);
    }
  }

  // ---- what office.js uses ------------------------------------------------------------------------------------------------
  var FRAMES = { rack: 4, tank: 32, arcade: 24, coffee: 16 };
  window.crewtopArt = {
    HW: 32, HH: HH, WALL: WALL, CAP: CAP,
    room: room,
    thing: function (kind, n, frame, color, flip) {
      var f = FRAMES[kind] ? frame % FRAMES[kind] : 0, wide = kind === 'podrug';
      return picture([kind, n, f, color || '', flip ? 1 : 0].join(), wide ? 200 : 150, wide ? 110 : 190, wide ? 100 : 75, wide ? 55 : 145, function () { DRAW[kind]({ n: n || 0, f: f, color: color, boss: n === 'boss' }); }, { flip: flip, line: kind !== 'glass' && !wide });
    },
    ball: function () { return picture('ball', 12, 12, 6, 6, function () { ball(0, 0, 2, 2, WHITE); }); },
    avatar: function (look, color, boss, pose) {
      return picture('a' + JSON.stringify([look, color, boss, pose]), 104, 146, 52, 122, function () { avatar(look, color, boss, pose); }, { flip: pose.flip, shadow: pose.sit ? null : [0, 0, 15, 6] });
    },
    cat: function (walk, frame, flip) {
      return picture(['cat', walk, frame, flip].join(), 60, 50, 30, 38, function () {
        var c = hex('#eda04f'), l = hex('#6b3a10'), s = frame % 2 ? 1 : -1;
        function stripes(list) { list.forEach(function (q) { rect(q[0], q[1], 2, q[2], tone(c, 0.72)); }); }
        if (walk) {
          layer(l, function () { limb([[-11, -11], [-17, -17], [-16, -25]], 3, 2, c); });
          [[-8, s], [6, s], [-5, -s], [9, -s]].forEach(function (p) { layer(l, function () { limb([[p[0], -8], [p[0] + p[1] * 2, -1]], 4, 3, c); }); });
          layer(l, function () { form([[-14, -10, 8], [-12, -12, 11], [-7, -12, 11], [-5, -9, 9]], c); }); stripes([[-7, -14, 4], [-2, -14, 4], [3, -14, 4]]);
          layer(l, function () { limb([[7, -22], [6, -27]], 5, 1.5, c); limb([[15, -21], [17, -26]], 5, 1.5, c); ball(12, -18, 7, 6, c); }); rect(11, -19, 2, 3, INK); rect(16, -18, 2, 3, INK); rect(14, -15, 2, 1, hex('#e0566a')); rect(12, -14, 6, 2, hex('#fff0dc'));
        } else {
          var b = frame % 2;
          layer(l, function () { form([[-13 - b, -8, 8], [-10 - b, -13, 13], [-3, -15, 14], [2, -12, 11]], c); }); stripes([[-7, -13, 5], [-2, -14, 5], [3, -13, 4]]);
          layer(l, function () { limb([[-13, -1], [-4, 3], [6, 2]], 4, 3, tone(c, 0.92)); });
          layer(l, function () { limb([[5, -9], [4, -13]], 5, 1.5, c); limb([[14, -8], [16, -12]], 5, 1.5, c); ball(10, -5, 7, 5, c); }); rect(6, -5, 3, 1, INK); rect(12, -5, 3, 1, INK); rect(10, -3, 1, 1, hex('#e0566a'));
        }
      }, { flip: flip, shadow: [0, 0, 14, 5] });
    },
    cloud: function (frame) {
      return picture('cloud' + frame % 6, 50, 50, 25, 30, function () {
        layer(hex('#33323c'), function () { ball(-9, -4, 8, 6, hex('#8d8f9e')); ball(8, -4, 9, 6, hex('#8d8f9e')); ball(-1, -9, 10, 8, hex('#a5a8b8')); });
        [-11, -4, 4, 11].forEach(function (x, n) { rect(x, 5 + (frame * 2 + n * 5) % 12, 1, 4, hex('#7fc4ff')); });
        if (frame % 6 < 2) [[0, 2], [-2, 6], [1, 6], [-1, 11]].forEach(function (p, n) { rect(p[0], p[1], n === 1 ? 4 : 3, 4, hex('#ffe04d')); });
      }, { line: false });
    },
    sleep: function (frame) {
      return picture('zzz' + frame % 3, 40, 44, 6, 40, function () {
        [[0, 0, 4], [9, -11, 5], [19, -24, 7]].slice(0, frame % 3 + 1).forEach(function (q) {
          var n = q[2];
          layer(hex('#5a4408'), function () { rect(q[0], q[1] - n, n, 2, hex('#ffe66b')); rect(q[0], q[1], n, 2, hex('#ffe66b')); for (var i = 0; i < n; i++) rect(q[0] + n - 1 - i, q[1] - n + 1 + i, 2, 1, hex('#ffe66b')); });
        });
      }, { line: false });
    },
    plane: function (flip) {
      return picture('plane' + flip, 40, 30, 20, 15, function () { form([[-6, -14, -8], [-3, -11, 2], [0, -7, 14]], WHITE); form([[0, -7, 14], [3, -5, 6], [6, -4, -1]], hex('#b9c6dc')); }, { flip: flip });
    },
    cursor: function () {
      return picture('cursor', 70, 40, 35, 20, function () {
        for (var X = -32; X < 32; X++) { var u = upper(16, 16, X), l = lower(16, 16, X); for (var Y = u; Y < l; Y++) dot(X, Y, Y < u + 2 || Y > l - 3 ? hex('#ffb27a') : 0x55ffb27a); }
      }, { line: false });
    },
    // live parts of the walls; the floor point of these pictures is the back corner of the room
    notes: function (list) { // [column, colour]
      return picture('notes' + JSON.stringify(list), 110, 150, 106, 95, function () {
        var count = [0, 0, 0];
        list.forEach(function (n) {
          var k = count[n[0]]++, i = 8 + n[0] * 30 + k % 2 * 11, z = 84 - Math.floor(k / 2) * 11;
          if (k > 5) return;
          wallRect(-1, i, z, 9, 9, tone(hex(n[1]), 0.6)); wallRect(-1, i, z + 1, 8, 8, hex(n[1])); wallRect(-1, i + 1, z + 5, 5, 1, tone(hex(n[1]), 0.6)); wallRect(-1, i + 1, z + 3, 4, 1, tone(hex(n[1]), 0.6));
        });
      }, { line: false });
    },
    clock: function (at, hours, minutes) {
      return picture(['clock', hours, minutes].join(), 30, 60, 4, 50, function () {
        function P(i, z, c) { dot(i, Math.floor((i + at + 1) / 2) - Math.floor((at + 1) / 2) - z, c); }
        for (var i = 0; i < 21; i++) for (var z = 0; z < 25; z++) { var d = (i - 10) * (i - 10) / 100 + (z - 12) * (z - 12) / 144; if (d <= 1.02) P(i, z, d > 0.78 ? INK : d > 0.62 ? hex('#c9a03c') : hex('#fffaf0')); }
        [[10, 5], [10, 19], [5, 12], [15, 12]].forEach(function (m) { P(m[0], m[1], INK); });
        [[(hours % 12 + minutes / 60) / 12, 5], [minutes / 60, 8]].forEach(function (h) { for (var n = 0; n <= h[1]; n += 0.5) P(Math.round(10 + Math.sin(h[0] * 6.2832) * n * 0.85), Math.round(12 + Math.cos(h[0] * 6.2832) * n), h[1] > 5 ? hex('#c9483a') : INK); });
      }, { line: false });
    }
  };
})();
