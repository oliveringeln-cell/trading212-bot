"""Letztes Jahr: alle Kandidaten auf den letzten 12 Monaten, jeder mit frischem Konto, Monat fuer Monat.

  python -m sim.lab jahr [--neu]

Zeitraum: letzter fertiger Handelstag minus 12 Monate bis letzter fertiger Handelstag.
- Papier-Taktiken (sim/tactics.py, gleiche Engine und Kosten wie sim.backtest: FX 0,15 % + Slippage 0,10 % je
  Richtung, 0,75 % Risiko, 1 Position, Start 1.000 EUR). Indikatoren aus der Vorgeschichte, Handel erst ab Start.
- Index-Varianten (sim/lab/index_hypothesen.py, Regeln dort, unveraendert) mit 0,1 % und 0,5 % je Rundreise.
- Nicht dabei: ORB und Tagesziel (Yahoo liefert nur rund 60 Tage 5-Minuten-Kerzen, kein Jahr).
Die Regeln aller Kandidaten standen vorher fest; dieses Jahr ist fuer die Index-Hypothesen Teil von „ungesehen“,
fuer die Papier-Taktiken der Hold-out. Keine Gates (ein Jahr reicht dafuer nicht), nur Kennzahlen.
Kein Broker, keine Orders, nur Rechnen.
"""
from __future__ import annotations

import json
from datetime import datetime

import numpy as np
import pandas as pd

from sim import marketdata as md
from sim.backtest import _cached, run_daily
from sim.engine import START_CAPITAL
from sim.lab import daten as dl
from sim.lab import index_hypothesen as ih
from sim.metrics import fmt, summarize
from sim.tactics import DAILY_TACTICS


def monate(eq: pd.Series, start_wert: float) -> dict[str, float]:
    """Monatsrendite in % aus einer Kontokurve (Tageswerte)."""
    me = eq.groupby(eq.index.to_period("M")).last()
    vor = me.shift(1)
    vor.iloc[0] = start_wert
    return {str(k): round(float(v) * 100, 2) for k, v in (me / vor - 1).items()}


def _zeile(name: str, gruppe: str, kosten: str, eq: pd.Series, start_wert: float, trades: int,
           pf_wert, treffer) -> dict:
    end = float(eq.iloc[-1] / start_wert)
    dd = float((eq / eq.cummax().clip(lower=start_wert) - 1).min())
    m = monate(eq, start_wert)
    return dict(name=name, gruppe=gruppe, kosten=kosten, rendite_pct=round((end - 1) * 100, 2),
                monat_pct=round((end ** (1 / 12) - 1) * 100, 3) if end > 0 else -100.0,
                max_dd_pct=round(dd * 100, 2), trades=trades, pf=pf_wert, treffer_pct=treffer,
                monate_plus=sum(v > 0 for v in m.values()), monate_3=sum(v >= 3 for v in m.values()),
                monate=m)


def run(neu: bool = False) -> dict:
    uni = md.us_universe()
    daily = _cached("daily", lambda: md.download(uni + [md.INDEX_SYMBOL], "1d", start="2015-06-01", min_interval=0),
                    neu)
    daily = md.drop_unfinished_daily(daily, md.last_final_day())
    idx = daily.pop(md.INDEX_SYMBOL)
    ende = max(g.index.max() for g in daily.values())
    von = ende - pd.DateOffset(months=12) + pd.Timedelta(days=1)
    res = dict(erstellt=datetime.now().strftime("%Y-%m-%d %H:%M"), von=str(von.date()), bis=str(ende.date()),
               universum=len(daily), zeilen=[])
    for T in DAILY_TACTICS:
        tac = T()
        acc = run_daily(tac, daily, idx, str(von.date()))
        s = summarize(acc.trades, acc.equity, START_CAPITAL)
        eq = pd.Series({pd.Timestamp(str(k)[:10]): v for k, v in acc.equity}, dtype=float)
        eq = eq[~eq.index.duplicated(keep="last")].sort_index()
        eq = eq[(eq.index >= von) & (eq.index <= ende)]
        res["zeilen"].append(_zeile(tac.title, "Papier-Taktik (Aktien)", "FX 0,15 % + Slip. 0,10 % je Richtung",
                                    eq, START_CAPITAL, s["trades"], s.get("pf"), s.get("winrate_pct")))
    data = ih.laden(neu)
    v, b = str(von.date()), str(ende.date())
    for s, iname in ih.INDIZES.items():
        d = data[s]
        for c in ih.KOSTEN:
            var = [("H1 Drittel", lambda: ih.h1(d, v, b, c), None),
                   ("H1b SMA200-Band", lambda: ih.band_brutto(d, v, b), "tr"),
                   ("H2 Dip (b) Eröffnung", lambda: ih.h2_brutto(d, v, b, "eroeffnung"), "tr"),
                   ("H2 Dip (a) Schluss", lambda: ih.h2_brutto(d, v, b, "schluss"), "tr")]
            if s == "^GSPC":
                var.append(("H3 Turn-of-the-Month", lambda: ih.tom_brutto(d, v, b), "tr"))
            var.append(("Index halten", lambda: None, "halten"))
            for vname, f, art in var:
                x = d[(d.index >= v) & (d.index <= b)]
                if art == "tr":
                    trades, x = f()
                    eq = _kurve(x, trades, c)
                    netto = [ih._netto(t["brutto"], c) for t in trades]
                elif art == "halten":
                    h = c / 100 / 2
                    eq = x["close"] / x["open"].iloc[0] / (1 + h) * (1 - h)
                    netto = []
                else:
                    eq, netto = _h1_kurve(d, v, b, c)
                pf_w = round(ih.pf(netto), 2) if netto else None
                tq = round(float(np.mean([t > 0 for t in netto])) * 100, 1) if netto else None
                res["zeilen"].append(_zeile(f"{vname} {iname}", "Index", f"{fmt(c, 1)} % je Rundreise", eq, 1.0,
                                            len(netto), pf_w, tq))
    return res


