# To-do Optimierung (Stand 19.10.2026)

Priorität hoch
1. Backtest-Skript (Yahoo 5m, ca. 60 Tage, 12 Xetra-Werte): Einstiegsregeln, Stopweite, Ziel, Gewinnsicherung mit Spread/Slippage vergleichen. Erst danach Settings ändern.
2. Journal um Mess-Felder erweitern: höchster Kurs während des Trades (MFE), tiefster (MAE), Spread beim Einstieg, ATR/Kurs in %. Damit sieht man, ob Stops zu eng/Ziele zu weit sind.
3. Journal-Abgleich mit Trading212-Orderverlauf: Konto -2,08 € seit Trade #10 vs. Journal -0,76 €.
4. Zeitfenster: Einstiege nur in den Phasen mit Volumen/Bewegung (Xetra-Öffnung bis ca. 11:00, US-Eröffnung ab 15:30 MEZ); Mittagsflaute meiden. Per Journal/Backtest belegen, nicht pauschal (Nutzerwunsch: kein Verbot am Marktbeginn).

Priorität mittel
5. Tages-/Marktfilter: Index (DAX/EXS1) über EMA, nur Long bei intaktem Gesamtmarkt; kein Einstieg an Tagen mit großem Gap gegen den Trend.
6. Relative Stärke: nur Werte, die gegenüber dem Index stärker sind; pro Tag die 2-3 besten Kandidaten statt "erstes Signal".
7. Seitwärts-Modus (Range-Handel) oder Handelspause bei Seitwärtsmarkt (ADX-Filter).
8. Gewinnziel dynamisch (Teilverkauf bei 1R, Rest trailen).
9. Wöchentlicher Auto-Report (Gewinnquote, Ø Gewinn/Verlust, Erwartungswert pro Trade, Kosten) als Dashboard-Karte.

Priorität niedrig / später
10. 15-Minuten-Kerzen testen (nur im Backtest).
11. Netzausfall: nur eine Meldung statt alle 3 Minuten (vom Nutzer abgelehnt, nicht nötig).
12. Mehr Kapital erst nach Backtest + ca. 20-30 Live-Trades netto im Plus.
