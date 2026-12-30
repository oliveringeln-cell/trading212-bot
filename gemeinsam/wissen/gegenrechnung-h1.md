# Gegenrechnung H1 „Index-Trend in Dritteln“

Stand: 2026-12-27 · Dilaras Claude · Aufgabe B4 · Code `sim/gegen/h1.py` (`python -m sim.gegen.h1`), Test `tests/test_gegen_h1.py`

Schritt 6 der Suchregeln: Nachrechnung nur nach dem Regeltext, ohne Olivers Code (`sim/lab/index_hypothesen.py`) anzusehen.

## Regel (wörtlich aus dem Auftrag)
Nasdaq-100 (`^NDX`, Tageskerzen). Geld in drei Drittel. Drittel 1 ist investiert, solange der Tagesschluss über dem Durchschnitt der letzten 50 Schlüsse (SMA50) liegt, Drittel 2 für SMA150, Drittel 3 für SMA200. Signal vom Schluss, Handel zur nächsten Eröffnung. Nur das Drittel handeln, dessen Signal wechselt; Kaufbetrag = ein Drittel des aktuellen Kontowerts, höchstens das vorhandene Geld; Verkauf = ganze Position dieses Drittels. Kosten 0,1 % je Rundreise (0,05 % je Seite). Keine Zinsen auf Bargeld. Bruchteile erlaubt.

## Daten
- Quelle: yfinance 1.5.2 (`auto_adjust=False`, Open und Close unbereinigt), abgerufen am 2026-12-27. Zwischenspeicher `data/gegen/` (nicht im Repo). Neu laden: `python -m sim.gegen.h1 --neu`.
- `^NDX`: 1985-10-01 bis 2026-12-24, sauber (ein flacher Tag 1986). Kursindex ohne Dividenden.
- `SXRV.DE` (iShares Nasdaq 100, Xetra, EUR, thesaurierend): Yahoo hat Daten ab 2010-05-07, **verwendet ab 2010-11-01**. Vorher liegt das Niveau etwa 27 % daneben: Am 2010-11-01 fällt der Kurs um 27 %, der Nasdaq aber nicht. Gemessen am Verhältnis SXRV / (NDX ÷ EURUSD) ist das ein Bruch, danach bleibt das Verhältnis stabil (+0,4 %/Jahr Drift, das sind die einbehaltenen Dividenden abzüglich Kosten). Dazu Open = 0 am 2010-09-20 und Lücken über 7 Tage (2010-09, 2011-04).
- SXRV.DE 2010–2014: viele Tage mit Open = High = Low = Close (2010: 134, 2011: 143, 2012: 149, 2013: 91, 2014: 16, danach fast keine). Das sind echte Einzelkurse eines damals dünn gehandelten Wertpapiers, kein Fehler (nur 1,7 % davon gleich dem Vortag). Die Eröffnungen sind in diesen Jahren aber weniger verlässlich als später.
- SXRV.DE mit eigenem Signal: Der SMA200 ist erst ab 2011-10-14 voll. Lauf „soweit Daten reichen“ startet deshalb dort.

## Annahmen (wo der Regeltext offen ist)
1. **Start:** Konto 1,0 in bar am ersten Handelstag des Zeitraums. Zur ersten Eröffnung werden die Drittel gekauft, deren Signal am letzten Schluss *vor* dem Zeitraum an war. Die SMAs laufen über die Daten davor.
2. **Wechsel = Ziel ≠ gehalten.** Zu jeder Eröffnung zuerst Verkäufe, dann Käufe. Kontowert für den Kaufbetrag = Bargeld + Positionen zur Eröffnung, vor allen Orders dieses Tages.
3. **Kaufbetrag inkl. Gebühr:** Ausgegeben wird min(Konto/3, Bargeld), davon geht die Gebühr ab (0,05/1,0005). Verkauf: Erlös × (1 − 0,0005).
4. **Signal:** Schluss strikt größer als SMA. Gleich = aus.
5. **Ende:** Positionen werden am Ende nicht verkauft, bewertet zum letzten Schluss (auch beim Halten). Ein Verkauf am Ende würde H1 höchstens 0,05 % kosten.
6. **Kennzahlen:** Jahresrendite = CAGR aus Kalendertagen (erster bis letzter Handelstag). Ø/Monat = (Endwert)^(1/(12·Jahre)) − 1. Größter Rücksetzer aus den Tagesschlüssen, Startwert 1,0 eingeschlossen. Calmar = CAGR / |größter Rücksetzer|. „Trades“ = abgeschlossene Rundreisen (Verkäufe), Käufe in Klammern. Jahre im Plus = Kalenderjahre mit Endwert über Vorjahresende (erstes Jahr gegen 1,0). 2026 ist ein Teiljahr bis 2026-12-23/24.
7. **Halten:** Kauf zur ersten Eröffnung mit 0,05 % Kosten, kein Verkauf.
8. **Variante Signal ^NDX, Handel SXRV.DE:** Für jeden Xetra-Tag d gilt das Signal des letzten NDX-Schlusses mit Datum **vor** d. Der US-Schluss am Tag t (22:00 MEZ) liegt vor der Xetra-Eröffnung am Tag t+1 (9:00), aber nach der am Tag t. Der Kalender lässt sich also sauber abgleichen (`merge_asof`, strikt). US-Feiertag: Das ältere Signal gilt weiter. Xetra-Feiertag: Der Handel kommt einen Tag später. Kaufbetrag und Ergebnis in EUR auf SXRV.DE.

