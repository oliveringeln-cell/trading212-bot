"""Tests für Suche 5 „Kandidat A auf Faktoren“: Lesen und Schneiden der French-Dateien, Gebühr, A ist dieselbe Funktion wie bei Oliver,
Konto ohne Zins gleich pruefung.konto, Zins auf beiden Seiten gleich und von Hand nachgerechnet, kein Blick in die Zukunft, Signal wirkt erst ab
dem Folgetag, erfundene Faktoren (Aufschlag, Gleichlauf), Probenwert und Auswahl, Eichung (ein erfundener Faktor mit großem Aufschlag besteht,
einer ohne nicht), Sperre vor der Anmeldung.
Künstliche Daten, kein Netzwerk, kein Broker.   Start:  python tests/test_suche5.py      (rund eine Minute)"""
import atexit, os, pathlib, shutil, sys, tempfile, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
T0 = time.time()
TMP = pathlib.Path(tempfile.mkdtemp())
atexit.register(shutil.rmtree, TMP, ignore_errors=True)
os.environ["SUCHE_DIR"] = str(TMP / "suche")
os.environ["FORSCHUNG_DIR"] = str(TMP / "forschung")
os.environ["KERZEN_DB"] = str(TMP / "gibt-es-nicht.db")

import numpy as np
import pandas as pd

from sim.suche import bausteine, faktor as fk, pruefung, quellen, rechner, runde5 as r5, siegel, vergleich
from sim.suche.welten import Korb

assert "app.trading212_client" not in sys.modules


# ------------------------------------------------------------------ künstliche French-Dateien (absichtlich bis 2023)
def handelstage(von, bis):
    t = pd.bdate_range(von, bis)
    return t[np.arange(len(t)) % 53 != 7]


TAGE = handelstage("1959-07-01", "2023-12-29")


def french_daten(seed=1, aufschlag_mom=0.0):
    r = np.random.default_rng(seed)
    n = len(TAGE)
    s = 0.009 * np.exp(0.5 * np.sin(np.arange(n) / 500))
    rf = np.round(np.full(n, 0.015), 3)
    mkt = r.normal(0.0004, s)
    monat = (TAGE.year * 12 + TAGE.month).to_numpy()
    welle = np.zeros(monat.max() + 1)
    e = r.normal(size=len(welle))
    for i in range(1, len(welle)):
        welle[i] = 0.9 * welle[i - 1] + 0.44 * e[i]
    mom = 1.1 * mkt + r.normal(0, 0.004, n) + 0.0003 * welle[monat] + aufschlag_mom / 100 / 252
    qual = 0.9 * mkt + r.normal(0, 0.003, n) + 0.00005
    m = pd.DataFrame({"Mkt-RF": np.round(100 * mkt - rf, 2), "SMB": 0.0, "HML": 0.0, "RF": rf}, index=TAGE)
    cols = ["SMALL LoPRIOR", "ME1 PRIOR2", "SMALL HiPRIOR", "BIG LoPRIOR", "ME2 PRIOR2", "BIG HiPRIOR"]
    p = pd.DataFrame(0.0, index=TAGE, columns=cols)
    p["BIG HiPRIOR"] = np.round(100 * mom, 2)
    p = p[p.index >= "1960-01-04"]
    cols = ["SMALL LoOP", "ME1 OP2", "SMALL HiOP", "BIG LoOP", "ME2 OP2", "BIG HiOP"]
    o = pd.DataFrame(0.0, index=TAGE, columns=cols)
    o["BIG HiOP"] = np.round(100 * qual, 4)
    o = o[o.index >= "1975-01-02"]
    return {fk.DATEIEN["markt"]: m, fk.DATEIEN[fk.MOM][0]: p, fk.DATEIEN[fk.QUAL][0]: o}


