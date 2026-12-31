#!/usr/bin/env python3
"""Build a character map for any TV show:  python3 pipeline/build.py "Family Guy" ["Friends" ...]"""
import warnings; warnings.filterwarnings('ignore')
import functools, unicodedata, os, sys, re, json, math, time, io, csv, hashlib, pathlib, argparse, collections, itertools
from concurrent.futures import ThreadPoolExecutor
import requests, numpy as np, networkx as nx
import wikipedia

ROOT = pathlib.Path(__file__).resolve().parent.parent
CACHE, OUT = ROOT/'cache', ROOT/'site'/'data'
S = requests.Session(); S.headers['User-Agent'] = 'cast-atlas/0.1 (character map prototype)'

# The library. A show can say which TVmaze entry it is, what Wikipedia calls it (article), where else its cast is listed (cast), or that it ran under several titles (shows).
# faces: who is shown as initials, [] for everyone; pipeline/faces.py sets it.
SHOWS = json.loads((ROOT/'pipeline'/'shows.json').read_text()); HINTS = {k.lower(): v for k, v in SHOWS.items()}; NAMES = {k.lower(): k for k in SHOWS}

def turn(name, gap):
    """Waits for this program's next turn at a website. Builds running side by side share the queue."""
    import fcntl
    with open(CACHE/f'{name}.lock', 'a+') as f: fcntl.flock(f, fcntl.LOCK_EX); f.seek(0); t = max(time.time(), min(float(f.read() or 0), time.time()+60)+gap); f.truncate(0); f.write(str(t))
    time.sleep(max(0, t-time.time()))

def get(url, params=None, binary=False):
    key = hashlib.md5((url+json.dumps(params or {}, sort_keys=True)).encode()).hexdigest()
    f = CACHE/key
    if f.exists(): b = f.read_bytes()
    else:
        for k in range(5):
            try:
                if 'api.tvmaze' in url: turn('tvmaze', .55)         # it allows 20 calls per 10 seconds
                r = S.get(url, params=params, timeout=40)
                if r.status_code in (429, 503): time.sleep(2+3*k); continue
                b = r.content if r.status_code == 200 else b''
                break
            except requests.RequestException: time.sleep(1+k)
        else: raise RuntimeError('no answer from '+url)
        if b: f.write_bytes(b)
    return b if binary else (json.loads(b) if b[:1] in b'{[' and b else None)

norm = lambda s: re.sub(r'[^a-z0-9]', '', re.sub(r'\(.*?\)$', '', s.lower().replace('&', 'and')))
slug = lambda s: re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')

# ---------- 1. show, episodes, plots ----------
def find_show(q):
    """Best TVmaze match; when several shows share the exact name, the one with the most episodes."""
    d = get('https://api.tvmaze.com/singlesearch/shows', {'q': q, 'embed': 'episodes'})
    if not d: return None
    same = [r['show'] for r in get('https://api.tvmaze.com/search/shows', {'q': q}) or [] if norm(r['show']['name']) == norm(d['name']) and r['show']['id'] != d['id']][:3]
    return max([d]+[get(f"https://api.tvmaze.com/shows/{s['id']}", {'embed': 'episodes'}) for s in same], key=lambda s: len(s['_embedded']['episodes']))

def listing(name, hint, log):
    """Title, TVmaze record and every episode. Several shows (Naruto + Shippuden) become one list."""
    eps, offset, meta, shows = [], 0, None, []
    for sh in hint.get('shows', [name]):
        d = get(f"https://api.tvmaze.com/shows/{hint['tvmaze']}", {'embed': 'episodes'}) if hint.get('tvmaze') else find_show(sh)
        if not d: raise SystemExit(f'TVmaze does not know "{sh}"')
        meta = meta or d; top = 0
        if hint and not hint.get('shows'): HINTS[d['name'].lower()] = hint
        short = d['name'].split(': ')[-1]+' ' if len(hint.get('shows', [])) > 1 else 'Episode '; shows.append((d['id'], d['name'], offset))
        for i, e in enumerate(d['_embedded']['episodes'], 1):
            yearly = e['season'] > 1900
            eps.append(dict(show=d['name'], i=i, sn=str(e['season']) if yearly else f"Season {e['season']+offset}", lab=f'{short}{i}' if yearly else f"S{e['season']+offset}E{e['number']}", t=re.sub(r'^.*?\b(chapter|episode|part) [\w-]+: ', '', e['name'], flags=re.I), s=e['season']+offset, e=e['number'], cast=set(), x=wikipedia.tidy(e.get('summary') or '')))
            top = max(top, e['season'])
        offset += top
    title = NAMES.get(name.lower(), name) if hint.get('shows') or name.lower() in NAMES else meta['name']; log(f'{title}: {len(eps)} episodes listed by TVmaze'); return title, meta, eps, shows

def add_text(W, eps, shows, log):
    """Wikipedia's plot for every episode, matched by title, else by running number."""
    import difflib
    got = 0; used = set()
    for _, sh, _ in shows:
        rows = wikipedia.episode_tables(W, HINTS.get(sh.lower(), {}).get('article', sh)); wikipedia.add_plots(W, rows); W.load(HINTS.get(sh.lower(), {}).get('cast', [])); mine = [e for e in eps if e['show'] == sh]
        by, num = {norm(q['title']): q for q in rows if norm(q['title'])}, {int(q['n']): q for q in rows if q['n']}; keys = list(by); direct = sum(norm(e['t']) in by for e in mine)
        for e in mine:
            n = norm(e['t']); q = by.get(n) or next((by[k] for k in difflib.get_close_matches(n, keys, 1, .82)), None)
            if not q and direct < .7*len(mine) and abs(len(num)-len(mine)) < .15*len(mine): q = num.get(e['i'])      # anime titles are translated differently everywhere
            if q and q['text']: e['x'] = q['text']+'\n\n'+e['x']; got += 1; used.add(q['page'])
    log(f'Wikipedia has a plot for {got}/{len(eps)} episodes, from {len(used)} pages'); return sorted(used)

# ---------- 2. text and characters ----------
LINK = re.compile(r'\[\[([^\[\]|]+)(?:\|([^\[\]]*))?\]\]')
END = re.compile(r'(?<=[.!?])'+''.join(rf'(?<!\b{z}\.)' for z in 'Mr Mrs Ms Dr St Lt Sgt Capt Det Prof Gen Gov Sen Rev Off Cmdr Col Lady'.split())+r'(?<!\s[A-Z]\.)["”\']?\s+(?=[A-Z"“])')            # not after Mr. or an initial
STOP = set('the a an of and will mark grace hope angel mother father king queen lord lady ser dr mr mrs ms miss captain old young big little baby sir uncle aunt judge doctor officer mayor principal professor prince princess man woman boy girl god death jr sr iii ii future black white red green gold rose sand don may guy black joy he she his her him they them who it this that new night three four one two it is as in on at by to if or so up us we my no do go oh be ok tv am pm mr'.split())
NAMEY = set('will mark grace hope angel rose don may joy guy'.split())            # words, unless a lead is called that: Don Draper, Mark Scout, Will & Grace

