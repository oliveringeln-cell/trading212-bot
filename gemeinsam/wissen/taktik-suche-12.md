# Taktik-Suche 12: Erholung auf A

Stand: 2027-01-01 · Oliver · Werkzeug: `sim/suche/runde12.py` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Vorgänger: `taktik-suche-1.md` (dort steht, was Kandidat A genau macht), `a-auf-branchen.md` (dort steht die Schwäche, um die es hier geht)

## Kurzfassung

**Frage:** Kandidat A, unsere beste Taktik, kommt nach kurzen Einbrüchen zu spät zurück. Hilft eine Regel, die nach einem tiefen Einbruch früher wieder einsteigt, ohne in langen Bärenmärkten auf jede Zwischenerholung hereinzufallen?

**Antwort: Nein.** Beim Nasdaq lag die ausgewählte Regel zwar vor A. In sechs von zehn Märkten war sie je Risiko aber schlechter, und im Mittel aller Märkte blieb bis 2012 bei gleicher Schwankung kein Vorsprung. Auf ihr Einstiegssignal ist kein Verlass: Bis 2012 war es besser als 98 von 100 gewürfelten, seit 2013 (nur drei Einbrüche) schlechter als 96 von 100. A bleibt, wie es ist. Das Siegel (die zurückgehaltenen Kurse ab 2021) bleibt zu.

| Ø Monat / größter Rücksetzer / Calmar, in Euro, nach Kosten | 2013–2020, SXRV.DE | 1972–2020, Nachbau |
|---|---|---|
| **Kandidat:** nach 15 % Einbruch wieder dabei, sobald der Kurs über seinem 20-Tage-Schnitt liegt | 1,19 % / −15,8 % / 0,96 | 0,92 % / −29,2 % / 0,40 |
| derselbe ohne Ampel: ab 15 % Einbruch durchgehend dabei | 1,26 % / −16,7 % / 0,97 | 0,83 % / −57,2 % / 0,18 |
| **A unverändert** | 1,08 % / −15,6 % / 0,88 | 0,83 % / −30,8 % / 0,34 |
| Nasdaq halten | 1,79 % / −28,4 % / 0,84 | 0,91 % / −83,1 % / 0,14 |

*Kandidat* = Lag der Index an einem der letzten 60 Handelstage mindestens 15 % unter seinem höchsten Schluss aus 250 Tagen, läuft die „Phase“. Steht dann die *Ampel* auf Grün (Schluss über dem Durchschnitt der letzten 20 Tage), hält er so viel, wie die Bremse von A erlaubt, auch wenn die langsamen Trends noch nach unten zeigen. Sonst ist er genau A. *Ohne Ampel* = in der ganzen Phase so viel, wie die Bremse erlaubt. *Größter Rücksetzer* = tiefster Fall vom letzten Höchststand. *Calmar* = Jahresrendite geteilt durch größten Rücksetzer, höher ist besser. *Nachbau* = Nasdaq in DM und Euro aus Indexdaten, für die Zeit vor dem ETF.

**Warum nicht?**
1. **Es klappt beim Nasdaq, aber nicht allgemein.** Der Calmar lag nur in 4 von 10 Märkten über dem von A. In Japan wäre der größte Rücksetzer von 28 auf 53 % gewachsen.
2. **Mehr Ertrag, aber auch mehr Auf und Ab.** Die 1.996 Wiedereinstiege in den zehn Märkten brachten zusammen mehr als A: 914 brachten mehr (im Mittel 1,7 Punkte), 1.077 weniger (im Mittel 1,1). Dafür schwankte das Konto stärker. Rechnet man das heraus, blieb bis 2012 nichts übrig.
3. **Seit 2013 half mehr Halten, nicht die Ampel.** Es gab seitdem nur drei Einbrüche, alle kurz. Ohne Ampel lief es da sogar besser als mit. In langen Bärenmärkten geht genau das schief: Ohne Ampel wäre das Konto 1972–2020 zwischendurch um 57 % gefallen. Ob ein Einbruch kurz oder lang wird, weiß man erst hinterher.

**Wie sicher ist das Nein?** Dass der Kandidat die vorher festgelegte Hürde verfehlt, ist sicher: Bis 2012 lag er bei gleicher Schwankung nur in 4 von 10 Märkten vorn (nicht dieselben vier wie oben, verlangt waren 7). Auch keine andere der 24 Varianten schafft es: Höchstens 6 Märkte lagen vorn, und in der zweiten Hälfte der Zeit bis 2012 waren alle 24 schlechter als A. Wie groß der Vor- oder Nachteil des Kandidaten wirklich ist, wissen wir nur grob: bis 2012 irgendwo zwischen −6 und +4 € im Monat bei 10.000 € (Jahre neu gezogen, 90 von 100 Fällen). Für die Idee an sich gilt: Einen Vorteil von 3 bis 6 € im Monat bei 10.000 € hätten wir meist bemerkt. Eine Ampel, die die nächsten zwei Wochen nur zu einem Zehntel kennt, besteht unsere drei Bedingungen zur Ampel in 87 von 100 Fällen. Weiß sie erst zehn Tage nach dem Tief etwas, sind es nur 36, sie bringt dann aber auch nur 2 bis 4 €. So kleine Vorteile übersieht die Probe also oft. Beim Nasdaq allein bleibt ein Rest Zweifel (nächster Abschnitt).

