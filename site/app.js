// Cast Atlas. Three scenes on one canvas:
//   world  every show is an island          /                            or  #all-shows
//   map    one show, one country per group  /family-guy                  or  #family-guy
//   orbit  one person in the middle         /family-guy/brian-griffin    or  #family-guy--brian-griffin
// The public site (pipeline/share.py) has real addresses and says so with data-root; anywhere else the part after # does it.
// Shows are drawn with the same land in world and map, so opening one is a single unbroken zoom.
{
const $ = s => document.querySelector(s), cv = $('#c'), ctx = cv.getContext('2d'), side = $('#side'), body = $('#body');
const h = (tag, props = {}, ...kids) => { const { attr, css, ...rest } = props, e = Object.assign(document.createElement(tag), rest); for (const k in attr) e.setAttribute(k, attr[k]); for (const k in css) e.style.setProperty(k, css[k]); e.append(...kids.flat().filter(k => k != null)); return e; };
const still = matchMedia('(prefers-reduced-motion: reduce)').matches, clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const ROOT = document.documentElement.dataset.root, CARD = window.CARD;      // CARD: pipeline/card.js is drawing preview pictures
const plural = (n, w) => `${n.toLocaleString('en')} ${w}${n === 1 ? '' : 's'}`;

let W = 0, H = 0, box = {}, T = d3.zoomIdentity, C = {};
let scene = 'world', world = [], cur = null;                     // cur: the open show's island in `world`
let D = null, N = [], adj = [], faces = [];                      // the open show
let sel = null, grp = null, hover = null, over = null, ping = null;
let lost = false, rings = null, landA = 1, ringA = 0, faceA = 1, fitK = 1, server = false, job = 0, timer = null;

// ---------- colours follow the theme ----------
function colours() {
  const probe = document.body.appendChild(h('i')), get = v => { probe.style.color = `var(--${v})`; return getComputedStyle(probe).color; };
  C = { bg: get('bg'), ink: get('ink'), dim: get('dim'), sea: get('sea'), shallow: get('shallow'), g: d3.range(8).map(i => get('g'+i)), l: d3.range(8).map(i => get('l'+i)) };
  const dark = d3.lab(C.bg).l < 50; C.halo = d3.range(8).map(i => dark ? mix(C.l[i], '#000', .35) : mix(C.l[i], '#fff', .55)); C.coast = C.l.map(c => dark ? mix(c, '#fff', .38) : mix(c, '#000', .34)); C.small = C.l.map(c => dark ? mix(c, '#fff', .62) : mix(c, '#000', .5)); C.name = dark ? '#fff' : mix(C.ink, '#fff', .06); probe.remove();
}
function mix(a, b, t) { return d3.interpolateRgb(a, b)(t); }

// ---------- the world of shows ----------
const ident = s => s.normalize('NFKD').replace(/[\u0300-\u036f']/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
function idents(names) { const seen = new Set(); return names.map((n, i) => { let id = ident(n) || 'p'+i; if (seen.has(id)) id += '-'+i; seen.add(id); return id; }); }
const circle = (im, sx, sy, s) => { const c = h('canvas', { width: s, height: s }), x = c.getContext('2d'); x.beginPath(); x.arc(s/2, s/2, s/2, 0, 7); x.clip(); x.drawImage(im, sx, sy, s, s, 0, 0, s, s); return c; };

const SEAS = ['Animation', 'Comedy', 'Drama', 'Anime']; let seas = [], leads = [];
async function loadIndex() {
  const list = await (await fetch('data/index.json')).json(), old = new Map(world.map(w => [w.slug, w]));
  world = list.map(s => ({ ...s, ids: idents(s.who), top: old.get(s.slug)?.top || [] })); leads = [];
  const im = new Image(); im.onload = () => { leads = world.map((w, i) => w.m[0][4] ? circle(im, i%16*64, (i/16|0)*64, 64) : null); draw(); }; im.src = 'data/leads.webp';
}
// How far a face may grow before it touches its neighbours, so nobody has to be a mere dot because the screen is small.
function rooms(P) { for (const p of P) { p.m = 1e4; if (!p.far) for (const o of P) if (o !== p) { const d = Math.hypot(o.x-p.x, o.y-p.y); p.m = Math.min(p.m, d/2, d-o.q); } if (p.far) p.m = 0; } return P; }
const islandBox = () => ({ x: 0, y: 0, w: box.w, h: box.h });
// Rough land is enough for a small island; the fine version is made when someone comes close.
function shape(w, fine = true) {
  if (!w.geo) { w.geo = Geo.arrange(w.m, w.groups, islandBox()); rooms(w.geo.P); const g = w.geo, c = w.cell; w.s = Math.min(c.w*.95/(g.x1-g.x0), (c.h-c.title)/(g.y1-g.y0), c.w/760); w.ox = c.x+c.w/2-(g.x0+g.x1)/2*w.s; w.oy = c.y+(c.h-c.title)/2-(g.y0+g.y1)/2*w.s; }
  if (!w.land || fine && !w.fine) { w.land = Geo.land(w.geo, w.groups.length, fine ? 24000 : 5000); w.fine = fine; w.pic = null; } return w;
}

// Every kind of show is a sea, sized by how many shows it holds. Inside, each show has a cell of its own, so no island or name can touch another.
function placeWorld() {
  const by = d3.groups(world, w => w.kind).sort((a, b) => SEAS.indexOf(a[0])-SEAS.indexOf(b[0])), many = world.length > 24 && by.length > 1, small = box.w < 560;
  const tree = d3.treemap().tile(d3.treemapSquarify.ratio(1.1)).size([box.w, box.h]).paddingInner(small ? 10 : 26)(d3.hierarchy({ kids: many ? by.map(([kind, shows]) => ({ kind, shows })) : [{ kind: '', shows: world }] }, d => d.kids).sum(d => d.shows ? d.shows.length+3 : 0));
  seas = tree.leaves().map(l => {
    const { kind, shows } = l.data, head = many ? (small ? 24 : 34) : 0, x = box.x+l.x0, y = box.y+l.y0, w = l.x1-l.x0, h = l.y1-l.y0, n = shows.length; let best = null;
    for (let r = 1; r <= n; r++) { const rows = d3.range(r).map(i => Math.round((i+1)*n/r)-Math.round(i*n/r)), cw = w/d3.max(rows), ch = (h-head)/r, title = cw < 62 ? (small ? ch*.36 : 4) : clamp(cw*.3, 26, 36), k = Math.min(cw/1.2, ch-title)*(title > 4 || small ? 1 : .7);      // rather a smaller island than no name
      if (!best || k > best.k) best = { k, rows, ch, title }; }
    let i = 0; best.rows.forEach((k, r) => { const cw = Math.min(w/k, w/d3.max(best.rows)*1.25); for (let j = 0; j < k; j++, i++) Object.assign(shows[i], { cell: { x: x+w/2+(j-k/2)*cw, y: y+head+r*best.ch, w: cw, h: best.ch, title: best.title }, geo: null, land: null, pic: null }); });
    return { kind, n, x, y, w, h, head };
  });
}
// The same view expressed in world or in one show's own coordinates.
const toWorld = (t, w) => { const k = t.k/w.s; return d3.zoomIdentity.translate(t.x-w.ox*k, t.y-w.oy*k).scale(k); };
const toShow = (t, w) => d3.zoomIdentity.translate(t.x+w.ox*t.k, t.y+w.oy*t.k).scale(t.k*w.s);
const showFit = w => Geo.fit(w.geo, box);
const inView = w => { const c = w.cell, t = T; return t.applyX(c.x+c.w) > 0 && t.applyX(c.x) < W && t.applyY(c.y+c.h) > 0 && t.applyY(c.y) < H; };

let filling = false;
function fillWorld() {                                            // a few islands per frame, those in view first, so the page never freezes
  if (filling) return; filling = true;
  const next = () => {
    const t0 = performance.now(); let w;
    do { w = world.find(w => !w.land && inView(w)) || world.find(w => !w.land) || (scene === 'world' && !timer ? world.find(w => !w.fine && T.k*w.s > .3 && inView(w)) : null); if (w) shape(w, T.k*(w.s || 0) > .3); } while (w && performance.now()-t0 < 9);
    draw(); if (w) requestAnimationFrame(next); else { filling = false; if (scene === 'world') limits(); }
  };
  requestAnimationFrame(next);
}
function crew(w) {                                                // the five leads, fetched when an island is big enough to show them
  if (w.top.length || w.asked) return; w.asked = true; if (!w.m.slice(0, 5).some(m => m[4])) return; const im = new Image(); im.onload = () => { w.top = d3.range(5).map(i => w.m[i]?.[4] ? circle(im, i*96, 0, 96) : null); draw(); }; im.src = `data/${w.slug}.s.webp`;
}

// ---------- opening one show ----------
const spotOf = p => ({ x: p.x, y: p.y, q: p.q, m: p.m });
// The size of someone on the screen. Zooming in, faces grow slower than the land; the small ones get up to a readable size where there is room.
const radius = n => { const own = n.q*T.k*(scene === 'orbit' ? 1 : Math.max(1, T.k/fitK)**-.32); return Math.max(own, Math.min(box.w < 560 ? 10 : 13, n.m*T.k-1.5)); };
const kept = new Map();
function fetchShow(slug) {
  if (!kept.has(slug)) kept.set(slug, (async () => { const r = await fetch(`data/${slug}.json`); if (!r.ok) throw new Error('missing'); const d = await r.json(), im = new Image(); if (d.nodes.some(n => n.img)) { im.src = `data/${slug}.webp`; try { await im.decode(); } catch { } } return { d, im }; })().catch(e => { kept.delete(slug); throw e; }));
  return kept.get(slug);
}
function adopt({ d, im }, w) {
  if (d.nodes.length !== w.who.length || d.nodes.some((n, i) => n.n !== w.who[i] || n.g !== w.m[i][3])) {        // the map is newer than the index a browser had kept
    const who = d.nodes.map(n => n.n); Object.assign(w, { who, ids: idents(who), groups: d.groups, m: d.nodes.map(n => [...n.p, n.r, n.g, n.img]), aka: null, keys: null, geo: null, land: null, fine: false, pic: null, top: [], asked: false });
  }
  D = d; cur = shape(w); D.rows = Math.ceil(D.nodes.length/10);
  N = D.nodes.map((n, i) => { const p = w.geo.P[i]; return { ...n, i, id: w.ids[i], ...spotOf(p) }; });
  adj = N.map(() => []); for (const [a, b, s, e, best] of D.links) { const l = { s, e, best }; adj[a].push({ o: b, l }); adj[b].push({ o: a, l }); } adj.forEach(a => a.sort((x, y) => y.l.s-x.l.s));
  faces = N.map((n, i) => n.img && im.naturalWidth ? circle(im, i%10*128, (i/10|0)*128, 128) : null);
}

// ---------- moving around ----------
const setT = t => d3.select(cv).call(zoom.transform, t);
const stop = () => { timer?.stop(); timer = null; };
function run(ms, step) { stop(); if (still || ms <= 0) { step(1); return Promise.resolve(); } return new Promise(done => { const t0 = performance.now(); timer = d3.timer(() => { const v = Math.min(1, (performance.now()-t0)/ms); step(v); if (v >= 1) { stop(); done(); } }); }); }
const camera = t => [(W/2-t.x)/t.k, (H/2-t.y)/t.k, W/t.k];
function fly(to, ms) { const i = d3.interpolateZoom.rho(1.15)(camera(T), camera(to)), e = d3.easeCubicInOut; return run(ms ?? clamp(i.duration*.75, 450, 1400), v => { const [x, y, w] = i(e(v)), k = W/w; setT(v >= 1 ? to : d3.zoomIdentity.translate(W/2-x*k, H/2-y*k).scale(k)); }); }
function limits() { zoom.scaleExtent(scene === 'world' ? [.7, 1.15*(d3.max(world, w => w.geo ? fitKof(w)/w.s : 0) || 50)] : [fitK*.3, fitK*9]); }
const address = (s, who) => ROOT ? ROOT+(s || '')+(who ? '/'+who : '') : '#'+(s || 'all-shows')+(who ? '--'+who : '');
const setPlace = (s, who, now) => { const to = address(s, who); if (CARD || new URL(to, location.href).href === location.href) return; if (ROOT) history[now ? 'replaceState' : 'pushState'](null, '', to); else if (now) location.replace(to); else location.hash = to; };

async function goWorld(now) {
  const my = ++job; setPlace('', '', now); sheet(false);
  if (scene === 'orbit') { landA = 1; ringA = 0; rings = null; N.forEach((n, i) => Object.assign(n, spotOf(cur.geo.P[i]))); setT(showFit(cur)); }
  if (scene !== 'world') { const t = toWorld(T, cur); scene = 'world'; limits(); setT(t); }
  sel = grp = hover = over = null; chrome(); panel(); lost = false; fillWorld();
  if (now) setT(d3.zoomIdentity); else await fly(d3.zoomIdentity); if (my === job) { cur = null; D = null; chrome(); draw(); }
}
async function openShow(slug, who, now) {
  const my = ++job, w = world.find(s => s.slug === slug); if (!w) return goWorld(now);
  setPlace(slug, who, now); const got = fetchShow(slug); got.catch(() => { }); sel = grp = hover = over = null; sheet(false);
  if (!now) {
    if (scene === 'orbit') { landA = 1; ringA = 0; rings = null; setT(showFit(cur)); }
    if (scene !== 'world') { const t = toWorld(T, cur); scene = 'world'; limits(); setT(t); }
    cur = shape(w); chrome(); body.replaceChildren(h('h2', { textContent: w.title }), h('p', { textContent: 'Opening the map…' })); fillWorld();
    await fly(toWorld(showFit(w), w)); if (my !== job) return;
  }
  let data; try { data = await got; } catch { if (my === job) { body.replaceChildren(h('h2', { textContent: w.title }), h('p', { textContent: 'This map could not be loaded. Check your connection and try again.' })); } return; } if (my !== job) return;
  adopt(data, w); scene = 'map'; landA = 1; ringA = 0; const t = showFit(w); fitK = t.k; limits(); setT(t);
  const i = who ? N.findIndex(n => n.id === who) : -1; if (i >= 0) { faceA = 1; return person(i, now); } if (who) setPlace(slug, '', true);
  chrome(); panel(); faceA = now ? 1 : 0; if (!now) run(260, v => { faceA = v; draw(); });
}

// people glide from the map into the orbit and back
async function morph(P, to, orbit, now) {
  const from = N.map(n => [n.x, n.y, n.q, n.m]), Z = T, la = landA, ra = ringA, k0 = fitK, iz = d3.interpolateNumber(Z.k, to.k); faceA = 1;
  await run(now ? 0 : 850, v => {
    const u = d3.easeCubicInOut(v), out = Math.max(0, 1-v/.35), into = Math.max(0, (v-.5)/.5);
    N.forEach((n, j) => { n.x = from[j][0]+(P[j].x-from[j][0])*u; n.y = from[j][1]+(P[j].y-from[j][1])*u; n.q = from[j][2]+(P[j].q-from[j][2])*u; n.m = from[j][3]+(P[j].m-from[j][3])*u; });
    landA = orbit ? la*out : Math.max(into, la*out); ringA = orbit ? into : ra*out; fitK = k0+(to.k-k0)*u;
    setT(v >= 1 ? to : d3.zoomIdentity.translate(Z.x+(to.x-Z.x)*u, Z.y+(to.y-Z.y)*u).scale(iz(u)));
  }); limits();
}
function person(i, now) {
  if (i === sel) return; ++job; sel = i; grp = hover = null; scene = 'orbit'; setPlace(D.slug, N[i].id, now); sheet(false); chrome(); panel();
  const o = orbit(i); rings = o.rings; return morph(o.P, Geo.fit(o, box), true, now);
}
async function backToMap() {
  const was = sel, my = ++job; sel = grp = hover = null; scene = 'map'; setPlace(D.slug); sheet(false); chrome(); panel();
  await morph(cur.geo.P, showFit(cur), false); if (my !== job || was == null || still) return;
  ping = { i: was, t: 0 }; await run(1400, v => { ping = { i: was, t: v }; draw(); }); ping = null; draw();    // show where they live
}
function group(g) {
  if (scene !== 'map') return; grp = g; hover = null; chrome(); panel(); sheet(false);
  if (g == null) return fly(showFit(cur), 600);
  const m = cur.geo.P.filter(p => p.g === g), l = cur.geo.labels.find(l => l.g === g), pad = 70, b = { x0: Math.min(d3.min(m, p => p.x-p.q), l.x-l.w/2)-pad, x1: Math.max(d3.max(m, p => p.x+p.q), l.x+l.w/2)+pad, y0: Math.min(d3.min(m, p => p.y-p.q), l.y-l.h/2)-pad, y1: Math.max(d3.max(m, p => p.y+p.q), l.y+l.h/2)+pad };
  const t = Geo.fit(b, box); return fly(t.k > fitK*2.6 ? Geo.fit({ x0: (b.x0+b.x1)/2-box.w/fitK/5.2, x1: (b.x0+b.x1)/2+box.w/fitK/5.2, y0: (b.y0+b.y1)/2-box.h/fitK/5.2, y1: (b.y0+b.y1)/2+box.h/fitK/5.2 }, box) : t, 650);
}
function toSea(s) {                                              // the whole sea if its names can be read that way, else its top left corner
  let t = Geo.fit({ x0: s.x-8, y0: s.y-4, x1: s.x+s.w+8, y1: s.y+s.h+4 }, box); const k = Math.max(76/d3.min(world.filter(w => w.kind === s.kind), w => w.cell.w), box.w < 560 ? Math.min(3, box.w/(s.w+12)) : 0);
  if (t.k < k) t = d3.zoomIdentity.translate(box.x+6-s.x*k, box.y+6-s.y*k).scale(k); sheet(false); return fly(t, 700).then(fillWorld);
}
const up = () => sel != null ? backToMap() : grp != null ? group(null) : scene !== 'world' ? goWorld() : fly(d3.zoomIdentity, 450);

// One person in the middle. Tied people by closeness; everyone else as dots on the rim, in their group's colour.
function orbit(c) {
  const tie = new Map(adj[c].map(a => [a.o, a.l.s**.5])), hi = adj[c][0].l.s**.5, lo = adj[c].at(-1).l.s**.5, small = box.w < 560, R0 = small ? 225 : 168, R1 = 520, rim = 640;
  const room = clamp(Math.sqrt(.36*R1*R1/d3.sum(adj[c], a => (28+N[a.o].r*.5)**2)), .95, 1.7), by = d3.groups(N.filter(n => n.i !== c), n => n.g).sort((a, b) => a[0]-b[0]), P = N.map(n => ({ x: 0, y: 0, q: small ? 100 : 80, i: n.i })), arcs = []; let a = -Math.PI/2; const gap = .05, total = N.length-1;
  for (const [g, m] of by) {
    const span = m.length/total*(2*Math.PI-gap*by.length), near = m.filter(n => tie.has(n.i)).sort((x, y) => tie.get(y.i)-tie.get(x.i)), far = m.filter(n => !tie.has(n.i)); arcs.push({ g, a0: a, a1: a+span });
    near.forEach((n, j) => { const t = a+span*(.08+.84*((j*.618034+.5)%1)), r = R0+(hi-tie.get(n.i))/(hi-lo || 1)*(R1-R0), p = P[n.i]; p.tx = p.x = Math.cos(t)*r; p.ty = p.y = Math.sin(t)*r; p.q = ((small ? 24 : 19)+n.r*.5)*room; });
    far.forEach((n, j) => { const t = a+span*(j+.5)/far.length, p = P[n.i]; p.fx = p.x = Math.cos(t)*rim; p.fy = p.y = Math.sin(t)*rim; p.q = 7; p.far = true; }); a += span+gap;
  }
  P[c].fx = P[c].fy = 0;
  d3.forceSimulation(P).force('c', d3.forceCollide(d => d.far ? 6 : d.i === c ? (small ? 178 : 118) : d.q+9).iterations(3)).force('x', d3.forceX(d => d.tx ?? d.x).strength(.25)).force('y', d3.forceY(d => d.ty ?? d.y).strength(.25)).alphaDecay(.02).stop().tick(160);
  const e = rim+(small ? 34 : 70); rooms(P); return { P, rings: { arcs, rim, r: [R0+45, (R0+R1)/2+20, R1+50] }, x0: -e, x1: e, y0: -e, y1: e };
}

// ---------- drawing ----------
let queued = false; const draw = () => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; paint(); }); } };
const px = (x, y) => { const d = devicePixelRatio || 1; ctx.setTransform(d, 0, 0, d, 0, 0); };
const local = (ox, oy, k) => { const d = devicePixelRatio || 1; ctx.setTransform(d*k, 0, 0, d*k, d*ox, d*oy); };
const disc = (x, y, r, c) => { ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fillStyle = c; ctx.fill(); };

