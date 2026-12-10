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
        'protocol': 44,
        'run': n,
        'start': time.time(),
        'players': ['Spieler 1', 'Spieler 2'],
        'badges': [0, 0],
        'ready': [False, False],
        'pairs': [],
        'history': [], # compatibility with older clients; always empty
        'archived_deaths': [0,0,0], # player 1, player 2, unattributed; completed runs only
        'death_stats_from': n, # earliest run covered by these counters
        'seeded': [False,False],
        'generating': [False,False],
        'seed_exists': [None,None],
        'observations': [{},{}],
        'live': [None,None],
        'connected': [False,False],
        'game': [False,False],
        'run_token': secrets.token_hex(12),
        'rev': 0,
    }


def migrate(s):
    # Keep only the run counter and current run; remove legacy archives permanently.
    s=copy.deepcopy(s)
    s['run']=max(1,int(s.get('run',1)),len(s.get('history',[]))+1)
    s['protocol']=44; s['history']=[]; s.pop('notes',None)
    s.setdefault('seeded',[True,True]) # an existing run is already in progress
    s.setdefault('observations',[{},{}]); s.setdefault('live',[None,None]); s.setdefault('run_token',secrets.token_hex(12))
    s.setdefault('connected',[False,False]);s.setdefault('game',[False,False])
    s.setdefault('generating',[False,False]);s.setdefault('seed_exists',[None,None])
    return s

def new_lobby(s, name):
    # New session, same seed/run counter. Never reuse the previous lobby's observations.
    n=fresh(s['run']);n['players'][0]=name;n['seeded']=s['seeded'][:];n['seed_exists']=[False,False];n['rev']=s['rev']+1
    return n

def seed_ready(s):
    # A previous ROM is not a completed seed for a new shared run.
    return all(s['connected']) and all(s['seeded']) and not any(s.get('generating',[False,False])) and all(v is True for v in s.get('seed_exists',[None,None]))

def lobby_ready(s):
    return seed_ready(s) and all(s.get('game',[False,False]))

def seed_label(s,p):
    if s.get('generating',[False,False])[p]:return 'Seed wird erstellt',False
    if seed_ready(s):return 'Seed bereit',True
    if s['seeded'][p] and s.get('seed_exists',[None,None])[p] is True and s['connected'][p]:return 'Warte auf beide Seeds',False
    return 'Seed ausstehend',False

def presence(s,p,connected,game,generating=None,seed_exists=None):
    # The game running and the readiness of the current run are independent facts.
    connected=bool(connected);game=bool(connected and game)
    old_gen=s.get('generating',[False,False])[p];old_exists=s.get('seed_exists',[None,None])[p]
    generating=bool(connected and (old_gen if generating is None else generating))
    seed_exists=old_exists if seed_exists is None else bool(seed_exists)
    if not connected:seed_exists=False
    if s['connected'][p]==connected and s['game'][p]==game and old_gen==generating and old_exists==seed_exists and ((game and not generating) or s['live'][p] is None):return s
    n=copy.deepcopy(s);n.setdefault('generating',[False,False]);n.setdefault('seed_exists',[None,None]);n['connected'][p]=connected;n['game'][p]=game;n['generating'][p]=generating;n['seed_exists'][p]=seed_exists
    if not game or generating:
        n['live'][p]=None
        # Do not compare HP across a disconnection; keep identity and confirmed deaths.
        for mon in n['observations'][p].values():mon['source']='offline'
    n['rev']+=1
    return n

def load():
    if DATA.exists():
        raw=json.loads(DATA.read_text(encoding='utf-8-sig')); s=migrate(raw)
        if s!=raw: persist(s)
        return s
    return fresh()


def persist(s):
    from engine import atomic_json
    DATA.parent.mkdir(parents=True,exist_ok=True)
    atomic_json(DATA, s)


def archive(s, result=None):
    n=fresh(s['run']+1); n['players']=s['players'][:]; n['rev']=s['rev']; n['connected']=s['connected'][:]; return n


