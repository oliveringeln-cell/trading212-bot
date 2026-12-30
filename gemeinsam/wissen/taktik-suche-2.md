# Taktik-Suche 2: „Geteiltes Konto“ und „Trend je Anlage“

Stand: 2026-12-30 · Oliver · Werkzeug: `sim/suche/` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Vorgänger: `taktik-suche-1.md`

## Kurzfassung

**Gesucht** war eine bessere Taktik als Kandidat A („H1 mit Schwankungs-Bremse“).

**Eine bessere haben wir nicht gefunden, aber eine zweite, die seit 2013 gleich gut ist: Kandidat D („Geteiltes Konto“).** Er hat alle Prüfungen bestanden, auch den versiegelten Zeitraum ab 2021. „Besser als A“ hieß vorab: höherer Calmar 2013–2020 **und** 1972–2020. 2013–2020 verfehlt D das knapp (0,87 gegen 0,88). Familie E („Trend je Anlage“) ist an den Gates gescheitert.

| Familie | Varianten | Zufall, 4-Wochen-Stücke (erlaubt 1 %) | Zufall, 12-Wochen-Stücke (erlaubt 5 %) | Gates 2013–2020 | Siegel (ab 2021) | Urteil |
|---|---|---|---|---|---|---|
| D Geteiltes Konto | 18 | bestanden, p = 0,02 % | bestanden, p = 0,7 % | 1 von 18 besteht, hauchdünn | geöffnet, alle 6 Gates bestanden | **Kandidat, gleichauf mit A** |
| E Trend je Anlage | 24 | bestanden, p = 0,08 % | bestanden, p = 1,0 % | 0 von 20 bestehen | bleibt zu | gescheitert |

**Kandidat D in zwei Sätzen:** 70 % des Kontos laufen nach A. Mit den anderen 30 % kauft er am Anfang jedes Monats die zwei stärksten von fünf ETFs (Nasdaq, S&P 500, DAX, Gold, US-Staatsanleihen), solange sie über ihrem 200-Tage-Durchschnitt liegen.

| In Euro, nach Kosten, voller Einsatz | | D | A | H1 | Nasdaq halten | halb Nasdaq, halb US-Anleihen |
|---|---|---|---|---|---|---|
| 2013–2020, echte ETFs | Ø Monat | 1,04 % | 1,08 % | 1,15 % | 1,79 % | 1,11 % |
| | größter Rücksetzer | −15,1 % | −15,6 % | −20,6 % | −28,4 % | −13,1 % |
| | Calmar | 0,87 | 0,88 | 0,71 | 0,84 | 1,08 |
| 2021 bis 2026-12-23, echte ETFs, versiegelt | Ø Monat | 1,19 % | 1,18 % | 1,20 % | 1,29 % | 0,73 % |
| | größter Rücksetzer | −12,5 % | −12,4 % | −14,7 % | −31,3 % | −20,5 % |
| | Calmar | 1,21 | 1,22 | 1,05 | 0,53 | 0,45 |
| 1972–2020, Nachbau aus Indexdaten | Ø Monat | 0,92 % | 0,83 % | 0,92 % | 0,91 % | 0,78 % |
| | größter Rücksetzer | −23,1 % | −30,8 % | −47,6 % | −83,1 % | −49,7 % |
| | Calmar | 0,50 | 0,34 | 0,24 | 0,14 | 0,20 |

**Was das heißt**
- **Seit 2013 liegen D und A gleichauf,** bei der Rendite und beim Rücksetzer. Ab 2021 verdienten beide etwas weniger als Nasdaq halten und fielen dabei höchstens 12 bis 13 statt 31 %.
- **Der Vorteil von D steckt nur in der langen Rechnung ab 1972:** höchstens 23 statt 31 % Rücksetzer. Diese Zeit kannten wir aber schon, als die Idee entstand.
- **Der Vorsprung vor Nasdaq halten war 2013–2020 hauchdünn.** Fängt man in einem anderen Monat zwischen 2011 und 2018 an, hält er nur in 21 von 85 Fällen (A: 24). Er ist auch weg, wenn D zum Schluss statt zur Eröffnung handelt, einen Tag später, oder wenn die Rotation nicht am ersten Handelstag des Monats entscheidet. Ab 2021 hält er in allen diesen Fällen, einmal nur ganz knapp.
- **Das Einfachste war 2013–2020 besser als D und A:** halb Nasdaq, halb US-Anleihen (Calmar 1,08). Danach fiel es weit zurück (0,45), weil 2022 Aktien und Anleihen zusammen fielen.

