"""Tests für Suche 9 „Messung der Schwankung“: Siegel-Schnitt aller neuen Reihen, Tageswerte von Hand, jede Messung und die gelernten Gewichte gegen eine
einfache Nachrechnung, Fehlermaß (ein Viertel geschenkte Zukunft ist genau 25 % des Wegs), Auswahlregel, keine Messung kennt die Zukunft, S20 ist genau
Kandidat A, Gewinn-Probe gegen eine einfache Nachrechnung, Sperre vor Anmeldung und Wahl, einmal alles von vorn bis hinten.
Künstliche Daten, kein Netzwerk, kein Broker.   Start:  python tests/test_suche9.py"""
import atexit, contextlib, io, math, os, pathlib, shutil, sys, tempfile, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
T0 = time.time()
TMP = pathlib.Path(tempfile.mkdtemp())
atexit.register(shutil.rmtree, TMP, ignore_errors=True)                         # hinterlässt nichts
os.environ["SUCHE_DIR"] = str(TMP / "suche")
os.environ["FORSCHUNG_DIR"] = str(TMP / "forschung")
os.environ["KERZEN_DB"] = str(TMP / "gibt-es-nicht.db")

import numpy as np
import pandas as pd

from sim.suche import daten, messung as ms, protokoll, pruefung, quellen, runde9 as r9, siegel, vergleich, welten, zukunft
from sim.suche.bausteine import gewichte
from sim.suche.daten import Reihe, tag
from sim.suche.vergleich import A

assert "app.trading212_client" not in sys.modules
SIEGEL, JAHR = tag("2021-01-01"), math.sqrt(252)
SIEGEL_DATEIEN = sorted((p.name, p.stat().st_mtime) for p in siegel.ORDNER.iterdir())
MERK = {}


# ------------------------------------------------------------------ künstliche Rohdaten
def markt(symbol, von):
    """Kerzen mit echten Tageswegen (20 Schritte). Die Schwankung ändert sich langsam, ist also vorhersagbar. Spalte `wahr`: die Schwankung des Tages."""
    r = np.random.default_rng(sum(ord(x) * 31 ** i for i, x in enumerate(symbol)) % 100000)
    t = pd.bdate_range(von, "2023-12-29")
    t = t[(r.random(len(t)) > 0.02) | (t == "1985-10-01")]
    ruhe, stoss = np.zeros(len(t)), r.normal(0, 0.1, len(t))
    for i in range(1, len(t)):
        ruhe[i] = 0.98 * ruhe[i - 1] + stoss[i]
    s = 0.011 * np.exp(ruhe)
    weg = np.cumsum(r.normal(0, 1, (len(t), 20)) * (s / math.sqrt(20))[:, None] + 0.00002, axis=1)
    ende = np.cumsum(weg[:, -1])
    start = np.concatenate([[0], ende[:-1]])
    c = 100 * np.exp(ende)
    return pd.DataFrame(dict(open=100 * np.exp(start + weg[:, 0]), high=100 * np.exp(start + weg.max(1)), low=100 * np.exp(start + weg.min(1)), close=c, adj=c, volume=1.0, wahr=100 * JAHR * s), index=t)


def roh(symbol):
    """Ersatz für die Dateien auf der Platte, absichtlich bis 2023: Alles ab 2021 muss der Code selbst wegschneiden."""
    if symbol not in MERK:
        MERK[symbol] = _roh(symbol)
    return MERK[symbol].copy()


def _roh(symbol):
    ende = "2023-12-29"
    if symbol in ("^IRX", "^TNX"):
        t = pd.bdate_range("1980-01-01", ende)
        return pd.DataFrame(dict(close=3 + 2 * np.sin(np.arange(len(t)) / 700)), index=t)
    if symbol == "FRED_GELDMARKT_DE":
        t = pd.date_range("1980-01-01", ende, freq="MS")
        return pd.DataFrame(dict(close=2 + np.sin(np.arange(len(t)) / 40)), index=t)
    if symbol in ("^VIX", "messung/VXN"):                                       # Optionen kennen die wahre Schwankung von heute, liegen aber immer ein Fünftel zu hoch
        d = roh("^GSPC" if symbol == "^VIX" else "^NDX")
        d = d[d.index >= ("1990-01-02" if symbol == "^VIX" else "2001-02-02")]
        return pd.DataFrame(dict(close=1.2 * d["wahr"] * np.exp(np.random.default_rng(5).normal(0, 0.05, len(d)))), index=d.index)
    if symbol in ("BBK_USDDEM", "BBK_EURUSD", "BBK_GOLDDEM"):
        von, bis, start = {"BBK_USDDEM": ("1980-01-01", "1998-12-30", 2.0), "BBK_EURUSD": ("1999-01-04", ende, 1.15), "BBK_GOLDDEM": ("1980-01-01", "1998-12-30", 20000.0)}[symbol]
        t = pd.bdate_range(von, bis)
        return pd.DataFrame(dict(close=start * np.exp(np.cumsum(np.random.default_rng(3).normal(0, 0.005, len(t))))), index=t)
    if symbol == "^SP500TR":
        return roh("^GSPC").loc["1988-01-04":]
    if symbol == "SXRV.DE":                                                     # derselbe Markt, an Xetra gehandelt
        return roh("^NDX").loc["2010-10-01":]
    d = markt(symbol, "1985-10-01" if symbol == "^NDX" else "1980-01-01" if symbol in ("^GSPC", "^GDAXI", "^IXIC") else "2010-10-01" if ".DE" in symbol or ".PA" in symbol else
              "2000-08-30" if symbol == "GC=F" else "1994-01-03")
    if symbol == "^GDAXI":                                                      # vor 1994 nur Schlusskurse
        d.loc[:"1993-12-31", ["high", "low"]] = d.loc[:"1993-12-31", ["close", "close"]].to_numpy()
    if symbol == "^GSPC":                                                       # vor 1982 viel zu weite Spannen
        d.loc[:"1981-12-31", "high"] *= 1.03
        d.loc[:"1981-12-31", "low"] /= 1.03
    return d


