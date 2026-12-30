# Replay: der echte Bot auf alten Kursen

Stand: 2026-12-29 · Auftrag Oliver · Code `sim/replay/`, Test `tests/test_replay.py` · Nur Simulation: kein Konto, keine Schlüssel, kein Netz.

## Kurz
- **Was es ist:** Der unveränderte Bot-Code aus `app/` läuft über alte Kurse. Ersetzt sind nur Uhr, Trading 212, Kursabruf und Meldungen. Ein Prüfer kontrolliert nach jedem Durchlauf, ob der Bot seine Regeln einhält.
- **Was gelaufen ist:** zehn Läufe über je zehn Jahre (2017 bis 2026-12-24) und je 380 kurze Läufe mit Störungen auf dem Bot von heute, mit PR #8, mit der Bot-Härtung und mit PR #30.
- **Taktik:** Der echte Bot verdient damit nichts: im Mittel −1,7 % in zehn Jahren (je nach Tagesverlauf −4,9 bis +2,3 %, PF 0,97). Der Tages-Backtest zeigt für dieselbe Zeit +18 % (PF 1,38). Knapp die Hälfte des Abstands (10 von 24 R) kommt von schlechteren Kursen: Der Backtest kauft genau am Ausbruch, der Bot wartet nach der Eröffnung 30 Minuten und zahlt dann rund 0,5 % mehr. Der Rest sind andere Trades, das ist großteils Zufall.
- **Code ohne Störungen:** In zehn Läufen über je zehn Jahre kein schwerer Regelbruch. Nur das Journal ist zu schön: Es zeigt im Mittel 7 € Gewinn, das Konto hat 17 € verloren.
- **Code mit Störungen** (Netz weg, Neustart, Antwort verloren …), gemessen am 2026-12-29: Der Bot auf `main` verletzt in **135 von 380** Läufen eine wichtige Regel, in 123 davon sagt er nichts. Mit PR #30 sind es **7**, alle bei einem Netzausfall mitten im Kauf, und er meldet jeden selbst. Zahlen je Störungsart unten, die Ursachen stehen in der Fehlerliste.
- **Empfehlung (nicht entschieden):** 1. PR #30 mergen, er enthält alle Behebungen (erledigt 2026-12-30 mit PR #43). 2. Vor jedem Neustart mit neuem Bot-Code Störungsläufe rechnen. 3. Mit der Swing-Taktik kein echtes Geld. Das entscheidet Dilara.
- **Offen:** der ETF-Modus und ein Nachtlauf mit mehreren Tausend Störungen, siehe „Offen“.

## Starten
| Was | Befehl | Dauer |
|---|---|---|
| Zehn Jahre am Stück, wie eingestellt | `python -m sim.replay lauf --am-stueck --bruchteile` | 25 bis 55 min |
| … ohne Kill-Switch, sechs verschiedene Tagesverläufe | `python -m sim.replay lauf --am-stueck --kill aus --bruchteile --startwerte 6` | 25 bis 55 min |
| Zehn Jahre, jedes Jahr mit frischem Bot (schneller) | `python -m sim.replay lauf --bruchteile` | 5 bis 10 min |
| Viele kurze Läufe mit Störungen | `python -m sim.replay stoerung --laeufe 380 --bruchteile` | 8 bis 20 min |
| Großer Störungslauf über Nacht, Starttage ab 2004 | `python -m sim.replay stoerung --von 2004-06-01 --laeufe 7600 --prozesse 20 --app <Ordner>` | 1,5 bis 4 h |
| Einen Fehler nachstellen, mit Ablauf | `python -m sim.replay stoerung --bruchteile --laeufe 1 --zeige --art netz_weg --startwert 20` | 10 s |
| Vergleich mit dem Tages-Backtest, Trade für Trade | `python -m sim.replay vergleich --bruchteile --replay <Ordner eines Laufs ohne Kill-Switch>` | 1 min |
| Weiß der Bot etwas aus der Zukunft? | `python -m sim.replay zukunft --stichtag 2023-06-14 --bruchteile` | 1 bis 4 min |
| Taugen die erzeugten Tagesverläufe? | `python -m sim.replay eichung` | 20 s |

