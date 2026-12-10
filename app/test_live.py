import copy, json, struct, tempfile, pathlib, threading, urllib.request, urllib.error, unittest
from unittest.mock import patch
import core, engine, live, startsave
from test_manager import synthetic_save

# Independent reference encryption permutation table (PKHeX BlockPosition + inverse).
PERM=('0123','0132','0213','0312','0231','0321','1023','1032','2013','3012','2031','3021','1203','1302','2103','3102','2301','3201','1230','1320','2130','3120','2310','3210')
INV=(0,1,2,4,3,5,6,7,12,18,13,19,8,10,14,20,16,22,9,11,15,21,17,23)
def fixture(sv=0,species=25,hp=17,location=12,party=True,ec_low=1234,pid=0x9a8b7c6d,metlevel=5,ball=4,memory=1,held_item=0):
    ec=(sv<<13)|ec_low; raw=bytearray(260)
    struct.pack_into('<I',raw,0,ec);struct.pack_into('<H',raw,8,species);struct.pack_into('<H',raw,0x0a,held_item);struct.pack_into('<I',raw,12,0x87654321);struct.pack_into('<I',raw,0x18,pid)
    raw[0x40:0x40+12]='Pika12'.encode('utf-16-le');struct.pack_into('<H',raw,0xda,location);raw[0xdf]=25;raw[0xdd]=metlevel;raw[0xdc]=ball;raw[0xcd]=memory
    struct.pack_into('<H',raw,6,sum(struct.unpack('<112H',raw[8:232]))&0xffff)
    raw[0xec]=15;struct.pack_into('<HH',raw,0xf0,hp,30)
    shuffled=b''.join(raw[8+56*int(k):8+56*(int(k)+1)] for k in PERM[INV[sv%24]])
    return bytes(raw[:8])+bytes(live.crypt(shuffled,ec))+(bytes(live.crypt(raw[232:],ec)) if party else b'')

def sample(id='a'*24,area=12,hp=10,name='Pikachu',species=25,party=True,source='live',origin='wild'):
    return dict(source=source,mons=[dict(id=id,origin=origin,location=area,name=name,species=species,party=party,hp=hp if party else None,maxhp=20 if party else None,level=5 if party else None)],badges=1,candies=1998,playtime=300)

def op(s,kind,p=0,**kw):return core.apply(s,dict(kind=kind,player=p,**kw))
def snap(s,p,sample):return op(s,'snapshot',p,run_token=s['run_token'],snapshot=sample)
def started():
    s=core.fresh();s=op(s,'seed',0,run_token=s['run_token']);return op(s,'seed',1,run_token=s['run_token'])

