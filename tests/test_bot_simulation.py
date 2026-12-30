"""Tests: Rechenkern der Papier-Simulation (sim/engine.py) und ihre Kennzahlen (sim/metrics.py), an den Grenzen nachgerechnet.
Handgemachte Kerzen, kein Netz, kein Konto. Ergaenzt tests/test_sim.py.
Start:  python tests/test_bot_simulation.py   (aus dem Projektordner, venv aktiv)"""
import math

import pandas as pd
from bot_hilfen import alle, nah

from sim.engine import Account, DailyEngine, Order, ds, risk_per_share
from sim.metrics import fmt, gates, max_dd, pf, summarize

KAUF, VERKAUF = 1.001 * 1.0015, 0.999 * 0.9985                    # je Richtung 0,10 % Slippage und 0,15 % Waehrungsgebuehr
TAGE = [str(t.date()) for t in pd.bdate_range("2024-01-02", periods=8)]


# ================================================================ Konto
def test_01_kosten():
    """Kauf und Verkauf zum selben Kurs kosten rund 0,5 %: Gebuehr und Slippage je Richtung, im Trade ausgewiesen"""
    a = Account(1000.0)
    p = a.buy("X", "2024-01-02", 100.0, 95.0, tp=140.0, atr=2.5, note="n", extra={"a": 1})
    assert p.qty == math.floor(7.5 / (100 * KAUF - 95 * VERKAUF) * 1e4) / 1e4 and nah(a.cash, 1000 - p.qty * 100 * KAUF, 1e-9)
    assert (p.stop, p.init_stop, p.tp, p.atr, p.hi, p.last, p.note, p.extra) == (95.0, 95.0, 140.0, 2.5, 100.0, 100.0, "n", {"a": 1, "ref_entry": 100.0})
    assert nah(p.risk_eur, p.qty * (100 * KAUF - 95 * VERKAUF), 1e-9) and nah(p.cost_eur, p.qty * 100 * KAUF, 1e-9)
    assert nah(a.value(), a.cash + p.qty * 100 * VERKAUF, 1e-9) and nah(a.value(120.0), a.cash + p.qty * 120 * VERKAUF, 1e-9)
    assert a.buy("Y", "2024-01-02", 10.0, 9.0) is None and a.pos is p, "nur eine Position"
    p.bars_held = 4
    t = a.sell("2024-01-08", 110.0, "Ziel")
    gewinn = p.qty * (110 * VERKAUF - 100 * KAUF)
    assert nah(a.cash, 1000 + gewinn, 1e-9) and a.pos is None and a.trades == [t] and nah(a.value(), a.cash)
    assert nah(t["pnl_eur"], gewinn, 1e-4) and nah(t["r"], gewinn / p.risk_eur, 1e-3)
    assert nah(t["fees_eur"], p.qty * (100 * 1.001 + 110 * 0.999) * 0.0015, 1e-4) and nah(t["slippage_eur"], p.qty * 210 * 0.001, 1e-4)
    assert {k: t[k] for k in ("sym", "entry_time", "exit_time", "entry", "exit", "init_stop", "bars", "why", "note", "ref_entry", "ref_exit")} == {
        "sym": "X", "entry_time": "2024-01-02", "exit_time": "2024-01-08", "entry": 100.0, "exit": 110.0, "init_stop": 95.0, "bars": 4,
        "why": "Ziel", "note": "n", "ref_entry": 100.0, "ref_exit": 110.0}
    klein = Account(100.0)                                                # Risiko unter 1 Euro: R stimmt trotzdem
    assert klein.buy("X", "2024-01-02", 100.0, 95.0).atr == 0.0 and klein.pos.risk_eur < 1.0
    assert nah(klein.sell("2024-01-03", 95.0, "Stop")["r"], -1.0)


