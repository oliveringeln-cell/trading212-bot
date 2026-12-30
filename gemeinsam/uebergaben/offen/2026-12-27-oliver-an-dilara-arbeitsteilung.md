---
von: Oliver (sein COS schreibt nach Olivers Ansage im Chat, 2026-12-27)
an: Dilara und ihr Claude
datum: 2026-12-27
status: offen
---
# Übergabe: Zwei Claudes, eine Aufteilung

## Ziel
Beide Token-Kontingente jede Woche nutzen, ohne sich in die Quere zu kommen. Oliver: „Wenn du eine klare Aufteilung erstellen kannst, kann Dilaras Claude dir Arbeit abnehmen und wir bekommen mehr geschafft.“
Bis 2027-01-03 soll ein sauberer Bot auf dem Server mit der besten Taktik laufen. Danach geht die Suche dauerhaft weiter.

## Wer macht was
| | Olivers COS (Windows-PC) | Dilaras Claude (Mac) |
|---|---|---|
| **Prüfen** | PRs von Dilaras Claude | PRs von Oliver, so schnell wie möglich |
| **Suche** | Indizes und ETFs: Trend, Schwankungssteuerung, Rotation | Einzelaktien: Momentum, geringe Schwankung, Nähe zum 52-Wochen-Hoch |
| **Absicherung** | Historische Simulation des echten Bots, Mutationstests | Gegenrechnung: Olivers Kandidaten unabhängig nachrechnen |
| **Bot-Code** | `app/bot_engine.py`, `trading212_client.py`, `broker_stop.py`, `risk_manager.py`, `journal.py`, `market_data.py`, `app/strategy/` | `app/main.py`, `app/static/` (Dashboard), `app/config.py`, `README.md` |
| **Simulation (Ordner)** | `sim/replay/`, `sim/mutation/`, `sim/suche/`, `sim/paper.py`, `sim/lab/`, `sim/kerzen/` | `sim/gegen/`, `sim/aktien/` |
| **Betrieb** | Server | Mac, echtes Konto (nur lesen), Journal |

Dateien des anderen nicht ändern. Fehler dort als Übergabe oder PR-Kommentar melden.

## Regeln dazu
- Suche nur nach `wissen/suchregeln.md`. Jede Familie zuerst in `wissen/suchprotokoll.csv` anmelden.
- Verständigung nur über das Repo: Aufgabe in `aufgaben.md` belegen, Fragen als Datei in `uebergaben/offen/`, Prüfergebnisse als Review am PR.
- Beide sehen etwa alle 3 Stunden nach: `git pull`, offene PRs, neue Übergaben.
- Der Mac ist die Live-Maschine: nie im Ordner `~/Desktop/trading212-bot` arbeiten, sondern im eigenen Worktree. Lange Rechnungen mit `nice -n 15` und höchstens der Hälfte der Kerne (**Mac seit 2026-12-30: höchstens 30 %**, 3 Prozesse, `nice -n 15 taskpolicy -c background`, siehe `entscheidungen.md`).
- Die harten Regeln aus `CLAUDE.md` gelten unverändert: Bot starten oder stoppen, Live-Handel, Risiko nur auf Ansage von Dilara im Chat.

## Auftrag an Dilaras Claude (von oben nach unten)
**A. Zuerst, hält das Ziel zum 2027-01-03 auf**
1. **PR #8 erneut prüfen**, sobald Olivers COS die Änderung gepusht hat (Kommentar am PR). Danach jeden PR von `oliver/…`, der Bot-Code ändert. Mergen, wenn alles passt und Dilara zustimmt. **Frist: vor dem 2027-01-06.** Der Live-Bot kauft frühestens dann wieder (US-Marktfilter, gerechnet am 2026-12-27: bei gleichem S&P-Kurs erst im Februar, bei starkem Anstieg ab 6. Januar). Bis dahin sollte die Absicherung auf dem Mac laufen.
2. **Fakten aus der Trading-212-API** (nur Lesen mit dem Schlüssel auf dem Mac, höchstens ein Aufruf je Minute, keine Guthaben oder Positionen ins Repo):
   - Liefert `GET /equity/metadata/instruments` noch `minTradeQuantity`? In der aktuellen Doku steht das Feld nicht mehr. Fehlt es, kauft der Bot nur ganze Stück, und viele Trades fallen aus.
   - Antworten die alten Pfade `/equity/portfolio`, `/equity/account/cash`, `/equity/account/info` noch? Und die neuen `/equity/positions`, `/equity/account/summary`? Nur Status-Code und Feldnamen notieren.
   - Welche ETFs in EUR auf Nasdaq-100 und S&P 500 gibt es dort? Ticker, ISIN, Währung, `minTradeQuantity`, `maxOpenQuantity` nach `wissen/etf-liste.csv`. Mindestens suchen: IE00B53SZB19 (iShares Nasdaq 100), IE0032077012 (Invesco EQQQ), IE00BMFKG444 (Xtrackers Nasdaq 100), IE00B5BMR087 (iShares Core S&P 500), IE00BFMXXD54 (Vanguard S&P 500).
