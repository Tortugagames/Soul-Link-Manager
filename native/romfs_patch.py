"""Research-stage same-size CRO patch writer for a locally generated NCCH.

Only explicit, verified replacement bytes in a selected CRO's executable
section are accepted. The original CXI is never opened for writing. The new
file is created exclusively, and the affected IVFC hashes and NCCH RomFS
superblock hash are refreshed. This module does not contain a game ROM or
an XP hook and is not connected to the released manager.
"""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import shutil
import stat
import struct

Y_TITLE=0x0004000000055E00
MEDIA=0x200
CRO_MAX=32*1024*1024


def u32(b,p=0):return struct.unpack_from('<I',b,p)[0]
def u64(b,p=0):return struct.unpack_from('<Q',b,p)[0]
def digest(b):return hashlib.sha256(b).digest()
def ceildiv(n,k):return (n+k-1)//k
def align(n,k):return ceildiv(n,k)*k


def read_at(f,off,n):
    if off<0 or n<0:raise ValueError('invalid range')
    f.seek(off)
    b=f.read(n)
    if len(b)!=n:raise ValueError('truncated file')
    return b


def write_at(f,off,b):
    f.seek(off)
    f.write(b)


@dataclass(frozen=True)
class Edit:
    offset:int
    expected:bytes
    replacement:bytes


@dataclass(frozen=True)
class Tree:
    romfs:int
    end:int
    master:int
    master_size:int
    level1:int
    size1:int
    block1:int
    level2:int
    size2:int
    block2:int
    level3:int
    size3:int
    block3:int
    superblock_size:int


def tree_layout(f):
    actual=os.fstat(f.fileno()).st_size
    h=read_at(f,0,MEDIA)
    if h[0x100:0x104]!=b'NCCH' or u64(h,0x118)!=Y_TITLE:
        raise ValueError('only standalone generated Pokemon Y NCCH supported')
    if h[0x18e]!=0 or not h[0x18f]&4:
        raise ValueError('unsupported media size or encrypted NCCH')
    rom=u32(h,0x1b0)*MEDIA
    end=rom+u32(h,0x1b4)*MEDIA
    superblock=u32(h,0x1b8)*MEDIA
    if not 0<rom<end<=actual or not MEDIA<=superblock<=end-rom:
        raise ValueError('invalid RomFS bounds')
    iv=read_at(f,rom,0x60)
    if iv[:4]!=b'IVFC' or u32(iv,4)!=0x10000:
        raise ValueError('unsupported RomFS hash tree')
    master_size=u32(iv,8)
    sizes=[u64(iv,p) for p in (0x14,0x2c,0x44)]
    logs=[u32(iv,p) for p in (0x1c,0x34,0x4c)]
    if not all(9<=x<=20 for x in logs) or not all(0<x<=end-rom for x in sizes):
        raise ValueError('invalid IVFC level size')
    b1,b2,b3=(1<<x for x in logs)
    s1,s2,s3=sizes
    if s2!=ceildiv(s3,b3)*32 or s1!=ceildiv(s2,b2)*32 or master_size!=ceildiv(s1,b1)*32:
        raise ValueError('unsupported IVFC layout')
    l3=rom+align(0x60+master_size,b3)
    l1=l3+align(s3,b3)
    l2=l1+align(s1,b1)
    if l2+align(s2,b2)>end:
        raise ValueError('IVFC extends outside NCCH')
    return Tree(rom,end,rom+0x60,master_size,l1,s1,b1,l2,s2,b2,l3,s3,b3,superblock)


def locate_root_cro(f,t,name):
    if not name.lower().endswith('.cro') or '/' in name or '\\' in name:
        raise ValueError('only root CRO files allowed')
    hdr=read_at(f,t.level3,0x28)
    if u32(hdr)!=0x28:raise ValueError('invalid RomFS level 3')
    do,dl,fo,fl,data=(u32(hdr,p) for p in (0xc,0x10,0x1c,0x20,0x24))
    if not 24<=dl<=CRO_MAX or not 32<=fl<=CRO_MAX:
        raise ValueError('invalid metadata size')
    if not all(o+n<=t.size3 for o,n in [(do,dl),(fo,fl)]):
        raise ValueError('metadata outside RomFS')
    root=read_at(f,t.level3+do,24)
    files=read_at(f,t.level3+fo,fl)
    cur=u32(root,12)
    visited=set()
    found=[]
    while cur!=0xffffffff:
        if cur in visited or cur+32>fl:
            raise ValueError('invalid root file chain')
        visited.add(cur)
        parent,sibling=struct.unpack_from('<II',files,cur)
        off,length=struct.unpack_from('<QQ',files,cur+8)
        ns=u32(files,cur+28)
        if ns>4096 or ns%2 or cur+32+ns>fl:
            raise ValueError('invalid name')
        filename=files[cur+32:cur+32+ns].decode('utf-16-le')
        if filename==name:
            if parent!=0 or not 0<length<=CRO_MAX or data+off+length>t.size3:
                raise ValueError('invalid CRO location')
            found.append((t.level3+data+off,length))
        cur=sibling
    if len(found)!=1:raise ValueError('CRO not uniquely identified')
    return found[0]


