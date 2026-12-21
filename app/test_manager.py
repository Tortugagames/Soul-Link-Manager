import unittest, tempfile, pathlib, subprocess, json, threading, urllib.request, copy
from unittest.mock import patch
import engine, core, startsave, struct

def synthetic_save():
    b=bytearray(startsave.SIZE); struct.pack_into('<I',b,startsave.FOOTER+16,0x42454546); b[0x14004]=25
    struct.pack_into('<HH',b,startsave.MED_START,17,4)
    for i,offset,size,meta in startsave.blocks():struct.pack_into('<IHH',b,meta,size,i,startsave.crc(b[offset:offset+size]))
    return bytes(b)

class StartSaveTests(unittest.TestCase):
    def test_two_stacks_and_other_items(self):
        data=synthetic_save(); out=startsave.prepare(data,2); startsave.validate(out)
        self.assertEqual(struct.unpack_from('<HHHHHH',out,startsave.MED_START),(17,4,50,999,50,999))
        self.assertEqual(out[:startsave.MED_START],data[:startsave.MED_START]);self.assertEqual(out[startsave.MED_END:startsave.FOOTER],data[startsave.MED_END:startsave.FOOTER])
    def test_repeated_application(self):
        out=startsave.prepare(synthetic_save(),2);self.assertEqual(out,startsave.prepare(out,2));self.assertEqual(struct.unpack_from('<HH',startsave.prepare(out,1),startsave.MED_START+8),(0,0))
    def test_corruption(self):
        b=bytearray(synthetic_save()); b[100]^=1
        with self.assertRaises(ValueError):startsave.prepare(b,2)
    def test_reject_starter_already_selected(self):
        b=bytearray(synthetic_save()); b[startsave.PARTY_COUNT]=1
        for i,offset,size,meta in startsave.blocks():struct.pack_into('<IHH',b,meta,size,i,startsave.crc(b[offset:offset+size]))
        with self.assertRaises(ValueError):startsave.prepare(b,2)

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); self.root=pathlib.Path(self.temp.name)
        self.parent=self.root/'sdmc'/'title'/'00040000'; self.target=self.parent/'00055e00'; self.target.mkdir(parents=True); (self.target/'main').write_text('old save'); self.other=self.parent/'00055d00'; self.other.mkdir(); (self.other/'main').write_text('other save')
        self.metadata=struct.pack('<IIIB3x',0x100000,8,8,0); (self.target/'data').mkdir(); (self.target/'data'/'00000001.metadata').write_bytes(self.metadata)
        self.cheat=self.root/'cheats.txt'; self.cheat.write_text('leave me alone'); self.output=self.root/'output'; self.output.mkdir(); self.dest=self.output/engine.DEST; self.dest.write_bytes(b'old ROM');
        self.c={'jar':str(self.root/'PokeRandoZX.jar'),'rom':str(self.root/'Pokemon Y.cxi'),'settings':str(self.root/'test.rnqs'),'java':str(self.root/'java.exe'),'azahar':str(self.root/'azahar.exe'),'output':str(self.output),'saveParent':str(self.target)}
        for k in ('jar','settings','java','azahar'):pathlib.Path(self.c[k]).write_bytes(b'test')
        self.rom(pathlib.Path(self.c['rom']))
    def rom(self,p,title=engine.TITLE):
        b=bytearray(0x200); b[0x100:0x104]=b'NCCH'; b[0x118:0x120]=title.to_bytes(8,'little'); p.write_bytes(b+bytes(1048576))
    def runner(self,args,**kwargs):
        self.rom(pathlib.Path(args[args.index('-o')+1])); return subprocess.CompletedProcess(args,0)
    def test_launch_latest_seed_without_randomizer_paths(self):
        self.rom(self.dest)
        with patch.object(engine,'PREVIEW',False),patch.object(engine,'assert_closed') as closed,patch.object(engine.subprocess,'Popen') as spawn:
            engine.launch({'output':str(self.output),'azahar':self.c['azahar']})
            spawn.assert_called_once_with([self.c['azahar'],str(self.dest)],cwd=str(self.root),creationflags=engine.NO_WINDOW)
            closed.assert_called_once()
        self.assertEqual((self.target/'main').read_text(),'old save');self.assertEqual(self.cheat.read_text(),'leave me alone')
    def test_launch_missing_seed(self):
        self.dest.unlink()
        with patch.object(engine,'PREVIEW',False),patch.object(engine.subprocess,'Popen') as spawn:
            for c in ({},{'output':str(self.output)}):
                with self.assertRaisesRegex(ValueError,'Kein Seed vorhanden'):engine.launch(c)
            spawn.assert_not_called()
    def test_launch_invalid_seed(self):
        with patch.object(engine,'PREVIEW',False),patch.object(engine.subprocess,'Popen') as spawn:
            with self.assertRaisesRegex(ValueError,'gültige Pokémon-Y-ROM'):engine.launch(self.c)
            spawn.assert_not_called()
    def test_launch_azahar_missing(self):
        self.rom(self.dest)
        with patch.object(engine,'PREVIEW',False),patch.object(engine.subprocess,'Popen') as spawn:
            with self.assertRaisesRegex(ValueError,'Azahar-Pfad fehlt'):engine.launch({'output':str(self.output)})
            spawn.assert_not_called()
    def test_launch_original_rejected(self):
        self.rom(self.dest)
        with patch.object(engine,'PREVIEW',False),patch.object(engine.subprocess,'Popen') as spawn:
            with self.assertRaisesRegex(ValueError,'Original-ROM'):engine.launch({**self.c,'rom':str(self.dest)})
            spawn.assert_not_called()
    def test_success(self):
        p=engine.generate(self.c,runner=self.runner,closed=lambda c:None); self.assertEqual(p,self.dest); self.assertFalse(self.target.exists()); self.assertTrue(self.other.exists()); self.assertEqual(self.cheat.read_text(),'leave me alone'); self.assertEqual(engine.program_id(p),engine.TITLE)
    def test_levelcap_disabled_leaves_normal_seed_pipeline(self):
        with patch('levelcap.build_experimental_copy') as cap:
            engine.generate(self.c,runner=self.runner,closed=lambda c:None)
            cap.assert_not_called()
        self.assertEqual(engine.program_id(self.dest),engine.TITLE)
    def test_levelcap_enabled_installs_only_patched_staged_seed(self):
        self.c['level_cap']=True
        def cap(source,destination):
            self.assertEqual(self.dest.read_bytes(),b'old ROM')
            self.assertEqual((self.target/'main').read_text(),'old save')
            self.assertEqual(source.parent,destination.parent)
            self.assertNotEqual(source,self.dest)
            destination.write_bytes(source.read_bytes()+b'cap')
        with patch('levelcap.build_experimental_copy',side_effect=cap) as patcher:
            engine.generate(self.c,runner=self.runner,closed=lambda c:None)
            patcher.assert_called_once()
        self.assertTrue(self.dest.read_bytes().endswith(b'cap'))
        self.assertTrue(self.other.exists())
        self.assertEqual(self.cheat.read_text(),'leave me alone')
    def test_levelcap_refusal_preserves_seed_save_and_lobby(self):
        self.c['level_cap']=True
        lobby=self.root/'lobby.json';lobby.write_bytes(b'old lobby')
        with patch('levelcap.build_experimental_copy',side_effect=ValueError('unsupported ROM')):
            with self.assertRaisesRegex(RuntimeError,'Alter Seed und Spielstand unverändert'):
                engine.generate(self.c,runner=self.runner,closed=lambda c:None)
        self.assertEqual(self.dest.read_bytes(),b'old ROM')
        self.assertEqual((self.target/'main').read_text(),'old save')
        self.assertEqual(lobby.read_bytes(),b'old lobby')
        self.assertTrue(self.other.exists())
        self.assertEqual(self.cheat.read_text(),'leave me alone')
        self.assertFalse(any(self.output.glob('.soul-link-*')))
    def test_template_restore(self):
        template=self.root/'start_template.bin';template.write_bytes(synthetic_save());self.c.update(use_template=True,candy_stacks=2)
        with patch.object(engine,'TEMPLATE',template):engine.generate(self.c,runner=self.runner,closed=lambda c:None)
        self.assertEqual((self.target/'data'/'00000001.metadata').read_bytes(),self.metadata); self.assertEqual(template.with_suffix('.metadata').read_bytes(),self.metadata)
        actual=(self.target/'data'/'00000001'/'main').read_bytes();self.assertEqual(actual,startsave.prepare(template.read_bytes(),2));self.assertFalse((self.target/'main').exists());self.assertEqual(self.cheat.read_text(),'leave me alone')
    def test_missing_metadata_keeps_old_save(self):
        template=self.root/'start_template.bin';template.write_bytes(synthetic_save());self.c.update(use_template=True,candy_stacks=0)
        (self.target/'data'/'00000001.metadata').unlink()
        with patch.object(engine,'TEMPLATE',template):
            with self.assertRaises(ValueError):engine.generate(self.c,runner=self.runner,closed=lambda c:None)
        self.assertEqual(self.dest.read_bytes(),b'old ROM');self.assertTrue(self.target.exists())
    def test_import_metadata_and_reuse_after_reset(self):
        template=self.root/'start_template.bin'; folder=self.target/'data'/'00000001';folder.mkdir();source=folder/'main';source.write_bytes(synthetic_save())
        with patch.object(engine,'TEMPLATE',template),patch.object(engine,'assert_closed'):
            engine.import_start_template(self.c,source)
            self.assertEqual(template.with_suffix('.metadata').read_bytes(),self.metadata)
            (self.target/'data'/'00000001.metadata').unlink();self.c.update(use_template=True,candy_stacks=0)
            engine.generate(self.c,runner=self.runner,closed=lambda c:None)
        self.assertEqual((self.target/'data'/'00000001.metadata').read_bytes(),self.metadata)
    def test_remove_template_preserves_game_and_other_config(self):
        template=self.root/'start_template.bin';template.write_bytes(synthetic_save())
        template.with_suffix('.metadata').write_bytes(self.metadata)
        config=self.root/'config.json';config.write_text(json.dumps({**self.c,'use_template':True,'candy_stacks':2,'auto_launch':False}))
        with patch.object(engine,'TEMPLATE',template),patch.object(engine,'CONFIG',config):engine.remove_start_template()
        self.assertFalse(template.with_suffix('.metadata').exists()); self.assertFalse(template.exists()); saved=json.loads(config.read_text());self.assertFalse(saved['use_template']);self.assertEqual(saved['candy_stacks'],0);self.assertEqual(saved['rom'],self.c['rom']);self.assertFalse(saved['auto_launch']);self.assertEqual((self.target/'main').read_text(),'old save');self.assertEqual(self.dest.read_bytes(),b'old ROM');self.assertEqual(self.cheat.read_text(),'leave me alone')
    def test_no_candies_when_unchecked(self):
        template=self.root/'start_template.bin';template.write_bytes(synthetic_save());self.c.update(use_template=True,candy_stacks=0)
        with patch.object(engine,'TEMPLATE',template):engine.generate(self.c,runner=self.runner,closed=lambda c:None)
        self.assertEqual((self.target/'data'/'00000001'/'main').read_bytes(),template.read_bytes())
    def test_template_symlink_is_not_removed(self):
        template=self.root/'start_template.bin';template.symlink_to(self.target/'main')
        with patch.object(engine,'TEMPLATE',template):
            with self.assertRaises(ValueError):engine.remove_start_template()
        self.assertTrue(template.is_symlink());self.assertEqual((self.target/'main').read_text(),'old save')
    def test_template_invalid_keeps_old_save(self):
        template=self.root/'start_template.bin';template.write_bytes(b'bad');self.c.update(use_template=True,candy_stacks=2)
        with patch.object(engine,'TEMPLATE',template):
            with self.assertRaises(ValueError):engine.generate(self.c,runner=self.runner,closed=lambda c:None)
        self.assertEqual(self.dest.read_bytes(),b'old ROM');self.assertTrue(self.target.exists())
    def test_failure_leaves_old_data(self):
        with self.assertRaises(RuntimeError): engine.generate(self.c,runner=lambda args,**kw:subprocess.CompletedProcess(args,1),closed=lambda c:None)
        self.assertTrue(self.target.exists()); self.assertEqual(self.dest.read_bytes(),b'old ROM')
    def test_wrong_game(self):
        self.rom(pathlib.Path(self.c['rom']),0x0004000000055D00)
        with self.assertRaises(ValueError):engine.validate(self.c)
    def test_wrong_generated_title(self):
        def runner(args,**kw):self.rom(pathlib.Path(args[args.index('-o')+1]),1);return subprocess.CompletedProcess(args,0)
        with self.assertRaises(RuntimeError):engine.generate(self.c,runner=runner,closed=lambda c:None)
        self.assertTrue(self.target.exists())
    def test_original_protection(self):
        self.c['rom']=str(self.dest);self.rom(self.dest)
        with self.assertRaises(ValueError):engine.validate(self.c)
    def test_save_parent(self):
        self.assertEqual(engine.save_parent(self.target/'data'/'00000001'),self.parent)
        with self.assertRaises(ValueError):engine.save_parent(self.other)
    def test_link_protection(self):
        (self.target/'link').symlink_to(self.other,target_is_directory=True)
        with self.assertRaises(ValueError):engine.generate(self.c,runner=self.runner,closed=lambda c:None)
        self.assertTrue(self.other.exists())
    def test_emulator_open(self):
        def closed(c):raise RuntimeError('open')
        with self.assertRaises(RuntimeError):engine.generate(self.c,runner=self.runner,closed=closed)
        self.assertTrue(self.target.exists())
    def test_migration(self):
        d=self.root/'old'; (d/'internal').mkdir(parents=True); (d/'internal'/'config.json').write_text(json.dumps(self.c)); (d/'internal'/'azahar_path.txt').write_text(self.c['azahar']); self.assertEqual(engine.read_config(d)['saveParent'],self.c['saveParent'])
    def test_discovery(self):
        result,candidates=engine.discover({},roots=[self.root]); self.assertTrue(pathlib.Path(result['jar']).samefile(self.c['jar'])); self.assertTrue(pathlib.Path(result['rom']).samefile(self.c['rom']))

