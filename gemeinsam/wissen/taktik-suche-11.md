# Taktik-Suche 11: Dollar-Absicherung (Zusatz zu A)

Stand: 2027-01-01 · Oliver · Werkzeug: `sim/suche/runde11.py`, Daten: `sim/suche/waehrung.py` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Vorgänger: `taktik-suche-1.md` (dort steht, was Kandidat A genau macht)

## Kurzfassung

**Frage:** Kandidat A, unsere beste Taktik, kauft den Nasdaq-100 als ETF in Euro (SXRV.DE). Darin steckt auch der Dollar: Fällt er gegen den Euro, verliert der ETF, auch wenn der Nasdaq stillsteht. Denselben Index gibt es auch **abgesichert**, also ohne die Bewegung des Dollars (iShares NASDAQ 100 EUR Hedged, IE00BYVQ9F29, bei Trading 212 `NQSEd_EQ`). Die Idee: Das Auf und Ab des Dollars bringt im Mittel keinen Lohn, und Wechselkurse laufen oft lange in eine Richtung. Wird A besser, wenn er in den abgesicherten ETF wechselt, solange der Euro steigt?

**Antwort: Nein.** Mit unserer üblichen Gebühr von 0,1 % war A mit dem Wechsel 2013–2020 etwas schlechter als ohne. In der langen Zeit ab 1972 lag er vorn, aber nicht weit genug, um Zufall auszuschließen. A bleibt, wie es ist. Das Siegel (die zurückgehaltenen Kurse ab 2021) bleibt zu.

| Ø Monat / größter Rücksetzer / Calmar, in Euro, nach 0,1 % Gebühr für Kauf und Verkauf zusammen | 2013–2020, SXRV.DE | 1972–2020, Nachbau |
|---|---|---|
| **Kandidat:** A, abgesichert je nach Trend des Euro | 1,06 % / −16,4 % / 0,82 | 0,89 % / −27,2 % / 0,41 |
| **A unverändert** | 1,08 % / −15,6 % / 0,88 | 0,83 % / −30,8 % / 0,34 |
| A, immer abgesichert | 0,93 % / −13,7 % / 0,86 | 0,75 % / −28,6 % / 0,33 |
| A, immer zur Hälfte abgesichert | 1,02 % / −15,7 % / 0,83 | 0,81 % / −26,8 % / 0,38 |
| Nasdaq halten | 1,79 % / −28,4 % / 0,84 | 0,91 % / −83,1 % / 0,14 |
| Nasdaq abgesichert halten | 1,57 % / −28,7 % / 0,72 | 0,89 % / −83,1 % / 0,14 |

*Kandidat* = je ein Drittel der Position liegt im abgesicherten ETF, wenn der Kurs „Dollar je Euro“ über seinem Durchschnitt der letzten 50, 150 und 200 Tage liegt. Diese Regel stand fest, bevor gerechnet wurde. Wie viel Nasdaq A hält, ändert sie nicht. *Größter Rücksetzer* = tiefster Fall vom letzten Höchststand. *Calmar* = Jahresrendite geteilt durch größten Rücksetzer, höher ist besser. *Nachbau* = Nasdaq in DM und Euro aus Indexdaten, für die Zeit vor dem ETF. *Bei gleicher Schwankung* = so umgerechnet, dass beide Konten täglich gleich stark schwanken.

**Warum nicht?**
1. **Der Vorsprung kann Zufall sein.** Wir haben Dollarkurse gewürfelt, die keine langen Trends haben. In 46 von 100 schnitt die Regel mindestens so gut ab wie beim echten Dollar, erlaubt war 1.
2. **Mit 0,1 % Gebühr kostete das Umschichten 2013–2020 mehr, als das Absichern brachte.** Mit zwei ETFs werden aus 27 Käufen und Verkäufen im Jahr 87. Das kostete 0,09 Punkte im Monat, das Absichern zur richtigen Zeit brachte nur 0,06. Die 0,1 % für Kauf und Verkauf zusammen sind unsere übliche Annahme. Gemessen haben wir an SXRV.DE bisher 0,026 % (an einem ruhigen Tag, am abgesicherten ETF noch gar nicht). Damit läge der Kandidat 2013–2020 knapp vorn: Calmar 0,95 gegen 0,91, im Monat 4 € mehr bei 10.000 €. Grund 1 bliebe: So gut ist die Regel auch dann in 7 von 100 gewürfelten Dollarkursen.
3. **Ob der Dollar noch in langen Trends läuft, ist offen.** Bis 1994 spricht viel dafür. Was danach kam, kann Zufall sein, und 2013–2020 war fast nichts zu sehen.
4. **Mehr als die Hälfte des Vorsprungs in der langen Zeit bekommt auch, wer stur immer die Hälfte absichert** (Calmar 0,38, Kandidat 0,41, A 0,34; mit 0,026 % Gebühr ist es gut ein Viertel). Mit weniger Dollar im Depot schwankt das Konto eben etwas weniger. Mehr Geld bringt die sture Hälfte nicht: 0,81 statt 0,83 % im Monat.

