# Replay: der echte Bot auf alten Kursen

Stand: 2026-12-29 · Auftrag Oliver · Code `sim/replay/`, Tests `tests/test_replay.py` und `tests/test_replay_etf.py` (ETF-Modus) · Nur Simulation: kein Konto, keine Schlüssel, kein Netz.

## Kurz
- **Was es ist:** Der unveränderte Bot-Code aus `app/` läuft über alte Kurse. Ersetzt sind nur Uhr, Trading 212, Kursabruf und Meldungen. Ein Prüfer kontrolliert nach jedem Durchlauf, ob der Bot seine Regeln einhält. Das geht für den ETF-Modus und den Swing-Modus.

**ETF-Modus** (Bot-Stand `8230a9c` vom 2026-12-29, steckt in PR #30, noch nicht auf `main`):
- **Bringt der Bot dasselbe wie die Rechnung? Ja.** In zehn Jahren 1,113 statt 1,119 % im Monat bei vollem Einsatz, 0,587 statt 0,589 % bei halbem. Beide handeln an denselben 270 Tagen, die Abweichung liegt in jedem Jahr unter 0,4 Punkten.
- **Not-Aus:** Mit 50 % Einsatz löst er in zehn Jahren nie aus, mit 100 % neunmal. Gibt ihn dort niemand frei, kauft der Bot ab August 2017 nichts mehr: +13,6 % statt +275,8 %. Gibt ihn ein Mensch jedes Mal nach 7 Tagen frei, sind es +271,6 %.
- **Hält er seine Regeln ein?** Ohne Störungen ja, in zehn Jahren kein Verstoß. Mit Störungen verletzt er in 18 von 1.200 kurzen Läufen eine wichtige Regel, in 8 davon sagt er nichts dazu. Neunmal war seine Merk-Datei zerstört, achtmal lieferte Yahoo einen falschen Kurs, einmal kaufte er zweimal am selben Tag. Der Stand vom 2026-12-27 verletzte noch in 70 von 290 Läufen eine Regel.
- **Wichtigster offener Fehler (E8):** Zeigt Trading 212 eine ausgeführte Order länger als 10 Minuten nicht an, kann der Bot sie noch einmal senden. Beim Verkauf muss dafür noch die Antwort verloren gehen, beim Kauf das Programm genau beim Senden abstürzen. Wie schnell Trading 212 wirklich ist, zeigt erst das Übungskonto.
- **Achtung beim ersten Kauf:** Fehlt bei Yahoo die Tageskerze von gestern, kauft der Bot nicht. Er meldet es und versucht es jede Minute neu. Am 2026-12-29 um 9:03 Uhr war es so. Der Übungslauf kann deshalb ein paar Tage später anfangen als gedacht (E7).
- **Empfehlung (nicht entschieden):** Für das Übungskonto reicht es. Vor echtem Geld: 1. E8 beheben. 2. Im Übungskonto messen, wie schnell eine Ausführung zu sehen ist, wie groß die Spanne um 9:15 Uhr ist und wie eine Order in mehreren Teilen aussieht. 3. Nach jeder Änderung am ETF-Code die Störungsläufe wiederholen (35 Minuten). 4. Mit 50 % Einsatz anfangen: Mit 100 % muss fast jedes Jahr jemand den Not-Aus freigeben. Das entscheidet Dilara.

**Swing-Modus:**
- **Was gelaufen ist:** zehn Läufe über je zehn Jahre (2017 bis 2026-12-24) und je 380 kurze Läufe mit Störungen auf dem Bot von heute, mit PR #8, mit der Bot-Härtung und mit PR #30.
- **Taktik:** Der echte Bot verdient damit nichts: im Mittel −1,7 % in zehn Jahren (je nach Tagesverlauf −4,9 bis +2,3 %, PF 0,97). Der Tages-Backtest zeigt für dieselbe Zeit +18 % (PF 1,38). Knapp die Hälfte des Abstands (10 von 24 R) kommt von schlechteren Kursen: Der Backtest kauft genau am Ausbruch, der Bot wartet nach der Eröffnung 30 Minuten und zahlt dann rund 0,5 % mehr. Der Rest sind andere Trades, das ist großteils Zufall.
- **Code ohne Störungen:** In zehn Läufen über je zehn Jahre kein schwerer Regelbruch. Nur das Journal ist zu schön: Es zeigt im Mittel 7 € Gewinn, das Konto hat 17 € verloren.
- **Code mit Störungen** (Netz weg, Neustart, Antwort verloren …), gemessen am 2026-12-29: Der Bot auf `main` verletzt in **135 von 380** Läufen eine wichtige Regel, in 123 davon sagt er nichts. Mit PR #30 sind es **7**, alle bei einem Netzausfall mitten im Kauf, und er meldet jeden selbst. Zahlen je Störungsart unten, die Ursachen stehen in der Fehlerliste.
- **Empfehlung (nicht entschieden):** 1. PR #30 mergen, er enthält alle Behebungen. 2. Vor jedem Neustart mit neuem Bot-Code Störungsläufe rechnen. 3. Mit der Swing-Taktik kein echtes Geld. Das entscheidet Dilara.
- **Offen:** ein Nachtlauf mit mehreren Tausend Störungen, siehe „Offen“.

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
| **ETF-Modus:** zehn Jahre, zweimal gerechnet | `python -m sim.replay lauf --etf --app <Ordner> --setze etf_einsatz_pct=100 --kill aus --zweimal` | 35 min |
| … Vergleich mit der Rechnung, je Jahr | `python -m sim.replay vergleich --etf --app <Ordner> --replay <Ordner dieses Laufs>` | 20 s |
| … Störungsläufe | `python -m sim.replay stoerung --etf --app <Ordner> --startwert 0 --laeufe 600 --prozesse 3` | 35 min |
| … einen Fehler nachstellen, mit Ablauf | `python -m sim.replay stoerung --etf --app <Ordner> --laeufe 1 --zeige --art <Art> --startwert <Nr>` | 10 s |
| … weiß der Bot etwas aus der Zukunft? | `python -m sim.replay zukunft --etf --app <Ordner> --stichtag 2023-03-15` | 1 min |

- **ETF-Modus:** `--etf` ist dasselbe wie `--setze strategy_mode=etf`. Solange der Modus nicht auf `main` ist, braucht es `--app` mit dem ausgepackten Branch: `git archive origin/oliver/restfehler | tar -x -C <leerer Ordner>`. Halber Einsatz (50 %) ist der Standard.
- **`--bruchteile`** gehört beim Bot von heute dazu: Die echte API nennt keine `minTradeQuantity`, deshalb kauft er sonst nur ganze Aktien (Fehler 13). Der gehärtete Bot braucht den Schalter nicht.
- `--app <Ordner>` prüft den Bot-Code aus einem anderen Checkout, z. B. einem Pull Request. `--gegen <Ordner>` vergleicht zwei Störungsläufe. Während ein Lauf rechnet, weder diesen Ordner noch `sim/replay/` ändern.
- `--setze NAME=WERT` ändert eine Einstellung nur für diesen Lauf. Achtung: Varianten der Taktik zu vergleichen ist eine Suche und gehört ins `suchprotokoll.csv` (`suchregeln.md`).
- Ergebnisse liegen in `data/replay/<Name>_<Zeit>/`: `bericht.md`, `trades.csv`, `orders.csv`, `konto.csv`, `verstoesse.csv` und je Lauf `ablauf.log`, im ETF-Modus dazu `umschichtungen.csv` und `tage.csv`. Nichts davon kommt ins Repo. Störungsläufe speichern Zwischenstände, ein abgebrochener Lauf ist also nicht umsonst. Platz: rund 0,3 MB je Störungslauf.
- Kurse: Kerzen-Archiv (`betrieb.md`), nur lesend. Es liegt auf Olivers PC, anderer Ort über die Umgebungsvariable `KERZEN_DB`. Ohne Archiv läuft nur der Test.
- Der Replay rechnet mit niedriger Priorität und einem Drittel der Kerne (höchstens 10 Prozesse), mehr oder weniger mit `--prozesse`. Auf dem Mac mit dem Live-Bot klein halten.
- **Schreibsperre:** Der Bot kann im Replay nicht in seinen eigenen Ordner schreiben, keine `.env` lesen und kein anderes Programm starten. Versucht er es, bricht der Lauf ab und nennt den Pfad. Sie fängt Versehen ab, keinen bösen Code: `ctypes` und die SQLite-Befehle `ATTACH` und `VACUUM INTO` sieht sie nicht. `--app` deshalb auf eine Kopie oder einen eigenen Checkout zeigen lassen, nicht auf den Ordner des Live-Bots.
- Änderungszeiten von Dateien (`st_mtime`) kommen weiter von der echten Uhr. Der Bot liest sie nur bei `eigene_bestaende.json`. Die gibt es nur in Störungsläufen im ETF-Modus, dort setzt der Replay die Zeit selbst.
- Jeder Bericht nennt Python, numpy, pandas und das Betriebssystem. Warnt er vor dem numpy-Fehler 28681: siehe `fallen.md`.

## Swing-Modus: Ergebnis 2017 bis 2026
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

## Swing-Modus: warum schlechter als der Tages-Backtest?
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
| Antwortet das nachgebaute Trading 212 wie das echte? | Antworten des Übungskontos vom 2026-12-27 daneben gelegt, dazu die am echten Konto gemessene Order-Historie (2026-12-28, `architektur.md`) | Status, Felder, Vorzeichen und Zeitformate gleich |
| Stimmen die Kosten? | Rutscher beim Verkauf: echtes Journal (23 Verkäufe) gegen Replay | im Mittel 0,059 % gegen 0,054 % |
| Stimmen die Handelszeiten? | Börsenzeiten der API vom 2026-12-07 bis 2026-12-24 | gleich, auch der halbe Tag am 24.12. |
| Findet der Prüfer Fehler? | `tests/test_replay.py` baut absichtlich Fehler ein | er meldet sie |
| ETF-Modus: Kommt zweimal dasselbe heraus? | Zehn Jahre mit 100 % Einsatz zweimal gerechnet | Ja, Orders und Konto sind gleich (`474ae048a2902a35`, bei 50 % `fad9bb704d7cfec4`), auf allen fünf Bot-Ständen von `56b61d7` bis `8230a9c` |
| ETF-Modus: Weiß der Bot etwas aus der Zukunft? | wie oben, zwei Proben | Nein. Die 13 Orders vor dem Stichtag 2023-03-15 bleiben gleich, ob die Kurse dort enden oder danach anders weiterlaufen |
| ETF-Modus: Stimmt die Rechnung, gegen die verglichen wird? | Mit den Kursen des Replays die Prüfpunkte aus `taktik-suche-1.md` nachgerechnet | Ja, 2021 bis 2026-12-23: 1,179 % im Monat, −12,40 %. 2013 bis 2020: 1,08 %, −15,60 % |
| ETF-Modus: Stimmt der Tagesverlauf bis 9:15 Uhr? | 42 Tage mit echten 5-Minuten-Kerzen gegen erzeugte Verläufe derselben Tage | Der ETF bewegt sich in den ersten 15 Minuten im Mittel um 0,07 %, erzeugt um 0,12 %. Eine Richtung hat beides nicht. Die Spalte „9:15 Uhr“ ist also eher zu groß als zu klein |
| ETF-Modus: Findet der Prüfer Fehler? | `tests/test_replay_etf.py` baut für jede der 24 Regeln einen Fehler in den Bot ein | er meldet jeden. Echte Fehler hat er auch gefunden, siehe „ETF-Modus: Störungsläufe“ |

**Grenzen:**
- Die Aktienliste ist die von heute (Survivorship-Bias), das Ergebnis also eher zu gut.
- Quartalszahlen fehlen im Archiv. Der Filter „kein Kauf vor Zahlen“ ist deshalb wirkungslos, im Tages-Backtest ebenso.
- Vor 2024-12 gibt es nur Tageskerzen. Der Verlauf innerhalb des Tages ist erzeugt.
- Feine Kerzen zählen nur, wenn sie höchstens 1 % außerhalb der Tageskerze liegen. 43 Titel-Tage fallen durch (noch nicht eingerechneter Aktiensplit oder Fehlspitze bei Yahoo) und werden erzeugt.
- Das Volumen der laufenden Kerze ist aus dem fertigen Tag abgeleitet, also ein kleiner Blick in die Zukunft. Der Swing-Modus nutzt kein Volumen. Wer den alten Intraday-Modus im Replay rechnen will, muss das vorher ändern.
- Ein Limit genau auf dem Tagestief oder Tageshoch gilt als voll ausgeführt. In echt stünde man dort in der Schlange. Beim Bot kaum von Belang, seine Limits liegen über dem Kurs.
- Erzeugte Verläufe springen zwischen zwei 5-Minuten-Kerzen um höchstens rund 0,01 bis 0,03 %. Nicht geändert, weil sonst die Startwerte in der Fehlerliste nichts mehr nachstellen.
- EUR/USD kommt aus Tageskerzen, im einzelnen Moment 0,2 bis 0,3 % ungenau, aber nicht in eine Richtung.
- Nicht geprüft: der Yahoo-Abruf selbst (`market_data.py`), das Dashboard, andere Märkte als US und Xetra, der alte Intraday-Modus.
- Das nachgebaute Trading 212 folgt den am Übungskonto gemessenen Antworten und der API-Doku (`architektur.md`). Wie schnell und zu welchem Kurs Orders ausgeführt werden, ist noch nicht gemessen, und die Ablehnung `price-too-far` ist nicht nachgebaut. Der erste echte Trade bleibt der erste echte Test.
- **Order-Historie:** Felder und Vorzeichen sind so nachgebaut, wie sie am echten Konto gemessen sind (2026-12-28, `architektur.md`): eine Zeile je Order, Verkäufe mit Minus. Eine Order in mehreren Teilen war dort nicht dabei. Die Störung `historie_je_teil` spielt durch, was der Bot tut, falls Trading 212 dafür mehrere Zeilen zeigt.
- **ETF-Modus:** Die Spanne ist fest 0,10 %, also 0,05 % je Richtung wie in der Rechnung. Wie groß sie um 9:15 Uhr wirklich ist, ist nicht gemessen. Steuern rechnet weder der Replay noch die Rechnung.
- **ETF-Modus, Tageskerze von gestern:** Der Replay liefert sie immer pünktlich, außer an den sieben Tagen ohne Kerze und in der Störung `yahoo_unsinn`. In echt kommt sie manchmal Tage später (E7).
- **ETF-Modus, nicht durchgespielt:** Umschalten zwischen Swing und ETF, solange noch eine Position offen ist, und eine kaputte `journal.db`.
- **ETF-Modus, seltene Kombinationen:** Mehrere Störungen auf einmal hat hier nur die Art `gemischt` (340 von 1.500 Läufen). Dafür gibt es den Zufallstest `tests/nachbau_etf.py` im Bot-Branch. Er fand am 2026-12-29 elf seltene Fehler, die hier nicht aufgefallen sind, die meisten rund um den Kill-Switch (`fallen.md`, alle behoben). Vor echtem Geld beide laufen lassen.

## Offen
1. **Nachtlauf mit Störungen auf dem gehärteten Bot.** Gerechnet sind 380 Läufe je Stand (20 je Störungsart, Starttage 2017 bis 2026), zuletzt am 2026-12-29. Seltene Fehler finden erst mehrere Tausend:
   `python -m sim.replay stoerung --von 2004-06-01 --laeufe 7600 --prozesse 5 --app "<Ordner>" --name nacht`
   Das sind 400 Läufe je Störungsart, mit 5 Prozessen rund 6 Stunden. Ohne `--bruchteile`, damit die Antworten wie in der echten API aussehen.
2. **ETF-Modus.** Am Übungskonto messen: Spanne um 9:15 Uhr, eine Order in mehreren Teilen, wie schnell Depot und Historie eine Ausführung zeigen (davon hängt ab, wie wichtig E8 ist). Danach die zehn Jahre mit der echten Spanne neu rechnen (`--spanne`). Nach jeder Änderung am ETF-Code die 600 Störungsläufe wiederholen. Vor echtem Geld E8 beheben, vor dem Übungslauf am besten auch E7.
3. **Ausgeführte Orders** am Übungskonto messen und mit dem nachgebauten Trading 212 vergleichen: Kurs, Dauer, wann der Bestand sie zeigt. Die Felder der Order-Historie sind verglichen, offen ist dort nur eine Order in mehreren Teilen.

## Swing-Modus: Fehlerliste des Bots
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
| 17 | **Freigabe wirkt nicht.** `"halted": false` in `equity_guard.json` soll den Kill-Switch freigeben, steht so im Code. Das alte Hoch bleibt aber stehen, der Bot sperrt sich sofort wieder. Nur Löschen der Datei hilft | `app/bot_engine.py:348`, `357-360` | `kill_switch` 316 (nur im Ablauf zu sehen, der Prüfer zählt es nicht mehr) | offen | kein Fehler mehr: Anleitung und Meldung verlangen das Löschen |
| 18 | **Falscher Verkaufskurs im Journal.** Löst der Stop beim Broker aus, bucht der Bot den Stop-Preis statt des echten Kurses. Bei Kurslücken ist der Verlust in Wahrheit größer (im Beispiel −20,66 € statt −7,83 €), in zehn Jahren 6- bis 7-mal, im Schnitt 2,70 € | `app/bot_engine.py:837-849` | `kursluecke` 49 | offen | behoben |
| 19 | **Dollar als Euro gebucht.** Nach einem Neustart fehlt der Wechselkurs, das Journal rechnet mit 1,0. Der Notfall-Knopf rechnet immer mit 1,0 | `app/bot_engine.py:1163-1164`, `870-871` | `stop_im_aus` 314, `not_aus` 282 | offen | behoben |
| 20 | **Feiertage und halbe Handelstage unbekannt.** Am 24.12. schließt die New Yorker Börse um 19 Uhr deutscher Zeit, der Bot kauft auch noch kurz davor. An Feiertagen verkauft er in die geschlossene Börse und bucht den Kurs vom Vortag, verkauft wird erst am nächsten Handelstag (zwei- bis viermal in zehn Jahren). Die echten Zeiten nennt die API unter `/equity/metadata/exchanges` | `app/bot_engine.py:916-928` | `aktiensplit` 33 (halber Tag), `python -m sim.replay lauf --bruchteile --von 2026-06-10 --bis 2026-07-07` (Feiertag 3.7.) | offen | behoben mit PR #26 |

**Niedrig**

| Nr | Fehler | Stelle | Nachstellen | PR #8 | Härtung |
|---|---|---|---|---|---|
| 21 | **Währung fehlt im Gewinn.** Das Journal rechnet Kauf und Verkauf mit demselben Wechselkurs. Die Bewegung EUR/USD während der Haltezeit fehlt in fast jedem Trade, im Schnitt 1 € nach oben oder unten | `app/journal.py:135-137` | jeder Lauf | offen | offen |
| 22 | **Ersatz-Verkaufskurs mischt Währungen.** Der Weg über den Kontostand vergleicht Euro mit Dollar und greift nur, wenn beide fast gleich viel wert sind. Nur gelesen, nicht nachgestellt | `app/bot_engine.py:748-753` | – | offen | behoben mit PR #26 |
| 23 | **Leere Konto-Antwort am Tagesbeginn.** Meldet Trading 212 als ersten Wert des Tages 0 €, ist das Tageslimit für diesen Tag aus. Nur gelesen, nicht nachgestellt | `app/bot_engine.py:235`, `app/risk_manager.py:48-60` | – | offen | behoben |

## Swing-Modus: Störungsläufe, main gegen PR #30 (2026-12-29)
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
- **Der Prüfstand selbst hatte zwei Fehler** (behoben, geprüft in `tests/test_replay.py`): Nach einem Absturz drückte er auf „Start“ und hob damit eine Pause auf. Und nach einem Aktiensplit galt jeder neue Stop als gesunken. Mit dem alten Prüfstand hatte PR #30 deshalb 35 statt 7 Läufe mit Verstoß.
- **Was ein Mensch nebenbei in der App tut,** prüft der Replay nur grob (`hand_verkauf`). Genauer tun das die Zufallstests aus PR #30 (`tests/nachbau_swing.py`, `tests/nachbau_etf.py`).
- **Ein kleiner neuer Fehler in PR #30:** Verkauft ein Mensch einen Teil der Position, zählt die Sperre von drei Tagen bis zum nächsten Kauf ab diesem Verkauf statt ab dem letzten. Nachstellen: `gemischt` 132, ohne `--bruchteile`. `get_last_exit_time` in `app/journal.py` nimmt den Eintrag mit der höchsten Nummer statt den mit dem spätesten Verkauf.
- **Gewinn im Journal:** Nach einem Teilverkauf von Hand stehen mehrere Einträge zum selben Kauf im Journal. Der Prüfer vergleicht sie zusammen mit dem Konto, jeden mit dem Wechselkurs seines Verkaufs. In 120 dieser Läufe mit PR #30 (`pause`, `neustart`, `aktiensplit`, `hand_verkauf`, `kill_switch`, `gemischt`) fehlt im Gewinn nur noch die Bewegung EUR/USD (Fehler 21).
- **Kein Verstoß:** Setzt ein Mensch in `equity_guard.json` nur `halted` auf false, sperrt sich der Bot wieder. Seine Meldung verlangt, die Datei zu löschen.

## Swing-Modus: ältere Messung mit main, PR #8 und Bot-Härtung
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
- **Der ETF-Zweig im Swing-Modus** (Stand `3f21689`): In 189 gleichen Störungsläufen sendet er genau dieselben Orders wie der gehärtete Bot.

## ETF-Modus: echter Bot gegen Rechnung
Geprüft ist der Bot-Stand `8230a9c` (Branch `oliver/restfehler`, steckt in PR #30) mit der Taktik „H1 mit Schwankungs-Bremse“ (Kandidat A, `taktik-suche-1.md`). Die Rechnung ist `sim/zielgewichte.py` mit dem Konto aus `sim/etf_papier.py`. Beide bekommen dieselben Kurse und zahlen 0,05 % je Richtung. Start 1.000 €, 2017-01-01 bis 2026-12-24, Kill-Switch aus, weil die Rechnung keinen hat.

**Ja, der echte Bot bringt dasselbe wie die Rechnung.** Beide schichten an denselben 270 Tagen um, kein Tag fehlt und keiner kommt dazu.

| | Rechnung, 100 % | Bot, 100 % | Rechnung, 50 % | Bot, 50 % |
|---|---|---|---|---|
| Rendite | +278,7 % | **+275,8 %** | +101,9 % | **+101,4 %** |
| im Monat | 1,119 % | **1,113 %** | 0,589 % | **0,587 %** |
| größter Rücksetzer | −15,6 % | −15,8 % | −8,1 % | −8,2 % |
| Umschichtungen | 270 | 270 | 270 | 270 |

Rendite je Jahr. Abweichung und Gründe in Prozentpunkten, Minus heißt: Der Bot steht schlechter da. Die Spalten mit den Gründen gelten für 100 % Einsatz. Bei 50 % sind sie etwa halb so groß, die Reserve kostet dort nichts.

| Jahr | Rechnung 100 % | Bot 100 % | Abweichung | 9:15 Uhr statt Eröffnung | US-Börse außer der Reihe zu | 1 % Bargeld-Reserve | Rest | Rechnung 50 % | Bot 50 % | Abweichung |
|---|---|---|---|---|---|---|---|---|---|---|
| 2017 | 13,84 % | 13,72 % | **−0,12** | −0,05 | 0 | −0,08 | +0,01 | 6,86 % | 6,85 % | **−0,02** |
| 2018 | 7,42 % | 7,38 % | **−0,04** | −0,01 | 0 | −0,03 | 0 | 3,94 % | 3,93 % | **−0,01** |
| 2019 | 14,75 % | 14,58 % | **−0,17** | −0,16 | 0 | −0,01 | 0 | 7,41 % | 7,33 % | **−0,08** |
| 2020 | 15,89 % | 15,57 % | **−0,33** | −0,30 | 0 | −0,03 | 0 | 8,09 % | 7,95 % | **−0,15** |
| 2021 | 26,67 % | 26,34 % | **−0,33** | −0,30 | 0 | −0,03 | 0 | 13,53 % | 13,43 % | **−0,11** |
| 2022 | −9,62 % | −9,68 % | **−0,05** | −0,05 | 0 | 0 | 0 | −4,67 % | −4,69 % | **−0,02** |
| 2023 | 35,57 % | 35,61 % | **+0,04** | +0,05 | 0 | −0,02 | +0,01 | 16,84 % | 16,88 % | **+0,04** |
| 2024 | 28,51 % | 28,45 % | **−0,07** | −0,02 | 0 | −0,05 | 0 | 13,98 % | 13,97 % | **−0,01** |
| 2025 | 7,85 % | 7,91 % | **+0,05** | −0,08 | +0,15 | −0,01 | 0 | 4,44 % | 4,47 % | **+0,02** |
| 2026 | 8,26 % | 8,35 % | **+0,09** | +0,07 | 0 | +0,02 | 0 | 4,01 % | 4,04 % | **+0,03** |

**Die Gründe** (die Rechnung wird in Stufen an den Bot angeglichen, jede Stufe erklärt ein Stück):
- **9:15 Uhr statt Eröffnung, das ist fast alles und fast nur Zufall.** Die Rechnung handelt um 9:00 Uhr, der Bot 15 Minuten später. Mit 20 neu gewürfelten Tagesverläufen kommen im Mittel 1,118 % im Monat heraus (1,110 bis 1,130), zur Eröffnung 1,119 %. Später zu handeln kostet also im Schnitt nichts. In einem einzelnen Jahr macht es üblicherweise ±0,1 bis ±0,4 Punkte aus, in beide Richtungen. Am weitesten daneben liegt 2021: −0,30, neu gewürfelt sind es im Mittel −0,02 (±0,12).
- **US-Börse außer der Reihe zu** (Staatstrauer am 2018-12-05 und 2025-01-09): Der Bot wartet auf einen Schlusskurs, den es nie geben wird. Am nächsten Tag handelt er nicht und meldet das, danach handelt er vier Wochen lang erst ab 12 Uhr. 2018 änderte das nichts, 2025 half es zufällig.
- **1 % Reserve:** Bei 100 % Einsatz bleibt immer etwas Bargeld liegen. Das kostet höchstens 0,08 Punkte im Jahr, bei 50 % nichts.
- **Rest:** höchstens 0,01 Punkte (Rundung der Stückzahl, Sekunden zwischen Rechnen und Ausführen).

**Was der Lauf sonst zeigt**
- **Not-Aus (10 % unter dem Hoch):** Mit 50 % Einsatz löst er in zehn Jahren nie aus. Mit 100 % löst er schon am 2017-08-29 aus. Der Bot verkauft danach weiter nach Plan, kauft aber nicht mehr und hält ab 2018-10-12 keinen ETF. Gibt ihn niemand frei, bleiben +13,6 % statt +275,8 %. Er erinnert jeden Tag daran. Löscht ein Mensch die Datei jedes Mal nach 7 Tagen, löst er in zehn Jahren neunmal aus, und es sind +271,6 % (1,10 % im Monat).
- **Tageslimit (3 %):** Es griff bei 100 % Einsatz an 28 Tagen, bei 50 % an einem. Einen Kauf hat es nie verhindert.
- **Journal:** Der Gewinn im Journal stimmt mit dem Konto auf den Cent überein (2.757,86 € bei 100 %, 1.013,75 € bei 50 %).
- **Kurs abgelehnt:** An drei Tagen nahm der Bot den Kurs von Yahoo nicht an: am 2025-04-07 und 2025-04-10 nach einem echten Sprung über 7 %, am 2026-12-21, weil der Schluss vom Vortag fehlt. Zu kaufen gab es an keinem davon etwas, die Orders sind deshalb dieselben wie auf den Ständen davor (E7).
- **Tage ohne Kurse:** Am 2026-12-18 fehlt die Kerze von SXRV.DE im Archiv. Die vom 2026-12-21 kam erst nach dem 2026-12-27 nach. Dazu kommen sechs alte Feiertage (Pfingstmontag oder 3. Oktober: 2017-06-05, 2018-10-03, 2019-06-10, 2019-10-03, 2020-06-01, 2021-05-24). Der Bot hält sie für Handelstage, denn sein Kalender kennt nur die Regeln von heute. An allen sieben Tagen schläft er im Replay, und auch die Rechnung handelt nicht.

## ETF-Modus: Störungsläufe
Jeder Lauf beginnt kurz vor einer Umschichtung und dauert rund zwölf Handelstage, mal mit 50, mal mit 100 % Einsatz. Die Störungen liegen meist um 9:15 Uhr oder direkt an einer Order. Auch hier sagen die Zahlen, **was** schiefgehen kann, nicht, wie oft es im Alltag passiert. Einmal am Tag sieht ein Mensch nach und tut nach 0,4 bis 3 Tagen, was in der Meldung steht.

**Ergebnis für den Bot-Stand `8230a9c`:** 1.200 Läufe, je Art 40. Die Startwerte ab 1000 sind beim Bauen nie benutzt worden. Jeder Lauf mit schwerem Verstoß ist im Ablauf nachgelesen. „Ohne Meldung“ heißt: In den 15 Minuten davor und danach hat der Bot nichts dazu gesagt.

| Störungsart | Startwerte 0 bis 599 | davon ohne Meldung | frische, 1000 bis 1599 | davon ohne Meldung | Ursache |
|---|---|---|---|---|---|
| `datei_kaputt`: Stromausfall beim Schreiben, eine Merk-Datei ist danach leer oder abgeschnitten | 5 von 20 | 0 | 4 von 20 | 0 | E6, so gewollt |
| `kurs_falsch`: Yahoo zeigt für den ETF heute einen Kurs, der 2 bis 20 % daneben liegt | 3 von 20 | 3 | 5 von 20 | 4 | Rest von E1 |
| `gemischt`: Vier Arten gleichzeitig | 0 von 20 | 0 | 1 von 20 | 1 | E8 |
| die 27 anderen Arten | 0 von 540 | 0 | 0 von 540 | 0 | |
| **zusammen** | **8 von 600** | **3** | **10 von 600** | **5** | |

- **Vier Störungen auf einmal** (`gemischt`): Weil dort E8 auffiel, kamen 300 Läufe dazu (Startwerte 2000 bis 2299). 8 mit schwerem Verstoß, einer davon ohne Meldung in den 15 Minuten, dort hatte der Bot am Abend davor gefragt. Fünf kommen von E8, einer von E9. Zwei sind so gewollt, der Bot sagte sofort Bescheid: Er konnte das Journal nicht beschreiben (2185), und ein Mensch handelte im selben ETF mit eigenen Stücken (2102).
- **Welche Regeln:** Fast immer war der Anteil nach der Order falsch, oder Journal und Depot waren ungleich. Je einmal in 1.500 Läufen: zweiter Kauf am selben Tag, Stücke eines Menschen verkauft, Kauf neben Stücken, die niemand erklärt hat, falscher Gewinn im Journal. **Nie vorgekommen:** Kauf trotz Sperre, Not-Aus, Pause oder Tageslimit, Kauf auf altem Nasdaq-Schluss, mehr Geld im ETF als erlaubt, Handel nach dem Notfall-Knopf.
- **Ältere Stände** (Startwerte ab 0): `2871bad` (2026-12-27) 70 von 290 Läufen, 61 ohne Meldung. `56b61d7` (2026-12-28) 6 von 580, 1 ohne Meldung, noch ohne die Art `kurs_falsch`. `10dda35` (2026-12-28 abends) 23 von 600, 17 ohne Meldung, davon 18 durch `kurs_falsch`. `1340095` (2026-12-29) 9 von 600, 3 ohne Meldung. `f134687` (2026-12-29, 16 Uhr) 20 von 1.200, 8 ohne Meldung.
- **Geht die Uhr des Rechners rund zwei Minuten falsch,** handelt der Bot gar nicht und meldet es (13 von 40 Läufen `uhr_falsch`). Das ist kein Verstoß, kostet aber jeden Tag, bis jemand die Uhr stellt.

**Offen.** Nachstellen, wenn nichts anderes dasteht: `python -m sim.replay stoerung --etf --app <Ordner> --laeufe 1 --zeige --art <Art> --startwert <Nr>`

| Nr | Fehler | Nachstellen | Vorschlag |
|---|---|---|---|
| **E8** | **Der Bot sendet eine Order noch einmal, obwohl sie ausgeführt ist** (auf allen geprüften Ständen). Zeigt Trading 212 die Ausführung länger als 10 Minuten nirgends, hält er sie für nie angekommen. Das passiert, wenn das Programm genau beim Senden endet, wenn auf einen Verkauf die Antwort fehlt, oder wenn die Order erst nach einer Nacht oder einem Wochenende ausgeführt wird. Folgen: zweiter Kauf am selben Tag (66,8 statt 42,4 % im ETF), doppelter Verkauf (2,5 statt 16,7 %), einmal traf es Stücke eines Menschen. Oder er erkennt seine Order nicht wieder und fragt nach. Die Störung `spaet_sichtbar` verzögert rund jede vierte Order so lange. Wie lange Trading 212 in echt braucht, ist nicht gemessen | `gemischt` 1289 (Kauf), 2124 und 2221 (Verkauf), 2191 (Stücke eines Menschen), 2141 und 2233 (nur Nachfrage) | **Vor echtem Geld beheben.** Immer erst am nächsten Handelstag entscheiden, gerechnet ab dem letzten Lebenszeichen der Order statt ab dem Senden (`_noch_abwarten` in `app/etf_modus.py`). Oder vorher prüfen, ob sich das freie Bargeld um den Betrag geändert hat, den Stand davor merkt er sich schon. Der erste Weg ist in einer Kopie ausprobiert: Alle sechs Fälle und dieselben 300 Läufe `gemischt` laufen dann ohne E8, neue Verstöße gibt es nicht. Der Preis: Kam eine Order wirklich nie an, holt der Bot sie erst am nächsten Handelstag nach (15 der 300 Läufe) |
| **E7** | **Ohne die Tageskerze von gestern kein Kauf aus dem Stand.** Hält der Bot keinen ETF, verlangt er seit `36db245` den Schluss vom letzten Handelstag. Yahoo liefert ihn nicht immer rechtzeitig: Am 2026-12-29 um 9:03 Uhr fehlte der vom 2026-12-28, der vom 2026-12-21 kam erst Tage später, der vom 2026-12-18 fehlt bis heute. Der Bot kauft dann an dem Tag nicht und meldet es. Das ist sicher und kostet auf Dauer wenig (in zehn Jahren 20 solche Käufe, alle einen Tag später wären 0,6 Punkte weniger), kann aber den Start des Übungslaufs aufhalten. Den Kurs verlangt er auch bei Ziel 0 ohne Bestand und meldet dann „heute nicht gehandelt“, obwohl nichts zu tun war | Falscher Alarm am 2026-12-21, 5 Sekunden: `python -m sim.replay lauf --etf --app <Ordner> --von 2026-12-14 --bis 2026-12-23`. Kauf einen Tag später: `kurs_falsch` 2 | Bei Ziel 0 ohne Bestand nicht nach dem Kurs fragen. Fehlt die Tageskerze, die letzte 5-Minuten-Kerze vom Vortag nehmen, die gab es an allen drei Tagen (`_kurs` in `app/etf_modus.py`) |
| **E1** | **Falscher Kurs beim ersten Kauf.** Hält der Bot keinen ETF, nennt ihm nur Yahoo den Kurs, und daraus folgt die Stückzahl. Kurse, die mehr als 7 % vom letzten Schluss weg sind, lehnt er ab. Darunter merkt er es nicht: 85,0 statt 79,9 % im ETF. Erst die nächste Umschichtung gleicht es aus | `kurs_falsch` 98, 278, 368 | Nach dem ersten Kauf den Kurs von Trading 212 mit dem von Yahoo vergleichen und melden, wenn sie mehr als 2 % auseinanderliegen |
| **E9** | **Kaufsperre löst sich zu früh.** Ein Mensch hat eigene Stücke bestätigt und kauft später neue dazu. Der Bot sperrt richtig. Kommt das Depot danach ein einziges Mal leer an, hebt er die Sperre auf und kauft, zwar die richtige Menge, aber neben Stücken, die niemand erklärt hat. Der Schutz „erst nach fünf Durchläufen“ gilt nicht, sobald der ETF in `eigene_bestaende.json` steht | `gemischt` 2084 | Klein. Nur dann sofort lösen, wenn die Datei nach Beginn der Sperre gespeichert wurde (`_bestand_pruefen` in `app/bot_engine.py`). In derselben Kopie ausprobiert: Der Verstoß ist weg |
| **E6** | **`etf_modus.json` wird genau an einer Order zerstört.** Der Bot weiß dann nichts mehr von ihr, sperrt Käufe und fragt sofort nach. Bis ein Mensch nachsieht, rechnet er nur mit den Stücken aus dem Journal. Vergessene Verkäufe findet er seit `8230a9c` nach einem Neustart selbst wieder | `datei_kaputt` 84, 174, 264, 294, 534, 1194, 1254, 1344, 1554 | So gewollt. Praktisch ausgeschlossen, weil er die Datei erst fertig schreibt und dann austauscht |

**Behoben,** die genannten Startwerte sind auf `8230a9c` ohne Verstoß:

| Nr | Fehler | gefunden in | Startwerte |
|---|---|---|---|
| E2 | Depot einmal leer gemeldet, und der Bot trug Stücke aus, die noch da waren. Beim Notfall-Knopf sagte er „Geschlossen“, obwohl sie noch lagen | `56b61d7` | `depot_leer` 76, 140, `not_aus` 91, 95, 101 |
| E3 | Order in mehreren Teilen: Zeigt die Historie je Teil eine Zeile, buchte der Bot einen Verkauf von Hand doppelt oder vom Kauf nur den letzten Teil. Ob Trading 212 mehrere Zeilen zeigt, ist nicht gemessen | `56b61d7` | `historie_je_teil` 13, 28, 230, 433, 520 |
| E4 | Notfall-Knopf „alles verkaufen“, während der Kauf noch nirgends zu sehen war: Der Bot verkaufte die Stücke als fremde und trug den Kauf nach dem Neustart trotzdem ein | `56b61d7` | `not_aus` 21 |
| E5 | Verkauf von Hand gleich nach einem Kauf, den der Bot erst später buchte: Er fand den Verkauf nicht, sperrte Käufe und fragte unnötig nach | `1340095` | `historie_je_teil` 230, `gemischt` 2962, 3192, 3231, 3383 |

## Aufbau
| Datei | Aufgabe |
|---|---|
| `uhr.py` | Künstliche Zeit für alle Module in `app/`. Warten stellt die Uhr vor |
| `kurse.py` | Kurse aus dem Archiv, nur bis zum künstlichen Jetzt. Tagesverlauf aus echten 5-Minuten-Kerzen (ab 2026-10-21), echten Stundenkerzen (ab 2024-12) oder erzeugt. Kalender für New York und Xetra |
| `broker.py` | Nachgebautes Trading 212: Konto, Orders, Gebühr, Spanne, Kurslücken, HTTP-Schnittstelle mit Rate-Limits. Titel in Dollar und in Euro |
| `umgebung.py` | Lädt den Bot aus einem Ordner, sperrt Netz, Schlüssel und das Schreiben in diesen Ordner |
| `lauf.py` | Treibt die echte Schleife `_run_loop`, mehrere Läufe parallel |
| `pruefer.py`, `pruefer_etf.py` | 27 Regeln für Swing, 24 für den ETF-Modus. Zu jedem Verstoß Zeit, Titel und Ablauf |
| `stoerungen.py`, `stoerungen_etf.py` | 19 Arten von Störungen für Swing, 30 für den ETF-Modus, mit Startwert wiederholbar |
| `bericht.py`, `bericht_etf.py` | Berichte und Kennzahlen |
| `vergleich.py`, `vergleich_etf.py`, `zukunft.py`, `eichung.py` | Gegenproben |
