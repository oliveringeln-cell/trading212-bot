# Feature: Limit-Order beim Kauf + nur EU-Markt – 05.10.2026

## Anlass
Bilanz 10 Trades, 2 Gewinner, -1,63 €. Kosten fressen kleine Ziele (0,7–1 %): ca. 0,3 % Aufschlag bei Marktorder (VOW3: Signal 67,98, Fill 68,18) + 0,3 % FX-Rundtrip bei US-Aktien. Entscheidung: erst Kosten senken, 20–30 Trades Daten sammeln, danach über mehr Geld (Wunsch: 1000 €) entscheiden.

## Änderungen (Backups *.bak_limit)
- `app/bot_engine.py`: neue `_buy()` – Limit-Kauf mit Preisobergrenze (Signalpreis + `entry_limit_buffer_pct`), wartet bis `entry_fill_timeout_seconds` auf Ausführung, storniert sonst (kein Einstieg, Benachrichtigung). Limit abgelehnt -> Marktorder-Fallback. Journal speichert jetzt den echten Fill-Preis und die echte ausgeführte Menge (statt Signalpreis).
- `allowed_markets` (Setting): neue Einstiege nur in diesen Märkten. In `settings.json` auf `["EU"]` gesetzt (12 Xetra-Titel, keine FX-Gebühr). Offene Trades in anderen Märkten werden weiter verwaltet. Zurück auf `["EU","US"]` im Dashboard/settings.json.
- Neue Settings: `entry_order_type` ("limit"/"market"), `entry_limit_buffer_pct` 0.15, `entry_fill_timeout_seconds` 20, `allowed_markets`.
- Tests: `tests/test_engine_paths.py` um Limit gefüllt / nicht gefüllt / abgelehnt / Marktorder erweitert (9 Tests, alle grün).

## Hinweise
- Yahoo-Kurse können leicht verzögert sein -> Limit wird evtl. öfter nicht erreicht = weniger Einstiege (bewusst: nicht dem Kurs hinterherlaufen).
- Nur EU = nur 12 Symbole, Handel nur zu Xetra-Zeiten -> weniger Chancen. Nach ~2–3 Tagen prüfen, ob zu wenig passiert.
- Neustart des Bots nötig (Python-Änderung).
