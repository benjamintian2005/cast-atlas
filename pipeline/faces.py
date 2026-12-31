#!/usr/bin/env python3
"""Someone wants their picture gone:   python3 pipeline/faces.py off "Friends" "Ross Geller" ["Rachel Green" ...]
A whole show as initials:              python3 pipeline/faces.py off "Friends"
Pictures back:                         python3 pipeline/faces.py on "Friends"

Takes the pictures out of the files at once, without asking any other site, and notes it in shows.json so that no later build brings them back.
The map itself stays. Then run share.py and put the site online again. Pictures that were already on GitHub stay in its history."""
import json, sys
import build

def write(hints):
    build.put(build.ROOT/'pipeline'/'shows.json', '{\n'+',\n'.join(f'  {json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}' for k, v in hints.items())+'\n}\n')

def off(name, who):
    from PIL import Image, ImageDraw
    sl = build.slug(name); f = build.OUT/f'{sl}.json'; d = json.loads(f.read_text()); names = {n['n'].lower(): i for i, n in enumerate(d['nodes'])}
    wrong = [w for w in who if w.lower() not in names]
    if wrong: sys.exit(f"Not on the map of {d['title']}: {', '.join(wrong)}. Nothing was changed.")
    h = build.SHOWS[name]; h['faces'] = [] if not who or h.get('faces') == [] else sorted({*h.get('faces', []), *(d['nodes'][names[w.lower()]]['n'] for w in who)})
    gone = [i for i, n in enumerate(d['nodes']) if n['img'] and (not h['faces'] or n['n'] in h['faces'])]
    for i in gone: d['nodes'][i]['img'] = 0
    d['photos'] = [p for p in d.get('photos', []) if p[0] not in {d['nodes'][i]['n'] for i in gone}]
    for g, size, cols in ((build.OUT/f'{sl}.webp', 128, 10), (build.OUT/f'{sl}.s.webp', 96, 5)):
        if not any(n['img'] for n in d['nodes']): g.unlink(missing_ok=True); continue
        hit = [i for i in gone if cols == 10 or i < 5]
        if not hit: continue
        im = Image.open(g).convert('RGB'); pen = ImageDraw.Draw(im)
        for i in hit: x, y = i % cols*size, i//cols*size; pen.rectangle([x, y, x+size-1, y+size-1], fill='#cfcabf')
        t = g.with_name('.'+g.name); im.save(t, 'WEBP', quality=88, method=4); t.replace(g)
    write(build.SHOWS); build.put(f, json.dumps(d, ensure_ascii=False, separators=(',', ':'))); build.index()
    print(f"{d['title']}: {len(gone)} pictures taken out, {sum(bool(n['img']) for n in d['nodes'])} left")

def on(name):
    if build.SHOWS[name].pop('faces', None) is None: sys.exit(f'{name} already shows all its pictures.')
    write(build.SHOWS); import library; library.read([name]); n, why = library.draw(name); build.index(); print(why or 'The pictures are back.')

if __name__ == '__main__':
    if len(sys.argv) < 3 or sys.argv[1] not in ('on', 'off'): sys.exit(__doc__)
    name = build.NAMES.get(sys.argv[2].lower())
    if not name: sys.exit(f'{sys.argv[2]} is not in shows.json')
    on(name) if sys.argv[1] == 'on' else off(name, sys.argv[3:])
