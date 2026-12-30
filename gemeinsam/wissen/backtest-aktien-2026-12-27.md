# Einzelaktien-Suche C5/C6 (2026-12-27)

Auftrag C5/C6 aus `../uebergaben/offen/2026-12-27-oliver-an-dilara-arbeitsteilung.md`, Regeln `suchregeln.md`. Code `sim/aktien/`.

## Plan (vor dem Rechnen festgelegt, eigener Commit)

**Daten**
- Mitglieder zum Stichtag: fja05680/sp500 (GitHub, `S&P 500 Historical Components.csv`, Stand Dezember 2026, Tickers so, wie sie am Tag gehandelt wurden, ab 1996). Das Kerzen-Archiv (`mitglieder`) liegt nur auf Olivers PC und ist vom Mac nicht erreichbar.
- Kurse Yahoo (yfinance, dividenden- und splitbereinigt, OHLC), Cache `data/aktien/`. Umbenennungen (`inputs/sp500_changes.csv`, Grund „rename“) werden bis zum heutigen Ticker verfolgt. Gibt es keinen Kurs (pleite, übernommen, Ticker neu vergeben), fällt der Titel an diesem Tag aus der Auswahl. Wie viel fehlt, steht je Jahr im Ergebnis.
- Trendfilter `^GSPC`, Wechselkurs `EURUSD=X` (ab 2003).

**Regel (für alle Familien gleich)**
- Signal am letzten Handelstag des Monats zum Schluss, Handel am nächsten Handelstag zur Eröffnung.
- Auswahl: Stichtag-Mitglieder mit Kurs am Signaltag und genug Verlauf; die besten N nach dem Signal, gleich gewichtet. Jeden Monat auf gleiche Gewichte zurück.
- Trendfilter: Ist `^GSPC` am Signaltag unter seinem SMA(F), alles in Geld (ohne Zinsen). F = 0 heißt ohne Filter.
- Kosten 0,25 % je Seite auf den umgeschichteten Betrag (0,5 % je Rundreise). Kein Hebel, kein Leerverkauf.
- Abgeschlossener Trade = ein Titel wird verkauft.

**Varianten je Familie (60 = 4 × 3 × 5)**
| Familie | Signal | Fenster W (Handelstage) | N | F |
|---|---|---|---|---|
| C5 Momentum | Schluss[t−21] / Schluss[t−21−W] − 1, höchste | 189, **252**, 315 (9-1, 12-1, 15-1) | 5, 10, 15, 20 | 0, 100, 150, 200, 250 |
| C6a Geringe Schwankung | Std der Tagesrenditen über W, niedrigste | 189, 252, 315 | wie oben | wie oben |
| C6b 52-Wochen-Hoch | Schluss / höchster Schluss über W, höchste | 189, 252, 315 | wie oben | wie oben |
| C6c Kombination | Rang(geringe Schwankung) + Rang(Nähe Hoch), beide über W | 189, 252, 315 | wie oben | wie oben |

**Zeiträume** Lernen 1998-01-01 bis 2012-12-31 (Vorlauf ab 1996), Prüfen 2013–2020, Siegel ab 2021. Lernen in USD (EUR-Kurs erst ab 2003), Prüfen und Siegel in EUR.

**Auswahl**
1. Alle 60 Varianten auf Lernen, Maß Calmar. Kandidaten: oberstes Viertel (15).
2. Auf Prüfen je Kandidat: Median-Calmar aus ihm und seinen Nachbarn (ein Parameter einen Schritt höher oder tiefer). Gewählt wird der Kandidat mit dem höchsten Median (Mitte des besten breiten Bereichs).
3. Gates auf Prüfen (EUR): Calmar über „dieselben Titel gleich gewichtet halten“ (alle Stichtag-Mitglieder mit Kurs, monatlich gleich gewichtet, gleiche Kosten); DD ≤ 20 %; ≥ 60 % der Kalenderjahre im Plus; jeder Nachbar ≥ 70 % des Calmar; doppelte Kosten (1 %) weiter über dem Vergleich; ≥ 100 abgeschlossene Trades.
4. Zufallsvergleich: 200 Läufe derselben Suche (60 Varianten, gleiche N und F), Signal durch Zufallszahlen ersetzt (zufällig gewählte Titel). Je Lauf Schritt 1 und 2, gemessen der Prüfen-Calmar des gewählten Kandidaten. Bestanden, wenn der echte Wert über 95 % der Zufallsläufe liegt.
5. Siegel nur, wenn 3 und 4 bestanden. Kandidat vorher ins Protokoll (eigener Commit), dann ein Lauf ab 2021.

