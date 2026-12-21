"""Small independent A32 interpreter for the emitted hook subset.
Tests instruction encodings and control flow, not actual game routines.
"""
import struct
import unittest
from battle_hook import *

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
    def test_invalid_fingerprint_rejected(self):
        with self.assertRaises(ValueError):cro_edits(bytes(1024))
        with self.assertRaises(ValueError):patch_main_code(bytes(4096),0,1)


if __name__=='__main__':unittest.main()
