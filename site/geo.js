// Turns a show's points into a drawn country map: turns it to fit the screen, finds room for names, grows land around people.
// rows: [x, y, prominence 14..54, group] per character, most prominent first.
const Geo = (() => {
  const hash = (x, y) => { const s = Math.sin(x*127.1+y*311.7)*43758.5453; return s-Math.floor(s); };
  const ease = t => t*t*(3-2*t);
  function noise(x, y) {
    const i = Math.floor(x), j = Math.floor(y), u = ease(x-i), v = ease(y-j);
    const a = hash(i, j), b = hash(i+1, j), c = hash(i, j+1), d = hash(i+1, j+1);
    return a+(b-a)*u+(c-a)*v+(a-b-c+d)*u*v;
  }

  const pen = document.createElement('canvas').getContext('2d');
  function groupFont(ctx, px) { ctx.font = `850 ${px}px Archivo, sans-serif`; if ('fontStretch' in ctx) ctx.fontStretch = 'semi-expanded'; }
  function plainFont(ctx, px, weight = 650) { ctx.font = `${weight} ${px}px Archivo, sans-serif`; if ('fontStretch' in ctx) ctx.fontStretch = 'normal'; }

  // Leads get much bigger than small parts, so the map reads at a glance.
  const radius = r => 8+(r-14)*1.22;

  // Push overlapping people apart. Vertical room counts extra, because names sit under faces.
  function relax(P, times) {
    for (let t = 0; t < times; t++) {
      let worst = 0;
      for (let i = 0; i < P.length; i++) for (let j = i+1; j < P.length; j++) {
        const a = P[i], b = P[j], dx = b.x-a.x, dy = (b.y-a.y)*.84, d = Math.hypot(dx, dy) || .01, need = (a.q+b.q)*1.1+15, o = need-d;
        if (o <= 0) continue;
        worst = Math.max(worst, o); const wa = b.q/(a.q+b.q), ux = dx/d*o*.5, uy = dy/d*o*.5;
        a.x -= ux*wa; a.y -= uy*wa; b.x += ux*(1-wa); b.y += uy*(1-wa);
      }
      if (worst < .6) break;
    }
  }

  const rectGap = (l, x, y) => Math.hypot(Math.max(Math.abs(x-l.x)-l.w/2, 0), Math.max(Math.abs(y-l.y)-l.h/2, 0));

  function arrange(rows, names, box) {
    const cx = d3.mean(rows, r => r[0]), cy = d3.mean(rows, r => r[1]), wide = box.w > box.h; let best = null;
    for (let a = 0; a < 180; a += 6) for (const t of [1, 1.08, 1.16]) {
      const c = Math.cos(a*Math.PI/180), s = Math.sin(a*Math.PI/180), sx = wide ? t : 1/t; let x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9;
      const P = rows.map(r => { const u = r[0]-cx, v = r[1]-cy, x = (u*c-v*s)*sx, y = (u*s+v*c)/sx; x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); return { x, y }; });
      const k = Math.min(box.w/(x1-x0+150), box.h/(y1-y0+150))*(1-(t-1)*.35); if (!best || k > best.k) best = { k, P };
    }
    const P = best.P.map((p, i) => ({ ...p, q: radius(rows[i][2]), g: rows[i][3] })), k = best.k; relax(P, 140);

    // names: search around each group for the emptiest spot
    const labels = [];
    names.map((name, g) => ({ name, g, m: P.filter(p => p.g === g) })).sort((a, b) => b.m.length-a.m.length).forEach(({ name, g, m }) => {
      const f = Math.max(14.5/k, Math.min(42, 13+5.6*Math.sqrt(m.length))); groupFont(pen, f);
      const x0 = d3.min(m, p => p.x), x1 = d3.max(m, p => p.x), y0 = d3.min(m, p => p.y), y1 = d3.max(m, p => p.y), mx = d3.mean(m, p => p.x), my = d3.mean(m, p => p.y);
      let lines = [name], w = pen.measureText(name).width; const words = name.split(' ');
      if (words.length > 2 && w > Math.max(170, (x1-x0)*.95)) {       // long names go on two lines
        const cut = d3.minIndex(d3.range(1, words.length), i => Math.abs(words.slice(0, i).join(' ').length-words.slice(i).join(' ').length))+1;
        lines = [words.slice(0, cut).join(' '), words.slice(cut).join(' ')]; w = d3.max(lines, l => pen.measureText(l).width);
      }
      const h = lines.length*f*1.04; let top = null;
      for (let i = 0; i <= 10; i++) for (let j = 0; j <= 20; j++) {
        const l = { x: x0+(x1-x0)*i/10, y: y0-h-16+(y1-y0+2*h+46)*j/20, w: w+10, h }; let c = Math.hypot(l.x-mx, l.y-my)*.12;
        for (const p of P) { const own = p.g === g; c += Math.max(0, p.q+8-rectGap(l, p.x, p.y))*(own ? 5 : 9); if (p.q > 15) c += Math.max(0, 17-rectGap(l, p.x, p.y+p.q+9))*4; if (!own) c += Math.max(0, 60-rectGap(l, p.x, p.y))*1.2; }
        for (const o of labels) c += (Math.max(0, (l.w+o.w)/2+12-Math.abs(l.x-o.x)) && Math.max(0, (l.h+o.h)/2+12-Math.abs(l.y-o.y)))*30;
        c += Math.max(0, d3.min(m, p => rectGap(l, p.x, p.y)-p.q)-14)*2;
        if (!top || c < top.c) top = { ...l, c };
      }
      labels.push({ ...top, g, f, lines });
    });
    for (let t = 0; t < 40; t++) {                                      // people step aside for the names
      for (const l of labels) for (const p of P) {
        const o = p.q+7-rectGap(l, p.x, p.y); if (o <= 0) continue;
        const dx = p.x-l.x, dy = p.y-l.y; if (Math.abs(dy)/l.h > Math.abs(dx)/l.w) p.y += Math.sign(dy || 1)*o*.4; else p.x += Math.sign(dx || 1)*o*.4;
      }
      relax(P, 2);
    }
    const all = [...P.map(p => [p.x-p.q, p.y-p.q, p.x+p.q, p.y+p.q]), ...labels.map(l => [l.x-l.w/2, l.y-l.h/2, l.x+l.w/2, l.y+l.h/2])], pad = 46;
    return { P, labels, x0: d3.min(all, b => b[0])-pad, y0: d3.min(all, b => b[1])-pad, x1: d3.max(all, b => b[2])+pad, y1: d3.max(all, b => b[3])+pad };
  }

  // Land = everywhere near a member. Where two groups meet, the nearer one owns it. Noise makes the coast.
  function land(geo, G, cells = 24000) {
    const m = 90, x0 = geo.x0-m, y0 = geo.y0-m, W = geo.x1-geo.x0+2*m, H = geo.y1-geo.y0+2*m, s = Math.sqrt(W*H/cells), w = Math.ceil(W/s), h = Math.ceil(H/s), n = w*h;
    const F = d3.range(G).map(() => new Float32Array(n));
    const blob = (g, x, y, sg) => {
      const f = F[g], r = sg*3, a = Math.max(0, (x-r-x0)/s|0), b = Math.min(w-1, (x+r-x0)/s|0), c = Math.max(0, (y-r-y0)/s|0), d = Math.min(h-1, (y+r-y0)/s|0);
      for (let j = c; j <= d; j++) for (let i = a; i <= b; i++) f[j*w+i] += Math.exp(-((x0+i*s-x)**2+(y0+j*s-y)**2)/(2*sg*sg));
    };
    geo.P.forEach(p => blob(p.g, p.x, p.y, 25+p.q*.66));
    geo.labels.forEach(l => { const sg = l.h*.42+12, k = Math.max(2, Math.ceil(l.w/(sg*1.3))); for (let i = 0; i < k; i++) blob(l.g, l.x-l.w/2+l.w*(i+.5)/k, l.y, sg); });
    const thr = new Float32Array(n); for (let k = 0; k < n; k++) { const X = k%w*s, Y = (k/w|0)*s; thr[k] = .34+.24*(noise(X/70, Y/70)-.5)+.14*(noise(X/24+9, Y/24)-.5); }
    const path = d3.geoPath(d3.geoTransform({ point(x, y) { this.stream.point(x0+x*s, y0+y*s); } })), V = new Float32Array(n), A = new Float32Array(n).fill(-1);
    const outline = v => new Path2D(path(d3.contours().size([w, h]).thresholds([0])(v)[0]) || '');
    const regions = d3.range(G).map(g => {
      for (let k = 0; k < n; k++) { let o = 0; for (let e = 0; e < G; e++) if (e !== g && F[e][k] > o) o = F[e][k]; const f = F[g][k]; V[k] = Math.min(f-thr[k], f-o); A[k] = Math.max(A[k], f-thr[k]); }
      return outline(V);
    });
    return { regions, all: outline(A), borders: new Path2D(d3.Delaunay.from(geo.P, p => p.x, p => p.y).voronoi([x0, y0, x0+W, y0+H]).render()) };
  }

  const fit = (b, box) => { const k = Math.min(box.w/(b.x1-b.x0), box.h/(b.y1-b.y0)); return d3.zoomIdentity.translate(box.x+box.w/2-(b.x0+b.x1)/2*k, box.y+box.h/2-(b.y0+b.y1)/2*k).scale(k); };
  return { arrange, land, fit, groupFont, plainFont };
})();
