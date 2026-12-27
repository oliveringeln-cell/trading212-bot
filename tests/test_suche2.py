"""Tests für die zweite Runde der Taktik-Suche: Familie D „Geteiltes Konto“, Familie E „Trend je Anlage“, strengere Regel
für den Zufallsvergleich. Künstliche Daten, kein Netzwerk, keine Datenbank, kein Broker.   Start:  python tests/test_suche2.py"""
import math, os, pathlib, sys, tempfile, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
T0 = time.time()
TMP = pathlib.Path(tempfile.mkdtemp())
os.environ["SUCHE_DIR"] = str(TMP / "suche")
os.environ["FORSCHUNG_DIR"] = str(TMP / "gibt-es-nicht")
os.environ["KERZEN_DB"] = str(TMP / "gibt-es-nicht.db")

import numpy as np
import pandas as pd

from sim.suche import bausteine as bs, daten, mutation as mu, protokoll, pruefung, rechner, siegel, suche, welten, zufall, zukunft
from sim.suche.welten import Korb

assert "app.trading212_client" not in sys.modules
D, E = suche.lade_familie("geteiltes_konto"), suche.lade_familie("trend_je_anlage")


def kerzen(von, bis, seed, mittel=0.0004, schw=0.011, start=100.0):
    """Zufallskerzen an allen Wochentagen mit ein paar Feiertagen, ruhigen und wilden Zeiten."""
    r = np.random.default_rng(seed)
    t = pd.bdate_range(von, bis)
    t = t[r.random(len(t)) > 0.02]
    s = schw * np.exp(0.6 * np.sin(np.arange(len(t)) / 90))
    c = start * np.exp(np.cumsum(r.normal(mittel, s)))
    o = np.concatenate([[start], c[:-1]]) * np.exp(r.normal(0, s / 3))
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c), low=np.minimum(o, c), close=c, adj=c * np.exp(0.02 / 252 * np.arange(len(t))), volume=1.0), index=t)


def roh(symbol):
    """Ersatz für die Dateien auf der Platte. Beginn 1980 (Aktien, Gold), Euro-ETFs ab 2010-10."""
    nr, ende = sum(ord(x) * 31 ** i for i, x in enumerate(symbol)) % 100000, "2023-12-29"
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
        d = kerzen("1985-10-01", ende, 3, 0.0006, 0.015)
        assert d.index[0] == pd.Timestamp("1985-10-01")
        return d
    von = "1980-01-01" if symbol in ("^GSPC", "^GDAXI") else "2010-10-01" if ".DE" in symbol or ".PA" in symbol else "2000-08-30" if symbol == "GC=F" else "1990-01-02"
    return kerzen(von, ende, nr)


daten.quellen.lies_forschung = roh
R = daten.reihen()
assert all(r.tage[-1] < daten.tag("2021-01-01") for r in R.values())
etf, dm = Korb(welten.handelswelt(R)), Korb(welten.anleger_de(R))

# ------------------------------------------------------------------ 1 Familie D gegen eine einfache Nachrechnung mit pandas
def tafel(korb):
    w = korb.welt
    return pd.DataFrame(w.wert, index=daten.kalender(w.tage), columns=w.rollen)


def anteil_a(korb, tag_):
    """Soll von Kandidat A wörtlich nach dem Regeltext in taktik-suche-1.md, mit allem bis zum letzten Schluss VOR dem Handelstag."""
    c = [float(x) for x in R["nasdaq"].close[R["nasdaq"].tage < tag_]]
    if len(c) < 200:
        return 0.0
    a = sum(c[-1] > sum(c[-n:]) / n for n in (50, 150, 200)) / 3
    r = [math.log(c[i] / c[i - 1]) for i in range(len(c) - 20, len(c))]
    m = sum(r) / 20
    s = math.sqrt(sum((x - m) ** 2 for x in r) / 19) * math.sqrt(252) * 100
    return a * min(1, 20 / s)


def rotation_von_hand(P, i, monate, plaetze):
    """Entscheidung am Handelstag i: Stärke bis zum Vortag, Filter 200-Tage-Durchschnitt, freie Plätze Geldmarkt."""
    v, g = P.iloc[:i], {}
    for n in ("nasdaq", "sp500", "dax", "gold", "anleihen"):
        x = v[n]
        if len(x) > 21 * max(monate) and x.iloc[-1] > x.iloc[-200:].mean() and P[n].iloc[i] == P[n].iloc[i]:
            g[n] = sum(x.iloc[-1] / x.iloc[-1 - 21 * m] - 1 for m in monate) / len(monate)
    beste = sorted((n for n in g if g[n] == g[n]), key=lambda n: -g[n])[:plaetze]
    soll = {n: 1 / plaetze for n in beste}
    if v["geldmarkt"].iloc[-1] / v["geldmarkt"].iloc[-64] - 1 > 0.001:
        soll["geldmarkt"] = 1 - len(beste) / plaetze
    return soll


