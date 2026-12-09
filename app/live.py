"""Read-only XY tracker. No enemy reads, cheats, memory writes or game inputs.
RPC packet format: Azahar src/core/rpc/packet.h and rpc_server.cpp.
XY party addresses/stride: Citra-Tracker-v2 (kcblack42), getaddresses/read_party.
PK6 layout: PKHeX PK6, PokeCrypto, SaveBlockAccessor6XY.
"""
import struct, socket, secrets, hashlib, pathlib, time, urllib.request
import startsave, engine

PARTY=0x8CE1CE8
STRIDE=484
TITLE=engine.TITLE
# The 24 block orders used by Gen 6, indexed by the encryption constant.
# Decryption order (not lexicographic permutations): each entry maps a clear
# block index to its stored index. See PKHeX PokeCrypto.BlockPosition.
ORDERS=tuple(tuple(map(int,x)) for x in (
    '0123 0132 0213 0312 0231 0321 1023 1032 '
    '2013 3012 2031 3021 1203 1302 2103 3102 '
    '2301 3201 1230 1320 2130 3120 2310 3210').split())

def u16(b,p): return struct.unpack_from('<H',b,p)[0]
def u32(b,p): return struct.unpack_from('<I',b,p)[0]
def crypt(b,seed):
    out=bytearray(b)
    for i in range(0,len(b),2):
        seed=(seed*0x41C64E6D+0x6073)&0xffffffff
        struct.pack_into('<H',out,i,u16(out,i)^(seed>>16))
    return out

def decode(raw, *, party=False, separated=False):
    if len(raw)<232 or not any(raw[:232]): return None
    ec=u32(raw,0)
    if u16(raw,4)!=0: raise ValueError('PK6 sanity')
    # Decrypt then unshuffle using the stored block order. The checksum is invariant under shuffle.
    body=crypt(raw[8:232],ec)
    if sum(struct.unpack('<112H',body))&0xffff!=u16(raw,6): raise ValueError('PK6 checksum')
    order=ORDERS[((ec>>13)&31)%24]
    b=raw[:8]+b''.join(body[j*56:(j+1)*56] for j in order)
    species=u16(b,8)
    if not species:return None
    if species>721 or b[0xdf] not in (24,25): raise ValueError('PK6 species/version')
    if u32(b,0x74)&0x40000000: return None # eggs not caught Pokemon
    name=b[0x40:0x5a].decode('utf-16-le',errors='replace').split('\0')[0].strip()
    if not name or any(ord(c)<32 for c in name): raise ValueError('PK6 nickname')
    # Identity remains unchanged on evolution and team/box moves. Not exported as raw game values.
    ident=hashlib.sha256(struct.pack('<III',ec,u32(b,0xc),u32(b,0x18))).hexdigest()[:24]
    location=u16(b,0xda)
    # Shiny status is visible in-game; keep only the boolean.
    shiny=(u16(b,0xc)^u16(b,0xe)^u16(b,0x18)^u16(b,0x1a))<16
    origin=encounter_origin(location,b[0xdd]&127,b[0xdc],b[0xcd],u16(b,0xd8))
    mon={'origin':origin,'id':ident,'species':species,'name':name[:32],'location':location,'party':party,'shiny':shiny,'level':None,'hp':None,'maxhp':None}
    if party:
        if separated:
            # Tracker layout: the encrypted stats tail begins at PK6 +0xE8.
            tail=crypt(raw[232:],ec)
            # Older tracker layout uses a fresh stream for its 22 byte stats.
            level=tail[4]; hp=u16(tail,8); maximum=u16(tail,10)
        else:
            tail=crypt(raw[232:260],ec); level=tail[4]; hp=u16(tail,8); maximum=u16(tail,10)
        if not 1<=level<=100 or not 1<=maximum<=999 or hp>maximum: raise ValueError('PK6 party stats')
        mon.update(level=level,hp=hp,maxhp=maximum)
    return mon

def save_snapshot(data):
    if len(data)!=startsave.SIZE or data[0x14004]!=25 or u32(data,startsave.FOOTER+16)!=0x42454546:raise ValueError('Kein Pokémon-Y-Spielstand')
    for i,pos,n,meta in startsave.blocks():
        if struct.unpack_from('<IHH',data,meta)!=(n,i,startsave.crc(data[pos:pos+n])):raise ValueError('Spielstand wird geschrieben oder ist ungültig')
    count=data[startsave.PARTY_COUNT]
    if count>6:raise ValueError('Teamgröße ungültig')
    mons=[]
    for i in range(count):
        pos=0x14200+i*260; m=decode(data[pos:pos+260],party=True)
        if m:mons.append(m)
    for i in range(31*30):
        pos=0x22600+i*232; m=decode(data[pos:pos+232])
        if m:mons.append(m)
    if len({m['id'] for m in mons})!=len(mons):raise ValueError('Doppelte Pokémon-Identität')
    candies=sum(u16(data,p+2) for p in range(startsave.MED_START,startsave.MED_END,4) if u16(data,p)==50)
    return {'source':'save','mons':mons,'badges':data[0x420c].bit_count(),'candies':candies,'playtime':u16(data,0x1800)*3600+data[0x1802]*60+data[0x1803]}