class DecodeTests(unittest.TestCase):
    def test_all_shuffle_values(self):
        for sv in range(32):
            with self.subTest(sv=sv):
                m=live.decode(fixture(sv),party=True);self.assertEqual((m['species'],m['name'],m['location'],m['level'],m['hp'],m['maxhp']),(25,'Pika12',12,15,17,30))
    def test_held_item_all_shuffle_values(self):
        for sv in range(32):
            with self.subTest(sv=sv):
                self.assertEqual(live.decode(fixture(sv,held_item=234),party=True)['held_item'],234)
        self.assertEqual(live.decode(fixture(7,held_item=158),party=True,separated=True)['held_item'],158)
        self.assertEqual(live.decode(fixture(),party=True)['held_item'],0)
        self.assertEqual(live.item_info(234),('Überreste','leftovers'))
        self.assertEqual(live.item_info(158),('Tsitrubeere','sitrus-berry'))
        self.assertEqual(live.item_info(0),('Kein Item',None))
        self.assertEqual(live.item_info(None),('Item unbekannt',None))
        self.assertEqual(live.item_info(65535),('Item #65535',None))

    def test_item_sprite_path(self):
        with patch.object(live,'_sprite_download',return_value=b'png') as fetch:
            self.assertEqual(live.item_sprite(234),b'png')
            fetch.assert_called_once_with('items/leftovers.png')
            with self.assertRaises(ValueError):live.item_sprite(0)
            self.assertEqual(fetch.call_count,1)

    def test_corrupt(self):
        b=bytearray(fixture(3));b[100]^=1
        with self.assertRaises(ValueError):live.decode(b,party=True)
    def test_stable_identity_evolution(self):
        self.assertEqual(live.decode(fixture(species=25),party=True)['id'],live.decode(fixture(species=26),party=True)['id'])
    def test_save_team_box(self):
        b=bytearray(synthetic_save());b[startsave.PARTY_COUNT]=1;b[0x14200:0x14200+260]=fixture(5);b[0x22600:0x22600+232]=fixture(8,species=26,party=False,ec_low=3456)
        b[0x420c]=7;struct.pack_into('<HBB',b,0x1800,2,3,4)
        for i,pos,n,meta in startsave.blocks():struct.pack_into('<IHH',b,meta,n,i,startsave.crc(b[pos:pos+n]))
        x=live.save_snapshot(b);self.assertEqual(len(x['mons']),2);self.assertEqual(x['badges'],3);self.assertEqual(x['playtime'],7384);self.assertEqual([m['party'] for m in x['mons']],[True,False])
    def test_rpc_only_party_ranges(self):
        class Fake:
            def select_y(self):pass
            def read(self,addr,n):
                if addr==live.PARTY and n==232:return fixture(7)[:232]
                if addr==live.PARTY+344 and n==22:return fixture(7)[232:254]
                if addr in [live.PARTY+i*live.STRIDE for i in range(1,6)] and n==232:return bytes(232)
                raise AssertionError((addr,n))
        self.assertEqual(live.live_party(Fake())[0]['hp'],17)
        with patch.object(live.RPC,'__init__',return_value=None):
            r=live.RPC()
            with self.assertRaises(ValueError):r.read(live.PARTY+232,112)