gerechnet = 0
for korb in (etf, dm):
    P, tage = tafel(korb), korb.welt.tage
    monat1 = [i for i in range(1, len(P)) if P.index[i].month != P.index[i - 1].month]
    for x in (D.raeume[0]["geteilt"]["monate"][0], (3, 6, 12), (12,)):
        for anteil, plaetze in ((30, 2), (70, 3)):
            t = {"geteilt": {"anteil": anteil, "monate": x, "anzahl": plaetze}, "schwelle": {"punkte": 5}}
            W = bs.gewichte(t, korb)
            assert not np.isnan(W).any() and (W >= 0).all() and (W.sum(1) <= 1 + 1e-12).all()
            for i in range(400, len(P), 331):
                e = max(j for j in monat1 if j <= i)                                         # letzter Monatsanfang, seitdem gilt die Rotation
                soll = {n: (1 - anteil / 100) * g for n, g in rotation_von_hand(P, e, x, plaetze).items()}
                soll["nasdaq"] = soll.get("nasdaq", 0) + anteil / 100 * anteil_a(korb, tage[i])
                for k, n in enumerate(korb.welt.rollen):
                    assert abs(W[i, k] - soll.get(n, 0)) < 1e-9, (P.index[i], t, n, W[i, k], soll)
                gerechnet += 1
assert gerechnet > 100
# Ränder: Anteil 100 ist Kandidat A allein, Anteil 0 die Rotation allein (an ihren Entscheidungstagen)
x = {"monate": (12,), "anzahl": 3}
A = suche.lade_familie("trend_schwankung")
a_allein = bs.gewichte({"trend": {"laengen": (50, 150, 200)}, "schwankung": {"fenster": 20, "ziel": 20}, "schwelle": {"punkte": 10}}, etf)
rot = bs.gewichte({"rotation": {"monate": (12,), "anzahl": 3, "filter": "sma200", "gewichtung": "gleich"}, "geldmarkt": {}, "takt": {"takt": "monat"}, "schwelle": {"punkte": 5}}, etf)
assert np.array_equal(bs.gewichte({"geteilt": {"anteil": 100, **x}}, etf), a_allein)
r0, an = bs.gewichte({"geteilt": {"anteil": 0, **x}}, etf), ~np.isnan(rot).any(1)
assert np.array_equal(r0[an], rot[an]) and an.sum() < 130 and np.array_equal(r0[1:][~an[1:]], r0[:-1][~an[1:]])
h = bs.gewichte({"geteilt": {"anteil": 50, **x}}, etf)
assert np.allclose(h, (a_allein + r0) / 2, atol=1e-15) and np.array_equal(a_allein, bs.gewichte(bs.KANDIDAT_A, etf))
# ohne Nasdaq im Korb läuft der Teil von A auf dem nächsten Aktienmarkt (S&P 500)
ohne = Korb(etf.welt, ohne=("nasdaq",))
W = bs.gewichte({"geteilt": {"anteil": 100, **x}}, ohne)
assert W[:, 0].max() == 0 and W[:, 1].max() > 0.3 and W[:, 2:].max() == 0
print(f"OK 1: Geteiltes Konto gleich der Nachrechnung nach dem Regeltext ({gerechnet} Tage), Ränder sind A allein und die Rotation allein")