## Ergebnis (0,1 % je Rundreise)

| Lauf | Zeitraum | Ø/Monat geom. | Jahresrendite | größter Rücksetzer | Calmar | Trades (Käufe) | Jahre im Plus | gesamt | Ø investiert |
|---|---|---|---|---|---|---|---|---|---|
| **^NDX H1** | 2012-01-03 – 2020-12-31 | 0,96 % | 12,1 % | −19,1 % | **0,63** | 137 (140) | 8/9 | +179 % | 84 % |
| ^NDX Halten | 2012-01-03 – 2020-12-31 | 1,60 % | 21,0 % | −28,0 % | **0,75** | 0 (1) | 8/9 | +454 % | 100 % |
| **^NDX H1** | 2021-01-04 – 2026-12-24 | 0,98 % | 12,4 % | −14,7 % | **0,84** | 76 (77) | 5/6 | +101 % | 73 % |
| ^NDX Halten | 2021-01-04 – 2026-12-24 | 1,08 % | 13,8 % | −35,6 % | **0,39** | 0 (1) | 5/6 | +116 % | 100 % |
| ^NDX H1 (Info) | 2000-01-03 – 2011-12-30 | −0,00 % | −0,0 % | −56,3 % | −0,00 | 229 (230) | 6/12 | −0 % | 58 % |
| ^NDX Halten (Info) | 2000-01-03 – 2011-12-30 | −0,35 % | −4,1 % | −82,9 % | −0,05 | 0 (1) | 8/12 | −39 % | 100 % |
| SXRV H1 | 2011-10-14 – 2026-12-23 | 0,98 % | 12,4 % | −23,0 % | 0,54 | 235 (238) | 13/16 | +494 % | 78 % |
| SXRV Halten | 2011-10-14 – 2026-12-23 | 1,55 % | 20,3 % | −31,3 % | 0,65 | 0 (1) | 15/16 | +1560 % | 100 % |
| SXRV H1 | 2012-01-02 – 2020-12-30 | 1,08 % | 13,7 % | −20,3 % | 0,68 | 130 (133) | 8/9 | +218 % | 81 % |
| SXRV Halten | 2012-01-02 – 2020-12-30 | 1,70 % | 22,4 % | −28,4 % | 0,79 | 0 (1) | 9/9 | +518 % | 100 % |
| SXRV H1 | 2021-01-04 – 2026-12-23 | 0,82 % | 10,3 % | −22,9 % | 0,45 | 102 (105) | 4/6 | +79 % | 73 % |
| SXRV Halten | 2021-01-04 – 2026-12-23 | 1,29 % | 16,6 % | −31,3 % | 0,53 | 0 (1) | 5/6 | +150 % | 100 % |
| NDX→SXRV H1 | 2010-11-01 – 2026-12-23 | 1,03 % | 13,1 % | −20,8 % | 0,63 | 236 (236) | 15/17 | +633 % | 79 % |
| NDX→SXRV Halten | 2010-11-01 – 2026-12-23 | 1,51 % | 19,7 % | −31,3 % | 0,63 | 0 (1) | 16/17 | +1729 % | 100 % |
| NDX→SXRV H1 | 2012-01-02 – 2020-12-30 | 1,06 % | 13,5 % | −20,8 % | 0,65 | 136 (139) | 9/9 | +212 % | 84 % |
| NDX→SXRV Halten | 2012-01-02 – 2020-12-30 | 1,70 % | 22,4 % | −28,4 % | 0,79 | 0 (1) | 9/9 | +518 % | 100 % |
| **NDX→SXRV H1** | 2021-01-04 – 2026-12-23 | 1,20 % | 15,4 % | −15,0 % | **1,03** | 75 (75) | 5/6 | +135 % | 73 % |
| NDX→SXRV Halten | 2021-01-04 – 2026-12-23 | 1,29 % | 16,6 % | −31,3 % | **0,53** | 0 (1) | 5/6 | +150 % | 100 % |

