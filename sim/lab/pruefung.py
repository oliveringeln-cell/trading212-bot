"""Pruefrahmen: rechnet Taktiken auf echten Daten und auf Zufallsdaten, prueft die Gates, schreibt den Bericht.

Echte Daten:
  - Tages-Taktiken: Tageskerzen ab --start (Standard 2017-01-01). Kurse ueber das Ausfuehrungsmodell; wo es
    1-Minuten-Kerzen gibt (letzte Monate), mit echtem Kursverlauf, sonst Rueckfall auf die Tageskerze.
    Zum Vergleich derselbe Lauf mit der alten pauschalen Slippage (0,10 % je Richtung).
  - Intraday (ORB): 5-Minuten-Kerzen (aus 1-Min.-Kerzen gebaut, wenn die weiter zurueckreichen), Ausfuehrung
    auf den 1-Minuten-Kerzen.
  - Gates aus gemeinsam/wissen/strategie.md: PF >= 1,3, >= 100 Trades, DD <= 25 %, >= 60 % der Walk-Forward-
    Fenster positiv (Kalenderjahre; bei weniger als 3 Jahren Quartale), Hold-out (letzte 12 Monate, bei kurzen
    Daten letztes Viertel) positiv mit >= 50 % des mittleren R davor. Nachbar-Parameter: nicht geprueft.
Zufallsdaten: mehrere Laeufe mit fortlaufendem Seed. Bericht zeigt die Verteilung (Median, 5 %, 95 %) und den
  Anteil positiver Laeufe. Keine Gates: Das prueft Robustheit, nicht Gewinn.
"""
from __future__ import annotations

import csv
import json
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from sim import marketdata as md
from sim.engine import Account, DailyEngine, START_CAPITAL
from sim.lab import daten as dl
from sim.lab import zufall
from sim.lab.ausfuehrung import Ausfuehrung, lade_parameter
from sim.metrics import GATE_DD, GATE_PF, GATE_TRADES, GATE_WF_SHARE, fmt, pf, summarize

BERICHTE = dl.ROOT / "data" / "lab" / "berichte"


# ---------------------------------------------------------------------------
# Laeufe
def lauf_tag(T, data, idx, start: str, exe: Ausfuehrung | None) -> Account:
    tac = T()
    ind = tac.prepare(data, idx)
    acc = Account(executor=exe)
    eng = DailyEngine(tac, acc)
    for d in sorted(set().union(*[set(x.index) for x in ind.values()])):
        if d >= pd.Timestamp(start):
            eng.process_day(d, ind)
    return acc


def lauf_intraday(T, daten5m, exe: Ausfuehrung | None) -> Account:
    return T.run(daten5m, Account(executor=exe))


# ---------------------------------------------------------------------------
# Gates
def gates(trades: list[dict], summ: dict, holdout_start: pd.Timestamp, fenster: str) -> dict:
    t = pd.DataFrame(trades)
    g = dict(pf_ok=bool(summ.get("pf") is not None and summ["pf"] >= GATE_PF),
             trades_ok=bool(summ["trades"] >= GATE_TRADES), dd_ok=bool(-summ["max_dd_pct"] <= GATE_DD),
             fenster=fenster)
    if t.empty:
        g.update(wf_anteil=None, wf_ok=False, holdout_ok=False, bestanden=False)
        return g
    t["ende"] = pd.to_datetime(t.exit_time.astype(str).str[:10])
    key = t.ende.dt.year if fenster == "Jahre" else t.ende.dt.to_period("Q").astype(str)
    w = t.groupby(key).pnl_eur.sum()
    g["wf_fenster"] = {str(k): round(float(v), 2) for k, v in w.items()}
    g["wf_anteil"] = round(float((w > 0).mean()), 2)
    g["wf_ok"] = bool(g["wf_anteil"] >= GATE_WF_SHARE and len(w) >= 3)
    ho, vor = t[t.ende >= holdout_start], t[t.ende < holdout_start]
    g.update(holdout_ab=str(holdout_start.date()), holdout_trades=int(len(ho)),
             holdout_pf=round(pf(ho.pnl_eur), 2) if len(ho) else None,
             holdout_r=round(float(ho.r.mean()), 3) if len(ho) else None,
             vorher_r=round(float(vor.r.mean()), 3) if len(vor) else None)
    g["holdout_ok"] = bool(len(ho) and ho.pnl_eur.sum() > 0 and g["vorher_r"] and g["vorher_r"] > 0
                           and g["holdout_r"] >= 0.5 * g["vorher_r"])
    g["bestanden"] = bool(g["pf_ok"] and g["trades_ok"] and g["dd_ok"] and g["wf_ok"] and g["holdout_ok"])
    return g