**Wie sicher ist das Nein?** Es heißt „nicht belegt“, nicht „widerlegt“. 2013–2020 entscheidet die Gebühr: Unter rund 0,05 % liegt der Kandidat vorn, darüber A. In der langen Zeit liegt der Kandidat immer vorn. So weit vorn lag er dort aber auch in 8 von 100 gewürfelten Dollarkursen mit 4-Wochen-Stücken (erlaubt war 1) und in 21 von 100 mit 12-Wochen-Stücken (erlaubt waren 5, beides nachträglich gerechnet). Einen kleinen echten Vorteil hätten unsere Proben fast nie erkannt: Auch wenn der Dollar so stark in Trends liefe, wie es die Fachliteratur für einen mittleren Markt angibt, käme die Regel nur in 2 von 100 Fällen durch alle Prüfungen. Groß wäre so ein Vorteil nicht: Schwanken beide Konten gleich stark, brächte er rund 0,10 Punkte im Monat (10 € bei 10.000 €), mit 0,026 % Gebühr rund 0,14. Stur immer die Hälfte abzusichern brächte dort auch 0,10.

**Empfehlung:** Nichts einbauen und auf diesen Kursen nicht nach weiteren Währungsregeln suchen. Wer das Thema noch einmal anfasst, misst zuerst den Spread des abgesicherten ETFs (NQSE.DE), so wie am 30.12. bei SXRV.DE.

## Drei Fragen in Alltagssprache

**Wie viel von A ist eigentlich Dollar? Rund ein Fünftel der Schwankung, aber fast nichts vom Gewinn.** 1985–2012 kostete der Dollar A 0,06 Punkte im Monat, 2013–2020 brachte er 0,04. Bei 10.000 € sind das 6 € weniger und 4 € mehr im Monat.

| Was vom Dollar kommt (A unverändert) | 1985–2012 | 2013–2020 |
|---|---|---|
| Anteil am Gewinn | −8 % | 3 % |
| Punkte im Monat | −0,06 | +0,04 |
| Anteil an der Schwankung | 24 % | 18 % |

**Soll der Bot dann immer den abgesicherten ETF kaufen? Nein, das wäre kein Fortschritt.** Der größte Rücksetzer wird etwas kleiner (−13,7 statt −15,6 %), der Gewinn aber auch (0,93 statt 1,08 % im Monat). Der Calmar ist fast gleich: 0,86 gegen 0,88, in der langen Zeit 0,33 gegen 0,34. Absichern ist nämlich nicht umsonst. Man zahlt den Zinsunterschied zwischen den USA und Deutschland und höhere Gebühren, 2013–2020 zusammen im Mittel 1,6 % im Jahr. Immer halb und halb ist auch nicht klar besser: 0,83 gegen 0,88, in der langen Zeit 0,38 gegen 0,34.

**Hätte es seit 2021 geholfen?** Das haben wir absichtlich nicht gerechnet. Wie der Dollar seitdem ungefähr lief, ist ohnehin bekannt, und ein paar gute oder schlechte Jahre wären kein Beleg. Ohne Ja bis 2020 bleibt das Siegel zu.

## Hatte der Dollar lange Trends?

| Die Regel allein auf dem Dollar, ohne Nasdaq | 1972–2020 | 1972–1994 | 1995–2020 | 2013–2020 |
|---|---|---|---|---|
| Sharpe-Zahl | 0,56 | 0,73 | 0,40 | 0,23 |
| in Welten ohne lange Trends | 0,24 | 0,28 | 0,20 | 0,18 |
| so viele davon sind mindestens so gut | 1,5 % | 1,8 % | 15 % | 43 % |

*Sharpe-Zahl* = Ertrag geteilt durch Schwankung im Jahr. Hier ist die Regel allein gemessen, als Wette auf Euro oder Dollar, vor Kosten. In der Literatur sind es rund 0,4 je Markt. *Welten ohne lange Trends* = 1.000 neu gewürfelte Dollarkurse, siehe Probe 2.
- **Bis 1994 wahrscheinlich ja, danach ist es offen.** Bis 1994 waren nur 1,8 % der gewürfelten Kurse so gut, 1995–2020 sind es 15 %, 2013–2020 43 %. Das passt zu zwei Arbeiten, nach denen diese Gewinne bei den großen Währungen seit Anfang bis Mitte der 1990er-Jahre weg sind (Quellen unten).
- **In anderen Währungen hilft die Regel auch nicht.** Verglichen ist mit „immer derselbe mittlere Anteil abgesichert“:

| Dieselbe Regel, ohne Zinsen | seit | im Mittel abgesichert | Calmar | immer derselbe Anteil | Vorsprung bis 1994 | ab 1995 | ganze Zeit | Zufall (falsche Zeit) |
|---|---|---|---|---|---|---|---|---|
| Pfund, FTSE | 1985 | 51 % | 0,07 | 0,10 | +0,06 | −0,12 | −0,08 | 56 % |
| Yen, Nikkei | 1972 | 49 % | 0,26 | 0,29 | +0,10 | −0,04 | +0,03 | 0,3 % |
| Franken, SMI | 1992 | 44 % | 0,20 | 0,23 | −0,03 | −0,06 | −0,05 | 22 % |
| Dollar, Nasdaq | 1972 | 53 % | 0,42 | 0,44 | +0,07 | −0,01 | +0,03 | unter 0,1 % |

