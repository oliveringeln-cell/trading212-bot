"""Tests für Suche 8 „Bitcoin neben A“: Siegel-Schnitt der Stundenkurse, drei Kurse je Werktag mit Sommerzeit und Wochenende, Soll von Hand, Umrechnung auf Xetra-Tage mit
Dollarkurs und Gebühr, Rechner (wie bisher bei festem Anteil, schnell gegen langsam, Vorrang von A, nie Kredit), gleicher größter Rücksetzer, Abschlag auf den Kursanstieg,
erfundene Märkte, beide Proben, Gates gegen eine einfache Nachrechnung, kein Blick in die Zukunft, Sperre vor der Anmeldung, einmal alles von vorn bis hinten.
Künstliche Daten, kein Netzwerk, kein Broker.   Start:  python tests/test_suche8.py"""
import atexit, contextlib, io, json, os, pathlib, re, shutil, sys, tempfile, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
T0 = time.time()
TMP = pathlib.Path(tempfile.mkdtemp())
atexit.register(shutil.rmtree, TMP, ignore_errors=True)                         # hinterlässt nichts
os.environ["SUCHE_DIR"] = str(TMP / "suche")
os.environ["FORSCHUNG_DIR"] = str(TMP / "forschung")
os.environ["KERZEN_DB"] = str(TMP / "gibt-es-nicht.db")

import numpy as np
import pandas as pd

from sim.suche import bitcoin as bc, daten, protokoll, quellen, rechner, runde8 as r8, runde8_siegel as r8s, runde8_text as rt, siegel, standbein as sb, zweiter_platz as zp
from sim.suche.bausteine import schwankung_je_jahr, ueber_durchschnitt
from sim.suche.welten import Korb, handelswelt
from sim.suche.zweiter_platz import Platz, Wege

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


def stunden(bis="2021-06-30 23:00"):
    """Erfundenes Bitcoin: 80 % Schwankung im Jahr, gute und schlechte Jahre im Wechsel, absichtlich über das Siegel hinaus."""
    t = pd.date_range("2011-08-18 12:00", bis, freq="h", tz="UTC")
    r, i = np.random.default_rng(12), np.arange(len(t))
    c = 10 * np.exp(np.cumsum(r.normal(0.9 / 8766 + 1.8 / 8766 * np.sign(np.sin(i / 1700)), 0.0085 * np.exp(0.4 * np.sin(i / 800)))))
    o = np.concatenate([[10.0], c[:-1]]) * np.exp(r.normal(0, 0.0004, len(t)))
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c), low=np.minimum(o, c), close=c, volume=1.0), index=t)


quellen.lies_forschung = roh
R = daten.reihen()
SIEGEL = daten.tag("2021-01-01")
rng = np.random.default_rng(8)
ALLE = stunden()

# ------------------------------------------------------------------ 1 Daten: nie nach dem Siegel fragen, beim Speichern abschneiden, spätere Kurse ablehnen
fragen = []


def boerse(kurse):
    """Ersatz für die Schnittstelle: antwortet nur auf das, wonach gefragt wird, und merkt sich jede Frage."""
    def hole(url):
        a, b = (int(x) for x in re.search(r"start=(\d+)&end=(\d+)", url).groups())
        fragen.append((a, b))
        d = kurse[(kurse.index >= pd.Timestamp(a, unit="s", tz="UTC")) & (kurse.index <= pd.Timestamp(b, unit="s", tz="UTC"))]
        return json.dumps(dict(data=dict(ohlc=[dict(timestamp=str(int(t.timestamp())), **{k: repr(float(v)) for k, v in z.items()}) for t, z in d.iterrows()]))).encode()
    return hole


d = bc.stundenkerzen(pd.Timestamp("2020-09-01", tz="UTC"), pd.Timestamp("2020-12-31 23:00", tz="UTC"), boerse(ALLE), pause=0)
assert len(d) == 122 * 24 and max(b for _, b in fragen) == 1609455600 and len(fragen) == 3 and np.array_equal(d["close"], ALLE["close"].loc[d.index])
b = bc._ablegen("BITSTAMP_1h", ALLE, "Test")
assert b["bis"].startswith("2020-12-31 23:00") and bc.lies("BITSTAMP_1h").index[-1] == pd.Timestamp("2020-12-31 23:00", tz="UTC")
bc._ablegen("BITSTAMP_1h", ALLE, "Test")                                        # zweites Mal: die alte Datei wird aufgehoben, nicht überschrieben
assert len(list((bc.ordner() / "alt").rglob("BITSTAMP_1h.csv.gz"))) == 1
ALLE.iloc[-9000:].to_csv(bc.ordner() / "BOESE.csv.gz", index_label="zeit", compression="gzip")
for name, fehler in (("BOESE", ValueError), ("FEHLT", FileNotFoundError)):
    try:
        bc.lies(name)
        raise AssertionError(f"{name} hätte scheitern müssen")
    except fehler:
        pass
d = bc.lies("BITSTAMP_1h")
try:
    bc.kurse(d.drop(d.index[5000]))
    raise AssertionError("eine fehlende Stunde hätte auffallen müssen")
except ValueError:
    pass
print("OK 1: Gefragt wird nie nach Kursen ab 2021, gespeichert nur bis Ende 2020, eine Datei mit späteren Kursen und eine Lücke fallen auf")

# ------------------------------------------------------------------ 2 Drei Kurse je Werktag, deutsche Zeit, Wochenende
k = bc.kurse(d)
hiesig = d.tz_convert("Europe/Berlin")
ln9, ln17, ln22 = (x[:, 0] for x in bc.verlauf(k.schritte))
for tag in ("2013-03-28", "2013-04-02", "2016-07-15", "2016-07-18", "2019-10-25", "2019-10-28", "2020-12-31"):          # auch rund um die Zeitumstellung
    i = int(np.flatnonzero(k.tage == daten.tag(tag))[0])
    p17 = hiesig.loc[f"{tag} 17:00"]
    for ln, p in ((ln9, hiesig["open"].loc[f"{tag} 09:00"]), (ln17, (p17["open"] + p17["close"]) / 2), (ln22, hiesig["close"].loc[f"{tag} 21:00"])):
        assert abs(k.start * np.exp(ln[i]) / p - 1) < 1e-9, tag
wt = (k.tage + 3) % 7
assert wt.max() == 4 and (np.diff(k.tage)[wt[1:] > 0] == 1).all() and k.tage[-1] == SIEGEL - 1
assert set(np.unique(k.stunden[1:, 1:])) == {8.5, 4.5} and set(np.unique(k.stunden[1:, 0][wt[1:] > 0])) == {11.0} and set(np.unique(k.stunden[1:, 0][wt[1:] == 0])) == {58.0, 59.0, 60.0}
print("OK 2: Kurse um 9, 17:30 und 22 Uhr deutscher Zeit stimmen auch über die Zeitumstellung, das ganze Wochenende steckt im Montag")