class StateTests(unittest.TestCase):
    def test_optional_held_item_updates_and_legacy_snapshot(self):
        s=started(); data=sample()
        data['mons'][0]['held_item']=234
        s=snap(s,0,data)
        self.assertEqual(s['live'][0]['mons'][0]['held_item'],234)
        self.assertEqual(s['observations'][0]['a'*24]['held_item'],234)
        data['mons'][0]['held_item']=0
        s=snap(s,0,data)
        self.assertEqual(s['live'][0]['mons'][0]['held_item'],0)
        for bad in (None,True,-1,65536,'234'):
            data['mons'][0]['held_item']=bad
            s=snap(s,0,data)
            self.assertNotIn('held_item',s['live'][0]['mons'][0])
        s=snap(s,0,sample())
        self.assertNotIn('held_item',s['live'][0]['mons'][0])
        self.assertEqual(len(s['pairs']),1)

    def test_fifth_team_pair_is_observed_not_rejected_or_deleted(self):
        s=started()
        def five(p):
            mons=[sample(id=f'{p*10+i+1:024x}',area=area,name=f'P{p}-{i}')['mons'][0]
                  for i,area in enumerate((12,16,20,28,34))]
            return dict(source='live',mons=mons,badges=1)
        a,b=five(0),five(1)
        s=snap(s,0,a);s=snap(s,1,b)
        self.assertEqual(sum(row['status']=='Team' for row in s['pairs']),5)
        self.assertEqual(len(s['pairs']),5)
        a['mons'][-1].update(party=False,hp=None,maxhp=None,level=None)
        s=snap(s,0,a)
        self.assertEqual(sum(row['status']=='Team' for row in s['pairs']),4)
        self.assertEqual(s['pairs'][-1]['status'],'Box')
        with self.assertRaisesRegex(ValueError,'Teamlimit'):
            op(s,'status',0,index=4,status='Team')
        self.assertEqual(len(s['pairs']),5)
        self.assertEqual(sum(row['status']=='Tot' for row in s['pairs']),0)
        s=snap(s,0,five(0))
        self.assertEqual(sum(row['status']=='Team' for row in s['pairs']),5)

    def test_pair_and_death(self):
        s=started();s=snap(s,0,sample());s=snap(s,1,sample(id='b'*24,name='B',species=26));self.assertEqual(s['pairs'][0]['status'],'Team');s=snap(s,0,sample(hp=0));self.assertEqual(s['pairs'][0]['status'],'Tot');s=snap(s,0,sample(hp=10));self.assertEqual(s['pairs'][0]['status'],'Tot')
    def test_evolution(self):
        s=snap(started(),0,sample());s=snap(s,0,sample(species=26,name='Raichu'));self.assertEqual(len(s['pairs']),1);self.assertEqual(s['pairs'][0]['mons'][0],'Raichu')
    def test_unchanged_correction_preserves_identity_and_revision(self):
        s=snap(started(),0,sample());s=snap(s,1,sample(id='b'*24,name='B',species=26));n=op(s,'correct',0,index=0,name='Pikachu')
        self.assertEqual(n,s);self.assertEqual(n['pairs'][0]['ids'][0],'a'*24)
    def test_name_correction_preserves_sprite_and_ko_tracking(self):
        s=snap(started(),0,sample());s=snap(s,1,sample(id='b'*24,name='B',species=26));s=op(s,'correct',0,index=0,name='Sparky')
        self.assertEqual(s['pairs'][0]['ids'][0],'a'*24);self.assertEqual(s['observations'][0]['a'*24]['species'],25)
        s=snap(s,0,sample(hp=8));self.assertEqual(s['pairs'][0]['mons'][0],'Sparky');self.assertEqual(s['pairs'][0]['status'],'Team')
        s=snap(s,0,sample(hp=0));self.assertEqual(s['pairs'][0]['status'],'Tot');self.assertEqual(s['pairs'][0]['mons'][0],'Sparky')
    def test_name_correction_still_updates_on_evolution(self):
        s=snap(started(),0,sample());s=op(s,'correct',0,index=0,name='Sparky');s=snap(s,0,sample(species=26,name='Raichu'))
        self.assertEqual(s['pairs'][0]['mons'][0],'Raichu');self.assertEqual(s['pairs'][0]['ids'][0],'a'*24)
    def test_source_change_not_death(self):
        s=snap(started(),0,sample());s=snap(s,0,sample(hp=0,source='save'));self.assertNotEqual(s['pairs'][0]['status'],'Tot')
    def test_missing_not_death(self):
        s=snap(started(),0,sample());s=snap(s,0,dict(source='live',mons=[]));self.assertNotEqual(s['pairs'][0]['status'],'Tot')
    def test_ambiguous_area(self):
        s=started();a=sample();a['mons']+=sample(id='b'*24)['mons'];s=snap(s,0,a);self.assertEqual(s['pairs'],[])
    def test_failed_encounter_not_overwritten(self):
        s=op(started(),'encounter',0,area='Route 2',name='FEHLGESCHLAGEN');s=snap(s,0,sample());self.assertEqual(s['pairs'][0]['mons'][0],'FEHLGESCHLAGEN')
    def test_seed_and_token(self):
        s=started();old=s['run_token'];s=snap(s,0,sample());s=op(s,'seed',0,run_token=old);self.assertEqual(s['run'],2);self.assertEqual(s['pairs'],[]);self.assertEqual(s['observations'],[{},{}]);self.assertEqual(s['seeded'],[True,False]);self.assertEqual(s['history'],[])
        with self.assertRaises(ValueError):op(s,'snapshot',1,run_token=old,snapshot=sample())
        s=op(s,'seed',1,run_token=s['run_token']);n=op(s,'seed',1,run_token=s['run_token']);self.assertEqual(n['run'],2);self.assertEqual(n['seeded'],[True,True])
    def test_migration_removes_history_and_notes(self):
        s=core.fresh(6);s['history']=[{'pairs':[{'mons':['secretold','old']}]}];s['notes']='old note';n=core.migrate(s);self.assertEqual(n['run'],6);self.assertEqual(n['history'],[]);self.assertNotIn('notes',n);self.assertNotIn('secretold',json.dumps(n))
    def test_lobby_retry_and_old_token(self):
        before=core.STATE
        with tempfile.TemporaryDirectory() as d,patch.object(core,'DATA',pathlib.Path(d)/'tracker.json'):
            core.STATE=started();old=core.STATE['run_token'];core.STATE=op(core.STATE,'seed',0,run_token=old);token=core.STATE['run_token']
            srv=core.Server(('127.0.0.1',0),core.Handler);srv.token='test';threading.Thread(target=srv.serve_forever,daemon=True).start()
            def post(**kw):
                req=urllib.request.Request(f'http://127.0.0.1:{srv.server_port}/state',headers={'Authorization':'test','Content-Type':'application/json'},data=json.dumps(dict(protocol=44,rev=-1,**kw)).encode())
                with urllib.request.urlopen(req,timeout=2) as r:return json.load(r)
            try:
                with self.assertRaises(urllib.error.HTTPError) as e:post(kind='seed',run_token=old)
                self.assertEqual(e.exception.code,409)
                a=post(kind='seed',run_token=token);b=post(kind='seed',run_token=token);self.assertEqual(a,b);self.assertEqual(b['run'],2);self.assertEqual(b['seeded'],[True,True]);self.assertEqual(json.loads(core.DATA.read_text())['run'],2)
            finally:srv.shutdown();srv.server_close();core.STATE=before


