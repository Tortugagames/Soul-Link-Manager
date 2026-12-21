import importlib.util
import pathlib
import struct
import tempfile
import hashlib
import unittest

spec = importlib.util.spec_from_file_location('inspect_rom', pathlib.Path(__file__).with_name('levelcap_inspect.py'))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class TestInspector(unittest.TestCase):
    def test_blz_backwards_match(self):
        data = bytes([0, 0xE0, 65, 65, 65, 0x10]) + struct.pack('<II', (8<<24)|14, 6)
        self.assertEqual(m.decode_blz(data), b'A'*20)

    def test_bad_blz(self):
        with self.assertRaises(ValueError):
            m.decode_blz(b'\x00'*4)
        with self.assertRaises(ValueError):
            m.decode_blz(b'\x00'*4+struct.pack('<II', (8<<24)|100, 4))

    def test_arm_branch(self):
        self.assertEqual(m.branch_target(0x1000, 0xEB000000), 0x1008)
        self.assertEqual(m.branch_target(0x1000, 0xEBFFFFFE), 0x1000)
        self.assertIsNone(m.branch_target(0x1000, 0xE1A00000))

    def sample(self):
        start = 0x100000
        length = 0x6199A0
        pages = (length+4095)//4096
        code = bytearray(pages*4096 + 2*4096)
        struct.pack_into('<I', code, m.HOOK-start, m.HOOK_WORD)
        struct.pack_into('<I', code, m.WRITER-start, 0xEB000000)
        head = bytearray(512)
        head[0x100:0x104] = b'NCCH'
        struct.pack_into('<Q', head, 0x118, m.TITLE)
        ex_off = 0xA00
        ex_size = 512+len(code)
        struct.pack_into('<II', head, 0x1A0, ex_off//512, ex_size//512)
        ext = bytearray(0x800)
        struct.pack_into('<III', ext, 0x10, start, pages, length)
        struct.pack_into('<III', ext, 0x20, start+pages*4096, 1, 0x100)
        struct.pack_into('<III', ext, 0x30, start+(pages+1)*4096, 1, 0x100)
        exefs = bytearray(512)
        exefs[:5] = b'.code'
        struct.pack_into('<II', exefs, 8, 0, len(code))
        exefs[0x1e0:0x200] = hashlib.sha256(code).digest()
        return head+ext+exefs+code

    def test_inspect_synthetic_container(self):
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td)/'test.cxi'
            p.write_bytes(self.sample())
            code, info = m.read_code(p)
            result = m.inspect_code(code, info)
            self.assertEqual(result['runtime_probe_hook'], m.hx(m.HOOK))
            self.assertTrue(result['primary'])
            self.assertTrue(result['call_targets'])
            self.assertIsNotNone(result['text_padding_candidate'])

    def test_hash_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td)/'test.cxi'
            data = self.sample()
            data[-1] = 123
            p.write_bytes(data)
            with self.assertRaisesRegex(ValueError, 'Pruefsumme'):
                m.read_code(p)


if __name__ == '__main__':
    unittest.main()
