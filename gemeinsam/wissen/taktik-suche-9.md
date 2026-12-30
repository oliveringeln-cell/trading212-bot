# Taktik-Suche 9: die Schwankung besser messen

Stand: 2026-12-30 · Oliver · Werkzeug: `sim/suche/` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Vorgänger: `taktik-suche-1.md` bis `taktik-suche-7-nachkauf.md`

## Kurzfassung

**Frage:** Kandidat A, unsere beste Taktik, hält den Nasdaq-ETF nur im Aufwärtstrend und umso weniger davon, je stärker die Börse schwankt (seine „Bremse“). Diese *Schwankung* misst er grob: wie weit die Renditen der letzten 20 Tage streuen. Aus Hoch und Tief jedes Tages oder aus Optionspreisen (VIX) lässt sie sich genauer vorhersagen. Wird A damit besser?

**Antwort: Nein.** Die gewählte Messung sagt die Schwankung der nächsten Wochen deutlich und sicher besser voraus als die alte. Am Gewinn ändert das nichts. A bleibt, wie es ist. Das Siegel (die zurückgehaltenen Kurse ab 2021) bleibt zu.

| | A heute | A mit der neuen Messung | Nasdaq halten |
|---|---|---|---|
| Vorhersage 2013–2020: typischer Fehler | Faktor 1,68 | Faktor 1,53 | |
| **ETF 2013–2020: Calmar** | **0,88** | **0,84** | 0,84 |
| dasselbe mit doppelten Kosten | 0,85 | 0,81 | 0,84 |
| Ø Monat bei gleichem größten Rücksetzer (−8,1 %) | 0,56 % | 0,53 % | |
| **2001–2020, Nasdaq in Euro: Calmar** | **0,25** | **0,26** | 0,12 |
| Ø Monat bei gleichem größten Rücksetzer (−12,4 %) | 0,27 % | 0,27 % | |

*Größter Rücksetzer* = tiefster Fall vom letzten Höchststand. *Calmar* = Jahresrendite geteilt durch den größten Rücksetzer, höher ist besser. *Typischer Fehler:* Sagt A 20 % Schwankung voraus, kommen meist 12 bis 34 %. Mit der neuen Messung sind es 13 bis 31 %. *Neue Messung* = „VG“, halb Optionen auf den Nasdaq (VXN), halb Hoch-Tief-Spanne.

**Warum hilft die bessere Vorhersage nicht?** (hinterher gerechnet: Erklärung, kein Beleg)
1. **Beim ETF entscheidet ein einziger Absturz, Februar bis April 2020.** Dort fiel A am tiefsten (−15,6 %). In der übrigen Zeit ist es fast egal, wie man misst: Hätte jede der 21 neuen Messungen nur in diesen drei Monaten dasselbe gezeigt wie die alte, läge ihr Calmar höchstens 5 % neben dem von A. Mit diesen Monaten sind es bis zu 21 %, nach oben wie nach unten.
2. **Einen Absturz sieht auch die beste Messung nicht kommen.** Teuer wird es, wenn die Bremse schon greift und es danach noch unruhiger wird: 289 von 5.010 Tagen seit 2001. VG zeigte dort nur 5 % mehr als die alte Messung. Eine erfundene, die insgesamt genauso viel über die Zukunft weiß, nur gleichmäßig verteilt, zeigte 12 % mehr. Wüsste VG allein an diesen Tagen so viel, läge der Calmar 24 % (ETF) und 20 % (ab 2001) über A. An den 34 schlimmsten davon („Absturz-Tage“: Die nächsten 20 Tage schwanken mehr als anderthalbmal so stark wie die letzten 20) zeigte VG gar nicht mehr als die alte.
3. **Der Vorsprung ist kleiner als erhofft.** VG schafft 14 % (bis 2012) und 18 % (danach) des Wegs zur perfekten Vorhersage, nicht das Viertel aus der Vorprobe.