1995–2020 lag die Regel in allen vier Fällen hinter dem festen Anteil (*Vorsprung* in Punkten im Monat bei gleicher Schwankung). Bei Yen und Dollar stimmte der Zeitpunkt über die ganze Zeit zwar besser als durch Zufall. Nach den Kosten fürs Umschichten blieben davon aber nur 0,03 Punkte im Monat, und der Calmar war in allen vier Fällen kleiner.

## Bedingungen, vorab festgelegt

*Gates* = die sechs Mindestanforderungen aus `suchregeln.md`. „Halten“ ist hier das beste von dreien: normal, abgesichert, je zur Hälfte. *Probe 1* = So oft wäre dasselbe Absicherungs-Muster zur falschen Zeit mindestens so gut gewesen. *Probe 2* = So oft wäre die Regel in neu gewürfelten Dollarkursen ohne lange Trends mindestens so gut gewesen.

| Vorab verlangt | Ergebnis | erfüllt |
|---|---|---|
| höherer Calmar als A, 2013–2020 und 1972–2020 | 0,82 gegen 0,88 und 0,41 gegen 0,34 | **nein** |
| auch bei doppelten Kosten | 0,67 gegen 0,85 und 0,36 gegen 0,29 | **nein** |
| mehr Ø Monat als A mit halbem Einsatz, bei gleichem größten Rücksetzer, beide Zeiträume | 0,52 gegen 0,56 und 0,51 gegen 0,44 % | **nein** |
| alle sechs Gates 2013–2020 | Calmar 0,82, bei doppelten Kosten 0,67, Halten 0,84. Gerissen: Calmar, doppelte Kosten | **nein** |
| Probe 1, falsche Zeit: höchstens 5 % | 6,0 % (A unverändert 1,7 %, Halten 96 %) | **nein** |
| Probe 2, Dollar ohne lange Trends, Kandidat: höchstens 1 % (4 Wochen) und 5 % (12 Wochen) | 46 % und 67 % (A unverändert 35 % und 58 %, Halten 99 % und 99 %) | **nein** |
| Probe 2 für die beste der 20 | 16 % und 35 % | **nein** |
| mindestens 10 der anderen 19 beim Calmar in beiden Zeiträumen vor A | 9 von 19 | **nein** |

**Keine der acht ist erfüllt.** Gemessen werden die Proben am Vorsprung vor A bei gleicher Schwankung über die ganze Zeit. Liegt er in einem der zwei Zeiträume unter null, zählt dieser. Beim Kandidaten ist das 2013–2020 mit −0,02 Punkten im Monat.

| So oft wäre der Zufall mindestens so gut (Maß: Vorsprung über die ganze Zeit) | Probe 1, falsche Zeit | Probe 2, 4 Wochen | Probe 2, 12 Wochen |
|---|---|---|---|
| Kandidat | 6,0 % | 46 % | 67 % |
| beste der 20 | 0,4 % | 16 % | 35 % |
| immer zur Hälfte | 4,1 % | 43 % | 65 % |
| immer abgesichert | 52 % | 82 % | 90 % |
| A | 1,7 % | 35 % | 58 % |
| Halten | 96 % | 99 % | 99 % |
| Kandidat, gemessen am Vorsprung im schlechteren Zeitraum | 6,0 % | 46 % | 67 % |
| beste der 20, gemessen am Vorsprung im schlechteren Zeitraum | 1,4 % | 28 % | 49 % |
| Kandidat, gemessen am Calmar | 27 % | 60 % | 77 % |
| beste der 20, gemessen am Calmar | 17 % | 50 % | 69 % |

- **Warum schneidet A in Probe 1 so gut ab?** Absichern zur falschen Zeit bringt bei gleicher Schwankung fast immer weniger, zumindest in einem der zwei Zeiträume. Darum schlägt schon A, das nie absichert, 98 % der verschobenen Muster. Die 6,0 % des Kandidaten sind also kein Zeichen von Können.
- **Die beste der 20 besteht Probe 1, aber nicht Probe 2.** In jeder sechsten Welt ohne lange Trends (16 %) ist eine der 20 mindestens so gut wie die beste echte.
- **Auch die lange Zeit allein hätte Probe 2 nicht bestanden** (nachträglich gerechnet, entscheidet nichts). Zur falschen Zeit wäre der Vorsprung dort zwar fast nie so groß gewesen. In gewürfelten Kursen, die nur noch kurze Trends haben, kommt er aber zu oft vor:

