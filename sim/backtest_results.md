# Backtest Papier-Taktiken (2026-12-14)

Zeitraum Tages-Taktiken 2017-01-01 bis 2026-12-11, Hold-out ab 2025-12-11. Universum 48 US-Titel aus `watchlist.json`. Kosten: FX 0,15 % + Slippage 0,10 % je Richtung. Start 1.000 €, 0,75 % Risiko, höchstens 1 Position, höchstens 40 % des Kontos je Position.
**Survivorship-Bias: heutige Titel, Werte sind eine Obergrenze.**

| Taktik | Zeitraum | Trades | Treffer | PF | Ø R | Rendite | Ø Monat | Max-DD | WF-Jahre positiv | Hold-out (PF / Ø R) | Gates |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Swing-Pullback (Live-Strategie) | 2017-01-01 bis 2026-12-11 | 163 | 31 % | 1,38 | 0,14 | 18,1 % | 0,14 % | -14,2 % | 50 % | 3,04 / 0,70 | nicht bestanden |
| Donchian-55-Breakout | 2017-01-01 bis 2026-12-11 | 83 | 35 % | 1,34 | 0,22 | 13,3 % | 0,10 % | -7,1 % | 70 % | 1,99 / 0,54 | nicht bestanden |
| IBS-Reversal (Mean-Reversion) | 2017-01-01 bis 2026-12-11 | 569 | 51 % | 0,73 | -0,07 | -27,0 % | -0,26 % | -28,1 % | 10 % | 0,71 / -0,08 | nicht bestanden |
| Gap-Drift (Gap-Momentum) | 2017-01-01 bis 2026-12-11 | 88 | 48 % | 1,45 | 0,18 | 13,2 % | 0,10 % | -4,0 % | 90 % | 1,15 / 0,03 | nicht bestanden |
| ORB-RVOL (Intraday 5 Min.) | 2026-09-21 bis 2026-12-14 | 12 | 0 % | 0,00 | -0,35 | -2,6 % | -0,94 % | -2,6 % | – | – | nicht prüfbar (60 Tage) |

Vergleich S&P 500 Buy & Hold im selben Zeitraum: 213,0 % (Ø 0,96 % pro Monat, ohne Dividenden).
Gates: PF ≥ 1,3, ≥ 100 Trades, DD ≤ 25 %, ≥ 60 % der Jahre positiv, Hold-out positiv mit ≥ 50 % des Ø R davor. Nachbar-Parameter nicht geprüft. Ziel der Organisation: 3 % pro Monat.