**Was hieße das für 10.000 €?** Mit dem Kandidaten 119 statt 108 € im Monat (2013–2020) und 92 statt 83 € (1972–2020). Mit etwa halbem Einsatz bleiben davon rund 4 €: 60 statt 56 € (2013–2020), beides bei 8 % größtem Rücksetzer.

**Empfehlung:** Nichts einbauen und auf diesen Kursen nicht nach weiteren Wiedereinstiegs-Regeln suchen. Auch ein Papierkonto hilft nicht weiter: In acht Jahren griff die Regel beim ETF nur 8-mal ein, an zusammen 63 Tagen.

## Beim Nasdaq war der Kandidat doch besser. Warum nehmen wir ihn nicht?

**Weil dort auch ein gewürfeltes Signal oft besser als A aussieht.** Wir haben die ganze Suche 2.000-mal mit gewürfelten Ampeln wiederholt (in den Tabellen „Würfel-Ampel“). Eine gewürfelte Ampel kann nichts wissen. Im Einbruch hält sie aber ungefähr so viel wie die echte, nur zu anderen Zeiten. In 52 % dieser Suchen schaffte die ausgewählte Variante beim Nasdaq alles, was wir dort verlangen (Bedingung 4 und 5 unten), in 84 % mindestens eine der 24. Mit der Variante des Kandidaten schaffen es 13 %. So weit vorn wie er lagen aber nur wenige (letzte Zeilen der Tabelle):

| So viele Würfel-Ampeln hätten mit dieser Variante einen höheren Calmar als A | Anteil |
|---|---|
| ETF | 69 % |
| lange Zeit | 23 % |
| ETF, doppelte Kosten | 58 % |
| lange Zeit, doppelte Kosten | 30 % |
| ETF, Februar bis Juni 2020 wie A | 70 % |
| alle fünf und alle Gates (Bedingung 4 und 5) | 13 % |
| mindestens eine der 24 Varianten schafft das (echt: 8, im Mittel 4,9) | 84 % |
| beim ETF und in der langen Zeit zugleich so weit vorn wie der Kandidat | 0,5 % |
| mindestens eine der 24 Varianten schafft das | 10 % |

**Und weil der Vorsprung beim ETF an zwei Wiedereinstiegen hängt.** Februar 2016 und Januar 2019 brachten zusammen 8,6 von insgesamt 10,5 Punkten.

| Wiedereinstieg beim ETF | Handelstage | Prozentpunkte mehr als A |
|---|---|---|
| 18.02.2016 | 23 | +3,0 |
| 24.03.2016 | 2 | +0,4 |
| 08.01.2019 | 29 | +5,6 |
| 22.02.2019 | 1 | +0,8 |
| 27.03.2020 | 1 | −0,4 |
| 31.03.2020 | 2 | −0,8 |
| 03.04.2020 | 1 | +0,7 |
| 07.04.2020 | 4 | +1,1 |

| Wiedereinstiege | Zahl | brachten mehr als A | brachten weniger |
|---|---|---|---|
| ETF 2013–2020 | 8 | 6 | 2 |
| Nasdaq in Euro 1972–2020 | 189 | 94 | 95 |
| zehn Märkte zusammen, bis 2020 | 1.996 | 914 | 1.077 |

**Ein Rest Zweifel bleibt.** Beim ETF und in der langen Zeit zugleich so weit vorn wie der Kandidat waren nur 0,5 bis 3 % der gewürfelten Ampeln, je nach ihrer Bauart. Rechnet man ein, dass wir 24 Varianten probiert haben, sind es 10 bis 16 %. In der Tabelle oben stehen die niedrigen Werte, warum sie eher zu niedrig sind, steht unter „Grenzen“. Das ist auffällig, aber kein Beleg: Wir sehen es erst im Nachhinein und nur in einem von zehn Märkten. Ein kleiner echter Vorteil beim Nasdaq ist damit nicht ausgeschlossen. Mit diesen Kursen lässt er sich nicht belegen.

## Drei weitere Fragen in Alltagssprache

**Kommt die Regel nach kurzen Einbrüchen früher zurück? Ja.** In allen kurzen Einbrüchen der Tabelle lag sie vor A, am deutlichsten 1987 und 2018/19.

**Fällt sie in langen Bärenmärkten auf Zwischenerholungen herein? Ja, aber mit Ampel und Bremse bleibt der Schaden meist klein.** 2000–2003 verlor sie 19,7 statt 17,8 %, 1973/74 in den USA 8,2 statt 0,1 %. Klar besser als A war sie nur 1929–1932.

**Hängt das Ergebnis am Absturz von 2020? Nein.** Gilt von Februar bis Juni 2020 dasselbe wie bei A, bleiben beim ETF 1,18 % im Monat, −15,6 % und ein Calmar von 0,97 (A: 1,08 %, −15,6 % und 0,88). Im Mittel aller Märkte bleibt bei gleicher Schwankung ein Vorsprung von 0,02 Punkten im Monat. Die mittlere gewürfelte Ampel schafft dort aber 0,06.

