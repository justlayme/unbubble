#!/usr/bin/env python3
"""Plays Unbubble Export 5 against the app's receiver in the Simulator, Recent chats first.

The Simulator's Messages app has no real conversations, so Find Message returns nothing
there. This stands in for the Shortcut request by request, as Shortcut/build-export-5.py
builds it: Recent chats reads the last 2 days (up to 50) and 30 days (up to 50) of a
fixture phone and posts their conversation names and dates to /chats; the reader picks the
chat from the list the app answers; the run begins with that name only (no recipients, no
last activity); every window the app asks for is answered as Find Message would (date after
WF, before WT, neither included, at most 500, every chat's messages); a hop restarts the
run by name; and /finalize ends it. Then it reads the app's own export back out of its
container and checks it holds exactly the chosen chat.

  python3 dev/shortcut-e2e.py <simulator udid> [scenario ...]     (the Debug build installed on it)

Besides the plain runs, the phones that lost messages or stopped for good before 1.3.1:
  split    the contact writes from a number missing from their card, so their half is in a
           conversation named by it, with no sender
  poison   an action runs out of time on one message, and ends every run that asks for it
  twice    an answer is lost and the window is sent again; a replaced run still delivers
  edges    SMS, dated to the whole second, every five seconds right through the windows' edges
  blanks   a version of Shortcuts that leaves blanks out of a combined list
  killed   iOS ends the app in the middle and it opens again
  recent   the phone has only its newest weeks, and a few strays from before
  silence  two years with nothing in any chat, then the same chat again
  cut      two runs end for reasons of their own, close together (UITests/FlowTests has the
           run link coming back with an error, which needs a finger in the Simulator)
  files    the photos and files of a chat filed under two names, one of which iOS can't hand
           over and which ends every run that reaches it
  nofiles  a phone whose Shortcuts stops at every file
"""
import collections, csv, datetime as dt, io, json, os, random, subprocess, sys, time, urllib.parse, urllib.request, zipfile, zoneinfo

SIM = sys.argv[1]
BID = 'me.justlay.unbubble'
API = 'http://127.0.0.1:47821/v1'
SEP = '␞'
CHAT, ME = 'Alex Rivera', 'Jordan Rivera'
PHONE = '+1 (555) 010-2000'
GROUP = 'Sam, Alex & Riley'
OTHER = '+1 (555) 010-3000'
# The zone by name, so a date on the other side of a clock change reads as the phone reads it.
LOCAL = zoneinfo.ZoneInfo(os.readlink('/etc/localtime').split('zoneinfo/')[1])
NOW = dt.datetime.now(LOCAL).replace(microsecond=0)


def iso(t): return t.astimezone(LOCAL).isoformat(timespec='seconds')
def wall(s): return dt.datetime.strptime(s, '%Y-%m-%d %H:%M:%S').replace(tzinfo=LOCAL)


def phone(days=240):
    """Eight months: the chosen chat (quiet for the last two days), a parent, a number, a busy group."""
    random.seed(7)
    msgs = []
    start = NOW - dt.timedelta(days=days)
    for d in range(days):
        base = start + dt.timedelta(days=d)
        at = lambda: base + dt.timedelta(seconds=random.randint(0, 80000), microseconds=random.randint(1, 999999))
        if d < days - 2:
            for k in range(3):
                msgs.append((at(), ME if k % 2 else CHAT, f'chat {d}.{k}', CHAT))
        msgs.append((at(), 'Mom', 'call me', 'Mom'))
        if d % 3 == 0: msgs.append((at(), ME, 'soon', 'Mom'))
        if d % 4 == 0:
            t = at()
            msgs.append((t, '', 'your table is ready', PHONE))
            msgs.append((t + dt.timedelta(minutes=1), ME, 'thanks', PHONE))
        for k in range(12):
            msgs.append((at(), ['Sam', 'Alex', 'Riley', ME][k % 4], f'group {d}.{k}', GROUP))
    msgs.sort(key=lambda m: m[0])
    return msgs


def talk(days, theirs_chat, theirs_label, per_day=14, start_back=200):
    """A real back and forth, a minute or two between messages, both halves."""
    random.seed(11)
    out = []
    for d in range(days):
        t = NOW - dt.timedelta(days=start_back - d, seconds=random.randint(0, 40000))
        for k in range(per_day):
            t += dt.timedelta(seconds=random.randint(20, 140), microseconds=random.randint(1, 999999))
            out.append((t, ME, f'mine {d}.{k}', CHAT) if k % 2 else (t, theirs_label, f'theirs {d}.{k}', theirs_chat))
    return out


