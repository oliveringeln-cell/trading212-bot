"""
Standard-Strategie: EMA-Crossover + RSI-Filter + MACD-Bestätigung + Volumen-Spike.

Nur Long (Invest-Konto erlaubt keine Leerverkäufe):

LONG-EINSTIEG (BUY):
  1. EMA(fast) kreuzt EMA(slow) von unten nach oben UND liegt danach um
     mindestens ema_cross_min_margin_pct % darüber (bullisher Crossover,
     Rauschen-Filter)                                                    [Pflicht]
  2. RSI liegt im "gesunden" Bereich (nicht überkauft) zwischen rsi_buy_min/-max [Pflicht]
  3. UND beide Bestätigungen gleichzeitig: MACD-Histogramm positiv UND Volumen-Spike
     (Stand 09/2026: von "mindestens eine" zurück auf "beide", weil die
     gelockerte Variante zu viele schwache/verrauschte Signale erzeugte,
     die direkt vom Stop-Loss wieder ausgestoppt wurden)
  4. Trendfilter (Stand 09/2026, abschaltbar via trend_filter_enabled): Kurs muss
     über der langfristigen trend_ema_period-EMA (Default 100) liegen - nur in
     einem übergeordneten Aufwärtstrend handeln, kein Long gegen den Trend    [Pflicht]
  5. Marktstruktur (Stand 09/2026, abschaltbar via market_structure_enabled): die
     letzten beiden bestätigten Pivot-Tiefs müssen ein höheres Tief bilden
     (siehe app/indicators.py: bullish_market_structure)                     [Pflicht]

AUSSTIEG (SELL) einer offenen Position, wenn EINE Bedingung erfüllt ist:
  1. EMA(fast) kreuzt EMA(slow) von oben nach unten (bärischer Crossover)
  2. RSI übersteigt rsi_exit_overbought (Gewinnmitnahme bei Überhitzung)
  3. MACD-Histogramm dreht von positiv auf negativ

Stop-Loss/Take-Profit werden NICHT hier, sondern vom RiskManager auf Basis
von ATR bzw. fixem Prozentsatz überwacht (siehe risk_manager.py / bot_engine.py).
"""
from __future__ import annotations

import pandas as pd

from app.indicators import bullish_market_structure
from app.strategy.base import Signal, SignalAction, Strategy


