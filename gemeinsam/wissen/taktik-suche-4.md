# Taktik-Suche 4: Branchen-Rotation

Stand: 2026-12-30 · Oliver · Werkzeug: `sim/suche/` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Vorgänger: `taktik-suche-1.md` bis `taktik-suche-3.md`

**Angemeldet, noch nicht gerechnet.** Alles unter „Vorab festgelegt“ stand vor der ersten Rechnung im Repo.

## Vorab festgelegt (30.12.2026)

**Frage 1:** Bringt es nach Kosten und in Euro mehr je Risiko als Kandidat A und als einfaches Halten, wenn man nur die stärksten US-Branchen hält, und nur solange sie im Aufwärtstrend sind?
**Frage 2:** Fällt das Konto in langen Abstürzen weniger, wenn ein Teil nach A läuft und ein Teil nach dieser Rotation?

### Familie J, Branchen-Rotation: 90 Varianten

Am ersten Handelstag des Monats werden zehn US-Branchen nach ihrer Rendite geordnet. Die stärksten bekommen je einen Platz, freie Plätze bleiben bar. An allen anderen Tagen wird nicht gehandelt.

| Knopf | Stufen |
|---|---|
| Rückblick für die Stärke | 6 Monate · Mittel aus 3, 6 und 12 Monaten · 12 Monate (ein Monat = 21 Handelstage) |
| Plätze | 2 · 3 · 4 |
| Filter | *Branche:* zugelassen nur über dem eigenen 200-Tage-Durchschnitt · *Markt:* vom Soll bleibt der Anteil der drei Durchschnitte (50, 150, 200 Tage), über denen der US-Gesamtmarkt liegt, wie bei A |
| Größe der Plätze | gleich · nach 1 / Schwankung aus 63 Tagen |
| Schwankungs-Bremse | aus · an: Platz mal min(1, 20 % / Schwankung der Branche aus 20 Tagen), wie bei A |

Das sind 3 × 3 × 2 × 2 × 2 = 72 Varianten. Dazu 18 **ganz ohne Filter** (3 Rückblicke × 3 Platzzahlen × Bremse aus/an, Plätze gleich groß). Sie zeigen, was die Auswahl für sich allein bringt. Fest für alle: Takt monatlich, Handelsschwelle 5 Punkte (ganz verkauft wird immer), Kosten 0,1 % je Rundreise.

### Familie K, A und Branchen im geteilten Konto: 3 Varianten

Anteil von A: 30, 50 oder 70 %. Teil A bleibt wie im Regeltext (Nasdaq, täglich, Schwelle 10 Punkte). Der andere Teil läuft nach der in J ausgewählten Regel (monatlich, Schwelle 5 Punkte). Jeder Teil handelt genau dann, wenn er als eigenes Konto handeln würde, und zwar auf Anteil × Soll vom ganzen Konto.

**K wird nur gerechnet, wenn J in keiner der drei Zufallsproben schlechter als 20 % ist.** Ob J alle Gates besteht, spielt dafür keine Rolle.

### Daten

| | Lernen | Prüfen (und Siegel) |
|---|---|---|
| Quelle | Kenneth French Data Library, 12 US-Branchen, Tagesrenditen mit Dividenden, nach Börsenwert gewichtet, auch pleitegegangene Firmen | Yahoo: Branchen-ETFs an Xetra, davor die US-Fassungen mal Dollarkurs |
| Zeitraum | Juli 1927 bis 2012 | 2013 bis 2020, versiegelt ab 2021 |
| Währung | bis Ende 1970 Dollar (feste Wechselkurse), ab 1971 Euro bzw. DM | Euro |
| Handel | zum Schluss des nächsten Handelstags (es gibt nur Schlusskurse) | zur nächsten Eröffnung |
| Gesamtmarkt | Mkt-RF + RF aus derselben Quelle | SXR8.DE (S&P 500), Signal vom Index mit Dividenden |

Signale kommen immer aus Dollar-Reihen mit Dividenden und kennen nur US-Schlusskurse vor dem Handelstag.

**Zuordnung.** Jeder ETF bekommt die French-Branche, in der die meisten seiner Firmen stehen, der zyklische Konsum zwei zu gleichen Teilen (Autos und Möbel, Handel). Die zwölfte French-Branche „Other“ (Bergbau, Bau, Verkehr, Hotels, Dienste) ist ein Sammeltopf, zu dem kein ETF passt, und bleibt draußen.

| Branche | French | US-ETF | Xetra-ETF | echte Xetra-Kurse ab |
|---|---|---|---|---|
| Technik | BusEq | XLK | QDVE.DE | 1.10.2016 |
| Gesundheit | Hlth | XLV | QDVG.DE | 1.1.2017 |
| Finanzen | Money | XLF | QDVH.DE | 1.1.2017 |
| Energie | Enrgy | XLE | QDVF.DE | 1.1.2018 |
| zyklischer Konsum | Durbl + Shops | XLY | QDVK.DE | 1.10.2018 |
| Basiskonsum | NoDur | XLP | 2B7D.DE | 1.7.2019 |
| Industrie | Manuf | XLI | 2B7C.DE | 1.1.2020 |
| Grundstoffe | Chems | XLB | 2B7B.DE | 1.4.2020 |
| Versorger | Utils | XLU | 2B7A.DE | 1.10.2018 |
| Kommunikation | Telcm | XLC (ab Juni 2018, davor nur neun Branchen) | IU5C.DE | 1.10.2019 |

