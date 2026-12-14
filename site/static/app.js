'use strict';
const $ = s => document.querySelector(s), el = (t, p = {}, ...k) => { const n = Object.assign(document.createElement(t), p); n.append(...k); return n; };
const fold = s => s.normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase(), words = s => fold(s).split(/[^a-z0-9]+/).filter(Boolean);
const fmt = n => n.toLocaleString('en'), size = kb => kb >= 1e6 ? (kb / 1e6).toFixed(1) + ' GB' : kb >= 1000 ? (kb / 1000).toFixed(1) + ' MB' : kb + ' KB';
const PIG = { b: 'blue', r: 'red', g: 'green', y: 'gold', w: 'white' }, STEP = 90;
// other words people type for the same thing
const ALSO = {
  figure: 'person people man men human character figure', misc: 'miscellaneous other fragment ornament', 'initial-letter': 'initial letter alphabet drop cap illuminated capital typography', 'ornamental-frame': 'frame border hollow empty window picture', 'decorative-border': 'border strip divider line edge ornament',
  castle: 'fortress fort city stronghold', tower: 'castle keep fort', church: 'cathedral chapel abbey', house: 'building home', ship: 'boat vessel sailing sea', ark: 'ship boat noah', sword: 'blade weapon', dagger: 'knife blade weapon', spear: 'lance pike polearm weapon', axe: 'hatchet weapon', mace: 'weapon club', club: 'weapon mace', bow: 'archery weapon', arrow: 'archery weapon', crossbow: 'archery weapon arbalest', quiver: 'archery arrows', flail: 'weapon', scabbard: 'sheath sword',
  shield: 'heraldry heraldic buckler', 'coat-of-arms': 'heraldry heraldic crest shield', banner: 'flag pennant heraldry', helmet: 'helm armour', armour: 'armor mail chainmail', surcoat: 'tabard clothes', horse: 'pony stallion mount', 'horse-head': 'horse', dog: 'hound', cow: 'ox bull cattle', sheep: 'lamb ram', goat: 'ibex', deer: 'stag hart antelope', pig: 'swine', boar: 'pig', rabbit: 'hare bunny', rooster: 'cock hen chicken', snake: 'serpent', monkey: 'ape', bird: 'birds', eagle: 'bird hawk falcon', stork: 'bird heron crane', swan: 'bird goose', owl: 'bird', peacock: 'bird', wing: 'wings feather', fish: 'whale sea', bee: 'insect',
  dragon: 'wyvern monster serpent beast', griffin: 'gryphon monster beast', monster: 'beast creature', mermaid: 'siren sea', devil: 'demon', angel: 'wings', lute: 'music instrument guitar', harp: 'music instrument', fiddle: 'music instrument violin viola', psaltery: 'music instrument zither', trumpet: 'music instrument horn', horn: 'music instrument trumpet', pipe: 'music instrument flute', drum: 'music instrument', organ: 'music instrument', bell: 'music instrument',
  crown: 'king queen royal jewellery', sceptre: 'scepter royal king rod', throne: 'chair seat king', chair: 'seat', stool: 'seat', robe: 'clothes dress cloak', hat: 'clothes cap headwear', turban: 'clothes headwear', boot: 'shoe clothes', glove: 'clothes gauntlet', belt: 'clothes', book: 'manuscript codex', quill: 'pen writing feather', inkpot: 'ink writing', scroll: 'parchment banderole', chalice: 'cup goblet grail', cup: 'goblet drink', jug: 'pitcher', barrel: 'cask', bread: 'food loaf', cheese: 'food', melon: 'food fruit', apple: 'food fruit', grapes: 'food fruit wine', cabbage: 'food vegetable lettuce', onion: 'food vegetable', pomegranate: 'food fruit',
  tree: 'plant forest', leaf: 'plant foliage acanthus', branch: 'plant twig', vine: 'plant foliage', flower: 'plant blossom rose', plant: 'herb', wheat: 'plant corn grain', rock: 'stone', fire: 'flame flames', waves: 'water sea', star: 'sky', moon: 'sky crescent', sun: 'sky', cloud: 'sky', halo: 'nimbus saint gold', 'compass-rose': 'compass map north', 'wind-head': 'wind map face blowing', island: 'map', mountain: 'map hill', tomb: 'grave coffin', cross: 'crucifix', cart: 'wagon', wheel: 'wagon', sickle: 'tool farming', scythe: 'tool farming', spade: 'tool shovel', hammer: 'tool', saw: 'tool', plough: 'plow tool farming', ladder: 'siege', well: 'water',
};
const TAGALSO = { king: 'royal crown ruler', queen: 'royal crown lady', knight: 'warrior soldier armour armor mail fighter', fencer: 'swordsman fighter sword buckler duel', monk: 'friar priest', nun: 'veil', bishop: 'priest pope mitre', angel: 'wings', saint: 'halo holy', musician: 'music player minstrel bard', farmer: 'peasant worker', woman: 'lady female girl', naked: 'nude', sitting: 'seated sitting', kneeling: 'praying prayer' };
const state = { q: '', f: {}, min: 0, from: '', to: '', sort: '', only: false };
let L, A = [], hits = [], shown = 0, facets = [], vocab = new Map(), vlist = [], picked = new Map(), openAt = -1, seed = Math.random() * 1e9 | 0;