# "DEA Agent", "Brian's Lawyer": a part, not a first name and a surname
ROLE = re.compile(r"['’]s |s['’] |\b(agent|announcer|attorney|assistant|baker|bartender|boss|captain|cashier|caller|clerk|client|coach|contestant|cop|customer|dealer|delivery|detective|director|doctor|driver|editor|employee|executive|fan|friend|girl|boy|guard|guest|guy|host|hostess|inspector|instructor|janitor|judge|kid|lady|lawyer|leader|man|manager|member|minister|mother|father|mouse|neighbou?r|nurse|officer|operator|owner|passenger|patient|patron|player|priest|principal|producer|receptionist|reporter|resident|salesman|saleswoman|secretary|security|singer|soldier|student|teacher|tourist|trooper|vendor|victim|voice|waiter|waitress|woman|worker|employee)s?$", re.I)
GROUP = re.compile(r'\b(family|families|squad|volunteers|corps|pirates|team|clan|crew|gang|group|organi[sz]ation|village|town|city|island|kingdom|empire|army|military|marines?|police|members|henchmen|government|council|guild|school|company|warriors|soldiers|titans|sisters|brothers|parents|cartel|department|squadron|unit|division|academy|nation|tribe|house|houses|knights|service|forces)$', re.I)
TITLE = set('dr mr mrs ms miss mister madam nurse doctor lady lord ser sir dame king queen prince princess captain capt commander cmdr lt lieutenant sgt sergeant sargeant det detective inspector di dci dc officer off agent special assistant deputy sheriff trooper president senator sen congressman congresswoman councilman councilwoman governor secretary general gen colonel col major maj corporal cpl private pvt admiral ensign chief judge justice professor prof father sister brother mother rev reverend pastor uncle aunt auntie cousin grunkle grandpa grandma grampa granny duke duchess count countess baron baroness emperor empress warden mayor principal coach master maester khal grand first petty'.split())
def bare(n):
    """The words of a name without titles in front and Jr. behind: Lady Edith Crawley -> Edith Crawley."""
    w = re.sub(r'\s*["“].*?["”]\s*', ' ', n).split(); full = w[:]
    while len(w) > 1 and w[0].lower().strip('.,') in TITLE: w = w[1:]
    while len(w) > 1 and w[-1].lower().strip('.,') in ('jr', 'sr', 'ii', 'iii', 'iv'): w = w[:-1]
    return w if w and w[0].lower().strip('.') not in ('of', 'the', 'and') else full
nicks = lambda n: re.findall(r'(?<!\w)["“\u2018\']([A-Z][\w .\'-]*?)["”\u2019\'](?= |$)', n)
def forms(n):
    """Every set of words that means this person: Robert "Bob" Belcher Jr. is also Bob Belcher."""
    return [t for t in [frozenset(ntok(n)), *(frozenset(ntok(z+' '+bare(n)[-1])) for z in nicks(n))] if t]
