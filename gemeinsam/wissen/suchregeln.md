# Regeln der Taktik-Suche („simulieren – mutieren“)

Stand: 2026-12-30 · Auftrag Oliver · Gilt für beide Claudes. Aufteilung der Arbeit: `../uebergaben/offen/2026-12-27-oliver-an-dilara-arbeitsteilung.md`

**Warum es Regeln braucht:** Wer genug Varianten probiert, findet immer eine, die zufällig gut aussieht. Diese Regeln sorgen dafür, dass ein Fund echt ist.

## Zeiträume (Tageskerzen)
| Zeitraum | Name | Erlaubt |
|---|---|---|
| bis 2012-12-31 | Lernen | beliebig oft rechnen, hier wird mutiert |
| 2013-01-01 bis 2020-12-31 | Prüfen | Auswahl unter den besten Kandidaten aus „Lernen“ |
| ab 2021-01-01 | Versiegelt | **ein** Blick je Familie, mit **einem** vorher aufgeschriebenen Kandidaten |

Schon verbraucht ist „Versiegelt“ für Index-Trend (H1, H1b), Dip-Kauf (H2), Turn-of-the-Month (H3), Swing, Donchian, IBS, Gap-Drift. Dort zählt als neuer Beleg nur noch der Papierhandel ab 2026-12-28.
Seit 2026-12-30 gilt das auch für die **US-Branchen**: Familie J hat ihr Siegel geöffnet (`taktik-suche-4.md`). Eine spätere Branchen-Familie hat ab 2021 keinen unberührten Zeitraum mehr, dort zählt nur noch der Papierhandel ab ihrer Anmeldung.
Seit 2026-12-30 gilt das auch für **Bitcoin neben Kandidat A** (`taktik-suche-8.md`). Im selben Lauf standen Gold, S&P 500 und Geldmarkt in diesem Platz daneben. Auch sie sind neben A ab 2021 nicht mehr unberührt.

## Ablauf je Familie
1. **Anmelden:** Zeile in `suchprotokoll.csv`, bevor gerechnet wird: Idee, warum sie funktionieren sollte, Kosten.
2. **Mutieren** auf „Lernen“. Jede gerechnete Variante zählt mit, auch schlechte.
3. **Auswählen** auf „Prüfen“. Nicht die beste Variante nehmen, sondern die Mitte eines breiten guten Bereichs.
4. **Zufallsvergleich:** dieselbe Suche mit gleich vielen Varianten auf Zufallsdaten. Weiter nur, wenn das echte Ergebnis besser ist als 95 % der Zufalls-Suchen.
   **Strenger für jede Familie, die nach dem 2026-12-27, 22:00 Uhr angemeldet wird:** besser als 99 % bei 4-Wochen-Stücken **und** besser als 95 % bei 12-Wochen-Stücken, je mindestens 1.000 Zufalls-Suchen. Gemeint sind die zwei Fassungen in `sim/suche/zufall.py`: 4 Wochen „mit Streckung“ (`zufall`), 12 Wochen „ohne Streckung“ (`zusatzprobe`, die strengere: Kandidat A kommt dort auf 20 statt 7 %). Grund: Mit jeder weiteren Familie steigt die Chance auf einen Zufallstreffer. Nach den ersten drei lag sie schon bei rund 14 %.
