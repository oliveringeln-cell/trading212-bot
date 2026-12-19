"""Abschalter gegen Alpha-Zerfall (Gameplan 2026-12-18, Aufgabe 6). Regel vorab fest, nicht abgestimmt:

  Die Taktik laeuft immer als Schattenbuch weiter (alle Trades, wie der Backtest). Das echte Buch uebernimmt
  einen Schattentrade nur, wenn die Summe der R der letzten 40 Schattentrades, die VOR seinem Einstieg geschlossen
  wurden, >= 0 ist. Weniger als 40 geschlossene Schattentrades -> erlaubt.
  Kontoverlauf als Naeherung mit Zinseszins: jeder uebernommene Trade aendert das Konto um r x 0,75 %.

Rechnung: Swing-Pullback im Labor (echte Tageskerzen ab 2017, pauschale Kosten wie heute ~0,5 % je Rundreise).
Vergleich je Jahr: mit und ohne Abschalter. Kein Eingriff in den Live-Bot, nur Rechnen.
"""
from __future__ import annotations

import pandas as pd

FENSTER = 40
RISIKO = 0.0075


def anwenden(trades: list[dict], fenster: int = FENSTER) -> list[bool]:
    """Je Schattentrade: True = das echte Buch nimmt ihn."""
    t = [(str(x["entry_time"])[:10], str(x["exit_time"])[:10], float(x["r"])) for x in trades]
    out = []
    for ein, _, _ in t:
        zu = sorted((aus, r) for e, aus, r in t if aus < ein)
        letzte = [r for _, r in zu[-fenster:]]
        out.append(len(letzte) < fenster or sum(letzte) >= 0)
    return out


def vergleich(trades: list[dict], fenster: int = FENSTER) -> dict:
    an = anwenden(trades, fenster)
    df = pd.DataFrame(trades).assign(an=an)
    df["jahr"] = pd.to_datetime(df.exit_time.astype(str).str[:10]).dt.year
    jahre = []
    for y, g in df.groupby("jahr"):
        ohne = (1 + g.r * RISIKO).prod() - 1
        mit = (1 + g.r[g.an] * RISIKO).prod() - 1
        jahre.append(dict(jahr=int(y), trades=len(g), genommen=int(g.an.sum()), sum_r_ohne=round(float(g.r.sum()), 2),
                          sum_r_mit=round(float(g.r[g.an].sum()), 2), ohne_pct=round(float(ohne) * 100, 2),
                          mit_pct=round(float(mit) * 100, 2)))

    def kurve(rs):
        eq = (1 + pd.Series(rs, dtype=float) * RISIKO).cumprod()
        dd = float((eq / eq.cummax().clip(lower=1.0) - 1).min()) if len(eq) else 0.0
        return round((float(eq.iloc[-1]) - 1) * 100 if len(eq) else 0.0, 2), round(dd * 100, 2)

    o_ret, o_dd = kurve(df.r)
    m_ret, m_dd = kurve(df.r[df.an])
    pausiert = df[~df.an]
    return dict(fenster=fenster, trades=len(df), genommen=int(df.an.sum()), jahre=jahre,
                ohne=dict(rendite_pct=o_ret, max_dd_pct=o_dd, sum_r=round(float(df.r.sum()), 2)),
                mit=dict(rendite_pct=m_ret, max_dd_pct=m_dd, sum_r=round(float(df.r[df.an].sum()), 2)),
                pausiert=dict(trades=len(pausiert), sum_r=round(float(pausiert.r.sum()), 2),
                              von=str(pausiert.entry_time.min())[:10] if len(pausiert) else None,
                              bis=str(pausiert.entry_time.max())[:10] if len(pausiert) else None))


def run(start: str = "2017-01-01") -> dict:
    from sim.lab import pruefung
    from sim.lab.taktiken import TAKTIKEN
    E = pruefung.echte_daten(start)
    acc = pruefung.lauf_tag(TAKTIKEN["swing_pullback"], E["tage"], E["idx"], start, None)
    return vergleich(acc.trades)