**Wie sicher ist das Nein?** Bei VG sicher: Es verfehlt vier der fünf Bedingungen fürs Siegel, drei davon ganz ohne Gewinn-Probe. Für alle 21 gilt es nur bei großen Vorteilen. Die erkennt unsere Gewinn-Probe (siehe unten) meist: Von 100 erfundenen Messungen, die ein Viertel der Zukunft kennen, bestehen sie 96. Von 100, die so viel wissen wie VG, sind es 88. Bei diesen erfundenen ist das Wissen aber gleichmäßig verteilt. Wissen sie wie VG gerade an den teuren Tagen wenig, bestehen nur 38 von 100, obwohl ihr Calmar 11 % über dem von A liegt (bei der Prüfung nachgerechnet). Dass von den 21 echten keine besteht, heißt also: Einen großen Vorteil hat keine, einen kleinen kann die Probe übersehen haben. VG ist auch nicht schlechter als A: Der Rückstand beim ETF hängt an dem einen Absturz, ohne ihn läge VG 1 % vorn. Eine andere Messung kam sehr nahe heran, siehe „Knapp daneben“.

**Empfehlung:** Nichts umstellen und die Messung der Schwankung nicht weiter verfeinern. Suche 3 (Frühwarner) fand auch nichts Belegbares. Viel spricht dafür, dass die Bremse von A mit dem, was man am Abend wissen kann, kaum besser wird.

## Alle 22 Messungen

*Weg zur Zukunft:* um so viel kleiner ist der typische Fehler als bei A. 0 % = wie A, 100 % = perfekt. Ausgewählt wurde nur nach der Spalte „bis 2012“.

| Nr. | Kürzel | Messung | Weg bis 2012 | Weg 2013–2020 | Calmar ETF 2013–2020 | gegen A | gegen A ohne Feb.–April 2020 | Calmar ab 2001 | besser als A in | Gewinn-Probe |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | S20 | **A heute:** Streuung aus 20 Tagen | 0 % | 0 % | 0,88 |  |  | 0,248 |  |  |
| 2 | S10 | dasselbe, 10 Tage | −8,3 % | −7,3 % | 1,05 | +19 % | 0 % | 0,259 | 4 von 9 | 8,4 % |
| 3 | S60 | dasselbe, 60 Tage | −1,2 % | 4,4 % | 0,69 | −21 % | −4 % | 0,274 | 6 von 9 | 91,0 % |
| 4 | SG94 | Schlusskurse, frische Tage zählen mehr (0,94) | 7,0 % | 8,5 % | 0,84 | −5 % | 0 % | 0,252 | 6 von 9 | 49,4 % |
| 5 | SG97 | dasselbe, langsamer (0,97) | 5,1 % | 9,1 % | 0,74 | −16 % | −3 % | 0,260 | 6 von 9 | 83,3 % |
| 6 | SM | Schlusskurse, Mittel aus 1, 5, 20 Tagen | −10,5 % | −6,5 % | 1,07 | +21 % | +1 % | 0,206 | 0 von 9 | 62,1 % |
| 7 | SF | wie SG94, fallende Tage doppelt | 7,6 % | 8,4 % | 0,87 | −1 % | −2 % | 0,245 | 6 von 9 | 26,4 % |
| 8 | H20 | Hoch-Tief, 20 Tage | 7,5 % | 6,9 % | 0,79 | −10 % | +1 % | 0,240 | 5 von 9 | 85,0 % |
| 9 | H10 | Hoch-Tief, 10 Tage | 7,7 % | 7,7 % | 0,91 | +3 % | +4 % | 0,270 | 4 von 9 | 12,6 % |
| 10 | H5 | Hoch-Tief, 5 Tage | 4,3 % | 5,6 % | 1,04 | +18 % | 0 % | 0,264 | 5 von 9 | 7,1 % |
| 11 | HG94 | Hoch-Tief, frische Tage zählen mehr (0,94) | 10,3 % | 11,4 % | 0,78 | −11 % | −1 % | 0,255 | 6 von 9 | 73,9 % |
| 12 | HG97 | dasselbe, langsamer (0,97) | 6,7 % | 10,2 % | 0,73 | −18 % | −1 % | 0,274 | 6 von 9 | 83,7 % |
| 13 | HM | Hoch-Tief, Mittel aus 1, 5, 20 Tagen | 6,7 % | 8,8 % | 1,01 | +15 % | +1 % | 0,259 | 1 von 9 | 9,0 % |
| 14 | HM60 | Hoch-Tief, Mittel aus 5, 20, 60 Tagen | **11,5 %** | 12,7 % | 0,84 | −5 % | 0 % | 0,248 | 6 von 9 | 43,5 % |
| 15 | HF | wie HG94, fallende Tage doppelt | 10,8 % | 11,7 % | 0,82 | −7 % | −2 % | 0,255 | 7 von 9 | 51,8 % |
| 16 | HL | Hoch-Tief, gelernte Gewichte | 11,2 % | 15,0 % | 0,87 | −1 % | −2 % | 0,262 | 5 von 9 | 26,3 % |
| 17 | V | Optionen (VIX, VXN) | 13,1 % | 21,7 % | 0,89 | +1 % | +2 % | 0,274 | 0 von 2 | 15,4 % |
| 18 | VS | halb Optionen, halb S20 | 12,1 % | 15,1 % | 0,89 | +1 % | +1 % | 0,247 | 0 von 2 | 25,9 % |
| 19 | VH | halb Optionen, halb H20 | 13,8 % | 17,6 % | 0,87 | −1 % | 0 % | 0,258 | 0 von 2 | 24,4 % |
| 20 | **VG** | halb Optionen, halb HG94, **gewählt** | **14,2 %** | 18,5 % | 0,84 | −5 % | +1 % | 0,256 | 0 von 2 | 36,9 % |
| 21 | VM | halb Optionen, halb HM | 15,4 % | 20,2 % | 0,96 | +9 % | +1 % | 0,267 | 0 von 2 | 6,0 % |
| 22 | VL | Optionen und Hoch-Tief, gelernte Gewichte | 14,4 % | 20,4 % | 0,92 | +4 % | +3 % | 0,263 | 0 von 2 | 10,1 % |