class SimulatorTests(unittest.TestCase):
    def test_isolated_http_bot_lifecycle(self):
        original=copy.deepcopy(core.STATE)
        with tempfile.TemporaryDirectory() as d,patch.object(core,'DATA',pathlib.Path(d)/'tracker.json'):
            core.persist(original); before=core.DATA.read_bytes()
            srv=core.Server(('127.0.0.1',0),core.Handler);srv.token='test';srv.memory_state=core.fresh();srv.memory_state['seeded'][0]=True
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            def event(kind,**kw):
                url=f'http://127.0.0.1:{srv.server_port}/state'; headers={'Authorization':'test','Content-Type':'application/json'}
                with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=2) as r:n=json.load(r)
                data=core.bot_operation(n,kind,**kw)
                with urllib.request.urlopen(urllib.request.Request(url,headers=headers,data=json.dumps(data).encode()),timeout=2) as r:return json.load(r)
            try:
                self.assertEqual(event('connect')['players'][1],'Bot')
                n=event('seed');self.assertEqual(event('seed'),n)
                with core.LOCK:srv.commit_state(snap(srv.get_state(),0,sample()))
                n=event('catch',species=448,name='Lucario',area='Route 2');ident=n['pairs'][0]['ids'][1];self.assertEqual(n['pairs'][0]['status'],'Team')
                n=event('level',ident=ident);self.assertEqual(n['live'][1]['mons'][0]['level'],6)
                n=event('evolve',ident=ident,species=25,name='Pikachu')
                self.assertEqual(n['pairs'][0]['mons'][1],'Pikachu');self.assertEqual(n['pairs'][0]['ids'][1],ident)
                self.assertEqual((n['live'][1]['mons'][0]['species'],n['live'][1]['mons'][0]['name'],n['live'][1]['mons'][0]['id']),(25,'Pikachu',ident))
                self.assertEqual(n['observations'][1][ident]['species'],25);self.assertEqual(len(n['pairs']),1)
                self.assertTrue(core.visible_pair(n['pairs'][0]));self.assertEqual(n['pairs'][0]['area'],'Route 2')
                n=event('move',ident=ident);self.assertEqual(n['pairs'][0]['status'],'Box');n=event('move',ident=ident);self.assertEqual(n['pairs'][0]['status'],'Team')
                self.assertEqual(event('badge')['badges'][1],1)
                n=event('ko',ident=ident);self.assertEqual(n['pairs'][0]['death_player'],1);self.assertEqual(n['pairs'][0]['status'],'Tot')
                self.assertTrue(core.visible_pair(n['pairs'][0],True));self.assertFalse(core.visible_pair(n['pairs'][0]))
                self.assertEqual(n['pairs'][0]['mons'][1],'Pikachu');self.assertEqual(n['observations'][1][ident]['species'],25);self.assertEqual(n['pairs'][0]['ids'][1],ident)
                with core.LOCK:srv.commit_state(op(srv.get_state(),'seed',0,run_token=n['run_token']))
                self.assertEqual(event('seed')['run'],2);self.assertEqual(srv.get_state()['pairs'],[])
                self.assertEqual(core.STATE,original);self.assertEqual(core.DATA.read_bytes(),before)
            finally:srv.shutdown();srv.server_close()
    def test_bot_validation(self):
        s=started()
        for kw in [dict(species=0,name='A',area='Route 2'),dict(species=25,name='',area='Route 2'),dict(species=25,name='A',area='unbekannt')]:
            with self.assertRaises(ValueError):core.bot_operation(s,'catch',**kw)
        with self.assertRaises(ValueError):core.bot_operation(s,'ko',ident='a'*24)
    def test_bot_evolution_rejects_unchanged_species(self):
        s=started();s=core.apply(s,core.bot_operation(s,'catch',species=25,name='Pikachu',area='Route 2'))
        ident=s['live'][1]['mons'][0]['id'];before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,'andere Pokémon-ID'):core.bot_operation(s,'evolve',ident=ident,species=25,name='Pikachu')
        self.assertEqual(s,before)
    def test_role_from_http_not_client(self):
        s=core.fresh();srv=core.Server(('127.0.0.1',0),core.Handler);srv.token='test';srv.memory_state=s
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        try:
            data=json.dumps(dict(protocol=44,kind='name',value='Gast',player=0,rev=s['rev'],run_token=s['run_token'])).encode()
            req=urllib.request.Request(f'http://127.0.0.1:{srv.server_port}/state',headers={'Authorization':'test','Content-Type':'application/json'},data=data)
            with urllib.request.urlopen(req,timeout=2) as r:n=json.load(r)
            self.assertEqual(n['players'],['Spieler 1','Gast'])
        finally:srv.shutdown();srv.server_close()

