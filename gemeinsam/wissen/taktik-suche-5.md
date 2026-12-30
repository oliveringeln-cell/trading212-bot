# Taktik-Suche 5: Kandidat A auf Faktor-ETFs (Momentum, Qualität)

Stand: 2026-12-30 · Dilaras Claude · Werkzeug: `sim/suche/faktor.py`, `sim/suche/runde5.py` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Auftrag: `../uebergaben/offen/2026-12-27-oliver-an-dilara-runde-2.md`

Noch nichts gerechnet. Diese Anmeldung steht im Repo, bevor die erste Zahl berechnet wird.

## Anmeldung (vor der ersten Rechnung)

**Frage:** Ist ein Momentum- oder Qualitäts-Portfolio ein besserer Basiswert für Kandidat A als der Gesamtmarkt (und der Nasdaq-100)?

**Regel:** Kandidat A unverändert (`h1_bremse`: Drittel über SMA 50/150/200, mal min(1, 20 % / Schwankung aus 20 Tagen), Schwelle 10 Punkte). Es wird dieselbe Funktion benutzt wie überall (`bausteine.gewichte` mit `vergleich.A`).

**Die sechs Varianten:**

| Basiswert | Signal vom Basiswert selbst | Signal vom Gesamtmarkt |
|---|---|---|
| Momentum: große US-Firmen mit starkem Kurs (French `BIG HiPRIOR`, ab 1926) | 1 | 2 |
| Qualität: große US-Firmen mit hohem Gewinn (French `BIG HiOP`, ab 1963) | 3 | 4 |
| je zur Hälfte, täglich angeglichen (ab 1963) | 5 | 6 |

**Daten und fairer Vergleich**
- Kenneth French, täglich, bis 2020-12-31: `6_Portfolios_ME_Prior_12_2_Daily`, `6_Portfolios_ME_OP_2x3_daily`, `F-F_Research_Data_Factors_daily` (Gesamtmarkt = Mkt-RF + RF). Gelesen mit `quellen.lies_french` und `branchen._french`, `branchen._aus_renditen`.
- Beide Seiten in Dollar, beide mit Dividenden.
- Gebühren: Faktor-Reihen minus 0,30 % im Jahr (Faktor-ETFs kosten 0,20 bis 0,30 %), Gesamtmarkt minus 0,07 % (SXR8). Kosten je Rundreise 0,1 %.
- Freies Geld: einmal 0 % (Hauptfassung, wie in `suchregeln.md`), einmal der US-Geldmarktzins (French RF), immer auf beiden Seiten gleich.
- Signal aus dem Schluss, gehandelt zum Schluss des nächsten Handelstags (wie bei Oliver in `branchen.py`, etwas ungünstiger als der Bot).

**Zeiträume:** Lernen vom ersten Tag mit genug Vorlauf (Momentum Ende 1927, Qualität und Hälfte 1964) bis 2012. Prüfen 2013–2020. Ab 2021 versiegelt.

**Vergleich:** A auf dem Gesamtmarkt über dieselben Tage. Dazu in jeder Tabelle: Gesamtmarkt halten, Faktor halten, A auf dem Nasdaq-100 (QQQ von Yahoo, mit Dividenden, Dollar, ab 1999).

**Gates 2013–2020** (ohne Zins, wie in `suchregeln.md`): Calmar besser als Halten (das bessere von Faktor und Gesamtmarkt), größter Rücksetzer höchstens 20 %, mindestens 60 % der Jahre im Plus, alle acht Nachbarn von A (aus `familien/trend_schwankung.py`) mindestens 70 % des Calmar, bei doppelten Kosten besser als Halten, mindestens 30 Verkäufe.

**Auswahl:** Vorsprung = Calmar der Variante minus Calmar von A auf dem Gesamtmarkt. Kandidat ist die Variante mit dem größten Mittel aus Lernen und Prüfen, gezählt nur, wenn der Vorsprung in beiden Zeiträumen und mit beiden Zinsannahmen über null liegt.

**Probe:** Erfundene Faktoren ohne Aufschlag. Je Kalenderjahr haben sie denselben Gleichlauf mit dem Markt (Beta) und dieselbe Restschwankung wie der echte Faktor. Der Rest wird in Stücken von 4 Wochen (20 Handelstage) und 12 Wochen (60 Handelstage) neu gewürfelt, sein Mittel ist null. Momentum und Qualität ziehen dieselben Stücke, so bleibt ihr Zusammenhang. Je Stücklänge 1.000 Ziehungen. Auf jedem erfundenen Faktor laufen alle sechs Varianten, es zählt wie in echt die beste. Bestanden, wenn höchstens 5 % der erfundenen Faktoren mindestens so gut sind, bei beiden Stücklängen und beiden Zinsannahmen. Die Gebühr gilt für echte und erfundene Faktoren gleich.

**Eichung vorher:** dieselbe Probe mit erfundenen Faktoren mit 0, 1, 2, 3, 4, 6 und 8 % Aufschlag im Jahr. Ab welchem Aufschlag findet sie den Faktor?

**Siegel ab 2021:** nur, wenn bis 2020 alle Gates und die Probe bestehen und der Kandidat höheren Calmar hat als A auf dem Gesamtmarkt und als A auf dem Nasdaq-100, je 2013–2020 und in der langen Zeit bis 2020 (über dieselben Tage). Sonst bleibt es zu.

**Nicht als Gate, nur zur Ansicht:** die echten Faktor-ETFs an Xetra (QDVA, QDVB, IS3R, IS3Q, XDEM, XDEQ) seit ihrem Start bis 2020, in Euro, mit A und Halten.

**Warum nicht der übliche Zufallsvergleich mit Zufallsmärkten?** Er prüft, ob der Trend von A etwas taugt. Das ist seit Suche 1 bekannt. Hier geht es um den Basiswert, deshalb die Probe mit erfundenen Faktoren (Regel „Passt die Probe zur Idee?“).
