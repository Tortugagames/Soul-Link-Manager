"""V5 authenticated persistent lobby transport, independent of Tk.

For LAN or private VPN only. The HTTP transport is not encrypted by itself.
No guest can submit a complete authoritative state or execute host operations.
"""
import copy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import hmac
import json
import threading
import time
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError

import core
from lobbies import checked_id, credential_digest, fresh_view, new_id, offline_state
from lobbies import start_seed_job, seed_report, commit_seed_job

PROTOCOL = 50
LIMIT = 2 * 1024 * 1024
ACTIONS = frozenset(("snapshot", "name", "encounter", "status", "assign",
                     "classify", "correct", "correct_death", "progress", "ready"))
TERMINAL = frozenset(("done", "aborted"))


class SessionChanged(ValueError):
    pass


class LobbySession:
    def __init__(self, store, lobby_id):
        self.store = store
        self.lock = threading.RLock()
        self.record = store.load(lobby_id)
        if self.record["role"] != "host":
            raise PermissionError("Nur der Ersteller darf diese Lobby hosten.")
        self.state = offline_state(self.record["state"])
        self.state["rev"] += 1
        self.session_id = new_id()
        self.guest_seen = None
        self.deleted = False
        self._publish(self.state)

    def _publish(self, state, **changes):
        record = dict(self.record, state=state, **changes)
        saved = self.store.save(record)
        self.record = saved
        self.state = copy.deepcopy(state)

    def pending(self):
        job = self.record.get("seed_job")
        return bool(job and job["phase"] not in TERMINAL)

    def ready(self):
        return not self.deleted and not self.pending() and core.lobby_ready(self.state) and all(self.state["live"])

    def view(self):
        with self.lock:
            return fresh_view(self.state)

    def _envelope(self):
        return dict(protocol=PROTOCOL, id=self.record["id"], owner=self.record["owner"],
                    name=self.record["name"], session=self.session_id,
                    state=copy.deepcopy(self.state), ready=self.ready(),
                    seed_job=copy.deepcopy(self.record.get("seed_job")))

    def envelope(self):
        with self.lock:
            return self._envelope()

    def _authenticate(self, payload):
        if payload.get("id") != self.record["id"]:
            raise PermissionError("Falsche Lobby.")
        member = self.record.get("member")
        digest = credential_digest(payload.get("secret"))
        if not member or payload.get("player_id") != member["id"] or not hmac.compare_digest(digest, member["digest"]):
            raise PermissionError("Mitgliedsschlüssel ungültig.")

    def presence(self, player, connected, game=False, generating=False, seed_exists=None, fresh=None):
        with self.lock:
            if self.deleted:
                raise ValueError("Lobby wurde gelöscht.")
            if type(player) is not int or player not in (0, 1):
                raise ValueError("Ungültiger Spieler.")
            n = core.presence(self.state, player, connected is True, game is True,
                              generating is True, seed_exists)
            if fresh is False and n["live"][player] is not None:
                if n is self.state:
                    n = copy.deepcopy(n)
                    n["rev"] += 1
                n["live"][player] = None
                for mon in n["observations"][player].values():
                    mon["source"] = "offline"
            if n is not self.state:
                self._publish(n)
            return self._envelope()

    def expire(self, now=None):
        with self.lock:
            if not self.deleted and self.guest_seen is not None:
                now = time.monotonic() if now is None else now
                if now - self.guest_seen > 8:
                    self.presence(1, False)
                    self.guest_seen = None

    def action(self, player, op):
        with self.lock:
            if self.deleted:
                raise ValueError("Lobby wurde gelöscht.")
            if type(player) is not int or player not in (0, 1):
                raise ValueError("Ungültiger Spieler.")
            kind = op.get("kind")
            if kind not in ACTIONS:
                raise PermissionError("Diese Aktion ist nicht freigegeben.")
            if not self.state["connected"][player]:
                raise ValueError("Spieler nicht verbunden.")
            if op.get("run_token") != self.state["run_token"] or op.get("rev") != self.state["rev"]:
                raise ValueError("Stand geändert. Bitte erneut versuchen.")
            if kind != "name" and self.pending():
                raise ValueError("Gemeinsamer Seed-Auftrag läuft.")
            if kind == "snapshot":
                if not self.state["game"][player] or not self.state["seeded"][player]:
                    raise ValueError("Spiel oder Seed nicht bereit.")
            elif kind != "name" and not self.ready():
                raise ValueError("Beide Spielstände müssen frisch eingelesen sein.")
            n = core.apply(self.state, {**op, "player": player})
            if kind == "snapshot" and n["live"][player] is not None:
                # A valid current saved badge count is authoritative, not a
                # monotonic maximum from a previous session or restored save.
                badges = n["live"][player].get("badges")
                if type(badges) is int and 0 <= badges <= 8:
                    previous = self.state["badges"][player]
                    n["badges"][player] = previous if badges == 8 and previous in (9, 10) else badges
            if n != self.state:
                self._publish(n)
            return self._envelope()

    def begin_seed(self):
        with self.lock:
            if self.deleted or self.pending():
                raise ValueError("Lobby gelöscht oder Seed-Auftrag bereits aktiv.")
            previous = self.record.get("seed_job")
            if previous and previous["phase"] == "done" and not all(v is True for v in self.state["seed_exists"]):
                raise ValueError("Beide Spieler müssen die vorige Seed-Installation erst bestätigen.")
            job = start_seed_job(self.state)
            job["rolled_back"] = [False, False]
            n = copy.deepcopy(self.state)
            n["rev"] += 1
            self._publish(n, seed_job=job)
            return self._envelope()

    def report_seed(self, player, job_id, action, error=None):
        with self.lock:
            if self.deleted or type(player) is not int or player not in (0, 1):
                raise ValueError("Ungültiger Seed-Bericht.")
            job = self.record.get("seed_job")
            if not job or job["id"] != job_id:
                raise ValueError("Seed-Auftrag hat gewechselt.")
            if action == "prepared" and job["prepared"][player]:
                return self._envelope()
            if action == "installed" and job["installed"][player]:
                return self._envelope()
            if action == "rolled_back" and job["rolled_back"][player]:
                return self._envelope()
            if action == "failed" and job["phase"] in ("rollback", "aborted"):
                return self._envelope()
            if action == "rolled_back" and job["phase"] == "rollback":
                job = copy.deepcopy(job)
                job["rolled_back"][player] = True
                if all(job["rolled_back"]):
                    job["phase"] = "aborted"
            else:
                job = seed_report(job, player, action, error)
            if job["phase"] == "commit":
                n = commit_seed_job(self.state, job)
                job["phase"] = "done"
                job["result_token"] = n["run_token"]
            else:
                n = copy.deepcopy(self.state)
                n["rev"] += 1
            # Run and job status are in the same durable record.
            self._publish(n, seed_job=job)
            return self._envelope()

    def delete(self):
        with self.lock:
            if self.pending():
                raise ValueError("Seed-Auftrag zuerst sicher abschließen.")
            self.store.delete(self.record["id"])
            self.deleted = True
            self.state = offline_state(self.state)

    def guest_request(self, payload):
        with self.lock:
            if payload.get("protocol") != PROTOCOL:
                raise ValueError("Beide Manager benötigen das Lobby-Protokoll V5.")
            kind = payload.get("kind")
            if kind != "discover" and payload.get("id") != self.record["id"]:
                notice = self.store.deletion_notice(payload.get("id"), payload.get("player_id"), payload.get("secret"))
                if notice:
                    return dict(protocol=PROTOCOL, **notice)
                raise PermissionError("Andere Lobby aktiv.")
            if kind == "discover":
                if self.deleted:
                    raise ValueError("Lobby nicht verfügbar.")
                invite = payload.get("invite")
                if not isinstance(invite, str) or not hmac.compare_digest(invite, self.record["invite"]):
                    raise PermissionError("Lobby-Code falsch.")
                return dict(protocol=PROTOCOL, id=self.record["id"], owner=self.record["owner"], name=self.record["name"])
            if self.deleted:
                self._authenticate(payload)
                return dict(protocol=PROTOCOL, id=self.record["id"], owner=self.record["owner"], deleted=True)
            if kind == "join":
                if payload.get("id") != self.record["id"]:
                    raise PermissionError("Falsche Lobby.")
                self.record = self.store.claim(self.record["id"], payload.get("invite"), payload.get("player_id"), payload.get("secret"))
                # Repeated join while online must not fabricate a game closure.
                if not self.state["connected"][1]:
                    self.presence(1, True)
                self.guest_seen = time.monotonic()
                name = str(payload.get("name", "")).strip()[:40]
                if name and self.state["players"][1] != name:
                    self.action(1, dict(kind="name", value=name, rev=self.state["rev"], run_token=self.state["run_token"]))
                return self._envelope()
            self._authenticate(payload)
            if payload.get("session") != self.session_id:
                raise SessionChanged("Host-Sitzung gewechselt.")
            if kind == "heartbeat":
                if payload.get("run_token") != self.state["run_token"]:
                    # An old heartbeat may not overwrite readiness for a new run.
                    return self._envelope()
                connected = payload.get("connected") is True
                self.guest_seen = time.monotonic() if connected else None
                return self.presence(1, connected, payload.get("game"), payload.get("generating"), payload.get("seed_exists"), payload.get("fresh"))
            if not self.state["connected"][1]:
                raise SessionChanged("Gast muss sich erneut verbinden.")
            self.guest_seen = time.monotonic()
            if kind == "action":
                return self.action(1, payload["op"])
            if kind == "seed_report":
                return self.report_seed(1, payload.get("job_id"), payload.get("action"), payload.get("error"))
            raise PermissionError("Diese Gast-Aktion ist nicht freigegeben.")


class LobbyHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, value):
        raw = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        if self.path != "/lobby":
            return self.reply(404, {"error": "Unbekannter Endpunkt."})
        try:
            self.connection.settimeout(4)
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= LIMIT:
                raise ValueError("Ungültige Anfragegröße.")
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("Ungültige Anfrage.")
            value = self.server.session.guest_request(payload)
        except SessionChanged as exc:
            return self.reply(409, {"error": str(exc), "session_changed": True})
        except PermissionError as exc:
            return self.reply(403, {"error": str(exc)})
        except (ValueError, KeyError, TypeError, OSError) as exc:
            return self.reply(400, {"error": str(exc) or "Ungültige Anfrage."})
        self.reply(200, value)


class LobbyHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, session):
        self.session = session
        super().__init__(address, LobbyHandler)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _endpoint(value):
    parsed = urlsplit(value)
    if parsed.scheme != "http" or not parsed.hostname or parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("Host-Adresse muss eine lokale HTTP-Adresse mit Port sein.")
    if parsed.port is None:
        raise ValueError("Host-Port fehlt.")
    return value.rstrip("/")


class LobbyClient:
    def __init__(self, store, endpoint):
        self.store = store
        self.endpoint = _endpoint(endpoint)
        self.identity = store.identity()
        self.opener = build_opener(ProxyHandler({}), _NoRedirect())
        self.lobby_id = None
        self.owner = None
        self.session_id = None
        self.latest = None
        self.name = ""
        self.connected = False

    def _call(self, **payload):
        data = json.dumps(dict(protocol=PROTOCOL, **payload), ensure_ascii=False).encode("utf-8")
        if len(data) > LIMIT:
            raise ValueError("Lobby-Anfrage zu groß.")
        req = Request(self.endpoint + "/lobby", data=data, headers={"Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=4) as response:
                raw = response.read(LIMIT + 1)
        except HTTPError as exc:
            try:
                error = json.loads(exc.read(65536))
            except (ValueError, OSError):
                raise ValueError("Host-Anfrage fehlgeschlagen.") from exc
            if error.get("session_changed"):
                raise SessionChanged(error.get("error")) from exc
            raise ValueError(error.get("error", "Host-Anfrage fehlgeschlagen.")) from exc
        if len(raw) > LIMIT:
            raise ValueError("Lobby-Antwort zu groß.")
        value = json.loads(raw)
        if value.get("protocol") != PROTOCOL:
            raise ValueError("Host verwendet nicht das V5-Protokoll.")
        return value

    def _credentials(self):
        # Do not reuse the actual profile secret across different hosts.
        secret = hmac.new(bytes.fromhex(self.identity["secret"]), self.lobby_id.encode("ascii"), hashlib.sha256).hexdigest()
        return dict(id=self.lobby_id, player_id=self.identity["id"], secret=secret)

    def _accept(self, value):
        if value.get("id") != self.lobby_id or value.get("owner") != self.owner:
            raise ValueError("Host-Identität stimmt nicht mit der gespeicherten Lobby überein.")
        if value.get("deleted") is True:
            self.store.apply_remote_deletion(self.lobby_id, self.owner)
            self.latest = None
            self.connected = False
            raise FileNotFoundError("Der Host hat diese Lobby gelöscht.")
        self.session_id = checked_id(value["session"])
        previous = self.latest
        if not previous or previous["state"]["rev"] != value["state"]["rev"] or previous["session"] != value["session"]:
            self.store.cache_guest(value, self.endpoint)
        self.latest = value
        self.connected = bool(value["state"]["connected"][1])
        return value

    def connect(self, name, *, invite=None, lobby_id=None):
        self.name = str(name).strip()[:40]
        if lobby_id is not None:
            row = self.store.load(lobby_id)
            if row["role"] != "guest":
                raise PermissionError("Eigene Lobby kann nicht als Gast geöffnet werden.")
            self.lobby_id, self.owner = row["id"], row["owner"]
        else:
            discovered = self._call(kind="discover", invite=invite)
            self.lobby_id, self.owner = checked_id(discovered["id"]), checked_id(discovered["owner"])
        return self._accept(self._call(kind="join", invite=invite, name=self.name, **self._credentials()))

    def _request(self, kind, **payload):
        try:
            return self._accept(self._call(kind=kind, session=self.session_id, **self._credentials(), **payload))
        except (OSError, SessionChanged):
            self.connected = False
            raise

    def heartbeat(self, *, connected=True, game=False, generating=False, seed_exists=None, fresh=None):
        if not self.latest:
            raise ValueError("Zuerst mit der Lobby verbinden.")
        try:
            return self._request("heartbeat", run_token=self.latest["state"]["run_token"],
                                 connected=connected, game=game, generating=generating, seed_exists=seed_exists, fresh=fresh)
        except SessionChanged:
            if not connected:
                raise
            # Rejoin only for presence; never silently replay a mutating action.
            previous_token = self.latest["state"]["run_token"]
            self.connect(self.name, lobby_id=self.lobby_id)
            if self.latest["state"]["run_token"] != previous_token:
                game, generating, seed_exists = False, False, False
            return self._request("heartbeat", run_token=self.latest["state"]["run_token"],
                                 connected=connected, game=game, generating=generating, seed_exists=seed_exists, fresh=False)

    def action(self, kind, **fields):
        state = self.latest["state"]
        return self._request("action", op={**fields, "kind": kind, "rev": state["rev"], "run_token": state["run_token"]})

    def report_seed(self, job_id, action, error=None):
        return self._request("seed_report", job_id=job_id, action=action, error=error)