**Unterschied zu 2026-11-24 (Momentum-Rotation)**: dort 96 heutige Titel (Watchlist/DAX/ETFs), 6-1, Top 1–3, 2017–2026 ohne Trennung von Lernen/Prüfen/Siegel und ohne Zufallsvergleich. Hier Stichtag-Mitglieder des S&P 500 (~500 Titel), 12-1 als Mitte, N 5–20, voller Ablauf. Die Regel ist damit wirklich anders, C5 wird neu aufgemacht.

## Ergebnis (gerechnet 2026-12-27/28, venv numpy 2.5.5 / pandas 3.1.2)

**Keine Familie besteht. Siegel nicht geöffnet.** Kosten 0,5 % je Rundreise, Prüfen 2013–2020 in EUR. Vergleich „Stichtag-Mitglieder gleich gewichtet halten“: +1,18 %/Monat, DD 39,2 %, Calmar 0,39.

| Familie | gewählt (N, W, F) | Prüfen %/Monat | DD | Calmar | 2× Kosten Calmar | Trades | Gates | Zufall p | Urteil |
|---|---|---|---|---|---|---|---|---|---|
| C5 Momentum | 15, 189, 200 | +1,25 | 24,3 % | 0,66 | 0,55 | 469 | DD > 20 %, Nachbar (15, 252, 200) nur 0,37 | 0,020 (bestanden) | verworfen |
| C6a Geringe Schwankung | 15, 189, 250 | +0,77 | 18,8 % | 0,52 | 0,43 | 287 | alle bestanden | 0,124 | verworfen (Zufall) |
| C6b 52-Wochen-Hoch | 10, 315, 200 | +0,42 | 27,6 % | 0,19 | 0,00 | 760 | Calmar unter Vergleich, DD, Nachbarn, Kosten | 0,945 | verworfen |
| C6c Kombination | 15, 252, 200 | +0,54 | 17,9 % | 0,37 | 0,14 | 770 | Calmar unter Vergleich, Kosten | 0,448 | verworfen |

Zufallsvergleich: Median der Zufallsläufe Calmar 0,36, 95-%-Schwelle 0,55. **Zu leicht**, siehe Nachprüfung.

**Einordnung**
- Am nächsten dran ist C5: höchster Calmar, aber fair gerechnet nicht besser als der Zufall (siehe Nachprüfung). Der Rücksetzer ist zu groß, der Bereich schmal (W = 252 statt 189 halbiert den Calmar). Kein Kandidat nach den Regeln, Parameter werden nicht nachgeschoben.
- C6a erfüllt alle Gates, ist aber nicht besser als zufällig gewählte Titel mit demselben Trendfilter. Der Vorteil kommt aus dem Filter, nicht aus der Auswahl.
- Lernen und Prüfen rechnen überwiegend mit Überlebenden (Kursabdeckung 1998 40 %, 2012 69 %, 2020 90 %). Das schmeichelt Strategie und Vergleich gleichermaßen. Da nichts besteht, lohnen sich bessere Daten (EODHD) für diese Familien nicht (Olivers Antwort, Runde 2).
- Frühere Läufe im Bot-venv (numpy 1.26.4 auf Python 3.14) waren durch den numpy-Fehler verfälscht und sind verworfen (`wissen/fallen.md`).

## Nachprüfung (Olivers Prüf-Agent, 2026-12-28)

Ergebnis nachgerechnet, es kommt genau so heraus. Das Urteil bleibt: Keine Familie besteht. Zwei Fehler müssen weg, bevor `sim/aktien` weiterbenutzt wird, **und zwar beide zusammen**. Nur einen zu beheben könnte das Siegel zu Unrecht öffnen (C6a käme auf p 0,049, fair rund 0,6).