def _holdout(von: pd.Timestamp, bis: pd.Timestamp) -> tuple[pd.Timestamp, str]:
    if (bis - von).days >= 3 * 365:
        return bis - pd.DateOffset(months=12), "Jahre"
    return von + (bis - von) * 0.75, "Quartale"


def _kosten(acc: Account) -> dict:
    t = pd.DataFrame(acc.trades)
    if t.empty:
        return dict(fx_eur=0.0, ausfuehrung_eur=0.0)
    return dict(fx_eur=round(float(t.fees_eur.sum()), 2), ausfuehrung_eur=round(float(t.slippage_eur.sum()), 2))


# ---------------------------------------------------------------------------
# Daten
def echte_daten(start: str) -> dict:
    tage = dl.lesen(None, "1d")
    if not tage:
        raise SystemExit("Keine Tageskerzen. Erst: python -m sim.lab daten")
    tage = md.drop_unfinished_daily(tage, md.last_final_day())
    uni = [s for s in md.us_universe() if s in tage]
    idx = tage.get(md.INDEX_SYMBOL)
    m1 = dl.lesen(uni, "1m")
    m5 = dl.lesen(uni, "5m")
    # Signaldaten fuer ORB: 5-Min.-Kerzen, aus 1 Min. gebaut wo vorhanden, aeltere Tage aus den 5-Min.-Daten
    sig5, ausf = {}, {}
    for s in uni:
        a = m1.get(s)
        b = m5.get(s)
        teile5, teileA = [], []
        tage1 = set(a.index.date) if a is not None else set()
        if b is not None:
            alt = b[~pd.Index(b.index.date).isin(tage1)]
            teile5.append(alt); teileA.append(alt)
        if a is not None:
            teile5.append(dl.zu_5min(a)); teileA.append(a)
        if teile5:
            sig5[s] = pd.concat(teile5).sort_index()
            ausf[s] = pd.concat(teileA).sort_index()
    von1 = min((g.index.min() for g in m1.values()), default=None)
    return dict(tage={s: tage[s] for s in uni}, idx=idx, sig5=sig5, ausf=ausf, start=start,
                minuten_ab=str(von1.date()) if von1 is not None else None)


def _vorne(d: dict, label: str) -> dict:
    return {"daten": label, **d}