# ------------------------------------------------------------------ 3 Soll: gleich den Bausteinen von A, gleich der Handrechnung, viele Märkte auf einmal wie einzeln
S = bc.soll(ln22[:, None], r8.REGELN)[:, 0]
p = np.exp(ln22)
for n in rng.integers(200, len(p), 60):
    x = p[:n + 1]
    for j, q in enumerate(r8.REGELN):
        if n < max(q.laengen):
            continue
        a = np.mean([x[-1] > x[-m:].mean() for m in q.laengen])
        s = np.std(np.diff(np.log(x[-q.fenster - 1:])), ddof=1) * 252 ** 0.5 * 100
        assert abs(S[n, j] - a * (1 if q.ziel is None else min(1, q.ziel / s))) < 1e-9, (n, j)
alt = sum(ueber_durchschnitt(p, n) for n in (50, 150, 200)) / 3 * np.minimum(1, 20 / np.nan_to_num(schwankung_je_jahr(p, 20), nan=np.inf))
assert np.allclose(S[199:, 0], alt[199:], atol=1e-9) and (S[:199, :2] == 0).all()
viele = np.stack([ln22, ln22[::-1] * 0.5, rng.normal(0, 0.05, len(ln22)).cumsum()], 1)
assert all(np.allclose(bc.soll(viele)[:, i], bc.soll(viele[:, [i]])[:, 0], atol=1e-9) for i in range(3))
print("OK 3: Das Soll ist genau die Regel von A, auch für alle Nachbarn von Hand nachgerechnet")

# ------------------------------------------------------------------ 4 Bitcoin auf den Xetra-Tagen, in Euro und nach Gebühr
L = r8.Lage(R)
lang = L.lang
w = bc.wege(k, k.schritte, lang, R)
fx, tage = R["eur_je_usd"], lang.tage
for t in (1, 2, 3, 500, 501, 502, 503, 504, 1200, lang.T - 1):
    heute, davor = (str(daten.datum(tage[i]).date()) for i in (t, t - 1))
    p17 = [(hiesig["open"].loc[f"{x} 17:00"] + hiesig["close"].loc[f"{x} 17:00"]) / 2 for x in (davor, heute)]
    p9 = hiesig["open"].loc[f"{heute} 09:00"]
    f = [fx.close[np.searchsorted(fx.tage, x, side="right") - 1] for x in (tage[t - 1], tage[t] - 1, tage[t])]
    assert abs(w.on[t, 0] - p9 * f[1] / (p17[0] * f[0]) * 0.99 ** ((tage[t] - tage[t - 1]) / 365.25)) < 1e-9 and abs(w.idt[t, 0] - p17[1] * f[2] / (p9 * f[1])) < 1e-9
    i = int(np.flatnonzero(k.tage < tage[t])[-1])                                                              # Soll vom letzten Werktag davor, montags also vom Freitag
    assert np.array_equal(w.soll[t, 0], S[i, :2])
assert abs(np.log(bc.wege(k, k.schritte, lang, R, 0.0).on / w.on).sum() + np.log(0.99) * (tage[-1] - lang.korb.welt.tage[np.searchsorted(lang.korb.welt.tage, tage[0]) - 1]) / 365.25) < 1e-9
print("OK 4: Nacht, Wochenende und Tag in Euro, Gebühr nach Kalendertagen, Soll vom Werktag davor")

# ------------------------------------------------------------------ 5 Rechner: bei festem Anteil genau der aus Suche 6, sonst gleich einer langsamen Schleife
st = L.st["2013–2020"]


def einfach(st, p, on2, idt2, soll2, lam=1.0, kosten=zp.KOSTEN, mit_zins=False):
    """Langsame Schleife mit eigener Buchführung: ein Konto, ein Auftrag nach dem anderen."""
    h1, h2 = kosten[0] / 200, kosten[1] / 200
    nasdaq = zweite = 0.0
    bar, konto, auftraege, tief = 1.0, [], [], 0.0
    for t in range(st.T):
        nasdaq, zweite, bar = nasdaq * float(st.on[t]), zweite * float(on2[t]), bar * (float(st.zins[t, 1]) if mit_zins else 1.0)
        alles = nasdaq + zweite + bar
        will = {1: float(st.soll[t]) * p.einsatz * lam, 2: float(soll2[t]) * p.platz * lam}
        ist, grenze, delta = {1: nasdaq / alles, 2: zweite / alles}, {1: 0.10 * p.einsatz * lam, 2: p.schwelle * p.platz * lam}, {}
        for n in (1, 2):
            d = will[n] - ist[n]
            delta[n] = d * alles if abs(d) > grenze[n] or (will[n] == 0 and ist[n] > 0) else 0.0
        v2 = -min(delta[2], 0.0)
        if delta[1] < 0:
            nasdaq, bar = nasdaq + delta[1], bar - delta[1] * (1 - h1)
            auftraege.append((t, 1, delta[1] / alles))
        zweite, bar = zweite - v2, bar + v2 * (1 - h2)
        if delta[1] > 0:
            fehlt = delta[1] * (1 + h1) - bar
            if fehlt > 0:
                raus = min(zweite, fehlt / (1 - h2))
                zweite, bar, v2 = zweite - raus, bar + raus * (1 - h2), v2 + raus
            kauf = min(delta[1], max(bar, 0.0) / (1 + h1))
            nasdaq, bar = nasdaq + kauf, bar - kauf * (1 + h1)
            auftraege.append((t, 1, kauf / alles))
        if v2 > 0:
            auftraege.append((t, 2, -v2 / alles))
        if delta[2] > 0:
            kauf = min(delta[2], max(bar, 0.0) / (1 + h2))
            zweite, bar = zweite + kauf, bar - kauf * (1 + h2)
            auftraege.append((t, 2, kauf / alles))
        nasdaq, zweite = nasdaq * float(st.idt[t]), zweite * float(idt2[t])
        konto.append(nasdaq + zweite + bar)
        tief = min(tief, nasdaq, zweite, bar)
    return np.array(konto), auftraege, tief


for platz in (0.1, 0.3):
    on, idt = st.andere["gold"]
    for lam in (0.6, 1.0, 1 / (0.5 + platz)):
        x = sb.rechne(st, [sb.Aufteilung("x", 0.5, fest=platz)], on[:, None, None], idt[:, None, None], None, lam, kosten=zp.KOSTEN, schwelle2=0.1 * platz)
        y = zp.rechne(st, [Platz("x", platz)], zp.fest(on, idt), lam)
        assert all(np.allclose(x[f], y[f], atol=1e-11) for f in ("monat", "dd", "verkaeufe", "umsatz_a", "umsatz_zwei"))
