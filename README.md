# Soul Link Manager 4.4.0 – Entwicklungsstand

Dieser Entwicklungsbranch ist **nicht** das stabile Update. Der echte Azahar-Livezugriff muss unter Windows geprüft werden. Der stabile V4.3-Branch bleibt unverändert.

## Isolierter Test

Das separat gepackte Testarchiv enthält `DEV_PREVIEW`, startet mit `Start_Testversion.bat`, nutzt `%LOCALAPPDATA%\SoulLinkManager-Dev44` und kopiert beim ersten Start nur die lokale Konfiguration aus dem stabilen Profil. Die eigentliche ROM, Spielstände, Startvorlage, Tracker, Windows-Verknüpfung und Cheats der stabilen Installation werden nicht verändert. ROM-Generierung, Lobby, Updater und Startmenü-Reparatur sind in diesem Testmodus gesperrt. Die normale V4.3 bleibt installierbar und kann parallel laufen. Nach dem Test kann der separate Ordner gelöscht werden.

1. Test-ZIP in einen **neuen Ordner** entpacken und `Start_Testversion.bat` starten.
2. Pokémon Y wie gewohnt in Azahar starten. Im Live-Tracker wird bei unterstützter RPC-Schnittstelle das Team erkannt. Einmalig unter Azahar-Konfiguration → Debug → RPC Server aktivieren und Azahar neu starten. UDP-Port 45987 niemals für andere Geräte freigeben; der Azahar-RPC-Server bindet an alle IPv4-Schnittstellen und unterstützt auch Schreiboperationen, die unser Manager nicht nutzt. Windows-Firewall für eingehende RPC-Verbindungen aus dem Netzwerk nicht öffnen.
3. Normal im Spiel speichern. Prüfen, ob die Boxen, Orden und die gespeicherte Spielzeit erscheinen. Bei fehlender Verbindung den genauen Status aus dem Live-Tracker und die Azahar-Version melden.

## Implementierter Entwicklungsstand

- Nur aktuelle Run-Daten und Versuchszähler; alte Archive werden beim regulären Upgrade aus dem aktiven Tracker entfernt (keine Änderung an externen Exporten oder alten Kopien). Notizen/Regeln entfallen.
- Erfolgreiche Seed-Generierung startet den nächsten Run; der Host koordiniert ihn. Der Partner bestätigt seinen eigenen Seed mit demselben Run-Token. Wiederholte Bestätigungen sind idempotent. Veraltete Nachrichten werden zurückgewiesen.
- Live-Tracker automatisch aktiv: Pokémon-Y-Prozessidentifikation per RPC v2, erlaubte Bereiche für eigenes Team, validierte PK6-Prüfsummen, 24 Shuffle-Ordnungen, Änderungen der Identität/Entwicklung, Status und K.-o.-Übergänge. Gespeicherte Daten als begrenzter Fallback; Boxen, Orden, Superbonbons und Spielzeit nach Ingame-Speicherung. Unbekannte, doppelte und nicht eindeutige Fangorte manuell korrigierbar.
- Kein Gegnerlesen, keine RAM-Schreibbefehle, keine Spielsteuerung, keine Spoiler. Die RPC-Implementierung nutzt ausschließlich Loopback und liest keine Gegnerstrukturen. Die Spielstandmethode erkennt nicht jedes K. o.; Kampf-KP können verzögert sein, und kurzzeitige K. o. können verpasst werden. Keine automatische Erkennung gescheiterter Fänge, versteckter Daten oder aktueller Spielerposition.
- Pfade unter Einstellungen; Design/Pfade/Windows getrennt; Friedhof und Statistiken nur für aktuellen Run. Sprites nur erkannter Pokémon über PokeAPI-Sprite-Repository, optionaler Download bei Anzeige, keine API-Kosten.

Technische Referenzen: Azahar `src/core/rpc/packet.h`, `rpc_server.cpp`, `udp_server.cpp`; PKHeX `PK6`, `PokeCrypto`, `SaveBlockAccessor6XY`, Gen-6-Ortstabelle; Citra-Tracker-v2 `getaddresses`, `read_party` (nur Team-Layout).

Tests: `python -m unittest discover -s app`; synthetische PK6-Daten, Testspielstände, lokale HTTP-Lobby. Kein Test mit einer echten ROM oder Azahar unter Windows.
