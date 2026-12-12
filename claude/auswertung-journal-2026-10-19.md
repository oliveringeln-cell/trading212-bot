# Journal-Auswertung 19.10.2026 (Trades #10–#49, EU-only, Limit-Orders)

- 40 Trades, 15 Gewinner (37 %), Summe laut Journal -0,76 €. Ø Gewinn +0,15 €, Ø Verlust -0,13 €. Kontostand 91,4 € (15.9.) -> 87,2 € (16.10.), also etwa -4,2 € seit Start. Kontoänderung ab #10 (-2,08 €) ist größer als Journal-Summe (-0,76 €): in Trading212-Verlauf prüfen (Fill-Preise/Spread).
- Exits: 28 Stop-Loss (-1,68 €, 9 Gewinner dank Breakeven/Trailing), 6 MACD-Exit (-0,26), 2 Take-Profit (+0,55), 3 Zwangs-Exit (+0,32), 1 RSI (+0,31).
- Haltedauer: <10 Min +1,41 € (9/9 Gewinner), 10–30 Min -1,29 € (2/16), >60 Min -0,84 €.
- Einstiegsart: "Cross vor <= 6 Kerzen" +0,13 € (12/22 Gewinner), "fast-EMA zurückerobert" -0,89 € (3/18).
- RSI bei Einstieg: <57 -1,05 € (1/12), 62–66 +0,66 € (7/9). Stichproben klein.
- Ticker: VOW3 +0,30, BMW +0,16, RWE -0,42, DBK -0,27, DTE -0,27, BAS -0,19.
- Initialer Stop im Schnitt nur 0,5 % vom Kurs; Risiko pro Trade ist wegen Cash-Deckelung immer weit unter 1 %, Stops könnten also ohne Größenverlust weiter sein.

## Ideen (per Backtest prüfen)
1. fast-EMA-Einstieg streichen oder RSI >= 58 verlangen.
2. Stops weiter (ca. 1-1,5 ATR 15m), da Cash-Deckelung die Größe begrenzt.
3. Kürzere Haltedauer / schnellere Gewinnsicherung, da Gewinne meist in <10 Min entstehen.
4. 15-Minuten-Kerzen testen.
Einzahlung von 1000 € erst, wenn Backtest und ca. 20-30 Live-Trades netto im Plus sind.
