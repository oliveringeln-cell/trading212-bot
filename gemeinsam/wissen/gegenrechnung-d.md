# Gegenrechnung Kandidat D „Geteiltes Konto“

Stand: 2026-12-28 · Dilaras Claude · Code `sim/gegen/kandidat_d.py`, Test `tests/test_gegen_d.py`

## Kurzfassung
**Bestätigt.** Alle Prüfpunkte aus dem Regeltext (`taktik-suche-2.md`, Abschnitt „Regeltext Kandidat D“) kommen mit eigenem Code und eigenen Yahoo-Kursen genau heraus: die vier Signal-Tage, der Ablauf 2020 mit 53 Aufträgen, beide Zeiträume (Ø Monat, größter Rücksetzer, Verkäufe, Aufträge) und das aktuelle Signal. Keine Abweichung.

Was das heißt: Olivers Zahlen zu D stimmen. An der Bewertung ändert sich nichts: D ist seit 2013 gleichauf mit A, aber nicht besser (Calmar 0,87 gegen 0,88 von 2013 bis 2020).

**Neu für den Papierlauf:** Alle sechs ETFs sind bei Trading 212 in Euro handelbar (abgefragt am echten Konto, nur lesend). Den US-Anleihen-ETF gibt es dort zwar nicht an Xetra, aber in Euro an der Euronext Amsterdam unter `BTMAa_EQ` (gleiche ISIN wie IUSM). Damit fällt die Währungsgebühr über London weg.

## Gelesen und nicht gelesen
Regelquelle war nur der Regeltext von D und für Soll A meine eigene Gegenrechnung von A (`sim/gegen/kandidat_a.py`, Funktionen `signal`, `soll_fuer_handelstage`, `kennzahlen`). Nicht angesehen: `sim/suche/` (auch nicht `gegenprobe.py`), `sim/lab/`, Kerzen-Archiv.

## Daten
- yfinance 1.5.2, `auto_adjust=False`, abgerufen 2026-12-28, Zwischenspeicher `data/gegen_d/` (nicht im Repo).
- `^NDX` ab 2010-01-04 nur für Soll A. Die sechs ETFs `SXRV.DE`, `SXR8.DE`, `EXS1.DE`, `4GLD.DE`, `IUSM.DE`, `XEON.DE` ab 2010.
- Handelstage ab 2010-11-01 (wegen der fehlerhaften SXRV-Reihe davor, siehe `gegenrechnung-h1.md`), 4.053 Tage bis 2026-12-28.
- Nur IUSM hat Ausschüttungen (Adj Close ≠ Close), bei allen anderen sind beide Reihen gleich.

## Umsetzung (wo der Text offen ist)
1. **Wert** = Adj Close. **Handelskurs** = Eröffnung × (Adj Close / Close), also auf derselben Skala. Das Konto legt Ausschüttungen damit automatisch wieder an.
2. **Frischer Eröffnungskurs** je ETF: vorhanden, größer 0 und nicht genau der Vortagesschluss. Sonst Ist und Auftrag zum Schluss.
3. **Ist** je ETF zum eigenen Handelskurs, Kontowert = Bargeld + alle Anteile zu ihren Handelskursen, einmal vor dem ersten Auftrag des Tages.
4. **Ein freier Platz** geht an XEON (15 %), zwei freie Plätze an XEON mit 30 %.
5. **Richtung je ETF** wird vor dem ersten Auftrag festgelegt. Ohne das zählte mein erster Lauf nach einem Verkauf auf Soll durch Rundung manchmal einen winzigen zweiten Kauf mit (12 zu viele Aufträge 2013–2020). Behoben, Test 5.
6. Kosten 0,05 % je Kauf und Verkauf, Bargeld ohne Zins, Bruchteile. Kennzahlen wie bei A (Ø Monat aus Kalendertagen / 365,25 × 12, Rücksetzer aus Tagesschlüssen mit Startwert).

## Prüfpunkte: eigene Zahl gegen Regeltext

| Handelstag (Schluss davor) | Soll A | Stärke der zugelassenen ETFs | Soll | Regeltext |
|---|---|---|---|---|
| 2013-01-02 (2012-12-28) | 33,3 % | EXS1 18,5 % | SXRV 23,3 %, EXS1 15 %, Rest bar | gleich |
| 2020-03-02 (2020-02-28) | 45,5 % | SXRV 11,2 %, IUSM 4,2 %, 4GLD 4,0 % | SXRV 46,8 %, IUSM 15 %, Rest bar | gleich |
| 2020-04-01 (2020-03-31) | 0 % | IUSM 8,8 %, 4GLD 7,6 % | IUSM 15 %, 4GLD 15 %, Rest bar | gleich |
| 2020-12-01 (2020-11-30) | 84,6 % | SXRV 17,2 %, SXR8 7,0 %, EXS1 3,2 % | SXRV 74,2 %, SXR8 15 %, Rest bar | gleich |

XEON lag an allen vier Tagen über 63 Handelstage im Minus (−0,01 bis −0,15 %), deshalb „Rest bar“.