| Ergebnis / größter Rücksetzer | Kandidat | A | Halten | Kandidat minus A, Punkte |
|---|---|---|---|---|
| 1929–1932 (lang), US-Gesamtmarkt | −0,5 % / −22,0 % | −13,4 % / −18,4 % | −75,5 % / −84,1 % | +12,9 |
| 1937/38, US-Gesamtmarkt | −2,2 % / −20,5 % | −5,7 % / −16,5 % | −20,1 % / −51,0 % | +3,5 |
| 1973/74 (lang), US-Gesamtmarkt | −8,2 % / −25,9 % | −0,1 % / −15,0 % | −27,1 % / −48,2 % | −8,2 |
| 1987, US-Gesamtmarkt | −8,1 % / −18,1 % | −13,4 % / −18,2 % | −15,6 % / −33,1 % | +5,3 |
| 1973/74 (lang), Nasdaq in Euro | +10,4 % / −17,0 % | +10,1 % / −7,8 % | −56,4 % / −66,5 % | +0,3 |
| 1987, Nasdaq in Euro | −3,4 % / −18,8 % | −9,6 % / −18,5 % | −20,9 % / −45,4 % | +6,1 |
| 1990, Nasdaq in Euro | +29,9 % / −17,9 % | +25,4 % / −15,0 % | +14,4 % / −38,2 % | +4,5 |
| 2000–2003 (lang), Nasdaq in Euro | −19,7 % / −29,2 % | −17,8 % / −27,5 % | −76,1 % / −83,1 % | −1,9 |
| 2007–2009 (lang), Nasdaq in Euro | +11,4 % / −20,7 % | +13,0 % / −16,7 % | −10,2 % / −46,7 % | −1,6 |
| 2011, Nasdaq in Euro | +16,2 % / −7,3 % | +14,9 % / −7,4 % | +29,2 % / −16,3 % | +1,3 |
| 2015/16, ETF | +2,3 % / −11,0 % | −1,0 % / −13,2 % | +6,5 % / −23,0 % | +3,3 |
| 2018/19, ETF | +2,5 % / −9,7 % | −3,8 % / −9,7 % | +2,9 % / −18,8 % | +6,3 |
| 2020, ETF | +2,3 % / −15,8 % | +1,6 % / −15,6 % | +10,1 % / −28,4 % | +0,7 |

## Weiß die Ampel etwas?

Wer mehr hält, bekommt in steigenden Märkten fast immer mehr Rendite, aber auch mehr Auf und Ab. Deshalb vergleichen wir so, als würden beide gleich stark schwanken (*Vorsprung*), und mit gewürfelten Ampeln, die ähnlich viel halten.

| Vorsprung vor A bei gleicher Schwankung, Punkte im Monat, Mittel der Märkte | bis 2012 | 2013–2020 |
|---|---|---|
| Kandidat | −0,010 | +0,044 |
| Kandidat mit gewürfelter Ampel, der mittlere von 2.000 | −0,055 | +0,090 |
| Kandidat ohne Ampel | −0,162 | +0,177 |
| So viele gewürfelte waren mindestens so gut wie die echte | 1,8 % | 96 % |

- **Je mehr im Einbruch gehalten wurde, desto schlechter lief es bis 2012 und desto besser seit 2013.** Das liegt an den Einbrüchen: Bis 2012 waren lange dabei, seitdem nur kurze.
- **Die Ampel macht beides kleiner.** Bis 2012 holte sie gerade wieder herein, was das Mehr an Halten kostete, und war damit besser als 98 % der gewürfelten. Seit 2013 nahm sie den größten Teil des Gewinns wieder weg, 96 % der gewürfelten waren da besser.
- **Auch für sich allein weiß keine der drei Ampeln verlässlich etwas.** Keine war nach diesem Maß in beiden Zeiträumen besser als gewürfelt. *Zufall* = so viele gewürfelte Ampeln zeigten mindestens so einen großen Unterschied:

| Der Markt stieg am Tag nach Grün mehr als am Tag nach Rot, Punkte im Jahr | bis 2012 | Würfel-Ampel | Zufall | 2013–2020 | Würfel-Ampel | Zufall |
|---|---|---|---|---|---|---|
| über dem 20-Tage-Schnitt | +19 | +14 | 27 % | −14 | +24 | 93 % |
| 20-Tage-Hoch | +5 | +20 | 99 % | +19 | +40 | 94 % |
| 8 % über dem Tief | +8 | −7 | 0,4 % | +12 | +38 | 99 % |

Wir zählen **29 unabhängige Einbrüche, 26 bis 2012 und 3 danach**. In 22 davon brachte der Kandidat mehr als A, weil er mehr hielt. Bei gleicher Schwankung bleibt davon bis 2012 nichts übrig. Die langen ab 1929, 1973, 2000 und 2008 zeigen, wofür die Ampel gut ist: Ohne sie kostet das frühe Einsteigen dort 13 bis 51 Punkte. Die größten, in Prozentpunkten mehr als A, Mittel der Märkte:

