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


def inspect_code(code, info):
    seg = info['segments']['text']
    start, end = seg['address'], seg['address']+seg['size']

    def valid(addr):
        return start <= addr <= end-4 and addr%4 == 0

    def word(addr):
        return u32(code, addr-start)

    def section(label, address, before, after):
        if not valid(address):
            return None
        lo, hi = max(start, address-before), min(end, address+after)
        hi -= (hi-lo)%4
        if hi <= lo:
            return None
        return {'label': label, 'start': hx(lo), 'address': hx(address),
                'arm_words': [f'{word(a):08X}' for a in range(lo, hi, 4)]}

    if not valid(HOOK) or word(HOOK) != HOOK_WORD or not valid(WRITER):
        raise ValueError('Die ROM passt nicht zur ersten Diagnose (Code-Adresse/Signatur).')

    primary = [
        section('observed_exp_writer', WRITER, 320, 256),
        section('writer_return', WRITER_RETURN, 160, 128),
        section('yield_return', YIELD_RETURN, 160, 96),
    ]
    primary = [s for s in primary if s is not None]
    targets = {}
    for item in primary:
        lo = int(item['start'],16)
        for i, w in enumerate(item['arm_words']):
            a = lo+4*i
            dest = branch_target(a, int(w,16))
            if dest is not None and valid(dest) and dest not in targets:
                targets[dest] = [hx(a)]
            elif dest is not None and dest in targets:
                targets[dest].append(hx(a))
    calls = []
    for dest, from_sites in list(targets.items())[:32]:
        s = section('direct_call_target', dest, 0, 144)
        if s:
            s['called_from'] = from_sites
            calls.append(s)
    text_map_end = seg['pages']*PAGE
    padding = code[seg['size']:min(text_map_end,len(code))]
    # Only report genuine all-zero *trailing* mapped text padding, not random
    # zero runs inside executable instructions or other mapped segments.
    align = (4-seg['size']%4)%4
    cave = None
    if len(padding)-align >= 64 and not any(padding[align:]):
        cave = {'address': hx(end+align), 'length': len(padding)-align}
    # Interior zero regions are only research candidates, not approved caves.
    # A direct-branch reference test cannot rule out indirect/data references.
    interior = []
    for match in re.finditer(rb'\x00{64,}', code[:seg['size']]):
        a, b = (match.start()+3)&~3, match.end()&~3
        if b-a >= 64:
            interior.append((a,b))
    interior.sort(key=lambda pair: (- (pair[1]-pair[0]), pair[0]))
    cave_candidates = [
        {'address': hx(start+a), 'length': b-a,
         'before': code[max(0,a-16):a].hex(), 'after': code[b:b+16].hex()}
        for a,b in interior[:10]
    ]
    return {'interior_zero_candidates_unverified': cave_candidates,
            'runtime_probe_hook': hx(HOOK), 'observed_writer_pc': hx(WRITER),
            'primary': primary, 'call_targets': calls,
            'text_padding_candidate': cave,
            'note': 'Instruction neighborhoods for analysis only; no confirmed patch yet.'}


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
        p = folder / f'SLM_LevelCap_RomInfo_{time.strftime("%Y%m%d-%H%M%S")}_{i:02d}.txt'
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
    print('SLM | ROM-Analyse (Nur Lesen)')
    print('Bitte die aktuelle RandomizedSeed.cxi auswaehlen. Keine ROM wird hochgeladen.')
    report = {'format': 'SLM-levelcap-rom-info-1', 'title_id': f'{TITLE:016X}'}
    status = 0
    try:
        path = args.rom or choose_rom()
        if not path:
            print('Keine Datei ausgewaehlt.')
            return 1
        code, info = read_code(Path(path))
        report['layout'] = info
        report['analysis'] = inspect_code(code, info)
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
