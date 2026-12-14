# Papier-Taktiken: Auswahl und historischer Backtest

Stand: 2026-12-14 · Von Olivers Claude als Head of Simulation (Auftrag von Head Oliver). Code auf Branch `sim/paper`, Ordner `sim/`, PR #4. **Lies auch:** `strategie.md` (Gates), `backtests.md` (Kurzzeilen).

## Kurz
- Seit 2026-12-14 laufen auf dem Server 5 Taktiken als Papierhandel (Dienst `tradebot-sim`, `python -m sim.paper loop`). Virtuelles Geld, kein Broker, kein Schlüssel.
- **Keine Taktik besteht alle Gates.** Am nächsten dran: Swing-Pullback (nur Walk-Forward verfehlt) und Donchian-55 (zu wenig Trades).
- Keine Taktik kommt in die Nähe des Ziels von 3 % pro Monat. Die besten liegen bei rund 0,1 % pro Monat, der S&P 500 im selben Zeitraum bei 0,96 % pro Monat (+213 %). Bei 0,75 % Risiko und 1 Position ist das System klein ausgelastet.
- Am 2026-12-14 liegt der S&P 500 unter SMA50, SMA100 und SMA200 (Swing-Marktfilter aus seit 2026-10-16). Swing, Donchian und IBS haben dann einen Marktfilter und kaufen nicht. Nur Gap-Drift (kein Marktfilter) und ORB können morgen handeln.

## Gemeinsame Regeln
Je Taktik 1.000 € virtuell, 0,75 % Risiko pro Trade, höchstens 1 Position, höchstens 40 % des Kontos je Position, Bruchteilaktien. Kosten je Richtung: FX 0,15 % plus Slippage 0,10 %, also rund 0,5 % pro Rundreise. 1R = geplanter Verlust bis zum Stop **inklusive** Kosten. Universum: die 48 US-Titel aus `watchlist.json`. Währungsschwankung EUR/USD nicht modelliert.

## Die 5 Taktiken
Vorschläge kamen von vier Sub-Agents (je eine Familie: Intraday, Mean-Reversion, Trendfolge, Momentum/Kalender). Ausgewählt, weil sie sich in Haltedauer, Einstiegsart und Marktphase deutlich unterscheiden.

| Nr. | Taktik | Idee | Regeln (kurz) |
|---|---|---|---|
| 1 | Swing-Pullback (`swing_pullback`) | heutige Live-Strategie, Vergleichsbasis | Werte aus `settings.json`, Setup aus `app/strategy/swing_pullback.py`, Regeln wie `backtest.py`. Ohne Quartalszahlen-Filter |
| 2 | ORB-RVOL (`orb_rvol`), Intraday 5 Min. | Ausbruch aus der Eröffnungs-Spanne mit hohem Volumen | Spanne 9:30–9:55 ET (0,6–2,5 %), RVOL ≥ 1,3, Gap ≥ 0. Kerze 10:00–11:25 schließt über dem Hoch mit ≥ 1,5× Volumen derselben Uhrzeit und über VWAP. Kauf nächste Kerze, Stop Spannen-Tief (≤ 1,5 %), Ziel 2,5R, Breakeven ab +1R, raus 15 Min. vor Schluss |
| 3 | Donchian-55 (`donchian55`) | Trendfolge: neues 55-Tage-Hoch | ^GSPC > SMA100, Titel > SMA100 und ≥ 85 % vom Jahreshoch, ATR 1,5–5 %, Volumen ≥ 1,2× Schnitt. Kauf nächste Eröffnung (≤ 1 ATR Gap), Stop 2 ATR, raus bei Schluss unter max(20-Tage-Tief, Hoch − 3 ATR) |
| 4 | IBS-Reversal (`ibs_reversal`) | Mean-Reversion: Schluss am Tagestief im Aufwärtstrend | ^GSPC und Titel > SMA200, IBS < 0,15 und Schluss unter Vortagestief, Tagesspanne ≤ 6 %. Kauf nächste Eröffnung, Stop 1,5 ATR, raus nach Schluss über Vortageshoch, IBS > 0,7 oder 5 Tagen |
| 5 | Gap-Drift (`gap_drift`) | Fortsetzung nach starkem Gap (z. B. Quartalszahlen) | Gap 4–15 % mit ≥ 2× Volumen, starker Schluss (oberes Drittel, ≥ +2 %), > SMA50, ≥ 20 $. Kauf nächste Eröffnung, Stop unter Gap-Tief, Ziel 3R, raus bei Schluss unter Gap-Tief oder nach 10 Tagen |

