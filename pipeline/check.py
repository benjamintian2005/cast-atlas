"""Quick checks on every built map:  python3 pipeline/check.py"""
import json, math, pathlib, re, sys
words = lambda s: set(re.sub(r'[^a-z ]', '', s.lower()).split())
D = pathlib.Path(__file__).resolve().parent.parent/'site'/'data'; bad = 0
# pairs any viewer would expect among each other's five closest
KNOWN = {'family-guy': [('Brian Griffin','Stewie Griffin'),('Peter Griffin','Lois Griffin'),('Glenn Quagmire','Joe Swanson'),('Luke Skywalker','Darth Vader'),('Mayor Adam West','Carol West')],
 'friends': [('Chandler Bing','Monica Geller'),('Ross Geller','Rachel Green'),('Joey Tribbiani','Chandler Bing'),('Carol Willick','Susan Bunch'),('Phoebe Buffay','Mike Hannigan')],
 'game-of-thrones': [('Jon Snow','Samwell Tarly'),('Arya Stark','Sandor Clegane'),('Bran Stark','Hodor'),('Tyrion Lannister','Bronn'),('Daenerys Targaryen','Missandei'),('Davos Seaworth','Stannis Baratheon'),('Ramsay Bolton','Theon Greyjoy'),('Varys','Tyrion Lannister')],
 'naruto': [('Naruto Uzumaki','Sakura Haruno'),('Shikamaru Nara','Ino Yamanaka'),('Kisame Hoshigaki','Itachi Uchiha'),('Kakuzu','Hidan'),('Deidara','Sasori')],
 'how-i-met-your-mother': [('Lily Aldrin','Marshall Eriksen'),('Barney Stinson','Robin Scherbatsky'),('Barney Stinson','James Stinson')],
 'breaking-bad': [('Walter White','Jesse Pinkman'),('Hank Schrader','Steven Gomez'),('Hank Schrader','Marie Schrader'),('Gustavo Fring','Mike Ehrmantraut')],
 'the-office': [('Jim Halpert','Pam Beesly'),('Michael Scott','Jan Levinson'),('Dwight Schrute','Angela Martin')],
 'the-simpsons': [('Homer Simpson','Marge Simpson'),('Bart Simpson','Lisa Simpson'),('Lenny Leonard','Carl Carlson')],
 'attack-on-titan': [('Mikasa Ackerman','Armin Arlert'),('Reiner Braun','Bertolt Hoover')], 'one-piece': [('Roronoa Zoro','Sanji'),('Monkey D. Luffy','Nami'),('Usopp','Tony Tony Chopper')],
 'avatar-the-last-airbender': [('Katara','Sokka'),('Zuko','Iroh'),('Mai','Ty Lee')], 'stranger-things': [('Jim Hopper','Joyce Byers'),('Mike Wheeler','Dustin Henderson'),('Nancy Wheeler','Jonathan Byers')]}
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
    find = lambda q: next((n['n'] for n in N if words(q) == words(n['n'])), None) or next((n['n'] for n in N if words(q) <= words(n['n']) or words(n['n']) <= words(q)), q)
    k = [(find(a), find(b)) for a, b in KNOWN.get(d['slug'], [])]; near = lambda a, b: b in [n for _, n in sorted(adj.get(a, []), reverse=True)[:5]]
    miss = [f'{a} / {b}' for a, b in k if not (near(a, b) or near(b, a))]
    print(f"{d['title'][:27]:28}{len(N):3} people {d['episodes']:5}/{d['listed']} episodes  pictures {sum(bool(n['img']) for n in N):3}  known pairs {len(k)-len(miss)}/{len(k)}  biggest group {max([sum(n['g'] == g for n in N) for g in range(len(d['groups']))])/len(N):.0%}", *(['MISSED '+', '.join(miss)] if miss else []), *(['ERROR '+'; '.join(err)] if err else [])); bad += bool(err)
sys.exit(bool(bad))
