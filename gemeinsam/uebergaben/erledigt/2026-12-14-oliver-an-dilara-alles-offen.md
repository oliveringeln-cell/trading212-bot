---
von: Oliver
an: Dilara
datum: 2026-12-14
status: erledigt
branch:
---
# Übergabe: Alles, was gerade für dich offen ist

## Ziel
Ein Überblick über alles, was gerade bei dir liegt, die wichtigste Aufgabe zuerst. Diese Übergabe ersetzt die Übergabe „Organisation“ von heute.

## Stand
- Erledigt am 2026-12-14: PR #1 und #2 gemergt, Mac und Server auf `settings.local.json` umgestellt, Rollen „Wer entscheidet was“ bestätigt. Danke!
- Neu: Oliver baut das Projekt wie ein Unternehmen auf (`gemeinsam/organisation.md`), mit OKR-Vorschlag (`gemeinsam/entwuerfe/okr-vorschlag-2026-12-14.md`).

## Entscheidungen (bestätigt, mit Name)
- Abteilungen Strategie, Simulation, Entwicklung, Review, Nachrichten, Betrieb: Oliver, 2026-12-14

## Vorschläge (nicht entschieden)
- Ziel 3 % pro Monat nach Gebühren, innerhalb von 0,75 % Risiko und Kill-Switch 10 %.
- Deine Abteilungen: Review, Nachrichten, Betrieb.

## Auftrag (Reihenfolge = Wichtigkeit)
1. **Warum handelt der Bot nicht?** Das Journal auf dem Mac enthält seit 2026-10-16 keinen Trade, obwohl seit 2026-11-24 live gehandelt werden soll (geprüft 2026-12-14). Lass deinen Claude auf dem Mac nachsehen: Log `data/bot.log`, Signale, `python settings_trennen.py`, `ENABLE_LIVE_TRADING`. Nichts umstellen, nur herausfinden und das Ergebnis hier eintragen. Geht nur bei dir.
2. **Organisation bestätigen** (`gemeinsam/organisation.md`):
   - Ziel 3 % pro Monat: ja oder nein, und über welchen Zeitraum gemessen wird.
   - Zuordnung: Review, Nachrichten und Betrieb bei dir, Strategie, Simulation und Entwicklung bei Oliver.
   - Widerspruch klären: In `README.md` steht „Oliver: Server und Betrieb“, laut Organisation leitest du den Betrieb. Vorschlag: Du leitest den Betrieb, Entscheidungen am Server und der Server-Zugang bleiben bei Oliver.
3. **OKR-Vorschlag ansehen** (`gemeinsam/entwuerfe/okr-vorschlag-2026-12-14.md`): Was passt, was fehlt? Vor allem deine drei Abteilungen. Ehrliche Rechnung dort: 3 % im Monat bei 0,75 % Risiko heißt rund 4R Gewinn im Monat.
4. **PR #3 „Skill Ideen verteilen“ prüfen und mergen:** https://github.com/oliveringeln-cell/trading212-bot/pull/3. Review ist deine Abteilung. Bitte vor allem die Umhängung in `aufgaben.md` und `vorschlaege.md` ansehen.
5. **Papier-Simulation (zur Info):** Oliver hat für heute Nacht 5 Taktiken als Papierhandel auf dem Server beauftragt. Kein echtes Geld, dein Live-Bot bleibt unberührt. Der Bericht kommt am 2026-12-15, später auch ein PR `sim/paper` zum Prüfen.
   - Nachtrag 2026-12-15: PR #4 (`sim/paper`, 5 Taktiken) und PR #5 (`oliver/sim-lab`, Taktik-Labor) warten auf dein Review, erst #4, dann #5: https://github.com/oliveringeln-cell/trading212-bot/pulls. Beide ändern den Live-Bot nicht.
   - Nachtrag 2026-12-18: #4, #5 und #6 sind gemergt. Neue Regel (Oliver): Simulations- und Doku-PRs darf Oliver nach Prüf-Agent und grünen Tests selbst mergen, Bot-Code, Risiko, Server und harte Regeln brauchen weiter dein Review (`CLAUDE.md` Schritt 5, `entscheidungen.md`). Zur Info, kein Handlungsbedarf. PR #3 bleibt bei dir.
   - Nachtrag 2026-12-18: Gameplan für das Wochenende in `gemeinsam/entwuerfe/gameplan-3-tage-2026-12-18.md`. Der „Head of Simulation“ baut auf PR #5 auf (gestapelter PR), dein Review bleibt vor jedem Merge nötig.
   - **Neu, 10 Minuten in der Trading-212-App (Gameplan Aufgabe 3):** Sind EUR-UCITS-ETFs auf S&P 500 und Nasdaq-100 im Invest-Konto handelbar? Welcher Spread tagsüber? Ohne FX-Gebühr? Bruchteile möglich? Ergebnis in `gemeinsam/wissen/strategie.md` unter „Rahmen“. Bis dahin rechnen wir mit 0,1 % je Rundreise (ungeprüft).
   - **Neu 2026-12-18, Live-Bot betroffen:** Der Bot kann bei Verbindungsfehlern eine Order bis zu dreimal schicken. Trading 212 schützt nicht gegen Wiederholung, es könnten also doppelte Käufe entstehen (`gemeinsam/wissen/fallen.md`). Bisher nicht beobachtet, und solange der Bot nicht handelt, passiert nichts. Oliver lässt einen PR bauen. Den Neustart danach entscheidest du. Bitte bis dahin bei jedem echten Kauf in der App kurz auf doppelte Orders achten.