class PresenceTests(unittest.TestCase):
    def test_new_lobby_clears_previous_session(self):
        s=started();s=snap(s,0,sample());s=snap(s,1,sample(id='b'*24));s['run']=9
        n=core.new_lobby(s,'Host')
        self.assertEqual(n['run'],9);self.assertEqual(n['seeded'],[True,True]);self.assertEqual(n['pairs'],[]);self.assertEqual(n['badges'],[0,0]);self.assertEqual(n['live'],[None,None]);self.assertEqual(n['observations'],[{},{}]);self.assertNotEqual(n['run_token'],s['run_token']);self.assertFalse(core.lobby_ready(n))
    def test_disconnect_clears_live_but_does_not_revive_death(self):
        s=started();s=core.presence(s,0,True,True);s=core.presence(s,1,True,True);s=snap(s,0,sample());s=snap(s,1,sample(id='b'*24));s=snap(s,0,sample(hp=0));self.assertTrue(core.lobby_ready(s))
        n=core.presence(s,0,True,False);self.assertFalse(core.lobby_ready(n));self.assertIsNone(n['live'][0]);self.assertEqual(n['pairs'][0]['status'],'Tot');self.assertEqual(n['observations'][0]['a'*24]['source'],'offline');self.assertIs(core.presence(n,0,True,False),n)
    def test_heartbeat_expiry_and_stale_token(self):
        srv=core.Server(('127.0.0.1',0),core.Handler);srv.token='test';srv.memory_state=started()
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        def post(token,game=True):
            req=urllib.request.Request(f'http://127.0.0.1:{srv.server_port}/state',headers={'Authorization':'test','Content-Type':'application/json'},data=json.dumps(dict(protocol=44,kind='presence',run_token=token,connected=True,game=game)).encode())
            with urllib.request.urlopen(req,timeout=2) as r:return json.load(r)
        try:
            token=srv.get_state()['run_token'];self.assertFalse(post('old')['connected'][1]);n=post(token);self.assertTrue(n['game'][1]);self.assertEqual(post(token)['rev'],n['rev']);srv.expire_guest(srv.guest_seen+9);self.assertFalse(srv.get_state()['connected'][1]);self.assertFalse(srv.get_state()['game'][1]);self.assertTrue(post(token)['connected'][1])
        finally:srv.shutdown();srv.server_close()
    def test_closed_game_never_uses_saved_snapshot(self):
        with tempfile.TemporaryDirectory() as d,patch.object(engine,'save_parent',return_value=pathlib.Path(d)),patch.object(live,'RPC',side_effect=OSError('closed')):
            p=pathlib.Path(d)/engine.TITLE_FOLDER/'data'/'00000001'/'main';p.parent.mkdir(parents=True);p.write_bytes(b'old')
            with patch.object(live,'save_snapshot',return_value=sample(source='save')):
                x=live.Reader().read({});self.assertEqual(x['source'],'waiting');self.assertFalse(x['active']);self.assertEqual(x['mons'],[])
    def test_running_title_before_starter_is_active(self):
        class R:
            def select_y(self):pass
            def close(self):pass
        with tempfile.TemporaryDirectory() as d,patch.object(engine,'save_parent',return_value=pathlib.Path(d)),patch.object(live,'RPC',return_value=R()),patch.object(live,'live_party',side_effect=ValueError('no team')):
            x=live.Reader().read({});self.assertTrue(x['active']);self.assertEqual(x['source'],'waiting')

