"""Tests für Suche 12 (sim/suche/runde12.py): Erholungs-Phase und Ampeln von Hand, kein Blick in die Zukunft, schneller Rechner gegen den alten, Würfel-Ampeln und
erfundene Ampeln, die ganze Suche an erfundenen Märkten mit und ohne schnelle Erholungen, Reihenfolge der Schritte, Siegel bleibt zu.
Künstliche Kurse, kein Netzwerk, keine Datenbank, kein Broker, nichts aus app/.   Start:  python tests/test_suche12.py   (ein bis zwei Minuten)"""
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

from sim.suche import branchen, daten, protokoll, pruefung, quellen, rechner, runde12 as r, runde12_text, siegel, vergleich, zukunft
from sim.suche.bausteine import gewichte, schwelle
from sim.suche.daten import tag

assert not [m for m in sys.modules if m == "app" or m.startswith("app.")]


def geht_nicht(art, f, *a):
    try:
        f(*a)
    except art:
        return True
    return False


nah = lambda x, y, wie=1e-9: abs(x - y) <= wie * max(1, abs(y))

# ------------------------------------------------------------------ 1 Phase und Ampeln gegen eine langsame Rechnung nach dem Regeltext
z = np.random.default_rng(1)
X = 100 * np.exp(np.cumsum(z.normal(0, 0.02, (900, 3)), 0))
c = X[:, 0]
hoch = np.array([c[max(0, t - 249):t + 1].max() for t in range(900)])
tief = 1 - c / hoch
seit = np.array([max(i for i in range(max(0, t - 249), t + 1) if c[i] == hoch[t]) for t in range(900)])
assert np.array_equal(r.extrem(X, 20, np.maximum), np.array([X[max(0, t - 19):t + 1].max(0) for t in range(900)])) and np.array_equal(r.extrem(c, 7, np.minimum), [c[max(0, t - 6):t + 1].min() for t in range(900)])
assert np.allclose(r.tiefe(c), tief) and np.array_equal(r.seit_hoch(c), seit)
for prozent, zurueck in ((10, 60), (15, 60), (20, 40)):
    assert np.array_equal(r.phase(c, prozent, zurueck), [tief[max(0, t - zurueck + 1):t + 1].max() >= prozent / 100 for t in range(900)])


def langsam(x, art, zahl, ab):
    out, an = [], False
    for t in range(len(x)):
        if art == "D":
            out.append(t >= zahl - 1 and x[t] > x[t - zahl + 1:t + 1].mean())
        elif art == "H":
            fenster = x[max(0, t - zahl + 1):t + 1]
            an = False if x[t] <= fenster.min() else True if x[t] >= fenster.max() else an
            out.append(an)
        else:
            out.append(x[t] >= (1 + zahl / 100) * x[ab[t]:t + 1].min())
    return np.array(out)


for art, zahl in r.ARTEN:
    viele = r.ampel(X, art, zahl, seit)
    for d in range(3):
        ist = langsam(X[:, d], art, zahl, seit)
        assert np.array_equal(r.ampel(X[:, d], art, zahl, seit), ist) and np.array_equal(viele[:, d], ist) and 0.1 < ist.mean() < 0.95, (art, zahl)
assert r.ampel(X, "immer", 0).all()
print("OK 1: Hoch aus 250 Tagen, Erholungs-Phase und die drei Ampeln stimmen mit einer langsamen Rechnung nach dem Regeltext überein")

# ------------------------------------------------------------------ 2 Varianten, Nachbarn, Auswahl
assert len(r.VARIANTEN) == 24 and len({str(t) for t in r.VARIANTEN}) == 24 and len({r.name(t) for t in r.VARIANTEN}) == 24 and sum(p["bremse"] for p in r.P) == 6
nr = {(p["ampel"], p["tiefe"], p["drittel"], p["bremse"]): v for v, p in enumerate(r.P)}
nachbar = lambda *k: {n for n, v in nr.items() if r.GLATT[nr[k], v] > 0 and n != k}
assert nachbar("D", 10, 1, False) == {("D", 15, 1, False), ("D", 10, 2, False)} and nachbar("H", 15, 2, False) == {("H", 10, 2, False), ("H", 20, 2, False), ("H", 15, 1, False), ("H", 15, 2, True)}
assert nachbar("T", 15, 3, True) == {("T", 15, 2, True)} and np.allclose(r.GLATT.sum(1), 1)
for t in r.VARIANTEN + r.IMMER:
    n, p = r.nachbarn(t), t["erholung_a"]
    assert len({str(x) for x in n}) == len(n) == 12 + 2 * (p["ampel"] != "immer") + (1 if p["drittel"] in (1, 3) else 2), (r.name(t), len(n))
    assert all(sum(x["erholung_a"][k] != p[k] for k in p) + (x["schwelle"]["punkte"] != 10) == 1 for x in n)
