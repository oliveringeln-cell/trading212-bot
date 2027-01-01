# Taktik-Suche 12: Erholung auf A

Stand: 2027-01-01 · Oliver · **Kandidat steht fest, 2013–2020 noch nicht gerechnet** · Werkzeug: `sim/suche/runde12.py` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv`

## Kandidat, festgehalten vor „Prüfen“

**Ab 15 % Einbruch, Ampel „über dem 20-Tage-Schnitt“, mindestens drei Drittel mit Bremse** (Soll bei Grün in der Phase: min(1, 20 / s), sonst A).
- Bis 2012 liegt der glatte Wert bei keiner der 24 Varianten über null. Nach der angemeldeten Regel ist der Kandidat dann die beste: −0,004 Punkte im Monat.
- Sein eigener Vorsprung vor A ist −0,010 (erste Hälfte der Zeit +0,046, zweite −0,054), vorn liegt er in 4 von 10 Märkten. Verlangt waren beide Hälften und 7 Märkte.
- Probe 1: 31 %, erlaubt sind 5 (A unverändert 14 %).
- Damit sind Bedingung 1 und Probe 1 verfehlt, die Antwort heißt schon jetzt Nein. 2013–2020 wird trotzdem gerechnet, wie angemeldet.

## Anmeldung (Commit `dc5d3e9`)

**Frage:** Kandidat A hält vom Nasdaq-ETF den Anteil Trend-Drittel × min(1, 20 / s), s = Schwankung aus 20 Tagen (Regeltext: `taktik-suche-1.md`). Seine größte gemessene Schwäche: Nach kurzen Einbrüchen kommt er zu spät zurück (`a-auf-branchen.md`). Hilft eine Regel, die nach einem tiefen Einbruch früher wieder einsteigt, ohne in langen Bärenmärkten auf jede Zwischenerholung hereinzufallen?

**Was dafür spricht:** Lag der langsame Trend unten und der schnelle oben, war der nächste Monat in den USA 1969–2018 im Schnitt gut: 9,6 % im Jahr über dem Zins. Zeigten beide nach unten, waren es −7,7 % (Goulding, Harvey, Mazzoleni 2023).

**Was dagegen spricht:**
- Dieselbe Arbeit: Nach so einem Monat ging es in 43 % der Fälle zurück in den vollen Abwärtstrend, nur in 14 % in den vollen Aufwärtstrend. Die Autoren raten, nur zum Teil einzusteigen.
- Die Begründung aus dem Auftrag („die Schwankung klingt langsamer ab, als die Kurse steigen“) stützt die Forschung nicht. Moreira und Muir (2017) messen: Die Schwankung geht schneller zurück als der höhere erwartete Ertrag. Direkt nach dem Schreck lohnt sich weniger halten, später schrittweise wieder mehr. Genau das tut die Bremse von A schon.
- Von 196 Regeln, die 1965–2025 im S&P 500 in Einbrüche hinein kaufen, waren über 60 % je Risiko schlechter als Halten, gut waren sie nur bei kurzen Einbrüchen (AQR 2025, verkauft selbst Trendfonds).

**Vorher bekannt:** Die Kurse bis 2020 sind für diese Idee nicht unberührt.
- Sie kommt aus genau diesen Kursen: Nach den zehn großen Einbrüchen seit 1980 lag A nur nach den zwei langen vorn.
- Schnelle Erholungen (1987, 1990, 1998, 2009, 2011, 2016, Ende 2018, März 2020) und Fehlstarts (2000–2002, 2008) sind allgemein bekannt, auch dem, der die Varianten vorschlägt.
- Aus Suche 3: Nach schwacher Marktbreite stieg der Nasdaq 1999–2020 in den nächsten 20 Tagen um 4,1 %, sonst um 0,5 %.
- **Mehr halten half 2013–2020 fast immer, auch ohne Können.** 90 von 100 gewürfelten Ampeln (unten) hätten beim ETF einen höheren Calmar gebracht als A. Ein höherer Calmar allein beweist hier also nichts.

## Die 24 Varianten

**Erholungs-Phase:** An mindestens einem der letzten 60 Handelstage lag der Schluss mindestens 10, 15 oder 20 % unter dem höchsten Schluss aus 250 Handelstagen. **Ampel:** ein schnelles Signal aus Schlusskursen, grün oder rot. Nur wenn beides gilt, Phase und Grün, hält die Taktik mindestens einen festen Anteil. Sonst ist sie genau A.

| Ampel | Grün heißt |
|---|---|
| über dem 20-Tage-Schnitt | Schluss über dem Durchschnitt der letzten 20 Tage |
| 20-Tage-Hoch | zuletzt kam ein 20-Tage-Hoch, nicht ein 20-Tage-Tief |
| 8 % über dem Tief | Schluss mindestens 8 % über dem tiefsten Schluss seit dem 250-Tage-Hoch |

| Gruppe | Zahl | Soll bei Grün in der Phase |
|---|---|---|
| ohne Bremse | 18 | drei Ampeln × Tiefe 10, 15, 20 % × mindestens ein oder zwei Drittel: das Größere aus A und Mindestanteil |
| mit Bremse | 6 | drei Ampeln, Tiefe 15 %, mindestens zwei oder drei Drittel: das Größere aus Trend-Drittel und Mindestanteil, mal min(1, 20 / s) |

- **Handel wie bei A:** Signal vom Schluss, Handel zur nächsten Eröffnung (wo es nur Schlusskurse gibt, zum nächsten Schluss), Schwelle 10 Punkte, 0,1 % je Rundreise, kein Zins auf freies Geld, nie über 100 %.
- **Zum Vergleich, nicht wählbar:** dieselbe Regel ohne Ampel (in der ganzen Phase mindestens ein oder zwei Drittel, 6 Fassungen) und Halten.

## Auswahl auf „Lernen“ (bis 2012)

- **Märkte:** US-Gesamtmarkt (ab 1927), S&P 500, Nasdaq, DAX, FTSE, CAC, SMI, AEX, Nikkei und Hang Seng je eine Stimme, zehn US-Branchen zusammen eine. Das sind viele Tage, aber nur **26 unabhängige Einbrüche bis 2012 und 3 danach** (ein Einbruch = mehr als ein Drittel der zehn Märkte ist zugleich in der 15-%-Phase).
- **Maß „Vorsprung“:** Punkte im Monat mehr als A, wenn beide gleich stark schwanken, Mittel aller Stimmen (Formel: `taktik-suche-10.md`, Commit `4d8d2a3`). Wer nur mehr Risiko nimmt, bekommt dafür nichts.
- **Mitte statt Spitze:** Der glatte Wert einer Variante ist das Mittel aus ihr und ihren direkten Nachbarn (gleiche Ampel, eine Angabe einen Schritt weiter).
- **Kandidat** ist unter allen Varianten mit mindestens 70 % des besten glatten Werts die mit dem kleinsten Eingriff: ein Drittel, dann zwei Drittel mit Bremse, zwei Drittel ohne, drei Drittel mit Bremse. Bei gleichem Eingriff die bessere. Liegt keine über null, ist es die beste. Er wird gespeichert und committet, bevor 2013–2020 gerechnet wird. Beim Lernen sind alle Kurse nach 2012 abgeschnitten.

## Die Probe: Weiß gerade diese Ampel etwas?

Verglichen wird mit **Würfel-Ampeln**. Das sind dieselben drei Signale, aber aus einem gewürfelten Kurs (alle Märkte in denselben 4-Wochen-Stücken neu gemischt). Sie können nichts wissen. Einbrüche, A und alle Erträge bleiben echt. In jeder Lage von A in der Phase (Zahl der Trend-Drittel mal Tiefe des Einbruchs) sind sie fast so oft grün wie die echten, höchstens neun Punkte daneben. Sie halten also ähnlich viel mehr und auch mitten im Einbruch, nur zu anderen Zeiten (bei der dritten Ampel etwas weniger, 80 bis 94 %).
„Gleich viel mehr halten an irgendwelchen Tagen“ wäre der falsche Vergleich: Im Einbruch war mehr Halten ohne jedes Können bis 2012 im Mittel schlechter als A, seit 2013 besser. Gemessen würde dann, wie Einbrüche ausgingen, und nicht, ob die Ampel etwas weiß.

- **Probe 1 (bis 2012):** glatter Wert des Kandidaten gegen den besten glatten Wert jeder von 2.000 ganzen Suchen mit Würfel-Ampeln. Erlaubt sind 5 %.
- **Probe 2 (beide Zeiträume):** Wie viel besser ist der Kandidat als die mittlere Würfel-Ampel derselben Variante? Es zählt der kleinere Wert aus „bis 2012“ und „2013–2020“, verglichen mit denselben 2.000 Suchen. Erlaubt sind 5 %.
- Beide ersetzen den Zufallsvergleich aus Schritt 4 der Suchregeln (99 % / 95 %), der einen Zusatz auf A nicht messen kann. Neben jedem Prozent steht, was A unverändert und Halten bekämen.
- Verglichen wird bei gleicher Schwankung. Als Wissen zählt deshalb auch, wenn eine Ampel nur die ruhigeren Tage erkennt.

## Passt die Probe? Ja (vorher gerechnet, ohne eine echte Variante)

**Erfundene Ampeln mit Vorwissen** liefen durch die ganze Suche, je 300. Ihr Kurs ist zu einem Teil der echte, wie er zehn Handelstage später steht, der Rest ist gewürfelt. So viele bestehen die Bedingungen von unten:

| Die Ampel kennt von der Zukunft | Vorsprung bis 2012 / 2013–2020, Punkte im Monat | 1 | Probe 1 | Probe 2 | 3 | 1 bis 3 | 4 und 5 | alles |
|---|---|---|---|---|---|---|---|---|
| nichts (2.000 Würfel-Ampeln) | −0,001 / +0,030 | 8 % | 5 % | 5 % | 8 % | 0,5 % | 52 % | 0,3 % |
| 2,5 % | +0,015 / +0,044 | 61 % | 72 % | 52 % | 70 % | 31 % | 60 % | 21 % |
| 5 % | +0,022 / +0,051 | 85 % | 95 % | 73 % | 86 % | 62 % | 65 % | 44 % |
| 10 % | +0,035 / +0,056 | 98 % | 100 % | 90 % | 96 % | 87 % | 71 % | 63 % |
| 20 % | +0,050 / +0,063 | 100 % | 100 % | 98 % | 99 % | 98 % | 77 % | 76 % |
| alles | +0,094 / +0,088 | ja | ja | ja | ja | ja | ja | ja |
| 5 %, in den ersten zehn Tagen nach einem neuen Tief blind | +0,013 / +0,038 | 57 % | 83 % | 28 % | 36 % | 17 % | 60 % | 11 % |
| 10 %, ebenso | +0,019 / +0,041 | 81 % | 96 % | 43 % | 57 % | 36 % | 59 % | 23 % |
| 20 %, ebenso | +0,029 / +0,048 | 97 % | 100 % | 73 % | 81 % | 69 % | 67 % | 50 % |

- **Verlangt war:** Bei 10 % Vorwissen schaffen mindestens 80 % jede der Bedingungen 1 bis 3, und volles Wissen besteht alles. Das ist erfüllt.
- **In Geld:** Die Probe erkennt zuverlässig Ampeln, die A bei gleicher Schwankung um etwa 3 bis 6 € im Monat je 10.000 € verbessern. Was weniger bringt, übersieht sie oft. Das gilt auch, wenn ein Signal erst lange nach dem Tief anspringt.
- **Mehr ist nicht zu holen:** Selbst eine Ampel, die zwei Wochen in die Zukunft sieht, bringt mit einem Drittel nur rund 9 €, mit dem größten Eingriff rund 20 €.
- **Fehlalarm:** Die 24 echten Regeln liefen auch auf 600 ganz neu gewürfelten Welten. In 300 Welten aus Ein-Wochen-Stücken gibt es nichts zu finden. Dort bestehen sie Probe 1 in 4 % und Probe 2 in 6 % der Fälle, die Bedingungen 1 bis 3 zusammen in 1,3 %. In 300 Welten aus Vier-Wochen-Stücken stecken kurze Erholungen aus den echten Kursen noch drin, dort sind es 11, 7 und 1,3 %. Probe 1 allein wäre also etwas zu leicht, zusammen sind die drei Bedingungen streng genug.
- **Dreimal geändert, vor der Anmeldung und nur nach diesen erfundenen Ampeln:** Zuerst sollte der höchste glatte Wert gewinnen. Dann gewannen oft die größten Eingriffe, und sogar die Ampel mit vollem Wissen fiel durch. Probe 2 zählte zuerst den rohen Vorsprung, und Bedingung 3 verlangte nach 2013 nur „über null“. Weil mehr Halten seit 2013 fast immer half, sagten beide nichts über diese Zeit. Deshalb jetzt der Vergleich mit der mittleren Würfel-Ampel.

## Was als besser zählt

| | Bedingung |
|---|---|
| 1 | bis 2012: Vorsprung des Kandidaten (sein eigener, nicht der glatte Wert) über null in beiden Hälften der Zeit (je Markt in der Mitte geteilt, Mittel der zehn) und in mindestens 7 von 10 Märkten |
| 2 | Probe 1 und Probe 2 bestanden |
| 3 | Kein Einbruch trägt es allein: bis 2012 auch ohne den besten Einbruch über null, und 2013–2020 ohne Februar bis Juni 2020 besser als die mittlere Würfel-Ampel |
| 4 | alle sechs Gates 2013–2020 mit dem ETF. Nachbarn: die acht von A, dazu Tiefe ±5, Phase 40 und 80 Tage, Ampel 15 und 25 Tage (oder 6 und 10 %), ein Drittel mehr und weniger |
| 5 | höherer Calmar als A: beim ETF 2013–2020 und 1972–2020 (Nasdaq in Euro, Nachbau), beide auch mit doppelten Kosten, und beim ETF auch, wenn von Februar bis Juni 2020 dasselbe gilt wie bei A |

**Was welche Antwort heißt:**
- **Alles erfüllt:** Ich höre auf und melde es. Ob das Siegel (Kurse ab 2021) aufgeht, entscheidet der Auftraggeber.
- **1 bis 3 erfüllt, 4 oder 5 nicht:** Die Ampel weiß etwas, aber ein Nutzen für den Bot ist nicht belegt. Nein, mit offener Spur.
- **1 bis 3 nicht erfüllt:** Nein.

Das Siegel bleibt in jedem Fall zu, solange der Auftraggeber nichts anderes sagt. **Meine Erwartung vorher: eher Nein.**

**Nur zum Bericht, entscheidet nichts:** jeder lange Bärenmarkt einzeln, Startmonate, Handel zum Schluss desselben Tages und einen Tag später, Zins auf freies Geld, Käufe und Verkäufe im Jahr, Monat bei gleichem größten Rücksetzer, dieselbe Regel ohne Ampel, alle 24 Varianten und ob eine andere als der Kandidat alles erfüllt.

## Quellen
[Goulding/Harvey/Mazzoleni: Momentum Turning Points, 2023](https://econpapers.repec.org/RePEc:eee:jfinec:v:149:y:2023:i:3:p:378-406) ([Fassung von 2020, daraus die Zahlen](https://benny.aeaweb.org/conference/2021/preliminary/paper/492Ds6fk)) · [Moreira/Muir: Volatility Managed Portfolios](https://www.nber.org/papers/w22208.pdf) · [AQR: Hold the Dip, 2025](https://www.aqr.com/insights/research/alternative-thinking/hold-the-dip)
