"""Tests für die zweite Runde der Taktik-Suche: Familie D „Geteiltes Konto“, Familie E „Trend je Anlage“, strengere Regel
für den Zufallsvergleich, Vergleiche für den Bericht, zweites Programm als Gegenprobe.
Künstliche Daten, kein Netzwerk, kein Broker.   Start:  python tests/test_suche2.py"""
import dataclasses, math, os, pathlib, sqlite3, sys, tempfile, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
T0 = time.time()
TMP = pathlib.Path(tempfile.mkdtemp())
os.environ["SUCHE_DIR"] = str(TMP / "suche")
os.environ["FORSCHUNG_DIR"] = str(TMP / "gibt-es-nicht")
os.environ["KERZEN_DB"] = str(TMP / "gibt-es-nicht.db")

import numpy as np
import pandas as pd

from sim.suche import bausteine as bs, daten, gegenprobe, kette, mutation as mu, protokoll, pruefung, rechner, siegel, suche, vergleich, welten, zufall, zukunft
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

# ------------------------------------------------------------------ 7 Vergleiche für den Bericht
von, bis = pruefung.PRUEFEN
W, h = bs.gewichte(mitte, etf), bs.schwelle(mitte)
for j in (2014, 2019):                                                                     # ohne Rundung gleich dem normalen Rechner
    k = pruefung.konto(W, etf, f"{j}-01-01", f"{j}-12-31", h)
    x = vergleich.kleines_konto(etf, W, h, 700.0, None, 0.0, jahre=[j])
    assert abs(x["monat"] - 100 * (k["_konto"][-1] ** (1 / 12) - 1)) < 1e-9 and abs(x["dd"] - k["dd"]) < 1e-9
    assert x["orders_jahr"] == len(rechner.einfach(etf.welt.on[(s := rechner.zeitraum(etf.welt.tage, f"{j}-01-01", f"{j}-12-31"))], etf.welt.idt[s],
                                                   pruefung._erste_zeile(W[:s.stop], s.start), h)["auftraege"])
fein, grob = (vergleich.kleines_konto(etf, W, h, 1000.0, st) for st in (vergleich.STELLEN, dict.fromkeys(vergleich.STELLEN, 0)))
genau = vergleich.kleines_konto(etf, W, h, 1000.0, None, 0.0)
assert abs(fein["monat"] - genau["monat"]) < 0.02 and fein["etfs"] > grob["etfs"] and grob["entfallen"] > 0      # Bruchteile reichen, ganze Anteile nicht
nur_nasdaq = pruefung.fest(etf, [0])
x = vergleich.kleines_konto(etf, nur_nasdaq, 0.0, 1000.0, dict.fromkeys(vergleich.STELLEN, 0), jahre=[2015])
assert x["orders_jahr"] == 0 and x["monat"] == 0                                           # ein Anteil kostet mehr, als da ist
x = vergleich.kleines_konto(etf, W, h, 200.0, ab_betrag=50.0)
assert x["etfs"] < fein["etfs"] and x["unter_50"] < vergleich.kleines_konto(etf, W, h, 200.0)["unter_50"]        # kleine Ziele fallen weg
t0 = daten.tag("2015-01-01")
bsp = {"_konto": np.array([1.1, 1.2, 0.9, 1.0, 1.3, 1.25]), "_tage": t0 + np.arange(6)}
assert vergleich.tief(bsp) == dict(dd=-25.000000000000007, hoch="2015-01-02", tief="2015-01-03", wieder="2015-01-05") or abs(vergleich.tief(bsp)["dd"] + 25) < 1e-9
assert [vergleich.tief(bsp)[n] for n in ("hoch", "tief", "wieder")] == ["2015-01-02", "2015-01-03", "2015-01-05"]
assert np.allclose(vergleich.im_abschnitt(bsp, "2015-01-03", "2015-01-04"), (100 * (1.0 / 1.2 - 1), -25.0))
v = vergleich.fenster(R, mitte, von, bis)
assert set(v) == {"D Geteiltes Konto", "Kandidat A", "H1", "Nasdaq halten", "halb Nasdaq, halb US-Anleihen", "feste Mischung aller fünf"}   # nie die Rotation allein
assert v["D Geteiltes Konto"]["voll"]["monat"] == pruefung.konto(W, etf, von, bis, h)["monat"] and v["Nasdaq halten"]["auftraege"]["zahl"] == 1
assert abs(v["Kandidat A"]["voll"]["monat"] - pruefung.konto(a_allein, etf, von, bis, 0.10)["monat"]) < 1e-12
x = vergleich.handelszeit(W, etf, von, bis, h)                                             # später handeln: von Hand mit der langsamen Schleife
s = rechner.zeitraum(etf.welt.tage, von, bis)
for name, on, idt, X in (("eroeffnung", etf.welt.on[s], etf.welt.idt[s], W[s]), ("schluss", etf.welt.on[s] * etf.welt.idt[s], np.ones_like(etf.welt.idt[s]), W[s]),
                         ("tag_spaeter", etf.welt.on[s], etf.welt.idt[s], W[s.start - 1:s.stop - 1])):
    e = rechner.einfach(on, idt, X, h)["konto"]
    assert np.allclose(e, x[name]["_konto"], rtol=1e-12), name
