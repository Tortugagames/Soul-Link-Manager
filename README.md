# V5.1.6 – Level-Cap Seed-Kompatibilität

- Hotfix für neu randomisierte Seeds mit anderem Main-Code-Gesamthash.
  Statt eines identischen Gesamt-Hashes prüft die Beta den vollständigen
  Speicherlayout-Fingerabdruck, sieben konkrete XP-Funktionssignaturen,
  den freien Codebereich und weiterhin den exakten Battle-CRO-Fingerabdruck.
  Nicht kompatible ROM-Varianten werden weiterhin vor dem Austausch abgelehnt.
  Bestehende Lobbys und Spielstände bleiben unverändert.

# V5.1.5 – optionales natives Level-Cap (Beta)

- Im Randomizer **Kampf-EP-Limit in neuen Seed einbauen (Beta)** aktivieren.
  Die Option ist pro Spieler lokal und bei vorhandenen Einstellungen zunächst
  ausgeschaltet. Sie benötigt weder den Manager während des Spiels, noch RPC,
  Cloudflare oder eine Änderung des Lobby-Protokolls.
- Unterstützt den getesteten Pokémon-Y-1.0-Build bei identischem Main-Code-
  und DllBattle-Fingerabdruck (ab V5.1.6 alternativ kompatible Main-Code-Signaturen). Normale Seed-Erstellung bleibt ohne die Option
  unverändert. Bei einem nicht unterstützten Seed bricht die Vorbereitung
  vor dem Austausch von ROM und Spielstand ab; es wird kein ungepatchter Seed
  unter einer aktivierten Level-Cap-Option installiert.
- Kampferfahrung wird vor der Vergabe auf den vom eigenen Ordenstand bestimmten
  XP-Schwellenwert begrenzt. Caps: 12, 25, 32, 34, 37, 42, 48, 59, 65.
  Überschüssige Kampf-XP werden verworfen. Die native Test-ROM startete beim
  Anwender und der Level-Cap-Test mit vier Orden war erfolgreich.
- **Beta-Grenzen:** Weitere Ordenwechsel, EXP-Share-/Fang-XP-Sonderfälle,
  andere ROM-Revisionen und die Ordenerkennung über unterschiedliche
  Installationen sind noch nicht einzeln im Emulator verifiziert.
  Superbonbons, Pension und Freischaltung nach den Top Vier bzw. dem Champ
  sind noch nicht begrenzt/implementiert. Der Cap bleibt nach acht Orden 65.
  Bereits überlevelte Pokémon werden nicht zurückgestuft.
- Bestehende Seeds werden nicht nachträglich gepatcht. Updates ersetzen
  ausschließlich Programmdateien. Lobby-, Spielstand- und Netzwerkcode
  sind unverändert; die normale bestätigte neue Run-Erstellung nutzt
  weiterhin die vorhandene sichere Seed-Transaktion.

---

# Soul Link Manager V5.0.0 – Lobby Update

## Installation / gemeinsamer Start (Windows)