DATEN = french_daten()
quellen.lies_french = lambda name: DATEN[name].copy()
d = fk.roh()
assert d.index[0] == pd.Timestamp("1960-01-04") and d.index[-1] <= pd.Timestamp("2020-12-31") and d.index[-1] >= pd.Timestamp("2020-12-24")
assert d["qual"].isna().sum() == (d.index < "1975-01-02").sum() and d.loc["1975-01-02":, "qual"].notna().all()
assert np.allclose(d["mkt"], (DATEN[fk.DATEIEN["markt"]]["Mkt-RF"] + DATEN[fk.DATEIEN["markt"]]["RF"]).loc[d.index])
try:
    fk.roh("2021-01-04")
    raise AssertionError("Zeit ab 2021 hätte versiegelt sein müssen")
except siegel.SiegelFehler:
    pass
kaputt = {**DATEN, fk.DATEIEN[fk.MOM][0]: DATEN[fk.DATEIEN[fk.MOM][0]].drop(pd.Timestamp("1990-03-06"))}
quellen.lies_french = lambda name: kaputt[name].copy()
try:
    fk.roh()
    raise AssertionError("fehlender Tag beim Momentum hätte auffallen müssen")
except ValueError:
    pass
quellen.lies_french = lambda name: DATEN[name].copy()
print("OK 1: French-Dateien werden Ende 2020 abgeschnitten, ab 2021 versiegelt, Qualität erst ab ihrem ersten Tag, ein fehlender Tag fällt auf")

# ------------------------------------------------------------------ Gebühr
t = d.index.to_numpy().astype("datetime64[D]").astype(np.int64)
x = fk.netto(np.zeros(len(t)), 0.30, t)
assert abs(np.prod(1 + x / 100) - (1 - 0.003) ** ((t[-1] - t[0] + 1) / 365.25)) < 1e-12
R = fk.reihen(d)
assert abs(R[fk.MOM].close[-1] / R[fk.MOM].close[0] - np.prod(1 + fk.netto(d["mom"].to_numpy(), 0.30, t) / 100)) < 1e-9
h = d.loc["1975-01-02":]
assert abs(R[fk.HALB].close[-1] / R[fk.HALB].close[0] - np.prod(1 + fk.netto(((h["mom"] + h["qual"]) / 2).to_numpy(), 0.30, t[-len(h):]) / 100)) < 1e-9
assert fk.GEBUEHR == {fk.MOM: 0.30, fk.QUAL: 0.30, fk.HALB: 0.30, fk.MARKT: 0.07}
print("OK 2: Gebühr je Kalendertag genau 0,30 % (Faktoren) und 0,07 % (Markt) im Jahr, die Hälfte ist das Mittel der Tagesrenditen")

# ------------------------------------------------------------------ A ist Olivers Funktion, Konto ohne Zins = pruefung.konto
assert fk.A is vergleich.A and fk.A == {**bausteine.KANDIDAT_A, "schwelle": {"punkte": 10}} and fk.H_A == 0.10
assert len(fk.NACHBARN) == 8 and all(set(n) == set(fk.A) for n in fk.NACHBARN)
for b, s in fk.VARIANTEN:
    w = fk.variante(R, b, s)
    W = fk.gewichte_a(w)
    assert np.array_equal(W, bausteine.gewichte(vergleich.A, Korb(w)), equal_nan=True)
    zf = fk.zinsfaktor(w, R["zins"])
    for von, bis in (pruefung.PRUEFEN, (fk.erster_tag(w), "2012-12-31")):
        k1, k2 = fk.konto(w, W, zf, von, bis), pruefung.konto(W, Korb(w), von, bis, fk.H_A)
        assert np.array_equal(k1["_konto"], k2["_konto"]) and k1["calmar"] == k2["calmar"] and k1["verkaeufe"] == k2["verkaeufe"]
        c = fk.calmar(k1["_konto"][:, None], k1["_tage"])[0]
        assert abs(c - k1["calmar"]) < 1e-12 and abs(fk.jahre_plus(k1["_konto"][:, None], k1["_tage"])[0] - k1["jahre_plus"]) < 1e-12
