"""Tests fuer den ETF-Papierhandel (sim/etf_papier.py, sim/zielgewichte.py). Ohne Netz.   python tests/test_etf_papier.py
Hier geht es um die Taktiken mit einem ETF. Das Geteilte Konto (sechs ETFs) und der Befehl `abend` stehen in test_etf_papier_d.py."""
import json
import math
import random
import statistics
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sim import etf_papier as ep
from sim import marketdata as md
from sim.zielgewichte import NASDAQ, NASDAQ_ETF, TAKTIKEN, H1Bremse, H1Drittel, Halten, ZuWenigDaten

EINZEL = lambda: [t for t in TAKTIKEN() if len(t.etfs) == 1]
n_ok = 0


def ok(was: str, bed: bool, info="") -> None:
    global n_ok
    assert bed, f"FEHLER: {was} {info}"
    n_ok += 1
    print(f"ok  {was}")


def nahe(a, b, tol=1e-9):
    return abs(a - b) <= tol


TEMP = tempfile.TemporaryDirectory(prefix="etf_papier_", ignore_cleanup_errors=True)     # verschwindet am Ende von selbst


def ordner():
    return Path(tempfile.mkdtemp(dir=TEMP.name))


# ---------------------------------------------------------------- 1 Kalender
ok("Xetra zu: Karfreitag, Ostermontag, 1. Mai, Weihnachten, Silvester, Neujahr",
   not any(ep.xetra_offen(date(*d)) for d in ((2026, 4, 3), (2026, 4, 6), (2026, 5, 1), (2026, 12, 24), (2026, 12, 25),
                                             (2026, 12, 31), (2027, 1, 1), (2027, 3, 26), (2027, 3, 29), (2026, 12, 27))))
ok("Xetra offen an normalen Tagen und an US-Feiertagen",
   all(ep.xetra_offen(date(*d)) for d in ((2026, 12, 28), (2026, 12, 30), (2027, 1, 4), (2027, 1, 18), (2026, 11, 26))))
ok("Naechste Eroeffnung: nach dem 30.12. erst am 4.1. um 9 Uhr Berlin",
   ep.eroeffnung_nach(date(2026, 12, 30)) == datetime(2027, 1, 4, 8, 0, tzinfo=timezone.utc))


# ---------------------------------------------------------------- 2 Regel H1
def reihe(werte, start="2025-01-01"):
    return pd.Series(np.array(werte, float), index=pd.bdate_range(start, periods=len(werte)))


h1 = H1Drittel()
ok("H1: steigender Markt -> 100 %", h1.ziel({NASDAQ: reihe(range(100, 350))})[0] == {NASDAQ_ETF: 1.0})
ok("H1: fallender Markt -> 0 %", h1.ziel({NASDAQ: reihe(range(400, 150, -1))})[0] == {NASDAQ_ETF: 0.0})
ok("H1: Schluss genau auf dem Durchschnitt zaehlt NICHT als drueber", h1.ziel({NASDAQ: reihe([100.0] * 250)})[0] == {NASDAQ_ETF: 0.0})
# 400 Zufallsreihen, mit einfachen Listen nachgerechnet: 50, 150 und 200 Schlusskurse, der heutige zaehlt mit
z = random.Random(5)
faelle, bremst = set(), []
for _ in range(400):
    w, kurs = [], 100.0
    for _ in range(260):
        kurs *= 1 + z.gauss(0, 0.012)
        w.append(kurs)
    an = tuple(w[-1] > sum(w[-n:]) / n for n in (50, 150, 200))
    faelle.add(an)
    assert nahe(h1.ziel({NASDAQ: reihe(w)})[0][NASDAQ_ETF], sum(an) / 3), an
    # Bremse: Standardabweichung der letzten 20 Tagesrenditen aufs Jahr, ueber 20 % wird im gleichen Verhaeltnis gekuerzt
    s = statistics.stdev(math.log(w[i] / w[i - 1]) for i in range(-20, 0)) * math.sqrt(252) * 100
    assert nahe(H1Bremse().ziel({NASDAQ: reihe(w)})[0][NASDAQ_ETF], sum(an) / 3 * min(1, 20 / s)), (an, s)
    bremst.append(s > 20)
ok("H1: jede Linie einzeln nachgerechnet (400 Zufallsreihen)", len(faelle) >= 6, faelle)
ok("Bremse: nachgerechnet, mal bremst sie, mal nicht", 100 < sum(bremst) < 300, sum(bremst))
ok("Bremse: ruhiger Markt ohne jede Schwankung -> volles Ziel", nahe(H1Bremse().ziel({NASDAQ: reihe([100 * 1.001 ** i for i in range(250)])})[0][NASDAQ_ETF], 1.0))
luecke = reihe(w).copy()
luecke.iloc[-5] = float("nan")                                   # Tag ohne Schlusskurs: zaehlt nicht mit, die Bremse bleibt an
ok("Bremse: ein Tag ohne Kurs wird uebersprungen", H1Bremse().ziel({NASDAQ: luecke})[0] == H1Bremse().ziel({NASDAQ: luecke.dropna()})[0])
ok("Bremse: Text nennt die Schwankung", H1Bremse().ziel({NASDAQ: reihe(w)})[1].endswith(f"Schwankung {s:.0f} %"), H1Bremse().ziel({NASDAQ: reihe(w)})[1])
ok("Jede Taktik hat einen eigenen Namen und eigenen Schluessel", len({x.titel for x in TAKTIKEN()}) == len({x.key for x in TAKTIKEN()}) == 5)
ok("Bremse: halber Einsatz halbiert Ziel und Schwelle", H1Bremse("x", 0.5).schwelle == 0.05 and H1Bremse().schwelle == 0.10
   and nahe(H1Bremse("x", 0.5).ziel({NASDAQ: reihe(w)})[0][NASDAQ_ETF], H1Bremse().ziel({NASDAQ: reihe(w)})[0][NASDAQ_ETF] / 2))