def test_02_groesse():
    """Risiko 0,75 %, hoechstens 40 % in einer Position, hoechstens 99 % des Bargelds, mindestens 1 Euro"""
    a = Account(1000.0)
    assert nah(a.size(100.0, 95.0) * (100 * KAUF - 95 * VERKAUF), 7.5, 0.001) and nah(a.size(100.0, 99.9) * 100 * 1.001, 400.0, 0.02)
    a.cash = 200.0
    a.value = lambda: 1000.0                                              # der Rest steckt woanders
    assert nah(a.size(100.0, 99.9) * 100 * KAUF, 198.0, 0.02)
    assert a.size(100.0, 100.0) == 0 and a.size(100.0, 101.0) == 0 and a.size(0.0, -1.0) == 0 and a.size(-5.0, -6.0) == 0
    b = Account(2.51)                                                     # 40 % von 2,51 Euro: gerade 1 Euro
    assert b.size(1.0, 0.999) >= 1.0 and Account(2.49).size(1.0, 0.999) == 0.0
    assert Account(1000.0, slippage=0.0).size(100.0, 99.9) == 4.0 and Account(0.0).size(100.0, 99.0) == 0.0
    assert Account(2.5, slippage=0.0).size(1.0, 0.999) == 1.0, "genau 1 Euro reicht"
    assert nah(Account(750.0, slippage=0.0).size(1000.0, 999.0), 0.3, 1e-9), "kein Rundungsfehler nach unten"
    assert Account(2.0).buy("X", "d1", 100.0, 95.0) is None, "zu wenig Geld: kein Trade mit 0 Stueck"
    assert nah(risk_per_share(100.0, 95.0), 100 * KAUF - 95 * VERKAUF, 1e-12) and nah(risk_per_share(10.0, 9.0, 0.0), 10 * 1.0015 - 9 * 0.9985, 1e-12)


class Modell:
    """Ausfuehrungsmodell: Kauf 1 teurer, Verkauf 2 billiger als der Referenzkurs. kurs=None: Modell weiss nichts."""
    def __init__(self, auf=1.0, ab=2.0): self.auf, self.ab, self.rufe = auf, ab, []
    def buy(self, sym, when, kind, px): self.rufe.append((sym, when, kind, px)); return None if self.auf is None else px + self.auf
    def sell(self, sym, when, kind, px): self.rufe.append((sym, when, kind, px)); return None if self.ab is None else px - self.ab


def test_03_ausfuehrungsmodell():
    """Mit Ausfuehrungsmodell zaehlt dessen Kurs statt der pauschalen Slippage. Der Abstand steht als Kosten im Trade"""
    m = Modell()
    a = Account(1000.0, executor=m)
    p = a.buy("X", "d1", 100.0, 95.0, kind="open")
    assert a.slippage == 0.0 and p.entry == 101.0 and p.extra == {"ref_entry": 100.0} and nah(p.cost_eur, p.qty * 101 * 1.0015, 1e-9)
    t = a.sell("d2", 110.0, "Test", kind="stop")
    assert t["exit"] == 108.0 and (t["ref_entry"], t["ref_exit"]) == (100.0, 110.0) and nah(t["slippage_eur"], p.qty * 3, 1e-4)
    assert m.rufe == [("X", "d1", "open", 100.0), ("X", "d2", "stop", 110.0)]
    assert nah(t["pnl_eur"], p.qty * (108 * 0.9985 - 101 * 1.0015), 1e-4) and nah(t["fees_eur"], p.qty * (101 + 108) * 0.0015, 1e-4)
    assert Account(1000.0, executor=Modell(auf=-5.0)).buy("X", "d1", 100.0, 95.0) is None, "Kaufkurs faellt auf den Stop"
    b = Account(1000.0, executor=Modell(None, None))
    assert b.buy("X", "d1", 100.0, 95.0).entry == 100.0 and b.sell("d2", 110.0, "Test")["exit"] == 110.0
    c = Account(1000.0)
    assert c.slippage == 0.001 and Account(1000.0, slippage=0.002, executor=m).slippage == 0.002 and Account().cash == 1000.0


