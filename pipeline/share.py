#!/usr/bin/env python3
"""Makes the public site, ready to put online:  python3 pipeline/share.py --address https://example.com   ->   dist/

site/ works anywhere, with one page for everything. Here every show and every character gets an address, a title, a text and a preview picture
of their own, because whatever makes a preview of a link never runs the map itself. Look at the result with  python3 serve.py dist"""
import argparse, hashlib, html, http.server, io, json, os, pathlib, re, shutil, subprocess, sys, tempfile, threading, time, unicodedata, urllib.parse

ROOT = pathlib.Path(__file__).resolve().parent.parent; SITE, DIST, KEPT = ROOT/'site', ROOT/'dist', ROOT/'cache'/'cards'
REPO = 'https://github.com/benjamintian2005/cast-atlas'
QUALITY = 40                                                     # of the preview pictures; they take up the most room, and free hosting stops at 100 MB
LEADS = 3                                                        # characters per show with a preview picture of their own; the rest use their show's
SEAS = ['Comedy', 'Drama', 'Animation', 'Anime']
esc = lambda s: html.escape(str(s), quote=True)
count = lambda n, w: f"{n:,} {w}{'' if n == 1 else 's'}"
both = lambda l: ' and '.join([', '.join(l[:-1]), l[-1]]) if len(l) > 1 else ''.join(l)

def idents(names):
    """The same addresses as idents() in app.js."""
    seen, out = set(), []
    for i, n in enumerate(names):
        s = re.sub(r"[\u0300-\u036f']", '', unicodedata.normalize('NFKD', n)).lower(); s = re.sub('^-|-$', '', re.sub('[^a-z0-9]+', '-', s)) or f'p{i}'
        if s in seen: s += f'-{i}'
        seen.add(s); out.append(s)
    return out

def shows():
    L = [json.loads(f.read_text()) for f in sorted((SITE/'data').glob('*.json')) if f.name != 'index.json']
    for d in L:
        d['ids'] = idents([n['n'] for n in d['nodes']]); d['near'] = [[] for _ in d['nodes']]
        for a, b, s, e, _ in d['links']: d['near'][a].append((s, b)); d['near'][b].append((s, a))
        for v in d['near']: v.sort(key=lambda x: -x[0])
    return L

# ---------- preview pictures ----------
def small(png):
    """The drawing as a small JPEG. Every site that shows link previews can read one, and most of them squeeze it again anyway."""
    from PIL import Image
    f = io.BytesIO(); Image.open(io.BytesIO(png)).convert('RGB').save(f, 'JPEG', quality=QUALITY, optimize=True, progressive=True); return f.getvalue()

def chrome():
    for c in [os.environ.get('CHROME', ''), '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', 'google-chrome', 'chromium', 'chromium-browser']:
        if c and shutil.which(c): return shutil.which(c)
    sys.exit('The preview pictures need Chrome. Set CHROME to where it is.')