ok("H1: Einsatz 50 % halbiert", nahe(H1Drittel("x", 0.5).ziel({NASDAQ: reihe(range(100, 350))})[0][NASDAQ_ETF], 0.5))
for schlecht in (0, 1.5, -1):
    try:
        H1Drittel("x", schlecht)
        ok("H1: Einsatz ausserhalb 0..1 verboten", False, schlecht)
    except ValueError:
        pass
ok("H1: Einsatz ausserhalb 0 bis 100 % ist verboten (kein Hebel)", True)
for x in (h1, H1Bremse()):
    try:
        x.ziel({NASDAQ: reihe(range(100, 299))})
        ok("H1: zu wenig Historie", False)
    except ZuWenigDaten:
        pass
ok("H1 und Bremse: 199 Schlusskurse sind zu wenig, dann keine Entscheidung", True)

# ---------------------------------------------------------------- 3 Depot, Zahlen von Hand gerechnet
d = ep.Depot(1000)
d.umschichten("t1", {"A": 0.5}, {"A": 10.0}, "t")            # 500 EUR Kauf, 0,25 EUR Kosten
ok("Depot: Kauf 50 % zu 10", nahe(d.bargeld, 499.75) and nahe(d.stueck["A"], 50.0) and nahe(d.einstand["A"], 10.005))
o = d.umschichten("t2", {"A": 1.0}, {"A": 12.0}, "t")        # Rest rein: 499,75 / 1,0005
ok("Depot: Zukauf bis 100 % zu 12, Durchschnittskurs", nahe(d.bargeld, 0.0) and nahe(o[0]["betrag_eur"], 499.5002498751, 1e-6)
   and nahe(d.stueck["A"], 91.6250208229, 1e-6) and nahe(d.einstand["A"], 10.9140493614, 1e-6))
o = d.umschichten("t3", {"A": 1 / 3}, {"A": 9.0}, "t")       # zwei Drittel raus, mit Verlust
ok("Depot: Verkauf auf ein Drittel zu 9, Kosten und Gewinn", nahe(d.bargeld, 549.4752498751, 1e-6) and
   nahe(o[0]["gewinn_eur"], -117.1914167916, 1e-6) and nahe(o[0]["kosten_eur"], 0.2748750625, 1e-8) and
   nahe(d.wert({"A": 9.5}), 839.6211491476, 1e-6) and o[0]["seite"] == "VERKAUF")
o = d.umschichten("t4", {"A": 0.0}, {"A": 9.0}, "t")
ok("Depot: alles raus", d.stueck["A"] == 0.0 and d.anteil("A", {"A": 9.0}) == 0.0)
d = ep.Depot(1000)
d.umschichten("t1", {"A": 0.6, "B": 0.4}, {"A": 10.0, "B": 20.0}, "t")
o = d.umschichten("t2", {"A": 0.2, "B": 0.8}, {"A": 10.0, "B": 20.0}, "t")
ok("Depot: erst verkaufen, dann kaufen", [x["seite"] for x in o] == ["VERKAUF", "KAUF"] and d.bargeld >= -1e-9)
for boese in ({"A": 1.2}, {"A": -0.1}, {"A": 0.6, "B": 0.6}):
    try:
        ep.Depot(1000).umschichten("t", boese, {"A": 1.0, "B": 1.0}, "t")
        ok("Depot: Hebel und Leerverkauf verboten", False, boese)
    except ValueError:
        pass
ok("Depot: Hebel und Leerverkauf werden abgelehnt", True)


# ---------------------------------------------------------------- 4 Ein Tag: Handel zur Eroeffnung, Bewertung zum Schluss, Schwelle
class Fest(Halten):
    """Will immer denselben Anteil."""
    def __init__(self, anteil, key="fest"):
        super().__init__(key)
        self.anteil = anteil

    def ziel(self, schluss):
        return {NASDAQ_ETF: self.anteil}, "fest"


def kerzen(zeilen, start="2026-10-05"):
    """zeilen: (Eroeffnung, Schluss) je Tag, ETF und Nasdaq mit denselben Kursen."""
    x = pd.DataFrame(dict(open=[a for a, _ in zeilen], high=[max(a, b) for a, b in zeilen], low=[min(a, b) for a, b in zeilen],
                          close=[b for _, b in zeilen], volume=1.0), index=pd.bdate_range(start, periods=len(zeilen)), dtype=float)
    return {NASDAQ: x, NASDAQ_ETF: x.copy()}