| Einbruch (mehr als ein Drittel der Märkte in der Phase) | Kandidat | ohne Ampel |
|---|---|---|
| 1929-10 bis 1935-07 | +25,2 | −51,4 |
| 1937-05 bis 1939-11 | +8,3 | +10,5 |
| 1973-04 bis 1975-07 | +3,2 | −16,9 |
| 1987-10 bis 1988-12 | +4,6 | +15,5 |
| 1990-08 bis 1991-10 | +3,4 | +7,4 |
| 1998-08 bis 1999-06 | +4,7 | +8,7 |
| 2000-05 bis 2003-09 | −8,2 | −26,9 |
| 2008-01 bis 2009-12 | −0,9 | −13,4 |
| 2011-08 bis 2012-09 | +0,1 | +9,4 |
| 2015-08 bis 2016-10 | −0,6 | +8,9 |
| 2018-12 bis 2019-04 | +3,7 | +7,2 |
| 2020-02 bis 2020-12 | +2,5 | +7,7 |
| davon Februar bis Juni 2020 | +2,5 | +2,8 |

## Bedingungen, vorab festgelegt

*Gates* = die sechs Mindestanforderungen aus `suchregeln.md`. *Nachbarn* = dieselbe Regel, eine Zahl einen Schritt anders. *Probe 1* = So oft war eine ganze Suche mit gewürfelten Ampeln mindestens so gut. *Probe 2* = Die echte Ampel soll in beiden Zeiträumen besser sein als eine mittlere gewürfelte. Gezählt wird, wie viele gewürfelte Suchen das mindestens so gut schaffen. Die Bedingungen 1 bis 3 fragen, ob die Ampel etwas weiß, 4 und 5, ob es sich beim Nasdaq lohnt.

| Vorab verlangt | Ergebnis | erfüllt |
|---|---|---|
| 1. bis 2012 Vorsprung vor A in beiden Hälften der Zeit und in mindestens 7 von 10 Märkten | +0,046 und −0,054 Punkte im Monat, 4 von 10 (das schaffen 7,6 % der Würfel-Suchen) | **nein** |
| 2. Probe 1, bis 2012: höchstens 5 % der Würfel-Suchen so gut | 31 % (A unverändert 14 %, Halten 100 %) | **nein** |
| 2. Probe 2, bis 2012 und 2013–2020: höchstens 5 % | 100 % (A unverändert 100 %, Halten 100 %) | **nein** |
| 3. kein Einbruch trägt es allein | bis 2012 ohne den besten Einbruch −0,022. 2013–2020 ohne Februar bis Juni 2020 +0,022, die mittlere Würfel-Ampel +0,063 | **nein** |
| 4. alle sechs Gates 2013–2020 | Calmar 0,961, bei doppelten Kosten 0,923 (Halten 0,835), Rücksetzer −15,8 %, schwächster Nachbar bei 80 % | ja |
| 5. höherer Calmar als A, auch bei doppelten Kosten | ETF 0,961 gegen 0,883, bei doppelten Kosten 0,923 gegen 0,846. 1972–2020 0,400 gegen 0,338, bei doppelten Kosten 0,350 gegen 0,294. ETF, wenn von Februar bis Juni 2020 A gilt: 0,971 | ja |

**Nach der Anmeldung heißt das Nein,** denn 1 bis 3 sind nicht erfüllt. Dass er 4 und 5 erfüllt, beweist wenig: In 52 % der gewürfelten Suchen schafft der dort Gewählte das auch, mit der Variante des Kandidaten in 13 %. Die 100 % bei Probe 2 klingen schlimmer, als sie sind: Auf die Größe des Eingriffs umgerechnet sind es 92 %. Klar verfehlt bleibt sie.

| 2013–2020, SXRV.DE | Kandidat | ohne Ampel | A | Halten |
|---|---|---|---|---|
| Calmar | 0,961 | 0,970 | 0,883 | 0,835 |
| Calmar bei doppelten Kosten | 0,923 | 0,939 | 0,846 | 0,835 |
| Calmar, Handel zum Schluss desselben Tages | 0,885 | 0,925 | 0,692 |  |
| Calmar, Handel einen Tag später | 0,794 | 0,822 | 0,585 |  |
| Calmar, wenn von Februar bis April 2020 A gilt | 0,971 | 1,006 | 0,883 |  |
| Calmar, wenn von Februar bis Juni 2020 A gilt | 0,971 | 1,006 | 0,883 |  |
| Startmonate mit Calmar über Halten, von 85 | 66 | 85 | 24 |  |
| Startmonate mit Calmar über A, von 85 | 85 | 85 |  |  |
| Nachbarn mit Calmar über Halten | 12 von 15 | 10 von 13 | 3 von 8 |  |
| Käufe und Verkäufe im Jahr | 28 | 26 | 27 | 0 |
| Ø Monat bei gleichem größten Rücksetzer (−8,1 %) | 0,60 % | 0,61 % | 0,56 % | 0,31 % |
| US-Gesamtmarkt 1927–2020: Calmar ohne / mit Zins auf freies Geld | 0,26 / 0,32 | 0,12 / 0,13 | 0,25 / 0,28 |  |

