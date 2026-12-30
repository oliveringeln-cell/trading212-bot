"""Tests für Suche 10 (sim/suche/runde10.py): Börsenkalender von Hand, Muster am echten Platz und an zufälligen Stellen, kein Blick in die Zukunft, schneller
Rechner gegen den alten, Auswahl und Probe an erfundenen Märkten mit und ohne eingebautes Sommerloch, Siegel bleibt zu.
Künstliche Kurse, kein Netzwerk, keine Datenbank, kein Broker, nichts aus app/.   Start:  python tests/test_suche10.py   (rund eine Minute)"""
import atexit, os, pathlib, shutil, sys, tempfile, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
T0 = time.time()
TMP = pathlib.Path(tempfile.mkdtemp())
atexit.register(shutil.rmtree, TMP, ignore_errors=True)                         # hinterlässt nichts
os.environ["SUCHE_DIR"] = str(TMP / "suche")
os.environ["FORSCHUNG_DIR"] = str(TMP / "gibt-es-nicht")
os.environ["KERZEN_DB"] = str(TMP / "gibt-es-nicht.db")

import numpy as np
import pandas as pd

from sim.suche import branchen, daten, protokoll, pruefung, quellen, rechner, runde10 as r, runde10_text, siegel, vergleich, zukunft
from sim.suche.bausteine import gewichte, schwelle
from sim.suche.daten import tag

assert not [m for m in sys.modules if m == "app" or m.startswith("app.")]


def tage(*x):
    return np.array([tag(d) for d in x])


def text(t):
    return [str(daten.datum(x).date()) for x in t]


def geht_nicht(art, f, *a):
    try:
        f(*a)
    except art:
        return True
    return False


# ------------------------------------------------------------------ 1 Börsenkalender von Hand
for j, d in ((1943, "1943-04-25"), (1954, "1954-04-18"), (2000, "2000-04-23"), (2008, "2008-03-23"), (2020, "2020-04-12")):
    assert r.ostern(j) == tag(d), j
ZU = {("New York", 2013): "01-01 01-21 02-18 03-29 05-27 07-04 09-02 11-28 12-25", ("New York", 1968): "01-01 02-22 04-12 05-30 07-04 09-02 11-05 11-28 12-25",
      ("New York", 1950): "01-02 02-13 02-22 04-07 05-30 07-04 09-04 10-12 11-07 11-23 12-25", ("New York", 1954): "01-01 02-22 04-16 05-31 07-05 09-06 11-02 11-25 12-24",
      ("New York", 1939): "01-02 02-13 02-22 04-07 05-30 07-04 09-04 10-12 11-07 11-23 12-25", ("New York", 2022): "01-17 02-21 04-15 05-30 06-20 07-04 09-05 11-24 12-26",
      ("Frankfurt", 2013): "01-01 03-29 04-01 05-01 10-03 12-24 12-25 12-26 12-31", ("Frankfurt", 2022): "04-15 04-18 12-26", ("London", 2010): "01-01 04-02 04-05 05-03 05-31 08-30 12-27 12-28",
      ("London", 2011): "01-03 04-22 04-25 05-02 05-30 08-29 12-26 12-27", ("Tokio", 2007): "01-01 01-02 01-03 01-08 02-12 03-21 04-30 05-03 05-04 07-16 09-17 09-24 10-08 11-23 12-24 12-31"}
for (boerse, j), liste in ZU.items():
    assert text(sorted(r.schliesstage(boerse, j))) == [f"{j}-{x}" for x in liste.split()], (boerse, j, text(sorted(r.schliesstage(boerse, j))))
us = r.boersentage("New York")
assert text(us.tage[us.vor & (us.jahr == 2013 - r.ERSTES)]) == [f"2013-{x}" for x in "01-18 02-15 03-28 05-24 07-03 08-30 11-27 12-24 12-31".split()]
f = r.fed_tage()
assert len(f) == 263 and not set(text(f)) & {"2001-01-03", "2001-04-18", "2001-09-17", "2007-08-17", "2008-01-22", "2008-10-08", "2020-03-03", "2020-03-15", "2020-03-18", "2003-09-15"}
assert set(np.bincount(r._zahl("F"))[1:].tolist()) and r._zahl("F")[2013 - r.ERSTES] == 8 and r._zahl("F")[2020 - r.ERSTES] == 7 and not r._zahl("F")[:1994 - r.ERSTES].any()
assert all(np.isin(f, us.tage))                                                      # die Notenbank entscheidet nie an einem Schließtag
print("OK 1: Ostern, Schließtage in New York (1939 bis 2022), Frankfurt, London und Tokio, Tage vor Feiertagen und Fed-Termine stimmen mit der Hand überein")

