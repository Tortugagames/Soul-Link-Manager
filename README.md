# Soul Link Manager 4.4.1 – Lobby-Simulator

Update über den Manager. Beide echten Spieler sollten dieselbe Version verwenden.

## Neu in 4.4.1

- Einstellungen → Allgemein: lokaler Spielername, automatische Synchronisation beim Beitritt und nach einer Namensänderung. Host ist immer Spieler 1, Gast immer Spieler 2.
- Einstellungen → Entwickler: lokale Testlobby starten, Bot verbinden und Bot-Seed bestätigen. Fang, Level, Entwicklung, Team/Box, Orden, K. o. und Host-Runwechsel simulieren. Der Bot benutzt dieselbe HTTP-Schnittstelle wie ein Gast (Loopback, zufälliger Port). Trennen simuliert das Ausbleiben weiterer Bot-Anfragen.
- Testdaten liegen ausschließlich im Arbeitsspeicher. Echte ROM, Spielstand, Vorlage und Tracker werden nicht verändert. Echter Live-Tracker kann während des Tests Spielerdaten lesen; nach einem simulierten Host-Runwechsel werden alte Spieldaten nicht erneut eingelesen. Beenden der Testlobby stellt den echten Run wieder her.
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
