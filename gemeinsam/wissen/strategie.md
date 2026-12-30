# Strategie

Stand: 2026-12-12, aus Dilaras Übergabe, Werte mit `settings.json` abgeglichen · **Lies auch:** `backtests.md` (was belegt ist) · `../entscheidungen.md` (warum)

## Ziel
Ein profitabler Bot, der ohne Handarbeit läuft. Dilaras Wunsch: aktiv handeln, mindestens 0,5–1 % pro Tag. **Das ist durch die Backtests nicht gedeckt und unrealistisch.** Das immer offen sagen.

## Rahmen
Trading 212 Invest, EUR-Konto, nur Long. US-Aktien kosten 0,15 % Währungsgebühr je Richtung. Kleines Konto: Mindeststückelung und Spread fallen stark ins Gewicht.

## Aktiv: Swing-Pullback (`strategy_mode = swing`, `app/strategy/swing_pullback.py`)
Rücksetzer im Aufwärtstrend auf Tageskerzen.
- **Marktfilter:** Index über steigendem SMA50 (US `^GSPC`, EU `^GDAXI`). Nur die stärksten 40 % nach 63-Tage-Rendite.
- **Setup:** Schluss > SMA50, SMA50 steigend, EMA21 > SMA50, RSI 40–72, Rücksetzer zur EMA9, dann Rückeroberung. Mittlere Tagesspanne ≥ 1,5 %, in den USA ≥ 3 %.
- **Einstieg:** Ausbruch über das Hoch der Signalkerze, Limit-Order. `swing_max_chase_atr` 1,0 (seit 2026-12-03, vorher 0,5).
- **Ausstieg:** Stop unter dem Rücksetzer-Tief (0,7–2,5 ATR), Breakeven bei +1R, Nachziehen mit 3 ATR, Verkauf bei Tagesschluss unter EMA10, Sicherheitsziel 8R.
- **Quartalszahlen:** kein Einstieg 3 Tage vorher (Termine von Yahoo).

## Zweite Taktik, nur Übungskonto: H1 mit Schwankungs-Bremse (`strategy_mode = etf`, `app/strategy/etf_ziel.py`)
Je ein Drittel des Kapitals liegt im Nasdaq-100-ETF, solange der Index über seinem Durchschnitt der letzten 50, 150 und 200 Tage steht. Schwankt er stärker als 20 % im Jahr, ist entsprechend weniger Geld im Markt. Kein Stop beim Broker, der Standard ist halber Einsatz. Regel und Zahlen: `taktik-suche-1.md`, Ablauf und Meldungen: `etf-modus.md`. Echtes Geld: nein (Dilara, 2026-12-27).

## Risiko
- 0,75 % pro Trade, höchstens 40 % des Kontos je Position, höchstens 1 Position.
- Kill-Switch bei 10 % unter dem Hoch: keine neuen Einstiege bis zu Dilaras Freigabe.
- Tageslimit 3 %, Wiedereinstieg in denselben Titel frühestens nach 3 Tagen, Cash-Puffer 1 %, Gebührenprüfung vor jedem Einstieg.

## Verworfen: Intraday (`ema_rsi_macd.py`, 5-Minuten-Kerzen)
49 Trades, im Schnitt rund −0,10 € pro Trade. Noch im Code, nicht ohne Backtest reaktivieren.

## Gates (vorab festgelegt, `claude/umbau-plan-2026-10-27.md`)
- Out-of-Sample: Profit-Faktor ≥ 1,3, mindestens 100 Trades, Drawdown ≤ 25 %.
- Mindestens 60 % der Walk-Forward-Fenster positiv, Nachbar-Parameter ähnlich gut.
- Hold-out der letzten 12 Monate positiv, mindestens 50 % des Out-of-Sample-Werts.
- Höchstens 30 getestete Varianten je Strategie-Familie. **Mit rund 36 schon überschritten**, daher keine Parameter-Suche ohne frischen Hold-out.