| Jeder Zeitraum für sich: So oft wäre der Zufall mindestens so gut | 1972–2012 | 2013–2020 | 1972–2020 |
|---|---|---|---|
| Vorsprung des Kandidaten, Punkte im Monat | +0,15 | −0,02 | +0,12 |
| Kandidat, falsche Zeit | unter 0,1 % | 11 % | unter 0,1 % |
| Kandidat, Dollar ohne lange Trends, 4 und 12 Wochen | 6,7 % und 12 % | 53 % und 72 % | 8,1 % und 21 % |
| beste der 20, falsche Zeit | 0,3 % | 15 % | 0,4 % |
| beste der 20, Dollar ohne lange Trends, 4 und 12 Wochen | 19 % und 26 % | 56 % und 77 % | 20 % und 39 % |

| Vorsprung vor A bei gleicher Schwankung, Punkte im Monat | 1972–1994 | 1995–2020 | 1972–2012 | 2013–2020, ETF |
|---|---|---|---|---|
| Kandidat | +0,16 | +0,12 | +0,15 | −0,02 |
| immer abgesichert | +0,03 | +0,05 | +0,04 | −0,14 |
| immer zur Hälfte | +0,08 | +0,09 | +0,09 | −0,02 |
| alle 20, Mitte | +0,11 | +0,11 | +0,12 | +0,01 |

- **Was die Regel selbst beiträgt,** ist ihr Abstand zu „immer zur Hälfte“: 1972–1994 0,08 Punkte im Monat, 1995–2020 0,03, beim ETF 2013–2020 nichts (mit 0,1 % Gebühr, mit 0,026 % wären es 0,12, 0,08 und 0,06).

| 2013–2020, SXRV.DE | Kandidat | A | immer abgesichert | immer zur Hälfte |
|---|---|---|---|---|
| Calmar bei doppelten Kosten | 0,67 | 0,85 | 0,82 | 0,79 |
| Calmar, Handel zum Schluss desselben Tages | 0,60 | 0,69 | 0,65 | 0,71 |
| Calmar, Handel einen Tag später | 0,48 | 0,58 | 0,59 | 0,62 |
| Calmar, wenn von Februar bis April 2020 dasselbe gilt wie bei A | 0,82 | 0,88 |  |  |
| Startmonate mit Calmar über Halten, von 85 | 34 | 22 |  |  |
| Startmonate mit Calmar über A, von 85 | 49 |  |  |  |
| Nachbarn mit Calmar über Halten | 3 von 11 | 3 von 8 |  |  |
| Käufe und Verkäufe im Jahr | 87 | 27 | 27 | 46 |
| Ø Monat bei gleichem größten Rücksetzer wie A mit halbem Einsatz | 0,52 % | 0,56 % | 0,53 % | 0,51 % |

- **Startmonate:** In 49 von 85 lag der Kandidat vor A, in 36 dahinter. Das ist fast ein Münzwurf. „Halten“ ist auch hier das beste von dreien. Gegen den normalen ETF allein kommt A wie in den anderen Berichten auf 24.
- **Nachbarn** sind beim Kandidaten elf: die acht von A und drei der Absicherung (andere Durchschnitte, Kurs mit Zins).
- **Februar bis April 2020** spielt hier keine Rolle. Am tiefsten fiel der Kandidat von April 2015 bis Juni 2016. Der Euro pendelte damals ohne Richtung, und die Regel schichtete oft um. In dieser Zeit ist der abgesicherte ETF nur gerechnet.

## Alle 20 Varianten

Calmar 2013–2020 (A 0,88) / 1972–2020 (A 0,34) · Vorsprung vor A in Punkten im Monat 1972–2012 / 2013–2020 · Probe 2 mit 4-Wochen-Stücken (erlaubt 1 %). Ausgewählt wurde nichts, der Kandidat stand vorher fest.

| Abgesichert, solange der Euro … | Kassakurs | Kurs mit Zins |
|---|---|---|
| Drittel: über dem Durchschnitt von 50, 150 und 200 Tagen | 0,82 / 0,41 · +0,15 / −0,02 · 46 % | 0,85 / 0,41 · +0,13 / +0,01 · 8,2 % |
| über dem Durchschnitt von 50 Tagen | 0,62 / 0,38 · +0,14 / −0,14 · 74 % | 0,59 / 0,39 · +0,14 / −0,14 · 77 % |
| über dem Durchschnitt von 100 Tagen | 0,61 / 0,43 · +0,14 / −0,08 · 62 % | 0,61 / 0,43 · +0,11 / −0,07 · 60 % |
| über dem Durchschnitt von 150 Tagen | 0,91 / 0,46 · +0,15 / 0,00 · 4,7 % | 0,95 / 0,45 · +0,10 / +0,06 · 12 % |
| über dem Durchschnitt von 200 Tagen | 0,96 / 0,45 · +0,12 / +0,03 · 8,5 % | 0,90 / 0,44 · +0,11 / +0,03 · 12 % |
| über dem Durchschnitt von 250 Tagen | 0,93 / 0,46 · +0,13 / +0,03 · 6,9 % | 0,91 / 0,44 · +0,12 / +0,04 · 8,9 % |
| höher als vor 3 Monaten | 0,68 / 0,44 · +0,12 / −0,11 · 66 % | 0,79 / 0,44 · +0,10 / −0,01 · 28 % |
| höher als vor 6 Monaten | 0,84 / 0,45 · +0,11 / +0,01 · 8,8 % | 0,96 / 0,44 · +0,08 / +0,07 · 13 % |
| höher als vor 12 Monaten | 0,84 / 0,42 · +0,05 / −0,03 · 44 % | 0,92 / 0,44 · +0,05 / +0,03 · 21 % |
| Drittel: höher als vor 3, 6 und 12 Monaten | 0,82 / 0,47 · +0,12 / −0,04 · 52 % | 0,94 / 0,45 · +0,10 / +0,04 · 9,8 % |