quellen.lies_forschung = roh
R = daten.reihen()
nan = float("nan")


def scheitert(f, fehler, text=""):
    try:
        f()
    except fehler as e:
        assert text in str(e), e
        return True
    raise AssertionError(f"hätte mit {fehler.__name__} scheitern müssen")


# ------------------------------------------------------------------ 1 Siegel: keine Reihe reicht über 2020 hinaus
X = ms.reihen(R)
neu = [k for k in X if k not in R]
assert sorted(neu) == sorted(["hl:" + n for n in ms.NAMEN] + ["v:sp500", "v:nasdaq"]) and all(r.tage[-1] < SIEGEL for r in X.values()) and roh("^VIX").index[-1].year == 2023
assert ms.reihen(X) is X and all(X[k] is R[k] for k in R)
for s in ("^GSPC", "^VIX", "messung/VXN"):
    assert ms._roh(s, SIEGEL - 1).index[-1] <= pd.Timestamp("2020-12-31")
    scheitert(lambda: ms._roh(s, SIEGEL), siegel.SiegelFehler, "versiegelt")
n = R["nasdaq"]
laenger = Reihe("nasdaq", np.append(n.tage, SIEGEL + 3), np.append(n.handel, 1.0), np.append(n.close, 1.0), np.append(n.div, 1.0))
scheitert(lambda: ms.reihen({**R, "nasdaq": laenger}), siegel.SiegelFehler, "versiegelt")
falsch = Reihe("dax", R["dax"].tage, R["dax"].handel, R["dax"].close * 1.001, R["dax"].div)
scheitert(lambda: ms.reihen({**R, "dax": falsch}), ValueError, "passen nicht")
quellen._fred = lambda key: roh("messung/VXN") if key == "VXNCLS" else None
b = ms.holen()
liegt = pd.read_csv(quellen.ordner() / quellen.dateiname("messung/VXN"), index_col="datum", parse_dates=True)
assert b["bis"] <= "2020-12-31" and liegt.index[-1] <= pd.Timestamp("2020-12-31") and len(liegt) == b["zeilen"] and b["quelle"] == "fred:VXNCLS" and ms.holen() == b
print("OK 1: Hoch, Tief und Optionen enden 2020, auch auf der Platte. Kurse ab 2021 werden verweigert, unpassende Kerzen auch")

# ------------------------------------------------------------------ 2 Tageswerte von Hand, unechte Jahre
c, h, l = (np.array(x) for x in ([100.0, 110, 105, 105, 106, 106], [101.0, 112, 108, nan, 140, 106], [99.0, 108, 104, nan, 100, 106]))
q4 = 4 * math.log(2)
assert np.allclose(ms.tageswert_h(c, h, l)[1:], [math.log(112 / 100) ** 2 / q4, math.log(110 / 104) ** 2 / q4, 0, math.log(106 / 105) ** 2, 0], atol=1e-15)     # Kurslücke zählt mit, fehlend und Datenfehler: Rendite
k = pd.DataFrame(dict(open=[100.0, 101, 102, 104, 104], high=[102.0, 103, nan, 104, 105], low=[99.0, 101, 100, 103, 105], close=[101.0, 103, 101, 103, 104]))
assert ms.unechte_tage(k).tolist() == [False, True, True, True, True]           # echt, Tief = Eröffnung und Hoch = Schluss, fehlt, Hoch = Eröffnung und Tief = Schluss, Hoch = Tief
D = ms.spannen_pruefen()
assert {m: x["ab"] for m, x in D.items()} == {m: {"sp500": 1982, "dax": 1994, "nasdaq": 1980}.get(m, 1994) for m in ms.NAMEN}, {m: x["ab"] for m, x in D.items()}
assert D["dax"]["anteil"][1990] == 1.0 and D["sp500"]["verhaeltnis"][1981] > 1 > D["sp500"]["verhaeltnis"][1983] and not D["sp500"]["datenfehler"]
print("OK 2: Tageswert aus Hoch und Tief stimmt von Hand, unechte und zu weite Jahre werden gefunden")

