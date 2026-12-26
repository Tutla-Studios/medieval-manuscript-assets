'use strict';
// Medieval map and art maker. One canvas, a scene of plain objects, no libraries.
// Objects share x, y (centre), s (scale), r (rotation), fx (flip), o (opacity); points of strokes and areas are
// stored relative to (x, y), so moving, scaling and rotating work the same way for every kind.
(() => {
const D = document, $ = s => D.querySelector(s), $$ = s => [...D.querySelectorAll(s)];
const el = (t, p = {}, ...k) => { const n = Object.assign(D.createElement(t), p); n.append(...k.filter(x => x != null)); return n; };
const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), lerp = (a, b, t) => a + (b - a) * t, TAU = Math.PI * 2;
const fold = s => s.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const rng = seed => () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
const newSeed = () => Math.random() * 2 ** 31 | 0;
const SCRIPT = D.currentScript, SITE = 'medieval.tutla.net';

// ---------------------------------------------------------------- library data
let LIB = null, BY = new Map();
const A = i => BY.get(i);
const thumbUrl = a => `/thumbs/${a.stem}.webp`, viewUrl = a => a.v ? `/preview/${a.stem}.webp` : `/files/${a.stem}.png`, pngUrl = a => `/files/${a.stem}.png`;
async function loadLib() {
  const r = await fetch(SCRIPT.dataset.lib); const j = await r.json();
  LIB = { cats: j.cats, labels: j.labels, src: j.sources, list: [] };
  for (const [id, stem, c, l, w, h, v, si, name] of j.assets) {
    const a = { id, stem, cat: j.cats[c][0], catName: j.cats[c][1], label: j.labels[l][0], type: j.labels[l][1], w, h, v, si, name: name || j.labels[l][1] };
    a.words = fold(`${a.name} ${a.type} ${a.label.replace(/-/g, ' ')} ${a.catName} ${j.sources[si][0]} ${j.sources[si][3]}`);
    LIB.list.push(a); BY.set(id, a);
  }
}
const credit = a => { const s = LIB.src[a.si]; return `${s[0]} (${s[1]}). ${s[2]}. ${s[4]}, via Wikimedia Commons: ${s[3]}`; };

// images: the preview for the editor, the full PNG on demand for big exports
const IMG = new Map(), FULL = new Map();
function image(a, full = false) {
  const m = full ? FULL : IMG; let rec = m.get(a.id);
  if (!rec) {
    const im = new Image(); im.crossOrigin = 'anonymous'; im.decoding = 'async';
    rec = { im, ok: false, p: null }; m.set(a.id, rec);
    rec.p = new Promise(res => { im.onload = () => { rec.ok = true; res(rec); dirty(); }; im.onerror = () => { rec.bad = true; res(rec); }; });
    im.src = full ? pngUrl(a) : viewUrl(a);
  }
  return rec;
}
// a small alpha mask per cutout, so clicks pass through the empty parts of a picture
const MASK = new Map();
function mask(a) {
  let m = MASK.get(a.id); if (m !== undefined) return m;
  const rec = IMG.get(a.id); if (!rec || !rec.ok) return null;
  try {
    const k = Math.min(1, 96 / Math.max(a.w, a.h)), w = Math.max(1, Math.round(a.w * k)), h = Math.max(1, Math.round(a.h * k));
    const c = el('canvas', { width: w, height: h }), x = c.getContext('2d', { willReadFrequently: true }); x.drawImage(rec.im, 0, 0, w, h);
    const d = x.getImageData(0, 0, w, h).data; m = { w, h, d };
  } catch { m = false; }
  MASK.set(a.id, m); return m;
}

// ---------------------------------------------------------------- document
const PAPERS = {
  parchment: { name: 'Parchment', base: '#e8d3a3', spot: '#b98d4f', light: '#f6e8c6' },
  vellum: { name: 'Vellum', base: '#f2e6c9', spot: '#c9a76e', light: '#fbf4e2' },
  aged: { name: 'Old map', base: '#d7b97f', spot: '#8f6430', light: '#ecd7a6' },
  linen: { name: 'Linen', base: '#f5f0e4', spot: '#d2c6aa', light: '#fffdf7' },
  gold: { name: 'Gold leaf', base: '#d7ad4f', spot: '#9b6f1e', light: '#f3d486' },
  royal: { name: 'Royal blue', base: '#1d3173', spot: '#0f1a45', light: '#2c4896', dark: true },
  night: { name: 'Ink black', base: '#1b1d27', spot: '#08090d', light: '#2a2d3b', dark: true },
  oxblood: { name: 'Oxblood', base: '#6b1f1a', spot: '#3a0e0b', light: '#8a2c24', dark: true },
  none: { name: 'Transparent', base: null },
};
const FRAMES = { none: 'No border', rule: 'Single line', double: 'Double line', map: "Mapmaker's border", manuscript: 'Painted manuscript', vines: 'Gilded vines', gothic: 'Gothic tracery' };
const SIZES = [
  ['map', 'Map, landscape', 2400, 1600], ['page', 'Page, portrait', 1600, 2200], ['square', 'Square post', 2048, 2048],
  ['hd', 'Video thumbnail', 1920, 1080], ['banner', 'Wide banner', 3000, 1000], ['phone', 'Phone wallpaper', 1170, 2532], ['pin', 'Pinterest pin', 1000, 1500],
];
let doc, sel = [], uid = 1;
const blank = (w = 2400, h = 1600) => ({ v: 1, w, h, paper: 'parchment', age: .45, frame: 'double', seed: newSeed(), title: '', objs: [] });
const dark = () => !!PAPERS[doc.paper]?.dark;
const INK = () => dark() ? '#f1e3c0' : '#2e1f12';
const paintBlend = () => dark() ? 'source-over' : 'multiply';
function add(o) { o.id = uid++; Object.assign(o, { x: o.x ?? doc.w / 2, y: o.y ?? doc.h / 2, s: o.s ?? 1, r: o.r ?? 0, o: o.o ?? 1 }); doc.objs.push(o); return o; }
const touch = o => { o._v = (o._v || 0) + 1; };
const strip = o => { const c = {}; for (const k in o) if (k[0] !== '_') c[k] = o[k]; return c; };
const serial = () => JSON.stringify({ ...doc, objs: doc.objs.map(strip) });
function loadDoc(json) {
  const d = typeof json === 'string' ? JSON.parse(json) : json;
  if (!d || !Array.isArray(d.objs) || !(d.w > 0) || !(d.h > 0)) throw new Error('not a design');
  d.w = clamp(Math.round(d.w), 200, 6000); d.h = clamp(Math.round(d.h), 200, 6000);
  if (!PAPERS[d.paper]) d.paper = 'parchment'; if (!FRAMES[d.frame]) d.frame = 'none';
  d.objs = d.objs.filter(o => o && KINDS[o.t] && (o.t !== 'img' || BY.has(o.a)));
  doc = d; uid = 1; for (const o of doc.objs) o.id = uid++;
  sel = []; paperCache = null; fit(); ui.page(); ui.layers(); ui.inspect(); dirty();
}

// ---------------------------------------------------------------- history and saving
let hist = [], hi = -1, saveT = 0;
function commit() {
  const s = serial(); if (hist[hi] === s) return;
  hist = hist.slice(0, hi + 1); hist.push(s); if (hist.length > 80) hist.shift(); hi = hist.length - 1;
  clearTimeout(saveT); saveT = setTimeout(() => { try { localStorage.setItem('tutla-maker', s); } catch {} }, 600);
  ui.layers(); ui.undo();
}
function step(d) {
  if (hi + d < 0 || hi + d >= hist.length) return;
  hi += d; const keep = sel.map(o => o.id); loadDoc(hist[hi]); sel = doc.objs.filter(o => keep.includes(o.id));
  try { localStorage.setItem('tutla-maker', hist[hi]); } catch {}
  ui.inspect(); ui.undo(); dirty();
}
const b64 = { enc: u => btoa(String.fromCharCode(...u)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''), dec: s => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0)) };
async function pack(text) {
  const bytes = new TextEncoder().encode(text);
  if (!window.CompressionStream) return 'j' + b64.enc(bytes);
  const out = await new Response(new Blob([bytes]).stream().pipeThrough(new CompressionStream('deflate-raw'))).arrayBuffer();
  const u = new Uint8Array(out); let s = ''; for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode(...u.subarray(i, i + 0x8000));
  return 'z' + btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}
async function unpack(s) {
  const bytes = b64.dec(s.slice(1));
  if (s[0] === 'j') return new TextDecoder().decode(bytes);
  return await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).text();
}
// share links round the numbers, which keeps them short
const tidy = () => JSON.stringify({ ...doc, objs: doc.objs.map(o => { const c = strip(o); delete c.id; for (const k in c) { if (typeof c[k] === 'number' && k !== 'seed' && k !== 'a') c[k] = Math.round(c[k] * 1000) / 1000; if (k === 'pts') c.pts = c.pts.map(Math.round); } return c; }) });

// ---------------------------------------------------------------- drawing helpers
function trace(x, p, closed) {
  const n = p.length / 2; if (n < 2) return;
  if (n === 2) { x.moveTo(p[0], p[1]); x.lineTo(p[2], p[3]); if (closed) x.closePath(); return; }
  const mx = i => (p[2 * (i % n)] + p[2 * ((i + 1) % n)]) / 2, my = i => (p[2 * (i % n) + 1] + p[2 * ((i + 1) % n) + 1]) / 2;
  if (closed) { x.moveTo(mx(0), my(0)); for (let i = 1; i <= n; i++) x.quadraticCurveTo(p[2 * (i % n)], p[2 * (i % n) + 1], mx(i), my(i)); x.closePath(); }
  else { x.moveTo(p[0], p[1]); for (let i = 1; i < n - 1; i++) x.quadraticCurveTo(p[2 * i], p[2 * i + 1], mx(i), my(i)); x.lineTo(p[2 * n - 2], p[2 * n - 1]); }
}
// dense points along the smoothed line, for tapering and offsets
function dense(p, closed, step = 4) {
  const n = p.length / 2; if (n < 2) return p.slice();
  let q = p.slice();
  for (let it = 0; it < 3; it++) { // Chaikin
    const m = q.length / 2, r = closed ? [] : [q[0], q[1]];
    for (let i = 0; i < (closed ? m : m - 1); i++) {
      const ax = q[2 * i], ay = q[2 * i + 1], bx = q[2 * ((i + 1) % m)], by = q[2 * ((i + 1) % m) + 1];
      r.push(ax * .75 + bx * .25, ay * .75 + by * .25, ax * .25 + bx * .75, ay * .25 + by * .75);
    }
    if (!closed) r.push(q[q.length - 2], q[q.length - 1]); q = r;
  }
  const out = [q[0], q[1]]; let lx = q[0], ly = q[1];
  for (let i = 2; i < q.length; i += 2) { const d = Math.hypot(q[i] - lx, q[i + 1] - ly); if (d >= step || i === q.length - 2) { out.push(q[i], q[i + 1]); lx = q[i]; ly = q[i + 1]; } }
  return out;
}
function normals(p) {
  const n = p.length / 2, nx = new Float32Array(n), ny = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const a = Math.max(0, i - 1), b = Math.min(n - 1, i + 1), dx = p[2 * b] - p[2 * a], dy = p[2 * b + 1] - p[2 * a + 1], l = Math.hypot(dx, dy) || 1;
    nx[i] = -dy / l; ny[i] = dx / l;
  }
  return [nx, ny];
}
function offset(p, d) { const [nx, ny] = normals(p), o = []; for (let i = 0; i < p.length / 2; i++) o.push(p[2 * i] + nx[i] * d, p[2 * i + 1] + ny[i] * d); return o; }
function inside(p, x, y) { let c = false; for (let i = 0, n = p.length / 2, j = n - 1; i < n; j = i++) { const xi = p[2 * i], yi = p[2 * i + 1], xj = p[2 * j], yj = p[2 * j + 1]; if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c; } return c; }
function bounds(p) { let a = Infinity, b = Infinity, c = -Infinity, d = -Infinity; for (let i = 0; i < p.length; i += 2) { a = Math.min(a, p[i]); b = Math.min(b, p[i + 1]); c = Math.max(c, p[i]); d = Math.max(d, p[i + 1]); } return [a, b, c, d]; }
function distSeg(px, py, p) { let m = Infinity; for (let i = 0; i < p.length - 2; i += 2) { const ax = p[i], ay = p[i + 1], bx = p[i + 2], by = p[i + 3], dx = bx - ax, dy = by - ay, l = dx * dx + dy * dy, t = l ? clamp(((px - ax) * dx + (py - ay) * dy) / l, 0, 1) : 0; m = Math.min(m, Math.hypot(px - ax - t * dx, py - ay - t * dy)); } return m; }
function simplify(p, eps) { // Ramer–Douglas–Peucker
  const n = p.length / 2; if (n < 3) return p;
  const keep = new Uint8Array(n); keep[0] = keep[n - 1] = 1; const st = [[0, n - 1]];
  while (st.length) { const [a, b] = st.pop(); let m = 0, k = -1; for (let i = a + 1; i < b; i++) { const d = distSeg(p[2 * i], p[2 * i + 1], [p[2 * a], p[2 * a + 1], p[2 * b], p[2 * b + 1]]); if (d > m) { m = d; k = i; } } if (m > eps) { keep[k] = 1; st.push([a, k], [k, b]); } }
  const o = []; for (let i = 0; i < n; i++) if (keep[i]) o.push(p[2 * i], p[2 * i + 1]); return o;
}
function blob(cx, cy, rx, ry, r, n = 18, rough = .28) { // an irregular closed shape
  const ph = [r() * TAU, r() * TAU, r() * TAU], p = [];
  for (let i = 0; i < n; i++) { const a = i / n * TAU, k = 1 + rough * (Math.sin(a * 2 + ph[0]) * .5 + Math.sin(a * 3 + ph[1]) * .3 + Math.sin(a * 5 + ph[2]) * .2) + (r() - .5) * rough * .5; p.push(cx + Math.cos(a) * rx * k, cy + Math.sin(a) * ry * k); }
  return p;
}
const hex = (h, a) => { const n = parseInt(h.slice(1), 16); return `rgba(${n >> 16},${n >> 8 & 255},${n & 255},${a})`; };
function shade(h, f) { const n = parseInt(h.slice(1), 16), c = v => clamp(Math.round(f < 0 ? v * (1 + f) : v + (255 - v) * f), 0, 255); return '#' + [n >> 16, n >> 8 & 255, n & 255].map(v => c(v).toString(16).padStart(2, '0')).join(''); }
// a painted wash: flat colour, then a darker rim on the inside, as watercolour dries
function wash(x, p, col, a = .55) {
  x.save(); x.beginPath(); trace(x, p, true); x.fillStyle = hex(col, a); x.fill(); x.clip();
  x.lineJoin = 'round'; x.strokeStyle = hex(shade(col, -.25), a * .55); x.lineWidth = 16; x.stroke(); x.strokeStyle = hex(shade(col, -.35), a * .7); x.lineWidth = 4; x.stroke(); x.restore();
}

