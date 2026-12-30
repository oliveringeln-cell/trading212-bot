# Architektur

Stand: 2026-12-27 (Trading-212-API im Übungskonto gemessen), sonst aus Dilaras Übergabe 2026-12-12 · **Lies auch:** `fallen.md` (bekannte Bugs)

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
tests/          test_engine_paths.py (Fake-Broker), test_swing.py, test_settings_split.py, test_sim.py, test_lab.py
backtest.py, rotation.py     älteres Backtest-Labor (nur Swing)
sim/            Papier-Simulation und Taktik-Labor (Branch sim/paper bzw. oliver/sim-lab, kein Zugriff auf Broker oder .env-Schlüssel des Bots)
  paper.py              Dauerlauf auf dem Server (Dienst tradebot-sim): 5 Taktiken mit je 1.000 € virtuell, Bericht
  engine.py             Konto, Kosten, Positionsgröße, Tages-Engine (gemeinsam für Papier, Backtest, Labor)
  intraday.py           ORB-RVOL auf 5-Minuten-Kerzen
  tactics.py            Swing-Pullback (nutzt app/strategy/swing_pullback.py), Donchian-55, IBS-Reversal, Gap-Drift
  backtest.py, metrics.py   historischer Backtest, Kennzahlen, Gates
  suche/                Taktik-Suche mit Index-ETFs: python -m sim.suche daten | suche | pruefen | zufall | siegel | bericht. Regeln: suchregeln.md,
                        Berichte: taktik-suche-1.md bis -6.md. Ab Suche 3 hat jede ihr eigenes Programm (runde3.py, runde4.py, runde6.py)
  aktien/               Suche mit Einzelaktien (backtest-aktien-2026-12-27.md), gegen/: Gegenrechnungen mit eigenem Code (gegenrechnung-*.md)
  uebung/               Zeugnis für den Übungslauf: rechnet jeden Tag und jede Order nach (uebungslauf.md)
  etf_papier.py         Papierkonten der ETF-Taktiken (A, H1, D), zielgewichte.py: ihre Regeln, A und H1 dieselben wie im Bot. Einmal am Abend:
                        python -m sim.etf_papier abend (betrieb.md)
  kerzen/               Kerzen-Archiv auf Olivers PC (betrieb.md)
  lab/                  Taktik-Labor: python -m sim.lab daten | run <taktik|alle> --daten echt|zufall|beide | abgleich
    daten.py              Lader: 1-Min.-Kerzen (Alpaca IEX, Rückfall Yahoo), Tageskerzen (Datenhub oder Yahoo), EUR/USD -> data/lab/lab.db
    ausfuehrung.py/.json  Ausführungsmodell: Verzögerung, Kurs in der Minutenkerze, Spread (zur Eröffnung breiter), Schwankungsaufschlag, Broker-Stop bei Lücke zur Eröffnung
    zufall.py             Zufallsdaten: Block-Bootstrap, Phasen steigend/fallend/seitwärts, Kurssprünge, per Seed reproduzierbar
    pruefung.py           Läufe, Walk-Forward, Hold-out, Gates, Vergleichsbericht data/lab/berichte/vergleich-*.md/.csv
    taktiken.py           Schnittstelle und Verzeichnis der Taktiken (so schließt man neue an)
    abgleich.py           Ausführungsmodell gegen echte Käufe aus data/journal.db (nur auf dem Mac)
  replay/               Replay: der echte, unveränderte Bot auf alten Kursen, mit nachgebautem Trading 212, Prüfer und Störungen:
                        python -m sim.replay lauf | stoerung | vergleich | zukunft | eichung (Anleitung, Ergebnis, Fehlerliste: replay.md)
  mutation/             Mutationstests: baut kleine Fehler in Kopien ein und prüft, ob die Tests sie merken. python -m sim.mutation, siehe mutationstests.md
  generalprobe/         Generalprobe: das echte Programm in echter Zeit gegen ein nachgebautes Trading 212, mit Störungen (generalprobe.md)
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

## Trading-212-API: Felder und Pfade (geprüft 2026-12-27, Live-Konto, nur GET)
- `GET /equity/metadata/instruments`: 200, 17 332 Instrumente. Felder: `ticker`, `isin`, `name`, `shortName`, `type`, `currencyCode`, `maxOpenQuantity`, `workingScheduleId`, `addedOn`, `extendedHours`. **`minTradeQuantity` fehlt bei allen.** Folge heute: `get_min_trade_quantity()` fällt auf 1,0 zurück, der Bot kauft nur ganze Stück. Bruchteile sind aber erlaubt, siehe nächster Abschnitt. Der Fix kommt mit der Bot-Härtung (Branch `oliver/bot-haertung`).
- Alte Pfade antworten noch: `/equity/portfolio` 200, `/equity/account/cash` 200 (`blocked`, `free`, `invested`, `pieCash`, `ppl`, `result`, `total`), `/equity/account/info` 200 (`currencyCode`, `id`).
- Neue Pfade antworten: `/equity/positions` 200, `/equity/account/summary` 200 (`cash.availableToTrade`, `cash.inPies`, `cash.reservedForOrders`, `currency`, `id`, `investments.currentValue`, `.realizedProfitLoss`, `.totalCost`, `.unrealizedProfitLoss`, `totalValue`). Feldnamen der Positionen nicht ablesbar (keine Daten zum Zeitpunkt).
- EUR-ETFs auf Nasdaq-100 und S&P 500: `etf-liste.csv`. Endung `d_EQ` mit Zeitplan 166 ist Xetra (geprüft 2026-12-27 über `/equity/metadata/exchanges`), Zeitplan 75 die Borsa Italiana.
- Python von python.org auf dem Mac: HTTPS-Aufrufe mit `urllib` scheitern am Zertifikat, `SSL_CERT_FILE` auf certifi setzen.

