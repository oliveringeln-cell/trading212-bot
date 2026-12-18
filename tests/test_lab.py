"""Tests fuer das Taktik-Labor (sim/lab): Ausfuehrungsmodell, Zufallsdaten, Pruefrahmen, Datenablage.
Synthetische Daten, kein Netzwerk, kein Broker.   Start:  python tests/test_lab.py"""
import sys, math, tempfile, pathlib
from datetime import date
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from sim.engine import Account, DailyEngine, Order, FX_FEE
from sim.marketdata import ET
from sim.lab.ausfuehrung import Ausfuehrung, lade_parameter, PARKINSON
from sim.lab import zufall, daten as dl, pruefung
from sim.lab.taktiken import TAKTIKEN, waehle

assert "app.trading212_client" not in sys.modules
P = lade_parameter()
D = date(2024, 3, 18)   # Montag, normaler Handelstag (Winterzeit-Ende in den USA schon vorbei)


def minuten(d, rows, start="09:30"):
    """rows: Liste (open, high, low, close); 1-Minuten-Kerzen ab start."""
    ts = pd.date_range(pd.Timestamp(f"{d} {start}", tz=ET), periods=len(rows), freq="1min")
    return pd.DataFrame([dict(open=o, high=h, low=l, close=c, volume=1000) for o, h, l, c in rows], index=ts)


# ------------------------------------------------------------------ 1 Ausfuehrungsmodell: Kauf
m = minuten(D, [(100, 101.2, 99.9, 101)] + [(101, 101.1, 100.9, 101)] * 60)
x = Ausfuehrung({"X": m}, None, dict(P))
px = x.buy("X", str(D), "open", 100.0)
mid = 100 + 1 * 5 / 60                                         # 5 s in die erste Minute, linear Eroeffnung -> Schluss
sig = PARKINSON * 1.3 / ((101.2 + 99.9) / 2) / math.sqrt(60)
hs = P["spread_bps"] * P["spread_faktor_eroeffnung"] / 2 / 1e4  # breiter Eroeffnungs-Spread
assert abs(px - mid * (1 + hs + P["schwankung_z"] * sig * math.sqrt(5))) < 1e-9, px
# laengere Verzoegerung auf steigendem Pfad = teurer
x30 = Ausfuehrung({"X": m}, None, dict(P, verzoegerung_s=30))
assert x30.buy("X", str(D), "open", 100.0) > px
# nach der Eroeffnungsphase nur noch der normale Spread
late = x.buy("X", f"{D}T10:00:00-04:00", "market", 101.0)
assert abs(late - 101 * (1 + P["spread_bps"] / 2 / 1e4 + P["schwankung_z"] * PARKINSON * 0.2 / 101 / math.sqrt(60) * math.sqrt(5))) < 1e-9
# Kauf-Stop: erste Minute mit Hoch >= Trigger, dann Datenverzoegerung + Ausfuehrungsverzoegerung
m2 = minuten(D, [(100, 100.2, 99.8, 100)] * 10 + [(100, 102.5, 100, 102)] + [(102, 102.2, 101.9, 102.1)] * 30)
x = Ausfuehrung({"X": m2}, None, dict(P))
px = x.buy("X", str(D), "stop", 102.0)
# Ausloesung 9:40 (+30 s), Ausfuehrung 65 s spaeter = 9:41:35, noch in der Eroeffnungsphase (breiter Spread)
mid = 102 + 0.1 * 35 / 60
sig = PARKINSON * 0.3 / 102.05 / math.sqrt(60)
assert abs(px - mid * (1 + hs + P["schwankung_z"] * sig * math.sqrt(65))) < 1e-9, px
print("OK 1: Kauf: Kurs in der Minutenkerze nach Verzoegerung, Eroeffnungs-Spread, Schwankungsaufschlag, Kauf-Stop")

# ------------------------------------------------------------------ 2 Ausfuehrungsmodell: Verkauf
m3 = minuten(D, [(100, 100.2, 99.8, 100)] * 45 + [(99.5, 99.6, 98.9, 99.0)] + [(99, 99.1, 98.8, 99)] * 10)
x = Ausfuehrung({"X": m3}, None, dict(P))
px = x.sell("X", str(D), "stop", 99.2)                          # Stop 99,2 beruehrt um 10:15
sig = PARKINSON * 0.7 / 99.25 / math.sqrt(60)
assert abs(px - 99.2 * (1 - P["spread_bps"] / 2 / 1e4 - P["stop_schwankung_z"] * sig * math.sqrt(5))) < 1e-9, px
px2 = x.sell("X", str(D), "stop", 99.7)                         # Minute eroeffnet schon unter dem Stop -> deren Eroeffnung
assert abs(px2 - 99.5 * (1 - P["spread_bps"] / 2 / 1e4 - P["stop_schwankung_z"] * sig * math.sqrt(5))) < 1e-9, px2
assert abs(x.sell("X", str(D), "gap", 97.0) - 97.0 * (1 - hs)) < 1e-12      # Kursluecke: Eroeffnungskurs
assert x.sell("X", str(D), "limit", 105.0) == 105.0                          # Limit: genau der Kurs
# ohne Minutendaten: Rueckfall auf die Tageskerze
tage = {"Y": pd.DataFrame([dict(open=50, high=51, low=49, close=50.5, volume=1)], index=[pd.Timestamp(D)])}
x = Ausfuehrung(None, tage, dict(P))
b, s = x.buy("Y", str(D), "open", 50.0), x.sell("Y", str(D), "open", 50.0)
sig_d = PARKINSON * 2 / 50.5 / math.sqrt(23400)
assert abs(b - 50 * (1 + hs + P["schwankung_z"] * sig_d * math.sqrt(5))) < 1e-12 and s < 50 < b
assert set(x.zusammenfassung().index.get_level_values(0)) == {"kauf", "verkauf"}
print("OK 2: Verkauf: Broker-Stop mit Aufschlag, Luecke zum Eroeffnungskurs, Limit exakt, Rueckfall Tageskerze")

