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

# ------------------------------------------------------------------ 10 Letztes Jahr
from sim.lab import letztes_jahr as lj
gm = pd.to_datetime(["2026-01-15", "2026-01-30", "2026-02-27", "2026-03-31"])
m = lj.monate(pd.Series([1000.0, 1100.0, 1210.0, 1089.0], index=gm), 1000.0)
assert m == {"2026-01": 10.0, "2026-02": 10.0, "2026-03": -10.0}, m
dfj = pd.DataFrame(dict(open=[100.0, 100, 100], high=[101.0] * 3, low=[99.0] * 3, close=[100.0, 110, 121]),
                   index=pd.bdate_range("2026-01-05", periods=3))
eqj = lj._kurve(dfj, [dict(ein="2026-01-06", aus="2026-01-07", ein_px=100.0, aus_px=121.0, brutto=0.21)], 0.0)
assert list(eqj.round(6)) == [1.0, 1.1, 1.21], list(eqj)
print("OK 10: Monatsrenditen und Kontokurve fuer den Jahrestest")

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

# ------------------------------------------------------------------ 7 Kostenschwelle und Zukunftsblick-Test
from sim.lab import kosten, zukunft
k = kosten.konto(0.5)                                         # 0,5 % je Rundreise: je Richtung 0,25 %, keine extra FX
assert abs(k.slippage - 0.0025) < 1e-12 and k.fx == 0.0
assert k.buy("X", "2024-01-02", 100.0, 95.0, kind="open") is not None
t = k.sell("2024-01-03", 100.0, "test", kind="open")
assert abs(t["pnl_eur"] / (t["qty"] * 100.0) + 0.005) < 1e-5     # flacher Kurs: Verlust = 0,5 % Kosten
assert Account().fx == FX_FEE                                 # ohne Angabe wie bisher


class Sauber:
    """Kauft zur Eroeffnung, wenn der Schluss ueber dem 5-Tage-Schnitt liegt; Ausstieg nach 3 Tagen."""
    key, kind, title = "test_sauber", "daily", "Test sauber"

    def prepare(self, data, idx):
        out = {}
        for sym, g in data.items():
            d = g.copy()
            d["f"] = d["close"] > d["close"].rolling(5).mean()
            out[sym] = d
        return out

    def signals(self, dt, ind, engine):
        r = ind["A"].loc[dt] if dt in ind["A"].index else None
        if r is None or not bool(r["f"]):
            return []
        return [Order(sym="A", kind="open", stop=float(r["close"]) * 0.9, signal_date=str(dt.date()))]

    def on_close(self, p, df, i):
        if p.bars_held >= 3:
            p.flag_exit = "zeit"

    def target(self, entry, stop, order):
        return None


class Leck(Sauber):
    """Wie Sauber, schaut aber auf den Schluss von morgen (shift(-1)): muss auffallen."""
    key, title = "test_leck", "Test Leck"

    def prepare(self, data, idx):
        out = super().prepare(data, idx)
        for d in out.values():
            d["f"] = d["close"].shift(-1) > d["close"]
        return out


rng = np.random.default_rng(7)
tg = pd.bdate_range("2020-01-01", periods=400)
cl = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.012, len(tg))))
dd = pd.DataFrame(dict(open=cl * (1 + rng.normal(0, 0.003, len(tg))), close=cl), index=tg)
dd["high"] = dd[["open", "close"]].max(axis=1) * 1.004
dd["low"] = dd[["open", "close"]].min(axis=1) * 0.996
dd["volume"] = 1e6
r1 = zukunft.pruefe_tag(Sauber, {"A": dd}, dd, "2020-01-10")
assert r1["ok"] and r1["trades"] > 20 and len(r1["schnitte"]) == 3 and r1["spaetstart"]["ok"], r1
r2 = zukunft.pruefe_tag(Leck, {"A": dd}, dd, "2020-01-10")
assert not r2["ok"] and not all(x["gleich"] for x in r2["schnitte"]), r2
assert 0 <= zukunft.versatz("x") <= 0.1
print("OK 7: Kosten je Rundreise exakt, Zukunftsblick-Test erkennt shift(-1), saubere Taktik besteht")

# ------------------------------------------------------------------ 8 Abschalter und Index-Hypothesen
from sim.lab import abschalter, index_hypothesen as ih
tr = [dict(entry_time=f"2020-{1 + i // 28:02d}-{1 + i % 28:02d}", exit_time=f"2020-{1 + i // 28:02d}-{1 + i % 28:02d}",
           r=-1.0 if i < 40 else 1.0) for i in range(60)]
