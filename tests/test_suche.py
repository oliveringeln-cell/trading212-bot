"""Tests für die Taktik-Suche (sim/suche): Rechner, Signale, Zukunftsblick, Bewertung, Mutation, Zufallsmärkte, Siegel.
Künstliche Daten, kein Netzwerk, keine Datenbank, kein Broker.   Start:  python tests/test_suche.py"""
import json, os, pathlib, subprocess, sys, tempfile, time
from dataclasses import replace
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
T0 = time.time()
TMP = pathlib.Path(tempfile.mkdtemp())
os.environ["SUCHE_DIR"] = str(TMP / "suche")
os.environ["FORSCHUNG_DIR"] = str(TMP / "gibt-es-nicht")
os.environ["KERZEN_DB"] = str(TMP / "gibt-es-nicht.db")

import numpy as np
import pandas as pd

from sim.suche import bausteine as bs, bericht, daten, mutation as mu, protokoll, pruefung, rechner, siegel, suche, welten, wertung, zufall, zukunft
from sim.suche.daten import Reihe, tag
from sim.suche.welten import Korb

assert "app.trading212_client" not in sys.modules
rng = np.random.default_rng(7)


def kerzen(von, bis, seed, mittel=0.0004, schw=0.011, open_echt=True, start=100.0):
    """Zufallskerzen an allen Wochentagen (mit ein paar Feiertagen)."""
    r = np.random.default_rng(seed)
    t = pd.bdate_range(von, bis)
    t = t[r.random(len(t)) > 0.02]
    s = schw * np.exp(0.5 * np.sin(np.arange(len(t)) / 90))              # ruhige und wilde Zeiten
    c = start * np.exp(np.cumsum(r.normal(mittel, s)))
    pc = np.concatenate([[start], c[:-1]])
    o = pc * np.exp(r.normal(0, s / 3)) if open_echt else pc
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c), low=np.minimum(o, c), close=c, adj=c, volume=1.0), index=t)


def roh(symbol):
    """Ersatz für die Dateien auf der Platte."""
    nr = sum(ord(x) * 31 ** i for i, x in enumerate(symbol)) % 100000
    ende = "2023-12-29"
    if symbol in ("^IRX", "^TNX"):
        t = pd.bdate_range("1980-01-01", ende)
        return pd.DataFrame(dict(close=4 + 2 * np.sin(np.arange(len(t)) / 700)), index=t)
    if symbol == "FRED_GELDMARKT_DE":
        t = pd.date_range("1980-01-01", ende, freq="MS")
        return pd.DataFrame(dict(close=3 + np.sin(np.arange(len(t)) / 40)), index=t)
    if symbol == "BBK_USDDEM":
        return kerzen("1980-01-01", "1998-12-30", nr, 0, 0.005, start=2.0)[["close"]]
    if symbol == "BBK_EURUSD":
        return kerzen("1999-01-04", ende, nr, 0, 0.005, start=1.15)[["close"]]
    if symbol == "BBK_GOLDDEM":
        return kerzen("1980-01-01", "1998-12-30", nr, 0.0001, 0.008, start=20000.0)[["close"]]
    if symbol == "^GSPC":
        a, b = kerzen("1980-01-01", "1984-12-31", nr, open_echt=False), kerzen("1985-01-01", ende, nr + 1)
        b[["open", "high", "low", "close", "adj"]] *= a["close"].iloc[-1] / 100
        return pd.concat([a, b])
    if symbol == "^SP500TR":
        d = roh("^GSPC")
        d["close"] *= np.exp(0.02 / 252 * np.arange(len(d)))
        return d[d.index >= "1988-01-04"]
    if symbol == "^NDX":
        return kerzen("1985-10-01", ende, nr, 0.0006, 0.015)
    if symbol == "^IXIC":
        d = kerzen("1980-01-01", ende, nr, 0.0005, 0.012)
        return pd.concat([d, kerzen("1985-10-01", "1985-10-01", 1)]).sort_index()
    return kerzen("2010-10-01" if ".DE" in symbol or ".PA" in symbol else "2000-08-30" if symbol == "GC=F" else "1990-01-02", ende, nr)