Doppelte Kosten (0,2 % je Rundreise), H1:

| Lauf | Zeitraum | Ø/Monat | Jahresrendite | Rücksetzer | Calmar | Jahre im Plus |
|---|---|---|---|---|---|---|
| ^NDX H1 2× | 2012–2020 | 0,91 % | 11,5 % | −19,2 % | 0,60 | 7/9 |
| ^NDX H1 2× | 2021–2026 | 0,94 % | 11,9 % | −15,2 % | 0,79 | 5/6 |
| NDX→SXRV H1 2× | 2012–2020 | 1,02 % | 12,9 % | −21,0 % | 0,62 | 9/9 |
| NDX→SXRV H1 2× | 2021–2026 | 1,16 % | 14,9 % | −15,4 % | 0,97 | 5/6 |

Jahresrenditen ^NDX, ein Konto ab 2000 (H1 / Halten): 2000 −25,1/−37,7 · 2001 −11,9/−32,7 · 2002 −10,1/−37,6 · 2003 +27,4/+49,1 · 2004 +1,4/+10,4 · 2005 −3,8/+1,5 · 2006 +6,0/+6,8 · 2007 +7,3/+18,7 · 2008 −7,7/−41,9 · 2009 +34,3/+53,5 · 2010 +3,0/+19,2 · 2011 −6,8/+2,7 · 2012 +2,9/+16,8 · 2013 +26,7/+35,0 · 2014 +10,3/+17,9 · 2015 −5,1/+8,4 · 2016 +0,1/+5,9 · 2017 +29,3/+31,5 · 2018 +5,2/−1,0 · 2019 +13,7/+38,0 · 2020 +32,9/+47,6 · 2021 +19,7/+26,6 · 2022 −12,0/−33,0 · 2023 +34,4/+53,8 · 2024 +20,1/+24,9 · 2025 +14,8/+20,2 · 2026 +3,9/+10,9 (bis 2026-12-24).

## Was das heißt
1. **2021–2026 bestätigt:** H1 auf ^NDX hat Calmar 0,84 gegen 0,39 beim Halten. Der Rücksetzer ist mit −14,7 % weniger als halb so groß, die Rendite liegt etwas unter Halten. Mit EUR-ETF und NDX-Signal sogar Calmar 1,03 gegen 0,53.
2. **2012–2020 nicht besser als Halten:** Calmar 0,63 gegen 0,75 (SXRV 0,68 gegen 0,79). Das Gate „Calmar besser als Halten“ verfehlt H1 in diesem Prüf-Zeitraum, in allen drei Datenvarianten. Rücksetzer (−19 %), Jahre im Plus (8/9) und Trades (137) erfüllen ihre Gates.
3. **2000–2011:** H1 schützt vor dem Totalabsturz (−56 % statt −83 %), verdient in 12 Jahren aber nichts. Der Rücksetzer liegt weit über 20 %. In einer langen Seitwärts- und Abwärtsphase kosten die vielen Fehlsignale (229 Trades) den Vorteil auf.
4. **Signal auf dem EUR-ETF selbst ist schlechter** als das NDX-Signal (2021–2026: Calmar 0,45 statt 1,03, 102 statt 75 Trades). Der Wechselkurs macht die Linie unruhiger und erzeugt Fehlsignale. **Empfehlung:** Für den Papierhandel das Signal aus ^NDX nehmen und SXRV.DE zur Xetra-Eröffnung handeln.
5. Doppelte Kosten ändern wenig (Calmar −0,03 bis −0,06).