- **Startmonate:** Start Januar 2011 bis Januar 2018, Ende immer Dezember 2020. Sie sind keine 85 einzelnen Belege: In allen stecken dieselben Einbrüche von 2018/19 und 2020.
- **Halten bei gleichem Rücksetzer:** einmal 7,8 % gekauft und nie nachgestellt. Stellt man den Anteil laufend nach wie bei A, sind es 0,50 statt 0,31 %.
- **Nachbarn** sind beim Kandidaten 15: die acht von A und sieben der neuen Regel.

## Die zehn Märkte

| Ø Monat / größter Rücksetzer / Calmar, ganze Zeit bis 2020 | Kandidat | A |
|---|---|---|
| US gesamt | 0,73 % / −35,4 % / 0,26 | 0,68 % / −34,1 % / 0,25 |
| S&P 500 | 0,64 % / −32,6 % / 0,25 | 0,62 % / −33,1 % / 0,23 |
| Nasdaq | 0,96 % / −30,1 % / 0,40 | 0,84 % / −28,7 % / 0,37 |
| DAX | 0,57 % / −33,3 % / 0,21 | 0,50 % / −27,1 % / 0,23 |
| FTSE | 0,29 % / −44,6 % / 0,08 | 0,28 % / −36,0 % / 0,10 |
| CAC | 0,30 % / −33,2 % / 0,11 | 0,29 % / −25,9 % / 0,14 |
| SMI | 0,53 % / −26,4 % / 0,25 | 0,52 % / −31,6 % / 0,20 |
| AEX | 0,49 % / −34,9 % / 0,17 | 0,46 % / −23,4 % / 0,24 |
| Nikkei | 0,56 % / −52,9 % / 0,13 | 0,52 % / −27,5 % / 0,23 |
| Hang Seng | 0,77 % / −34,9 % / 0,28 | 0,71 % / −29,7 % / 0,30 |

Mehr Rendite brachte die Regel in allen zehn, einen tieferen Rücksetzer aber in acht. Je Risiko besser war sie in den drei US-Märkten und in der Schweiz.

| Vorsprung vor A bei gleicher Schwankung, Punkte im Monat | US gesamt | S&P 500 | Nasdaq | DAX | FTSE | CAC | SMI | AEX | Nikkei | Hang Seng | zehn US-Branchen |
|---|---|---|---|---|---|---|---|---|---|---|---|
| bis 2012 | −0,02 | −0,04 | +0,07 | 0,00 | −0,02 | +0,02 | −0,06 | −0,06 | −0,03 | +0,02 | 0,00 |
| 2013–2020 | +0,13 | +0,07 | +0,08 | +0,11 | +0,02 | −0,12 | +0,02 | +0,09 | +0,05 | −0,06 | +0,09 |

Seit 2013 lag sie bei gleicher Schwankung in acht von zehn Märkten vorn. Die gewürfelten Ampeln lagen im Mittel aber noch weiter vorn (oben).

## Alle 24 Varianten

Je Feld: Vorsprung vor A bis 2012 / 2013–2020 in Punkten im Monat · Calmar 2013–2020 (A 0,88) / 1972–2020 (A 0,34). Ausgewählt wurde nur nach der ersten Zahl, gemittelt mit den direkten Nachbarn. Die letzten drei Zeilen sind nur zum Vergleich da.

| Ampel und Tiefe | ein Drittel | zwei Drittel | zwei Drittel mit Bremse | drei Drittel mit Bremse |
|---|---|---|---|---|
| über dem 20-Tage-Schnitt, ab 10 % | +0,002 / +0,018 · 0,86 / 0,31 | −0,025 / +0,049 · 0,83 / 0,26 |  |  |
| über dem 20-Tage-Schnitt, ab 15 % | 0,000 / +0,020 · 0,88 / 0,31 | −0,029 / +0,051 · 0,85 / 0,28 | +0,002 / +0,029 · 0,94 / 0,38 | −0,010 / +0,044 · 0,96 / 0,40 |
| über dem 20-Tage-Schnitt, ab 20 % | 0,000 / +0,018 · 0,86 / 0,31 | −0,029 / +0,040 · 0,83 / 0,25 |  |  |
| 20-Tage-Hoch, ab 10 % | −0,010 / +0,027 · 0,93 / 0,35 | −0,048 / +0,080 · 0,95 / 0,32 |  |  |
| 20-Tage-Hoch, ab 15 % | −0,010 / +0,028 · 0,93 / 0,37 | −0,049 / +0,076 · 0,96 / 0,36 | −0,012 / +0,050 · 0,94 / 0,37 | −0,034 / +0,085 · 0,98 / 0,37 |
| 20-Tage-Hoch, ab 20 % | −0,009 / +0,025 · 0,93 / 0,37 | −0,043 / +0,062 · 0,97 / 0,33 |  |  |
| 8 % über dem Tief, ab 10 % | −0,029 / +0,062 · 0,90 / 0,20 | −0,099 / +0,143 · 0,89 / 0,15 |  |  |
| 8 % über dem Tief, ab 15 % | −0,028 / +0,066 · 0,89 / 0,20 | −0,097 / +0,144 · 0,87 / 0,14 | −0,030 / +0,097 · 0,92 / 0,24 | −0,071 / +0,148 · 0,93 / 0,20 |
| 8 % über dem Tief, ab 20 % | −0,023 / +0,056 · 0,89 / 0,21 | −0,083 / +0,117 · 0,89 / 0,15 |  |  |
| ohne Ampel, ab 10 % | −0,031 / +0,096 · 0,92 / 0,21 | −0,136 / +0,176 · 0,86 / 0,16 |  |  |
| ohne Ampel, ab 15 % | −0,042 / +0,080 · 0,91 / 0,20 | −0,153 / +0,149 · 0,87 / 0,14 |  | −0,162 / +0,177 · 0,97 / 0,18 |
| ohne Ampel, ab 20 % | −0,036 / +0,081 · 0,93 / 0,19 | −0,138 / +0,153 · 0,96 / 0,13 |  |  |