5. **Siegel öffnen:** ein Lauf. Ergebnis ins Protokoll, auch wenn es schlecht ist. Danach wird an dieser Familie nichts mehr gedreht.
   **Strenger für jede Familie, die nach dem 2026-12-30 angemeldet wird:** Das Siegel geht nur auf, wenn der Kandidat bis 2020 auch **besser als Kandidat A** war. Das heißt: höherer Calmar als A 2013–2020 **und** in der langen Zeit bis 2020 (so weit die Daten reichen, A über dieselben Tage). Grund: Bei Familie J ging es auf, obwohl sie schon hinter A lag. Der Blick konnte an der Empfehlung nichts mehr ändern und hat die US-Branchen ab 2021 verbraucht. Das Programm prüft diese Bedingung noch nicht selbst, also vor dem Festschreiben im Bericht nachsehen („Vorab-Regel“).
   **Zwei Regeln mehr für jede Familie, die nach dem 2026-12-30, 18:00 Uhr angemeldet wird** (Lehren aus Suche 8, `taktik-suche-8.md`):
   - **Erst GitHub, dann öffnen.** Ein Siegel geht erst auf, wenn der Commit mit der festgeschriebenen Datei nach `git fetch` im Zweig auf GitHub liegt. Ist GitHub nicht erreichbar, bleibt es zu. `siegel.oeffnen` prüft das selbst und vergleicht dabei den Inhalt der Datei auf der Platte mit dem auf GitHub.
   - **Bekannte Gewinner.** Stieg ein Markt 2013–2020 stärker als der Nasdaq-100 in Euro, haben wir ihn auch deshalb ausgesucht. Dann bleibt sein Siegel zu, außer der Kandidat liegt auch in neu gewürfelten Wochen mit nur 10 % Anstieg im Jahr im Mittel mindestens 0,1 Punkte im Monat vor A, und zwar in allen vier Rechnungen: Stücke von 4 und von 12 Wochen, je mit voller und mit halber Schwankung, Gleichlauf mit dem Nasdaq 0,4, je 1.000 Märkte (Vorbild: `sim/suche/runde8.py`). Die Hürde ist streng, denn das Würfeln zerstört auch echte lange Trends. „Zu“ heißt deshalb „nicht belegt“, dann zählt nur noch Papierhandel. Bitcoin wäre so zu geblieben.
6. **Gegenrechnung** durch den anderen Claude, nur nach dem Regeltext, ohne den Code anzusehen.
7. **Papierhandel.** Echtes Geld entscheidet Dilara.

## Passt die Probe zur Idee? (für jede Familie, die nach dem 2026-12-30 angemeldet wird)
Grund: In Suche 3 fiel sogar ein perfekter Frühwarner durch alle Proben, weil sie etwas anderes maßen (`taktik-suche-3.md`). Ein Nein sagt nur dann etwas, wenn ein guter Fund hätte bestehen können.
1. **Vorher ausprobieren:** Eine erfundene Fassung der Idee, die mit Absicht etwas über die Zukunft weiß, läuft durch Gates und Proben. Fällt sie auch mit viel Vorwissen durch, braucht die Familie eine passendere Probe. Die wird zusammen mit den Varianten angemeldet, bevor gerechnet wird.
   **Was dabei an Gewinn herauskommt, ist nur eine Obergrenze:** Geschenkte Zukunft kennt auch die Abstürze vorher. In Suche 9 hob ein Viertel davon den Calmar beim ETF um 25 %, ohne Februar bis April 2020 nur um 5 %. Also gleich mitfragen: Weiß die Idee gerade an den teuren Tagen mehr, wenn die Bremse schon greift und es noch unruhiger wird?
   **Auch ganz ohne den Effekt ausprobieren:** Die Probe läuft auch durch erfundene Kurse, in denen es den gesuchten Effekt nicht gibt. Bestehen dann mehr als 5 %, ist sie zu leicht. In Suche 14 waren es mit „zur falschen Zeit“ 64 bis 69 %, weil die Regel nebenbei Gebühren sparte und an wilden Tagen weniger hielt (`taktik-suche-14.md`).
2. **Bremse auf A oder Zusatz zu A:** Die Probe ist der Vorsprung vor A in beiden Zeiträumen, verglichen mit demselben Warner zur falschen Zeit. Erlaubt sind 5 % (`alle_verschoben` in `sim/suche/runde3.py`).
3. **Auswahl unter mehreren Titeln:** Die Probe ist dieselbe Regel mit denselben Handelstagen, aber zufällig gewählten Titeln. Erlaubt sind 5 %. Sonst belohnt sie den Trendfilter und nicht die Auswahl.
4. **Neben jedes Prozent** gehört, was eine Regel ohne Können in derselben Probe bekäme (A unverändert, Halten).

