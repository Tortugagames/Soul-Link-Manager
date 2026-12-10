import base64, copy, hashlib, json, os, pathlib, tempfile, unittest
from unittest.mock import patch
import localdata, updater

class MigrationTests(unittest.TestCase):
    def test_in_place_and_no_resurrection(self):
        with tempfile.TemporaryDirectory() as d:
            base=pathlib.Path(d); root=base/'program'; root.mkdir(); dest=base/'userdata'
            (root/'config.json').write_text('{"rom":"local","candy_stacks":2}'); (root/'tracker.json').write_text('{"run":3}'); (root/'start_template.bin').write_bytes(b'template')
            self.assertEqual(len(localdata.prepare(root,dest)),3)
            self.assertEqual((dest/'config.json').read_bytes(),(root/'config.json').read_bytes()); self.assertEqual((dest/'tracker.json').read_bytes(),(root/'tracker.json').read_bytes())
            (dest/'start_template.bin').unlink(); (dest/'config.json').write_text('{"rom":"updated"}')
            self.assertEqual(localdata.prepare(root,dest),[]); self.assertFalse((dest/'start_template.bin').exists()); self.assertEqual(json.loads((dest/'config.json').read_text())['rom'],'updated')
    def test_sibling_and_fresh_profiles(self):
        with tempfile.TemporaryDirectory() as d:
            base=pathlib.Path(d); old=base/'SoulLinkManager_v4_1'; old.mkdir(); (old/'manager.py').touch(); (old/'config.json').write_text('{"rom":"mine"}'); root=base/'new'; root.mkdir()
            self.assertEqual(localdata.prepare(root,base/'user1'),['config.json'])
            unrelated=base/'other_pc'/'app'; unrelated.mkdir(parents=True)
            self.assertEqual(localdata.prepare(unrelated,base/'user2'),[]); self.assertFalse((base/'user2'/'config.json').exists())
    def test_no_overwrite_existing_profile(self):
        with tempfile.TemporaryDirectory() as d:
            base=pathlib.Path(d); root=base/'root'; root.mkdir(); dest=base/'user'; dest.mkdir(); (root/'config.json').write_text('{"rom":"old"}'); (dest/'config.json').write_text('{"rom":"new"}'); self.assertEqual(localdata.prepare(root,dest),[]); self.assertEqual(json.loads((dest/'config.json').read_text())['rom'],'new')

