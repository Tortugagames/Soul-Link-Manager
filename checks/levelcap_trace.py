"""One-shot local Azahar debugger trace for SLM's native level-cap research.

Start a wild battle and leave the opponent alive, then launch this script.
Enable Azahar's RPC and GDB Stub (default port 24689). Never expose these
debug ports to another computer. The script does not patch a ROM or save.
It sets temporary debugger break/watchpoints and detaches afterwards.

The first diagnostic identified the Y v1.0 EXP-yield getter at 0x175DB0.
This is NOT necessarily the per-Pokemon EXP award routine. When possible,
only watch a battle XP address independently matched with two party members.
"""
import argparse
import json
from pathlib import Path
import secrets
import socket
import struct
import sys
import time

TITLE = 0x0004000000055E00
HOOK = 0x00175DB0
HOOK_WORD = 0xE1D002B2
PARTY = 0x08CE1CE8
STRIDE = 484
TABLE_REFS = (0x081FB284, 0x081FB624)
ORDERS = tuple(tuple(map(int, x)) for x in (
    '0123 0132 0213 0312 0231 0321 1023 1032 '
    '2013 3012 2031 3021 1203 1302 2103 3102 '
    '2301 3201 1230 1320 2130 3120 2310 3210').split())


def u32(data, pos=0):
    return struct.unpack_from('<I', data, pos)[0]


def hx(word):
    return f'0x{word:08X}'


def crypt(data, seed):
    out = bytearray(data)
    for i in range(0, len(out), 2):
        seed = (seed * 0x41C64E6D + 0x6073) & 0xFFFFFFFF
        struct.pack_into('<H', out, i, struct.unpack_from('<H', data, i)[0] ^ (seed >> 16))
    return out


def party_xp(raw):
    """Read plain XP from one verified encrypted Gen6 party slot."""
    if len(raw) != 232 or not any(raw):
        return None
    if struct.unpack_from('<H', raw, 4)[0] != 0:
        return None
    ec = u32(raw)
    body = crypt(raw[8:], ec)
    if sum(struct.unpack('<112H', body)) & 0xFFFF != struct.unpack_from('<H', raw, 6)[0]:
        return None
    order = ORDERS[((ec >> 13) & 31) % 24]
    plain = b''.join(body[j*56:(j+1)*56] for j in order)
    species = struct.unpack_from('<H', plain)[0]
    xp = u32(plain, 8)
    if not 1 <= species <= 721 or not 1 <= xp <= 2_000_000:
        return None
    return xp


class RPC:
    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.settimeout(0.8)
        self.sock.connect(('127.0.0.1', 45987))

    def close(self):
        self.sock.close()

    def call(self, kind, arg1, arg2):
        if kind not in (1, 3, 4):
            raise ValueError('Nur Lesen/Prozessauswahl')
        ident = secrets.randbits(32)
        self.sock.send(struct.pack('<IIIIII', 2, ident, kind, 8, arg1, arg2))
        data = self.sock.recv(32784)
        if len(data) < 16 or struct.unpack_from('<IIII', data) != (2, ident, kind, len(data)-16):
            raise ValueError('RPC Antwort ungueltig')
        return data[16:]

    def select(self):
        reply = self.call(3, 0, 128)
        n = u32(reply)
        if n > 128 or len(reply) != 4 + 20*n:
            raise ValueError('RPC Prozessliste ungueltig')
        pids = [u32(reply, 4+20*i) for i in range(n)
                if struct.unpack_from('<Q', reply, 8+20*i)[0] == TITLE]
        if len(pids) != 1:
            raise ValueError('Bitte genau eine laufende Pokemon-Y-Instanz oeffnen')
        self.call(4, 1, pids[0])

    def read(self, address, length):
        data = self.call(1, address, length)
        if len(data) != length:
            raise ValueError('RPC Lesezugriff fehlgeschlagen')
        return data


