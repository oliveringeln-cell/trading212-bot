"""Kostenschwelle je Taktik: Bei welchen Kosten je Rundreise kippt eine Taktik?

Rechnung: echte Tageskerzen ab --start (wie `python -m sim.lab run`), pauschale Kosten statt Ausfuehrungsmodell.
Eine Rundreise kostet c (z. B. 0,5 %): je Richtung c/2 als Slippage, keine extra Waehrungsgebuehr (fx = 0).
Damit ist c alles zusammen: Spread, Slippage, FX. Zum Vergleich: Trading 212 mit USD-Aktien und EUR-Konto
heute ~0,5 % (FX 0,15 % + Slippage 0,10 % je Richtung).

Je Taktik und Kostenstufe: Trades, PF, Rendite, Ø Monat, Max-DD, Calmar (Jahresrendite / Max-DD), Gates.
Schwellen: kleinste Kosten, bei denen PF unter 1,0 bzw. 1,3 faellt (Bisektion, 0,01 % genau).
Kein Broker, keine Orders, nur Rechnen.
"""
from __future__ import annotations

import json
import time
from datetime import datetime

import pandas as pd

from sim.engine import Account, DailyEngine, START_CAPITAL
from sim.lab import pruefung
from sim.metrics import fmt, summarize

STUFEN = (0.0, 0.05, 0.1, 0.25, 0.5, 1.0)   # % je Rundreise


def konto(c_pct: float) -> Account:
    """Konto mit c_pct % Kosten je Rundreise (je Richtung die Haelfte, ohne extra FX)."""
    return Account(slippage=c_pct / 100 / 2, fx=0.0)


class Laeufer:
    """Haelt Daten und vorbereitete Indikatoren, damit viele Kostenstufen schnell laufen."""

    def __init__(self, T, E: dict, start: str):
        self.T, self.E, self.start = T, E, pd.Timestamp(start)
        if T.kind == "daily":
            self.tac = T()
            self.ind = self.tac.prepare(E["tage"], E["idx"])
            self.tage = sorted(set().union(*[set(x.index) for x in self.ind.values()]))

    def __call__(self, c_pct: float) -> Account:
        acc = konto(c_pct)
        if self.T.kind != "daily":
            return self.T.run(self.E["sig5"], acc)
        eng = DailyEngine(self.tac, acc)
        for d in self.tage:
            if d >= self.start:
                eng.process_day(d, self.ind)
        return acc


def kennzahlen(acc: Account) -> dict:
    s = summarize(acc.trades, acc.equity, START_CAPITAL)
    s["calmar"] = None
    if acc.equity and s.get("months"):
        jahr = ((1 + s["return_pct"] / 100) ** (12 / s["months"]) - 1) * 100 if s["return_pct"] > -100 else -100.0
        s["jahr_pct"] = round(jahr, 2)
        s["calmar"] = round(jahr / -s["max_dd_pct"], 2) if s["max_dd_pct"] < 0 else None
        von, bis = pd.Timestamp(str(acc.equity[0][0])[:10]), pd.Timestamp(str(acc.equity[-1][0])[:10])
        ho, fen = pruefung._holdout(von, bis)
        s["gates"] = pruefung.gates(acc.trades, s, ho, fen)
    return s


def schwelle(lauf, ziel_pf: float, hoch: float = 3.0, genau: float = 0.01) -> float | None:
    """Kleinste Kosten (% je Rundreise), bei denen PF < ziel_pf. None = schon bei 0 darunter,
    inf = auch bei `hoch` noch darueber."""
    p0 = summarize(lauf(0.0).trades, [], START_CAPITAL).get("pf")
    if p0 is None or p0 < ziel_pf:
        return None
    if (summarize(lauf(hoch).trades, [], START_CAPITAL).get("pf") or 0) >= ziel_pf:
        return float("inf")
    lo, hi = 0.0, hoch
    while hi - lo > genau:
        mid = (lo + hi) / 2
        p = summarize(lauf(mid).trades, [], START_CAPITAL).get("pf") or 0
        lo, hi = (mid, hi) if p >= ziel_pf else (lo, mid)
    return round(hi, 2)


def run(taktiken: list, start: str = "2017-01-01", stufen=STUFEN) -> list[dict]:
    E = pruefung.echte_daten(start)
    out = []
    for T in taktiken:
        t0 = time.time()
        lauf = Laeufer(T, E, start)
        zeilen = []
        for c in stufen:
            s = kennzahlen(lauf(c))
            zeilen.append(dict(kosten_pct=c, **s))
        z = dict(taktik=T.key, titel=T.title, art=T.kind, stufen=zeilen,
                 schwelle_pf10=schwelle(lauf, 1.0), schwelle_pf13=schwelle(lauf, 1.3))
        out.append(z)
        print(f"  {T.key:15s} PF bei 0 / 0,5 %: {fmt(zeilen[0].get('pf'))} / "
              f"{fmt(next(x for x in zeilen if x['kosten_pct'] == 0.5).get('pf')) if 0.5 in stufen else '-'}; "
              f"Schwelle PF 1,0: {z['schwelle_pf10']} %, PF 1,3: {z['schwelle_pf13']} %, {time.time() - t0:.0f} s",
              flush=True)
    return out


def _sw(x) -> str:
    if x is None:
        return "schon bei 0 darunter"
    if x == float("inf"):
        return "> 3 %"
    return f"{fmt(x, 2)} %"


def bericht(res: list[dict], start: str) -> tuple:
    pruefung.BERICHTE.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    pj = pruefung.BERICHTE / f"kosten-{stamp}.json"
    pj.write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    L = [f"# Kostenschwelle je Taktik (ab {start}, pauschale Kosten je Rundreise, fx = 0)", "",
         "| Taktik | Kosten je Rundreise | Trades | PF | Rendite | Ø Monat | Max-DD | Calmar | Gates |",
         "|---|---|---|---|---|---|---|---|---|"]
    for z in res:
        for s in z["stufen"]:
            g = s.get("gates") or {}
            L.append(f"| {z['titel']} | {fmt(s['kosten_pct'], 2)} % | {s['trades']} | {fmt(s.get('pf'))} | "
                     f"{fmt(s['return_pct'], 1)} % | {fmt(s.get('monthly_pct'), 2)} % | {fmt(s['max_dd_pct'], 1)} % | "
                     f"{fmt(s.get('calmar'))} | {pruefung.gate_text({'gates': g, 'daten': 'echt', 'art': z['art']}) if g else '–'} |")
    L += ["", "| Taktik | PF faellt unter 1,0 ab | PF faellt unter 1,3 ab |", "|---|---|---|"]
    for z in res:
        L.append(f"| {z['titel']} | {_sw(z['schwelle_pf10'])} | {_sw(z['schwelle_pf13'])} |")
    pm = pj.with_suffix(".md")
    pm.write_text("\n".join(L) + "\n", encoding="utf-8")
    return pj, pm
