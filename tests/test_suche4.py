"""Tests für die vierte Runde der Taktik-Suche: Branchen-Rotation auf den French-Daten und mit den Branchen-ETFs, allein und im geteilten Konto mit A.
Die ganze Regel wird aus den Rohdaten von Hand nachgerechnet, mit eigener Zuordnung, eigenen Kosten und eigenem Handelstag. Dazu: veränderte Zukunft
ändert keine frühere Entscheidung, Zufallsproben ziehen alle Branchen gemeinsam, zufällig gewählte Branchen, Siegel.
Künstliche Daten, kein Netzwerk, kein Broker.
Start:  python tests/test_suche4.py                 schnelle Fassung, rund anderthalb Minuten: jede Art von Prüfung, aber mit weniger Varianten, Stichtagen und Ziehungen
        python tests/test_suche4.py --gruendlich    volle Fassung, 11 Minuten: alles, dazu die Berichtstexte und die Eichung. Nötig nach Änderungen in sim/suche
Gemessen am 2026-12-30 auf Olivers PC. Muss mit numpy 1.26 und mit numpy 2 grün sein, Mac und PC haben verschiedene Versionen (fallen.md)."""
import contextlib, io, os, pathlib, re, sys, tempfile, time, types, zipfile
from dataclasses import replace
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

from sim.suche import bausteine as bs, branchen, daten, eichung4, geteilt, mutation as mu, protokoll, pruefung, quellen, rechner, runde4, siegel, suche, vergleich, welten, wertung, zufall, zukunft
from sim.suche.daten import Reihe, datum, kalender, tag
from sim.suche.welten import Korb

assert "app.trading212_client" not in sys.modules
siegel.ORDNER, siegel._committet, siegel._auf_github = TMP / "siegel", lambda p: True, lambda p: True      # eigener Ordner: Das echte Siegel im Repo geht die Tests nichts an
J = suche.lade_familie("branchen_rotation")
ALLE = [t for r in J.raeume for t in mu.raster(r)]
TEIL = ALLE if GRUENDLICH else ALLE[::7]                                    # schnell: 13 der 90 Varianten, jeder Wert jeder Einstellung kommt vor
assert all({str(t["branchen"][n]) for t in TEIL} == {str(t["branchen"][n]) for t in ALLE} for n in ALLE[0]["branchen"])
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
    ind = pd.DataFrame(np.round(np.multiply(100, x), 2), index=t, columns=SPALTEN)   # nicht `100 * x`: altes numpy unter Python 3.14 überschriebe x (fallen.md)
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
for symbol, wer in [(s, [n for n in NAMEN if s in ZUORDNUNG[n][0]]) for s in (SPALTEN if GRUENDLICH else ("Durbl", "Money", "Other"))]:      # die übrigen prüft Abschnitt 3 mit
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


def depot_von_hand(p, handel, schluss, sig, von, bis, gebuehr=0.0005, tun=None):
    """Depot mit Stückzahlen: Am ersten Handelstag des Monats wird zu dessen Handelskurs umgeschichtet, sonst nie. Jeder Kauf und jeder Verkauf kostet
    0,05 %. Weniger als 5 Punkte Abstand bleiben liegen, außer eine Branche muss ganz raus. tun: notiert Tag -> {Nummer der Branche: Ziel} für jeden Auftrag."""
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
            if tun is not None:
                tun[T[i]] = {k: z[k] for k in range(10) if abs(weg[k]) > 0.05 * konto or z[k] == 0 and weg[k] < 0}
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
        for t in TEIL:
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
print(f"OK 3: {len(TEIL)} von 90 Varianten gleich der Rechnung von Hand, auf den French-Daten und mit ETFs, einfache und doppelte Kosten ({time.time() - T0:.0f} s)")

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
    return {wo: (k.welt.tage, [bs.gewichte(t, k) for t in TEIL]) for wo, k in (("French", J.welten(Y)[0]), ("ETF", J.handel(Y)))}


def unterschiede(stichtag, echt, was=entscheidungen):
    """Je Welt: Wie viele der Varianten entscheiden bis einschließlich Stichtag anders, wie viele danach?"""
    out = {}
    for wo, (t1, W1) in was(andere_zukunft(stichtag)).items():
        t0, W0 = echt[wo]
        assert np.array_equal(t0, t1)
        d = np.array([~((a == b) | (np.isnan(a) & np.isnan(b))).all(1) for a, b in zip(W0, W1)])
        out[wo] = int(d[:, t0 <= tag(stichtag)].any(1).sum()), int(d[:, t0 > tag(stichtag)].any(1).sum())
    return out


ECHT = entscheidungen(X)
erste = {wo: kalender(k.welt.tage)[branchen.monatstage(k.welt)] for wo, k in KORB.items()}              # Tage, an denen wirklich entschieden wird
stichtage = [(str(erste[wo][erste[wo] >= m + "-01"][0].date()), [wo]) for wo, monate in (("French", ("1931-07", "1952-03", "1987-10")), ("ETF", ("2016-02", "2018-10", "2020-04"))) for m in monate]
beide = str(next(d for d in erste["ETF"] if d >= pd.Timestamp("2018-10-01") and d in erste["French"]).date())           # an diesem Tag entscheiden beide Welten
for stichtag, wer in stichtage if GRUENDLICH else [(beide, list(KORB))]:
    u = unterschiede(stichtag, ECHT)
    assert all(x[0] == 0 for x in u.values()) and all(u[wo][1] >= len(TEIL) * 8 / 9 for wo in wer), (stichtag, u)         # vorher nichts, danach fast alles: Der Test ist nicht blind
ehrlich = branchen.mehrmarkt
def schummeln(*a, **k):
    w = ehrlich(*a, **k)
    w.sig = [(x, np.minimum(karte + 1, len(x) - 1)) for x, karte in w.sig]                               # heimlich schon der Schluss desselben Tages
    return w
branchen.mehrmarkt = schummeln
for stichtag, wer in (stichtage[2], stichtage[4]) if GRUENDLICH else [(beide, list(KORB))]:
    u = unterschiede(stichtag, entscheidungen(X))
    assert all(u[wo][0] > len(TEIL) * 4 / 9 for wo in wer), (stichtag, u)