// ---------------------------------------------------------------- glyphs: small hand-drawn map signs
// each draws centred on 0,0 inside a w×h box; `fill` is the colour that hides what is behind (white under multiply)
const GLYPHS = {
  mountain: { name: 'Mountain', w: 120, h: 90 }, peak: { name: 'Snowy peak', w: 130, h: 110 }, hill: { name: 'Hill', w: 110, h: 50 }, tree: { name: 'Tree', w: 46, h: 58 },
  pine: { name: 'Pine', w: 36, h: 60 }, town: { name: 'Town', w: 90, h: 64 }, keep: { name: 'Castle', w: 70, h: 80 }, church: { name: 'Church', w: 50, h: 70 },
  wave: { name: 'Waves', w: 60, h: 22 }, tuft: { name: 'Grass tuft', w: 30, h: 20 }, rocks: { name: 'Rocks', w: 60, h: 34 }, compass: { name: 'Compass rose', w: 220, h: 220 },
  camp: { name: 'Tent', w: 50, h: 40 }, mill: { name: 'Windmill', w: 50, h: 70 }, cross: { name: 'Wayside cross', w: 20, h: 40 }, battle: { name: 'Crossed swords', w: 50, h: 50 },
  village: { name: 'Village', w: 90, h: 60 }, abbey: { name: 'Abbey', w: 90, h: 80 }, tower: { name: 'Round tower', w: 44, h: 90 }, ruin: { name: 'Ruins', w: 80, h: 56 }, bridge: { name: 'Bridge', w: 100, h: 40 },
  cog: { name: 'Ship', w: 80, h: 80 }, serpent: { name: 'Sea serpent', w: 140, h: 70 }, port: { name: 'Harbour', w: 40, h: 50 }, skull: { name: 'Danger', w: 50, h: 50 }, stones: { name: 'Standing stones', w: 90, h: 50 },
  cave: { name: 'Cave', w: 60, h: 40 }, mine: { name: 'Mine', w: 50, h: 50 }, shield: { name: 'Coat of arms', w: 56, h: 66 },
};
function jit(r, a) { return (r() - .5) * 2 * a; }
function drawGlyph(x, g, w, h, r, ink, fill, col) {
  const lw = Math.max(1.4, Math.min(w, h) * .03); x.lineWidth = lw; x.lineJoin = 'round'; x.lineCap = 'round'; x.strokeStyle = ink;
  const L = -w / 2, R = w / 2, T = -h / 2, B = h / 2;
  const hatch = (x0, y0, x1, y1, n, len, ang) => { x.beginPath(); for (let i = 0; i < n; i++) { const t = (i + .5) / n, px = lerp(x0, x1, t), py = lerp(y0, y1, t); x.moveTo(px, py); x.lineTo(px + Math.cos(ang) * len * (.7 + r() * .3), py + Math.sin(ang) * len * (.7 + r() * .3)); } x.stroke(); };
  switch (g) {
    case 'mountain': case 'peak': {
      const px = jit(r, w * .08), lf = L + jit(r, w * .05), rf = R + jit(r, w * .05), sh = col || '#8a6a45';
      x.beginPath(); x.moveTo(lf, B); x.quadraticCurveTo(lerp(lf, px, .5) - w * .04, lerp(B, T, .55), px, T); x.quadraticCurveTo(lerp(px, rf, .5) + w * .06, lerp(T, B, .45), rf, B); x.closePath();
      x.fillStyle = fill; x.fill();
      x.save(); x.clip(); x.beginPath(); x.moveTo(px, T); x.quadraticCurveTo(px + w * .02, lerp(T, B, .5), px - w * .05, B); x.lineTo(rf + 4, B); x.lineTo(rf + 4, T); x.closePath(); x.fillStyle = hex(sh, .45); x.fill();
      x.lineWidth = lw * .7; hatch(px + w * .04, lerp(T, B, .25), rf - w * .12, B - h * .08, 6, h * .22, 1.9); x.restore();
      if (g === 'peak') { x.beginPath(); x.moveTo(px, T); x.lineTo(px - w * .13, T + h * .3); x.lineTo(px - w * .05, T + h * .24); x.lineTo(px + w * .02, T + h * .33); x.lineTo(px + w * .1, T + h * .27); x.closePath(); x.fillStyle = fill; x.fill(); }
      x.lineWidth = lw; x.beginPath(); x.moveTo(lf, B); x.quadraticCurveTo(lerp(lf, px, .5) - w * .04, lerp(B, T, .55), px, T); x.quadraticCurveTo(lerp(px, rf, .5) + w * .06, lerp(T, B, .45), rf, B); x.stroke();
      break;
    }
    case 'hill': {
      x.beginPath(); x.moveTo(L, B); x.bezierCurveTo(L + w * .15, T + jit(r, h * .1), R - w * .25, T, R, B); x.closePath(); x.fillStyle = fill; x.fill();
      x.save(); x.clip(); x.fillStyle = hex(col || '#8f8a4a', .35); x.fillRect(w * .05, T, R, h); x.restore();
      x.beginPath(); x.moveTo(L, B); x.bezierCurveTo(L + w * .15, T + jit(r, h * .1), R - w * .25, T, R, B); x.stroke(); x.lineWidth = lw * .7; hatch(w * .12, T + h * .45, R - w * .14, B - h * .1, 4, h * .3, 1.6); break;
    }
    case 'tree': {
      const cy = T + h * .4, rad = w * .3, g2 = col || '#a7b86c';
      x.beginPath(); x.moveTo(0, B); x.lineTo(jit(r, 1), cy + rad * .3); x.lineWidth = lw * 1.3; x.stroke(); x.lineWidth = lw;
      const puffs = []; for (let i = 0; i < 6; i++) { const a = i / 6 * TAU + r() * .5; puffs.push([Math.cos(a) * rad * .55, cy + Math.sin(a) * rad * .45 - rad * .1, rad * (.55 + r() * .2)]); } puffs.push([0, cy - rad * .1, rad * .7]);
      x.lineWidth = lw * 2; for (const [a, b, c] of puffs) { x.beginPath(); x.arc(a, b, c, 0, TAU); x.stroke(); }
      x.fillStyle = shade(g2, .15); for (const [a, b, c] of puffs) { x.beginPath(); x.arc(a, b, c, 0, TAU); x.fill(); }
      x.save(); x.beginPath(); for (const [a, b, c] of puffs) { x.moveTo(a + c, b); x.arc(a, b, c, 0, TAU); } x.clip(); x.fillStyle = hex(shade(g2, -.35), .55); x.beginPath(); x.ellipse(rad * .45, cy + rad * .5, rad * 1.1, rad * .8, -.5, 0, TAU); x.fill(); x.restore();
      x.lineWidth = lw * .7; x.beginPath(); for (let i = 0; i < 3; i++) { const a = r() * TAU, d = rad * .4 * r(); x.moveTo(Math.cos(a) * d, cy + Math.sin(a) * d); x.arc(Math.cos(a) * d, cy + Math.sin(a) * d, rad * .18, .3, 2.2); } x.stroke(); break;
    }
    case 'pine': {
      const g2 = col || '#6f8d5a'; x.beginPath(); x.moveTo(0, B); x.lineTo(0, B - h * .2); x.lineWidth = lw * 1.3; x.stroke(); x.lineWidth = lw;
      const tiers = [[T, B - h * .18, w * .5]], path = () => { x.beginPath(); x.moveTo(0, T); for (let i = 0; i < 3; i++) { const y = lerp(T + h * .25, B - h * .2, i / 2), ww = w * (.28 + i * .11); x.lineTo(ww, y); x.lineTo(ww * .35, y - h * .06); } for (let i = 2; i >= 0; i--) { const y = lerp(T + h * .25, B - h * .2, i / 2), ww = w * (.28 + i * .11); x.lineTo(-ww * .35, y - h * .06); x.lineTo(-ww, y); } x.closePath(); };
      void tiers; path(); x.fillStyle = shade(g2, .3); x.fill(); x.save(); x.clip(); x.fillStyle = hex(shade(g2, -.3), .6); x.fillRect(0, T, w, h); x.restore(); path(); x.stroke(); break;
    }
    case 'town': {
      const houses = []; const n = 4 + (r() * 3 | 0); for (let i = 0; i < n; i++) houses.push([lerp(L + w * .12, R - w * .12, (i + .5) / n) + jit(r, w * .04), B - h * .1 - r() * h * .35, w * (.16 + r() * .06), h * (.2 + r() * .1)]);
      houses.sort((a, b) => a[1] - b[1]); const roof = col || '#b2543d';
      const tw = w * .12, tx = jit(r, w * .2); houses.splice(houses.length >> 1, 0, [tx, B - h * .35, tw, h * .55, 1]);
      for (const [hx, hy, hw, hh, tower] of houses) {
        x.fillStyle = fill; x.beginPath(); x.rect(hx - hw / 2, hy - hh * .5, hw, hh); x.fill(); x.stroke();
        x.beginPath(); if (tower) { x.moveTo(hx - hw * .65, hy - hh * .5); x.lineTo(hx, hy - hh * .5 - hw * 1.6); x.lineTo(hx + hw * .65, hy - hh * .5); } else { x.moveTo(hx - hw * .62, hy - hh * .5); x.lineTo(hx, hy - hh * .5 - hw * .55); x.lineTo(hx + hw * .62, hy - hh * .5); }
        x.closePath(); x.fillStyle = roof; x.fill(); x.stroke();
        x.fillStyle = ink; x.fillRect(hx - hw * .12, hy + hh * .5 - hh * .38, hw * .24, hh * .38);
      }
      break;
    }
    case 'keep': {
      const tw = w * .26, roof = col || '#b2543d';
      const tower = (cx, top, ww) => { x.fillStyle = fill; x.beginPath(); x.rect(cx - ww / 2, top, ww, B - top); x.fill(); x.stroke(); x.beginPath(); x.moveTo(cx - ww * .7, top); x.lineTo(cx, top - ww * 1.4); x.lineTo(cx + ww * .7, top); x.closePath(); x.fillStyle = roof; x.fill(); x.stroke(); x.fillStyle = ink; x.fillRect(cx - ww * .12, top + (B - top) * .25, ww * .24, ww * .4); };
      x.fillStyle = fill; x.beginPath(); x.rect(L + w * .12, B - h * .42, w * .76, h * .42); x.fill(); x.stroke();
      x.beginPath(); for (let i = 0; i < 6; i++) { const cx = lerp(L + w * .14, R - w * .2, i / 5); x.rect(cx, B - h * .42 - h * .06, w * .06, h * .06); } x.fillStyle = fill; x.fill(); x.stroke();
      x.beginPath(); x.moveTo(-w * .08, B); x.lineTo(-w * .08, B - h * .16); x.arc(0, B - h * .16, w * .08, Math.PI, 0); x.lineTo(w * .08, B); x.fillStyle = ink; x.fill();
      tower(L + w * .16, B - h * .62, tw); tower(R - w * .16, B - h * .62, tw); tower(0, T + h * .28, tw * 1.1); break;
    }
    case 'church': {
      const roof = col || '#b2543d', bw = w * .7;
      x.fillStyle = fill; x.beginPath(); x.rect(-bw / 2, B - h * .35, bw, h * .35); x.fill(); x.stroke();
      x.beginPath(); x.moveTo(-bw * .6, B - h * .35); x.lineTo(0, B - h * .55); x.lineTo(bw * .6, B - h * .35); x.closePath(); x.fillStyle = roof; x.fill(); x.stroke();
      x.fillStyle = fill; x.beginPath(); x.rect(-w * .12, T + h * .3, w * .24, h * .45); x.fill(); x.stroke();
      x.beginPath(); x.moveTo(-w * .17, T + h * .3); x.lineTo(0, T + h * .06); x.lineTo(w * .17, T + h * .3); x.closePath(); x.fillStyle = roof; x.fill(); x.stroke();
      x.beginPath(); x.moveTo(0, T + h * .06); x.lineTo(0, T); x.moveTo(-w * .06, T + h * .03); x.lineTo(w * .06, T + h * .03); x.stroke(); break;
    }
    case 'wave': { x.strokeStyle = col || ink; x.beginPath(); for (let i = 0; i < 2; i++) { const ox = (i - .5) * w * .45 + jit(r, 2), oy = (i ? -1 : 1) * h * .18; x.moveTo(ox - w * .25, oy + h * .15); x.quadraticCurveTo(ox - w * .12, oy - h * .35, ox, oy + h * .1); x.quadraticCurveTo(ox + w * .12, oy - h * .35, ox + w * .25, oy + h * .15); } x.stroke(); break; }
    case 'tuft': { x.strokeStyle = col || ink; x.beginPath(); for (let i = 0; i < 5; i++) { const a = -Math.PI / 2 + (i - 2) * .38 + jit(r, .1); x.moveTo((i - 2) * w * .06, B); x.quadraticCurveTo((i - 2) * w * .1, B - h * .5, (i - 2) * w * .06 + Math.cos(a) * w * .35, B + Math.sin(a) * h * (.8 + r() * .3)); } x.stroke(); break; }
    case 'rocks': { for (let i = 0; i < 3; i++) { const cx = (i - 1) * w * .3 + jit(r, 3), rw = w * (.2 + r() * .1), rh = h * (.45 + r() * .3); x.beginPath(); x.moveTo(cx - rw, B); x.lineTo(cx - rw * .7, B - rh * .7); x.lineTo(cx - rw * .1, B - rh); x.lineTo(cx + rw * .6, B - rh * .75); x.lineTo(cx + rw, B); x.closePath(); x.fillStyle = fill; x.fill(); x.stroke(); x.lineWidth = lw * .6; hatch(cx + rw * .1, B - rh * .7, cx + rw * .7, B - rh * .1, 3, rh * .3, 1.9); x.lineWidth = lw; } break; }
    case 'camp': { x.beginPath(); x.moveTo(L + w * .1, B); x.lineTo(0, T + h * .1); x.lineTo(R - w * .1, B); x.closePath(); x.fillStyle = col || '#d9c191'; x.fill(); x.stroke(); x.beginPath(); x.moveTo(0, T + h * .1); x.lineTo(0, T - h * .15); x.moveTo(0, B); x.lineTo(0, T + h * .45); x.stroke(); x.beginPath(); x.moveTo(0, T - h * .15); x.lineTo(w * .22, T - h * .05); x.lineTo(0, T + h * .02); x.fillStyle = '#9e2f28'; x.fill(); break; }
    case 'mill': { x.fillStyle = fill; x.beginPath(); x.moveTo(-w * .18, B); x.lineTo(-w * .12, T + h * .35); x.lineTo(w * .12, T + h * .35); x.lineTo(w * .18, B); x.closePath(); x.fill(); x.stroke(); x.beginPath(); x.moveTo(-w * .16, T + h * .35); x.lineTo(0, T + h * .22); x.lineTo(w * .16, T + h * .35); x.fillStyle = col || '#b2543d'; x.fill(); x.stroke(); const hy = T + h * .3, a0 = r(); for (let i = 0; i < 4; i++) { const a = a0 + i * Math.PI / 2; x.save(); x.translate(0, hy); x.rotate(a); x.beginPath(); x.rect(-w * .05, -h * .42, w * .1, h * .36); x.fillStyle = fill; x.fill(); x.stroke(); x.restore(); } break; }
    case 'cross': { x.lineWidth = lw * 1.6; x.beginPath(); x.moveTo(0, B); x.lineTo(0, T); x.moveTo(-w * .4, T + h * .25); x.lineTo(w * .4, T + h * .25); x.stroke(); break; }
    case 'battle': { x.lineWidth = lw * 1.8; for (const s of [-1, 1]) { x.save(); x.rotate(s * Math.PI / 4); x.beginPath(); x.moveTo(0, B); x.lineTo(0, T); x.moveTo(-w * .18, B - h * .22); x.lineTo(w * .18, B - h * .22); x.stroke(); x.restore(); } break; }
    case 'village': { // thatched cottages round a green
      const thatch = col || '#c79a4a'; const hs = [[-w * .28, B - h * .2, w * .26], [w * .05, B - h * .35, w * .24], [w * .3, B - h * .12, w * .26], [-w * .02, B - h * .02, w * .22]].sort((a, b) => a[1] - b[1]);
      for (const [hx, hy, hw] of hs) { const hh = hw * .55; x.fillStyle = fill; x.beginPath(); x.rect(hx - hw / 2, hy - hh, hw, hh); x.fill(); x.stroke(); x.beginPath(); x.moveTo(hx - hw * .62, hy - hh); x.quadraticCurveTo(hx - hw * .3, hy - hh - hw * .62, hx, hy - hh - hw * .66); x.quadraticCurveTo(hx + hw * .3, hy - hh - hw * .62, hx + hw * .62, hy - hh); x.closePath(); const g = x.createLinearGradient(hx - hw, 0, hx + hw, 0); g.addColorStop(0, shade(thatch, .2)); g.addColorStop(1, shade(thatch, -.3)); x.fillStyle = g; x.fill(); x.stroke(); x.lineWidth = lw * .5; x.beginPath(); for (let k = 0; k < 4; k++) { const tx = hx - hw * .4 + k * hw * .27; x.moveTo(tx, hy - hh - hw * .05); x.lineTo(tx + hw * .08, hy - hh - hw * .4); } x.stroke(); x.lineWidth = lw; x.fillStyle = ink; x.fillRect(hx - hw * .1, hy - hh * .55, hw * .2, hh * .55); }
      break;
    }
    case 'abbey': { // a church with a cloister and a spire
      const roof = col || '#6d7a8c', g = x.createLinearGradient(L, 0, R, 0); g.addColorStop(0, fill); g.addColorStop(1, shade(fill === '#ffffff' ? '#e9dcc0' : fill, -.15));
      x.fillStyle = g; x.beginPath(); x.rect(L + w * .08, B - h * .38, w * .62, h * .38); x.fill(); x.stroke(); x.beginPath(); x.moveTo(L + w * .02, B - h * .38); x.lineTo(L + w * .39, B - h * .6); x.lineTo(L + w * .76, B - h * .38); x.closePath(); x.fillStyle = roof; x.fill(); x.stroke();
      x.fillStyle = g; x.beginPath(); x.rect(w * .2, T + h * .3, w * .2, h * .7); x.fill(); x.stroke(); x.beginPath(); x.moveTo(w * .16, T + h * .3); x.lineTo(w * .3, T); x.lineTo(w * .44, T + h * .3); x.closePath(); x.fillStyle = roof; x.fill(); x.stroke();
      x.fillStyle = ink; for (let k = 0; k < 4; k++) { x.beginPath(); const ax = L + w * .16 + k * w * .14; x.moveTo(ax, B - h * .08); x.lineTo(ax, B - h * .22); x.arc(ax + w * .035, B - h * .22, w * .035, Math.PI, 0); x.lineTo(ax + w * .07, B - h * .08); x.fill(); }
      x.beginPath(); x.arc(w * .3, T + h * .42, w * .05, 0, TAU); x.fillStyle = '#d6aa3e'; x.fill(); x.stroke(); break;
    }
    case 'tower': { // a round tower with a conical roof
      const roof = col || '#b2543d', tw = w * .5, g = x.createLinearGradient(-tw / 2, 0, tw / 2, 0); g.addColorStop(0, shade(fill === '#ffffff' ? '#efe4cc' : fill, -.1)); g.addColorStop(.4, fill); g.addColorStop(1, shade(fill === '#ffffff' ? '#d8c7a3' : fill, -.3));
      x.fillStyle = g; x.beginPath(); x.moveTo(-tw / 2, B); x.lineTo(-tw / 2, T + h * .35); x.lineTo(tw / 2, T + h * .35); x.lineTo(tw / 2, B); x.quadraticCurveTo(0, B + h * .05, -tw / 2, B); x.fill(); x.stroke();
      x.lineWidth = lw * .5; x.beginPath(); for (let yy = T + h * .45; yy < B; yy += h * .09) { x.moveTo(-tw / 2, yy); x.quadraticCurveTo(0, yy + h * .03, tw / 2, yy); } x.stroke(); x.lineWidth = lw;
      x.beginPath(); x.moveTo(-tw * .62, T + h * .35); x.lineTo(0, T); x.lineTo(tw * .62, T + h * .35); x.quadraticCurveTo(0, T + h * .42, -tw * .62, T + h * .35); const rg = x.createLinearGradient(-tw, 0, tw, 0); rg.addColorStop(0, shade(roof, .2)); rg.addColorStop(1, shade(roof, -.35)); x.fillStyle = rg; x.fill(); x.stroke();
      x.fillStyle = ink; x.fillRect(-tw * .08, T + h * .5, tw * .16, h * .1); x.fillRect(-tw * .08, T + h * .7, tw * .16, h * .1); x.beginPath(); x.moveTo(0, T); x.lineTo(0, T - h * .1); x.lineTo(tw * .3, T - h * .06); x.lineTo(0, T - h * .02); x.fillStyle = '#9e2f28'; x.fill(); break;
    }
    case 'ruin': { // broken walls
      x.fillStyle = fill; x.beginPath(); x.moveTo(L + w * .1, B); x.lineTo(L + w * .1, T + h * .3); x.lineTo(L + w * .2, T + h * .25); x.lineTo(L + w * .28, T + h * .45); x.lineTo(L + w * .36, T + h * .4); x.lineTo(L + w * .4, B - h * .3); x.lineTo(w * .05, B - h * .35); x.lineTo(w * .15, T + h * .1); x.lineTo(w * .28, T + h * .2); x.lineTo(w * .33, B - h * .45); x.lineTo(R - w * .1, B - h * .25); x.lineTo(R - w * .1, B); x.closePath(); x.fill(); x.stroke();
      x.fillStyle = ink; x.beginPath(); x.moveTo(L + w * .18, B); x.lineTo(L + w * .18, B - h * .3); x.arc(L + w * .24, B - h * .3, w * .06, Math.PI, 0); x.lineTo(L + w * .3, B); x.fill(); x.beginPath(); x.moveTo(w * .14, B - h * .2); x.lineTo(w * .14, T + h * .45); x.arc(w * .19, T + h * .45, w * .05, Math.PI, 0); x.lineTo(w * .24, B - h * .2); x.fill();
      x.lineWidth = lw * .6; x.beginPath(); for (let k = 0; k < 5; k++) { const sx = L + w * (.15 + k * .17), sy = B + h * .02; x.moveTo(sx, sy); x.lineTo(sx + w * .05, sy - h * .06); x.lineTo(sx + w * .1, sy); } x.stroke(); break;
    }
    case 'bridge': {
      x.fillStyle = fill; x.beginPath(); x.moveTo(L, B - h * .25); x.quadraticCurveTo(0, T + h * .1, R, B - h * .25); x.lineTo(R, B); x.lineTo(R - w * .16, B); for (let k = 2; k >= 0; k--) { const cx = L + w * (.25 + k * .25); x.lineTo(cx + w * .09, B); x.arc(cx, B, w * .09, 0, Math.PI, true); } x.lineTo(L, B); x.closePath(); x.fill(); x.stroke();
      x.lineWidth = lw * .6; x.beginPath(); x.moveTo(L + w * .04, B - h * .33); x.quadraticCurveTo(0, T + h * .02, R - w * .04, B - h * .33); x.stroke(); break;
    }
    case 'cog': { // a medieval ship with a striped sail
      const sail = col || '#9e2f28'; x.fillStyle = shade('#8a5a2e', fill === '#ffffff' ? 0 : -.2); x.beginPath(); x.moveTo(L, B - h * .3); x.quadraticCurveTo(L + w * .1, B, 0, B); x.quadraticCurveTo(R - w * .1, B, R, B - h * .32); x.lineTo(R - w * .12, B - h * .32); x.lineTo(L + w * .12, B - h * .3); x.closePath(); x.fill(); x.stroke();
      x.lineWidth = lw * .5; x.beginPath(); x.moveTo(L + w * .08, B - h * .18); x.quadraticCurveTo(0, B - h * .08, R - w * .08, B - h * .2); x.stroke(); x.lineWidth = lw;
      x.beginPath(); x.moveTo(0, B - h * .3); x.lineTo(0, T); x.stroke(); x.save(); x.beginPath(); x.moveTo(-w * .3, T + h * .1); x.quadraticCurveTo(-w * .02, T + h * .05, w * .3, T + h * .1); x.quadraticCurveTo(w * .36, T + h * .35, w * .28, B - h * .38); x.lineTo(-w * .28, B - h * .38); x.quadraticCurveTo(-w * .36, T + h * .35, -w * .3, T + h * .1); x.closePath(); x.fillStyle = fill; x.fill(); x.clip(); x.fillStyle = sail; for (let k = -3; k < 3; k++) if (k % 2) x.fillRect(k * w * .1, T, w * .1, h); x.restore();
      x.beginPath(); x.moveTo(-w * .3, T + h * .1); x.quadraticCurveTo(-w * .02, T + h * .05, w * .3, T + h * .1); x.quadraticCurveTo(w * .36, T + h * .35, w * .28, B - h * .38); x.lineTo(-w * .28, B - h * .38); x.quadraticCurveTo(-w * .36, T + h * .35, -w * .3, T + h * .1); x.stroke();
      x.beginPath(); x.moveTo(0, T); x.lineTo(w * .14, T + h * .04); x.lineTo(0, T + h * .08); x.fillStyle = '#d6aa3e'; x.fill(); break;
    }
    case 'serpent': { // a sea serpent rising out of the waves in loops
      const sk = col || '#4f7a5a'; x.lineWidth = lw; const humps = [[L + w * .3, .55], [w * .02, .7], [R - w * .22, .5]];
      for (const [hx, k] of humps) { x.beginPath(); x.moveTo(hx - w * .12, B - h * .12); x.bezierCurveTo(hx - w * .12, B - h * k - h * .1, hx + w * .12, B - h * k - h * .1, hx + w * .12, B - h * .12); x.lineTo(hx + w * .06, B - h * .12); x.bezierCurveTo(hx + w * .06, B - h * k + h * .05, hx - w * .06, B - h * k + h * .05, hx - w * .06, B - h * .12); x.closePath(); const g = x.createLinearGradient(0, T, 0, B); g.addColorStop(0, shade(sk, .25)); g.addColorStop(1, shade(sk, -.3)); x.fillStyle = g; x.fill(); x.stroke(); }
      const hx = L + w * .08, hy = T + h * .35; x.beginPath(); x.moveTo(hx + w * .12, B - h * .12); x.quadraticCurveTo(hx - w * .02, hy + h * .3, hx + w * .02, hy); x.quadraticCurveTo(hx - w * .1, hy - h * .05, hx - w * .12, hy + h * .08); x.quadraticCurveTo(hx - w * .02, hy + h * .1, hx - w * .02, hy + h * .12); x.quadraticCurveTo(hx + w * .02, hy + h * .4, hx + w * .2, B - h * .12); x.closePath(); x.fillStyle = sk; x.fill(); x.stroke();
      x.fillStyle = '#d6aa3e'; x.beginPath(); x.arc(hx - w * .01, hy + h * .03, lw * 1.1, 0, TAU); x.fill();
      x.strokeStyle = shade('#6f9cc2', -.3); x.beginPath(); for (let k = 0; k < 6; k++) { const wx = L + k * w * .19; x.moveTo(wx, B - h * .08); x.quadraticCurveTo(wx + w * .05, B - h * .2, wx + w * .1, B - h * .08); } x.stroke(); break;
    }
    case 'port': { // an anchor
      x.lineWidth = lw * 1.6; x.beginPath(); x.moveTo(0, T + h * .18); x.lineTo(0, B - h * .05); x.moveTo(-w * .25, T + h * .32); x.lineTo(w * .25, T + h * .32); x.moveTo(-w * .38, B - h * .32); x.quadraticCurveTo(-w * .3, B, 0, B - h * .05); x.quadraticCurveTo(w * .3, B, w * .38, B - h * .32); x.stroke();
      x.beginPath(); x.arc(0, T + h * .1, w * .1, 0, TAU); x.stroke(); x.fillStyle = ink; for (const sd of [-1, 1]) { x.beginPath(); x.moveTo(sd * w * .38, B - h * .32); x.lineTo(sd * w * .46, B - h * .22); x.lineTo(sd * w * .3, B - h * .26); x.fill(); } break;
    }
    case 'skull': { // danger
      x.fillStyle = fill; x.beginPath(); x.arc(0, -h * .08, w * .34, Math.PI * .85, Math.PI * .15); x.lineTo(w * .2, h * .25); x.lineTo(-w * .2, h * .25); x.closePath(); x.fill(); x.stroke(); x.fillStyle = ink;
      for (const sd of [-1, 1]) { x.beginPath(); x.ellipse(sd * w * .13, -h * .06, w * .09, h * .1, 0, 0, TAU); x.fill(); } x.beginPath(); x.moveTo(0, h * .04); x.lineTo(-w * .04, h * .13); x.lineTo(w * .04, h * .13); x.fill();
      x.lineWidth = lw * .7; x.beginPath(); for (let k = -2; k <= 2; k++) { x.moveTo(k * w * .06, h * .18); x.lineTo(k * w * .06, h * .25); } x.stroke(); x.lineWidth = lw * 1.4; x.beginPath(); x.moveTo(-w * .42, h * .3); x.lineTo(w * .42, h * .46); x.moveTo(w * .42, h * .3); x.lineTo(-w * .42, h * .46); x.stroke(); break;
    }
    case 'stones': { // a ring of standing stones
      const st = [[-.36, .1, .14, .5], [-.14, -.05, .13, .62], [.1, -.06, .12, .58], [.33, .1, .14, .48], [-.02, .22, .3, .18]];
      for (const [sx, sy, sw, sh] of st) { const cx = sx * w, by = B - h * .1 + sy * h * .3; x.beginPath(); x.moveTo(cx - sw * w / 2, by); x.lineTo(cx - sw * w * .45, by - sh * h); x.quadraticCurveTo(cx, by - sh * h * 1.08, cx + sw * w * .45, by - sh * h); x.lineTo(cx + sw * w / 2, by); x.closePath(); const g = x.createLinearGradient(cx - sw * w, 0, cx + sw * w, 0); g.addColorStop(0, '#d9d3c4'); g.addColorStop(1, '#8b857a'); x.fillStyle = g; x.fill(); x.stroke(); }
      break;
    }
    case 'cave': { x.fillStyle = fill; x.beginPath(); x.moveTo(L, B); x.quadraticCurveTo(L + w * .1, T + h * .2, 0, T); x.quadraticCurveTo(R - w * .1, T + h * .2, R, B); x.closePath(); x.fill(); x.stroke(); x.save(); x.clip(); x.fillStyle = hex('#8a6a45', .4); x.fillRect(0, T, R, h); x.restore(); x.fillStyle = ink; x.beginPath(); x.moveTo(-w * .2, B); x.quadraticCurveTo(-w * .18, B - h * .55, 0, B - h * .55); x.quadraticCurveTo(w * .18, B - h * .55, w * .2, B); x.fill(); break; }
    case 'mine': { x.lineWidth = lw * 1.5; for (const sd of [-1, 1]) { x.save(); x.rotate(sd * Math.PI / 4); x.beginPath(); x.moveTo(0, B * .9); x.lineTo(0, T * .9); x.stroke(); x.beginPath(); x.moveTo(-w * .3, T * .8); x.quadraticCurveTo(0, T * 1.05, w * .3, T * .8); x.lineWidth = lw * 2; x.stroke(); x.lineWidth = lw * 1.5; x.restore(); } break; }
    case 'shield': { // a heraldic shield, quartered
      const c1 = col || '#9e2f28', path = () => { x.beginPath(); x.moveTo(L + w * .1, T + h * .05); x.lineTo(R - w * .1, T + h * .05); x.lineTo(R - w * .1, T + h * .45); x.quadraticCurveTo(R - w * .12, B - h * .12, 0, B); x.quadraticCurveTo(L + w * .12, B - h * .12, L + w * .1, T + h * .45); x.closePath(); };
      path(); x.fillStyle = '#d6aa3e'; x.fill(); x.save(); x.clip(); x.fillStyle = c1; x.fillRect(L, T, w / 2, h / 2); x.fillRect(0, 0, w / 2, h / 2); const g = x.createLinearGradient(L, T, R, B); g.addColorStop(0, 'rgba(255,255,255,.35)'); g.addColorStop(.5, 'rgba(255,255,255,0)'); g.addColorStop(1, 'rgba(0,0,0,.25)'); x.fillStyle = g; x.fillRect(L, T, w, h); x.restore(); path(); x.lineWidth = lw * 1.3; x.stroke(); break;
    }
    case 'compass': {
      const R0 = Math.min(w, h) / 2, red = col || '#9e2f28';
      x.beginPath(); x.arc(0, 0, R0 * .72, 0, TAU); x.fillStyle = fill; x.fill(); x.stroke(); x.beginPath(); x.arc(0, 0, R0 * .64, 0, TAU); x.lineWidth = lw * .6; x.stroke(); x.lineWidth = lw;
      for (let i = 0; i < 16; i++) { const a = i / 16 * TAU - Math.PI / 2, long = i % 4 === 0 ? 1 : i % 2 === 0 ? .62 : .4, wd = i % 4 === 0 ? .12 : .08; for (const side of [0, 1]) { x.beginPath(); x.moveTo(0, 0); x.lineTo(Math.cos(a) * R0 * long, Math.sin(a) * R0 * long); x.lineTo(Math.cos(a + (side ? wd : -wd) * 2.4) * R0 * .18, Math.sin(a + (side ? wd : -wd) * 2.4) * R0 * .18); x.closePath(); x.fillStyle = side ? (i % 4 === 0 ? ink : red) : fill; x.fill(); x.stroke(); } }
      x.beginPath(); x.arc(0, 0, R0 * .06, 0, TAU); x.fillStyle = '#c99a2e'; x.fill(); x.stroke();
      x.fillStyle = ink; x.font = `600 ${R0 * .26}px "Grenze Gotisch", serif`; x.textAlign = 'center'; x.textBaseline = 'alphabetic'; x.fillText('N', 0, -R0 * 1.02); break;
    }
  }
}

