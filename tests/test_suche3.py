"""Tests für die dritte Runde der Taktik-Suche: Frühwarner aus anderen Quellen als dem Kurs (Marktbreite, Kreditklima, Angst-Kurve).
Mitglieder zum Stichtag, Kennzahlen gegen einfache Nachrechnung, wann ist ein Wert bekannt, veränderte Zukunft ändert keine frühere
Entscheidung, Zufallsproben ziehen Kurse und Warner gemeinsam, Verschiebe-Probe, Siegel.
Künstliche Daten, kein Netzwerk, kein Broker.
Start:  python tests/test_suche3.py                 schnelle Fassung, gut eine Minute: jede Art von Prüfung, aber mit weniger Stichtagen und Ziehungen
        python tests/test_suche3.py --gruendlich    volle Fassung, 13 Minuten: alles, dazu Ablauf und Bericht für alle drei Familien. Nötig nach Änderungen in sim/suche
Gemessen am 2026-12-30 auf Olivers PC. Muss mit numpy 1.26 und mit numpy 2 grün sein, Mac und PC haben verschiedene Versionen (fallen.md)."""
import contextlib, io, os, pathlib, sys, tempfile, time, types
GRUENDLICH = sys.argv[1:] == ["--gruendlich"]
assert GRUENDLICH or not sys.argv[1:], "Erlaubt ist nur --gruendlich"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
T0 = time.time()
TMP = pathlib.Path(tempfile.mkdtemp())
os.environ["SUCHE_DIR"] = str(TMP / "suche")
os.environ["FORSCHUNG_DIR"] = str(TMP / "forschung")
os.environ["KERZEN_DB"] = str(TMP / "gibt-es-nicht.db")

import numpy as np
import pandas as pd

from sim.suche import bausteine as bs, breite, daten, mutation as mu, protokoll, pruefung, quellen, rechner, runde3, siegel, suche, warner, welten, zufall, zukunft
from sim.suche.daten import Reihe, datum, kalender, tag
from sim.suche.welten import Korb

assert "app.trading212_client" not in sys.modules
F, H, V = (suche.lade_familie(n) for n in ("marktbreite", "kreditklima", "angstkurve"))
ALLE = {f.name: [t for r in f.raeume for t in mu.raster(r)] for f in (F, H, V)}
A = {**bs.KANDIDAT_A, "schwelle": {"punkte": 10}}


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


def pendel(n, seed, mitte, stoss, zurueck=0.01):
    """Schwankt um einen Mittelwert, wie Zinsabstände und Angst-Werte es tun."""
    e, x = np.random.default_rng(seed).normal(0, stoss, n), np.empty(n)
    x[0] = mitte
    for i in range(1, n):
        x[i] = x[i - 1] + zurueck * (mitte - x[i - 1]) + e[i]
    return x


def roh(symbol):
    nr, ende = sum(ord(x) * 31 ** i for i, x in enumerate(symbol)) % 100000, "2023-12-29"
    if symbol in ("^VIX", "^VIX3M"):
        t = roh("^GSPC").index
        t = t[t >= "1990-01-02"]
        v = np.exp(pendel(len(t), 5, 2.9, 0.07, 0.03))
        d = pd.DataFrame(dict(close=v if symbol == "^VIX" else 18 ** 0.4 * v ** 0.6 * np.exp(np.random.default_rng(6).normal(0, 0.02, len(t)))), index=t)
        return d if symbol == "^VIX" else d[d.index >= warner.VIX3M_AB]
    if symbol in ("FRED_BAA10Y", "FRED_T10Y3M"):
        t = pd.bdate_range("1986-01-02" if symbol == "FRED_BAA10Y" else "1982-01-04", ende)
        t = t[np.random.default_rng(nr).random(len(t)) > 0.04]
        return pd.DataFrame(dict(close=np.exp(pendel(len(t), 7, 0.8, 0.02, 0.004)) if symbol == "FRED_BAA10Y" else pendel(len(t), 8, 1.2, 0.12, 0.006)), index=t)
    if symbol in ("^IRX", "^TNX"):
        t = pd.bdate_range("1980-01-01", ende)
        return pd.DataFrame(dict(close=4 + 2 * np.sin(np.arange(len(t)) / 700)), index=t)
    if symbol == "FRED_GELDMARKT_DE":
        t = pd.date_range("1980-01-01", ende, freq="MS")
        return pd.DataFrame(dict(close=3 + np.sin(np.arange(len(t)) / 40)), index=t)
    if symbol in ("BBK_USDDEM", "BBK_EURUSD", "BBK_GOLDDEM"):
        von, bis, start = {"BBK_USDDEM": ("1980-01-01", "1998-12-30", 2.0), "BBK_EURUSD": ("1999-01-04", ende, 1.15), "BBK_GOLDDEM": ("1980-01-01", "1998-12-30", 20000.0)}[symbol]
        return kerzen(von, bis, nr, 0, 0.005, start)[["close"]]
    if symbol == "^SP500TR":
        d = roh("^GSPC")
        d["close"] *= np.exp(0.02 / 252 * np.arange(len(d)))
        return d[d.index >= "1988-01-04"]
    if symbol == "^IXIC":
        d = kerzen("1980-01-01", ende, nr)
        return pd.concat([d[d.index != "1985-10-01"], kerzen("1985-10-01", "1985-10-01", 2)]).sort_index()
    if symbol == "^NDX":
        return kerzen("1985-10-01", ende, 3, 0.0006, 0.015)
    von = "1980-01-01" if symbol in ("^GSPC", "^GDAXI") else "2010-10-01" if ".DE" in symbol or ".PA" in symbol else "2000-08-30" if symbol == "GC=F" else "1990-01-02"
    return kerzen(von, ende, nr)


quellen.lies_forschung = roh
R = daten.reihen()
SP = R["sp500"]
TAGE = SP.tage[SP.tage >= tag(breite.MATRIX_AB)]

# ------------------------------------------------------------------ 1 Mitglieder zum Stichtag
SPALTEN = ["datum", "plus", "plus_name", "minus", "minus_name", "grund", "belege"]
def liste(*z):
    a = pd.DataFrame([(d, p, p, m, m, "", "") for d, p, m in z], columns=SPALTEN)
    return a.assign(datum=pd.to_datetime(a["datum"]))


a = liste(("2015-02-02", "AAA", "BRK.X"), ("2005-03-01", "AAA", "OLD"), ("2010-06-15", "FB", "AAA"), ("2014-05-01", "UA", None), ("2016-01-19", None, "ACE"),
          ("2016-04-08", "UA.C", None), ("2006-05-01", "ITT |", None), ("2022-05-05", "NEU", "ITT"))
