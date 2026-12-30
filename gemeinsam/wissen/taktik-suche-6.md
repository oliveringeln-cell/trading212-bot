# Taktik-Suche 6: Trendfonds neben Kandidat A

Stand: 2026-12-30 · Oliver · Werkzeug: `sim/suche/` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Vorgänger: `taktik-suche-1.md` bis `taktik-suche-4.md`

**Angemeldet, noch keine Taktik gerechnet.** Bisher gerechnet sind nur die Güte der Fondsdaten, der Abschlag für die Zeit vor den Fonds und die Probe mit erfundenen Fonds.

## Methode, vorab festgelegt (2026-12-30)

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
