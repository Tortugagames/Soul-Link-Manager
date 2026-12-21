import importlib.util
import pathlib
import struct
import unittest

spec = importlib.util.spec_from_file_location('trace', pathlib.Path(__file__).with_name('levelcap_trace.py'))
t = importlib.util.module_from_spec(spec)
spec.loader.exec_module(t)


class Sock:
    def __init__(self, chunks):
        self.chunks = list(chunks)
        self.sent = []
    def recv(self, _):
        return self.chunks.pop(0)
    def sendall(self, packet):
        self.sent.append(packet)
    def settimeout(self, _):
        pass


def pkt(s):
    b = s.encode()
    return b'$'+b+b'#'+f'{sum(b)&255:02x}'.encode()


def mon(xp):
    raw = bytearray(232)
    body = bytearray(224)
    struct.pack_into('<H', body, 0, 25)
    struct.pack_into('<I', body, 8, xp)
    struct.pack_into('<H', raw, 6, sum(struct.unpack('<112H', body)) & 0xFFFF)
    raw[8:] = t.crypt(body, 0)
    return bytes(raw)


class FakeRPC:
    def __init__(self):
        self.data = bytearray(0x8000)
        self.addr = t.TABLE_REFS[0]
        struct.pack_into('<II', self.data, self.addr - 0x081F8000, 0x08201000, 0x08202000)
    def read(self, addr, length):
        if addr == t.PARTY:
            return mon(12345)
        if addr == t.PARTY+t.STRIDE:
            return mon(23456)
        if addr == 0x08201008:
            return struct.pack('<I', 12345)
        if addr == 0x08202008:
            return struct.pack('<I', 23456)
        if 0x081F8000 <= addr < 0x08200000:
            return self.data[addr-0x081F8000:addr-0x081F8000+length]
        raise ValueError('bad read')


class TestTrace(unittest.TestCase):
    def make_gdb(self, chunks):
        g = t.GDB.__new__(t.GDB)
        g.sock = Sock(chunks)
        g.buf = bytearray()
        g.breakpoints = []
        g.running = False
        return g

    def test_fragmented_reply(self):
        g = self.make_gdb([b'+$', b'OK#', b'9a'])
        self.assertEqual(g.command('?'), 'OK')
        self.assertEqual(g.sock.sent, [pkt('?'), b'+'])

    def test_bad_checksum(self):
        g = self.make_gdb([b'$OK#00'])
        with self.assertRaises(ValueError):
            g.command('?')
        self.assertEqual(g.sock.sent[-1], b'-')

    def test_no_write_or_kill(self):
        for cmd in ('M1234,4:12345678', 'P0=00000000', 'k'):
            with self.assertRaises(ValueError):
                self.make_gdb([]).command(cmd)

    def test_party_xp(self):
        self.assertEqual(t.party_xp(mon(12345)), 12345)
        self.assertIsNone(t.party_xp(bytes(232)))

    def test_two_matching_party_members(self):
        self.assertEqual(t.battle_xp_candidates(FakeRPC()), [0x08201008])

    def test_wrong_second_value_rejected(self):
        class Wrong(FakeRPC):
            def read(self, addr, length):
                if addr == 0x08202008:
                    return struct.pack('<I', 23457)
                return super().read(addr, length)
        self.assertEqual(t.battle_xp_candidates(Wrong()), [])


if __name__ == '__main__':
    unittest.main()
