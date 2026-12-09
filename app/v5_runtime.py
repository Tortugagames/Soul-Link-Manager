"""V5 lobby lifecycle adapter. Stores session selection outside the program.

An update is a temporary disconnect, not a deletion. Resume requests are
persistent until a connection succeeds or the user explicitly cancels.
"""
from pathlib import Path
import copy
import threading
import core
from lobbies import LobbyStore, checked_id, _write, _read
from lobby_session import LobbySession, LobbyHTTPServer, LobbyClient, TERMINAL
from game_profiles import GameProfiles
from seed_participant import SeedParticipant
import online

DEFAULT_RELAY = "https://soul-link-relay.emulatoruser1337.workers.dev"


class Runtime:
    def __init__(self, data_root, *, profiles=None):
        self.root = Path(data_root) / "lobbies"
        self.store = LobbyStore(self.root)
        self.profiles = profiles or GameProfiles(self.root)
        self.participant = SeedParticipant(self.profiles)
        self.resume_path = self.root / "resume-after-update.json"
        self.server = None
        self.session = None
        self.client = None
        self.thread = None
        self.online_relay = None
        self.online_delete_lock = threading.RLock()

    def relay_setting(self):
        path = self.root / 'relay-origin.json'
        return online.origin(_read(path)['url']) if path.exists() else DEFAULT_RELAY

    def set_relay_setting(self, url):
        url = online.origin(url)
        _write(self.root / 'relay-origin.json', {'url':url})
        return url

    def relay_info(self, lobby_id):
        path = self.root / checked_id(lobby_id) / "online.json"
        return _read(path) if path.exists() else {}

    def relay_for(self, lobby_id):
        row = self.relay_info(lobby_id)
        return online.origin(row["url"]) if row.get("enabled", True) and row.get("url") else ""

    def record(self, lobby_id):
        return self.store.load(lobby_id)

    def list(self):
        return self.store.list()

    def create(self, name, player):
        state = core.fresh()
        state["players"][0] = player
        return self.store.create(name, state)

    def remember_resume(self, lobby_id):
        row = self.record(lobby_id)
        _write(self.resume_path, dict(id=row["id"], role=row["role"]))

    def resume_request(self):
        if not self.resume_path.exists():
            return None
        row = _read(self.resume_path)
        lobby_id = checked_id(row["id"])
        current = self.record(lobby_id)
        if current["role"] != row["role"]:
            raise ValueError("Gespeicherte Wiederverbindung passt nicht zur Lobby.")
        return current

    def clear_resume(self, lobby_id=None):
        if not self.resume_path.exists():
            return
        if lobby_id is None or _read(self.resume_path).get("id") == lobby_id:
            self.resume_path.unlink(missing_ok=True)

    def host(self, lobby_id, player, address=("0.0.0.0", 8765), *, online_url=None):
        if self.server or self.client:
            raise ValueError("Bereits mit einer Lobby verbunden.")
        session = LobbySession(self.store, lobby_id)
        url = self.relay_for(lobby_id) if online_url is None else online_url
        relay = online.HostRelay(session, url) if url else None
        server = LobbyHTTPServer(("127.0.0.1", 0) if relay else address, session)
        server.token = relay.code if relay else session.record["invite"]
        try:
            session.presence(0, True)
            state = session.state
            if state["players"][0] != player:
                session.action(0, dict(kind="name", value=player,
                    rev=state["rev"], run_token=state["run_token"]))
            if relay:
                relay.start()
                previous = self.relay_info(lobby_id)
                origins = list(dict.fromkeys([*previous.get("origins", []), *([previous["url"]] if previous.get("url") else []), url]))
                _write(self.root / checked_id(lobby_id) / "online.json", {"url": url, "enabled": True, "origins": origins})
            elif online_url == "":
                previous = self.relay_info(lobby_id)
                if previous: _write(self.root / checked_id(lobby_id) / "online.json", {**previous, "enabled": False})
            thread = threading.Thread(target=server.serve_forever,
                kwargs={"poll_interval": .1}, daemon=True)
            thread.start()
        except BaseException:
            if relay: relay.close()
            server.server_close()
            session.presence(0, False)
            raise
        self.online_relay = relay
        self.server, self.session, self.thread = server, session, thread
        return session.envelope()

    def join(self, endpoint, player, *, invite=None, lobby_id=None):
        if self.server or self.client:
            raise ValueError("Bereits mit einer Lobby verbunden.")
        client = online.OnlineClient(self.store, endpoint) if endpoint.startswith(online.PREFIX) else LobbyClient(self.store, endpoint)
        value = client.connect(player, invite=invite, lobby_id=lobby_id)
        self.client = client
        return value

    def close(self):
        """Close transport only; never clear a run or switch any game files."""
        if self.online_relay:
            self.online_relay.close()
            self.online_relay = None
        if self.session and not self.session.deleted:
            self.session.presence(0, False)
            self.session.presence(1, False)
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(2)
        if self.client:
            try:
                self.client.heartbeat(connected=False)
            except (OSError, ValueError):
                # Host timeout handles a lost final heartbeat.
                pass
        self.server = self.session = self.client = self.thread = None

    def pending(self, envelope):
        job = (envelope or {}).get("seed_job")
        return bool(job and job["phase"] not in TERMINAL)

    def flush_online_deletions(self, lobby_id=None):
        """Retry encrypted notices without recreating a deleted local lobby."""
        with self.online_delete_lock:
            paths = [self.root / checked_id(lobby_id) / "online-delete.json"] if lobby_id else list(self.root.glob("*/online-delete.json"))
            complete = True
            for path in paths:
                if not path.is_file() or not (path.parent / "deleted.json").is_file():
                    continue
                try:
                    record = _read(path)
                    ident = checked_id(path.parent.name)
                    if record["id"] != ident: raise ValueError("Löschmeldung passt nicht zur Lobby.")
                    remaining = []
                    for url in record["origins"]:
                        try:
                            result = online.RelayTransport(url, ident).post("delete", online.host_key(self.store.identity(), ident), {"box": record["box"]}, timeout=6)
                            if result.get("ok") is not True: raise OSError("Löschmeldung nicht bestätigt.")
                        except (OSError, ValueError, KeyError, TypeError):
                            remaining.append(url)
                    if remaining:
                        _write(path, {**record, "origins": remaining})
                        complete = False
                    else:
                        path.unlink(missing_ok=True)
                except (OSError, ValueError, KeyError, TypeError):
                    complete = False
            return complete

    def delete(self, lobby_id):
        with self.online_delete_lock:
            row = self.record(lobby_id)
            if row["role"] != "host":
                raise PermissionError("Nur der Lobby-Ersteller darf löschen.")
            if self.pending(row):
                raise ValueError("Seed-Auftrag zuerst sicher abschließen.")
            info = self.relay_info(lobby_id)
            origins = list(dict.fromkeys([*info.get("origins", []), *([info["url"]] if info.get("url") else [])]))
            if origins:
                for url in origins: online.origin(url)
                # Store the encrypted notice BEFORE irreversible local deletion;
                # flush only once the local deletion tombstone exists.
                _write(self.root / checked_id(lobby_id) / "online-delete.json",
                       {"id": lobby_id, "origins": origins, "box": online.deletion_box(row)})
            if self.session and self.session.record["id"] == lobby_id:
                self.session.delete()
            else:
                self.store.delete(lobby_id)
            self.clear_resume(lobby_id)
            return self.flush_online_deletions(lobby_id)