- **Bis 2012 lag keine nennenswert vorn.** Drei lagen einzeln hauchdünn über null (höchstens +0,002), mit den Nachbarn gemittelt keine (beste −0,004). Für diesen Fall stand vorher fest: Dann ist die beste der Kandidat. Mit dem 20-Tage-Schnitt und einem Drittel ist die Regel praktisch gleich gut wie A.
- **Offene Spur: keine.** So hieße eine andere Variante, die alles erfüllt. Bedingung 4 und 5 erfüllen acht der 24, die Bedingungen 1 bis 3 zusammen keine.
- **Die dritte Ampel („8 % über dem Tief“) fällt auf, nützt aber nichts.** Ihre acht Fassungen bestehen als einzige Probe 2, waren also in beiden Zeiträumen besser als ihre gewürfelten Gegenstücke. Dass acht oder mehr das schaffen, kommt bei gewürfelten Suchen in 8 % der Fälle vor. Ein Grund: Sie war bis 2012 seltener grün als gewürfelt (59 gegen 62 % der Tage in der Phase) und seit 2013 öfter (71 gegen 60 %), und genau so herum half es. Besser als A war sie trotzdem nicht. Bis 2012 lagen alle acht dahinter (0,02 bis 0,10 Punkte im Monat), und 1972–2020 wäre das Konto zwischendurch um 43 bis 65 % gefallen.

## Was die Forschung sagt

- **Dafür:** Zeigte der langsame Trend nach unten und der schnelle nach oben, war der nächste Monat in den USA 1969–2018 im Schnitt gut: 9,6 % im Jahr über dem Zins. Zeigten beide nach unten, waren es −7,7 % (Goulding, Harvey, Mazzoleni).
- **Dagegen, aus derselben Arbeit:** In 43 % der Fälle ging es danach zurück in den vollen Abwärtstrend, nur in 14 % in den vollen Aufwärtstrend. Die Autoren raten, nur zum Teil einzusteigen.
- **Die Vermutung „nach einer Panik bleibt die Schwankung hoch, obwohl die Kurse schon steigen“ stützt die Forschung nicht.** Moreira und Muir messen das Gegenteil: Die Schwankung geht schneller zurück als der höhere erwartete Ertrag. Direkt nach dem Schreck lohnt sich weniger halten, später schrittweise wieder mehr. Genau das tut die Bremse von A schon.
- **In Einbrüche hinein kaufen** war im S&P 500 1965–2025 bei über 60 % von 196 Regeln je Risiko schlechter als Halten. Gut war es nur bei kurzen Einbrüchen (AQR, verkauft selbst Trendfonds). Das passt zu unserem Ergebnis.

## Methode, vorab festgelegt

