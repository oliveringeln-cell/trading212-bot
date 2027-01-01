"""Smoke-Test: spielt Kauf, Verkauf (Stop), 'Position beim Broker weg' und Abgleich mit Fake-Broker durch.
Faengt Fehler wie NameError im Verkaufspfad ab, BEVOR der Bot live laeuft.
Start:  python tests/test_engine_paths.py   (aus dem Projektordner, venv aktiv)"""
import sys, tempfile, pathlib, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import app.bot_engine as be
from app.journal import Journal
from app.state import BotState
from app.trading212_client import Trading212ApiError, Position, OrderResult, AccountCash

tmp = pathlib.Path(tempfile.mkdtemp()) / "j.db"
be.JOURNAL_DB_FILE = tmp
be.notify = lambda *a, **k: None
be.time.sleep = lambda *_: None

SETTINGS = {"fx_fee_pct": 0.15, "fee_safety_multiplier": 3.0, "structure_stop_enabled": True,
            "structure_target_rr": 2.0, "desktop_notifications_enabled": False}

class FakeClient:
    server, schluessel = "demo.trading212.com", "test"
    def __init__(self): self.owned = {}; self.fx = False
    def get_account_info(self): return {"id": 1, "currencyCode": "EUR"}
    def get_account_cash(self):
        drin = float(sum(self.owned.values()))
        return AccountCash(free=1000.0, total=1000.0 + drin, invested=drin, ppl=0.0, result=0.0, raw={})
    def is_fx_trade(self, t): return self.fx
    def get_min_trade_quantity(self, t): return 1.0
    def get_portfolio(self): return [Position(ticker=k, quantity=v, average_price=1, current_price=1, ppl=0) for k, v in self.owned.items()] if False else self._pos()
    def _pos(self):
        import inspect
        fields = [f for f in Position.__dataclass_fields__]
        return [Position(**{f: (k if f == "ticker" else v if f == "quantity" else 1.0) for f in fields}) for k, v in self.owned.items()]
    limit_fills = True; limit_rejects = False; cancelled = []
    def get_position(self, t):
        return next((p for p in self._pos() if p.ticker == t), None)
    def place_limit_order(self, t, q, limit_price, time_validity="DAY"):
        if self.limit_rejects: raise Trading212ApiError("400 bad price", 400)
        if self.limit_fills: self.owned[t] = self.owned.get(t, 0) + q
        return OrderResult(order_id="L1", **{f: 0 for f in OrderResult.__dataclass_fields__ if f != "order_id"})
    def cancel_order(self, oid): self.cancelled.append(oid)
    def place_market_order(self, t, q):
        if q < 0 and self.owned.get(t, 0) < abs(q):
            raise Trading212ApiError("400 selling-equity-not-owned", 400)
        self.owned[t] = self.owned.get(t, 0) + q
        return OrderResult(order_id="1", **{f: 0 for f in OrderResult.__dataclass_fields__ if f != "order_id"})

def make():
    c = FakeClient()
    e = be.BotEngine(c, BotState(), lambda: SETTINGS, lambda: [], dry_run=False)
    return c, e

def open_trade(e, ticker="TEST_EQ"):
    tid = e.journal.log_entry(ticker=ticker, yf_symbol="T", quantity=1.0, entry_price=100.0, entry_reason="t",
                              stop_loss=99.0, take_profit=102.0, t212_entry_order_id="1", initial_stop_loss=99.0)
    return dict(e.journal.get_open_trade_for_ticker(ticker))

# 1) normaler Verkauf (nicht-FX und FX)
for fx in (False, True):
    c, e = make(); c.fx = fx; c.owned["TEST_EQ"] = 1.0
    t = open_trade(e)
    e._exit_position(t, "TEST_EQ", 99.0, "Stop-Loss", SETTINGS)
    assert e.journal.get_open_trade_for_ticker("TEST_EQ") is None, "Trade muss geschlossen sein"
    e.journal.get_all_open_trades()
print("OK 1: Verkauf schliesst Journal (fx=False/True)")