# Signal vom Markt: Trend und Schwankung kommen nur aus der Marktreihe
w_m, w_s = fk.variante(R, fk.MOM, "markt"), fk.variante(R, fk.MOM, "selbst")
markt = fk.welt(R[fk.MARKT], R[fk.MARKT])
i = np.searchsorted(markt.tage, w_m.tage)
assert np.array_equal(fk.gewichte_a(w_m)[:, 0], fk.gewichte_a(markt)[i, 0]) and not np.array_equal(fk.gewichte_a(w_m), fk.gewichte_a(w_s))
print("OK 3: A ist vergleich.A und bausteine.gewichte, das Konto ohne Zins ist auf den Tag pruefung.konto, Signal vom Markt ist das Soll von A auf dem Markt")

# ------------------------------------------------------------------ Zins: auf beiden Seiten derselbe, von Hand nachgerechnet
for b in fk.BASIS:
    w = fk.variante(R, b, "selbst")
    zf, zm = fk.zinsfaktor(w, R["zins"]), fk.zinsfaktor(markt, R["zins"])
    j = np.searchsorted(markt.tage, w.tage)
    assert np.allclose(zf[1:], zm[j[1:]]) and np.allclose(zf[1:], 1.00015)
E, _, _, s = fk.lauf(w.on, w.idt, np.zeros((w.T, 1)), zf, w.tage, *pruefung.PRUEFEN, 0.1, mit_zins=True)
assert np.allclose(E[:, 0], np.cumprod(np.concatenate([[1.0], zf[s][1:]])))


def von_hand(on, W, z, h, kosten):
    """Bargeld mit Zins, Stücke mit Kurs, gehandelt zum Schluss, erst ab h Abstand, Soll 0 = alles verkaufen."""
    bar, H, out, c2 = 1.0, 0.0, [], kosten / 200
    for t in range(len(on)):
        if t:
            bar *= z[t]
        H *= on[t]
        G = bar + H
        D = W[t] * G - H
        if abs(D) > h * G or (W[t] == 0 and H > 0):
            if D < 0:
                bar, H = bar - D * (1 - c2), H + D
            else:
                D = min(D, bar / (1 + c2))
                bar, H = bar - D * (1 + c2), H + D
        out.append(bar + H)
    return np.array(out)


w = fk.variante(R, fk.QUAL, "selbst")
zf = fk.zinsfaktor(w, R["zins"])
zf2 = zf * (1 + 0.0002 * np.sin(np.arange(w.T) / 30))                         # Zins, der sich bewegt
W = pruefung._erste_zeile(fk.gewichte_a(w), 0)
s = rechner.zeitraum(w.tage, *pruefung.PRUEFEN)
for z, mit in ((zf2, True), (np.ones(w.T), False)):
    E = fk.lauf(w.on, w.idt, fk.gewichte_a(w), z, w.tage, *pruefung.PRUEFEN, 0.10, mit_zins=mit)[0][:, 0]
    X = pruefung._erste_zeile(fk.gewichte_a(w)[:s.stop], s.start)[:, 0]
    assert np.allclose(E, von_hand(w.on[s, 0], X, z[s], 0.10, 0.1), rtol=1e-10)
print("OK 4: Zins: A auf dem Faktor und A auf dem Markt bekommen denselben Tageszins, das Konto mit Zins stimmt mit einer Rechnung von Hand überein")