class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.root=pathlib.Path(self.tmp.name); self.app=self.root/'app'; self.app.mkdir()
        self.files={n:b'# test\n' for n in updater.REQUIRED}; self.files['version.py']=b"VERSION = '99.0.0'\n"; self.manifest={'version':'99.0.0','files':{n:hashlib.sha256(b).hexdigest() for n,b in self.files.items()}}
        for n in updater.REQUIRED:(self.app/n).write_text('# old\n')
        (self.root/'config.json').write_text('private'); (self.root/'RandomizedSeed.cxi').write_text('ROM'); (self.root/'tracker.json').write_text('tracker')
    def get(self,url,limit):
        if url.endswith('update.json'):return json.dumps(self.manifest).encode()
        return self.files[url.rsplit('/',1)[1]]
    def test_version_check(self):
        self.assertEqual(updater.check(self.get)['version'],'99.0.0'); self.manifest['version']=updater.VERSION; self.assertIsNone(updater.check(self.get))
    def test_integrity(self):
        self.files['manager.py']=b'corrupt'
        with self.assertRaises(ValueError):updater.stage(self.manifest,self.root,self.get)
        self.assertEqual((self.app/'manager.py').read_text(),'# old\n'); self.assertEqual(list(self.root.glob('.slm-update-*')),[])
    def test_retry_cached_file(self):
        attempts=[]
        def get(url,limit):
            if url.endswith('/manager.py'):
                attempts.append(url)
                if len(attempts)<3:return b'# old cached revision\n'
            return self.get(url,limit)
        with patch.object(updater.time,'sleep'):
            work=updater.stage(self.manifest,self.root,get)
        self.assertEqual(len(attempts),3)
        self.assertEqual((work/'new_app'/'manager.py').read_bytes(),self.files['manager.py'])
    def test_cache_busting_fetch(self):
        urls=[]
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def geturl(self):return urls[-1]
            def read(self,n):return b'abc'
        def request(req,timeout,context):
            import ssl
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            self.assertTrue(context.check_hostname)
            urls.append(req.full_url)
            self.assertIn('no-cache',req.get_header('Cache-control'))
            return Response()
        with patch.object(updater.urllib.request,'urlopen',side_effect=request):
            self.assertEqual(updater.fetch(updater.base_url()+'update.json'),b'abc')
            self.assertEqual(updater.fetch(updater.base_url()+'update.json'),b'abc')
        self.assertNotEqual(urls[0],urls[1]);self.assertTrue(all('?slm=' in u for u in urls))
    @unittest.skipUnless(os.name == 'nt', 'Windows native certificate engine')
    def test_native_download_context(self):
        import ssl, online_tls
        original = ssl.SSLContext
        ctx = updater.download_context()
        self.assertIsInstance(ctx, online_tls.SSLContext)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)
        self.assertIs(ssl.SSLContext, original)
    def test_download_certificate_error_fails_closed(self):
        import ssl, urllib.error
        err = urllib.error.URLError(ssl.SSLCertVerificationError('untrusted'))
        with patch.object(updater.urllib.request, 'urlopen', side_effect=err) as call:
            with self.assertRaises(urllib.error.URLError):
                updater.fetch(updater.base_url()+'update.json')
            self.assertEqual(call.call_count, 1)
    def fake_github(self, *, stale_raw=False, corrupt_raw=False, corrupt_api=False):
        commit='a'*40
        seen=[]
        def fetch(url,limit):
            seen.append(url)
            if url.endswith('/git/ref/heads/main'):
                return json.dumps({'ref':'refs/heads/main','object':{'type':'commit','sha':commit}}).encode()
            if '/contents/' in url:
                path,ref=url.split('/contents/',1)[1].split('?ref=')
                self.assertEqual(ref,commit)
                data=json.dumps(self.manifest).encode() if path=='update.json' else self.files[path.split('/')[1]]
                if corrupt_api and path=='app/manager.py':data=b'# corrupt from API'
                return json.dumps({'type':'file','path':path,'size':len(data),'encoding':'base64','content':base64.b64encode(data).decode()}).encode()
            if url.endswith('/main/update.json'):
                return json.dumps({**self.manifest,'version':updater.VERSION} if stale_raw else self.manifest).encode()
            if f'/{commit}/app/' in url:
                name=url.rsplit('/',1)[1]
                return b'# stale raw bytes' if corrupt_raw and name=='manager.py' else self.files[name]
            self.fail('unexpected URL '+url)
        return fetch,seen,commit
    def test_production_download_pinned_to_commit_and_api_fallback(self):
        fake,seen,commit=self.fake_github(corrupt_raw=True)
        with patch.object(updater,'fetch',side_effect=fake),patch.object(updater.time,'sleep'):
            work=updater.stage(self.manifest,self.root)
        self.assertIn('https://api.github.com/repos/'+updater.REPOSITORY+'/contents/app/manager.py?ref='+commit,seen)
        self.assertFalse(any('/main/app/' in u for u in seen))
        self.assertEqual((work/'new_app'/'manager.py').read_bytes(),self.files['manager.py'])
        self.assertEqual(json.loads((work/'new_app'/'_installed_manifest.json').read_text())['_commit'],commit)
    def test_production_rejects_bad_bytes_from_both_sources(self):
        fake,seen,commit=self.fake_github(corrupt_raw=True,corrupt_api=True)
        with patch.object(updater,'fetch',side_effect=fake),patch.object(updater.time,'sleep'),self.assertLogs(level='ERROR') as log:
            with self.assertRaisesRegex(ValueError,'manager.py'):updater.stage(self.manifest,self.root)
        self.assertIn(commit,' '.join(log.output));self.assertIn(self.manifest['files']['manager.py'],' '.join(log.output))
        self.assertEqual((self.app/'manager.py').read_text(),'# old\n');self.assertEqual(list(self.root.glob('.slm-update-*')),[])
    def test_api_detects_update_when_raw_manifest_stale(self):
        fake,seen,commit=self.fake_github(stale_raw=True)
        with patch.object(updater,'fetch',side_effect=fake),patch.object(updater,'_api_checked',None),patch.object(updater,'_api_manifest',None),patch.object(updater.time,'monotonic',return_value=10):
            self.assertEqual(updater.check()['_commit'],commit)
            self.assertEqual(updater.check()['version'],'99.0.0')
        self.assertEqual(sum('/git/ref/' in u for u in seen),1)
        self.assertEqual(sum('/main/update.json' in u for u in seen),2)
    def test_api_failure_keeps_raw_version_check(self):
        fake,seen,commit=self.fake_github()
        def get(url,limit):
            if 'api.github.com' in url:raise OSError('API unavailable')
            return fake(url,limit)
        with patch.object(updater,'fetch',side_effect=get),patch.object(updater,'_api_checked',None),patch.object(updater,'_api_manifest',None),self.assertLogs(level='WARNING'):
            self.assertEqual(updater.check()['version'],'99.0.0')
    def test_invalid_commit_rejected(self):
        for value in ('main','../main','a'*39,'g'*40,None):
            with self.assertRaises(ValueError):updater.valid_commit(value)
    def test_forbid_private_and_traversal(self):
        for n in ('../config.json','config.json','config.py','nested/manager.py'):
            m=copy.deepcopy(self.manifest); m['files'][n]='0'*64
            with self.assertRaises(ValueError):updater.check_manifest(m)
    def test_install_rollback(self):
        work=updater.stage(self.manifest,self.root,self.get); updater.swap(self.root,work)
        self.assertEqual((self.app/'manager.py').read_bytes(),self.files['manager.py']); self.assertEqual((self.root/'config.json').read_text(),'private'); self.assertEqual((self.root/'tracker.json').read_text(),'tracker'); self.assertEqual((self.root/'RandomizedSeed.cxi').read_text(),'ROM')
        updater.rollback(self.root,work); self.assertEqual((self.app/'manager.py').read_text(),'# old\n')
    def test_unmanaged_data_not_removed(self):
        (self.app/'save.bin').write_text('private'); work=updater.stage(self.manifest,self.root,self.get)
        with self.assertRaises(ValueError):updater.swap(self.root,work)
        self.assertEqual((self.app/'save.bin').read_text(),'private')
    def test_helper_failed_start(self):
        work=updater.stage(self.manifest,self.root,self.get)
        class Failed:
            def poll(self):return 1
        with patch.object(updater,'wait_parent'),patch.object(updater.subprocess,'Popen',return_value=Failed()) as popen,patch.object(updater,'notify'):
            self.assertEqual(updater.helper(self.root,work,123),1); self.assertEqual(popen.call_count,2)
        self.assertEqual((self.app/'manager.py').read_text(),'# old\n'); self.assertEqual((self.root/'config.json').read_text(),'private')
    def test_helper_success(self):
        work=updater.stage(self.manifest,self.root,self.get)
        def launch(*args,**kw):
            pathlib.Path(kw['env']['SLM_UPDATE_READY']).touch(); return object()
        with patch.object(updater,'wait_parent'),patch.object(updater.subprocess,'Popen',side_effect=launch):
            self.assertEqual(updater.helper(self.root,work,123),0)
        self.assertEqual((self.app/'manager.py').read_bytes(),self.files['manager.py']); self.assertFalse(work.exists())

if __name__=='__main__':unittest.main()