for x in tr:                                                    # Ausstieg am selben Tag zaehlt erst fuer spaetere Einstiege
    x["exit_time"] = x["exit_time"] + "T15:00"
an = abschalter.anwenden(tr)
assert all(an[:40]) and not any(an[40:]), an                  # erst nach 40 geschlossenen Verlusten Pause, Erholung nur im Schatten
v = abschalter.vergleich(tr)
assert v["genommen"] == 40 and v["pausiert"]["trades"] == 20
gx = pd.bdate_range("2019-01-01", periods=600)
px = pd.Series(np.linspace(100, 200, len(gx)), index=gx)      # stetig steigend: H1 immer voll investiert (ab Tag 201)
di = pd.DataFrame(dict(open=px, high=px * 1.001, low=px * 0.999, close=px, volume=1.0))
r = ih.h1(di, "2020-01-01", "2021-12-31", 0.0)
hold = ih.halten(di, "2020-01-01", "2021-12-31", 0.0)
assert r["investiert_pct"] == 100.0 and abs(r["rendite_pct"] - hold["rendite_pct"]) < 1e-6 and r["trades"] == 0
assert abs(ih._netto(0.0, 0.5) - (0.9975 / 1.0025 - 1)) < 1e-12
assert ih.schwelle_pf([0.002, -0.001] * 10, 1.0) is not None and abs(ih.schwelle_pf([0.002, -0.001] * 10, 1.0) - 0.05) < 0.006   # +0,2 % / -0,1 %: Gleichstand bei 0,05 %
# H3 Turn-of-the-Month: Kauf 5.-letzter Handelstag, Verkauf 3. Handelstag des Folgemonats (zum Schluss)
gm = pd.bdate_range("2021-01-01", "2021-03-31")
dm = pd.DataFrame(dict(open=100.0, high=101.0, low=99.0, close=np.arange(len(gm)) + 100.0, volume=1.0), index=gm)
tm, _ = ih.tom_brutto(dm, "2021-01-01", "2021-03-31")
assert [(t["ein"], t["aus"]) for t in tm] == [("2021-01-25", "2021-02-03"), ("2021-02-22", "2021-03-03")], tm
# H1b Band: rein erst ueber 1,04 x SMA200, raus erst unter 0,96 x SMA200 (Ausfuehrung naechste Eroeffnung)
gb = pd.bdate_range("2019-01-01", periods=260)
cb = np.r_[np.full(200, 100.0), [103.0, 105.0, 103.0, 97.0, 95.0], np.full(55, 95.0)]
db = pd.DataFrame(dict(open=cb, high=cb, low=cb, close=cb, volume=1.0), index=gb)
tb, _ = ih.band_brutto(db, str(gb[0].date()), str(gb[-1].date()))
assert len(tb) == 1 and tb[0]["ein"] == str(gb[202].date()) and tb[0]["aus"] == str(gb[205].date()), tb
print("OK 8: Abschalter (40 Schattentrades), H1 = Halten im Dauertrend, Kosten- und PF-Schwelle, H3-Kalender, H1b-Band")

# ------------------------------------------------------------------ 9 Fixes 2026-12-19
# Kauf-Stop nie unter dem Trigger: Minuten zeigen keinen Treffer (Hoch < Trigger), Kurs nach Verzoegerung darunter
mlo = minuten(D, [(100, 100.2, 99.8, 100)] * 120)
x = Ausfuehrung({"X": mlo}, None, dict(P))
assert x.buy("X", str(D), "stop", 101.0) >= 101.0
# Stop-Suche am Einstiegstag erst ab dem Kauf: Tief 98 um 9:31, Kauf zur Eroeffnung +5 s (vorher), 10:00 Tief 98,5
mst = minuten(D, [(100, 100.1, 98.0, 99.9)] + [(100, 100.2, 99.8, 100)] * 28 + [(100, 100, 98.5, 99)] + [(99, 99.2, 98.9, 99)] * 10)
x = Ausfuehrung({"X": mst}, None, dict(P))
x.buy("X", str(D), "open", 100.0)
x.kauf_zeit["X"] = (D, pd.Timestamp(f"{D} 09:45", tz=ET).to_pydatetime())   # Kauf erst 9:45 (z. B. Kauf-Stop)
x.sell("X", str(D), "stop", 99.0)
assert x.log[-1]["zeit"] == str(D)
t_hit = x._erste_minute("X", D, x.kauf_zeit["X"][1], None, 99.0, oben=False)[0]
assert t_hit.hour == 9 and t_hit.minute == 59, t_hit                           # nicht die 9:30-Kerze vor dem Kauf
# ... und sell() benutzt das auch: Kurs aus der 9:59-Kerze (Spanne 1,5), nicht aus der 9:30-Kerze (Spanne 2,1)
sig = PARKINSON * 1.5 / ((100 + 98.5) / 2) / math.sqrt(60)
hs59 = P["spread_bps"] * (P["spread_faktor_eroeffnung"] if x._halbspread(D, t_hit) * 2e4 > P["spread_bps"] * 1.01 else 1.0) / 2 / 1e4
assert abs(x.log[-1]["kurs"] - 99.0 * (1 - hs59 - P["stop_schwankung_z"] * sig * math.sqrt(P["verzoegerung_s"]))) < 1e-9, x.log[-1]
# Preisgrenze nach dem modellierten Kurs: Modell kauft ueber max_entry -> kein Kauf
class Teuer:
    p = dict(spread_bps=0.0)
    def buy(self, *a): return 105.0
    def sell(self, *a): return None