# ------------------------------------------------------------------ 1 Rechner: von Hand, schnell gegen langsam
on, idt = np.array([[1.0], [1.10], [1.0]]), np.array([[1.10], [1.0], [0.5]])
r = rechner.einfach(on, idt, [[1.0], [1.0], [0.0]], 0.0, kosten=0.2)             # 0,1 % je Seite
kauf = 1 / 1.001
assert abs(r["konto"][0] - kauf * 1.10) < 1e-12 and abs(r["konto"][2] - kauf * 1.10 * 1.10 * 0.999) < 1e-12   # vor dem Absturz verkauft
assert r["verkaeufe"] == 1 and abs(r["umsatz"] - (kauf + 1)) < 1e-12
# Handelsschwelle: 8 Punkte Abstand bleiben liegen, 12 Punkte werden gehandelt, 0 verkauft immer
w = [[0.50], [0.58], [0.62], [0.05], [0.0]]
eins = np.ones((5, 1))
r = rechner.einfach(eins, eins, w, 0.10, kosten=0.0)
assert [(t, round(d, 4)) for t, _, d in r["auftraege"]] == [(0, 0.5), (2, 0.12), (3, -0.57), (4, -0.05)], r["auftraege"]
schlimm = 0.0
for K in (1, 2, 5):
    T, A, V = 500, 2, 5
    on, idt = np.exp(rng.normal(0, .006, (T, A, K))), np.exp(rng.normal(.0003, .01, (T, A, K)))
    W = rng.random((T, A, V, K)) * (rng.random((T, A, V, K)) < .7)
    W /= np.maximum(W.sum(-1, keepdims=True), 1)
    for t in range(1, T):
        if rng.random() < .8:
            W[t] = W[t - 1]
    W[rng.random(T) < .3] = np.nan
    h = np.array([0, .05, .1, .2, 0])
    E, u, v = rechner.lauf(on, idt, W, h)
    for a in range(A):
        for x in range(V):
            r = rechner.einfach(on[:, a], idt[:, a], W[:, a, x], h[x])
            schlimm = max(schlimm, np.abs(r["konto"] - E[:, a, x]).max(), abs(r["umsatz"] - u[a, x]))
            assert r["verkaeufe"] == v[a, x]
assert schlimm < 1e-9, schlimm
print(f"OK 1: Rechner stimmt von Hand, schnelle und langsame Rechnung gleich (größte Abweichung {schlimm:.0e})")

# ------------------------------------------------------------------ 2 Kennzahlen und Notbremse
t = np.array([tag("2020-01-01") + i for i in range(731)])
k = rechner.kennzahlen(np.concatenate([np.linspace(1.0, 1.2, 366), np.linspace(1.2, 0.9, 200), np.linspace(0.9, 1.1, 165)]), t, umsatz=4.0, verkaeufe=3)
assert abs(k["dd"] + 25) < 1e-9 and k["jahre_plus"] == 0.5 and abs(k["umsatz_jahr"] - 1.0) < 0.01
assert abs(k["jahr"] - 100 * (1.1 ** (365.25 / 730) - 1)) < 1e-9 and abs(k["calmar"] - k["jahr"] / 25) < 1e-9
assert abs(k["unter_hoch_monate"] - 365 / 30.44) < 0.05
T = 60
idt = np.ones((T, 1)); idt[5] = 0.88; idt[40:] = 1.01
r = rechner.einfach(np.ones((T, 1)), idt, np.ones((T, 1)), 0.0, 0.0, notbremse=(0.10, 20))
assert r["ausgeloest"] == [5] and abs(r["konto"][25] - 0.88) < 1e-12                       # draußen, Konto steht
assert r["auftraege"][1][0] == 6 and r["auftraege"][2][0] == 26, r["auftraege"]            # verkauft am Tag 6, zurück nach 20 Tagen
print("OK 2: Kennzahlen (Rücksetzer, Jahre, längste Zeit unter dem Hoch) und Kill-Switch von Hand geprüft")

# ------------------------------------------------------------------ 3 Daten: Siegel, unechte Eröffnung, Anleihen
daten.quellen.lies_forschung = roh
R = daten.reihen()
assert all(r.tage[-1] < tag("2021-01-01") for r in R.values()), "Kurse nach dem Siegel ausgeliefert"
assert roh("^NDX").index[-1].year == 2023
for falsch in ("bitte", object(), siegel.Schluessel("x")):
    try:
        daten.reihen(falsch)
        raise AssertionError("Siegel ohne Schlüssel offen")
    except siegel.SiegelFehler:
        pass
alt = R["sp500"].tage < tag("1985-01-01")
assert np.array_equal(R["sp500"].handel[alt], R["sp500"].close[alt]) and not np.array_equal(R["sp500"].handel[~alt], R["sp500"].close[~alt])
assert "1980–1984" in R["sp500"].info["eroeffnung"]
assert abs(np.log(R["sp500"].div[R["sp500"].tage > tag("1990-01-01")]).mean() - 0.02 / 252) < 1e-9                          # Dividende aus ^SP500TR
tage = np.arange(0, 3650, 1)
w = daten.anleihe_aus_rendite(tage, np.full(len(tage), 5.0))
assert abs((w[-1] / w[0]) ** (365 / (len(tage) - 1)) - np.exp(0.05)) < 1e-3                 # gleichbleibende Rendite = Zins
w = daten.anleihe_aus_rendite(np.array([0, 1]), np.array([5.0, 6.0]))
assert -0.076 < w[1] / w[0] - 1 < -0.072                                                   # 1 Punkt mehr Rendite = rund -7,4 % Kurs
assert abs(daten.geldmarkt_aus_zins(np.array([0, 360]), np.array([3.6, 0]))[1] - 103.6) < 1e-9
print("OK 3: Lader schneidet am Siegel ab, unechte Eröffnung wird zum Schluss gehandelt, Anleihen- und Zinsrechnung stimmen")