const shape = r => r > 4 || r < .25 ? 'Long strip' : r > 1.25 ? 'Wide' : r < .8 ? 'Tall' : 'Square';
function load(j) {
  L = j; const cats = j.cats, labels = j.labels;
  A = j.assets.map(([id, c, l, w, h, kb, s, col, g, tags = []], i) => {
    const S = j.sources[s], cat = cats[c][0], stem = id.endsWith('-' + cat) ? id.slice(0, -cat.length - 1) : id, lab = labels[l];
    return { i, id, cat, catName: cats[c][1], type: lab[0], typeName: lab[1], name: tags.length ? j.tags[tags[0]] : lab[1], w, h, kb, tags, col, g: PIG[g], m: S[0], d: S[1], y: S[2], c: S[3], fo: S[4], t: S[5], by: S[6], u: S[7], l: S[8],
      png: `/files/${cat}/${encodeURIComponent(stem)}.png`, view: Math.max(w, h) > 768 || kb > 400 ? `/preview/${cat}/${encodeURIComponent(stem)}.webp` : `/files/${cat}/${encodeURIComponent(stem)}.png`, thumb: `/thumbs/${cat}/${encodeURIComponent(stem)}.webp`, shape: shape(w / h), stem };
  });
  // search index: word -> Map(asset, weight)
  const put = (text, a, w) => { for (const t of words(text)) { let m = vocab.get(t); if (!m) vocab.set(t, m = new Map()); if ((m.get(a.i) || 0) < w) m.set(a.i, w); } };
  for (const a of A) {
    put(a.typeName, a, 12); put(a.type, a, 12); put(ALSO[a.type] || '', a, 6); for (const t of a.tags) { put(j.tags[t], a, 11); put(TAGALSO[t] || '', a, 6); }
    put(a.catName, a, 4); put(a.m, a, 7); put(a.by, a, 3); put(a.t, a, 2); put(a.d + ' ' + a.c + ' century', a, 2); put(a.fo, a, 2); put(a.col, a, 3); put(a.id, a, 1);
  }
  vlist = [...vocab.keys()].sort();
  facets = [
    { k: 'cat', t: 'Category', of: a => [a.cat], label: v => cats.find(c => c[0] === v)[1], open: 1 },
    { k: 'type', t: 'Type', of: a => [a.type], label: v => labels.find(c => c[0] === v)[1], find: 1, open: 1 },
    { k: 'who', t: 'Kind of person', of: a => a.tags, label: v => j.tags[v], note: 'Assigned automatically, so not every figure has one.' },
    { k: 'colour', t: 'Main colour', of: a => [a.col], label: v => v[0].toUpperCase() + v.slice(1), swatch: j.colours, open: 1 },
    { k: 'century', t: 'Century', of: a => [a.c], label: v => v + ' century', by: (x, y) => parseInt(x) - parseInt(y), open: 1 },
    { k: 'src', t: 'Manuscript or source', of: a => [a.m], label: v => v, find: 1, open: 1 },
    { k: 'shape', t: 'Shape', of: a => [a.shape], label: v => v },
    { k: 'artist', t: 'Artist', of: a => [a.by], label: v => v, find: 1 },
    { k: 'lic', t: 'Licence', of: a => [a.l], label: v => v === 'CC BY 4.0' ? 'CC BY 4.0 (credit needed)' : v },
  ];
  for (const f of facets) { f.vals = a => f.of(a); state.f[f.k] = new Set(); }
}