def test_04_auf_vier_stellen():
    """Im Trade-Protokoll stehen vier Nachkommastellen, gerechnet wird mit den genauen Kursen"""
    a = Account(1000.0, executor=Modell(auf=0.0123456, ab=0.0234567))
    a.buy("X", "d1", 33.333333, 31.111111)
    kauf, verkauf = 33.3456786, 36.6432093
    menge = math.floor(7.5 / (kauf * 1.0015 - 31.111111 * 0.9985) * 1e4) / 1e4
    gewinn, risiko = menge * (verkauf * 0.9985 - kauf * 1.0015), menge * (kauf * 1.0015 - 31.111111 * 0.9985)
    assert a.sell("d2", 36.666666, "Test") == dict(
        sym="X", entry_time="d1", exit_time="d2", entry=33.3457, exit=36.6432, qty=menge, init_stop=31.1111, pnl_eur=round(gewinn, 4),
        r=round(gewinn / risiko, 3), fees_eur=round(menge * (kauf + verkauf) * 0.0015, 4), slippage_eur=round(menge * 0.0358023, 4),
        bars=0, why="Test", note="", ref_entry=33.3333, ref_exit=36.6667)
    assert menge == 3.2171


def test_05_speichern():
    """Konto und Auftraege ueberstehen einen Neustart"""
    a = Account(500.0)
    leer = Account.from_dict(a.to_dict())
    assert leer.pos is None and leer.cash == 500.0 and leer.start == 500.0 and leer.trades == []
    a.buy("X", "2024-01-02", 100.0, 95.0, tp=120.0, note="n")
    b = Account.from_dict(a.to_dict(), trades=[{"sym": "ALT"}])
    assert b.pos == a.pos and b.cash == a.cash and b.trades == [{"sym": "ALT"}] and Account.from_dict({"cash": 3}).start == 1000.0
    e, f = DailyEngine(Taktik(), a), DailyEngine(Taktik(), b)
    e.pending, e.last_exit = [Order("X", "stop", trigger=5.0, stop=4.0)], {"X": "2024-01-02"}
    f.load(e.to_dict())
    assert f.pending == e.pending and f.last_exit == e.last_exit
    f.load({})
    assert f.pending == [] and f.last_exit == {} and ds("2024-03-01 15:30") == "2024-03-01"


# ================================================================ Tages-Ablauf
class Taktik:
    """Gibt vorher festgelegte Auftraege ab: {Tag: [Order, ...]}. ziel = Kursziel, abends = Funktion nach Schluss."""
    def __init__(self, auftraege=None, ziel=None, abends=None):
        self.auftraege, self.ziel, self.abends = dict(auftraege or {}), ziel, abends
    def signals(self, dt, ind, eng): return self.auftraege.pop(ds(dt), [])
    def target(self, entry, stop, o): return self.ziel
    def on_close(self, p, df, i): return self.abends(p, df, i) if self.abends else None


def spiele(reihe, auftrag=None, ziel=None, abends=None, titel="X", modell=None, **weitere):
    """reihe = [(Eroeffnung, Hoch, Tief, Schluss), ...] ab TAGE[0]. Der Auftrag gilt ab dem zweiten Tag."""
    rahmen = lambda r: pd.DataFrame(r, columns=["open", "high", "low", "close"], index=pd.DatetimeIndex(TAGE[:len(r)]), dtype=float)
    ind = {titel: rahmen(reihe), **{k: rahmen(v) for k, v in weitere.items()}}
    e = DailyEngine(Taktik({TAGE[0]: auftrag if isinstance(auftrag, list) else [auftrag]} if auftrag else {}, ziel, abends),
                    Account(1000.0, executor=modell))
    for t in TAGE[:len(reihe)]:
        e.process_day(t, ind)
    return e


RUHIG = (100.0, 101.0, 99.0, 100.0)
KAUFEN = Order("X", "open", stop=95.0)


def ausstieg(e):
    t = e.acc.trades
    return (t[0]["exit_time"], t[0]["exit"], t[0]["why"], t[0]["bars"]) if t else None


