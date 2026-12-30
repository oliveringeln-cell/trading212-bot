# Taktik-Suche 10: Kalender auf A

Stand: 2026-12-30 · Oliver · Werkzeug: `sim/suche/runde10.py` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Vorgänger: `taktik-suche-1.md` (dort steht, was Kandidat A genau macht)

## Kurzfassung

**Frage:** Kandidat A, unsere beste Taktik, entscheidet nur nach Kursen. Wird er besser, wenn er auch auf den Kalender schaut? Er würde dann im Sommer, am Monatswechsel, vor US-Feiertagen, vor Zinsentscheiden der US-Notenbank (Fed) oder im zweiten Jahr einer US-Präsidentschaft mehr oder weniger vom Nasdaq halten.

**Antwort: Nein.** Der Zusatz, der bis 2012 am besten aussah, hätte den Gewinn von A 2013–2020 mehr als halbiert. A bleibt, wie es ist. Das Siegel (die zurückgehaltenen Kurse ab 2021) bleibt zu.

| Ø Monat / größter Rücksetzer / Calmar, in Euro, nach Kosten | 2013–2020, SXRV.DE | 1972–2020, Nachbau |
|---|---|---|
| **Kandidat:** Mai bis Oktober nichts halten, außer am Monatswechsel | 0,48 % / −18,1 % / 0,33 | 0,56 % / −44,2 % / 0,16 |
| bis 2012 beste Sommerbremse: Mai bis Oktober A mal 0,75 | 0,96 % / −15,6 % / 0,78 | 0,77 % / −32,5 % / 0,30 |
| bis 2012 bester Monatswechsel: an diesen vier Tagen A, sonst A mal 0,5 | 0,52 % / −13,3 % / 0,48 | 0,56 % / −16,8 % / 0,42 |
| **A unverändert** | 1,08 % / −15,6 % / 0,88 | 0,83 % / −30,8 % / 0,34 |
| Nasdaq halten | 1,79 % / −28,4 % / 0,84 | 0,91 % / −83,1 % / 0,14 |

*Größter Rücksetzer* = tiefster Fall vom letzten Höchststand. *Calmar* = Jahresrendite geteilt durch größten Rücksetzer, höher ist besser. *A mal 0,5* = halb so viel halten wie A. *Nachbau* = Nasdaq in Euro aus Indexdaten, für die Zeit vor dem ETF.

**Warum nicht?**
1. **Weniger halten kostet.** Alle 21 Fassungen, die A an bestimmten Tagen bremsen, hatten 2013–2020 weniger Rendite und weniger Calmar als A. Auch an den „schwachen“ Tagen stiegen die Kurse im Schnitt.
2. **Mehr halten bringt fast nichts.** Die sechs Fassungen, die an guten Tagen auffüllen, brachten 1,08 bis 1,14 % im Monat statt 1,08 %. Bei 10.000 € sind das höchstens 6 € im Monat. An drei von vier Tagen hielt A ohnehin schon so viel, wie seine Bremse erlaubt. Da gibt es nichts aufzufüllen.
3. **Was bis 2012 galt, galt danach kaum noch.** Bis 2012 sind alle Muster in den Kursen zu sehen. Dort wurden sie ja auch entdeckt. Seither ist der Monatswechsel in alter Größe weg, und der Abstand zwischen Winter und Sommer ist nur noch gut halb so groß.

**Empfehlung:** Nichts einbauen und am Kalender nicht weitersuchen.

## Zwei Fragen in Alltagssprache

**Soll der Bot im Sommer weniger machen? Nein.** Bis 2012 brachten Mai bis Oktober im Mittel von zehn Aktienmärkten 0,4 % im Monat, die Wintermonate 1,2 %. 2013–2020 waren es 0,7 gegen 1,1 %, beim Nasdaq sogar 1,8 gegen 1,6 %. Der Sommer war also schwächer, brachte im Schnitt aber auch Gewinn. Mit einer Pause von Mai bis Oktober hätte A 2013–2020 nur 0,49 % im Monat verdient statt 1,08 %.

**Soll er rund um den Monatswechsel mehr machen? Nein, nicht mehr.** Bis 2012 brachten der letzte und die ersten drei Handelstage des Monats 0,15 % am Tag, alle anderen fast nichts (0,01 %). 2013–2020 waren es 0,02 gegen 0,05 %: Im Mittel der zehn Märkte ist der Vorteil weg. Auffüllen an diesen Tagen hätte 1,12 statt 1,08 % im Monat gebracht, bei etwas größerem Rücksetzer (−16,0 statt −15,6 %). Besser als A war auch gut jedes zweite zufällig gewählte Fenster.

