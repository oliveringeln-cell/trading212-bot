# Umbau-Plan Flow02 (27.10.2026)

Status: **Plan, noch kein Umbau.** Grundlage: Code-Lektüre des Live-Ordners (`~/Desktop/trading212-bot`), Journal-Abfrage, Recherche. Archiv des Altstands: `~/Desktop/trading212-bot-ARCHIV-2026-10-27-swing-v1`.

## 0. Kurzfassung

1. **Das Datenproblem ist real, aber Daten sind nur das halbe Problem.** Yahoo liefert Xetra ~15 Min verzögert, ruft pro Symbol einen eigenen Prozess auf (Tick ~60–75 s bei 50 Symbolen) und ist inoffiziell. Echtzeit für Xetra kostet ab ~99 $/Monat (Twelve Data Pro) oder braucht einen Broker-Wechsel (IBKR). Bei 87 € Kapital kommt beides nicht in Frage.
2. **Konsequenz:** Signale auf **Tageskerzen** (Daten: Jahrzehnte, gratis, Verzögerung egal), Einstieg per **Limit-Order**, Schutz per **Broker-Stop** (T212-API bietet Stop-Orders). Dafür bauen wir einen eigenen **Daten-Hub** mit selbst gewähltem Takt.
3. **Größte Lücke ist nicht die Strategie, sondern fehlende Validierung.** 49 Intraday-Trades: −3,34 € (Journal), echter Erwartungswert zuletzt ≈ −0,10 €/Trade. Die Swing-Strategie (19.10. gebaut) hat laut Journal **noch keinen einzigen Trade** gemacht und wurde nie gebacktestet. Das Archiv ist also „letzter Stand“, nicht „bewährter Stand“.
4. **Kein Framework-Wechsel.** Freqtrade, NautilusTrader und LEAN haben (in den geprüften Quellen) keinen Trading212-Adapter. Wir übernehmen Ideen, nicht Code.
5. **Reihenfolge:** erst Daten-Hub + Backtest-Labor, dann Strategien, dann Ausführung, dann Shadow-Test, dann Live mit Gates. Kein Parameter wird mehr „nach Gefühl“ geändert.

## 1. Ausgangslage (Fakten aus Code und Journal)

| Punkt | Befund |
|---|---|
| Code | `app/` 3.744 Zeilen, davon `bot_engine.py` 1.401 (Intraday und Swing verwoben, Orders, Journal, Abgleich in einer Klasse) |
| Settings | über 100 Schlüssel, viele aus Einzel-Anpassungen der letzten 6 Wochen |
| Journal | 49 Trades (15.09.–16.10.), alle Intraday, Summe −3,34 €; #27–49 laut Kontoauszug: 5 Gewinner, Ø +0,05 €, Ø −0,16 € |
| Swing | `strategy_mode = swing` seit 19.10., Journal endet 16.10. → 0 Swing-Trades, 0 Backtests, nur 18 synthetische Tests |
| Offene Positionen | keine (alle 49 Trades geschlossen) |
| Daten | Yahoo (yfinance): Xetra ~15 Min verzögert; je Abruf ein eigener Prozess; 5-Min-Historie nur ~60 Tage → Intraday-Backtest praktisch unmöglich |
| Stops | nur Software-Stops, Bot-Polling 60 s; bei Bot-Ausfall/Neustart/Übernacht-Gap ungeschützt |
| Konto | ~87 €, 1–3 Stück pro Position, US-Titel zusätzlich 0,15 % FX je Richtung |
| Das Gute | robuster Loop, Broker-Abgleich des Journals, Gebührenbewusstsein, echte Fill-Preise, Messfelder (MFE/MAE), Smoke-Tests, Dashboard |

## 2. Datenproblem und Daten-Hub

