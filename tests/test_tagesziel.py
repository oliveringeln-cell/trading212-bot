"""Tests fuer den Tagesziel-Bot (sim/tagesziel/). Synthetische Kerzen, kein Netzwerk, kein Broker.
Start:  python tests/test_tagesziel.py   (aus dem Projektordner)"""
import sys, pathlib, tempfile, json
from datetime import date, datetime, timedelta
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pandas as pd

from sim.marketdata import ET
from sim.tagesziel import kern as K
from sim.tagesziel.kern import Konto, Kosten, Regeln, TageszielEngine, OHNE_KOSTEN
from sim.tagesziel.taktiken import VwapRueckkehr, OrbBeidseitig

assert "app.trading212_client" not in sys.modules

D = date(2026, 12, 14)


def frame(rows, d=D, start="09:30"):
    """rows: Liste (o, h, l, c, v) ab start, je 5 Minuten."""
    t0 = datetime.combine(d, datetime.strptime(start, "%H:%M").time(), ET)
    idx = pd.DatetimeIndex([t0 + timedelta(minutes=5 * i) for i in range(len(rows))])
    return pd.DataFrame(rows, index=idx, columns=["open", "high", "low", "close", "volume"], dtype=float)


def flat_day(px=100.0, n=78, d=D, v=1e5):
    return frame([(px, px * 1.0005, px * 0.9995, px, v)] * n, d)


# ------------------------------------------------------------------ 1 Kosten, Groesse, Long und Short
k = Kosten()
assert abs(k.rundreise_pct(1) - 0.5) < 0.001, k.rundreise_pct(1)        # 2 x 0,15 % FX + 2 x 0,10 % Slippage
assert abs(k.rundreise_pct(-1) - 0.6) < 0.001, k.rundreise_pct(-1)      # short + 2 x 0,05 % CFD-Aufschlag
a = Konto(1000)
q = a.groesse(1, 100.0, 99.0, 1.0)
assert abs(q * a.verlust_je_stueck(1, 100.0, 99.0) - 10.0) < 0.01       # 1 % Risiko inkl. Kosten
q = a.groesse(1, 100.0, 99.9, 1.0)                                       # enger Stop -> Deckel 100 % des Kontos
assert q * 100 * (1 + K.SLIPPAGE) * (1 + K.FX_FEE) <= 1000.0 + 1e-6
s = Konto(1000)
p = s.eroeffnen("X", -1, "t", 100.0, 101.0, 1.0)
assert p and p.side == -1
assert s.value(99.0) > 1000 > s.value(101.0)                             # short gewinnt bei fallendem Kurs
t = s.schliessen("t2", 101.0, "Stop")
assert abs(t["pnl_eur"] + 10.0) < 0.02 and abs(t["r"] + 1) < 0.002, t     # Stop = -1R = -1 % inkl. Kosten
assert t["richtung"] == "short" and t["kosten_eur"] > 0
z = Konto(1000, OHNE_KOSTEN); z.eroeffnen("X", 1, "t", 100.0, 99.0, 1.0)
assert abs(z.schliessen("t2", 100.0, "x")["pnl_eur"]) < 1e-9              # ohne Kosten: Rundreise 0
w = Konto(1000); w.eroeffnen("X", 1, "t", 100.0, 99.0, 1.0)
px = w.kurs_fuer_wert(1000.5)
assert abs(w.value(px) - 1000.5) < 1e-6                                   # Kurs fuer Zielwert (Gewinnsicherung)
print("OK 1: Kosten (long 0,5 %, short 0,6 % je Rundreise), Groesse, Short-Ergebnis, Kurs fuer Zielwert")


# ------------------------------------------------------------------ 2 Steuerung mit Skript-Taktik
class Skript:
    """Liefert vorgegebene Signale zu festen Uhrzeiten."""
    key = "skript"
    kind = "intraday"
    min_stop, max_stop = 0.001, 0.05
    entry_from, entry_to = datetime.strptime("10:00", "%H:%M").time(), datetime.strptime("15:00", "%H:%M").time()

    def __init__(self, plan):
        self.plan = plan            # {"HH:MM": signal}
        self.calls = []

    def prepare_day(self, d, hist):
        return {}

    def signal(self, ts, today, base, sicher):
        self.calls.append((ts.strftime("%H:%M"), sicher))
        s = self.plan.get(ts.strftime("%H:%M"))
        return dict(s) if s else None


def bars_with(changes, px=100.0, n=78):
    """Flacher Tag, an einzelnen Kerzen (Index) andere Werte."""
    rows = [(px, px * 1.0005, px * 0.9995, px, 1e5)] * n
    for i, r in changes.items():
        rows[i] = r
    return frame(rows)


