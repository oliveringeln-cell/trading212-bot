# Fix: offene Position erschien verspätet im Dashboard (05.10.2026)

## Beobachtung
Erster Trade mit neuer Logik: VOW3d_EQ, 1 Stk, Einstieg 11:20 (Journal #9, echte Order). Dashboard zeigte "Keine offenen Positionen", Investiert 0,00 und volles Cash, obwohl die Order ausgeführt war.

## Ursache
Cash/Portfolio für den Dashboard-State werden nur am ANFANG eines Ticks von Trading212 geholt. Käufe/Verkäufe innerhalb des Ticks sind erst im nächsten Tick sichtbar. Mit poll_interval_seconds=120 (vorher 60) beträgt die Verzögerung bis zu 2 Min + Tick-Dauer (~60-75s bei 50 Symbolen). Reine Anzeige-Verzögerung, kein Handelsfehler.

## Fix
app/bot_engine.py: neue Methode `_refresh_account_state()`, aufgerufen direkt nach einem erfolgreichen Einstieg und am Ende jedes Ticks. Fehler dort werden abgefangen (stören den Handel nie). Backup: app/bot_engine.py.bak_refresh. Wird erst nach Neustart aktiv.

## Beobachtungen zum Trade
- Journal-Einstiegspreis 67,98 (Signalpreis), tatsächlicher Fill laut Trading212 68,18 -> ca. 0,3 % Slippage (Marktorder auf VOW3). Stop (67,64) wurde auf Basis des Signalpreises berechnet.
- ORCL meldete im selben Tick ebenfalls BUY, wurde wegen max_open_positions=1 korrekt ignoriert.
- Stops werden vom Bot überwacht (kein Broker-Stop): während ein Bot-Neustart läuft ist eine offene Position ungeschützt. Neustarts deshalb möglichst nur ohne offene Position.