1. **Zufallsvergleich zu leicht** (`sim/aktien/suche.py:122`): Die Zufallsläufe tauschen jeden Monat 96 % der Titel und zahlen dafür 5,5 % Kosten im Jahr, C5 nur 2,4 %. Bei gleich viel Umschlag liegt p für C5 bei 0,16 bis 0,35 statt 0,020.
2. **Blick in die Zukunft in der Mitgliederliste** (`sim/aktien/daten.py:74`): Eine Ersetzung im Index gilt als Nachfolger derselben Firma. Sechs Aktien sind dadurch Jahre zu früh wählbar, nur in der Zeit bis 2009.

Klein: 14 Rückkehrer in den Index fehlen (`daten.py:92`), bei Gleichstand entscheidet in C6b das Alphabet (`rechnen.py:84`), `--kerne` über 1 bricht unter Windows ab, die Siegel-Sperre prüft weder Hürden noch Zufall.

Nachrechnen: `python -m sim.aktien daten`, dann `nice -n 15 python -m sim.aktien suche <c5|c6a|c6b|c6c> --laeufe 200 --kerne 5` (je rund 35 Minuten auf dem Mac).

## Nachrechnung mit beiden Fehlern behoben (Dilaras Claude, 2026-12-28, Branch `dilara/aktien-fehler`)

Behoben: (1) Sitzwechsel („domicile“) zählt nicht mehr als Umbenennung, die Ersatz-Firmen (z. B. MA, ROP, FTI) sind erst ab ihrem eigenen Eintritt wählbar (`daten.py`). (2) Der Zufall tauscht so viel wie die gewählte Variante: Die Zufallspunkte haben ein Gedächtnis, jeden Monat wird nur ein Anteil q neu gezogen, q wird vorher so geeicht, dass der Umschlag im Prüfen dem der Strategie entspricht (`suche.py`, Tests 11 und 12). Sonst unverändert: Plan, Gitter, Gates, 200 Zufallsläufe, venv numpy 2.5.5 / pandas 3.1.2, `nice -n 15`, 5 Kerne.

**Urteil unverändert: Keine Familie besteht. Siegel nicht geöffnet.** Vergleich „Stichtag-Mitglieder halten“ wie vorher: Calmar 0,39.

| Familie | gewählt (N, W, F) | Prüfen %/Monat | DD | Calmar | Gates | Umschlag Strategie / q | Zufall p (vorher) | Urteil |
|---|---|---|---|---|---|---|---|---|
| C5 Momentum | 20, 189, 200 | +1,23 | 21,2 % | 0,75 | DD > 20 %, Nachbar (20, 252, 200) nur 0,38 | 34 % / 0,30 | **0,085** (0,020) | verworfen |
| C6a Geringe Schwankung | 10, 315, 250 | +0,75 | 18,4 % | 0,51 | alle bestanden | 13 % / 0,09 | **0,716** (0,124) | verworfen (Zufall) |
| C6b 52-Wochen-Hoch | 15, 315, 200 | +0,45 | 27,6 % | 0,20 | Calmar unter Vergleich, DD, Nachbarn, Kosten | 89 % / 0,92 | 0,910 (0,945) | verworfen |
| C6c Kombination | 15, 252, 200 | +0,54 | 17,9 % | 0,37 | Calmar unter Vergleich, Kosten | 60 % / 0,59 | 0,716 (0,448) | verworfen |

- Die Datenkorrektur ändert die gewählte Variante bei C5, C6a und C6b. C5 sieht dadurch etwas besser aus (Calmar 0,75), scheitert aber weiter am Rücksetzer und an einem schwachen Nachbarn, und schlägt den fairen Zufall nicht (p 0,085).
- C6a bestätigt die Nachprüfung: Mit gleichem Umschlag ist die Auswahl nicht besser als Zufall mit demselben Trendfilter (p 0,72, Oliver schätzte rund 0,6). Der Vorteil kommt aus dem Filter.
- Offen bleiben die kleinen Punkte (14 Rückkehrer, Gleichstand nach Alphabet in C6b, `--kerne` unter Windows, Siegel-Sperre ohne Hürden-Prüfung). Sie ändern das Urteil nicht.