1. Vor dem ersten V5-Praxistest Azahar schließen und vorhandene eigene ROMs sowie Pokémon-Y-Spielstände separat sichern. Beide Manager müssen V5.0.0 verwenden.
2. Bestehende Installation V4.6.3: temporäre V4-Lobby trennen und über „Jetzt updaten“ aktualisieren. Der Updater ersetzt nur Programmdateien. Eine bereits gelöschte V4-Lobby wird nicht nachträglich zu einer V5-Lobby.
3. Neue Installation: [Main-ZIP herunterladen](https://github.com/Tortugagames/Soul-Link-Manager/archive/refs/heads/main.zip), vollständig in einen normalen beschreibbaren Ordner entpacken und Start_Manager.bat ausführen. Python 3.10+ mit Tkinter ist erforderlich (getestet mit 3.12); keine pip-Pakete nötig.
4. Jeder Spieler benötigt seine eigenen lokalen Dateien: Azahar, Java, PokeRandoZX.jar, eine eigene rechtmäßig bezogene Pokémon-Y-ROM und eine kompatible .rnqs-Randomizer-Einstellungsdatei. Unter Einstellungen → Pfade die eigene Einrichtung und den Pokémon-Y-Spielstandordner prüfen, bestätigen und speichern. Die ZIP enthält keine ROMs, Spielstände, Java oder Emulatoren.
5. In Azahar unter Konfiguration → Debug RPC Server aktivieren, danach Azahar schließen. UDP 45987 bleibt nur lokal; nicht im Netzwerk freigeben.
6. Beide PCs müssen sich über LAN oder ein privates VPN erreichen können. Bei Windows-Firewallabfrage nur das benötigte vertrauenswürdige private Netzwerk zulassen. Der Host erstellt unter Lobby eine neue benannte Lobby; der Gast gibt die erreichbare Host-IP (bei VPN die VPN-IP), Port 8765 und den Lobby-Code ein. Den HTTP-Port nicht ins öffentliche Internet weiterleiten. Kein Cloud-Dienst und kein GitHub-Konto für den Download nötig.
7. Beide Emulatoren geschlossen lassen. Der Host startet „Gemeinsamen Seed erstellen“. Beide Manager führen ihre lokalen Randomizer aus. Erst nach beiderseitiger Installation wird der gemeinsame Run übernommen; anschließend startet jeder Manager sein Spiel. Die Einstellungen/ROMs bleiben lokal; es werden keine ROM-Dateien übertragen.
8. Sobald beide Spiele und Seeds bereit und die aktuellen Spieldaten eingelesen sind, erscheinen die Run-Tabs. Im Spiel regelmäßig speichern, damit Box-Pokémon und Orden aktualisiert werden.

## Fortsetzen und Aktualisieren

- Pokémon Y schließen beendet die Lobby nicht. Manager schließen bzw. Verbindungsverlust trennt die Sitzung; die Lobby bleibt lokal gespeichert. Beim nächsten Start gespeicherte Lobby fortsetzen/verbinden. Der Host muss erreichbar sein; bei geänderter Adresse kann der Gast sie bearbeiten.
- V5-Lobbys, Mitgliedschaften, Run-Zähler und Friedhof bleiben über künftige Updates erhalten. Während des Neustarts wird die Verbindung kurz unterbrochen; die Manager versuchen danach die gespeicherte Lobby erneut zu öffnen. Ein offener Seed-Auftrag muss zuerst abgeschlossen werden.
- Jede V5-Lobby besitzt eigene lokale ROM-/Spielstandzuordnungen. Vorhandene Standalone-Daten werden nicht automatisch einer neuen Lobby zugeordnet; der erste gemeinsame Seed startet einen neuen Run.
- Nur der Ersteller darf eine Lobby löschen. ROM und Spielstand bleiben zur Sicherheit lokal erhalten. Ein offline befindlicher Gast kann die Löschmeldung erst erhalten, wenn der Host wieder erreichbar ist und ein entsprechender Endpunkt antwortet.
- Einstellungen → Entwickler enthält die persistente synthetische Testlobby. Sie verändert keine echten ROMs oder Spielstände.

**Teststand:** 177 automatisierte Windows-Tests einschließlich Tk-Oberfläche, synchronisierter Test-Spieler, Rollback und Update-Wiederverbindung bestanden. Die tatsächliche gemeinsame Nutzung zweier echter Azahar-Installationen sowie echte Geschenk-Pokémon sind noch nicht praktisch geprüft. V4.6.3 bleibt unter backup/v4.6.3 gesichert.

---

## Historische Versionshinweise (V4)

# Soul Link Manager 4.6.2 – Fensterstabilität

## Neu in 4.6.2

- Windows verwaltet wieder den nativen Fensterrahmen und das Verschieben, Minimieren, Maximieren und Andocken. Die eigene synchrone Nachrichtenweiterleitung beim Ziehen und die Änderungen am nativen Fensterstil wurden entfernt.
- Die Titelleiste wird, soweit Windows dies unterstützt, passend zum gewählten Theme eingefärbt. Der leuchtende V4.6.1-Header, alle Karten, Icons, Farben und die Seitenleiste bleiben erhalten. Die native Titelleiste liegt nun oberhalb des Design-Headers; die Fensterknöpfe werden nicht doppelt angezeigt.
- Der Header wird nur neu gerendert, wenn sich seine Größe oder Palette ändert. Reine Positionsänderungen verursachen kein erneutes Rendering.
- Keine Änderungen am Updater, an der Spiel-/Lobby-Logik oder an persönlichen Daten. Windows-Praxistest für das konkrete Absturzproblem steht noch aus.

# Soul Link Manager 4.6.1 – Reference UI

## Neu in 4.6.1

- Referenzdesign mit transparenter Navigation, leuchtendem aktivem Tab, größeren Outline-Icons, Typografie und Abständen. Einheitliche 56-Pixel-Buttons, kantengeglättete Karten, Status-Pills und ein dezent beleuchtetes Pokéball-Landschaftsmotiv im freien Bereich der Seitenleiste. Die bisherigen Tab-Inhalte und Reihenfolge bleiben erhalten.
- Neue integrierte Windows-Titelleiste: native Rahmen-, Taskleisten- und Fensterfunktionen bleiben erhalten, Schaltflächen für Minimieren, Maximieren und Schließen liegen in der Kopfzeile. Wenn Windows das Ausblenden der nativen Leiste nicht zulässt, bleibt sie als Fallback erhalten. Der echte Windows-Praxistest steht noch aus.
- Soul-Link-/Friedhof-Karten mit größeren, responsiven Sprites, vertikaler Trennlinie und abgerundeten Statusanzeigen. Aktionsbuttons nutzen die verfügbare Breite und umbrechen bei Platzmangel.
- Alle sechs Themes unterstützt; keine Änderungen an Randomizer-, Lobby-, Tracker-, Run- oder Update-Logik. Keine neuen Python-Abhängigkeiten.
- Darstellung in den grafischen Tests anhand tatsächlicher Tk-Fenster geprüft. Skalierung, Schrift und native Fensterdetails können unter Windows abweichen.

# Soul Link Manager 4.6.0 – Design Update

## Neu in 4.6.0

- Einheitliche dunkle, leicht abgestufte und abgerundete Oberflächen, fließender Akzent in der neuen Kopfzeile, Versionsanzeige, größere Überschriften mit Outline-Icon-Kacheln. Alle sechs Themes bleiben erhalten; Navigation, Tabs, Funktionen und bestehende Update-/Lobby-/Seed-Logik bleiben unverändert.
- Soul Links und Friedhof verwenden dieselben höheren, abgerundeten Karten mit größeren Pokémon-Sprites und farblich umrandeten Statusanzeigen. Auswahl und Korrekturfunktionen bleiben erhalten.
- Statistik: Todesfälle werden als Strichliste in Fünfergruppen samt exakter Anzahl angezeigt; bei Platzmangel wird die Zahl der Fünfergruppen zusammengefasst. Kein festes Maximum. Die Todesursache eines bereits verlorenen Paars wird nicht erneut einem anderen Spieler zugerechnet. Ordenfortschritt bleibt in der Übersicht.
- Neuer räumlich schattierter Pokéball mit variabler Drehgeschwindigkeit, Schatten und dynamischen Windspuren, ohne zusätzliche Bibliotheken. Animation läuft nur während der Seed-Erstellung im Randomizer-Tab.
- Die UI wurde anhand der Designvorlage umgesetzt, nicht als statisches Bild eingebunden. Schrift, native Fensterelemente und Größen können je nach Betriebssystem/Skalierung abweichen. Windows-Praxistest weiterhin offen.

# Soul Link Manager 4.5.7 – Update-Integrität

## Neu in 4.5.7

- Die Versionsprüfung erfolgt weiterhin alle zehn Sekunden; eine zusätzliche, auf drei Minuten begrenzte GitHub-API-Prüfung erkennt veraltete Raw-Manifeste.
- Bei der Installation wird ein einzelner unveränderlicher Commit aufgelöst. Manifest und sämtliche Programmdateien stammen aus diesem Commit, nicht aus beweglichen Main-Branch-URLs.
- Bei einer Prüfsummenabweichung des Raw-Downloads wird die entsprechende Datei über die GitHub Contents API desselben Commits geladen. Auch dieser Download muss exakt zur SHA-256-Prüfsumme passen.
- Bei endgültiger Abweichung werden Commit, erwartete und empfangene Prüfsumme im manager.log protokolliert. Der bestehende Programmstand bleibt unverändert.
- Die API ist öffentlich und benötigt keinen API-Key; die zusätzliche Prüfung ist zur Schonung des GitHub-Ratenlimits begrenzt. Ein echter Windows-/Netzwerktest steht noch aus.
- Einmalige Offline-Reparatur: Bei älteren Updatern den Manager schließen und ausschließlich die Dateien des mitgelieferten app-Ordners in den vorhandenen app-Ordner kopieren. Keine Neuinstallation, keine Änderungen an ROM, Spielstand oder lokalen Einstellungen.

# Soul Link Manager 4.5.6 – Echter Seed-Wechsel in der Testlobby

## Neu in 4.5.6

- In der lokalen Bot-Testlobby kann der Host den echten Randomizer benutzen. Bestätigter Erfolg ersetzt die normale Ausgabe-ROM und setzt den echten Pokémon-Y-Spielstand wie bisher zurück (Startvorlage und Superbonbons optional); Azahar muss dabei geschlossen sein. Die getrennte DEV_PREVIEW-Installation bleibt geschützt.
- Erst nach erfolgreicher Generierung wechselt der Test-Run, leert die bisherigen Pokémon, Paare, Orden und Live-Daten und startet das Live-Lesen wieder. Eine verbundene Bot-Instanz erhält automatisch nach kurzer simulierter Erstellung ihren Seed für den neuen Run; Bot-Spiel anschließend separat starten. Bei getrenntem Bot startet seine Seed-Erstellung beim Verbinden. Keine zweite echte ROM.
- Echte Seed-Erstellungen werden auch im lokalen Run-Zähler nach der bestehenden Erstseed-/Run-Wechsel-Logik berücksichtigt. Bot-Ereignisse und rein simulierte Run-Wechsel bleiben ausschließlich im Arbeitsspeicher. Die neue ROM und der zurückgesetzte Spielstand bleiben beim Verlassen der Testlobby bestehen.
- Der bisherige Updater und das V4.5-Design bleiben unverändert.

## Neu in 4.5.5

- Simulierte Bot-Seed-Erstellung endet automatisch nach 3,5 Sekunden oder über „Bot-Seed abschließen“. Anschließend Bot-Spiel separat starten. Verbindung, Generierung und Spielzustand melden ihren jeweiligen Status und zeigen eine Toast-Benachrichtigung. Abbruch beim Trennen, Beenden oder Run-Wechsel. Keine echte ROM-/Spielstandänderung.
- Benachrichtigungen mit zwei gegenüberliegenden animierten LED-Lichtspuren entlang der abgerundeten Kontur; passend zum aktiven Theme. Animation nur während der Sichtbarkeit.
- Die Update-Cache-Korrektur aus 4.5.4 bleibt enthalten.

## Neu in 4.5.4

- Update-Downloads mit eindeutigen URL-Abfragen gegen veraltete CDN-Zwischenspeicherung. Bei Prüfsummenabweichungen bis zu drei Abrufe pro Datei; weiterhin keine Installation ungeprüfter Dateien.
- Alle Änderungen aus 4.5.3 bleiben erhalten.


## Neu in 4.5.3

- Pokémon-Y-Status unabhängig von Seed-Erstellung und Netzwerk-Synchronisation per RPC prüfen (1,2 Sekunden). Bei fehlendem Titel/RPC keine alten Spieldaten als aktiv anzeigen.
- Seed-Bereitschaft: beide verbunden, beide Seeds für den gemeinsamen Run bestätigt, beide ROM-Dateien vorhanden, keine Generierung aktiv. Während der Generierung grau; bei Fehler keine neue Bereitschaft melden.
- Host/Gast synchronisieren Generierungsstatus über die bestehende Lobby-Schnittstelle. Bot unterstützt simulierten Spielschluss und Seed-Erstellung. Beide echten Manager aktualisieren.

Update über den Manager. Beide echten Spieler sollten dieselbe Version verwenden.

## Neu in 4.5.1

- Spiel starten öffnet die zuletzt erzeugte `RandomizedSeed.cxi` im konfigurierten Ausgabeordner, auch in der lokalen Bot-Testlobby. Fehlt sie, erscheint „Kein Seed vorhanden. Erstelle einen neuen im Randomizer.“ Start benötigt nur gültige Ausgabe-ROM und Azahar-Pfad; keine Spielstandänderung durch den Manager. Die separate isolierte Testinstallation bleibt geschützt.
- Animierter Pokéball mit wechselnder Drehgeschwindigkeit und Windwellen während der Seed-Erstellung. Die Animation pausiert außerhalb des Randomizer-Tabs und endet bei Erfolg oder Fehler. Fortschrittsanzeige bleibt erhalten.
- Seitenleiste und Inhaltsbereich scrollen nur bei tatsächlichem Überlauf; kein Verschieben leerer Bereiche, Rücksetzen auf den oberen Rand bei passendem Inhalt und Begrenzung beim Fensterwechsel. Lange Inhalte bleiben auch maximiert scrollbar.
- Soul-Link-Namenskorrektur: unverändertes OK ist wirkungslos; Namensänderungen behalten Pokémon-ID, Sprite und K.-o.-Erkennung. Der Anzeigename wird bei tatsächlicher Entwicklung bzw. Namensänderung im Spiel aktualisiert. Der Korrekturdialog enthält keinen FEHLGESCHLAGEN-Hinweis mehr. Bereits zuvor gelöschte Zuordnungen lassen sich über Herkunft / Zuordnung wiederherstellen.

## Neu in 4.5.0

- Einheitliche 54-px-Buttons, neue Outline-Icons, überarbeitete Rundungen, Karten, sechs Farbthemen und markierte aktive Navigation. Reihenfolge: Spiel starten, Randomizer, Einstellungen, Lobby mit bedingt sichtbarer Run-Gruppe. Bei kleinem Fenster scrollt die Navigation; Spielstart und Update bleiben verfügbar.
- Lobby: Spieler-Karten, rechts Host-IP (bei mehreren Adressen auswählbar), Port und Lobby-Code mit eigenen Kopierbuttons. Auf kleinen Fenstern werden die Karten untereinander angeordnet. Hosten/Beitreten nur ohne aktive Lobby; Testlobby bleibt unterstützt.
- Automatische GitHub-Prüfung beim Start und alle zehn Sekunden, ohne parallele Abfragen oder automatisches Installieren. Aktuell = deaktiviertes Updaten, neues Update = Jetzt updaten. Vor Installation laufende Vorgänge beenden und Lobby trennen. Bei Netzfehler wird erneut geprüft.
- Dezente Hover-Effekte, Tooltips bei eingeklappter Navigation, kurz sichtbare Toasts für Kopieren und neue/verlorene Soul Links. Keine Änderungen an RAM-Lese-, Seed- oder Encounter-Logik.

## Neu in 4.4.3

- Soul Links zeigt nur vollständige, nicht verstorbene Paare. Offene oder fehlgeschlagene Encounters bleiben intern gespeichert. Der Friedhof verwendet dieselbe Sprite-Liste, einschließlich Todesursache und verantwortlichem Spieler. Verstorbene vollständige Paare erscheinen ausschließlich dort.
- Starter und Geschenke haben getrennte Paar-Schlüssel, unabhängig vom regulären Fanggebiet. Pokémon-Y-PK6-Daten enthalten keinen universellen Geschenk-Schalter: Erhaltungsort, ursprüngliches Level, Pokéball und ursprüngliche Trainer-Erinnerung werden kombiniert. Bekannte Geschenk-Signaturen nach PKHeX `Encounters6XY` (inklusive Route 12) werden berücksichtigt, ohne Pokémon-Arten des Originalspiels vorauszusetzen. Eine eindeutige Fang-Erinnerung wird als Fang behandelt. Bei unklarer Herkunft wird kein automatisches Paar gebildet. Bei veränderten Erinnerungen können auch reguläre Fänge eine manuelle Zuordnung benötigen.
- Unter Soul Links → Herkunft / Zuordnung können eigene erkannte Pokémon einem normalen Gebiet, Starter oder separaten Geschenk-Eintrag zugeordnet werden, auch ohne sichtbares Paar. Für mehrere Geschenke am selben Ort vereinbaren beide Spieler eindeutige Namen (z. B. Geschenk · Petrophia 2). Bereits bestätigte Todesfälle werden nicht automatisch umgeordnet. K. o. vor Vervollständigung eines Paares bleibt intern erhalten.
- Der Bot unterstützt Starter und bekannte Geschenk-Gebiete zusätzlich zu normalen Fanggebieten. Beide Manager auf 4.4.3 aktualisieren; ältere Clients liefern die neue Herkunftsinformation nicht.
- Herkunftserkennung mit synthetischen PK6-Daten und Bot getestet; tatsächliche randomisierte Geschenk-Pokémon unter Azahar müssen noch überprüft werden.

## Neu in 4.4.2

- Großer roter Spiel-starten-Button direkt unter dem Spielerprofil. Die Übersicht enthält keinen Schnellstart mehr.
- Lobby, Randomizer und Einstellungen sind immer erreichbar. Übersicht, Soul Links, Live-Tracker, Statistiken und Friedhof erscheinen als farblich abgesetzte Lobby-Gruppe erst bei einer aktiven Lobby.
- Neue echte Lobby: leere Sitzungsdaten mit unverändertem Run-Zähler und Seed-Status. Beim Schließen der Lobby bzw. des Managers werden ihre Daten verworfen. Ein Seed-Wechsel erhöht den Run-Zähler wie bisher. Die isolierte Testlobby bleibt von echten Daten getrennt.
- Die Lobby-Ansichten zeigen erst Daten, wenn beide Spieler verbunden, ihre Seeds bereit und die Spiele aktiv sind. Bei Spielende/RPC-Verlust wird der Live-Stand entfernt; bei Gast-Ausfall greift zusätzlich ein Heartbeat-Timeout von acht Sekunden. Bei Wiederverbindung innerhalb derselben Lobby bleiben bestätigte Fang-/Todesereignisse erhalten. Ohne gültigen RPC-Prozessnachweis werden keine alten Spielstände als laufendes Spiel angezeigt.
- Bot-Simulator unterstützt dieselbe Sichtbarkeitslogik; getrennte Bots können ihren simulierten Bestand beim Wiederverbinden übertragen.
- Kompakte Seed-Bestätigung ohne Pfadtext; erfolgreicher Seed-Wechsel setzt weiterhin den Spielstand zurück. Während der Generierung sind Randomizer und Einstellungen navigierbar. Der laufende Vorgang verwendet unveränderliche Pfad-/Optionseinstellungen; Änderungen gelten erst danach. Keine parallele ROM-Erstellung oder Spielstarts.

## Neu in 4.4.1

- Einstellungen → Allgemein: lokaler Spielername, automatische Synchronisation beim Beitritt und nach einer Namensänderung. Host ist immer Spieler 1, Gast immer Spieler 2.
- Einstellungen → Entwickler: lokale Testlobby starten, Bot verbinden und Bot-Seed bestätigen. Fang, Level, Entwicklung, Team/Box, Orden, K. o. und Host-Runwechsel simulieren. Der Bot benutzt dieselbe HTTP-Schnittstelle wie ein Gast (Loopback, zufälliger Port). Trennen simuliert das Ausbleiben weiterer Bot-Anfragen.
- Rein simulierte Testdaten liegen ausschließlich im Arbeitsspeicher. Seit 4.5.6 ist zusätzlich ein ausdrücklich bestätigter echter Seed-Wechsel möglich (siehe oben). Echter Live-Tracker kann während des Tests Spielerdaten lesen; nach einem simulierten Host-Runwechsel werden alte Spieldaten nicht erneut eingelesen. Beenden der Testlobby stellt den echten Run wieder her.
- Soul-Link-Liste mit separaten Sprites für beide Pokémon, sofern eine Art-ID bekannt ist. Manuelle Einträge ohne eindeutige Art-ID haben einen Platzhalter; Sprites benötigen beim ersten Laden eine Internetverbindung.

## Azahar

RPC Server unter Konfiguration → Debug aktivieren und Azahar neu starten. UDP 45987 nicht für andere Geräte freigeben. Der Manager liest nur eigene Pokémon. Boxen, Orden und Spielzeit können nach normalem Speichern aktualisiert werden.

## Implementierter Entwicklungsstand

- Nur aktuelle Run-Daten und Versuchszähler; alte Archive werden beim regulären Upgrade aus dem aktiven Tracker entfernt (keine Änderung an externen Exporten oder alten Kopien). Notizen/Regeln entfallen.
- Erfolgreiche Seed-Generierung startet den nächsten Run; der Host koordiniert ihn. Der Partner bestätigt seinen eigenen Seed mit demselben Run-Token. Wiederholte Bestätigungen sind idempotent. Veraltete Nachrichten werden zurückgewiesen.
- Live-Tracker automatisch aktiv: Pokémon-Y-Prozessidentifikation per RPC v2, erlaubte Bereiche für eigenes Team, validierte PK6-Prüfsummen, 24 Shuffle-Ordnungen, Änderungen der Identität/Entwicklung, Status und K.-o.-Übergänge. Gespeicherte Daten als begrenzter Fallback; Boxen, Orden, Superbonbons und Spielzeit nach Ingame-Speicherung. Unbekannte, doppelte und nicht eindeutige Fangorte manuell korrigierbar.
- Kein Gegnerlesen, keine RAM-Schreibbefehle, keine Spielsteuerung, keine Spoiler. Die RPC-Implementierung nutzt ausschließlich Loopback und liest keine Gegnerstrukturen. Die Spielstandmethode erkennt nicht jedes K. o.; Kampf-KP können verzögert sein, und kurzzeitige K. o. können verpasst werden. Keine automatische Erkennung gescheiterter Fänge, versteckter Daten oder aktueller Spielerposition.
- Pfade unter Einstellungen; Design/Pfade/Windows getrennt; Friedhof und Statistiken nur für aktuellen Run. Sprites nur erkannter Pokémon über PokeAPI-Sprite-Repository, optionaler Download bei Anzeige, keine API-Kosten.

Technische Referenzen: Azahar `src/core/rpc/packet.h`, `rpc_server.cpp`, `udp_server.cpp`; PKHeX `PK6`, `PokeCrypto`, `SaveBlockAccessor6XY`, Gen-6-Ortstabelle; Citra-Tracker-v2 `getaddresses`, `read_party` (nur Team-Layout).

Tests: `python -m unittest discover -s app`; synthetische PK6-Daten, Testspielstände, lokale HTTP-Lobby. Kein Test mit einer echten ROM oder Azahar unter Windows.