## Gates (nach Kosten, in „Prüfen“ UND „Versiegelt“)
- Calmar (Jahresrendite geteilt durch größten Rücksetzer) besser als Halten desselben Marktes. Bei Einzelaktien: besser als dieselben Titel gleich gewichtet halten.
- Größter Rücksetzer höchstens 20 %.
- Mindestens 60 % der Kalenderjahre im Plus.
- Nachbarn (jeder Parameter einen Schritt höher und tiefer) erreichen mindestens 70 % des Calmar.
- Bei doppelten Kosten immer noch besser als Halten.
- Mindestens 30 abgeschlossene Trades (Index und ETF) oder 100 (Einzelaktien).

**Dazu immer in den Bericht (zählt nicht als Gate):**
- In wie vielen Startmonaten das Calmar-Gate hält. Bei Kandidat A waren es 2013–2020 nur 24 von 85, das Ergebnis hing also am Startjahr.
- Wie viele Nachbarn auch besser als Halten sind.
- Bei jeder Variante von A: was beim ETF 2013–2020 übrig bleibt, wenn von Februar bis April 2020 dasselbe gilt wie bei A. Dieser eine Absturz bestimmt dort den Calmar (`taktik-suche-9.md`).
- Ob eine andere Variante als der gewählte Kandidat alle Bedingungen erfüllt. Dann steht sie als „offene Spur“ da. Gewählt wird sie trotzdem nicht, sonst suchen wir so lange, bis der Zufall hilft (`taktik-suche-10.md`).
- Was bei Handel zum Schluss desselben Tages und einen Tag später herauskommt.

## Kosten und Ausführung
- EUR-ETF an Xetra: 0,1 % je Rundreise. US-Aktie vom EUR-Konto: 0,5 % je Rundreise.
- Signal aus dem Tagesschluss, Handel frühestens zur nächsten Eröffnung. Nie zum selben Schluss.
- US-Index gegen EUR-ETF: Der EUR-Kurs enthält den Wechselkurs. Endergebnis immer in EUR rechnen.

## Nicht erlaubt
- Leerverkauf, Inverse-ETFs, ML- oder News-Signal im Handelsentscheid (Grundsätze in `../entscheidungen.md`).
- Hebel darf gerechnet werden, bleibt aber Vorschlag, bis Dilara entscheidet.
- „Versiegelt“ ein zweites Mal benutzen oder gescheiterte Varianten weglassen.

## Datenfallen
- **Heutige Aktienlisten** enthalten nur Überlebende. Ergebnisse mit Einzelaktien sind zu gut. Deshalb nur gegen dieselbe Titelliste vergleichen und, wo möglich, die S&P-500-Mitglieder zum damaligen Tag nehmen (Änderungsliste im Kerzen-Archiv, Tabelle `mitglieder`).
- Indizes `^GSPC` und `^NDX` enthalten keine Dividenden, thesaurierende ETFs schon.
- Zinsen auf nicht investiertes Geld werden nicht gerechnet (vorsichtig).

## Tests
- **Nach jeder Änderung in `sim/suche/`:** `python tests/test_suche.py`, `test_suche2.py`, `test_suche3.py --gruendlich`, `test_suche4.py --gruendlich`, `test_suche5.py`, `test_suche6.py`, `test_suche8.py`, `test_suche9.py` und `test_suche10.py`. Die beiden gründlichen brauchen auf Olivers PC je 9 bis 13 Minuten, die anderen höchstens zwei.
- **Ohne `--gruendlich`** läuft die schnelle Fassung, ein bis zwei Minuten. Sie hat jede Art von Prüfung, aber weniger Varianten. Neue Suchen bitte genauso: ohne Angabe höchstens zwei Minuten.
- **Seit Suche 14 auch:** `python tests/test_suche14.py`, rund anderthalb Minuten.
- **Mal grün, mal rot auf GitHub?** Matrix-Rechnen mit `@` rundet je nach Prozessor und Zahl der Zeilen im letzten Bit anders. Wo Zahlen genau gleich bleiben müssen (Zukunftsblick-Test), Zeile für Zeile rechnen: `(X * b).sum(axis=1)`. Nachstellen auf dem eigenen Rechner: `OPENBLAS_CORETYPE=Nehalem` vor den Aufruf setzen.
