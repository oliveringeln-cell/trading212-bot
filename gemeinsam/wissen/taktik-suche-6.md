# Taktik-Suche 6: Trendfonds neben Kandidat A

Stand: 2026-12-30 · Oliver · Werkzeug: `sim/suche/` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Vorgänger: `taktik-suche-1.md` bis `taktik-suche-4.md`

## Kurzfassung

**Frage:** Kandidat A („H1 mit Schwankungs-Bremse“) ist unsere beste Taktik. Er hält den Nasdaq-100, solange der Kurs über seinen Durchschnitten liegt, und weniger davon, wenn die Börse stark schwankt. Mit halbem Einsatz braucht er seit 1985 im Schnitt nur rund ein Drittel des Geldes. Bringt es mehr, einen Teil vom Rest in einen **Trendfonds** (Managed Futures) zu legen? So ein Fonds folgt weltweit Trends bei Aktien, Anleihen, Währungen und Rohstoffen, auch fallenden.

**Antwort: Nein, nicht belegt.** Mit echten Fonds (2013–2020) war „A und Trendfonds“ praktisch genauso gut wie A allein. Keine der zehn Varianten erfüllt alle vorab festgelegten Bedingungen. Das Siegel bleibt zu, A bleibt unverändert.

| Ø Monat bei gleichem größten Rücksetzer | A allein, halber Einsatz | beste Variante: 70 % nach A, 30 % Trendfonds in Euro | zum Vergleich: 70 % nach A, 30 % Geldmarkt |
|---|---|---|---|
| 1985–2012, Rücksetzer höchstens 14,0 %, Fonds bis 2009 nachgebaut | 0,35 % | 0,68 % | 0,53 % |
| **2013–2020, Rücksetzer höchstens 8,1 %, echte Fonds** | **0,56 %** | **0,57 %** | **0,55 %** |
| 2013–2020 bei doppelten Kosten | 0,54 % | 0,53 % | 0,54 % |

Begriffe: *Rücksetzer* = Verlust vom letzten Hoch. *Bei gleichem größten Rücksetzer* = jedes Depot ist so groß gestellt, dass es im schlimmsten Fall so viel verliert wie A mit halbem Einsatz, nie mit mehr als 100 % des Geldes. *Punkte* = Prozentpunkte pro Monat. *Mehrertrag* = was ein Fonds über den Geldmarkt hinaus bringt. *Calmar* = Jahresrendite geteilt durch größten Rücksetzer, höher ist besser. *Gates* = die sechs Mindestanforderungen aus `suchregeln.md`. *Siegel* = Kurse ab 2021, die je Familie nur einmal angesehen werden dürfen. *Nachbau* = Trendfonds aus Forschungsdaten, für die Zeit vor den echten Fonds.

Auf 10.000 € gerechnet brachte der Trendfonds vor 2013 rund 32 € im Monat mehr, danach gut 1 €.

**Warum nicht?**
1. **Mit echten Fonds ist der Vorteil fast null:** 2013–2020 0,01 Punkte im Monat. Das schafft auch jeder vierte erfundene Fonds, der gar nichts kann.
2. **Der Vorteil vor 2013 ist zu rund drei Vierteln nur Zins.** Im Fonds steckt der Geldmarktzins, das freie Geld von A liegt in unserer Rechnung bei 0 %. Bekommt alles freie Geld auf beiden Seiten diesen Zins, bleiben von 0,32 Punkten noch 0,08. A allein käme dann bei gleichem Rücksetzer auf 0,70 % im Monat, die beste Variante mit Fonds steht hier bei 0,68 %. (Vom Prüfer mit eigenem Code gerechnet, nach dem Ergebnis.) Der Rest hängt an einem Nachbau der Fonds aus Forschungsdaten.
3. **Mit einem Fonds in Dollar war A allein 2013–2020 bei jeder Aufteilung besser.** So ist `DBMFE` gebaut, der größte der drei ETFs. Auf Euro-Basis und ohne Aktien darin gibt es bei Trading 212 nur `EEAU`, und den erst seit Mai 2026.

**Knapp war es nur auf den ersten Blick.** Vier von fünf Bedingungen sind erfüllt, auch die Zufallsprobe (2,6 und 2,0 %, erlaubt 5 %). Verfehlt ist ein einziges Gate: Bei doppelten Kosten kommt die Variante auf Calmar 0,82, Nasdaq halten auf 0,84. Mit 0,5 % weniger Fondsgebühren im Jahr hätte sie alles bestanden, und die neuen ETFs sind rund 1 % billiger als die Fonds in unserer Rechnung. Das Siegel bleibt trotzdem zu:
- **Die Regeln standen vorher fest.** Wer sie ändert, nachdem er das Ergebnis kennt, besteht am Ende jede Probe.
- **Mit Zins auf beiden Seiten wäre auch die Zufallsprobe verfehlt** (6,6 und 6,9 %), und bei doppelten Kosten hält das Gate nur in 2 von 85 Startmonaten.
- **Klar besser als A war die Variante mit echten Fonds nicht.** 2013–2020 sind es 0,01 Punkte im Monat. Das erfüllt die angemeldete Bedingung „besser“, aber mehr nicht. Mit 1 % weniger Gebühren wären es 0,04, auf 10.000 € rund 4 €. Erst ab 0,08 wäre es dort mehr als Zufall.
- **Der Blick würde wenig beweisen.** Dass 2022 für Trendfonds ein sehr gutes Jahr war, wissen wir schon.

**Empfehlung**
1. Keinen Trendfonds kaufen, auch nicht auf Papier, und nicht weiter an den Anteilen drehen.
2. **Zuerst Zinsen auf das freie Geld einschalten.** Das ist der einfache Teil des Vorteils, ohne neuen Fonds und ohne Handel. Der Vorschlag liegt seit dem 28.12. bei Dilara (`../vorschlaege.md`).
3. Frühestens im Frühjahr 2028 neu ansehen. Dann hat `DBMFE` drei Jahre echte Kurse, und man sieht, ob die ETFs halten, was unsere Rechnung annimmt. Ein Papierdepot braucht es dafür nicht, die Kurse gibt es dann ohnehin.

