# Taktik-Suche 2: „Geteiltes Konto“ und „Trend je Anlage“

Stand: 2026-12-27 · Oliver · Werkzeug: `sim/suche/` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Vorgänger: `taktik-suche-1.md`

**Zwischenstand vor dem Öffnen des Siegels von D.** Fertig sind: Regeltext von D und alles, was vorab festgelegt war (ganz unten, unverändert). Der Bericht folgt.

## Regeltext Kandidat D („Geteiltes Konto“: 70 % nach A, 30 % Rotation)

Nur Kauf, kein Hebel, kein Stop. Gehandelt werden sechs Euro-ETFs an Xetra: **SXRV.DE** (Nasdaq-100), **SXR8.DE** (S&P 500), **EXS1.DE** (DAX), **4GLD.DE** (Gold), **IUSM.DE** (US-Staatsanleihen, 7 bis 10 Jahre) und **XEON.DE** (Geldmarkt in Euro).

**Begriffe**
- *Handelstag:* ein Tag, an dem die ersten fünf ETFs alle einen Schlusskurs haben. Alle Tageszahlen unten zählen nur solche Tage.
- *Wert* eines ETF: Schlusskurs mit wieder angelegten Ausschüttungen (bei Yahoo „Adj Close“). Das macht nur bei IUSM einen Unterschied.
- *Davor* heißt immer: bis zum letzten Schluss vor dem Handelstag, nie ein Kurs vom selben Tag.

**Teil A, 70 % des Kontos, an jedem Handelstag**
1. Soll A = a × min(1, 20 / s), genau wie im Regeltext von Kandidat A (`taktik-suche-1.md`, Schritte 1 bis 3, aus dem Index `^NDX`). Dieser Teil liegt im Nasdaq oder ist bar.

**Teil Rotation, 30 % des Kontos, nur am ersten Handelstag jedes Monats** (bis zum nächsten Monat gilt die Entscheidung weiter)

2. Stärke je ETF (ohne XEON) = Wert am letzten Handelstag davor / Wert 126 Handelstage früher − 1.
3. Zugelassen ist ein ETF nur, wenn sein letzter Wert davor strikt über dem Durchschnitt seiner letzten 200 Werte liegt (der letzte zählt mit).
4. Die zwei stärksten zugelassenen ETFs bekommen je einen Platz. Ein Platz = 15 % des Kontos.
5. Bleibt ein Platz frei: Geldmarkt (XEON), wenn dessen Wert über die letzten 63 Handelstage um mehr als 0,1 % gestiegen ist, sonst bar.

**Zusammen:** Soll Nasdaq = 0,7 × Soll A, dazu 15 %, falls der Nasdaq einen Platz hat. Bei allen anderen ETFs ist das Soll ihr Platz.

**An jedem Handelstag zur Eröffnung**

6. Ist = Wert der Anteile geteilt durch den Kontowert, beides zum Eröffnungskurs.
7. Je ETF: Ist das Soll 0, alles verkaufen. Sonst nur handeln, wenn Soll und Ist mehr als 5 Prozentpunkte auseinanderliegen, dann genau auf Soll.
8. Erst alle Verkäufe, dann die Käufe. Reicht das Geld nicht, werden alle Käufe im gleichen Verhältnis gekürzt.
9. Gibt es keinen frischen Eröffnungskurs (leer oder genau der Vortagesschluss), zum Schlusskurs dieses Tages handeln.

Kosten und übrige Annahmen wie bei A. **Halber Einsatz:** alle Soll-Werte halbieren, Schwelle 2,5 statt 5 Punkte.

**Prüfpunkte für den Nachbau**