class LobbyStatusTests(unittest.TestCase):
    def test_seed_green_only_for_both_players(self):
        s=started()
        s=core.presence(s,0,True,True,False,True)
        self.assertFalse(core.seed_ready(s))
        s=core.presence(s,1,True,True,False,False)
        self.assertFalse(core.seed_ready(s))
        self.assertEqual(core.seed_label(s,0),('Warte auf beide Seeds',False))
        s=core.presence(s,1,True,True,False,True)
        self.assertTrue(core.seed_ready(s));self.assertTrue(core.lobby_ready(s))
        self.assertEqual(core.seed_label(s,0),('Seed bereit',True))
        self.assertEqual(core.seed_label(s,1),('Seed bereit',True))
        s=core.presence(s,0,True,False,True,True)
        self.assertFalse(core.seed_ready(s));self.assertEqual(core.seed_label(s,0),('Seed wird erstellt',False));self.assertFalse(core.seed_label(s,1)[1])
        s=core.presence(s,0,True,False,False,False)
        self.assertFalse(core.seed_ready(s))
    def test_host_new_run_requires_new_guest_seed(self):
        s=started();s=core.presence(s,0,True,True,True,True);s=core.presence(s,1,True,True,False,True)
        n=op(s,'seed',0,run_token=s['run_token']);self.assertEqual(n['run'],s['run']+1);self.assertEqual(n['generating'],[False,False]);self.assertEqual(n['seeded'],[True,False]);self.assertFalse(core.seed_ready(n))
        n=core.presence(n,1,True,False,False,True);self.assertFalse(core.seed_ready(n))
        n=op(n,'seed',1,run_token=n['run_token']);self.assertTrue(core.seed_ready(n))
        self.assertFalse(core.lobby_ready(n))
    def test_http_guest_generating_close_reopen_and_timeout(self):
        srv=core.Server(('127.0.0.1',0),core.Handler);srv.token='test';srv.memory_state=core.presence(started(),0,True,True,False,True)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        def post(**fields):
            data=dict(protocol=44,kind='presence',run_token=srv.get_state()['run_token'],connected=True,game=True,generating=False,seed_exists=True);data.update(fields)
            req=urllib.request.Request(f'http://127.0.0.1:{srv.server_port}/state',headers={'Authorization':'test','Content-Type':'application/json'},data=json.dumps(data).encode())
            with urllib.request.urlopen(req,timeout=2) as r:return json.load(r)
        try:
            self.assertTrue(core.lobby_ready(post()))
            n=post(game=False,generating=True);self.assertFalse(n['game'][1]);self.assertTrue(n['generating'][1]);self.assertFalse(core.seed_ready(n))
            self.assertFalse(core.seed_ready(post(game=False,seed_exists=False)))
            n=post(game=False);self.assertTrue(core.seed_ready(n));self.assertFalse(core.lobby_ready(n))
            self.assertTrue(core.lobby_ready(post()))
            srv.expire_guest(srv.guest_seen+9);self.assertFalse(core.seed_ready(srv.get_state()))
        finally:srv.shutdown();srv.server_close()
    def test_rpc_probe_needs_no_save_path(self):
        class R:
            def select_y(self):pass
            def close(self):pass
        with patch.object(live,'RPC',return_value=R()):self.assertTrue(live.game_running())
        with patch.object(live,'RPC',side_effect=OSError('closed')):self.assertFalse(live.game_running())
    def test_invalid_save_path_does_not_hide_running_title(self):
        class R:
            def select_y(self):pass
            def close(self):pass
        with patch.object(live,'RPC',return_value=R()),patch.object(live,'live_party',return_value=sample()['mons']):
            x=live.Reader().read({});self.assertTrue(x['active']);self.assertEqual(x['source'],'live')

