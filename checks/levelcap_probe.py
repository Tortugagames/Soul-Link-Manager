"""Read-only local Pokémon Y executable probe, for the Soul Link Manager ROM cap.

Run in Windows while the already configured Azahar RPC server and Pokémon Y
are running in the overworld. Python 3.12+, standard library only.
This script does not read or write ROM/save/lobby files or contact a relay.
It reports bounded ARM instruction neighborhoods and two candidate badge
bytes, not a game dump. Every reported candidate is UNVERIFIED.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import secrets
import socket
import struct
import sys
import time

TITLE = 0x0004000000055E00
# Public XY 1.5 EXP multiplier hook documented by ymyn (GBAtemp, March 2019).
# The hook replaces a halfword load. The same instruction is only a clue, not
# proof that a function awards XP or that a given game revision uses it.
REFERENCE = 0x00175FB0
OPCODE = 0xE1D002B2
START = 0x00160000
END = 0x00190000
PAGE = 0x1000
MAX_CANDIDATES = 16
CONTEXT_WORDS = 12

# Experimental XY 1.0 candidates: reported RAM money addresses + four.
# PKHeX Misc6XY documents a four-byte distance between Money and Badges in
# the saved block; the live allocation and layout still need confirmation.
BADGE_CANDIDATES = (0x08C6A6A0, 0x08C6A6B0)


class ReadOnlyRPC:
    def __init__(self):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.settimeout(1.0)
        self.socket.connect(('127.0.0.1', 45987))

    def close(self):
        self.socket.close()

    def call(self, kind, payload):
        # Azahar protocol v2: 1=read, 3=list, 4=select/get target.
        # Whitelist explicitly excludes all memory writes and game inputs.
        if kind not in (1, 3, 4):
            raise ValueError('Nur Lesezugriff erlaubt')
        if len(payload) != 8:
            raise ValueError('Ungueltige Anfrage')
        if kind == 4 and struct.unpack_from('<I', payload)[0] not in (0, 1):
            raise ValueError('Ungueltige Prozessoperation')
        identifier = secrets.randbits(32)
        self.socket.send(struct.pack('<IIII', 2, identifier, kind, len(payload)) + payload)
        reply = self.socket.recv(32784)
        if len(reply) < 16:
            raise ValueError('RPC: unvollstaendige Antwort')
        if struct.unpack_from('<IIII', reply) != (2, identifier, kind, len(reply) - 16):
            raise ValueError('RPC: unerwartete Antwort')
        return reply[16:]

    def select_y(self):
        payload = self.call(3, struct.pack('<II', 0, 128))
        if len(payload) < 4:
            raise ValueError('RPC: Prozessliste fehlt')
        count = struct.unpack_from('<I', payload)[0]
        if count > 128 or len(payload) != 4 + 20 * count:
            raise ValueError('RPC: ungueltige Prozessliste')
        pids = [
            struct.unpack_from('<I', payload, 4 + 20 * i)[0]
            for i in range(count)
            if struct.unpack_from('<Q', payload, 8 + 20 * i)[0] == TITLE
        ]
        if len(pids) != 1:
            raise ValueError('Bitte genau eine laufende Pokemon-Y-Instanz oeffnen')
        self.call(4, struct.pack('<II', 1, pids[0]))

    def read(self, address, length):
        # Strict address/length restrictions for this diagnostic. Never read
        # party, player names, trainer IDs, money, saves, or opponent memory.
        code_read = START <= address and address + length <= END and length == PAGE and address % PAGE == 0
        badge_read = address in BADGE_CANDIDATES and length == 1
        if not (code_read or badge_read):
            raise ValueError('Adresse oder Laenge nicht fuer diese Diagnose erlaubt')
        data = self.call(1, struct.pack('<II', address, length))
        if len(data) != length:
            raise ValueError('RPC: unvollstaendiger Lesezugriff')
        return data


def hx(value):
    return f'0x{value:08X}'


def inspect_code(data):
    if len(data) != END - START:
        raise ValueError('Unvollstaendiges Codefenster')
    words = struct.unpack('<' + 'I' * (len(data) // 4), data)
    hits = [START + i * 4 for i, word in enumerate(words) if word == OPCODE]
    ranked = sorted(hits, key=lambda a: (abs(a - REFERENCE), a))
    candidates = []
    for address in ranked[:MAX_CANDIDATES]:
        word_index = (address - START) // 4
        # Only a small research window, never a full executable or ROM.
        low = max(0, word_index - CONTEXT_WORDS)
        high = min(len(words), word_index + CONTEXT_WORDS + 1)
        candidates.append({
            'address': hx(address),
            'context_start': hx(START + low * 4),
            'arm_words': [f'{word:08X}' for word in words[low:high]],
        })
    return {
        'window': [hx(START), hx(END)],
        'window_sha256': hashlib.sha256(data).hexdigest(),
        'contains_nonzero_data': any(data),
        'reference_instruction_matches': words[(REFERENCE - START) // 4] == OPCODE,
        'candidate_count': len(hits),
        'candidates': candidates,
        'note': 'Unverified EXP hook candidates only, not a working patch.',
    }


def diagnose(rpc, expected_badges, on_progress=lambda _: None):
    rpc.select_y()
    data = bytearray()
    for address in range(START, END, PAGE):
        data += rpc.read(address, PAGE)
        on_progress((address - START + PAGE) * 100 // (END - START))
    # Verify stability across the entire scan before interpreting candidate sites.
    second = bytearray()
    for address in range(START, END, PAGE):
        second += rpc.read(address, PAGE)
    if second != data:
        raise ValueError('Spielcode hat sich waehrend der Diagnose geaendert. Bitte im Overworld stehen bleiben und erneut versuchen.')
    badges = {}
    for address in BADGE_CANDIDATES:
        try:
            a = rpc.read(address, 1)[0]
            b = rpc.read(address, 1)[0]
            badges[hx(address)] = {
                'stable': a == b,
                'candidate_mask': f'{a:02X}',
                'candidate_count': a.bit_count(),
                'matches_expected_count': a == b and a.bit_count() == expected_badges,
            }
        except (OSError, ValueError):
            badges[hx(address)] = {'readable': False}
    return {
        'format': 'SLM-levelcap-probe-1',
        'title_id': f'{TITLE:016X}',
        'expected_badges': expected_badges,
        'code': inspect_code(data),
        'badge_candidates': badges,
        'warning': 'Matching badge count alone does not establish a correct live badge address.',
        'contains_full_rom': False,
    }


def save_report(report, directory):
    # Exclusive create; never overwrite existing reports or other files.
    stamp = time.strftime('%Y%m%d-%H%M%S')
    for n in range(100):
        p = directory / f'SLM_LevelCap_Diagnose_{stamp}_{n:02d}.txt'
        try:
            with p.open('x', encoding='utf-8') as f:
                json.dump(report, f, indent=2)
                f.write('\n')
            return p
        except FileExistsError:
            continue
    raise OSError('Kein freier Name fuer Diagnosebericht')


def ask_badges():
    while True:
        try:
            badges = int(input('Wie viele Orden hast du gerade (0-8)? '))
            if 0 <= badges <= 8:
                return badges
        except ValueError:
            pass
        print('Bitte eine Zahl von 0 bis 8 eingeben.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--badges', type=int, choices=range(9))
    parser.add_argument('--no-pause', action='store_true')
    args = parser.parse_args()
    print('Soul Link Manager | Level-Cap-Diagnose (Nur Lesen)')
    print('Bitte Pokemon Y in Azahar starten und im Overworld stehen bleiben.')
    print('Der Debug-RPC-Server muss wie fuer den Live-Tracker aktiviert sein.')
    print('Es werden keine ROMs, Spielstaende, Lobbydateien oder Cheats geaendert. Kein Cloudflare.')
    rpc = None
    status = 0
    try:
        badges = args.badges if args.badges is not None else ask_badges()
        rpc = ReadOnlyRPC()
        last = -1
        def progress(percent):
            nonlocal last
            step = percent // 25
            if step != last:
                print(f'Diagnose: {min(100, step * 25)} %')
                last = step
        report = diagnose(rpc, badges, progress)
        print(json.dumps(report, indent=2))
        output = save_report(report, Path(__file__).resolve().parent)
        print(f'\nFertig. Bitte nur diese Textdatei an ChatGPT senden:\n{output}')
        print('Dies ist noch kein Level-Cap-Patch.')
    except (OSError, ValueError, struct.error) as exc:
        print(f'\nDiagnose nicht abgeschlossen: {exc}')
        print('Pruefe, ob das Spiel laeuft und Debug RPC aktiviert ist.')
        status = 1
    except (EOFError, KeyboardInterrupt):
        status = 1
    finally:
        if rpc is not None:
            rpc.close()
    if not args.no_pause:
        try:
            input('\nEnter zum Schliessen ...')
        except (EOFError, KeyboardInterrupt):
            pass
    return status


if __name__ == '__main__':
    sys.exit(main())