| Handelstag (ETF-Schluss davor) | Soll A | Stärke der zugelassenen ETFs | Soll |
|---|---|---|---|
| 2013-01-02 (2012-12-28) | 33,3 % | EXS1 18,5 % | SXRV 23,3 %, EXS1 15 %, Rest bar |
| 2020-03-02 (2020-02-28) | 45,5 % | SXRV 11,2 %, IUSM 4,2 %, 4GLD 4,0 % | SXRV 46,8 %, IUSM 15 %, Rest bar |
| 2020-04-01 (2020-03-31) | 0 % | IUSM 8,8 %, 4GLD 7,6 % | IUSM 15 %, 4GLD 15 %, Rest bar |
| 2020-12-01 (2020-11-30) | 84,6 % | SXRV 17,2 %, SXR8 7,0 %, EXS1 3,2 % | SXRV 74,2 %, SXR8 15 %, Rest bar |

- Start am 2020-01-02 mit leerem Konto: SXRV 85 %, SXR8 15 %. Dann 02-03 SXR8 auf 0 und 4GLD auf 15 %, 02-25 SXRV auf 74,7 %, 02-26 auf 53,4 %, 03-02 auf 46,8 % (dazu 4GLD auf 0, IUSM auf 15 %), 03-03 SXRV auf 42,3 %, 03-10 auf 15 %, 03-11 auf 33,8 %, 03-12 auf 15 %, 04-01 auf 0 (dazu 4GLD auf 15 %). Im ganzen Jahr 53 Aufträge.
- 2013-01-02 bis 2020-12-30: 1,036 % pro Monat, Rücksetzer −15,07 %, 153 Verkäufe, 312 Aufträge.

Diese Zahlen stammen aus dem zweiten Programm `sim/suche/gegenprobe.py`. Es ist nur nach diesem Text geschrieben, benutzt nichts aus dem Werkzeug und liest Nasdaq und S&P 500 aus dem Kerzen-Archiv statt aus den Forschungsdateien. Es trifft das Werkzeug genau.

## Vorab festgelegt (vor der ersten Rechnung, Commit `6719ff9`)

**Frage:** Gibt es eine bessere Taktik als Kandidat A („H1 mit Schwankungs-Bremse“)? Ziel des Nutzers: 1 % pro Monat bei höchstens 10 bis 15 % Rücksetzer.

### Familie D: Geteiltes Konto (18 Varianten)
- **Idee:** Ein fester Teil des Kontos läuft nach A, der andere nach einer einfachen ETF-Rotation. Beide Teile sind für sich gerechnet, ihre Zielgewichte werden zusammengezählt.
- **Warum es funktionieren sollte:** A und die Rotation hatten ihre schlechtesten Zeiten zu verschiedenen Zeiten (A ab 2000, die Rotation 1985 bis 1988). Zusammen sollte das Konto weniger tief fallen als jeder Teil allein.
- **Teil A:** Regeltext aus `taktik-suche-1.md`, keine Zahl geändert. Freies Geld von A bleibt bar.
- **Teil Rotation:** am ersten Handelstag des Monats die stärksten aus Nasdaq, S&P 500, DAX, Gold und US-Staatsanleihen, jede nur über ihrem eigenen 200-Tage-Durchschnitt, Plätze gleich groß, freie Plätze in den Geldmarkt.
- **Handelsschwelle:** eine für das ganze Konto, 5 Punkte. Das ist die Schwelle von A bei halbem Einsatz und die der Rotation in Familie B.

| Frei wählbar | Werte |
|---|---|
| Anteil von A | 30, 50, 70 % |
| Rückblick der Rotation | 6 Monate, Mittel aus 3, 6 und 12 Monaten, 12 Monate |
| Plätze der Rotation | 2, 3 |

Filter, gleich große Plätze und Monatstakt sind fest. Sie stammen von der Rotation mit dem besten Wert auf „Lernen“ in Familie B.

### Familie E: Trend je Anlage (24 Varianten)
- **Idee:** Nasdaq, S&P 500, DAX, Gold und US-Staatsanleihen bekommen je einen festen Platz im Konto. Jeder Platz ist zu dem Anteil investiert, zu dem die Anlage über ihren drei eigenen Durchschnitten liegt (0, ⅓, ⅔ oder ganz, wie H1). Freies Geld geht in den Geldmarkt, nie an die anderen Anlagen.
- **Warum es funktionieren sollte:** Aktien, Gold und Anleihen fallen selten zusammen, und lange Abstürze laufen unter dem eigenen Durchschnitt.
- **Durchschnitt woraus:** Aktien aus dem Index in seiner Heimatwährung, Gold und Anleihen aus dem Kurs in Euro.