class EmaRsiMacdStrategy(Strategy):
    name = "ema_rsi_macd"

    def generate_signal(self, df: pd.DataFrame, has_open_position: bool) -> Signal:
        if len(df) < 2:
            return Signal(SignalAction.HOLD, "Zu wenig Kerzendaten", float(df["close"].iloc[-1]), {})

        prev, cur = df.iloc[-2], df.iloc[-1]
        price = float(cur["close"])

        # Rauschen-Filter: ein Crossover zaehlt erst, wenn der schnelle EMA den
        # langsamen um mindestens diesen relativen Abstand ueber-/unterschreitet.
        # Ohne das feuerten Crossover wie "52.19 > 52.19" (praktisch Gleichstand)
        # als vollwertiges Signal -> Einstieg direkt im Rauschen, sofortiger
        # Stop-Loss bei der naechsten kleinen Gegenbewegung.
        margin = self.settings.get("ema_cross_min_margin_pct", 0.05) / 100.0
        bullish_cross = (
            prev["ema_fast"] <= prev["ema_slow"]
            and cur["ema_fast"] > cur["ema_slow"] * (1 + margin)
        )
        bearish_cross = (
            prev["ema_fast"] >= prev["ema_slow"]
            and cur["ema_fast"] < cur["ema_slow"] * (1 - margin)
        )

        indicators = {
            "ema_fast": float(cur["ema_fast"]),
            "ema_slow": float(cur["ema_slow"]),
            "rsi": float(cur["rsi"]),
            "macd_hist": float(cur["macd_hist"]),
            "volume_spike": bool(cur["volume_spike"]),
        }

        if not has_open_position:
            rsi_ok = self.settings["rsi_buy_min"] <= cur["rsi"] <= self.settings["rsi_buy_max"]
            macd_ok = cur["macd_hist"] > 0
            volume_ok = bool(cur["volume_spike"])

            # Kernbedingungen (Pflicht): EMA-Crossover + RSI im Zielbereich.
            # Bestätigung: beide muessen zutreffen (MACD-Momentum UND Volumen-Spike)
            # -> seltenere, aber verlaesslichere Einstiege statt Rauschen-Signalen.
            confirmation_ok = macd_ok and volume_ok

            # Trendfilter: nur Long im übergeordneten Aufwärtstrend (Kurs > lange EMA).
            trend_filter_enabled = self.settings.get("trend_filter_enabled", True)
            ema_trend_value = float(cur["ema_trend"]) if "ema_trend" in cur else None
            trend_ok = (not trend_filter_enabled) or (ema_trend_value is not None and price > ema_trend_value)
            indicators["ema_trend"] = ema_trend_value

            # Marktstruktur: höheres Tief bestätigt einen intakten Aufwärtstrend zusätzlich
            # zum reinen EMA-Filter (siehe app/indicators.py: bullish_market_structure).
            market_structure_enabled = self.settings.get("market_structure_enabled", True)
            if market_structure_enabled:
                structure_ok, structure_reason = bullish_market_structure(
                    df,
                    pivot_window=int(self.settings.get("market_structure_pivot_window", 2)),
                    lookback=int(self.settings.get("market_structure_lookback", 40)),
                )
            else:
                structure_ok, structure_reason = True, "Marktstruktur-Filter deaktiviert"
            indicators["market_structure_reason"] = structure_reason

            # --- Einstiegs-Modus ---------------------------------------------------
            # "crossover":    nur EMA-Cross exakt in der letzten Kerze (sehr selten)
            # "trend_follow": Einstieg im bestehenden Aufwaertstrend: fast-EMA ueber slow-EMA
            #                 UND (Cross vor <= N Kerzen ODER Kurs hat fast-EMA nach einem
            #                 Ruecksetzer gerade zurueckerobert). Volumen-Spike optional.
            entry_mode = str(self.settings.get("entry_mode", "trend_follow"))
            if entry_mode == "trend_follow":
                n_back = max(1, min(int(self.settings.get("entry_cross_lookback_bars", 6)), len(df) - 2))
                uptrend_state = cur["ema_fast"] > cur["ema_slow"] * (1 + margin)
                recent_cross = False
                for i in range(0, n_back):
                    c_i, p_i = df.iloc[-1 - i], df.iloc[-2 - i]
                    if p_i["ema_fast"] <= p_i["ema_slow"] and c_i["ema_fast"] > c_i["ema_slow"]:
                        recent_cross = True
                        break
                reclaim = (
                    cur["close"] > cur["ema_fast"]
                    and prev["close"] <= prev["ema_fast"]
                    and bool((df["close"].iloc[-1 - n_back:-1] < df["ema_fast"].iloc[-1 - n_back:-1]).any())
                )
                # Rueckeroberungs-Einstiege waren im Journal klar schlechter (3 von 18 Gewinner):
                # nur mit ausreichend Momentum (RSI) zulassen. Frischer EMA-Cross bleibt unveraendert.
                reclaim_min_rsi = float(self.settings.get("reclaim_entry_min_rsi", 58.0))
                reclaim_ok = reclaim and cur["rsi"] >= reclaim_min_rsi
                entry_trigger = uptrend_state and (recent_cross or reclaim_ok)
                trigger_text = "Cross vor <= %d Kerzen" % n_back if recent_cross else "fast-EMA zurueckerobert"
                if self.settings.get("entry_require_volume_spike", False):
                    mode_confirmation_ok = macd_ok and volume_ok
                else:
                    mode_confirmation_ok = macd_ok
            else:
                entry_trigger = bullish_cross
                trigger_text = "EMA-Bullish-Crossover"
                mode_confirmation_ok = confirmation_ok

            # Seitwaerts-Filter (ADX): ohne Trendstaerke laufen EMA-Signale nur in Rauschen.
            adx_val = float(cur["adx"]) if "adx" in cur and cur["adx"] == cur["adx"] else None
            indicators["adx"] = adx_val
            adx_min = float(self.settings.get("adx_min", 20.0))
            adx_ok = (not self.settings.get("adx_filter_enabled", True)) or adx_val is None or adx_val >= adx_min
            if entry_trigger and rsi_ok and mode_confirmation_ok and trend_ok and structure_ok and not adx_ok:
                return Signal(SignalAction.HOLD, f"Signal ok, aber Seitwaertsmarkt (ADX {adx_val:.1f} < {adx_min:.0f})", price, indicators)
            structure_ok = structure_ok and adx_ok

            if entry_trigger and rsi_ok and mode_confirmation_ok and trend_ok and structure_ok:
                confirmations = []
                if macd_ok:
                    confirmations.append(f"MACD-Hist={indicators['macd_hist']:.4f} > 0")
                if volume_ok:
                    confirmations.append("Volumen-Spike bestätigt")
                if trend_filter_enabled:
                    confirmations.append(f"Kurs {price:.2f} > EMA{int(self.settings.get('trend_ema_period', 100))} {ema_trend_value:.2f}")
                if market_structure_enabled:
                    confirmations.append(structure_reason)
                reason = (
                    f"{trigger_text} ({indicators['ema_fast']:.2f} > {indicators['ema_slow']:.2f}), "
                    f"RSI={indicators['rsi']:.1f} im Zielbereich, " + " + ".join(confirmations)
                )
                return Signal(SignalAction.BUY, reason, price, indicators)

            if entry_trigger and rsi_ok and mode_confirmation_ok and not trend_ok:
                return Signal(SignalAction.HOLD, f"EMA/RSI/MACD/Volumen ok, aber Trendfilter nicht erfüllt (Kurs unter EMA{int(self.settings.get('trend_ema_period', 100))})", price, indicators)

            if entry_trigger and rsi_ok and mode_confirmation_ok and trend_ok and not structure_ok:
                return Signal(SignalAction.HOLD, f"EMA/RSI/MACD/Volumen/Trend ok, aber Marktstruktur nicht erfüllt: {structure_reason}", price, indicators)

            return Signal(SignalAction.HOLD, "Keine Long-Einstiegsbedingungen erfüllt", price, indicators)

        # Es existiert bereits eine offene Position -> Exit-Logik prüfen
        if bearish_cross:
            return Signal(SignalAction.SELL, "EMA-Bearish-Crossover -> Trendwechsel", price, indicators)

        if cur["rsi"] >= self.settings["rsi_exit_overbought"]:
            return Signal(SignalAction.SELL, f"RSI überkauft ({indicators['rsi']:.1f}) -> Gewinnmitnahme", price, indicators)

        if prev["macd_hist"] > 0 and cur["macd_hist"] <= 0:
            # Auf 5-Minuten-Kerzen dreht der MACD bei fast jedem Ruecksetzer kurz negativ. Optional
            # (Standard) verkauft er nur, wenn der Kurs zusaetzlich unter die langsame EMA faellt,
            # also der Trend wirklich gebrochen ist und nicht nur pausiert.
            if (not self.settings.get("macd_exit_requires_trend_break", True)
                    or cur["close"] < cur["ema_slow"]):
                return Signal(SignalAction.SELL, "MACD-Histogramm dreht negativ -> Momentum verloren", price, indicators)

        return Signal(SignalAction.HOLD, "Position wird gehalten", price, indicators)
