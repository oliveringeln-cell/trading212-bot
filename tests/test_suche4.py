"""Tests für die vierte Runde der Taktik-Suche: Branchen-Rotation auf den French-Daten und mit den Branchen-ETFs.
Die ganze Regel wird aus den Rohdaten von Hand nachgerechnet, mit eigener Zuordnung, eigenen Kosten und eigenem Handelstag. Dazu: veränderte Zukunft
ändert keine frühere Entscheidung, Zufallsproben ziehen alle Branchen gemeinsam, zufällig gewählte Branchen, Siegel.
Künstliche Daten, kein Netzwerk, kein Broker.   Start:  python tests/test_suche4.py"""
import contextlib, io, os, pathlib, re, sys, tempfile, time, types, zipfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
T0 = time.time()
TMP = pathlib.Path(tempfile.mkdtemp())
os.environ["SUCHE_DIR"] = str(TMP / "suche")
os.environ["FORSCHUNG_DIR"] = str(TMP / "forschung")
os.environ["KERZEN_DB"] = str(TMP / "gibt-es-nicht.db")

import numpy as np
import pandas as pd

from sim.suche import bausteine as bs, branchen, daten, eichung4, mutation as mu, protokoll, pruefung, quellen, rechner, runde4, siegel, suche, vergleich, welten, wertung, zufall, zukunft
from sim.suche.daten import Reihe, datum, kalender, tag
from sim.suche.welten import Korb

assert "app.trading212_client" not in sys.modules
J = suche.lade_familie("branchen_rotation")
ALLE = [t for r in J.raeume for t in mu.raster(r)]
A = {**bs.KANDIDAT_A, "schwelle": {"punkte": 10}}
MARKT = "Gesamtmarkt"
# Die Zuordnung aus der Anmeldung, hier noch einmal ausgeschrieben: Wer in branchen.py etwas vertauscht, fällt auf
ZUORDNUNG = {"Technik": (["BusEq"], "XLK", "QDVE.DE", "2016-10-01"), "Gesundheit": (["Hlth"], "XLV", "QDVG.DE", "2017-01-01"), "Finanzen": (["Money"], "XLF", "QDVH.DE", "2017-01-01"),
             "Energie": (["Enrgy"], "XLE", "QDVF.DE", "2018-01-01"), "zyklischer Konsum": (["Durbl", "Shops"], "XLY", "QDVK.DE", "2018-10-01"), "Basiskonsum": (["NoDur"], "XLP", "2B7D.DE", "2019-07-01"),
             "Industrie": (["Manuf"], "XLI", "2B7C.DE", "2020-01-01"), "Grundstoffe": (["Chems"], "XLB", "2B7B.DE", "2020-04-01"), "Versorger": (["Utils"], "XLU", "2B7A.DE", "2018-10-01"),
             "Kommunikation": (["Telcm"], "XLC", "IU5C.DE", "2019-10-01")}
NAMEN = list(ZUORDNUNG)
SPALTEN = ["NoDur", "Durbl", "Manuf", "Enrgy", "Chems", "BusEq", "Telcm", "Utils", "Shops", "Hlth", "Money", "Other"]


# ------------------------------------------------------------------ künstliche Rohdaten
def handelstage(von, bis, frei=47):
    """Montag bis Freitag, bis Mai 1952 auch samstags, dazu ein paar Feiertage."""
    t = pd.date_range(von, bis)
    t = t[(t.dayofweek < 5) | ((t.dayofweek == 5) & (t < "1952-06-01"))]
    return t[np.arange(len(t)) % frei != 13]


def franz(seed, schub=0.0006, trend=0.0):
    """Tagesrenditen in % wie bei French. schub: so stark hat jede Branche für sich gute und schlechte Jahre. trend: dasselbe für alle zusammen."""
    r, t = np.random.default_rng(seed), handelstage("1926-07-01", "2023-12-29")
    n = len(t)
    s = 0.009 * np.exp(0.5 * np.sin(np.arange(n) / 400))
    monat = ((t.year - 1926) * 12 + t.month).to_numpy()

    def welle(staerke, spalten):                                            # hält im Mittel rund zehn Monate an
        e, x = r.normal(size=(monat.max() + 1, spalten)), np.zeros((monat.max() + 1, spalten))
        for i in range(1, len(x)):
            x[i] = 0.9 * x[i - 1] + np.sqrt(1 - 0.81) * e[i]
        return staerke * x[monat]
    alle = r.normal(0.00035, s) + welle(trend, 1)[:, 0]
    x = alle[:, None] * np.linspace(0.8, 1.2, 12) + r.normal(0, 0.006, (n, 12)) + welle(schub, 12)
    ind = pd.DataFrame(np.round(100 * x, 2), index=t, columns=SPALTEN)
    return ind, pd.DataFrame({"Mkt-RF": np.round(100 * x.mean(1) - 0.01, 2), "SMB": 0.0, "HML": 0.0, "RF": 0.01}, index=t)


FR = franz(1)


def lies_french(name):
    return FR[0 if "Industry" in name else 1].copy()


def kerzen(von, bis, seed, mittel=0.0004, schw=0.011, start=100.0):
    r = np.random.default_rng(seed)
    t = pd.bdate_range(von, bis)
    t = t[r.random(len(t)) > 0.02]
    s = schw * np.exp(0.6 * np.sin(np.arange(len(t)) / 90))
    c = start * np.exp(np.cumsum(r.normal(mittel, s)))
    o = np.concatenate([[start], c[:-1]]) * np.exp(r.normal(0, s / 3))
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c), low=np.minimum(o, c), close=c, adj=c, volume=1.0), index=t)


ENDE = "2023-12-29"


def roh(symbol):
    nr = sum(ord(x) * 31 ** i for i, x in enumerate(symbol)) % 100000
    if symbol.startswith("branchen/"):
        return branchen_etf(symbol.split("/")[1], nr)
    if symbol in ("^IRX", "^TNX"):
        t = pd.bdate_range("1980-01-01", ENDE)
        return pd.DataFrame(dict(close=4 + 2 * np.sin(np.arange(len(t)) / 700)), index=t)
    if symbol == "FRED_GELDMARKT_DE":
        t = pd.date_range("1980-01-01", ENDE, freq="MS")
        return pd.DataFrame(dict(close=3 + np.sin(np.arange(len(t)) / 40)), index=t)
    if symbol in ("BBK_USDDEM", "BBK_EURUSD", "BBK_GOLDDEM"):
        von, bis, start = {"BBK_USDDEM": ("1965-01-04", "1998-12-30", 2.0), "BBK_EURUSD": ("1999-01-04", ENDE, 1.15), "BBK_GOLDDEM": ("1980-01-01", "1998-12-30", 20000.0)}[symbol]
        return kerzen(von, bis, nr, 0, 0.005, start)[["close"]]
    if symbol == "^SP500TR":
        d = roh("^GSPC")
        d["close"] *= np.exp(0.02 / 252 * np.arange(len(d)))
        return d[d.index >= "1988-01-04"]
    if symbol == "^IXIC":
        d = kerzen("1972-01-03", ENDE, nr)
        return pd.concat([d[d.index != "1985-10-01"], kerzen("1985-10-01", "1985-10-01", 2)]).sort_index()
    if symbol == "^NDX":
        return kerzen("1985-10-01", ENDE, 3, 0.0006, 0.015)
    von = "1972-01-03" if symbol in ("^GSPC", "^GDAXI") else "2010-10-01" if ".DE" in symbol or ".PA" in symbol else "2000-08-30" if symbol == "GC=F" else "1990-01-02"
    return kerzen(von, ENDE, nr)