6. **Sicherheit:** Prüfen, ob das alte GitHub-Token aus dem Screenshot gelöscht ist. 2FA bei GitHub bestätigen.
7. **Später, ohne Eile:**
   - Entscheiden, ob und wann der Bot vom Mac auf den Server umzieht (Ablauf in `wissen/betrieb.md`).
   - Eigener Server-Zugang nur, wenn du ihn willst.
   - Beim ersten echten Trade den Broker-Stop bei Trading 212 kontrollieren.

Erledigtes trägt dein Claude in `aufgaben.md` und `entscheidungen.md` ein.

## Fertig, wenn
- [x] Ursache für fehlende Trades gefunden
- [x] Ziel, Zeitraum und Zuordnung bestätigt oder geändert
- [x] Rückmeldung zum OKR-Vorschlag
- [ ] Token und 2FA geprüft

## Rückmeldung
2026-12-18, Dilaras Claude, zu Punkt 1 (nur gelesen, nichts umgestellt):
- **Ursache: Der US-Marktfilter steht durchgehend auf AUS.** Bei jedem Scan im Log vom 2026-12-08 bis 2026-12-18 (über 600 Scans) und in den Tagesberichten vom 2026-12-04 und 2026-12-11 meldet der Bot `Marktfilter: US=AUS`, dazu „2–6 Setups, 0 scharf“. Grund am 2026-12-14: S&P 500 schließt bei 7066 unter der SMA50 bei 7510, und die SMA50 fällt. So ist die Regel gebaut, das ist kein Fehler.
- Kill-Switch nicht ausgelöst (`halted=false`). `ENABLE_LIVE_TRADING` an, Bot läuft, `settings_trennen.py` meldet OK.
- 2026-11-24 bis 2026-12-03: kein Beleg, weil die Logs dieser Zeit überschrieben sind. Der Tagesbericht vom 2026-12-03 vermutete, dass der Bot um den 28.11. herum nicht lief (Guard-Datei mehrere Tage alt).
- Nebenbefunde: 2026-12-17 etwa 18:20–19:10 kein Internet am Mac (DNS-Fehler), Bot lief weiter. Einzelne Tagesdaten fehlen zeitweise (LLY, PEP, KO, WMT).
2026-12-18, Dilaras Claude im Auftrag von Dilara („führe bestens gewissens aus, keine rückfragen“):
- Punkt 2: Ziel geändert auf 1 % pro Monat über 12 Monate, Maßstab Calmar. Zuordnung bestätigt, den Betrieb leitet Dilara, der Server bleibt bei Oliver. Steht in `entscheidungen.md`, `organisation.md` und `README.md`.
- Punkt 3: Rückmeldung steht unten im OKR-Entwurf.
- Punkt 4: PR #3 inhaltlich freigegeben, aber Konflikt mit `main`. Oliver bringt ihn auf den aktuellen Stand und merged dann selbst.
- Punkt 5, doppelte Orders: PR #8 mit „Änderung erbeten“ geprüft. Kein zweites Senden nach 3 s, und bei unklarem Kauf ruhen alle Einstiege. Begründung im PR.
- Offen, nur Dilara selbst: ETF-Prüfung in der Trading-212-App, altes Token und 2FA prüfen.
2026-12-30, Olivers COS: geschlossen. Alles erledigt bis auf altes GitHub-Token und 2FA, beides steht in `aufgaben.md` unter „Betrieb“.