# ------------------------------------------------------------------ 2 Familie E gegen eine einfache Nachrechnung mit pandas
eigen = {"nasdaq": R["nasdaq"], "sp500": R["sp500"], "dax": R["dax"]}                         # Aktien: Index in Heimatwährung
gerechnet = 0
for korb in (etf, dm):
    P, tage = tafel(korb), korb.welt.tage
    for laengen in ((20, 50, 100), (50, 150, 200)):
        for art in ("gleich", "risiko"):
            t = {"trend_je_anlage": {"laengen": laengen, "gewichtung": art}, "geldmarkt": {}, "schwelle": {"punkte": 2}}
            W = bs.gewichte(t, korb)
            assert (W >= 0).all() and (W.sum(1) <= 1 + 1e-12).all()
            for i in range(300, len(P), 331):
                gibt = [n for n in ("nasdaq", "sp500", "dax", "gold", "anleihen") if P[n].iloc[i] == P[n].iloc[i] and P[n].iloc[i - 1] == P[n].iloc[i - 1]]
                platz = {n: 1.0 for n in gibt}
                if art == "risiko":
                    platz = {}
                    for n in gibt:
                        r = np.diff(np.log(P[n].iloc[i - 64:i].to_numpy()))
                        if np.isfinite(r).all():
                            platz[n] = 1 / np.std(r, ddof=1)
                summe, soll = sum(platz.values()), {}
                for n in platz:
                    c = eigen[n].close[eigen[n].tage < tage[i]] if n in eigen else P[n].iloc[:i].to_numpy()
                    soll[n] = platz[n] / summe * sum(c[-1] > np.mean(c[-m:]) for m in laengen) / 3 if len(c) >= max(laengen) else 0.0
                g = P["geldmarkt"]
                soll["geldmarkt"] = 1 - sum(soll.values()) if g.iloc[i - 1] / g.iloc[i - 64] - 1 > 0.001 else 0.0
                for k, n in enumerate(korb.welt.rollen):
                    if korb is dm and n == "gold" and len(P[n].iloc[max(0, i - 200):i].dropna()) < 200:
                        break                                                                # Goldlücke 1999/2000: eigener Test unten
                    assert abs(W[i, k] - soll.get(n, 0)) < 1e-9, (P.index[i], t, n, W[i, k], soll)
                gerechnet += 1
assert gerechnet > 80
# feste Plätze: Fällt eine Anlage aus, bekommen die anderen nicht mehr
t = {"trend_je_anlage": {"laengen": (50, 150, 200), "gewichtung": "gleich"}, "schwelle": {"punkte": 2}}
assert bs.gewichte(t, etf).max() <= 0.2 + 1e-12 and bs.gewichte(t, Korb(etf.welt, ohne=("gold",))).max() <= 0.25 + 1e-12
luecke = (dm.welt.tage >= daten.tag("1999-02-01")) & (dm.welt.tage < daten.tag("2000-08-01"))    # Gold nicht kaufbar: vier Plätze zu 25 %
W = bs.gewichte(t, dm)
assert W[luecke, 3].max() == 0 and abs(W[luecke].max() - 0.25) < 1e-12
print(f"OK 2: Trend je Anlage gleich der einfachen Nachrechnung ({gerechnet} Tage), Plätze bleiben fest, freies Geld wird nicht umverteilt")

# ------------------------------------------------------------------ 3 Umfang, Nachbarn, Zahl der freien Zahlen, Maßstab
alle_d, alle_e = mu.raster(D.raeume[0]), mu.raster(E.raeume[0])
assert (len(alle_d), len(alle_e)) == (18, 24) and len({bs.schluessel(t) for t in alle_d + alle_e}) == 42
mitte = {"geteilt": {"anteil": 50, "monate": (3, 6, 12), "anzahl": 2}, "schwelle": {"punkte": 5}}
assert sorted((n["geteilt"]["anteil"], n["geteilt"]["monate"], n["geteilt"]["anzahl"]) for n in D.nachbarn(mitte)) == \
    [(30, (3, 6, 12), 2), (50, (3, 6, 12), 3), (50, (6,), 2), (50, (12,), 2), (70, (3, 6, 12), 2)]
m2 = {"trend_je_anlage": {"laengen": (50, 150, 200), "gewichtung": "gleich"}, "geldmarkt": {}, "schwelle": {"punkte": 2}}
assert len(E.nachbarn(m2)) == 4 and all(bs.aus_json(bs.schluessel(t)) == t for t in alle_d + alle_e)
assert bs.zahlen(mitte) == 5 + 7 + 1 + 1 and bs.zahlen(m2) == 3 + 1 + 1 + 1                 # alle Zahlen zählen, auch die festen von A
assert bs.nutzt(mitte, etf) == bs.nutzt(m2, etf) == [0, 1, 2, 3, 4]                         # Maßstab: feste Mischung aller fünf Anlagen
assert bs.nutzt({"trend": {"laengen": (200,)}}, etf) == [0]
assert D.mischung and E.mischung and D.kosten == E.kosten == 0.1
print("OK 3: 18 und 24 Varianten, Nachbarn genau ein Schritt, Vergleich mit der festen Mischung aller Anlagen bleibt")

