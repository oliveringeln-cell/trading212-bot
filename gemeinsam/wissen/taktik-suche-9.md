# Taktik-Suche 9: die Schwankung besser messen

Stand: 2026-12-30 · Oliver · **angemeldet, noch nichts gerechnet** · Werkzeug: `sim/suche/` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv`

**Frage:** Kandidat A hält vom Nasdaq-ETF den Anteil Trend-Drittel × min(1, 20 / s). s ist die *Schwankung*: wie stark die letzten 20 Tagesrenditen gestreut haben, aufs Jahr gerechnet. Wird A besser, wenn s genauer vorhersagt, wie stark es in den nächsten Tagen schwankt?

**Warum das gehen könnte:** Hoch und Tief eines Tages verraten mehr als der Schluss allein (Parkinson 1980). Frische Tage sagen mehr als alte (RiskMetrics 1996, Corsi 2009, „HAR“). Nach fallenden Tagen schwankt es mehr als nach steigenden (Glosten u. a. 1993). Optionspreise enthalten, was die Börse erwartet (VIX, für den Nasdaq VXN).

**Vorher bekannt**
- Vorprobe mit geschenkter Zukunft (Calmar im Mittel über den ETF 2013–2020 und neun Märkte bis 2020): A 0,29. Ist ein Viertel des Wegs zur Zukunft bekannt 0,33, die Hälfte 0,36, alles 0,43. Es ist also etwas zu holen, aber wenig.
- A mit 10, 40, 60 oder 120 statt 20 Tagen ist seit Suche 1 im Gewinn gerechnet. Der VIX als Frühwarner auf A ist in Suche 3 gescheitert.

**Grundsatz:** Ausgewählt wird nach der **Vorhersage**, nicht nach dem Gewinn. Das Programm rechnet den Gewinn erst, wenn die Wahl gespeichert ist.

## Die 22 Messungen, von einfach nach aufwendig

Jeder Tag liefert einen Tageswert: bei S die quadrierte Tagesrendite, bei H ln(Hoch / Tief)² / (4 · ln 2). Hoch ist dabei das Höchste, Tief das Tiefste aus Tageshoch, Tagestief, Schluss und Vortagesschluss. So zählen Kurslücken mit, und man braucht keine Eröffnung (alte Indexdaten haben oft keine echte). Messung = Wurzel aus dem Mittel der Tageswerte, mal √252, mal 100. Alles aus Kursen bis zum Abend des Signaltags.

| Nr. | Kürzel | Messung |
|---|---|---|
| 1 | S20 | **A heute:** Standardabweichung der letzten 20 Tagesrenditen |
| 2, 3 | S10, S60 | dasselbe mit 10 und 60 Tagen |
| 4, 5 | SG94, SG97 | alle früheren Tage, jeder zählt 6 % (3 %) weniger als der Tag danach |
| 6 | SM | Mittel aus dem letzten Tag, den letzten 5 und den letzten 20 Tagen (HAR mit gleichen Gewichten) |
| 7 | SF | wie SG94, ein fallender Tag zählt doppelt so viel wie ein steigender |
| 8, 9, 10 | H20, H10, H5 | Hoch-Tief, Mittel aus 20, 10, 5 Tagen |
| 11, 12 | HG94, HG97 | Hoch-Tief, gewichtet wie Nr. 4 und 5 |
| 13, 14 | HM, HM60 | Hoch-Tief, Mittel aus 1, 5, 20 Tagen und aus 5, 20, 60 Tagen |
| 15 | HF | wie HG94, ein fallender Tag zählt doppelt so viel wie ein steigender |
| 16 | HL | Hoch-Tief mit gelernten Gewichten: Ausgleichsrechnung in Logarithmen aus 1, 5, 20, 60 Tagen und dem eigenen langen Durchschnitt, Ziel sind die nächsten 20 Tage. Jeden 1. Januar neu aus allen neun Märkten und allen bis dahin abgeschlossenen Fenstern, ab 2013 eingefroren |
| 17 | V | Optionen: ^VIX für den S&P 500, VXN für den Nasdaq (FRED `VXNCLS`, ab Februar 2001) |
| 18–21 | VS, VH, VG, VM | je zur Hälfte V und S20, H20, HG94, HM (geometrisches Mittel) |
| 22 | VL | wie HL, dazu V, gelernt aus den beiden US-Märkten |

## Schritt 1: Daten
- **Unechter Tag:** Hoch oder Tief fehlt, Hoch = Tief, oder Hoch und Tief liegen beide genau auf Eröffnung, Schluss oder Vortagesschluss. Ein Kalenderjahr mit mehr als 20 % unechten Tagen fällt weg und wird im Bericht genannt.
- **Zu weite Spanne:** Ein Jahr fällt auch weg, wenn Hoch und Tief im Mittel mehr Schwankung anzeigen als die Schlusskurse (Jahresmittel des Tageswerts H über dem von S). Bei gleichzeitig gemessenen Kursen kommt das nicht vor.
- In echten Jahren gilt an einem Tag ohne brauchbares Hoch und Tief der Tageswert S. Dasselbe bei einer Spanne über 20 % und einer Tagesrendite unter 5 % (Datenfehler, wird genannt).
- Messungen unter 1 % im Jahr gelten als 1 %. Kurse nur bis 2020-12-31.

**Zwei Änderungen nach der Datenprüfung, vor der ersten Vorhersage-Rechnung (Anmeldung: Commit `6c15427`)**
1. Der VXN kommt von FRED statt von Yahoo. Yahoo hat bis September 2003 Werte nach der alten Formel der Börse, im Mittel 11 % höher. Seitdem sind beide gleich.
2. Die Regel „zu weite Spanne“ kam dazu. Beim S&P 500 zeigen Hoch und Tief 1962 bis 1981 das 1,3- bis 4,5-Fache der Schwankung aus den Schlusskursen, danach und in allen anderen Märkten und Jahren das 0,5- bis 0,9-Fache. Vermutlich wurden sie früher aus den Hochs und Tiefs der einzelnen Aktien zusammengesetzt. Ein solcher Bruch hätte jede Hoch-Tief-Messung zu Unrecht schlecht aussehen lassen.

## Schritt 2: Wer sagt am besten voraus?
- **Ziel:** die Schwankung der nächsten 10 und der nächsten 20 Tage, gerechnet wie bei A.
- **Vorhersage** = Messung × Faktor. Der Faktor gleicht aus, dass manche Messung immer zu hoch liegt (VIX). Er ist das geometrische Mittel aus eingetroffen / gemessen über alle schon abgeschlossenen Fenster davor (mindestens 500), kennt also nur die Vergangenheit. Für alle Messungen gleich, auch für A.
- **Fehler** eines Tages = ln(eingetroffen) − ln(Vorhersage). *Typischer Fehler* = Wurzel aus dem Mittel der quadrierten Fehler.
- **Auswahlmaß: Weg zur Zukunft = 1 − typischer Fehler der Messung / typischer Fehler von A.** 0 % = so gut wie A, 100 % = perfekt, 25 % = „ein Viertel Zukunft“ aus der Vorprobe (dort ist jeder Fehler genau ein Viertel kleiner). Je Markt und Zeitraum an denselben Tagen für alle Messungen, dann das einfache Mittel über neun Märkte und beide Zeiträume.
- **Wahl auf „Lernen“ (Fenster bis Ende 2012 abgeschlossen):** erst unter Nr. 2 bis 16. Es gewinnt die kleinste Nummer, die mindestens 90 % vom Weg der besten schafft (Gleichstand = die einfachere). Schafft keine mehr als 0 %, ist die Suche zu Ende.
- **Optionen (Nr. 17 bis 22)** gibt es nur für die USA. Sie werden an ihren gemeinsamen Tagen mit dem Sieger verglichen, die beste nach derselben 90-%-Regel. Sie ersetzt ihn nur, wenn sie in beiden US-Märkten und bei beiden Zeiträumen besser ist (4 von 4) und er weniger als 90 % ihres Wegs schafft. Der Sieger ohne Optionen läuft dann als Zweiter mit, entscheidet aber nichts.
- **Bestätigung auf „Prüfen“ (2013–2020), einmal, nur mit der gewählten Messung:** Alle Märkte gemeinsam werden in Stücken von 60 Wochentagen neu gezogen, 10.000-mal. Bestätigt = der Weg liegt in mindestens 95 % der Ziehungen über null. Stücke von 120 Tagen stehen nur daneben.

## Schritt 3: Erst danach der Gewinn
- Die gewählte Messung ersetzt s in A, sonst bleibt alles gleich (Ziel 20, Schwelle 10 Punkte). Vorher wird sie mit einem festen Faktor k malgenommen, so dass der mittlere Einsatz von A auf dem Nasdaq vom ersten Tag der Messung bis Ende 2012 gleich bleibt. Andere Märkte bekommen ihr k genauso.
- **Besser als A** heißt: höherer Calmar als A beim ETF 2013–2020 **und** in der langen Zeit (Nasdaq in Euro nachgebaut, vom ersten Tag der Messung bis 2020, A über dieselben Tage), mit einfachen **und** mit doppelten Kosten.
- **Nachbarn für das Gate (8):** Durchschnitte, Ziel (15, 25), Schwelle (5, 20) wie bei A, dazu die Messung einen Schritt kürzer und länger. Leitern: Tage 3–5–10–20–40–60, Gewichtung 0,90–0,94–0,97, Mischung 1/5/10 – 1/5/20 – 5/20/60 – 10/40/120, Anteil der Optionen 25–50–75 %, gelernt auf 10–20–40 Tage. V allein hat nur die sechs von A.
- Dazu: Monat bei gleichem größten Rücksetzer wie A mit halbem Einsatz, die anderen acht Märkte, Startmonate, Handel zum Schluss und einen Tag später.
- **Gewinn-Probe** (Suchregeln, „Bremse auf A oder Zusatz zu A“, ersetzt den Zufallsvergleich aus Schritt 4): Das Verhältnis neue / alte Messung wird 1.000-mal um mindestens ein Jahr im Kreis verschoben. Die Bremse wird dann genauso oft und genauso stark korrigiert wie in echt, nur zur falschen Zeit. Gezählt wird der Calmar geteilt durch den von A, im schlechteren der beiden Zeiträume. Bestanden: höchstens 5 % sind mindestens so gut. Die Fassung aus Suche 3 (die ganze Messung verschoben) steht nur daneben. Sie ist zu leicht, weil der Bremse dort auch fehlt, was A heute schon kann.
- **Taugt die Gewinn-Probe hier überhaupt?** 200 erfundene Messungen, die ein Viertel des Wegs zur Zukunft schaffen und sich sonst so oft irren wie unsere, laufen durch dieselbe Probe. Bestehen weniger als 80 %, sagt ein Nein der Probe nichts. Dann entscheidet sie nicht mit. Dasselbe wird für „ohne Können“, „so gut wie unsere“, 10 % und 50 % berichtet.

## Siegel (ab 2021)
Es geht nur auf, wenn alles gilt: Vorhersage bestätigt, alle sechs Gates 2013–2020, besser als A (siehe oben), Gewinn-Probe bestanden (falls sie taugt). Dann ein Lauf mit der einen gewählten Fassung. Bestanden wäre er mit allen Gates und höherem Calmar als A ab 2021. Fehlt eine Bedingung, bleibt es zu.

## Nebenfragen, entscheiden nichts
Alle Messungen auf „Prüfen“ und im Gewinn (Hängt der Gewinn überhaupt an der Güte?), was 5, 10, 25, 50 und 100 % Zukunft an zehn Orten bringen, und ob ein anderes Fehlermaß (QLIKE) dieselbe Wahl träfe.
