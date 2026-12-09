import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import json, pathlib, time, subprocess, os, threading, secrets, socket, urllib.request, urllib.error, copy, hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from localdata import DATA_DIR

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = DATA_DIR / 'tracker.json'
CONFIG = DATA_DIR / 'config.json'
INTERNAL_SCRIPT = ROOT / 'internal' / 'run_randomizer.ps1'
AZAHAR_TXT = ROOT / 'internal' / 'azahar_path.txt'
LOCK = threading.RLock()
CAPS = [12,25,32,34,37,42,48,59,65,68]

COLORS = {
    'bg': '#0b0f14',
    'sidebar': '#10151d',
    'sidebar_hover': '#161d28',
    'surface': '#141a22',
    'panel': '#1a212c',
    'panel_2': '#202836',
    'border': '#273142',
    'text': '#edf2f7',
    'muted': '#9aa4b2',
    'accent': '#ff4d6d',
    'accent_hover': '#ff6a85',
    'success': '#58c58f',
    'warning': '#f0b35a',
    'danger': '#ff7a90',
    'input': '#202733',
    'tree_bg': '#151b24',
    'tree_sel': '#7a2036'
}


def fresh(n=1):
    return {
        'run': n,
        'start': time.time(),
        'players': ['Spieler 1', 'Spieler 2'],
        'badges': [0, 0],
        'ready': [False, False],
        'pairs': [],
        'notes': '',
        'history': [],
        'rev': 0,
    }


def load():
    if DATA.exists():
        return json.loads(DATA.read_text(encoding='utf-8-sig'))
    return fresh()


STATE = load()


def persist(s):
    from engine import atomic_json
    atomic_json(DATA, s)


def archive(s, result):
    h = dict(
        run=s['run'], players=s['players'][:], badges=s['badges'][:],
        duration=round(time.time() - s['start']), start=s['start'], ended=time.time(), pairs=copy.deepcopy(s['pairs']),
        notes=s['notes'], result=result,
    )
    n = fresh(s['run'] + 1)
    n['players'] = s['players'][:]
    n['history'] = s['history'] + [h]
    n['rev'] = s['rev']
    return n


def apply(s, op):
    s = copy.deepcopy(s)
    kind = op['kind']
    p = int(op.get('player', 0))
    assert p in (0, 1)
    if kind == 'encounter':
        area = op['area'].strip()
        name = op['name'].strip()
        assert area and name
        row = next((x for x in s['pairs'] if x['area'].casefold() == area.casefold()), None)
        if row is None:
            row = dict(area=area, mons=['', ''], status='Box', cause='', death_player=None)
            s['pairs'].append(row)
        if row['status'] == 'Tot':
            raise ValueError('Totes Paar bleibt tot.')
        row['mons'][p] = name
        if name == 'FEHLGESCHLAGEN' or 'FEHLGESCHLAGEN' in row['mons']:
            row['status'] = 'Verloren'
        elif row['status'] == 'Verloren':
            row['status'] = 'Box'
    elif kind == 'status':
        row = s['pairs'][int(op['index'])]
        status = op['status']
        if row['status'] == 'Tot':
            raise ValueError('Totes Paar bleibt tot.')
        if status not in ('Team', 'Box', 'Tot'):
            raise ValueError('Status ungültig')
        if not all(row['mons']) or 'FEHLGESCHLAGEN' in row['mons']:
            raise ValueError('Paar nicht vollständig gefangen.')
        team_limit = 6 if min(s['badges']) >= 8 else 4
        if status == 'Team' and row['status'] != 'Team' and sum(x['status'] == 'Team' for x in s['pairs']) >= team_limit:
            raise ValueError('Teamlimit erreicht.')
        row['status'] = status
        if status == 'Tot':
            row['cause'] = op.get('cause', '')
            row['death_player'] = p
            row['death_time'] = time.time()
    elif kind == 'progress':
        s['badges'][p] = max(0, min(10, int(op['value'])))
    elif kind == 'name':
        s['players'][p] = op['value'].strip()[:40] or f'Spieler {p+1}'
    elif kind == 'notes':
        s['notes'] = op['value'][:20000]
    elif kind == 'ready':
        s['ready'][p] = not s['ready'][p]
    elif kind == 'reset':
        s = archive(s, op.get('result', 'Abgebrochen'))
    else:
        raise ValueError('Unbekannte Aktion')
    s['rev'] += 1
    return s


class Server(ThreadingHTTPServer):
    daemon_threads = True


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, body):
        raw = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def allowed(self):
        return self.path == '/state' and secrets.compare_digest(self.headers.get('Authorization', ''), self.server.token)

    def do_GET(self):
        if not self.allowed():
            return self.reply(403, {'error': 'Lobby-Code falsch'})
        with LOCK:
            self.reply(200, STATE)

    def do_POST(self):
        global STATE
        if not self.allowed():
            return self.reply(403, {'error': 'Lobby-Code falsch'})
        try:
            size = int(self.headers.get('Content-Length', '0'))
            assert 0 < size < 100000
            op = json.loads(self.rfile.read(size))
            assert op.get('kind') != 'reset'
            op['player'] = 1
            with LOCK:
                if op['rev'] != STATE['rev']:
                    return self.reply(409, {'error': 'Stand geändert. Bitte erneut versuchen.'})
                n = apply(STATE, op)
                persist(n)
                STATE = n
                self.reply(200, STATE)
        except Exception as e:
            self.reply(400, {'error': str(e) or 'Ungültige Aktion'})

