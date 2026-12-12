# Jahressimulation und Optimierung (2026-12-03)

Aufbau: Swing-Strategie, nur US, 1 Position, Konto 87 €, Kosten wie bisher. Daten bis 03.12.2026.
- J1 = 03.12.2025–03.12.2026 (Optimierungsjahr), J2 = 03.12.2024–02.12.2025 (Gegenprobe), Lang = 06/2017–12/2024 (zusätzliche Kontrolle).

## Basis (unverändert)
| Zeitraum | Trades | Profit-Faktor | Summe |
|---|---|---|---|
| J1 | 18 | 2,25 | +4,88 € |
| J2 | 18 | 3,37 | +7,89 € |
| Lang (7,5 Jahre) | 124 | 0,89 | −3,52 € |

Kernbefund: Der Vorteil der Strategie liegt fast nur in den letzten zwei Jahren (starker Aufwärtstrend). 2017–2024 war sie nicht profitabel. Das ist Regimeabhängigkeit, kein Beleg für dauerhaften Edge.

## Parametersuche (je ein Parameter, ~21 Läufe)
Getestet: rs_top_pct, breakeven_r, trail_atr, tp_r_cap, rsi_max, pullback_tol, reentry_cooldown, max_chase, stop_buffer, min_stop_atr.
Kein Parameter außer einem verbesserte alle drei Zeiträume:
- swing_max_chase_atr 0,5 → 1,0: J1 PF 2,25 → 3,15 (+6,91 €), J2 3,37 → 3,62 (+8,13 €), Lang 0,89 → 1,00. **Übernommen** (settings.json, Sicherung settings.json.bak_chase_20261203, wirkt ohne Neustart).
- tp_r_cap 12: J1/J2 besser, Lang etwas schlechter, in Kombination mit chase 1,0 schlechter als chase allein → nicht übernommen.
- Schlechter: breakeven 0,75, trail 2, cooldown 0/6, stop_buffer 0,2 (J2 und Lang schwächer).

## Einordnung
- Trial-Budget: damit ca. 36 Varianten getestet (Plan: 30) → Mehrfachtest-Risiko, Verbesserung ist klein und nicht abgesichert.
- Lang bleibt bei PF 1,00 (kein Gewinn). Erwartung für die Zukunft eher zwischen Lang und J1/J2.
- Backtest nimmt Einstieg am Trigger/Gap-Open an; bei max_chase 1,0 ist Live-Slippage höher möglich → im Journal beobachten.
