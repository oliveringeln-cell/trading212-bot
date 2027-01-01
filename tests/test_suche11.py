"""Tests für Suche 11 (sim/suche/runde11.py und waehrung.py): Zinsen und Aufschlag von Hand, Signale, kein Blick in die Zukunft, schneller Rechner gegen den
gewohnten, A bleibt ohne Absicherung unverändert, gewürfelte Dollarkurse ohne lange Trends, Proben an erfundenen Kursen mit und ohne Trend, Siegel bleibt zu.
Künstliche Kurse, kein Netzwerk, keine Datenbank, kein Broker, nichts aus app/.   Start:  python tests/test_suche11.py   (rund zwei Minuten)"""
import atexit, io, os, pathlib, shutil, sys, tempfile, time, zipfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
T0 = time.time()
TMP = pathlib.Path(tempfile.mkdtemp())
atexit.register(shutil.rmtree, TMP, ignore_errors=True)                         # hinterlässt nichts
os.environ["SUCHE_DIR"] = str(TMP / "suche")
os.environ["FORSCHUNG_DIR"] = str(TMP / "forschung")
os.environ["KERZEN_DB"] = str(TMP / "gibt-es-nicht.db")

import numpy as np
import pandas as pd

from sim.suche import daten, protokoll, pruefung, quellen, rechner, runde10, runde11 as r, runde11_text, siegel, vergleich, waehrung, welten, zukunft
from sim.suche.bausteine import BAUSTEINE, gewichte, registriere
from sim.suche.daten import Reihe, tag

assert not [m for m in sys.modules if m == "app" or m.startswith("app.")]
nah = lambda x, y, wie=1e-9: abs(x - y) <= wie * max(1, abs(y))


def geht_nicht(art, f, *a):
    try:
        f(*a)
    except art:
        return True
    return False


# ------------------------------------------------------------------ 1 Dateien lesen, am Siegel abschneiden
d = waehrung.bundesbank_lesen("﻿\"\";BBIG1.M\n\"\";Kommentar\n1971-01;7,5;\n1971-02;.;Kein Wert vorhanden\n1971-03;6,25;\n1999-01-04;1,1789;\n")
assert d["close"].tolist() == [7.5, 6.25, 1.1789] and [str(x.date()) for x in d.index] == ["1971-01-01", "1971-03-01", "1999-01-04"]
z, obs = io.BytesIO(), lambda t, v, s="A": f'<frb:Obs OBS_STATUS="{s}" OBS_VALUE="{v}" TIME_PERIOD="{t}" />'
with zipfile.ZipFile(z, "w") as f:
    f.writestr("H15_data.xml", '<kf:Series CURRENCY="USD" SERIES_NAME="ANDERE">' + obs("2016-01-04", 9) + '</kf:Series><kf:Series X="1" SERIES_NAME="H0.RILSPDEPM03_N.B">'
               + obs("2016-01-04", 0.75) + obs("2016-01-05", -9999, "ND") + obs("2016-01-06", 0.8) + obs("2021-01-04", 0.2) + "</kf:Series>")
d = waehrung.fed_lesen(z.getvalue())
assert d["close"].tolist() == [0.75, 0.8] and str(d.index[-1].date()) == "2016-01-06" and geht_nicht(ValueError, waehrung.fed_lesen, z.getvalue(), "FEHLT")
x = pd.DataFrame({"close": [1.0, 2.0, 3.0]}, index=pd.to_datetime(["2020-12-30", "2020-12-31", "2021-01-04"]))
assert waehrung._ablegen("PROBE", x, "test")["bis"] == "2020-12-31" and waehrung.lies("PROBE")["close"].tolist() == [1.0, 2.0]            # nach 2020 kommt nichts auf die Platte
x.to_csv(waehrung.ordner() / "PROBE.csv.gz", index_label="datum", compression="gzip")
assert geht_nicht(ValueError, waehrung.lies, "PROBE") and geht_nicht(FileNotFoundError, waehrung.lies, "FEHLT")
print("OK 1: Dateien der Bundesbank und der US-Notenbank werden richtig gelesen, nach dem 31.12.2020 kommt nichts auf die Platte")

# ------------------------------------------------------------------ 2 Zinsen und Aufschlag von Hand
fest = lambda de, us: {n: Reihe(n, np.array([0]), np.array([v]), np.array([v]), np.ones(1)) for n, v in (("zins_de", float(de)), ("zins_us", float(us)))}
t = lambda *x: np.array([tag(d) for d in x])
for de, us, tage, soll in ((3, 5, t("2013-03-01", "2013-03-04"), -2.4 * 3), (5, 3, t("2013-03-04", "2013-03-05"), 1.6), (5, 3, t("1980-03-04", "1980-03-05"), 5 * 360 / 365 - 3.4),
                           (8, 5, t("1972-03-01", "1972-03-02"), -0.4), (3, 5, t("1972-03-01", "1972-03-02"), 3 * 360 / 365 - 5.4)):
    f = waehrung.zins_faktor(tage, fest(de, us))
    assert f[0] == 1 and nah(f[1], 1 + soll / 36000, 1e-12), (de, us, f)                                # Zinstage / 360, in Deutschland bis Juni 1990 /365, bis 1974 nie ein Gewinn