def apply_edits(module,edits):
    if len(module)<0x138 or module[0x80:0x84]!=b'CRO0':
        raise ValueError('invalid CRO')
    start,n=struct.unpack_from('<II',module,0xb0)
    if not 0x138<=start<start+n<=len(module):
        raise ValueError('invalid CRO executable section')
    result=bytearray(module)
    end=start
    for e in sorted(edits,key=lambda x:x.offset):
        if not e.expected or len(e.expected)!=len(e.replacement):
            raise ValueError('only nonempty same-size edits')
        if e.offset<end or e.offset+len(e.expected)>start+n:
            raise ValueError('overlapping or out-of-section edit')
        if module[e.offset:e.offset+len(e.expected)]!=e.expected:
            raise ValueError('original instructions mismatch')
        result[e.offset:e.offset+len(e.expected)]=e.replacement
        end=e.offset+len(e.expected)
    if not edits:raise ValueError('no changes requested')
    # CRO0 documented code hash (0x20) covers code offset up to the
    # module-name offset, including text padding. UPR may have left this
    # hash stale, so do not require its old value. No CRR signing is done:
    # this test writer targets the same emulator workflow as UPR.
    module_name_offset=u32(module,0xc0)
    if not start+n<=module_name_offset<=len(module):
        raise ValueError('invalid CRO code hash bounds')
    result[0x20:0x40]=digest(result[start:module_name_offset])
    return bytes(result)


def changed_blocks(off,length,start,block):
    a=off-start
    if a<0 or length<=0:raise ValueError('invalid changed range')
    return set(range(a//block,(a+length-1)//block+1))


def patch_hash_chain(f,t,blocks3,*,verify_only=False):
    """Update or verify just the IVFC blocks touched by replacement bytes."""
    blocks2=set()
    blocks1=set()
    for i in sorted(blocks3):
        if i>=ceildiv(t.size3,t.block3):
            raise ValueError('level 3 block out of range')
        expected=digest(read_at(f,t.level3+i*t.block3,t.block3))
        pos=t.level2+i*32
        if verify_only:
            if read_at(f,pos,32)!=expected:raise ValueError('level 3 hash mismatch')
        else:write_at(f,pos,expected)
        blocks2.add((i*32)//t.block2)
    for i in sorted(blocks2):
        expected=digest(read_at(f,t.level2+i*t.block2,t.block2))
        pos=t.level1+i*32
        if verify_only:
            if read_at(f,pos,32)!=expected:raise ValueError('level 2 hash mismatch')
        else:write_at(f,pos,expected)
        blocks1.add((i*32)//t.block1)
    for i in sorted(blocks1):
        expected=digest(read_at(f,t.level1+i*t.block1,t.block1))
        pos=t.master+i*32
        if verify_only:
            if read_at(f,pos,32)!=expected:raise ValueError('level 1 hash mismatch')
        else:write_at(f,pos,expected)
    hashval=digest(read_at(f,t.romfs,t.superblock_size))
    if verify_only:
        if read_at(f,0x1e0,32)!=hashval:raise ValueError('NCCH RomFS hash mismatch')
    else:write_at(f,0x1e0,hashval)


def build_test_copy(source,destination,module_name,edits,*,expected_module_sha256=None):
    """Create isolated patched copy. Do not use for an unverified native hook."""
    source=Path(source)
    destination=Path(destination)
    if source.is_symlink() or destination.exists() or destination.is_symlink() or source.resolve()==destination.resolve():
        raise ValueError('use separate new destination file')
    if not stat.S_ISREG(source.stat().st_mode):
        raise ValueError('source is not a regular file')
    edits=tuple(edits)
    created=False
    try:
        # Validate source fully before creating a copy.
        with source.open('rb') as f:
            t=tree_layout(f)
            offset,n=locate_root_cro(f,t,module_name)
            old=read_at(f,offset,n)
            if expected_module_sha256 and hashlib.sha256(old).hexdigest()!=expected_module_sha256:
                raise ValueError('CRO fingerprint mismatch')
            new=apply_edits(old,edits)
            blocks3=set()
            for e in edits:
                blocks3 |= changed_blocks(offset+e.offset,len(e.expected),t.level3,t.block3)
            blocks3 |= changed_blocks(offset+0x20,32,t.level3,t.block3)
            patch_hash_chain(f,t,blocks3,verify_only=True)
            f.seek(0)
            with destination.open('xb') as out:
                created=True
                shutil.copyfileobj(f,out,1024*1024)
        with destination.open('r+b') as out:
            copy_tree=tree_layout(out)
            if copy_tree!=t or read_at(out,offset,n)!=old:
                raise ValueError('copy verification failed')
            # Same-size code edits preserve all offsets and untouched data.
            for e in edits:
                write_at(out,offset+e.offset,e.replacement)
            write_at(out,offset+0x20,new[0x20:0x40])
            patch_hash_chain(out,t,blocks3)
            out.flush()
            os.fsync(out.fileno())
            if read_at(out,offset,n)!=new:
                raise ValueError('patched CRO verification failed')
            patch_hash_chain(out,t,blocks3,verify_only=True)
        return destination
    except BaseException:
        if created:
            destination.unlink(missing_ok=True)
        raise
