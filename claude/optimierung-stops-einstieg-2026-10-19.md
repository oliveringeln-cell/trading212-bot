# Optimierung 19.10.2026 (Basis: claude/auswertung-journal-2026-10-19.md)

Änderungen (nicht per Backtest validiert, Live-Test mit Journal-Vergleich):
1. Einstieg: `rsi_buy_min` 45 -> 55; neue Einstellung `reclaim_entry_min_rsi` 58 (fast-EMA-Rückeroberung nur ab RSI 58, frischer Cross unverändert). Code in `app/strategy/ema_rsi_macd.py` (Neustart nötig).
2. Stops weiter: `structure_stop_min_atr` 2 -> 3, `structure_stop_max_atr` 4 -> 5, `structure_target_rr` 2.0 -> 1.5.
3. Gewinne früher sichern: `breakeven_trigger_r` 0.6 -> 0.4 (absolut etwa gleiche Kursdistanz wie vorher, da der Stop weiter ist), `atr_multiplier_sl` (Trailing) 2.0 -> 1.5.
Backups: settings.json.bak_opt1019, *.bak_reclaim. 15-Minuten-Kerzen bewusst nicht umgesetzt.
Nach ca. 20 neuen Trades Journal erneut auswerten (Gewinnquote, Ø Gewinn/Verlust, Haltedauer).
