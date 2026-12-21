"""Optional native battle XP cap for the verified Pokémon Y v1.0 build.

Local seed generation only. No ROM, save, lobby or network data is distributed.
The existing seed is never written by this module; only a new temporary copy
is built. The engine installs it through the existing seed transaction.
"""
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


"""Experimental, original ARMv6 A32 battle XP grant limiter for the observed Y build.

Only a locally owned seed with the verified code layout and compatible
XP-helper signatures may be patched with this research hook. Nothing runs in the manager. Badge address is an experimental
candidate, not independently verified across restarts. Eight badges currently
select cap 65; post-E4/Champion, Rare Candies and daycare are not implemented.
"""
import struct

MAIN_BASE = 0x00100000
STUB = 0x0053BEDC
BADGES = 0x08C6A6A0
GROWTH_CONTEXT = 0x00167DB0
GROWTH_THRESHOLD = 0x00167F98
HOOK = 0x726B8
CAP_EXIT_DELTA = 0x260
MAIN_SHA = 'e55db1272a5a717518af86d85c2ea63a694ce1a0ab7bae55939321813b291e88'
CRO_SHA = '9c07a3342dfba4adfc3569271d65fe9fad88f1e271d5ba650179377e60d0a5a1'
# Main executable layout of the tested Pokémon Y 1.0 revision. Full-code
# SHA is not a suitable seed identity: UPR can alter unrelated code/data
# per generated seed. The exact battle CRO hash remains mandatory.
MAIN_LAYOUT = (
    (0x00100000, 1084, 4439772),  # text
    (0x0053C000, 106, 432708),   # rodata
    (0x005A6000, 69, 278720),    # data
)
MAIN_CODE_SIZE = 0x4EB000
# Hashes (not copied game instructions) of verified live function windows
# from the award diagnostic. Absolute locations, lengths and hashes anchor
# the precise helper calling convention and the XP path used by the hook.
MAIN_SIGNATURES = (
    (0x00167DB0, 0x68, '2f661bb730bc8102f1f5ebdaac7b9cf0e5e700e7850fea4d2c7a6ba16e0ac720', 'growth context'),
    (0x00167F98, 0x1C, 'a9c52defc1b6a56f11924b62ab5e71d6b6a16be10569955f52fdc579a593f502', 'growth threshold'),
    (0x0039D6E8, 0x5C, '7401502d53a0d1528db4c923699f59e6b7d6e7b90c5e5eb63030b3b3d4f83371', 'XP setter'),
    (0x00174C0C, 0xC0, 'b509eaeffba7972dc680872ecb60e3a5875425bfa67d55078a1abf8a5d52e911', 'species/form lookup'),
    (0x00175C78, 0x80, '9e4ee81a41b68a5583f4e8833e4c57f9cf983c651cb7421f1f71f0e55a8f1920', 'species property table'),
    (0x00175FEC, 0x74, 'cfd03162a52f5f135524dfdefa0929b8a9bfe4307106f1028ce161d571cd7735', 'growth cache lookup'),
    (0x00174DD8, 0x34, 'd9ebf757364410d9a2f678b09ee12c6517f365dcb77725013df5a951da6f361e', 'growth cache setter'),
)
CAPS = (12,25,32,34,37,42,48,59,65)


def words(*v):
    return struct.pack('<'+'I'*len(v),*v)


def imm12(n):
    for rot in range(16):
        for byte in range(256):
            k = 2*rot
            if ((byte>>k)|(byte<<(32-k)))&0xffffffff == n:
                return rot<<8|byte
    raise ValueError(f'not an ARM immediate: {n:#x}')