const letters = (x, y, r, g, name) => { disc(x, y, r, C.coast[g]); Geo.plainFont(ctx, r*.8, 750); ctx.fillStyle = C.bg; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(r < 11 ? initials(name)[0] : initials(name), x, y+r*.05); };      // nobody's picture: initials

function graticule(t) {                                           // faint map grid: it moves with the sea, so panning and flying read as travel
  px(); ctx.strokeStyle = C.ink; ctx.lineWidth = 1; const e = Math.log2(170/t.k), step = 2**Math.floor(e), f = e-Math.floor(e);
  for (const [s, a] of [[step, .05*(1-f)], [step*2, .05]]) { ctx.globalAlpha = a; ctx.beginPath(); for (let x = t.x%(s*t.k); x < W; x += s*t.k) { ctx.moveTo(x, 0); ctx.lineTo(x, H); } for (let y = t.y%(s*t.k); y < H; y += s*t.k) { ctx.moveTo(0, y); ctx.lineTo(W, y); } ctx.stroke(); }
}
function island(w, t, a, only) {                                  // t: transform of the show's own coordinates
  const L = w.land; local(t.x, t.y, t.k); ctx.lineJoin = 'round'; ctx.strokeStyle = C.shallow;
  for (const [lw, o] of [[84, .16], [52, .26], [24, .45]]) { ctx.globalAlpha = a*o; ctx.lineWidth = lw; ctx.stroke(L.all); }
  ctx.globalAlpha = a; L.regions.forEach((r, g) => { ctx.fillStyle = only != null && only !== g ? mix(C.l[g], C.sea, .62) : C.l[g]; ctx.fill(r); });
  if (t.k > .3) { ctx.save(); ctx.clip(L.all); ctx.globalAlpha = a*.16*clamp((t.k-.3)*5, 0, 1); ctx.lineWidth = 1.5/Math.max(t.k, .6); ctx.strokeStyle = C.ink; ctx.stroke(L.borders); ctx.restore(); }
  L.regions.forEach((r, g) => { ctx.globalAlpha = a*(only != null && only !== g ? .35 : 1); ctx.lineWidth = Math.max(2.4, 1.1/t.k); ctx.strokeStyle = C.coast[g]; ctx.stroke(r); });
}
function countryNames(w, t, a, only) {
  px(); ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; const used = [];
  for (const l of w.geo.labels) {
    const f = l.f*t.k, size = f < 9 ? 0 : Math.min(f, l.f*fitKof(w)*1.7); if (!size) continue; const x = t.applyX(l.x), y = t.applyY(l.y);
    ctx.globalAlpha = a*clamp((f-9)/4, 0, 1)*(only != null && only !== l.g ? .35 : 1); Geo.groupFont(ctx, size); ctx.lineJoin = 'round'; ctx.lineWidth = size*.22; ctx.strokeStyle = C.l[l.g]; ctx.fillStyle = C.name;
    l.lines.forEach((s, i) => { const yy = y+(i-(l.lines.length-1)/2)*size*1.04; ctx.strokeText(s, x, yy); ctx.fillText(s, x, yy); }); const hw = l.w*size/l.f/2, hh = l.h*size/l.f/2; used.push([x-hw, y-hh, x+hw, y+hh]);
  }
  return used;
}
const fitKof = w => showFit(w).k;