# ------------------------------------------------------------------ 3 Konto und Tages-Engine mit Ausfuehrungsmodell
acc = Account(1000, executor=Ausfuehrung(None, tage, dict(P)))
assert acc.slippage == 0.0
p = acc.buy("Y", str(D), 50.0, 48.0, kind="open")
assert p.entry > 50.0 and p.extra["ref_entry"] == 50.0
assert abs(acc.cash - (1000 - p.qty * p.entry * (1 + FX_FEE))) < 1e-9
t = acc.sell(str(D), 50.0, "Test", kind="limit")
assert t["ref_exit"] == 50.0 and t["exit"] == 50.0 and abs(t["slippage_eur"] - p.qty * (p.entry - 50.0)) < 1e-3


class Dummy:
    key = "d"
    def signals(self, dt, ind, eng): return []
    def target(self, e, s, o): return None
    def on_close(self, p, df, i): pass


idx = pd.bdate_range("2024-03-18", periods=2)
df = pd.DataFrame([dict(open=100, high=101, low=99.5, close=100.5, volume=1), dict(open=95, high=96, low=94, close=95.5, volume=1)],
                  index=idx)
eng = DailyEngine(Dummy(), Account(1000, executor=Ausfuehrung(None, {"X": df}, dict(P))))
eng.pending = [Order("X", "open", stop=98.0)]
for d in idx:
    eng.process_day(d, {"X": df})
tr = eng.acc.trades[0]
assert tr["why"] == "Stop (Gap)" and abs(tr["exit"] - 95 * (1 - hs)) < 1e-9 and tr["ref_exit"] == 95.0
print("OK 3: Konto rechnet mit Ausfuehrungskursen (keine pauschale Slippage), Broker-Stop bei Luecke zur Eroeffnung")

# ------------------------------------------------------------------ 4 Zufallsdaten Tageskerzen
rng = np.random.default_rng(0)
n = 900
src_idx = pd.bdate_range("2018-01-01", periods=n)
def serie(seed, mu=0.0005):
    r = np.random.default_rng(seed)
    c = 100 * np.cumprod(1 + mu + r.normal(0, 0.012, n))
    o = c * (1 + r.normal(0, 0.003, n))
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c) * 1.006, low=np.minimum(o, c) * 0.994, close=c,
                             volume=r.integers(1e5, 1e6, n).astype(float)), index=src_idx)
src = {f"S{i}": serie(i) for i in range(4)}
gidx = serie(99)
a1, i1, info1 = zufall.tage_bootstrap(src, gidx, tage=500, seed=7)
a2, i2, _ = zufall.tage_bootstrap(src, gidx, tage=500, seed=7)
a3, _, _ = zufall.tage_bootstrap(src, gidx, tage=500, seed=8)
assert all(a1[s].equals(a2[s]) for s in a1) and i1.equals(i2)                       # gleicher Seed = gleiche Daten
assert not a1["S0"].equals(a3["S0"])
for g in list(a1.values()) + [i1]:
    assert len(g) == 500 and g.index[0].year == 2040
    assert (g.high >= g[["open", "close"]].max(axis=1) - 1e-9).all() and (g.low <= g[["open", "close"]].min(axis=1) + 1e-9).all()
assert sum(k for _, k in info1["phasen"]) == 500
up, _, _ = zufall.tage_bootstrap(src, gidx, tage=500, seed=3, phasen=[("steigend", 500)], sprung_p=0)
dn, _, _ = zufall.tage_bootstrap(src, gidx, tage=500, seed=3, phasen=[("fallend", 500)], sprung_p=0)
fl, _, _ = zufall.tage_bootstrap(src, gidx, tage=500, seed=3, phasen=[("seitwaerts", 500)], sprung_p=0)
lr = lambda g: float(np.log(g.close.iloc[-1] / g.close.iloc[0]))
assert np.mean([lr(up[s]) for s in up]) - np.mean([lr(dn[s]) for s in dn]) > 0.69   # 0,0014 * 499 Tage Unterschied
assert all(abs(lr(up[s]) - lr(fl[s]) - 0.0006 * 499) < 1e-6 for s in up)            # Drift genau wie vorgegeben
# Kurssprunge: mit hoher Wahrscheinlichkeit deutlich mehr grosse Tagesbewegungen
jp, _, _ = zufall.tage_bootstrap(src, gidx, tage=500, seed=3, phasen=[("seitwaerts", 500)], sprung_p=0.05)
gross = lambda d: sum(int((d[s].close.pct_change().abs() > 0.06).sum()) for s in d)
assert gross(jp) > gross(fl) + 20
print("OK 4: Zufall Tage: reproduzierbar per Seed, gueltige Kerzen, Phasen-Drift exakt, Kurssprunge, Datum 2040")