- **Reihenfolge:** angemeldet, bevor eine echte Variante gerechnet wurde (Commit `dc5d3e9`), Kandidat festgehalten vor „Prüfen“ (`c98376f`). Der volle Wortlaut steht dort in dieser Datei. Erst nach den Ergebnissen kamen dazu: der Vergleich „ohne Ampel“ mit Bremse (angemeldet waren nur Fassungen ohne Bremse), die Kennzahlen je Markt, die einzelnen Wiedereinstiege und die Tabelle mit den gewürfelten Ampeln beim Nasdaq. Am Urteil ändern sie nichts.
- **Erholungs-Phase:** An mindestens einem der letzten 60 Handelstage lag der Schluss mindestens 10, 15 oder 20 % unter dem höchsten Schluss aus 250 Handelstagen.
- **Drei Ampeln.** Grün heißt: Schluss über dem Durchschnitt der letzten 20 Tage. Oder: Zuletzt kam ein 20-Tage-Hoch, nicht ein 20-Tage-Tief. Oder: Schluss mindestens 8 % über dem tiefsten Schluss seit dem Tag mit dem höchsten Schluss der letzten 250 Tage.
- **24 Varianten:** Gilt die Phase und steht die Ampel auf Grün, hält die Taktik mindestens einen festen Anteil, sonst ist sie genau A. 18 ohne Bremse (drei Ampeln, Tiefe 10, 15, 20 %, mindestens ein oder zwei Drittel), 6 mit Bremse (drei Ampeln, Tiefe 15 %, mindestens zwei oder drei Drittel, mal min(1, 20 / s), s = Schwankung aus 20 Tagen). „Drei Drittel mit Bremse“ heißt also: so viel, wie die Bremse erlaubt.
- **Handel wie bei A:** Signal vom Schluss, Handel zur nächsten Eröffnung (in den zehn Märkten zum nächsten Schluss, wo es keine Eröffnung gibt), Schwelle 10 Punkte, 0,1 % je Rundreise, kein Zins auf freies Geld, nie über 100 %.
- **Auswahl bis 2012** nach dem Vorsprung, gemittelt über US-Gesamtmarkt (ab 1927), S&P 500, Nasdaq, DAX, FTSE, CAC, SMI, AEX, Nikkei und Hang Seng (je eine Stimme) und zehn US-Branchen (zusammen eine). Kandidat ist unter allen Varianten mit mindestens 70 % des besten Werts die mit dem kleinsten Eingriff. Liegt keine über null, ist es die beste.
- **Was ein Einbruch ist:** Mehr als ein Drittel der zehn Märkte ist zugleich in der 15-%-Phase. So zählt ein weltweiter Absturz nur einmal.
- **Gewürfelte Ampeln:** dieselben drei Signale, aber aus einem gewürfelten Kurs (alle Märkte in denselben 4-Wochen-Stücken neu gemischt). Einbrüche, A und alle Erträge bleiben echt. Bis 2012 sind sie in jeder Lage (Zahl der Trend-Drittel von A mal Tiefe des Einbruchs) fast so oft grün wie die echten, höchstens neun Punkte daneben. „Gleich viel mehr halten an irgendwelchen Tagen“ wäre der falsche Vergleich. Er würde messen, wie Einbrüche ausgingen, und nicht, ob die Ampel etwas weiß.
- **Passt die Probe?** Erfundene Ampeln mit Vorwissen liefen vorher durch die ganze Suche, je 300. Ihr Kurs ist zu einem Teil der echte, wie er zehn Handelstage später steht. Verlangt war: Mit 10 % Vorwissen bestehen mindestens 80 % jede der Bedingungen 1 bis 3, und volles Wissen besteht alles. Das war erfüllt:

| Erfundene Ampel | Vorsprung bis 2012 / 2013–2020 | 1 breit | Probe 1 | Probe 2 | 3 kein Einbruch allein | 1 bis 3 zusammen | 4 und 5 zusammen | alles |
|---|---|---|---|---|---|---|---|---|
| Würfel-Ampel, weiß nichts | −0,001 / +0,030 | 7,6 % | 4,9 % | 5,0 % | 7,9 % | 0,5 % | 52 % | 0,3 % |
| weiß 2,5 % | +0,015 / +0,044 | 61 % | 72 % | 52 % | 70 % | 31 % | 60 % | 21 % |
| weiß 5 % | +0,022 / +0,051 | 85 % | 95 % | 73 % | 86 % | 62 % | 65 % | 44 % |
| weiß 10 % | +0,035 / +0,056 | 98 % | alle | 90 % | 96 % | 87 % | 71 % | 63 % |
| weiß 20 % | +0,050 / +0,063 | alle | alle | 98 % | 99 % | 98 % | 77 % | 76 % |
| weiß 100 % | +0,094 / +0,088 | alle | alle | alle | alle | alle | alle | alle |
| weiß 5 %, erst zehn Tage nach dem Tief | +0,013 / +0,038 | 57 % | 83 % | 28 % | 36 % | 17 % | 60 % | 11 % |
| weiß 10 %, erst zehn Tage nach dem Tief | +0,019 / +0,041 | 81 % | 96 % | 43 % | 57 % | 36 % | 59 % | 23 % |
| weiß 20 %, erst zehn Tage nach dem Tief | +0,029 / +0,048 | 97 % | alle | 73 % | 81 % | 69 % | 67 % | 50 % |

- **Was mit Vorwissen drin wäre:** Stünde heute schon fest, wie die Ampel in zehn Handelstagen steht, brächte das bei gleicher Schwankung rund 20 € im Monat bei 10.000 €, mit dem größten Eingriff rund 32 €. Das kann keine echte Ampel. Die erfundenen Ampeln in der Tabelle tragen zusätzlich das Gefälle der gewürfelten Kurse und wissen deshalb etwas weniger, als ihr Name sagt. Ohne das Gefälle brächte volles Wissen mit derselben Variante +0,199 / +0,198 statt +0,094 / +0,088. Die Probe bleibt so empfindlich wie behauptet: Mit 10 % Vorwissen bestehen dann 89 statt 87 von 100.
- **Fehlalarm:** Die 24 echten Regeln liefen auch auf 600 ganz neu gewürfelten Märkten. In den Stücken von 1 Woche gibt es nichts zu finden. In denen von 4 Wochen stecken kurze Erholungen aus den echten Kursen noch drin. Die drei Bedingungen zur Ampel zusammen schaffen in beiden nur 1,3 %:

| Zufallsmärkte, in denen es nichts zu finden gibt | Zahl | 1 breit | Probe 1 | Probe 2 | 3 kein Einbruch trägt es allein | 1 bis 3 zusammen |
|---|---|---|---|---|---|---|
| Stücke von 1 Woche | 300 | 76 % | 4,3 % | 6,3 % | 37 % | 1,3 % |
| Stücke von 4 Wochen | 300 | 76 % | 11 % | 7,3 % | 38 % | 1,3 % |

