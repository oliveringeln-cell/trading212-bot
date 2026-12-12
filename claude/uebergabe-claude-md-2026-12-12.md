# CLAUDE.md: Übergabe Trading-212-Bot (Stand 12.12.2026)

Repo: `github.com/oliveringeln-cell/trading212-bot` (privat). Besitzerin des Projekts: Dilara (Mac). Windows-PC gehört Oliver (GitHub-Account `oliveringeln-cell`).
Sprache mit Dilara: Deutsch, knapp, eine klare Empfehlung statt Optionenlisten. Geld-/Risikoentscheidungen trifft Dilara, Technik/Strategie-Varianten im Rahmen der Gates entscheidet Claude.

**Keine Secrets ins Repo, in Chat oder Screenshots.** Nötige Variablen stehen in `.env.example` (Trading212-API-Key/-Secret, `T212_ENVIRONMENT`, `ENABLE_LIVE_TRADING`; evtl. Twelve-Data-Key, falls genutzt). Die echte `.env` liegt nur lokal.

## 1. Ziel und Strategie

- **Ziel:** profitabler, selbstlaufender Bot (24/7, ohne manuelle Eingaben). Dilaras Wunsch: aktiv handeln, mindestens 0,5–1 % pro Tag (ehrlich: backtest-gestützt unrealistisch, im Auge behalten und ehrlich benennen).
- **Broker:** Trading212 Invest, EUR-Konto (ca. 87 €, Stand Okt.), nur Long, keine Leerverkäufe. Bruchteilaktien, Kosten: US-Titel 0,15 % FX je Richtung.
- **Aktive Strategie (`strategy_mode = swing`)**: Pullback im Aufwärtstrend auf Tageskerzen (`app/strategy/swing_pullback.py`).
  - Marktfilter: Index (EU `^GDAXI`, US `^GSPC`) über steigendem SMA50; Relative Stärke (Top 40 % nach 63-Tage-Rendite).
  - Setup: Close > SMA50, SMA50 steigend, EMA21 > SMA50, RSI 40–72, Pullback zur EMA9, Reclaim-Kerze, ADR ≥ 1,5 % (US ≥ 3 %).
  - Einstieg: Breakout über Signalkerzen-Hoch, Limit-Order. Stop unter Pullback-Tief (0,7–2,5 ATR), Breakeven bei +1R, ATR-Chandelier 3 ATR, Trendausstieg bei Tagesschluss < EMA10, Sicherheitsziel 8R.
  - Earnings-Filter: kein Einstieg 3 Tage vor Quartalszahlen (Termine von Yahoo).
  - Parameter-Änderung 03.12.: `swing_max_chase_atr` 0,5 → 1,0.
- **Alte Intraday-Strategie** (`ema_rsi_macd.py`, 5m): im Code, aber verworfen (49 Trades, −3,34 €, Erwartungswert ca. −0,10 €/Trade). Nicht reaktivieren ohne Backtest.
- **Risikoregeln (Stand 07.12., Dilaras Entscheidung):** Risiko pro Trade **0,75 %** (kurz auf 1,5 % erhöht, dann zurückgenommen, weil 15 % Drawdown ihr zu hoch ist), **Equity-Kill-Switch 10 %** vom Hoch (danach Pause bis zu ihrer Freigabe), max. 1 Position, Re-Entry-Sperre 3 Tage, Tageslimit 3 %, Cash-Puffer 1 %, Gebühren-/FX-Prüfung vor jedem Einstieg. **Mehr Risiko nur, wenn Dilara es ausdrücklich verlangt.** Vor dem Weiterarbeiten `settings.json` prüfen, ob diese Werte wirklich so stehen (`swing_risk_per_trade_pct`, `swing_max_position_pct`, Kill-Switch-Schlüssel).
- **Modus:** Live (echtes Geld, kein Demo-/Practice-Lauf, ausdrücklicher Wunsch seit 24.11.). Entscheidung 24.11.: Swing, **nur US-Aktien**, max. 1 Position. EU-Titel sollen später dazu, wenn echte Trades das rechtfertigen. Der Okt.-Stand „Live-Orders pausiert“ (`max_open_positions = 0`, `swing_max_open_positions = 0`) gilt **nicht mehr**. **Prüfe immer erst `settings.json` und `.env` (`ENABLE_LIVE_TRADING`)**, bevor du annimmst, ob gerade live gehandelt wird.