def test_06_stop_und_ziel():
    """Stop: Tief auf dem Stop reicht. Luecke darunter: Eroeffnungskurs. Ziel: Hoch auf dem Ziel reicht. Beides: Stop"""
    faelle = {
        (100, 101, 95.0, 96): (TAGE[2], 95.0, "Stop", 1), (100, 101, 95.01, 96): None,
        (95.0, 99, 94, 96): (TAGE[2], 95.0, "Stop (Gap)", 1), (90, 99, 89, 96): (TAGE[2], 90.0, "Stop (Gap)", 1),
        (100, 110.0, 99, 105): (TAGE[2], 110.0, "Ziel", 1), (100, 109.99, 99, 105): None,
        (115, 116, 112, 113): (TAGE[2], 115.0, "Ziel", 1), (100, 112, 94, 105): (TAGE[2], 95.0, "Stop", 1)}
    for kerze, soll in faelle.items():
        e = spiele([RUHIG, RUHIG, kerze], KAUFEN, ziel=110.0)
        assert ausstieg(e) == soll, (kerze, ausstieg(e))
        assert e.last_exit == ({"X": TAGE[2]} if soll else {})
    offen = spiele([RUHIG, RUHIG, (100, 108, 99, 104), (104, 106, 103, 105)], KAUFEN).acc.pos
    assert (offen.hi, offen.last, offen.bars_held, offen.entry, offen.entry_date) == (108.0, 105.0, 2, 100.0, TAGE[1])


def test_07_stop_am_kauftag():
    """Reisst der Kurs noch am Kauftag den Stop oder das Ziel, zaehlt das. Ziel dann genau zum Zielkurs"""
    assert ausstieg(spiele([RUHIG, (100, 101, 94, 96)], KAUFEN)) == (TAGE[1], 95.0, "Stop", 0)
    assert ausstieg(spiele([RUHIG, (100, 111, 99, 105)], KAUFEN, ziel=110.0)) == (TAGE[1], 110.0, "Ziel", 0)
    e = spiele([RUHIG, (120, 125, 118, 121)], Order("X", "stop", trigger=105.0, stop=95.0), ziel=110.0)
    assert ausstieg(e) == (TAGE[1], 110.0, "Ziel", 0)
    e = spiele([RUHIG, (100, 107, 99, 103)], KAUFEN)
    assert (e.acc.pos.hi, e.acc.pos.last) == (107.0, 103.0)
    e = spiele([RUHIG, RUHIG], KAUFEN, modell=Modell(auf=5.0))
    assert (e.acc.pos.entry, e.acc.pos.hi) == (105.0, 105.0), "teurer gekauft als das Tageshoch: der Kaufkurs ist das Hoch"


def test_08_ausstieg_am_naechsten_morgen():
    """Setzt die Taktik abends ein Ausstiegs-Zeichen, wird am naechsten Morgen zum Eroeffnungskurs verkauft"""
    gesehen = []

    def abends(p, df, i):
        gesehen.append((p.sym, i, len(df)))
        p.flag_exit = "Trend gebrochen" if i == 1 else ""
    e = spiele([RUHIG, RUHIG, (98, 99, 90, 91)], KAUFEN, abends=abends)
    assert ausstieg(e) == (TAGE[2], 98.0, "Trend gebrochen", 1) and gesehen == [("X", 1, 3)]
    e = spiele([RUHIG, RUHIG, (100, 104, 99, 104), (104, 104, 101, 102)], KAUFEN, abends=lambda p, df, i: setattr(p, "stop", 101.5) if i == 2 else None)
    assert ausstieg(e) == (TAGE[3], 101.5, "Stop", 2) and e.acc.trades[0]["init_stop"] == 95.0, "nachgezogener Stop gilt ab morgen"


