import hashlib
import pathlib
import struct
import tempfile
import unittest

import levelcap as p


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



"""Small independent A32 interpreter for the emitted hook subset.
Tests instruction encodings and control flow, not actual game routines.
"""
import struct
import unittest
from levelcap import *

MASK=0xffffffff


class StubCPU:
    def __init__(self,mask,level,old,award,threshold,base=0x6a5000):
        self.mem={}
        self.r=[0]*16
        self.r[0]=level;self.r[4]=0x9000000;self.r[7]=0x9001000
        self.r[13]=0xffffd00
        self.r[15]=base+HOOK
        self.resume=base+HOOK+12
        self.exit=base+HOOK+8+CAP_EXIT_DELTA
        self.threshold=threshold
        self.calls=[]
        self.N=self.Z=self.C=self.V=False
        self.write(BADGES,mask,1)
        self.write(self.r[4]+8,old)
        self.write(self.r[4]+0xc,25,2)
        self.write(self.r[4]+0x153,2,1)
        self.write(self.r[7],award)
        self.load(STUB,cap_stub())
        self.load(base+HOOK,words(0xe1a0c00f,0xe51ff004,STUB))

    def load(self,addr,data):
        for i,b in enumerate(data):self.mem[addr+i]=b
    def write(self,addr,n,size=4):self.load(addr,n.to_bytes(size,'little'))
    def read(self,addr,n=4):return int.from_bytes(bytes(self.mem.get(addr+i,0) for i in range(n)),'little')
    def reg(self,i,addr):return addr+8 if i==15 else self.r[i]
    def run(self):
        for _ in range(300):
            pc=self.r[15]
            if pc in (self.resume,self.exit):return pc
            if pc==GROWTH_CONTEXT:
                self.calls.append(('context',self.r[0],self.r[1]))
                self.r[0]=0;self.r[12]=0xdeadbeef;self.r[15]=self.r[14];continue
            if pc==GROWTH_THRESHOLD:
                self.calls.append(('threshold',self.r[0]))
                self.r[0]=self.threshold;self.r[12]=0xabcdef;self.r[15]=self.r[14];continue
            w=self.read(pc)
            self.r[15]=pc+4
            cond=w>>28
            take={0:self.Z,1:not self.Z,2:self.C,8:self.C and not self.Z,9:not self.C or self.Z,14:True}
            if cond not in take:raise AssertionError(f'unknown condition {cond}')
            if not take[cond]:continue
            if w&0x0e000000==0x0a000000:
                d=w&0xffffff
                if d&0x800000:d-=1<<24
                if w&0x1000000:self.r[14]=pc+4
                self.r[15]=(pc+8+4*d)&MASK
            elif w&0x0fffffff in (0x092d1001,0x08bd1001):
                if w&0x0fffffff==0x092d1001:
                    self.r[13]-=8
                    self.write(self.r[13],self.r[0]);self.write(self.r[13]+4,self.r[12])
                else:
                    self.r[0]=self.read(self.r[13]);self.r[12]=self.read(self.r[13]+4)
                    self.r[13]+=8
            elif w&0x0e000090==0x00000090:
                rn=(w>>16)&15;rd=(w>>12)&15
                assert w&0x100000 and w&0x20
                off=((w>>4)&0xf0)|(w&15)
                self.r[rd]=self.read(self.reg(rn,pc)+off,2)
            elif w&0x0c000000==0x04000000:
                rn=(w>>16)&15;rd=(w>>12)&15
                off=self.reg(w&15,pc) if w&0x02000000 else w&0xfff
                a=self.reg(rn,pc)+(off if w&0x800000 else -off)
                size=1 if w&0x400000 else 4
                if w&0x100000:self.r[rd]=self.read(a,size)
                else:self.write(a,self.reg(rd,pc),size)
            elif w&0x0c000000==0:
                op=(w>>21)&15;rn=(w>>16)&15;rd=(w>>12)&15
                a=self.reg(rn,pc)
                if w&0x02000000:
                    v=w&255;k=((w>>8)&15)*2
                    b=((v>>k)|(v<<(32-k)))&MASK
                else:
                    b=self.reg(w&15,pc)
                    if w&0xff0:
                        assert (w>>5)&3==1
                        b>>=(w>>7)&31
                if op in (2,10):v=(a-b)&MASK
                elif op==4:v=(a+b)&MASK
                elif op==8:v=a&b
                elif op==13:v=b
                else:raise AssertionError(f'unknown op {op} at {pc:x}')
                if op not in (8,10):self.r[rd]=v
                if w&0x100000 or op in (8,10):
                    self.Z=v==0;self.N=bool(v&0x80000000)
                    if op in (2,10):self.C=a>=b
            else:raise AssertionError(f'unknown word {w:x} at {pc:x}')
        raise AssertionError('stub did not return')


