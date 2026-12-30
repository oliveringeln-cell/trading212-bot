# Taktik-Suche 3: Frühwarner aus anderen Quellen

Stand: 2026-12-30 · Oliver · Werkzeug: `sim/suche/` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Vorgänger: `taktik-suche-1.md`, `taktik-suche-2.md`

## Kurzfassung

**Gesucht** war ein Frühwarner, der nicht aus dem Kurs des Nasdaq stammt und Kandidat A („H1 mit Schwankungs-Bremse“) vor langen Abstürzen wie 2000 bis 2002 schützt.

**Gefunden haben wir keinen.** Keine der drei gewählten Regeln schlägt A in beiden Zeiträumen, und keine Familie besteht die Zufallsproben. Alle Siegel bleiben zu, A bleibt unverändert.

| Familie | Varianten | Zufall, 4-Wochen-Stücke (erlaubt 1 %) | Zufall, 12-Wochen-Stücke (erlaubt 5 %) | Warner verschoben (erlaubt 5 %) | Gates 2013–2020 | Siegel | Urteil |
|---|---|---|---|---|---|---|---|
| F Marktbreite | 33 | 70 % | 70 % | 87 % | 2 von 20 bestehen | bleibt zu | **gescheitert** |
| H Kreditklima | 39 | 91 % | 98 % | 96 % | 1 von 20 besteht | bleibt zu | **gescheitert** |
| G Angst-Kurve | 36 | 96 % | 98 % | 94 % | 8 von 20 bestehen | bleibt zu | **gescheitert** |

Die Prozente zeigen, wie oft dieselbe Suche ohne echten Zusammenhang mindestens so gut abschnitt. Klein ist gut. Sie bewerten hier aber fast nur A, nicht den Warner: Eine Bremse auf A, die nie warnt, bekäme beinahe dieselben Zahlen (F 68 / 68 / 82 %, H 88 / 97 / 92 %, G 96 / 98 / 94 %). Mehr sagt die nächste Tabelle.

In allen drei Familien hat die Suche dieselbe Art Regel ausgewählt: Kandidat A, aber bei Warnung nur das halbe Soll.

| Ø Monat / größter Rücksetzer / Calmar, in Euro, nach Kosten | 2013–2020, SXRV.DE | längste Zeit, Nachbau | A in derselben Zeit |
|---|---|---|---|
| F, Warnung bei schwacher Marktbreite | 1,09 % / −13,4 % / 1,03 | ab 1999: 0,56 % / −33,4 % / 0,21 | 0,60 % / −30,8 % / 0,24 |
| H, Warnung bei hohem Risikoaufschlag | 1,02 % / −14,6 % / 0,88 | ab 1987: 0,69 % / −25,5 % / 0,34 | 0,79 % / −30,8 % / 0,32 |
| G, Warnung bei stark gestiegenem VIX | 1,09 % / −13,4 % / 1,03 | ab 1990: 0,82 % / −33,8 % / 0,31 | 0,83 % / −30,8 % / 0,34 |
| Kandidat A | 1,08 % / −15,6 % / 0,88 | | |
| Nasdaq halten | 1,79 % / −28,4 % / 0,84 | ab 1987: 1,08 % / −83,1 % / 0,17 | |

„Besser als A“ hieß vorab: höherer Calmar in **beiden** Zeiträumen. Das schafft keine der drei Regeln (H verfehlt 2013–2020 mit 0,882 gegen 0,883).

**Warum es nicht klappt**
1. **Die Warnung kommt meist erst mit dem Absturz.** Bei drei Regeln und drei großen Hochs (2000, 2007, 2020) kam H im März 2000 am nächsten: Warnung kurz vor dem Hoch, dann drei Tage Entwarnung, dauerhaft erst bei −10 %. Sonst war der Nasdaq schon 7 bis 73 % gefallen.
2. **A reagiert dann schon selbst.** An einem Drittel bis drei Vierteln der Warntage hatte A ohnehin nichts mehr im Depot.
3. **2013–2020 täuscht.** F und G sehen dort besser aus als A, aber nur wegen des Corona-Absturzes. Ohne diese zwei Monate hätten beide weniger verdient als A. Handelt man zum Schluss oder einen Tag später, ist der Vorteil ganz weg.

**Eine Spur, kein Beleg:** Die Zinskurve als Bremse auf A (ein Teil von H) hätte den größten Rücksetzer 1987–2020 von −31 auf −22 % gesenkt, bei fast gleicher Rendite. Das beruht aber auf fünf Warnzeiten in 34 Jahren, und 2013–2020 half es kaum. Einzelheiten unten.

**Empfehlung:** Keinen der drei Warner einbauen und nicht weiter an ihnen drehen. Gegen lange Abstürze bleibt Kandidat D („Geteiltes Konto“) der einzige Weg, der alle Prüfungen bestanden hat und gegengerechnet ist: 1972–2020 höchstens 23 statt 31 % Rücksetzer. Auch diese Zeit kannten wir allerdings schon, als die Idee entstand (`taktik-suche-2.md`, `gegenrechnung-d.md`).