def record_seed(s,p,token=None):
    # Host starts a shared run; each player must generate one local seed for it.
    # In a local session only the selected player's seed is relevant.
    if token is not None and token!=s['run_token']:raise ValueError('Run hat gewechselt.')
    if p==1 and s['seeded'][1]:return s # idempotent retry, never starts host's next run
    if s['seeded'][p]:s=archive(s)
    s['seeded'][p]=True; s['generating'][p]=False;s['seed_exists'][p]=True;s['observations'][p]={};s['live'][p]=None
    return s


def complete_pair(row):
    return all(row['mons']) and 'FEHLGESCHLAGEN' not in row['mons']

def visible_pair(row,grave=False):
    return complete_pair(row) and ((row['status']=='Tot')==grave) and row['status']!='Verloren'

def death_statistics(s):
    """Totals for complete lost Soul Links, retaining the existing attribution rule."""
    current = [0,0,0]
    for row in s['pairs']:
        mons = row.get('mons')
        if not isinstance(mons, list) or len(mons) != 2 or not visible_pair(row, True):
            continue
        player = row.get('death_player')
        current[player if type(player) is int and player in (0,1) else 2] += 1
    archived = s.get('archived_deaths', [0,0,0])
    return [a+b for a,b in zip(archived,current)], current


def snapshot(s,p,snap):
    from live import pair_area
    if not s['seeded'][p] or s.get('generating',[False,False])[p]:return s
    if snap.get('source') not in ('save','live'):raise ValueError('Unbekannte Datenquelle')
    mons=snap.get('mons');
    if not isinstance(mons,list) or len(mons)>936:raise ValueError('Ungültiger Pokémon-Bestand')
    obs=s['observations'][p]; clean=[]; seen=set(); source=snap['source']
    # Ambiguous multiple Pokémon in an area are left for explicit correction.
    area_counts={}
    for candidate in mons:
        if not isinstance(candidate,dict):raise ValueError('Ungültiges Pokémon')
        loc=candidate.get('location'); prior=obs.get(candidate.get('id')) or {}
        origin=prior.get('origin')
        area=pair_area({**candidate,'origin':origin} if origin in ('wild','gift','starter') else candidate) if type(loc)==int else None
        if area:area_counts[area]=area_counts.get(area,0)+1
    for m in mons:
        ident=m.get('id'); species=m.get('species'); loc=m.get('location'); name=m.get('name')
        if not isinstance(ident,str) or len(ident)!=24 or any(c not in '0123456789abcdef' for c in ident) or ident in seen or type(species)!=int or not 1<=species<=721 or type(loc)!=int or not 0<=loc<=65535 or not isinstance(name,str) or not name.strip() or len(name)>32:raise ValueError('Ungültiges Pokémon')
        seen.add(ident); hp=m.get('hp'); maxhp=m.get('maxhp'); level=m.get('level'); party=m.get('party') is True
        if party and (type(hp)!=int or type(maxhp)!=int or type(level)!=int or not 1<=maxhp<=999 or not 0<=hp<=maxhp or not 1<=level<=100):raise ValueError('Ungültige Teamdaten')
        origin=m.get('origin','unknown'); origin=origin if origin in ('wild','gift','starter','unknown') else 'unknown'
        previous=obs.get(ident)
        if previous and previous.get('origin') in ('wild','gift','starter'):origin=previous['origin']
        held=m.get('held_item')
        m=dict(id=ident,species=species,name=name,location=loc,origin=origin,party=party,hp=hp if party else None,maxhp=maxhp if party else None,level=level if party else None,shiny=m.get('shiny') is True)
        # Optional, read-only party metadata. Older peers and malformed optional
        # values must never invalidate otherwise valid Pokémon snapshots.
        if party and type(held)==int and 0<=held<=65535:m['held_item']=held
        clean.append(m); previous=obs.get(ident)
        row=next((x for x in s['pairs'] if x.get('ids',[None,None])[p]==ident),None)
        if row is None:
            area=pair_area(m)
            if area and area_counts.get(area)==1:
                if m['shiny'] and any(x['area'].casefold()==area.casefold() and x['mons'][p] and x.get('ids',[None,None])[p]!=ident for x in s['pairs']):
                    # No silent pairing of two independent shiny encounters.
                    area=None
            else:area=None
            if area:
                existing=next((x for x in s['pairs'] if x['area'].casefold()==area.casefold()),None)
                if existing is None:
                    existing=dict(area=area,mons=['',''],ids=[None,None],status='Box',cause='',death_player=None);s['pairs'].append(existing)
                ids=existing.setdefault('ids',[None,None])
                # Never override a manual catch, duplicate clause, failed catch or death.
                if existing['status']!='Verloren' and (existing['status']!='Tot' or not existing['mons'][p]) and not ids[p] and (not existing['mons'][p] or existing['mons'][p].casefold()==name.casefold()):
                    existing['mons'][p]=name;ids[p]=ident;row=existing
        # A manual display-name correction preserves identity; replace it only
        # when the actual game name/species changes (e.g. evolution).
        if row is not None and (not previous or previous.get('name')!=name or previous.get('species')!=species):
            row['mons'][p]=name
        ko_seen=bool(previous and (previous.get('ko_seen') or (previous.get('source')==source and previous.get('party') and previous.get('hp') not in (None,0) and hp==0 and party)))
        if row is not None and ko_seen and row['status'] not in ('Tot','Verloren'):row.update(status='Tot',cause='K. o. automatisch erkannt',death_player=p,death_time=time.time())
        obs[ident]={**m,'source':source,'ko_seen':ko_seen}
    # Team means both actual partners are observed in their parties; never revive a dead or failed pair.
    inventories=[{m['id']:m for m in ((s['live'][i] or {}).get('mons',[]))} if i!=p else {m['id']:m for m in clean} for i in range(2)]
    for row in s['pairs']:
        ids=row.get('ids',[None,None])
        if row['status'] in ('Tot','Verloren') or not all(ids):continue
        members=[inventories[i].get(ids[i]) for i in range(2)]
        # A missing Pokémon is not proof of death or a box move.
        if all(members):row['status']='Team' if all(m['party'] for m in members) else 'Box'
    badges=snap.get('badges');candies=snap.get('candies'); play=snap.get('playtime')
    if type(badges)==int and 0<=badges<=8:s['badges'][p]=max(s['badges'][p],badges)
    if s['connected'][p]:s['game'][p]=True
    s['live'][p]=dict(source=snap['source'],mons=clean,badges=badges if type(badges)==int and 0<=badges<=8 else None,candies=candies if type(candies)==int and 0<=candies<=1998 else None,playtime=play if type(play)==int and 0<=play<=360000000 else None)
    return s