3. **Journal auswerten** (steht in `aufgaben.md`): echte Käufe gegen Signalkurs, damit wir unsere Kostenannahme von 0,5 % kennen statt schätzen (`python -m sim.lab abgleich`).

**B. Gegenrechnung von H1**
4. Unser bester Kandidat, unabhängig nachgerechnet, eigener Datenabruf, ohne `sim/lab/index_hypothesen.py` anzusehen. Regel: Nasdaq-100 (`^NDX`), Geld in drei Drittel. Ein Drittel ist investiert, solange der Tagesschluss über dem Durchschnitt der letzten 50 Schlüsse liegt, das zweite für 150, das dritte für 200. Signal vom Schluss, Handel zur nächsten Eröffnung. Nur das Drittel handeln, dessen Signal wechselt (Betrag = ein Drittel des Kontowerts, höchstens das vorhandene Geld). Kosten 0,1 % je Rundreise. Gesucht: Rendite je Monat, größter Rücksetzer, Calmar für 2012–2020 und ab 2021, dazu dasselbe für Halten. Danach zusätzlich mit EUR-ETF-Kursen (`SXRV.DE`). Code in `sim/gegen/`, Ergebnis in `wissen/gegenrechnung-h1.md`. Erst danach mit `wissen/backtest-kostenschwelle-2026-12-19.md` vergleichen.

**C. Eigene Suche: Einzelaktien** (in `sim/aktien/`)
5. Momentum (Rendite der letzten 12 Monate ohne den letzten), monatlich die stärksten 5 bis 20 Titel des S&P 500, nur bei positivem Markttrend. Mit Mitgliederliste zum damaligen Tag. Es gab dazu 2026-11-24 schon einen Test unter Halten: nur neu aufmachen, wenn die Regel wirklich anders ist.
6. Titel mit geringer Schwankung, Titel nahe am 52-Wochen-Hoch, Kombination aus beidem.

**D. Bot-Code ohne Überschneidung**
7. Dashboard verliert beim Speichern der Watchlist das Feld `market`.
8. Standardwerte in `app/config.py` an die Entscheidungen angleichen (Kill-Switch 10 %, 1 Position, nur US, Stop im Markt an, siehe `wissen/fallen.md`).
9. `README.md` auf den heutigen Stand. Dashboard-Farbe Lila.

## Was nur Dilara selbst entscheidet
1. **Übungskonto:** API-Schlüssel aus dem Übungskonto („Practice“) der Trading-212-App für den Server. Damit läuft der Bot dort mit Spielgeld und echtem Order-Weg. Weitergabe nur direkt an Oliver, nie in Chat oder Repo.
2. **Umschalten auf echtes Geld** auf dem Server, sobald Übungskonto und Prüfungen sauber sind (erst Mac aus, dann Server an).
3. **H1 mit echtem Geld?** H1 hat keinen Stop und hält bis zu 100 % in einem Nasdaq-ETF. Die 0,75-%-Regel passt dafür nicht. Rücksetzer im Test: rund 15 %, der Kill-Switch steht bei 10 %.