assert v["D Geteiltes Konto"]["zum_schluss"]["monat"] == x["schluss"]["monat"] != x["tag_spaeter"]["monat"] == v["D Geteiltes Konto"]["einen_tag_spaeter"]["monat"]
assert len(v["Kandidat A"]["verlauf"]) == 96 and list(v["Kandidat A"]["verlauf"])[0] == "2013-01"                          # jedes Konto mit allen Monatsständen
x = vergleich.startmonate(etf, mitte, "2011-01", "2018-01", bis)
assert x["zahl"] == len(x["je_start"]) == 85 and x["gate_doppelte_kosten"] <= x["gate"] <= x["gegen_halten"]
tor = pruefung.gates(D, mitte, etf, von, bis)                                              # Start 2013-01 = genau die Zahlen des Gates
assert x["je_start"]["2013-01"] == [pruefung._calmar(tor["ergebnis"]), pruefung._calmar(tor["doppelte_kosten"]), pruefung._calmar(tor["massstab"]["halten"]), pruefung._calmar(tor["massstab"]["mischung"])]
assert x["gate"] == sum(a > max(b, c) for a, _, b, c in x["je_start"].values()) and vergleich.startmonate(etf, mitte, "2019-06", "2020-06", bis)["zahl"] < 13      # unter einem Jahr zählt nicht
y = vergleich.nachbarn_ueber_halten(D, mitte, etf, von, bis)
assert y["zahl"] == len(D.nachbarn(mitte)) == 5 and y["besser"] == sum(n["calmar"] > max(x["je_start"]["2013-01"][2:]) for n in tor["nachbarn"])
x = vergleich.anderer_tag(R, mitte, (0, 10))
assert x[vergleich.ECHT, 0]["monat"] == v["D Geteiltes Konto"]["voll"]["monat"] != x[vergleich.ECHT, 10]["monat"]      # 0 Tage verschoben = D selbst
x = vergleich.gegen_a(R, vergleich.A)[vergleich.ECHT]
assert x["rendite"] == x["dd"] == x["calmar"] == 0.0                                        # A gegen sich selbst: nie besser
z_ = vergleich.abstand_zum_ziel(R, alle_e[:3], ziel=-100.0)[vergleich.ECHT]
assert z_[20]["zahl"] == 3 and z_[10]["treffer"] <= z_[15]["treffer"] <= z_[20]["treffer"]
print("OK 7: Kleines Konto ohne Rundung gleich dem Rechner, ganze Anteile reichen nicht, Vergleiche gleich den Einzelrechnungen")

# ------------------------------------------------------------------ 8 Zweites Programm (kein Import aus dem Werkzeug) gegen das Werkzeug, auf künstlichen Kursen
quelltext = pathlib.Path(gegenprobe.__file__).read_text(encoding="utf-8")
assert "from sim" not in quelltext and "import sim" not in quelltext


def roh2(symbol):
    d = roh(symbol)
    return d.assign(adj=d["close"]) if symbol in ("SXRV.DE", "SXR8.DE") else d              # im Kerzen-Archiv gibt es keinen bereinigten Kurs