h = pd.DataFrame(dict(symbol=["META", "AAA", "CCC", "NEU", "UAA"], name="x", seit=pd.to_datetime(["2010-06-15", "2015-02-02", None, "2022-05-05", "2014-05-01"])))
z = breite.mitgliedszeiten(a, h)
sym = sorted(set(z["symbol"]))
assert {"META", "BRK-X", "UAA", "CB alt", "ITT"} <= set(sym) and not {"FB", "ACE", "BRK.X", "ITT |"} & set(sym)     # heutige Namen, Punkt wird Strich
M = breite.maske(z, TAGE, sym)
k = kalender(TAGE)
soll = {"AAA": lambda d: "2005-03-01" <= d < "2010-06-15" or d >= "2015-02-02", "OLD": lambda d: d < "2005-03-01", "META": lambda d: d >= "2010-06-15", "BRK-X": lambda d: d < "2015-02-02",
        "CCC": lambda d: True, "NEU": lambda d: False, "ITT": lambda d: d >= "2006-05-01", "UAA": lambda d: d >= "2014-05-01", "CB alt": lambda d: d < "2016-01-19"}
for s, f in soll.items():
    assert np.array_equal(M[:, sym.index(s)], [f(str(d.date())) for d in k]), s
assert k[-1].year == 2020 and not {"SUN", "GENZ", "KG"} - set(breite.FREMD)
print("OK 1: Mitglied ist man ab dem Aufnahmetag bis zum Tag vor dem Abgang, umbenannte Firmen laufen unter dem heutigen Kürzel weiter")

# ------------------------------------------------------------------ 2 Marktbreite gegen eine langsame Nachrechnung, Lücken, Ausschüttungen
N = 150
rng = np.random.default_rng(1)
markt = np.concatenate([[0.0], np.diff(np.log(SP.close[-len(TAGE):]))])


def kursliste(seed=2):
    r, out = np.random.default_rng(seed), {}
    for j in range(N):
        c = 50 * np.exp(np.cumsum(markt * r.uniform(0.6, 1.4) + r.normal(0, 0.018, len(TAGE))))
        d = pd.DataFrame(dict(close=c, dividende=np.where(np.arange(len(TAGE)) % 63 == j % 63, 0.004 * c, 0.0)), index=kalender(TAGE))
        out[f"T{j:03d}"] = d.iloc[(j % 7) * 150:]                                               # manche kommen später an die Börse
    return out


KURSE = kursliste()
KURSE["T001"].iloc[700:703, 0] = np.nan                                                        # drei Tage ohne Kurs: überbrückt
KURSE["T002"] = KURSE["T002"].drop(KURSE["T002"].index[700:709])                               # neun Tage: Titel zählt danach 200 Tage nicht
wechsel = liste(*[(str(k[i].date()), f"T{j:03d}", f"T{j + 1:03d}") for i, j in ((900, 10), (1800, 20), (2700, 30), (3600, 40))])
HEUTE = pd.DataFrame(dict(symbol=[f"T{j:03d}" for j in range(N) if j not in (11, 21, 31, 41)], name="x", seit=pd.NaT))
HEUTE.loc[HEUTE["symbol"].isin(["T010", "T020", "T030", "T040"]), "seit"] = [pd.Timestamp(x) for x in wechsel["datum"]]
ZEITEN = breite.mitgliedszeiten(wechsel, HEUTE)
T = breite.tafel(TAGE, KURSE, ZEITEN)
K = breite.kennzahlen(T.bewegung, T.da, T.mitglied)


def von_hand(i):
    """Die drei Kennzahlen am Tag i, Titel für Titel aus den Kurslisten."""
    def je_tag(i):
        zahl, ueber200, hoch, tief, zahl50, ueber50, zahl252 = 0, 0, 0, 0, 0, 0, 0
        for j, s in enumerate(T.symbole):
            if not T.mitglied[i, j]:
                continue
            c = KURSE[s]["close"].reindex(k[:i + 1]).ffill(limit=5)
            d = KURSE[s]["dividende"].reindex(k[:i + 1]).fillna(0.0)
            c = c.iloc[-300:]
            tr = c * np.cumprod((c + d.iloc[-300:]) / c)                                        # wieder angelegte Ausschüttungen
            for n in (50, 200, 252):
                if tr.iloc[-n:].notna().all() and len(tr) >= n:
                    x = tr.iloc[-n:]
                    if n == 50:
                        zahl50, ueber50 = zahl50 + 1, ueber50 + (x.iloc[-1] > x.mean())
                    elif n == 200:
                        zahl, ueber200 = zahl + 1, ueber200 + (x.iloc[-1] > x.mean())
                    else:
                        zahl252, hoch, tief = zahl252 + 1, hoch + (x.iloc[-1] >= x.max()), tief + (x.iloc[-1] <= x.min())
        return 100 * ueber200 / max(zahl, 1), 100 * ueber50 / max(zahl50, 1), 100 * (hoch - tief) / max(zahl252, 1), zahl
    z = [je_tag(q) for q in range(i - 9, i + 1)]
    return z[-1][0], np.mean([y[1] for y in z]), np.mean([y[2] for y in z]), z[-1][3]


for i in (1300, 1702, 1753, 2704, 5000) if GRUENDLICH else (1300, 2704):     # Tag 2704: Vier Tage davor wechselt ein Mitglied
    x = von_hand(i)
    assert abs(K["breite200"][i] - x[0]) < 1e-9 and abs(K["breite50"][i] - x[1]) < 1e-9 and abs(K["hochtief10"][i] - x[2]) < 1e-9, (i, x, [K[n][i] for n in K])
