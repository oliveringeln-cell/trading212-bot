"""
Tages-Swing-Strategie: Pullback im Aufwaertstrend (Long only), gerechnet auf TAGESKERZEN.

Idee (abgeleitet aus den verifizierten USIC-Gewinnern J Law und Martin Luk):
  - nur handeln, wenn der Gesamtmarkt mitspielt (Marktfilter, siehe bot_engine)
  - nur die relativ staerksten Aktien (3-Monats-Rendite im oberen Teil des Universums)
  - Einstieg erst NACH einem Ruecksetzer zur EMA9 und nur bei Ausbruch ueber das Hoch der
    Signalkerze (kein Raten, Bestaetigung durch den Kurs)
  - Stop knapp unter dem Ruecksetzer-Tief (enger, strukturell begruendeter Stop)
  - kein festes Kursziel: Gewinner laufen lassen (Breakeven, ATR-Chandelier, Ausstieg bei
    Schlusskurs unter EMA10). Wenige grosse Gewinner statt hoher Trefferquote.

Alle Signale entstehen aus ABGESCHLOSSENEN Tageskerzen. Die 15 Minuten Verzoegerung der
Yahoo-Kurse spielt dadurch kaum eine Rolle (Stops liegen ueber 1 % entfernt).

Die Klasse liefert:
  evaluate(df)        -> SwingSetup (scharf ja/nein, Trigger-Kurs, Stop-Kurs, Begruendung)
  check_trigger(...)  -> ist der Ausbruch gerade da (und nicht schon davongelaufen)?
  trend_exit(df, ...) -> Schlusskurs unter Trail-EMA = Ausstieg
Die Bot-Engine kombiniert das mit Marktfilter, Relative-Staerke-Rang, Positionsgroesse und Orders.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import pandas as pd

from app.strategy.base import Signal, SignalAction, Strategy


@dataclass
class SwingSetup:
    armed: bool
    reason: str
    trigger: Optional[float] = None   # Ausbruchskurs (Hoch der Signalkerze + Puffer)
    stop: Optional[float] = None      # Stop-Kurs (unter dem Ruecksetzer-Tief)
    atr: Optional[float] = None       # Tages-ATR zum Signalzeitpunkt
    close: Optional[float] = None     # Schlusskurs der letzten abgeschlossenen Tageskerze
    ret_lookback: Optional[float] = None  # Rendite ueber das Relative-Staerke-Fenster
    bar_date: Optional[str] = None
    metrics: dict = field(default_factory=dict)


def _f(x) -> Optional[float]:
    """float oder None (NaN/ungueltig -> None)."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def _bar_date(idx) -> Optional[str]:
    try:
        return str(idx.date())
    except Exception:
        return str(idx)


