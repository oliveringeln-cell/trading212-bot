# Taktik-Suche 11: Dollar-Absicherung (Zusatz zu A)

Stand: 2027-01-01 · Oliver · **angemeldet und geeicht, noch keine echte Variante gerechnet** · Werkzeug: `sim/suche/runde11.py`, Daten: `sim/suche/waehrung.py` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Vorgänger: `taktik-suche-1.md` (dort steht, was Kandidat A genau macht)

**Frage:** Kandidat A kauft SXRV.DE. Darin steckt neben dem Nasdaq-100 auch der Dollar: Fällt er gegen den Euro, verliert der ETF, auch wenn der Nasdaq stillsteht. Es gibt denselben Index auch **abgesichert**, also ohne die Bewegung des Dollars (iShares NASDAQ 100 EUR Hedged, IE00BYVQ9F29, Xetra `NQSE`, bei Trading 212 `NQSEd_EQ`). Wird A besser, wenn er im normalen ETF liegt, solange der Dollar steigt, und im abgesicherten, solange der Euro steigt? Wie viel Nasdaq er hält, bleibt Tag für Tag genau wie bei A.

**Warum das gehen könnte:** Für das Dollar-Risiko gibt es im Mittel keinen Lohn. Wechselkurse laufen aber oft lange in eine Richtung. Regeln, die solchen Trends folgen, brachten je Markt im Mittel eine Sharpe-Zahl (Ertrag geteilt durch Schwankung) von rund 0,4, vor Kosten, 67 Märkte seit 1880 (Hurst/Ooi/Pedersen 2017), ähnlich Moskowitz/Ooi/Pedersen 2012 und Menkhoff u. a. 2012.

**Was dagegen spricht**
- Zwei Arbeiten finden, dass genau diese Gewinne bei den großen Währungen seit Anfang bis Mitte der 1990er-Jahre verschwunden sind (Neely/Weller/Ulrich 2009, Pukthuanthong-Le/Thomas 2008).
- Absichern kostet, solange der Zins in den USA höher ist: 1978–1984 rund 4 bis 5 % im Jahr, 2017–2019 rund 2 bis 3 %. Nur 1990–1994 und einige Jahre nach 2000 brachte es Geld.

**Vorher bekannt, bitte mitlesen**
- Der Dollar fiel von 3,47 DM (Februar 1985) auf 1,58 DM (Ende 1987) und von 2001 bis 2008 noch einmal fast um die Hälfte. Das steht in jedem Lehrbuch. Dass eine Trendregel in der langen Zeit gut aussehen wird, ist also fast sicher und **kein frischer Beleg**. Deshalb entscheiden die Proben, nicht der bloße Vergleich mit A.
- Auch 2013–2020 kennen wir grob: starker Dollar 2014/15, starker Euro 2017 und ab Mai 2020.
- **Das Siegel ist hier weniger wert als sonst.** Auftraggeber und Claude wissen beide ungefähr, wie der Dollar ab 2021 lief (stark bis Herbst 2022, 2025 deutlich schwächer). Und A selbst hat die Zeit ab 2021 schon gesehen.

## Kandidat und Varianten
**Der Kandidat steht fest, bevor gerechnet wird. Es wird nichts ausgewählt.** Abgesicherter Anteil = je ein Drittel, wenn der letzte bekannte Kurs „Dollar je Euro“ über seinem Durchschnitt der letzten 50, 150 und 200 Kurse liegt. Das ist die Regel von A, nur auf dem Wechselkurs. Kein freier Parameter.

**20 Varianten** (der Kandidat ist eine davon), jede auf zwei Kursen:

| | Kassakurs | Kurs mit Zins |
|---|---|---|
| Drittel über dem 50-, 150- und 200-Tage-Durchschnitt | **Kandidat** | 1 |
| an oder aus: über dem Durchschnitt von 50, 100, 150, 200, 250 Tagen | 5 | 5 |
| an oder aus: höher als vor 3, 6, 12 Monaten (63, 126, 252 Kurse) | 3 | 3 |
| Drittel: höher als vor 3, 6 und 12 Monaten | 1 | 1 |