j1, j2 = (T.symbole.index(s) for s in ("T001", "T002"))
v1, v2 = 150 + 700, 300 + 700
assert T.da[v1:v1 + 4, j1].all() and T.bewegung[v1, j1] == 0 and not T.da[v2 + 5:v2 + 10, j2].any() and T.da[v2 + 10, j2]
assert np.isnan(breite.kennzahlen(T.bewegung[:, :90], T.da[:, :90], T.mitglied[:, :90])["breite200"]).all()              # unter 100 Titeln keine Aussage
x = np.random.default_rng(4).normal(size=(700, 3))
assert np.array_equal(breite._groesster(x, 252)[251:], np.lib.stride_tricks.sliding_window_view(x, 252, axis=0).max(-1))
breite._CACHE["titel"], breite.mitgliederliste = T, lambda db=None: (wechsel, HEUTE)
ab = breite.abdeckung(T, ZEITEN)
assert ab.loc[2005, "liste"] == N - 4 and abs(ab.loc[2015, "anteil"] - 100 * (N - 4) / 500) < 0.01
C, D = (pd.DataFrame({s: KURSE[s][x] for s in T.symbole}).reindex(k) for x in ("close", "dividende"))
C, drin, geht = C.ffill(limit=5), pd.DataFrame(True, index=k, columns=T.symbole), [f"T{j:03d}" for j in (11, 21, 31, 41)]
for i, s, raus in zip((900, 1800, 2700, 3600), ("T010", "T020", "T030", "T040"), geht):
    drin.loc[drin.index[:i], s], drin.loc[drin.index[i:], raus] = False, False
tr = C * ((C + D.fillna(0.0)) / C).cumprod()
mitte = tr.rolling(200).mean()
zaehlt = mitte.notna() & drin
ueber, zahl = (tr > mitte) & zaehlt, zaehlt.sum(axis=1)
quote = lambda x: ueber[x].sum(axis=1) / zaehlt[x].sum(axis=1)
d = 100 * (quote([s for s in T.symbole if s not in geht]) - quote(geht))                         # wer bis heute dabei ist, gegen die später Ausgeschiedenen
y = pd.DataFrame(dict(mit_kursen=zahl, anteil=zahl / 5, unterschied=d, fehler=(1 - zahl / 500) * d.abs()))[zahl >= 100].groupby(lambda q: q.year).mean()
assert list(ab.index) == list(y.index) and np.allclose(ab[list(y)], y, rtol=1e-9, equal_nan=True) and y["fehler"].max() > 5, (ab, y)
print("OK 2: Marktbreite und geschätzter Fehler durch fehlende Firmen gleich der Nachrechnung, kurze Lücken überbrückt, lange nicht, Ausschüttungen zählen mit")

# ------------------------------------------------------------------ 3 Kreditklima und Angst-Kurve gegen pandas, und wann ein Wert bekannt ist
mk, gk = warner.maerkte("kreditklima", R), warner.maerkte("angstkurve", R)
b, c = roh("FRED_BAA10Y")["close"][:"2020-12-31"], roh("FRED_T10Y3M")["close"][:"2020-12-31"]
v, v3 = roh("^VIX")["close"][:"2020-12-31"], roh("^VIX3M")["close"][:"2020-12-31"]
g = pd.Series(SP.close, index=kalender(SP.tage))
schw = np.log(g / g.shift(1)).rolling(20).std() * np.sqrt(252) * 100
ang = (100 * v / v3.reindex(v.index)).where(v.index >= "2006-07-17", 65 + 0.29 * 100 * v / v.rolling(63).mean())
HAND = {**{f"aufschlag{n}": 100 * (b / b.rolling(n).mean() - 1) for n in (50, 100, 200)}, "anstieg": 100 * (b / b.rolling(252).min() - 1),
        **{f"kurve{m}": c.rolling(21 * m).min().reindex(b.index, method="ffill") for m in (6, 12, 24)},
        "angst1": ang, "angst5": ang.rolling(5).mean(), "vix126": 100 * v / v.rolling(126).mean(), "vixreal": 100 * v / schw.reindex(v.index)}
for koerbe, namen, kal, spaet in ((mk, warner.GRUPPEN["kreditklima"].namen, b.index, 1), (gk, warner.GRUPPEN["angstkurve"].namen, v.index, 0)):
    for korb in koerbe[:3] + koerbe[-1:]:
        w, heute = korb.welt, kalender(korb.welt.tage)
        for i in range(w.start, w.T, 577):
            j = int((kal < heute[i]).sum()) - 1 - spaet                     # letzter Wert, der am Vorabend bekannt war. FRED: noch einen Wert früher
            for n in namen:
                werte, karte = w.warner[n]
                assert abs(werte[karte[i]] - HAND[n].iloc[j]) < 1e-9 * max(1, abs(HAND[n].iloc[j])), (n, heute[i], werte[karte[i]], HAND[n].iloc[j])
assert all(korb.welt.tage[korb.welt.start] >= tag("1987-02-02") and korb.welt.start >= 300 for korb in mk)
print("OK 3: Kreditklima und Angst-Kurve gleich der pandas-Rechnung. FRED-Werte zählen erst am zweiten Handelstag danach, VIX am nächsten")

# ------------------------------------------------------------------ 4 Bausteine: allein und als Bremse auf A
assert [len(x) for x in ALLE.values()] == [33, 39, 36] and all(len({bs.schluessel(t) for t in x}) == len(x) for x in ALLE.values())
for f in (F, H, V):
    korb = f.handel(R)
    w, wa = korb.welt, bs.gewichte(A, korb)
    for t in ALLE[f.name]:
        W, teil = bs.gewichte(t, korb), t.get("warner") or t["warner_bremse"]
        werte, karte = w.warner[teil["art"] + str(teil.get("laenge", ""))]
        x = np.array([werte[i] if i >= 0 else np.nan for i in karte])
        warnt = np.array([(y > teil["grenze"]) if bs.WARNT_WENN[teil["art"]] == "über" else (y < teil["grenze"]) for y in x])
        soll = np.where(warnt, 0.0, 1.0)[:, None] if "warner" in t else wa * np.where(warnt, teil["rest"] / 100, 1.0)[:, None]
        assert np.allclose(W, soll, atol=1e-15) and np.isfinite(x[w.start:]).all(), t
        assert f.nachbarn(t) and bs.zahlen(t) == (3 if "warner" in t else 9), t
    w.warner = {n: (np.full(len(y), np.nan), q) for n, (y, q) in w.warner.items()}
    w.cache.clear()
    for t in ALLE[f.name][::5]:                                            # Warner unbekannt: allein nicht investiert, auf A keine Bremse
        assert np.array_equal(bs.gewichte(t, korb), np.zeros_like(wa) if "warner" in t else wa)
t = ALLE["kreditklima"][3]
assert {n["warner"]["laenge"] for n in H.nachbarn({"warner": {"art": "aufschlag", "laenge": 100, "grenze": 0}, "schwelle": {"punkte": 10}})} == {50, 100, 200}
print("OK 4: 33, 39 und 36 Varianten. Bei Warnung raus oder A gekürzt, sonst ganz investiert oder genau A. Unbekannt heißt: allein raus, auf A keine Bremse")


