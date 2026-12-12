# Erweiterung: Mehrere Börsen (EU/US) + EU-Watchlist (16.09.2026)

## Anlass
Anschluss an den FX-Gebühren-Fix: EUR-denominierte Instrumente vermeiden die 0,15%-FX-Gebühr komplett. Nutzerin wollte mehr EU- als US-Titel in der Watchlist. Voraussetzung dafür: der Zwangs-Exit-vor-Börsenschluss-Mechanismus war bisher hart auf US-Börsenschluss (16:00 America/New_York) verdrahtet — für europäische Titel wäre das falsch gewesen.

## Umgesetzte Änderungen
**app/bot_engine.py**:
- Watchlist-Einträge können jetzt ein optionales Feld `"market": "US"` oder `"EU"` tragen (Default `"US"` für Einträge ohne dieses Feld → abwärtskompatibel).
- Neue Konstante `_MARKET_SCHEDULES`: US = America/New_York, Schluss 16:00; EU = Europe/Berlin, Schluss 17:30 (Xetra/Frankfurt regulärer Handel, offiziell bestätigt über die Deutsche-Börse-Website: Mo–Fr 9:00–17:30 CET).
- `_should_flatten_now(settings, market)` generalisiert: nutzt jetzt den Zeitplan des jeweiligen Markts statt pauschal US.
- In `_tick(...)`: `flatten_now` wird jetzt **pro Watchlist-Eintrag** anhand seines `market`-Felds berechnet (vorher einmal pauschal für die ganze Watchlist).
- Kurzer Logik-Check durchgeführt: beide Zeitzonen lösen korrekt auf, keine Fehler.

**watchlist.json**: 7 EU-Titel ergänzt (SAP, Siemens, Allianz, Deutsche Bank, Volkswagen Vz, Deutsche Telekom, BASF), alle mit `"market": "EU"`. Bestehende 6 US-Titel bleiben unverändert, jetzt explizit mit `"market": "US"` markiert. Damit 7 EU vs. 6 US, wie gewünscht.

Backups: `app/bot_engine.py.bak5`, `watchlist.json.bak_eu`.

## ⚠️ Wichtig, vor Live-Nutzung der EU-Titel zu prüfen
Die `t212_ticker`-Codes für die 7 neuen EU-Titel (z.B. `SAPd_EQ`, `SIEd_EQ`, ...) sind ein **best-effort Muster** (Suffix "d" für Xetra/Deutsche Börse, analog zum bestehenden "_US_EQ"-Muster für US-Titel) — **nicht** gegen die Trading212-API verifiziert (aus dieser Session heraus kein Netzwerkzugriff auf trading212.com möglich, wie bereits beim vorherigen Ticker-Problem). Genau für diesen Fall gibt es bereits `check_tickers.py` im Projekt: vor dem nächsten Live-Lauf unbedingt `python check_tickers.py` ausführen — das Skript zeigt bei falschen Tickern automatisch ähnliche, tatsächlich existierende Ticker zur Korrektur an (gleiches Verfahren wie am 14.09. für F/INTC/SOFI/PFE/CSCO empfohlen).

## Offene Punkte / nächste Schritte
- Bot-Prozess neu starten (`caffeinate -is python run.py`).
- `python check_tickers.py` ausführen und ggf. `t212_ticker`-Werte in `watchlist.json` korrigieren.
- Weiterhin offen: kein Backtest, keine strukturierte KPI-Auswertung, nur Market- statt Limit-Orders (siehe frühere Bewertung).