- *Kassakurs* = amtlicher Kurs (Frankfurt 13 Uhr, seit 1999 EZB 14:15 Uhr). *Kurs mit Zins* = derselbe Kurs, dazu jeden Tag Zinsunterschied und Aufschlag. So liefe der abgesicherte ETF gegen den normalen, das ist der Ertrag, den man wirklich bekommt.
- Nur zum Vergleich, ohne Auswahl: **immer abgesichert** und **immer zur Hälfte**.
- **Handel:** Es entscheiden der Dollarkurs und der Nasdaq-Schluss vom Tag davor, gehandelt wird zur Xetra-Eröffnung (Nachbau: wie in den Suchen davor). Jeder ETF zählt für sich: Gehandelt wird erst bei mehr als 10 Punkten Abstand oder wenn sein Soll 0 ist. 0,1 % je Rundreise, auch beim Umschichten.
- **Kein Handel zum Signalkurs:** Wer morgens umsteigt, wird im Programm erst ab dem amtlichen Kurs vom Nachmittag desselben Tages abgesichert. Das ist vorsichtig.

## Was Absichern kostet
- **Zinsunterschied** für drei Monate unter Banken, Monatsmittel des Vormonats. Deutschland: Dreimonatsgeld Frankfurt, seit 1999 Euribor (Bundesbank). USA: Eurodollar (US-Notenbank) bis September 2016, danach Schatzwechsel `^IRX` plus 0,315 Punkte, das ist der Abstand der beiden 2010–2016. Der Schatzwechsel allein läge bis 1990 im Mittel 1,5 Punkte zu tief, Absichern sähe damit viel zu billig aus.
- **Aufschlag 0,4 % im Jahr** für höhere Gebühr, Tauschgeschäft und monatliches Rollen. Gemessen bis Ende 2020 an drei echten ETFs: NQSE.DE 0,21 bis 0,31, EQEU.DE 0,38 bis 0,47, NDXH.PA 0,26 bis 0,29 (Messfehler je rund 0,2 bis 0,35). 0,4 ist also eher zu viel als zu wenig.
- **Bis Ende 1974** bringt Absichern nie Geld, höchstens kostet es. Deutschland wehrte damals fremdes Geld mit Verboten ab, der Zins in Frankfurt lag deshalb höher als der im Termingeschäft.
- **Modell gegen Wirklichkeit:** Bis September 2018 gab es keinen solchen ETF an Xetra. Gerechnet wird deshalb immer mit SXRV.DE ohne Dollar plus Zinsunterschied minus Aufschlag. Seit es NQSE.DE gibt, liefen beide je Monat im Gleichlauf von 0,998.

## Zeiträume
**Lernen** 1972-05 bis 2012 (Nasdaq in DM und Euro, Nachbau wie in den Suchen davor). **Prüfen** 2013–2020 mit SXRV.DE. Dazu die lange Zeit 1972–2020 im Nachbau. Ab 2021 ist versiegelt, neue Kurse und Zinsen liegen nur bis 2020-12-31 auf der Platte.

## Was als „besser als A“ zählt
Nur, wenn alles gilt:
1. **Höherer Calmar als A** 2013–2020 **und** 1972–2020, mit einfachen und mit doppelten Kosten. Dazu in beiden Zeiträumen mehr Ø Monat bei gleichem größten Rücksetzer (Maß: A mit halbem Einsatz).
2. **Alle sechs Gates** 2013–2020. „Halten“ ist hier das beste von dreien: normal, abgesichert, je zur Hälfte (jährlich angeglichen). Nachbarn sind elf: die acht von A (Durchschnitte 50/100/150 und 100/150/200, 10 und 40 Tage, Ziel 15 und 25, Schwelle 5 und 20) und drei der Absicherung (Durchschnitte 50/100/150 und 100/150/200, dieselbe Regel auf dem Kurs mit Zins).
3. **Probe 1, falsche Zeit:** höchstens 5 %.
4. **Probe 2, Dollar ohne lange Trends:** höchstens 1 % bei 4-Wochen-Stücken und höchstens 5 % bei 12-Wochen-Stücken, für den Kandidaten und für die beste der 20.
5. **Gute Umgebung:** Mindestens 10 der anderen 19 Varianten liegen beim Calmar in beiden Zeiträumen vor A.

**Siegel (ab 2021):** wird von dieser Suche nicht geöffnet. Gelten alle fünf Punkte, wird der Kandidat festgeschrieben, gepusht und gemeldet, dann entscheidet ein Mensch. Die Hürde „Bekannte Gewinner“ greift nicht: Der Dollar stieg 2013–2020 um 7,5 %, der abgesicherte Nasdaq-100 also weniger als der normale.