# Tag 1 nur Ziel. Tag 2 Kauf zu 10, Schluss 11. Dann steigt der Kurs: bei 14,8 sind 59,7 % drin (Schwelle 60), bei 15,2 sind es 60,3 %.
kz = kerzen([(10, 10), (10, 11), (14.8, 14.8), (15.2, 15.0)])
k = ep.rechnen(Fest(0.5), kz, "2026-10-05")
ok("Tag: Kauf zur Eroeffnung, Bewertung zum Schluss", k.orders[0]["kurs"] == 10.0 and nahe(k.verlauf[1][1], 499.75 + 50 * 11))
ok("Tag: 9,7 Punkte Abweichung kein Handel, 10,3 Punkte schon",
   [x["datum"] for x in k.orders] == ["2026-10-06", "2026-10-08"] and k.orders[1]["seite"] == "VERKAUF" and k.orders[1]["kurs"] == 15.2)


class Folge(Halten):
    """Gibt jeden Tag das naechste Ziel aus einer Liste."""
    def __init__(self, ziele):
        super().__init__("folge")
        self.ziele = ziele

    def ziel(self, schluss):
        return {NASDAQ_ETF: self.ziele[len(schluss[NASDAQ]) - 1]}, "folge"


k = ep.rechnen(Folge([0.5, 0.5, 0.42, 0.08, 0.0, 0.0]), kerzen([(10, 10)] * 6), "2026-10-05")
ok("Tag: kleiner Zielwechsel (8 Punkte) wird nicht gehandelt, Ziel 0 verkauft auch einen kleinen Rest",
   [(x["datum"], x["seite"], round(x["anteil_nachher"], 2)) for x in k.orders]
   == [("2026-10-06", "KAUF", 0.5), ("2026-10-09", "VERKAUF", 0.08), ("2026-10-12", "VERKAUF", 0.0)], k.orders)

# ---------------------------------------------------------------- 5 Kennzahlen an einer Mini-Reihe (genau ein Jahr)
v = [("2026-01-02", 1000.0), ("2026-04-01", 1100.0), ("2026-07-01", 990.0), ("2027-01-02", 1210.0)]
z = ep.kennzahlen(v)
ok("Kennzahlen: Rendite 21 %, Rueckgang 10 %, 1,6 % im Monat, Calmar 2,1",
   nahe(z["rendite_pct"], 21.0) and nahe(z["max_dd_pct"], -10.0) and abs(z["monat_pct"] - 1.6) < 0.01 and abs(z["calmar"] - 2.1) < 0.01, z)
ok("Kennzahlen: Verlust gleich am Anfang zaehlt als Rueckgang", nahe(ep.kennzahlen([("2026-01-02", 950.0)])["max_dd_pct"], -5.0))
ok("Kennzahlen: unter drei Monaten nicht hochrechnen", ep.kennzahlen(v[:2])["monat_pct"] is None)


# ---------------------------------------------------------------- 6 Kunstdaten: Nasdaq (US-Kalender) und ETF (Xetra-Kalender)
def kunst(saat=1, von="2025-09-01", bis="2027-03-31"):
    rng = np.random.default_rng(saat)
    alle = [d.date() for d in pd.bdate_range(von, bis)]
    lauf_ = np.cumsum(rng.normal(0.0002, 0.013, len(alle)))
    n, e = [], []
    for i, t in enumerate(alle):
        px = 25000 * np.exp(lauf_[i])
        if t.year < 2026 or md.is_trading_day(t):
            n.append((t, px * 0.999, px * 1.01, px * 0.98, px, 1e6))
        if ep.xetra_offen(t):
            q = px / 20 * np.exp(rng.normal(0, 0.003))
            e.append((t, q * np.exp(rng.normal(0, 0.004)), q * 1.02, q * 0.98, q, 1e4))
    f = lambda z: pd.DataFrame([x[1:] for x in z], columns=["open", "high", "low", "close", "volume"],
                               index=pd.DatetimeIndex([pd.Timestamp(x[0]) for x in z]))
    return {NASDAQ: f(n), NASDAQ_ETF: f(e)}


K = kunst(2)
b = ep.rechnen(H1Drittel(), K, "2026-07-01")
ok("Backtest laeuft und handelt", len(b.orders) >= 5 and len(b.verlauf) > 100, len(b.orders))
o0 = b.orders[0]
ok("Handel zur Xetra-Eroeffnung NACH dem Signal", nahe(o0["kurs"], K[NASDAQ_ETF].at[pd.Timestamp(o0["datum"]), "open"]))

# Kein Blick in die Zukunft: ab Stichtag voellig andere Kurse -> bis dahin gleiche Orders
stich = pd.Timestamp("2027-03-01")
K2 = {s: x.copy() for s, x in K.items()}
for x in K2.values():
    x.loc[x.index > stich, ["open", "high", "low", "close"]] *= 3.0
