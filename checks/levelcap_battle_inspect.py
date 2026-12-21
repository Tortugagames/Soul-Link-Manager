"""Read-only local randomized Pokémon Y CXI inspection for SLM.

Select the current RandomizedSeed.cxi; this script reads only its executable
section and exports bounded instruction neighborhoods and layout metadata for
the observed EXP writer. It never writes to the ROM or save/lobby storage,
never accesses the internet, and does not export a full executable.
"""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import struct
import socket
import secrets
import sys
import time

TITLE = 0x0004000000055E00
HOOK = 0x00175DB0
HOOK_WORD = 0xE1D002B2
WRITER = 0x006A68A4
WRITER_RETURN = 0x00717920
YIELD_RETURN = 0x006D62F4
MAX_CODE = 32 * 1024 * 1024
MEDIA = 0x200
PAGE = 0x1000


def u32(data, pos=0):
    return struct.unpack_from('<I', data, pos)[0]


def hx(word):
    return f'0x{word:08X}'


def read_exact(f, pos, size):
    if pos < 0 or size < 0:
        raise ValueError('Ungueltige Dateigrenzen')
    f.seek(pos)
    data = f.read(size)
    if len(data) != size:
        raise ValueError('Datei ist abgeschnitten')
    return data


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


def read_code(path):
    with open(path, 'rb') as f:
        size = os.fstat(f.fileno()).st_size
        base = 0
        head = read_exact(f, 0, MEDIA)
        if head[0x100:0x104] == b'NCSD':
            base = u32(head, 0x120) * MEDIA
            head = read_exact(f, base, MEDIA)
        if head[0x100:0x104] != b'NCCH' or struct.unpack_from('<Q', head, 0x118)[0] != TITLE:
            raise ValueError('Datei ist keine Pokemon-Y-CXI/CCI')
        if head[0x18E] != 0:
            raise ValueError('Nicht unterstuetzte Media-Unit-Groesse')
        exheader = read_exact(f, base+MEDIA, 0x400)
        compressed = bool(exheader[0xD]&1)
        segments = {}
        for label, off in [('text', 0x10), ('ro', 0x20), ('data', 0x30)]:
            address, pages, length = struct.unpack_from('<III', exheader, off)
            if pages*PAGE > MAX_CODE or length > pages*PAGE:
                raise ValueError('Ungueltige Codesegmentgroesse')
            segments[label] = {'address': address, 'pages': pages, 'size': length}
        exefs_offset = base+u32(head, 0x1A0)*MEDIA
        exefs_size = u32(head, 0x1A4)*MEDIA
        if exefs_size < MEDIA or exefs_offset+exefs_size > size:
            raise ValueError('ExeFS ausserhalb der Datei')
        exefs = read_exact(f, exefs_offset, MEDIA)
        entries = []
        code = None
        for i in range(10):
            name = exefs[i*16:i*16+8].split(b'\0', 1)[0]
            if not name:
                continue
            offset, length = struct.unpack_from('<II', exefs, i*16+8)
            if offset+length+MEDIA > exefs_size:
                raise ValueError('ExeFS-Datei ausserhalb des Bereichs')
            if name == b'.code':
                if not 0 < length <= MAX_CODE or code is not None:
                    raise ValueError('Ungueltige .code-Datei')
                raw = read_exact(f, exefs_offset+MEDIA+offset, length)
                stored_hash = exefs[0x1E0-i*32:0x200-i*32]
                if hashlib.sha256(raw).digest() != stored_hash:
                    raise ValueError('ExeFS-.code-Pruefsumme stimmt nicht')
                code = decode_blz(raw) if compressed else raw
            entries.append({'name': name.decode('ascii', errors='replace'), 'offset': offset, 'size': length})
        if code is None:
            raise ValueError('Keine ExeFS-.code-Datei gefunden')
        if len(code) < segments['text']['size'] or len(code) > MAX_CODE:
            raise ValueError('Entpacktes Codesegment ungueltig')
        return code, {
            'container': 'NCCH' if base == 0 else 'NCSD',
            'ncch_no_crypto_flag': bool(head[0x18F]&4),
            'compiled_code_compressed': compressed,
            'code_size': len(code),
            'code_sha256': hashlib.sha256(code).hexdigest(),
            'segments': segments,
            'exefs_offset': exefs_offset-base,
            'exefs_size': exefs_size,
            'exefs_entries': entries,
            'romfs_offset': u32(head, 0x1B0)*MEDIA,
            'romfs_size': u32(head, 0x1B4)*MEDIA,
        }