**Wie sicher ist das Nein?** Wir haben keinen Hinweis, dass einer der drei Warner hilft. Ausschließen können wir einen nützlichen Frühwarner aber nicht. Eine Bremse auf A kommt durch die drei Proben kaum durch, weil A auf den neun Vergleichsmärkten selbst schwach ist: Sogar ein erfundener Warner, der genau in den vier großen Einbrüchen seit 1987 warnt, fiel durch. Von 108 weiteren erfundenen Warnern bestanden nur solche, die allein handeln und sehr viel im Voraus wissen. Einzelheiten unten bei „Hätten die Proben einen echten Frühwarner gefunden?“.

Begriffe: *Rücksetzer* = Verlust vom letzten Hoch. *Calmar* = Jahresrendite geteilt durch größten Rücksetzer, höher ist besser. *Soll* = Anteil des Kontos, der im Nasdaq liegen soll. *Gates* = die sechs Mindestanforderungen aus `suchregeln.md`. *Warner verschoben* = derselbe Warner, nur zur falschen Zeit. *Siegel* = Kurse und Warner ab 2021, die je Familie nur einmal angesehen werden dürfen. *Nachbau* = Nasdaq in Euro aus Indexdaten, für die Zeit vor dem ETF.

## Vergleich mit A

**Wann kam die Warnung?** In Klammern: So weit war der Nasdaq-100 da schon gefallen.

| Hoch | F Marktbreite | H Kreditklima | G Angst-Kurve |
|---|---|---|---|
| 27.3.2000 | Warnung bis 17.3., dann Entwarnung. Wieder ab 28.3.2001 (−63 %) | Warnung 23. bis 27.3., dann Entwarnung. Wieder ab 31.3. (−10 %) | 18.9.2001 (−73 %) |
| 31.10.2007 | Warnung im August, dann Entwarnung. Wieder ab 26.11. (−9 %) | 12.11. (−9 %) | einzelne Tage bis 18.9., dann erst 13.11. (−11 %) |
| 19.2.2020 | 5.3. (−8 %) | 11.3. (−14 %) | 25.2. (−7 %) |

**Pflichtangaben**

| | F | H | G | nur A |
|---|---|---|---|---|
| März 2000 bis März 2003, Ergebnis / größter Rücksetzer (Halten −79 / −83 %) | −25,4 / −28,5 % | −20,0 / −23,5 % | −24,1 / −27,5 % | −24,1 / −27,5 % |
| Oktober 2007 bis März 2009 (Halten −37 / −47 %) | −9,7 / −16,7 % | −7,1 / −12,4 % | −9,2 / −16,5 % | −9,1 / −16,1 % |
| Februar bis April 2020 (Halten 2 / −30 %) | −2,5 / −13,3 % | −4,3 / −14,5 % | −0,8 / −11,7 % | −4,3 / −15,5 % |
| Calmar 2013–2020 (Halten 0,84) | 1,03 | 0,88 | 1,03 | 0,88 |
| … bei doppelten Kosten | 0,95 | 0,84 | 0,95 | 0,85 |
| … Handel zum Schluss desselben Tages | 0,69 | 0,65 | 0,69 | 0,69 |
| … Handel einen Tag später | 0,58 | 0,55 | 0,58 | 0,58 |
| Calmar in der längsten Zeit bei doppelten Kosten (A im selben Zeitraum) | 0,18 (0,21) | 0,29 (0,28) | 0,27 (0,29) | |
| Startmonate mit Calmar über Halten, von 85 | 64 | 15 | 64 | 24 |
| … bei doppelten Kosten | 60 | 8 | 57 | 10 |
| Startmonate mit Calmar über A | 78 | 1 | 85 | |
| Nachbarn mit Calmar über Halten | 1 von 2 | 2 von 3 | 2 von 2 | |
| Monate neu gewürfelt, Calmar über A 2013–2020 / längste Zeit | 67 / 5 % | 12 / 19 % | 45 / 34 % | |
| Aufträge im Jahr, 2013–2020 | 27 | 27 | 28 | 27 |

- **Startmonate:** Start in jedem Monat von Januar 2011 bis Januar 2018, Ende immer Dezember 2020. Die hohen Zahlen bei F und G beweisen wenig, denn in jedem dieser Zeiträume steckt derselbe Corona-Absturz.
- **Neu gewürfelt:** Für einen Beleg bräuchte es rund 95 %. Davon ist jede Regel weit weg.

## Familie F, Marktbreite

**Ausgewählte Regel:** Kandidat A, aber nur das halbe Soll, solange weniger als 30 % der S&P-500-Firmen über ihrem 50-Tage-Durchschnitt liegen (Mittel aus 10 Tagen).