# ---------------------------------------------------------------------------
def run(taktiken: list, modus: str = "beide", laeufe: int = 10, seed: int = 1, start: str = "2017-01-01",
        params: dict | None = None, tage_zufall: int = 756) -> list[dict]:
    params = params or lade_parameter()
    E = echte_daten(start)
    zeilen: list[dict] = []
    if modus in ("echt", "beide"):
        for T in taktiken:
            t0 = time.time()
            if T.kind == "daily":
                exe = Ausfuehrung(E["ausf"], E["tage"], params)
                acc = lauf_tag(T, E["tage"], E["idx"], start, exe)
                alt = lauf_tag(T, E["tage"], E["idx"], start, None)
            else:
                exe = Ausfuehrung(E["ausf"], None, params)
                acc = lauf_intraday(T, E["sig5"], exe)
                alt = lauf_intraday(T, E["sig5"], None)
            for a, label in ((acc, "echt"), (alt, "echt, pauschale Slippage")):
                s = summarize(a.trades, a.equity, START_CAPITAL)
                if a.equity:
                    von, bis = pd.Timestamp(str(a.equity[0][0])[:10]), pd.Timestamp(str(a.equity[-1][0])[:10])
                    ho, fen = _holdout(von, bis)
                    g = gates(a.trades, s, ho, fen)
                    zeitraum = f"{von.date()} bis {bis.date()}"
                else:
                    g, zeitraum = {}, "–"
                z = dict(taktik=T.key, titel=T.title, art=T.kind, daten=label, zeitraum=zeitraum, **s, **_kosten(a),
                         gates=g)
                if label == "echt":
                    z["ausfuehrung_bp"] = exe.zusammenfassung().reset_index().to_dict("records")
                    if E["minuten_ab"]:
                        rec = [t for t in a.trades if str(t["entry_time"])[:10] >= E["minuten_ab"]]
                        z["mit_minuten"] = dict(ab=E["minuten_ab"], trades=len(rec),
                                                pnl_eur=round(sum(t["pnl_eur"] for t in rec), 2),
                                                ausfuehrung_eur=round(sum(t["slippage_eur"] for t in rec), 2))
                zeilen.append(z)
            print(f"  echt   {T.key:15s} {zeilen[-2]['trades']:4d} Trades, {fmt(zeilen[-2]['return_pct'], 1)} % "
                  f"(pauschal {fmt(zeilen[-1]['return_pct'], 1)} %), {time.time() - t0:.0f} s", flush=True)
    if modus in ("zufall", "beide"):
        for T in taktiken:
            t0 = time.time()
            res = []
            for k in range(laeufe):
                sd = seed + k
                if T.kind == "daily":
                    src = {s: g[g.index >= pd.Timestamp("2015-06-01")] for s, g in E["tage"].items()}
                    zd, zi, info = zufall.tage_bootstrap(src, E["idx"], tage=tage_zufall, seed=sd)
                    exe = Ausfuehrung(None, zd, params)
                    a = lauf_tag(T, zd, zi, str(zi.index[260].date()), exe)   # 1 Jahr Vorlauf fuer Indikatoren
                else:
                    zm, info = zufall.minuten_bootstrap(E["sig5"], tage=63, seed=sd)
                    a = lauf_intraday(T, zm, Ausfuehrung(zm, None, params))
                s = summarize(a.trades, a.equity, START_CAPITAL)
                s["phasen"] = info.get("phasen")
                res.append(s)
            r = pd.DataFrame(res)
            q = lambda c, p: round(float(np.nanpercentile(r[c].astype(float), p)), 2) if r[c].notna().any() else None
            z = dict(taktik=T.key, titel=T.title, art=T.kind, daten=f"zufall ({laeufe} Laeufe, Seed {seed}-{seed + laeufe - 1})",
                     zeitraum=f"{tage_zufall - 260} Tage" if T.kind == "daily" else "63 Tage",
                     trades=int(r.trades.median()), return_pct=q("return_pct", 50), return_p5=q("return_pct", 5),
                     return_p95=q("return_pct", 95), monthly_pct=q("monthly_pct", 50), max_dd_pct=q("max_dd_pct", 50),
                     max_dd_p5=q("max_dd_pct", 5), pf=q("pf", 50) if r.pf.notna().any() else None,
                     winrate_pct=q("winrate_pct", 50) if r.winrate_pct.notna().any() else None,
                     avg_r=q("avg_r", 50) if r.avg_r.notna().any() else None,
                     anteil_positiv=round(float((r.return_pct > 0).mean()), 2), gates={})
            zeilen.append(z)
            print(f"  zufall {T.key:15s} Median {fmt(z['return_pct'], 1)} %, positiv in {z['anteil_positiv'] * 100:.0f} % "
                  f"der Laeufe, {time.time() - t0:.0f} s", flush=True)
    return zeilen


# ---------------------------------------------------------------------------
def gate_text(z: dict) -> str:
    g = z.get("gates") or {}
    if not z["daten"].startswith("echt") or not g:
        return "– (Robustheit)" if z["daten"].startswith("zufall") else "–"
    if z["art"] == "intraday":
        return "nicht prüfbar (zu kurz)" if not g.get("bestanden") else "bestanden"
    if g.get("bestanden"):
        return "**bestanden**"
    fehlt = [n for k, n in (("pf_ok", "PF"), ("trades_ok", "Trades"), ("dd_ok", "DD"), ("wf_ok", "Walk-Forward"),
                            ("holdout_ok", "Hold-out")) if not g.get(k)]
    return "nein: " + ", ".join(fehlt)