# ------------------------------------------------------------------ 3 Jede Messung gegen eine einfache Nachrechnung
M = ms.Messer(R)
AB = ms.ECHT_AB
assert ms.MESSUNGEN[0] == "S20" and len(ms.MESSUNGEN) == 22 == len(set(ms.MESSUNGEN)) and ms.KURS + ms.OPTIONEN == ms.MESSUNGEN


def mittel(x): return sum(x) / len(x)
def streuung(x): return math.sqrt(sum((y - mittel(x)) ** 2 for y in x) / (len(x) - 1)) * 100 * JAHR
def pro(x): return 100 * math.sqrt(252 * x)


def gewogen(x, lam, i, ab):
    w = [lam ** (i - j) for j in range(ab, i + 1)]
    return sum(p * y for p, y in zip(w, x[ab:i + 1])) / sum(w)


for name in ("nasdaq", "dax"):
    m, hl = M.markt[name], X["hl:" + name]
    c, T = m.close.tolist(), len(m.close)
    r = [nan] + [math.log(c[i] / c[i - 1]) for i in range(1, T)]
    erst = max(1, next(i for i in range(T) if m.tage[i] >= tag(f"{AB[name]}-01-01")))
    S = [x * x for x in r]
    H = [nan] * erst + [math.log(max(hl.handel[i], c[i], c[i - 1]) / min(hl.close[i], c[i], c[i - 1])) ** 2 / q4 for i in range(erst, T)]
    F = [4 / 3 if x < 0 else 2 / 3 for x in r]
    for i in (6000, T - 700, T - 1):
        last = lambda x, n: x[i - n + 1:i + 1]
        soll = {"S10": streuung(last(r, 10)), "S20": streuung(last(r, 20)), "S60": streuung(last(r, 60)), "SG94": pro(gewogen(S, .94, i, 1)), "SG97": pro(gewogen(S, .97, i, 1)),
                "SM": pro((S[i] + mittel(last(S, 5)) + mittel(last(S, 20))) / 3), "SF": pro(gewogen([a * b for a, b in zip(S, F)], .94, i, 1)),
                "H20": pro(mittel(last(H, 20))), "H10": pro(mittel(last(H, 10))), "H5": pro(mittel(last(H, 5))), "HG94": pro(gewogen(H, .94, i, erst)), "HG97": pro(gewogen(H, .97, i, erst)),
                "HM": pro((H[i] + mittel(last(H, 5)) + mittel(last(H, 20))) / 3), "HM60": pro((mittel(last(H, 5)) + mittel(last(H, 20)) + mittel(last(H, 60))) / 3),
                "HF": pro(gewogen([a * b for a, b in zip(H, F)], .94, i, erst))}
        if name == "nasdaq":
            v = roh("messung/VXN")["close"]
            v = v[v.index <= daten.datum(m.tage[i])].iloc[-1]
            soll |= {"V": v, **{"V" + x: math.sqrt(v * soll[y]) for x, y in (("S", "S20"), ("H", "H20"), ("G", "HG94"), ("M", "HM"))}, "VG25": v ** 0.25 * soll["HG94"] ** 0.75}
        for a, x in soll.items():
            assert abs(M.sigma(name, a)[i] / x - 1) < 1e-9, (name, i, a, M.sigma(name, a)[i], x)
assert np.isnan(M.sigma("dax", "V")).all() and np.isnan(M.sigma("dax", "H20")[m.tage < tag("1994-01-01")]).all()
assert ms.nachbar_messungen("HG94") == ["HG90", "HG97"] and ms.nachbar_messungen("VG") == ["VG25", "VG75"] and ms.nachbar_messungen("HM60") == ["HM", "HM120"] and ms.nachbar_messungen("V") == []
scheitert(lambda: ms.zerlege("Z9"), ValueError)
assert ms.gewichtet(np.array([nan, 1.0, 2.0]), 0.5, 1).tolist()[1:] == [1.0, (2 + 0.5) / 1.5] and scheitert(lambda: ms.gewichtet(np.array([1.0, nan, 2.0]), 0.5), ValueError)
print("OK 3: alle Messungen aus Schluss, Hoch-Tief und Optionen gleich einer einfachen Nachrechnung")