// A small island is drawn once and kept as a picture, so a hundred of them pan smoothly.
function stamp(w) {
  const g = w.geo, d = Math.min(devicePixelRatio || 1, 2), k = w.s*1.5*d, c = h('canvas', { width: Math.ceil((g.x1-g.x0)*k), height: Math.ceil((g.y1-g.y0)*k) }), x = c.getContext('2d'), L = w.land;
  x.setTransform(k, 0, 0, k, -g.x0*k, -g.y0*k); x.lineJoin = 'round'; x.strokeStyle = C.shallow; for (const [lw, o] of [[84, .16], [52, .26], [24, .45]]) { x.globalAlpha = o; x.lineWidth = lw; x.stroke(L.all); } x.globalAlpha = 1;
  L.regions.forEach((r, i) => { x.fillStyle = C.l[i]; x.fill(r); }); x.lineWidth = 1.1*d/k; L.regions.forEach((r, i) => { x.strokeStyle = C.coast[i]; x.stroke(r); });
  x.globalAlpha = .8; g.P.forEach((p, i) => { if (!i) return; x.beginPath(); x.arc(p.x, p.y, Math.max(p.q*.6, 1.1*d/k), 0, 7); x.fillStyle = C.small[p.g]; x.fill(); }); return w.pic = c;
}
function wrap(text, room) {                                       // as few lines as fit, at most three, all about the same length
  const words = text.split(' '), w = s => ctx.measureText(s).width, cut = at => [0, ...at].map((a, i) => words.slice(a, at[i]).join(' ')), worst = l => d3.max(l, w), n = words.length; let l = [text];
  if (n > 1 && w(text) > room) l = d3.least(d3.range(1, n).map(i => cut([i])), worst); if (n > 2 && worst(l) > room) l = d3.least(d3.range(1, n-1).flatMap(i => d3.range(i+1, n).map(j => cut([i, j]))), worst); return l;
}
const tight = f => { ctx.font = `750 ${f}px Archivo, sans-serif`; if ('fontStretch' in ctx) ctx.fontStretch = 'condensed'; };
function paintWorld() {
  const t = T, dive = cur?.geo ? clamp((t.k*cur.s/fitKof(cur)-.35)/.5, 0, 1) : 0;      // others fade as we close in on one
  px(); ctx.textBaseline = 'alphabetic'; ctx.textAlign = 'left'; ctx.fillStyle = C.ink;
  for (const s of seas) if (s.kind) { const f = clamp((box.w < 560 ? 17 : 25)*t.k**.4, 14, 40); Geo.groupFont(ctx, f); ctx.globalAlpha = 1-dive; ctx.fillText(s.kind, t.applyX(s.x+6), t.applyY(s.y+s.head)-(s.head*t.k-f*.72)/2); }
  const usual = d3.median(world, w => w.cell.w)*t.k, narrow = usual < 128;         // one style of name for all of them, and all appear together
  const need = world.some(w => w.cell.title <= 4) ? 74 : 58, named = clamp((d3.min(world, w => w.cell.w)*t.k*.97-need)/8+1, 0, 1);
  world.forEach((w, wi) => {
    if (!w.land || !inView(w)) return; const s = toShow(t, w), x0 = s.applyX(w.geo.x0), x1 = s.applyX(w.geo.x1), y0 = s.applyY(w.geo.y0), y1 = s.applyY(w.geo.y1), a = w === cur ? 1 : 1-dive; if (a <= 0) return;
    const small = t.k < 1.9 && w !== cur; if (small) { px(); ctx.globalAlpha = a; ctx.drawImage(w.pic || stamp(w), x0, y0, x1-x0, y1-y0); } else island(w, s, a);
    if (over === w && !timer) { local(s.x, s.y, s.k); ctx.globalAlpha = .9; ctx.lineWidth = 3.5/s.k; ctx.strokeStyle = C.name; ctx.lineJoin = 'round'; ctx.stroke(w.land.all); }
    px(); const P = w.geo.P, r1 = P[1] ? P[1].q*s.k : 0; if (r1 > 6) crew(w);
    if (!small) P.forEach((p, i) => { const r = p.q*s.k; if (i && !(w.top[i] && r > 7) && r > 1.1) { ctx.globalAlpha = a*.8; disc(s.applyX(p.x), s.applyY(p.y), clamp(r*.6, 1.2, 6), C.small[p.g]); } });
    for (let i = 4; i >= 0; i--) { const f = w.top[i] || (i ? null : leads[wi]), p = P[i]; if (!f && (i || w.m[0][4]) || i && p.q*s.k <= 7) continue; const x = s.applyX(p.x), y = s.applyY(p.y), r = i ? p.q*s.k : Math.max(p.q*s.k, clamp(w.cell.w*t.k*.13, 7, 13)); ctx.globalAlpha = a; disc(x, y, r+Math.max(1.5, r*.09), C.halo[p.g]); if (f) ctx.drawImage(f, x-r, y-r, 2*r, 2*r); else letters(x, y, r, p.g, w.who[0]); }
    if (!small) countryNames(w, s, a);
    const ta = a*named*(1-clamp((s.k/fitKof(w)-.42)/.25, 0, 1)), room = w.cell.w*t.k*.97; if (ta <= 0) return;
    const type = narrow ? tight : f => Geo.groupFont(ctx, f); let f = narrow ? clamp(usual*.15, 14, 16) : clamp(usual*.115, 14, 20); type(f); const lines = wrap(w.title, room), wide = d3.max(lines, l => ctx.measureText(l).width); if (wide > room) { f *= room/wide; if (f < 10) return; type(f); }
    ctx.globalAlpha = ta; ctx.textBaseline = 'top'; ctx.textAlign = 'center'; ctx.lineJoin = 'round'; ctx.lineWidth = f*.26; ctx.strokeStyle = C.sea; ctx.fillStyle = C.ink;
    const tx = t.applyX(w.cell.x+w.cell.w/2), ty = Math.min(y1-20*s.k, t.applyY(w.cell.y+w.cell.h)-lines.length*f*1.04); lines.forEach((l, i) => { ctx.strokeText(l, tx, ty+i*f*1.02); ctx.fillText(l, tx, ty+i*f*1.02); });
  });
}