def people(W, eps, shows, credits, log):
    """Who is in this show: names from Wikipedia's character pages, TVmaze credits and AniList, merged, then looked up in the plots."""
    import difflib
    hint = {a: b for _, sh, _ in shows for b, l in HINTS.get(sh.lower(), {}).get('same', {}).items() for a in l}; merge = hint; force = {w: k for _, sh, _ in shows for w, k in HINTS.get(sh.lower(), {}).get('words', {}).items()}; skip = [z for _, sh, _ in shows for z in HINTS.get(sh.lower(), {}).get('skip', [])]      # words in the plots that are nobody: Camp Jaha, or the actors in brackets
    stay = {n for _, sh, _ in shows for n in HINTS.get(sh.lower(), {}).get('keep', [])}                                              # one mention is enough for them
    ch, toks = {}, {}; billed = [frozenset(ntok(n)) for n in {*credits['main'], *credits['anime'], *(n for v in credits['guest'].values() for n in v)}]
    paid = collections.Counter(n for v in credits['guest'].values() for n in v); star = {z for n in credits['main'] for z in (n, n.split(' / ')[0], n.split(', ')[0])}
    known = lambda n: (lambda t: bool(t) and any(t == s or min(len(t), len(s)) > 1 and (t < s or s < t) for s in billed) or len(star) < 60 and any(set(ntok(s)) < t for s in star))(set(ntok(n)))
    meets = lambda a, b, few: any('sr' not in x ^ y and (x == y or (x < y or y < x) and (min(len(x), len(y)) > 1 if few else max(len(x), len(y)) < 4)) for x in a for y in b)
    def same(n):
        F = forms(n); t = F[0] if F else set(); real = lambda z: z in star or paid[z] > 1; apart = lambda k: 'jr' in t ^ toks[k][0] and real(n) and real(k)           # Walter White and Walter White Jr. are two people
        other = lambda k: n in star and k in star and min(len(t), len(toks[k][0])) > 1 and bare(n)[0] not in k and bare(k)[0] not in n and difflib.SequenceMatcher(None, bare(n)[0], bare(k)[0]).ratio() < .7      # both billed: Malory Archer is not Sterling Malory Archer
        c = [k for k, s in toks.items() if t and meets(F, s, True) and not apart(k) and not other(k)]
        if c or not t: return c[0] if c else None
        c = [k for k, s in toks.items() if meets(F, s, False) and not apart(k) and not (ch[k]['nick'] and len(t) > 1)]
        if len(t) == 1 and len(c) > 1 and re.match(r'(mrs|ms|miss|grand\w+|granny|mother|father|aunt|uncle|sister|brother)\b', n, re.I): return ''      # Grandma Tribbiani is not Joey
        if len(t) == 1: c = [k for k in c if len(toks[k][0]) < 2 or t & {ntok(k)[0], ntok(k)[-1], *(w for m in {*ch[k]['names'], *ch[k]['nick']} for z in (nicks(m) or [m] if m in ch[k]['nick'] else nicks(m)) for w in ntok(z))}]             # L is not Lind L. Tailor
        if len(t) == 1 and c:                                    # Gus's Victor (7 episodes) is not Dr. Victor Bravenec (2)
            own_man = [k for k in c if k not in star and 1 < paid[k]+1 <= paid[n]]; c = [k for k in c if k not in own_man]
            if not c: return ''
            if len(c) > 1: c = [k for k in c if ch[k]['lead'] > 0] or c
            if len(c) > 1: c = [k for k in c if ch[k]['lead'] >= 1] or c
        if len(t) == 1 and n in star and len(credits['main']) < 60: c = [k for k in c if k in star or ch[k]['wiki']]       # Alpha is not "Alpha Wolf Owen", a guest
        flat = lambda s: ' '.join(sorted(s)); like = lambda x, y: all(any(difflib.SequenceMatcher(None, w, o).ratio() > .7 for o in y-x) for w in x-y)      # Kagaya is not Kanata
        if not c and len(t) > 1: c = [k for k, s in toks.items() if len(s[0]) > 1 and s[0] & t and not (s[0] ^ t) & {'i', 'ii', 'iii', 'jr', 'sr'} and difflib.SequenceMatcher(None, flat(s[0]), flat(t)).ratio() > .88 and like(s[0], t)]      # Connie / Conny Springer, Son Goku / Gokuu Son
        if not c and len(t) == 1: c = [k for k in ch if any(t < set(ntok(a)) for a in ch[k]['alt'])]          # Ed, for whom AniList knows "Radical Ed"
        return c[0] if len(c) == 1 else None
    def add(n, cats=(), lead=0, wiki=False):
        full, parts = n, [re.sub(r'\s*\(.*?\)\s*$', '', z).strip() for z in re.split(r' / |(?<=[a-zA-Z.]{3})/(?=\w{3})', n)]; n = merge[n] if n in merge else (lambda z: merge.get(z, z))(parts[0].split(', ')[0]); n = re.sub(r'^(actor|actress|young|younger|teen|teenage|elderly|older|future|uncle|fake|avatar|host|child|toddler|baby|another) (?=[A-Z])', '', n, flags=re.I)
        fixed = n in merge.values()
        if not n or not fixed and (len(n) < (1 if lead > 0 or paid[n] > 2 else 2) or not ntok(n) or not n[0].isupper() or ' no ' in n or ':' in n or n in ('A', 'I') or lead < 1 and re.match(r'[A-Z]{4,}\b|Angry ', n) or re.match(r'(list|associates|friends|family|members|relatives|allies|enemies|voice) of ', n, re.I) or 0 < lead < 1 and GROUP.search(n) or re.search(r'\band\b|&|#|\d|,|^(man|woman|boy|girl|waitress|waiter|narrator|announcer|reporter|himself|herself|themselves|various|additional|guard|cop|policeman|bartender|customer|priest)\b', ' '.join(bare(n)), re.I) or bare(n)[0].lower().strip('.') in TITLE and len(ntok(n)) < 2 and lead < 1 or len(ntok(n)) > (7 if lead > 0 else 4)): return None
        one = len(ntok(n)) == 1 and not fixed; k = (n if n in ch else None) if fixed else same(n)
        if one and k is None and lead < 1 and any(set(ntok(n)) < s for f in toks.values() for s in f): return None              # "Joe", next to several full names with Joe in them
        if not k: k = n; ch[k] = dict(name=n, eps=set(), lab=collections.Counter(), cats=[], t={n}, names=set(), alt=set(), nick=set(), paid=set(), lead=0, wiki=wiki); toks[k] = forms(n)
        for z in parts[1:]:                                      # "John / Homelander"
            if z[:1].isupper() and len(z) > 1 and ntok(z): ch[k]['nick'].add(z); toks[k] = toks[k]+forms(z)
        ch[k]['t'].add(re.sub(r'\s*\(.*?\)$', '', full)); toks[k] = toks[k]+[s for s in forms(n) if s not in toks[k] and len(s) > 1]
        ch[k]['names'].add(n); ch[k]['cats'] += cats; ch[k]['lead'] = max(ch[k]['lead'], lead); ch[k]['wiki'] |= wiki; return k
    jobs, listed = [], set()
    for _, sh, _ in shows:
        found = wikipedia.heading_people(W, HINTS.get(sh.lower(), {}).get('article', sh), known, HINTS.get(sh.lower(), {}).get('cast', [])); above = {c for cats, _ in found.values() for c in cats}
        for n, (cats, played) in found.items():                  # places, crews and creatures have headings too: a person is credited, or the entry says who plays them
            if n in merge or not GROUP.search(n) and not n.isupper() and (known(n) or played and n not in above): jobs.append((n, list(dict.fromkeys(cats)), .1, None)); listed.add(n)
    jobs += [(n, [], 2 if i < 12 else 1 if len(credits['main']) < 60 else 0, None) for i, n in enumerate(credits['main'])]
    at = {(e['s'], e['e']): i for i, e in enumerate(eps)}
    jobs += [(n, [], 0, at.get(se)) for se, names in credits['guest'].items() for n in sorted(names)]+[(n, [], .1, None) for n in credits['anime']]
    for n, cats, lead, i in sorted(jobs, key=lambda j: len(ntok(j[0])) < 2):                                         # full names first, then single ones
        k = add(n, cats, lead, n in listed)
        if k and i is not None: ch[k]['eps'].add(i); ch[k]['paid'].add(i); eps[i]['cast'].add(k)
        if k: ch[k]['alt'] |= {a for a in credits['alias'].get(n, []) if ' no ' not in a}
    for n in merge.values():                                     # nobody credits Chopper, but the plots are full of him
        if n and n not in ch: add(n, (), .1)
    # words each person may be called by, and who owns a shared one
    said = collections.Counter(w for e in eps for w in re.findall(r"(?<![\w.])[A-Z][a-z]+\b", e['x']))
    own = collections.defaultdict(dict)
    for k, c in ch.items():
        for n in c['alt']:                                       # other names, such as Historia for Krista: only where nobody else has a better claim
            if len(bare(n)) == len(bare(k)) == 2 and set(ntok(n)) & set(ntok(k)) and difflib.SequenceMatcher(None, n, k).ratio() > .85: own[bare(n)[-1]].setdefault(k, 1)          # Bakugo / Bakugou
            for z, v in ((n, 1.8), (bare(n)[0], 1.6 if ' of ' not in n and bare(n)[0].isalpha() else 0)):
                if v and len(z) > 2 and z.lower().strip('.') not in STOP: own[z].setdefault(k, v)
        for z in c['nick']:
            for y in {z, re.sub(r'^The ', '', z)}:
                if len(y) > 1 and y.lower() not in STOP: own[y][k] = 2.5
            if len(z.split()) == 2 and len(z.split()[0]) > 2 and z.split()[0].lower() not in STOP: own[z.split()[0]].setdefault(k, 2)      # Jianyu Li / Jason Mendoza
        for n in c['names'] | {k}:
            q = nicks(n); w = re.sub(r'\s*["“].*?["”]\s*', ' ', n).split(); own[' '.join(w)][k] = 3 if len(w) > 1 else 2                  # a one-scene "Mike" must not outrank Mike Hannigan
            if ROLE.search(n) or any(v[0].islower() and v not in ('van', 'der', 'de', 'von', 'la', 'di', 'da', 'del', 'the') for v in n.split()): q = []                                     # "Director on 'Jerry' Set" is not Jerry
            if n.startswith('The '): own['the'+n[3:]][k] = 3
            w = bare(n); many = len(w); first = w[0]
            for z in q:
                if len(z) < 2 and c['lead'] < 1: continue
                own[z][k] = 3; c['t'].add(f'{z} {w[-1]}')
                if ' ' in z and c['lead'] >= 1 and z.split()[-1].lower() not in STOP: own[z.split()[-1]][k] = max(2.5, own[z.split()[-1]].get(k, 0))      # Sweet Dee
            if n.endswith('Jr.') and k.endswith('Jr.'):
                for z in {first, *(z for z in said if len(z) > 2 and first.startswith(z))}: own[z+' Jr.'][k] = own[z+' Jr'][k] = 3
            if many > 1 and (k.endswith('Jr.') or not n.endswith('Jr.')):
                own[' '.join(w)][k] = 3; pre = n[:n.find(w[0])].split()
                if pre and pre[-1].lower().strip('.') in TITLE: own[f'{pre[-1]} {w[-1]}'][k] = 3            # Chief Wiggum
            if many == 3 and c['lead']: own[' '.join(w[:2])][k] = max(2.5, own[' '.join(w[:2])].get(k, 0))              # Mary Alice
            for z, v in ((first, 2 if n == k or n in star or first == bare(k)[0] or set(w) == set(bare(k)) else .9), (w[-1], 1)):          # "Bailey Shepherd" does not make Derek a Bailey
                if 1 < len(n.split()) < (8 if c['lead'] else 4) and len(z) > 1 and not z.isupper() and not ROLE.search(n) and not (c['lead'] < 1 and z in re.findall(r'\w+', shows[0][1])) and (z.lower().strip('.') not in STOP or v == 2 and z.lower() in NAMEY and c['lead'] >= 1): own[z][k] = max(v, own[z].get(k, 0))
    held = collections.defaultdict(set)                          # a title only one lead holds can stand for them: the Governor, the President
    for k, c in ch.items():
        for n in c['names']:
            pre = n.split()[:len(n.split())-len(bare(n))]
            if c['lead'] >= 1 and pre and pre[-1].lower().strip('.') not in ('dr', 'mr', 'mrs', 'ms', 'miss', 'lady', 'lord', 'sir', 'agent', 'special', 'assistant'): held[pre[-1]].add(k)
    for z, v in held.items():
        if len(v) == 1:
            for a in ('the ', 'The '): own[a+z].setdefault(min(v), 2)
    for a, k in force.items(): own[a] = {k: 9} if k in ch else {}       # '' = nobody: Hokage is an office
    for k, c in ch.items():                                      # Kimberly Bauer is always "Kim", Charles-Haden Savage "Charles"
        f = bare(k)[0]                                           # and Hillary Banks is spelled "Hilary"
        if c['lead'] >= 1 and len(f) > 4:
            for z, m in said.items():
                if m > 15 and len(z) > 2 and z != f and m > 3*said[f] and z.lower() not in STOP and (f.startswith(z) or difflib.SequenceMatcher(None, f, z).ratio() > .85) and not any(ch[o]['lead'] >= 1 and v >= 2 for o, v in own.get(z, {}).items()): own[z][k] = 2.2
    own = collections.defaultdict(dict, {a: v for a, v in own.items() if v and a}); rx = re.compile(r'(?<!\w)('+'|'.join(re.escape(a) for a in sorted(own, key=len, reverse=True))+r')(?!\w|[\'’]t\b)'); hits, where = collections.Counter(), collections.defaultdict(set)
    for i, e in enumerate(eps):
        e['x'] = LINK.sub(lambda m: m[2] or m[1], wikipedia.tidy(e['x']))
        for z in skip: e['x'] = re.sub(z, ' ', e['x'])
        e['x'] = re.sub(r'(?:special )?guest (?:star|voice|appearance)s?\b.*', '', e['x'], flags=re.I)
        for a in rx.findall(e['x']): hits[a] += 1; where[a].add(i)
    low = collections.Counter(w for e in eps for w in re.findall(r'\b[a-z]{3,}\b', e['x'])); called = {}
    text = ' '.join(e['x'] for e in eps); mid = collections.Counter(re.findall(r'(?<=[a-z,;] )[A-Z][a-z]*\b', text)); weight = {k: 200*c['lead']+3*len(c['eps'])+5*sum(hits[a] for a in {k, *c['names']} if ' ' in a) for k, c in ch.items()}
    mine, beside, other = collections.defaultdict(list), collections.defaultdict(collections.Counter), []
    for x, y in re.findall(r"(?=(?<![\w.])([A-Z][\w’'-]*\.?) ([A-Z][\w’'-]*))", text): beside[x][y] += 1
    for x, y in re.findall(r"(?=(?<=[a-z,;] )([A-Z][\w’'-]*\.?) ([A-Z][\w’'-]*))", text): beside[y][x] += 1
    for a, v in own.items():
        for k, z in v.items(): mine[k].append((a, z))
    for a, n in hits.items():
        if a in force and force[a] in ch: called[a] = k = force[a]; ch[k]['lab'][a] += n; ch[k]['eps'] |= where[a]; continue
        if low[a.lower()] > .25*n and not (mid[a] >= max(8, .3*n) and any(ch[k]['lead'] >= 1 for k in own[a])): continue      # "attack" and "island" are words, not names
        spots = len(re.findall(r'\b(?:in|at|around|outside|to|on) '+re.escape(a)+r"\b(?!['’])", text)) if n > 12 else 0; inside = len(re.findall(r'\b(?:in|at|around|outside) '+re.escape(a)+r"\b(?!['’])", text)) if n > 40 else 0
        if inside > .06*n or spots > .33*n: other.append(a); continue      # one is in Springfield, not in Homer
        # a guest credited in one episode does not own a word that turns up in forty. Someone billed for the whole show does
        c = [k for k, v in own[a].items() if ch[k]['lead'] or k in star or v == 3 or len(where[a]) <= 4*len(ch[k]['paid'])+2]
        if not c: continue
        top = max(own[a][k] for k in c); c = [k for k in c if own[a][k] == top]
        if top <= 1 and len(c) > 1:                              # "Griffin" could be any of them; "Quagmire" is always Glenn, and "Adama" the father, as his son goes by Lee or Apollo
            full_said = {k: sum(hits[z] for z, _ in mine[k] if ' ' in z) for k in c}; most = max(full_said.values())
            boss = [k for k in c if ch[k]['lead'] >= 1]                  # Hyde is Steven, not his sister
            c = [k for k in (boss if len(boss) == 1 else c) if n > 4*sum(hits[z] for z, v in mine[k] if v >= 2 and ' ' not in z and z != a) and (len(boss) == 1 or full_said[k] >= max(3, .25*most))]
            if not c: continue
        k = max(c, key=weight.get)
        own_words = {w for m in {k, *ch[k]['names'], *ch[k]['t'], *ch[k]['alt'], *ch[k]['nick'], *nicks(k)} for w in re.findall(r"[\w’'-]+", m)}
        if ' ' not in a and n > 4 and sum(m for w, m in beside[a].items() if not any(o.startswith(w) for o in own_words) and w.lower().strip('.') not in TITLE) > .5*n: other.append(a); continue       # Fire Nation, Black Knights
        if own[a][k] < 2 and a not in own_words | {k} and len(re.findall(r'\b(?:[Aa]n?|[Tt]he) '+re.escape(a)+r'\b', text)) > .3*n: other.append(a); continue                     # "a Saiyan"
        if ' ' in a and own[a][k] == 1.8 and len(re.findall(r'\b(?:[Aa]n?|[Tt]he) '+re.escape(a)+r'\b', text)) > .3*n: other.append(a); continue                              # "the King of the Pirates"
        called[a] = k; ch[k]['lab'][a] += n; ch[k]['eps'] |= where[a]
    if other: log('words of other names: '+', '.join(f'{a} {hits[a]}' for a in sorted(other, key=lambda a: -hits[a])[:12]))
    ch = {k: c for k, c in ch.items() if len(c['eps']) >= 2 and sum(c['lab'].values()) >= 2 or k in stay and c['lab']}; full = {}
    for k in stay & set(ch): ch[k]['stay'] = True
    for k, c in ch.items():                                      # "Mike" is better shown as "Mike Hannigan"
        more = [n for n in c['names'] if len(ntok(k)) == 1 and set(ntok(k)) < set(ntok(n)) and len(n.split()) < 4 and n not in ch]; full[k] = min(more, key=len) if more else k
        more = [n for n in c['names'] if n in star and 1 < len(n.split()) and (len(n.split()) < len(k.split()) or len(n.split()) == len(k.split()) and bare(n) == bare(k)) and n not in ch]                     # "Stewie Griffin", not his birth certificate
        if k not in star and more: full[k] = min(more, key=len)
        z, m = max(((z, sum(c['lab'][y] for y in {z, re.sub(r'^The ', '', z), z.split()[0], *(set(z.split()) & set(force))})) for z in c['nick']), key=lambda v: v[1], default=('', 0))
        if m > .5*sum(c['lab'].values()) and z not in ch and z not in full.values(): full[k] = z                     # Homelander, not John
    for e in eps: e['cast'] = {full[k] for k in e['cast'] if k in ch}
    ch = {full[k]: c for k, c in ch.items()}; called = {a: full[k] for a, k in called.items() if k in full}
    log(f'{len(ch)} characters appear in the plots'); return ch, called