# ------------------------------------------------------------------ 5 Veränderte Zukunft ändert keine frühere Entscheidung
def andere_zukunft(stichtag, seed=9):
    """Alle Rohdaten ab dem Stichtag durcheinander: Kurse, Aktien, Mitgliederliste, VIX, FRED. Bei FRED schon ab dem letzten Wert davor, denn der
    erscheint erst am Stichtag. Gibt (Reihen, Tafel der Aktien) zurück."""
    r = np.random.default_rng(seed)

    def anders(symbol):
        d = roh(symbol).copy()
        ab = d.index.searchsorted(pd.Timestamp(stichtag))
        if symbol in ("FRED_BAA10Y", "FRED_T10Y3M"):
            ab -= 1
        d.iloc[ab:] = d.iloc[ab:].to_numpy() * np.exp(r.normal(0, 0.3, (len(d) - ab, 1)))
        return d

    kurse = {}
    for s, d in KURSE.items():
        d = d.copy()
        ab = d.index.searchsorted(pd.Timestamp(stichtag))
        d.iloc[ab:, 0] *= np.exp(r.normal(0, 0.3, len(d) - ab))
        kurse[s] = d
    zeiten = ZEITEN.copy()
    zeiten["ende"] = zeiten["ende"].where(zeiten["ende"] < stichtag)
    zeiten = zeiten[~(zeiten["start"] >= stichtag)]
    raus = zeiten["ende"].isna().to_numpy() & (r.random(len(zeiten)) < 0.5)
    zeiten.loc[raus, "ende"] = pd.Timestamp(stichtag)                       # die Hälfte fliegt am Stichtag aus dem Index
    quellen.lies_forschung = anders
    return daten._baue(anders, tag("2020-12-31")), breite.tafel(TAGE, kurse, zeiten)


def entscheidungen(f, X):
    return [(korb.welt.tage, [bs.gewichte(t, korb) for t in ALLE[f.name]]) for korb in f.welten(X) + [f.handel(X), warner.nachbau(f.name, X)]]


ECHT = {f.name: entscheidungen(f, R) for f in (F, H, V)}


def unterschiede(stichtag):
    """Zahl der Fälle (Variante x Markt), in denen sich bis einschließlich Stichtag etwas ändert, und danach."""
    X, tafel = andere_zukunft(stichtag)
    breite._CACHE["titel"], vorher, nachher = tafel, 0, 0
    try:
        for f in (F, H, V):
            for (t0, W0), (t1, W1) in zip(ECHT[f.name], entscheidungen(f, X)):
                assert np.array_equal(t0, t1)
                for a0, a1 in zip(W0, W1):
                    d = (a0 != a1).any(1)
                    vorher, nachher = vorher + bool(d[t0 <= tag(stichtag)].any()), nachher + bool(d[t0 > tag(stichtag)].any())
    finally:
        breite._CACHE["titel"], quellen.lies_forschung = T, roh
    return vorher, nachher


for stichtag in ("2002-07-24", "2008-10-13", "2016-02-11") if GRUENDLICH else ("2008-10-13",):
    vorher, nachher = unterschiede(stichtag)
    assert vorher == 0 and nachher > 1000, (stichtag, vorher, nachher)      # vorher nichts, danach fast alles: Der Test ist nicht blind
# Gegenprobe: Wer den Warner heimlich vom selben Tag nimmt oder den Verzug von FRED vergisst, fällt auf
heimlich = warner.anheften
def schummeln(korb, gruppe, X):
    heimlich(korb, gruppe, X)
    korb.welt.warner = {n: (y, np.minimum(q + 1, len(y) - 1)) for n, (y, q) in korb.welt.warner.items()}
    return korb
warner.anheften = schummeln
ECHT_, ECHT = ECHT, {f.name: entscheidungen(f, R) for f in (F, H, V)}
assert unterschiede("2008-10-13")[0] > 100
warner.anheften, ECHT = heimlich, ECHT_
for f in (F, H, V):                                                        # dazu der übliche Test: Daten physisch abgeschnitten
    assert zukunft.pruefe(ALLE[f.name], f.welten, R) == [] and zukunft.pruefe(ALLE[f.name], lambda X: [f.handel(X)], R, stichtage=("2016-02-11",)) == []
print("OK 5: Rohdaten ab einem Stichtag verändert: keine der 108 Varianten entscheidet davor anders. Ein eingebauter Blick voraus fällt auf")


# ------------------------------------------------------------------ 6 Zufallsmärkte: alte Familien unverändert, Kurse und Warner aus denselben Stücken
def mische_alt(Q, rng):
    """`Quelle.mische`, wie es vor der dritten Runde im Repo stand."""
    quelle = np.array([S[int(rng.integers(len(S)))] for S, _ in Q.moeglich])
    out = dict(Q.R)
    for n in Q.namen:
        v = Q.x[n]
        hier = [i for i, da in enumerate(Q.muster) if n in da]
        a, b = np.searchsorted(v["tage"], quelle[hier]), np.searchsorted(v["tage"], quelle[hier] + Q.block)
        idx, wdh = np.concatenate([np.arange(i, j) for i, j in zip(a, b)]), b - a
        versatz, plus = np.repeat(Q.bloecke[hier] - quelle[hier], wdh), np.repeat([v["mittel"] - Q.moeglich[i][1][n] for i in hier], wdh)
        t = v["tage"][idx] + versatz
        gut, l = (t >= v["ab"]) & (t <= Q.ende), Q._luecke(n)
        if l:
            gut &= (t < l[0]) | (t >= l[1])
        t, idx, plus = t[gut], idx[gut], plus[gut]
        on, idt, div = v["on"][idx], v["idt"][idx], v["div"][idx]
        if Q.schub:
            i = np.clip(np.searchsorted(v["tage"], t, side="right") - 1, 0, len(v["tage"]) - 1)
            f = np.clip(v["sigma"][i] / v["sigma"][idx], 0.2, 5.0)
            on, idt = on * f, idt * f
        on = on + plus
        on[0] = idt[0] = div[0] = 0.0
        on[1:] += v["mittel"] - (on + idt + div)[1:].mean()
        close = v["start"] * np.exp(np.cumsum(on + idt))
        out[n] = Reihe(n, t, close * np.exp(-idt), close, np.exp(div))
    return out


for art in ("zufall", "zusatzprobe"):
    Q = zufall.Quelle(R, art)
    neu, alt = Q.mische(np.random.default_rng(3)), mische_alt(Q, np.random.default_rng(3))
    assert set(neu) == set(alt) and all(np.array_equal(getattr(neu[n], x), getattr(alt[n], x)) for n in neu for x in ("tage", "handel", "close", "div"))