def post(token, path, body):
    req = urllib.request.Request(f'{API}/{path}', data=json.dumps(body).encode(), method='POST',
                                 headers={'Content-Type': 'application/json', 'X-Unbubble-Token': token})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b'{}')


def simctl(*args, check=False):
    return subprocess.run(['xcrun', 'simctl', *args], capture_output=True, text=True, check=check).stdout.strip()


def container(): return simctl('get_app_container', SIM, BID, 'data', check=True)


def open_app(token, *arguments, clear=True):
    simctl('terminate', SIM, BID)
    time.sleep(1)
    data = container()
    if clear: subprocess.run(['rm', '-rf', os.path.join(data, 'Library', 'Application Support', 'export')], check=True)
    simctl('launch', SIM, BID, '-ub-token', token, *arguments, check=True)
    for _ in range(60):
        try:
            post('wrong-token', 'chats', {})
            return data
        except Exception:
            time.sleep(0.5)
    raise SystemExit('the receiver never answered on 47821')


def fields(chat, extra=None):
    """Every field of the run's one network action, as Export 5 sends them on a Recent pick."""
    body = {'conversationName': chat, 'recipients': '', 'recipientCount': '0', 'shortcutVersion': '5', 'lastActive': '',
            'n': '0', 'bs': '', 'be': '', 't': '', 's': '', 'b': '', 'ty': '', 'c': ''}
    body.update(extra or {})
    return body


class Run:
    """The Shortcut on one phone. `poison` texts end the run that finds them; `twice` sends
    some windows again; `drops_blanks` leaves blanks out of a list of more than one."""

    def __init__(self, name, msgs, pick, end='latest', poison=(), twice=False, drops_blanks=False, kill_at=None, cuts=(), arguments=()):
        self.msgs, self.pick, self.end, self.poison, self.twice, self.drops_blanks, self.kill_at = msgs, pick, end, set(poison), twice, drops_blanks, kill_at
        self.cuts = set(cuts)   # after so many windows the run ends, with one more asked for
        self.token = f'e2e-{name}-{int(time.time())}'
        self.arguments = arguments
        self.data = open_app(self.token, *arguments)
        self.windows = self.restarts = self.deaths = self.repeats = 0

    def find(self, after, before, limit):
        hits = [m for m in self.msgs if after < m[0] < before]
        return hits[-limit:] if self.end == 'latest' else hits[:limit]

    def join(self, items):
        if self.drops_blanks and len(items) > 1: items = [i for i in items if i != '']
        return SEP.join(items)

    def recents(self):
        read = lambda days, limit: self.find(NOW - dt.timedelta(days=days), NOW + dt.timedelta(seconds=1), limit)
        two, thirty = read(2, 50), read(30, 50)
        reply = post(self.token, 'chats', {'n2': self.join([m[3] for m in two]), 'd2': self.join([iso(m[0]) for m in two]),
                                           'n30': self.join([m[3] for m in thirty]), 'd30': self.join([iso(m[0]) for m in thirty]),
                                           'shortcutVersion': '5'})
        names = reply.get('list', '').split('\n')
        assert reply.get('count') == len([n for n in names if n]), reply
        assert len(set(names)) == len(names), names
        return names

    def play(self, recents=True):
        self.names = self.recents() if recents else []
        if recents: assert self.pick in self.names, f'{self.pick!r} is not in Recent chats: {self.names}'
        rng = random.Random(3)
        reply = post(self.token, 'begin', fields(self.pick))
        late = None
        while reply.get('next') == 'batch':
            if reply.get('hop') == 1:
                self.restarts += 1
                reply = post(self.token, 'begin', fields(self.pick))
                continue
            wf, wt = wall(reply['wf']), wall(reply['wt'])
            found = self.find(wf, wt, 500)
            if any(m[2] in self.poison for m in found):
                # The run ends here; the app, or the reader, starts another.
                self.deaths += 1
                assert self.deaths < 60, 'the same window ends every run'
                reply = post(self.token, 'begin', fields(self.pick))
                continue
            body = fields(self.pick, {
                'n': str(len(found)), 'bs': iso(wf), 'be': iso(wt),
                't': self.join([iso(m[0]) for m in found]), 's': self.join([m[1] for m in found]),
                'b': self.join([m[2] for m in found]), 'ty': self.join(['Message' for _ in found]), 'c': self.join([m[3] for m in found])})
            reply = post(self.token, 'batch', body)
            self.windows += 1
            assert self.windows < 20000, 'runaway'
            if self.twice and rng.random() < 0.3:
                self.repeats += 1
                reply = post(self.token, 'batch', body)      # the answer never reached the Shortcut
            if self.twice and late and rng.random() < 0.2:
                self.repeats += 1
                post(self.token, 'batch', late)              # a run that was replaced
            late = body
            if self.kill_at and self.windows == self.kill_at:
                simctl('terminate', SIM, BID)
                open_app(self.token, *self.arguments, clear=False)
                reply = post(self.token, 'begin', fields(self.pick))
            if self.windows in self.cuts:
                self.cuts.remove(self.windows)
                reply = post(self.token, 'begin', fields(self.pick))
        self.done = post(self.token, 'finalize', fields(self.pick))
        time.sleep(1)
        folder = os.path.join(self.data, 'Library', 'Application Support', 'export')
        lines = os.path.join(folder, 'messages.jsonl')
        state = os.path.join(folder, 'progress.json')
        self.kept = [json.loads(line) for line in open(lines)] if os.path.exists(lines) else []
        self.progress = json.load(open(state)) if os.path.exists(state) else {}
        return self

    def directions(self):
        """The finished export's own CSV, by who sent what."""
        simctl('terminate', SIM, BID)
        target = os.path.join(self.data, 'Documents', 'test-files')
        subprocess.run(['rm', '-rf', target], check=True)
        simctl('launch', SIM, BID, '-ub-write-files', check=True)
        for _ in range(120):
            found = [f for f in os.listdir(target) if f.endswith('.zip')] if os.path.isdir(target) else []
            if found:
                time.sleep(1)
                with zipfile.ZipFile(os.path.join(target, found[0])) as z:
                    name = [n for n in z.namelist() if n.endswith('Messages.csv')][0]
                    rows = list(csv.DictReader(io.StringIO(z.read(name).decode('utf-8-sig'), newline='')))
                return dict(collections.Counter((r['Direction'], r['Message'].split(' ')[0]) for r in rows))
            time.sleep(0.5)
        raise SystemExit('no zip was written')


