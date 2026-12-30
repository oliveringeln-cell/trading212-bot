"""Tests für Suche 6 „Trendfonds neben A“: Siegel-Schnitt der Fondsdaten, Fondskorb, Abschlag, Rechner (A allein wie bisher, schnell gegen langsam,
Kosten von Hand, Vorrang von A, nie über 100 %), gleicher größter Rücksetzer, Fonds ohne Können, Probenwert, Gates gegen eine einfache Nachrechnung,
kein Blick in die Zukunft, Sperre vor der Anmeldung, einmal alles von vorn bis hinten.
Künstliche Daten, kein Netzwerk, kein Broker.   Start:  python tests/test_suche6.py"""
import atexit, contextlib, io, os, pathlib, shutil, sys, tempfile, time, types
from datetime import datetime
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
T0 = time.time()
TMP = pathlib.Path(tempfile.mkdtemp())
atexit.register(shutil.rmtree, TMP, ignore_errors=True)                         # hinterlässt nichts
os.environ["SUCHE_DIR"] = str(TMP / "suche")
os.environ["FORSCHUNG_DIR"] = str(TMP / "forschung")
os.environ["KERZEN_DB"] = str(TMP / "gibt-es-nicht.db")

import numpy as np
import pandas as pd

from sim.suche import daten, pruefung, quellen, rechner, runde6 as r6, standbein as sb, trendfonds as tf
from sim.suche.bausteine import gewichte
from sim.suche.standbein import Aufteilung, Strecke
from sim.suche.vergleich import A
from sim.suche.welten import Korb, handelswelt

assert "app.trading212_client" not in sys.modules


# ------------------------------------------------------------------ künstliche Rohdaten
def kerzen(von, bis, seed, mittel=0.0004, schw=0.011, start=100.0):
    """Zufallskerzen an allen Wochentagen mit ein paar Feiertagen, ruhigen und wilden Zeiten."""
    r = np.random.default_rng(seed)
    t = pd.bdate_range(von, bis)
    t = t[r.random(len(t)) > 0.02]
    s = schw * np.exp(0.6 * np.sin(np.arange(len(t)) / 90))
    c = start * np.exp(np.cumsum(r.normal(mittel, s)))
    o = np.concatenate([[start], c[:-1]]) * np.exp(r.normal(0, s / 3))
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c), low=np.minimum(o, c), close=c, adj=c, volume=1.0), index=t)


def roh(symbol):
    """Ersatz für die Dateien auf der Platte, absichtlich bis 2023: Alles ab 2021 muss der Code selbst wegschneiden."""
    nr, ende = sum(ord(x) * 31 ** i for i, x in enumerate(symbol)) % 100000, "2023-12-29"
    if symbol in ("^IRX", "^TNX"):
        t = pd.bdate_range("1980-01-01", ende)
        return pd.DataFrame(dict(close=3 + 2 * np.sin(np.arange(len(t)) / 700)), index=t)
    if symbol == "FRED_GELDMARKT_DE":
        t = pd.date_range("1980-01-01", ende, freq="MS")
        return pd.DataFrame(dict(close=2 + np.sin(np.arange(len(t)) / 40)), index=t)
    if symbol in ("BBK_USDDEM", "BBK_EURUSD", "BBK_GOLDDEM"):
        von, bis, start = {"BBK_USDDEM": ("1980-01-01", "1998-12-30", 2.0), "BBK_EURUSD": ("1999-01-04", ende, 1.15), "BBK_GOLDDEM": ("1980-01-01", "1998-12-30", 20000.0)}[symbol]
        return kerzen(von, bis, nr, 0, 0.005, start)[["close"]]
    if symbol == "^SP500TR":
        d = roh("^GSPC")
        return d[d.index >= "1988-01-04"]
    if symbol == "^IXIC":
        d = kerzen("1980-01-01", ende, nr)
        return pd.concat([d[d.index != "1985-10-01"], kerzen("1985-10-01", "1985-10-01", 2)]).sort_index()
    if symbol == "^NDX":
        return kerzen("1985-10-01", ende, 3, 0.0007, 0.013)
    if symbol == "SXRV.DE":                                                     # derselbe Markt, an Xetra gehandelt
        d = roh("^NDX")
        return d[d.index >= "2010-10-01"]
    von = "1980-01-01" if symbol in ("^GSPC", "^GDAXI") else "2010-10-01" if ".DE" in symbol or ".PA" in symbol else "2000-08-30" if symbol == "GC=F" else "1990-01-02"
    return kerzen(von, ende, nr)