## Die Proben
**Probe 1, dasselbe Muster zur falschen Zeit** (wie `alle_verschoben` in `runde3.py`): Die Kurse bleiben echt. Die abgesicherten Anteile aller 20 Varianten werden gemeinsam im Kreis verschoben, um mindestens ein Jahr, 2.000-mal.

**Probe 2, Dollar ohne lange Trends:** Die tägliche Änderung des Dollarkurses wird zerlegt in b × Nasdaq-Änderung (gleicher Tag und Tag davor, b je Kalenderjahr gemessen) und einen Rest. Nur der Rest wird in Stücken neu gewürfelt, sein Mittelwert bleibt. So bleibt der Gleichlauf mit dem Nasdaq erhalten, und nur lange Trends gehen verloren. 4 Wochen mit Streckung, 12 Wochen ohne (`zufall.py`), je 5.000 Welten. A wird in jeder Welt neu gerechnet, die Zinsen bleiben echt.

**Zwei Maße stehen zur Wahl** (nach der Eichung kam ein drittes dazu, siehe unten), in beiden zählt der schlechtere von zwei Zeiträumen:
- *Calmar:* Calmar geteilt durch den von A, 2013–2020 und 1972–2020.
- *Vorsprung:* Punkte im Monat mehr als A, wenn beide gleich stark schwanken, 2013–2020 und 1972–2012 (Formel: `taktik-suche-10.md`).

**Welches gilt, entscheidet allein die Eichung, vor der ersten echten Variante:** das Maß, mit dem ein erfundener Trend in Literatur-Stärke die Proben 1 und 2 zusammen öfter besteht. In Suche 10 war der Calmar als Probe zu ungenau, weil er an einem einzigen Einbruch hängt. Liegen beide höchstens 5 Punkte auseinander, gilt der Calmar.

**Passen die Proben? Vorher eichen:**
- **Erfundene Trends:** Dollarkurse ohne lange Trends (4-Wochen-Stücke) bekommen Phasen, in denen der Euro steigt oder fällt, im Mittel je ein Jahr lang. Die Stärke wird so eingestellt, dass die Regel des Kandidaten als Wette auf beide Richtungen eine Sharpe-Zahl von 0,4 erreicht (so stark wie in der Literatur), dazu 0,2, 0,8 und 0. Bei 0,4 auch mit Phasen von sechs Monaten und zwei Jahren. Je mindestens 400 Welten. Gezählt wird, wie oft jede Bedingung hält und wie oft alle.
- **Vorwissen:** echter Dollarkurs, aber die Regel kennt für jedes Quartal mit 60, 75 oder 100 % Treffern, ob der Euro steigt (50 % wäre kein Können). Mit 75 % müssen mindestens 80 % der Fassungen jede Probe bestehen. Sonst wird die Probe vor den echten Varianten geschärft, und das steht dann hier.
- Dazu die Frage aus den Suchregeln: Weiß die Idee gerade an den teuren Tagen mehr? Was bleibt vom Vorwissen ohne Februar bis April 2020?
- **Kommt heraus, dass auch ein echter Vorteil in Literatur-Stärke fast nie zu belegen wäre, ist das ein Ergebnis** und steht oben im Bericht.
- Neben jedem Prozent steht, was eine Regel ohne Können bekäme (A unverändert, Halten).

## Ergebnis der Eichung, und was sich dadurch ändert
*Geschrieben am 2027-01-01, bevor eine echte Variante gerechnet war. Tabellen: `python -m sim.suche.runde11 text`.*

### Ein echter Vorteil in der Größe der Literatur wäre hier fast nie zu belegen
Wir haben 1.000 Dollarkurse erfunden, in denen die Regel so gut funktioniert, wie es die Aufsätze für einen mittleren Markt angeben (Sharpe-Zahl 0,4). Trotzdem besteht der Kandidat dort beide Proben nur in 6 von 100 Fällen, und alle Bedingungen zusammen in 2. Bei doppelter Stärke sind es 71 und 39.

**Ein Nein heißt in dieser Suche also „nicht belegt“, nicht „widerlegt“.** Ein Ja gibt es nur, wenn der echte Dollar viel stärker in Trends lief als der mittlere Markt in den Aufsätzen.