# ------------------------------------------------------------------ 4 Gelernte Gewichte: nur abgeschlossene Fenster, ab 2013 eingefroren
for mit_v in (False, True):
    g = M.lerngewichte(mit_v, 20)
    assert max(g) == 2013
    for j in (2003 if mit_v else 1995, 2013):
        P, y = [], []
        for name, m in M.markt.items():
            if mit_v and m.v is None:
                continue
            Q, z = M._tafel(m, mit_v), np.log(m.ziel(20))
            fertig = np.append(m.tage[20:], np.full(20, SIEGEL))
            i = (fertig < tag(f"{j}-01-01")) & np.isfinite(Q).all(1) & np.isfinite(z)
            P.append(Q[i]), y.append(z[i])
        assert np.allclose(np.linalg.lstsq(np.concatenate(P), np.concatenate(y), rcond=None)[0], g[j], atol=1e-6), (mit_v, j)
m = M.markt["sp500"]
jahr = daten.kalender(m.tage).year.to_numpy()
for a, mit_v in (("HL", False), ("VL", True)):
    g, i = M.lerngewichte(mit_v, 20), [np.flatnonzero(jahr == j)[50] for j in (2005, 2018)]
    assert np.allclose(M.sigma("sp500", a)[i], [math.exp(M._tafel(m, mit_v)[x] @ g[min(jahr[x], 2013)]) for x in i], rtol=1e-12)
print("OK 4: gelernte Gewichte gleich einer gewöhnlichen Ausgleichsrechnung aus allen bis zum 1. Januar abgeschlossenen Fenstern")

# ------------------------------------------------------------------ 5 Fehlermaß
m, arten = M.markt["nasdaq"], ["S20", "H20", "HG94"]
sg, r = np.column_stack([M.sigma("nasdaq", a) for a in arten]), m.r
for n in (10, 20):
    E, Q, z, T = ms.fehler(m, sg, n), ms.qlike(m, sg, n), m.ziel(n), len(m.close)
    assert np.isnan(E[T - n:]).all() and np.isnan(z[T - n:]).all()
    for i in (3000, T - 1 - n):
        assert abs(z[i] - streuung(r[i + 1:i + n + 1].tolist())) < 1e-9
        fertig = [s for s in range(i - n + 1) if np.isfinite(sg[s]).all() and np.isfinite(z[s])]                # nur Fenster, die am Abend von i zu Ende sind
        for a in range(3):
            assert abs(E[i, a] - (math.log(z[i] / sg[i, a]) - mittel([math.log(z[s] / sg[s, a]) for s in fertig]))) < 1e-9
            v = (z[i] / sg[i, a]) ** 2 / mittel([(z[s] / sg[s, a]) ** 2 for s in fertig])
            assert abs(Q[i, a] - (v - math.log(v) - 1)) < 1e-9
    assert np.isfinite(E).all(1).argmax() >= ms.VORHER + n
q = ms.fehlerquadrate(M, ["sp500", "dax"], arten, "1995-01-01", "2012-12-31")
for (name, n), (t, e) in q.items():
    tage = M.markt[name].tage
    assert t[0] >= tag("1995-01-01") and tage[np.searchsorted(tage, t[-1]) + n] <= tag("2012-12-31") < tage[np.searchsorted(tage, t[-1]) + n + 1] and (e >= 0).all()
class Geschenkt:                                                                # Messer, der statt der Messungen ein Viertel und die Hälfte der Zukunft anbietet
    markt = M.markt
    def sigma(self, name, art):
        return M.sigma(name, art) if art == "S20" else np.exp((1 - float(art)) * np.log(M.sigma(name, "S20")) + float(art) * np.log(M.markt[name].ziel(20)))
w = ms.weg(ms.fehlerquadrate(Geschenkt(), ["dax", "hsi"], ["S20", "0.25", "0.5"], "1900-01-01", "2020-12-31"))
assert all(np.allclose(w[name, 20], [0, 0.25, 0.5], atol=1e-12) for name in ("dax", "hsi"))
print("OK 5: Fehler gleich einer einfachen Nachrechnung, Niveau nur aus abgeschlossenen Fenstern, ein Viertel Zukunft ist genau 25 % des Wegs")