// ---------- search
const near = (a, b) => { // one typo: change, add, drop or swap a letter
  if (Math.abs(a.length - b.length) > 1 || a === b) return a === b; let i = 0; while (i < a.length && a[i] === b[i]) i++;
  const x = a.slice(i), y = b.slice(i); return x.slice(1) === y.slice(1) || x.slice(1) === y || x === y.slice(1) || (x[0] === y[1] && x[1] === y[0] && x.slice(2) === y.slice(2));
};
const stems = t => { const s = [t]; if (t.length > 3 && t.endsWith('s')) s.push(t.slice(0, -1)); if (t.length > 4 && t.endsWith('es')) s.push(t.slice(0, -2)); if (t.endsWith('ves')) s.push(t.slice(0, -3) + 'f'); if (t.endsWith('ies')) s.push(t.slice(0, -3) + 'y'); return s; };
function term(t) {
  const out = new Map(), add = (v, k) => { for (const [i, w] of vocab.get(v)) if ((out.get(i) || 0) < w * k) out.set(i, w * k); };
  for (const s of stems(t)) if (vocab.has(s)) add(s, 1);
  if (t.length > 1) for (const v of vlist) if (v.length > t.length && v.startsWith(t)) add(v, out.size ? .35 : .6);
  if (!out.size && t.length > 3) for (const v of vlist) if (v.length > 3 && near(t, v)) add(v, .4);
  return out;
}
let qc = null;
function scores(q) {
  if (qc && qc.q === q) return qc.r; let r = null; const no = new Set();
  const stop = new Set(['a', 'an', 'the', 'of', 'and', 'with', 'from', 'in', 'on', 'png', 'medieval', 'transparent', 'free']), all = fold(q).split(/\s+/).filter(Boolean);
  for (const raw of all) {
    const neg = raw[0] === '-' && raw.length > 1;
    for (const t of words(raw)) {
      if (neg) { for (const i of term(t).keys()) no.add(i); continue; }
      if (stop.has(t)) continue; const m = term(t);
      r = r ? new Map([...r].filter(([i]) => m.has(i)).map(([i, w]) => [i, w + m.get(i)])) : m;
    }
  }
  if (no.size) { r = r || new Map(A.map(a => [a.i, 1])); for (const i of no) r.delete(i); }
  qc = { q, r }; return r;
}
function run() {
  const sc = scores(state.q), on = facets.filter(f => state.f[f.k].size), from = +state.from || 0, to = +state.to || 9999;
  hits = []; for (const f of facets) f.n = new Map();
  for (const a of A) {
    if (sc && !sc.has(a.i) || state.min && Math.max(a.w, a.h) < state.min || a.y < from || a.y > to || state.only && !picked.has(a.i)) continue;
    let miss = null, n = 0; for (const f of on) if (!f.vals(a).some(v => state.f[f.k].has(v))) { miss = f; if (++n > 1) break; }
    if (n > 1) continue;
    for (const f of n ? [miss] : facets) for (const v of f.vals(a)) f.n.set(v, (f.n.get(v) || 0) + 1);
    if (!n) hits.push(a);
  }
  const rnd = a => { let x = (a.i + 1) * 2654435761 ^ seed; x ^= x >>> 15; x = Math.imul(x, 2246822519); return (x ^ x >>> 13) >>> 0; };
  const px = a => a.w * a.h, rank = a => Math.min(a.w, a.h, 500) / 250 - (a.type === 'misc' ? 2 : a.cat === 'frames' ? 1.6 : 0) + rnd(a) / 4294967296 * 4;
  const key = { big: (a, b) => px(b) - px(a), old: (a, b) => a.y - b.y || px(b) - px(a), new: (a, b) => b.y - a.y || px(b) - px(a), name: (a, b) => a.typeName.localeCompare(b.typeName) || a.m.localeCompare(b.m), mix: (a, b) => rnd(a) - rnd(b) };
  const R = new Map(hits.map(a => [a, (sc ? sc.get(a.i) * 2 : 0) + rank(a)])); hits.sort(key[state.sort] || ((a, b) => R.get(b) - R.get(a)));
}