**Wie sicher ist das Nein?** Einen Fonds mit 5 % Mehrertrag im Jahr hätten wir in 8 von 10 Fällen gefunden, einen mit 3 % nur in jedem zweiten. Der echte Fondskorb brachte 2013–2020 2,5 %, zusammen mit dem Nachbau seit 1985 3,4 %. Das Nein heißt also „nicht belegt“, nicht „nutzlos“. Am meisten spricht für ihn die lange Krise von März 2000 bis März 2003: In der Nachrechnung verlor das Konto je nach Nachbau 8 bis 11 statt 17 %. Aber auch das ist vor allem Zins: Mit Zinsen auf alles freie Geld hätte A allein nur 7,5 % verloren.

## Die fünf Bedingungen für das Siegel

Gerechnet für die gewählte Variante „70 % nach A, 30 % Trendfonds in Euro“.

| Bedingung | erfüllt? |
|---|---|
| 1. Alle sechs Gates 2013–2020 | **nein**, fünf von sechs. Bei doppelten Kosten Calmar 0,820 gegen 0,835 beim Halten |
| 2. Besser als A | ja. Vorsprung +0,324 (mit dem Nachbau „index“ +0,293) und +0,013 Punkte. Calmar 2013–2020 0,890 gegen 0,883, 1985–2020 0,65 gegen 0,33 |
| 3. Zufallsprobe höchstens 5 % | ja, 2,6 % (4-Wochen-Stücke) und 2,0 % (12-Wochen-Stücke) |
| 4. In beiden Zeiträumen besser als mit Geldmarkt | ja, +0,324 gegen +0,177 und +0,013 gegen −0,008 |
| 5. Im Mittel besser als mit Gold und mit US-Anleihen | ja, +0,169 gegen −0,005 und +0,083 |

**Das verfehlte Gate sagt wenig über den Fonds.** Es vergleicht Depots verschiedener Größe, und kleine haben von selbst einen etwas schlechteren Calmar. A allein fällt dort mit halbem Einsatz auch durch (0,825), nur mit vollem nicht (0,846). Bei gleichem Rücksetzer läge die Variante auch mit doppelten Kosten vor dem Halten (0,53 gegen 0,50 % im Monat). Rückwirkend ändern wir das nicht. Ein Vorschlag für die nächste Suche steht unter „Was offen ist“.

**Entscheidend ist die Zeile 2013–2020.** +0,013 Punkte sind so wenig, dass kleine Änderungen das Vorzeichen drehen (siehe „Woran hängt das Ergebnis?“).

## Die Hauptzahl: Ø Monat bei gleichem größten Rücksetzer

In Prozent, in Klammern der Abstand zu A in Punkten. Fett: Varianten mit Trendfonds, die vor A liegen.

**1985–2012**, A mit halbem Einsatz: 0,354 % bei −14,0 % (an Monatsenden gemessen)

| Aufteilung | Trendfonds, Dollar | Trendfonds, Euro | Geldmarkt (XEON) | Gold (4GLD) | US-Anleihen (IUSM) |
|---|---|---|---|---|---|
| A 50 % + 25 % | **0,453 (+0,099)** | **0,671 (+0,317)** | 0,550 (+0,196) | 0,382 (+0,028) | 0,425 (+0,070) |
| A 50 % + 50 % | **0,382 (+0,028)** | **0,676 (+0,321)** | 0,528 (+0,173) | 0,344 (−0,011) | 0,423 (+0,068) |
| A 70 % + 30 % | **0,457 (+0,102)** | **0,679 (+0,324)** | 0,532 (+0,177) | 0,391 (+0,036) | 0,433 (+0,078) |
| A voll, halbes freies Geld | **0,365 (+0,011)** | **0,416 (+0,062)** | 0,451 (+0,097) | 0,297 (−0,058) | 0,398 (+0,044) |
| A voll, ganzes freies Geld | 0,274 (−0,080) | **0,387 (+0,033)** | 0,539 (+0,184) | 0,220 (−0,134) | 0,369 (+0,015) |

**2013–2020**, A mit halbem Einsatz: 0,561 % bei −8,1 % (täglich gemessen)

| Aufteilung | Trendfonds, Dollar | Trendfonds, Euro | Geldmarkt (XEON) | Gold (4GLD) | US-Anleihen (IUSM) |
|---|---|---|---|---|---|
| A 50 % + 25 % | 0,470 (−0,092) | 0,561 (0,000) | 0,552 (−0,009) | 0,508 (−0,053) | 0,650 (+0,089) |
| A 50 % + 50 % | 0,402 (−0,160) | 0,485 (−0,076) | 0,539 (−0,022) | 0,425 (−0,137) | 0,577 (+0,016) |
| A 70 % + 30 % | 0,523 (−0,039) | **0,575 (+0,013)** | 0,554 (−0,008) | 0,516 (−0,046) | 0,648 (+0,087) |
| A voll, halbes freies Geld | 0,513 (−0,049) | 0,517 (−0,045) | 0,547 (−0,015) | 0,530 (−0,031) | 0,647 (+0,085) |
| A voll, ganzes freies Geld | 0,405 (−0,156) | 0,406 (−0,155) | 0,532 (−0,030) | 0,495 (−0,067) | 0,691 (+0,130) |

| Zum Vergleich | 1985–2012 | 2013–2020 |
|---|---|---|
| Kandidat D („Geteiltes Konto“) | 0,534 (+0,179) | 0,560 (−0,002) |
| Nasdaq halten, nur mit so viel Geld (10 % und 26 %) | 0,118 (−0,236) | 0,509 (−0,052) |
| ohne Taktik, je zur Hälfte Nasdaq und Trendfonds, Dollar / Euro | 0,194 / 0,249 | 0,543 / 0,540 |