def test_09_kauf_auftraege():
    """Eroeffnungs-Auftrag, Kauf-Stop am Ausloeser, Hoechstkurs und Stop in Tagesspannen (ATR)"""
    einstieg = lambda kerze, **o: (lambda p: p and (p.entry, p.stop))(spiele([RUHIG, kerze], Order("X", **o)).acc.pos)
    k = (100, 103, 99, 101)
    assert einstieg(k, kind="open", stop=95.0) == (100.0, 95.0)
    assert einstieg(k, kind="stop", trigger=103.0, stop=95.0) == (103.0, 95.0) and einstieg(k, kind="stop", trigger=103.01, stop=95.0) is None
    assert einstieg(k, kind="stop", trigger=99.5, stop=95.0) == (100.0, 95.0), "Luecke ueber den Ausloeser: Eroeffnungskurs"
    assert einstieg(k, kind="open", stop=95.0, max_entry=100.0) == (100.0, 95.0) and einstieg(k, kind="open", stop=95.0, max_entry=99.99) is None
    assert einstieg(k, kind="open", stop_atr=2.0, atr=1.5) == (100.0, 97.0) and einstieg(k, kind="open", stop=100.0) is None
    for kerze, art in (((100, 103, 99, 101), "stop"), ((102, 103, 99.5, 101), "open"), ((101, 103, 99.5, 101), "open")):
        e = DailyEngine(Taktik(), Account(1000.0, executor=(m := Modell(None, None))))
        e.pending = [Order("X", "stop", trigger=101.0, stop=95.0)]
        e.process_day(TAGE[0], {"X": pd.DataFrame([kerze], columns=["open", "high", "low", "close"], index=pd.DatetimeIndex(TAGE[:1]), dtype=float)})
        assert m.rufe[0][2] == art, kerze


def test_10_welcher_auftrag():
    """Der Auftrag mit dem hoechsten Rang kommt zuerst, es gibt nur eine Position, nicht ausgefuehrte verfallen"""
    a, b, c = Order("X", "open", rank=1.0, stop=95.0), Order("Y", "open", rank=3.0, stop=95.0), Order("Z", "open", rank=2.0, stop=95.0)
    e = spiele([RUHIG] * 2, [a, b, c], Y=[RUHIG] * 2, Z=[RUHIG] * 2)
    assert e.acc.pos.sym == "Y" and e.pending == [] and not e.acc.trades
    e = spiele([RUHIG] * 2, [a, b, c], Y=[RUHIG], Z=[RUHIG] * 2)          # Y hat heute keine Kerze
    assert e.acc.pos.sym == "Z"
    nie = Order("X", "stop", trigger=200.0, stop=95.0)
    e = spiele([RUHIG, RUHIG, (100, 300, 99, 100)], nie)
    assert e.acc.pos is None and e.pending == [], "gilt nur einen Tag"
    for grund, modell, o in (("zu teuer", None, dict(kind="open", stop=95.0, max_entry=50.0)), ("Ausloeser nicht erreicht", None, dict(kind="stop", trigger=200.0, stop=95.0)),
                             ("Stop ueber dem Kurs", None, dict(kind="open", stop=150.0)), ("Kaufkurs faellt auf den Stop", Modell(auf=-4.0), dict(kind="open", stop=96.0))):
        e = spiele([RUHIG] * 2, [a, Order("Y", rank=9.0, **o)], Y=[RUHIG] * 2, modell=modell)
        assert e.acc.pos.sym == "X", f"{grund}: der naechste rueckt nach"


