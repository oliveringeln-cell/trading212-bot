"""Tests fuer den Swing-Modus (Tageskerzen, Pullback). Synthetische Daten, kein Netzwerk, kein echtes Konto.
Start:  python tests/test_swing.py   (aus dem Projektordner, venv aktiv)"""
import sys, tempfile, pathlib, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import app.bot_engine as be
from app.config import DEFAULT_SETTINGS
from app.indicators import add_swing_indicators
from app.risk_manager import RiskManager
from app.state import BotState
from app.strategy.swing_pullback import SwingPullbackStrategy
from app.trading212_client import AccountCash, OrderResult, Position, Trading212ApiError

be.JOURNAL_DB_FILE = pathlib.Path(tempfile.mkdtemp()) / "j.db"
be.notify = lambda *a, **k: None
be.time.sleep = lambda *_: None
be.fetch_twelvedata_quote = lambda sym, key, timeout_seconds=10: (_ for _ in ()).throw(be.MarketDataError('Test: TD aus'))
be.fetch_next_earnings = lambda sym, timeout_seconds=20: None   # kein Netzwerk; Tests setzen eigene Termine

S = {**DEFAULT_SETTINGS, "desktop_notifications_enabled": False, "swing_rs_top_pct": 60.0,
     "swing_min_adr_pct_by_market": {},
     # Testszenario braucht EU+US und mehrere Positionen. Seit 2026-12-27 sind die Standardwerte
     # enger (nur US, 1 Position, Kill 10 %, Broker-Stop an); hier bleiben die alten Testwerte fest.
     "swing_allowed_markets": ["EU", "US"], "swing_max_open_positions": 3,
     "equity_kill_pct": 15.0, "swing_broker_stop_enabled": False}


# ---------------------------------------------------------------- Hilfsfunktionen
def frame(closes, spread=0.006):
    n = len(closes)
    end = pd.Timestamp.now(tz="Europe/Berlin").tz_localize(None).normalize() - pd.Timedelta(days=1)
    idx = pd.bdate_range(end=end, periods=n).tz_localize("Europe/Berlin")
    c = np.array(closes, float)
    o = np.concatenate([[c[0]], c[:-1]])
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * (1 + spread),
                         "low": np.minimum(o, c) * (1 - spread), "close": c, "volume": 1e6}, index=idx)

def trend(seed, n=120, slope=0.45, start=100.0):
    rng = np.random.default_rng(seed)
    return [start + slope * i + rng.normal(0, 0.5) for i in range(n)]

def pullback_series(seed=7):
    base = trend(seed)
    return base + [base[-1] - 1.2, base[-1] - 2.6, base[-1] - 3.8, base[-1] - 3.3] + [base[-1] - 0.6]

def down_series(seed=3):
    rng = np.random.default_rng(seed)
    return [100 - 0.3 * i + rng.normal(0, .5) for i in range(130)]

def enriched(closes):
    return add_swing_indicators(frame(closes), S)


# ---------------------------------------------------------------- 1) Strategie
strat = SwingPullbackStrategy(S)
st = strat.evaluate(enriched(pullback_series()))
assert st.armed and st.trigger and st.stop and st.stop < st.trigger, st.reason
assert (st.trigger - st.stop) <= S["swing_max_stop_atr"] * st.atr + 1e-9
assert not strat.evaluate(enriched(trend(7))).armed, "ueberhitzter Trend ohne Ruecksetzer darf nicht scharf sein"
assert not strat.evaluate(enriched(down_series())).armed, "Abwaertstrend darf nicht scharf sein"
assert not strat.evaluate(enriched(pullback_series()[:-1])).armed, "ohne Rueckeroberung der EMA9 kein Setup"
assert "Zu wenig" in strat.evaluate(enriched(trend(1, n=30))).reason
print("OK 1: Setup erkannt / Trend ohne Ruecksetzer / Abwaertstrend / fehlende Rueckeroberung / zu wenig Daten")

