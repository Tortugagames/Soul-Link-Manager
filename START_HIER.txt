# Soul Link Manager 4.3.0

Windows-Desktop-Anwendung für Pokémon Y Randomized Soul Link Nuzlockes. Keine Kampfhilfen, Spoiler oder kostenpflichtigen APIs.

## Start

Python 3.10+ (mit Tkinter), Java, Universal Pokémon Randomizer ZX und Azahar werden vorausgesetzt. ZIP vollständig entpacken und einmal `Start_Manager.bat` öffnen. Die App erstellt automatisch eine Windows-Startmenü-Verknüpfung namens **Soul Link Manager** (Soul-Ball-Icon), die direkt `pythonw.exe` verwendet. Bei einer bestehenden Installation wird der bekannte alte BAT-Starter automatisch ersetzt; benutzerdefinierte Starter bleiben unverändert. Unter Einstellungen kann die Verknüpfung repariert werden. Windows benötigt eventuell einen Moment, bis sie in der Suche erscheint.

## Änderungen in 4.3.0

- Crimson, Amethyst, Midnight, Forest, Ivory und Monochrome; einklappbare Navigation, abgerundete Panels, animierte Hover-Effekte, responsives Layout.
- Übersicht mit manuell gepflegtem Fortschritt, Regel-Level-Cap und Startaktionen. Statistikfilter nach Spieler, Zeitraum und Run, Diagramme und eigener Friedhof. Ältere Runs ohne gespeicherte Zeitstempel erscheinen unter dem Zeitraum „Alle“.
- Moderne App-Dialoge, automatische lokale Design- und Fenstereinstellungen, Speichern gültiger Randomizer-Einstellungen nach Bestätigung der Original-ROM, Logdateien.
- Konsolenloser Windows-Start, Schutz vor doppelten Instanzen, integrierter Ein-Klick-Updater ohne Changelog.

## Daten

Persönliche Daten liegen unter `%LOCALAPPDATA%\SoulLinkManager`. Updates ersetzen ausschließlich Programmcode. Die Randomizer-/Schnellstart-Engine bleibt gegenüber 4.2.1 unverändert. Bei einem neuen Seed wird `RandomizedSeed.cxi` ersetzt und der Pokémon-Y-Spielstandordner `00055e00` nach erfolgreicher ROM-Generierung gelöscht; die Startvorlage samt Metadaten wird optional eingesetzt, Superbonbons optional 2 × 999. Cheats werden nicht verändert. Alte Save States nicht laden.

## Tests

`python -m unittest discover -s app` prüft die Logik. Die Oberfläche wurde in einer grafischen Testumgebung geprüft. Native Windows-Startmenü-Verknüpfung, Taskleisten-Icon und Neustart nach echtem GitHub-Update benötigen einen Windows-Praxistest. Keine Spielstände, ROMs oder Configs werden verteilt.