- **Nur eine von zehn Varianten liegt in beiden Zeiträumen vor A.**
- **Dollar schadet.** Umgerechnet in Euro schwankt der Dollar-Fonds 12 bis 13 % im Jahr, auf Euro-Basis nur 7 bis 8 %. Und der Dollarkurs bewegt unseren Nasdaq-ETF gleich mit.
- **Die echten Fonds liefen etwas mehr mit A als der Nachbau.** Gleichlauf der Monate auf Euro-Basis 0,28 nach 2013 statt 0,16 davor, in Dollar 0,33 und 0,46 (1 = immer gemeinsam, 0 = unabhängig). An der Zeit liegt es nicht: Der Nachbau läge nach 2013 bei 0,05.
- **Das freie Geld mit dem Fonds aufzufüllen brachte immer weniger als der beste feste Anteil.** Der Fonds muss dann bei jeder Bewegung von A mitgehandelt werden. Das kostet 0,7 bis 1,5 % im Jahr.
- **US-Anleihen waren die einzige Beimischung, die in beiden Zeiträumen bei jeder Aufteilung half.** Eine Empfehlung ist das nicht: Bis 2020 fielen die Zinsen fast 40 Jahre lang, und dass 2022 Aktien und Anleihen zusammen fielen, ist bekannt.

## Alle zehn Varianten in der Größe aus dem Namen

Ø Monat / größter Rücksetzer / Calmar, in Euro, nach Kosten

| Variante | 1985–2012, Nachbau | 2013–2020 | 2013–2020, doppelte Kosten | verfehlte Gates |
|---|---|---|---|---|
| A 50 % + 25 %, Dollar | 0,46 % / −14,2 % / 0,40 | 0,63 % / −10,6 % / 0,74 | 0,61 % / −11,0 % / 0,69 | Halten, doppelte Kosten |
| A 50 % + 50 %, Dollar | 0,55 % / −20,8 % / 0,33 | 0,71 % / −13,9 % / 0,64 | 0,69 % / −14,3 % / 0,60 | Halten, doppelte Kosten |
| A 70 % + 30 %, Dollar | 0,60 % / −18,8 % / 0,40 | 0,86 % / −13,6 % / 0,80 | 0,84 % / −14,1 % / 0,74 | Halten, doppelte Kosten |
| A voll, halbes freies Geld, Dollar | 0,63 % / −27,8 % / 0,28 | 1,05 % / −16,7 % / 0,80 | 0,95 % / −18,5 % / 0,65 | Halten, doppelte Kosten |
| A voll, ganzes freies Geld, Dollar | 0,59 % / −32,3 % / 0,23 | 1,01 % / −20,2 % / 0,63 | 0,86 % / −22,9 % / 0,47 | Halten, doppelte Kosten, Rücksetzer |
| A 50 % + 25 %, Euro | 0,52 % / −9,9 % / 0,64 | 0,60 % / −8,6 % / 0,86 | 0,58 % / −9,0 % / 0,80 | doppelte Kosten |
| A 50 % + 50 %, Euro | 0,68 % / −10,4 % / 0,81 | 0,63 % / −10,5 % / 0,74 | 0,61 % / −11,0 % / 0,69 | Halten, doppelte Kosten |
| **A 70 % + 30 %, Euro (gewählt)** | 0,68 % / −13,6 % / 0,62 | 0,82 % / −11,5 % / 0,89 | 0,79 % / −12,0 % / 0,82 | doppelte Kosten |
| A voll, halbes freies Geld, Euro | 0,71 % / −25,4 % / 0,35 | 1,02 % / −16,2 % / 0,80 | 0,93 % / −17,9 % / 0,65 | Halten, doppelte Kosten |
| A voll, ganzes freies Geld, Euro | 0,75 % / −28,4 % / 0,33 | 0,96 % / −19,2 % / 0,63 | 0,81 % / −21,8 % / 0,46 | Halten, doppelte Kosten |

| Zum Vergleich | 2013–2020 | 1985–2020 am Stück, Nachbau, an Monatsenden |
|---|---|---|
| gewählte Variante | 0,82 % / −11,5 % / 0,89 | 0,71 % / −13,6 % / 0,65 |
| dieselbe mit Geldmarkt | 0,76 % / −11,4 % / 0,84 | 0,63 % / −15,7 % / 0,50 |
| dieselbe mit US-Anleihen | 0,86 % / −10,7 % / 1,02 | 0,68 % / −19,9 % / 0,43 |
| Kandidat A voll | 1,08 % / −15,6 % / 0,88 | 0,76 % / −28,9 % / 0,33 |
| Kandidat A mit halbem Einsatz | 0,56 % / −8,1 % / 0,86 | 0,40 % / −14,0 % / 0,35 |
| Kandidat D voll | 1,04 % / −15,1 % / 0,87 | 0,83 % / −20,5 % / 0,51 |
| Nasdaq halten | 1,79 % / −28,4 % / 0,84 | 1,02 % / −81,7 % / 0,16 |

## Zufallsprobe

**Frage:** Wie oft wäre ein Fonds ohne jedes Können neben A mindestens so gut gewesen? Er schwankt wie der echte, bringt im Mittel aber nur den Geldmarktzins. A bleibt echt.

| Was in die Probe geht | Probenwert | 4-Wochen-Stücke | 12-Wochen-Stücke |
|---|---|---|---|
| **Trendfonds, beste der zehn Varianten** | 0,169 | **2,6 %** | **2,0 %** |
| US-Anleihen | 0,083 | 18 % | 21 % |
| A unverändert | 0 | 33 % | 34 % |
| Geldmarkt, Gold, Kandidat D, Nasdaq mit festem Anteil | keiner, in einem Zeitraum hinter A | 100 % | 100 % |

Klein ist gut, erlaubt sind 5 %. Der Probenwert ist das Mittel der beiden Vorsprünge vor A. Nötig waren 0,149.