# ------------------------------------------------------------------ 4 Zukunftsblick-Test für alle 42 Varianten
bau = lambda X: welten.koerbe(X) + [Korb(welten.handelswelt(X))]
assert zukunft.pruefe(alle_d + alle_e, bau, R, stichtage=("2002-07-24", "2016-02-11")) == []
print("OK 4: Zukunftsblick-Test besteht für alle 42 Varianten")

# ------------------------------------------------------------------ 5 Ganzer Ablauf beider Familien, auch auf einem Zufallsmarkt; Konto gegen langsame Schleife
Z = zufall.Quelle(R).mische(np.random.default_rng(5))
for f, n in ((D, 18), (E, 24)):
    for X in (R, Z):
        e = suche.durchlauf(f, X, np.random.default_rng(0))
        assert e["varianten"] == n and len(e["top"]) == min(n, 20) and np.isfinite(e["statistik"])
    e = suche.durchlauf(f, R, np.random.default_rng(0))
    tor = pruefung.gates(f, e["bester"], f.handel(R), *pruefung.PRUEFEN)
    assert set(tor["massstab"]) == {"halten", "mischung"} and tor["von"] >= "2013" and tor["bis"] <= "2020-12-31"
    k = f.handel(R)
    s = rechner.zeitraum(k.welt.tage, *pruefung.PRUEFEN)
    lang = rechner.einfach(k.welt.on[s], k.welt.idt[s], bs.gewichte(e["bester"], k)[s], bs.schwelle(e["bester"]))
    assert abs(100 * ((lang["konto"][-1]) ** (365.25 / 12 / (k.welt.tage[s.stop - 1] - k.welt.tage[s.start])) - 1) - tor["ergebnis"]["monat"]) < 1e-9
    assert lang["verkaeufe"] == tor["ergebnis"]["verkaeufe"]
print("OK 5: Beide Familien laufen ganz durch (echt und Zufallsmarkt), Konto gleich der langsamen Schleife")

# ------------------------------------------------------------------ 6 Strengere Regel: beide Vergleiche entscheiden, je mindestens 1.000 Suchen
gut = {"zufall": dict(p=0.0100, n=1000), "zusatzprobe": dict(p=0.05, n=1000)}
for f in ("geteiltes_konto", "trend_je_anlage", "irgendeine_neue"):
    assert all(zufall.urteil(f, gut).values())
    for schlecht in (dict(gut, zufall=dict(p=0.0101, n=1000)), dict(gut, zusatzprobe=dict(p=0.0501, n=1000)), dict(gut, zufall=dict(p=0.001, n=999)),
                     dict(gut, zusatzprobe=dict(p=0.001, n=999)), {"zufall": gut["zufall"]}, {"zusatzprobe": gut["zusatzprobe"]}, {}):
        assert not all(zufall.urteil(f, schlecht).values()), schlecht
assert zufall.urteil("rotation", {"zufall": dict(p=0.049, n=500)}) == {"zufall": True}         # alte Familien: Regel von damals

siegel.ORDNER = TMP / "siegel"
from sim.suche import __main__ as befehle
protokoll.aufschreiben(D.name, "suche", alle_d)
protokoll.speichere(D.name, "pruefen", dict(bestanden=True, gewaehlt=mitte, glatt_lernen=1.0, glatt_gesamt=1.0, gates=tor))


def versuch(zu):
    protokoll.speichere(D.name, "zufall", zu)
    return befehle.main(["siegel", "festschreiben", D.name])


for schlecht in (dict(gut, zufall=dict(p=0.02, n=1000)), dict(gut, zusatzprobe=dict(p=0.2, n=1000)), {"zufall": gut["zufall"]}, dict(gut, zusatzprobe=dict(p=0.01, n=500))):
    assert versuch(schlecht) == 2 and siegel.lies(D.name) is None, schlecht
assert versuch(gut) == 0
s = siegel.lies(D.name)
assert bs.aus_json(s["taktik"]) == mitte and s["geoeffnet"] is None and s["beleg"]["varianten"] == 18 and s["beleg"]["p_grenze"] == 0.01
assert befehle.main(["siegel", "öffnen", D.name]) == 2                                      # nicht committet: bleibt zu
print("OK 6: Neue Familien brauchen p <= 1 % mit 4 Wochen UND p <= 5 % mit 12 Wochen, je mindestens 1.000 Suchen, sonst bleibt das Siegel zu")

assert "app.trading212_client" not in sys.modules
print(f"\nALLE SUCHE-2-TESTS BESTANDEN ({time.time() - T0:.0f} s)")