- **9 der anderen 19 liegen beim Calmar in beiden Zeiträumen vor A,** verlangt waren 10. Auch 10 hießen wenig: In Welten ohne lange Trends schaffen das 39 % (4-Wochen-Stücke) und 56 % (12-Wochen-Stücke).
- **Beim ETF liefen langsame Regeln besser als schnelle:** Die mit 50 und 100 Tagen und mit 3 Monaten lagen alle klar hinter A, die mit 150 bis 250 Tagen alle davor.
- **Offene Spur: keine.** So hieße nach der Anmeldung eine andere Variante, die alle Bedingungen 1 bis 4 erfüllt. Vier kommen nahe heran, ihnen fehlt nur Probe 2, die aber deutlich:

| Alles erfüllt außer Probe 2 | Calmar 2013–2020 / 1972–2020 | Ø Monat bei gleichem größten Rücksetzer wie A mit halbem Einsatz | Probe 1 | Probe 2, 4 und 12 Wochen |
|---|---|---|---|---|
| über dem Durchschnitt von 200 Tagen, Kassakurs | 0,96 / 0,45 | 0,59 und 0,54 % | 0,2 % | 8,5 % und 17 % |
| über dem Durchschnitt von 250 Tagen, Kassakurs | 0,93 / 0,46 | 0,57 und 0,54 % | 0,1 % | 6,9 % und 14 % |
| höher als vor 6 Monaten, Kurs mit Zins | 0,96 / 0,44 | 0,61 und 0,53 % | 0,6 % | 13 % und 20 % |
| höher als vor 12 Monaten, Kurs mit Zins | 0,92 / 0,44 | 0,58 und 0,54 % | 3,1 % | 21 % und 28 % |
| A unverändert | 0,88 / 0,34 | 0,56 und 0,44 % |  |  |

  Dürfen beide so tief fallen wie A mit halbem Einsatz, hätte 2013–2020 auch die beste davon nicht mehr als 0,05 Punkte im Monat gebracht (5 € bei 10.000 €). Mit ganzem Einsatz sind es 0,09 Punkte (9 €). Wer sie weiter verfolgen will, braucht neue Jahre, nicht dieselben Kurse noch einmal.

## Was Umschichten und Absichern ausmachen

| Unterschied zwischen Kandidat und A, Punkte im Monat | 2013–2020, SXRV.DE | 1972–2020, Nachbau |
|---|---|---|
| nur umschichten, zwischen zwei gleichen normalen ETFs | −0,09 | −0,05 |
| das Absichern dazu | +0,06 | +0,11 |
| zusammen | −0,02 | +0,06 |

Für die erste Zeile liegt zweimal derselbe normale ETF im Depot, umgeschichtet wird wie beim Kandidaten (Werte gerundet). In der langen Zeit brachte das Absichern mehr, als das Umschichten kostete, beim ETF nicht. Mit 0,026 % Gebühr kostet das Umschichten 2013–2020 nur 0,02 Punkte, das Absichern bringt weiter 0,06.

| Zum Nachschlagen (Ø Monat / größter Rücksetzer / Calmar) | 2013–2020, SXRV.DE | 1972–2020, Nachbau |
|---|---|---|
| A je zur Hälfte in zwei gleichen, beide normal: Was ändern Schwelle und Umschichten allein? | 1,08 % / −17,3 % / 0,80 | 0,85 % / −29,7 % / 0,36 |
| Kandidat mit zwei gleichen, beide normal: Was ändern Schwelle und Umschichten allein? | 0,99 % / −15,6 % / 0,81 | 0,78 % / −34,3 % / 0,29 |
| Kandidat mit Aufschlag 0,2 statt 0,4 % im Jahr | 1,07 % / −16,4 % / 0,83 | 0,90 % / −27,1 % / 0,42 |
| Kandidat mit Aufschlag 0,8 statt 0,4 % im Jahr | 1,05 % / −16,5 % / 0,81 | 0,88 % / −27,2 % / 0,41 |
| ab 1975: Kandidat |  | 0,96 % / −27,2 % / 0,45 |
| ab 1975: A |  | 0,89 % / −30,8 % / 0,36 |