quellen.lies_forschung = roh
R = daten.reihen()
SIEGEL = daten.tag("2021-01-01")
assert all(r.tage[-1] < SIEGEL for r in R.values())
rng = np.random.default_rng(6)

# ------------------------------------------------------------------ 1 Fondsdaten: am Siegel abgeschnitten, Excel, Kurse nach dem Siegel
STARTS = {"RYMFX": "2007-03-01", "AQMIX": "2010-01-05", "AMFAX": "2010-07-30", "MFTFX": "2010-01-04", "WTMF": "2011-01-05", "EVOIX": "2011-10-31", "LCSIX": "2012-01-03", "EBSIX": "2013-03-04",
          "PQTIX": "2013-12-31", "ABYIX": "2014-07-01", "DBMF": "2019-05-08", "KMLM": "2020-12-02", "ASFYX": "2010-08-02", "AHLIX": "2014-08-19", "GMSSX": "2012-02-29", "FMF": "2013-08-02", "LFMIX": "2011-03-24"}
MONATE = pd.period_range("1985-01", "2022-12", freq="M")
FAKTOR = pd.Series(rng.normal(0.013, 0.036, len(MONATE)), index=MONATE)


def fonds(name, ab, kann=0.0):
    """Tageskurse eines erfundenen Fonds: halber Faktor des Monats, eigenes Rauschen, `kann` % Mehrertrag im Jahr obendrauf."""
    t = pd.bdate_range(ab, "2022-12-30")
    m = t.to_period("M")
    n = m.value_counts()
    r = 0.5 * (FAKTOR.reindex(m).to_numpy() - 0.013) / n.reindex(m).to_numpy() + np.random.default_rng(len(name) * 7 + ord(name[0])).normal(kann / 25200, 0.003, len(t)) + 0.02 / 252
    c = 10 * np.cumprod(1 + r)
    return pd.DataFrame(dict(close=c, adj=c, dividende=0.0), index=t)


def lege_fonds_an(kann):
    for s, ab in STARTS.items():
        tf._ablegen(s, fonds(s, ab, kann), "Test")


lege_fonds_an(3.0)
b = tf._ablegen("AQR_TSMOM", pd.DataFrame({"faktor": FAKTOR.to_numpy()}, index=MONATE.to_timestamp(how="end").normalize()), "Test")
assert b["bis"] == "2020-12-31" and b["zeilen"] == 432
for s in (*STARTS, "AQR_TSMOM"):
    assert tf.lies(s).index[-1] <= pd.Timestamp("2020-12-31"), s
lege_fonds_an(3.0)                                                              # zweites Mal: die alte Datei wird aufgehoben, nicht überschrieben
assert len(list((tf.ordner() / "alt").rglob("RYMFX.csv.gz"))) == 1
fonds("X", "2015-01-02").to_csv(tf.ordner() / "BOESE.csv.gz", index_label="datum", compression="gzip")
for name, fehler in (("BOESE", ValueError), ("FEHLT", FileNotFoundError)):
    try:
        tf.lies(name)
        raise AssertionError(f"{name} hätte scheitern müssen")
    except fehler:
        pass
zeilen = [("Kopf", None), ("Date", "TSMOM"), (datetime(2020, 11, 30), 0.01), (datetime(2020, 12, 31), -0.02), (datetime(2021, 1, 31), 9.9), (datetime(2021, 2, 28), None)]
blatt = types.SimpleNamespace(iter_rows=lambda **k: iter(zeilen))
echt, sys.modules["openpyxl"] = sys.modules.get("openpyxl"), types.SimpleNamespace(load_workbook=lambda *a, **k: types.SimpleNamespace(worksheets=[blatt]))
d = tf.aqr_lesen(b"")
sys.modules.pop("openpyxl") if echt is None else sys.modules.update(openpyxl=echt)
assert d["faktor"].tolist() == [0.01, -0.02] and d.index[-1] == pd.Timestamp("2020-12-31")
print("OK 1: Fondsdaten werden beim Speichern Ende 2020 abgeschnitten, eine Datei mit späteren Kursen wird abgelehnt")

