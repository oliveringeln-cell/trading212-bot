# Bewertung externer Strategie-/Taktik-Ideen (16.09.2026, code-verifiziert)

Ausgangslage: Liste von 7 Kategorien externer Vorschläge (Risikomanagement, Signale, News-KI, Backtesting, Multi-Asset/Korrelation, Ausführungslogik, Quantitative Überwachung). Erste Version dieser Bewertung basierte nur auf den Projekt-Docs; diese Version ist gegen den tatsächlichen Code geprüft (risk_manager.py, bot_engine.py, indicators.py, strategy/ema_rsi_macd.py, trading212_client.py, journal.py, config.py, settings.json — Ordner `/Users/dilarasmacbookpro/Downloads/trading212-bot`).

Kontext: Trading212 Invest-Konto, live, `max_open_positions = 1` (Code-Default in config.py ist 3!), 5-Min-Timeframe, nur Long.

## Status pro Kategorie

**1. Risikomanagement & Positionsgrößen — vollständig umgesetzt**
- ATR-Positionsgröße: implementiert (Quantity = risk_amount / ATR-Stop-Distanz → konstantes Euro-Risiko unabhängig von Volatilität).
- Prozentuale Risikogrenze: implementiert, `risk_per_trade_pct = 1.0`.
- Circuit Breaker −3 % Tagesverlust: implementiert (`daily_drawdown_limit_pct = 3.0`, Status `DAILY_LIMIT`, stoppt automatisch neue Einstiege, Notification).

**2. Handelsstrategie & Signale**
- Trendfolge-Einstieg: EMA9/21-Crossover + RSI-Band (45–70) Pflicht, MACD-Hist ODER Volumen-Spike als Bestätigung. Kein explizites N-Tage-Hoch-Kriterium (optional ergänzbar).
- ATR-Stop-Loss: implementiert (`atr_multiplier_sl = 1.5`).
- Trailing-Stop: implementiert (`trailing_stop_enabled = true`), zieht kontinuierlich nach (strenger als "Break-Even ab +2%").
- Take-Profit: fix bei 5× ATR (`atr_multiplier_tp = 5.0`), kein zu enger Deckel.

**3. Nachrichten-KI**: bestätigt nicht vorhanden (requirements.txt ohne Sentiment/News-Library).

**4. Backtesting & Validierung**: bestätigt nicht vorhanden. `check_signals.py` ist nur eine Live-Diagnose für den aktuellen Handelstag, kein historischer Backtest/Out-of-Sample-Test.

**5. Multi-Asset-Universum & Korrelation**
- Watchlist: 6 Titel (AAPL, MSFT, F, INTC, PFE, CSCO), nicht 20–50.
- Korrelations-Sperre: strukturell irrelevant bei `max_open_positions = 1`. Achtung: Code-Default in `config.py` (`DEFAULT_SETTINGS`) steht auf `3` — falls `settings.json` je zurückgesetzt wird, würde Korrelationsrisiko real werden.
- Liquiditätsfilter: informell über manuelle Titelauswahl, kein automatischer Spread-/Volumen-Schwellenwert.

**6. Ausführungslogik**
- Limit- vs. Market-Order: **Gap** — `trading212_client.py` hat `place_limit_order`, aber `bot_engine.py` nutzt für Entry und Exit ausschließlich `place_market_order`.
- Reconnect-Handling: kein dediziertes Session-Management, aber pragmatisch robust (Retry mit Backoff bei 429/HTTP-Fehlern + äußere Loop fängt alle Fehler ab und läuft im nächsten Tick weiter).
- Orphaned-Order-Cleanup: bestätigt nicht vorhanden. Aktuell niedriges Risiko (nur Market-Orders), wird relevant sobald Limit-Orders eingeführt werden.

**7. Quantitative Überwachung**
- KPIs (Sharpe, Profit Factor, Max Drawdown): nicht berechnet, aber alle Rohdaten (`pnl_abs`, `pnl_pct` pro Trade) liegen im SQLite-Journal — reine Auswertungsfunktion fehlt.
- Indikator-Werte im Trade-Log: nur als Freitext in `entry_reason`, keine strukturierten Spalten (rsi/macd_hist/atr) in der `trades`-Tabelle.
- Walk-Forward-Reoptimierung: nicht vorhanden.

## Empfohlene Prioritäten (aktualisiert, code-verifiziert)
1. KPI-Auswertung (Profit Factor, Max Drawdown, Win-Rate) aus bestehendem Journal ergänzen.
2. Backtest-Skript vor weiteren Parameteranpassungen.
3. Entry auf Limit-Order umstellen (Client-Funktion existiert bereits).
4. Strukturierte Indikator-Spalten in der `trades`-Tabelle statt Freitext.
5. Orphaned-Order-Cleanup beim Bot-Start — erst nötig sobald Punkt 3 umgesetzt ist.

Zurückgestellt (passen nicht zur aktuellen Kontogröße/Konfiguration): Korrelations-Sperre, 20–50-Titel-Scanning, News-KI, Smart Order Routing insgesamt.

## Hinweis zur vorherigen Version
Die erste Fassung dieser Bewertung (ohne Code-Zugriff) hatte Kategorie 1 (Risikomanagement) fälschlich als größtenteils fehlend eingestuft. Nach Code-Prüfung: Kategorie 1 ist bereits vollständig umgesetzt, inkl. automatischem Circuit Breaker. Diese Fassung ersetzt die vorherige.