- **Schwelle:** Schon die Aufteilung auf zwei gleiche ETFs ändert etwas, weil jeder seine eigene Schwelle von 10 Punkten hat. Der Calmar von A sinkt dadurch 2013–2020 von 0,88 auf 0,80 und steigt 1972–2020 von 0,34 auf 0,36. Unterschiede in dieser Größe sind also Rauschen. Das gilt auch für den Abstand zwischen Kandidat und A 2013–2020.
- **Aufschlag:** Ob 0,2 oder 0,8 % im Jahr, ändert fast nichts.

| Seit es NQSE.DE gibt (2018-09-12 bis Ende 2020, 523 Tage) | mit echten Kursen | mit dem Modell |
|---|---|---|
| Kandidat | 0,95 % / −14,7 % / 0,82 | 0,95 % / −15,1 % / 0,80 |
| immer abgesichert | 0,88 % / −13,4 % / 0,83 | 0,88 % / −13,7 % / 0,81 |
| A | 0,84 % / −15,6 % / 0,67 | 0,84 % / −15,6 % / 0,67 |

Echte Kurse und Modell passen zusammen. In diesen gut zwei Jahren lag der Kandidat vor A, in den Jahren davor (ab 2013) dahinter.

## Könnte ein guter Fund bestehen? (Eichung, vor der ersten echten Variante)

Wir haben 1.000 Dollarkurse je Stärke erfunden, in denen die Trends bekannt sind, und gezählt, wie oft der Kandidat besteht.

| Erfundener Dollarkurs | Sharpe-Zahl der Regel | Vorsprung im Monat | Calmar über A in beiden Zeiten | alle Gates | Umgebung | Probe 1 | Probe 2 | alles zusammen |
|---|---|---|---|---|---|---|---|---|
| ohne lange Trends | 0,24 ± 0,14 | −0,03 Punkte | 45 % | 6,4 % | 38 % | 27 % | 1,5 % | 0,2 % |
| wie in der Literatur | 0,41 ± 0,15 | +0,07 Punkte | 64 % | 16 % | 58 % | 57 % | 8,3 % | 2,2 % |
| anderthalbmal so stark | 0,60 ± 0,15 | +0,15 Punkte | 84 % | 30 % | 80 % | 86 % | 40 % | 12 % |
| doppelt so stark | 0,80 ± 0,15 | +0,22 Punkte | 93 % | 50 % | 91 % | 95 % | 77 % | 39 % |
| wie in der Literatur, Phasen 6 Monate | 0,40 ± 0,14 | +0,07 Punkte | 68 % | 18 % | 61 % | 60 % | 8,4 % | 1,8 % |
| wie in der Literatur, Phasen 2 Jahre | 0,42 ± 0,16 | +0,08 Punkte | 68 % | 17 % | 64 % | 62 % | 12 % | 1,8 % |

*Umgebung* = mindestens 10 der anderen 19 Varianten liegen beim Calmar in beiden Zeiten vor A. *Probe 2* gilt in dieser Tabelle nur für den Kandidaten, „alles zusammen“ verlangt sie auch für die beste der 20.
- **Ein Vorteil in Literatur-Stärke wäre fast nie zu belegen:** Probe 2 besteht er in 8 von 100 Fällen, alles zusammen in 2. Auch ohne lange Trends erreicht die Regel im Mittel schon 0,24, denn die gewürfelten 4-Wochen-Stücke behalten kurze Trends. Dazu kommen Glück und Pech von rund ±0,15. Die 0,4 aus der Literatur ragen daraus kaum heraus.
- **Er wäre auch kaum etwas wert** (nachträglich gerechnet, entscheidet nichts):

| Vorsprung vor A bei gleicher Schwankung, alle Tage 1972–2020, Punkte im Monat | Kandidat | immer zur Hälfte | Kandidat vor „immer zur Hälfte“ |
|---|---|---|---|
| ohne lange Trends | +0,04 | +0,10 | 10 % |
| wie in der Literatur | +0,10 | +0,10 | 47 % |
| anderthalbmal so stark | +0,16 | +0,10 | 87 % |
| doppelt so stark | +0,22 | +0,10 | 98 % |
| wie in der Literatur, Phasen 6 Monate | +0,10 | +0,10 | 46 % |
| wie in der Literatur, Phasen 2 Jahre | +0,10 | +0,10 | 52 % |
| **echter Dollarkurs** | +0,12 | +0,07 |  |

  Mit 0,1 % Gebühr ist die Regel bei Trends in Literatur-Stärke im Mittel genauso gut wie stur immer die Hälfte, erst bei stärkeren Trends lohnt sich das Umschichten. Mit 0,026 % lohnt es sich schon hier ein wenig (+0,14 gegen +0,10).
- **Die Proben selbst taugen.** Eine Regel, die für jedes Quartal zu 75 % weiß, was besser läuft, besteht beide in mindestens 80 % der Fälle, wie verlangt. Am Absturz von Februar bis April 2020 liegt das kaum: Auch ohne ihn ist ihr Calmar 1,14-mal so hoch wie der von A, mit ihm 1,18-mal. Die 80 % gelten nur für das Maß „über die ganze Zeit“, deshalb gilt dieses:

