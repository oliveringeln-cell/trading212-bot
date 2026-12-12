# Ist-Zustand Flow01 (19.10.2026)

## Setup
Python/FastAPI-Bot für Trading212 Invest (live, EUR-Konto ca. 87 €), Dashboard http://127.0.0.1:8000, SQLite-Journal, läuft auf dem Mac (`caffeinate -is python run.py`). Long-only, 1 offene Position, Abfrage alle 60 s, 5-Minuten-Kerzen von Yahoo (Xetra-Kurse dort ca. 15 Min. verzögert). Nur EU-Markt aktiv (12 Xetra-Werte: SAP, SIE, ALV, DBK, VOW3, DTE, BAS, ADS, DAI/Mercedes, BMW, DB1, RWE); 38 US-Werte in der Watchlist auf SKIP.

## Strategie
- Einstieg (trend_follow): EMA9 > EMA21 und (frischer Cross <= 6 Kerzen ODER Rückeroberung der EMA9 nach Rücksetzer; Rückeroberung nur ab RSI 58), RSI 55-70, MACD-Histogramm > 0, Kurs > EMA100, höheres Tief, ADX >= 20 (neu), Volumen-Spike optional (aus).
- Kauf per Limit-Order (Signalkurs +0,15 %, 20 s Timeout, dann Storno; 5 Min. Pause pro Ticker), Marktorder als Fallback.
- Stop: Pivot/Struktur-Stop 3-5 ATR (+0,5 ATR Puffer), Ziel 1,5x Risiko, Breakeven ab 0,4R (+0,15 %), ATR-Trailing 1,5 ATR, Zwangs-Exit 15 Min. vor Börsenschluss.
- Ausstieg zusätzlich: MACD dreht negativ (nur wenn Kurs < EMA21), RSI >= 78.
- Risiko: 1 % pro Trade, Tageslimit 3 %, Positionsgröße durch Cash begrenzt (1-3 Aktien), Cash-Puffer 1 %, FX-Gebühr 0,15 % je Richtung (nur US).
- Schutz: Börse-geschlossen-/Datenalter-Prüfung (30 Min.), Ticker-Validierung (404 -> überspringen), Journal-Abgleich mit Broker, Fehler-Entprellung der Benachrichtigungen, Kill-Switch.
- Offene Positionen werden mit dem Echtzeit-Kurs von Trading212 überwacht (neu).

## Journal (49 Trades, Summe -3,34 €)
| Gruppe | Trades | Gewinner/Verlierer/flach | Summe | Ø Gewinn | Ø Verlust |
|---|---|---|---|---|---|
| #1-9 (US/früh) | 9 | 2/7/0 | -1,52 | +0,06 | -0,24 |
| #10-26 (Journalpreise, unkorrigiert) | 17 | 7/9/1 | +0,49 | +0,18 | -0,08 |
| #27-49 (laut Kontoauszug korrigiert) | 23 | 5/16/2 | -2,31 | +0,05 | -0,16 |
Kontostand 91,4 € (15.9.) -> ca. 87,2 € (16.10.). Korrekturen zeigten: Journalpreise waren im Schnitt ca. 0,05 €/Trade zu optimistisch, #10-26 vermutlich ebenfalls.

## Auswertung #10-49 (Journalwerte, kleine Stichprobe)
Haltedauer < 10 Min +1,41 €, 10-30 Min -1,29 € (2 von 16 im Plus). Rückeroberung-Einstiege schlechter als frischer Cross (3 von 18 vs. 12 von 22). RSI < 57: 1 von 12. Stops im Schnitt nur 0,5 % entfernt, 28 von 40 Exits per Stop.

## Hauptbefunde
1. Yahoo-Daten für Xetra ca. 15 Min. verzögert -> Signale, Limit-Preise und Stops basieren auf alten Kursen. Echtzeit für Xetra nur kostenpflichtig (z.B. Twelve Data Pro ca. 99 $/Monat).
2. Echter Erwartungswert zuletzt ca. -0,10 €/Trade (Spread + Verzögerung + zu kleine Gewinne).
3. Journal vorher: Verkaufspreis = Yahoo-Kurs statt echter Ausführung (jetzt behoben, neue Trades nutzen Broker-Preis).

## Neu gebaut (19.10.)
Echter Verkaufspreis, Messfelder (MFE/MAE, Signalkurs, Datenalter), Dashboard-Karte Detail-Auswertung/Wochenbericht, ADX-Filter, strengere Einstiegsregeln, weitere Stops, früheres Breakeven. Neustart nötig, noch ohne Backtest.

## Offen
Entscheidung zu Datenqualität/Strategie (Nutzerin: Swing-Umstellung und Pausieren abgelehnt; möchte korrekte Daten). Backtest, Marktfilter, Relative Stärke, Teilverkauf (bei 1-3 Aktien nicht sinnvoll). Einzahlung 1000 € erst nach nachgewiesenem Plus.