// ---------------------------------------------------------------- object kinds
const STROKES = {
  river: { name: 'River', wd: 16, col: '#86b6dc' }, road: { name: 'Road', wd: 4, col: '#6b4a2b' }, trail: { name: 'Footpath', wd: 4, col: '#6b4a2b' },
  border: { name: 'Border', wd: 4, col: '#9e2f28' }, wall: { name: 'Town wall', wd: 5, col: '#2e1f12' }, coast: { name: 'Coastline', wd: 3, col: '#2e1f12' },
  route: { name: 'Travel route', wd: 4, col: '#9e2f28' }, ink: { name: 'Pen line', wd: 4, col: '#2e1f12' }, paint: { name: 'Brush', wd: 26, col: '#9e2f28' },
};
const AREAS = {
  forest: { name: 'Forest', col: '#93a65e', sz: 46 }, pines: { name: 'Pine forest', col: '#7f9a62', sz: 40 }, mountains: { name: 'Mountains', col: '#a0815c', sz: 120 },
  hills: { name: 'Hills', col: '#a9a06a', sz: 90 }, water: { name: 'Lake or sea', col: '#7aa3c4', sz: 60 }, field: { name: 'Fields', col: '#d4b468', sz: 10 },
  marsh: { name: 'Marsh', col: '#8f9a5a', sz: 30 }, region: { name: 'Realm', col: '#b5503a', sz: 10 }, land: { name: 'Island', col: '#c9a66d', sz: 10 }, wash: { name: 'Plain wash', col: '#b5503a', sz: 10 },
};
const INKS = [['#2e1f12', 'Iron gall'], ['#9e2f28', 'Vermilion'], ['#24408e', 'Lapis'], ['#2d6848', 'Verdigris'], ['#c99a2e', 'Gold'], ['#f6ecd2', 'Bone white'], ['#6b4a2b', 'Sepia'], ['#74468f', 'Purple']];
const STYLES = { orig: 'Original colours', ink: 'Printed on the page', sepia: 'Sepia ink', silhouette: 'Silhouette', faded: 'Faded' };

const measure = el('canvas').getContext('2d');
function fontOf(o) { const f = FONTS[o.font] || FONTS.goth; return `${f[1]} ${o.size}px ${f[2]}`; }
function textLayout(o) { // glyph positions in local space and the box around them
  const k = o._lay; if (k && k.key === `${o.txt}|${o.font}|${o.size}|${o.bend}|${o.ls}|${o.align}|${o.rubric}|${fontsReady}`) return k;
  measure.font = fontOf(o); const caps = o.font === 'caps', ls = (o.ls || 0) * o.size + (caps ? o.size * .08 : 0);
  const txt = caps ? o.txt.toUpperCase() : o.txt, lines = (o.bend ? [txt.replace(/\n/g, ' ')] : txt.split('\n')), lh = o.size * 1.15, out = [];
  const gild = o.rubric === 'gilded' && !o.bend ? o.size * .95 : 0; // room for the gilded square after the first letter
  let W = 0; const widths = lines.map((l, i) => { let w = i === 0 ? gild : 0; for (const ch of l) w += measure.measureText(ch).width + ls; w -= ls; W = Math.max(W, w); return w; });
  if (!o.bend) {
    lines.forEach((l, i) => { let cx = o.align === 'left' ? -W / 2 : o.align === 'right' ? W / 2 - widths[i] : -widths[i] / 2; const y = (i - (lines.length - 1) / 2) * lh; let first = true; for (const ch of l) { const cw = measure.measureText(ch).width + (i === 0 && first ? gild : 0); out.push([ch, cx + cw / 2, y, 0]); cx += cw + ls; first = false; } });
    o._lay = { key: `${o.txt}|${o.font}|${o.size}|${o.bend}|${o.ls}|${o.align}|${o.rubric}|${fontsReady}`, g: out, box: [-W / 2, -lines.length * lh / 2, W / 2, lines.length * lh / 2], W, H: lines.length * lh }; return o._lay;
  }
  const b = o.bend * Math.PI, R = widths[0] / Math.abs(b), dir = Math.sign(b); let s = -widths[0] / 2;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const ch of lines[0]) {
    const cw = measure.measureText(ch).width, mid = s + cw / 2, a = mid / R; s += cw + ls;
    const px = Math.sin(a) * R, py = dir * (R - Math.cos(a) * R) - dir * (R - Math.cos(b / 2) * R) / 2; out.push([ch, px, py, a * dir]);
    x0 = Math.min(x0, px - o.size * .5); x1 = Math.max(x1, px + o.size * .5); y0 = Math.min(y0, py - o.size * .6); y1 = Math.max(y1, py + o.size * .6);
  }
  o._lay = { key: `${o.txt}|${o.font}|${o.size}|${o.bend}|${o.ls}|${o.align}|${o.rubric}|${fontsReady}`, g: out, box: [x0, y0, x1, y1], W: x1 - x0, H: y1 - y0 }; return o._lay;
}
const KINDS = {
  img: { box: o => [-o.bw / 2, -o.bh / 2, o.bw / 2, o.bh / 2], label: o => A(o.a)?.name || 'Picture' },
  text: { box: o => { const l = textLayout(o), b = l.box, banner = o.bg && o.bg !== 'none' && !o.bend, [pl, pt, pr, pb] = banner ? bannerPad(o, l) : [0, 0, 0, 0], e = o.size * (banner ? .6 : .25) + (o.halo ? o.size * .12 : 0) + (o.rubric === 'gilded' ? o.size * .2 : 0); return [b[0] - pl - e, b[1] - pt - e - (o.bg === 'pennant' ? o.size * .6 : o.bg === 'hanging' ? o.size : 0), b[2] + pr + e, b[3] + pb + e + (o.bg === 'pennant' ? o.size * 1.4 : 0)]; }, label: o => '“' + (o.txt.split('\n')[0].slice(0, 24) || 'Text') + '”' },
  glyph: { box: o => [-o.w / 2, -o.h / 2, o.w / 2, o.h / 2], label: o => GLYPHS[o.g]?.name || 'Sign' },
  stroke: { box: o => { const b = bounds(o.pts), p = o.wd + (o.k === 'coast' ? 22 : 6); return [b[0] - p, b[1] - p, b[2] + p, b[3] + p]; }, label: o => STROKES[o.k]?.name || 'Line' },
  area: { box: o => { const b = bounds(o.pts), p = (o.k === 'mountains' || o.k === 'hills') ? o.sz * .7 : o.k === 'land' ? 30 : (o.k === 'forest' || o.k === 'pines') ? o.sz : 12; return [b[0] - p, b[1] - p * 1.4, b[2] + p, b[3] + p]; }, label: o => AREAS[o.k]?.name || 'Area' },
};
const boxOf = o => KINDS[o.t].box(o);
// world → local and back
function toLocal(o, px, py) { const dx = px - o.x, dy = py - o.y, c = Math.cos(-o.r), s = Math.sin(-o.r); let lx = (dx * c - dy * s) / o.s, ly = (dx * s + dy * c) / o.s; if (o.fx) lx = -lx; return [lx, ly]; }
function toWorld(o, lx, ly) { if (o.fx) lx = -lx; const c = Math.cos(o.r), s = Math.sin(o.r); return [o.x + (lx * c - ly * s) * o.s, o.y + (lx * s + ly * c) * o.s]; }
function corners(o) { const [a, b, c, d] = boxOf(o); return [toWorld(o, a, b), toWorld(o, c, b), toWorld(o, c, d), toWorld(o, a, d)]; }
function hit(o, px, py, slop) {
  if (o.hide) return false; const [lx, ly] = toLocal(o, px, py), [a, b, c, d] = boxOf(o), sl = slop / o.s;
  if (lx < a - sl || lx > c + sl || ly < b - sl || ly > d + sl) return false;
  if (o.t === 'img') { const m = mask(A(o.a)); if (!m) return true; const ix = Math.floor((lx - a) / (c - a) * m.w), iy = Math.floor((ly - b) / (d - b) * m.h); for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) { const X = ix + dx, Y = iy + dy; if (X >= 0 && Y >= 0 && X < m.w && Y < m.h && m.d[(Y * m.w + X) * 4 + 3] > 40) return true; } return false; }
  if (o.t === 'stroke') return distSeg(lx, ly, o.pts) < o.wd / 2 + sl + 4;
  if (o.t === 'area') return inside(o.pts, lx, ly) || distSeg(lx, ly, [...o.pts, o.pts[0], o.pts[1]]) < sl + 6;
  return true;
}

// ---------------------------------------------------------------- painting each kind
// ---------------------------------------------------------------- texture: paper grain and pigment mottling laid over paint
const TEX = (() => {
  const mk = (n, f) => { const c = el('canvas', { width: n, height: n }), x = c.getContext('2d'); f(x, n); return c; };
  const r = rng(11);
  const grain = mk(256, (x, n) => { const id = x.createImageData(n, n); for (let i = 0; i < id.data.length; i += 4) { const v = r(); if (v < .32) { id.data[i] = 60; id.data[i + 1] = 38; id.data[i + 2] = 16; id.data[i + 3] = (.32 - v) * 260; } else if (v > .8) { id.data[i] = id.data[i + 1] = 255; id.data[i + 2] = 240; id.data[i + 3] = (v - .8) * 300; } } x.putImageData(id, 0, 0);
    x.strokeStyle = 'rgba(70,45,20,.18)'; x.lineWidth = .7; x.beginPath(); for (let i = 0; i < 70; i++) { const px = r() * n, py = r() * n, a = r() * TAU, l = 6 + r() * 22; x.moveTo(px, py); x.quadraticCurveTo(px + Math.cos(a) * l / 2 + jit(r, 3), py + Math.sin(a) * l / 2 + jit(r, 3), px + Math.cos(a) * l, py + Math.sin(a) * l); } x.stroke(); });
  const mottle = mk(256, (x, n) => { for (let i = 0; i < 90; i++) { const px = r() * n, py = r() * n, rad = 8 + r() * 40, dk = r() < .55, g = x.createRadialGradient(px, py, 0, px, py, rad); g.addColorStop(0, dk ? `rgba(70,40,10,${.08 + r() * .14})` : `rgba(255,250,230,${.1 + r() * .18})`); g.addColorStop(1, 'rgba(0,0,0,0)'); for (const ox of [0, -n, n]) for (const oy of [0, -n, n]) { x.fillStyle = g; x.save(); x.translate(ox, oy); x.fillRect(px - rad, py - rad, rad * 2, rad * 2); x.restore(); } } });
  return { grain, mottle };
})();
const PAT = new WeakMap();
function pattern(x, c, scale) { let m = PAT.get(x); if (!m) PAT.set(x, m = {}); const k = c === TEX.grain ? 'g' : 'm'; const p = m[k] || (m[k] = x.createPattern(c, 'repeat')); try { p.setTransform(new DOMMatrix().scaleSelf(scale, scale)); } catch {} return p; }
// lays texture only over what is already painted in this canvas (source-atop), in local units of an object at scale s
function texture(x, box, s, k = 1) {
  if (!k) return; const [a, b, c, d] = box; x.save(); x.globalCompositeOperation = 'source-atop';
  x.globalAlpha = .9 * k; x.fillStyle = pattern(x, TEX.mottle, 2.2 / s); x.fillRect(a, b, c - a, d - b);
  x.globalAlpha = .8 * k; x.fillStyle = pattern(x, TEX.grain, 1.1 / s); x.fillRect(a, b, c - a, d - b); x.restore();
}