## Nachprüfung der Nachrechnung (Olivers Prüf-Agent, 2026-12-29, PR #31)
Beide Korrekturen stimmen, das Urteil hält auch auf bereinigten Daten. **Vor der nächsten Suche mit `sim/aktien` noch beheben** (Einzelheiten am PR):
1. **Kurse einer anderen Firma:** Yahoo führt unter `SW` vor dem 2024-07-08 Smurfit Kappa, die Liste meint dort WestRock. `IR` zeigt ab 2017 Gardner Denver. Bis 2009 betrifft es auch `CPWR`, `EP`, `GAP` und `GIC`. Ohne diese Kurse gewinnt bei C5 (15, 189, 200) mit Calmar 0,70 und 23,4 % Rücksetzer.
2. **Zufall eher noch zu leicht:** Alle drei Fenster W nutzen dieselben Zufallszahlen. Bekommt jeder Titel den Signalverlauf eines anderen, steigt p bei C5 auf 0,17. C6a bleibt bei 0,60 bis 0,82.
3. **Alter Zwischenspeicher:** Nach einer Änderung an der Liste immer `python -m sim.aktien daten --neu`, sonst rechnet die Suche still mit der alten `markt.pkl`.

## Drei Funde aus PR #31 behoben, nachgerechnet (Dilaras Claude, 2026-12-29, Branch `dilara/aktien-funde`)

Behoben (`daten.py`, `suche.py`, Tests 12 bis 14):
1. **Fremde Kurse:** Tabelle `FREMD` (SW vor 2024-07-08, IR 2017 bis 2020-03-02, ELV 2001 bis 2004, GAP, GIC, EP, CPWR ganz) plus Suchfilter: Beginnt die Mitgliedszeit mehr als 90 Tage vor dem ersten Kurs und gibt es Kurse in der Mitgliedszeit, fällt sie weg. Ausnahmen nach Nachsehen: MAR, FOX, FOXA, NWSA, UA. ELV kam dabei neu dazu (Kurse von Anthem für WellPoint Health Networks). Weg sind 1 bis 2 Titel je Tag.
2. **Zufall:** Jeder Titel bekommt den ganzen Signalverlauf eines anderen (eine Vertauschung je Lauf, für alle W gleich). Umschlag stellt sich damit von selbst ein (C5: Strategie 34 %, Zufall 33 %). Das alte q-Eichen ist entfernt.
3. **Zwischenspeicher:** `markt.pkl` trägt eine Fassung (Code von `daten.py` und Liste). Passt sie nicht, wird neu gebaut, `--neu` ist nicht mehr nötig.

**Urteil unverändert: Keine Familie besteht. Siegel nicht geöffnet.** Vergleich Calmar 0,39. 200 Zufallsläufe, 5 Kerne, `nice -n 15`.

| Familie | gewählt (N, W, F) | Prüfen %/Monat | DD | Calmar | Gates verfehlt | Zufall p (vorher) |
|---|---|---|---|---|---|---|
| C5 Momentum | 15, 189, 200 | +1,26 | 23,4 % | 0,70 | DD, Nachbar (15, 252, 200) 0,37 | **0,229** (0,085) |
| C6a Geringe Schwankung | 10, 315, 250 | +0,75 | 18,4 % | 0,51 | keine | 0,841 (0,716) |
| C6b 52-Wochen-Hoch | 15, 315, 200 | +0,51 | 27,4 % | 0,23 | Vergleich, DD, Nachbarn, Kosten | 0,940 (0,910) |
| C6c Kombination | 15, 252, 200 | +0,55 | 17,9 % | 0,38 | Vergleich, Kosten | 0,851 (0,716) |

- C5 trifft die Zahlen aus Olivers Nachprüfung genau (Calmar 0,70, DD 23,4 %). p liegt mit 0,23 nahe an seinen 0,17.
- Schluss für die Einzelaktien-Familien: Was nach Vorteil aussieht, kommt aus dem Trendfilter, nicht aus der Auswahl. Weitere Varianten dieser vier lohnen nicht.
