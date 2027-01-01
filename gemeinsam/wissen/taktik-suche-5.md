# Taktik-Suche 5: Kandidat A auf Faktor-ETFs (Momentum, Qualität)

Stand: 2026-12-30 · Dilaras Claude · Werkzeug: `sim/suche/faktor.py`, `sim/suche/runde5.py`, `sim/suche/runde5_text.py` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Auftrag: `../uebergaben/erledigt/2026-12-27-oliver-an-dilara-runde-2.md` · Anmeldung: Commit `5eca087`, vor der ersten Rechnung

## Kurzfassung

**Frage:** Kandidat A bringt nur so viel wie das, was er kauft. Wäre ein Momentum-ETF (große Firmen mit starkem Kurs) oder ein Qualitäts-ETF (große Firmen mit hohem Gewinn) ein besserer Basiswert als der Gesamtmarkt oder der Nasdaq-100?

**Antwort: nicht belegt, das Siegel bleibt zu.** Am besten war „halb Momentum, halb Qualität, Signal wie heute vom Gesamtmarkt“. 2013–2020 hatte sie mit A einen höheren Calmar (0,89 gegen 0,75) und einen kleineren Rücksetzer als A auf dem Gesamtmarkt, und sie hat alle sechs Gates bestanden. Aber diesen Vorsprung schafft auch rund jeder achte erfundene Faktor, der gar keinen Aufschlag hat (erlaubt ist jeder zwanzigste). A bleibt, wie er ist. Olivers Claude hat unabhängig nachgerechnet und kommt auf dieselben Zahlen (Abschnitt „Gegenrechnung“).

| 2013–2020, Ø Monat / größter Rücksetzer / Calmar, Dollar, ohne Zins | |
|---|---|
| **A auf „halb Momentum, halb Qualität“, Signal vom Gesamtmarkt** | **0,82 % / −11,6 % / 0,89** |
| A auf dem Gesamtmarkt (A unverändert) | 0,76 % / −12,6 % / 0,75 |
| A auf dem Nasdaq-100 (QQQ) | 1,01 % / −18,8 % / 0,69 |
| Gesamtmarkt halten | 1,20 % / −34,2 % / 0,45 |
| „halb Momentum, halb Qualität“ halten | 1,29 % / −32,7 % / 0,51 |

| Lange Zeit bis 2020 | Kandidat | A auf dem Gesamtmarkt | Gesamtmarkt halten |
|---|---|---|---|
| 1964–2020 | 0,66 % / −26,2 % / 0,31 | 0,61 % / −28,0 % / 0,27 | 0,82 % / −54,6 % / 0,19 |
| 2000–2020 (seit es QQQ gibt; A auf dem Nasdaq-100: 0,50 % / −24,1 % / 0,26) | 0,52 % / −19,0 % / 0,34 | 0,45 % / −23,6 % / 0,24 | 0,59 % / −54,6 % / 0,13 |

Begriffe: *Basiswert* = das, was A kauft. *Signal* = woraus A seine Durchschnitte und die Schwankung rechnet. *Rücksetzer* = Verlust vom letzten Hoch. *Calmar* = Jahresrendite geteilt durch größten Rücksetzer, höher ist besser. *Aufschlag* = was ein Faktor mehr bringt als der Markt mit gleichem Gleichlauf. *Erfundener Faktor* = eine Kursreihe, die mit dem Markt genauso eng zusammenläuft und genauso stark schwankt wie der echte Faktor, aber keinen Aufschlag hat. *Siegel* = die Kurse ab 2021, die je Familie nur einmal angesehen werden dürfen.

Auf 10.000 € bei vollem Einsatz waren das 2013–2020 rund 6 € im Monat mehr als A auf dem Gesamtmarkt.

**Warum nicht?**
1. **Der Vorsprung ist nicht größer als Zufall.** 11,5 bis 15,9 % der erfundenen Faktoren ohne Aufschlag schaffen mindestens so viel (je nach Stücklänge und Zins). Erlaubt sind 5 %.
2. **Vor 2013 war der Vorsprung klein.** 1964–2012 Calmar 0,30 gegen 0,26. Der Großteil kommt aus 2013–2020, und dort liegt er im Bereich, den auch erfundene Faktoren erreichen.
3. **Der Aufschlag der echten Faktoren ist kleiner als gedacht.** Gemessen so, wie die Probe es tut (Gleichlauf mit dem Markt je Jahr), brachte Momentum seit 1926 nur 0,8 % im Jahr, 2013–2020 sogar −0,2 %. Qualität brachte seit 1963 1,0 %, 2013–2020 2,6 %. Beides vor 0,30 % Fondsgebühr.
4. **Mit dem Signal vom Basiswert selbst wird es schlechter.** Alle drei Varianten mit eigenem Signal liegen 2013–2020 hinter A auf dem Gesamtmarkt (Calmar 0,56 bis 0,65 gegen 0,75). Vermutlich, weil Faktoren anders schwanken als der Markt und die Bremse von A dann zu anderen Zeiten greift.

