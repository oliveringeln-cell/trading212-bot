# Fix: insufficient-free-for-stocks-buy (16.09.2026)

## Fehlerbild
Wiederholte 400-Fehler `insufficient-free-for-stocks-buy` beim Platzieren einer Kauf-Order für SIEd_EQ (Siemens, neu hinzugefügter EU-Titel). Trat mehrfach hintereinander auf (jeden Poll-Zyklus erneut, solange das Signal bestehen blieb).

## Ursache
`risk_manager.py`, `calculate_position_size(...)`: Die Positionsgröße wurde bisher exakt auf **100% des freien Cash** begrenzt (`max_affordable_qty = free_cash / entry_price`) — ohne jeden Sicherheitspuffer. Der `entry_price` stammt aus dem zuletzt abgerufenen Kerzen-Kurs (yfinance), der tatsächliche Ausführungspreis bei Trading212 kann aber minimal höher liegen (Spread, kurze Kursbewegung zwischen Berechnung und Order-Platzierung). Reicht das freie Cash dann nicht mehr exakt aus, lehnt Trading212 die Order komplett ab.

Positive Randnotiz: Der Fehlertyp `insufficient-free-for-stocks-buy` (statt z.B. "instrument not found") deutet darauf hin, dass der geschätzte Ticker `SIEd_EQ` von Trading212 als gültiges Instrument erkannt wurde — noch nicht abschließend bestätigt, `check_tickers.py` sollte trotzdem wie besprochen laufen.

## Umgesetzte Änderung
1. **app/config.py**: Neues Setting `cash_safety_buffer_pct` (Default 1.0) — Anteil des freien Cash, der als Reserve NICHT verplant wird.
2. **app/risk_manager.py**: `calculate_position_size(...)` nutzt jetzt `usable_free_cash = free_cash * (1 - cash_safety_buffer_pct / 100)` statt des vollen `free_cash` für die Cash-Obergrenze der Positionsgröße.

Backups: `app/risk_manager.py.bak_cash`, `app/config.py.bak_cash`.

## Verifiziert
- Syntax-Check (`py_compile`) erfolgreich für beide Dateien.
- Diff zeigt ausschließlich die neue Cash-Puffer-Berechnung und das neue Setting.

## Offene Punkte
- Bot-Prozess neu starten (`caffeinate -is python run.py`).
- `python check_tickers.py` weiterhin ausstehend, um alle 7 neuen EU-Ticker-Codes zu verifizieren (SIEd_EQ hat zumindest die Ticker-Validierung von Trading212 passiert).
- Falls der Fehler trotz 1% Puffer nochmal auftritt: `cash_safety_buffer_pct` im Dashboard/`settings.json` erhöhen (z.B. auf 2.0).