- **`--bruchteile`** gehört beim Bot von heute dazu: Die echte API nennt keine `minTradeQuantity`, deshalb kauft er sonst nur ganze Aktien (Fehler 13). Der gehärtete Bot braucht den Schalter nicht.
- `--app <Ordner>` prüft den Bot-Code aus einem anderen Checkout, z. B. einem Pull Request. `--gegen <Ordner>` vergleicht zwei Störungsläufe. Während ein Lauf rechnet, weder diesen Ordner noch `sim/replay/` ändern.
- `--setze NAME=WERT` ändert eine Einstellung nur für diesen Lauf. Achtung: Varianten der Taktik zu vergleichen ist eine Suche und gehört ins `suchprotokoll.csv` (`suchregeln.md`).
- Ergebnisse liegen in `data/replay/<Name>_<Zeit>/`: `bericht.md`, `trades.csv`, `orders.csv`, `konto.csv`, `verstoesse.csv` und je Lauf `ablauf.log`. Nichts davon kommt ins Repo. Störungsläufe speichern Zwischenstände, ein abgebrochener Lauf ist also nicht umsonst. Platz: rund 0,3 MB je Störungslauf.
- Kurse: Kerzen-Archiv (`betrieb.md`), nur lesend. Es liegt auf Olivers PC, anderer Ort über die Umgebungsvariable `KERZEN_DB`. Ohne Archiv läuft nur der Test.
- Der Replay rechnet mit niedriger Priorität und einem Drittel der Kerne (höchstens 10 Prozesse), mehr oder weniger mit `--prozesse`. Auf dem Mac mit dem Live-Bot klein halten.
- **Schreibsperre:** Der Bot kann im Replay nicht in seinen eigenen Ordner schreiben, keine `.env` lesen und kein anderes Programm starten. Versucht er es, bricht der Lauf ab und nennt den Pfad. Sie fängt Versehen ab, keinen bösen Code: `ctypes` und die SQLite-Befehle `ATTACH` und `VACUUM INTO` sieht sie nicht. `--app` deshalb auf eine Kopie oder einen eigenen Checkout zeigen lassen, nicht auf den Ordner des Live-Bots.
- Änderungszeiten von Dateien (`st_mtime`) kommen weiter von der echten Uhr. Der Bot liest sie nur bei `eigene_bestaende.json`, und die gibt es im Replay nicht.
- Jeder Bericht nennt Python, numpy, pandas und das Betriebssystem. Warnt er vor dem numpy-Fehler 28681: siehe `fallen.md`.

## Ergebnis 2017 bis 2026
Start 1.000 €. Kosten: 0,15 % Währungsgebühr je Richtung, Spanne Geld/Brief 0,04 % (in den ersten 15 Minuten dreimal so viel), Rutscher 0,05 % je Ausführung. Der Bot kauft Teile von Aktien (`--bruchteile`), außer im letzten Lauf.

| Lauf | Trades | Treffer | PF | Ø R | Rendite | größter Rücksetzer |
|---|---|---|---|---|---|---|
| Tages-Backtest (bisherige Rechnung) | 163 | 31 % | 1,38 | 0,14 | +18,1 % | −14,2 % |
| **Echter Bot, ohne Kill-Switch**, Mittel aus 6 Tagesverläufen | 172 | 31 % | 0,97 | −0,01 | **−1,7 %** | −12,7 % |
| … Spannweite der 6 Läufe | 167 bis 180 | 29 bis 34 % | 0,90 bis 1,05 | −0,04 bis 0,03 | −4,9 bis +2,3 % | −14,7 bis −10,1 % |
| **Echter Bot, wie eingestellt** (Kill-Switch 10 %) | 105 | 31 % | 0,79 | −0,08 | **−6,6 %** | −9,4 % |
| … ein Mensch gibt den Kill-Switch nach 7 Tagen frei | 171 | 31 % | 0,96 | −0,01 | −2,1 % | −11,3 % |
| … ohne Kill-Switch, vorsichtig (nach dem Kauf kommt zuerst das Tagestief) | 172 | 30 % | 0,94 | −0,01 | −3,0 % | −12,2 % |
| … ohne Kill-Switch, nur ganze Aktien (so kauft er heute, Fehler 13) | 119 | 30 % | 0,56 | −0,16 | −11,7 % | −14,7 % |

Die vier unteren Läufe nehmen den ersten der sechs Tagesverläufe. Der brachte ohne Kill-Switch −3,0 %. Rücksetzer: Stand am Tagesende.

