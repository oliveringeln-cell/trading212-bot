# Taktik-Suche 7: Nachkauf mit Safe Zone

Stand: 2026-12-30 · Vorschlag Oliver · Werkzeug: `sim/suche/nachkauf.py` (Branch `oliver/nachkauf`) · Regeln: `suchregeln.md` · Anmeldung: `suchprotokoll.csv` (2026-12-30, vor der Rechnung)

## Kurzfassung

**Frage:** Bringt es Gewinn, im Seitwärtsmarkt zu kaufen, bei fallendem Kurs bis zu zweimal nachzukaufen (nur wenn die Kerzen ein Go geben) und ab +1 % über dem Ø-Kaufkurs den Gewinn abzusichern?

**Antwort: Nein.** Die Regel gewinnt sehr oft, aber verdient nichts. Keine der 9 Varianten kommt 2013–2020 in die Nähe von „Index halten“. Das Nachkaufen selbst macht das Ergebnis nicht besser. Siegel bleibt zu, Familie verworfen.

| 2013–2020, Ergebnis in EUR, 0,5 % je Rundreise (US-ETF vom EUR-Konto) | Ø Monat | größter Rücksetzer | Calmar | Trades |
|---|---|---|---|---|
| S&P 500 (SPY), Mitte d 3 %, s 8 % | −0,13 % | −20,1 % | −0,08 | 45 |
| S&P 500 halten | 1,21 % | −33,4 % | 0,47 | – |
| Nasdaq-100 (QQQ), Mitte | 0,11 % | −11,4 % | 0,12 | 44 |
| Nasdaq-100 halten | 1,75 % | −30,8 % | 0,75 | – |
| beste der 18 Varianten (QQQ, d 4 %, s 6 %) | 0,15 % | −4,8 % | 0,37 | 42 |
| Kandidat A (zum Vergleich) | | | 0,88 | |

Begriffe: *d* = Abstand der Nachkäufe unter dem ersten Kauf, *s* = Stop unter dem Ø-Kaufkurs. *Calmar* = Jahresrendite geteilt durch größten Rücksetzer.

## Warum es nicht trägt
1. **Viele kleine Gewinne, wenige große Verluste.** Auf „Lernen“ (in Dollar, ohne Wechselkurs) liegen bei SPY 79 bis 90 %, bei QQQ 67 bis 81 % der Trades im Plus. Ein Gewinner bringt meist +0,5 bis +1 %, ein Verlierer −8 bis −10 %. Ein Verlierer frisst also rund zehn Gewinner.
2. **Die Verlierer sind genau die Trades mit Nachkauf.** Fällt der Kurs weiter, liegt beim Stop fast das ganze Konto im Markt. 2000/01 kamen so drei Verluste von je rund 8 % auf 75 bis 105 % des Kontos zusammen, das Konto fiel um 23 %.
3. **Nachkaufen hilft nicht.** Dieselbe Regel ohne Nachkauf: SPY −0,05 % statt −0,13 % im Monat, QQQ 0,12 % statt 0,11 %.
4. **Wenig im Markt, kleine Ziele.** Die Regel ist nur einen Teil der Zeit investiert, meist mit einem Drittel, und die Safe Zone verkauft oft schon kurz über +1 %. Lange Anstiege macht sie deshalb kaum mit.

**Die Probe war fair:** Eine Fassung mit Vorwissen („Go“ nur, wenn der Kurs 5 Tage später mindestens 1 % höher steht) besteht alle Gates (Calmar 0,91 gegen 0,47 bei SPY, 2,15 gegen 0,75 bei QQQ). Ein echter Vorteil wäre also erkannt worden.

## Gates (Mitte d 3 %, s 8 %, 2013–2020)
| Gate | SPY | QQQ |
|---|---|---|
| Calmar besser als Halten | nein | nein |
| Rücksetzer ≤ 20 % | nein (−20,1 %) | ja |
| ≥ 60 % der Jahre im Plus | nein (38 %) | ja (75 %) |
| Nachbarn ≥ 70 % des Calmar | nein | nein |
| bei doppelten Kosten besser als Halten | nein | nein |
| ≥ 30 Trades | ja | ja |

Zufallsprobe und Siegel entfallen (Gates verfehlt, Calmar weit unter A).

## Kostenwege (Frage Oliver: Dollar halten, Tausch abpassen oder alles in Euro?)
Gleiche Regel (Mitte), 2013–2020, Ergebnis in EUR:

| Weg | Kosten | SPY Ø Monat | QQQ Ø Monat |
|---|---|---|---|
| US-ETF vom EUR-Konto (heute) | 0,5 % je Rundreise | −0,13 % | 0,11 % |
| USD-Konto: einmal tauschen, dann in Dollar handeln | 0,2 % je Rundreise, Tausch 0,15 % hin und zurück | 0,06 % | 0,27 % |
| Ab 2015: US-ETF vom EUR-Konto | 0,5 % | −0,17 % | 0,04 % |
| **Ab 2015: EUR-ETF an Xetra** (SXR8.DE, SXRV.DE) | 0,1 % | **0,13 %** | **0,06 %** |

- **Messung daneben (nicht in der Rechnung):** Spread an Xetra am 2026-12-30, 9:04 bis 10:40 Uhr, Median: SXRV.DE 0,027 %, SXR8.DE 0,011 bis 0,024 %, EQQQ.DE 0,031 bis 0,047 %. Gerechnet ist unverändert mit 0,1 % wie angemeldet. Nur ein ruhiger Tag, Yahoo-Kurse 15 Minuten verzögert (Rohdaten `C:/Users/olive/trading212-daten/spread/`, Messung vom COS-Thread).
- **Alles in Euro ist der beste Weg, den der Bot gehen kann.** EUR-ETF statt US-ETF spart je Rundreise rund 0,4 Punkte, bei S&P 500 ab 2015 0,30 Punkte im Monat.
- **USD-Konto:** Rechnerisch auch günstig, aber 2013–2020 half zusätzlich der steigende Dollar (EUR/USD 1,32 → 1,22), das ist Glück, kein Vorteil. Und: Über die API laufen Orders nur in der Hauptwährung des Kontos (`architektur.md`). Für den Bot geht das nur mit einem Konto, dessen Hauptwährung USD ist (ungeprüft, ob Trading 212 das anbietet).
- **Tausch abpassen** (Parkkonto in EUR, nach USD erst an einem Tag mit EUR/USD ≥ +0,25 % zum Vortag), 2004–2020: Man wartet im Mittel 3 Tage (höchstens 24). Gegenüber sofort tauschen bringt das im Mittel nur +0,04 %, in 30 % der Fälle steht man mehr als 0,15 % schlechter. Der Wechselkurs von morgen hängt nicht am Sprung von heute. **Lohnt nicht.**

## Was bleibt
- Für jede künftige Taktik: EUR-ETF statt US-Titel, das ist der größte Kostenhebel, den wir haben.
- Die Absicherung ab +1 % (Safe Zone) ist als Ausstieg nicht schlecht, aber sie macht aus einem Einstieg ohne Vorteil keinen mit Vorteil.
- Nachkaufen nur, wenn ein Einstieg schon allein trägt, dann als eigene, neu angemeldete Familie.
