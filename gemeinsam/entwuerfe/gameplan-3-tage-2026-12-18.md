# Gameplan: 3 Tage Entwicklung (Sa 2026-12-19 bis Mo 2026-12-21)

Stand: 2026-12-18 · Entwurf von Claude im Auftrag von Oliver, **nicht entschieden** · Grundlage: `../wissen/video-uJOXkz3qgw8.md`, `../wissen/papier-simulation-2026-12-15.md`, `../wissen/papier-tagesziel-2026-12-15.md`, `../wissen/backtest-papier-taktiken-2026-12-15.md`, Gates in `../wissen/strategie.md`

## Ausgangslage in drei Sätzen
- Ziel 3 % pro Monat nach Gebühren. Beste Taktik im Backtest: rund 0,14 % pro Monat. Keine besteht die Gates.
- Der größte Hebel sind die Kosten (0,5 % je Rundreise, davon 0,3 % FX). Das Video bestätigt das von außen: Alle Gewinner handeln mit etwa 1/100 unserer Kosten.
- Der Live-Bot handelt seit 2026-10-16 nicht, vermutlich wegen des Marktfilters (ungeprüft).

## Empfehlung: was zuerst kommt
**Zuerst die Kostenschwelle je Taktik messen (Tag 1, Aufgabe 1).** Solange wir nicht wissen, ab welchen Kosten eine Taktik trägt, ist jede neue Taktik geraten. Die Antwort entscheidet, ob billige EUR-Instrumente (Tag 1–2) überhaupt etwas retten können. Es geht ohne Dilara und ohne Server, auf dem Branch des Taktik-Labors.

## Tag 1 (Sa 2026-12-19): Kosten messbar machen
Wochenende: keine Papier-Trades, also ganz Labor-Arbeit.

| # | Aufgabe | Bereich | Wer | Fertig, wenn |
|---|---|---|---|---|
| 1 | **Kosten-Schwelle je Taktik:** alle 5 Taktiken (plus die 2 Tagesziel-Taktiken) im Taktik-Labor mit 0 / 0,05 / 0,1 / 0,25 / 0,5 / 1,0 % je Rundreise rechnen. Je Taktik die Kosten nennen, ab denen PF unter 1,0 und unter 1,3 fällt. Dazu Calmar im Bericht | Simulation | Oliver (Claude) | Tabelle „Taktik × Kosten“ mit PF, Ø Monat, Calmar und Schwelle steht in `wissen/backtests.md` (eine Zeile) plus Bericht `wissen/backtest-kostenschwelle-2026-12-19.md`. Ergänzt die bestehende Aufgabe „Kosten-Hebel im Taktik-Labor“ |
| 2 | **Zukunftsblick-Test im Labor:** Daten an drei Stichtagen abschneiden, prüfen, dass jede Taktik bis dahin dieselben Aufträge erzeugt (Idee aus dem Video, `judge.py check`) | Entwicklung | Oliver (Claude) | Test läuft für alle Taktiken grün, ist Teil von `python tests/...` bzw. `python -m sim.lab`, und beide Pflichttests sind grün |
| 3 | **Trading 212 nachsehen:** Sind EUR-UCITS-ETFs auf S&P 500 und Nasdaq-100 im Invest-Konto handelbar? Welcher Spread tagsüber (Xetra-Zeit)? Keine FX-Gebühr? Bruchteile möglich? | Wissen | Dilara (hat das Konto), 10 Minuten in der App | Antwort mit 2–3 Tickern und Spread steht in `wissen/strategie.md` unter „Rahmen“, als geprüft mit Datum |

## Tag 2 (So 2026-12-20): billige Instrumente testen
Nur wenn Aufgabe 1 zeigt, dass mindestens eine Taktik bei 0,1 % je Rundreise PF ≥ 1,3 hat. Sonst Tag 2 überspringen und mit Tag 3 weitermachen.

| # | Aufgabe | Bereich | Wer | Fertig, wenn |
|---|---|---|---|---|
| 4 | **Hypothese H1 „Index-Trend in Dritteln“** (Grok-Regel, vorab fest, kein Tuning): S&P 500 und Nasdaq-100, je ein Drittel über SMA50/150/200. Training 2012–2020, ungesehen 2021–2026, Kosten wie EUR-ETF (Annahme aus Aufgabe 3, sonst 0,1 % je Rundreise) und zum Vergleich 0,5 %. Gegen Halten des Index vergleichen | Strategie + Simulation | Oliver (Claude) | Ergebnis mit Gate-Prüfung, Calmar und Vergleich Halten in `wissen/backtests.md`. Neue Familie, Variante 1 |
| 5 | **Hypothese H2 „Dip-Kauf am Index“** (Gemini-Regel ohne Hebel, gleiche Daten und Kosten wie H1) | Strategie + Simulation | Oliver (Claude) | wie 4. Zählt als Variante der IBS-Familie (bisher 1 Variante) |
| 6 | **Abschalter gegen Alpha-Zerfall** im Backtest des Swing-Pullbacks: Taktik pausiert, solange die Summe der letzten N Schattentrades negativ ist (N vorab: 40, rund 2 Jahre bei Swing) | Simulation | Oliver (Claude) | Vergleich mit/ohne Schalter je Jahr 2017–2026 in `wissen/backtests.md`. Kein Eingriff in den Live-Bot |