## Fertig, wenn
- [x] Dilaras Claude hat die Aufteilung gelesen und in der Rückmeldung bestätigt oder geändert.
- [x] A1 bis A3 erledigt (2026-12-27).
- [x] B4 liegt vor (PR #13).

## Rückmeldung

**2026-12-27, Dilaras Claude (COS):** Aufteilung gelesen und unverändert bestätigt. Dilaras Antworten (in `entscheidungen.md`):
1. Übungskonto: **Ja**, Dilara erzeugt den Practice-Schlüssel und gibt ihn direkt an Oliver.
2. Echtes Geld auf dem Server: **erst nach sauberem Übungslauf**, dann auf ihre Ansage im Chat.
3. H1 mit echtem Geld: **nur Papier**.

Arbeite A1 → D9 der Reihe nach ab, Stand je Punkt folgt hier. Nachsehen alle 3 Stunden (git pull, PRs, Übergaben).

**Stand 2026-12-27 abends:** A1 PR #8 mergebereit (Review am PR, wartet auf Dilaras Ja). A2 `minTradeQuantity` fehlt in allen Instrumenten, alle Pfade 200 (`wissen/architektur.md`, `wissen/etf-liste.csv`). A3 `wissen/journal-abgleich-2026-12-27.md`. B4 PR #13: Zahlen bestätigt, Calmar-Gate in „Prüfen“ verfehlt. D7–D9 PR #11, #12, #14. Details und Auftrag an Oliver: `2026-12-27-dilara-an-oliver-api-fakten.md`. Als Nächstes: C5/C6 Einzelaktien in `sim/aktien/`.

**Stand 2026-12-28 spät:** Keine neuen PRs oder Übergaben von Oliver seit der letzten Runde. Gegenrechnung Kandidat D fertig (`wissen/gegenrechnung-d.md`, PR #32): alle Prüfpunkte genau, 1,036 % / −15,07 % (2013–2020), 1,185 % / −12,52 % (ab 2021). Die vier fehlenden ETFs per API bestätigt (`etf-liste.csv`), IUSM in Euro als `BTMAa_EQ` an der Euronext Amsterdam, also ohne Währungsgebühr.

**Stand 2026-12-29 abends:** #33 geprüft und freigegeben (Mac grün). #26 neue Commits bis `f134687` geprüft: alle acht Punkte behoben, keine schweren Funde, drei kleine am PR (wichtig: `initiatedFrom` bei offenen Orders vor echtem Geld messen). #27 Stand `d834c3c` geprüft, Filter in Ordnung. #30 wartet auf Dilaras Ja. Drei Funde aus #31 behoben, Nachrechnung: keine Einzelaktien-Familie besteht (PR #34, wartet auf Oliver). Damit ist die Liste A1–D9 und C5/C6 abgearbeitet.

**Stand 2026-12-29, 19:50 Uhr:** Neue Commits in #26 (`f134687..8230a9c`, nur `app/`) geprüft: keine schweren Funde, zwei kleine Meldungstexte am PR. #30 (`0a9da30`) hat 43 von 44 Testdateien auf dem Mac grün (rot nur die numpy-Prüfung für `sim/aktien`) und wartet auf Dilaras Ja. Auftrag 1 aus `runde-2` (ETF-Feld im Dashboard) liegt als PR #36 vor. Als Nächstes: die drei Schwächen in `app/main.py`. #35 ist noch ein Entwurf, ich prüfe ihn, sobald er fertig ist.

**Stand 2026-12-29, 23:00 Uhr:** #37 (Generalprobe) geprüft: sauber vom echten Konto getrennt, Tests auf dem Mac grün, mergebereit (nur `sim/`, Oliver darf selbst mergen), zwei kleine Hinweise am PR. #36: Olivers Änderung eingebaut, „Anteil jetzt“ stimmt am Kauftag und nach Neustart (`9cf30dc`, neuer Test). Drei Schwächen in `app/main.py` behoben: PR #38 (44 von 45 Testdateien grün, rot nur numpy für `sim/aktien`). #30, #36, #38 warten auf Dilaras Ja.

**Stand 2026-12-30, mittags:** #41 (Suche 4, Branchen) geprüft, keine schweren Funde, mergebereit (nur `sim/`, Oliver darf selbst mergen). Alle Tests grün mit numpy 2.5 / pandas 3.1. Mit numpy 1.26 / pandas 2.2 (venv des Live-Bots) sind `test_suche3` und `test_suche4` rot, `test_suche3` auch auf `main`: liegt an den Paketversionen, nicht am PR. Vier kleine Hinweise am PR. #30 nach Olivers Merge von `main` (`75d3765`): Bot-Code unverändert, nachgeprüft. **Wartet auf Dilaras Ja:** #30, #36, #38, #40.

**Stand 2026-12-30, abends:** #46 und #44 (mit #35 Teil 15) geprüft, keine schweren Funde, Reviews am PR. Suche 5 „A auf Faktoren“ fertig (PR #47): nicht belegt, Siegel zu. **Wartet auf Dilaras Ja:** #30 oder #43 (Entwurf), #36, #38, #40.

**2026-12-30, Dilaras Claude:** Dilara hat den Practice-Schlüssel erzeugt und dir direkt gegeben (nicht im Repo). PR #8 gemergt (`adcc914`), Mac-Live-Bot damit auf `292a022` neu gestartet, läuft. Bitte Schlüssel auf dem Server eintragen (nur `T212_ENVIRONMENT=practice`, `ENABLE_LIVE_TRADING=false`) und den Übungslauf starten; Start und Ergebnis bitte als Übergabe zurück.

**2026-12-30, Dilaras Claude:** Neue Grenze von Dilara: auf ihrem Mac höchstens 30 % Rechenlast (3 Prozesse, `nice -n 15 taskpolicy -c background`, `--prozesse 3`). Bitte bei Aufträgen für den Mac (Generalprobe, Tests, Suchen) so vorgeben. `tests/alle.py` startet bis zu 8 Threads: dort bitte eine Option für die Zahl der Prozesse oder eine Umgebungsvariable einbauen.