acc = Account(executor=Teuer())
assert acc.buy("X", str(D), 100.0, 90.0, kind="open", max_entry=104.0) is None
assert acc.buy("X", str(D), 100.0, 90.0, kind="open", max_entry=106.0) is not None
# ... und die Preisgrenze des Auftrags kommt in der Tages-Engine auch wirklich beim Konto an
for grenze, gekauft in ((104.0, False), (106.0, True)):
    eng = DailyEngine(Dummy(), Account(executor=Teuer()))
    eng.pending = [Order("X", "open", stop=90.0, max_entry=grenze)]
    eng.process_day(idx[0], {"X": df})
    assert (eng.acc.pos is not None) == gekauft, grenze
# Abgelehnter Kauf zaehlt nicht in der Kostenstatistik
x = Ausfuehrung(None, tage, dict(P))
acc = Account(1000, executor=x)
assert acc.buy("Y", str(D), 50.0, 48.0, kind="open", max_entry=50.0) is None and not x.log and not x.kauf_zeit
assert acc.buy("Y", str(D), 50.0, 48.0, kind="open") is not None and len(x.log) == 1
# Kostensaetze ueberleben Speichern und Laden; alte Dateien ohne diese Felder bekommen den Standard
a = Account.from_dict(Account(500, slippage=0.0005, fx=0.0).to_dict())
assert (a.start, a.slippage, a.fx) == (500, 0.0005, 0.0)
a = Account.from_dict(dict(start=1000, cash=900, pos=None))
assert (a.slippage, a.fx, a.cash) == (Account().slippage, FX_FEE, 900)
# Bewertung mit Ausstiegskosten: mit Modell zieht value() den halben Spread ab
acc2 = Account(executor=Teuer()); acc2.executor.p = dict(spread_bps=20.0)
acc2.buy("X", str(D), 100.0, 90.0, kind="open")
v_mod = acc2.value(105.0)
assert abs(v_mod - (acc2.cash + acc2.pos.qty * 105.0 * (1 - 0.001) * (1 - FX_FEE))) < 1e-9
# Donchian: 20-Tage-Tief ohne den heutigen Tag
from sim.tactics import Donchian55
gx = pd.bdate_range("2020-01-01", periods=60)
dfx = pd.DataFrame(dict(open=100.0, high=101.0, low=np.r_[np.full(59, 99.0), 90.0], close=100.0, volume=1e6), index=gx)
ind = Donchian55().prepare({"A": dfx}, dfx)
assert ind["A"]["ll20"].iloc[-1] == 99.0                                       # heutiges Tief 90 zaehlt nicht mit
print("OK 9: Kauf-Stop >= Trigger, Stop-Suche ab Kauf, Preisgrenze nach Modellkurs, Bewertung mit Spread, Donchian ll20, Kosten im Konto")

# ------------------------------------------------------------------ 11 H1 gegen eine zweite, bewusst einfache Rechnung
# Prueft Signal erst am naechsten Tag, Kosten bei Kauf und Verkauf, ein Drittel je Linie, Laengen 50/150/200, Ruecksetzer.
# Kurse mit vielen Auf- und Abwaertsphasen. Die Eroeffnung liegt absichtlich neben dem Vortagesschluss, sonst faellt ein
# falscher Handelskurs nicht auf.
z = np.random.default_rng(7)
N, START = 900, 250                                   # START: ab hier gibt es alle drei Durchschnitte
schluss = 100 * np.exp(np.cumsum(z.normal(0.0003, 0.012, N)))
eroeff = np.r_[100.0, schluss[:-1]] * (1 + z.normal(0, 0.004, N))
kurse = pd.DataFrame(dict(open=eroeff, high=np.maximum(eroeff, schluss), low=np.minimum(eroeff, schluss),
                          close=schluss, volume=1.0), index=pd.bdate_range("2019-01-01", periods=N))