def bericht(zeilen: list[dict], params: dict, meta: dict) -> tuple[Path, Path]:
    BERICHTE.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    pcsv, pmd = BERICHTE / f"vergleich-{stamp}.csv", BERICHTE / f"vergleich-{stamp}.md"
    felder = ["taktik", "daten", "zeitraum", "trades", "winrate_pct", "pf", "avg_r", "return_pct", "return_p5",
              "return_p95", "monthly_pct", "max_dd_pct", "anteil_positiv", "fx_eur", "ausfuehrung_eur", "gates_text"]
    with pcsv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=felder, extrasaction="ignore", delimiter=";")
        w.writeheader()
        for z in zeilen:
            w.writerow({**z, "gates_text": gate_text(z)})
    L = [f"# Taktik-Labor: Vergleich ({datetime.now():%Y-%m-%d %H:%M})", "",
         f"Daten: Tageskerzen {meta.get('tage')}, Minutenkerzen {meta.get('minuten')}. Start je Taktik 1.000 €, "
         "0,75 % Risiko, 1 Position, höchstens 40 % des Kontos je Position, FX 0,15 % je Richtung.",
         "Ausführungsmodell: " + ", ".join(f"{k} = {v}" for k, v in params.items()) + " (Begründung: `sim/lab/ausfuehrung.json`).",
         "**Survivorship-Bias:** heutige Titel, echte Werte sind eine Obergrenze. "
         "**Zufallsdaten prüfen die Robustheit, nicht den Gewinn.**", "",
         "## Echte Daten", "",
         "| Taktik | Daten | Zeitraum | Trades | Treffer | PF | Ø R | Rendite | Ø Monat | Max-DD | FX € | Ausführung € | Gates |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for z in [z for z in zeilen if z["daten"].startswith("echt")]:
        L.append(f"| {z['titel']} | {z['daten']} | {z['zeitraum']} | {z['trades']} | {fmt(z.get('winrate_pct'), 0, ' %')} | "
                 f"{fmt(z.get('pf'))} | {fmt(z.get('avg_r'))} | {fmt(z.get('return_pct'), 1, ' %')} | "
                 f"{fmt(z.get('monthly_pct'), 2, ' %')} | {fmt(z.get('max_dd_pct'), 1, ' %')} | {fmt(z.get('fx_eur'))} | "
                 f"{fmt(z.get('ausfuehrung_eur'))} | {gate_text(z)} |")
    mm = [z for z in zeilen if z.get("mit_minuten")]
    if mm:
        L += ["", f"Trades mit Minutendaten (Einstieg ab {mm[0]['mit_minuten']['ab']}): "
              + "; ".join(f"{z['taktik']} {z['mit_minuten']['trades']} Trades, G/V {fmt(z['mit_minuten']['pnl_eur'])} €, "
                          f"Ausführung {fmt(z['mit_minuten']['ausfuehrung_eur'])} €" for z in mm)]
    ab = [z for z in zeilen if z.get("ausfuehrung_bp")]
    if ab:
        L += ["", "Ausführungskosten je Auftragsart (Basispunkte gegenüber dem Referenzkurs, positiv = schlechter):", ""]
        for z in ab:
            L.append(f"- {z['taktik']}: " + ", ".join(f"{r['seite']} {r['art']} {fmt(r['mean'], 1)} bp ({r['count']}x)"
                                                       for r in z["ausfuehrung_bp"]))
    zf = [z for z in zeilen if z["daten"].startswith("zufall")]
    if zf:
        L += ["", "## Zufallsdaten (Robustheit, kein Gewinnbeleg)", "",
              "Block-Bootstrap echter Tage mit zufälligen Phasen (steigend, fallend, seitwärts) und Kurssprüngen.", "",
              "| Taktik | Daten | Länge | Trades (Median) | Rendite Median | 5 % … 95 % | Max-DD Median | schlechtester DD (5 %) | PF Median | Läufe positiv |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for z in zf:
            L.append(f"| {z['titel']} | {z['daten']} | {z['zeitraum']} | {z['trades']} | {fmt(z.get('return_pct'), 1, ' %')} | "
                     f"{fmt(z.get('return_p5'), 1, ' %')} … {fmt(z.get('return_p95'), 1, ' %')} | {fmt(z.get('max_dd_pct'), 1, ' %')} | "
                     f"{fmt(z.get('max_dd_p5'), 1, ' %')} | {fmt(z.get('pf'))} | {fmt((z.get('anteil_positiv') or 0) * 100, 0, ' %')} |")
    L += ["", "Gates: PF ≥ 1,3, ≥ 100 Trades, DD ≤ 25 %, ≥ 60 % der Walk-Forward-Fenster positiv, Hold-out positiv mit "
          "≥ 50 % des Ø R davor. Nachbar-Parameter nicht geprüft."]
    txt = "\n".join(L) + "\n"
    pmd.write_text(txt, encoding="utf-8")
    (BERICHTE / "vergleich-neu.md").write_text(txt, encoding="utf-8")
    (BERICHTE / f"vergleich-{stamp}.json").write_text(json.dumps(zeilen, indent=1, ensure_ascii=False, default=str),
                                                     encoding="utf-8")
    return pcsv, pmd
