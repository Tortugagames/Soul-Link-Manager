"""Per-lobby local ROM/save profiles for the one Pokémon-Y title slot.

Azahar uses one active Y archive per configured storage. Switch only with the
emulator closed, park the old archive on the same volume, and recover an
interrupted switch from a journal. No other title or cheat file is touched.
"""
import json
import os
from pathlib import Path
import shutil
import threading

import engine
from lobbies import checked_id, _write
from seed_transaction import _file_signature, _tree_signature

LOCAL = "standalone"
_LOCK = threading.RLock()


def _slot(value):
    return LOCAL if value == LOCAL else checked_id(value)


def _read(path):
    engine.no_links(path)
    return json.loads(path.read_text(encoding="utf-8"))


def _safe_write(path, data):
    engine.no_links(path)
    _write(path, data)


class GameProfiles:
    def __init__(self, root, *, closed=None):
        self.root = Path(root)
        self.closed = closed or engine.assert_closed

    def _base(self, cfg):
        if not str(cfg.get("output", "")).strip():
            raise ValueError("ROM-Ausgabeordner fehlt.")
        out = engine.clean_path(cfg["output"])
        engine.no_links(out)
        out = out.resolve()
        parent = engine.save_parent(cfg.get("saveParent", "")).resolve()
        engine.no_links(out)
        engine.no_links(parent)
        if not out.is_dir():
            raise ValueError("ROM-Ausgabeordner fehlt.")
        return out, parent

    def _binding_path(self, lobby_id):
        return self.root / checked_id(lobby_id) / "game-profile.json"

    def bind(self, lobby_id, cfg):
        with _LOCK:
            lobby_id = checked_id(lobby_id)
            out, parent = self._base(cfg)
            profile = self._binding_path(lobby_id)
            target = out / "SoulLinkLobbies" / lobby_id
            engine.no_links(target)
            if profile.exists():
                data = _read(profile)
                if data.get("id") != lobby_id or data.get("base_output") != str(out) or data.get("saveParent") != str(parent):
                    raise ValueError("Gespeicherte Lobby-Pfade weichen ab. Stelle die ursprünglichen Pfade wieder her.")
                if data.get("output") != str(target):
                    raise ValueError("Ungültiger Lobby-ROM-Pfad.")
                if not target.is_dir():
                    raise ValueError("Gespeicherter Lobby-ROM-Ordner fehlt.")
                return data
            if target.exists():
                raise ValueError("Lobby-ROM-Ordner existiert ohne Profil. Keine automatische Übernahme.")
            target.mkdir(parents=True, exist_ok=False)
            data = dict(id=lobby_id, base_output=str(out), output=str(target),
                        saveParent=str(parent), seed_token=None, seed_signature=None)
            _safe_write(profile, data)
            return data

    def _paths(self, parent):
        root = parent.parent.parent / ".slm-playthroughs"
        return root, root / "active.json", root / "switch.json", root / "slots"

    def _active(self, parent):
        root, active, journal, slots = self._paths(parent)
        engine.no_links(active)
        if active.exists():
            return _slot(_read(active)["slot"])
        if journal.exists() or (slots.is_dir() and any(slots.iterdir())):
            raise ValueError("Aktive Spielstand-Zuordnung fehlt. Keine automatische Verschiebung.")
        return LOCAL

    def current(self, cfg):
        _, parent = self._base(cfg)
        return self._active(parent)

    def _pending(self):
        if not self.root.exists():
            return False
        for path in self.root.glob("*/seed-jobs/*.json"):
            record = _read(path)
            if record.get("phase") not in ("committed", "rolled_back"):
                return True
        return False

    def _park(self, slots, slot):
        path = slots / _slot(slot)
        engine.no_links(path)
        return path

    def _recover_switch(self, parent):
        root, active, journal, slots = self._paths(parent)
        record = _read(journal)
        source, dest = _slot(record["from"]), _slot(record["to"])
        if source == dest or record.get("saveParent") != str(parent):
            raise ValueError("Ungültiges Spielstand-Wechseljournal.")
        target = parent / engine.TITLE_FOLDER
        engine.assert_save_safe(target)
        current_park, next_park = self._park(slots, source), self._park(slots, dest)
        old_sig, new_sig = record["old"], record["new"]
        installed = self._active(parent)
        if installed not in (source, dest):
            raise ValueError("Spielstand-Zuordnung hat sich geändert.")
        current = _tree_signature(target)
        parked = _tree_signature(current_park)
        following = _tree_signature(next_park)
        if installed == source:
            if old_sig is not None and parked is None:
                if current != old_sig or following != new_sig:
                    raise ValueError("Alter Spielstand stimmt nicht mit Wechseljournal überein.")
                os.replace(target, current_park)
                current = None
                parked = old_sig
            if parked != old_sig:
                raise ValueError("Gesicherter Spielstand stimmt nicht mit Wechseljournal überein.")
            if following is not None:
                if following != new_sig or current is not None:
                    raise ValueError("Ziel-Spielstand ist nicht eindeutig.")
                os.replace(next_park, target)
                current = new_sig
                following = None
            if current != new_sig or following is not None:
                raise ValueError("Spielstand-Wechsel ist nicht eindeutig.")
            _safe_write(active, {"slot": dest})
        elif current != new_sig or parked != old_sig or following is not None:
            raise ValueError("Aktiver Spielstand passt nicht zum Wechseljournal.")
        journal.unlink()
        return dest

    def activate(self, lobby_id, cfg):
        """Return config for the selected slot. Same-slot resume is non-destructive."""
        with _LOCK:
            if engine.PREVIEW:
                raise RuntimeError("Testversion darf keine echten Spielstände umschalten.")
            slot = _slot(lobby_id)
            out, parent = self._base(cfg)
            profile = self.bind(slot, cfg) if slot != LOCAL else None
            root, active, journal, slots = self._paths(parent)
            engine.no_links(root)
            if journal.exists():
                self.closed(cfg)
                if self._pending():
                    raise ValueError("Seed-Auftrag muss vor dem Profilwechsel abgeschlossen werden.")
                self._recover_switch(parent)
            current = self._active(parent)
            if current != slot:
                self.closed(cfg)
                if self._pending():
                    raise ValueError("Seed-Auftrag muss vor dem Profilwechsel abgeschlossen werden.")
                target = parent / engine.TITLE_FOLDER
                engine.assert_save_safe(target)
                slots.mkdir(parents=True, exist_ok=True)
                engine.no_links(slots)
                current_park, next_park = self._park(slots, current), self._park(slots, slot)
                if current_park.exists():
                    raise ValueError("Aktiver Spielstand hat bereits eine Parkkopie; Wechsel verweigert.")
                old_sig, new_sig = _tree_signature(target), _tree_signature(next_park)
                _safe_write(active, {"slot": current})
                _safe_write(journal, dict(**{"from": current, "to": slot}, saveParent=str(parent), old=old_sig, new=new_sig))
                self._recover_switch(parent)
            return dict(cfg, output=profile["output"] if profile else str(out), saveParent=str(parent))

    def config(self, lobby_id, cfg):
        """Never implicitly switch an active game while reading or launching."""
        with _LOCK:
            slot = _slot(lobby_id)
            out, parent = self._base(cfg)
            _, _, journal, _ = self._paths(parent)
            if journal.exists() or self._active(parent) != slot:
                raise ValueError("Der richtige Spielstand ist nicht aktiv.")
            if slot == LOCAL:
                return dict(cfg, output=str(out), saveParent=str(parent))
            profile = self.bind(slot, cfg)
            return dict(cfg, output=profile["output"], saveParent=profile["saveParent"])

    def adopt_existing(self, lobby_id, cfg):
        """Explicit import: copy the standalone seed/save; never discard the original."""
        with _LOCK:
            if engine.PREVIEW:
                raise RuntimeError("Testversion darf keine echten Spielstände übernehmen.")
            self.closed(cfg)
            out, parent = self._base(cfg)
            root, active, journal, slots = self._paths(parent)
            if journal.exists() or self._active(parent) != LOCAL or self._pending():
                raise ValueError("Übernahme nur aus dem aktiven Einzelspieler-Profil ohne Seed-Auftrag.")
            profile = self.bind(lobby_id, cfg)
            if profile.get("seed_token"):
                raise ValueError("Lobby hat bereits einen Seed.")
            source = out / engine.DEST
            engine.no_links(source)
            if not source.is_file() or engine.program_id(source) != engine.TITLE:
                raise ValueError("Kein gültiger bisheriger Pokémon-Y-Seed.")
            target = parent / engine.TITLE_FOLDER
            engine.assert_save_safe(target)
            rom = Path(profile["output"]) / engine.DEST
            # Establish the current owner before creating the first parked copy.
            _safe_write(active, {"slot": LOCAL})
            slots.mkdir(parents=True, exist_ok=True)
            parked = self._park(slots, lobby_id)
            old_rom, old_save = _file_signature(source), _tree_signature(target)
            if rom.exists() or parked.exists():
                raise ValueError("Lobby enthält bereits Dateien; keine automatische Überschreibung.")
            rom_tmp = rom.with_name(".adopt-seed.tmp")
            save_tmp = parked.with_name("." + lobby_id + ".adopt-tmp")
            for path in (rom_tmp, save_tmp):
                engine.no_links(path)
                if path.exists():
                    raise ValueError("Unterbrochene Übernahme muss geprüft werden.")
            try:
                shutil.copy2(source, rom_tmp)
                if old_save is not None:
                    shutil.copytree(target, save_tmp)
                if _file_signature(rom_tmp) != old_rom or _tree_signature(save_tmp) != old_save:
                    raise ValueError("Übernommene Daten stimmen nicht überein.")
                if _file_signature(source) != old_rom or _tree_signature(target) != old_save:
                    raise ValueError("Bisherige Daten haben sich geändert.")
                os.replace(rom_tmp, rom)
                if old_save is not None:
                    os.replace(save_tmp, parked)
            finally:
                rom_tmp.unlink(missing_ok=True)
                if save_tmp.exists():
                    _tree_signature(save_tmp)
                    shutil.rmtree(save_tmp)
            return profile

    def mark_seed(self, lobby_id, cfg, run_token):
        with _LOCK:
            if not isinstance(run_token, str) or not run_token:
                raise ValueError("Run-Token fehlt.")
            active_cfg = self.config(lobby_id, cfg)
            profile = self.bind(lobby_id, cfg)
            rom = Path(active_cfg["output"]) / engine.DEST
            engine.no_links(rom)
            if not rom.is_file() or engine.program_id(rom) != engine.TITLE:
                raise ValueError("Kein gültiger Seed für diesen Run.")
            profile.update(seed_token=run_token, seed_signature=_file_signature(rom))
            _safe_write(self._binding_path(lobby_id), profile)
            return profile

    def seed_exists(self, lobby_id, cfg, run_token):
        try:
            active_cfg = self.config(lobby_id, cfg)
            profile = self.bind(lobby_id, cfg)
            rom = Path(active_cfg["output"]) / engine.DEST
            return bool(profile.get("seed_token") == run_token and
                        profile.get("seed_signature") is not None and
                        _file_signature(rom) == profile["seed_signature"] and
                        engine.program_id(rom) == engine.TITLE)
        except (OSError, ValueError, KeyError, TypeError):
            return False
