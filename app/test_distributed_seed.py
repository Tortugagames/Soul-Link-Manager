from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import core
import engine
from lobbies import LobbyStore
from lobby_session import LobbySession
from game_profiles import GameProfiles
from seed_participant import SeedParticipant


def rom(path):
    data = bytearray(0x200)
    data[0x100:0x104] = b"NCCH"
    struct.pack_into("<Q", data, 0x118, engine.TITLE)
    path.write_bytes(data + bytes(1048576))


def runner(args, **kw):
    rom(Path(args[args.index("-o") + 1]))
    return subprocess.CompletedProcess(args, 0)


class DistributedSeedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.host = LobbyStore(self.root / "host")
        state = core.fresh(4)
        state["seeded"] = [True, True]
        state["badges"] = [2, 3]
        state["pairs"] = [dict(area="Route 2", status="Tot", mons=["A", "B"])]
        self.record = self.host.create("Playthrough", state)
        self.session = LobbySession(self.host, self.record["id"])
        self.session.presence(0, True)
        self.session.presence(1, True)
        self.preview = patch.object(engine, "PREVIEW", False)
        self.preview.start()
        self.addCleanup(self.preview.stop)
        self.players = [self.make_player(i) for i in range(2)]

    def make_player(self, i):
        root = self.root / ("pc" + str(i))
        root.mkdir()
        parent = root / "title" / "00040000"
        parent.mkdir(parents=True)
        output = root / "output"
        output.mkdir()
        cfg = dict(jar=str(root / "PokeRandoZX.jar"), rom=str(root / "Pokemon Y.cxi"),
                   settings=str(root / "test.rnqs"), java=str(root / "java.exe"),
                   azahar=str(root / "azahar.exe"), output=str(output), saveParent=str(parent))
        for key in ("jar", "settings", "java", "azahar"):
            Path(cfg[key]).write_bytes(b"test")
        rom(Path(cfg["rom"]))
        profiles = GameProfiles(root / "lobbies", closed=lambda c: None)
        active = profiles.activate(self.record["id"], cfg)
        dest = Path(active["output"]) / engine.DEST
        rom(dest)
        target = parent / engine.TITLE_FOLDER
        target.mkdir()
        (target / "main").write_bytes(("old " + str(i)).encode())
        profiles.mark_seed(self.record["id"], cfg, self.session.state["run_token"])
        return dict(cfg=cfg, profiles=profiles, agent=SeedParticipant(profiles, runner=runner, closed=lambda c: None),
                    dest=dest, target=target, original_rom=dest.read_bytes())

    def stage(self, i):
        player = self.players[i]
        report = player["agent"].step(self.session.envelope(), i, player["cfg"])
        if report and report["action"] in ("prepared", "installed", "failed", "rolled_back"):
            self.session.report_seed(i, report["job_id"], report["action"], "Lokaler Fehler" if report["action"] == "failed" else None)
        return report

    def assert_old(self):
        for i, p in enumerate(self.players):
            self.assertEqual(p["dest"].read_bytes(), p["original_rom"])
            self.assertEqual((p["target"] / "main").read_bytes(), ("old " + str(i)).encode())

    def test_two_pc_prepare_install_commit_and_launch(self):
        self.session.begin_seed()
        self.assertEqual(self.stage(0)["action"], "prepared")
        self.assert_old()
        self.assertEqual(self.stage(1)["action"], "prepared")
        self.assert_old()
        self.assertEqual(self.stage(0)["action"], "installed")
        self.assertEqual(self.session.state["run"], 4)
        self.assertEqual(self.session.state["pairs"][0]["status"], "Tot")
        self.assertEqual((self.players[1]["target"] / "main").read_bytes(), b"old 1")
        self.assertEqual(self.stage(1)["action"], "installed")
        self.assertEqual(self.session.state["run"], 5)
        self.assertEqual(self.session.state["pairs"], [])
        for i, p in enumerate(self.players):
            self.assertEqual(self.stage(i)["action"], "launch")
            self.assertIsNone(self.stage(i))
            self.assertTrue(p["profiles"].seed_exists(self.record["id"], p["cfg"], self.session.state["run_token"]))
            self.assertFalse(p["target"].exists())

    def test_guest_generation_failure_keeps_old_run_and_files(self):
        self.players[1]["agent"] = SeedParticipant(self.players[1]["profiles"],
            runner=lambda args, **kw: subprocess.CompletedProcess(args, 1), closed=lambda c: None)
        self.session.begin_seed()
        self.assertEqual(self.stage(0)["action"], "prepared")
        self.assertEqual(self.stage(1)["action"], "failed")
        self.assertEqual(self.session.record["seed_job"]["phase"], "rollback")
        self.assertEqual(self.stage(0)["action"], "rolled_back")
        self.assertEqual(self.stage(1)["action"], "rolled_back")
        self.assertEqual(self.session.state["run"], 4)
        self.assertEqual(self.session.state["badges"], [2, 3])
        self.assert_old()

    def test_failed_second_install_rolls_back_first_after_host_restart(self):
        self.session.begin_seed()
        self.stage(0)
        self.stage(1)
        self.stage(0)
        (self.players[1]["target"] / "main").write_bytes(b"external change")
        self.assertEqual(self.stage(1)["action"], "failed")
        self.session = LobbySession(self.host, self.record["id"])
        self.session.presence(0, True)
        self.session.presence(1, True)
        self.assertEqual(self.stage(0)["action"], "rolled_back")
        self.assertEqual(self.stage(1)["action"], "rolled_back")
        self.assertEqual(self.session.state["run"], 4)
        self.assertEqual((self.players[0]["target"] / "main").read_bytes(), b"old 0")
        self.assertEqual((self.players[1]["target"] / "main").read_bytes(), b"external change")