# 2a) Ziel erreicht -> sicherer Modus, kleines Risiko, Stop auf Gewinnsicherung
# Signal 10:00 (Index 6) long, Fuellung 10:05 (Index 7) zu 100, Ziel 102 -> Kerze 8 erreicht das Ziel.
plan = {"10:00": dict(sym="X", side=1, stop=99.0, tp=102.0), "10:30": dict(sym="X", side=1, stop=99.0, tp=103.0)}
day = bars_with({8: (100.5, 102.2, 100.4, 102.0, 1e5), **{i: (102.0, 102.05, 101.95, 102.0, 1e5) for i in range(9, 78)}})
tk = Skript(plan)
acc = Konto(1000)
eng = TageszielEngine(tk, acc)
eng.start_day(D, {})
assert eng.phase == "angriff"
eng.on_bars({"X": day.iloc[:9]})
assert len(acc.trades) == 1 and acc.trades[0]["why"] == "Ziel" and acc.trades[0]["phase"] == "angriff"
assert eng.phase == "sicher" and eng.ziel_erreicht and eng.tag_pct() >= K.ZIEL_PCT
gewinn = eng.tag_pct()
eng.on_bars({"X": day})
t2 = acc.trades[-1]
assert t2["phase"] == "sicher"
r_sicher = acc.trades[-1]
assert ("10:30", True) in tk.calls                                         # Taktik wurde im sicheren Modus gefragt
assert eng.tag_pct() >= K.SICHERUNG_PCT - 1e-6                             # Gewinn nicht wieder abgegeben
assert acc.pos is None                                                      # 15 Min. vor Schluss flach
print(f"OK 2a: Ziel erreicht ({gewinn:.2f} %) -> sicherer Modus, Tag endet mit {eng.tag_pct():.3f} % >= +0,05 %")

# 2b) Sicherer Modus: Risiko nie mehr als Abstand zur Gewinnsicherung, Stop-Treffer -> Handel aus, Tag >= +0,05 %
plan = {"10:00": dict(sym="X", side=1, stop=99.0, tp=102.0), "10:30": dict(sym="X", side=1, stop=101.0, tp=106.0)}
ch = {8: (100.5, 102.2, 100.4, 102.0, 1e5)}
ch.update({i: (102.0, 102.05, 101.95, 102.0, 1e5) for i in range(9, 78)})
ch[14] = (102.0, 102.05, 99.0, 99.5, 1e5)                                  # Sturz nach dem 2. Einstieg (Index 13)
ch.update({i: (99.5, 99.55, 99.45, 99.5, 1e5) for i in range(15, 78)})
acc = Konto(1000); eng = TageszielEngine(Skript(plan), acc)
eng.start_day(D, {}); eng.on_bars({"X": bars_with(ch)})
assert len(acc.trades) == 2, acc.trades
t2 = acc.trades[1]
assert t2["phase"] == "sicher" and t2["why"].startswith("Stop")
assert -t2["pnl_eur"] <= 1000 * K.RISIKO_SICHER_PCT / 100 * 1.01, t2       # hoechstens 0,25 % Risiko
assert abs(t2["entry"] - t2["init_stop"]) < 0.71 + 1e-9                    # Stop enger (70 % von 1,0)
# gleiche Lage, aber erlaubtes Risiko im sicheren Modus kuenstlich gross: dann deckelt der Abstand zur Sicherung
acc = Konto(1000); eng = TageszielEngine(Skript(plan), acc, Regeln(risiko_sicher_pct=5.0))
eng.start_day(D, {}); eng.on_bars({"X": bars_with(ch)})
assert eng.phase == "aus" and "Gewinnsicherung" in eng.grund, eng.grund
assert eng.tag_pct() >= K.SICHERUNG_PCT - 0.01, eng.tag_pct()
print(f"OK 2b: sicherer Modus 0,25 % Risiko, enger Stop; Risiko nie ueber Abstand zur Sicherung, "
      f"Tag {eng.tag_pct():.3f} %")

# 2c) Tagesverlust-Grenze: nach -1 % keine weiteren Trades, Risiko nie ueber dem Abstand zur Grenze
plan = {"10:00": dict(sym="X", side=-1, stop=101.0, tp=97.0), "10:30": dict(sym="X", side=-1, stop=101.0, tp=97.0)}
ch = {8: (100.2, 101.5, 100.1, 101.2, 1e5)}
ch.update({i: (101.2, 101.25, 101.15, 101.2, 1e5) for i in range(9, 78)})
acc = Konto(1000); tk = Skript(plan); eng = TageszielEngine(tk, acc)
eng.start_day(D, {}); eng.on_bars({"X": bars_with(ch)})
assert len(acc.trades) == 1 and acc.trades[0]["richtung"] == "short"
assert eng.tag_pct() >= K.VERLUST_GRENZE_PCT - 0.05, eng.tag_pct()
assert eng.phase == "aus" and not any(c[0] > "10:00" for c in tk.calls), tk.calls
print(f"OK 2c: Short-Stop, Tagesverlust-Grenze {eng.tag_pct():.2f} % -> Handel aus")