**Abstand zum Ziel (1 % pro Monat bei höchstens 10 bis 15 % Rücksetzer)**
- **Seit 2013 praktisch erreicht, aber in sehr guten Nasdaq-Jahren:** 1,04 % pro Monat bei −15,1 % (2013–2020) und 1,19 % bei −12,5 % (ab 2021). Einzelne Jahre lagen trotzdem weit darunter: 2022 −11,1 %, 2026 bisher 5,8 %.
- **Über 1972–2020 klar verfehlt:** 0,92 % pro Monat bei −23,1 %. Von 2000 bis 2009 wären es nur 0,13 % pro Monat gewesen. So eine Zeit kann wiederkommen.
- **Unter 10 % Rücksetzer blieb D seit 2013 nur mit halbem Einsatz,** und dann bleiben rund 0,6 % pro Monat.
- Keine der 42 Varianten schaffte 1 % pro Monat bei höchstens 15 % Rücksetzer, weder 2013–2020 noch 1972–2020. D verfehlt es 2013–2020 um 0,1 Punkte.

**Empfehlung:** A bleibt erste Wahl. Er bringt seit 2013 dasselbe mit einem ETF statt sechs und mit 27 statt 39 Aufträgen im Jahr. D wäre vor allem eine Absicherung gegen einen langen Nasdaq-Absturz. Dilaras Claude hat ihn nachgerechnet und bestätigt (`gegenrechnung-d.md`), seit 2026-12-30 hat er ein eigenes Papierkonto (siehe „Papierhandel“). Kein echtes Geld, das entscheidet Dilara.

Begriffe: *Rücksetzer* = Verlust vom letzten Hoch. *Calmar* = Jahresrendite geteilt durch größten Rücksetzer, höher ist besser. *Gates* = die sechs Mindestanforderungen aus `suchregeln.md`. *Zufallsmarkt* = echte Kursstücke, neu zusammengewürfelt, sodass es keine langen Trends mehr gibt. *p* = Anteil der Suchen auf Zufallsmärkten, die mindestens so gut abschneiden. *Siegel* = Kurse ab 2021, die je Familie nur einmal angesehen werden dürfen.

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
- 2021-01-04 bis 2026-12-23 (Siegel geöffnet): 1,185 % pro Monat, Rücksetzer −12,52 %, 112 Verkäufe, 230 Aufträge.
- Aktuelles Signal: Am 2026-12-23 war das Soll SXR8 15 %, IUSM 15 %, Rest bar. Mit dem US-Schluss vom 2026-12-24 steigt Soll A auf 22,9 %, dazu kommen dann 16,0 % SXRV (0,7 × 22,9 %).

Diese Zahlen stammen aus dem zweiten Programm `sim/suche/gegenprobe.py`. Es ist nur nach diesem Text geschrieben, benutzt nichts aus dem Werkzeug und liest Nasdaq und S&P 500 aus dem Kerzen-Archiv statt aus den Forschungsdateien. Es trifft das Werkzeug genau.

## Vergleich mit A, H1 und einfachem Halten

Ø Monat / größter Rücksetzer / Calmar, in Euro, nach Kosten.

**Voller Einsatz**

| | 2013–2020, echte ETFs | 2021 bis 2026-12-23, echte ETFs | 1972–2020, Nachbau |
|---|---|---|---|
| **D Geteiltes Konto** | 1,04 % / −15,1 % / 0,87 | 1,19 % / −12,5 % / 1,21 | 0,92 % / −23,1 % / 0,50 |
| Kandidat A | 1,08 % / −15,6 % / 0,88 | 1,18 % / −12,4 % / 1,22 | 0,83 % / −30,8 % / 0,34 |
| H1 | 1,15 % / −20,6 % / 0,71 | 1,20 % / −14,7 % / 1,05 | 0,92 % / −47,6 % / 0,24 |
| Nasdaq halten | 1,79 % / −28,4 % / 0,84 | 1,29 % / −31,3 % / 0,53 | 0,91 % / −83,1 % / 0,14 |
| halb Nasdaq, halb US-Anleihen | 1,11 % / −13,1 % / 1,08 | 0,73 % / −20,5 % / 0,45 | 0,78 % / −49,7 % / 0,20 |
| feste Mischung: alle fünf Anlagen zu gleichen Teilen | 0,87 % / −20,3 % / 0,54 | 0,96 % / −13,3 % / 0,91 | 0,77 % / −49,0 % / 0,20 |
| E Trend je Anlage (gescheitert) | 0,52 % / −13,4 % / 0,48 | nicht gerechnet, Siegel zu | 0,68 % / −15,0 % / 0,57 |
| nur die Rotation aus D | 0,93 % / −18,6 % / 0,63 | nicht gerechnet, Siegel von B zu | 1,06 % / −28,5 % / 0,47 |

