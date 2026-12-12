"""Tages-Backtest der Swing-Pullback-Strategie mit den Regeln der Bot-Engine.
Aufruf: python3 backtest.py <bot_dir> <db> [key=value ...]   (Overrides fuer settings, plus equity=, maxpos=, markets=EU,US)
Annahmen: Signal nach Tagesschluss, Einstieg am Folgetag bei Ausbruch ueber den Trigger, Stops/Trail mit Tageskerzen
(pessimistisch: Stop-Update erst zum Folgetag), Trend-Exit zum Folge-Open, Kosten = Slippage + FX-Gebuehr (US).
"""
import sys, json, sqlite3, math
import numpy as np, pandas as pd

bot, dbp = sys.argv[1], sys.argv[2]
sys.path.insert(0, bot)
from app.indicators import add_swing_indicators
from app.strategy.swing_pullback import SwingPullbackStrategy

S = json.load(open(f"{bot}/settings.json"))
# Abweichungen dieses Rechners (nicht im Repo) gelten auch im Backtest, wie im Bot.
try:
    S.update(json.load(open(f"{bot}/settings.local.json")))
except FileNotFoundError:
    pass
opts = {"equity": 87.0, "maxpos": 1, "markets": "EU,US", "step": 0.01, "slip": 0.05, "start": "2017-06-01", "verbose": 0}
for a in sys.argv[3:]:
    k, v = a.split("=", 1)
    if k in opts:
        opts[k] = type(opts[k])(v) if not isinstance(opts[k], str) else v
    else:
        try: S[k] = json.loads(v)
        except Exception: S[k] = v
markets = opts["markets"].split(",")
wl = {e["yf_symbol"]: e.get("market", "EU") for e in json.load(open(f"{bot}/watchlist.json"))}

con = sqlite3.connect(dbp)
raw = pd.read_sql("select symbol, ts, open, high, low, close, volume from bars where interval='1d' order by ts", con)
data = {}
for sym, g in raw.groupby("symbol"):
    g = g.copy()
    g.index = pd.to_datetime(g["ts"], unit="s", utc=True).dt.tz_localize(None).dt.normalize()
    g = g[~g.index.duplicated(keep="last")][["open", "high", "low", "close", "volume"]]
    data[sym] = g

ind = {s: add_swing_indicators(data[s], S) for s in wl if s in data and wl[s] in markets}
idx_sym = S["swing_index_symbols"]
strat = SwingPullbackStrategy(S) if True else None

# Relative Staerke je Markt und Tag (Perzentil wie bisect_left in der Engine)
rank = {}
for m in markets:
    cols = {s: ind[s]["ret_lb"] for s in ind if wl[s] == m}
    if not cols: continue
    w = pd.DataFrame(cols)
    n = w.notna().sum(axis=1)
    r = w.rank(axis=1, method="min") - 1
    pct = r.div((n - 1).where(n > 1), axis=0) * 100
    pct[n == 1] = 100.0
    rank[m] = pct

regime = {}
n_sma = int(S.get("swing_index_sma", 50))
for m in markets:
    c = data[idx_sym[m]]["close"]
    sma = c.rolling(n_sma).mean()
    regime[m] = ((c > sma) & (sma > sma.shift(5))) if S.get("swing_market_filter_enabled", True) else pd.Series(True, index=c.index)

dates = sorted(set().union(*[set(df.index) for df in ind.values()]))
dates = [d for d in dates if d >= pd.Timestamp(opts["start"])]

equity = cash = float(opts["equity"])
start_eq = equity
maxpos = int(opts["maxpos"])
risk_pct = float(S["swing_risk_per_trade_pct"]); cap_pct = float(S["swing_max_position_pct"])
slip = opts["slip"] / 100; fx = S["fx_fee_pct"] / 100
be_r = S["swing_breakeven_r"]; be_buf = S["swing_breakeven_buffer_pct"] / 100
trail_atr = S["swing_trail_atr"]; tp_cap = S["swing_tp_r_cap"]
cool = S["swing_reentry_cooldown_days"]; top_pct = S["swing_rs_top_pct"]
min_adr_m = S.get("swing_min_adr_pct_by_market") or {}
chase = S["swing_max_chase_atr"]; fee_ratio = S["swing_min_stop_fee_ratio"]
step = float(opts["step"])

