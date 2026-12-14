# Architektur

Stand: 2026-12-12, aus Dilaras Übergabe · **Lies auch:** `fallen.md` (bekannte Bugs)

```
app/            FastAPI-App
  main.py               Server, Endpunkte (/api/start, /api/stats, /api/stats/detail), auto_start, Log data/bot.log
  bot_engine.py         Engine/Loop (_tick, _tick_swing), Order-Pfade, Journal-Abgleich, Kill-Switch
  broker_stop.py        BrokerStopGuard: Stop-Orders im Markt (seit 2026-12-07)
  risk_manager.py       Positionsgröße, Trailing/Breakeven, Cash-Deckel
  indicators.py         Indikatoren, Swing-Lows, Marktstruktur
  journal.py            SQLite-Journal (data/journal.db), Kennzahlen
  market_data.py        Yahoo (yfinance), Twelve Data, Earnings-Termine
  notifications.py      Meldungen (macOS), zusätzlich data/notifications.jsonl
  trading212_client.py  Trading-212-API (Orders, Positionen, Metadaten, Stop-Order)
  config.py, schemas.py Standardwerte und Einstellungs-Schema
  strategy/             swing_pullback.py (aktiv), ema_rsi_macd.py (verworfen)
  static/index.html     Dashboard
datahub/        Eigener Daten-Prozess: data/datahub.db, 10 Jahre Tageskerzen, Marktkalender (Yahoo, Rückfall Stooq)
tests/          test_engine_paths.py (Fake-Broker), test_swing.py, test_settings_split.py
backtest.py, rotation.py     Backtest-Labor
run.py          Start, Dashboard auf http://127.0.0.1:8000
settings.json (gemeinsam), settings.local.json (je Rechner, nicht im Repo), watchlist.json ("market": "EU"/"US"), datahub.json
settings_trennen.py  einmaliger Umstieg auf settings.local.json, zeigt sonst die wirksamen Werte
check_*.py, find_ticker.py   Prüfung von Tickern und Universum gegen Trading 212
```

## Datenquellen
- **Yahoo:** Tageskerzen. Xetra-Kurse untertags rund 15 Minuten verzögert, inoffizielle Schnittstelle.
- **Trading 212:** Positionskurse in Echtzeit.
- **Twelve Data:** im Code angebunden (geprüft 2026-12-12), aber nur aktiv mit `TWELVEDATA_API_KEY` in der `.env`. Prüft US-Käufe gegen den Echtzeitkurs und springt bei Yahoo-Ausfall ein. Ob auf dem Mac ein Schlüssel gesetzt ist, ist offen.

## Stops
Software-Stop (Bot prüft alle 60 s) plus Stop-Order bei Trading 212, 0,3 % darunter, gültig bis Widerruf. Zustand in `data/broker_stops.json`, Schalter `swing_broker_stop_enabled`. Ablauf im Detail: `claude/umbau-stop-im-markt-risiko-teilgewinn-2026-12-07.md`.
