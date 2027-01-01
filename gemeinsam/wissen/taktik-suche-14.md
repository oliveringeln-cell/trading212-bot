# Taktik-Suche 14: Orders von A besser timen

Stand: 2027-01-01 · Oliver · **bis 2012 gerechnet, Kandidat steht fest, „Prüfen“ noch nicht gerechnet** · Werkzeug: `sim/suche/runde14.py` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Vorgänger: `taktik-suche-1.md` (dort steht, was Kandidat A genau macht)

**Frage:** Kandidat A handelt rund 27-mal im Jahr, immer am Morgen nach dem Signal. Verkauft wird meist direkt nach einem Rückgang, gekauft direkt nach einem Anstieg. Hilft es, eine Order höchstens ein paar Tage zurückzuhalten, wenn der Markt gerade stark in ihre Richtung gelaufen ist? Also nach einem heftigen Rückgang mit dem Verkauf auf eine Gegenbewegung warten, nach einem heftigen Anstieg mit dem Kauf.

**Warum das gehen könnte:** Seit etwa 1999 drehen große Aktienindizes auf Sicht von ein paar Tagen etwas häufiger um, als dass sie weiterlaufen (Baltussen u. a. 2019, 20 Indizes). In Panik wird Liquidität teuer bezahlt (Nagel 2012). Und es kostet fast nichts: Anders als beim verworfenen Dip-Kauf (H2) kommen keine Orders dazu, sie kommen nur später. Dieselbe Idee für langsame Strategien beschreiben Israelov/Katz 2011.

**Warum es scheitern könnte:** Vor 1999 war es am Folgetag eher umgekehrt, der Markt lief weiter. Andere Arbeiten finden nach starken Tagen gar nichts oder eher ein Weiterlaufen (Lasfer u. a. 2003, Brandi 2020, Amini u. a. 2021). Nach Veröffentlichung schrumpfen solche Muster (Quantpedia 2026 zum „Internal Bar Strength“: von 18 auf 5 % im Jahr, ohne Kosten). Und ein Absturz geht manchmal einfach weiter (1987, 2008, 2020).

**Vorher bekannt**
- Alle Orders von A einen Tag später (`taktik-suche-1.md`, `-10.md`): 2013–2020 schlechter (0,97 statt 1,08 % im Monat, Calmar 0,58 statt 0,88), 1972–2020 etwas besser (Calmar 0,39 statt 0,34). Zum Schluss desselben Tages: 0,69 und 0,39.
- Dip-Kauf am Index (H2): verworfen, je Kauf blieben 0,1 bis 0,26 % vor Kosten, mit den Jahren weniger.
- Gezählt ist schon, wie viele Orders es wären, aber nicht, was danach geschah: Je nach Markt kommen bei Grenze 1,0 rund 60 % der Verkäufe direkt nach einem starken Rückgang und rund 50 % der Käufe direkt nach einem starken Anstieg, zusammen rund 16 Orders im Jahr.
- Große Kursverläufe (1987, 2000–2003, 2008, 2020, 2022) kennt jeder. Die Messwerte von Baltussen u. a. reichen bis 2016, also in „Prüfen“ hinein.

## Die Regel und ihre 24 Varianten
- **Order fällig:** A würde heute handeln (Abstand zum Soll über 10 Punkte, oder Soll 0 und es ist noch etwas da).
- **Maß für „stark gelaufen“:** Kursänderung der letzten n Schlusskurse, geteilt durch (Tages-Schwankung der letzten 20 Tage × Wurzel aus n). Die Schwankung ist dieselbe, mit der A bremst. Nur Schlusskurse vor dem Handelstag.
- **Warten beginnt:** Verkauf fällig und Maß unter −g, oder Kauf fällig und Maß über +g.
- **Warten endet** nach höchstens M Tagen, oder vorher (a) sobald das Maß die Grenze nicht mehr überschreitet oder (b) erst sobald das Maß das Vorzeichen gewechselt hat, also nach einer echten Gegenbewegung. Ob (a) oder (b), entscheidet die Eichung mit erfundenen Kursen (unten), nicht das echte Ergebnis.
- **Während des Wartens** gilt immer das neueste Soll von A. Will A nicht mehr handeln, entfällt die Order. Dreht die Richtung, beginnt alles neu. Nie mehr als das Soll von A.

| Zahl | Werte |
|---|---|
| n, Tage für das Maß | 1, 3 |
| g, Grenze | 1,0, 1,5 |
| M, höchstens so viele Tage warten | 2, 4 |
| Seite | nur Verkäufe, nur Käufe, beide |

Zusammen 24. n = 2 kommt als Nachbar bei den Gates vor. Kosten 0,1 % je Rundreise, Handel zur Eröffnung, wo es nur Schlusskurse gibt, zum Schluss (wie bei A).

