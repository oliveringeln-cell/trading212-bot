"""Momentum-Rotation (Dual Momentum) auf Tageskerzen. Monatlicher Wechsel, Ausfuehrung zum naechsten Open.
Aufruf: python3 rotation.py <bot_dir> <db> [n=3] [lb=126] [skip=21] [regime=1] [univ=all|etf|stocks] [equity=87] [slip=0.05] [start=2017-06-01]
Regeln (vorab festgelegt): Rang nach Rendite ueber lb Tage ohne die letzten skip Tage; nur Werte mit Rendite > 0 (absolutes Momentum);
Marktfilter: Index des Marktes ueber SMA200, sonst kein Kauf aus diesem Markt (= Cash). Gleichgewichtet, Top n.
"""
import sys, json, sqlite3, math
import numpy as np, pandas as pd

bot, dbp = sys.argv[1], sys.argv[2]
o = {"n": 3, "lb": 126, "skip": 21, "regime": 1, "univ": "all", "equity": 87.0, "slip": 0.05, "start": "2017-06-01", "step": 0.01, "fx": 0.15}
for a in sys.argv[3:]:
    k, v = a.split("=", 1)
    o[k] = type(o[k])(v) if not isinstance(o[k], str) else v
wl = {e["yf_symbol"]: e.get("market", "EU") for e in json.load(open(f"{bot}/watchlist.json"))}
ETFS = {"EXS1.DE": "EU", "EUNL.DE": "EU", "VUSA.DE": "EU", "SXR8.DE": "EU"}
IDX = {"EU": "^GDAXI", "US": "^GSPC"}

con = sqlite3.connect(dbp)
raw = pd.read_sql("select symbol, ts, open, close from bars where interval='1d'", con)
raw["d"] = pd.to_datetime(raw["ts"], unit="s", utc=True).dt.tz_localize(None).dt.normalize()
raw = raw.drop_duplicates(["symbol", "d"], keep="last")
close = raw.pivot(index="d", columns="symbol", values="close").sort_index()
opn = raw.pivot(index="d", columns="symbol", values="open").sort_index()
cal = close[IDX["EU"]].dropna().index
close, opn = close.reindex(cal).ffill(limit=5), opn.reindex(cal).ffill(limit=5)

mk = {**{s: m for s, m in wl.items()}, **ETFS}
if o["univ"] == "etf": tradable = list(ETFS)
elif o["univ"] == "stocks": tradable = [s for s in wl if s in close.columns]
elif o["univ"].startswith("list:"): tradable = o["univ"][5:].split(",")
else: tradable = [s for s in mk if s in close.columns]
tradable = [s for s in tradable if s in close.columns]

lb, sk = int(o["lb"]), int(o["skip"])
mom = close.shift(sk) / close.shift(lb) - 1
sma200 = {m: close[IDX[m]].rolling(200).mean() for m in IDX}
reg = {m: (close[IDX[m]] > sma200[m]) if o["regime"] else pd.Series(True, index=cal) for m in IDX}

start = pd.Timestamp(o["start"])
months = pd.Series(cal, index=cal).groupby([cal.year, cal.month]).last().values  # letzter Handelstag je Monat
reb = [d for d in months if d >= start]
cost = lambda s: o["slip"] / 100 + (o["fx"] / 100 if mk[s] == "US" else 0.0)

cash = float(o["equity"]); hold = {}; trades = 0; eq = []; ev = []
pos_i = {d: i for i, d in enumerate(cal)}
rebset = set(reb)
for i, d in enumerate(cal):
    if d < start: continue
    # Ausfuehrung der gestrigen Entscheidung zum heutigen Open
    if i > 0 and cal[i - 1] in rebset:
        sig = cal[i - 1]
        cand = []
        for s in tradable:
            r = mom.at[sig, s]
            if r == r and r > 0 and reg[mk[s]].get(sig, False): cand.append((r, s))
        target = [s for _, s in sorted(cand, reverse=True)[: int(o["n"])]]
        # verkaufen
        for s in list(hold):
            if s not in target:
                px = opn.at[d, s]
                cash += hold.pop(s) * px * (1 - cost(s)); trades += 1
        # kaufen (Gleichgewicht ueber freie Plaetze)
        equity = cash + sum(q * opn.at[d, s] for s, q in hold.items())
        for s in target:
            if s in hold: continue
            px = opn.at[d, s]
            budget = min(cash * 0.99, equity / max(int(o["n"]), 1))
            q = math.floor(budget / (px * (1 + cost(s))) / o["step"]) * o["step"]
            if q * px < 2: continue
            cash -= q * px * (1 + cost(s)); hold[s] = q; trades += 1
        ev.append((d, list(hold)))
    eq.append((d, cash + sum(q * close.at[d, s] for s, q in hold.items())))

ec = pd.Series(dict(eq))
yrs = (ec.index[-1] - ec.index[0]).days / 365.25
cagr = ((ec.iloc[-1] / ec.iloc[0]) ** (1 / yrs) - 1) * 100
dd = (ec / ec.cummax() - 1).min() * 100
def bh(sym):
    c = close[sym][close.index >= start]; return (c.iloc[-1] / c.iloc[0] - 1) * 100, ((c.iloc[-1] / c.iloc[0]) ** (1 / yrs) - 1) * 100, (c / c.cummax() - 1).min() * 100
print(f"[{o['univ']} n={o['n']} lb={lb} skip={sk} regime={o['regime']}] Konto {ec.iloc[0]:.0f} -> {ec.iloc[-1]:.2f} EUR ({(ec.iloc[-1]/ec.iloc[0]-1)*100:+.0f}%), p.a. {cagr:+.1f}%, Max-DD {dd:.0f}%, Käufe/Verkäufe {trades}")
yr = ec.groupby(ec.index.year).last(); prev = ec.iloc[0]; out = {}
for y, v in yr.items(): out[int(y)] = round((v / prev - 1) * 100); prev = v
print("Pro Jahr %:", out)
h = ec[ec.index >= pd.Timestamp("2025-11-24")]
print(f"Letzte 12 Mon: {(h.iloc[-1]/h.iloc[0]-1)*100:+.1f}% | 2017-2021: {(ec[:'2021-12-31'].iloc[-1]/ec.iloc[0]-1)*100:+.0f}% | 2022-2026: {(ec.iloc[-1]/ec[:'2021-12-31'].iloc[-1]-1)*100:+.0f}%")
for s, n in (("^GDAXI", "DAX"), ("^GSPC", "S&P500"), ("EUNL.DE", "MSCI World ETF")):
    t, c_, d_ = bh(s); print(f"  Buy&Hold {n}: {t:+.0f}% (p.a. {c_:+.1f}%, Max-DD {d_:.0f}%)")
print("Letzte Auswahl:", ev[-3:] if ev else "-")