- **2013–2020 gut, über die lange Zeit nicht.** Sie besteht alle sechs Gates und schlägt A (Calmar 1,03 gegen 0,88). Ab 1999 ist sie schlechter als A (0,21 gegen 0,24), ab 2003 (0,27 gegen 0,30) und ab 2008 (0,61 gegen 0,63) auch.
- **Der Zeitpunkt der Warnung bringt nichts.** Dieselbe Regel mit einem Warner zur falschen Zeit war 1999–2020 in 84 % der Fälle mindestens so gut.
- **Keine der 33 Varianten schlägt A in beiden Zeiträumen.** Am besten über 1999–2020 war die Warnung unter 60 % beim 200-Tage-Durchschnitt: Rücksetzer −21 statt −31 %. 2013–2020 lag sie aber hinter A (0,81 gegen 0,88), und mit falsch getakteten Warnern findet man in 28 % der Fälle etwas mindestens so Gutes.

**Warum es nicht klappt**
1. **Schwache Breite zeigt eher das Ende eines Rückgangs als den Anfang.** In den 20 Handelstagen nach einem Warntag stieg der Nasdaq 1999–2020 im Schnitt um 4,1 %, sonst um 0,5 %.
2. **A ist dann meist schon draußen,** an 66 % der Warntage (2013–2020 an 73 %).
3. **Vor dem Hoch im März 2000 stimmte die Idee, half aber nicht.** Im halben Jahr davor lagen im Schnitt nur 39 % der Firmen über ihrem 50-Tage-Durchschnitt. In dieser Zeit hat sich der Nasdaq-100 aber noch fast verdoppelt (+94 %). Im Jahr danach fiel er um 63 %. Die übrigen Aktien erholten sich dabei, nun lagen 60 % der Firmen darüber, und die Regel gab Entwarnung.
4. **Der Vorteil 2013–2020 stammt aus zwei Ereignissen:** März und April 2020 (2,3 % mehr Geld als mit A) und Herbst 2018 (1,1 % mehr). Alles andere zusammen kostete 2,3 %.

## Familie H, Kreditklima

**Ausgewählte Regel:** Kandidat A, aber nur das halbe Soll, solange der Risikoaufschlag von Firmenanleihen (BAA10Y) mehr als 40 % über seinem tiefsten Wert der letzten 12 Monate liegt.

- **2013–2020 kein Vorteil:** gleicher Calmar wie A (0,88), aber weniger Rendite (1,02 statt 1,08 % pro Monat).
- **1987–2020 ein kleiner:** Rücksetzer −25,5 statt −30,8 %, dafür weniger Rendite (0,69 statt 0,79 %). Mit einem Warner zur falschen Zeit war die Regel in 23 % der Fälle mindestens so gut.

**Warum es nicht klappt**
1. **Nach Warnungen lief der Nasdaq auf lange Sicht etwas schlechter als sonst, seit 2013 viel besser.** 1987–2020 stieg er in den 120 Handelstagen nach einem Warntag im Schnitt um 5,0 %, sonst um 8,5 %. 2013–2020 waren es 20,6 gegen 8,4 %.
2. **Zwei Fehlalarme kosten mehr, als die Treffer bringen.** Im Oktober 1990 und im August 1998 begann die Warnung kurz vor dem Ende des Rückgangs. In den 120 Handelstagen danach stieg der Nasdaq beide Male um 58 %. Das kostete jeweils rund 13 % gegenüber A. Die zwei besten Treffer (1989/90 und 2000/01) brachten nur 7 und 6 %.
3. **Auch die frühe Warnung im März 2000 half nur etwas,** weil A von selbst ausstieg: Rücksetzer bis 2003 −23,5 statt −27,5 %.

### Die Zinskurve: eine Spur, kein Beleg

**Regel:** Kandidat A, aber nur das halbe Soll, wenn die US-Zinskurve (10 Jahre minus 3 Monate) in den letzten 12 Monaten einmal unter 0 lag. Alle Zahlen dazu zeigt `python -m sim.suche bericht kreditklima --platz 5`.

| | 2013–2020 | 1987–2020 | März 2000 bis März 2003 |
|---|---|---|---|
| mit Zinskurve | 0,95 % / −13,4 % / 0,89 | 0,76 % / −22,2 % / 0,43 | −18,5 / −22,2 % |
| nur A | 1,08 % / −15,6 % / 0,88 | 0,79 % / −30,8 % / 0,32 | −24,1 / −27,5 % |

**Dafür spricht**
- Sie schlägt A in beiden Zeiträumen, 2013–2020 aber nur knapp. Die Auswahlregel hat sie nicht gewählt, sie stand auf Platz 5.
- Als einziger Warner war sie vor zwei der drei Hochs schon viele Monate da (2007 und 2020). Im Jahr 2000 kam sie zwei Wochen danach (−15 %).
- Für sich allein gerechnet war 1987–2020 nur in 0,2 % der Fälle ein Warner zur falschen Zeit so gut. Das ist grob, denn es gibt nur rund 30 wirklich verschiedene Verschiebungen.