# ------------------------------------------------------------------ 6 Auswahlregel und Sicherheit des Vorsprungs
assert ms.waehle(np.array([0.05, 0.179, 0.181, 0.2])) == 2 and ms.waehle(np.array([-0.1, 0.0])) is None and ms.waehle(np.array([0.2, 0.2])) == 0
W = r9.waehlen(M)
gut = [a for a, x in zip(ms.KURS[1:], W["kurs"]["weg"][1:]) if x >= 0.9 * W["kurs"]["weg"][1:].max()]
o = W["optionen"]
assert W["sieger"] == gut[0] and o["arten"][:2] == ["S20", gut[0]] and set(k for k, _ in o["je_zelle"]) == {"sp500", "nasdaq"}
j = o["arten"].index(W["option"])
assert W["ersetzt"] == (all(x[j] > x[1] for x in o["je_zelle"].values()) and o["weg"][1] < 0.9 * o["weg"][j]) and W["wahl"] == (W["option"] if W["ersetzt"] else W["sieger"])
assert W["ersetzt"] and W["kurs"]["weg"][ms.KURS.index("H20")] > 0 and all(v < "2013" for v in W["kurs"]["von"].values())       # Optionen kennen hier die Wahrheit, also müssen sie gewinnen
echt = r9.tabelle                                                              # Optionen ersetzen den Sieger nur mit 4 von 4 Zellen und deutlichem Abstand, ganz ohne Vorsprung gewinnt niemand
for sieger, o, zelle, soll in ((0.10, 0.12, 0.11, "VH"), (0.10, 0.12, 0.09, "H20"), (0.11, 0.12, 0.13, "H20"), (-0.10, 0.12, 0.13, None)):
    zeile = lambda arten, wert: np.array([0.0] + [wert.get(a, -0.2) for a in arten[1:]])
    r9.tabelle = lambda messer, maerkte, arten, *rest: dict(weg=zeile(arten, {"H20": sieger, "VH": o}), je_zelle={i: zeile(arten, {"H20": sieger, "VH": zelle if i == 3 else o}) for i in range(4)})
    assert r9.waehlen(None)["wahl"] == soll, soll