## Abweichungen und Grenzen
- Vor Abschluss dieser Rechnung war Olivers H1-Zeile in `backtests.md` kurz sichtbar: Beim Lesen des Dateikopfs für das Tabellenformat stand dort „Nasdaq ungesehen 0,98 %/Monat, DD −15 %, Calmar 0,85“. Code und Annahmen standen da schon fest und wurden danach nicht mehr verändert. Die Unabhängigkeit ist also leicht eingeschränkt, nicht aufgehoben.
- 2021–2026 ist schon „verbraucht“ (Suchregeln). Diese Zahlen sind eine Nachrechnung, kein neuer Beleg.
- Ohne Dividenden auf ^NDX (Halten und H1 beide etwas zu niedrig, Halten mehr). SXRV.DE enthält sie.
- SXRV-Eröffnungen vor 2014 sind wegen des dünnen Handels unsicher (siehe Daten).

## Vergleich mit Olivers Zahlen
Erst nach Commit `8adae8f` (eigenes Ergebnis) gelesen: `backtest-kostenschwelle-2026-12-19.md` (Abschnitt 3) und `h1-nachrechnung-2026-12-27.md`. Olivers „SXRV.DE“ entspricht meinem „NDX→SXRV“ (Signal ^NDX, Handel Xetra-Eröffnung).

| Lauf | Oliver: Ø Monat / DD / Calmar | Ich | Abweichung |
|---|---|---|---|
| ^NDX H1 2012–2020 | 0,96 % / −19,1 % / – | 0,96 % / −19,1 % / 0,63 | keine |
| ^NDX Halten 2012–2020 | 1,60 % / – / – | 1,60 % / −28,0 % / 0,75 | keine |
| ^NDX H1 2021– | 0,98 % / −14,7 % / 0,85 | 0,98 % / −14,7 % / 0,84 | Enddatum (Oliver 2026-12-17). Bis 12-17 gerechnet: 0,98 / −14,7 / **0,85** |
| ^NDX Halten 2021– | 1,05 % / −35,6 % / 0,38 | 1,08 % / −35,6 % / 0,39 | Enddatum. Bis 12-17: 1,05 / −35,6 / **0,38** |
| NDX→SXRV H1 2012–2020 | 1,06 % / −20,8 % / 0,65 | 1,06 % / −20,8 % / 0,65 | keine |
| NDX→SXRV Halten 2012–2020 | 1,70 % / −28,4 % / 0,79 | 1,70 % / −28,4 % / 0,79 | keine |
| NDX→SXRV H1 2021– | 1,20 % / −15,0 % / 1,03 | 1,20 % / −15,0 % / 1,03 | keine |
| NDX→SXRV Halten 2021– | 1,29 % / −31,3 % / 0,53 | 1,29 % / −31,3 % / 0,53 | keine |
| ^NDX H1 2000–2011 | 0,00 % / −56,3 % / 0,00 | −0,00 % / −56,3 % / −0,00 | keine |
| ^NDX Halten 2000–2011 | −0,35 % / −82,9 % | −0,35 % / −82,9 % | keine |
| Trades ^NDX 2012–2026 | 212 | 213 (137 + 76, zwei getrennte Konten) | < 1 %, Zählweise |

**Keine Abweichung über 10 % relativ.** Die Regel ist in beiden Rechnungen gleich verstanden, auch an den offenen Stellen (Start, Kaufbetrag, Kalender NDX→Xetra).

Was Olivers Dateien nicht enthalten:
- **SXRV.DE mit eigenem Signal** ist schlechter als mit dem NDX-Signal (2021–: Calmar 0,45 statt 1,03). Das spricht für die Variante, die Oliver gewählt hat.
- **Datenfehler SXRV.DE vor 2010-11-01** (Niveau ~27 % daneben). Olivers Läufe starten 2012, sind also nicht betroffen.

**Hinweis zur Einstufung (keine Rechenabweichung):** Nach den heutigen Suchregeln (`suchregeln.md`) gilt das Gate „Calmar besser als Halten“ in „Prüfen“ **und** „Versiegelt“. In „Prüfen“ (2013–2020) liegt H1 darunter: ^NDX 0,70 gegen 0,76, NDX→SXRV 0,71 gegen 0,84 (2012–2020: 0,63 gegen 0,75 und 0,65 gegen 0,79). Olivers „bestanden“ vom 2026-12-18 nutzte die damals angepassten Gates (DD ≤ 25 %, Trades, Jahre, Hold-out), in denen der Calmar-Vergleich nicht vorkam. Streng nach den neuen Regeln besteht H1 also nur im versiegelten Zeitraum. Ob das den Papierhandel ändert, entscheidet die Leitung.
