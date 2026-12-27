"""Backtest der Tagesziel-Taktiken auf Yahoo-5-Minuten-Kerzen (hoechstens 60 Tage).

  python -m sim.tagesziel backtest           neu laden (Yahoo) und rechnen
  python -m sim.tagesziel backtest --cache   die zuletzt geladenen Kerzen nehmen (data/tagesziel/bt_5m.pkl)

Je Taktik drei Laeufe, damit man sieht, woher das Ergebnis kommt:
  1) mit Tagesziel (so laeuft der Papierhandel)
  2) ohne Tagesziel: feste 0,75 % Risiko, keine Phasen, keine Tagesgrenze
  3) mit Tagesziel, aber OHNE Kosten (nur zum Vergleich: was die Kosten auffressen)
Ergebnis: sim/tagesziel/backtest_ergebnis.md und .json
"""
from __future__ import annotations

import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from sim import marketdata as md
from sim.engine import START_CAPITAL
from sim.metrics import fmt, pf
from sim.tagesziel.kern import OHNE_KOSTEN, OHNE_TAGESZIEL, Konto, Kosten, Regeln, run_backtest, ZIEL_PCT
from sim.tagesziel.taktiken import TAKTIKEN

HERE = Path(__file__).resolve().parent
CACHE = md.ROOT / "data" / "tagesziel" / "bt_5m.pkl"

VARIANTEN = [("mit Tagesziel", Regeln(), None), ("ohne Tagesziel (0,75 % fest)", OHNE_TAGESZIEL, None),
             ("mit Tagesziel, ohne Kosten", Regeln(), OHNE_KOSTEN)]


def lade(cache: bool) -> dict[str, pd.DataFrame]:
    if cache and CACHE.exists():
        return pickle.loads(CACHE.read_bytes())
    data = md.download(md.us_universe(), "5m", period="60d", min_interval=0)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_bytes(pickle.dumps(data))
    return data


def kennzahlen(acc: Konto, tage: list[dict]) -> dict:
    t = pd.DataFrame(acc.trades)
    d = pd.DataFrame(tage)
    eq = np.array([START_CAPITAL] + list(d["ende_eur"]))
    dd = float((eq / np.maximum.accumulate(eq) - 1).min() * 100)
    woche = d.assign(w=pd.to_datetime(d["tag"]).dt.to_period("W")).groupby("w")["tag_pct"].apply(
        lambda x: (np.prod(1 + x / 100) - 1) * 100)
    out = dict(tage=len(d), ziel_beruehrt=int(d["ziel_erreicht"].sum()),
               tage_ueber_ziel=int((d["tag_pct"] >= ZIEL_PCT - 1e-9).sum()),
               tage_plus=int((d["tag_pct"] > 1e-9).sum()), tage_minus=int((d["tag_pct"] < -1e-9).sum()),
               tage_null=int((d["tag_pct"].abs() <= 1e-9).sum()),
               avg_tag_pct=round(float(d["tag_pct"].mean()), 4), median_tag_pct=round(float(d["tag_pct"].median()), 4),
               bester_tag_pct=round(float(d["tag_pct"].max()), 3), schlechtester_tag_pct=round(float(d["tag_pct"].min()), 3),
               avg_woche_pct=round(float(woche.mean()), 3), wochen_plus=int((woche > 0).sum()), wochen=int(len(woche)),
               ende_eur=round(float(eq[-1]), 2), rendite_pct=round((eq[-1] / START_CAPITAL - 1) * 100, 2),
               max_dd_pct=round(dd, 2), trades=int(len(t)))
    if not t.empty:
        out.update(trades_long=int((t.richtung == "long").sum()), trades_short=int((t.richtung == "short").sum()),
                   trefferquote_pct=round(float((t.pnl_eur > 0).mean() * 100), 1), pf=round(pf(t.pnl_eur), 2),
                   avg_r=round(float(t.r.mean()), 3), gv_eur=round(float(t.pnl_eur.sum()), 2),
                   brutto_eur=round(float(t.brutto_eur.sum()), 2), kosten_eur=round(float(t.kosten_eur.sum()), 2),
                   kosten_je_trade_eur=round(float(t.kosten_eur.mean()), 2),
                   gv_long_eur=round(float(t[t.richtung == "long"].pnl_eur.sum()), 2),
                   gv_short_eur=round(float(t[t.richtung == "short"].pnl_eur.sum()), 2),
                   trades_sicher=int((t.phase == "sicher").sum()),
                   gv_sicher_eur=round(float(t[t.phase == "sicher"].pnl_eur.sum()), 2),
                   gruende={k: int(v) for k, v in t.why.value_counts().items()})
    out["tagesende_gruende"] = {k: int(v) for k, v in d["grund"].value_counts().items()}
    return out