| Erfundener Dollarkurs | Sharpe-Zahl der Regel | Vorsprung im Monat | Calmar über A in beiden Zeiten | alle Gates | Umgebung | Probe 1 | Probe 2 | alles zusammen |
|---|---|---|---|---|---|---|---|---|
| ohne lange Trends | 0,24 | −0,03 Punkte | 45 % | 6,4 % | 38 % | 27 % | 1,5 % | 0,2 % |
| wie in der Literatur | 0,41 | +0,07 Punkte | 64 % | 16 % | 58 % | 57 % | 8,3 % | 2,2 % |
| anderthalbmal so stark | 0,60 | +0,15 Punkte | 84 % | 30 % | 80 % | 86 % | 40 % | 12 % |
| doppelt so stark | 0,80 | +0,22 Punkte | 93 % | 50 % | 91 % | 95 % | 77 % | 39 % |
| wie in der Literatur, Phasen 6 Monate | 0,40 | +0,07 Punkte | 68 % | 18 % | 61 % | 60 % | 8,4 % | 1,8 % |
| wie in der Literatur, Phasen 2 Jahre | 0,42 | +0,08 Punkte | 68 % | 17 % | 64 % | 62 % | 12 % | 1,8 % |

*Sharpe-Zahl* = Ertrag geteilt durch Schwankung im Jahr, wenn man mit der Regel nur auf Euro oder Dollar wettet. *Umgebung* = mindestens 10 der anderen 19 liegen vor A. *Probe 2* gilt für den Kandidaten.

- **Warum so selten?** Auch ohne lange Trends erreicht die Regel im Mittel schon 0,24, denn die 4-Wochen-Stücke behalten Trends, die nur ein paar Wochen dauern. Das Glück macht dabei rund ±0,15 aus. Die 0,4 aus der Literatur ragen daraus kaum heraus, obwohl wir fast 49 Jahre haben.
- **Vor A zu liegen beweist noch nichts.** Ganz ohne lange Trends liegt der Kandidat schon in 44 % der Welten beim Calmar in beiden Zeiträumen vor A. Wer einen Teil absichert, schwankt weniger. So viel bekäme also eine Regel ohne Können:

| Welten ohne lange Trends | Kandidat beim Calmar in beiden Zeiten vor A | mindestens eine der 20 | mindestens 10 der anderen 19 | Kandidat beim Vorsprung über die ganze Zeit vor A |
|---|---|---|---|---|
| 4-Wochen-Stücke | 44 % | 73 % | 39 % | 35 % |
| 12-Wochen-Stücke | 65 % | 87 % | 56 % | 58 % |

### Vier Änderungen, alle vor der ersten echten Variante
1. **Ein drittes Maß, und es gilt: *gesamt*, der Vorsprung über die ganze Zeit.** Verlangt war: Eine Regel, die für jedes Quartal zu 75 % weiß, was besser läuft, muss jede Probe in mindestens 80 % der Fälle bestehen. Mit den zwei angemeldeten Maßen gelang das bei Probe 2 nur in 0,3 % (*Calmar*) und 50 % (*Vorsprung*). Beide zählen nur den schlechteren von zwei Zeiträumen, und acht Jahre (2013–2020) allein hängen zu sehr am Zufall. *gesamt* nimmt alle Tage zusammen, 1972–2012 im Nachbau und 2013–2020 im ETF, jeder Tag zählt gleich. Damit sind es 92 % (Probe 1) und 86 % (Probe 2). Damit eine gute Zeit keine schlechte verdeckt, gilt *gesamt* nur, wenn der Vorsprung in beiden Zeiträumen über null liegt. Sonst zählt der schlechtere der zwei. Zur Wahl stehen nur Maße, die die 80 % schaffen, also nur dieses.
2. **Gewürfelt wird erst ab April 1973.** Bis dahin galten feste Wechselkurse mit einzelnen großen Sprüngen. An eine andere Stelle gewürfelt und auf die Schwankung dort gestreckt, würden daraus Kurssprünge, die es nie gab. Bis März 1973 hat deshalb jede Welt den echten Verlauf. Danach behält der gewürfelte Rest genau seinen Mittelwert und seine Schwankung.
3. **Stärke 0,6 statt 0,2.** „Halb so stark“ lässt sich nicht einbauen, weil schon die Welten ohne lange Trends auf 0,24 kommen. Dafür gibt es „anderthalbmal so stark“.
4. **Genaue Zahlen:** 1.000 erfundene Dollarkurse je Stärke, 400 Regeln mit Vorwissen, in jeder Welt 300 Verschiebungen für Probe 1. Die echte Prüfung bleibt bei 2.000 Verschiebungen und je 5.000 Welten.

