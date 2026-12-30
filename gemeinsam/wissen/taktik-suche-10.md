# Taktik-Suche 10: Kalender auf A

Stand: 2026-12-30 · Oliver · **angemeldet, noch nichts gerechnet** · Werkzeug: `sim/suche/runde10.py` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv`

**Frage:** Kandidat A hält vom Nasdaq-ETF den Anteil Trend-Drittel × min(1, 20 / s) (Regeltext: `taktik-suche-1.md`). Er kennt nur Kurse. Wird er besser, wenn er an bestimmten Tagen im Jahr mehr oder weniger macht?

**Warum das gehen könnte:** Der Kalender steht vorher fest, kostet nichts und kommt nie zu spät. In alten Kursen gut belegt sind: das schwächere Sommerhalbjahr (Bouman/Jacobsen 2002; Zhang/Jacobsen 2021: im Winterhalbjahr rund 4 Punkte mehr, also etwa 0,7 Punkte im Monat), der Monatswechsel (Lakonishok/Smidt 1988; McConnell/Xu 2008: 0,15 % an den vier Tagen, sonst 0,00 %), der Tag vor US-Feiertagen (Ariel 1990), die 24 Stunden vor Fed-Entscheiden (Lucca/Moench 2015). Dazu kommt das zweite Jahr der US-Präsidentschaft, das als schwach gilt.

**Vorher bekannt**
- Diese Muster stehen in der Liste, *weil* andere sie bis 2015 in genau diesen Kursen gefunden haben. Ein Treffer auf „Lernen“ (bis 2012) ist deshalb kein neuer Beleg. Neu ist nur 2013–2020.
- Der Monatswechsel allein (H3) ist verworfen und hat die Zeit ab 2021 schon gesehen, A auch. 2022 war ein zweites Präsidentschaftsjahr mit schwachem Sommer.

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
- **Auswahlmaß „Vorsprung“:** Punkte im Monat mehr als A, wenn beide gleich stark schwanken: 2100 × (Ø Tagesertrag der Variante × Schwankung von A / Schwankung der Variante − Ø Tagesertrag von A), Mittel der zehn Märkte. Wer nur dauerhaft weniger macht, bekommt damit 0. Der Calmar taugt zum Auswählen schlecht, er hängt an einem einzigen Einbruch. Er entscheidet erst danach.
- **Mitte statt Spitze:** Der glatte Wert einer Variante ist das Mittel aus ihr und ihren direkten Nachbarn in der Gruppe (eine Zahl einen Schritt weiter, „Auffüllen“ hat nur das andere Fenster oder die andere Trend-Bedingung als Nachbar). **Kandidat ist die Variante mit dem höchsten glatten Wert.** Er wird gespeichert und committet, bevor „Prüfen“ gerechnet wird.

## Die Probe: dasselbe Muster an zufälligen Stellen
Je Ziehung liegt jedes Muster woanders, mit gleich vielen Tagen: der Sommer in jedem Jahr im Kreis verschoben, das Monatsfenster in jedem Monat, das Wahl-Halbjahr in jedem Vierjahresblock. Feiertage und Fed-Tage: Das Jahr wird in so viele gleiche Stücke geteilt, wie es Termine gab, in jedem liegt einer zufällig. Alle Märkte und alle Varianten einer Gruppe bekommen dieselben Zufallszahlen. 2.000 Ziehungen, Startwert 10.
- **Probe 1 („Lernen“):** bester glatter Vorsprung der 27 echten Varianten gegen den besten der 27 verschobenen. Erlaubt sind 5 %.
- **Probe 2 (beide Zeiträume, `suchregeln.md`):** In jeder Ziehung wird die ganze Suche wiederholt, also auf „Lernen“ gewählt. Dann zählt für den Gewählten der Calmar geteilt durch den von A, 2013–2020 (SXRV.DE) und 1972–2020 (Nasdaq in Euro), der schlechtere von beiden. Erlaubt sind 5 %.
- Beide ersetzen den Zufallsvergleich aus Schritt 4 der Suchregeln (99 % / 95 %), der eine Bremse auf A nicht messen kann. Neben jedem Prozent steht, was A unverändert und Halten in derselben Probe bekämen.

**Passt die Probe?** Vor den echten Varianten laufen erfundene Kalender mit Vorwissen durch dieselben Proben, je 200:
- sechs Monate im Jahr gebremst (mal 0, 0,5, 0,75), davon im Mittel 55, 60, 75 oder 100 % aus den sechs schwächsten des Jahres,
- ein Monatsfenster aus vier Sitzungen (Regeln wie M), das mit 60, 75 oder 100 % in der besseren Hälfte aller Lagen liegt,
- so viele Einzeltage wie Feiertage (Regeln wie H), die mit 60, 75 oder 100 % aus der besseren Hälfte stammen.

Probe 1 passt, wenn mindestens 80 % der 60-%-Halbjahre bestehen. Sonst wird vor den echten Varianten eine schärfere angemeldet. Probe 2 entscheidet nur mit, wenn mindestens 80 % der 75-%-Halbjahre sie bestehen. Zu jeder Stufe steht im Bericht, wie groß der Effekt im Vergleich zur Literatur ist und wie viele auch alle anderen Bedingungen schaffen.

## Was als besser zählt
**Besser als A** nur, wenn alles gilt:
1. „Lernen“: Vorsprung des Kandidaten (sein eigener, nicht der glatte Wert) über null in beiden Hälften der Zeit (je Markt in der Mitte geteilt, dann gemittelt) und in mindestens 7 von 10 Märkten.
2. Probe 1 bestanden, Probe 2 auch, falls sie passt.
3. Alle sechs Gates 2013–2020. Nachbarn: die acht von A (Durchschnitte, 10 und 40 Tage, Ziel 15 und 25, Schwelle 5 und 20), dazu jede Kalenderzahl einen Schritt weiter (Monat, Faktor, Sitzung, Trend-Bedingung).
4. Höherer Calmar als A 2013–2020 **und** 1972–2020, mit einfachen und mit doppelten Kosten.

**Siegel (ab 2021):** Ein Lauf, nur wenn alle vier Punkte gelten. Bestanden wäre er mit allen Gates und höherem Calmar als A. Gehört der Kandidat zu M oder SM, bleibt es in jedem Fall zu, weil H3 den Monatswechsel ab 2021 schon gesehen hat.

**Nur zum Bericht, entscheidet nichts:** Startmonate, Handel zum Schluss und einen Tag später, zusätzliche Käufe und Verkäufe je Jahr, Monat bei gleichem größten Rücksetzer (Maß: A mit halbem Einsatz), Zins auf freies Geld auf beiden Seiten (US-Gesamtmarkt), die Probe je Gruppe (bei sechs Gruppen ist einmal unter 5 % nichts Besonderes), der Kandidat und die beste Sommer- und Monatswechsel-Variante 2013–2020 in allen zehn Märkten, danach die übrigen Varianten auf „Prüfen“ zur Ansicht.

## Quellen
[Zhang/Jacobsen 2021](https://ideas.repec.org/a/eee/jimfin/v110y2021ics0261560620302242.html) · [McConnell/Xu 2008](https://rpc.cfainstitute.org/research/financial-analysts-journal/2008/equity-returns-at-the-turn-of-the-month) · [Lucca/Moench](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr512.html) · [Kurov u. a.: Vor-Fed-Anstieg in neueren Daten verschwunden](https://www.skidmore.edu/economics/documents/KurovWolfeGilbert-TheDisappearingPre-FOMC-Announce-Drift-200914.pdf) · Fed-Termine: [federalreserve.gov](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm)
