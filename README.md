SOUL LINK MANAGER V4.2

UPDATE VON V4.1:
ZIP direkt in deinen bisherigen Programmordner entpacken und die
Programmdateien ersetzen. Alte config.json, tracker.json und start_template.bin
nicht loeschen. Start_Manager.bat starten. Beim ersten Start werden die Daten
nach %LOCALAPPDATA%\SoulLinkManager kopiert. Die alten Dateien bleiben erhalten.
Bei einer neuen Installation daneben wird ein eindeutig erkannter alter Ordner
uebernommen. Mehrere alte Ordner: Auswahl beim Start.

NEUINSTALLATION (z. B. dein Mate):
ZIP entpacken und Start_Manager.bat starten. Jeder Windows-Nutzer hat eigene
Einstellungen, Statistik und Startvorlage. Es werden keine ROMs verteilt.
Python 3.10+ sowie Java, Azahar und Universal Pokemon Randomizer ZX erforderlich.

UPDATES:
Unten links auf Update suchen / Update installieren klicken. Die App laedt die
neuere Version direkt, prueft alle Dateien und startet neu. Kein Changelog.
Laufende ROM-Erstellung oder aktive Lobby zuerst abschliessen / trennen.
Die lokale Konfiguration, ROM, Spielstand und Cheats bleiben unberuehrt.

GitHub-Ziel: Tortugagames/Soul-Link-Manager, Branch main.
Das Repository muss die Programmdateien und update.json enthalten und
fuer anonyme Downloads oeffentlich sein. Bis dahin ist der Update-Server
noch nicht erreichbar. Keine Konfigurationsdateien hochladen.

Bei neuen Releases Versionsnummer in app/version.py erhoehen und
python build_manifest.py ausfuehren. Alle Programmdateien und update.json
in einem gemeinsamen Commit veroeffentlichen. Keine Benutzerdaten committen.

Windows-/Azahar-End-to-End-Test steht noch aus. Spielstand-Reset und
Schnellstart entsprechen V4.1. Die Superbonbons bleiben optional.
