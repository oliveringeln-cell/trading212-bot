# Generalprobe: das echte Programm gegen ein nachgebautes Trading 212

Stand: 2026-12-29 · Oliver · Code: `sim/generalprobe/` · Tests: `tests/test_generalprobe.py`

**Kurz:** Die Probe startet den Bot so, wie er auf dem Server läuft, und spielt ihm in echter Zeit einen Handelstag mit Störungen vor. Sie braucht kein Konto und keinen Schlüssel. Trading 212 ist dabei gesperrt, statt dessen antwortet ein Server auf dem eigenen Rechner. Vor jedem neuen Stand für das Übungskonto oder den Server einmal laufen lassen.

## Wozu, wenn es schon die Zufallstests gibt?
Die Zufallstests (`tests/nachbau_etf.py`) spielen Tausende Handelstage in Sekunden durch, aber mit einer erfundenen Uhr und ohne das eigentliche Programm. Was dort nicht vorkommt, prüft diese Probe: Programmstart, Dashboard, echte Verbindungen und Zeitgrenzen, der Kursabruf bei Yahoo, Absturz und Neustart, ein Rechner, der einschläft.

## Starten
```
python -m sim.generalprobe --stand origin/main --plan kurz                rund 55 Minuten, zu jeder Tageszeit
python -m sim.generalprobe --stand origin/main --plan tag --ab 08:50      ein Handelstag in echter Zeit, 9 bis 14 Uhr
```
- `--stand`: der Commit oder Branch, der geprüft wird. Er kommt in einen eigenen Ordner, der eigene Arbeitsordner bleibt, wie er ist. Er muss den ETF-Modus kennen: `main` erst nach dem Merge von PR #30, bis dahin `origin/oliver/nachlese`.
- `--plan kurz` spielt zwei Handelstage: Dem Bot wird vorgemacht, es sei erst der vorletzte und dann der letzte Handelstag, jeweils 10:02 Uhr. Die Kurse sind die heutigen.
- `--python`: die Python-Umgebung, mit der der Bot später auch läuft.
- Ergebnis: `data/generalprobe/<Zeit>/bericht.md`. Exit-Code 1, wenn etwas nicht stimmt. Daneben liegt der Ordner des Bots mit Log und Journal.
- Port 8020, damit ein laufender Bot (Port 8000) nicht gestört wird.

## Was sie prüft
| Baustein | Erwartet wird |
|---|---|
| erster Kauf | genau eine Order, der Anteil trifft das Ziel, Journal = Konto, alle Seiten des Dashboards antworten |
| Programm abgewürgt (Stromausfall) | nach 15 Sekunden wieder da, nichts doppelt gekauft |
| Einstellungen im Dashboard speichern, ohne etwas zu ändern | alles bleibt, wie es war |
| Pause, dann Absturz | nach dem Neustart immer noch pausiert |
| Rechner schläft | danach läuft der Bot normal weiter |
| Trading 212 antwortet mit 502, gar nicht, bricht ab oder schickt ein leeres Depot | keine Order, danach normal weiter |
| Mensch verkauft Stücke des Bots, hat selbst keine | der Bot findet den Verkauf, trägt ihn aus und sperrt Käufe |
| Mensch kauft im selben ETF | der Bot meldet unbekannte Stücke und sperrt Käufe, bis sie eingetragen sind |
| Mensch verkauft Stücke des Bots und hat auch eigene | der Bot fragt nach rund 10 Minuten und rät nicht |
| Kill-Switch | alles vom Bot verkauft, nichts vom Menschen, der Bot bleibt nach dem Neustart aus und sagt es |
| Start am nächsten Tag, die Antwort auf die Order geht verloren | genau ein Kauf |

Nach jedem Baustein wird verglichen: Stücke laut Journal gegen Stücke, die dem Bot im nachgebauten Konto wirklich gehören.

## Ergebnisse
| Datum | Bot-Stand | Plan | Ergebnis |
|---|---|---|---|
| 2026-12-29 | `3835d88` (PR #35) | kurz, ein Handelstag | Bot in Ordnung. Vier Prüfungen schlugen an, weil die Regie etwas Falsches erwartete (Mensch mit eigenen Stücken: Da fragt der Bot, statt zu buchen). Seitdem berichtigt |
| 2026-12-29 | `3835d88` (PR #35) | kurz, zwei Handelstage | alles in Ordnung |

Gemessen in den beiden Läufen: erster Kauf 36 Sekunden nach dem Programmstart, Verkauf eines Menschen nach 2 bis 3 Minuten ausgetragen, unbekannte Stücke nach 1 bis 2 Minuten gemeldet, Rückfrage nach 11 Minuten, Kill-Switch fertig nach 23 bis 47 Sekunden. Eine Order ohne Antwort fand der Bot nach einer Minute wieder. Anfragen an Trading 212: rund 4 in der Minute.

## Grenzen
- Das nachgebaute Trading 212 antwortet so, wie wir die Schnittstelle gemessen haben (`architektur.md`). Verhält sich die echte anders, merkt es die Probe nicht. Das zeigt erst das Übungskonto.
- Depot und Historie zeigen eine Ausführung hier nach 2 und 4 Sekunden. Der echte Wert ist noch nicht gemessen.
- Nur der ETF-Modus. Der Swing-Modus hat dafür den Replay (`replay.md`).
- Bei `--plan kurz` ist nur die Uhr des Bots verstellt. Pausen und Zeitgrenzen sind echt.
