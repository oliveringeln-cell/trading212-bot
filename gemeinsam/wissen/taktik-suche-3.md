# Taktik-Suche 3: Frühwarner aus anderen Quellen

Stand: 2026-12-29 · Oliver · Werkzeug: `sim/suche/` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Vorgänger: `taktik-suche-1.md`, `taktik-suche-2.md`

**Zwischenstand 29.12.2026, 21:20 Uhr.** Alle drei Familien sind gerechnet, alle drei sind gescheitert, alle Siegel bleiben zu. Der ausführliche Teil zu H und G folgt.

| Familie | Varianten | Zufall 4 Wochen (erlaubt 1 %) | Zufall 12 Wochen (erlaubt 5 %) | Warner verschoben (erlaubt 5 %) | Gates 2013–2020 | besser als A | Siegel | Urteil |
|---|---|---|---|---|---|---|---|---|
| F Marktbreite | 33 | 70 %, nein | 70 %, nein | 87 %, nein | 2 von 20 bestehen | nein | bleibt zu | **gescheitert** |
| H Kreditklima | 39 | 91 %, nein | 98 %, nein | 96 %, nein | 1 von 20 besteht | nein | bleibt zu | **gescheitert** |
| G Angst-Kurve | 36 | 96 %, nein | 98 %, nein | 94 %, nein | 8 von 20 bestehen | nein | bleibt zu | **gescheitert** |

## Familie F, Marktbreite: gescheitert

**Ausgewählt hat die Suche:** Kandidat A, aber nur das halbe Soll, solange weniger als 30 % der S&P-500-Firmen über ihrem 50-Tage-Durchschnitt liegen (Mittel aus 10 Tagen).

**2013–2020 sieht das gut aus, es ist aber Zufall.**
- Alle sechs Gates sind bestanden, der Calmar ist höher als bei A (1,03 gegen 0,88).
- Alle drei Zufallsproben fallen durch. In 87 von 100 Fällen war derselbe Warner zur **falschen** Zeit sogar besser als zur richtigen.
- Über 1999–2020 ist die Regel schlechter als A (Calmar 0,21 gegen 0,24), ab 2003 und ab 2008 auch. Von 33 Varianten schlägt keine A in beiden Zeiträumen.
- Der Vorteil 2013–2020 stammt aus zwei Ereignissen: März 2020 (+2,2 Punkte) und Herbst 2018 (+1,1). Handelt man zum Schluss statt zur Eröffnung oder einen Tag später, ist er weg.

**Warum es nicht klappt**
1. **Die Warnung kommt nach dem Absturz, nicht davor.** An keinem der drei großen Hochs hat die Regel gewarnt.

   | Hoch des Nasdaq-100 | erste Warnung | Nasdaq da schon |
   |---|---|---|
   | 27.3.2000 | 28.3.2001 | −63 % |
   | 31.10.2007 | 26.11.2007 | −9 % |
   | 19.2.2020 | 5.3.2020 | −8 % |

2. **Danach ging es meist aufwärts.** In den 20 Tagen nach einem Warntag stieg der Nasdaq 2013–2020 im Schnitt um 4,6 %, sonst um 1,3 %. Schlechte Breite zeigt eher das Ende eines Rückgangs an als den Anfang.
3. **A ist dann meist schon draußen:** an 73 % der Warntage hatte A ohnehin nichts mehr im Depot.
4. **Vor 2000 stimmte die Idee, half aber nicht.** Von Oktober 1999 bis zum Hoch im März 2000 lagen im Schnitt nur 35 % der Firmen über ihrem 200-Tage-Durchschnitt. In dieser Zeit hat sich der Nasdaq-100 aber noch fast verdoppelt (+95 %). Als er dann fiel, erholten sich die übrigen Aktien, und die Breite gab Entwarnung: Von April 2000 bis Juni 2001 lagen 62 % darüber, während der Nasdaq-100 58 % verlor.

## Was die Zufallsproben prüfen

| Probe | bleibt echt | wird zerstört | Schwäche |
|---|---|---|---|
| 1. Kurse und Warner aus denselben 4-Wochen-Stücken | was innerhalb von 4 Wochen zusammen passiert | lange Trends und jede Vorwarnung, die länger als 4 Wochen reicht | „A mit Bremse“ kann bestehen, nur weil A besteht |
| 2. dasselbe mit 12-Wochen-Stücken | auch kurze Trends | lange Trends, lange Vorwarnung | wie oben |
| 3. nur der Warner im Kreis verschoben | Kurse, A, Zahl und Länge der Warnungen | nur der Zeitbezug | Warnungen dauern Monate, deshalb gibt es nur rund 20 bis 40 wirklich verschiedene Verschiebungen. p ist grob |

Probe 3 ist die entscheidende für unsere Frage. Nur sie lässt A genau so gut, wie er war, und fragt: Kommt es darauf an, WANN gewarnt wird?

## Datenlücken

**Marktbreite**
- **Es fehlen vor allem die Verlierer.** 732 Firmen waren von Mitte 1997 bis 2020 im S&P 500. Für 209 davon hat Yahoo keine Kurse mehr, meist wurden sie gekauft oder gingen pleite. 420 kommen aus dem Kerzen-Archiv, 103 frühere Mitglieder haben wir neu geholt (nur bis Ende 2020).
- **Die Breite sieht deshalb eher zu gesund aus,** in den ersten Jahren um geschätzt 3 bis 4 Punkte. Das spricht vermutlich eher gegen den Warner als für ihn. Sicher ist das nicht.
- **19 Kürzel früherer Mitglieder gehören heute einer anderen Firma** (z. B. SUN, GENZ, KG, BEAM). Sie sind gesperrt. Geprüft haben wir dafür alle 132 früheren Mitglieder mit Kursen: Firmenname und erster Handelstag bei Yahoo gegen die Mitgliederliste.
- **Die Mitgliederliste selbst hat Lücken vor 2007.** Für 1999 nennt sie nur 403 von 500 Firmen.
- **Das Kerzen-Archiv enthält nur die heutigen Mitglieder** (Tageskerzen für 526 Titel). In `betrieb.md` steht „aller heutigen und früheren S&P-500-Titel“, das stimmt nicht.

**Kreditklima:** FRED veröffentlicht erst am Folgetag. Gerechnet ist mit zwei Handelstagen Verzug. Kein Tag fehlt.

**Angst-Kurve:** VIX3M gibt es erst ab dem 17.7.2006. Vorher steht dort ein Ersatz: 65 + 0,29 × (100 × VIX / 63-Tage-Durchschnitt des VIX), angepasst an 2006 bis 2012 (Gleichlauf 0,79).

## Vorab festgelegt (29.12.2026, Commit `fb9a4ee`)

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
