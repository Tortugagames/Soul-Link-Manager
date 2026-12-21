"""Experimental, original ARMv6 A32 battle XP grant limiter for the observed Y build.

Only a locally owned, exactly fingerprinted seed may be patched with this
research hook. Nothing runs in the manager. Badge address is an experimental
candidate, not independently verified across restarts. Eight badges currently
select cap 65; post-E4/Champion, Rare Candies and daycare are not implemented.
"""
import struct
from romfs_patch import Edit, u32

MAIN_BASE = 0x00100000
STUB = 0x0053BEDC
BADGES = 0x08C6A6A0
GROWTH_CONTEXT = 0x00167DB0
GROWTH_THRESHOLD = 0x00167F98
HOOK = 0x726B8
CAP_EXIT_DELTA = 0x260
MAIN_SHA = 'e55db1272a5a717518af86d85c2ea63a694ce1a0ab7bae55939321813b291e88'
CRO_SHA = '9c07a3342dfba4adfc3569271d65fe9fad88f1e271d5ba650179377e60d0a5a1'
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


def patch_main_code(code,segment_size,segment_pages):
    import hashlib
    if hashlib.sha256(code).hexdigest()!=MAIN_SHA:
        raise ValueError('main code fingerprint differs from diagnosed test seed')
    offset=STUB-MAIN_BASE
    payload=cap_stub()
    if segment_size!=offset or segment_pages*4096!=0x43c000 or offset+len(payload)>segment_pages*4096:
        raise ValueError('main text padding does not match')
    if any(code[offset:segment_pages*4096]):
        raise ValueError('main text padding is nonzero')
    return code[:offset]+payload+code[offset+len(payload):],offset+len(payload)