# ------------------------------------------------------------------ kein Blick in die Zukunft, Signal wirkt erst ab dem Folgetag
for b, s in fk.VARIANTEN:
    w = fk.variante(R, b, s)
    W = fk.gewichte_a(w)
    tag_d = 5000 if b == fk.MOM else 3000
    stich = fk.datum(w.tage[tag_d])
    d2 = d.copy()
    d2.loc[d2.index == stich, ["mom", "qual", "mkt"]] = -25.0                     # ein Absturz an genau einem Tag
    w2 = fk.variante(fk.reihen(d2), b, s)
    W2 = fk.gewichte_a(w2)
    assert np.array_equal(W2[:tag_d + 1], W[:tag_d + 1], equal_nan=True), (b, s)  # das Soll am Tag des Absturzes kennt ihn noch nicht
    assert not np.array_equal(W2[tag_d + 1:tag_d + 30], W[tag_d + 1:tag_d + 30], equal_nan=True), (b, s)   # erst ab dem nächsten Tag
    d3 = d.copy()
    d3.loc[d3.index > stich, ["mom", "qual", "mkt"]] *= -1                        # ganz andere Zukunft
    w3 = fk.variante(fk.reihen(d3), b, s)
    assert np.array_equal(fk.gewichte_a(w3)[:tag_d + 1], W[:tag_d + 1], equal_nan=True)
    k, k3 = (fk.konto(x, fk.gewichte_a(x), fk.zinsfaktor(x, R["zins"]), "1980-01-01", "2020-12-31") for x in (w, w3))
    n = int(np.searchsorted(k["_tage"], w.tage[tag_d], side="right"))
    assert np.array_equal(k["_konto"][:n], k3["_konto"][:n])
# Handel zum Schluss des Handelstags: Am Tag nach dem Signal verdient die neue Position noch nichts
w = fk.variante(R, fk.MOM, "selbst")
W = np.zeros((w.T, 1))
W[3000:, 0] = 1.0
E = fk.lauf(w.on, w.idt, W, np.ones(w.T), w.tage, fk.datum(w.tage[2990]), "2020-12-31", 0.0, 0.0)[0][:, 0]
assert E[10] == 1.0 and abs(E[11] - w.on[3001, 0]) < 1e-12                      # gekauft zum Schluss von Tag 3000, Rendite ab Tag 3001
print("OK 5: Absturz an einem Tag ändert das Soll erst ab dem nächsten Handelstag, andere Zukunft ändert nichts davor, gekauft wird zum Schluss")

# ------------------------------------------------------------------ erfundene Faktoren
E0 = fk.Erfinder(d)
rng = np.random.default_rng(3)
for aufschlag in (0.0, 6.0):
    a = [fk.Erfinder(E0.ziehe(rng, 20, aufschlag)).echter_aufschlag(n) for n in ("mom", "qual") for _ in range(3)]
    assert max(abs(x - aufschlag) for x in a) < 0.8, (aufschlag, a)
z = E0.ziehe(np.random.default_rng(4), 60)
assert np.array_equal(z["mkt"], d["mkt"]) and np.array_equal(z["rf"], d["rf"]) and z["qual"].isna().sum() == d["qual"].isna().sum()
for n in ("mom", "qual"):
    e = fk.Erfinder(z)
    for y in (1980, 2000, 2015):
        i = np.flatnonzero(E0.jahr == y)
        assert abs(e.teile[n]["b"][i[0]] - E0.teile[n]["b"][i[0]]) < 0.12 and abs(e.teile[n]["s"][i[0]] / E0.teile[n]["s"][i[0]] - 1) < 0.15
q = d["qual"].notna().to_numpy()
echt = np.corrcoef(E0.teile["mom"]["z"][q], E0.teile["qual"]["z"][q])[0, 1]
e = fk.Erfinder(z)
erf = np.corrcoef(e.teile["mom"]["z"][q], e.teile["qual"]["z"][q])[0, 1]
assert abs(erf - echt) < 0.1
assert abs(fk.Erfinder(d, "fest").echter_aufschlag("mom") - E0.echter_aufschlag("mom")) < 3
print("OK 6: Erfundene Faktoren: Aufschlag wie bestellt (0 und 6 % im Jahr), Markt und Zins echt, Beta und Restschwankung je Jahr wie beim echten")