def _kurve(x: pd.DataFrame, trades: list[dict], c: float) -> pd.Series:
    """Kontokurve wie ih.aus_trades (100 % investiert, Bewertung zum Schluss)."""
    cl = x["close"]
    eq = pd.Series(np.nan, index=x.index)
    wert, h, letzt = 1.0, c / 100 / 2, x.index[0]
    for t in trades:
        ein, aus = pd.Timestamp(t["ein"]), pd.Timestamp(t["aus"])
        eq[(eq.index >= letzt) & (eq.index < ein)] = wert
        stk = wert / (1 + h) / t["ein_px"]
        lauf = (eq.index >= ein) & (eq.index < aus)
        eq[lauf] = stk * cl[lauf] * (1 - h)
        wert = stk * t["aus_px"] * (1 - h)
        eq[eq.index == aus] = wert
        letzt = aus
    eq[eq.index > letzt] = wert
    return eq.ffill().fillna(1.0)


def _h1_kurve(d: pd.DataFrame, v: str, b: str, c: float) -> tuple[pd.Series, list[float]]:
    """H1 Drittel wie ih.h1, aber mit Kontokurve und Trade-Liste (offene Drittel am Ende zum Schluss bewertet)."""
    cl_all = d["close"]
    stufen = pd.concat([(cl_all > cl_all.rolling(n).mean()).astype(float) for n in (50, 150, 200)], axis=1)
    x = d[(d.index >= v) & (d.index <= b)]
    st = stufen.shift(1).fillna(0).loc[x.index].values
    h = c / 100 / 2
    cash, units, soll_alt, offen = 1.0, np.zeros(3), np.zeros(3), [None] * 3
    eq, trades = [], []
    o, cl = x["open"].values, x["close"].values
    for j in range(len(x)):
        soll = st[j]
        if (soll != soll_alt).any():
            px = o[j]
            wert = cash + units.sum() * px
            for k in range(3):
                if soll_alt[k] and not soll[k]:
                    cash += units[k] * px * (1 - h)
                    trades.append(ih._netto(px / offen[k] - 1, c))
                    units[k], offen[k] = 0.0, None
            for k in range(3):
                if soll[k] and not soll_alt[k]:
                    betrag = min(wert / 3, cash / (1 + h))
                    units[k] = betrag / px
                    cash -= betrag * (1 + h)
                    offen[k] = px
            soll_alt = soll.copy()
        eq.append(cash + units.sum() * cl[j] * (1 - h))
    for k in range(3):
        if offen[k] is not None:
            trades.append(ih._netto(cl[-1] / offen[k] - 1, c))
    return pd.Series(eq, index=x.index), trades


def bericht(res: dict) -> tuple:
    ordner = dl.ROOT / "data" / "lab" / "berichte"
    ordner.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    pj = ordner / f"jahr-{stamp}.json"
    pj.write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    L = [f"# Letztes Jahr {res['von']} bis {res['bis']} ({res['erstellt']})", "",
         "Jeder Kandidat mit frischem Konto ab Start. Papier-Taktiken: 48 US-Titel (Survivorship-Bias, Obergrenze). "
         "Ziel der Organisation: 3 % pro Monat. Keine Gates (ein Jahr reicht nicht).", "",
         "| Kandidat | Kosten | Rendite 12 Mon. | Ø Monat | Max-DD | Trades | PF | Treffer | Monate im Plus | Monate ≥ 3 % |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for z in res["zeilen"]:
        L.append(f"| {z['name']} | {z['kosten']} | {fmt(z['rendite_pct'], 1)} % | {fmt(z['monat_pct'], 2)} % | "
                 f"{fmt(z['max_dd_pct'], 1)} % | {z['trades']} | {fmt(z['pf'])} | "
                 f"{fmt(z['treffer_pct'], 0) + ' %' if z['treffer_pct'] is not None else '–'} | "
                 f"{z['monate_plus']} von {len(z['monate'])} | {z['monate_3']} |")
    alle_m = sorted({m for z in res["zeilen"] for m in z["monate"]})
    L += ["", "## Monate (Rendite in %)", "",
          "| Kandidat | Kosten | " + " | ".join(alle_m) + " |", "|---|---|" + "---|" * len(alle_m)]
    for z in res["zeilen"]:
        L.append(f"| {z['name']} | {z['kosten']} | " + " | ".join(fmt(z['monate'].get(m), 1) for m in alle_m) + " |")
    pm = ordner / f"jahr-{stamp}.md"
    pm.write_text("\n".join(L) + "\n", encoding="utf-8")
    return pj, pm
