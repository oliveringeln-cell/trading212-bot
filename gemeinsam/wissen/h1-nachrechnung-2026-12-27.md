# H1 „Nasdaq-100 in Dritteln“: Nachrechnung mit EUR-ETF und ab 1990

Stand: 2026-12-27 · Oliver, COS-Thread · Regel unverändert aus `backtest-kostenschwelle-2026-12-19.md`, nichts neu ausgewählt. Eigener Code, ohne das Labor zu benutzen.
**Dilaras Claude:** bitte erst selbst rechnen (Auftrag B4), dann hier vergleichen.

## Kurz
- **Die alten Zahlen stimmen.** Eigener Code, gleiche Ergebnisse (0,96 % und 0,98 % pro Monat, Drawdown −19,1 % und −14,7 %).
- **Mit echtem EUR-ETF (SXRV.DE, Xetra) ist H1 etwas besser als mit dem Index:** seit 2021 1,20 % pro Monat, Drawdown −15,0 %. Grund: Dividenden sind im ETF enthalten, dazu der Dollarkurs.
- **Warnung: H1 schützt nicht vor einem Einbruch wie 2000 bis 2003.** Rückwärts gerechnet verliert H1 dort bis zu −56 % (Halten −83 %). Erst nach fast 14 Jahren war das alte Hoch wieder erreicht. Der Grund sind viele Fehlausbrüche nacheinander, jeder kostet ein paar Prozent.
- **Der Vorteil hängt am Nasdaq.** Auf S&P 500 und DAX ist dieselbe Regel seit 2013 schlechter als Halten.
- **Nicht vereinbar mit dem Kill-Switch von 10 %:** Bei vollem Einsatz lag H1 seit 2012 an 612 von 3.799 Tagen mehr als 10 % unter dem Hoch.

## Ergebnisse
Signal: Schluss `^NDX`. Handel: nächste Xetra-Eröffnung. Kosten 0,1 % je Rundreise, Bargeld ohne Zinsen.

| Markt, Zeitraum | H1 Ø Monat | H1 Drawdown | H1 Calmar | Halten Ø Monat | Halten Drawdown | Halten Calmar |
|---|---|---|---|---|---|---|
| SXRV.DE 2012–2020 | 1,06 % | −20,8 % | 0,65 | 1,70 % | −28,4 % | 0,79 |
| SXRV.DE 2021–heute | **1,20 %** | **−15,0 %** | **1,03** | 1,29 % | −31,3 % | 0,53 |
| SXRV.DE 2021–heute, Kosten 0,5 % | 1,06 % | −16,6 % | 0,81 | | | |
| ^NDX 1990er | 1,94 % | −23,8 % | 1,09 | 2,85 % | −23,0 % | 1,74 |
| ^NDX 2000–2011 | **0,00 %** | **−56,3 %** | 0,00 | −0,35 % | −82,9 % | neg. |
| S&P 500 2013–2020 / ab 2021 | 0,46 / 0,61 % | −17,6 / −21,1 % | 0,32 / 0,36 | 1,01 / 0,95 % | −33,9 / −25,4 % | 0,38 / 0,47 |
| DAX 2013–2020 / ab 2021 | 0,13 / 0,43 % | −26,8 / −15,8 % | 0,06 / 0,33 | 0,60 / 0,90 % | −38,8 / −26,4 % | 0,19 / 0,43 |

**Umsetzung ist unempfindlich:** Handel einen oder zwei Tage später oder erst zum Xetra-Schluss ändert wenig (1,15 bis 1,20 % pro Monat seit 2021, Drawdown −15 bis −18 %).

**Weniger Einsatz** (Rest bleibt Bargeld):

| Einsatz | 2012–2020 | 2021–heute |
|---|---|---|
| 100 % | 1,06 % / −20,8 % | 1,20 % / −15,0 % |
| 60 % | 0,67 % / −13,8 % | 0,76 % / −9,8 % |
| 50 % | 0,57 % / −11,8 % | 0,64 % / −8,4 % |

**Was sind 12 Monate wert?** Alle 12-Monats-Fenster seit 2012 mit SXRV.DE: Mitte +15 %, schlechtestes −13 %, jedes achte negativ, in 56 % der Fälle mindestens 12,7 % (= 1 % pro Monat). Seit 1990 am Index: Mitte +9 %, schlechtestes −44 %, 44 % der Fälle über 12,7 %. Die Jahre seit 2012 waren für den Nasdaq ungewöhnlich gut.

**Heute:** Der Nasdaq-100 steht (Schluss 2026-12-24) 1,3 % über SMA50, aber unter SMA150 und SMA200. H1 wäre nur zu einem Drittel investiert.

## Folgerung
1. H1 bleibt der beste belegte Kandidat und geht als Papierlauf auf den Server.
2. Die Suche geht zuerst dorthin, wo H1 schwach ist: weniger Einsatz in stark schwankenden Märkten (Schwankungs-Steuerung) und Ausweich-Anlagen (Gold, Anleihen, Geldmarkt).
3. Echtes Geld nur mit begrenztem Einsatz. Vorschlag an Dilara: Start mit höchstens 50 %, dann passt H1 ungefähr zum Kill-Switch von 10 %.