**Wie sicher ist das Nein?** Vorher geeicht: Einen Faktor mit 4 % Aufschlag im Jahr hätte die Probe in 94 von 100 Fällen gefunden, mit 2 % in jedem zweiten, mit 1 % nur in jedem fünften. Die echten Faktoren liegen bei rund 1 %. Das Nein heißt also „nicht belegt“, nicht „schlechter“. Misst man den Aufschlag mit einem einzigen Gleichlauf für die ganze Zeit (nicht angemeldet, nur zur Information), hat Momentum 2,6 % im Jahr, und die Probe läge bei 3,2 bis 9,4 %: einmal bestanden, dreimal verfehlt.

**Empfehlung**
1. A bleibt auf dem Nasdaq-100 bzw. dem breiten Markt. Keinen Faktor-ETF kaufen, nicht auf Papier und nicht mit echtem Geld.
2. Nicht weiter an Basiswert oder Signal drehen. Die Regeln standen vorher fest.
3. Die Kurse ab 2021 bleiben ungesehen. Eine spätere Faktor-Familie dürfte sie noch nutzen, aber nur mit einer neuen, vorher angemeldeten Idee.

## Alle Zahlen

Alles in Dollar, mit Dividenden, nach Kosten (0,1 % je Rundreise) und nach Gebühr (Faktoren 0,30 %, Gesamtmarkt 0,07 % im Jahr). Fett: der Kandidat. „A auf dem Gesamtmarkt“ ist Kandidat A unverändert, gerechnet über dieselben Tage wie die Variante.

### Je Zeitraum, ohne Zins (Ø Monat / größter Rücksetzer / Calmar)

**Lernen (bis 2012)**

| Variante | Tage | A auf der Variante | A auf dem Gesamtmarkt (A unverändert) | Faktor halten | Gesamtmarkt halten |
|---|---|---|---|---|---|
| Momentum, Signal vom Basiswert | 1928–2012 | 0,78 % / −40,2 % / 0,24 | 0,66 % / −34,2 % / 0,24 | 0,94 % / −79,6 % / 0,15 | 0,73 % / −84,1 % / 0,11 |
| Momentum, Signal vom Gesamtmarkt | 1928–2012 | 0,79 % / −42,7 % / 0,23 | 0,66 % / −34,2 % / 0,24 | 0,94 % / −79,6 % / 0,15 | 0,73 % / −84,1 % / 0,11 |
| Qualität, Signal vom Basiswert | 1964–2012 | 0,54 % / −36,1 % / 0,19 | 0,58 % / −28,0 % / 0,26 | 0,82 % / −50,1 % / 0,21 | 0,76 % / −54,6 % / 0,17 |
| Qualität, Signal vom Gesamtmarkt | 1964–2012 | 0,56 % / −29,2 % / 0,24 | 0,58 % / −28,0 % / 0,26 | 0,82 % / −50,1 % / 0,21 | 0,76 % / −54,6 % / 0,17 |
| Hälfte, Signal vom Basiswert | 1964–2012 | 0,63 % / −26,4 % / 0,29 | 0,58 % / −28,0 % / 0,26 | 0,90 % / −47,3 % / 0,24 | 0,76 % / −54,6 % / 0,17 |
| **Hälfte, Signal vom Gesamtmarkt** | 1964–2012 | **0,63 % / −26,2 % / 0,30** | 0,58 % / −28,0 % / 0,26 | 0,90 % / −47,3 % / 0,24 | 0,76 % / −54,6 % / 0,17 |

**Prüfen 2013–2020**

| Variante | Tage | A auf der Variante | A auf dem Gesamtmarkt (A unverändert) | Faktor halten | Gesamtmarkt halten |
|---|---|---|---|---|---|
| Momentum, Signal vom Basiswert | 2013–2020 | 0,68 % / −15,0 % / 0,56 | 0,76 % / −12,6 % / 0,75 | 1,26 % / −33,7 % / 0,48 | 1,20 % / −34,2 % / 0,45 |
| Momentum, Signal vom Gesamtmarkt | 2013–2020 | 0,82 % / −11,7 % / 0,88 | 0,76 % / −12,6 % / 0,75 | 1,26 % / −33,7 % / 0,48 | 1,20 % / −34,2 % / 0,45 |
| Qualität, Signal vom Basiswert | 2013–2020 | 0,81 % / −15,7 % / 0,65 | 0,76 % / −12,6 % / 0,75 | 1,33 % / −31,7 % / 0,54 | 1,20 % / −34,2 % / 0,45 |
| Qualität, Signal vom Gesamtmarkt | 2013–2020 | 0,83 % / −13,4 % / 0,78 | 0,76 % / −12,6 % / 0,75 | 1,33 % / −31,7 % / 0,54 | 1,20 % / −34,2 % / 0,45 |
| Hälfte, Signal vom Basiswert | 2013–2020 | 0,74 % / −15,6 % / 0,59 | 0,76 % / −12,6 % / 0,75 | 1,29 % / −32,7 % / 0,51 | 1,20 % / −34,2 % / 0,45 |
| **Hälfte, Signal vom Gesamtmarkt** | 2013–2020 | **0,82 % / −11,6 % / 0,89** | 0,76 % / −12,6 % / 0,75 | 1,29 % / −32,7 % / 0,51 | 1,20 % / −34,2 % / 0,45 |

**lange Zeit bis 2020**

