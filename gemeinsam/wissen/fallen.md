# Fallen und Lehren

Stand: 2026-12-28 · Behobenes nicht löschen, sondern mit Datum als behoben markieren.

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

### Behoben nach der Prüfung der Bot-Härtung (2026-12-28)
Gilt erst nach Merge, Update und Neustart. Namen in Klammern: `tests/test_befunde_pr19.py`. Fast alles davon passiert nur, wenn ein Mensch **denselben Titel** im selben Konto hält oder handelt. Zum ETF-Modus: `etf-modus.md`, `tests/test_etf_befunde.py`.
- **Stücke eines Menschen verkauft:** Der Stop hatte schon ausgelöst, die Order-Historie zeigte es noch nicht oder antwortete nicht. Der Bot verkaufte ein zweites Mal und traf dessen Stücke (A1 bis A5, A10, A15, A19, A20, A23). Auch ein nachgezogener Stop konnte auf dessen Stücken liegen (A24), ebenso ein neuer Stop, wenn der Verkauf belegt, das Journal aber gerade nicht beschreibbar war (A26). Hat der Mensch seine Stücke nicht eingetragen, wartet der Bot nach einem verschwundenen Stop eine Minute, dann zeigt es das Depot (A31). Lässt sich der Stop neben Stücken eines Menschen nicht stornieren, verkauft der Bot nicht selbst, der Stop schützt ja weiter (A37).
- **Neustart mit offenem Verkauf:** Nach einem Absturz wusste der Bot nichts mehr von einem Verkauf, der gerade unterwegs war, und konnte ein zweites Mal verkaufen. Jetzt steht jeder Verkauf in `data/verkauf_unklar.json`, schon bevor er rausgeht und bis er im Journal steht (A33). Zeigt sich später, dass der Stop schon verkauft hatte, storniert der Bot den zweiten Verkauf, falls er noch wartet (A35). Auch die gesendete Menge steht in der Datei. So findet er einen Teilverkauf wieder, auf den keine Antwort kam, statt alles noch einmal zu verkaufen (A36).
- **ETF-Modus, Verkauf von Hand doppelt gezählt:** Ein Mensch hielt eigene Stücke im selben ETF, verkaufte sie samt einem Teil derer des Bots und berichtigte danach `eigene_bestaende.json`. Der Bot rechnete auch die eigenen als seine und vergaß Stücke, die noch da waren. Jetzt trägt er höchstens aus, was im Depot fehlt (`hand_datei_berichtigt` in `tests/test_etf_befunde.py`).
- **ETF-Modus, eigene Order für die eines Menschen gehalten:** Auf eine Order kam keine Antwort, der Bot buchte sie nach dem Bestand im Depot. Ihre Nummer kannte er nicht. Tauchte sie später in der Historie auf, galt sie als Verkauf oder Kauf von Hand, und das Journal stimmte nicht mehr. Jetzt sucht er die Nummer noch drei Tage lang nach (`ohne_antwort_dann_hand`, `kill_nach_kauf_ohne_antwort`).
- **ETF-Modus, Teilverkauf ohne Beleg:** Der Verkauf ging nur zum Teil durch, die Historie zeigte ihn nicht. Nach zehn Minuten entschied der Bot nach dem Bestand und verkaufte den Rest, obwohl die erste Order noch laufen konnte. Jetzt wartet er bis zum nächsten Tag (`teilverkauf_ohne_beleg`).
- **Falsche Uhr am Rechner:** Der Bot sucht eine Order ohne Antwort in der Historie nach Menge und Uhrzeit. Ging die Uhr mehr als zwei Minuten falsch, fand er sie nie. Jetzt vergleicht er bei jeder Antwort mit der Uhr von Trading 212. Ab 100 Sekunden Abstand kauft er nichts, der ETF-Modus handelt gar nicht, und es kommt eine Meldung (`uhr_geht_falsch`).
- **Sperre ohne Datei:** War die Platte im falschen Moment voll, stand die Kaufsperre nur im Speicher und war nach einem Neustart weg. Jetzt schreibt er sie nach, sobald es wieder geht (`sperre_ohne_datei`).
- **Programm mitten in einer Order beendet:** Beim Stoppen des Dienstes oder mit Strg+C war das Programm sofort weg. Ein gerade gekaufter Titel lag ohne Stop im Depot, bis der Bot wieder lief. Jetzt wartet es bis zu 50 Sekunden, bis die Order gebucht ist und der Stop liegt (D4, D5). Hartes Beenden (Task-Manager, Aufgabenplanung, Stromausfall) kann das nicht: Dann sieht der nächste Start nach.
- **Kill-Switch gleich nach dem Stop:** Der Kurs stürzt, der Stop verkauft, und jemand drückt den Kill-Switch, bevor Depot oder Historie den Verkauf zeigen. Der Trade kam dann zum Kaufkurs ins Journal, also ohne den Verlust, und Stücke eines Menschen konnten mit weggehen. Jetzt meldet der Kill-Switch, dass der Stop wohl verkauft hat, und sendet nichts. Den echten Kurs bucht der Abgleich nach dem nächsten Start (A34).
- **Kill-Switch, während der Durchlauf noch läuft:** Trug der Bot-Thread den Verkauf des Stops noch ein, nachdem der Kill-Switch das Journal gelesen hatte, verkaufte der ein zweites Mal. Jetzt trägt nach dem Knopf nur noch der Kill-Switch ein (A39). Kam er mitten in einem Kauf und war nichts abrufbar, sagte seine Antwort nichts von den gekauften Stücken. Jetzt nennt sie den ungeklärten Kauf (A38).
- **Kill-Switch bei unlesbarem Journal:** Er verkaufte die Menge des gemerkten Stops, auch wenn der nicht mehr im Markt lag, die Stücke des Bots also schon weg waren. Jetzt sendet er dann nichts, und die Antwort nennt, was noch im Depot liegt (A40).
- **Verkauf in der App nicht verstanden:** Verkaufte ein Mensch Stücke des Bots, stand der Trade falsch im Journal, oder der Bot vergaß den Rest ohne Stop (A8, A9, A16 bis A18, A21, A22, A25, B5). Dafür spielt er jetzt die Orders des Menschen seit dem Kauf nach. Als solche gilt jede ausgeführte Order im selben Titel, deren Nummer er nicht kennt. Zeigt die Historie noch nicht alles, wartet er bis zu fünf Durchläufe, statt falsch zu buchen (A28). Greift in dieser Minute der Stop-Loss, verkauft er einen Durchlauf später, dafür genau seinen Rest (A29). Er sieht jetzt auch dann in der Historie nach, wenn eigene Stücke nicht eingetragen sind (A32), und findet auch einen Verkauf in der Minute, bis der Kauf im Journal steht (A49).
- **Kauf eines Menschen im selben Moment** galt als Kauf des Bots (A6, A7, A13). War dabei auch die Order-Historie gestört, stand die Stückzahl zu hoch im Journal. Jetzt berichtigt der Bot sie, sobald die Historie antwortet (A27), auch wenn der Mensch die Kaufsperre vorher schon freigegeben hat (A47).
- **Depot kam leer oder verspätet an:** Nach zwei Durchläufen schloss der Bot den Trade, stornierte den Stop und kaufte die nächste Aktie. Jetzt nach zehn und nur, wenn auch der Stop weg ist (B1 bis B3). Kommen Depot und offene Orders zugleich leer an, entscheidet der Kontostand: Steckt laut ihm noch Geld in Wertpapieren, bleibt der Trade offen (B6).
- **Aktiensplit:** Der Kurs lag plötzlich weit unter dem Stop, der Bot verkaufte einen Teil. Jetzt passt er Journal und Stop an (B4).
- **Order nur zum Teil ausgeführt:** Der Rest war vergessen oder doppelt verkauft (C1 bis C4, A11).
- **Kill und Pause waren nach einem Neustart vergessen**, mit `auto_start` kaufte der Bot wieder (D1). Fehler des Kill-Switch verschwanden aus dem Dashboard (D2, D3).
- **Rest ohne Stop, auch ohne Menschen:** Der Stop im Markt wurde nur zum Teil ausgeführt, Trading 212 verwarf den Rest, und der Kurs erholte sich. Der Bot wartete dann für immer auf den alten Stop, der Rest der Position bekam keinen neuen. Jetzt liegt nach ein bis zwei Minuten wieder einer im Markt (A43).
- **Kill-Switch nach einem angebrochenen Stop:** Hatte der Stop gerade einen Teil verkauft und hielt ein Mensch selbst Stücke, zählte der Kill-Switch diesen Teil doppelt, ließ den Rest liegen und meldete die Position als geschlossen (A42).
- **Ein leerer Blick ins Depot galt als Beweis:** Lehnte Trading 212 einen Verkauf ab und kam das Depot genau danach einmal leer an, hielt der Bot alles für verkauft. Im ETF-Modus vergaß er so seine Stücke, der Kill-Switch meldete „geschlossen“. Jetzt zählt zuerst die Order-Historie, dann ein zweiter Blick drei Sekunden später (A44, `verkauf_und_leeres_depot`, `kill_und_leeres_depot`). Liegt der Verkauf noch offen beim Broker, weil der Handel ausgesetzt ist, gilt er nie als erledigt, auch wenn das Depot leer ankommt (A48). Dasselbe im ETF-Modus, wenn ein Verkauf nie beim Broker ankam und das Depot genau dann leer war, als der Bestand entscheiden sollte (`verlorener_verkauf_und_leeres_depot`). Im ETF-Modus reicht seit 2026-12-29 auch der zweite Blick nicht mehr, siehe `depot_mehrmals_leer` weiter unten.
- **Winziger Anteil eines Menschen (nur ETF-Modus):** Hielt ein Mensch weniger als 0,2 % vom Bestand des Bots, verkaufte der ihn beim Aussteigen mit, auch wenn er in `eigene_bestaende.json` stand. Beispiel: 48 € neben 32.000 €. Jetzt verkauft der Bot nie mehr, als in seinem Journal steht, und fragt schon ab 1 € nach unbekannten Stücken (`kleines_stueck_eines_menschen`).
- **Das Depot hinkt nach:** Der Bot hatte gerade die Hälfte verkauft, der Kill-Switch schickte die andere Hälfte hinterher. Das Depot zeigte den ersten Verkauf erst danach, und der Kill-Switch hielt ihn für seinen eigenen. Er meldete „verkauft“, obwohl ein Rest dalag. Jetzt zählt das Depot nur als Beleg, wenn nicht mehr daliegt, als übrig bleiben darf (`kill_nach_teilverkauf_depot_spaet`).
- **Stop beim Nachsehen weggenommen:** Kam ein Verkauf nie an und erholte sich der Kurs, stornierte der Bot zehn Minuten lang jede Minute seinen Stop im Markt, nur um nachzusehen. Jetzt bleibt er liegen (A45).
- **Order-Historie zeigt etwas nur einmal:** Eine Antwort zeigte den Verkauf des Stops, die nächste Sekunden später nicht mehr. Der Bot glaubte der zweiten und verkaufte Stücke eines Menschen. Jetzt gilt, was er einmal gesehen hat (A41).
- **Anderes Konto im selben Ordner:** Nach dem Wechsel vom Übungskonto zum echten Konto hätte der Bot nach dem alten Journal weitergehandelt und Stücke eines Menschen verkauft. Jetzt merkt er sich in `data/konto.json` einen Fingerabdruck des Kontos (nie die Nummer) und handelt in einem anderen nicht (A46, `anderes_konto`).
- **Not-Aus durch einen einzigen falschen Kontowert:** Das Hoch und das Auslösen brauchen jetzt zwei Durchläufe hintereinander (N7b in `tests/test_not_aus.py`).
- **Order-Historie in anderer Form als angenommen:** Gemessen am 2026-12-28 an 50 Orders: eine Zeile je Order, Verkäufe mit Minuszeichen (`architektur.md`). Eine Order, die in mehreren Teilen ausgeführt wurde, war nicht dabei. Käme sie in einer Zeile je Teil an, hätte der Bot nach einem Verkauf von Hand zu viel ausgetragen, und der Rest läge ohne Stop da. Jetzt zählen Zeilen mit derselben Nummer zusammen und Orders, die noch laufen, erst am Ende. Geprüft mit acht denkbaren Formen (G1 bis G4, `formen_der_historie`).
- **Feiertage und halbe Handelstage** kannte der Swing-Modus nicht (Fehler 20 in `replay.md`): Er kaufte am 24.12. noch kurz vor dem frühen Handelsschluss und verkaufte an Feiertagen in die geschlossene Börse. Jetzt gilt `app/kalender.py` (F1). Außerordentliche Schließungen kennt der Kalender nicht, dann schützt das Alter der Kurse.
- Meldungen mit Anführungszeichen kamen auf dem Mac nicht an (E1). Warum der Bot nichts kauft, stand nirgends (E2).

