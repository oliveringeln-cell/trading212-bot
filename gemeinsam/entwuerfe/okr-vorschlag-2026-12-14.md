# OKR-Vorschlag (Entwurf)

Stand: 2026-12-14 · Von Olivers Claude, **nicht entschieden**. Grundlage: `../organisation.md`. Zeitraum: 2026-12-15 bis 2027-03-31.
Dilara und Oliver bestätigen oder ändern die OKRs. Erst danach kommen sie nach `organisation.md`.

## Ehrliche Rechnung vorweg
- 3 % pro Monat bei 0,75 % Risiko pro Trade heißt **rund 4R Gewinn pro Monat nach Gebühren**.
- Mit höchstens 1 Position und Swing-Trades sind es etwa 2 bis 4 Trades im Monat. Jeder Trade müsste dann im Schnitt +1R bis +2R bringen.
- Zum Vergleich der Backtest (nur US, 2017–2026): PF 1,26, insgesamt +12 % in rund 9 Jahren. In den letzten zwei starken Jahren war er deutlich besser.
- Daraus folgt: Mit der heutigen Strategie ist das Ziel nicht belegt. Die OKRs zielen deshalb erst auf **Belegen und Finden**, dann auf Rendite. Mehr Risiko ist kein Hebel (Entscheidung Dilara).

## Unternehmen
**O: Der Bot verdient nachweisbar Geld, ohne die Risiko-Grenzen zu verletzen.**
- KR1: Monatsrendite live nach Gebühren, gemessen ab Januar 2027. Ziel 3 %, Untergrenze: kein Monat unter −3 %.
- KR2: 0 Verstöße gegen die beschlossenen Risiko-Grenzen.
- KR3: Bis 2027-03-31 besteht mindestens eine Strategie alle Gates (`wissen/strategie.md`).

## Strategie (Oliver)
**O: Eine Strategie mit belegtem Vorteil, die zum Ziel passt.**
- KR1: Bis 2026-12-31 ist geklärt, was ein Trade bringen müsste: Trefferquote, R-Vielfaches und Anzahl Trades für 4R im Monat. Die heutige Strategie ist dagegen gestellt.
- KR2: Bis 2027-02-15 sind zwei neue Strategie-Familien als Hypothese beschrieben, jede mit eigenem, frischem Hold-out. Grund: Die Swing-Familie hat mit rund 36 Varianten die Grenze von 30 schon überschritten.
- KR3: Höchstens 30 Varianten je neuer Familie, jede in `wissen/backtests.md` eingetragen.

## Simulation (Oliver)
**O: Jede Strategie-Entscheidung steht auf einem sauberen Test.**
- KR1: Bis 2027-01-15 sind Walk-Forward und Hold-out der aktuellen Konfiguration fertig, mit klarem „Gates bestanden: ja/nein“.
- KR2: Bis 2027-02-28 gibt es ein Test-Universum ohne Survivorship-Bias (historische Indexmitglieder).
- KR3: Echte Trades und Backtest werden je Trade verglichen. Abweichung (Slippage) gemessen, Ziel unter 0,2R.

## Entwicklung (Oliver)
**O: Der Bot läuft fehlerfrei und lässt sich sicher ändern.**
- KR1: Bis 2026-12-31 entsprechen die Standardwerte in `app/config.py` den Entscheidungen (Kill-Switch 10 %, Broker-Stop an).
- KR2: Bis 2027-01-15 ist der Fehler „Watchlist verliert `market`“ behoben, mit Test.
- KR3: Bis 2027-01-31 läuft die tägliche Auswertung automatisch und landet als Datei im Repo.
- KR4: Bis 2027-02-28 ist der Frische-Vertrag umgesetzt: Kein Handel mit Kursen, die älter als vereinbart sind.

## Review (Dilara)
**O: Nichts geht ungeprüft live.**
- KR1: Jeder PR ist vor dem Merge geprüft, spätestens 48 Stunden nach dem Öffnen.
- KR2: Einmal im Monat ein Soll-Ist-Abgleich: Wirksame Werte auf Mac und Server (`python settings_trennen.py`) entsprechen den Entscheidungen. Abweichungen sofort an die Leitung. Das übernimmt die Rolle der Risiko-Wache.
- KR3: Jeder Backtest-Bericht ist gegen die Gates geprüft, bevor eine Strategie-Entscheidung fällt.

## Nachrichten (Dilara)
**O: Die Leitung und die Strategie wissen, was am Markt passiert.**
- KR1: Bis 2027-01-15 gibt es ein festes Format für den täglichen Nachrichtenbericht (bestehender News-Agent), und er landet im Repo.
- KR2: Jede Woche ein Marktlage-Bericht für die Leitung: Trend oder Seitwärtsmarkt, große Termine.
- KR3: 0 Einstiege in den 3 Tagen vor Quartalszahlen. Die Termine sind gegen eine zweite Quelle geprüft.
- Hinweis: Nachrichten fließen nicht in den Handelsentscheid ein (Grundsatz in `entscheidungen.md`). Will die Leitung das ändern, braucht es einen Backtest.

## Betrieb (Dilara)
**O: Der Bot läuft rund um die Uhr zuverlässig, ohne offenen Laptop.**
- KR1: Bis 2026-12-31 ist geklärt, warum seit 2026-10-16 kein Trade im Journal steht. Behoben, falls es ein Fehler ist.
- KR2: Bis 2027-01-31 ist entschieden, ob der Bot auf den Server umzieht, und die Umschaltung ist erfolgt (Dilaras Entscheidung, Server-Arbeit über Oliver).
- KR3: Ab der Umschaltung Verfügbarkeit von mindestens 99 % in den US-Handelszeiten. Ausfall-Alarm innerhalb von 15 Minuten.
- KR4: Bis 2026-12-31 ist 2FA überall an, das alte Token gelöscht und die Zugänge sind dokumentiert, ohne Geheimnisse.

## Takt (Vorschlag)
- Täglich: Nachrichtenbericht, Tagesauswertung.
- Wöchentlich: Jede Abteilung meldet den KR-Stand in einer Zeile. Die Leitung bewertet und plant den nächsten Schritt.
- Monatlich: Rendite gegen Ziel, Soll-Ist-Abgleich durch Review.

## Rückmeldung Dilara (2026-12-18, von ihrem Claude in ihrem Auftrag)
- **Unternehmen KR1** an das neue Ziel anpassen: 1 % pro Monat über 12 Monate, höchstens 20 % Rücksetzer, Calmar besser als Halten des Index (`entscheidungen.md`). Die Untergrenze „kein Monat unter −3 %“ fällt weg, gemessen wird über 12 Monate.
- **Betrieb KR1 erledigt** (2026-12-18): Der US-Marktfilter steht seit mindestens 2026-12-04 auf AUS. Kein Fehler.
- **Betrieb KR3:** Bis zum Umzug auf den Server reicht als Alarm die Mac-Meldung bei API-Fehlern, die gibt es schon. Die 99 % gelten erst ab dem Server.
- **Review KR1 (48 Stunden):** passt, wenn PRs mit „Für Dilara (Review)“ markiert sind. Reine Simulations- und Doku-PRs merged Oliver selbst (`entscheidungen.md` 2026-12-18).
- **Nachrichten:** Der Wochenbericht zur Marktlage sollte den Stand des Marktfilters enthalten (AN/AUS, Abstand des S&P 500 zur SMA50). Dann sieht man sofort, warum nicht gehandelt wird.
- Strategie, Simulation, Entwicklung: keine Einwände.