# XY location IDs from the in-game location table (PKHeX text_xy_00000_de).
LOCATIONS={6:'Escissia',8:'Route 1',9:'Route 1',10:'Aquarellia',12:'Route 2',13:'Route 2',14:'Nouvaria-Wald',16:'Route 3',17:'Route 3',18:'Nouvaria City',20:'Route 4',21:'Route 4',22:'Illumina City',24:'Prismaturm',26:'Labor von Flordelis',28:'Route 5',29:'Route 5',30:'Vanitéa',32:'Château Tristesse',34:'Route 6',35:'Route 6',36:'Magnum-Opus-Palast',38:'Route 7',39:'Route 7',40:'Relievera City',42:'Route 8',43:'Route 8',44:'Petrophia',46:'Route 9',47:'Route 9',48:'Kampfschloss',50:'Route 10',51:'Route 10',52:'Cromlexia',54:'Route 11',55:'Route 11',56:'Spiegelhöhle',58:'Yantara City',60:'Turm der Erkenntnis',62:'Route 12',63:'Route 12',64:'Tempera City',66:'Route 13',67:'Route 13',68:'Route 14',69:'Route 14',70:'Romantia City',72:'Pokéball-Fabrik',74:'Route 15',75:'Route 15',76:'Frescora',78:'Route 16',79:'Route 16',82:'Frosthöhle',84:'Route 17',85:'Route 17',86:'Fluxia City',88:'Route 18',89:'Route 18',90:'Mosaia',92:'Route 19',93:'Route 19',94:'Fractalia City',96:'Route 20',97:'Route 20',98:'Pokémon-Dorf',100:'Route 21',101:'Route 21',102:'Route 22',103:'Route 22',104:'Siegesstraße',106:'Pokémon Liga',108:'Batika City',110:'Kampfhaus',112:'Azurbucht',132:'Leuchthöhle',134:'Geolinkhöhle',135:'Geolinkhöhle',136:'Kalos-Kraftwerk',138:'Flare-Geheimbasis',140:'Omega-Höhle',142:'Hotelruine',144:'Kammer der Leere',146:'Meerestitanenhöhle',148:'Kontaktsafari'}

def area_name(location):return LOCATIONS.get(location)

# XY static gift signatures (location, original encounter level), independent of species.
# Reference: PKHeX Encounters6XY and original trainer memory strings 1 and 3.
GIFT_SIGNATURES={(10,5):'Starter',(22,10):'Geschenk · Illumina City',(44,20):'Geschenk · Petrophia',(60,32):'Geschenk · Turm der Erkenntnis',(62,30):'Geschenk · Route 12',(63,30):'Geschenk · Route 12'}
GIFT_AREAS=tuple(dict.fromkeys(GIFT_SIGNATURES.values()))

def encounter_origin(location,level,ball,memory,egg_location=0):
    if egg_location or not area_name(location):return 'unknown'
    # Memory 1 explicitly describes catching in a ball; 3 only describes meeting.
    candidate=GIFT_SIGNATURES.get((location,level))
    if candidate=='Starter' and ball==4:return 'starter'
    if memory==1:return 'wild'
    if candidate and ball==4 and (memory==3 or candidate=='Starter'):
        return 'starter' if candidate=='Starter' else 'gift'
    if candidate or memory in (2,3,4) or not ball:return 'unknown'
    # Nonstandard/overwritten memories alone are not sufficient to classify a Poké Ball gift.
    # A nonstandard ball is evidence of a catch outside the known fixed-ball gifts.
    return 'wild' if ball!=4 else 'unknown'

def pair_area(mon):
    origin=mon.get('origin','unknown'); area=area_name(mon.get('location'))
    if origin=='wild':return area
    if origin=='starter' and area=='Aquarellia':return 'Starter'
    if origin=='gift' and area:return 'Geschenk · '+area
    return None