w = np.full((24, 3), -1.0)
w[[nr["D", 10, 1, False], nr["D", 15, 1, False], nr["D", 20, 1, False]], 0] = 0.8                           # fast so gut wie zwei Drittel: Der kleinere Eingriff gewinnt
w[[nr["D", 10, 2, False], nr["D", 15, 2, False], nr["D", 20, 2, False]], 0] = 1.0
w[[nr["D", 10, 1, False], nr["D", 15, 1, False], nr["D", 20, 1, False]], 1] = 0.1                           # viel schlechter als zwei Drittel: Dann gewinnen die zwei Drittel
w[[nr["D", 10, 2, False], nr["D", 15, 2, False], nr["D", 20, 2, False]], 1] = 1.0
g, k = r.waehle(w)
assert r.P[k[0]]["drittel"] == 1 and r.P[k[0]]["ampel"] == "D" and g[k[0], 0] < g[:, 0].max() and r.P[k[1]]["drittel"] == 2 and np.allclose(g[:, 2], -1)
assert nah(g[nr["D", 10, 1, False], 0], (0.8 + 0.8 + 1.0) / 3) and nah(g[nr["D", 20, 2, False], 1], (1.0 + 1.0 + 0.1) / 3)
print("OK 2: 24 Varianten, Nachbarn von Hand geprüft, unter fast gleich guten gewinnt der kleinste Eingriff")

# ------------------------------------------------------------------ künstliche Märkte: Zufallskerzen, auf Wunsch mit schnellen Erholungen nach jedem Absturz
ERHOLT = False
SPALTEN = ["NoDur", "Durbl", "Manuf", "Enrgy", "Chems", "BusEq", "Telcm", "Utils", "Shops", "Hlth", "Money", "Other"]
BEGINN = {"^GSPC": "1928-01-03", "^NDX": "1985-10-01", "^IXIC": "1971-02-05", "^N225": "1965-01-05", "^GDAXI": "1987-12-30", "^FTSE": "1984-01-03", "^HSI": "1986-12-31",
          "^FCHI": "1990-03-01", "^SSMI": "1990-11-09", "^AEX": "1992-10-12", "BBK_USDDEM": "1965-01-04", "BBK_EURUSD": "1999-01-04", "BBK_GOLDDEM": "1968-06-03"}


def kerzen(von, bis, seed, mittel=0.0004, schw=0.011, start=100.0, markt=True):
    """ERHOLT: Alle zwei bis drei Jahre fällt jeder Markt 40 Tage lang und steigt danach 50 Tage lang kräftig. Alle Märkte zugleich, wie in echt."""
    z, t = np.random.default_rng(seed), pd.bdate_range(von, bis)
    t = t[z.random(len(t)) > 0.02]
    s = schw * np.exp(0.5 * np.sin(np.arange(len(t)) / 90))
    zug = np.zeros(len(t))
    if ERHOLT and markt:
        plan, tage = np.random.default_rng(5), t.to_numpy().astype("datetime64[D]").astype(int)
        beginn = tag("1927-06-01") + np.cumsum(plan.integers(700, 1100, 50))
        for b in beginn:
            zug[(tage >= b) & (tage < b + 56)] = -0.008
            zug[(tage >= b + 56) & (tage < b + 126)] = 0.006
    c = start * np.exp(np.cumsum(z.normal(mittel, s) + zug))
    o = np.concatenate([[start], c[:-1]]) * np.exp(z.normal(0, s / 3))
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c), low=np.minimum(o, c), close=c, adj=c, volume=1000.0), index=t)