def branch_target(address, word):
    # A32 BL, not a conditional data-processing instruction or BLX immediate.
    if word & 0x0F000000 != 0x0B000000 or word >> 28 == 15:
        return None
    delta = word & 0xFFFFFF
    if delta & 0x800000:
        delta -= 1 << 24
    return (address+8+(delta<<2)) & 0xFFFFFFFF


class RPC:
    """Only read memory and select the Pokémon Y process."""
    def __init__(self):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.settimeout(1.0)
        self.socket.connect(('127.0.0.1',45987))

    def close(self):
        self.socket.close()

    def call(self, kind, a, b):
        if kind not in (1, 3, 4):
            raise ValueError('Nur Lesen erlaubt')
        ident = secrets.randbits(32)
        self.socket.send(struct.pack('<IIIIII',2,ident,kind,8,a,b))
        reply = self.socket.recv(32784)
        if len(reply)<16 or struct.unpack_from('<IIII',reply)!=(2,ident,kind,len(reply)-16):
            raise ValueError('RPC Antwort ungueltig')
        return reply[16:]

    def select(self):
        data = self.call(3,0,128)
        n = u32(data)
        if n>128 or len(data)!=4+20*n:
            raise ValueError('RPC Prozessliste ungueltig')
        pids=[u32(data,4+20*i) for i in range(n)
              if struct.unpack_from('<Q',data,8+20*i)[0]==TITLE]
        if len(pids)!=1:
            raise ValueError('Bitte genau eine laufende Pokemon-Y-Instanz oeffnen')
        self.call(4,1,pids[0])

    def read(self,a,n):
        if not 0x00100000<=a<a+n<=0x04000000 or not 1<=n<=4096:
            raise ValueError('Adresse ausserhalb Codebereich')
        result=self.call(1,a,n)
        if len(result)!=n:
            raise ValueError('RPC Lesefehler')
        return result


def align(n, step):
    return (n+step-1)//step*step


def read_romfs_modules(path, info):
    """Read only .cro/.crs root directory files, not unrelated resources."""
    if info['container']!='NCCH':
        raise ValueError('Bitte die erzeugte RandomizedSeed.cxi waehlen')
    begin=info['romfs_offset']
    size=info['romfs_size']
    with open(path,'rb') as f:
        hdr=read_exact(f,begin,0x60)
        if hdr[:4]!=b'IVFC' or u32(hdr,4)!=0x10000:
            raise ValueError('RomFS IVFC Header ungueltig')
        master=u32(hdr,8)
        block_log=u32(hdr,0x4c)
        if not 9<=block_log<=20:
            raise ValueError('RomFS Hashblock ungueltig')
        level3=begin+align(0x60+master,1<<block_log)
        h=read_exact(f,level3,0x28)
        if u32(h)!=0x28:
            raise ValueError('RomFS Metadaten ungueltig')
        dir_off,dir_len=u32(h,0xc),u32(h,0x10)
        file_off,file_len=u32(h,0x1c),u32(h,0x20)
        data_off=u32(h,0x24)
        if not 0<dir_len<=32*1024*1024 or not 0<file_len<=32*1024*1024:
            raise ValueError('RomFS Metadaten zu gross')
        for off,ln in [(dir_off,dir_len),(file_off,file_len)]:
            if level3+off+ln>begin+size:
                raise ValueError('RomFS Metadaten ausserhalb Bereich')
        dirs=read_exact(f,level3+dir_off,dir_len)
        files=read_exact(f,level3+file_off,file_len)
        if len(dirs)<24:
            raise ValueError('RomFS Wurzel fehlt')
        # UPR's Battle = DllBattle.cro at the root; follow only root files.
        cur=u32(dirs,0xc)
        seen=set()
        result=[]
        for _ in range(512):
            if cur==0xffffffff:
                break
            if cur in seen or cur+32>len(files):
                raise ValueError('RomFS Datei-Sibling-Kette ungueltig')
            seen.add(cur)
            parent,sibling=struct.unpack_from('<II',files,cur)
            offset,length=struct.unpack_from('<QQ',files,cur+8)
            namesize=u32(files,cur+0x1c)
            if namesize>4096 or namesize%2 or cur+32+namesize>len(files):
                raise ValueError('RomFS Dateiname ungueltig')
            name=files[cur+32:cur+32+namesize].decode('utf-16-le',errors='strict')
            cur=sibling
            if not name.lower().endswith(('.cro','.crs')):
                continue
            if parent!=0 or not 0<length<=32*1024*1024:
                continue
            absolute=level3+data_off+offset
            if absolute+length>begin+size:
                raise ValueError('CRO ausserhalb ROMFS')
            result.append((name,absolute,length))
        # Read relevant battle module first, then other code modules if needed.
        result.sort(key=lambda t: (0 if t[0].lower()=='dllbattle.cro' else 1 if t[0].lower().endswith('.crs') else 2,t[0]))
        if not result:
            raise ValueError('Keine CRO-Module im ROMFS-Hauptordner gefunden')
        return result


