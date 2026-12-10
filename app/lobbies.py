"""V5 persistent lobby domain/storage. No network or emulator writes.

The host record is authoritative. A guest record is an offline cache, never
a source for host state. All session presence is transient.
"""
import copy
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import threading
import time

SCHEMA = 1
_ID = re.compile(r"[0-9a-f]{32}")
_SECRET = re.compile(r"[0-9a-f]{64}")
_LOCK = threading.RLock()


def new_id():
    return secrets.token_hex(16)


def new_secret():
    return secrets.token_hex(32)


def checked_id(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("Ungültige Lobby- oder Spieler-ID.")
    return value


def credential_digest(secret):
    if not isinstance(secret, str) or not _SECRET.fullmatch(secret):
        raise ValueError("Ungültiger Mitgliedsschlüssel.")
    return hashlib.sha256(secret.encode("ascii")).hexdigest()


def offline_state(state):
    """Preserve run/deaths/identity corrections, never restore online presence."""
    state = copy.deepcopy(state)
    state["connected"] = [False, False]
    state["game"] = [False, False]
    state["generating"] = [False, False]
    state["seed_exists"] = [None, None]
    state["live"] = [None, None]
    for inventory in state.get("observations", [{}, {}]):
        for mon in inventory.values():
            mon["source"] = "offline"
    return state


def current_pair(state, row):
    if row["status"] in ("Tot", "Verloren"):
        return True
    if not all(state["live"]):
        return False
    observed = [{m["id"] for m in info.get("mons", [])} for info in state["live"]]
    return all(ident in observed[p] if ident else bool(row["mons"][p])
               for p, ident in enumerate(row.get("ids", [None, None])))


def fresh_view(state):
    """No old living tracked member is displayed until it is observed again.

    Unknown/missing inventory is not evidence of death. Keep the durable row
    (including manual corrections) so a later valid snapshot can restore it.
    """
    result = copy.deepcopy(state)
    observed = [
        {m["id"] for m in (info or {}).get("mons", [])}
        for info in state["live"]
    ]
    rows = []
    for row in result["pairs"]:
        if row["status"] in ("Tot", "Verloren"):
            rows.append(row)
            continue
        ids = row.get("ids", [None, None])
        if all(state["live"]) and all(
            ident in observed[p] if ident else bool(row["mons"][p])
            for p, ident in enumerate(ids)
        ):
            rows.append(row)
    result["pairs"] = rows
    return result


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    fd, name = tempfile.mkstemp(prefix=".lobby-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _name(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 80:
        raise ValueError("Lobby-Name muss 1–80 Zeichen haben.")
    return value.strip()


def _validate(record, lobby_id):
    if not isinstance(record, dict) or record.get("schema") != SCHEMA or record.get("id") != lobby_id:
        raise ValueError("Ungültige Lobby-Datei.")
    if record.get("role") not in ("host", "guest"):
        raise ValueError("Ungültige Lobby-Rolle.")
    checked_id(record["owner"])
    _name(record["name"])
    checked_id(record["local_player"])
    if (record["role"] == "host") != (record["owner"] == record["local_player"]):
        raise ValueError("Ungültige Eigentümer-Zuordnung.")
    state = record["state"]
    if not isinstance(state, dict) or type(state.get("run")) is not int or state["run"] < 1:
        raise ValueError("Ungültiger Run.")
    if type(state.get("rev")) is not int or state["rev"] < 0 or not isinstance(state.get("run_token"), str):
        raise ValueError("Ungültige Run-Revision.")
    if not isinstance(state.get("pairs"), list) or not isinstance(state.get("observations"), list) or len(state["observations"]) != 2 or not all(isinstance(x, dict) for x in state["observations"]):
        raise ValueError("Ungültiger Pokémon-Bestand.")
    return record


class LobbyStore:
    def __init__(self, root):
        self.root = Path(root)
        self.list_errors = []

    def identity(self):
        with _LOCK:
            path = self.root / "identity.json"
            if not path.exists():
                _write(path, {"id": new_id(), "secret": new_secret()})
            value = _read(path)
            checked_id(value["id"])
            credential_digest(value["secret"])
            return value

    def _paths(self, lobby_id):
        folder = self.root / checked_id(lobby_id)
        return folder / "lobby.json", folder / "lobby.previous.json", folder / "deleted.json"

    def load(self, lobby_id):
        with _LOCK:
            path, backup, deleted = self._paths(lobby_id)
            if deleted.exists():
                raise FileNotFoundError("Lobby wurde gelöscht.")
            try:
                return _validate(_read(path), lobby_id)
            except (OSError, ValueError, KeyError, TypeError):
                return _validate(_read(backup), lobby_id)

    def save(self, record):
        with _LOCK:
            lobby_id = checked_id(record["id"])
            _validate(record, lobby_id)
            path, backup, deleted = self._paths(lobby_id)
            if deleted.exists():
                raise ValueError("Gelöschte Lobby darf nicht wiederhergestellt werden.")
            if record["local_player"] != self.identity()["id"]:
                raise PermissionError("Lobby gehört nicht zu diesem Profil.")
            record = copy.deepcopy(record)
            record["state"] = offline_state(record["state"])
            record["updated"] = time.time()
            if path.exists() or backup.exists():
                previous = self.load(lobby_id)
                for key in ("role", "owner", "local_player"):
                    if previous[key] != record[key]:
                        raise PermissionError("Lobby-Identität darf nicht geändert werden.")
                if record["state"]["rev"] < previous["state"]["rev"]:
                    raise ValueError("Veralteter Lobby-Stand.")
                if record["state"]["rev"] == previous["state"]["rev"] and record["state"]["run_token"] != previous["state"]["run_token"]:
                    raise ValueError("Widersprüchliche Run-Revision.")
                # Copy only a validated previous record; don't overwrite a good
                # recovery copy with corrupt primary bytes.
                _write(backup, previous)
            _write(path, record)
            if not backup.exists():
                _write(backup, record)
            return record

    def create(self, name, state):
        identity = self.identity()
        record = dict(schema=SCHEMA, id=new_id(), role="host",
                      owner=identity["id"], local_player=identity["id"],
                      name=_name(name), invite=secrets.token_urlsafe(24),
                      member=None, endpoint=None, state=offline_state(state),
                      seed_job=None)
        return self.save(record)

    def list(self):
        self.list_errors = []
        if not self.root.exists():
            return []
        rows = []
        for folder in self.root.iterdir():
            if folder.is_dir() and _ID.fullmatch(folder.name):
                try:
                    rows.append(self.load(folder.name))
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    if not (folder / "deleted.json").exists():
                        self.list_errors.append((folder.name, str(exc)))
                    continue
        return sorted(rows, key=lambda x: x["updated"], reverse=True)

    def claim(self, lobby_id, invite, player_id, secret):
        """First claim fixes the guest; later claims require its credential."""
        with _LOCK:
            row = self.load(lobby_id)
            if row["role"] != "host":
                raise PermissionError("Nur der Host verwaltet Mitglieder.")
            checked_id(player_id)
            digest = credential_digest(secret)
            if player_id == row["owner"]:
                raise PermissionError("Host kann nicht gleichzeitig Gast sein.")
            member = row["member"]
            if member is None:
                if not isinstance(invite, str) or not hmac.compare_digest(invite, row["invite"]):
                    raise PermissionError("Lobby-Code falsch.")
                row["member"] = {"id": player_id, "digest": digest}
                row = self.save(row)
            elif member["id"] != player_id or not hmac.compare_digest(member["digest"], digest):
                raise PermissionError("Lobby hat bereits ein festes Mitglied.")
            return row

    def public(self, row):
        return {key: copy.deepcopy(row[key]) for key in ("id", "name", "owner", "state")}

    def cache_guest(self, public, endpoint):
        """Only call after authenticating the host. Never accept guest uploads."""
        identity = self.identity()
        lobby_id = checked_id(public["id"])
        checked_id(public["owner"])
        if not isinstance(endpoint, str) or len(endpoint) > 1024:
            raise ValueError("Ungültige Host-Adresse.")
        row = dict(schema=SCHEMA, id=lobby_id, name=_name(public["name"]),
                   role="guest", owner=public["owner"], local_player=identity["id"],
                   endpoint=endpoint, state=offline_state(public["state"]))
        return self.save(row)

    def delete(self, lobby_id):
        with _LOCK:
            row = self.load(lobby_id)
            if row["role"] != "host" or row["owner"] != self.identity()["id"]:
                raise PermissionError("Nur der Lobby-Ersteller darf löschen.")
            path, backup, deleted = self._paths(lobby_id)
            # Tombstone before deleting copies: interrupted deletion cannot
            # resurrect the lobby. Keep no run data in the tombstone.
            _write(deleted, {"id": lobby_id, "owner": row["owner"], "member": row.get("member"), "deleted": time.time()})
            path.unlink(missing_ok=True)
            backup.unlink(missing_ok=True)


    def deletion_notice(self, lobby_id, player_id, secret):
        """Recognize former guests after deletion even when another lobby is hosted."""
        with _LOCK:
            _, _, deleted = self._paths(lobby_id)
            if not deleted.is_file():
                return None
            value = _read(deleted)
            member = value.get("member")
            if not member or member["id"] != player_id or not hmac.compare_digest(member["digest"], credential_digest(secret)):
                raise PermissionError("Mitgliedsschlüssel ungültig.")
            return {"id": lobby_id, "owner": value["owner"], "deleted": True}

    def apply_remote_deletion(self, lobby_id, owner):
        """Apply an authenticated host's deletion notice to this guest cache."""
        with _LOCK:
            row = self.load(lobby_id)
            if row["role"] != "guest" or row["owner"] != owner:
                raise PermissionError("Löschmeldung passt nicht zur Gast-Lobby.")
            path, backup, deleted = self._paths(lobby_id)
            _write(deleted, {"id": lobby_id, "owner": owner, "deleted": time.time()})
            path.unlink(missing_ok=True)
            backup.unlink(missing_ok=True)


def start_seed_job(state):
    """Durable two-party coordination; no ROM or save side effects here."""
    if not all(state["connected"]) or any(state["game"]) or any(state["generating"]):
        raise ValueError("Beide Spieler müssen verbunden und ihre Spiele geschlossen sein.")
    return dict(id=new_id(), base_token=state["run_token"], phase="prepare",
                prepared=[False, False], installed=[False, False], errors=[None, None])


def seed_report(job, player, action, error=None):
    if type(player) is not int or player not in (0, 1):
        raise ValueError("Ungültiger Spieler.")
    job = copy.deepcopy(job)
    if action == "failed" and job["phase"] in ("prepare", "install"):
        job["errors"][player] = str(error or "Fehlgeschlagen")[:500]
        job["phase"] = "rollback"
    elif action == "prepared" and job["phase"] == "prepare":
        job["prepared"][player] = True
        if all(job["prepared"]):
            job["phase"] = "install"
    elif action == "installed" and job["phase"] == "install":
        job["installed"][player] = True
        if all(job["installed"]):
            job["phase"] = "commit"
    else:
        raise ValueError("Seed-Auftrag befindet sich in einer anderen Phase.")
    return job


def commit_seed_job(state, job):
    """Only once both local installations have succeeded; caller persists atomically."""
    if job["phase"] != "commit" or not all(job["installed"]) or job["base_token"] != state["run_token"]:
        raise ValueError("Seed-Auftrag noch nicht abgeschlossen oder veraltet.")
    import core
    initial = state["run"] == 1 and not any(state["seeded"]) and not state["pairs"] and not any(state["badges"])
    result = core.fresh(state["run"] if initial else state["run"] + 1)
    # Archive only after both installations committed, never during prepare/rollback.
    result["archived_deaths"] = (list(state.get("archived_deaths", [0,0,0])) if initial
                                 else core.death_statistics(state)[0])
    result["death_stats_from"] = state.get("death_stats_from", state["run"])
    result["players"] = list(state["players"])
    result["connected"] = list(state["connected"])
    result["seeded"] = [True, True]
    result["seed_exists"] = [True, True]
    result["rev"] = state["rev"] + 1
    return result