assert list(zufall.ART)[:2] == ["zufall", "zusatzprobe"]                    # der Platz bestimmt den Zufall der alten Familien

for f in (F, H, V):
    for art in ("zufall", "zusatzprobe"):
        Q = f.quelle(R, art)
        Z, Z2, Z3 = (Q.mische(np.random.default_rng(s)) for s in (3, 3, 4))
        for n in warner.GRUPPEN[f.name].namen:
            x = Z["w:" + n]
            assert np.array_equal(x.close, Z2["w:" + n].close, equal_nan=True) and not np.array_equal(x.close[-500:], Z3["w:" + n].close[-500:])
            assert np.isfinite(x.close[x.tage >= tag(warner.GRUPPEN[f.name].ab)]).all() and x.tage[-1] < tag("2021-01-01") and (np.diff(x.tage) > 0).all()
        e = suche.durchlauf(f, Z, None)
        assert e["varianten"] == len(ALLE[f.name]) and np.isfinite(e["statistik"]) and all(j[0] >= 1998 - 10 * (f is not F) for _, j in e["zellen"])
# Angst-Kurve: Der Wert am Zieltag gehört zum selben echten Tag wie die Bewegung des S&P 500
for art in ("zufall", "zusatzprobe"):
    Q = V.quelle(R, art)
    q, Z = Q.ziehe(np.random.default_rng(8)), Q.mische(np.random.default_rng(8))
    (t1, i1, *_), (t2, i2, *_) = Q.weg("sp500", q), Q.weg("roh:angst", q)
    _, a1, a2 = np.intersect1d(t1, t2, return_indices=True)
    assert len(a1) > 7000 and np.array_equal(Q.x["sp500"]["tage"][i1[a1]], Q.x["roh:angst"]["tage"][i2[a2]])
    echt = dict(zip(warner.berechne("angstkurve", R)["w:vix126"].tage, warner.berechne("angstkurve", R)["w:vix126"].close))
    assert np.array_equal(Z["w:vix126"].tage, t2) and all(echt[Q.x["roh:angst"]["tage"][i]] == y for i, y in zip(i2, Z["w:vix126"].close))
# Marktbreite: Bewegen sich alle Aktien genau wie der Index, muss die Breite auch im Zufallsmarkt genau dem Index folgen
tr = pd.Series(SP.tr[-len(TAGE):], index=k)
gleich = {f"T{j:03d}": pd.DataFrame(dict(close=tr, dividende=0.0)) for j in range(120)}
breite._CACHE["titel"] = breite.tafel(TAGE, gleich, breite.mitgliedszeiten(liste(), pd.DataFrame(dict(symbol=list(gleich), name="x", seit=pd.NaT))))
for art in ("zufall", "zusatzprobe"):
    Z = F.quelle(R, art).mische(np.random.default_rng(12))
    y, x = pd.Series(Z["sp500"].tr), Z["w:breite200"].close
    soll = np.where(y > y.rolling(200).mean(), 100.0, 0.0)
    # ohne Streckung genau gleich. Mit Streckung werden die Ausschüttungen der Aktien mitgestreckt, die des Index nicht: kleine Abweichung nahe am Durchschnitt
    assert np.array_equal(Z["w:breite200"].tage, Z["sp500"].tage) and (x[200:] == soll[200:]).mean() >= (0.97 if art == "zufall" else 1.0) and 5 < x[200:].mean() < 95
breite._CACHE["titel"] = T
# Kreditklima: Steigt der Aufschlag immer genau dann, wenn der Index fällt, gilt das auch im Zufallsmarkt
r_ = np.concatenate([[0.0], np.diff(np.log(SP.close))])
quellen.lies_forschung = lambda s: pd.DataFrame(dict(close=np.exp(1 - 0.5 * np.cumsum(r_ - r_.mean()))), index=kalender(SP.tage))["1986":] if s == "FRED_BAA10Y" else roh(s)
for art in ("zufall", "zusatzprobe"):
    Q = H.quelle(R, art)
    Z, fremd = Q.mische(np.random.default_rng(12)), Q.mische(np.random.default_rng(13))
    y = pd.Series(Z["sp500"].close, index=Z["sp500"].tage)
    y = (y / y.rolling(50).mean() - 1).shift(1)                             # FRED kommt einen Tag später
    x, x2 = (pd.Series(q["w:aufschlag50"].close, index=q["w:aufschlag50"].tage).reindex(y.index) for q in (Z, fremd))
    assert y.corr(x) < -0.9 and abs(y.corr(x2)) < 0.3, (art, y.corr(x), y.corr(x2))
quellen.lies_forschung = roh
print("OK 6: Alte Zufallsmärkte bitgenau wie vorher. In den neuen stammen Kurse und Warner aus denselben Wochenstücken")

# ------------------------------------------------------------------ 7 Verschiebe-Probe: Kurse echt, Warner echt, nur die Zeit ist falsch
for f in (F, H, V):
    namen = ["w:" + n for n in warner.GRUPPEN[f.name].namen]
    G0, versatz = warner.dazu(f.name, warner.gekuerzt(f.name, R)), set()
    for art in ("verschiebung", "vertauschung"):
        Q = f.quelle(R, art)
        for s in range(30):
            Z = Q.mische(np.random.default_rng(s))
            assert all(np.array_equal(getattr(Z[n], x), getattr(G0[n], x)) for n, _ in welten.MAERKTE for x in ("tage", "handel", "close", "div"))
            nr = Q.ordnung(np.random.default_rng(s))
            assert np.array_equal(np.sort(nr), np.arange(Q.n))              # jeder echte Tag kommt genau einmal vor
            for n in namen:                                                 # alle Reihen der Familie gleich verschoben, vorher bleibt es leer
                assert np.array_equal(Z[n].close[Q.ab:], G0[n].close[Q.ab:][nr]) and np.isnan(Z[n].close[:Q.ab]).all()
            if art == "verschiebung":
                d = (np.arange(Q.n) - nr) % Q.n
                assert len(set(d)) == 1 and 252 <= d[0] <= Q.n - 252        # im Kreis, mindestens ein Jahr daneben
                versatz.add(int(d[0]))
            else:
                assert (np.diff(nr) != 1).sum() <= Q.n / 504 + 2            # höchstens eine Naht je Stück
    assert len(versatz) > 25
