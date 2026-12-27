# Kostenschwelle, Zukunftsblick-Test, Index-Hypothesen H1/H2, Abschalter

Stand: 2026-12-18 (gerechnet am Abend) · Gameplan `entwuerfe/gameplan-3-tage-2026-12-18.md`, Aufgaben 1, 2, 4, 5, 6 · Code: PR #7 (Branch `oliver/sim-kosten`, gestapelt auf PR #5) · Rohberichte lokal unter `data/lab/berichte/`.
Alle Zahlen sind eine Obergrenze: heutige Aktienlisten (Survivorship-Bias). Für die Index-Rechnungen gilt das nicht, dort fehlen dafür die Dividenden (bei Strategie und Halten gleich).

## Kurz
- **Kosten sind nicht das Hauptproblem der Aktien-Taktiken.** Swing und Gap-Drift halten bis etwa 0,7 % je Rundreise einen PF von 1,3, Donchian nach dem Fix des Ausstiegs nur bis 0,53 %. Sie verdienen aber nur 0,1–0,2 % pro Monat, weil wir 0,75 % Risiko und eine Position fahren. Billiger handeln macht daraus höchstens 0,2 % pro Monat.
- **IBS (Einzelaktien), beide Tagesziel-Taktiken und ORB taugen nichts.** IBS fällt schon ab 0,22 % unter PF 1,0. ORB und die zwei Tagesziel-Taktiken liegen schon ohne Kosten unter PF 1,0.
- **Zukunftsblick-Test:** Alle 5 Labor-Taktiken haben ihn bestanden. Keine liest Daten von später.
- **H1 „Index-Trend in Dritteln“ besteht die angepassten Gates** auf beiden Indizes, bei 0,1 % und bei 0,5 % Kosten. Er bringt aber nicht mehr Rendite als das Halten des Index.
  - Nasdaq-100: halber Drawdown bei fast gleicher Rendite.
  - S&P 500: schlechter als Halten.
- **H2 „Dip-Kauf am Index“ fällt durch.** Der Gewinn je Trade vor Kosten liegt bei 0,10–0,26 %, also im Bereich der Kosten selbst. PF 1,3 hält H2 nur bis etwa 0,1 % Kosten.
- **Abschalter:** In 10 Jahren hat er einmal gegriffen (2022-11 bis 2025-07). Das ergibt +1,8R und einen kleineren Drawdown (−7 statt −13 %). Ein einziger Fall ist kein Beleg.

## 1 Kostenschwelle je Taktik
Rechnung:
- Echte Tageskerzen 2017–2026, Taktik-Labor.
- Pauschale Kosten c je Rundreise, je Richtung c/2. Keine eigene Währungsgebühr, c enthält also alles.
- Unser heutiger Stand mit US-Aktien auf dem EUR-Konto: ~0,5 % je Rundreise (0,30 % FX + 0,20 % Slippage).
- Probe: Swing bei 0,5 % gibt +18,1 %, genau wie der alte Backtest.

| Taktik | 0 % | 0,05 % | 0,1 % | 0,25 % | 0,5 % | 1,0 % | PF < 1,0 ab | PF < 1,3 ab |
|---|---|---|---|---|---|---|---|---|
| Swing-Pullback (Live) | 1,68 | 1,64 | 1,61 | 1,52 | 1,38 | 1,16 | 1,46 % | 0,68 % |
| Donchian-55 (nach Fix 2026-12-19) | 1,49 | 1,47 | 1,45 | 1,39 | 1,31 | 1,15 | 1,63 % | 0,53 % |
| Gap-Drift | 1,85 | 1,80 | 1,76 | 1,63 | 1,45 | 1,16 | 1,36 % | 0,75 % |
| IBS-Reversal | 1,25 | 1,19 | 1,13 | 0,96 | 0,73 | 0,41 | 0,22 % | schon bei 0 |
| ORB-RVOL (12 Trades) | 0,73 | 0,51 | 0,34 | 0,09 | 0,00 | 0,00 | schon bei 0 | schon bei 0 |

Werte in den Kostenspalten: PF.

Ø Monat, Max-DD, Calmar und Gates bei 0,1 % und 0,5 %:

| Taktik | 0,1 %: Ø Monat / DD / Calmar / Gates | 0,5 %: Ø Monat / DD / Calmar / Gates |
|---|---|---|
| Swing | 0,21 % / −12,2 % / 0,21 / **bestanden** | 0,14 % / −14,2 % / 0,12 / nein: Walk-Forward |
| Donchian (nach Fix) | 0,14 % / −6,6 % / 0,26 / nein: Trades (85) | 0,10 % / −7,1 % / 0,16 / nein: Trades |
| Gap-Drift | 0,17 % / −3,9 % / 0,53 / nein: Trades (88), Hold-out | 0,10 % / −4,0 % / 0,31 / nein: Trades, Hold-out |
| IBS | 0,12 % / −10,3 % / 0,14 / nein: PF, Hold-out | −0,26 % / −28,1 % / −0,11 / nein |