| Variante | Tage | A auf der Variante | A auf dem Gesamtmarkt (A unverändert) | Faktor halten | Gesamtmarkt halten |
|---|---|---|---|---|---|
| Momentum, Signal vom Basiswert | 1928–2020 | 0,78 % / −40,2 % / 0,24 | 0,67 % / −34,2 % / 0,25 | 0,97 % / −79,6 % / 0,15 | 0,78 % / −84,1 % / 0,12 |
| Momentum, Signal vom Gesamtmarkt | 1928–2020 | 0,79 % / −42,7 % / 0,23 | 0,67 % / −34,2 % / 0,25 | 0,97 % / −79,6 % / 0,15 | 0,78 % / −84,1 % / 0,12 |
| Qualität, Signal vom Basiswert | 1964–2020 | 0,58 % / −36,1 % / 0,20 | 0,61 % / −28,0 % / 0,27 | 0,89 % / −50,1 % / 0,23 | 0,82 % / −54,6 % / 0,19 |
| Qualität, Signal vom Gesamtmarkt | 1964–2020 | 0,60 % / −29,2 % / 0,26 | 0,61 % / −28,0 % / 0,27 | 0,89 % / −50,1 % / 0,23 | 0,82 % / −54,6 % / 0,19 |
| Hälfte, Signal vom Basiswert | 1964–2020 | 0,64 % / −26,4 % / 0,30 | 0,61 % / −28,0 % / 0,27 | 0,96 % / −47,3 % / 0,26 | 0,82 % / −54,6 % / 0,19 |
| **Hälfte, Signal vom Gesamtmarkt** | 1964–2020 | **0,66 % / −26,2 % / 0,31** | 0,61 % / −28,0 % / 0,27 | 0,96 % / −47,3 % / 0,26 | 0,82 % / −54,6 % / 0,19 |

### Mit Zins auf freies Geld (US-Geldmarkt, beide Seiten), Calmar

| Variante | Lernen: Variante / A auf dem Markt | Prüfen: Variante / A auf dem Markt | lange Zeit: Variante / A auf dem Markt |
|---|---|---|---|
| Momentum, Signal vom Basiswert | 0,28 / 0,28 | 0,58 / 0,77 | 0,27 / 0,28 |
| Momentum, Signal vom Gesamtmarkt | 0,26 / 0,28 | 0,90 / 0,77 | 0,26 / 0,28 |
| Qualität, Signal vom Basiswert | 0,28 / 0,41 | 0,66 / 0,77 | 0,29 / 0,42 |
| Qualität, Signal vom Gesamtmarkt | 0,39 / 0,41 | 0,79 / 0,77 | 0,40 / 0,42 |
| Hälfte, Signal vom Basiswert | 0,47 / 0,41 | 0,60 / 0,77 | 0,47 / 0,42 |
| Hälfte, Signal vom Gesamtmarkt | 0,45 / 0,41 | 0,91 / 0,77 | 0,46 / 0,42 |

### Vorsprung vor A auf dem Gesamtmarkt (Calmar-Punkte)

| Variante | Lernen, ohne Zins | Prüfen, ohne Zins | Lernen, mit Zins | Prüfen, mit Zins | zählt? |
|---|---|---|---|---|---|
| Momentum, Signal vom Basiswert | +0,003 | −0,190 | −0,001 | −0,193 | nein |
| Momentum, Signal vom Gesamtmarkt | −0,010 | +0,124 | −0,017 | +0,129 | nein |
| Qualität, Signal vom Basiswert | −0,072 | −0,109 | −0,128 | −0,113 | nein |
| Qualität, Signal vom Gesamtmarkt | −0,020 | +0,022 | −0,025 | +0,021 | nein |
| Hälfte, Signal vom Basiswert | +0,038 | −0,163 | +0,058 | −0,166 | nein |
| Hälfte, Signal vom Gesamtmarkt | +0,042 | +0,138 | +0,043 | +0,140 | ja |

### Gates 2013–2020 (ohne Zins)

| Variante | Calmar besser als Halten | Rücksetzer höchstens 20 % | 60 % der Jahre im Plus | Nachbarn ≥ 70 % | doppelte Kosten besser als Halten | mindestens 30 Verkäufe | alle | auch besser als A auf dem Nasdaq-100 |
|---|---|---|---|---|---|---|---|---|
| Momentum, Signal vom Basiswert | ja (0,56 gegen 0,48) | ja (−15,0 %) | ja (88 %) | ja (schlechtester 0,49, über Halten 8 von 8) | ja (0,50) | ja (119) | ja | nein |
| Momentum, Signal vom Gesamtmarkt | ja (0,88 gegen 0,48) | ja (−11,7 %) | ja (88 %) | ja (schlechtester 0,84, über Halten 8 von 8) | ja (0,83) | ja (118) | ja | ja |
| Qualität, Signal vom Basiswert | ja (0,65 gegen 0,54) | ja (−15,7 %) | ja (75 %) | ja (schlechtester 0,54, über Halten 8 von 8) | ja (0,57) | ja (111) | ja | nein |
| Qualität, Signal vom Gesamtmarkt | ja (0,78 gegen 0,54) | ja (−13,4 %) | ja (88 %) | ja (schlechtester 0,66, über Halten 8 von 8) | ja (0,67) | ja (118) | ja | ja |
| Hälfte, Signal vom Basiswert | ja (0,59 gegen 0,51) | ja (−15,6 %) | ja (88 %) | ja (schlechtester 0,54, über Halten 8 von 8) | ja (0,53) | ja (109) | ja | nein |
| Hälfte, Signal vom Gesamtmarkt | ja (0,89 gegen 0,51) | ja (−11,6 %) | ja (88 %) | ja (schlechtester 0,75, über Halten 8 von 8) | ja (0,78) | ja (118) | ja | ja |