# ------------------------------------------------------------------ 2 Fondskorb von Hand
nan = float("nan")
t = pd.DataFrame({"X": [100.0, 101.0, 102.0, nan, 104.0], "Y": [nan, 50.0, 51.0, 52.0, 53.0]}, index=pd.bdate_range("2015-01-05", periods=5))
k = tf.korb(t)
assert np.allclose(k, [0.01, (102 / 101 - 1 + 51 / 50 - 1) / 2, 52 / 51 - 1, 53 / 52 - 1], atol=1e-15)      # neuer Fonds ab dem zweiten Tag, Lücke zählt nicht
T_ = tf.tafel()
assert list(T_) == list(tf.FONDS) and "ASFYX" not in T_ and "AMFAX" in T_                                   # doppelte Anteilsklasse zählt einmal
i = T_.index.get_loc(pd.Timestamp("2017-04-21"))
assert abs(T_["RYMFX"].iloc[i] - (T_["RYMFX"].iloc[i - 1] + T_["RYMFX"].iloc[i + 1]) / 2) < 1e-12 and T_["AQMIX"].iloc[i] == tf.lies("AQMIX")["adj"].loc["2017-04-21"]
print("OK 2: Korb ist das einfache Mittel aller Fonds mit Kurs heute und am Vortag, der bekannte Ziffernfehler ist ersetzt")

# ------------------------------------------------------------------ 3 Abschlag und die drei Fassungen des Nachbaus
zins = tf.zins_monat(R["geldmarkt_us"])
f = FAKTOR.loc["1985-01":"2020-12"]
a = tf.abschlag(zins.reindex(f.index) + 0.5 * f - 0.002, f, zins)
assert abs(a["k"] - 0.5) < 1e-12 and abs(a["monat"] - 0.002) < 1e-12 and abs(a["gleichlauf"] - 1) < 1e-12 and a["monate"] == 132
nach = {art: tf.mehrertrag(R, art) for art in tf.ARTEN}
korb_m = tf.je_monat(tf.korb(T_))
for art, (m, a) in nach.items():
    assert len(m) == 432 and not m.isna().any() and str(m.index[0]) == "1985-01"
    assert np.allclose(m.loc["2010-01":], (korb_m - zins).loc["2010-01":"2020-12"], atol=1e-15), art           # ab 2010 immer der echte Korb
    g = (1 + m + zins.reindex(m.index)).loc["1985-01":"2009-12"]
    jahre = g.groupby(g.index.year).prod() - 1
    index = pd.Series(tf.BARCLAY).loc[1985:2009] / 100
    if art == "auftrag":
        assert np.allclose(m.loc[:"2009-12"], (a["k"] * tf.faktor() - a["monat"]).loc[:"2009-12"], atol=1e-15)
    if art == "streng":
        assert abs(g.prod() ** (1 / 25) - (1 + index).prod() ** (1 / 25)) < 1e-9                               # im Jahr genau so viel wie der Index echter Fonds
    if art == "index":
        assert np.allclose(jahre, index, atol=1e-9)                                                             # jedes einzelne Jahr
m2 = tf.mehrertrag(R, "streng", extra=2.4)[0] - nach["streng"][0]
assert np.allclose(m2.loc[:"2009-12"], -0.002, atol=1e-15) and (m2.loc["2010-01":] == 0).all()
print("OK 3: Abschlag wird aus der gemeinsamen Zeit richtig gemessen, „streng“ und „index“ treffen den Index echter Trendfonds")