# ------------------------------------------------------------------ 2 Muster am echten Platz, von Hand
S = lambda **p: {**r.GRUND, **p}
eigene = {b: r.boersentage(b).tage for b in ("New York", "Frankfurt", "London")}


def an(p, boerse, von, bis, schluss=False):
    t = eigene[boerse][(eigene[boerse] >= tag(von)) & (eigene[boerse] <= tag(bis))]
    return text(t[r.im_muster(p, r.Lage(t, boerse, np.full(len(t), schluss)))])


x = an(S(art="S", ab=5, bis=9), "New York", "2012-01-01", "2013-12-31")
assert [x[0], x[-1]] == ["2012-05-01", "2013-09-30"] and all("05" <= d[5:7] <= "09" for d in x) and len(x) == 106 + 106, (x[0], x[-1], len(x))
x = an(S(art="S", ab=6, bis=10), "New York", "2013-01-01", "2013-12-31", schluss=True)      # Handel zum Schluss: einen Tag früher, damit die Sitzung vom 3. Juni schon dabei ist
assert [x[0], x[-1]] == ["2013-05-31", "2013-10-30"], (x[0], x[-1])
assert an(S(art="M", letzte=1, erste=3), "Frankfurt", "2013-12-20", "2014-01-15") == ["2013-12-30", "2014-01-02", "2014-01-03", "2014-01-06"]
assert an(S(art="M", letzte=1, erste=3), "New York", "2013-12-20", "2014-01-15") == ["2013-12-31", "2014-01-02", "2014-01-03", "2014-01-06"]
assert an(S(art="M", letzte=4, erste=3), "New York", "2013-03-15", "2013-04-15") == ["2013-03-25", "2013-03-26", "2013-03-27", "2013-03-28", "2013-04-01", "2013-04-02", "2013-04-03"]
assert an(S(art="M", letzte=4, erste=3), "Frankfurt", "2013-03-15", "2013-04-15") == ["2013-03-25", "2013-03-26", "2013-03-27", "2013-03-28", "2013-04-02", "2013-04-03", "2013-04-04"]
assert an(S(art="M", letzte=1, erste=3), "New York", "2013-03-15", "2013-04-15", schluss=True) == ["2013-03-27", "2013-03-28", "2013-04-01", "2013-04-02"]
assert an(S(art="H", vor=1), "New York", "2013-06-25", "2013-09-10") == ["2013-07-03", "2013-08-30"]
assert an(S(art="H", vor=2), "New York", "2013-06-25", "2013-07-10") == ["2013-07-02", "2013-07-03"]
assert an(S(art="H", vor=1), "Frankfurt", "2013-11-20", "2013-12-05") == ["2013-11-27"]            # Thanksgiving: In Frankfurt ist am 28. offen, das Muster gilt trotzdem nur am 27.
assert an(S(art="H", vor=1), "Frankfurt", "2013-12-15", "2014-01-10") == []                         # 24. und 31. Dezember: In Frankfurt ist zu, der Tag entfällt
assert an(S(art="F", vor=1), "New York", "2013-09-10", "2013-11-05") == ["2013-09-17", "2013-09-18", "2013-10-29", "2013-10-30"]
assert an(S(art="F", vor=0), "New York", "2013-09-10", "2013-09-25") == ["2013-09-18"]
x = an(S(art="W", ab=4, bis=9), "New York", "2009-01-01", "2020-12-31")
assert sorted({d[:4] for d in x}) == ["2010", "2014", "2018"] and x[0] == "2010-04-01" and x[-1] == "2018-09-28"
x = an(S(art="SM", ab=5, bis=10, letzte=1, erste=3), "New York", "2013-04-25", "2013-06-10")
assert x[0] == "2013-05-06" and "2013-05-30" in x and not {"2013-05-31", "2013-06-03", "2013-06-04", "2013-06-05"} & set(x) and x[-1] == "2013-06-10", x
print("OK 2: Sommer, Monatswechsel, Feiertag, Fed-Tag und Wahlzyklus liegen auf den richtigen Tagen, auch bei Handel zum Schluss und an fremden Börsen")