### Diagnose
1. **Verzögerung:** Yahoo-Xetra ~15 Min. Für Tageskerzen irrelevant, für 5-Min-Signale fatal.
2. **Takt:** `fetch_candles` startet je Symbol einen neuen Prozess; Zyklusdauer hängt von Yahoo ab, nicht von uns. Kein Frische-Vertrag (wie alt darf ein Wert sein?).
3. **Verlässlichkeit:** Yahoo ist inoffiziell; der Endpunkt `/v7/finance/quote` liefert laut Community seit Januar 2026 401, beobachtetes Limit ca. 2 Anfragen/Sekunde.
4. **Historie:** Intraday nur ~60 Tage, Tagesdaten viele Jahre.

### Bezahlte Echtzeit-Optionen (bewusst NICHT jetzt)
| Option | Kosten / Haken |
|---|---|
| Twelve Data, EU-Echtzeit | Pro-Plan ab 99 $/Monat (individual bis 229 $), laut Dritt-Quelle zusätzlich Daten-Add-on; Cboe Europe, nicht Xetra selbst; Basic (gratis): nur US in Echtzeit, 800 Credits/Tag |
| EODHD | ab ~20 $/Monat, EU-Echtzeit nur im teuren Paket |
| IBKR Xetra-Daten | Datenpaket im niedrigen €-Bereich/Monat, aber nur mit IBKR-Konto; Mindestkapital für Datenabos laut IBKR-Seite 500 USD |
| Finnhub gratis | Echtzeit nur US |
| Scraping Tradegate/L&S/gettex | rechtlich grau (ToS), nicht empfohlen |

Eine Datenflat von 99 $ = mehr als das gesamte Kapital pro Monat. Neu bewerten ab ca. 5–10 k€. (Hinweis: Dilara hat am 24.11. Bereitschaft zu einem Bezahlfeed signalisiert, siehe CLAUDE.md.)

### Lösung: Daten-Hub (eigener Prozess im Projekt, `datahub/`)
**Warum eigener Prozess:** yfinance kann Prozesse blockieren (steht schon im Code-Kommentar); der Bot bleibt unabhängig. **Warum im Projekt:** Backtest und Live nutzen denselben Datenspeicher → Parität.

- **Speicher:** SQLite (WAL). Jede Zeile trägt `source`, `asof`, `fetched_at`, `delay_min`.
- **Takt frei einstellbar** (`datahub.json`):

| Job | Standardtakt | Quelle |
|---|---|---|
| Tageskerzen EU | täglich nach Xetra-Schluss (ca. 17:50 MEZ) | Yahoo als Batch-Download, Fallback Stooq |
| Tageskerzen US | täglich ca. 22:15 MEZ | wie oben |
| Positionskurse (offene Trades) | 30–60 s | Trading212 `/positions` (Echtzeit, Limit 1/s) |
| Kandidaten-Snapshot (nur scharfe Setups) | 5 Min im Einstiegsfenster | EU: Yahoo (Verzögerung markiert); US: Twelve Data gratis (Budget) |
| Earnings-Kalender | täglich | Yahoo |
| Instrumenten-/Ticker-Check | wöchentlich | T212 `/metadata/instruments` |
| Health | 1 Min | Alter je Quelle, Fehlerquote → Dashboard + Push |

- **Frische-Vertrag:** Konsumenten bekommen `(Wert, Alter, Quelle)`; Strategien lehnen zu alte Werte ab, statt still zu handeln.
- **Nebenprodukt:** Der Hub archiviert 5-Min-Daten ab heute selbst → in 6 Monaten eigene Intraday-Historie für spätere Forschung.
- **Batch statt Einzelabrufe:** ein Download für die ganze Watchlist, unter der Rate-Grenze, mit Circuit Breaker pro Quelle.

## 3. Schritt 1: Evaluation (unser Tool + 3 weitere)