# ------------------------------------------------------------------ 4 Zeiträume, Fonds auf dem Kalender, zwei Währungen
S = sb.strecken(R)
lern, st = S["lernen"], S["pruefen"]
assert str(daten.datum(lern.tage[0]).date())[:7] == "1985-01" and daten.datum(lern.tage[-1]).year == 2012 and daten.datum(st.tage[0]).year == 2013 and st.tage[-1] < SIEGEL
assert lern.ablesen.sum() == 28 * 12 and st.ablesen.all() and lern.monat[-1] == 335
for s in (lern, st):
    x = sb.fonds_mehr(s, R)
    w = sb.fonds_wege(s, np.stack([x, 0 * x], 1))
    assert w.shape == (s.T, 2, 2) and len(x) == (336 if s.in_monaten else s.T)
    if s.in_monaten:
        n = 100
        j = np.flatnonzero(s.monat == n)
        assert abs(np.prod(w[j, 0, 1]) - (np.prod(s.zins[j, 1]) + x[n])) < 1e-12                               # Euro-Basis: Euro-Zins plus Mehrertrag
        assert abs(np.prod(w[j, 0, 0]) - (np.prod(s.zins[j, 0]) + x[n]) * np.prod(s.fx[j])) < 1e-12            # Dollar: US-Zins plus Mehrertrag, mal Dollarkurs
    else:
        k = tf.korb(T_)
        k = k[(k.index > daten.datum(st.korb.welt.tage[np.searchsorted(st.korb.welt.tage, st.tage[0]) - 1])) & (k.index <= daten.datum(st.tage[-1]))]
        assert abs(np.sum(np.log(x + st.zins[:, 0])) - np.log1p(k).sum()) < 1e-9                               # kein Tag des Korbs geht verloren
        assert np.allclose(w[:, 0, 0], (st.zins[:, 0] + x) * st.fx, atol=1e-15) and np.allclose(w[:, 0, 1], st.zins[:, 1] + x, atol=1e-15)
    assert np.allclose(w[:, 1, 1] if not s.in_monaten else 1, st.zins[:, 1] if not s.in_monaten else 1)        # ohne Mehrertrag bleibt der Geldmarkt
print("OK 4: Fonds im Lernzeitraum je Monat, im Prüfzeitraum je Tag, Dollar ungesichert und Euro-Basis richtig umgerechnet")

# ------------------------------------------------------------------ 5 A allein ist genau der bekannte Rechner
W = {s.name: gewichte(A, s.korb) for s in S.values()}
for s in S.values():
    for einsatz in (1.0, 0.5):
        k = pruefung.konto(W[s.name], s.korb, s.von, s.bis, 0.10, 0.1, einsatz)
        x = sb.rechne(s, [Aufteilung("A", einsatz)], stand_an="alle")
        assert np.abs(x["stand"][:, 0, 0] - k["_konto"]).max() < 1e-12 and abs(x["monat"][0, 0] - k["monat"]) < 1e-12 and x["verkaeufe"][0, 0] == k["verkaeufe"]
        e = np.concatenate([[1.0], k["_konto"][s.ablesen]])
        assert abs(x["dd"][0, 0] - 100 * (e / np.maximum.accumulate(e) - 1).min()) < 1e-12 and (s.in_monaten or abs(x["dd"][0, 0] - k["dd"]) < 1e-12)
print("OK 5: Ohne zweite Anlage kommt auf den Tag genau Kandidat A heraus, voll und mit halbem Einsatz")

# ------------------------------------------------------------------ 6 Von Hand: Kosten, Vorrang von A
def mini(soll, on=None, idt=None):
    n = len(soll)
    eins = np.ones(n)
    return Strecke("mini", np.arange(n) + 16000, eins if on is None else np.array(on), eins if idt is None else np.array(idt), np.array(soll, float), np.ones(n, bool), np.ones((n, 2)), eins,
                   np.zeros(n, int), False, {}, None, "", "")