# ------------------------------------------------------------------ Probenwert und Auswahl von Hand
x = np.zeros((2, 6, 2))
x[0] = [[0.1, 0.2], [0.3, -0.1], [0.05, 0.05], [0.4, 0.4], [-1, 1], [0.2, 0.3]]
x[1] = [[0.1, 0.2], [0.3, 0.1], [0.05, 0.05], [0.4, -0.01], [1, 1], [0.2, 0.3]]
w, v = r5.probenwert(x[0])
assert abs(w - 0.4) < 1e-12 and v == 3
assert r5.waehle(x) == 5                              # 3 fällt mit Zins durch, 1 ohne, 4 ohne Zins
assert r5.waehle(-np.abs(x) - 0.01) is None and r5.probenwert(-np.abs(x[0]))[0] == -np.inf
print("OK 7: Probenwert (beste Variante, nur wenn vorn in beiden Zeiträumen) und Auswahl (dazu mit beiden Zinsannahmen) stimmen von Hand")

# ------------------------------------------------------------------ Eichung im Kleinen: großer Aufschlag besteht, keiner nicht
zz = r5.zeitpunkte(R)
M = r5.Markt(R, zz)
rng = np.random.default_rng(7)
null = np.stack([r5.vorspruenge([E0.ziehe(rng, 60)], M, zz)[0] for _ in range(9)])
marke = [probenwert_max for probenwert_max in (r5.probenwert(null[:, zi])[0].max() for zi in range(2))]
gut = np.stack([r5.vorspruenge([E0.ziehe(rng, 60, 20.0)], M, zz)[0] for _ in range(2)])
for zi in range(2):
    assert (r5.probenwert(gut[:, zi])[0] > marke[zi]).all(), (zi, r5.probenwert(gut[:, zi])[0], marke)
assert all(r5.waehle(g) is not None for g in gut)
ohne = r5.vorspruenge([E0.ziehe(rng, 60, 0.0)], M, zz)[0]
assert not all(r5.probenwert(ohne[zi])[0] > marke[zi] for zi in range(2))
# und die echten (künstlichen) Faktoren laufen durch dieselbe Rechnung
echt = r5.vorspruenge([d], M, zz)[0]
assert echt.shape == (2, 6, 2) and np.isfinite(echt).all()
g = r5.gates([fk.variante(R, fk.MOM, "selbst")], [R], M)
assert set(g["tor"]) == {"calmar", "dd", "jahre", "nachbarn", "kosten2", "trades"} and g["wert"]["nachbarn"].shape == (1, 8)
k = fk.konto(fk.variante(R, fk.MOM, "selbst"), fk.gewichte_a(fk.variante(R, fk.MOM, "selbst")), fk.zinsfaktor(fk.variante(R, fk.MOM, "selbst"), R["zins"]), *pruefung.PRUEFEN)
assert bool(g["tor"]["dd"][0]) == (k["dd"] >= -20) and bool(g["tor"]["trades"][0]) == (k["verkaeufe"] >= 30) and abs(g["wert"]["calmar"][0] - k["calmar"]) < 1e-12
print("OK 8: Eichung im Kleinen: Faktoren mit 20 % Aufschlag im Jahr schlagen alle neun ohne Aufschlag, mit und ohne Zins; einer ohne Aufschlag nicht. Gates rechnen")

# ------------------------------------------------------------------ Sperre vor der Anmeldung
leer = TMP / "protokoll.csv"
leer.write_text("datum;wer;familie;idee;varianten;kosten_pct_rundreise;kandidat;ergebnis_pruefen;zufall_p;siegel_geoeffnet;ergebnis_versiegelt;urteil\n", encoding="utf-8")
assert not r5.angemeldet(leer) and r5.angemeldet()
alt, r5.PROTOKOLL = r5.PROTOKOLL, leer
import contextlib, io
with contextlib.redirect_stdout(io.StringIO()) as aus:
    assert r5.main(["rechnen"]) == 1
assert "noch nicht im Suchprotokoll" in aus.getvalue() and not (TMP / "suche" / r5.FAMILIE / "rechnung.json").exists()
r5.PROTOKOLL = alt
print("OK 9: Ohne Zeile im Suchprotokoll rechnet das Werkzeug nicht, die echte Zeile ist da")

print(f"\nALLE 9 TESTS ZU SUCHE 5 BESTANDEN ({time.time() - T0:.0f} s)")