R2 = daten._baue(roh2, daten.tag("2020-12-31"))
gegenprobe.DB, gegenprobe.DATEIEN = TMP / "kerzen.db", TMP
con = sqlite3.connect(gegenprobe.DB)
con.execute("CREATE TABLE kerzen (symbol TEXT, intervall TEXT, quelle TEXT, ts INTEGER, open REAL, close REAL)")
for s in ("^NDX", "^GSPC", "^GDAXI", "SXRV.DE", "SXR8.DE"):
    d = roh2(s)
    con.executemany("INSERT INTO kerzen VALUES (?, '1d', 'yahoo', ?, ?, ?)", [(s, int(t.timestamp()), float(o), float(c)) for t, o, c in zip(d.index, d["open"], d["close"])])
con.commit()
con.close()
for s in ("EXS1.DE", "4GLD.DE", "IUSM.DE", "XEON.DE"):
    roh2(s).to_csv(TMP / (s + ".csv.gz"), index_label="datum", compression="gzip")
lage, etf2 = gegenprobe.Lage("2020-12-31"), Korb(welten.handelswelt(R2))
assert [str(d) for d in lage.tage] == [str(daten.datum(t).date()) for t in etf2.welt.tage]
for name, regel, taktik in (("D", gegenprobe.soll_d, {"geteilt": {"anteil": 70, "monate": (6,), "anzahl": 2}, "schwelle": {"punkte": 5}}),
                            ("E", gegenprobe.soll_e, {"trend_je_anlage": {"laengen": (50, 150, 200), "gewichtung": "risiko"}, "geldmarkt": {}, "schwelle": {"punkte": 2}})):
    W2, h2 = bs.gewichte(taktik, etf2), bs.schwelle(taktik)
    a, b, n = gegenprobe.konto(lage, regel, von, bis, h2), pruefung.konto(W2, etf2, von, bis, h2), vergleich.auftraege(W2, etf2, von, bis, h2)
    assert abs(a["monat"] - b["monat"]) < 1e-9 and abs(a["dd"] - b["dd"]) < 1e-9, (name, a["monat"], b["monat"], a["dd"], b["dd"])
    assert (a["verkaeufe"], len(a["auftraege"])) == (n["verkaeufe"], n["zahl"]) and a["verkaeufe"] > 50, (name, a["verkaeufe"], len(a["auftraege"]), n["verkaeufe"], n["zahl"])
gegenprobe.SIEGEL, sys.argv = TMP / "gibt-es-nicht.json", ["gegenprobe.py", "--neu"]
assert gegenprobe.main() == 2                                                               # ab 2021 nur nach dem Öffnen des Siegels
print("OK 8: Das zweite Programm kommt für D und E auf dieselben Zahlen, Kurse ab 2021 gibt es dort nur mit geöffnetem Siegel")

# ------------------------------------------------------------------ 9 Ganze Kette (nur Information): tauscht die festen Teile von D nur für eine Rechnung aus
kette.A = dataclasses.replace(kette.A, raeume=[{"trend": {"laengen": [(20, 50, 100)]}, "schwankung": {"fenster": [40], "ziel": [10, 12]}, "schwelle": {"punkte": [20]}}])
kette.NUR_ROTATION = dataclasses.replace(kette.NUR_ROTATION, raeume=[{"rotation": {"monate": [(3,)], "anzahl": [1], "filter": ["plus"], "gewichtung": ["risiko"]},
                                                                      "geldmarkt": {}, "takt": {"takt": ["woche"]}, "schwelle": {"punkte": [5]}}])
# Gates für alle Varianten auf einmal = einzeln gerechnet. Damit auch welche bestehen, fallen die Anlagen in einer Welt unter allen Durchschnitten jeden Tag um 0,3 % mehr
w, ueber = etf.welt, bs.gewichte({"trend_je_anlage": {"laengen": (50, 150, 200), "gewichtung": "gleich"}, "schwelle": {"punkte": 2}}, etf) > 0
hart = Korb(welten.Welt("ohne Trend geht es abwärts", "", w.tage, w.rollen, w.klassen, w.on, w.idt * (1 - 0.003 * ~ueber), w.wert, w.sig, 1))
gezaehlt = []
for f, alle, k in ((D, alle_d, hart), (E, alle_e, etf)):
    x = kette.bestehen(f, k, von, bis)
    assert x == [pruefung.gates(f, t, k, von, bis)["bestanden"] for t in alle], f.name
    gezaehlt.append(sum(x))