// ---------- drawing
const grid = $('#grid'), ul = el('ul', { className: 'grid' });
function card(a, at) {
  const li = el('li', { className: `tile g-${a.g}` + (picked.has(a.i) ? ' on' : '') }), k = Math.min(1, 256 / Math.max(a.w, a.h)); li.dataset.i = a.i; li.dataset.at = at;
  li.append(el('a', { href: `/asset/${a.id}/`, className: 'pic' }, el('img', { src: a.thumb, width: Math.max(1, a.w * k | 0), height: Math.max(1, a.h * k | 0), alt: `${a.name} from ${a.m}, ${a.c} century`, loading: 'lazy', decoding: 'async' })),
    el('p', {}, el('b', { textContent: a.name }), el('span', { textContent: a.m })),
    el('label', { className: 'pick', title: 'Select' }, el('input', { type: 'checkbox', checked: picked.has(a.i), ariaLabel: `Select ${a.name}` })),
    el('a', { className: 'dl', href: a.png, download: a.stem + '.png', title: `Download PNG, ${a.w} × ${a.h}`, ariaLabel: `Download ${a.name} PNG`, textContent: '↓' }));
  return li;
}
function more() { const f = document.createDocumentFragment(), end = Math.min(hits.length, shown + STEP); for (; shown < end; shown++) f.append(card(hits[shown], shown)); ul.append(f); $('#more').hidden = shown >= hits.length; }
function drawFacets() {
  const box = $('#facets');
  if (!box.dataset.made) {
    box.dataset.made = 1; box.textContent = '';
    for (const f of facets) {
      f.list = el('div', { className: f.swatch ? 'opts sw' : 'opts' }); f.tot = el('small');
      const d = el('details', { open: !!f.open }, el('summary', {}, f.t, f.tot));
      if (f.note) d.append(el('p', { className: 'note', textContent: f.note }));
      if (f.find) { f.inp = el('input', { type: 'search', placeholder: 'Find in this list', ariaLabel: `Find in ${f.t}` }); f.inp.addEventListener('input', () => drawOpts(f)); d.append(f.inp); }
      d.append(f.list); box.append(d);
      f.list.addEventListener('change', e => { const s = state.f[f.k]; e.target.checked ? s.add(e.target.value) : s.delete(e.target.value); update(); });
    }
    const ys = A.map(a => a.y), lo = Math.min(...ys), hi = Math.max(...ys), num = (k, t, ph) => { const i = el('input', { type: 'number', id: 'y' + k, min: lo, max: hi, placeholder: ph, value: state[k] }); i.addEventListener('change', () => { state[k] = i.value; update(); }); return el('label', {}, t + ' ', i); };
    const mn = el('select', { id: 'min' }, ...[[0, 'Any size'], [300, '300 px or more'], [600, '600 px or more'], [1000, '1,000 px or more'], [1500, '1,500 px or more']].map(([v, t]) => el('option', { value: v, textContent: t }))); mn.addEventListener('change', () => { state.min = +mn.value; update(); });
    box.append(el('details', { open: true }, el('summary', {}, 'Year and size'), el('div', { className: 'yr' }, num('from', 'From', lo), num('to', 'To', hi)), el('label', { className: 'mn' }, 'Longest side ', mn)));
  }
  $('#min').value = state.min; $('#yfrom').value = state.from; $('#yto').value = state.to; facets.forEach(drawOpts);
}
function drawOpts(f) {
  const on = state.f[f.k], q = f.inp ? fold(f.inp.value) : '', vals = new Set([...f.n.keys(), ...on]);
  let v = [...vals].filter(x => !q || fold(f.label(x)).includes(q)); v.sort(f.by || ((x, y) => on.has(y) - on.has(x) || (f.n.get(y) || 0) - (f.n.get(x) || 0) || f.label(x).localeCompare(f.label(y))));
  f.tot.textContent = on.size ? `${on.size} on` : '';
  const top = f.list.scrollTop, act = document.activeElement, had = f.list.contains(act) ? act.value : null;
  f.list.replaceChildren(...v.map(x => { const i = el('input', { type: 'checkbox', value: x, checked: on.has(x) }), n = f.n.get(x) || 0, l = el('label', { title: f.swatch ? `${f.label(x)}, ${fmt(n)}` : '' }, i); if (f.swatch) { const s = el('i'); s.style.background = f.swatch[x]; l.append(s); } l.append(el('span', { textContent: f.label(x) }), el('small', { textContent: fmt(n) })); return l; }));
  if (!v.length) f.list.append(el('p', { className: 'note', textContent: 'Nothing here with the current filters.' }));
  f.list.scrollTop = top; if (had !== null) [...f.list.querySelectorAll('input')].find(i => i.value === had)?.focus({ preventScroll: true });
}
function drawChips() {
  const c = [], add = (t, f) => { const b = el('button', { type: 'button', textContent: t + ' ×', ariaLabel: 'Remove filter: ' + t }); b.addEventListener('click', () => { f(); update(); }); c.push(b); };
  if (state.q) add(`“${state.q}”`, () => { state.q = ''; $('#q').value = ''; });
  for (const f of facets) for (const v of state.f[f.k]) add(f.label(v), () => state.f[f.k].delete(v));
  if (state.from || state.to) add(`Years ${state.from || '…'} to ${state.to || '…'}`, () => state.from = state.to = ''); if (state.min) add(`${fmt(state.min)} px or more`, () => state.min = 0); if (state.only) add('Selected only', () => state.only = false);
  if (c.length > 1) { const b = el('button', { type: 'button', className: 'all', textContent: 'Clear all' }); b.addEventListener('click', clearAll); c.push(b); }
  $('#chips').replaceChildren(...c);
}
function clearAll() { state.q = $('#q').value = ''; for (const k in state.f) state.f[k].clear(); state.min = 0; state.from = state.to = ''; state.only = false; update(); }
function toURL() { const p = new URLSearchParams(); if (state.q) p.set('q', state.q); for (const f of facets) for (const v of state.f[f.k]) p.append(f.k, v); if (state.min) p.set('min', state.min); if (state.from) p.set('from', state.from); if (state.to) p.set('to', state.to); if (state.sort) p.set('sort', state.sort); const s = p.toString(); return s ? '/?' + s : '/'; }
function fromURL() {
  const p = new URLSearchParams(location.search); state.q = p.get('q') || ''; for (const f of facets) state.f[f.k] = new Set(p.getAll(f.k).filter(v => A.some(a => f.vals(a).includes(v))));
  state.min = +p.get('min') || 0; state.from = p.get('from') || ''; state.to = p.get('to') || ''; state.sort = p.get('sort') || ''; $('#q').value = state.q; $('#sort').value = state.sort;
}
function update(push = true) {
  run(); if (push) history.pushState(null, '', toURL()); shown = 0; ul.textContent = ''; if (grid.firstChild !== ul) grid.replaceChildren(ul); more(); drawFacets(); drawChips();
  $('#count').innerHTML = `<b>${fmt(hits.length)}</b> cutout${hits.length === 1 ? '' : 's'}`; $('#fclose').textContent = `Show ${fmt(hits.length)} results`;
  const em = $('#empty'); em.hidden = hits.length > 0;
  if (!hits.length) { const b = el('button', { className: 'btn', textContent: 'Clear all filters' }); b.addEventListener('click', clearAll); em.replaceChildren('Nothing matches. Try a simpler word, or remove a filter. ', b); }
}