## Trading-212-API: Orders (gemessen 2026-12-27 im Übungskonto, alle Test-Orders wieder storniert)
- **Bruchteile gehen**, auch bei Limit- und Stop-Orders. Wie viele Nachkommastellen erlaubt sind, ist je Titel verschieden: SXRVd_EQ 5, AAPL_US_EQ 4, SXR8d_EQ 4, EQQQm_EQ 4, XNASd_EQ 3. Die API sagt es nur im Fehler: HTTP 400, `quantity-precision-mismatch`, Text „invalid quantity precision N“ (N = erlaubte Stellen).
- **Mindestwert je Order: 1 €** (`min-quantity-exceeded`). Obergrenze: `max-position-quantity-exceeded`.
- **Preisgrenze:** Ein Kauf-Limit 47 % unter dem Kurs wird abgelehnt (`price-too-far`), 40 % darunter geht.
- **Verkauf ohne Bestand:** `selling-equity-not-owned`, der Text nennt den Bestand („owned: 0“).
- **Storno:** Erfolg = HTTP 200 mit leerer Antwort. Ein zweites Storno und das Lesen einer nicht mehr offenen Order geben beide 404 (`entity-not-found`). Ein 404 heißt also nur „nicht mehr offen“, nicht „storniert“: Die Order kann auch ausgeführt sein.
- **Verlauf:** Jede Zeile steckt in `{"order": {...}}`. `createdAt` ist dort auf volle Sekunden gekürzt und in UTC, in der Order-Antwort stehen Millisekunden und eine Zeitzone. Stornierte Orders erscheinen sofort als `CANCELLED`.
- **Grenzen für Aufrufe:** Limit- und Stop-Order 1 je 2 s, Liste offener Orders 1 je 5 s, Börsenzeiten 1 je 30 s, Verlauf 20 je Minute.
- **Ausgeführte Markt-Order** (erste Order des Übungs-Bots, 2026-12-30, 12:58 Uhr, SXRV an Xetra): nach 1 Sekunde ausgeführt, zum Kaufkurs der Börse, keine Gebühr. Im Depot nach höchstens 3, in der Historie nach höchstens 4 Sekunden.
- **Reihenfolge der Historie:** neueste Order zuerst (alle 11 Orders im Übungskonto, 2026-12-30).

## Trading-212-API: Order-Historie (gemessen 2026-12-28, Live-Konto, ein GET mit `sim/lab/historie_format.py` aus PR #29)
`GET /equity/history/orders?limit=50`, die letzten 50 Orders, alle vom Bot (`initiatedFrom` API), Kauf und Verkauf, Limit und Markt:
- **Eine Zeile je Order.** 50 Zeilen, 50 verschiedene Orders, keine Order mit mehreren Zeilen. Unter den 50 war keine Teilausführung zu sehen. Ob eine echte Teilausführung zwei Zeilen bekäme, bleibt damit offen.
- **`order.filledQuantity` ist die ausgeführte Gesamtmenge** und gleich `fill.quantity` (46 von 46 ausgeführten Orders).
- **Verkäufe haben ein Minus** in `order.quantity`, `order.filledQuantity` und `fill.quantity` (23 von 23). Code, der Mengen aus der Historie liest, braucht `abs()`.
- Status: `FILLED` 46, `CANCELLED` 3, `REJECTED` 1. Bei den 4 nicht ausgeführten fehlt `fill` ganz, `filledQuantity` ist 0.
- Felder je Zeile: `order.{id (int), ticker, side (BUY/SELL), type (LIMIT/MARKET), status, strategy (QUANTITY), quantity, filledQuantity, limitPrice (nur Limit), currency, extendedHours, createdAt, initiatedFrom, instrument.{ticker, isin, name, currency}}` und `fill.{id (int), type (TRADE), price, quantity, filledAt, tradingMethod, walletImpact.{currency, fxRate, netValue, realisedProfitLoss (23-mal, so oft wie Verkäufe), taxes (Liste)}}`.

## Trading-212-API: Erste ausgeführte Order im Übungskonto (gemessen 2026-12-30)
Der Bot kaufte um 12:58 Uhr SXRVd_EQ zum Marktpreis:
- **Tempo:** nach 1 Sekunde ausgeführt, nach höchstens 3 Sekunden im Depot, nach höchstens 4 in der Historie.
- **Kurs:** genau der Briefkurs von Xetra in dieser Minute (Spanne 2,6 Basispunkte). Also so, als hätte die Order wirklich an der Börse gelegen.
- **Kosten:** `walletImpact.netValue` = Kurs × Menge, also keine Gebühr. `fxRate` = 1, `taxes` = leere Liste.
- `fill.tradingMethod` = `OTC`. Ob das echte Konto genauso ausführt, ist offen.

## Stops
Software-Stop (Bot prüft alle 60 s) plus Stop-Order bei Trading 212, 0,3 % darunter, gültig bis Widerruf. Zustand in `data/broker_stops.json`, Schalter `swing_broker_stop_enabled`. Ablauf im Detail: `claude/umbau-stop-im-markt-risiko-teilgewinn-2026-12-07.md`.
