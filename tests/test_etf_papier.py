"""Tests fuer den ETF-Papierhandel (sim/etf_papier.py, sim/zielgewichte.py). Ohne Netz.   python tests/test_etf_papier.py"""
import json
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sim import etf_papier as ep
from sim import marketdata as md
from sim.zielgewichte import NASDAQ, NASDAQ_ETF, H1Drittel, Halten, ZuWenigDaten

n_ok = 0


def ok(was: str, bed: bool, info="") -> None:
    global n_ok
    assert bed, f"FEHLER: {was} {info}"
    n_ok += 1
    print(f"ok  {was}")


def nahe(a, b, tol=1e-9):
    return abs(a - b) <= tol


# ---------------------------------------------------------------- Kalender
ok("Xetra zu: Karfreitag, Ostermontag, 1. Mai, Weihnachten, Silvester, Neujahr",
   not any(ep.xetra_offen(date(*d)) for d in ((2026, 4, 3), (2026, 4, 6), (2026, 5, 1), (2026, 12, 24), (2026, 12, 25),
                                             (2026, 12, 31), (2027, 1, 1), (2027, 3, 26), (2027, 3, 29), (2026, 12, 27))))
ok("Xetra offen an normalen Tagen und an US-Feiertagen",
   all(ep.xetra_offen(date(*d)) for d in ((2026, 12, 28), (2026, 12, 30), (2027, 1, 4), (2027, 1, 18), (2026, 11, 26))))


# ---------------------------------------------------------------- Regel H1
def reihe(werte, start="2025-01-01"):
    return pd.Series(np.array(werte, float), index=pd.bdate_range(start, periods=len(werte)))


h1 = H1Drittel()
ok("H1: steigender Markt -> 100 %", h1.ziel({NASDAQ: reihe(range(100, 350))})[0] == {NASDAQ_ETF: 1.0})
ok("H1: fallender Markt -> 0 %", h1.ziel({NASDAQ: reihe(range(400, 150, -1))})[0] == {NASDAQ_ETF: 0.0})
ok("H1: Schluss genau auf dem Durchschnitt zaehlt NICHT als drueber", h1.ziel({NASDAQ: reihe([100.0] * 250)})[0] == {NASDAQ_ETF: 0.0})
hoch_dann_runter = [100.0] * 100 + [200.0] * 95 + [140.0] * 54 + [150.0]
z, text = h1.ziel({NASDAQ: reihe(hoch_dann_runter)})
c = reihe(hoch_dann_runter)
soll = sum(150.0 > c.iloc[-n:].mean() for n in (50, 150, 200)) / 3
ok("H1: nur ein Teil der Drittel (von Hand nachgerechnet)", nahe(z[NASDAQ_ETF], soll) and 0 < soll < 1, (z, soll, text))
ok("H1: Einsatz 50 % halbiert", nahe(H1Drittel("x", 0.5).ziel({NASDAQ: reihe(range(100, 350))})[0][NASDAQ_ETF], 0.5))
for schlecht in (0, 1.5, -1):
    try:
        H1Drittel("x", schlecht)
        ok("H1: Einsatz ausserhalb 0..1 verboten", False, schlecht)
    except ValueError:
        pass
ok("H1: Einsatz ausserhalb 0 bis 100 % ist verboten (kein Hebel)", True)
try:
    h1.ziel({NASDAQ: reihe(range(100, 299))})
    ok("H1: zu wenig Historie", False)
except ZuWenigDaten:
    ok("H1: 199 Schlusskurse sind zu wenig, dann keine Entscheidung", True)

# ---------------------------------------------------------------- Depot
d = ep.Depot(1000)
o = d.umschichten("2026-01-02", {"A": 1.0}, {"A": 50.0}, "t")
ok("Depot: Kauf mit Kosten, Bargeld nie negativ", len(o) == 1 and nahe(d.bargeld, 0.0, 1e-9) and nahe(d.stueck["A"], 1000 / 1.0005 / 50))
o = d.umschichten("2026-01-05", {"A": 0.0}, {"A": 60.0}, "t")
ok("Depot: alles verkauft, Gewinn = Kontozuwachs", d.stueck["A"] == 0.0 and nahe(o[0]["gewinn_eur"], d.bargeld - 1000, 1e-9))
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