### Behoben nach dem Review von PR #26 (Dilaras Claude, 2026-12-29)
Gilt erst nach Merge, Update und Neustart. H-Nummern: `tests/test_befunde_pr26.py`, die anderen Namen: `tests/test_etf_befunde.py` und `tests/test_etf_modus.py`.
- **Kontostand fehlt:** Zeigte Trading 212 nur den Kontostand nicht, fiel der ganze Durchlauf aus, auch der Software-Stop. Jetzt prüft der Bot die Stops offener Swing-Trades trotzdem, dafür reicht das Depot. Gekauft wird dann nichts (H3).
- **Teilverkauf und Journal-Fehler:** Der Eintrag wurde erst geteilt und dann geschlossen. Ging das zweite schief, standen zwei offene Einträge da, und der Stop im Markt sprang zwischen ihren Mengen hin und her. Jetzt geschieht beides in einem Schritt (H1).
- **Stop eines Menschen übernommen:** Hielt er eigene Stücke im selben Titel und lag sein Stop zufällig über genau der Menge des Bots, hielt der ihn für seinen und stornierte ihn später. Jetzt nicht mehr (H2). Hält der Mensch weniger eigene, als sein Stop verkaufen würde, liegt der auf Stücken des Bots. Den übernimmt er weiterhin, sonst kämen weder der Software-Stop noch der Kill-Switch an sie heran (H5).
- **`konto.json` unlesbar:** Der Bot legte sie still neu an, auch wenn die Schlüssel inzwischen zu einem anderen Konto gehörten. Jetzt entscheidet das Depot: Liegt nichts vom Journal darin, gilt es als anderes Konto, bis ein Mensch die Datei löscht (H4).
- **ETF-Modus, erster Kauf:** Seine Stückzahl folgt aus dem Kurs von Yahoo. Der durfte 15 % daneben liegen, und der Schluss zum Vergleich konnte beliebig alt sein. Jetzt muss der Schluss vom letzten Handelstag sein, der Kurs höchstens 7 % davon weg und höchstens 2 % neben der Mitte der letzten fünf Kerzen (`test_79`). Nennt Trading 212 keine ISIN, kauft der Bot nichts Neues (`test_80`).
- **ETF-Modus, Kill-Switch gleich nach einem Kauf:** Zeigte Trading 212 den Kauf erst nach 25 Sekunden, blieb er liegen, der Kill-Switch meldete ihn nur als ungeklärt. Jetzt sucht er ihn bis zu 40 Sekunden lang und verkauft ihn mit (`kill_gleich_nach_kauf`).
- **ETF-Modus, Kill-Switch ohne Journal:** War `journal.db` unlesbar, hielt er alles im ETF für seins, auch nicht eingetragene Stücke eines Menschen. Jetzt merkt sich der ETF-Modus seine Stückzahl in `etf_modus.json`, und mehr verkauft er nicht (`kill_ohne_journal`). Ein Kauf, der sich nicht ins Journal eintragen ließ, blieb liegen, gemeldet wurde „verkauft“. Jetzt geht er mit weg (`kill_kauf_nicht_im_journal`).

