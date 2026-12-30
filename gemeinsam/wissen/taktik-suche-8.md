# Taktik-Suche 8: kleiner Platz für Bitcoin neben Kandidat A

Stand: 2026-12-30 · Oliver · Werkzeug: `sim/suche/` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Vorgänger: `taktik-suche-1.md` bis `taktik-suche-7-nachkauf.md`

**Angemeldet, noch nicht gerechnet.** Ergebnis und Kurzfassung kommen hier davor.

## Methode, vorab festgelegt (2026-12-30)

**Frage:** Kandidat A („H1 mit Schwankungs-Bremse“) hat mit halbem Einsatz im Schnitt nur 41 % des Geldes im Nasdaq-100 (2013–2020). Daneben bekommt Bitcoin einen kleinen festen Platz im Konto, gesteuert mit genau derselben Regel.
1. Wie viel Prozent im Monat bringt das bei gleichem größten Rücksetzer wie A allein, und ist das mehr als Zufall?
2. Wie viel davon hängt nur daran, dass Bitcoin so stark gestiegen ist? Ab welchem Anstieg im Jahr lohnt sich der Platz, und was kostet er, wenn Bitcoin nur noch schwankt?

**Warum es gehen könnte:** Trendfolge bei Bitcoin ist beschrieben (Liu/Tsyvinski 2021, Zarattini u. a. 2025). Bis 2020 lief Bitcoin wenig im Gleichschritt mit Aktien. Eine Trendregel steigt in langen Abstürzen aus.

### Die Regel

1. **A unverändert, halber Einsatz** (Regeltext in `taktik-suche-1.md`): `SXRV.DE`, gehandelt ab 5 Punkten Abstand.
2. **Kurs für das Signal:** Bitcoin in Dollar um 22 Uhr deutscher Zeit, Montag bis Freitag, auch an Feiertagen. Ein „Tag“ ist hier immer so ein Werktag. Im Montag steckt das ganze Wochenende.
3. **Drittel:** je ein Drittel für jeden Durchschnitt aus 50, 150 und 200 Tagen, über dem der Kurs liegt. Der heutige Kurs zählt im Durchschnitt mit.
4. **Bremse:** mal min(1, 20 / s). s = Standardabweichung der letzten 20 Tagesrenditen ln(Kurs / Kurs davor), Quadratsumme durch 19, mal √252, mal 100.
5. **Soll** = Platz × Drittel × Bremse. Es gilt am nächsten Xetra-Handelstag um 9 Uhr. Gehandelt wird nur, wenn Soll und Ist mehr als ein Zehntel des Platzes auseinanderliegen (bei 20 % Platz: 2 Punkte), dann genau auf Soll. Bei Soll 0 wird alles verkauft.
6. **Reihenfolge:** erst Verkäufe, dann Käufe. A hat Vorrang. Zusammen nie über 100 %, kein Kredit.

### Sechs Varianten, ein Kandidat

| | Platz im Konto |
|---|---|
| mit Bremse, also ganz wie A | 10 %, **20 %**, 30 % |
| ohne Bremse, nur die Drittel | 3 %, 6 %, 10 % |

**Der Kandidat steht vorher fest: mit Bremse, Platz 20 %.** Das ist die Mitte der Gruppe, die der Regel von A genau folgt. Nach dem Ergebnis wird nichts ausgewählt. Die anderen fünf zeigen nur, ob es an der Größe oder an der Bremse hängt.

### Kurse und Kosten

- **Bitcoin:** Stundenkerzen von Bitstamp ab 18.8.2011, schon beim Speichern am 31.12.2020 abgeschnitten. 9 Uhr = Eröffnung der Stunde ab 9 Uhr, 22 Uhr = letzter Kurs davor. Der Kontostand wird um 17:30 abgelesen (Mitte aus Anfang und Ende der Stunde ab 17 Uhr).
- **In Euro:** mit dem amtlichen Dollarkurs, um 9 Uhr dem vom Vortag, um 17:30 dem vom selben Tag.
- **Kosten je Rundreise:** SXRV.DE 0,1 %, Bitcoin 0,3 %, Alternativen 0,1 %. Dazu 1 % ETP-Gebühr im Jahr, nach Kalendertagen. Alles noch einmal mit doppelten Kosten, dann auch 2 % Gebühr.
- **Freies Geld:** auf beiden Seiten gleich, einmal 0 % und einmal Geldmarktzins. Für die Bedingungen zählt 0 %.

### Zeiträume und Hauptzahl

