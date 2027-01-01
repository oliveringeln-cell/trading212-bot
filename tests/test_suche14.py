"""Tests für Suche 14 (sim/suche/runde14.py): Warte-Regel von Hand, schneller Rechner gegen langsame Schleife und gegen das bisherige Werkzeug, kein Blick in die
Zukunft, Wartezeiten zur falschen Zeit, erfundene Kurse mit und ohne Umkehr, die ganze Suche an künstlichen Märkten, Reihenfolge der Schritte, Siegel bleibt zu.
Künstliche Kurse, kein Netzwerk, keine Datenbank, kein Broker, nichts aus app/.   Start:  python tests/test_suche14.py   (rund eine Minute)"""
import atexit, os, pathlib, shutil, sys, tempfile, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
T0 = time.time()
TMP = pathlib.Path(tempfile.mkdtemp())
atexit.register(shutil.rmtree, TMP, ignore_errors=True)                         # hinterlässt nichts
os.environ["SUCHE_DIR"] = str(TMP / "suche")
os.environ["FORSCHUNG_DIR"] = str(TMP / "gibt-es-nicht")
os.environ["KERZEN_DB"] = str(TMP / "gibt-es-nicht.db")

from types import SimpleNamespace

import numpy as np
import pandas as pd

from sim.suche import branchen, daten, protokoll, pruefung, quellen, rechner, runde10, runde14 as r, siegel, vergleich, zukunft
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

# ------------------------------------------------------------------ 1 Die Regel von Hand
P = lambda **x: dict(dict(seite="VK", n=1, grenze=1.0, tage=2, ende="b"), **x)
assert len(r.VARIANTEN) == 24 and len({str(p) for p in r.VARIANTEN}) == 24 and all(p["ende"] == "b" for p in r.VARIANTEN)
assert {(p["n"], p["grenze"], p["tage"]) for p in r.VARIANTEN} == {(n, g, m) for n in (1, 3) for g in (1.0, 1.5) for m in (2, 4)}
assert np.allclose(r.GLATT.sum(1), 1) and ((r.GLATT > 0).sum(1) == 4).all() and np.allclose(r.GLATT, r.GLATT.T)          # jede Variante und drei Nachbarn
assert not any(r.GLATT[i, j] for i, p in enumerate(r.VARIANTEN) for j, q in enumerate(r.VARIANTEN) if p["seite"] != q["seite"])


def von_hand(soll, mass, regel, schritt=1.0):
    """Anteil nach dem Handel, Tag für Tag, bei unbewegten Kursen (schritt: Kursfaktor je Tag)."""
    T = len(soll)
    z = np.repeat(np.array(mass, float)[:, None, None], len(r.MASSE), 1)
    k = r.kurse("Hand", np.arange(T) + 15000, np.full((T, 1), schritt), np.ones((T, 1)), np.array(soll, float)[:, None], z, np.full((T, 1), 0.01), slice(None))
    return r.rechne(k, [regel], kosten=0.0).anteil[:, :, 0].astype(float).round(6).T.tolist()