# ------------------------------------------------------------------ 3 Muster an zufälligen Stellen: gleich viele Tage, für alle Märkte dieselbe Stelle
t = eigene["New York"][(eigene["New York"] >= tag("1927-01-03")) & (eigene["New York"] <= tag("2020-12-31"))]
s, z = r.Lage(t, "New York"), r.zufallszahlen(range(40))
null = {k: np.zeros_like(v[..., :1]) for k, v in z.items()}
for p in r.P:
    echt = r.im_muster(p, s)
    zuf = r.im_muster(p, s, z)
    if p["art"] not in ("H", "F"):
        assert np.array_equal(r.im_muster(p, s, null)[:, 0], echt), p                                     # Verschiebung 0 = der echte Platz
    ring = {"S": s.jahr, "W": s.jahr // 4, "M": s.monat, "H": s.us_jahr, "F": s.us_jahr}.get(p["art"])
    if ring is not None:
        n0 = np.bincount(ring, echt)
        for d in range(5):
            n = np.bincount(ring, zuf[:, d])
            assert np.array_equal(n, n0) if p["art"] in ("M", "H", "F") else np.abs(n - n0)[p["art"] == "W":].max() <= 7, p    # Sommer und Wahl zählen in Kalendertagen, da schwanken
            #                                                                         die Wochenenden und Feiertage. Der erste Vierjahresblock ist nur halb in den Daten
    assert len({zuf[:, d].tobytes() for d in range(40)}) == 40, p                                         # jede Ziehung liegt anders
m = r.im_muster(S(art="S", ab=5, bis=9), s, z).reshape(len(t), -1)
kal = daten.kalender(t)
assert np.abs(np.array([m[kal.month == k].mean() for k in range(1, 13)]) - 153 / 365.25).max() < 0.05      # jeder Monat ist gleich oft dran
lo = r.Lage(eigene["London"][(eigene["London"] >= t[0]) & (eigene["London"] <= t[-1])], "London")
g = np.intersect1d(t, eigene["London"], return_indices=True)[1:]
for p in (S(art="S", ab=5, bis=9), S(art="F", vor=1), S(art="W", ab=4, bis=9)):
    a, b = r.im_muster(p, s, z), r.im_muster(p, lo, z)
    il = np.searchsorted(eigene["London"][(eigene["London"] >= t[0]) & (eigene["London"] <= t[-1])], t[g[0]])
    assert np.array_equal(a[g[0]], b[il]), p                                                              # gleicher Tag, gleiche Antwort an beiden Börsen
u = r.zufallszahlen([3])
assert np.array_equal(u["monat"][:, 0], z["monat"][:, 3]) and not np.array_equal(z["monat"][:, 0], z["monat"][:, 1])
print("OK 3: An zufälligen Stellen haben alle Muster gleich viele Tage, jeder Monat ist gleich oft dran, alle Märkte bekommen dieselbe Stelle")

# ------------------------------------------------------------------ 4 Zielgewichte: außerhalb des Musters genau A, nie über 100 %
a, b, an0, an1 = np.array([0.0, 1 / 3, 2 / 3, 1.0]), np.array([0.5, 1.0, 0.4, 0.8]), np.zeros(4, bool), np.ones(4, bool)
for p in r.P:
    ohne, mit = r.soll(p, an0, a, b), r.soll(p, an1, a, b)
    if p["art"] in ("S", "SM", "W"):
        assert np.array_equal(ohne, a * b) and np.allclose(mit, p["mal"] * a * b)
    elif p.get("mal") in (0.5, 0.75):
        assert np.array_equal(mit, a * b) and np.allclose(ohne, p["mal"] * a * b)
    else:
        assert np.array_equal(ohne, a * b) and np.allclose(mit, b * ((a > 0) | (not p.get("trend", True))))
    assert max(ohne.max(), mit.max()) <= 1
assert len(r.VARIANTEN) == 27 and len({str(t) for t in r.VARIANTEN}) == 27 and {k: sum(p["art"] == k for p in r.P) for k in r.GRUPPEN} == dict(S=12, M=6, H=2, F=2, W=2, SM=3)
nr = {r.name(t): i for i, t in enumerate(r.VARIANTEN)}
nah = lambda n: {k for k, i in nr.items() if r.GLATT[nr[n], i] > 0 and k != n}
assert nah("A mal 0,5 von Mai bis September") == {"A mal 0 von Mai bis September", "A mal 0,75 von Mai bis September", "A mal 0,5 von Juni bis September", "A mal 0,5 von Mai bis Oktober"}
assert nah("letzte 1 plus erste 3: im Fenster auffüllen") == {"letzte 4 plus erste 3: im Fenster auffüllen"} and nah("vor US-Feiertag auffüllen, immer") == {"vor US-Feiertag auffüllen, nur mit Trend"}
assert nah("A mal 0 von Mai bis Oktober, nicht am Monatswechsel") == {"A mal 0,5 von Mai bis Oktober, nicht am Monatswechsel"} and np.allclose(r.GLATT.sum(1), 1)
for t in r.VARIANTEN:
    n = [x["kalender_a"] for x in r.nachbarn(t)]
    p = t["kalender_a"]
    assert len({str(x) for x in r.nachbarn(t)}) == len(n) == {"S": 13, "M": 13, "H": 10, "F": 11, "W": 13, "SM": 17}[p["art"]] + (p.get("mal") == 0.5) - (p.get("mal") == "voll"), (r.name(t), len(n))
print("OK 4: Außerhalb des Musters ist jede Variante genau A, innerhalb gilt die Anmeldung, 27 Varianten, Nachbarn von Hand geprüft")

# ------------------------------------------------------------------ künstliche Märkte: Zufallskerzen, auf Wunsch mit Sommerloch
LOCH = 0.0
SPALTEN = ["NoDur", "Durbl", "Manuf", "Enrgy", "Chems", "BusEq", "Telcm", "Utils", "Shops", "Hlth", "Money", "Other"]
BEGINN = {"^GSPC": "1928-01-03", "^NDX": "1985-10-01", "^IXIC": "1971-02-05", "^N225": "1965-01-05", "^GDAXI": "1987-12-30", "^FTSE": "1984-01-03", "^HSI": "1986-12-31",
          "^FCHI": "1990-03-01", "^SSMI": "1990-11-09", "^AEX": "1992-10-12", "BBK_USDDEM": "1965-01-04", "BBK_EURUSD": "1999-01-04", "BBK_GOLDDEM": "1968-06-03"}


def kerzen(von, bis, seed, mittel=0.0004, schw=0.011, start=100.0, markt=True):
    """LOCH: So viel bringt ein Tag von Mai bis Oktober weniger und von November bis April mehr."""
    z, t = np.random.default_rng(seed), pd.bdate_range(von, bis)
    t = t[z.random(len(t)) > 0.02]
    s = schw * np.exp(0.5 * np.sin(np.arange(len(t)) / 90))
    c = start * np.exp(np.cumsum(z.normal(mittel, s) + (LOCH if markt else 0) * np.where((t.month >= 5) & (t.month <= 10), -1, 1)))
    o = np.concatenate([[start], c[:-1]]) * np.exp(z.normal(0, s / 3))
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c), low=np.minimum(o, c), close=c, adj=c, volume=1000.0), index=t)