| Regel mit Vorwissen, echter Dollarkurs | Calmar geteilt durch A, 2013–2020 / 1972–2020 | ohne Februar bis April 2020 | Vorsprung im Monat | alle Gates | Probe 1 / 2 mit „Vorsprung über die ganze Zeit“ | Probe 1 / 2 mit „Vorsprung im schlechteren Zeitraum“ | Probe 1 / 2 mit „Calmar“ |
|---|---|---|---|---|---|---|---|
| 60 % Treffer je Quartal | 1,04 / 1,20 | 1,00 | 0,00 Punkte | 59 % | 43 % / 4,3 % | 37 % / 1,0 % | 30 % / unter 0,1 % |
| 75 % Treffer je Quartal | 1,18 / 1,46 | 1,14 | +0,23 Punkte | 93 % | 92 % / 86 % | 88 % / 50 % | 78 % / 0,3 % |
| 100 % Treffer je Quartal | 1,39 / 2,00 | 1,37 | +0,49 Punkte | 100 % | 100 % / 100 % | 100 % / 100 % | 100 % / 29 % |

- **So viel bekommt eine Regel ohne Können.** Vor A zu liegen beweist also noch nichts:

| Welten ohne lange Trends | Kandidat beim Calmar in beiden Zeiten vor A | mindestens eine der 20 | mindestens 10 der anderen 19 | Kandidat beim Vorsprung über die ganze Zeit vor A |
|---|---|---|---|---|
| 4-Wochen-Stücke | 44 % | 73 % | 39 % | 35 % |
| 12-Wochen-Stücke | 65 % | 87 % | 56 % | 58 % |

## Methode, vorab festgelegt

- **Reihenfolge:** angemeldet, bevor gerechnet wurde (Commit `059feb4`), geeicht und Proben geschärft vor der ersten echten Variante (`3a73f2a`), dann bis 2012, dann 2013–2020. Der volle Wortlaut steht dort in dieser Datei. Erst nach den Ergebnissen kamen drei Tabellen dazu: „jeder Zeitraum für sich“, „alles erfüllt außer Probe 2“ und der Nutzen bei bekannten Trends. Sie ändern am Urteil nichts.
- **20 Varianten:** Drittel über dem 50-, 150- und 200-Tage-Durchschnitt (Kandidat), an oder aus über dem Durchschnitt von 50, 100, 150, 200, 250 Tagen, an oder aus gegen den Kurs vor 3, 6, 12 Monaten (63, 126, 252 Kurse) und die Drittel daraus. Alles einmal auf dem *Kassakurs* (amtlicher Kurs, Frankfurt 13 Uhr, seit 1999 EZB 14:15 Uhr) und einmal auf dem *Kurs mit Zins* (dazu jeden Tag Zinsunterschied und Aufschlag, das ist der Ertrag, den man wirklich bekommt).
- **Handel:** Es entscheiden der Dollarkurs und der Nasdaq-Schluss vom Tag davor, gehandelt wird zur Xetra-Eröffnung (im Nachbau zur US-Eröffnung, in Jahren ohne echte Eröffnungskurse zum US-Schluss). Jeder ETF zählt für sich: Gehandelt wird erst bei mehr als 10 Punkten Abstand oder wenn sein Soll 0 ist. 0,1 % je Rundreise, auch beim Umschichten.
- **Kosten der Absicherung:** Zinsunterschied für drei Monate unter Banken, Monatsmittel des Vormonats. Deutschland: Dreimonatsgeld Frankfurt, seit 1999 Euribor (Bundesbank). USA: Eurodollar (US-Notenbank) bis September 2016, danach Schatzwechsel plus 0,315 Punkte, das ist der Abstand der beiden 2010–2016. Der Schatzwechsel allein läge bis 1990 im Mittel 1,5 Punkte zu tief. Dazu 0,4 % im Jahr Aufschlag für Gebühr, Tauschgeschäft und Rollen. An drei echten ETFs gemessen sind es 0,21 bis 0,47 % (Messfehler je 0,2 bis 0,35). Bis Ende 1974 bringt Absichern nie Geld, denn Deutschland wehrte damals fremdes Geld mit Verboten ab.
- **Daten:** Neu geholt sind Wechselkurse, Zinsen und drei abgesicherte ETFs, alle nur bis 2020-12-31. Spätere Kurse davon liegen nicht auf der Platte. Der Dollarkurs stammt aus einer älteren Datei, die weiter reicht. Das Programm schneidet sie beim Lesen am 31.12.2020 ab.
- **Probe 1:** Die Absicherungs-Muster aller 20 werden gemeinsam im Kreis verschoben, um mindestens ein Jahr, 2.000-mal. Die Kurse bleiben echt.
- **Probe 2:** Die tägliche Änderung des Dollarkurses wird zerlegt in einen Teil, der mit dem Nasdaq läuft, und einen Rest. Nur der Rest wird in Stücken von 4 Wochen (mit Streckung) und 12 Wochen (ohne) neu gewürfelt, je 5.000-mal. Mittelwert, Schwankung und Gleichlauf mit dem Nasdaq bleiben, nur lange Trends gehen verloren. A wird in jeder Welt neu gerechnet, die Zinsen bleiben echt.
- **Nach der Eichung geändert, vor der ersten echten Variante:** Das Maß „über die ganze Zeit“ kam dazu, weil mit den zwei angemeldeten auch eine Regel mit 75 % Treffern durchfiel. Gewürfelt wird erst ab April 1973, davor galten feste Kurse mit einzelnen Sprüngen. Statt „halb so stark wie in der Literatur“ gibt es „anderthalbmal“, weil schon Welten ohne lange Trends auf 0,24 kommen.
- **Vorher bekannt:** der große Verlauf des Dollars, 3,47 DM im Februar 1985, 1,58 DM Ende 1987, von 2001 bis 2008 noch einmal fast halbiert. Auch grob, wie er ab 2021 lief. Das Siegel wäre hier also weniger wert als sonst.
- **Nachgerechnet** mit einem zweiten, einfachen Programm ohne `sim/suche`, nur aus den Rohdateien: A, alle 20 Varianten, immer und immer zur Hälfte abgesichert stimmen in beiden Zeiträumen auf 0,0001 (`trading212-daten/forschung/suche-11/` auf Olivers PC). Auch die zwei Proben des Kandidaten sind damit neu gebaut, mit eigenem Würfeln (Stücke aus 20 und 60 Börsentagen) und je 3.000 Ziehungen: 6,5, 47 und 68 % statt 6,0, 46 und 67 %. Nicht nachgebaut sind die Proben für die beste der 20 und die Eichung. Das Nein hängt nicht an ihnen: Mit 0,1 % Gebühr verfehlt der Kandidat schon das Calmar-Gate, und seine eigene Probe 2 verfehlt er bei jeder Gebühr.
- **Unabhängig geprüft** am 2027-01-01 von einem anderen Agenten mit eigenem Programm: A, der Kandidat und alle Varianten sind auf 0,00002 gleich, die Proben des Kandidaten auch (6,0, 46 und 67 %). Mit anderem Würfeln (Stücke gespiegelt statt gemischt) kommt Probe 2 auf 38 und 56 %. Hat ein künstlicher Dollar starke, lange Trends (30 % im Jahr), sagt das Programm in 6 von 6 Fällen Ja, ohne Trends in 0 von 6. Von der Prüfung stammen alle Zahlen mit 0,026 % Gebühr.