- **Kosten fressen den Vorteil.** Vor Kosten bringen die Trades in zehn Jahren im Mittel 74 €. Gebühr (58 €), Spanne und Rutscher (33 €) nehmen 91 € wieder weg.
- **Kill-Switch:** Er löst am 2023-11-28 aus. Danach steht der Bot, bis ihn ein Mensch freigibt, im Lauf also gut drei Jahre.
- **Vorsichtiger Modus:** Er ändert nur einen von 172 Trades. Am Kauftag liegt das Tagestief fast immer weit über dem Stop, die Reihenfolge ist dann egal.
- **Wie sicher ist das?** Der Schnitt liegt bei −0,01 R je Trade, die Unsicherheit bei ±0,10 R. 170 Trades sind zu wenige, um einen kleinen Vorteil zu beweisen oder auszuschließen. Ohne die fünf besten Trades wären es −27 R statt −1 R.
- **Zum Einordnen:** S&P 500 halten brachte im selben Zeitraum +232 % (in Dollar, ohne Dividenden) bei −34 % Rücksetzer. Der Bot hat allerdings im Schnitt nur rund 11 % des Kontos in einer Position und ist rund die Hälfte der Zeit gar nicht investiert.
- **Regeln:** In allen zehn Läufen kein schwerer Regelbruch. Nur das Journal ist ungenau (Fehler 18, 20, 21): Es zeigt in jedem der sechs Läufe 20 bis 30 € mehr als das Konto, in zwei davon einen kleinen Gewinn statt des Verlusts.

## Warum schlechter als der Tages-Backtest?
Der Tages-Backtest lässt sich mit den Archivkursen genau wiederholen (163 Trades, PF 1,38, +18,1 %, −14,2 %). Er kommt auf +23 R, der Bot im Mittel der sechs Läufe auf −1 R. Der Abstand von 24 R teilt sich so auf:

| Trades | Anzahl | Backtest | Bot |
|---|---|---|---|
| in beiden | 100 | +10,3 R | +0,1 R |
| nur im Backtest | 62 | +13,1 R | – |
| nur beim Bot | 71 | – | −1,3 R |

- **Dieselben Trades, schlechtere Kurse: 10 R, gut belegt.** Der Backtest kauft genau am Ausbruch, auch in der ersten Minute. Der Bot wartet 30 Minuten und zahlt dann im Schnitt 0,53 % mehr (Unsicherheit ±0,14 %). Beim Verkauf verliert er weitere 0,25 % (±0,13 %). Weil der Backtest pauschal 0,20 % mehr Kosten ansetzt, bleiben dem Bot je Trade 0,54 % weniger (±0,23 %).
- **Andere Trades: 14 R, großteils Zufall.** Es darf nur eine Position offen sein. Jede kleine Abweichung führt deshalb danach zu anderen Trades. Wenige große Gewinner entscheiden über das Ergebnis, und die erwischt mal der eine, mal der andere.
- **Verpasste Ausbrüche sind nicht das Problem.** Rund 17 Trades gab es nur in den ersten 30 Minuten. Der Bot verpasst sie, es waren aber zusammen Verlierer (−2,6 R).

Ob ein früherer Kauf besser wäre, könnte der Replay messen. Das wäre eine neue Variante der Taktik und braucht vorher eine Zeile im `suchprotokoll.csv`. Deshalb ist es hier nicht gerechnet.

## Kann man dem Replay trauen?
| Frage | Gegenprobe | Ergebnis |
|---|---|---|
| Kommt zweimal dasselbe heraus? | Zehn Jahre am Stück und zehn Einzeljahre je zweimal gerechnet | Ja, Orders, Konto und Trades sind gleich (`a8a17622b00c50fc`, `6fbe8d4009a6cb13`) |
| Weiß der Bot etwas aus der Zukunft? | Kurse am Stichtag abgeschnitten oder ab da verändert, Orders bis dahin verglichen | Nein. Stichtag 2023-06-14: 49 von 49 Orders gleich, 2025-06-11: 12 von 12 |
| Sind die erzeugten Tagesverläufe echt genug? | 2.034 echte Titel-Tage seit 2026-10-22 gegen erzeugte (`eichung`) | Weg, Spanne je Kerze und Uhrzeit von Hoch und Tief weichen 2 bis 8 % ab. Der Bot kauft auf echten Verläufen 0,47 % teurer als der Tages-Backtest, auf erzeugten 0,46 % |
| Ändert der erzeugte Verlauf das Ergebnis? | 2025 und 2026 mit echten Kerzen gegen nur erzeugte, je neun Tagesverläufe | Nicht messbar: im Mittel +2,6 % mit echten Kerzen, +4,0 % mit erzeugten. Der Unterschied von 1,4 Punkten liegt im Zufallsbereich (Unsicherheit ±1,2) |
| Antwortet das nachgebaute Trading 212 wie das echte? | Antworten des Übungskontos vom 2026-12-27 daneben gelegt | Status, Felder und Zeitformate gleich |
| Stimmen die Kosten? | Rutscher beim Verkauf: echtes Journal (23 Verkäufe) gegen Replay | im Mittel 0,059 % gegen 0,054 % |
| Stimmen die Handelszeiten? | Börsenzeiten der API vom 2026-12-07 bis 2026-12-24 | gleich, auch der halbe Tag am 24.12. |
| Findet der Prüfer Fehler? | `tests/test_replay.py` baut absichtlich Fehler ein | er meldet sie |