voll = [1, 1, 0, 0, 0, 0, 0]
assert von_hand(voll, [0, 0, -2, -2, -2, -2, -2], P()) == [[1, 1, 1, 1, 0, 0, 0], [1, 1, 0, 0, 0, 0, 0]]                   # nach 2 Tagen ist Schluss, A verkauft sofort
assert von_hand(voll, [0, 0, -2, -2, -2, -2, -2], P(tage=4))[0] == [1, 1, 1, 1, 1, 1, 0]
assert von_hand(voll, [0, 0, -2, -0.5, 0.1, 0, 0], P(tage=4))[0] == [1, 1, 1, 1, 0, 0, 0]                                   # (b) wartet bis zur Gegenbewegung
assert von_hand(voll, [0, 0, -2, -0.5, 0.1, 0, 0], P(tage=4, ende="a"))[0] == [1, 1, 1, 0, 0, 0, 0]                         # (a) nur, bis es nicht mehr stark fällt
assert von_hand(voll, [0, 0, -0.9, -2, 0, 0, 0], P())[0] == [1, 1, 0, 0, 0, 0, 0]                                           # kein starker Tag, kein Warten
assert von_hand(voll, [0, 0, -2, -2, -2, 0, 0], P(seite="K"))[0] == [1, 1, 0, 0, 0, 0, 0]                                   # Verkäufe warten hier nicht
assert von_hand(voll, [0, 0, 2, 2, 2, 0, 0], P())[0] == [1, 1, 0, 0, 0, 0, 0]                                               # Verkauf nach einem Anstieg: sofort
assert von_hand([0, 1, 1, 1, 1], [0, 2, 2, 2, 2], P())[0] == [0, 0, 0, 1, 1]                                                 # Kauf nach starkem Anstieg wartet
assert von_hand([0, 1, 1, 1, 1], [0, 2, 2, 2, 2], P(seite="V"))[0] == [0, 1, 1, 1, 1]
assert von_hand([1, 0.5, 1, 1], [0, -2, -1, 0], P(tage=4))[0] == [1, 1, 1, 1]                                                # A will den Verkauf nicht mehr: Die Order entfällt
assert von_hand([1, 0.6, 0.3, 0.3], [0, -2, -2, 1], P(tage=4))[0] == [1, 1, 1, 0.3]                                          # Ziel ändert sich beim Warten: Es gilt das neue
assert von_hand([0.5, 0, 1, 1, 1], [0, -2, 2, 2, 2], P())[0] == [0.5, 0.5, 0.5, 0.5, 1]                                       # Richtung dreht: Das Zählen beginnt neu
assert von_hand([1, 0.95, 0.95], [0, -3, -3], P())[0] == [1, 1, 1]                                                           # unter der Schwelle will auch A nicht handeln
assert von_hand([1, 0, 0, 0], [0, np.nan, np.nan, 0], P())[0] == [1, 0, 0, 0]                                                # noch kein Maß: kein Warten
c = 100 * np.cumprod(1 + np.tile([0.01, -0.01, 0.02, 0.0, -0.015], 60))[:, None]
soll, z, s = r.signale(c, np.arange(len(c)) - 1)
x, t = np.log(c[1:, 0] / c[:-1, 0]), 250                                                                                     # Handelstag 250 kennt den Schluss von Tag 249
assert nah(s[t, 0], x[229:249].std(ddof=1)) and nah(z[t, 0, 0], x[248] / x[229:249].std(ddof=1)) and nah(z[t, 2, 0], x[246:249].sum() / x[229:249].std(ddof=1) / 3 ** 0.5)
print("OK 1: Die Warte-Regel tut in 16 von Hand gerechneten Fällen, was im Bericht steht, 24 Varianten mit je drei Nachbarn")

# ------------------------------------------------------------------ 2 Schneller Rechner gegen eine langsame, anders geschriebene Schleife
rng = np.random.default_rng(3)
T, D = 900, 2
nacht, tags = rng.normal(0, 0.004, (T, D)), rng.standard_t(4, (T, D)) * 0.009 + 0.0003
k = r.kurse("Zufall", np.arange(T) + 10000, np.exp(nacht), np.exp(tags), *r.signale(100 * np.exp(np.cumsum(nacht + tags, 0)), np.arange(T) - 1), slice(300, T))