e = suche.durchlauf(V, V.quelle(R, "verschiebung").mische(np.random.default_rng(1)), None)
assert e["varianten"] == 36
# Ein eingebauter Hellseher besteht die Verschiebe-Probe, ein Warner ohne Wissen nicht
kopie = warner.berechne("angstkurve", R)
def eingebaut(wissen):
    y = pd.Series(SP.close, index=SP.tage)
    q = (y.shift(-40) / y).reindex(kopie["w:vix126"].tage).fillna(1.0).to_numpy()                                    # Kurs in 40 Tagen, das darf niemand wissen
    x = np.where(q < 0.97, 200.0, 50.0) if wissen else np.roll(np.where(q < 0.97, 200.0, 50.0), 1500)
    x = {n: 200 - x if "vixreal" in n else x for n in kopie}
    return {**R, **{n: SP for n, _ in welten.MAERKTE}, **{n: Reihe(n, s.tage, x[n], x[n], s.div) for n, s in kopie.items()}}        # alle neun Märkte fallen zusammen
p = {}
for wissen in (True, False):
    X = eingebaut(wissen)
    Q = V.quelle(X, "verschiebung")
    p[wissen] = zufall.p_wert(suche.durchlauf(V, X, None)["statistik"], [suche.durchlauf(V, Q.mische(np.random.default_rng([2, i])), None)["statistik"] for i in range(39 if GRUENDLICH else 19)])
assert p[True] <= 0.05 < p[False], p
print(f"OK 7: Verschiebe-Probe lässt Kurse und Verlauf der Warnungen ganz. Hellseher p = {p[True]:.3f}, Warner ohne Wissen p = {p[False]:.2f}")

# ------------------------------------------------------------------ 8 Drei Proben entscheiden, und das Siegel gilt auch für den Warner
gut = {"zufall": dict(p=0.01, n=1000), "zusatzprobe": dict(p=0.05, n=1000), "verschiebung": dict(p=0.05, n=1000)}
for f in (F, H, V):
    assert all(zufall.urteil(f.name, gut).values()) and len(zufall.urteil(f.name, {})) == 3
    for n in gut:
        for schlecht in ({a: x for a, x in gut.items() if a != n}, dict(gut, **{n: dict(p=0.051, n=1000)}), dict(gut, **{n: dict(p=0.001, n=999)})):
            assert not all(zufall.urteil(f.name, schlecht).values()), (n, schlecht)
assert set(zufall.regel("geteiltes_konto")) == {"zufall", "zusatzprobe"} and set(zufall.regel("trend_schwankung")) == {"zufall"}


def abgelehnt(f, *a, **k):
    try:
        f(*a, **k)
    except siegel.SiegelFehler:
        return True
    return False


for s in ("^VIX", "FRED_BAA10Y"):
    assert abgelehnt(warner._roh, s, tag("2021-01-01")) and warner._roh(s, tag("2020-12-31"))[0][-1] <= tag("2020-12-31")
bis_heute = {**R, "sp500": daten._baue(roh, tag("2023-12-29"))["sp500"]}
assert all(abgelehnt(warner.berechne, n, bis_heute) for n in warner.GRUPPEN) and abgelehnt(breite.lade, bis_heute["sp500"].tage)
siegel.ORDNER = TMP / "siegel"
regel = ALLE["kreditklima"][0]
siegel.festschreiben("kreditklima", regel, dict(varianten=39, gates_bestanden=True, p=0.01, p_grenze=0.01, zufall_bestanden=True))
gesehen = []
def rechne(taktik, schluessel):
    X = daten.reihen(schluessel)
    gesehen.append((X["w:anstieg"] if "w:anstieg" in X else warner.berechne("kreditklima", X)["w:anstieg"]).tage[-1])
    return dict(pruefung.vollbild(H, taktik, X, *pruefung.VERSIEGELT))
d = siegel.oeffnen("kreditklima", rechne, git_pruefen=False)
assert gesehen[0] > tag("2023-12-01") and d["ergebnis"]["gates"]["von"] >= "2021" and abgelehnt(warner._roh, "^VIX", tag("2021-01-01"))        # danach wieder zu
warner.bereit("kreditklima"), warner.bereit("angstkurve")
assert abgelehnt(warner.bereit, "marktbreite")
(siegel.ORDNER / "kreditklima.json").unlink()
print("OK 8: Familien mit Warner brauchen alle drei Proben. Warner-Daten ab 2021 gibt es nur in der einen erlaubten Rechnung")

# ------------------------------------------------------------------ 9 Ganzer Ablauf über die Befehle, Bericht gegen den normalen Rechner
from sim.suche import __main__ as befehle


def ohne_prozesse(familie, n, art, prozesse, ab=0, melde=None, sichern=None):
    return [zufall._ein_lauf((familie, i, art)) for i in range(ab, ab + n)]


def konto_von_hand(ziele, nacht, tagsueber):
    """Ein Konto mit einem ETF, Tag für Tag. Jeder Kauf und jeder Verkauf kostet 0,05 %, unter 10 Punkten Abstand zum Ziel wird nicht gehandelt."""
    bar, drin, out = 1.0, 0.0, []
    for z, vorher, nachher in zip(ziele, nacht, tagsueber):
        drin *= vorher                                                                                               # Wert zum Handelskurs dieses Tages
        weg = z * (bar + drin) - drin
        if abs(weg) > 0.1 * (bar + drin) or z == 0 < drin:
            weg = min(weg, bar / 1.0005)
            bar, drin = bar - weg - 0.0005 * abs(weg), drin + weg
        drin *= nachher
        out.append(bar + drin)
    return out