Nicht gewählt: RSI(2)-Mean-Reversion (gleiche Familie wie IBS, IBS hat weniger Parameter), breite Momentum-Rotation (2026-11-24 schon verworfen).

## Ergebnisse
Tages-Taktiken 2017-01-01 bis 2026-12-11, Hold-out ab 2025-12-11. ORB: 2026-09-21 bis 2026-12-14 (Yahoo liefert 5-Minuten-Kerzen nur rund 60 Tage). **Obergrenze wegen Survivorship-Bias** (heutige Titel).

| Taktik | Trades | Treffer | PF | Ø R | Rendite | Ø Monat | Max-DD | Jahre positiv | Hold-out PF / Ø R | Gates |
|---|---|---|---|---|---|---|---|---|---|---|
| Swing-Pullback | 163 | 31 % | 1,38 | +0,14 | +18,1 % | 0,14 % | −14,2 % | 50 % | 3,04 / +0,70 | nein (Walk-Forward) |
| ORB-RVOL | 12 | 0 % | 0,00 | −0,35 | −2,6 % | – | −2,6 % | – | – | nicht prüfbar |
| Donchian-55 | 83 | 35 % | 1,34 | +0,22 | +13,3 % | 0,10 % | −7,1 % | 70 % | 1,99 / +0,54 | nein (< 100 Trades) |
| IBS-Reversal | 569 | 51 % | 0,73 | −0,07 | −27,0 % | −0,26 % | −28,1 % | 10 % | 0,71 / −0,08 | nein |
| Gap-Drift | 88 | 48 % | 1,45 | +0,18 | +13,2 % | 0,10 % | −4,0 % | 90 % | 1,15 / +0,03 | nein (< 100 Trades, Hold-out schwach) |

S&P 500 Buy & Hold im selben Zeitraum: +213 %, 0,96 % pro Monat (ohne Dividenden).

Einordnung:
- **Swing:** PF 1,38 liegt über dem Wert vom 2026-11-24 (PF 1,26). Unterschiede: Konto 1.000 € statt 87 €, Kosten 0,25 % statt 0,20 % je Richtung, kein Quartalszahlen-Filter, Kurse direkt von Yahoo, Start 2017-01. Das ist eine Nachrechnung, keine neue Variante. Die Gewinne liegen wieder fast nur in 2019/2020 und 2025/2026, 2021–2024 waren negativ. Hold-out stark, aber das ist dieselbe starke Marktphase wie bisher bekannt.
- **Donchian-55:** ruhigster Verlauf (DD −7 %), 7 von 10 Jahren positiv, Hold-out gut. Nur 83 Trades in 10 Jahren, das Trade-Gate fällt. Kandidat für eine Hypothese mit größerem Universum.
- **Gap-Drift:** 9 von 10 Jahren positiv, kleinster Drawdown. Hold-out (11 Trades) fast null. Zu wenige Trades für ein Urteil.
- **IBS-Reversal:** verworfen. Trefferquote 51 %, aber der Gewinn je Trade ist kleiner als 0,5 % Rundreise-Kosten. Die Kosten (482 €) fressen alles.
- **ORB-RVOL:** 12 Trades, alle zum Tagesende ausgestoppt mit kleinem Minus, kein Ziel erreicht. Läuft als Papier-Intraday weiter, damit es täglich Trades und echte Vergleichswerte gibt. Kein Urteil nach 60 Tagen.

