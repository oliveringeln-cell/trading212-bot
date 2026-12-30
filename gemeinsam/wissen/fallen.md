# Fallen und Lehren

Stand: 2026-12-28 · Behobenes nicht löschen, sondern mit Datum als behoben markieren.

**Lies auch:** `replay.md`. Dort steht, welche Fehler die Simulation des echten Bots gefunden hat, jeder mit einem Befehl zum Nachstellen.

## Ungeprüft
- **Broker-Stop:** nur mit Fake-Broker getestet. Der erste echte Trade ist der erste Live-Test.
- Quartalstermine (`Ticker.calendar`) nur mit künstlichen Daten getestet.
- Einige Trading-212-Ticker neuer Titel sind geraten: `python check_universe.py` (nur lesend).

## Bekannte Fehler
- ~~**Mögliche doppelte Orders (gefunden 2026-12-18, nicht live beobachtet):** `_request` in `app/trading212_client.py` wiederholt jede Anfrage bei Verbindungsfehlern (z. B. Timeout) bis zu dreimal, auch POST-Orders (Market, Limit, Stop).~~ **Im Code behoben, PR #8, gilt erst nach Update und Neustart auf dem Mac.** Neu: Eine Order geht höchstens einmal raus. Fehlt die Antwort, sieht der Bot in offenen Orders und Order-Historie nach und übernimmt die Order, wenn er sie findet. Sonst gilt der Kauf als unklar: **Alle neuen Einstiege ruhen, bis ein Mensch nachgesehen hat** (Entscheidung Dilara 2026-12-18), auch nach einem Neustart. Freigabe: in der App nachsehen, dann `data/order_unklar.json` löschen (`betrieb.md`). Zweites Senden nur, wenn die Verbindung nie zustande kam. 429 wird weiter wiederholt.
- ~~**Vergessene Limit-Order (gefunden 2026-12-27):** Brach nach einer angenommenen Limit-Order die Abfrage der Position ab, blieb die Order den ganzen Tag im Markt, der Bot wusste nichts mehr davon und konnte im nächsten Durchlauf erneut kaufen.~~ Im Code behoben, PR #8, gilt ab Neustart.
- **numpy 1.26 auf Python 3.14 rechnet falsch (gefunden 2026-12-27, Mac):** In einer Funktion überschreibt `c = a / b` den Speicher von `a` (numpy hält die lokale Variable für ein Zwischenergebnis, numpy-Fehler 28681), aber nur bei Feldern über 256 KB, das sind rund 32.000 Kommazahlen. Nachweis: `python tests/test_aktien_umgebung.py` (0,5 statt 2,0). Betroffen: venv des Live-Bots auf dem Mac (Python 3.14.7, numpy 1.26.4, pandas 2.2.3 aus `requirements.txt`). Bei der Einzelaktien-Suche hat das still die Kurse verändert. **Der Bot selbst ist nicht betroffen:** Er rechnet mit rund 250 Tageskerzen je Titel (etwa 10 KB). Betroffen sind Simulationen, das Replay warnt darum bei jedem Bericht. Mit numpy ab 2.3 (eigenes venv) oder mit Python 3.12 (Olivers PC, Server) tritt es nicht auf. Abhilfe (Entscheidung Dilara/Oliver, nicht umgesetzt): Bot-venv auf Python 3.12 oder auf für 3.14 gebaute numpy/pandas.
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
- 2026-12-27: Yahoo-Kurse von `SXRV.DE` sind vor dem 2010-11-01 unbrauchbar: Das Niveau liegt etwa 27 % daneben, dazu Open = 0 und Lücken. Erst ab 2010-11-01 verwenden. Bis 2014 sind viele Tage flach (Open = Close), weil der ETF damals dünn gehandelt wurde. Details in `wissen/gegenrechnung-h1.md`.
- 2026-12-30: Yahoo zeigt für die Branchen-ETFs `2B7A.DE`, `2B7B.DE`, `2B7C.DE` und `2B7D.DE` am 2025-10-24 rund 16 % zu hohe Kurse ohne Umsatz (vermutlich in Dollar). Viele andere Xetra-ETFs, auch `SXR8.DE`, haben an diesem Tag gar keine Zeile. `SXRV.DE` stimmt. Wer die Branchen-ETFs nutzt, lässt den Tag weg.
- 2026-12-30: Der numpy-Fehler von oben („numpy 1.26 auf Python 3.14“) steckte auch in `sim/suche`. Nicht nur `a / b` ist betroffen: Auch `-a`, `~a`, `a & b` und `100 * a` überschreiben dort still die Variable `a`. Deshalb waren `test_suche3` und `test_suche4` im venv des Live-Bots auf dem Mac rot, zum Beispiel kam `hochtief10` in `breite.py` auf −27,5 statt 1,3. Behoben an sechs Stellen (`breite.py`, `branchen.py`, `rechner.py`, zwei davon nur zur Vorsicht) mit `np.negative(a)`, `np.logical_and(a, b)` und `np.divide(a, b)`, die immer ein neues Feld anlegen. So bitte überall schreiben, wo eine große Tabelle (ab 32.768 Kommazahlen oder 262.144 Wahrheitswerten) später noch gebraucht wird. **Die Ergebnisse der Suchen 1 bis 4 gelten weiter:** Sie stammen von Olivers PC (Windows, Python 3.12), dort gibt es den Fehler nicht. Geprüft mit einer Nachbildung des Fehlers, auf dem Mac selbst noch nicht. Suchen dort trotzdem nur mit numpy ab 2.3 rechnen.
- 2026-12-27: Grüne Tests heißen nicht, dass alles geprüft ist. Von rund 3.600 künstlich eingebauten Fehlern bemerkten unsere Tests nur 36 %. Zahlen, neue Tests und 23 dabei gefundene Bot-Fehler: `mutationstests.md`.