r9.tabelle = echt
q = ms.fehlerquadrate(M, ["sp500", "nasdaq"], ["S20", W["wahl"], "S20"], *r9.PRUEFEN)
s = ms.sicherheit(q, 1, laeufe=500)
assert s["ueber_null"] == 1.0 and s["von"] < s["mitte"] < s["bis"] and abs(s["mitte"] - np.mean([w[1] for w in ms.weg(q).values()])) < 0.02 and ms.sicherheit(q, 2, laeufe=50)["ueber_null"] == 0
rng, a, z = np.random.default_rng(9), min(t[0] for t, _ in q.values()), max(t[-1] for t, _ in q.values())      # dieselben Ziehungen, einfach nachgezählt
wt = pd.bdate_range(daten.datum(a), daten.datum(z))
ab = rng.integers(0, len(wt), (50, -(-len(wt) // 60)))
je = []
for zug in ab:
    pos = [(x + i) % len(wt) for x in zug for i in range(60)]
    w = []
    for t, e in q.values():
        tab = pd.DataFrame(e, index=pd.DatetimeIndex(t.astype("datetime64[D]"))).reindex(wt).fillna(0).to_numpy()[pos]
        w.append(1 - math.sqrt(tab[:, 1].sum() / tab[:, 0].sum()))
    je.append(mittel(w))
s = ms.sicherheit(q, 1, laeufe=50)
assert np.allclose([s["von"], s["mitte"], s["bis"]], np.quantile(je, [0.05, 0.5, 0.95]), atol=1e-9)
print(f"OK 6: Es gewinnt die einfachste Messung mit mindestens 90 % des besten Wegs (hier {W['sieger']}, mit Optionen {W['wahl']}), Stücke richtig gezogen")

# ------------------------------------------------------------------ 7 Keine Messung kennt die Zukunft
ALLE = list(dict.fromkeys(ms.MESSUNGEN + [n for a in ms.MESSUNGEN for n in ms.nachbar_messungen(a)]))
for stichtag in ("2003-06-30", "2016-02-29"):
    kurz_ = ms.Messer({k: r.bis(tag(stichtag)) for k, r in X.items()})
    for name in ms.NAMEN:
        T = len(kurz_.markt[name].tage)
        for a in ALLE:
            assert np.array_equal(kurz_.sigma(name, a), M.sigma(name, a)[:T], equal_nan=True), (stichtag, name, a)
bau = lambda R_: [ko for ko, *_ in r9.orte(ms.Messer(R_), "S20").values()]
fehler = zukunft.pruefe([r9.taktik(a, 1.1) for a in ("HM60", "HL", "VG", "VL", "SF")], bau, X)
assert not fehler, fehler
echt = ms.Messer._messe                                                         # Gegenprobe: Eine Messung, die 5 Tage vorausschaut, muss auffallen
ms.Messer._messe = lambda self, m, art: np.append(echt(self, m, art)[5:], np.full(5, 20.0))
assert zukunft.pruefe([r9.taktik("H20", 1.1)], bau, X)
ms.Messer._messe = echt
print(f"OK 7: {len(ALLE)} Messungen samt Nachbarn ändern sich nicht, wenn man spätere Kurse wegnimmt, auch nicht im Zielgewicht. Ein Hellseher fällt auf")

# ------------------------------------------------------------------ 8 In A einsetzen
ORTE = r9.orte(M, W["wahl"])
assert r9.faktor(M, "S20") == 1.0
for korb, von, bis in ORTE.values():
    assert np.array_equal(gewichte(r9.taktik("S20", 1.0), korb), gewichte(A, korb))
    x = gewichte(r9.taktik("H20", 1.3), korb)[:, korb.kern]
    zeile = korb.welt.sig[korb.kern][1]
    i = np.flatnonzero(zeile >= 5000)[::97]
    assert np.allclose(x[i], [m.trend()[j] * min(1, 20 / (1.3 * M.sigma("nasdaq", "H20")[j])) for j in zeile[i]], atol=1e-12) and (korb.welt.tage[i] > m.tage[zeile[i]]).all()
k = r9.faktor(M, "V")
i = np.isfinite(M.sigma("nasdaq", "V")) & (m.tage <= tag("2012-12-31"))
einsatz = lambda s: float((m.trend()[i] * np.minimum(1, 20 / s[i])).mean())
assert 0.7 < k < 0.95 and abs(einsatz(k * M.sigma("nasdaq", "V")) - einsatz(M.sigma("nasdaq", "S20"))) < 1e-4                                  # gleicht aus, dass die Optionen zu hoch liegen
wild = np.where(m.tage > tag("2012-12-31"), 3.0, 1.0)
assert ms.gleicher_einsatz(m, M.sigma("nasdaq", "V") * wild, M.sigma("nasdaq", "S20") / wild) == ms.gleicher_einsatz(m, M.sigma("nasdaq", "V"), M.sigma("nasdaq", "S20"))
nb = r9.nachbarn(M, r9.taktik("VG", 1.0))
assert len(nb) == 8 and len({str(x) for x in nb}) == 8 and [x["messung"]["art"] for x in nb[-2:]] == ["VG25", "VG75"] and nb[-1]["messung"]["faktor"] == r9.faktor(M, "VG75")
print("OK 8: Mit S20 kommt genau Kandidat A heraus, k stellt den mittleren Einsatz bis 2012 gleich und kennt nichts danach")

# ------------------------------------------------------------------ 9 Viele auf einmal, gleicher größter Rücksetzer
etf, von, bis = ORTE["etf"]
Wx = gewichte(r9.taktik("H10", 1.1), etf)
x = r9.viele(etf, np.stack([Wx[:, etf.kern], 0.4 * Wx[:, etf.kern]], axis=1), von, bis, np.array([0.1, 0.04]))
for j, einsatz in enumerate((1.0, 0.4)):
    p = pruefung.konto(Wx, etf, von, bis, 0.1, einsatz=einsatz)
    assert np.allclose([x["monat"][j], x["dd"][j], x["calmar"][j]], [p["monat"], p["dd"], p["calmar"]], rtol=1e-10)
dd = p["dd"]
g = r9.gleicher_ruecksetzer(Wx, etf, von, bis, 0.1, dd)
assert abs(g["groesse"] - 0.4) < 0.01 and abs(g["monat"] - p["monat"]) < 0.01
fein = np.linspace(0.02, 1, 197)
v = r9.viele(etf, Wx[:, [etf.kern]] * fein, von, bis, 0.1 * fein)
assert abs(fein[np.argmax(v["dd"] < dd)] - g["groesse"]) <= fein[1] - fein[0] + 1e-9
assert r9.gleicher_ruecksetzer(Wx, etf, von, bis, 0.1, -99.0)["groesse"] == 1.0 and r9.gleicher_ruecksetzer(Wx, etf, von, bis, 0.1, 0.0) == dict(groesse=0.0, monat=0.0)
print("OK 9: viele Fassungen auf einmal gleich dem gewohnten Rechner, das Depot wird genau auf den gewünschten Rücksetzer gestellt")

# ------------------------------------------------------------------ 10 Gewinn-Probe: dieselbe Korrektur zur falschen Zeit
art = W["wahl"]
u = r9.zutaten(M, art, r9.faktor(M, art))
f = r9.Falschzeit(M, "nasdaq", list(ORTE.values()), u["ab"])
e = [r9.gegen_a(r9.taktik(art, r9.faktor(M, art)), *o) for o in ORTE.values()]
assert np.allclose(f.verhaeltnis(u["lnq"])[0], [y["neu"]["calmar"] / y["a"]["calmar"] if y["a"]["calmar"] > 0 else 1 + (y["neu"]["calmar"] - y["a"]["calmar"]) / abs(y["a"]["calmar"]) for y in e], rtol=1e-9)
assert np.allclose(f.verhaeltnis(np.zeros(f.n)), 1.0, atol=1e-12)
s20 = M.sigma("nasdaq", "S20")


def von_hand(s):
    """Calmar gegen A in beiden Zeiträumen, wenn die Bremse s benutzt: jeder Zeitraum einzeln mit dem gewohnten Rechner."""
    out = []
    for (korb, von, bis), o in zip(ORTE.values(), f.orte):
        Wv = pruefung.h1_gewichte(korb)
        Wv[:, korb.kern] *= ms.bremse(ms.bekannt(korb, korb.kern, s), 20.0)
        out.append(1 + (pruefung.konto(Wv, korb, von, bis, 0.1)["calmar"] - o.a) / abs(o.a))
    return out


for v in (300, f.n - 300):                                                      # von Hand verschoben: Am Tag i gilt die Korrektur von i - v, im Kreis
    s = s20.copy()
    for i in range(u["ab"], len(s)):
        s[i] = s20[i] * math.exp(u["lnq"][(i - u["ab"] - v) % f.n])
    assert np.allclose(f.verhaeltnis(u["lnq"], [v])[0], von_hand(s), rtol=1e-9), v
s = np.where((m.tage >= tag("2020-02-01")) & (m.tage <= tag("2020-04-30")), s20, r9.faktor(M, art) * M.sigma("nasdaq", art))      # nur im Corona-Absturz dasselbe wie A
assert np.allclose(f.verhaeltnis(np.where(r9.im_corona_absturz(m.tage[u["ab"]:]), 0.0, u["lnq"]))[0], von_hand(s), rtol=1e-9)
v = f.ziehe(np.random.default_rng(1), 5000)
assert v.min() == r9.JAHR and v.max() == f.n - r9.JAHR
p, z = f.probe(u["lnq"], v[:30]), f.verhaeltnis(u["lnq"], v[:30]).min(axis=1)
assert abs(p["p"] - (1 + sum(z >= f.verhaeltnis(u["lnq"])[0].min())) / 31) < 1e-15 and abs(p["a_unveraendert"] - (1 + sum(z >= 1)) / 31) < 1e-15
scheitert(lambda: r9.Falschzeit(M, "nasdaq", list(r9.orte(M, "S20").values()), u["ab"] + 5000), ValueError)
assert np.ptp(u["lnq"] - u["b"] * u["d"] - u["rest"]) < 1e-12 and abs(np.corrcoef(u["d"], u["rest"])[0, 1]) < 0.01
assert np.array_equal(u["absturz"], ((m.trend() > 0) & (s20 > 20) & (m.ziel(20) > 1.5 * s20))[u["ab"]:])
for stufe in (0.10, 0.25, 0.50, 0.95):                                         # erfundene Messungen haben im Mittel genau den verlangten Weg
    w = [1 - np.sqrt(np.mean((u["d"] - r9.erfinde(u, stufe, x)) ** 2) / np.mean(u["d"] ** 2)) for x in v[:200]]
    assert abs(np.mean(w) - stufe) < 0.02, (stufe, np.mean(w))
a, b = r9.erfinde(u, 0.25, 700), r9.erfinde(u, r9.BLIND, 700)
assert u["absturz"].any() and np.array_equal(a[~u["absturz"]], b[~u["absturz"]]) and np.allclose(b[u["absturz"]], np.roll(u["rest"], 700)[u["absturz"]], atol=1e-15)
assert np.allclose(r9.erfinde(u, "so gut wie unsere", 0), u["b"] * u["d"] + u["rest"]) and np.array_equal(r9.erfinde(u, "ohne Können", 3), np.roll(u["rest"], 3))
print("OK 10: Verschieben stimmt mit einer Rechnung von Hand überein, erfundene Messungen schaffen genau den verlangten Weg")

# ------------------------------------------------------------------ 11 Sperren: ohne Anmeldung und ohne Wahl kein Gewinn
csv_ = TMP / "protokoll.csv"
csv_.write_text("datum;familie\n2026-12-30;Etwas anderes\n", encoding="utf-8")
assert not r9.angemeldet(csv_) and r9.angemeldet()                              # im echten Protokoll steht die Familie


def starte(*args):
    puffer = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    with contextlib.redirect_stdout(puffer):
        r9.main([str(x) for x in args])
    puffer.flush()
    return puffer.buffer.getvalue().decode("utf-8")


echt, r9.angemeldet = r9.angemeldet, lambda: False
for schritt in ("daten", "vorhersage", "gewinn", "probe", "neben", "alles"):
    scheitert(lambda: starte(schritt), SystemExit, "anmelden")
r9.angemeldet = lambda: True
for schritt in ("gewinn", "probe", "neben"):
    scheitert(lambda: starte(schritt), SystemExit, "Erst `vorhersage`")
assert starte("text").strip() == "Noch nichts gerechnet."
ja = lambda **x: r9.bedingungen(dict(bestaetigt=True), dict(zeiten=dict(a=dict(besser=True, besser_doppelt=True), b=dict(besser=x.get("b", True), besser_doppelt=True)), gates=dict(bestanden=True)),
                                dict(probe=dict(p=x.get("p", 0.05))), x.get("taugt", True))
assert ja()["alle"] and not ja(b=False)["alle"] and not ja(p=0.051)["alle"] and ja(p=0.5, taugt=False)["alle"]
print("OK 11: Ohne Zeile im Suchprotokoll rechnet nichts, ohne gespeicherte Wahl gibt es keinen Gewinn, jede Bedingung kann das Siegel zuhalten")

# ------------------------------------------------------------------ 12 Einmal alles, wie es der Mensch startet. Nur drei Märkte statt neun und acht Startmonate statt 85
namen9, maerkte, monate = ms.NAMEN[:], welten.maerkte, vergleich.startmonate
ms.NAMEN[:] = ["sp500", "nasdaq", "dax"]
welten.maerkte = lambda R_: [ko for ko in maerkte(R_) if ko.welt.rollen[ko.kern] in ms.NAMEN]
vergleich.startmonate = lambda korb, x, von, *rest: monate(korb, x, "2017-06", *rest)
W = r9.waehlen(M)
aus = starte("alles", "--prozesse", 1, "--zuege", 20, "--erfunden", 2)
r9.angemeldet = echt
namen = {p.stem for p in protokoll.ordner(r9.FAMILIE).glob("*.json")}
w = protokoll.lade(r9.FAMILIE, "wahl")
assert w["wahl"] == W["wahl"] and {"daten", "eichung", "neben", *(f"{n}_{a}" for n in ("bestaetigung", "gewinn", "maerkte", "probe") for a in (w["wahl"], w["sieger"]))} == namen - {"wahl"}
assert all(f"| {i + 1} | {a} |" in aus for i, a in enumerate(ms.MESSUNGEN)) and "nan" not in aus and aus.count("\n|---") >= 14 and "**Bedingungen fürs Siegel" in aus and "ACHTUNG" in aus
e = protokoll.lade(r9.FAMILIE, "gewinn_" + w["wahl"])
n = protokoll.lade(r9.FAMILIE, "neben")
i = ms.MESSUNGEN.index(w["wahl"])
for was in ("calmar", "calmar_doppelt"):
    x = n["alle"]["zeiten"]["etf"][was]
    assert abs(x[i] - e["zeiten"]["etf"]["neu"][was]) < 1e-9 and abs(x[0] - e["zeiten"]["etf"]["a"][was]) < 1e-9
    assert all(z["besser" + was[6:]] == (z["neu"][was] > z["a"][was]) for z in e["zeiten"].values()) and all(z["a"]["calmar_doppelt"] < z["a"]["calmar"] for z in e["zeiten"].values())
k, frisch_ = {x: protokoll.lade(r9.FAMILIE, "maerkte_" + w["sieger"])[x]["k"] for x in ("sp500", "dax")}, ms.Messer(daten.reihen())
assert k == {x: r9.faktor(frisch_, w["sieger"], x) for x in k} and r9.faktor(frisch_, w["sieger"]) not in k.values(), k      # jeder Markt hat sein eigenes k, nicht das vom Nasdaq
assert abs(n["geschenkt"]["A"]["orte"]["etf"][0] - e["zeiten"]["etf"]["a"]["calmar"]) < 1e-9 and set(n["geschenkt"]["A"]["orte"]) == {"etf", *ms.NAMEN}
assert n["alle"]["ohne_2020"][0] == n["alle"]["gegen_a"][0] == [1, 1] and len(n["alle"]["ohne_2020"]) == 22
g = n["warum"][w["wahl"]]["gruppen"]
assert sum(x["tage"] for name, x in g.items() if name != "Absturz-Tage") == n["warum"][w["wahl"]]["tage"] and 0 < g["Absturz-Tage"]["tage"] < g["Bremse greift, es wird unruhiger"]["tage"]
assert r9.gleichlauf([1, 5, 9], [2, 3, 4]) == 1 == -r9.gleichlauf([1, 5, 9], [4, 3, 2]) and e["startmonate"]["zahl"] == 8
assert e["gates"]["ergebnis"]["calmar"] == e["zeiten"]["etf"]["neu"]["calmar"] and len(e["gates"]["nachbarn"]) == len(ms.nachbar_messungen(w["wahl"])) + 6
assert not siegel.offen() and SIEGEL_DATEIEN == sorted((p.name, p.stat().st_mtime) for p in siegel.ORDNER.iterdir()) and all(r.tage[-1] < SIEGEL for r in ms.reihen(daten.reihen()).values())
ms.NAMEN[:], welten.maerkte, vergleich.startmonate = namen9, maerkte, monate
print("OK 12: ganzer Ablauf einmal durch, alle Tabellen da, das Siegel blieb zu")

print(f"\nALLE 12 TESTS ZU SUCHE 9 BESTANDEN ({time.time() - T0:.0f} s)")