### Unser Tool (Stärken/Schwächen)
- **Stärken:** Broker-Abgleich, Gebühren/FX bewusst, echte Fill-Preise, Messfelder, Smoke-Tests, Kill-Switch, Earnings-/Regime-/Relative-Stärke-Filter im Swing-Modus.
- **Schwächen:** (1) keine Validierung, jede Änderung war ein ungetesteter Versuch, (2) Daten (s. o.), (3) Software-Stops, (4) Monolith, (5) Settings-Wildwuchs, (6) Universum von Hand geraten, T212-Ticker teils unverifiziert, (7) Journal kennt nur Einzeltrades (keine Equity-Kurve, keine Zuordnung zu Strategie/Config-Version).

### Freqtrade (Open Source, Python)
- Krypto-Bot (Börsen über CCXT), kein Aktien-/T212-Adapter.
- Stark: gleiche Strategieklasse für Backtest/Dry-Run/Live; `backtesting` mit Gebühren; `hyperopt`; **`lookahead-analysis` und `recursive-analysis`** (prüft Look-ahead-Fehler); Protections (Cooldown, StoplossGuard, MaxDrawdown); Edge-Positionsgrößen; Stoploss-on-Exchange; WebUI/Telegram.
- Übernehmen: Look-ahead-Test, Protections, Dry-Run-Denken, Gebühren im Backtest. Nicht übernehmen: Hyperopt unkontrolliert (Overfitting-Falle, s. Abschnitt 5).

### NautilusTrader (Open Source, Rust-Kern + Python)
- Event-getriebene Engine, **identischer Strategiecode in Backtest und Live**, nanosekunden-genaue Daten, Risk Engine als eigene Schicht, OCO/OTO-Orders. Adapter u. a. Interactive Brokers, Databento, Krypto-Börsen; kein T212. LGPL-3.0, noch häufige Breaking Changes.
- Übernehmen: Risk-Engine als separates Gate **vor** jeder Order, Parität Backtest/Live, Contingency-Orders (bei T212 selbst emuliert). Nicht übernehmen: Gesamtsystem (Overkill, Adapter fehlt).

### QuantConnect LEAN (Open Source Engine + Cloud, C#/Python)
- Profi-Plattform. **Algorithm Framework** trennt 5 Module: Universe Selection → Alpha → Portfolio Construction → Risk Management → Execution. Realistische Fee-/Slippage-/Broker-Modelle, Research-Notebooks. Broker u. a. IB; in den geprüften Quellen kein Trading212-Adapter.
- Übernehmen: **diese Fünfteilung als Zielarchitektur** (heute sind alle fünf in `bot_engine.py` vermischt), Fee-/Slippage-Modelle, Universe-Filter nach Liquidität.

### Weitere (nur gestreift)
vectorbt (schnelle Vektor-Backtests), backtesting.py, Backtrader (event-getrieben), ManifoldBT (Rust, Lookahead-Erkennung, Walk-Forward in Pro). Als Hilfsbibliothek denkbar, nicht nötig.

### Fazit
Kein Wechsel: ein T212-Adapter plus Einarbeitung kostet mehr als ein schlanker eigener Backtester, der unseren Strategiecode (`evaluate(df)` ist bereits eine reine Funktion) direkt wiederverwendet.

## 4. Schritt 2: Was rausfliegt, was ersetzt wird