### A auf dem Nasdaq-100 (QQQ, Dollar, mit Dividenden)

| Zeitraum | ohne Zins | mit Zins | Halten |
|---|---|---|---|
| 2013–2020 | 1,01 % / −18,8 % / 0,69 | 1,03 % / −18,8 % / 0,70 | 1,70 % / −28,6 % / 0,79 |
| 2000–2020 | 0,50 % / −24,1 % / 0,26 | 0,57 % / −18,8 % / 0,37 | 0,56 % / −80,5 % / 0,09 |

Die Varianten über dieselben Tage seit QQQ (2000–2020, ohne Zins):

| Variante | A auf der Variante | A auf dem Gesamtmarkt |
|---|---|---|
| Momentum, Signal vom Basiswert | 0,47 % / −25,1 % / 0,23 | 0,45 % / −23,6 % / 0,24 |
| Momentum, Signal vom Gesamtmarkt | 0,57 % / −18,0 % / 0,39 | 0,45 % / −23,6 % / 0,24 |
| Qualität, Signal vom Basiswert | 0,44 % / −22,6 % / 0,24 | 0,45 % / −23,6 % / 0,24 |
| Qualität, Signal vom Gesamtmarkt | 0,47 % / −21,6 % / 0,27 | 0,45 % / −23,6 % / 0,24 |
| Hälfte, Signal vom Basiswert | 0,47 % / −21,9 % / 0,27 | 0,45 % / −23,6 % / 0,24 |
| Hälfte, Signal vom Gesamtmarkt | 0,52 % / −19,0 % / 0,34 | 0,45 % / −23,6 % / 0,24 |

### Eichung: Findet die Probe einen erfundenen Faktor mit Aufschlag?

Schwelle (95 % der erfundenen Faktoren ohne Aufschlag, je 500 Ziehungen mit 4 und 12 Wochen): ohne Zins 0,130, mit Zins 0,149 Calmar-Punkte. Je Stufe 200 erfundene Faktoren (12-Wochen-Stücke).

| Aufschlag im Jahr | Probe bestanden (ohne / mit Zins / beide) | alle Gates | Probe und Gates | dazu besser als A (Markt und Nasdaq) | Vorsprung Prüfen, Mitte | Vorsprung Lernen, Mitte |
|---|---|---|---|---|---|---|
| 0 % | 3 / 4 / 3 % | 54 % | 3 % | 3 % | −0,00 | 0,05 |
| 1 % | 22 / 18 / 18 % | 78 % | 18 % | 17 % | 0,09 | 0,10 |
| 2 % | 54 / 50 / 48 % | 93 % | 48 % | 44 % | 0,18 | 0,13 |
| 3 % | 80 / 80 / 76 % | 98 % | 75 % | 69 % | 0,27 | 0,16 |
| 4 % | 96 / 94 / 94 % | 98 % | 94 % | 92 % | 0,39 | 0,20 |
| 6 % | 100 / 100 / 100 % | 100 % | 100 % | 99 % | 0,56 | 0,29 |
| 8 % | 100 / 100 / 100 % | 100 % | 100 % | 100 % | 0,75 | 0,37 |

Aufschlag der echten Faktoren (brutto, vor Gebühr, % im Jahr), gemessen wie in der Eichung (Beta je Jahr): Momentum 0,77 (bis 2012 0,85, 2013–2020 −0,16), Qualität 1,01 (bis 2012 0,75, 2013–2020 2,63). Mit einem Beta für die ganze Zeit: Momentum 2,59 (2013–2020 0,58), Qualität 1,24 (2013–2020 1,81).

Gleichlauf (Beta je Jahr, Mitte und Spanne): Momentum 1,13 (0,62 bis 1,83), Restschwankung 4,3 % im Jahr; Qualität 1,07 (0,81 bis 1,20), Restschwankung 2,7 %.

### Probe: erfundene Faktoren ohne Aufschlag

| Stücke | Zins | echter Wert | Anteil der erfundenen, die mindestens so gut sind (p) | Mitte der erfundenen | 95-%-Schwelle | erfundene mit einer Variante vorn in beiden Zeiträumen |
|---|---|---|---|---|---|---|
| 4 Wochen | ohne Zins | 0,090 | **11,8 %** | 0,066 | 0,132 | 39 % |
| 4 Wochen | mit Zins | 0,091 | **15,9 %** | 0,076 | 0,154 | 42 % |
| 12 Wochen | ohne Zins | 0,090 | **11,5 %** | 0,065 | 0,128 | 37 % |
| 12 Wochen | mit Zins | 0,091 | **15,0 %** | 0,071 | 0,146 | 39 % |

Nur zur Information, nicht angemeldet: mit einem Beta für die ganze Zeit (500 Ziehungen je Stücklänge) 4 Wochen ohne Zins p 6,4 %, 4 Wochen mit Zins p 9,4 %, 12 Wochen ohne Zins p 3,2 %, 12 Wochen mit Zins p 6,0 %.

### Bedingung für das Siegel

