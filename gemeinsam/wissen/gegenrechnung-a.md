# Gegenrechnung Kandidat A „H1 mit Schwankungs-Bremse“

Stand: 2026-12-28 · Dilaras Claude · Code `sim/gegen/kandidat_a.py`, Test `tests/test_gegen_a.py`

## Kurzfassung
**Bestätigt.** Alle Prüfpunkte aus dem Regeltext kommen mit eigenem Code und eigenen Yahoo-Kursen auf die letzte angegebene Stelle genau heraus: die vier Signal-Tage, der Ablauf 2020 mit 34 Aufträgen, beide Zeiträume (Ø Monat, größter Rücksetzer, Verkäufe) und das aktuelle Signal (22,9 %). Keine Abweichung.

Was das heißt: A schlägt Halten beim Verhältnis Rendite zu Rücksetzer in beiden Zeiträumen, 2013–2020 aber nur knapp (Calmar 0,88 gegen 0,84), 2021–2026 deutlich (1,22 gegen 0,53). Die Rendite liegt in beiden Zeiträumen unter Halten.

## Gelesen und nicht gelesen
Einzige Regelquelle war der Regeltext (Auftrag vom 2026-12-28). Nicht angesehen: `sim/suche/`, `sim/lab/`, `sim/paper.py`, `sim/replay/`, Kerzen-Archiv des Repos. `taktik-suche-1.md` erst nach fertigem Ergebnis, nur Abschnitt „Familie A im Detail“ (Vergleich unten).

## Daten
- yfinance 1.9.0, `auto_adjust=False` (Open und Close unbereinigt), abgerufen 2026-12-28, Zwischenspeicher `data/gegen_a/` (nicht im Repo).
- `^NDX`: 2010-01-04 bis 2026-12-24. Kursindex ohne Dividenden, nur für das Signal.
- `SXRV.DE` (Xetra, EUR, thesaurierend): verwendet ab 2010-11-01, davor ist die Yahoo-Reihe fehlerhaft (siehe `gegenrechnung-h1.md`). Letzter Tag 2026-12-28 ist ein laufender Tag und liegt außerhalb der Zeiträume.
- Tage ohne frischen Eröffnungskurs (Volumen 0 oder Open = Vortagesschluss): 2013 88, 2014 16, danach 0 bis 5 je Jahr. 427 davon haben Volumen 0.
- Bei Yahoo fehlen bei SXRV.DE außer den üblichen Feiertagen (Neujahr, Karfreitag, Ostermontag, 1. Mai, 24.–26.12., 31.12.) nur 2 bis 4 Werktage je Jahr, zuletzt 2026-12-18 und 2026-12-21. An beiden Tagen war das Soll 0 und das Konto leer, also kein Einfluss.

## Umsetzung (wo der Text offen ist)
1. Kalender: Für jeden Xetra-Tag gilt das Soll des letzten US-Schlusses mit Datum strikt davor (US-Schluss 22 Uhr liegt nach der Xetra-Eröffnung desselben Tages).
2. „Genau auf Soll“: Positionswert nach dem Auftrag = Soll × Kontowert vor dem Auftrag, beides zum Handelskurs. Kauf zahlt Kurswert × (1 + 0,05 %), Verkauf erhält Kurswert × (1 − 0,05 %).
3. Ohne frischen Eröffnungskurs werden Ist und Auftrag zum Schlusskurs des Tages gerechnet.
4. Kontowert je Tag zum Schluss. Größter Rücksetzer aus diesen Tageswerten, Startwert 1,0 eingeschlossen. Am Ende wird nichts verkauft.
5. Ø Monat: Monate = Kalendertage zwischen erstem und letztem Handelstag / 365,25 × 12. Mit ganzen Kalendermonaten (95 bzw. 71) wäre es 0,01 Punkte höher (1,091 % und 1,189 %); der Regeltext passt zur Tage-Zählung.
6. Jahresrendite (für Calmar) aus denselben Kalendertagen. Calmar = Jahresrendite / |größter Rücksetzer|.
7. Halten: Kauf zur ersten Eröffnung mit 0,05 % Kosten, bewertet zum Schluss.

## Prüfpunkte: eigene Zahl gegen Regeltext

| US-Schluss | ^NDX | Durchschnitt 50 / 150 / 200 | a | s | Soll | Regeltext |
|---|---|---|---|---|---|---|
| 2012-12-31 | 2.660,93 | 2.646,19 / 2.670,60 / 2.673,33 | ⅓ | 15,1 % | 33,3 % | gleich |
| 2020-02-28 | 8.461,83 | 9.063,39 / 8.317,08 / 8.139,61 | ⅔ | 29,3 % | 45,5 % | gleich |
| 2020-03-16 | 7.020,38 | 8.953,26 / 8.350,87 / 8.184,84 | 0 | 83,1 % | 0 % | gleich |
| 2020-12-29 | 12.843,49 | 12.096,02 / 11.292,25 / 10.591,77 | 1 | 12,0 % | 100 % | gleich |

