# Offene Aufgaben

Stand: 2026-12-27 · Gegliedert nach den Abteilungen aus `organisation.md`, Wichtigste je Abteilung oben. Erledigtes mit Datum nach unten unter „Erledigt“. Ideen ohne Auftrag gehören nach `vorschlaege.md`.
Quelle der ersten Liste: Dilaras Übergabe (`claude/uebergabe-claude-md-2026-12-12.md`) und die Server-Einrichtung vom 2026-12-12.

## Leitung
- [x] Leitungsvorlage „Ziel 3 % pro Monat“ als Übergabe an Dilara: ohne Hebel bisher nichts über rund 1,2 % pro Monat, Möglichkeiten und eine Empfehlung (Gameplan, Aufgabe 7) (Erledigt 2026-12-18, Oliver, Übergabe `uebergaben/offen/2026-12-19-oliver-an-dilara-ziel-3-prozent.md`)
- [x] Skill „Ideen verteilen“ nach den sechs Abteilungen, `aufgaben.md` und `vorschlaege.md` nach Abteilungen gliedern (Erledigt 2026-12-27, Oliver, PR #3)

## Strategie
- [ ] **Suche Einzelaktien** (C5 Momentum 12-1 mit Mitgliedern zum Stichtag, C6 geringe Schwankung / Nähe 52-Wochen-Hoch) nach `wissen/suchregeln.md`, Code `sim/aktien/` (in Arbeit: Dilaras Claude, Branch dilara/aktien-suche)
- [ ] **Gegenrechnung H1** unabhängig (Auftrag B4 aus `uebergaben/offen/2026-12-27-oliver-an-dilara-arbeitsteilung.md`), Code `sim/gegen/`, Ergebnis `wissen/gegenrechnung-h1.md` (Dilaras Claude, PR #13, wartet auf Merge)
- [x] **Fakten aus der Trading-212-API** (A2) (Erledigt 2026-12-27, Dilaras Claude: `minTradeQuantity` fehlt überall, alle Pfade 200, `wissen/architektur.md`, `wissen/etf-liste.csv`)
- [x] Hypothese H1 „Index-Trend in Dritteln“ (S&P 500, Nasdaq-100, je ein Drittel über SMA50/150/200, Regel aus Video `wissen/video-uJOXkz3qgw8.md`), vorab fest, Kosten wie EUR-ETF und 0,5 %, gegen Halten. Nur wenn die Kosten-Schwelle das nahelegt (Gameplan, Aufgabe 4) (Erledigt 2026-12-18, Oliver, PR #7, Bericht `wissen/backtest-kostenschwelle-2026-12-19.md`)
- [x] Hypothese H2 „Dip-Kauf am Index“ (IBS-Regel auf Index-ETF, ohne Hebel), wie H1 (Gameplan, Aufgabe 5) (Erledigt 2026-12-18, Oliver, PR #7, Bericht `wissen/backtest-kostenschwelle-2026-12-19.md`)
- [ ] Hypothesen aus dem Research-Tag ins Taktik-Labor, nach H1/H2: Turn-of-the-Month auf S&P-500-ETF (Rang 1), SMA200 mit ±4 %-Band, IBS < 0,1 / > 0,9 auf Nasdaq-100-ETF. Regeln in `wissen/research-videos-2026-12-18.md`, vorab fest, mit 0,1 % und 0,5 % Kosten. Exit 1R-Stufen und Pullback-Filter erst mit frischem Hold-out (Variantenlimit Swing)

## Simulation
- [ ] **Historische Simulation des echten Bots („Replay“)** (Auftrag Oliver 2026-12-27: „ein simulations enviroment, das nicht an live gebunden ist, sondern auf historischen daten simuliert“): Der unveränderte Bot-Code (`app/bot_engine.py`) läuft mit künstlicher Uhr und nachgebautem Broker über alte Kurse. Prüft Taktik und Code zusammen, auch mit eingebauten Störungen (Timeout, Neustart, abgelehnte Order). Fertig, wenn mehrere Jahre ohne Regelbruch durchlaufen, der Vergleich mit dem Tages-Backtest erklärt ist und der Bericht in `wissen/` steht. (in Arbeit: Oliver, COS-Thread, Branch oliver/replay)
- [ ] **Taktik-Suche „simulieren – mutieren“** (Auftrag Oliver 2026-12-27, läuft dauerhaft): Taktiken automatisch verändern, auf alten Kursen testen, nur was Lern-, Prüf- und versiegelten Zeitraum übersteht, kommt in den Papierhandel. Jeder Versuch wird gezählt, dieselbe Suche läuft zum Vergleich auf Zufallsdaten. (in Arbeit: Oliver, COS-Thread, Branch oliver/suche)
- [ ] **H1 „Nasdaq-100 in Dritteln“ als Papierlauf** auf dem Server (von Dilara am 2026-12-18 als Papier erlaubt), mit Kursen eines EUR-ETF statt des Index. (in Arbeit: Oliver, COS-Thread, Branch oliver/h1-papier) · 2026-12-27: fertig gebaut, PR #10, in Prüfung. Nachrechnung mit EUR-ETF und ab 1990: `wissen/h1-nachrechnung-2026-12-27.md`.
- [ ] Papier-Simulation: 5 Taktiken parallel ohne echtes Geld auf dem Server, Bericht am 2026-12-15 (in Arbeit: Oliver, Thread „Head of Simulation“, Branch sim/paper) · 2026-12-15 01:15: Server läuft auf `faa3fa1` mit 5 Taktiken (Swing-Pullback, Donchian-55, IBS-Reversal, Gap-Drift, ORB-RVOL), `report` funktioniert, noch 0 Trades. Drei Taktiken melden „S&P 500 unter dem Trend, keine Einstiege“ (möglicher Hinweis, warum auch der Live-Bot nicht handelt, ungeprüft). · 2026-12-15 18:30: `tradebot` und `tradebot-sim` aktiv, Server weiter auf `faa3fa1`, 0 Trades. ORB-RVOL hatte im heutigen Einstiegsfenster kein Signal. · 2026-12-15 22:30: Bericht erster Handelstag in `wissen/papier-simulation-2026-12-15.md`. Server-Taktiken 0 Trades bis 18:30 (Abrechnung 22:20 nicht geholt, Freigabe abgelaufen), Tagesziel-VWAP 2 Trades +0,05 %. Alle Läufe weiter bis rund 20 Handelstage.
  - Stand 2026-12-14: 5 Taktiken (Swing-Pullback, ORB-RVOL intraday, Donchian-55, IBS-Reversal, Gap-Drift) auf `sim/paper` gepusht, Tests grün, Backtests gelaufen (`wissen/backtest-papier-taktiken-2026-12-15.md`). Keine besteht die Gates. Bericht: `python -m sim.paper report`. Offen: Review von PR #4 durch Dilara, Papier gegen Backtest vergleichen. · 2026-12-18: PR gemergt nach Prüf-Agent auf Olivers Ja (#6, #4, #5 → `main` `46822cb`, Tests grün). Fix-PR für Befunde der Prüfung beim Head of Simulation: erledigt 2026-12-19 in PR #7 (Basis jetzt `main`; Donchian-Ausstieg, Kauf-Stop, Preisgrenze, Stop-Suche ab Kauf, Bewertung mit Spread).
- [ ] Taktik-Labor (Testumgebung für Taktiken, Auftrag Oliver 2026-12-15) (in Arbeit: Oliver, Thread „Head of Simulation“, Branch oliver/sim-lab, PR #5). Stand 2026-12-15: Daten-Lader, Ausführungsmodell, Zufallsdaten, Prüfrahmen gebaut, alle 5 Taktiken auf echten und Zufallsdaten durchgerechnet, Tests grün. Befehl `python -m sim.lab run alle --daten beide`, Bericht in `data/lab/berichte/`. Offen: Review von PR #5 durch Dilara (nach PR #4); volle 3 Monate 1-Minuten-Kerzen erst mit Alpaca-Schlüssel (bisher Yahoo: 1 Minute ab 2026-11-16). · 2026-12-18: PR gemergt nach Prüf-Agent auf Olivers Ja (#6, #4, #5 → `main` `46822cb`, Tests grün). Fix-PR für Befunde der Prüfung beim Head of Simulation.
- [ ] Oliver: kostenloses Alpaca-Konto anlegen (Paper-Schlüssel reicht), `ALPACA_API_KEY_ID` und `ALPACA_API_SECRET_KEY` in die lokale `.env` (nur Olivers PC), dann `python -m sim.lab daten`. Anfrage per Eingabekarte am 2026-12-15 lief ohne Antwort ab.
- [ ] Ausführungsmodell gegen echte Käufe einstellen: auf Dilaras Mac `python -m sim.lab abgleich` (liest `data/journal.db` nur), Vorschlag für Verzögerung und Aufschlag prüfen und mit Begründung in `sim/lab/ausfuehrung.json` eintragen. Sinnvoll erst ab rund 20 echten Trades. Einstiegspunkt `sim/lab/abgleich.py`, ungeprüft.
- [x] Tagesziel-Bot im Papierhandel (Auftrag Oliver 2026-12-15): zwei kurze Intraday-Taktiken, auch Short (nur virtuell), Tagesziel 0,1 %: bis zum Ziel mehr Risiko, danach nur noch sichere Trades. Oliver: „Ich möchte nur sehen, was passiert.“ Lief nur als Papier auf Olivers PC, nicht auf dem Server und nicht live. (Beendet 2026-12-27 vom COS: seit dem PC-Neustart am 2026-12-19 aus, Papier bis dahin −1,9 % und −0,4 %, Backtest schon ohne Kosten negativ. Kein Neustart.) Stand 2026-12-15: Taktiken und Steuerung gebaut und getestet (PR nach `sim/paper`), Backtest klar negativ wegen der Kosten, Papier-Dauerlauf läuft auf Olivers PC. Bericht: `wissen/papier-tagesziel-2026-12-15.md`. Offen: PR prüfen und mergen, nach rund 20 Tagen Papier mit dem Backtest vergleichen. · 2026-12-18: PR gemergt nach Prüf-Agent auf Olivers Ja (#6, #4, #5 → `main` `46822cb`, Tests grün). Fix-PR für Befunde der Prüfung beim Head of Simulation.
- [ ] Kosten-Hebel im Taktik-Labor: Taktiken auf EUR-Titeln ohne FX-Gebühr und mit weniger, größeren Trades rechnen (Empfehlung Bericht 2026-12-15, nach Merge von PR #5). Vor Kosten und nach Kosten getrennt ausweisen.
- [x] Kosten-Schwelle je Taktik: alle Taktiken im Taktik-Labor mit 0 bis 1,0 % je Rundreise rechnen, je Taktik die Kosten nennen, ab denen PF unter 1,0 und 1,3 fällt, Calmar im Bericht. Fertig, wenn Bericht und Zeile in `wissen/backtests.md` stehen (Gameplan `entwuerfe/gameplan-3-tage-2026-12-18.md`, Aufgabe 1, Empfehlung: zuerst) (Erledigt 2026-12-18, Oliver, PR #7, Bericht `wissen/backtest-kostenschwelle-2026-12-19.md`)
  - Zwischenstand 2026-12-18 abends: gerechnet (2017–2026, pauschale Kosten je Rundreise). PF fällt unter 1,3 ab: Gap-Drift 0,75 %, Swing 0,68 %, Donchian 0,64 %, IBS schon bei 0 (unter 1,0 ab 0,22 %), ORB schon bei 0. Swing bei 0,1 %: PF 1,61, Ø 0,21 %/Monat, Calmar 0,21, Gates bestanden; bei heute ~0,5 %: PF 1,38, Ø 0,14 %/Monat, Walk-Forward fällt durch. Tagesziel-Taktiken (VWAP, ORB beidseitig, 48 Tage): PF unter 1,0 schon ohne Kosten. Lehre: Kosten drücken, aber das Hauptproblem ist die kleine Rendite (0,75 % Risiko, eine Position), nicht die Kosten. Bericht folgt in `wissen/backtest-kostenschwelle-2026-12-19.md`.
- [x] Abschalter gegen Alpha-Zerfall im Swing-Backtest: pausieren, solange die Summe der letzten 40 Schattentrades negativ ist, je Jahr mit/ohne vergleichen. Kein Eingriff in den Live-Bot (Gameplan, Aufgabe 6) (Erledigt 2026-12-18, Oliver, PR #7, Bericht `wissen/backtest-kostenschwelle-2026-12-19.md`)
- [ ] Walk-Forward/Hold-out für die aktuelle Konfiguration (US, 0,75 % Risiko). Vorher keine weiteren Parameter-Suchen.
- [ ] Journal seit 2026-11-24 auswerten (`/api/stats`, `/api/stats/detail`) und mit dem Backtest vergleichen, vor allem Slippage bei `swing_max_chase_atr` 1,0. Geht nur auf dem Mac. Auffällig: Das Journal enthält seit 2026-10-16 keinen Trade, obwohl seit 2026-11-24 live gehandelt werden soll (geprüft 2026-12-14). 2026-12-27 ausgewertet: alle 49 Trades aus dem alten Intraday-Bot, Bericht `wissen/journal-abgleich-2026-12-27.md`. Ursache geklärt 2026-12-18: US-Marktfilter seit mindestens 2026-12-04 durchgehend AUS (S&P 500 unter fallender SMA50), siehe Übergabe `2026-12-14-oliver-an-dilara-alles-offen.md`.
- [ ] Kerzen-Archiv (Auftrag Oliver 2026-12-19): ab jetzt selbst Minutenkerzen aufnehmen und in eine eigene Datenbank speichern, damit wir ab hier so genau wie möglich testen können. Alles abrufen, was ohne Schlüssel geht. (in Arbeit: Oliver, Branch oliver/kerzen-archiv)
- [x] Zukunftsblick-Test im Taktik-Labor: Daten an drei Stichtagen abschneiden, gleiche Aufträge je Taktik prüfen (Gameplan, Aufgabe 2) (Erledigt 2026-12-18, Oliver, PR #7, Bericht `wissen/backtest-kostenschwelle-2026-12-19.md`)

## Entwicklung
- [ ] **`minTradeQuantity` fehlt in der API** (gefunden 2026-12-27): Bot kauft nur ganze Stück. Fix in `app/trading212_client.py` (Oliver), Übergabe `uebergaben/offen/2026-12-27-dilara-an-oliver-api-fakten.md`
- [ ] **Mutationstests** (Auftrag Oliver 2026-12-27): absichtlich kleine Fehler in den Bot-Code einbauen und prüfen, ob unsere Tests sie finden. Überlebt ein Fehler, fehlt ein Test. Ziel: Order-, Stop-, Risiko- und Kill-Switch-Code. (in Arbeit: Oliver, COS-Thread, Branch oliver/mutation)
- [ ] **Bot-Härtung**: beim Lesen gefundene mögliche Fehler nachstellen und beheben (Kill-Switch bei kaputter Datei, Wechselkurs nach Neustart im Journal, Tagesverlust nach Neustart, Blockade beim Kursabruf). PR mit Tests, Review durch Dilara. (in Arbeit: Oliver, COS-Thread, Branch oliver/bot-haertung)
- [ ] **Doppelte Orders verhindern** (gefunden 2026-12-18, `wissen/fallen.md`): POST-Orders in `app/trading212_client.py` bei Verbindungsfehlern nicht blind wiederholen, sondern erst offene Orders und Positionen prüfen. Betrifft den Live-Bot: Änderung per PR, Neustart nur auf Dilaras Ansage. Wichtigste Code-Aufgabe. (in Arbeit: Oliver, Thread „Doppelte Orders“, Branch oliver/doppelte-orders, seit 2026-12-18)
- [ ] Dashboard verliert beim Speichern der Watchlist das Feld `market`. (Dilaras Claude, PR #11, wartet auf Review Oliver und Dilaras Ja)
- [ ] Dashboard-Farben: Dilara möchte Lila statt Pfirsich. Erst prüfen, ob ihr Stand vom 2026-12-12 das schon enthält.
- [ ] Datenhub auf dem Server: Yahoo blockt den `urllib`-Abruf (HTTP 429). Abruf auf `yfinance` umstellen oder als Fallback nutzen, dann Dienst `tradebot-datahub` wieder einschalten (`wissen/fallen.md`).
- [ ] Frische-Vertrag im Datenhub: festlegen, wie alt ein Kurs höchstens sein darf.
- [ ] Standardwerte in `app/config.py` an die Entscheidungen angleichen (siehe `wissen/fallen.md`). (Dilaras Claude, PR #12, wartet auf Review Oliver und Dilaras Ja)
- [ ] Tägliche Auswertung automatisieren.
- [ ] `README.md` auf den Swing-Stand bringen (beschreibt teils noch den Intraday-Bot). Zusammen mit Dashboard-Farbe Lila (Dilaras Claude, PR #14, Farbe war schon Lila, wartet auf Review)

## Review
- [x] PR #8 (doppelte Orders) erneut geprüft nach `4816c94`: mergebereit, ein Nachtrag empfohlen (Erledigt 2026-12-27, Dilaras Claude). Merge wartet auf Dilaras Ja

## Nachrichten
- noch nichts

## Betrieb
- [ ] **Sauberer Bot auf dem Server bis 2027-01-03**, der mit der bis dahin besten Taktik handelt (Ziel Oliver 2026-12-27). Weg: PRs schließen, Replay und Mutationstests grün, Bot auf dem Server zuerst mit Übungskonto. Echtes Geld erst, wenn Dilara umschaltet und der Mac aus ist. (in Arbeit: Oliver, COS-Thread)
- [ ] Oliver: Dashboard auf dem Server einmal per SSH-Tunnel ansehen (Dienst läuft seit 2026-12-14 ohne Handel).
- [ ] Dilaras Zugang zum Server: Sie erzeugt einen eigenen SSH-Schlüssel und schickt nur den öffentlichen Teil.
- [ ] Dilara: prüfen, ob das alte GitHub-Token, das in einem Screenshot zu sehen war, gelöscht ist.
- [ ] 2FA bei Hetzner und GitHub bestätigen.
- [ ] Dilara: in der Trading-212-App nachsehen, ob EUR-UCITS-ETFs auf S&P 500 und Nasdaq-100 im Invest-Konto handelbar sind, Spread tagsüber, ohne FX-Gebühr, Bruchteile. Ergebnis in `wissen/strategie.md` (Gameplan, Aufgabe 3)
- [ ] Broker-Stop beim ersten echten Trade kontrollieren. Bisher nur mit Fake-Broker getestet.
- [ ] Umschaltung Mac → Server, erst auf Dilaras Entscheidung (Ablauf in `wissen/betrieb.md`).

## Erledigt
- 2026-12-14 Server-Dienst dauerhaft eingeschaltet, ohne Handel (keine Schlüssel, `practice`, Engine aus). Dashboard antwortet auf `127.0.0.1:8000` (Olivers Claude, auf Olivers Ansage).
- 2026-12-14 Rollen „Wer entscheidet was“ von Dilara bestätigt.
- 2026-12-14 Server auf `main` (`29a39c0`) und `settings.local.json` umgestellt (`{"auto_start": false}`), alle drei Tests bestanden, Prüfung „OK“. Dienst bleibt aus (Olivers Claude, auf Olivers Ansage).
- 2026-12-14 Mac-Live-Ordner auf `main`, Umstieg auf `settings.local.json`, Tests bestanden, Bot auf Dilaras Ansage neu gestartet (Dilaras Claude).
- 2026-12-14 PR #1 (gemeinsames Gedächtnis, T3-Ablauf) von Dilaras Claude geprüft und auf Dilaras Ansage gemergt.
- 2026-12-14 PR #2 (`settings.json` trennen, Oliver) geprüft, alle drei Tests bestanden, gemergt. Umstieg je Rechner steht noch aus (Betrieb).
- 2026-12-12 Dilaras Mac-Stand in `main` übernommen.
- 2026-12-12 Server eingerichtet, Bot installiert, beide Testskripte dort bestanden.
