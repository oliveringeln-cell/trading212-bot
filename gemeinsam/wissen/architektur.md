# Architektur

Stand: 2026-12-15 (Simulation und Labor ergänzt), sonst aus Dilaras Übergabe 2026-12-12 · **Lies auch:** `fallen.md` (bekannte Bugs)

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
  trading212_client.py  Trading-212-API (Orders, Positionen, Metadaten, Stop-Order), kennt alte und neue Pfade
  state_file.py         Merk-Dateien in data/ unteilbar schreiben, „fehlt“ und „kaputt“ unterscheiden
  config.py, schemas.py Standardwerte und Einstellungs-Schema
  strategy/             swing_pullback.py (aktiv), ema_rsi_macd.py (verworfen)
  static/index.html     Dashboard
datahub/        Eigener Daten-Prozess: data/datahub.db, 10 Jahre Tageskerzen, Marktkalender (Yahoo, Rückfall Stooq)
tests/          test_engine_paths.py (Fake-Broker), test_swing.py, test_settings_split.py, test_sim.py, test_lab.py
  test_ablaeufe.py      ganze Abläufe: Absturz, Neustart, Netzausfall, Kill-Switch. Dazu test_haertung.py, test_doppelte_orders.py
  test_trading212_api.py    was Trading 212 wirklich antwortet (gemessen 2026-12-27), test_marktdaten_prozess.py: Kursabruf
  nachbau_t212.py       nachgebautes Trading 212 mit virtueller Uhr, für neue Tests von Abläufen. fake_broker.py: einfacher Ersatz
backtest.py, rotation.py     älteres Backtest-Labor (nur Swing)
sim/            Papier-Simulation und Taktik-Labor (Branch sim/paper bzw. oliver/sim-lab, kein Zugriff auf Broker oder .env-Schlüssel des Bots)
  paper.py              Dauerlauf auf dem Server (Dienst tradebot-sim): 5 Taktiken mit je 1.000 € virtuell, Bericht
  engine.py             Konto, Kosten, Positionsgröße, Tages-Engine (gemeinsam für Papier, Backtest, Labor)
  intraday.py           ORB-RVOL auf 5-Minuten-Kerzen
  tactics.py            Swing-Pullback (nutzt app/strategy/swing_pullback.py), Donchian-55, IBS-Reversal, Gap-Drift
  backtest.py, metrics.py   historischer Backtest, Kennzahlen, Gates
  lab/                  Taktik-Labor: python -m sim.lab daten | run <taktik|alle> --daten echt|zufall|beide | abgleich
    daten.py              Lader: 1-Min.-Kerzen (Alpaca IEX, Rückfall Yahoo), Tageskerzen (Datenhub oder Yahoo), EUR/USD -> data/lab/lab.db
    ausfuehrung.py/.json  Ausführungsmodell: Verzögerung, Kurs in der Minutenkerze, Spread (zur Eröffnung breiter), Schwankungsaufschlag, Broker-Stop bei Lücke zur Eröffnung
    zufall.py             Zufallsdaten: Block-Bootstrap, Phasen steigend/fallend/seitwärts, Kurssprünge, per Seed reproduzierbar
    pruefung.py           Läufe, Walk-Forward, Hold-out, Gates, Vergleichsbericht data/lab/berichte/vergleich-*.md/.csv
    taktiken.py           Schnittstelle und Verzeichnis der Taktiken (so schließt man neue an)
    abgleich.py           Ausführungsmodell gegen echte Käufe aus data/journal.db (nur auf dem Mac)
run.py          Start, Dashboard auf http://127.0.0.1:8000
settings.json (gemeinsam), settings.local.json (je Rechner, nicht im Repo), watchlist.json ("market": "EU"/"US"), datahub.json
settings_trennen.py  einmaliger Umstieg auf settings.local.json, zeigt sonst die wirksamen Werte
check_*.py, find_ticker.py   Prüfung von Tickern und Universum gegen Trading 212
```

## Datenquellen
- **Yahoo:** Tageskerzen. Xetra-Kurse untertags rund 15 Minuten verzögert, inoffizielle Schnittstelle.
- **Trading 212:** Positionskurse in Echtzeit.
- **Alpaca Market Data (nur Taktik-Labor):** 1-Minuten-Kerzen, kostenloser IEX-Feed (nur Umsätze der Börse IEX: Kurse passen, Volumen klein). Schlüssel `ALPACA_API_KEY_ID` / `ALPACA_API_SECRET_KEY` in der lokalen `.env`, wird nur von `sim/lab/daten.py` gelesen. Entscheidung Oliver 2026-12-15. Ohne Schlüssel Rückfall Yahoo: 1 Minute nur rund 30 Tage, 5 Minuten 60 Tage.
- **Twelve Data:** im Code angebunden (geprüft 2026-12-12), aber nur aktiv mit `TWELVEDATA_API_KEY` in der `.env`. Prüft US-Käufe gegen den Echtzeitkurs und springt bei Yahoo-Ausfall ein. Ob auf dem Mac ein Schlüssel gesetzt ist, ist offen.

## Trading-212-API: Grenzen (geprüft 2026-12-18)
- Orders laufen nur in der Hauptwährung (EUR). USD-Guthaben im Konto ist über die API nicht nutzbar, also zahlt jede US-Aktie die FX-Gebühr (0,15 % je Richtung). Quelle und Lösungswege: `research-videos-2026-12-18.md`.
- Order-Anfragen sind nicht idempotent (siehe `fallen.md`). Kein Einstieg mit angehängtem Stop oder Ziel.

## Stops
Software-Stop (Bot prüft alle 60 s) plus Stop-Order bei Trading 212, 0,3 % darunter, gültig bis Widerruf. Zustand in `data/broker_stops.json`, Schalter `swing_broker_stop_enabled`. Ablauf im Detail: `claude/umbau-stop-im-markt-risiko-teilgewinn-2026-12-07.md`.