m = waehrung._ab_folgemonat("x", pd.Series([7.0, 8.0], index=pd.PeriodIndex(["1999-01", "1999-02"], freq="M")))
assert m.tage.tolist() == t("1999-02-01", "1999-03-01").tolist() and m.close.tolist() == [7.0, 8.0]     # das Monatsmittel ist erst im Folgemonat bekannt
e = Reihe("e", t("2013-03-04", "2013-03-05", "2013-03-06"), np.array([10.0, 11.0, 12.1]), np.array([10.0, 11.5, 12.0]), np.array([1, 1, 1.01]))
fx = Reihe("fx", e.tage, *[np.array([0.8, 0.88, 0.77])] * 2, np.ones(3))
a = waehrung.abgesichert(e, fest(2, 2), fx, 0.0)
assert np.allclose(a.tr * fx.close, e.tr) and np.allclose(a.handel * fx.close, e.handel) and np.array_equal(waehrung.abgesichert(e, fest(2, 2), None, 0.0).tr, e.tr)
a = waehrung.abgesichert(e, fest(1, 3), fx)
assert np.allclose(a.tr[1:] / a.tr[:-1] / (e.tr[1:] / e.tr[:-1]) * fx.close[1:] / fx.close[:-1], 1 - 2.4 / 36000)
print("OK 2: Zinsunterschied und Aufschlag stimmen mit der Hand überein, der Wechselkurs wird genau herausgerechnet, Monatszinsen gelten erst im Folgemonat")

# ------------------------------------------------------------------ 3 Signale gegen pandas, Varianten von Hand
k = np.exp(np.cumsum(np.random.default_rng(1).normal(0, 0.006, (900, 3)), 0))
p = pd.DataFrame(k)
for n in (50, 200, 250):
    assert np.array_equal(r.signal(k, "durchschnitt", n), (p > p.rolling(n).mean()).to_numpy()), n
for n in (3, 12):
    assert np.array_equal(r.signal(k, "rueckblick", n), (p > p.shift(21 * n)).to_numpy()), n
assert geht_nicht(ValueError, r.signal, k, "anders", 3)
drittel = sum((p > p.rolling(n).mean()).to_numpy().astype(float) for n in (50, 150, 200)) / 3
assert np.allclose(r.anteile(k, r.KANDIDAT["absicherung"]), drittel) and set(np.unique(np.rint(12 * drittel))) == {0, 4, 8, 12}
zins = np.cumsum(np.random.default_rng(2).normal(0, 0.001, 900))
h = r.alle_anteile(np.log(k), zins, r.ALLE)
for v, x in enumerate(r.ALLE):
    q = x.get("absicherung", {"art": "fest", "anteil": 0.0})
    assert np.allclose(h[:, :, v] / 12, r.anteile(k if q.get("kurs") != "zins" else k * np.exp(zins)[:, None], q)), r.name(x)
assert len(r.VARIANTEN) == 20 == len({str(x) for x in r.VARIANTEN}) and len({r.name(x) for x in r.ALLE}) == 23 and r.ALLE[-1] is r.A and not (h[:, :, -1] != 0).any()
assert r.KANDIDAT["absicherung"] == {"kurs": "kassa", "art": "durchschnitt", "laengen": (50, 150, 200)} and {k: v for k, v in r.KANDIDAT.items() if k != "absicherung"} == r.A
assert all(len({str(y) for y in r.nachbarn(x)}) == len(r.nachbarn(x)) and str(x) not in {str(y) for y in r.nachbarn(x)} for x in r.VARIANTEN)
assert [len(r.nachbarn(x)) for x in (r.KANDIDAT, r.VARIANTEN[1], r.VARIANTEN[2], r.A)] == [11, 10, 11, 8] and r.name(r.KANDIDAT) == "Drittel: über dem Durchschnitt von 50, 150 und 200 Tagen, Kassakurs"
ph = r.phasen(20000, 252, np.random.default_rng(3))
wechsel = np.flatnonzero(np.diff(ph) != 0)
assert set(ph) == {-1.0, 1.0} and 84 <= np.diff(wechsel).min() and np.diff(wechsel).max() <= 420 and abs(np.diff(wechsel).mean() - 252) < 40
print("OK 3: Signale wie mit pandas gerechnet, 20 verschiedene Varianten, der Kandidat ist A plus die Drittel-Regel auf dem Wechselkurs, Nachbarn gezählt")

# ------------------------------------------------------------------ künstliche Märkte: jeder zweite Werktag, der Dollar hängt am Nasdaq, auf Wunsch mit langen Trends
TREND, ENDE = 0.0, "2023-12-29"
TAGE = pd.bdate_range("1965-01-04", ENDE)[::2]
BEGINN = {"^GSPC": "1965-01-04", "^NDX": "1985-10-01", "^IXIC": "1971-02-05", "^N225": "1965-01-05", "^GDAXI": "1987-12-30", "^FTSE": "1984-01-03", "^HSI": "1986-12-31",
          "^FCHI": "1990-03-01", "^SSMI": "1990-11-09", "^AEX": "1992-10-12", "QQQ": "1999-03-10"}


def zufall(seed, mittel, schw):
    return np.random.default_rng(seed).normal(mittel, schw * np.exp(0.4 * np.sin(np.arange(len(TAGE)) / 90)), len(TAGE))


NASDAQ = np.cumsum(zufall(20, 0.0011, 0.011))


def eur_je_usd():
    """Ein durchgehender Kurs ab 1965: Rauschen, ein Drittel der Nasdaq-Bewegung, dazu Phasen von rund 250 Kursen, in denen der Dollar fällt oder steigt."""
    lauf = r.phasen(len(TAGE), 250, np.random.default_rng(5))
    return pd.Series(0.9 * np.exp(np.cumsum(zufall(8, 0, 0.005) + 0.33 * np.diff(NASDAQ, prepend=0) - TREND * lauf)), TAGE)