- **Dreimal geändert, vor der Anmeldung und nur nach den erfundenen Ampeln:** Zuerst sollte einfach der höchste Wert gewinnen. Dann fiel sogar die Ampel mit vollem Wissen durch. Probe 2 zählte zuerst den rohen Vorsprung, und Bedingung 3 verlangte nach 2013 nur „über null“. Das schaffte dort fast jede gewürfelte Ampel.
- **Siegel:** wäre nur bei allen fünf Bedingungen aufgegangen, und nur nach einer eigenen Entscheidung des Auftraggebers.
- **Nachgerechnet** mit einem zweiten, einfachen Programm ohne `sim/suche`: A, alle 24 Varianten und der Kandidat ohne Ampel stimmen beim ETF und 1972–2020 bis auf die letzte Stelle, der Vorsprung in den zehn Märkten für alle 24 ebenso (`trading212-daten/forschung/suche-12/` auf Olivers PC). Der ETF kam dabei direkt aus den Rohdaten, die anderen Kursreihen fertig aus `sim/suche`. Das Nein hängt nicht an den gewürfelten Ampeln, denn Bedingung 1 scheitert schon an den echten Kursen.
- **Unabhängig geprüft** am 2027-01-01 von einem anderen Agenten mit eigenem Programm, nur aus den Rohkursen: alle Tabellen mit echten Kursen gleich. Die gewürfelten Ampeln hat er in zwei anderen Bauarten nachgebaut, gleiches Bild: bis 2012 waren 1,0 und 0,7 % mindestens so gut wie die echte (hier 1,8 %), seit 2013 96 und 85 % (hier 96 %). Auch ganz ohne Kosten und mit Kauf zum selben Schluss schafft keine der 24 Bedingung 1.

**Grenzen**
- **Wenige Fälle.** 29 unabhängige Einbrüche sind wenig, und seit 2013 war kein langer dabei.
- **Keine unberührten Kurse.** Die Idee stammt aus dem US-Gesamtmarkt seit 1980, und schnelle Erholungen wie 2009, Anfang 2019 und 2020 kennt jeder, der solche Regeln vorschlägt. Das hätte ein Ja geschwächt. Ein Nein schwächt es nicht.
- **Die gewürfelten Ampeln halten nicht genau gleich viel** (nachträglich gemessen). Mit der Regel des Kandidaten war ihr Mehr gegen A bis 2012 rund 10 % größer als bei der echten und seit 2013 rund 8 % kleiner. Bei der dritten Ampel sind es bis 24 % mehr und bis rund 30 % weniger. Beides begünstigt die echten Ampeln, das Nein wird dadurch also eher sicherer. In der Anmeldung stand es für die dritte Ampel versehentlich andersherum. Beim ETF war ihr Mehr seit 2013 sogar ein Viertel kleiner, und im Mittel der Märkte steigen sie rund 15 % seltener ein. Die 0,5 % im Nasdaq-Abschnitt sind deshalb zu niedrig. Mit genau gleich viel Zeit im Markt sind es rund 3 %.
- **Kosten in der Panik:** Auch im März 2020 sind 0,1 % je Rundreise gerechnet. In Wirklichkeit ist der Abstand zwischen Kauf- und Verkaufskurs an solchen Tagen größer. Das träfe den Kandidaten mehr als A.
- **Steuern** sind wie in allen Suchen nicht gerechnet.

**Nicht geprüft:** Kurse ab 2021, also auch nicht der lange Rückgang von 2022. Ampeln aus anderen Daten als dem Kurs, etwa Marktbreite oder Optionspreise. Andere Längen nur als Nachbarn des Kandidaten (15 und 25 statt 20 Tage, Phase 40 und 80 statt 60 Tage). Einzelaktien.

**Lehre für spätere Suchen:** Ein Zusatz, der mehr hält als A, muss gegen gewürfelte Signale antreten, die in derselben Lage gleich oft an sind. Nur gegen A zu gewinnen heißt wenig: Beim ETF schaffen das 2013–2020 auch 69 % der gewürfelten.

**Nachrechnen:** `python -m sim.suche.runde12` mit `eichen` (rund 20 Minuten), `fehlalarm` (rund 80 Minuten), `lernen`, `pruefen` und `text`. Der letzte Schritt zeigt alle Tabellen. Test: `python tests/test_suche12.py`, rund zwei Minuten.

**Quellen:** [Goulding/Harvey/Mazzoleni: Momentum Turning Points, 2023](https://econpapers.repec.org/RePEc:eee:jfinec:v:149:y:2023:i:3:p:378-406) ([Fassung von 2020, daraus die Zahlen](https://benny.aeaweb.org/conference/2021/preliminary/paper/492Ds6fk)) · [Moreira/Muir: Volatility Managed Portfolios](https://www.nber.org/papers/w22208.pdf) · [AQR: Hold the Dip, 2025](https://www.aqr.com/insights/research/alternative-thinking/hold-the-dip)