### Behoben nach der Nachprüfung (zweiter Prüf-Agent, 2026-12-29)
Gilt erst nach Merge, Update und Neustart. H-Nummern: `tests/test_befunde_pr26.py`.
- **Kontonummer nicht abrufbar:** Nach neuen Schlüsseln im selben Ordner `data/` reichte eine einzige Störung beim ersten Abruf, und der Bot handelte im falschen Konto, bis die Nummer kam. Jetzt wartet er nach dem Programmstart, bis Trading 212 sie einmal genannt hat. So lange schützt nur der Stop im Markt. Fehlt sie fünf Durchläufe lang, meldet er sich. Der Kill-Switch verkauft auch ohne sie (H6).
- **Programm beendet, während der Kill-Switch noch lief:** Im Dashboard stand sofort „gestoppt“, auch wenn er noch verkaufte. Ein Kauf von eben stand dann nirgends, und nach dem Neustart bleibt der Bot aus. Jetzt steht dort „Kill-Switch läuft“, bis das Ergebnis da ist. Endet das Programm trotzdem, nennt die Meldung nach dem Neustart die Orders, die noch offen waren (H7, `programm_endet_im_kill_switch`).

### Behoben nach den großen Zufallsrunden (2026-12-29)
Tausende erfundene Läufe je Modus, jeder über mehrere Handelstage. Swing-Modus: ein seltener Fehler (H9). ETF-Modus: neun, alle nur, wenn mehreres zusammenkommt. Gilt erst nach Merge, Update und Neustart. Namen in Klammern: `tests/test_etf_befunde.py`.
- **Kill-Switch meldete „verkauft“, obwohl ein Rest dalag:** Der Bot hatte gerade gekauft, das Depot zeigte den Kauf noch nicht. Der Kill-Switch verkaufte nur, was zu sehen war, und schloss das ganze Journal. Im schlimmsten Lauf lagen danach 1.592 € im Depot, von denen niemand wusste. Jetzt wartet er bis zu 40 Sekunden, bis der Rest auftaucht, und verkauft ihn mit. Taucht er nicht auf, nennt die Antwort die Stückzahl, und im Journal bleibt er stehen (`kill_depot_spaeter_als_historie`).
- **Kill-Switch verkaufte dieselben Stücke zweimal:** Zeigte das Depot seinen ersten Verkauf noch nicht, schickte er ihn noch einmal. Das traf Stücke, die ein Mensch selbst im selben ETF hält. Jetzt sendet er erst nach, wenn sich die Zahl im Depot bewegt hat und genau zum Journal passt (`kill_verkauft_nichts_zweimal`).
- **Depot kam mehrmals leer an:** Ein Verkauf kam nie beim Broker an, und das Depot kam zweimal hintereinander leer. Das galt als Beleg, der Bot vergaß seine Stücke. Jetzt muss der Titel fünfmal nacheinander fehlen, mit mindestens 30 Sekunden Abstand, beim Kill-Switch dreimal in rund 6 Sekunden (`depot_mehrmals_leer`).
- **Mensch kauft, während die Order des Bots wartet:** Im Journal stand als Kaufzeit der Moment, in dem die Order ausgeführt war, nicht der, in dem sie rausging. Was der Mensch dazwischen gekauft hatte, übersah der Bot später und trug zu viel aus, wenn der Mensch wieder verkaufte. Jetzt zählt der Moment der Order (`mensch_kauft_waehrend_order_wartet`).
- **Mensch handelt kurz vor einer Order, die nie ankommt:** Seine Stücke galten als Ausführung der Order des Bots. Offen ist dabei immer, ob das Depot seine Order beim Senden schon zeigte. Jetzt rechnet der Bot beides durch und glaubt im Zweifel, dass seine eigene Order nicht ausgeführt ist, denn sonst stünde sie in der Historie (`mensch_kauft_kurz_vor_verlorener_order`).
- **Kill-Switch neben einem halb ausgeführten Kauf:** Kam der Verkauf des Kill-Switch nie an, buchte der Bot am nächsten Tag einen Verkauf, den es nie gab. Der Kauf davor war beim Rechnen schon im Depot, aber noch nicht im Journal (`kill_neben_halbem_kauf`).
- **Kleiner Verkauf von Hand blieb unbemerkt:** Verkaufte ein Mensch weniger als 0,2 % der Position, zum Beispiel für 9 €, hielt der Bot das für eine Rundung. Später verkaufte er so viel zu viel, und das traf eigene Stücke des Menschen. Jetzt geht er jeder Lücke ab 1 € nach (`kleiner_handverkauf`). Findet er bis zu 0,2 % ohne Verkauf dazu, macht er nach zehn Durchläufen ohne Rückfrage weiter.
- **Eigener Verkauf galt als Verkauf eines Menschen:** Fehlte die Antwort auf einen Verkauf, buchte der Bot ihn nach dem Bestand, ohne die Nummer zu kennen. Verkaufte Tage später ein Mensch ein paar Stücke, zog der Bot beide Verkäufe ab und vergaß den Rest. Jetzt zählen dort nur Orders, die nicht über die API kamen (`eigener_verkauf_ohne_nummer`).
- **Kill-Switch buchte einen Verkauf, den es nie gab:** Der Kauf von eben war fast so groß wie der Bestand davor, und das Depot war Sekunden älter als die Historie. Jetzt holt er nach jeder geklärten Order ein frisches Depot, und die Stückzahl muss genau passen (`kill_verkauf_so_gross_wie_der_kauf`).
- **Bot und Kill-Switch speicherten gleichzeitig:** Beide schrieben in dieselbe Zwischendatei, einer brach mit einem Fehler ab. Betraf beide Modi (H8 in `tests/test_befunde_pr26.py`).
- **Swing-Modus, zweimal verkauft bei gestörter Order-Liste:** Der Stop im Markt hatte verkauft, und die Order-Historie zeigte es. Nur die Liste der offenen Orders antwortete nicht. Dann sah der Bot gar nicht erst in die Historie und verkaufte die gleiche Menge noch einmal, auf Kosten eines Menschen mit demselben Titel. Jetzt zählt die Historie auch dann (H9 in `tests/test_befunde_pr26.py`).
- **Swing-Modus, Kill-Switch gleich nach dem Stop neben Stücken eines Menschen:** Antwortete die Historie, zeigte den Stop aber noch nicht, verkaufte der Kill-Switch nach 15 Sekunden trotzdem. Jetzt nicht mehr: Ein Storno stünde dort sofort (gemessen am 2026-12-27), also hat der Stop wohl verkauft. Seine Antwort sagt das (H9b).