**Grenzen:**
- Die Aktienliste ist die von heute (Survivorship-Bias), das Ergebnis also eher zu gut.
- Quartalszahlen fehlen im Archiv. Der Filter „kein Kauf vor Zahlen“ ist deshalb wirkungslos, im Tages-Backtest ebenso.
- Vor 2024-12 gibt es nur Tageskerzen. Der Verlauf innerhalb des Tages ist erzeugt.
- Feine Kerzen zählen nur, wenn sie höchstens 1 % außerhalb der Tageskerze liegen. 43 Titel-Tage fallen durch (noch nicht eingerechneter Aktiensplit oder Fehlspitze bei Yahoo) und werden erzeugt.
- Das Volumen der laufenden Kerze ist aus dem fertigen Tag abgeleitet, also ein kleiner Blick in die Zukunft. Der Swing-Modus nutzt kein Volumen. Wer den alten Intraday-Modus im Replay rechnen will, muss das vorher ändern.
- Ein Limit genau auf dem Tagestief oder Tageshoch gilt als voll ausgeführt. In echt stünde man dort in der Schlange. Beim Bot kaum von Belang, seine Limits liegen über dem Kurs.
- Erzeugte Verläufe springen zwischen zwei 5-Minuten-Kerzen um höchstens rund 0,01 bis 0,03 %. Nicht geändert, weil sonst die Startwerte in der Fehlerliste nichts mehr nachstellen.
- EUR/USD kommt aus Tageskerzen, im einzelnen Moment 0,2 bis 0,3 % ungenau, aber nicht in eine Richtung.
- Nicht geprüft: der Yahoo-Abruf selbst (`market_data.py`), das Dashboard, andere Märkte als US, der alte Intraday-Modus, der ETF-Modus (siehe unten).
- Das nachgebaute Trading 212 folgt den am Übungskonto gemessenen Antworten und der API-Doku (`architektur.md`). Ausgeführte Orders sind dort noch nicht gemessen, und die Ablehnung `price-too-far` ist nicht nachgebaut. Der erste echte Trade bleibt der erste echte Test.

## Offen
1. **Nachtlauf mit Störungen auf dem gehärteten Bot.** Gerechnet sind 380 Läufe je Stand (20 je Störungsart, Starttage 2017 bis 2026), zuletzt am 2026-12-29. Seltene Fehler finden erst mehrere Tausend:
   `python -m sim.replay stoerung --von 2004-06-01 --laeufe 7600 --prozesse 5 --app "<Ordner>" --name nacht`
   Das sind 400 Läufe je Störungsart, mit 5 Prozessen rund 6 Stunden. Ohne `--bruchteile`, damit die Antworten wie in der echten API aussehen.
2. **ETF-Modus.** Was dem Replay dafür fehlt, steht unten.
3. **Ausgeführte Orders** am Übungskonto messen und mit dem nachgebauten Trading 212 vergleichen (Felder, Kurse, Zeitpunkt).

## Fehlerliste des Bots
Nachstellen: `python -m sim.replay stoerung --bruchteile --laeufe 1 --zeige --art <Art> --startwert <Nr>`. Zeilennummern: `main`, Stand 2026-12-27. Die letzten beiden Spalten: Verhalten mit PR #8 (`4816c94`) und mit der Bot-Härtung (PR #19, Stand `d880c4f`). Beide sind noch nicht auf `main`. Am Bot-Code der Härtung hat sich seitdem nichts geändert (geprüft bis `c730722`). Die Nummern gelten nur hier: PR #17 hat eine eigene Liste, zufällig auch mit 23 Fehlern, aber mit anderen Nummern.

**Schwer** (doppelte oder unbeaufsichtigte Position, Sicherung wirkungslos)