def silence():
    old = [(m[0] - dt.timedelta(days=850), m[1], 'old ' + m[2], m[3]) for m in phone(90)]
    msgs = sorted(old + phone(90), key=lambda m: m[0])
    chosen = [m for m in msgs if m[3] == CHAT]
    r = Run('silence', msgs, CHAT).play(recents=False)
    return report('silence', same(r.kept, chosen) and r.progress.get('isWhole') is True, f'kept {len(r.kept)} of {len(chosen)} across two years of nothing; {r.windows} windows')


def cut():
    msgs = phone()
    chosen = [m for m in msgs if m[3] == CHAT]
    ok = True
    for cuts in ((6,), (6, 12), (6, 7, 8), tuple(range(5, 40, 5))):
        r = Run('cut', msgs, CHAT, cuts=cuts).play(recents=False)
        ok &= report(f'cut after {cuts}', same(r.kept, chosen) and not r.progress.get('gaps') and r.progress.get('finished') is True,
                     f'kept {len(r.kept)} of {len(chosen)}; gaps {len(r.progress.get("gaps") or [])}; {r.windows} windows')
    return ok


def nofiles(): return files('nofiles')


def files(name='files'):
    msgs = sorted([m for m in phone() if m[3] != CHAT] + talk(60, OTHER, '', start_back=70), key=lambda m: m[0])
    # Every ninth message of the chat is a photo: no text, one file.
    own = [i for i, m in enumerate(msgs) if m[3] in (CHAT, OTHER)]
    photos = set(own[::9])
    msgs = [(m[0], m[1], '', m[3]) if i in photos else m for i, m in enumerate(msgs)]
    r = Run(name, msgs, CHAT, arguments=('-ub-same',)).play(recents=False)
    bad = {sorted(photos)[len(photos) // 2]} if name == 'files' else photos
    simctl('terminate', SIM, BID)
    simctl('launch', SIM, BID, '-ub-files', check=True)
    time.sleep(3)
    token, deaths, sent, names = 'test-token', 0, set(), [CHAT]
    folder = os.path.join(r.data, 'Library', 'Application Support', 'export')
    while True:
        name = names[-1]
        reply = post(token, 'begin', fields(name))
        died = False
        while reply.get('next') == 'files':
            if reply.get('hop') == 1: break
            wf, wt = wall(reply['wf']), wall(reply['wt'])
            found = [(i, m) for i, m in enumerate(msgs) if wf < m[0] < wt]
            for i, m in found:
                if m[3] != name or i not in photos: continue
                if i in bad: died = True; break
                request = urllib.request.Request(f'{API}/file', data=b'x' * (100 + i), method='POST', headers={
                    'X-Unbubble-Token': token, 'X-Unbubble-Date': iso(m[0]), 'X-Unbubble-Chat': urllib.parse.quote(name), 'X-Unbubble-Name': urllib.parse.quote(f'IMG_{i}.HEIC')})
                urllib.request.urlopen(request, timeout=30).read()
                sent.add(i)
            if died: break
            reply = post(token, 'files', fields(name, {'n': str(len(found)), 'bs': iso(wf), 'be': iso(wt)}))
        if died:
            deaths += 1
            assert deaths < 30, 'the same file ends every run'
            continue
        if reply.get('next') == 'files': continue
        post(token, 'finalize', fields(name))
        state = json.load(open(os.path.join(folder, 'progress.json')))
        if len(bad) > 1:
            pass_ = state['files']
            return report('nofiles', pass_['stoppedEarly'] is True and not state.get('token') and deaths <= 6, f'given up after {deaths} runs ended and {pass_["skipped"]} files')
        following = (state.get('files') or {}).get('name')
        if not state.get('token') or following in names: break
        names.append(following)
    time.sleep(1)
    saved = [json.loads(line) for line in open(os.path.join(folder, 'attachments.jsonl'))]
    return report('files', len(saved) == len(photos) - 1 == len(sent) and names == [CHAT, OTHER] and state['files']['skipped'] == 1,
                  f'{len(saved)} of {len(photos)} files saved, {state["files"]["skipped"]} given up on after {deaths} runs ended; names taken {names}')


def report(name, ok, detail):
    print(f'[{"PASS" if ok else "FAIL"}] {name}: {detail}', flush=True)
    return ok


def same(kept, wanted): return sorted(k['text'] for k in kept) == sorted(m[2] for m in wanted)


def plain():
    msgs = phone()
    chosen = [m for m in msgs if m[3] == CHAT]
    ok = True
    for end in ('latest', 'oldest'):
        r = Run(f'chat-{end}', msgs, CHAT, end).play()
        ok &= report(f'{CHAT}, capped reads from the {end} end',
                     same(r.kept, chosen) and r.progress.get('chat') == CHAT and r.progress.get('recipients') == [] and r.progress.get('finished') is True,
                     f'{r.windows} windows, {r.restarts} self-restarts; kept {len(r.kept)} of {len(chosen)}; readers {r.progress.get("readers")}')
    chosen = [m for m in msgs if m[3] == PHONE]
    r = Run('number', msgs, PHONE).play(recents=False)
    ok &= report(PHONE, same(r.kept, chosen), f'kept {len(r.kept)} of {len(chosen)}; {r.windows} windows')
    r = Run('group', msgs, GROUP).play(recents=False)
    ok &= report(GROUP, len(r.kept) == 0 and r.windows <= 2, f'refused after {r.windows} window(s)')
    return ok


def split():
    msgs = sorted([m for m in phone() if m[3] != CHAT] + talk(194, OTHER, ''), key=lambda m: m[0])
    both = [m for m in msgs if m[3] in (CHAT, OTHER)]
    r = Run('split', msgs, CHAT, arguments=('-ub-same',)).play(recents=False)
    ok = report('split, Yes', same(r.kept, both) and r.progress.get('also') == [OTHER], f'kept {len(r.kept)} of {len(both)}; also {r.progress.get("also")}; {r.windows} windows')
    way = r.directions()
    ok &= report('split, who sent what', way == {('Sent', 'mine'): len([m for m in both if m[1] == ME]), ('Received', 'theirs'): len([m for m in both if m[1] == ''])}, str(way))
    mine = [m for m in both if m[3] == CHAT]
    signed = [(m[0], CHAT, m[2], m[3]) if m[3] == OTHER else m for m in msgs]
    r = Run('split-signed', signed, CHAT).play(recents=False)
    ok &= report('split, signed with the contact\'s name', same(r.kept, both) and r.progress.get('also') == [OTHER], f'kept {len(r.kept)} of {len(both)} without asking')
    r = Run('split-unasked', msgs, CHAT).play(recents=False)
    ok &= report('split, not answered', same(r.kept, mine) and not r.progress.get('also'), f'kept {len(r.kept)} of {len(mine)}, nothing added unasked')
    return ok


def poison():
    msgs = phone() + [(NOW - dt.timedelta(days=100, seconds=5), CHAT, 'poison one', CHAT), (NOW - dt.timedelta(days=150, seconds=9), 'Mom', 'poison two', 'Mom')]
    msgs.sort(key=lambda m: m[0])
    chosen = [m for m in msgs if m[3] == CHAT and not m[2].startswith('poison')]
    r = Run('poison', msgs, CHAT, poison=('poison one', 'poison two')).play()
    lost = len(chosen) - len(r.kept)
    return report('poison', lost <= 2 and len(r.progress.get('gaps', [])) == 2 and r.progress.get('finished') is True,
                  f'kept {len(r.kept)} of {len(chosen)}; {r.deaths} runs ended; gaps of {[round((g["to"] - g["from"]) / 6e4) for g in r.progress.get("gaps", [])]} min')


def twice():
    msgs = phone()
    chosen = [m for m in msgs if m[3] == CHAT]
    r = Run('twice', msgs, CHAT, twice=True).play()
    return report('twice', same(r.kept, chosen), f'kept {len(r.kept)} of {len(chosen)} with {r.repeats} repeated deliveries')


def edges():
    base = (NOW - dt.timedelta(days=40)).replace(minute=0, second=0)
    msgs = [m for m in phone() if m[3] != CHAT]
    chosen = [(base + dt.timedelta(seconds=5 * i), ME if i % 3 else CHAT, f'sms {i}', CHAT) for i in range(9000)]
    msgs = sorted(msgs + chosen, key=lambda m: m[0])
    r = Run('edges', msgs, CHAT).play(recents=False)
    return report('edges', same(r.kept, chosen), f'kept {len(r.kept)} of {len(chosen)}; {r.windows} windows')


def blanks():
    msgs = phone(120) + [(m[0], '' if m[1] == '' else m[1], m[2], PHONE) for m in talk(60, PHONE, '', per_day=8, start_back=70)]
    # A photo and its caption in one second: no text on one, no sender on either.
    pair = NOW - dt.timedelta(days=30, seconds=77)
    msgs += [(pair, '', '', PHONE), (pair, '', 'caption', PHONE)]
    msgs = sorted([m if m[3] != CHAT else m for m in msgs], key=lambda m: m[0])
    chosen = [m for m in msgs if m[3] == PHONE]
    r = Run('blanks', msgs, PHONE, drops_blanks=True).play(recents=False)
    return report('blanks', same(r.kept, chosen), f'kept {len(r.kept)} of {len(chosen)}; {r.windows} windows; unread {r.progress.get("unread")}; labels {r.progress.get("labels")}')


def killed():
    msgs = phone()
    chosen = [m for m in msgs if m[3] == CHAT]
    r = Run('killed', msgs, CHAT, kill_at=6).play()
    return report('killed', same(r.kept, chosen), f'kept {len(r.kept)} of {len(chosen)} across a restart of the app')


def recent():
    msgs = [m for m in phone() if m[0] > NOW - dt.timedelta(days=20) or (m[3] == CHAT and m[2].endswith('0.0'))]
    r = Run('recent', msgs, 'Mom').play(recents=False)
    days = r.progress.get('phone', {})
    return report('recent', r.progress.get('isWhole') is True and sum(days.values()) >= len(msgs), f'{sum(days.values())} messages over {len(days)} days noted, the read went to its end: {r.progress.get("isWhole")}')


SCENARIOS = {f.__name__: f for f in (plain, split, poison, twice, edges, blanks, killed, recent, silence, cut, files, nofiles)}

if __name__ == '__main__':
    results = [SCENARIOS[name]() for name in (sys.argv[2:] or SCENARIOS)]
    sys.exit(0 if all(results) else 1)