## Entscheidungen des Head of Simulation (2026-12-14, keine Leitungsentscheidung)
| Entscheidung | Grund |
|---|---|
| Slippage 0,10 % je Richtung für alle | Yahoo-Kurse verzögert, kleines Konto; vorsichtiger als `backtest.py` (0,05 %) |
| Ein gemeinsames Kern-Modul für Backtest und Papierhandel (`sim/engine.py`, `sim/intraday.py`) | Papier und Backtest rechnen garantiert gleich |
| Tages-Taktiken werden nach Tagesschluss (+20 Min.) mit der fertigen Tageskerze abgerechnet, untertags nur Kurswert | identisch zum Backtest, weniger Fehlerquellen. Trades der Tages-Taktiken erscheinen daher erst gegen 22:20 Uhr deutscher Zeit |
| Alle Stops als Stop im Markt (Tief ≤ Stop → Verkauf zum Stop, Gap → Eröffnung), auch wo die Vorschläge Schlusskurs-Stops hatten | wie der Live-Bot mit Broker-Stop; Verlust bleibt nahe 1R |
| Stop und Ziel in derselben Kerze zählen als Stop | pessimistisch |
| ORB gelockert: RVOL 1,3 statt 1,5, Gap ≥ 0 statt ≥ 0,5 % | damit am ersten Tag überhaupt Trades entstehen (Auftrag) |
| ORB Variante 2: Ausbruchs-Volumen gegen dieselbe Uhrzeit der Vortage statt gegen die Spannen-Kerzen | Variante 1 ergab nur 2 Trades in 60 Tagen, weil die Eröffnungskerzen immer das meiste Volumen haben |
| Kein Quartalszahlen-Filter in der Simulation | Termine kämen nur über weitere Yahoo-Abrufe; bei IBS ersatzweise Tagesspanne ≤ 6 % |
| Neustart einer Taktik spielt keine Vergangenheit nach, sondern erzeugt nur Aufträge für den nächsten Tag | Papierhandel beginnt ehrlich ab Start |
| Swing-Familie: keine Parameter geändert | Variantenlimit überschritten (`strategie.md`) |

Varianten je Familie: Swing 0 neue, ORB 2, Donchian 1, IBS 1, Gap-Drift 1.
Gate-Prüfung: Regeln vorab festgelegt und nicht an die Daten angepasst, daher zählt der Zeitraum vor dem Hold-out als Out-of-Sample. Walk-Forward = Kalenderjahre. Nachbar-Parameter nicht geprüft.

## Bedienung
- Bericht: `python -m sim.paper report` (schreibt auch `sim/data/bericht.md`). Kurzstatus: `python -m sim.paper status`.
- Backtest neu: `python -m sim.backtest` (schreibt `sim/backtest_results.json` und `.md`, beide im Repo).
- Dateien je Taktik auf dem Server: `sim/data/<taktik>/konto.json`, `trades.csv`, `equity.csv`, Log `sim/data/sim.log`, Lebenszeichen alle 5 Minuten auf stdout und in `sim/data/heartbeat.txt`.
- Kurse nur über `yfinance`, ein gebündelter Abruf für alle Titel, höchstens einer je Minute, Rückoff bis 15 Minuten. Datenhub wird nicht genutzt.

## Offen
- Ab 2026-12-15 Papier gegen Backtest vergleichen, vor allem Slippage bei ORB.
- Donchian-55 und Gap-Drift brauchen mehr Trades für ein Urteil: größeres Universum mit frischem Hold-out (zählt als Variante).
- **Wahrscheinliche Erklärung für „kein Live-Trade seit 2026-10-16“ (ungeprüft gegen das Bot-Log):** Der Marktfilter der Swing-Strategie (^GSPC über steigendem SMA50, gleiche Regel wie im Bot) ist nach Yahoo-Tageskerzen **seit genau 2026-10-16 durchgehend aus**, bis heute. Dann sind keine Einstiege erlaubt. Auf dem Mac im Log prüfen.