| Nr | Fehler | Stelle | Nachstellen | PR #8 | Härtung |
|---|---|---|---|---|---|
| 1 | **Order doppelt gesendet.** Trading 212 nimmt die Order an, die Antwort geht verloren, der Bot schickt sie bis zu zweimal erneut. Folge: doppelte oder dreifache Position, zwei Stops | `app/trading212_client.py:97-103` | `antwort_verloren` 57 | behoben | behoben |
| 2 | **Marktorder hinterher.** Ist unklar, ob die Limit-Order ankam (z. B. Fehler 504), kauft der Bot sofort noch einmal als Marktorder | `app/bot_engine.py:609-614` | `serverfehler` 60 | behoben | behoben |
| 3 | **Gekauft und vergessen.** Fällt direkt nach dem Kauf das Netz aus, steht der Kauf nicht im Journal, hat keinen Stop, und der Bot kauft den Titel später noch einmal | `app/bot_engine.py:616-624` | `netz_weg` 20 | behoben | behoben |
| 4 | **Gilt als verkauft, ist aber noch da.** Trading 212 lehnt einen Verkauf ab, wenn die Stücke für einen Stop reserviert sind, den der Bot nicht (mehr) kennt. Der Bot liest das als „Position weg“ und schließt nur sein Journal. Auch bei Teilausführung gilt ein angenommener Verkauf sofort als erledigt, der Bot kauft schon den nächsten Titel | `app/bot_engine.py:797-803`, `app/broker_stop.py:50-63` | `netz_weg` 115 | größtenteils, Teilausführung nicht | behoben |
| 5 | **Neustart mitten im Kauf.** Zwischen Kauf und Journal-Eintrag liegen einige Sekunden. Startet der Bot da neu, kennt er die Position nie: kein Stop, kein Verkauf, zweiter Kauf. Der Abgleich sucht nur Trades, die beim Broker fehlen, nicht umgekehrt | `app/bot_engine.py:1382-1391`, `818-835` | `datei_kaputt` 17, `neustart` 139 | offen | behoben |
| 6 | **Position erscheint zu spät.** Zeigt Trading 212 die Position erst nach mehr als 20 Sekunden, meldet der Bot „Kein Einstieg“ und kauft nach 30 Minuten noch einmal | `app/bot_engine.py:616-642` | `spaet_sichtbar` 159 | sperrt sich und meldet | behoben |
| 7 | **Kill-Switch vergessen.** Ist `equity_guard.json` nach einem Absturz leer oder kaputt, beginnt der Bot mit einem neuen Hoch und kauft wieder. Die Datei wird jede Minute ohne Absicherung überschrieben | `app/bot_engine.py:353-356`, `371` | `kill_switch` 183 | offen | behoben |
| 8 | **Stop vergessen.** Ist `broker_stops.json` nach einem Absturz leer oder kaputt, weiß der Bot nichts mehr von seinem Stop bei Trading 212 und zieht ihn nicht mehr nach. Der nächste Verkauf wird abgelehnt (Fehler 4): Journal „verkauft“, die Position bleibt unbeaufsichtigt liegen | `app/broker_stop.py:29-41` | `datei_kaputt` 93 | behoben | behoben |
| 9 | **Notfall-Knopf während eines Kaufs.** Der Knopf verkauft nur, was schon im Journal steht. Ein gerade laufender Kauf bleibt liegen, der Bot ist gestoppt und meldet „Geschlossen: keine Position“ | `app/bot_engine.py:152-170`, `861-868` | `not_aus` 35 | offen | behoben |
| 10 | **Teil von Hand verkauft.** Der Bot will weiter die alte Stückzahl verkaufen, Trading 212 lehnt ab, der Bot schließt sein Journal. Der Rest liegt ohne Stop und Aufsicht da | `app/bot_engine.py:797-803`, `app/broker_stop.py:81-109` | `hand_verkauf` 123 | offen | behoben mit PR #26 |
| 11 | **Pause vergessen.** Die Pause steht nur im Speicher. Nach einem Neustart kauft der Bot, obwohl ihn ein Mensch pausiert hat | `app/bot_engine.py:93-94`, `130-140` | `pause` 53 | offen | behoben mit PR #26 |
| 12 | **Aktiensplit.** Nach einem Split über Nacht hält der Bot den kleineren Kurs für einen Absturz, verkauft die alte Stückzahl, und der Rest bleibt ohne Stop liegen. Selten, aber mehrere unserer Titel hatten Splits | `app/bot_engine.py:1401-1441` | `aktiensplit` 52 | offen | behoben mit PR #26 |

**Mittel** (entgangene Trades, falsche Zahlen, Sicherung lückenhaft)