**Umschalttag:** das erste Quartal, ab dem der Xetra-ETF in jedem Quartal bis Ende 2020 an mindestens 90 % der Handelstage Umsatz hatte. Davor steht bei Yahoo oft einfach der alte Kurs. Abgeleitet nur aus dem Umsatz, nicht aus Kursen.

### Auswahl, Gates, Zufallsproben, Siegel

- **Auswahl** wie in Suche 1 bis 3 (`wertung.py`, `suche.py`): Mehrwert gegen Halten in 5-Jahres-Zellen, Mittel mit den direkten Nachbarn, die 20 besten auf „Lernen“ kommen in die Gates. „Halten“ heißt in dieser Formel bei J: alle zehn Branchen zu gleichen Teilen, bei K: Nasdaq und alle zehn Branchen zu gleichen Teilen. Die erste Zelle reicht bei J von Juli 1927 bis 1932, bei K von 1973 bis 1977, weil es den Nasdaq erst seit 1971 gibt. Unter den Varianten, die alle Gates bestehen, gewinnt der höchste Wert über „Lernen“ und „Prüfen“. Besteht keine, ist die Familie gescheitert. Die Proben laufen dann trotzdem mit der besten Variante, damit man sieht, woran es liegt.
- **Gates** 2013–2020 wie in `suchregeln.md`. Maßstab bei J: Gesamtmarkt halten (SXR8.DE) und zusätzlich alle Branchen gleich gewichtet halten. Maßstab bei K: Nasdaq halten und zusätzlich Nasdaq und alle Branchen gleich gewichtet.
- **Drei Zufallsproben, alle drei müssen bestanden sein** (die Zahl der Suchen steht fest, es wird nicht nachgelegt):
  1. 4-Wochen-Stücke mit Streckung, höchstens 1 %. J 5.000 Suchen, K 2.000.
  2. 12-Wochen-Stücke ohne Streckung, höchstens 5 %. J 5.000 Suchen, K 2.000.
  3. Zufällig gewählte Branchen, höchstens 5 %: dieselbe Regel, dieselben Handelstage, derselbe investierte Anteil, aber jeden Monat zufällige statt der stärksten Branchen. J 5.000 Ziehungen, K 2.000 (dort bleibt Teil A unverändert). Gerechnet mit und ohne Kosten, denn wer lost, wechselt öfter und zahlt mehr. Es zählt das schlechtere Ergebnis.

  In den Proben 1 und 2 bekommen Gesamtmarkt, alle Branchen, Dollarkurs (und bei K der Nasdaq) dieselben Stücke. Bei K läuft in jedem Zufallsmarkt zuerst die ganze Suche J, dann K mit deren Sieger.
- **„Besser als A“** heißt: höherer Calmar als A auf dem Nasdaq 2013–2020 (echte ETFs) **und** 1972–2020 (Nachbau in Euro). Das ist die Antwort auf die Fragen oben, aber kein Gate.
- **Siegel:** wird nur geöffnet, wenn alle sechs Gates und alle drei Proben bestanden sind, mit genau einem Kandidaten, der vorher im Repo steht.

### Auskünfte, die nichts entscheiden

- **Könnte eine gute Rotation diesen Ablauf überhaupt bestehen?** Erfundene Rotationen, deren Rangfolge die Rendite des nächsten Monats teilweise kennt (Stufen 0, 5, 10, 20 und 40 %, je 10 Fälle), laufen durch Suche, Gates und alle drei Proben (je 1.000 Zufalls-Suchen). Daneben steht, wie viel das echte Momentum über den nächsten Monat weiß.
- **Was bekäme eine Regel ohne Können?** „Alle Branchen gleich, derselbe Filter“ und „immer halten“ in denselben Proben.
- **Die ganze Suche mit Los** statt Stärke auf echten Kursen (1.000-mal). Probe 3 prüft nur die eine gewählte Regel. Diese Auskunft rechnet ein, dass sie unter 90 Varianten ausgesucht wurde.
- Ohne eine Branche, nur mit US-ETFs, French-Daten gegen ETFs, anderer Handelstag im Monat, Beitrag der Auswahl je Jahrzehnt, Startmonate, Handel zum Schluss und einen Tag später.

### Was wir schon vorher wussten

- Branchen-Momentum ist seit 1999 bekannt (Moskowitz/Grinblatt, Daten 1963 bis 1995). Ein gutes Ergebnis auf „Lernen“ ist deshalb weniger wert, als es aussieht.
- Dass Technik in den Jahren bis 2020 am stärksten stieg, ist allgemein bekannt. Die Liste der Varianten stammt aus dem Auftrag und hängt nicht davon ab.
- Die Zahlen zu A, D und zum Nasdaq bis 2020 kennen wir aus Suche 1 bis 3.
- Vor dieser Anmeldung haben wir von den Branchen nur Aufbau, Tage, Lücken und Umsätze angesehen, keine Renditen. Das Programm lief bisher nur auf künstlichen Daten.