def cro_text(data):
    if len(data)<0x138 or data[0x80:0x84] not in (b'CRO0',b'CRS0'):
        return None
    off,size=struct.unpack_from('<II',data,0xb0)
    if not 0<=off<=off+size<=len(data):
        return None
    return off,size


def module_candidates(data, window, runtime_start, address):
    """Locate a sampled relocated ARM code window by several exact subsequences."""
    bounds=cro_text(data)
    if bounds is None or len(window)<32:
        return []
    lo,ln=bounds
    hi=lo+ln
    sites={}
    # Match overlapping 16-byte instruction sequences, require independent
    # matching chunks + high full-window word agreement before reporting.
    for rel in range(0,len(window)-15,16):
        sample=window[rel:rel+16]
        if not any(sample) or len(set(sample))<5:
            continue
        pos=lo
        for _ in range(32):
            at=data.find(sample,pos,hi)
            if at<0:break
            candidate=at-rel
            pos=at+1
            if candidate%4==0 and lo<=candidate<=hi-len(window):
                sites[candidate]=sites.get(candidate,0)+1
    matches=[]
    for offset,chunks in sites.items():
        if chunks<3:continue
        region=data[offset:offset+len(window)]
        equal=sum(region[i:i+4]==window[i:i+4] for i in range(0,len(window),4))
        if equal*100<65*(len(window)//4):continue
        matches.append({'window_file_offset':offset,
                        'address_file_offset':offset+address-runtime_start,
                        'matching_words':equal,'total_words':len(window)//4,
                        'independent_chunks':chunks,
                        'runtime_base_candidate':hx(runtime_start-offset)})
    return sorted(matches,key=lambda item:(-item['matching_words'],-item['independent_chunks']))[:4]


def code_window(rpc, label, address, before=128, after=128):
    start=address-before
    b=rpc.read(start,before+after)
    if not any(b):
        return None
    return {'label':label,'start':hx(start),'address':hx(address),
            'arm_words':[f'{word:08X}' for word in struct.unpack('<'+'I'*(len(b)//4),b)]},b


def symbols(data):
    """Return only named imports/exports potentially relevant to XP progression."""
    if len(data)<0x138 or data[0x80:0x84] not in (b'CRO0',b'CRS0'):
        return []
    result=[]
    key=re.compile(r'exp|level|badge|growth|experience|obey|obedience|champion',re.I)
    for category,off in [('export',0xd0),('import',0x100)]:
        table,count=struct.unpack_from('<II',data,off)
        if count>50000 or table+count*8>len(data):continue
        for i in range(count):
            nameoff,target=struct.unpack_from('<II',data,table+i*8)
            if not 0<nameoff<len(data):continue
            end=data.find(b'\0',nameoff,min(len(data),nameoff+256))
            if end<0:continue
            name=data[nameoff:end].decode('ascii',errors='replace')
            if key.search(name):
                result.append({'kind':category,'name':name,'target':hx(target)})
                if len(result)>=80:return result
    return result


def inspect_battle(path,code,info):
    start=info['segments']['text']['address']
    file_hook = u32(code,HOOK-start) if start<=HOOK<start+info['segments']['text']['size'] else None
    main_matches = file_hook == HOOK_WORD
    rpc=RPC()
    try:
        rpc.select()
        if u32(rpc.read(HOOK,4))!=HOOK_WORD:
            raise ValueError('Laufende Spielversion passt nicht zur Diagnose')
        primary=[]
        for label,addr,pre,post in [('writer',WRITER,320,256),
                                     ('writer_return',WRITER_RETURN,160,128),
                                     ('yield_return',YIELD_RETURN,160,96)]:
            w=code_window(rpc,label,addr,pre,post)
            if w:primary.append(w)
        if not primary or primary[0][0]['label']!='writer':
            raise ValueError('Kampfmodul nicht geladen. Bitte im Kampf stehen bleiben.')
        # Capture code at direct call targets too, including main code helper
        # routines which the battle module calls through relocated branches.
        targets={}
        for item,raw in primary:
            lo=int(item['start'],16)
            for i,word in enumerate(item['arm_words']):
                addr=lo+4*i
                dest=branch_target(addr,int(word,16))
                if dest and 0x00100000<=dest<0x03ffff00:
                    targets.setdefault(dest,[]).append(hx(addr))
        calls=[]
        for dest,from_sites in list(targets.items())[:32]:
            try:
                w=code_window(rpc,'direct_call_target',dest,0,144)
                if w:
                    w[0]['called_from']=from_sites
                    calls.append(w[0])
            except (OSError,ValueError):
                continue
    finally:
        rpc.close()
    # Map runtime windows to original unrelocated files on disk.
    try:
        modules=read_romfs_modules(path,info)
        mapping_error=None
    except (OSError,ValueError,UnicodeError,struct.error) as error:
        modules=[]
        mapping_error=str(error) if not isinstance(error,OSError) else 'CRO files unreadable'
    candidates=[]
    all_symbols=[]
    names=[n for n,_,_ in modules]
    with open(path,'rb') as f:
        for name,offset,length in modules:
            data=read_exact(f,offset,length)
            syms=symbols(data)
            if syms:all_symbols.append({'module':name,'symbols':syms})
            if name.lower().endswith('.crs'):
                continue
            mapped=[]
            for item,raw in primary:
                hits=module_candidates(data,raw,int(item['start'],16),int(item['address'],16))
                if hits:
                    mapped.append({'label':item['label'],'hits':hits})
            if mapped:
                text_bounds=cro_text(data)
                candidates.append({'name':name,
                                   'rom_offset':offset,'size':length,
                                   'sha256':hashlib.sha256(data).hexdigest(),
                                   'text_offset':text_bounds[0],
                                   'text_size':text_bounds[1],'matches':mapped})
    return {'main_code_matches':main_matches,'file_hook_word':hx(file_hook) if file_hook is not None else None,
            'writer_outside_main_code':not start<=WRITER<start+info['segments']['text']['size'],
            'module_mapping_error':mapping_error,
            'primary':[item for item,_ in primary],'call_targets':calls,
            'romfs_module_names':names,'module_matches':candidates,
            'relevant_symbols':all_symbols,
            'note':'Runtime/file matches are research evidence, not a finished patch.'}


def choose_rom():
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    default = Path.home()
    try:
        cfg = Path(os.environ.get('LOCALAPPDATA',''))/'SoulLinkManager'/'config.json'
        output = json.loads(cfg.read_text(encoding='utf-8-sig')).get('output','')
        if output and Path(output).is_dir():
            default = Path(output)
    except (OSError, ValueError):
        pass
    try:
        return filedialog.askopenfilename(title='Aktuelle RandomizedSeed.cxi auswaehlen',
            initialdir=str(default), filetypes=[('3DS ROM', '*.cxi *.3ds *.cci'), ('Alle Dateien', '*.*')])
    finally:
        root.destroy()


def save_report(report):
    folder = Path(__file__).resolve().parent
    for i in range(100):
        p = folder / f'SLM_LevelCap_BattleInfo_{time.strftime("%Y%m%d-%H%M%S")}_{i:02d}.txt'
        try:
            with p.open('x',encoding='utf-8') as f:
                json.dump(report, f, indent=2)
                f.write('\n')
            return p
        except FileExistsError:
            continue
    raise OSError('Kein freier Berichtsname')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rom', type=Path)
    parser.add_argument('--no-pause', action='store_true')
    args = parser.parse_args()
    print('SLM | Kampfmodul-Analyse (Nur Lesen)')
    print('Bitte einen wilden Kampf starten, Gegner noch nicht besiegen. GDB Stub AUS, RPC AN.')
    print('Danach die aktuelle RandomizedSeed.cxi auswaehlen. Keine ROM wird hochgeladen.')
    report = {'format': 'SLM-levelcap-battle-info-1', 'title_id': f'{TITLE:016X}'}
    status = 0
    try:
        path = args.rom or choose_rom()
        if not path:
            print('Keine Datei ausgewaehlt.')
            return 1
        code, info = read_code(Path(path))
        report['layout'] = info
        report['analysis'] = inspect_battle(Path(path), code, info)
        report['status'] = 'captured'
    except (OSError, ValueError, struct.error) as error:
        report['status'] = 'partial'
        # Avoid recording local filenames in the shareable report.
        report['error'] = str(error) if not isinstance(error, OSError) else 'Datei konnte nicht gelesen werden'
        print('Analyse nicht abgeschlossen: '+report['error'])
        status = 1
    print(f'\nBitte nur die erzeugte Textdatei im Chat hochladen:\n{save_report(report)}')
    if not args.no_pause:
        try:
            input('Enter zum Schliessen ...')
        except (EOFError, KeyboardInterrupt):
            pass
    return status


if __name__ == '__main__':
    sys.exit(main())