### Bekannt, nicht behoben (gefunden 2026-12-28)
Alles selten, alles nur, wenn ein Mensch im selben Titel handelt oder etwas gestört ist:
- Unbestätigte Stücke schützt der Bot, so gut er kann, aber nicht immer. Sicher ist nur, was in `data/eigene_bestaende.json` steht. Beispiel: Der Stop ist weg, die Order-Historie antwortet gar nicht, und jemand drückt den Kill-Switch. Er verkauft dann nach 15 Sekunden trotzdem. In seiner Antwort steht, dass es zu viel gewesen sein kann (A30).
- Umgekehrt: Antwortet die Historie, zeigt ein Storno aber ausnahmsweise erst später, lässt der Kill-Switch neben Stücken eines Menschen die des Bots liegen. In seiner Antwort steht, dass man in der App nachsehen soll (H9b).
- Verkauft ein Mensch die Stücke des Bots und kauft in derselben Minute eigene, während der Bot verkauft oder neu startet, kann der Bot die neuen erwischen.
- Ist die Zahl in `eigene_bestaende.json` veraltet, verkauft der Bot im Zweifel erst einmal zu wenig und meldet sich nach zehn Durchläufen.
- Ändern sich bei einem Aktiensplit Stückzahl und Kurs nicht gleichzeitig, kann der Stop dazwischen auslösen.
- Storniert ein Mensch in der App den Stop des Bots, legt der Bot erst nach 5 bis 10 Minuten einen neuen in den Markt. So lange schützt nur der Software-Stop. Mit Absicht so: Er wartet, bis sicher ist, dass der alte nicht ausgelöst hat.
- Nach dem Druck auf Pause kann ein laufender Kauf noch bis zu 46 Sekunden später rausgehen.
- Ein einziger falscher Kontowert löst weiter die Tagesgrenze aus (3 %). Mit Absicht so: Es kostet höchstens einen Tag ohne Käufe, und bei einem echten Verlust soll die Grenze sofort greifen.
- Mit kaputtem Journal antworten Kill und Start im Dashboard mit Fehler 500. Verkauft wird trotzdem, die Meldung kommt an.