class SwingPullbackStrategy(Strategy):
    name = "swing_pullback"

    # ------------------------------------------------------------------
    def evaluate(self, d: pd.DataFrame) -> SwingSetup:
        """Prueft die letzte ABGESCHLOSSENE Tageskerze auf ein Pullback-Setup.
        `d` muss mit app.indicators.add_swing_indicators angereichert sein."""
        s = self.settings
        sma_n = int(s.get("swing_sma_trend", 50))
        need = sma_n + 10
        if d is None or len(d) < need:
            return SwingSetup(False, f"Zu wenig Tagesdaten ({0 if d is None else len(d)} < {need})")

        cur = d.iloc[-1]
        close, high, low = _f(cur["close"]), _f(cur["high"]), _f(cur["low"])
        atr_v, sma_now = _f(cur["atr"]), _f(cur["sma_trend"])
        sma_prev = _f(d["sma_trend"].iloc[-6])
        ema_f, ema_m = _f(cur["ema_f"]), _f(cur["ema_m"])
        rsi_v, adr = _f(cur["rsi"]), _f(cur["adr_pct"])
        ret = _f(cur["ret_lb"])
        bar_date = _bar_date(d.index[-1])

        if None in (close, high, low, atr_v, sma_now, sma_prev, ema_f, ema_m, rsi_v, adr) or atr_v <= 0:
            return SwingSetup(False, "Indikatoren unvollstaendig", bar_date=bar_date)

        base = dict(atr=atr_v, close=close, ret_lookback=ret, bar_date=bar_date)
        metrics = {"rsi": round(rsi_v, 1), "adr_pct": round(adr, 2), "ema_f": round(ema_f, 4),
                   "ema_m": round(ema_m, 4), "sma_trend": round(sma_now, 4)}

        # 1) Aufwaertstrend: Kurs ueber steigender SMA50, EMA21 ueber SMA50
        if not (close > sma_now and sma_now > sma_prev and ema_m > sma_now):
            return SwingSetup(False, f"Kein Aufwaertstrend (Schluss {close:.2f}, SMA{sma_n} {sma_now:.2f}"
                                     f"{', fallend' if sma_now <= sma_prev else ''})", metrics=metrics, **base)

        # 2) genug Bewegung (sonst fressen Spread/Gebuehren den Trade)
        min_adr = float(s.get("swing_min_adr_pct", 1.5))
        if adr < min_adr:
            return SwingSetup(False, f"Zu traege (ADR {adr:.2f}% < {min_adr:.2f}%)", metrics=metrics, **base)

        # 3) RSI neutral bis stark, nicht ueberhitzt
        rsi_min, rsi_max = float(s.get("swing_rsi_min", 40.0)), float(s.get("swing_rsi_max", 72.0))
        if not (rsi_min <= rsi_v <= rsi_max):
            return SwingSetup(False, f"RSI {rsi_v:.1f} ausserhalb {rsi_min:.0f}-{rsi_max:.0f}", metrics=metrics, **base)

        # 4) Ruecksetzer: in den letzten N Kerzen hat der Kurs die EMA9-Zone beruehrt,
        #    aber die EMA21 nicht klar gebrochen; vorher gab es ein echtes Hoch (Mindesttiefe)
        pb_n = max(2, int(s.get("swing_pullback_bars", 5)))
        window = d.iloc[-pb_n:]
        tol = float(s.get("swing_pullback_tol_atr", 0.5)) * atr_v
        if not bool((window["low"] <= window["ema_f"] + tol).any()):
            return SwingSetup(False, "Kein Ruecksetzer zur EMA9 in den letzten Kerzen", metrics=metrics, **base)
        if bool((window["low"] < window["ema_m"] - 1.0 * atr_v).any()):
            return SwingSetup(False, "Ruecksetzer hat die EMA21 klar gebrochen", metrics=metrics, **base)
        pb_low = float(window["low"].min())
        recent_high = float(d["high"].iloc[-15:].max())
        depth_atr = (recent_high - pb_low) / atr_v
        metrics["pullback_depth_atr"] = round(depth_atr, 2)
        min_depth = float(s.get("swing_pullback_min_depth_atr", 0.8))
        if depth_atr < min_depth:
            return SwingSetup(False, f"Ruecksetzer zu flach ({depth_atr:.2f} ATR < {min_depth:.2f})", metrics=metrics, **base)

        # 5) Signalkerze: Schluss wieder ueber EMA9, nicht ueberdehnt, keine Riesenkerze
        if close <= ema_f:
            return SwingSetup(False, f"Schluss {close:.2f} nicht ueber EMA9 {ema_f:.2f}", metrics=metrics, **base)
        if close > ema_f + 1.5 * atr_v:
            return SwingSetup(False, "Schlusskurs zu weit ueber der EMA9 (ueberdehnt)", metrics=metrics, **base)
        if (high - low) > 2.5 * atr_v:
            return SwingSetup(False, "Signalkerze zu gross (> 2,5 ATR)", metrics=metrics, **base)

        # 6) Trigger und Stop
        buf = float(s.get("swing_trigger_buffer_pct", 0.05)) / 100.0
        trigger = high * (1 + buf)
        stop = min(pb_low, low) - float(s.get("swing_stop_buffer_atr", 0.1)) * atr_v
        min_d = float(s.get("swing_min_stop_atr", 0.7)) * atr_v
        max_d = float(s.get("swing_max_stop_atr", 2.5)) * atr_v
        dist = trigger - stop
        if dist > max_d:
            return SwingSetup(False, f"Stop zu weit ({dist / atr_v:.2f} ATR > {max_d / atr_v:.2f})",
                              metrics=metrics, **base)
        if dist < min_d:
            stop = trigger - min_d
            dist = min_d
        metrics["stop_dist_atr"] = round(dist / atr_v, 2)
        metrics["stop_dist_pct"] = round(dist / trigger * 100, 2)

        reason = (f"Pullback-Setup: Ruecksetzer {depth_atr:.1f} ATR, Schluss {close:.2f} ueber EMA9 {ema_f:.2f}, "
                  f"RSI {rsi_v:.0f} | Trigger {trigger:.2f}, Stop {stop:.2f} ({dist / trigger * 100:.1f}%)")
        return SwingSetup(True, reason, trigger=trigger, stop=stop, metrics=metrics, **base)

    # ------------------------------------------------------------------
    def check_trigger(self, setup: SwingSetup, price: float) -> tuple[bool, str]:
        """Ausbruch ueber den Trigger, aber nicht schon zu weit davongelaufen."""
        if not setup.armed or setup.trigger is None or setup.atr is None or setup.stop is None:
            return False, "Kein scharfes Setup"
        if price <= setup.stop:
            return False, f"Kurs {price:.2f} unter dem Stop {setup.stop:.2f} - Setup ungueltig"
        if price < setup.trigger:
            return False, f"Wartet auf Ausbruch: Kurs {price:.2f} < Trigger {setup.trigger:.2f}"
        max_chase = float(self.settings.get("swing_max_chase_atr", 0.5)) * setup.atr
        if price > setup.trigger + max_chase:
            return False, (f"Ausbruch verpasst: Kurs {price:.2f} liegt mehr als "
                           f"{self.settings.get('swing_max_chase_atr', 0.5)} ATR ueber dem Trigger {setup.trigger:.2f}")
        return True, f"Ausbruch: Kurs {price:.2f} >= Trigger {setup.trigger:.2f}"

    # ------------------------------------------------------------------
    def trend_exit(self, d: pd.DataFrame, entry_date: Optional[str] = None) -> tuple[bool, str, Optional[str]]:
        """Ausstieg, wenn die letzte abgeschlossene Tageskerze unter der Trail-EMA schliesst.
        entry_date (YYYY-MM-DD): Kerzen VOR dem Einstiegstag zaehlen nicht."""
        if d is None or len(d) < 3:
            return False, "zu wenig Daten", None
        bar_date = _bar_date(d.index[-1])
        if entry_date and bar_date and bar_date < entry_date:
            return False, "Kerze liegt vor dem Einstieg", bar_date
        close, trail = _f(d["close"].iloc[-1]), _f(d["ema_trail"].iloc[-1])
        if close is None or trail is None:
            return False, "Indikatoren unvollstaendig", bar_date
        n = int(self.settings.get("swing_trail_ema", 10))
        if close < trail:
            return True, f"Schlusskurs {close:.2f} unter EMA{n} {trail:.2f} ({bar_date})", bar_date
        return False, f"Trend intakt (Schluss {close:.2f} >= EMA{n} {trail:.2f})", bar_date

    # ------------------------------------------------------------------
    def generate_signal(self, df: pd.DataFrame, has_open_position: bool) -> Signal:
        """Schnittstelle der Strategy-Basisklasse. BUY = Setup scharf (der Ausbruch selbst wird in der
        Bot-Engine mit dem aktuellen Kurs geprueft), SELL = Schluss unter Trail-EMA."""
        price = float(df["close"].iloc[-1]) if len(df) else 0.0
        if has_open_position:
            ex, why, _ = self.trend_exit(df)
            return Signal(SignalAction.SELL if ex else SignalAction.HOLD, why, price, {})
        setup = self.evaluate(df)
        ind = dict(setup.metrics)
        if setup.armed:
            ind.update(trigger=setup.trigger, stop=setup.stop)
        return Signal(SignalAction.BUY if setup.armed else SignalAction.HOLD, setup.reason, price, ind)