b2 = ep.rechnen(H1Drittel(), K2, "2026-07-01")
bis = lambda x: [o for o in x.orders if o["datum"] <= str(stich.date())]
ok("Kein Zukunftsblick: Orders bis zum Stichtag unveraendert", bis(b) == bis(b2) and len(bis(b)) >= 3)
K3 = {s: x.copy() for s, x in K.items()}       # Schluss des Handelstags selbst darf den Handel zur Eroeffnung nicht aendern
tag = pd.Timestamp(b.orders[2]["datum"])
K3[NASDAQ].loc[tag, "close"] *= 0.5
b3 = ep.rechnen(H1Drittel(), K3, "2026-07-01")
vor = lambda x: [o for o in x.orders if o["datum"] <= str(tag.date())]
ok("Der Nasdaq-Schluss vom selben Tag aendert den Handel dieses Tages nicht", vor(b) == vor(b3))


# ---------------------------------------------------------------- 7 Papierhandel Abend fuer Abend = Backtest
class Welt:
    """Kuenstliches Yahoo: liefert nur, was zum Zeitpunkt `jetzt` schon bekannt ist. Der laufende Tag hat einen falschen
    (vorlaeufigen) Schlusskurs, damit auffaellt, wenn ihn jemand benutzt."""

    def __init__(self, kerzen_):
        self.k, self.jetzt, self.abrufe, self.abrufe_5m, self.fehlt, self.ohne_5m = kerzen_, None, 0, 0, set(), False
        self.nur_zeilen, self.umbau = {}, None

    def holen(self, syms, start=None):
        self.abrufe += 1
        berlin = self.jetzt.astimezone(ep.BERLIN)
        out = {}
        for s in syms:
            if s not in self.k:
                continue
            x = self.k[s][self.k[s].index.date <= berlin.date()].copy()
            fertig = berlin.hour >= (18 if s == NASDAQ_ETF else 22)
            if not fertig and len(x) and x.index[-1].date() == berlin.date():
                x.iloc[-1, x.columns.get_loc("close")] *= 1.13
            for sym, t in self.fehlt:
                if sym == s:
                    x = x[x.index != pd.Timestamp(t)]
            x = x.tail(self.nur_zeilen.get(s, len(x)))
            out[s] = self.umbau(s, x) if self.umbau else x
        return out

    def holen_5m(self, syms):
        """Fuenf-Minuten-Kerzen mit denselben Tageskursen: erste Kerze = Eroeffnung, letzte = Schluss."""
        self.abrufe_5m += 1
        if self.ohne_5m:
            raise RuntimeError("Yahoo liefert keine 5-Minuten-Kerzen")
        out = {}
        for s in syms:
            zeilen = {}
            for t, r in self.k[s][self.k[s].index.date <= self.jetzt.astimezone(ep.BERLIN).date()].tail(40).iterrows():
                schluss = "14:00" if (t.month, t.day) == (12, 30) else "17:25"
                zeiten = [pd.Timestamp(f"{t.date()} {u}", tz="Europe/Berlin").tz_convert("America/New_York") for u in ("09:05", "12:00", schluss)]
                zeilen[zeiten[0]] = [r.open, r.open, r.open, r.open, 1.0]
                zeilen[zeiten[1]] = [r.open, r.high, r.low, r.open, 1.0]
                zeilen[zeiten[2]] = [r.close, r.close, r.close, r.close, 1.0]
            out[s] = pd.DataFrame.from_dict(zeilen, orient="index", columns=["open", "high", "low", "close", "volume"])
        return out


def abend(t: date) -> datetime:
    return datetime(t.year, t.month, t.day, 22, 45, tzinfo=timezone.utc)      # 23:45 Berlin, 105 Minuten nach US-Schluss


def papier(taktiken_, ord_, welt_, meld_):
    return ep.EtfPapier(taktiken_, ord_, meld_.append, welt_.holen, welt_.holen_5m)


tmp = ordner()
welt, meld = Welt(K), []
start, ende = date(2026, 12, 21), date(2027, 3, 12)
p = papier(EINZEL(), tmp, welt, meld)
t = start
while t <= ende:
    welt.jetzt = abend(t) - timedelta(minutes=30)         # 75 Minuten nach US-Schluss: noch zu frueh
    vorher = welt.abrufe
    p.lauf(welt.jetzt)
    assert welt.abrufe == vorher or t == date(2026, 12, 24), f"{t}: zu frueh abgerechnet"      # 24.12.: US-Boerse schliesst frueher
    welt.jetzt = abend(t)
    p.lauf(welt.jetzt)
    vorher = welt.abrufe
    p.lauf(welt.jetzt + timedelta(minutes=1))
    assert welt.abrufe == vorher, "zweiter Aufruf am selben Abend darf nichts mehr holen"
    p = papier(EINZEL(), tmp, welt, meld)               # Neustart jeden Abend: Alles Noetige muss auf der Platte stehen
    t += timedelta(days=1)
je = {k.t.key: k for k in p.konten}
for k in p.konten:
    b = ep.rechnen(k.t, K, (date.fromisoformat(k.start) + timedelta(days=1)).isoformat(), k.letzter_tag)
    assert nahe(k.depot.wert(), b.depot.wert(), 1e-6) and [o["datum"] for o in k.orders] == [o["datum"] for o in b.orders], k.t.key