### Taugen die Proben?
| Regel mit Vorwissen, echter Dollarkurs | Calmar geteilt durch A, 2013–2020 / 1972–2020 | ohne Februar bis April 2020 | Vorsprung im Monat | alle Gates | Probe 1 / 2 mit „Vorsprung über die ganze Zeit“ | Probe 1 / 2 mit „Vorsprung im schlechteren Zeitraum“ | Probe 1 / 2 mit „Calmar“ |
|---|---|---|---|---|---|---|---|
| 60 % Treffer je Quartal | 1,04 / 1,20 | 1,00 | 0,00 Punkte | 59 % | 43 % / 4,3 % | 37 % / 1,0 % | 30 % / unter 0,1 % |
| 75 % Treffer je Quartal | 1,18 / 1,46 | 1,14 | +0,23 Punkte | 93 % | 92 % / 86 % | 88 % / 50 % | 78 % / 0,3 % |
| 100 % Treffer je Quartal | 1,39 / 2,00 | 1,37 | +0,49 Punkte | 100 % | 100 % / 100 % | 100 % / 100 % | 100 % / 29 % |

- **Ja, mit dem neuen Maß.** Mit 75 % Treffern besteht eine Regel alles zusammen in 83 % der Fälle, mit 60 % in 3,5 %.
- **Probe 1 allein reicht nicht.** Auch ohne lange Trends bestehen sie 27 %, denn kurze Trends gibt es in diesen Welten ja noch. Erst Probe 2 siebt richtig.
- **Weiß die Idee gerade an den teuren Tagen mehr? Kaum.** Gilt von Februar bis April 2020 dasselbe wie bei A, liegt der Calmar im ETF bei 75 % Treffern noch beim 1,14-Fachen von A statt beim 1,18-Fachen.

## Nur zum Bericht, entscheidet nichts
- Vorsprung 1972–1994 und 1995–2020 (sind die Trends seit den 1990ern weg?), dazu ab 1975, also ohne feste Kurse und Kapitalverbote.
- Was die Schwelle allein verändert: A, je zur Hälfte in zwei gleichen normalen ETFs.
- Dieselbe Rechnung mit den echten Kursen von NQSE.DE, seit es ihn gibt.
- Aufschlag 0,2 und 0,8 statt 0,4.
- Handel zum Schluss desselben Tages und einen Tag später, Startmonate, Nachbarn über Halten, Käufe und Verkäufe im Jahr.
- Was 2013–2020 bleibt, wenn von Februar bis April 2020 dasselbe gilt wie bei A.
- Erfüllt eine andere der 20 die Bedingungen 1 bis 4, steht sie als „offene Spur“ da. Gewählt wird sie nicht.
- **Andere Währungen:** dieselbe feste Regel für Pfund (FTSE), Yen (Nikkei) und Franken (SMI). Dort fehlen die Zinsen, gerechnet wird nur mit Kassakursen und verglichen mit „immer derselbe mittlere Anteil abgesichert“.
- **Hatte der echte Dollar lange Trends?** Die Regel allein auf dem Dollar, als Wette auf beide Richtungen: Sharpe-Zahl 1972–1994, 1995–2020, 2013–2020 und insgesamt, daneben 1.000 Welten ohne lange Trends.
- **Für Menschen:** Welcher Teil von Schwankung und Gewinn von A kommt vom Dollar, 1985–2012 und 2013–2020?

## Quellen
[Hurst/Ooi/Pedersen 2017](https://fairmodel.econ.yale.edu/ec439/hurst.pdf) · [Moskowitz/Ooi/Pedersen 2012](https://fairmodel.econ.yale.edu/ec439/jpde.pdf) · [Menkhoff u. a. 2012](https://ideas.repec.org/a/eee/jfinec/v106y2012i3p660-684.html) · [Neely/Weller/Ulrich 2009: Gewinne einfacher Trendregeln seit Anfang der 1990er weg](https://econpapers.repec.org/RePEc:cup:jfinqa:v:44:y:2009:i:02:p:467-488_09) · [Pukthuanthong-Le/Thomas 2008: Trendgewinne bei großen Währungen seit Mitte der 1990er weg](https://econpapers.repec.org/RePEc:taf:ufajxx:v:64:y:2008:i:3:p:31-52) · [iShares NASDAQ 100 EUR Hedged](https://www.justetf.com/en/etf-profile.html?isin=IE00BYVQ9F29) · Zinsen und Wechselkurse: [Bundesbank](https://www.bundesbank.de/de/statistiken/zeitreihen-datenbanken), [US-Notenbank H.15](https://www.federalreserve.gov/releases/h15/)