## 2. Architektur

```
app/            FastAPI-App
  main.py            Server, Endpunkte (/api/start, /api/stats, /api/stats/detail), Startup-Hook für auto_start
  bot_engine.py      Engine/Loop (_tick, _tick_swing, Intraday-Reste), Order-Pfade, Journal-Abgleich
  broker_stop.py     BrokerStopGuard: Stop-Orders im Markt (neu 07.12.)
  risk_manager.py    Positionsgröße, Trailing/Breakeven, Cash-Deckel
  indicators.py      Indikatoren, Swing-Lows, Marktstruktur
  journal.py         SQLite-Journal (data/journal.db), Kennzahlen
  market_data.py     Yahoo-Abruf (yfinance); Earnings-Termine
  trading212_client.py  T212-API (Orders, Positionen, Metadaten, Stop-Order)
  config.py / schemas.py  Defaults und Settings-Schema
  strategy/swing_pullback.py, ema_rsi_macd.py
  static/index.html  Dashboard (Dilara will es in Lila statt Pfirsich)
datahub/        eigener Daten-Prozess: SQLite data/datahub.db, Tageskerzen 10 Jahre, Marktkalender, Quellen (Yahoo, Fallback Stooq)
tests/          test_engine_paths.py (Fake-Broker), test_swing.py
run.py          Start (uvicorn), Dashboard http://127.0.0.1:8000
settings.json   Konfiguration (über 100 Schlüssel, im Repo), watchlist.json (Feld "market": "EU"/"US"), datahub.json
check_*.py, find_ticker.py   Ticker-/Universumsprüfung gegen die T212-Metadaten
```

- **Start:** Mac: `caffeinate -is python run.py` in `.venv`. Windows: `.\.venv\Scripts\Activate.ps1`, dann `python run.py`. Python 3.12, `pip install -r requirements.txt` (enthält `tzdata`, auf Windows nötig).
- **`auto_start`** (`settings.json`): `true` seit 28.09. Der Startup-Hook startet die Engine dann automatisch. Bei `false` bleibt sie `STOPPED`, bis jemand im Dashboard „Start“ drückt.
- **Datenquellen:** Yahoo/yfinance (Tageskerzen, Xetra intraday ca. 15 Min. verzögert), Positionskurse in Echtzeit von Trading212. Stooq als Fallback im Hub. **Twelve Data:** im Umbauplan als gratis US-Snapshot-Quelle vorgesehen, bezahlte Echtzeitdaten (ab ca. 99 $/Monat) waren geplant, nachdem Dilara am 24.11. Bereitschaft zur Zahlung signalisiert hat. **Ob Twelve Data inzwischen im Code angebunden ist, ist nicht verifiziert:** `grep -ri twelve app datahub` ausführen.
- **Stops:** Software-Stop plus Broker-Stop-Order (`POST /api/v0/equity/orders/stop`, GTC, ca. 0,3 % unter dem Software-Stop, Zustand in `data/broker_stops.json`, Schalter `swing_broker_stop_enabled`). Nur mit Fake-Client getestet, der **erste echte Trade ist der erste Live-Test**.
- **Geplante Agenten (Dilaras Mac/Claude-Account):** Tagesbericht (ca. 9:00) und News-Agent. Watchdog-Agent wurde auf Wunsch gelöscht.

## 3. Stand

**Fertig**
- Swing-Strategie, Earnings-, Regime-, Relative-Stärke-Filter, Tageskerzen-Datenhub (96 Symbole, 10 Jahre), Backtest-Labor (`backtest.py`, `rotation.py`).
- Echte Fill-Preise im Journal, Messfelder (MFE/MAE), Journal-Abgleich mit Broker, Fehler-Entprellung, Kill-Switch, Smoke-Tests, Dashboard-Karten für Kennzahlen.
- Broker-Stop-Orders (gebaut 07.12.).