**Halber Einsatz** (die andere Hälfte bleibt Bargeld ohne Zins)

| | 2013–2020, echte ETFs | 2021 bis 2026-12-23, echte ETFs | 1972–2020, Nachbau |
|---|---|---|---|
| **D Geteiltes Konto** | 0,54 % / −7,8 % / 0,86 | 0,62 % / −6,5 % / 1,19 | 0,48 % / −12,1 % / 0,49 |
| Kandidat A | 0,56 % / −8,1 % / 0,86 | 0,62 % / −6,4 % / 1,21 | 0,44 % / −15,1 % / 0,36 |
| H1 | 0,60 % / −11,2 % / 0,66 | 0,63 % / −7,7 % / 1,02 | 0,50 % / −27,1 % / 0,23 |
| Nasdaq halten | 1,23 % / −23,4 % / 0,68 | 0,79 % / −18,3 % / 0,54 | 0,79 % / −82,0 % / 0,12 |
| halb Nasdaq, halb US-Anleihen | 0,58 % / −6,9 % / 1,04 | 0,40 % / −10,3 % / 0,47 | 0,43 % / −28,8 % / 0,18 |
| feste Mischung aller fünf Anlagen | 0,45 % / −10,6 % / 0,52 | 0,51 % / −6,9 % / 0,91 | 0,41 % / −28,1 % / 0,18 |
| E Trend je Anlage (gescheitert) | 0,27 % / −6,8 % / 0,47 | nicht gerechnet | 0,35 % / −7,8 % / 0,55 |

Beim Nasdaq heißt halber Einsatz: einmal für die Hälfte kaufen und nie angleichen. Über Jahrzehnte wächst dieser Teil dem Bargeld davon, deshalb hilft es dort kaum.

**Je Jahr seit 2021 (D / A / H1 / Nasdaq halten):** 2021 29,4 / 25,9 / 29,8 / 38,5 % · 2022 −11,1 / −9,6 / −12,3 / −30,1 % · 2023 29,5 / 35,5 / 36,1 / 51,2 % · 2024 29,2 / 28,5 / 29,3 / 33,5 % · 2025 14,1 / 7,9 / 9,3 / 7,0 % · 2026 5,8 / 8,3 / 7,4 / 19,7 %.

**Jahrzehnte** (Nachbau in Euro, Ø Monat / größter Rücksetzer)

| | D | E | A | H1 | Nasdaq halten |
|---|---|---|---|---|---|
| 1973–1981 | 1,04 / −21,3 % | 0,90 / −11,8 % | 0,92 / −21,0 % | 0,92 / −21,0 % | 0,19 / −66,5 % |
| 1982–1989 | 0,89 / −20,8 % | 0,82 / −14,2 % | 0,92 / −20,5 % | 0,91 / −20,9 % | 0,89 / −45,4 % |
| 1990–1999 | 1,58 / −20,7 % | 0,90 / −12,6 % | 1,49 / −20,1 % | 1,92 / −25,0 % | 2,49 / −38,5 % |
| 2000–2009 | 0,13 / −23,1 % | 0,33 / −9,7 % | −0,04 / −30,8 % | −0,06 / −47,6 % | −0,85 / −83,1 % |
| 2010–2020 | 0,94 / −16,2 % | 0,53 / −15,0 % | 0,90 / −17,6 % | 0,94 / −21,0 % | 1,68 / −30,1 % |

## Familie D im Detail

| Gate | Prüfen 2013–2020 | Versiegelt ab 2021 |
|---|---|---|
| Calmar besser als Nasdaq halten und als die feste Mischung | 0,874 gegen 0,835 und 0,538 | 1,21 gegen 0,53 und 0,91 |
| Rücksetzer höchstens 20 % | −15,1 % | −12,5 % |
| mindestens 60 % der Jahre im Plus | 8 von 8 | 5 von 6 |
| schwächster Nachbar mindestens 70 % des Calmar | 85 % | 91 % |
| bei doppelten Kosten besser als beide | 0,841 gegen 0,835 | 1,16 gegen 0,91 |
| mindestens 30 Verkäufe | 153 | 112 |

**D besteht die Gates 2013–2020, weil er zu 70 % aus A besteht.** In der langen Rechnung waren die Varianten mit viel Rotation am besten, 2013–2020 war es umgekehrt: Mit 30 % A lag der Calmar bei 0,53 bis 0,78, mit 50 % bei 0,62 bis 0,84, mit 70 % bei 0,72 bis 0,87. In der Rangliste der Suche („glatter Wert“, alle Märkte und Zeiten bis 2020) steht der Kandidat deshalb nur auf Platz 13 von 18.