## Gab es die Muster in den Kursen?

| Mittel der zehn Märkte, Muster gegen übrige Tage | bis 2012 | Zufall | 2013–2020 | Zufall |
|---|---|---|---|---|
| Mai bis Oktober | 0,37 gegen 1,16 % im Monat | 1,2 % | 0,68 gegen 1,13 % im Monat | 27 % |
| letzter und erste drei Handelstage des Monats | 0,15 gegen 0,01 % am Tag | unter 0,1 % | 0,02 gegen 0,05 % am Tag | 69 % |
| letzte vier und erste drei | 0,11 gegen 0,00 % am Tag | unter 0,1 % | 0,05 gegen 0,04 % am Tag | 47 % |
| Tag vor US-Feiertag | 0,30 gegen 0,03 % am Tag | unter 0,1 % | 0,13 gegen 0,04 % am Tag | 19 % |
| Fed-Tag und Tag davor (ab 1994) | 0,17 gegen 0,02 % am Tag | 0,6 % | 0,17 gegen 0,03 % am Tag | 5,4 % |
| zweites Amtsjahr, April bis September | −0,63 gegen 0,96 % im Monat | unter 0,1 % | 1,02 gegen 0,88 % im Monat | 51 % |

*Zufall* = so oft sah dasselbe Muster an zufällig gewählten Tagen mindestens so gut aus. Unter 5 % ist auffällig.
- **Monatswechsel: in alter Größe weg.** Wäre er so stark wie früher, hätten 2013–2020 rund 0,15 Punkte am Tag mehr herauskommen müssen. Es waren 0,03 weniger. So weit liegt der Zufall fast nie daneben. Das gilt im Mittel der zehn Märkte: Beim Nasdaq lagen die letzten vier und ersten drei Tage auch 2013–2020 noch vorn (0,12 gegen 0,06 % am Tag), das kann aber Zufall sein.
- **Sommer: offen.** Acht Jahre reichen nicht, um „verschwunden“ von „nur schwächer“ zu unterscheiden. In neun von zehn Märkten lag eine leichte Sommerbremse bei gleicher Schwankung noch einen Hauch vor A, im Nasdaq nicht (nächste Tabelle).
- **Fed-Tage und Feiertage: vielleicht noch da.** Es sind aber so wenige Tage, dass A im ETF davon höchstens 4 € im Monat hätte (bei 10.000 €). **Zweites Amtsjahr:** 2013–2020 gab es nur zwei, das sagt nichts.

| Vorsprung vor A 2013–2020 bei gleicher Schwankung, Punkte im Monat | US gesamt | S&P 500 | Nasdaq | DAX | FTSE | CAC | SMI | AEX | Nikkei | Hang Seng |
|---|---|---|---|---|---|---|---|---|---|---|
| Kandidat | −0,09 | −0,15 | −0,40 | +0,15 | +0,01 | +0,13 | +0,15 | +0,05 | +0,07 | +0,22 |
| Sommerbremse | +0,02 | 0,00 | −0,01 | +0,06 | +0,03 | +0,07 | +0,06 | +0,07 | +0,04 | +0,03 |
| Monatswechsel | −0,18 | −0,20 | −0,24 | −0,16 | −0,11 | −0,19 | −0,08 | −0,17 | −0,16 | −0,09 |

## Bedingungen, vorab festgelegt

*Probe* = So oft wäre eine Suche mit 27 zufällig gelegten Mustern mindestens so gut gewesen. *Gates* = die sechs Mindestanforderungen aus `suchregeln.md`. *Nachbarn* = dieselbe Regel, eine Zahl einen Schritt anders.