**Dagegen spricht**
- **Im Nachhinein herausgesucht.** Rechnet man ein, dass wir sie unter 39 Varianten gefunden haben, sind es 10 % (nur 1987–2020) und 25 % (beide Zeiträume).
- **Zu wenige Fälle.** In 34 Jahren gab es fünf Warnzeiten. Drei halfen (7, 7 und 1 % mehr Geld als mit A), zwei kosteten mehr (1998/99 13 %, 2019/20 12 %).
- **2013–2020 fällt sie durch ein Gate.** Bei doppelten Kosten liegt ihr Calmar unter Halten (0,82 gegen 0,84). Bei Handel einen Tag später ist sie schlechter als A (0,51 gegen 0,58).
- **Die Idee kannte das Ergebnis.** Dass die Zinskurve vor 2001 und 2008 gewarnt hat, ist allgemein bekannt.

## Familie G, Angst-Kurve

**Ausgewählte Regel:** Kandidat A, aber nur das halbe Soll, solange der VIX mehr als 50 % über seinem 126-Tage-Durchschnitt liegt.

- **2013–2020 gut** (Calmar 1,03 gegen 0,88, beide Nachbarn auch über A), **1990–2020 schlechter als A** (0,31 gegen 0,34).
- **13 von 36 Varianten schlagen A 2013–2020,** aber nur 4 über 1990–2020 und nur 2 in beiden (VIX/VIX3M im 5-Tage-Mittel über 1,05). Diese zwei sind auf lange Sicht hauchdünn besser, 0,35 und 0,36 gegen 0,34. Zur falschen Zeit schafft das mindestens eine Variante in 55 % der Fälle.

**Warum es nicht klappt**
1. **Corona ist der einzige große Treffer.** Die Warnung vom 25.2. bis 24.4.2020 brachte 3,8 % mehr Geld als A. In der übrigen Zeit von 2013 bis 2020 kostete die Regel zusammen 2,9 %.
2. **Langsame Abstürze sieht sie nicht.** Von März 2000 bis März 2003 warnte sie an 3 % der Tage, das erste Mal nach 73 % Verlust.
3. **A hat so eine Bremse schon.** A senkt seinen Einsatz, sobald der Nasdaq stark schwankt. Der VIX misst fast dasselbe, nur aus Optionspreisen.

## Was die Zufallsproben prüfen

| Probe | bleibt echt | wird zerstört | Schwäche |
|---|---|---|---|
| 1. Kurse und Warner aus denselben 4-Wochen-Stücken | was innerhalb von 4 Wochen zusammen passiert | lange Trends und jede Vorwarnung, die länger als 4 Wochen reicht | „A mit Bremse“ kann bestehen, nur weil A besteht |
| 2. dasselbe mit 12-Wochen-Stücken | auch kurze Trends | lange Trends, lange Vorwarnung | wie oben |
| 3. nur der Warner im Kreis verschoben | Kurse, A, Zahl und Länge der Warnungen | nur der Zeitbezug | Warnungen dauern Monate, deshalb gibt es nur rund 20 bis 40 wirklich verschiedene Verschiebungen. p ist grob |

**Probe 3 ist die entscheidende.** Nur sie lässt A genau so gut, wie er war, und fragt: Kommt es darauf an, WANN gewarnt wird?

**Hat der Warner im Zufallsmarkt denselben Verlauf wie in echt?** Beim Kreditklima und bei der Angst-Kurve ja. Bei der Marktbreite gibt es dort mehr Warntage (4-Wochen-Stücke bis zu 17 Prozentpunkte mehr), weil lange Aufwärtstrends fehlen. Für F sind die Proben 1 und 2 also ungenauer. Probe 3 erhält alles genau.

### Sind die Proben zu streng?

**Für „A mit Bremse“ sind sie streng,** aus zwei Gründen. Verglichen wird der Wert über neun Aktienmärkte, und dort ist schon A allein schwach. Und der echte Kandidat muss die Gates bestehen, der Zufallsfund nicht (so war es auch bei den Familien A bis E).

Deshalb haben wir **nachträglich** zwei mildere Fragen gerechnet. Sie entscheiden nichts, und auch hier fällt keine Familie auf:

| Nur zur Information | F | H | G |
|---|---|---|---|
| beste Variante ohne Gates gegen den besten Zufallsfund: 4 Wochen / 12 Wochen / verschoben | 65 / 66 / 78 % | 16 / 37 / 6 % | 40 / 50 / 24 % |
| Varianten, die A in beiden Zeiträumen schlagen | 0 von 33 | 3 von 39 | 2 von 36 |
| … mit einem Warner zur falschen Zeit schafft das mindestens eine | 44 % | 42 % | 55 % |
| Zusatzfrage: Vorsprung der besten Variante vor A in beiden Zeiträumen, zur falschen Zeit mindestens so groß | 52 % | 25 % | 28 % |