# 2) Broker hat Position nicht mehr -> kein Endlos-Fehler, Journal wird geschlossen
c, e = make(); t = open_trade(e)
e._exit_position(t, "TEST_EQ", 99.5, "Stop-Loss", SETTINGS)
assert e.journal.get_open_trade_for_ticker("TEST_EQ") is None
print("OK 2: 'selling-equity-not-owned' -> Journal abgeglichen")

# 3) Abgleich: ohne Beleg erst im 10. Tick (Schutz vor Aussetzern und einem Depot, das hinterherhinkt)
c, e = make(); open_trade(e)
for _ in range(9): e._reconcile_journal(c.get_portfolio(), SETTINGS)
assert e.journal.get_open_trade_for_ticker("TEST_EQ") is not None
e._reconcile_journal(c.get_portfolio(), SETTINGS)
assert e.journal.get_open_trade_for_ticker("TEST_EQ") is None
print("OK 3: Abgleich schliesst verwaiste Trades nach 10 Ticks")

# 4) Abgleich laesst echte Positionen in Ruhe
c, e = make(); c.owned["TEST_EQ"] = 1.0; open_trade(e)
for _ in range(3): e._reconcile_journal(c.get_portfolio(), SETTINGS)
assert e.journal.get_open_trade_for_ticker("TEST_EQ") is not None
print("OK 4: echte Position bleibt offen")

# 5) Journal-Fehler beim Schliessen crasht nichts
c, e = make(); c.owned["TEST_EQ"] = 1.0; t = open_trade(e)
def boom(*a, **k): raise RuntimeError("db locked")
e.journal.log_exit = boom
e._exit_position(t, "TEST_EQ", 99.0, "Stop-Loss", SETTINGS)
print("OK 5: Journal-Fehler wird abgefangen")
# 6) Limit-Kauf: gefuellt
c, e = make(); r = e._buy("TEST_EQ", 2.0, 100.0, {**SETTINGS, "entry_order_type": "limit", "entry_limit_buffer_pct": 0.15, "entry_fill_timeout_seconds": 4})
assert r is not None and r[1] == 2.0 and "Limit" in r[3], r
e._kaufsperre_loesen()   # hier ohne Journal-Eintrag, sonst bliebe die Sperre absichtlich stehen (test_doppelte_orders.py)
print("OK 6: Limit-Kauf gefuellt")

# 7) Limit-Kauf: nicht gefuellt -> storniert, kein Einstieg
c, e = make(); c.limit_fills = False
r = e._buy("TEST_EQ", 2.0, 100.0, {**SETTINGS, "entry_order_type": "limit", "entry_fill_timeout_seconds": 4})
assert r is None and c.cancelled == ["L1"], (r, c.cancelled)
e._kaufsperre_loesen()
print("OK 7: nicht gefuellt -> storniert, kein Einstieg")

# 8) Limit abgelehnt -> Marktorder-Fallback
c, e = make(); c.limit_rejects = True
r = e._buy("TEST_EQ", 2.0, 100.0, {**SETTINGS, "entry_order_type": "limit"})
assert r is not None and "Markt" in r[3] and c.owned["TEST_EQ"] == 2.0
e._kaufsperre_loesen()
print("OK 8: Limit abgelehnt -> Marktorder-Fallback")

# 9) Marktorder-Modus
c, e = make()
r = e._buy("TEST_EQ", 1.0, 50.0, {**SETTINGS, "entry_order_type": "market"})
assert r is not None and c.owned["TEST_EQ"] == 1.0
print("OK 9: Marktorder-Modus")
print("ALLE TESTS BESTANDEN")

# 10) Ziel wird vom echten Kaufpreis neu berechnet (Trade-11-Fall: Signal 67.92, Fill 68.02, Stop 67.6686, Ziel 68.4228)
tp = be.BotEngine._rebase_target(67.92, 68.02, 67.6686, 68.4228)
rr = (tp - 68.02) / (68.02 - 67.6686)
assert abs(rr - 2.0) < 0.01, rr
assert be.BotEngine._rebase_target(100, 100, 99, 102) == 102
print("OK 10: Ziel auf echten Kaufpreis bezogen (1:2 bleibt 1:2)")