| Vorab verlangt | Ergebnis | erfüllt |
|---|---|---|
| bis 2012: Vorsprung in beiden Hälften der Zeit und in mindestens 7 von 10 Märkten | 0,27 und 0,03 Punkte im Monat, 8 von 10 (das schaffen 20 % der Zufalls-Kalender) | ja |
| Probe 1, bis 2012: höchstens 5 % | unter 0,1 % (A unverändert 38 %, Halten 100 %) | ja |
| Probe 2, bis 2012 und 2013–2020: höchstens 5 % | 4,0 % (A unverändert 23 %, Halten 100 %) | ja |
| alle sechs Gates 2013–2020 | Calmar 0,33, bei doppelten Kosten 0,27 (Halten 0,835). Schwächster Nachbar bei 56 % statt 70 %. Die anderen drei halten | **nein** |
| höherer Calmar als A, 2013–2020 und 1972–2020 | 0,33 gegen 0,88 und 0,16 gegen 0,34, bei doppelten Kosten 0,27 gegen 0,85 und 0,13 gegen 0,29 | **nein** |

Warum besteht der Kandidat die Proben und ist trotzdem schlechter? Die Proben fragen nur, ob ein Kalender mehr ist als Zufall, im Mittel von zehn Märkten und bei gleicher Schwankung. Das war er, vor allem dank der Zeit bis 2012 und der Märkte außerhalb der USA. Im Nasdaq-ETF, auf dem A läuft, blieb davon nichts übrig.

| 2013–2020, SXRV.DE | Kandidat | Sommerbremse | Monatswechsel | A | Halten |
|---|---|---|---|---|---|
| Calmar bei doppelten Kosten | 0,27 | 0,74 | 0,40 | 0,85 | 0,83 |
| Calmar, Handel zum Schluss desselben Tages | 0,25 | 0,67 | 0,39 | 0,69 |  |
| Calmar, Handel einen Tag später | 0,23 | 0,59 | 0,39 | 0,58 |  |
| Startmonate mit Calmar über Halten, von 85 | 0 | 0 | 14 | 24 |  |
| Startmonate mit Calmar über A, von 85 | 0 | 0 | 14 |  |  |
| Nachbarn mit Calmar über Halten | 0 von 17 | 2 von 13 | 1 von 14 | 3 von 8 |  |
| Käufe und Verkäufe im Jahr | 25 | 28 | 43 | 27 | 0 |
| Ø Monat bei gleichem größten Rücksetzer (−8,1 %) | 0,22 % | 0,50 % | 0,32 % | 0,56 % | 0,31 % |

Zins auf freies Geld, US-Gesamtmarkt 1927–2020: Kandidat 0,76 % im Monat, Calmar 0,39, A 0,77 % und 0,28 (ohne Zins 0,60 % und 0,30 gegen 0,68 % und 0,25). In dem Markt, in dem die Muster entdeckt wurden, sieht der Kandidat also besser aus. Seit 2013 lag er auch dort hinter A.

## Alle 27 Varianten

Vorsprung vor A in Punkten im Monat bis 2012 / 2013–2020 (Mittel der zehn Märkte, gleiche Schwankung) · Calmar 2013–2020 (A 0,88) / 1972–2020 (A 0,34). Gewählt wurde nur nach der ersten Zahl.

| Weniger halten | A mal 0 | A mal 0,5 | A mal 0,75 |
|---|---|---|---|
| Mai bis September | −0,07 / +0,07 · 0,40 / 0,18 | +0,02 / +0,05 · 0,67 / 0,27 | +0,02 / +0,03 · 0,79 / 0,31 |
| Mai bis Oktober | −0,03 / +0,08 · 0,38 / 0,16 | +0,05 / +0,06 · 0,64 / 0,24 | +0,03 / +0,03 · 0,78 / 0,30 |
| Juni bis September | −0,04 / +0,08 · 0,60 / 0,26 | +0,02 / +0,06 · 0,75 / 0,31 | +0,02 / +0,03 · 0,82 / 0,33 |
| Juni bis Oktober | 0,00 / +0,09 · 0,53 / 0,22 | +0,05 / +0,07 · 0,72 / 0,27 | +0,03 / +0,03 · 0,81 / 0,31 |
| außer im Fenster letzte 1 plus erste 3 |  | +0,13 / −0,16 · 0,48 / 0,42 | +0,05 / −0,06 · 0,76 / 0,34 |
| außer im Fenster letzte 4 plus erste 3 |  | +0,10 / −0,19 · 0,52 / 0,36 | +0,04 / −0,08 · 0,78 / 0,36 |
| im zweiten Amtsjahr, April bis September | +0,01 / −0,04 · 0,52 / 0,37 | +0,02 / −0,02 · 0,71 / 0,37 |  |
| Mai bis Oktober, nicht am Monatswechsel | +0,12 / +0,01 · 0,33 / 0,16 | +0,11 / +0,03 · 0,64 / 0,25 | +0,05 / +0,02 · 0,76 / 0,29 |