| Raus / ersetzen | Warum | Neu |
|---|---|---|
| **Intraday-Strategie (5m EMA/RSI/MACD, ADX, Struktur-Stops, Limit-Retry-Logik)** | Datenbasis zu schwach (15 Min Delay, 60 Tage Historie), −3,34 € in 49 Trades, Literatur gegen Retail-Intraday | Tageskerzen-Strategien |
| **`market_data.py` (Einzelabruf-Prozesse)** | Takt von Yahoo bestimmt, kein Frische-Vertrag | Daten-Hub |
| **Software-Stops** | Bot-Ausfall/Gap = ungeschützt | Broker-Stop-Orders (GTC), täglich nachgezogen |
| **Monolith `bot_engine.py`** | Strategie, Risiko, Orders, Journal vermischt | 5 Module (Universe, Signal, Sizing/Portfolio, Risk-Gate, Execution) |
| **100+ Settings in einer Datei** | Wildwuchs, keine Nachvollziehbarkeit | je Strategie eine versionierte Config (Pydantic), Config-Hash im Journal |
| **Handverlesenes Universum (89, teils geratene Ticker)** | Survivorship/Zufall, Ticker-Risiko | Liquiditätsfilter aus T212-Instrumenten + Hub-Daten, geprüfte Ticker |
| **Parameteränderung nach Gefühl** | Overfitting ohne Messung | Backtest-Labor mit Gates |
| **Journal nur je Trade** | keine Auswertung auf Portfolioebene | Equity-Kurve, Zuordnung je Strategie/Config |

**Bleibt:** T212-Client, Journal-Abgleich, Gebührenlogik, Messfelder, Notifications, Dashboard-Hülle, Smoke-Test-Harness, Kill-Switch, Earnings-/Regime-Filter.

**Neu dazu (Strategie-Slots mit eigenem Kapitalanteil, „Champion/Challenger“):**
- **A: Trend-Pullback-Swing** (bestehende `swing_pullback.py`, erst Backtest).
- **B: Momentum-Rotation** (Cross-Sectional Momentum auf liquiden EU-Werten und EUR-ETFs, wöchentlich bis monatlich, geringe Umschlagshäufigkeit).
- **C: Kurzfrist-Mean-Reversion im Aufwärtstrend** (RSI-2 o. ä.) nur als Test; Evidenz gemischt, kostenanfällig.
Nur was die Gates besteht, bekommt Live-Kapital.

## 5. Schritt 3: Was es dazu schon gibt (Recherche)

**a) Evidenz zur Strategiewahl**
- Chague/De-Losso/Giovannetti (2020, Brasilien, Futures): 97 % der Day-Trader, die >300 Tage durchhielten, verloren Geld; kein Lerneffekt. Passt zu unserem Intraday-Ergebnis.
- Momentum in Europa (Aktien 1992–2019, Thesis Uni Vaasa): Dual Momentum schlägt reines Cross-Sectional/Time-Series-Momentum, aber Momentum-Crashes bleiben. Time-Series-Momentum auf Europa-Indizes 2000–2020 (Heliyon 2023) besser als Buy-and-Hold in Mean-Variance-Terms.
- Kosten: Hochumschlag-Momentum verliert nach Kosten (Lesmond et al., zitiert in Thesis Mulder); Kurzfrist-Momentum bei liquiden Großwerten überlebt Kosten (Medhat/Schmeling); Mean-Reversion-Strategien scheitern oft an Transaktionskosten (Moon et al. 2019).
→ Konsequenz: niedriger Umschlag, liquide Titel, Kosten explizit modellieren.

**b) Overfitting (kritisch für uns)**
Bailey/López de Prado: Bei 5 Jahren Daten sind mehr als ~45 getestete Konfigurationen fast sicher genug, um In-Sample-Sharpe 1 bei Out-of-Sample-Sharpe 0 zu erzeugen. Wir haben seit September schon >10 Runden nach Gefühl angepasst. → **Trial-Budget, Hold-out, Deflated Sharpe, Walk-Forward.**

**c) Backtest-Werkzeuge:** Eigene schlanke Event-Schleife auf Tagesdaten (Vorteil: unser `evaluate(df)` wiederverwendbar); Konzepte von Freqtrade (Lookahead-/Recursive-Analyse) und LEAN (Fee-/Slippage-Modell). Bibliotheken wie vectorbt nur für schnelle Parameter-Scans.