def langsam(k, d, p, kosten=0.1, h=0.10):
    bar, stueck, kurs, gewartet, wohin, konto, tage = 1.0, 0.0, 1.0, 0, None, [], 0
    for t in range(len(k.on)):
        kurs *= k.on[t, d]
        g = bar + stueck * kurs
        ist, soll, will = stueck * kurs / g, k.soll[t, d], None
        if abs(soll - ist) > h or (soll == 0 and stueck > 0):
            will = "K" if soll > ist else "V"
        handeln = will is not None
        gewartet = gewartet if will == wohin else 0
        if will and p and will in p["seite"] and gewartet < p["tage"]:
            m = k.z[t, r.MASSE.index(p["n"]), d] * (1 if will == "K" else -1)
            if m > (0 if gewartet and p["ende"] == "b" else p["grenze"]):
                handeln, gewartet, wohin, tage = False, gewartet + 1, will, tage + 1
        if handeln:
            b = soll * g - stueck * kurs
            b = b if b < 0 else min(b, bar / (1 + kosten / 200))
            bar -= b + abs(b) * kosten / 200
            stueck = 0.0 if soll == 0 else stueck + b / kurs
        if handeln or will is None:
            gewartet, wohin = 0, None
        kurs *= k.idt[t, d]
        konto.append(bar + stueck * kurs)
    return np.array(konto), tage


beide = r.varianten("a") + r.varianten("b")
y = r.rechne(k, beide, konto=True)
for v, p in enumerate([*beide, None]):
    for d in range(D):
        e, n = langsam(k, d, p)
        assert np.abs(e / y.konto[:, v, d] - 1).max() < 1e-12 and n == y.gewartet[v, d], (v, d)
assert y.gewartet[:-1].min() > 0 and not y.gewartet[-1].any() and nah(float(np.prod(1 + r.ertrag(k, y)[:, 0, 0].astype(float)) / y.konto[-1, 0, 0]), 1, 1e-3)
print("OK 2: Schneller Rechner und langsame Schleife ergeben dieselben Konten (beide Warte-Arten, alle 24 Varianten und A)")

# ------------------------------------------------------------------ künstliche Märkte: Zufallskerzen, auf Wunsch mit Umkehr
UMKEHR = 0.0
SPALTEN = ["NoDur", "Durbl", "Manuf", "Enrgy", "Chems", "BusEq", "Telcm", "Utils", "Shops", "Hlth", "Money", "Other"]
BEGINN = {"^GSPC": "1928-01-03", "^NDX": "1985-10-01", "^IXIC": "1971-02-05", "^N225": "1965-01-05", "^GDAXI": "1987-12-30", "^FTSE": "1984-01-03", "^HSI": "1986-12-31",
          "^FCHI": "1990-03-01", "^SSMI": "1990-11-09", "^AEX": "1992-10-12", "BBK_USDDEM": "1965-01-04", "BBK_EURUSD": "1999-01-04", "BBK_GOLDDEM": "1968-06-03"}


def kerzen(von, bis, seed, mittel=0.0004, schw=0.011, start=100.0, markt=True):
    """UMKEHR: So viel von jeder Tagesbewegung holt jeder der drei nächsten Tage zurück."""
    z, t = np.random.default_rng(seed), pd.bdate_range(von, bis)
    t = t[z.random(len(t)) > 0.02]
    s = schw * np.exp(0.5 * np.sin(np.arange(len(t)) / 90))
    x = z.normal(0, s)
    if markt and UMKEHR:
        for i in range(3, len(x)):
            x[i] -= UMKEHR * (x[i - 1] + x[i - 2] + x[i - 3])
    c = start * np.exp(np.cumsum(mittel + x))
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


def reihen(umkehr):
    global UMKEHR
    UMKEHR = umkehr
    daten._CACHE.clear(), branchen._CACHE.clear(), r.vorlage.cache_clear()
    return branchen.dazu(daten.reihen())


