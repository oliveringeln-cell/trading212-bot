# Offene Aufgaben

Stand: 2026-12-12 · Wichtigste je Bereich oben. Erledigtes mit Datum nach unten unter „Erledigt“. Ideen ohne Auftrag gehören nach `vorschlaege.md`.
Quelle der ersten Liste: Dilaras Übergabe (`claude/uebergabe-claude-md-2026-12-12.md`) und die Server-Einrichtung vom 2026-12-12.

## Strategie
- [ ] Walk-Forward/Hold-out für die aktuelle Konfiguration (US, 0,75 % Risiko). Vorher keine weiteren Parameter-Suchen.
- [ ] Journal seit 2026-11-24 auswerten (`/api/stats`, `/api/stats/detail`) und mit dem Backtest vergleichen, vor allem Slippage bei `swing_max_chase_atr` 1,0. Geht nur auf dem Mac.

## Code
- [ ] `settings.json` im Repo und Einstellungen je Rechner trennen. Das Dashboard schreibt direkt in die Datei, und der Server braucht `auto_start=false`, im Repo steht `true`. Beides blockiert sonst `git pull`. (in Arbeit: Oliver, Branch oliver/settings-trennen; PR offen. Danach Umstieg auf Mac und Server nach `wissen/betrieb.md`)
- [ ] Dashboard verliert beim Speichern der Watchlist das Feld `market`.
- [ ] Dashboard-Farben: Dilara möchte Lila statt Pfirsich. Erst prüfen, ob ihr Stand vom 2026-12-12 das schon enthält.
- [ ] Frische-Vertrag im Datenhub: festlegen, wie alt ein Kurs höchstens sein darf.
- [ ] Standardwerte in `app/config.py` an die Entscheidungen angleichen (siehe `wissen/fallen.md`).
- [ ] Tägliche Auswertung automatisieren.
- [ ] `README.md` auf den Swing-Stand bringen (beschreibt teils noch den Intraday-Bot).

## Betrieb
- [ ] Teststart auf dem Server ohne API-Schlüssel, Dashboard per SSH-Tunnel ansehen, wieder stoppen. Braucht Olivers Okay.
- [ ] Dilaras Zugang zum Server: Sie erzeugt einen eigenen SSH-Schlüssel und schickt nur den öffentlichen Teil.
- [ ] Dilara: auf dem Mac auf `main` wechseln und `git pull`, am besten ohne offene Position.
- [ ] Nach Merge von PR #2: Umstieg auf `settings.local.json`. Mac: Dilara (Übergabe `uebergaben/offen/2026-12-12-oliver-an-dilara-settings-trennen.md`). Server: Oliver, vorher `git diff settings.json` ansehen. Ablauf: `wissen/betrieb.md` (steht dort nach dem Merge).
- [ ] Dilara: prüfen, ob das alte GitHub-Token, das in einem Screenshot zu sehen war, gelöscht ist.
- [ ] 2FA bei Hetzner und GitHub bestätigen.
- [ ] Broker-Stop beim ersten echten Trade kontrollieren. Bisher nur mit Fake-Broker getestet.
- [ ] Umschaltung Mac → Server, erst auf Dilaras Entscheidung (Ablauf in `wissen/betrieb.md`).

## Zusammenarbeit
- [ ] Rollen bestätigen („Wer entscheidet was“ in `README.md`).
- [ ] Dilara: PR #1 (gemeinsames Gedächtnis und T3-Ablauf) prüfen und nach `main` mergen.

## Erledigt
- 2026-12-12 Dilaras Mac-Stand in `main` übernommen.
- 2026-12-12 Server eingerichtet, Bot installiert, beide Testskripte dort bestanden.
