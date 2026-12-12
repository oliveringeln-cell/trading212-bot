# Fix: Neueinstiege im Zwangs-Exit-Fenster vor Börsenschluss (15.09.2026)

## Fehlerbild
Mehrere kleine Verlust-Trades bei AAPL_US_EQ kurz vor Börsenschluss, jeweils nur ~1 Minute gehalten:
- Trade 2 (id 2): Entry 19:50:55 UTC, Exit 19:52:03 UTC (68s), Exit-Grund "Zwangs-Exit vor Börsenschluss", P&L −0,03 €.
- Trade 3 (id 3): Entry 19:53:13 UTC, Exit 19:54:23 UTC (70s), gleicher Exit-Grund, P&L +0,02 € (praktisch Nullnummer).

## Ursache
US-Börsenschluss 20:00 UTC, `flatten_minutes_before_close = 15` → Zwangs-Exit-Fenster beginnt 19:45 UTC. Beide Trades wurden aber **innerhalb** dieses Fensters neu eröffnet (19:50 und 19:53 UTC), weil `_process_symbol` in `app/bot_engine.py` das `flatten_now`-Flag nur benutzt hat, um **offene** Positionen vor Handelsschluss zwangsweise zu schließen — nicht aber, um **neue** Einstiege in genau diesem Fenster zu verhindern. Ergebnis: Bot kauft, wird beim nächsten 60s-Tick sofort wieder zwangsverkauft, reiner Spread-Verlust ohne Entwicklungschance. Verstärkt durch die gelockerten Einstiegsbedingungen vom 14.09. (MACD ODER Volumen-Spike statt beide zusammen), die auch bei sehr schwachem MACD-Histogramm (z.B. 0,0134) noch ein BUY-Signal auslösen.

Trade 1 (Stop-Loss nach 1h Haltezeit, −0,10 €) ist unabhängig davon ein normaler, nicht auffälliger Trade.

## Umgesetzte Änderung
**app/bot_engine.py**, `_process_symbol(...)`: Im BUY-Zweig zusätzlich zur bestehenden `trading_paused`-Prüfung ein `if flatten_now: return`-Gate eingebaut (mit Log-Zeile), bevor `max_open_positions` geprüft und `_enter_position` aufgerufen wird. Damit werden ab jetzt in den letzten `flatten_minutes_before_close` Minuten vor Handelsschluss keine neuen Positionen mehr eröffnet — nur noch bestehende verwaltet/geschlossen.

Backup vor der Änderung: `app/bot_engine.py.bak2`.

## Verifiziert
- Syntax-Check (`py_compile`) erfolgreich.
- Diff zeigt ausschließlich die neue `flatten_now`-Prüfung, keine sonstigen Änderungen.

## Offene Punkte / nächste Schritte
- Bot-Prozess neu starten (am besten mit `caffeinate -is python run.py`), damit die Änderung greift.
- Beobachten, ob in den letzten 15 Min. vor Börsenschluss künftig keine Neueinstiege mehr geloggt werden (Log-Zeile "... aber innerhalb Zwangs-Exit-Fenster vor Börsenschluss -> kein Einstieg").
- Die gestrige Lockerung der Einstiegsbedingungen (MACD ODER Volumen-Spike) bleibt bestehen und war hier nur ein Verstärker, kein eigenständiger Bug — bei Bedarf separat neu bewerten, falls weiterhin viele schwache/knappe Signale auftreten.
