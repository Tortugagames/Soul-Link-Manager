"""Tk adapter for the durable V5 runtime.

All network and long-running seed work uses the application's worker queue.
This mixin deliberately does not own window layout or theme primitives.
"""
import copy
import socket
import time
from urllib.parse import urlsplit

import core
import engine
import live
import localdata
import lobbies
import v5_runtime
import online


class V5LobbyMixin:
    def v5_init(self):
        self.v5_runtime = v5_runtime.Runtime(localdata.DATA_DIR)
        self.v5_id = None
        self.v5_env = None
        self.v5_fresh = False
        self.v5_report = None
        self.v5_retry_at = 0
        self.v5_profile_error = ""
        self.v5_resume_enabled = True
        self.v51_poll_after = 0
        self.v51_poll_delay = 1
        self.v51_delete_busy = False

    def v51_retry_deleted(self):
        self.root.after(60000, self.v51_retry_deleted)
        if localdata.PREVIEW or self.update_busy or self.v51_delete_busy: return
        self.v51_delete_busy = True
        def done(ok):
            self.v51_delete_busy = False
            if not ok: self.announce("Online-Löschmeldung noch nicht bestätigt; wird erneut versucht.")
        def fail(exc):
            self.v51_delete_busy = False
            self.announce("Online-Löschmeldung noch ausstehend.")
        self.worker(self.v5_runtime.flush_online_deletions, done, fail)

    def v5_build_list(self):
        b = self.section("Gemeinsame Lobby", "Ein Playthrough bleibt gespeichert, auch wenn beide Manager geschlossen werden.")
        self.actionrow(b, [("Online-Lobby erstellen", lambda: self.v5_create(online_mode=True), True), ("Lobby beitreten", self.join, False), ("LAN-Lobby erstellen", lambda: self.v5_create(online_mode=False), False)])
        self._v5_button(b, "Online-Relay einstellen", self.v51_edit_relay).pack(fill="x", pady=4)
        try:
            rows = self.v5_runtime.list()
        except Exception as exc:
            self._v5_label(b, str(exc), 10, muted=True).pack(fill="x")
            return
        if self.v5_runtime.store.list_errors:
            self._v5_label(b, f"{len(self.v5_runtime.store.list_errors)} Lobby-Datei(en) konnten nicht gelesen werden. Sicherungen bleiben erhalten.", 10, muted=True, wraplength=620).pack(fill="x")
        for row in rows:
            lobby_id, state = row["id"], row["state"]
            role = "Du bist Host" if row["role"] == "host" else "Du bist Gast"
            b = self.section(row["name"], f"Run {state['run']} · {role} · Gespeichert")
            dead = sum(core.visible_pair(p, True) for p in state["pairs"])
            self._v5_label(b, " · ".join(state["players"]) + f"   |   {dead} verlorene Paare", 11, muted=True).pack(fill="x", pady=(0, 8))
            items = [("Fortsetzen" if row["role"] == "host" else "Verbinden", lambda i=lobby_id: self.v5_open(i), True)]
            if row["role"] == "host":
                items.append(("Online öffnen", lambda i=lobby_id: self.v5_open_online(i), False))
                if self.v5_runtime.relay_for(lobby_id): items.append(("Online-Adresse wechseln", lambda i=lobby_id: self.v51_change_lobby_relay(i), False))
                items.append(("Über LAN öffnen", lambda i=lobby_id: self.v5_open(i, online_url=""), False))
                items.append(("Lobby löschen", lambda i=lobby_id: self.v5_delete(i), False))
            else:
                items.append(("Verbindung ändern", lambda i=lobby_id: self.v5_edit_address(i), False))
            self.actionrow(b, items)
        try:
            resume = self.v5_runtime.resume_request()
        except Exception:
            resume = None
        if resume:
            b = self.section("Wiederverbindung nach Update", resume["name"])
            self._v5_button(b, "Automatische Wiederverbindung abbrechen", self.v5_cancel_resume).pack(fill="x")

    def v5_cancel_resume(self):
        self.v5_resume_enabled = False
        self.v5_runtime.clear_resume()
        self.show("lobby")

    def v5_lobby_controls(self, b):
        session = self.v5_runtime.session
        if session and session.deleted:
            self._v5_label(b, "Lobby gelöscht · Gast wird beim nächsten Kontakt informiert.", 10, muted=True, wraplength=280).pack(fill="x")
            return
        job = (self.v5_env or {}).get("seed_job")
        if self.v5_profile_error:
            self._v5_label(b, self.v5_profile_error, 10, muted=True, wraplength=280).pack(fill="x", pady=6)
        if job:
            desc = {"prepare": "Neue Seeds werden vorbereitet", "install": "Neue Seeds werden abgesichert installiert",
                    "rollback": "Voriger Run wird wiederhergestellt", "done": "Seed-Auftrag abgeschlossen",
                    "aborted": "Seed-Auftrag abgebrochen · alter Run erhalten"}.get(job["phase"], job["phase"])
            self._v5_label(b, desc, 10, bold=True, wraplength=280).pack(fill="x", pady=6)
        if session:
            btn = self._v5_button(b, "Gemeinsamen Seed erstellen", self.v5_begin_seed, accent=True, icon="shuffle")
            btn.pack(fill="x", pady=(6, 0))
            btn.set_enabled(not self.v5_runtime.pending(self.v5_env) and all(self.s["connected"])
                            and not any(self.s["game"]) and not self.busy and not self.v5_report)
            self._v5_button(b, "Lobby dauerhaft löschen", lambda: self.v5_delete(self.v5_id), icon="logout").pack(fill="x", pady=(6, 0))
        else:
            self._v5_label(b, "Mitgliedschaft lokal gespeichert · neuer Lobby-Code nicht erforderlich.", 10, muted=True, wraplength=280).pack(fill="x", pady=6)

    def v51_edit_relay(self):
        try:
            value = self._v5_dialog.askstring("Online-Relay", "HTTPS-Adresse des bereitgestellten kostenlosen Relays:", initialvalue=self.v5_runtime.relay_setting(), parent=self.root)
            if value: self.v5_runtime.set_relay_setting(value.strip()); self.announce("Relay-Adresse gespeichert.")
        except Exception as exc: self.error("Online-Relay", exc)

    def v5_relay_origin(self):
        configured = self.v5_runtime.relay_setting()
        if configured:
            return configured
        value = self._v5_dialog.askstring("Kostenloses Online-Relay", "Einmalig die bereitgestellte workers.dev HTTPS-Adresse eingeben. Keine Zugangsdaten oder API-Schlüssel.", parent=self.root)
        return self.v5_runtime.set_relay_setting(value.strip()) if value else None

    def v51_change_lobby_relay(self, lobby_id):
        try:
            url = self._v5_dialog.askstring("Online-Adresse wechseln", "Neue Relay-Adresse (der Gast erhält einen neuen Verbindungscode):", initialvalue=self.v5_runtime.relay_for(lobby_id), parent=self.root)
            if url: self.v5_open(lobby_id, online_url=online.origin(url.strip()))
        except Exception as exc: self.error("Online-Relay", exc)

    def v5_open_online(self, lobby_id):
        try:
            url = self.v5_runtime.relay_for(lobby_id) or self.v5_relay_origin()
            if url: self.v5_open(lobby_id, online_url=url)
        except Exception as exc:
            self.error("Online-Relay", exc)

    def v5_create(self, online_mode=True):
        if localdata.PREVIEW or self.lobby_active() or self.busy or self.net_busy or self.update_busy or self.bot_busy:
            return
        name = self._v5_dialog.askstring("Neue Lobby", "Name des gemeinsamen Playthroughs:", initialvalue="Pokémon Y – Soul Link", parent=self.root)
        if not name:
            return
        try:
            url = self.v5_relay_origin() if online_mode else ""
            if online_mode and not url: return
            row = self.v5_runtime.create(name, self.local_name)
            self.v5_open(row["id"], online_url=url)
        except Exception as exc:
            self.error("Lobby erstellen", exc)

    def v5_endpoint(self, default=""):
        addr = self._v5_dialog.askstring("Host", "IP oder Hostname (LAN / privates VPN), optional mit Port:", initialvalue=default, parent=self.root)
        if not addr:
            return None
        addr = addr.strip()
        if "://" not in addr:
            addr = "http://" + addr
        parsed = urlsplit(addr)
        if parsed.port is None:
            addr = addr.rstrip("/") + ":8765"
        return addr

    def v5_join_new(self):
        if localdata.PREVIEW or self.lobby_active() or self.busy or self.net_busy or self.update_busy or self.bot_busy:
            return
        try:
            invite = self._v5_dialog.askstring("Lobby-Code", "Online-Code (SLM51-…) oder LAN-Code des Hosts:", parent=self.root)
            if not invite: return
            invite = invite.strip()
            player = self.local_name
            if invite.startswith(online.PREFIX):
                online.parse_code(invite)
                self.v5_connect(lambda: self.v5_runtime.join(invite, player))
            else:
                endpoint = self.v5_endpoint()
                if endpoint: self.v5_connect(lambda: self.v5_runtime.join(endpoint, player, invite=invite))
        except Exception as exc:
            self.error("Lobby beitreten", exc)

    def v5_edit_address(self, lobby_id):
        if self.lobby_active() or self.busy or self.net_busy or self.update_busy or self.bot_busy:
            return
        try:
            row = self.v5_runtime.record(lobby_id)
            value = self._v5_dialog.askstring("Verbindung ändern", "Neuen Online-Code oder LAN-Host-IP eingeben:", initialvalue="" if row.get("endpoint", "").startswith(online.PREFIX) else row.get("endpoint", ""), parent=self.root)
            if not value: return
            value = value.strip()
            player = self.local_name
            if value.startswith(online.PREFIX):
                _, ident, _ = online.parse_code(value)
                if ident != lobby_id: raise ValueError("Code gehört zu einer anderen Lobby.")
                endpoint = value
            else:
                endpoint = value if "://" in value else "http://" + value
                if urlsplit(endpoint).port is None: endpoint = endpoint.rstrip("/") + ":8765"
            self.v5_connect(lambda: self.v5_runtime.join(endpoint, player, lobby_id=lobby_id))
        except Exception as exc:
            self.error("Host-Adresse", exc)

    def v5_open(self, lobby_id, automatic=False, *, online_url=None):
        if localdata.PREVIEW or self.lobby_active() or self.busy or self.net_busy or self.update_busy or self.bot_busy:
            return
        try:
            row = self.v5_runtime.record(lobby_id)
            player = self.local_name
            if row["role"] == "host":
                fn = lambda: self.v5_runtime.host(lobby_id, player, online_url=online_url)
            else:
                fn = lambda: self.v5_runtime.join(row["endpoint"], player, lobby_id=lobby_id)
            self.v5_connect(fn, automatic)
        except Exception as exc:
            if automatic:
                self.announce(str(exc))
                self.root.after(3500, self.v5_resume_update)
            else:
                self.error("Lobby öffnen", exc)

    def v5_resume_update(self):
        if not self.v5_resume_enabled or self.lobby_active() or self.update_busy:
            return
        if self.busy or self.net_busy:
            self.root.after(3500, self.v5_resume_update)
            return
        try:
            row = self.v5_runtime.resume_request()
        except FileNotFoundError:
            self.v5_runtime.clear_resume()
            return
        except Exception as exc:
            self.announce("Wiederverbindung: " + str(exc))
            return
        if row:
            self.v5_open(row["id"], True)
        else:
            from v5_simulator import Simulator
            if Simulator.resume_needed(localdata.DATA_DIR):
                self.v5_sim_start(automatic=True)

    def v5_connect(self, fn, automatic=False):
        if self.net_busy or self.busy or self.bot_busy or self.lobby_active():
            return
        if not automatic:
            self.v5_runtime.clear_resume()
        self.capture_draft()
        cfg, confirmed = dict(self.cfg), self.config_confirmed
        self.net_busy = True

        def run():
            env = fn()
            error = ""
            if confirmed:
                try:
                    self.v5_runtime.profiles.activate(env["id"], cfg)
                except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
                    error = str(exc)
            else:
                error = "Bitte zuerst die lokalen Randomizer-Pfade einrichten."
            return env, error

        def done(result):
            self.net_busy = False
            env, self.v5_profile_error = result
            self.v5_id, self.v5_env = env["id"], env
            self.v5_report, self.v5_fresh, self.v5_retry_at = None, False, 0
            self.v51_poll_after, self.v51_poll_delay = 0, 1
            self.server = self.v5_runtime.server
            client = self.v5_runtime.client
            self.remote = (client.endpoint, "Gespeicherte Mitgliedschaft") if client else None
            self.player, self.remote_connected = (1, True) if client else (0, False)
            self.game_active = False
            self.seed_failed = False
            self.reader = live.Reader()
            self.live_sample = self.live_signature = None
            self.s = core.migrate(env["state"])
            if self.server and not self.v5_runtime.online_relay:
                try:
                    self.host_ips = list(dict.fromkeys(ip for ip in socket.gethostbyname_ex(socket.gethostname())[2] if not ip.startswith("127.")))
                except OSError:
                    self.host_ips = []
            self.v5_runtime.clear_resume(self.v5_id)
            self.show("lobby")
            self.announce("Lobby verbunden · Daten bleiben gespeichert.")

        def fail(exc):
            self.net_busy = False
            if automatic:
                if isinstance(exc, FileNotFoundError):
                    self.v5_runtime.clear_resume()
                    self.show("lobby")
                    self.announce(str(exc))
                    return
                self.announce("Wiederverbindung: Host noch nicht erreichbar.")
                self.root.after(3500, self.v5_resume_update)
            else:
                self.error("Lobby", "Host oder Relay nicht erreichbar. Für Internet-Lobbys den Online-Code verwenden; LAN benötigt ein gemeinsames Netz." if isinstance(exc, (TimeoutError, OSError)) and not str(exc) else exc)

        self.worker(run, done, fail)

    def v5_accept(self, env):
        if not self.v5_id or env["id"] != self.v5_id:
            return
        old, was_ready = self.v5_env, self.lobby_ready()
        if old and (old["session"] != env["session"] or old["state"]["run_token"] != env["state"]["run_token"]):
            self.reader = live.Reader()
            self.live_sample = self.live_signature = None
            self.v5_fresh = False
        elif old and old["state"]["live"][self.player] is not None and env["state"]["live"][self.player] is None:
            # A peer timeout or explicit freshness invalidation requires a new
            # sample even when the game itself has not changed.
            self.live_sample = self.live_signature = None
        self.v5_env = env
        if self.remote:
            self.remote_connected = bool(env["state"]["connected"][1])
        if env["state"] != self.s:
            self.accept(env["state"])
        if (was_ready != self.lobby_ready() and self.page in self.LOBBY_PAGES) or (self.page == "lobby" and (not old or old.get("seed_job") != env.get("seed_job"))):
            self.show(self.page)

    def v5_presence_args(self):
        return dict(game=self.game_active, generating=self.seed_generating,
                    seed_exists=self.local_seed_exists(), fresh=self.v5_fresh)

    def v5_publish(self):
        session = self.v5_runtime.session
        if self.update_busy or not session or session.deleted:
            return
        try:
            self.v5_accept(session.presence(0, True, **self.v5_presence_args()))
        except Exception as exc:
            self.announce("Lobby speichern: " + str(exc))

    def v5_action(self, kind, **fields):
        if self.update_busy or self.net_busy or self.v5_runtime.pending(self.v5_env):
            return False
        state = self.s
        token = fields.pop("run_token", state["run_token"])
        if token != state["run_token"]:
            return False
        op = dict(kind=kind, rev=state["rev"], run_token=token, **fields)
        session, client = self.v5_runtime.session, self.v5_runtime.client
        if session:
            try:
                self.v5_accept(session.action(0, op))
                return True
            except Exception as exc:
                self.live_signature = None
                self.announce(str(exc))
                return False
        if not client or not self.remote_connected:
            return False
        self.net_busy = True

        def done(env):
            self.net_busy = False
            self.v5_accept(env)

        def fail(exc):
            self.net_busy = False
            self.live_signature = None
            if isinstance(exc, FileNotFoundError):
                self.v5_lost_deleted(exc)
            else:
                self.announce(str(exc))

        # Bind the revision displayed by the UI, not a later client revision.
        self.worker(lambda: client._request("action", op=op), done, fail)
        return True

    @staticmethod
    def v5_report_acknowledged(env, report, player):
        job = env.get("seed_job") or {}
        if job.get("id") != report["job_id"]:
            return True
        action = report["action"]
        key = {"prepared": "prepared", "installed": "installed", "rolled_back": "rolled_back"}.get(action)
        return bool((key and job.get(key, [False, False])[player])
                    or (action == "failed" and job.get("phase") in ("rollback", "aborted"))
                    or (action in ("prepared", "installed") and job.get("phase") in ("rollback", "aborted")))

    def v5_poll(self):
        if self.update_busy or self.net_busy:
            return
        session, client = self.v5_runtime.session, self.v5_runtime.client
        if session:
            if session.deleted:
                return
            try:
                relay = self.v5_runtime.online_relay
                if relay and not relay.connected:
                    session.presence(1, False)
                    self.connection.config(text="Online-Relay unterbrochen · Wiederverbindung")
                session.expire()
                self.v5_publish()
                self.v5_accept(session.envelope())
                self.v5_seed_tick()
            except Exception as exc:
                self.announce("Lobby: " + str(exc))
            return
        if not client:
            return
        if isinstance(client, online.OnlineClient) and time.monotonic() < self.v51_poll_after:
            return
        self.net_busy = True
        args, report = self.v5_presence_args(), copy.deepcopy(self.v5_report)

        def run():
            if report:
                try:
                    return client.report_seed(report["job_id"], report["action"], "Lokaler Fehler" if report["action"] == "failed" else None), report
                except ValueError:
                    # Re-read host decision before retrying an obsolete report.
                    return client.heartbeat(**args), report
            return client.heartbeat(**args), None

        def done(result):
            self.net_busy = False
            env, sent = result
            self.v51_poll_after, self.v51_poll_delay = 0, 1
            was = self.remote_connected
            self.v5_accept(env)
            if sent and self.v5_report == sent and self.v5_report_acknowledged(env, sent, 1):
                self.v5_report = None
            if not was and self.remote_connected:
                self.show(self.page)
            self.v5_seed_tick()

        def fail(exc):
            self.net_busy = False
            if isinstance(exc, FileNotFoundError):
                self.v5_lost_deleted(exc)
                return
            was = self.remote_connected
            if isinstance(client, online.OnlineClient):
                self.v51_poll_after = time.monotonic() + self.v51_poll_delay
                self.v51_poll_delay = min(self.v51_poll_delay * 2, 30)
            self.remote_connected = self.v5_fresh = False
            self.live_signature = self.live_sample = None
            self.reader = live.Reader()
            if was:
                self.s = lobbies.offline_state(self.s)
                self.show(self.page)
            self.connection.config(text="Verbindung unterbrochen · Wiederverbindung läuft")

        self.worker(run, done, fail)

    def v5_begin_seed(self):
        if not self.v5_id or self.busy or self.net_busy or self.launch_busy or self.update_busy:
            return
        session = self.v5_runtime.session
        if not session:
            self.announce("Nur der Host kann einen neuen gemeinsamen Run starten.")
            return
        if self.v5_runtime.pending(self.v5_env):
            self.announce("Ein gemeinsamer Seed-Auftrag läuft bereits.")
            return
        if not self.config_confirmed:
            self.open_paths()
            self.announce("Bitte Einrichtung prüfen.")
            return
        if not self.save_setup():
            return
        try:
            engine.assert_closed(self.cfg)
            session.expire()
            if not all(session.state["connected"]) or any(session.state["game"]):
                raise ValueError("Beide Spieler müssen verbunden und ihre Spiele geschlossen sein.")
            if not self._v5_dialog.askyesno("Gemeinsamen Seed erstellen", "Beide Randomizer starten. Der aktuelle Run wird erst nach beiden erfolgreichen Installationen zurückgesetzt.", parent=self.root):
                return
            self.v5_accept(session.begin_seed())
            self.v5_seed_tick()
        except Exception as exc:
            self.error("Gemeinsamer Seed", exc)

    def v5_seed_tick(self):
        if not self.v5_id or self.busy or self.net_busy or self.launch_busy or self.update_busy or time.monotonic() < self.v5_retry_at:
            return
        if self.remote and not self.remote_connected:
            return
        session = self.v5_runtime.session
        if self.v5_report:
            if not session:
                return
            report = self.v5_report
            try:
                env = session.report_seed(0, report["job_id"], report["action"], "Lokaler Fehler" if report["action"] == "failed" else None)
                self.v5_report = None
                self.v5_accept(env)
            except ValueError:
                env = session.envelope()
                if self.v5_report_acknowledged(env, report, 0):
                    self.v5_report = None
                    self.v5_accept(env)
                else:
                    self.v5_retry_at = time.monotonic() + 3
            except OSError:
                self.v5_retry_at = time.monotonic() + 3
            return
        env = copy.deepcopy(self.v5_env)
        job = (env or {}).get("seed_job")
        if not job:
            return
        p, phase, cfg = self.player, job["phase"], dict(self.cfg)
        if (phase == "prepare" and job["prepared"][p] or phase == "install" and job["installed"][p]
                or phase == "rollback" and job["rolled_back"][p] or phase == "aborted"):
            return
        if phase == "done" and self.local_seed_exists():
            return
        if phase == "prepare" and not self.config_confirmed:
            self.v5_report = dict(job_id=job["id"], action="failed")
            self.announce("Randomizer-Pfade nicht bestätigt. Alter Run bleibt erhalten.")
            return
        self.busy = self.seed_generating = True
        self.v5_fresh = False
        self.live_sample = self.live_signature = None
        self.play_button.set_enabled(False)
        self.set_job(3, {"prepare": "Gemeinsamer Seed · Vorbereitung", "install": "Gemeinsamer Seed · Installation",
                         "rollback": "Gemeinsamer Seed · Wiederherstellung", "done": "Gemeinsamer Seed · Abschluss"}.get(phase, "Seed"))

        def work():
            return self.v5_runtime.participant.step(env, p, cfg, lambda n, msg: self.q.put((self.set_job, (n, msg))))

        def done(report):
            self.busy = self.seed_generating = False
            self.sync_seed_spinner()
            self.play_button.set_enabled(True)
            if report:
                action = report["action"]
                if action == "launch":
                    self.v5_profile_error = ""
                    self.set_job(100, "Gemeinsamer Seed bereit.")
                    self.reader = live.Reader()
                    self.game_active = self.v5_fresh = False
                    try:
                        self.start_seed(self.v5_runtime.profiles.config(self.v5_id, cfg))
                    except Exception as exc:
                        self.error("Spielstart", exc)
                elif action == "blocked":
                    self.v5_retry_at = time.monotonic() + 5
                    self.v5_profile_error = report.get("detail") or "Wiederherstellung blockiert."
                    self.set_job(0, self.v5_profile_error)
                else:
                    self.v5_report = report
                    self.set_job(0 if action == "failed" else 100, report.get("detail") or {
                        "prepared": "Seed vorbereitet · warte auf Partner",
                        "installed": "Seed installiert · warte auf Bestätigung",
                        "rolled_back": "Voriger Run wiederhergestellt"}.get(action, "Seed"))
            if self.page == "lobby":
                self.show("lobby")
            self.v5_publish()

        def fail(exc):
            self.busy = self.seed_generating = False
            self.v5_retry_at = time.monotonic() + 5
            self.set_job(0, str(exc))
            self.v5_publish()

        self.worker(work, done, fail)

    def v5_launch(self):
        if self.busy or self.launch_busy or self.update_busy or self.v5_runtime.pending(self.v5_env):
            return
        if self.remote and not self.remote_connected:
            self.announce("Bitte erst wieder mit dem Host verbinden.")
            return
        if self.v5_runtime.session and self.v5_runtime.session.deleted:
            return
        try:
            self.capture_draft()
            cfg = self.v5_runtime.profiles.activate(self.v5_id, self.cfg)
            if not self.local_seed_exists():
                self.announce("Kein bestätigter Seed für diesen Run. Bitte gemeinsamen Seed erstellen.")
                return
            self.start_seed(cfg)
        except Exception as exc:
            self.error("Spielstart", exc)

    def v5_disconnect(self):
        if self.busy or self.net_busy or self.launch_busy or self.update_busy:
            return
        self.net_busy = True

        def done(_):
            self.net_busy = False
            self.v5_reset_local()
            self.announce("Lobby getrennt · Run bleibt gespeichert.")

        def fail(exc):
            self.net_busy = False
            self.error("Lobby trennen", exc)

        self.worker(self.v5_runtime.close, done, fail)

    def v5_reset_local(self):
        self.server = self.remote = None
        self.remote_connected = False
        self.v5_id = self.v5_env = self.v5_report = None
        self.v5_fresh = self.game_active = False
        self.player = 0
        self.reader = live.Reader()
        self.live_sample = self.live_signature = None
        self.sync_local_identity()
        self.show("lobby")

    def v5_lost_deleted(self, exc):
        self.v5_runtime.client = None
        self.v5_reset_local()
        self.announce(str(exc))

    def v5_delete(self, lobby_id):
        if self.busy or self.net_busy or self.launch_busy or self.update_busy:
            return
        if not self._v5_dialog.askyesno("Lobby löschen", "Lobby und Run-Daten dauerhaft löschen? ROM und Spielstand bleiben als lokale Sicherheitskopie erhalten.", parent=self.root):
            return
        self.net_busy = True
        def done(confirmed):
            self.net_busy = False
            self.show("lobby")
            self.announce("Lobby gelöscht · Gast wird beim nächsten Kontakt informiert." if confirmed else "Lobby lokal gelöscht · Online-Löschmeldung wird erneut versucht.")
            if self.v5_id == lobby_id:
                self.root.after(5000, lambda: self.v5_disconnect() if self.v5_id == lobby_id else None)
        def fail(exc):
            self.net_busy = False
            self.error("Lobby löschen", exc)
        self.worker(lambda: self.v5_runtime.delete(lobby_id), done, fail)
