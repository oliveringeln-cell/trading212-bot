# Fallen und Lehren

Stand: 2026-12-12 · Behobenes nicht löschen, sondern mit Datum als behoben markieren.

## Ungeprüft
- **Broker-Stop:** nur mit Fake-Broker getestet. Der erste echte Trade ist der erste Live-Test.
- Quartalstermine (`Ticker.calendar`) nur mit künstlichen Daten getestet.
- Einige Trading-212-Ticker neuer Titel sind geraten: `python check_universe.py` (nur lesend).

## Bekannte Fehler
- ~~**Mögliche doppelte Orders (gefunden 2026-12-18, nicht live beobachtet):** `_request` in `app/trading212_client.py` wiederholt jede Anfrage bei Verbindungsfehlern (z. B. Timeout) bis zu dreimal, auch POST-Orders (Market, Limit, Stop).~~ **Im Code behoben, PR #8, gilt erst nach Update und Neustart auf dem Mac.** Neu: Eine Order geht höchstens einmal raus. Fehlt die Antwort, sieht der Bot in offenen Orders und Order-Historie nach und übernimmt die Order, wenn er sie findet. Sonst gilt der Kauf als unklar: **Alle neuen Einstiege ruhen, bis ein Mensch nachgesehen hat** (Entscheidung Dilara 2026-12-18), auch nach einem Neustart. Freigabe: in der App nachsehen, dann `data/order_unklar.json` löschen (`betrieb.md`). Zweites Senden nur, wenn die Verbindung nie zustande kam. 429 wird weiter wiederholt.
- ~~**Vergessene Limit-Order (gefunden 2026-12-27):** Brach nach einer angenommenen Limit-Order die Abfrage der Position ab, blieb die Order den ganzen Tag im Markt, der Bot wusste nichts mehr davon und konnte im nächsten Durchlauf erneut kaufen.~~ Im Code behoben, PR #8, gilt ab Neustart.
- Speichern der Watchlist im Dashboard verliert das Feld `market`.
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