# ---------- 3. who is with whom ----------
def read_plots(eps, called, log):
    rx = re.compile(r'(?<!\w)('+'|'.join(re.escape(a) for a in sorted(called, key=len, reverse=True))+r')(?!\w|[\'’]t\b|\'?s? (?:Family|family|house|House)\b)')
    W, E, solo = collections.Counter(), collections.defaultdict(collections.Counter), collections.Counter()
    for i, e in enumerate(eps):
        sents = []
        for para in re.split(r'\n+', e['x']):
            sents += [{called[a] for a in rx.findall(s)} for s in END.split(para) if s.strip()]+[set()]
        for a, b in zip(sents, sents[1:]+[set()]):
            for k in a: solo[k] += 1
            damp = 1/max(1, (len(a)-1))**.7
            for p in itertools.combinations(sorted(a), 2): W[p] += damp; E[p][i] += damp
            for q in a-b:
                for y in b-a: p = tuple(sorted((q, y))); W[p] += .4/max(1, len(a)*len(b))**.5; E[p][i] += .4/max(1, len(a)*len(b))**.5
        named = {called[a] for a in rx.findall(e['x'])}
        for k in e['cast']:                                      # a credited guest belongs with the people this plot is about, not with the other guests
            for o in named-{k}: p = tuple(sorted((k, o))); W[p] += .5/len(named); E[p][i] += .5/len(named)
    log(f'{len(W)} pairs of people'); return W, E, solo

# ---------- true scene data (two shows) ----------
SCENES = {'friends': 'https://github.com/rfordatascience/tidytuesday/tree/master/data/2020/2020-09-08', 'game-of-thrones': 'https://github.com/jeffreylancaster/game-of-thrones'}
def scene_data(sl):
    """[(season, episode, {name: weight})] or None"""
    if sl == 'friends':
        rows = csv.DictReader(io.StringIO(get('https://raw.githubusercontent.com/rfordatascience/tidytuesday/master/data/2020/2020-09-08/friends.csv', binary=True).decode()))
        sc = collections.OrderedDict()
        for r in rows:
            if r['speaker'] in ('Scene Directions', '#ALL#', 'NA', ''): continue
            c = sc.setdefault((int(r['season']), int(r['episode']), int(r['scene'])), collections.Counter())
            for n in r['speaker'].split(' and '): c[n] += 1
        return [(s, e, c) for (s, e, _), c in sc.items()]
    if sl == 'game-of-thrones':
        d = get('https://raw.githubusercontent.com/jeffreylancaster/game-of-thrones/master/data/episodes.json')
        sec = lambda t: sum(int(x)*m for x, m in zip(t.split(':'), (3600, 60, 1)))
        return [(e['seasonNum'], e['episodeNum'], {c['name']: max(1, sec(s['sceneEnd'])-sec(s['sceneStart']))/30 for c in s['characters']}) for e in d['episodes'] for s in e['scenes']]