Die 6 % bei H zeigen kein Können: Einfaches Halten käme in derselben Probe auf 5 %.

### Hätten die Proben einen echten Frühwarner gefunden?

**Eine Bremse auf A wahrscheinlich nicht, einen Warner, der allein handelt, nur mit sehr viel Vorwissen.** Das haben wir nachträglich mit 108 erfundenen Warnern gemessen (nur zur Information und nur für Familie H). Jeder lief durch denselben Ablauf wie ein echter: Suche, Gates, alle drei Proben.

Die erfundenen Warner schauen mit Absicht in die Zukunft. Fällt der S&P 500 in den nächsten 40 Handelstagen um 10 %, steht ihr Risikoaufschlag schon heute höher: bei Stufe 1 um 11 %, bei Stufe 2 um 23 %, bei Stufe 3 um 37 % und bei Stufe 4 um 52 %. Dazu kommt zufälliges Auf und Ab wie beim echten.

| Stufe | Fälle | schlagen A in beiden Zeiträumen | bestehen alle drei Proben | bestehen alles, das Siegel dürfte auf | fallen bei der Zusatzfrage auf |
|---|---|---|---|---|---|
| 0, weiß nichts | 60 | 10 | 0 | 0 | 2 |
| 1 | 12 | 7 | 0 | 0 | 3 |
| 2 | 12 | 7 | 7 | 2 | 11 |
| 3 | 12 | 11 | 11 | 10 | 11 |
| 4 | 12 | 12 | 10 | 10 | 12 |

- **Kein falscher Alarm:** Von 60 Warnern ohne Wissen besteht keiner.
- **„Besser als A“ allein beweist nichts:** 10 der 60 Warner ohne Wissen schlagen A trotzdem in beiden Zeiträumen, durch reines Glück.
- **Bestanden haben nur Warner, die allein handeln.** Alle 28, die durch die drei Proben kamen, waren solche Regeln. Bei 13 Warnern mit Vorwissen wählte die Suche eine Bremse auf A, so wie bei F, H und G. Davon kam keiner durch.
- **Warum eine Bremse auf A dort scheitert:** Die Proben vergleichen den Wert über neun Aktienmärkte. A allein kommt auf −3,4 bis −3,6, mit einer perfekten Bremse auf höchstens −2,3 bis −2,7. Selbst die mildeste Probe verlangt je nach Familie rund −1,5 bis −0,8.
- **Der perfekte Warner, vom Prüf-Agenten ausprobiert:** Er warnt nur in den vier großen Einbrüchen 1987, 2000, 2007 und 2020. Beginnt die Warnung spätestens am Hoch, liegt der Calmar 18 bis 23 % (2013–2020) und 38 bis 44 % (1987–2020) über A. Trotzdem fällt er durch alle drei Proben. Als eigene Regel scheitert er an den Gates, mit 1 Verkauf statt 30 und −23 statt −20 % Rücksetzer.
- **Schon Stufe 1 weiß mehr als jeder echte Warner.** Ihr Zusammenhang mit der Bewegung der nächsten 40 Handelstage liegt bei 0,27 bis 0,47 (1 wäre perfekt). Die beste unserer 14 echten Reihen schafft 0,10, zehn zeigen sogar in die falsche Richtung.
- **Stufe 3 und 4 sind dieselben 12 Zufallsreihen,** nur verschieden stark. Es sind also keine 24 unabhängigen Fälle.
- **Die Zusatzfrage ist feiner als die amtlichen Proben.** Gemeint ist die letzte Zeile der Tabelle davor: Ist der Vorsprung vor A größer, als ihn 95 % der verschobenen Warner schaffen? Stufe 2 findet sie in 11 von 12 Fällen, den perfekten Warner auch (0,8 bis 1,7 %), wenn er spätestens am Hoch warnt. Kommt zu ihm das übliche Auf und Ab dazu, erkennt aber auch sie nur 6 von 24. F (52 %), H (25 %) und G (28 %) fallen dort nicht auf. Das ist kein Hinweis auf einen Nutzen, aber auch kein Ausschluss.

Je Probe waren es hier nur 59 Zufallssuchen statt 1.000, sonst hätte die Rechnung fast einen Tag gedauert. „Bestanden“ heißt bei den 4-Wochen-Stücken deshalb: Keine der 59 war mindestens so gut.

**Nachgerechnet:** Der Prüf-Agent hat am 2026-12-30 alle 108 Varianten in beiden Zeiträumen mit eigenem Programm nachgerechnet, nur aus Tageskursen. 207 von 216 Calmar-Zahlen stimmen auf 0,001, neun weichen bis 2,4 % ab (Rundung genau an einer Grenze). Das Programm liegt nicht im Repo, sondern auf Olivers PC (`trading212-daten/pruefungen/pr-suche-3/`). Der Test auf Blick in die Zukunft ist bei allen 108 Varianten bestanden.