# ------------------------------------------------------------------ 4 Signale gegen einfache Nachrechnung, Zeitpunkt der Signale
nd = pd.Series(R["nasdaq"].close, index=daten.kalender(R["nasdaq"].tage))
etf = Korb(welten.handelswelt(R))
we = etf.welt
tk = daten.kalender(we.tage)
x = {"trend": {"laengen": (50, 150, 200)}, "schwankung": {"fenster": 20, "ziel": 15}, "schwelle": {"punkte": 10}}
W = bs.gewichte(x, etf)
anteil = sum((nd > nd.rolling(n).mean()).astype(float) for n in (50, 150, 200)) / 3
schw = 100 * np.log(nd / nd.shift(1)).rolling(20).std() * np.sqrt(252)
soll = anteil * np.minimum(1, 15 / schw)
for i in range(300, we.T, 97):
    vor = soll[soll.index < tk[i]].iloc[-1]                                                # letzter US-Schluss STRENG vor dem Handelstag
    assert abs(W[i, 0] - vor) < 1e-9, (tk[i], W[i, 0], vor)
assert W[:, 1:].max() == 0 and bs.schwelle(x) == 0.10 and bs.zahlen(x) == 6
# Rotation: gegen Nachrechnung mit pandas auf dem Wert in Euro
y = {"rotation": {"monate": (3, 6), "anzahl": 2, "filter": "plus", "gewichtung": "gleich"}, "takt": {"takt": "monat"}, "schwelle": {"punkte": 5}}
W = bs.gewichte(y, etf)
P = pd.DataFrame(we.wert, index=tk, columns=we.rollen)
M = ((P / P.shift(63) - 1) + (P / P.shift(126) - 1)) / 2
erste = [i for i in range(200, we.T) if tk[i].month != tk[i - 1].month]
for i in erste:
    m = M.iloc[i - 1].drop("geldmarkt")
    top = [n for n in m.sort_values(ascending=False).index[:2] if m[n] > 0]
    assert {we.rollen[k]: 0.5 for k in range(we.K) if W[i, k] > 0} == {n: 0.5 for n in top} and abs(W[i].sum() - 0.5 * len(top)) < 1e-12
assert np.isnan(np.delete(W[201:], np.array(erste) - 201, axis=0)).all()                    # an allen anderen Tagen keine Entscheidung
# Ausweichen: freier Teil in Gold und Anleihen über ihrem Durchschnitt, Rest in den Geldmarkt
q = {"trend": {"laengen": (50, 150, 200)}, "ausweich": {"anlagen": ("gold", "anleihen"), "filter": 100}, "geldmarkt": {}, "schwelle": {"punkte": 5}}
W = bs.gewichte(q, etf)
an = (P > P.rolling(100).mean()).shift(1)
geld = (P["geldmarkt"] / P["geldmarkt"].shift(63) - 1 > 0.001).shift(1)
for i in range(300, we.T, 53):
    frei = 1 - W[i, 0]
    g_, b_ = frei / 2 * an["gold"].iloc[i], frei / 2 * an["anleihen"].iloc[i]
    assert np.allclose(W[i, 3:], [g_, b_, (frei - g_ - b_) * geld.iloc[i]]), (i, W[i])
assert (np.nansum(W, 1) <= 1 + 1e-12).all()
# Band: rein erst über Durchschnitt + 3 %, raus erst unter Durchschnitt - 3 %
c = nd.to_numpy()
b, m, drin = bs.ueber_durchschnitt(c, 100, 3), nd.rolling(100).mean().to_numpy(), 0.0
for i in range(len(c)):
    drin = 0.0 if not m[i] > 0 or c[i] < m[i] * 0.97 else 1.0 if c[i] > m[i] * 1.03 else drin
    assert b[i] == drin
print("OK 4: Trend, Schwankung, Rotation, Ausweichen, Geldmarkt, Band und Takt gleich der einfachen Nachrechnung, Signal immer vom Vortag")

