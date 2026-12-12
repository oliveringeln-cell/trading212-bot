# Feature: Swing-Strategie "Pullback im Aufwärtstrend" (19.10.2026)

## Anlass
Journal: 49 Intraday-Trades, −3,34 €. Recherche zu J Law, Martin Luk, Ross Cameron → Umbau auf Tageskerzen-Swing (Long only). Ohne Backtest umgesetzt (Wunsch der Nutzerin), nur synthetische Tests.

## Strategie
- Marktfilter: Index (EU ^GDAXI, US ^GSPC) über steigendem SMA50.
- Relative Stärke: je Markt Top 40 % (63-Tage-Rendite).
- Setup: Close > SMA50, SMA50 steigend, EMA21 > SMA50; ADR ≥ 1,5 % (US: ≥ 3 %); RSI 40–72; Pullback zur EMA9 (letzte 5 Kerzen, Tiefe ≥ 0,8 ATR); Reclaim-Kerze.
- Einstieg: Breakout über Hoch der Signalkerze (+0,05 %), Limit-Order (+0,3 %).
- Stop: unter Pullback-Tief, 0,7–2,5 ATR. Breakeven bei +1R, ATR-Chandelier 3 ATR, Trendausstieg bei Tagesschluss < EMA10, Sicherheitsziel 8R.
- Risiko 0,75 % pro Trade, max. 3 Positionen, Re-Entry-Sperre 3 Tage.
- Earnings-Filter: kein Einstieg, wenn Quartalszahlen in den nächsten 3 Kalendertagen anstehen; für offene Positionen eine Warnung pro Tag. Termine von Yahoo (`Ticker.calendar`), bei Abruffehler oder ohne Termin (z. B. ETF) keine Wirkung.

## Umsetzung
- Neu: app/strategy/swing_pullback.py, tests/test_swing.py (18 Tests), check_universe.py.
- Geändert: indicators, market_data (1d, `fetch_next_earnings`), trading212_client (known_tickers), risk_manager (Swing-Sizing inkl. FX), journal (fx_rate), config/schemas (nur neue swing_*-Keys), bot_engine (`_tick_swing`). Intraday-Code bleibt, Schalter `strategy_mode`.
- Neue Keys (Ergänzung): `swing_min_adr_pct_by_market` ({"US": 3.0}), `swing_earnings_filter_enabled` (true), `swing_earnings_block_days` (3).
- Universum: Watchlist 89 Einträge (41 EU/Xetra, 48 US), US wieder aktiv (`swing_allowed_markets: ["EU","US"]`). FX-Gebühr 0,15 % pro Leg wird in der Gebührenprüfung berücksichtigt.
- settings.json: nur neue Schlüssel ergänzt, `strategy_mode: "swing"`. Backups: *.bak_swing, *.bak_earnings.

## Bewusst nicht übernommen (gegenüber J Law / Luk / Cameron)
- Teilverkäufe bei 2R (Positionen zu klein, Gebühren), Intraday-Einstiegslogik (Tageskerzen-Basis, verzögerte Daten), Cameron-Small-Cap-Gap-and-Go.

## Offene Risiken
- Bot nicht neu gestartet → Neustart nötig (am besten ohne offene Positionen).
- Keine Stop-Orders beim Broker (60-s-Polling; Übernacht-Gaps ungeschützt).
- T212-Ticker der neuen Werte geraten → `python check_universe.py` ausführen.
- Earnings-Termine von Yahoo nicht live getestet (Parsing von `Ticker.calendar` nur mit synthetischen Tests).
- Limit-Fills, sehr kleines Konto (~87 €).
- Dashboard-Speichern der Watchlist verliert das Feld `market` (bestehendes Problem).
