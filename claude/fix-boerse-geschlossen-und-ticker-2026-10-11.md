# Fix: Börse-geschlossen-Prüfung, Ticker-Korrektur, Polling 60 s (11.10.2026)

## Problem
Meldungen "Kein Einstieg …: Limit … nicht erreicht, Order storniert" im Notification Center. Ursache: Der Bot sah am Wochenende auf den veralteten Freitags-Kursen ein BUY-Signal, setzte jede Minute eine Limit-Order, Trading212 führte sie nicht aus, der Bot stornierte nach 20 s und meldete es. Kein Geld verloren (nichts gekauft). Eine frühere Annahme, der Bot kaufe nur bei frischen Daten, war falsch: es gab keine solche Prüfung (`is_market_likely_open` war ungenutzt).

## Lösung
- `_process_symbol`: ist die letzte Kerze älter als `max_data_age_minutes` (Default 30, 0 = aus) -> Signal SKIP "Börse geschlossen oder Kursdaten veraltet", keine Orders.
- Nach nicht ausgeführter Limit-Order: `entry_retry_cooldown_minutes` (Default 5) Pause für diesen Ticker.
- Test 13 in `tests/test_engine_paths.py`.
- Neustart des Bots nötig (Python-Änderung).

## Weitere Änderungen am selben Tag
- Falsche Ticker korrigiert: Mercedes `DAId_EQ`, Meta `FB_US_EQ`; `find_ticker.py` zum Suchen; unbekannte Ticker (404 entity-not-found) werden automatisch übersprungen und einmal gemeldet.
- `poll_interval_seconds` = 60 (bei aktivem US-Markt wieder 120).

## Stand Journal
26 Trades, 9 Gewinner, netto -1,03 €; seit den Änderungen vom 5.10. ca. +0,80 €. Einzahlung von 1000 € erst nach Backtest und ca. 20 Live-Trades netto im Plus.