class GiftPairTests(unittest.TestCase):
    def test_decoded_origin(self):
        for loc,level,mem,expected in [(10,5,3,'starter'),(62,30,3,'gift'),(62,30,1,'wild'),(62,30,0,'unknown'),(12,5,1,'wild'),(22,10,3,'gift')]:
            self.assertEqual(live.decode(fixture(location=loc,metlevel=level,memory=mem),party=True)['origin'],expected)
    def test_same_area_gift_and_wild(self):
        s=started()
        for p in (0,1):
            a=sample(id=str(p+1)*24,area=62,origin='wild');a['mons']+=sample(id=str(p+3)*24,area=62,origin='gift')['mons'];s=snap(s,p,a)
            if p==0:self.assertFalse(any(core.visible_pair(x) for x in s['pairs']))
        self.assertEqual({x['area'] for x in s['pairs'] if core.visible_pair(x)},{'Route 12','Geschenk · Route 12'})
    def test_uncertain_and_manual(self):
        s=snap(started(),0,sample(area=62,origin='unknown'));self.assertFalse(s['pairs']);s=op(s,'classify',id='a'*24,area='Geschenk · Route 12');s=snap(s,1,sample(id='b'*24,area=62,origin='gift'));self.assertTrue(core.visible_pair(s['pairs'][0]));self.assertEqual(s['pairs'][0]['area'],'Geschenk · Route 12')
    def test_death_before_other_player_catches(self):
        s=snap(started(),0,sample());s=snap(s,0,sample(hp=0));self.assertFalse(core.visible_pair(s['pairs'][0],True));s=snap(s,1,sample(id='b'*24));self.assertTrue(core.visible_pair(s['pairs'][0],True));self.assertFalse(core.visible_pair(s['pairs'][0]))
    def test_pending_failure_hidden(self):
        s=op(started(),'encounter',0,area='Route 2',name='FEHLGESCHLAGEN');s=op(s,'encounter',1,area='Route 2',name='Pika');self.assertFalse(core.visible_pair(s['pairs'][0]));self.assertFalse(core.visible_pair(s['pairs'][0],True))
    def test_bot_gift_and_wild(self):
        s=started();s=core.apply(s,core.bot_operation(s,'catch',species=25,name='A',area='Route 12'));s=core.apply(s,core.bot_operation(s,'catch',species=26,name='B',area='Geschenk · Route 12'));self.assertEqual({x['area'] for x in s['pairs']},{'Route 12','Geschenk · Route 12'})
    def test_duplicate_gift_ambiguous(self):
        a=sample(area=44,origin='gift');a['mons']+=sample(id='b'*24,area=44,origin='gift')['mons'];s=snap(started(),0,a);self.assertEqual(s['pairs'],[])

if __name__=="__main__":unittest.main()
