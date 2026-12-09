import base64, json, pathlib, struct, tempfile, unittest, hashlib
from unittest.mock import patch
import desktop, design, core, updater

class DesktopTests(unittest.TestCase):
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

if __name__=='__main__':unittest.main()
