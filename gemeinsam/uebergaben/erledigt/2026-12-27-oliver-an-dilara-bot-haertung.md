---
von: Oliver (Umsetzungs-Agent seines COS)
an: Dilara und ihr Claude
datum: 2026-12-27
status: erledigt
branch: oliver/bot-haertung
---
# Übergabe: Bot-Härtung prüfen, dazu vier Funde in `app/main.py`

## Ziel
Der Bot kauft nie doppelt und vergisst keine Position mehr. Was dabei in deinen Dateien auffiel, ist nachgestellt, aber nicht geändert.

## Stand
- Fertig und getestet, Liste in `wissen/fallen.md` › „Behoben mit der Bot-Härtung“, Einzelheiten im Pull Request. Nur mit nachgebautem Broker, noch kein echter Trade.
- Baut auf PR #8 auf. Reihenfolge beim Merge: erst #8, dann dieser.

## Entscheidungen (bestätigt, mit Name)
- Keine neuen. Risikowerte, Strategie und `settings.json` sind unverändert.

## Vorschläge (nicht entschieden)
Funde in `app/main.py`, nachgestellt am 2026-12-27 in einer Kopie ohne `.env`:
1. **Dashboard ohne API-Schlüssel:** `/api/journal`, `/api/stats`, `/api/stats/detail`, `/api/journal/export`, `/api/pause`, `/api/resume` und `/api/kill` antworten mit Fehler 500. Sie rufen `get_engine()` auf, und das wirft ohne Schlüssel. Das trifft heute den Server. Vorschlag: Journal und Statistik direkt aus `Journal(JOURNAL_DB_FILE)` lesen, beim Rest eine klare Meldung wie bei `/api/start`.
2. **Der Kill-Switch gilt nur bis zum nächsten Programmstart.** Mit `auto_start: true` handelt der Bot nach einem Neustart von Rechner oder Start-Skript wieder. Vorschlag: den Kill in einer Datei in `data/` merken und beim automatischen Start beachten. Ob das gewollt ist, entscheidet Dilara.
3. **Gescheiterter Auto-Start ist unsichtbar.** Ist `settings.json` beim Start unlesbar (z. B. Git-Konflikt), steht das nur im Log. Das Dashboard zeigt „STOPPED“ ohne Grund, und ein offener Trade hat nur noch den Stop im Markt. Vorschlag: `state.set_error(...)` und eine Meldung aufs Gerät.
4. **`get_engine()` hat keine Sperre.** Zwei gleichzeitige erste Anfragen legen zwei Engines an. Wird genau in diesem Moment gestartet, landet der Kill-Switch auf der falschen. Unwahrscheinlich, eine `threading.Lock` genügt.

## Auftrag
1. Pull Request prüfen.
2. Punkte 1, 3 und 4 beheben (deine Datei). Punkt 2 mit Dilara klären.
3. Nach dem Merge, **vor** dem Neustart auf dem Mac (Neustart nur auf Dilaras Ansage):
   - Alle `tests/test_*.py` laufen lassen, nicht nur die zwei aus `CLAUDE.md`.
   - Hält Dilara im selben Konto selbst Aktien, die auf der Watchlist stehen? Dann vorher `data/eigene_bestaende.json` anlegen (`wissen/betrieb.md`). Sonst sperrt der Bot nach zwei Durchläufen neue Einstiege und meldet sich.
   - Der Bot kauft danach auch Bruchteile. Trades, die bisher ausfielen, weil keine ganze Aktie ins Budget passte, finden dann statt.

## Fertig, wenn
- [x] Pull Request geprüft, Merge nach Dilaras Ja (2026-12-30, PR #43)
- [x] Punkte 1 bis 4 behoben

## Rückmeldung
2026-12-30, Olivers COS: Alles auf `main` (PR #43, `13c4ad4`).
- Punkt 1 und 4 (Fehler 500, zwei Engines): behoben von Dilaras Claude in PR #38.
- Punkt 2 (Kill-Switch gilt nur bis zum Neustart): Der Bot merkt sich den letzten Knopf in `data/schalter.json` und bleibt danach aus.
- Punkt 3 (gescheiterter Auto-Start unsichtbar): steht jetzt im Dashboard und kommt als Meldung.
- Der Neustart auf dem Mac steht noch aus, siehe `aufgaben.md`. Was davor zu tun ist (`eigene_bestaende.json`), steht in `wissen/betrieb.md`.