| Nr | Fehler | Stelle | Nachstellen | PR #8 | Härtung |
|---|---|---|---|---|---|
| 13 | **Nur ganze Aktien.** Die echte API liefert `minTradeQuantity` nicht, der Bot rundet auf ganze Stücke ab. Im Zehn-Jahres-Lauf sind es 119 statt 172 Trades und −11,7 % statt −3,0 % (grob, weil alte Kurse um Splits bereinigt sind) | `app/trading212_client.py:212-237` | jeder Lauf ohne `--bruchteile` | offen | behoben |
| 14 | **Ausstieg abgehakt, bevor er gelingt.** Scheitert der tägliche Verkauf „Schluss unter EMA10“, versucht es der Bot erst am nächsten Handelstag wieder | `app/bot_engine.py:1467-1469` | `serverfehler` 307 | offen | behoben |
| 15 | **Alte Tageskerze.** Fehlt bei Yahoo um Mitternacht der letzte Handelstag, rechnet der Bot den ganzen Tag mit dem vorletzten: Kauf auf altem Signal, verpasster Ausstieg. Wie oft Yahoo so spät ist, ist ungeprüft | `app/bot_engine.py:956-966` | `yahoo_alt` 214 (Kauf), 24 (Ausstieg) | offen | behoben mit PR #26 |
| 16 | **Tageslimit vergessen.** Nach einem Neustart zählt der Tagesverlust wieder ab null | `app/risk_manager.py:43-66` | `tageslimit` 70 | offen | behoben |
| 17 | **Freigabe wirkt nicht.** `"halted": false` in `equity_guard.json` soll den Kill-Switch freigeben, steht so im Code. Das alte Hoch bleibt aber stehen, der Bot sperrt sich sofort wieder. Nur Löschen der Datei hilft | `app/bot_engine.py:348`, `357-360` | `kill_switch` 316 | offen | offen, die Anleitung ist berichtigt |
| 18 | **Falscher Verkaufskurs im Journal.** Löst der Stop beim Broker aus, bucht der Bot den Stop-Preis statt des echten Kurses. Bei Kurslücken ist der Verlust in Wahrheit größer (im Beispiel −20,66 € statt −7,83 €), in zehn Jahren 6- bis 7-mal, im Schnitt 2,70 € | `app/bot_engine.py:837-849` | `kursluecke` 49 | offen | behoben |
| 19 | **Dollar als Euro gebucht.** Nach einem Neustart fehlt der Wechselkurs, das Journal rechnet mit 1,0. Der Notfall-Knopf rechnet immer mit 1,0 | `app/bot_engine.py:1163-1164`, `870-871` | `stop_im_aus` 314, `not_aus` 282 | offen | behoben |
| 20 | **Feiertage und halbe Handelstage unbekannt.** Am 24.12. schließt die New Yorker Börse um 19 Uhr deutscher Zeit, der Bot kauft auch noch kurz davor. An Feiertagen verkauft er in die geschlossene Börse und bucht den Kurs vom Vortag, verkauft wird erst am nächsten Handelstag (zwei- bis viermal in zehn Jahren). Die echten Zeiten nennt die API unter `/equity/metadata/exchanges` | `app/bot_engine.py:916-928` | `aktiensplit` 33 (halber Tag), `python -m sim.replay lauf --bruchteile --von 2026-06-10 --bis 2026-07-07` (Feiertag 3.7.) | offen | behoben mit PR #26 |

**Niedrig**

| Nr | Fehler | Stelle | Nachstellen | PR #8 | Härtung |
|---|---|---|---|---|---|
| 21 | **Währung fehlt im Gewinn.** Das Journal rechnet Kauf und Verkauf mit demselben Wechselkurs. Die Bewegung EUR/USD während der Haltezeit fehlt in fast jedem Trade, im Schnitt 1 € nach oben oder unten | `app/journal.py:135-137` | jeder Lauf | offen | offen |
| 22 | **Ersatz-Verkaufskurs mischt Währungen.** Der Weg über den Kontostand vergleicht Euro mit Dollar und greift nur, wenn beide fast gleich viel wert sind. Nur gelesen, nicht nachgestellt | `app/bot_engine.py:748-753` | – | offen | behoben mit PR #26 |
| 23 | **Leere Konto-Antwort am Tagesbeginn.** Meldet Trading 212 als ersten Wert des Tages 0 €, ist das Tageslimit für diesen Tag aus. Nur gelesen, nicht nachgestellt | `app/bot_engine.py:235`, `app/risk_manager.py:48-60` | – | offen | behoben |

## Störungsläufe: main gegen PR #30 (2026-12-29)
Je Störungsart 20 kurze Läufe, für beide Stände dieselben. Gezählt sind Läufe mit mindestens einem schweren Verstoß, in Klammern: davon ohne Meldung an den Menschen. Bot-Code: `main` (`5164263`) und PR #30 (`0a9da30`).