| Prüfpunkt | Eigene Rechnung | Regeltext |
|---|---|---|
| Ablauf 2020 ab leerem Konto | 01-02 SXRV 85 %, SXR8 15 % · 02-03 SXR8 auf 0, 4GLD auf 15 % · 02-25 SXRV 74,7 % · 02-26 53,4 % · 03-02 46,8 %, 4GLD auf 0, IUSM 15 % · 03-03 42,3 % · 03-10 15 % · 03-11 33,8 % · 03-12 15 % · 04-01 SXRV auf 0, 4GLD 15 % | gleich |
| Aufträge 2020 | 53 | 53 |
| 2013-01-02 – 2020-12-30 | 1,036 % / −15,07 % / 153 Verkäufe / 312 Aufträge | gleich |
| 2021-01-04 – 2026-12-23 | 1,185 % / −12,52 % / 112 Verkäufe / 230 Aufträge | gleich |
| Soll am 2026-12-23 | SXR8 15 %, IUSM 15 %, Rest bar | gleich |
| Nach dem US-Schluss 2026-12-24 | Soll A 22,9 %, SXRV 16,0 % | gleich |

## Ergebnis mit Halten (0,05 % je Kauf und Verkauf)

| Lauf | Zeitraum | Ø Monat | Jahresrendite | größter Rücksetzer | Calmar | Aufträge |
|---|---|---|---|---|---|---|
| **D** | 2013-01-02 – 2020-12-30 | 1,036 % | 13,2 % | −15,07 % | **0,87** | 312 |
| D halber Einsatz | 2013-01-02 – 2020-12-30 | 0,537 % | 6,6 % | −7,76 % | 0,86 | 316 |
| SXRV.DE halten | 2013-01-02 – 2020-12-30 | 1,788 % | 23,7 % | −28,38 % | 0,84 | 1 |
| **D** | 2021-01-04 – 2026-12-23 | 1,185 % | 15,2 % | −12,52 % | **1,21** | 230 |
| D halber Einsatz | 2021-01-04 – 2026-12-23 | 0,623 % | 7,7 % | −6,53 % | 1,19 | 240 |
| SXRV.DE halten | 2021-01-04 – 2026-12-23 | 1,291 % | 16,6 % | −31,33 % | 0,53 | 1 |

Halber Einsatz trifft die Tabelle in `taktik-suche-2.md` (0,54 % / −7,8 % / 0,86 und 0,62 % / −6,5 % / 1,19). Mit ganzen Kalendermonaten wäre Ø Monat 0,01 Punkte höher (1,046 % und 1,195 %).

## ETFs bei Trading 212 (nur lesend abgefragt, 2026-12-28)
`GET /equity/metadata/instruments` am echten Konto, ein Aufruf, dazu ein zweiter für den Handelsplatz. `minTradeQuantity` fehlt bei allen (wie schon am 2026-12-27). Eingetragen in `etf-liste.csv`.

| für | ISIN | Ticker in Euro | Name bei Trading 212 |
|---|---|---|---|
| EXS1 (DAX) | DE0005933931 | `EXS1d_EQ` (Xetra) | iShares Core DAX DE (Acc) |
| 4GLD (Gold) | DE000A0S9GB0 | `4GLDd_EQ` (Xetra) | Xetra-Gold |
| IUSM (US-Staatsanleihen 7–10 Jahre) | IE00B1FZS798 | `BTMAa_EQ` (Euronext Amsterdam) | iShares USD Treasury Bond 7-10yr (Dist) |
| XEON (Geldmarkt) | LU0290358497 | `DBXTd_EQ` (Xetra) | Xtrackers II EUR Overnight Rate Swap (Acc) |

- Der Ticker von XEON heißt bei Trading 212 `DBXTd_EQ`, nicht XEON.
- IUSM gibt es dort zusätzlich in Pfund (`IBTMl_EQ`) und Dollar (`IDTMl_EQ`). Die Euro-Linie `BTMAa_EQ` braucht keine Währungsgebühr. Die Kurse für die Rechnung kommen weiter von Xetra (`IUSM.DE`); gleicher Fonds, gleiche Währung, Amsterdam hat fast dieselben Handelszeiten. Kleine Abweichungen nur durch Spanne und Umsatz. Handelsplatz aus `/equity/metadata/exchanges`: Zeitplan 164 = Euronext Amsterdam, 166 = Xetra.

## Grenzen
- Nachgerechnet ist nur, dass der Regeltext zu den Zahlen passt. Die Einwände in `taktik-suche-2.md` („Ehrliche Grenzen“: Rückblick, Starttag der Rotation, kein Beweis gegen A) bleiben unverändert.
- Beide Rechnungen nutzen Yahoo. Ein gemeinsamer Fehler in den Yahoo-Kursen fiele hier nicht auf.

## Befehle
```
python -m sim.gegen.kandidat_d [--neu]     Rechnung (--neu lädt die Kurse neu)
python tests/test_gegen_d.py               Tests ohne Netz
```
