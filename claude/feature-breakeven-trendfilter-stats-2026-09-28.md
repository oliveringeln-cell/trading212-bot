# Neue Features: Breakeven-Stop, Trendfilter/Marktstruktur, Erfolgs-Kennzahlen (28.09.2026)

## Anlass
Nutzerin hatte vor Trading-Beginn zu Setups/Risikomanagement recherchiert (Screenshots: Heikin-Ashi+100-EMA-Setup, Chance/Risiko-Breakeven-Tabelle, Reversal-Kerzen, Low-Float-Screening, "Trading Business Plan"-Flow). Frage: was davon fehlt im Bot und wäre sinnvoll, v.a. um Gewinne abzusichern? Bewertung: Low-Float-Screening passt NICHT zum Setup (Market-Orders, ~90€ Kapital, hohes Slippage-Risiko) und wurde bewusst nicht umgesetzt. Drei Punkte wurden als sinnvoll identifiziert und umgesetzt (**noch nicht aktiviert**, siehe unten).

## 1. Breakeven-Stop (Gewinne sichern)
Bisher konnte der ATR-Trailing-Stop bei einem Trade, der unrealisiert schon im Plus war, trotzdem noch unter dem Einstiegspreis liegen (bei größerem ATR) - aus einem Gewinn-Trade wurde beim nächsten Rücksetzer doch wieder ein Verlust.

- **app/journal.py**: neue Spalte `initial_stop_loss` (unveränderlich, für die R-Multiple-Berechnung), inkl. automatischer Migration der bestehenden `journal.db` (alte Zeilen bekommen `NULL`, kein Problem).
- **app/risk_manager.py**: `compute_trailing_stop()` kombiniert jetzt ATR-Trailing und einen Breakeven-Lock. Sobald der Kurs um `breakeven_trigger_r` (Default 1.0) x das ursprüngliche Risiko im Plus liegt, wird der Stop mind. auf `Einstiegspreis x (1 + breakeven_buffer_pct/100)` gezogen (Default-Puffer 0,15%). Es gewinnt immer der strengere (höhere) der beiden Stops.
- **app/bot_engine.py**: übergibt `initial_stop_loss` an die Trailing-Logik, schreibt ihn beim Einstieg ins Journal.
- Neue Settings (config.py/schemas.py/Dashboard): `breakeven_trigger_r`, `breakeven_buffer_pct`.
- Verifiziert: isolierte Logik-Tests (Breakeven greift korrekt nur ab Trigger-Schwelle, überschreibt einen zu schwachen ATR-Trailing-Stop, Migration auf echter Journal-Kopie getestet).

## 2. Trendfilter (100-EMA) + Marktstruktur (höheres Tief)
Aus dem recherchierten Setup: "Only take buys if price is above the 100 EMA" + "Higher low above EMA for buys". Bisher handelte die Strategie nur den kurzfristigen EMA9/21-Cross ohne übergeordneten Trendfilter.

- **app/indicators.py**: neue Spalte `ema_trend` (Periode `trend_ema_period`, Default 100) in `add_all_indicators()`. Neue Funktionen `find_swing_lows()` und `bullish_market_structure()` (Fractal-Pivot-Erkennung: bestätigtes Pivot-Tief = niedrigster Punkt in einem Fenster von `market_structure_pivot_window` Balken davor/danach; die letzten beiden bestätigten Pivot-Tiefs müssen ein höheres Tief bilden).
- **app/strategy/ema_rsi_macd.py**: BUY-Bedingung um zwei weitere Pflichtkriterien erweitert (beide unabhängig abschaltbar): `trend_filter_enabled` (Kurs > EMA{trend_ema_period}) und `market_structure_enabled` (höheres Tief bestätigt). Bei Nichterfüllung klare HOLD-Begründung im Log/Dashboard statt generischem "keine Bedingungen erfüllt".
- Neue Settings (config.py/schemas.py/Dashboard): `trend_filter_enabled`, `trend_ema_period`, `market_structure_enabled`, `market_structure_pivot_window`, `market_structure_lookback`.
- Verifiziert: 4 gezielte Szenarien getestet (Preis über/unter Trend-EMA, höheres/tieferes Tief, Filter an/aus) - jeweils exaktes erwartetes Verhalten.

## 3. Erfolgs-Kennzahlen / Erwartungswert-Tracking
Aus dem recherchierten "Trading Business Plan"-Flow: Regeln definieren -> Ergebnis auswerten (Win-Rate, Ø Gewinn/Verlust) -> Profitabilitätstabelle. War bisher komplett unausgewertet im Journal.

- **app/journal.py**: neue Methode `get_stats()` - Win-Rate, Ø Gewinn/Verlust, Chance/Risiko-Verhältnis, Profit-Faktor, Erwartungswert/Trade, benötigte Breakeven-Win-Rate (gleiche Formel wie die recherchierte Tabelle: `100 / (1 + R:R)`), Gesamt-P&L.
- **app/main.py**: neuer Endpunkt `GET /api/stats`.
- **app/static/index.html**: neue Dashboard-Karte "📊 Erfolgs-Kennzahlen" mit allen Kennzahlen, farblich markiert ob tatsächliche Win-Rate über/unter der nötigen Breakeven-Win-Rate liegt.
- **Sofortiger Befund gegen die echten historischen Daten** (8 geschlossene Trades, alle vor dem 17.09.-Fix): Win-Rate 25%, Ø Gewinn/Verlust-Verhältnis nur 0,28 (Verluste im Schnitt ~3,6x größer als Gewinne trotz nominell 2,5:1-Ziel TP/SL) → benötigte Breakeven-Win-Rate 78,3%, tatsächlicher Erwartungswert -0,15€/Trade. Bestätigt, dass der 17.09.-Rauschen-Fix nötig war; die neuen Kennzahlen werden zeigen, ob er (und Punkt 1+2) das verbessern.

## Status: NICHT aktiv
Alle Änderungen sind im Code, aber der Bot-Prozess läuft noch mit dem alten Codestand (Nutzerin wollte bewusst erst alle Punkte fertig haben, bevor neu gestartet wird). Aktivierung: normaler Neustart (`Ctrl+C`, dann `caffeinate -is python run.py`), keine offene Position aktuell → unkritisch.

## Verifiziert
- `python3 -m py_compile` über alle geänderten Dateien → OK.
- Alle Logik-Aenderungen isoliert mit synthetischen und echten Journal-Daten getestet (siehe oben), da FastAPI/uvicorn nur auf dem Mac der Nutzerin läuft, nicht aus dieser Session heraus startbar ist.
- HTML-Struktur der neuen Dashboard-Karte geprüft (Parser-Check, alle IDs vorhanden).

## Offene Punkte / nächste Schritte
- Bot neu starten, danach im Dashboard beobachten: Erfolgs-Kennzahlen-Karte, neue Settings-Felder, Verhalten bei nächsten Signalen (mehr HOLD durch Trend-/Struktur-Filter erwartet, dafür hoffentlich bessere Qualität).
- Backtesting bleibt weiterhin offen (siehe `bewertung-strategie-ideen-2026-09-16.md`) - wäre der nächste sinnvolle Schritt, um die neuen Filter vor dem Live-Einsatz auf historischen Daten zu prüfen statt nur live zu beobachten.