// ---------- details
const view = $('#view');
function show(at) {
  const a = hits[at]; if (!a) return; openAt = at; if (at > shown - 5) more();
  const cr = `${a.m}${a.fo ? ', ' + a.fo : ''} (${a.d}). ${a.by}. ${a.l}, via Wikimedia Commons: ${a.u}`, full = el('img', { src: a.thumb, alt: `${a.name} from ${a.m}`, width: a.w, height: a.h }), hi = new Image(); hi.onload = () => { if (openAt === at) full.src = a.view; }; hi.src = a.view;
  const b = (t, f, c = 'btn') => { const x = el('button', { type: 'button', className: c, textContent: t }); x.addEventListener('click', () => f(x)); return x; };
  const set = (k, v) => { view.close(); state.q = $('#q').value = ''; for (const f in state.f) state.f[f].clear(); state.f[k].add(v); update(); scrollTo({ top: grid.getBoundingClientRect().top + scrollY - 160 }); };
  const go = (t, k, v) => b(t, () => set(k, v), 'lnk'), dl = el('dl'); const row = (k, ...v) => dl.append(el('dt', { textContent: k }), el('dd', {}, ...v));
  row('Type', go(a.typeName, 'type', a.type)); row('Source', go(a.m, 'src', a.m)); if (a.fo) row('Page', a.fo); row('Date', ...(a.d === a.c + ' century' ? [] : [a.d + ', ']), go(a.c + ' century', 'century', a.c)); row('Artist', a.by); row('Size', `${fmt(a.w)} × ${fmt(a.h)} px, ${size(a.kb)}`);
  row('Licence', el('a', { href: L.lic[a.l], textContent: a.l }), a.l.startsWith('CC BY') ? '. You must give credit.' : '. Credit is welcome, not required.'); row('Original', el('a', { href: a.u, target: '_blank', rel: 'noopener', textContent: 'Wikimedia Commons' }));
  const p = b(picked.has(a.i) ? 'Remove from selection' : 'Add to selection', x => { pick(a); x.textContent = picked.has(a.i) ? 'Remove from selection' : 'Add to selection'; });
  view.replaceChildren(el('div', { className: `stage g-${a.g}` }, full), el('div', { className: 'info' }, el('h2', { textContent: `${a.name} from ${a.m}` }), el('p', { className: 'acts' }, el('a', { className: 'btn gold', href: a.png, download: a.stem + '.png', textContent: `Download PNG (${size(a.kb)})` }), p, b('Copy credit line', async x => { try { await navigator.clipboard.writeText(cr); x.textContent = 'Credit line copied'; } catch { prompt('Copy this credit line:', cr); } })), dl, el('p', {}, el('a', { href: `/asset/${a.id}/`, textContent: 'Open its own page' }))),
    el('div', { className: 'nav' }, b('← Previous', () => show(openAt - 1)), b('Next →', () => show(openAt + 1)), b('Close', () => view.close())));
  view.querySelector('.nav button').disabled = at === 0; view.querySelectorAll('.nav button')[1].disabled = at === hits.length - 1; if (!view.open) view.showModal();
}
view.addEventListener('click', e => { if (e.target === view) view.close(); });
view.addEventListener('keydown', e => { if (e.key === 'ArrowRight') show(openAt + 1); else if (e.key === 'ArrowLeft') show(openAt - 1); });