**Fallen beide Teile wirklich zu verschiedenen Zeiten? Nur halb.** (Nachbau in Euro, Ergebnis / größter Rücksetzer)

| | nur A | nur die Rotation | D zusammen |
|---|---|---|---|
| 1973/74 | −5,4 / −7,7 % | 39,1 / −16,9 % | 8,0 / −7,4 % |
| 1985–1988 | 14,4 / −20,5 % | −0,2 / −24,1 % | 9,0 / −20,8 % |
| Juli bis Oktober 1998 | −12,1 / −17,1 % | −16,3 / −28,5 % | −13,5 / −20,7 % |
| 2000–März 2003 | −24,1 / −27,5 % | −9,1 / −22,9 % | −18,6 / −22,9 % |
| Oktober 2007–März 2009 | −9,1 / −16,1 % | −4,1 / −20,2 % | −7,3 / −15,2 % |
| Februar–April 2020 | −4,3 / −15,5 % | −0,7 / −16,2 % | −3,2 / −15,8 % |

In langen Krisen gleichen sich die Teile zum Teil aus, weil die Rotation Zeit hat, auf Gold, Anleihen oder den Geldmarkt zu wechseln. In schnellen Einbrüchen fallen beide zusammen: Die Rotation wechselt nur einmal im Monat und hält vorher meist selbst Aktien. 2013–2020 hatte sie in 74 % der Monate den Nasdaq im Depot, also dasselbe wie A.

**Wie empfindlich ist D?** (Ø Monat / größter Rücksetzer / Calmar, echte ETFs)

| | 2013–2020 | ab 2021 |
|---|---|---|
| so wie im Regeltext | 1,04 % / −15,1 % / **0,87** | 1,19 % / −12,5 % / **1,21** |
| Handel zum Schluss desselben Tages | 1,00 % / −15,8 % / 0,80 | 1,20 % / −13,7 % / 1,12 |
| Handel einen Tag später | 0,98 % / −17,4 % / 0,72 | 1,16 % / −13,7 % / 1,08 |
| Rotation entscheidet am 6. Handelstag des Monats | 1,07 % / −18,8 % / 0,73 | 1,12 % / −14,2 % / 1,01 |
| … am 11. Handelstag | 1,00 % / −18,5 % / 0,69 | 1,13 % / −15,8 % / 0,915 |
| … am 16. Handelstag | 0,96 % / −19,6 % / 0,62 | 1,18 % / −15,3 % / 0,99 |
| zu schlagen: Nasdaq halten / feste Mischung | 0,84 / 0,54 | 0,53 / 0,912 |

2013–2020 reicht jede dieser kleinen Änderungen, um das wichtigste Gate zu verfehlen. Ab 2021 hält es in allen Fällen, am 11. Handelstag nur ganz knapp. In der langen Rechnung 1972–2020 macht der Entscheidungstag wenig aus (Calmar 0,43 bis 0,50).

**Einsatz und Kill-Switch** (Ø Monat / größter Rücksetzer; Kill-Switch = 10 % unter dem Hoch alles verkaufen, dann 21 Handelstage Pause)

| | 2013–2020 | ab 2021 | 1972–2020, Nachbau |
|---|---|---|---|
| voller Einsatz | 1,04 / −15,1 % | 1,19 / −12,5 % | 0,92 / −23,1 % |
| voller Einsatz mit Kill-Switch | 1,01 / −15,2 %, 3-mal ausgelöst | 1,15 / −13,2 %, 2-mal | 0,87 / −31,2 %, 39-mal |
| halber Einsatz | 0,54 / −7,8 % | 0,62 / −6,5 % | 0,48 / −12,1 % |
| halber Einsatz mit Kill-Switch | gleich, nie ausgelöst | gleich, nie ausgelöst | 0,47 / −11,5 %, 6-mal |

Wie bei A schützt der Kill-Switch bei vollem Einsatz nicht: Er löst nach dem Verlust aus und verpasst die Erholung.

**12-Monats-Fenster** (1 % pro Monat = 12,7 % in 12 Monaten)

| | 2013–2020 | ab 2021 | 1972–2020, Nachbau |
|---|---|---|---|
| Mitte | 13,1 % | 16,4 % | 8,7 % |
| schlechtestes | −10,7 % | −11,1 % | −22,2 % |
| Anteil mit mindestens 12,7 % | 52 % | 70 % | 42 % |

