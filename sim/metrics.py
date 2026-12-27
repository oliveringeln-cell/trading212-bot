"""Kennzahlen und Gate-Pruefung (Gates aus gemeinsam/wissen/strategie.md)."""
from __future__ import annotations

import math

import pandas as pd

GATE_PF, GATE_TRADES, GATE_DD = 1.3, 100, 25.0
GATE_WF_SHARE = 0.60


def pf(pnls) -> float:
    w = sum(x for x in pnls if x > 0)
    l = -sum(x for x in pnls if x <= 0)
    if l == 0:
        return float("inf") if w > 0 else 0.0
    return w / l


def max_dd(equity: pd.Series) -> float:
    if equity.empty:
        return 0.0
    return float((equity / equity.cummax() - 1).min() * 100)


def summarize(trades: list[dict], equity: list[tuple[str, float]], start_capital: float) -> dict:
    t = pd.DataFrame(trades)
    eq = pd.Series({pd.Timestamp(str(k)[:10]): v for k, v in equity}, dtype=float)
    eq = eq[~eq.index.duplicated(keep="last")].sort_index()
    final = float(eq.iloc[-1]) if len(eq) else start_capital
    out = dict(trades=int(len(t)), final_eur=round(final, 2), return_pct=round((final / start_capital - 1) * 100, 2),
               max_dd_pct=round(max_dd(pd.concat([pd.Series([start_capital], index=[eq.index[0] - pd.Timedelta(days=1)]), eq])
                                       if len(eq) else eq), 2))
    if len(eq) >= 2:
        months = max((eq.index[-1] - eq.index[0]).days / 30.44, 1e-9)
        out["months"] = round(months, 1)
        out["monthly_pct"] = round(((final / start_capital) ** (1 / months) - 1) * 100, 3) if final > 0 else -100.0
    if t.empty:
        out.update(winrate_pct=None, pf=None, sum_r=0.0, avg_r=None, pnl_eur=0.0, fees_eur=0.0)
        return out
    out.update(winrate_pct=round((t.pnl_eur > 0).mean() * 100, 1), pf=round(pf(t.pnl_eur), 2),
               sum_r=round(float(t.r.sum()), 2), avg_r=round(float(t.r.mean()), 3),
               pnl_eur=round(float(t.pnl_eur.sum()), 2), fees_eur=round(float(t.fees_eur.sum() + t.slippage_eur.sum()), 2),
               best_r=round(float(t.r.max()), 2), worst_r=round(float(t.r.min()), 2))
    return out


def gates(trades: list[dict], summ: dict, holdout_start: pd.Timestamp, intraday: bool = False) -> dict:
    """Gate-Pruefung. Regeln wurden vorab festgelegt und nicht an diese Daten angepasst, daher zaehlt der
    ganze Zeitraum vor dem Hold-out als Out-of-Sample. Nachbar-Parameter: nicht geprueft."""
    t = pd.DataFrame(trades)
    g: dict = {}
    if intraday:
        g["hinweis"] = "Nur rund 60 Handelstage 5m-Daten bei Yahoo: Gates nicht pruefbar"
    g["pf_ok"] = bool(summ.get("pf") is not None and summ["pf"] >= GATE_PF)
    g["trades_ok"] = bool(summ["trades"] >= GATE_TRADES)
    g["dd_ok"] = bool(-summ["max_dd_pct"] <= GATE_DD)
    if t.empty:
        g.update(wf_share=None, wf_ok=False, holdout_ok=False, passed=False)
        return g
    t["exit_ts"] = pd.to_datetime(t.exit_time.astype(str).str[:10])
    years = t.groupby(t.exit_ts.dt.year).pnl_eur.sum()
    g["years"] = {int(y): round(float(v), 2) for y, v in years.items()}
    g["wf_share"] = round(float((years > 0).mean()), 2) if len(years) else None
    g["wf_ok"] = bool(g["wf_share"] is not None and g["wf_share"] >= GATE_WF_SHARE and len(years) >= 3)
    ho = t[t.exit_ts >= holdout_start]
    pre = t[t.exit_ts < holdout_start]
    g["holdout_trades"] = int(len(ho))
    g["holdout_pnl_eur"] = round(float(ho.pnl_eur.sum()), 2)
    g["holdout_avg_r"] = round(float(ho.r.mean()), 3) if len(ho) else None
    g["pre_avg_r"] = round(float(pre.r.mean()), 3) if len(pre) else None
    g["holdout_pf"] = round(pf(ho.pnl_eur), 2) if len(ho) else None
    g["holdout_ok"] = bool(len(ho) and g["holdout_pnl_eur"] > 0 and g["pre_avg_r"] is not None
                           and g["pre_avg_r"] > 0 and g["holdout_avg_r"] >= 0.5 * g["pre_avg_r"])
    g["passed"] = bool(not intraday and g["pf_ok"] and g["trades_ok"] and g["dd_ok"] and g["wf_ok"] and g["holdout_ok"])
    return g


def fmt(x, nd=2, suffix="") -> str:
    if x is None or (isinstance(x, float) and (math.isnan(x))):
        return "–"
    if isinstance(x, float) and math.isinf(x):
        return "∞"
    if isinstance(x, (int,)) and not isinstance(x, bool):
        return f"{x}{suffix}"
    return f"{x:.{nd}f}{suffix}".replace(".", ",")