ok("Papier Abend fuer Abend (mit Neustarts, Feiertagen) = Backtest, auf den Cent, fuer jede Taktik", len(je) == 4)
# Von Hand mit einfachen Listen, nur nach dem Regeltext: faengt Fehler, die Papier und Backtest gemeinsam haben.
# Regel und Einsatz je Konto stehen hier fest. Der zweite Markt wechselt zwischen ruhig und wild, damit die Schwelle zaehlt.
WAS = {"h1_bremse": ("bremse", 1.0), "h1_bremse_50": ("bremse", 0.5), "h1_nasdaq": ("h1", 1.0), "halten_nasdaq": ("halten", 1.0)}


def von_hand(K_, regel, einsatz, nach, bis_):
    nd, nc, geld, n, tage_o, ende_ = [str(x.date()) for x in K_[NASDAQ].index], list(K_[NASDAQ]["close"]), 1000.0, 0.0, [], 1000.0
    for x, r in K_[NASDAQ_ETF].iterrows():
        x = str(x.date())
        if not nach < x <= bis_:
            continue
        c = nc[:sum(d_ < x for d_ in nd)]                          # bis zum letzten US-Schluss VOR diesem Xetra-Tag
        z_ = 1.0 if regel == "halten" else sum(c[-1] > sum(c[-m_:]) / m_ for m_ in (50, 150, 200)) / 3
        if regel == "bremse":
            z_ *= min(1, 20 / (statistics.stdev(math.log(b_ / a_) for a_, b_ in zip(c[-21:-1], c[-20:])) * math.sqrt(252) * 100))
        z_ *= einsatz
        wert = geld + n * r.open
        if (z_ == 0 and n) or abs(z_ - n * r.open / wert) > 0.10 * einsatz:
            plus = min(z_ * wert - n * r.open, geld / 1.0005)
            geld, n = geld - plus - abs(plus) * 0.0005, n + plus / r.open if z_ else 0.0
            tage_o.append(x)
        ende_ = geld + n * r.close
    return tage_o, ende_


def wild(saat):
    K_ = kunst(saat)
    stufe = np.repeat(np.random.default_rng(saat).choice([0.4, 1.0, 2.0, 3.5], 30), 15)
    for x in K_.values():
        i_ = np.array([(t_ - pd.Timestamp("2025-09-01")).days for t_ in x.index]) * 5 // 7
        r_ = np.diff(np.log(x["close"]), prepend=np.log(x["close"].iloc[0])) * stufe[np.minimum(i_, len(stufe) - 1)]
        neu_ = x["close"].iloc[0] * np.exp(np.cumsum(r_))
        luecke = x["open"] / x["close"].shift(1).fillna(x["close"])
        x["open"], x["close"] = np.r_[neu_[0], neu_[:-1]] * luecke.to_numpy(), neu_
    return K_


assert set(WAS) == set(je) == {t_.key for t_ in EINZEL()}
for k in p.konten:
    o_h, w_h = von_hand(K, *WAS[k.t.key], k.start, k.letzter_tag)
    assert [o["datum"] for o in k.orders] == o_h and nahe(k.depot.wert(), w_h, 1e-6), (k.t.key, k.depot.wert(), w_h)
for saat in range(1, 6):
    KW = wild(saat)
    for t_ in EINZEL():
        b = ep.rechnen(t_, KW, "2026-07-01", "2027-03-31")
        o_h, w_h = von_hand(KW, *WAS[t_.key], "2026-06-30", "2027-03-31")
        assert [o["datum"] for o in b.orders] == o_h and nahe(b.depot.wert(), w_h, 1e-6), (saat, t_.key, len(b.orders), len(o_h))
ok("Papier und Backtest = einfache Rechnung nur nach dem Regeltext, fuer jede Taktik, auch bei wechselnder Schwankung", True)
k1, br = je["h1_nasdaq"], je["h1_bremse"]
ziele = [o["anteil_nachher"] for o in br.orders]
ok("Bremse: Ziel aendert sich fast taeglich, gehandelt wird selten", 5 < len(br.orders) < len(br.verlauf) * 0.7
   and any(0.01 < abs(x * 3 - round(x * 3)) for x in ziele), (len(br.orders), len(br.verlauf)))
ok("Papier: ein Eintrag je Xetra-Tag, keiner doppelt", len({x[0] for x in k1.verlauf}) == len(k1.verlauf) and
   [x[0] for x in k1.verlauf] == [str(x.date()) for x in K[NASDAQ_ETF].index if k1.start < str(x.date()) <= k1.letzter_tag])
ok("Papier: keine Fehlermeldung im Protokoll", not any("FEHLER" in m for m in meld), [m for m in meld if "FEHLER" in m][:3])
ok("Papier: keine Order gilt als nachgeholt", len(k1.orders) > 3 and not any(o["nachgeholt"] for o in k1.orders))
ok("Papier: Halten kauft genau einmal", len(je["halten_nasdaq"].orders) == 1)
ok("Abgleich meldet OK", ep.abgleich(tmp, welt.holen, welt.holen_5m).count("OK") == 4, ep.abgleich(tmp, welt.holen, welt.holen_5m))
bericht = "\n".join(ep.bericht_zeilen(tmp))
ok("Bericht enthaelt alle Taktiken, nur das Geteilte Konto ist hier nicht gestartet", all(x.titel in bericht for x in TAKTIKEN()) and bericht.count("noch nicht gestartet") == 1)


