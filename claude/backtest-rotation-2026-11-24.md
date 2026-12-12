# Backtest Momentum-Rotation (24.11.2026)

**Ergebnis: Mit verzerrungsfreiem Universum schlägt die Rotation Buy&Hold nicht. Die hohen Werte mit allen Aktien sind Survivorship-Bias.**

Skript: `rotation.py` im Bot-Ordner. Regeln vorab festgelegt: monatlicher Wechsel zum nächsten Open, Rang nach Rendite über 126 Tage ohne die letzten 21, nur Rendite > 0, Marktfilter (DAX/S&P über SMA200), gleichgewichtet, Top n. Kosten 0,05 % Slippage je Seite, US +0,15 % FX je Seite, Konto 87 €, Stückelung 0,01. Zeitraum 06/2017–11/2026.

| Universum / Variante | Konto 87 € → | p.a. | Max-DD |
|---|---|---|---|
| Alle 96 (Aktien+ETFs), n=3 | 1.723 € | +37 % | −42 % |
| Alle, n=1 | 4.563 € | +52 % | −48 % |
| Alle, n=3, ohne Marktfilter | 5.814 € | +56 % | −49 % |
| Alle, n=3, 252 Tage | 853 € | +27 % | −47 % |
| Nur 4 ETFs, n=3 | 131,61 € | +4,5 % | −21 % |
| 22 alte DAX-Werte + 4 ETFs, n=3 | 120,89 € | +3,5 % | −33 % |
| 22 alte DAX-Werte + 4 ETFs, n=2 | 119,79 € | +3,4 % | −35 % |
| 22 alte DAX-Werte + 4 ETFs, n=3, ohne Marktfilter | 142,86 € | +5,4 % | −56 % |

Vergleich Buy&Hold im selben Zeitraum: DAX +98 % (+7,5 % p.a., DD −39 %), S&P 500 +195 % (+12,1 % p.a., DD −34 %), MSCI-World-ETF (EUNL.DE) +186 % (+11,7 % p.a., DD −34 %).

## Einordnung
- Das Universum „alle 96“ enthält heutige Gewinner (MU, AMD, PLTR, NVDA, CRWD …). Die Auswahl dieser Titel ist erst im Nachhinein bekannt, daher sind +37 bis +56 % p.a. nicht belastbar.
- Auf Universen mit wenig Auswahl-Verzerrung (ETFs, alte DAX-Werte) bleibt die Rotation bei +3,4 bis +5,4 % p.a. und liegt unter Buy&Hold eines Welt-/S&P-ETFs (~+12 % p.a.).
- Trial-Budget: 6 (Swing) + 8 (Rotation) = 14 von 30 verbraucht. Keine weiteren Parametersuchen.

## Folgerung
Keine der getesteten aktiven Strategien schlägt ein passives Halten eines breiten ETFs. Bot bleibt pausiert (`max_open_positions` = 0, `swing_max_open_positions` = 0). Entscheidung über Live/Geld liegt bei Dilara.

(Spätere Entwicklung: Dilara hat am 24.11. trotzdem Live mit Swing/US entschieden, siehe CLAUDE.md.)