STATE = fresh() # loaded after the engine module and user-data migration are ready

def apply(s, op):
    s = migrate(s)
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
        if row['status'] == 'Tot' and row['mons'][p]:
            raise ValueError('Totes Paar bleibt tot.')
        if row['mons'][p]!=name:row.setdefault('ids',[None,None])[p]=None
        row['mons'][p] = name
        if row['status']!='Tot' and (name == 'FEHLGESCHLAGEN' or 'FEHLGESCHLAGEN' in row['mons']):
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
    elif kind == 'presence':
        return presence(s,p,op.get('connected') is True,op.get('game') is True,op.get('generating'),op.get('seed_exists'))
    elif kind == 'seed':
        s=record_seed(s,p,op.get('run_token'))
    elif kind == 'snapshot':
        if op.get('run_token')!=s['run_token']:raise ValueError('Run hat gewechselt.')
        s=snapshot(s,p,op['snapshot'])
    elif kind == 'assign':
        row=s['pairs'][int(op['index'])]; ident=op['id']; mon=s['observations'][p].get(ident)
        if not mon or row['status']=='Tot':raise ValueError('Ungültige Zuordnung')
        for other in s['pairs']:
            if other is not row and other.get('ids',[None,None])[p]==ident:raise ValueError('Pokémon ist bereits zugeordnet')
        row.setdefault('ids',[None,None])[p]=ident; row['mons'][p]=mon['name']
        if row['status']=='Verloren' and 'FEHLGESCHLAGEN' not in row['mons']:row['status']='Box'
        if mon.get('ko_seen'):row.update(status='Tot',cause='K. o. automatisch erkannt',death_player=p,death_time=time.time())
    elif kind == 'classify':
        ident=op['id']; mon=s['observations'][p].get(ident); area=str(op.get('area','')).strip()[:100]
        if not mon or not area:raise ValueError('Pokémon und eindeutiges Gebiet erforderlich.')
        target=next((x for x in s['pairs'] if x['area'].casefold()==area.casefold()),None)
        old=next((x for x in s['pairs'] if x.get('ids',[None,None])[p]==ident),None)
        if old is target and target is not None:return s
        if old and old['status']=='Tot':raise ValueError('Tote Paare dürfen nicht umgeordnet werden.')
        if target and (target['status']=='Verloren' or (target['mons'][p] and (target.get('ids',[None,None])[p] or target['mons'][p].casefold()!=mon['name'].casefold())) or (target['status']=='Tot' and target['death_player']==p)):
            raise ValueError('Dieser Encounter ist bereits belegt oder verloren.')
        if old:
            old['ids'][p]=None;old['mons'][p]='';old['status']='Box'
            if not any(old['mons']):s['pairs'].remove(old)
        if target is None:
            target=dict(area=area,mons=['',''],ids=[None,None],status='Box',cause='',death_player=None);s['pairs'].append(target)
        target.setdefault('ids',[None,None])[p]=ident;target['mons'][p]=mon['name']
        if mon.get('ko_seen') and target['status']!='Tot':target.update(status='Tot',cause='K. o. automatisch erkannt',death_player=p,death_time=time.time())
    elif kind == 'correct_death':
        row=s['pairs'][int(op['index'])]
        if row.get('status')!='Tot' or row.get('cause')!='K. o. automatisch erkannt' or row.get('death_player')!=p:
            raise ValueError('Nur eine eigene automatisch erkannte Fehlmeldung kann korrigiert werden.')
        row.update(status='Box',cause='',death_player=None);row.pop('death_time',None)
        ident=row.get('ids',[None,None])[p]
        if ident in s['observations'][p]:s['observations'][p][ident]['ko_seen']=False
    elif kind == 'correct':
        row=s['pairs'][int(op['index'])]
        if row['status']=='Tot':raise ValueError('Todesfälle bleiben endgültig.')
        name=str(op['name']).strip()[:40]
        if not name:raise ValueError('Name fehlt')
        if name==row['mons'][p]:return s
        row['mons'][p]=name
        # A display name is not a Pokémon identity. Only an explicit legacy
        # failed encounter removes the assignment, never a name correction.
        if name=='FEHLGESCHLAGEN':row.setdefault('ids',[None,None])[p]=None
        if name=='FEHLGESCHLAGEN' or 'FEHLGESCHLAGEN' in row['mons']:row['status']='Verloren'
        elif row['status']=='Verloren':row['status']='Box'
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

    guest_seen=None

    def expire_guest(self,now=None):
        now=time.monotonic() if now is None else now
        with LOCK:
            state=self.get_state()
            if self.guest_seen is not None and now-self.guest_seen>8:
                self.guest_seen=None
                n=presence(state,1,False,False)
                if n is not state:self.commit_state(n)

    def get_state(self):
        return self.memory_state if hasattr(self, 'memory_state') else STATE

    def commit_state(self, n):
        global STATE
        if hasattr(self, 'memory_state'):
            self.memory_state = n
        else:
            persist(n)
            STATE = n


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
            self.reply(200, self.server.get_state())

    def do_POST(self):
        if not self.allowed():
            return self.reply(403, {'error': 'Lobby-Code falsch'})
        try:
            size = int(self.headers.get('Content-Length', '0'))
            assert 0 < size < 300000
            op = json.loads(self.rfile.read(size))
            assert op.get('kind') != 'reset'
            if op.get('protocol')!=44:raise ValueError('Beide Manager müssen V4.4 verwenden.')
            op['player'] = 1
            with LOCK:
                state = self.server.get_state()
                if op.get('kind')=='presence':
                    # Heartbeats use the current session, not a possibly outdated revision.
                    if op.get('run_token')!=state['run_token']:return self.reply(200,state)
                    self.server.guest_seen=time.monotonic() if op.get('connected') is True else None
                    n=presence(state,1,op.get('connected') is True,op.get('game') is True,op.get('generating'),op.get('seed_exists'))
                    if n is not state:self.server.commit_state(n)
                    return self.reply(200,self.server.get_state())
                if op.get('kind')=='seed':
                    if op.get('run_token')!=state['run_token']:return self.reply(409,{'error':'Run hat gewechselt.'})
                    if state['seeded'][1]:return self.reply(200,state) # retry after a lost response
                elif op.get('run_token')!=state['run_token'] or op['rev'] != state['rev']:
                    return self.reply(409, {'error': 'Stand geändert. Bitte erneut versuchen.'})
                n = apply(state, op)
                self.server.commit_state(n)
                self.reply(200, self.server.get_state())
        except Exception as e:
            self.reply(400, {'error': str(e) or 'Ungültige Aktion'})



