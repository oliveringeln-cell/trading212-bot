"""Tests fuer die Einzelaktien-Suche (sim/aktien): Signaltage, Ausfuehrung, Kosten, kein Blick in die
Zukunft, Mitglieder-Ketten. Synthetische Daten, kein Netzwerk.   Start:  python tests/test_aktien_rechnen.py"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from sim.aktien import rechnen as r
from sim.aktien import daten as d
from sim.aktien import suche as s

# 1 Signaltage = letzte Handelstage je Monat
tage = pd.bdate_range("2020-01-01", "2020-04-30")
st = r.signaltage(tage)
assert [tage[i].strftime("%m-%d") for i in st] == ["01-31", "02-28", "03-31"], [tage[i] for i in st]
print("OK 1: Signaltage")

# 2 Ausfuehrung zur Eroeffnung, Kosten je Seite, Trades
T = 10
O = np.full((T, 2), 100.0); C = np.full((T, 2), 100.0)
O[5:, 0] = 110; C[5:, 0] = 110      # Titel 0 springt ab Tag 5
werte, tr = r.simulieren(O, C, np.array([2, 6]), [np.array([0]), np.array([1])], 0.0025, T - 1)
v2 = 1 - 0.0025                                 # Kauf an Tag 2
assert abs(werte[0] - v2) < 1e-12
v6 = v2 * 1.10                                  # Bewertung zur Eroeffnung Tag 6
v6 -= 0.0025 * 2 * v6                           # 100 % verkaufen + 100 % kaufen
assert abs(werte[-1] - v6) < 1e-12 and tr == 1, (werte, tr)
w0, _ = r.simulieren(O, C, np.array([2]), [np.zeros(0, int)], 0.0025, T - 1)
assert np.allclose(w0, 1.0)                     # in Geld: keine Kosten, kein Ertrag
print("OK 2: Eroeffnung, Kosten, Trades, Geld")

# 3 Kein Blick in die Zukunft: Kurse nach dem Signaltag aendern die Punkte am Signaltag nicht
rng = np.random.default_rng(1)
P = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, (600, 30)), axis=0))
for art in ("momentum", "schwankung", "hoch", "kombi"):
    a, oka = r.merkmale(P, art, 189)
    Q = P.copy(); Q[401:] *= rng.uniform(0.5, 2.0, Q[401:].shape)
    b, okb = r.merkmale(Q, art, 189)
    assert np.allclose(a[..., :401, :], b[..., :401, :], equal_nan=True) and (oka[:401] == okb[:401]).all(), art
print("OK 3: kein Blick in die Zukunft (alle vier Signale)")

# 4 Momentum 12-1 = Schluss[t-21] / Schluss[t-273] - 1
w, ok = r.merkmale(P, "momentum", 252)
t = 500
assert abs(w[t, 3] - (P[t - 21, 3] / P[t - 273, 3] - 1)) < 1e-12 and ok[t, 3] and not ok[200, 3]
lv, _ = r.merkmale(P, "schwankung", 252)
ret = P[t - 251: t + 1, 3] / P[t - 252: t, 3] - 1
assert abs(-lv[t, 3] - ret.std(ddof=1)) < 1e-12
print("OK 4: Momentum- und Schwankungswert")

# 5 Auswahl: hoechste Punkte, NaN nie
p = np.array([[1.0, np.nan, 3.0, 2.0]])
assert r.auswahl(p, 2)[0].tolist() == [2, 3] and r.auswahl(p, None)[0].tolist() == [0, 2, 3]
print("OK 5: Auswahl")

# 6 Kennzahlen: Rueckgang und Jahre
tg = pd.bdate_range("2020-01-01", periods=4)
k = r.kennzahlen(np.array([1.0, 0.8, 1.2, 1.1]), tg, 3)
assert abs(k["dd"] - 0.2) < 1e-12 and k["trades"] == 3
print("OK 6: Kennzahlen")

# 7 Mitglieder-Ketten: Umbenennung verfolgt, neu vergebener Ticker erkannt
iv = pd.DataFrame([
    ("HWP", "Hewlett-Packard", "1996-01-02", "2002-05-06"),
    ("HPQ", "Hewlett-Packard", "2002-05-06", None),
    ("T", "AT&T Corp.", "1996-01-02", "2005-11-21"),
    ("SBC", "SBC Communications", "1996-01-02", "2005-12-01"),
    ("T", "AT&T Inc.", "2005-12-01", None),
    ("BRK.B", "Berkshire", "2010-02-16", None),
], columns=["ticker", "company", "start_date", "end_date"])
ch = pd.DataFrame([
    ("2002-05-06", "remove", "HWP", "rename", "HPQ"),
    ("2005-11-21", "remove", "T", "acquired", "SBC"),
    ("2005-12-01", "remove", "SBC", "rename", "T"),
], columns=["date", "action", "ticker", "reason", "related"])
x = d.intervalle(iv, ch).set_index(["ticker", "company"])
assert x.loc[("HWP", "Hewlett-Packard"), "symbol"] == "HPQ"
assert x.loc[("SBC", "SBC Communications"), "symbol"] == "T" and not x.loc[("SBC", "SBC Communications"), "neu_vergeben"]
assert x.loc[("T", "AT&T Corp."), "neu_vergeben"]
assert x.loc[("BRK.B", "Berkshire"), "symbol"] == "BRK-B"
print("OK 7: Umbenennungen, neu vergebene Ticker, Yahoo-Symbol")

# 8 Gitter und Nachbarn
assert len(s.varianten()) == 60
nb = s.nachbarn(dict(N=5, W=252, F=0))
assert sorted(map(s.key, nb)) == [(5, 189, 0), (5, 252, 100), (5, 315, 0), (10, 252, 0)]
print("OK 8: 60 Varianten, Nachbarn")

# 9 Auswahlregel: Mitte der Region, nicht der Einzelbeste
lern = {s.key(v): 0.0 for v in s.varianten()}
pruef = {s.key(v): 0.1 for v in s.varianten()}
lern[(5, 189, 0)] = 1.0; pruef[(5, 189, 0)] = 9.0           # Spitze ohne gute Nachbarn
for v in [dict(N=15, W=252, F=150)] + s.nachbarn(dict(N=15, W=252, F=150)):
    pruef[s.key(v)] = 1.0
lern[(15, 252, 150)] = 0.9
k, med = s.waehlen(lern, pruef)
assert k == (15, 252, 150) and med == 1.0, (k, med)
print("OK 9: Auswahl nach Median der Region")

# 10 Eingabe bleibt unveraendert (2026-12-27: pandas 2.2.3 auf Python 3.14 hat Kurse ueberschrieben)
X = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, (3000, 300)), axis=0)); X[rng.random(X.shape) < 0.1] = np.nan
X0 = X.copy()
for art in ("momentum", "schwankung", "hoch", "kombi"):
    for w in (189, 252, 315):
        r.merkmale(X, art, w)
assert np.array_equal(X, X0, equal_nan=True), "merkmale hat die Eingabe veraendert (pandas/numpy zu alt fuer dieses Python?)"
print("OK 10: Eingabe unveraendert")

# 11 Sitzwechsel ("domicile"): der Ersatz im Index ist kein Nachfolger (Nachpruefung PR #24)
iv2 = pd.DataFrame([
    ("ACE", "ACE Limited", "1996-01-02", "2008-07-18"),
    ("MA", "Mastercard", "2008-07-18", None),
], columns=["ticker", "company", "start_date", "end_date"])
ch2 = pd.DataFrame([("2008-07-18", "remove", "ACE", "domicile", "MA")],
                   columns=["date", "action", "ticker", "reason", "related"])
x2 = d.intervalle(iv2, ch2).set_index(["ticker", "company"])
assert x2.loc[("ACE", "ACE Limited"), "symbol"] == "ACE", x2
assert x2.loc[("ACE", "ACE Limited"), "kette"] != x2.loc[("MA", "Mastercard"), "kette"]
print("OK 11: Sitzwechsel ist keine Umbenennung")

# 12 Zufallsvergleich: Titel j bekommt den Signalverlauf eines anderen Titels (Nachpruefung PR #31)
class _R: pass
R = _R(); R.werte = {189: np.arange(12.0).reshape(3, 4)}
R.ok = {189: np.array([[1, 1, 1, 0], [1, 1, 1, 1], [0, 1, 1, 1]], bool)}
R.ok_merkmal = {189: np.array([[1, 1, 1, 1], [1, 0, 1, 1], [1, 1, 1, 1]], bool)}
perm = np.array([1, 0, 3, 2])
pt = s.tausch_punkte(R, 189, perm)
assert pt[0, 0] == 1.0 and pt[0, 1] == 0.0 and np.isnan(pt[0, 3]), pt      # fremder Wert, eigene Mitgliedschaft
assert np.isnan(pt[1, 0]) and pt[1, 1] == 4.0, pt                           # fremder Verlauf ohne Wert: nicht waehlbar
assert np.isnan(pt[2, 0]) and pt[2, 2] == 11.0, pt
R.werte[189] = np.stack([R.werte[189], -R.werte[189]])                         # kombi: (2, Tage, Titel)
assert s.tausch_punkte(R, 189, perm).shape == (3, 4)
assert s.umschlag([np.array([1, 2]), np.array([2, 3]), np.zeros(0, int), np.array([4, 5])]) == 0.5
assert s.umschlag([np.array([1, 2]), np.array([1, 2])]) == 0.0
print("OK 12: Zufall mit fremdem Signalverlauf, Umschlag")

# 13 Kurse einer anderen Firma unter demselben Symbol fallen weg (Nachpruefung PR #31)
tg = pd.bdate_range("1995-06-01", "2026-01-30")
def _k(von):
    i = tg[tg >= pd.Timestamp(von)]
    return pd.DataFrame({"Open": 10.0, "Close": 10.0}, index=i)
kurse = {"^GSPC": _k("1995-06-01"), "EURUSD=X": _k("1995-06-01"), "SW": _k("2008-06-17"), "GAP": _k("1995-06-01"),
         "OK": _k("1995-06-01"), "SPAET": _k("2010-01-04"), "MAR": _k("1998-03-23")}
ivm = pd.DataFrame([
    ("WRK", "WestRock", "2015-07-02", "2024-07-08", "rename", 0, "SW", False),
    ("SW", "Smurfit Westrock", "2024-07-08", pd.NaT, None, 0, "SW", False),
    ("GAP", "Great Atlantic & Pacific", "1996-01-02", "2000-08-30", "market cap", 1, "GAP", False),
    ("OK", "Echt", "1996-01-02", pd.NaT, None, 2, "OK", False),
    ("SPAET", "Kurs einer spaeteren Firma", "1999-01-04", "2012-01-03", "market cap", 3, "SPAET", False),
    ("MAR", "Marriott", "1996-01-02", pd.NaT, None, 4, "MAR", False),
], columns=["ticker", "company", "start", "ende", "grund", "kette", "symbol", "neu_vergeben"])
ivm["start"], ivm["ende"] = pd.to_datetime(ivm["start"]), pd.to_datetime(ivm["ende"])
mk = d.Markt.bauen(ivm, kurse)
spalte = {t: mk.mitglied[:, mk.titel.index(t)] for t in mk.titel}
tm = mk.tage
assert not spalte["SW"][tm < pd.Timestamp("2024-07-08")].any(), "SW vor 2024-07-08 ist Smurfit Kappa"
assert spalte["SW"][tm >= pd.Timestamp("2024-07-08")].all()
assert not spalte["GAP"].any(), "GAP gehoert heute The Gap"
assert not spalte["SPAET"].any(), "Mitgliedszeit beginnt Jahre vor dem ersten Kurs: fremde Firma"
assert spalte["OK"][tm >= pd.Timestamp("1996-01-02")].all()
assert spalte["MAR"][tm >= pd.Timestamp("1998-03-23")].all(), "MAR steht unter den Ausnahmen"
assert mk.info["fremd"].max() >= 1
print("OK 13: fremde Kurse unter SW, GAP und Suchfilter, Ausnahme MAR")

# 14 Zwischenspeicher: neue Fassung von Code oder Liste baut markt.pkl neu
f1 = d.fassung()
assert len(f1) == 16 and f1 == d.fassung()
print("OK 14: Fassung fuer markt.pkl")

print("ALLE AKTIEN-TESTS BESTANDEN")
