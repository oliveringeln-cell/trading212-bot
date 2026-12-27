# Papier-Simulation: Bericht erster Handelstag (2026-12-15)

Stand: 2026-12-15 22:30 · Geplanter Bericht aus Head Oliver · Nur virtuelles Geld, kein Broker. **Ein Handelstag beweist nichts.** Er zeigt nur, dass alles läuft.

## Kurz
- Alles läuft: auf dem Server `tradebot-sim` mit 5 Taktiken (Code `faa3fa1`), auf Olivers PC der Tagesziel-Bot mit 2 Taktiken. Der Live-Bot ist nirgends angefasst.
- Heute gab es 2 Papier-Trades, beide beim Tagesziel-Bot (VWAP-Rückkehr): +0,50 € (+0,05 %). Die 5 Server-Taktiken haben bis 18:30 nichts gehandelt. Die Tagesabrechnung der Tages-Taktiken um 22:20 ist nicht geholt, weil die Server-Freigabe abgelaufen war.
- Keine Taktik kommt im Backtest auch nur in die Nähe von 3 % pro Monat. Die besten liegen bei rund 0,1 % pro Monat, der S&P 500 ohne Zutun bei 0,96 %.
- Der größte Hebel sind die Kosten, nicht die Taktik. Eine Rundreise kostet rund 0,5 % des Positionswerts, davon 0,3 % FX-Gebühr.

## Je Taktik
| Taktik | Papier heute | Backtest PF | Ø Monat | Max-DD | Gates |
|---|---|---|---|---|---|
| Swing-Pullback (Live-Strategie) | 0 Trades (Marktfilter aus) | 1,38 | 0,14 % | −14,2 % | nein (Walk-Forward) |
| Donchian-55 | 0 Trades (Marktfilter aus) | 1,34 | 0,10 % | −7,1 % | nein (< 100 Trades) |
| Gap-Drift | 0 Trades bis 18:30, Abrechnung 22:20 nicht geholt | 1,45 | 0,10 % | −4,0 % | nein (< 100 Trades, Hold-out schwach) |
| IBS-Reversal | 0 Trades (Marktfilter aus) | 0,73 | −0,26 % | −28,1 % | nein, verworfen |
| ORB-RVOL (intraday) | 0 Trades, kein Signal im Fenster | 0,00 (12 Trades in 60 Tagen) | – | −2,6 % | nicht prüfbar |
| Tagesziel VWAP-Rückkehr (PC) | 2 Trades, +0,50 €, +0,05 %. Ziel +0,1 % erreicht, danach Gewinnsicherung ausgelöst | 0,12 (48 Tage) | −2,8 % je Woche | −27,0 % | nein |
| Tagesziel ORB beidseitig (PC) | 0 Trades (Start 12:40 ET, nach dem Signalfenster) | 0,05 (48 Tage) | −1,5 % je Woche | −15,1 % | nein |

Die zwei VWAP-Trades: VZ long, −1,61 € (Zeitlimit), und CRM long, +2,11 €. Brutto zusammen +10,49 €, Kosten 9,99 €. Die Kosten fressen also schon am ersten Tag 95 % des Bruttogewinns.

## Empfehlung (entschieden von Claude im Auftrag von Oliver)
1. **Alle Papier-Läufe laufen unverändert weiter**, bis rund 20 Handelstage zusammen sind (etwa Mitte Januar). Sie kosten nichts und liefern den Vergleich Papier gegen Backtest. IBS-Reversal gilt als verworfen und läuft nur als Vergleich mit. Am Code oder am Server ändert sich dafür nichts.
2. **Nicht weiter an Parametern drehen.** Keine Taktik hat vor Kosten einen klaren Vorteil, das ist kein Feinschliff-Problem.
3. **Nächster Schwerpunkt: die Kosten.** Im Taktik-Labor (PR #5) dieselben Taktiken auf EUR-Titeln ohne FX-Gebühr rechnen und mit weniger, dafür größeren Trades. Erst wenn eine Taktik dort vor und nach Kosten trägt, lohnt sich eine neue Familie.
4. **Ziel 3 % pro Monat offen ansprechen.** Das wären rund 43 % im Jahr. Nichts von dem, was wir getestet haben, zeigt dafür einen Weg innerhalb von 0,75 % Risiko. Ob das Ziel bleibt, ist eine Leitungsfrage für Dilara und Oliver, keine Entscheidung von Claude.

## Offen
- Server-Teil der Tagesabrechnung (22:20) nachholen, sobald die Server-Freigabe läuft: `python -m sim.paper report`.
- Auf dem Mac prüfen, ob der Swing-Marktfilter (aus seit 2026-10-16) erklärt, warum der Live-Bot nicht handelt (Dilara).
- Reviews PR #4, #5 und PR für `oliver/sim-tagesziel` (Dilara).
