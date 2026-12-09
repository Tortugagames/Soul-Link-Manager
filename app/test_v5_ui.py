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
