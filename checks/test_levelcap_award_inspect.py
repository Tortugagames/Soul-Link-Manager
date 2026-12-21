import importlib.util
import pathlib
import struct
import unittest

spec=importlib.util.spec_from_file_location('award',pathlib.Path(__file__).with_name('levelcap_award_inspect.py'))
a=importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


class Fake:
    def __init__(self,address=a.EXPECTED):
        self.address=address
    def select(self):pass
    def read(self,addr,n):
        data=bytearray(n)
        if addr==a.HOOK:
            struct.pack_into('<I',data,0,a.HOOK_WORD)
        if addr==a.BADGES:
            data[0]=0x0f
        if addr<=self.address and self.address+len(a.SIGNATURE)<=addr+n:
            p=self.address-addr
            data[p:p+len(a.SIGNATURE)]=a.SIGNATURE
            if p+16<=n:
                struct.pack_into('<I',data,p+12,0xeb000000)
        if addr==self.address+20:
            struct.pack_into('<I',data,0,0xe12fff1e)
        return bytes(data)


class AwardTests(unittest.TestCase):
    def test_find_unchanged(self):
        self.assertEqual(a.find_award(Fake()),a.EXPECTED)
    def test_find_relocated(self):
        self.assertEqual(a.find_award(Fake(0x700100)),0x700100)
    def test_branch_target(self):
        self.assertEqual(a.direct_bl(0x1000,0xebfffffe),0x1000)
        self.assertIsNone(a.direct_bl(0x1000,0xe1a00000))
    def test_capture(self):
        d=a.inspect(Fake())
        self.assertEqual(d['award_store'],a.hx(a.EXPECTED))
        self.assertEqual(d['badge_candidate']['count'],4)
        self.assertTrue(d['main_text_tail']['all_zero'])

if __name__=='__main__':unittest.main()