# ------------------------------------------------------------------ 5 Zufallsdaten Minuten
def tag5(d, base, seed):
    r = np.random.default_rng(seed)
    ts = pd.date_range(pd.Timestamp(f"{d} 09:30", tz=ET), periods=78, freq="5min")
    c = base * np.cumprod(1 + r.normal(0, 0.001, 78))
    return pd.DataFrame(dict(open=np.r_[base * 1.01, c[:-1]], high=np.maximum(np.r_[base * 1.01, c[:-1]], c) * 1.001,
                             low=np.minimum(np.r_[base * 1.01, c[:-1]], c) * 0.999, close=c, volume=1000.0), index=ts)
src5 = {"A": pd.concat([tag5(d.date(), 100 + k, k) for k, d in enumerate(pd.bdate_range("2024-03-04", periods=8))]),
        "B": pd.concat([tag5(d.date(), 50 + k, 10 + k) for k, d in enumerate(pd.bdate_range("2024-03-04", periods=8))])}
z1, i5 = zufall.minuten_bootstrap(src5, tage=12, seed=5, sprung_p=0)
z2, _ = zufall.minuten_bootstrap(src5, tage=12, seed=5, sprung_p=0)
assert z1["A"].equals(z2["A"]) and len(z1["A"]) == 12 * 78
days = sorted(set(z1["A"].index.date))
assert days[0].year == 2040 and str(z1["A"].index.tz) == "America/New_York" and z1["A"].index[0].hour == 9
for k in range(1, len(days)):                               # Luecke zur Eroeffnung bleibt echt (hier immer +1 % gegen Vortag)
    pc = z1["A"][z1["A"].index.date == days[k - 1]].close.iloc[-1]
    op = z1["A"][z1["A"].index.date == days[k]].open.iloc[0]
    assert 0.0 < op / pc - 1 < 0.05, (k, op / pc)
print("OK 5: Zufall Minuten: ganze Tage gezogen, reproduzierbar, Uhrzeiten echt, Luecken echt")

# ------------------------------------------------------------------ 6 Pruefrahmen, Datenablage, Verzeichnis
trs = [dict(pnl_eur=5, r=0.5, exit_time=f"2024-0{m}-10") for m in (1, 2, 4, 5, 7, 8)] + [dict(pnl_eur=-3, r=-0.3, exit_time="2024-10-10")]
s = dict(trades=7, pf=4.0, max_dd_pct=-2.0)
g = pruefung.gates(trs, s, pd.Timestamp("2024-10-01"), "Quartale")
assert g["wf_anteil"] == 0.75 and g["wf_ok"] and not g["trades_ok"] and not g["holdout_ok"] and not g["bestanden"]
ho, fen = pruefung._holdout(pd.Timestamp("2026-09-01"), pd.Timestamp("2026-12-01"))
assert fen == "Quartale" and pd.Timestamp("2026-11-07") < ho < pd.Timestamp("2026-11-09")
ho, fen = pruefung._holdout(pd.Timestamp("2017-01-01"), pd.Timestamp("2026-12-01"))
assert fen == "Jahre" and ho == pd.Timestamp("2025-12-01")
db = pathlib.Path(tempfile.mkdtemp()) / "t.db"
con = dl.verbindung(db)
assert dl.speichern(con, "X", "1m", m, "test") == len(m)
assert dl.speichern(con, "X", "1m", m.iloc[:5], "test") == 5          # doppelt laden ueberschreibt, verdoppelt nicht
con.close()
back = dl.lesen(["X"], "1m", db=db)["X"]
assert len(back) == len(m) and back.index[0] == m.index[0] and abs(back.close.iloc[0] - 101) < 1e-9
f5 = dl.zu_5min(m)
assert f5.index[0].minute == 30 and f5.iloc[0].open == 100 and f5.iloc[0].high == 101.2 and f5.iloc[0].close == 101
assert set(TAKTIKEN) == {"swing_pullback", "orb_rvol", "donchian55", "ibs_reversal", "gap_drift"} and len(waehle("alle")) == 5
print("OK 6: Gates mit Quartals-/Jahresfenstern, Hold-out, Datenbank wiederaufnehmbar, 5-Min.-Kerzen, Taktik-Verzeichnis")

assert "app.trading212_client" not in sys.modules
print("ALLE LAB-TESTS BESTANDEN")
