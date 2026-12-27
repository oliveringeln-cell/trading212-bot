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