def test_11_tagesstand():
    """Jeden Abend wird der Kontowert notiert. Neue Auftraege gibt es nur ohne offene Position"""
    e = spiele([RUHIG, (100, 101, 99, 100.37), (100, 108, 99, 104)], KAUFEN)
    p = e.acc.pos
    assert [t for t, _ in e.acc.equity] == TAGE[:3] and e.acc.equity[0][1] == 1000.0
    assert [w for _, w in e.acc.equity[1:]] == [round(e.acc.cash + p.qty * kurs * VERKAUF, 4) for kurs in (100.37, 104)]
    e.t.auftraege = {TAGE[2]: [KAUFEN]}
    e.process_day(TAGE[2], {"X": pd.DataFrame([RUHIG], columns=["open", "high", "low", "close"], index=pd.DatetimeIndex(TAGE[2:3]))})
    assert e.pending == [] and e.acc.pos is p
    e.process_day(TAGE[3], {"X": pd.DataFrame([RUHIG], columns=["open", "high", "low", "close"], index=pd.DatetimeIndex(TAGE[2:3]))})
    assert e.acc.pos.bars_held == 2, "kein Handelstag fuer diesen Titel: nichts passiert"
    e.process_day(TAGE[3], {})
    assert e.acc.pos is p and p.bars_held == 2, "Titel fehlt ganz in den Daten: die Position bleibt"
    e = spiele([RUHIG, RUHIG], KAUFEN)
    e.process_day(TAGE[1], {"X": pd.DataFrame([RUHIG], columns=["open", "high", "low", "close"], index=pd.DatetimeIndex(TAGE[1:2]))})
    assert e.acc.pos.bars_held == 0, "derselbe Tag noch einmal zaehlt nicht als Haltetag"


# ================================================================ Kennzahlen
def trades(*pnl, tag="2024-06-03", r=None):
    return [dict(pnl_eur=float(p), r=float(p) / 10 if r is None else r, fees_eur=0.5, slippage_eur=0.25, exit_time=tag) for p in pnl]


def test_12_profitfaktor_und_rueckschlag():
    """Profitfaktor = Gewinne durch Verluste. Groesster Rueckschlag vom Hoch in Prozent"""
    assert pf([30.0, -10.0, 20.0, -15.0]) == 2.0 and pf([5.0]) == math.inf and pf([]) == 0.0 and pf([0.0]) == 0.0 and pf([-5.0]) == 0.0
    assert pf([0.5, -1.0]) == 0.5 and pf([2.0, -0.5]) == 4.0 and pf([0.5]) == math.inf
    assert nah(max_dd(pd.Series([100.0, 120.0, 90.0, 130.0, 117.0])), -25.0, 1e-9) and max_dd(pd.Series([1.0, 2.0])) == 0.0
    assert max_dd(pd.Series([], dtype=float)) == 0.0


def test_13_zusammenfassung():
    """Endstand, Rendite, Rueckschlag, Monate, Trefferquote, R und Kosten stimmen mit der Handrechnung ueberein"""
    t = trades(30, -10, 20, -15)
    s = summarize(t, [("2024-01-01", 900.0), ("2024-03-01 22:00", 1100.0), ("2024-03-02", 1210.0), ("2024-03-02", 1200.0)], 1000.0)
    monate = 61 / 30.44
    assert s == dict(trades=4, final_eur=1200.0, return_pct=20.0, max_dd_pct=-10.0, months=round(monate, 1),
                     monthly_pct=round((1.2 ** (1 / monate) - 1) * 100, 3), winrate_pct=50.0, pf=2.0, sum_r=2.5, avg_r=0.625, pnl_eur=25.0,
                     fees_eur=3.0, best_r=3.0, worst_r=-1.5), s
    assert summarize([], [], 1000.0) == dict(trades=0, final_eur=1000.0, return_pct=0.0, max_dd_pct=0.0, winrate_pct=None, pf=None, sum_r=0.0,
                                             avg_r=None, pnl_eur=0.0, fees_eur=0.0)
    ein_tag = summarize(trades(0.0), [("2024-01-01", 700.0)], 1000.0)
    assert "months" not in ein_tag and ein_tag["max_dd_pct"] == -30.0 and ein_tag["winrate_pct"] == 0.0
    assert summarize([], [("2024-01-01", 500.0), ("2024-02-01", 0.0)], 1000.0)["monthly_pct"] == -100.0
    assert summarize([], [("2024-01-01", 500.0), ("2024-02-01", 1.0)], 1000.0)["monthly_pct"] > -100.0
    zwei = summarize([], [("2024-01-02", 1100.0), ("2024-01-01", 1000.0)], 1000.0)          # falsche Reihenfolge wird sortiert
    assert zwei["final_eur"] == 1100.0 and zwei["months"] == 0.0


