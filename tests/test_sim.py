"""Tests fuer die Papier-Simulation (sim/). Synthetische Daten, kein Netzwerk, kein Broker.
Start:  python tests/test_sim.py   (aus dem Projektordner)"""
import sys, tempfile, pathlib, json
from datetime import date, datetime, timezone
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from sim import engine as E
from sim.engine import Account, DailyEngine, Order
from sim import marketdata as md
from sim.intraday import IntradayEngine, run_intraday_backtest
from sim.metrics import summarize, gates, pf
from sim.tactics import SwingPullback, Donchian55, IbsReversal, GapDrift

# Kein Modul darf den Broker-Client laden
assert "app.trading212_client" not in sys.modules


def bar(o, h, l, c, v=1e6):
    return dict(open=o, high=h, low=l, close=c, volume=v)


def daily_frame(rows, start="2024-01-02"):
    idx = pd.bdate_range(start, periods=len(rows))
    return pd.DataFrame(rows, index=idx, dtype=float)


# ------------------------------------------------------------------ 1 Gebuehren und Groesse
a = Account(1000)
q = a.size(100.0, 98.0)
buy = 100 * (1 + E.SLIPPAGE)
per = buy * (1 + E.FX_FEE) - 98 * (1 - E.SLIPPAGE) * (1 - E.FX_FEE)
assert abs(q * per - 7.5) < 0.01, q * per            # Risiko bis Stop inkl. Kosten = 0,75 %
q2 = a.size(100.0, 99.9)                              # enger Stop -> 40 %-Deckel
assert abs(q2 * 100 * (1 + E.SLIPPAGE) - 400) < 0.02, q2
p = a.buy("X", "2024-01-02", 100.0, 98.0)
cost = p.qty * 100 * (1 + E.SLIPPAGE) * (1 + E.FX_FEE)
assert abs(a.cash - (1000 - cost)) < 1e-9
t = a.sell("2024-01-03", 100.0, "Test")
rt = t["pnl_eur"]
expect = p.qty * 100 * ((1 - E.SLIPPAGE) * (1 - E.FX_FEE) - (1 + E.SLIPPAGE) * (1 + E.FX_FEE))
assert abs(rt - expect) < 1e-3 and rt < 0
assert abs((-rt) / (p.qty * 100) - 0.005) < 0.0002     # Rundreise ca. 0,5 % (2 x 0,15 % FX + 2 x 0,10 %)
a2 = Account(1000); p2 = a2.buy("X", "d", 100.0, 98.0); t2 = a2.sell("d2", 98.0, "Stop")
assert abs(t2["r"] + 1.0) < 0.002 and abs(t2["pnl_eur"] + 7.5) < 0.05, t2   # Stop = gut -1R inkl. Kosten
print("OK 1: Gebuehren (FX 0,15 % + Slippage 0,10 % je Richtung), Groesse 0,75 % / 40 %-Deckel, R")


# ------------------------------------------------------------------ 2 Tages-Engine: Fuellungen
class Dummy:
    key = "dummy"
    def __init__(self, orders=None, tp=None): self.orders, self.tp, self.flag = orders or [], tp, ""
    def signals(self, dt, ind, eng): return list(self.orders) if self.orders else []
    def target(self, entry, stop, o): return self.tp(entry, stop) if self.tp else None
    def on_close(self, p, df, i):
        if self.flag: p.flag_exit = self.flag


def run(rows, order, tp=None, flag=""):
    df = daily_frame(rows)
    tac = Dummy(tp=tp); tac.flag = flag
    eng = DailyEngine(tac, Account(1000))
    eng.pending = [order]
    for d in df.index:
        eng.process_day(d, {"X": df})
    return eng