def battle_xp_candidates(rpc):
    """Match two consecutive battle pointers against our verified party XP.

    No raw party data or unmatched pointer values are put in the report.
    The two known pointer-table addresses are only search anchors from a
    public XY 1.5 research code, not assumed valid for v1.0.
    """
    xp = [party_xp(rpc.read(PARTY+i*STRIDE, 232)) for i in range(2)]
    if None in xp or xp[0] == xp[1]:
        return []
    lo, hi = 0x081F8000, 0x08200000
    data = b''.join(rpc.read(a, 0x1000) for a in range(lo, hi, 0x1000))
    words = struct.unpack('<'+'I'*(len(data)//4), data)
    def plausible(p):
        return 0x08200000 <= p < 0x08400000 and not p % 4
    indices = [i for i in range(len(words)-1)
               if plausible(words[i]) and plausible(words[i+1]) and words[i] != words[i+1]]
    indices.sort(key=lambda i: min(abs(lo+i*4-r) for r in TABLE_REFS))
    cache = {}
    def read_xp(ptr):
        if ptr not in cache:
            try:
                cache[ptr] = u32(rpc.read(ptr+8, 4))
            except (OSError, ValueError):
                cache[ptr] = None
        return cache[ptr]
    hits = []
    for i in indices[:256]:
        a, b = words[i:i+2]
        if read_xp(a) == xp[0] and read_xp(b) == xp[1]:
            addr = a+8
            if addr not in hits:
                hits.append(addr)
            if len(hits) >= 2:
                break
    return hits


class GDB:
    def __init__(self, port):
        self.sock = socket.create_connection(('127.0.0.1', port), timeout=5)
        self.buf = bytearray()
        self.breakpoints = []
        self.running = False

    def recv_byte(self):
        if not self.buf:
            data = self.sock.recv(4096)
            if not data:
                raise OSError('GDB Verbindung geschlossen')
            self.buf.extend(data)
        value = self.buf[0]
        del self.buf[0]
        return value

    def receive(self):
        # Azahar replies use normal acknowledged RSP packets.
        while True:
            c = self.recv_byte()
            if c == 36:
                packet = bytearray()
                while True:
                    c = self.recv_byte()
                    if c == 35:
                        break
                    packet.append(c)
                    if len(packet) > 65536:
                        raise ValueError('GDB Antwort zu lang')
                check = bytes([self.recv_byte(), self.recv_byte()])
                if check.lower() != f'{sum(packet)&255:02x}'.encode():
                    self.sock.sendall(b'-')
                    raise ValueError('GDB Antwort-Pruefsumme ungueltig')
                self.sock.sendall(b'+')
                return bytes(packet).decode('ascii')
            if c == 45:
                raise ValueError('GDB Anfrage abgelehnt')

    def command(self, cmd, timeout=5):
        allowed = cmd in ('?', 'g', 'c', 's', 'D') or (
            cmd.startswith(('m', 'Z1,', 'Z2,', 'z1,', 'z2,')) and
            all(ch in '0123456789abcdefmzZ,' for ch in cmd))
        if not allowed:
            raise ValueError('Nicht erlaubter GDB-Befehl')
        self.sock.settimeout(timeout)
        packet = cmd.encode('ascii')
        self.sock.sendall(b'$'+packet+b'#'+f'{sum(packet)&255:02x}'.encode())
        return self.receive()

    def read(self, addr, size):
        if size < 1 or size > 512 or addr < 0 or addr+size > 0x100000000:
            raise ValueError('GDB Lesebereich')
        reply = self.command(f'm{addr:x},{size:x}')
        if reply.startswith('E') or len(reply) != size*2:
            raise ValueError('GDB Speicher nicht lesbar')
        return bytes.fromhex(reply)

    def attach(self):
        r = self.command('?')
        if not r.startswith(('T', 'S')):
            raise ValueError('GDB meldet keinen pausierten Spielprozess')
        if u32(self.read(HOOK, 4)) != HOOK_WORD:
            raise ValueError('Falscher Spielprozess oder andere Spielversion')

    def breakpoint(self, kind, addr):
        if kind == 1 and addr != HOOK:
            raise ValueError('Unbekannter Ausfuehrungs-Breakpoint')
        if kind == 2 and not 0x08200000 <= addr < 0x08400000:
            raise ValueError('Unbekannter XP-Watchpoint')
        reply = self.command(f'Z{kind},{addr:x},4')
        if reply != 'OK':
            return False
        self.breakpoints.append((kind, addr))
        return True

    def remove(self, kind, addr):
        if (kind, addr) in self.breakpoints:
            reply = self.command(f'z{kind},{addr:x},4')
            if reply != 'OK':
                raise ValueError('Breakpoint konnte nicht entfernt werden')
            self.breakpoints.remove((kind, addr))

    def run(self, timeout=90):
        self.running = True
        reply = self.command('c', timeout)
        self.running = False
        return reply

    def step(self):
        return self.command('s', 5)

    def close(self):
        # Close only after removing breakpoints, then detach and resume. If
        # any protocol action fails, close the socket; Azahar's disconnect
        # handler also clears debugger state. Never issue "kill" or writes.
        try:
            if self.running:
                self.sock.settimeout(3)
                self.sock.sendall(b'\x03')
                self.receive()
                self.running = False
            for kind, addr in self.breakpoints[:]:
                self.remove(kind, addr)
            self.command('D', 3)
        except (OSError, ValueError):
            print('GDB Aufraeumen: Bitte GDB Stub in Azahar ausschalten; ggf. Emulator beenden und neu starten.')
        finally:
            self.sock.close()


def is_code(addr):
    return (0x00100000 <= addr < 0x00600000 or 0x08000000 <= addr < 0x08200000) and addr % 4 == 0


def context(gdb, addr):
    addr &= ~3
    if not is_code(addr):
        return None
    start = addr - 48
    try:
        data = gdb.read(start, 128)
    except (OSError, ValueError):
        return None
    return {'address': hx(addr), 'start': hx(start),
            'arm_words': [f'{x:08X}' for x in struct.unpack('<32I', data)]}


def capture(gdb, stop, watch):
    reg = gdb.command('g')
    if len(reg) < 128 or reg.startswith('E'):
        raise ValueError('GDB Register konnten nicht gelesen werden')
    regs = struct.unpack('<16I', bytes.fromhex(reg[:128]))
    pc, lr, sp = regs[15], regs[14], regs[13]
    sites = [pc, lr & ~3]
    # The observed EXP-yield getter returns via pop {r4,pc}; it may be
    # inside a dispatch function. The saved return address is on the stack.
    # Only emit candidate return addresses and bounded code contexts.
    if 0x08000000 <= sp < 0x20000000:
        try:
            stack = struct.unpack('<16I', gdb.read(sp, 64))
            for val in stack:
                a = val & ~3
                if a in sites or not is_code(a) or not is_code(a-4):
                    continue
                try:
                    prev = u32(gdb.read(a-4, 4))
                except (OSError, ValueError):
                    continue
                if prev & 0x0F000000 == 0x0B000000:
                    sites.append(a)
                if len(sites) >= 6:
                    break
        except (OSError, ValueError):
            pass
    return {'stop': stop, 'pc': hx(pc), 'lr': hx(lr), 'registers_r0_r12': [hx(x) for x in regs[:13]],
            'watch_values': {hx(a): u32(gdb.read(a, 4)) for a in watch},
            'code_contexts': [c for a in sites if (c := context(gdb, a))]}


def save_report(report):
    folder = Path(__file__).resolve().parent
    for i in range(100):
        p = folder / f'SLM_LevelCap_Trace_{time.strftime("%Y%m%d-%H%M%S")}_{i:02d}.txt'
        try:
            with p.open('x', encoding='utf-8') as f:
                json.dump(report, f, indent=2)
                f.write('\n')
            return p
        except FileExistsError:
            continue
    raise OSError('Kein freier Berichtsname')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=24689)
    parser.add_argument('--no-pause', action='store_true')
    args = parser.parse_args()
    rpc = gdb = None
    report = {'format': 'SLM-levelcap-trace-1', 'title_id': f'{TITLE:016X}',
              'watch_candidates': [], 'events': [], 'note': 'Research only, not a ROM patch'}
    status = 0
    print('SLM | Level-Cap Kampf-Diagnose')
    print('Bitte im laufenden wilden Kampf bleiben, Gegner noch nicht besiegen.')
    print('GDB darf nur lokal genutzt werden. Firewall-Freigaben sind nicht notwendig.')
    try:
        rpc = RPC()
        rpc.select()
        if u32(rpc.read(HOOK, 4)) != HOOK_WORD:
            raise ValueError('Spielcode passt nicht zur ersten Diagnose.')
        try:
            watch = battle_xp_candidates(rpc)
        except (OSError, ValueError):
            watch = []
        rpc.close()
        rpc = None
        report['watch_candidates'] = [hx(a) for a in watch]
        gdb = GDB(args.port)
        gdb.attach()
        watch = [a for a in watch if gdb.breakpoint(2, a)]
        getter = gdb.breakpoint(1, HOOK)
        if not getter and not watch:
            raise ValueError('Keine Debugger-Breakpoints moeglich')
        report['watchpoints_armed'] = [hx(a) for a in watch]
        print('Jetzt bitte einen Gegner besiegen und die EP erhalten. (Maximal 90 Sekunden.)', flush=True)
        for _ in range(4):
            event = gdb.run(90)
            if not event.startswith(('T', 'S')):
                raise ValueError('Spielprozess nicht mehr angehalten')
            evidence = capture(gdb, event, watch)
            report['events'].append(evidence)
            if int(evidence['pc'], 16) == HOOK and getter:
                # Restore the original instruction, then resume normally.
                gdb.remove(1, HOOK)
                getter = False
                if not watch:
                    break
                gdb.step()
                continue
            # The first watchpoint stop is useful even if the award has not
            # yet committed; do not keep pausing the user's battle.
            break
        report['status'] = 'captured'
    except (OSError, ValueError, struct.error) as error:
        report['status'] = 'partial'
        report['error'] = str(error)
        print(f'Diagnose teilweise abgeschlossen: {error}')
        status = 1
    except KeyboardInterrupt:
        report['status'] = 'cancelled'
        status = 1
    finally:
        if rpc:
            rpc.close()
        if gdb:
            gdb.close()
    try:
        print(f'\nBitte diese kleine Textdatei im Chat hochladen:\n{save_report(report)}')
    except OSError as error:
        print(error)
        print(json.dumps(report, indent=2))
    print('GDB Stub danach wieder ausschalten.')
    if not args.no_pause:
        try:
            input('Enter zum Schliessen ...')
        except (EOFError, KeyboardInterrupt):
            pass
    return status


if __name__ == '__main__':
    sys.exit(main())