assert not (TMP / "gibt-es-nicht").exists()
quellen.lies_forschung, quellen.lies_french = roh, lies_french
R = reihen(0.0)
assert len(r.zehn_maerkte(R)) == 10
alle_zehn, VIER = r.zehn_maerkte, ("nasdaq", "dax", "cac", "aex")
r.zehn_maerkte = lambda R, bis=runde10.ENDE: [o for o in alle_zehn(R, bis) if o.name in VIER]                                # vier Märkte reichen zum Testen, sonst dauert es zu lange
vier, (etf, lang) = r.zehn_maerkte(R), r.pruef_orte(R)
assert all(o.tage[-1] <= tag("2020-12-31") for o in (*vier, etf, lang)) and all(o.tage[-1] <= tag("2012-12-31") for o in r.zehn_maerkte(R, r.LERNEN_BIS)) and etf.tage[0] >= tag("2013-01-01")
print(f"künstliche Märkte fertig ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 3 A wie im bisherigen Werkzeug, kein Blick in die Zukunft
for o in (etf, lang, vier[1]):
    k, von, bis = r.echt(o), daten.datum(o.tage[0]), daten.datum(o.tage[-1])
    assert np.array_equal(k.soll[:, 0], gewichte(r.A, o.korb)[o.s, o.korb.kern]), o.name                                     # dasselbe Soll auf den letzten Bit
    for f in (1, 2):
        x, y = r.rechne(k, r.VARIANTEN[:1], f * rechner.KOSTEN, konto=True), pruefung.konto(gewichte(r.A, o.korb), o.korb, von, bis, schwelle(r.A), f * rechner.KOSTEN)
        z = r.kennzahlen(k, x, -1)
        assert np.abs(x.konto[:, -1, 0] / y["_konto"] - 1).max() < 1e-12 and all(nah(z[a], y[a]) for a in ("monat", "dd", "calmar", "jahre_plus", "verkaeufe")), o.name
    assert x.orders[-1, 0] == vergleich.auftraege(gewichte(r.A, o.korb), o.korb, von, bis, 0.10, kosten=0.2)["zahl"]
tor = r.gates(etf, None)
alt = pruefung.gates(SimpleNamespace(kosten=rechner.KOSTEN, halten_alle=False, mischung=False, min_trades=30, nachbarn=lambda t: runde10.nachbarn(t)[:8]), runde10.A_IMMER, etf.korb, *pruefung.PRUEFEN)
assert tor["gates"] == alt["gates"] and tor["bestanden"] == alt["bestanden"] and np.allclose(tor["nachbarn"], [x["calmar"] for x in alt["nachbarn"]]) and nah(tor["nachbar_min"], alt["nachbar_min"])
assert len(r.nachbarn(r.VARIANTEN[0])) == 13 and len(r.nachbarn(r.VARIANTEN[7])) == 14                                       # Maß 1 Tag hat nur einen Nachbarn (2), Maß 3 Tage zwei
bau = lambda x: [o.korb for o in (*r.zehn_maerkte(x), *r.pruef_orte(x)) if o.name != "nasdaq"]
assert r.zukunftsblick(bau, R, ("2002-07-24", "2016-02-11")) == []
ehrlich = r.signale


def schummel(close, karte, **grund):
    """Das Maß „stark gelaufen“ kennt heimlich schon die nächsten 20 Tage."""
    soll, z, s = ehrlich(close, karte, **grund)
    return soll, np.concatenate([z[20:], np.repeat(z[-1:], 20, 0)]), s


r.signale = schummel
assert r.zukunftsblick(lambda x: [r.pruef_orte(x)[0].korb], R, [f"{j}-0{m}-10" for j in range(2013, 2017) for m in (3, 8)])        # fällt auf, sobald am Stichtag eine Order ansteht
r.signale = ehrlich
w = r.echt(etf, 1)
assert np.array_equal(w.soll[1:], r.echt(etf).soll[:-1]) and np.array_equal(w.on, r.echt(etf).on)                            # „einen Tag später“ verschiebt nur die Entscheidung
print(f"OK 3: A und seine Gates wie bisher, keine Variante kennt die Zukunft, ein Schummel-Maß fällt auf ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 4 Welt-Depot und Wartezeiten zur falschen Zeit
maerkte = [r.echt(o) for o in vier]
x = r.messen(maerkte, r.VARIANTEN)
je = [pd.DataFrame(r.ertrag(k, r.rechne(k, r.VARIANTEN))[:, :, 0].astype(float), index=k.tage) for k in maerkte]
alle = np.array(sorted(set().union(*[set(y.index) for y in je])))
depot = sum(y.reindex(alle).fillna(0.0) for y in je).div(sum((alle >= k.tage[0]).astype(int) for k in maerkte), axis=0)
for f, y in enumerate((depot[depot.index < tag("2013-01-01")], depot[depot.index >= tag("2013-01-01")])):
    assert np.allclose(x.depot[f, :, 0], [2100 * (y[v].mean() * y[24].std() / y[v].std() - y[24].mean()) for v in range(24)], atol=1e-4)
    assert np.allclose(r.falsche_zeit(x, np.array([0]), f)[:, 0, 0], x.depot[f, :, 0], atol=1e-3)                            # ohne Verschiebung kommt das Echte heraus
ruhig = depot[(depot.index >= tag("2013-01-01")) & ((depot.index < tag("2020-02-01")) | (depot.index > tag("2020-06-30")))]
assert np.allclose(x.ohne_corona[:, 0], [2100 * (ruhig[v].mean() * ruhig[24].std() / ruhig[v].std() - ruhig[24].mean()) for v in range(24)], atol=1e-4)
von_bis = len(alle) - x.schnitt                                                                                            # eine Verschiebung zu Fuß nachgerechnet, nur der Mittelwert
mehr = np.zeros((von_bis, 4)); weg = np.zeros((von_bis, 4))
for j, m in enumerate(x.teile):
    q = m.i >= x.schnitt
    mehr[m.i[q] - x.schnitt, j], weg[m.i[q] - x.schnitt, j] = m.mehr[q, 20, 0], m.weg[q, 0]
zieh, a = 137, x.summe[x.schnitt:, [20, -1], 0].astype(float)
d = (np.roll(mehr, zieh, 0) * weg).sum(1)
gespart = sum(m.gespart[1][20, 0] for m in x.teile) / von_bis
s = np.sqrt(a[:, 1].var() + 2 * ((d * a[:, 1]).mean() - d.mean() * a[:, 1].mean()) + (a[:, 0] - a[:, 1]).var())
assert nah(r.falsche_zeit(x, np.array([zieh]), 1)[20, 0, 0], 2100 * ((a[:, 1].mean() + d.mean() + gespart) * a[:, 1].std() / s - a[:, 1].mean()), 1e-6)
v = r.verschiebungen(2000)
assert v.shape == (2, 2000) and np.abs(v[0]).min() >= 60 and np.abs(v[0]).max() <= 1000 and (v[0] < 0).any() and v[1].min() >= 60 and v[1].max() <= 1940 and np.array_equal(v, r.verschiebungen(2000))
p = r.proben(x, 50)
g = r.GLATT.dot(x.depot[0, :, 0])
assert p.wahl[0] == g.argmax() and nah(p.beide[0], x.depot[:, g.argmax(), 0].min()) and p.null1.shape == (1, 50) and r.suche(x.depot)[2][0] == p.glatt.max()
w = SimpleNamespace(halb=np.ones((10, 2, 1, 4)), ganz=np.ones((10, 1, 4)))
w.halb[:, 1, 0, 1], w.ganz[:3, 0, 2], w.ganz[:4, 0, 3] = -1, -1, -1
assert r.breit(w, np.zeros(4, int)).tolist() == [True, False, True, False]                                                   # zweite Hälfte schlecht, 7 von 10, 6 von 10
print(f"OK 4: Welt-Depot, Zeitraum ohne Corona und eine Verschiebung von Hand nachgerechnet ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 5 Erfundene Kurse
v = r.vorlage()
los = np.random.default_rng(1).choice([-1.0, 1.0], (len(v.tage), 60))
for m in v.teile[:2]:
    q, ziel = los[np.searchsorted(v.tage, m.tage)], r.je_tag(m.name)
    null, mit = r.erfinden(m, q, 0.0, False), r.erfinden(m, q, 3.0, True)
    echt_weg, erf = np.log(m.close[1:] / m.close[:-1]), np.log(null.close[1:] / null.close[:-1])
    trend = (m.ma + m.mb)[1:, None]
    assert np.median(np.abs(np.abs(erf - trend) - np.abs(echt_weg[:, None] - trend))) < 1e-3                                 # jeder Tag behält seine Größe, nur das Vorzeichen ist gelost
    assert 0.45 < (np.sign(erf - trend) == np.sign(echt_weg[:, None] - trend)).mean() < 0.55
    lauf = SimpleNamespace(on=null.on[m.o.s], idt=null.idt[m.o.s]), SimpleNamespace(on=mit.on[m.o.s], idt=mit.idt[m.o.s])
    nach = m.tage[m.o.s] >= tag(r.BRUCH)
    (vor0, nach0), (vor3, nach3) = (r._gleichlauf(y, nach) for y in lauf)
    assert np.abs(vor0).max() < 0.02 and np.abs(nach0).max() < 0.02                                                          # ohne Umkehr sagen die letzten Tage nichts
    assert np.allclose(nach3, 3 * ziel[1], atol=0.02) and np.allclose(vor3, 3 * ziel[0], atol=0.035)                         # eingepflanzt ist so viel wie verlangt, vor und nach 1999 verschieden
    assert np.allclose(null.close[0], m.close[0]) and np.allclose(np.log(null.on * null.idt)[1:].sum(0), np.log(null.close[-1] / null.close[0]) + m.div[1:].sum())
assert np.allclose(r.je_tag("sp500")[1], [-0.076, *[(5 * -0.141 + 4 * 0.076) / 6] * 3])
gleich = np.ones_like(los[:, :1])                                                                                            # Lose alle +1 und die Umkehr herausgerechnet: fast die echten Kurse
m, (e, n) = r.erfundene_orte(v, gleich, 0.0, False)
e0, n0 = r.echt(etf), r.echt(lang)
assert np.corrcoef(np.log(e.weg[:-1, 0] + 1), np.log(e0.weg[:-1, 0] + 1))[0, 1] > 0.999 and np.corrcoef(np.log(n.weg[:-1, 0] + 1), np.log(n0.weg[:-1, 0] + 1))[0, 1] > 0.999
print(f"OK 5: Erfundene Kurse behalten Größe und Trend, ohne Umkehr ist der Gleichlauf null, mit Umkehr wie verlangt ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 6 Die ganze Suche an künstlichen Märkten, ohne und mit Umkehr
r.PAKET, r.zukunftsblick = 20, lambda *x: []                                                                                 # schon oben geprüft
branchen.BRANCHEN = {"Technik": branchen.BRANCHEN["Technik"]}
null = {k: w for k, w in r.ein_zufall(0).items()}
assert null["depot"].shape == (2, 24, 20) and null["wert1"].shape == null["wert2"].shape == (20,)
nichts = r.lernen(R, null, 40)
assert nichts["probe1"]["Kandidat"]["ohne_umkehr"] > 0.05, nichts["probe1"]                                                 # wo nichts ist, wird nichts gefunden
rng = np.random.default_rng(3)


def andere_zukunft(x):
    """Dieselben Kurse bis 2012, danach ganz andere."""
    f = np.exp(np.cumsum(np.where(x.tage >= tag("2013-01-01"), rng.normal(0.001, 0.02, len(x.tage)), 0.0)))
    return daten.Reihe(x.name, x.tage, x.handel * f, x.close * f, x.div, x.info)


assert r.lernen({k: andere_zukunft(x) for k, x in R.items()}, null, 40) == nichts                                           # die Auswahl kennt nur die Zeit bis 2012
R2 = reihen(0.10)
null2 = {k: w for k, w in r.ein_zufall(0).items()}
fund = r.lernen(R2, null2, 40)
assert fund["probe1"]["Kandidat"] == dict(falsche_zeit=1 / 41, ohne_umkehr=1 / 21) and fund["breit"] and fund["regel"]["seite"] == "VK", (fund["probe1"], fund["regel"])
assert fund["probe1"]["A unverändert"]["ohne_umkehr"] > 0.5 and fund["varianten"][fund["kandidat"]]["umkehr"] > 0.1
ende = r.pruefen(R2, null2, fund, 40)
assert ende["probe2"]["Kandidat"] == dict(falsche_zeit=1 / 41, ohne_umkehr=1 / 21) and ende["bedingungen"]["4 besser als A in beiden Zeiträumen"] and ende["bedingungen"]["5 auch ohne Februar bis Juni 2020"]
assert list(ende["wer"]) == ["Kandidat", "nur Verkäufe", "nur Käufe"] and all(len(ende["orte"][o]) == 5 for o in ende["orte"])                 # dazu je die bis 2012 beste Fassung der anderen Seiten
e, z = ende["orte"]["ETF 2013–2020"], ende["varianten"][fund["kandidat"]]
assert nah(e["Kandidat"]["calmar"], z["calmar"][0]) and nah(e["Kandidat"]["monat"], z["monat"][0]) and nah(e["Kandidat"]["doppelt"]["calmar"], z["calmar_doppelt"][0]) and nah(e["A"]["calmar"], ende["calmar_a"][0])
assert list(ende["probe2"]) == ["Kandidat", "A unverändert", "Halten"] and np.allclose([ende["maerkte"]["Kandidat"][o.name] for o in vier], r.messen([r.echt(o) for o in r.zehn_maerkte(R2)], [fund["regel"]]).neu[:, 0, 0], atol=1e-4)
k = r.echt(vier[0])                                                                                                          # Halten in einem einzigen Markt von Hand
x = r.messen([k], r.VARIANTEN[:1], teile=False)
a = x.summe[:, -1, 0].astype(float)
assert nah(r.halten_im_depot([k], x, slice(0, 900)), 2100 * (k.weg[:900, 0].mean() * a[:900].std() / k.weg[:900, 0].std() - a[:900].mean()), 1e-6)
assert ende["startmonate"]["zahl"] == 85 and ende["startmonate"]["A"]["ueber_a"] == 0 and ende["besser_als_a"] == all(ende["bedingungen"].values())
k = r.echt(r.pruef_orte(R2)[0])
y = r.rechne(k, [fund["regel"]], konto=True)
f = r.faelle(k, y, 0)
assert len(f) == e["Kandidat"]["faelle"] and abs(sum(q["wirkung"] for q in f) - 100 * float((r.ertrag(k, y)[:, 0, 0] - r.ertrag(k, y)[:, 1, 0]).astype(float).sum())) < 2.0       # die Fälle zusammen sind der Unterschied zu A
einzeln = vergleich.startmonate(r.pruef_orte(R2)[0].korb, r.A, "2011-01", "2011-04", "2020-12-31")
zusammen = r.startmonate(r.pruef_orte(R2)[0].korb, {"Kandidat": fund["regel"]}, "2011-01", "2011-04")
assert zusammen["zahl"] == einzeln["zahl"] == 4 and (zusammen["A"]["gate"], zusammen["A"]["doppelt"]) == (einzeln["gate"], einzeln["gate_doppelte_kosten"])
ziel = e["A"]["gleich_tief"]
assert abs(ziel["einsatz"] - 0.5) < 0.01 and abs(ziel["dd"] - runde10.gleich_tief(gewichte(r.A, etf.korb), r.pruef_orte(R2)[0], 0.10, ziel["dd"])["dd"]) < 0.01
assert e["Kandidat"]["schlimmste"][0]["wirkung"] == min(q["wirkung"] for q in f) and {q["wartet"] for q in f} == {"Verkauf", "Kauf"}
print(f"OK 6: Ohne Umkehr fällt die Suche durch (p {nichts['probe1']['Kandidat']['ohne_umkehr']:.2f}), eine eingebaute Umkehr findet sie ({r.name(fund['regel'])}). Ausgewählt wird ohne die Zeit ab 2013 ({time.time() - T0:.0f} s)")
print("   ", ende["bedingungen"])

maerkte = [r.echt(o) for o in r.zehn_maerkte(R2)]                                                                            # Erklärung für den Bericht: was nach einer starken Bewegung geschah
k, H, bar, order = maerkte[0], 0.0, 1.0, []
for t in range(len(k.tage)):
    H *= k.on[t, 0]
    d = k.soll[t, 0] * (bar + H) - H
    order.append(np.sign(d) if abs(d) > 0.1 * (bar + H) or (k.soll[t, 0] == 0 and H > 0) else 0.0)
    if order[-1]:
        d = min(d, bar / 1.0005)
        H, bar = H + d, bar - d - abs(d) * 0.0005
    H *= k.idt[t, 0]
assert np.array_equal(r.orders_von(k), order)
q = (k.tage >= tag("2013-01-01")) & (np.arange(len(k.tage)) < len(k.tage) - 2)
w = np.log1p(k.weg[:-1, 0]) + np.log1p(k.weg[1:, 0])
ja = np.flatnonzero(q & (k.z[:, 0, 0] < -1) & (np.array(order) < 0))
eins = r.danach([k], 1, 1.0)["2013–2020"]
assert eins["Rückgang, A verkauft"][2] in (len(ja), len(ja) + 1) and abs(eins["Rückgang, A verkauft"][0] - 100 * (w[ja].mean() - w[q[:-1]].mean())) < 0.02
mit, ohne = r.danach(maerkte)["2013–2020"], r.ein_vergleich(0)["2013–2020"]
assert mit["Rückgang"][0] > 0.05 and mit["Anstieg"][0] < -0.05 and mit["gleichlauf_usa"] < -0.05                             # die eingebaute Umkehr ist zu sehen
assert ohne["umkehr"].shape == ohne["vorsprung"].shape == (24, 20) and ende["zeiten"]["2013–2020"]["umkehr"][20] > np.quantile(ohne["umkehr"][20], 0.95)

# ------------------------------------------------------------------ 7 Eichung und Reihenfolge der Schritte, Siegel
r.PAKET = 4
x = r.eine_eichung(("doppelt so stark wie seit 1999", 0))
assert set(x) == {"a", "b", "gleichlauf"} and all(x[e]["alles"].shape == (4,) and x[e]["depot"].shape == (4, 2) for e in "ab")
assert all(np.array_equal(x[e]["alles"], np.logical_and.reduce([x[e][b] for b in ("breit", "probe1", "probe2", "besser", "tief", "ohne_corona")])) for e in "ab")
assert r.angemeldet() and all(geht_nicht(SystemExit, f) for f in (r.schritt_zufall, r.schritt_lernen, r.schritt_pruefen))
echte, r.PROTOKOLL = r.PROTOKOLL, TMP / "leer.csv"
r.PROTOKOLL.write_text("datum;wer;familie\n", encoding="utf-8")
assert geht_nicht(SystemExit, r.schritt_eichen)
r.PROTOKOLL = echte
assert max(int(x.tage[-1]) for x in daten.reihen().values()) <= tag("2020-12-31") and not siegel.offen() and not siegel.pfad(r.FAMILIE).exists()      # das Siegel bleibt zu
assert not [m for m in sys.modules if m == "app" or m.startswith("app.")]
print(f"OK 7: Ohne Anmeldung, Eichung, Maßstab und gewählten Kandidaten läuft nichts, das Siegel ist zu ({time.time() - T0:.0f} s)")