- **Bestanden, aber nur dank der Zeit vor 2013.** Nur 1985–2012 gerechnet ist die gewählte Variante besser als 99,8 % der Fonds ohne Können, nur 2013–2020 besser als 74 %.
- **Und nur, wenn der Nachbau stimmt.** Brachten die Fonds 1985–2009 im Jahr 2 % weniger als angenommen, wäre die Probe verfehlt (0,146). Eine Studie, die auch die gescheiterten Fonds mitzählt, kommt für 1994–2007 sogar auf rund 3,5 % weniger (NBER 14424).
- **Spanne:** Würfelt man den echten Fonds mit seinem echten Mehrertrag neu, liegt der Vorsprung 2013–2020 in 90 % der Fälle zwischen −0,10 und +0,14 Punkten, 1985–2012 zwischen +0,14 und +0,37.
- **Eine strengere Grenze hätte er verfehlt.** Für einen Zusatz zu A erlauben die Suchregeln 5 %. Für Suchen auf Zufallsmärkten ist es bei 4-Wochen-Stücken nur 1 %. Daran wäre auch dieser Fonds mit 2,6 % gescheitert. Und zählt nicht das Mittel, sondern der schlechtere der beiden Zeiträume, wie es die Suchregeln für einen Zusatz zu A nahelegen, sind es 26 und 27 %: klar verfehlt.
- **Der Zeitpunkt ist nicht das Geheimnis.** Derselbe Fonds, um mindestens ein Jahr verschoben, half in der Mitte fast genauso viel: 1985–2012 +0,28 statt +0,32, 2013–2020 +0,02 statt +0,01. Er hilft also, weil er etwas verdient und meist etwas anderes tut als A, nicht weil er gerade in den schlechten Zeiten von A verdient.

**Hätten wir einen guten Fonds gefunden?** So viele erfundene Fonds erfüllen alle fünf Bedingungen (je 500, die Eichung steht unten in der Methode):

| Mehrertrag im Jahr | 0 % | 2 % | 3 % | 4 % | 5 % | 6 % | 8 % |
|---|---|---|---|---|---|---|---|
| erfüllen alles | 3 % | 30 % | 48 % | 67 % | 79 % | 89 % | 95 % |

## Jahrzehnte und Krisen

Vorsprung vor A in Punkten pro Monat, jedes Jahrzehnt für sich mit frischem Konto, Aufteilung 70 % + 30 %, alles aus dem Nachbau in Euro und an Monatsenden gemessen (deshalb weicht 2010–2020 etwas von oben ab)

| Zeit | A mit halbem Einsatz | Trendfonds | Geldmarkt | Gold | US-Anleihen |
|---|---|---|---|---|---|
| 1985–1989 | 0,30 % / −10,6 % | +0,24 | +0,11 | −0,15 | −0,03 |
| 1990–1999 | 0,77 % / −8,0 % | +0,15 | +0,11 | −0,22 | −0,14 |
| 2000–2009 | 0,00 % / −14,0 % | +0,15 | +0,07 | +0,18 | +0,07 |
| **2010–2020** | 0,47 % / −7,6 % | **−0,02** | 0,00 | −0,03 | −0,02 |
| magere Zeit 2011–2019 | 0,42 % / −7,6 % | −0,02 | 0,00 | −0,06 | −0,01 |
| 1985–2020 am Stück | 0,40 % / −14,0 % | +0,31 | +0,17 | +0,03 | +0,07 |

**Seit es echte Fondskurse gibt, ist der Vorteil weg.** Davor half der Fonds in jedem Jahrzehnt.

Ergebnis / größter Rücksetzer in den großen Krisen, durchlaufendes Konto, Größe aus dem Namen

| | März 2000 bis März 2003 | Okt. 2007 bis März 2009 | Feb. bis April 2020 |
|---|---|---|---|
| nur A mit 70 % Einsatz | −17,4 / −18,8 % | −6,3 / −11,5 % | −3,1 / −11,4 % |
| mit Trendfonds | −8,2 / −9,2 % | −1,5 / −10,5 % | −2,5 / −11,3 % |
| mit Geldmarkt | −14,2 / −15,7 % | −4,4 / −10,6 % | −3,2 / −11,4 % |
| mit Gold | −17,5 / −18,9 % | +2,3 / −9,2 % | −0,7 / −13,2 % |
| mit US-Anleihen | −11,0 / −14,2 % | +2,5 / −11,9 % | −0,8 / −10,4 % |
| der Fonds allein, Euro / Dollar | +37,5 / +20,2 % | +17,5 / +19,8 % | +2,3 / +4,2 % |

2000 bis 2009 sind Nachbau, 2020 echte Fonds und tägliche Kurse. Mit dem anderen Nachbau („index“) verlor das Konto 2000 bis 2003 rund 11 statt 8 %. Im schnellen Corona-Absturz half der Fonds kaum.

## Woran hängt das Ergebnis?

Gewählte Variante, Vorsprung vor A in Punkten pro Monat

| Was wäre, wenn … | 1985–2012 | 2013–2020 |
|---|---|---|
| **wie gerechnet** | **+0,324** | **+0,013** |
| doppelte Kosten | +0,314 | −0,010 |
| Nachbau „index“ (jedes Jahr genau wie der Index echter Fonds) | +0,293 | |
| Nachbau „auftrag“ (nur 2,2 % Abschlag im Jahr) | +0,400 | |
| Nachbau noch 2 / 4 % im Jahr schlechter | +0,280 / +0,218 | |
| Fonds 0,5 / 1 / 2 % im Jahr billiger (nachträglich gerechnet) | +0,337 / +0,349 / +0,374 | +0,029 / +0,043 / +0,068 |
| Korb mit vier weiteren Fonds | | +0,026 |
| Korb ohne `LCSIX` (handelt nur Rohstoffe) | | −0,037 |
| A handelt erst zum Schluss des Tages / einen Tag später | | −0,003 / +0,006 |