def vorwarnung_von_hand(f, t):
    """Tag für Tag nachgesehen: Hoch, seit wann dort schon gewarnt wird, letzte Warnung im Jahr davor, erste danach, Verlust bis dahin."""
    p = t.get("warner") or t["warner_bremse"]
    r, x, out = warner.dazu(f.name, R)[warner.VOR + p["art"] + str(p.get("laenge", ""))], R[warner.MAERKTE[1][0]], []
    T, C, warnt = x.tage.tolist(), dict(zip(x.tage.tolist(), x.close)), {}
    for d in T:
        v = r.close[r.tage < d]                                                                                      # nur, was vor diesem Tag bekannt war
        warnt[d] = bool(len(v)) and bool(v[-1] > p["grenze"] if bs.WARNT_WENN[p["art"]] == "über" else v[-1] < p["grenze"])
    for _, von, bis in runde3.KRISEN:
        a = next(i for i, d in enumerate(T) if d >= tag(von))
        i = T.index(max((d for d in T[a - 20:] if d < tag(bis)), key=C.get))
        davor, danach, seit = [d for d in T[i - 252:i + 1] if warnt[d]], [d for d in T[i + 1:] if warnt[d]], i + 1
        while warnt[T[seit]] and warnt[T[seit - 1]]:
            seit -= 1
        name = lambda d: str(datum(d).date())
        out.append((name(T[i]), name(T[seit]) if warnt[T[i + 1]] else None, name(davor[-1]) if davor else None, name(danach[0]) if danach else None,
                    round(100 * (C[T[T.index(danach[0]) - 1]] / C[T[i]] - 1), 6) if danach else None))
        jahr = T[i + 1:i + 253]
        out[-1] += tuple(round(float(x), 6) for x in (np.mean([r.close[r.tage < d][-1] for d in T[i - 125:i + 1]]), 100 * (C[T[i]] / C[T[i - 126]] - 1),
                                                      np.mean([r.close[r.tage < d][-1] for d in jahr]), 100 * (C[jahr[-1]] / C[T[i]] - 1)))
    return out


def warntage_von_hand(f, t):
    """runde3.warntage mit Schleifen über die Handelstage: Warnung ja oder nein, Nasdaq danach, Warnzeiten, Stand gegen A."""
    p, out = t.get("warner") or t["warner_bremse"], {}
    r = warner.dazu(f.name, R)[warner.VOR + p["art"] + str(p.get("laenge", ""))]
    bekannt = lambda x, d: x.close[x.tage < d][-1]                                                                   # letzter Wert vor dem Handelstag d
    for name, (k, von, bis) in list(runde3.zeiten(f.name, R).items())[:2]:
        T, soll_a = k.welt.tage.tolist(), bs.gewichte(A, k)[:, k.kern]
        drin = [i for i, d in enumerate(T) if tag(von) <= d <= tag(bis)]
        warnt = [bekannt(r, T[i]) > p["grenze"] if bs.WARNT_WENN[p["art"]] == "über" else bekannt(r, T[i]) < p["grenze"] for i in drin]
        danach = {n: tuple(np.mean([100 * (bekannt(R["nasdaq"], T[i + n]) / bekannt(R["nasdaq"], T[i]) - 1) for i, x in zip(drin, warnt) if x == ja and i + n < len(T)]) for ja in (True, False))
                  for n in (20, 120)}
        kt, ka = (pruefung.konto(bs.gewichte(q, k), k, von, bis, 0.10)["_konto"] for q in (t, A))
        stand, wz, ruhig = lambda j: 1.0 if j < 0 else kt[j] / ka[j], [], 99                                         # am Abend des Tages j
        for j, x in enumerate(warnt):
            if x and ruhig >= 20:
                wz.append([j, j, 0])
            if x:
                wz[-1][1:], ruhig = [j, wz[-1][2] + 1], 0
            else:
                ruhig += 1
        tagname = lambda j: str(datum(T[drin[j]]).date())
        out[name] = (100 * np.mean(warnt), 100 * np.mean([soll_a[i] == 0 for i, x in zip(drin, warnt) if x]), danach, 100 * (stand(len(drin) - 1) - 1),
                     [(tagname(u), tagname(v), n, 100 * (stand(min(v + 6, len(drin) - 1)) / stand(u - 1) - 1)) for u, v, n in wz])
    return out


zufall.laeufe = ohne_prozesse
for f in (F, H, V) if GRUENDLICH else (V,):
    assert befehle.main(["suche", f.name]) == 0 and befehle.main(["pruefen", f.name]) == 0 and protokoll.zaehle(f.name) == len(ALLE[f.name])
    for schalter in ([], ["--zusatzprobe"], ["--verschiebung"], ["--vertauschung"]):
        assert befehle.main(["zufall", f.name, "--n", "3", *schalter]) == 0
    zu = protokoll.lade(f.name, "zufall")
    assert set(zu) == set(zufall.ART) and len({x["laeufe"][0]["statistik"] for x in zu.values()}) == 4 and not all(zufall.urteil(f.name, zu).values())
    text = runde3.text(f, R) if GRUENDLICH else None                                                                  # der Bericht rechnet Minuten. Seine Zahlen prüft auch die schnelle Fassung
    assert text is None or not any(x in text for x in ("nan", "2021", "2022", "2023")) and text.count("| breite" if f is F else "| angst" if f is V else "| aufschlag") >= 12
    pr = protokoll.lade(f.name, "pruefen")
    t, korb = bs.aus_json(pr["gewaehlt"]), f.handel(R)
    x, s = pruefung.konto(bs.gewichte(t, korb), korb, *pruefung.PRUEFEN, 0.10), rechner.zeitraum(korb.welt.tage, *pruefung.PRUEFEN)
    assert np.allclose(x["_konto"], konto_von_hand(*(y[s, korb.kern] for y in (bs.gewichte(t, korb), korb.welt.on, korb.welt.idt))), rtol=1e-9) and x["verkaeufe"] > 0
    ba = runde3.besser_als_a(f.name, t, R)
    assert abs(ba[runde3.ECHT][0] - x["calmar"]) < 1e-12 and (text is None or f"| gewählte Regel | {runde3._k(x)}" in text)
    y = runde3.verschobene_regel(f.name, t, R, n=20)
    lang = list(ba.values())[1]
    assert abs(y["echt"] - lang[0]) < 1e-9 and abs(y["a"] - lang[1]) < 1e-12 and 0 <= y["so_gut"] <= 1            # gleiche Zahl auf zwei Wegen
    assert text is None or f"Vorab-Regel: {'JA' if ba[runde3.ECHT][2] and lang[2] else 'NEIN'}" in text
    q, a13 = np.array([x["calmar"] for x in runde3.alle_varianten(f, R)]), np.array([ba[runde3.ECHT][1], lang[1]])    # alle Varianten gegen A, einzeln gerechnet
    q = 1 + (q - a13) / abs(a13)
    y = runde3.alle_verschoben(f, R, n=9)
    assert np.allclose(y["echt"], [*q.max(0), q.min(1).max(), (q > 1).all(1).sum()], rtol=1e-9) and all(0.1 <= x <= 1 for x in y["p"])
    hand = warntage_von_hand(f, t)
    for n, y in runde3.warntage(f.name, t, R).items():
        anteil, draussen, danach, gesamt, wz = hand[n]
        assert np.allclose([y["anteil"], y["a_draussen"], *y["danach"][20], *y["danach"][120], y["gesamt"]], [anteil, draussen, *danach[20], *danach[120], gesamt], atol=1e-9)
        assert [x[:3] for x in y["warnzeiten"]] == [x[:3] for x in wz] and len(wz) > 0 and np.allclose([x[3] for x in y["warnzeiten"]], [x[3] for x in wz], atol=1e-9)
        assert abs((1 + y["uebrige"] / 100) * np.prod([1 + x[3] / 100 for x in y["warnzeiten"]]) - 1 - gesamt / 100) < 1e-9     # Warnzeiten und Rest ergeben zusammen alles
    if f is F:
        y = runde3.andere_listen(f, t, R)
        assert breite._CACHE["titel"] is T and len(y) == 4 and y[0]["wert"] == suche.durchlauf(f, R, None)["statistik"] and y[0]["anders"] == 0 and y[0]["calmar"][1][0] == lang[0]
        assert abs(y[3]["titel"] - T.da[T.tage >= tag(breite.AB)].sum(1).mean()) < 1e-9 and y[1]["titel"] < y[0]["titel"] < y[3]["titel"] and all(x["anders"] > 0 for x in y[1:])
        assert y[2]["so_gut"]["zufall"] == np.mean([x["statistik"] >= y[2]["wert"] for x in zu["zufall"]["laeufe"]])
    for t in (t, ALLE[f.name][0], ALLE[f.name][-1]):
        y = [(x["hoch"], x["schon"], x["davor"], x["erste"], x["erste"] and round(x["verlust"], 6), *(round(q, 6) for q in (*x["vorher"], *x["nachher"]))) for x in runde3.vorwarnung(f.name, t, R)]
        assert len(y) == 3 and y == vorwarnung_von_hand(f, t)
    assert befehle.main(["siegel", "festschreiben", f.name]) == 2 and siegel.lies(f.name) is None                 # 3 Suchen reichen nie