**d) Ausführung:** Die T212-API listet Endpunkte für Market-, Limit-, **Stop**- und Stop-Limit-Orders; Drittquellen nennen Limit/Stop-Orders mit 1 Anfrage/2 s, Positionen 1/s, History 6/min. Die offizielle Doku widerspricht sich (Hinweis „nur Market in Live“), unsere Limit-Orders liefen aber live. → Stop-Order live erst in Demo, dann mit 1 Stück prüfen.

**e) Daten:** siehe Abschnitt 2 (Preise, Grenzen, Fallbacks wie Stooq).

**f) Survivorship-Bias-Hinweis:** Yahoo hat keine „Index-Mitglieder zum damaligen Zeitpunkt“. Ein Backtest auf dem heutigen Universum ist eine **Obergrenze**; Ergebnisse werden mit Abschlag gelesen.

## 6. Schritt 4: Alt vs. Neu

| Bereich | Alt (Archiv) | Neu (Flow02) |
|---|---|---|
| Strategie | Intraday 5m (live getestet, negativ) + Swing (ungetestet) | Mehrere Tageskerzen-Strategien, jede gebacktestet und validiert |
| Daten | Yahoo, ~15 Min Delay, Einzelabrufe, kein Frische-Vertrag | Daten-Hub: eigener Takt, Batch, Fallbacks, Frische-Vertrag, eigenes Archiv |
| Validierung | keine | Backtest, Walk-Forward, Hold-out, Look-ahead-Test, Trial-Register |
| Stops | Software, 60 s | Broker-Stop-Orders (GTC) |
| Einstieg | Limit mit 20 s Timeout | Limit (Tages-Gültigkeit), Trigger aus Tageskerze |
| Risiko | 1 % je Trade, Tageslimit 3 % | Risiko-Gate als eigene Schicht, Equity-Kill-Switch, Positionslimits je Slot |
| Struktur | Monolith 1.400 Zeilen | 5 Module + Plugin-Strategien |
| Config | 100+ Keys flach | versionierte Config je Strategie, Hash im Journal |
| Auswertung | Einzeltrades | Equity-Kurve, Attribution, Wochenbericht, Daten-Health |
| Ausfallrisiko | Mac schläft/Netz weg = ungeschützt | Broker-Stops schützen weiter |
| Kosten | 0 € | 0 € (kein bezahlter Datenfeed) |
| Aufwand | – | hoch, aber in prüfbaren Phasen |

## 7. Schritt 5: Optimierter Plan

### Änderungen gegenüber dem ersten Entwurf (aus Schritt 1–3)
1. **Labor vor Ausführung.** Ohne Backtest wüssten wir nicht, ob Broker-Stops etc. überhaupt eine tragfähige Strategie schützen.
2. **Trial-Budget:** max. 30 Konfigurationen je Strategie-Familie, jede wird im Register protokolliert (Overfitting-Falle).
3. **Hold-out:** die letzten 12 Monate der Daten bleiben unberührt bis Phase 5.
4. **Hub v1 klein:** Tagesbatch, Health, Positionskurse, Cache. Intraday-Snapshots nur minimal (Trigger-Bestätigung).
5. **Kein Framework-Wechsel, kein Bezahl-Feed, kein VPS** (4 €/Monat wären ~5 % des Kapitals pro Monat), kein ML/News-Signal, kein Shorting/Inverse-ETF vorerst.
6. **Backtest bildet 87 € ab** (Mindest-Stückelung, Cash-Deckel) **und 1.000 €** → beantwortet die Einzahlungsfrage mit Zahlen.
7. **Kostenmodell aus echten Fills kalibriert:** Signal-Preis vs. Fill aus den 49 Journal-Trades; Annahme zunächst 0,10 % Rundtrip EU, +0,30 % FX für US.
8. **Shadow-Modus während des Umbaus:** Bot läuft ohne Orders, protokolliert Signale → kostenlose Vorwärtsdaten.