## Auswahl auf „Lernen“ (bis 2012)
- **Zehn Märkte:** US-Gesamtmarkt (French, ab 1927), Nasdaq, S&P 500, DAX, FTSE, CAC, SMI, AEX, Nikkei, Hang Seng. **Welt-Depot** = an jedem Tag das Mittel aller Märkte, die es schon gibt.
- **Auswahlmaß „Vorsprung“** wie in Suche 10: Punkte im Monat mehr als A, wenn beide gleich stark schwanken, im Welt-Depot.
- **Mitte statt Spitze:** Glatter Wert = Mittel aus der Variante und ihren drei Nachbarn im Raster (n, g oder M anders, gleiche Seite). **Kandidat ist der höchste glatte Wert.** Er wird committet, bevor „Prüfen“ gerechnet wird.

## Die Probe: gleich viele Orders gleich lange zur falschen Zeit
Der Unterschied zwischen Variante und A ist an jedem Tag ein Stück Anteil, das wegen des Wartens noch da ist oder noch fehlt. Dieses Muster aus Wartezeiten wird für alle Märkte und Varianten gemeinsam um eine zufällige Zahl von Tagen im Kreis verschoben, getrennt in „Lernen“ und „Prüfen“, mindestens 60 Tage. So bleiben Zahl, Länge und Größe der verschobenen Orders und der Gleichlauf der Märkte erhalten, nur das „direkt nach einer starken Bewegung“ ist weg. Gewartet wird vor allem in unruhigen Zeiten. Damit die Probe deshalb nicht zu leicht wird, wandert die Größe in Einheiten der üblichen Tages-Schwankung mit. Gesparte Kosten bleiben gleich. 2.000 Verschiebungen, in jeder wird die ganze Auswahl wiederholt.
- **Probe 1:** höchster glatter Vorsprung bis 2012. Erlaubt sind 5 %.
- **Probe 2:** Vorsprung des Gewählten bis 2012 und 2013–2020, der kleinere von beiden. Erlaubt sind 5 %.

**Nach der Eichung strenger gemacht (2027-01-01, vor der ersten echten Variante):** Diese Probe allein ist zu leicht. Auch ganz ohne Umkehr bestanden 64 bis 69 % der erfundenen Fassungen Probe 1 und 44 bis 47 % Probe 2. Zwei Dinge helfen dem Warten nämlich immer ein wenig: Manche Order entfällt, das spart Gebühren. Und wer Käufe nach starken Tagen aufschiebt, hält an besonders unruhigen Tagen weniger, das sieht bei gleicher Schwankung gut aus. Mit Umkehr hat beides nichts zu tun. Deshalb kommt ein zweiter Maßstab dazu, und der Kandidat muss **beide** schaffen:
- **Probe 1 und 2 gegen Kurse ohne Umkehr:** dieselbe ganze Suche in 2.000 erfundenen Kursverläufen ohne Umkehr (so gebaut wie in der Eichung, neue Lose). Erlaubt sind je 5 %. Hier bestehen ohne Umkehr 4 bis 6 % je Probe und unter 1 % alle Bedingungen zusammen.

**Warum nicht die üblichen 4- und 12-Wochen-Stücke?** In einem Stück von vier Wochen bleibt jede Umkehr von ein bis drei Tagen erhalten. Der Zufall hätte dann denselben Vorteil wie die echte Zeit, und die Probe könnte nichts messen.

## Was als besser zählt
**Besser als A** nur, wenn alles gilt:
1. „Lernen“: Vorsprung des Kandidaten über null in beiden Hälften (je Markt in der Mitte geteilt, dann gemittelt) und in mindestens 7 von 10 Märkten.
2. Beide Proben bestanden, gegen die falsche Zeit und gegen Kurse ohne Umkehr.
3. Alle sechs Gates 2013–2020 mit dem echten ETF. Nachbarn: die acht von A, dazu n, g und M je einen Schritt weiter (n ± 1, g ± 0,5, M ± 1).
4. Höherer Calmar als A 2013–2020 (SXRV.DE) **und** 1972–2020 (Nasdaq in Euro), mit einfachen und mit doppelten Kosten.
5. Auch ohne Februar bis Juni 2020 bleibt der Vorsprung 2013–2020 über null, im ETF und im Welt-Depot. Ein einziger Absturz darf das Ergebnis nicht tragen.

**Siegel (ab 2021):** öffnet diese Suche nicht. Gilt alles, wird es gemeldet und ein Mensch entscheidet.

**Nur zum Bericht, entscheidet nichts:** Vorsprung je Jahrzehnt, US-Branchen ab 1926, die drei schlimmsten Fälle, Startmonate, Handel zum Schluss und einen Tag später, Monat bei gleichem größten Rücksetzer (Maß: A mit halbem Einsatz), danach die übrigen Varianten auf „Prüfen“ zur Ansicht.

