# Fix: Verkaufs-Bug (round_trip_fee_pct) + automatischer Journal-Abgleich – 05.10.2026

## Was passiert ist
- Beim Umbau des Pivot-Stops fehlte in `_exit_position` die Berechnung von `round_trip_fee_pct` -> `NameError`.
- Trade #9 (VOW3d_EQ) wurde bei Trading212 per Stop verkauft, danach stürzte der Journal-Eintrag ab.
- Folge: Journal zeigte "offen", Bot versuchte bei jedem Tick erneut zu verkaufen (Fehler 400 `selling-equity-not-owned`), `max_open_positions=1` hätte neue Trades blockiert.
- Ergebnis Trade #9: ca. -0,34 € (Konto 89,63 -> 89,29). Journal einmalig manuell nachgetragen (Exit 67,84 abgeleitet).

## Dauerhafte Lösung (app/bot_engine.py, Backup .bak_robust)
1. `_round_trip_fee_pct()` – eine zentrale Stelle für die Gebühr (Einstieg, Ausstieg, Liquidation, Abgleich). Keine duplizierten Blöcke mehr.
2. `_close_in_journal()` – 3 Versuche, wirft nie; bei Fehler Benachrichtigung, Abgleich holt es nach.
3. `_exit_position()` – bei `selling-equity-not-owned` wird das Journal abgeschlossen statt endlos neu zu verkaufen.
4. `_reconcile_journal()` – bei jedem Tick: offener Journal-Trade ohne Broker-Position in 2 Ticks in Folge -> automatisch geschlossen (Preis = letzter Signal-Preis, sonst Stop). Notification.
5. `tests/test_engine_paths.py` – Smoke-Test mit Fake-Broker (Verkauf, FX/Nicht-FX, Position weg, Abgleich, Journal-Fehler). Vor jedem Neustart nach Code-Änderungen ausführen: `python tests/test_engine_paths.py`.
6. pyflakes über `app/` zeigt keine undefinierten Namen mehr.

## Offen / Hinweis
- Bot muss neu gestartet werden, damit der Fix greift.
- Exit-Preis beim Abgleich ist eine Schätzung; echte Fills stehen bei Trading212.