Bis 0,25 % besteht Swing alle Gates. Ab etwa 0,5 % fällt Swing beim Walk-Forward durch.

Grenze der Rechnung: Über die API laufen Orders nur in EUR (Trading-212-Doku). US-Aktien kosten uns also immer die FX-Gebühr von 0,3 % je Rundreise. Billiger als ~0,35 % wird es bei Einzelaktien nur mit EUR-notierten Titeln.

**Tagesziel-Taktiken** (Daten aus dem Papierlauf, 48 Tage, 5-Min.-Kerzen):
- Gerechnet in einem Wegwerf-Worktree des Branches `oliver/sim-tagesziel`. Der laufende Papierlauf wurde nicht angefasst.
- Short trägt immer 0,05 % je Richtung extra.

| Taktik | PF bei 0 / 0,1 / 0,5 % | Ergebnis bei 0 % |
|---|---|---|
| VWAP-Rückkehr, mit Tagesziel | 0,65 / 0,36 / 0,12 | −7,6 % in 48 Tagen |
| VWAP-Rückkehr, ohne Tagesziel | 0,62 / 0,40 / 0,10 | −20,6 % |
| ORB beidseitig, mit Tagesziel | 0,48 / 0,27 / 0,05 | −3,8 % |
| ORB beidseitig, ohne Tagesziel | 0,89 / 0,66 / 0,19 | −1,3 % |

Beide liegen schon ohne Kosten unter PF 1,0. Eine Kostenschwelle gibt es hier nicht.

## 2 Zukunftsblick-Test
Befehl: `python -m sim.lab zukunft`. Vorlage war `judge.py check` aus dem Turnier-Repo.
- Zuerst ein voller Lauf. Nach jedem Tag werden Kaufaufträge und Position festgehalten.
- Dann dieselbe Taktik auf Daten, die am Stichtag physisch abgeschnitten sind (Titel und Index).
- Stichtage: 40, 62 und 84 % der Spanne plus ein fester Versatz von 0–10 % je Taktik.
- Bis zum Stichtag muss alles gleich sein. Dazu kommt ein Spätstart bei 55 %.

| Taktik | Stichtage | Ergebnis |
|---|---|---|
| Swing | 2021-11-10, 2024-01-18, 2026-03-27 | gleich, Spätstart ok |
| Donchian | 2021-11-05, 2024-01-12, 2026-03-23 | gleich, Spätstart ok |
| IBS | 2021-04-07, 2023-06-15, 2025-08-22 | gleich, Spätstart ok |
| Gap-Drift | 2021-02-12, 2023-04-25, 2025-07-02 | gleich, Spätstart ok |
| ORB (Trades und Kontowert je Tag) | 2026-10-27, 2026-11-13, 2026-12-03 | gleich |

Der Unit-Test (`tests/test_lab.py`, Abschnitt 7) hat eine absichtlich lecke Taktik mit `shift(-1)`. Der Test erkennt sie.

## 3 H1 und H2 am Index (Regeln vorab fest, einmal gerechnet)
Die Regeln stehen wörtlich im Modul `sim/lab/index_hypothesen.py`, geschrieben vor der Rechnung. Hier kurz:
- **H1:**
  - Drei Drittel. Drittel k ist investiert, solange der Schluss strikt über SMA50, SMA150 bzw. SMA200 liegt.
  - Entscheidung zum Schluss, Ausführung zur nächsten Eröffnung. Gehandelt wird nur das Drittel, das wechselt.
  - Das Original zählt nicht als eigene Variante, es läuft nur zum Vergleich: Bei jedem Stufenwechsel wird die ganze Position neu gekauft.
- **H2:**
  - Kauf, wenn IBS = (Schluss − Tief)/(Hoch − Tief) < 0,20. 100 % investiert, ohne Hebel.
  - Stop: Schluss − 2,5 × ATR20.
  - Ausstieg, wenn ein Tag mit IBS > 0,5 schließt, oder nach 2 Tagen (der Einstiegstag zählt als 1).
  - Zwei Füllarten: (a) zum Schlusskurs des Signaltags (Obergrenze), (b) zur nächsten Eröffnung (unser Modell).