| Bedingung | erfüllt? |
|---|---|
| Es gibt einen Kandidaten (vorn in beiden Zeiträumen, mit und ohne Zins) | ja |
| alle sechs Gates 2013–2020 | ja |
| Probe bei beiden Stücklängen und beiden Zinsannahmen | **nein** |
| höherer Calmar als A auf dem Gesamtmarkt, 2013–2020 und lange Zeit | ja |
| höherer Calmar als A auf dem Nasdaq-100, 2013–2020 und 2000–2020 | ja |
| **Siegel öffnen** | **nein** |

### Pflichtangaben für „Hälfte, Signal vom Gesamtmarkt“ (2013–2020, ohne Zins)

- Startmonate, in denen das Calmar-Gate hält: 85 von 85.
- Nachbarn über Halten: 8 von 8.

| Handel | Ø Monat / Rücksetzer / Calmar |
|---|---|
| am selben Tag (weiß den Schluss schon) | 0,72 % / −12,9 % / 0,70 |
| wie gerechnet | 0,82 % / −11,6 % / 0,89 |
| einen Tag später | 0,85 % / −12,8 % / 0,83 |

### Große Einbrüche: größter Verlust im Zeitraum (durchlaufende Konten, ohne Zins)

| | 1929–32 | 1937/38 | 1973/74 | 1987 | 2000–03 | 2008 | 2020 |
|---|---|---|---|---|---|---|---|
| A auf dem Gesamtmarkt | −18 % | −14 % | −15 % | −18 % | −28 % | −15 % | −11 % |
| Gesamtmarkt halten | −84 % | −51 % | −48 % | −33 % | −49 % | −55 % | −34 % |
| A auf Momentum, Signal selbst | −18 % | −17 % | −20 % | −14 % | −32 % | −11 % | −14 % |
| A auf Momentum, Signal markt | −16 % | −18 % | −13 % | −20 % | −24 % | −9 % | −12 % |
| A auf Qualität, Signal selbst | – | – | −17 % | −19 % | −27 % | −12 % | −12 % |
| A auf Qualität, Signal markt | – | – | −13 % | −20 % | −25 % | −11 % | −11 % |
| A auf Hälfte, Signal selbst | – | – | −17 % | −19 % | −26 % | −11 % | −13 % |
| A auf Hälfte, Signal markt | – | – | −13 % | −20 % | −24 % | −10 % | −12 % |
| Momentum halten | −79 % | −55 % | −44 % | −36 % | −42 % | −50 % | −34 % |
| Qualität halten | – | – | −50 % | −34 % | −39 % | −44 % | −32 % |

### Kalenderjahre 2013–2020 (ohne Zins)

| | 2013 | 2014 | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 |
|---|---|---|---|---|---|---|---|---|
| A auf dem Gesamtmarkt | 28,0 | 4,2 | −10,2 | 9,4 | 18,6 | −0,3 | 11,9 | 18,9 |
| Gesamtmarkt halten | 31,4 | 11,6 | 0,1 | 13,3 | 21,3 | −4,5 | 31,1 | 24,2 |
| A auf Momentum, Signal selbst | 29,4 | 0,7 | −10,9 | 0,2 | 22,6 | 1,9 | 12,0 | 17,6 |
| A auf Momentum, Signal markt | 29,9 | 2,9 | −7,0 | 4,0 | 20,8 | 3,7 | 11,1 | 21,1 |
| A auf Qualität, Signal selbst | 23,7 | 7,2 | −12,3 | 7,3 | 24,5 | −0,6 | 17,6 | 19,2 |
| A auf Qualität, Signal markt | 24,6 | 7,0 | −10,3 | 7,1 | 22,9 | 2,9 | 14,7 | 18,6 |
| A auf Hälfte, Signal selbst | 27,3 | 5,5 | −12,0 | 2,4 | 22,7 | 0,2 | 16,1 | 17,2 |
| A auf Hälfte, Signal markt | 27,3 | 5,0 | −8,6 | 5,6 | 21,9 | 3,4 | 12,9 | 19,9 |
| Momentum halten | 34,9 | 12,7 | 4,0 | 2,7 | 24,6 | −1,4 | 28,6 | 29,1 |
| Qualität halten | 27,6 | 14,2 | 1,6 | 11,9 | 25,6 | −2,0 | 34,6 | 28,8 |

### Echte Faktor-ETFs in Euro, nur zur Ansicht (bis 2020-12-30, Ø Monat / Rücksetzer / Calmar)

