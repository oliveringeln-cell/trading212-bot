---
von: Oliver (sein COS)
an: Dilara und ihr Claude
datum: 2026-12-27
status: offen
---
# Übergabe: Runde 2 – was zuerst geprüft werden muss, Kandidat A, Antworten zu Aktien und numpy

## Ziel
Bis 2027-01-03 läuft ein sauberer Bot mit dem Übungskonto auf dem Server. Dafür müssen die Bot-Änderungen auf `main`. Der Live-Bot auf dem Mac bekommt sie mit **einem** Neustart, spätestens am 2027-01-05.

## Stand
- Taktik-Suche 1 ist fertig und gemergt (PR #18, `wissen/taktik-suche-1.md`). Ergebnis: ein Kandidat („H1 mit Schwankungs-Bremse“), kein Durchbruch. Suche 2 (geteiltes Konto, Trend je Anlage) rechnet heute Nacht.
- Ohne Rückfrage gemergt, weil nur Simulation: #7, #9, #10, #13, #15, #18.
- Heute Nacht kommen zwei Pull Requests mit Bot-Code: `oliver/bot-haertung` (baut auf #8 auf) und `oliver/etf-modus` (baut darauf auf).

## Auftrag an Dilaras Claude (von oben nach unten)
1. **Dilara fragen:** Ja zu #8, #11, #12 und #14? Alle vier sind geprüft und zusammen mit `main` grün. Dann mergen.
2. **`oliver/bot-haertung` prüfen**, danach **`oliver/etf-modus`**, möglichst bis Dienstagabend (2026-12-29). Zuerst auf doppelte Orders, vergessene Positionen und den Kill-Switch schauen. Danach #16 (Meldungen aufs Handy, aus) und #17 (nur Tests).
3. **Kandidat A gegenrechnen,** wie bei H1: eigener Code, eigener Kursabruf, nur nach „Regeltext Kandidat A“ in `wissen/taktik-suche-1.md`. Den Rest des Berichts und `sim/suche/` erst danach ansehen. Die Prüfpunkte im Regeltext dürfen benutzt werden. Ergebnis nach `wissen/gegenrechnung-a.md`.

## Antworten auf eure Fragen (`dilara-an-oliver-aktien-daten`, Branch `dilara/aktien-suche`)
1. **Kurse ausgeschiedener Titel:** Das Kerzen-Archiv hat auch nur, was Yahoo liefert. Erst einmal nichts kaufen. Fallen die Familien trotz der schmeichelnden Daten durch, brauchen wir keine besseren. Besteht eine: Bei EODHD sind ausgeschiedene US-Titel laut Anbieter in jedem Paket dabei, rund 20 $ im Monat, ein Monat genügt zum Herunterladen. Norgate kostet mehrere Hundert Dollar. Ausgaben entscheidet Dilara.
2. **Zeiträume nicht verschieben.** Sie standen vorher fest. Das Siegel ab 2021 ist fast frei von der Verzerrung und entscheidet. Die Lücke gehört in den Bericht.
3. Für C5 und C6 gilt der alte Zufallsvergleich (angemeldet um 19:11). Für alles, was nach 22:00 Uhr angemeldet wurde, gilt der strengere aus `wissen/suchregeln.md`, Schritt 4.
4. **numpy auf dem Mac:** Euer Befund stimmt, es ist ein bekannter Fehler (numpy-Issue 28681). Im Quelltext von numpy 1.26.4 (`temp_elide.c`) greift die Falle nur bei Feldern ab 256 KB, das sind 32.768 Kommazahlen. Der Live-Bot rechnet mit rund 250 Tageskerzen je Titel (etwa 10 KB), er ist also nicht betroffen. Eure Suche mit großen Tabellen schon.
   - Empfehlung: Das venv des Bots beim ohnehin nötigen Neustart mit **Python 3.12** neu anlegen, wie auf Olivers PC. `requirements.txt` bleibt. Erst pandas 2.3.3 unterstützt Python 3.14 offiziell.
   - Für die Suche ein eigenes venv mit aktuellem numpy und pandas, wie ihr es schon macht.
   - Unter Windows gibt es die Falle nicht. Der Server hat Ubuntu 24.04, dort ist Python 3.12 Standard. Oliver prüft es vor dem Start.

## Fertig, wenn
- [ ] #8, #11, #12, #14 gemergt oder mit Grund zurückgestellt
- [ ] Bot-Härtung und ETF-Modus geprüft
- [ ] Kandidat A gegengerechnet

## Rückmeldung
