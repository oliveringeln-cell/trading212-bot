# Taktik-Suche 10: Kalender auf A

Stand: 2026-12-30 · Oliver · **„Lernen“ gerechnet, Kandidat steht fest, „Prüfen“ noch nicht gerechnet** (angemeldet: Commit `4d8d2a3`) · Werkzeug: `sim/suche/runde10.py` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv`

**Frage:** Kandidat A hält vom Nasdaq-ETF den Anteil Trend-Drittel × min(1, 20 / s) (Regeltext: `taktik-suche-1.md`). Er kennt nur Kurse. Wird er besser, wenn er an bestimmten Tagen im Jahr mehr oder weniger macht?

**Warum das gehen könnte:** Der Kalender steht vorher fest, kostet nichts und kommt nie zu spät. In alten Kursen gut belegt sind: das schwächere Sommerhalbjahr (Bouman/Jacobsen 2002; Zhang/Jacobsen 2021: im Winterhalbjahr rund 4 Punkte mehr, also etwa 0,7 Punkte im Monat), der Monatswechsel (Lakonishok/Smidt 1988; McConnell/Xu 2008: 0,15 % an den vier Tagen, sonst 0,00 %), der Tag vor US-Feiertagen (Ariel 1990), die 24 Stunden vor Fed-Entscheiden (Lucca/Moench 2015). Dazu kommt das zweite Jahr der US-Präsidentschaft, das als schwach gilt.

**Vorher bekannt**
- Diese Muster stehen in der Liste, *weil* andere sie bis 2015 in genau diesen Kursen gefunden haben. Ein Treffer auf „Lernen“ (bis 2012) ist deshalb kein neuer Beleg. Neu ist nur 2013–2020.
- Der Monatswechsel allein (H3) ist verworfen und hat die Zeit ab 2021 schon gesehen, A auch. 2022 war ein zweites Präsidentschaftsjahr mit schwachem Sommer.

## Zwischenstand: Der Kandidat aus „Lernen“ (festgehalten, bevor 2013–2020 gerechnet ist)
**Kandidat: A mal 0 von Mai bis Oktober, außer in der letzten und den ersten drei Sitzungen des Monats** (Gruppe SM). Glatter Vorsprung 0,114 Punkte im Monat, Probe 1: p = 0,05 % (kein einziger von 2.000 Zufalls-Kalendern war so gut). A unverändert stünde bei 38 %, Halten bei 100 %. Eigener Vorsprung 0,122, erste Hälfte 0,27, zweite 0,03, im Plus in 8 von 10 Märkten.

| Beste je Gruppe bis 2012 | glatter Vorsprung | Probe der eigenen Gruppe |
|---|---|---|
| Sommer: A mal 0,75 von Mai bis Oktober | 0,032 | 0,2 % |
| Monatswechsel: außerhalb von „letzte 1 plus erste 3“ A mal 0,5 | 0,093 | 0,05 % |
| US-Feiertag: auffüllen, nur mit Trend | 0,027 | 0,05 % |
| Fed-Tag: auffüllen, nur mit Trend | 0,006 | 0,6 % |
| Wahlzyklus: A mal 0 im zweiten Amtsjahr | 0,015 | 2,2 % |
| Sommer und Monatswechsel: der Kandidat | 0,114 | 0,05 % |

Weil der Kandidat zu SM gehört, bleibt das Siegel in jedem Fall zu.

## Die 27 Varianten
„Sitzung“ = ein Handelstag. „Auffüllen“ = Soll auf min(1, 20 / s), also A ohne die Trend-Drittel, nie über 100 %.

| Gruppe | Zahl | Regel |
|---|---|---|
| S Sommerbremse | 12 | A mal 0, 0,5 oder 0,75; ab 1. Mai oder 1. Juni; bis 30. September oder 31. Oktober |
| M Monatswechsel | 6 | Fenster = letzte 1 oder letzte 4 Sitzungen des Monats plus die ersten 3 des nächsten. Außerhalb A mal 0,5 oder mal 0,75, oder im Fenster auffüllen, solange mindestens ein Trend-Drittel an ist |
| H US-Feiertag | 2 | in der letzten Sitzung vor einem Schließtag der NYSE auffüllen, nur mit mindestens einem Trend-Drittel oder immer |
| F Fed-Tag | 2 | in der Sitzung vor und am Tag der planmäßigen Entscheidung auffüllen (ab 1994), nur mit Trend-Drittel oder immer |
| W Wahlzyklus | 2 | im zweiten Amtsjahr (1930, 1934 … 2018) vom 1. April bis 30. September A mal 0 oder mal 0,5 |
| SM Sommer und Monatswechsel | 3 | A mal 0, 0,5 oder 0,75 vom 1. Mai bis 31. Oktober, aber nicht im Fenster „letzte 1 plus erste 3“ |

- **Handel:** Trend und s kommen wie bei A vom Schluss davor. Gehandelt wird einmal am Tag zur Eröffnung, der Kalender gilt für die Sitzung, die dann beginnt. Wo es nur Schlusskurse gibt, wird zum Schluss gehandelt, dann gilt er für die nächste Sitzung. Die Schwelle von 10 Punkten bleibt. Kosten 0,1 % je Rundreise.
- **Fed-Fassung:** Kauf zur Xetra-Eröffnung am Tag vor der Entscheidung, Verkauf zur Eröffnung danach. Grund: Der Bot handelt einmal am Tag, einen Verkauf um 17:30 Uhr gibt es bei ihm nicht. Termine: `sim/suche/fed_termine.csv`, ohne außerordentliche Sitzungen.
- **Kalender nur aus festen Regeln, nie aus den Kursen** (NYSE mit den Regeln von früher, andere Börsen mit ihren Landesfeiertagen). Sommer und Monatswechsel zählen nach der örtlichen Börse, Feiertag, Fed und Wahl nach den USA. Samstagshandel bis 1952 steckt in den Daten im nächsten Werktag.

## Auswahl auf „Lernen“ (bis 2012)
- **Zehn Märkte, jeder zählt gleich:** US-Gesamtmarkt (French, ab 1927), Nasdaq, S&P 500, DAX, FTSE, CAC, SMI, AEX, Nikkei, Hang Seng, ab Beginn ihrer Daten.
- **Auswahlmaß „Vorsprung“:** Punkte im Monat mehr als A, wenn beide gleich stark schwanken: 2100 × (Ø Tagesertrag der Variante × Schwankung von A / Schwankung der Variante − Ø Tagesertrag von A). Gemessen wird am **Welt-Depot**: an jedem Tag das Mittel der Tageserträge aller Märkte, die es schon gibt. Wer nur dauerhaft weniger macht, bekommt damit 0. Der Calmar taugt zum Auswählen schlecht, er hängt an einem einzigen Einbruch. Er entscheidet erst danach.
- **Mitte statt Spitze:** Der glatte Wert einer Variante ist das Mittel aus ihr und ihren direkten Nachbarn in der Gruppe (eine Zahl einen Schritt weiter, „Auffüllen“ hat nur das andere Fenster oder die andere Trend-Bedingung als Nachbar). **Kandidat ist die Variante mit dem höchsten glatten Wert.** Er wird gespeichert und committet, bevor „Prüfen“ gerechnet wird.

## Die Probe: dasselbe Muster an zufälligen Stellen
Je Ziehung liegt jedes Muster woanders, mit gleich vielen Tagen: der Sommer in jedem Jahr im Kreis verschoben, das Monatsfenster in jedem Monat, das Wahl-Halbjahr in jedem Vierjahresblock. Feiertage und Fed-Tage: Das Jahr wird in so viele gleiche Stücke geteilt, wie es Termine gab, in jedem liegt einer zufällig. Alle Märkte und alle Varianten einer Gruppe bekommen dieselben Zufallszahlen. 2.000 Ziehungen, Startwert 10.
- **Probe 1 („Lernen“):** bester glatter Vorsprung der 27 echten Varianten gegen den besten der 27 verschobenen. Erlaubt sind 5 %.
- **Probe 2 (beide Zeiträume, `suchregeln.md`):** In jeder Ziehung wird die ganze Suche wiederholt, also auf „Lernen“ gewählt. Dann zählt für den Gewählten der Vorsprung im Welt-Depot bis 2012 und 2013–2020, der kleinere von beiden. Erlaubt sind 5 %.
- Beide ersetzen den Zufallsvergleich aus Schritt 4 der Suchregeln (99 % / 95 %), der eine Bremse auf A nicht messen kann. Neben jedem Prozent steht, was A unverändert und Halten in derselben Probe bekämen.

**Passt die Probe?** Vor den echten Varianten liefen erfundene Kalender mit Vorwissen durch dieselben Proben, je 200. „Treffer“ ist der Anteil der Stellen aus der besseren Hälfte (beim Bremsen: aus der schwächeren), 50 % wäre kein Können. Verlangt war: Probe 1 erkennt mindestens 80 % der 60-%-Halbjahre, Probe 2 mindestens 80 % der 75-%-Halbjahre.

| Erfundener Kalender | Treffer | Wirkung im Index | bringt A im Monat | Probe 1 besteht (erste Fassung) | Probe 2 (erste Fassung) | nur gegen die eigene Gruppe |
|---|---|---|---|---|---|---|
| sechs Monate gebremst | 55 % = Zhang/Jacobsen | 0,65 Punkte im Monat | 0,013 Punkte | 41 % (26) | 33 % (8) | 47 % |
| | 60 % | 1,33 | 0,037 | **92 %** (73) | 63 % (13) | 93 % |
| | 75 % | 3,29 | 0,400 | 100 % (100) | **98 %** (48) | 100 % |
| Monatsfenster, 4 Sitzungen | 60 % | 0,08 Punkte je Tag | 0,015 | 45 % (19) | 50 % (16) | 93 % |
| | 69 % = McConnell/Xu | 0,15 | 0,096 | 100 % (97) | 92 % (44) | 100 % |
| Einzeltage wie Feiertage | 75 % = Ariel | 0,34 Punkte je Tag | 0,018 | 100 % (49) | 78 % (0) | 100 % |
| Tagespaare wie Fed-Termine | 70 % = Lucca/Moench | 0,24 Punkte je Tag | 0,005 | 8 % | 3 % | 91 % |
| Halbjahr im Wahlzyklus | 80 % = etwa wie oft berichtet | 0,99 Punkte im Monat | 0,011 | 46 % | 34 % | 63 % |

**Geändert vor der ersten echten Variante:** Die erste Fassung hat beide Hürden verfehlt (73 und 48 %). Probe 1 nahm das einfache Mittel der zehn einzelnen Vorsprünge. Dort zählt ein Markt mit 20 Jahren so viel wie einer mit 85, das rauscht. Probe 2 verglich den Calmar beim Nasdaq, der an einem Einbruch hängt. Jetzt messen beide am Welt-Depot, in dem jeder Tag gleich zählt. Varianten und alle anderen Bedingungen sind unverändert. Die Stufen 69, 70 und 80 % und die Zeilen Fed und Wahl kamen dazu.

**Was ein Nein bedeuten wird:** Beim Monatswechsel und bei Feiertagen fiele ein Effekt in der Größe der Aufsätze fast sicher auf. Bei Sommer und Wahlzyklus nur in vier bis fünf von zehn Fällen, bei den Fed-Tagen nur in der Probe der eigenen Gruppe. Dort ist der Nutzen für A aber auch winzig: 0,005 bis 0,013 Punkte im Monat, bei 10.000 € also 50 Cent bis 1,30 €. Liegt eine Gruppe in ihrer eigenen Probe unter 0,8 % (5 % geteilt durch sechs Gruppen), steht sie als offene Spur im Bericht. Kandidat wird sie dadurch nicht.

## Was als besser zählt
**Besser als A** nur, wenn alles gilt:
1. „Lernen“: Vorsprung des Kandidaten (sein eigener, nicht der glatte Wert) über null in beiden Hälften der Zeit (je Markt in der Mitte geteilt, dann gemittelt) und in mindestens 7 von 10 Märkten.
2. Probe 1 bestanden, Probe 2 auch, falls sie passt.
3. Alle sechs Gates 2013–2020. Nachbarn: die acht von A (Durchschnitte, 10 und 40 Tage, Ziel 15 und 25, Schwelle 5 und 20), dazu jede Kalenderzahl einen Schritt weiter (Monat, Faktor, Sitzung, Trend-Bedingung).
4. Höherer Calmar als A 2013–2020 **und** 1972–2020, mit einfachen und mit doppelten Kosten.

**Siegel (ab 2021):** Ein Lauf, nur wenn alle vier Punkte gelten. Bestanden wäre er mit allen Gates und höherem Calmar als A. Gehört der Kandidat zu M oder SM, bleibt es in jedem Fall zu, weil H3 den Monatswechsel ab 2021 schon gesehen hat.

**Nur zum Bericht, entscheidet nichts:** Startmonate, Handel zum Schluss und einen Tag später, zusätzliche Käufe und Verkäufe je Jahr, Monat bei gleichem größten Rücksetzer (Maß: A mit halbem Einsatz), Zins auf freies Geld auf beiden Seiten (US-Gesamtmarkt), die Probe je Gruppe (bei sechs Gruppen ist einmal unter 5 % nichts Besonderes), der Kandidat und die beste Sommer- und Monatswechsel-Variante 2013–2020 in allen zehn Märkten, danach die übrigen Varianten auf „Prüfen“ zur Ansicht.

## Quellen
[Zhang/Jacobsen 2021](https://ideas.repec.org/a/eee/jimfin/v110y2021ics0261560620302242.html) · [McConnell/Xu 2008](https://rpc.cfainstitute.org/research/financial-analysts-journal/2008/equity-returns-at-the-turn-of-the-month) · [Ariel 1990: ein gutes Drittel des Jahresertrags an acht Tagen](https://ideas.repec.org/a/bla/jfinan/v45y1990i5p1611-26.html) · [Ko/Yang: Vor-Feiertags-Effekt seit 1983 nur noch bei kleinen Firmen](https://cfr.ivo-welch.info/published/papers/ko2021pre.pdf) · [Lucca/Moench: 0,49 % in 24 Stunden](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr512.html) · [Kurov u. a.: Vor-Fed-Anstieg in neueren Daten verschwunden](https://www.skidmore.edu/economics/documents/KurovWolfeGilbert-TheDisappearingPre-FOMC-Announce-Drift-200914.pdf) · [Fidelity: zweites Amtsjahr seit 1950 das schwächste](https://www.fidelity.com/learning-center/trading-investing/the-surprising-truth-about-midterms-and-stocks) · Fed-Termine: [federalreserve.gov](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm)