def branchen_etf(symbol, nr):
    """US-ETF: folgt der French-Branche, mit Ausschüttung alle 63 Tage. Xetra-ETF: derselbe Wert in Euro, vor dem Umschalttag oft ohne Umsatz."""
    name, x = next((n, x) for n, x in ZUORDNUNG.items() if symbol in x[1:3])
    r = np.random.default_rng(nr)
    kurs = 40 * (1 + FR[0][x[0]].mean(axis=1) / 100).cumprod()
    kurs = kurs / kurs.iloc[-6500]
    if symbol == x[1]:
        d = kurs[kurs.index >= ("2018-06-19" if symbol == "XLC" else "1998-12-22")]
        c = 40 * d.to_numpy() * np.exp(np.cumsum(r.normal(0, 0.001, len(d))))
        aus = np.where(np.arange(len(d)) % 63 == 62, 0.005, 0.0)                              # Kurs fällt um die Ausschüttung, der bereinigte nicht
        roher = c * np.cumprod(1 - aus)
        o = np.concatenate([c[:1], c[:-1]]) * np.exp(r.normal(0, 0.004, len(d))) * np.cumprod(1 - aus)
        return pd.DataFrame(dict(open=o, high=roher, low=roher, close=roher, adj=c * 0.7, volume=1e6), index=d.index)
    t = handelstage("2015-11-20", ENDE, 53)
    fx = 1 / roh("BBK_EURUSD")["close"]
    c = (8 * kurs.reindex(t, method="ffill") * fx.reindex(t, method="ffill")).to_numpy() * np.exp(r.normal(0, 0.002, len(t)))
    o = np.concatenate([c[:1], c[:-1]]) * np.exp(r.normal(0, 0.004, len(t)))
    umsatz = np.where((t < x[3]) & (r.random(len(t)) < 0.3), 0.0, 1000.0)
    c = np.where(umsatz == 0, np.concatenate([c[:1], c[:-1]]), c)                             # ohne Umsatz steht der alte Kurs da
    return pd.DataFrame(dict(open=np.where(umsatz == 0, c, o), high=c, low=c, close=c, adj=c, volume=umsatz), index=t)


quellen.lies_forschung, echtes_lies_french, quellen.lies_french = roh, quellen.lies_french, lies_french
R = daten.reihen()
X = branchen.dazu(R)
print(f"künstliche Daten fertig ({time.time() - T0:.0f} s)")


# ------------------------------------------------------------------ 1 French-Datei lesen
KOPF = ["This file was created using the 202610 CRSP database.", "It contains value- and equal-weighted returns for 12 industry portfolios.", "", "Missing data are indicated by -99.99 or -999.", "", ""]
def zeilen(d):
    return ["," + ",".join(d.columns)] + [f"{t:%Y%m%d}, " + ", ".join(f"{x:7.2f}" for x in z) for t, z in zip(d.index, d.to_numpy())]


def zippe(name, text):
    p = TMP / "forschung" / "french" / "zip" / f"{name}_CSV.zip"
    p.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(p, "w") as f:
        f.writestr(name + ".csv", "\r\n".join(text))


klein = FR[0].iloc[:300].copy()
klein.iloc[7, 3], klein.iloc[9, 5] = -99.99, -999
wert, gleich = "  Average Value Weighted Returns -- Daily", "  Average Equal Weighted Returns -- Daily"
zippe("12_Industry_Portfolios_daily", KOPF + [wert, *zeilen(klein), "", "", gleich, *zeilen(klein + 50), "", "Copyright"])
x = echtes_lies_french("12_Industry_Portfolios_daily")
assert x.shape == (300, 12) and list(x.columns) == SPALTEN and x.index.equals(klein.index) and np.allclose(x, klein.where(klein > -99), equal_nan=True) and x.isna().sum().sum() == 2
zippe("F-F_Research_Data_Factors_daily", KOPF[:1] + [""] + zeilen(FR[1].iloc[:300]) + ["", "Copyright"])
assert np.allclose(echtes_lies_french("F-F_Research_Data_Factors_daily"), FR[1].iloc[:300])


def geht_nicht(fehler, f, *a, **k):
    try:
        f(*a, **k)
    except fehler:
        return True
    return False


quellen.lies_french = echtes_lies_french
assert geht_nicht(ValueError, branchen._french, "12_Industry_Portfolios_daily", tag("2020-12-31"))                  # Lücken werden nicht still überbrückt
zippe("12_Industry_Portfolios_daily", KOPF + [gleich, *zeilen(klein), "", "", wert, *zeilen(klein), "", "Copyright"])
assert geht_nicht(ValueError, quellen.lies_french, "12_Industry_Portfolios_daily")
quellen.lies_french = lies_french
print("OK 1: Aus der French-Datei kommt nur die nach Börsenwert gewichtete Tabelle, fehlende Werte fallen auf")

# ------------------------------------------------------------------ 2 Zuordnung
assert {n: (list(b.french), b.us, b.xetra, b.ab) for n, b in branchen.BRANCHEN.items()} == ZUORDNUNG and "Other" not in {s for b in branchen.BRANCHEN.values() for s in b.french}
for symbol, wer in [(s, [n for n in NAMEN if s in ZUORDNUNG[n][0]]) for s in SPALTEN]:
    echt, FR = FR, (FR[0].copy(), FR[1])
    FR[0].loc["1995-03-01":, symbol] += 0.5
    anders_ = branchen._baue(R, tag("2020-12-31"))
    FR = echt
    bewegt = [n for n in (MARKT, *NAMEN) if not np.array_equal(anders_["french:" + n].close, X["french:" + n].close)]
    assert bewegt == wer, (symbol, bewegt)
for n, (_, us, xetra, ab) in ZUORDNUNG.items():
    for symbol in (us, xetra):
        quellen.lies_forschung = lambda s: roh(s) * (1.5 if s == "branchen/" + symbol else 1.0)
        assert np.array_equal(branchen._etf(us, tag("2020-12-31")).close, X["signal:" + n].close) == (symbol != us)
        neu = branchen.kette(branchen._etf(us, tag("2020-12-31")), branchen._etf(xetra, tag("2020-12-31")), R["eur_je_usd"], ab)
        assert np.allclose(neu.close[1:] / neu.close[:-1], X["etf:" + n].close[1:] / X["etf:" + n].close[:-1], rtol=1e-12)      # anderer Maßstab ändert keine Rendite
    y = X["etf:" + n]
    vor, nach = y.tage < tag(ab), y.tage >= tag(ab)
    assert set(kalender(y.tage[vor])) <= set(roh("branchen/" + us).index) and set(kalender(y.tage[nach])) == set(roh("branchen/" + xetra)[ab:"2020-12-31"].index)