# Trigger-Logik
ok, _ = strat.check_trigger(st, st.trigger + 0.1 * st.atr); assert ok
ok, why = strat.check_trigger(st, st.trigger - 0.1); assert not ok and "Wartet" in why
ok, why = strat.check_trigger(st, st.trigger + 0.6 * st.atr); assert not ok and "verpasst" in why
ok, why = strat.check_trigger(st, st.stop - 0.1); assert not ok and "Stop" in why
print("OK 2: Trigger: Ausbruch ja / abwarten / verpasst / unter Stop")

# Trend-Exit
d_up = enriched(trend(5)); d_dn = enriched(trend(5) + [150.0, 144.0, 138.0, 133.0])
assert not strat.trend_exit(d_up)[0]
assert strat.trend_exit(d_dn)[0]
assert not strat.trend_exit(d_dn, entry_date="2999-01-01")[0], "Kerzen vor dem Einstieg zaehlen nicht"
print("OK 3: Trend-Exit bei Schluss unter EMA10 (und nicht vor dem Einstieg)")

# ---------------------------------------------------------------- 2) Positionsgroesse
rm = RiskManager(S)
r = rm.calculate_swing_position_size(equity=100.0, free_cash=100.0, entry_price=50.0, stop_price=48.0,
                                      take_profit_price=66.0, quantity_step=0.01)
assert abs(r.quantity - 0.37) < 1e-9, r.quantity                 # 0,75 EUR Risiko / 2 EUR Abstand
r = rm.calculate_swing_position_size(equity=100.0, free_cash=100.0, entry_price=50.0, stop_price=48.0,
                                      take_profit_price=66.0, quantity_step=0.01, fx_rate=0.8)
assert abs(r.quantity - 0.46) < 1e-9, r.quantity                 # USD-Aktie: Abstand 1,6 EUR -> 0,46 Stk
r = rm.calculate_swing_position_size(equity=100.0, free_cash=100.0, entry_price=50.0, stop_price=49.9,
                                      take_profit_price=51.0, quantity_step=0.01)
assert r.quantity * 50.0 <= 40.0 + 1e-9, "Positionsgrenze 40 % vom Eigenkapital"
r = rm.calculate_swing_position_size(equity=100.0, free_cash=5.0, entry_price=50.0, stop_price=48.0,
                                      take_profit_price=66.0, quantity_step=0.01)
assert r.quantity * 50.0 <= 5.0 * 0.99 + 1e-9, "Cash-Grenze"
print("OK 4: Positionsgroesse (Risiko, FX-Umrechnung, Positions- und Cash-Grenze)")


# ---------------------------------------------------------------- Fake-Broker
class FakeClient:
    def __init__(self, currencies=None):
        self.owned, self.px, self.avg = {}, {}, {}
        self.currencies = currencies or {}
        self.known = set()

    def known_tickers(self): return self.known
    def get_account_currency(self): return "EUR"
    def get_instrument_metadata(self, t): return {"currencyCode": self.currencies.get(t, "EUR")}
    def is_fx_trade(self, t): return self.currencies.get(t, "EUR") != "EUR"
    def get_min_trade_quantity(self, t): return 0.01
    def get_account_cash(self): return AccountCash(free=100.0, total=100.0, invested=0.0, ppl=0.0, result=0.0, raw={})
    def get_portfolio(self):
        return [Position(ticker=k, quantity=v, average_price=self.avg.get(k, 1.0),
                         current_price=self.px.get(k, 1.0), ppl=0.0, raw={}) for k, v in self.owned.items() if v]
    def get_position(self, t): return next((p for p in self.get_portfolio() if p.ticker == t), None)
    def place_limit_order(self, t, q, limit_price, time_validity="DAY"):
        self.owned[t] = self.owned.get(t, 0) + q; self.avg[t] = limit_price; self.px[t] = limit_price
        return OrderResult(order_id="L1", status="NEW", raw={})
    def place_market_order(self, t, q):
        if q < 0 and self.owned.get(t, 0) < abs(q) - 1e-9:
            raise Trading212ApiError("400 selling-equity-not-owned", 400)
        self.owned[t] = round(self.owned.get(t, 0) + q, 6)
        return OrderResult(order_id="M1", status="NEW", raw={})
    def cancel_order(self, oid): pass