| Frei wählbar | Werte |
|---|---|
| Durchschnitte (Tage) | die sechs Trios aus Familie A: 20/50/100, 50/100/150, 50/150/200, 100/150/200, 100/200/250, 150/200/250 |
| Größe der Plätze | alle gleich, oder nach 1 / Schwankung der letzten 63 Tage |
| Handelsschwelle | 2 oder 4 Punkte (die 10 und 20 Punkte aus Familie A, auf ein Fünftel des Kontos umgerechnet) |

### Gleich wie in Suche 1, nichts angepasst
Bewertungsformel, glatter Wert, Auswahl, Gates, Zeiträume, Kosten (0,1 % je Rundreise) und Daten stehen in `taktik-suche-1.md`, Abschnitt „Vorab festgelegt“. Für beide Familien gilt:
- **Lernen** bis 2012 auf denselben acht Körben wie Familie B (Euro-Anleger ab 1971, Dollar-Anleger ab 1962, je mit allen Anlagen, ohne Gold, ohne Anleihen, ohne Nasdaq). Vor 1971 gibt es keinen Nasdaq, dort bleibt der Teil von A bar.
- **Auswahl:** die 20 Varianten mit dem höchsten glatten Wert auf „Lernen“ (bei D also alle 18), dann die Gates, dann der höchste glatte Wert über beide Zeiträume.
- **Gates** auf „Prüfen“ (2013–2020) mit echten Euro-ETFs an Xetra: SXRV.DE, SXR8.DE, EXS1.DE, 4GLD.DE, IUSM.DE, XEON.DE. Zu schlagen sind Nasdaq halten **und** die feste Mischung der fünf Anlagen.

### Zufallsvergleich nach der neuen, strengeren Regel
| Zufallsmarkt | Zahl der Suchen je Familie | bestanden bei |
|---|---|---|
| 4-Wochen-Stücke | 5.000 | p höchstens 1 % |
| 12-Wochen-Stücke | 5.000 | p höchstens 5 % |

Beides muss gelten. Er wird auch gerechnet, wenn die Gates schon verfehlt sind.

### Siegel (ab 2021)
Geht nur auf, wenn Gates und beide Zufallsvergleiche bestanden sind, einmal je Familie, mit einem vorher committeten Kandidaten. Die Siegel von B und C bleiben zu.

### Was wir schon wussten (macht D leichter, als die Zahlen zeigen)
1. Die Idee zu D stammt aus dem Rückblick auf Suche 1. Dass beide Teile zu verschiedenen Zeiten schwach waren, ist gesehen, nicht vorhergesagt.
2. A ist aus 540 und die Rotation aus 216 Varianten auf denselben Kursen ausgesucht. Der Zufallsvergleich von D zählt nur die 18 neuen.
3. Zahlen von A ab 2021 sind bekannt (1,18 % pro Monat, −12,4 %). Der versiegelte Zeitraum wäre für D also nur zum Teil neu.
4. Auf S&P 500 und DAX war die Drittel-Regel seit 2013 schlechter als Halten. Das spricht gegen E.

**Zusatzfrage zu Punkt 2, nur Information:** Besteht D alles, wird die ganze Kette auf Zufallsmärkten wiederholt (erst A aus 540, dann die Rotation aus 216, dann D aus 18 Varianten, je 1.000-mal). Liegt p dort über 5 %, steht das als Warnung oben im Bericht.

### Was im Bericht „besser als A“ heißt
Alle Gates und beide Zufallsvergleiche bestanden **und** ein höherer Calmar als A in beiden Zeiträumen: 2013–2020 mit echten ETFs und 1972–2020 im Nachbau in Euro. Verglichen wird außerdem mit H1, Nasdaq halten und halb Nasdaq, halb US-Anleihen, bei vollem und halbem Einsatz.