function paintShow() {
  const foc = sel ?? hover, tied = foc == null ? null : new Map(adj[foc].map(a => [a.o, a.l])), inOrbit = scene === 'orbit'; ctx.imageSmoothingQuality = 'high';
  const on = n => foc != null ? n.i === foc || n.i === hover || tied.has(n.i) : grp == null || n.g === grp;
  let used = []; if (landA > 0) { island(cur, T, landA, grp); if (foc == null || !inOrbit) used = countryNames(cur, T, landA*(foc != null ? .35 : 1), grp); }
  if (ringA > 0 && rings) {
    local(T.x, T.y, T.k); ctx.lineCap = 'butt'; ctx.globalAlpha = ringA*.22; for (const r of [...rings.r].reverse()) disc(0, 0, r, C.shallow);
    for (const s of rings.arcs) { ctx.globalAlpha = ringA*.9; ctx.lineWidth = 9; ctx.strokeStyle = C.g[s.g]; ctx.beginPath(); ctx.arc(0, 0, rings.rim+24, s.a0, s.a1); ctx.stroke(); }
    if (box.w > 560) { px(); ctx.textBaseline = 'middle'; ctx.textAlign = 'center'; Geo.groupFont(ctx, 15); for (const s of rings.arcs) { const a = (s.a0+s.a1)/2, c = Math.cos(a), v = Math.sin(a), w = ctx.measureText(D.groups[s.g]).width/2, d = (rings.rim+30)*T.k+8+w*Math.abs(c)+9*Math.abs(v), x = T.x+c*d, y = T.y+v*d; if (x-w < box.x-10 || x+w > W-6) continue; ctx.globalAlpha = ringA; ctx.fillStyle = C.ink; ctx.fillText(D.groups[s.g], x, y); used.push([x-w, y-9, x+w, y+9]); } }
  }
  if (foc != null) { local(T.x, T.y, T.k); ctx.lineCap = 'round'; for (const { o, l } of adj[foc]) { const a = N[foc], b = N[o], dx = b.x-a.x, dy = b.y-a.y; ctx.globalAlpha = (inOrbit ? ringA : .95)*(inOrbit && hover != null && hover !== foc && hover !== o ? .15 : .4+.6*l.s); ctx.strokeStyle = inOrbit ? C.g[b.g] : C.name; ctx.lineWidth = (1.5+l.s*9)*(inOrbit ? 1 : .55/T.k); ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.quadraticCurveTo((a.x+b.x)/2-dy*.12, (a.y+b.y)/2+dx*.12, b.x, b.y); ctx.stroke(); } }
  px(); const at = N.map(n => [T.applyX(n.x), T.applyY(n.y), radius(n)]), big = n => at[n.i][2] >= 6, named = n => at[n.i][2] >= 10.5;
  for (let i = N.length-1; i >= 0; i--) {
    const n = N[i], [x, y, r] = at[i], lit = on(n), a = lit ? 1 : inOrbit ? .8 : .28; if (x < -80 || y < -80 || x > W+80 || y > H+80) continue;
    if (!big(n)) { ctx.globalAlpha = a; disc(x, y, clamp(r*.62, 3, 6)*(n.i === hover ? 1.5 : 1), inOrbit ? C.g[n.g] : C.small[n.g]); continue; }
    const b = Math.max(1.5, r*.085); ctx.globalAlpha = a*faceA; disc(x, y, r+b, i === sel ? C.name : landA > .5 ? C.halo[n.g] : C.g[n.g]);
    if (faces[i]) ctx.drawImage(faces[i], x-r, y-r, 2*r, 2*r); else letters(x, y, r, n.g, n.n);
    if (i === hover) { ctx.lineWidth = 3; ctx.strokeStyle = C.name; ctx.beginPath(); ctx.arc(x, y, r+b+1.5, 0, 7); ctx.stroke(); }
  }
  if (ping) { const [x, y, r] = at[ping.i]; ctx.lineWidth = 3; ctx.strokeStyle = C.name; for (const s of [0, .5]) { const v = (ping.t*2+s)%1; ctx.globalAlpha = (1-v)*(1-ping.t); ctx.beginPath(); ctx.arc(x, y, r+6+v*46, 0, 7); ctx.stroke(); } }
  // names: most prominent first, never on top of each other or on a bigger face
  ctx.textAlign = 'center'; ctx.textBaseline = 'top'; ctx.lineJoin = 'round';
  for (const n of foc == null ? N : [N[foc], ...adj[foc].map(a => N[a.o])]) {
    const [x, y, r] = at[n.i]; if (!on(n) || !named(n) && n.i !== foc || x < -60 || y < -60 || x > W+60 || y > H+60) continue;
    const f = clamp(9.5+r*.2, 13, 18), text = n.i === sel || r > 60 ? n.n : n.k; Geo.plainFont(ctx, f, r > 24 ? 750 : 650); const w = ctx.measureText(text).width/2;
    const clear = least => b => !used.some(u => b[0] < u[2] && b[2] > u[0] && b[1] < u[3] && b[3] > u[1]) && !at.some(([cx, cy, cr], j) => j !== n.i && cr >= least && big(N[j]) && Math.hypot(Math.max(b[0]-cx, 0, cx-b[2]), Math.max(b[1]-cy, 0, cy-b[3])) < cr-(j > n.i ? 5 : 1));
    // below, above, beside; someone who matters gets it across the bottom of their own face rather than nowhere
    const at2 = (cx, t) => [cx-w-2, t, cx+w+2, t+f+1], out = [at2(x, y+r+4), at2(x, y-r-f-6), at2(x+r+w+7, y-f/2), at2(x-r-w-7, y-f/2)], own = [at2(x, y+r-f*.75), at2(x, y+r*.35), at2(x, y-r-f*.3)], seen = b => b[0] > 1 && b[2] < W-1;
    const look = (l, least) => l.find(b => seen(b) && clear(least)(b)), b = n.i === foc ? out[0] : look(out, 0) || (r > 14 ? look(own.slice(0, 1), 0) || look(out, 10.5) || look(own, 0) || look(own, 10.5) : null); if (!b) continue;
    used.push(b); ctx.globalAlpha = faceA; ctx.lineWidth = f*.26; ctx.strokeStyle = landA > .5 ? C.l[n.g] : C.sea; const cx = (b[0]+b[2])/2; ctx.strokeText(text, cx, b[1]); ctx.fillStyle = C.name; ctx.fillText(text, cx, b[1]);
  }
}
function paint() {
  if (!W || !world[0]?.cell) return; px(); ctx.globalAlpha = 1; ctx.fillStyle = C.sea; ctx.fillRect(0, 0, W, H);
  graticule(scene === 'world' || !cur?.s ? T : toWorld(T, cur)); if (scene === 'world') paintWorld(); else if (N.length) paintShow(); ctx.globalAlpha = 1;
}