- **Daten und Kosten:**
  - Yahoo ^GSPC und ^NDX. Training 2012–2020, ungesehen 2021 bis 2026-12-17.
  - Kosten 0,1 % je Rundreise (Annahme EUR-UCITS-ETF ohne FX, ungeprüft, Dilara prüft in der App) und 0,5 %.
- **Gates (angepasst):**
  - PF auf Trade-Erträge in %, mindestens 100 Trades, DD ≤ 25 %, ≥ 60 % der Jahre 2012–2026 positiv.
  - Hold-out = ungesehener Zeitraum, positiv und mit Ø Trade ≥ 50 % des Trainings.

| Index | Kosten | Variante | Ø Monat Training | Ø Monat ungesehen | DD ungesehen | Calmar ungesehen | investiert | Gates |
|---|---|---|---|---|---|---|---|---|
| S&P 500 | 0,1 % | **H1 Drittel** | 0,44 % | 0,61 % | −21,0 % | 0,36 | 80 % | **bestanden** |
| S&P 500 | 0,1 % | H1 Original | 0,32 % | 0,52 % | −22,1 % | 0,29 | 80 % | (bestanden, nur Vergleich) |
| S&P 500 | 0,1 % | H2 (a) Schluss | 0,08 % | −0,17 % | −15,7 % | −0,13 | 31 % | nein: PF, WF, Hold-out |
| S&P 500 | 0,1 % | H2 (b) Eröffnung | 0,34 % | 0,09 % | −15,3 % | 0,07 | 35 % | nein: PF, Hold-out |
| S&P 500 | – | Index halten | 1,02 % | 0,91 % | −25,4 % | 0,45 | 100 % | – |
| S&P 500 | 0,5 % | **H1 Drittel** | 0,26 % | 0,45 % | −24,8 % | 0,22 | 80 % | **bestanden** |
| S&P 500 | 0,5 % | H2 (a) / (b) | −1,14 / −0,85 % | −1,55 / −1,22 % | −67 / −60 % | – | – | nein |
| Nasdaq-100 | 0,1 % | **H1 Drittel** | 0,96 % | **0,98 %** | **−14,7 %** | **0,85** | 80 % | **bestanden** |
| Nasdaq-100 | 0,1 % | H1 Original | 0,85 % | 0,89 % | −15,1 % | 0,74 | 80 % | (bestanden, nur Vergleich) |
| Nasdaq-100 | 0,1 % | H2 (a) Schluss | 0,46 % | 0,39 % | −13,8 % | 0,35 | 31 % | nein: Walk-Forward |
| Nasdaq-100 | 0,1 % | H2 (b) Eröffnung | 0,77 % | −0,01 % | −23,6 % | 0,00 | 36 % | nein: Hold-out |
| Nasdaq-100 | – | Index halten | 1,60 % | 1,05 % | −35,6 % | 0,38 | 100 % | – |
| Nasdaq-100 | 0,5 % | **H1 Drittel** | 0,79 % | 0,84 % | −16,4 % | 0,65 | 80 % | **bestanden** |
| Nasdaq-100 | 0,5 % | H2 (a) / (b) | −0,77 / −0,42 % | −1,04 / −1,35 % | −53 / −66 % | – | – | nein |