# Eroeffnungs-Auftrag: Fuellung zum Open, Stop am Folgetag
eng = run([bar(100, 101, 99, 100.5), bar(100, 100.2, 96, 97)], Order("X", "open", stop=98.0))
tr = eng.acc.trades[0]
assert tr["entry"] == 100 and tr["exit"] == 98 and tr["why"] == "Stop", tr
# Kauf-Stop: nur wenn Hoch >= Trigger, Einstieg = max(Open, Trigger)
eng = run([bar(100, 101, 99.5, 100.8)], Order("X", "stop", trigger=102.0, stop=99.0))
assert eng.acc.pos is None and not eng.acc.trades           # Trigger nicht erreicht
eng = run([bar(100, 103, 99.5, 102.5)], Order("X", "stop", trigger=102.0, stop=99.0))
assert eng.acc.pos.entry == 102.0
eng = run([bar(103, 104, 102.5, 103.5)], Order("X", "stop", trigger=102.0, stop=99.0))
assert eng.acc.pos.entry == 103.0                            # Gap ueber Trigger -> Eroeffnung
eng = run([bar(105, 106, 104, 105)], Order("X", "stop", trigger=102.0, stop=99.0, max_entry=104.0))
assert eng.acc.pos is None                                   # zu weit davongelaufen
# Gap unter den Stop -> Eroeffnungskurs
eng = run([bar(100, 101, 99.5, 100), bar(96, 97, 95, 96)], Order("X", "open", stop=98.0))
assert eng.acc.trades[0]["exit"] == 96 and eng.acc.trades[0]["why"] == "Stop (Gap)"
# Stop per ATR
eng = run([bar(100, 101, 99.5, 100)], Order("X", "open", stop_atr=2.0, atr=1.5))
assert abs(eng.acc.pos.stop - 97.0) < 1e-9
# Ziel und Stop am selben Tag -> Stop (pessimistisch)
eng = run([bar(100, 110, 95, 100)], Order("X", "open", stop=98.0), tp=lambda e, s: e + 2 * (e - s))
assert eng.acc.trades[0]["why"] == "Stop"
eng = run([bar(100, 101, 99, 100), bar(100.5, 105, 100, 104)], Order("X", "open", stop=98.0),
          tp=lambda e, s: e + 2 * (e - s))
assert eng.acc.trades[0]["exit"] == 104 and eng.acc.trades[0]["why"] == "Ziel"
# Ausstiegs-Flag nach Schluss -> Verkauf zur naechsten Eroeffnung
eng = run([bar(100, 101, 99, 100), bar(100.7, 102, 100.5, 101)], Order("X", "open", stop=98.0), flag="Flag")
assert eng.acc.trades[0]["exit"] == 100.7 and eng.acc.trades[0]["why"] == "Flag"
# hoechstens 1 Position: zweiter Auftrag wird nicht gefuellt
df = daily_frame([bar(100, 101, 99.5, 100)])
eng = DailyEngine(Dummy(), Account(1000))
eng.pending = [Order("X", "open", rank=1, stop=98), Order("Y", "open", rank=2, stop=98)]
eng.process_day(df.index[0], {"X": df, "Y": df})
assert eng.acc.pos.sym == "Y" and len(eng.acc.trades) == 0
print("OK 2: Tages-Engine fuellt zum Open / am Trigger, Chase-Grenze, Gap-Stop, Stop vor Ziel, Flag, 1 Position")


# ------------------------------------------------------------------ 3 Taktik-Signale
def trend(n, start=50.0, step=0.003, seed=1, vol=1e6, rng_pct=0.02):
    r = np.random.default_rng(seed)
    c = start * np.cumprod(1 + step + r.normal(0, 0.004, n))
    rows = [bar(x * (1 - 0.002), x * (1 + rng_pct / 2), x * (1 - rng_pct / 2), x, vol) for x in c]
    return daily_frame(rows, "2023-01-02")


idx = trend(400, 4000, 0.001, seed=9)
# Donchian: steiler Trend, letzter Tag neues 55-Tage-Hoch mit Volumen
df = trend(400, 50, 0.002, seed=3, rng_pct=0.04)
last = df.index[-1]
df.loc[last, ["close", "high", "volume"]] = [df["high"].iloc[-56:-1].max() * 1.02, df["high"].iloc[-56:-1].max() * 1.03, 5e6]
tac = Donchian55(); ind = tac.prepare({"X": df}, idx)
eng = DailyEngine(tac, Account())
o = tac.signals(last, ind, eng)
assert len(o) == 1 and o[0].kind == "open" and o[0].stop_atr == 2.0, o
df2 = df.copy(); df2.loc[last, "volume"] = 1e5
assert not tac.signals(last, tac.prepare({"X": df2}, idx), eng)        # ohne Volumen kein Signal
idx_down = idx.copy(); idx_down.loc[idx.index[-30]:, "close"] = idx["close"].iloc[-30] * 0.5
assert not tac.signals(last, tac.prepare({"X": df}, idx_down), eng)     # Marktfilter aus
print("OK 3a: Donchian-55: Signal bei 55-Tage-Hoch mit Volumen, keins ohne Volumen oder bei schwachem Markt")