puffer = io.StringIO()
with contextlib.redirect_stdout(puffer):
    assert befehle.main(["zufall", "trend_schwankung", "--n", "3", "--verschiebung"]) == 1
assert "keinen Frühwarner" in puffer.getvalue()                                                                    # ohne Warner nichts zu verschieben
print(f"OK 9: Suche, Gates, alle vier Zufallsproben{', Bericht' if GRUENDLICH else ''} und Siegel laufen über die Befehle, das Konto stimmt samt Kosten mit der Rechnung von Hand überein")

# ------------------------------------------------------------------ 10 Kurse früherer Mitglieder: nur bis Ende 2020, nichts zweimal holen
abrufe = []
def download(teil, start, end, **_):
    abrufe.append((tuple(teil), end))
    t = pd.bdate_range("2019-01-01", periods=5)
    d = {("AAA", "Close"): [1.0, 2, np.nan, 4, 5], ("AAA", "Dividends"): [0, 0, 0, 0.5, 0], ("BBB", "Close"): [3.0] * 5, ("WEG", "Close"): [np.nan] * 5}
    return pd.DataFrame({x: y for x, y in d.items() if x[0] in teil}, index=t)
sys.modules["yfinance"] = types.SimpleNamespace(download=download)
e = quellen.titel_holen(["AAA", "BBB", "WEG", "FEHLT"])
assert e == dict(da=["AAA", "BBB"], fehlt=["WEG", "FEHLT"]) and abrufe == [(("AAA", "BBB", "WEG", "FEHLT"), "2021-01-01")]
assert quellen.titel_holen(["AAA", "WEG"]) == dict(da=["AAA"], fehlt=["WEG"]) and len(abrufe) == 1
x = quellen.lies_titel("AAA")
assert list(x["close"]) == [1, 2, 4, 5] and x["dividende"].sum() == 0.5 and quellen.lies_titel("WEG") is None and quellen.lies_titel("BBB")["dividende"].isna().all()
print("OK 10: Frühere Mitglieder werden nur bis Ende 2020 geholt, fehlende gemerkt")

# ------------------------------------------------------------------ 11 Eichung: Der erfundene Warner weiß genau so viel, wie er soll
from sim.suche import eichung
spaeter = Reihe("x", SP.tage, SP.handel, SP.close * np.where(kalender(SP.tage) > "2010-06-01", 0.5, 1.0), SP.div)
null, eins, fremd, anders = (eichung.erfunden(X, nr, stufe, roh)("FRED_BAA10Y")["close"] for X, nr, stufe in ((R, 3, 0.0), (R, 3, 1.0), (R, 4, 0.0), ({**R, "sp500": spaeter}, 3, 0.0)))
y = pd.Series(np.log(SP.close), index=kalender(SP.tage))
kommt = (y.shift(-40) - y).fillna(0.0).reindex(null.index, method="ffill").fillna(0.0)
assert np.allclose(np.log(eins / null), -kommt, atol=1e-12) and null.equals(anders) and not np.allclose(null, fremd) and null.index[-1] <= pd.Timestamp("2020-12-31")
assert eichung.erfunden(R, 3, 1.0, roh)("^VIX").equals(roh("^VIX"))
if GRUENDLICH:
    x = eichung.ein_fall((0, 4.0, 2))
    assert quellen.lies_forschung is roh and set(x["p"]) == set(eichung.GRENZE) and all(1 / 3 <= y <= 1 for y in x["p"].values()) and len(x["besser"]) == 2
x = dict(stufe=2.0, gates=1, p=dict(zufall=1 / 60, zusatzprobe=0.05, verschiebung=0.06), besser=[True, True], p_zusatz=0.04, calmar=[1.2, 1.4])
x = eichung.tabelle([x, {**x, "p": {**x["p"], "verschiebung": 0.05}}, {**x, "stufe": 0.0, "gates": 0, "besser": [True, False]}]).split("\n")
assert x[2].startswith("| 0 | 1 | 0 | 1 | 1 | 0 | 0 | 0 | 0 | 1 |") and x[3].startswith("| 2 | 2 | 2 | 2 | 2 | 1 | 1 | 2 | 1 | 2 | 1.20 / 1.40 |")
print("OK 11: Erfundene Warner für die Eichung: Stufe 0 weiß nichts von der Zukunft, Stufe 1 genau den Verlust der nächsten 40 Tage")

assert "app.trading212_client" not in sys.modules
print(f"\nALLE TESTS DER DRITTEN RUNDE BESTANDEN ({'volle' if GRUENDLICH else 'schnelle'} Fassung, {time.time() - T0:.0f} s)")