def roh(symbol):
    nr, ende = sum(ord(x) * 31 ** i for i, x in enumerate(symbol)) % 100000, "2023-12-29"
    if symbol in ("^IRX", "^TNX"):
        t = pd.bdate_range("1962-01-02", ende)
        return pd.DataFrame(dict(close=4 + 2 * np.sin(np.arange(len(t)) / 700)), index=t)
    if symbol == "FRED_GELDMARKT_DE":
        t = pd.date_range("1960-01-01", ende, freq="MS")
        return pd.DataFrame(dict(close=3 + np.sin(np.arange(len(t)) / 40)), index=t)
    if symbol[:4] == "BBK_":
        return kerzen(BEGINN[symbol], ende if symbol == "BBK_EURUSD" else "1998-12-30", nr, 0, 0.005, {"BBK_USDDEM": 3.0, "BBK_EURUSD": 1.15, "BBK_GOLDDEM": 5000.0}[symbol], False)[["close"]]
    if symbol == "^SP500TR":
        d = roh("^GSPC")
        return d[d.index >= "1988-01-04"]
    if symbol == "SXRV.DE":                                                    # der ETF folgt seinem Index, wie der echte
        d = roh("^NDX")[["close"]].reindex(pd.bdate_range("2010-11-02", ende)).ffill()
        return pd.DataFrame(dict(open=d["close"].shift(1).bfill(), high=d["close"], low=d["close"], close=d["close"], adj=d["close"], volume=1000.0))
    d = kerzen(BEGINN.get(symbol, "2010-10-01" if ".DE" in symbol or ".PA" in symbol else "1999-03-10"), ende, nr)
    return pd.concat([d[d.index != "1985-10-01"], kerzen("1985-10-01", "1985-10-01", 2)]).sort_index() if symbol == "^IXIC" else d


