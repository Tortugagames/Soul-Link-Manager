import importlib.util
import pathlib
import struct
import unittest

spec=importlib.util.spec_from_file_location('battle_inspect',pathlib.Path(__file__).with_name('levelcap_battle_inspect.py'))
b=importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)


class TestBattleInspect(unittest.TestCase):
    def module(self):
        data=bytearray(4096)
        data[0x80:0x84]=b'CRO0'
        struct.pack_into('<II',data,0xb0,0x200,0x800)
        for i in range(0x200,0xa00,4):
            struct.pack_into('<I',data,i,0xE2800000 | (i&0xfff))
        return bytes(data)

    def test_map_relocated_window(self):
        data=self.module()
        sampled=bytearray(data[0x400:0x500])
        struct.pack_into('<I',sampled,20,0xeb123456) # one relocated word
        hits=b.module_candidates(data,sampled,0x006a6800,0x006a6840)
        self.assertTrue(hits)
        self.assertEqual(hits[0]['address_file_offset'],0x440)
        self.assertEqual(hits[0]['matching_words'],63)

    def test_no_match(self):
        self.assertEqual(b.module_candidates(self.module(),bytes(256),0x006a6800,0x006a6840),[])

    def test_truncated_module(self):
        self.assertIsNone(b.cro_text(b'bad'))

    def test_decode_blz(self):
        data=bytes([0,0xE0,65,65,65,0x10])+struct.pack('<II',(8<<24)|14,6)
        self.assertEqual(b.decode_blz(data),b'A'*20)


if __name__=='__main__':
    unittest.main()