## Datenlücken

**Marktbreite**
- **Es fehlen vor allem die Verlierer.** 763 Firmen waren zwischen Mitte 1997 und Ende 2020 im S&P 500. Für 523 davon haben wir Kurse: 420 aus dem Kerzen-Archiv, 103 frühere Mitglieder neu geholt (nur bis Ende 2020). 209 kennt Yahoo nicht mehr, meist wurden sie gekauft oder gingen pleite. Bei 31 gehört das Kürzel inzwischen einer anderen Firma.
- **Die Breite sieht deshalb eher zu gesund aus,** in den ersten Jahren um geschätzt 3 bis 4 Punkte. Das spricht vermutlich eher gegen den Warner als für ihn. Sicher ist das nicht.
- **Die Mitgliederliste selbst hat Lücken vor 2007.** Für 1999 nennt sie nur 403 von 500 Firmen. Bei 66 Firmen mit Kursen fehlt der Tag der Aufnahme, sie zählen dann von Anfang an. Mindestens drei zählen dadurch vermutlich zu früh (First Solar, Consol, Federated).
- **Am Urteil ändert die Liste nichts.** Wir haben die Suche mit drei absichtlich anderen Listen wiederholt, von „nur heutige Mitglieder“ bis „alle 523 Firmen immer“. Der Anteil über dem 200-Tage-Durchschnitt ändert sich dadurch im Mittel um höchstens rund 2 Punkte. Die gewählte Regel bleibt ab 1999 jedes Mal schlechter als A, höchstens eine der 33 Varianten schlägt A in beiden Zeiträumen, und 59 bis 80 % der Zufallssuchen finden etwas mindestens so Gutes wie die beste Variante.
- Wie viele Firmen je Jahr Kurse haben und warum wir ab 1999 rechnen, steht unten bei „Methode, vorab festgelegt“.

**Kreditklima:** FRED veröffentlicht erst am Folgetag. Gerechnet ist mit zwei Handelstagen Verzug. Lücken gibt es nur an Feiertagen. FRED zeigt den heutigen Stand der Reihen. Nachträglich korrigiert wurde nichts: Die Fassungen vom Januar 2016 und vom Januar 2021 haben dieselben Werte.

**Angst-Kurve:** VIX3M gibt es erst ab dem 17.7.2006. Vorher steht dort ein Ersatz: 65 + 0,29 × (100 × VIX / 63-Tage-Durchschnitt des VIX), angepasst an 2006 bis 2012 (Gleichlauf 0,79). Die ersten Jahre von VIX und VIX3M hat die Börse unseres Wissens erst später zurückgerechnet. Damals konnte sie also niemand sehen (nicht nachgeprüft).

## Fallen für die Nächsten

1. **19 Kürzel früherer S&P-500-Firmen gehören heute einer anderen Firma** (z. B. SUN, GENZ, KG, BEAM). Yahoo liefert unter ihnen fremde Kurse. Sie sind in `sim/suche/breite.py` gesperrt (Liste `FREMD`). Weitere 14 gehörten nacheinander zwei Firmen (z. B. T, DD, CB). Dort zählen die Kurse nur für die Firma, zu der sie gehören (Liste `SONDER`). Geprüft haben wir dafür alle 132 früheren Mitglieder mit Kursen: Firmenname und erster Handelstag bei Yahoo gegen die Mitgliederliste. Die Aktien-Suche hat dafür eine eigene Liste und eigene Filter (`FREMD` in `sim/aktien/daten.py`). Abgeglichen: Keines der sieben Kürzel dort verfälscht die Marktbreite. Ob die Filter dort umgekehrt alle 19 abfangen, ist nicht geprüft.
2. **Das Kerzen-Archiv enthält nur die heutigen Mitglieder** (Tageskerzen für 526 Titel). Seit dem 2026-12-29 steht das auch so in `betrieb.md`.
3. **Viele gute Varianten können ein und derselbe Treffer sein.** Der größte Rücksetzer von A 2013–2020 ist Corona (−15,6 %), der zweitgrößte lief von April 2015 bis Juni 2016 (−13,4 %). Wer Corona mildert, landet deshalb fast immer bei −13,4 %, so 16 der 108 Varianten. Darum bestehen bei G gleich 8 von 20 die Gates, und die Nachbarn sehen gut aus. Ein breites gutes Gebiet ist das nicht.
4. **Warner im Zufallsmarkt neu rechnen, nicht zerschneiden.** Klebt man fertige Reihen wie den Risikoaufschlag stückweise zusammen, entstehen an den Nähten Sprünge, die es nie gab. Deshalb ziehen wir die Tagesänderungen und bauen die Reihe daraus neu auf.

## Ehrliche Grenzen