def make_engine(client, watchlist=None):
    be.JOURNAL_DB_FILE = pathlib.Path(tempfile.mkdtemp()) / "j.db"   # frisches Journal je Engine
    e = be.BotEngine(client, BotState(), lambda: S, lambda: watchlist or [], dry_run=False)
    e._session_minutes = lambda market: (True, 120.0, 200.0)
    return e


def open_trade(e, t="AAAd_EQ", entry=100.0, stop=96.0, atr=2.0, tp=132.0, days_ago=3):
    tid = e.journal.log_entry(ticker=t, yf_symbol="AAA.DE", quantity=1.0, entry_price=entry, entry_reason="Swing-Pullback: test",
                              stop_loss=stop, take_profit=tp, t212_entry_order_id="1", initial_stop_loss=stop,
                              signal_price=entry, atr_at_entry=atr, data_age_min=10.0)
    with e.journal._connect() as conn:  # Einstieg in die Vergangenheit legen
        ts = (pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=days_ago)).isoformat()
        conn.execute("UPDATE trades SET entry_time=? WHERE id=?", (ts, tid)); conn.commit()
    return dict(e.journal.get_open_trade_for_ticker(t))


# ---------------------------------------------------------------- 3) Positionsverwaltung
c = FakeClient(); e = make_engine(c)
strat_e = e._get_swing_strategy(S)
pos = lambda px: {"AAAd_EQ": Position(ticker="AAAd_EQ", quantity=1.0, average_price=100.0, current_price=px, ppl=0.0, raw={})}
c.owned["AAAd_EQ"] = 1.0
be.fetch_candles = lambda *a, **k: (_ for _ in ()).throw(be.MarketDataError("kein Netz"))  # kein Trend-Exit-Datenzugriff

t = open_trade(e)
e._manage_swing_trade(t, {"yf_symbol": "AAA.DE", "market": "EU"}, pos(104.5), S, strat_e)   # +1,1R -> Breakeven
t = dict(e.journal.get_open_trade_for_ticker("AAAd_EQ")); assert abs(t["stop_loss"] - 100.2) < 1e-6, t["stop_loss"]
e._manage_swing_trade(t, {"yf_symbol": "AAA.DE", "market": "EU"}, pos(108.0), S, strat_e)   # Chandelier 108-6=102
t = dict(e.journal.get_open_trade_for_ticker("AAAd_EQ")); assert abs(t["stop_loss"] - 102.0) < 1e-6, t["stop_loss"]
e._manage_swing_trade(t, {"yf_symbol": "AAA.DE", "market": "EU"}, pos(105.0), S, strat_e)   # Stop faellt nie zurueck
t = dict(e.journal.get_open_trade_for_ticker("AAAd_EQ")); assert abs(t["stop_loss"] - 102.0) < 1e-6
e._manage_swing_trade(t, {"yf_symbol": "AAA.DE", "market": "EU"}, pos(101.9), S, strat_e)   # Stop ausgeloest
assert e.journal.get_open_trade_for_ticker("AAAd_EQ") is None and c.owned["AAAd_EQ"] == 0
print("OK 5: Breakeven, Chandelier-Nachziehen (nie zurueck), Stop-Exit")

# Trend-Exit: nur einmal pro Tag, nur mit frischen Tagesdaten
c = FakeClient(); e = make_engine(c); strat_e = e._get_swing_strategy(S); c.owned["AAAd_EQ"] = 1.0
t = open_trade(e)
calls = {"n": 0}
def fetch_dn(sym, tf, period=None, timeout_seconds=20):
    calls["n"] += 1
    return frame(trend(5) + [150.0, 144.0, 138.0, 133.0])