# 11) MACD-Ausstieg nur bei gebrochenem Trend
import pandas as pd
from app.strategy.ema_rsi_macd import EmaRsiMacdStrategy
from app.config import DEFAULT_SETTINGS
from app.indicators import add_all_indicators
import numpy as np
def frame(close_last_below_slow):
    n = 160
    close = np.linspace(100, 110, n); close[-1] = close[-1] + (-6 if close_last_below_slow else -0.05)
    df = pd.DataFrame({"open": close, "high": close + .1, "low": close - .1, "close": close, "volume": 1000.0},
                      index=pd.date_range("2026-01-01", periods=n, freq="5min"))
    return df
st = {**DEFAULT_SETTINGS}
strat = EmaRsiMacdStrategy(st)
def macd_exit_signal(df, requires):
    st["macd_exit_requires_trend_break"] = requires
    d = add_all_indicators(df, st)
    d.loc[d.index[-2], "macd_hist"] = 0.5; d.loc[d.index[-1], "macd_hist"] = -0.1
    d.loc[d.index[-1], "rsi"] = 50; d.loc[d.index[-1], "ema_fast"] = d["ema_slow"].iloc[-1] + 0.2
    d.loc[d.index[-2], "ema_fast"] = d["ema_slow"].iloc[-2] + 0.2
    sig = strat.generate_signal(d, has_open_position=True)
    return sig.action.name
assert macd_exit_signal(frame(False), True) == "HOLD", "Ruecksetzer ueber EMA21 darf nicht verkaufen"
assert macd_exit_signal(frame(True), True) == "SELL", "Trend gebrochen -> verkaufen"
assert macd_exit_signal(frame(False), False) == "SELL", "alte Regel: MACD allein verkauft"
print("OK 11: MACD-Ausstieg nur bei gebrochenem Trend (abschaltbar)")
print("ALLE TESTS BESTANDEN (inkl. 10-11)")

# 12) Ticker mit 404 entity-not-found wird uebersprungen (kein Dauer-Fehler)
from app.config import DEFAULT_SETTINGS as _DS
FULL = {**_DS, "strategy_mode": "intraday", "fx_fee_pct": 0.15, "desktop_notifications_enabled": False, "allowed_markets": ["EU"]}
c = FakeClient(); e = be.BotEngine(c, BotState(), lambda: FULL, lambda: [], dry_run=False)
calls = {"n": 0}
def fake_process(**kw):
    calls["n"] += 1
    raise Trading212ApiError("404 entity-not-found Ticker does not exist", 404)
e._process_symbol = fake_process
e.watchlist_getter = lambda: [{"yf_symbol": "X", "t212_ticker": "NOPE_EQ", "market": "EU"}]
c.get_account_cash = lambda: AccountCash(**{f: 100.0 for f in AccountCash.__dataclass_fields__})
e._tick(FULL)
e._tick(FULL)
assert calls["n"] == 1 and "NOPE_EQ" in e._invalid_tickers, calls
print("OK 12: unbekannter Ticker wird nach erstem 404 uebersprungen")

# 13) Veraltete Kerzen (Boerse zu) -> SKIP, keine Order; frische Kerzen -> weiter; Cooldown nach No-Fill
import pandas as pd, numpy as np
def candles(age_min):
    idx = pd.date_range(end=pd.Timestamp.now(tz="UTC") - pd.Timedelta(minutes=age_min), periods=200, freq="5min")
    px = 50 + np.cumsum(np.random.default_rng(1).normal(0, 0.05, 200))
    return pd.DataFrame({"open": px, "high": px + .1, "low": px - .1, "close": px, "volume": 1000.0}, index=idx)
c = FakeClient(); bs = BotState()
e = be.BotEngine(c, bs, lambda: FULL, lambda: [], dry_run=False)
bought = []
e._enter_position = lambda *a, **k: bought.append(1)
be.fetch_candles = lambda *a, **k: candles(2880)  # 2 Tage alt (Wochenende)
kw = dict(yf_symbol="X", t212_ticker="STALE_EQ", settings=FULL, strategy=EmaRsiMacdStrategy(FULL),
          positions_by_ticker={}, trading_paused=False, open_trades_count=0, equity=89.0, free_cash=89.0, flatten_now=False)