1. **Wenige Ereignisse.** Seit 1987 gab es nur eine Handvoll großer Abstürze. So lässt sich ein Frühwarner weder sicher beweisen noch sicher ausschließen.
2. **Ein nützlicher Frühwarner kann uns entgangen sein,** vor allem als Bremse auf A (siehe oben, erfundene Warner).
3. **Gerechnet sind nur einfache Bauarten:** bei Warnung alles verkaufen, nichts oder die Hälfte vom Soll. Nicht gerechnet ist zum Beispiel eine Bremse, die mit der Stärke der Warnung wächst.
4. **Die Ideen stammen aus dem Rückblick.** Alle drei sind bekannt, weil sie bei früheren Abstürzen gut aussahen. Trotzdem hat keine bestanden.
5. **Nicht enthalten:** Steuern und Zinsen auf Bargeld, wie in Suche 1 und 2.

## Was offen ist

- **Die Siegel von F, G und H sind zu.** Wer mit Breite, Krediten, Zinskurve oder VIX weitersucht, meldet eine neue Familie an.
- **Neu in `suchregeln.md`:** Wer wieder eine Bremse auf A sucht, legt die Zusatzfrage vorab als Probe fest. Sie misst direkt, worum es geht, und erkennt schwächere Warner als die drei amtlichen Proben. Außerdem prüft jede neue Familie vorher, ob eine erfundene gute Fassung ihrer Idee überhaupt bestehen könnte.
- **Gegenrechnung:** nicht nötig, es gibt keinen Kandidaten.
- **Nur eine Idee, nicht gerechnet:** Nach schwacher Breite stieg der Nasdaq überdurchschnittlich. Man könnte sie als Kaufsignal statt als Warnung nutzen. Das hieße mehr Risiko mitten im Absturz, und wir haben die Zahlen bis 2020 schon gesehen. Es wäre eine neue Familie.

## Befehle

```
python -m sim.suche daten                      Reihen abrufen (neu dabei: ^VIX3M, BAA10Y, T10Y3M)
python -m sim.suche.breite                     Kurse früherer S&P-500-Mitglieder holen, Abdeckung je Jahr
python -m sim.suche suche marktbreite          Varianten rechnen (auch: kreditklima, angstkurve)
python -m sim.suche pruefen marktbreite        Gates, Kandidat wählen
python -m sim.suche zufall marktbreite --n 1000 [--zusatzprobe | --verschiebung | --vertauschung]
python -m sim.suche bericht marktbreite        alle Tabellen zu einer Familie, auch alle Varianten einzeln
python -m sim.suche.eichung                    erfundene Warner durch den ganzen Ablauf (nur Information)
python tests/test_suche3.py [--gruendlich]     Prüfungen: schnell gut eine Minute, gründlich 13 Minuten
```

Neu in `sim/suche/`: `breite.py` (Marktbreite aus Einzelaktien), `warner.py` (Kennzahlen, wann ist was bekannt, Zufallsproben), `runde3.py` (Vergleich mit A), `eichung.py` und die drei Familien. An den Familien A bis E hat sich nichts geändert: Ihre Zufallsmärkte sind bitgenau dieselben (`tests/test_suche3.py`), und die Suchen zu A und D haben vor und nach dem Umbau dieselben Zahlen ergeben.

## Methode, vorab festgelegt (29.12.2026, Commit `fb9a4ee`)

**Frage:** Alle bisherigen Taktiken sehen nur den Kurs. Kandidat A verliert bei langen Abstürzen wie 2000 bis 2002 viel. Warnt eine andere Informationsquelle früher, und bringt das einen echten Vorteil gegenüber A?

**Drei Familien, jede eigens gezählt.** Gehandelt wird wie bei A nur SXRV.DE, der Rest ist bar. Kosten 0,1 % je Rundreise, Handelsschwelle 10 Punkte.

| Familie | Regeln (eine Warnung heißt …) | gewertet ab | Varianten |
|---|---|---|---|
| F Marktbreite | weniger als 40, 50, 60 oder 70 % der S&P-500-Mitglieder über ihrem 200-Tage-Durchschnitt · weniger als 30, 40, 50 oder 60 % über dem 50-Tage-Durchschnitt (Mittel aus 10 Tagen) · neue 52-Wochen-Hochs minus Tiefs unter −2, 0 oder 2 % der Mitglieder (Mittel aus 10 Tagen) | 4.1.1999 | 11 Regeln × 3 = 33 |
| H Kreditklima | Risikoaufschlag von Firmenanleihen (BAA10Y) mehr als 0 oder 5 % über seinem Durchschnitt aus 50, 100 oder 200 Tagen · mehr als 20, 30, 40 oder 50 % über seinem 12-Monats-Tief · Zinskurve (T10Y3M) in den letzten 6, 12 oder 24 Monaten einmal unter 0 | 2.2.1987 | 13 × 3 = 39 |
| G Angst-Kurve | VIX/VIX3M über 0,95, 1,00 oder 1,05 (Tageswert oder 5-Tage-Mittel) · VIX mehr als 10, 25 oder 50 % über seinem 126-Tage-Durchschnitt · VIX unter 90, 100 oder 110 % der tatsächlichen Schwankung aus 20 Tagen | 1.8.1990 | 12 × 3 = 36 |

