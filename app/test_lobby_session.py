import threading
import tempfile
import unittest
from pathlib import Path
import core
from lobbies import LobbyStore
from lobby_session import LobbySession, LobbyHTTPServer, LobbyClient


def mon(ident, name, species=25, hp=20):
    return dict(id=ident, species=species, name=name, location=12,
                origin="wild", party=True, hp=hp, maxhp=20, level=5, shiny=False)


def snap(*mons, badges=0):
    return dict(source="live", mons=list(mons), badges=badges)


class LobbyNetworkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.host = LobbyStore(root / "host")
        self.guest = LobbyStore(root / "guest")
        self.other = LobbyStore(root / "other")
        state = core.fresh(4)
        state["seeded"] = [True, True]
        self.record = self.host.create("Network", state)
        self.start_server()
        self.addCleanup(self.stop_server)
        self.client = LobbyClient(self.guest, self.endpoint)
        self.client.connect("Guest", invite=self.record["invite"])

    def start_server(self, port=0):
        self.session = LobbySession(self.host, self.record["id"])
        self.server = LobbyHTTPServer(("127.0.0.1", port), self.session)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
        self.thread.start()
        self.endpoint = "http://127.0.0.1:" + str(self.server.server_port)
        self.session.presence(0, True)

    def stop_server(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(2)
            self.server = None

    def host_action(self, kind, **kw):
        state = self.session.state
        return self.session.action(0, dict(kind=kind, rev=state["rev"], run_token=state["run_token"], **kw))

    def test_guest_auth_and_owner_only_actions(self):
        other = LobbyClient(self.other, self.endpoint)
        with self.assertRaises(ValueError):
            other.connect("Intruder", invite=self.record["invite"])
        with self.assertRaises(ValueError):
            self.client.action("reset")
        with self.assertRaises(ValueError):
            self.client._request("delete")
        self.assertEqual(self.session.state["run"], 4)
        self.assertEqual(self.guest.load(self.record["id"])["role"], "guest")

    def test_game_close_and_expiration_do_not_delete_lobby(self):
        self.session.presence(0, True, True, seed_exists=True)
        self.client.heartbeat(game=True, seed_exists=True)
        self.client.heartbeat(game=False, seed_exists=True)
        self.assertEqual(self.session.state["connected"], [True, True])
        self.assertEqual(self.session.state["game"], [True, False])
        self.session.expire(now=self.session.guest_seen + 9)
        self.assertFalse(self.session.state["connected"][1])
        self.assertEqual(self.host.load(self.record["id"])["state"]["run"], 4)
        self.client.heartbeat(game=True, seed_exists=True)
        self.assertTrue(self.session.state["connected"][1])

    def test_restart_requires_fresh_data_and_preserves_death(self):
        self.session.presence(0, True, True, seed_exists=True)
        self.client.heartbeat(game=True, seed_exists=True)
        self.host_action("snapshot", snapshot=snap(mon("a"*24, "Host"), badges=3))
        self.client.heartbeat(game=True, seed_exists=True)
        self.client.action("snapshot", snapshot=snap(mon("b"*24, "Guest"), badges=2))
        self.assertTrue(self.session.ready())
        self.assertEqual(len(self.session.state["pairs"]), 1)
        self.host_action("status", index=0, status="Tot", cause="Test")
        self.client.heartbeat(game=True, seed_exists=True)
        self.stop_server()
        self.start_server()
        self.client = LobbyClient(self.guest, self.endpoint)
        self.client.connect("Renamed", lobby_id=self.record["id"])
        self.assertEqual(self.session.state["run"], 4)
        self.assertEqual(self.session.state["pairs"][0]["status"], "Tot")
        self.assertFalse(self.session.ready())
        self.assertEqual(self.session.state["live"], [None, None])
        self.session.presence(0, True, True, seed_exists=True)
        self.client.heartbeat(game=True, seed_exists=True)
        self.host_action("snapshot", snapshot=snap(mon("a"*24, "Host"), badges=1))
        self.client.heartbeat(game=True, seed_exists=True)
        self.client.action("snapshot", snapshot=snap(mon("b"*24, "Guest"), badges=2))
        self.assertTrue(self.session.ready())
        self.assertEqual(self.session.state["badges"], [1, 2])
        self.assertEqual(self.session.state["pairs"][0]["status"], "Tot")
        self.assertEqual(self.session.state["players"][1], "Renamed")

    def test_death_totals_survive_seed_commit_and_guest_reconnect(self):
        self.session.presence(0, True, True, seed_exists=True)
        self.client.heartbeat(game=True, seed_exists=True)
        self.host_action("snapshot", snapshot=snap(mon("a"*24,"Host")))
        self.client.heartbeat(game=True, seed_exists=True)
        self.client.action("snapshot", snapshot=snap(mon("b"*24,"Guest")))
        self.client.action("status", index=0, status="Tot", cause="Test")
        self.session.presence(0, True, False, seed_exists=True)
        self.client.heartbeat(game=False,seed_exists=True)
        job=self.session.begin_seed()["seed_job"]
        for phase in ("prepared","installed"):
            self.session.report_seed(0,job["id"],phase)
            env=self.client.report_seed(job["id"],phase)
        self.assertEqual(core.death_statistics(env["state"]),([0,1,0],[0,0,0]))
        self.client.report_seed(job["id"],"installed")
        self.stop_server()
        self.start_server()
        self.client=LobbyClient(self.guest,self.endpoint)
        env=self.client.connect("Renamed",lobby_id=self.record["id"])
        self.assertEqual(core.death_statistics(env["state"]),([0,1,0],[0,0,0]))
        self.assertEqual(core.death_statistics(self.guest.load(self.record["id"])["state"]),([0,1,0],[0,0,0]))
        self.assertEqual(core.death_statistics(self.host.load(self.record["id"])["state"]),([0,1,0],[0,0,0]))

    def test_joint_seed_and_idempotent_reports(self):
        job = self.session.begin_seed()["seed_job"]
        self.session.report_seed(0, job["id"], "prepared")
        self.client.report_seed(job["id"], "prepared")
        self.session.report_seed(0, job["id"], "installed")
        self.client.report_seed(job["id"], "installed")
        self.assertEqual(self.session.state["run"], 5)
        self.client.report_seed(job["id"], "installed")
        self.assertEqual(self.session.state["run"], 5)
        self.assertEqual(self.host.load(self.record["id"])["seed_job"]["phase"], "done")
        self.assertEqual(self.host.load(self.record["id"])["state"]["run"], 5)

    def test_joint_failure_retains_run_until_rollback(self):
        job = self.session.begin_seed()["seed_job"]
        self.session.report_seed(0, job["id"], "prepared")
        self.client.report_seed(job["id"], "failed", "test")
        with self.assertRaises(ValueError):
            self.session.begin_seed()
        self.session.report_seed(0, job["id"], "rolled_back")
        self.client.report_seed(job["id"], "rolled_back")
        self.assertEqual(self.session.state["run"], 4)
        self.assertEqual(self.session.record["seed_job"]["phase"], "aborted")

    def test_deleted_lobby_notification_removes_guest_cache(self):
        self.session.delete()
        with self.assertRaises(FileNotFoundError):
            self.client.heartbeat()
        self.assertFalse(self.client.connected)
        with self.assertRaises(FileNotFoundError):
            self.guest.load(self.record["id"])
        with self.assertRaises(FileNotFoundError):
            self.host.load(self.record["id"])

    def test_uncertain_live_sample_clears_readiness_without_disconnect(self):
        self.session.presence(0, True, True, seed_exists=True)
        self.client.heartbeat(game=True, seed_exists=True)
        self.host_action("snapshot", snapshot=snap(mon("a"*24, "Host")))
        self.client.heartbeat(game=True, seed_exists=True)
        self.client.action("snapshot", snapshot=snap(mon("b"*24, "Guest")))
        self.assertTrue(self.session.ready())
        self.client.heartbeat(game=True, seed_exists=True, fresh=False)
        self.assertEqual(self.session.state["connected"], [True, True])
        self.assertEqual(self.session.state["game"], [True, True])
        self.assertIsNone(self.session.state["live"][1])
        self.assertFalse(self.session.ready())
        self.assertEqual(len(self.session.state["pairs"]), 1)
        self.client.heartbeat(game=True, seed_exists=True, fresh=True)
        self.client.action("snapshot", snapshot=snap(mon("b"*24, "Guest")))
        self.assertTrue(self.session.ready())

    def test_offline_deleted_guest_can_receive_notice_from_next_lobby(self):
        old = self.record["id"]
        self.client.heartbeat(connected=False)
        self.session.delete()
        self.stop_server()
        self.record = self.host.create("Next", core.fresh())
        self.start_server()
        guest = LobbyClient(self.guest, self.endpoint)
        with self.assertRaises(FileNotFoundError):
            guest.connect("Guest", lobby_id=old)
        with self.assertRaises(FileNotFoundError):
            self.guest.load(old)
        self.assertEqual(self.session.state["connected"], [True, False])

    def test_changed_run_reconnect_does_not_claim_old_seed_or_game(self):
        old = self.client.latest["state"]["run_token"]
        job = self.session.begin_seed()["seed_job"]
        for p in (0, 1):
            self.session.report_seed(p, job["id"], "prepared")
        for p in (0, 1):
            self.session.report_seed(p, job["id"], "installed")
        self.stop_server()
        self.start_server()
        self.client.endpoint = self.endpoint
        env = self.client.heartbeat(game=True, seed_exists=True, fresh=True)
        self.assertNotEqual(env["state"]["run_token"], old)
        self.assertFalse(env["state"]["game"][1])
        self.assertFalse(env["state"]["seed_exists"][1])
