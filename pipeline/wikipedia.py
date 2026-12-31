"""Episode plots and characters from English Wikipedia (CC BY-SA). One request at a time, cached, as Wikipedia asks."""
import re, json, html, time, fcntl, hashlib, threading

norm = lambda s: re.sub(r'[^a-z0-9]', '', re.sub(r'\(.*?\)$', '', s.lower().replace('&', 'and')))
page = lambda t: (lambda u: u[:1].upper()+u[1:])(t.split('#')[0].strip().replace('_', ' '))
LINK = re.compile(r'\[\[([^\[\]|]+)(?:\|([^\[\]]*))?\]\]')

class Wikipedia:
    """Without a contact page in the client name, Wikimedia allows 10 requests a minute. Set GAP lower only with one."""
    API, GAP = 'https://en.wikipedia.org/w/api.php', 6.5
    def __init__(self, session, cache): self.http, self.cache, self.text, self.to = session, cache, {}, {}
    def ask(self, **p):
        p = dict(action='query', format='json', formatversion=2, **p); f = self.cache/hashlib.md5((self.API+json.dumps(p, sort_keys=True)).encode()).hexdigest()
        if f.exists(): return json.loads(f.read_bytes())
        for _ in range(6):
            with open(self.cache/'wikipedia.lock', 'a+') as lock:                      # builds running side by side share one queue
                fcntl.flock(lock, fcntl.LOCK_EX); lock.seek(0); last = float(lock.read() or 0); time.sleep(min(self.GAP, max(0, last+self.GAP-time.time())))
                r = self.http.get(self.API, params={**p, 'maxlag': 5}, timeout=60); lock.truncate(0); lock.write(str(time.time()))
            if r.status_code == 200 and 'error' not in r.json():
                if p.get('prop') != 'revisions': f.write_bytes(r.content)              # page texts are filed one by one instead
                return r.json()
            time.sleep(max(5, int(r.headers.get('retry-after') or 0)))
        raise RuntimeError(f'Wikipedia did not answer ({r.status_code})')
    def shelf(self, t): return self.cache/('wp_'+hashlib.md5(t.encode()).hexdigest())
    def keep(self, part, d):
        """Files every page of an answer on its own, under each name it was asked for."""
        q = d.get('query', {}); red = {r['from']: r['to'] for k in ('normalized', 'redirects') for r in q.get(k, [])}
        got = {g['title']: g['revisions'][0]['slots']['main'].get('content', '').replace('#invoke:', '') if 'revisions' in g else None for g in q.get('pages', []) if 'revisions' in g or g.get('missing') or g.get('invalid')}
        for t in part:
            f = t
            for _ in range(4): f = red.get(f, f)
            if f in got: self.shelf(t).write_text(json.dumps([f, got[f]]))
    def load(self, titles):
        titles = [t for t in dict.fromkeys(map(page, titles)) if t and t not in self.to]; ask = [t for t in titles if not self.shelf(t).exists()]
        if ask: self.fetch(ask)
        for t in titles:
            f, text = json.loads(self.shelf(t).read_text()) if self.shelf(t).exists() else (t, None); self.to[t] = f
            if text is not None: self.text[f] = text
    def fetch(self, ask):
        for i in range(0, len(ask), 50):
            part, cont = ask[i:i+50], {}
            while True:
                d = self.ask(prop='revisions', rvprop='content', rvslots='main', redirects=1, titles='|'.join(part), **cont); self.keep(part, d)
                if 'continue' not in d: break
                cont = d['continue']
    def __call__(self, t): self.load([t]); return self.text.get(self.to[page(t)])
    def search(self, q, n=5): return [r['title'] for r in self.ask(list='search', srsearch=q, srlimit=n).get('query', {}).get('search', [])]

class Pool:
    """Many shows reading Wikipedia at once: their page wishes are put together, so every request carries up to 50 pages."""
    def __init__(self, session, cache): self.w = Wikipedia(session, cache); self.want, self.cond, self.busy, self.sent = {}, threading.Condition(), 0, 0
    def member(self):
        pool = self
        class Member(Wikipedia):
            def fetch(self, ask):
                with pool.cond:
                    pool.want.update(dict.fromkeys(ask)); pool.busy -= 1; pool.cond.notify_all()
                    pool.cond.wait_for(lambda: not any(t in pool.want for t in ask)); pool.busy += 1
        return Member(self.w.http, self.w.cache)
    def run(self, jobs, log):
        """jobs: {name: function(wikipedia)}"""
        def one(name, f):
            try: f(self.member())
            except Exception as e: log(f'{name}: {e!r}'[:200])
            finally:
                with self.cond: self.busy -= 1; self.left.discard(name); self.cond.notify_all()
        self.busy, self.left = len(jobs), set(jobs)
        for j in jobs.items(): threading.Thread(target=one, args=j, daemon=True).start()
        while self.left or self.want:
            with self.cond:
                self.cond.wait_for(lambda: len(self.want) >= 50 or self.busy <= 0 and (self.want or not self.left), 20); part = list(self.want)[:50]
            if not part: continue
            try: self.w.fetch(part)
            except Exception as e: log(f'Wikipedia: {e!r}'[:200])
            self.sent += 1; log(f'batch {self.sent}: {len(part)} pages, {len(self.want)-len(part)} waiting, {len(self.left)} shows still reading')
            with self.cond:
                for t in part: self.want.pop(t, None)
                self.cond.notify_all()