// ---------- side panel ----------
const initials = n => (n.replace(/^(The|Mr\.?|Mrs\.?|Dr\.?) /, '').replace(/["“”]/g, '').match(/(?<!\S)[^a-z\s]\S*/g) || [n]).slice(0, 2).map(w => w[0]).join('');
const pos = (i, n) => n > 1 ? i/(n-1)*100 : 0;
const face = i => { const n = N[i]; return h('span', { className: 'face', attr: { 'aria-hidden': true }, css: { '--c': `var(--g${n.g})`, ...(n.img ? { 'background-image': `url("data/${D.slug}.webp")`, 'background-size': `1000% ${D.rows*100}%`, 'background-position': `${pos(i%10, 10)}% ${pos(i/10|0, D.rows)}%` } : {}) } }, n.img ? null : initials(n.n)); };
const smallFace = (w, i) => !w.m[i][4] ? h('span', { className: 'face', attr: { 'aria-hidden': true }, css: { '--c': `var(--g${w.m[i][3]})` } }, initials(w.who[i])) : h('span', { className: 'face', attr: { 'aria-hidden': true }, css: { '--c': `var(--g${w.m[i][3]})`, 'background-image': `url("data/${w.slug}.s.webp")`, 'background-size': '500% 100%', 'background-position': `${pos(i, 5)}% 0` } });
// Hovering a row previews it on the map, but only once the mouse really moves: a new panel sliding in under a resting mouse is not a hover.
let mouse = [0, 0], moved = false; addEventListener('pointermove', e => { moved = e.clientX !== mouse[0] || e.clientY !== mouse[1]; mouse = [e.clientX, e.clientY]; }, true);
const preview = (b, on, off) => { b.onpointermove = () => { if (moved) on(); }; b.onfocus = () => { if (b.matches(':focus-visible')) on(); }; b.onpointerleave = b.onblur = off; return b; };
const row = (lead, name, note, end, act, watch) => { const b = h('button', { className: 'row', onclick: act }, lead, h('span', {}, name, note && (note.nodeType ? note : h('small', { textContent: note }))), end && h('em', { textContent: end })); return watch == null ? b : preview(b, () => { if (hover !== watch) { hover = watch; draw(); } }, () => { if (hover === watch) { hover = null; draw(); } }); };
const scenes = () => D.source === 'scenes', together = e => scenes() ? `Share scenes in ${plural(e, 'episode')}` : `Both named or credited in ${plural(e, 'episode')}`;
const presence = n => scenes() ? plural(n.e, 'episode') : `Named or credited in ${plural(n.e, 'episode')}`;
const link = (href, textContent) => h('a', { href, textContent });

const credits = (text, part = '') => link((ROOT ? 'credits' : 'credits.html')+part, text);
function share() {                                                // only where an address can be passed on
  if (!ROOT) return null; const url = location.origin+address(D.slug, sel != null ? N[sel].id : ''), title = sel != null ? `${N[sel].n} in ${D.title}` : `${D.title}, the character map`, phone = navigator.share && matchMedia('(pointer: coarse)').matches;
  const b = h('button', { className: 'tag share', textContent: phone ? 'Share' : 'Copy link', attr: { 'aria-live': 'polite' }, onclick: async () => {
    if (phone) return navigator.share({ title, url }).catch(() => { });
    try { await navigator.clipboard.writeText(url); b.textContent = 'Link copied'; } catch { b.textContent = 'Copy it from the address bar'; } setTimeout(() => { b.textContent = 'Copy link'; }, 2200);
  } }); return b;
}

const fill = (...kids) => body.replaceChildren(...kids.filter(k => k != null));
function panel() {
  body.scrollTop = 0; if (scene === 'world') return panelWorld(); if (sel != null) return panelPerson(N[sel]); if (grp != null) return panelGroup(grp);
  const seen = new Set(), duos = D.links.filter(([a, b, , e]) => e >= 5 && !seen.has(a) && !seen.has(b) && (seen.add(a), seen.add(b))).slice(0, 5);
  fill(h('h2', { textContent: D.title }), h('p', { textContent: `${N.length} characters, ${plural(D.episodes, 'episode')}. The more ${scenes() ? 'scenes people share' : 'the plots put people together'}, the closer they live. Pick anyone.` }), share(),
    h('h3', { textContent: 'Tightest pairs' }), ...duos.map(([a, b, , e]) => row(h('span', { className: 'stack' }, face(a), face(b)), `${N[a].k} & ${N[b].k}`, together(e), null, () => person(a), a)),
    h('h3', { textContent: 'Groups' }), ...D.groups.map((g, i) => { const m = N.filter(n => n.g === i); return row(h('span', { className: 'dot', css: { '--c': `var(--g${i})` } }), g, m.slice(0, 3).map(n => n.k).join(', '), String(m.length), () => group(i)); }),
    h('details', { css: { 'margin-top': '22px' } }, h('summary', { textContent: 'All characters' }), ...N.map(n => row(face(n.i), n.n, presence(n), null, () => person(n.i), n.i))),
    h('details', {}, h('summary', { textContent: 'How this is worked out' }),
      h('p', { textContent: `Built from ${scenes() ? 'scene-by-scene records' : `the plots of ${plural(D.episodes, 'episode')} on ${D.pages.length ? 'Wikipedia and TVmaze' : 'TVmaze'}, plus who guest stars in each`}. Two people gain points whenever they ${scenes() ? 'share a scene' : 'are named together'}, measured against how much each is around in general, so a lead is not automatically close to everyone.` }),
      scenes() ? null : h('p', { textContent: '“Named or credited” counts the episodes whose plot names someone, or that credit them as a guest. Two people can both be in an episode without being together in it.' }),
      h('p', { textContent: 'Colours come from finding clusters in those ties, nudged by shared families, houses or teams.' }),
      h('p', { textContent: `A flat map can never fit every tie. Here, ${Math.round(D.fit*100)}% of characters have the person they are closest to among their six nearest neighbours. Open someone for the exact order.` }),
      D.check && h('p', { textContent: `This show has real scene records, so the plot method was tested against them: for ${Math.round(D.check.top3*100)}% of characters, the closest person according to the plots is in their true top three (by chance: ${Math.round(D.check.chance*100)}%).` }),
      h('p', {}, scenes() ? ['Scenes: ', link(D.scenes, 'scene records'), '. '] : D.pages.length ? ['Plots: Wikipedia (', link('https://creativecommons.org/licenses/by-sa/4.0/', 'CC BY-SA'), '), ', ...D.pages.slice(0, 40).flatMap((t, i) => [i ? ', ' : '', link('https://en.wikipedia.org/wiki/'+encodeURIComponent(t.replace(/ /g, '_')), t)]), '. '] : null, `Episodes, ${scenes() ? '' : 'plot summaries, '}credits and pictures: `, link(D.tvmaze, 'TVmaze'), ' (CC BY-SA)', D.kind === 'Anime' ? [' and ', link('https://anilist.co', 'AniList')] : null, ...(D.photos?.length ? ['. Free photos, cropped: ', ...D.photos.flatMap(([n, , by, licence, page], i) => [i ? ', ' : '', link(page, n), ` by ${by} (${licence})`])] : []), '. Pictures belong to their owners. ', credits('All credits, and how to have something removed', '#ask'))));
}
function panelWorld() {
  const item = w => preview(row(h('span', { className: 'stack' }, (w.m.slice(0, 5).some(m => m[4]) ? [0, 1, 2, 3, 4].filter(i => w.m[i]?.[4]) : [0, 1, 2]).slice(0, 3).map(i => smallFace(w, i))), w.title, plural(w.episodes, 'episode'), null, () => openShow(w.slug)), () => { if (over !== w) { over = w; draw(); } }, () => { over = null; draw(); });
  const named = seas.filter(s => s.kind).sort((a, b) => SEAS.indexOf(a.kind)-SEAS.indexOf(b.kind)), head = {};
  fill(h('h2', { textContent: lost ? 'No map at that address' : 'Every show is an island' }), h('p', { textContent: `${plural(world.length, 'show')}. Open one to see who shares the story with whom, or search for a character you like.` }),
    named.length ? h('div', { className: 'seas' }, named.map(s => h('button', { onclick: () => { const top = head[s.kind].offsetTop-body.offsetTop; toSea(s); if (box.w > 560) body.scrollTo({ top, behavior: still ? 'auto' : 'smooth' }); } }, s.kind, h('small', { textContent: s.n })))) : null,
    ...(named.length ? named.flatMap(s => [head[s.kind] = h('h3', { textContent: s.kind }), h('div', { className: 'shows' }, world.filter(w => w.kind === s.kind).map(item))]) : [h('div', { className: 'shows' }, world.map(item))]),
    h('p', { css: { 'margin-top': '22px' } }, credits('Credits, and how to have something removed')));
}
function panelGroup(g) {
  const m = N.filter(n => n.g === g); fill(h('h2', { textContent: D.groups[g] }), h('p', { textContent: `${plural(m.length, 'character')} in ${D.title} who mostly share the story.` }), ...m.map(n => row(face(n.i), n.n, presence(n), null, () => person(n.i), n.i)));
}
function panelPerson(n) {
  const a = adj[n.i].slice(0, 9), mx = a[0].l.s, sm = Math.max(...n.s), best = a[0].l.best;
  fill(h('div', { className: 'head' }, face(n.i), h('div', {}, h('h2', { textContent: n.n }), h('p', { textContent: `${presence(n)}${n.img === 2 ? '. Photo shows the actor.' : n.img === 3 ? '. Photo shows the real person.' : ''}` }), h('div', { className: 'tags' }, h('button', { className: 'tag', onclick: async () => { const g = n.g; await backToMap(); if (sel == null && scene === 'map') group(g); } }, h('span', { className: 'dot', css: { '--c': `var(--g${n.g})` } }), D.groups[n.g]), share()))),
    h('h3', { textContent: 'Closest to' }), ...a.map(({ o, l }) => row(face(o), N[o].n, h('span', {}, h('small', { textContent: together(l.e) }), h('div', { className: 'bar', css: { width: Math.max(4, l.s/mx*100)+'%', background: `var(--g${N[o].g})` } })), null, () => person(o), o)),
    best.length ? h('h3', { textContent: `Most time with ${N[a[0].o].k}` }) : null, ...best.map(t => h('p', { textContent: t, css: { margin: '0 0 4px' } })),
    h('h3', { textContent: D.span[0].startsWith('S') ? 'Episodes per season' : 'Episodes per year' }), h('div', { className: 'seasons', css: { '--c': `var(--g${n.g})` } }, n.s.map(v => h('i', { css: { height: (sm ? v/sm*100 : 0)+'%' }, title: plural(v, 'episode') }))), h('div', { className: 'ends' }, h('span', { textContent: D.span[0] }), h('span', { textContent: D.span[1] })));
}
function chrome() {                                               // the one Back button always says where it goes
  const b = $('#back'), to = sel != null ? `${D.title} map` : grp != null ? `Whole ${D.title} map` : scene !== 'world' ? 'All shows' : null;
  b.hidden = !to; b.replaceChildren(h('i', { textContent: '←', attr: { 'aria-hidden': true } }), h('span', { textContent: to || '' })); $('#tip').hidden = true; document.title = sel != null ? `${N[sel].n} in ${D.title} · Cast Atlas` : scene === 'world' && !cur ? 'Cast Atlas' : `${(cur || D).title} character map · Cast Atlas`;
}

// phone: the panel is a sheet you can tap or drag open
const grip = $('#grip'); let dragY = null;
function sheet(open) { side.classList.toggle('open', open); side.style.height = ''; grip.setAttribute('aria-expanded', open); if (!open) body.scrollTop = 0; }
grip.addEventListener('pointerdown', e => { dragY = { y: e.clientY, h: side.offsetHeight, moved: false }; grip.setPointerCapture(e.pointerId); side.classList.add('drag'); });
grip.addEventListener('pointermove', e => { if (!dragY) return; const d = dragY.y-e.clientY; if (Math.abs(d) > 5) dragY.moved = true; side.style.height = clamp(dragY.h+d, 120, innerHeight*.8)+'px'; });
const drop = e => { if (!dragY) return; const d = dragY.y-e.clientY, was = side.classList.contains('open'); side.classList.remove('drag'); sheet(dragY.moved ? (was ? d > -60 : d > 40) : !was); dragY = null; };
grip.addEventListener('pointerup', drop); grip.addEventListener('pointercancel', drop); grip.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); sheet(!side.classList.contains('open')); } });

