# Regeln der Taktik-Suche („simulieren – mutieren“)

Stand: 2026-12-27 · Auftrag Oliver · Gilt für beide Claudes. Aufteilung der Arbeit: `../uebergaben/offen/2026-12-27-oliver-an-dilara-arbeitsteilung.md`

**Warum es Regeln braucht:** Wer genug Varianten probiert, findet immer eine, die zufällig gut aussieht. Diese Regeln sorgen dafür, dass ein Fund echt ist.

## Zeiträume (Tageskerzen)
| Zeitraum | Name | Erlaubt |
|---|---|---|
| bis 2012-12-31 | Lernen | beliebig oft rechnen, hier wird mutiert |
| 2013-01-01 bis 2020-12-31 | Prüfen | Auswahl unter den besten Kandidaten aus „Lernen“ |
| ab 2021-01-01 | Versiegelt | **ein** Blick je Familie, mit **einem** vorher aufgeschriebenen Kandidaten |

Schon verbraucht ist „Versiegelt“ für Index-Trend (H1, H1b), Dip-Kauf (H2), Turn-of-the-Month (H3), Swing, Donchian, IBS, Gap-Drift. Dort zählt als neuer Beleg nur noch der Papierhandel ab 2026-12-28.

## Ablauf je Familie
1. **Anmelden:** Zeile in `suchprotokoll.csv`, bevor gerechnet wird: Idee, warum sie funktionieren sollte, Kosten.
2. **Mutieren** auf „Lernen“. Jede gerechnete Variante zählt mit, auch schlechte.
3. **Auswählen** auf „Prüfen“. Nicht die beste Variante nehmen, sondern die Mitte eines breiten guten Bereichs.
4. **Zufallsvergleich:** dieselbe Suche mit gleich vielen Varianten auf Zufallsdaten. Weiter nur, wenn das echte Ergebnis besser ist als 95 % der Zufalls-Suchen.
   **Strenger für jede Familie, die nach dem 2026-12-27, 22:00 Uhr angemeldet wird:** besser als 99 % bei 4-Wochen-Stücken **und** besser als 95 % bei 12-Wochen-Stücken, je mindestens 1.000 Zufalls-Suchen. Gemeint sind die zwei Fassungen in `sim/suche/zufall.py`: 4 Wochen „mit Streckung“ (`zufall`), 12 Wochen „ohne Streckung“ (`zusatzprobe`, die strengere: Kandidat A kommt dort auf 20 statt 7 %). Grund: Mit jeder weiteren Familie steigt die Chance auf einen Zufallstreffer. Nach den ersten drei lag sie schon bei rund 14 %.
5. **Siegel öffnen:** ein Lauf. Ergebnis ins Protokoll, auch wenn es schlecht ist. Danach wird an dieser Familie nichts mehr gedreht.
6. **Gegenrechnung** durch den anderen Claude, nur nach dem Regeltext, ohne den Code anzusehen.
7. **Papierhandel.** Echtes Geld entscheidet Dilara.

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