c1, c2 = 0.0005, 0.0015
voll = Aufteilung("A voll, ganzes freies Geld", 1.0, quote=1.0)
x = sb.rechne(mini([0, 1, 0]), [voll], np.ones((3, 1, 1)), stand_an="alle")["stand"][:, 0, 0]
z0 = 1 / (1 + c2)
h1 = z0 * (1 - c2) / (1 + c1)
assert np.allclose(x, [z0, h1, h1 * (1 - c1) / (1 + c2)], atol=1e-14)                                          # erst Fonds, dann ganz in A, dann zurück
x = sb.rechne(mini([1, 1]), [Aufteilung("50+25", 0.5, fest=0.25)], np.ones((2, 1, 1)), stand_an="alle")
assert np.allclose(x["stand"][:, 0, 0], 1 - 0.5 * c1 - 0.25 * c2, atol=1e-14)                                  # jede Anlage mit ihren eigenen Kosten
# Schwelle: 4 Punkte Abstand bleiben liegen, 6 Punkte werden gehandelt
zwei = np.ones((3, 1, 1))
zwei[1:, 0, 0] = [1.2, 1.1]                                                                                    # Anteil 25 % -> 28,6 % -> 30,5 %
x = sb.rechne(mini([0, 0, 0]), [Aufteilung("nur Fonds", 0.5, fest=0.25)], zwei, kosten=(0, 0), stand_an="alle")
assert np.allclose(x["stand"][:, 0, 0], [1, 1.05, 1.08], atol=1e-14) and x["verkaeufe"][0, 0] == 1
# A steigt von 50 auf 100 %, der Fonds macht genau so viel Platz wie nötig
e = sb.einfach(mini([0.5, 1.0]), voll, np.ones(2), kosten=(0.1, 0.3))
assert e["stellung"][0][1] > 0.49 and e["stellung"][1][1] == 0 and abs(e["stellung"][1][2]) < 1e-12
print("OK 6: Kosten je Anlage, Handelsschwelle und Vorrang von A stimmen von Hand")

# ------------------------------------------------------------------ 7 Schnell gegen langsam, nie über 100 %, nie Kredit
def verkaufstage(auftraege):
    """Verkäufe, je Tag und Anlage höchstens einer: Gibt der Fonds Geld für A ab, ist das mit dem eigenen Angleichen ein Auftrag."""
    return len({(tag, anlage) for tag, anlage, betrag in auftraege if betrag < -rechner.REST})


schlimm, gerechnet = 0.0, 0
AUF = [*sb.AUFTEILUNGEN, Aufteilung("A 60 % + 40 %", 0.6, fest=0.4), Aufteilung("A voll, viertel freies Geld", 1.0, quote=0.25)]
for s in (st.teil("2013-01-01", "2015-12-31"), lern.teil("1999-01-01", "2002-12-31")):
    N = 4
    on2, idt2 = np.exp(rng.normal(0, 0.004, (s.T, N, 2))), np.exp(rng.normal(0.0002, 0.012, (s.T, N, 2)))
    spalte = np.arange(len(AUF)) % 2
    lam = rng.uniform(0.3, 1.0, (N, len(AUF))) * [x.lam_max for x in AUF]
    for zweiter in (idt2, None):
        q = sb.rechne(s, AUF, on2, zweiter, spalte, lam, stand_an="alle")
        for n in range(N):
            for v, a in enumerate(AUF):
                e = sb.einfach(s, a, on2[:, n, spalte[v]], None if zweiter is None else zweiter[:, n, spalte[v]], lam[n, v])
                schlimm = max(schlimm, np.abs(e["konto"] - q["stand"][:, n, v]).max())
                assert q["verkaeufe"][n, v] == verkaufstage(e["auftraege"]), (n, a.name)
                for nr, feld in ((1, "umsatz_a"), (2, "umsatz_zwei")):
                    assert abs(sum(abs(d) for _, w, d in e["auftraege"] if w == nr) / s.jahre / 2 - q[feld][n, v]) < 1e-9
                p = np.array(e["stellung"])
                assert (p > -1e-12).all(), "Kredit oder Leerverkauf"
                gerechnet += 1
assert schlimm < 1e-12 and gerechnet == 112
print(f"OK 7: schnelle und langsame Rechnung gleich ({gerechnet} Konten, größte Abweichung {schlimm:.0e}), nie Kredit, nie Leerverkauf")

