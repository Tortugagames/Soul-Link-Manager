import tempfile
import unittest
from pathlib import Path
import core
import updater
from lobbies import _write
from v5_runtime import Runtime


class LobbyUpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.host = Runtime(self.root / "host-data")
        self.guest = Runtime(self.root / "guest-data")
        self.addCleanup(lambda: self.host.close())
        self.addCleanup(lambda: self.guest.close())

    def seed_state(self):
        state = core.fresh(7)
        state["badges"] = [3, 4]
        state["seeded"] = [True, True]
        state["pairs"] = [dict(area="Route 2", status="Tot", mons=["A", "B"],
                              ids=["a"*24, "b"*24], cause="Test", death_player=1)]
        return state

    def test_program_swap_and_both_restarts_preserve_lobby(self):
        row = self.host.store.create("Persistent", self.seed_state())
        lobby_id = row["id"]
        self.host.host(lobby_id, "Host", address=("127.0.0.1", 0))
        port = self.host.server.server_port
        endpoint = "http://127.0.0.1:" + str(port)
        self.guest.join(endpoint, "Guest", invite=row["invite"])
        self.host.remember_resume(lobby_id)
        self.guest.remember_resume(lobby_id)
        before = self.host.store.load(lobby_id)
        member = before["member"]
        token = before["state"]["run_token"]

        # Same program-only swap used by the real updater; lobby files are
        # deliberately outside app/ and must remain byte-identical.
        install = self.root / "program"
        old = install / "app"
        new = install / "work" / "new_app"
        old.mkdir(parents=True)
        new.mkdir(parents=True)
        (old / "manager.py").write_text("old", encoding="utf-8")
        (new / "manager.py").write_text("new", encoding="utf-8")
        files = {p: p.read_bytes() for rt in (self.host, self.guest)
                 for p in rt.root.rglob("*.json")}
        updater.swap(install, install / "work")
        self.assertEqual((old / "manager.py").read_text(encoding="utf-8"), "new")
        for p, data in files.items():
            self.assertEqual(p.read_bytes(), data)

        self.guest.close()
        self.host.close()
        self.host = Runtime(self.root / "host-data")
        self.guest = Runtime(self.root / "guest-data")
        self.assertEqual(self.host.resume_request()["id"], lobby_id)
        self.assertEqual(self.guest.resume_request()["id"], lobby_id)
        self.host.host(lobby_id, "Host", address=("127.0.0.1", 0))
        endpoint = "http://127.0.0.1:" + str(self.host.server.server_port)
        joined = self.guest.join(endpoint, "Guest", lobby_id=lobby_id)
        self.assertEqual(joined["state"]["run"], 7)
        self.assertEqual(joined["state"]["run_token"], token)
        self.assertEqual(joined["state"]["pairs"], before["state"]["pairs"])
        self.assertEqual(joined["state"]["badges"], [3, 4])
        self.assertEqual(self.host.store.load(lobby_id)["member"], member)
        self.assertEqual(joined["state"]["live"], [None, None])
        self.assertFalse(joined["ready"])
        self.host.clear_resume(lobby_id)
        self.guest.clear_resume(lobby_id)
        self.assertIsNone(self.host.resume_request())
        self.assertIsNone(self.guest.resume_request())

    def test_update_marker_does_not_change_other_lobby(self):
        a = self.host.create("A", "Host")
        b = self.host.create("B", "Host")
        self.host.remember_resume(a["id"])
        self.host.clear_resume(b["id"])
        self.assertEqual(self.host.resume_request()["id"], a["id"])
        self.host.delete(b["id"])
        self.assertEqual(self.host.resume_request()["id"], a["id"])

    def test_failed_update_rollback_preserves_lobby_record(self):
        a = self.host.create("A", "Host")
        self.host.remember_resume(a["id"])
        before = self.host.record(a["id"])
        install = self.root / "rollback"
        old = install / "app"
        new = install / "work" / "new_app"
        old.mkdir(parents=True)
        new.mkdir(parents=True)
        (old / "manager.py").write_text("old", encoding="utf-8")
        (new / "manager.py").write_text("new", encoding="utf-8")
        updater.swap(install, install / "work")
        updater.rollback(install, install / "work")
        self.assertEqual((old / "manager.py").read_text(encoding="utf-8"), "old")
        self.assertEqual(self.host.record(a["id"]), before)
        self.assertEqual(self.host.resume_request()["id"], a["id"])