class HookTests(unittest.TestCase):
    def test_all_badge_masks_and_crossing_grants(self):
        for mask in range(256):
            cap=CAPS[mask.bit_count()]
            for old,award,threshold in [(900,100,1000),(950,200,1000),(500,100,1000),(1050,5,1000),(1000,1,1000),(0,0,1000)]:
                cpu=StubCPU(mask,cap-1,old,award,threshold)
                end=cpu.run()
                grant=min(award,max(0,threshold-old))
                self.assertEqual(cpu.read(cpu.r[7]),grant)
                self.assertEqual(cpu.r[2],grant)
                self.assertEqual(cpu.r[0],cap-1)
                self.assertEqual(cpu.r[13],0xffffd00)
                self.assertEqual(cpu.calls,[('context',25,2),('threshold',cap)])
                self.assertEqual(end,cpu.resume if grant else cpu.exit)
    def test_at_and_above_cap_discards_without_growth_call(self):
        for mask in range(256):
            cap=CAPS[mask.bit_count()]
            for level in (cap,cap+1,100):
                cpu=StubCPU(mask,level,900,500,1000)
                self.assertEqual(cpu.run(),cpu.exit)
                self.assertEqual(cpu.read(cpu.r[7]),0)
                self.assertEqual(cpu.calls,[])
    def test_relocated_battle_module(self):
        for base in (0x600000,0x6a5000,0xc34000):
            cpu=StubCPU(15,36,900,200,1000,base=base)
            self.assertEqual(cpu.run(),cpu.resume)
            self.assertEqual(cpu.read(cpu.r[7]),100)
    def test_output_fits_observed_text_tail(self):
        self.assertLessEqual(len(cap_stub()),292)
    def compatible_fixture(self):
        # Original synthetic bytes, not any game instructions.
        code=bytearray(MAIN_CODE_SIZE)
        signatures=[]
        for i,(addr,n,_,name) in enumerate(MAIN_SIGNATURES,1):
            offset=addr-MAIN_BASE
            sample=bytes((j*17+i)%256 for j in range(n))
            code[offset:offset+n]=sample
            signatures.append((addr,n,hashlib.sha256(sample).hexdigest(),name))
        return code,tuple(signatures)

    def test_new_seed_with_unrelated_randomization_is_accepted(self):
        code,sigs=self.compatible_fixture()
        original_hash=hashlib.sha256(code).hexdigest()
        code[0x100]=0x4a
        code[MAIN_LAYOUT[0][1]*4096+0x100]=0x9b
        self.assertNotEqual(hashlib.sha256(code).hexdigest(),original_hash)
        with unittest.mock.patch('levelcap.MAIN_SIGNATURES',sigs),unittest.mock.patch('levelcap.MAIN_SHA',original_hash):
            before=bytes(code)
            out,new_size=patch_main_code(before,MAIN_LAYOUT[0][2],MAIN_LAYOUT[0][1],layout=MAIN_LAYOUT)
        i=STUB-MAIN_BASE
        stub=cap_stub()
        self.assertEqual(len(out),len(before))
        self.assertEqual(new_size,i+len(stub))
        self.assertEqual(out[:i],before[:i])
        self.assertEqual(out[i:i+len(stub)],stub)
        self.assertEqual(out[i+len(stub):],before[i+len(stub):])

    def test_modified_xp_helper_rejects_new_seed(self):
        code,sigs=self.compatible_fixture()
        with unittest.mock.patch('levelcap.MAIN_SIGNATURES',sigs):
            for addr,n,_,name in sigs:
                with self.subTest(helper=name):
                    off=addr-MAIN_BASE
                    code[off+n-1]^=1
                    with self.assertRaisesRegex(ValueError,'EP-Signaturen abweichend'):
                        patch_main_code(bytes(code),MAIN_LAYOUT[0][2],MAIN_LAYOUT[0][1],layout=MAIN_LAYOUT)
                    code[off+n-1]^=1

    def test_incompatible_layout_or_occupied_padding_still_rejected(self):
        code,sigs=self.compatible_fixture()
        with unittest.mock.patch('levelcap.MAIN_SIGNATURES',sigs):
            layout=list(MAIN_LAYOUT);layout[2]=(layout[2][0]+4096,*layout[2][1:])
            with self.assertRaisesRegex(ValueError,'Speicherlayout'):
                patch_main_code(bytes(code),MAIN_LAYOUT[0][2],MAIN_LAYOUT[0][1],layout=layout)
            with self.assertRaisesRegex(ValueError,'Speicherlayout'):
                patch_main_code(bytes(code[:-1]),MAIN_LAYOUT[0][2],MAIN_LAYOUT[0][1],layout=MAIN_LAYOUT)
            code[STUB-MAIN_BASE+200]=1
            with self.assertRaisesRegex(ValueError,'padding is nonzero'):
                patch_main_code(bytes(code),MAIN_LAYOUT[0][2],MAIN_LAYOUT[0][1],layout=MAIN_LAYOUT)

    def test_exact_diagnosed_hash_remains_accepted(self):
        code=bytes(MAIN_CODE_SIZE)
        with unittest.mock.patch('levelcap.MAIN_SHA',hashlib.sha256(code).hexdigest()):
            out,new_size=patch_main_code(code,MAIN_LAYOUT[0][2],MAIN_LAYOUT[0][1],layout=MAIN_LAYOUT)
            self.assertEqual(out[STUB-MAIN_BASE:new_size],cap_stub())

    def test_invalid_fingerprint_rejected(self):
        with self.assertRaises(ValueError):cro_edits(bytes(1024))
        with self.assertRaises(ValueError):patch_main_code(bytes(4096),0,1,layout=MAIN_LAYOUT)