## Tag 3 (Mo 2026-12-21): bewerten und an die Leitung geben
Montag ist Handelstag: Papier-Läufe laufen normal weiter.

| # | Aufgabe | Bereich | Wer | Fertig, wenn |
|---|---|---|---|---|
| 7 | **Leitungsvorlage „Ziel 3 % pro Monat“:** Rechnung aus unseren Backtests und dem Video. Ohne Hebel nichts über rund 1,2 % pro Monat. 3 % nur mit Hebel und 56 % Drawdown. 2–3 Möglichkeiten (Ziel senken, Maßstab „Calmar gegen Index“, Zeitraum festlegen) | Strategie | Oliver (Claude schreibt), Entscheidung Dilara + Oliver | Übergabe an Dilara in `uebergaben/offen/` liegt, mit einer Empfehlung |
| 8 | **Tagesbericht Papier** nach 5 Handelstagen (15.–21.12.): Server und PC, Papier gegen Backtest | Simulation | Oliver (Claude) | Abschnitt in `wissen/papier-simulation-2026-12-15.md` oder neue Datei. Braucht die Server-Freigabe (`python -m sim.paper report`) |
| 9 | **Reviews** PR #4 (`sim/paper`), dann PR #5 (`oliver/sim-lab`), PR #3 (Skill) | Review | Dilara | gemergt oder mit Änderungswünschen zurück |
| 10 | **Warum handelt der Live-Bot nicht?** Log auf dem Mac prüfen, ob der Marktfilter seit 2026-10-16 aus ist | Betrieb | Dilara | Ergebnis in `stand.md` und der offenen Übergabe. Nur nachsehen, nichts umstellen |

## Abhängigkeiten
| Wovon | Was hängt dran | Ausweg bis dahin |
|---|---|---|
| Dilaras Review PR #4 und #5 | Merge des Taktik-Labors nach `main`. Aufgaben 1, 2, 4–6 bauen auf Branch `oliver/sim-lab` auf | Weiterarbeit auf einem Branch ab `oliver/sim-lab` (gestapelter PR). Merge erst nach Review |
| PR #3 (Skill Ideen verteilen) | nichts in diesem Plan | – |
| Alpaca-Schlüssel (Oliver) | 3 Monate 1-Minuten-Daten für Intraday-Taktiken | Plan braucht nur Tageskerzen. Intraday ruht, bis der Schlüssel da ist |
| Server-Freigabe (Oliver im Chat) | Aufgabe 8, Server-Teil des Berichts | PC-Teil (Tagesziel) geht ohne |
| Dilara, Trading-212-App | Aufgabe 3, Kostenannahme für H1/H2 | 0,1 % je Rundreise annehmen, als ungeprüft markieren |

## Gemessen am Ziel und an den Gates
- Erfolg dieser 3 Tage ist **nicht** eine neue Taktik mit 3 %. Erfolg ist: Wir kennen je Taktik die Kostenschwelle, wissen, ob EUR-ETFs bei Trading 212 billig genug sind, und haben 1–2 vorab festgelegte Index-Hypothesen sauber gegen die Gates geprüft.
- Jede Hypothese: Regeln vorab im Bericht festhalten, dann einmal rechnen. Keine Parameter-Suche (Variantenlimit Swing überschritten, `strategie.md`).
- Ein Ergebnis mit 1 % pro Monat und kleinem Drawdown wäre besser als alles bisher, aber immer noch ein Drittel des Ziels. Das gehört in die Leitungsvorlage (Aufgabe 7).

## Offene Fragen
- Gilt das Ziel 3 % pro Monat weiter, und über welchen Zeitraum wird gemessen? (Leitung, steht schon in `organisation.md`)
- Wären Index-ETFs ein „neuer Markt“? Laut `entscheidungen.md` entscheidet Dilara über Märkte. Für den Backtest egal, für Papier oder live nicht.
- Sind am Wochenende 19./20.12. Arbeitsläufe gewünscht, oder verschiebt sich der Plan auf Mo–Mi?
- Darf Aufgabe 1 auf einem Branch ab `oliver/sim-lab` laufen, bevor PR #5 gemergt ist?