// ---------- selection and its zip
const MAXN = 300, MAXKB = 400000;
function pick(a) { picked.has(a.i) ? picked.delete(a.i) : picked.set(a.i, a); for (const li of ul.querySelectorAll(`[data-i="${a.i}"]`)) { li.classList.toggle('on', picked.has(a.i)); li.querySelector('input').checked = picked.has(a.i); } tray(); }
function tray() { const kb = [...picked.values()].reduce((s, a) => s + a.kb, 0), over = picked.size > MAXN || kb > MAXKB; $('#tray').hidden = !picked.size; $('#tn').textContent = fmt(picked.size); $('#ts').textContent = over ? `${size(kb)}, too big for one zip (limit ${MAXN} files or 400 MB)` : size(kb); $('#tzip').disabled = over; try { localStorage.picked = JSON.stringify([...picked.values()].map(a => a.id)); } catch {} }
const CRC = new Uint32Array(256).map((_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xEDB88320 ^ n >>> 1 : n >>> 1; return n; });
const crc = u => { let c = -1; for (let i = 0; i < u.length; i++) c = CRC[(c ^ u[i]) & 255] ^ c >>> 8; return (c ^ -1) >>> 0; };
function zip(files) { // PNGs are already compressed, so the zip only stores them
  const out = [], dir = [], enc = new TextEncoder(); let at = 0, n = 0;
  for (const [name, data] of files) { const nm = enc.encode(name), h = new DataView(new ArrayBuffer(30)), d = new DataView(new ArrayBuffer(46)), c = crc(data); h.setUint32(0, 0x04034b50, true); d.setUint32(0, 0x02014b50, true); d.setUint16(4, 20, true);
    for (const [v, o] of [[h, 4], [d, 6]]) { v.setUint16(o, 20, true); v.setUint16(o + 2, 0x800, true); v.setUint16(o + 8, 0x21, true); v.setUint32(o + 10, c, true); v.setUint32(o + 14, data.length, true); v.setUint32(o + 18, data.length, true); v.setUint16(o + 22, nm.length, true); }
    d.setUint32(42, at, true); out.push(h.buffer, nm, data); dir.push(d.buffer, nm); at += 30 + nm.length + data.length; n++; }
  const z = new DataView(new ArrayBuffer(22)), len = dir.reduce((s, x) => s + x.byteLength, 0); z.setUint32(0, 0x06054b50, true); z.setUint16(8, n, true); z.setUint16(10, n, true); z.setUint32(12, len, true); z.setUint32(16, at, true); return new Blob([...out, ...dir, z.buffer], { type: 'application/zip' });
}
async function zipPicked() {
  const b = $('#tzip'), as = [...picked.values()], files = []; let done = 0, next = 0; b.disabled = true;
  try {
    await Promise.all([...Array(6)].map(async () => { while (next < as.length) { const a = as[next++], r = await fetch(a.png); if (!r.ok) throw Error(r.status); files.push([`${a.cat}/${a.stem}.png`, new Uint8Array(await r.arrayBuffer())]); b.textContent = `Fetching ${++done} of ${as.length}`; } }));
    files.push(['CREDITS.txt', new TextEncoder().encode(as.map(a => `${a.cat}/${a.stem}.png\n  ${a.m}${a.fo ? ', ' + a.fo : ''} (${a.d}). ${a.by}. ${a.l}. ${a.u}`).join('\n\n') + '\n')]);
    const u = URL.createObjectURL(zip(files)); el('a', { href: u, download: 'medieval-cutouts.zip' }).click(); setTimeout(() => URL.revokeObjectURL(u), 60000); b.textContent = 'Download zip';
  } catch { b.textContent = 'Failed. Try again'; }
  b.disabled = false;
}

