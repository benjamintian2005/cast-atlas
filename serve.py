#!/usr/bin/env python3
"""Local site with live building:  python3 serve.py        then open http://localhost:8765
The public site, made by share.py:  python3 serve.py dist   then open http://localhost:8766"""
import http.server, json, subprocess, sys, pathlib, threading, uuid, functools
ROOT = pathlib.Path(__file__).resolve().parent; JOBS = {}; PORT = 8765
def run(j, show):
    p = subprocess.Popen([sys.executable, str(ROOT/'pipeline'/'build.py'), '--', show], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=ROOT)
    for l in p.stdout:
        if l.strip() and not l.startswith('  '): JOBS[j]['log'].append(l.strip()[:200])
        if l.startswith('SLUG '): JOBS[j]['slug'] = l.split()[1]; JOBS[j]['log'].pop()
    p.wait(); JOBS[j]['done'] = True
class H(http.server.SimpleHTTPRequestHandler):
    def ok(self, b, t='application/json'): self.send_response(200); self.send_header('Content-Type', t); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    def end_headers(self): self.send_header('Cache-Control', 'no-cache'); super().end_headers()
    def do_GET(self):
        if self.path == '/api/ping': return self.ok(b'cast-atlas', 'text/plain')
        if self.path.startswith('/api/build?id='): return self.ok(json.dumps(JOBS.get(self.path.split('=')[1], dict(log=['Unknown build'], done=True))).encode())
        super().do_GET()
    def do_POST(self):   # only this page may start builds: custom header + local host name
        if self.path != '/api/build' or self.headers.get('X-Cast-Atlas') != '1' or self.headers.get('Host') not in (f'localhost:{PORT}', f'127.0.0.1:{PORT}'): return self.send_error(403)
        show = str(json.loads(self.rfile.read(min(2000, int(self.headers.get('Content-Length', 0))))).get('show', ''))[:80].strip()
        if not show or sum(not j['done'] for j in JOBS.values()) >= 2: return self.send_error(429)
        j = uuid.uuid4().hex; JOBS[j] = dict(log=[], done=False, slug=None); threading.Thread(target=run, args=(j, show), daemon=True).start(); self.ok(json.dumps(dict(id=j)).encode())
    def log_message(self, *a): pass
class Public(http.server.SimpleHTTPRequestHandler):               # answers the way a static host does: /friends is friends.html, anything unknown is 404.html
    def end_headers(self): self.send_header('Cache-Control', 'no-cache'); super().end_headers()
    def do_GET(self):
        p, _, q = self.path.partition('?'); clean = p[:-5].removesuffix('/index') or '/' if p.endswith('.html') else p.rstrip('/') or '/'
        if clean != p: self.send_response(308); self.send_header('Location', clean+('?'+q if q else '')); self.send_header('Content-Length', '0'); return self.end_headers()
        f = pathlib.Path(self.translate_path(p)); page = f/'index.html' if p == '/' else f.with_name(f.name+'.html')
        if f.is_file(): return super().do_GET()
        b = (page if page.is_file() else ROOT/'dist'/'404.html').read_bytes(); self.send_response(200 if page.is_file() else 404); self.send_header('Content-Type', 'text/html; charset=utf-8'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass
if __name__ == '__main__':
    if sys.argv[1:] == ['dist']: print('http://localhost:8766'); http.server.ThreadingHTTPServer(('127.0.0.1', 8766), functools.partial(Public, directory=ROOT/'dist')).serve_forever()
    print(f'http://localhost:{PORT}'); http.server.ThreadingHTTPServer(('127.0.0.1', PORT), functools.partial(H, directory=ROOT/'site')).serve_forever()
