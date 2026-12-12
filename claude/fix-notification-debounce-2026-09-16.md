# Verbesserung: API-Fehler-Benachrichtigung entprellt (16.09.2026)

## Anlass
Desktop-Benachrichtigung "Trading212-Bot: API-Fehler" mit `Request fehlgeschlagen nach 3 Versuchen: [Errno 8] nodename nor servname provided, or not known` — ein DNS-Fehler (Mac konnte den Trading212-Hostnamen kurz nicht auflösen, z.B. WLAN-/Netzwerk-Aussetzer). Kein Code-Bug: die bestehende Retry-Logik (3 Versuche) und die Loop-Fehlerbehandlung haben bereits korrekt funktioniert, der Bot ist nicht abgestürzt. Laut Rückmeldung ist der Fehler bisher nur einmal aufgetreten.

## Umgesetzte Änderung
**app/bot_engine.py**: Neuer Zähler `_consecutive_tick_errors` (zurückgesetzt bei jedem erfolgreichen Tick) plus Klassenkonstante `_TICK_ERROR_NOTIFY_THRESHOLD = 3`. Die Desktop-Benachrichtigung für Trading212-API-Fehler im Haupt-Loop (`_run_loop`) feuert jetzt erst, wenn der Fehler **3x in Folge** auftritt (und danach alle weiteren 3 Fehlschläge erneut, falls die Störung anhält) — nicht mehr schon beim ersten kurzen Aussetzer. Unterhalb der Schwelle wird der Fehler weiterhin geloggt (Terminal) und im Dashboard-Status vermerkt, nur die Desktop-Push-Benachrichtigung wird unterdrückt. Betrifft nur den Haupt-Loop-Fehler (Kontostand/Portfolio abrufen); die Fehlerbenachrichtigung bei einem fehlgeschlagenen Order-Versuch pro Ticker bleibt unverändert sofort aktiv, da ein missglückter Kauf/Verkauf sofort sichtbar sein soll.

Backup vor der Änderung: `app/bot_engine.py.bak3`.

## Verifiziert
- Syntax-Check (`py_compile`) erfolgreich.
- Diff zeigt ausschließlich Zähler/Schwelle + die neue if/else-Verzweigung um den bestehenden `notify(...)`-Aufruf.

## Offene Punkte
- Bot-Prozess neu starten (`caffeinate -is python run.py`), damit die Änderung greift.
- Falls der DNS-/Netzwerkfehler doch gehäuft auftritt: Internetverbindung, DNS-Einstellungen und ggf. VPN auf dem Mac prüfen — das wäre dann kein Bot-Problem mehr.
