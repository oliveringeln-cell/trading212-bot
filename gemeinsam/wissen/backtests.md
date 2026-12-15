# Backtests

Stand: 2026-12-15 · Alle Ergebnisse sind eine **Obergrenze**: Getestet wurde mit heutigen Aktienlisten (Survivorship-Bias). PF = Profit-Faktor, DD = größter Rücksetzer. Auch verworfene Varianten eintragen.

**Fazit:** Keine getestete Variante besteht die Gates (auch nicht die 5 Papier-Taktiken vom 2026-12-14). Der Vorteil der Swing-Strategie liegt fast nur in den letzten zwei, starken Börsenjahren.

| Datum | Test | Zeitraum | Ergebnis | Folge | Bericht (in `claude/`, sonst Pfad) |
|---|---|---|---|---|---|
| 2026-11-24 | Swing, EU + US | 2017–2026 | PF 1,09, +6 %, DD −16 % (DAX im selben Zeitraum +98 %) | kein belastbarer Vorteil | `backtest-swing-2026-11-24.md` |
| 2026-11-24 | Swing, nur US | 2017–2026 | PF 1,26, +12 %, DD −16 % | beste Variante, Gate knapp verfehlt | `backtest-swing-2026-11-24.md` |
| 2026-11-24 | Swing, 3 Positionen | 2017–2026 | PF 0,98, DD −28 % | verworfen | `backtest-swing-2026-11-24.md` |
| 2026-11-24 | Swing, 239 statt 89 Titel | 2017–2026 | PF 1,08, +4,8 % | verworfen | `backtest-us-universum-2026-11-24.md` |
| 2026-11-24 | Momentum-Rotation, wenig verzerrtes Universum | 2017–2026 | +3 bis +5 % pro Jahr, unter Buy & Hold | verworfen | `backtest-rotation-2026-11-24.md` |
| 2026-12-03 | Swing US, Einzeljahre | letzte 2 Jahre / 2017–2024 | PF 2,25 und 3,37 / PF 0,89 | abhängig von der Marktphase | `optimierung-jahressimulation-2026-12-03.md` |
| 2026-12-03 | `swing_max_chase_atr` 0,5 → 1,0 | wie oben | PF 3,15 und 3,62 / PF 1,00 | übernommen, Verbesserung klein und nicht abgesichert | `optimierung-jahressimulation-2026-12-03.md` |
| 2026-12-07 | Teilgewinn bei 1R, 1,5R, 2R | wie oben | weniger Gewinn in guten Jahren | verworfen | `umbau-stop-im-markt-risiko-teilgewinn-2026-12-07.md` |
| 2026-12-07 | Strengere Kostenregel | wie oben | fast keine Wirkung | verworfen | `umbau-stop-im-markt-risiko-teilgewinn-2026-12-07.md` |
| 2026-12-14 | Papier-Taktik 1: Swing-Pullback, Nachrechnung in `sim/` (1.000 €, Kosten 0,25 % je Richtung, ohne Quartalszahlen-Filter) | 2017–2026 | 163 Trades, PF 1,38, +18 %, DD −14 %, nur 50 % der Jahre positiv, Hold-out PF 3,04 | Gates verfehlt (Walk-Forward), läuft als Papier-Vergleichsbasis | `wissen/backtest-papier-taktiken-2026-12-15.md` |
| 2026-12-14 | Papier-Taktik 2: ORB-RVOL Intraday 5 Min., Variante 1 (Ausbruchs-Volumen gegen Spannen-Kerzen) | 60 Tage | 2 Trades | verworfen, zu selten | `wissen/backtest-papier-taktiken-2026-12-15.md` |
| 2026-12-14 | Papier-Taktik 2: ORB-RVOL, Variante 2 (Volumen gegen dieselbe Uhrzeit) | 2026-09-21 bis 2026-12-14 | 12 Trades, 0 Treffer, Ø −0,35R, −2,6 % | nicht prüfbar, läuft als Papier-Intraday | `wissen/backtest-papier-taktiken-2026-12-15.md` |
| 2026-12-14 | Papier-Taktik 3: Donchian-55-Breakout | 2017–2026 | 83 Trades, PF 1,34, +13 %, DD −7 %, 70 % der Jahre positiv, Hold-out PF 1,99 | Gates verfehlt (< 100 Trades), läuft als Papier | `wissen/backtest-papier-taktiken-2026-12-15.md` |
| 2026-12-14 | Papier-Taktik 4: IBS-Reversal (Mean-Reversion) | 2017–2026 | 569 Trades, PF 0,73, −27 %, DD −28 %, Kosten 482 € | verworfen, Kosten größer als der Vorteil; läuft trotzdem als Papier-Vergleich | `wissen/backtest-papier-taktiken-2026-12-15.md` |
| 2026-12-14 | Papier-Taktik 5: Gap-Drift (Gap-Momentum) | 2017–2026 | 88 Trades, PF 1,45, +13 %, DD −4 %, 90 % der Jahre positiv, Hold-out Ø +0,03R | Gates verfehlt (< 100 Trades, Hold-out), läuft als Papier | `wissen/backtest-papier-taktiken-2026-12-15.md` |
| 2026-12-15 | Taktik-Labor, erster Lauf: 5 Papier-Taktiken mit Ausführungsmodell (Verzögerung, Spread, Schwankung) statt Pauschale, dazu je 10 Zufallsläufe | 2017–2026 echt, 496 Tage Zufall | Rendite leicht besser als mit Pauschale (z. B. Swing +19,5 % statt +18,1 %), Gate-Urteile unverändert. Zufall: nur Gap-Drift in 6 von 10 Läufen positiv, Swing 4/10, Donchian 3/10, IBS 2/10, ORB 1/10 | keine neue Variante, nur neue Kostenrechnung. Modell noch nicht gegen echte Käufe geprüft | `data/lab/berichte/` (lokal), PR #5 |
| 2026-12-15 | Tagesziel-Bot: VWAP-Rückkehr long/short und ORB beidseitig, Intraday 5 Min., Tagesziel +0,1 % (1 % Risiko vor dem Ziel, 0,25 % danach, Grenze −1 %) | 2026-10-06 bis 2026-12-14 (48 Tage) | VWAP: 81 Trades, PF 0,12, −27 %, Ziel an 11 Tagen erreicht, 37 Tage im Minus. ORB: 36 Trades, PF 0,05, −15 %, Ziel an 12 Tagen, 23 im Minus. Ohne Kosten PF 0,88 / 0,67 | verworfen als Strategie, Kosten (0,5 % je Rundreise) größer als das Tagesziel. Läuft nur als Papier-Beobachtung auf Olivers PC | `wissen/papier-tagesziel-2026-12-15.md` |