### Phasen
| Phase | Inhalt | Ergebnis / Abnahme |
|---|---|---|
| 0 | Live-Orders pausieren (Shadow), Baseline sichern | `ENABLE_LIVE_TRADING=false` im Live-Ordner, Signale laufen weiter |
| 1 | Daten-Hub v1 + 10 Jahre Tagesdaten (Universum, Indizes, EUR-ETFs) | Hub läuft, Health-Karte im Dashboard, Lücken dokumentiert |
| 2 | Backtest-Labor: Event-Schleife, Kostenmodell, Look-ahead-Test, Walk-Forward, Trial-Register; **Champion v0 = bestehende Swing-Strategie** | Bericht: taugt Swing-v1 überhaupt? |
| 3 | Challenger (Momentum-Rotation, Pullback-Varianten, ggf. Kurzfrist-Reversal) im Budget | Rangliste nach Gates |
| 4 | Ausführung: Broker-Stop (erst Demo), Limit-Entry, tägliches Nachziehen, Risiko-Gate, Equity-Kill-Switch, Modul-Split | Smoke-Tests grün, Stop in Demo verifiziert |
| 5 | Shadow/Demo-Vorwärtstest ≥ 4 Wochen + Hold-out-Test | Verhalten ≈ Backtest (Fills, Slippage) |
| 6 | Live mit Gates, Kapital stufenweise, Wochenbericht | nur Slots, die alle Gates bestehen |
| 7 | Aufräumen: Intraday-Code entfernen, Doku, Config-Migration | Archiv bleibt Notfall-Rückfall |

### Gates (vorab festgelegt, nicht nachträglich verschiebbar)
| Gate | Schwelle |
|---|---|
| Backtest nach Kosten, Out-of-Sample | Profit-Faktor ≥ 1,3; ≥ 100 Trades OOS; Max-Drawdown ≤ 25 % |
| Stabilität | ≥ 60 % der Walk-Forward-Fenster positiv; Nachbar-Parameter ähnlich (Plateau statt Spitze) |
| Overfitting | Deflated/Probabilistic Sharpe ≥ 0,9 unter Berücksichtigung der Trial-Zahl |
| Hold-out (12 Monate) | Ergebnis nicht schlechter als 50 % des OOS-Werts, Vorzeichen positiv |
| Shadow/Demo ≥ 4 Wochen | Fills/Slippage innerhalb Kostenmodell, keine Daten-/Order-Fehler |
| Live | Start mit kleinem Risiko; Kill bei −20 % vom Equity-Hoch |

### „Aggressiv“: wo und wie
- **Aggressiv in der Methodik:** radikaler Umbau, mehrere Strategien parallel im Wettbewerb, Konzentration auf 1–3 beste Positionen, Risiko je Trade nach bestandenem Gate bis 1,5 %.
- **Nicht aggressiv bei Kosten/Frequenz:** kein Intraday, keine Hebel, kein Shorting, keine bezahlten Feeds.
- **Harte Leitplanke:** Equity-Kill-Switch −20 % vom Hoch (≈ −17 €), danach Pause bis zu deiner Freigabe.

### Entscheidungsrechte im Experiment
- **Ich entscheide allein:** Code, Architektur, Recherche, Strategie-Varianten im Rahmen von Trial-Budget und Gates, Konfig im Backtest/Shadow, Reihenfolge der Phasen.
- **Du entscheidest (Geld/Risiko):** Live an/aus, Risikolimits und Kill-Schwelle, neue Märkte/Instrumentenarten, Einzahlungen, Ausgaben für Daten/Server, Löschen von Daten.
- **Entscheidungsprotokoll:** jede wesentliche Entscheidung mit Begründung und vorab definiertem Erfolgskriterium in `claude/entscheidungen-*.md`.