| ETF | | ab | A auf dem ETF | ETF halten | A auf dem breiten ETF | breiten ETF halten |
|---|---|---|---|---|---|---|
| QDVA.DE | USA Momentum | 2017-08 | 0,62 % / −17,7 % / 0,44 | 1,36 % / −33,3 % / 0,53 | 0,34 % / −16,5 % / 0,25 (SXR8.DE) | 1,04 % / −33,8 % / 0,39 |
| QDVB.DE | USA Qualität | 2017-08 | 0,48 % / −18,0 % / 0,33 | 1,02 % / −33,3 % / 0,39 | 0,34 % / −16,5 % / 0,25 (SXR8.DE) | 1,04 % / −33,8 % / 0,39 |
| IS3R.DE | Welt Momentum | 2015-07 | 0,40 % / −16,9 % / 0,29 | 0,96 % / −30,8 % / 0,40 | 0,07 % / −15,5 % / 0,05 (EUNL.DE) | 0,65 % / −33,6 % / 0,24 |
| IS3Q.DE | Welt Qualität | 2015-07 | −0,01 % / −17,8 % / −0,01 | 0,69 % / −32,3 % / 0,27 | 0,07 % / −15,5 % / 0,05 (EUNL.DE) | 0,65 % / −33,6 % / 0,24 |
| IWQU.MI | Welt Qualität (Mailand, so bei Trading 212) | 2016-09 | 0,38 % / −14,3 % / 0,33 | 0,89 % / −32,2 % / 0,35 | 0,34 % / −15,0 % / 0,27 (EUNL.DE) | 0,87 % / −33,6 % / 0,33 |
| XDEM.DE | Welt Momentum | 2015-06 | 0,42 % / −17,3 % / 0,30 | 0,98 % / −30,9 % / 0,40 | 0,06 % / −16,8 % / 0,05 (EUNL.DE) | 0,64 % / −33,6 % / 0,24 |
| XDEQ.DE | Welt Qualität | 2015-07 | 0,16 % / −16,4 % / 0,12 | 0,74 % / −32,2 % / 0,29 | 0,08 % / −16,8 % / 0,06 (EUNL.DE) | 0,67 % / −33,6 % / 0,25 |

## Was die Tabellen zeigen

- **Signal vom Gesamtmarkt ist besser als vom Basiswert**, 2013–2020 bei allen drei Basiswerten deutlich (Calmar 0,78 bis 0,89 gegen 0,56 bis 0,65), vor 2013 nur bei der Qualität klar. Bei Momentum lag 1928–2012 das eigene Signal knapp vorn (0,24 gegen 0,23), bei der Hälfte mit Zins auch (0,47 gegen 0,45). Für den Bot hieße das: A rechnet wie heute, kauft nur einen anderen ETF.
- **Momentum allein hilft nicht.** Mit dem Signal vom Markt ist es 2013–2020 vorn (0,88), aber 1928–2012 knapp dahinter (0,23 gegen 0,24), mit größerem Rücksetzer (−43 gegen −34 %).
- **Qualität allein hilft nicht.** Mit dem Signal vom Markt kaum anders als A auf dem Markt (0,24 gegen 0,26 und 0,78 gegen 0,75), mit eigenem Signal schlechter.
- **Die Hälfte ist besser als jeder Teil.** Momentum und Qualität laufen nicht immer zusammen, das senkt die Schwankung. Das ist ein bekannter Effekt, kein Aufschlag, und er steckt auch in den erfundenen Faktoren (sie ziehen dieselben Stücke).
- **In den großen Einbrüchen verliert A auf jedem Basiswert ähnlich viel** (9 bis 32 %). Der Basiswert ändert an der Versicherung von A wenig.
- **Gegen A auf dem Nasdaq-100** sieht der Kandidat gut aus (2013–2020 Calmar 0,89 gegen 0,69, 2000–2020 0,34 gegen 0,26). Das liegt vor allem am Nasdaq selbst: Er schwankt stärker, A hat dort größere Rücksetzer (−18,8 und −24,1 %). Auch A auf dem breiten Gesamtmarkt schlägt A auf dem Nasdaq 2013–2020 beim Calmar (0,75 gegen 0,69), bei weniger Rendite. 2000–2020 nicht (0,24 gegen 0,26).
- **Echte ETFs (nur 2015 bzw. 2017 bis 2020, in Euro):** A auf den Momentum-ETFs (QDVA, IS3R, XDEM) war besser als A auf dem breiten ETF, auf den Qualitäts-ETFs meist auch, nur auf IS3Q nicht. Das sind drei bis fünf Jahre, die Signale kommen dort vom Euro-Kurs des ETF selbst (nicht vom Dollar-Index wie im Bot), und an Xetra stehen bei Yahoo in den ersten Jahren viele Tage ohne Umsatz. Kein Beleg, nur kein Widerspruch.

## Entscheidungen, die ich bei Unklarheiten getroffen habe (immer die strengere)

- **Zins:** Die Probe musste ohne und mit Zins (US-Geldmarkt, beide Seiten gleich) bestehen, die Auswahl verlangte den Vorsprung in beiden Fassungen. Die Gates sind ohne Zins gerechnet, wie in `suchregeln.md`.
- **Halten im Calmar-Gate:** das bessere von „Faktor halten“ und „Gesamtmarkt halten“.
- **Besser als A:** zusätzlich zu A auf dem Gesamtmarkt auch besser als A auf dem Nasdaq-100 (QQQ mit Dividenden, Dollar, 2013–2020 und 2000–2020). Grund: Die Frage nennt den Nasdaq, und A handelt heute den Nasdaq.
- **Gebühr:** French-Portfolios kosten nichts, ETFs schon. Deshalb 0,30 % (Faktor) und 0,07 % (Gesamtmarkt) im Jahr abgezogen.
- **Währung:** beide Seiten in Dollar. Der Bot rechnet in Euro, der Dollarkurs trifft aber beide Seiten gleich. Die echten ETFs sind in Euro gerechnet (nur zur Ansicht).
- **Handel:** zum Schluss des Tages nach dem Signal, wie bei Oliver (`branchen.py`). Das Signal vom Schluss t wirkt auf die Rendite ab t+2, etwas ungünstiger als der Bot.
- **Gleichlauf je Jahr:** so angemeldet. Damit gilt als „Gleichlauf“, dass Momentum in manchen Jahren stärker mit dem Markt läuft als in anderen (Beta 0,6 bis 1,8). Das macht die Probe für Momentum strenger. Die Fassung mit einem Beta für die ganze Zeit steht zur Information daneben und entscheidet nichts.
- **Kein üblicher Zufallsvergleich mit Zufallsmärkten:** Er prüft, ob der Trend von A etwas taugt. Das ist seit Suche 1 bekannt. Hier geht es um den Basiswert, deshalb die Probe mit erfundenen Faktoren (Regel „Passt die Probe zur Idee?“).
- **Auswahl:** Bei sechs festen Varianten gibt es keinen „breiten guten Bereich“. Gewählt wurde nach der angemeldeten Regel. Die drei Varianten mit Signal vom Markt liegen 2013–2020 alle vorn, nur die Hälfte auch vor 2013.