def lies_french(datei):
    d = kerzen("1926-07-01", "2023-12-29", 77)["close"].pct_change().fillna(0.0)
    if "Industry" in datei:
        return pd.DataFrame({x: d for x in SPALTEN})
    return pd.DataFrame({"Mkt-RF": np.multiply(100, d) - 0.01, "SMB": 0.0, "HML": 0.0, "RF": 0.01})


def reihen(loch):
    global LOCH
    LOCH = loch
    daten._CACHE.clear(), branchen._CACHE.clear()
    return branchen.dazu(daten.reihen())


assert not (TMP / "gibt-es-nicht").exists()
quellen.lies_forschung, quellen.lies_french = roh, lies_french
R = reihen(0.0)
zehn, pruef = r.zehn_maerkte(R), r.pruef_orte(R)
assert [o.name for o in zehn] == ["US-Gesamtmarkt", "sp500", "nasdaq", "dax", "ftse", "cac", "smi", "aex", "nikkei", "hsi"] and [o.name for o in pruef] == ["ETF 2013–2020", "Nasdaq in Euro 1972–2020"]
assert all(o.tage[-1] <= tag("2020-12-31") for o in zehn + pruef) and all(o.tage[-1] <= tag("2012-12-31") for o in r.zehn_maerkte(R, r.LERNEN_BIS)) and pruef[0].tage[0] >= tag("2013-01-01")
print(f"künstliche Märkte fertig ({time.time() - T0:.0f} s)")
for o, b, s in ((pruef[0], "Frankfurt", 0), (zehn[3], "Frankfurt", 0), (zehn[0], "New York", 1)):            # ETF und DAX handeln zur Eröffnung, die French-Reihe hat nur Schlusskurse
    w = o.korb.welt
    assert np.array_equal(r.lage(o.korb).tag, r.Lage(w.tage, b, np.full(w.T, bool(s))).tag), o.name

# ------------------------------------------------------------------ 5 Kein Blick in die Zukunft
for o in zehn + pruef:
    assert np.array_equal(gewichte(r.A_IMMER, o.korb), gewichte(r.A, o.korb)), o.name                      # „mal 1“ ist auf den letzten Bit Kandidat A
    for t in r.VARIANTEN:
        W = gewichte(t, o.korb)
        assert W.min() >= 0 and W.sum(1).max() <= 1, r.name(t)                                              # kein Hebel, keine Leerverkäufe
bau = lambda x: [o.korb for o in r.zehn_maerkte(x) + r.pruef_orte(x)]
assert zukunft.pruefe(r.VARIANTEN, bau, R) == []


def _schummel(p, korb):
    """„Letzter Handelstag des Monats“, nachgesehen in den Kursen statt im Kalender."""
    m = daten.kalender(korb.welt.tage).month.to_numpy()
    W = np.zeros((korb.welt.T, korb.welt.K))
    W[:, korb.kern] = np.where(np.append(m[1:] != m[:-1], True), r.grund(p, korb)[1], 0.0)
    return W