# ------------------------------------------------------------------ 8 Gleicher größter Rücksetzer
mass = {k: sb.massstab(s) for k, s in S.items()}
for k, s in S.items():
    x = sb.fonds_mehr(s, R)
    w = sb.fonds_wege(s, sb.wuerfeln(x, 3 if s.in_monaten else 60, 3, rng) + 0.03 / (12 if s.in_monaten else 252))
    g = sb.gleicher_ruecksetzer(s, r6.AUF, w, None, r6.SPALTE, mass[k]["dd"])
    oben = np.array([a.lam_max for a in r6.AUF])
    assert g["fertig"].all() and (g["dd"] >= mass[k]["dd"] - 0.0201).all() and (g["lam"] <= oben * (1 + 1e-9)).all()
    direkt = sb.rechne(s, r6.AUF, w, None, r6.SPALTE, g["lam"])
    assert np.allclose(direkt["monat"], g["monat"], atol=1e-12) and np.allclose(direkt["dd"], g["dd"], atol=1e-12)
    for v in (0, 4, 6):                                                                                        # feines Raster von -20 bis +20 %: keine andere Größe passt und bringt mehr
        gitter = np.minimum(np.linspace(0.8, 1.2, 401) * g["lam"][0, v], oben[v])[:, None]
        y = sb.rechne(s, [r6.AUF[v]], np.repeat(w[:, [0]], 401, axis=1), None, [r6.SPALTE[v]], gitter)
        beste = y["monat"][:, 0][y["dd"][:, 0] >= mass[k]["dd"] - 0.02]
        assert abs(beste.max() - g["monat"][0, v]) < 0.005, (k, v, beste.max(), g["monat"][0, v])
x = sb.gleicher_ruecksetzer(st, [sb.NUR_A], ziel=mass["pruefen"]["dd"])
assert abs(x["monat"][0, 0] - mass["pruefen"]["monat"]) < 0.01 and abs(x["lam"][0, 0] - 1) < 0.02                # A gegen sich selbst: kein Vorsprung
x = sb.gleicher_ruecksetzer(st, [sb.NUR_A], ziel=-99.0)
assert x["lam"][0, 0] == 2.0 and abs(x["monat"][0, 0] - sb.rechne(st, [Aufteilung("A voll", 1.0)])["monat"][0, 0]) < 1e-12
print("OK 8: Das Depot wird genau so groß gestellt, dass der größte Rücksetzer dem von A gleicht, höchstens 100 % des Geldes")

# ------------------------------------------------------------------ 9 Fonds ohne Können, Probenwert, Zufallsanteil
x = np.arange(100.0) ** 1.5
w = sb.wuerfeln(x, 10, 3000, np.random.default_rng(1))
assert w.shape == (100, 3000) and np.isin(np.round(w, 9), np.round(x - x.mean(), 9)).all() and abs(w.mean()) < 0.02 * x.std()
spruenge = np.searchsorted(x - x.mean(), w - 1e-9)
assert (np.diff(spruenge, axis=0)[:9] % 100 == 1).all() and (np.diff(spruenge, axis=0)[9] % 100 != 1).mean() > 0.9   # Stücke bleiben ganz, dazwischen wird gesprungen
L, P = np.array([[0.1, 0.3, -0.1], [-0.1, -0.2, 0.5], [0.2, 0.0, 0.1]]), np.array([[0.2, -0.01, 0.9], [0.1, 0.4, -0.2], [0.1, 0.9, 0.3]])
w, v = r6.probenwert(L, P)
assert np.allclose(w[[0, 2]], [0.15, 0.2]) and w[1] == -np.inf and v[[0, 2]].tolist() == [0, 2]                # zählt nur, was in beiden Zeiträumen vor A liegt
assert r6.anteil(np.array([0.1, 0.2, 0.3]), 0.2) == 0.75 and r6.anteil(np.full(99, -np.inf), 0.1) == 0.01 and r6.anteil(np.full(99, -np.inf), -np.inf) == 1.0
print("OK 9: Fonds ohne Können haben im Mittel null Mehrertrag und behalten ihre Stücke, Probenwert und Zufallsanteil von Hand geprüft")

# ------------------------------------------------------------------ 10 Gates gegen eine einfache Nachrechnung
wege = sb.fonds_wege(st, sb.fonds_mehr(st, R))
G = r6.gates(st, r6.AUF, r6.SPALTE, wege)
jahr = daten.kalender(st.tage).year.to_numpy()


def kennzahlen(konto):
    e = np.concatenate([[1.0], konto])
    dd = (e / np.maximum.accumulate(e) - 1).min()
    return (e[-1] ** (1 / st.jahre) - 1) / -dd, 100 * dd