pos = {}       # sym -> dict
cands = []     # Kandidaten fuer den Folgetag
last_exit = {}
trades = []
eq_curve = []

def cost_side(m): return slip + (fx if m == "US" else 0.0)

def close_pos(sym, d, px, why):
    global cash
    p = pos.pop(sym)
    m = wl[sym]
    proceeds = p["qty"] * px * (1 - cost_side(m))
    cash += proceeds
    pnl = proceeds - p["cost"]
    r = (px - p["entry"]) / p["risk"] if p["risk"] > 0 else 0
    trades.append(dict(sym=sym, mkt=m, entry_date=p["date"], exit_date=d, entry=p["entry"], exit=px, qty=p["qty"], pnl=pnl,
                       r=r, days=(d - p["date"]).days, why=why, risk_eur=p["risk_eur"]))
    last_exit[sym] = d

def manage(sym, d, bar, entering=False):
    """Verwaltet eine offene Position an Tag d. Gibt True zurueck, wenn geschlossen."""
    p = pos[sym]
    o, h, l, c = bar["open"], bar["high"], bar["low"], bar["close"]
    if not entering:
        if p["flag_exit"]:
            close_pos(sym, d, o, "Trend-Exit (EMA10)"); return True
        if o <= p["stop"]:
            close_pos(sym, d, o, "Stop (Gap)"); return True
    if l <= p["stop"]:
        close_pos(sym, d, p["stop"], "Stop"); return True
    if h >= p["tp"]:
        close_pos(sym, d, p["tp"], "Ziel-Cap"); return True
    p["hi"] = max(p["hi"], h)
    ns = p["stop"]
    if be_r > 0 and h >= p["entry"] + be_r * p["risk"]:
        ns = max(ns, p["entry"] * (1 + be_buf))
    if trail_atr > 0 and p["atr"] > 0:
        ns = max(ns, p["hi"] - trail_atr * p["atr"])
    p["stop"] = ns   # gilt erst ab morgen (pessimistisch)
    row = ind[sym].loc[d] if d in ind[sym].index else None
    if row is not None and c < row["ema_trail"]:
        p["flag_exit"] = True
    return False