def tidy(x):
    x = re.sub(r'<!--.*?-->|<ref[^>/]*/>|<ref.*?</ref>|<gallery.*?</gallery>', ' ', x, flags=re.S)
    x = re.sub(r'\{\{(?:nihongo|lang|transl|nowrap|visible anchor|vanchor|anchor)[^{}|]*\|(?:\w\w\|)?([^{}|]*)[^{}]*\}\}', r'\1', x, flags=re.I); n = 1
    while n: x, n = re.subn(r'\{\{[^{}]*\}\}', ' ', x)
    return html.unescape(re.sub(r"'{2,}|<[^>]+>", '', x))

def templates(x, name):
    """Every {{name ...}} in the text, as {field: value}. Counts braces, so nested templates are fine."""
    for m in re.finditer(r'\{\{\s*(?:%s)[^|{}]*' % name, x, re.I):
        d = 0; i = m.start()
        while i < len(x):
            if x[i:i+2] == '{{': d += 1; i += 2
            elif x[i:i+2] == '}}':
                d -= 1; i += 2
                if not d: break
            else: i += 1
        body = x[m.end():i-2]; f = {}; depth = 0; cur = ''
        for tok in re.split(r'(\{\{|\}\}|\[\[|\]\]|\|)', body)+['|']:
            if tok in ('{{', '[['): depth += 1
            elif tok in ('}}', ']]'): depth -= 1
            if tok == '|' and depth <= 0:
                k, _, v = cur.partition('='); f[k.strip().lower()] = v.strip(); cur = ''
            else: cur += tok
        yield f

def rows_of(x, src):
    for f in templates(x, r'(?:Japanese )?Episode list|Television episode'):
        raw = f.get('title') or f.get('englishtitle') or f.get('rtitle') or ''; l = LINK.search(raw); s = f.get('shortsummary', '')
        if raw or s: yield dict(title=tidy(l[2] or l[1] if l else raw).strip(' "'), text=s, link=page(l[1]) if l else None, n=(re.findall(r'\d+', f.get('episodenumber', '')) or [''])[0], page=src)

def episode_tables(W, title):
    """Every episode row from the show's episode list, its season pages, or its own article."""
    bare = re.sub(r'^(the) ', '', title, flags=re.I); first = [f'List of {title} episodes', f'List of {bare} episodes', title, f'{title} (TV series)', f'{title} (American TV series)']; W.load(first+character_pages(title))
    start = [t for t in first[:2] if W(t)][:1] or [t for t in first[2:] if W(t) and re.search(r'infobox television', W(t), re.I)][:1] or [t for t in W.search(f'List of {title} episodes', 3) if norm(title) in norm(t)][:1]
    if start: title = re.sub(r'^List of | episodes.*$| \((American |British )?TV series\)$', '', W.to[page(start[0])]); bare = re.sub(r'^the ', '', title, flags=re.I)       # Wikipedia's own spelling
    seen, rows, todo = set(), [], start
    for _ in range(3):
        W.load(todo); nxt = []
        for t in todo:
            t = W.to[page(t)]; x = W.text.get(t)
            if not x or t in seen: continue
            seen.add(t); rows += rows_of(x, t)
            sub = re.findall(r'\{\{\s*:\s*([^|{}\n]+)\}\}', x)+[p for m in re.findall(r'\{\{\s*(?:Main|See also|Further)[^|{}]*\|([^{}]+)\}\}', x, re.I) for p in m.split('|')]+[a for a, _ in LINK.findall(x)]
            nxt += [s for s in map(page, sub) if ':' not in s.replace(title, '') and re.search(r'season|series|episodes', s, re.I) and norm(bare)[:14] in norm(re.sub(r'\(|\)', '', s)) and not re.search(r'award|soundtrack|cast|production|film|video|character|home media|discograph', s, re.I)]
        todo = list(dict.fromkeys(nxt))[:60]
    best = {}
    for r in rows:                                                # the same episode is often on two pages: keep the longer text
        k = norm(r['title']) or r['n']
        if k not in best or len(r['text']) > len(best[k]['text']): best[k] = {**r, 'link': r['link'] or best.get(k, {}).get('link')}
    return list(best.values())