def einfache_mischung(on2):
    """Halb Nasdaq, halb Fonds: an jedem ersten Handelstag des Jahres verkaufen und kaufen, was fehlt."""
    a = b = 0.0
    bar, konto = 1.0, []
    for i in range(st.T):
        a, b = a * st.on[i], b * on2[i]
        if i == 0 or jahr[i] != jahr[i - 1]:
            alles = a + b + bar
            alles -= abs(alles / 2 - a) * c1 + abs(alles / 2 - b) * c2
            a, b, bar = alles / 2, alles / 2, 0.0
        a *= st.idt[i]
        konto.append(a + b + bar)
    return np.array(konto)


halten = np.cumprod(st.on * st.idt) / st.on[0] / (1 + c1)
for v in (0, 4, 6):
    auf, on2 = r6.AUF[v], wege[:, 0, r6.SPALTE[v]]
    e = sb.einfach(st, auf, on2)
    c, dd = kennzahlen(e["konto"])
    c_doppelt = kennzahlen(sb.einfach(st, auf, on2, kosten=(0.2, 0.6))["konto"])[0]
    enden = np.concatenate([[1.0], [e["konto"][jahr == j][-1] for j in dict.fromkeys(jahr)]])
    plus = np.mean(np.diff(enden) > 0)
    cn = [kennzahlen(sb.einfach(st, a, on2, schwelle2=s)["konto"])[0] for a, s in r6.nachbarn(auf)]
    hal, mi = kennzahlen(halten)[0], kennzahlen(einfache_mischung(on2))[0]
    y = {k: float(G["wert"][k][0, v]) for k in ("calmar", "dd", "calmar2", "jahre_plus", "nachbar_min", "calmar_mischung")}
    assert np.allclose([y["calmar"], y["calmar2"], y["jahre_plus"], y["nachbar_min"], y["calmar_mischung"], G["wert"]["calmar_halten"]], [c, c_doppelt, plus, min(cn), mi, hal], rtol=1e-3), (v, y, c, hal, mi)
    assert abs(y["dd"] - dd) < 1e-9 and G["wert"]["verkaeufe"][0, v] == verkaufstage(e["auftraege"])
    soll = dict(calmar=c > hal, dd=dd >= -20, jahre=plus >= 0.6, nachbarn=c > 0 and min(cn) >= 0.7 * c, kosten2=c_doppelt > hal, trades=G["wert"]["verkaeufe"][0, v] >= 30)
    assert all(bool(G[k][0, v]) == bool(x) for k, x in soll.items()) and bool(G["alle"][0, v]) == all(soll.values()), (v, soll)
    assert bool(G["mischung"][0, v]) == (c > mi)
assert [len(r6.nachbarn(a)) for a in sb.AUFTEILUNGEN] == [4, 4, 4, 4, 3]
for a in sb.AUFTEILUNGEN:
    for n, _ in r6.nachbarn(a):
        assert n.einsatz + n.fest <= 1 + 1e-12 and 0 <= n.quote <= 1
print("OK 10: alle sechs Gates gleich einer einfachen Nachrechnung, kein Nachbar braucht Kredit")

# ------------------------------------------------------------------ 11 Kein Blick in die Zukunft
schnitt = daten.tag("2016-06-30")
R2 = {k: r.bis(schnitt) for k, r in R.items()}
kurz = sb.strecke(R2, "kurz", Korb(handelswelt(R2)), "2013-01-01", "2016-06-30", False)
lang = st.teil("2013-01-01", "2016-06-30")
for feld in ("tage", "on", "idt", "soll", "zins", "fx"):
    assert np.array_equal(getattr(kurz, feld), getattr(lang, feld)), feld
n = kurz.T
assert np.allclose(sb.fonds_mehr(kurz, R2), sb.fonds_mehr(st, R)[:n], atol=1e-15)
ganz, halb = (sb.rechne(s, r6.AUF, wege[:s.T], None, r6.SPALTE, stand_an="alle")["stand"] for s in (st, kurz))
assert np.array_equal(ganz[:n], halb)
print("OK 11: Mit Daten nur bis Juni 2016 fällt bis dahin jede Entscheidung genau gleich aus")