r.registriere("schummel", 1, _schummel, lambda p: 1)
assert zukunft.pruefe([{"schummel": r.GRUND, "schwelle": {"punkte": 10}}], bau, R)
del r.BAUSTEINE["schummel"]
print(f"OK 5: Ohne Muster ist jede Variante genau A, nie über 100 %, keine kennt die Zukunft, ein Schummel-Kalender aus den Kursen fällt auf ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 6 Schneller Rechner = rechner.py, Maße von Hand
nah = lambda x, y, wie=1e-9: abs(x - y) <= wie * max(1, abs(y))
for o, wer, kosten in ((pruef[0], range(28), 0.1), (pruef[0], range(28), 0.2), (pruef[1], range(0, 28, 9), 0.1), (zehn[3], range(2, 28, 5), 0.2)):
    e = r.rechne(o, r.VARIANTEN, r.echt(o, r.VARIANTEN), kosten)
    for v in wer:
        t = [*r.VARIANTEN, r.A][v]
        k = pruefung.konto(gewichte(t, o.korb), o.korb, daten.datum(o.tage[0]), daten.datum(o.tage[-1]), schwelle(t), kosten)
        assert nah(e["jahresende"][-1, v, 0], k["_konto"][-1]) and nah(-100 * e["dd"][v, 0], k["dd"]) and e["verkaeufe"][v, 0] == k["verkaeufe"] and nah(100 * e["calmar"][v, 0], 100 * k["calmar"]), (o.name, v)
        assert np.abs(np.cumprod(1 + e["ertrag"][:, v, 0].astype(float)) / k["_konto"] - 1).max() < 1e-4
    assert e["orders"][27, 0] == vergleich.auftraege(gewichte(r.A, o.korb), o.korb, daten.datum(o.tage[0]), daten.datum(o.tage[-1]), 0.10, kosten=kosten)["zahl"]
x = np.array([[0.03, 0.01, 0.02], [0.01, 0.0, 0.0]])[:, :, None]                                           # Tageserträge von zwei Varianten und A an zwei Tagen
assert np.allclose(r.vorsprung(x)[:, 0], [21.0, 0.0])                                                      # 1 Punkt am Tag mehr = 21 im Monat, halb so viel von allem = 0
assert np.allclose(r.zu_a(np.array([[2.0, -0.5], [1.0, -1.0]])), [[2.0, 1.5]]) and np.allclose(r.anteil([0, 1, 2, 3], [2, 9, -1]), [0.6, 0.2, 1.0])
w = np.zeros((2, 27, 1))
w[0, nr["A mal 0 von Mai bis September"]] = 0.30                                                            # eine einsame Spitze gegen einen breiten guten Bereich
for n in ("A mal 0,75 von Juni bis Oktober", "A mal 0,5 von Juni bis Oktober", "A mal 0,75 von Mai bis Oktober", "A mal 0,75 von Juni bis September"):
    w[0, nr[n]] = 0.14
g, k = r.waehle(w)
assert k[0] == nr["A mal 0,75 von Juni bis Oktober"] and nah(g[k[0], 0], 0.14) and nah(g[nr["A mal 0 von Mai bis September"], 0], 0.30 / 4)
w = dict(halb=np.ones((10, 2, 1, 4)), ganz=np.ones((10, 1, 4)))
w["halb"][:, 1, 0, 1], w["ganz"][:3, 0, 2], w["ganz"][:4, 0, 3] = -1, -1, -1
assert r.ist_breit(w, np.zeros(4, int)).tolist() == [True, False, True, False]                              # zweite Hälfte schlecht, 7 von 10, 6 von 10
assert r.in_beiden(np.array([[[1.0, 3.0]], [[2.0, -1.0]]]), np.zeros(2, int)).tolist() == [1.0, -1.0]
zwei = [zehn[1], zehn[9]]
m = r.messen(zwei, r.VARIANTEN[:3], lambda o: r.echt(o, r.VARIANTEN[:3]))
je = [pd.DataFrame(r.rechne(o, r.VARIANTEN[:3], r.echt(o, r.VARIANTEN[:3]))["ertrag"][:, :, 0], index=o.tage) for o in zwei]
alle = sorted(set(je[0].index) | set(je[1].index))
depot = sum(x.reindex(alle).fillna(0.0) for x in je).div(np.where(np.array(alle) >= zwei[1].tage[0], 2, 1), axis=0)      # vor dem zweiten Markt zählt nur der erste
for z, x in enumerate((depot[depot.index < tag("2013-01-01")], depot[depot.index >= tag("2013-01-01")])):
    assert np.allclose(m["depot"][z, :, 0], [2100 * (x[v].mean() * x[3].std() / x[v].std() - x[3].mean()) for v in range(3)], atol=1e-5)
print(f"OK 6: Der schnelle Rechner stimmt mit rechner.py überein, Vorsprung, Auswahl, Breite und Welt-Depot von Hand geprüft ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 7 Die ganze Suche an künstlichen Märkten: ohne Kalendereffekt und mit Sommerloch
sag = lambda *x: None
null = r.ziehen(R, 40, 40, sag)
assert {k: v.shape for k, v in null.items()} == dict(depot=(2, 27, 40), ganz=(10, 27, 40), neu=(10, 27, 40), halb=(10, 2, 27, 40), calmar=(2, 27, 40))
nichts = r.lernen(R, null)
assert nichts["probe1"] > 0.05, nichts["probe1"]                                                            # wo nichts ist, wird nichts gefunden
rng = np.random.default_rng(3)


def andere_zukunft(x):
    """Dieselben Kurse bis 2012, danach ganz andere."""
    f = np.exp(np.cumsum(np.where(x.tage >= tag("2013-01-01"), rng.normal(0.001, 0.02, len(x.tage)), 0.0)))
    return daten.Reihe(x.name, x.tage, x.handel * f, x.close * f, x.div, x.info)


gleich = r.lernen({k: andere_zukunft(x) for k, x in R.items()}, null)
assert gleich == nichts                                                                                     # die Auswahl kennt nur die Zeit bis 2012
R2 = reihen(0.0006)
null2 = r.ziehen(R2, 40, 40, sag)
loch = r.lernen(R2, null2)
assert r.P[loch["kandidat"]]["art"] == "S" and loch["probe1"] <= 0.05 and loch["breit"] and loch["probe1_a"] > 0.3, loch["probe1"]
fertig = r.pruefen(R2, null2, loch, 40)
assert fertig["probe2"] <= 0.05 and fertig["bedingungen"]["4 besser als A in beiden Zeiträumen"] and fertig["index"]["Mai bis Oktober"]["p"] == [1 / 41, 1 / 41]
assert min(fertig["index"][x]["p"][0] for x in ("letzte 1 plus erste 3", "vor US-Feiertag", "Fed-Tag und Tag davor")) > 0.05
e, k = fertig["orte"]["ETF 2013–2020"], loch["kandidat"]
assert nah(e["Kandidat"]["calmar"], fertig["varianten"][k]["calmar"][0]) and nah(e["Kandidat"]["monat"], fertig["varianten"][k]["monat"][0]) and nah(e["Kandidat"]["orders_jahr"] - e["A"]["orders_jahr"], fertig["varianten"][k]["orders_mehr"][0])
assert fertig["gates"]["Kandidat"]["ergebnis"]["calmar"] == e["Kandidat"]["calmar"] and fertig["startmonate"]["A"]["ueber_a"] == 0 and fertig["startmonate"]["A"]["zahl"] == 85
us = r.zehn_maerkte(R2)[0]
assert nah(fertig["zins"]["A"]["monat"], pruefung.konto(gewichte(r.A, us.korb), us.korb, daten.datum(us.tage[0]), daten.datum(us.tage[-1]), 0.10)["monat"]) and fertig["zins"]["A, mit Zins"]["monat"] > fertig["zins"]["A"]["monat"]
assert fertig["besser_als_a"] == all(fertig["bedingungen"].values()) and (fertig["siegel"] == "zu") != fertig["besser_als_a"]
print(f"OK 7: Ohne Kalendereffekt fällt die Probe durch (p {nichts['probe1']:.2f}), ein eingebautes Sommerloch findet sie ({r.VARIANTEN[k] and r.name(r.VARIANTEN[k])}). Ausgewählt wird ohne die Zeit ab 2013 ({time.time() - T0:.0f} s)")
print("   ", fertig["bedingungen"])
stand = dict(eichen=dict(stufen={x: dict(vorsprung=0.01, probe1=0.5, probe2=0.0) for x in runde10_text.AUFSATZ}), lernen=loch, pruefen=fertig)
lade, protokoll.lade = protokoll.lade, lambda familie, was: stand[was]
zeilen = [x for x in runde10_text.text().splitlines() if x]
protokoll.lade = lade
trenner = [set(x) == set("|-") for x in zeilen] + [False]
assert sum(trenner) == 9 and sum(x.count(" · ") for x in zeilen) == 27                                      # neun Tabellen für den Bericht, jede Variante in genau einem Feld,
assert all(x.count("|") == y.count("|") or trenner[i + 2] for i, (x, y) in enumerate(zip(zeilen, zeilen[1:])))  # jede Zeile so breit wie ihr Kopf
assert any(x.startswith(f"| **A unverändert** | {runde10_text.mdc(e['A']['monat'], e['A']['dd'], e['A']['calmar'])} |") for x in zeilen)

# ------------------------------------------------------------------ 8 Erfundene Kalender mit Vorwissen
w = r.wissen(R)
rang = np.argsort(np.argsort(w["halbjahr"].reshape(r.JAHRE, 12), 1), 1).reshape(-1)
aus = r.erfinde("halbjahr", 1.0, w, 5, 1)["aus"]
assert (aus.reshape(r.JAHRE, 12, 5).sum(1) == 6).all() and np.array_equal(aus[:, 0], rang < 6)
aus = r.erfinde("halbjahr", 0.6, w, 100, 1)["aus"]
assert (aus.reshape(r.JAHRE, 12, 100).sum(1) == 6).all() and abs((aus & (rang < 6)[:, None]).sum() / aus.sum() - 0.6) < 0.01
u = r.erfinde("fenster", 1.0, w, 20, 1)["monat"]
assert all((w["fenster"][(x * r.STELLEN).astype(int), np.arange(12 * r.JAHRE)] >= np.median(w["fenster"], 0) - 1e-12).all() for x in u.T)       # immer aus der besseren Hälfte
r.ARTEN = {"halbjahr": ("S", (1.0,))}
x = r.eichen(R, null, 4, sag)["halbjahr 100"]
assert x["probe1"] == x["probe2"] == x["gruppe"] == x["breit"] == 1 and x["wirkung"] > 1
print(f"OK 8: Erfundene Kalender haben genau die verlangte Trefferquote und bestehen die Probe, wenn sie alles wissen ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 9 Reihenfolge der Schritte, Siegel
assert r.angemeldet() and all(geht_nicht(SystemExit, x) for x in (r.schritt_lernen, r.schritt_pruefen, runde10_text.text))
protokoll.speichere(r.FAMILIE, "eichen", dict(probe1_passt=False, probe2_passt=True))
assert geht_nicht(SystemExit, r.schritt_lernen) and not (protokoll.ordner(r.FAMILIE) / "ziehungen.npz").exists()
echt, r.PROTOKOLL = r.PROTOKOLL, TMP / "leer.csv"
r.PROTOKOLL.write_text("datum;wer;familie\n", encoding="utf-8")
assert geht_nicht(SystemExit, r.schritt_eichen)
r.PROTOKOLL = echt
assert max(int(x.tage[-1]) for x in daten.reihen().values()) <= tag("2020-12-31") and not siegel.offen()
assert not siegel.pfad(r.FAMILIE).exists()                                                                  # nichts festgeschrieben, das Siegel bleibt zu
assert not [m for m in sys.modules if m == "app" or m.startswith("app.")]
print(f"OK 9: Ohne Anmeldung, passende Probe und gewählten Kandidaten läuft nichts, das Siegel ist zu ({time.time() - T0:.0f} s)")
