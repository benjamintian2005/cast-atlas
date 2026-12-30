"""Quick checks on every built map:  python3 pipeline/check.py"""
import json, math, pathlib, re, sys, unicodedata
words = lambda s: set(re.sub(r'[^a-z ]', '', unicodedata.normalize('NFKD', s.lower().replace('-', ' ')).encode('ascii', 'ignore').decode()).split())
D = pathlib.Path(__file__).resolve().parent.parent/'site'/'data'; bad = 0
# known.json: pairs any viewer would expect among each other's five closest
KNOWN = {s: [tuple(p.split(' / ')) for p in v] for s, v in json.loads((pathlib.Path(__file__).parent/'known.json').read_text()).items()}; total = hit = 0
for f in sorted(D.glob('*.json')):
    if f.name == 'index.json': continue
    d = json.loads(f.read_text()); N, L = d['nodes'], d['links']; err = []; adj = {n['n']: [] for n in N}
    for a, b, s, e, _ in L:
        if not (0 <= a < len(N) and 0 <= b < len(N) and a != b and 0 < s <= 1): err.append(f'bad link {a},{b}')
        adj[N[a]['n']].append((s, N[b]['n'])); adj[N[b]['n']].append((s, N[a]['n']))
    if any(not all(map(math.isfinite, n['p'])) for n in N): err.append('bad position')
    if len({n['n'] for n in N}) != len(N): err.append('duplicate names: '+str({n['n'] for n in N if [m['n'] for m in N].count(n['n']) > 1}))
    if len({n['k'] for n in N}) != len(N): err.append('two people share a label')
    if any(not v for v in adj.values()): err.append('someone has no ties')
    tests = [lambda q, n: q == words(n['n']) or q == words(n['k']), lambda q, n: q <= words(n['n']) | words(n['k']), lambda q, n: words(n['n']) <= q, lambda q, n: len(q) > 1 and q & words(n['n'])]
    find = lambda q: next((n['n'] for t in tests for n in N if t(words(q), n)), q+' (not on the map)')
    k = [(find(a), find(b)) for a, b in KNOWN.get(d['slug'], [])]; near = lambda a, b: b in [n for _, n in sorted(adj.get(a, []), reverse=True)[:5]]
    miss = [f'{a} / {b}' for a, b in k if not (near(a, b) or near(b, a))]
    print(f"{d['title'][:27]:28}{len(N):3} people {d['episodes']:5}/{d['listed']} episodes  pictures {sum(bool(n['img']) for n in N):3}  known pairs {len(k)-len(miss)}/{len(k)}  biggest group {max([sum(n['g'] == g for n in N) for g in range(len(d['groups']))])/len(N):.0%}", *(['MISSED '+', '.join(miss)] if miss else []), *(['ERROR '+'; '.join(err)] if err else [])); bad += bool(err); total += len(k); hit += len(k)-len(miss)
print(f'{hit} of {total} known pairs are close')
sys.exit(bool(bad))
