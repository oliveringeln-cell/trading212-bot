# ETF-Modus

Stand: 2026-12-27 · Oliver · Code: `app/etf_modus.py`, `app/strategy/etf_ziel.py`, `app/kalender.py` · Tests: `tests/test_etf_modus.py` · Regel und Zahlen der Taktik: `taktik-suche-1.md`

**Kurz:** Mit `strategy_mode = "etf"` handelt der Bot keine Aktien mehr, sondern stellt einmal am Tag den Anteil eines Nasdaq-100-ETF auf das Ziel der Taktik. Ohne diese Einstellung ändert sich am Bot nichts. Erlaubt ist der Modus bisher nur im Übungskonto (Dilara, 2026-12-27).

## Ablauf an einem Handelstag
1. Ab 09:15 holt der Bot die Schlusskurse des Nasdaq-100 bis zum letzten US-Handelstag und rechnet das Ziel aus. Fehlen sie, versucht er es alle 10 Minuten neu. Um 12 Uhr gibt er für diesen Tag auf.
2. Liegt der Anteil im Konto mehr als die Schwelle neben dem Ziel, kauft oder verkauft er die Differenz per Marktorder an Xetra. Die Schwelle ist 10 Punkte, bei halbem Einsatz 5. Ist das Ziel 0, verkauft er alles.
3. Höchstens ein Kauf je ETF und Tag. Letzte Order um 17:00, am letzten Handelstag des Jahres um 13:30.

Bot-Kapital = freies Bargeld + ETF-Stücke aus dem Journal des Bots. Es gibt keinen Stop beim Broker. Das gehört zur Taktik, die Grenze ist der Einsatz.

## Einstellungen (`settings.local.json`)
| Wert | Standard | Bedeutung |
|---|---|---|
| `strategy_mode` | `swing` | `etf` schaltet den Modus ein |
| `etf_taktik` | `h1_bremse` | H1 mit Schwankungs-Bremse. `h1_nasdaq` = H1 ohne Bremse |
| `etf_einsatz_pct` | 50 | höchster Anteil am Bot-Kapital. 100 = voll, mehr geht nicht (kein Hebel) |
| `etf_ticker` | `SXRV.DE` → `SXRVd_EQ` | Yahoo-Symbol → Trading-212-Ticker. Der Bot prüft ISIN und Währung selbst |
| `etf_handel_von`, `etf_handel_bis` | 09:15, 17:00 | Handelsfenster, deutsche Zeit |

Not-Aus bei 10 % unter dem Hoch, Tageslimit und Pause gelten wie sonst: Dann verkauft der Bot noch, kauft aber nicht. Der Kill-Switch-Knopf verkauft auch die ETF-Stücke. Eine Kauf-Order, die gerade beim Broker wartet, storniert er.

## Meldungen und was zu tun ist
| Meldung | Heißt | Tun |
|---|---|---|
| „KAUF … unklar“, „VERKAUF … unklar“ | Die Antwort von Trading 212 fehlte. Der Bot handelt nicht, bis der Ausgang feststeht | Meist nichts, er klärt es in wenigen Minuten selbst. Kommt nach 6 Stunden eine Erinnerung: in der App nachsehen, dann `data/order_unklar.json` löschen |
| „… wartet noch“ | Die Order liegt beim Broker und ist nicht ausgeführt | Nichts, der Bot sendet keine zweite |
| „… von Hand verkauft“ | Es liegen weniger Stücke da als im Journal, und Geld ist eingegangen. Käufe ruhen | War das gewollt? Zum Weiterhandeln `data/order_unklar.json` löschen |
| „Bestand in … unklar“ | Weniger Stücke, aber kein Geldeingang | In der App nachsehen. Der Bot handelt nicht, bis es wieder passt |
| „fremde Stücke“ | Im Konto liegen mehr Stücke, als der Bot gekauft hat | Nichts, er fasst sie nicht an. Meldung abstellen: `data/eigene_bestaende.json`, z. B. `{"SXRVd_EQ": 3.5}` |
| „Zustandsdatei unlesbar“ | `data/etf_modus.json` ist kaputt. Käufe ruhen | Bestand in der App mit dem Journal vergleichen, dann `data/order_unklar.json` löschen |
| „heute kein Handel“ | Keine frischen oder keine glaubhaften Kurse | Nichts. Kommt es drei Tage hintereinander: nachsehen |
| „… klappt nicht“ | Trading 212 hat dieselbe Order dreimal abgelehnt oder storniert | Grund lesen. Am nächsten Tag plant der Bot neu |
| „falsches Papier“, „handelt in …“, „Ticker … unbekannt“ | `etf_ticker` passt nicht zum gemeinten ETF | `python check_tickers.py`, Einstellung berichtigen |
| „ohne Verwaltung“ | Der Bot hält ETF-Stücke, läuft aber in einem anderen Modus | Modus zurückstellen oder die Stücke von Hand verkaufen |

## Nie doppelt senden: wie der Bot das sicherstellt
- Vor jeder Order schreibt er seine Absicht in `data/etf_modus.json`. Nach einem Absturz oder einer verlorenen Antwort zählt nur, was der Broker zeigt: Bestand, offene Orders, Order-Historie.
- Steht der Ausgang nach 10 Minuten immer noch nicht fest, bleibt ein Kauf gesperrt, bis ein Mensch nachgesehen hat.
- Ein anderer Verkauf oder der Kill-Switch läuft nie gleichzeitig (gemeinsame Sperre mit dem Rest des Bots).

## Grenzen
- Kurse kommen von Yahoo (rund 15 Minuten alt), nach dem ersten Kauf vom Broker. Weicht der Kurs mehr als 15 % vom letzten Schluss ab, handelt der Bot nicht.
- Außerordentliche US-Feiertage kennt der Kalender nicht. Dann wartet der Bot vergeblich auf Kurse und handelt an dem Tag nicht.
- Gerechnet ist die Taktik mit dem Eröffnungskurs. Der Bot handelt gegen 09:15, der Unterschied wird im Übungskonto gemessen.
- Wird ein Verkauf nur zum Teil ausgeführt, folgt der Rest erst am nächsten Handelstag.
