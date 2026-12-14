# Backtests

Stand: 2026-12-12 · Alle Ergebnisse sind eine **Obergrenze**: Getestet wurde mit heutigen Aktienlisten (Survivorship-Bias). PF = Profit-Faktor, DD = größter Rücksetzer. Auch verworfene Varianten eintragen.

**Fazit:** Keine getestete Variante besteht die Gates. Der Vorteil der Swing-Strategie liegt fast nur in den letzten zwei, starken Börsenjahren.

| Datum | Test | Zeitraum | Ergebnis | Folge | Bericht in `claude/` |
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