def kerzen(c, seed):
    """Aus Schlusskursen Tageskerzen mit eigener Eröffnung."""
    o = c.shift(1).bfill() * np.exp(np.random.default_rng(seed).normal(0, 0.002, len(c)))
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c), low=np.minimum(o, c), close=c, adj=c, volume=1000.0))


def roh(symbol):
    nr = sum(ord(x) * 31 ** i for i, x in enumerate(symbol)) % 100000
    if symbol in ("^IRX", "^TNX"):
        return pd.DataFrame(dict(close=4 + 2 * np.sin(np.arange(len(TAGE)) / 350)), index=TAGE)
    if symbol == "FRED_GELDMARKT_DE":
        m = pd.date_range("1960-01-01", ENDE, freq="MS")
        return pd.DataFrame(dict(close=3 + np.sin(np.arange(len(m)) / 40)), index=m)
    if symbol == "BBK_USDDEM":
        return (eur_je_usd()[:"1998-12-30"] * daten.DEM_JE_EUR).to_frame("close")
    if symbol == "BBK_EURUSD":
        return (1 / eur_je_usd()["1999-01-04":]).to_frame("close")
    if symbol in ("^NDX", "^IXIC"):
        return kerzen(pd.Series(100 * np.exp(NASDAQ), TAGE), 9)[BEGINN[symbol]:]
    if symbol == "SXRV.DE":                                                    # der ETF folgt dem Index und dem Dollar
        return kerzen((pd.Series(100 * np.exp(NASDAQ), TAGE) * eur_je_usd())["2010-11-02":], 10)
    c = pd.Series(100 * np.exp(np.cumsum(zufall(nr, 0.0006, 0.012))), TAGE)
    return kerzen(c["1988-01-04":] if symbol == "^SP500TR" else c[BEGINN.get(symbol, "2010-10-01" if ".DE" in symbol or ".PA" in symbol else "1999-03-10"):], nr)


def lies(n):
    """Ersatz für die Dateien aus waehrung.py."""
    m = pd.date_range("1959-12-01", "2020-12-01", freq="MS")
    if n[:3] == "DE_":
        return pd.DataFrame(dict(close=4 + np.cos(np.arange(len(m)) / 50)), index=m)[slice("2012-05") if "FRANKFURT" in n else slice("1999-01", None)]
    if n == "US_EURODOLLAR_3M":
        return pd.DataFrame(dict(close=4.3 + 2 * np.sin(np.arange(len(TAGE)) / 350)), index=TAGE)["1971-01-04":"2016-10-07"]
    if n == "NQSE.DE":
        d = kerzen(pd.Series(5 * np.exp(NASDAQ - NASDAQ[-1]), TAGE)["2018-09-10":"2020-12-31"], 11)
        d.loc[d.index[[5, 9, 30]], "volume"] = 0.0
        return d
    c = pd.Series({"GBP": 3.0, "JPY": 1.2, "CHF": 110.0}[n.replace("DEM", "").replace("EUR", "")] * np.exp(np.cumsum(zufall(ord(n[0]) + ord(n[3]), 0, 0.005))), TAGE)
    return c[:"1998-12-30"].to_frame("close") if n.endswith("DEM") else (daten.DEM_JE_EUR * (100 if n != "EURGBP" else 1) / c)["1999-01-04":"2020-12-31"].to_frame("close")


def reihen(trend):
    global TREND
    TREND = trend
    daten._CACHE.clear()
    return waehrung.alle_reihen()


