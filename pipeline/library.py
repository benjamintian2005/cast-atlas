#!/usr/bin/env python3
"""Builds every show in shows.json that has no map yet:  python3 pipeline/library.py [--again] [--only "Show" ...]

1. Reads Wikipedia for all of them together, 50 pages to a request.   2. Draws the maps, a few side by side.
3. Keeps a map only if it is good enough; the others go to cache/held with the reason in cache/library.json."""
import argparse, json, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
import build, wikipedia

HELD = build.CACHE/'held'; REPORT = build.CACHE/'library.json'
say = lambda *a: print(time.strftime('%H:%M:%S'), *a, flush=True)

def read(names):
    def job(name):
        h = build.HINTS[name.lower()]
        def f(W):
            for sh in h.get('shows', [name]):
                hint = build.HINTS.get(sh.lower(), h); wikipedia.add_plots(W, wikipedia.episode_tables(W, hint.get('article', sh))); W.load(hint.get('cast', []))
        return f
    wikipedia.Pool(build.S, build.CACHE).run({n: job(n) for n in names}, say)

def verdict(d):
    """Why a map should not go live, or ''."""
    big = max(sum(n['g'] == g for n in d['nodes']) for g in range(len(d['groups'])))/len(d['nodes'])
    if d['episodes'] < .6*d['listed']: return f"plots for only {d['episodes']} of {d['listed']} episodes"
    if len(d['nodes']) < 8: return f"only {len(d['nodes'])} characters"
    if len(d['groups']) < 2 or big > .7: return f'one group holds {big:.0%} of the cast'
    return ''

def draw(name):
    p = subprocess.run([sys.executable, str(build.ROOT/'pipeline'/'build.py'), '--', name], capture_output=True, text=True, env={**os.environ, 'OMP_NUM_THREADS': '2', 'PYTHONHASHSEED': '0', 'CAST_ATLAS_BATCH': '1'})
    sl = build.slug(name); f = build.OUT/f'{sl}.json'; (build.CACHE/f'log_{sl}.txt').write_text(p.stdout+p.stderr)
    if p.returncode or f'SLUG {sl}' not in p.stdout: why = 'build failed: '+(p.stderr.strip().split('\n') or [''])[-1][:160]
    else: why = verdict(json.loads(f.read_text()))
    if why:
        HELD.mkdir(exist_ok=True)
        for g in (f, build.OUT/f'{sl}.webp', build.OUT/f'{sl}.s.webp'):
            if g.exists(): g.replace(HELD/g.name)
    gone = [l for l in p.stdout.split('\n') if l.startswith('LEADS MISSING')]; say(f'{name}: '+(why or 'ok'), *gone); return name, why

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--again', action='store_true'); ap.add_argument('--only', nargs='+'); ap.add_argument('--lanes', type=int, default=4); a = ap.parse_args()
    build.CACHE.mkdir(exist_ok=True); build.OUT.mkdir(parents=True, exist_ok=True)
    todo = [n for n in a.only or build.SHOWS if a.again or a.only or not (build.OUT/f'{build.slug(n)}.json').exists()]; say(f'{len(todo)} shows to do'); read(todo); say('all text is in, drawing maps')
    with ThreadPoolExecutor(a.lanes) as ex: got = dict(ex.map(draw, todo))
    old = json.loads(REPORT.read_text()) if REPORT.exists() else {}; REPORT.write_text(json.dumps({**old, **got}, ensure_ascii=False, indent=1)); build.index()
    say(f"{sum(not w for w in got.values())} of {len(got)} are good enough"); [say('held back:', n, '-', w) for n, w in got.items() if w]
