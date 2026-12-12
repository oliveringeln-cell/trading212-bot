# Fix: quantity-precision-mismatch (15.09.2026)

## Fehlerbild
Wiederholte 400-Fehler `quantity-precision-mismatch` beim Platzieren von Kauf-Orders für CSCO_US_EQ, INTC_US_EQ und PFE_US_EQ (alle drei erst am 14.09. zur Watchlist hinzugefügt).

## Ursache
`risk_manager.py` hat die berechnete Stückzahl bisher **pauschal auf 6 Nachkommastellen** gerundet (`round(quantity, 6)`). Trading212 erlaubt aber **pro Instrument unterschiedlich viele Nachkommastellen** (manche Aktien nur 4, manche 5, manche nur ganze Stücke) — steht in der von Trading212 gelieferten Instrument-Metadaten-Kennzahl `minTradeQuantity` (`/equity/metadata/instruments`). War die berechnete Stückzahl feiner aufgelöst als für das jeweilige Papier erlaubt, hat Trading212 die Order abgelehnt. (Eine später gemeldete AAPL-Fehlermeldung stammte noch von vor dem Fix/Neustart, nicht von einem neuen Fall.)

## Umgesetzte Änderungen
1. **app/trading212_client.py**: Instrumenten-Metadaten werden jetzt gecacht (1h TTL) und über zwei neue Methoden bereitgestellt: `get_instrument_metadata(ticker)` und `get_min_trade_quantity(ticker)` (liest `minTradeQuantity`, Fallback `0.0001`, falls nicht ermittelbar).
2. **app/risk_manager.py**: Neue Funktion `round_quantity_to_step(quantity, step)` — rundet die Stückzahl auf ein gültiges Vielfaches der instrumentenspezifischen Schrittgröße **ab** (nie auf, damit die Order nie teurer wird als das verfügbare Cash). `calculate_position_size(...)` hat einen neuen optionalen Parameter `quantity_step` (Default `0.000001` = altes Verhalten, falls kein Wert übergeben wird) und nutzt jetzt diese Funktion statt des pauschalen `round(quantity, 6)`.
3. **app/bot_engine.py**: `_enter_position(...)` holt vor der Positionsgrößen-Berechnung per `self.client.get_min_trade_quantity(t212_ticker)` die korrekte Schrittgröße für den jeweiligen Ticker und reicht sie an `calculate_position_size` weiter. Bei Fehler beim Abrufen: Fallback `0.0001`.
4. **README.md**: Start-Kommando in Abschnitt "6. Bot starten" auf `caffeinate -is python run.py` geändert, damit der Mac während des Bot-Laufs nicht in den Ruhezustand geht (sonst pausiert der Bot beim Einschlafen des Macs).

Backups vor der Änderung: `app/risk_manager.py.bak`, `app/trading212_client.py.bak` (neu erstellt in diesem Fix).

## Verifiziert
- Syntax-Check aller drei Python-Dateien (`py_compile`) erfolgreich.
- `round_quantity_to_step` isoliert getestet: rundet z.B. bei Schrittgröße `0.0001` korrekt auf 4 Nachkommastellen ab, bei `1.0` auf ganze Stücke, und liefert `0.0` statt einer zu kleinen Dust-Order, wenn die Stückzahl unter der Schrittgröße liegt.
- Live-Abfrage der tatsächlichen `minTradeQuantity`-Werte für CSCO/INTC/PFE bei Trading212 war aus dieser Session heraus nicht möglich (Netzwerk-Egress zu trading212.com blockiert) — die Lösung fragt die Werte deshalb zur Laufzeit dynamisch vom Bot selbst ab, statt sie hart zu kodieren.

## Offene Punkte / nächste Schritte
- Bot-Prozess neu starten, damit die Code-Änderung greift — künftig am besten mit `caffeinate -is python run.py` statt nur `python run.py`.
- Wie in der Optimierung vom 14.09. empfohlen: Änderung erst kurz in `T212_ENVIRONMENT=practice` beobachten, bevor live weitergelaufen wird.
- Falls trotzdem nochmal `quantity-precision-mismatch` auftritt: Log-Zeile "Keine minTradeQuantity für ... gefunden, nutze Fallback 0.0001" prüfen — das würde bedeuten, dass für das Instrument kein `minTradeQuantity`-Feld in den Trading212-Metadaten steht und der Fallback ggf. weiter angepasst werden muss.