„× 3“ heißt: jede Regel **allein** (bei Warnung alles verkaufen, sonst ganz investiert) und als **Bremse auf A** (bei Warnung bleibt vom Soll nichts oder die Hälfte).

**Wann ein Wert zählt:** Marktbreite und VIX sind nach US-Schluss bekannt und zählen an der nächsten Xetra-Eröffnung. FRED veröffentlicht erst am Folgetag, dort vergehen zwei Handelstage. VIX3M gibt es erst ab Juli 2006. Davor steht ein Ersatz, der nur den VIX kennt und an 2006 bis 2012 angepasst ist.

**Lernen, Prüfen, Siegel** wie in `suchregeln.md`. Gelernt wird auf denselben neun Aktienmärkten wie bei A, mit derselben Bewertungsformel und derselben Auswahlregel (`wertung.py`, `suche.py`, unverändert).

**„Besser als A“** heißt: höherer Calmar als A 2013–2020 (SXRV.DE) **und** in der längsten Zeit, die der Warner hergibt (Nasdaq in Euro aus Indexdaten, A über genau dieselben Tage).

**Zufallsproben, je mindestens 1.000 Suchen, alle drei müssen bestanden sein:**
1. 4-Wochen-Stücke, höchstens 1 %.
2. 12-Wochen-Stücke, höchstens 5 %.
3. Verschiebe-Probe, höchstens 5 %: Kurse echt, Warner echt, aber im Kreis um ein Jahr oder mehr gegeneinander verschoben. Der Warner warnt dann genau so oft und so lange, nur zur falschen Zeit.

Nur zur Information: der Warner in Zweijahres-Stücken vertauscht.

**Siegel:** wird nur geöffnet, wenn alle sechs Gates und alle drei Zufallsproben bestanden sind und die Regel besser als A ist. Der eine Blick wäre sonst verschenkt.

**Vierte Familie (Kombination):** nur, wenn mindestens zwei Familien einzeln alle drei Zufallsproben bestehen, dann eigens angemeldet.

**Ab wann genug Aktien Kurse haben (Familie F).** Vor allem gekaufte und pleitegegangene Firmen fehlen bei Yahoo.
- *Fehler geschätzt:* Unter den Firmen mit Kursen liegt die Breite der heutigen Mitglieder im Mittel 10 Punkte höher als die der später ausgeschiedenen. Dieser Unterschied mal der fehlende Anteil ergibt je Tag den geschätzten Fehler.
- *Grenze:* Gewertet wird ab dem ersten Jahr mit höchstens 5 Punkten Fehler, dem halben Abstand zwischen zwei Grenzen der Regeln. 1998 waren es 5,8, 1999 nur 4,3. Also **ab 1999**. Danach liegt der Fehler bei 1 bis 5 Punkten, nur 2012 knapp darüber (5,4).
- *Das ist eine Abwägung:* 1999 bis 2002 haben nur 44 bis 49 % der Mitglieder Kurse. Mit einer Grenze von 50 % finge die Suche erst 2003 an und sähe den Absturz 2000 bis 2002 nie, um den es gerade geht. **Deshalb eine Gegenprobe:** Ein Fund, der nicht auch ab 2003 (mehr als 50 %) und ab 2008 (mehr als 60 %) besser als A ist, gilt als unsicher und wird nicht empfohlen.

| Jahr | in der Liste | mit Kursen | Anteil von 500 | geschätzter Fehler |
|---|---|---|---|---|
| 1998 | 396 | 207 | 41 % | 5,8 Punkte |
| 1999 | 403 | 219 | 44 % | 4,3 |
| 2000 | 410 | 228 | 46 % | 4,3 |
| 2001 | 419 | 237 | 47 % | 3,1 |
| 2002 | 428 | 247 | 49 % | 3,8 |
| 2003 | 438 | 258 | 52 % | 4,1 |
| 2005 | 448 | 269 | 54 % | 2,8 |
| 2007 | 464 | 292 | 58 % | 4,6 |
| 2008 | 473 | 306 | 61 % | 1,6 |
| 2010 | 491 | 336 | 67 % | 2,8 |
| 2012 | 492 | 355 | 71 % | 5,4 |
| 2015 | 496 | 387 | 77 % | 4,3 |
| 2018 | 502 | 435 | 87 % | 2,2 |
| 2020 | 504 | 456 | 91 % | 1,3 |

**Was wir schon vorher wussten:** Alle Ideen stammen aus bekannten Büchern und Artikeln, und die kannten die Abstürze 2000 und 2008 schon. Ein gutes Ergebnis auf „Lernen“ ist deshalb weniger wert, als es aussieht.