## Familie E: warum gescheitert

Keine der 20 geprüften Varianten besteht 2013–2020 die Gates. Alle scheitern an denselben zwei: Calmar besser als Halten, und das auch bei doppelten Kosten. Die beste Variante nimmt die Durchschnitte 50/150/200, gewichtet die Plätze nach Schwankung und handelt ab 2 Punkten Abweichung.

| Gate, 2013–2020 | beste Variante von E |
|---|---|
| Calmar besser als Nasdaq halten und als die feste Mischung | **nein**, 0,48 gegen 0,84 und 0,54 |
| Rücksetzer höchstens 20 % | ja, −13,4 % |
| mindestens 60 % der Jahre im Plus | ja, 8 von 8 |
| schwächster Nachbar mindestens 70 % des Calmar | ja, 82 % |
| bei doppelten Kosten besser als beide | **nein**, 0,41 |
| mindestens 30 Verkäufe | ja, 645 |

- **E ist nicht wertlos, nur zu schwach.** Den Zufall schlägt sie klar, und in der langen Rechnung ist sie die ruhigste Taktik, die wir bisher haben: 1972–2020 höchstens 15,0 % Rücksetzer, 2000 bis März 2003 fast ohne Verlust (−1,3 %), Oktober 2007 bis März 2009 sogar im Plus (6,4 %).
- **Seit 2013 reicht das nicht.** Sie verdiente 0,52 % pro Monat und lag von April 2015 bis Juni 2019, also gut vier Jahre, durchgehend unter ihrem alten Hoch. Einfach alle fünf Anlagen zu halten brachte 0,87 %.
- **Auch der Handelstakt ist ungünstig:** 162 Aufträge im Jahr, weil jede der fünf Anlagen für sich ein- und aussteigt und die Plätze sich mit der Schwankung verschieben.
- **Der Geldmarkt half früher mehr.** Von 1973 bis 1999 brachte wartendes Geld dort 6 bis 8 % im Jahr. 2013–2020 kostete der Geldmarkt-ETF rund 0,4 % im Jahr.
- **Pflichtangaben:** Das wichtigste Gate hält bei 18 von 85 Startmonaten (bei doppelten Kosten 5). Von den 4 Nachbarn schlägt keiner das Halten (Calmar 0,39 bis 0,48). Handel zum Schluss: Calmar 0,39, einen Tag später 0,42.
- Das Siegel ab 2021 bleibt zu. Wer hier weitersucht, meldet eine neue Familie an.

## Aufträge und kleines Konto

**Aufträge im Jahr** (jeder Kauf und Verkauf je ETF zählt einzeln, 2013–2020): D 39 an 33 Tagen, E 162 an 116 Tagen, A 27, H1 24.

**Was passiert, wenn Positionen unter 50 € liegen?** Gerechnet mit echten Stückzahlen. Jedes Jahr beginnt neu mit dem Betrag (deshalb 1,07 statt 1,04 % pro Monat), und ein Anteil kostet so viel wie 2026: SXRV rund 1.450 €, SXR8 740 €, die übrigen 115 bis 210 €. Ø Monat / größter Rücksetzer im Jahr, 2013–2020:

| Taktik, voller Einsatz | Konto | mit Bruchteilen ab 1 € | nichts unter 50 € kaufen | nur ganze Anteile | Tage mit einer Position unter 50 € |
|---|---|---|---|---|---|
| D | 250 € | 1,07 / −15,1 % | 0,92 / −15,0 % | 0 (kauft nie) | 99 % |
| D | 500 € | 1,07 / −15,1 % | 1,07 / −15,1 % | 0 (kauft nie) | 0 % |
| D | 1.000 € | 1,07 / −15,1 % | 1,07 / −15,1 % | 0,04 / −1,6 % | 0 % |
| D | 2.000 € | 1,07 / −15,1 % | 1,07 / −15,1 % | 0,86 / −21,2 % | 0 % |
| D | 5.000 € | 1,07 / −15,1 % | 1,07 / −15,1 % | 0,97 / −14,7 % | 0 % |
| E | 250 € | 0,52 / −12,1 % | 0,13 / −7,9 % | 0 (kauft nie) | 96 % |
| E | 500 € | 0,52 / −12,2 % | 0,44 / −13,5 % | 0,19 / −4,6 % | 38 % |
| E | 1.000 € | 0,52 / −12,2 % | 0,49 / −12,8 % | 0,24 / −6,0 % | 12 % |
| E | 5.000 € | 0,52 / −12,2 % | 0,52 / −12,2 % | 0,32 / −10,1 % | 0 % |
| zum Vergleich A | 1.000 € | 1,12 / −15,6 % | 1,12 / −15,6 % | 0 (kauft nie) | 0 % |
| zum Vergleich A | 2.000 € | 1,12 / −15,6 % | 1,12 / −15,6 % | 1,03 / −16,0 % | 0 % |

