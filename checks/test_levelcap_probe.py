import importlib.util
import pathlib
import struct
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('probe', pathlib.Path(__file__).with_name('levelcap_probe.py'))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class FakeRPC:
    def __init__(self, data, masks=(3, 7)):
        self.data = data
        self.masks = masks
        self.selected = False

    def select_y(self):
        self.selected = True

    def read(self, address, length):
        if not self.selected:
            raise AssertionError('target not selected')
        if address in p.BADGE_CANDIDATES:
            assert length == 1
            return bytes([self.masks[p.BADGE_CANDIDATES.index(address)]])
        assert length == p.PAGE
        assert p.START <= address < p.END
        return self.data[address-p.START:address-p.START+length]


class ProbeTests(unittest.TestCase):
    def code(self, offsets):
        data = bytearray(p.END - p.START)
        for offset in offsets:
            struct.pack_into('<I', data, offset, p.OPCODE)
        return bytes(data)

    def test_candidate_ranking_and_bounds(self):
        data = self.code([0, p.REFERENCE - p.START, len(self.code([]))-4])
        result = p.inspect_code(data)
        self.assertEqual(result['candidate_count'], 3)
        self.assertTrue(result['reference_instruction_matches'])
        self.assertEqual(result['candidates'][0]['address'], p.hx(p.REFERENCE))
        self.assertTrue(all(len(c['arm_words']) <= 2*p.CONTEXT_WORDS+1 for c in result['candidates']))

    def test_no_candidates_is_not_success_claim(self):
        result = p.inspect_code(self.code([]))
        self.assertEqual(result['candidate_count'], 0)
        self.assertFalse(result['contains_nonzero_data'])
        self.assertIn('Unverified', result['note'])

    def test_bounded_report(self):
        data = self.code(list(range(0, 100*4, 4)))
        result = p.inspect_code(data)
        self.assertEqual(result['candidate_count'], 100)
        self.assertEqual(len(result['candidates']), p.MAX_CANDIDATES)

    def test_badges_independent(self):
        result = p.diagnose(FakeRPC(self.code([0])), 2)
        self.assertTrue(result['badge_candidates'][p.hx(p.BADGE_CANDIDATES[0])]['matches_expected_count'])
        self.assertFalse(result['badge_candidates'][p.hx(p.BADGE_CANDIDATES[1])]['matches_expected_count'])
        self.assertFalse(result['contains_full_rom'])

    def test_never_overwrite_report(self):
        with tempfile.TemporaryDirectory() as td:
            a = p.save_report({'test': 1}, pathlib.Path(td))
            b = p.save_report({'test': 2}, pathlib.Path(td))
            self.assertNotEqual(a, b)
            self.assertIn('1', a.read_text())

    def test_read_only_request_guard(self):
        obj = p.ReadOnlyRPC.__new__(p.ReadOnlyRPC)
        with self.assertRaises(ValueError):
            obj.call(2, b'\0' * 8)
        with self.assertRaises(ValueError):
            obj.read(0x08CE1CE8, 232)
        with self.assertRaises(ValueError):
            obj.read(p.START, 4)


if __name__ == '__main__':
    unittest.main()