# ------------------------------------------------------------------ 5 Zukunftsblick-Test: ehrliche Taktiken bestehen, eine schummelnde fällt auf
bau = lambda X: welten.koerbe(X) + [Korb(welten.handelswelt(X))] + welten.maerkte(X)[:3]
F_C = suche.lade_familie("evolution")
wuerfel = [mu.zufaellig(rng, F_C.raeume[0]) for _ in range(12)]
assert zukunft.pruefe([x, y, q] + wuerfel, bau, R, stichtage=("2002-07-24", "2016-02-11")) == []


def schummel(p, korb):
    W = np.zeros((korb.welt.T, korb.welt.K))
    W[:-1, korb.kern] = (korb.welt.idt[1:, korb.kern] > 1)                                 # kennt schon den nächsten Tag
    return W


bs.registriere("schummel", 1, schummel, lambda p: 0)
assert len(zukunft.pruefe([{"schummel": {}}], bau, R, stichtage=("2016-02-11",))) > 0
del bs.BAUSTEINE["schummel"]
print("OK 5: Zukunftsblick-Test besteht für 15 ehrliche Taktiken und erwischt eine, die den nächsten Tag kennt")

# ------------------------------------------------------------------ 6 Bewertung von Hand
m = wertung.mehrwert(np.array([.10, .10, .05, .05, -.02, 0.9]), np.array([.10, .20, .10, .0, .10, .1]), np.array([.10, .10, -.10, .10, -.10, .1]),
                     np.array([.40, .20, .50, .40, .5, .1]))
assert np.allclose(m, [10 - 2.5, 0, 5, 5, -2, 15]), m                                       # Nachkommen der Formel, letzte Zelle gekappt
st = wertung.Pruefstand(welten.maerkte(R))
hold = {"trend": {"laengen": (50,)}, "schwelle": {"punkte": 5}}
Z = st.zellwerte([hold, x])
assert Z.shape == (2, len(st.zellen)) and np.isfinite(Z).all() and st.lernen.sum() < len(st.zellen)
z_ = Z[0][st.lernen]
assert abs(st.wert(Z, [hold, x])[0] - (0.5 * z_.mean() + 0.5 * np.quantile(z_, .25) - 0.05 * 2)) < 1e-12
# dieselbe Zelle zu Fuß: Nasdaq und S&P 500 von 1998 bis 2002
zu_fuss = []
for kb in st.koerbe[:2]:
    w_ = kb.welt
    k = {}
    for n, W, h in (("t", bs.gewichte(hold, kb), 0.05), ("h", rechner.halten_gewichte(kb), 0.0)):
        e = np.array(rechner.einfach(w_.on, w_.idt, W, h)["konto"])
        a, b = np.searchsorted(w_.tage, tag("1998-01-01")), np.searchsorted(w_.tage, tag("2002-12-31"), side="right") - 1
        s = e[a - 1:b + 1]
        k[n] = ((s[-1] / s[0]) ** (365.25 / (w_.tage[b] - w_.tage[a - 1])) - 1, -(s / np.maximum.accumulate(s) - 1).min())
    zu_fuss.append(100 * (k["t"][0] - max(0, k["h"][0]) * min(1, k["t"][1] / k["h"][1])))
assert abs(Z[0][st.zellen.index(("USA", (1998, 2002)))] - np.clip(zu_fuss, -15, 15).mean()) < 1e-9
print("OK 6: Bewertungsformel von Hand und eine ganze Zelle mit der langsamen Schleife nachgerechnet")

# ------------------------------------------------------------------ 7 Mutation: Nachbarn, Raster, Zucht
A = suche.lade_familie("trend_schwankung")
B = suche.lade_familie("rotation")
assert len(mu.raster(A.raeume[0])) == 540 and len({bs.schluessel(t) for r in B.raeume for t in mu.raster(r)}) == 366
n = {bs.schluessel(t) for t in A.nachbarn(x)}
erwartet = [("trend", "laengen", (50, 100, 150)), ("trend", "laengen", (100, 150, 200)), ("schwankung", "fenster", 10), ("schwankung", "fenster", 40),
            ("schwankung", "ziel", 12), ("schwankung", "ziel", 20), ("schwelle", "punkte", 5), ("schwelle", "punkte", 20)]
assert n == {bs.schluessel(mu._mit(x, *e)) for e in erwartet}
assert len(B.nachbarn({"trend": {"laengen": (50, 150, 200)}, "geldmarkt": {}, "schwelle": {"punkte": 10}})) == 2
raum = F_C.raeume[0]
frei = mu.nachbarn({"trend": {"laengen": (50, 200), "band": 0}, "schwelle": {"punkte": 5}}, raum)
assert sorted(t["trend"]["laengen"] for t in frei if t["schwelle"]["punkte"] == 5 and t["trend"]["band"] == 0) == [(20, 200), (50, 150), (50, 250), (100, 200)]
for _ in range(400):
    a, b = mu.zufaellig(rng, raum), mu.zufaellig(rng, raum)
    for t in (a, mu.mutiere(rng, a, raum), mu.kreuze(rng, a, b)):
        assert "schwelle" in t and any(bs.BAUSTEINE[k]["stufe"] == 1 for k in t)
        assert all(p in raum[k] and (all(l in raum[k][p].leiter for l in v) and len(set(v)) == len(v) if isinstance(raum[k][p], mu.Frei) else v in raum[k][p])
                   for k, ps in t.items() for p, v in ps.items()), t
        assert bs.aus_json(bs.schluessel(t)) == t


