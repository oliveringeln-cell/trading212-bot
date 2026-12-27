# Fallen und Lehren

Stand: 2026-12-12 · Behobenes nicht löschen, sondern mit Datum als behoben markieren.

## Ungeprüft
- **Broker-Stop:** nur mit Fake-Broker getestet. Der erste echte Trade ist der erste Live-Test.
- Quartalstermine (`Ticker.calendar`) nur mit künstlichen Daten getestet.
- Einige Trading-212-Ticker neuer Titel sind geraten: `python check_universe.py` (nur lesend).

## Bekannte Fehler
- **Mögliche doppelte Orders (gefunden 2026-12-18, nicht live beobachtet):** `_request` in `app/trading212_client.py` wiederholt jede Anfrage bei Verbindungsfehlern (z. B. Timeout) bis zu dreimal, auch POST-Orders (Market, Limit, Stop). Laut Trading-212-API-Doku sind Order-Anfragen nicht gegen Wiederholung geschützt. Kommt die erste Anfrage an, die Antwort aber nicht zurück, kann eine zweite Order entstehen. 429-Wiederholungen sind unkritisch (abgelehnt). Lösung: Orders nie blind wiederholen, sondern erst offene Orders und Positionen abfragen.
- ~~Speichern der Watchlist im Dashboard verliert das Feld `market`.~~ Behoben 2026-12-27 (Branch `dilara/watchlist-market`, gilt nach Merge und Neustart). Ursache: Bestehende Zeilen behielten `market` über ein verstecktes Attribut, aber neue Zeilen bekamen immer `EU` (keine Auswahl im Dashboard), und das Schema `WatchlistItem` setzte fehlendes `market` pauschal auf `EU`. Ein neuer US-Titel wurde so im Swing-Modus (nur US) still übersprungen. Jetzt: sichtbare Markt-Spalte, fehlendes `market` wird aus dem Ticker abgeleitet (`_US_EQ` → US, sonst EU), unbekannte Märkte werden abgelehnt. Test: `tests/test_watchlist_api.py`.
- Uneinheitlicher Standard-Markt im Bot (gefunden 2026-12-27, Olivers Code, nicht geändert): `app/bot_engine.py` nimmt im Intraday-Pfad bei fehlendem `market` pauschal `US` (`_DEFAULT_MARKET`), `_market_for` leitet ihn aus dem Ticker ab. Für die heutige `watchlist.json` ohne Folgen (alle 89 Einträge haben `market`).
- ~~Das Dashboard schreibt `settings.json` direkt. Danach meldet Git eine lokale Änderung oder einen Konflikt.~~ Im Code behoben, gemergt 2026-12-14 (PR #2): Das Dashboard schreibt nur noch `settings.local.json`. Auf Mac und Server gilt das erst nach Pull und Umstieg, siehe `betrieb.md`. Bis dahin: lokale Änderung an `settings.json` nicht verwerfen, erst ansehen.
- Löst ein Broker-Stop aus, trägt das Journal den Stop-Preis ein, nicht den echten Verkaufspreis.
- Standardwerte in `app/config.py` sind lockerer als beschlossen: Kill-Switch 15 statt 10 %, Broker-Stop aus. Geht `settings.json` verloren oder fehlt dort der Schlüssel (und steht er auch nicht in `settings.local.json`), gelten diese Werte (geprüft 2026-12-12). Alter Code (vor dem Umstieg) legt eine fehlende `settings.json` sogar mit diesen Werten neu an. Deshalb wird `settings.json` nie aus dem Repo genommen oder umbenannt: Ein Pull würde sie löschen, und ein laufender alter Bot würde sofort mit den lockeren Werten weitermachen.

## Restrisiken
- Ein Stop löst als Market-Order aus. Bei Kurssprüngen, vor allem über Nacht, kann der Verkauf deutlich schlechter sein.
- Der Software-Stop braucht den laufenden Bot.

## Lehren
- Yahoo lehnt aus der Cloud lange User-Agents mit Fehler 429 ab, kurze gehen. Auf dem Server beachten.
- `data/datahub.db` ist nicht im Repo. Auf einem neuen Rechner muss der Hub die Kerzen neu laden.
- Früher zeigte das Journal Yahoo-Preise statt echter Ausführung und war dadurch zu optimistisch. Seit 2026-10-19 behoben.
- 2026-12-14: Vom Server aus blockt Yahoo den Datenhub dauerhaft mit HTTP 429 (Abruf über `urllib`, `datahub/sources.py`). `yfinance` und `curl` kommen vom selben Server durch. Vermutlich erkennt Yahoo den Python-Abruf. Dienst `tradebot-datahub` deshalb aus. Auf dem Mac nicht beobachtet.