# ---------------------------------------------------------------- Kunstdaten: Nasdaq (US-Kalender) und ETF (Xetra-Kalender)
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


K = kunst()
b = ep.rechnen(H1Drittel(), K, "2026-07-01")
ok("Backtest laeuft und handelt", len(b.orders) >= 5 and len(b.verlauf) > 100, len(b.orders))
o0 = b.orders[0]
ok("Handel zur Xetra-Eroeffnung NACH dem Signal", nahe(o0["kurs"], K[NASDAQ_ETF].at[pd.Timestamp(o0["datum"]), "open"]))

# Kein Blick in die Zukunft: ab Stichtag voellig andere Kurse -> bis dahin gleiche Orders
stich = pd.Timestamp("2027-03-01")
K2 = {s: g.copy() for s, g in K.items()}
for g in K2.values():
    g.loc[g.index > stich, ["open", "high", "low", "close"]] *= 3.0
b2 = ep.rechnen(H1Drittel(), K2, "2026-07-01")
bis = lambda x: [o for o in x.orders if o["datum"] <= str(stich.date())]
ok("Kein Zukunftsblick: Orders bis zum Stichtag unveraendert", bis(b) == bis(b2) and len(bis(b)) >= 3)
K3 = {s: g.copy() for s, g in K.items()}       # Schluss des Handelstags selbst darf den Handel zur Eroeffnung nicht aendern
tag = pd.Timestamp(b.orders[2]["datum"])
K3[NASDAQ].loc[tag, "close"] *= 0.5
b3 = ep.rechnen(H1Drittel(), K3, "2026-07-01")
vor = lambda x: [o for o in x.orders if o["datum"] <= str(tag.date())]
ok("Der Nasdaq-Schluss vom selben Tag aendert den Handel dieses Tages nicht", vor(b) == vor(b3))


# ---------------------------------------------------------------- Papierhandel Abend fuer Abend = Backtest
class Welt:
    """Kuenstliches Yahoo: liefert nur, was zum Zeitpunkt `jetzt` schon bekannt ist."""

    def __init__(self, kerzen):
        self.k, self.jetzt, self.abrufe, self.fehlt = kerzen, None, 0, set()

    def holen(self, syms):
        self.abrufe += 1
        heute = self.jetzt.astimezone(ep.BERLIN).date()
        out = {}
        for s in syms:
            g = self.k[s][self.k[s].index.date <= heute]
            for sym, t in self.fehlt:
                if sym == s:
                    g = g[g.index != pd.Timestamp(t)]
            out[s] = g.copy()
        return out


def abend(t: date) -> datetime:
    return datetime(t.year, t.month, t.day, 21, 40, tzinfo=timezone.utc)      # 22:40 Berlin, nach US-Schluss


tmp = Path(tempfile.mkdtemp(prefix="etf_papier_"))
welt, meld = Welt(K), []
start, ende = date(2026, 12, 21), date(2027, 3, 12)
taktiken = lambda: [H1Drittel(), H1Drittel("h1_nasdaq_50", 0.5), Halten()]
p = ep.EtfPapier(taktiken(), tmp, meld.append, welt.holen)
t = start
while t <= ende:
    welt.jetzt = abend(t)
    p.lauf(welt.jetzt)
    vorher = welt.abrufe
    p.lauf(welt.jetzt + timedelta(minutes=1))
    assert welt.abrufe == vorher or t.weekday() >= 5, "zweiter Aufruf am selben Abend darf nichts mehr holen"
    if t.day in (7, 19):                                  # Neustart des Dienstes mitten im Lauf
        p = ep.EtfPapier(taktiken(), tmp, meld.append, welt.holen)
    t += timedelta(days=1)
k1 = p.konten[0]
b = ep.rechnen(H1Drittel(), K, (date.fromisoformat(k1.start) + timedelta(days=1)).isoformat(), k1.letzter_tag)
ok("Papier Abend fuer Abend (mit Neustarts, Feiertagen) = Backtest, auf den Cent",
   nahe(k1.depot.wert(), b.depot.wert(), 1e-6) and [o["datum"] for o in k1.orders] == [o["datum"] for o in b.orders],
   (k1.depot.wert(), b.depot.wert(), len(k1.orders), len(b.orders)))