Weg bei Nr. 2 bis 16 im Mittel über neun Märkte, bei Nr. 17 bis 22 nur USA (dort schafft HM60 bis 2012 12,6 %). „Besser als A in“ zählt Märkte in ihrer eigenen Währung bis 2020.

- **Bessere Vorhersage heißt nicht mehr Gewinn.** Nach Vorhersage und nach Calmar geordnet stehen die 22 in ganz verschiedener Reihenfolge: Gleichlauf 0,09 (ETF) und 0,22 (ab 2001). 1 wäre dieselbe Reihenfolge, 0 gar kein Zusammenhang.
- **Sieben der 21 schlagen A in beiden Zeiträumen,** auch mit doppelten Kosten: S10, H5, H10, HM, V, VM, VL. Das heißt wenig: Von erfundenen Messungen ohne jedes Können schafft es jede fünfte. Über die Märkte in eigener Währung gezählt sind die vier ohne Optionen nur in 14 von 36 Fällen besser als A, die drei mit Optionen in keinem von sechs.

## Bedingungen fürs Siegel

| Vorab festgelegt | VG |
|---|---|
| Vorhersage auf 2013–2020 bestätigt | ja: 18,5 %, in allen 10.000 Ziehungen (neu zusammengewürfelte Zeitabschnitte) über null, 90 % liegen zwischen 14 und 23 % |
| alle sechs Gates (Mindestanforderungen) 2013–2020 | **nein:** mit doppelten Kosten 0,81, Halten hat 0,84. Die anderen fünf ja |
| höherer Calmar als A, ETF und ab 2001 | **nein:** ETF 0,84 gegen 0,88 |
| dasselbe mit doppelten Kosten | **nein:** ETF 0,81 gegen 0,85 |
| Gewinn-Probe höchstens 5 % | **nein:** 36,9 % (A unverändert bekäme 20,1 %) |

Zählt nicht als Bedingung: Das Calmar-Gate (besser als Halten) hält in 9 von 85 Startmonaten (A 24). 3 von 8 Nachbarn (jede Einstellung einen Schritt anders) sind besser als Halten. Handel zum Schluss desselben Tages 0,70 (A 0,69), einen Tag später 0,60 (A 0,58). Mittlerer Einsatz 81,8 % (A 81,4 %), im Mittel 1,7 Punkte Abstand zu A.