def cards(L, lanes):
    """Draws what changed since last time, in a few browsers side by side."""
    KEPT.mkdir(parents=True, exist_ok=True); made = KEPT/'made.json'; old = json.loads(made.read_text()) if made.exists() else {}
    code = b''.join(p.read_bytes() for p in [SITE/'app.js', SITE/'geo.js', SITE/'style.css', ROOT/'pipeline'/'card.js'])+b'%d' % QUALITY; now, jobs = {}, []
    for d in L:
        sheet = SITE/'data'/f"{d['slug']}.webp"; now[d['slug']] = hashlib.sha1(code+(SITE/'data'/f"{d['slug']}.json").read_bytes()+(sheet.read_bytes() if sheet.exists() else b'')).hexdigest()
        want = [[d['slug'], d['slug'], '']]+[[f"{d['slug']}/{i}", d['slug'], i] for i in d['ids'][:LEADS]]
        if old.get(d['slug']) != now[d['slug']] or not all((KEPT/f'{n}.jpg').exists() for n, *_ in want): jobs.append(want)
    now['home'] = hashlib.sha1(code+(SITE/'data'/'index.json').read_bytes()+(SITE/'data'/'leads.webp').read_bytes()).hexdigest()
    if old.get('home') != now['home'] or not (KEPT/'home.jpg').exists(): jobs.insert(0, [['home', '', '']])
    todo = [[j for w in jobs[i::lanes] for j in w] for i in range(lanes)]; todo[0].sort(key=lambda j: j[0] == 'home'); todo = [t for t in todo if t]; left = len(todo); bad, got, end = [], set(), threading.Event(); lock = threading.Lock()
    if not todo: return
    page = (SITE/'index.html').read_text().replace('<html lang="en">', '<html lang="en" data-theme="light">').replace('<script src="d3', '<script src="card.js"></script><script src="d3')
    class H(http.server.SimpleHTTPRequestHandler):
        def ok(self, b=b'', t='application/json'): self.send_response(200); self.send_header('Content-Type', t); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_GET(self):
            p = self.path.split('/', 2)                          # /<lane>/...
            if len(p) < 3 or not p[1].isdigit(): return self.send_error(404)
            if p[2] == '': return self.ok(page.encode(), 'text/html; charset=utf-8')
            if p[2] == 'jobs': return self.ok(json.dumps(todo[int(p[1])]).encode())
            if p[2] == 'card.js': return self.ok((ROOT/'pipeline'/'card.js').read_bytes(), 'text/javascript')
            self.path = '/'+p[2]; super().do_GET()
        def do_POST(self):
            nonlocal left
            b = self.rfile.read(int(self.headers.get('Content-Length', 0))); u = urllib.parse.urlparse(self.path); what = u.path.split('/')[-1]; b = small(b) if what == 'save' else b
            with lock:
                if what == 'save':
                    n = urllib.parse.parse_qs(u.query)['name'][0]; f = KEPT/f'{n}.jpg'; f.parent.mkdir(exist_ok=True); f.write_bytes(b); got.add(n)
                    if len(got) % 100 == 0: print(f'  {len(got)} pictures', flush=True)
                elif what in ('fail', 'stop'): bad.append(b.decode())
                if what in ('stop', 'done'): left -= 1
                if left <= 0: end.set()
            self.ok()
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), lambda *a: H(*a, directory=SITE)); threading.Thread(target=srv.serve_forever, daemon=True).start(); run = []; tmp = tempfile.mkdtemp()
    print(f'drawing {sum(map(len, todo))} preview pictures', flush=True)
    try:
        for i in range(len(todo)):
            run.append(subprocess.Popen([chrome(), '--headless=new', f'--user-data-dir={tmp}/{i}', '--no-first-run', '--hide-scrollbars', '--window-size=800,420', f'http://127.0.0.1:{srv.server_port}/{i}/'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        seen, t = 0, time.time()
        while not end.wait(2):
            if len(got) != seen: seen, t = len(got), time.time()
            elif time.time()-t > 25: bad.append('the browser went quiet'); break
    finally:
        for p in run: p.terminate()
        for p in run: p.wait()
        srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
    for w in jobs:
        if all(n in got for n, *_ in w): old[w[0][0]] = now[w[0][0]]
    made.write_text(json.dumps(old)); lost = [n for t in todo for n, *_ in t if n not in got]
    if bad or lost: sys.exit(f"{len(lost)} pictures are missing, nothing was changed. {'; '.join(bad[:5])}")

# ---------- pages ----------
def head(at, title, text, card, alt, address, root):
    url = f'{address}{at}'; pic = f'{address}cards/{card}.jpg'
    return f'''<base href="{esc(root)}"><title>{esc(title)} · Cast Atlas</title>
<meta name="description" content="{esc(text)}"><link rel="canonical" href="{esc(url)}">
<meta property="og:type" content="website"><meta property="og:site_name" content="Cast Atlas"><meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(text)}"><meta property="og:url" content="{esc(url)}">
<meta property="og:image" content="{esc(pic)}"><meta property="og:image:width" content="800"><meta property="og:image:height" content="420"><meta property="og:image:alt" content="{esc(alt)}"><meta name="twitter:card" content="summary_large_image">'''

def show_text(d):
    a, b, *_ = next((l for l in d['links'] if l[3] >= 5), d['links'][0]); N = d['nodes']
    return f"{count(len(N), 'character')} from {count(d['episodes'], 'episode')}, placed by who spends time together. Closest pair: {N[a]['k']} and {N[b]['k']}."
def person_text(d, i):
    n = d['nodes'][i]; near = [d['nodes'][j]['n'] for _, j in d['near'][i][:3]]
    return f"Closest to {both(near)}. "+(f"In {count(n['e'], 'episode')} of {d['title']}." if d['source'] == 'scenes' else f"Named or credited in {count(n['e'], 'episode')} of {d['title']}.")

def pages(L, address, out, unlisted):
    root = urllib.parse.urlparse(address).path or '/'; shell = (SITE/'index.html').read_text()
    shell = re.sub(r'<title>.*?</title>\n<meta name="claude:search".*?>\n', '@HEAD@\n', shell, flags=re.S).replace('<html lang="en">', f'<html lang="en" data-root="{esc(root)}">').replace('<p>Loading the atlas…</p>', '@BODY@').replace('href="#all-shows"', f'href="{esc(root)}"'); assert shell.count('@HEAD@') == shell.count('@BODY@') == 1
    def write(at, h, b): f = out/f'{at}.html'; f.parent.mkdir(exist_ok=True); f.write_text(shell.replace('@HEAD@', h).replace('@BODY@', b))
    a = lambda at, t: f'<a href="{esc(root+at)}">{esc(t)}</a>'; taken = {p.stem for p in SITE.iterdir()} | {'cards', 'credits', '404', 'sitemap', 'robots'}; at = ['']
    for d in L:
        sl, N = d['slug'], d['nodes']; assert sl not in taken, sl; at.append(sl); t = show_text(d)
        write(sl, head(sl, f"{d['title']} character map", t, sl, f"Map of the characters of {d['title']}, grouped by who spends time together", address, root),
              f"<h2>{esc(d['title'])}</h2><p>{esc(t)}</p><p>{', '.join(a(f'{sl}/{i}', n['n']) for i, n in zip(d['ids'], N))}</p>")
        for j, (i, n) in enumerate(zip(d['ids'], N)):
            t = person_text(d, j); own = j < LEADS; at.append(f'{sl}/{i}')
            write(f'{sl}/{i}', head(f'{sl}/{i}', f"{n['n']} in {d['title']}", t, f'{sl}/{i}' if own else sl, f"{n['n']} in the middle, everyone else in {d['title']} around them by closeness" if own else f"Map of the characters of {d['title']}", address, root),
                  f"<h2>{esc(n['n'])}</h2><p>{esc(t)}</p><p>{', '.join(a(d['slug']+'/'+d['ids'][k], N[k]['n']) for _, k in d['near'][j][:9])}</p><p>{a(sl, d['title']+' map')}</p>")
    t = f"{count(len(L), 'show')} as islands. Open one to see who spends time with whom, or look up a character you like."
    b = f"<h2>Every show is an island</h2><p>{esc(t)}</p>"+''.join(f"<h3>{k}</h3><p>{', '.join(a(d['slug'], d['title']) for d in sorted(L, key=lambda d: d['title']) if d['kind'] == k)}</p>" for k in SEAS)+f"<p>{a('credits', 'Credits, and how to have something removed')}</p>"
    h = head('', 'Cast Atlas, maps of TV casts', t, 'home', 'The home map: every show is an island', address, root).replace(' · Cast Atlas</title>', '</title>'); write('index', h, b)
    write('404', f'<base href="{esc(root)}"><title>Not found · Cast Atlas</title><meta name="robots" content="noindex">', b)
    (out/'credits.html').write_text(credits(L).replace('<title>Credits · Cast Atlas</title>', head('credits', 'Credits', 'Where the maps, words and pictures in Cast Atlas come from, and how to have something changed or removed.', 'home', 'The home map: every show is an island', address, root)).replace('href="./"', f'href="{esc(root)}"').replace('href="#ask"', f'href="{esc(root)}credits#ask"')); at.append('credits')
    (out/'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'+'\n'.join(f'<url><loc>{esc(address+p)}</loc></url>' for p in at)+'\n</urlset>\n')
    (out/'robots.txt').write_text('User-agent: *\nAllow: /\n'+('' if unlisted else f'Sitemap: {address}sitemap.xml\n'))
    host = dict(cleanUrls=True, trailingSlash=False)             # unlisted: a header and not robots.txt, which would also stop link previews
    if unlisted: host['headers'] = [dict(source='/(.*)', headers=[dict(key='X-Robots-Tag', value='noindex')])]
    (out/'vercel.json').write_text(json.dumps(host, indent=1)); return at

# ---------- credits ----------
def credits(L):
    """One plain page. build.py writes it to site/ whenever the library changes."""
    wiki = lambda t: 'https://en.wikipedia.org/wiki/'+urllib.parse.quote(t.replace(' ', '_'), safe="()_,:'!")
    ask = REPO+'/issues/new?'+urllib.parse.urlencode(dict(title='Change or remove: ', body='Show or character:\n\nLink to the map:\n\nWhat should change or go:\n\nIf it is about a picture, are you the owner, the person in it, or writing for them?\n'), quote_via=urllib.parse.quote)
    free = sorted({(who, by, lic, page) for d in L for _, who, by, lic, page in d.get('photos', [])}); photos = f'''<dt>Free photos</dt><dd>From Wikimedia Commons, cropped. {'; '.join(f'<a href="{esc(page)}">{esc(who)}</a> by {esc(by)}, {esc(lic)}' for who, by, lic, page in free)}.</dd>\n''' if free else ''
    def show(d): return f'''<li><b>{esc(d['title'])}</b> <a href="{esc(d['tvmaze'])}">TVmaze</a>{f' <a href="{esc(d["scenes"])}">Scene records</a>' if d.get('scenes') else ''}<details><summary>{count(len(d['pages']), 'Wikipedia page')}</summary>{', '.join(f'<a href="{esc(wiki(p))}">{esc(p)}</a>' for p in d['pages'])}</details></li>'''
    return f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Credits · Cast Atlas</title>
<meta name="claude:search" content="Credits for Cast Atlas, an interactive atlas of TV casts: where the episode plots, cast lists and pictures come from, the sources of every show's map, and how to ask for something to be changed or removed.">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@75..125,400..900&display=swap" rel="stylesheet">
<style>
:root{{color-scheme:light dark;--bg:light-dark(#fff,#15171a);--ink:light-dark(#14161a,#f4f4f1);--dim:light-dark(#595e66,#a9adb4);--line:light-dark(#dfe1e5,#30343a);--sea:light-dark(#aedbe8,#0f3440)}}
:root[data-theme=light]{{color-scheme:light}}:root[data-theme=dark]{{color-scheme:dark}}
*{{box-sizing:border-box;min-width:0}}body{{margin:0;background:var(--bg);color:var(--ink);font:17px/1.55 Archivo,system-ui,sans-serif}}
header{{background:var(--sea);padding:20px max(20px,calc(50vw - 520px)) 44px}}main{{padding:0 max(20px,calc(50vw - 520px)) 72px}}
h1,h2{{font-weight:850;font-stretch:112%;line-height:1.05;letter-spacing:-.01em;margin:0}}h1{{font-size:clamp(40px,7vw,64px);margin-top:44px}}h2{{font-size:28px;margin:52px 0 12px}}h3{{font-size:20px;margin:32px 0 4px}}
p{{margin:0 0 12px;max-width:66ch}}a{{color:inherit;text-underline-offset:3px}}:focus-visible{{outline:3px solid #257de0;outline-offset:3px;border-radius:4px}}
.home{{font-weight:850;font-stretch:118%;font-size:24px;text-decoration:none;display:inline-flex;align-items:center;min-height:44px}}.home:hover{{text-decoration:underline}}
dl{{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:0 32px;margin:0}}dt,dd{{padding:12px 0;border-top:1px solid var(--line);margin:0}}dt{{font-weight:750}}
.go{{display:inline-flex;align-items:center;min-height:48px;padding:8px 20px;border-radius:10px;background:var(--ink);color:var(--bg);font-weight:700;text-decoration:none;margin:6px 0 14px}}
ul{{list-style:none;margin:0;padding:0;columns:300px;column-gap:40px}}li{{break-inside:avoid;padding:10px 0;border-top:1px solid var(--line);font-size:16px}}li a{{color:var(--dim);font-size:15px;margin-left:8px}}
details{{font-size:15px;color:var(--dim)}}details a{{margin:0}}summary{{cursor:pointer;min-height:28px}}
@media(max-width:600px){{dl{{display:block}}dd{{border:0;padding-top:0}}dt{{padding-bottom:2px}}}}
</style></head>
<body><header><a class="home" href="./">← Cast Atlas</a><h1>Credits</h1></header>
<main><h2>Where it all comes from</h2>
<dl><dt>Plots and names</dt><dd><a href="https://en.wikipedia.org">Wikipedia</a> and the people who write it, <a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>. The maps count who is named together in each episode’s plot. The plots themselves are not copied here.</dd>
<dt>Episodes, plot summaries, casts and most pictures</dt><dd><a href="https://www.tvmaze.com">TVmaze</a>, <a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>.</dd>
<dt>Anime names and pictures</dt><dd><a href="https://anilist.co">AniList</a>.</dd>
{photos}<dt>Scene records</dt><dd><a href="https://github.com/rfordatascience/tidytuesday/tree/master/data/2020/2020-09-08">tidytuesday</a> for Friends, <a href="https://github.com/jeffreylancaster/game-of-thrones">Jeffrey Lancaster</a> for Game of Thrones.</dd>
<dt>Drawing</dt><dd><a href="https://d3js.org">D3</a>, and the typeface <a href="https://fonts.google.com/specimen/Archivo">Archivo</a> by Omnibus-Type.</dd></dl>
<p style="margin-top:20px">You may reuse the map data under the same CC BY-SA 4.0 licence. That does not cover the pictures.</p>
<h2>Pictures</h2>
<p>Characters, artwork and photos belong to the studios, networks, artists and actors behind them. They are shown small, so you can tell who is who. Cast Atlas is free, has no ads, and is not connected to any of the shows.</p>
<h2 id="ask">Have something changed or removed</h2>
<p>Is a picture yours, or are you in one? Is a name or a place on a map wrong? Say which show and character it is, and what should change. A single picture or all of a show’s faces can be replaced by initials.</p>
<a class="go" href="{esc(ask)}">Write a request on GitHub</a>
<p style="color:var(--dim)">Requests there are public and need a free GitHub account, so leave out anything private.</p>
<h2>Sources for each show</h2>
{''.join(f"<h3>{k}</h3><ul>{''.join(show(d) for d in sorted(L, key=lambda d: d['title']) if d['kind'] == k)}</ul>" for k in SEAS if any(d['kind'] == k for d in L))}
</main></body></html>
'''

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--address', required=True, help='where the site will live, such as https://example.com'); ap.add_argument('--unlisted', action='store_true', help='ask search engines to leave it out'); ap.add_argument('--lanes', type=int, default=4); a = ap.parse_args()
    address = a.address.rstrip('/')+'/'
    if not re.match(r'https?://[^/]+/', address): sys.exit('The address has to start with https://')
    L = shows(); cards(L, a.lanes); new = ROOT/'.dist'; shutil.rmtree(new, ignore_errors=True)
    shutil.copytree(SITE, new, ignore=shutil.ignore_patterns('.*', 'credits.html', 'index.html')); (new/'cards').mkdir(); shutil.copy(KEPT/'home.jpg', new/'cards'/'home.jpg')
    for d in L:
        (new/'cards'/d['slug']).mkdir()
        for n in [d['slug'], *(f"{d['slug']}/{i}" for i in d['ids'][:LEADS])]: shutil.copy(KEPT/f'{n}.jpg', new/'cards'/f'{n}.jpg')
    at = pages(L, address, new, a.unlisted); shutil.rmtree(DIST, ignore_errors=True); new.rename(DIST)
    files = [f for f in DIST.rglob('*') if f.is_file()]; print(f"dist/ is ready: {len(at):,} addresses, {len(files):,} files, {sum(f.stat().st_size for f in files)/1e6:.0f} MB")