# ---------------------------------------------------------------- 8 Erststart, Ausfall, fehlende und kaputte Kurse
def lauf_bis(p_, welt_, von, bis_, stoeren=None):
    """Jeden Abend ein Lauf. `stoeren(tag)` darf die Welt vorher veraendern."""
    t_ = von
    while t_ <= bis_:
        if stoeren:
            stoeren(t_)
        welt_.jetzt = abend(t_)
        p_.lauf(welt_.jetzt)
        t_ += timedelta(days=1)
    return p_.konten[0]


A, E = date(2027, 1, 11), date(2027, 2, 12)                      # Vergleich: derselbe Zeitraum ohne jede Stoerung
w0 = Welt(K)
soll = lauf_bis(papier([H1Drittel()], ordner(), w0, []), w0, A, E)
assert len(soll.orders) >= 3
gleich = lambda x: nahe(x.depot.wert(), soll.depot.wert(), 1e-6) and [(o["datum"], o["kurs"]) for o in x.orders] == [(o["datum"], o["kurs"]) for o in soll.orders]

# Erststart tagsueber: Der Kaufkurs von heute frueh ist schon bekannt, also erst am Abend anfangen
w, meld = Welt(K), []
p = papier([H1Drittel()], ordner(), w, meld)
w.jetzt = datetime(2027, 1, 11, 13, 0, tzinfo=timezone.utc)
ok("Erststart am Handelstag um 14 Uhr: wartet bis zum Abend", p.lauf(w.jetzt) is False and w.abrufe == 0 and p.konten[0].letzter_tag == "")
ok("Erststart: danach wie ohne Umweg", gleich(lauf_bis(p, w, A, E)))

# Dienst faellt ueber mehrere Tage aus und kommt mittags wieder: gleiche Orders, die spaeten als nachgeholt markiert
w, meld, o_ = Welt(K), [], ordner()
lauf_bis(papier([H1Drittel()], o_, w, meld), w, A, date(2027, 1, 12))
p = papier([H1Drittel()], o_, w, meld)
rueck = pd.Timestamp(soll.orders[-1]["datum"]).date()
w.jetzt = datetime(rueck.year, rueck.month, rueck.day, 12, 0, tzinfo=timezone.utc)
p.lauf(w.jetzt)
k = lauf_bis(p, w, rueck, E)
ok("Ausfall: nachgerechnet wie ohne Ausfall, unfertige Kerze nicht benutzt", gleich(k), (k.depot.wert(), soll.depot.wert()))
n_spaet = [bool(o["nachgeholt"]) for o in k.orders]
ok("Ausfall: Orders aus dieser Zeit sind als nachgeholt markiert, auch die von heute frueh", n_spaet[1:] == [True] * (len(n_spaet) - 1), n_spaet)

# Xetra-Tageskerzen fehlen dauerhaft (so geschehen am 18. und 21.12.2026): aus 5-Minuten-Kerzen gebaut
w, meld = Welt(K), []
w.fehlt = {(NASDAQ_ETF, o["datum"]) for o in soll.orders}
k = lauf_bis(papier([H1Drittel()], ordner(), w, meld), w, A, E)
ok("Xetra-Kerze fehlt: aus 5-Minuten-Kerzen gebaut, gleiches Ergebnis", gleich(k) and any("aus 5-Minuten-Kerzen gebaut" in m for m in meld))
ok("Xetra-Kerze fehlt: hoechstens ein Zusatzabruf je Abend", w.abrufe_5m <= len(soll.orders) + 1, w.abrufe_5m)
w.jetzt = abend(date(2026, 12, 30))
m5 = w.holen_5m([NASDAQ_ETF])[NASDAQ_ETF]
halb = ep.tage_aus_5m(m5)
ok("5-Minuten-Kerzen: 30.12. mit Schluss um 14 Uhr zaehlt als ganzer Tag", pd.Timestamp("2026-12-30") in halb.index)
ok("5-Minuten-Kerzen: angefangener Tag zaehlt nicht", pd.Timestamp("2026-12-30") not in ep.tage_aus_5m(m5.iloc[:-1]).index
   and pd.Timestamp("2026-12-30") not in ep.tage_aus_5m(m5.drop(m5.index[-3])).index)

# Auch keine 5-Minuten-Kerzen: warten, erst am Morgen weiter
w, meld = Welt(K), []
p = papier([H1Drittel()], ordner(), w, meld)
w.jetzt = abend(date(2027, 1, 11)); p.lauf(w.jetzt)
w.fehlt, w.ohne_5m = {(NASDAQ_ETF, "2027-01-12")}, True
w.jetzt = abend(date(2027, 1, 12)); r1 = p.lauf(w.jetzt)
r2 = p.lauf(w.jetzt + timedelta(seconds=10))
ok("Gar keine Xetra-Kurse: warten statt falsch buchen", r1 is False and r2 is False and p.konten[0].letzter_tag == "2027-01-11"
   and any("noch nicht bei Yahoo" in m for m in meld))