for d in dates:
    # 1) Bestehende Positionen
    for sym in list(pos):
        if d in ind[sym].index and pos[sym]["date"] < d:
            manage(sym, d, ind[sym].loc[d])
    # 2) Einstiege aus den Signalen von gestern
    for rk, sym, setup in sorted(cands, key=lambda x: -x[0]):
        if len(pos) >= maxpos: break
        if sym in pos or d not in ind[sym].index: continue
        b = ind[sym].loc[d]
        if b["high"] < setup.trigger: continue
        entry = max(b["open"], setup.trigger)
        if entry > setup.trigger + chase * setup.atr: continue
        if entry <= setup.stop: continue
        stop_pct = (entry - setup.stop) / entry * 100
        fee_pct = (2 * S["fx_fee_pct"]) if wl[sym] == "US" else 0.0
        if fee_pct > 0 and stop_pct < fee_pct * fee_ratio: continue
        eq_now = cash + sum(p["qty"] * p["last"] for p in pos.values())
        worst = entry * (1 + S["swing_entry_limit_buffer_pct"] / 100)
        raw_q = eq_now * risk_pct / 100 / max(worst - setup.stop, 1e-4)
        q = min(raw_q, cash * 0.99 / worst, eq_now * cap_pct / 100 / worst)
        q = math.floor(q / step + 1e-9) * step
        if q <= 0 or q * entry < S["swing_min_order_value"]: continue
        fill = entry * (1 + cost_side(wl[sym]))
        cost = q * fill
        cash -= cost
        risk = entry - setup.stop
        pos[sym] = dict(date=d, entry=entry, qty=q, stop=setup.stop, risk=risk, atr=setup.atr, hi=entry,
                        tp=entry + tp_cap * risk, flag_exit=False, cost=cost, last=entry, risk_eur=q * risk)
        manage(sym, d, b, entering=True)
    cands = []
    for sym in pos:
        if d in ind[sym].index: pos[sym]["last"] = ind[sym].loc[d]["close"]
    eq = cash + sum(p["qty"] * p["last"] for p in pos.values())
    eq_curve.append((d, eq))
    # 3) Neue Signale nach Tagesschluss
    if len(pos) >= maxpos: continue
    for sym, df in ind.items():
        if sym in pos or d not in df.index: continue
        m = wl[sym]
        i = df.index.get_loc(d)
        if i < 60: continue
        row = df.iloc[i]
        if not (row["close"] > row["sma_trend"] and row["ema_m"] > row["sma_trend"]): continue
        if not regime[m].get(d, False): continue
        if sym in last_exit and (d - last_exit[sym]).days < cool: continue
        pr = rank[m].at[d, sym] if d in rank[m].index else np.nan
        if not (pr == pr) or pr < 100 - top_pct or not (row["ret_lb"] > 0): continue
        if m in min_adr_m and row["adr_pct"] < float(min_adr_m[m]): continue
        setup = strat.evaluate(df.iloc[: i + 1])
        if setup.armed: cands.append((pr, sym, setup))

# offene Positionen am Ende mit Schlusskurs bewerten
final_eq = eq_curve[-1][1]
open_left = list(pos)
t = pd.DataFrame(trades)
ec = pd.Series(dict(eq_curve))
dd = (ec / ec.cummax() - 1).min() * 100

def summ(t, label):
    if t.empty: return f"{label}: keine Trades"
    w = t[t.pnl > 0]; l = t[t.pnl <= 0]
    pf = w.pnl.sum() / abs(l.pnl.sum()) if len(l) and l.pnl.sum() != 0 else float("inf")
    return (f"{label}: {len(t)} Trades | Treffer {len(w)/len(t)*100:.0f}% | Ø Gewinn {w.r.mean() if len(w) else 0:+.2f}R, Ø Verlust {l.r.mean() if len(l) else 0:+.2f}R"
            f" | Erwartung {t.r.mean():+.2f}R/Trade | Profit-Faktor {pf:.2f} | Summe {t.pnl.sum():+.2f} EUR | Ø Haltedauer {t.days.mean():.0f} Tage")

print(f"Konto {start_eq:.0f} -> {final_eq:.2f} EUR ({(final_eq/start_eq-1)*100:+.1f}%), Max-Drawdown {dd:.1f}%, offen am Ende: {open_left}")
print(summ(t, "Gesamt"))
if not t.empty:
    t["year"] = pd.to_datetime(t.exit_date).dt.year
    hold = pd.Timestamp("2025-11-24")
    print(summ(t[pd.to_datetime(t.exit_date) < hold], "bis 11/2025 "))
    print(summ(t[pd.to_datetime(t.exit_date) >= hold], "letzte 12 Mon"))
    for m in markets: print(summ(t[t.mkt == m], f"Markt {m}"))
    print("Pro Jahr (Summe EUR / Trades):", {int(y): (round(g.pnl.sum(), 2), len(g)) for y, g in t.groupby("year")})
    print("Ausstiegsgründe:", t.why.value_counts().to_dict())
    if opts["verbose"]: print(t.tail(15).to_string())
# Vergleich: Buy&Hold DAX im selben Zeitraum
c = data[idx_sym["EU"]]["close"]; c = c[c.index >= pd.Timestamp(opts["start"])]
print(f"Vergleich DAX Buy&Hold: {(c.iloc[-1]/c.iloc[0]-1)*100:+.0f}%  | Strategie {(final_eq/start_eq-1)*100:+.0f}%")
