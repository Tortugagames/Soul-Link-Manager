import unittest
from levelcap_policy import CAPS, cap_for_progress, clamp_experience_gain


class LevelCapTests(unittest.TestCase):
    def test_badges(self):
        for count, cap in enumerate(CAPS[:9]):
            self.assertEqual(cap_for_progress((1 << count) - 1), cap)
        self.assertEqual(cap_for_progress(0b10101010), 37)

    def test_two_independent_players(self):
        self.assertEqual(cap_for_progress(0), 12)
        self.assertEqual(cap_for_progress(3), 32)

    def test_league(self):
        self.assertEqual(cap_for_progress(0xff), 65)
        self.assertEqual(cap_for_progress(0xff, elite_four_defeated=True), 68)
        self.assertEqual(cap_for_progress(0xff, champion_defeated=True), 100)

    def test_gain_under_cap(self):
        self.assertEqual(clamp_experience_gain(200, 100, 500), 100)

    def test_exact_threshold(self):
        self.assertEqual(clamp_experience_gain(450, 50, 500), 50)
        self.assertEqual(clamp_experience_gain(500, 300, 500), 0)

    def test_clamp_large_xp_and_no_banking(self):
        exp = 450
        exp += clamp_experience_gain(exp, 1_000_000, 500)
        self.assertEqual(exp, 500)
        for _ in range(10):
            exp += clamp_experience_gain(exp, 10_000, 500)
        self.assertEqual(exp, 500)
        exp += clamp_experience_gain(exp, 7, 1000)
        self.assertEqual(exp, 507)

    def test_no_unsigned_overflow(self):
        self.assertEqual(clamp_experience_gain(0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFF), 1)

    def test_no_forced_delevelling(self):
        self.assertEqual(clamp_experience_gain(800, 200, 500), 0)

    def test_invalid_inputs(self):
        for args in [(-1, 1, 5), (1, -1, 5), (1, 1, -5), (True, 1, 5)]:
            with self.assertRaises(ValueError):
                clamp_experience_gain(*args)
        with self.assertRaises(ValueError):
            cap_for_progress(256)


if __name__ == '__main__':
    unittest.main()
