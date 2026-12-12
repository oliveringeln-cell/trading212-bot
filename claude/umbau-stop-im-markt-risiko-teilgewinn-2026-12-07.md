# Umbau 2026-12-07: Stop im Markt, Risiko 1,5 %, Tests Teilgewinn/Kosten

## 1. Risiko
swing_risk_per_trade_pct 0,75 → 1,5; swing_max_position_pct 40 → 70. Sicherung: settings.json.bak_risk15_20261207.
Backtest (J1 / J2 / 2017–2024): +17,9 % (DD −5,7 %) / +12,8 % (DD −4,3 %) / +1,1 % (DD −25,5 %). Bot stoppt bei −15 % vom Hoch (Equity-Kill).

## 2. Stop im Markt (neu)
- Trading212-API: POST /api/v0/equity/orders/stop, Verkaufs-Stop mit negativer Menge, timeValidity GOOD_TILL_CANCEL (Doku geprüft). Limit 1 Anfrage/2 s.
- Neu: app/broker_stop.py (BrokerStopGuard), Client-Methode place_stop_order, Hooks in bot_engine.py (Einstieg, Stop-Nachziehen, Verkauf, Kill-Switch, Journal-Abgleich). Sicherungen: *.bak_brokerstop_20261207.
- Ablauf: Nach Kauf Stop-Order knapp (0,3 %) unter dem Software-Stop. Wird der Software-Stop angehoben (Breakeven/Trail, ab +0,3 %), wird die Order ersetzt. Vor jedem Bot-Verkauf wird der Broker-Stop storniert (sonst sind die Aktien reserviert). Alle ~5 Min. Kontrolle, ob die Order noch aktiv ist. Zustand in data/broker_stops.json.
- Fehler werden abgefangen: bei Fehlschlag läuft der Software-Stop weiter, Benachrichtigung höchstens 1×/Stunde.
- Schalter: swing_broker_stop_enabled (true), swing_broker_stop_offset_pct (0,3).
- Getestet nur mit Fake-Client (setzen, ersetzen, überspringen, Neu-Setzen, Stornieren). Der erste echte Trade ist der erste Live-Test. Neustart des Bots nötig.
- Bekanntes Restrisiko: Stop löst als Market-Order aus (Gap/Slippage möglich). Beim Abgleich nach ausgelöstem Broker-Stop wird der Stop-Preis als Exit-Preis genommen (Journal ungenau).

## 3. Backtests (aktuelle Einstellungen, J1 / J2 / 2017–2024)
| Variante | J1 | J2 | Lang |
|---|---|---|---|
| Aktuell | +17,9 % DD −5,7 % | +12,8 % DD −4,3 % | +1,1 % DD −25,5 % |
| Teilgewinn 50 % bei 1R | +9,3 % DD −3,6 % | +7,6 % DD −4,3 % | +3,0 % DD −16,5 % |
| Teilgewinn 50 % bei 1,5R | +11,1 % | +10,8 % | +1,1 % DD −19,3 % |
| Teilgewinn 33 % bei 2R | +13,8 % | +11,4 % | −0,7 % |
| Kosten-Verhältnis 7 | identisch | identisch | identisch |
| Kosten-Verhältnis 10 | identisch | identisch | +1,6 % |

Ergebnis: Teilgewinn halbiert die Gewinne in den guten Jahren und senkt nur in der schwachen Phase den Rücksetzer → nicht übernommen. Strengere Kostenregel ohne Wirkung (Stop-Abstände sind weit größer als die Gebühren) → nicht übernommen.

## Nachtrag (Entscheidung Dilara, 07.12.)
Das erhöhte Risiko (1,5 %) wurde zurückgenommen: Risiko pro Trade wieder 0,75 %, Equity-Kill-Switch 10 % statt 15 %. Mehr Risiko nur auf ausdrücklichen Wunsch.
