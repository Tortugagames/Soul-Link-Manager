import hashlib
import pathlib
import struct
import tempfile
import unittest

import romfs_patch as p


def synthetic():
    # Minimal standalone NCCH with a root CRO file and a complete IVFC tree.
    block=512
    rom=0x1000
    data_offset=512
    cro=bytearray(1024)
    cro[0x80:0x84]=b'CRO0'
    struct.pack_into('<II',cro,0xb0,0x180,0x200)
    struct.pack_into('<I',cro,0xc0,0x380)
    cro[0x180:0x184]=b'ABCD'
    size3=data_offset+len(cro)
    size2=p.ceildiv(size3,block)*32
    size1=p.ceildiv(size2,block)*32
    master=p.ceildiv(size1,block)*32
    l3=rom+p.align(0x60+master,block)
    l1=l3+p.align(size3,block)
    l2=l1+p.align(size1,block)
    end=l2+p.align(size2,block)
    data=bytearray(end)
    data[0x100:0x104]=b'NCCH'
    struct.pack_into('<Q',data,0x118,p.Y_TITLE)
    data[0x18f]=4
    struct.pack_into('<III',data,0x1b0,rom//512,(end-rom)//512,1)
    data[rom:rom+4]=b'IVFC'
    struct.pack_into('<II',data,rom+4,0x10000,master)
    for off,size in [(0x14,size1),(0x2c,size2),(0x44,size3)]:
        struct.pack_into('<Q',data,rom+off,size)
    for off in (0x1c,0x34,0x4c):struct.pack_into('<I',data,rom+off,9)
    name='DllBattle.cro'.encode('utf-16-le')
    fileoff=0x60
    struct.pack_into('<I',data,l3,0x28)
    struct.pack_into('<II',data,l3+0xc,0x40,24)
    struct.pack_into('<II',data,l3+0x1c,fileoff,32+len(name))
    struct.pack_into('<I',data,l3+0x24,data_offset)
    struct.pack_into('<I',data,l3+0x40+12,0)
    struct.pack_into('<IIQQII',data,l3+fileoff,0,0xffffffff,0,len(cro),0xffffffff,len(name))
    data[l3+fileoff+32:l3+fileoff+32+len(name)]=name
    data[l3+data_offset:l3+data_offset+len(cro)]=cro
    for i in range(p.ceildiv(size3,block)):
        data[l2+32*i:l2+32*i+32]=hashlib.sha256(data[l3+block*i:l3+block*(i+1)]).digest()
    for i in range(p.ceildiv(size2,block)):
        data[l1+32*i:l1+32*i+32]=hashlib.sha256(data[l2+block*i:l2+block*(i+1)]).digest()
    for i in range(p.ceildiv(size1,block)):
        data[rom+0x60+32*i:rom+0x60+32*i+32]=hashlib.sha256(data[l1+block*i:l1+block*(i+1)]).digest()
    data[0x1e0:0x200]=hashlib.sha256(data[rom:rom+block]).digest()
    return bytes(data)


class PatchTests(unittest.TestCase):
    def test_patch_new_copy_only(self):
        with tempfile.TemporaryDirectory() as td:
            a=pathlib.Path(td)/'source.cxi'
            b=pathlib.Path(td)/'test.cxi'
            initial=synthetic()
            a.write_bytes(initial)
            p.build_test_copy(a,b,'DllBattle.cro',[p.Edit(0x180,b'ABCD',b'WXYZ')])
            self.assertEqual(a.read_bytes(),initial)
            with b.open('rb') as f:
                t=p.tree_layout(f)
                pos,n=p.locate_root_cro(f,t,'DllBattle.cro')
                cro=p.read_at(f,pos,n)
                self.assertEqual(cro[0x180:0x184],b'WXYZ')
                self.assertEqual(cro[0x20:0x40],hashlib.sha256(cro[0x180:0x380]).digest())
                p.patch_hash_chain(f,t,set(range(p.ceildiv(t.size3,t.block3))),verify_only=True)
    def test_mismatch_refused_without_copy(self):
        with tempfile.TemporaryDirectory() as td:
            a=pathlib.Path(td)/'source.cxi'
            b=pathlib.Path(td)/'test.cxi'
            a.write_bytes(synthetic())
            with self.assertRaises(ValueError):
                p.build_test_copy(a,b,'DllBattle.cro',[p.Edit(0x180,b'BAD!',b'WXYZ')])
            self.assertFalse(b.exists())
    def test_existing_destination_untouched(self):
        with tempfile.TemporaryDirectory() as td:
            a=pathlib.Path(td)/'source.cxi'
            b=pathlib.Path(td)/'test.cxi'
            a.write_bytes(synthetic())
            b.write_bytes(b'old run')
            with self.assertRaises(ValueError):
                p.build_test_copy(a,b,'DllBattle.cro',[p.Edit(0x180,b'ABCD',b'WXYZ')])
            self.assertEqual(b.read_bytes(),b'old run')
    def test_original_cannot_be_destination(self):
        with tempfile.TemporaryDirectory() as td:
            a=pathlib.Path(td)/'source.cxi'
            a.write_bytes(synthetic())
            with self.assertRaises(ValueError):
                p.build_test_copy(a,a,'DllBattle.cro',[p.Edit(0x180,b'ABCD',b'WXYZ')])
    def test_outside_text_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            a=pathlib.Path(td)/'source.cxi'
            b=pathlib.Path(td)/'test.cxi'
            a.write_bytes(synthetic())
            with self.assertRaises(ValueError):
                p.build_test_copy(a,b,'DllBattle.cro',[p.Edit(0x80,b'CRO0',b'BAD!')])

if __name__=='__main__':unittest.main()