def test_14_bericht_gerundet():
    """Im Bericht stehen Euro, Prozent und R auf zwei Stellen. Auch ein Gewinn unter 1 Euro zaehlt als Gewinn"""
    t = [dict(pnl_eur=p, r=r, fees_eur=0.123456, slippage_eur=0.0654321, exit_time="2024-06-03")
         for p, r in ((12.345678, 1.234567), (0.456789, 0.045678), (-7.891234, -0.987654))]
    s = summarize(t, [("2024-01-01", 1000.0), ("2024-02-20", 987.654321), ("2024-04-10", 1004.911233)], 1000.0)
    monate = 100 / 30.44
    assert s == dict(trades=3, final_eur=1004.91, return_pct=0.49, max_dd_pct=-1.23, months=3.3,
                     monthly_pct=round((1.004911233 ** (1 / monate) - 1) * 100, 3), winrate_pct=66.7, pf=1.62, sum_r=0.29, avg_r=0.098,
                     pnl_eur=4.91, fees_eur=0.57, best_r=1.23, worst_r=-0.99), s
    zeiten = ("2021-06-01T15:00:00+00:00", "2022-06-01", "2023-06-01", "2024-06-03", "2024-06-04")
    t = [dict(pnl_eur=p, r=r, exit_time=z) for z, p, r in zip(zeiten, (12.345678, -3.456789, 0.456789, 7.891234, -2.345678),
                                                             (0.123456, 0.2345678, 0.345678, 0.3, 0.123456))]
    g = gates(t, dict(pf=1.3, trades=100, max_dd_pct=-1.0), START)
    assert g["years"] == {2021: 12.35, 2022: -3.46, 2023: 0.46, 2024: 5.55} and g["wf_share"] == 0.75
    assert (g["holdout_pnl_eur"], g["holdout_avg_r"], g["pre_avg_r"], g["holdout_pf"]) == (5.55, 0.212, 0.235, 3.36), g


GUT = [("2021-06-01", 40, 5.0, 0.2), ("2022-06-01", 40, 5.0, 0.2), ("2023-06-01", 40, 5.0, 0.2), ("2024-06-03", 5, 5.0, 0.2)]
START = pd.Timestamp("2024-01-01")                                # ab hier zaehlt der Hold-out


def pruefe(gruppen=GUT, pf_=1.3, dd=-25.0, anzahl=None, intraday=False, start=START):
    """gruppen = [(Verkaufstag, Anzahl, Gewinn je Trade, R je Trade), ...]"""
    t = [x for tag, n, p, r in gruppen for x in trades(*[p] * n, tag=tag, r=r)]
    return gates(t, dict(pf=pf_, trades=len(t) if anzahl is None else anzahl, max_dd_pct=dd), start, intraday)


def test_15_gates():
    """Jedes Gate gilt genau ab seiner Grenze: Profitfaktor 1,3, 100 Trades, Rueckschlag 25 %. Eins faellt durch: nicht bestanden"""
    g = pruefe()
    assert g["passed"] is True and all(g[k] is True for k in ("pf_ok", "trades_ok", "dd_ok", "wf_ok", "holdout_ok")) and "hinweis" not in g
    assert g["years"] == {2021: 200.0, 2022: 200.0, 2023: 200.0, 2024: 25.0} and g["wf_share"] == 1.0
    assert (g["holdout_trades"], g["holdout_pnl_eur"], g["holdout_avg_r"], g["pre_avg_r"], g["holdout_pf"]) == (5, 25.0, 0.2, 0.2, math.inf)
    for aenderung, gate, ok in ((dict(pf_=1.29), "pf_ok", False), (dict(pf_=None), "pf_ok", False), (dict(anzahl=100), "trades_ok", True),
                                (dict(anzahl=99), "trades_ok", False), (dict(dd=-25.01), "dd_ok", False), (dict(dd=0.0), "dd_ok", True)):
        g = pruefe(**aenderung)
        assert g[gate] is ok and g["passed"] is ok, aenderung
    g = pruefe(intraday=True)
    assert g["passed"] is False and "nicht pruefbar" in g["hinweis"] and g["pf_ok"], "Intraday nie bestanden"
    g = gates([], dict(pf=None, trades=0, max_dd_pct=0.0), START)
    assert g == dict(pf_ok=False, trades_ok=False, dd_ok=True, wf_share=None, wf_ok=False, holdout_ok=False, passed=False)


