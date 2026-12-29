# Taktik-Suche 3: Frühwarner aus anderen Quellen

Stand: 2026-12-29 · Oliver · Werkzeug: `sim/suche/` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Vorgänger: `taktik-suche-1.md`, `taktik-suche-2.md`

**Angemeldet, noch nicht gerechnet.** Alles unter „Vorab festgelegt“ stand vor der ersten Rechnung im Repo.

## Vorab festgelegt (29.12.2026)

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
