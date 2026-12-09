"""Offline, opt-in start template for decrypted Pokémon Y 'main' files.
Format references: PKHeX SaveBlockAccessor6XY, PlayerBag6XY, SAV6,
MyStatus6, Misc6XY and Project Pokemon X/Y Save Structure.
No ROM, RAM, cheat, or save-state patching.
"""
import binascii, struct, os, tempfile
from pathlib import Path
SIZE=0x65600
FOOTER=0x65400
# Lengths in block-ID order; each block starts on a 0x200 boundary.
LENGTHS=(0x2C8,0xB88,0x2C,0x38,0x150,0x4,0x8,0x1C0,0xBE,0x24,0x2100,0x140,0x440,0x574,0x4E28,0x4E28,0x4E28,0x170,0x61C,0x504,0x6A0,0x644,0x104,0x4,0x420,0x64,0x3F0,0x70C,0x180,0x4,0xC,0x48,0x54,0x644,0x5C8,0x2F8,0x1B40,0x1F4,0x1F0,0x216,0x390,0x1A90,0x308,0x618,0x25C,0x834,0x318,0x7D0,0xC48,0x78,0x200,0xC84,0x628,0x34AD0,0xE058)
MED_START=0x400+0x968
MED_END=0x400+0xA68
CANDY=50
PARTY_COUNT=0x14200+6*260

def blocks():
    start=0
    for i,n in enumerate(LENGTHS):
        yield i,start,n,FOOTER+0x14+8*i
        start+=(n+0x1ff)&~0x1ff

def crc(data): return binascii.crc_hqx(data,0xffff)

def validate(data):
    if len(data)!=SIZE or struct.unpack_from('<I',data,FOOTER+16)[0]!=0x42454546:
        raise ValueError('Keine entschlüsselte Pokémon-X/Y-main-Datei (falsches Format).')
    for i,start,n,meta in blocks():
        length,idx,check=struct.unpack_from('<IHH',data,meta)
        if (length,idx)!=(n,i) or crc(data[start:start+n])!=check:
            raise ValueError(f'Spielstand-Prüfsumme oder Blockstruktur ungültig (Block {i}).')
    if data[0x14004]!=25: raise ValueError('Die Startvorlage muss aus Pokémon Y stammen, nicht X.')
    if data[PARTY_COUNT]!=0 or data[0x420c]!=0:
        raise ValueError('Die Startvorlage darf noch keine Pokémon im Team und keine Orden haben. Vor der Starterwahl speichern!')
    return data

def prepare(data, stacks=1):
    validate(data)
    if type(stacks) is not int or stacks not in (0,1,2): raise ValueError('Ungültige Superbonbon-Anzahl.')
    if stacks==0:return bytes(data)
    entries=[struct.unpack_from('<HH',data,p) for p in range(MED_START,MED_END,4)]
    if any((item==0)!=(count==0) or count>999 for item,count in entries):
        raise ValueError('Ungewöhnliche Medizin-Tasche. Startvorlage nicht verändert.')
    kept=[x for x in entries if x[0] not in (0,CANDY)]
    if len(kept)+stacks>len(entries): raise ValueError('Nicht genug freie Plätze in der Medizin-Tasche.')
    # Preserve other items and their ordering; put candies in contiguous free slots.
    new=kept+[(CANDY,999)]*stacks
    new += [(0,0)]*(len(entries)-len(new))
    out=bytearray(data)
    for pos,(item,count) in zip(range(MED_START,MED_END,4),new): struct.pack_into('<HH',out,pos,item,count)
    i,start,n,meta=list(blocks())[1]
    struct.pack_into('<H',out,meta+6,crc(out[start:start+n]))
    validate(out)
    return bytes(out)

def atomic_bytes(path,data):
    path=Path(path); tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
            tmp=Path(f.name); f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if tmp: tmp.unlink(missing_ok=True)
