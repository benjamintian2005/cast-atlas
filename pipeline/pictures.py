"""Pictures for people TVmaze has none of. In this order: what shows.json says (pics), a sister show (kin), AniList by name for anime,
and for live action a free photo of the actor from Wikipedia. Free photos come with their author and licence, for the credits.

In shows.json   "kin": ["The Cleveland Show"]                      look for their pictures there too
                "pics": {"Jake the Dog": "Jake",                   the name TVmaze uses
                         "Donald Trump": {"real": "Donald Trump"}, a real person: their photo from that Wikipedia page
                         "Skeptic": {"anilist": 160444}, a character by their number there, when the spelling differs
                         "Smith Jerrod": {"actor": "Jason Lewis"}, who plays them, when the credits do not say. Add "id" (their number on TVmaze) or
                                                                   "file" (a free photo on Wikimedia Commons) when several people have that name
                         "Jet": {"still": [1, 10, 40, 5, 30]}}     season, episode, and a square in that episode's still: left, top, width, in % of its width"""
import hashlib, html, json, re, time

NAME = re.compile(r'\bact(or|ress)\b|\bcomedian|\bperformer', re.I)

def free_photos(W, cache, titles, actors):
    """Wikipedia's lead photos, only those anyone may use, by page title. For actors the page has to be about one: names are shared."""
    f = lambda t: cache/('photo_'+hashlib.md5(f'{t}|{actors}'.encode()).hexdigest()); todo = [t for t in dict.fromkeys(titles) if not f(t).exists()]
    for i in range(0, len(todo), 50):
        part = todo[i:i+50]; q = W.ask(prop='pageimages|description', piprop='name', pilicense='free', pilimit=50, redirects=1, titles='|'.join(part))['query']; to = {r['from']: r['to'] for k in ('normalized', 'redirects') for r in q.get(k, [])}
        page = {p['title']: p for p in q['pages']}; got = {}
        for t in part:
            e = t
            for _ in range(3): e = to.get(e, e)
            p = page.get(e, {})
            if p.get('pageimage') and (not actors or NAME.search(p.get('description') or '')): got[t] = 'File:'+p['pageimage'].replace('_', ' ')
        info = {}
        if got:
            for p in W.ask(prop='imageinfo', iiprop='url|extmetadata', iiurlwidth=330, titles='|'.join(sorted(set(got.values()))))['query']['pages']:
                if not p.get('imageinfo'): continue
                x = p['imageinfo'][0]; m = x.get('extmetadata', {}); text = lambda k: re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', m.get(k, {}).get('value', '')))).strip()
                info[p['title']] = dict(url=x.get('thumburl') or x['url'], page=x['descriptionurl'], by=text('Artist')[:90] or 'unknown author', licence=text('LicenseShortName') or 'free licence')
        for t in part: f(t).write_text(json.dumps(info.get(got.get(t))))
    out = {t: json.loads(f(t).read_text()) for t in dict.fromkeys(titles)}
    return {t: p and {**p, 'url': p['url'].split('?')[0]} for t, p in out.items()}

def file_photo(W, cache, name):
    """One photo on Wikimedia Commons, with its author and licence."""
    f = cache/('file_'+hashlib.md5(name.encode()).hexdigest())
    if not f.exists():
        p = W.ask(prop='imageinfo', iiprop='url|extmetadata', iiurlwidth=330, titles='File:'+name)['query']['pages'][0]; x = (p.get('imageinfo') or [None])[0]
        text = lambda k: re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', x.get('extmetadata', {}).get(k, {}).get('value', '')))).strip()
        f.write_text(json.dumps(x and dict(url=(x.get('thumburl') or x['url']).split('?')[0], page=x['descriptionurl'], by=text('Artist')[:90] or 'unknown author', licence=text('LicenseShortName') or 'free licence')))
    return json.loads(f.read_text())