def add_plots(W, rows):
    """Episodes with their own article have a longer plot there."""
    W.load([r['link'] for r in rows if r['link']])
    for r in rows:
        m = re.search(r'\n==\s*(?:Plot|Synopsis|Plot summary|Summary|Story)\s*==(.*?)(?=\n==[^=]|\Z)', W(r['link']) or '', re.S) if r['link'] else None
        if m: r['text'] += '\n'+m[1]

character_pages = lambda t: [f'List of {t} characters', f'Characters of {t}', f'List of characters in {t}', f'List of recurring {t} characters', f'List of {t} main characters']
GENERIC = re.compile(r'^(the )?(main|recurring|minor|major|supporting|other|additional|guest|secondary|background|notable|overview|cast|characters?|see also|references?|notes?|external|further|creation|reception|introduc|season|series|appear|concept|conception|development|merch|animals?$|families|family$|voice|table|key|sources|works|citations|humans?$|protagonists?|antagonists?|villains?|allies|friends$|students?$|staff$|adults$|children$)|season|episode|appearing|appearances| arc$|^\d', re.I)
PLAYED = re.compile(r'voiced by|portrayed by|played by|portrayed in|voice[sd]? (?:actor|actress)|\{\{\s*(?:voiced|portrayed)', re.I)
ACTOR = re.compile(r"(?<!voice )\b(?i:portrayed|played)(?: \w+ly)?(?: as an? \w+)? by:?\s+(?:actor |actress |'')*(\[\[[^\[\]]+\]\]|[A-Z][\w.'’-]+(?: (?:[A-Z][\w.'’-]+|de|van|von|la|del)){1,3})")
def players(W, title, extra=()):
    """{name: actor}, where a character page says who plays them."""
    out = {}
    for t in dict.fromkeys(filter(None, (W.to.get(page(p)) for p in [*character_pages(title), *extra]))):
        x = W.text.get(t, ''); found = list(re.finditer(r"^(={2,6})\s*(.*?)\s*\1\s*$|^[;*:]*\s*(?:\'\'\')(.{2,60}?)(?:\'\'\')|^;\s*([^:\n]{2,60})", x, re.M))
        for m, end in zip(found, [n.start() for n in found[1:]]+[len(x)]):
            v = ACTOR.search(x[m.start():min(end, m.start()+500)]); name = re.sub(r'\s*\(.*?\)\s*$', '', tidy(LINK.sub(lambda l: l[2] or l[1], m[2] or m[3] or m[4]))).strip(' ":,')
            if v and name: actor = re.sub(r'\s*\(.*?\)$', '', v[1].strip('[]').split('|')[-1]).strip(); out.setdefault(name, actor) if len(actor.split()) > 1 and actor[0].isupper() else None
    return out

def heading_people(W, title, known, extra=()):
    """{name: ([headings above it], does its entry say who plays it?)} from the character pages."""
    out = {}
    for t in dict.fromkeys(filter(None, (W.to.get(page(p)) for p in [*character_pages(title), *extra]))):
        x, path = W.text.get(t, ''), {}; found = list(re.finditer(r'^(={2,6})\s*(.*?)\s*\1\s*$|^[;*:]*\s*(?:\'\'\')(.{2,60}?)(?:\'\'\')|^;\s*([^:\n]{2,60})', x, re.M))
        for m, end in zip(found, [n.start() for n in found[1:]]+[len(x)]):
            name = re.sub(r'\s*\(.*?\)\s*$', '', tidy(LINK.sub(lambda l: l[2] or l[1], re.sub(r'\{\{\s*anchor[^{}]*\}\}|<span[^>]*>\s*</span>', '', m[2] or m[3] or m[4], flags=re.I)))).strip(' ":,'); above = [v for k, v in path.items() if not m[1] or k < len(m[1])]
            if m[1]: path = {k: v for k, v in path.items() if k < len(m[1])}; path[len(m[1])] = name
            if name and name[0].isupper() and len(name.split()) < 6 and not GENERIC.search(name):
                old = out.get(name, ([], False)); out[name] = (old[0]+[a for a in above if a and a != name and not GENERIC.search(a)], old[1] or bool(PLAYED.search(x[m.start():min(end, m.start()+350)])))
            if m[1] and name and not known(name) and not GENERIC.search(name):        # a section about a crew or family links its members
                for a, b in LINK.findall(x[m.end():min(end, m.end()+2500)]):
                    n = re.sub(r'\s*\(.*?\)$', '', a.split('#')[0]).strip()
                    if known(n) and n != name: old = out.get(n, ([], False)); out[n] = (old[0]+[name], old[1])
    return out