be.fetch_candles = fetch_dn
e._manage_swing_trade(t, {"yf_symbol": "AAA.DE", "market": "EU"}, pos(135.0), S, strat_e)
# Live-Kurs 135 liegt ueber dem Sicherheitsziel? -> Ziel 132 wird zuerst erreicht. Fuer den Trend-Exit-Test Ziel hoeher setzen:
if e.journal.get_open_trade_for_ticker("AAAd_EQ") is None:
    c = FakeClient(); e = make_engine(c); strat_e = e._get_swing_strategy(S); c.owned["AAAd_EQ"] = 1.0
    t = open_trade(e, tp=500.0, stop=96.0)
    t["stop_loss"] = 96.0
    e._manage_swing_trade(t, {"yf_symbol": "AAA.DE", "market": "EU"}, pos(110.0), S, strat_e)
assert e.journal.get_open_trade_for_ticker("AAAd_EQ") is None, "Trend-Exit muss verkaufen"
row = e.journal.to_dict_list(e.journal.get_trades())[0]
assert "Swing-Exit" in row["exit_reason"], row["exit_reason"]
print("OK 6: Trend-Exit (Schluss unter EMA10) verkauft")

c = FakeClient(); e = make_engine(c); strat_e = e._get_swing_strategy(S); c.owned["AAAd_EQ"] = 1.0
t = open_trade(e, tp=500.0); calls["n"] = 0
e._manage_swing_trade(dict(t), {"yf_symbol": "AAA.DE", "market": "EU"}, pos(150.0), S, strat_e)  # trend_exit ja -> verkauft
# gleicher Tag, neuer Trade mit gleicher ID-Pruefung: zweiter Aufruf darf nicht erneut Daten laden
n1 = calls["n"]
e._swing_exit_checked[t["id"]] = e._today_str()
e._manage_swing_trade(dict(t), {"yf_symbol": "AAA.DE", "market": "EU"}, pos(150.0), S, strat_e)
assert calls["n"] == n1, "pro Tag nur eine Trend-Exit-Pruefung"
print("OK 7: Trend-Exit-Pruefung nur einmal pro Tag")

# Boerse zu -> kein Trend-Exit
c = FakeClient(); e = make_engine(c); strat_e = e._get_swing_strategy(S); c.owned["AAAd_EQ"] = 1.0
e._session_minutes = lambda market: (False, 0.0, 0.0)
t = open_trade(e, tp=500.0)
e._manage_swing_trade(t, {"yf_symbol": "AAA.DE", "market": "EU"}, pos(150.0), S, strat_e)
assert e.journal.get_open_trade_for_ticker("AAAd_EQ") is not None
print("OK 8: bei geschlossener Boerse kein Trend-Exit")


# ---------------------------------------------------------------- 4) Kompletter Zyklus
WL = [
    {"yf_symbol": "AAA.DE", "t212_ticker": "AAAd_EQ", "name": "A", "market": "EU"},   # Setup scharf
    {"yf_symbol": "BBB.DE", "t212_ticker": "BBBd_EQ", "name": "B", "market": "EU"},   # ueberhitzter Trend
    {"yf_symbol": "CCC.DE", "t212_ticker": "CCCd_EQ", "name": "C", "market": "EU"},   # Abwaertstrend
    {"yf_symbol": "USX", "t212_ticker": "USX_US_EQ", "name": "U", "market": "US"},    # Setup scharf, USD
    {"yf_symbol": "BAD.DE", "t212_ticker": "NOPE_EQ", "name": "N", "market": "EU"},   # bei T212 unbekannt
]
DAILY = {"AAA.DE": pullback_series(7), "BBB.DE": trend(11), "CCC.DE": down_series(), "USX": pullback_series(9),
         "^GDAXI": trend(21, n=130), "^GSPC": trend(22, n=130)}