- **Lernen entfällt,** es wird nichts angepasst. **Prüfen** 2013–2020, dazu jede Hälfte für sich mit frischem Konto (2013–2016, 2017–2020). **Siegel** ab 2021.
- **Hauptzahl „Vorsprung“:** Das ganze Depot wird so groß gestellt, dass sein größter Rücksetzer dem von A mit halbem Einsatz im selben Zeitraum gleicht, nie mit mehr als 100 % des Geldes. Vorsprung = sein Ø Monat minus der von A mit halbem Einsatz, in Punkten.
- **A mit halbem Einsatz:** 2013–2020 0,56 % / −8,1 %, 2013–2016 0,60 % / −6,9 %, 2017–2020 0,53 % / −8,1 %.
- **Die lange Zeit bis 2020** beginnt im Juni 2012, vorher fehlt der 200-Tage-Durchschnitt. Sie zählt nur für den Calmar in Bedingung 3. 2012 gab es in 37 % der Stunden bei Bitstamp keinen einzigen Handel.

### Abschlag auf den Kursanstieg

*Mehrertrag* = durchschnittliche Tagesrendite über dem US-Geldmarkt, aufs Jahr gerechnet, ohne Zinseszins. Von jedem Kurs wird gleichmäßig über die Zeit so viel abgezogen, dass 2013–2020 nur noch die Hälfte, ein Viertel oder nichts davon bleibt. Danach rechnet die Regel ihr Soll aus den neuen Kursen.

| Bitcoin behält vom Mehrertrag | Mehrertrag im Jahr | Kursanstieg im Jahr 2013–2020 | 2013–2016 | 2017–2020 |
|---|---|---|---|---|
| alles (echt) | 132 % | +162 % | +193 % | +135 % |
| **die Hälfte** | 66 % | +36 % | +52 % | +22 % |
| ein Viertel | 33 % | −2 % | +9 % | −13 % |
| nichts | 0 % | −30 % | −22 % | −37 % |

**„Ein Viertel“ heißt schon: Der Kurs tritt acht Jahre auf der Stelle.** Bei 85 % Schwankung im Jahr frisst das Auf und Ab so viel (nach −50 % braucht es +100 %). Deshalb steht im Bericht neben dem Mehrertrag immer der Kursanstieg.

Dazu zwei Rechnungen für Frage 2: der Kursanstieg im Jahr, bei dem der Vorsprung null wird, und neu gewürfelte Wochen, in denen Bitcoin im Jahr um −30 bis +150 % steigt, mit und ohne Gleichlauf mit dem Nasdaq (0 und 0,4).

### Die zwei Proben

- **(a) Bitcoin ohne Aufschlag.** Die Wochen 2013–2020 werden in Stücken von 4 und von 12 Wochen neu gewürfelt, der Durchschnitt wird auf den US-Geldmarkt gesetzt, A bleibt echt. Wie oft ist der Vorsprung 2013–2020 mindestens so groß wie beim echten Bitcoin? Je 2.000 Märkte. Erlaubt sind 5 %, bei beiden Stücklängen.
- **(b) Richtige Zeit.** Das echte Bitcoin, aber das Soll der Regel ist in jeder Hälfte im Kreis verschoben, um mindestens ein Vierteljahr: genauso viel Bitcoin, nur zu anderen Zeiten. Gerechnet wird jede mögliche Verschiebung. Es zählt der Vorsprung in der schlechteren Hälfte, über alle Paare von Verschiebungen. Erlaubt sind 5 %.

**Vorher geeicht, nur mit erfundenen Märkten** aus Bitcoins gewürfelten Wochen. So oft findet Probe (a) einen Markt mit diesem Mehrertrag:

| Mehrertrag im Jahr | 0 % | 25 % | 50 % | 75 % | 100 % | 125 % | 150 % | 175 % |
|---|---|---|---|---|---|---|---|---|
| besteht Probe (a) | 3,6 % | 10 % | 19 % | 33 % | 51 % | 69 % | 81 % | 92 % |
| Vorsprung in der Mitte, Punkte | +0,11 | +0,19 | +0,26 | +0,35 | +0,45 | +0,55 | +0,71 | +0,86 |

Und so viele erfundene Märkte erfüllen die Bedingungen unten (je 200, nur der Kandidat). „Phasen“: Gute und schlechte Zeiten von im Schnitt 26 oder 52 Wochen wechseln sich ab, in denen der Kurs im Jahr um so viel schneller oder langsamer steigt. „Regel weiß 5 Tage voraus“: Sie kennt die Kurse fünf Tage früher.

