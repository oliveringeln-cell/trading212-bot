# Trading212 Daytrading-Bot

Ein autonomer Daytrading-Bot für das **Trading212 Invest-/Stocks & Shares ISA-Konto**
(reine Aktien/ETFs, **kein CFD, kein Leerverkauf**) mit technischer Analyse,
Web-Dashboard, Risikomanagement und automatischem Trading-Journal.

## ⚠️ Wichtiger Risikohinweis

Dies ist **keine Anlageberatung** und keine Gewinngarantie. Automatisiertes
Daytrading ist mit einem **erheblichen Risiko von Kapitalverlusten** verbunden
– insbesondere bei kurzen Zeithorizonten (Scalping/Intraday). Die technische
Analyse hier ist ein Beispiel-Framework, keine geprüfte, profitable Strategie.

- Teste den Bot **immer zuerst ausgiebig im Practice-/Demo-Modus** von Trading212.
- Setze `ENABLE_LIVE_TRADING=true` erst, wenn du Strategie, Risikoeinstellungen
  und den Code vollständig verstanden und über mehrere Tage/Wochen im Demo-Konto
  beobachtet hast.
- Die Trading212-Public-API befindet sich (Stand der Recherche) in der **Beta**
  und kann sich ändern – prüfe vor dem Live-Einsatz die aktuelle Doku unter
  https://docs.trading212.com/api, insbesondere Authentifizierung, Endpunkte
  und Rate-Limits, und passe `app/trading212_client.py` bei Bedarf an.
- Niemand haftet für Verluste, die durch Nutzung, Fehler oder Ausfälle dieses
  Bots entstehen. Du trägst die volle Verantwortung für deinen Handel.

## Architektur-Überblick

```
app/
  config.py            Einstellungen (.env + settings.json/watchlist.json)
  trading212_client.py Trading212-API-Wrapper (Account, Portfolio, Orders)
  market_data.py       Kursdaten über yfinance (1m/5m/15m-Kerzen)
  indicators.py        EMA, RSI, MACD, ATR, Volumen-Spike
  strategy/            Modulare Strategien (Basisklasse + EMA/RSI/MACD-Beispiel)
  risk_manager.py       Positionsgröße, SL/TP, Daily-Drawdown-Limit
  journal.py            SQLite-Trading-Journal + CSV-Export
  bot_engine.py          Hintergrund-Loop, Zustandsmaschine, Kill-Switch
  state.py               Thread-sicherer Live-Status
  main.py                FastAPI-Backend + Dashboard-Ausliefe­rung
  static/index.html       Web-Dashboard (Tailwind + Vanilla JS)
```

Das Backend läuft als **ein** Prozess: FastAPI liefert sowohl die REST-API
als auch das HTML-Dashboard aus; die Bot-Logik läuft in einem separaten
Hintergrund-Thread, der per Dashboard gestartet/pausiert/gestoppt wird.

## Schritt-für-Schritt-Einrichtung

### 1. Voraussetzungen

- Python 3.10 oder neuer
- Ein Trading212 **Invest**- oder **Stocks & Shares ISA**-Konto (kein CFD-Konto)

### 2. Projekt einrichten

