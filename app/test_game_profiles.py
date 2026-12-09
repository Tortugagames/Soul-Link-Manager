import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import engine
from game_profiles import GameProfiles, LOCAL
from lobbies import new_id
from seed_transaction import _tree_signature


class GameProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / "output"
        self.output.mkdir()
        self.parent = self.root / "sdmc" / "title" / "00040000"
        self.target = self.parent / engine.TITLE_FOLDER
        self.target.mkdir(parents=True)
        (self.target / "main").write_bytes(b"standalone save")
        self.other = self.parent / "00055d00"
        self.other.mkdir()
        (self.other / "main").write_bytes(b"other title")
        self.cfg = dict(output=str(self.output), saveParent=str(self.parent))
        self.profiles = GameProfiles(self.root / "profiles", closed=lambda c: None)
        self.a, self.b = new_id(), new_id()
        self.preview = patch.object(engine, "PREVIEW", False)
        self.preview.start()
        self.addCleanup(self.preview.stop)

    def rom(self, path):
        data = bytearray(0x200)
        data[0x100:0x104] = b"NCCH"
        struct.pack_into("<Q", data, 0x118, engine.TITLE)
        path.write_bytes(data)

    def write_save(self, value):
        self.target.mkdir(exist_ok=True)
        (self.target / "main").write_bytes(value)

    def test_three_playthroughs_do_not_overwrite_each_other(self):
        a = self.profiles.activate(self.a, self.cfg)
        self.assertFalse(self.target.exists())
        self.write_save(b"A")
        b = self.profiles.activate(self.b, self.cfg)
        self.assertNotEqual(a["output"], b["output"])
        self.assertFalse(self.target.exists())
        self.write_save(b"B")
        self.profiles.activate(self.a, self.cfg)
        self.assertEqual((self.target / "main").read_bytes(), b"A")
        self.profiles.activate(LOCAL, self.cfg)
        self.assertEqual((self.target / "main").read_bytes(), b"standalone save")
        self.profiles.activate(self.b, self.cfg)
        self.assertEqual((self.target / "main").read_bytes(), b"B")
        self.assertEqual((self.other / "main").read_bytes(), b"other title")

    def test_resume_same_slot_while_game_open_but_refuse_switch(self):
        self.profiles.activate(self.a, self.cfg)
        self.write_save(b"A")
        def running(c):
            raise RuntimeError("Azahar offen")
        reopened = GameProfiles(self.profiles.root, closed=running)
        self.assertEqual(reopened.activate(self.a, self.cfg)["output"], self.profiles.config(self.a, self.cfg)["output"])
        with self.assertRaises(RuntimeError):
            reopened.activate(self.b, self.cfg)
        self.assertEqual((self.target / "main").read_bytes(), b"A")

    def test_recover_after_parking_old_archive(self):
        self.profiles.activate(self.a, self.cfg)
        self.write_save(b"A")
        self.profiles.activate(LOCAL, self.cfg)
        root, active, journal, slots = self.profiles._paths(self.parent.resolve())
        old, new = _tree_signature(self.target), _tree_signature(slots / self.a)
        from lobbies import _write
        _write(journal, {"from": LOCAL, "to": self.a, "saveParent": str(self.parent.resolve()), "old": old, "new": new})
        os.replace(self.target, slots / LOCAL)
        reopened = GameProfiles(self.profiles.root, closed=lambda c: None)
        reopened.activate(self.a, self.cfg)
        self.assertEqual((self.target / "main").read_bytes(), b"A")
        self.assertEqual((slots / LOCAL / "main").read_bytes(), b"standalone save")
        self.assertFalse(journal.exists())

    def test_pending_seed_job_blocks_switch(self):
        self.profiles.activate(self.a, self.cfg)
        self.write_save(b"A")
        from lobbies import _write
        _write(self.profiles.root / self.a / "seed-jobs" / (new_id() + ".json"), {"phase": "installed"})
        with self.assertRaises(ValueError):
            self.profiles.activate(self.b, self.cfg)
        self.assertEqual((self.target / "main").read_bytes(), b"A")

    def test_existing_seed_adoption_copies_then_isolates(self):
        self.rom(self.output / engine.DEST)
        self.profiles.adopt_existing(self.a, self.cfg)
        cfg = self.profiles.activate(self.a, self.cfg)
        self.assertEqual((self.target / "main").read_bytes(), b"standalone save")
        self.assertTrue((self.output / engine.DEST).is_file())
        self.profiles.mark_seed(self.a, self.cfg, "run-token")
        self.assertTrue(self.profiles.seed_exists(self.a, self.cfg, "run-token"))
        self.assertFalse(self.profiles.seed_exists(self.a, self.cfg, "wrong-run"))
        (self.target / "main").write_bytes(b"A changes")
        self.profiles.activate(LOCAL, self.cfg)
        self.assertEqual((self.target / "main").read_bytes(), b"standalone save")
        self.profiles.activate(self.a, self.cfg)
        (Path(cfg["output"]) / engine.DEST).write_bytes(b"wrong ROM")
        self.assertFalse(self.profiles.seed_exists(self.a, self.cfg, "run-token"))

    def test_mismatched_paths_refuse_automatic_rebind(self):
        self.profiles.activate(self.a, self.cfg)
        other = self.root / "other-output"
        other.mkdir()
        with self.assertRaises(ValueError):
            self.profiles.activate(self.a, dict(self.cfg, output=str(other)))
