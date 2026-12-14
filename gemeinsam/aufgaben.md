# Offene Aufgaben

Stand: 2026-12-14 · Wichtigste je Bereich oben. Erledigtes mit Datum nach unten unter „Erledigt“. Ideen ohne Auftrag gehören nach `vorschlaege.md`.
Quelle der ersten Liste: Dilaras Übergabe (`claude/uebergabe-claude-md-2026-12-12.md`) und die Server-Einrichtung vom 2026-12-12.

## Strategie
- [ ] Walk-Forward/Hold-out für die aktuelle Konfiguration (US, 0,75 % Risiko). Vorher keine weiteren Parameter-Suchen.
- [ ] Journal seit 2026-11-24 auswerten (`/api/stats`, `/api/stats/detail`) und mit dem Backtest vergleichen, vor allem Slippage bei `swing_max_chase_atr` 1,0. Geht nur auf dem Mac.

## Code
- [ ] Dashboard verliert beim Speichern der Watchlist das Feld `market`.
- [ ] Dashboard-Farben: Dilara möchte Lila statt Pfirsich. Erst prüfen, ob ihr Stand vom 2026-12-12 das schon enthält.
- [ ] Frische-Vertrag im Datenhub: festlegen, wie alt ein Kurs höchstens sein darf.
- [ ] Standardwerte in `app/config.py` an die Entscheidungen angleichen (siehe `wissen/fallen.md`).
- [ ] Tägliche Auswertung automatisieren.
- [ ] `README.md` auf den Swing-Stand bringen (beschreibt teils noch den Intraday-Bot).

## Betrieb
- [ ] Teststart auf dem Server ohne API-Schlüssel, Dashboard per SSH-Tunnel ansehen, wieder stoppen. Braucht Olivers Okay.
- [ ] Dilaras Zugang zum Server: Sie erzeugt einen eigenen SSH-Schlüssel und schickt nur den öffentlichen Teil.
- [ ] Dilara: Live-Ordner auf dem Mac (`~/Desktop/trading212-bot`, steht auf Branch `dilara-mac-stand`, `48938cb`, keine lokalen Änderungen, geprüft 2026-12-14) auf `main` wechseln und `git pull`, nur ohne offene Position.
- [ ] Umstieg auf `settings.local.json` (PR #2 ist gemergt). Mac: Dilara, zusammen mit dem Wechsel auf `main` (Übergabe `uebergaben/offen/2026-12-12-oliver-an-dilara-settings-trennen.md`). Erwartet: keine Abweichungen, weil `settings.json` im Live-Ordner dem Repo entspricht. Server: Oliver, vorher `git diff settings.json` ansehen. Ablauf: `wissen/betrieb.md`.
- [ ] Dilara: prüfen, ob das alte GitHub-Token, das in einem Screenshot zu sehen war, gelöscht ist.
- [ ] 2FA bei Hetzner und GitHub bestätigen.
- [ ] Broker-Stop beim ersten echten Trade kontrollieren. Bisher nur mit Fake-Broker getestet.
- [ ] Umschaltung Mac → Server, erst auf Dilaras Entscheidung (Ablauf in `wissen/betrieb.md`).

## Zusammenarbeit
- [ ] Rollen bestätigen („Wer entscheidet was“ in `README.md`).

## Erledigt
- 2026-12-14 PR #1 (gemeinsames Gedächtnis, T3-Ablauf) von Dilaras Claude geprüft und auf Dilaras Ansage gemergt.
- 2026-12-14 PR #2 (`settings.json` trennen, Oliver) geprüft, alle drei Tests bestanden, gemergt. Umstieg je Rechner steht noch aus (Betrieb).
- 2026-12-12 Dilaras Mac-Stand in `main` übernommen.
- 2026-12-12 Server eingerichtet, Bot installiert, beide Testskripte dort bestanden.