def roh(symbol):
    nummer, ende = sum(ord(x) * 31 ** i for i, x in enumerate(symbol)) % 100000, "2023-12-29"
    if symbol in ("^IRX", "^TNX"):
        t = pd.bdate_range("1962-01-02", ende)
        return pd.DataFrame(dict(close=4 + 2 * np.sin(np.arange(len(t)) / 700)), index=t)
    if symbol == "FRED_GELDMARKT_DE":
        t = pd.date_range("1960-01-01", ende, freq="MS")
        return pd.DataFrame(dict(close=3 + np.sin(np.arange(len(t)) / 40)), index=t)
    if symbol[:4] == "BBK_":
        return kerzen(BEGINN[symbol], ende if symbol == "BBK_EURUSD" else "1998-12-30", nummer, 0, 0.005, {"BBK_USDDEM": 3.0, "BBK_EURUSD": 1.15, "BBK_GOLDDEM": 5000.0}[symbol], False)[["close"]]
    if symbol == "^SP500TR":
        d = roh("^GSPC")
        return d[d.index >= "1988-01-04"]
    if symbol == "SXRV.DE":                                                    # der ETF folgt seinem Index, wie der echte
        d = roh("^NDX")[["close"]].reindex(pd.bdate_range("2010-11-02", ende)).ffill()
        return pd.DataFrame(dict(open=d["close"].shift(1).bfill(), high=d["close"], low=d["close"], close=d["close"], adj=d["close"], volume=1000.0))
    d = kerzen(BEGINN.get(symbol, "2010-10-01" if ".DE" in symbol or ".PA" in symbol else "1999-03-10"), ende, nummer)
    return pd.concat([d[d.index != "1985-10-01"], kerzen("1985-10-01", "1985-10-01", 2)]).sort_index() if symbol == "^IXIC" else d


def lies_french(datei):
    d, z = kerzen("1926-07-01", "2023-12-29", 77)["close"].pct_change().fillna(0.0), np.random.default_rng(78)
    if "Industry" in datei:                                                     # jede Branche = Markt plus eigenes Rauschen, gleiche Tage
        return pd.DataFrame({x: d + z.normal(0, 0.004, len(d)) for x in SPALTEN})
    return pd.DataFrame({"Mkt-RF": np.multiply(100, d) - 0.01, "SMB": 0.0, "HML": 0.0, "RF": 0.01})


def reihen(erholt):
    global ERHOLT
    ERHOLT = erholt
    daten._CACHE.clear(), branchen._CACHE.clear(), r._Q.clear()
    return branchen.dazu(daten.reihen())