// ---------------------------------------------------------------- lettering
const FONTS = {
  textura: ['Textura', '400', '"UnifrakturMaguntia", "Grenze Gotisch", serif'], fraktur: ['Fraktur', '700', '"UnifrakturCook", "Grenze Gotisch", serif'],
  goth: ['Gothic book hand', '600', '"Grenze Gotisch", Georgia, serif'], jacquard: ['Woven gothic', '400', '"Jacquard 24", "Grenze Gotisch", serif'],
  pirata: ['Rotunda', '400', '"Pirata One", "Grenze Gotisch", serif'], uncial: ['Insular uncial', '400', '"Uncial Antiqua", Georgia, serif'],
  msharp: ['Chancery', '400', '"MedievalSharp", Georgia, serif'], almendra: ['Calligraphy', '400', '"Almendra", Georgia, serif'], almital: ['Calligraphy italic', 'italic 400', '"Almendra", Georgia, serif'],
  eagle: ['Scribe hand', '400', '"Eagle Lake", Georgia, serif'], fell: ['Fell type', '400', '"IM Fell English", Georgia, serif'], fellital: ['Fell italic', 'italic 400', '"IM Fell English", Georgia, serif'],
  fellsc: ['Fell small caps', '400', '"IM Fell English SC", Georgia, serif'], cinzel: ['Roman capitals', '700', '"Cinzel Decorative", Georgia, serif'], macondo: ['Storybook', '400', '"Macondo", Georgia, serif'],
  caps: ['Map capitals', '700', '"Alegreya Sans", system-ui, sans-serif'], sans: ['Plain', '500', '"Alegreya Sans", system-ui, sans-serif'], ital: ['Plain italic', 'italic 400', '"Alegreya Sans", system-ui, sans-serif'], serif: ['Book serif', 'italic 400', 'Georgia, "Times New Roman", serif'],
};
const BANNERS = { none: 'Nothing', scroll: 'Ribbon', parchment: 'Unrolled scroll', pennant: 'Pennant on a pole', hanging: 'Hanging banner', plaque: 'Gilded plaque', stone: 'Carved stone', cartouche: 'Cartouche', seal: 'Wax seal' };
const CLOTH = { parchment: ['#efdcae', 'Parchment'], red: ['#a8322a', 'Madder red'], blue: ['#2c4c9a', 'Lapis blue'], green: ['#3d6e45', 'Verdigris'], gold: ['#d6aa3e', 'Gold'], white: ['#f4eedf', 'Linen'], black: ['#26221e', 'Black'] };
const darkCloth = c => ['red', 'blue', 'green', 'black'].includes(c);
// the space around the letters that each banner needs, as [left, top, right, bottom]
function bannerPad(o, l) {
  const s = o.size; switch (o.bg) {
    case 'scroll': return [s * 1.9, Math.max(0, s * 1.5 - l.H) / 2 + s * .35, s * 1.9, Math.max(0, s * 1.5 - l.H) / 2 + s * .65];
    case 'parchment': return [s * .9, s * 1.05, s * .9, s * 1.05];
    case 'pennant': return [s * 1.2, s * .9, s * 2.2, s * .7];
    case 'hanging': return [s * .8, s * 1.4, s * .8, s * 1.7];
    case 'plaque': return [s * .95, s * .7, s * .95, s * .7];
    case 'stone': return [s * .9, s * .65, s * .9, s * .65];
    case 'cartouche': return [s * 1.6, s * 1.1, s * 1.6, s * 1.1];
    case 'seal': { const R = Math.max(l.W, l.H) * .62 + s * .5; return [R - l.W / 2, R - l.H / 2, R - l.W / 2, R - l.H / 2]; }
    default: return [0, 0, 0, 0];
  }
}
function drawBanner(x, o, l) {
  const s = o.size, [pl, pt, pr, pb] = bannerPad(o, l), X0 = l.box[0] - pl, Y0 = l.box[1] - pt, X1 = l.box[2] + pr, Y1 = l.box[3] + pb, W = X1 - X0, H = Y1 - Y0, ink = '#2e1f12', lw = Math.max(1.4, s * .045);
  const base = (CLOTH[o.bgc] || CLOTH[o.bg === 'stone' ? 'white' : 'parchment'])[0];
  const lin = (x0, y0, x1, y1, stops) => { const g = x.createLinearGradient(x0, y0, x1, y1); stops.forEach(([t, c]) => g.addColorStop(t, c)); return g; };
  x.save(); x.lineJoin = 'round'; x.lineCap = 'round'; x.strokeStyle = ink; x.lineWidth = lw;
  const shadow = f => { x.save(); x.shadowColor = 'rgba(30,15,0,.35)'; x.shadowBlur = s * .35; x.shadowOffsetY = s * .12; f(); x.restore(); };
  switch (o.bg) {
    case 'scroll': { // a ribbon with folded, forked tails
      const h = H * .62, cy = (Y0 + Y1) / 2 - H * .05, bend = h * .22, inner = [X0 + s * 1.15, X1 - s * 1.15], tail = s * 1.15;
      for (const sd of [-1, 1]) { // tails behind
        const ex = sd < 0 ? X0 : X1, ix = sd < 0 ? inner[0] : inner[1], ty = cy + h * .32;
        x.beginPath(); x.moveTo(ix, ty - h / 2); x.lineTo(ex, ty - h / 2 + bend * .2); x.lineTo(ex + sd * -tail * .45, ty); x.lineTo(ex, ty + h / 2 + bend * .2); x.lineTo(ix, ty + h / 2); x.closePath();
        x.fillStyle = lin(0, ty - h / 2, 0, ty + h / 2, [[0, shade(base, -.18)], [1, shade(base, -.38)]]); shadow(() => x.fill()); x.fill(); x.stroke();
        x.beginPath(); x.moveTo(ix, cy + h / 2 - bend * .1); x.lineTo(ix, ty + h / 2); x.lineTo(ix + sd * s * .55, cy + h / 2 - bend * .1); x.closePath(); x.fillStyle = shade(base, -.55); x.fill(); x.stroke();
      }
      x.beginPath(); x.moveTo(inner[0], cy - h / 2); x.quadraticCurveTo(0, cy - h / 2 - bend, inner[1], cy - h / 2); x.lineTo(inner[1], cy + h / 2); x.quadraticCurveTo(0, cy + h / 2 - bend, inner[0], cy + h / 2); x.closePath();
      x.fillStyle = lin(0, cy - h / 2 - bend, 0, cy + h / 2, [[0, shade(base, .18)], [.45, base], [1, shade(base, -.22)]]); shadow(() => x.fill()); x.fill(); x.stroke();
      x.lineWidth = lw * .5; x.strokeStyle = hex(shade(base, -.5), .6); x.beginPath(); x.moveTo(inner[0] + s * .2, cy - h / 2 + s * .14); x.quadraticCurveTo(0, cy - h / 2 - bend + s * .14, inner[1] - s * .2, cy - h / 2 + s * .14); x.stroke();
      break;
    }
    case 'parchment': { // unrolled with a roll top and bottom
      const rr = s * .32; x.beginPath(); x.moveTo(X0 + s * .3, Y0 + rr); for (let i = 0; i <= 8; i++) x.lineTo(X0 + s * .3 + jit(rng(i + 3), s * .06), lerp(Y0 + rr, Y1 - rr, i / 8)); x.lineTo(X1 - s * .3, Y1 - rr); for (let i = 8; i >= 0; i--) x.lineTo(X1 - s * .3 + jit(rng(i + 9), s * .06), lerp(Y0 + rr, Y1 - rr, i / 8)); x.closePath();
      x.fillStyle = lin(X0, 0, X1, 0, [[0, shade(base, -.12)], [.15, base], [.85, base], [1, shade(base, -.15)]]); shadow(() => x.fill()); x.fill(); x.stroke();
      for (const y of [Y0 + rr, Y1 - rr]) { x.beginPath(); x.roundRect?.(X0, y - rr, W, rr * 2, rr) ?? x.rect(X0, y - rr, W, rr * 2); x.fillStyle = lin(0, y - rr, 0, y + rr, [[0, shade(base, -.05)], [.35, shade(base, .25)], [1, shade(base, -.45)]]); x.fill(); x.stroke(); x.beginPath(); x.ellipse(X0 + rr * .5, y, rr * .5, rr, 0, 0, TAU); x.ellipse(X1 - rr * .5, y, rr * .5, rr, 0, 0, TAU); x.fillStyle = shade(base, -.4); x.fill(); x.stroke(); }
      break;
    }
    case 'pennant': { // a swallow-tailed flag on a pole with a gilded finial
      const px = X0 + s * .3, top = Y0 - s * .2, fx0 = px + s * .15, fy0 = Y0 + s * .1, fy1 = Y1 - s * .1, wave = s * .25, path = () => { x.beginPath(); x.moveTo(fx0, fy0); for (let i = 1; i <= 10; i++) { const t = i / 10; x.lineTo(lerp(fx0, X1, t), fy0 + Math.sin(t * Math.PI * 1.6) * wave); } x.lineTo(X1 - s * 1.1, (fy0 + fy1) / 2 + Math.sin(Math.PI * 1.6) * wave * .6); x.lineTo(X1, fy1 + Math.sin(Math.PI * 1.6) * wave); for (let i = 10; i >= 0; i--) { const t = i / 10; x.lineTo(lerp(fx0, X1, t), fy1 + Math.sin(t * Math.PI * 1.6) * wave); } x.closePath(); };
      path(); x.fillStyle = lin(fx0, 0, X1, 0, [[0, shade(base, -.2)], [.25, shade(base, .15)], [.5, shade(base, -.1)], [.75, shade(base, .12)], [1, shade(base, -.18)]]); shadow(() => x.fill()); x.fill(); x.stroke();
      x.lineWidth = lw * 2.4; x.strokeStyle = '#5a3a1e'; x.beginPath(); x.moveTo(px, top); x.lineTo(px, Y1 + s * 1.4); x.stroke(); x.lineWidth = lw; x.strokeStyle = ink;
      x.beginPath(); x.arc(px, top - s * .12, s * .2, 0, TAU); x.fillStyle = lin(px - s * .2, 0, px + s * .2, 0, [[0, '#8a6418'], [.5, '#f3d27a'], [1, '#8a6418']]); x.fill(); x.stroke();
      break;
    }
    case 'hanging': { // a gonfalon hanging from a rod, with three points
      const rod = Y0 + s * .25, path = () => { x.beginPath(); x.moveTo(X0, rod); x.lineTo(X1, rod); x.lineTo(X1, Y1 - s * .9); x.lineTo(X1 - W / 6, Y1); x.lineTo(X1 - W / 3, Y1 - s * .9); x.lineTo(0, Y1); x.lineTo(X0 + W / 3, Y1 - s * .9); x.lineTo(X0 + W / 6, Y1); x.lineTo(X0, Y1 - s * .9); x.closePath(); };
      path(); x.fillStyle = lin(X0, 0, X1, 0, [[0, shade(base, -.25)], [.2, base], [.5, shade(base, .12)], [.8, base], [1, shade(base, -.25)]]); shadow(() => x.fill()); x.fill(); x.stroke();
      x.save(); path(); x.clip(); x.strokeStyle = '#d6aa3e'; x.lineWidth = s * .12; x.beginPath(); x.rect(X0 + s * .25, rod + s * .25, W - s * .5, H); x.stroke(); x.restore();
      x.lineWidth = lw * 2.4; x.strokeStyle = '#5a3a1e'; x.beginPath(); x.moveTo(X0 - s * .4, rod); x.lineTo(X1 + s * .4, rod); x.stroke();
      for (const ex of [X0 - s * .45, X1 + s * .45]) { x.beginPath(); x.arc(ex, rod, s * .16, 0, TAU); x.fillStyle = '#d6aa3e'; x.fill(); x.lineWidth = lw; x.strokeStyle = ink; x.stroke(); }
      x.beginPath(); x.moveTo(X0 + W * .3, rod); x.lineTo(0, rod - s * .9); x.lineTo(X1 - W * .3, rod); x.lineWidth = lw; x.strokeStyle = ink; x.stroke();
      break;
    }
    case 'plaque': { // a gilded, bevelled frame round a parchment panel
      const b = s * .32, gold = lin(X0, Y0, X1, Y1, [[0, '#8f6516'], [.25, '#f2d27c'], [.5, '#b5852a'], [.75, '#f5dc90'], [1, '#7d5612']]);
      x.beginPath(); x.rect(X0, Y0, W, H); x.fillStyle = gold; shadow(() => x.fill()); x.fill(); x.stroke();
      x.beginPath(); x.rect(X0 + b, Y0 + b, W - 2 * b, H - 2 * b); x.fillStyle = (CLOTH[o.bgc] || CLOTH.parchment)[0]; x.fill(); x.stroke();
      x.lineWidth = lw * .6; x.beginPath(); x.rect(X0 + b * .45, Y0 + b * .45, W - b * .9, H - b * .9); x.strokeStyle = 'rgba(80,50,10,.6)'; x.stroke();
      for (const [cx, cy] of [[X0 + b / 2, Y0 + b / 2], [X1 - b / 2, Y0 + b / 2], [X1 - b / 2, Y1 - b / 2], [X0 + b / 2, Y1 - b / 2]]) { x.beginPath(); for (let i = 0; i < 8; i++) { const a = i / 8 * TAU, rr = i % 2 ? b * .22 : b * .45; x.lineTo(cx + Math.cos(a) * rr, cy + Math.sin(a) * rr); } x.closePath(); x.fillStyle = '#9e2f28'; x.fill(); x.lineWidth = lw * .6; x.strokeStyle = ink; x.stroke(); }
      break;
    }
    case 'stone': { // a carved stone tablet
      const b = s * .2, g = lin(X0, Y0, X1, Y1, [[0, '#cfc8ba'], [.5, '#a9a195'], [1, '#8a8276']]);
      x.beginPath(); x.moveTo(X0 + b, Y0); x.lineTo(X1 - b, Y0); x.lineTo(X1, Y0 + b); x.lineTo(X1, Y1 - b); x.lineTo(X1 - b, Y1); x.lineTo(X0 + b, Y1); x.lineTo(X0, Y1 - b); x.lineTo(X0, Y0 + b); x.closePath(); x.fillStyle = g; shadow(() => x.fill()); x.fill(); x.strokeStyle = '#3d3a35'; x.stroke();
      x.beginPath(); x.rect(X0 + b * 1.4, Y0 + b * 1.4, W - b * 2.8, H - b * 2.8); x.strokeStyle = 'rgba(255,255,255,.55)'; x.lineWidth = lw * .8; x.stroke(); x.save(); x.translate(-lw * .7, -lw * .7); x.strokeStyle = 'rgba(40,36,30,.6)'; x.stroke(); x.restore();
      const r = rng(5); x.strokeStyle = 'rgba(50,45,40,.35)'; x.lineWidth = lw * .5; x.beginPath(); for (let i = 0; i < 5; i++) { const sx = lerp(X0, X1, r()), sy = lerp(Y0, Y1, r()); x.moveTo(sx, sy); x.lineTo(sx + jit(r, s * .6), sy + jit(r, s * .4)); x.lineTo(sx + jit(r, s * .9), sy + jit(r, s * .7)); } x.stroke();
      break;
    }
    case 'cartouche': { // a framed panel with rolled scrolls at the corners
      const cx = (X0 + X1) / 2, cy = (Y0 + Y1) / 2, rx = W / 2 - s * .4, ry = H / 2 - s * .3;
      x.beginPath(); x.moveTo(cx - rx, cy - ry + s * .4); x.quadraticCurveTo(cx, cy - ry - s * .6, cx + rx, cy - ry + s * .4); x.quadraticCurveTo(cx + rx + s * .5, cy, cx + rx, cy + ry - s * .4); x.quadraticCurveTo(cx, cy + ry + s * .6, cx - rx, cy + ry - s * .4); x.quadraticCurveTo(cx - rx - s * .5, cy, cx - rx, cy - ry + s * .4); x.closePath();
      x.fillStyle = lin(0, Y0, 0, Y1, [[0, shade(base, .15)], [1, shade(base, -.15)]]); shadow(() => x.fill()); x.fill(); x.stroke(); x.save(); x.lineWidth = lw * .5; x.translate(cx, cy); x.scale(.9, .86); x.translate(-cx, -cy); x.stroke(); x.restore();
      for (const [sx, sy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) { const ex = cx + sx * rx, ey = cy + sy * (ry - s * .4); x.beginPath(); x.moveTo(ex, ey); x.bezierCurveTo(ex + sx * s * .9, ey - sy * s * .1, ex + sx * s * 1.1, ey + sy * s * .7, ex + sx * s * .55, ey + sy * s * .6); x.bezierCurveTo(ex + sx * s * .25, ey + sy * s * .55, ex + sx * s * .3, ey + sy * s * .25, ex + sx * s * .55, ey + sy * s * .3); x.lineWidth = lw * 1.4; x.stroke(); x.beginPath(); x.arc(ex + sx * s * .62, ey + sy * s * .42, s * .18, 0, TAU); x.fillStyle = shade(base, -.35); x.fill(); x.lineWidth = lw; x.stroke(); }
      break;
    }
    case 'seal': { // red wax, pressed
      const cx = (X0 + X1) / 2, cy = (Y0 + Y1) / 2, R = Math.min(W, H) / 2, r = rng(3), wax = (CLOTH[o.bgc] && o.bgc !== 'parchment' ? CLOTH[o.bgc][0] : '#9a2420');
      x.beginPath(); for (let i = 0; i < 28; i++) { const a = i / 28 * TAU, rr = R * (.93 + r() * .09); x.lineTo(cx + Math.cos(a) * rr, cy + Math.sin(a) * rr); } x.closePath();
      x.fillStyle = x.createRadialGradient(cx - R * .3, cy - R * .3, R * .1, cx, cy, R); x.fillStyle.addColorStop(0, shade(wax, .35)); x.fillStyle.addColorStop(.7, wax); x.fillStyle.addColorStop(1, shade(wax, -.45)); shadow(() => x.fill()); x.fill();
      x.beginPath(); x.arc(cx, cy, R * .72, 0, TAU); x.strokeStyle = hex(shade(wax, -.5), .8); x.lineWidth = s * .08; x.stroke(); x.beginPath(); x.arc(cx + s * .03, cy + s * .03, R * .72, 0, TAU); x.strokeStyle = hex(shade(wax, .4), .5); x.lineWidth = s * .04; x.stroke();
      break;
    }
  }
  x.restore();
}
function textInk(o) { if (o.col) return o.col; if (o.bg === 'stone') return '#3d3a35'; if (o.bg === 'seal' || (o.bg && o.bg !== 'none' && darkCloth(o.bgc))) return '#f6ecd2'; if (o.bg && o.bg !== 'none') return '#2e1f12'; return INK(); }
function drawText(x, o) {
  const l = textLayout(o), col = textInk(o), banner = o.bg && o.bg !== 'none' && !o.bend, halo = dark() ? '#11131b' : (PAPERS[doc.paper]?.light || '#f6e8c6');
  if (banner) drawBanner(x, o, l);
  x.font = fontOf(o); x.textAlign = 'center'; x.textBaseline = 'middle'; x.lineJoin = 'round';
  l.g.forEach(([ch, px, py, a], i) => {
    x.save(); x.translate(px, py); if (a) x.rotate(a);
    if (i === 0 && o.rubric === 'gilded' && ch.trim()) { // an illuminated initial: a gold letter on a lapis square
      const S = o.size * 1.22; x.save(); x.fillStyle = '#24408e'; x.fillRect(-S / 2, -S / 2, S, S); x.strokeStyle = '#d6aa3e'; x.lineWidth = o.size * .09; x.strokeRect(-S / 2, -S / 2, S, S); x.strokeStyle = '#2e1f12'; x.lineWidth = o.size * .025; x.strokeRect(-S / 2 - o.size * .045, -S / 2 - o.size * .045, S + o.size * .09, S + o.size * .09);
      x.fillStyle = 'rgba(255,255,255,.75)'; for (let k = 0; k < 10; k++) { const t = k / 10 * TAU; x.beginPath(); x.arc(Math.cos(t) * S * .36, Math.sin(t) * S * .36, o.size * .025, 0, TAU); x.fill(); } x.restore();
      const g = x.createLinearGradient(0, -o.size / 2, 0, o.size / 2); g.addColorStop(0, '#f6dc8e'); g.addColorStop(.5, '#c99a2e'); g.addColorStop(1, '#8a6418'); x.fillStyle = g; x.fillText(ch, 0, 0); x.restore(); return;
    }
    if (o.halo && !banner) { x.strokeStyle = halo; x.lineWidth = o.size * .2; x.strokeText(ch, 0, 0); }
    if (o.bg === 'stone') { x.fillStyle = 'rgba(255,255,255,.5)'; x.fillText(ch, o.size * .03, o.size * .04); }
    x.fillStyle = (o.rubric === 'red' || o.rubric === true) && i === 0 ? (col === '#9e2f28' ? '#24408e' : '#9e2f28') : col; x.fillText(ch, 0, 0); x.restore();
  });
}
function drawStroke(x, o) {
  const p = dense(o.pts, false, Math.max(2, o.wd * .4)), col = o.col || STROKES[o.k].col, w = o.wd, r = rng(o.seed || 1);
  x.lineCap = 'round'; x.lineJoin = 'round';
  const line = (pts, wd, c, dash) => { x.beginPath(); trace(x, pts, false); x.lineWidth = wd; x.strokeStyle = c; x.setLineDash(dash || []); x.stroke(); x.setLineDash([]); };
  switch (o.k) {
    case 'river': { // a band that widens towards the mouth, with darker banks
      const n = p.length / 2, edge = shade(col, -.45);
      for (const [c, add] of [[edge, 3.2], [col, 0]]) { x.strokeStyle = c; for (let i = 0; i < n - 1; i++) { const t = i / (n - 1); x.lineWidth = Math.max(1.5, w * (.3 + .7 * t)) + add; x.beginPath(); x.moveTo(p[2 * i], p[2 * i + 1]); x.lineTo(p[2 * i + 2], p[2 * i + 3]); x.stroke(); } }
      x.strokeStyle = shade(col, .35); x.lineWidth = Math.max(1, w * .12); x.setLineDash([w * 1.4, w * 1.8]); x.beginPath(); trace(x, offset(p, -w * .12), false); x.stroke(); x.setLineDash([]); break;
    }
    case 'road': line(p, w + 4, dark() ? 'rgba(0,0,0,.25)' : 'rgba(255,250,235,.7)'); line(p, w, col, [w * 3.2, w * 1.6]); break;
    case 'trail': line(p, w, col, [.1, w * 2.2]); break;
    case 'border': line(p, w * 3.5, hex(col, .22)); line(p, w, col, [w * 4, w * 1.4, w * .6, w * 1.4]); break;
    case 'route': { line(p, w, col, [w * 2.5, w * 2]); const n = p.length / 2; if (n > 2) { const ax = p[2 * n - 2], ay = p[2 * n - 1], bx = p[2 * n - 6] ?? p[0], by = p[2 * n - 5] ?? p[1], a = Math.atan2(ay - by, ax - bx); x.beginPath(); x.moveTo(ax + Math.cos(a) * w * 2, ay + Math.sin(a) * w * 2); x.lineTo(ax + Math.cos(a + 2.5) * w * 3.5, ay + Math.sin(a + 2.5) * w * 3.5); x.lineTo(ax + Math.cos(a - 2.5) * w * 3.5, ay + Math.sin(a - 2.5) * w * 3.5); x.closePath(); x.fillStyle = col; x.fill(); } break; }
    case 'wall': { line(p, w, col); const [nx, ny] = normals(p); x.lineWidth = w * .8; x.strokeStyle = col; x.beginPath(); for (let i = 1; i < p.length / 2 - 1; i += Math.max(1, Math.round(w * 2.6 / Math.max(2, w * .4)))) { x.moveTo(p[2 * i], p[2 * i + 1]); x.lineTo(p[2 * i] + nx[i] * w * 1.4, p[2 * i + 1] + ny[i] * w * 1.4); } x.stroke(); break; }
    case 'coast': { for (let i = 3; i >= 1; i--) line(offset(p, i * 7 + 2), Math.max(.8, w * .45), hex(col, .5 - i * .1)); line(p, w, col); break; }
    case 'paint': { x.globalAlpha = .75; line(p, w, col); x.globalAlpha = .35; line(offset(p, w * .2), w * .5, shade(col, -.3)); x.globalAlpha = 1; void r; break; }
    default: line(p, w, col);
  }
}
function scatter(o, sz, spacing, jitter) { // points inside the area, back to front
  const r = rng(o.seed || 1), [a, b, c, d] = bounds(o.pts), pts = [];
  for (let y = b; y <= d; y += spacing * .8) for (let x = a; x <= c; x += spacing) { const px = x + jit(r, spacing * jitter) + ((y / spacing | 0) % 2) * spacing * .5, py = y + jit(r, spacing * jitter * .8); if (inside(o.pts, px, py)) pts.push([px, py, .8 + r() * .45, r()]); }
  return pts.sort((u, v) => u[1] - v[1]);
}
function drawArea(x, o, fill) {
  const ink = INK(), col = o.col || AREAS[o.k].col, sz = o.sz || AREAS[o.k].sz, dens = o.dens ?? 1, r = rng((o.seed || 1) + 7);
  switch (o.k) {
    case 'forest': case 'pines': {
      wash(x, o.pts, col, .5);
      const g = o.k === 'pines' ? 'pine' : 'tree', mix = o.k === 'forest' ? .2 : 0;
      for (const [px, py, k, t] of scatter(o, sz, sz * .55 / dens, .35)) { const gg = t < mix ? 'pine' : g, G = GLYPHS[gg], s = sz / G.h * k; x.save(); x.translate(px, py - G.h * s / 2); drawGlyph(x, gg, G.w * s, G.h * s, rng((px * 31 + py) | 0), ink, fill, col); x.restore(); }
      break;
    }
    case 'mountains': case 'hills': {
      wash(x, o.pts, col, .25); const g = o.k === 'hills' ? 'hill' : 'mountain', G = GLYPHS[g];
      for (const [px, py, k, t] of scatter(o, sz, sz * .62 / dens, .4)) { const s = sz / G.w * k * (g === 'mountain' && t > .82 ? 1.25 : 1); x.save(); x.translate(px, py - G.h * s / 2); drawGlyph(x, g === 'mountain' && t > .82 ? 'peak' : g, G.w * s, G.h * s, rng((px * 17 + py) | 0), ink, fill, shade(col, -.2)); x.restore(); }
      break;
    }
    case 'water': {
      wash(x, o.pts, col, .55); const [cx, cy] = (() => { const b = bounds(o.pts); return [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]; })();
      x.save(); x.beginPath(); trace(x, o.pts, true); x.clip(); x.strokeStyle = hex(shade(col, -.45), .6); x.lineWidth = 1.6;
      for (const f of [.9, .8]) { x.beginPath(); trace(x, o.pts.map((v, i) => i % 2 ? cy + (v - cy) * f : cx + (v - cx) * f), true); x.setLineDash([12, 9]); x.stroke(); } x.setLineDash([]);
      for (const [px, py] of scatter(o, sz, sz * 1.6 / dens, .45).filter((_, i) => i % 2 === 0)) { x.save(); x.translate(px, py); drawGlyph(x, 'wave', sz * .7, sz * .26, r, shade(col, -.5), fill); x.restore(); }
      x.restore(); x.beginPath(); trace(x, o.pts, true); x.strokeStyle = hex(shade(col, -.55), .8); x.lineWidth = 2; x.stroke(); break;
    }
    case 'field': {
      wash(x, o.pts, col, .42); x.save(); x.beginPath(); trace(x, o.pts, true); x.clip(); const b = bounds(o.pts), ang = (o.seed % 180) / 180 * Math.PI, gap = Math.max(5, sz) / dens, L = Math.hypot(b[2] - b[0], b[3] - b[1]);
      x.translate((b[0] + b[2]) / 2, (b[1] + b[3]) / 2); x.rotate(ang); x.strokeStyle = hex(shade(col, -.5), .55); x.lineWidth = 1.3; x.beginPath(); for (let i = -L / 2; i < L / 2; i += gap) { x.moveTo(-L / 2, i); x.lineTo(L / 2, i + jit(r, 1.5)); } x.stroke(); x.restore();
      x.beginPath(); trace(x, o.pts, true); x.strokeStyle = hex(shade(col, -.5), .7); x.lineWidth = 1.5; x.setLineDash([3, 4]); x.stroke(); x.setLineDash([]); break;
    }
    case 'marsh': { wash(x, o.pts, col, .4); for (const [px, py, k] of scatter(o, sz, sz * 1.3 / dens, .5)) { x.save(); x.translate(px, py); drawGlyph(x, 'tuft', sz * k, sz * .65 * k, r, shade(col, -.55), fill); x.restore(); } break; }
    case 'region': { x.save(); x.beginPath(); trace(x, o.pts, true); x.fillStyle = hex(col, .14); x.fill(); x.clip(); x.lineWidth = 22; x.strokeStyle = hex(col, .22); x.stroke(); x.restore(); x.beginPath(); trace(x, o.pts, true); x.lineWidth = 3; x.strokeStyle = col; x.setLineDash([16, 6, 3, 6]); x.stroke(); x.setLineDash([]); break; }
    case 'land': { const b = bounds(o.pts), cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2; for (let i = 3; i >= 1; i--) { x.beginPath(); trace(x, o.pts.map((v, j) => { const c0 = j % 2 ? cy : cx, d = v - c0, l = Math.abs(d) || 1; return v + Math.sign(d) * Math.min(l, 1) * i * 9; }), true); x.strokeStyle = hex(shade(col, -.6), .42 - i * .1); x.lineWidth = 1.4; x.stroke(); } wash(x, o.pts, col, .45); x.beginPath(); trace(x, o.pts, true); x.strokeStyle = ink; x.lineWidth = 2.6; x.stroke(); break; }
    default: wash(x, o.pts, col, .45);
  }
}
// strokes, areas and signs are drawn once into their own little canvas and reused until they change
const CACHE = new WeakMap();
// (drawing straight onto the page would multiply every pen stroke with the one under it, so even exports go through a canvas of their own)
function cached(ctx, o, q, painter, temp) {
  const [a, b, c, d] = boxOf(o), sc = q * o.s, W = Math.ceil((c - a) * sc), H = Math.ceil((d - b) * sc);
  if (W < 1 || H < 1) return;
  if (W * H > 24e6) { ctx.save(); ctx.globalCompositeOperation = 'source-over'; painter(ctx); ctx.restore(); return; } // too big for a canvas of its own
  const tk = o.t === 'text' ? (o.bg && o.bg !== 'none' && !o.bend ? .5 : .3) : o.t === 'area' ? 1 : o.t === 'glyph' ? .85 : .55, paint = x => { painter(x); texture(x, [a, b, c, d], o.s, tk); };
  if (temp) { const cv = el('canvas', { width: W, height: H }), x = cv.getContext('2d'); x.setTransform(sc, 0, 0, sc, -a * sc, -b * sc); paint(x); ctx.drawImage(cv, 0, 0, W, H, a, b, W / sc, H / sc); return; }
  const key = `${o._v || 0}|${sc.toFixed(3)}|${doc.paper}|${o.t === 'text' ? [o.txt, o.font, o.size, o.bend, o.ls, o.align, o.bg, o.bgc, o.col, o.halo, o.rubric, fontsReady].join('~') : ''}`;
  let e = CACHE.get(o);
  if (!e || e.key !== key) {
    const cv = e?.cv && e.cv.width >= W && e.cv.height >= H && e.cv.width < W * 1.5 ? e.cv : el('canvas', { width: W, height: H });
    const x = cv.getContext('2d'); x.setTransform(1, 0, 0, 1, 0, 0); x.clearRect(0, 0, cv.width, cv.height); x.setTransform(sc, 0, 0, sc, -a * sc, -b * sc); paint(x);
    e = { cv, key, W, H }; CACHE.set(o, e);
  }
  ctx.drawImage(e.cv, 0, 0, e.W, e.H, a, b, e.W / sc, e.H / sc);
}
const TINT = new Map();
function tinted(rec, a, col) {
  const k = a.id + col + (rec === FULL.get(a.id) ? 'f' : ''); let c = TINT.get(k); if (c) return c;
  c = el('canvas', { width: rec.im.naturalWidth, height: rec.im.naturalHeight }); const x = c.getContext('2d');
  x.drawImage(rec.im, 0, 0); x.globalCompositeOperation = 'source-in'; x.fillStyle = col; x.fillRect(0, 0, c.width, c.height); TINT.set(k, c); return c;
}
function drawObj(ctx, o, q, out) {
  if (o.hide) return;
  ctx.save(); ctx.translate(o.x, o.y); ctx.rotate(o.r); ctx.scale(o.fx ? -o.s : o.s, o.s); ctx.globalAlpha = o.o ?? 1;
  const fill = dark() ? (PAPERS[doc.paper].light) : '#ffffff';
  if (o.t === 'img') {
    const a = A(o.a), want = Math.max(o.bw, o.bh) * o.s * q, full = out && want > Math.max(a.w, a.h) * .55 && FULL.get(a.id)?.ok;
    const rec = full ? FULL.get(a.id) : image(a);
    if (rec.ok) {
      const st = o.style || 'orig';
      if (o.shadow) { ctx.shadowColor = 'rgba(20,10,0,.38)'; ctx.shadowBlur = 14 * o.s * q; ctx.shadowOffsetX = 4 * o.s * q; ctx.shadowOffsetY = 6 * o.s * q; }
      if (st === 'ink' || st === 'sepia' || st === 'faded') ctx.globalCompositeOperation = paintBlend();
      if (st === 'sepia') ctx.filter = 'sepia(1) saturate(.75) contrast(1.05)'; else if (st === 'faded') { ctx.filter = 'grayscale(.45) contrast(.9) brightness(1.05)'; ctx.globalAlpha *= .8; }
      ctx.drawImage(st === 'silhouette' ? tinted(rec, a, o.col || INK()) : rec.im, -o.bw / 2, -o.bh / 2, o.bw, o.bh);
    } else if (!out) { ctx.fillStyle = 'rgba(120,90,40,.14)'; ctx.fillRect(-o.bw / 2, -o.bh / 2, o.bw, o.bh); }
  } else if (o.t === 'text') { if (!dark() && !(o.bg && o.bg !== 'none') && textInk(o) !== '#f6ecd2') ctx.globalCompositeOperation = 'multiply'; cached(ctx, o, q, x => drawText(x, o), out); }
  else {
    ctx.globalCompositeOperation = o.k === 'paint' ? paintBlend() : paintBlend();
    const painter = x => { if (o.t === 'glyph') drawGlyph(x, o.g, o.w, o.h, rng(o.seed || 1), INK(), fill, o.col); else if (o.t === 'stroke') drawStroke(x, o); else drawArea(x, o, fill); };
    cached(ctx, o, q, painter, out);
  }
  ctx.restore();
}

// ---------------------------------------------------------------- paper, frame and the Tutla mark
let paperCache = null;
function paper() {
  const P = PAPERS[doc.paper]; if (!P.base) return null;
  const key = `${doc.paper}|${doc.w}|${doc.h}|${doc.age}|${doc.seed}`; if (paperCache?.key === key) return paperCache.cv;
  const k = Math.min(1, 2600 / Math.max(doc.w, doc.h)), W = Math.round(doc.w * k), H = Math.round(doc.h * k), cv = el('canvas', { width: W, height: H }), x = cv.getContext('2d'), r = rng(doc.seed || 1), age = doc.age ?? .45;
  x.fillStyle = P.base; x.fillRect(0, 0, W, H);
  if (doc.paper === 'royal') { x.strokeStyle = 'rgba(227,182,74,.16)'; x.lineWidth = 1.2; const s = 56 * k * 1.4; x.beginPath(); for (let i = -H; i < W + H; i += s) { x.moveTo(i, 0); x.lineTo(i + H, H); x.moveTo(i, H); x.lineTo(i + H, 0); } x.stroke(); }
  if (doc.paper === 'gold') { const g = x.createLinearGradient(0, 0, W, H); g.addColorStop(0, 'rgba(255,240,180,.5)'); g.addColorStop(.45, 'rgba(255,255,255,0)'); g.addColorStop(.55, 'rgba(255,248,210,.35)'); g.addColorStop(1, 'rgba(120,80,10,.3)'); x.fillStyle = g; x.fillRect(0, 0, W, H); }
  const blot = (n, col, amin, amax, rmin, rmax) => { for (let i = 0; i < n; i++) { const cx = r() * W, cy = r() * H, rad = lerp(rmin, rmax, r()) * Math.max(W, H), g = x.createRadialGradient(cx, cy, 0, cx, cy, rad); g.addColorStop(0, hex(col, lerp(amin, amax, r()))); g.addColorStop(1, hex(col, 0)); x.fillStyle = g; x.fillRect(cx - rad, cy - rad, rad * 2, rad * 2); } };
  blot(26, P.spot, .03, .09 * (.4 + age), .05, .22); blot(14, P.light, .05, .16, .05, .2);
  if (!P.dark) { blot(Math.round(age * 10), P.spot, .05, .14 * age, .01, .04); } // stains
  // grain: a noise tile laid over the whole sheet
  const t = el('canvas', { width: 180, height: 180 }), tx = t.getContext('2d'), id = tx.createImageData(180, 180);
  for (let i = 0; i < id.data.length; i += 4) { const v = 128 + (r() - .5) * 90; id.data[i] = id.data[i + 1] = id.data[i + 2] = v; id.data[i + 3] = 255; }
  tx.putImageData(id, 0, 0); x.save(); x.globalCompositeOperation = 'overlay'; x.globalAlpha = P.dark ? .07 : .12; x.fillStyle = x.createPattern(t, 'repeat'); x.fillRect(0, 0, W, H); x.restore();
  x.strokeStyle = hex(P.spot, .05 + age * .04); x.lineWidth = 1; x.beginPath(); for (let i = 0; i < 260; i++) { const a = r() * TAU, px = r() * W, py = r() * H, l = 10 + r() * 40; x.moveTo(px, py); x.quadraticCurveTo(px + Math.cos(a) * l * .5 + jit(r, 6), py + Math.sin(a) * l * .5 + jit(r, 6), px + Math.cos(a) * l, py + Math.sin(a) * l); } x.stroke();
  // darker, burnt-looking edges
  const g = x.createRadialGradient(W / 2, H / 2, Math.min(W, H) * .35, W / 2, H / 2, Math.hypot(W, H) * .55); g.addColorStop(0, hex(P.spot, 0)); g.addColorStop(1, hex(P.spot, .15 + age * .5)); x.fillStyle = g; x.fillRect(0, 0, W, H);
  if (age > .3 && !P.dark) { x.save(); x.globalAlpha = (age - .3) * .9; x.strokeStyle = hex(shade(P.spot, -.5), .5); x.filter = 'blur(6px)'; x.lineWidth = 18 * k; x.strokeRect(0, 0, W, H); x.restore(); }
  paperCache = { key, cv }; return cv;
}
function drawFrame(x) {
  const f = doc.frame; if (f === 'none') return;
  const m = Math.min(doc.w, doc.h), ink = INK(), inset = m * .03, W = doc.w, H = doc.h; x.save(); x.strokeStyle = ink; x.lineJoin = 'miter';
  if (f === 'rule') { x.lineWidth = m * .003; x.strokeRect(inset, inset, W - 2 * inset, H - 2 * inset); }
  else if (f === 'double' || f === 'map') {
    x.lineWidth = m * .0055; x.strokeRect(inset, inset, W - 2 * inset, H - 2 * inset); const i2 = inset + m * .014; x.lineWidth = m * .0018; x.strokeRect(i2, i2, W - 2 * i2, H - 2 * i2);
    if (f === 'map') { // the black and white scale bar of old maps
      const a = inset + m * .0035, b = i2 - m * .0012, s = m * .045; x.fillStyle = ink;
      for (let px = a, i = 0; px < W - a; px += s, i++) if (i % 2) { x.fillRect(px, a, Math.min(s, W - a - px), b - a); x.fillRect(px, H - b, Math.min(s, W - a - px), b - a); }
      for (let py = a, i = 0; py < H - a; py += s, i++) if (i % 2) { x.fillRect(a, py, b - a, Math.min(s, H - a - py)); x.fillRect(W - b, py, b - a, Math.min(s, H - a - py)); }
      x.lineWidth = m * .0012; x.strokeRect(a, a, W - 2 * a, H - 2 * a);
    }
    const c = m * .03; for (const [cx, cy] of [[inset, inset], [W - inset, inset], [W - inset, H - inset], [inset, H - inset]]) { x.save(); x.translate(cx, cy); x.rotate(Math.PI / 4); x.fillStyle = dark() ? '#c99a2e' : '#9e2f28'; x.fillRect(-c / 2, -c / 2, c, c); x.strokeRect(-c / 2, -c / 2, c, c); x.restore(); }
  } else if (f === 'vines' || f === 'gothic') {
    const r = rng(doc.seed || 1), ink2 = dark() ? '#e9d9b0' : '#2e1f12', lw = m * .0025;
    x.lineWidth = lw * 1.6; x.strokeStyle = ink2; x.strokeRect(inset, inset, W - 2 * inset, H - 2 * inset); x.lineWidth = lw * .7; x.strokeRect(inset + m * .03, inset + m * .03, W - 2 * inset - m * .06, H - 2 * inset - m * .06);
    const mid = inset + m * .015, sides = [[mid, mid, W - mid, mid], [W - mid, mid, W - mid, H - mid], [W - mid, H - mid, mid, H - mid], [mid, H - mid, mid, mid]];
    for (const [x0, y0, x1, y1] of sides) {
      const L = Math.hypot(x1 - x0, y1 - y0), ux = (x1 - x0) / L, uy = (y1 - y0) / L, nx = -uy, ny = ux, amp = m * .009, step = m * .05, n = Math.floor(L / step);
      if (f === 'vines') {
        x.beginPath(); for (let i = 0; i <= n * 4; i++) { const t = i / (n * 4) * L, wv = Math.sin(t / step * Math.PI) * amp; const px = x0 + ux * t + nx * wv, py = y0 + uy * t + ny * wv; i ? x.lineTo(px, py) : x.moveTo(px, py); } x.strokeStyle = '#3d6e45'; x.lineWidth = lw * 1.4; x.stroke();
        for (let i = 1; i < n; i++) { const t = i * step, side = i % 2 ? 1 : -1, px = x0 + ux * t, py = y0 + uy * t, a = Math.atan2(uy, ux) + side * .9; x.save(); x.translate(px + nx * side * amp, py + ny * side * amp); x.rotate(a); x.beginPath(); x.ellipse(m * .012, 0, m * .012, m * .005, 0, 0, TAU); x.fillStyle = i % 3 ? '#4f8a55' : '#9e2f28'; x.fill(); x.lineWidth = lw * .5; x.strokeStyle = ink2; x.stroke(); x.restore(); if (i % 2 === 0) { x.beginPath(); x.arc(px - nx * side * amp * 1.4, py - ny * side * amp * 1.4, m * .0035, 0, TAU); x.fillStyle = '#d6aa3e'; x.fill(); } }
      } else {
        x.strokeStyle = '#9e2f28'; x.lineWidth = lw * .9; x.beginPath(); for (let i = 0; i < n; i++) { const t0 = i * step, cx = x0 + ux * (t0 + step / 2), cy = y0 + uy * (t0 + step / 2); x.moveTo(x0 + ux * t0, y0 + uy * t0); x.quadraticCurveTo(cx + nx * amp * 1.6, cy + ny * amp * 1.6, x0 + ux * (t0 + step), y0 + uy * (t0 + step)); x.moveTo(x0 + ux * t0, y0 + uy * t0); x.quadraticCurveTo(cx - nx * amp * 1.6, cy - ny * amp * 1.6, x0 + ux * (t0 + step), y0 + uy * (t0 + step)); } x.stroke();
        x.fillStyle = '#24408e'; for (let i = 0; i <= n; i++) { x.beginPath(); x.arc(x0 + ux * i * step, y0 + uy * i * step, m * .003, 0, TAU); x.fill(); }
      }
    }
    void r; const g = m * .045; for (const [cx, cy] of [[mid, mid], [W - mid, mid], [W - mid, H - mid], [mid, H - mid]]) { x.save(); x.translate(cx, cy); const gr = x.createLinearGradient(-g, -g, g, g); gr.addColorStop(0, '#f6dc8e'); gr.addColorStop(.5, '#c99a2e'); gr.addColorStop(1, '#8a6418'); x.fillStyle = f === 'vines' ? '#24408e' : '#9e2f28'; x.fillRect(-g / 2, -g / 2, g, g); x.strokeStyle = gr; x.lineWidth = m * .006; x.strokeRect(-g / 2, -g / 2, g, g); x.beginPath(); for (let i = 0; i < 8; i++) { const a = i / 8 * TAU, rr = i % 2 ? g * .12 : g * .32; x.lineTo(Math.cos(a) * rr, Math.sin(a) * rr); } x.closePath(); x.fillStyle = gr; x.fill(); x.restore(); }
  } else if (f === 'manuscript') {
    const bw = m * .022, s = m * .06; let i = 0;
    const seg = (x0, y0, x1, y1) => { const L = Math.hypot(x1 - x0, y1 - y0), n = Math.max(1, Math.round(L / s)); for (let k = 0; k < n; k++, i++) { x.beginPath(); x.moveTo(lerp(x0, x1, k / n), lerp(y0, y1, k / n)); x.lineTo(lerp(x0, x1, (k + 1) / n), lerp(y0, y1, (k + 1) / n)); x.strokeStyle = i % 2 ? '#9e2f28' : '#24408e'; x.lineWidth = bw; x.lineCap = 'butt'; x.stroke(); } };
    seg(inset, inset, W - inset, inset); seg(W - inset, inset, W - inset, H - inset); seg(W - inset, H - inset, inset, H - inset); seg(inset, H - inset, inset, inset);
    x.lineWidth = m * .002; x.strokeStyle = ink; x.strokeRect(inset - bw / 2, inset - bw / 2, W - 2 * inset + bw, H - 2 * inset + bw); x.strokeRect(inset + bw / 2, inset + bw / 2, W - 2 * inset - bw, H - 2 * inset - bw);
    const g = m * .04; for (const [cx, cy] of [[inset, inset], [W - inset, inset], [W - inset, H - inset], [inset, H - inset]]) { x.beginPath(); x.arc(cx, cy, g / 2, 0, TAU); x.fillStyle = '#d9a92f'; x.fill(); x.stroke(); x.beginPath(); x.arc(cx, cy, g / 5, 0, TAU); x.fillStyle = '#9e2f28'; x.fill(); }
  }
  x.restore();
}
const ICON = Object.assign(new Image(), { src: '/static/img/icon.png' });
function drawMark(x) { // small and quiet, but on every picture
  const m = Math.min(doc.w, doc.h), size = clamp(m * .017, 13, 42), pad = doc.frame === 'none' ? m * .018 : (doc.frame === 'vines' || doc.frame === 'gothic') ? m * .085 : m * .03 + m * .028, txt = SITE;
  x.save(); x.font = `600 ${size}px "Alegreya Sans", system-ui, sans-serif`; x.textAlign = 'right'; x.textBaseline = 'alphabetic';
  const tw = x.measureText(txt).width, X = doc.w - pad, Y = doc.h - pad, P = PAPERS[doc.paper];
  x.globalAlpha = .78; if (!P.base) { x.fillStyle = 'rgba(0,0,0,.45)'; x.beginPath(); x.roundRect?.(X - tw - size * 1.9, Y - size * 1.05, tw + size * 2.3, size * 1.45, size * .3); x.fill(); }
  x.fillStyle = P.dark || !P.base ? '#f6ecd2' : '#3a2716'; x.fillText(txt, X, Y);
  if (ICON.complete && ICON.naturalWidth) x.drawImage(ICON, X - tw - size * 1.35, Y - size * .92, size * 1.1, size * 1.1);
  x.restore();
}
function drawDoc(x, q, out = false) {
  x.save(); x.beginPath(); x.rect(0, 0, doc.w, doc.h); x.clip();
  const pc = paper(); if (pc) x.drawImage(pc, 0, 0, doc.w, doc.h);
  for (const o of doc.objs) drawObj(x, o, q, out);
  drawFrame(x); drawMark(x); x.restore();
}

// ---------------------------------------------------------------- view
const stage = $('#stage'), cv = $('#cv'), ctx = cv.getContext('2d');
let view = { z: .4, ox: 0, oy: 0 }, dpr = 1, need = false, fontsReady = 0;
function dirty() { if (!need) { need = true; requestAnimationFrame(render); } }
function size() { dpr = Math.min(2, window.devicePixelRatio || 1); const r = stage.getBoundingClientRect(); cv.width = Math.round(r.width * dpr); cv.height = Math.round(r.height * dpr); cv.style.width = r.width + 'px'; cv.style.height = r.height + 'px'; dirty(); }
function fit() { if (!doc) return; const r = stage.getBoundingClientRect(), pad = r.width < 700 ? 16 : 48; view.z = Math.min((r.width - pad * 2) / doc.w, (r.height - pad * 2) / doc.h); view.ox = (r.width - doc.w * view.z) / 2; view.oy = (r.height - doc.h * view.z) / 2; ui.zoom(); dirty(); }
function zoomAt(f, sx, sy) { const z = clamp(view.z * f, .03, 8); view.ox = sx - (sx - view.ox) * z / view.z; view.oy = sy - (sy - view.oy) * z / view.z; view.z = z; ui.zoom(); dirty(); }
const toDoc = (sx, sy) => [(sx - view.ox) / view.z, (sy - view.oy) / view.z];
let live = null, marquee = null, hover = null, brushAt = null;
function render() {
  need = false; if (!doc) return;
  const W = cv.width / dpr, H = cv.height / dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
  ctx.save(); ctx.translate(view.ox, view.oy); ctx.scale(view.z, view.z);
  ctx.shadowColor = 'rgba(0,0,0,.45)'; ctx.shadowBlur = 30; ctx.shadowOffsetY = 8; ctx.fillStyle = '#000'; ctx.fillRect(0, 0, doc.w, doc.h); ctx.shadowColor = 'transparent';
  if (!PAPERS[doc.paper].base) { ctx.fillStyle = ctx.createPattern(checker, 'repeat'); ctx.fillRect(0, 0, doc.w, doc.h); }
  drawDoc(ctx, view.z * dpr);
  if (live) { ctx.save(); ctx.beginPath(); ctx.rect(0, 0, doc.w, doc.h); ctx.clip(); drawObj(ctx, live, view.z * dpr, true); ctx.restore(); }
  ctx.restore();
  // overlays in screen space
  const S = (px, py) => [px * view.z + view.ox, py * view.z + view.oy];
  ctx.lineWidth = 1.5;
  if (hover && !sel.includes(hover) && tool === 'select') { ctx.strokeStyle = 'rgba(227,182,74,.7)'; ctx.setLineDash([5, 4]); poly(corners(hover).map(p => S(...p))); ctx.setLineDash([]); }
  for (const o of sel) { ctx.strokeStyle = o.lock ? '#9aa' : '#e3b64a'; poly(corners(o).map(p => S(...p))); }
  const h = handles(); if (h) {
    ctx.strokeStyle = '#e3b64a'; if (sel.length > 1) { ctx.setLineDash([6, 4]); poly(h.box.map(p => S(...p))); ctx.setLineDash([]); }
    const [rx, ry] = S(...h.rot), [tx, ty] = S(...h.top); ctx.beginPath(); ctx.moveTo(tx, ty); ctx.lineTo(rx, ry); ctx.stroke();
    for (const p of h.box) { const [x, y] = S(...p); ctx.fillStyle = '#fff'; ctx.fillRect(x - 5, y - 5, 10, 10); ctx.strokeRect(x - 5, y - 5, 10, 10); }
    ctx.beginPath(); ctx.arc(rx, ry, 6, 0, TAU); ctx.fillStyle = '#e3b64a'; ctx.fill(); ctx.stroke();
  }
  if (marquee) { const [a, b] = S(marquee[0], marquee[1]), [c, d] = S(marquee[2], marquee[3]); ctx.fillStyle = 'rgba(227,182,74,.12)'; ctx.strokeStyle = '#e3b64a'; ctx.fillRect(a, b, c - a, d - b); ctx.strokeRect(a, b, c - a, d - b); }
  if (brushAt && (tool === 'scatter' || tool === 'erase' || tool === 'glyph')) { const [x, y] = S(...brushAt); ctx.strokeStyle = 'rgba(255,255,255,.8)'; ctx.beginPath(); ctx.arc(x, y, Math.max(6, brushR() * view.z), 0, TAU); ctx.stroke(); ctx.strokeStyle = 'rgba(0,0,0,.5)'; ctx.beginPath(); ctx.arc(x, y, Math.max(6, brushR() * view.z) + 1.5, 0, TAU); ctx.stroke(); }
}
function poly(p) { ctx.beginPath(); p.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)); ctx.closePath(); ctx.stroke(); }
const checker = (() => { const c = el('canvas', { width: 32, height: 32 }), x = c.getContext('2d'); x.fillStyle = '#d6d6d6'; x.fillRect(0, 0, 32, 32); x.fillStyle = '#f4f4f4'; x.fillRect(0, 0, 16, 16); x.fillRect(16, 16, 16, 16); return c; })();
function handles() {
  const s = sel.filter(o => !o.lock); if (!s.length || tool !== 'select') return null;
  let box;
  if (s.length === 1) box = corners(s[0]);
  else { let a = Infinity, b = Infinity, c = -Infinity, d = -Infinity; for (const o of s) for (const [x, y] of corners(o)) { a = Math.min(a, x); b = Math.min(b, y); c = Math.max(c, x); d = Math.max(d, y); } box = [[a, b], [c, b], [c, d], [a, d]]; }
  const top = [(box[0][0] + box[1][0]) / 2, (box[0][1] + box[1][1]) / 2], cen = [(box[0][0] + box[2][0]) / 2, (box[0][1] + box[2][1]) / 2], dx = top[0] - cen[0], dy = top[1] - cen[1], l = Math.hypot(dx, dy) || 1, off = 28 / view.z;
  return { box, top, cen, rot: [top[0] + dx / l * off, top[1] + dy / l * off] };
}