e._process_symbol(**kw)
assert not bought, "bei veralteten Daten darf nicht gekauft werden"
assert "veraltet" in str(bs.snapshot()) if hasattr(bs, "snapshot") else True
be.fetch_candles = lambda *a, **k: candles(2)
try:
    e._process_symbol(**kw)  # darf nicht am Alters-Check scheitern
except Exception as ex:
    raise AssertionError(f"frische Daten wurden abgelehnt: {ex}")
# Cooldown
e2 = be.BotEngine(c, BotState(), lambda: FULL, lambda: [], dry_run=False)
e2._no_fill_until["CD_EQ"] = time.time() + 300
assert e2._enter_position("X", "CD_EQ", 10.0, 0.1, 89.0, 89.0, "t", FULL) is None
print("OK 13: veraltete Kursdaten -> kein Handel, Cooldown nach No-Fill")

# 14) Echter Verkaufskurs aus Orderhistorie / Kontostand; Journal-Messfelder und Auswertung
from app.indicators import adx as _adx
c = FakeClient(); e = be.BotEngine(c, BotState(), lambda: FULL, lambda: [], dry_run=False)
assert e._extract_fill_price({"fill": {"price": 59.06}}) == 59.06
assert e._extract_fill_price({"order": {"id": 1, "filledValue": 118.0, "filledQuantity": 2}}) == 59.0
assert e._extract_fill_price({"foo": 1}) is None
c.get_order_history = lambda limit=10: {"items": [{"order": {"id": 77, "status": "FILLED", "quantity": -1.0}, "fill": {"price": 68.30}}]}
assert e._sell_fill_price("77", "T_EQ", 1.0, 100.0, 68.5) == (68.30, "broker")
c.get_order_history = lambda limit=10: {"items": []}
c.get_account_cash = lambda: AccountCash(**{f: 168.3 for f in AccountCash.__dataclass_fields__ if f != "raw"}, raw={}) if "raw" in AccountCash.__dataclass_fields__ else None
px, src = e._sell_fill_price("78", "T_EQ", 1.0, 100.0, 68.5)
assert src in ("kontostand", "schaetzung"), src
# Journal: Extremwerte, MFE/MAE, Auswertung
tmpdb = pathlib.Path(tempfile.mkdtemp()) / "j.db"
j = Journal(tmpdb)
tid = j.log_entry(ticker="A_EQ", yf_symbol="A", quantity=1, entry_price=100.0, entry_reason="Cross vor <= 6 Kerzen x",
                  stop_loss=99, take_profit=102, t212_entry_order_id="1", signal_price=99.9, atr_at_entry=0.5, data_age_min=14.0)
j.update_extremes(tid, 101.0); j.update_extremes(tid, 99.5)
j.log_exit(tid, exit_price=100.5, exit_reason="Stop-Loss ausgeloest", t212_exit_order_id="2", exit_signal_price=100.8, exit_price_source="broker")
b = j.get_breakdowns()
t = j.to_dict_list(j.get_trades())[0]
assert abs(t["mfe_pct"] - 1.0) < 1e-9 and abs(t["mae_pct"] + 0.5) < 1e-9, t
assert b["all"]["n"] == 1 and "EMA-Cross" in b["by_entry_type"] and "Stop-Loss" in b["by_exit_type"] and b["by_hour"]
assert abs(b["measure"]["avg_data_age_min"] - 14.0) < 1e-9
# ADX: Trend hoch, Seitwaerts niedrig
idx = pd.date_range("2026-01-01", periods=120, freq="5min")
up = pd.DataFrame({"open": np.arange(120) * 0.1 + 50, "high": np.arange(120) * 0.1 + 50.1,
                   "low": np.arange(120) * 0.1 + 49.9, "close": np.arange(120) * 0.1 + 50}, index=idx)
rng = np.random.default_rng(3); flat_c = 50 + rng.normal(0, 0.05, 120)
flat = pd.DataFrame({"open": flat_c, "high": flat_c + 0.05, "low": flat_c - 0.05, "close": flat_c}, index=idx)
assert _adx(up).iloc[-1] > 40 and _adx(flat).iloc[-1] < 25, (_adx(up).iloc[-1], _adx(flat).iloc[-1])
print("OK 14: echter Verkaufskurs, MFE/MAE, Auswertung, ADX")