| Auffüllen | nur mit Trend | immer |
|---|---|---|
| im Fenster letzte 1 plus erste 3 | +0,03 / −0,01 · 0,89 / 0,45 |  |
| im Fenster letzte 4 plus erste 3 | +0,03 / +0,01 · 0,87 / 0,36 |  |
| vor US-Feiertag | +0,02 / +0,01 · 0,94 / 0,34 | +0,03 / +0,01 · 0,95 / 0,40 |
| Fed-Tag und Tag davor | 0,00 / +0,03 · 0,89 / 0,38 | +0,01 / +0,07 · 0,88 / 0,36 |

- **Fünf der 27 haben in beiden Zeiträumen einen höheren Calmar als A,** alle fünf füllen auf. Allein heißt das wenig: Von 27 zufällig gelegten Mustern schaffen es im Mittel drei, in jedem vierten Durchgang mindestens fünf.
- **Offene Spur, gefunden bei der Prüfung: „vor US-Feiertag auffüllen, nur mit Trend“.** Prüft man sie wie den Kandidaten, erfüllt sie als einzige der 27 die Bedingungen 1 bis 4: 9 von 10 Märkten, Proben 1,3 und 2,9 %, alle sechs Gates, und der Calmar liegt auch bei doppelten Kosten über A (1972–2020 knapp: 0,296 gegen 0,294). Dass irgendeine der 27 so weit kommt, passiert durch Zufall nur in 0,5 % der Ziehungen (Gates und doppelte Kosten dabei nicht mitgezählt). Am Nein ändert das nichts: Ausgewählt wurde nach der vorab festgelegten Regel, der größte Vorsprung zählt. Der Nutzen wären 3 € im Monat bei 10.000 €, und im ETF hängt er an 13 Tagen in acht Jahren. Mit dem zuerst angemeldeten Maß wäre sie auch durchgefallen (50 und 20 %). Wer sie weiter verfolgen will, braucht andere Märkte, nicht dieselben Kurse noch einmal.
- **Jede Gruppe gegen ihren eigenen Zufall, bis 2012 → 2013–2020:** Sommer 0,2 → 9,7 %, Monatswechsel unter 0,1 → 91 %, Feiertag unter 0,1 → 12 %, Fed 0,6 → 8,1 %, Wahlzyklus 2,2 → 58 %, Sommer mit Monatswechsel unter 0,1 → 15 %. Nach der Anmeldung heißen alle unter 0,8 % „offene Spur“, das sind fünf der sechs. Seit 2013 bestätigt sich keine davon.
- **Wie sicher ist das Nein?** Beim Kandidaten und der Sommerbremse aus der ersten Tabelle sicher: in keinem von 85 Startmonaten vor A, auch 1972–2020 schlechter, auch mit doppelten Kosten. Die anderen 13 Sommerfassungen lagen ebenfalls in beiden Zeiträumen hinter A. Beim Monatswechsel sicher: Einen Effekt in alter Größe hätten die Proben fast immer erkannt (Probe 1 in 100, Probe 2 in 92 von 100 Fällen), Feiertage meist (100 und 78). Kleine Effekte in der Größe der Aufsätze erkennen sie oft nicht: Wahlzyklus 46 und 34, Sommer 41 und 33, Fed 8 und 3 von 100. Ausgeschlossen sind sie also nicht. In dieser Größe hätte A davon aber nur rund 0,01 Punkte im Monat, 1 € bei 10.000 €.

## Methode, vorab festgelegt