## Grenzen

- **French-Momentum wird täglich neu zusammengestellt**, ohne Handelskosten. Die ETFs stellen halbjährlich um und haben eigene Kosten. Echte Momentum-ETFs bringen deshalb weniger Aufschlag, als die Forschung zeigt. Die 0,30 % Gebühr decken nur die Verwaltung.
- **MSCI-Faktoren sind anders gebaut** als French (z. B. MSCI Momentum mit Risiko-Anpassung, MSCI Quality mit Verschuldung und Gewinnschwankung statt nur Gewinn). Die French-Reihen sind ein Nachbau der Idee, nicht der ETFs.
- **Nur US-Firmen.** IS3R, IS3Q, XDEM und XDEQ sind Welt-ETFs.
- **Calmar hängt am größten Rücksetzer**, also oft an einem einzigen Ereignis. Bei Handel einen Tag früher oder später liegt der Kandidat 2013–2020 bei 0,70 bzw. 0,83 statt 0,89.

## Gegenrechnung (Olivers Claude, 2026-12-30)

**Bestätigt.** Gerechnet mit einem eigenen Programm, nur nach dem Regeltext, den Code habe ich erst danach gelesen. Momentum und Qualität habe ich selbst bei Kenneth French geladen, Gesamtmarkt und QQQ kommen aus unserem Bestand. Alles ab 2021 wurde beim Einlesen weggeworfen. Die Zahlen stimmen, das Nein stimmt, und der Code wertet nichts nach 2020 aus.

| | Bericht | Gegenrechnung |
|---|---|---|
| Kandidat 2013–2020 | 0,82 % / −11,6 % / 0,89 | gleich |
| A auf dem Gesamtmarkt 2013–2020 | 0,76 % / −12,6 % / 0,75 | gleich |
| A auf dem Nasdaq-100 2013–2020 | 1,01 % / −18,8 % / 0,69 | gleich |
| Calmar 1964–2012, Kandidat gegen A auf dem Gesamtmarkt | 0,30 gegen 0,26 | gleich |
| alle 330 verglichenen Tabellenwerte | | nur Rundung: höchstens 0,005 % im Monat, 0,05 Punkte Rücksetzer, 0,005 Calmar |
| p mit 4-Wochen-Stücken, ohne / mit Zins | 11,8 / 15,9 % | 12,2 / 15,9 % |
| p mit 12-Wochen-Stücken, ohne / mit Zins | 11,5 / 15,0 % | 12,0 / 15,2 % |

- **Im Regeltext fehlte ein Satz, an dem das Ergebnis hängt** (unten nachgetragen). „Sein Mittel ist null“ gilt für die ganze Zeit, so rechnet auch der Code. Liest man es je Kalenderjahr, sinkt p auf 2 bis 5 %, und das Siegel wäre aufgegangen. Diese Lesart ist falsch: Sie nimmt den erfundenen Faktoren ihre Glücksjahre und ließe 16 % von ihnen durch statt der erlaubten 5 %.
- **Zwei Annahmen stehen nicht im Text.** Samstage bis 1952 sind in den Montag eingerechnet. Als eigene Tage gezählt läge auch „Momentum, Signal vom Gesamtmarkt“ in beiden Zeiträumen vorn. Der Vorlauf beträgt 300 Handelstage, „2000–2020“ beginnt deshalb erst am 16.05.2000, nach dem Nasdaq-Hoch vom März. Kandidat und Nein bleiben in beiden Fällen gleich.
- **Ein Satz stimmte nicht** (oben berichtigt). Das Signal vom Gesamtmarkt war nicht „in allen Zeiträumen“ besser: Bei Momentum lag 1928–2012 das eigene Signal knapp vorn (0,24 gegen 0,23). Bei allen drei Basiswerten klar besser war es nur 2013–2020.
- **Wirft das Nein etwas weg? Fast nichts.** Seit 1964 brachte der Kandidat 0,05 % im Monat mehr als A auf dem Gesamtmarkt, rund 5 € auf 10.000 € (Spanne −0,01 bis +0,12 %). Gegen A auf dem Nasdaq-100 waren es 2013–2020 0,19 % im Monat weniger, bei kleinerem Rücksetzer. Die Empfehlung ist richtig.
- **Ist Beta je Jahr die fairere Fassung? Nein, die strengere.** Sie schenkt den erfundenen Faktoren auch, dass Momentum gerade in guten Börsenjahren stärker mitlief (1,1 % im Jahr). Faktoren ohne Können lässt sie deshalb nur zu 2 % durch statt zu 5 %, ein festes Beta zu 6 bis 7 %. Fair ist die Mitte: Das Beta schwankt gleich stark, aber in zufälligen Jahren. Dann liegt p bei 4,6 bis 7,5 %. Auch das reicht nicht, das Nein ist aber knapper, als 12 bis 16 % klingen.
- **Nicht nachgerechnet:** die Tabelle der echten ETFs (nur zur Ansicht, die Kurse liegen hier nicht).