import hashlib
import pathlib
import struct
import tempfile
import unittest
from unittest.mock import patch

import levelcap as b
import levelcap as p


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

    def test_new_randomized_code_signature_profile_builds_a_new_rom(self):
        with tempfile.TemporaryDirectory() as td:
            a=pathlib.Path(td)/'source.cxi';z=pathlib.Path(td)/'test.cxi'
            src=bytearray(make_source())
            ex=bytearray(src[512:512+0x400])
            for i,layout in enumerate(b.MAIN_LAYOUT):
                struct.pack_into('<III',ex,0x10+i*0x10,*layout)
            src[512:512+0x400]=ex
            src[0x160:0x180]=p.digest(ex)
            a.write_bytes(src)
            code=bytearray(b.MAIN_CODE_SIZE)
            signatures=[]
            for i,(addr,n,_,name) in enumerate(b.MAIN_SIGNATURES,1):
                offset=addr-b.MAIN_BASE
                sample=bytes((j*23+i)%256 for j in range(n))
                code[offset:offset+n]=sample
                signatures.append((addr,n,hashlib.sha256(sample).hexdigest(),name))
            original_hash=hashlib.sha256(code).hexdigest()
            code[0x100]=0x5c
            with patch.object(b,'decode_blz',return_value=bytes(code)),patch.object(b,'MAIN_SIGNATURES',tuple(signatures)),patch.object(b,'MAIN_SHA',original_hash),patch.object(b,'cro_edits',return_value=[p.Edit(0x180,b'ABCD',b'WXYZ')]):
                b.build_experimental_copy(a,z)
            self.assertEqual(a.read_bytes(),src)
            with z.open('rb') as f:
                h=p.read_at(f,0,512)
                eo=p.u32(h,0x1a0)*512
                patched_code=p.read_at(f,eo+512,len(code))
                off=b.STUB-b.MAIN_BASE
                self.assertEqual(patched_code[:off],code[:off])
                self.assertEqual(patched_code[off:off+len(b.cap_stub())],b.cap_stub())
                self.assertEqual(patched_code[off+len(b.cap_stub()):],code[off+len(b.cap_stub()):])
                t=p.tree_layout(f)
                p.patch_hash_chain(f,t,set(range(p.ceildiv(t.size3,t.block3))),verify_only=True)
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
