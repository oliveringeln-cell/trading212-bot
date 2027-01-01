# Replay: der echte Bot auf alten Kursen

Stand: 2027-01-01 · Auftrag Oliver · Code `sim/replay/`, Tests `tests/test_replay.py` und `tests/test_replay_etf.py` (ETF-Modus) · Nur Simulation: kein Konto, keine Schlüssel, kein Netz.

## Kurz
- **Was es ist:** Der unveränderte Bot-Code aus `app/` läuft über alte Kurse. Ersetzt sind nur Uhr, Trading 212, Kursabruf und Meldungen. Ein Prüfer kontrolliert nach jedem Durchlauf, ob der Bot seine Regeln einhält. Das geht für den ETF-Modus und den Swing-Modus.

**ETF-Modus.** Geprüft sind zwei Bot-Stände. **Heute** ist `61d7541` (derselbe Bot-Code wie auf `main`), er handelt seit dem 2026-12-30 im Übungskonto auf dem Server. Der **Kandidat** `12eb7fc` soll ihn dort ablösen: derselbe Bot mit den PRs #54, #58 und #61, ein Zweig auf Olivers PC.
- **Bringt der Bot dasselbe wie die Rechnung? Ja.** In zehn Jahren 1,113 statt 1,119 % im Monat bei vollem Einsatz, 0,587 statt 0,589 % bei halbem. Beide handeln an denselben 270 Tagen, die Abweichung liegt in jedem Jahr unter 0,4 Punkten. Der Kandidat sendet dieselben 270 Orders, jede zwei Sekunden später, weil er vorher noch die US-Notenbank fragt. Am Ergebnis ändert das nichts.
- **Not-Aus:** Mit 50 % Einsatz löst er in zehn Jahren nie aus, mit 100 % neunmal. Gibt ihn dort niemand frei, kauft der Bot ab August 2017 nichts mehr: +13,6 % statt +275,8 %. Gibt ihn ein Mensch jedes Mal nach 7 Tagen frei, sind es +271,6 %.
- **Hält er seine Regeln ein?** Ohne Störungen ja, in zehn Jahren kein Verstoß. Mit Störungen verletzt der Kandidat in **60 von 1.500** kurzen Läufen eine wichtige Regel und meldet es in diesen Läufen jedes Mal selbst. Beim heutigen Stand sind es 83, drei davon ohne Meldung. In 900 weiteren Läufen mit frischen Startwerten (600 vom Autor, 300 aus der Prüfung) waren es beim Kandidaten 31, **zwei davon ohne Meldung** (`datei_kaputt` 6264, siehe E16, und `gemischt` 6389). Früher standen hier 21: Der Prüfer ist seit dem 2027-01-01 strenger und zählt auch jeden verpassten Verkauf. Das sind 38 der 60 Läufe, meist kam der Verkauf einen Tag zu spät (E10 bis E12).
- **Die zweite Kursquelle hilft** (PR #61, nur im Kandidaten). Ist Yahoos letzter Nasdaq-Schluss falsch, rechnet der heutige Stand in 39 von 40 Läufen mit einem falschen Ziel und **merkt es nie**. Der Kandidat rechnet in keinem einzigen falsch. Fehlt bei Yahoo ein Schluss, nimmt er den der US-Notenbank (E13). Umgekehrt glaubt er ihr immer: Ist ihr Kurs falsch, stimmt sein Ziel in 27 von 40 Läufen nicht. Das meldet er jedes Mal (E14).
- **Wann er schweigt:** Weicht der Kurs von Yahoo um weniger als 2 % ab, meldet der Bot es mit Absicht nicht. So ein Lauf mit 1,9 Punkten Abweichung kam in der Prüfung von PR #64 heraus (`kurs_falsch` 2548: 92,1 statt 94,0 % im ETF).
- **Behoben mit PR #35:** Der Bot sendete eine Order noch einmal, wenn Trading 212 ihre Ausführung länger als 10 Minuten nicht zeigte (E8). Ohne die Tageskerze von gestern kaufte er nicht (E7). Eine Kaufsperre löste sich zu früh (E9). Einen falschen Kurs beim ersten Kauf kann er nicht verhindern, er meldet ihn jetzt aber (E1).
- **Empfehlung (nicht entschieden):** Für das Übungskonto ist der Kandidat gut genug und besser als der heutige Stand. Vor echtem Geld: 1. Im Übungskonto messen, wie groß die Spanne um 9:15 Uhr ist und wie eine Order in mehreren Teilen aussieht. 2. Nach jeder Änderung am ETF-Code die Störungsläufe wiederholen (600 Läufe 35 Minuten, alle 1.500 rund 100). 3. Mit 50 % Einsatz anfangen: Mit 100 % muss fast jedes Jahr jemand den Not-Aus freigeben. 4. Entscheiden, ob E10, E11, E14, E15 und E16 behoben werden (unten). Das entscheidet Dilara.

**Swing-Modus:**
- **Was gelaufen ist:** zehn Läufe über je zehn Jahre (2017 bis 2026-12-24) und je 380 kurze Läufe mit Störungen auf dem alten Bot (bis 2026-12-30 auf `main`), mit PR #8, mit der Bot-Härtung und mit PR #30.
- **Taktik:** Der echte Bot verdient damit nichts: im Mittel −1,7 % in zehn Jahren (je nach Tagesverlauf −4,9 bis +2,3 %, PF 0,97). Der Tages-Backtest zeigt für dieselbe Zeit +18 % (PF 1,38). Knapp die Hälfte des Abstands (10 von 24 R) kommt von schlechteren Kursen: Der Backtest kauft genau am Ausbruch, der Bot wartet nach der Eröffnung 30 Minuten und zahlt dann rund 0,5 % mehr. Der Rest sind andere Trades, das ist großteils Zufall.
- **Code ohne Störungen:** In zehn Läufen über je zehn Jahre kein schwerer Regelbruch. Nur das Journal ist zu schön: Es zeigt im Mittel 7 € Gewinn, das Konto hat 17 € verloren.
- **Code mit Störungen** (Netz weg, Neustart, Antwort verloren …), gemessen am 2026-12-29: Der alte Bot verletzt in **135 von 380** Läufen eine wichtige Regel, in 123 davon sagt er nichts. Mit PR #30 (seit 2026-12-30 mit PR #43 auf `main`) sind es **7**, alle bei einem Netzausfall mitten im Kauf, und er meldet jeden selbst. Zahlen je Störungsart unten, die Ursachen stehen in der Fehlerliste.
- **Nachtlauf mit dem gehärteten Bot** (PR #35, 2026-12-30): 6.270 kurze Läufe mit 41.000 Störungen, Starttage ab 2004. In 113 davon war eine wichtige Regel verletzt, fast immer, solange das Netz weg war. **Der Bot hat jeden selbst gemeldet**, neue Fehler kamen nicht heraus.
- **Empfehlung (nicht entschieden):** 1. PR #30 mergen, er enthält alle Behebungen (erledigt 2026-12-30 mit PR #43). 2. Vor jedem Neustart mit neuem Bot-Code Störungsläufe rechnen. 3. Mit der Swing-Taktik kein echtes Geld. Das entscheidet Dilara.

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
| … falsche oder fehlende Schlusskurse bei Yahoo und bei der US-Notenbank | `python -m sim.replay stoerung --etf --app <Ordner> --laeufe 160 --prozesse 3 --art schluss_falsch,notenbank_aus,notenbank_spaet,notenbank_falsch` | 10 min |
| … einen Fehler nachstellen, mit Ablauf | `python -m sim.replay stoerung --etf --app <Ordner> --laeufe 1 --zeige --art <Art> --startwert <Nr>` | 10 s |
| … weiß der Bot etwas aus der Zukunft? | `python -m sim.replay zukunft --etf --app <Ordner> --stichtag 2023-03-15` | 1 min |

- **ETF-Modus:** `--etf` ist dasselbe wie `--setze strategy_mode=etf`. Halber Einsatz (50 %) ist der Standard. Ohne `--app` rechnet er mit dem Bot-Code im selben Ordner. Einen anderen Zweig vorher auspacken: `git archive origin/<Zweig> | tar -x -C <leerer Ordner>`.
- **`--bruchteile`** brauchte der alte Bot: Die echte API nennt keine `minTradeQuantity`, deshalb kaufte er sonst nur ganze Aktien (Fehler 13). Der gehärtete Bot (seit 2026-12-30 auf `main`) braucht den Schalter nicht, und ohne ihn sehen die Antworten aus wie die echten.
- `--app <Ordner>` prüft den Bot-Code aus einem anderen Checkout, z. B. einem Pull Request. `--gegen <Ordner>` vergleicht zwei Störungsläufe. Während ein Lauf rechnet, weder diesen Ordner noch `sim/replay/` ändern.
- `--setze NAME=WERT` ändert eine Einstellung nur für diesen Lauf. Achtung: Varianten der Taktik zu vergleichen ist eine Suche und gehört ins `suchprotokoll.csv` (`suchregeln.md`).
- Ergebnisse liegen in `data/replay/<Name>_<Zeit>/`: `bericht.md`, `trades.csv`, `orders.csv`, `konto.csv`, `verstoesse.csv` und je Lauf `ablauf.log`, im ETF-Modus dazu `umschichtungen.csv` und `tage.csv`. Nichts davon kommt ins Repo. Störungsläufe speichern Zwischenstände, ein abgebrochener Lauf ist also nicht umsonst. Platz: rund 0,3 MB je Störungslauf.
- Kurse: Kerzen-Archiv (`betrieb.md`), nur lesend. Es liegt auf Olivers PC, anderer Ort über die Umgebungsvariable `KERZEN_DB`. Ohne Archiv läuft nur der Test.
- Der Replay rechnet mit niedriger Priorität und einem Drittel der Kerne (höchstens 10 Prozesse), mehr oder weniger mit `--prozesse`. Auf dem Mac mit dem Live-Bot klein halten.
- **Schreibsperre:** Der Bot kann im Replay nicht in seinen eigenen Ordner schreiben, keine `.env` lesen und kein anderes Programm starten. Versucht er es, bricht der Lauf ab und nennt den Pfad. Als `.env` gilt jede Datei, die so beginnt oder endet, auch `uebungskonto.env`. Ins Netz kommt er auch nicht, weder beim Laden noch über `curl_cffi` (Yahoo). Die Sperren fangen Versehen ab, keinen bösen Code: `ctypes` und die SQLite-Befehle `ATTACH` und `VACUUM INTO` sehen sie nicht. `--app` deshalb auf eine Kopie oder einen eigenen Checkout zeigen lassen, nicht auf den Ordner des Live-Bots.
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
| … ohne Kill-Switch, nur ganze Aktien (so kaufte der alte Bot, Fehler 13) | 119 | 30 % | 0,56 | −0,16 | −11,7 % | −14,7 % |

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
| ETF-Modus: Kommt zweimal dasselbe heraus? | Zehn Jahre mit 100 % Einsatz zweimal gerechnet | Ja, Orders und Konto sind gleich (`474ae048a2902a35`, bei 50 % `fad9bb704d7cfec4`), auf allen fünf Bot-Ständen von `56b61d7` bis `8230a9c`. PR #35 (`daf02b2`) braucht vor dem ersten Kauf eine Abfrage weniger und sendet ihn deshalb 0,2 Sekunden früher. Sonst kommen alle 270 Orders zur selben Sekunde, die Mengen weichen höchstens 0,007 % ab. Die neuen Abdrücke sind `52d5e5f5816f3ac2` und `775daf7609716e85`, auch auf den Ständen danach bis `61d7541`. Der Kandidat fragt vorher noch die Notenbank und hat deshalb einen eigenen Abdruck, bei 50 % `7152b7a106189ac5`: dieselben 270 Orders, zwei Sekunden später, Mengen höchstens 0,013 % anders. Das Ergebnis bleibt bei 1,11 und 0,59 % im Monat |
| ETF-Modus: Weiß der Bot etwas aus der Zukunft? | wie oben, zwei Proben | Nein. Die 13 Orders vor dem Stichtag 2023-03-15 bleiben gleich, ob die Kurse dort enden oder danach anders weiterlaufen |
| ETF-Modus: Stimmt die Rechnung, gegen die verglichen wird? | Mit den Kursen des Replays die Prüfpunkte aus `taktik-suche-1.md` nachgerechnet | Ja, 2021 bis 2026-12-23: 1,179 % im Monat, −12,40 %. 2013 bis 2020: 1,08 %, −15,60 % |
| ETF-Modus: Stimmt der Tagesverlauf bis 9:15 Uhr? | 42 Tage mit echten 5-Minuten-Kerzen gegen erzeugte Verläufe derselben Tage | Der ETF bewegt sich in den ersten 15 Minuten im Mittel um 0,07 %, erzeugt um 0,12 %. Eine Richtung hat beides nicht. Die Spalte „9:15 Uhr“ ist also eher zu groß als zu klein |
| ETF-Modus: Findet der Prüfer Fehler? | `tests/test_replay_etf.py` baut für jede der 26 Regeln einen Fehler in den Bot ein. Dazu 21 Bots mit je einem eingebauten Fehler aus der Prüfung von PR #64, zusammen 540 Störungsläufe | Er meldet jeden dieser Fehler, der etwas anrichtete, auch die zehn, die er vorher übersah oder kaum bemerkte. Zwei findet er nicht: Einer (Hoch des Not-Aus beim Neustart vergessen) änderte in seinen 20 Läufen nichts. Der andere schickt keine Meldungen mehr, siehe „Grenzen“. Die Prüfung von PR #71 hat 31 weitere Fehler-Bots gebaut, sieben davon an der zweiten Kursquelle: Er bemerkt alle, die falsch handeln oder falsch buchen, außer zwei Sorten (späte Käufe und kleine Mengenfehler, ebenfalls unter „Grenzen“) |
| ETF-Modus: Schlägt er falsch an? | 817 gesunde Abläufe mit 6.699 Umschichtungen aus der Prüfung von PR #71: täglicher Wechsel des Einsatzes, Notfall-Knopf, Mensch handelt mit, Neustart mitten in der Order, Kurssturz, Einzahlungen, 60 € bis 1 Mio. € | Nur in fünf seltenen Sonderfällen. Drei davon sind behoben, zwei stehen unter „Grenzen“ |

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
- Das nachgebaute Trading 212 folgt den am Übungskonto gemessenen Antworten und der API-Doku (`architektur.md`). Wie schnell und zu welchem Kurs Orders ausgeführt werden, ist erst an einer Order gemessen (2026-12-30: nach 1 Sekunde, zum Briefkurs von Xetra), und die Ablehnung `price-too-far` ist nicht nachgebaut. Der erste echte Trade bleibt der erste echte Test.
- **Order-Historie:** Felder und Vorzeichen sind so nachgebaut, wie sie am echten Konto gemessen sind (2026-12-28, `architektur.md`): eine Zeile je Order, Verkäufe mit Minus. Eine Order in mehreren Teilen war dort nicht dabei. Die Störung `historie_je_teil` spielt durch, was der Bot tut, falls Trading 212 dafür mehrere Zeilen zeigt.
- **ETF-Modus:** Die Spanne ist fest 0,10 %, also 0,05 % je Richtung wie in der Rechnung. Wie groß sie um 9:15 Uhr wirklich ist, ist nicht gemessen. Steuern rechnet weder der Replay noch die Rechnung.
- **ETF-Modus, Tageskerze von gestern:** Der Replay liefert sie immer pünktlich, außer an den sieben Tagen ohne Kerze und in der Störung `yahoo_unsinn`. In echt kommt sie manchmal Tage später. Der Bot nimmt dann den letzten 5-Minuten-Kurs von gestern (seit PR #35).
- **ETF-Modus, nicht durchgespielt:** Umschalten zwischen Swing und ETF, solange noch eine Position offen ist, und eine kaputte `journal.db`.
- **ETF-Modus, was der Prüfer offen lässt:**
  - Ein **Verkauf** gilt nur als verpasst, wenn er schon am Morgen fällig war und der Bot im Handelsfenster mindestens drei Durchläufe lang handeln konnte. Steigt der Anteil erst am Tag über die Schwelle, ist der nächste Morgen dran, so will es die Taktik. Ein verpasster **Kauf** zählt erst nach drei Tagen ohne Meldung. Ein Bot, der jeden Kauf einen Tag zu spät sendet, fällt deshalb nie auf, auch nicht im Fahrplan des Übungslaufs mit täglichem Wechsel (gemessen: 12 statt 20 Orders, kein Alarm). Verlust macht das keinen, es kostet aber Gewinn, wenn der Kurs steigt.
  - **Kleine Mengenfehler bei kleinem Einsatz:** Jede Order darf das Ziel um einen Punkt verfehlen. Bei 10 % Einsatz ist das ein Zehntel der Position. Orders, die 5 oder 10 % zu groß oder zu klein sind, bemerkt er dort nicht, bei 50 und 100 % Einsatz jedes Mal.
  - **Zweimal schlägt er zu Unrecht an:** wenn ein Mensch Stücke des Bots verkauft und binnen zwei Minuten dieselbe Zahl zurückkauft (der Bot sieht das Depot nur jede Minute, für ihn ist nichts passiert), und wenn ein Kauf über Nacht beim Broker hängt und den Verkauf blockiert (die Meldung dazu kommt um 8:50 Uhr, gezählt wird ab 9 Uhr).
  - Das **Journal** vergleicht er mit dem Konto, sobald der Bot nichts mehr hält, und am Ende des Laufs. In 28 von 1.500 Läufen des Kandidaten ging das am Ende nicht, weil noch eine Order oder eine Frage an den Menschen offen war.
  - Welche **Meldung** zu welchem Verstoß passt, steht von Hand in `pruefer_etf.py` (`GEMELDET`). Bekommt eine Meldung im Bot einen anderen Titel, gehört er auch dorthin.
  - Fehlt bei Yahoo ein älterer **Schlusskurs**, gilt das Ziel ohne ihn als richtig, außer die Notenbank hat ihn geliefert. Nur ein verpasster Verkauf zählt trotzdem. Was das ausmacht, steht bei E13.
  - Ein Bot, der **gar nichts mehr meldet**, fällt nur auf, wenn dabei noch etwas anderes schiefgeht. Dafür gibt es die Tagesmeldung.
  - Die **US-Notenbank** liefert im Replay genau die Schlusskurse aus dem Yahoo-Archiv, ab 5:40 Uhr. Kleine echte Unterschiede zwischen beiden kommen nicht vor.
- **„Gemeldet“ heißt:** Der Bot hat eine Meldung erzeugt, im ETF-Modus eine, die zu dem Verstoß passt. Verglichen wird nur ihr Titel: Ein Bot, der das Richtige meldet und das Falsche tut, zählt als gemeldet. Bei allen 84 schweren Verstößen des Kandidaten ist die Meldung nachgelesen, sie beschreibt jedes Mal das Problem. Aufs Handy kommt sie nur, wenn `PUSH_URL` gesetzt ist.
- **ETF-Modus, Nacht und Wochenende:** Da schläft der Bot im Replay. In echt läuft er durch.
- **ETF-Modus, erster Kurs am Morgen:** Im Replay handelt der Bot um 9:15 Uhr. In echt hinkt Yahoo 15 Minuten hinterher, der erste brauchbare Kurs kommt gegen 9:20 Uhr.
- **ETF-Modus, seltene Kombinationen:** Mehrere Störungen auf einmal hat hier nur die Art `gemischt` (340 von 1.500 Läufen). Dafür gibt es den Zufallstest `tests/nachbau_etf.py`, der in einer Runde rund 72.000 Abläufe durchspielt. Er fand seltene Fehler, die hier nicht aufgefallen sind, die meisten rund um den Kill-Switch und Menschen, die mithandeln (`fallen.md`, alle behoben). Vor echtem Geld beide laufen lassen.

## Offen
1. **Nach jeder größeren Änderung am Swing-Code** die 380 Störungsläufe wiederholen, vor echtem Geld auch den Nachtlauf:
   `python -m sim.replay stoerung --von 2004-06-01 --laeufe 7600 --prozesse 5 --app "<Ordner>" --name nacht`
   Das sind 400 Läufe je Störungsart. Mit 6 Prozessen schafft Olivers PC rund 700 in der Stunde, je Prozess braucht er 900 MB Speicher. Ohne `--bruchteile`, damit die Antworten wie in der echten API aussehen.
2. **ETF-Modus.** Am Übungskonto messen: Spanne um 9:15 Uhr, eine Order in mehreren Teilen. Wie schnell Depot und Historie eine Ausführung zeigen, ist an der ersten Order gemessen: höchstens 3 und 4 Sekunden (2026-12-30). Danach die zehn Jahre mit der echten Spanne neu rechnen (`--spanne`). Nach jeder Änderung am ETF-Code die 1.500 Störungsläufe wiederholen, dazu die vier Arten mit falschen Schlusskursen (Befehl unter „Starten“). Die Übungstaktik „Halten“ (PR #54) kennt der Prüfer noch nicht. Vor Störungsläufen mit ihr gehört sie in `pruefer_etf.py` (`TAKTIKEN`).
3. **Ausgeführte Orders** am Übungskonto messen und mit dem nachgebauten Trading 212 vergleichen: Kurs, Dauer, wann der Bestand sie zeigt. Die Felder der Order-Historie sind verglichen, offen ist dort nur eine Order in mehreren Teilen.

## Swing-Modus: Fehlerliste des Bots
Nachstellen: `python -m sim.replay stoerung --bruchteile --laeufe 1 --zeige --art <Art> --startwert <Nr>`. Zeilennummern: `main`, Stand 2026-12-27. Die letzten beiden Spalten: Verhalten mit PR #8 (`4816c94`) und mit der Bot-Härtung (PR #19, Stand `d880c4f`). Beides ist seit dem 2026-12-30 auf `main` (PR #43). Am Bot-Code der Härtung hat sich seitdem nichts geändert (geprüft bis `c730722`). Die Nummern gelten nur hier: PR #17 hat eine eigene Liste, zufällig auch mit 23 Fehlern, aber mit anderen Nummern.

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
- **Ein kleiner neuer Fehler in PR #30, behoben mit PR #35:** Verkaufte ein Mensch einen Teil der Position, zählte die Sperre von drei Tagen bis zum nächsten Kauf ab diesem Verkauf statt ab dem letzten (`gemischt` 132, ohne `--bruchteile`).
- **Gewinn im Journal:** Nach einem Teilverkauf von Hand stehen mehrere Einträge zum selben Kauf im Journal. Der Prüfer vergleicht sie zusammen mit dem Konto, jeden mit dem Wechselkurs seines Verkaufs. In 120 dieser Läufe mit PR #30 (`pause`, `neustart`, `aktiensplit`, `hand_verkauf`, `kill_switch`, `gemischt`) fehlt im Gewinn nur noch die Bewegung EUR/USD (Fehler 21).
- **Kein Verstoß:** Setzt ein Mensch in `equity_guard.json` nur `halted` auf false, sperrt sich der Bot wieder. Seine Meldung verlangt, die Datei zu löschen.

### Nachtlauf mit dem gehärteten Bot (2026-12-30)
Bot-Stand `daf02b2` (PR #35), 6.270 Läufe, 330 je Störungsart, Starttage ab 2004-06, rund 10.000 Trades. Gezählt wie oben, mit den Startwerten 1 bis 6.270.

| Störungsart | Läufe mit schwerem Verstoß | davon ohne Meldung | was los war |
|---|---|---|---|
| `netz_weg` | 77 | 0 | Netz weg mitten im Kauf: 5 bis 20 Minuten ohne Journal-Eintrag oder Stop, danach trägt der Bot alles nach |
| `gemischt` | 33 | 0 | dasselbe zusammen mit anderen Störungen. Zweimal (588, 2146) handelte ein Mensch in diesen Minuten im selben Titel. Dann fragt der Bot und wartet auf Antwort, im Replay kam keine: 5 und 8 Tage |
| `serverfehler` | 3 | 0 | Der Bot zieht den Stop nach. Trading 212 storniert den alten, antwortet aber mit einem Fehler, und der neue kommt erst nach 5 bis 14 Minuten durch |
| die übrigen 16 | 0 | 0 | |
| **zusammen** | **113** | **0** | |

- **Der Prüfer schlug zuerst 18-mal falsch an** (behoben, geprüft in `tests/test_replay.py`): 13-mal nach einer Zusammenlegung von Aktien (10 alte = 1 neue), weil der umgerechnete Stop auf ganze Cent gerundet war. Fünfmal zählte er „API-Fehler … in Folge“ nicht als Meldung, obwohl der Bot in dem Moment nicht mehr wissen konnte als das. Diese 18 Läufe sind mit dem neuen Prüfer und dem neuen Bot (`9c76a93`) nachgerechnet.
- **Nie aufgetreten:** doppelter Kauf, gesunkener oder nicht ausgeführter Stop, zu große Position, Kauf trotz Pause, Kill-Switch, Tageslimit oder ausgeschaltetem Marktfilter, etwas offen nach dem Notfall-Knopf, Programmabsturz.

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

**Ergebnis:** 1.500 Läufe je Stand, dieselben Startwerte: 0 bis 599 und 1000 bis 1599 (je Art 40), dazu 300 mit vier Störungen auf einmal (`gemischt`, 2000 bis 2299). Jeder Lauf mit schwerem Verstoß ist im Ablauf nachgelesen. „Ohne Meldung“ heißt: Von 15 Minuten vor dem Verstoß bis 15 Minuten nach seinem Ende hat der Bot nichts gesagt, was dazu passt.

| Störungsart | Läufe | heute (`61d7541`) | Kandidat (`12eb7fc`) | Ursache |
|---|---|---|---|---|
| `gemischt`: Vier Arten gleichzeitig | 340 | 45 | 31 | fast immer ein verpasster Verkauf, siehe unten |
| `datei_kaputt`: Stromausfall beim Schreiben, eine Merk-Datei ist danach leer oder abgeschnitten | 40 | 9 | 9 | E6, so gewollt |
| `kurs_falsch`: Yahoo zeigt für den ETF heute einen Kurs, der 2 bis 20 % daneben liegt | 40 | 8 | 8 | Rest von E1 |
| `kursluecke`: Der ETF springt um −25 bis +20 % | 40 | 5 | 5 | E10 |
| `yahoo_unsinn`: Ein Schlusskurs bei Yahoo ist leer, null, zehnfach oder der vom Vortag | 40 | 5 | 1 | viermal E13, einmal E10 |
| `schluss_spaet`: Der Nasdaq-Schluss von gestern steht erst im Lauf des Tages bei Yahoo | 40 | 5 | 0 | E13 |
| `serverfehler`: Serien von 5xx-Antworten, Orders mal angenommen, mal nicht | 40 | 4 | 4 | E11 |
| `platte_voll`: Festplatte voll oder `journal.db` gesperrt | 40 | 1 | 1 | E12 |
| `hand_kauf`: Ein Mensch kauft im selben ETF | 40 | 1 | 1 | so gewollt, siehe unten |
| die 21 anderen Arten | 840 | 0 | 0 | |
| **zusammen** | **1.500** | **83** | **60** | |
| davon ohne Meldung | | **3** | **0** | |

- **Verpasste Verkäufe** machen beim Kandidaten 38 der 60 Läufe aus: 14-mal E10, 16-mal E11 (einmal beides), 8-mal E12. Einmal zeigte Trading 212 den letzten Teil einer Ausführung erst nach sieben Stunden (`gemischt` 2172). In 33 Läufen fehlte der Verkauf an einem Handelstag, höchstens an drei. Der Anteil lag dann im Mittel 21 Punkte über dem Ziel, höchstens 45. Achtmal war das Ziel 0 %.
- **Warum sind es heute mehr?** In 22 Läufen fehlte ein Nasdaq-Schluss bei Yahoo, oder er war Unsinn (E13). Mit der zweiten Quelle sind sie weg. Der Rest ist Zufall (8 gegen 7 Läufe): Der Kandidat sendet zwei Sekunden später und trifft deshalb andere Störungen.
- **Die drei ohne Meldung** gibt es nur heute, alle durch E13. `gemischt` 2252: Ein Schluss von vor drei Wochen fehlte, der Bot rechnete mittags ohne ihn und blieb bei 58 statt 44 %. 2296: Elf Minuten nach Handelsbeginn war das Programm weg, drei Tage lang. 2161: Nach drei Minuten zahlte ein Mensch Geld ein, danach war kein Verkauf mehr fällig.
- **Die vier anderen bei `gemischt`** (Kandidat): Dreimal verkaufte ein Mensch auch Stücke des Bots und berichtigte seine Zahl gar nicht oder erst am nächsten Tag (2102, 2200, 2287). Einmal war die Festplatte 37 Stunden lang voll, da konnte der Bot nichts eintragen (2184). Jedes Mal sagte er sofort Bescheid.
- **Der eine bei `hand_kauf` (46) ist eine Verbesserung.** Ein Mensch hatte eigene Stücke verkauft und seine Zahl nicht berichtigt. Am nächsten Tag lag der Anteil bei 81 %, das Ziel bei 64 %. Der Bot fragte nach und verkaufte, was sicher ihm gehörte, das ergab 68 %. Im Stand `daf02b2` verkaufte er in dieser Lage gar nichts und blieb bei 81 %. Das fiel nicht auf, weil der Prüfer nur nach einer Order auf den Anteil schaut.
- **Mit PR #68 dazu** (der Notfall-Knopf nennt Stücke, von denen der Bot nichts weiß) ist der Kandidat noch einmal ganz gerechnet, Stand vom 2026-12-31: in allen 1.500 Läufen dieselben Orders und dieselben 60 Läufe mit Verstoß, alle gemeldet. Auch die zehn Jahre und die vier neuen Störungsarten sind gleich.
- **Gewinn im Journal:** In 9 Läufen (heute) und 11 (Kandidat) passte er am Ende nicht zum Konto. Das zählt als mittlerer Verstoß und steht nicht in der Tabelle.
- **Auf beiden Ständen nie vorgekommen:** Kauf trotz Sperre, Not-Aus, Pause oder Tageslimit, Kauf auf altem Nasdaq-Schluss, zweiter Kauf am selben Tag, Verkauf fremder Stücke, mehr Geld im ETF als erlaubt, Handel nach dem Notfall-Knopf. Mit anderen Startwerten steckte einmal etwas mehr Geld im ETF als erlaubt (`kurs_falsch` 1818: 51,8 statt höchstens 50 %). Was der Prüfer gar nicht sehen kann, steht unter „Grenzen“.
- **Ältere Stände,** noch mit dem alten Prüfer, der verpasste Verkäufe nicht zählte: `61d7541` 21 von 1.500 Läufen, alle gemeldet. `8230a9c` (PR #30) 26 von 1.500, 9 ohne Meldung. `2871bad` (2026-12-27) 70 von 290, 61 ohne Meldung.
- **Geht die Uhr des Rechners rund zwei Minuten falsch,** handelt der Bot gar nicht und meldet es (13 von 40 Läufen `uhr_falsch`). Das ist kein Verstoß, kostet aber jeden Tag, bis jemand die Uhr stellt.

**Falsche oder fehlende Schlusskurse** (neu am 2027-01-01, je Art die Startwerte 0 bis 39). Aus den Schlusskursen des Nasdaq-100 rechnet der Bot sein Ziel. Der heutige Stand kennt nur Yahoo, der Kandidat fragt zusätzlich die US-Notenbank (PR #61).

| Störungsart | heute: Läufe mit falschem Ziel | Kandidat |
|---|---|---|
| `schluss_falsch`: Yahoos letzter Nasdaq-Schluss liegt 0,3 bis 10 % daneben | **39 von 40, alle ohne Meldung.** Am schlimmsten Tag eines Laufs liegt das Ziel im Mittel 30 Punkte daneben, höchstens 100 | 0 |
| `notenbank_aus`: Die Notenbank ist Stunden bis Tage nicht erreichbar | 0 | 0 |
| `notenbank_spaet`: Ihr letzter Schluss kommt erst mittags | 0 | 0 |
| `notenbank_falsch`: Einer ihrer letzten 21 Schlüsse liegt 0,1 bis 3 % daneben | 0, er fragt sie nicht | **27 von 40, alle gemeldet.** 20 davon mehr als einen Punkt daneben, höchstens 33 (E14) |

**Offen.** Nachstellen, wenn nichts anderes dasteht: `python -m sim.replay stoerung --etf --app <Ordner> --laeufe 1 --zeige --art <Art> --startwert <Nr>`

| Nr | Fehler | Nachstellen | Vorschlag |
|---|---|---|---|
| **E1** | **Falscher Kurs beim ersten Kauf.** Hält der Bot keinen ETF, nennt ihm nur Yahoo den Kurs, und daraus folgt die Stückzahl. Kurse, die mehr als 7 % vom letzten Schluss weg sind, lehnt er ab. Darunter merkt er es erst am Preis der Ausführung: 85,0 statt 79,9 % im ETF. Seit PR #35 meldet er es ab 2 % Unterschied. Die nächste Umschichtung gleicht es aus | `kurs_falsch` 98, 278, 368, 1088, 1118, 1448, 1538, 1598 | Verhindern geht nicht: Trading 212 nennt über die API keinen Kurs für einen ETF, den man nicht hält |
| **E6** | **`etf_modus.json` wird genau an einer Order zerstört.** Der Bot weiß dann nichts mehr von ihr, sperrt Käufe und fragt sofort nach. Bis ein Mensch nachsieht, rechnet er nur mit den Stücken aus dem Journal. War der Kauf noch nicht gebucht, fehlt sein Gewinn im Journal für immer (534, 1254, 1344) | `datei_kaputt` 84, 174, 264, 294, 534, 1194, 1254, 1344, 1554 | So gewollt. Praktisch ausgeschlossen, weil er die Datei erst fertig schreibt und dann austauscht |
| **E10** | **Er glaubt Trading 212 den Kurs nicht und verkauft einen Tag zu spät,** auch bei Ziel 0. Das passiert, wenn der Kurs mehr als 15 % neben dem letzten Schluss bei Yahoo liegt: nach einem Sprung über Nacht oder weil Yahoos Schluss falsch ist (`yahoo_unsinn` 1297, `gemischt` 2034). Um 17 Uhr meldet er „heute nicht gehandelt“. Der größte echte Sprung von SXRV.DE seit 2011 war +10,6 % (2025-04-10) | `kursluecke` 288, 498, 1038, 1098, 1158, `yahoo_unsinn` 1297, `gemischt` 419, 2034, 2092, 2107, 2116, 2196, 2266, 2268 | Ist das Ziel 0, braucht er für den Verkauf gar keinen Kurs. Sonst bei Verkäufen den von Trading 212 nehmen, zu dem wird ja gehandelt. Das macht er heute schon, wenn Yahoo keinen Schluss liefert. Vorsicht bei einem Aktiensplit: Kurs und Stückzahl passen dann vielleicht kurz nicht zusammen |
| **E11** | **Trading 212 antwortet auf den Verkauf mit einem Serverfehler (503).** Der Bot weiß nicht, ob er trotzdem ankam, meldet „unklar“ und wartet bis zum nächsten Handelstag. Das ist der Preis von E8: lieber einen Tag später als doppelt | `serverfehler` 423, 1293, 1353, 1533, `gemischt` 29, 509, 1469, 2022, 2036, 2062, 2066, 2086, 2091, 2100, 2116, 2179 | Nur für Verkäufe: Zeigen nach zwei Stunden weder Depot noch offene Orders noch Historie etwas, am selben Tag noch einmal senden. Gemessen sind 3 bis 4 Sekunden, bis eine Ausführung zu sehen ist |
| **E12** | **Volle Festplatte: kein Verkauf, dafür Meldung jede Minute.** Kann der Bot seine Merk-Datei nicht schreiben, sendet er mit Absicht keine Order. Er meldet den Fehler aber in jedem Durchlauf (bis zu 517-mal am Tag), und um 17 Uhr heißt es „heute nicht gehandelt, Grund: unbekannt“ | `platte_voll` 1015, `gemischt` 2012, 2089, 2144, 2156, 2190, 2205, 2297 | Dieselbe Fehlermeldung höchstens einmal in der Stunde, und den Grund nennen |
| **E14** | **Bei einem Widerspruch gewinnt immer die US-Notenbank** (nur Kandidat). Ist ihr Kurs der falsche, rechnet der Bot bis zu 21 Handelstage lang mit einem falschen Ziel. Er meldet den Widerspruch einmal und nennt beide Kurse | `notenbank_falsch` 16 (sieben Tage 99 statt 75 bis 86 %, zwei weitere 87 statt 72 bis 73 %), 18, 27, 30 | Ob sie je falsch liegt, ist nicht gemessen. Als Schiedsrichter taugt vielleicht der letzte 5-Minuten-Kurs vom Vortag (nicht gerechnet) |
| **E15** | **Nach drei Ablehnungen gibt er für den Tag auf, auch bei einem Verkauf.** Nimmt Trading 212 die Order an und verwirft sie dann, versucht der Bot es noch zweimal. Danach meldet er „klappt nicht … morgen neuer Versuch“. In allen drei Läufen war das vor 13:10 Uhr, einmal schon um 9:58 Uhr, der Tag war also noch lang | `gemischt` 2210 (heute), `not_aus` 6083 und `depot_leer` 6297 (Kandidat) | Verkäufe bis 17 Uhr weiter versuchen, zum Beispiel einmal in der Stunde. Doppelt verkaufen kann er dabei nicht: Dass nichts verkauft ist, steht dann ja fest |
| **E16** | **Fällt das Programm im Handelsfenster aus und kommt erst nach Börsenschluss wieder, sagt es nicht, dass es heute nicht gehandelt hat.** Ob es heute im Handelsfenster war, weiß der Bot nur, solange er läuft (`_im_fenster` in `etf_modus.py`). Ein fälliger Verkauf kommt dann einen Tag später, und niemand erfährt es am Abend | `datei_kaputt` 6264 (Strom weg von 9:35 bis 18:15 Uhr, der Verkauf von 94 auf 60 % fehlt) | Nach einem Start am Abend eines Handelstages prüfen, ob der Plan von heute erledigt ist, und sonst dieselbe Meldung schicken |

**Behoben.** Die Startwerte sind auf `61d7541` ohne Verstoß, bei E13 erst auf dem Kandidaten:

| Nr | Fehler | gefunden in | Startwerte |
|---|---|---|---|
| E2 | Depot einmal leer gemeldet, und der Bot trug Stücke aus, die noch da waren. Beim Notfall-Knopf sagte er „Geschlossen“, obwohl sie noch lagen | `56b61d7` | `depot_leer` 76, 140, `not_aus` 91, 95, 101 |
| E3 | Order in mehreren Teilen: Zeigt die Historie je Teil eine Zeile, buchte der Bot einen Verkauf von Hand doppelt oder vom Kauf nur den letzten Teil. Ob Trading 212 mehrere Zeilen zeigt, ist nicht gemessen | `56b61d7` | `historie_je_teil` 13, 28, 230, 433, 520 |
| E4 | Notfall-Knopf „alles verkaufen“, während der Kauf noch nirgends zu sehen war: Der Bot verkaufte die Stücke als fremde und trug den Kauf nach dem Neustart trotzdem ein | `56b61d7` | `not_aus` 21 |
| E5 | Verkauf von Hand gleich nach einem Kauf, den der Bot erst später buchte: Er fand den Verkauf nicht, sperrte Käufe und fragte unnötig nach | `1340095` | `historie_je_teil` 230, `gemischt` 2962, 3192, 3231, 3383 |
| E7 | Fehlte bei Yahoo die Tageskerze von gestern (so am 18., 21. und 28.12.2026), kaufte der Bot aus dem Stand nicht. Den Kurs verlangte er auch bei Ziel 0 ohne Bestand und meldete dann „heute nicht gehandelt“, obwohl nichts zu tun war | `36db245` | Lauf vom 2026-12-14 bis 2026-12-23 |
| E8 | Zeigte Trading 212 eine Ausführung länger als 10 Minuten nirgends, sendete der Bot dieselbe Order noch einmal. Folgen: zweiter Kauf am selben Tag (66,8 statt 42,4 % im ETF), doppelter Verkauf (2,5 statt 16,7 %), einmal traf es Stücke eines Menschen. Jetzt entscheidet immer erst der nächste Handelstag. Der Preis: Kam eine Order wirklich nie an, holt er sie erst dann nach | allen Ständen bis `8230a9c` | `gemischt` 1289, 2124, 2141, 2191, 2221, 2233 |
| E9 | Ein Mensch kaufte neue eigene Stücke dazu, der Bot sperrte richtig. Kam das Depot danach ein einziges Mal leer an, hob er die Sperre auf und kaufte | `8230a9c` | `gemischt` 2084 |
| E13 | Fehlte Yahoos letzter Nasdaq-Schluss den ganzen Tag oder war er offensichtlich Unsinn, konnte der Bot kein Ziel rechnen und verkaufte einen Tag zu spät. Fehlte ein älterer der letzten 21, rechnete er ab 12 Uhr ohne ihn und sagte es nicht: In 38 der 1.500 Läufe lag sein Ziel dadurch daneben, höchstens 33 Punkte. Mit PR #61 nimmt er dann die Kurse der US-Notenbank. Alle 19.585 Ziele des Kandidaten in den 1.500 Läufen stimmten | `61d7541` | `yahoo_unsinn` 7, 127, 217, 1057, `schluss_spaet` 155, 335, 455, 1055, 1535, `gemischt` 1589, 2002, 2060, 2074, 2082, 2113, 2123, 2133, 2161, 2252, 2270, 2276, 2296 |

## Aufbau
| Datei | Aufgabe |
|---|---|
| `uhr.py` | Künstliche Zeit für alle Module in `app/`. Warten stellt die Uhr vor |
| `kurse.py` | Kurse aus dem Archiv, nur bis zum künstlichen Jetzt. Tagesverlauf aus echten 5-Minuten-Kerzen (ab 2026-10-21), echten Stundenkerzen (ab 2024-12) oder erzeugt. Kalender für New York und Xetra. Die Schlusskurse der US-Notenbank (`fred:NASDAQ100`) baut er aus dem eigenen Archiv nach, geladen wird dort nichts |
| `broker.py` | Nachgebautes Trading 212: Konto, Orders, Gebühr, Spanne, Kurslücken, HTTP-Schnittstelle mit Rate-Limits. Titel in Dollar und in Euro |
| `umgebung.py` | Lädt den Bot aus einem Ordner, sperrt Netz, Schlüssel und das Schreiben in diesen Ordner |
| `lauf.py` | Treibt die echte Schleife `_run_loop`, mehrere Läufe parallel |
| `pruefer.py`, `pruefer_etf.py` | 27 Regeln für Swing, 26 für den ETF-Modus. Zu jedem Verstoß Zeit, Titel und Ablauf |
| `stoerungen.py`, `stoerungen_etf.py` | 19 Arten von Störungen für Swing, 34 für den ETF-Modus, mit Startwert wiederholbar. Vier davon kommen nur mit `--art` dran, damit alte Startwerte dasselbe auslösen wie früher |
| `bericht.py`, `bericht_etf.py` | Berichte und Kennzahlen |
| `vergleich.py`, `vergleich_etf.py`, `zukunft.py`, `eichung.py` | Gegenproben |