# IBS: Aufwaertstrend, letzter Tag schliesst am Tief unter dem Vortagestief
df = trend(400, 100, 0.002, seed=4, vol=2e6)
last = df.index[-1]; prev = df.iloc[-2]
df.loc[last, ["open", "high", "low", "close"]] = [prev["close"], prev["close"] * 1.002, prev["low"] * 0.985, prev["low"] * 0.986]
tac = IbsReversal(); ind = tac.prepare({"X": df}, idx)
o = tac.signals(last, ind, DailyEngine(tac, Account()))
assert len(o) == 1 and o[0].stop_atr == 1.5, o
p = E.Position("X", str(last.date()), 100, 1, 95, 95, 5, 100)
row_i = len(df) - 1
tac.on_close(p, ind["X"], row_i); assert p.flag_exit == ""            # IBS tief, unter Vortageshoch -> halten
p.bars_held = 5; tac.on_close(p, ind["X"], row_i); assert p.flag_exit == "Zeitstopp 5 Tage"
print("OK 3b: IBS-Reversal: Signal bei IBS < 0,15 unter Vortagestief, Zeitstopp nach 5 Tagen")

# Gap-Drift: Gap +6 % mit 3x Volumen, starker Schluss
df = trend(120, 40, 0.002, seed=5)
last = df.index[-1]; pc = df["close"].iloc[-2]
df.loc[last, ["open", "high", "low", "close", "volume"]] = [pc * 1.06, pc * 1.10, pc * 1.055, pc * 1.095, 3.5e6]
tac = GapDrift(); ind = tac.prepare({"X": df}, idx)
o = tac.signals(last, ind, DailyEngine(tac, Account()))
assert len(o) == 1 and abs(o[0].extra["gap_low"] - pc * 1.055) < 1e-9 and o[0].stop < pc * 1.055, o
assert abs(tac.target(100, 98, o[0]) - 106) < 1e-9
df.loc[last, "close"] = pc * 1.06 * 0.99                                 # Gap abverkauft -> kein Signal
assert not tac.signals(last, tac.prepare({"X": df}, idx), DailyEngine(tac, Account()))
print("OK 3c: Gap-Drift: Signal bei Gap >= 4 % mit Volumen und starkem Schluss, Ziel 3R, keins bei Abverkauf")

# Swing: Live-Werte aus settings.json, Marktfilter, Trail/Breakeven
tac = SwingPullback()
assert tac.S["swing_risk_per_trade_pct"] == 0.75 and tac.S["swing_max_open_positions"] == 1
ind = tac.prepare({"X": trend(300, 50, 0.003, seed=6, rng_pct=0.05), "Y": trend(300, 50, 0.001, seed=7)}, idx_down)
assert tac.signals(ind["X"].index[-1], ind, DailyEngine(tac, Account())) == []   # Markt schwach -> nichts
d = ind["X"]; i = len(d) - 1
p = E.Position("X", "x", 100.0, 1, 95.0, 95.0, 5, 100, atr=2.0, hi=106.0)
tac.on_close(p, d, i)
assert p.stop >= 100.0 * 1.002 - 1e-9                                   # +1R erreicht -> Breakeven
assert abs(p.stop - max(100.2, 106 - 3 * 2.0)) < 1e-9
assert abs(tac.target(100, 95, None) - 140) < 1e-9                      # Ziel-Cap 8R
print("OK 3d: Swing-Pullback: Live-Werte, Marktfilter, Breakeven bei +1R, Trail 3 ATR, Cap 8R")


