"""Free-tier HTTPS relay adapter for the existing V5 lobby protocol.

The relay is a trusted transport, not an authoritative game server. TLS protects
traffic in transit; the relay provider can read it. No game files are uploaded.
"""
import base64
import hashlib
import hmac
import json
import re
import threading
import time
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError, URLError

from lobby_session import LobbyClient, SessionChanged, PROTOCOL, LIMIT, _NoRedirect
from lobbies import checked_id

PREFIX = "SLM51-"
MAX_WIRE = LIMIT + 65536
INVITE = re.compile(r"[A-Za-z0-9_-]{32}")
ORIGIN = re.compile(r"https://[a-z0-9](?:[a-z0-9.-]{0,180})\.workers\.dev")


def origin(value):
    if not isinstance(value, str) or not ORIGIN.fullmatch(value):
        raise ValueError("Bitte die HTTPS-Adresse des kostenlosen Soul-Link-Relays (workers.dev) eingeben.")
    return value


def invitation(url, lobby_id, invite):
    origin(url)
    checked_id(lobby_id)
    if not isinstance(invite, str) or not INVITE.fullmatch(invite):
        raise ValueError("Ungültiger Online-Lobby-Schlüssel.")
    raw = json.dumps([url, lobby_id, invite], separators=(",", ":")).encode("ascii")
    return PREFIX + base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def parse_code(code):
    if not isinstance(code, str) or not code.startswith(PREFIX) or len(code) > 1024:
        raise ValueError("Ungültiger Online-Lobby-Code.")
    try:
        part = code[len(PREFIX):]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", part):
            raise ValueError()
        url, lobby_id, invite = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        if invitation(url, lobby_id, invite) != code:
            raise ValueError()
        return url, lobby_id, invite
    except (ValueError, TypeError, UnicodeError) as exc:
        raise ValueError("Ungültiger Online-Lobby-Code.") from exc


def guest_key(lobby_id, invite):
    return hmac.new(invite.encode("ascii"), ("relay-guest:" + lobby_id).encode("ascii"), hashlib.sha256).hexdigest()


def host_key(identity, lobby_id):
    return hmac.new(bytes.fromhex(identity["secret"]), ("relay-host:" + lobby_id).encode("ascii"), hashlib.sha256).hexdigest()


class RelayTransport:
    def __init__(self, url, lobby_id):
        self.url = origin(url)
        self.lobby_id = checked_id(lobby_id)
        self.opener = build_opener(ProxyHandler({}), _NoRedirect())

    def post(self, route, key, payload, timeout=16):
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(data) > MAX_WIRE:
            raise ValueError("Online-Lobby-Nachricht zu groß.")
        req = Request(self.url + "/v1/" + self.lobby_id + "/" + route, data=data,
                      headers={"Content-Type": "application/json", "Authorization": "Bearer " + key,
                               "Cache-Control": "no-store", "User-Agent": "SoulLinkManager/5.1"})
        try:
            with self.opener.open(req, timeout=timeout) as response:
                raw = response.read(MAX_WIRE + 1)
        except HTTPError as exc:
            if exc.code in (429, 503):
                raise OSError("Kostenloses Relay ausgelastet oder Tageslimit erreicht. Später erneut verbinden.") from exc
            if exc.code == 409:
                raise OSError("Online-Lobby gerade nicht erreichbar. Erneut verbinden.") from exc
            if exc.code == 403:
                raise ValueError("Online-Lobby-Code ungültig oder Host noch nicht verfügbar.") from exc
            raise OSError("Online-Relay antwortet nicht korrekt (HTTP %s)." % exc.code) from exc
        except (URLError, TimeoutError) as exc:
            raise OSError("Online-Relay nicht erreichbar oder Host offline.") from exc
        if len(raw) > MAX_WIRE:
            raise ValueError("Online-Relay-Antwort zu groß.")
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError("Ungültige Online-Relay-Antwort.")
        return value


class OnlineClient(LobbyClient):
    def __init__(self, store, code, *, transport=None):
        url, lobby_id, invite = parse_code(code)
        super().__init__(store, "http://127.0.0.1:8765")
        self.endpoint = code
        self.room_id = lobby_id
        self.invite = invite
        self.key = guest_key(lobby_id, invite)
        self.transport = transport or RelayTransport(url, lobby_id)

    def connect(self, name, *, invite=None, lobby_id=None):
        if lobby_id is not None and lobby_id != self.room_id:
            raise ValueError("Online-Code gehört zu einer anderen Lobby.")
        return super().connect(name, invite=self.invite, lobby_id=lobby_id)

    def _call(self, **payload):
        result = self.transport.post("guest", self.key, dict(protocol=PROTOCOL, **payload))
        if "error" in result:
            if result.get("session_changed"):
                raise SessionChanged(result["error"])
            raise ValueError(result["error"])
        value = result.get("result")
        if not isinstance(value, dict) or value.get("protocol") != PROTOCOL or value.get("id") != self.room_id:
            raise ValueError("Online-Antwort gehört nicht zur Lobby.")
        return value


class HostRelay:
    def __init__(self, session, url, *, transport=None):
        self.session = session
        row = session.record
        self.code = invitation(url, row["id"], row["invite"])
        self.guest_key = guest_key(row["id"], row["invite"])
        self.key = host_key(session.store.identity(), row["id"])
        self.transport = transport or RelayTransport(url, row["id"])
        self.stop_event = threading.Event()
        self.thread = None
        self.error = None
        self.connected = False

    def _exchange(self, answer=None):
        return self.transport.post("host", self.key, {"guest_key": self.guest_key, "answer": answer})

    def start(self):
        # A failed online setup must not silently open a public/LAN listener.
        result = self.transport.post("register", self.key, {"guest_key": self.guest_key})
        if result.get("ok") is not True:
            raise OSError("Online-Relay konnte die Lobby nicht registrieren.")
        self.connected = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def handle(self, item):
        ident = checked_id(item["id"])
        try:
            value = self.session.guest_request(item["payload"])
            return {"id": ident, "result": value}
        except SessionChanged as exc:
            return {"id": ident, "error": str(exc), "session_changed": True}
        except (PermissionError, ValueError, KeyError, TypeError, OSError) as exc:
            return {"id": ident, "error": str(exc) or "Lobby-Anfrage abgelehnt."}

    def _loop(self):
        answer = None
        delay = 1
        while not self.stop_event.is_set():
            try:
                result = self._exchange(answer)
                self.connected, self.error, delay = True, None, 1
                answer = None
                if self.stop_event.is_set():
                    break
                item = result.get("request")
                if item is not None:
                    answer = self.handle(item)
            except Exception as exc:
                self.connected, self.error = False, str(exc)
                if self.stop_event.wait(delay):
                    break
                delay = min(delay * 2, 30)
        self.connected = False

    def close(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(1)