| Bedingung | 1 | 2 Gates | 3 Calmar | 4 Probe (a) | 5 Probe (b) | 6 halber Mehrertrag | 7 ohne beste Tage und Jahre | 8 Alternativen | alle |
|---|---|---|---|---|---|---|---|---|---|
| kein Vorteil, 1-Wochen-Stücke | 4,5 % | 18 % | 20 % | 0 % | 3,5 % | 4,0 % | 0,5 % | 16 % | 0 % |
| kein Vorteil, 4-Wochen-Stücke | 22 % | 51 % | 53 % | 0,5 % | 15 % | 20 % | 9,0 % | 48 % | 0,5 % |
| Phasen ±200 %, 26 Wochen | 56 % | 80 % | 81 % | 5,0 % | 56 % | 56 % | 32 % | 78 % | 4,0 % |
| Phasen ±100 %, 52 Wochen | 36 % | 68 % | 70 % | 1,0 % | 36 % | 32 % | 20 % | 66 % | 0,5 % |
| Phasen ±200 %, 52 Wochen | 76 % | 93 % | 94 % | 18 % | 75 % | 78 % | 58 % | 92 % | 14 % |
| nur Anstieg, 65 % Mehrertrag | 58 % | 82 % | 84 % | 10 % | 14 % | 39 % | 32 % | 51 % | 3,5 % |
| nur Anstieg, 130 % Mehrertrag | 88 % | 98 % | 98 % | 54 % | 13 % | 64 % | 72 % | 46 % | 7,5 % |
| Anstieg 130 % und Phasen ±100 %, 52 Wochen | 92 % | 99 % | 100 % | 66 % | 28 % | 76 % | 78 % | 62 % | 20 % |
| **Anstieg 130 % und Phasen ±200 %, 52 Wochen** | 100 % | 100 % | 100 % | 84 % | 72 % | 94 % | 94 % | 93 % | 62 % |
| Regel weiß 5 Tage voraus | 100 % | 100 % | 100 % | 27 % | 100 % | 100 % | 100 % | 100 % | 27 % |
| Regel weiß 20 Tage voraus | 99 % | 98 % | 100 % | 13 % | 99 % | 100 % | 96 % | 100 % | 13 % |
| **Anstieg 130 %, Regel weiß 5 Tage voraus** | 100 % | 100 % | 100 % | 100 % | 94 % | 100 % | 100 % | 100 % | 94 % |
| Anstieg 130 %, Regel weiß 20 Tage voraus | 100 % | 93 % | 100 % | 98 % | 86 % | 100 % | 100 % | 96 % | 77 % |

**So liest man das:**
- **Probe (a) ist streng, weil Bitcoin so stark schwankt.** Nötig sind rund 0,45 Punkte Vorsprung, fast so viel, wie A mit halbem Einsatz überhaupt bringt. In 8 von 10 Fällen reicht es erst ab rund 150 % Mehrertrag im Jahr. Beim echten Bitcoin waren es 132 %. Ein Markt, der nur so steigt, besteht (a) in gut der Hälfte der Fälle. Mit acht Jahren Kursen geht es kaum genauer. **Scheitert nur (a), heißt das „nicht belegt“, nicht „nutzlos“.**
- **Probe (b) misst die Regel, nicht den Anstieg.** Reiner Anstieg besteht sie nur in 13 % der Fälle, lange kräftige Phasen in 75 %, eine Regel mit Vorwissen fast immer. Dass es ohne Vorteil 15 statt 5 % sind, liegt an den 4-Wochen-Stücken: Darin stecken noch kurze Trends und Schwankungs-Schübe. Bei 1-Wochen-Stücken sind es 3,5 %.
- **Ein guter Fund kann bestehen:** 62 % bei starkem Anstieg mit kräftigen Trends, 94 % mit fünf Tagen Vorwissen. Ohne jeden Vorteil kommt höchstens einer von 200 durch, reiner Anstieg in 7,5 %.
- Nicht geeicht ist nur der Calmar seit Juni 2012 in Bedingung 3, die erfundenen Märkte haben erst ab 2013 ein Soll. „Phasen ±200 %“ ist als Logarithmus gerechnet: Eine gute Phase nimmt den Kurs im Jahr zusätzlich mal 7,4, eine schlechte teilt ihn durch 7,4. Das ist viel, aber nicht unmöglich: Das echte Bitcoin stieg 2013 auf das 56-Fache und fiel 2018 auf ein Viertel.