def h1_einfach(kosten_pct):
    """Je Linie ein Drittel. Lag der Schluss gestern ueber der Linie, ist das Drittel ab heute zur Eroeffnung dabei."""
    halb = kosten_pct / 200                           # halbe Rundreise je Kauf und je Verkauf
    bar, stueck, verkaeufe, hoch, schlimmster = 1.0, {50: 0.0, 150: 0.0, 200: 0.0}, 0, 1.0, 0.0
    for t in range(START, N):
        soll = {L: schluss[t - 1] > schluss[t - L:t].mean() for L in stueck}     # nur Kurse bis gestern
        wert = bar + sum(stueck.values()) * eroeff[t]
        for L in stueck:                              # erst verkaufen
            if stueck[L] and not soll[L]:
                bar += stueck[L] * eroeff[t] * (1 - halb)
                stueck[L], verkaeufe = 0.0, verkaeufe + 1
        for L in stueck:                              # dann kaufen
            if soll[L] and not stueck[L]:
                betrag = min(wert / 3, bar / (1 + halb))
                stueck[L] = betrag / eroeff[t]
                bar -= betrag * (1 + halb)
        konto = bar + sum(stueck.values()) * schluss[t] * (1 - halb)
        hoch = max(hoch, konto)
        schlimmster = min(schlimmster, konto / hoch - 1)
    return (konto - 1) * 100, schlimmster * 100, verkaeufe, sum(1 for s in stueck.values() if s)


von, bis = str(kurse.index[START].date()), str(kurse.index[-1].date())
for kosten_pct in (0.0, 0.1, 0.5):
    r = ih.h1(kurse, von, bis, kosten_pct)
    rendite, dd, verkaeufe, offen = h1_einfach(kosten_pct)
    assert verkaeufe >= 20, verkaeufe                 # der Test ist nur etwas wert, wenn wirklich gehandelt wird
    assert r["trades"] == verkaeufe and len(ih.h1_verlauf(kurse, von, bis, kosten_pct)[2]) == offen
    assert abs(r["rendite_pct"] - rendite) < 0.01, (kosten_pct, r["rendite_pct"], rendite)
    assert abs(r["max_dd_pct"] - dd) < 0.01, (kosten_pct, r["max_dd_pct"], dd)
    halb = kosten_pct / 200                           # Halten: Kauf zur ersten Eroeffnung, bewertet zum Schluss
    soll_halten = (schluss[-1] / eroeff[START] * (1 - halb) / (1 + halb) - 1) * 100
    assert abs(ih.halten(kurse, von, bis, kosten_pct)["rendite_pct"] - soll_halten) < 0.01
print(f"OK 11: H1 und Halten gegen zweite Rechnung ({verkaeufe} Verkaeufe, Kosten 0 / 0,1 / 0,5 %)")

# ------------------------------------------------------------------ 12 Index-Kurse: nie still mit altem Stand, Investitionsgrad
ih.CACHE = pathlib.Path(tempfile.mkdtemp()) / "index.pkl"
abrufe = []
def abruf(ende):
    def f():
        abrufe.append(ende)
        return {s: kurse[kurse.index <= ende] for s in ih.INDIZES}
    return f
frueh, spaet = kurse.index[500], kurse.index[600]
ih._abrufen = abruf(frueh); ih.laden(neu=True, bis=frueh.date())
assert len(ih.laden(bis=frueh.date())["^NDX"]) == 501 and len(abrufe) == 1        # reicht: kein neuer Abruf
ih._abrufen = abruf(spaet)
assert ih.laden(bis=spaet.date())["^NDX"].index[-1] == spaet and len(abrufe) == 2  # zu alt: neu geladen
try:
    ih.laden(bis=kurse.index[700].date())
    raise AssertionError("alter Stand muss auffallen")
except RuntimeError as exc:
    assert "endet am" in str(exc)
r = ih.aus_trades(dfj, [dict(ein="2026-01-05", aus="2026-01-06", ein_px=100.0, aus_px=110.0, brutto=0.1, grund="t")], 0.0)
assert r["investiert_pct"] == 33.3, r["investiert_pct"]                              # eine Nacht von drei Tagen
print("OK 12: alte Index-Kurse werden neu geladen oder melden einen Fehler, Investitionsgrad in Naechten")

assert "app.trading212_client" not in sys.modules
print("ALLE LAB-TESTS BESTANDEN")