# ------------------------------------------------------------------ 12 Sperre vor der Anmeldung
csv_ = TMP / "protokoll.csv"
csv_.write_text("datum;familie\n2026-12-30;Etwas anderes\n", encoding="utf-8")
assert not r6.angemeldet(csv_)
csv_.write_text(f"datum;familie\n2026-12-30;{r6.IM_PROTOKOLL}\n", encoding="utf-8")
assert r6.angemeldet(csv_)
gerufen, alt = [], (r6.angemeldet, r6.hauptrechnung)
r6.angemeldet, r6.hauptrechnung = lambda: False, lambda *_: gerufen.append(1)
for schritt in ("rechnen", "probe", "text"):
    try:
        with contextlib.redirect_stdout(io.TextIOWrapper(io.BytesIO(), encoding="utf-8")):
            r6.main([schritt])
        raise AssertionError("ohne Anmeldung gerechnet")
    except SystemExit as e:
        assert "anmelden" in str(e)
r6.angemeldet, r6.hauptrechnung = alt
assert not gerufen
print("OK 12: Ohne Zeile im Suchprotokoll rechnet das Werkzeug keine Taktik")

# ------------------------------------------------------------------ 13 Einmal alles, mit einem sehr guten und einem schlechten Fonds
from sim.suche import protokoll, runde6_text

sb.LERNEN, sb.PRUEFEN = ("2007-01-01", "2012-12-31"), ("2016-01-01", "2020-12-31")                             # kürzer als in echt, sonst dauert der Test zu lange
r6.JAHRZEHNTE, r6.KRISEN = r6.JAHRZEHNTE[2:4], r6.KRISEN[1:]
S, p = sb.strecken(R), {}
st = S["pruefen"]
for name, kann, kosten in (("schlecht", -2.0, (1,)), ("gut", 14.0, (1, 2))):
    lege_fonds_an(kann)
    H = r6.schlicht(r6.hauptrechnung(R, kosten))
    Z = r6.schlicht(r6.zufallsprobe(R, H, 40))
    p[name] = [x["p"]["Trendfonds"] for x in Z["arten"].values()]
    v, wert = r6.waehle(H)
    for k, s in S.items():                                                                                     # die gespeicherten Zahlen sind die des Rechners
        w = sb.fonds_wege(s, sb.fonds_mehr(s, R))
        assert np.allclose(H[k]["1"]["fonds"]["vorsprung"], sb.vorsprung(s, r6.AUF, w, None, r6.SPALTE)[0], atol=1e-12)
        assert np.allclose(H[k]["1"]["fonds"]["monat"], sb.rechne(s, r6.AUF, w, None, r6.SPALTE)["monat"][0], atol=1e-12)
    assert (wert > 0) == (name == "gut")
assert max(p["gut"]) < 0.05 and min(p["schlecht"]) == 1.0, p
E = r6.schlicht(r6.einzelheiten(R, H, monate=("2017-11", "2018-01")))
F = r6.schlicht(r6.falsche_zeit(R, H, 20))
with contextlib.redirect_stdout(io.StringIO()):
    C = r6.schlicht(r6.eichen(R, 40, 20, stufen=(0, 14)))
assert C["stufen"]["14"]["neu"] > 0.9 > 0.3 > C["stufen"]["0"]["neu"]
q = r6.alle_bedingungen(H, C)
assert all(q[k] <= x["alles"] for k, x in C["stufen"].items()) and q["14"] >= q["0"]
assert E["startmonate"]["zahl"] == 3 and E["gates"][v]["alle"] == bool(r6.gates(st, r6.AUF, r6.SPALTE, sb.fonds_wege(st, sb.fonds_mehr(st, R)))["alle"][0, v])
u = r6.urteil(H, E, Z)
assert u["siegel_auf"] == all(u["bedingungen"].values()) and len(u["bedingungen"]) == 5
for name, d in (("haupt", H), ("einzelheiten", E), ("zufall", Z), ("falsche_zeit", F), ("eichung", C)):
    protokoll.speichere(r6.FAMILIE, name, d)
t = runde6_text.text()
assert all(n in t for n in r6.NAMEN) and "nan" not in t and t.count("\n|---") >= 12
print(f"OK 13: ganzer Ablauf, ein sehr guter erfundener Fonds besteht die Probe (p {max(p['gut']):.2f}), ein schlechter nicht (p {min(p['schlecht']):.2f})")

print(f"\nALLE 13 TESTS ZU SUCHE 6 BESTANDEN ({time.time() - T0:.0f} s)")
