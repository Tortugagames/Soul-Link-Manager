import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
import core
import manager


class V5UIUpdateTests(unittest.TestCase):
    def test_active_lobby_update_records_resume_before_helper(self):
        order = []
        app = SimpleNamespace(v5_id="a"*32, v5_sim=None, v5_runtime=Mock(),
                              persist_geometry=Mock(), root=Mock(), update_failed=Mock())
        app.v5_runtime.remember_resume.side_effect = lambda _: order.append("resume")
        app.root.destroy.side_effect = lambda: order.append("exit")
        with patch.object(manager.updater, "start_helper", side_effect=lambda _: order.append("helper")):
            manager.App.update_downloaded(app, "work")
        self.assertEqual(order, ["resume", "helper", "exit"])
        app.v5_runtime.remember_resume.assert_called_once_with(app.v5_id)
        app.v5_runtime.close.assert_not_called()

    def test_failed_helper_does_not_destroy_window(self):
        app = SimpleNamespace(v5_id="a"*32, v5_sim=None, v5_runtime=Mock(),
                              persist_geometry=Mock(), root=Mock(), update_failed=Mock())
        with patch.object(manager.updater, "start_helper", side_effect=OSError("test")):
            manager.App.update_downloaded(app, "work")
        app.update_failed.assert_called_once()
        app.root.destroy.assert_not_called()

    def test_simulation_update_has_separate_resume_marker(self):
        app = SimpleNamespace(v5_id=None, v5_sim=Mock(), v5_runtime=Mock(),
                              persist_geometry=Mock(), root=Mock(), update_failed=Mock())
        with patch.object(manager.updater, "start_helper"):
            manager.App.update_downloaded(app, "work")
        app.v5_sim.remember_resume.assert_called_once()
        app.v5_runtime.remember_resume.assert_not_called()
        app.root.destroy.assert_called_once()

    def test_fresh_snapshots_required_for_real_lobby(self):
        state = core.fresh()
        state.update(connected=[True, True], seeded=[True, True], seed_exists=[True, True], game=[True, True])
        app = SimpleNamespace(v5_sim=None, v5_id="a"*32, v5_runtime=Mock(), v5_env={}, s=state,
                              remote=None, remote_connected=False, lobby_active=lambda:True)
        app.v5_runtime.session=None
        app.v5_runtime.pending.return_value=False
        self.assertFalse(manager.App.lobby_ready(app))
        state["live"]=[dict(mons=[]), dict(mons=[])]
        self.assertTrue(manager.App.lobby_ready(app))
        app.v5_runtime.pending.return_value=True
        self.assertFalse(manager.App.lobby_ready(app))


import os
import tempfile
from pathlib import Path
import tkinter as tk
from contextlib import ExitStack


@unittest.skipUnless(os.name == "nt", "Windows desktop smoke test")
class V5DesktopSmokeTests(unittest.TestCase):
    def test_actual_tk_lobby_and_simulator_lifecycle(self):
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            data = Path(folder)
            stack.enter_context(patch.object(manager.localdata, "DATA_DIR", data))
            stack.enter_context(patch.object(manager.localdata, "PREVIEW", True))
            stack.enter_context(patch.object(manager.engine, "PREVIEW", True))
            stack.enter_context(patch.object(manager.core, "STATE", core.fresh()))
            stack.enter_context(patch.object(manager.core, "DATA", data / "tracker.json"))
            stack.enter_context(patch.object(manager.engine, "read_config", return_value={"confirmed_original": True}))
            stack.enter_context(patch.object(manager.desktop, "prefs", return_value={"theme": "Crimson", "player_name": "Spieler 1"}))
            stack.enter_context(patch.object(manager.desktop, "set_icon"))
            stack.enter_context(patch.object(manager.desktop, "save_prefs"))
            root = tk.Tk()
            root.withdraw()
            errors = []
            root.report_callback_exception = lambda exc, value, tb: errors.append(value)
            app = None
            try:
                app = manager.App(root)
                app.worker = lambda fn, done, fail: done(fn())
                app.load_sprite = Mock()
                app.error = lambda title, exc: self.fail(f"{title}: {exc}")
                app.config_confirmed = False
                record = app.v5_runtime.create("UI test lobby", "Host")
                app.v5_connect(lambda: app.v5_runtime.host(record["id"], "Host", address=("127.0.0.1", 0)))
                self.assertEqual(app.v5_id, record["id"])
                app.v5_disconnect()
                self.assertIsNone(app.v5_id)
                self.assertEqual(app.v5_runtime.record(record["id"])["state"]["run"], 1)
                app.v5_sim_start()
                app.v5_sim_bot()
                app.v5_sim_seed()
                self.assertTrue(app.lobby_ready())
                sim = app.v5_sim
                app.v5_sim_operation(lambda: sim.event(0, "catch", species=25, name="Pikachu", area="Route 2"))
                app.v5_sim_operation(lambda: sim.event(1, "catch", species=4, name="Glumanda", area="Route 2"))
                app.show("pairs")
                self.assertEqual(len(app.pair_tree.rows), 1)
                ident = app.s["live"][1]["mons"][0]["id"]
                app.v5_sim_operation(lambda: sim.event(1, "evolve", species=5, name="Glutexo", ident=ident))
                self.assertEqual(app.s["pairs"][0]["mons"][1], "Glutexo")
                app.v5_sim_operation(lambda: sim.event(1, "ko", ident=ident))
                app.show("grave")
                self.assertEqual(len(app.pair_tree.rows), 1)
                app.v5_sim_game(1, False)
                self.assertFalse(app.lobby_ready())
                app.v5_sim_game(1, True)
                self.assertTrue(app.lobby_ready())
                app.show("overview")
                app.show("live")
                app.show("stats")
                app.v5_sim_stop()
                self.assertIsNone(app.v5_sim)
                root.update_idletasks()
                self.assertEqual(errors, [])
            finally:
                if app:
                    if app.v5_sim:
                        app.v5_sim.close()
                    app.v5_runtime.close()
                root.destroy()
