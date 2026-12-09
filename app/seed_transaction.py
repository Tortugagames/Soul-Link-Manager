"""Local two-phase seed installation for V5.

Prepare only writes private staging paths. Install retains old ROM and Y save
on their original volumes. The durable journal survives a process restart.
No cleanup of backups until the host confirms the distributed commit.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading

import engine
from lobbies import checked_id, _write

_LOCK = threading.RLock()


def _file_signature(path):
    engine.no_links(path)
    if not path.exists():
        return None
    if not path.is_file():
        raise ValueError(f"Keine normale Datei: {path}")
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns]


def _tree_signature(path):
    engine.no_links(path)
    if not path.exists():
        return None
    if not path.is_dir():
        raise ValueError(f"Kein normaler Ordner: {path}")
    entries = []
    def fail(exc):
        raise exc
    for root, dirs, files in os.walk(path, followlinks=False, onerror=fail):
        for name in sorted(dirs + files):
            item = Path(root) / name
            if engine.is_link(item):
                raise ValueError(f"Verknüpfung im Spielstand: {item}")
            relative = item.relative_to(path).as_posix()
            entries.append([relative, None if item.is_dir() else _file_signature(item)])
    return sorted(entries)


class SeedTransaction:
    def __init__(self, journal_root, lobby_id, job_id, cfg, *, closed=None, runner=None):
        self.lobby_id = checked_id(lobby_id)
        self.job_id = checked_id(job_id)
        self.closed = closed or engine.assert_closed
        self.runner = runner or subprocess.run
        self.cfg = engine.validate(cfg)
        self.out = Path(self.cfg["output"])
        self.parent = Path(self.cfg["saveParent"])
        self.dest = self.out / engine.DEST
        self.target = self.parent / engine.TITLE_FOLDER
        self.rom_work = self.out / (".slm-seed-" + self.job_id)
        self.save_work = self.parent / (".slm-seed-" + self.job_id)
        if self.rom_work == self.save_work or self.rom_work.is_relative_to(self.save_work) or self.save_work.is_relative_to(self.rom_work):
            raise ValueError("Überlappende Seed-Arbeitsordner.")
        self.stage_out = self.rom_work / "new"
        self.stage_parent = self.save_work / "title" / "00040000"
        self.new_rom = self.stage_out / engine.DEST
        self.new_save = self.stage_parent / engine.TITLE_FOLDER
        self.old_rom = self.rom_work / "old.cxi"
        self.old_save = self.save_work / "old-save"
        self.journal = Path(journal_root) / self.lobby_id / "seed-jobs" / (self.job_id + ".json")
        engine.no_links(self.journal)

    def _record(self):
        engine.no_links(self.journal)
        value = json.loads(self.journal.read_text(encoding="utf-8"))
        if value.get("lobby_id") != self.lobby_id or value.get("job_id") != self.job_id:
            raise ValueError("Seed-Journal passt nicht zur Lobby.")
        if value.get("output") != str(self.out) or value.get("saveParent") != str(self.parent):
            raise ValueError("Seed-Pfade wurden seit der Vorbereitung geändert.")
        return value

    def _save(self, record, phase, **fields):
        record = dict(record, phase=phase, **fields)
        engine.no_links(self.journal)
        _write(self.journal, record)
        return record

    def _safe(self):
        self.closed(self.cfg)
        engine.assert_save_safe(self.target)
        for path in (self.out, self.parent, self.dest, self.rom_work, self.save_work,
                     self.new_rom, self.new_save, self.old_rom, self.old_save):
            engine.no_links(path)

    def _signatures(self):
        return _file_signature(self.dest), _tree_signature(self.target)

    def _check_old(self, record):
        if self._signatures() != (record["original_rom"], record["original_save"]):
            raise ValueError("ROM oder Spielstand wurde seit der Vorbereitung geändert.")

    def prepare(self, progress=lambda *args: None):
        with _LOCK:
            if engine.PREVIEW:
                raise RuntimeError("Testversion darf keine echten Spielstände ändern.")
            self._safe()
            if self.journal.exists():
                record = self._record()
                if record["phase"] in ("prepared", "installed"):
                    return record
                raise ValueError("Vorhandener Seed-Auftrag muss zuerst wiederhergestellt werden.")
            if self.rom_work.exists() or self.save_work.exists():
                raise ValueError("Seed-Arbeitsordner existiert ohne Journal.")
            original_rom, original_save = self._signatures()
            record = self._save(dict(lobby_id=self.lobby_id, job_id=self.job_id,
                                     output=str(self.out), saveParent=str(self.parent),
                                     original_rom=original_rom, original_save=original_save),
                                "preparing")
            try:
                self.stage_out.mkdir(parents=True, exist_ok=False)
                self.stage_parent.mkdir(parents=True, exist_ok=False)
                # The existing generator only operates on these private paths.
                # If an older starter template needs metadata, copy it from the
                # current Y save; never move or reset the current archive.
                if self.cfg.get("use_template") and not engine.template_metadata().exists():
                    metadata = engine.read_save_metadata(self.target / "data" / "00000001.metadata")
                    dummy = self.new_save / "data"
                    dummy.mkdir(parents=True, exist_ok=False)
                    (dummy / "00000001.metadata").write_bytes(metadata)
                staged_cfg = dict(self.cfg, output=str(self.stage_out), saveParent=str(self.stage_parent))
                engine.generate(staged_cfg, progress, runner=self.runner, closed=lambda _: self.closed(self.cfg))
                self._safe()
                self._check_old(record)
                if engine.program_id(self.new_rom) != engine.TITLE:
                    raise ValueError("Vorbereitete ROM ist ungültig.")
                return self._save(record, "prepared", new_rom=_file_signature(self.new_rom),
                                  new_save=_tree_signature(self.new_save))
            except Exception:
                # The live targets have never been moved at this stage.
                self._save(record, "prepare_failed")
                raise

    def install(self):
        with _LOCK:
            self._safe()
            record = self._record()
            if record["phase"] == "installed":
                return record
            if record["phase"] != "prepared":
                raise ValueError("Seed muss vorbereitet oder wiederhergestellt werden.")
            self._check_old(record)
            if _file_signature(self.new_rom) != record["new_rom"] or _tree_signature(self.new_save) != record["new_save"]:
                raise ValueError("Vorbereitete Dateien wurden verändert.")
            if self.old_rom.exists() or self.old_save.exists():
                raise ValueError("Unerwartete Backup-Dateien.")
            record = self._save(record, "installing")
            try:
                # Same-volume renames. The journal plus existence checks allow
                # rollback after any interruption between the individual moves.
                if record["original_rom"] is not None:
                    os.replace(self.dest, self.old_rom)
                os.replace(self.new_rom, self.dest)
                if record["original_save"] is not None:
                    os.replace(self.target, self.old_save)
                if record["new_save"] is not None:
                    os.replace(self.new_save, self.target)
                if self._signatures() != (record["new_rom"], record["new_save"]):
                    raise RuntimeError("Installierte Dateien stimmen nicht mit der Vorbereitung überein.")
                return self._save(record, "installed")
            except Exception:
                # Do not silently restore or erase anything; the coordinator
                # must request rollback, and the launcher must remain blocked.
                self._save(record, "rollback_required")
                raise

    def _restore_one(self, target, stage, backup, before, after, signature):
        current = signature(target)
        saved = signature(backup)
        staged = signature(stage)
        if saved is not None:
            if saved != before:
                raise ValueError("Backup wurde verändert; manuelle Wiederherstellung erforderlich.")
            if current is not None:
                if after is None or current != after or staged is not None:
                    raise ValueError("Unerwartete Zieldatei; Backup bleibt erhalten.")
                os.replace(target, stage)
            os.replace(backup, target)
            return
        if before is not None:
            if current != before:
                raise ValueError("Alte Datei fehlt; Wiederherstellung nicht eindeutig.")
            return
        if current is not None:
            if after is None or current != after or staged is not None:
                raise ValueError("Unerwartete neue Datei; keine automatische Entfernung.")
            os.replace(target, stage)

    def _cleanup(self):
        # Only exact per-job working directories; no symlinks/junctions anywhere.
        for path in (self.rom_work, self.save_work):
            if path.exists():
                _tree_signature(path)
                shutil.rmtree(path)

    def rollback(self):
        with _LOCK:
            self._safe()
            record = self._record()
            if record["phase"] == "rolled_back":
                self._cleanup()
                return record
            if record["phase"] in ("committing", "committed"):
                raise ValueError("Bestätigter Run darf nicht zurückgerollt werden.")
            if record["phase"] in ("preparing", "prepare_failed", "prepared"):
                # No install has started. Do not compare/modify live files;
                # a user may have changed them independently during staging.
                if self.old_rom.exists() or self.old_save.exists():
                    raise ValueError("Unerwartete Backups; automatische Löschung verweigert.")
            elif record["phase"] in ("installing", "installed", "rollback_required"):
                record = self._save(record, "rollback_required")
                self._restore_one(self.target, self.new_save, self.old_save,
                                  record["original_save"], record["new_save"], _tree_signature)
                self._restore_one(self.dest, self.new_rom, self.old_rom,
                                  record["original_rom"], record["new_rom"], _file_signature)
                self._check_old(record)
            else:
                raise ValueError("Unbekannter Seed-Journalstatus.")
            # Record the irreversible decision before removing staging files.
            record = self._save(record, "rolled_back")
            self._cleanup()
            return record

    def commit(self, result_token):
        """Call only after an authenticated host reports this exact job done."""
        with _LOCK:
            record = self._record()
            if not isinstance(result_token, str) or not result_token:
                raise ValueError("Bestätigter Run-Token fehlt.")
            if record["phase"] in ("committing", "committed"):
                if record.get("result_token") != result_token:
                    raise ValueError("Widersprüchliche Run-Bestätigung.")
                if _file_signature(self.dest) != record["new_rom"]:
                    raise ValueError("Bestätigte ROM wurde verändert; kein automatisches Umbenennen.")
            elif record["phase"] == "installed":
                self._safe()
                if self._signatures() != (record["new_rom"], record["new_save"]):
                    raise ValueError("Installierter Seed wurde vor Bestätigung verändert.")
                record = self._save(record, "committing", result_token=result_token)
            else:
                raise ValueError("Lokaler Seed ist noch nicht installiert.")
            self._cleanup()
            return self._save(record, "committed")
