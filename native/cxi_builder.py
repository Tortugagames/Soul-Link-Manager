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
from romfs_patch import (MEDIA, Y_TITLE, align, apply_edits, changed_blocks,
    digest, locate_root_cro, patch_hash_chain, read_at, tree_layout, u32,
    write_at)
from battle_hook import cro_edits, patch_main_code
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
    new_code,new_text_size=patch_main_code(code,size,pages)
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


def main():
    import argparse
    import sys
    import traceback
    parser=argparse.ArgumentParser(description='Experimenteller Pokemon-Y-Level-Cap ROM-Testkopie')
    parser.add_argument('source',nargs='?')
    parser.add_argument('destination',nargs='?')
    args=parser.parse_args()
    root=None
    try:
        if bool(args.source)!=bool(args.destination):
            raise ValueError('both source and destination required when using arguments')
        if not args.source:
            import tkinter as tk
            from tkinter import filedialog, messagebox
            root=tk.Tk();root.withdraw();root.attributes('-topmost',True)
            src=filedialog.askopenfilename(title='Diagnostizierte RandomizedSeed.cxi auswaehlen',filetypes=[('CXI ROM','*.cxi')],parent=root)
            if not src:return 0
            dst=filedialog.asksaveasfilename(title='Separate LevelCap TEST-ROM speichern (NICHT bestehenden Seed ersetzen)',initialdir=str(Path.home()/'Desktop'),initialfile='PokemonY_LevelCap_TEST.cxi',defaultextension='.cxi',filetypes=[('CXI ROM','*.cxi')],parent=root)
            if not dst:return 0
        else:src,dst=args.source,args.destination
        result=build_experimental_copy(src,dst)
        print(f'Experimentelle TEST-ROM erstellt: {result}\nOriginal-ROM, Spielstaende und Lobbys nicht geaendert.\nNoch nicht im Emulator verifiziert!',flush=True)
        if root:messagebox.showinfo('Testkopie erstellt','Nur separate Test-ROM erstellt.\nBitte noch NICHT im laufenden Run verwenden.\n'+str(result),parent=root)
        return 0
    except Exception as e:
        print(f'ABBRUCH: {e}',file=sys.stderr,flush=True)
        if root:messagebox.showerror('Testkopie nicht erstellt',f'{e}\nOriginal bleibt unveraendert.',parent=root)
        return 1
    finally:
        if root:root.destroy()


if __name__=='__main__':
    raise SystemExit(main())
