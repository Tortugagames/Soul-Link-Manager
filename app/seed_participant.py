"""Local participant of a host-coordinated V5 seed job.

Call step in a worker, not in the Tk event loop. Reports are safe to retry.
A restart recovers the local journal; a failed/ambiguous installation never
launches the emulator or silently overwrites the previous run.
"""
from pathlib import Path
import engine
from lobbies import checked_id
from seed_transaction import SeedTransaction


class SeedParticipant:
    def __init__(self, profiles, *, runner=None, closed=None):
        self.profiles = profiles
        self.runner = runner
        self.closed = closed

    def _transaction(self, lobby_id, job_id, cfg):
        return SeedTransaction(self.profiles.root, lobby_id, job_id,
                               self.profiles.config(lobby_id, cfg),
                               runner=self.runner, closed=self.closed)

    def step(self, envelope, player, cfg, progress=lambda *args: None):
        if type(player) is not int or player not in (0, 1):
            raise ValueError("Ungültiger Spieler.")
        job = envelope.get("seed_job")
        if not job:
            return None
        lobby_id, job_id = checked_id(envelope["id"]), checked_id(job["id"])
        phase = job["phase"]
        journal = Path(self.profiles.root) / lobby_id / "seed-jobs" / (job_id + ".json")

        def report(action, detail=None):
            # Private paths from local exceptions are not sent to the peer.
            return dict(action=action, job_id=job_id, detail=detail)

        if phase == "prepare" and not job["prepared"][player]:
            try:
                self.profiles.activate(lobby_id, cfg)
                tx = self._transaction(lobby_id, job_id, cfg)
                tx.prepare(progress)
                return report("prepared")
            except Exception as exc:
                return report("failed", str(exc))
        if phase == "install" and not job["installed"][player]:
            try:
                tx = self._transaction(lobby_id, job_id, cfg)
                tx.install()
                return report("installed")
            except Exception as exc:
                return report("failed", str(exc))
        if phase == "rollback" and not job["rolled_back"][player]:
            try:
                engine.no_links(journal)
                if journal.exists():
                    tx = self._transaction(lobby_id, job_id, cfg)
                    tx.rollback()
                return report("rolled_back")
            except Exception as exc:
                return report("blocked", str(exc))
        if phase == "done":
            token = job["result_token"]
            if token != envelope["state"]["run_token"]:
                return report("blocked", "Seed-Auftrag passt nicht zum aktuellen Run.")
            if self.profiles.seed_exists(lobby_id, cfg, token):
                return None
            try:
                tx = self._transaction(lobby_id, job_id, cfg)
                tx.commit(token)
                self.profiles.mark_seed(lobby_id, cfg, token)
                # The durable seed marker prevents repeated auto-launches after
                # duplicate acknowledgments/reconnect. If launching fails, the
                # player can use the normal Spiel starten button.
                return report("launch")
            except Exception as exc:
                return report("blocked", str(exc))
        return None
