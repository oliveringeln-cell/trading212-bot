# Backtest Swing-Pullback (24.11.2026)

**Ergebnis: kein belastbarer Vorteil. Live-Start der Swing-Strategie nicht empfohlen.**

## Aufbau
- Daten-Hub gefüllt: 96 Symbole (Watchlist + DAX, S&P 500, Euro Stoxx 50, 4 ETFs), 10 Jahre Tageskerzen (11/2016–11/2026), 236.024 Kerzen. Datei: `data/datahub.db`. 2 Symbole mit kürzerer Historie (DTG.DE, P911.DE).
- Backtest: `backtest.py` im Bot-Ordner. Nutzt die echten Strategie- und Indikator-Funktionen des Bots, dazu Marktfilter, Relative-Stärke-Rang, Wiedereinstiegs-Sperre, Breakeven, ATR-Trail, EMA10-Trend-Exit.
- Annahmen: Konto 87 €, Risiko 0,75 % je Trade, Stückelung 0,01, Slippage 0,05 % je Seite, US +0,15 % FX je Seite. Stop-Updates gelten erst am Folgetag (pessimistisch). Keine Earnings-Daten (Filter fehlt im Test).
- Grenze: Universum = heutige Liste, also Survivorship-Bias. Ergebnisse sind eine **Obergrenze**.
- Hinweis: Yahoo lehnt den langen Mac-User-Agent aus der Cloud-VM mit 429 ab, ein kurzer UA geht. Auf dem Mac funktioniert der bisherige UA vermutlich.

## Ergebnisse (6 Läufe von 30 Trial-Budget)
| Variante | Trades | Treffer | Erwartung | Profit-Faktor | Konto 87 € → |
|---|---|---|---|---|---|
| Baseline (1 Position, EU+US) | 214 | 32 % | +0,08 R | 1,09 | 92,31 € (+6 %), DD −16 % |
| A: 3 Positionen | 614 | 34 % | +0,04 R | 0,98 | 84,62 € (−3 %), DD −28 % |
| B: Trail-EMA 21 | 175 | 33 % | −0,01 R | 0,88 | 81,36 € |
| C: Trail-EMA 21 + 4 ATR | 156 | 31 % | 0,00 R | 0,94 | 84,41 € |
| D: nur US | 160 | 28 % | +0,17 R | 1,26 | 97,16 € (+12 %), DD −16 % |
| E: RS-Top 20 % | 213 | 34 % | +0,07 R | 1,04 | 89,34 € |

- Baseline: EU −1,38 € (PF 0,96), US +6,69 € (PF 1,28). Letzte 12 Monate: 26 Trades, PF 1,08.
- DAX Buy&Hold im selben Zeitraum: **+98 %**. Strategie Baseline: +6 %.
- Gates aus dem Umbauplan (PF ≥ 1,3, ≥ 100 Trades OOS, Hold-out positiv) werden von keiner Variante erfüllt. D kommt am nächsten (PF 1,26), ist aber nur auf US-Titeln mit Survivorship-Bias gemessen.

## Entscheidung / Empfehlung
- Swing-Pullback **nicht live** schalten (`max_open_positions` bleibt 0).
- Nächster Test im selben Labor: Momentum-Rotation auf liquiden Werten und EUR-ETFs (wöchentlich/monatlich), Strategie B aus dem Umbauplan.
- Broker-Stop-Order (T212 Stop-Order) bleibt als Sicherheitsbaustein offen, erst relevant, wenn eine Strategie die Gates besteht.

(Spätere Entwicklung: Dilara hat am 24.11. trotzdem Live mit Swing/nur US entschieden, siehe CLAUDE.md.)