**Backtest-Ergebnisse (heutiges Universum, also Obergrenze wegen Survivorship-Bias)**
- Swing 2017–2026, EU+US: PF 1,09, +6 % vs. DAX Buy&Hold +98 %. Nur US: PF 1,26, +12 %. Erweitertes US-Universum (239 Titel): PF 1,08, keine Verbesserung.
- Jahressimulation 03.12.: letzte 2 Jahre PF 2,25 bzw. 3,37, **2017–2024 PF 0,89–1,00**. Der Vorteil liegt fast nur im starken Aufwärtstrend (Regimeabhängigkeit, kein Beleg für dauerhaften Edge).
- Momentum-Rotation: auf verzerrungsarmen Universen +3–5 % p.a., unter Buy&Hold. Hohe Werte mit allen Aktien sind Survivorship-Bias.
- Trial-Budget (Plan: 30) ist mit ca. 36 Varianten überschritten. **Keine weiteren Parameter-Suchen ohne frischen Hold-out.**
- Teilgewinn-Varianten und strengere Kostenregel: verworfen.

**Halb fertig / ungeprüft**
- Broker-Stop live ungetestet. Bei ausgelöstem Broker-Stop nimmt der Abgleich den Stop-Preis als Exit (Journal ungenau).
- Earnings-Parsing (`Ticker.calendar`) nur mit synthetischen Tests.
- T212-Ticker der neu aufgenommenen Titel teils geraten: `python check_universe.py`.
- Tägliche Auswertung/Optimierung als automatischer Prozess: nur teilweise über die Agenten.

**Bekannte Bugs/Risiken**
- Dashboard-Speichern der Watchlist verliert das Feld `market`.
- Dashboard schreibt `settings.json` lokal, das gibt Git-Konflikte (siehe Betrieb).
- Software-Stops brauchen laufenden Bot, Gaps über Nacht und Market-Order-Stop-Slippage bleiben Restrisiko.
- Sehr kleines Konto: Mindeststückelung, Spread, Limit-Fills.

**Entscheidungen und Gründe**
- Kein Framework-Wechsel (Freqtrade/Nautilus/LEAN haben keinen T212-Adapter).
- Tageskerzen statt Intraday: Daten verzögert, Historie kurz, Literatur gegen Retail-Day-Trading.
- Kein Shorting/Inverse-ETF, kein ML/News-Signal im Handelsentscheid.
- Risiko bleibt niedrig (0,75 %, Kill 10 %), weil Dilara hohe Drawdowns nicht trägt.
- Einstellungen werden nicht mehr „nach Gefühl“ geändert, nur mit Backtest und Protokoll in `claude/`.

## 4. Git

- **Remote:** `origin = https://github.com/oliveringeln-cell/trading212-bot.git`, Branch `main`, keine weiteren Branches bekannt.
- **Gesichert gepusht:** Initialer Commit vom 27.10. (Hash `3cc3863`, 38 Dateien, Stand „Flow02, Live-Orders pausiert“). Am 30.10. von Windows erfolgreich geklont (45 Objekte).
- **Nicht verifiziert, vermutlich nur lokal auf Dilaras Mac (seit 27.10. entstanden):** `broker_stop.py` und die Änderungen an `bot_engine.py`, `trading212_client.py`, `settings.json` (u. a. `swing_max_chase_atr`, Risiko, Broker-Stop-Schalter, Kill-Switch), `backtest.py`, `rotation.py`, `config.py`/`schemas.py`. **Erster Schritt am Mac:** `git status`, `git log --oneline -5`, `git diff origin/main --stat`, dann committen und pushen.
- **Bewusst nicht im Repo (.gitignore):** `.env`, `data/` (journal.db, datahub.db, broker_stops.json, Backups), `.venv/`, `venv/`, `__pycache__/`, `*.pyc`, `*.bak*`, `.DS_Store`, `signals_output.txt`.
- **Beim „Auf GitHub legen“ fehlte/offen:**
  - Der Ordner `claude/` mit allen Notizen (Backtests, Umbauplan, Entscheidungen) war nicht im initialen Commit. Empfehlung: aufnehmen, er ist die Projekthistorie.
  - `data/datahub.db` fehlt auf Windows. Der Hub muss dort neu laufen und die Tageskerzen neu laden (Yahoo lehnt aus der Cloud lange User-Agents mit 429 ab, kurze gehen).
  - `journal.db` ist nicht synchronisiert: Windows hat eine eigene, leere Historie.
  - Token-Leck: Dilaras erstes Token (Account `dilarabitkin-glitch`) stand im Klartext in einem Terminal-Screenshot, dort in GitHub löschen. Das Repo liegt aber bei `oliveringeln-cell`. Push vom Mac braucht ein Fine-grained Token dieses Accounts (Repo `trading212-bot`, Contents: Read and write) oder eine Collaborator-Einladung für Dilaras eigenen Account.