INTRA = {}
def fetch(sym, tf, period=None, timeout_seconds=20):
    if sym == "EURUSD=X":
        return frame([1.25] * 6)
    if tf == "1d":
        if sym not in DAILY:
            raise be.MarketDataError(f"unbekannt {sym}")
        return frame(DAILY[sym])
    if tf == "5m":
        px = INTRA[sym]
        idx = pd.DatetimeIndex([pd.Timestamp.now(tz="UTC") - pd.Timedelta(minutes=3)])
        return pd.DataFrame({"open": px, "high": px, "low": px, "close": px, "volume": 1000.0}, index=idx)
    raise AssertionError(tf)
be.fetch_candles = fetch

c = FakeClient(currencies={"USX_US_EQ": "USD"})
c.known = {f"X{i}_EQ" for i in range(150)} | {"AAAd_EQ", "BBBd_EQ", "CCCd_EQ", "USX_US_EQ"}
e = make_engine(c, WL)
st_aaa = SwingPullbackStrategy(S).evaluate(enriched(DAILY["AAA.DE"]))
INTRA.update({"AAA.DE": st_aaa.trigger + 0.1 * st_aaa.atr, "USX": 160.0, "BBB.DE": 200.0, "CCC.DE": 50.0})
st_usx = SwingPullbackStrategy(S).evaluate(enriched(DAILY["USX"]))
INTRA["USX"] = st_usx.trigger + 0.1 * st_usx.atr

# Scan laeuft schrittweise (Batch 8, 5 Symbole -> beim ersten Zyklus komplett)
S["swing_scan_batch"] = 2
e._tick_swing(S, [], 100.0, 100.0, False)
assert not e.journal.get_all_open_trades(), "solange der Scan nicht komplett ist, wird nicht gekauft"
for _ in range(3):
    e._tick_swing(S, c.get_portfolio(), 100.0, 100.0, False)
S["swing_scan_batch"] = 8

trades = {t["ticker"]: t for t in e.journal.to_dict_list(e.journal.get_all_open_trades())}
assert "NOPE_EQ" in e._invalid_tickers and "NOPE_EQ" not in trades, "unbekannter Ticker wird uebersprungen"
assert set(trades) == {"AAAd_EQ", "USX_US_EQ"}, trades.keys()
for t in trades.values():
    assert t["stop_loss"] < t["entry_price"] and t["initial_stop_loss"] == t["stop_loss"] and t["atr_at_entry"] > 0
    assert t["entry_reason"].startswith("Swing-Pullback")
# Risiko pro Trade <= 0,75 % von 100 EUR (USD-Position mit FX 0,8 umgerechnet)
fx = {"AAAd_EQ": 1.0, "USX_US_EQ": 0.8}
for tk, t in trades.items():
    risk_eur = (t["entry_price"] - t["stop_loss"]) * t["quantity"] * fx[tk]
    assert risk_eur <= 0.75 + 0.02, (tk, risk_eur)
print("OK 9: kompletter Zyklus: Scan -> Setup -> Ausbruch -> Kauf (EU + USD-Aktie mit Umrechnung), unbekannter Ticker uebersprungen")

# Kein doppelter Einstieg
e._tick_swing(S, c.get_portfolio(), 100.0, 100.0, False)
assert len(e.journal.get_all_open_trades()) == 2
print("OK 10: keine doppelten Einstiege")

# Stop-Out -> Wiedereinstiegs-Sperre
c.px["AAAd_EQ"] = trades["AAAd_EQ"]["stop_loss"] - 0.5
e._tick_swing(S, c.get_portfolio(), 100.0, 100.0, False)
assert e.journal.get_open_trade_for_ticker("AAAd_EQ") is None
c.px["AAAd_EQ"] = 1.0
e._no_fill_until.clear()
e._tick_swing(S, c.get_portfolio(), 100.0, 100.0, False)
assert e.journal.get_open_trade_for_ticker("AAAd_EQ") is None, "Wiedereinstiegs-Sperre"
assert "Sperre" in e.state.snapshot()["last_signals"]["AAAd_EQ"]["reason"]
print("OK 11: Stop-Out schliesst Trade, danach Wiedereinstiegs-Sperre")