w.fehlt = set()
w.jetzt = abend(date(2027, 1, 12)) + timedelta(minutes=5)
ok("Kerze kommt nach: abgerechnet", p.lauf(w.jetzt) and p.konten[0].letzter_tag == "2027-01-12")
w.fehlt = {(NASDAQ_ETF, "2027-01-13")}
w.jetzt = datetime(2027, 1, 14, 7, 30, tzinfo=timezone.utc)
ok("Kerze fehlt dauerhaft: am Morgen weiter, Auftrag bleibt bestehen", p.lauf(w.jetzt) and p.konten[0].letzter_tag == "2027-01-13"
   and p.konten[0].auftrag is not None)

# Yahoo liefert an einem Abend nur 5 Zeilen: der Tag darf nicht als erledigt gelten
w, meld = Welt(K), []
p = papier([H1Drittel()], ordner(), w, meld)


def kurz(t_):
    if t_.weekday() < 5 and str(t_) in [o["datum"] for o in soll.orders]:
        w.nur_zeilen = {NASDAQ: 5}
        w.jetzt = abend(t_) - timedelta(minutes=10)
        p.lauf(w.jetzt)
        w.nur_zeilen = {}


ok("Abgeschnittene Antwort: spaeter noch einmal, gleiches Ergebnis", gleich(lauf_bis(p, w, A, E, kurz)) and any("nur 5 Kerzen" in m for m in meld))

# Platte voll beim Speichern: der Tag gilt erst als erledigt, wenn er auf der Platte steht
w, meld, o_ = Welt(K), [], ordner()
p = papier([H1Drittel()], o_, w, meld)
lauf_bis(p, w, A, date(2027, 1, 14))
echt, p._speichern = p._speichern, lambda k_: 1 / 0
w.jetzt = abend(date(2027, 1, 15))
r1 = p.lauf(w.jetzt)
ok("Speichern klappt nicht: der Tag bleibt offen, nichts ist halb gebucht", r1 is False and p.konten[0].letzter_tag == "2027-01-14")
p._speichern = echt
w.jetzt += timedelta(minutes=5)
p.lauf(w.jetzt)
ok("Speichern klappt wieder: derselbe Tag einmal gebucht, gleiches Ergebnis",
   json.loads((o_ / "h1_nasdaq" / "konto.json").read_text(encoding="utf-8"))["letzter_tag"] == "2027-01-15"
   and gleich(lauf_bis(p, w, date(2027, 1, 16), E)))

# ---------------------------------------------------------------- 9 Splits und Kurssprünge
k = ep.Konto(Halten())
k.auftrag = dict(ziel={NASDAQ_ETF: 1.0}, grund="t", signal_tag="x", erstellt="")
tage_ = [x for x in K[NASDAQ_ETF].index if x >= pd.Timestamp("2026-10-01")]
k.tag_verarbeiten(tage_[0], K)
vorher, einstand = k.depot.wert(), k.depot.einstand[NASDAQ_ETF]
KS = {s: x.copy() for s, x in K.items()}
KS[NASDAQ_ETF][["open", "high", "low", "close"]] /= 10          # 1:10-Split, Yahoo rechnet die ganze Historie um
m = k.kurs_korrektur(KS)
ok("Split: Stueckzahl und Einstand umgerechnet, Kontowert bleibt", len(m) == 1 and nahe(k.depot.wert(), vorher, 1e-6)
   and nahe(k.depot.einstand[NASDAQ_ETF], einstand / 10, 1e-9))
KS[NASDAQ_ETF].loc[tage_[0], "close"] *= 1.005                  # Yahoo aendert den Schluss um 0,5 %: melden, nicht umrechnen
stueck = k.depot.stueck[NASDAQ_ETF]
m = k.kurs_korrektur(KS)
ok("Kleine Kurskorrektur: nur eine Meldung", len(m) == 1 and "geaendert" in m[0] and k.depot.stueck[NASDAQ_ETF] == stueck)

split_tag = pd.Timestamp(soll.orders[1]["datum"])


def verspaeteter_split(ab_abend):
    """Ab dem Split-Tag Kurse durch 10. Die alten Kerzen rechnet Yahoo erst am Abend `ab_abend` um."""
    def f(s, x):
        if s == NASDAQ_ETF and x.index[-1] >= split_tag:
            alles = w.jetzt >= ab_abend
            x.loc[x.index >= (x.index[0] if alles else split_tag), ["open", "high", "low", "close"]] /= 10
        return x
    return f


w, meld = Welt(K), []
umstellung = abend((split_tag + timedelta(days=1)).date())
w.umbau = verspaeteter_split(umstellung)
k = lauf_bis(papier([H1Drittel()], ordner(), w, meld), w, A, E)
ok("Split kommt bei Yahoo einen Tag zu spaet: warten, dann richtig", nahe(k.depot.wert(), soll.depot.wert(), 1e-6)
   and any("Split oder Datenfehler" in m for m in meld) and any("Split erkannt" in m for m in meld), (k.depot.wert(), soll.depot.wert()))


for spalten in (["open", "high", "low", "close"], ["close"]):
    def ein_abend_falsch(s, x):
        if s == NASDAQ_ETF and w.jetzt == abend(split_tag.date()):
            x.loc[x.index[-1], spalten] /= 100
        return x

    w, meld = Welt(K), []
    w.umbau = ein_abend_falsch
    k = lauf_bis(papier([H1Drittel()], ordner(), w, meld), w, A, E)
    assert gleich(k) and any("Datenfehler" in m for m in meld), spalten