| Prüfpunkt | Eigene Rechnung | Regeltext |
|---|---|---|
| Ablauf 2020 ab 2020-01-02 | Kauf auf 100 %, 02-25 auf 85,3 %, 02-26 auf 54,9 %, 03-03 auf 39,0 %, 03-10 auf 0, 03-11 auf 26,8 %, 03-12 auf 0 | gleich |
| Aufträge 2020 | 34 (18 Käufe, 16 Verkäufe) | 34 |
| 2013-01-02 – 2020-12-30 | 1,081 % / −15,60 % / 107 Verkäufe | 1,081 % / −15,60 % / 107 |
| dito ohne Schluss-Regel | 1,083 % | 1,083 % |
| 2021-01-04 – 2026-12-23 | 1,179 % / −12,40 % / 83 Verkäufe | 1,179 % / −12,40 % / 83 |
| Letzte Aufträge | 2026-12-22 Kauf auf 17,8 %, 2026-12-23 Verkauf auf 0 | gleich |
| Signal vom 2026-12-24 | a = ⅓ (nur über dem 50-Tage-Durchschnitt), s = 29,1 %, Soll 22,9 % | 22,9 % |

## Ergebnis mit Halten und Calmar (0,05 % je Kauf und Verkauf)

| Lauf | Zeitraum | Ø Monat | Jahresrendite | größter Rücksetzer | Calmar | Käufe / Verkäufe | Ø investiert |
|---|---|---|---|---|---|---|---|
| **A** | 2013-01-02 – 2020-12-30 | 1,081 % | 13,8 % | −15,60 % | **0,88** | 109 / 107 | 81 % |
| A halber Einsatz | 2013-01-02 – 2020-12-30 | 0,561 % | 6,9 % | −8,09 % | 0,86 | 109 / 110 | 41 % |
| SXRV.DE halten | 2013-01-02 – 2020-12-30 | 1,788 % | 23,7 % | −28,38 % | **0,84** | 1 / 0 | 100 % |
| **A** | 2021-01-04 – 2026-12-23 | 1,179 % | 15,1 % | −12,40 % | **1,22** | 83 / 83 | 69 % |
| A halber Einsatz | 2021-01-04 – 2026-12-23 | 0,624 % | 7,7 % | −6,40 % | 1,21 | 80 / 84 | 35 % |
| SXRV.DE halten | 2021-01-04 – 2026-12-23 | 1,291 % | 16,6 % | −31,33 % | **0,53** | 1 / 0 | 100 % |

## Abweichungen und Grenzen
- **Keine Rechenabweichung.** Ursachen-Suche war deshalb nicht nötig.
- Die Übereinstimmung zeigt, dass der Regeltext eindeutig genug ist. Sie sagt nichts darüber, ob A künftig funktioniert. 2021–2026 ist laut Suchregeln schon „verbraucht“.
- 2013–2020 ist der Calmar-Vorsprung vor Halten klein (0,88 gegen 0,84). Ein etwas anderer Zeitraum kann ihn umdrehen.
- Kosten nur 0,05 % je Seite, keine Spanne zwischen Kauf- und Verkaufskurs. A handelt rund 27-mal pro Jahr, meist Teilbeträge; echte Spannen würden A etwas drücken, Halten kaum.
- SXRV-Eröffnungen 2013 sind wegen des dünnen Handels unsicher; die Schluss-Regel ändert das Ergebnis aber nur um 0,002 Punkte.

## Nachrechnen
```
python -m sim.gegen.kandidat_a          # nutzt data/gegen_a/, sonst Abruf über yfinance
python -m sim.gegen.kandidat_a --neu    # Kurse neu laden
python tests/test_gegen_a.py            # Bausteine mit synthetischen Kursen, ohne Netz
```

## Vergleich mit `taktik-suche-1.md` („Familie A im Detail“)
Erst nach Commit `d79d7f1` (eigenes Ergebnis) gelesen. Alle vergleichbaren Zahlen stimmen auf die angegebene Stelle: Calmar A / Halten 0,88 / 0,84 (2013–2020) und 1,22 / 0,53 (ab 2021), Rücksetzer −15,6 % und −12,4 %, 107 und 83 Verkäufe, halber Einsatz 0,56 % / −8,1 % und 0,62 % / −6,4 %, Halten 2013–2020 −28,4 %. Auch die Jahresrenditen seit 2021 sind gleich (A: 25,9 · −9,6 · 35,5 · 28,5 · 7,9 · 8,3 %; Halten: 38,5 · −30,1 · 51,2 · 33,5 · 7,0 · 19,7 %). Nicht nachgerechnet: Nachbarn, doppelte Kosten, Einbrüche vor 2013, Kill-Switch, 12-Monats-Fenster, andere Märkte.