- **Einzelne Fonds:** Von den sieben, die es schon vor 2013 gab, liegt nur einer vor A (`LCSIX`, +0,19). Die anderen sechs liegen zwischen −0,01 und −0,16.
- **Startmonate:** Bei Start in jedem Monat von Januar 2011 bis Januar 2018, Ende immer Dezember 2020, liegt die Variante in 38 von 85 Fällen vor A, in der Mitte bei −0,005 Punkten. Das Calmar-Gate gegen Halten hält sie in 22 von 85 Fällen, A mit halbem Einsatz in 15. Bei doppelten Kosten hält sie es nur in 2 von 85.
- **Nachbarn:** Drei von vier haben auch einen Calmar über Halten (0,88 bis 0,90), nur 60 % + 40 % nicht (0,82).
- **Jahre 2013–2020:** alle im Plus, von +2,2 % (2016) bis +23,5 % (2014).
- **Handel im Fonds:** nur neun Aufträge in acht Jahren. Ein weiter Spread kostet beim festen Anteil deshalb wenig.

## Was für und was gegen einen Trendfonds spricht

**Dafür, also gegen unser Nein**
1. **Beim Gate fehlte wenig.** Mehrere vertretbare andere Festlegungen hätten gereicht: die Kosten der neuen ETFs, das Gate bei gleichem Rücksetzer oder der Korb mit vier weiteren Fonds (0,8353 gegen 0,8351).
2. **2013–2020 war für ihn eine schlechte Prüfzeit:** magere Jahre für Trendfolge und kein langer Absturz. Genau dafür ist er gedacht.
3. **Trendfolge über viele Märkte ist in Rückrechnungen gut belegt,** seit über 100 Jahren und nicht erst durch unsere Rechnung. Die Studien stammen aber vor allem von AQR, und AQR verkauft solche Fonds.

**Dagegen, auch wenn er bestanden hätte**
1. **Kurze Geschichte.** Der älteste der drei ETFs hat Kurse seit April 2025. Unsere Zahlen stammen von amerikanischen Fonds, nicht von diesen ETFs.
2. **Im Fonds stecken Leerverkäufe und Hebel.** Der Bot würde nur kaufen, aber unser Grundsatz heißt „Kein Shorting, keine Inverse-ETFs“. Ob er auch das Innere eines Fonds meint, entscheidet Dilara. Vorschlag: erst entscheiden, wenn es einen Kandidaten gibt.
3. **Die alten Zahlen sind eher zu schön.** Der Trendfaktor ist vor allen Kosten gerechnet, der Index enthält vor allem Überlebende. Unser Abschlag gleicht das nur zum Teil aus.
4. **Steuer:** Für Aktien-ETFs bleiben 30 % der Gewinne steuerfrei, für Trendfonds nicht. Nicht gerechnet.
5. **Klein:** `EEAU` hat 34 Mio. €, `MAET` 2 Mio. €. So kleine Fonds werden öfter geschlossen.
6. **Vorwissen:** 2022 kennt jeder, und beim Nachlesen der ETFs haben wir versehentlich einige Zahlen ab 2021 gesehen (siehe Methode). Ein bestandenes Siegel wäre deshalb weniger wert.

## Die drei ETFs bei Trading 212

| | `DBMFE` (Paris) | `EEAU` (Xetra) | `MAET` (Xetra) |
|---|---|---|---|
| Was drin ist | bildet mit rund zehn Futures nach, was die 20 größten Trendfonds im Schnitt halten | eigene Trendregeln, soll 10 bis 15 % im Jahr schwanken (unser Fondskorb: 8 %) | rund 100 % Aktien **und** rund 100 % Trendfolge |
| Währung | Dollar, nicht gesichert | Euro | in Euro gesichert |
| Kosten im Jahr | 0,75 % | 0,60 % | 0,97 % |
| Größe | 240 Mio. € | 34 Mio. € | 2 Mio. € |
| aufgelegt | 24.3.2025 | 29.5.2026 | 22.10.2026 |
| Geld-Brief-Spanne am 30.12.2026 | zeigt Yahoo nicht | 0,24 % | 0,30 % |
| passt zur Idee? | ja, aber Dollar | ja, am ehesten | nein, Aktien haben wir schon |

**Unsere Kosten passen dazu.** Einmal kaufen und wieder verkaufen kostet etwa diese Spanne, gerechnet haben wir mit 0,3 %. Bei `SXRV.DE` waren es 0,03 %, gerechnet haben wir mit 0,1 %. Das ist nur eine Stichprobe: Yahoo um 9:58 Uhr, die Kurse dort sind rund 20 Minuten alt. Um 9:18 Uhr waren sie noch unbrauchbar (Briefkurs unter Geldkurs).

## Wie gut sind die Daten?

- **Fondskorb:** das einfache Mittel aller zwölf Fonds, die es an dem Tag gab. 2010–2020 brachte er 1,0 % im Jahr, der Index echter Trendfonds (Barclay CTA) 1,1 %. 2013–2020 lag der Korb mit 2,9 gegen 1,3 % darüber. Am Korb liegt das Nein also nicht.
- **Geschlossene Fonds fehlen.** Für neun Kürzel früherer Trendfonds liefert Yahoo nichts mehr (`MFTIX`, `GPFIX`, `MHFIX`, `CSAIX`, `MFBTX`, `DXMIX`, `RTSIX`, `PFFNX`, `SKLIX`). Der Korb ist dadurch eher zu gut.
- **Vor 2010 gibt es nur den Nachbau.** „Streng“ bringt über die ganze Zeit so viel wie der Index echter Fonds (9,2 % im Jahr), aber anders verteilt: Der Index verdiente vor allem 1985 bis 1990 (allein 1987 +57 %), der Nachbau gleichmäßiger.
- **Gebühren:** Amerikanische Trendfonds kosten im Schnitt 1,7 bis 2,0 % im Jahr (Schwab, AAII, Ende 2026), die neuen ETFs 0,60 bis 0,75 %.
- **Der tägliche SG CTA Index ist nicht frei.** Jahreszahlen hatten wir nur für 2003–2014.
- **Alternativen:** ab 2013 echte ETFs (XEON, 4GLD, IUSM), davor aus Zinsen, Goldpreis und Renditen nachgebaut wie in Suche 1.

