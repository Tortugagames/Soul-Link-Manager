import copy
import tempfile
import unittest
from pathlib import Path
import core
from lobbies import LobbyStore, fresh_view, start_seed_job, seed_report, commit_seed_job


class PersistentLobbyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.host = LobbyStore(root / "host")
        self.guest = LobbyStore(root / "guest")
        self.other = LobbyStore(root / "other")
        self.state = core.fresh(4)
        self.state["rev"] = 9
        self.state["connected"] = [True, True]
        self.state["game"] = [True, True]
        self.state["seeded"] = [True, True]
        self.state["badges"] = [3, 2]
        self.state["pairs"] = [
            dict(area="Route 2", mons=["A", "B"], ids=["a", "b"], status="Tot", cause="KO", death_player=1),
            dict(area="Route 3", mons=["C", "D"], ids=["c", "d"], status="Team"),
        ]
        self.state["observations"] = [{"a": {"source": "live", "ko_seen": True}}, {}]
        self.state["live"] = [{"mons": [{"id": "c"}]}, {"mons": [{"id": "d"}]}]
        self.record = self.host.create("Playthrough", self.state)

    def test_restart_preserves_run_and_death_but_not_presence(self):
        saved = LobbyStore(self.host.root).load(self.record["id"])["state"]
        self.assertEqual(saved["run"], 4)
        self.assertEqual(saved["badges"], [3, 2])
        self.assertEqual(saved["pairs"], self.state["pairs"])
        self.assertEqual(saved["connected"], [False, False])
        self.assertEqual(saved["live"], [None, None])
        self.assertEqual(saved["observations"][0]["a"]["source"], "offline")
        self.assertTrue(saved["observations"][0]["a"]["ko_seen"])
        self.assertEqual(self.state["connected"], [True, True])

    def test_membership_and_guest_cache(self):
        g = self.guest.identity()
        h = self.host.claim(self.record["id"], self.record["invite"], g["id"], g["secret"])
        self.host.claim(h["id"], "", g["id"], g["secret"])
        other = self.other.identity()
        with self.assertRaises(PermissionError):
            self.host.claim(h["id"], h["invite"], other["id"], other["secret"])
        public = self.host.public(h)
        self.assertNotIn("invite", public)
        self.assertNotIn("member", public)
        cached = self.guest.cache_guest(public, "http://host:8765")
        self.assertEqual(cached["role"], "guest")
        self.assertEqual(cached["state"]["run"], 4)
        with self.assertRaises(PermissionError):
            self.guest.delete(h["id"])

    def test_isolation_and_tombstone(self):
        second = self.host.create("Second", core.fresh())
        self.host.delete(self.record["id"])
        with self.assertRaises(FileNotFoundError):
            self.host.load(self.record["id"])
        with self.assertRaises(ValueError):
            self.host.save(self.record)
        self.assertEqual([x["id"] for x in self.host.list()], [second["id"]])

    def test_atomic_backup_recovery_and_stale_revision(self):
        row = copy.deepcopy(self.record)
        row["state"]["rev"] += 1
        self.host.save(row)
        with self.assertRaises(ValueError):
            self.host.save(self.record)
        primary, backup, deleted = self.host._paths(row["id"])
        primary.write_text("corrupt", encoding="utf-8")
        self.assertEqual(self.host.load(row["id"])["state"]["rev"], 9)

    def test_fresh_projection_retains_death_and_waits_for_both(self):
        state = copy.deepcopy(self.state)
        self.assertEqual(len(fresh_view(state)["pairs"]), 2)
        state["live"][1] = None
        self.assertEqual([x["area"] for x in fresh_view(state)["pairs"]], ["Route 2"])
        state["live"][1] = {"mons": []}
        self.assertEqual(len(fresh_view(state)["pairs"]), 1)
        self.assertEqual(len(state["pairs"]), 2)