class Attrappe:
    """Prüfstand, der nur zählt: besser, je näher die Trendlängen an 100 liegen."""
    def zellwerte(self, ts):
        return np.array([[-abs(np.mean(t.get("trend", {"laengen": (900,)})["laengen"]) - 100)] for t in ts], float)

    def wert(self, Z, ts, nur_lernen=True):
        return Z[:, 0]


alle, Z = mu.evolution(raum, Attrappe(), np.random.default_rng(1), F_C.start, 20, 10, 10)
assert len(alle) == 200 == len({bs.schluessel(t) for t in alle}) and Z.max() == 0 and Z[:20].mean() < Z[-20:].mean()
assert [bs.schluessel(t) for t in mu.evolution(raum, Attrappe(), np.random.default_rng(1), F_C.start, 20, 10, 10)[0]] == [bs.schluessel(t) for t in alle]
print("OK 7: Raster 540 und 366 Varianten, Nachbarn genau ein Schritt, Mutationen immer gültig, Zucht zählt richtig und findet das Ziel")

# ------------------------------------------------------------------ 8 Zufallsmärkte
Q = zufall.Quelle(R)
Z1, Z2 = Q.mische(np.random.default_rng(3)), Q.mische(np.random.default_rng(3))
Z3 = zufall.Quelle(R, "zusatzprobe").mische(np.random.default_rng(3))
for n in Q.namen:
    a, b = R[n], Z1[n]
    assert np.array_equal(b.close, Z2[n].close) and not np.array_equal(b.close, Z3[n].close)
    assert abs(len(a.tage) - len(b.tage)) < 0.02 * len(a.tage) and b.tage[-1] < tag("2021-01-01") and (np.diff(b.tage) > 0).all()
    for c in (b, Z3[n]):
        assert abs(np.log(a.tr[-1] / a.tr[0]) / (len(a.tage) - 1) - np.log(c.tr[-1] / c.tr[0]) / (len(c.tage) - 1)) < 1e-12, n   # gleicher Mittelwert
assert not ((Z1["gold"].tage >= tag("1998-12-31")) & (Z1["gold"].tage < tag("2000-08-30"))).any()                              # Goldlücke bleibt
gem = np.intersect1d(Z1["dax"].tage, Z1["cac"].tage)
# alle Märkte ziehen dasselbe Stück: Wer am selben echten Tag gehandelt hat, tut es auch im Zufallsmarkt
assert len(gem) > 0.93 * len(Z1["dax"].tage)
assert zufall.p_wert(2.0, [1.0] * 99) == 0.01 and zufall.p_wert(1.0, [1.0] * 99) == 1.0
# Schwankungs-Schübe bleiben am selben Datum, die Richtung nicht
ta = np.arange(tag("1995-01-01"), tag("2020-12-01"), 60)
def sc(r_):
    x_ = np.concatenate([[0.0], np.diff(np.log(r_.close))])
    return np.array([x_[(r_.tage >= a_) & (r_.tage < a_ + 60)].std() for a_ in ta]), np.array([x_[(r_.tage >= a_) & (r_.tage < a_ + 60)].sum() for a_ in ta])
(sa, ra), (sb, rb) = sc(R["ftse"]), sc(Z1["ftse"])
assert np.corrcoef(sa, sb)[0, 1] > 0.6 and abs(np.corrcoef(ra, rb)[0, 1]) < 0.3
welten.koerbe(Z1), welten.maerkte(Z3)
print("OK 8: Zufallsmärkte: gleiche Zeit, gleicher Mittelwert, wiederholbar, nichts nach 2020")