class TrackerTests(unittest.TestCase):
    def test_link_archive(self):
        s=core.fresh(); s=core.apply(s,dict(kind='encounter',player=0,area='Route 2',name='A')); s=core.apply(s,dict(kind='encounter',player=1,area='Route 2',name='B')); s=core.apply(s,dict(kind='status',player=0,index=0,status='Tot',cause='Test')); n=core.apply(s,dict(kind='reset',result='Verloren')); self.assertEqual(n['run'],2);self.assertEqual(n['history'],[]);self.assertEqual(n['pairs'],[])
    def test_lobby(self):
        old=core.STATE
        with tempfile.TemporaryDirectory() as d,patch.object(core,'DATA',pathlib.Path(d)/'tracker.json'):
            core.STATE=core.fresh(); srv=core.Server(('127.0.0.1',0),core.Handler);srv.token='test';threading.Thread(target=srv.serve_forever,daemon=True).start()
            try:
                url=f'http://127.0.0.1:{srv.server_port}/state'; headers={'Authorization':'test','Content-Type':'application/json'}
                with urllib.request.urlopen(urllib.request.Request(url,headers=headers)) as r: s=json.load(r)
                data=json.dumps(dict(kind='progress',value=3,rev=s['rev'],protocol=44,run_token=s['run_token'])).encode()
                with urllib.request.urlopen(urllib.request.Request(url,headers=headers,data=data)) as r: self.assertEqual(json.load(r)['badges'],[0,3])
            finally:srv.shutdown();srv.server_close();core.STATE=old

if __name__=='__main__':unittest.main()