// ---------------------------------------------------------------- tools and pointer
let tool = 'select', kind = { stroke: 'river', area: 'forest', glyph: 'tree' }, brush = { size: 60, density: 1 }, drag = null, spaceDown = false;
const brushR = () => tool === 'glyph' ? (GLYPHS[kind.glyph].w * brush.size / 60) / 2 : brush.size;
function setTool(t, k) { tool = t; if (k) kind[t] = k; if (t !== 'select') { sel = []; ui.inspect(); } ui.tools(); stage.dataset.tool = t; dirty(); }
const pointers = new Map(); let pinch = null;
function pick(px, py) { const slop = 6 / view.z; for (let i = doc.objs.length - 1; i >= 0; i--) { const o = doc.objs[i]; if (hit(o, px, py, slop)) return o; } return null; }
function startTransform(mode, px, py) {
  const s = sel.filter(o => !o.lock), h = handles();
  drag = { mode, px, py, start: s.map(o => ({ o, x: o.x, y: o.y, s: o.s, r: o.r, pts: o.pts })), cen: h?.cen || [px, py], moved: false };
  if (mode === 'scale') drag.d0 = Math.hypot(px - drag.cen[0], py - drag.cen[1]) || 1; if (mode === 'rotate') drag.a0 = Math.atan2(py - drag.cen[1], px - drag.cen[0]);
}
cv.addEventListener('pointerdown', e => {
  cv.setPointerCapture(e.pointerId); pointers.set(e.pointerId, [e.offsetX, e.offsetY]);
  if (pointers.size === 2) { const [a, b] = [...pointers.values()]; pinch = { d: Math.hypot(a[0] - b[0], a[1] - b[1]), z: view.z, cx: (a[0] + b[0]) / 2, cy: (a[1] + b[1]) / 2, ox: view.ox, oy: view.oy }; live = null; drag = null; return; }
  const [px, py] = toDoc(e.offsetX, e.offsetY);
  if (e.button === 1 || spaceDown || tool === 'pan') { drag = { mode: 'pan', sx: e.offsetX, sy: e.offsetY, ox: view.ox, oy: view.oy }; return; }
  if (e.button === 2) return;
  if (tool === 'select') {
    const h = handles(), tol = 9 / view.z;
    if (h) {
      if (Math.hypot(px - h.rot[0], py - h.rot[1]) < tol * 1.3) return startTransform('rotate', px, py);
      if (h.box.some(([x, y]) => Math.hypot(px - x, py - y) < tol)) return startTransform('scale', px, py);
    }
    const inBox = o => { const [lx, ly] = toLocal(o, px, py), [x0, y0, x1, y1] = boxOf(o); return lx >= x0 && lx <= x1 && ly >= y0 && ly <= y1; };
    const o = (!e.shiftKey && sel.find(o => !o.lock && inBox(o))) || pick(px, py); // what is selected can be dragged by its empty parts too
    if (o) { if (e.shiftKey) sel = sel.includes(o) ? sel.filter(s => s !== o) : [...sel, o]; else if (!sel.includes(o)) sel = [o]; if (e.altKey && sel.length) duplicate(false); ui.inspect(); startTransform('move', px, py); }
    else { if (!e.shiftKey) sel = []; ui.inspect(); drag = { mode: 'marquee', px, py, base: e.shiftKey ? sel.slice() : [] }; }
    dirty(); return;
  }
  if (tool === 'text') { const o = add({ t: 'text', txt: 'Write here', font: 'goth', size: Math.round(Math.min(doc.w, doc.h) * .045), col: '', halo: true, x: px, y: py }); setTool('select'); sel = [o]; ui.inspect(); commit(); setTimeout(() => $('#i-txt')?.select(), 30); return; }
  if (tool === 'stroke' || tool === 'area') {
    const k = kind[tool], base = tool === 'stroke' ? { t: 'stroke', k, wd: Math.round(STROKES[k].wd * brush.size / 60 * 10) / 10 } : { t: 'area', k, sz: Math.round(AREAS[k].sz * brush.size / 60), dens: brush.density };
    live = { ...base, x: 0, y: 0, s: 1, r: 0, o: 1, seed: newSeed(), pts: [px, py] }; drag = { mode: 'draw' }; dirty(); return;
  }
  if (tool === 'glyph' || tool === 'scatter') { drag = { mode: 'paint', last: null, made: [] }; paintAt(px, py, true); return; }
  if (tool === 'erase') { drag = { mode: 'erase', gone: 0 }; eraseAt(px, py); }
});
cv.addEventListener('pointermove', e => {
  if (pointers.has(e.pointerId)) pointers.set(e.pointerId, [e.offsetX, e.offsetY]);
  if (pinch && pointers.size === 2) { const [a, b] = [...pointers.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]), cx = (a[0] + b[0]) / 2, cy = (a[1] + b[1]) / 2, z = clamp(pinch.z * d / pinch.d, .03, 8); view.ox = cx - (pinch.cx - pinch.ox) * z / pinch.z; view.oy = cy - (pinch.cy - pinch.oy) * z / pinch.z; view.z = z; ui.zoom(); dirty(); return; }
  const [px, py] = toDoc(e.offsetX, e.offsetY); brushAt = [px, py];
  if (!drag) { if (tool === 'select') { const o = pick(px, py); if (o !== hover) { hover = o; dirty(); } const h = handles(), tol = 9 / view.z; cv.style.cursor = h && Math.hypot(px - h.rot[0], py - h.rot[1]) < tol * 1.3 ? 'grab' : h && h.box.some(([x, y]) => Math.hypot(px - x, py - y) < tol) ? 'nwse-resize' : o ? 'move' : 'default'; } else dirty(); return; }
  if (drag.mode === 'pan') { view.ox = drag.ox + e.offsetX - drag.sx; view.oy = drag.oy + e.offsetY - drag.sy; dirty(); return; }
  if (drag.mode === 'marquee') { marquee = [Math.min(drag.px, px), Math.min(drag.py, py), Math.max(drag.px, px), Math.max(drag.py, py)]; const inBox = doc.objs.filter(o => !o.hide && corners(o).every(([x, y]) => x >= marquee[0] && x <= marquee[2] && y >= marquee[1] && y <= marquee[3])); sel = [...new Set([...drag.base, ...inBox])]; dirty(); return; }
  if (drag.mode === 'draw') { const p = live.pts, lx = p[p.length - 2], ly = p[p.length - 1]; if (Math.hypot(px - lx, py - ly) > 3 / view.z) { p.push(px, py); touch(live); dirty(); } return; }
  if (drag.mode === 'paint') { paintAt(px, py); return; }
  if (drag.mode === 'erase') { eraseAt(px, py); return; }
  drag.moved = true; const dx = px - drag.px, dy = py - drag.py, [cx, cy] = drag.cen;
  if (drag.mode === 'move') { let sx = dx, sy = dy; if (e.shiftKey) Math.abs(dx) > Math.abs(dy) ? sy = 0 : sx = 0; for (const s of drag.start) { s.o.x = s.x + sx; s.o.y = s.y + sy; } }
  else if (drag.mode === 'scale') { const f = Math.max(.02, Math.hypot(px - cx, py - cy) / drag.d0); for (const s of drag.start) { s.o.x = cx + (s.x - cx) * f; s.o.y = cy + (s.y - cy) * f; s.o.s = clamp(s.s * f, .02, 60); } }
  else if (drag.mode === 'rotate') { let a = Math.atan2(py - cy, px - cx) - drag.a0; if (e.shiftKey) a = Math.round(a / (Math.PI / 12)) * Math.PI / 12; const c = Math.cos(a), s = Math.sin(a); for (const t of drag.start) { t.o.x = cx + (t.x - cx) * c - (t.y - cy) * s; t.o.y = cy + (t.x - cx) * s + (t.y - cy) * c; t.o.r = t.r + a; } }
  ui.inspectLive(); dirty();
});
function end(e) {
  pointers.delete(e.pointerId); if (pinch) { if (pointers.size < 2) pinch = null; return; }
  if (!drag) return; const d = drag; drag = null;
  if (d.mode === 'marquee') { marquee = null; ui.inspect(); dirty(); return; }
  if (d.mode === 'draw') {
    const o = live; live = null; if (!o || o.pts.length < 4) { dirty(); return; }
    let p = simplify(o.pts, 1.2 / view.z); if (o.t === 'area' && p.length < 6) { dirty(); return; }
    const b = bounds(p), cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2; o.pts = p.map((v, i) => i % 2 ? v - cy : v - cx); o.x = cx; o.y = cy; delete o._v;
    add(o); commit(); dirty(); return;
  }
  if (d.mode === 'paint') { if (d.made.length) commit(); return; }
  if (d.mode === 'erase') { if (d.gone) { commit(); ui.inspect(); } return; }
  if (d.mode === 'move' || d.mode === 'scale' || d.mode === 'rotate') { if (d.moved) commit(); ui.inspect(); }
}
cv.addEventListener('pointerup', end); cv.addEventListener('pointercancel', end);
cv.addEventListener('pointerleave', () => { brushAt = null; hover = null; dirty(); });
cv.addEventListener('contextmenu', e => e.preventDefault());
cv.addEventListener('dblclick', e => { const [px, py] = toDoc(e.offsetX, e.offsetY), o = pick(px, py); if (o?.t === 'text') { sel = [o]; ui.inspect(); $('#i-txt')?.focus(); } });
stage.addEventListener('wheel', e => { e.preventDefault(); const r = cv.getBoundingClientRect(); if (e.ctrlKey || e.metaKey || !e.shiftKey && Math.abs(e.deltaX) < 1 && e.deltaMode === 1 || Math.abs(e.deltaY) > 40 && !e.shiftKey && Math.abs(e.deltaX) < 1) zoomAt(Math.exp(-e.deltaY * (e.deltaMode ? .05 : .0022)), e.clientX - r.left, e.clientY - r.top); else { view.ox -= e.deltaX; view.oy -= e.deltaY; dirty(); } }, { passive: false });
// painting signs or cutouts by dragging
function paintAt(px, py, first) {
  const d = drag; if (!d) return; const sp = tool === 'glyph' ? GLYPHS[kind.glyph].w * brush.size / 60 * .8 / brush.density : brush.size * .9 / brush.density;
  if (!first && d.last && Math.hypot(px - d.last[0], py - d.last[1]) < sp) return; d.last = [px, py];
  if (tool === 'glyph') { const G = GLYPHS[kind.glyph], k = brush.size / 60 * (first ? 1 : .85 + Math.random() * .3); d.made.push(add({ t: 'glyph', g: kind.glyph, w: G.w, h: G.h, s: k, x: px + (first ? 0 : (Math.random() - .5) * sp * .3), y: py + (first ? 0 : (Math.random() - .5) * sp * .3), seed: newSeed() })); }
  else { const set = brushSet(); if (!set.length) return; const a = set[Math.random() * set.length | 0], o = imgObj(a, px, py, brush.size * 2.2 * (.8 + Math.random() * .4)); o.fx = Math.random() < .5; o.style = $('#scat-ink')?.checked ? 'ink' : 'orig'; d.made.push(add(o)); }
  dirty();
}
function eraseAt(px, py) { const r = brush.size; const gone = doc.objs.filter(o => !o.lock && !o.hide && (hit(o, px, py, r * .5))); if (gone.length) { const top = gone[gone.length - 1]; doc.objs = doc.objs.filter(o => o !== top); sel = sel.filter(o => o !== top); drag.gone++; dirty(); } }

