# Backtest Papier-Taktiken (2026-12-18)

Zeitraum Tages-Taktiken 2017-01-01 bis 2026-12-17, Hold-out ab 2025-12-17. Universum 48 US-Titel aus `watchlist.json`. Kosten: FX 0,15 % + Slippage 0,10 % je Richtung. Start 1.000 €, 0,75 % Risiko, höchstens 1 Position, höchstens 40 % des Kontos je Position.
**Survivorship-Bias: heutige Titel, Werte sind eine Obergrenze.**

| Taktik | Zeitraum | Trades | Treffer | PF | Ø R | Rendite | Ø Monat | Max-DD | WF-Jahre positiv | Hold-out (PF / Ø R) | Gates |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Swing-Pullback (Live-Strategie) | 2017-01-01 bis 2026-12-17 | 163 | 31 % | 1,38 | 0,14 | 18,1 % | 0,14 % | -14,2 % | 50 % | 3,70 / 0,82 | nicht bestanden |
| Donchian-55-Breakout | 2017-01-01 bis 2026-12-17 | 85 | 35 % | 1,31 | 0,20 | 12,2 % | 0,10 % | -7,1 % | 60 % | 1,99 / 0,54 | nicht bestanden |
| IBS-Reversal (Mean-Reversion) | 2017-01-01 bis 2026-12-17 | 569 | 51 % | 0,73 | -0,07 | -27,0 % | -0,26 % | -28,1 % | 10 % | 0,71 / -0,08 | nicht bestanden |
| Gap-Drift (Gap-Momentum) | 2017-01-01 bis 2026-12-17 | 88 | 48 % | 1,45 | 0,18 | 13,2 % | 0,10 % | -4,0 % | 90 % | 1,15 / 0,03 | nicht bestanden |
| ORB-RVOL (Intraday 5 Min.) | 2026-09-25 bis 2026-12-18 | 15 | 20 % | 0,66 | -0,11 | -0,9 % | -0,33 % | -2,6 % | – | – | nicht prüfbar (60 Tage) |

Vergleich S&P 500 Buy & Hold im selben Zeitraum: 218,7 % (Ø 0,97 % pro Monat, ohne Dividenden).
Gates: PF ≥ 1,3, ≥ 100 Trades, DD ≤ 25 %, ≥ 60 % der Jahre positiv, Hold-out positiv mit ≥ 50 % des Ø R davor. Nachbar-Parameter nicht geprüft. Ziel der Organisation: 3 % pro Monat.
