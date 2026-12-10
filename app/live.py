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
        mon.update(level=level,hp=hp,maxhp=maximum,held_item=u16(b,0x0a))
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

def _sprite_download(path):
    # Same scoped native Windows verification as the GitHub updater. No new
    # dependency, and never bypass certificate/hostname verification.
    from updater import download_context
    url='https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/'+path
    req=urllib.request.Request(url,headers={'User-Agent':'SoulLinkManager'})
    with urllib.request.urlopen(req,timeout=4,context=download_context()) as r:
        data=r.read(128*1024)
    if not data.startswith(b'\x89PNG\r\n\x1a\n'):raise ValueError('Sprite ungültig')
    return data


def sprite(species):
    if type(species)!=int or not 1<=species<=721:raise ValueError('Pokémon-ID')
    return _sprite_download(f'pokemon/{species}.png')


def item_info(item):
    if type(item)!=int or not 0<=item<=65535:return 'Item unbekannt',None
    if item==0:return 'Kein Item',None
    return ITEMS.get(item,(f'Item #{item}',None))


def item_sprite(item):
    _,slug=item_info(item)
    if not slug:raise ValueError('Item-Sprite nicht verfügbar')
    return _sprite_download(f'items/{slug}.png')

# Generation-6 game index -> German name, PokéAPI sprite identifier.
# Source: PokéAPI CSV item_game_indices, items and item_names at 5787c890a4d0650e4c624bf1d17e5e7286b4500c.
# https://github.com/PokeAPI/pokeapi/tree/5787c890a4d0650e4c624bf1d17e5e7286b4500c/data/v2/csv
# Copyright (c) © 2013–2023 Paul Hallett and PokéAPI contributors (https://github.com/PokeAPI/pokeapi#contributing). Pokémon and Pokémon character names are trademarks of Nintendo.
# 
# All rights reserved.
# 
# Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met:
# 
# * Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.
# 
# * Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution.
# 
# * Neither the name of PokéAPI nor the names of its contributors may be used to endorse or promote products derived from this software without specific prior written permission.
# 
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
ITEMS = {
    1: ("Meisterball", "master-ball"),
    2: ("Hyperball", "ultra-ball"),
    3: ("Superball", "great-ball"),
    4: ("Pokéball", "poke-ball"),
    5: ("Safariball", "safari-ball"),
    6: ("Netzball", "net-ball"),
    7: ("Tauchball", "dive-ball"),
    8: ("Nestball", "nest-ball"),
    9: ("Wiederball", "repeat-ball"),
    10: ("Timerball", "timer-ball"),
    11: ("Luxusball", "luxury-ball"),
    12: ("Premierball", "premier-ball"),
    13: ("Finsterball", "dusk-ball"),
    14: ("Heilball", "heal-ball"),
    15: ("Flottball", "quick-ball"),
    16: ("Jubelball", "cherish-ball"),
    17: ("Trank", "potion"),
    18: ("Gegengift", "antidote"),
    19: ("Feuerheiler", "burn-heal"),
    20: ("Eisheiler", "ice-heal"),
    21: ("Aufwecker", "awakening"),
    22: ("Para-Heiler", "paralyze-heal"),
    23: ("Top-Genesung", "full-restore"),
    24: ("Top-Trank", "max-potion"),
    25: ("Hypertrank", "hyper-potion"),
    26: ("Supertrank", "super-potion"),
    27: ("Hyperheiler", "full-heal"),
    28: ("Beleber", "revive"),
    29: ("Top-Beleber", "max-revive"),
    30: ("Tafelwasser", "fresh-water"),
    31: ("Sprudel", "soda-pop"),
    32: ("Limonade", "lemonade"),
    33: ("Kuhmuh-Milch", "moomoo-milk"),
    34: ("Energiestaub", "energy-powder"),
    35: ("Kraftwurzel", "energy-root"),
    36: ("Heilpuder", "heal-powder"),
    37: ("Vitalkraut", "revival-herb"),
    38: ("Äther", "ether"),
    39: ("Top-Äther", "max-ether"),
    40: ("Elixier", "elixir"),
    41: ("Top-Elixier", "max-elixir"),
    42: ("Lavakeks", "lava-cookie"),
    43: ("Beerensaft", "berry-juice"),
    44: ("Zauberasche", "sacred-ash"),
    45: ("KP-Plus", "hp-up"),
    46: ("Protein", "protein"),
    47: ("Eisen", "iron"),
    48: ("Carbon", "carbos"),
    49: ("Kalzium", "calcium"),
    50: ("Sonderbonbon", "rare-candy"),
    51: ("AP-Plus", "pp-up"),
    52: ("Zink", "zinc"),
    53: ("AP-Top", "pp-max"),
    54: ("Spezialität", "old-gateau"),
    55: ("Megablock", "guard-spec"),
    56: ("X-Volltreffer", "dire-hit"),
    57: ("X-Angriff", "x-attack"),
    58: ("X-Verteidigung", "x-defense"),
    59: ("X-Initiative", "x-speed"),
    60: ("X-Genauigkeit", "x-accuracy"),
    61: ("X-Sp.-Ang.", "x-sp-atk"),
    62: ("X-Sp.-Vert.", "x-sp-def"),
    63: ("Poképuppe", "poke-doll"),
    64: ("Eneco-Rute", "fluffy-tail"),
    65: ("Blaue Flöte", "blue-flute"),
    66: ("Gelbe Flöte", "yellow-flute"),
    67: ("Rote Flöte", "red-flute"),
    68: ("Schwarze Flöte", "black-flute"),
    69: ("Weiße Flöte", "white-flute"),
    70: ("Küstensalz", "shoal-salt"),
    71: ("Küstenschale", "shoal-shell"),
    72: ("Purpurstück", "red-shard"),
    73: ("Indigostück", "blue-shard"),
    74: ("Gelbstück", "yellow-shard"),
    75: ("Grünstück", "green-shard"),
    76: ("Superschutz", "super-repel"),
    77: ("Top-Schutz", "max-repel"),
    78: ("Fluchtseil", "escape-rope"),
    79: ("Schutz", "repel"),
    80: ("Sonnenstein", "sun-stone"),
    81: ("Mondstein", "moon-stone"),
    82: ("Feuerstein", "fire-stone"),
    83: ("Donnerstein", "thunder-stone"),
    84: ("Wasserstein", "water-stone"),
    85: ("Blattstein", "leaf-stone"),
    86: ("Minipilz", "tiny-mushroom"),
    87: ("Riesenpilz", "big-mushroom"),
    88: ("Perle", "pearl"),
    89: ("Riesenperle", "big-pearl"),
    90: ("Sternenstaub", "stardust"),
    91: ("Sternenstück", "star-piece"),
    92: ("Nugget", "nugget"),
    93: ("Herzschuppe", "heart-scale"),
    94: ("Honig", "honey"),
    95: ("Wachsmulch", "growth-mulch"),
    96: ("Feuchtmulch", "damp-mulch"),
    97: ("Stabilmulch", "stable-mulch"),
    98: ("Neumulch", "gooey-mulch"),
    99: ("Wurzelfossil", "root-fossil"),
    100: ("Klauenfossil", "claw-fossil"),
    101: ("Helixfossil", "helix-fossil"),
    102: ("Domfossil", "dome-fossil"),
    103: ("Altbernstein", "old-amber"),
    104: ("Panzerfossil", "armor-fossil"),
    105: ("Kopffossil", "skull-fossil"),
    106: ("Steinknochen", "rare-bone"),
    107: ("Leuchtstein", "shiny-stone"),
    108: ("Finsterstein", "dusk-stone"),
    109: ("Funkelstein", "dawn-stone"),
    110: ("Ovaler Stein", "oval-stone"),
    111: ("Spiritkern", "odd-keystone"),
    112: ("Platinum-Orb", "griseous-orb"),
    116: ("Aquamodul", "douse-drive"),
    117: ("Blitzmodul", "shock-drive"),
    118: ("Flammenmodul", "burn-drive"),
    119: ("Gefriermodul", "chill-drive"),
    134: ("Herzkonfekt", "sweet-heart"),
    135: ("Adamant-Orb", "adamant-orb"),
    136: ("Weiß-Orb", "lustrous-orb"),
    137: ("Grußbrief", "greet-mail"),
    138: ("Faiblebrief", "favored-mail"),
    139: ("Einladebrief", "rsvp-mail"),
    140: ("Dankesbrief", "thanks-mail"),
    141: ("Fragebrief", "inquiry-mail"),
    142: ("Insiderbrief", "like-mail"),
    143: ("Rückbrief", "reply-mail"),
    144: ("Brückbrief H", "bridge-mail-s"),
    145: ("Brückbrief M", "bridge-mail-d"),
    146: ("Brückbrief Z", "bridge-mail-t"),
    147: ("Brückbrief D", "bridge-mail-v"),
    148: ("Brückbrief W", "bridge-mail-m"),
    149: ("Amrenabeere", "cheri-berry"),
    150: ("Maronbeere", "chesto-berry"),
    151: ("Pirsifbeere", "pecha-berry"),
    152: ("Fragiabeere", "rawst-berry"),
    153: ("Wilbirbeere", "aspear-berry"),
    154: ("Jonagobeere", "leppa-berry"),
    155: ("Sinelbeere", "oran-berry"),
    156: ("Persimbeere", "persim-berry"),
    157: ("Prunusbeere", "lum-berry"),
    158: ("Tsitrubeere", "sitrus-berry"),
    159: ("Giefebeere", "figy-berry"),
    160: ("Wikibeere", "wiki-berry"),
    161: ("Magobeere", "mago-berry"),
    162: ("Gauvebeere", "aguav-berry"),
    163: ("Yapabeere", "iapapa-berry"),
    164: ("Himmihbeere", "razz-berry"),
    165: ("Morbbeere", "bluk-berry"),
    166: ("Nanabbeere", "nanab-berry"),
    167: ("Nirbebeere", "wepear-berry"),
    168: ("Sananabeere", "pinap-berry"),
    169: ("Granabeere", "pomeg-berry"),
    170: ("Setangbeere", "kelpsy-berry"),
    171: ("Qualotbeere", "qualot-berry"),
    172: ("Honmelbeere", "hondew-berry"),
    173: ("Labrusbeere", "grepa-berry"),
    174: ("Tamotbeere", "tamato-berry"),
    175: ("Saimbeere", "cornn-berry"),
    176: ("Magostbeere", "magost-berry"),
    177: ("Rabutabeere", "rabuta-berry"),
    178: ("Tronzibeere", "nomel-berry"),
    179: ("Kiwanbeere", "spelon-berry"),
    180: ("Pallmbeere", "pamtre-berry"),
    181: ("Wasmelbeere", "watmel-berry"),
    182: ("Durinbeere", "durin-berry"),
    183: ("Myrtilbeere", "belue-berry"),
    184: ("Koakobeere", "occa-berry"),
    185: ("Foepasbeere", "passho-berry"),
    186: ("Kerzalbeere", "wacan-berry"),
    187: ("Grindobeere", "rindo-berry"),
    188: ("Kiroyabeere", "yache-berry"),
    189: ("Rospelbeere", "chople-berry"),
    190: ("Grarzbeere", "kebia-berry"),
    191: ("Schukebeere", "shuca-berry"),
    192: ("Kobabeere", "coba-berry"),
    193: ("Pyapabeere", "payapa-berry"),
    194: ("Tanigabeere", "tanga-berry"),
    195: ("Chiaribeere", "charti-berry"),
    196: ("Zitarzbeere", "kasib-berry"),
    197: ("Terirobeere", "haban-berry"),
    198: ("Burleobeere", "colbur-berry"),
    199: ("Babiribeere", "babiri-berry"),
    200: ("Latchibeere", "chilan-berry"),
    201: ("Lydzibeere", "liechi-berry"),
    202: ("Linganbeere", "ganlon-berry"),
    203: ("Salkabeere", "salac-berry"),
    204: ("Tahaybeere", "petaya-berry"),
    205: ("Apikobeere", "apicot-berry"),
    206: ("Lansatbeere", "lansat-berry"),
    207: ("Krambobeere", "starf-berry"),
    208: ("Enigmabeere", "enigma-berry"),
    209: ("Wunfrubeere", "micle-berry"),
    210: ("Eipfelbeere", "custap-berry"),
    211: ("Jabocabeere", "jaboca-berry"),
    212: ("Roselbeere", "rowap-berry"),
    213: ("Blendpuder", "bright-powder"),
    214: ("Schlohkraut", "white-herb"),
    215: ("Machoschiene", "macho-brace"),
    216: ("EP-Teiler", "exp-share"),
    217: ("Flinkklaue", "quick-claw"),
    218: ("Sanftglocke", "soothe-bell"),
    219: ("Mentalkraut", "mental-herb"),
    220: ("Wahlband", "choice-band"),
    221: ("King-Stein", "kings-rock"),
    222: ("Silberstaub", "silver-powder"),
    223: ("Münzamulett", "amulet-coin"),
    224: ("Schutzsticker", "cleanse-tag"),
    225: ("Seelentau", "soul-dew"),
    226: ("Abysszahn", "deep-sea-tooth"),
    227: ("Abyssschuppe", "deep-sea-scale"),
    228: ("Rauchball", "smoke-ball"),
    229: ("Ewigstein", "everstone"),
    230: ("Fokusband", "focus-band"),
    231: ("Glücks-Ei", "lucky-egg"),
    232: ("Scope-Linse", "scope-lens"),
    233: ("Metallmantel", "metal-coat"),
    234: ("Überreste", "leftovers"),
    235: ("Drachenschuppe", "dragon-scale"),
    236: ("Kugelblitz", "light-ball"),
    237: ("Pudersand", "soft-sand"),
    238: ("Granitstein", "hard-stone"),
    239: ("Wundersaat", "miracle-seed"),
    240: ("Schattenbrille", "black-glasses"),
    241: ("Schwarzgurt", "black-belt"),
    242: ("Magnet", "magnet"),
    243: ("Zauberwasser", "mystic-water"),
    244: ("Spitzer Schnabel", "sharp-beak"),
    245: ("Giftstich", "poison-barb"),
    246: ("Ewiges Eis", "never-melt-ice"),
    247: ("Bannsticker", "spell-tag"),
    248: ("Krummlöffel", "twisted-spoon"),
    249: ("Holzkohle", "charcoal"),
    250: ("Drachenzahn", "dragon-fang"),
    251: ("Seidenschal", "silk-scarf"),
    252: ("Upgrade", "up-grade"),
    253: ("Muschelglocke", "shell-bell"),
    254: ("Seerauch", "sea-incense"),
    255: ("Laxrauch", "lax-incense"),
    256: ("Lucky Punch", "lucky-punch"),
    257: ("Metallstaub", "metal-powder"),
    258: ("Kampfknochen", "thick-club"),
    259: ("Lauchstange", "stick"),
    260: ("Roter Schal", "red-scarf"),
    261: ("Blauer Schal", "blue-scarf"),
    262: ("Rosa Schal", "pink-scarf"),
    263: ("Grüner Schal", "green-scarf"),
    264: ("Gelber Schal", "yellow-scarf"),
    265: ("Großlinse", "wide-lens"),
    266: ("Muskelband", "muscle-band"),
    267: ("Schlaubrille", "wise-glasses"),
    268: ("Expertengurt", "expert-belt"),
    269: ("Lichtlehm", "light-clay"),
    270: ("Leben-Orb", "life-orb"),
    271: ("Energiekraut", "power-herb"),
    272: ("Toxik-Orb", "toxic-orb"),
    273: ("Heiß-Orb", "flame-orb"),
    274: ("Flottstaub", "quick-powder"),
    275: ("Fokusgurt", "focus-sash"),
    276: ("Zoomlinse", "zoom-lens"),
    277: ("Metronom", "metronome"),
    278: ("Eisenkugel", "iron-ball"),
    279: ("Schwerschweif", "lagging-tail"),
    280: ("Fatumknoten", "destiny-knot"),
    281: ("Giftschleim", "black-sludge"),
    282: ("Eisbrocken", "icy-rock"),
    283: ("Glattbrocken", "smooth-rock"),
    284: ("Heißbrocken", "heat-rock"),
    285: ("Nassbrocken", "damp-rock"),
    286: ("Griffklaue", "grip-claw"),
    287: ("Wahlschal", "choice-scarf"),
    288: ("Klettdorn", "sticky-barb"),
    289: ("Machtreif", "power-bracer"),
    290: ("Machtgurt", "power-belt"),
    291: ("Machtlinse", "power-lens"),
    292: ("Machtband", "power-band"),
    293: ("Machtkette", "power-anklet"),
    294: ("Machtgewicht", "power-weight"),
    295: ("Wechselhülle", "shed-shell"),
    296: ("Großwurzel", "big-root"),
    297: ("Wahlbrille", "choice-specs"),
    298: ("Feuertafel", "flame-plate"),
    299: ("Wassertafel", "splash-plate"),
    300: ("Blitztafel", "zap-plate"),
    301: ("Wiesentafel", "meadow-plate"),
    302: ("Frosttafel", "icicle-plate"),
    303: ("Fausttafel", "fist-plate"),
    304: ("Gifttafel", "toxic-plate"),
    305: ("Erdtafel", "earth-plate"),
    306: ("Wolkentafel", "sky-plate"),
    307: ("Hirntafel", "mind-plate"),
    308: ("Käfertafel", "insect-plate"),
    309: ("Steintafel", "stone-plate"),
    310: ("Spuktafel", "spooky-plate"),
    311: ("Dracotafel", "draco-plate"),
    312: ("Furchttafel", "dread-plate"),
    313: ("Eisentafel", "iron-plate"),
    314: ("Schrägrauch", "odd-incense"),
    315: ("Steinrauch", "rock-incense"),
    316: ("Lahmrauch", "full-incense"),
    317: ("Wellenrauch", "wave-incense"),
    318: ("Rosenrauch", "rose-incense"),
    319: ("Glücksrauch", "luck-incense"),
    320: ("Scheuchrauch", "pure-incense"),
    321: ("Schützer", "protector"),
    322: ("Stromisierer", "electirizer"),
    323: ("Magmaisierer", "magmarizer"),
    324: ("Dubiosdisc", "dubious-disc"),
    325: ("Düsterumhang", "reaper-cloth"),
    326: ("Scharfklaue", "razor-claw"),
    327: ("Scharfzahn", "razor-fang"),
    328: ("TM01", "tm01"),
    329: ("TM02", "tm02"),
    330: ("TM03", "tm03"),
    331: ("TM04", "tm04"),
    332: ("TM05", "tm05"),
    333: ("TM06", "tm06"),
    334: ("TM07", "tm07"),
    335: ("TM08", "tm08"),
    336: ("TM09", "tm09"),
    337: ("TM10", "tm10"),
    338: ("TM11", "tm11"),
    339: ("TM12", "tm12"),
    340: ("TM13", "tm13"),
    341: ("TM14", "tm14"),
    342: ("TM15", "tm15"),
    343: ("TM16", "tm16"),
    344: ("TM17", "tm17"),
    345: ("TM18", "tm18"),
    346: ("TM19", "tm19"),
    347: ("TM20", "tm20"),
    348: ("TM21", "tm21"),
    349: ("TM22", "tm22"),
    350: ("TM23", "tm23"),
    351: ("TM24", "tm24"),
    352: ("TM25", "tm25"),
    353: ("TM26", "tm26"),
    354: ("TM27", "tm27"),
    355: ("TM28", "tm28"),
    356: ("TM29", "tm29"),
    357: ("TM30", "tm30"),
    358: ("TM31", "tm31"),
    359: ("TM32", "tm32"),
    360: ("TM33", "tm33"),
    361: ("TM34", "tm34"),
    362: ("TM35", "tm35"),
    363: ("TM36", "tm36"),
    364: ("TM37", "tm37"),
    365: ("TM38", "tm38"),
    366: ("TM39", "tm39"),
    367: ("TM40", "tm40"),
    368: ("TM41", "tm41"),
    369: ("TM42", "tm42"),
    370: ("TM43", "tm43"),
    371: ("TM44", "tm44"),
    372: ("TM45", "tm45"),
    373: ("TM46", "tm46"),
    374: ("TM47", "tm47"),
    375: ("TM48", "tm48"),
    376: ("TM49", "tm49"),
    377: ("TM50", "tm50"),
    378: ("TM51", "tm51"),
    379: ("TM52", "tm52"),
    380: ("TM53", "tm53"),
    381: ("TM54", "tm54"),
    382: ("TM55", "tm55"),
    383: ("TM56", "tm56"),
    384: ("TM57", "tm57"),
    385: ("TM58", "tm58"),
    386: ("TM59", "tm59"),
    387: ("TM60", "tm60"),
    388: ("TM61", "tm61"),
    389: ("TM62", "tm62"),
    390: ("TM63", "tm63"),
    391: ("TM64", "tm64"),
    392: ("TM65", "tm65"),
    393: ("TM66", "tm66"),
    394: ("TM67", "tm67"),
    395: ("TM68", "tm68"),
    396: ("TM69", "tm69"),
    397: ("TM70", "tm70"),
    398: ("TM71", "tm71"),
    399: ("TM72", "tm72"),
    400: ("TM73", "tm73"),
    401: ("TM74", "tm74"),
    402: ("TM75", "tm75"),
    403: ("TM76", "tm76"),
    404: ("TM77", "tm77"),
    405: ("TM78", "tm78"),
    406: ("TM79", "tm79"),
    407: ("TM80", "tm80"),
    408: ("TM81", "tm81"),
    409: ("TM82", "tm82"),
    410: ("TM83", "tm83"),
    411: ("TM84", "tm84"),
    412: ("TM85", "tm85"),
    413: ("TM86", "tm86"),
    414: ("TM87", "tm87"),
    415: ("TM88", "tm88"),
    416: ("TM89", "tm89"),
    417: ("TM90", "tm90"),
    418: ("TM91", "tm91"),
    419: ("TM92", "tm92"),
    420: ("VM01", "hm01"),
    421: ("VM02", "hm02"),
    422: ("VM03", "hm03"),
    423: ("VM04", "hm04"),
    424: ("VM05", "hm05"),
    425: ("VM06", "hm06"),
    428: ("Erkundungs-Set", "explorer-kit"),
    429: ("Beutesack", "loot-sack"),
    430: ("Regelbuch", "rule-book"),
    431: ("Pokéradar", "poke-radar"),
    432: ("Punktekarte", "point-card"),
    433: ("Tagebuch", "journal"),
    434: ("Stickerkoffer", "seal-case"),
    435: ("Modekoffer", "fashion-case"),
    436: ("Stickertüte", "seal-bag"),
    437: ("Adressbuch", "pal-pad"),
    438: ("K-Schlüssel", "works-key"),
    439: ("Talisman", "old-charm"),
    440: ("G-Schlüssel", "galactic-key"),
    441: ("Rote Kette", "red-chain"),
    442: ("Karte", "town-map"),
    443: ("Kampffahnder", "vs-seeker"),
    444: ("Münzkorb", "coin-case"),
    445: ("Angel", "old-rod"),
    446: ("Profiangel", "good-rod"),
    447: ("Superangel", "super-rod"),
    448: ("Enton-Kanne", "sprayduck"),
    449: ("Knurspbox", "poffin-case"),
    450: ("Fahrrad", "bicycle"),
    451: ("Hotelschlüssel", "suite-key"),
    452: ("Eichs Brief", "oaks-letter"),
    453: ("Lunarfeder", "lunar-wing"),
    454: ("Mitgliedskarte", "member-card"),
    455: ("Azurflöte", "azure-flute"),
    456: ("Bootsticket", "ss-ticket"),
    457: ("Wettbewerbskarte", "contest-pass"),
    458: ("Magmastein", "magma-stone"),
    459: ("Paket", "parcel"),
    460: ("Coupon 1", "coupon-1"),
    461: ("Coupon 2", "coupon-2"),
    462: ("Coupon 3", "coupon-3"),
    463: ("Lagerschlüssel", "storage-key"),
    464: ("Geheimtrank", "secret-potion"),
    465: ("Kampfkamera", "vs-recorder"),
    466: ("Gracidea", "gracidea"),
    467: ("Geheimschlüssel", "secret-key"),
    468: ("Aprikokobox", "apricorn-box"),
    469: ("Icognitoheft", "unown-report"),
    470: ("Pflanzset", "berry-pots"),
    471: ("Itemradar", "dowsing-machine"),
    472: ("Blaue Karte", "blue-card"),
    473: ("Flegmon-Rute", "slowpoke-tail"),
    474: ("Klarglocke", "clear-bell"),
    475: ("Schlüsselkarte", "card-key"),
    476: ("Kelleröffner", "basement-key"),
    477: ("Schiggykanne", "squirt-bottle"),
    478: ("Rote Schuppe", "red-scale"),
    479: ("Fundsache", "lost-item"),
    480: ("Fahrschein", "pass"),
    481: ("Spule", "machine-part"),
    482: ("Silberflügel", "silver-wing"),
    483: ("Buntschwinge", "rainbow-wing"),
    484: ("Rätsel-Ei", "mystery-egg"),
    485: ("Aprikoko Rot", "red-apricorn"),
    486: ("Aprikoko Blau", "blue-apricorn"),
    487: ("Aprikoko Gelb", "yellow-apricorn"),
    488: ("Aprikoko Grün", "green-apricorn"),
    489: ("Aprikoko Pink", "pink-apricorn"),
    490: ("Aprikoko Weiß", "white-apricorn"),
    491: ("Aprikoko Schwarz", "black-apricorn"),
    492: ("Turboball", "fast-ball"),
    493: ("Levelball", "level-ball"),
    494: ("Köderball", "lure-ball"),
    495: ("Schwerball", "heavy-ball"),
    496: ("Sympaball", "love-ball"),
    497: ("Freundesball", "friend-ball"),
    498: ("Mondball", "moon-ball"),
    499: ("Turnierball", "sport-ball"),
    500: ("Parkball", "park-ball"),
    501: ("Fotoalbum", "photo-album"),
    502: ("GB-Player", "gb-sounds"),
    503: ("Gischtglocke", "tidal-bell"),
    504: ("Wutkeks", "rage-candy-bar"),
    505: ("Datenkarte01", "data-card-01"),
    506: ("Datenkarte02", "data-card-02"),
    507: ("Datenkarte03", "data-card-03"),
    508: ("Datenkarte04", "data-card-04"),
    509: ("Datenkarte05", "data-card-05"),
    510: ("Datenkarte06", "data-card-06"),
    511: ("Datenkarte07", "data-card-07"),
    512: ("Datenkarte08", "data-card-08"),
    513: ("Datenkarte09", "data-card-09"),
    514: ("Datenkarte10", "data-card-10"),
    515: ("Datenkarte11", "data-card-11"),
    516: ("Datenkarte12", "data-card-12"),
    517: ("Datenkarte13", "data-card-13"),
    518: ("Datenkarte14", "data-card-14"),
    519: ("Datenkarte15", "data-card-15"),
    520: ("Datenkarte16", "data-card-16"),
    521: ("Datenkarte17", "data-card-17"),
    522: ("Datenkarte18", "data-card-18"),
    523: ("Datenkarte19", "data-card-19"),
    524: ("Datenkarte20", "data-card-20"),
    525: ("Datenkarte21", "data-card-21"),
    526: ("Datenkarte22", "data-card-22"),
    527: ("Datenkarte23", "data-card-23"),
    528: ("Datenkarte24", "data-card-24"),
    529: ("Datenkarte25", "data-card-25"),
    530: ("Datenkarte26", "data-card-26"),
    531: ("Datenkarte27", "data-card-27"),
    532: ("Grüne Kugel", "jade-orb"),
    533: ("Tresorkapsel", "lock-capsule"),
    534: ("Roter Edelstein", "red-orb"),
    535: ("Blauer Edelstein", "blue-orb"),
    536: ("Mytokristall", "enigma-stone"),
    537: ("Schönschuppe", "prism-scale"),
    538: ("Evolith", "eviolite"),
    539: ("Leichtstein", "float-stone"),
    540: ("Beulenhelm", "rocky-helmet"),
    541: ("Luftballon", "air-balloon"),
    542: ("Rote Karte", "red-card"),
    543: ("Zielscheibe", "ring-target"),
    544: ("Klammerband", "binding-band"),
    545: ("Knolle", "absorb-bulb"),
    546: ("Akku", "cell-battery"),
    547: ("Fluchtknopf", "eject-button"),
    548: ("Feuerjuwel", "fire-gem"),
    549: ("Wasserjuwel", "water-gem"),
    550: ("Elektrojuwel", "electric-gem"),
    551: ("Pflanzenjuwel", "grass-gem"),
    552: ("Eisjuwel", "ice-gem"),
    553: ("Kampfjuwel", "fighting-gem"),
    554: ("Giftjuwel", "poison-gem"),
    555: ("Bodenjuwel", "ground-gem"),
    556: ("Flugjuwel", "flying-gem"),
    557: ("Psychojuwel", "psychic-gem"),
    558: ("Käferjuwel", "bug-gem"),
    559: ("Gesteinsjuwel", "rock-gem"),
    560: ("Geisterjuwel", "ghost-gem"),
    561: ("Drakojuwel", "dragon-gem"),
    562: ("Unlichtjuwel", "dark-gem"),
    563: ("Stahljuwel", "steel-gem"),
    564: ("Normaljuwel", "normal-gem"),
    565: ("Heilfeder", "health-wing"),
    566: ("Kraftfeder", "muscle-wing"),
    567: ("Abwehrfeder", "resist-wing"),
    568: ("Geniefeder", "genius-wing"),
    569: ("Espritfeder", "clever-wing"),
    570: ("Flinkfeder", "swift-wing"),
    571: ("Prachtfeder", "pretty-wing"),
    572: ("Schildfossil", "cover-fossil"),
    573: ("Federfossil", "plume-fossil"),
    574: ("Gartenpass", "liberty-pass"),
    575: ("Transfer-Orb", "pass-orb"),
    576: ("Traumball", "dream-ball"),
    577: ("Pokéwedel", "poke-toy"),
    578: ("Deko-Box", "prop-case"),
    579: ("Drakoschädel", "dragon-skull"),
    580: ("Duftpilz", "balm-mushroom"),
    581: ("Riesennugget", "big-nugget"),
    582: ("Triperle", "pearl-string"),
    583: ("Kometstück", "comet-shard"),
    584: ("Alter Heller", "relic-copper"),
    585: ("Alter Taler", "relic-silver"),
    586: ("Alter Dukat", "relic-gold"),
    587: ("Alte Vase", "relic-vase"),
    588: ("Alter Reif", "relic-band"),
    589: ("Alte Statue", "relic-statue"),
    590: ("Alte Krone", "relic-crown"),
    591: ("Stratos-Eis", "casteliacone"),
    592: ("X-Volltreffer 2", "dire-hit-2"),
    593: ("X-Initiative 2", "x-speed-2"),
    594: ("X-Sp.-Ang. 2", "x-sp-atk-2"),
    595: ("X-Sp.-Vert. 2", "x-sp-def-2"),
    596: ("X-Verteidigung 2", "x-defense-2"),
    597: ("X-Angriff 2", "x-attack-2"),
    598: ("X-Genauigkeit 2", "x-accuracy-2"),
    599: ("X-Initiative 3", "x-speed-3"),
    600: ("X-Sp.-Ang. 3", "x-sp-atk-3"),
    601: ("X-Sp.-Vert. 3", "x-sp-def-3"),
    602: ("X-Verteidigung 3", "x-defense-3"),
    603: ("X-Angriff 3", "x-attack-3"),
    604: ("X-Genauigkeit 3", "x-accuracy-3"),
    605: ("X-Initiative 6", "x-speed-6"),
    606: ("X-Sp.-Ang. 6", "x-sp-atk-6"),
    607: ("X-Sp.-Vert. 6", "x-sp-def-6"),
    608: ("X-Verteidigung 6", "x-defense-6"),
    609: ("X-Angriff 6", "x-attack-6"),
    610: ("X-Genauigkeit 6", "x-accuracy-6"),
    611: ("Fähigkeiten-Appell", "ability-urge"),
    612: ("Itemabwurf", "item-drop"),
    613: ("Itemappell", "item-urge"),
    614: ("Umkehrappell", "reset-urge"),
    615: ("X-Volltreffer 3", "dire-hit-3"),
    616: ("Lichtstein", "light-stone"),
    617: ("Dunkelstein", "dark-stone"),
    618: ("TM93", "tm93"),
    619: ("TM94", "tm94"),
    620: ("TM95", "tm95"),
    621: ("Viso-Caster", "xtransceiver"),
    622: ("god stone", "god-stone"),
    623: ("Briefpost 1", "gram-1"),
    624: ("Briefpost 2", "gram-2"),
    625: ("Briefpost 3", "gram-3"),
    626: ("Viso-Caster", "xtransceiver--yellow"),
    627: ("Medaillenbox", "medal-box"),
    628: ("DNS-Keil", "dna-splicers"),
    629: ("DNS-Keil", "dna-splicers--split"),
    630: ("Genehmigung", "permit"),
    631: ("Ovalpin", "oval-charm"),
    632: ("Schillerpin", "shiny-charm"),
    633: ("Plasmakarte", "plasma-card"),
    634: ("Schnäuztuch", "grubby-hanky"),
    635: ("Achromat", "colress-machine"),
    636: ("Fundsache", "dropped-item"),
    637: ("Fundsache", "dropped-item--yellow"),
    638: ("Wahrspiegel", "reveal-glass"),
    639: ("Schwächenschutz", "weakness-policy"),
    640: ("Offensivweste", "assault-vest"),
    641: ("Holo-Log", "holo-caster"),
    642: ("Brief vom Prof", "profs-letter"),
    643: ("Rollerskates", "roller-skates"),
    644: ("Feentafel", "pixie-plate"),
    645: ("Fähigkeiten-Kapsel", "ability-capsule"),
    646: ("Sahnehäubchen", "whipped-dream"),
    647: ("Duftbeutel", "sachet"),
    648: ("Leuchtmoos", "luminous-moss"),
    649: ("Schneeball", "snowball"),
    650: ("Schutzbrille", "safety-goggles"),
    651: ("Pokéflöte", "poke-flute"),
    652: ("Sprießmulch", "rich-mulch"),
    653: ("Wundermulch", "surprise-mulch"),
    654: ("Wuchermulch", "boost-mulch"),
    655: ("Ultramulch", "amaze-mulch"),
    656: ("Gengarnit", "gengarite"),
    657: ("Guardevoirnit", "gardevoirite"),
    658: ("Ampharosnit", "ampharosite"),
    659: ("Bisaflornit", "venusaurite"),
    660: ("Gluraknit X", "charizardite-x"),
    661: ("Turtoknit", "blastoisinite"),
    662: ("Mewtunit X", "mewtwonite-x"),
    663: ("Mewtunit Y", "mewtwonite-y"),
    664: ("Lohgocknit", "blazikenite"),
    665: ("Meditalisnit", "medichamite"),
    666: ("Hundemonit", "houndoominite"),
    667: ("Stollossnit", "aggronite"),
    668: ("Banetteonit", "banettite"),
    669: ("Despotarnit", "tyranitarite"),
    670: ("Scheroxnit", "scizorite"),
    671: ("Pinsirnit", "pinsirite"),
    672: ("Aerodactylonit", "aerodactylite"),
    673: ("Lucarionit", "lucarionite"),
    674: ("Rexblisarnit", "abomasite"),
    675: ("Kangamanit", "kangaskhanite"),
    676: ("Garadosnit", "gyaradosite"),
    677: ("Absolnit", "absolite"),
    678: ("Gluraknit Y", "charizardite-y"),
    679: ("Simsalanit", "alakazite"),
    680: ("Skarabornit", "heracronite"),
    681: ("Flunkifernit", "mawilite"),
    682: ("Voltensonit", "manectite"),
    683: ("Knakracknit", "garchompite"),
    684: ("Latiasnit", "latiasite"),
    685: ("Latiosnit", "latiosite"),
    686: ("Hibisbeere", "roseli-berry"),
    687: ("Akibeere", "kee-berry"),
    688: ("Tarabeere", "maranga-berry"),
    689: ("Loturzelkanne", "sprinklotad"),
    690: ("TM96", "tm96"),
    691: ("TM97", "tm97"),
    692: ("TM98", "tm98"),
    693: ("TM99", "tm99"),
    694: ("TM100", "tm100"),
    695: ("Kraftwerks-Pass", "power-plant-pass"),
    696: ("Mega-Ring", "mega-ring"),
    697: ("Kurioser Stein", "intriguing-stone"),
    698: ("Normaler Stein", "common-stone"),
    699: ("Rabattmarke", "discount-coupon"),
    700: ("Liftschlüssel", "elevator-key"),
    701: ("TMV-Pass", "tmv-pass"),
    702: ("Kalos-Emblem", "honor-of-kalos"),
    703: ("Abenteuerfibel", "adventure-rules"),
    704: ("Skurriloskulptur", "strange-souvenir"),
    705: ("Linsenetui", "lens-case"),
    707: ("Kleiderkoffer", "travel-trunk"),
    708: ("Illumina-Galette", "lumiose-galette"),
    709: ("Yantara-Sablé", "shalour-sable"),
    710: ("Kieferfossil", "jaw-fossil"),
    711: ("Flossenfossil", "sail-fossil"),
    712: ("LeBelle-Ticket", "looker-ticket"),
    713: ("Fahrrad", "bike--yellow"),
    714: ("Holo-Log", "holo-caster--red"),
    715: ("Feenjuwel", "fairy-gem"),
    716: ("Megaillon", "mega-charm"),
    717: ("Mega-Handschuh", "mega-glove"),
    718: ("Eilrad", "mach-bike"),
    719: ("Kunstrad", "acro-bike"),
    720: ("Wailmerkanne", "wailmer-pail"),
    721: ("Devon-Waren", "devon-parts"),
    722: ("Aschetasche", "soot-sack"),
    723: ("Kelleröffner", "basement-key--goldenrod"),
    724: ("Pokériegel-Set", "pokeblock-kit"),
    725: ("Brief an Troy", "letter"),
    726: ("Äon-Ticket", "eon-ticket"),
    727: ("Scanner", "scanner"),
    728: ("Wüstenbrille", "go-goggles"),
    729: ("Meteorit", "meteorite"),
    730: ("R1-Schlüssel", "key-to-room-1"),
    731: ("R2-Schlüssel", "key-to-room-2"),
    732: ("R4-Schlüssel", "key-to-room-4"),
    733: ("R6-Schlüssel", "key-to-room-6"),
    734: ("Lagerschlüssel", "storage-key--galactic-warehouse"),
    735: ("Devon-Scope", "devon-scope"),
    736: ("Bootsticket", "ss-ticket--hoenn"),
    737: ("VM07", "hm07"),
    738: ("Devon-Atemgerät", "devon-scuba-gear"),
    739: ("Live-Anzug", "contest-costume--jacket"),
    740: ("Live-Kleid", "contest-costume--dress"),
    741: ("Magma-Anzug", "magma-suit"),
    742: ("Aqua-Anzug", "aqua-suit"),
    743: ("Zweierticket", "pair-of-tickets"),
    744: ("Mega-Armreif", "mega-bracelet"),
    745: ("Mega-Anhänger", "mega-pendant"),
    746: ("Mega-Brille", "mega-glasses"),
    747: ("Mega-Anker", "mega-anchor"),
    748: ("Mega-Anstecker", "mega-stickpin"),
    749: ("Mega-Diadem", "mega-tiara"),
    750: ("Mega-Beinreif", "mega-anklet"),
    751: ("Meteorit", "meteorite--2"),
    752: ("Sumpexnit", "swampertite"),
    753: ("Gewaldronit", "sceptilite"),
    754: ("Zobirisnit", "sablenite"),
    755: ("Altarianit", "altarianite"),
    756: ("Galagladinit", "galladite"),
    757: ("Ohrdochnit", "audinite"),
    758: ("Metagrossnit", "metagrossite"),
    759: ("Tohaidonit", "sharpedonite"),
    760: ("Lahmusnit", "slowbronite"),
    761: ("Stahlosnit", "steelixite"),
    762: ("Taubossnit", "pidgeotite"),
    763: ("Firnontornit", "glalitite"),
    764: ("Diancienit", "diancite"),
    765: ("Banngefäß", "prison-bottle"),
    766: ("Mega-Armband", "mega-cuff"),
    767: ("Cameruptnit", "cameruptite"),
    768: ("Schlapornit", "lopunnite"),
    769: ("Brutalandanit", "salamencite"),
    770: ("Bibornit", "beedrillite"),
    771: ("Meteorit", "meteorite--3"),
    772: ("Meteorit", "meteorite--4"),
    773: ("Schlüssel-Stein", "key-stone"),
    774: ("Meteoritenstück", "meteorite-shard"),
    775: ("Äon-Flöte", "eon-flute"),
}