```bash
cd trading212-bot
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Trading212 API-Key erstellen

1. In der Trading212-App/Website: **Menü → Einstellungen → "API (Beta)"**
2. **"API-Key generieren"** wählen
3. Berechtigungen prüfen/auswählen, Name vergeben, ggf. IP-Beschränkung setzen
4. **API-Key UND API-Secret sofort sicher speichern** – das Secret wird nur
   einmal angezeigt!
5. Empfehlung: Zuerst einen Key für den **Practice-Modus** (Demo-Konto in der
   App aktivierbar) erzeugen und testen.

### 4. Konfigurationsdatei anlegen

```bash
cp .env.example .env
```

`.env` öffnen und ausfüllen:

```
T212_API_KEY=dein_api_key
T212_API_SECRET=dein_api_secret
T212_ENVIRONMENT=practice        # erst "live", wenn du bereit bist
ENABLE_LIVE_TRADING=false        # zusätzlicher Sicherheitsschalter
```

Der Bot spricht **nur dann** den Live-Endpunkt an, wenn **beide** Variablen
(`T212_ENVIRONMENT=live` **und** `ENABLE_LIVE_TRADING=true`) gesetzt sind.

### 5. Watchlist konfigurieren

Beim ersten Start wird automatisch `watchlist.json` aus
`watchlist.example.json` erzeugt (AAPL, MSFT, TSLA als Beispiele). Du kannst
sie vor dem Start anpassen oder später bequem im Dashboard bearbeiten:

```json
[
  {"yf_symbol": "AAPL", "t212_ticker": "AAPL_US_EQ", "name": "Apple Inc."}
]
```

- `yf_symbol`: Symbol wie es yfinance kennt (für Kursdaten/Indikatoren)
- `t212_ticker`: exakter Trading212-Ticker-Code (Format meist `SYMBOL_LAND_EQ`)

Den korrekten `t212_ticker` findest du über den Endpunkt
`GET /equity/metadata/instruments` (z.B. mit `curl`, siehe Trading212-API-Doku)
oder in der Trading212-App beim jeweiligen Instrument.

### 6. Bot starten

```bash
caffeinate -is python run.py
```

`caffeinate -is` verhindert, dass der Mac waehrend des Bot-Laufs in den Idle-/System-
Ruhezustand geht (sonst pausiert der Bot, sobald der Mac einschlaeft). Die Sperre gilt nur,
solange der Prozess laeuft, und hebt sich beim Beenden (Ctrl+C) automatisch wieder auf.
Falls `caffeinate` mal weggelassen wird, tut es auch einfach `python run.py`.

Dashboard öffnen: **http://127.0.0.1:8000**

### 7. Im Dashboard

1. Einstellungen (Risiko pro Trade, SL/TP, Daily-Drawdown-Limit, Timeframe
   etc.) prüfen/anpassen und **speichern**
2. Watchlist prüfen/anpassen und **speichern**
3. **▶ Start** klicken – der Bot beginnt, die Watchlist zyklisch zu analysieren
4. Live-Status, offene Positionen, Signale und das Journal beobachten
5. **⏸ Pause**: keine neuen Einstiege mehr, offene Positionen werden weiter
   überwacht (SL/TP greifen weiterhin)
6. **🛑 KILL-SWITCH**: stoppt den Bot sofort und verkauft alle vom Bot
   eröffneten Positionen per Market-Order. Mit der Checkbox "auch
   fremde/manuelle Positionen liquidieren" werden zusätzlich **alle** im
   Trading212-Konto vorhandenen Positionen verkauft – mit Vorsicht verwenden!

### 8. Dashboard absichern (empfohlen, sobald es nicht nur lokal läuft)

In `.env` `DASHBOARD_USERNAME` und `DASHBOARD_PASSWORD` setzen, um das
Dashboard per HTTP-Basic-Auth zu schützen. Für den Produktivbetrieb zusätzlich
einen Reverse-Proxy mit HTTPS (z.B. Caddy/nginx) davorschalten und **niemals**
direkt ungeschützt aus dem Internet erreichbar machen.

## Wie die Strategie funktioniert (Standard: `EmaRsiMacdStrategy`)

**Einstieg (nur Long, da Invest-Konto keine Shorts erlaubt):**
EMA(9) kreuzt EMA(21) nach oben **und** RSI zwischen 50–70 **und**
MACD-Histogramm positiv **und** Volumen-Spike (≥ 1,5× Durchschnitt).

**Ausstieg:** EMA-Crossover nach unten **oder** RSI ≥ 78 (überkauft) **oder**
MACD-Histogramm dreht negativ **oder** Stop-Loss/Take-Profit **oder**
Zwangsschließung X Minuten vor Börsenschluss (Daytrading-Regel, konfigurierbar).

Neue Strategien: einfach `app/strategy/base.py` (`Strategy`-Basisklasse)
implementieren und in `bot_engine.py::_get_strategy()` einhängen.

## Risikomanagement-Formel

```
Risikobetrag = Eigenkapital × (Risiko-pro-Trade-% / 100)
Stop-Distanz  = Einstiegspreis − Stop-Loss-Preis   (ATR- oder %-basiert)
Positionsgröße = min(Risikobetrag / Stop-Distanz, verfügbares_Cash / Einstiegspreis)
```

Die zweite Begrenzung durch `verfügbares_Cash` stellt sicher, dass niemals
mehr gekauft wird, als tatsächlich an Cash vorhanden ist (kein Margin-Handel
im Invest-Konto möglich).

**Daily-Drawdown-Limit:** Sinkt das Eigenkapital seit Tagesbeginn um mehr als
`daily_drawdown_limit_pct`, öffnet der Bot für den Rest des Tages keine neuen
Positionen mehr (Status `DAILY_LIMIT_HIT`). Bestehende Positionen werden
weiter mit SL/TP verwaltet. Reset erfolgt automatisch beim Tageswechsel.

## Trading-Journal

Jeder Trade wird in `data/journal.db` (SQLite) gespeichert: Ticker, Menge,
Entry-/Exit-Zeitpunkt und -Preis, P&L absolut/prozentual, Entry-/Exit-Grund.
Im Dashboard einsehbar und über **⬇ CSV-Export** exportierbar.

## Zuverlässigkeit & Benachrichtigungen

- **Timeout-Schutz beim Kursabruf:** yfinance kann bei Netzwerkproblemen den
  gesamten Prozess blockieren. Der Kursabruf läuft deshalb in einem eigenen
  Unterprozess mit hartem Zeitlimit (`market_data_timeout_seconds`, Standard
  20s) – hängt der Abruf für ein Symbol, wird er abgebrochen und die Bot-Loop
  läuft für alle anderen Symbole normal weiter.
- **Trailing-Stop** (`trailing_stop_enabled`, Standard an): Der Stop-Loss wird
  nachgezogen, sobald der Kurs über den Einstiegspreis steigt – so wird ein
  Teil des Gewinns abgesichert, statt nur den beim Einstieg fixierten SL zu
  nutzen. Bewegt sich der Kurs wieder zurück, bleibt der zuletzt erreichte
  (höhere) Stop bestehen.
- **Desktop-Benachrichtigungen** (`desktop_notifications_enabled`, nur macOS):
  Meldung + Ton bei Kauf, Verkauf, Kill-Switch-Auslösung, Erreichen des
  Daily-Drawdown-Limits und bei Fehlern. Kommen die Meldungen nicht an:
  Systemeinstellungen → Benachrichtigungen prüfen, ob Terminal/`osascript`
  erlaubt ist, und den Fokus-Modus (Mond-Symbol in der Menüleiste)
  ausschalten. Test unabhängig vom Bot:
  `osascript -e 'display notification "Test" with title "Test"'`

## Bekannte Einschränkungen

- yfinance liefert 1-Minuten-Kerzen nur für die letzten ~7 Tage, 5m/15m für
  ~60 Tage – für die hier verwendeten Indikatoren (EMA/RSI/MACD/ATR mit
  kurzen Perioden) ist das ausreichend.
- Die "Zwangsschließung vor Börsenschluss" geht von US-Handelszeiten
  (America/New_York, Schluss 16:00) aus – bei Instrumenten anderer
  Börsenplätze ggf. `bot_engine.py::_should_flatten_now()` anpassen.
- Die exakten Feldnamen der Trading212-API-Responses können sich in der
  Beta-Phase ändern; `trading212_client.py` liest Felder defensiv mit
  `.get(...)`-Fallbacks, prüfe im Zweifel gegen die aktuelle Doku.
- Kein automatisches Backtesting enthalten – vor Live-Einsatz eigene
  Historien-Analysen/Paper-Trading-Phase empfohlen.

## Lizenz / Haftungsausschluss

Dieses Projekt wird "wie besehen" ohne jegliche Gewährleistung bereitgestellt.
Nutzung auf eigenes Risiko.

## Swing-Modus (Pullback im Aufwärtstrend) – `strategy_mode: "swing"`

Seit 19.10.2026 ist der Standardmodus eine Tageskerzen-Swing-Strategie (Long only), abgeleitet von J Law, Martin Luk und Ross Cameron. Der alte Intraday-Modus bleibt im Code erhalten (`"strategy_mode": "intraday"` in settings.json).

- **Marktfilter:** Index (EU: ^GDAXI, US: ^GSPC) über steigendem SMA50, sonst keine neuen Einstiege.
- **Relative Stärke:** pro Markt nur die stärksten 40 % (63-Tage-Rendite).
- **Setup:** Trend (Close > SMA50, SMA50 steigend, EMA21 > SMA50), Pullback zur EMA9, Reclaim-Kerze; Einstieg per Breakout über das Hoch der Signalkerze, Stop unter dem Pullback-Tief (0,7–2,5 ATR).
- **Management:** Breakeven bei +1R, ATR-Chandelier-Trail (3 ATR), Trendausstieg bei Tagesschluss unter EMA10, Sicherheitsziel 8R.
- **Risiko:** 0,75 % pro Trade, max. 3 Positionen, Re-Entry-Sperre 3 Tage.
- **Universum:** Watchlist mit `market` EU/US; Märkte per `swing_allowed_markets`. Prüfen mit `python check_universe.py` (nur lesend).
- **Hinweise:** Stops werden vom Bot alle ~60 s geprüft (keine Stop-Orders beim Broker, Übernacht-Gaps ungeschützt). Nach Änderungen Bot neu starten, am besten ohne offene Positionen.
- **Tests:** `python tests/test_swing.py` (synthetische Daten, kein Netzwerk).

**Ergänzung Swing (19.10.2026):** Earnings-Filter (`swing_earnings_filter_enabled`, `swing_earnings_block_days`: kein Einstieg, wenn Quartalszahlen in den nächsten 3 Tagen anstehen; bei offenen Positionen eine Warnung pro Tag; Termine von Yahoo, bei Abruffehler ohne Wirkung) und strengere ADR-Grenze je Markt (`swing_min_adr_pct_by_market`, Standard US 3 %).

**Twelve Data (optional, US):** In `.env` `TWELVEDATA_API_KEY=...` setzen (kostenloser Basic-Plan). Dann wird jeder US-Kauf unmittelbar vorher mit dem Echtzeitkurs gegengeprüft, und Twelve Data springt ein, wenn Yahoo für ein US-Symbol ausfällt oder veraltet ist. Limits: `twelvedata_daily_budget` (700/Tag), `twelvedata_max_per_minute` (7). Ohne Key arbeitet der Bot nur mit Yahoo. Xetra-Werte nutzen immer nur Yahoo.