ANI = 'query($s:String){Page(perPage:10){characters(search:$s){name{full alternative} image{large} media(perPage:25){nodes{id}}}}}'
def anilist(B, name, shows):
    """The character of that name, if they are in one of these AniList entries."""
    f = B.CACHE/hashlib.md5(('anilist2 '+ANI+name).encode()).hexdigest()
    if not f.exists():
        B.turn('anilist', 2.2); r = B.S.post('https://graphql.anilist.co', json=dict(query=ANI, variables={'s': name}), timeout=30)
        if r.status_code == 429: time.sleep(min(90, int(r.headers.get('retry-after') or 60))); return anilist(B, name, shows)
        if r.status_code != 200: return None
        f.write_bytes(r.content)
    key = lambda s: B.norm(re.sub(r'\s*[(（].*$', '', s or ''))
    for c in json.loads(f.read_bytes())['data']['Page']['characters']:
        if {m['id'] for m in c['media']['nodes']} & set(shows) and key(name) in map(key, [c['name']['full'], *c['name']['alternative']]) and 'default' not in c['image']['large']: return c['image']['large']

def anilist_one(B, number):
    f = B.CACHE/f'anilist_character_{number}'
    if not f.exists():
        B.turn('anilist', 2.2); r = B.S.post('https://graphql.anilist.co', json=dict(query='query($i:Int){Character(id:$i){image{large}}}', variables={'i': number}), timeout=30)
        if r.status_code == 429: time.sleep(min(90, int(r.headers.get('retry-after') or 60))); return anilist_one(B, number)
        if r.status_code != 200: return None
        f.write_bytes(r.content)
    u = json.loads(f.read_bytes())['data']['Character']['image']['large']; return None if 'default' in u else u

def more(B, W, missing, hint, credits, find, log):
    """{name: (address, kind, square, credit)}   kind 1: the character, 2: their actor, 3: the real person."""
    pics, actor, who = credits; out = {}; say = hint.get('pics', {}); real = {k: v['real'] for k, v in say.items() if isinstance(v, dict) and 'real' in v}
    photo = free_photos(W, B.CACHE, sorted(real.values()), False) if real else {}
    cast = {k: v for k, v in say.items() if isinstance(v, dict) and 'actor' in v}; free = free_photos(W, B.CACHE, sorted(v['actor'] for v in cast.values()), True) if cast else {}
    def player(v):
        if 'file' in v: p = file_photo(W, B.CACHE, v['file']); return p and (p['url'], 2, v.get('square'), [v['actor'], p['by'], p['licence'], p['page']])
        same = [r['person'] for r in B.get('https://api.tvmaze.com/search/people', {'q': v['actor']}) or [] if B.norm(r['person']['name']) == B.norm(v['actor']) and v.get('id') in (None, r['person']['id'])]
        if len(same) == 1 and same[0].get('image'): return same[0]['image']['medium'], 2, None, None
        p = free.get(v['actor']); return p and (p['url'], 2, v.get('square'), [v['actor'], p['by'], p['licence'], p['page']])
    for k in missing:
        v = next((v for n, v in say.items() if n in (k, B.shown(k))), None)
        if isinstance(v, str) and (v in pics or v in actor): out[k] = (pics.get(v) or actor[v], 1 if v in pics else 2, None, None)
        elif isinstance(v, str): log(f'no picture under the name {v}')
        elif v and 'real' in v and photo.get(v['real']): p = photo[v['real']]; out[k] = (p['url'], 3, v.get('square'), [v['real'], p['by'], p['licence'], p['page']])
        elif v and 'actor' in v:
            p = player(v)
            if p: out[k] = p
            else: log(f"no picture of {v['actor']} for {k}")
        elif v and 'anilist' in v:
            u = anilist_one(B, v['anilist'])
            if u: out[k] = (u, 1, None, None)
            else: log(f"no picture on AniList under {v['anilist']} for {k}")
        elif v and 'still' in v:
            s, e, *square = v['still']; u = who['stills'].get((s, e))
            if u: out[k] = (u, 1, square, None)
            else: log(f'no still of S{s}E{e} for {k}')
    if who['media']:
        for k in missing:
            u = k not in out and anilist(B, B.shown(k), who['media'])
            if u: out[k] = (u, 1, None, None)
    acted = {k: who['nophoto'][n] for k in missing if k not in out for n in [find(k, who['nophoto'])] if n}
    said = who.get('played') or {}                               # the character page names the actor, but TVmaze does not have them under this show
    for k in missing:
        n = k not in out and k not in acted and said and find(k, said)
        if not n: continue
        p = next((r['person'] for r in B.get('https://api.tvmaze.com/search/people', {'q': said[n]}) or [] if B.norm(r['person']['name']) == B.norm(said[n]) and r['person'].get('image')), None)
        if p: out[k] = (p['image']['medium'], 2, None, None)
        else: acted[k] = said[n]
    if acted:
        photo = free_photos(W, B.CACHE, sorted(set(acted.values())), True)
        for k, a in acted.items():
            p = photo.get(a)
            if p: out[k] = (p['url'], 2, None, [a, p['by'], p['licence'], p['page']])
    return out