**Taugt die Gewinn-Probe?** Sie verschiebt die Korrektur gegenüber A 1.000-mal auf falsche Tage und zählt, wie oft das genauso gut gewesen wäre. Damit ihr Nein etwas sagt, muss eine wirklich gute Messung bestehen. Je 200 erfundene:

| Erfundene Messung | besteht | besser als A in beiden Zeiträumen | Calmar gegen A, ETF / ab 2001 |
|---|---|---|---|
| ohne Können | 7 % | 20 % | 0,97 / 0,99 |
| 10 % des Wegs zur Zukunft | 60 % | 86 % | 1,17 / 1,11 |
| weiß so viel wie VG | 88 % | 98 % | 1,25 / 1,22 |
| **ein Viertel des Wegs (verlangt: 80 %)** | **96 %** | 100 % | 1,29 / 1,26 |
| die Hälfte des Wegs | 100 % | 100 % | 1,48 / 1,51 |
| ein Viertel, aber blind an Absturz-Tagen (nachträglich dazu) | 74 % | 92 % | 1,17 / 1,24 |

## Knapp daneben: VM

VM hatte bis 2012 den größten Weg. Gewählt wurde VG, weil nach der angemeldeten Regel bei fast gleich guten Messungen die einfachere gewinnt. Mit einem anderen gebräuchlichen Fehlermaß (QLIKE) wäre es VM geworden. Beim Gewinn sieht VM besser aus: Calmar ETF 0,96 (A 0,88), ab 2001 0,267 (A 0,248), beides auch mit doppelten Kosten. Beim ETF liegt es in allen 85 Startmonaten vor A, besteht alle sechs Gates und hält das Calmar-Gate in 61 von 85 Startmonaten. **Das Siegel wäre trotzdem zu geblieben: Gewinn-Probe 6,0 %, erlaubt sind 5 %.** Knapper geht es kaum: Zählt man statt 1.000 gezogener alle 4.507 möglichen Verschiebungen, sind es 5,0 %, genau die Grenze. Mit anderen Zufallszahlen hätte VM etwa jedes zweite Mal bestanden. Gegen VM spricht deshalb nicht diese eine Zahl. Vier Gründe, es nicht nachträglich zu nehmen:
1. Es ist die beste von 21. Bei so vielen Versuchen kommt etwa eine auch ohne Können auf 5 %.
2. Der Vorsprung beim ETF hängt an dem einen Absturz: Ohne Februar bis April 2020 bleiben 1 statt 9 %.
3. Im S&P 500 (1990–2020) ist VM schlechter als A (0,193 gegen 0,208), auf dem Nasdaq in Dollar statt in Euro auch (8 % weniger Calmar).
4. Selbst wenn es echt wäre: Bei gleichem Rücksetzer sind es 0,05 und 0,02 Punkte im Monat mehr, auf 10.000 € also 5 € und 2 €.

## Andere Märkte und Daten
- **VG** gibt es nur in den USA: S&P 500 1990–2020 Calmar 0,199 (A 0,208), S&P-500-ETF in Euro 2013–2020 0,412 (A 0,408).
- **HM60**, die beste ohne Optionen, lief als Zweite mit. Sie sagt in allen neun Märkten besser voraus (2013–2020 10 bis 15 %), der Calmar bleibt gleich: im Mittel 0,206 statt 0,204, beim ETF 0,84 statt 0,88. Gewinn-Probe 44,4 % (hier ab 1985 gerechnet). Wer die Schwankung für etwas anderes vorhersagen will, nimmt besser HM60 als die Streuung aus 20 Tagen. Sie zeigt etwas weniger an, also je nach Markt mal 1,07 bis 1,16.
- **Hoch und Tief** sind unbrauchbar beim S&P 500 bis 1981 (bis 1961 nur Schlusskurse, danach zu weite Spannen), Nasdaq bis 1984, DAX bis 1993, Nikkei bis 1988 und Hang Seng bis 1989. Diese Jahre fehlen in jeder Hoch-Tief-Messung. Danach fehlen je Markt höchstens 7 Tage.
- **VXN** (der VIX für den Nasdaq) kommt von FRED und beginnt im Februar 2001. Die lange Zeit fängt deshalb erst dort an.
- **Vorprobe nachgerechnet:** Calmar im Mittel über den ETF und neun Märkte A 0,29, 10 % der Zukunft geschenkt 0,31, ein Viertel 0,33, die Hälfte 0,36, alles 0,43.

