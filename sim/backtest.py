"""Historischer Backtest aller Papier-Taktiken.

Aufruf: python -m sim.backtest [--start 2017-01-01] [--refresh]
Tages-Taktiken: Tageskerzen von Yahoo ab 2015-06 (Vorlauf fuer Indikatoren), Auswertung ab --start.
Intraday (ORB): 5m-Kerzen, so weit Yahoo reicht (rund 60 Tage).
Ergebnis: sim/backtest_results.json und sim/backtest_results.md (beide im Repo, der Bericht liest sie).

ACHTUNG Survivorship-Bias: Universum = heutige US-Titel aus watchlist.json. Alle Werte sind eine Obergrenze.
"""
from __future__ import annotations

import argparse
import json
import pickle
import time
from datetime import date
from pathlib import Path

import pandas as pd

from sim import marketdata as md
from sim.engine import Account, DailyEngine, START_CAPITAL
from sim.intraday import OrbRvol, run_intraday_backtest
from sim.metrics import gates, summarize, fmt
from sim.tactics import DAILY_TACTICS

HERE = Path(__file__).resolve().parent
CACHE = HERE / "data" / "cache"
RESULTS_JSON = HERE / "backtest_results.json"
RESULTS_MD = HERE / "backtest_results.md"


def _cached(name: str, fn, refresh: bool):
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / f"{name}.pkl"
    if p.exists() and not refresh and time.time() - p.stat().st_mtime < 20 * 3600:
        return pickle.loads(p.read_bytes())
    data = fn()
    p.write_bytes(pickle.dumps(data))
    return data


def run_daily(tactic, data: dict[str, pd.DataFrame], idx: pd.DataFrame, start: str) -> Account:
    ind = tactic.prepare(data, idx)
    acc = Account()
    eng = DailyEngine(tactic, acc)
    days = sorted(set().union(*[set(d.index) for d in ind.values()]))
    for d in days:
        if d >= pd.Timestamp(start):
            eng.process_day(d, ind)
    return acc


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2017-01-01")
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args(argv)
    try:
        import sys
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    uni = md.us_universe()
    final_day = md.last_final_day()
    daily = _cached("daily", lambda: md.download(uni + [md.INDEX_SYMBOL], "1d", start="2015-06-01", min_interval=0),
                    a.refresh)
    daily = md.drop_unfinished_daily(daily, final_day)
    idx = daily.pop(md.INDEX_SYMBOL)
    intr = _cached("intraday5m", lambda: md.download(uni, "5m", period="60d", min_interval=0), a.refresh)
    last = max(g.index.max() for g in daily.values())
    holdout = last - pd.DateOffset(months=12)
    res: dict = dict(created=str(date.today()), start=a.start, end=str(last.date()), holdout_start=str(holdout.date()),
                     universe=len(daily), costs="FX 0,15 % + Slippage 0,10 % je Richtung",
                     bias="Survivorship-Bias: heutige Titel, Werte sind eine Obergrenze", tactics={})
    for T in DAILY_TACTICS:
        t0 = time.time()
        tac = T()
        acc = run_daily(tac, daily, idx, a.start)
        s = summarize(acc.trades, acc.equity, START_CAPITAL)
        g = gates(acc.trades, s, holdout)
        res["tactics"][tac.key] = dict(title=tac.title, kind="daily", period=f"{a.start} bis {last.date()}",
                                       summary=s, gates=g, variants=1, seconds=round(time.time() - t0, 1))
        print(f"{tac.key}: {s}", flush=True)
    acc = run_intraday_backtest(intr)
    s = summarize(acc.trades, acc.equity, START_CAPITAL)
    days = sorted({str(k)[:10] for k, _ in acc.equity})
    g = gates(acc.trades, s, pd.Timestamp(days[0]) if days else holdout, intraday=True)
    res["tactics"][OrbRvol.key] = dict(title=OrbRvol.title, kind="intraday",
                                       period=f"{days[0]} bis {days[-1]}" if days else "–",
                                       summary=s, gates=g, variants=2)
    print(f"{OrbRvol.key}: {s}", flush=True)
    # Vergleich Buy & Hold
    c = idx["close"][idx.index >= pd.Timestamp(a.start)]
    yrs = (c.index[-1] - c.index[0]).days / 365.25
    res["benchmark"] = dict(sp500_return_pct=round((c.iloc[-1] / c.iloc[0] - 1) * 100, 1),
                            sp500_monthly_pct=round(((c.iloc[-1] / c.iloc[0]) ** (1 / (yrs * 12)) - 1) * 100, 3))
    RESULTS_JSON.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    RESULTS_MD.write_text(render_md(res), encoding="utf-8")
    print(render_md(res))
    return res


def gate_word(g: dict, intraday: bool) -> str:
    if intraday:
        return "nicht prüfbar (60 Tage)"
    return "**bestanden**" if g.get("passed") else "nicht bestanden"


def render_md(res: dict) -> str:
    L = [f"# Backtest Papier-Taktiken ({res['created']})", "",
         f"Zeitraum Tages-Taktiken {res['start']} bis {res['end']}, Hold-out ab {res['holdout_start']}. "
         f"Universum {res['universe']} US-Titel aus `watchlist.json`. Kosten: {res['costs']}. Start 1.000 €, "
         f"0,75 % Risiko, höchstens 1 Position, höchstens 40 % des Kontos je Position.",
         f"**{res['bias']}.**", "",
         "| Taktik | Zeitraum | Trades | Treffer | PF | Ø R | Rendite | Ø Monat | Max-DD | WF-Jahre positiv | Hold-out (PF / Ø R) | Gates |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, v in res["tactics"].items():
        s, g = v["summary"], v["gates"]
        intr = v["kind"] == "intraday"
        L.append(f"| {v['title']} | {v['period']} | {s['trades']} | {fmt(s.get('winrate_pct'), 0, ' %')} | "
                 f"{fmt(s.get('pf'))} | {fmt(s.get('avg_r'))} | {fmt(s.get('return_pct'), 1, ' %')} | "
                 f"{fmt(s.get('monthly_pct'), 2, ' %')} | {fmt(s.get('max_dd_pct'), 1, ' %')} | "
                 f"{'–' if intr else fmt((g.get('wf_share') or 0) * 100, 0, ' %')} | "
                 f"{'–' if intr else fmt(g.get('holdout_pf')) + ' / ' + fmt(g.get('holdout_avg_r'))} | {gate_word(g, intr)} |")
    b = res.get("benchmark", {})
    L += ["", f"Vergleich S&P 500 Buy & Hold im selben Zeitraum: {fmt(b.get('sp500_return_pct'), 1, ' %')} "
              f"(Ø {fmt(b.get('sp500_monthly_pct'), 2, ' %')} pro Monat, ohne Dividenden).",
          "Gates: PF ≥ 1,3, ≥ 100 Trades, DD ≤ 25 %, ≥ 60 % der Jahre positiv, Hold-out positiv mit ≥ 50 % des Ø R "
          "davor. Nachbar-Parameter nicht geprüft. Ziel der Organisation: 3 % pro Monat."]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
