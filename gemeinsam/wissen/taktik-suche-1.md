# Taktik-Suche 1: drei Familien („simulieren – mutieren“)

Stand: 2026-12-27 · Oliver · Werkzeug: `sim/suche/` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv`

## Kurzfassung

**Gesucht** war eine Taktik ohne Hebel, die 1 % pro Monat bringt und dabei deutlich weniger fällt als H1, in vielen Märkten und über Jahrzehnte.

**So eine Taktik haben wir nicht gefunden.** Von 2.458 gerechneten Varianten hat eine den ganzen Weg bestanden (Kandidat A). Sie ist eine ruhigere Fassung von H1, kein Durchbruch.

| Familie | Varianten | besser als Zufall? | strengere Zusatzprobe (nur Info) | Gates 2013–2020 | Siegel (ab 2021) | Urteil |
|---|---|---|---|---|---|---|
| A Trend mit Schwankungs-Steuerung („Bremse“) | 540 | ja, p = 2,0 % | **nein, p = 20 %** | 2 von 20 bestehen, knapp, hängt am Startjahr | geöffnet, alle 6 Gates bestanden | **Kandidat** |
| B ETF-Rotation mit Ausweich-Anlagen | 366 | ja, p = 2,2 % | ja, knapp, p = 4,6 % | 0 von 20 | bleibt zu | gescheitert |
| C Evolution (Bausteine aus A und B gemischt) | 1.552 | ja, p = 3,0 % | nein, p = 19 % | 0 von 20 | bleibt zu | gescheitert |

**Kandidat A in zwei Sätzen:** Wie H1 investiert er je ein Drittel, solange der Nasdaq-100 über seinem Durchschnitt der letzten 50, 150 und 200 Tage steht. Neu ist eine Bremse: Schwankt der Nasdaq stärker als 20 % im Jahr, ist entsprechend weniger Geld im Markt.

| In Euro, nach Kosten | | Kandidat A | H1 | Nasdaq halten |
|---|---|---|---|---|
| 2013–2020, echter ETF (SXRV.DE) | Ø Monat | 1,08 % | 1,15 % | 1,79 % |
| | größter Rücksetzer | −15,6 % | −20,6 % | −28,4 % |
| | Calmar | 0,88 | 0,71 | 0,84 |
| 2021 bis 2026-12-23, echter ETF, versiegelt | Ø Monat | 1,18 % | 1,20 % | 1,29 % |
| | größter Rücksetzer | −12,4 % | −14,7 % | −31,3 % |
| | Calmar | 1,22 | 1,05 | 0,53 |
| 1972–2020, Nachbau aus Indexdaten | Ø Monat | 0,83 % | 0,92 % | 0,91 % |
| | größter Rücksetzer | −30,8 % | −47,6 % | −83,1 % |
| | Calmar | 0,34 | 0,24 | 0,14 |

H1 ist hier so gerechnet wie im Papierkonto (`sim/zielgewichte.py`): Kippt ein Drittel, geht die ganze Position auf das neue Ziel. Deshalb steht ab 2021 −14,7 % statt −15,0 % wie in `h1-nachrechnung-2026-12-27.md`.

**Was das heißt**
- **Der Beleg für A ist dünn.** Im vorab festgelegten Vergleich schlägt A den Zufall. In einer strengeren Zusatzprobe nicht: Lässt man im Zufallsmarkt Bewegungen bis drei Monate stehen, ist jede fünfte Zufalls-Suche mindestens so gut wie A.
- **Das Gate 2013–2020 hängt am Startjahr.** Ab 2013 gerechnet schlägt A das Halten, ab 2015 nicht (Einzelheiten unter „Ehrliche Grenzen“). Der Zeitraum stand vorher fest, das war also Glück und keine Auswahl. Ab 2021 hält das Gate bei jedem Startmonat.
- Für einen Versuch auf dem Übungskonto reicht das, als Beleg für echtes Geld nicht.
- Der Vorteil besteht nur aus kleineren Abstürzen. An Rendite bringt A in allen drei Zeiträumen etwas weniger als H1 und als Halten.
- A verdient fast so viel wie H1 und fällt weniger. Deutlich ist das nur im langen Absturz 2000–2003 (−29 % statt −50 %). Seit 2021 ist der Unterschied zu klein, um Glück auszuschließen.
- 1 % pro Monat hält A nicht durch. In guten Zeiten ja (1982–1999 und seit 2013), von 2000 bis 2012 blieb fast nichts übrig (0,7 % im Jahr). Wer im März 2000 angefangen hätte, wäre erst im April 2010 wieder im Plus gewesen. Auch 2025 und 2026 lagen mit je rund 8 % unter dem Ziel.
- Außerhalb des Nasdaq bringt A seit 2013 fast nirgends einen Vorteil gegenüber einfachem Halten.
- Selbst im Rückblick schaffte keine einzige Variante in einem der neun Aktienmärkte oder in einem Euro-Korb 1 % pro Monat bei höchstens 20 % Rücksetzer. Nur in zwei Dollar-Körben mit Anleihen kamen einige ganz knapp hin.

**Empfehlung:** Dilaras Claude rechnet A nach dem Regeltext unten nach. Stimmt es, läuft A als Papier neben H1. Kein echtes Geld, das entscheidet Dilara. Der Papierlauf zeigt, ob die Regel sauber läuft. Ob A wirklich besser ist als H1, zeigt er in ein paar Monaten nicht, dafür reichten selbst die sechs Jahre seit 2021 nicht.

Begriffe: *Rücksetzer* = Verlust vom letzten Hoch. *Calmar* = Jahresrendite geteilt durch größten Rücksetzer, höher ist besser. *Gates* = die sechs Mindestanforderungen aus `suchregeln.md`. *p* = Anteil der Suchen auf Zufallsmärkten, die mindestens so gut abschneiden (erlaubt sind 5 %).

## Regeltext Kandidat A („H1 mit Schwankungs-Bremse“)

Signal aus dem Index `^NDX` (Yahoo, Tagesschluss). Gehandelt wird der Euro-ETF SXRV.DE an Xetra (iShares Nasdaq 100, sammelt Dividenden selbst). Nur Kauf, kein Hebel, kein Stop.

**Jeden US-Handelstag nach dem Schluss:**
1. **Trend a:** Durchschnitt der letzten 50, 150 und 200 Tagesschlüsse, der heutige zählt mit. a = Zahl der Durchschnitte, die strikt unter dem heutigen Schluss liegen, geteilt durch 3. Also 0, ⅓, ⅔ oder 1.
2. **Schwankung s:** die letzten 20 Tagesrenditen ln(Schluss / Schluss davor), die heutige zählt mit. Davon die Standardabweichung (Summe der Quadrate durch 19 geteilt), mal √252, mal 100. Ergebnis in Prozent pro Jahr.
3. **Soll** = a × min(1, 20 / s). Beispiel: a = ⅔, s = 29,3 → Soll = 45,5 % des Kontos.

**An jedem Xetra-Handelstag zur Eröffnung** (es zählt der letzte US-Schluss vor diesem Tag; nach einem US-Feiertag gilt das alte Soll weiter):

4. **Ist** = Wert der ETF-Anteile geteilt durch den Kontowert, beides zum Eröffnungskurs.
5. Ist Soll = 0, alles verkaufen. Sonst nur handeln, wenn Soll und Ist mehr als 10 Prozentpunkte auseinanderliegen, dann genau auf Soll. Sonst nichts tun.
6. Gibt es keinen frischen Eröffnungskurs (kein Umsatz oder genau der Vortagesschluss), zum Schlusskurs dieses Tages handeln. Das betrifft vor allem 2013 und ändert fast nichts (ohne diese Regel 1,083 statt 1,081 % pro Monat).

**Annahmen der Rechnung:** 0,05 % Kosten je Kauf und je Verkauf, Bargeld bringt 0 %, Bruchteile von Anteilen sind erlaubt, Start mit leerem Konto am ersten Handelstag. Ø Monat = (Endwert / Startwert) hoch (1 / Monate) − 1.
**Halber Einsatz:** Soll halbieren, Schwelle 5 statt 10 Punkte.

**Prüfpunkte für den Nachbau**

| US-Schluss vom | ^NDX | Durchschnitt 50 / 150 / 200 | a | s | Soll |
|---|---|---|---|---|---|
| 2012-12-31 | 2.660,93 | 2.646,19 / 2.670,60 / 2.673,33 | ⅓ | 15,1 % | 33,3 % |
| 2020-02-28 | 8.461,83 | 9.063,39 / 8.317,08 / 8.139,61 | ⅔ | 29,3 % | 45,5 % |
| 2020-03-16 | 7.020,38 | 8.953,26 / 8.350,87 / 8.184,84 | 0 | 83,1 % | 0 % |
| 2020-12-29 | 12.843,49 | 12.096,02 / 11.292,25 / 10.591,77 | 1 | 12,0 % | 100 % |

- Start am 2020-01-02 mit leerem Konto: Kauf auf 100 %, dann 02-25 auf 85,3 %, 02-26 auf 54,9 %, 03-03 auf 39,0 %, 03-10 auf 0, 03-11 auf 26,8 %, 03-12 auf 0. Im ganzen Jahr 34 Aufträge.
- 2013-01-02 bis 2020-12-30: 1,081 % pro Monat, Rücksetzer −15,60 %, 107 Verkäufe. 2021-01-04 bis 2026-12-23: 1,179 %, −12,40 %, 83 Verkäufe.
- Aktuelles Signal: Schluss vom 2026-12-24 ergibt Soll 22,9 % (nur über dem 50-Tage-Durchschnitt). Davor hatte A am 2026-12-22 17,8 % gekauft und am 2026-12-23 wieder verkauft.

Diese Zahlen stammen aus einem zweiten Programm, das nur nach diesem Text und mit einer anderen Kursquelle (Kerzen-Archiv) geschrieben ist. Es trifft das Werkzeug genau. Bei der Prüfung von PR #18 kamen zwei weitere, getrennt geschriebene Programme auf dieselben Zahlen (eins mit frischen Kursen von Yahoo). Die Gegenrechnung durch Dilaras Claude steht noch aus.

## Alle Familien im Vergleich

Die besten Varianten jeder Familie in Euro, nach Kosten (Ø Monat / größter Rücksetzer / Calmar). B und C sind gescheitert und stehen nur zum Vergleich hier.

| | 2013–2020, echte ETFs | 1972–2020, Nachbau |
|---|---|---|
| **Kandidat A** | 1,08 % / −15,6 % / 0,88 | 0,83 % / −30,8 % / 0,34 |
| B: H1, freier Teil in Anleihen oder Geldmarkt | 1,25 % / −18,7 % / 0,86 | 1,07 % / −45,2 % / 0,30 |
| B: Rotation, die 3 stärksten über 12 Monate | 0,93 % / −16,2 % / 0,72 | 0,98 % / −32,7 % / 0,38 |
| C: Trend 50/150 mit Band, Bremse, Anleihen | 1,14 % / −17,2 % / 0,85 | 1,10 % / −25,8 % / 0,55 |
| H1 | 1,15 % / −20,6 % / 0,71 | 0,92 % / −47,6 % / 0,24 |
| halb Nasdaq, halb Anleihen, nur jährlich angeglichen | 1,11 % / −13,1 % / 1,08 | 0,78 % / −49,7 % / 0,20 |
| Nasdaq halten | 1,79 % / −28,4 % / 0,84 | 0,91 % / −83,1 % / 0,14 |

Über die lange Zeit sehen Rotation und C besser aus als A. Sie bestehen aber die Gates nicht, die vor der Rechnung feststanden. Diese Regel nachträglich zu ändern, weil ein Ergebnis gefällt, wäre genau das Schönrechnen, das wir vermeiden wollen.

## Familie A im Detail

| Gate | Prüfen 2013–2020 | Versiegelt ab 2021 |
|---|---|---|
| Calmar besser als Halten | 0,88 gegen 0,84 | 1,22 gegen 0,53 |
| Rücksetzer höchstens 20 % | −15,6 % | −12,4 % |
| mindestens 60 % der Jahre im Plus | 8 von 8 | 5 von 6 |
| schwächster Nachbar mindestens 70 % des Calmar | 80 % | 80 % |
| bei doppelten Kosten besser als Halten | 0,85 gegen 0,84 | 1,15 gegen 0,53 |
| mindestens 30 Verkäufe | 107 | 83 |

H1 selbst verfehlt 2013–2020 schon die ersten beiden Gates (Calmar 0,71 gegen 0,84, Rücksetzer −20,6 %). Das Calmar-Gate hat auch die Gegenrechnung von Dilaras Claude als verfehlt gemeldet (PR #13).

**Je Jahr seit 2021 (A / H1 / Halten):** 2021 25,9 / 29,8 / 38,5 % · 2022 −9,6 / −12,3 / −30,1 % · 2023 35,5 / 36,1 / 51,2 % · 2024 28,5 / 29,3 / 33,5 % · 2025 7,9 / 9,3 / 7,0 % · 2026 8,3 / 7,4 / 19,7 %.

**In großen Einbrüchen** (Ergebnis / größter Rücksetzer)

| | Kandidat A | H1 | Halten |
|---|---|---|---|
| 1929–32, S&P 500 | −10,8 / −12,0 % | −18,7 / −19,6 % | −83,8 / −84,0 % |
| 1973/74, S&P 500 | −13,2 / −15,0 % | −14,2 / −15,9 % | −36,8 / −44,3 % |
| 1973/74, Nasdaq | −6,6 / −8,8 % | −6,8 / −9,0 % | −53,4 / −58,5 % |
| 1987, Nasdaq (August bis Dezember) | −8,1 / −15,5 % | −8,7 / −16,4 % | −20,3 / −39,9 % |
| 2000–03, Nasdaq | −25,2 / −28,7 % | −44,4 / −49,6 % | −76,1 / −82,9 % |
| Oktober 2007 bis März 2009, Nasdaq | −11,3 / −17,5 % | −11,5 / −18,7 % | −40,5 / −53,6 % |
| 2020 (Februar bis April), ETF in Euro | −4,7 / −15,6 % | −6,6 / −20,6 % | 0,7 / −28,4 % |
| 2022, ETF in Euro | −9,6 / −9,6 % | −12,3 / −12,3 % | −30,1 / −30,5 % |

**Einsatz und Kill-Switch** (Ø Monat / größter Rücksetzer; Kill-Switch = 10 % unter dem Hoch alles verkaufen, dann 21 Handelstage Pause)

| | 2013–2020 | ab 2021 | 1972–2020, Nachbau |
|---|---|---|---|
| voller Einsatz | 1,08 / −15,6 % | 1,18 / −12,4 % | 0,83 / −30,8 % |
| voller Einsatz mit Kill-Switch | 1,07 / −16,2 %, 3-mal ausgelöst | 1,00 / −12,4 %, 5-mal | 0,85 / −33,6 %, 41-mal |
| halber Einsatz | 0,56 / −8,1 % | 0,62 / −6,4 % | 0,44 / −15,1 % |
| halber Einsatz mit Kill-Switch | gleich, nie ausgelöst | gleich, nie ausgelöst | 0,42 / −18,0 %, 8-mal |

Der Kill-Switch schützt hier nicht: Er löst nach dem Verlust aus und verpasst die Erholung. Mit halbem Einsatz blieb A seit 2013 immer unter 10 % Rücksetzer, dann bleiben rund 0,6 % pro Monat. In der langen Rechnung reichte auch das nicht (−15,1 %).

**12-Monats-Fenster** (1 % pro Monat = 12,7 % in 12 Monaten)

| | 2013–2020 | ab 2021 | 1972–2020, Nachbau |
|---|---|---|---|
| Mitte | 13,5 % | 16,0 % | 7,5 % |
| schlechtestes | −9,6 % | −10,4 % | −24,1 % |
| Anteil mit mindestens 12,7 % | 53 % | 59 % | 39 % |

**Andere Märkte:** Vor 2013 schlug A Halten im Calmar in 8 von 9 Märkten (nicht im FTSE), vor allem weil er die großen Abstürze abfing. 2013–2020 gelang das nur im Nasdaq, seit 2021 klar nur im Nasdaq und knapp im AEX. Mit dem S&P-500-ETF (SXR8.DE) seit 2021: 11,8 % pro Jahr bei −17,0 %, Halten 15,7 % bei −23,3 %. Mit dem DAX-ETF: 3,9 % gegen 10,7 % pro Jahr.

## Familie B: warum gescheitert

Keine der 20 besten Varianten besteht 2013–2020 die Gates. Die entscheidenden Zahlen sind mit einem zweiten Programm nachgerechnet und stimmen.

| 2013–2020, echte ETFs | Ø Monat | Rücksetzer | Calmar | scheitert an |
|---|---|---|---|---|
| H1, freier Teil in US-Anleihen oder Geldmarkt (bester Wert insgesamt) | 1,25 % | −18,7 % | 0,86 | doppelte Kosten (0,80 gegen 0,84), feste Mischung aus Nasdaq und Anleihen (1,08) |
| Rotation: die 3 stärksten über 12 Monate, monatlich (bester Wert auf „Lernen“) | 0,93 % | −16,2 % | 0,72 | Halten (0,84), Nachbarn (58 %) |

- **Zufall:** B besteht als einzige der drei Familien auch die strengere Zusatzprobe, aber knapp (p = 4,6 %).
- **Hängt es am Anleihen-Boom? Beim Ausweichen ja.** Als die Zinsen stiegen (1963–1981, Dollar), brachte H1 mit Anleihen im freien Teil 9,6 % pro Jahr, mit Geldmarkt an gleicher Stelle 9,9 %. Erst mit fallenden Zinsen lohnten sich die Anleihen: 1982–1999 um 1,7 Punkte pro Jahr, 2000–2012 um 1,5, 2013–2020 um 0,8.
- **Die reine Rotation braucht keine Anleihen** (1963–1981 ohne sie sogar 13,0 statt 11,2 % pro Jahr). In den 70ern lebte sie aber vom Gold (Euro, 1972–1981: 13,1 % mit, 7,5 % ohne Gold).
- **Bemerkenswert:** Die Rotation überstand 2000–2003 mit −2,5 % (H1: −42 %) und brachte 2000–2012 in Euro 7,3 % pro Jahr bei −18 % Rücksetzer. Über 1972–2020 sind es 0,98 % pro Monat, aber mit −33 % Rücksetzer. Der kam 1985 bis 1988, als der Dollar gegenüber der D-Mark einbrach und 1987 der Crash dazukam.
- **Zum Vergleich das Einfachste:** Halb Nasdaq, halb US-Anleihen, einmal im Jahr angeglichen, schlug 2013–2020 alle unsere Taktiken (1,11 % pro Monat, −13,1 %, Calmar 1,08). Über 1972–2020 fiel dieselbe Mischung aber um bis zu 50 %. Ein gutes Jahrzehnt beweist also wenig.
- Der Maßstab spielt mit: Nur gegen die eigene feste Mischung statt gegen den Nasdaq gemessen, hätte eine von 20 knapp bestanden (Calmar 0,57 gegen 0,54). Mit 0,83 % pro Monat läge sie aber unter dem Ziel und unter H1. Der Maßstab stand vorher fest und bleibt.

## Familie C: warum gescheitert

Die Evolution landete von selbst in einer Ecke: Trend aus 50 und 150 Tagen mit 1-%-Band, freier Teil in Anleihen oder Geldmarkt, teils mit Schwankungs-Bremse. 2013–2020 brachte die beste Variante 1,14 % pro Monat bei −17,2 % (Calmar 0,85). Keine der 20 besten besteht: Fast allen brechen die Nachbarn weg (63 bis 68 % statt 70 %), und die feste Mischung aus Nasdaq und Anleihen war besser (1,08).

Besser als Zufall ist auch sie (p = 3,0 % aus 300 Suchen), in der strengeren Zusatzprobe aber nicht (18,8 % aus 100 Suchen). Jede dieser Zufalls-Suchen war so groß wie die echte, mit 1.504 bis 1.715 Varianten.

Über 1972–2020 in Euro kommt sie auf 1,10 % pro Monat bei −25,8 %. Das ist auf die lange Sicht der beste Wert der drei Familien, aber im Rückblick ausgesucht und zum Teil den Anleihen zu verdanken.

## Obergrenze im Rückblick: Gibt es 1 % pro Monat bei höchstens 20 % Rücksetzer?

Alle 2.454 verschiedenen Varianten über die ganze Geschichte bis 2020, als hätte man die beste vorher gekannt:

| Markt, ab | Halten | Varianten mit beidem | bester Ø Monat bei höchstens 20 % Rücksetzer |
|---|---|---|---|
| Nasdaq, 1972 | 1,02 % / −83 % | 0 | 0,81 % |
| S&P 500, 1929 | 0,78 % / −84 % | 0 | 0,59 % |
| DAX, 1989 | 0,62 % / −73 % | 0 | 0,46 % |
| FTSE, CAC, SMI, AEX, Nikkei, Hang Seng | 0,56 bis 0,88 % / −47 bis −77 % | 0 | 0,40 bis 0,64 % |
| Körbe in Euro (vier Fassungen), 1972 | 0,69 bis 0,82 % / −36 bis −60 % | 0 | 0,79 bis 0,93 % |
| Körbe in Dollar mit Nasdaq und Anleihen (zwei Fassungen), 1963 | 0,84 bis 0,85 % / −35 bis −44 % | 11 und 15 | 1,04 % |
| Körbe in Dollar ohne Anleihen oder ohne Nasdaq, 1963 | 0,75 bis 0,94 % / −24 bis −55 % | 0 | 0,85 bis 0,93 % |

Die einzigen Treffer liegen bei 1,00 bis 1,04 % pro Monat und −19 bis −20 %. Alle rechnen in Dollar, und alle brauchen die Anleihen und damit die lange Zeit fallender Zinsen. Für einen Anleger in Euro heißt das: Mit Trend, Band, Schwankungs-Bremse, Rotation und Ausweichen gibt es das Ziel ohne Hebel nicht. Ein Beweis für alle denkbaren Taktiken ist es nicht.

## Anhang Hebel (nur Vorschlag, kein Kandidat)

Signale von A, gehandelt mit einem 2x-Nasdaq-ETF (Rendite pro Jahr / größter Rücksetzer):

| | mit Signal A | 2x-ETF halten |
|---|---|---|
| 1972–1999, Nachbau in Dollar | 22,1 / −38,0 % | 24,6 / −85,7 % |
| 2000–2012, Nachbau in Dollar | 2,4 / −50,5 % | −16,2 / −98,8 % |
| 2013–2020, LQQ.PA in Euro | 25,6 / −27,2 % | 42,5 / −52,2 % |
| ab 2021, LQQ.PA in Euro | 23,4 / −23,3 % | 21,1 / −61,2 % |

Deutlich mehr Rendite, aber in jedem Abschnitt über der 20-%-Grenze. Hebel bleibt ausgeschlossen, bis Dilara anders entscheidet.

## Ehrliche Grenzen

1. **Das wichtigste Gate war hauchdünn und hängt am Startjahr.** 2013–2020: Calmar 0,88 gegen 0,84. Misst man den Rücksetzer nur an Monatsenden, gewinnt Halten (1,47 gegen 1,22).
   - Von 85 Startmonaten (Januar 2011 bis Januar 2018, Ende immer 2020-12-30) hält das Gate in 24, bei doppelten Kosten in 10. Mit Start 2011, 2012 oder 2015 hält es nie (2015: 0,67 gegen 0,73). Ab 2021 hält es bei allen 37 Startmonaten bis Januar 2024, auch bei doppelten Kosten.
   - Laut Kerzen-Archiv (`betrieb.md`) taugen die Kurse von SXRV.DE erst ab 2015, hier sind sie ab 2013 benutzt. Das ist nicht der Grund: Mit sauberen Ersatzkursen für 2013/14 (Nasdaq-100 in Euro, derselbe Fonds in Mailand) hält das Gate ebenfalls (0,87 bis 0,89 gegen 0,82 bis 0,84). Nur bei doppelten Kosten kippt es in einer von drei Fassungen ganz knapp.
2. **A muss pünktlich handeln, also zur Eröffnung.** Schon zum Schluss desselben Tages gehandelt sind es 2013–2020 0,99 % pro Monat, −18,2 % und Calmar 0,69 gegen 0,84, das Gate ist verfehlt. Einen Tag später: 0,97 %, −21,1 %, Calmar 0,58. Ab 2021 besteht A auch mit Handel zum Schluss (1,09 gegen 0,53).
3. **Gegen H1 ist der Vorsprung unsicher.** Würfelt man die Monate neu zusammen, hat A seit 2021 in 70 % der Fälle den besseren Calmar, 2013–2020 nur in 43 %. Für einen Beleg bräuchte es rund 95 %. 2013–2020 stammt der Vorsprung allein aus dem Corona-Absturz: Bis Ende 2019 lag H1 vorn (Calmar 1,03 gegen 1,00).
4. **Der versiegelte Zeitraum war nicht ganz frisch.** H1 kannten wir dort schon, und A ist H1 mit Bremse. Ein echter neuer Beleg ist nur der Papierhandel.
5. **Der Zufallsvergleich hängt an der Stücklänge.** Mit 4-Wochen-Stücken (vorab festgelegt, entscheidet) sind es 2,0 %, 2,2 % und 3,0 %. Mit 12-Wochen-Stücken (vorab nur als Information festgelegt) sind es 20,4 % für A, 4,6 % für B (je 500 Suchen) und 18,8 % für C (100 Suchen). Woran das bei A und C liegt, wissen wir nicht. Vielleicht leben sie vor allem von Bewegungen bis drei Monate, vielleicht ist die Probe zu blind: Einen eingebauten mäßigen Trend erkannte sie im Vorversuch nur in 30 bis 40 % der Fälle. Sie lief erst nach dem Öffnen des Siegels, hätte nach den Regeln aber nichts geändert.
   - Die Zusatzprobe ändert zwei Dinge auf einmal: längere Stücke, und die Zufallstage werden nicht mehr an die Unruhe des echten Marktes zu dieser Zeit angepasst („Streckung“). Getrennt gerechnet (die zwei fehlenden Fälle mit je 400 Suchen bei der Prüfung des PR):

     | p-Wert für A | mit Streckung | ohne Streckung |
     |---|---|---|
     | 4 Wochen | 2,0 % (entscheidet) | 2,0 % |
     | 12 Wochen | 7,0 % (± 2,5) | 20,4 % (Zusatzprobe) |

     Bestanden ist die Zusatzprobe in keiner Fassung. Die Stücklänge allein macht aber 7 % und nicht 20 %.
6. **Drei Familien, drei Chancen.** Dass mindestens eine von dreien den Zufallsvergleich rein aus Glück besteht, passiert in rund 14 % der Fälle. Hier bestehen ihn alle drei, sie nutzen aber dieselben Kurse und ähnliche Regeln, sind also keine drei getrennten Belege.
7. **Besser als Zufall heißt nicht gut.** Der robuste Wert von A ist negativ (−1,41): Über alle Märkte und Zeiten bringt er weniger als Halten mit gleich großem Rücksetzer. Die beste Variante auf Zufallsmärkten kommt im Mittel aber nur auf −2,85.
8. **Gates allein beweisen nichts.** Auf 200 Zufallsmärkten bestand in 49 mindestens eine Variante alle Gates, im Mittel 2 von 20 (bei der Prüfung des PR am Index gerechnet). Deshalb der Zufallsvergleich. Die „2 von 20“ von Familie A sind dieselbe Regel mit Schwelle 5 und mit Schwelle 10.
   Das Nachbar-Gate vergleicht die Nachbarn nur mit A, nicht mit Halten: 2013–2020 liegen 5 der 8 Nachbarn unter Halten (Calmar 0,70 bis 0,83 gegen 0,84), ab 2021 alle 8 darüber.
9. **Der Nasdaq ist im Rückblick der stärkste Markt.** Ob er es bleibt, weiß niemand.
10. **Nicht enthalten:** Steuern, Zinsen auf Bargeld (vorsichtig gerechnet) und ganze Stückzahlen. A braucht Teilbeträge des Kontos. Solange der Bot nur ganze Anteile kauft, trifft er das Soll bei kleinem Konto nicht.

## Was offen ist

- Gegenrechnung von A durch Dilaras Claude, nur nach dem Regeltext.
- Papierlauf neben H1. Der Code liegt schon auf `main` (`H1Bremse` in `sim/zielgewichte.py`, PR #15, voller und halber Einsatz). Geprüft für 2013–2020: Das Soll ist an allen 2.023 Xetra-Tagen gleich, beide Rechnungen kommen auf 216 Aufträge und −15,6 %. Nur Regel 6 fehlt dort, deshalb 1,083 statt 1,081 % pro Monat. Der Start auf dem Server braucht Olivers Ja.
- Die Siegel von B und C sind noch zu. Wer dort weitersucht, meldet eine neue Familie an und legt den Maßstab vorher fest.
- Idee für die nächste Familie, nicht gerechnet: Konto teilen, eine Hälfte A, eine Hälfte Rotation. Beide hatten ihre schlechteste Zeit zu verschiedenen Zeiten (A ab 2000, die Rotation 1985 bis 1988).

## Befehle

```
python -m sim.suche daten                         Reihen abrufen, Güte prüfen, H1 nachrechnen
python -m sim.suche suche <familie>               Varianten auf „Lernen“ rechnen, Zukunftsblick-Test
python -m sim.suche pruefen <familie>             Gates auf „Prüfen“, Kandidat wählen
python -m sim.suche zufall <familie> --n 500      dieselbe Suche auf Zufallsmärkten, p-Wert
python -m sim.suche siegel festschreiben <familie>   danach committen
python -m sim.suche siegel öffnen <familie>       genau einmal je Familie
python -m sim.suche bericht <familie>             alle Tabellen (auch: --platz 1, --grenze)
python tests/test_suche.py
```

Familien: `trend_schwankung`, `rotation`, `evolution`. Eine neue Familie ist eine kleine Datei in `sim/suche/familien/`, Anleitung und Beispiel für Einzelaktien in `sim/suche/familien/__init__.py`. Rohlisten aller Varianten liegen nur auf Olivers PC in `data/suche/` des Ordners, in dem gerechnet wurde. Die Befehle oben erzeugen sie neu, die Zufallszahlen sind fest. Festgeschriebene Kandidaten liegen im Repo in `sim/suche/siegel/`.

## Vorab festgelegt (vor der ersten Rechnung, Commit `eade98c`)

Bewertung, Auswahl, Mutation, Bausteine und Rechner (`wertung.py`, `suche.py`, `mutation.py`, `bausteine.py`, `rechner.py`) sind seit diesem Commit unverändert, prüfbar mit `git diff eade98c`. Danach kamen nur Berichtsteile, der Hebel-Anhang und gesicherte Zwischenstände dazu.

**Zeiträume:** Lernen bis 2012, Prüfen 2013–2020, versiegelt ab 2021 (ein Blick je Familie).

**Bewertungsformel** (`sim/suche/wertung.py`). Frage: Wie viel Prozent pro Jahr bringt die Taktik mehr als jemand, der einfach hält, aber mit so viel weniger Einsatz, dass er denselben größten Rücksetzer erlebt?
1. Zelle = Marktgruppe (USA, Europa, Asien, Korb in Euro, Korb in Dollar) mal Zeitblock (Lernen je 5 Jahre ab 1928, Prüfen 2013–2016 und 2017–2020). Märkte einer Gruppe werden gemittelt.
2. Mehrwert je Zelle in %-Punkten pro Jahr = Rendite der Taktik − max(0, Rendite Halten) × min(1, Rücksetzer Taktik / Rücksetzer Halten). Gekappt bei ±15. Immer halten und nie investieren ergeben beide höchstens 0.
3. Wert = ½ Mittel aller Zellen + ½ unteres Viertel − 0,05 je frei wählbare Zahl.
4. Glatter Wert = Mittel aus der Variante und allen direkten Nachbarn (jede Zahl einen Schritt höher und tiefer).

**Auswahl:** Die 20 Varianten mit dem höchsten glatten Wert auf „Lernen“ gehen durch die Gates auf „Prüfen“ (echte Euro-ETFs an Xetra). Unter denen, die alle Gates bestehen, gewinnt der höchste glatte Wert über beide Zeiträume. Besteht keine: Familie gescheitert, Siegel bleibt zu.

**Gates:** wie in `suchregeln.md`. Dazu: Familien mit mehreren Anlagen müssen nicht nur den Nasdaq-ETF schlagen, sondern auch die feste Mischung ihrer Anlagen (gleiche Teile, jährlich angeglichen). Ein Trade = ein Verkauf, auch ein Teilverkauf. Nachbarn = auch der nächste Eintrag bei Auswahl-Feldern (z. B. Gold statt Gold und Anleihen).

**Zufallsvergleich** (`sim/suche/zufall.py`): dieselbe Suche auf Zufallsmärkten aus 4-Wochen-Stücken der echten Kurse. Mittelwert und Schwankungs-Schübe bleiben, längere Trends sind zerstört. Verglichen wird der glatte Wert des Kandidaten mit dem besten glatten Wert jeder Zufalls-Suche (die hat keine Gates, das macht es dem Kandidaten schwerer). Bestanden bei p ≤ 5 %. Zahl der Zufalls-Suchen: A und B je 500, C mindestens 300. Die Stücklänge ist vorab an künstlichen Märkten gewählt. Zusatzprobe mit 12-Wochen-Stücken nur zur Information.

**Familien und Umfang**

| Familie | Prüfwelten | Varianten |
|---|---|---|
| A Trend mit Schwankungs-Steuerung | 9 Aktienmärkte einzeln, der S&P 500 ab 1928 | 540: 6 Durchschnitts-Trios × 5 Messfenster × 6 Zielschwankungen × 3 Handelsschwellen |
| B ETF-Rotation mit Ausweich-Anlagen | 8 Körbe: Euro-Anleger ab 1971, Dollar-Anleger ab 1962, je mit allen Anlagen, ohne Gold, ohne Anleihen, ohne Nasdaq | 366: Rotation 216, „H1 plus Ausweichen“ 150 |
| C Evolution | alle 17 Welten aus A und B | 25 Generationen × 60 = 1.500, dazu alle Nachbarn der 20 besten |

**Kosten:** 0,1 % je Rundreise. Bargeld bringt 0 %. Geldmarkt ist eine eigene Anlage mit Kosten.

## Daten

- **Quellen:** Yahoo (Indizes, Zinsen, ETFs), Bundesbank (Dollarkurs, Gold in DM), FRED (deutscher Geldmarktzins), Kerzen-Archiv nur lesend. Ablage außerhalb des Repos in `trading212-daten/forschung/`.
- **Dividenden:** echt beim S&P 500 ab 1988, beim Nasdaq ab 1999, bei allen ETFs, im DAX enthalten. Sonst geschätzt mit festen Sätzen (`DIV_SCHAETZUNG` in `sim/suche/daten.py`).
- **Zinsen:** Bargeld im Depot bringt 0 %. Geldmarkt ist eine eigene Anlage mit echtem Zins und mit Kosten.
- **Anleihen vor den ETFs:** nachgerechnet aus der Rendite 10-jähriger US-Staatsanleihen (`^TNX`, ab 1962). So sind auch Jahre mit steigenden Zinsen dabei.
- **Gold:** von Ende 1998 bis August 2000 fehlen Kurse, dort ist es nicht kaufbar.
- **Alte Eröffnungskurse sind oft keine.** Beim S&P 500 bis 2007 und 2011–2013, beim Nasdaq-100 bis 2000 steht dort der Vortagesschluss. Wer damit „zur nächsten Eröffnung“ rechnet, handelt heimlich zum Kurs des Signals. In diesen Jahren wird hier zum nächsten Schluss gehandelt.
- **Nachbau in Euro gegen echten ETF, 2013–2020, Rendite pro Jahr:** Nasdaq 23,7 gegen 23,4 %, S&P 500 15,9 gegen 15,5 %, Gold 2,4 gegen 2,2 %, US-Anleihen 10 Jahre 4,2 gegen 4,0 %, DAX 7,4 gegen 6,6 %, Geldmarkt −0,2 gegen −0,4 %.
- **H1 nachgerechnet:** alle fünf Zahlen aus `h1-nachrechnung-2026-12-27.md` stimmen.
