# Einstiegs-Modus "trend_follow" (05.10.2026)

## Problem
Seit 17.09. kein Trade. Ursache: Einstieg verlangte einen EMA-Crossover exakt in der letzten 5-Min-Kerze UND RSI 45-70 UND MACD>0 UND Volumen-Spike UND Kurs > EMA100 UND höheres Tief. Die Kombination ist so selten, dass selbst bei 50 Symbolen kaum je alles gleichzeitig zutrifft.

## Änderung
Neues Setting `entry_mode` (Default `trend_follow`, alter Modus `crossover` bleibt wählbar):
- Zustand statt Ereignis: EMA-fast > EMA-slow (+Margin) UND (Cross vor <= `entry_cross_lookback_bars` (6) Kerzen ODER Kurs erobert EMA-fast nach Rücksetzer zurück)
- MACD-Hist > 0, RSI im Zielbereich, Trendfilter (Kurs > EMA100) und Marktstruktur (höheres Tief) bleiben Pflicht
- Volumen-Spike nur noch optional (`entry_require_volume_spike` = false)
- Exits, Stop-Loss, Breakeven, Trailing, Drawdown-Limit, max 1 Position, 1% Risiko: unverändert

## Dateien
app/strategy/ema_rsi_macd.py, app/config.py (DEFAULT_SETTINGS), app/schemas.py. Backups: *.bak_entrymode

## Tests
Synthetische Fälle bestanden (Cross vor 3 Kerzen -> BUY, alter Trend ohne Trigger -> HOLD, Reclaim -> BUY, unter EMA100 / RSI 75 / MACD negativ -> HOLD, Volumen-Pflicht an/aus). Kein Backtest mit echten Daten möglich (Sandbox erreicht Yahoo nicht).

## Hinweise
- Strategie-Code wird erst nach Neustart des Bots aktiv (Settings/Watchlist laden dagegen live).
- Frühere KPI: 8 Trades, Win-Rate 25%, Erwartungswert negativ -> mehr Trades heißt nicht automatisch profitabel. Nach ~20 Trades mit neuem Modus Kennzahlen (/api/stats) neu bewerten.
- Rollback: in settings.json `"entry_mode": "crossover"`.