# ------------------------------------------------------------------ 4 Intraday ORB
ET = md.ET
def day_bars(d, closes, vols, first_open=None):
    ts = pd.date_range(pd.Timestamp(f"{d} 09:30", tz=ET), periods=len(closes), freq="5min")
    rows = []
    prev = first_open if first_open is not None else closes[0]
    for c, v in zip(closes, vols):
        rows.append(bar(prev, max(prev, c) * 1.0005, min(prev, c) * 0.9995, c, v))
        prev = c
    return pd.DataFrame(rows, index=ts, dtype=float)


hist_days = pd.bdate_range("2024-03-04", periods=10)
flat = [100.0] * 78
hist = pd.concat([day_bars(d.date(), flat, [1000] * 78) for d in hist_days])
D = date(2024, 3, 18)
# Range 9:30-9:55 zwischen 99,5 und 100,5 (1 %), hohes Volumen; Ausbruch 10:00 mit 2x Volumen; danach Anstieg
closes = [100, 100.5, 99.5, 100.2, 100.4, 100.0] + [100.8, 101.0] + list(np.linspace(101.0, 106.0, 70))
vols = [3000] * 6 + [3000, 1500] + [1000] * 70
today = day_bars(D, closes, vols, first_open=100.1)
eng = IntradayEngine(Account(1000))
eng.start_day(D, {"X": hist})
assert abs(eng.base["X"]["or_vol_mean"] - 6000) < 1e-9 and eng.base["X"]["prev_close"] == 100.0
eng.on_bars({"X": today})
tr = eng.acc.trades
assert len(tr) == 1, tr
assert tr[0]["entry_time"].startswith(f"{D}T10:05") and tr[0]["entry"] == 100.8   # naechste Kerze, Eroeffnung
assert tr[0]["why"] == "Ziel 2,5R" and abs(tr[0]["exit"] - (100.8 + 2.5 * (100.8 - today["low"].iloc[:6].min()))) < 1e-3
# gleiche Tagesdaten, aber Kerzen einzeln nachgereicht (wie im Dauerlauf) -> identisches Ergebnis
eng2 = IntradayEngine(Account(1000)); eng2.start_day(D, {"X": hist})
for k in range(1, len(today) + 1):
    eng2.on_bars({"X": today.iloc[:k]})
assert [t["exit_time"] for t in eng2.acc.trades] == [t["exit_time"] for t in tr]
# Wiederaufnahme aus gespeichertem Zustand mitten am Tag
eng3 = IntradayEngine(Account(1000)); eng3.start_day(D, {"X": hist}); eng3.on_bars({"X": today.iloc[:9]})
st, acc_d = json.loads(json.dumps(eng3.to_dict())), json.loads(json.dumps(eng3.acc.to_dict(), default=str))
eng4 = IntradayEngine(Account.from_dict(acc_d)); eng4.load(st); eng4.on_bars({"X": today})
assert [t["exit_time"] for t in eng4.acc.trades] == [t["exit_time"] for t in tr]
# kein Ziel: Ausstieg spaetestens 15:45
closes2 = [100, 100.5, 99.5, 100.2, 100.4, 100.0] + [100.8, 101.0] + [101.2] * 70
today2 = day_bars(D, closes2, vols, first_open=100.1)
eng = IntradayEngine(Account(1000)); eng.start_day(D, {"X": hist}); eng.on_bars({"X": today2})
assert eng.acc.pos is None and eng.acc.trades[0]["why"] == "Tagesende" and "T15:45" in eng.acc.trades[0]["exit_time"]
# Breakeven: nach +1R wird der Stop auf den Einstieg gezogen
closes3 = [100, 100.5, 99.5, 100.2, 100.4, 100.0] + [100.8, 101.0, 102.2, 102.3] + list(np.linspace(102.0, 99.0, 68))
today3 = day_bars(D, closes3, vols[:6] + [3000, 1500] + [1000] * 70, first_open=100.1)
eng = IntradayEngine(Account(1000)); eng.start_day(D, {"X": hist}); eng.on_bars({"X": today3})
assert eng.acc.trades[0]["why"] == "Stop" and eng.acc.trades[0]["exit"] == 100.8, eng.acc.trades
# zu wenig relatives Volumen -> kein Trade
today4 = day_bars(D, closes, [1000] * 6 + [3000, 1500] + [1000] * 70, first_open=100.1)
eng = IntradayEngine(Account(1000)); eng.start_day(D, {"X": hist}); eng.on_bars({"X": today4})
assert not eng.acc.trades and eng.acc.pos is None
# Backtest-Lauf ueber mehrere Tage schliesst jeden Tag flach
acc = run_intraday_backtest({"X": pd.concat([hist, today])})
assert acc.pos is None and len(acc.trades) == 1
print("OK 4: ORB-RVOL: Fuellung an der naechsten Kerze, Ziel 2,5R, Breakeven, 15:45 flach, RVOL-Filter, "
      "gleiches Ergebnis bei Einzelkerzen und nach Neustart")