### Risiken / ehrliche Grenzen
- Bei 87 € ist der absolute Gewinn klein; der Wert liegt im validierten System. Kosten (Spread, FX) bleiben relativ hoch.
- Backtest-Obergrenze durch Survivorship-Bias; Validierung schützt vor Selbsttäuschung, garantiert aber keine Gewinne.
- Stop-Orders garantieren keinen Fill zum Stop-Preis (Gap).
- T212-Stop-Orders live noch ungeprüft; Dokumentation widersprüchlich.
- Yahoo bleibt inoffiziell; Fallbacks und Cache mindern, beseitigen das Risiko nicht.

## 8. Offene Entscheidungen (mit Empfehlung)
1. **Live-Orders während des Umbaus pausieren (Shadow)?** Empfehlung: **ja.** Grund: Swing nie getestet, bisher −3,34 € Intraday, Signale lassen sich kostenlos mitprotokollieren.
2. **„Aggressiv“ wie oben definiert, inkl. Kill-Switch −20 %?** Empfehlung: **ja.** Alternativ enger (−15 %) oder weiter (−30 %).
3. **EUR-ETFs (Xetra) als Teil des Universums erlauben?** Empfehlung: **ja** – keine FX-Gebühr, liquide, gut für Momentum-Rotation.
4. **Kein bezahlter Datenfeed, kein Server bis Gates bestanden?** Empfehlung: **ja.**

## Quellen
- [Twelve Data – Preise](https://twelvedata.com/pricing), [Börsen/Abdeckung](https://twelvedata.com/exchanges), [März-2026-Update](https://twelvedata.com/news/march-2026-updates), [EU-Daten-FAQ](https://support.twelvedata.com/en/articles/12656239-european-equities-market-data)
- [Stock-API-Vergleich (DEV)](https://dev.to/kevin_menesesgonzlez/how-to-choose-the-best-stock-api-in-2026-1674), [EODHD](https://eodhd.com/)
- [Trading212 API – Orders](https://docs.trading212.com/api/orders), [Doku Equity Orders](https://docs.trading212.com/api/equity-orders), [Rate Limits (Drittquelle)](https://financialexpertclass.com/?p=13080)
- [IBKR Marktdaten](https://interactivebrokers.com/en/index.php?f=14193), [IBKR Xetra-Gebühren](https://ibkb.interactivebrokers.com/nl/article/1852)
- [Freqtrade (PyPI)](https://pypi.org/project/freqtrade/), [Freqtrade Backtesting-Doku](https://codeclimate.com/github/freqtrade/freqtrade/docs/backtesting.md/source), [CCXT vs Freqtrade](https://docs.ccxt.com/docs/comparisons/ccxt-vs-freqtrade)
- [NautilusTrader (PyPI)](https://pypi.org/project/nautilus-trader/1.207.0/), [LEAN Algorithm Framework](https://www.quantconnect.com/docs/v2/writing-algorithms/algorithm-framework/overview)
- [Chague et al., Day Trading for a Living?](https://papers.ssrn.com/sol3/papers....act_id%3D3423101) (SSRN 3423101)
- [Bailey et al., Probability of Backtest Overfitting](https://papers.ssrn.com/abstract=2326253), [Deflated Sharpe Ratio](https://papers.ssrn.com/abstract=2460551), [Zusammenfassung CXO](https://www.cxoadvisory.com/big-ideas/insidiousness-of-overfitting-investment-strategies-via-iterative-backtests)
- [Time-Series Momentum Europa (Heliyon 2023)](https://pmc.ncbi.nlm.nih.gov/articles/PMC9879792), [Dual/Triple Momentum Europa (Uni Vaasa)](https://osuva.uwasa.fi/handle/10024/13024), [Short-term Momentum (Medhat/Schmeling)](https://repec.cepr.org/repec/cpr/ceprdp/DP15857.pdf), [Mean-Reversion-Strategien (Moon et al.)](https://arxiv.org/abs/1909.04327)
- [Yahoo-Endpunkte/Limits 2026 (Community-Doku)](https://docs.rs/crate/digdigdig3/latest/source/src/l1/free/yahoo/README.md)