branchen.mehrmarkt = ehrlich
if GRUENDLICH:                                                              # dazu der übliche Test mit abgeschnittenen Daten. Schnell läuft er in Abschnitt 9 im Befehl `suche` mit
    assert zukunft.pruefe(ALLE, J.welten, R) == [] and zukunft.pruefe(ALLE, lambda Y: [J.handel(Y)], R, stichtage=("2016-02-11", "2018-10-05", "2020-04-20")) == []
print(f"OK 4: Rohdaten ab einem Stichtag verändert: keine Variante entscheidet bis dahin anders. Ein eingebauter Blick voraus fällt auf ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 5 Rechner und Prüfstand: schnell gleich langsam
r, lang = np.random.default_rng(5), 9000                                    # so viele Tage, dass jede Tabelle über 256 KB hat: Erst ab da zeigt sich der numpy-Fehler (fallen.md)
on, idt = np.exp(r.normal(0, 0.01, (lang, 4))), np.exp(r.normal(0, 0.01, (lang, 4)))
tage = np.unique(np.concatenate([[0], r.integers(1, lang, 60)]))
ziele = r.dirichlet(np.ones(5), (len(tage), 7))[..., :4] * (r.random((len(tage), 7, 4)) > 0.3)
schwellen = np.array([0, 0.02, 0.05, 0.05, 0.1, 0.2, 0.3])
for kosten in (0.0, 0.1, 0.2):
    E, u, v = rechner.lauf_selten(on, idt, tage, ziele, schwellen, kosten)
    W = np.full((lang, 1, 7, 4), np.nan)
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
assert np.allclose(stand.zellwerte(TEIL), langsam.zellwerte(TEIL), rtol=1e-9, atol=1e-9)
assert geht_nicht(ValueError, stand.zellwerte, [{**ALLE[0], "takt": {"takt": "woche"}}])
mt = branchen.monatstage(KORB["French"].welt)
for t in TEIL:                                                              # alle Tage auf einmal gerechnet gleich nur die Monatstage: wer zugelassen ist und wie viel er bekommt
    (g1, W1), (g2, W2) = (branchen.auswahl(t["branchen"], KORB["French"], x) for x in (np.arange(KORB["French"].welt.T), mt))
    assert np.array_equal(g1[mt], g2) and np.allclose(W1[mt], W2, rtol=1e-12, atol=0) and (g2.sum(1) > (W2 > 0).sum(1)).any(), t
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
for t in ALLE[::7 if GRUENDLICH else 35]:
    gut, W = branchen.auswahl(t["branchen"], korb, i)
    Z = branchen.losen(gut, W, 40, np.random.default_rng(1))
    assert np.allclose(np.sort(Z, axis=2), np.sort(W, axis=1)[:, None]) and not (Z[:, :, :] > 0)[~np.broadcast_to(gut[:, None], Z.shape)].any() and not Z[:, :, 0].any()
    voll = gut.sum(1) == 10
    if voll.any() and t["branchen"]["gewichtung"] == "gleich" and t["branchen"]["bremse"] == "aus" and t["branchen"]["filter"] != "markt":
        assert np.allclose((Z[voll][:, :, 1:] > 0).mean((0, 1)), t["branchen"]["anzahl"] / 10, atol=0.03)     # jede Branche gleich oft
    x = J.wahl(t, R, 100)
    y = [branchen.Monatsstand([korb], kosten).wert(wertung.Pruefstand([korb], branchen.BLOECKE, kosten).zellwerte([t]), [t], nur_lernen=False)[0] for kosten in (0.1, 0.0)]
    assert np.allclose([f["echt"] for f in x["fassungen"].values()], y, atol=1e-9) and x["p"] == max(f["p"] for f in x["fassungen"].values()) and x["n"] == 100
n = 1000 if GRUENDLICH else 200
x = J.wahl(ALLE[72], R, n)
assert x["p"] < 0.01 and J.wahl(ALLE[72], R, n) == x                        # eingebautes Momentum wird erkannt, gleiche Saat = gleiches Ergebnis
p, echt = {"mit Kosten": [], "ohne Kosten": []}, FR
for seed in range(20, 36 if GRUENDLICH else 24):                           # ein Markt mit Trend, aber ohne Momentum zwischen den Branchen: Der Filter hilft, die Auswahl nicht
    FR = franz(seed, 0.0, 0.0008)
    k = J.welten({**R, **branchen._baue(R, tag("2020-12-31"))})[0]
    for a, y in branchen.zufallswahl(ALLE[4], k, 199, seed)["fassungen"].items():
        p[a].append(y["p"])
FR = echt
spanne = 0.15 if GRUENDLICH else 0.3                                        # vier statt sechzehn Märkte: Das Mittel streut doppelt so stark
assert abs(np.mean(p["ohne Kosten"]) - 0.5) < spanne and np.mean(p["mit Kosten"]) < np.mean(p["ohne Kosten"]) and np.mean(np.array(p["ohne Kosten"]) <= 0.05) <= 0.2, p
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
if GRUENDLICH:                                                              # eine Rotation ohne und eine mit viel Wissen durch alle Proben
    leer = {a: [eichung4.leere_suche((n, a, J.name)) for n in range(19)] for a in eichung4.ARTEN}
    faelle = [eichung4.ein_fall((0, stufe, leer, 200, J.name)) for stufe in (0.0, 0.4)]
    assert faelle[0]["p"]["lossuche"] > 0.05 and faelle[1]["p"] == dict(zufall=0.05, zusatzprobe=0.05, lossuche=0.05, zufallswahl=1 / 201) and faelle[1]["wert"] > faelle[0]["wert"] + 5
    x = eichung4.tabelle([{**faelle[1], "p": dict(zufall=0.01, zusatzprobe=0.05, zufallswahl=0.05, lossuche=0.04), "gates": 2, "besser": [True, True]},
                          {**faelle[1], "p": dict(zufall=0.011, zusatzprobe=0.05, zufallswahl=0.06, lossuche=0.05), "gates": 0, "besser": [True, False]}])
    assert "| 2 | 1 | 1 | 2 | 1 | 1 | 1 | 2 | 1 |" in x and x.split("\n")[2].startswith("| 0,4 | 0,4"), x
    protokoll.speichere("alle", "eichung4", dict(leer=leer, faelle=faelle))
print(f"OK 8: Erfundene Rotationen wissen so viel über den nächsten Monat, wie ihre Stufe sagt{'. Ohne Wissen fallen sie durch, mit viel Wissen bestehen sie' if GRUENDLICH else ''} ({time.time() - T0:.0f} s)")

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
text = runde4.text(J, R) if GRUENDLICH else None                            # der Bericht rechnet länger als eine Minute. Seine Zahlen prüft auch die schnelle Fassung


def steht_da(*teile):
    return text is None or all(x in text for x in teile)


assert not re.findall(r".*(?:\bnan\b|\binf\b|202[1-9]).*", text or ""), re.findall(r".*(?:\bnan\b|\binf\b|202[1-9]).*", text)
t = bs.aus_json(pr["gewaehlt"])
zz = runde4.zeiten(J, R)
hand = {"2013–2020, echte ETFs": depot_von_hand(t["branchen"], *HAND["ETF"], *pruefung.PRUEFEN), "Juli 1927–2020": depot_von_hand(t["branchen"], *HAND["French"], "1927-07-01", "2020-12-31")}
def kennzahl(e, tage):
    jahre, x = (tage[-1] - tage[0]) / 365.25, np.concatenate([[1.0], e])
    dd = (1 - x / np.maximum.accumulate(x)).max()
    return dict(monat=100 * (e[-1] ** (1 / (12 * jahre)) - 1), dd=-100 * dd, calmar=(e[-1] ** (1 / jahre) - 1) / dd)
for n, e in hand.items():                                                  # die Zahlen im Bericht sind die der Handrechnung
    tage = zz[n].regel.welt.tage[rechner.zeitraum(zz[n].regel.welt.tage, zz[n].von, zz[n].bis)]
    k = kennzahl(e, tage)
    assert all(abs(runde4.konto(t, zz[n].regel, zz[n].von, zz[n].bis)[q_] - x) < 1e-6 for q_, x in k.items()), (n, k)
    assert text is None or runde4._k(k) in next(z_ for z_ in text.split("\n") if z_.startswith("| Branchen-Rotation |"))
v = runde4.vergleichszeilen(t, zz[runde4.ECHT])
a = pruefung.konto(bs.gewichte(A, welten.handel_einzeln(R, "nasdaq")), welten.handel_einzeln(R, "nasdaq"), *pruefung.PRUEFEN, 0.10)
assert v["A auf dem Nasdaq"]["calmar"] == a["calmar"] and steht_da(f"| A auf dem Nasdaq | {runde4._k(a)}")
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
assert steht_da(f"Vorab-Regel: {'JA' if all(x[2] for x in ba.values()) else 'NEIN'}") and list(ba) == [runde4.ECHT, runde4.EURO] and ba[runde4.ECHT][1] == a["calmar"] and ba[runde4.ECHT][2] == (ba[runde4.ECHT][0] > a["calmar"])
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
assert runde4.depot(t, zz[runde4.ECHT].regel, *pruefung.PRUEFEN) == {str(d.date()): {n: round(100 * x, 1) for n, x in z_.items() if x > 0} for d, z_ in zip(tage, ziele)}
y = runde4.tiefste(dict(_konto=np.array([1.1, 0.99, 1.0, 1.1, 1.2, 0.6, 0.9, 1.3, 1.17, 1.3, 1.0]), _tage=tag("2019-03-01") + np.arange(11)), n=2)
assert [(round(x["dd"], 6), x["hoch"], x["tief"], x["wieder"]) for x in y] == [(-50.0, "2019-03-05", "2019-03-06", "2019-03-08"), (round(-300 / 13, 6), "2019-03-10", "2019-03-11", None)]
y = runde4.auswahl_allein(t, zz[runde4.GANZ].regel, [*runde4.JAHRZEHNTE, ("ganze Zeit", "1927-07-01", "2020-12-31")], n=30)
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
assert y[0]["p"]["zufall"] == zu["zufall"]["p"] and steht_da("Könnte eine gute Rotation bestehen") and (text is None or runde4.text(J, R, platz=2).count("Platz 2") == 1)
print(f"OK 9: Suche, Gates und alle Proben laufen über die Befehle, die Zahlen {'im' if GRUENDLICH else 'für den'} Bericht stimmen mit der Handrechnung überein ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 10 Drei Proben entscheiden, und das Siegel gilt auch für die Branchen
gut = gut_alle = {"zufall": dict(p=0.01, n=1000), "zusatzprobe": dict(p=0.05, n=1000), "zufallswahl": dict(p=0.05, n=1000)}
for name in ("branchen_rotation", "branchen_geteilt"):
    assert all(zufall.urteil(name, gut).values()) and len(zufall.urteil(name, {})) == 3
    for n in gut:
        for schlecht in ({a: x for a, x in gut.items() if a != n}, dict(gut, **{n: dict(p=0.051, n=1000)}), dict(gut, **{n: dict(p=0.001, n=999)})):
            assert not all(zufall.urteil(name, schlecht).values()), (n, schlecht)
assert set(zufall.regel("marktbreite")) == {"zufall", "zusatzprobe", "verschiebung"} and set(zufall.regel("geteiltes_konto")) == {"zufall", "zusatzprobe"} and set(zufall.regel("trend_schwankung")) == {"zufall"}
assert all(x.tage[-1] <= tag("2020-12-31") for x in branchen.dazu(R).values())
bis_heute = daten._baue(roh, tag("2023-12-29"))
assert geht_nicht(siegel.SiegelFehler, branchen.dazu, bis_heute) and geht_nicht(siegel.SiegelFehler, J.handel, bis_heute) and geht_nicht(siegel.SiegelFehler, J.welten, bis_heute)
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
text = runde4.text(J, R) if GRUENDLICH else "\n".join(runde4._nach_dem_siegel(d, "Branchen-Rotation"))         # schnell: nur der Teil ab 2021
k = welten.handel_einzeln(bis_heute, "nasdaq")
assert "Ab 2021 (bis 2023-12-29), einmal geöffnet" in text and list(d["vergleich"]) == [*v, "Kandidat D"] and d["vergleich"]["Branchen-Rotation"] == d["gates"]["ergebnis"]
assert abs(d["vergleich"]["A auf dem Nasdaq"]["calmar"] - pruefung.konto(bs.gewichte(A, k), k, *pruefung.VERSIEGELT, 0.10)["calmar"]) < 1e-12
assert d["anderer_tag"]["1"] == d["handelszeit"]["eroeffnung"] == {n: x for n, x in d["gates"]["ergebnis"].items()} or np.isclose(d["anderer_tag"]["1"]["calmar"], d["gates"]["ergebnis"]["calmar"], rtol=1e-9)
assert d["startmonate"]["Branchen-Rotation"]["zahl"] == 25 and d["auswahl"]["name"] == "ab 2021" and set(d["verlaeufe"]) == {*v, "Kandidat D"} and d["auftraege"]["verkaeufe"] == d["gates"]["ergebnis"]["verkaeufe"]
assert len(d["depot"]) == 36 and min(d["depot"]) >= "2021" and any(d["depot"].values()) and set(d["ohne_eine"]) == set(NAMEN) and np.isclose(d["tiefste"]["Branchen-Rotation"][0]["dd"], d["gates"]["ergebnis"]["dd"], rtol=1e-9)
assert d["depot"][max(d["depot"])] == {n: round(100 * x, 1) for n, x in d["zusatz"]["heute"].items() if x > 0} and text.count("Tiefste Rücksetzer, ") == 2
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

# ------------------------------------------------------------------ 12 Familie K: A und Branchen in einem Konto, von Hand mit drei Depots
K = suche.lade_familie("branchen_geteilt")
VK = [t for x in K.raeume for t in mu.raster(x)]
WK = {"French": K.welten(R)[0], "ETF": K.handel(R)}
assert geht_nicht(siegel.SiegelFehler, K.handel, bis_heute) and geht_nicht(siegel.SiegelFehler, K.welten, bis_heute)      # auch K bekommt ohne Siegel nichts ab 2021
TEIL_B = {"monate": (3, 6, 12), "anzahl": 3, "filter": "branche", "gewichtung": "gleich", "bremse": "aus"}      # die in J ausgewählte Regel
assert [t["a_und_branchen"] for t in VK] == [{"anteil": n, **TEIL_B} for n in (30, 50, 70)] and TEIL_B in [t["branchen"] for t in ALLE] and {bs.zahlen(t) for t in VK} == {14} and {bs.schwelle(t) for t in VK} == {0}
assert all({**x.welt.__dict__}["rollen"] == ["nasdaq", MARKT, *NAMEN] and x.kern == 0 and not x.aktiv[1] and bs.nutzt(VK[0], x) == [0, *range(2, 12)] for x in WK.values())
nq = R["nasdaq"]
NQ = pd.Series(nq.close, index=kalender(nq.tage))                           # Signal von A. Die Reihe selbst prüft test_suche.py


def teil_a_von_hand(H, T, gebuehr=0.0005):
    """Teil A als eigenes Konto, jeden Tag: ein Drittel je Durchschnitt, über dem der Nasdaq gestern schloss, gebremst nach Schwankung. Gehandelt wird erst ab
    10 Punkten Abstand oder wenn alles raus muss. Ergebnis: Tag -> Ziel, nur an den Tagen mit Auftrag."""
    c, bar, stueck, tun = NQ.to_numpy(), 1.0, 0.0, {}
    for i, t in enumerate(T):
        x = c[:NQ.index.searchsorted(t)][-201:]
        z = sum(len(x) >= m and x[-1] > x[-m:].mean() for m in (50, 150, 200)) / 3 * (min(1, 20 / schw(x, 20)) if len(x) > 20 else 0)
        wert = stueck * H[i] if stueck else 0.0
        weg = z * (bar + wert) - wert
        if abs(weg) > 0.1 * (bar + wert) or z == 0 and stueck > 0:
            weg = min(weg, bar / (1 + gebuehr))
            bar -= weg + abs(weg) * gebuehr
            stueck = 0.0 if z == 0 else stueck + weg / H[i]
            tun[t] = z
    return tun


def gemeinsam_von_hand(anteil, tun, H, C, T, von, bis, gebuehr=0.0005):
    """Ein Konto für beide Teile. tun: Tag -> {Spalte: Ziel im eigenen Konto des Teils}. Gehandelt wird auf Anteil mal Ziel vom ganzen Konto, erst Verkäufe,
    dann Käufe. Am ersten Tag gilt für jede Anlage die letzte Entscheidung davor."""
    a, bar, stueck, E, start = T.searchsorted(pd.Timestamp(von)), 1.0, np.zeros(11), [], {}
    for t in T[:a + 1]:
        start.update(tun.get(t, {}))
    for i in range(a, T.searchsorted(pd.Timestamp(bis), side="right")):
        ziel = start if i == a else tun.get(T[i], {})
        wert = np.where(stueck > 0, stueck * H[i], 0.0)
        konto = bar + wert.sum()
        weg = {k: (anteil if k == 0 else 1 - anteil) * z * konto - wert[k] for k, z in ziel.items()}
        for k, d in weg.items():
            if d < 0:
                bar -= d * (1 - gebuehr)
                stueck[k] = (wert[k] + d) / H[i, k] if ziel[k] else 0.0
        kauf = {k: d for k, d in weg.items() if d > 0}
        teil = min(1.0, bar / (sum(kauf.values()) * (1 + gebuehr))) if kauf else 1.0
        for k, d in kauf.items():
            stueck[k] += d * teil / H[i, k]
            bar -= d * teil * (1 + gebuehr)
        E.append(bar + np.where(stueck > 0, stueck * C[i], 0.0).sum())
    return np.array(E)


HAND_K = {}
for wo, x in WK.items():
    handel, schluss, sig = HAND[wo]
    if wo == "ETF":
        d = roh("SXRV.DE")["2010-11-02":"2020-12-31"]
        h0, c0 = frisch(roh("SXRV.DE"))[d.index], d["close"]
    else:
        c0 = pd.Series(nq.tr, index=NQ.index) * euro_je_dollar(NQ.index)
        h0 = c0 * nq.handel / nq.close
    T = schluss.index[schluss.index >= "1971-02-05"]
    T = T[T.isin(c0.index) | (T < c0.index[0])]                             # nur Tage, an denen auch der Nasdaq bzw. SXRV gehandelt wurde (hier gibt es ihn erst ab 1972)
    assert np.array_equal(T, kalender(x.welt.tage)) and x.welt.tage[x.welt.start] < tag("1973-01-01" if wo == "French" else "2010-11-10")
    H, C = (np.column_stack([a_.reindex(T), b.reindex(T)[NAMEN]]) for a_, b in ((h0, handel), (c0, schluss)))
    tun, zwei = {}, {t: {0: z} for t, z in teil_a_von_hand(H[:, 0], T).items()}
    depot_von_hand(TEIL_B, handel.reindex(T), schluss.reindex(T), sig, T[1], T[-1], tun=tun)
    for t, z in tun.items():
        zwei.setdefault(t, {}).update({k + 1: y for k, y in z.items()})
    HAND_K[wo] = zwei, H, C, T
for wo, zeiten in (("French", [("1973-01-01", "1988-12-31"), ("1999-06-15", "2020-12-31")]), ("ETF", [pruefung.PRUEFEN])):
    for von, bis in zeiten:
        for t, anteil in zip(VK, (0.3, 0.5, 0.7)):
            for kosten in (0.1, 0.2):
                k = pruefung.konto(bs.gewichte(t, WK[wo]), WK[wo], von, bis, bs.schwelle(t), kosten)
                e = gemeinsam_von_hand(anteil, *HAND_K[wo], von, bis, kosten / 200)
                assert np.allclose(k["_konto"], e, rtol=1e-9) and abs(e[-1] - 1) > 0.1, (wo, von, anteil)
for wo, x in WK.items():                                                    # an den Rändern: 100 % nach A ist genau A, 0 % nach A ist genau die Branchen-Rotation
    nur_a, nur_b, tage = Korb(x.welt, ohne=(MARKT, *NAMEN)), Korb(x.welt, ohne=("nasdaq", MARKT)), (datum(x.welt.tage[0]), "2020-12-31")
    for anteil, allein in ((100, pruefung.konto(bs.gewichte(A, nur_a), nur_a, *tage, 0.10)), (0, pruefung.konto(bs.gewichte(geteilt.branchen_teil(VK[0]["a_und_branchen"]), nur_b), nur_b, *tage, 0.05))):
        t = {"a_und_branchen": {**VK[0]["a_und_branchen"], "anteil": anteil}}
        assert np.allclose(pruefung.konto(bs.gewichte(t, x), x, *tage, 0.0)["_konto"], allein["_konto"], rtol=1e-12)
print(f"OK 12: A und Branchen in einem Konto, alle drei Anteile gleich der Rechnung von Hand mit drei Depots ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 13 K: Zukunft, Zufallsmärkte, dritte Probe
def entscheidungen_k(Y):
    return {wo: (x.welt.tage, [bs.gewichte(t, x) for t in VK]) for wo, x in (("French", K.welten(Y)[0]), ("ETF", K.handel(Y)))}


def ziele_am(stichtag, wo, echt, neu):
    """Größter Unterschied der Ziele am Stichtag selbst, wo mit echter und mit veränderter Zukunft gehandelt wird. Ob gehandelt wird, darf sich dort
    unterscheiden: Der Abstand zum Ziel hängt am Handelskurs dieses Tages, wie bei jeder Handelsschwelle."""
    t1, W1 = neu[wo]
    i = int(np.searchsorted(t1, tag(stichtag)))
    paare = list(zip(echt[wo][1], W1))                                      # rtol: Die Nasdaq-Reihe wird am Übergang 1985 neu skaliert, das ändert nur die 16. Stelle
    return (max(float(np.nan_to_num(np.abs(a - b)[i]).max()) for a, b in paare), all(np.allclose(a[:i], b[:i], rtol=1e-9, equal_nan=True) for a, b in paare),
            all(not np.allclose(a[i + 1:], b[i + 1:], rtol=1e-9, equal_nan=True) for a, b in paare))


assert zukunft.pruefe(VK, K.welten, R) == [] and zukunft.pruefe(VK, lambda Y: [K.handel(Y)], R, stichtage=("2016-02-11", "2018-10-05", "2020-04-20")) == []
echt_k, tage_k = entscheidungen_k(X), {wo: [str(d.date()) for d in erste[wo] if d >= pd.Timestamp("1975-01-01" if wo == "French" else "2013-01-01")] for wo in WK}
for stichtag, wer in [(d, [wo]) for wo in WK for d in tage_k[wo][5::len(tage_k[wo]) // 3]] if GRUENDLICH else [(beide, list(WK))]:
    neu = entscheidungen_k(andere_zukunft(stichtag))
    for wo in wer:
        unterschied, vorher, danach = ziele_am(stichtag, wo, echt_k, neu)
        assert unterschied < 1e-9 and vorher and danach, (wo, stichtag, unterschied)
branchen.mehrmarkt = geteilt.mehrmarkt = schummeln
for wo, x, zeit in (("French", K.welten(R)[0], ("1999-06-15", "2020-12-31")), ("ETF", K.handel(R), pruefung.PRUEFEN)):      # ein eingebauter Blick voraus fällt auf
    assert not np.allclose(pruefung.konto(bs.gewichte(VK[1], x), x, *zeit, 0.0)["_konto"], gemeinsam_von_hand(0.5, *HAND_K[wo], *zeit), rtol=1e-2)
branchen.mehrmarkt = geteilt.mehrmarkt = ehrlich
for art in ("zufall", "zusatzprobe"):
    Q = K.quelle(R, art)
    q = Q.ziehe(np.random.default_rng(3))
    wege = {n: Q.weg(n, q) for n in ["nasdaq", *REIHEN, "french:Dollarkurs"]}
    for n, (t, idx, *_) in wege.items():                                    # Nasdaq, Branchen und Dollar kommen an jedem Zufallstag vom selben echten Tag
        _, i, j = np.intersect1d(wege["nasdaq"][0], t, return_indices=True)
        assert np.array_equal(Q.x["nasdaq"]["tage"][wege["nasdaq"][1][i]], Q.x[n]["tage"][idx[j]]) and len(i) > 10000
    Z = Q.mische(np.random.default_rng([suche.SAAT, 0, zufall.NUMMER[art]]))
    w = K.welten(Z)[0].welt
    da = np.isfinite(w.wert[:, 0])
    i, j = np.searchsorted(Z["nasdaq"].tage, w.tage[da]), np.searchsorted(Z["french:Dollarkurs"].tage, w.tage[da], side="right") - 1
    assert da.sum() > 11000 and np.allclose(w.wert[da, 0], Z["nasdaq"].tr[i] * Z["french:Dollarkurs"].close[j], rtol=1e-12)
    assert not np.allclose(Z["nasdaq"].close[-500:], R["nasdaq"].close[-500:]) and Z["SXRV.DE"] is R["SXRV.DE"]
    sieger = suche.durchlauf(J, Z, None)["bester"]["branchen"]              # in jedem Zufallsmarkt zuerst die ganze Suche J
    e = zufall._ein_lauf((K.name, 0, art))
    assert K.vorstufe(K, Z).raeume == [{"a_und_branchen": {"anteil": [30, 50, 70], **{n: [x] for n, x in sieger.items()}}}] and {**e["bester"]["a_und_branchen"], "anteil": 0} == {"anteil": 0, **sieger} and e["varianten"] == 3
assert not GRUENDLICH or len({bs.schluessel({"b": {**zufall._ein_lauf((K.name, n, "zufall"))["bester"]["a_und_branchen"], "anteil": 0}}) for n in range(6)}) > 1
k = WK["French"]
i, p = branchen.monatstage(k.welt), VK[1]["a_und_branchen"]
gut, W = branchen.auswahl(p, k, i)
Z = geteilt.zusammen(k, 0.5, i, branchen.losen(gut, W, 20, np.random.default_rng(1)))
assert all(np.array_equal(Z[:, n, 0], bs.gewichte(VK[1], k)[:, 0], equal_nan=True) for n in range(20)) and not np.array_equal(Z[:, 0], Z[:, 1], equal_nan=True) and np.isnan(np.delete(Z, i, axis=0)[:, :, 1:]).all()
n = 100 if GRUENDLICH else 40
x = K.wahl(VK[1], R, n)
y = [wertung.Pruefstand([k], kosten=kosten) for kosten in (0.1, 0.0)]
assert y[0].zellen[0] == ("A und Branchen", (1973, 1977)) and len(y[0].zellen) == 10
assert np.allclose([f["echt"] for f in x["fassungen"].values()], [s.wert(s.zellwerte([VK[1]]), [VK[1]], nur_lernen=False)[0] for s in y], atol=1e-9) and x == K.wahl(VK[1], R, n) and x["p"] <= 0.03 and x["n"] == n
if GRUENDLICH:
    p, echt = [], FR
    for seed in range(40, 48):                                                 # Trend ohne Momentum: A und der Filter helfen, die Auswahl nicht. Dann darf auch K hier nicht bestehen
        FR = franz(seed, 0.0, 0.0008)
        x = geteilt.zufallswahl(VK[0], geteilt.lernkorb({**R, **branchen._baue(R, tag("2020-12-31"))})[0], 99, seed)
        p.append(x["fassungen"]["ohne Kosten"]["p"])
    FR = echt
    assert 0.25 < np.mean(p) < 0.75 and np.mean(np.array(p) <= 0.05) <= 0.25, p
for Z in (K.quelle(R, "lossuche").mische(np.random.default_rng(1)), {**X, branchen.ERSATZ: eichung4.erfunden(5, 0.0)}):      # J und K losen am selben Tag für dieselbe Branche dasselbe
    a, b = J.welten(Z)[0].welt, K.welten(Z)[0].welt
    i, j = (np.searchsorted(w.tage, tag("1990-01-01")) + np.flatnonzero(np.isin(w.tage[w.tage >= tag("1990-01-01")], x.tage)) for w, x in ((a, b), (b, a)))
    a, b = branchen.staerke(a, (6,))[i, 1:], branchen.staerke(b, (6,))[j, 2:]
    da = np.isfinite(a).all(1) & np.isfinite(b).all(1)                      # die erfundene Rangfolge gibt es nur an Entscheidungstagen
    assert np.array_equal(a[da], b[da]) and da.sum() > 350


def gelost_von_hand(wo, v, los, von, bis):
    """Gemeinsames Konto, je die Hälfte. Im Branchen-Teil liegen jeden Monat die drei zugelassenen Branchen mit dem kleinsten Los."""
    global ziel_von_hand
    zwei, H, C, T = HAND_K[wo]
    handel, schluss, sig = HAND[wo]
    nach_staerke, tun, neu = ziel_von_hand, {}, {t: {0: z[0]} for t, z in zwei.items() if 0 in z}

    def nach_los(p, t, sig):
        frei = nach_staerke({**p, "anzahl": 10}, t, sig)
        return {n: 1 / 3 for n in sorted(frei, key=lambda n: los[(t.year - 1971) * 12 + t.month - 1, v, 2 + NAMEN.index(n)])[:3]}
    ziel_von_hand = nach_los
    try:
        depot_von_hand(TEIL_B, handel.reindex(T), schluss.reindex(T), sig, T[1], T[-1], tun=tun)
    finally:
        ziel_von_hand = nach_staerke
    for t, z in tun.items():
        neu.setdefault(t, {}).update({k + 1: y for k, y in z.items()})
    return gemeinsam_von_hand(0.5, neu, H, C, T, von, bis)


if GRUENDLICH:
    zz, los = runde4.zeiten(K, R), np.random.default_rng([suche.SAAT, 8]).random((600, 20, 12))
    x, ba = runde4.vorsprung_vor_a(VK[1], zz, 20, stueck=7), runde4.besser_als_a(VK[1], zz)       # Vorsprung vor A: die echte Regel und zwei Ziehungen, in beiden Zeiträumen
    y = x["fassungen"]["mit Kosten"]
    durch_a = lambda c, a: 1 + (c - a) / abs(a)
    assert np.allclose(y["je_zeit"], [durch_a(c, a) for c, a, _ in ba.values()], rtol=1e-9) and y["echt"] == min(y["je_zeit"]) and y["ohne"]["A unverändert"]["wert"] == 1
    for v in (0, 19):
        z = []
        for n, wo in ((runde4.ECHT, "ETF"), (runde4.EURO, "French")):
            q = zz[n]
            z.append(durch_a(kennzahl(gelost_von_hand(wo, v, los, q.von, q.bis), q.regel.welt.tage[rechner.zeitraum(q.regel.welt.tage, q.von, q.bis)])["calmar"], ba[n][1]))
        assert abs(min(z) / y["werte"][v] - 1) < 1e-6, (v, z, y["werte"][v])
    assert y["p"] == (1 + sum(w >= y["echt"] for w in y["werte"])) / 21 and y["ueber_a"] == np.mean(np.array(y["werte"]) > 1) and x["p"] == max(f["p"] for f in x["fassungen"].values())
    k = runde4.vergleichszeilen(VK[1], zz[runde4.ECHT])
    assert y["ohne"]["Nasdaq halten"]["wert"] <= durch_a(k["Nasdaq halten"]["calmar"], k["A auf dem Nasdaq"]["calmar"]) + 1e-9
    assert np.allclose(x["fassungen"]["ohne Kosten"]["je_zeit"], [durch_a(*(pruefung.konto(bs.gewichte(t, k), k, q.von, q.bis, bs.schwelle(t), 0.0)["calmar"] for t, k in ((VK[1], q.regel), (A, q.nasdaq))))
                                                                  for q in (zz[n] for n in ba)], rtol=1e-9)
    z = [[runde4.vorsprung_vor_a(VK[1], runde4.zeiten(K, {**X, branchen.ERSATZ: eichung4.erfunden(s, stufe)}), 19)["p"] for s in range(4)] for stufe in (0.0, 0.6)]
    assert 0.2 < np.mean(z[0]) < 0.8 and max(z[1]) == 0.05, z                  # ohne Wissen Zufall, mit viel Wissen besser als jede Ziehung
    # Eichung für K: erst die ganze Suche J mit der erfundenen Rangfolge, dann das geteilte Konto mit der dort gewählten Regel
    rng = np.random.default_rng([78, 0, 0])
    Z = K.quelle(X, "zufall").mische(rng)
    Z = {**Z, branchen.ERSATZ: eichung4.erfunden(int(rng.integers(2 ** 62)), 0.0)}
    sieger = suche.durchlauf(J, Z, None)["bester"]["branchen"]
    leer = {a: [eichung4.leere_suche((n, a, K.name)) for n in range(2)] for a in eichung4.ARTEN}
    assert leer["zufall"][0] == suche.durchlauf(replace(K, raeume=[geteilt.raum(sieger)]), Z, None)["statistik"] and len({x for y in leer.values() for x in y}) == 6
    faelle = [eichung4.ein_fall((0, stufe, leer, 49, K.name)) for stufe in (0.0, 0.6)]
    Y = {**X, branchen.ERSATZ: eichung4.erfunden(77, 0.6)}
    regel = eichung4._waehle(J, Y)[0]["branchen"]
    e = suche.durchlauf(replace(K, raeume=[geteilt.raum(regel)]), Y, None)
    assert faelle[1]["wert"] in [x["glatt_gesamt"] for x in e["top"]] and faelle[1]["wissen"] > 0.4 and all(faelle[1]["besser"]) and faelle[1]["p"] == dict(zufall=1 / 3, zusatzprobe=1 / 3, lossuche=1 / 3, zufallswahl=0.02, vorsprung=0.02)
    assert abs(faelle[0]["wissen"]) < 0.1 and faelle[0]["p"]["zufallswahl"] > 0.05 and faelle[0]["wert"] < faelle[1]["wert"] - 2
    x = eichung4.tabelle([{**faelle[1], "p": dict(zufall=0.01, zusatzprobe=0.05, zufallswahl=0.05, lossuche=0.06, vorsprung=0.05), "gates": 1, "besser": [True, True]},
                          {**faelle[1], "p": dict(zufall=0.01, zusatzprobe=0.05, zufallswahl=0.05, lossuche=0.05, vorsprung=0.06), "gates": 0, "besser": [True, False]}])
    assert "| 2 | 1 | 2 | 2 | 2 | 2 | 1 | 1 | 1 | 1 |" in x and len({z.count("|") for z in x.split("\n")}) == 1, x
    protokoll.speichere("alle", "eichung4_geteilt", dict(leer=leer, faelle=faelle))
print("OK 13: K kennt keine Zukunft, Nasdaq und Branchen ziehen dieselben Tage, in jedem Zufallsmarkt wird zuerst J gesucht"
      f"{f', Auswahl ohne Können besteht nicht (p im Mittel {np.mean(p):.2f})' if GRUENDLICH else ''} ({time.time() - T0:.0f} s)")

# ------------------------------------------------------------------ 14 K: ganzer Ablauf über die Befehle, Bericht gegen die Handrechnung, Siegel
if GRUENDLICH:
    puffer = io.StringIO()
    with contextlib.redirect_stdout(puffer):
        assert befehle.main(["suche", K.name]) == 0 and befehle.main(["pruefen", K.name]) == 0
        for schalter in (["--n", "3"], ["--n", "3", "--zusatzprobe"], ["--n", "99", "--zufallswahl"], ["--n", "3", "--lossuche"]):
            assert befehle.main(["zufall", K.name, *schalter]) == 0
        assert befehle.main(["siegel", "festschreiben", K.name]) == 2 and siegel.lies(K.name) is None
    assert protokoll.zaehle(K.name) == 3 and "Zukunftsblick-Test für alle 3 Varianten: bestanden" in puffer.getvalue()
    zu, pr = protokoll.lade(K.name, "zufall"), protokoll.lade(K.name, "pruefen")
    runde4.ZIEHUNGEN = 30
    text, zz = runde4.text(K, R), runde4.zeiten(K, R)
    assert not re.findall(r".*(?:\bnan\b|\binf\b|202[1-9]).*", text), re.findall(r".*(?:\bnan\b|\binf\b|202[1-9]).*", text)
    t = bs.aus_json(pr["gewaehlt"])
    zeile = {name: next(x for x in text.split("\n") if x.startswith(f"| {name} |")) for name in ("A und Branchen", "nur Branchen-Rotation", "A auf dem Nasdaq", "Nasdaq und alle Branchen gleich halten", "Kandidat D")}
    for n, wo, von in ((runde4.ECHT, "ETF", "2013-01-01"), (runde4.LERN_K, "French", "1973-01-01"), (runde4.EURO, "French", str(datum(zz[runde4.EURO].regel.welt.tage[zz[runde4.EURO].regel.welt.start]).date()))):
        q = zz[n]
        e = gemeinsam_von_hand(t["a_und_branchen"]["anteil"] / 100, *HAND_K[wo], q.von, q.bis)
        assert runde4._k(kennzahl(e, q.regel.welt.tage[rechner.zeitraum(q.regel.welt.tage, q.von, q.bis)])) in zeile["A und Branchen"], n
        e = depot_von_hand(TEIL_B, *HAND[wo], q.von, q.bis)
        assert runde4._k(kennzahl(e, q.branchen.welt.tage[rechner.zeitraum(q.branchen.welt.tage, q.von, q.bis)])) in zeile["nur Branchen-Rotation"], n
        assert runde4._k(pruefung.konto(bs.gewichte(A, q.nasdaq), q.nasdaq, q.von, q.bis, 0.10)) in zeile["A auf dem Nasdaq"]
    import json
    eingetragen = json.loads((pathlib.Path(siegel.__file__).parent / "siegel" / "geteiltes_konto.json").read_text(encoding="utf-8"))["taktik"]
    assert bs.aus_json(eingetragen) == runde4.D                                 # Kandidat D ist der aus Suche 2
    k = Korb(welten.handelswelt(R))
    assert runde4._k(pruefung.konto(bs.gewichte(runde4.D, k), k, *pruefung.PRUEFEN, 0.05)) in zeile["Kandidat D"]
    g = pruefung.gates(K, t, WK["ETF"], *pruefung.PRUEFEN)
    q = zz[runde4.ECHT]
    v = runde4.vergleichszeilen(t, q)
    assert abs(g["massstab"]["halten"]["calmar"] / v["Nasdaq halten"]["calmar"] - 1) < 0.15 and g["massstab"]["mischung"]["calmar"] == v["Nasdaq und alle Branchen gleich halten"]["calmar"]      # im Gate zählen nur Tage, an denen auch die US-Börse offen war
    y = runde4.vorsprung_vor_a(t, zz)["fassungen"]
    assert f"| gewählte Regel | {runde4.z(y['mit Kosten']['echt'], 3)} | {runde4.z(100 * y['mit Kosten']['p'], 1)} % | {runde4.z(100 * y['ohne Kosten']['p'], 1)} % |" in text and "| A unverändert | 1,000 |" in text
    assert "als Branchen-Teil neben A, Zahl der bestandenen" in text and eichung4.tabelle(protokoll.lade("alle", "eichung4_geteilt")["faelle"]) in text
    y = runde4.ohne_koennen(t, R, zu)
    assert [x["name"] for x in y] == ["gewählte Regel", "A und alle Branchen gleich, derselbe Filter", "nur Kandidat A", "immer halten, Nasdaq und alle zehn gleich"] and y[3]["wert"] == 0
    s = wertung.Pruefstand([WK["French"]])
    assert abs(y[2]["wert"] - (s.wert(s.zellwerte([A]), [A], nur_lernen=False)[0] + 0.05 * (bs.zahlen(A) - 14))) < 1e-9
    y = runde4.anderer_tag(t, q)
    assert np.allclose(y[0]["_konto"], gemeinsam_von_hand(t["a_und_branchen"]["anteil"] / 100, *HAND_K["ETF"], *pruefung.PRUEFEN), rtol=1e-9) and all(not np.allclose(y[n]["_konto"], y[0]["_konto"]) for n in (5, 10, 15))
    protokoll.speichere(K.name, "pruefen", {**pr, "bestanden": True})
    protokoll.speichere(K.name, "zufall", {n: {**zu[n], **x} for n, x in gut_alle.items()})
    with contextlib.redirect_stdout(io.StringIO()):
        assert befehle.main(["siegel", "festschreiben", K.name]) == 0 and befehle.main(["siegel", "öffnen", K.name]) == 0 and befehle.main(["siegel", "öffnen", K.name]) == 2
    d = siegel.lies(K.name)["ergebnis"]
    assert d["zukunftsblick"] == "bestanden" and d["vergleich"]["A und Branchen"] == d["gates"]["ergebnis"] and np.isclose(d["anderer_tag"]["1"]["calmar"], d["gates"]["ergebnis"]["calmar"], rtol=1e-9)
    assert list(d["vergleich"]) == list(v) and len(d["depot"]) == 36 and "Ab 2021 (bis 2023-12-29), einmal geöffnet" in runde4.text(K, R) and 0.3 < d["zusatz"]["investiert"] <= 1 and geht_nicht(siegel.SiegelFehler, K.handel, bis_heute)
    print(f"OK 14: Auch K läuft über die Befehle, die Zahlen im Bericht stimmen mit der Handrechnung überein, das Siegel öffnet einmal ({time.time() - T0:.0f} s)")

assert "app.trading212_client" not in sys.modules
print(f"\nALLE TESTS DER VIERTEN RUNDE BESTANDEN ({'volle' if GRUENDLICH else 'schnelle'} Fassung, {time.time() - T0:.0f} s)")
