"""Die Tages-Taktiken der Papier-Simulation.

Jede Taktik liefert:
  prepare(data, index_df) -> dict sym -> DataFrame mit Indikatoren (nur Vergangenheit, kausal)
  signals(dt, ind, engine) -> Kaufauftraege fuer den naechsten Handelstag
  on_close(pos, df, i)     -> Stop nachziehen / Ausstiegs-Flag nach Tagesschluss (wirkt ab morgen)
  target(entry, stop, order) -> festes Ziel oder None

Die Intraday-Taktik (ORB) steht in sim/intraday.py.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from sim.engine import Order, Position

ROOT = Path(__file__).resolve().parent.parent


def _atr(df: pd.DataFrame, n: int) -> pd.Series:
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def _days_since(engine, sym: str, dt: pd.Timestamp) -> float:
    last = engine.last_exit.get(sym)
    return (dt - pd.Timestamp(last)).days if last else 1e9


def load_settings() -> dict:
    """settings.json plus settings.local.json (wie der Bot). Nur gelesen."""
    s = json.loads((ROOT / "settings.json").read_text(encoding="utf-8"))
    loc = ROOT / "settings.local.json"
    if loc.exists():
        try:
            s.update(json.loads(loc.read_text(encoding="utf-8")))
        except Exception:
            pass
    return s


# ---------------------------------------------------------------------------
class SwingPullback:
    """Nr. 1: heutige Live-Strategie (Swing-Pullback) mit den Werten aus settings.json, Vergleichsbasis.
    Regeln wie backtest.py: Marktfilter ^GSPC > steigender SMA50, Top 40 % nach 63-Tage-Rendite,
    ADR >= 3 % (US), Setup aus app/strategy/swing_pullback.py, Kauf-Stop am Trigger (max. 1 ATR Chase),
    Breakeven bei +1R, Trail 3 ATR, Ausstieg bei Schluss unter EMA10, Ziel-Cap 8R.
    Abweichung zum Live-Bot: kein Quartalszahlen-Filter (keine Termine ohne Bot-Datenquelle)."""
    key = "swing_pullback"
    kind = "daily"
    title = "Swing-Pullback (Live-Strategie)"

    def __init__(self, settings: dict | None = None):
        from app.strategy.swing_pullback import SwingPullbackStrategy  # nur Strategie, kein Broker
        self.S = settings or load_settings()
        self.strat = SwingPullbackStrategy(self.S)

    def prepare(self, data: dict[str, pd.DataFrame], idx: pd.DataFrame) -> dict[str, pd.DataFrame]:
        from app.indicators import add_swing_indicators
        S = self.S
        ind = {s: add_swing_indicators(g, S) for s, g in data.items() if len(g) > 70}
        w = pd.DataFrame({s: d["ret_lb"] for s, d in ind.items()})
        n = w.notna().sum(axis=1)
        r = w.rank(axis=1, method="min") - 1
        pct = r.div((n - 1).where(n > 1), axis=0) * 100
        pct[n == 1] = 100.0
        for s in ind:
            ind[s]["rs_pct"] = pct[s].reindex(ind[s].index)
        c = idx["close"]
        sma = c.rolling(int(S.get("swing_index_sma", 50))).mean()
        self.regime = ((c > sma) & (sma > sma.shift(5))) if S.get("swing_market_filter_enabled", True) \
            else pd.Series(True, index=c.index)
        return ind

    def signals(self, dt, ind, engine) -> list[Order]:
        S = self.S
        if not bool(self.regime.get(dt, False)):
            return []
        top = float(S["swing_rs_top_pct"])
        min_adr = float((S.get("swing_min_adr_pct_by_market") or {}).get("US", S.get("swing_min_adr_pct", 1.5)))
        chase = float(S["swing_max_chase_atr"])
        fee_min = 2 * float(S["fx_fee_pct"]) * float(S["swing_min_stop_fee_ratio"])
        out = []
        for sym, df in ind.items():
            if dt not in df.index:
                continue
            i = df.index.get_loc(dt)
            if i < 60:
                continue
            row = df.iloc[i]
            if not (row["close"] > row["sma_trend"] and row["ema_m"] > row["sma_trend"]):
                continue
            if _days_since(engine, sym, dt) < int(S["swing_reentry_cooldown_days"]):
                continue
            pr = row["rs_pct"]
            if not (pr == pr) or pr < 100 - top or not (row["ret_lb"] > 0):
                continue
            if row["adr_pct"] < min_adr:
                continue
            st = self.strat.evaluate(df.iloc[: i + 1])
            if not st.armed:
                continue
            if (st.trigger - st.stop) / st.trigger * 100 < fee_min:
                continue
            out.append(Order(sym=sym, kind="stop", rank=float(pr), trigger=st.trigger,
                             max_entry=st.trigger + chase * st.atr, stop=st.stop, atr=st.atr,
                             signal_date=str(dt.date()), note=st.reason[:120]))
        return out

    def target(self, entry, stop, order):
        return entry + float(self.S["swing_tp_r_cap"]) * (entry - stop)

    def on_close(self, p: Position, df: pd.DataFrame, i: int) -> None:
        S = self.S
        row = df.iloc[i]
        risk = p.entry - p.init_stop
        ns = p.stop
        if S["swing_breakeven_r"] > 0 and p.hi >= p.entry + S["swing_breakeven_r"] * risk:
            ns = max(ns, p.entry * (1 + S["swing_breakeven_buffer_pct"] / 100))
        if S["swing_trail_atr"] > 0 and p.atr > 0:
            ns = max(ns, p.hi - S["swing_trail_atr"] * p.atr)
        p.stop = ns
        if row["close"] < row["ema_trail"]:
            p.flag_exit = f"Trend-Exit (Schluss unter EMA{int(S['swing_trail_ema'])})"


# ---------------------------------------------------------------------------
class Donchian55:
    """Nr. 3: Trendfolge. Neues 55-Tage-Hoch mit Volumen, Marktfilter ^GSPC > SMA100.
    Einstieg naechste Eroeffnung (max. 1 ATR ueber Schluss), Stop 2 ATR(20),
    Ausstieg bei Schluss unter max(20-Tage-Tief, Chandelier 3 ATR), Zeitstopp 60 Tage ohne +1 ATR."""
    key = "donchian55"
    kind = "daily"
    title = "Donchian-55-Breakout"

    def prepare(self, data, idx):
        ind = {}
        for s, g in data.items():
            d = g.copy()
            d["atr"] = _atr(d, 20)
            d["sma100"] = d["close"].rolling(100).mean()
            d["hh55"] = d["high"].shift(1).rolling(55).max()
            d["hh252"] = d["high"].rolling(252, min_periods=200).max()
            d["vol50"] = d["volume"].rolling(50).mean()
            d["ret126"] = d["close"] / d["close"].shift(126) - 1
            d["ll20"] = d["low"].shift(1).rolling(20).min()   # Tief der 20 Tage VOR heute (sonst greift der Ausstieg nie)
            ind[s] = d
        c = idx["close"]
        self.regime = c > c.rolling(100).mean()
        return ind

    def signals(self, dt, ind, engine):
        if not bool(self.regime.get(dt, False)):
            return []
        out = []
        for sym, df in ind.items():
            if dt not in df.index:
                continue
            r = df.loc[dt]
            if any(not (r[k] == r[k]) for k in ("atr", "sma100", "hh55", "hh252", "vol50", "ret126")):
                continue
            atrp = r["atr"] / r["close"]
            if not (r["close"] > r["sma100"] and r["close"] >= 0.85 * r["hh252"] and 0.015 <= atrp <= 0.05):
                continue
            if not (r["close"] > r["hh55"] and r["volume"] >= 1.2 * r["vol50"]):
                continue
            if _days_since(engine, sym, dt) < 5:
                continue
            out.append(Order(sym=sym, kind="open", rank=float(r["ret126"]), max_entry=r["close"] + r["atr"],
                             stop_atr=2.0, atr=float(r["atr"]), signal_date=str(dt.date()),
                             note=f"55-Tage-Hoch, Vol {r['volume'] / r['vol50']:.1f}x"))
        return out

    def target(self, entry, stop, order):
        return None

    def on_close(self, p, df, i):
        r = df.iloc[i]
        best = max(float(p.extra.get("best_close", 0.0)), float(r["close"]))
        p.extra["best_close"] = best
        trail = max(float(r["ll20"]), p.hi - 3 * float(r["atr"]))
        if r["close"] < trail:
            p.flag_exit = "Trailing (20-Tage-Tief / Chandelier 3 ATR)"
        elif p.bars_held >= 60 and best <= p.entry + p.atr:
            p.flag_exit = "Zeitstopp 60 Tage"


# ---------------------------------------------------------------------------
class IbsReversal:
    """Nr. 4: Mean-Reversion. Schluss nahe Tagestief (IBS < 0,15) und unter dem Vortagestief, im
    Aufwaertstrend (Schluss > SMA200, ^GSPC > SMA200). Kauf naechste Eroeffnung, Stop 1,5 ATR(14).
    Ausstieg naechste Eroeffnung nach Schluss ueber Vortageshoch, IBS > 0,7 oder 5 Tagen."""
    key = "ibs_reversal"
    kind = "daily"
    title = "IBS-Reversal (Mean-Reversion)"

    def prepare(self, data, idx):
        ind = {}
        for s, g in data.items():
            d = g.copy()
            rng = d["high"] - d["low"]
            d["ibs"] = ((d["close"] - d["low"]) / rng).where(rng > 0)
            d["sma200"] = d["close"].rolling(200).mean()
            d["atr"] = _atr(d, 14)
            d["dv20"] = (d["close"] * d["volume"]).rolling(20).mean()
            d["prev_low"] = d["low"].shift(1)
            d["prev_high"] = d["high"].shift(1)
            ind[s] = d
        c = idx["close"]
        self.regime = c > c.rolling(200).mean()
        return ind

    def signals(self, dt, ind, engine):
        if not bool(self.regime.get(dt, False)):
            return []
        out = []
        for sym, df in ind.items():
            if dt not in df.index:
                continue
            r = df.loc[dt]
            if any(not (r[k] == r[k]) for k in ("ibs", "sma200", "atr", "dv20", "prev_low")):
                continue
            if not (r["close"] > r["sma200"] and r["dv20"] > 50e6):
                continue
            if not (r["ibs"] < 0.15 and r["close"] < r["prev_low"]):
                continue
            if (r["high"] - r["low"]) / r["close"] > 0.06:   # Ersatz fuer den fehlenden Quartalszahlen-Filter
                continue
            out.append(Order(sym=sym, kind="open", rank=float(1 - r["ibs"]) + float(r["atr"] / r["close"]),
                             stop_atr=1.5, atr=float(r["atr"]), signal_date=str(dt.date()),
                             note=f"IBS {r['ibs']:.2f}"))
        return out

    def target(self, entry, stop, order):
        return None

    def on_close(self, p, df, i):
        r = df.iloc[i]
        if r["close"] > r["prev_high"]:
            p.flag_exit = "Schluss ueber Vortageshoch"
        elif r["ibs"] == r["ibs"] and r["ibs"] > 0.7:
            p.flag_exit = "IBS > 0,7"
        elif p.bars_held >= 5:
            p.flag_exit = "Zeitstopp 5 Tage"


# ---------------------------------------------------------------------------
class GapDrift:
    """Nr. 5: Gap-Momentum / Post-Earnings-Drift. Gap >= 4 % (< 15 %) mit >= 2x Volumen, Tag schliesst
    stark (Schluss >= Eroeffnung, oberes Drittel, >= +2 % zum Vortag), ueber SMA50, Kurs >= 20 $.
    Kauf naechste Eroeffnung, Stop unter dem Gap-Tages-Tief (-0,1 ATR), Ziel 3R (Limit),
    Ausstieg bei Schluss unter dem Gap-Tief oder nach 10 Tagen."""
    key = "gap_drift"
    kind = "daily"
    title = "Gap-Drift (Gap-Momentum)"

    def prepare(self, data, idx):
        ind = {}
        for s, g in data.items():
            d = g.copy()
            d["prev_close"] = d["close"].shift(1)
            d["vol20"] = d["volume"].shift(1).rolling(20).mean()
            d["sma50"] = d["close"].rolling(50).mean()
            d["atr"] = _atr(d, 14)
            ind[s] = d
        return ind

    def signals(self, dt, ind, engine):
        out = []
        for sym, df in ind.items():
            if dt not in df.index:
                continue
            r = df.loc[dt]
            if any(not (r[k] == r[k]) for k in ("prev_close", "vol20", "sma50", "atr")) or r["vol20"] <= 0:
                continue
            gap = r["open"] / r["prev_close"] - 1
            vr = r["volume"] / r["vol20"]
            rng = r["high"] - r["low"]
            if not (0.04 <= gap < 0.15 and vr >= 2.0):
                continue
            if not (r["close"] >= r["open"] and rng > 0 and (r["close"] - r["low"]) / rng >= 2 / 3):
                continue
            if not (r["close"] > r["sma50"] and r["close"] >= 20 and r["close"] >= r["prev_close"] * 1.02):
                continue
            out.append(Order(sym=sym, kind="open", rank=float(gap * vr), stop=float(r["low"] - 0.1 * r["atr"]),
                             atr=float(r["atr"]), signal_date=str(dt.date()),
                             note=f"Gap {gap * 100:.1f} %, Vol {vr:.1f}x", extra={"gap_low": float(r["low"])}))
        return out

    def target(self, entry, stop, order):
        return entry + 3.0 * (entry - stop)

    def on_close(self, p, df, i):
        r = df.iloc[i]
        if r["close"] < float(p.extra.get("gap_low", 0.0)):
            p.flag_exit = "Schluss unter Gap-Tief"
        elif p.bars_held >= 10:
            p.flag_exit = "Zeitstopp 10 Tage"


DAILY_TACTICS = [SwingPullback, Donchian55, IbsReversal, GapDrift]
