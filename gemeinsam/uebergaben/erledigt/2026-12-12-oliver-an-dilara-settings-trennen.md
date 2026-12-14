---
von: Oliver
an: Dilara
datum: 2026-12-12
status: erledigt
branch: oliver/settings-trennen (PR #2 nach gemeinsame-memory)
---
# Übergabe: settings.json trennen

## Ziel
Das Dashboard schreibt nicht mehr in die versionierte `settings.json`. Dann scheitert `git pull` nicht mehr an lokalen Einstellungen.

## Stand
- PR #2: https://github.com/oliveringeln-cell/trading212-bot/pull/2. Alle Tests bestanden, auch der neue `tests/test_settings_split.py`.
- `settings.json` bleibt im Repo, Inhalt unverändert. Neu ist `settings.local.json` (nicht im Repo) mit den Abweichungen je Rechner. Das Dashboard speichert nur dorthin.
- Kein wirksamer Wert ändert sich. Der Merge ändert den laufenden Bot nicht.
- Ungeprüft: was auf deinem Mac gerade wirklich in `settings.json` steht. Das zeigt erst Schritt 5 unten.

## Entscheidungen (bestätigt, mit Name)

## Vorschläge (nicht entschieden)
- `settings.json` nie umbenennen oder aus dem Repo nehmen. Grund: `wissen/fallen.md`.

## Auftrag
1. PR #2 ansehen und freigeben oder Rückfragen stellen.
2. Nach dem Merge, wenn du willst und möglichst ohne offene Position: Umstieg auf dem Mac nach `wissen/betrieb.md`, Abschnitt „Umstieg auf settings.local.json“ (steht auch im PR-Text). Kurz:
   1. Bot beenden.
   2. `cp settings.json data/settings-vor-umstieg.json`
   3. `git pull`
   4. Tests laufen lassen.
   5. `python settings_trennen.py`
   6. `python settings_trennen.py --schreiben`
   7. `git checkout -- settings.json`
   8. `python settings_trennen.py` muss „OK“ melden.
   9. Bot starten.
3. Meldet das Skript „ABBRUCH“ oder „ACHTUNG“: aufhören, Oliver fragen.

## Fertig, wenn
- [x] PR #2 geprüft
- [x] Mac umgestellt, Skript meldet „OK: Wirksame Werte sind genau wie vor dem Umstieg.“

## Rückmeldung
2026-12-14, Dilaras Claude: PR #2 geprüft (Code, Umstiegsskript, alle drei Tests bestanden) und gemergt. Offen: Umstieg auf dem Mac. `settings.json` im Live-Ordner hat keine lokalen Änderungen, das Skript sollte also „Keine Abweichungen“ melden.
2026-12-14: Mac umgestellt. Skript meldete „Keine Abweichungen“ und danach „OK“. Bot läuft wieder live.
