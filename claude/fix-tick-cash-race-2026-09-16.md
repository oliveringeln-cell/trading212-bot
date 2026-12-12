# Fix: Cash-Race innerhalb eines Ticks (insufficient-free-for-stocks-buy)

## Fehlerbild / Anlass
Trotz des Cash-Safety-Buffer-Fixes (1%, siehe `fix-cash-safety-buffer-2026-09-16.md`) und eines bestätigten Bot-Neustarts traten weiterhin wiederholte `insufficient-free-for-stocks-buy`-Fehler bei **DTEd_EQ** auf (mehrfach kurz hintereinander).

## Ursache
In `_tick()` wurde der freie Cash-Betrag (`cash.free`) **einmal pro Tick** von Trading212 abgerufen und dann unverändert an **jedes** Watchlist-Symbol in der Schleife weitergereicht (`free_cash=cash.free`). Wenn innerhalb desselben Ticks mehrere Kaufsignale auftraten (bei jetzt 13 Watchlist-Titeln über 2 Märkte deutlich wahrscheinlicher als vorher mit 6), rechnete jede Positionsgrößenberechnung mit demselben, bereits veralteten Cash-Wert – ohne zu berücksichtigen, dass ein vorheriges Symbol im selben Durchlauf (z.B. SAP, SIE, DBK – alle vor DTE in der Watchlist-Reihenfolge) real schon Cash gebunden hatte. Der 1%-Puffer greift nur gegen Spread/Rundungsfehler, nicht gegen mehrere echte Käufe im selben Zyklus. Das erklärt, warum ausgerechnet DTE (weiter hinten in der Liste) betroffen war: alle Titel davor konnten das Cash zuerst "wegkaufen".

## Umgesetzte Änderung
In `app/bot_engine.py`:
- `_tick()`: neue laufende Variable `free_cash_remaining`, die bei jedem tatsächlichen Einstieg im selben Tick reduziert wird; `open_trades_count` wird ebenso live hochgezählt (verhindert zusätzlich ein Überschreiten von `max_open_positions` innerhalb eines einzelnen Ticks).
- `_process_symbol()`: gibt jetzt den Rückgabewert von `_enter_position()` (bzw. `0.0`) an `_tick()` zurück.
- `_enter_position()`: gibt bei erfolgreichem Kauf den investierten Betrag (`sizing.quantity * price`) zurück, sonst implizit `None`.

## Verifiziert
- `python3 -m py_compile app/bot_engine.py` → OK
- Isolierter Logiktest (Simulation mehrerer Kaufsignale im selben Tick mit begrenztem Cash) bestätigt: Cash wird korrekt fortlaufend abgezogen, spätere Signale werden bei nicht ausreichendem Rest-Cash korrekt übersprungen statt einen fehlschlagenden Order-Versuch bei Trading212 auszulösen.
- Backup: `app/bot_engine.py.bak6`

## Offene Punkte
- Bot muss neu gestartet werden, damit die Änderung aktiv wird (letzter bestätigter Neustart der Nutzerin lag vor diesem Fix).
- EU-Ticker-Codes (SAPd_EQ, SIEd_EQ, ALVd_EQ, DBKd_EQ, VOW3d_EQ, DTEd_EQ, BASd_EQ) weiterhin unverifiziert – `check_tickers.py` sollte laufen.
