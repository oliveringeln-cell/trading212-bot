# Optimierung Trade-Häufigkeit (14.09.2026)

## Ausgangslage
- Konto: Trading212 Invest, **live** (ENABLE_LIVE_TRADING=true), Kontostand ~91,43 €
- Nur Long möglich (Invest-Konto, kein Leerverkauf) → Downtrend-Gewinn technisch nicht umsetzbar; Alternative wäre ein inverses ETF als normales Long-Symbol (noch nicht umgesetzt, erst prüfen ob im Trading212-Aktien/ETF-Segment handelbar).
- Bei AAPL/MSFT-Kursniveau bestimmt der Cash-Cap (nicht risk_per_trade_pct) die Positionsgröße → nur Bruchteilaktien möglich.
- Bewusste Entscheidung der Nutzerin: `max_open_positions` bleibt bei 1, Timeframe bleibt 5 Minuten (wegen kleinem Kontostand) — beides vorerst NICHT anfassen.

## Umgesetzte Änderungen
1. **app/strategy/ema_rsi_macd.py**: BUY-Bedingung von starrem 4x-AND (EMA-Cross + RSI-Band + MACD>0 + Volumen-Spike alle gleichzeitig) auf Scoring geändert: EMA-Cross + RSI-Band bleiben Pflicht, MACD ODER Volumen-Spike reicht als Bestätigung (statt beide). Backup: `ema_rsi_macd.py.bak`.
2. **settings.json** + **app/config.py** (DEFAULT_SETTINGS): `rsi_buy_min` 50 → 45, `volume_spike_factor` 1.5 → 1.3. Backups: `settings.json.bak`, `config.py.bak`.
3. **watchlist.json**: 5 liquide, tendenziell günstigere US-Titel ergänzt (F, INTC, SOFI, PFE, CSCO) — Ziel: mehr Signalchancen ohne `max_open_positions` zu erhöhen, da ohnehin nur 1 Position gleichzeitig offen sein kann. Backup: `watchlist.json.bak`.

## Offene Punkte / nächste Schritte
- Code-Änderung (Punkt 1) braucht Neustart des Bot-Prozesses, um zu greifen (settings.json/watchlist.json werden dagegen live neu eingelesen).
- Empfehlung: Änderungen erst kurz in `T212_ENVIRONMENT=practice` beobachten, bevor live weiterläuft (steht auch so in der README) — noch nicht umgesetzt.
- Vor dem nächsten Live-Lauf prüfen, ob F/INTC/SOFI/PFE/CSCO im eigenen Trading212-Konto tatsächlich handelbar sind (Ticker-Suffix `_US_EQ` nach bestehendem Muster angenommen, nicht einzeln verifiziert).
- Inverses ETF für Downtrend-Szenario: noch nicht recherchiert/umgesetzt.