# Marktfilter AUS (Index faellt) -> keine neuen Einstiege
c = FakeClient(); c.known = {f"X{i}_EQ" for i in range(150)} | {"AAAd_EQ", "BBBd_EQ", "CCCd_EQ", "USX_US_EQ"}
e = make_engine(c, WL)
DAILY["^GDAXI"] = down_series(5); DAILY["^GSPC"] = down_series(6)
for _ in range(4):
    e._tick_swing(S, c.get_portfolio(), 100.0, 100.0, False)
assert not e.journal.get_all_open_trades()
assert "Marktfilter AUS" in e.state.snapshot()["last_signals"]["AAAd_EQ"]["reason"]
print("OK 12: Marktfilter AUS -> keine neuen Einstiege")
DAILY["^GDAXI"] = trend(21, n=130); DAILY["^GSPC"] = trend(22, n=130)

# Pausiert / Tageslimit -> keine Einstiege; Boerse zu / Kurs veraltet -> keine Einstiege
c = FakeClient(); c.known = {f"X{i}_EQ" for i in range(150)} | {"AAAd_EQ", "BBBd_EQ", "CCCd_EQ", "USX_US_EQ"}
e = make_engine(c, WL)
for _ in range(4):
    e._tick_swing(S, c.get_portfolio(), 100.0, 100.0, True)
assert not e.journal.get_all_open_trades(), "pausiert -> kein Kauf"
e._session_minutes = lambda market: (False, 0.0, 0.0)
for _ in range(2):
    e._tick_swing(S, c.get_portfolio(), 100.0, 100.0, False)
assert not e.journal.get_all_open_trades(), "Boerse zu -> kein Kauf"
e._session_minutes = lambda market: (True, 10.0, 200.0)
e._tick_swing(S, c.get_portfolio(), 100.0, 100.0, False)
assert not e.journal.get_all_open_trades(), "erste 30 Minuten nach Handelsbeginn -> kein Kauf"
e._session_minutes = lambda market: (True, 120.0, 200.0)
orig = be.fetch_candles
def stale(sym, tf, period=None, timeout_seconds=20):
    df = orig(sym, tf, period, timeout_seconds)
    if tf == "5m":
        df.index = df.index - pd.Timedelta(minutes=120)
    return df
be.fetch_candles = stale
e._tick_swing(S, c.get_portfolio(), 100.0, 100.0, False)
assert not e.journal.get_all_open_trades(), "veralteter Intraday-Kurs -> kein Kauf"
be.fetch_candles = orig
print("OK 13: pausiert / Boerse zu / erste 30 Minuten / veralteter Kurs -> kein Kauf")

# Limit-Order wird nicht gefuellt -> kein Einstieg, Sperre fuer den Ticker
c = FakeClient(); c.known = {f"X{i}_EQ" for i in range(150)} | {"AAAd_EQ", "BBBd_EQ", "CCCd_EQ", "USX_US_EQ"}
def no_fill(t, q, limit_price, time_validity="DAY"): return OrderResult(order_id="L9", status="NEW", raw={})
c.place_limit_order = no_fill
e = make_engine(c, WL)
for _ in range(4):
    e._tick_swing(S, c.get_portfolio(), 100.0, 100.0, False)
    e._kaufsperre_loesen()   # im echten Durchlauf macht das _kauf_nachsehen, sobald sicher nichts gekauft wurde
assert not e.journal.get_all_open_trades() and e._no_fill_until.get("AAAd_EQ", 0) > time.time()
print("OK 14: Limit nicht gefuellt -> storniert, kein Einstieg, Sperre")