assert not (TMP / "gibt-es-nicht").exists()
quellen.lies_forschung, quellen.lies_french = roh, lies_french
R = reihen(False)
zwanzig, (etf, lang) = r.zwanzig_orte(R), r.pruef_orte(R)
assert [o.name for o in zwanzig[:10]] == ["US-Gesamtmarkt", "sp500", "nasdaq", "dax", "ftse", "cac", "smi", "aex", "nikkei", "hsi"] and len(zwanzig) == 20 and zwanzig[2].name == r.REIHE[r.NASDAQ]
assert all(o.tage[-1] <= tag("2020-12-31") for o in (*zwanzig, etf, lang)) and etf.tage[0] >= tag("2013-01-01") and nah(r.STIMMEN.sum(), 11)
print(f"künstliche Märkte fertig ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 3 Zielgewichte: ohne Phase oder bei Rot genau A, sonst der Mindestanteil. Kein Blick in die Zukunft
a, b = np.array([0.0, 1 / 3, 2 / 3, 1.0]), np.array([0.5, 1.0, 0.4, 0.8])
assert np.allclose(r.mehr(r.VARIANTEN[nr["D", 10, 1, False]]["erholung_a"], a, b), [1 / 3, 1 / 3, 1 / 3, 0.8]) and np.allclose(r.mehr(r.VARIANTEN[nr["D", 15, 2, True]]["erholung_a"], a, b), [1 / 3, 2 / 3, 0.8 / 3, 0.8])
for o in (etf, lang, zwanzig[0], zwanzig[3]):
    WA, w, k = gewichte(r.A, o.korb)[:, o.korb.kern], o.korb.welt, o.korb.kern
    c, tage = w.sig[k][0], w.tage
    for t in r.VARIANTEN[::5] + r.IMMER[:1]:
        p, W = t["erholung_a"], gewichte(t, o.korb)[:, k]
        an = np.logical_and(r.in_phase(o.korb, p["tiefe"]), r.gruen(o.korb, p["ampel"], p["zahl"]))
        assert np.array_equal(W[~an], WA[~an]) and (W[an] >= WA[an]).all() and W.max() <= 1 and W.min() >= 0 and (p["bremse"] or W[an].min() >= p["drittel"] / 3) and 0.01 < an.mean() < 0.9, r.name(t)
    if len(c) == len(tage):                                                                                # Signal vom Vortag: Am Handelstag t gilt der Schluss von t - 1
        assert np.array_equal(r.in_phase(o.korb, 15)[1:], r.phase(c, 15)[:-1]) and np.array_equal(r.gruen(o.korb, "D", 20)[1:], r.ampel(c, "D", 20)[:-1]), o.name
    assert np.array_equal(gewichte(r.HALTEN, o.korb)[o.s, k], np.ones(len(o.tage)))
bau = lambda x: [o.korb for o in r.zwanzig_orte(x)[1:12] + r.pruef_orte(x)]
assert zukunft.pruefe(r.VARIANTEN, bau, R) == []


def _schummel(p, korb):
    """Die Ampel von morgen."""
    W = np.zeros((korb.welt.T, korb.welt.K))
    W[:, korb.kern] = np.append(r.gruen(korb, "D", 20)[2:], [False, False])
    return W


r.registriere("schummel", 1, _schummel, lambda p: 1)
assert zukunft.pruefe([{"schummel": {}, "schwelle": {"punkte": 10}}], bau, R)
del r.BAUSTEINE["schummel"]
print(f"OK 3: Außerhalb der grünen Phase ist jede Variante genau A, nie über 100 %, keine kennt die Zukunft, eine Ampel von morgen fällt auf ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 4 Schneller Rechner = rechner.py, Maße von Hand
ab13 = tag("2013-01-01")
orte = [zwanzig[0], zwanzig[3], zwanzig[8], lang, etf]                                                     # fünf Kalender auf einmal
T = r.Tafel(orte, [(tag("1990-01-01"), tag("1995-12-31"))])
x = r.rechne(T, *r.soll_aus(T, r.ALLE, r._mit_immer(orte), r.ALLE_WELCHE), kosten=0.2, genau=True)
y = r.auswerten(x)
for m, o in enumerate(orte):
    von, bis, A_ertrag = daten.datum(o.tage[0]), daten.datum(o.tage[-1]), None
    for v in (31, 0, 9, 19, 23, 25, 30):
        t = [*r.ALLE, r.A][v]
        k = pruefung.konto(gewichte(t, o.korb), o.korb, von, bis, 0.10, 0.2)
        assert nah(-100 * x["dd"][m, v, 0], k["dd"]) and x["verkaeufe"][m, v, 0] == k["verkaeufe"] and nah(100 * (x["jahresende"][-1, m, v, 0] - 1), k["gesamt"] if "gesamt" in k else 100 * (k["_konto"][-1] - 1)), (o.name, v)
        e = np.diff(k["_konto"], prepend=1.0) / np.concatenate([[1.0], k["_konto"][:-1]])
        if v == 31:
            A_ertrag = e
            assert x["orders"][m, v, 0] == vergleich.auftraege(gewichte(r.A, o.korb), o.korb, von, bis, 0.10, kosten=0.2)["zahl"]
            continue
        teile = {"ganz": o.tage < ab13, "neu": o.tage >= ab13}
        for n, wo in teile.items():
            if wo.any():
                f, g = e[wo], A_ertrag[wo]
                assert nah(y[n][m, v, 0], 2100 * (f.mean() * g.std() / f.std() - g.mean()), 1e-7), (o.name, v, n)
        if teile["ganz"].any():
            c = int(teile["ganz"].sum()) // 2
            assert nah(y["halb"][0, m, v, 0], 2100 * (e[:c].mean() * A_ertrag[:c].std() / e[:c].std() - A_ertrag[:c].mean()), 1e-7)
            f = np.where((o.tage >= tag("1990-01-01")) & (o.tage <= tag("1995-12-31")), A_ertrag, e)[teile["ganz"]]
            g = A_ertrag[teile["ganz"]]
            assert nah(r.auswerten(x, [1])["ganz"][m, v, 0], 2100 * (f.mean() * g.std() / f.std() - g.mean()), 1e-7)        # in diesem Fenster zählen die Erträge von A
assert np.allclose(x["calmar"][4, 30, 0], pruefung.konto(pruefung.fest(etf.korb, [etf.korb.kern]), etf.korb, *pruefung.PRUEFEN, 0.0, 0.2)["calmar"])      # „immer voll“ ist Halten
w = dict(halb=np.ones((2, 20, 1, 4)), ganz=np.ones((20, 1, 4)))
w["halb"][1, :, 0, 1], w["ganz"][:3, 0, 2], w["ganz"][:4, 0, 3] = -1, -1, -1
assert r.ist_breit(w)[0].tolist() == [True, False, True, False] and np.allclose(r.anteil([0, 1, 2, 3], [2, 9, -1]), [0.6, 0.2, 1.0])
assert np.allclose(r.mittel(np.concatenate([np.full((10, 1, 1), 2.0), np.full((10, 1, 1), 13.0)])), (20 + 13) / 11)          # zehn Branchen zählen zusammen wie ein Markt
m = dict(bis2012=np.array([0.1, 0.0]), ab2013=np.array([0.3, 0.2]))
assert np.allclose(r.zweimal(dict(bis2012=np.array([[0.2], [0.5]]), ab2013=np.array([[0.35], [0.1]])), m)[:, 0], [0.05, -0.1])
print(f"OK 4: Der schnelle Rechner stimmt mit rechner.py überein, Vorsprung, Breite und Abstand zur mittleren Würfel-Ampel von Hand geprüft ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 5 Würfel-Ampeln und erfundene Ampeln
B = r.Bank(R)
W = B.wuerfel
drin = np.stack([np.interp(T.tage, o.tage, r.in_phase(o.korb, 15)[o.s].astype(float)) for o in zwanzig[:1]], 1)
assert B.einbrueche and all(a <= b for a, b in B.einbrueche) and all(y[0] > x[1] for x, y in zip(B.einbrueche, B.einbrueche[1:])) and drin.any()
L = W.pfade([[1, 0], [1, 1], [1, 0]])
assert all(np.array_equal(x[:, 0], x[:, 2]) and not np.array_equal(x[:, 0], x[:, 1]) for x in L)                                # gleiche Saat, gleiche Ampel
m, L0 = W.m[1], np.zeros((len(W.m[1].c), 1))
for art, zahl in (("D", 20), ("H", 20)):                                                                    # volles Wissen = genau die echte Ampel, zehn Tage früher
    vorher, echt = W.ampel(m, L0, art, zahl, wissen=1.0)[:, 0], r.ampel(np.exp(np.cumsum(m.r)), art, zahl)
    assert np.array_equal(vorher[300:-10], echt[310:]), art
for o, x, y in zip(zwanzig, r.am_handelstag(zwanzig, W.echt()), r.echte_ampeln(zwanzig, r.DREI)):           # beide Wege zur echten Ampel geben dasselbe
    assert np.array_equal(x[o.s], y[o.s]), o.name
n = np.stack([r.ampel(W.m[r.NASDAQ].c, a, z, W.m[r.NASDAQ].ab) for a, z in r.ARTEN], 1)[:, :, None]
assert all(np.array_equal(x[o.s], r.echte_ampeln([o], r.ARTEN)[0][o.s]) for o, x in zip((etf, lang), r.am_handelstag([etf, lang], [n, n])))
neues_tief = np.array([m.c[t] <= m.c[m.ab[t]:t + 1].min() for t in range(len(m.c))])
an, blind = W.ampel(m, L[1], "D", 20), W.ampel(m, L[1], "D", 20, blind=10)
zuletzt = np.array([neues_tief[max(0, t - 9):t + 1].any() for t in range(len(m.c))])
assert np.array_equal(blind, an & ~zuletzt[:, None]) and zuletzt.mean() > 0.05
vorher = max(np.abs(W.haeufigkeit([W.ampel(m, x, "H", 20) for m, x in zip(W.m, L)]) - W.haeufigkeit([y[:, 1] for y in W.echt()])))
probe = W.einstellen([2], D=8)
assert all(np.abs(x["echt"] - x["gewuerfelt"]).max() < 0.12 for x in probe.values()) and np.abs(probe["H"]["echt"] - probe["H"]["gewuerfelt"]).max() < vorher / 3, (probe, vorher)
null = r.durchlauf(B, [[3, d] for d in range(30)], 30)
assert {k: v.shape for k, v in null.items()} == dict(bis2012=(24, 30), ab2013=(24, 30), breit=(24, 30), ohne_einbruch=(24, 30), ohne_corona=(24, 30), gates=(6, 24, 30), calmar=(5, 24, 30), abstand=(2, 3, 30))
assert (null["ohne_einbruch"] <= null["bis2012"] + 1e-12).all()
r.STUFEN, r.ERFUNDENE = [(1.0, 0)], 4
e0 = r.eichen(B, null, lambda *x: None)
assert set(e0) == {"gewürfelt", "1.0"} and e0["1.0"]["zahl"] == 1 and e0["1.0"]["bestehen"]["2 Probe 1"] == 1 and e0["1.0"]["abstand"][0][0] > e0["gewürfelt"]["abstand"][0][0] + 20, e0["1.0"]
x0 = r.eine_welt((1, 0, {a: y.tolist() for a, y in W.gefaelle.items()}, 9))
assert 0.1 <= x0["p1"] <= 1 and 0.1 <= x0["p2"] <= 1 and r.fehlalarm([x0, {**x0, "p1": 0.05}])["1 Woche"]["bestehen"]["2 Probe 1"] >= 0.5
print(f"OK 5: Würfel-Ampeln sind so oft grün wie die echten, volles Vorwissen ist die echte Ampel zehn Tage früher und besteht, auch ein Zufallsmarkt läuft durch ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 6 Die ganze Suche: ohne und mit schnellen Erholungen
nichts = r.lernen(R, null)
assert nichts["probe1"] > 0.05, nichts["probe1"]                                                            # wo nichts ist, wird nichts gefunden
zukunft.pruefe = lambda *x: []                                                                              # oben einmal ganz geprüft, das reicht
rng = np.random.default_rng(3)


def andere_zukunft(x):
    """Dieselben Kurse bis 2012, danach ganz andere."""
    f = np.exp(np.cumsum(np.where(x.tage >= ab13, rng.normal(0.001, 0.02, len(x.tage)), 0.0)))
    return daten.Reihe(x.name, x.tage, x.handel * f, x.close * f, x.div, x.info)


assert r.lernen({k: andere_zukunft(x) for k, x in R.items()}, null) == nichts                                # die Auswahl kennt nur die Zeit bis 2012
R2 = reihen(True)
B2 = r.Bank(R2)
B2.wuerfel.einstellen([2], D=8)
null2 = r.durchlauf(B2, [[3, d] for d in range(30)], 30)
fund = r.lernen(R2, null2)
k = fund["kandidat"]
assert fund["probe1"] <= 0.05 and fund["breit"] and fund["probe1_a"] > 0.05 and fund["abstand"]["D"]["p"] <= 0.05 and fund["varianten"][k]["vorsprung"] > 0.02, fund["probe1"]
d = r.pruefen(R2, null2, fund)
e = d["orte"]["ETF 2013–2020"]
assert d["bedingungen"]["2 Probe 1"] and nah(e["Kandidat"]["calmar"], d["varianten"][k]["calmar"][0]) and nah(e["Kandidat"]["monat"], d["varianten"][k]["monat"][0]) and nah(e["Kandidat"]["dd"], d["varianten"][k]["dd"][0])
assert nah(e["Kandidat"]["calmar"] / e["A"]["calmar"], d["varianten"][k]["zu_a"][0]) and nah(e["Halten"]["calmar"], d["varianten"][-1]["calmar"][0]) and nah(e["Kandidat"]["orders_jahr"], d["varianten"][k]["orders_jahr"][0])
assert list(d["gates"]["Kandidat"]["gates"].values()) == d["varianten"][k]["gates"] and d["gates"]["Kandidat"]["ergebnis"]["calmar"] == e["Kandidat"]["calmar"]
n = {x["taktik"]: x["calmar"] for x in d["gates"]["Kandidat"]["nachbarn"]}
assert len(n) == len(r.nachbarn(r.VARIANTEN[k])) and d["startmonate"]["A"]["ueber_a"] == 0 and d["startmonate"]["A"]["zahl"] == 85
assert nah(d["wie_a"]["Kandidat"]["Februar bis Juni 2020"]["calmar"] / e["A"]["calmar"], d["varianten"][k]["zu_a"][4])
assert [round(x["ab2013"], 9) for x in d["varianten"]] == [round(float(x), 9) for x in r.auf_maerkten(B2.T, B2.lern_einbrueche, r._mit_immer(B2.orte), r.ALLE, r.ALLE_WELCHE)["ab2013"][:, 0]]
assert np.allclose([x["vorsprung"] for x in fund["varianten"]], r.auf_maerkten(B2.T, B2.lern_einbrueche, r._mit_immer(B2.orte), r.ALLE, r.ALLE_WELCHE)["bis2012"][:, 0], atol=1e-9)      # bis 2012 gekürzt = bis 2020 gerechnet
assert d["weiss_etwas"] == all(list(d["bedingungen"].values())[:4]) and (d["siegel"] == "zu") != all(d["bedingungen"].values()) and len(d["einbrueche"]) == len(d["varianten"][0]["einbrueche"]) == len(B2.einbrueche) + 1
x, w = d["je_markt"]["nasdaq"], d["wuerfel_nasdaq"]
o = B2.orte[r.NASDAQ]
assert nah(x["A"]["calmar"], pruefung.konto(gewichte(r.A, o.korb), o.korb, daten.datum(o.tage[0]), "2020-12-31", 0.10)["calmar"]) and list(d["je_markt"]) == [o.name for o in B2.orte[:10]]
zu = np.array([y["zu_a"] for y in d["varianten"][:24]])
hand = [all(null2["calmar"][j, k, i] >= zu[k, j] for j in (0, 1)) for i in range(30)]
assert nah(w["so_gut"], np.mean(hand)) and w["so_gut"] <= w["so_gut_eine_der_24"] and w["besser"] <= w["besser_eine_der_24"] and w["besser_echt"] == sum(all(y["bedingungen"][4:]) for y in d["varianten"][:24])
g, p, h = (gewichte(t, B2.etf.korb)[:, B2.etf.korb.kern] for t in (r.ohne_ampel(r.VARIANTEN[k]), r.VARIANTEN[k], r.A))
drin = r.in_phase(B2.etf.korb, r.P[k]["tiefe"])
assert np.array_equal(g[np.logical_not(drin)], h[np.logical_not(drin)]) and (g >= p).all() and (g > p + 1e-9).any() and len(d["ohne_ampel"]["einbrueche"]) == len(d["einbrueche"])       # ohne Ampel: außerhalb der Phase A, drinnen nie weniger
assert nah(e["ohne Ampel"]["calmar"], pruefung.konto(gewichte(r.ohne_ampel(r.VARIANTEN[k]), B2.etf.korb), B2.etf.korb, *pruefung.PRUEFEN, 0.10)["calmar"])
x = d["eingriffe"]["ETF 2013–2020"]
konten = [pruefung.konto(gewichte(t, B2.etf.korb), B2.etf.korb, *pruefung.PRUEFEN, 0.10)["_konto"] for t in (r.VARIANTEN[k], r.A)]
a, n, punkte = x["je"][0]
a = int(np.flatnonzero(B2.etf.tage == tag(a))[0])                                                           # der erste Eingriff von Hand: Ertrag je Tag, Kandidat minus A, bis zum Tag nach dem Ende
assert nah(punkte, 100 * sum((u[t] / u[t - 1] - v[t] / v[t - 1]) for u, v in [konten] for t in range(a, a + n + 1)), 1e-9)
assert len(x["je"]) == x["male"] and sum(y[1] for y in x["je"]) == x["zahl"] and len(d["eingriffe"]) == 12
wa = 100 * np.mean([gewichte(r.VARIANTEN[k], B2.etf.korb)[B2.etf.s, 0] > gewichte(r.A, B2.etf.korb)[B2.etf.s, 0] + 1e-12]) if B2.etf.korb.kern == 0 else None
assert wa is None or nah(wa, 100 * d["eingriffe"]["ETF 2013–2020"]["tage"])
print(f"OK 6: Ohne echte Erholungen fällt die Suche durch (p {nichts['probe1']:.2f}), eingebaute findet sie ({r.name(r.VARIANTEN[k])}). Ausgewählt wird ohne die Zeit ab 2013 ({time.time() - T0:.0f} s)")
print("   ", d["bedingungen"])
stand = dict(eichen=dict(stufen=e0), fehlalarm=r.fehlalarm([x0, {**x0, "wochen": 4}]), lernen=fund, pruefen=d)
lade, protokoll.lade = protokoll.lade, lambda familie, was: stand[was]
zeilen = [x for x in runde12_text.text().splitlines() if x]
protokoll.lade = lade
trenner = [set(x) == set("|-") for x in zeilen] + [False]
ohne = (r.P[k]["tiefe"], r.P[k]["drittel"], r.P[k]["bremse"]) not in [(t["erholung_a"]["tiefe"], t["erholung_a"]["drittel"], False) for t in r.IMMER]
assert sum(trenner) == 15 and sum(x.count(" · ") for x in zeilen) == 24 + 6 + ohne                          # fünfzehn Tabellen für den Bericht, jede Variante und jede Fassung ohne Ampel in genau einem Feld,
assert all(x.count("|") == y.count("|") or trenner[i + 2] for i, (x, y) in enumerate(zip(zeilen, zeilen[1:])))  # jede Zeile so breit wie ihr Kopf
assert any(x.startswith(f"| **A unverändert** | {runde12_text.mdc(e['A']['monat'], e['A']['dd'], e['A']['calmar'])} |") for x in zeilen)

# ------------------------------------------------------------------ 7 Reihenfolge der Schritte, Siegel
assert geht_nicht(SystemExit, r.schritt_lernen) and geht_nicht(SystemExit, r.schritt_pruefen) and geht_nicht(SystemExit, r.schritt_fehlalarm)
echt, r.PROTOKOLL = r.PROTOKOLL, TMP / "leer.csv"
r.PROTOKOLL.write_text("datum;wer;familie\n2027-01-01;Oliver;Kalender auf A\n", encoding="utf-8")
protokoll.speichere(r.FAMILIE, "eichen", dict(passt=True))
protokoll.speichere(r.FAMILIE, "fehlalarm", {"1 Woche": {}})
assert not r.angemeldet() and geht_nicht(SystemExit, r.schritt_lernen)                                      # ohne Zeile im Protokoll rechnet nichts
r.PROTOKOLL.write_text(f"datum;wer;familie\n2027-01-01;Oliver;{r.IM_PROTOKOLL}\n", encoding="utf-8")
protokoll.speichere(r.FAMILIE, "eichen", dict(passt=False))
assert r.angemeldet() and geht_nicht(SystemExit, r.schritt_lernen) and not (protokoll.ordner(r.FAMILIE) / "lernen.json").exists()
r.PROTOKOLL = echt
assert max(int(x.tage[-1]) for x in daten.reihen().values()) <= tag("2020-12-31") and not siegel.offen() and not siegel.pfad(r.FAMILIE).exists()
assert not [m for m in sys.modules if m == "app" or m.startswith("app.")]
print(f"OK 7: Ohne Anmeldung, passende Probe und gewählten Kandidaten läuft nichts, das Siegel ist zu ({time.time() - T0:.0f} s)")