| Störungsart | main | PR #30 |
|---|---|---|
| `aktiensplit` | 19 (18) | 0 |
| `antwort_verloren` | 16 (14) | 0 |
| `serverfehler` | 15 (13) | 0 |
| `gemischt` | 15 (13) | 0 |
| `datei_kaputt` | 14 (12) | 0 |
| `not_aus` | 11 (11) | 0 |
| `pause` | 11 (11) | 0 |
| `neustart` | 9 (9) | 0 |
| `hand_verkauf` | 9 (7) | 0 |
| `netz_weg` | 8 (7) | 7 (0) |
| `kill_switch` | 6 (6) | 0 |
| `spaet_sichtbar` | 2 (2) | 0 |
| die übrigen sieben | 0 | 0 |
| **zusammen (380 Läufe)** | **135 (123)** | **7 (0)** |

- **Die sieben:** Das Netz fällt mitten im Kauf aus. So lange (8 bis 19 Minuten) fehlen Journal-Eintrag und Stop, das lässt sich nicht verhindern. Der Bot meldet es und trägt den Kauf nach, sobald das Netz wieder da ist.
- **Der Prüfstand selbst hatte zwei Fehler** (behoben im Branch `oliver/replay-start`): Nach einem Absturz drückte er auf „Start“ und hob damit eine Pause auf. Und nach einem Aktiensplit galt jeder neue Stop als gesunken. Mit dem alten Prüfstand hatte PR #30 deshalb 35 statt 7 Läufe mit Verstoß.
- **Was ein Mensch nebenbei in der App tut,** prüft der Replay nur grob (`hand_verkauf`). Genauer tun das die Zufallstests aus PR #30 (`tests/nachbau_swing.py`, `tests/nachbau_etf.py`).

## Ältere Messung: main, PR #8 und Bot-Härtung
Gemessen in der Nacht auf den 2026-12-28 mit dem alten Prüfstand, deshalb nicht genau mit der Tabelle darüber vergleichbar. Je Störungsart 20 kurze Läufe, für alle drei Stände dieselben. Gezählt sind Läufe mit mindestens einem schweren Verstoß, in Klammern: davon ohne Meldung an den Menschen.

| Störungsart | main | PR #8 | Härtung |
|---|---|---|---|
| `antwort_verloren`: Order angenommen, die Antwort kommt nie an | 16 (14) | 0 | 0 |
| `serverfehler`: Serien von 5xx-Antworten, Orders mal angenommen, mal nicht | 16 (13) | 0 | 0 |
| `netz_weg`: Netz 1 bis 90 Minuten weg, auch mitten im Kauf | 9 (8) | 5 (0) | 5 (0) |
| `spaet_sichtbar`: Positionen und Historie erscheinen bis zu 90 Sekunden später | 3 (3) | 2 (0) | 0 |
| `neustart`: Neustart an beliebiger Stelle, auch direkt nach einer Order | 7 (7) | 5 (5) | 0 |
| `datei_kaputt`: Stromausfall beim Schreiben, eine Zustandsdatei ist danach leer oder abgeschnitten | 15 (13) | 7 (7) | 0 |
| `not_aus`: Notfall-Knopf, auch mitten im Kauf | 12 (12) | 11 (11) | 0 |
| `kill_switch`: Kill-Switch löst aus, danach Neustart, kaputte Datei oder Freigabe | 8 (8) | 8 (8) | 0 |
| `tageslimit`: Tageslimit erreicht, danach Neustart | 1 (1) | 1 (1) | 0 |
| `pause`: Mensch pausiert den Bot, danach startet der Prozess neu | 11 (11) | 11 (11) | **11 (11)** |
| `hand_verkauf`: Ein Mensch verkauft die Position oder einen Teil in der App | 10 (8) | 10 (8) | 10 (0) |
| `aktiensplit`: Aktiensplit mit offener Position | 19 (19) | 19 (19) | 18 (0) |
| `gemischt`: vier Arten gleichzeitig | 13 (10) | 5 (3) | 1 (0) |
| 429-Serien, Yahoo weg, Yahoo veraltet, Teilausführung, Stop löst aus während der Bot aus ist, Kurslücke | 0 | 0 | 0 |
| **zusammen (380 Läufe)** | **140 (127)** | **84 (73)** | **45 (11)** |