- **Reihenfolge:** angemeldet, bevor gerechnet wurde (Commit `4d8d2a3`), Proben geschärft vor der ersten echten Variante (`3214501`), Kandidat festgehalten vor „Prüfen“ (`4bcdbff`). Der volle Wortlaut steht dort in dieser Datei.
- **27 Varianten:** Sommerbremse 12 (A mal 0, 0,5, 0,75; ab 1. Mai oder 1. Juni; bis 30. September oder 31. Oktober). Monatswechsel 6 (letzte 1 oder 4 plus erste 3 Handelstage; außerhalb A mal 0,5 oder 0,75, oder im Fenster auffüllen). US-Feiertag 2, Fed 2 (Tag davor und Entscheidungstag, ab 1994), Wahlzyklus 2 (zweites Amtsjahr, April bis September, A mal 0 oder 0,5), Sommerbremse außer am Monatswechsel 3 (1. Mai bis 31. Oktober, ausgenommen letzter und erste drei Handelstage jedes Monats).
- **Auffüllen** = Soll auf min(1, 20 / s), nie über 100 %, „nur mit Trend“ = solange mindestens ein Trend-Drittel an ist. Schwelle 10 Punkte und Kosten 0,1 % je Rundreise wie bei A. Gehandelt wird zur Eröffnung. Bei der Fed heißt das: Kauf am Morgen davor, Verkauf am Morgen danach, denn um 20 Uhr ist Xetra zu.
- **Kalender nur aus festen Börsenregeln, nie aus den Kursen** (NYSE mit den Regeln von früher). Fed-Termine: `sim/suche/fed_termine.csv`, ohne außerordentliche Sitzungen, die kannte vorher niemand.
- **Auswahl bis 2012** auf zehn Märkten (US-Gesamtmarkt ab 1927, S&P 500, Nasdaq, DAX, FTSE, CAC, SMI, AEX, Nikkei, Hang Seng): der höchste Vorsprung vor A bei gleicher Schwankung, gemittelt mit den direkten Nachbarn, damit keine einsame Spitze gewinnt. Gemessen an einem gedachten Depot, das jeden Tag alle Märkte gleich hält, die es schon gibt.
- **Proben:** dieselben 27 Muster 2.000-mal an zufälligen Stellen, mit gleich vielen Tagen: der Sommer in jedem Jahr verschoben, das Fenster in jedem Monat, Feiertage und Fed-Termine einzeln, das Wahl-Halbjahr in jedem Vierjahresblock. Probe 1: bester echter gegen besten zufälligen bis 2012. Probe 2: ganze Suche wiederholt, es zählt der kleinere Vorsprung aus bis 2012 und 2013–2020.
- **Passen die Proben?** Erfundene Kalender mit Vorwissen liefen vorher durch (je 200). Kennt einer die sechs schwächsten Monate des Jahres mit 60 % Treffern, besteht er Probe 1 in 92 % der Fälle, mit 75 % Treffern Probe 2 in 98 % (verlangt je 80 %). Die erste Fassung der Proben schaffte nur 73 und 48 % und wurde deshalb ersetzt. Samt Gates bestehen von den 75-%-Kalendern nur 47 %, und ein perfekter fällt am Nachbar-Gate durch, weil seine Nachbarn so viel schlechter sind als er. Hier hat das nichts entschieden: Der Kandidat verfehlt schon das Calmar-Gate.
- **Siegel:** nur bei allen fünf Bedingungen, und nie für eine Variante mit Monatswechsel, weil H3 den ab 2021 schon gesehen hat.
- **Nachgerechnet** mit einem zweiten, einfachen Programm: A, Kandidat und drei weitere Varianten stimmen bis auf die letzte Stelle. Ein fremder Prüf-Agent hat alle 27 mit eigenem Code gerechnet, im ETF und 1972–2020: höchstens 0,002 Abstand, kein Programmfehler, der ein Ja versteckt. Einziger Unterschied: Am 3.10.2017 hat die ETF-Datei einen Kurs, obwohl Xetra zu war. Zählt man den Tag mit, sinkt der Kandidat von 0,48 auf 0,46 % im Monat.

**Quellen:** [Zhang/Jacobsen 2021](https://ideas.repec.org/a/eee/jimfin/v110y2021ics0261560620302242.html) · [McConnell/Xu 2008](https://rpc.cfainstitute.org/research/financial-analysts-journal/2008/equity-returns-at-the-turn-of-the-month) · [Ariel 1990](https://ideas.repec.org/a/bla/jfinan/v45y1990i5p1611-26.html) · [Ko/Yang: Feiertags-Effekt seit 1983 nur noch bei kleinen Firmen](https://cfr.ivo-welch.info/published/papers/ko2021pre.pdf) · [Lucca/Moench](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr512.html) · [Kurov u. a.: Anstieg vor der Fed nach 2011 verschwunden](https://www.skidmore.edu/economics/documents/KurovWolfeGilbert-TheDisappearingPre-FOMC-Announce-Drift-200914.pdf) · [Fidelity: zweites Amtsjahr](https://www.fidelity.com/learning-center/trading-investing/the-surprising-truth-about-midterms-and-stocks) · Fed-Termine: [federalreserve.gov](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm)