def head(im):
    """Where the head is on a whole figure drawn on white: (left, top, width) in pixels, or None if the picture is something else, such as a portrait."""
    import numpy as np
    w, h = im.size; a = np.asarray(im.convert('RGBA')).astype(int); edge = np.concatenate([a[:max(2, h//50)].reshape(-1, 4), a[:h//2, :2].reshape(-1, 4), a[:h//2, -2:].reshape(-1, 4)])
    if (edge[:, 3] < 40).mean() > .6: on = a[..., 3] > 90
    else:
        c = np.median(edge[:, :3], 0)
        even = (abs(edge[:, :3]-c).max(1) < 14).mean()
        if even < (.8 if c.min() > 235 else .97): return None                # there is scenery behind them
        on = abs(a[..., :3]-c).max(2) > 22
    rows = on.sum(1); body = np.nonzero(rows > max(2, .012*w))[0]
    if len(body) < .3*h: return None
    top, end = body[0], body[-1]; tall = end-top+1; q = min(w, h); low = int((h-q)*.12)
    if (edge[:, 3] >= 40).mean() > .4 and c.min() < 236: return ((w-q)/2, min(top-.08*q, h-q), q) if top-.08*q > low+.05*q else None        # a plain colour: only move down to where they are
    def run(y, x):                                               # the stretch of figure around column x; small gaps do not count
        z = np.nonzero(on[y])[0]
        if not len(z): return None
        parts = np.split(z, np.nonzero(np.diff(z) > .03*w)[0]+1); p = min(parts, key=lambda p: 0 if p[0] <= x <= p[-1] else min(abs(p[0]-x), abs(p[-1]-x))); return p[0], p[-1]
    x = np.nonzero(on[top:top+max(3, tall//25)].any(0))[0].mean(); spans = []
    for y in range(top, end+1):
        r = run(y, x)
        if r is None: break
        spans.append(r); x = .8*x+.2*(r[0]+r[1])/2 if len(spans) < tall/8 else x
    wide = np.array([b-a+1 for a, b in spans], float)
    if len(wide) < 20: return None
    k = max(3, tall//60); wide = np.convolve(np.pad(wide, k, 'edge'), np.ones(2*k+1)/(2*k+1), 'valid')[:len(wide)]; neck = None; most = 0
    for y in range(len(wide)):                                   # a neck: clearly narrower than the head above it, and the shoulders below are wider again
        most = max(most, wide[y])
        if y > .07*tall and wide[y] < .72*most and wide[y] <= wide[y:y+tall//10+1].min()+1 and wide[y:y+tall//4+1].max() > 1.35*wide[y]: neck = y; break
        if y > .55*tall: break
    high = neck if neck else .2*tall if tall > 2.1*np.percentile(wide, 80) else None
    if not high: return None
    part = spans[:max(4, int(high))]; s = part[int(len(part)*.55)]; mid = (s[0]+s[1])/2
    side = max(high*1.35, 1.2*np.percentile([b-a+1 for a, b in part], 85), .25*q, min(q, 64))
    if side < .62*q: return min(max(0, mid-side/2), w-side), min(max(0, top-.08*side), h-side), side
    return ((w-q)/2, max(0, top-.03*q), q) if top < low else None              # near enough as it is, but do not cut the hair off
