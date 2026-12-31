// Draws the preview pictures with the site's own map code. share.py loads this before app.js in a browser without a window, 800 x 420 at 1.25x.
// Jobs come from /jobs as [name, show, person], pictures go back to /save.
window.CARD = {
  width: 800, height: 420, box: { x: 284, y: 12, w: 506, h: 396 },
  start(app) { return this.draw(app).catch(e => fetch('stop', { method: 'POST', body: String(e.stack || e) })); },
  async draw({ cv, ctx, C, open, home, paint, show, person, faces }) {
    const type = (f, w = 850) => w === 850 ? Geo.groupFont(ctx, f) : Geo.plainFont(ctx, f, w), widest = l => d3.max(l, s => ctx.measureText(s).width);
    const fill = (text, room) => text.split(' ').reduce((l, w) => { const t = l.at(-1)+' '+w; if (l.length && ctx.measureText(t).width <= room) l[l.length-1] = t; else l.push(w); return l; }, []);
    await Promise.all(['850 40px Archivo', '650 17px Archivo', '750 17px Archivo'].map(f => document.fonts.load(f)));
    if (!document.fonts.check('850 40px Archivo') || ![...document.fonts].some(f => f.status === 'loaded')) throw 'the Archivo font did not load';
    const put = (s, x, y, f, c = C.name) => { ctx.lineWidth = f*.28; ctx.strokeStyle = C.sea; ctx.strokeText(s, x, y); ctx.fillStyle = c; ctx.fillText(s, x, y); };
    const pen = () => { ctx.setTransform(1.25, 0, 0, 1.25, 0, 0); ctx.globalAlpha = 1; ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic'; ctx.lineJoin = 'round'; };
    const save = async name => { if (cv.width !== 1000 || cv.height !== 525) throw `a picture of ${cv.width} x ${cv.height}`; const blob = await new Promise(r => cv.toBlob(r, 'image/jpeg', .72)); await fetch('save?'+new URLSearchParams({ name }), { method: 'POST', body: blob }); };
    for (const [name, slug, who] of await (await fetch('jobs')).json()) {
      if (!slug) {                                               // the home map, always the last job
        this.box = { x: 14, y: 82, w: 772, h: 328 }; const n = await home(); pen(); type(50); put('Cast Atlas', 20, 60, 50); const x = 40+ctx.measureText('Cast Atlas').width; type(19, 650); put(`${n} TV casts, placed by`, x, 38, 19); put('who spends time together', x, 60, 19); await save(name); continue;
      }
      await open(slug, who); const D = show(), n = person(); if (D.slug !== slug || who && n?.id !== who) { await fetch('fail', { method: 'POST', body: `could not open ${name}` }); continue; }
      if (D.nodes.some((n, i) => n.img && !faces()[i])) { await fetch('fail', { method: 'POST', body: `faces of ${slug} did not load` }); continue; }
      paint(); pen();
      const X = 26, room = 252, text = n ? n.n : D.title; let f = 54, lines;
      for (; f > 24; f -= 2) { type(f); lines = fill(text, room); if (widest(lines) <= room && lines.length <= (f > 40 ? 3 : 4)) break; }
      const say = n ? [`in ${D.title},`, 'everyone else placed', 'by closeness'] : [`${D.nodes.length} characters,`, 'placed by who spends', 'time together'];
      let y = 24+f*.78; for (const l of lines) { put(l, X-f*.04, y, f); y += f*1.0; }
      type(19, 650); y += 6-f*.22+12; for (const l of say.flatMap(l => fill(l, 236))) { put(l, X, y, 19); y += 24; }
      type(20); put('Cast Atlas', X, 420-26, 20);
      await save(name);
    }
    await fetch('done', { method: 'POST' });
  }
};