def branch(address,target,*,link=False,cond=14):
    d=target-address-8
    if d%4 or not -(1<<25)<=d<(1<<25):
        raise ValueError('branch out of reach')
    return cond<<28|0x0a000000|int(link)<<24|(d//4&0xffffff)


def cap_stub(base=STUB):
    """Build original cap code. No copyrighted game routines are included.

    Entry r0=level, r4=battle party object, r7=&remaining XP, r12=hook+8.
    Read local mask, then use the game's growth functions to find exact XP
    threshold. Clamp the *remaining grant* itself before the stock routine.
    r10 is saved by the parent function; r0 and continuation are preserved.
    """
    out=[]
    labels={}
    pending=[]
    def emit(w):out.append(w)
    def mark(name):labels[name]=base+4*len(out)
    def b(name,cond=14):
        pending.append((len(out),'b',name,cond))
        emit(0)
    def bl(address):emit(branch(base+4*len(out),address,link=True))
    def literal(name):
        pending.append((len(out),'ldr',name,0));emit(0)
    def adr(name):
        pending.append((len(out),'adr',name,0));emit(0)
    literal('badge_ptr')                 # ldr r1, =local badge mask
    emit(0xe5d11000)                    # ldrb r1,[r1]
    emit(0xe3a0a000)                    # mov r10,#0
    mark('count')
    emit(0xe3510000)                    # cmp r1,#0
    b('cap',0)
    emit(0xe3110001)                    # tst r1,#1
    emit(0x128aa001)                    # addne r10,r10,#1
    emit(0xe1a010a1)                    # mov r1,r1,lsr #1
    b('count')
    mark('cap')
    adr('caps')                         # add r1,pc,#caps delta
    emit(0xe7d1a00a)                    # ldrb r10,[r1,r10]
    emit(0xe150000a)                    # cmp r0,r10
    emit(0x23a02000)                    # movcs r2,#0
    emit(0x25872000)                    # strcs r2,[r7]
    emit(0x228cf000|imm12(CAP_EXIT_DELTA)) # addcs pc,r12,#cap exit
    emit(0xe92d1001)                    # push {r0,r12}; keep stack aligned
    emit(0xe1d400bc)                    # ldrh r0,[r4,#0xc] (species)
    emit(0xe5d41153)                    # ldrb r1,[r4,#0x153] (form)
    bl(GROWTH_CONTEXT)
    emit(0xe1a0000a)                    # mov r0,r10
    bl(GROWTH_THRESHOLD)
    emit(0xe5941008)                    # ldr r1,[r4,#8]
    emit(0xe0500001)                    # subs r0,r0,r1
    emit(0x93a00000)                    # movls r0,#0
    emit(0xe5972000)                    # ldr r2,[r7]
    emit(0xe1520000)                    # cmp r2,r0
    emit(0x81a02000)                    # movhi r2,r0
    emit(0xe5872000)                    # str r2,[r7] (discard excess)
    emit(0xe8bd1001)                    # pop {r0,r12}
    emit(0xe3520000)                    # cmp r2,#0
    emit(0x028cf000|imm12(CAP_EXIT_DELTA)) # addeq pc,r12,#cap exit
    emit(0xe28cf004)                    # add pc,r12,#4
    mark('badge_ptr')
    emit(BADGES)
    mark('caps')
    data=bytes(CAPS)+bytes((-len(CAPS))%4)
    for (i,kind,label,cond) in pending:
        addr=base+4*i
        target=labels[label]
        delta=target-addr-8
        if kind=='b':out[i]=branch(addr,target,cond=cond)
        elif kind=='ldr':
            if not 0<=delta<4096:raise ValueError('literal reach')
            out[i]=0xe59f1000|delta
        else:out[i]=0xe28f1000|imm12(delta)
    return words(*out)+data


def ensure_no_hook_relocations(module):
    """Check known CRO patch tables independently of the exact fingerprint."""
    table,n=struct.unpack_from('<II',module,0xc8)
    if not 0<n<=16 or table<0x138 or table+n*12>len(module):
        raise ValueError('CRO segment table not recognized')
    segments=[struct.unpack_from('<III',module,table+12*i) for i in range(n)]
    for pos in (0xf8,0x128):
        off,count=struct.unpack_from('<II',module,pos)
        if count>len(module)//12 or (count and (off<0x138 or off+count*12>len(module))):
            raise ValueError('CRO relocation table not recognized')
        for i in range(count):
            entry=u32(module,off+i*12)
            if entry==0xffffffff:continue
            si,delta=entry&15,entry>>4
            if si>=n:raise ValueError('CRO relocation segment not recognized')
            loc=segments[si][0]+delta
            if loc<HOOK+12 and loc+4>HOOK and segments[si][2]==0:
                raise ValueError('CRO loader would modify the hook')


def cro_edits(module):
    import hashlib
    if hashlib.sha256(module).hexdigest()!=CRO_SHA:
        raise ValueError('DllBattle.cro fingerprint differs from diagnosed test seed')
    ensure_no_hook_relocations(module)
    # First instruction saves the relocated continuation in r12. The second
    # jumps through an absolute main-text address; no CRO base assumption.
    original=words(0xe3500064,0x2a000097,0xe5972000)
    new=words(0xe1a0c00f,0xe51ff004,STUB)
    return [Edit(HOOK,original,new)]


def verify_main_compatibility(code, layout):
    """Match the supported executable ABI without requiring the same seed.

    The exact diagnosed full hash is accepted. For a different full hash,
    every observed XP-path window must match at its original address, and
    every segment and the allocated image length must match the tested
    revision. No wildcard searches or guessed offsets are used.
    """
    if tuple(layout)!=MAIN_LAYOUT or len(code)!=MAIN_CODE_SIZE:
        raise ValueError('Hauptcode-Speicherlayout passt nicht zu Pokémon Y 1.0')
    if hashlib.sha256(code).hexdigest()==MAIN_SHA:
        return
    mismatches=[]
    for addr,n,expected,name in MAIN_SIGNATURES:
        offset=addr-MAIN_BASE
        if not 0<=offset<offset+n<=MAIN_LAYOUT[0][2] or hashlib.sha256(code[offset:offset+n]).hexdigest()!=expected:
            mismatches.append(f'{name} (0x{addr:08X})')
    if mismatches:
        raise ValueError('Hauptcode-EP-Signaturen abweichend: '+', '.join(mismatches))
    print('Level-Cap: kompatibler neuer Seed (EP-Code und Speicherlayout verifiziert).',flush=True)


def patch_main_code(code,segment_size,segment_pages,*,layout):
    offset=STUB-MAIN_BASE
    payload=cap_stub()
    if segment_size!=offset or segment_pages*4096!=0x43c000 or offset+len(payload)>segment_pages*4096:
        raise ValueError('main text padding does not match')
    verify_main_compatibility(code,layout)
    if any(code[offset:segment_pages*4096]):
        raise ValueError('main text padding is nonzero')
    return code[:offset]+payload+code[offset+len(payload):],offset+len(payload)


"""Original local experimental CXI builder (not a manager update).

Rebuilds just the generated NCCH's ExeFS with an uncompressed patched main
text, shifts the complete RomFS by a page-aligned delta, and modifies only the
validated battle-module hook. Never edits the source file, saves or lobbies.
The emulator, not a physical 3DS, is the intended test environment.
"""
import os
import shutil
import stat
import struct
from pathlib import Path
MAX_CODE = 32*1024*1024

def decode_blz(encoded):
    """Independently implement the documented backward LZSS format."""
    size = len(encoded)
    if size < 8:
        raise ValueError('BLZ: Header fehlt')
    extra = u32(encoded, size-4)
    if extra == 0:
        return encoded
    packed = u32(encoded, size-8)
    header = packed >> 24
    compressed = packed & 0xFFFFFF
    if not 8 <= header <= 11 or not header <= compressed <= size or size + extra > MAX_CODE:
        raise ValueError('BLZ: Ungueltige Groessen')
    prefix = size - compressed
    src = size - header
    dst = size + extra
    out = bytearray(dst)
    out[:prefix] = encoded[:prefix]

    def take():
        nonlocal src
        if src <= prefix:
            raise ValueError('BLZ: Lesebereich ueberschritten')
        src -= 1
        return encoded[src]

    while dst > prefix:
        flags = take()
        for bit in range(7, -1, -1):
            if dst <= prefix:
                break
            if flags & (1 << bit):
                word = (take() << 8) | take()
                length, distance = (word >> 12)+3, (word & 0xFFF)+3
                if length > dst-prefix:
                    raise ValueError('BLZ: Kopierlaenge ungueltig')
                for _ in range(length):
                    dst -= 1
                    pos = dst+distance
                    if pos >= len(out):
                        raise ValueError('BLZ: Rueckverweis ungueltig')
                    out[dst] = out[pos]
            else:
                dst -= 1
                out[dst] = take()
    return bytes(out)


def set_u32(buf,off,value):
    struct.pack_into('<I',buf,off,value)


def prepare_exefs(f,t):
    header=bytearray(read_at(f,0,MEDIA))
    exheader=bytearray(read_at(f,MEDIA,0x400))
    old_size=os.fstat(f.fileno()).st_size
    if u32(header,0x180)!=0x400:
        raise ValueError(f'unsupported NCCH exheader size: {u32(header,0x180):#x}')
    # UPR-ZX saveAsNCCH rebuilds ExeFS and RomFS offsets/sizes, but
    # copies the old NCCH content-size field at 0x104 unchanged.
    # The validated RomFS end is the logical NCCH end, not the stale
    # field. Preserve any physical file tail outside the content.
    if not 0<t.end<=old_size or t.end%MEDIA:
        raise ValueError(f'invalid actual NCCH bounds: end={t.end}, file={old_size}')
    if u32(header,0x104)*MEDIA!=t.end:
        print(f'Randomizer-Header: korrigiere alte NCCH-Groesse ({u32(header,0x104)*MEDIA} -> {t.end} Bytes vor Patch)',flush=True)
    if digest(exheader)!=header[0x160:0x180]:
        raise ValueError('original exheader checksum mismatch')
    eo,es,hs=[u32(header,o)*MEDIA for o in (0x1a0,0x1a4,0x1a8)]
    if not 0xa00<=eo<eo+es<=t.romfs or not MEDIA<=hs<=es<=MAX_CODE:
        raise ValueError('invalid ExeFS range')
    for p in (0x190,0x198):
        off,n=u32(header,p)*MEDIA,u32(header,p+4)*MEDIA
        if n and (off<0xa00 or off+n>eo):
            raise ValueError('unsupported plain/logo layout')
    old=read_at(f,eo,es)
    if digest(old[:hs])!=header[0x1c0:0x1e0]:
        raise ValueError('original ExeFS superblock checksum mismatch')
    eh=bytearray(old[:MEDIA])
    entries=[]
    for i in range(10):
        name=bytes(eh[16*i:16*i+8]).split(b'\0',1)[0]
        if not name:continue
        pos,n=struct.unpack_from('<II',eh,16*i+8)
        if pos+n+MEDIA>es or not n or pos%MEDIA:
            raise ValueError('invalid ExeFS entry')
        data=old[MEDIA+pos:MEDIA+pos+n]
        hp=0x1e0-32*i
        if digest(data)!=eh[hp:hp+32]:
            raise ValueError('original ExeFS file checksum mismatch')
        entries.append((pos,n,i,name))
    entries.sort()
    if not entries or entries[0][0]!=0 or entries[0][3]!=b'.code':
        raise ValueError('unsupported .code layout')
    if len({v[3] for v in entries})!=len(entries):
        raise ValueError('duplicate ExeFS entries')
    for a,b in zip(entries,entries[1:]):
        if a[0]+a[1]>b[0]:raise ValueError('overlapping ExeFS entries')
    _,n,idx,_=entries[0]
    compressed=bool(exheader[0xd]&1)
    if not compressed:raise ValueError('expected compressed diagnosed build')
    code=decode_blz(old[MEDIA:MEDIA+n])
    addr,pages,size=struct.unpack_from('<III',exheader,0x10)
    if addr!=0x100000:raise ValueError('main text address mismatch')
    layout=tuple(struct.unpack_from('<III',exheader,p) for p in (0x10,0x20,0x30))
    new_code,new_text_size=patch_main_code(code,size,pages,layout=layout)
    if len(code)!=len(new_code):raise ValueError('main code segment layout changed')
    start_next=entries[1][0] if len(entries)>1 else es-MEDIA
    delta=align(max(0,len(new_code)-start_next),0x1000)
    # Preserve all non-code data and move the entries together.
    new_eh=eh
    set_u32(new_eh,idx*16+12,len(new_code))
    hp=0x1e0-32*idx
    new_eh[hp:hp+32]=digest(new_code)
    for pos,n,i,name in entries[1:]:
        set_u32(new_eh,i*16+8,pos+delta)
    new_exefs=bytes(new_eh)+new_code+bytes(start_next+delta-len(new_code))+old[MEDIA+start_next:]
    if len(new_exefs)!=es+delta:
        raise ValueError('rebuilt ExeFS size mismatch')
    exheader[0xd]&=~1
    set_u32(exheader,0x18,new_text_size)
    header[0x160:0x180]=digest(exheader)
    header[0x1c0:0x1e0]=digest(new_exefs[:hs])
    set_u32(header,0x104,(t.end+delta)//MEDIA)
    set_u32(header,0x1a4,(es+delta)//MEDIA)
    set_u32(header,0x1b0,(t.romfs+delta)//MEDIA)
    return bytes(header),bytes(exheader),eo,es,new_exefs,delta,new_code


def verify_new_exefs(f,eo,exheader_expected,code_expected):
    h=read_at(f,0,MEDIA)
    ex=read_at(f,MEDIA,0x400)
    if ex!=exheader_expected or digest(ex)!=h[0x160:0x180] or ex[0xd]&1:
        raise ValueError('new exheader verification failed')
    es,hs=(u32(h,o)*MEDIA for o in (0x1a4,0x1a8))
    data=read_at(f,eo,es)
    if digest(data[:hs])!=h[0x1c0:0x1e0]:
        raise ValueError('new ExeFS superblock verification failed')
    for i in range(10):
        name=data[i*16:i*16+8].split(b'\0',1)[0]
        if not name:continue
        pos,n=struct.unpack_from('<II',data,i*16+8)
        chunk=data[MEDIA+pos:MEDIA+pos+n]
        hp=0x1e0-32*i
        if len(chunk)!=n or digest(chunk)!=data[hp:hp+32]:
            raise ValueError('new ExeFS file verification failed')
        if name==b'.code' and chunk!=code_expected:
            raise ValueError('new code verification failed')


def build_experimental_copy(source,destination):
    source,destination=Path(source),Path(destination)
    if source.is_symlink() or destination.exists() or destination.is_symlink() or source.resolve()==destination.resolve():
        raise ValueError('use a separate, new test file')
    if not stat.S_ISREG(source.stat().st_mode):
        raise ValueError('source is not a regular file')
    created=False
    try:
        with source.open('rb') as f:
            old_tree=tree_layout(f)
            cro_pos,cro_len=locate_root_cro(f,old_tree,'DllBattle.cro')
            cro=read_at(f,cro_pos,cro_len)
            edits=cro_edits(cro)
            patched=apply_edits(cro,edits)
            blocks3=changed_blocks(cro_pos+0x20,32,old_tree.level3,old_tree.block3)
            for e in edits:
                blocks3 |= changed_blocks(cro_pos+e.offset,len(e.expected),old_tree.level3,old_tree.block3)
            patch_hash_chain(f,old_tree,blocks3,verify_only=True)
            head,ex,eo,es,new_exefs,delta,new_code=prepare_exefs(f,old_tree)
            prefix=bytearray(read_at(f,0,eo))
            prefix[:MEDIA]=head
            prefix[MEDIA:MEDIA+0x400]=ex
            expected_size=os.fstat(f.fileno()).st_size+delta
            if shutil.disk_usage(destination.parent).free < expected_size+16*1024*1024:
                raise ValueError('not enough free disk space for separate copy')
            print('Kopiere ROM und baue ExeFS neu ...',flush=True)
            with destination.open('xb') as out:
                created=True
                out.write(prefix)
                out.write(new_exefs)
                f.seek(eo+es)
                shutil.copyfileobj(f,out,4*1024*1024)
        print('Pruefe und patche Kampfmodul ...',flush=True)
        with destination.open('r+b') as out:
            if os.fstat(out.fileno()).st_size!=expected_size:
                raise ValueError('new container size mismatch')
            t=tree_layout(out)
            if t.romfs!=old_tree.romfs+delta or t.level3!=old_tree.level3+delta or t.end!=old_tree.end+delta or u32(read_at(out,0,MEDIA),0x104)*MEDIA!=t.end:
                raise ValueError('shifted RomFS layout mismatch')
            pos,n=locate_root_cro(out,t,'DllBattle.cro')
            if pos!=cro_pos+delta or n!=cro_len or read_at(out,pos,n)!=cro:
                raise ValueError('shifted CRO mismatch')
            patch_hash_chain(out,t,blocks3,verify_only=True)
            for e in edits:write_at(out,pos+e.offset,e.replacement)
            write_at(out,pos+0x20,patched[0x20:0x40])
            patch_hash_chain(out,t,blocks3)
            out.flush()
            os.fsync(out.fileno())
            if read_at(out,pos,n)!=patched:
                raise ValueError('new CRO verification failed')
            patch_hash_chain(out,t,blocks3,verify_only=True)
            verify_new_exefs(out,eo,ex,new_code)
        return destination
    except BaseException:
        if created:destination.unlink(missing_ok=True)
        raise