# 2d) Ohne Ziel-Abdeckung der Kosten kein Trade; Position ueber Tagesende wird geschlossen
plan = {"10:00": dict(sym="X", side=1, stop=99.0, tp=100.3)}            # 0,3 % Ziel < 1,5 x 0,5 % Kosten
acc = Konto(1000); eng = TageszielEngine(Skript(plan), acc); eng.start_day(D, {}); eng.on_bars({"X": flat_day()})
assert not acc.trades and acc.pos is None
plan = {"14:55": dict(sym="X", side=1, stop=95.0, tp=110.0)}
tk = Skript(plan); tk.entry_to = datetime.strptime("15:50", "%H:%M").time()
acc = Konto(1000); eng = TageszielEngine(tk, acc); eng.start_day(D, {}); eng.on_bars({"X": flat_day()})
assert acc.pos is None and acc.trades and acc.trades[-1]["why"] == "Tagesende"
assert acc.trades[-1]["exit_time"].startswith("2026-12-14T15:45")
print("OK 2d: Kostenfilter, Tagesende 15:45 flach")

# 2e) Speichern und Laden mitten im Tag
plan = {"10:00": dict(sym="X", side=1, stop=99.0, tp=103.0)}
day = flat_day()
acc = Konto(1000); eng = TageszielEngine(Skript(plan), acc); eng.start_day(D, {}); eng.on_bars({"X": day.iloc[:10]})
assert acc.pos is not None
st = json.loads(json.dumps(dict(acc=acc.to_dict(), eng=eng.to_dict(), trades=acc.trades)))
acc2 = Konto.from_dict(st["acc"], st["trades"]); eng2 = TageszielEngine(Skript(plan), acc2); eng2.load(st["eng"])
eng.on_bars({"X": day}); eng2.on_bars({"X": day})
assert acc.trades == acc2.trades and abs(acc.value() - acc2.value()) < 1e-9
print("OK 2e: Zustand speichern/laden mitten im Tag ergibt dasselbe Ergebnis")

# 2f) Variante ohne Tagesziel: kein sicherer Modus
acc = Konto(1000); eng = TageszielEngine(Skript({}), acc, K.OHNE_TAGESZIEL); eng.start_day(D, {})
assert eng.phase == "normal" and eng._risiko_pct() == 0.75
print("OK 2f: Variante ohne Tagesziel")


# ------------------------------------------------------------------ 3 Taktiken
# 3a) VWAP-Rueckkehr: Absturz weit unter den VWAP, gruene Umkehrkerze -> long; Spiegelbild -> short
rows = [(100, 100.3, 99.7, 100, 1e5)] * 12
rows += [(97.2, 97.7, 97.0, 97.6, 2e5)]                                # Index 12 = 10:30, Tief weit unter VWAP, gruen
g = frame(rows)
tac = VwapRueckkehr(); tac.prepare_day(D, {})
s = tac.signal(g.index[12], {"X": g}, {}, sicher=False)
assert s and s["side"] == 1 and s["stop"] < 97.0 and s["tp"] > 99, s
rows_s = [(100, 100.3, 99.7, 100, 1e5)] * 12 + [(102.8, 103.0, 102.3, 102.4, 2e5)]
gs = frame(rows_s)
s2 = tac.signal(gs.index[12], {"Y": gs}, {}, sicher=False)
assert s2 and s2["side"] == -1 and s2["stop"] > 103.0 and s2["tp"] < 101, s2
assert tac.signal(g.index[11], {"X": g}, {}, sicher=False) is None     # ohne Ueberdehnung kein Signal
print("OK 3a: VWAP-Rueckkehr long und short")

# 3b) ORB beidseitig: Ausbruch nach unten mit Volumen -> short, Stop Range-Mitte
hist = pd.concat([flat_day(100, d=dd) for dd in [date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 9),
                                                   date(2026, 12, 10), date(2026, 12, 11)]])
orb = OrbBeidseitig()
base = orb.prepare_day(D, {"X": hist})
assert "X" in base
rows = [(100, 100.6, 99.4, 100, 3e5)] * 6                              # Range 99,4-100,6, Volumen 3x
rows += [(99.5, 99.6, 99.0, 99.1, 5e5)]                                # 10:00 schliesst unter ORL, Volumen hoch
g = frame(rows)
s = orb.signal(g.index[6], {"X": g}, base, sicher=False)
assert s and s["side"] == -1 and abs(s["stop"] - 100.0) < 1e-9 and s["tp_r"] == 2.0, s
assert orb.signal(g.index[6], {"X": g}, base, sicher=False) is None   # je Titel und Richtung nur einmal
print("OK 3b: ORB beidseitig short, Stop Range-Mitte, nur ein Ausbruch je Richtung")

# 3c) Backtest-Schleife auf synthetischen Tagen laeuft und haelt nie ueber Nacht
data = {"X": pd.concat([flat_day(100, d=dd) for dd in pd.bdate_range("2026-11-02", "2026-11-25").date])}
for T in (VwapRueckkehr, OrbBeidseitig):
    acc, tage = K.run_backtest(T(), data, skip_days=5)
    assert acc.pos is None and len(tage) > 5
print("OK 3c: Backtest-Schleife, nie ueber Nacht")

print("ALLE TAGESZIEL-TESTS BESTANDEN")