def test_16_gate_jahre():
    """Mindestens 3 Jahre, mindestens 60 % davon im Plus"""
    jahre = lambda *plus: [(f"{2014 + i}-06-01", 50, 1.0 if p else -1.0, 0.1) for i, p in enumerate(plus)] + [("2024-06-03", 50, 1.0, 0.1)]
    for plus, anteil, ok in (((1, 1, 0, 0), 0.6, True), ((1, 0, 0), 0.5, False), ((1,), 1.0, False), ((1, 1), 1.0, True), ((1, 1, 1, 0, 0, 0), 0.57, False)):
        g = pruefe(jahre(*plus))
        assert g["wf_share"] == anteil and g["wf_ok"] is ok and g["passed"] is ok, plus
    assert pruefe([("2014-06-01", 50, 0.0, 0.1)] + jahre(1, 1)[1:])["wf_share"] < 1.0, "ein Jahr mit genau 0 ist kein Gewinnjahr"


def test_17_gate_holdout():
    """Der ungesehene Zeitraum muss Gewinn bringen und je Trade mindestens halb so gut sein wie vorher"""
    vor = [(f"{j}-06-01", 40, 5.0, 0.2) for j in (2021, 2022, 2023)]
    for nach, ok in ((("2024-01-01", 5, 5.0, 0.1), True), (("2024-06-03", 5, 5.0, 0.099), False), (("2024-06-03", 5, 0.0, 0.2), False),
                     (("2024-06-03", 5, -1.0, 0.2), False), (("2023-12-31", 5, 5.0, 0.2), False)):
        g = pruefe(vor + [nach])
        assert g["holdout_ok"] is ok and g["passed"] is ok, (nach, g)
        assert nach[0] < "2024" or g["pre_avg_r"] == 0.2, "der erste Tag des Hold-outs zaehlt nicht zu vorher"
    assert pruefe(vor + [("2024-06-03", 1, 0.5, 0.2)])["holdout_ok"] is True, "auch ein kleiner Gewinn ist ein Gewinn"
    leer = pruefe(vor)
    assert (leer["holdout_trades"], leer["holdout_pnl_eur"], leer["holdout_avg_r"], leer["holdout_pf"]) == (0, 0.0, None, None)
    for r in (-0.1, 0.0):
        schlecht = pruefe([(t, n, p, r) for t, n, p, _ in vor] + [("2024-06-03", 5, 5.0, 0.2)])
        assert schlecht["holdout_ok"] is False, "vorher kein Gewinn je Trade: kein bestandener Hold-out"
    nur_neu = pruefe(vor, start=pd.Timestamp("2000-01-01"))
    assert nur_neu["pre_avg_r"] is None and nur_neu["holdout_ok"] is False


def test_18_zahlen_anzeigen():
    """Zahlen im Bericht: deutsches Komma, Strich bei 'keine Angabe', Unendlich als Zeichen"""
    assert [fmt(None), fmt(float("nan")), fmt(math.inf), fmt(7), fmt(7, suffix=" %"), fmt(1.255), fmt(3.14159, 1, " R"), fmt(True)] == \
        ["–", "–", "∞", "7", "7 %", "1,25", "3,1 R", "1,00"]


if __name__ == "__main__":
    alle(globals(), "Rechenkern der Simulation")