def bot_operation(s,kind,*,species='',name='',area='',ident=None):
    """Create the same protocol payload as a guest. Synthetic data only."""
    from live import LOCATIONS, GIFT_SIGNATURES, pair_area
    op=dict(protocol=44,player=1,rev=s['rev'],run_token=s['run_token'])
    if kind=='connect':return dict(op,kind='name',value='Bot')
    if kind=='seed':return dict(op,kind='seed')
    if not s['seeded'][1]:raise ValueError('Bot-Seed zuerst bestätigen.')
    info=copy.deepcopy(s['live'][1] or {});mons=info.get('mons',[])
    m=next((x for x in mons if x['id']==ident),None)
    if kind in ('catch','evolve'):
        try:species=int(species)
        except (ValueError,TypeError):raise ValueError('Pokémon-ID 1–721 eingeben.')
        name=str(name).strip()[:32]
        if not 1<=species<=721 or not name:raise ValueError('Pokémon-ID und Name prüfen.')
    if kind=='catch':
        gift=next((k for k,v in GIFT_SIGNATURES.items() if v==area),None)
        loc=gift[0] if gift else next((k for k,v in LOCATIONS.items() if v==area),None)
        origin='starter' if area=='Starter' else 'gift' if gift else 'wild'
        if loc is None:raise ValueError('Fanggebiet auswählen.')
        if any(pair_area(x)==area for x in mons):raise ValueError('Bot hat hier bereits ein Pokémon gefangen.')
        party=sum(x['party'] for x in mons)<6
        mons.append(dict(id=secrets.token_hex(12),species=species,name=name,location=loc,origin=origin,party=party,hp=20 if party else None,maxhp=20 if party else None,level=5 if party else None,shiny=False))
    elif kind=='badge':
        info['badges']=min(8,s['badges'][1]+1)
    elif kind in ('level','evolve','move','ko'):
        if m is None:raise ValueError('Bot-Pokémon auswählen.')
        if kind=='evolve':
            if species==m['species']:raise ValueError('Entwicklung benötigt eine andere Pokémon-ID als die aktuelle.')
            m.update(species=species,name=name)
        elif kind=='move':
            party=not m['party']
            if party and sum(x['party'] for x in mons)>=6:raise ValueError('Bot-Team ist voll.')
            m.update(party=party,hp=20 if party else None,maxhp=20 if party else None,level=5 if party else None)
        elif not m['party']:raise ValueError('Pokémon muss im Team sein.')
        elif kind=='level':m['level']=min(100,m['level']+1)
        else:m['hp']=0
    else:raise ValueError('Unbekanntes Bot-Ereignis.')
    return dict(op,kind='snapshot',snapshot=dict(source='live',mons=mons,badges=info.get('badges',min(8,s['badges'][1])),candies=info.get('candies'),playtime=info.get('playtime')))