quellen.lies_forschung = roh
print("OK 2: Jede French-Spalte und jeder ETF bewegt genau die Branche aus der Anmeldung, „Other“ keine")

# ------------------------------------------------------------------ 3 Die ganze Regel von Hand, ohne ein Stück vom Werkzeug
def schw(c, n):
    return np.diff(np.log(c[-n - 1:])).std(ddof=1) * np.sqrt(252) * 100


def ziel_von_hand(p, t, sig):
    """Zielanteile am Handelstag t. Bekannt sind nur Schlusskurse vor t."""
    vor = {n: s.to_numpy()[:s.index.searchsorted(t)] for n, s in sig.items()}
    rendite = {}
    for n in NAMEN:
        c = vor[n]
        if len(c) > 21 * max(p["monate"]) and (p["filter"] != "branche" or len(c) >= 200 and c[-1] > c[-200:].mean()):
            rendite[n] = np.mean([c[-1] / c[-1 - 21 * m] - 1 for m in p["monate"]])
    beste = sorted(rendite, key=rendite.get, reverse=True)[:p["anzahl"]]
    kehr = {n: 1 / schw(vor[n], 63) if p["gewichtung"] == "risiko" else 1.0 for n in beste}
    g = {n: x / sum(kehr.values()) * len(beste) / p["anzahl"] for n, x in kehr.items()}
    if p["bremse"] == "an":
        g = {n: x * min(1, 20 / schw(vor[n], 20)) for n, x in g.items()}
    if p["filter"] == "markt":
        g = {n: x * sum(vor[MARKT][-1] > vor[MARKT][-k:].mean() for k in (50, 150, 200)) / 3 for n, x in g.items()}
    return g


def depot_von_hand(p, handel, schluss, sig, von, bis, gebuehr=0.0005):
    """Depot mit Stückzahlen: Am ersten Handelstag des Monats wird zu dessen Handelskurs umgeschichtet, sonst nie. Jeder Kauf und jeder Verkauf kostet
    0,05 %. Weniger als 5 Punkte Abstand bleiben liegen, außer eine Branche muss ganz raus."""
    T, H, C = schluss.index, handel[NAMEN].to_numpy(), schluss[NAMEN].to_numpy()
    bar, stueck, E = 1.0, np.zeros(10), []
    for i in range(T.searchsorted(pd.Timestamp(von)), T.searchsorted(pd.Timestamp(bis), side="right")):
        if T[i].month != T[i - 1].month:
            z = ziel_von_hand(p, T[i], sig)
            z = np.array([z.get(n, 0.0) for n in NAMEN])
            wert = np.where(stueck > 0, stueck * H[i], 0.0)
            konto = bar + wert.sum()
            weg = z * konto - wert
            for k in range(10):
                if weg[k] < 0 and (z[k] == 0 or -weg[k] > 0.05 * konto):
                    bar += -weg[k] * (1 - gebuehr)
                    stueck[k] = z[k] * konto / H[i, k] if z[k] else 0.0
            kauf = [k for k in range(10) if weg[k] > 0.05 * konto]
            teil = min(1.0, bar / (sum(weg[k] for k in kauf) * (1 + gebuehr))) if kauf else 1.0
            for k in kauf:
                stueck[k] += weg[k] * teil / H[i, k]
                bar -= weg[k] * teil * (1 + gebuehr)
        E.append(bar + np.where(stueck > 0, stueck * C[i], 0.0).sum())
    return np.array(E)


def euro_je_dollar(tage):
    x = pd.concat([roh("BBK_USDDEM")["close"] / 1.95583, 1 / roh("BBK_EURUSD")["close"]])["1971":]      # vorher galt ein fester Kurs: alles in Dollar
    return x.reindex(x.index.union(tage)).ffill().bfill().reindex(tage)


def french_von_hand():
    r = pd.DataFrame({n: FR[0][x[0]].mean(axis=1) for n, x in ZUORDNUNG.items()}).assign(**{MARKT: FR[1]["Mkt-RF"] + FR[1]["RF"]})
    k = pd.concat([pd.DataFrame(1.0, index=[pd.Timestamp("1926-06-30")], columns=r.columns), (1 + r / 100).cumprod()])
    k = k[k.index.dayofweek < 5][:"2020-12-31"]                             # der Samstag steckt im nächsten Montag
    return k.mul(euro_je_dollar(k.index), axis=0), {n: k[n] for n in k}


def frisch(d):
    """Handelskurs: die Eröffnung, außer sie ist genau der alte Kurs, dann der Schluss."""
    return d["open"].where((d["open"] / d["close"].shift(1) - 1).abs() > 1e-6, d["close"])


def etf_von_hand():
    handel, schluss, sig = {}, {}, {MARKT: roh("^SP500TR")["close"]}
    for n, (_, us, xetra, ab) in ZUORDNUNG.items():
        a, b = roh("branchen/" + us)[:"2020-12-31"], roh("branchen/" + xetra)[:"2020-12-31"]
        fx, sig[n] = euro_je_dollar(a.index), a["adj"]
        o, c = frisch(a) * a["adj"] / a["close"] * fx, a["adj"] * fx
        naht = [t for t in a.index[a.index < ab] if t in b.index][-1]
        g = c[naht] / b["close"][naht]
        handel[n], schluss[n] = pd.concat([o[:naht], frisch(b)[ab:] * g]), pd.concat([c[:naht], b["close"][ab:] * g])
    T = roh("SXR8.DE")["2010-11-02":"2020-12-31"].index
    for c in schluss.values():
        T = T[T.isin(c.index) | (T < c.index[0])]                           # gehandelt wird nur, wenn alle Börsen offen sind
    return pd.DataFrame(handel).reindex(T), pd.DataFrame(schluss).reindex(T), sig


HAND = {"French": (french_von_hand()[0], *french_von_hand()), "ETF": etf_von_hand()}
KORB = {"French": J.welten(R)[0], "ETF": J.handel(R)}
assert KORB["French"].welt.tage[KORB["French"].welt.start] == tag("1927-07-01") and KORB["ETF"].kern == 0 and not KORB["French"].aktiv[0]
for wo, zeiten in (("French", [("1927-07-01", "1942-12-31"), ("1967-01-01", "1975-12-31")]), ("ETF", [("2013-01-01", "2020-12-31")])):
    w, (handel, schluss, sig) = KORB[wo].welt, HAND[wo]
    assert np.array_equal(kalender(w.tage)[w.tage >= tag("2013-01-01")], schluss.index[schluss.index >= "2013-01-01"])
    for von, bis in zeiten:
        for t in ALLE:
            k = pruefung.konto(bs.gewichte(t, KORB[wo]), KORB[wo], von, bis, bs.schwelle(t))
            assert np.allclose(k["_konto"], depot_von_hand(t["branchen"], handel, schluss, sig, von, bis), rtol=1e-9), (wo, von, t)
        assert abs(k["_konto"][-1] - 1) > 0.1
