#!/usr/bin/env python3
"""Captures the App Store screens from the Debug build in the Simulator, with made-up people.

The Shortcut is played request by request by dev/shortcut-e2e.py, over a fixture phone with
ten years of a chat between Alex Morgan and Sam Rivera, some of it photos.

  python3 dev/store-shots.py <simulator udid> <output folder> [notes]    (with notes, only those screens)

Writes home, reading, files, finished, package, notes-home, notes-reading .png and the export itself
(PDF, and the zip with the CSV and photos) for dev/compose-shots.py.
"""
import datetime as dt, importlib.util, json, os, random, shutil, struct, subprocess, sys, time, urllib.parse, urllib.request, zlib

SIM, OUT = sys.argv[1], os.path.abspath(sys.argv[2])
HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('e2e', os.path.join(HERE, 'shortcut-e2e.py'))
e2e = importlib.util.module_from_spec(spec); spec.loader.exec_module(e2e)
CHAT, ME = 'Sam Rivera', 'Alex Morgan'
os.makedirs(OUT, exist_ok=True)

LINES = ["Hey! It's Alex from the party", "Call me when you get home", "Good morning", "Did you see the game last night?", "Happy birthday!!",
         "Booked for 7:30", "On my way", "Saturday afternoon?", "There in 20", "Yes! What a finish", "Haha that's perfect", "Thank you for today",
         "Home safe", "Same time next week?", "Running ten minutes late, sorry", "Can you grab milk on the way home", "7 works", "That was so good",
         "Left the keys with your neighbor", "Just landed", "Send me the photos when you get a chance", "How did the interview go?", "They said yes!!",
         "Knew it. Proud of you", "Dinner at mine on Friday?", "I'll bring dessert", "Is the 9:15 train still running?", "It is, platform 4"]


def shot(name):
    """Taken once two in a row are the same: a screen that is still fading in is no picture for the store."""
    path, before = os.path.join(OUT, name + '.png'), None
    for _ in range(15):
        e2e.simctl('io', SIM, 'screenshot', path, check=True)
        with open(path, 'rb') as f: now = f.read()
        if now == before: break
        before = now; time.sleep(.7)
    else: print('never still:', name, flush=True)
    print('shot', name, flush=True)


def fixture():
    rng = random.Random(2016)
    start = dt.datetime(2016, 1, 1, 9, 28, 32, tzinfo=e2e.LOCAL)
    days = (e2e.NOW - start).days
    msgs = []
    for d in range(days):
        t = start + dt.timedelta(days=d)
        for _ in range(rng.choice([2, 3, 4, 5, 6, 7, 8])):
            t += dt.timedelta(minutes=rng.randint(4, 110), seconds=rng.randint(0, 59))
            if t >= e2e.NOW: break
            msgs.append((t, rng.choice([ME, CHAT]), rng.choice(LINES), CHAT))
    # A photo now and then, and one early enough to stand whole on the PDF's second page.
    photos = set(rng.sample(range(200, len(msgs)), 180)) | {4}
    return [(m[0], m[1], '' if i in photos else m[2], m[3]) for i, m in enumerate(msgs)], sorted(photos)