// ---------- pointer ----------
const spot = e => { const x = e.clientX, y = e.clientY; if (scene === 'world') { const [wx, wy] = T.invert([x, y]), hit = c => wx > c.x && wx < c.x+c.w && wy > c.y && wy < c.y+c.h, w = world.find(w => w.land && hit(w.cell)); if (w) return { w }; const z = seas.find(s => s.kind && hit({ ...s, h: s.head })); return z ? { z } : {}; }
  let i = null, d0 = 1e9; for (const n of N) { const d = Math.hypot(T.applyX(n.x)-x, T.applyY(n.y)-y), r = Math.max(radius(n)+4, e.pointerType === 'touch' ? 16 : 11); if (d < r && d/r < d0) { d0 = d/r; i = n.i; } } if (i != null) return { i };
  if (scene === 'map') { ctx.setTransform(1, 0, 0, 1, 0, 0); const g = cur.land.regions.findIndex(r => ctx.isPointInPath(r, T.invertX(x), T.invertY(y))); if (g >= 0) return { g }; } return {}; };
cv.addEventListener('pointermove', e => {
  if (e.pointerType === 'touch' || e.buttons || timer || !world.length) return; const s = spot(e), tip = $('#tip'); cv.classList.toggle('on', s.w != null || s.z != null || s.i != null || s.g != null && s.g !== grp);
  if (s.w !== over || (s.i ?? null) !== hover) { over = s.w || null; hover = s.i ?? null; draw(); } tip.hidden = s.i == null; if (s.i == null) return;
  const i = s.i, tie = sel == null ? null : adj[sel].find(a => a.o === i); tip.replaceChildren(h('b', { textContent: N[i].n }), sel == null ? `Closest to ${N[adj[i][0].o].n}` : i === sel ? presence(N[i]) : tie ? `With ${N[sel].k}: ${together(tie.l.e).toLowerCase()}` : `No close tie to ${N[sel].k}`);
  tip.style.left = Math.min(e.clientX+16, W-tip.offsetWidth-8)+'px'; tip.style.top = Math.min(e.clientY+18, H-tip.offsetHeight-8)+'px'; });