def rechne(data: dict[str, pd.DataFrame]) -> dict:
    tage_alle = [str(x) for x in sorted({dd for g in data.values() for dd in g.index.date})]
    res = dict(erstellt=pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d %H:%M UTC"), titel=len(data),
               daten_von=tage_alle[0], daten_bis=tage_alle[-1], taktiken={})
    for T in TAKTIKEN:
        r = {}
        for name, regeln, kosten in VARIANTEN:
            acc, tage = run_backtest(T(), data, Konto(START_CAPITAL, kosten or Kosten()), regeln)
            k = kennzahlen(acc, tage)
            k["von"], k["bis"] = tage[0]["tag"], tage[-1]["tag"]
            if name == "mit Tagesziel":
                k["tagesliste"] = tage
                k["trades_liste"] = acc.trades
            r[name] = k
        res["taktiken"][T.key] = dict(titel=T.title, varianten=r)
    return res


def render_md(res: dict) -> str:
    L = [f"# Backtest Tagesziel-Taktiken ({res['erstellt']})", "",
         f"{res['titel']} US-Titel aus watchlist.json, Yahoo-5-Minuten-Kerzen {res['daten_von']} bis {res['daten_bis']}. "
         "Die ersten 10 Tage dienen nur als Volumen-Historie. Start 1.000 €, Kosten 0,15 % FX + 0,10 % Slippage je "
         "Richtung, short zusätzlich 0,05 % je Richtung.", ""]
    rows = [("Handelstage", "tage", 0), ("Ziel +0,1 % im Tagesverlauf erreicht", "ziel_beruehrt", 0),
            ("Tage mit Schluss ≥ +0,1 %", "tage_ueber_ziel", 0), ("Tage im Plus", "tage_plus", 0),
            ("Tage im Minus", "tage_minus", 0), ("Tage ohne Trade", "tage_null", 0),
            ("Ø Tagesergebnis %", "avg_tag_pct", 3), ("Median Tag %", "median_tag_pct", 3),
            ("Bester / schlechtester Tag %", None, 2), ("Ø Woche %", "avg_woche_pct", 2),
            ("Wochen im Plus", None, 0), ("Ergebnis gesamt %", "rendite_pct", 2), ("Max-Drawdown %", "max_dd_pct", 2),
            ("Trades (long / short)", None, 0), ("Trefferquote %", "trefferquote_pct", 1), ("Profit-Faktor", "pf", 2),
            ("G/V nach Kosten €", "gv_eur", 2), ("G/V vor Kosten €", "brutto_eur", 2), ("Kosten €", "kosten_eur", 2),
            ("Kosten je Trade €", "kosten_je_trade_eur", 2), ("G/V long / short €", None, 2),
            ("Trades im sicheren Modus (G/V €)", None, 2)]
    for key, tk in res["taktiken"].items():
        V = tk["varianten"]
        names = list(V)
        L += [f"## {tk['titel']}", "", "| Kennzahl | " + " | ".join(names) + " |", "|---" * (len(names) + 1) + "|"]
        for label, k, nd in rows:
            cells = []
            for n in names:
                v = V[n]
                if label.startswith("Bester"):
                    c = f"{fmt(v['bester_tag_pct'])} / {fmt(v['schlechtester_tag_pct'])}"
                elif label.startswith("Wochen"):
                    c = f"{v['wochen_plus']} von {v['wochen']}"
                elif label.startswith("Trades (long"):
                    c = f"{v['trades']} ({v.get('trades_long', 0)} / {v.get('trades_short', 0)})"
                elif label.startswith("G/V long"):
                    c = f"{fmt(v.get('gv_long_eur'))} / {fmt(v.get('gv_short_eur'))}"
                elif label.startswith("Trades im sicheren"):
                    c = f"{v.get('trades_sicher', 0)} ({fmt(v.get('gv_sicher_eur'))})"
                else:
                    x = v.get(k)
                    c = fmt(float(x), nd) if isinstance(x, float) else fmt(x, nd)
                cells.append(c)
            L.append(f"| {label} | " + " | ".join(cells) + " |")
        m = V["mit Tagesziel"]
        L += ["", "Ausstiegsgründe (mit Tagesziel): " + ", ".join(f"{k} {v}" for k, v in m.get("gruende", {}).items()),
              "Wie der Tag endete: " + ", ".join(f"{k} {v}" for k, v in m["tagesende_gruende"].items()), ""]
    return "\n".join(L) + "\n"


def main(argv: list[str]) -> None:
    data = lade("--cache" in argv)
    res = rechne(data)
    (HERE / "backtest_ergebnis.json").write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str),
                                                 encoding="utf-8")
    txt = render_md(res)
    (HERE / "backtest_ergebnis.md").write_text(txt, encoding="utf-8")
    print(txt)
