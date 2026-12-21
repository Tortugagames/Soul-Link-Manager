import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import engine
from lobbies import new_id
from seed_transaction import SeedTransaction


class SeedTransactionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / "output"
        self.output.mkdir()
        self.dest = self.output / engine.DEST
        self.dest.write_bytes(b"old ROM")
        self.parent = self.root / "title" / "00040000"
        self.target = self.parent / engine.TITLE_FOLDER
        self.target.mkdir(parents=True)
        (self.target / "main").write_bytes(b"old save")
        self.other = self.parent / "00055d00"
        self.other.mkdir()
        (self.other / "main").write_bytes(b"other save")
        self.cfg = dict(jar=str(self.root / "PokeRandoZX.jar"), rom=str(self.root / "Pokemon Y.cxi"),
                        settings=str(self.root / "test.rnqs"), java=str(self.root / "java.exe"),
                        azahar=str(self.root / "azahar.exe"), output=str(self.output), saveParent=str(self.parent))
        for key in ("jar", "settings", "java", "azahar"):
            Path(self.cfg[key]).write_bytes(b"test")
        self.write_rom(Path(self.cfg["rom"]))
        self.lobby, self.job = new_id(), new_id()
        self.patch = patch.object(engine, "PREVIEW", False)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def write_rom(self, path):
        data = bytearray(0x200)
        data[0x100:0x104] = b"NCCH"
        struct.pack_into("<Q", data, 0x118, engine.TITLE)
        path.write_bytes(data + bytes(1048576))

    def runner(self, args, **kwargs):
        self.write_rom(Path(args[args.index("-o") + 1]))
        return subprocess.CompletedProcess(args, 0)

    def transaction(self, runner=None):
        return SeedTransaction(self.root / "journals", self.lobby, self.job, self.cfg,
                               closed=lambda c: None, runner=runner or self.runner)

    def assert_old(self):
        self.assertEqual(self.dest.read_bytes(), b"old ROM")
        self.assertEqual((self.target / "main").read_bytes(), b"old save")
        self.assertEqual((self.other / "main").read_bytes(), b"other save")

    def test_prepare_does_not_touch_real_rom_or_save(self):
        tx = self.transaction()
        self.assertEqual(tx.prepare()["phase"], "prepared")
        self.assert_old()
        self.assertEqual(engine.program_id(tx.new_rom), engine.TITLE)
        self.assertEqual(self.transaction().prepare()["phase"], "prepared")

    def test_levelcap_prepare_success_is_staged_and_rollback_safe(self):
        self.cfg["level_cap"]=True
        def cap(source,destination):
            self.assert_old()
            destination.write_bytes(source.read_bytes()+b"cap")
        with patch("levelcap.build_experimental_copy",side_effect=cap):
            tx=self.transaction()
            self.assertEqual(tx.prepare()["phase"],"prepared")
        self.assert_old()
        self.assertTrue(tx.new_rom.read_bytes().endswith(b"cap"))
        tx.install()
        self.assertTrue(self.dest.read_bytes().endswith(b"cap"))
        tx.rollback()
        self.assert_old()

    def test_unsupported_levelcap_seed_keeps_existing_run(self):
        self.cfg["level_cap"]=True
        with patch("levelcap.build_experimental_copy",side_effect=ValueError("incompatible fingerprint")):
            with self.assertRaisesRegex(RuntimeError,"Level-Cap"):
                self.transaction().prepare()
        self.assert_old()
        self.transaction().rollback()
        self.assert_old()

    def test_failed_prepare_and_rollback_preserve_old_data(self):
        tx = self.transaction(lambda args, **kw: subprocess.CompletedProcess(args, 1))
        with self.assertRaises(RuntimeError):
            tx.prepare()
        self.assert_old()
        self.assertEqual(self.transaction().rollback()["phase"], "rolled_back")
        self.assert_old()
        self.assertFalse(tx.rom_work.exists())

    def test_install_then_restart_rollback(self):
        tx = self.transaction()
        tx.prepare()
        tx.install()
        self.assertEqual(engine.program_id(self.dest), engine.TITLE)
        self.assertFalse(self.target.exists())
        self.assertEqual(tx.old_rom.read_bytes(), b"old ROM")
        self.assertEqual((tx.old_save / "main").read_bytes(), b"old save")
        self.assertEqual(self.transaction().rollback()["phase"], "rolled_back")
        self.assert_old()
        self.assertFalse(tx.old_rom.exists())

    def test_interruption_after_rom_backup_is_recoverable(self):
        tx = self.transaction()
        record = tx.prepare()
        tx._save(record, "installing")
        os.replace(tx.dest, tx.old_rom)
        self.assertFalse(self.dest.exists())
        self.transaction().rollback()
        self.assert_old()

    def test_commit_cleans_backups_only_after_confirmation(self):
        tx = self.transaction()
        tx.prepare()
        with self.assertRaises(ValueError):
            tx.commit("confirmed")
        tx.install()
        self.assertTrue(tx.old_rom.exists())
        self.assertEqual(self.transaction().commit("confirmed")["phase"], "committed")
        self.assertEqual(engine.program_id(self.dest), engine.TITLE)
        self.assertFalse(tx.rom_work.exists())
        with self.assertRaises(ValueError):
            tx.rollback()
        self.assertEqual((self.other / "main").read_bytes(), b"other save")

    def test_changed_save_rejects_install(self):
        tx = self.transaction()
        tx.prepare()
        (self.target / "main").write_bytes(b"changed save")
        with self.assertRaises(ValueError):
            tx.install()
        self.assertEqual(self.dest.read_bytes(), b"old ROM")
        tx.rollback()
        self.assertEqual((self.target / "main").read_bytes(), b"changed save")

    def test_unexpected_post_install_save_is_not_destroyed(self):
        tx = self.transaction()
        tx.prepare()
        tx.install()
        self.target.mkdir()
        (self.target / "main").write_bytes(b"new external save")
        with self.assertRaises(ValueError):
            tx.rollback()
        self.assertEqual((self.target / "main").read_bytes(), b"new external save")
        self.assertEqual((tx.old_save / "main").read_bytes(), b"old save")