// ---------- start
async function start() {
  load(await (await fetch(document.querySelector('script[data-lib]').dataset.lib)).json());
  $('#sugg').append(...[...L.labels.filter(l => !['figure', 'misc'].includes(l[0])).map(l => l[1]), ...Object.values(L.tags), ...new Set(L.sources.map(s => s[0]))].map(v => el('option', { value: v })));
  try { const s = new Set(JSON.parse(localStorage.picked || '[]')); for (const a of A) if (s.has(a.id)) picked.set(a.i, a); } catch {}
  try { $('#bg').value = localStorage.bg || ''; } catch {} const bg = () => { document.body.dataset.bg = $('#bg').value; try { localStorage.bg = $('#bg').value; } catch {} }; bg(); $('#bg').addEventListener('change', bg);
  let t; $('#q').addEventListener('input', () => { clearTimeout(t); t = setTimeout(() => { state.q = $('#q').value.trim(); run(); history.replaceState(null, '', toURL()); update(false); }, 160); });
  $('#search').addEventListener('submit', e => { e.preventDefault(); clearTimeout(t); state.q = $('#q').value.trim(); update(); $('#main').scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); });
  $('#sort').addEventListener('change', () => { state.sort = $('#sort').value; seed = Math.random() * 1e9 | 0; update(); });
  $('#more').addEventListener('click', more); new IntersectionObserver(e => { if (e[0].isIntersecting && shown && shown < hits.length) more(); }, { rootMargin: '900px' }).observe($('#more'));
  grid.addEventListener('click', e => { const li = e.target.closest('.tile'); if (!li || e.metaKey || e.ctrlKey || e.shiftKey || !e.target.closest('.pic')) return; e.preventDefault(); show(+li.dataset.at); });
  grid.addEventListener('change', e => { const li = e.target.closest('.tile'); if (li) pick(A[+li.dataset.i]); });
  $('#fopen').addEventListener('click', () => { document.body.classList.add('drawer'); $('#fclose').focus(); }); $('#fclose').addEventListener('click', () => { document.body.classList.remove('drawer'); $('#fopen').focus(); });
  addEventListener('keydown', e => { if (e.key === 'Escape' && !view.open) document.body.classList.remove('drawer'); if (e.key === '/' && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) { e.preventDefault(); $('#q').focus(); } });
  $('#tzip').addEventListener('click', zipPicked); $('#tclear').addEventListener('click', () => { for (const a of [...picked.values()]) pick(a); if (state.only) { state.only = false; update(); } }); $('#tshow').addEventListener('click', () => { for (const k in state.f) state.f[k].clear(); state.q = $('#q').value = ''; state.min = 0; state.from = state.to = ''; state.only = true; update(); });
  addEventListener('popstate', () => { fromURL(); update(false); }); fromURL(); update(false); tray(); document.body.classList.add('ready');
}
start().catch(err => { console.error(err); $('#facets').textContent = 'The search could not load. Reload the page, or browse the index instead.'; });