ok("Ein Abend mit Kurs / 100 (ganze Kerze oder nur der Schluss): nicht abgerechnet, am naechsten Abend richtig", True)

# Ein alter Nasdaq-Schluss ist falsch. H1 merkt davon fast nichts, die Bremse wuerde sofort verkaufen und spaeter zurueckkaufen.
w0 = Welt(K)
soll_br = lauf_bis(papier([H1Bremse()], ordner(), w0, []), w0, A, E)
for zurueck, mal in ((6, 0.01), (6, 0.0), (6, 1.25), (21, 0.01), (1, 0.01)):
    def ein_schluss_falsch(s, x):
        if s == NASDAQ and w.jetzt == abend(date(2027, 1, 27)):
            x.iloc[-zurueck, x.columns.get_loc("close")] *= mal
        return x

    w, meld = Welt(K), []
    w.umbau = ein_schluss_falsch
    k = lauf_bis(papier([H1Bremse()], ordner(), w, meld), w, A, E)
    assert [o["datum"] for o in k.orders] == [o["datum"] for o in soll_br.orders] and nahe(k.depot.wert(), soll_br.depot.wert(), 1e-6), (zurueck, mal)
    assert sum("passt nicht zum Vortag" in m for m in meld) >= 1, (zurueck, mal, meld[:3])
ok("Ein falscher Nasdaq-Schluss unter den letzten 21: nicht abgerechnet, am naechsten Abend richtig", len(soll_br.orders) > 3)


# ---------------------------------------------------------------- 10 Kaputte Taktik, kaputte Datei, fehlender Titel
class Kaputt(Halten):
    def ziel(self, schluss):
        raise RuntimeError("absichtlich kaputt")


class FremderTitel(Halten):
    etfs = ("GIBTESNICHT.DE",)


tmp3, meld = ordner(), []
w = Welt(K)
p = papier([Kaputt("kaputt"), FremderTitel("fremd"), Halten()], tmp3, w, meld)
w.jetzt = abend(date(2027, 1, 11))
for i in range(24 * 60):                                          # ein ganzer Tag, jede Minute ein Takt
    p.lauf(w.jetzt + timedelta(minutes=i))
ok("Kaputte Taktik und fehlender Titel halten die anderen nicht auf", p.konten[2].letzter_tag == "2027-01-11"
   and any("absichtlich kaputt" in m for m in meld) and any("GIBTESNICHT.DE" in m for m in meld))
ok("Nach einem Fehler wird die Pause laenger (kein Dauerabruf)", 10 < w.abrufe < 60, w.abrufe)
ok("konto.json ist gueltiges JSON", json.loads((tmp3 / "halten_nasdaq" / "konto.json").read_text(encoding="utf-8"))["art"] == "zielgewicht")

for schrott in ("", "{\"depot\": {\"barg", "{}"):
    w, meld, o_ = Welt(K), [], ordner()
    lauf_bis(papier([H1Drittel(), Halten()], o_, w, meld), w, A, date(2027, 1, 20))
    datei = o_ / "h1_nasdaq" / "konto.json"
    datei.write_text(schrott, encoding="utf-8")
    p = papier([H1Drittel(), Halten()], o_, w, meld)
    assert "Reserve" in meld[-1] and gleich(lauf_bis(p, w, date(2027, 1, 21), E)), schrott
ok("konto.json kaputt: Reserve vom Vortag, der Tag wird nachgerechnet", True)
datei.write_text("", encoding="utf-8")
datei.with_name("konto.alt.json").write_text("", encoding="utf-8")
p = papier([H1Drittel(), Halten()], o_, w, meld)
ok("Beide Dateien kaputt: nur diese Taktik ruht, der Bericht sagt es", [k.t.key for k in p.konten] == ["halten_nasdaq"]
   and "ruht" in meld[-1] and "unlesbar" in "\n".join(ep.bericht_zeilen(o_)) and datei.exists())

# ---------------------------------------------------------------- 11 Einbau in den Dienst (sim/paper.py)
from sim import paper

paper.DATA, paper.LOG = ordner(), ordner() / "sim.log"
gemeldet = []
paper.log = gemeldet.append


def kein_netz(*a, **k):
    raise RuntimeError("kein Netz im Test")


md.download = kein_netz
sim = paper.Simulation()
aufrufe = []
sim.etf.lauf = lambda jetzt: aufrufe.append("etf") or 1 / 0       # ETF-Teil stuerzt ab
sim.run_intraday = lambda jetzt: aufrufe.append("intraday")
sim.tick(datetime(2027, 1, 11, 15, 0, tzinfo=timezone.utc))
ok("Dienst: ETF-Teil laeuft in jedem Takt mit, ein Absturz haelt die Aktien-Taktiken nicht auf",
   aufrufe == ["etf", "intraday"] and any("ZeroDivisionError" in m for m in gemeldet))
ok("Dienst: Lebenszeichen nennt die ETF-Taktiken", "h1_nasdaq" in sim.heartbeat())

print(f"\nAlle {n_ok} Pruefungen bestanden.")