- **Regel:** Änderungen nur am Mac, Windows nur `git pull`. `settings.json` nicht im Windows-Dashboard ändern, sonst Konflikt. Notfalls `git stash`, `git pull`, `git stash pop`.

## 5. Betrieb

- **Zuletzt aktiv:** Dilaras Mac (Terminal, live seit 24.11., US-Swing). Windows-PC (Oliver, `C:\trading212-bot`): am 30.10. geklont, `.venv` und `pip install` fertig, `.env` stand aus (per USB, nie per Git/Chat). **Ob der Windows-Bot je gestartet wurde, ist unbekannt.**
- **Zwei Instanzen auf einem Konto dürfen nie gleichzeitig laufen**, sonst doppelte Orders und kollidierende Broker-Stops. Regeln:
  1. Vor jedem Start auf dem anderen Rechner den laufenden Bot beenden (`Ctrl+C`, prüfen, dass kein Python-Prozess mehr läuft).
  2. Auf dem Rechner, der gerade **nicht** handeln soll: `ENABLE_LIVE_TRADING=false` in der lokalen `.env` und/oder `auto_start=false`.
  3. Vor Neustarts keine offene Position, wenn vermeidbar (Software-Stop läuft nur, wenn der Bot läuft; der Broker-Stop schützt zusätzlich).
  4. Empfehlung: dauerhaft **ein** Live-Rechner (Windows, 24/7), der Mac nur Entwicklung mit `ENABLE_LIVE_TRADING=false`. Das setzt Umzug der `.env` per USB, Git-Sync und eine einmalige Umschaltung (Mac aus, Windows an) voraus.
- **Windows 24/7:** Energieoptionen Ruhezustand „Nie“, aktive Zeiten für Windows Update, Autostart per Aufgabenplanung (noch nicht eingerichtet). `caffeinate` gibt es dort nicht.
- **Claude-Zugriff:** Auf dem Windows-PC ist nur ein anderer Claude-Account (Firma) angemeldet, den Dilara nicht verbinden will. Claude arbeitet über den Mac-Ordner `~/Desktop/trading212-bot`. Windows-Befehle geben Dilara/Oliver selbst in PowerShell ein. Claude kann dort nichts prüfen.
- **Vor jedem Neustart nach Code-Änderung:** `python tests/test_engine_paths.py` und `python tests/test_swing.py`.

## 6. Nächste 5 Schritte

1. **Git-Stand klären (Mac):** `git status`/`git log`/`git diff origin/main --stat`, `claude/`-Ordner und neue Dateien hinzufügen, dann pushen. Ergebnis: Repo = tatsächlicher Live-Stand. Diese Datei als `CLAUDE.md` ins Repo legen.
2. **Ist-Zustand prüfen:** `settings.json` gegen Abschnitt 1 abgleichen (Risiko 0,75 %, Kill 10 %, `auto_start`, Positionslimit, `strategy_mode`, `swing_allowed_markets` = US), Journal seit 24.11. auswerten (`/api/stats`, `/api/stats/detail`), Broker-Stop beim ersten echten Trade kontrollieren.
3. **Betriebsmodell festlegen und Betrieb absichern:** ein Live-Rechner, Entscheidung mit Dilara (Empfehlung Windows 24/7). Dann `.env` per USB, Gegen-Rechner auf `ENABLE_LIVE_TRADING=false`, Autostart, Energieoptionen, Hub-Daten auf Windows neu laden.
4. **Datenqualität klären:** Twelve-Data-Anbindung prüfen oder bauen (US-Echtzeit gratis, Bezahlfeed erst nach Rücksprache mit Dilara), Frische-Vertrag im Hub, Dashboard-Fehler (`market`-Feld, Lila-Design) beheben.
5. **Validieren statt tunen:** Walk-Forward/Hold-out für die aktuelle Konfiguration (US, 0,75 % Risiko), Live-Journal mit Backtest vergleichen (Slippage bei `max_chase 1,0`), tägliche Auswertung automatisieren. Gates aus `claude/umbau-plan-2026-10-27.md` bleiben maßgeblich (PF ≥ 1,3, ≥ 100 Trades OOS, Drawdown ≤ 25 %), und ehrlich an Dilara berichten, dass das Tagesziel 0,5–1 % damit nicht belegt ist.