// ---------------------------------------------------------------- editing commands
function imgObj(a, x, y, px) { const k = (px || Math.min(doc.w, doc.h) * .28) / Math.max(a.w, a.h); return { t: 'img', a: a.id, bw: Math.round(a.w * k * 10) / 10, bh: Math.round(a.h * k * 10) / 10, x, y, style: 'orig' }; }
function addAsset(a, x, y) { const [cx, cy] = x == null ? viewCentre() : [x, y]; const o = add(imgObj(a, cx, cy)); image(a); sel = [o]; setTool('select'); ui.inspect(); commit(); dirty(); return o; }
function viewCentre() { const r = stage.getBoundingClientRect(); const [x, y] = toDoc(r.width / 2, r.height / 2); return [clamp(x, 0, doc.w), clamp(y, 0, doc.h)]; }
function removeSel() { const s = sel.filter(o => !o.lock); if (!s.length) return; doc.objs = doc.objs.filter(o => !s.includes(o)); sel = []; ui.inspect(); commit(); dirty(); }
function duplicate(shift = true) { const off = shift ? 24 : 0, made = sel.map(o => { const c = JSON.parse(JSON.stringify(strip(o))); c.x += off; c.y += off; return add(c); }); sel = made; ui.inspect(); if (shift) commit(); dirty(); }
function order(dir) {
  if (!sel.length) return; const set = new Set(sel); let a = doc.objs;
  if (dir === 'front') a = [...a.filter(o => !set.has(o)), ...a.filter(o => set.has(o))]; else if (dir === 'back') a = [...a.filter(o => set.has(o)), ...a.filter(o => !set.has(o))];
  else { const up = dir === 'up'; a = a.slice(); for (let i = up ? a.length - 2 : 1; up ? i >= 0 : i < a.length; i += up ? -1 : 1) { const j = up ? i + 1 : i - 1; if (set.has(a[i]) && !set.has(a[j])) [a[i], a[j]] = [a[j], a[i]]; } }
  doc.objs = a; commit(); dirty();
}
function nudge(dx, dy) { for (const o of sel) if (!o.lock) { o.x += dx; o.y += dy; } dirty(); clearTimeout(nudge.t); nudge.t = setTimeout(commit, 400); }
let clip = null;
D.addEventListener('keydown', e => {
  if (e.target.closest?.('input, textarea, select, [contenteditable]')) { if (e.key === 'Escape') e.target.blur(); return; }
  const k = e.key.toLowerCase(), mod = e.ctrlKey || e.metaKey;
  if (k === ' ') { spaceDown = true; stage.dataset.tool = 'pan'; e.preventDefault(); return; }
  if (mod && k === 'z') { e.preventDefault(); step(e.shiftKey ? 1 : -1); return; } if (mod && k === 'y') { e.preventDefault(); step(1); return; }
  if (mod && k === 'd') { e.preventDefault(); duplicate(); return; } if (mod && k === 'a') { e.preventDefault(); setTool('select'); sel = doc.objs.filter(o => !o.lock && !o.hide); ui.inspect(); dirty(); return; }
  if (mod && k === 'c') { clip = sel.map(o => JSON.stringify(strip(o))); return; } if (mod && k === 'v' && clip) { sel = clip.map(s => { const c = JSON.parse(s); c.x += 30; c.y += 30; return add(c); }); clip = sel.map(o => JSON.stringify(strip(o))); ui.inspect(); commit(); dirty(); return; }
  if (mod && k === 's') { e.preventDefault(); saveFile(); return; } if (mod && k === 'e') { e.preventDefault(); ui.exportDialog(); return; }
  if (mod) return;
  if (k === 'delete' || k === 'backspace') { e.preventDefault(); removeSel(); return; }
  if (k === 'escape') { sel = []; live = null; drag = null; setTool('select'); ui.inspect(); return; }
  const n = e.shiftKey ? 10 : 1; if (k === 'arrowleft') { e.preventDefault(); nudge(-n, 0); } if (k === 'arrowright') { e.preventDefault(); nudge(n, 0); } if (k === 'arrowup') { e.preventDefault(); nudge(0, -n); } if (k === 'arrowdown') { e.preventDefault(); nudge(0, n); }
  if (k === ']') order(e.shiftKey ? 'front' : 'up'); if (k === '[') order(e.shiftKey ? 'back' : 'down');
  if (k === 'v') setTool('select'); if (k === 't') setTool('text'); if (k === 'e') setTool('erase'); if (k === 'r') setTool('stroke'); if (k === 'f') setTool('area'); if (k === 'g') setTool('glyph'); if (k === 'b') setTool('scatter');
  if (k === 'h' && sel.length) { for (const o of sel) o.fx = !o.fx; commit(); dirty(); }
  if (k === '0') fit(); if (k === '=' || k === '+') { const r = stage.getBoundingClientRect(); zoomAt(1.25, r.width / 2, r.height / 2); } if (k === '-') { const r = stage.getBoundingClientRect(); zoomAt(.8, r.width / 2, r.height / 2); }
  if (k === '?') ui.help();
});
D.addEventListener('keyup', e => { if (e.key === ' ') { spaceDown = false; stage.dataset.tool = tool; } });