quellen.lies_forschung, waehrung.lies = roh, lies
R = reihen(0.0)
assert max(int(x.tage[-1]) for x in R.values()) <= tag("2020-12-31") and {"zins_de", "zins_us", "eur_je_gbp", "eur_je_jpy", "eur_je_chf"} <= set(R)
kurz, lang = bb = r.buehnen(R)
assert [b.name for b in bb] == ["ETF 2013–2020", "Nasdaq in Euro 1972–2020"] and kurz.tage[0] >= tag("2013-01-01") and all(b.tage[-1] <= tag("2020-12-31") for b in bb)
assert r.buehne(r.nachbau(R), None, r.LERNEN_BIS).tage[-1] <= tag("2012-12-31")
print(f"künstliche Märkte fertig ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 4 A bleibt A, kein Blick in die Zukunft
alt = {"ETF": (welten.handel_einzeln(R, "nasdaq"), kurz.korb), "Nachbau": (welten.Korb(welten.anleger_de(R), ohne=("sp500", "dax", "gold", "anleihen")), lang.korb)}
for n, (x, y) in alt.items():
    assert np.array_equal(x.welt.tage, y.welt.tage) and np.array_equal(x.welt.on[:, 0], y.welt.on[:, 0]) and np.array_equal(gewichte(r.A, x)[:, 0], gewichte(r.A, y)[:, 0]), n
    a, b = pruefung.konto(gewichte(r.A, x), x, "2013-01-01", "2020-12-31", 0.1), pruefung.konto(gewichte(r.A, y), y, "2013-01-01", "2020-12-31", 0.1)
    assert nah(a["monat"], b["monat"]) and nah(a["dd"], b["dd"]) and a["verkaeufe"] == b["verkaeufe"], n
    for v in r.VARIANTEN + list(r.FEST.values()):
        W = gewichte(v, y)
        assert np.allclose(W.sum(1), gewichte(r.A, y)[:, 0]) and W.min() >= 0, (n, r.name(v))               # wie viel Nasdaq er hält, bleibt genau gleich
    karte, (tage, _) = y.welt.warner["kassa"][1], y.welt.kurse["kassa"]
    assert (tage[karte[1:]] < y.welt.tage[1:]).all() and (tage[karte[1:-1] + 1] >= y.welt.tage[1:-1]).all()          # der letzte Kurs, der STRENG vor dem Handelstag liegt
bau = lambda q: [r.etf(q), r.nachbau(q)]
assert zukunft.pruefe(r.VARIANTEN[:12:3] + r.VARIANTEN[9:20:5], bau, R) == []


def _schummel(W, p, korb):
    """Kennt den Wechselkurs 60 Tage im Voraus."""
    k, karte = korb.welt.warner["kassa"]
    h = r.signal(k, "durchschnitt", 50)[np.minimum(karte + 60, len(k) - 1)]
    W[:, 1], W[:, 0] = W[:, 0] * h, W[:, 0] * (1 - h)
    return W


registriere("schummel", 3, _schummel, lambda p: 1)
assert zukunft.pruefe([{**r.A, "schummel": {}}], bau, R)
del BAUSTEINE["schummel"]
print(f"OK 4: A ist in der neuen Welt auf den letzten Bit A, jede Variante hält genau so viel Nasdaq wie A, keine kennt die Zukunft, ein Schummler fällt auf ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 5 Schneller Rechner gegen den gewohnten, Maße von Hand
o = r.OhneTrend(R)
lk, rng = o.lk[:, None], np.random.default_rng(6)
h = r.alle_anteile(lk, o.zins, r.ALLE)
for b, wer, kosten in ((kurz, range(23), 0.1), (kurz, range(0, 23, 5), 0.2), (lang, (0, 7, 16, 20, 22), 0.1)):
    x = r.rechne(b, h[b.wissen], lk, kosten=kosten)
    for v in wer:
        k = pruefung.konto(gewichte(r.ALLE[v], b.korb), b.korb, daten.datum(b.tage[0]), daten.datum(b.tage[-1]), 0.1, kosten)
        y = r.tafel(b, x, v)
        assert all(nah(y[n], k[n], 1e-8) for n in ("monat", "dd", "calmar")) and x["verkaeufe"][0, v] == k["verkaeufe"], (b.name, r.name(r.ALLE[v]), y, k["monat"], k["dd"])
        assert nah(x["summe"][:, 0, v].sum(), (k["_konto"] / np.append(1, k["_konto"][:-1]) - 1).sum(), 1e-7)
    assert x["orders"][0, 0] == vergleich.auftraege(gewichte(r.KANDIDAT, b.korb), b.korb, daten.datum(b.tage[0]), r.ENDE, 0.1, kosten=kosten)["zahl"]
wild = rng.integers(0, 13, (len(kurz.tage), 1, 3)).astype(np.uint8)                                          # ganz zufällige Anteile, jeden Tag andere
x = r.rechne(kurz, wild, lk)
for v in range(3):
    W = kurz.soll[:, None] * np.stack([1 - wild[:, 0, v] / 12, wild[:, 0, v] / 12], 1)
    e = rechner.einfach(kurz.korb.welt.on[kurz.s], kurz.korb.welt.idt[kurz.s], W, 0.1)
    assert nah(x["stand"][0, v], e["konto"][-1]) and x["verkaeufe"][0, v] == e["verkaeufe"] and x["orders"][0, v] == sum(abs(q[2]) > 1e-9 for q in e["auftraege"])
x = {"tage": np.array([2, 0, 1]), "summe": np.array([[[0.06, 0.02]], [[0, 0]], [[0.01, 0.02]]]), "quadrat": np.array([[[0.0020, 0.0004]], [[0, 0]], [[0.0001, 0.0004]]])}
m, s = np.array([0.03, 0.01]), np.sqrt(np.array([0.0010 - 0.0009, 0.0002 - 0.0001]))
assert nah(r.vorsprung(x, (0,), 1)[0, 0], 2100 * (m[0] * s[1] / s[0] - m[1])) and r.vorsprung(x, (0,), 1)[0, 1] == 0
assert np.allclose(r.zu_a(np.array([[2.0, 0.5]]), np.array([[1.0]])), [[2.0, 0.5]]) and np.allclose(r.zu_a(np.array([[-0.5]]), np.array([[-1.0]])), 1.5)
teil = lambda c, s: dict(calmar=np.array([[*c, 1.0]]), tage=np.array([100, 100, 100]), summe=np.array([[[*x, 1.0]] for x in s]), quadrat=np.array([[[1.0] * 3]] * 3))
w = r.werte(teil((1.2, 2.0), ((9, 9), (9, 9), (1.5, 0.5))), teil((1.5, 0.9), ((2, 3), (2, 3), (9, 9))), 2)
assert np.allclose(w["calmar"], [[1.2, 0.9, 1.0]]) and w["gesamt"][0, 0] > w["vorsprung"][0, 0] > 0 > w["vorsprung"][0, 1] == w["gesamt"][0, 1] and w["gesamt"][0, 2] == 0
ziel = pruefung.konto(gewichte(r.A, kurz.korb), kurz.korb, "2013-01-01", r.ENDE, 0.1, einsatz=0.5)["dd"]
y = r.gleich_tief(kurz, h[kurz.wissen], lk, ziel)
assert all(nah(y[v], runde10.gleich_tief(gewichte(r.ALLE[v], kurz.korb), kurz, 0.1, ziel)["monat"], 1e-7) for v in (0, 9, 22))
print(f"OK 5: Der schnelle Rechner stimmt mit rechner.py überein, auch bei wild wechselnden Anteilen, die drei Maße und der gleiche Rücksetzer von Hand geprüft ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 6 Dollarkurse ohne lange Trends
na = np.diff(np.log(daten._asof(o.tage, R["nasdaq"].tage, R["nasdaq"].close)), prepend=np.nan)[1:]
for art in r.GRENZE_2:
    q = r.OhneTrend(R, art)
    w = q.welten(range(6))
    assert np.array_equal(w, np.concatenate([q.welten([0, 1, 2]), q.welten([3, 4, 5])], 1)) and len({x.tobytes() for x in w.T}) == 6          # gleiche Nummer, gleiche Welt
    assert np.allclose(w[:q.frei + 1], lk[:q.frei + 1]) and not np.allclose(w[q.frei + 5], lk[q.frei + 5])                                    # bis März 1973 der echte Verlauf
    d = np.diff(w, axis=0)
    rest = d - q.mit_nasdaq[:, None]
    assert np.allclose(rest[q.frei:].mean(0), q.rest[q.frei:].mean()) and np.allclose(rest[q.frei:].std(0), q.rest[q.frei:].std()) and np.allclose(w[-1], lk[-1])
    gut = np.isfinite(na)
    echt = np.corrcoef(na[gut], np.diff(o.lk)[gut])[0, 1]
    assert echt < -0.4 and all(abs(np.corrcoef(na[gut], x[gut])[0, 1] - echt) < 0.05 for x in d.T), echt                                        # der Gleichlauf mit dem Nasdaq bleibt
    ecken = np.sort(np.abs(rest[q.frei:]), axis=0)[-1]
    assert (ecken < 3 * np.abs(q.rest[q.frei:]).max()).all()                                                                                 # keine erfundenen Riesensprünge
R2 = reihen(0.0025)
o2, n2 = r.OhneTrend(R2), 40
start, zins0 = int(r.buehnen(R2)[1].wissen[0]), np.log(np.cumprod(waehrung.zins_faktor(o2.tage, R2, 0.0)))
guete = lambda x: r.im_dollar(x, zins0, r.alle_anteile(x, o2.zins, [r.KANDIDAT])[:, :, 0], start)
echt_guete, ohne = guete(o2.lk[:, None])[0], guete(o2.welten(range(n2)))
assert echt_guete > ohne.max() and ohne.mean() < 0.6 * echt_guete, (echt_guete, ohne.mean(), ohne.max())                                                       # Würfeln nimmt die langen Trends weg
ziel = ohne.mean() + 0.4                                                       # was die Stücke an kurzen Trends behalten, ist der Sockel
d = r.trend_staerke(R2, o2, ziel, 252, start, n2)
x = np.add(o2.welten(range(900000, 900000 + n2)), d * np.cumsum(r.erfundene_phasen(len(o2.tage), 252, range(900000, 900000 + n2)), 0))
assert abs(guete(x).mean() - ziel) < 0.01                                                                                                      # eingebaute Trends haben die verlangte Stärke
print(f"OK 6: Gewürfelte Dollarkurse behalten Mittelwert, Schwankung und Gleichlauf mit dem Nasdaq, nur die langen Trends sind weg ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 7 Proben: ohne lange Trends fällt der Kandidat durch
stumm = lambda *x: None
null = {a: r.ohne_trend(R, a, 60, 60, stumm) for a in r.GRENZE_2}
assert all(x[m].shape == (60, 20) for x in null.values() for m in r.MASSE)
x = [r.rechne(b, h[b.wissen], lk) for b in bb]
ohne = [float(r.anteil(null[a]["gesamt"][:, 0], r.werte(*x, a=22)["gesamt"][0, 0])) for a in r.GRENZE_2]
assert min(ohne) > 0.05, ohne
um = r.verschieben(len(o.tage), rng, 1000)
assert um.min() >= r.JAHR and um.max() <= len(o.tage) - r.VOR - r.JAHR and len(set(um)) > 500                                                 # mindestens ein Jahr weit weg, in beide Richtungen
um = um[:5]
a, b = r.falsche_zeit(h[:, 0, :20], lk, bb, um), r._schief_je_welt(h[:, :, 0], lk, bb, um)
assert all(np.allclose(a[m][:, 0], b[m][0]) for m in r.MASSE)
g = h[:, 0, 0]                                                                                                                                 # ein verschobenes Muster von Hand
von_hand = np.concatenate([np.zeros(r.VOR, np.uint8), np.roll(g[r.VOR:], um[2])])
x = [r.rechne(b, np.stack([von_hand, h[:, 0, 22]], 1)[b.wissen][:, None], lk) for b in bb]
assert all(nah(r.werte(*x, a=1)[m][0, 0], a[m][2, 0]) for m in r.MASSE)
print(f"OK 7: Ohne lange Trends fällt der Kandidat durch Probe 2 ({ohne[0]:.2f} und {ohne[1]:.2f}), das Muster zur falschen Zeit ist dasselbe Muster ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 8 Alle Schritte hintereinander an Kursen mit langen Trends, keiner läuft vor dem anderen
echt, r.PROTOKOLL = r.PROTOKOLL, TMP / "leer.csv"
r.PROTOKOLL.write_text("datum;wer;familie\n", encoding="utf-8")
assert geht_nicht(SystemExit, r.schritt_eichen)
r.PROTOKOLL = echt
assert r.angemeldet() and all(geht_nicht(SystemExit, x) for x in (r.schritt_lernen, r.schritt_pruefen, runde11_text.text))
assert waehrung.alle_reihen()["eur_je_usd"] is R2["eur_je_usd"]
null2 = {a: r.ohne_trend(R2, a, 120, 120, stumm) for a in r.GRENZE_2}
for a, x in null2.items():
    np.savez_compressed(protokoll.ordner(r.FAMILIE) / f"ohne_trend_{a}.npz", **x)
wissen, trends, pruefen, r.ERFUNDENE, r.STAERKEN = r.eiche_vorwissen, r.eiche_trends, r.pruefen, 20, {n: r.STAERKEN[n] for n in ("ohne lange Trends", r.LITERATUR)}
r.eiche_vorwissen, r.eiche_trends = (lambda R, null, sag: wissen(R, null, 20, stumm)), (lambda R, null, sag: trends(R, null, 20, sag=stumm))
E = r.schritt_eichen()
assert E["vorwissen"]["100 %"]["calmar"][1] > E["vorwissen"]["60 %"]["calmar"][1] and E["vorwissen"]["100 %"]["bedingungen"]["Calmar über A"] == 1 and E["vorwissen"]["100 %"]["proben"]["gesamt"]["Probe 1"] == 1
assert E["trends"][r.LITERATUR]["punkte_im_jahr"] >= 0 == E["trends"]["ohne lange Trends"]["punkte_im_jahr"] and 0 < E["sockel"]["zufall"] < echt_guete
protokoll.speichere(r.FAMILIE, "eichen", {**E, "mass": None})
assert geht_nicht(SystemExit, r.schritt_lernen) and protokoll.zaehle(r.FAMILIE) == 0                                                           # ohne passende Probe keine echte Variante
protokoll.speichere(r.FAMILIE, "eichen", {**E, "mass": "gesamt"})
gelernt = r.schritt_lernen()
assert protokoll.zaehle(r.FAMILIE) == 20 and [x["name"] for x in gelernt["varianten"]] == [r.name(x) for x in r.ALLE] and geht_nicht(SystemExit, r.schritt_pruefen)
wuerfel = np.random.default_rng(3)


def andere_zukunft(x):
    """Dieselben Kurse bis 2012, danach ganz andere."""
    f = np.exp(np.cumsum(np.where(x.tage >= tag("2013-01-01"), wuerfel.normal(0.001, 0.02, len(x.tage)), 0.0)))
    return Reihe(x.name, x.tage, x.handel * f, x.close * f, x.div, x.info)


assert r.lernen({n: andere_zukunft(x) for n, x in R2.items()}) == gelernt                                                                      # Lernen kennt nur die Zeit bis 2012
protokoll.speichere(r.FAMILIE, "lernen", gelernt)
r.pruefen = lambda *a, sag: pruefen(*a, 120, stumm)
D = r.schritt_pruefen()
assert D["besser_als_a"] and all(D["bedingungen"].values()) and D["proben"]["gesamt"]["Kandidat"] == [1 / 121] * 3 and D["offene_spur"], D["bedingungen"]
k, e, bb2 = D["varianten"][0], D["orte"], r.buehnen(R2)
for j, b in enumerate(bb2):                                                                                                                    # schneller und gewohnter Rechner im selben Bericht
    for n, x in (("Kandidat", k), ("immer abgesichert", D["varianten"][20]), ("immer zur Hälfte", D["varianten"][21]), ("A", D["a"])):
        assert all(nah(x["zahlen"][j][m], e[b.name][n][m], 1e-7) for m in ("monat", "dd", "calmar", "orders_jahr")) and nah(x["doppelt"][j], e[b.name][n]["doppelt"]["calmar"], 1e-7), (b.name, n)
lk2, dazu = o2.lk[:, None], [q for q in r.nachbarn(r.KANDIDAT) if q["absicherung"] != r.KANDIDAT["absicherung"]]
schnell, w = r.bedingungen(r.alle_anteile(lk2, o2.zins, r.MIT_A), lk2, bb2, r.alle_anteile(lk2, o2.zins, dazu))                                # die Eichung misst dasselbe wie die echte Prüfung
assert {n: bool(v[0]) for n, v in schnell.items() if n[:5] == "Gate "} == {f"Gate {n}": v for n, v in D["gates"]["gates"].items()} and len(dazu) == 3
assert all(nah(w[m][0, 0], k["werte"][m], 1e-7) for m in r.MASSE) and schnell["Calmar über A"][0] and schnell["auch bei doppelten Kosten"][0] and schnell["Umgebung"][0] == (D["umgebung"] >= 10)
assert D["startmonate"]["zahl"] == 85 and D["startmonate"]["a_ueber_normal"] == vergleich.startmonate(bb2[0].korb, r.A, "2011-01", "2018-01", r.ENDE)["gegen_halten"]
assert all(nah(12 * b.jahre * np.log1p(y["monat"] / 100), np.log(x["stand"]), 1e-7) for b, x, y in zip(bb2[::-1], D["dollar"].values(), D["a"]["zahlen"][::-1]))      # die Zerlegung ergibt wieder A
x = r.dollar_anteil(bb2[0], np.zeros(len(o2.lk)), *pruefung.PRUEFEN)
assert x["gewinn"] == x["schwankung"] == x["punkte_im_monat"] == 0                                                                             # steht der Dollar still, kommt nichts von ihm
assert D["echter_etf"]["tage"] == len(TAGE[(TAGE >= "2018-09-10") & (TAGE <= "2020-12-31")]) - 3 and nah(D["zwei_gleiche"][0]["A in einem ETF"]["calmar"], D["a"]["zahlen"][0]["calmar"])
assert D["aufschlag"]["0.2"][1]["monat"] > k["zahlen"][1]["monat"] > D["aufschlag"]["0.8"][1]["monat"] and D["andere"]["Dollar, Nasdaq"]["p"] == 1 / 121 and D["andere"]["Yen, Nikkei"]["p"] > 0.05
x = pd.Series(r.wette(o2.lk[:, None], zins0, r.alle_anteile(o2.lk[:, None], o2.zins, [r.KANDIDAT])[:, :, 0], start)[:, 0], daten.kalender(o2.tage[start + 1:]))["2013":"2020"]
assert nah(D["trends"]["2013–2020"]["echt"], x.mean() / x.std(ddof=0) * 252 ** 0.5) and nah(D["trends"]["1972–2020"]["echt"], echt_guete) and D["trends"]["1972–2020"]["p"] == 1 / 21
assert geht_nicht(SystemExit, r.schritt_nachtrag)
protokoll.speichere(r.FAMILIE, "pruefen", D)
N, je = r.nutzen(R2, E, 40), r.je_zeitraum(R2, 120, 120)
assert nah(N["echter Dollarkurs"]["kandidat"], k["werte"]["gesamt"], 1e-7) and N["echter Dollarkurs"]["haelfte"] < 0.2 < N["echter Dollarkurs"]["kandidat"] and abs(N["ohne lange Trends"]["kandidat"]) < 0.3
assert nah(je["1972–2020"]["vorsprung"], k["werte"]["gesamt"], 1e-7) and all(nah(je[n]["vorsprung"], v, 1e-7) for n, v in (("1972–2012", k["vorsprung"]["1972–2012"]), ("2013–2020", k["vorsprung"]["2013–2020, ETF"])))
assert je["1972–2020"]["kandidat"] == je["1972–2020"]["beste"] == [1 / 121] * 3                                                              # mit eingebauten Trends ist auch jeder Zeitraum für sich kein Zufall
protokoll.speichere(r.FAMILIE, "nachtrag", dict(nutzen=N, je_zeitraum=je))
zeilen = [x for x in runde11_text.text().splitlines() if x]
trenner = [set(x) == set("|-") for x in zeilen] + [False]
assert sum(trenner) == 18 and all(x.count("|") == y.count("|") or trenner[i + 2] for i, (x, y) in enumerate(zip(zeilen, zeilen[1:])))         # jede Zeile so breit wie ihr Kopf
x = D["a"]["zahlen"]
assert any(z.startswith(f"| **A unverändert** | {runde11_text.mdc(x[0]['monat'], x[0]['dd'], x[0]['calmar'])} | {runde11_text.mdc(x[1]['monat'], x[1]['dd'], x[1]['calmar'])} |") for z in zeilen)
print(f"OK 8: Mit eingebauten langen Trends besteht der Kandidat alles, die Schritte laufen nur in ihrer Reihenfolge, der Bericht zeigt dieselben Zahlen ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 8b Die Bedingungen noch einmal von Hand, auch dort, wo das Ergebnis Nein heißt
assert (r.GRENZE_1, r.GRENZE_2) == (0.05, {"zufall": 0.01, "zusatzprobe": 0.05})                                                               # so waren sie angemeldet
us, abstand = waehrung.zins_us(R2)
bank, wechsel = waehrung._monatsmittel(lies("US_EURODOLLAR_3M")["close"]), waehrung.schatzwechsel(R2)
assert abstand > 0.1 and nah(us["2016-09"], bank["2016-09"]) and all(nah(us[m], wechsel[m] + abstand) for m in ("2016-10", "2020-12"))          # ab Oktober 2016 Schatzwechsel plus Abstand
x, y = (r.dollar_anteil(bb2[0], s * np.linspace(0, -1, len(o2.lk)), *pruefung.PRUEFEN)["punkte_im_monat"] for s in (1, -1))
assert x > 0 > y                                                                                                                                # steigt der Dollar, gewinnt A daran
x, f = D["echter_etf"], np.prod(waehrung.zins_faktor(bb2[0].tage[bb2[0].tage >= tag("2018-09-10")], R2))
assert f < 0.97 and x["echt"]["immer abgesichert"]["monat"] > x["modell"]["immer abgesichert"]["monat"] + 0.05                                   # der künstliche NQSE.DE zahlt keinen Zinsunterschied, das Modell schon
beide = lambda x, y: x[0] > y[0] and x[1] > y[1]
calmar = lambda v: [x["calmar"] for x in v["zahlen"]]


def von_hand(D, null, gestellt=False):
    """Alle Ja und Nein noch einmal, nur aus den Zahlen im Ergebnis, für alle 20 Varianten."""
    a, p = D["a"], lambda x, wert: (1 + int((x >= wert - 1e-9).sum())) / (1 + len(x))
    halten = max(D["orte"][bb[0].name][n]["calmar"] for n in ("Halten", "Halten abgesichert", "Halten halb und halb"))
    assert set(D["gates"]["massstab"]) == {"halten", "mischung", "abgesichert"} and nah(D["gates"]["ziel"], halten)                             # Halten ist das beste von dreien
    beste = [p(null[q]["gesamt"].max(1), max(v["werte"]["gesamt"] for v in D["varianten"][:20])) for q in r.GRENZE_2]
    assert np.allclose(D["proben"]["gesamt"]["beste der 20"][1:], beste)
    for i, v in enumerate(D["varianten"][:20]):
        q = [p(null[n]["gesamt"][:, i], v["werte"]["gesamt"]) for n in r.GRENZE_2]
        assert np.allclose(list(v["probe2"].values()), q) and (gestellt or v["gates"]["calmar"] == (calmar(v)[0] > halten) and v["gates"]["kosten2"] == (v["doppelt"][0] > halten))
        assert list(v["erfuellt"].values()) == [beide(calmar(v), calmar(a)), beide(v["doppelt"], a["doppelt"]), beide(v["gleich_tief"], a["gleich_tief"]), all(v["gates"].values()), v["probe1"] <= 0.05,
                                                q[0] <= 0.01 and q[1] <= 0.05, beste[0] <= 0.01 and beste[1] <= 0.05], (v["name"], v["erfuellt"])
    vorn = sum(beide(calmar(v), calmar(a)) for v in D["varianten"][1:20])
    assert D["umgebung"] == vorn and list(D["bedingungen"].values()) == [*D["varianten"][0]["erfuellt"].values(), vorn >= 10] and D["besser_als_a"] == all(D["bedingungen"].values())


def bericht_von_hand(D):
    """Die Tabelle der acht Bedingungen: richtiges Ja oder Nein, und der Kandidat steht vor A."""
    protokoll.speichere(r.FAMILIE, "pruefen", D)
    zeilen, z = runde11_text.text().splitlines(), runde11_text.z
    i = next(i for i, x in enumerate(zeilen) if x.startswith("| Vorab verlangt"))
    zellen = [[y.strip() for y in x.split("|")[1:-1]] for x in zeilen[i + 2:i + 10]]
    assert [x[2] for x in zellen] == ["ja" if x else "**nein**" for x in D["bedingungen"].values()]
    k, a = D["varianten"][0], D["a"]
    for x, p, q in zip(zellen, (calmar(k), k["doppelt"], k["gleich_tief"]), (calmar(a), a["doppelt"], a["gleich_tief"])):
        assert x[1].removesuffix(" %") == f"{z(p[0])} gegen {z(q[0])} und {z(p[1])} gegen {z(q[1])}"


D0 = pruefen(R, null, {"mass": "gesamt"}, 60, stumm)                            # derselbe Markt ohne lange Trends: hier muss Nein herauskommen
assert not D0["besser_als_a"] and not D0["bedingungen"]["4 Probe 2"]
for x, y in ((D, null2), (D0, null)):
    von_hand(x, y)
    bericht_von_hand(x)
W = [(gewichte(r.KANDIDAT, bb[0].korb), 0.1), (gewichte(r.A, bb[0].korb), 0.1), *((pruefung.fest(bb[0].korb, k), 0.0) for k in ([0], [1], [0, 1]))]
c = np.array([[pruefung.konto(X, bb[0].korb, f"{m}-01", r.ENDE, s)["calmar"] for X, s in W] for m in np.arange(np.datetime64("2011-01", "M"), np.datetime64("2018-02", "M"))])
assert D0["startmonate"] == dict(zahl=85, gate=int((c[:, 0] > c[:, 2:].max(1)).sum()), ueber_a=int((c[:, 0] > c[:, 1]).sum()), a_ueber_normal=int((c[:, 1] > c[:, 2]).sum()), a_ueber_allen=int((c[:, 1] > c[:, 2:].max(1)).sum()))
x = r.startmonate(bb[0].korb, np.linspace(0, 3, len(o.tage))[:, None], np.full(len(o.tage), 6, np.uint8))
assert x["gate"] == 0 and x["ueber_a"] == 85                                    # steigt der Euro ununterbrochen, schlägt halb abgesichert zwar A und oft den normalen ETF, nie aber den abgesicherten
echt_rechne, r.ohne_zukunft, r.zusatzfragen = r.rechne, (lambda R: None), (lambda *a: {})
for vorn in (9, 10):                                                            # gestellte Zahlen: so viele der 19 liegen in beiden Zeiträumen vor A, die anderen nur beim ETF, auch bei gleichem Rücksetzer
    def gestellt(b, h, *x, **y):
        e = echt_rechne(b, h, *x, **y)
        if h.shape[1:] == (1, len(r.ALLE)):
            e["calmar"][0, 1:20] = e["calmar"][0, -1] + np.where((np.arange(19) < vorn) | (b.name[:3] == "ETF"), 0.1, -0.1)
        return e
    r.rechne, tief = gestellt, r.gleich_tief
    r.gleich_tief = lambda b, h, lk, ziel: np.where((np.arange(h.shape[2]) % 20 < vorn) | (b.name[:3] == "ETF"), 9.0, -9.0)
    D1 = pruefen(R, null, {"mass": "gesamt"}, 5, stumm)
    r.rechne, r.gleich_tief = echt_rechne, tief
    assert D1["umgebung"] == vorn and D1["bedingungen"]["5 Umgebung"] == (vorn == 10) and [v["erfuellt"]["1 mehr Rendite bei gleichem Rücksetzer"] for v in D1["varianten"][:20]] == [i < vorn for i in range(20)]
    von_hand(D1, null, True)
print(f"OK 8b: Jedes Ja und jedes Nein stimmt mit der Hand überein, auch wenn nur ein Zeitraum besser ist oder nur 9 der 19 Varianten vorn liegen ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 9 Siegel
assert max(int(x.tage[-1]) for x in waehrung.alle_reihen().values()) <= tag("2020-12-31") and not siegel.offen() and not siegel.pfad(r.FAMILIE).exists()
assert not [m for m in sys.modules if m == "app" or m.startswith("app.")]
print(f"OK 9: Nichts festgeschrieben, das Siegel ist zu ({time.time() - T0:.0f} s)")
