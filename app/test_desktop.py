import base64, json, pathlib, struct, tempfile, unittest, hashlib
from unittest.mock import patch
import desktop, design, core, updater, manager
from types import SimpleNamespace
from unittest.mock import Mock

class DesktopTests(unittest.TestCase):
    def test_levelcap_preference_is_local_and_explicit(self):
        cfg={'auto_launch':False,'level_cap':False}
        a=SimpleNamespace(page='randomizer',cfg=cfg,level_cap_enabled=Mock())
        a.level_cap_enabled.get.return_value=True
        manager.App.capture_draft(a)
        self.assertIs(cfg['level_cap'],True)
        self.assertIs(cfg['auto_launch'],False)
        a.level_cap_enabled.get.return_value=False
        manager.App.capture_draft(a)
        self.assertIs(cfg['level_cap'],False)
        a.v5_sim=object();a.level_cap_enabled.get.return_value=True
        manager.App.capture_draft(a)
        self.assertIs(cfg['level_cap'],False)

    def test_icon(self):
        raw=base64.b64decode(desktop.ICON_DATA); self.assertEqual(struct.unpack_from('<HHH',raw), (0,1,7)); sizes=[]
        for i in range(7):
            w,h,_,_,_,_,n,o=struct.unpack_from('<BBBBHHII',raw,6+16*i); sizes.append(w or 256); self.assertEqual(w,h); self.assertEqual(raw[o:o+8],b'\x89PNG\r\n\x1a\n'); self.assertLessEqual(o+n,len(raw))
        self.assertEqual(sizes,[16,24,32,48,64,128,256])
    def test_appearance_separate(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            with patch.object(desktop,'DATA_DIR',root),patch.object(desktop,'PREF',root/'appearance.json'),patch.object(desktop,'ICON',root/'app.ico'):
                desktop.save_prefs({'theme':'Ivory','collapsed':True}); self.assertEqual(desktop.prefs()['theme'],'Ivory'); self.assertTrue(desktop.icon_file().is_file()); self.assertEqual(desktop.icon_file().read_bytes(),base64.b64decode(desktop.ICON_DATA)); self.assertFalse((root/'config.json').exists())
    def test_themes(self):
        self.assertEqual(len(design.THEMES),6)
        for name in design.THEMES:
            p=design.palette(name); self.assertTrue(set(design.KEYS).issubset(p)); self.assertTrue(all(v.startswith('#') and len(v)==7 for v in p.values()))
    def test_tally_counts_no_cap(self):
        for n in (0,1,4,5,6,9,10,37,500,100000):
            for width in (160,350,1200):
                g,r,m=design.tally_layout(n,width)
                self.assertEqual((m if m else g)*5+r,n)
                self.assertLess(r,5)
    def test_shaded_ball_frames(self):
        a=design.ball_png(0);b=design.ball_png(12)
        self.assertEqual(a[:8],b'\x89PNG\r\n\x1a\n');self.assertNotEqual(a,b);self.assertEqual(a,design.ball_png(48))
    def test_reference_theme_ribbon(self):
        for name in design.THEMES:
            p=design.palette(name);png=design.ribbon_png(300,54,p['bg'],p['red'])
            self.assertEqual(png[:8],b'\x89PNG\r\n\x1a\n');self.assertEqual(struct.unpack('>II',png[16:24]),(300,54))
    def test_reference_surfaces(self):
        for name in design.THEMES:
            p=design.palette(name)
            for w,h in ((90,34),(300,56),(650,140)):
                png=design.panel_png(w,h,19,p['card'],p['raised'],p['edge'],p['bg'])
                self.assertEqual(struct.unpack('>II',png[16:24]),(w,h))
            self.assertEqual(struct.unpack('>II',design.landscape_png(180,96,p['side'],p['red'])[16:24]),(180,96))
    def test_transparent_pill(self):
        import zlib
        png=design.panel_png(95,34,17,'#321524','#412133','#ce2854',None)
        n=struct.unpack('>I',png[33:37])[0];raw=zlib.decompress(png[41:41+n]);stride=95*4+1
        self.assertEqual(raw[4],0);self.assertEqual(raw[stride*17+1+47*4+3],255)
    def test_native_caption_platform_fallback(self):
        with patch.object(desktop.os,'name','posix'),patch.object(desktop,'_chrome_handles') as handles:
            desktop.dark_caption(Mock(),'#171419','#ffffff')
            handles.assert_not_called()
    def test_native_caption_only_changes_colors(self):
        user=Mock();dwm=Mock();dwm.DwmSetWindowAttribute.return_value=0
        with patch.object(desktop.os,'name','nt'),patch.object(desktop,'_chrome_handles',return_value=(user,123)),patch.object(desktop.ctypes,'WinDLL',return_value=dwm,create=True):
            desktop.dark_caption(Mock(),'#171419','#ffffff')
        self.assertEqual([x.args[1] for x in dwm.DwmSetWindowAttribute.call_args_list],[20,35,36])
        self.assertEqual(user.mock_calls,[])
    def test_older_windows_caption_fallback(self):
        user=Mock();dwm=Mock();dwm.DwmSetWindowAttribute.side_effect=[-1,0,-1,-1]
        with patch.object(desktop.os,'name','nt'),patch.object(desktop,'_chrome_handles',return_value=(user,123)),patch.object(desktop.ctypes,'WinDLL',return_value=dwm,create=True):
            desktop.dark_caption(Mock(),'#171419','#ffffff')
        self.assertEqual([x.args[1] for x in dwm.DwmSetWindowAttribute.call_args_list],[20,19,35,36])
        self.assertEqual(user.mock_calls,[])
    def test_app_chrome_only_calls_native_coloring(self):
        root=Mock();root.winfo_exists.return_value=True;root.winfo_ismapped.return_value=True
        a=SimpleNamespace(root=root,ribbon=Mock())
        with patch.object(desktop,'dark_caption') as color:
            manager.App.refresh_chrome(a);color.assert_called_once_with(root,manager.C['side'],manager.C['text'])
        self.assertEqual(a.ribbon.mock_calls,[])
    def test_ribbon_does_not_redraw_on_move(self):
        ribbon=Mock();ribbon.winfo_width.return_value=1600;ribbon.winfo_height.return_value=68;ribbon.drawn=(1600,68,tuple(manager.C.items()))
        manager.Ribbon.paint(ribbon)
        ribbon.delete.assert_not_called()
    def test_archive_dates(self):
        s=core.fresh(); n=core.archive(s,'Verloren'); self.assertEqual(n['history'],[]); self.assertGreaterEqual(n['start'],s['start']); self.assertEqual(n['run'],s['run']+1)
    def test_launcher_no_overwrite_custom(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d); p=root/'Start_Manager.bat'
            with patch.object(desktop,'ROOT',root):
                p.write_text('custom'); desktop.repair_launcher(); self.assertEqual(p.read_text(),'custom'); p.unlink();desktop.repair_launcher(); self.assertIn('pythonw',p.read_text());self.assertIn('start ""',p.read_text())
    def test_release_manifest(self):
        root=pathlib.Path(__file__).resolve().parent.parent; m=json.loads((root/'update.json').read_text()); updater.check_manifest(m)
        for path,h in m['files'].items(): self.assertEqual(hashlib.sha256((root/'app'/path).read_bytes()).hexdigest(),h)

class UpdateInterfaceTests(unittest.TestCase):
    def fake(self):
        app=SimpleNamespace(update_busy=False,update_check_busy=False,update_available=None,update_ui=Mock(),worker=Mock(),root=Mock(),check_update=Mock())
        app.update_tick=lambda:manager.App.update_tick(app)
        return app
    def test_ten_second_timer(self):
        a=self.fake();manager.App.update_tick(a);a.root.after.assert_called_once_with(10000,a.update_tick);a.check_update.assert_called_once()
    @patch.object(manager.localdata,'PREVIEW',False)
    def test_update_states(self):
        a=self.fake();manager.App.check_update(a);_,ok,fail=a.worker.call_args.args
        ok(None);a.update_ui.assert_called_with('V'+manager.VERSION+' · Aktuell','Updaten',False)
        manager.App.check_update(a);_,ok,fail=a.worker.call_args.args
        m={'version':'99.0.0'};ok(m);self.assertEqual(a.update_available,m);a.update_ui.assert_called_with('V99.0.0 · Update verfügbar','Jetzt updaten',True)
        manager.App.check_update(a);_,ok,fail=a.worker.call_args.args;fail(OSError());a.update_ui.assert_called_with('Update-Server nicht erreichbar','Jetzt updaten',True)
        manager.App.check_update(a);_,ok,fail=a.worker.call_args.args;ok(None);self.assertIsNone(a.update_available)
    @patch.object(manager.localdata,'PREVIEW',False)
    def test_no_overlapping_checks(self):
        a=self.fake();manager.App.check_update(a);manager.App.check_update(a);a.worker.assert_called_once()
    def test_common_dimensions(self):
        self.assertEqual(design.BUTTON_HEIGHT,56);self.assertTrue({'copy','download','user','bot','logout','menu'}.issubset(design.ICONS))

class LaunchAndScrollTests(unittest.TestCase):
    @patch.object(manager.localdata,'PREVIEW',False)
    def test_bot_lobby_launch(self):
        with tempfile.TemporaryDirectory() as d:
            (pathlib.Path(d)/manager.engine.DEST).touch()
            a=SimpleNamespace(simulation=True,busy=False,launch_busy=False,pending_seed=None,remote=None,cfg={'output':d,'azahar':'azahar.exe'},capture_draft=Mock(),start_seed=Mock(),announce=Mock())
            manager.App.quick_launch(a);a.start_seed.assert_called_once_with(a.cfg);a.announce.assert_not_called()
    @patch.object(manager.localdata,'PREVIEW',False)
    def test_no_seed_in_bot_lobby(self):
        a=SimpleNamespace(simulation=True,busy=False,launch_busy=False,cfg={},capture_draft=Mock(),start_seed=Mock(),announce=Mock())
        manager.App.quick_launch(a);a.announce.assert_called_once_with(manager.engine.NO_SEED);a.start_seed.assert_not_called()
    def test_fit_scroll_no_overflow_resets_origin(self):
        c=Mock();c.bbox.return_value=(0,0,500,130);c.winfo_height.return_value=600;c.winfo_width.return_value=500;c.canvasy.return_value=-180
        bar=Mock();bar.winfo_manager.return_value='place'
        self.assertFalse(manager.App.fit_scroll(c,1,bar));c.configure.assert_called_once_with(scrollregion=(0,0,500,600));c.yview_moveto.assert_called_once_with(0);bar.place_forget.assert_called_once()
    def test_fit_scroll_overflow_clamps_after_resize(self):
        c=Mock();c.bbox.return_value=(0,0,500,700);c.winfo_height.return_value=600;c.winfo_width.return_value=500;c.canvasy.return_value=550
        bar=Mock();bar.winfo_manager.return_value=''
        self.assertTrue(manager.App.fit_scroll(c,1,bar));c.yview_moveto.assert_called_once_with(100/700);bar.place.assert_called_once()
    def test_scroll_bounded_both_directions(self):
        c=Mock();c.bbox.return_value=(0,0,500,800);c.winfo_height.return_value=600;c.canvasy.return_value=100
        manager.App.scroll_pixels(c,1,1000);c.yview_moveto.assert_called_with(200/800)
        manager.App.scroll_pixels(c,1,-1000);c.yview_moveto.assert_called_with(0)
        c.winfo_height.return_value=900;manager.App.scroll_pixels(c,1,1000);c.yview_moveto.assert_called_with(0)

class CorrectionInterfaceTests(unittest.TestCase):
    def test_unchanged_name_does_not_send_operation(self):
        s=core.fresh();s['pairs']=[dict(area='Starter',mons=['Pika','Botmon'],ids=['a'*24,'b'*24],status='Team')]
        a=SimpleNamespace(s=s,player=0,pair_tree=Mock(),root=Mock(),act=Mock(),announce=Mock());a.pair_tree.selection.return_value=('0',)
        with patch.object(manager.DIALOG,'askstring',return_value='Pika') as dialog:
            manager.App.correct_pair(a);a.act.assert_not_called();self.assertNotIn('FEHLGESCHLAGEN',str(dialog.call_args))
        with patch.object(manager.DIALOG,'askstring',return_value='Sparky'):
            manager.App.correct_pair(a);a.act.assert_called_once_with('correct',index=0,name='Sparky')

class LivePresenceInterfaceTests(unittest.TestCase):
    def fake(self,**kwargs):
        s=core.fresh();s['seeded']=[True,True]
        a=SimpleNamespace(root=Mock(),live_tick=Mock(),lobby_active=Mock(return_value=True),live_busy=False,s=s,player=0,cfg={},reader=Mock(),busy=False,pending_seed=None,config_confirmed=True,simulation=False,sim_pause_live=False,net_busy=True,game_active=True,live_sample='old',live_signature='old',publish_presence=Mock(),update_live_label=Mock(),worker=Mock(),act=Mock())
        a.__dict__.update(kwargs);return a
    def test_game_closure_detected_during_network_request(self):
        a=self.fake();a.reader.read.return_value=dict(source='waiting',mons=[],active=False)
        manager.App.live_tick(a);read,done,fail=a.worker.call_args.args;done(read())
        self.assertFalse(a.game_active);a.publish_presence.assert_called_once();a.act.assert_not_called();self.assertIsNone(a.live_signature)
    def test_status_checked_during_generation_without_seed_or_save_path(self):
        a=self.fake(busy=True,config_confirmed=False);a.s['seeded'][0]=False
        with patch.object(manager.live,'game_running',return_value=False) as probe:
            manager.App.live_tick(a);read,done,fail=a.worker.call_args.args;done(read());probe.assert_called_once()
        self.assertFalse(a.game_active);a.reader.read.assert_not_called();a.publish_presence.assert_called_once()
    def test_old_probe_ignored_after_run_change(self):
        a=self.fake();manager.App.live_tick(a);_,done,_=a.worker.call_args.args;a.s['run_token']='new'
        done(dict(source='waiting',active=False));self.assertTrue(a.game_active);a.publish_presence.assert_not_called()
    def test_presence_includes_seed_file_and_generation(self):
        a=self.fake(seed_generating=True,local_seed_exists=Mock(return_value=True))
        n=manager.App.presence_payload(a);self.assertTrue(n['generating']);self.assertTrue(n['seed_exists'])
    def test_seed_exists_after_file_removal(self):
        with tempfile.TemporaryDirectory() as d:
            a=self.fake(cfg={'output':d},seed_failed=False)
            self.assertFalse(manager.App.local_seed_exists(a));p=pathlib.Path(d)/manager.engine.DEST;p.touch();self.assertTrue(manager.App.local_seed_exists(a));a.seed_failed=True;self.assertFalse(manager.App.local_seed_exists(a));a.seed_failed=False;p.unlink();self.assertFalse(manager.App.local_seed_exists(a))

class BotEvolutionInterfaceTests(unittest.TestCase):
    def fake(self):
        mon=dict(id='b'*24,species=25,name='Pikachu',location=12,origin='wild')
        s=core.fresh();s['live'][1]={'mons':[mon]}
        a=SimpleNamespace(s=s,simulation=True,bot_connected=True,bot_busy=False,bot_generating=False,bot_game_active=True,root=Mock(),server=SimpleNamespace(server_port=1234,token='test'),bot_choice=Mock(),bot_options={'selected':mon['id']},bot_species=Mock(),bot_name=Mock(),bot_area=Mock(),announce=Mock(),worker=Mock())
        a.bot_choice.get.return_value='selected';a.bot_species.get.return_value='448';a.bot_name.get.return_value='Lucario';a.bot_area.get.return_value='Route 2'
        return a
    def test_evolution_uses_explicit_target_not_catch_fields(self):
        a=self.fake();n=core.migrate(a.s);n['seeded'][1]=True
        a.request=Mock(side_effect=[n,{**n,'live':[None,{'mons':[dict(n['live'][1]['mons'][0],species=26,name='Raichu')]}]}])
        with patch.object(manager.DIALOG,'askinteger',return_value=26),patch.object(manager.DIALOG,'askstring',return_value='Raichu'):
            manager.App.bot_event(a,'evolve')
        run,done,fail=a.worker.call_args.args;run()
        payload=a.request.call_args.args[1]['snapshot']['mons'][0]
        self.assertEqual((payload['id'],payload['species'],payload['name']),('b'*24,26,'Raichu'))
    def test_evolution_cancel_or_same_species_sends_nothing(self):
        for target in (None,25):
            a=self.fake()
            with patch.object(manager.DIALOG,'askinteger',return_value=target),patch.object(manager.DIALOG,'askstring') as name:
                manager.App.bot_event(a,'evolve');name.assert_not_called();a.worker.assert_not_called();self.assertFalse(a.bot_busy)
    def test_picker_keeps_identity_after_evolution(self):
        a=self.fake();a.page='settings';a.settings_tab='developer';a.bot_picker=Mock()
        a.s['live'][1]['mons'].insert(0,dict(id='a'*24,species=1,name='Bisasam',location=14,origin='wild'))
        a.s['live'][1]['mons'][1].update(species=26,name='Raichu')
        manager.App.refresh_bot_controls(a)
        key=a.bot_choice.set.call_args.args[0]
        self.assertEqual(a.bot_options[key],'b'*24);self.assertIn('Raichu',key)

class BotFeedbackTests(unittest.TestCase):
    def fake(self,**kwargs):
        s=core.fresh();s['seeded']=[True,True]
        a=SimpleNamespace(simulation=True,bot_connected=True,bot_busy=False,bot_generating=False,bot_game_active=True,bot_seed_job=None,bot_saved=None,s=s,root=Mock(),server=object(),publish_presence=Mock(),bot_feedback=Mock(),announce=Mock(),bot_event=Mock())
        a.root.after.return_value='timer';a.finish_bot_seed=lambda:manager.App.finish_bot_seed(a);a.cancel_bot_seed=lambda:manager.App.cancel_bot_seed(a)
        a.__dict__.update(kwargs);return a
    def test_seed_timer_and_feedback(self):
        a=self.fake();manager.App.begin_bot_seed(a);self.assertTrue(a.bot_generating);self.assertFalse(a.bot_game_active);a.publish_presence.assert_called_once();a.bot_feedback.assert_called_with('Bot-Seed wird erstellt …');delay,callback=a.root.after.call_args.args;self.assertEqual(delay,3500);callback();a.bot_event.assert_called_once_with('seed');self.assertIsNone(a.bot_seed_job)
    def test_seed_timer_does_not_cross_runs(self):
        a=self.fake();manager.App.begin_bot_seed(a);_,callback=a.root.after.call_args.args;a.s['run_token']='other';callback();a.bot_event.assert_not_called()
    def test_bot_game_cannot_start_while_seed_generating(self):
        a=self.fake(bot_generating=True,bot_game_active=False);manager.App.toggle_bot_game(a);a.announce.assert_called_with('Bot-Seed wird noch erstellt.');a.publish_presence.assert_not_called();self.assertFalse(a.bot_game_active)
    def test_bot_game_open_close_feedback(self):
        a=self.fake(bot_game_active=False);manager.App.toggle_bot_game(a);self.assertTrue(a.bot_game_active);a.bot_feedback.assert_called_with('Bot-Spiel gestartet.');manager.App.toggle_bot_game(a);self.assertFalse(a.bot_game_active);a.bot_feedback.assert_called_with('Bot-Spiel geschlossen.')
    def test_bot_disconnect_cancels_pending_seed(self):
        a=self.fake(bot_generating=True,bot_seed_job='timer');manager.App.toggle_bot(a);a.root.after_cancel.assert_called_once_with('timer');self.assertFalse(a.bot_connected);self.assertFalse(a.bot_generating);self.assertIsNone(a.bot_seed_job);a.bot_feedback.assert_called_with('Bot-Verbindung getrennt.')
    def test_neon_outline_centrally_symmetric(self):
        for w,h in ((390,60),(220,110),(640,90)):
            for i in range(100):
                x,y=manager.outline_point(w,h,12,i/100);u,v=manager.outline_point(w,h,12,i/100+.5);self.assertAlmostEqual(x+u,w);self.assertAlmostEqual(y+v,h);self.assertGreaterEqual(x,5-1e-8);self.assertLessEqual(x,w-5+1e-8)
    def test_neon_color_mix_endpoints(self):
        self.assertEqual(manager.NeonToast.mix('#171719','#ce3655',0),'#171719');self.assertEqual(manager.NeonToast.mix('#171719','#ce3655',1),'#ce3655')

class RealBotSeedTests(unittest.TestCase):
    def make_app(self, connected=True):
        import threading, copy
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);root=pathlib.Path(temp.name)
        state=core.fresh(4);state['players']=['Host','Bot'];state['seeded']=[True,True];state['seed_exists']=[True,True];state['connected']=[True,connected];state['game']=[True,connected];state['badges']=[2,2];state['pairs']=[dict(area='Route 2',mons=['A','B'],status='Tot',ids=[None,None])]
        real=core.fresh(9);real['players']=['Host','Partner'];real['seeded']=[True,True];real['pairs']=[dict(area='Old',mons=['A','B'],status='Team')]
        for name,value in [('STATE',real),('DATA',root/'tracker.json')]:
            patcher=patch.object(core,name,value);patcher.start();self.addCleanup(patcher.stop)
        server=core.Server(('127.0.0.1',0),core.Handler);server.token='test';server.memory_state=copy.deepcopy(state)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        (root/manager.engine.DEST).write_bytes(b'fake old seed')
        a=SimpleNamespace(simulation=True,server=server,remote=None,player=0,s=copy.deepcopy(state),local_name='Host',busy=False,net_busy=False,launch_busy=False,pending_seed=None,config_confirmed=True,seed_generating=False,seed_failed=False,bot_busy=False,bot_connected=connected,bot_game_active=connected,bot_generating=False,bot_seed_job=None,bot_auto_seed_token=None,bot_saved=(state['run_token'],{'mons':[]}),sim_pause_live=True,game_active=True,update_busy=False,setup_dirty=False,page='randomizer',cfg={'output':str(root),'auto_launch':False},root=Mock(),worker=Mock(),save_setup=Mock(return_value=True),play_button=Mock(),gen_button=Mock(),set_job=Mock(),refresh_template_controls=Mock(),sync_seed_spinner=Mock(),refresh_header=Mock(),refresh_bot_controls=Mock(),announce=Mock(),bot_feedback=Mock(),error=Mock(),start_seed=Mock())
        a.root.after.return_value='timer';a.LOBBY_PAGES=manager.App.LOBBY_PAGES
        for name in ('generate','generated','complete_test_seed','after_seed','job_error','get_host_state','commit_host_state','accept','publish_presence','local_seed_exists','lobby_ready','lobby_active','cancel_bot_seed','begin_bot_seed','finish_bot_seed','bot_event','request','act'):
            setattr(a,name,getattr(manager.App,name).__get__(a))
        return a,state,real,root
    @patch.object(manager.localdata,'PREVIEW',False)
    def test_real_generation_and_bot_http_seed_for_new_run(self):
        a,old,real,root=self.make_app()
        with patch.object(manager.DIALOG,'askyesno',return_value=True) as confirm,patch.object(manager.engine,'generate',return_value=root/manager.engine.DEST) as engine_generate:
            a.generate();self.assertTrue(a.seed_generating);self.assertEqual(a.s['run'],old['run']);self.assertIn('Spielstand',confirm.call_args.args[1]);fn,ok,fail=a.worker.call_args.args;ok(fn());engine_generate.assert_called_once()
        self.assertEqual(a.s['run'],5);self.assertNotEqual(a.s['run_token'],old['run_token']);self.assertEqual(a.s['pairs'],[]);self.assertEqual(a.s['badges'],[0,0]);self.assertEqual(a.s['seeded'],[True,False]);self.assertEqual(a.s['live'],[None,None]);self.assertFalse(a.sim_pause_live);self.assertIsNone(a.bot_saved);self.assertTrue(a.bot_generating);self.assertFalse(a.bot_game_active)
        persisted=json.loads((root/'tracker.json').read_text());self.assertEqual(persisted['run'],10);self.assertNotIn('Bot',persisted['players']);self.assertEqual(persisted['pairs'],[]);self.assertEqual(persisted['seeded'],[True,False])
        delay,callback=a.root.after.call_args.args;self.assertEqual(delay,3500);callback();fn,ok,fail=a.worker.call_args.args;ok(fn());a.error.assert_not_called();self.assertEqual(a.s['seeded'],[True,True]);self.assertFalse(a.bot_generating);self.assertTrue(core.seed_ready(a.s));self.assertFalse(a.bot_game_active);self.assertIsNone(a.bot_auto_seed_token)
        with self.assertRaisesRegex(ValueError,'Run hat gewechselt'):
            a.request((f'http://127.0.0.1:{a.server.server_port}',a.server.token),dict(kind='seed',protocol=44,rev=a.s['rev'],run_token=old['run_token']))
    @patch.object(manager.localdata,'PREVIEW',False)
    def test_failed_or_cancelled_generation_keeps_run(self):
        a,old,real,root=self.make_app()
        with patch.object(manager.DIALOG,'askyesno',return_value=False):a.generate()
        a.worker.assert_not_called();self.assertEqual(a.s,old)
        with patch.object(manager.DIALOG,'askyesno',return_value=True):a.generate()
        _,_,fail=a.worker.call_args.args;fail(ValueError('Randomizer fehlgeschlagen'))
        self.assertEqual(a.s['run_token'],old['run_token']);self.assertEqual(a.s['pairs'],old['pairs']);self.assertEqual(core.STATE,real);self.assertFalse((root/'tracker.json').exists());self.assertFalse(a.bot_generating);self.assertFalse(a.seed_generating);self.assertTrue(a.seed_failed)
    @patch.object(manager.localdata,'PREVIEW',False)
    def test_disconnected_bot_gets_seed_after_connect(self):
        a,old,real,root=self.make_app(False)
        with patch.object(manager.DIALOG,'askyesno',return_value=True):a.generate()
        a.generated(str(root/manager.engine.DEST));self.assertFalse(a.bot_generating);self.assertEqual(a.bot_auto_seed_token,a.s['run_token']);a.bot_event('connect');fn,ok,fail=a.worker.call_args.args;ok(fn());self.assertTrue(a.bot_connected);self.assertTrue(a.bot_generating)
    @patch.object(manager.localdata,'PREVIEW',True)
    def test_isolated_preview_still_protected(self):
        a,old,real,root=self.make_app();a.generate();a.worker.assert_not_called();self.assertEqual(a.s,old)
    @patch.object(manager.localdata,'PREVIEW',False)
    def test_bot_actions_blocked_during_real_generation(self):
        a,old,real,root=self.make_app();a.seed_generating=True
        a.bot_event('catch');a.begin_bot_seed();manager.App.simulate_host_seed(a);manager.App.toggle_bot_game(a);manager.App.toggle_bot(a)
        a.worker.assert_not_called();self.assertEqual(a.s,old)

if __name__=='__main__':unittest.main()