cv.addEventListener('pointerleave', () => { hover = over = null; $('#tip').hidden = true; draw(); });
cv.addEventListener('click', e => { if (timer && !ping) return; const s = spot(e); if (s.w) openShow(s.w.slug); else if (s.z) toSea(s.z); else if (s.i != null) person(s.i); else if (s.g != null && s.g !== grp) group(s.g); else if (grp != null) group(null); else sheet(false); });

const zoom = d3.zoom().filter(e => (!timer || !!ping) && (!e.ctrlKey || e.type === 'wheel') && !e.button).on('zoom', e => { T = e.transform; if (e.sourceEvent) $('#tip').hidden = true; draw(); })
  .on('end', e => {                                               // zooming far enough in or out changes level, like any map
    if (!e.sourceEvent || timer) return; if (scene === 'map' && T.k < fitK*.5) return goWorld();
    if (scene === 'world') {                                      // the show nearest the pointer, so nobody gets lost at sea
      const s = e.sourceEvent, far = w => { const t = toShow(T, w), x = s.clientX ?? W/2, y = s.clientY ?? H/2; return Math.hypot(Math.max(t.applyX(w.geo.x0)-x, 0, x-t.applyX(w.geo.x1)), Math.max(t.applyY(w.geo.y0)-y, 0, y-t.applyY(w.geo.y1))); };
      const w = d3.least(world.filter(w => w.land), far); if (w && T.k*w.s > fitKof(w)*.6) openShow(w.slug); else fillWorld();
    }
  });
const nudge = f => { if (!timer || ping) d3.select(cv).transition().duration(still ? 0 : 220).call(zoom.scaleBy, f, [box.x+box.w/2, box.y+box.h/2]).on('end', () => { if (scene === 'world') fillWorld(); }); };
$('#zin').onclick = () => nudge(1.6); $('#zout').onclick = () => nudge(1/1.6); $('#back').onclick = up;
$('#zfit').onclick = () => scene === 'world' ? fly(d3.zoomIdentity, 450) : sel != null ? fly(Geo.fit(orbit(sel), box), 450) : fly(showFit(cur), 450);

