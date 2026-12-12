# Echte Preise, Messfelder, Dashboard-Auswertung, ADX (19.10.2026)

## Befunde (Abgleich Trading212-Verlauf vs. Journal, Trades #27-#49)
- Journal -1,25 EUR, echt laut Kontoauszug -2,31 EUR (Kontostand: -2,20 EUR). Das Journal speicherte als Verkaufspreis den Yahoo-Kurs, nicht den echten Ausführungskurs.
- Echte Quote dieser 23 Trades: 5 Gewinner (22 %), Ø Gewinn ca. +0,05 EUR, Ø Verlust ca. -0,16 EUR.
- **Yahoo liefert Xetra-Kurse ca. 15 Minuten verzögert** ("XETRA - Delayed Quote", Stand 11:09 bei 11:27 Ortszeit). Der Bot entscheidet also auf alten Kursen: Limit-Orders werden oft nicht gefüllt, Stops/Ziele lösen zu spät oder falsch aus (z.B. Take-Profit im Journal bei 39,81, echter Verkauf bei 39,565).
- Außerdem viele stornierte RWE/MB/BMW-Kaufaufträge (Wochenend-Spam vor dem Börsen-geschlossen-Fix).

## Änderungen
1. Offene Positionen: Stop/Ziel/Trailing/Ausstieg nutzen den Echtzeit-Kurs von Trading212 (Position.current_price) statt Yahoo. Einstiegssignale kommen weiter aus (verzögerten) Yahoo-Kerzen.
2. Echter Verkaufspreis: Orderhistorie von Trading212, sonst Kontostandsänderung, sonst Schätzung (Spalte exit_price_source). Rohformat des Historieneintrags wird nach data/last_sell_history_item.json geschrieben (zur Kontrolle).
3. Neue Journal-Spalten: signal_price, atr_at_entry, data_age_min (Alter der letzten Kerze = Datenverzögerung), max_price/min_price (Broker-Kurs im Trade), mfe_pct, mae_pct, exit_signal_price, exit_price_source. Migration automatisch.
4. Trades #27-#49 per Kontoauszug auf echte Preise/P&L korrigiert (Backup data/journal.db.bak_20261019). Trades #10-#26 nicht korrigiert (keine Screenshots).
5. Dashboard: neue Karte "Detail-Auswertung & Wochenbericht" (letzte 7 Tage, nach Uhrzeit, Einstiegsart, Ausstiegsart, Aktie, Messwerte). API: /api/stats/detail.
6. ADX-Seitwärtsfilter (adx_filter_enabled, adx_min 20, adx_period 14): kein Einstieg bei ADX < 20.
Backups: *.bak_realprice. Tests 1-14 in tests/test_engine_paths.py bestanden. Neustart nötig.

## Offene Entscheidung
Echtzeit-Kursdaten für Xetra oder Strategie auf langsamere Zeitrahmen umstellen (Details im Chat). Marktfilter/Relative Stärke: noch nicht umgesetzt. Teilverkauf: bei 1-3 Aktien nicht sinnvoll.