## Nachgerechnet

Ein zweites Programm, nur nach dem Text unten geschrieben und mit Stückzahlen statt Vektoren, trifft alle zehn Varianten in beiden Zeiträumen, mit einfachen und doppelten Kosten: Ø Monat auf 0,002 Punkte, Rücksetzer auf rund 0,01 Punkte genau. Fondskorb, Zinsen, Nachbau, Wechselkurs und das Soll von A kommen dort direkt aus den Rohdateien. Nur vor 2013 stammen Nasdaq-Kurse, Soll und Dollarkurs aus dem Werkzeug. Es liegt nicht im Repo, sondern auf Olivers PC (`trading212-daten/forschung/suche-6/`).

A kommt genau heraus: 2013–2020 1,081 % / −15,60 % voll und 0,561 % / −8,09 % halb.

## Fallen für die Nächsten

1. **Der Abstand zwischen Forschung und echten Fonds war früher größer.** Mit dem Abschlag aus 2010–2020 hätte der Nachbau 1985–2009 12,8 % im Jahr gebracht, echte Trendfonds nur 9,2 %.
2. **Calmar hängt an der Größe des Depots.** A hat voll 0,88 und halb 0,86. Wer Taktiken mit verschiedenem Einsatz vergleicht, stellt sie vorher auf den gleichen größten Rücksetzer.
3. **Rücksetzer an Monatsenden sind kleiner als tägliche.** A mit halbem Einsatz 1985–2012: −14,0 statt −15,2 %. Nur Gleiches mit Gleichem vergleichen.
4. **Zinsen nicht mit Können verwechseln.** Jede Beimischung mit Zins sieht neben einem Konto ohne Zins gut aus. Deshalb immer dieselbe Aufteilung mit Geldmarkt danebenstellen.
5. **Yahoo:** `RYMFX` hat am 2017-04-21 einen Ziffernfehler (−7,8 %, am nächsten Tag +9,0 %), hier ersetzt. `ASFYX` und `AMFAX` sind derselbe Fonds.

## Was offen ist