ok("Papier: ein Eintrag je Xetra-Tag, keiner doppelt", len({x[0] for x in k1.verlauf}) == len(k1.verlauf) and
   [x[0] for x in k1.verlauf] == [str(x.date()) for x in K[NASDAQ_ETF].index if k1.start < str(x.date()) <= k1.letzter_tag])
ok("Papier: keine Fehlermeldung im Protokoll", not any("FEHLER" in m for m in meld), [m for m in meld if "FEHLER" in m][:3])
ok("Papier: Halten kauft genau einmal", len(p.konten[2].orders) == 1)
ok("Abgleich meldet OK", ep.abgleich(tmp, welt.holen).count("OK") == 3, ep.abgleich(tmp, welt.holen))
bericht = "\n".join(ep.bericht_zeilen(tmp))
ok("Bericht enthaelt alle Taktiken", all(x.titel in bericht for x in taktiken()) and "noch nicht gestartet" not in bericht)

# ---------------------------------------------------------------- Yahoo liefert die Xetra-Kerze zu spaet
tmp2 = Path(tempfile.mkdtemp(prefix="etf_papier_"))
welt, meld = Welt(K), []
p = ep.EtfPapier([H1Drittel()], tmp2, meld.append, welt.holen)
welt.jetzt = abend(date(2027, 1, 11)); p.lauf(welt.jetzt)
welt.fehlt = {(NASDAQ_ETF, "2027-01-12")}
welt.jetzt = abend(date(2027, 1, 12)); r1 = p.lauf(welt.jetzt)
r2 = p.lauf(welt.jetzt + timedelta(seconds=10))
ok("Fehlende Xetra-Kerze: warten statt falsch buchen", r1 is False and r2 is False and p.konten[0].letzter_tag == "2027-01-11"
   and any("noch nicht bei Yahoo" in m for m in meld))
welt.fehlt = set()
welt.jetzt = abend(date(2027, 1, 12)) + timedelta(minutes=5)
ok("Kerze kommt nach: abgerechnet", p.lauf(welt.jetzt) and p.konten[0].letzter_tag == "2027-01-12")
welt.fehlt = {(NASDAQ_ETF, "2027-01-13")}
welt.jetzt = datetime(2027, 1, 14, 8, 0, tzinfo=timezone.utc)
ok("Kerze fehlt dauerhaft: am Morgen weiter, Auftrag bleibt bestehen", p.lauf(welt.jetzt) and p.konten[0].letzter_tag == "2027-01-13"
   and p.konten[0].auftrag is not None)

# ---------------------------------------------------------------- Split und kaputte Taktik
k = ep.Konto(Halten())
k.auftrag = dict(ziel={NASDAQ_ETF: 1.0}, grund="t", signal_tag="x")
tage_ = [x for x in K[NASDAQ_ETF].index if x >= pd.Timestamp("2026-10-01")]
k.tag_verarbeiten(tage_[0], K)
vorher = k.depot.wert()
KS = {s: g.copy() for s, g in K.items()}
KS[NASDAQ_ETF][["open", "high", "low", "close"]] /= 10          # 1:10-Split, Yahoo rechnet die ganze Historie um
m = k.kurs_korrektur(KS)
ok("Split: Stueckzahl umgerechnet, Kontowert bleibt", len(m) == 1 and nahe(k.depot.wert(), vorher, 1e-6))


class Kaputt(Halten):
    def ziel(self, schluss):
        raise RuntimeError("absichtlich kaputt")


tmp3, meld = Path(tempfile.mkdtemp(prefix="etf_papier_")), []
welt = Welt(K)
p = ep.EtfPapier([Kaputt("kaputt"), Halten()], tmp3, meld.append, welt.holen)
welt.jetzt = abend(date(2027, 1, 11)); p.lauf(welt.jetzt)
ok("Kaputte Taktik haelt die anderen nicht auf", p.konten[1].letzter_tag == "2027-01-11" and any("absichtlich kaputt" in m for m in meld))
ok("konto.json ist gueltiges JSON", json.loads((tmp3 / "halten_nasdaq" / "konto.json").read_text(encoding="utf-8"))["art"] == "zielgewicht")

print(f"\nAlle {n_ok} Pruefungen bestanden.")
