# Änderungen 05.10.2026 (nachmittags): MACD-Ausstieg, Ziel auf echten Kaufpreis, Breakeven 0,6R

## Analyse (11 Trades, 2 Gewinner, -1,73 €)
- Kursziel nie erreicht (0 von 11). 8x Stop, 2x Zwangs-Exit, 1x MACD-Ausstieg. Haltedauer im Median ca. 27 min.
- Trade 10 (DBK): MACD-Ausstieg bei -0,11 € obwohl Stop weit weg -> Rücksetzer verkauft.
- Trade 11 (VOW3): Limit-Kauf am Limit (68,02 statt Signal 67,92); Stop/Ziel hingen am Signalkurs -> reales Verhältnis nur ca. 1:1,1.
- Entscheidung Dilara: KEINE Sperre nach Stop-Loss (Rücksetzer können Teil eines Trends sein). Uhrzeit-Fenster zurückgestellt bis Backtest-Daten.

## Umgesetzt (Backups *.bak_rebase, *.bak_macdexit, settings.json.bak_be)
1. `_rebase_target()` in bot_engine.py: Ziel wird nach dem Kauf vom echten Kaufpreis neu berechnet, geplantes Chance/Risiko (z.B. 1:2) bleibt erhalten.
2. Strategie: MACD-Ausstieg nur noch, wenn Kurs unter EMA21 (slow) liegt (`macd_exit_requires_trend_break`, Standard True; False = alte Regel).
3. Setting `breakeven_trigger_r` 1.0 -> 0.6 (Stop wird früher auf Einstieg+0,15 % gezogen). Trailing bleibt bei 2 ATR (bewusst nicht enger, damit Rücksetzer nicht ausstoppen; eine Änderung nach der anderen, damit Wirkung messbar bleibt).
4. Tests: `tests/test_engine_paths.py` Tests 10-11 ergänzt (alle 11 grün).

## Offen
- Neustart nötig (Python-Änderungen). Breakeven-Setting wirkt sofort.
- Backtest-Skript für Mac (Yahoo ~60 Tage 5m) zum Prüfen von Stop/Trailing/Uhrzeit/Entry-Varianten.
- Vor Einzahlung größerer Beträge: Backtest + ca. 20 Live-Trades nach Kosten prüfen.
