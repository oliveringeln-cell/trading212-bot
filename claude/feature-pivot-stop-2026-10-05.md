# Struktureller Stop (Pivot-Tief) mit festem 1:2-Ziel (05.10.2026)

## Anlass
Realisiertes Chance/Risiko aus 8 Trades: 1:0.28 (Win-Rate 25%). Ursache: ATR-Stops (2x ATR auf 5m) nur 0,17-0,5% unter Einstieg = Rauschen; bei US-Aktien zusätzlich 0,30% Rundtrip-Gebühr (so groß wie der ganze Stopabstand). Stichprobe klein, die meisten Trades vor dem Rauschen-Fix vom 17.09.

## Änderung
Neue Settings (Default aktiv): `structure_stop_enabled`, `structure_stop_buffer_atr` (0.5), `structure_stop_min_atr` (2.0), `structure_stop_max_atr` (4.0), `structure_target_rr` (2.0).
- Stop = letztes bestätigtes Pivot-Tief minus 0,5 ATR, Abstand begrenzt auf 2-4 ATR
- Take-Profit = 2 x tatsächlicher Stopabstand -> echtes 1:2 pro Trade
- Gebührenbewusster Mindest-Stopabstand bei FX-Trades (US): Ziel muss Rundtrip-Gebühr x fee_safety_multiplier decken, sonst würde der Fee-Check US-Einstiege verwerfen
- Fallback auf alten ATR-Modus, wenn kein Pivot-Tief vorhanden
- Trailing-Stop und Breakeven unverändert (ATR-basiert, stop_loss_mode bleibt "atr")
- max_open_positions bleibt 1 (2 Positionen bei ~89 EUR bewusst verworfen: halbe Positionsgröße, kein besserer Erwartungswert)

## Dateien
app/indicators.py (last_swing_low), app/risk_manager.py, app/bot_engine.py, app/config.py, app/schemas.py. Backups: *.bak_pivotstop

## Tests
Isolierte Tests bestanden (Pivot nah/mittel/weit, Pivot über Kurs, kein Pivot, Fee-Floor, deaktiviert = alter Modus, Sizing-Pfad). Kein Backtest mit echten Kursen möglich.

## Hinweise
- Wird erst nach Neustart aktiv.
- Rollback: `"structure_stop_enabled": false` in settings.json.
- Nach ca. 20 Trades /api/stats auswerten (Erwartungswert, tatsächliches R:R).