- **Kleine Positionen sind kein Problem, solange Bruchteile gehen.** Dann stimmen die Zahlen schon ab 250 €.
- **Eine eigene Untergrenze von 50 € wäre schlecht.** Ein Platz der Rotation in D ist 15 % des Kontos, also bei einem Konto unter 333 € kleiner als 50 € (bei halbem Einsatz unter 667 €). Lässt man solche Käufe weg, fehlt D ein Teil der Rendite, und von E bleibt fast nichts.
- **Mit ganzen Anteilen geht es nicht.** Bis 1.000 € kauft D so gut wie nie, weil ein SXRV-Anteil mehr kostet, als der Platz groß ist, und auch bei 2.000 € stimmen die Zahlen noch nicht. Der Bot kann Bruchteile erst, wenn die Bot-Härtung (PR #19) gemergt ist.
- Kosten sind wie überall mit 0,1 % je Rundreise gerechnet, also prozentual. Eine feste Gebühr je Order gibt es bei Trading 212 nicht.

## Sind alle nötigen ETFs bei Trading 212 in Euro handelbar?

**Ja, alle sechs** (am 2026-12-28 am Konto abgefragt, nur lesend: `gegenrechnung-d.md` und `etf-liste.csv`). IUSM gibt es dort in Euro nicht an Xetra, sondern an der Euronext Amsterdam.

Der Rest dieses Abschnitts ist der ältere Stand vom 2026-12-27, geprüft nur über die Websuche: „ja“ heißt, dort steht eine eigene Seite für diesen ETF an Xetra. Öffnen konnten wir die Seiten nicht, Trading 212 sperrt automatische Abrufe. Am Konto ist nichts geprüft.

| ETF | wofür | in `etf-liste.csv` (über die API bestätigt) | eigene Seite bei Trading 212, Xetra, Euro |
|---|---|---|---|
| SXRV.DE | Nasdaq-100 | ja | [ja](https://www.trading212.com/trading-instruments/invest/SXRV.DE) |
| SXR8.DE | S&P 500 | ja | [ja](https://www.trading212.com/trading-instruments/invest/SXR8.DE) |
| EXS1.DE | DAX | fehlt | [ja](https://www.trading212.com/trading-instruments/invest/EXS1.DE) |
| 4GLD.DE | Gold | fehlt | [ja](https://www.trading212.com/trading-instruments/invest/4GLD.DE) |
| XEON.DE | Geldmarkt | fehlt | [ja](https://www.trading212.com/trading-instruments/invest/XEON.DE) |
| **IUSM.DE** | US-Staatsanleihen, 7–10 Jahre | fehlt | **keine gefunden** |

- **Ersatz mit demselben Inhalt:** Denselben Fonds gibt es dort in London, in Pfund ([IBTM](https://www.trading212.com/trading-instruments/invest/IBTM.GB)). Dafür fallen [0,15 % Währungsgebühr](https://helpcentre.trading212.com/hc/en-us/articles/360018909758-What-is-the-FX-fee-Invest-Stocks-ISA) je Order an. Weil D die Anleihen selten handelt, wären das nur rund 0,04 % des Kontos im Jahr.
- **Andere Anleihen in Euro sind nicht dasselbe:** Mit Euro-Staatsanleihen ([EUNH](https://www.trading212.com/trading-instruments/invest/EUNH.DE)) käme D 2013–2020 auf einen Calmar von 0,79, ganz ohne Anleihen auf 0,82. Beides liegt unter Halten (0,84), das Gate wäre verfehlt. Ab 2021 wären beide etwas besser gewesen (je 1,29 statt 1,21).
- US-Staatsanleihen in Euro an Xetra gibt es dort als [VGTY](https://www.trading212.com/trading-instruments/invest/VGTY.DE) (alle Laufzeiten). Nicht gerechnet, den Fonds gibt es [erst seit Februar 2016](https://www.justetf.com/de-en/etf-profile.html?isin=IE00BZ163M45).

## Ehrliche Grenzen

1. **2013–2020 war es hauchdünn und hängt am Startmonat.** Nur 1 von 18 Varianten bestand, mit Calmar 0,874 gegen 0,835.
   - Es gibt 85 mögliche Startmonate (Januar 2011 bis Januar 2018, Ende immer Dezember 2020). D schlägt das Halten nur in 21 davon, bei doppelten Kosten in 6 (A: 24 und 10). Mit Start im Januar 2011, 2014, 2015, 2017 oder 2018 liegt D darunter.
   - Ohne den Corona-Absturz (gerechnet nur bis Ende 2019) läge D ebenfalls darunter (0,91 gegen 0,97), A knapp darüber (1,00).
   - Von den 3 Nachbarn schlägt nur einer selbst das Halten (0,836, die anderen 0,831 und 0,745).
   - Damit weicht D von Schritt 3 der Suchregeln ab. Dort steht: „Nicht die beste Variante nehmen, sondern die Mitte eines breiten guten Bereichs.“ Einen breiten guten Bereich gibt es hier nicht. Die Auswahlregel stand vorher fest (dieselbe wie in Suche 1), das Siegel durfte also aufgehen. D ist aber schwächer belegt, als „alle Gates bestanden“ klingt.
   - Misst man den Rücksetzer nur an Monatsenden, gewinnt Halten (1,47 gegen 1,36). Würfelt man diese Monate neu zusammen, liegt D nur in 14 % der Fälle vorn.
   - Ab 2021 hält das Gate bei allen 37 Startmonaten (Januar 2021 bis Januar 2024), auch bei doppelten Kosten, alle 3 Nachbarn liegen über Halten, und neu gewürfelt liegt D in 94 % der Fälle vorn.
2. **D muss pünktlich zur Eröffnung handeln,** und dass die Rotation am ersten Handelstag des Monats entscheidet, war Glück. Einen Grund, warum dieser Tag besser sein soll als der 6., 11. oder 16., haben wir nicht.
3. **Gegen A ist nichts bewiesen.** Würfelt man die Monate neu zusammen, hat D den besseren Calmar in 56 % der Fälle (2013–2020) und in 80 % (ab 2021). Für einen Beleg bräuchte es rund 95 %. Über 1972–2020 sind es 97 %, aber diese Zeit kannten wir, als die Idee entstand.
4. **Die Idee stammt aus dem Rückblick,** und beide Teile waren schon auf denselben Kursen ausgesucht (A aus 540, die Rotation aus 216 Varianten). Zählt man diese beiden Suchen mit, besteht D trotzdem (vorab angemeldet, nur Information, je 1.000 Zufallsmärkte mit der ganzen Kette aus drei Suchen): Bei 4-Wochen-Stücken war keine so gut wie D (p = 0,1 %), bei 12-Wochen-Stücken waren es 5 (p = 0,6 %). Damit ist der Einwand mit der Vorauswahl erledigt, der mit dem Rückblick nicht.
5. **Der versiegelte Zeitraum war nur zum Teil neu.** 70 % von D sind A, und dessen Zahlen ab 2021 kannten wir schon. Neu war nur, dass die Rotation nichts kaputt macht.
6. **Fünf Familien, fünf Chancen.** Dass mindestens eine der bisher fünf den Zufallsvergleich rein aus Glück besteht, passiert in rund 16 % der Fälle.
7. **Gates allein beweisen wenig.** Auf 1.000 Zufallsmärkten besteht in 15 % (4-Wochen-Stücke) und in 21 % (12-Wochen-Stücke) mindestens eine der 18 Varianten von D alle sechs Gates, bei E in 23 und 34 %. Deshalb braucht es zusätzlich den Zufallsvergleich. (Am Nachbau 2013–2020 gerechnet, nicht vorab angemeldet.)
8. **Der Maßstab war für D leichter als für die besten Varianten von B und C.** Zu schlagen ist neben dem Nasdaq immer die feste Mischung der eigenen Anlagen. Bei D sind das alle fünf (0,54), dort waren es Nasdaq und US-Anleihen (1,08). Diese Mischung hätte auch D 2013–2020 nicht geschlagen.
9. **Gute Zeiten zählen hier viel.** Seit 2013 lief der Nasdaq außergewöhnlich gut. Von 2000 bis 2009 hätte D nur 0,13 % pro Monat gebracht.
10. **Nicht enthalten:** Steuern, Zinsen auf Bargeld und der echte Abstand zwischen An- und Verkaufskurs der sechs ETFs. Gerechnet sind überall 0,1 % je Rundreise. Bei doppelten Kosten bleiben rund 0,03 % pro Monat weniger.

## Papierhandel (Code seit 2026-12-30)

D hat ein eigenes Papierkonto (`d_geteilt`) neben A, A mit halbem Einsatz, H1 und Halten. Nur virtuelles Geld. Die Regel steht in `sim/zielgewichte.py` (`GeteiltesKonto`), das Konto in `sim/etf_papier.py`. Dort im Kopf steht auch, was bei fehlenden Kursen passiert.

- **Er rechnet wie der Regeltext.** Alle Prüfpunkte oben kommen genau heraus, mit den Forschungsdateien und mit frischen Kursen von Yahoo. Auch jede einzelne Order und jeder Kontostand stimmen mit der Gegenrechnung (`sim/gegen/kandidat_d.py`) überein.
- **Regel 9 ist eingebaut** (kein frischer Eröffnungskurs: zum Schluss handeln). Die vier anderen Konten nehmen dann den Vortagesschluss, wie bisher. Bei D wären das 2013–2020 1,038 statt 1,036 % pro Monat.
- **Ausschüttungen** (nur IUSM, im Mai und im November) werden am Ausschüttungstag zu zusätzlichen Stücken, als hätte man das Geld sofort wieder angelegt. Gehandelt und bewertet wird zum echten Kurs.
- **Fehlende Tageskerzen:** Am Morgen des 2026-12-30 fehlten bei Yahoo der 18. und der 29.12., für alle sechs ETFs. Der Ersatz aus 5-Minuten-Kerzen klappt bei allen sechs. IUSM wird selten gehandelt, an 13 von 60 Tagen nach 17 Uhr gar nicht mehr. Dann gilt sein letzter Handel an diesem Tag. Kommt gar nichts, versucht der Abendlauf es eine Viertelstunde lang. Danach rechnet er ohne die Kerze und sagt es.
- **Die Rotation entscheidet genau einmal im Monat,** am Abend des letzten Handelstags. Die Entscheidung steht im Konto. Sonst hätte eine spätere kleine Korrektur von Yahoo in rund 3 von 100 Monaten mitten im Monat einen Tausch ausgelöst.
- **Einmal am Abend auf einem PC:** `python -m sim.etf_papier abend` rechnet alle fünf Konten ab. Dazu gibt es `bericht`, `abgleich` und `backtest`. Das läuft seit dem 2026-12-30 jeden Abend auf Olivers PC (`betrieb.md`).

## Was offen ist

- **Papierlauf ansehen:** Er zeigt, ob die Regel sauber läuft. Ob D besser ist als A, zeigt er in ein paar Monaten nicht.
- **Im Bot selbst** gibt es D nicht, nur im Papierhandel.
- Die Siegel von B, C und E sind noch zu. Wer dort weitersucht, meldet eine neue Familie an und legt den Maßstab vorher fest.
- **Nicht empfohlen:** weiter an D drehen (anderer Anteil, anderer Tag). Die versiegelten Kurse sind für D verbraucht, jede weitere Anpassung wäre Schönrechnen.

## Befehle

```
python -m sim.suche suche geteiltes_konto                Varianten rechnen (auch: trend_je_anlage)
python -m sim.suche pruefen geteiltes_konto              Gates, Kandidat wählen
python -m sim.suche zufall geteiltes_konto --n 5000 [--zusatzprobe]    Zufallsvergleich mit 4- oder 12-Wochen-Stücken
python -m sim.suche bericht geteiltes_konto              alle Tabellen zu einer Familie
python -m sim.suche.vergleich                            Vergleiche, Startmonate, kleines Konto, Abstand zum Ziel (bis 2020)
python -m sim.suche.kette zufall|zusatzprobe|gates       ganze Kette und Gates auf Zufallsmärkten (nur Information)
python sim/suche/gegenprobe.py [--neu]                   zweites Programm, nur nach dem Regeltext
python tests/test_suche2.py
```

Neu in `sim/suche/`: die beiden Familien, zwei Bausteine in `bausteine.py` („geteilt“ und „trend_je_anlage“), `vergleich.py`, `kette.py` und `gegenprobe.py`. Dazu eine Sperre: Das Siegel geht bei neuen Familien nur auf, wenn beide Zufallsvergleiche nach der strengeren Regel bestanden sind. `wertung.py`, `suche.py`, `mutation.py` und `rechner.py` sind seit Suche 1 unverändert (`git diff eade98c`). Das Ergebnis des versiegelten Zeitraums liegt in `sim/suche/siegel/geteiltes_konto.json`.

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
- **Einschränkung:** Hat nur eine der Börsen geschlossen (z. B. ein deutscher Feiertag), rücken die anderen Anlagen an diesem Tag auf und danach wieder zurück. In der langen Rechnung mit Indizes aus mehreren Ländern kann das unnötige Orders erzeugen. Bei den Xetra-ETFs kommt es kaum vor. Am Urteil ändert es nichts, E ist an den Gates klar gescheitert.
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
