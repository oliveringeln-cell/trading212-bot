# Fix: Strategie feuerte auf Rauschen statt echten Trends (Verlustserie)

## Anlass
Trading-Journal zeigte fast durchgängig kleine Verlust-Trades, alle per "Stop-Loss ausgelöst" nach wenigen Minuten bis ~40 Minuten. Nutzerin: "durch das Rauschen macht man gerade nur minus."

## Ursache (3 Faktoren, zusammenwirkend)
1. **EMA-Crossover ohne Mindestabstand**: Die Bedingung war reines `ema_fast > ema_slow` – bereits ein Crossover von 0,00–0,03% (z.B. BASd_EQ: 52.19 vs 52.19, DBKd_EQ: 33.57 vs 33.56) zählte als vollwertiges Kaufsignal. Statistisches Rauschen, kein Trend.
2. **Bestätigung zu lax**: Eine frühere Optimierung (09/2026) hatte die Bestätigungslogik von "MACD-Histogramm UND Volumen-Spike" auf "MACD-Histogramm ODER Volumen-Spike" gelockert – mehr Signale, aber deutlich schwächere.
3. **Stop-Loss zu eng für 5-Minuten-Rauschen**: `atr_multiplier_sl = 1.5` gab kaum Puffer gegen normale Kursschwankungen auf dem 5m-Timeframe.

Kombination: schwaches Signal + enger Stop = fast garantierter Stop-Loss bei der nächsten kleinen Gegenbewegung.

## Umgesetzte Änderungen
- **`app/strategy/ema_rsi_macd.py`**: Neuer Mindestabstand für Crossover via neuem Setting `ema_cross_min_margin_pct` (Default 0,05%). Bullish-Cross zählt erst, wenn `ema_fast > ema_slow * (1 + margin)`; analog für bearish. Bestätigung zurück auf UND (`macd_ok and volume_ok`).
- **`app/config.py` / `settings.json`**: `atr_multiplier_sl` von 1,5 auf 2,0 angehoben (mehr Puffer gegen Rauschen, R:R bleibt bei TP=5×ATR mit ca. 28,6% nötiger Gewinnrate zum Breakeven statt vorher 23,1% – bewusster Kompromiss, von Nutzerin bestätigt statt 3×ATR, das ~37,5% Gewinnrate gebraucht hätte). Neues Setting `ema_cross_min_margin_pct = 0.05` ergänzt.

## Verifiziert
- `python3 -m py_compile app/strategy/ema_rsi_macd.py` und `app/config.py` → OK
- Isolierter Logiktest mit den tatsächlichen Rauschen-Beispielen aus dem Journal: BASd_EQ (0,00% Abstand) und DBKd_EQ (0,03%) werden mit dem neuen Filter korrekt als Rauschen erkannt und nicht mehr gehandelt; ein klarer Crossover (0,2% Abstand) feuert weiterhin.
- Backups: `app/strategy/ema_rsi_macd.py.bak2`, `app/config.py.bak2`, `settings.json.bak2`

## Offene Punkte / nächste Schritte
- Bot-Neustart nötig, damit die Änderungen greifen.
- Auswirkung beobachten: weniger, aber hoffentlich verlässlichere Signale. Falls jetzt zu wenige Trades kommen, `ema_cross_min_margin_pct` wieder etwas senken; falls Rauschen-Stops weiter auffallen, `atr_multiplier_sl` auf 2,5–3,0 anheben (reiner Zahlendreher).
- Größere strukturelle Punkte weiterhin offen (siehe `bewertung-strategie-ideen-2026-09-16.md`): Backtest, KPI-Tracking, Limit- statt Market-Orders.
