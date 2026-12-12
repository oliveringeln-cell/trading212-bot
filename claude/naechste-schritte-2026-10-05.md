# Nächste Schritte (Stand 05.10.2026)

## Aktuell: Daten sammeln
Neue Logik läuft nach Neustart (entry_mode=trend_follow, Struktur-Stop mit 1:2-Ziel, 50 Symbole, Poll 120s, max 1 Position). Einige Handelstage beobachten, nach ca. 20 Trades /api/stats auswerten (Win-Rate, Erwartungswert, tatsächliches R:R).

## Als Nächstes: Seitwärts-Modus (von Dilara gewünscht, bewusst zurückgestellt)
Zweiter, separat abschaltbarer Einstiegsmodus für Seitwärtsmärkte:
- Erkennung: 100-EMA flach + Kurs pendelt eng darum (z. B. ADX < 20)
- Einstieg: unteres Ende der Spanne, RSI überverkauft, Kerze dreht nach oben
- Ziel: Mitte der Spanne; Stop knapp unter Spannentief
- Bedenken: R:R in Spannen oft < 1:2; US-Gebühr (0,30 % Rundtrip) frisst enge Spannen; eher für EU-Werte sinnvoll
- Vorher klären: welche Modi (Trend vs. Seitwärts) in den gesammelten Trades was beitragen

## Weitere offene Ideen
- Backtest mit echten Kursen (Sandbox erreicht Yahoo nicht, müsste lokal auf dem Mac laufen)
- Größeres Gewinnziel (z. B. 3R) oder Gewinner per Trailing laufen lassen, statt Risiko pro Trade zu erhöhen
- Health-Check/Benachrichtigung bei API-Ausfall
- Falls nach 2-3 Handelstagen weiterhin kein Trade: Signal-Status prüfen, welcher Filter am häufigsten blockiert, gezielt dort lockern