# ------------------------------------------------------------------ 5 Kalender
u = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
assert not md.is_trading_day(date(2026, 12, 25)) and md.is_trading_day(date(2026, 12, 15))
assert md.market_state(u("2026-12-15T14:00")) == "pre"          # 9:00 ET
assert md.market_state(u("2026-12-15T15:00")) == "open"         # 10:00 ET
assert md.market_state(u("2026-12-15T21:30")) == "post"
assert md.market_state(u("2026-12-19T15:00")) == "closed"       # Samstag
assert md.market_state(u("2026-12-24T18:30")) == "post"         # verkuerzter Tag, 13:30 ET
assert md.last_final_day(u("2026-12-15T15:00")) == date(2026, 12, 14)
assert md.last_final_day(u("2026-12-15T21:30")) == date(2026, 12, 15)
assert md.last_final_day(u("2026-12-28T10:00")) == date(2026, 12, 24)
assert md.last_final_day(u("2026-07-06T10:00")) == date(2026, 7, 2)   # 3.7. Feiertag
print("OK 5: US-Kalender: Feiertage, verkuerzte Tage, Sommer-/Winterzeit, letzter fertiger Handelstag")


# ------------------------------------------------------------------ 6 Kennzahlen und Gates
trs = [dict(pnl_eur=10, r=1.0, fees_eur=0.5, slippage_eur=0.3, exit_time=f"{y}-06-01") for y in (2018, 2019, 2020)] + \
      [dict(pnl_eur=-5, r=-0.5, fees_eur=0.5, slippage_eur=0.3, exit_time="2021-06-01")]
eq = [("2018-01-01", 1000), ("2019-01-01", 1010), ("2020-01-01", 990), ("2021-12-31", 1025)]
s = summarize(trs, eq, 1000)
assert s["trades"] == 4 and abs(s["pf"] - 6.0) < 1e-9 and abs(s["max_dd_pct"] + 1.98) < 0.01 and s["winrate_pct"] == 75
g = gates(trs, s, pd.Timestamp("2021-01-01"))
assert g["wf_share"] == 0.75 and g["wf_ok"] and not g["trades_ok"] and not g["holdout_ok"] and not g["passed"]
assert pf([1, -1]) == 1.0
print("OK 6: Kennzahlen (PF, Drawdown, Trefferquote) und Gate-Pruefung")


# ------------------------------------------------------------------ 7 Bericht und Speichern
import sim.paper as sp
tmp = pathlib.Path(tempfile.mkdtemp())
sp.DATA = tmp
slot = sp.Slot("donchian55", "Donchian-55-Breakout", "daily")
slot.dir = tmp / "donchian55"
a = Account(1000); a.buy("X", "2026-12-15", 100, 98); a.sell("2026-12-16", 104, "Test"); a.buy("Y", "2026-12-16", 50, 49)
slot.acc = a; slot.meta = {"started": "2026-12-14", "pending": []}
slot.save({"pending": [], "last_exit": {}}); slot.equity_row("2026-12-16T16:00")
txt = sp.report(write=True)
assert "Donchian-55-Breakout" in txt and "| X |" in txt and "Y seit" in txt and (tmp / "bericht.md").exists()
b = sp.Slot("donchian55", "", "daily"); b.dir = tmp / "donchian55"; b.load()
assert b.acc.pos.sym == "Y" and len(b.acc.trades) == 1
assert (tmp / "donchian55" / "trades.csv").read_text(encoding="utf-8").count("\n") == 2
print("OK 7: Konto/Trades/Equity speichern und laden, Bericht")

assert "app.trading212_client" not in sys.modules
print("ALLE SIM-TESTS BESTANDEN")