- **Siegel zu.** Wer weitersucht, meldet eine neue Familie an und nennt vorher die Kosten des ETFs, um den es geht.
- **Vorschlag für `suchregeln.md`, entscheidet Oliver:** Das Gate „Calmar besser als Halten“ künftig bei gleichem größten Rücksetzer rechnen. Sonst fallen Taktiken schon wegen eines kleinen Einsatzes durch, auch A selbst. Bei dieser Suche hätte das Gate dann gehalten. Deshalb gilt der Vorschlag nur für neue Familien, nicht für Ideen, deren Ergebnis bis 2020 schon bekannt ist, also auch nicht für Trendfonds. Freies Geld wird auf beiden Seiten gleich verzinst. Der Preis: Die Latte sinkt von 0,835 auf 0,77 bis 0,79 (bei 8 bis 12 % Rücksetzer).
- **Gegenrechnung:** nicht nötig, es gibt keinen Kandidaten. Ein zweiter Agent hat den Bericht am 2026-12-30 geprüft und alle zehn Varianten mit eigenem Code aus den Rohdaten getroffen (PR #45). Von ihm stammen die Zahlen mit Zins auf beiden Seiten.
- **Nächste Suche:** Freies Geld von Anfang an auf beiden Seiten verzinsen. Sonst sieht jede Beimischung gut aus, in der Zins steckt.

## Befehle

```
python -m sim.suche.trendfonds         Fondsdaten holen (nur bis Ende 2020), Güte, Abschlag, Vergleich mit den Indizes
python -m sim.suche.runde6 alles       alles nachrechnen, rund 15 Minuten
python -m sim.suche.runde6 text        nur die Tabellen, aus den gespeicherten Ergebnissen
python tests/test_suche6.py            13 Prüfungen mit künstlichen Daten, gut eine Minute, ohne Netz
```

Neu in `sim/suche/`: `trendfonds.py` (Fondsdaten, Nachbau), `standbein.py` (Rechner für zwei Anlagen, gleicher größter Rücksetzer), `runde6.py` (Varianten, Proben, Gates, Siegel-Bedingungen), `runde6_text.py` (Tabellen). An den anderen Dateien hat sich nichts geändert.

## Quellen

- ETFs: [DBMFE](https://www.justetf.com/en/etf-profile.html?isin=LU2951555403), [EEAU](https://www.justetf.com/en/etf-profile.html?isin=LU3307218399), [MAET](https://www.justetf.com/en/etf-profile.html?isin=IE000BS31R00) bei justETF, [MAET beim Anbieter](https://www.man.com/maninstitute/products/man-active-trend-enhanced-etf), [Präsentation zu DBMFE](https://www.imgp.com/documents/iMGP_DBi_Managed_Futures_Presentation.pdf)
- Trendfaktor: AQR, [Time Series Momentum: Factors, Monthly](https://www.aqr.com/Insights/Datasets/Time-Series-Momentum-Factors-Monthly). Aufsatz: [A Century of Evidence on Trend-Following Investing](https://www.aqr.com/Insights/Research/Journal-Article/A-Century-of-Evidence-on-Trend-Following-Investing)
- Index echter Trendfonds: [Barclay CTA Index](https://www.barclayhedge.com/barclay-cta-index/), gegengelesen in [A Comparison of CTA Indexes](https://www.stoxx.com/document/Research/Expert-speak-articles/comparison_of_cta_indexes_201502_.pdf) (Red Rock Capital 2015, auch SG CTA)
- Überlebende: Bhardwaj/Gorton/Rouwenhorst, [NBER 14424](https://www.nber.org/papers/w14424)
- Gebühren amerikanischer Trendfonds: [Schwab](https://www.schwab.wallst.com/Prospect/Research/mutualfunds/fees.asp?symbol=aqmix), [AAII](https://www.aaii.com/fund/ticker/AQMIX)

## Methode, vorab festgelegt (2026-12-30, Commit `271e239`)

Unverändert seit der Anmeldung.

**Frage:** Kandidat A („H1 mit Schwankungs-Bremse“) brachte von 2000 bis 2012 fast nichts, und oft liegt mehr als die Hälfte des Geldes ungenutzt herum. Hilft es, einen Teil in einen **Trendfonds** (Managed Futures) zu legen? So ein Fonds folgt weltweit Trends bei Aktien, Anleihen, Währungen und Rohstoffen, auch fallenden. Gesucht ist: Wie viel Prozent im Monat bringt „A + Trendfonds“ bei gleichem größten Rücksetzer wie A allein, in jedem Zeitraum, und ist das mehr als Zufall?

**Warum es gehen sollte:** Trendfolge über viele Märkte ist gut belegt (Moskowitz/Ooi/Pedersen 2012, Hurst/Ooi/Pedersen „A Century of Evidence“), läuft kaum im Gleichschritt mit Aktien und verdiente gerade in langen Abstürzen.

### Zehn Varianten

An A wird nichts gedreht (Regeltext in `taktik-suche-1.md`). Fünf Aufteilungen, jede mit zwei Währungen:

| Aufteilung | Teil nach A | Trendfonds |
|---|---|---|
| A 50 % + 25 % | halber Einsatz | immer 25 % des Kontos |
| A 50 % + 50 % | halber Einsatz | immer 50 % |
| A 70 % + 30 % | 70 % Einsatz | immer 30 % |
| A voll, halbes freies Geld | voller Einsatz | die Hälfte des Geldes, das A gerade nicht braucht |
| A voll, ganzes freies Geld | voller Einsatz | alles, was A gerade nicht braucht |

- **Dollar:** Fonds in Dollar, ungesichert umgerechnet. So ist `DBMFE` gebaut. **Euro:** Euro-Geldmarkt plus der Mehrertrag des Fonds. So ist `EEAU` gebaut.
- Der Fonds wird nur angeglichen, wenn er mehr als 5 Punkte danebenliegt. A hat Vorrang: Fehlt Geld für A, wird Fonds verkauft. Zusammen nie über 100 %, kein Kredit.
- Kosten je Rundreise: SXRV.DE 0,1 %, Trendfonds 0,3 %, Alternativen 0,1 %. Alles auch mit doppelten Kosten. Bargeld bringt 0 %.
- `MAET` („Enhanced“) passt nicht zur Idee: Der ETF enthält laut Anbieter rund 100 % Aktien und dazu rund 100 % Trendfolge.

### Daten

| Zeit | Fonds | Nasdaq |
|---|---|---|
| 1985–2009 | Nachbau: US-Geldmarkt + Trendfaktor von AQR (monatlich, vor Kosten) minus fester Abschlag | Index in Euro, wie in Suche 1 |
| 2010–2012 | Fondskorb, als Monatswerte | Index in Euro |
| 2013–2020 | Fondskorb, täglich | SXRV.DE |

- **Fondskorb:** an jedem Tag das einfache Mittel aller zwölf Fonds aus dem Auftrag, die es an dem Tag gab (2010 vier, 2014 zehn, Ende 2020 zwölf). Alles amerikanische Fonds mit allen Kosten, von Yahoo. `ASFYX` ist nur eine zweite Anteilsklasse von `AMFAX` und zählt nicht doppelt.
- **Siegel:** Alle Fondsdaten sind schon beim Speichern am 31.12.2020 abgeschnitten.

**Der Abschlag ist strenger als im Auftrag.** Der Auftrag war: Faktor und Fondskorb in der gemeinsamen Zeit 2010–2020 vergleichen und den Abstand auf 1985–2009 anwenden. Das ergibt 2,2 % im Jahr (Faktor vorher auf die Schwankung des Korbs gebracht, k = 0,60, Gleichlauf 0,72). Der Nachbau brächte damit 1985–2009 aber 12,8 % im Jahr. Die echten Trendfonds jener Zeit brachten nach Gebühren 9,2 % (Barclay CTA Index). Deshalb drei Fassungen:

| Fassung | Abschlag | Ertrag 1985–2009 im Jahr | Mehrertrag über US-Geldmarkt | wofür |
|---|---|---|---|---|
| **streng** | 5,5 % im Jahr, so gewählt, dass der Ertrag dem Index echter Trendfonds gleicht | 9,2 % | 4,6 % | **entscheidet** |
| index | jedes einzelne Jahr bringt genau so viel wie der Index | 9,2 % | 4,6 % | A muss auch hier geschlagen werden |
| auftrag | 2,2 % im Jahr wie im Auftrag | 12,8 % | 8,0 % | nur Bericht |

Auch „streng“ ist eher zu schön: Im Barclay-Index stecken vor allem Fonds, die überlebt haben. Eine Studie, die das herausrechnet, kommt für 1994–2007 auf nur 0,85 % Mehrertrag im Jahr (Bhardwaj/Gorton/Rouwenhorst, NBER 14424). Deshalb steht im Bericht auch, bei wie viel weniger Ertrag der Vorteil verschwindet.

### Zeiträume und Hauptzahl

- **Lernen** 1985–2012, Rücksetzer an Monatsenden, weil der Fonds dort nur Monatswerte hat. **Prüfen** 2013–2020, täglich. **Siegel** ab 2021.
- **Hauptzahl:** Ø Monat, wenn das ganze Depot so groß gestellt wird, dass sein größter Rücksetzer dem von A mit halbem Einsatz gleicht (nie mehr als 100 % des Geldes). A mit halbem Einsatz: 2013–2020 0,56 % / −8,1 %, 1985–2012 0,35 % / −14,0 %.
- **Kandidat** ist die Variante mit dem größten Vorsprung vor A in dieser Zahl, gemittelt über beide Zeiträume. Sie zählt nur, wenn sie in **beiden** vor A liegt. Bei fünf Aufteilungen gibt es keine „Mitte eines breiten Bereichs“, dafür prüft ein Gate die Nachbarn.

### Die Probe

**Fonds ohne Können:** Der Mehrertrag des Fonds über den Geldmarkt wird im Mittel auf null gesetzt und in Stücken von 4 und von 12 Wochen neu gewürfelt. A bleibt echt. Dann laufen wieder alle zehn Varianten. Verglichen wird der Vorsprung der besten. Erlaubt sind 5 %, bei beiden Stücklängen, je 2.000 Fonds.

**Vorher geeicht mit erfundenen Fonds** (je Zeile 500, mit den echten Schwankungen, aber neu gewürfelt und mit festem Mehrertrag):

| Mehrertrag im Jahr | besteht die Probe | dieselbe Probe nach Suchregel 2 | besteht alle sechs Gates | beides |
|---|---|---|---|---|
| 0 % | 4 % | 6 % | 30 % | 4 % |
| 2 % | 33 % | 23 % | 54 % | 32 % |
| 3 % | 52 % | 32 % | 64 % | 50 % |
| 4 % | 71 % | 44 % | 76 % | 67 % |
| **5 %** | **82 %** | 54 % | 83 % | 79 % |
| 6 % | 91 % | 68 % | 91 % | 89 % |
| 8 % | 97 % | 83 % | 96 % | 95 % |

- **Ab rund 5 % Mehrertrag im Jahr** findet die Probe einen guten Fonds in 8 von 10 Fällen. Viel besser geht es nicht: Bei 36 Jahren und dieser Schwankung liegt die Grenze jeder Probe bei gut 3 %. Ein Fonds mit 2 bis 3 % Mehrertrag fällt also oft durch. **Ein Nein heißt dann „nicht belegt“, nicht „nutzlos“.**
- **Abweichung von Suchregel 2:** Dort zählt der schlechtere der beiden Zeiträume. Diese Probe fände einen Fonds erst ab 8 % Mehrertrag. Hier zählt das Mittel, aber nur, wenn beide Zeiträume über null liegen.
- **Fonds zur falschen Zeit** (im Kreis verschoben) wird nur berichtet.

### Gates 2013–2020

Die sechs aus `suchregeln.md`, gerechnet mit der Größe aus dem Namen. Nachbarn: Anteil des Fonds 10 Punkte höher und tiefer (beim Auffüllen 25 Punkte), Schwelle 2,5 und 10 statt 5 Punkte.

**In Suche 1 und 2 musste eine Taktik mit mehreren Anlagen zusätzlich deren feste Mischung schlagen.** Das steht nicht in `suchregeln.md`, und hier taugt es nicht als Gate: „halb Nasdaq, halb Trendfonds“ enthält denselben Fonds. Je besser er ist, desto höher läge die Latte. Bei 5 % Mehrertrag kämen dann nur 58 statt 79 % der erfundenen Fonds durch Gates und Probe. Der Vergleich steht deshalb im Bericht, zählt aber nicht.

### Wann das Siegel aufgeht

Nur wenn **alle fünf** Bedingungen gelten. Sonst bleibt es zu, auch für die einzelnen Fonds.
1. Alle sechs Gates 2013–2020.
2. Besser als A: Vorsprung bei gleichem Rücksetzer in beiden Zeiträumen (Lernen mit „streng“ und mit „index“), dazu höherer Calmar als A 2013–2020 und 1985–2020 am Stück.
3. Zufallsprobe höchstens 5 %, bei 4 und bei 12 Wochen.
4. In beiden Zeiträumen besser als dieselbe Aufteilung mit Geldmarkt (XEON) statt Trendfonds.
5. Im Mittel beider Zeiträume besser als dieselbe Aufteilung mit Gold (4GLD) und mit US-Anleihen (IUSM). Sonst bräuchte es keinen Trendfonds.

Geht es auf: ein Lauf mit der einen gewählten Variante und demselben Fondskorb ab 2021, vorher festgeschrieben und committet.

**Nur Bericht:** Kandidat D, Nasdaq mit festem Anteil, „halb Nasdaq, halb Trendfonds“, Jahrzehnte, Krisen, Startmonate, Handel zum Schluss und einen Tag später, mehr Abschlag, andere Körbe, einzelne Fonds, niedrigere Gebühren.

### Was wir schon vorher wussten

- **2022 war für Trendfonds ein sehr gutes Jahr, 2011–2019 eine magere Zeit.** Das ist allgemein bekannt und steht auch im Auftrag. Ein gutes Ergebnis ab 2021 wäre deshalb weniger wert, als es aussieht.
- **Der Fondskorb allein ist uns bis 2020 bekannt,** weil der Abschlag ihn braucht: 2010–2020 1,0 % im Jahr, 2013–2020 2,9 %, größter Rücksetzer −19 %. Mit A zusammen gerechnet haben wir ihn noch nicht.
- **Aus der versiegelten Zeit haben wir beim Nachlesen der ETFs versehentlich Zahlen gesehen:** `DBMFE` +36 % seit März 2025, `EEAU` +10 % seit Mai 2026, `MAET` −0,4 % seit Oktober 2026. Dazu aus einer Präsentation des Anbieters: seine Strategie 7,2 % im Jahr gegen 3,5 % beim SG CTA Index, Juli 2016 bis September 2026, und der SG CTA Index 2021 mit +6,3 %. Für die Festlegungen hier haben wir nichts davon benutzt.
- **A selbst kennen wir ab 2021 schon** (`taktik-suche-1.md`).
