import hashlib
import pathlib
import struct
import tempfile
import unittest
from unittest.mock import patch

import cxi_builder as b
import romfs_patch as p
from test_romfs_patch import synthetic


def make_source():
    old=synthetic()
    rom=0x2000
    eo=0xa00
    es=0x800
    out=bytearray(rom)+bytearray(old[0x1000:])
    out[:0x200]=old[:0x200]
    # Source metadata and an intentionally small compressed .code fixture.
    b.set_u32(out,0x104,len(out)//512)
    b.set_u32(out,0x180,0x400)
    struct.pack_into('<III',out,0x1a0,eo//512,es//512,1)
    b.set_u32(out,0x1b0,rom//512)
    ex=bytearray(0x400)
    ex[0xd]=1
    struct.pack_into('<III',ex,0x10,0x100000,1,0x800)
    out[0x200:0x600]=ex
    out[0x160:0x180]=p.digest(ex)
    fs=bytearray(es)
    code=b'x'*0x100
    banner=b'banner contents'*8
    for i,(name,offset,data) in enumerate([(b'.code',0,code),(b'banner',0x200,banner)]):
        fs[i*16:i*16+len(name)]=name
        struct.pack_into('<II',fs,i*16+8,offset,len(data))
        fs[0x200+offset:0x200+offset+len(data)]=data
        hp=0x1e0-i*32
        fs[hp:hp+32]=p.digest(data)
    out[eo:eo+es]=fs
    out[0x1c0:0x1e0]=p.digest(fs[:0x200])
    return bytes(out)


class CXIRebuildTests(unittest.TestCase):
    def test_repack_and_shift_all_hashes(self):
        with tempfile.TemporaryDirectory() as td:
            a=pathlib.Path(td)/'source.cxi'
            z=pathlib.Path(td)/'test.cxi'
            src=make_source();a.write_bytes(src)
            fake_code=bytes(0x1000)
            new_code=b'X'+fake_code[1:]
            with patch.object(b,'decode_blz',return_value=fake_code),patch.object(b,'patch_main_code',return_value=(new_code,0x804)),patch.object(b,'cro_edits',return_value=[p.Edit(0x180,b'ABCD',b'WXYZ')]):
                self.assertEqual(b.build_experimental_copy(a,z),z)
            self.assertEqual(a.read_bytes(),src)
            with z.open('rb') as f:
                t=p.tree_layout(f)
                self.assertEqual(t.romfs,0x3000)
                data=p.read_at(f,0,0x200)
                self.assertEqual(p.u32(data,0x104)*512,z.stat().st_size)
                ex=p.read_at(f,512,0x400)
                self.assertEqual(ex[0xd]&1,0)
                self.assertEqual(p.u32(ex,0x18),0x804)
                self.assertEqual(p.read_at(f,0xa00+0x200,len(new_code)),new_code)
                self.assertEqual(p.read_at(f,0xa00+0x200+0x1200,120),b'banner contents'*8)
                off,n=p.locate_root_cro(f,t,'DllBattle.cro')
                self.assertEqual(p.read_at(f,off+0x180,4),b'WXYZ')
                p.patch_hash_chain(f,t,set(range(p.ceildiv(t.size3,t.block3))),verify_only=True)
    def test_stale_upr_content_size_normalized(self):
        for stale in (1, 0x400000, 0):
            with self.subTest(stale=stale),tempfile.TemporaryDirectory() as td:
                a=pathlib.Path(td)/'source.cxi';z=pathlib.Path(td)/'test.cxi'
                src=bytearray(make_source())
                b.set_u32(src,0x104,stale)
                a.write_bytes(src)
                code=bytes(0x1000)
                with patch.object(b,'decode_blz',return_value=code),patch.object(b,'patch_main_code',return_value=(code,0x804)),patch.object(b,'cro_edits',return_value=[p.Edit(0x180,b'ABCD',b'WXYZ')]):
                    b.build_experimental_copy(a,z)
                with z.open('rb') as f:
                    t=p.tree_layout(f)
                    self.assertEqual(p.u32(p.read_at(f,0,512),0x104)*512,t.end)
                    self.assertEqual(t.end,z.stat().st_size)
                self.assertEqual(a.read_bytes(),src)

    def test_preserve_file_tail_outside_ncch(self):
        with tempfile.TemporaryDirectory() as td:
            a=pathlib.Path(td)/'source.cxi';z=pathlib.Path(td)/'test.cxi'
            tail=b'not NCCH content'
            src=make_source()+tail;a.write_bytes(src)
            code=bytes(0x1000)
            with patch.object(b,'decode_blz',return_value=code),patch.object(b,'patch_main_code',return_value=(code,0x804)),patch.object(b,'cro_edits',return_value=[p.Edit(0x180,b'ABCD',b'WXYZ')]):
                b.build_experimental_copy(a,z)
            with z.open('rb') as f:
                t=p.tree_layout(f)
                self.assertEqual(p.u32(p.read_at(f,0,512),0x104)*512,t.end)
                self.assertEqual(p.read_at(f,t.end,len(tail)),tail)
            self.assertEqual(a.read_bytes(),src)

    def test_wrong_exheader_size_still_refused(self):
        with tempfile.TemporaryDirectory() as td:
            a=pathlib.Path(td)/'source.cxi';z=pathlib.Path(td)/'test.cxi'
            src=bytearray(make_source());b.set_u32(src,0x180,0x200)
            a.write_bytes(src)
            with patch.object(b,'cro_edits',return_value=[p.Edit(0x180,b'ABCD',b'WXYZ')]):
                with self.assertRaisesRegex(ValueError,'exheader size'):
                    b.build_experimental_copy(a,z)
            self.assertFalse(z.exists())
            self.assertEqual(a.read_bytes(),src)

    def test_bad_input_leaves_no_copy(self):
        with tempfile.TemporaryDirectory() as td:
            a=pathlib.Path(td)/'source.cxi'
            z=pathlib.Path(td)/'test.cxi'
            src=make_source();a.write_bytes(src)
            with self.assertRaises(ValueError):b.build_experimental_copy(a,z)
            self.assertFalse(z.exists())
            self.assertEqual(a.read_bytes(),src)
    def test_rebuild_refuses_existing_destination(self):
        with tempfile.TemporaryDirectory() as td:
            a=pathlib.Path(td)/'source.cxi';a.write_bytes(make_source())
            z=pathlib.Path(td)/'test.cxi';z.write_bytes(b'old file')
            with self.assertRaises(ValueError):b.build_experimental_copy(a,z)
            self.assertEqual(z.read_bytes(),b'old file')


if __name__=='__main__':unittest.main()