def scene_edges(sc, ch, eps, log):
    look = {}
    for k in sorted(ch, key=lambda k: len(ch[k]['eps'])):
        for n in [k, re.sub(r'\s*\(.*?\)$', '', k), *ch[k]['t']]: look[norm(n)] = k
    import difflib                                              # spellings differ between sources: "Rachel Green" / "Rachel Greene"
    time_on = collections.Counter()
    for _, _, c in sc:
        for n, v in c.items(): time_on[n] += v
    lost = []
    for n, _ in time_on.most_common(150):
        if norm(n) in look: continue
        m = difflib.get_close_matches(norm(n), list(look), 1, .88)
        t = set(ntok(n)); part = [k for k in ch if t and ntok(k) and (set(ntok(k)) <= t or t <= set(ntok(k)))]                      # "Lord Varys" / "Varys"
        if not part and t and sum(ntok(o)[:1] == ntok(n)[:1] for o in time_on) == 1: part = [k for k in ch if ntok(k)[:1] == ntok(n)[:1]]    # "Ramsay Snow" / "Ramsay Bolton"
        if m: look[norm(n)] = look[m[0]]
        elif len(part) == 1: look[norm(n)] = part[0]
        else: lost.append(n)
    log('not found in the plots, but in in the scene records (most screen time first): '+', '.join(lost[:12]))
    at = {(e['s'], e['e']): i for i, e in enumerate(eps)}
    W, E, solo, there = collections.Counter(), collections.defaultdict(collections.Counter), collections.Counter(), collections.defaultdict(set)
    for s, e, c in sc:
        w = collections.Counter()
        for n, v in c.items():
            if norm(n) in look: w[look[norm(n)]] += v
        damp = 1/max(1, len(w)-1)**.7; i = at.get((s, e))
        for k, v in w.items():
            solo[k] += v
            if i is not None: there[k].add(i)
        for p in itertools.combinations(sorted(w), 2):
            v = min(w[p[0]], w[p[1]])*damp; W[p] += v
            if i is not None: E[p][i] += v
    return W, E, solo, there

# ---------- 4/5. closeness and groups ----------
def closeness(W, keep, E, total):
    """Points shared, relative to how much each is around. A tie that only spans a sliver of the show counts for less,
    otherwise a one-arc rival looks closer to the lead than the best friend of 800 episodes."""
    T = collections.Counter()
    for (a, b), w in W.items():
        if a in keep and b in keep: T[a] += w; T[b] += w
    return {(a, b): w/math.sqrt(T[a]*T[b])*w/(w+1.5)*len(E[(a, b)])/(len(E[(a, b)])+.02*total) for (a, b), w in W.items() if a in keep and b in keep}

def groups(G, ch, lo=5, hi=8):
    """Louvain on closeness, nudged by being listed under the same heading (family, house, team).
    Distances never use the nudge; only colours do."""
    cc = collections.Counter(c for k in G for c in set(ch[k]['cats']) if not BORING.search(c)); N = len(G)
    cats = {k: {c for c in ch[k]['cats'] if 2 <= cc[c] <= .3*N} for k in G}
    for a, b, d in G.edges(data=True): d['c'] = d['s']*(1+.6*min(2, sum(1/math.log(1+cc[c]) for c in cats[a] & cats[b])))
    ids = list(G); ix = {k: i for i, k in enumerate(ids)}; runs = []
    for res in (.7, .8, .9, 1, 1.15, 1.3, 1.5):
        for seed in range(8): runs.append((res, nx.community.louvain_communities(G, weight='c', resolution=res, seed=seed)))
    def lab(c):
        a = np.zeros(len(ids), int)
        for j, m in enumerate(c):
            for k in m: a[ix[k]] = j
        return a
    from sklearn.metrics import adjusted_rand_score as ari
    L = [lab(c) for _, c in runs]; mod = [nx.community.modularity(G, c, weight='c') for _, c in runs]
    leads = sorted(ids, key=lambda k: -G.degree(k, weight='w'))[:12]; mates = {k: [ix[o] for o in sorted(G[k], key=lambda o: -G[k][o]['c'])[:4]] for k in leads}
    together = lambda l: float(np.mean([np.mean(l[mates[k]] == l[ix[k]]) for k in leads]))             # do the leads share a group with their closest people?
    target = min(hi, max(lo, lo+12*(max(mod)-.42))); best = None
    for i, (res, c) in enumerate(runs):
        big = sum(len(m) >= 3 for m in c); stab = np.mean([ari(L[i], L[j]) for j in range(len(runs)) if runs[j][0] == res and j != i])
        score = mod[i]+.3*stab-.08*abs(big-target)-.8*max(0, max(map(len, c))/len(ids)-.38)+.35*together(L[i])   # no single giant blob
        if best is None or score > best[0]: best = (score, c)
    def fold(c):                                                 # the smallest go to their closest neighbour
        comm = [set(m) for m in c]
        while len(comm) > hi or (len(comm) > 2 and min(map(len, comm)) < 3):
            m = min(comm, key=len); comm = [c for c in comm if c is not m]
            max(comm, key=lambda c: sum(G[a][b]['c'] for a in m for b in c if G.has_edge(a, b))/len(c)**.5).update(m)
        return comm
    comm = fold(best[1]); share = lambda c: max(map(len, c))/len(ids)
    if share(comm) > .5 and len(ids) > 25:                       # one group swallows the cast: look finer, and judge what is left after folding
        more = [fold(c) for c in [c for _, c in runs]+[nx.community.louvain_communities(G, weight='c', resolution=res, seed=seed) for res in (1.4, 1.6, 1.8, 2, 2.3) for seed in range(8)]]
        comm = max([comm]+more, key=lambda c: nx.community.modularity(G, c, weight='c')-.8*max(0, share(c)-.38)+.35*together(lab(c)))
    return sorted(comm, key=lambda m: -sum(G.degree(k, weight='w') for k in m))

BORING = re.compile(r'synopsis|overview|background|characters?$|^characters|males?$|females?$|stub|article|page|image|status|deceased|alive|living|season|episode|introduced|appear|main|minor|major|recurring|guest|supporting|by |need|with|article|canon|candidates|template|debut|height|born|age|class|individuals|humans?$|hair|eye|anime|manga|one[- ]time|adults|children|teen|relationship|who is|love interest|\\bmen$|\\bwomen$|gag|celebrit|\\bdivorc|mothers|fathers|parents|residents|antagonist|protagonist|villains?$|heroes$|users$|animals$|killers?$|kinslay|business|propriet|a to z|bullies|regents|^wards$|^protected|'
    # never group or label people by identity
    r'lgbt|gay|lesbian|bisexual|transgender|queer|christian|catholic|jew|muslim|hindu|buddhis|atheis|religio|african|asian|american|european|canadian|hispanic|latin|ethnic|\brace|nationalit|disab|alcohol|smoker|criminal|addict|overweight|immigrant|illness', re.I)
def short_name(k, ch):
    """What people actually call them, from the plots themselves: Quagmire, Luffy, Zoro."""
    import difflib
    full = re.sub(r'\s*\((?!.*\bJr).*?\)$', '', k); t = set(re.findall(r'\w+', full))
    if re.match(r'(Mrs|Mr|Ms|Miss)\b\.? \S+$', full) and any(o != k and bare(o)[-1] == bare(k)[-1] for o in ch): return full       # Mrs. Wolowitz is not Wolowitz
    lab = ch[k]['lab']; most = max(lab.values(), default=0)
    for l, n in lab.most_common(1):                              # Mike, Kim, Daya, Red
        nick = any(l in nicks(m) for m in {k, *ch[k]['names']})
        if n > .5*sum(lab.values()) and l.replace('.', '').isalpha() and l[0].isupper() and len(l) > 2 and (nick or l.lower() not in TITLE and any(bare(m)[0].startswith(l) or difflib.SequenceMatcher(None, bare(m)[0], l).ratio() > .85 for m in ch[k]['names'])): return l
        if n > .5*sum(lab.values()) and re.match(r"(Mrs|Mr|Miss|Ms)\.? [\w'’-]+$", l): return l                          # Mrs. Patmore
        if n > .6*sum(lab.values()) and (l in ch[k]['alt'] or l == full.split()[0]) and l[0].isupper(): return l            # Big Mom, L
        for z in full.split():                                   # Bakugo / Bakugou
            if n > .6*sum(lab.values()) and l.isalpha() and len(l) > 3 and z != l and difflib.SequenceMatcher(None, z, l).ratio() > (.8 if len(l) > 4 else .85): return z
    for l, n in lab.most_common(6):
        if n < .15*most: break                                   # Ice King, not Ice
        the = re.match(r'[Tt]he ', l); l = re.sub(r'^[Tt]he ', '', l)                  # the Smoking Man
        if the and full == 'The '+l: return full
        if l.lower() in TITLE:                                   # the Governor, but President Bartlet
            if not the or any(m > .15*most and set(re.findall(r'\w+', z)) < t and bare(z)[-1].lower() not in TITLE for z, m in lab.items()): continue
            return 'The '+l[0].upper()+l[1:]
        w = re.findall(r'\w+', l)
        if n >= 3 and l[:1].isupper() and len(l) < len(full) and len(l) > 2 and set(w) < t and l.lower() not in STOP and not re.search(r"(['’]s|,)$", l): return l
    first = full.split()[0].rstrip(',')
    return full if len(full.split()) < 4 and lab[first] < .15*most+1 or re.search(r"['’]s$", first) or first.lower().strip('.') in STOP or len(first) < 3 else first