x, y = sb.rechne(st, [sb.NUR_A]), zp.rechne(st, [zp.NUR_A], w.tage(rechner.zeitraum(tage, *r8.PRUEFEN)))
assert np.array_equal(x["monat"], y["monat"]) and np.array_equal(x["dd"], y["dd"]) and zp.massstab(st) == sb.massstab(st)
kurz, schlimm, zahl = st.teil("2014-01-01", "2016-12-31"), 0.0, 0
V = [*r8.VARIANTEN, Platz("groß", 0.5, 1), Platz("grobe Schwelle", 0.4, 0, schwelle=0.3)]
W = Wege(np.exp(rng.normal(0, 0.02, (kurz.T, 3))), np.exp(rng.normal(0, 0.03, (kurz.T, 3))), rng.choice([0, 1 / 3, 2 / 3, 1], (kurz.T // 15 + 1, 3, 2)).repeat(15, 0)[:kurz.T] * rng.uniform(0.3, 1, (kurz.T, 3, 2)))
lam = rng.uniform(0.5, 1.0, (3, len(V))) * [min(1.6, q.lam_max) for q in V]
for zins in (False, True):
    b = zp.rechne(kurz, V, W, lam, mit_zins=zins, buch=True)
    for n in range(3):
        for v, q in enumerate(V):
            konto, auf, tief = einfach(kurz, q, W.on[:, n], W.idt[:, n], W.soll[:, n, q.regel], lam[n, v], mit_zins=zins)
            schlimm, zahl = max(schlimm, np.abs(konto - b["konto"][:, n, v]).max()), zahl + 1
            assert tief > -1e-12, "Kredit oder Leerverkauf"
            assert b["verkaeufe"][n, v] == sum(d < -rechner.REST for _, _, d in auf)
            for nr, feld in ((1, "umsatz_a"), (2, "umsatz_zwei")):
                assert abs(sum(abs(d) for _, a, d in auf if a == nr) / kurz.jahre / 2 - b[feld][n, v]) < 1e-9
            e = np.concatenate([[1.0], konto])
            assert abs(b["dd"][n, v] - 100 * (e / np.maximum.accumulate(e) - 1).min()) < 1e-9 and abs(b["monat"][n, v] - 100 * (konto[-1] ** (1 / 12 / kurz.jahre) - 1)) < 1e-9
assert schlimm < 1e-11 and zahl == 48
print(f"OK 5: Rechner bei festem Anteil wie in Suche 6, mit wechselndem Soll gleich der langsamen Schleife ({zahl} Konten, größte Abweichung {schlimm:.0e}), nie Kredit")

# ------------------------------------------------------------------ 6 Gleicher größter Rücksetzer
E = r8.Echt(L)
st, w13 = E["2013–2020"]
m = L.mass["2013–2020"]
g = zp.gleicher_ruecksetzer(st, r8.VARIANTEN, w13, m["dd"])
assert (g["dd"] >= m["dd"] - 0.0101).all() and all(g["lam"][0, i] <= q.lam_max * (1 + 1e-12) for i, q in enumerate(r8.VARIANTEN))
y = zp.rechne(st, r8.VARIANTEN, w13, g["lam"])
assert np.allclose(y["monat"], g["monat"], atol=1e-12) and np.allclose(E.vorsprung("2013–2020")[0], g["monat"][0] - m["monat"], atol=1e-12)
for v in (1, 5):                                                                                              # feines Raster: keine andere Größe passt und bringt spürbar mehr
    gitter = np.minimum(np.linspace(0.8, 1.2, 401) * g["lam"][0, v], r8.VARIANTEN[v].lam_max)[:, None]
    y = zp.rechne(st, [r8.VARIANTEN[v]], Wege(np.repeat(w13.on, 401, 1), w13.idt, w13.soll), gitter)
    assert abs(y["monat"][:, 0][y["dd"][:, 0] >= m["dd"] - 0.01].max() - g["monat"][0, v]) < 0.01
assert abs(zp.vorsprung(st, [zp.NUR_A], w13)[0, 0]) < 1e-9 and zp.gleicher_ruecksetzer(st, [zp.NUR_A], None, -99.0)["lam"][0, 0] == 2.0
print("OK 6: Das Depot wird so groß gestellt, dass der größte Rücksetzer dem von A gleicht, höchstens 100 % des Geldes. A gegen sich selbst: null")

# ------------------------------------------------------------------ 7 Abschlag auf den Kursanstieg
zins = L.zins
ganz = bc.mehrertrag(k, zins, *r8.PRUEFEN)
z = (k.tage >= daten.tag("2013-01-01")) & (k.tage < SIEGEL)
jahre = k.stunden[z].sum() / 24 / 365.25
roh_ = np.exp(k.schritte[z].sum(1)) - 1
assert abs(jahre - 8) < 0.02 and abs(ganz - (roh_ - zins[z]).sum() / jahre) < 1e-12
for a in (0.5, 0.25, 0.0):
    c = bc.abschlag_fuer_anteil(k, zins, *r8.PRUEFEN, a)
    x = bc.abziehen(k, c)
    assert abs(bc.mehrertrag(k, zins, *r8.PRUEFEN, c) - a * ganz) < 1e-9 and np.allclose((k.schritte - x)[1:], c * k.stunden[1:] / 8766, atol=1e-15)
    assert np.allclose(bc.abziehen(k, np.array([0.1, c]))[:, :, 1], x, atol=1e-15)
c = bc.abschlag_fuer_anstieg(k, *r8.PRUEFEN, 0.10)
assert abs(bc.anstieg(k, *r8.PRUEFEN, c) - 0.10) < 1e-12 and abs(np.exp(bc.abziehen(k, c)[z].sum()) - 1.1 ** jahre) < 1e-9
assert r8.nullstelle(np.array([0.0, 1, 2, 3]), np.array([-1.0, 1, -1, 1])) == 2.5 and r8.nullstelle(np.array([0.0, 1]), np.array([1.0, 1])) == -np.inf and r8.nullstelle(np.array([0.0, 1]), np.array([1.0, -1])) == np.inf
print("OK 7: Der Abschlag nimmt genau die Hälfte, drei Viertel oder alles vom Mehrertrag, gleichmäßig über die Zeit")

# ------------------------------------------------------------------ 8 Erfundene Märkte
x, h = L.wochen, L.stunden
assert x.shape == h.shape == (len(x), 5, 3) and (h[:, 0, 0] > 50).all() and (h[:, 1:, 0] == 11).all()            # jede Woche beginnt am Montag mit dem Wochenende
nr = bc.wochen_ziehen(len(x), 30, 4, 500, np.random.default_rng(1))
assert nr.shape == (30, 500) and all(((np.diff(nr[i:i + 4], axis=0) % len(x)) == 1).all() for i in range(0, 28, 4)) and (np.diff(nr[3:5], axis=0) % len(x) != 1).mean() > 0.9
y = bc.zusammensetzen(x, nr, 148)
assert y.shape == (148, 3, 500) and np.array_equal(y[7, :, 3], x[nr[1, 3], 2])
y = L.erfunden(400, 4, np.random.default_rng(2))
j = (L.kalender.tage >= daten.tag("2013-01-01"))
mittel = (np.exp(y[j].sum(1)) - 1).sum(0) / jahre
assert abs(mittel.mean() - L.zins_jahr) < 4 * mittel.std() / 20 and abs(L.erfunden(400, 4, np.random.default_rng(2), mehr=1.0)[j].sum((0, 1)).mean() / jahre - y[j].sum((0, 1)).mean() / jahre - 1.0) < 0.15
u = bc.phasen(3000, 5, 26, np.random.default_rng(3))
laengen = np.diff(np.flatnonzero(np.diff(u[:, 0]) != 0))
assert set(np.unique(u)) == {-1.0, 1.0} and 20 < laengen.mean() < 32 and laengen.min() >= 8 and laengen.max() <= 44
g4 = r8.mit_gleichlauf(L, y, 0.4)
i = np.searchsorted(L.kalender.tage, st.tage)
nas = np.zeros((len(g4), 3))
nas[i - 1, 2], nas[i, 1] = np.log(st.on), np.log(st.idt)
r_ = [np.corrcoef(nas[i[0]:].sum(1), g4[i[0]:, :, q].sum(1))[0, 1] for q in range(400)]
assert abs(np.mean(r_) - 0.4) < 0.02 and abs(g4[j].sum(1).std() / y[j].sum(1).std() - 1) < 0.02
print("OK 8: Erfundene Märkte bestehen aus ganzen Wochen, bringen im Schnitt nur den Geldmarktzins, Phasen und Gleichlauf treffen ihr Ziel")

# ------------------------------------------------------------------ 9 Probe (b): dieselbe Menge zur falschen Zeit
h1 = r8.HAELFTEN[0]
s1, w1 = E[h1]
f = r8.zur_falschen_zeit(s1, w1, r8.VARIANTEN[:2], L.mass[h1], schritt=100)[0]
versatz = np.arange(63, s1.T - 62, 100)
assert f.shape == (len(versatz), 2)
for n in (0, len(versatz) - 1):
    q = Wege(w1.on, w1.idt, np.roll(w1.soll, versatz[n], axis=0))
    assert np.allclose(zp.vorsprung(s1, r8.VARIANTEN[:2], q)[0], f[n], atol=1e-12) and abs(q.soll.sum() - w1.soll.sum()) < 1e-9
a, b = {h1: np.array([0.1, 0.3, 0.2, -0.1]), r8.HAELFTEN[1]: np.array([0.0, 0.5, 0.05])}, {h1: 0.25, r8.HAELFTEN[1]: 0.1}
q = r8.p_verschoben(a, b)
paare = [(x, y) for x in (*a[h1], 0.25) for y in (*a[r8.HAELFTEN[1]], 0.1)]
assert q[h1] == 2 / 5 and q[r8.HAELFTEN[1]] == 2 / 4 and abs(q["beide"] - np.mean([min(x) >= 0.1 for x in paare])) < 1e-12 and abs(q["mittel"] - np.mean([sum(x) >= 0.35 - 1e-12 for x in paare])) < 1e-12
print("OK 9: Verschoben wird im Kreis mit gleicher Menge Bitcoin, die Zufallsanteile stimmen mit allen Paaren einzeln gezählt")

# ------------------------------------------------------------------ 10 Gates gegen eine einfache Nachrechnung
ER = r8.Echt(L, regeln=r8.REGELN)
st, wr = ER["2013–2020"]
G = r8.gates(L, wr)
jahr = daten.kalender(st.tage).year.to_numpy()


def kenn(konto):
    e = np.concatenate([[1.0], konto])
    dd = (e / np.maximum.accumulate(e) - 1).min()
    return (e[-1] ** (1 / st.jahre) - 1) / -dd, 100 * dd


hal = kenn(np.cumprod(st.on * st.idt) / st.on[0] / 1.0005)[0]
for v in (1, 4):
    q = r8.VARIANTEN[v]
    eins = lambda p, kosten=zp.KOSTEN: einfach(st, p, wr.on[:, 0], wr.idt[:, 0], wr.soll[:, 0, p.regel], kosten=kosten)
    konto, auf, _ = eins(q)
    c, dd = kenn(konto)
    c2 = kenn(eins(q, (0.2, 0.6))[0])[0]
    enden = np.concatenate([[1.0], [konto[jahr == j][-1] for j in dict.fromkeys(jahr)]])
    cn = [kenn(eins(p)[0])[0] for p in r8.nachbarn(q)]
    y = {f: float(G["wert"][f][0, v]) for f in ("calmar", "dd", "calmar2", "jahre_plus", "nachbar_min")}
    assert np.allclose([y["calmar"], y["dd"], y["calmar2"], y["jahre_plus"], y["nachbar_min"], G["wert"]["calmar_halten"]], [c, dd, c2, np.mean(np.diff(enden) > 0), min(cn), hal], rtol=1e-3), (y, c, dd, c2, min(cn), hal)
    ver = sum(d < -rechner.REST for _, _, d in auf)
    soll = dict(calmar=c > hal, dd=dd >= -20, jahre=np.mean(np.diff(enden) > 0) >= 0.6, nachbarn=c > 0 and min(cn) >= 0.7 * c, kosten2=c2 > hal, trades=ver >= 30)
    assert all(bool(G[f][0, v]) == bool(x) for f, x in soll.items()) and bool(G["alle"][0, v]) == all(soll.values()) and G["wert"]["verkaeufe"][0, v] == ver
namen = [p.name for p in r8.nachbarn(r8.VARIANTEN[1])]
assert len(namen) == len(set(namen)) == 10 and len(r8.nachbarn(r8.VARIANTEN[4])) == 6 and all(p.einsatz + p.platz <= 1 for q in r8.VARIANTEN for p in r8.nachbarn(q))
print("OK 10: alle sechs Gates gleich einer einfachen Nachrechnung, je Regel zehn bzw. sechs Nachbarn")

# ------------------------------------------------------------------ 11 Kein Blick in die Zukunft: Kurse nach einem Stichtag ändern nichts davor
stich = daten.tag("2017-05-12")
R2 = {n: r.bis(stich) for n, r in R.items()}
k2 = bc.bis_tag(k, stich)
st2 = sb.strecke(R2, "kurz", Korb(handelswelt(R2)), "2012-06-01", "2017-05-12", False)
w2, n = bc.wege(k2, k2.schritte, st2, R2), st2.T
assert all(np.array_equal(getattr(w2, f), getattr(w, f)[:n]) for f in ("on", "idt", "soll")) and np.array_equal(st2.soll, lang.soll[:n])
a, b = (zp.rechne(s, r8.VARIANTEN, q, buch=True)["konto"] for s, q in ((st2, w2), (lang, w)))
assert np.array_equal(a, b[:n])
s3, w3 = zp.spaeter(lang, w)
assert np.array_equal(s3.soll[1:], lang.soll[:-1]) and np.array_equal(w3.soll[1:], w.soll[:-1]) and np.array_equal(w3.on, w.on)
s3, w3 = zp.zum_schluss(lang, w)
assert np.allclose(w3.on * w3.idt, w.on * w.idt) and (w3.idt == 1).all() and np.array_equal(w3.soll, w.soll) and np.allclose(s3.on, lang.on * lang.idt)
us = r8.us_kalender(L)
frei = ~np.isin(k.tage, R["nasdaq"].tage)
assert frei.sum() > 20 and np.array_equal(us[1:][frei[1:]], us[:-1][frei[1:]])                                  # an US-Feiertagen gilt das alte Soll weiter
i = np.flatnonzero(~frei)
assert np.array_equal(us[i[400]], bc.soll(ln22[i[:401], None])[-1])
print("OK 11: Mit Daten nur bis Mai 2017 fällt bis dahin jede Entscheidung genau gleich aus, spätere Ausführung und US-Kalender stimmen")

# ------------------------------------------------------------------ 12 Not-Aus und Verluste von Hand
x = r8.einbrueche(np.array([1.0, 0.95, 0.89, 1.05, 0.94, 0.90]), np.array([1.0, 0.91, 0.95, 1.10, 0.98, 1.2]))
assert x["zahl"] == 2 and abs(x["tiefster"] - 100 * (0.90 / 1.10 - 1)) < 1e-9                                  # 0,89 und dann erst nach dem neuen Hoch wieder
b = zp.rechne(st, r8.VARIANTEN, wr, buch=True)
y = r8.verluste(st, b, 2)
z2, z9, zn, ko = (b[f][:, 0, 2] for f in ("zwei", "zwei9", "zwei_nach", "konto"))
tag = [(z9[t] - z2[t - 1] + z2[t] - zn[t]) / ko[t - 1] for t in range(1, st.T)]
wochenende = [(z9[t] - z2[t - 1]) / ko[t - 1] for t in range(1, st.T) if st.tage[t] - st.tage[t - 1] >= 3]
assert abs(y["tag"] - 100 * min(tag)) < 1e-9 and abs(y["wochenende"] - 100 * min(wochenende)) < 1e-9 and y["tag_am"] == str(daten.datum(st.tage[1 + int(np.argmin(tag))]).date())
print("OK 12: Not-Aus zählt je Einbruch einmal, größter Verlust an einem Tag und über ein Wochenende von Hand gleich")

# ------------------------------------------------------------------ 13 Sperre vor der Anmeldung
r8.PROTOKOLL = TMP / "protokoll.csv"
kopf = "datum;wer;familie;idee\n"
r8.PROTOKOLL.write_text(kopf + "2026-12-30;Test;Etwas anderes;x\n", encoding="utf-8")
assert not r8.angemeldet(r8.PROTOKOLL)
r8.angemeldet.__defaults__ = (r8.PROTOKOLL,)
for schritt in ("rechnen", "probe", "welten", "text", "alles"):
    try:
        r8.main([schritt])
        raise AssertionError("ohne Anmeldung hätte nichts laufen dürfen")
    except SystemExit as e:
        assert "Erst anmelden" in str(e)
r8.PROTOKOLL.write_text(kopf + f"2026-12-30;Test;{r8.IM_PROTOKOLL};x\n", encoding="utf-8")
assert r8.angemeldet(r8.PROTOKOLL)
print("OK 13: Vor der Anmeldung im Suchprotokoll rechnet das Programm keine Taktik")
# ------------------------------------------------------------------ 14 Einmal alles von vorn bis hinten, mit wenigen Zufallsmärkten
def ablage(x):
    return json.loads(json.dumps(r8.schlicht(x)))                               # so, wie es in der Datei steht


GANZ, V, i = r8.GANZ, r8.VARIANTEN, r8.KANDIDAT
H = ablage(r8.hauptrechnung(L, ((1, False), (2, True))))
st, w13 = E[GANZ]
h = H[GANZ]["1|0"]
assert np.allclose(h["bitcoin"]["vorsprung"], E.vorsprung(GANZ)[0], atol=1e-12) and abs(h["mass"]["monat"] - L.mass[GANZ]["monat"]) < 1e-12
assert np.allclose(h["Gold (4GLD)"]["vorsprung"], zp.vorsprung(st, V[:3], zp.fest(*st.andere["gold"]), kosten=(0.1, 0.1))[0], atol=1e-12)
menge = H[GANZ]["anteil"][i]["mittel"] / 100                                    # einfach halten: im Schnitt genauso viel Bitcoin, angeglichen bei zwei Punkten Abstand wie die Regel
b = zp.rechne(st, V, w13, buch=True)
assert abs(menge - (b["zwei_nach"] / b["konto9"])[:, 0, i].mean()) < 1e-12
konto, _, _ = einfach(st, Platz("x", menge, schwelle=0.02 / menge), w13.on[:, 0], w13.idt[:, 0], np.ones(st.T))
assert abs(100 * (konto[-1] ** (1 / 12 / st.jahre) - 1) - h["Bitcoin halten"]["monat"][i]) < 1e-9
y = zp.rechne(st, [zp.NUR_A], lam=2 * h["A mit mehr Einsatz"]["einsatz"][i])
assert abs(y["monat"][0, 0] - h["A mit mehr Einsatz"]["monat"][i]) < 1e-9 and (y["dd"][0, 0] >= h["bitcoin"]["dd"][i] - 0.0101)
m2 = zp.massstab(st, kosten=(0.2, 0.6), mit_zins=True)                          # doppelte Kosten, doppelte Gebühr und Zins: auf beiden Seiten
assert abs(H[GANZ]["2|zins"]["mass"]["monat"] - m2["monat"]) < 1e-12 and np.allclose(H[GANZ]["2|zins"]["bitcoin"]["vorsprung"], r8.Echt(L, gebuehr=2.0).vorsprung(GANZ, kosten=(0.2, 0.6), mit_zins=True)[0], atol=1e-12)
namen, a = r8.andere_wege(L)                                                    # Gold nach der Regel: das Soll aus dem eigenen Schlusskurs von Hand
g, j = R["4GLD.DE"], namen.index("Gold (4GLD), nach der Regel")
for t in (600, 1100, 1900):
    x = g.close[g.tage < lang.tage[t]]
    ist = np.mean([x[-1] > x[-n:].mean() for n in (50, 150, 200)]) * min(1, 20 / (np.std(np.diff(np.log(x[-21:])), ddof=1) * 252 ** 0.5 * 100))
    assert abs(a.soll[t, j, 0] - ist) < 1e-9 and a.soll[t, j - 1, 0] == 1
B, S = ablage(r8.abschlag(L)), ablage(r8.schwelle_im_jahr(L))
q = B["anteile"]
assert all(np.allclose(q["1.0"]["vorsprung"][n], E.vorsprung(n)[0], atol=1e-12) for n in r8.ZEITEN) and all(abs(q[str(x)]["zahlen"][GANZ]["mehrertrag"] - x * ganz) < 1e-9 for x in r8.ANTEILE)
s3, w3 = E.zeit("2014-01-01", "2016-12-31")
assert np.allclose(B["ohne"]["ohne 2013"]["2014–2016"], zp.vorsprung(s3, V, w3)[0], atol=1e-12) and (s3.tage[0] >= daten.tag("2014-01-01")) and s3.tage[-1] < daten.tag("2017-01-01")
beste = [x["plus"] for x in B["beste_tage"]]
assert len(beste) == len({x["tag"] for x in B["beste_tage"]}) == 20 and (roh_ > min(beste) + 1e-12).sum() == 19
x, y = np.array(S[GANZ]["anstieg"]), np.array(S[GANZ]["vorsprung"])
for v in range(6):
    ab = S[GANZ]["ab"]["normale Kosten"][v]
    assert (y[x > ab, v] > 0).all() and (not (x < ab).any() or ab == np.inf or y[x < ab, v][-1] <= 0)
X = ablage(r8.einzelheiten(L, ("2017-10", "2018-01")))
assert all(X["gates"][v]["alle"] == bool(G["alle"][0, v]) and abs(X["gates"][v]["werte"]["calmar"] - G["wert"]["calmar"][0, v]) < 1e-12 for v in range(6)) and X["startmonate"]["zahl"] == 4 and len(X["nachbarn"]) == 10
P = ablage(r8.proben(L, 40))
assert all(P["b"][q.name]["zahl"][n] == L.st[n].T - 125 for q in V for n in r8.HAELFTEN) and all(1 / 41 <= x <= 1 for q in P["a"].values() for y in q["p"].values() for x in y) and set(P["b_nur_drittel"]) == {q.name for q in V[:3]}
gesehen, alt = [], L.wege_erfunden
L.wege_erfunden = lambda s, *a, **kw: (gesehen.append(s), alt(s, *a, **kw))[1]
with contextlib.redirect_stdout(io.StringIO()):
    Z = ablage(r8.zufallswelten(L, 20, stufen=(0.0, 0.5)))
    Z2 = ablage(r8.zufallswelten(L, 20, (0.0,), (0.0,), 0.5))
    L.wege_erfunden = alt
    C = ablage(r8.eichen(L, 60, 20, 4, (0, 150), {"nur Anstieg, 130 %": dict(mehr=1.3), "Regel weiß 20 Tage voraus": dict(voraus=20)}))
j = bc._bereich(L.kalender, *r8.PRUEFEN)
assert len(gesehen) == 10 and len(Z) == 8 and all(np.allclose(np.exp(s[j].sum((0, 1)) / (L.kalender.stunden[j].sum() / 8766)) - 1, g, atol=1e-9) for s, g in zip(gesehen, [0.0, 0.5] * 4 + [0.0] * 2))       # jeder Markt steigt genau so viel wie verlangt
assert len(Z2) == 2 and np.allclose(gesehen[8][:, 1], 0.5 * gesehen[0][:, 1], atol=1e-9) and np.allclose(gesehen[9], 0.5 * gesehen[2], atol=1e-9)                                                      # halbe Schwankung: jeder Schritt halb so groß
assert C["b"]["Regel weiß 20 Tage voraus"]["vorsprung"][GANZ] > C["null"]["4 Wochen"][GANZ]["mitte"][i] and C["marke"]["ganze Zeit"] == max(C["null"][x][GANZ]["q95"][i] for x in r8.STUECKE)


def lauter_gut():
    """Ergebnisse, mit denen der Kandidat jede Bedingung gerade so erfüllt."""
    h = {n: {"1|0": {"mass": {}, "bitcoin": dict(vorsprung=[0.2] * 6, calmar=[2.0] * 6), "Gold (4GLD)": dict(vorsprung=[0.1] * 6), "Bitcoin halten": dict(vorsprung=[0.15] * 6), "A voll": {}, "A mit mehr Einsatz": {}},
                "halten": dict(a_calmar=1.0)} for n in (*r8.ZEITEN, r8.SEIT_2012)}
    b = {"anteile": {"0.5": {"vorsprung": {n: [0.1] * 6 for n in r8.ZEITEN}}}, "ohne": {"ohne die 20 besten Tage": {n: [0.1] * 6 for n in r8.ZEITEN}, **{n: {rest: [0.1] * 6} for n, (rest, _, _) in r8.OHNE.items()}}}
    return h, b, {"a": {s: {"p": {GANZ: [0.05] * 6}} for s in r8.STUECKE}, "b": {q.name: {"beide": 0.05} for q in V}}, {"gates": [{"alle": True} for _ in V]}


assert r8.urteil(*lauter_gut())["siegel_auf"]
verdirb = [(0, lambda h, b, p, e: h["2017–2020"]["1|0"]["bitcoin"]["vorsprung"].__setitem__(i, 0.0)), (1, lambda h, b, p, e: e["gates"][i].update(alle=False)), (2, lambda h, b, p, e: h[r8.SEIT_2012]["halten"].update(a_calmar=2.0)),
           (3, lambda h, b, p, e: p["a"]["12 Wochen"]["p"][GANZ].__setitem__(i, 0.051)), (4, lambda h, b, p, e: p["b"][V[i].name].update(beide=0.051)), (5, lambda h, b, p, e: b["anteile"]["0.5"]["vorsprung"]["2013–2016"].__setitem__(i, -0.01)),
           (6, lambda h, b, p, e: b["ohne"]["ohne 2017"]["2018–2020"].__setitem__(i, 0.0)), (6, lambda h, b, p, e: b["ohne"]["ohne die 20 besten Tage"]["2013–2016"].__setitem__(i, 0.0)), (7, lambda h, b, p, e: h[GANZ]["1|0"]["Bitcoin halten"]["vorsprung"].__setitem__(i, 0.2))]
for nr, f in verdirb:
    x = lauter_gut()
    f(*x)
    u = r8.urteil(*x)
    assert [k for k, v in enumerate(u["bedingungen"].values()) if not v] == [nr] and not u["siegel_auf"], (nr, u)
u = r8.urteil(H, B, P, X)
T = rt.bloecke(H, B, S, X, P, Z, C, Z2)
assert len(u["bedingungen"]) == 8 and all(f"| {k} | " in T for k in u["bedingungen"]) and not re.search(r"\bnan\b|None|\binf\b", T) and all(q.name in T for q in V)
spalten = None
for zeile in T.split("\n"):                                                      # jede Tabelle hat überall gleich viele Spalten
    if zeile.startswith("|"):
        spalten = spalten or zeile.count("|")
        assert zeile.count("|") == spalten, zeile
    else:
        spalten = None
assert [rt.ab_stufe(x) for x in ({0.0: -0.5, -0.3: -1.0, 0.1: 0.5}, {0.0: 0.1, 0.5: 0.2}, {0.0: -0.2, 0.5: -0.1}, {0.0: 0.1, 0.2: -0.1, 0.4: 0.1})] == ["+5 %", "unter 0 %", "über +50 %", "+30 %"]      # Schwelle von Hand
assert f"| +50 % | {' / '.join(rt.z(Z[f'0.0|{s}|0.5']['mittel'][i], 3, True) for s in r8.STUECKE)} | " in T and "| im Mittel über null ab |" in T
for name, x in (("haupt", H), ("abschlag", B), ("schwelle", S), ("einzelheiten", X)):
    protokoll.speichere(r8.FAMILIE, name, x)
assert rt.text() == rt.bloecke(H, B, S, X)
print("OK 14: Hauptrechnung, Alternativen, Abschlag, Schwelle, Proben, Zufallswelten und Tabellen laufen durch, jede der acht Bedingungen kann das Siegel allein zuhalten")
# ------------------------------------------------------------------ 15 Der eine Blick ab 2021: nur mit Schlüssel, nur einmal, gleicher Rechenweg
siegel.ORDNER = TMP / "siegel"
SPAETER, fragen[:] = stunden("2023-12-31 23:00"), []
SPAETER = SPAETER[(SPAETER.index >= pd.Timestamp("2021-01-01", tz="UTC")) & ~SPAETER.index.isin(pd.date_range("2022-05-03 02:00", periods=5, freq="h", tz="UTC"))]      # fünf fehlende Stunden in der Nacht


def scheitert(f, *a, **kw):
    try:
        f(*a, **kw)
    except siegel.SiegelFehler as e:
        return str(e)
    raise AssertionError("hätte scheitern müssen")


x = lauter_gut()
x[3].update(a_calmar=1.0, calmar_halten=0.8)
x[0][GANZ]["1|0"]["bitcoin"].update(monat=[1.0] * 6, dd=[-9.0] * 6, gleich=[0.8] * 6)
x[2]["b"][V[i].name]["beide"] = 0.06
assert "Probe (b)" in scheitert(r8s._festschreiben, *x) and siegel.lies(r8.FAMILIE) is None and scheitert(siegel.oeffnen, r8.FAMILIE, r8s.versiegelt)
x[2]["b"][V[i].name]["beide"] = 0.04
r8s._festschreiben(*x)
assert "noch nicht committet" in scheitert(siegel.oeffnen, r8.FAMILIE, r8s.versiegelt) and scheitert(r8s.versiegelt, r8s.TAKTIK, object()) and scheitert(r8s.kurse_ab_2021, None, SIEGEL + 9) and scheitert(daten.reihen, "x")
assert not fragen and not (bc.ordner() / "versiegelt").exists()                 # bis hierher hat niemand nach Kursen ab 2021 gefragt
r8s.vorab(boerse(ALLE), lambda *a: range(20), 0)                                # vor dem Lauf: beide Quellen antworten, gefragt wird nur nach 2020
assert fragen and max(b for _, b in fragen) == 1609455600
for hole, etp in ((boerse(ALLE * 1.001), lambda *a: range(20)), (boerse(ALLE.iloc[:-200 * 24]), lambda *a: range(20)), (boerse(ALLE), lambda *a: range(5))):
    try:
        r8s.vorab(hole, etp, 0)
        raise AssertionError("hätte scheitern müssen")
    except SystemExit as x:
        assert "Das Siegel bleibt zu" in str(x)
fragen.clear()
m3 = {}


def lauf(taktik, s):
    r = m3["R"] = daten.reihen(s)
    korb = Korb(handelswelt(r))
    m3["bis"] = str(daten.datum(korb.welt.tage[-1]).date())
    m3["k"] = bc.kurse(pd.concat([bc.lies("BITSTAMP_1h"), SPAETER]).reindex(pd.date_range(d.index[0], pd.Timestamp(m3["bis"] + " 23:00", tz="UTC"), freq="h")).ffill())
    m3["st"] = sb.strecke(r, "x", korb, "2021-01-01", m3["bis"], False)
    w = m3["w"] = bc.wege(m3["k"], m3["k"].schritte, m3["st"], r)
    st, vortag = m3["st"], int(korb.welt.tage[np.searchsorted(korb.welt.tage, m3["st"].tage[0]) - 1])
    schluss = np.concatenate([[1.0], np.cumprod(w.on[:, 0] * w.idt[:, 0])])
    z = pd.DataFrame(dict(open=np.concatenate([[1.0], schluss[:-1] * w.on[:, 0]]), close=schluss, volume=1.0), index=daten.kalender(np.concatenate([[vortag], st.tage])))

    def etp(name, von, bis):                                                    # fünf ETPs: genau wie gerechnet, gibt es nicht, erst nach 500 Tagen und mit einem Tag ohne Kurs, nie Handel zur Eröffnung, nur ein einziger Tag
        if name == "BTCE.DE":
            raise RuntimeError("keine Kurse")
        return {"IB1T.DE": z[500:].drop(z.index[501]), "21BC.DE": z.assign(open=z["close"].shift(1), volume=0.0), "BTC1.DE": z[-1:]}.get(name, z)
    return r8s.versiegelt(taktik, s, boerse(SPAETER), etp, 0, 40)


siegel.oeffnen(r8.FAMILIE, lauf, git_pruefen=False)
e, st3, w3 = siegel.lies(r8.FAMILIE)["ergebnis"], m3["st"], m3["w"]
assert min(a for a, _ in fragen) == 1609459200 and max(b for _, b in fragen) == int(pd.Timestamp(m3["bis"] + " 23:00", tz="UTC").timestamp()) and e["fehlende_stunden"] == 5 and e["handelstage"] == st3.T > 700
q = e["haupt"]["1|0"]
for ist, p, w in ((q["bitcoin"], V[i], w3), (q["mass"], zp.NUR_A, w3)):
    konto, auf, _ = einfach(st3, p, w.on[:, 0], w.idt[:, 0], w.soll[:, 0, 0])
    kurve = np.concatenate([[1.0], konto])
    assert abs(np.ravel(ist["monat"])[0] - 100 * (konto[-1] ** (1 / 12 / st3.jahre) - 1)) < 1e-9 and abs(np.ravel(ist["dd"])[0] - 100 * (kurve / np.maximum.accumulate(kurve) - 1).min()) < 1e-9
assert abs(q["bitcoin"]["vorsprung"][0] - zp.vorsprung(st3, [V[i]], w3)[0, 0]) < 1e-12 and abs(e["abschlag"]["1.0"]["vorsprung"] - q["bitcoin"]["vorsprung"][0]) < 1e-12 and e["abschlag"]["0.5"]["mehrertrag"] * 2 - e["abschlag"]["1.0"]["mehrertrag"] < 1e-9
t = 400                                                                         # Soll eines Tages im Jahr 2022 von Hand, aus den Stundenkerzen
c22 = np.concatenate([np.exp(ln22[k.tage < SIEGEL]) * k.start, [SPAETER["close"].loc[pd.Timestamp(f"{x.date()} 21:00", tz="Europe/Berlin")] for x in pd.bdate_range("2021-01-01", str(daten.datum(int(st3.tage[t]) - 1).date()))]])
assert abs(w3.soll[t, 0, 0] - np.mean([c22[-1] > c22[-n:].mean() for n in (50, 150, 200)]) * min(1, 20 / (np.std(np.diff(np.log(c22[-21:])), ddof=1) * 252 ** 0.5 * 100))) < 1e-9
assert e["bestanden"] == {"Vorsprung vor A über null": q["bitcoin"]["vorsprung"][0] > 0, "alle sechs Gates": e["gates"]["alle"], "höherer Calmar als A": q["bitcoin"]["calmar"][0] > e["a_calmar"]} and e["alles_bestanden"] == all(e["bestanden"].values())
assert not any("fehler" in e[f] for f in ("je_jahr", "teile", "falsche_zeit", "abschlag", "bitcoin", "handelszeit", "verluste", "startmonate", "seit_2013", "ohne_beste_20_tage", "ohne_aufschlag", "verlauf"))
x = e["etps"]
assert x["VBTC.DE"]["handelstage"] == st3.T and abs(x["VBTC.DE"]["etp"]["monat"][0] - q["bitcoin"]["monat"][0]) < 1e-9 and x["VBTC.DE"]["abstand_groesster"] < 1e-9 and "keine Kurse" in x["BTCE.DE"]["fehler"] and "fehler" in x["BTC1.DE"]
assert x["IB1T.DE"]["handelstage"] == st3.T - 500 and x["IB1T.DE"]["guete"] == dict(ohne_eroeffnung=1, ohne_kurs=1) and abs(x["IB1T.DE"]["mal"] / x["IB1T.DE"]["mal_gerechnet"] - 1) < 1e-9 and np.isfinite(x["IB1T.DE"]["etp"]["gleich"][0]) and x["21BC.DE"]["guete"]["ohne_eroeffnung"] == st3.T and abs(x["21BC.DE"]["mal"] / x["21BC.DE"]["mal_gerechnet"] - 1) < 1e-9
assert e["startmonate"]["zahl"] == 1 and abs(e["startmonate"]["vorsprung"][0] - q["bitcoin"]["vorsprung"][0]) < 1e-9 and e["ohne_beste_20_tage"]["vorsprung"] < q["bitcoin"]["vorsprung"][0] and e["ohne_aufschlag"]["n"] == 40 and all(0 < e["ohne_aufschlag"][s]["p"] <= 1 for s in r8.STUECKE)
s13 = sb.strecke(m3["R"], "x", st3.korb, "2013-01-01", m3["bis"], False)
w13 = bc.wege(m3["k"], m3["k"].schritte, s13, m3["R"])
konto, _, _ = einfach(s13, V[i], w13.on[:, 0], w13.idt[:, 0], w13.soll[:, 0, 0])
assert abs(e["seit_2013"]["bitcoin"]["monat"][0] - 100 * (konto[-1] ** (1 / 12 / s13.jahre) - 1)) < 1e-9 and abs(pd.read_csv(bc.ordner() / "versiegelt" / "verlauf.csv.gz")["mit_bitcoin"].iloc[-1] - (1 + q["bitcoin"]["monat"][0] / 100) ** (12 * st3.jahre)) < 1e-9
assert e["falsche_zeit"]["zahl"] == st3.T - 125 and list(e["je_jahr"]) == ["2021", "2022", "2023"] and abs(np.prod([1 + x["mit_bitcoin"] / 100 for x in e["je_jahr"].values()]) - (1 + q["bitcoin"]["monat"][0] / 100) ** (12 * st3.jahre)) < 1e-9
assert "schon geöffnet" in scheitert(siegel.oeffnen, r8.FAMILIE, lauf, git_pruefen=False) and not re.search(r"\bnan\b|None", r8s.text())
y = q["A mit mehr Einsatz"]
assert abs(zp.rechne(st3, [zp.NUR_A], lam=2 * y["einsatz"][0])["monat"][0, 0] - y["monat"][0]) < 1e-9 and f"A allein mit {rt.z(100 * y['einsatz'][0], 1)} % Einsatz" in r8s.text()
v = r8s.rueckblick(pd.read_csv(bc.ordner() / "versiegelt" / "verlauf.csv.gz", index_col="datum", parse_dates=True))       # die Erklärung danach liest nur den fertigen Verlauf
assert abs(v["mit_bitcoin"][0]["tiefe"] - q["bitcoin"]["dd"][0]) < 1e-9 and abs(v["a_halb"][0]["tiefe"] - q["mass"]["dd"]) < 1e-9 and list(v["jahre"].index) == [2021, 2022, 2023] and all(abs(v["jahre"].loc[int(j), n] - y[m]) < 1e-9 for j, y in e["je_jahr"].items() for n, m in (("bitcoin", "bitcoin_in_euro"), ("a_halb", "a_halb"), ("mit_bitcoin", "mit_bitcoin")))
x = r8s.spaeterer_handel(E)                                                     # späterer Handel: Zeile „9 Uhr“ ist der bekannte Vorsprung, die anderen messen am selben Rücksetzer
s, w = zp.spaeter(*E[GANZ])
assert len(x) == 9 and [y[5] for y in x[::3]] == [rt.z(E.vorsprung(n)[0, i], 3, True) for n in r8.ZEITEN] and x[2][5] == rt.z(zp.gleicher_ruecksetzer(s, [V[i]], w, L.mass[GANZ]["dd"])["monat"][0, 0] - L.mass[GANZ]["monat"], 3, True)
T = r8s.rueckblick_text()
assert "**2013–2020:**" in T and "**ab 2021:**" in T and not re.search(r"\bnan\b|None|\binf\b", T)
v = r8s.rueckblick(pd.DataFrame(dict(a_halb=[1.0, 1.1, 1.045, 1.1, 1.21], mit_bitcoin=[1.1, 1.21, 1.089, 1.331, 1.1979], bitcoin_anteil=[0.0, 0.1, 0.2, 0.3, 0.1], nacht=[2.0, 1.0, 0.5, 1.0, 3.0], tag=[1.0, 1.0, 1.0, 1.5, 1.0]), index=pd.to_datetime(["2021-12-29", "2021-12-30", "2021-12-31", "2022-01-03", "2022-01-04"])))
assert v["a_halb"] == [dict(hoch="2021-12-30", tief="2021-12-31", tiefe=v["a_halb"][0]["tiefe"], wieder_oben="2022-01-03")] and abs(v["a_halb"][0]["tiefe"] + 5) < 1e-9 and np.allclose(v["jahre"].loc[[2021, 2022], ["bitcoin", "a_halb", "anteil"]], [[0, 4.5, 10], [350, 100 * (1.21 / 1.045 - 1), 20]])
assert [(x["hoch"], x["tief"], round(x["tiefe"], 9), x["wieder_oben"]) for x in v["mit_bitcoin"]] == [("2021-12-30", "2021-12-31", -10.0, "2022-01-03"), ("2022-01-03", "2022-01-04", -10.0, "noch nicht")]
assert abs(v["beitrag"] - 100 * (0.1 + 0.0 - 0.05 + (1.331 / 1.089 - 1.1 / 1.045) - 0.2) / (7 / 365.25)) < 1e-9
print("OK 15: Kurse ab 2021 gibt es nur mit Schlüssel und nur einmal, das Ergebnis gleicht der langsamen Schleife, ein fehlendes ETP stört den Lauf nicht, der Rückblick stimmt von Hand")
print(f"\nALLE 15 TESTS ZU SUCHE 8 BESTANDEN ({time.time() - T0:.0f} s)")