// ---------------------------------------------------------------- templates and the realm generator
const SYL = { a: ['Bel', 'Kar', 'Vel', 'Mor', 'Stra', 'Tal', 'Ros', 'Hal', 'Dun', 'Wen', 'Ost', 'Brun', 'Kel', 'Lud', 'Mar', 'Rav', 'Sil', 'Thor', 'Ul', 'Zan', 'Grim', 'Ash', 'Elm', 'Fen', 'Hart', 'Lin', 'Nor', 'Pell', 'Quen', 'Sev', 'Wyr', 'Cal', 'Dra', 'Ivo', 'Jar', 'Lys'], b: ['a', 'e', 'i', 'o', 'en', 'an', 'er', 'ar', 'ol', 'il', '', '', ''], c: ['burg', 'ford', 'wick', 'stead', 'mere', 'holm', 'dale', 'heim', 'stein', 'berg', 'ton', 'by', 'gard', 'wald', 'brook', 'moor', 'haven', 'cliff', 'vik', 'dorf', 'mark', 'hall', 'gate', 'thorpe'] };
const nameGen = r => { const p = a => a[r() * a.length | 0]; let n = p(SYL.a) + p(SYL.b) + p(SYL.c); n = n.replace(/([aeiou])\1/g, '$1'); return n[0] + n.slice(1).toLowerCase(); };
const roman = n => { const m = [[1000, 'M'], [900, 'CM'], [500, 'D'], [400, 'CD'], [100, 'C'], [90, 'XC'], [50, 'L'], [40, 'XL'], [10, 'X'], [9, 'IX'], [5, 'V'], [4, 'IV'], [1, 'I']]; let s = ''; for (const [v, c] of m) while (n >= v) { s += c; n -= v; } return s; };
function pickAsset(r, test, minSide = 120, n = 30) { const xs = LIB.list.filter(a => test(a) && Math.min(a.w, a.h) >= minSide); if (!xs.length) return null; xs.sort((a, b) => b.w * b.h - a.w * a.h); const top = xs.slice(0, Math.max(n, 1)); return top[r() * top.length | 0]; }
const isL = (...ls) => a => ls.includes(a.label), isTag = t => a => fold(a.name).includes(t);
function realm(seed = newSeed()) {
  const r = rng(seed), W = 2400, H = 1600; doc = blank(W, H); doc.seed = seed; doc.frame = r() < .6 ? 'map' : 'vines'; doc.paper = r() < .5 ? 'parchment' : 'aged'; doc.age = .4 + r() * .3; sel = [];
  const name = nameGen(r), title = ['Kingdom', 'Duchy', 'March', 'Free County', 'Principality', 'Barony'][r() * 6 | 0] + ' of ' + name; doc.title = title;
  const solid = [], free = (x, y, m = 0) => x > 180 && x < W - 180 && y > 200 && y < H - 160 && !solid.some(([p, pad]) => inside(p, x, y) || pad && distSeg(x, y, [...p, p[0], p[1]]) < m);
  solid.push([[W / 2 - 560, 40, W / 2 + 560, 40, W / 2 + 560, 300, W / 2 - 560, 300], 1]);
  let seaPoly = null;
  const coastSide = r() < .45 ? (r() < .5 ? 'left' : 'bottom') : null;
  if (coastSide) { // the sea along one edge, and its coastline
    const pts = [], n = 14; for (let i = 0; i <= n; i++) { const t = i / n; if (coastSide === 'left') pts.push(220 + Math.sin(t * 7 + r() * 2) * 70 + (r() - .5) * 60, -40 + t * (H + 80)); else pts.push(-40 + t * (W + 80), H - 260 + Math.sin(t * 6 + r() * 2) * 60 + (r() - .5) * 50); }
    const sea = coastSide === 'left' ? [-60, H + 60, -60, -60, ...pts] : [W + 60, H + 60, -60, H + 60, ...pts];
    const so = add({ t: 'area', k: 'water', pts: sea, sz: 70, dens: 1, seed: r() * 1e9 | 0, x: 0, y: 0 }); recentre(so); seaPoly = so.pts.map((v, i) => i % 2 ? v + so.y : v + so.x); solid.push([seaPoly, 1]);
    const co = add({ t: 'stroke', k: 'coast', pts, wd: 3, seed: 1, x: 0, y: 0 }); recentre(co);
  }
  const area = (k, cx, cy, rx, ry, extra = {}) => { const o = add({ t: 'area', k, pts: blob(cx, cy, rx, ry, r, 20, .3), sz: AREAS[k].sz, dens: 1, seed: r() * 1e9 | 0, x: 0, y: 0, ...extra }); recentre(o); solid.push([o.pts.map((v, i) => i % 2 ? v + o.y : v + o.x), 1]); return o; };
  const spot = (rx, ry, tries = 60) => { for (let i = 0; i < tries; i++) { const x = 200 + rx + r() * (W - 400 - 2 * rx), y = 220 + ry + r() * (H - 400 - 2 * ry); if (free(x, y, Math.max(rx, ry) * .6)) return [x, y]; } return null; };
  // mountains along a far edge, then a lake, forests and fields
  const mEdge = coastSide === 'left' ? 'right' : 'top', nm = 2 + (r() * 2 | 0);
  for (let i = 0; i < nm; i++) { const t = (i + .5) / nm; if (mEdge === 'top') area(r() < .25 ? 'hills' : 'mountains', 400 + t * (W - 800) + (r() - .5) * 200, 470 + r() * 70, 220 + r() * 120, 110 + r() * 50, { sz: 115 }); else area('mountains', W - 400 - r() * 60, 520 + t * (H - 820), 120 + r() * 50, 200 + r() * 80, { sz: 115 }); }
  if (r() < .7) { const p = spot(150, 90); if (p) area('water', p[0], p[1], 140 + r() * 60, 80 + r() * 40, { sz: 50 }); }
  for (let i = 0, n = 4 + (r() * 3 | 0); i < n; i++) { const p = spot(150, 110); if (p) area(r() < .3 ? 'pines' : 'forest', p[0], p[1], 130 + r() * 130, 90 + r() * 80, { sz: 38 + r() * 12 }); }
  if (r() < .6) { const p = spot(90, 60); if (p) area(r() < .5 ? 'marsh' : 'hills', p[0], p[1], 110, 70, { sz: r() < .5 ? 30 : 80 }); }
  // towns, with roads between them
  const towns = []; for (let i = 0, n = 6 + (r() * 3 | 0); i < 80 && towns.length < n; i++) { const x = 260 + r() * (W - 520), y = 300 + r() * (H - 560); if (free(x, y, 70) && towns.every(t => Math.hypot(t[0] - x, t[1] - y) > 330)) towns.push([x, y]); }
  const river = (() => { const mtn = doc.objs.find(o => o.k === 'mountains'); if (!mtn) return null; let x = mtn.x + (r() - .5) * 80, y = mtn.y + 60; const tx = coastSide === 'left' ? 120 : coastSide === 'bottom' ? x + (r() - .5) * 600 : (r() < .5 ? -50 : W + 50), ty = coastSide === 'bottom' ? H - 200 : coastSide === 'left' ? y + (r() - .5) * 400 : H + 50; const pts = [x, y]; let a = Math.atan2(ty - y, tx - x); for (let i = 0; i < 60 && x > -60 && x < W + 60 && y > -60 && y < H + 60; i++) { const want = Math.atan2(ty - y, tx - x); a += clamp(want - a, -.35, .35) * .4 + (r() - .5) * .7; x += Math.cos(a) * 45; y += Math.sin(a) * 45; pts.push(x, y); if (seaPoly && inside(seaPoly, x, y)) break; } return pts; })();
  if (river && river.length > 8) { const o = add({ t: 'stroke', k: 'river', pts: river, wd: 20, seed: 1, x: 0, y: 0 }); recentre(o); }
  const order2 = towns.slice().sort((a, b) => a[0] - b[0]); for (let i = 1; i < order2.length; i++) { const [ax, ay] = order2[i]; let best = null, bd = Infinity; for (let j = 0; j < i; j++) { const d = Math.hypot(order2[j][0] - ax, order2[j][1] - ay); if (d < bd) { bd = d; best = order2[j]; } } const [bx, by] = best, mx = (ax + bx) / 2 + (r() - .5) * 120, my = (ay + by) / 2 + (r() - .5) * 120; const o = add({ t: 'stroke', k: 'road', pts: [ax, ay + 10, mx, my, bx, by + 10], wd: 4, seed: 1, x: 0, y: 0 }); recentre(o); }
  const fieldsAt = towns.slice(0, 3); for (const [x, y] of fieldsAt) { const fx = x + (r() < .5 ? -1 : 1) * 140, fy = y + 70; if (free(fx, fy, 90)) { const o = add({ t: 'area', k: 'field', pts: blob(fx, fy, 70, 45, r, 10, .2), sz: 9, dens: 1, seed: r() * 1e9 | 0, x: 0, y: 0 }); recentre(o); } }
  const used = new Set(), mark = test => { const xs = LIB.list.filter(a => test(a) && !used.has(a.id) && Math.min(a.w, a.h) > 70); if (!xs.length) return null; const a = xs[r() * xs.length | 0]; used.add(a.id); return a; };
  towns.forEach(([x, y], i) => {
    const big = i === 0, a = r() < .75 ? mark(a => a.cat === 'map-markers' && ['castle', 'tower', 'church', 'city', 'windmill'].includes(a.label)) : null;
    if (a) { const o = add(imgObj(a, x, y - 30, big ? 150 : 100 + r() * 20)); o.style = 'orig'; o.shadow = false; } else { const g = big ? 'keep' : ['town', 'village', 'abbey', 'tower', 'church', 'mill', 'village'][r() * 7 | 0]; add({ t: 'glyph', g, w: GLYPHS[g].w, h: GLYPHS[g].h, x, y: y - 25, s: big ? 1.6 : 1.1, seed: r() * 1e9 | 0 }); }
    add({ t: 'text', txt: nameGen(r), font: big ? 'textura' : 'fellsc', size: big ? 52 : 32, ls: big ? 0 : .03, halo: true, col: big ? '#9e2f28' : '', x, y: y + (big ? 74 : 50) });
  });
  // title, compass, beasts and ships
  const left = coastSide !== 'left'; add({ t: 'text', txt: title, font: ['textura', 'fraktur', 'pirata'][r() * 3 | 0], size: 78, bg: 'scroll', bgc: r() < .7 ? 'parchment' : 'red', x: W / 2, y: 150 });
  add({ t: 'text', txt: `Drawn in the year of our Lord ${roman(1180 + (r() * 270 | 0))}`, font: 'fellital', size: 32, x: W / 2, y: 238, halo: true });
  for (const g of ['stones', 'ruin', 'cave', 'skull', 'bridge'].filter(() => r() < .55)) { const p = spot(60, 40, 30); if (p && g !== 'bridge') add({ t: 'glyph', g, w: GLYPHS[g].w, h: GLYPHS[g].h, x: p[0], y: p[1], s: 1.1, seed: r() * 1e9 | 0 }); }
  if (coastSide) { const p = coastSide === 'left' ? [110, 1100] : [1900, H - 150]; add({ t: 'glyph', g: r() < .5 ? 'serpent' : 'cog', w: 140, h: 80, x: p[0], y: p[1], s: 1.2, seed: 7 }); }
  const rose = mark(isL('compass-rose')); const rx = left ? W - 260 : 300, ry = H - 280; if (rose && r() < .3) add(imgObj(rose, rx, ry, 260)); else add({ t: 'glyph', g: 'compass', w: 220, h: 220, x: rx, y: ry, seed: 1, s: 1.1 });
  if (coastSide) { const sh = mark(a => a.label === 'ship'); const [sx, sy] = coastSide === 'left' ? [150, 420 + r() * 300] : [600 + r() * 900, H - 215]; if (sh) { const o = add(imgObj(sh, sx, sy, 170)); o.fx = r() < .5; } const m = mark(a => ['fish', 'mermaid', 'snake', 'monster'].includes(a.label) || a.label === 'dragon'); if (m) { const o = add(imgObj(m, coastSide === 'left' ? 150 : sx + 500, coastSide === 'left' ? sy + 480 : H - 205, 140)); o.style = 'ink'; } }
  const beast = mark(a => ['dragon', 'griffin', 'wolf', 'bear', 'boar', 'lion', 'unicorn'].includes(a.label)), mt = doc.objs.find(o => o.k === 'mountains' || o.k === 'forest');
  if (beast && mt) { const o = add(imgObj(beast, mt.x + 40, mt.y - 20, 150)); o.style = 'orig'; add({ t: 'text', txt: 'Here be ' + { dragon: 'dragons', griffin: 'griffins', wolf: 'wolves', bear: 'bears', boar: 'wild boar', lion: 'lions', unicorn: 'unicorns' }[A(o.a).label], font: 'fellital', size: 32, halo: true, col: '#9e2f28', x: mt.x + 40, y: mt.y + 72 }); }
  const wind = mark(isL('wind-head')); if (wind && r() < .7) { const o = add(imgObj(wind, left ? 170 : W - 170, 170, 110)); o.style = 'ink'; o.fx = !left; }
  hist = []; hi = -1; sel = []; paperCache = null; fit(); ui.page(); commit(); ui.inspect(); dirty();
}
function recentre(o) { const b = bounds(o.pts), cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2; o.pts = o.pts.map((v, i) => i % 2 ? v - cy : v - cx); o.x += cx; o.y += cy; }
const TEMPLATES = {
  realm: { name: 'A new realm', note: 'A random kingdom map with towns, rivers, forests and mountains', make: () => realm() },
  blank: { name: 'Blank sheet', note: 'Start from nothing', make: (w, h) => { doc = blank(w, h); } },
  bestiary: { name: 'Bestiary page', note: 'A beast, an illuminated letter and a little text', make: () => {
    const r = rng(newSeed()); doc = blank(1600, 2200); doc.paper = 'vellum'; doc.frame = 'vines'; doc.age = .3;
    const beast = pickAsset(r, a => ['animals', 'creatures'].includes(a.cat) && a.w > a.h * .8, 380, 60), ini = pickAsset(r, a => a.label === 'initial-letter' && a.w / a.h > .75 && a.w / a.h < 1.35, 200, 60), b1 = pickAsset(r, isL('decorative-border'), 150, 30), snail = pickAsset(r, a => ['snail', 'rabbit', 'monkey', 'bird', 'frog'].includes(a.label), 80, 40);
    const nm = beast ? A(beast.id).type : 'Beast';
    add({ t: 'text', txt: 'Of the ' + nm.toLowerCase(), font: 'textura', size: 120, col: '#9e2f28', x: 860, y: 250 });
    if (ini) add(imgObj(ini, 300, 300, 300));
    if (beast) { const o = add(imgObj(beast, 800, 1050, 1000)); o.shadow = false; }
    add({ t: 'text', txt: `The ${nm.toLowerCase()} is a beast of the far country.\nIt is seen at dawn and at dusk, and the wise\nleave it be. Those who follow it into the wood\nare not seen again until the feast of Saint John.`, font: 'fell', size: 48, align: 'left', rubric: 'gilded', x: 800, y: 1760 });
    if (b1) { const o = add(imgObj(b1, 175, 1100, 1450)); o.r = b1.w > b1.h ? Math.PI / 2 : 0; }
    if (snail) add(imgObj(snail, 1330, 2010, 170));
  } },
  tourney: { name: 'Tournament scene', note: 'Knights, banners and a crowd under a title', make: () => {
    const r = rng(newSeed()); doc = blank(2400, 1400); doc.paper = 'aged'; doc.frame = 'double'; doc.age = .55;
    add({ t: 'text', txt: 'The Great Tournament', font: 'textura', size: 110, bg: 'scroll', bgc: 'red', x: 1200, y: 170 });
    const knights = []; for (let i = 0; i < 12 && knights.length < 4; i++) { const k = pickAsset(r, knights.length % 2 ? (a => a.label === 'horse') : (a => /knight/i.test(a.name)), 300, 60); if (k && !knights.includes(k)) knights.push(k); }
    knights.forEach((k, i) => { const o = add(imgObj(k, 420 + i * 520, 820 + (i % 2) * 60, 560)); o.fx = i >= 2; o.shadow = true; });
    for (let i = 0; i < 3; i++) { const b = pickAsset(r, isL('banner'), 100, 40); if (b) add(imgObj(b, 500 + i * 700, 420, 220)); }
    add({ t: 'text', txt: 'held at the castle on the feast of Saint George', font: 'fellital', size: 44, x: 1200, y: 1260, halo: true });
  } },
  charter: { name: 'Royal charter', note: 'An illuminated letter, a seal and a decree', make: () => {
    const r = rng(newSeed()); doc = blank(1600, 2200); doc.paper = 'parchment'; doc.frame = 'double'; doc.age = .5;
    const ini = pickAsset(r, a => a.label === 'initial-letter' && a.w / a.h > .75 && a.w / a.h < 1.35, 220, 80), crown = pickAsset(r, isL('crown'), 120, 30), arms = pickAsset(r, a => ['coat-of-arms', 'shield'].includes(a.label), 150, 40), king = pickAsset(r, a => /king/i.test(a.name), 300, 40);
    add({ t: 'text', txt: 'Charter of the Realm', font: 'textura', size: 110, col: '#9e2f28', x: 800, y: 230 }); if (crown) add(imgObj(crown, 800, 380, 180));
    if (ini) add(imgObj(ini, 280, 640, 300));
    add({ t: 'text', txt: 'Know all men, present and to come,\nthat we have granted to the bearer\nof this letter the freedom of our city,\nwith its markets, its mills and its woods,\nto hold for ever, without toll or tax.', font: 'fell', size: 50, align: 'left', rubric: 'gilded', x: 900, y: 780 });
    if (king) add(imgObj(king, 800, 1450, 640)); if (arms) add(imgObj(arms, 1250, 1900, 230));
    add({ t: 'text', txt: 'Given under our hand and seal', font: 'fellital', size: 44, x: 600, y: 1950 }); add({ t: 'text', txt: 'R', font: 'textura', size: 90, bg: 'seal', bgc: 'red', x: 1000, y: 1960 });
  } },
  banner: { name: 'Heraldic banner', note: 'A wide banner for YouTube, X or Discord', make: () => {
    const r = rng(newSeed()); doc = blank(3000, 1000); doc.paper = 'royal'; doc.frame = 'rule'; doc.age = .2;
    const xs = []; for (let i = 0; i < 9; i++) { const a = pickAsset(r, a => a.cat === 'people' && /king|queen|knight|musician|bishop/i.test(a.name) && a.h > a.w * 1.3, 260, 300); if (a && xs.includes(a)) continue; if (a) xs.push(a); }
    xs.forEach((a, i) => add(imgObj(a, 260 + i * 310, 640, 420)));
    add({ t: 'text', txt: 'Your name here', font: 'textura', size: 130, bg: 'scroll', bgc: 'gold', x: 1500, y: 230 });
  } },
};

// ---------------------------------------------------------------- export
async function renderOut(scale, type = 'image/png') {
  await fontsLoaded();
  let s = scale; const max = 16.7e6; if (doc.w * doc.h * s * s > max) s = Math.sqrt(max / (doc.w * doc.h));
  const used = [...new Set(doc.objs.filter(o => o.t === 'img' && !o.hide).map(o => o.a))].map(A);
  if (s > 1.05 || used.length < 40) await Promise.all(used.filter(a => Math.max(a.w, a.h) > 768 && Math.max(...doc.objs.filter(o => o.a === a.id).map(o => Math.max(o.bw, o.bh) * o.s)) * s > 700).map(a => image(a, true).p));
  await Promise.all(used.map(a => image(a).p));
  const c = el('canvas', { width: Math.round(doc.w * s), height: Math.round(doc.h * s) }), x = c.getContext('2d');
  if (type === 'image/jpeg') { x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height); }
  x.scale(s, s); drawDoc(x, s, true);
  return await new Promise(res => c.toBlob(res, type, .92));
}
function credits() {
  const used = [...new Set(doc.objs.filter(o => o.t === 'img').map(o => o.a))].map(A); const by = used.filter(a => LIB.src[a.si][4].startsWith('CC BY'));
  return { used, by, text: `Made at ${SITE} with ${used.length} cutout${used.length === 1 ? '' : 's'} from medieval manuscripts.\n\n` + used.map(a => `${a.name}: ${credit(a)}`).join('\n') };
}
const fname = () => (fold(doc.title || 'my medieval art').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'medieval-art');
function download(blob, name) { const u = URL.createObjectURL(blob), a = el('a', { href: u, download: name }); D.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 4000); }
function saveFile() { download(new Blob([serial()], { type: 'application/json' }), fname() + '.medieval.json'); ui.toast('Saved the design file. Open it again with Open file.'); }
async function fontsLoaded() { if (!D.fonts) return; await Promise.all(Object.values(FONTS).map(f => D.fonts.load(`${f[1]} 40px ${f[2].split(',')[0]}`))).catch(() => {}); }