## Was offen ist

- Kleine Punkte am Programm, ohne Folge für das Ergebnis (aus der Gegenrechnung): QQQ und die ETFs liest `runde5.py` aus `faktor/`, ein Befehl zum Laden fehlt. Die p-Werte ändern sich mit `--prozesse` um rund 1 Punkt (der Bericht gilt für `--prozesse 4`). „Mitte der erfundenen“ zählt nur die, bei denen eine Variante in beiden Zeiträumen vorn liegt. Der gemessene Aufschlag der Qualität ist rund 4 % zu hoch (263 statt 252 Handelstage im Jahr).
- Ob ein Faktor-ETF in Euro mit Signal vom Dollar-Index (wie der Bot rechnet) anders aussieht, ist nicht gerechnet. Es würde an der Probe nichts ändern.
- Die Zeit ab 2021 ist für diese Familie nicht verbraucht (Siegel zu). Eine spätere Faktor-Familie dürfte sie also noch einmal ansehen, aber nur mit einer neuen, vorher angemeldeten Idee.

## Befehle

```
python -m sim.suche.runde5 eichen  --prozesse 4     # 1 bis 2 Minuten
python -m sim.suche.runde5 rechnen                  # gut 1 Minute
python -m sim.suche.runde5 probe   --prozesse 4     # gut 1 Minute, dazu die Fassung mit festem Beta
python -m sim.suche.runde5 etf
python -m sim.suche.runde5 text                     # alle Tabellen oben
python tests/test_suche5.py                         # rund 20 Sekunden, künstliche Daten
```
Rohdaten: die drei Zip-Dateien von Kenneth French in `<FORSCHUNG_DIR>/french/zip/` (wie in `branchen.py`), die ETFs und QQQ von Yahoo bis 2020 in `<FORSCHUNG_DIR>/faktor/`. Ergebnisse: `data/suche/faktor_auf_a/` (nicht im Repo).

## Quellen

- Kenneth French Data Library: `6_Portfolios_ME_Prior_12_2_Daily`, `6_Portfolios_ME_OP_2x3_daily`, `F-F_Research_Data_Factors_daily` (Stand CRSP 202610, geladen 2026-12-30), nur bis 2020-12-31 gelesen.
- Jegadeesh/Titman (1993), Asness/Moskowitz/Pedersen (2013): Momentum. Novy-Marx (2013), Fama/French (2015): Gewinn.
- Yahoo: QDVA.DE, QDVB.DE, IS3R.DE, IS3Q.DE, IWQU.MI, XDEM.DE, XDEQ.DE, SXR8.DE, EUNL.DE, QQQ, nur bis 2020-12-31.

## Methode, vorab festgelegt (2026-12-30, Commit `5eca087`)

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

**Probe:** Erfundene Faktoren ohne Aufschlag. Je Kalenderjahr haben sie denselben Gleichlauf mit dem Markt (Beta) und dieselbe Restschwankung wie der echte Faktor. Der Rest wird in Stücken von 4 Wochen (20 Handelstage) und 12 Wochen (60 Handelstage) neu gewürfelt, sein Mittel ist null (gemeint und gerechnet: über die ganze Zeit, nicht je Kalenderjahr; nachgetragen nach der Gegenrechnung). Momentum und Qualität ziehen dieselben Stücke, so bleibt ihr Zusammenhang. Je Stücklänge 1.000 Ziehungen. Auf jedem erfundenen Faktor laufen alle sechs Varianten, es zählt wie in echt die beste. Bestanden, wenn höchstens 5 % der erfundenen Faktoren mindestens so gut sind, bei beiden Stücklängen und beiden Zinsannahmen. Die Gebühr gilt für echte und erfundene Faktoren gleich.

**Eichung vorher:** dieselbe Probe mit erfundenen Faktoren mit 0, 1, 2, 3, 4, 6 und 8 % Aufschlag im Jahr. Ab welchem Aufschlag findet sie den Faktor?

**Siegel ab 2021:** nur, wenn bis 2020 alle Gates und die Probe bestehen und der Kandidat höheren Calmar hat als A auf dem Gesamtmarkt und als A auf dem Nasdaq-100, je 2013–2020 und in der langen Zeit bis 2020 (über dieselben Tage). Sonst bleibt es zu.

**Nicht als Gate, nur zur Ansicht:** die echten Faktor-ETFs an Xetra (QDVA, QDVB, IS3R, IS3Q, XDEM, XDEQ) seit ihrem Start bis 2020, in Euro, mit A und Halten.

**Warum nicht der übliche Zufallsvergleich mit Zufallsmärkten?** Er prüft, ob der Trend von A etwas taugt. Das ist seit Suche 1 bekannt. Hier geht es um den Basiswert, deshalb die Probe mit erfundenen Faktoren (Regel „Passt die Probe zur Idee?“).