def png(seed, size=360):
    """A soft landscape: sky over hills, so a photo reads as a photo."""
    import math
    rng = random.Random(seed)
    sky, low, hill = (rng.randint(90, 160), rng.randint(150, 200), 235), (250, rng.randint(190, 225), 160), (40, rng.randint(80, 120), 90)
    rows = bytearray()
    a, b = rng.random() * 6, rng.random() * 6
    for y in range(size * 3 // 4):
        rows.append(0)
        for x in range(size):
            f = y / (size * .75)
            c = [int(s + (l - s) * f) for s, l in zip(sky, low)]
            for k, (base, amp) in enumerate(((.62, .07), (.76, .05))):
                if f > base + amp * math.sin(x / size * (5 + 3 * k) + (a, b)[k]): c = [int(h * (1.25 - .45 * k)) for h in hill]
            rows += bytes(min(255, v) for v in c)
    chunk = lambda kind, data: struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size * 3 // 4, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(bytes(rows))) + chunk(b'IEND', b'')


def launch(*arguments):
    e2e.simctl('terminate', SIM, e2e.BID); time.sleep(1)
    e2e.simctl('launch', SIM, e2e.BID, *arguments, check=True); time.sleep(4)


def messages():
    msgs, photos = fixture()
    asked = '-ub.exportReviewVersion', VERSION, '-ub.shareReviewVersion', VERSION
    run = e2e.Run('store', msgs, CHAT, arguments=('-ub-added', *asked))
    plain, sent, taken = e2e.post, [0], [False]

    def post(token, path, body):
        reply = plain(token, path, body)
        if path == 'batch':
            sent[0] += int(body['n'])
            if sent[0] > len(msgs) * .62 and not taken[0]:
                taken[0] = True; time.sleep(2.5); shot('reading')
        return reply
    e2e.post = post
    run.play(recents=False)
    e2e.post = plain
    assert len(run.kept) == len(msgs), (len(run.kept), len(msgs))
    time.sleep(3); shot('finished-text')

    launch('-ub-files', *asked)
    wanted, done, shown = {i: png(i) for i in photos}, 0, False
    names = [CHAT]
    while True:
        reply = plain('test-token', 'begin', e2e.fields(names[-1]))
        while reply.get('next') == 'files' and reply.get('hop') != 1:
            wf, wt = e2e.wall(reply['wf']), e2e.wall(reply['wt'])
            found = [(i, m) for i, m in enumerate(msgs) if wf < m[0] < wt]
            for i, m in found:
                if i not in wanted: continue
                request = urllib.request.Request(f'{e2e.API}/file', data=wanted[i], method='POST', headers={
                    'X-Unbubble-Token': 'test-token', 'X-Unbubble-Date': e2e.iso(m[0]), 'X-Unbubble-Chat': urllib.parse.quote(CHAT),
                    'X-Unbubble-Name': urllib.parse.quote(f'IMG_{2170 + i % 7000}.png')})
                urllib.request.urlopen(request, timeout=30).read(); done += 1
            if done >= 120 and not shown: shown = True; time.sleep(2); shot('files')
            reply = plain('test-token', 'files', e2e.fields(names[-1], {'n': str(len(found)), 'bs': e2e.iso(wf), 'be': e2e.iso(wt)}))
        if reply.get('next') == 'files': continue
        plain('test-token', 'finalize', e2e.fields(names[-1]))
        break
    time.sleep(3); shot('finished')
    launch('-ub-package', *asked); time.sleep(45); shot('package')
    launch('-ub-write-files', *asked)
    target = os.path.join(e2e.container(), 'Documents', 'test-files')
    for _ in range(120):
        if os.path.isdir(target) and any(f.endswith('.zip') for f in os.listdir(target)): break
        time.sleep(1)
    time.sleep(2)
    shutil.copytree(target, os.path.join(OUT, 'export'), dirs_exist_ok=True)


def notes():
    launch('-ub-clear', '-ub-notes-added', '-ub-notes-token', 'store')
    folders = ['Notes', 'Work', 'Recipes', 'Travel', 'Ideas', 'Home']
    def send(path, body):
        request = urllib.request.Request(f'http://127.0.0.1:47822/shortcut/notes/v3/{path}', data=json.dumps(body).encode(), method='POST',
                                         headers={'Content-Type': 'application/json', 'X-Unbubble-Token': 'store'})
        return json.loads(urllib.request.urlopen(request, timeout=30).read() or b'{}')
    rng, made, sent = random.Random(4), [], 0
    for i in range(412):
        made.append((e2e.NOW - dt.timedelta(days=i * 6 + rng.randint(0, 5), minutes=rng.randint(0, 900)), folders[rng.randint(0, 5)]))
    # As Unbubble Notes Export 3 does it: the app names the days and how many, until it has them all.
    for _ in range(500):
        ask = send('next', {'version': '3'})
        if ask.get('stop') == 1: break
        since, until = (dt.datetime.fromisoformat(ask[k].replace('Z', '+00:00')) for k in ('from', 'to'))
        page = sorted((n for n in made if since < n[0] < until), key=lambda n: n[0], reverse=ask['order'] == 'new')[:ask['limit']]
        for when, folder in page:
            send('note', {'title': f'Note {made.index((when, folder)) + 1}', 'body': 'A few lines worth keeping.\nAnd a few more.', 'folder': folder,
                          'created': e2e.iso(when), 'modified': e2e.iso(when + dt.timedelta(hours=2))})
            sent += 1
            if sent == 290: time.sleep(2); shot('notes-reading')
        send('page', {'count': str(len(page))})
    else: raise SystemExit('the app never had enough notes')
    if sent < len(made): raise SystemExit(f'only {sent} of {len(made)} notes were asked for')
    time.sleep(3); shot('notes-finished')


if __name__ == '__main__':
    app = subprocess.run(['xcrun', 'simctl', 'get_app_container', SIM, e2e.BID, 'app'], capture_output=True, text=True, check=True).stdout.strip()
    VERSION = subprocess.run(['/usr/libexec/PlistBuddy', '-c', 'Print :CFBundleShortVersionString', app + '/Info.plist'], capture_output=True, text=True, check=True).stdout.strip()
    e2e.simctl('status_bar', SIM, 'override', '--time', '9:41', '--batteryState', 'charged', '--batteryLevel', '100', '--wifiBars', '3', '--cellularBars', '4')
    e2e.simctl('ui', SIM, 'appearance', 'dark')
    if 'notes' not in sys.argv[3:]: launch('-ub-clear'); shot('home'); messages()
    notes()
    e2e.simctl('terminate', SIM, e2e.BID)