## Was offen ist
1. **Zwei Vorschläge für die Suchregeln** (nicht eingetragen, entscheidet Oliver):
   - Eine Vorprobe mit geschenkter Zukunft ist nur eine Obergrenze, weil sie auch Abstürze vorher kennt. Ein Viertel geschenkt hebt den Calmar beim ETF um 25 %, ohne Februar bis April 2020 nur um 5 %. Also vorher fragen: Weiß die Idee gerade an den teuren Tagen mehr?
   - Bei jeder Variante von A dazuschreiben, was beim ETF ohne Februar bis April 2020 übrig bleibt. Dieser eine Absturz bestimmt dort den Calmar.
2. Das Siegel dieser Familie ist unberührt. Wer VM doch prüfen will, muss es neu anmelden, als einzige Fassung. Bis 2020 ist es verbraucht. Empfehlung: lassen.
3. Nicht geprüft ist die Schwankung aus Minutenkursen, dafür fehlen uns lange Reihen. Auch sie kennt nur, was schon passiert ist, die Empfehlung oben gilt deshalb auch dafür.

**Befehle:** `python -W ignore -m sim.suche.runde9 alles` (rund 6 Minuten, 3 Prozesse), `… runde9 text` druckt alle Tabellen. Test: `python tests/test_suche9.py` (1 Minute). Rohwerte in `data/suche/messung/`, nicht im Repo (Kopie auf Olivers PC: `trading212-daten/forschung/suche-9/`).

## Vorab festgelegt
Angemeldet mit Commit `6c15427`, vor der ersten Rechnung. Zwei Änderungen nach der Datenprüfung, vor der ersten Vorhersage (`77e52dd`, dort steht der volle Text): VXN von FRED statt Yahoo (Yahoo hat bis September 2003 Werte nach alter Formel, im Mittel 11 % höher) und die Regel „zu weite Spanne“.
- **Tageswert:** S = quadrierte Tagesrendite. H = ln(Hoch / Tief)² / (4 · ln 2), Hoch und Tief schließen Schluss und Vortagesschluss ein. **Messung** = Wurzel aus dem Mittel der Tageswerte × √252 × 100, nur aus Kursen bis zum Abend. „Halb Optionen“ = geometrisches Mittel. Gelernte Gewichte: jeden 1. Januar neu aus abgeschlossenen Fenstern, ab 2013 eingefroren.
- **Unbrauchbares Jahr:** mehr als 20 % der Tage mit unechtem Hoch und Tief, oder im Jahresmittel H über S.
- **Vorhersage** = Messung × Faktor, der Faktor gleicht nur das Niveau aus und kennt nur die Vergangenheit. Ziel: Schwankung der nächsten 10 und 20 Tage, gerechnet wie bei A. **Fehler** = ln(eingetroffen / vorhergesagt), typischer Fehler = Wurzel aus dem Mittel der Quadrate, Weg = 1 − typischer Fehler / der von A. Mittel über Märkte und beide Zeiträume.
- **Wahl** nur mit Daten bis 2012: Es gewinnt die kleinste Nummer mit mindestens 90 % vom besten Weg. Optionen ersetzen den Sieger nur, wenn sie in beiden US-Märkten bei beiden Zeiträumen besser sind (VG: 4 von 4). **Bestätigung** einmal auf 2013–2020, neu gezogen in Stücken von 60 Tagen.
- **Einbau in A:** nur s wird ersetzt, durch Messung × k. k (VG 0,998, HM60 1,1446) stellt den mittleren Einsatz bis 2012 auf den von A. Ziel 20, Schwelle 10 Punkte und alles andere bleibt.
- **Gewinn-Probe:** neue / alte Messung mindestens ein Jahr im Kreis verschoben, Calmar gegen A, der schlechtere der beiden Zeiträume zählt. Die leichtere Fassung aus Suche 3 (ganze Messung verschoben) ergäbe 1,1 %, aber A unverändert käme dort auf 0,9 %. Sie sagt hier also nichts.
- **Siegel** nur, wenn alle fünf Bedingungen oben gelten.