### Bekannt, nicht behoben (gefunden 2026-12-27)
- Dashboard ohne API-Schlüssel: Journal, Statistik, Pause und Kill antworten mit Fehler 500. Liegt in `app/main.py`, siehe `uebergaben/offen/2026-12-27-oliver-an-dilara-bot-haertung.md`.
- `entry_fill_timeout_seconds` (20 s) zählt nur die Pausen, nicht die Abfragen dazwischen. Wirklich wartet der Bot rund 55 s auf die Ausführung.
- Beim Nachziehen liegt für rund 3 s kein Stop im Markt: Trading 212 gibt die Stücke erst nach dem Storno des alten frei.
- Der Gewinn in EUR nutzt einen einzigen Wechselkurs. Was EUR/USD zwischen Kauf und Verkauf macht, fehlt darin.
- „Heute realisiert“ zählt nach UTC-Datum, nicht nach Berliner Zeit.
- **Behoben (2026-12-27):** Alte Tageskerzen galten als frisch. Lieferte Yahoo nur Kerzen bis vor zwei Wochen, oder scheiterte der Abruf heute, kaufte der Bot auf ein altes Signal (PR #17, Fehler 20). Jetzt muss die letzte Kerze mindestens vom letzten Handelstag der Börse sein (`app/kalender.py`), sonst kein Kauf, Marktfilter aus, neuer Versuch nach 15 Minuten. Preis dafür: Nach einem außerordentlichen freien Tag (Staatstrauer in den USA) kauft der Bot einen Tag lang nichts.
- **Behoben (2026-12-27):** Bei einer Schrittweite wie 0,05 oder 0,5 wurde die Stückzahl aufgerundet (PR #17, Fehler 18). Eine Kauf-Order lag fast eine Minute im Markt statt der eingestellten 20 Sekunden (Fehler 19). Bei EUR und USD fast gleich viel wert stand der Verkaufskurs in EUR im Journal (Fehler 23).
- **Behoben (2026-12-27):** Mit beschädigtem oder gesperrtem `journal.db` brach der Kill-Switch ab und verkaufte nichts. Jetzt verkauft er, was sicher dem Bot gehört: Titel mit gemerktem Stop im Markt und die ETF-Stücke, die sich der ETF-Modus gemerkt hat. Den Rest meldet er. Das Austragen holt der Abgleich nach, sobald das Journal wieder lesbar ist.

## Restrisiken
- Ein Stop löst als Market-Order aus. Bei Kurssprüngen, vor allem über Nacht, kann der Verkauf deutlich schlechter sein.
- Der Software-Stop braucht den laufenden Bot.

## Lehren
- Yahoo lehnt aus der Cloud lange User-Agents mit Fehler 429 ab, kurze gehen. Auf dem Server beachten.
- `data/datahub.db` ist nicht im Repo. Auf einem neuen Rechner muss der Hub die Kerzen neu laden.
- Früher zeigte das Journal Yahoo-Preise statt echter Ausführung und war dadurch zu optimistisch. Seit 2026-10-19 behoben.
- 2026-12-14: Vom Server aus blockt Yahoo den Datenhub dauerhaft mit HTTP 429 (Abruf über `urllib`, `datahub/sources.py`). `yfinance` und `curl` kommen vom selben Server durch. Vermutlich erkennt Yahoo den Python-Abruf. Dienst `tradebot-datahub` deshalb aus. Auf dem Mac nicht beobachtet.
- 2026-12-27: Yahoo-Kurse von `SXRV.DE` sind vor dem 2010-11-01 unbrauchbar: Das Niveau liegt etwa 27 % daneben, dazu Open = 0 und Lücken. Erst ab 2010-11-01 verwenden. Bis 2014 sind viele Tage flach (Open = Close), weil der ETF damals dünn gehandelt wurde. Details in `wissen/gegenrechnung-h1.md`.
