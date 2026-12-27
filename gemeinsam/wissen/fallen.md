# Fallen und Lehren

Stand: 2026-12-27 · Behobenes nicht löschen, sondern mit Datum als behoben markieren.

## Ungeprüft
- **Broker-Stop:** nur mit Fake-Broker getestet. Der erste echte Trade ist der erste Live-Test.
- Quartalstermine (`Ticker.calendar`) nur mit künstlichen Daten getestet.
- Einige Trading-212-Ticker neuer Titel sind geraten: `python check_universe.py` (nur lesend).

## Bekannte Fehler
- ~~**Mögliche doppelte Orders (gefunden 2026-12-18, nicht live beobachtet):** `_request` in `app/trading212_client.py` wiederholt jede Anfrage bei Verbindungsfehlern (z. B. Timeout) bis zu dreimal, auch POST-Orders (Market, Limit, Stop).~~ **Im Code behoben, PR #8, gilt erst nach Update und Neustart auf dem Mac.** Neu: Eine Order geht höchstens einmal raus. Fehlt die Antwort, sieht der Bot in offenen Orders und Order-Historie nach und übernimmt die Order, wenn er sie findet. Sonst gilt der Kauf als unklar: **Alle neuen Einstiege ruhen, bis ein Mensch nachgesehen hat** (Entscheidung Dilara 2026-12-18), auch nach einem Neustart. Freigabe: in der App nachsehen, dann `data/order_unklar.json` löschen (`betrieb.md`). Zweites Senden nur, wenn die Verbindung nie zustande kam. 429 wird weiter wiederholt.
- ~~**Vergessene Limit-Order (gefunden 2026-12-27):** Brach nach einer angenommenen Limit-Order die Abfrage der Position ab, blieb die Order den ganzen Tag im Markt, der Bot wusste nichts mehr davon und konnte im nächsten Durchlauf erneut kaufen.~~ Im Code behoben, PR #8, gilt ab Neustart.
- Speichern der Watchlist im Dashboard verliert das Feld `market`.
- ~~Das Dashboard schreibt `settings.json` direkt. Danach meldet Git eine lokale Änderung oder einen Konflikt.~~ Im Code behoben, gemergt 2026-12-14 (PR #2): Das Dashboard schreibt nur noch `settings.local.json`. Auf Mac und Server gilt das erst nach Pull und Umstieg, siehe `betrieb.md`. Bis dahin: lokale Änderung an `settings.json` nicht verwerfen, erst ansehen.
- ~~Löst ein Broker-Stop aus, trägt das Journal den Stop-Preis ein, nicht den echten Verkaufspreis.~~ Im Code behoben 2026-12-27 (Bot-Härtung, siehe unten).
- Standardwerte in `app/config.py` sind lockerer als beschlossen: Kill-Switch 15 statt 10 %, Broker-Stop aus. Geht `settings.json` verloren oder fehlt dort der Schlüssel (und steht er auch nicht in `settings.local.json`), gelten diese Werte (geprüft 2026-12-12). Alter Code (vor dem Umstieg) legt eine fehlende `settings.json` sogar mit diesen Werten neu an. Deshalb wird `settings.json` nie aus dem Repo genommen oder umbenannt: Ein Pull würde sie löschen, und ein laufender alter Bot würde sofort mit den lockeren Werten weitermachen.

### Behoben mit der Bot-Härtung (2026-12-27)
Gilt erst nach Merge, Update und Neustart auf dem jeweiligen Rechner. Alles mit nachgebautem Broker nachgestellt, die Namen in Klammern sind die Tests in `tests/`. Einzelheiten je Fehler stehen im Pull Request.

**Kaufen**
- Antwort „408 Timeout“ galt als Ablehnung, danach ging eine Marktorder raus: doppelt gekauft (n01).
- Absturz, Neustart oder gesperrtes Journal zwischen Order und Eintrag: Position ohne Stop, danach zweiter Kauf. Der Kauf wird jetzt vor dem Senden vorgemerkt und danach geklärt (n02).
- Storniert und trotzdem ganz oder teilweise gekauft: vergessen (n03a, n03b, n12d, n12e).
- Stücke beim Broker, die das Journal nicht kennt, fielen nie auf (n03c bis n03f, n06). Eigene Stücke: `betrieb.md`.
- Angenommene Marktorder galt sofort als gekauft (n09a).
- Limit zu weit vom Kurs (falsche Kursdaten, Aktiensplit): Marktorder zu jedem Preis hinterher (a1).
- Nur ganze Stück, weil `minTradeQuantity` in der API fehlt: Bei kleinem Konto fiel fast jeder Trade aus (s1 bis s7).

**Verkaufen**
- Unklarer oder wartender Verkauf ging im nächsten Durchlauf noch einmal raus und konnte eigene Stücke mitverkaufen (n04, n09c).
- Abgelehnter Verkauf schloss den Trade im Journal, die Aktien blieben ohne Verwaltung liegen (test_05, a3).
- Gescheiterter Ausstieg nach dem Trend wurde erst am nächsten Tag wiederholt (n09e).

**Stop im Markt**
- Nummer des Stops nach einem Absturz vergessen (test_02). Zwei Stops nebeneinander oder ein Stop ohne Position (n11, n07). Alter Stop für den neuen gehalten (n10). Nach einer Ablehnung eine Minute ohne Schutz (p11).
- Ausgelöster Stop stand mit dem Stop-Preis statt dem echten Kurs im Journal (p10).

**Not-Aus, Tagesgrenze, Kill-Switch**
- Leere oder halbe `equity_guard.json` löste den Not-Aus und setzte das Hoch zurück (test_01).
- Neustart setzte den Startwert des Tages zurück, gerechnet wurde in der Zeitzone des Rechners (test_06).
- Kill-Switch während eines Kaufs: Danach lag die Position ohne Bot und ohne Stop da. Start kurz nach dem Kill: Das Dashboard zeigte RUNNING, es lief aber kein Bot (n08). Der Notverkauf hing an einer Kursabfrage (test_04).

**Rechnen, Daten, Anzeige**
- Gewinn in USD wurde nach einem Neustart und beim Kill-Switch als EUR gebucht (test_03, test_04).
- Kursabruf hing bei größeren Antworten, auf Windows fast immer (test_marktdaten_prozess.py).
- Fehlerhafte Einstellungen oder Watchlist: Offene Trades wurden nicht mehr verwaltet, ein unsinniges `poll_interval_seconds` beendete den Bot still (p14).
- Leere Antwort statt der Positionen galt als „Position weg“ (p5). Schaltet Trading 212 die alten Pfade ab, nimmt der Bot die neuen (p1 bis p4).
- Fehler im Durchlauf verschwanden sofort wieder aus dem Dashboard (p14f).

### Bekannt, nicht behoben (gefunden 2026-12-27)
- Dashboard ohne API-Schlüssel: Journal, Statistik, Pause und Kill antworten mit Fehler 500. Der Kill-Switch gilt nur bis zum nächsten Programmstart. Beides liegt in `app/main.py`, siehe `uebergaben/offen/2026-12-27-oliver-an-dilara-bot-haertung.md`.
- `entry_fill_timeout_seconds` (20 s) zählt nur die Pausen, nicht die Abfragen dazwischen. Wirklich wartet der Bot rund 55 s auf die Ausführung.
- Beim Nachziehen liegt für rund 3 s kein Stop im Markt: Trading 212 gibt die Stücke erst nach dem Storno des alten frei.
- Der Gewinn in EUR nutzt einen einzigen Wechselkurs. Was EUR/USD zwischen Kauf und Verkauf macht, fehlt darin.
- „Heute realisiert“ zählt nach UTC-Datum, nicht nach Berliner Zeit.
- Ist nur der Kontostand nicht abrufbar, fällt der ganze Durchlauf aus. Der Stop im Markt schützt weiter.
- **Behoben (2026-12-27):** Alte Tageskerzen galten als frisch. Lieferte Yahoo nur Kerzen bis vor zwei Wochen, oder scheiterte der Abruf heute, kaufte der Bot auf ein altes Signal (PR #17, Fehler 20). Jetzt muss die letzte Kerze mindestens vom letzten Handelstag der Börse sein (`app/kalender.py`), sonst kein Kauf, Marktfilter aus, neuer Versuch nach 15 Minuten. Preis dafür: Nach einem außerordentlichen freien Tag (Staatstrauer in den USA) kauft der Bot einen Tag lang nichts.
- **Behoben (2026-12-27):** Bei einer Schrittweite wie 0,05 oder 0,5 wurde die Stückzahl aufgerundet (PR #17, Fehler 18). Eine Kauf-Order lag fast eine Minute im Markt statt der eingestellten 20 Sekunden (Fehler 19). Bei EUR und USD fast gleich viel wert stand der Verkaufskurs in EUR im Journal (Fehler 23).
- **Behoben (2026-12-27):** Mit beschädigtem oder gesperrtem `journal.db` brach der Kill-Switch ab und verkaufte nichts. Jetzt verkauft er, was sicher dem Bot gehört: Titel mit gemerktem Stop im Markt, im ETF-Modus den ETF ohne bestätigte eigene Stücke. Den Rest meldet er. Das Austragen holt der Abgleich nach, sobald das Journal wieder lesbar ist.

## Restrisiken
- Ein Stop löst als Market-Order aus. Bei Kurssprüngen, vor allem über Nacht, kann der Verkauf deutlich schlechter sein.
- Der Software-Stop braucht den laufenden Bot.

## Lehren
- Yahoo lehnt aus der Cloud lange User-Agents mit Fehler 429 ab, kurze gehen. Auf dem Server beachten.
- `data/datahub.db` ist nicht im Repo. Auf einem neuen Rechner muss der Hub die Kerzen neu laden.
- Früher zeigte das Journal Yahoo-Preise statt echter Ausführung und war dadurch zu optimistisch. Seit 2026-10-19 behoben.
- 2026-12-14: Vom Server aus blockt Yahoo den Datenhub dauerhaft mit HTTP 429 (Abruf über `urllib`, `datahub/sources.py`). `yfinance` und `curl` kommen vom selben Server durch. Vermutlich erkennt Yahoo den Python-Abruf. Dienst `tradebot-datahub` deshalb aus. Auf dem Mac nicht beobachtet.
- 2026-12-27: Yahoo-Kurse von `SXRV.DE` sind vor dem 2010-11-01 unbrauchbar: Das Niveau liegt etwa 27 % daneben, dazu Open = 0 und Lücken. Erst ab 2010-11-01 verwenden. Bis 2014 sind viele Tage flach (Open = Close), weil der ETF damals dünn gehandelt wurde. Details in `wissen/gegenrechnung-h1.md`.