t = ALLE[30]
k = [pruefung.konto(bs.gewichte(t, KORB["ETF"]), KORB["ETF"], *pruefung.PRUEFEN, 0.05, kosten)["_konto"] for kosten in (0.1, 0.2)]
g = pruefung.gates(J, t, KORB["ETF"], *pruefung.PRUEFEN)
for x, name, gebuehr in ((k[0], "ergebnis", 0.0005), (k[1], "doppelte_kosten", 0.001)):
    y = depot_von_hand(t["branchen"], *HAND["ETF"], *pruefung.PRUEFEN, gebuehr)
    jahre = (HAND["ETF"][1].index[-1] - HAND["ETF"][1]["2013":].index[0]).days / 365.25
    e = np.concatenate([[1.0], y])
    assert np.allclose(x, y, rtol=1e-9) and abs(g[name]["calmar"] - (y[-1] ** (1 / jahre) - 1) / (1 - e / np.maximum.accumulate(e)).max()) < 1e-9
print(f"OK 3: Alle 90 Varianten gleich der Rechnung von Hand, auf den French-Daten und mit ETFs, einfache und doppelte Kosten ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 4 Veränderte Zukunft ändert keine frühere Entscheidung
def andere_zukunft(stichtag, seed=9):
    """Alle Rohdaten ab dem Stichtag durcheinander, er selbst eingeschlossen: French, Branchen-ETFs, S&P 500, Dollar."""
    r, fr = np.random.default_rng(seed), []
    for d in FR:
        d = d.copy()
        d.loc[stichtag:] += r.normal(0, 3, d.loc[stichtag:].shape)
        fr.append(d)

    def anders(symbol):
        d = roh(symbol).copy()
        ab = d.index.searchsorted(pd.Timestamp(stichtag))
        d.iloc[ab:] = d.iloc[ab:].to_numpy() * np.exp(r.normal(0, 0.3, (len(d) - ab, 1)))
        return d
    quellen.lies_forschung, quellen.lies_french = anders, lambda name: fr[0 if "Industry" in name else 1].copy()
    branchen._CACHE.clear()
    try:
        return branchen.dazu(daten._baue(anders, tag("2020-12-31")))
    finally:
        quellen.lies_forschung, quellen.lies_french = roh, lies_french
        branchen._CACHE.clear()


def entscheidungen(Y):
    return {wo: (k.welt.tage, [bs.gewichte(t, k) for t in ALLE]) for wo, k in (("French", J.welten(Y)[0]), ("ETF", J.handel(Y)))}


def unterschiede(stichtag, echt):
    """Je Welt: Wie viele der 90 Varianten entscheiden bis einschließlich Stichtag anders, wie viele danach?"""
    out = {}
    for wo, (t1, W1) in entscheidungen(andere_zukunft(stichtag)).items():
        t0, W0 = echt[wo]
        assert np.array_equal(t0, t1)
        d = np.array([~((a == b) | (np.isnan(a) & np.isnan(b))).all(1) for a, b in zip(W0, W1)])
        out[wo] = int(d[:, t0 <= tag(stichtag)].any(1).sum()), int(d[:, t0 > tag(stichtag)].any(1).sum())
    return out


ECHT = entscheidungen(X)
erste = {wo: kalender(k.welt.tage)[branchen.monatstage(k.welt)] for wo, k in KORB.items()}              # Tage, an denen wirklich entschieden wird
for wo, monate in (("French", ("1931-07", "1952-03", "1987-10")), ("ETF", ("2016-02", "2018-10", "2020-04"))):
    for m in monate:
        stichtag = str(erste[wo][erste[wo] >= m + "-01"][0].date())
        u = unterschiede(stichtag, ECHT)
        assert all(x[0] == 0 for x in u.values()) and u[wo][1] >= 80, (stichtag, u)                      # vorher nichts, danach fast alles: Der Test ist nicht blind
ehrlich = branchen.mehrmarkt
def schummeln(*a, **k):
    w = ehrlich(*a, **k)
    w.sig = [(x, np.minimum(karte + 1, len(x) - 1)) for x, karte in w.sig]                               # heimlich schon der Schluss desselben Tages
    return w
branchen.mehrmarkt = schummeln
for wo, m in (("French", "1987-10"), ("ETF", "2018-10")):
    assert unterschiede(str(erste[wo][erste[wo] >= m + "-01"][0].date()), entscheidungen(X))[wo][0] > 40
branchen.mehrmarkt = ehrlich
assert zukunft.pruefe(ALLE, J.welten, R) == [] and zukunft.pruefe(ALLE, lambda Y: [J.handel(Y)], R, stichtage=("2016-02-11", "2018-10-05", "2020-04-20")) == []
print(f"OK 4: Rohdaten ab einem Stichtag verändert: keine Variante entscheidet bis dahin anders. Ein eingebauter Blick voraus fällt auf ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 5 Rechner und Prüfstand: schnell gleich langsam
r = np.random.default_rng(5)
on, idt = np.exp(r.normal(0, 0.01, (900, 4))), np.exp(r.normal(0, 0.01, (900, 4)))
tage = np.unique(np.concatenate([[0], r.integers(1, 900, 60)]))
ziele = r.dirichlet(np.ones(5), (len(tage), 7))[..., :4] * (r.random((len(tage), 7, 4)) > 0.3)
schwellen = np.array([0, 0.02, 0.05, 0.05, 0.1, 0.2, 0.3])
for kosten in (0.0, 0.1, 0.2):
    E, u, v = rechner.lauf_selten(on, idt, tage, ziele, schwellen, kosten)
    W = np.full((900, 1, 7, 4), np.nan)
    W[tage, 0] = ziele
    E2, u2, v2 = rechner.lauf(on[:, None], idt[:, None], W, schwellen, kosten)
    assert np.allclose(E, E2[:, 0], rtol=1e-12) and np.allclose(u, u2[0], rtol=1e-11) and np.array_equal(v, v2[0]) and v.min() > 5
    x = rechner.einfach(on, idt, W[:, 0, 2], schwellen[2], kosten)
    assert np.allclose(E[:, 2], x["konto"], rtol=1e-12) and v[2] == x["verkaeufe"]
flach = np.ones((3, 1))
E = rechner.lauf_selten(flach, flach, np.array([0, 2]), np.array([[[1.0]], [[0.0]]]), 0.05, 0.1)[0][:, 0]
assert np.allclose(E, [1 / 1.0005, 1 / 1.0005, (1 - 0.0005) / 1.0005], rtol=1e-14)                        # einmal rein und raus kostet zusammen 0,1 %
stand, langsam = branchen.Monatsstand(J.welten(R)), wertung.Pruefstand(J.welten(R), branchen.BLOECKE)
assert stand.zellen == langsam.zellen == [("US-Branchen", b) for b in [(1927, 1932)] + [(j, j + 4) for j in range(1933, 2009, 5)] + [(2013, 2016), (2017, 2020)]] and stand.lernen.sum() == 17
assert np.allclose(stand.zellwerte(ALLE), langsam.zellwerte(ALLE), rtol=1e-9, atol=1e-9)
assert geht_nicht(ValueError, stand.zellwerte, [{**ALLE[0], "takt": {"takt": "woche"}}])
h = pruefung.fest(KORB["French"], bs.nutzt(ALLE[0], KORB["French"]))
assert np.allclose(h, rechner.halten_gewichte(KORB["French"]), equal_nan=True) and np.allclose(np.nansum(h, axis=1)[~np.isnan(h[:, 0])], 1) and np.nanmax(h[:, 0]) == 0 and np.isclose(h[0, 1:], 0.1).all()
assert bs.nutzt(ALLE[0], KORB["ETF"]) == list(range(1, 11)) and [bs.zahlen(t) for t in (ALLE[0], ALLE[7], ALLE[39], ALLE[72])] == [5, 10, 12, 4]
print(f"OK 5: Schneller Rechner und schneller Prüfstand gleich den langsamen, eine Rundreise kostet 0,1 %, Halten heißt alle zehn gleich ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 6 Zufallsmärkte: alle Branchen aus denselben Stücken
REIHEN = ["french:" + n for n in (MARKT, *NAMEN)]
def tafel(Z):
    return pd.DataFrame({n: pd.Series(np.diff(np.log(Z[n].close)), index=kalender(Z[n].tage[1:])) for n in REIHEN})


def nachlauf(Z, luecke=0):
    """Gleichlauf zwischen der Stärke über 126 Tage und dem nächsten Monat, quer über die Branchen, im Mittel über alle Monate. luecke: Tage dazwischen."""
    k = tafel(Z)[REIHEN[1:]].cumsum()
    a, b = (k.shift(luecke) - k.shift(luecke + 126)).iloc[126 + luecke:-21:21], (k.shift(-21) - k).iloc[126 + luecke:-21:21]
    return a.corrwith(b, axis=1).mean()


for art in ("zufall", "zusatzprobe"):
    Q = J.quelle(R, art)
    Z, Z2, Z3 = (Q.mische(np.random.default_rng(s)) for s in (3, 3, 4))
    a, b = tafel(X), tafel(Z)
    assert all(np.array_equal(Z[n].close, Z2[n].close) and not np.array_equal(Z[n].close[-500:], Z3[n].close[-500:]) for n in REIHEN + ["french:Dollarkurs"])
    assert set(Z) == set(X) and all(np.array_equal(Z[n].close, X[n].close) for n in Z if n not in REIHEN + ["french:Dollarkurs"]) and all(Z[n].tage[-1] <= tag("2020-12-31") for n in REIHEN)
    # Zusammenhang der Branchen: mit 12-Wochen-Stücken fast genau gleich, mit Streckung wandert er etwas, weil jede Branche ihre eigene Schwankung behält
    assert np.allclose(a.mean(), b.mean(), atol=1e-12) and np.abs(a.corr() - b.corr()).to_numpy().max() < (0.1 if art == "zufall" else 0.02) and np.allclose(a.std(), b.std(), rtol=0.05)
    q = Q.ziehe(np.random.default_rng(3))
    wege = {n: Q.weg(n, q) for n in REIHEN + ["french:Dollarkurs"]}
    for n, (t, idx, *_) in wege.items():                                    # jeder Zufallstag kommt bei allen Branchen und beim Dollar vom selben echten Tag
        _, i, j = np.intersect1d(wege[REIHEN[0]][0], t, return_indices=True)
        assert np.array_equal(Q.x[REIHEN[0]]["tage"][wege[REIHEN[0]][1][i]], Q.x[n]["tage"][idx[j]]) and len(i) > 12000
    y = [Q.mische(np.random.default_rng(s)) for s in range(8)]              # Das Momentum ist weg. 12-Wochen-Stücke lassen einen Rest stehen, der kürzer ist als ein Stück
    assert min(nachlauf(X), nachlauf(X, 63)) > 0.15 and abs(np.mean([nachlauf(z) for z in y])) < (0.03 if art == "zufall" else 0.1) and abs(np.mean([nachlauf(z, 63) for z in y])) < 0.03, art
    e = suche.durchlauf(J, Z, None)
    assert e["varianten"] == 90 and np.isfinite(e["statistik"])
echt = FR
FR = (pd.DataFrame({s: FR[0]["Money"] for s in SPALTEN}), pd.DataFrame({"Mkt-RF": FR[0]["Money"] - 0.01, "RF": 0.01}))
gleiche = branchen._baue(R, tag("2020-12-31"))
FR = echt
for art in ("zufall", "zusatzprobe"):                                      # bewegen sich alle gleich, bleiben sie auch im Zufallsmarkt gleich
    Z = J.quelle({**R, **gleiche}, art).mische(np.random.default_rng(1))
    assert all(np.allclose(Z[n].close, Z[REIHEN[0]].close, rtol=1e-9) for n in REIHEN)
assert [zufall.NUMMER[a] for a in zufall.ART] == [0, 1, 2, 3] and len(set(zufall.NUMMER.values())) == 6      # alte Familien ziehen dieselben Zufallsmärkte wie bisher
print(f"OK 6: Zufallsmärkte ziehen für alle Branchen und den Dollar dieselben Tage, Zusammenhang und Mittelwert bleiben, das Momentum ist weg ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 7 Dritte Probe: zufällig gewählte statt der stärksten Branchen
korb = J.welten(R)[0]
i = branchen.monatstage(korb.welt)
for t in ALLE[::7]:
    gut, W = branchen.auswahl(t["branchen"], korb, i)
    Z = branchen.losen(gut, W, 40, np.random.default_rng(1))
    assert np.allclose(np.sort(Z, axis=2), np.sort(W, axis=1)[:, None]) and not (Z[:, :, :] > 0)[~np.broadcast_to(gut[:, None], Z.shape)].any() and not Z[:, :, 0].any()
    voll = gut.sum(1) == 10
    if voll.any() and t["branchen"]["gewichtung"] == "gleich" and t["branchen"]["bremse"] == "aus" and t["branchen"]["filter"] != "markt":
        assert np.allclose((Z[voll][:, :, 1:] > 0).mean((0, 1)), t["branchen"]["anzahl"] / 10, atol=0.03)     # jede Branche gleich oft
    x = J.wahl(t, R, 100)
    y = [branchen.Monatsstand([korb], kosten).wert(wertung.Pruefstand([korb], branchen.BLOECKE, kosten).zellwerte([t]), [t], nur_lernen=False)[0] for kosten in (0.1, 0.0)]
    assert np.allclose([f["echt"] for f in x["fassungen"].values()], y, atol=1e-9) and x["p"] == max(f["p"] for f in x["fassungen"].values()) and x["n"] == 100
x = J.wahl(ALLE[72], R, 1000)
assert x["p"] < 0.01 and J.wahl(ALLE[72], R, 1000) == x                     # eingebautes Momentum wird erkannt, gleiche Saat = gleiches Ergebnis
p, echt = {"mit Kosten": [], "ohne Kosten": []}, FR
for seed in range(20, 36):                                                 # ein Markt mit Trend, aber ohne Momentum zwischen den Branchen: Der Filter hilft, die Auswahl nicht
    FR = franz(seed, 0.0, 0.0008)
    k = J.welten({**R, **branchen._baue(R, tag("2020-12-31"))})[0]
    for a, y in branchen.zufallswahl(ALLE[4], k, 199, seed)["fassungen"].items():
        p[a].append(y["p"])
FR = echt
assert 0.35 < np.mean(p["ohne Kosten"]) < 0.65 and np.mean(p["mit Kosten"]) < np.mean(p["ohne Kosten"]) and np.mean(np.array(p["ohne Kosten"]) <= 0.05) <= 0.2, p
Z = branchen.LosQuelle(X)
Z, Z2 = Z.mische(np.random.default_rng(1)), Z.mische(np.random.default_rng(2))
a, b, c = (branchen.staerke(J.welten(q)[0].welt, (6,)) for q in (Z, Z2, X))
assert Z["french:Technik"] is X["french:Technik"] and not np.allclose(a, b) and a.min() >= 0 and a.max() <= 1 and np.nanmin(c) < 0
e = suche.durchlauf(J, Z, None)
assert e["statistik"] < suche.durchlauf(J, R, None)["statistik"] - 3
print(f"OK 7: Zufällig gewählte Branchen haben dieselben Tage und denselben Einsatz. Momentum wird erkannt, ein Trend ohne Momentum besteht nicht "
      f"(p im Mittel {np.mean(p['ohne Kosten']):.2f}) ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 8 Eichung: Die erfundene Rotation weiß genau so viel, wie sie soll
w = KORB["French"].welt
i, kommt = eichung4.kommender_monat(w)
c = HAND["French"][1][NAMEN].to_numpy()
assert np.allclose(kommt[:-1, 1:], c[i[1:]] / c[i[:-1]] - 1, rtol=1e-12) and np.isnan(kommt[:, 0]).all() and np.isnan(kommt[-1]).all()
r = eichung4.raenge(np.array([[3.0, np.nan, 1, 2], [5, 5, 5, np.nan]]))
assert np.allclose(r[0], [1.2247449, np.nan, -1.2247449, 0], equal_nan=True)
for stufe in (0.0, 0.1, 0.4, 1.0):
    w.ersatz = eichung4.erfunden(5, stufe)
    w.cache.clear()
    x = eichung4.wissen(w, (6,))
    assert abs(x["mittel"] - 0.97 * stufe) < 0.03 + 0.03 * (stufe == 1) and x["monate"] == 93 * 12 + 6 - 1, (stufe, x)
w.ersatz = None
w.cache.clear()
M = branchen.staerke(w, (6,))[i]
j = np.flatnonzero(i >= w.start)[:-1]
x = eichung4.wissen(w, (6,))
assert abs(x["mittel"] - np.mean([pd.Series(M[q, 1:]).rank().corr(pd.Series(kommt[q, 1:]).rank()) for q in j])) < 1e-9 and x["mittel"] / x["fehler"] > 5
a, b = (eichung4.erfunden(5, 0.0)(KORB[wo].welt, (12,)) for wo in ("French", "ETF"))
t0, t1 = (branchen.monatstage(KORB[wo].welt) for wo in ("French", "ETF"))
assert np.array_equal(a[t0[-90:]], b[t1[-90:]])                             # derselbe Zufall je Monat auf beiden Datenstufen
eichung4.SUCHEN, eichung4.FAELLE = 19, 1
leer = {a: [eichung4.leere_suche((n, a)) for n in range(19)] for a in eichung4.ARTEN}
faelle = [eichung4.ein_fall((0, stufe, leer, 200)) for stufe in (0.0, 0.4)]
assert faelle[0]["p"]["lossuche"] > 0.05 and faelle[1]["p"] == dict(zufall=0.05, zusatzprobe=0.05, lossuche=0.05, zufallswahl=1 / 201) and faelle[1]["wert"] > faelle[0]["wert"] + 5
x = eichung4.tabelle([{**faelle[1], "p": dict(zufall=0.01, zusatzprobe=0.05, zufallswahl=0.05, lossuche=0.04), "gates": 2, "besser": [True, True]},
                      {**faelle[1], "p": dict(zufall=0.011, zusatzprobe=0.05, zufallswahl=0.06, lossuche=0.05), "gates": 0, "besser": [True, False]}])
assert "| 2 | 1 | 1 | 2 | 1 | 1 | 1 | 2 | 1 |" in x and x.split("\n")[2].startswith("| 0,4 | 0,4"), x
protokoll.speichere("alle", "eichung4", dict(leer=leer, faelle=faelle))
print(f"OK 8: Erfundene Rotationen wissen so viel über den nächsten Monat, wie ihre Stufe sagt. Ohne Wissen fallen sie durch, mit viel Wissen bestehen sie ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 9 Ganzer Ablauf über die Befehle, Bericht gegen den Rechner
from sim.suche import __main__ as befehle


def ohne_prozesse(familie, n, art, prozesse, ab=0, melde=None, sichern=None):
    return [zufall._ein_lauf((familie, i, art)) for i in range(ab, ab + n)]


zufall.laeufe = ohne_prozesse
puffer = io.StringIO()
with contextlib.redirect_stdout(puffer):
    assert befehle.main(["suche", J.name]) == 0 and befehle.main(["pruefen", J.name]) == 0
    for schalter in (["--n", "3"], ["--n", "3", "--zusatzprobe"], ["--n", "99", "--zufallswahl"], ["--n", "3", "--lossuche"]):
        assert befehle.main(["zufall", J.name, *schalter]) == 0
    assert befehle.main(["zufall", "trend_schwankung", "--n", "3", "--zufallswahl"]) == 1 and befehle.main(["zufall", J.name, "--n", "3", "--verschiebung"]) == 1
    assert befehle.main(["siegel", "festschreiben", J.name]) == 2 and siegel.lies(J.name) is None
assert "bestanden" in puffer.getvalue() and "nichts zu losen" in puffer.getvalue() and "Abgelehnt" in puffer.getvalue() and protokoll.zaehle(J.name) == 90
zu, pr = protokoll.lade(J.name, "zufall"), protokoll.lade(J.name, "pruefen")
assert set(zu) == {"zufall", "zusatzprobe", "zufallswahl", "lossuche"} and len({x["laeufe"][0]["statistik"] for x in zu.values() if "laeufe" in x}) == 3 and len(zu["zufallswahl"]["fassungen"]["mit Kosten"]["werte"]) == 99
text = runde4.text(J, R)
assert not re.findall(r".*(?:\bnan\b|\binf\b|202[1-9]).*", text), re.findall(r".*(?:\bnan\b|\binf\b|202[1-9]).*", text)
t = bs.aus_json(pr["gewaehlt"])
zz = runde4.zeiten(J, R)
hand = {"2013–2020, echte ETFs": depot_von_hand(t["branchen"], *HAND["ETF"], *pruefung.PRUEFEN), "Juli 1927–2020": depot_von_hand(t["branchen"], *HAND["French"], "1927-07-01", "2020-12-31")}
def kennzahl(e, tage):
    jahre, x = (tage[-1] - tage[0]) / 365.25, np.concatenate([[1.0], e])
    dd = (1 - x / np.maximum.accumulate(x)).max()
    return dict(monat=100 * (e[-1] ** (1 / (12 * jahre)) - 1), dd=-100 * dd, calmar=(e[-1] ** (1 / jahre) - 1) / dd)
for n, e in hand.items():                                                  # die Zahlen im Bericht sind die der Handrechnung
    tage = zz[n].regel.welt.tage[rechner.zeitraum(zz[n].regel.welt.tage, zz[n].von, zz[n].bis)]
    assert runde4._k(kennzahl(e, tage)) in next(z_ for z_ in text.split("\n") if z_.startswith("| Branchen-Rotation |"))
v = runde4.vergleichszeilen(t, zz[runde4.ECHT])
a = pruefung.konto(bs.gewichte(A, welten.handel_einzeln(R, "nasdaq")), welten.handel_einzeln(R, "nasdaq"), *pruefung.PRUEFEN, 0.10)
assert v["A auf dem Nasdaq"]["calmar"] == a["calmar"] and f"| A auf dem Nasdaq | {runde4._k(a)}" in text
sx = roh("SXR8.DE")["2012-12-20":"2020-12-31"]
assert abs(v["Gesamtmarkt halten"]["_konto"][-1] / (sx["close"].iloc[-1] / frisch(sx)["2013":].iloc[0] / 1.0005) - 1) < 1e-9
handel, schluss, _ = HAND["ETF"]
bar, q, e = 1.0, None, []
for d in schluss["2013":].index:                                           # alle Branchen gleich: am ersten Handelstag des Jahres auf gleiche Teile, neue Branche erst beim nächsten Mal
    p = handel.loc[d]
    if q is None or d.year != e[-1][0].year:
        da = [n for n in NAMEN if np.isfinite(schluss[n].shift(1)[d]) and np.isfinite(p[n])]
        alt = q if q is not None else {}
        wert = bar + sum(x * p[n] for n, x in alt.items())
        ziel = {n: wert / len(da) for n in da}
        diff = {n: ziel.get(n, 0) - alt.get(n, 0) * p[n] for n in da}
        bar += sum(-x * (1 - 0.0005) for x in diff.values() if x < 0)
        noetig = sum(x for x in diff.values() if x > 0) * 1.0005
        f = min(1.0, bar / noetig)
        q = {n: alt.get(n, 0) + x / p[n] * (f if x > 0 else 1) for n, x in diff.items()}
        bar -= noetig * f
    e.append((d, bar + sum(x * schluss.at[d, n] for n, x in q.items())))
assert np.allclose(v["alle Branchen gleich halten"]["_konto"], [x[1] for x in e], rtol=1e-9)
ba = runde4.besser_als_a(t, zz)
assert f"Vorab-Regel: {'JA' if all(x[2] for x in ba.values()) else 'NEIN'}" in text and list(ba) == [runde4.ECHT, runde4.EURO] and ba[runde4.ECHT][1] == a["calmar"] and ba[runde4.ECHT][2] == (ba[runde4.ECHT][0] > a["calmar"])
y = runde4.anderer_tag(t, zz[runde4.ECHT])
assert np.allclose(y[0]["_konto"], hand[runde4.ECHT], rtol=1e-9) and all(not np.allclose(y[n]["_konto"], hand[runde4.ECHT]) for n in (5, 10, 15))
y = runde4.ohne_eine(t, zz[runde4.ECHT])
for n in ("Technik", "Finanzen"):                                          # ohne diese Branche: in der Handrechnung bekommt sie nie Kurse
    sig_ohne = {**HAND["ETF"][2], n: HAND["ETF"][2][n].iloc[:0]}
    assert np.allclose(y[n]["_konto"], depot_von_hand(t["branchen"], *HAND["ETF"][:2], sig_ohne, *pruefung.PRUEFEN), rtol=1e-9)
y = runde4.bestand(t, zz[runde4.ECHT].regel, *pruefung.PRUEFEN)
tage = [d for d in erste["ETF"] if d >= pd.Timestamp("2013-01-01")]
ziele = [ziel_von_hand(t["branchen"], d, HAND["ETF"][2]) for d in tage]
assert y["monate"] == len(tage) == 96 and all(abs(y["anteil"][n] - 100 * np.mean([z_.get(n, 0) > 0 for z_ in ziele])) < 1e-9 for n in NAMEN) and abs(y["investiert"] - 100 * np.mean([sum(z_.values()) for z_ in ziele])) < 1e-9
assert abs(y["wechsel"] - sum(len({n for n, x in b.items() if x > 0} - {n for n, x in a_.items() if x > 0}) for a_, b in zip(ziele, ziele[1:])) / 8) < 1e-9
y = runde4.auswahl_je_jahrzehnt(t, zz[runde4.GANZ].regel, n=30)
ohne = depot_von_hand(t["branchen"], *HAND["French"], "1927-07-01", "2020-12-31", 0.0)
assert abs(y[-1]["regel"] - 100 * (ohne[-1] ** (365.25 / (tag("2020-12-31") - tag("1927-06-30"))) - 1)) < 0.01 and [q_["name"] for q_ in y][:2] == ["1927–1939", "1940–1949"] and y[-1]["besser_als"] > 95
y = {q_["name"]: q_ for q_ in runde4.gleichlauf(R)}
assert list(y) == NAMEN and min(q_["gleichlauf"] for q_ in y.values()) > 0.95 and y["Kommunikation"]["ab"] == "2018-06" and y["Technik"]["ab"] == "1998-12"
y = runde4.ohne_koennen(t, R, zu)
alle10 = {"branchen": {**t["branchen"], "anzahl": 10}, "takt": t["takt"], "schwelle": {"punkte": 0}}
zellen = langsam.zellwerte([alle10])[0]
assert abs(y[1]["wert"] - (0.5 * zellen.mean() + 0.5 * np.quantile(zellen, 0.25) - 0.05 * bs.zahlen(t))) < 1e-9 and y[2]["wert"] == 0
for q_ in y[1:]:
    assert all(q_["p"][n] == (1 + sum(x["statistik"] >= q_["wert"] for x in zu[n]["laeufe"])) / 4 for n in ("zufall", "zusatzprobe", "lossuche"))
    assert q_["p"]["zufallswahl, mit Kosten"] == (1 + sum(x >= q_["wert"] for x in zu["zufallswahl"]["fassungen"]["mit Kosten"]["werte"])) / 100
assert y[0]["p"]["zufall"] == zu["zufall"]["p"] and "Könnte eine gute Rotation bestehen" in text and runde4.text(J, R, platz=2).count("Platz 2") == 1
print(f"OK 9: Suche, Gates, alle Proben und der Bericht laufen über die Befehle, die Zahlen im Bericht stimmen mit der Handrechnung überein ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 10 Drei Proben entscheiden, und das Siegel gilt auch für die Branchen
gut = {"zufall": dict(p=0.01, n=1000), "zusatzprobe": dict(p=0.05, n=1000), "zufallswahl": dict(p=0.05, n=1000)}
for name in ("branchen_rotation", "branchen_geteilt"):
    assert all(zufall.urteil(name, gut).values()) and len(zufall.urteil(name, {})) == 3
    for n in gut:
        for schlecht in ({a: x for a, x in gut.items() if a != n}, dict(gut, **{n: dict(p=0.051, n=1000)}), dict(gut, **{n: dict(p=0.001, n=999)})):
            assert not all(zufall.urteil(name, schlecht).values()), (n, schlecht)
assert set(zufall.regel("marktbreite")) == {"zufall", "zusatzprobe", "verschiebung"} and set(zufall.regel("geteiltes_konto")) == {"zufall", "zusatzprobe"} and set(zufall.regel("trend_schwankung")) == {"zufall"}
assert all(x.tage[-1] <= tag("2020-12-31") for x in branchen.dazu(R).values())
bis_heute = daten._baue(roh, tag("2023-12-29"))
assert geht_nicht(siegel.SiegelFehler, branchen.dazu, bis_heute) and geht_nicht(siegel.SiegelFehler, J.handel, bis_heute) and geht_nicht(siegel.SiegelFehler, J.welten, bis_heute)
siegel.ORDNER, siegel._committet = TMP / "siegel", lambda p: True
protokoll.speichere(J.name, "pruefen", {**pr, "bestanden": True})
with contextlib.redirect_stdout(io.StringIO()):
    assert befehle.main(["siegel", "festschreiben", J.name]) == 2           # 3 Suchen reichen nie, auch wenn die Gates bestanden sind
    protokoll.speichere(J.name, "zufall", {n: {**zu[n], **x} for n, x in gut.items()})
    assert befehle.main(["siegel", "festschreiben", J.name]) == 0 and siegel.lies(J.name)["beleg"]["p_zufallswahl"] == 0.05
    quellen.lies_forschung = lambda s: roh(s)[:"2020-12-31"] if s.startswith("branchen/") else roh(s)
    assert befehle.main(["siegel", "öffnen", J.name]) == 2 and siegel.lies(J.name)["geoeffnet"] is None        # erst alle Kurse holen, dann öffnen
    quellen.lies_forschung = roh
    assert befehle.main(["siegel", "öffnen", J.name]) == 0 and befehle.main(["siegel", "öffnen", J.name]) == 2
d = siegel.lies(J.name)["ergebnis"]
assert d["bis"] == "2023-12-29" and d["zukunftsblick"] == "bestanden" and d["gates"]["von"] >= "2021" and geht_nicht(siegel.SiegelFehler, branchen.dazu, bis_heute)      # danach ist wieder zu
text = runde4.text(J, R)
k = welten.handel_einzeln(bis_heute, "nasdaq")
assert "Gates ab 2021 (bis 2023-12-29)" in text and list(d["vergleich"]) == list(v) and d["vergleich"]["Branchen-Rotation"] == d["gates"]["ergebnis"]
assert abs(d["vergleich"]["A auf dem Nasdaq"]["calmar"] - pruefung.konto(bs.gewichte(A, k), k, *pruefung.VERSIEGELT, 0.10)["calmar"]) < 1e-12
print(f"OK 10: Ohne alle drei Proben kein Siegel. Branchen-Zahlen ab 2021 gibt es nur in der einen erlaubten Rechnung ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 11 Branchen-ETFs holen: nur bis Ende 2020, nichts zweimal, Umschalttage nach Regel
abrufe = []
def download(symbole, **k):
    abrufe.append((len(symbole), k.get("start"), k.get("end"), k.get("period")))
    teile = {}
    for s in symbole:
        d = roh("branchen/" + s)
        d = d if k.get("end") is None else d[d.index < k["end"]]
        teile[s] = d.rename(columns=dict(open="Open", high="High", low="Low", close="Close", adj="Adj Close", volume="Volume"))
    return pd.concat(teile, axis=1)
sys.modules["yfinance"] = types.SimpleNamespace(download=download)
quellen.PAUSE_S = 0
quellen.lies_forschung = lambda s: roh(s) if not s.startswith("branchen/") else pd.read_csv(TMP / "forschung" / quellen.dateiname(s), index_col=0, parse_dates=True)
(TMP / "forschung" / "bestand.json").unlink(missing_ok=True)
puffer = io.StringIO()
with contextlib.redirect_stdout(puffer):
    assert branchen.main() == 0
assert sum(x[0] for x in abrufe) == 20 and {x[1:] for x in abrufe} == {("1990-01-01", "2021-01-01", None)} and puffer.getvalue().count(" ok") == 10
assert all(quellen.lies_forschung("branchen/" + s).index[-1] < pd.Timestamp("2021-01-01") for x in ZUORDNUNG.values() for s in x[1:3])
n = len(abrufe)
with contextlib.redirect_stdout(io.StringIO()):
    assert branchen.main() == 0 and len(abrufe) == n
x = pd.bdate_range("2018-01-01", "2020-12-31")
y = pd.Series(1.0, index=x)
assert branchen.umschaltquartal(y, x) == "2018-01-01"
y[(x >= "2019-02-01") & (x < "2019-02-20")] = 0
assert branchen.umschaltquartal(y, x) == "2019-04-01" and branchen.umschaltquartal(y.iloc[300:], x) == "2019-04-01"
y[x >= "2020-11-01"] = 0
assert branchen.umschaltquartal(y, x) is None
quellen.lies_forschung = roh
print("OK 11: Branchen-ETFs werden nur bis Ende 2020 geholt, der Umschalttag folgt allein aus dem Umsatz")

assert "app.trading212_client" not in sys.modules
print(f"\nALLE TESTS DER VIERTEN RUNDE BESTANDEN ({time.time() - T0:.0f} s)")