// ---------------------------------------------------------------- interface
const ui = {};
const icon = (d, size = 18) => { const s = D.createElementNS('http://www.w3.org/2000/svg', 'svg'); s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('width', size); s.setAttribute('height', size); s.setAttribute('aria-hidden', 'true'); s.innerHTML = d; return s; };
const ICONS = {
  select: '<path d="M5 3l14 8-6 1.5L10 19z" fill="currentColor"/>', text: '<path d="M5 5h14M12 5v14M9 19h6" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/>',
  stroke: '<path d="M3 17c4-8 7 3 11-5s5-4 7-6" stroke="currentColor" stroke-width="2.2" fill="none" stroke-linecap="round"/>', area: '<path d="M5 8c3-5 11-4 14 1s-1 11-7 10-10-6-7-11z" fill="currentColor" opacity=".35" stroke="currentColor" stroke-width="1.8"/>',
  glyph: '<path d="M2 19l6-11 4 6 3-4 7 9z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/>', scatter: '<circle cx="6" cy="8" r="2.2" fill="currentColor"/><circle cx="14" cy="5" r="1.8" fill="currentColor"/><circle cx="17" cy="13" r="2.4" fill="currentColor"/><circle cx="9" cy="16" r="2" fill="currentColor"/><circle cx="18" cy="20" r="1.4" fill="currentColor"/>',
  erase: '<path d="M4 15l8-8 7 7-5 5H8z M9 20h11" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/>', pan: '<path d="M12 3v18M3 12h18M12 3l-3 3M12 3l3 3M12 21l-3-3M12 21l3-3M3 12l3-3M3 12l3 3M21 12l-3-3M21 12l-3 3" stroke="currentColor" stroke-width="1.7" fill="none" stroke-linecap="round"/>',
};
function buildUI() {
  const tb = $('#tools');
  for (const [t, label, key] of [['select', 'Select and move', 'V'], ['text', 'Write text', 'T'], ['stroke', 'Draw rivers, roads and lines', 'R'], ['area', 'Paint forests, mountains and water', 'F'], ['glyph', 'Stamp map signs', 'G'], ['scatter', 'Scatter cutouts', 'B'], ['erase', 'Rub out', 'E'], ['pan', 'Move around the page', 'Space']])
    tb.append(el('button', { className: 'tool', type: 'button', title: `${label} (${key})`, ariaLabel: label, onclick: () => { setTool(t); if (['stroke', 'area', 'glyph'].includes(t)) ui.tab('map'); if (t === 'scatter') ui.tab('art'); } }, icon(ICONS[t])));
  tb.children[0].dataset.t = 'select'; [...tb.children].forEach((b, i) => b.dataset.t = ['select', 'text', 'stroke', 'area', 'glyph', 'scatter', 'erase', 'pan'][i]);
  // panel tabs
  for (const b of $$('.tabs button')) b.onclick = () => ui.tab(b.dataset.tab);
  // library
  const cats = $('#lib-cat'); cats.append(el('option', { value: '', textContent: `Everything (${LIB.list.length.toLocaleString('en')})` })); for (const [c, n] of LIB.cats) cats.append(el('option', { value: c, textContent: n }));
  const QUICK = [['Knights', 'knight'], ['Kings and queens', 'king queen'], ['Dragons', 'dragon'], ['Beasts', 'lion griffin wolf bear unicorn boar'], ['Castles', 'castle tower'], ['Ships', 'ship'], ['Trees', 'tree'], ['Compass roses', 'compass rose wind head'], ['Initials', 'initial'], ['Borders', 'border strip'], ['Musicians', 'musician lute harp'], ['Monks', 'monk nun bishop'], ['Horses', 'horse'], ['Swords', 'sword'], ['Banners', 'banner'], ['Birds', 'bird eagle owl']];
  const qk = $('#lib-quick'); for (const [n, q] of QUICK) qk.append(el('button', { type: 'button', className: 'chip', textContent: n, onclick: () => { $('#lib-q').value = q; cats.value = ''; ui.search(true); } }));
  $('#lib-q').oninput = () => ui.search(true); cats.onchange = () => ui.search(true);
  $('#lib-grid').addEventListener('scroll', e => { const g = e.target; if (g.scrollTop + g.clientHeight > g.scrollHeight - 300) ui.search(false); });
  $('#lib-clear-set').onclick = () => { brushPick.clear(); ui.search(true); };
  // drop from the library onto the page
  stage.addEventListener('dragover', e => { if (e.dataTransfer.types.includes('text/x-cutout')) { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; } });
  stage.addEventListener('drop', e => { const id = e.dataTransfer.getData('text/x-cutout'); if (!id || !BY.has(id)) return; e.preventDefault(); const r = cv.getBoundingClientRect(), [x, y] = toDoc(e.clientX - r.left, e.clientY - r.top); addAsset(A(id), x, y); });
  // map tools
  const mk = (box, items, t) => { for (const [k, v] of Object.entries(items)) { const b = el('button', { type: 'button', className: 'kind', textContent: v.name, onclick: () => { setTool(t, k); ui.tools(); } }); b.dataset.t = t; b.dataset.k = k; $(box).append(b); } };
  mk('#k-area', AREAS, 'area'); mk('#k-stroke', STROKES, 'stroke'); mk('#k-glyph', GLYPHS, 'glyph');
  const bs = $('#b-size'), bd = $('#b-dens'); bs.oninput = () => { brush.size = +bs.value; $('#b-size-v').textContent = bs.value; dirty(); }; bd.oninput = () => { brush.density = +bd.value; $('#b-dens-v').textContent = (+bd.value).toFixed(1) + '×'; };
  $('#roll').onclick = () => { if (doc.objs.length > 3 && !confirm('Replace this page with a new random realm? You can undo it.')) return; const keep = hist.slice(0, hi + 1); realm(); hist = [...keep, ...hist]; hi = hist.length - 1; ui.undo(); };
  // page
  const pp = $('#p-paper'); for (const [k, v] of Object.entries(PAPERS)) pp.append(el('option', { value: k, textContent: v.name })); pp.onchange = () => { doc.paper = pp.value; paperCache = null; commit(); dirty(); };
  const pf = $('#p-frame'); for (const [k, v] of Object.entries(FRAMES)) pf.append(el('option', { value: k, textContent: v })); pf.onchange = () => { doc.frame = pf.value; commit(); dirty(); };
  $('#p-age').oninput = e => { doc.age = +e.target.value; paperCache = null; dirty(); }; $('#p-age').onchange = commit;
  $('#p-seed').onclick = () => { doc.seed = newSeed(); paperCache = null; commit(); dirty(); };
  const ps = $('#p-size'); for (const [k, n, w, h] of SIZES) ps.append(el('option', { value: k, textContent: `${n} (${w} × ${h})` })); ps.append(el('option', { value: 'custom', textContent: 'Custom size' }));
  ps.onchange = () => { const s = SIZES.find(s => s[0] === ps.value); if (s) resizeDoc(s[2], s[3]); ui.page(); };
  $('#p-w').onchange = $('#p-h').onchange = () => resizeDoc(clamp(+$('#p-w').value || doc.w, 200, 6000), clamp(+$('#p-h').value || doc.h, 200, 6000));
  $('#p-title').oninput = e => { doc.title = e.target.value; clearTimeout(ui.tt); ui.tt = setTimeout(commit, 500); };
  // top bar
  $('#b-undo').onclick = () => step(-1); $('#b-redo').onclick = () => step(1); $('#b-fit').onclick = fit;
  $('#b-zin').onclick = () => { const r = stage.getBoundingClientRect(); zoomAt(1.25, r.width / 2, r.height / 2); }; $('#b-zout').onclick = () => { const r = stage.getBoundingClientRect(); zoomAt(.8, r.width / 2, r.height / 2); };
  $('#b-new').onclick = () => ui.newDialog(); $('#b-export').onclick = () => ui.exportDialog(); $('#b-save').onclick = saveFile; $('#b-help').onclick = () => ui.help(); $('#b-share').onclick = share;
  $('#b-open').onclick = () => $('#f-open').click();
  $('#f-open').onchange = async e => { const f = e.target.files[0]; e.target.value = ''; if (!f) return; try { loadDoc(await f.text()); hist = []; hi = -1; commit(); ui.toast('Opened ' + f.name); } catch { ui.toast('That file is not a design from this maker.'); } };
  for (const d of $$('dialog')) d.addEventListener('click', e => { if (e.target === d || e.target.matches('[data-close]')) d.close(); });
  $('#x-go').onclick = () => exportAs(+$('#x-scale').value, $('#x-type').value);
  $('#x-copy').onclick = async () => { const t = credits().text; try { await navigator.clipboard.writeText(t); ui.toast('Credits copied.'); } catch { prompt('Copy the credits:', t); } };
  const S0 = () => Math.min(doc.w, doc.h), N = () => nameGen(Math.random), WORDS = {
    title: () => ({ txt: doc.title || 'The Kingdom of ' + N(), font: 'textura', size: Math.round(S0() * .055), bg: 'scroll', bgc: 'parchment' }),
    scroll: () => ({ txt: 'Here beginneth\nthe tale of ' + N(), font: 'fell', size: Math.round(S0() * .03), bg: 'parchment', bgc: 'parchment' }),
    pennant: () => ({ txt: N(), font: 'fraktur', size: Math.round(S0() * .035), bg: 'pennant', bgc: 'red' }),
    hanging: () => ({ txt: 'House\n' + N(), font: 'textura', size: Math.round(S0() * .04), bg: 'hanging', bgc: 'blue' }),
    plaque: () => ({ txt: 'Anno Domini ' + roman(1100 + (Math.random() * 350 | 0)), font: 'cinzel', size: Math.round(S0() * .026), bg: 'plaque', bgc: 'parchment' }),
    stone: () => ({ txt: 'HIC IACET\nREX ' + N().toUpperCase(), font: 'cinzel', size: Math.round(S0() * .028), bg: 'stone' }),
    cartouche: () => ({ txt: 'The Duchy of\n' + N(), font: 'pirata', size: Math.round(S0() * .04), bg: 'cartouche', bgc: 'parchment' }),
    seal: () => ({ txt: N()[0], font: 'textura', size: Math.round(S0() * .05), bg: 'seal', bgc: 'red' }),
    place: () => ({ txt: N(), font: 'fellsc', size: Math.round(S0() * .02), ls: .04, halo: true }),
    curve: () => ({ txt: N().toUpperCase().split('').join(' '), font: 'fellsc', size: Math.round(S0() * .03), bend: .25, halo: true, col: '#6b4a2b' }),
    note: () => ({ txt: 'Here be wolves', font: 'fellital', size: Math.round(S0() * .022), halo: true, col: '#9e2f28' }),
    initial: () => ({ txt: 'In the year of our Lord\nthe king rode out of ' + N() + '\nwith three hundred knights.', font: 'fell', size: Math.round(S0() * .024), align: 'left', rubric: 'gilded' }),
  };
  for (const b of $$('[data-word]')) b.onclick = () => { const [x, y] = viewCentre(), o = add({ t: 'text', x, y, ...WORDS[b.dataset.word]() }); setTool('select'); sel = [o]; ui.inspect(); commit(); setTimeout(() => $('#i-txt')?.select(), 30); };
  $('#panel-toggle').onclick = () => D.body.classList.toggle('panel-open');
  window.addEventListener('resize', () => { size(); }); new ResizeObserver(() => { size(); }).observe(stage);
}
function resizeDoc(w, h) { const sx = w / doc.w, sy = h / doc.h, k = Math.min(sx, sy); for (const o of doc.objs) { o.x = o.x * sx; o.y = o.y * sy; o.s *= k; } doc.w = w; doc.h = h; paperCache = null; fit(); commit(); ui.page(); }
ui.tab = t => { for (const b of $$('.tabs button')) b.setAttribute('aria-selected', b.dataset.tab === t); for (const p of $$('.pane')) p.hidden = p.id !== 'pane-' + t; if (t === 'layers') ui.layers(); D.body.classList.add('panel-open'); };
ui.tools = () => { for (const b of $$('#tools .tool')) b.classList.toggle('on', b.dataset.t === tool); for (const b of $$('.kind')) b.classList.toggle('on', b.dataset.t === tool && kind[tool] === b.dataset.k); $('#scat-hint').hidden = tool !== 'scatter'; stage.dataset.tool = tool; };
ui.zoom = () => { const z = $('#b-zoom'); if (z) z.textContent = Math.round(view.z * 100) + '%'; };
ui.undo = () => { $('#b-undo').disabled = hi <= 0; $('#b-redo').disabled = hi >= hist.length - 1; };
ui.page = () => { $('#p-paper').value = doc.paper; $('#p-frame').value = doc.frame; $('#p-age').value = doc.age ?? .45; const s = SIZES.find(s => s[2] === doc.w && s[3] === doc.h); $('#p-size').value = s ? s[0] : 'custom'; $('#p-w').value = doc.w; $('#p-h').value = doc.h; $('#p-title').value = doc.title || ''; };
ui.toast = msg => { const t = $('#toast'); t.textContent = msg; t.hidden = false; clearTimeout(ui.tq); ui.tq = setTimeout(() => t.hidden = true, 3200); };
// library search, in pages of 120
const brushPick = new Set(); let results = [], shown = 0;
// with no search, take turns between categories so the first screen shows a bit of everything
function mixed(xs) {
  const q = new Map(); for (const a of xs) { const k = a.label === 'misc' || a.label === 'ornamental-frame' ? 'zz' + a.cat : a.cat; if (!q.has(k)) q.set(k, []); q.get(k).push(a); }
  for (const v of q.values()) v.sort((a, b) => Math.min(b.w, b.h) - Math.min(a.w, a.h));
  const keys = [...q.keys()].sort(), out = []; let any = true;
  for (let i = 0; any; i++) { any = false; for (const k of keys) { const v = q.get(k); if (k.startsWith('zz') && i < 30) { if (v.length) any = true; continue; } const a = v.shift(); if (a) { out.push(a); any = true; } } }
  return out;
}
const brushSet = () => brushPick.size ? [...brushPick].map(A) : results.slice(0, 40);
ui.search = reset => {
  const g = $('#lib-grid'); if (reset) {
    const q = fold($('#lib-q').value).split(/[^a-z0-9]+/).filter(Boolean), c = $('#lib-cat').value;
    results = LIB.list.filter(a => (!c || a.cat === c) && (!q.length || q.some(w => a.words.includes(w))));
    if (q.length) { const score = a => q.reduce((s, w) => s + (fold(a.name).includes(w) ? 3 : 0) + (a.label.includes(w) ? 2 : 0) + (a.words.includes(w) ? 1 : 0), 0) + Math.min(a.w, a.h) / 2000; results.sort((a, b) => score(b) - score(a)); }
    else results = mixed(results);
    shown = 0; g.replaceChildren(); g.scrollTop = 0; $('#lib-n').textContent = `${results.length.toLocaleString('en')} cutout${results.length === 1 ? '' : 's'}`;
  }
  const next = results.slice(shown, shown + 120); shown += next.length;
  for (const a of next) {
    const b = el('button', { type: 'button', className: 'cut' + (brushPick.has(a.id) ? ' picked' : ''), title: `${a.name}, ${LIB.src[a.si][0]}. Click to add, drag onto the page, or shift-click to add it to the scatter brush.`, draggable: true },
      el('img', { src: thumbUrl(a), alt: a.name, loading: 'lazy', decoding: 'async', width: 96, height: 96 }), el('span', { textContent: a.name }));
    b.onclick = e => { if (e.shiftKey || tool === 'scatter') { brushPick.has(a.id) ? brushPick.delete(a.id) : brushPick.add(a.id); b.classList.toggle('picked'); ui.setCount(); return; } addAsset(a); if (innerWidth < 900) D.body.classList.remove('panel-open'); };
    b.ondragstart = e => { e.dataTransfer.setData('text/x-cutout', a.id); e.dataTransfer.effectAllowed = 'copy'; };
    g.append(b);
  }
  ui.setCount();
};
ui.setCount = () => { $('#lib-set').textContent = brushPick.size ? `${brushPick.size} in the scatter brush` : 'The scatter brush uses the first 40 results'; $('#lib-clear-set').hidden = !brushPick.size; };
// layers
ui.layers = () => {
  const box = $('#layers'); if (!box || $('#pane-layers').hidden) return; box.replaceChildren();
  if (!doc.objs.length) box.append(el('p', { className: 'muted', textContent: 'Nothing on the page yet.' }));
  for (const o of [...doc.objs].reverse()) {
    const row = el('div', { className: 'layer' + (sel.includes(o) ? ' on' : '') + (o.hide ? ' off' : '') });
    const vis = el('button', { type: 'button', className: 'mini', title: o.hide ? 'Show' : 'Hide', textContent: o.hide ? '◌' : '●', onclick: e => { e.stopPropagation(); o.hide = !o.hide; if (o.hide) sel = sel.filter(s => s !== o); commit(); ui.inspect(); dirty(); } });
    const lock = el('button', { type: 'button', className: 'mini', title: o.lock ? 'Unlock' : 'Lock in place', textContent: o.lock ? '🔒︎' : '🔓︎', onclick: e => { e.stopPropagation(); o.lock = !o.lock; commit(); ui.layers(); dirty(); } });
    const th = o.t === 'img' ? el('img', { src: thumbUrl(A(o.a)), alt: '', width: 28, height: 28 }) : el('span', { className: 'lt', textContent: { text: 'Aa', glyph: '△', stroke: '〰', area: '◍' }[o.t] });
    row.append(vis, th, el('span', { className: 'ln', textContent: KINDS[o.t].label(o) }), lock);
    row.onclick = e => { setTool('select'); sel = e.shiftKey ? (sel.includes(o) ? sel.filter(s => s !== o) : [...sel, o]) : [o]; ui.inspect(); dirty(); };
    box.append(row);
  }
};
// inspector for the selection
const field = (label, input, extra) => el('label', { className: 'f' }, el('span', { textContent: label }), input, extra);
function range(min, max, stepv, val, on, done) { const i = el('input', { type: 'range', min, max, step: stepv, value: val }); i.oninput = () => { on(+i.value); dirty(); }; i.onchange = () => { done?.(); commit(); }; return i; }
function select(opts, val, on) { const s = el('select'); for (const [k, v] of Object.entries(opts)) s.append(el('option', { value: k, textContent: typeof v === 'string' ? v : v.name })); s.value = val; s.onchange = () => { on(s.value); commit(); dirty(); ui.inspect(); }; return s; }
function swatches(val, on, allowNone) {
  const box = el('div', { className: 'sw' });
  if (allowNone) box.append(el('button', { type: 'button', className: 'swc auto' + (!val ? ' on' : ''), title: 'Default', textContent: 'A', onclick: () => { on(''); commit(); dirty(); ui.inspect(); } }));
  for (const [c, n] of INKS) box.append(el('button', { type: 'button', className: 'swc' + (val === c ? ' on' : ''), title: n, style: `background:${c}`, onclick: () => { on(c); commit(); dirty(); ui.inspect(); } }));
  const pick = el('input', { type: 'color', value: val || '#2e1f12', title: 'Any colour' }); pick.oninput = () => { on(pick.value); dirty(); }; pick.onchange = () => { commit(); ui.inspect(); }; box.append(pick); return box;
}
ui.inspect = () => {
  const box = $('#inspect'); box.replaceChildren(); ui.layers(); dirty();
  if (!sel.length) { box.hidden = true; return; } box.hidden = false;
  const o = sel[0], one = sel.length === 1, all = f => sel.forEach(f);
  const head = el('div', { className: 'ihead' }, el('b', { textContent: one ? KINDS[o.t].label(o) : `${sel.length} things selected` }), el('button', { type: 'button', className: 'mini', title: 'Close', textContent: '✕', onclick: () => { sel = []; ui.inspect(); } }));
  box.append(head);
  const acts = el('div', { className: 'acts' },
    el('button', { type: 'button', className: 'btn', textContent: 'Duplicate', onclick: () => duplicate() }), el('button', { type: 'button', className: 'btn', textContent: 'Flip', onclick: () => { all(o => o.fx = !o.fx); commit(); dirty(); } }),
    el('button', { type: 'button', className: 'btn', textContent: 'To front', onclick: () => order('front') }), el('button', { type: 'button', className: 'btn', textContent: 'To back', onclick: () => order('back') }),
    el('button', { type: 'button', className: 'btn', textContent: o.lock ? 'Unlock' : 'Lock', onclick: () => { const v = !o.lock; all(o => o.lock = v); commit(); ui.inspect(); } }), el('button', { type: 'button', className: 'btn danger', textContent: 'Delete', onclick: removeSel }));
  if (one && o.t === 'img') {
    const a = A(o.a), s = LIB.src[a.si];
    box.append(el('p', { className: 'src' }, `${s[0]}, ${s[1]}. `, el('a', { href: `/asset/${a.id}/`, target: '_blank', rel: 'noopener', textContent: 'About this cutout' }), s[4].startsWith('CC BY') ? el('b', { textContent: ' Needs credit (CC BY).' }) : ''));
    box.append(field('Look', select(STYLES, o.style || 'orig', v => o.style = v)));
    if (o.style === 'silhouette') box.append(field('Ink colour', swatches(o.col, v => o.col = v, true)));
    box.append(field('Shadow', el('input', { type: 'checkbox', checked: !!o.shadow, onchange: e => { o.shadow = e.target.checked; commit(); dirty(); } })));
  }
  if (one && o.t === 'text') {
    const ta = el('textarea', { id: 'i-txt', rows: 2, value: o.txt }); ta.oninput = () => { o.txt = ta.value; dirty(); clearTimeout(ui.it); ui.it = setTimeout(commit, 500); };
    const fonts = el('div', { className: 'fonts' }); // each typeface shown in itself
    for (const [k, [name, wt, fam]] of Object.entries(FONTS)) fonts.append(el('button', { type: 'button', className: 'fontb' + (o.font === k ? ' on' : ''), title: name, style: `font:${wt} 1.25rem/1.1 ${fam}`, onclick: () => { o.font = k; commit(); dirty(); ui.inspect(); } }, el('span', { textContent: k === 'caps' ? 'ABC' : 'Aa' }), el('small', { textContent: name })));
    box.append(field('Text', ta), el('div', { className: 'f fcol' }, el('span', { textContent: 'Lettering' }), fonts));
    box.append(field('Ink', swatches(o.col, v => o.col = v, true)));
    box.append(field('Behind it', select(BANNERS, o.bg || 'none', v => { o.bg = v === 'none' ? '' : v; if (v !== 'none' && o.bend) o.bend = 0; })));
    if (o.bg && !['stone', 'none'].includes(o.bg)) { const sw = el('div', { className: 'sw' }); for (const [k, [c, n]] of Object.entries(CLOTH)) sw.append(el('button', { type: 'button', className: 'swc' + ((o.bgc || 'parchment') === k ? ' on' : ''), title: n, style: `background:${c}`, onclick: () => { o.bgc = k; commit(); dirty(); ui.inspect(); } })); box.append(field(o.bg === 'seal' ? 'Wax' : o.bg === 'plaque' ? 'Panel' : 'Cloth', sw)); }
    box.append(field('Curve', range(-1, 1, .02, o.bend || 0, v => { o.bend = Math.abs(v) < .03 ? 0 : v; })), field('Spacing', range(-.05, .6, .01, o.ls || 0, v => o.ls = v)));
    if (!o.bend) box.append(field('Align', select({ center: 'Centre', left: 'Left', right: 'Right' }, o.align || 'center', v => o.align = v)));
    box.append(field('First letter', select({ '': 'Plain', red: 'Red letter', gilded: 'Gilded initial' }, o.rubric === true ? 'red' : (o.rubric || ''), v => o.rubric = v)));
    box.append(field('Outline', el('input', { type: 'checkbox', checked: !!o.halo, onchange: e => { o.halo = e.target.checked; commit(); dirty(); } })));
  }
  if (one && o.t === 'glyph') { box.append(field('Sign', select(GLYPHS, o.g, v => { o.g = v; o.w = GLYPHS[v].w; o.h = GLYPHS[v].h; touch(o); }))); box.append(field('Colour', swatches(o.col, v => { o.col = v; touch(o); }, true))); }
  if (one && o.t === 'stroke') { box.append(field('Line', select(STROKES, o.k, v => { o.k = v; touch(o); }))); box.append(field('Width', range(1, 60, .5, o.wd, v => { o.wd = v; touch(o); }))); box.append(field('Colour', swatches(o.col, v => { o.col = v; touch(o); }, true))); }
  if (one && o.t === 'area') {
    box.append(field('Painted as', select(AREAS, o.k, v => { o.k = v; o.sz = AREAS[v].sz; touch(o); })));
    if (['forest', 'pines', 'mountains', 'hills', 'water', 'marsh', 'field'].includes(o.k)) box.append(field(o.k === 'field' ? 'Furrows' : 'Size of each', range(4, 260, 1, o.sz, v => { o.sz = v; touch(o); })), field('How many', range(.4, 2.5, .05, o.dens ?? 1, v => { o.dens = v; touch(o); })));
    box.append(field('Colour', swatches(o.col, v => { o.col = v; touch(o); }, true)));
  }
  if (one && ['glyph', 'area', 'stroke'].includes(o.t)) acts.prepend(el('button', { type: 'button', className: 'btn', textContent: 'Redraw', title: 'Draw it again with a different hand', onclick: () => { o.seed = newSeed(); touch(o); commit(); dirty(); } }));
  box.append(field('Size', ui.sz = range(-3, 3, .01, Math.log2(o.s), v => { const k = 2 ** v / o.s; all(t => { t.s *= k; }); })));
  box.append(field('Turn', ui.rot = range(-180, 180, 1, Math.round(o.r * 180 / Math.PI) % 360, v => { const d = v * Math.PI / 180 - o.r; all(t => t.r += d); })));
  box.append(field('Opacity', range(.05, 1, .01, o.o ?? 1, v => all(t => t.o = v))));
  box.append(acts);
};
ui.inspectLive = () => { const o = sel[0]; if (!o) return; if (ui.sz) ui.sz.value = Math.log2(o.s); if (ui.rot) ui.rot.value = Math.round(((o.r * 180 / Math.PI) + 540) % 360 - 180); };
// dialogs
ui.newDialog = () => {
  const d = $('#d-new'), list = $('#d-new-list'); list.replaceChildren();
  for (const [k, t] of Object.entries(TEMPLATES)) list.append(el('button', { type: 'button', className: 'tpl', onclick: () => { d.close(); const keep = hist.slice(0, hi + 1); const s = SIZES.find(s => s[0] === $('#d-new-size').value) || SIZES[0]; t.make(s[2], s[3]); if (k !== 'realm') { sel = []; paperCache = null; fit(); ui.page(); ui.inspect(); } hist = keep; hi = keep.length - 1; commit(); dirty(); } }, el('b', { textContent: t.name }), el('span', { textContent: t.note })));
  const ss = $('#d-new-size'); if (!ss.options.length) for (const [k, n, w, h] of SIZES) ss.append(el('option', { value: k, textContent: `${n} (${w} × ${h})` }));
  d.showModal();
};
ui.exportDialog = () => {
  const d = $('#d-export'), c = credits(); $('#x-credit').textContent = c.used.length ? (c.by.length ? `${c.by.length} of your cutouts are CC BY 4.0, so name their source when you share the picture. Copy the credits below.` : `All ${c.used.length} cutouts you used are public domain or CC0, so you can use the picture for anything. Credit is welcome.`) : 'Your picture uses no cutouts from the library.';
  $('#x-size').textContent = `${doc.w} × ${doc.h} px`; d.showModal();
};
async function exportAs(scale, type) {
  const btn = $('#x-go'); btn.disabled = true; btn.textContent = 'Painting…';
  try { const b = await renderOut(scale, type); download(b, fname() + (type === 'image/jpeg' ? '.jpg' : '.png')); ui.toast('Your picture is downloading.'); window.umami?.track?.('maker-export'); }
  catch (err) { console.error(err); ui.toast('The export failed. Try a smaller size.'); }
  btn.disabled = false; btn.textContent = 'Download picture';
}
async function share() {
  try {
    const p = await pack(tidy()), url = `${location.origin}/make/#d=${p}`;
    if (url.length > 60000) { ui.toast('This design is too big for a link. Use Save file instead.'); return; }
    await navigator.clipboard.writeText(url); ui.toast('Link copied. Anyone who opens it sees your design and can change their own copy.');
  } catch { ui.toast('Your browser would not copy the link. Use Save file instead.'); }
}
ui.help = () => $('#d-help').showModal();

// ---------------------------------------------------------------- start
async function start() {
  try { await loadLib(); } catch { $('#loading').textContent = 'The library did not load. Refresh the page to try again.'; return; }
  buildUI(); size(); buildLibrary();
  D.fonts?.addEventListener?.('loadingdone', () => { fontsReady++; for (const o of doc?.objs || []) if (o.t === 'text') o._lay = null; dirty(); });
  fontsLoaded().then(() => { fontsReady++; for (const o of doc?.objs || []) if (o.t === 'text') o._lay = null; dirty(); });
  const add0 = new URLSearchParams(location.search).get('add'); let loaded = false;
  const m = location.hash.match(/^#d=([A-Za-z0-9_-]+)/);
  if (m) { try { loadDoc(await unpack(m[1])); loaded = true; history.replaceState(null, '', location.pathname + location.search); ui.toast('Here is the design you were sent. Your changes stay on your device.'); } catch { ui.toast('That design link is broken.'); } }
  if (!loaded) { const s = localStorage.getItem('tutla-maker'); if (s) try { loadDoc(s); loaded = true; } catch {} }
  if (!loaded) realm(); else { hist = []; hi = -1; commit(); }
  if (add0 && BY.has(add0)) { history.replaceState(null, '', location.pathname); addAsset(A(add0)); ui.toast('Added it to your page. Drag the corners to resize it.'); }
  $('#loading').remove(); ui.page(); ui.tools(); ui.undo();
}
function buildLibrary() { ui.search(true); }
start();
})();
