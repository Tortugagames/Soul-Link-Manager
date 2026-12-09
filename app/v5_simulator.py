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
        if any(row["id"] == self.id for row in self.bot.list()):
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
        _write(self.root / "resume.json", {"id": self.id, "games": self.games, "bot": self.connected})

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


class SimulatorMixin:
    """Developer UI using the production protocol and synthetic game snapshots."""

    def v5_build_simulator(self):
        import tkinter as tk
        from tkinter import ttk
        import live
        sim = getattr(self, "v5_sim", None)
        b = self.section("V5 Lobby-Simulator", "Zwei dauerhaft gespeicherte Test-Spieler. Echte ROMs, Spielstände und Lobbys werden nicht verändert.")
        if not sim:
            self._v5_button(b, "Testlobby starten / fortsetzen", self.v5_sim_start, accent=True).pack(fill="x")
            return
        state = self.s
        self._v5_label(b, f"Run {state['run']} · " + ("Bot verbunden" if sim.connected else "Bot getrennt"), 12, bold=True).pack(fill="x", pady=6)
        self.actionrow(b, [
            ("Bot trennen" if sim.connected else "Bot verbinden", self.v5_sim_bot, True),
            ("Testlobby schließen", self.v5_sim_stop, False),
            ("Testlobby löschen", self.v5_sim_delete, False)])
        self.actionrow(b, [
            ("Host-Spiel schließen" if sim.games[0] else "Host-Spiel starten", lambda: self.v5_sim_game(0, not sim.games[0]), False),
            ("Bot-Spiel schließen" if sim.games[1] else "Bot-Spiel starten", lambda: self.v5_sim_game(1, not sim.games[1]), False)])
        job = sim.env().get("seed_job")
        if job and sim.session.pending():
            self._v5_label(b, "Offener Seed-Auftrag: " + job["phase"], 11, bold=True).pack(fill="x", pady=5)
            self.actionrow(b, [
                ("Seed-Schritt fortsetzen", lambda: self.v5_sim_operation(sim.seed_step, "Seed-Schritt abgeschlossen."), True),
                ("Bot-Fehler simulieren", lambda: self.v5_sim_operation(lambda: sim.seed_step(fail_player=1), "Fehler simuliert."), False)])
        else:
            self.actionrow(b, [
                ("Gemeinsamen Seed simulieren", self.v5_sim_seed, True),
                ("Seed schrittweise testen", lambda: self.v5_sim_operation(sim.start_seed, "Seed-Auftrag erstellt."), False),
                ("Seed-Fehler testen", lambda: self.v5_sim_operation(lambda: sim.seed(fail_player=1), "Fehler und Wiederherstellung simuliert."), False)])
        b = self.section("Spielereignisse", "Fänge, Entwicklungen, Box-Wechsel, Orden und K. o. werden über den V5-Lobby-Datenfluss übertragen.")
        if not hasattr(self, "v5_sim_player"):
            self.v5_sim_player = tk.StringVar(value="Bot")
            self.v5_sim_area = tk.StringVar(value="Route 2")
            self.v5_sim_species = tk.StringVar(value="25")
            self.v5_sim_name = tk.StringVar(value="Pikachu")
            self.v5_sim_choice = tk.StringVar()
        self._v5_label(b, "Spieler", 10, muted=True).pack(fill="x")
        picker = ttk.Combobox(b, textvariable=self.v5_sim_player, values=["Host", "Bot"], state="readonly")
        picker.pack(fill="x")
        picker.bind("<<ComboboxSelected>>", lambda _: self.v5_sim_refresh_picker())
        self._v5_label(b, "Fanggebiet", 10, muted=True).pack(fill="x", pady=(8, 2))
        ttk.Combobox(b, textvariable=self.v5_sim_area, values=list(dict.fromkeys([*live.GIFT_AREAS, *live.LOCATIONS.values()])), state="readonly").pack(fill="x")
        for title, var in (("Pokémon-ID (1–721)", self.v5_sim_species), ("Pokémonname", self.v5_sim_name)):
            self._v5_label(b, title, 10, muted=True).pack(fill="x", pady=(8, 2))
            ttk.Entry(b, textvariable=var).pack(fill="x")
        self._v5_label(b, "Vorhandenes Pokémon für Aktionen", 10, muted=True).pack(fill="x", pady=(8, 2))
        self.v5_sim_picker = ttk.Combobox(b, textvariable=self.v5_sim_choice, state="readonly")
        self.v5_sim_picker.pack(fill="x")
        self.v5_sim_refresh_picker()
        self.actionrow(b, [(title, lambda kind=kind: self.v5_sim_event(kind), kind == "catch")
                           for title, kind in (("Pokémon fangen", "catch"), ("Level +1", "level"), ("Entwicklung", "evolve"), ("Team / Box", "move"), ("K. o.", "ko"), ("Orden +1", "badge"))])
        self._v5_label(b, self.bot_message, 10, muted=True, wraplength=620).pack(fill="x", pady=(12, 0))

    def v5_sim_refresh_picker(self):
        import live
        p = 0 if self.v5_sim_player.get() == "Host" else 1
        mons = (self.s["live"][p] or {}).get("mons", [])
        selected = getattr(self, "v5_sim_options", {}).get(self.v5_sim_choice.get())
        self.v5_sim_options = {f"{m['name']} · {live.pair_area(m) or '?'} · {m['id'][:6]}": m["id"] for m in mons}
        self.v5_sim_picker.configure(values=list(self.v5_sim_options))
        self.v5_sim_choice.set(next((key for key, ident in self.v5_sim_options.items() if ident == selected), next(iter(self.v5_sim_options), "")))

    def v5_sim_start(self, automatic=False):
        import localdata
        import desktop
        if self.lobby_active() or self.busy or self.net_busy or self.update_busy or self.bot_busy:
            return
        self.bot_busy = True
        def run():
            sim = Simulator(localdata.DATA_DIR)
            try:
                env = sim.start()
                marker = sim.root / "resume.json"
                if automatic and marker.is_file():
                    resume = _read(marker)
                    if resume["id"] != sim.id:
                        raise ValueError("Gespeicherte Testlobby stimmt nicht überein.")
                    if resume.get("bot"):
                        sim.connect_bot()
                    for p, opened in enumerate(resume.get("games", [])):
                        if opened:
                            sim.game(p, True)
                sim.clear_resume()
                return sim, sim.env()
            except Exception:
                sim.close()
                raise
        def done(result):
            self.bot_busy = False
            self.v5_sim, env = result
            self.server = self.v5_sim.server
            self.remote = None
            self.player = 0
            self.simulation = True
            self.root.title(desktop.TITLE + " · TEST")
            self.v5_sim_apply(env, "V5 Testlobby fortgesetzt.", redraw=False)
            self.settings_tab = "developer"
            self.show("settings")
        def fail(exc):
            self.bot_busy = False
            self.error("Testlobby", exc)
        self.worker(run, done, fail)

    def v5_sim_apply(self, env, message=None, redraw=True):
        self.s = core.migrate(env["state"])
        self.bot_connected = self.s["connected"][1]
        self.game_active, self.bot_game_active = self.s["game"]
        self.bot_generating = bool(self.v5_sim.session.pending())
        self.live_status = "V5 Simulation · synthetische Spieldaten"
        if message:
            self.bot_message = message
        if redraw:
            self.show(self.page or "lobby")
        if message:
            self.announce(message)

    def v5_sim_operation(self, fn, message=None, *, polling=False):
        sim = getattr(self, "v5_sim", None)
        if not sim or self.bot_busy or self.net_busy or self.busy or self.update_busy:
            return False
        self.bot_busy = True
        def done(env):
            self.bot_busy = False
            if self.v5_sim is not sim:
                return
            changed = env["state"] != self.s
            self.v5_sim_apply(env, message, redraw=not polling or changed)
        def fail(exc):
            self.bot_busy = False
            if polling:
                self.announce(str(exc))
            else:
                self.error("Testlobby", exc)
        self.worker(fn, done, fail)
        return True

    def v5_sim_poll(self):
        self.v5_sim_operation(self.v5_sim.poll, polling=True)

    def v5_sim_bot(self):
        sim = self.v5_sim
        return self.v5_sim_operation(sim.disconnect_bot if sim.connected else sim.connect_bot, "Bot-Verbindung geändert.")

    def v5_sim_game(self, player, opened):
        sim = self.v5_sim
        return self.v5_sim_operation(lambda: sim.game(player, opened), "Test-Spiel gestartet." if opened else "Test-Spiel geschlossen · Lobby bleibt gespeichert.")

    def v5_sim_seed(self):
        return self.v5_sim_operation(self.v5_sim.seed, "Gemeinsamer Test-Seed abgeschlossen.")

    def v5_sim_event(self, kind):
        if self.bot_busy:
            return
        p = 0 if self.v5_sim_player.get() == "Host" else 1
        fields = dict(species=self.v5_sim_species.get(), name=self.v5_sim_name.get(), area=self.v5_sim_area.get(),
                      ident=getattr(self, "v5_sim_options", {}).get(self.v5_sim_choice.get()))
        if kind == "evolve":
            mon = next((m for m in (self.s["live"][p] or {}).get("mons", []) if m["id"] == fields["ident"]), None)
            if not mon:
                self.announce("Pokémon für Entwicklung auswählen.")
                return
            species = self._v5_dialog.askinteger("Entwicklung", f"{mon['name']} · Neue Pokémon-ID (1–721):", parent=self.root, initialvalue=mon["species"], minvalue=1, maxvalue=721)
            if species is None:
                return
            name = self._v5_dialog.askstring("Entwicklung", "Neuer Pokémonname:", parent=self.root, initialvalue=mon["name"])
            if not name:
                return
            fields.update(species=species, name=name)
        sim = self.v5_sim
        return self.v5_sim_operation(lambda: sim.event(p, kind, **fields), "Spielereignis übertragen.")

    def v5_sim_action(self, kind, **fields):
        sim = self.v5_sim
        return self.v5_sim_operation(lambda: sim.action(kind, **fields), "Synchronisiert.")

    def v5_sim_stop(self):
        self.v5_sim_finish(False)

    def v5_sim_delete(self):
        if self._v5_dialog.askyesno("Testlobby löschen", "Nur die gespeicherte V5-Testlobby und ihre synthetischen Daten löschen?", parent=self.root):
            self.v5_sim_finish(True)

    def v5_sim_finish(self, delete):
        import desktop
        import live
        sim = getattr(self, "v5_sim", None)
        if not sim or self.bot_busy or self.net_busy or self.busy or self.update_busy:
            return
        self.bot_busy = True
        def done(_):
            self.bot_busy = False
            self.v5_sim = None
            self.server = self.remote = None
            self.simulation = self.bot_connected = self.bot_generating = False
            self.game_active = self.bot_game_active = False
            self.reader = live.Reader()
            self.live_sample = self.live_signature = None
            self.sync_local_identity()
            self.root.title(desktop.TITLE)
            self.show("settings")
            self.announce("Testlobby gelöscht." if delete else "Testlobby geschlossen · Daten bleiben gespeichert.")
        def fail(exc):
            self.bot_busy = False
            self.error("Testlobby", exc)
        self.worker(sim.delete if delete else sim.close, done, fail)