**Grenzen**
- Den abgesicherten ETF gibt es an Xetra erst seit September 2018. Davor ist er gerechnet: SXRV.DE ohne Dollar, mit Zinsunterschied und Aufschlag. Seitdem laufen Modell und ETF je Monat im Gleichlauf von 0,998.
- Den ETF-Zeitraum bilden nur acht Jahre, und in denen stieg der Dollar insgesamt um 7,5 %. Mit stärkeren Trends des Dollars könnte es in acht anderen Jahren anders aussehen.
- Wer morgens umsteigt, ist im Programm erst ab dem amtlichen Kurs vom Nachmittag abgesichert. Das ist etwas vorsichtig (höchstens 0,015 Punkte im Monat).
- Steuern sind wie in allen Suchen nicht gerechnet. Wer öfter umschichtet, zahlt sie eher früher.

**Nachrechnen:** `python -m sim.suche.waehrung` (Kurse, Zinsen, Aufschlag), dann `python -m sim.suche.runde11` mit `eichen` (rund 30 Minuten), `lernen`, `pruefen`, `nachtrag` und `text`. Der letzte Schritt zeigt alle Tabellen.

**Quellen:** [Hurst/Ooi/Pedersen 2017](https://fairmodel.econ.yale.edu/ec439/hurst.pdf) · [Moskowitz/Ooi/Pedersen 2012](https://fairmodel.econ.yale.edu/ec439/jpde.pdf) · [Menkhoff u. a. 2012](https://ideas.repec.org/a/eee/jfinec/v106y2012i3p660-684.html) · [Neely/Weller/Ulrich 2009: Gewinne einfacher Trendregeln seit Anfang der 1990er weg](https://econpapers.repec.org/RePEc:cup:jfinqa:v:44:y:2009:i:02:p:467-488_09) · [Pukthuanthong-Le/Thomas 2008: Trendgewinne bei großen Währungen seit Mitte der 1990er weg](https://econpapers.repec.org/RePEc:taf:ufajxx:v:64:y:2008:i:3:p:31-52) · [iShares NASDAQ 100 EUR Hedged](https://www.justetf.com/en/etf-profile.html?isin=IE00BYVQ9F29) · Zinsen und Wechselkurse: [Bundesbank](https://www.bundesbank.de/de/statistiken/zeitreihen-datenbanken), [US-Notenbank H.15](https://www.federalreserve.gov/releases/h15/)