def group_name(m, ch, G):
    top = sorted(m, key=lambda k: -G.degree(k, weight='w')); n = collections.Counter(c for k in m for c in ch[k]['cats']); allc = collections.Counter(c for k in ch for c in ch[k]['cats'])
    best = (0, None)
    for c, v in n.items():
        if BORING.search(c) or v < 3 or any(c not in ch[k]['cats'] for k in top[:2]): continue      # must fit the two leads
        f = 2*v/(len(m)+allc[c])
        if f > best[0]: best = (f, c)
    if best[0] >= .5: return re.sub(r'^(Members of|Category:)\s*(the )?|\s+members$', '', best[1], flags=re.I)
    short = lambda k: short_name(k, ch)
    return f'{short(top[0])} & {short(top[1])}' if len(top) > 1 else short(top[0])

# ---------- 6. layouts, avatars, output ----------
def spread(P, R, pad=1.12, it=400):
    P = P.copy(); n = len(P)
    for _ in range(it):
        D = P[:, None]-P[None]; d = np.hypot(D[..., 0], D[..., 1])+np.eye(n)*1e9; need = (R[:, None]+R[None])*pad; o = np.clip(need-d, 0, None)
        if o.max() < .5: break
        P += ((D/np.maximum(d, 1e-6)[..., None])*o[..., None]*.5).sum(1)*.6
    return P

def map_score(P, R, s, g):
    """(share of people whose closest person is among their 6 nearest on the map, same for the 25 strongest pairs within 8, pieces of land per group)"""
    n = len(P); D = np.hypot(*(P[:, None]-P[None]).transpose(2, 0, 1))+np.eye(n)*1e9; o = D.argsort(1); best = s.argmax(1)
    top = sorted(((s[i, j], i, j) for i in range(n) for j in range(i)), reverse=True)[:25]
    H = nx.Graph(); H.add_nodes_from(range(n)); H.add_edges_from((i, j) for i in range(n) for j in range(i) if g[i] == g[j] and D[i, j] < (R[i]+R[j])*1.3+62)
    return float(np.mean([best[i] in o[i, :6] for i in range(n)])), float(np.mean([j in o[i, :8] or i in o[j, :8] for _, i, j in top])), nx.number_connected_components(H)/len(set(g))

def layout(G, ids, comm, R, log):
    """Positions on the map. Tries several placements and keeps the one where close people really are close."""
    from sklearn.manifold import MDS, TSNE
    ci = {k: j for j, m in enumerate(comm) for k in m}; g = np.array([ci[k] for k in ids]); n = len(ids); size = math.sqrt((R**2).sum())*2.07
    s = np.array([[G[a][b]['s'] if G.has_edge(a, b) else 0 for b in ids] for a in ids]); L = np.where(s > 0, 1/np.maximum(s, 1e-4)**.5, np.inf)
    D = np.array(nx.floyd_warshall_numpy(nx.from_numpy_array(np.where(np.isfinite(L), L, 0)))); D[~np.isfinite(D)] = np.nanmax(D[np.isfinite(D)])*1.3
    D = D/np.median(D)*np.where(g[:, None] == g[None], .62, 1.12); np.fill_diagonal(D, 0); D = (D+D.T)/2
    def finish(X):
        X = X-np.median(X, 0); r = np.hypot(*X.T); X = X*(size/np.percentile(r, 85))
        r = np.hypot(*X.T); far = r > 1.2*size; X[far] *= ((1.2*size+(r[far]-1.2*size)*.1)/r[far])[:, None]       # pull stragglers in
        return spread(X, R, 1.3)
    M = MDS(2, dissimilarity='precomputed', n_init=2, max_iter=250, random_state=1).fit_transform(D)
    K = nx.kamada_kawai_layout(nx.complete_graph(n), dist={i: dict(enumerate(D[i])) for i in range(n)}, pos=dict(enumerate(M)), weight=None); K = np.array([K[i] for i in range(n)])
    tries = [K]+[TSNE(2, metric='precomputed', init=I/np.std(I[:, 0])*1e-2, perplexity=min(q, (n-1)/3.1), random_state=1, early_exaggeration=4, max_iter=700, learning_rate=60).fit_transform(D) for I in (K, M) for q in (4, 6, 8, 14)]
    done = [(map_score(P, R, s, g), P) for P in map(finish, tries)]; sc, P = max(done, key=lambda t: t[0][0]+t[0][1]-.25*(t[0][2]-1))
    log(f'map: {sc[0]:.0%} have their closest person nearby, {sc[1]:.0%} of the strongest pairs, {sc[2]:.2f} pieces of land per group'); return P, round(sc[0], 3)

def ntok(s):
    """The words of a name that tell people apart, without accents, nicknames and titles."""
    w = re.sub(r"[^a-z0-9 ]", '', re.sub(r'\s*\(.*?\)$|["\u201c].*?["\u201d]', '', unicodedata.normalize('NFKD', s.lower().replace('-', ' ')).encode('ascii', 'ignore').decode())).split()
    return [z for z in w if z not in TITLE and z not in ('the', 'of')] or [z for z in w if z != 'the']

def credits(meta, shows, title, log):
    """Pictures by character name, and who is credited in which episode. TVmaze, and AniList for anime."""
    pics, actor, who = {}, {}, dict(main=[], guest=collections.defaultdict(set), anime=[], alias={}, nophoto={}, stills={}, media=[])
    def keep(c):
        n = c['character']['name']
        if c['character'].get('image'): pics.setdefault(n, c['character']['image']['medium'])
        elif meta.get('type') != 'Animation' and not c.get('voice') and c['person'].get('image'): actor.setdefault(n, c['person']['image']['medium'])
        elif meta.get('type') != 'Animation': who['nophoto'].setdefault(n, c['person']['name'])
    for sid, _, offset in shows:
        for c in get(f'https://api.tvmaze.com/shows/{sid}/cast') or []:
            keep(c); who['main'].append(c['character']['name'])
        for s in get(f'https://api.tvmaze.com/shows/{sid}/seasons') or []:
            for e in get(f"https://api.tvmaze.com/seasons/{s['id']}/episodes", {'embed': 'guestcast'}) or []:
                if e.get('image'): who['stills'][(e['season']+offset, e['number'])] = e['image']['original']
                for c in [c for c in e.get('_embedded', {}).get('guestcast', []) if not c.get('self')]: keep(c); who['guest'][(e['season']+offset, e['number'])].add(c['character']['name'])
    if meta.get('type') == 'Animation' and meta.get('language') == 'Japanese':
        def ani(q, **v):
            f = CACHE/hashlib.md5(('anilist2 '+q+json.dumps(v, sort_keys=True)).encode()).hexdigest()
            if not f.exists():
                for _ in range(3):
                    turn('anilist', 2.2); r = S.post('https://graphql.anilist.co', json=dict(query=q, variables=v), timeout=30)      # 30 calls a minute
                    if r.status_code != 429: break
                    time.sleep(min(90, int(r.headers.get('retry-after') or 60)))
                if r.status_code != 200: log(f'AniList answered {r.status_code}, stopping there'); return None
                f.write_bytes(r.content)
            return json.loads(f.read_bytes())['data']
        for sh in [s for _, s, _ in shows]:
            m = ani('query($s:String){Page(perPage:5){media(search:$s,type:ANIME,format:TV,sort:SEARCH_MATCH){id}}}', s=HINTS.get(sh.lower(), {}).get('ani', sh))                 # later seasons are separate entries
            for mid in [z['id'] for z in (m or {'Page': {'media': []}})['Page']['media']][:3 if len(shows) > 1 else 5]:
                who['media'].append(mid)
                for pg in range(1, 5):
                    d = ani('query($i:Int,$p:Int){Media(id:$i){characters(page:$p,perPage:25,sort:FAVOURITES_DESC){pageInfo{hasNextPage} nodes{name{full alternative} image{large}}}}}', i=mid, p=pg)
                    if not d: break
                    d = d['Media']['characters']
                    for c in d['nodes']:
                        if '/default.' not in c['image']['large']: pics.setdefault(c['name']['full'], c['image']['large'])      # their "no image" sign
                        who['anime'].append(c['name']['full']); who['alias'][c['name']['full']] = [a.strip() for a in [re.sub(r'\s*[(（].*$', '', a or '') for a in c['name'].get('alternative') or []] if a and re.fullmatch(r"[A-Z][\w .'’-]{2,30}", a.strip()) and a.isascii()]
                    if not d['pageInfo']['hasNextPage']: break
    for sister in HINTS.get(title.lower(), {}).get('kin', []):       # the same people in another show, under the same full name; only pictures, not credits
        for c in cast_of(find_show(sister)['id']):
            if c['character'].get('image'): pics.setdefault(c['character']['name'], c['character']['image']['medium'])
    return pics, actor, who

