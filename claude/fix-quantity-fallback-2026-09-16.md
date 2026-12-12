# Fix: unsicherer Fallback bei Mengen-Schrittgröße (16.09.2026)

## Anlass
Neuer `quantity-precision-mismatch`-Fehler bei DBKd_EQ (Deutsche Bank, neuer EU-Titel) — obwohl der Fix vom 15.09. (`get_min_trade_quantity`) genau das eigentlich verhindern sollte.

## Ursache
Der bisherige Fallback in `Trading212Client.get_min_trade_quantity(...)`, falls die Instrument-Metadaten nicht ermittelt werden konnten (z.B. Netzwerkfehler, Ticker nicht im lokalen Cache gefunden), war `0.0001` (4 Nachkommastellen). Das ist **nicht** für jedes Instrument sicher: manche Aktien erlauben nur ganze Stücke oder z.B. nur 2 Nachkommastellen — dann ist ein auf 4 Nachkommastellen gerundeter Wert kein gültiges Vielfaches der tatsächlich erlaubten Schrittgröße und wird von Trading212 abgelehnt. Der ursprüngliche Fix ging fälschlich davon aus, "mehr Nachkommastellen als nötig runden" sei immer sicher — das stimmt nur, wenn der Fallback-Wert **feiner oder gleich** der echten Schrittgröße ist, nicht zwangsläufig gröber.

## Umgesetzte Änderung
**app/trading212_client.py** (`get_min_trade_quantity`) und **app/bot_engine.py** (`_enter_position`, Exception-Fallback): Fallback von `0.0001` auf `1.0` (ganze Stücke) geändert. Eine ganzzahlige Stückzahl ist immer ein gültiges Vielfaches jeder realistischen Schrittgröße (1, 0.1, 0.01, 0.001, 0.0001, ...), unabhängig davon, wie fein oder grob die tatsächlich erlaubte Präzision ist. Konsequenz im Fallback-Fall: die Positionsgröße kann auf 0 abgerundet werden und der Trade fällt aus (bei kleinem Konto und teurer Aktie) — das ist beabsichtigt und immer noch besser als ein von Trading212 abgelehnter Order-Versuch.

Backup: bereits vorhandenes `app/trading212_client.py.bak_fees` deckt den Vorzustand ab (keine weitere Sicherung nötig, Änderung ist klein und lokal).

## Verifiziert
- Syntax-Check (`py_compile`) für beide Dateien erfolgreich.

## Offene Frage an Nutzerin
Zeitgleich kam wiederholt (mehrfach, ca. 40 Min. nach dem Cash-Puffer-Fix von heute Nachmittag) derselbe `insufficient-free-for-stocks-buy`-Fehler bei DTEd_EQ. Das deutet stark darauf hin, dass der Bot-Prozess seit den letzten Fixes (Cash-Puffer, EU-Märkte) noch **nicht neu gestartet** wurde und weiterhin mit altem Code läuft. Muss noch bestätigt werden.