assert 0 < gezaehlt[0] < 18, gezaehlt                                                      # bestandene und verfehlte Fälle dabei
vorher = suche.durchlauf(D, Z, np.random.default_rng(0))["statistik"]
e = kette.kette(Z, np.random.default_rng(0))
assert e["teil_a"]["trend"]["laengen"] == (20, 50, 100) and e["teil_rotation"]["takt"]["takt"] == "woche" and e["bester"]["schwelle"]["punkte"] == 10
assert np.isfinite(e["statistik"]) and e["statistik"] != vorher
assert bs.KANDIDAT_A["trend"]["laengen"] == (50, 150, 200) and suche.durchlauf(D, Z, np.random.default_rng(0))["statistik"] == vorher
print("OK 9: Die Kette sucht A und die Rotation auf jedem Markt neu und lässt D danach unverändert")

# ------------------------------------------------------------------ 10 Der ganze Weg durchs Siegel einmal auf künstlichen Kursen, damit der echte Lauf nicht mittendrin abstürzt
d = siegel.oeffnen(D.name, befehle.oeffne(D), git_pruefen=False)
gelesen = siegel.lies(D.name)                                                               # steht vollständig und lesbar in der Datei
assert gelesen["geoeffnet"] and gelesen["ergebnis"] == __import__("json").loads(__import__("json").dumps(d["ergebnis"]))
e = gelesen["ergebnis"]
assert e["zukunftsblick"] == "bestanden" and e["gates"]["von"] >= "2021-01-01" and e["bis"] == "2023-12-29"
assert e["vergleich"]["D Geteiltes Konto"]["voll"]["monat"] == e["gates"]["ergebnis"]["monat"] and set(e["vergleich"]) == set(v)
assert e["vergleich"]["D Geteiltes Konto"]["halb"]["monat"] == e["zusatz"]["einsatz_50"]["monat"] and e["vergleich"]["H1"]["voll"]["dd"] == e["h1"]["dd"]
x = welten.handelswelt(daten._baue(roh, daten.tag("2100-01-01"))).tage                      # nur Starts, nach denen noch mindestens 250 Handelstage kommen
soll = [str(m) for m in np.arange(np.datetime64("2021-01"), np.datetime64("2024-02")) if (x >= daten.tag(f"{m}-01")).sum() >= 250]
assert list(e["startmonate"]["je_start"]) == soll and e["startmonate"]["zahl"] == len(soll) > 20
assert list(e["anderer_tag"]) == ["1", "6", "11", "16"] and e["anderer_tag"]["1"]["monat"] == e["gates"]["ergebnis"]["monat"]
protokoll.speichere(D.name, "suche", dict(zukunftsblick="bestanden"))
protokoll.speichere(D.name, "zufall", {n: dict(x, mitte=0.0, p95=0.0) for n, x in gut.items()})
protokoll.speichere(D.name, "pruefen", dict(protokoll.lade(D.name, "pruefen"), liste=[1], zahl_bestanden=1))
assert "Versiegelte Zeit ab 2021" in befehle.bericht.text(D, R)
for nochmal in (lambda: siegel.oeffnen(D.name, befehle.oeffne(D), git_pruefen=False), lambda: siegel.festschreiben(D.name, mitte, gelesen["beleg"])):
    try:
        nochmal()
        raise AssertionError("zweites Mal erlaubt")
    except siegel.SiegelFehler:
        pass
print("OK 10: Siegel von D auf künstlichen Kursen geöffnet, Ergebnis vollständig gespeichert, ein zweites Mal ist gesperrt")

assert "app.trading212_client" not in sys.modules
print(f"\nALLE SUCHE-2-TESTS BESTANDEN ({time.time() - T0:.0f} s)")