// ---------- one search for everything ----------
const find = $('#find'), hits = $('#hits'); let items = [], at = 0;
const fold = s => s.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();      // bjorn finds Björn
const score = (s, q) => { const i = s.indexOf(q); return i < 0 ? 0 : i === 0 ? 3 : /[^a-z0-9]/.test(s[i-1]) ? 2 : 1; };
function look() {
  const q = fold(find.value.trim()), here = scene === 'world' ? null : D?.slug, sets = [];
  const shows = world.filter(w => !q || score(fold(w.title), q)).map(w => ({ label: w.title, note: plural(w.episodes, 'episode'), go: () => openShow(w.slug) }));
  const people = w => (w.keys ??= w.who.map((n, i) => [fold(n), fold(w.aka?.[i] || '')])).map(([n, k], i) => { const s = score(n, q), z = k && score(k, q); return { s: Math.max(s, z), i, n: z > s ? `${w.aka[i]} (${w.who[i]})` : w.who[i] }; }).filter(p => p.s).sort((a, b) => b.s-a.s || a.i-b.i);
  if (q && here) sets.push([`In ${D.title}`, people(cur).slice(0, 8).map(p => ({ label: p.n, note: D.groups[N[p.i].g], go: () => person(p.i) }))]);
  sets.push(['Shows', shows.slice(0, q ? 6 : 99)]);
  if (q) sets.push([here ? 'In other shows' : 'Characters', world.filter(w => w.slug !== here).flatMap(w => people(w).map(p => ({ ...p, w }))).sort((a, b) => b.s-a.s || a.i-b.i).slice(0, 12).map(p => ({ label: p.n, note: p.w.title, go: () => openShow(p.w.slug, p.w.ids[p.i]) }))]);
  items = sets.flatMap(s => s[1]); at = 0; let k = 0;
  hits.replaceChildren(...sets.filter(s => s[1].length).flatMap(([t, l]) => [h('b', { textContent: t }), ...l.map(it => { const i = k++; return h('div', { id: 'hit'+i, attr: { role: 'option', 'aria-selected': i === 0 }, onpointerdown: e => e.preventDefault(), onclick: () => choose(i) }, it.label, h('small', { textContent: it.note })); })]));
  if (!items.length) hits.append(h('div', { className: 'none' }, `Nothing called "${find.value.trim()}" in the atlas yet.`, server ? [h('br'), h('button', { textContent: `Build a map of "${find.value.trim()}"`, onpointerdown: e => e.preventDefault(), onclick: () => { const q = find.value.trim(); shut(); build(q); } })] : null));
  hits.hidden = false; hits.scrollTop = 0; find.setAttribute('aria-expanded', true); mark(0);
}
const mark = i => { at = i; hits.querySelectorAll('[role=option]').forEach((o, j) => { o.setAttribute('aria-selected', j === i); if (j === i && i) o.scrollIntoView({ block: 'nearest' }); }); if (items.length) find.setAttribute('aria-activedescendant', 'hit'+i); else find.removeAttribute('aria-activedescendant'); };
function shut() { hits.hidden = true; find.setAttribute('aria-expanded', false); find.removeAttribute('aria-activedescendant'); find.value = ''; find.blur(); }
const choose = i => { const it = items[i]; shut(); it?.go(); };
find.addEventListener('focus', look); find.addEventListener('input', look); find.addEventListener('blur', () => { hits.hidden = true; find.setAttribute('aria-expanded', false); });
find.addEventListener('keydown', e => { if (e.key === 'Escape') { e.stopPropagation(); shut(); } else if (e.key === 'Enter') { if (items.length && !hits.hidden) choose(at); } else if (/^Arrow(Up|Down)$/.test(e.key) && items.length) { e.preventDefault(); mark((at+(e.key === 'ArrowDown' ? 1 : -1)+items.length)%items.length); } });
addEventListener('keydown', e => { if (e.target === find) return; if (e.key === 'Escape') up(); else if (e.key === '/' && !e.metaKey && !e.ctrlKey) { e.preventDefault(); find.focus(); } });

async function build(q) {                                         // only where the builder runs (python3 serve.py)
  const say = l => body.replaceChildren(h('h2', { textContent: `Building ${q}` }), h('p', { textContent: 'Reading every episode plot. Wikipedia is asked gently, so this can take a few minutes.' }), ...l.map(x => h('p', { textContent: x, css: { margin: '0 0 4px' } }))); say([]); sheet(true);
  const r = await fetch('api/build', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Cast-Atlas': '1' }, body: JSON.stringify({ show: q }) }); if (!r.ok) return say(['The build could not start. Two builds may already be running.']); const { id } = await r.json();
  const t = setInterval(async () => { const s = await (await fetch('api/build?id='+id)).json(); say(s.log); if (!s.done) return; clearInterval(t); if (!s.slug) return; kept.delete(s.slug); await goWorld(true); await loadIndex(); placeWorld(); openShow(s.slug); }, 1000);
}

// ---------- start ----------
function measure() {
  const r = CARD || cv.getBoundingClientRect(), d = devicePixelRatio || 1; W = r.width; H = r.height; cv.width = W*d; cv.height = H*d;
  box = CARD ? CARD.box : W <= 820 ? { x: 8, y: 66, w: W-16, h: H-66-168-6 } : { x: 392, y: 16, w: W-392-74, h: H-32 };
}
let later; function resized() {
  const w0 = box.w, h0 = box.h; measure(); if (!world.length) return; draw(); clearTimeout(later);
  if (Math.abs(box.w-w0) < 2 && Math.abs(box.h-h0) < 2) return;
  later = setTimeout(() => { stop(); ping = null; faceA = 1; landA = scene === 'orbit' ? 0 : 1; ringA = 1-landA; placeWorld(); fillWorld(); if (scene === 'world') { limits(); if (!cur) setT(d3.zoomIdentity); else route(true); return; }
    shape(cur); const t = showFit(cur); if (sel != null) { const o = orbit(sel); rings = o.rings; N.forEach((n, i) => Object.assign(n, spotOf(o.P[i]))); const z = Geo.fit(o, box); fitK = z.k; setT(z); } else { grp = null; N.forEach((n, i) => Object.assign(n, spotOf(cur.geo.P[i]))); fitK = t.k; setT(t); chrome(); panel(); } limits(); }, 140);
}
d3.select(cv).call(zoom).on('dblclick.zoom', null); const watch = new ResizeObserver(resized); watch.observe(cv);
const retheme = () => { colours(); for (const w of world) w.pic = null; draw(); }; matchMedia('(prefers-color-scheme: dark)').addEventListener('change', retheme); const themes = new MutationObserver(retheme); themes.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
function route(now) {
  const at = [location.hash.slice(1).split('--')]; if (ROOT) at.push(location.pathname.slice(ROOT.length).split('/'));      // old # links work everywhere
  const [s, who] = at.find(([s]) => world.some(w => w.slug === s)) || [], w = world.find(w => w.slug === s); lost = !w && ROOT && location.pathname !== ROOT; if (!w) { if (scene !== 'world' || now || cur) goWorld(now); return; }
  if (now || cur !== w) return openShow(s, who, now); if (scene === 'world') return; const i = who ? N.findIndex(n => n.id === who) : -1; if (i >= 0) person(i); else if (sel != null) backToMap();
}
addEventListener(ROOT ? 'popstate' : 'hashchange', () => route(false));
$('#brand').href = address(); $('#brand').onclick = e => { if (e.metaKey || e.ctrlKey || e.shiftKey) return; e.preventDefault(); goWorld(); };
(async () => {
  colours(); measure(); await Promise.all([loadIndex(), Promise.race([Promise.all([document.fonts.load('850 20px Archivo'), document.fonts.load('650 16px Archivo')]), new Promise(r => setTimeout(r, 1800))]).catch(() => { })]);
  placeWorld(); limits(); if (CARD) return CARD.start({ cv, ctx, C, open: (slug, who) => openShow(slug, who, true), paint, wrap, show: () => D, person: () => N[sel], faces: () => faces,
    home: async () => { while (!leads.length) await new Promise(r => setTimeout(r, 50)); await goWorld(true); measure(); placeWorld(); world.forEach(w => shape(w, false)); paint(); return world.length; } }); route(true); if (!ROOT) fetch('api/ping').then(async r => { server = r.ok && await r.text() === 'cast-atlas'; }).catch(() => { });
})().catch(() => body.replaceChildren(h('p', { textContent: 'The atlas could not be loaded. Check your connection and reload the page.' })));
}