class SharedSeedTests(unittest.TestCase):
    def setUp(self):
        self.state = core.fresh(4)
        self.state["connected"] = [True, True]
        self.state["badges"] = [3, 4]
        self.state["pairs"] = [{"status": "Tot"}]

    def test_gate_requires_closed_games_and_both_connected(self):
        for connected, game in [([True, False], [False, False]), ([True, True], [False, True])]:
            self.state["connected"], self.state["game"] = connected, game
            with self.assertRaises(ValueError):
                start_seed_job(self.state)

    def test_failure_does_not_change_old_run(self):
        old = copy.deepcopy(self.state)
        job = seed_report(start_seed_job(self.state), 0, "prepared")
        job = seed_report(job, 1, "failed", "Randomizer failed")
        self.assertEqual(job["phase"], "rollback")
        with self.assertRaises(ValueError):
            commit_seed_job(self.state, job)
        self.assertEqual(self.state, old)

    def test_two_phase_success_and_no_duplicate_run(self):
        job = start_seed_job(self.state)
        job = seed_report(job, 0, "prepared")
        with self.assertRaises(ValueError):
            seed_report(job, 0, "installed")
        job = seed_report(job, 1, "prepared")
        job = seed_report(job, 0, "installed")
        with self.assertRaises(ValueError):
            commit_seed_job(self.state, job)
        job = seed_report(job, 1, "installed")
        new = commit_seed_job(self.state, job)
        self.assertEqual(new["run"], 5)
        self.assertEqual(new["pairs"], [])
        self.assertEqual(new["badges"], [0, 0])
        self.assertEqual(new["seeded"], [True, True])
        with self.assertRaises(ValueError):
            commit_seed_job(new, job)

    def test_first_seed_remains_run_one(self):
        state = core.fresh()
        state["connected"] = [True, True]
        job = start_seed_job(state)
        for p in (0, 1): job = seed_report(job, p, "prepared")
        for p in (0, 1): job = seed_report(job, p, "installed")
        self.assertEqual(commit_seed_job(state, job)["run"], 1)


class LobbyDeathStatisticsTests(unittest.TestCase):
    def commit(self, state):
        state["connected"] = [True, True]
        state["game"] = [False, False]
        job = start_seed_job(state)
        for phase in ("prepared", "installed"):
            for p in (0,1): job = seed_report(job,p,phase)
        return commit_seed_job(state,job)

    def test_existing_lobby_and_multiple_runs(self):
        state = core.fresh(3)
        state.pop("archived_deaths"); state.pop("death_stats_from")
        state["seeded"] = [True, True]
        state["pairs"] = [dict(mons=["A","B"],status="Tot",death_player=1),
                          dict(mons=["C","D"],status="Tot",death_player=0),
                          dict(mons=["E","F"],status="Tot",death_player=None),
                          dict(mons=["G",""],status="Tot",death_player=0),
                          dict(mons=["H","I"],status="Box",death_player=None)]
        self.assertEqual(core.death_statistics(state), ([1,1,1],[1,1,1]))
        new = self.commit(state)
        self.assertEqual(new["death_stats_from"],3)
        self.assertEqual(core.death_statistics(new), ([1,1,1],[0,0,0]))
        self.assertEqual(new["pairs"],[])
        new["pairs"] = [dict(mons=["J","K"],status="Tot",death_player=1)]
        self.assertEqual(core.death_statistics(new), ([1,2,1],[0,1,0]))
        later = self.commit(new)
        self.assertEqual(core.death_statistics(later), ([1,2,1],[0,0,0]))
        self.assertEqual(later["death_stats_from"],3)
        self.assertEqual(core.death_statistics(core.fresh()), ([0,0,0],[0,0,0]))

    def test_corrected_auto_death_not_archived(self):
        state = core.fresh()
        state["seeded"] = [True, True]
        state["pairs"] = [dict(mons=["A","B"],status="Tot",death_player=0,cause="K. o. automatisch erkannt")]
        state = core.apply(state,dict(kind="correct_death",player=0,index=0))
        self.assertEqual(core.death_statistics(self.commit(state)),([0,0,0],[0,0,0]))

    def test_failed_seed_preserves_statistics(self):
        state=core.fresh()
        state["connected"]=[True,True]
        state["pairs"]=[dict(mons=["A","B"],status="Tot",death_player=0)]
        before=copy.deepcopy(state)
        job=seed_report(start_seed_job(state),0,"failed")
        with self.assertRaises(ValueError):commit_seed_job(state,job)
        self.assertEqual(state,before)
        self.assertEqual(core.death_statistics(state),([1,0,0],[1,0,0]))