## Zuerst die Eichung: Könnte ein guter Fund überhaupt bestehen?
**Erfundene Kurse, kein Blick auf echte Ergebnisse.** Jeder Tag behält seine Größe, aber ob er über oder unter dem langsamen Trend (Mittel aus 121 Tagen) liegt, wird neu ausgelost, am selben Datum für alle Märkte gleich. So bleiben Trends, unruhige Zeiten, Absturztage und Gleichlauf, aber die letzten Tage sagen nichts mehr über die nächsten. Dann wird Umkehr eingepflanzt: Jeder Tag holt einen festen Teil der Bewegungen der letzten vier Tage zurück, je Index so viel, wie Baltussen u. a. (Tabellen 1 und 2) gemessen haben. Stufen: keine Umkehr, wie gemessen (vor und nach März 1999 verschieden), immer so stark wie seit 1999, halb und doppelt so stark. Je Stufe 400 Fassungen, und jede durchläuft die ganze Suche: Auswahl, beide Proben, alle Bedingungen außer den Gates gegen Halten (A steht in erfundenen Kursen anders zu Halten als in echten). An ihre Stelle tritt: größter Rücksetzer höchstens 1,28-mal so tief wie bei A (20 statt 15,6 %).

**Abbruch-Regel, vorab:** Mit echten Kursen wird nur gerechnet, wenn beides stimmt:
1. **Ohne Umkehr fällt man durch:** Jede Probe besteht höchstens jede 20. Fassung (gemessen bis 7 %, weil 400 Fassungen selbst schwanken). Sonst wird zuerst die Probe strenger gemacht.
2. **Mit Umkehr kommt man durch:** Ist sie in der ganzen Zeit so stark wie seit 1999 gemessen (günstig gerechnet), erfüllt mindestens jede zweite Fassung alle Bedingungen.

Sonst ist hier Schluss. Ein Nein käme dann auch bei echter Umkehr meistens heraus und würde nichts sagen.

**(a) oder (b):** Es gilt die Warte-Art, bei der in der Stufe „wie gemessen“ mehr Fassungen alle Bedingungen erfüllen, bei weniger als 5 Punkten Unterschied (a).

Muss vor der ersten echten Variante etwas an Probe oder Eichung geändert werden, steht es hier mit Grund.

### Ergebnis der Eichung (2027-01-01)
| Von 400 erfundenen Fassungen bestehen, in % | Probe 1 | Probe 2 | alle Bedingungen | Vorteil im ETF 2013–2020, Punkte im Monat |
|---|---|---|---|---|
| keine Umkehr | 4 | 5 | 0,5 | −0,02 |
| halb so stark wie seit 1999 gemessen | 88 | 68 | 39 | +0,08 |
| wie gemessen, vor und nach 1999 verschieden | 75 | 87 | 59 | +0,14 |
| wie seit 1999 gemessen, in der ganzen Zeit | 100 | 96 | **81** | +0,15 |
| doppelt so stark | 100 | 100 | 99 | +0,31 |

Proben hier gegen Kurse ohne Umkehr, Warte-Art (b). Mit (a): 1, 43, 53, 81 und 97 % bei „alle Bedingungen“.
- **Beide Punkte der Abbruch-Regel sind erfüllt**, es geht mit echten Kursen weiter.
- **Warte-Art (b), bis zur Gegenbewegung:** In der Stufe „wie gemessen“ bestehen 5 Punkte mehr als mit (a) (75,8 gegen 70,8 %, mit dem strengeren Maßstab 58,8 gegen 52,5 %).
- **So viel Umkehr braucht es:** Damit man auf dem Konto 0,08 Punkte im Monat sieht (8 € bei 10.000 €), muss der Kurs je verschobener Order im Schnitt rund 0,25 % zurückkommen. Mit Umkehr wie in der Literatur wären es knapp 0,5 % und 12 bis 15 € im Monat.

## Kandidat, festgehalten vor „Prüfen“ (2027-01-01)
Bis 2012 lag **keine** der 24 Varianten vor A: Vorsprung im Welt-Depot −0,008 bis −0,071 Punkte im Monat. Den höchsten glatten Wert (−0,014) hat **„nur Käufe, Maß 3 Tage, Grenze 1,5, höchstens 2 Tage warten“**. Das ist der Kandidat.

Probe 1 ist nicht bestanden: 99,95 % der falschen Zeiten und alle 2.000 Kursverläufe ohne Umkehr waren mindestens so gut, erlaubt sind 5 %. „Nicht besser als A“ steht damit schon fest. „Prüfen“ wird trotzdem einmal gerechnet, wie angemeldet, für den Bericht.

## Quellen
[Baltussen/van Bekkum/Da 2019](https://personal.eur.nl/vanbekkum/2018%20JFE%20BaltussenVanBekkumDa.pdf) · [Nagel 2012](https://econpapers.repec.org/RePEc:oup:rfinst:v:25:y:2012:i:7:p:2005-2039) · [Israelov/Katz 2011](https://rpc.cfainstitute.org/en/research/financial-analysts-journal/2011/to-trade-or-not-to-trade-informed-trading-with-short-term-signals-for-long-term-investors) · [Lasfer u. a. 2003](https://cris.haifa.ac.il/en/publications/short-term-reaction-of-stock-markets-in-stressful-circumstances/) · [Brandi 2020](https://www.bcb.gov.br/pec/wps/ingl/wps529.pdf) · [Amini u. a. 2021](https://eprints.whiterose.ac.uk/170132/3/European%20Journal%20of%20Finance%20accepted.pdf) · [Quantpedia 2026](https://quantpedia.com/buy-the-panic-skip-the-euphoria-the-internal-bar-strength-effect-thirteen-years-later-2013-2026/)
