from pathlib import Path
import tempfile
import unittest
from v5_simulator import Simulator


class SimulatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.sim = Simulator(self.root)
        self.sim.start()
        self.addCleanup(lambda: self.sim.close())
        self.sim.connect_bot()

    def test_seed_evolution_and_persistent_death(self):
        env = self.sim.seed()
        self.assertEqual(env["state"]["run"], 1)
        self.assertTrue(env["ready"])
        self.sim.event(0, "catch", species=25, name="Pikachu", area="Route 2")
        env = self.sim.event(1, "catch", species=4, name="Glumanda", area="Route 2")
        ident = env["state"]["live"][1]["mons"][0]["id"]
        env = self.sim.event(1, "evolve", species=5, name="Glutexo", ident=ident)
        self.assertEqual(env["state"]["pairs"][0]["mons"][1], "Glutexo")
        self.sim.event(1, "ko", ident=ident)
        self.sim.event(0, "badge")
        token, lobby_id = self.sim.token, self.sim.id
        self.sim.close()
        self.sim = Simulator(self.root)
        env = self.sim.start()
        self.assertEqual(self.sim.id, lobby_id)
        self.assertEqual(env["state"]["run_token"], token)
        self.assertEqual(env["state"]["pairs"][0]["status"], "Tot")
        self.assertFalse(env["ready"])
        self.sim.connect_bot()
        self.sim.game(0, True)
        env = self.sim.game(1, True)
        self.assertTrue(env["ready"])
        self.assertEqual(env["state"]["live"][1]["mons"][0]["species"], 5)
        self.assertEqual(env["state"]["badges"][0], 1)
        self.assertEqual(env["state"]["pairs"][0]["status"], "Tot")

    def test_failed_seed_and_restart_keep_run(self):
        self.sim.seed()
        self.sim.event(0, "catch", species=25, name="Pikachu", area="Route 2")
        self.sim.game(0, False)
        self.sim.game(1, False)
        token = self.sim.token
        self.sim.start_seed()
        self.sim.seed_step()
        env = self.sim.seed_step(fail_player=1)
        self.assertEqual(env["seed_job"]["phase"], "rollback")
        self.sim.close()
        self.sim = Simulator(self.root)
        self.sim.start()
        self.sim.connect_bot()
        env = self.sim.seed_step()
        self.assertEqual(env["seed_job"]["phase"], "aborted")
        self.assertEqual(env["state"]["run_token"], token)
        self.assertEqual(env["state"]["run"], 1)
        self.assertEqual(self.sim.inventories[0]["mons"][0]["species"], 25)
        env = self.sim.seed()
        self.assertEqual(env["state"]["run"], 2)
        self.assertEqual(env["state"]["pairs"], [])

    def test_disconnect_reconnect_and_delete(self):
        self.sim.seed()
        lobby_id = self.sim.id
        self.sim.disconnect_bot()
        self.assertFalse(self.sim.env()["ready"])
        self.sim.connect_bot()
        env = self.sim.game(1, True)
        self.assertTrue(env["ready"])
        self.sim.delete()
        self.assertEqual(self.sim.host.list(), [])
        self.assertEqual(self.sim.bot.list(), [])
        env = self.sim.start()
        self.assertNotEqual(env["id"], lobby_id)