**Nachtrag 2026-12-27 (Prüfung PR #7 und Gegenrechnung `gegenrechnung-h1.md`):**
- Im Training 2012–2020 war H1 auf dem Nasdaq-100 **schlechter** als Halten: Rücksetzer −19,1 %, Calmar 0,63 gegen −28,0 % und 0,75. Besser ist H1 nur ab 2021.
- „Ungesehen“ stimmt nur bedingt: Die Regel kommt aus einem Video vom Dezember 2026. Die KI, die sie entworfen hat, kannte die Jahre ab 2021 aus Texten, und wir haben uns das Video wegen dieser Jahre ausgesucht.
- Über gleitende 12 Monate war der Calmar von H1 ab 2021 in 53 % der Fenster besser als Halten, seit 2012 nur in 27 %.

Weitere Kennzahlen:
- **H1 Drittel**, ganzer Zeitraum: S&P 245 Trades, PF 2,47. Nasdaq 212 Trades, PF 3,75.
- **H1 Original:** Bei 0,5 % Kosten bricht es ein (S&P PF 0,86, DD −49 %). Nur das Drittel zu handeln ist klar besser.
- **H2:** S&P (a) 580 Trades, PF 1,00, (b) 557 Trades, PF 1,21. Nasdaq (a) 587 Trades, PF 1,30, (b) 563 Trades, PF 1,31.

**H2 Kostenschwelle** (aus den Brutto-Trades, ganzer Zeitraum 2012–2026):

| Index | Füllung | Ø Trade brutto | PF brutto | PF < 1,0 ab | PF < 1,3 ab |
|---|---|---|---|---|---|
| S&P 500 | (a) Schluss | 0,10 % | 1,27 | 0,10 % | schon bei 0 |
| S&P 500 | (b) Eröffnung | 0,19 % | 1,51 | 0,19 % | 0,07 % |
| Nasdaq-100 | (a) Schluss | 0,24 % | 1,57 | 0,25 % | 0,10 % |
| Nasdaq-100 | (b) Eröffnung | 0,26 % | 1,54 | 0,26 % | 0,11 % |

Im ungesehenen Zeitraum sinkt der Brutto-Gewinn je Trade. S&P (a) liegt bei 0,06 %, Nasdaq (b) bei 0,12 %, und PF 1,3 ist dort schon bei 0 verfehlt. Die Schätzung „0,10–0,15 % je Trade“ aus dem Turnier-Code stimmt für den S&P. **H2 trägt nur bei Kosten unter etwa 0,1 % je Rundreise, und auch dann knapp.**

Einordnung:
- **H1 Nasdaq-100** ist das beste Ergebnis bisher. Ungesehen bringt er 0,98 % pro Monat bei −14,7 % DD, Calmar 0,85. Das Halten des Index liegt bei 1,05 % pro Monat mit −35,6 % DD und Calmar 0,38.
- Mehr Rendite als Halten bringt H1 nicht, aber gut den halben Drawdown.
- Beide Indizes waren vorher festgelegt. Wer jetzt nur den Nasdaq nimmt, wählt nach dem Ergebnis aus. Fair ist: H1 hilft beim Nasdaq, beim S&P schadet er (Calmar 0,36 gegen 0,45).
- **Leitungsfrage:** H1 und H2 setzen 33–100 % des Kontos ohne oder mit weitem Stop ein. Die 0,75-%-Risiko-Regel passt dazu nicht. Vor Papier- oder Live-Handel muss ein Mensch entscheiden.
- Ob ein Nasdaq-100- bzw. S&P-500-UCITS-ETF in EUR bei Trading 212 handelbar ist und welcher Spread gilt, ist ungeprüft. Die 0,1 % sind eine Annahme.
- Zähler: H1 ist eine neue Familie mit 1 Variante. H2 ist eine weitere Variante der IBS-Familie.

## 4 Abschalter gegen Alpha-Zerfall (Swing)
Regel, vorab fest:
- Das echte Buch nimmt einen Schattentrade nur, wenn die Summe der R der letzten 40 Schattentrades, die vor seinem Einstieg geschlossen wurden, ≥ 0 ist.
- Kontoverlauf: r × 0,75 % je Trade mit Zinseszins.
- Grundlage: Swing im Labor, ~0,5 % Kosten, 2017–2026, 163 Trades.

| Jahr | Trades | genommen | ohne | mit |
|---|---|---|---|---|
| 2017–2021 | 81 | 81 | gleich | gleich |
| 2022 | 9 | 6 | −3,2 % | −2,4 % |
| 2023 | 19 | 0 | −2,9 % | 0,0 % |
| 2024 | 21 | 0 | −0,2 % | 0,0 % |
| 2025 | 19 | 13 | +6,2 % | +3,6 % |
| 2026 | 14 | 14 | +9,4 % | +9,4 % |
| **gesamt** | 163 | 114 | +18,1 %, DD −13,3 %, 23,4R | +19,9 %, DD −7,3 %, 25,3R |

- Pausiert war die Taktik von 2022-11-18 bis 2025-07-01: 49 Trades mit zusammen −1,8R.
- Der Abschalter hat 2023/24 vermieden, aber auch den Anfang der Erholung 2025 verpasst.
- Bei 163 Trades in 10 Jahren deckt das Fenster von 40 Trades rund 2,5 Jahre ab. Der Abschalter reagiert also langsam.
- Nur eine einzige Pause in 10 Jahren. Das reicht nicht als Beleg.
- **Empfehlung:** als Kennzahl im Papierhandel und im Dashboard mitlaufen lassen (Summe der letzten 40 R). Nicht in den Live-Bot einbauen, solange es keinen zweiten Fall gibt.

## Befehle
`python -m sim.lab kosten | zukunft | index | abschalter`. Erklärung in `python -m sim.lab`.

## Nachtrag 2026-12-19: Fixes aus der Prüfung (PR #7)
- **Donchian:** Das 20-Tage-Tief schloss den heutigen Tag ein, deshalb konnte der Ausstieg „Schluss unter dem 20-Tage-Tief“ nie greifen. Mit dem Fix: 85 statt 83 Trades, PF 1,31 statt 1,34. Die Tabellen oben sind angepasst, die Kurzfassung gilt weiter. Der Zukunftsblick-Test ist weiter bestanden.
- **Labor-Ausführung:**
  - Kauf-Stop nie unter dem Trigger.
  - Preisgrenze auch nach dem modellierten Kaufkurs.
  - Stop-Suche am Einstiegstag erst ab dem Kauf.
  - Kontowert mit halbem Spread als Ausstiegskosten.
  Die Ergebnisse ändern sich nicht sichtbar: Swing +19,5 %, Gap-Drift +14,8 %, IBS −22,3 %, ORB −2,0 %. Minutendaten gibt es nur für die letzten Wochen.
- **Hinweis ORB (nicht geändert):** Der Breakeven-Stop liegt ohne Kostenpuffer genau auf dem Einstieg (`sim/intraday.py`). Jeder Breakeven-Ausstieg ist deshalb ein kleiner Verlust (Kosten plus Slippage). Wer ORB weiterverfolgt, sollte den Stop auf Einstieg plus Rundreisekosten setzen.

## Nachtrag 2026-12-19: H3 Turn-of-the-Month und H1b SMA200-Band
Aus dem Research-Tag (`wissen/research-videos-2026-12-18.md`, Ränge 1 und 2). Die Regeln stehen vorab im Modul `sim/lab/index_hypothesen.py`. Kosten, Datensplit und Gates sind wie bei H1/H2.
- **H3:** nur S&P 500. Kauf zum Schluss am 5.-letzten Handelstag des Monats, Verkauf zum Schluss am 3. Handelstag des Folgemonats, sonst Bargeld.
- **H1b:** S&P 500 und Nasdaq-100. Rein, wenn der Schluss über 1,04 × SMA200 liegt; raus, wenn er unter 0,96 × SMA200 fällt. Ausführung zur nächsten Eröffnung.

| Index | Kosten | Variante | Ø Monat Training | Ø Monat ungesehen | DD ungesehen | Calmar ungesehen | Trades | investiert | Gates |
|---|---|---|---|---|---|---|---|---|---|
| S&P 500 | 0,1 % | H3 Turn-of-the-Month | 0,50 % | 0,28 % | −16,2 % | 0,21 | 179 | 38 % | **bestanden** |
| S&P 500 | 0,5 % | H3 Turn-of-the-Month | 0,10 % | −0,12 % | −21,9 % | −0,06 | 179 | 38 % | nein: PF, WF, Hold-out |
| S&P 500 | 0,1 % | H1b SMA200-Band | 0,73 % | 0,60 % | −19,8 % | 0,38 | 7 | 83 % | nein: Trades |
| S&P 500 | 0,5 % | H1b SMA200-Band | 0,71 % | 0,58 % | −20,1 % | 0,36 | 7 | 83 % | nein: Trades, Hold-out |
| Nasdaq-100 | 0,1 % | H1b SMA200-Band | 1,04 % | 0,96 % | −17,5 % | 0,70 | 9 | 81 % | nein: Trades, DD (−25,3 %) |
| Nasdaq-100 | 0,5 % | H1b SMA200-Band | 1,02 % | 0,94 % | −17,8 % | 0,67 | 9 | 81 % | nein: Trades, DD |

Zum Vergleich, Index halten ungesehen: S&P 500 0,91 %/Monat bei −25,4 % DD und Calmar 0,45, Nasdaq-100 1,05 %/Monat bei −35,6 % DD und Calmar 0,38.

**Einordnung H3:**
- Vor Kosten bringt H3 Ø 0,55 % je Trade, das passt zur Quelle (~0,6 %).
- PF 1,3 hält bis 0,33 % Kosten; im ungesehenen Zeitraum nur bis 0,17 %.
- H3 besteht die Gates nur mit EUR-ETF-Kosten. Die Rendite liegt bei einem Drittel des Haltens.
- Allein kein Kandidat. Denkbar wäre H3 als Ergänzung in den Wochen, in denen H1 in Bargeld sitzt. Das wäre eine neue Hypothese und müsste vorab festgelegt werden.

**Einordnung H1b:**
- In 15 Jahren nur 7 bzw. 9 Trades, deshalb ist H1b kaum kostenempfindlich. Das Trade-Gate kann er so nie bestehen.
- Er ähnelt H1, ist aber nicht besser. Beim Nasdaq liegt der Calmar ungesehen bei 0,70 gegen 0,85 bei H1.
- H1 in Dritteln bleibt die beste Index-Variante.