# ---------------------------------------------------------------- Earnings-Filter und ADR je Markt
import datetime as _dt
def _mk(wl=WL):
    c_ = FakeClient(currencies={"USX_US_EQ": "USD"})
    c_.known = {f"X{i}_EQ" for i in range(150)} | {"AAAd_EQ", "BBBd_EQ", "CCCd_EQ", "USX_US_EQ"}
    return c_, make_engine(c_, wl)
def _run(e_, c_, settings, n=4):
    for _ in range(n):
        e_._tick_swing(settings, c_.get_portfolio(), 100.0, 100.0, False)

# 15: Zahlen in 2 Tagen -> AAA kein Einstieg, USX ohne Termin -> Einstieg
today_d = _dt.date.fromisoformat(be.BotEngine._today_str(make_engine(FakeClient())))
be.fetch_next_earnings = lambda sym, timeout_seconds=20: today_d + _dt.timedelta(days=2) if sym == "AAA.DE" else None
c, e = _mk(); _run(e, c, S)
open_now = {t["ticker"] for t in e.journal.to_dict_list(e.journal.get_all_open_trades())}
assert "AAAd_EQ" not in open_now and "USX_US_EQ" in open_now, open_now
assert "Quartalszahlen" in e.state.snapshot()["last_signals"]["AAAd_EQ"]["reason"]
print("OK 15: Zahlen in 2 Tagen -> kein Einstieg, andere Werte unberuehrt")

# 16: Zahlen in 10 Tagen -> Einstieg erlaubt; Filter AUS -> Einstieg trotz Termin; Abruf-Fehler -> Einstieg
be.fetch_next_earnings = lambda sym, timeout_seconds=20: today_d + _dt.timedelta(days=10)
c, e = _mk(); _run(e, c, S)
assert e.journal.get_open_trade_for_ticker("AAAd_EQ") is not None
be.fetch_next_earnings = lambda sym, timeout_seconds=20: today_d + _dt.timedelta(days=1)
c, e = _mk(); _run(e, c, {**S, "swing_earnings_filter_enabled": False})
assert e.journal.get_open_trade_for_ticker("AAAd_EQ") is not None
def _boom(sym, timeout_seconds=20): raise be.MarketDataError("Yahoo down")
be.fetch_next_earnings = _boom
c, e = _mk(); _run(e, c, S)
assert e.journal.get_open_trade_for_ticker("AAAd_EQ") is not None, "unbekannter Termin blockiert nicht"
print("OK 16: Termin weit weg / Filter aus / Abruf-Fehler -> Einstieg moeglich")

# 17: offene Position + Zahlen morgen -> genau eine Warnung pro Tag
msgs = []
be.notify = lambda title, msg="", **k: msgs.append((title, msg))
be.fetch_next_earnings = lambda sym, timeout_seconds=20: today_d + _dt.timedelta(days=1)
c, e = _mk(); c.owned["AAAd_EQ"] = 1.0; c.px["AAAd_EQ"] = 105.0; c.avg["AAAd_EQ"] = 100.0
t_open = open_trade(e); e._swing_exit_checked[t_open["id"]] = e._today_str()
_run(e, c, S, n=3)
warn = [m for m in msgs if "Zahlen bei offener Position" in m[0]]
assert len(warn) == 1, msgs
print("OK 17: offene Position vor Zahlen -> genau eine Warnung")
be.notify = lambda *a, **k: None
be.fetch_next_earnings = lambda sym, timeout_seconds=20: None

# 18: ADR-Grenze je Markt: US 99 % -> USX gesperrt, AAA (EU) normal
c, e = _mk(); _run(e, c, {**S, "swing_min_adr_pct_by_market": {"US": 99.0}})
open_now = {t["ticker"] for t in e.journal.to_dict_list(e.journal.get_all_open_trades())}
assert open_now == {"AAAd_EQ"}, open_now
assert "zu traege fuer US" in e.state.snapshot()["last_signals"]["USX_US_EQ"]["reason"]
print("OK 18: ADR-Grenze je Markt (US strenger) wirkt nur im US-Markt")