### Gates 2013–2020

Die sechs aus `suchregeln.md`, gerechnet mit der Größe aus dem Namen. „Halten“ ist wie in Suche 6 der Nasdaq-ETF. Nachbarn: Platz ein Viertel kleiner und größer, Schwelle halb und doppelt, Durchschnitte 50/100/150 und 100/150/200, Schwankung aus 10 und 40 Tagen, Ziel 15 und 25 %.

**Vor der Anmeldung geändert:** Zuerst war der Nachbar beim Platz 10 Punkte kleiner, also halb so viel Bitcoin. Halb so viel bringt aber einfach halb so viel, und daran scheiterten in der Eichung gerade die besten erfundenen Regeln: Bei 130 % Anstieg und fünf Tagen Vorwissen schafften nur 44 von 100 die Gates. Mit einem Viertel sind es alle. Märkte ohne Vorteil kommen dadurch nicht öfter durch.

### Wann das Siegel aufgeht

Nur wenn für den Kandidaten **alle acht** Bedingungen gelten. Sonst bleibt es zu, auch für die einzelnen ETPs.
1. In beiden Hälften besser als A (Vorsprung über null).
2. Alle sechs Gates 2013–2020.
3. Höherer Calmar als A (voll und halb), 2013–2020 und seit Juni 2012.
4. Probe (a) höchstens 5 %, bei beiden Stücklängen.
5. Probe (b) höchstens 5 %.
6. **Mit halbem Mehrertrag** in beiden Hälften noch besser als A.
7. Ohne die 20 besten Bitcoin-Tage (beide Hälften), ohne 2013 (2014–2016) und ohne 2017 (2018–2020) noch besser als A.
8. 2013–2020 besser als jede einfache Alternative im selben Platz: Gold (`4GLD`), S&P 500 (`SXR8`), Geldmarkt (`XEON`), je immer voll und nach derselben Regel, und Bitcoin einfach halten, im Durchschnitt genauso viel.

Geht es auf: ein Lauf mit dem Kandidaten und demselben Rechenweg ab 2021, vorher festgeschrieben und committet. Bestanden wäre er mit Vorsprung über null, allen sechs Gates und höherem Calmar als A.

**Nur Bericht:** die anderen fünf Varianten, A mit mehr Einsatz, Startmonate, Handel um 17:30 und einen Tag später, Kalender der US-Börse, billigere und teurere ETPs, größte Verluste an einem Tag und über ein Wochenende, wie oft das Konto 10 % unter sein Hoch fällt.

### Was wir schon vorher wussten

- **Bitcoin ist ein Gewinner, den wir im Nachhinein auswählen.** Er stieg 2010 bis 2021 um ein Vielfaches und brach 2014, 2018 und 2022 um mehr als 70 % ein. Niemand hätte ihn 2013 aus allen Anlagen herausgesucht. Das kann keine Probe ganz heilen: Probe (a) fragt nur, ob der Anstieg Zufall sein kann, nicht, ob wir ihn wegen des Anstiegs ausgesucht haben. Deshalb ist der Abschlag die Hauptzahl.
- **Den groben Verlauf nach 2020 kennt jeder,** auch der rechnende Claude: Hoch 2021, Absturz 2022, neue Hochs 2024 und 2025. Ein gutes Ergebnis ab 2021 wäre deshalb weniger wert, als es aussieht.
- **Aus der versiegelten Zeit haben wir versehentlich eine Zeile gesehen,** beim Nachlesen der Gebühren auf der Seite von iShares: Der Kurs des Bitcoin-ETP lag Ende Dezember 2026 nahe am Tief der letzten 52 Wochen, rund bei der Hälfte des Hochs. Varianten und Kandidat standen da schon fest.
- **Eine der Quellen rechnet bis 2025,** also auch in der versiegelten Zeit: Zarattini u. a. berichten, dass Trendfolge bei Kryptowährungen seit 2015 nach Kosten gut funktionierte. Auch das wussten wir vorher.
- **Bei der Kontrolle der Daten gesehen,** ohne Taktik: die Jahresergebnisse (2012 +212 %, 2013 +5.494 %, 2014 −57 %, 2015 +36 %, 2016 +122 %, 2017 +1.401 %, 2018 −74 %, 2019 +94 %, 2020 +308 %), die Schwankung und die größten Tagessprünge.
- **Mit dem echten Bitcoin ist noch keine Taktik gerechnet.** Das Programm lässt es vor dem Eintrag in `suchprotokoll.csv` nicht zu.