# ------------------------------------------------------------------ 9 Ganzer Ablauf im Kleinen: eingebauter Trend wird gefunden, Zufall nicht
def trendmarkt(seed, trend_):
    """Markt mit langen Auf- und Abwärtsphasen (trend_=True) oder ohne."""
    r = np.random.default_rng(seed)
    t = pd.bdate_range("2000-01-03", "2020-12-31").to_numpy().astype("datetime64[D]").astype(np.int64)
    phase = np.repeat(r.permutation(np.resize([1.0, 1.0, -1.0], len(t) // 250 + 1)), 250)[:len(t)] * (0.0015 if trend_ else 0.0)
    c = 100 * np.exp(np.cumsum(0.0002 + phase + r.normal(0, 0.009, len(t))))
    return Reihe("sp500", t, np.concatenate([[100.0], c[:-1]]), c, np.ones(len(t)))


mini = suche.Familie(name="mini", titel="Mini", warum="Test", raeume=[{"trend": {"laengen": [(20,), (50,), (100,), (200,)]}, "schwelle": {"punkte": [5, 10]}}],
                     welten=lambda X: [Korb(welten.einzelmarkt(X["sp500"], "USA"))], handel=lambda X: Korb(welten.einzelmarkt(X["sp500"], "USA")))
p = {}
for art in (True, False):
    RM = {"sp500": trendmarkt(11, art)}
    e = suche.durchlauf(mini, RM, np.random.default_rng(0))
    qm = zufall.Quelle(RM)
    z_ = [suche.durchlauf(mini, qm.mische(np.random.default_rng([5, i])), None)["statistik"] for i in range(19)]
    p[art] = zufall.p_wert(e["statistik"], z_)
    assert e["varianten"] == 8 and len(e["top"]) == 8
assert p[True] <= 0.05 and p[False] > 0.05, p
RM = {"sp500": trendmarkt(11, True)}
e = suche.durchlauf(mini, RM, np.random.default_rng(0))
tor = pruefung.gates(mini, e["bester"], mini.handel(RM), *pruefung.PRUEFEN)
v = pruefung.vollbild(mini, e["bester"], RM, *pruefung.PRUEFEN)
assert set(tor["gates"]) == {"calmar", "dd", "jahre", "nachbarn", "kosten2", "trades"} and v["gates"]["ergebnis"] == tor["ergebnis"]
assert abs(v["zusatz"]["einsatz_50"]["dd"]) < abs(tor["ergebnis"]["dd"]) and len(v["verlauf"]["taktik"]) == 96
json.dumps(v)
ruhig = {m: 1.01 ** (i + 1) * (0.995 if i % 5 == 4 else 1) for i, m in enumerate(v["verlauf"]["halten"])}
s_ = pruefung.vorsprung(dict(v["verlauf"], taktik=ruhig), "halten")                        # 1 % jeden Monat, fast ohne Rücksetzer
gleich = pruefung.vorsprung(dict(v["verlauf"], taktik=v["verlauf"]["halten"]), "halten")
assert s_["dd"] > 0.99 and s_["calmar"] > 0.99 and gleich["calmar"] == gleich["rendite"] == 0
print(f"OK 9: Ganzer Ablauf im Kleinen: eingebauter Trend p = {100 * p[True]:.0f} %, Markt ohne Trend p = {100 * p[False]:.0f} %")

# ------------------------------------------------------------------ 10 Siegel: genau ein Blick
siegel.ORDNER = TMP / "siegel"
gut = dict(gates_bestanden=True, p=0.02, p_grenze=0.05, zufall_bestanden=True, varianten=8)


def abgelehnt(f, *a, **kw):
    try:
        f(*a, **kw)
    except siegel.SiegelFehler:
        return True
    return False


assert abgelehnt(siegel.festschreiben, "mini", e["bester"], dict(gut, gates_bestanden=False))
assert abgelehnt(siegel.festschreiben, "mini", e["bester"], dict(gut, p=0.06))
assert abgelehnt(siegel.festschreiben, "mini", e["bester"], dict(gut, zufall_bestanden=False))
assert abgelehnt(siegel.festschreiben, "mini", e["bester"], {k: v for k, v in gut.items() if k != "zufall_bestanden"})   # Angabe vergessen
assert abgelehnt(siegel.oeffnen, "mini", lambda *a: {}, git_pruefen=False)                  # ohne Kandidat
siegel.festschreiben("mini", e["bester"], gut)
assert abgelehnt(siegel.festschreiben, "mini", x, gut)                                      # nachträglich tauschen geht nicht
assert abgelehnt(siegel.oeffnen, "mini", lambda *a: {})                                     # nicht committet
gesehen = []


def rechne(taktik, s):
    gesehen.append((taktik, daten.reihen(s)["nasdaq"].tage[-1] > tag("2023-12-01")))
    return dict(ok=1)


d = siegel.oeffnen("mini", rechne, git_pruefen=False)
assert gesehen == [(e["bester"], True)] and d["ergebnis"] == dict(ok=1) and siegel.lies("mini")["geoeffnet"]
assert abgelehnt(siegel.oeffnen, "mini", rechne, git_pruefen=False) and len(gesehen) == 1   # zweiter Blick verweigert
assert daten.reihen()["nasdaq"].tage[-1] < tag("2021-01-01")                                # danach wieder zu
siegel.festschreiben("kaputt", e["bester"], gut)
try:
    siegel.oeffnen("kaputt", lambda *a: 1 / 0, git_pruefen=False)
except ZeroDivisionError:
    pass
assert abgelehnt(siegel.oeffnen, "kaputt", rechne, git_pruefen=False)                       # auch nach einem Absturz kein zweiter Versuch


# Der Commit allein reicht nicht: Genau dieser Inhalt muss auf GitHub liegen. „GitHub“ ist hier ein leerer Ordner nebenan.
def git(*a, wo=None):
    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false", *a],
                   cwd=wo or KOPIE, check=True, capture_output=True, text=True)


def grund():
    """Warum das Siegel zu bleibt. Leer = es ging auf."""
    try:
        siegel.oeffnen("github", lambda taktik, s: gesehen.append("github") or dict(ok=1))
    except siegel.SiegelFehler as fehler:
        return str(fehler)
    return ""


KOPIE, GITHUB, WEG = TMP / "kopie", TMP / "github.git", TMP / "github-weg.git"
git("init", "--quiet", "--bare", str(GITHUB), wo=TMP)
git("init", "--quiet", str(KOPIE), wo=TMP)
git("checkout", "--quiet", "-b", "suche")
git("remote", "add", "origin", str(GITHUB))
vorher = siegel.ORDNER, siegel.GITHUB
siegel.ORDNER, siegel.GITHUB = KOPIE / "siegel", GITHUB.name
datei = siegel.festschreiben("github", e["bester"], gut)
assert "noch nicht committet" in grund()
git("add", "."), git("commit", "--quiet", "-m", "festgeschrieben")
assert "nicht auf GitHub" in grund()                                                        # den Zweig gibt es dort noch gar nicht
git("push", "--quiet", "origin", "suche")
datei.write_text(datei.read_text(encoding="utf-8").replace('"varianten": 8', '"varianten": 9'), encoding="utf-8")
git("commit", "--quiet", "-am", "nachträglich geändert")
assert "nicht auf GitHub" in grund()                                                        # dort liegt eine andere Fassung
git("push", "--quiet", "origin", "suche")
git("checkout", "--quiet", "-b", "anderer")
assert "nicht auf GitHub" in grund()                                                        # dieser Zweig ist nicht dort
git("checkout", "--quiet", "--detach", "suche")
assert "nicht auf GitHub" in grund()                                                        # gar kein Zweig
git("checkout", "--quiet", "suche")
git("fetch", "--quiet", "origin", "suche")                                                  # der letzte Abruf passt noch ...
GITHUB.rename(WEG)
assert "nicht auf GitHub" in grund()                                                        # ... aber keine Antwort heißt nein
WEG.rename(GITHUB)
echt = subprocess.run


def haengt(befehl, **k):
    if "fetch" in befehl:
        raise subprocess.TimeoutExpired(befehl, 90)
    return echt(befehl, **k)


subprocess.run = haengt
assert "nicht auf GitHub" in grund()                                                        # GitHub antwortet nicht rechtzeitig: nein
subprocess.run = echt
siegel.GITHUB = "github.com"
assert "nicht auf GitHub" in grund()                                                        # „origin“ ist nur ein Ordner auf diesem Rechner
siegel.GITHUB = GITHUB.name
richtig = datei.read_bytes()
git("update-index", "--skip-worktree", "siegel/github.json")
datei.write_bytes(richtig.replace(b'"varianten": 9', b'"varianten": 7'))
assert siegel._committet(datei) and "nicht auf GitHub" in grund()                           # Änderung vor git versteckt
datei.write_bytes(richtig)
git("update-index", "--no-skip-worktree", "siegel/github.json")
assert "github" not in gesehen and siegel.lies("github")["geoeffnet"] is None
git("tag", "suche")
assert siegel._auf_github(datei)                                                            # ein Kennzeichen mit dem Namen des Zweigs stört nicht
git("checkout", "--quiet", "-b", "hier-anders", "--track", "origin/suche")
assert siegel._auf_github(datei)                                                            # der Zweig darf auf GitHub anders heißen
git("checkout", "--quiet", "-b", "prüfung-Á")
git("push", "--quiet", "origin", "prüfung-Á")
assert siegel._auf_github(datei)                                                            # Umlaute im Namen
assert grund() == "" and gesehen.count("github") == 1 and "schon geöffnet" in grund()       # alles beisammen: geht auf, genau einmal
siegel.ORDNER, siegel.GITHUB = vorher
print("OK 10: Siegel öffnet nur mit bestandenen Gates, p <= 5 % und genau der Fassung, die auf GitHub liegt, und nur einmal")

# ------------------------------------------------------------------ 11 Bericht: spätere Ausführung, Hebel-Nachbau, ganzer Text
nq, gm, z2 = R["nasdaq"], R["geldmarkt_us"], bericht.zweifach(R)
i = 5000
zins = np.interp(nq.tage[i], gm.tage, gm.close) / np.interp(nq.tage[i - 1], gm.tage, gm.close) - 1
r1, r2 = nq.tr[i] / nq.tr[i - 1] - 1, z2.close[i] / z2.close[i - 1] - 1
assert abs(r2 - (2 * r1 - zins - 0.006 * (nq.tage[i] - nq.tage[i - 1]) / 365)) < 2e-5       # doppelte Bewegung minus Zins und Gebühr
assert abs(z2.handel[i] / z2.close[i - 1] - 1 - 2 * (nq.handel[i] / nq.close[i] * nq.tr[i] / nq.tr[i - 1] - 1)) < 1e-12
t = bericht.ausfuehrung(A, x, R)
regel = pruefung.gates(A, x, A.handel(R), *pruefung.PRUEFEN)["ergebnis"]
assert t[3] == f"| nächste Eröffnung (Regel) | {bericht.z(regel['monat'])} % | {bericht.z(regel['dd'], 1)} % | {bericht.z(regel['calmar'])} |" and len(t) == 7
assert "Noch nicht gerechnet" in bericht.text(A, R)
protokoll.speichere(A.name, "suche", dict(zukunftsblick="bestanden"))
protokoll.speichere(A.name, "pruefen", dict(gewaehlt=x, bestanden=True, glatt_lernen=1.0, glatt_gesamt=0.5, zahl_bestanden=1, liste=[0]))
protokoll.speichere(A.name, "zufall", dict(zusatzprobe=dict(p=0.2, n=500, mitte=-2.0, p95=-0.8)))
t = bericht.text(replace(A, welten=lambda X: welten.maerkte(X)[:2]), R)
for teil in ("Zufallsvergleich (zusatzprobe): p = 20,0 % aus 500 Suchen", "**Prüfen 2013–2020", "**Ausführung, 2013–2020**", "**Ganze Geschichte in Euro", "**Lange Rechnung", "**Anhang Hebel", "**Große Einbrüche**", "Siegel: zu."):
    assert teil in t, teil
assert not any(j in t for j in ("nan", "2021", "2022", "2023"))                             # nichts aus der versiegelten Zeit
print("OK 11: Bericht rechnet spätere Ausführung und 2x-Nachbau richtig und zeigt nichts aus der versiegelten Zeit")

# ------------------------------------------------------------------ 12 Zufallsvergleich: Abbruch kostet höchstens ein Zehntel
from sim.suche import __main__ as befehle
gerechnet, echte_laeufe = [], zufall.laeufe


def wackelig(familie, n, art, prozesse, ab=0, melde=None, sichern=None):
    """Wie zufall.laeufe, aber ohne Prozesse. Bricht beim ersten Mal nach 12 von 20 Suchen ab."""
    out = []
    for i in range(n):
        if len(gerechnet) == 12 and ab == 0:
            raise MemoryError
        gerechnet.append(ab + i)
        out.append(dict(nummer=ab + i, statistik=float(ab + i), lernen=0.0, varianten=1, bester=x))
        if (i + 1) % 2 == 0:
            sichern(out)
    return out


zufall.laeufe = wackelig
befehl = ["zufall", A.name, "--n", "20"]
try:
    befehle.main(befehl)
    raise AssertionError("Abbruch nicht gemeldet")
except MemoryError:
    pass
assert "zufall" not in protokoll.lade(A.name, "zufall") and len(protokoll.lade(A.name, "zufall_teil")["zufall"]) == 12    # nichts Halbes als Ergebnis
assert befehle.main(befehl) == 0 and gerechnet == list(range(20))                           # weiter bei Nummer 12, nichts doppelt
z_ = protokoll.lade(A.name, "zufall")["zufall"]
assert z_["n"] == 20 and [l["nummer"] for l in z_["laeufe"]] == list(range(20)) and z_["p"] == 20 / 21                # 19 von 20 sind mindestens 0,5
assert befehle.main(befehl) == 0 and len(gerechnet) == 20                                   # fertig heißt fertig
assert protokoll.lade(A.name, "zufall")["zusatzprobe"]["n"] == 500                            # der andere Vergleich bleibt stehen
zufall.laeufe = echte_laeufe
print("OK 12: Zufallsvergleich geht nach einem Abbruch weiter, ein halber Vergleich gilt nie als Ergebnis")

assert "app.trading212_client" not in sys.modules
print(f"\nALLE SUCHE-TESTS BESTANDEN ({time.time() - T0:.0f} s)")