def cast_of(sid):
    return (get(f'https://api.tvmaze.com/shows/{sid}/cast') or [])+[c for s in get(f'https://api.tvmaze.com/shows/{sid}/seasons') or [] for e in get(f"https://api.tvmaze.com/seasons/{s['id']}/episodes", {'embed': 'guestcast'}) or [] for c in e.get('_embedded', {}).get('guestcast', []) if not c.get('self')]

def shown(k):
    """A name the way the map writes it."""
    return re.sub(r'\s*\((?!.*\bJr).*?\)$|^(Off|Det|Ofc|Pvt|Cpl)\. ', '', k)

def NOFACE(sl):
    """Whose picture must not be shown: someone asked for that."""
    l = next((v['faces'] for k, v in SHOWS.items() if slug(k) == sl and 'faces' in v), None)
    return lambda n: l is not None and (not l or shown(n) in l)

def avatars(ch, ids, sl, credits, W, hint, drawn, log):
    from PIL import Image
    import difflib, pictures
    pics, actor, who = credits; own = set(pics); pics = {**actor, **pics}; mine = collections.Counter(w for k in ids for w in set(ntok(k)))
    @functools.lru_cache(None)
    def shelves(names):
        full = collections.defaultdict(list); single = collections.defaultdict(set)
        for n in names:
            t = ntok(n); full[' '.join(sorted(t))].append(n)
            for w in t: single[w].add(n)
        return full, single, {norm(n): n for n in reversed(names)}
    def find(k, among=pics):
        full, single, exact = shelves(tuple(among))
        if norm(k) in exact: return exact[norm(k)]
        for n in [k, *sorted(ch[k]['t']), *[l for l, _ in ch[k]['lab'].most_common(4)]]:      # same name, or another name of theirs
            t = ntok(n)
            if t and (len(t) > 1 or mine[t[0]] <= 1) and full.get(' '.join(sorted(t))): return full[' '.join(sorted(t))][0]
        t = set(ntok(k)); c = [n for w in t for n in single[w] if (set(ntok(n)) <= t or t <= set(ntok(n)))]                # one name inside the other, if unambiguous
        c = [n for n in dict.fromkeys(c) if len(ntok(n)) > 1 or mine[ntok(n)[0]] == 1]
        if len(c) == 1: return c[0]
        m = difflib.get_close_matches(norm(k), list(exact), 1, .9); return exact[m[0]] if m else None                              # "Greene" / "Green"
    off = NOFACE(sl); known = {k: (pics[n], 1 if n in own else 2, None, None) for k in ids for n in [None if off(k) or shown(k) in hint.get('pics', {}) or k in hint.get('pics', {}) else find(k)] if n}
    known.update(pictures.more(sys.modules[__name__], W, [k for k in ids if k not in known and not off(k)], hint, credits, find, log))
    seen = {}
    def one(k):
        if k not in known: return None
        u, kind, square, _ = known[k]
        try:
            if 'wikimedia' in u: turn('wikimedia', .5)
            im = Image.open(io.BytesIO(get(u, binary=True))).convert('RGBA'); own_square = square or hint.get('crop', {}).get(shown(k)); found = not own_square and shown(k) not in hint.get('crop', {}) and kind == 1 and drawn and pictures.head(im); bg = Image.new('RGBA', im.size, '#e9e6df'); bg.alpha_composite(im); im = bg.convert('RGB')
            w, h = im.size; q = min(w, h); x = (w-q)//2; y = int((h-q)*.12)
            if own_square: x, y, q = (round(v*w/100) for v in own_square); q = min(q, w, h); x = min(x, w-q); y = min(y, h-q)
            elif found: x, y, q = map(round, found)
            seen[shown(k)] = [u, kind, [round(100*v/w, 1) for v in (x, y, q)], 'hand' if own_square else 'head' if found else '']
            return im.crop((x, y, x+q, y+q)).resize((128, 128), Image.LANCZOS), kind
        except Exception as e: log(f'avatar {k}: {e!r}'[:160]); return None
    with ThreadPoolExecutor(3) as ex: got = [g or (None, 0) for g in ex.map(one, ids)]
    ims = [g[0] for g in got]; (CACHE/'crops').mkdir(exist_ok=True); put(CACHE/'crops'/f'{sl}.json', json.dumps(seen, ensure_ascii=False))
    cols = 10; sheet = Image.new('RGB', (cols*128, math.ceil(len(ids)/cols)*128), '#cfcabf')
    for i, im in enumerate(ims):
        if im: sheet.paste(im, (i % cols*128, i//cols*128))
    tmp = OUT/f'.{sl}.tmp'; sheet.save(tmp, 'WEBP', quality=74, method=6); tmp.replace(OUT/f'{sl}.webp')
    small = Image.new('RGB', (5*96, 96), '#cfcabf')                 # the five leads, for the home map
    for i, im in enumerate(ims[:5]):
        if im: small.paste(im.resize((96, 96), Image.LANCZOS), (i*96, 0))
    small.save(tmp, 'WEBP', quality=74, method=6); tmp.replace(OUT/f'{sl}.s.webp')
    log(f'{sum(im is not None for im in ims)}/{len(ids)} avatars; none for: '+', '.join(k for k, im in zip(ids, ims) if im is None)[:400]); return [g[1] for g in got], [[shown(k), *known[k][3]] for k, g in zip(ids, got) if g[1] and known[k][3]]

def spearman(x, y):
    from scipy.stats import spearmanr
    return float(spearmanr(x, y).statistic)

def build(name, cap=80, log=functools.partial(print, flush=True)):
    t0 = time.time(); hint = HINTS.get(name.lower(), {})
    title, meta, eps, shows = listing(name, hint, log); sl = slug(title); wp = wikipedia.Wikipedia(S, CACHE); listed = len(eps)
    pages = add_text(wp, eps, shows, log); pics, actor, who = credits(meta, shows, title, log); ch, called = people(wp, eps, shows, who, log); who['played'] = {} if meta.get('type') == 'Animation' else {n: v for _, sh, _ in shows for n, v in wikipedia.players(wp, HINTS.get(sh.lower(), {}).get('article', sh), HINTS.get(sh.lower(), {}).get('cast', [])).items()}; told = sum(len(e['x'].split()) > 25 for e in eps)
    W, E, solo = read_plots(eps, called, log); source, check = 'plots', None
    def choose(W, solo):
        r = sorted((k for k in ch if len(ch[k]['eps']) >= 2 and solo[k] >= 2 or ch[k].get('stay') and solo[k]), key=lambda k: -(solo[k]**.5*len(ch[k]['eps'])**.5)); late = [k for k in r[cap:] if ch[k].get('stay')]; return [k for k in r if k in late or k in r[:cap-len(late)]]
    keep = choose(W, solo); sc = scene_data(sl)
    if sc:
        W2, E2, solo2, there = scene_edges(sc, ch, eps, log)
        for k in ch: ch[k]['eps'] = there[k]
        k2 = choose(W2, solo2); both = [k for k in k2 if k in keep]
        A, B = closeness(W, set(both), E, len(eps)), closeness(W2, set(both), E2, len(eps)); prs = list(itertools.combinations(sorted(both), 2))
        near = []
        for k in both:
            o = [x for x in both if x != k]; f = lambda M: max(o, key=lambda x: M.get(tuple(sorted((k, x))), 0)); g3 = sorted(o, key=lambda x: -B.get(tuple(sorted((k, x))), 0))[:3]; near.append(f(A) in g3)
        check = dict(chars=len(both), rho=round(spearman([A.get(p, 0) for p in prs], [B.get(p, 0) for p in prs]), 3), top3=round(float(np.mean(near)), 3), chance=round(3/(len(both)-1), 3))
        log(f'CHECK plots vs true scenes: {check}'); W, E, solo, keep, source = W2, E2, solo2, k2, 'scenes'; told = len({(s, e) for s, e, _ in sc})
    C = closeness(W, set(keep), E, len(eps)); G = nx.Graph(); G.add_nodes_from(keep)
    rank = collections.defaultdict(list)
    for (a, b), s in C.items(): rank[a].append((s, b)); rank[b].append((s, a))
    near = {k: {b for _, b in sorted(v, reverse=True)[:7]} for k, v in rank.items()}     # keep each one's 7 strongest ties
    for (a, b), s in C.items():
        if b in near[a] or a in near[b]: G.add_edge(a, b, s=s, w=W[(a, b)])
    part = sorted(nx.connected_components(G), key=len, reverse=True); G = G.subgraph(set().union(*[c for c in part if len(c) > 3 or c is part[0]])).copy()
    for c in part[1:]:                                           # every season its own cast: keep them all, a hair's breadth of a tie holds the map together
        if len(c) > 3: G.add_edge(max(part[0], key=solo.get), max(c, key=solo.get), s=min(C.values())*.3, w=0, thin=True)
    ids = sorted(G, key=lambda k: -solo[k]); there = {w for k in ids for n in {k, *ch[k]['names'], *ch[k]['t'], *ch[k]['nick']} for w in ntok(n)}; gone = [n for n in dict.fromkeys(who['main'][:8]) if not re.match('Narrator|Additional', n) and ntok(n) and not there & set(ntok(n)[:1])]
    tiny = [n for n in dict.fromkeys(who['main'][:5]) if not re.match('Narrator|Additional', n) and n not in gone and min([i for i, k in enumerate(ids) if any(set(ntok(n)) <= set(ntok(m)) or set(ntok(m)) <= set(ntok(n)) for m in {k, *ch[k]['names'], *ch[k]['nick']} if ntok(m))] or [0]) > len(ids)*.4]
    if gone or tiny: log('LEADS MISSING: '+', '.join(gone)+'  SMALL: '+', '.join(tiny))
    comm = groups(G, ch); ci = {k: j for j, m in enumerate(comm) for k in m}
    mx = solo[ids[0]]; R = np.array([14+40*(solo[k]/mx)**.42 for k in ids]); pos, fit = layout(G, ids, comm, R, log); has, photos = avatars(ch, ids, sl, (pics, actor, who), wp, hint, meta.get('type') == 'Animation', log)
    seasons = sorted({e['s'] for e in eps}); ix = {k: i for i, k in enumerate(ids)}; nodes = []
    for i, k in enumerate(ids):
        cnt = collections.Counter(eps[j]['s'] for j in ch[k]['eps'])
        nodes.append(dict(n=shown(k), k=short_name(k, ch), g=ci[k], r=round(float(R[i]), 1), e=len(ch[k]['eps']), w=round(solo[k]), img=has[i], s=[cnt[s] for s in seasons], p=[round(float(v), 1) for v in pos[i]]))
    who = {}                                                     # two Walters: the bigger part keeps the short name, if the other has a longer one
    for n in nodes:
        k = next((c for c in (n['k'], n['n']) if c not in who), None)
        if k is None: k = n['k']; who[k]['k'] = who[k]['n']; who[who[k]['n']] = who[k]
        n['k'] = k; who[k] = n
    top = max(d['s'] for *_, d in G.edges(data=True)); links = []
    for a, b, d in sorted(G.edges(data=True), key=lambda x: -x[2]['s']):
        if d.get('thin'): continue
       
        p = tuple(sorted((a, b))); be = [eps[j] for j, _ in E[p].most_common(3)]
        links.append([ix[a], ix[b], max(.001, round(d['s']/top, 3)), len(E[p]) if source == 'scenes' else len(ch[a]['eps'] & ch[b]['eps']), [f"{x['lab']} {x['t']}" for x in be]])
    mod = nx.community.modularity(G, comm, weight='s')
    kind = hint.get('kind') or ('Anime' if meta.get('type') == 'Animation' and meta.get('language') == 'Japanese' else 'Animation' if meta.get('type') == 'Animation' else 'Comedy' if 'Comedy' in meta.get('genres', []) else 'Drama')
    out = dict(title=title, slug=sl, kind=kind, pages=pages, tvmaze=meta['url'], scenes=SCENES.get(sl), source=source, check=check, fit=fit, span=[min(eps, key=lambda e: e['s'])['sn'], max(eps, key=lambda e: e['s'])['sn']], photos=photos, episodes=told, listed=listed, seasons=len(seasons), modularity=round(mod, 3), groups=[group_name(m, {k: ch[k] for k in ids}, G) for m in comm], nodes=nodes, links=links)
    put(OUT/f'{sl}.json', json.dumps(out, ensure_ascii=False, separators=(',', ':')))
    if not os.environ.get('CAST_ATLAS_BATCH'): index()           # library.py does it once, at the end
    log(f'{title}: {len(nodes)} characters, {len(links)} ties, {len(comm)} groups, modularity {mod:.2f}, {time.time()-t0:.0f}s')
    for j, m in enumerate(comm): log(f"   [{out['groups'][j]}] "+', '.join(sorted(m, key=lambda k: ix[k])[:14]))
    print('SLUG', sl, flush=True); return out

def put(f, text):                                                # in one step, so nobody reads half a file
    import os
    t = f.with_name(f'.{f.name}.{os.getpid()}'); t.write_text(text); t.replace(f)

def index():
    """One small file with what the home map and the search need from every show."""
    L = []
    for f in sorted(OUT.glob('*.json')):
        if f.name == 'index.json': continue
        d = json.loads(f.read_text())
        L.append(dict(slug=d['slug'], title=d['title'], kind=d.get('kind', 'Drama'), episodes=d['episodes'], groups=d['groups'], who=[n['n'] for n in d['nodes']], aka={i: n['k'] for i, n in enumerate(d['nodes']) if n['k'].lower() not in n['n'].lower()},
                      m=[[round(n['p'][0]), round(n['p'][1]), n['r'], n['g'], n['img']] for n in d['nodes']]))
    order = ['Animation', 'Comedy', 'Drama', 'Anime']; L.sort(key=lambda s: (order.index(s['kind']), s['title']))
    from PIL import Image                                        # every show's lead in one picture, so the home map needs one request and not a hundred
    sheet = Image.new('RGB', (16*64, max(1, math.ceil(len(L)/16))*64), '#cfcabf')
    for i, s in enumerate(L):
        f = OUT/f"{s['slug']}.s.webp"
        if f.exists(): sheet.paste(Image.open(f).convert('RGB').crop((0, 0, 96, 96)).resize((64, 64), Image.LANCZOS), (i%16*64, i//16*64))
    t = OUT/f'.leads.{time.time_ns()}'; sheet.save(t, 'WEBP', quality=78, method=4); t.replace(OUT/'leads.webp')
    import share; put(OUT.parent/'credits.html', share.credits(share.shows()))
    put(OUT/'index.json', '[\n'+',\n'.join(json.dumps(s, ensure_ascii=False, separators=(',', ':')) for s in L)+'\n]')

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('show', nargs='+'); ap.add_argument('--chars', type=int, default=80); a = ap.parse_args()
    CACHE.mkdir(exist_ok=True); OUT.mkdir(parents=True, exist_ok=True)
    for s in a.show: build(s, a.chars)