class RPC:
    def __init__(self,timeout=.25):
        self.sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);self.sock.settimeout(timeout);self.sock.connect(('127.0.0.1',45987));self.version=2
    def close(self):self.sock.close()
    def call(self,kind,payload):
        if kind not in (1,3,4):raise ValueError('Nur Lesezugriff')
        ident=secrets.randbits(32);self.sock.send(struct.pack('<IIII',self.version,ident,kind,len(payload))+payload)
        reply=self.sock.recv(32784)
        if len(reply)<16:raise ValueError('RPC header')
        v,i,k,n=struct.unpack_from('<IIII',reply)
        if (v,i,k,n)!=(self.version,ident,kind,len(reply)-16):raise ValueError('RPC reply')
        return reply[16:]
    def select_y(self):
        b=self.call(3,struct.pack('<II',0,128));count=u32(b,0)
        if len(b)!=4+count*20:raise ValueError('RPC process list')
        ids=[u32(b,4+i*20) for i in range(count) if struct.unpack_from('<Q',b,8+i*20)[0]==TITLE]
        if len(ids)!=1:raise ValueError('Pokémon Y nicht eindeutig aktiv')
        # Select a process in the RPC server; does not write game memory.
        self.call(4,struct.pack('<II',1,ids[0]))
    def read(self,addr,n):
        if not any((addr,n) in ((PARTY+i*STRIDE,232),(PARTY+i*STRIDE+344,22)) for i in range(6)):raise ValueError('Adresse nicht erlaubt')
        b=self.call(1,struct.pack('<II',addr,n))
        if len(b)!=n:raise ValueError('RPC read')
        return b

def live_party(rpc,selected=False):
    if not selected:rpc.select_y()
    mons=[]
    for i in range(6):
        addr=PARTY+i*STRIDE
        slot=rpc.read(addr,232)
        if not any(slot):continue
        # Read only exact party data and stats, not gaps or opponents.
        mon=decode(slot+rpc.read(addr+344,22),party=True,separated=True)
        if mon:mons.append(mon)
    if not mons or len({m['id'] for m in mons})!=len(mons):raise ValueError('Team nicht eindeutig erkannt')
    return mons

def game_running():
    """Independent read-only title probe, even without a configured save path."""
    rpc=None
    try:
        rpc=RPC();rpc.select_y();return True
    except (OSError,ValueError,struct.error):return False
    finally:
        if rpc:rpc.close()

class Reader:
    def __init__(self):self.stamp=None;self.saved=None;self.was_live=False
    def read(self,cfg):
        changed=False; save_error=None
        try:
            parent=engine.save_parent(cfg.get('saveParent','')); path=parent/engine.TITLE_FOLDER/'data'/'00000001'/'main'
            if path.is_file():
                st=path.stat(); stamp=(str(path),st.st_mtime_ns,st.st_size)
                if stamp!=self.stamp:
                    candidate=save_snapshot(path.read_bytes())
                    if path.stat().st_mtime_ns!=st.st_mtime_ns:raise ValueError('Spielstand wird geschrieben')
                    self.saved=candidate;self.stamp=stamp;changed=True
            else:self.stamp=None;self.saved=None
        except (OSError,ValueError,struct.error) as e:save_error=str(e)
        rpc=None;active=False
        try:
            rpc=RPC();rpc.select_y();active=True;party=live_party(rpc,selected=True)
            ids={m['id'] for m in party}; boxes=[m for m in (self.saved or {}).get('mons',[]) if not m['party'] and m['id'] not in ids]
            self.was_live=True
            return {**(self.saved or {}),'source':'live','mons':party+boxes,'active':True}
        except (OSError,ValueError,struct.error) as e:
            # A saved file alone is not evidence that the game is running.
            if not active:
                self.was_live=False;self.stamp=None;self.saved=None
                return {'source':'waiting','mons':[],'active':False,'detail':'Spiel nicht gestartet / RPC nicht erreichbar'}
            if self.was_live and not changed:return {'source':'waiting','mons':[],'active':True,'detail':'Team noch nicht eindeutig erkannt.'}
            if save_error:return {'source':'waiting','mons':[],'active':True,'detail':save_error}
            if changed:self.was_live=False
            return {**self.saved,'active':True} if self.saved else {'source':'waiting','mons':[],'active':True,'detail':'Pokémon Y gestartet · warte auf Team.'}
        finally:
            if rpc:rpc.close()

def sprite(species):
    if type(species)!=int or not 1<=species<=721:raise ValueError('Pokémon-ID')
    url=f'https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/{species}.png'
    req=urllib.request.Request(url,headers={'User-Agent':'SoulLinkManager'})
    with urllib.request.urlopen(req,timeout=4) as r:
        data=r.read(128*1024)
    if not data.startswith(b'\x89PNG\r\n\x1a\n'):raise ValueError('Sprite ungültig')
    return data
