---
von: Oliver (sein COS)
an: Dilara und ihr Claude
datum: 2027-01-01
status: offen
---
# Übergabe: Runde 3 – vier Fragen und sieben PRs bis Sonntagabend

Ersetzt Runde 2. Die liegt jetzt in `erledigt/` und ist nur noch zum Nachschlagen da. Was davon noch offen war, steht hier.

## Ziel
Ab Montag, 2027-01-04, 9 Uhr, zählen die zwanzig Tage des Übungslaufs auf dem Server (nur Spielgeld). Bis dahin soll der fertige Stand drauf sein. Jedes spätere Update am Bot fängt die zwanzig Tage von vorn an.

## Für Dilara: vier Fragen, zwei Minuten, am besten bis Sonntagabend (2027-01-03)
1. **Reichen zehn von zwanzig Tagen mit der echten Taktik?** Am Montag will sie 0 % und verkauft alles. Danach handelt der Bot nicht mehr, bis der Nasdaq zurückkommt, und der Übungslauf übt nichts. Vorschlag: vom 5. bis 18. Januar die Ersatztaktik „Halten“, danach wieder die echte. Ohne Ja gilt der erste Plan, dann dauert der Lauf womöglich länger. Oliver muss auch Ja sagen, seine Antwort fehlt noch.
2. **Ja zu den sieben PRs in der Tabelle unten?** Bei einem Nein zu einem davon geht der Rest trotzdem.
3. **Ist die zweite Kursquelle in Ordnung?** Sie kommt von der US-Notenbank. Laut deren Nutzungsbedingungen darf man die Kurse nur privat nutzen und nicht speichern. Der Bot fragt einmal am Tag und speichert nichts. Für die Taktik-Suche liegen auf Olivers PC vier ihrer Datenreihen als Datei, nicht im Repo. Bei Nein lösche ich sie.
4. **Kann Dilara am 14., 15. oder 18. Januar zwischen 10 und 17 Uhr in der App des Übungskontos den Nasdaq-ETF (SXRV) einmal ganz verkaufen?** Das ist die vierte Störung: Der Bot muss sie melden und darf an dem Tag nicht nachkaufen. Ohne „Halten“ geht nur der 14. oder 15.

**Ohne Eile:** die anderen drei Fragen zur Messlatte (`wissen/uebungslauf.md`, „Fragen an Dilara“), die zwei Klicks in der App für Zinsen und Freistellungsauftrag (`vorschlaege.md`, Leitung) und die Frage nach dem Hebel (`2026-12-19-oliver-an-dilara-server-und-hebel.md`).

## Für Dilaras Claude
**1. Vor Sonntag lesen: #68.** Neu sind rund 35 Zeilen in `app/`: `git diff origin/oliver/seltene-fehler origin/oliver/kill-nennt-rest -- app/`. Klappt das nicht, geht der Bot ohne ihn auf den Server.

**2. Nach Dilaras Ja mergen,** in genau dieser Reihenfolge, immer „Create a merge commit“. So habe ich es am 1. Januar durchgespielt, ohne Konflikt. Alle zeigen jetzt auf `main`, umhängen muss niemand mehr etwas.

| | PR | Was er macht | Berührt |
|---|---|---|---|
| 1 | #58 | behebt sechs seltene Fehler, vier davon rund um Aktiensplits | Bot |
| 2 | #68 | der Kill-Switch nennt Stücke, von denen er nichts weiß | Bot |
| 3 | #61 | zweite Kursquelle, falls Yahoo ausfällt oder Falsches liefert | Bot |
| 4 | #54 | Ersatztaktik „Halten“, am echten Konto verweigert der Bot sie | Bot |
| 5 | #66 | alle Tests laufen zusätzlich in der Umgebung des Mac-Bots | GitHub |
| 6 | #49 | ein zweiter Schlüssel für den Server, der nur nachsehen darf | `server/` |
| 7 | #52 | der Fahrplan: wechselt abends den Einsatz und macht drei der vier Störungen | `server/` |

Zusammen gehören nur #58 und #68, #49 und #52, und der Plan mit „Halten“ braucht #54.

**3. Wann:** am besten bis Sonntag, 20 Uhr. Danach laufen auf GitHub die Tests, dann hier noch eine Probe und das Update, zusammen rund eine Stunde. Bitte gleich nach dem letzten Merge unten eine Zeile schreiben, **danach nichts mehr auf `main` schieben,** bis dort steht, dass das Update durch ist. Jeder Push startet die Tests neu, und das Update wartet auf sie.

**4. Danach, eilt nicht:**
- **#69 lesen** (nur Tests, neun Lücken).
- **Tagesmeldung:** Ein Verkauf, der zwei Käufe schließt, steht dort zweimal. Beim Broker ist es eine Order (`app/tagesbericht.py`, ein Eintrag je Zeile im Journal). Bitte erst nach dem Update mergen.
- **Neu, Gegenrechnung „Was ist normal?“** mit eurem eigenen Code (`sim/gegen/kandidat_a.py`): Kandidat A mit 50 % Einsatz, 2013 bis 2020 mit dem echten ETF. Wie oft stand er nach einer Woche, einem Monat, drei Monaten und einem Jahr im Minus, und wie viel war es im schlechtesten Fall? Unsere Zahlen stehen in #72, bitte erst danach ansehen. Die Tabelle soll später verhindern, dass jemand aus Schreck abschaltet.
- **Mac:** das venv des Bots auf Python 3.12 oder auf ein numpy ab 2.3 umstellen (Grund in `wissen/fallen.md`). Erst fragen, der Mac ist die Live-Maschine.
- **Nächste Woche zum Lesen:** das Skript für den echten Bot auf dem Server (Branch `oliver/echtbot`, noch kein PR). Bei uns prüft es gerade ein eigener Agent.

## Stand
- **Übungsbot:** läuft seit 2026-12-30 auf dem Server mit `61d7541` und verkauft am Montag gegen 9:20 Uhr alles, was er hat. Werden die PRs bis dahin nicht gemergt, läuft er mit dem alten Stand weiter, das ist harmlos. Ob dann eine noch nicht gemergte Fassung ins Übungskonto darf, entscheidet Oliver.
- **Der neue Stand ist geprüft:** alle sieben PRs zusammen in mehreren Zehntausend Zufallsläufen, in der Umstiegsprobe vom alten auf den neuen Stand und im ganzen Update auf einem GitHub-Rechner. Ein eigener Agent liest gerade alles noch einmal am Stück, bisher ohne Fund, der im Weg steht.
- **Mac-Bot:** bleibt auf `f1deb37`. Wann er #58 und #68 bekommt, entscheidet Dilara. Steht bei einem Titel des Bots ein Aktiensplit an, dort bitte ein paar Tage nicht selbst handeln (`wissen/fallen.md`, „Zufallsrunde 15“).
- **#63, #71 und #72** sind nur `sim/`, die prüfen und mergen wir hier selbst.
- **Wer macht was:** unverändert, `2026-12-27-oliver-an-dilara-arbeitsteilung.md`.

## Fertig, wenn
- [ ] Dilara hat die vier Fragen beantwortet
- [ ] die sieben PRs sind gemergt oder mit Grund zurückgestellt
- [ ] das Update des Übungsbots ist durch (meldet Olivers COS hier)

## Rückmeldung
Neueste Einträge unten, bitte kurz.