- **PR #8 hält bei Netz- und Serverproblemen:** Dort bleibt kein schwerer Verstoß mehr ungemeldet. In 56 Läufen ist der Fehler ganz weg, neue Fehler gibt es nicht.
- **Der Preis:** In 16 der 380 Läufe sperrt sich der Bot mit PR #8, weil er nicht weiß, ob gekauft wurde. In 9 davon lag wirklich eine Position da, in 7 nicht. Er kauft erst wieder, wenn ein Mensch nachgesehen hat.
- **Die Bot-Härtung räumt fast alles auf:** In 95 der 140 Läufe ist der schwere Verstoß weg, neue gibt es nicht. Bei Netzausfall mitten im Kauf fehlen Journal-Eintrag und Stop nur so lange, wie das Netz weg ist (8 bis 19 Minuten). Danach trägt der Bot den Kauf selbst nach. Teilverkauf von Hand und Aktiensplit meldet er und sperrt sich.
- **Was dort noch ungemeldet bleibt:** nur die vergessene Pause (Fehler 11). Feiertage und halbe Handelstage (Fehler 20) kennt auch der gehärtete Bot nicht. Beides steht noch nicht in der Liste „Bekannt, nicht behoben“ von PR #19. Verwandt mit der Pause: Auch der Notfall-Knopf gilt nur bis zum nächsten Programmstart, das meldet PR #19 selbst.
- **Nie aufgetreten,** auf keinem der drei Stände: gesunkener Stop, nicht ausgeführter Stop, Kauf bei ausgeschaltetem Marktfilter, Programmabsturz, hängender Durchlauf.
- Ein Lauf dauert im Schnitt drei Wochen Börsenzeit, 380 Läufe sind zusammen 24 Jahre. Sie treffen bewusst die heiklen Momente. Die Zahlen sagen also, **was** schiefgehen kann, nicht, wie oft es im Alltag passiert.

## Was für den ETF-Modus noch fehlt
Der Replay kann heute nur die Swing-Taktik mit US-Aktien. Bei `strategy_mode = "etf"` hört er mit einer Meldung auf. Für den ETF-Modus (Branch `oliver/etf-modus`, gelesen am Stand `3f21689`) fehlt:
1. **Zweite Börse:** Xetra mit eigenen Handelszeiten, halben Tagen und Feiertagen. Heute gilt überall der New Yorker Kalender, auch dafür, wann der Bot wach ist.
2. **Kurse:** SXRV.DE und ^NDX laden, SXRV.DE rund 15 Minuten verspätet wie bei Yahoo. Im Archiv liegen Tageskerzen (brauchbar ab 2015), Stundenkerzen ab 2024-12-23 und 5-Minuten-Kerzen ab 2026-10-22. Die Tageskerzen vom 2026-12-18 und 2026-12-21 fehlen.
3. **Broker:** Titel in Euro ohne Umrechnung und Währungsgebühr, die echte ISIN, Spanne eines ETF.
4. **Prüfer:** eigene Regeln, z. B. Anteil nach der Order = Ziel, höchstens eine Order je Tag und Schritt, kein Kauf auf altem ^NDX-Schluss, nie mehr Geld als `etf_einsatz_pct`. Die Swing-Regeln (Stop, 40 %, Einstiegsfenster) passen dort nicht.
5. **Störungen:** Starttage rund um Umschichtungen, kaputte `etf_modus.json`, Käufe von Hand, verspäteter ^NDX-Schluss, Order kurz vor Handelsschluss.
6. **Vergleich** gegen `sim/zielgewichte.py` statt gegen den Swing-Backtest.

Was heute schon geht: `--app <ETF-Ordner>` prüft dort den Swing-Teil. In 189 gleichen Störungsläufen sendet der ETF-Zweig im Swing-Modus genau dieselben Orders wie der gehärtete Bot. Ein Nachtlauf auf dem ETF-Zweig lohnt sich deshalb erst, wenn der Replay den ETF-Modus kann.

## Aufbau
| Datei | Aufgabe |
|---|---|
| `uhr.py` | Künstliche Zeit für alle Module in `app/`. Warten stellt die Uhr vor |
| `kurse.py` | Kurse aus dem Archiv, nur bis zum künstlichen Jetzt. Tagesverlauf aus echten 5-Minuten-Kerzen (ab 2026-10-21), echten Stundenkerzen (ab 2024-12) oder erzeugt |
| `broker.py` | Nachgebautes Trading 212: Konto, Orders, Gebühr, Spanne, Kurslücken, HTTP-Schnittstelle mit Rate-Limits |
| `umgebung.py` | Lädt den Bot aus einem Ordner, sperrt Netz, Schlüssel und das Schreiben in diesen Ordner |
| `lauf.py` | Treibt die echte Schleife `_run_loop`, mehrere Läufe parallel |
| `pruefer.py` | 27 Regeln, zu jedem Verstoß Zeit, Titel und Ablauf |
| `stoerungen.py` | 19 Arten von Störungen, mit Startwert wiederholbar |
| `bericht.py`, `vergleich.py`, `zukunft.py`, `eichung.py` | Berichte und Gegenproben |
