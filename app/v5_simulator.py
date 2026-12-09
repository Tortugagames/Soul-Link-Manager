"""Persistent V5 two-player simulator. Never opens real ROM or save paths."""
from pathlib import Path
import copy
import core
from lobbies import _read, _write
from v5_runtime import Runtime


def blank():
    return dict(source="live", mons=[], badges=0, candies=None, playtime=0)


class Simulator:
    def __init__(self, data_root):
        self.root = Path(data_root) / "v5-simulation"
        self.host = Runtime(self.root / "host")
        self.bot = Runtime(self.root / "bot")
        self.id = None
        self.games = [False, False]
        self.inventories = [blank(), blank()]
        self.token = None

    @property
    def session(self):
        return self.host.session

    @property
    def server(self):
        return self.host.server

    @property
    def connected(self):
        return self.bot.client is not None

    def env(self):
        return self.session.envelope()

    def start(self):
        rows = self.host.list()
        row = rows[0] if rows else self.host.create("V5 Testlobby", "Test-Host")
        self.id = row["id"]
        env = self.host.host(self.id, "Test-Host", address=("127.0.0.1", 0))
        self._load_game(env["state"]["run_token"])
        self.session.presence(0, True, seed_exists=bool(env["state"]["seeded"][0]), fresh=False)
        return self.env()

    def _game_path(self):
        return self.root / (self.id + "-game.json")

    def _load_game(self, token):
        self.token = token
        path = self._game_path()
        if path.is_file():
            record = _read(path)
            if record.get("run_token") == token:
                self.inventories = record["players"]
                return
        self.inventories = [blank(), blank()]
        self._save_game()

    def _save_game(self):
        _write(self._game_path(), dict(run_token=self.token, players=self.inventories))

    def connect_bot(self):
        if self.connected:
            return self.env()
        endpoint = "http://127.0.0.1:" + str(self.server.server_port)
        if self.bot.list():
            self.bot.join(endpoint, "Bot", lobby_id=self.id)
        else:
            self.bot.join(endpoint, "Bot", invite=self.server.token)
        self._presence(1)
        return self.env()

    def disconnect_bot(self):
        self.games[1] = False
        self.bot.close()
        self.session.presence(1, False, seed_exists=False, fresh=False)
        return self.env()

    def _presence(self, p):
        state = self.session.state
        args = dict(game=self.games[p], seed_exists=bool(state["seeded"][p]), fresh=self.games[p])
        if p == 0:
            return self.session.presence(0, True, **args)
        if self.connected:
            return self.bot.client.heartbeat(**args)

    def poll(self):
        if self.connected:
            self._presence(1)
        self.session.expire()
        return self.env()

    def _action(self, p, kind, **fields):
        if p == 0:
            state = self.session.state
            return self.session.action(0, dict(kind=kind, rev=state["rev"], run_token=state["run_token"], **fields))
        if not self.connected:
            raise ValueError("Bot zuerst verbinden.")
        self._presence(1)
        return self.bot.client.action(kind, **fields)

    def game(self, p, opened):
        if p not in (0, 1) or p == 1 and not self.connected:
            raise ValueError("Spieler nicht verbunden.")
        if opened and (self.session.pending() or not self.session.state["seeded"][p]):
            raise ValueError("Zuerst gemeinsamen Test-Seed abschließen.")
        self.games[p] = bool(opened)
        self._presence(p)
        if opened:
            self._action(p, "snapshot", snapshot=copy.deepcopy(self.inventories[p]))
        return self.env()

    def event(self, p, kind, **fields):
        if p not in (0, 1) or not self.games[p]:
            raise ValueError("Test-Spiel zuerst starten.")
        state = copy.deepcopy(self.session.state)
        # Reuse the production synthetic payload generator for both players.
        state["live"][1] = copy.deepcopy(self.inventories[p])
        state["badges"][1] = state["badges"][p]
        state["seeded"][1] = state["seeded"][p]
        op = core.bot_operation(state, kind, **fields)
        if op["kind"] != "snapshot":
            raise ValueError("Ungültiges Test-Ereignis.")
        self.inventories[p] = op["snapshot"]
        self._save_game()
        self._action(p, "snapshot", snapshot=copy.deepcopy(op["snapshot"]))
        return self.env()

    def action(self, kind, **fields):
        fields.pop("run_token", None)
        self._action(0, kind, **fields)
        return self.env()

    def start_seed(self):
        if not self.connected:
            raise ValueError("Bot zuerst verbinden.")
        self._presence(0)
        self._presence(1)
        return self.session.begin_seed()

    def _report(self, p, job, action):
        detail = "Simulierter Randomizer-Fehler" if action == "failed" else None
        if p == 0:
            self.session.report_seed(0, job["id"], action, detail)
        else:
            if not self.connected:
                raise ValueError("Bot zuerst verbinden.")
            self._presence(1)
            self.bot.client.report_seed(job["id"], action, detail)

    def seed_step(self, fail_player=None):
        """One distributed phase; permits deliberate disconnect/restart mid-job."""
        if not self.connected:
            raise ValueError("Bot zuerst verbinden.")
        job = self.env().get("seed_job")
        if not job or job["phase"] in ("done", "aborted"):
            raise ValueError("Kein offener Test-Seed-Auftrag.")
        phase = job["phase"]
        if fail_player is not None and phase in ("prepare", "install"):
            self._report(fail_player, job, "failed")
            return self.env()
        action, key = {"prepare": ("prepared", "prepared"), "install": ("installed", "installed"),
                       "rollback": ("rolled_back", "rolled_back")}[phase]
        for p in (0, 1):
            current = self.env()["seed_job"]
            if current["phase"] == phase and not current[key][p]:
                self._report(p, current, action)
        env = self.env()
        if env["seed_job"]["phase"] == "done":
            self._load_game(env["state"]["run_token"])
            self.game(0, True)
            self.game(1, True)
        return self.env()

    def seed(self, fail_player=None):
        self.start_seed()
        self.seed_step(fail_player)
        return self.seed_step()

    def remember_resume(self):
        _write(self.root / "resume.json", {"id": self.id})

    @classmethod
    def resume_needed(cls, data_root):
        return (Path(data_root) / "v5-simulation" / "resume.json").is_file()

    def clear_resume(self):
        (self.root / "resume.json").unlink(missing_ok=True)

    def close(self):
        if self.connected:
            self.bot.close()
        self.host.close()
        self.games = [False, False]

    def delete(self):
        lobby_id = self.id
        self.host.delete(lobby_id)
        if self.connected:
            try:
                self.bot.client.heartbeat(connected=False)
            except FileNotFoundError:
                pass
            self.bot.client = None
        self.host.close()
        self.clear_resume()
        self._game_path().unlink(missing_ok=True)