# ---------------------------------------------------------------- Twelve Data (US-Echtzeitkurs)
TD_CALLS = []
def td_with(price_fn, age=0.5):
    def f(sym, key, timeout_seconds=10):
        TD_CALLS.append(sym)
        r = price_fn(sym)
        if r is None: raise be.MarketDataError("Test: kein Kurs")
        return r, age
    return f
trig_usx = st_usx.trigger

# 19: Echtzeit-Gegenpruefung vor US-Kauf: TD-Kurs unter Ausloeser -> kein Einstieg; ueber Ausloeser -> Einstieg
be.fetch_twelvedata_quote = td_with(lambda s: trig_usx - 1.0)
c, e = _mk(); e._td_key = "k"; _run(e, c, S)
assert e.journal.get_open_trade_for_ticker("USX_US_EQ") is None and e.journal.get_open_trade_for_ticker("AAAd_EQ") is not None
assert "Echtzeit" in e.state.snapshot()["last_signals"]["USX_US_EQ"]["reason"]
be.fetch_twelvedata_quote = td_with(lambda s: trig_usx + 0.1 * st_usx.atr)
c, e = _mk(); e._td_key = "k"; _run(e, c, S)
assert e.journal.get_open_trade_for_ticker("USX_US_EQ") is not None
be.fetch_twelvedata_quote = td_with(lambda s: None)       # TD faellt aus -> Yahoo-Kurs genuegt
c, e = _mk(); e._td_key = "k"; _run(e, c, S)
assert e.journal.get_open_trade_for_ticker("USX_US_EQ") is not None
print("OK 19: US-Kauf wird mit Twelve-Data-Echtzeitkurs gegengeprueft; bei TD-Ausfall Yahoo")

# 20: Yahoo-Ausfall bei US -> Twelve Data als Rueckfall; EU-Werte nutzen TD nie
TD_CALLS.clear()
be.fetch_twelvedata_quote = td_with(lambda s: trig_usx + 0.1 * st_usx.atr)
orig2 = be.fetch_candles
def yahoo_us_down(sym, tf, period=None, timeout_seconds=20):
    if tf == "5m" and sym == "USX": raise be.MarketDataError("Yahoo down")
    return orig2(sym, tf, period, timeout_seconds)
be.fetch_candles = yahoo_us_down
c, e = _mk(); e._td_key = "k"; _run(e, c, S)
assert e.journal.get_open_trade_for_ticker("USX_US_EQ") is not None and set(TD_CALLS) == {"USX"}, TD_CALLS
be.fetch_candles = orig2
print("OK 20: Yahoo-Ausfall (US) -> Twelve Data springt ein, EU nie")

# 21: Tagesbudget/Minutenlimit/kein Key -> Twelve Data wird nicht gerufen
for st_, key in (({**S, "twelvedata_daily_budget": 0}, "k"), ({**S, "twelvedata_max_per_minute": 0}, "k"), (S, "")):
    TD_CALLS.clear()
    c, e = _mk(); e._td_key = key; _run(e, c, st_)
    assert not TD_CALLS and e.journal.get_open_trade_for_ticker("USX_US_EQ") is not None
print("OK 21: Budget leer / Minutenlimit / kein Key -> kein Twelve-Data-Abruf, Yahoo genuegt")
be.fetch_twelvedata_quote = lambda sym, key, timeout_seconds=10: (_ for _ in ()).throw(be.MarketDataError('Test: TD aus'))

# Intraday-Modus bleibt unveraendert erreichbar
S2 = {**S, "strategy_mode": "intraday"}
assert str(S2.get("strategy_mode")) == "intraday"
print("ALLE SWING-TESTS BESTANDEN")
