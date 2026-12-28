"""Gegenprobe zur zweiten Runde: ein zweites, kleines Programm, nur nach dem Regeltext in gemeinsam/wissen/taktik-suche-2.md.

  python sim/suche/gegenprobe.py            D, E und Nasdaq halten, 2013 bis 2020
  python sim/suche/gegenprobe.py --neu      zusätzlich D ab 2021, erst wenn das Siegel von D geöffnet ist

Benutzt absichtlich NICHTS aus dem Werkzeug (kein Import aus sim.suche): einfache Listen und Schleifen, ein Tag nach dem anderen.
Kurse: ^NDX, ^GSPC, ^GDAXI, SXRV.DE und SXR8.DE aus dem Kerzen-Archiv (andere Quelle als das Werkzeug, nur lesend), die übrigen
ETFs gibt es nur in den Forschungsdateien.
"""
import csv
import gzip
import json
import math
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

DB = Path(os.environ.get("KERZEN_DB") or Path.home() / "trading212-daten" / "kerzen.db")
DATEIEN = Path(os.environ.get("FORSCHUNG_DIR") or Path.home() / "trading212-daten" / "forschung")
SIEGEL = Path(__file__).resolve().parent / "siegel" / "geteiltes_konto.json"
FUENF = ["SXRV.DE", "SXR8.DE", "EXS1.DE", "4GLD.DE", "IUSM.DE"]
GELD = "XEON.DE"
AB = "2010-11-02"
STAUB = 1e-9                     # Rundungsreste des Rechners sind keine Aufträge


def archiv(symbol, bis):
    """Datum -> (Eröffnung, Schluss, bereinigter Schluss) aus dem Kerzen-Archiv."""
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True, timeout=60)
    zeilen = con.execute("SELECT ts, open, close FROM kerzen WHERE symbol=? AND intervall='1d' AND quelle='yahoo' ORDER BY ts", [symbol]).fetchall()
    con.close()
    k = {datetime.fromtimestamp(ts, timezone.utc).date(): (o, c, c) for ts, o, c in zeilen if c and c > 0}
    return {d: x for d, x in k.items() if d.weekday() < 5 and str(d) <= bis}


def datei(symbol, bis):
    """Dasselbe aus den Forschungsdateien."""
    out = {}
    with gzip.open(DATEIEN / (symbol + ".csv.gz"), "rt", encoding="utf-8", newline="") as f:
        for x in csv.DictReader(f):
            d = datetime.fromisoformat(x["datum"][:10]).date()
            if x["close"] and float(x["close"]) > 0 and d.weekday() < 5 and str(d) <= bis:
                out[d] = (float(x["open"] or 0), float(x["close"]), float(x["adj"] or 0))
    return out


def etf(kurse):
    """Datum -> (Handelskurs, Wert): Wert = Schluss mit wieder angelegten Ausschüttungen. Gehandelt wird zur Eröffnung. Ist sie
    leer oder genau der Vortagesschluss, zum Schluss."""
    out, faktor, vor = {}, 1.0, None
    for d, (o, c, adj) in kurse.items():
        if vor and adj and vor[1] and abs(adj / c / (vor[1] / vor[0]) - 1) > 1e-6:
            faktor *= adj / c / (vor[1] / vor[0])
        frisch = o > 0 and abs(o / c - 1) < 0.35 and not (vor and abs(o / vor[0] - 1) <= 1e-6)
        out[d] = ((o if frisch else c) * faktor, c * faktor)
        vor = (c, adj)
    return out


class Lage:
    """Alle Kurse bis `bis` und die gemeinsamen Handelstage."""

    def __init__(self, bis):
        self.index = {s: archiv(s, bis) for s in ("^NDX", "^GSPC", "^GDAXI")}
        roh = {s: archiv(s, bis) if s in ("SXRV.DE", "SXR8.DE") else datei(s, bis) for s in FUENF + [GELD]}
        self.k = {s: etf({d: x for d, x in roh[s].items() if str(d) >= AB}) for s in roh}
        self.tage = [d for d in sorted(self.k["SXRV.DE"]) if all(d in self.k[s] for s in FUENF)]
        letzter = None                                                         # Geldmarkt: fehlt ein Tag, gilt der letzte Kurs
        for d in sorted(set(self.tage) | set(self.k[GELD])):
            letzter = self.k[GELD].get(d, letzter)
            self.k[GELD].setdefault(d, letzter)
        self.nr = {d: i for i, d in enumerate(self.tage)}
        self.schluss = {s: (list(x), [y[1] for y in x.values()]) for s, x in self.index.items()}

    def davor(self, index, tag, n):
        """Die letzten n Schlusskurse des Index vor diesem Tag."""
        d, c = self.schluss[index]
        lo, hi = 0, len(d)
        while lo < hi:
            m = (lo + hi) // 2
            lo, hi = (m + 1, hi) if d[m] < tag else (lo, m)
        return c[max(lo - n, 0):lo]

    def werte(self, s, i, n):
        """Die letzten n Werte des ETF vor Handelstag Nummer i."""
        return [self.k[s][d][1] for d in self.tage[max(i - n, 0):i]]


def abweichung(kurse):
    """Standardabweichung der Tagesrenditen (Logarithmus), durch n - 1 geteilt."""
    r = [math.log(b / a) for a, b in zip(kurse, kurse[1:])]
    m = sum(r) / len(r)
    return math.sqrt(sum((x - m) ** 2 for x in r) / (len(r) - 1))


def anteil_a(lage, tag):
    """Teil A: Regeltext von Kandidat A, Schritte 1 bis 3."""
    c = lage.davor("^NDX", tag, 200)
    a = sum(c[-1] > sum(c[-n:]) / n for n in (50, 150, 200)) / 3
    s = abweichung(c[-21:]) * math.sqrt(252) * 100
    return a * min(1, 20 / s), a, s


def geldmarkt_an(lage, i):
    w = lage.werte(GELD, i, 64)
    return len(w) == 64 and w[-1] / w[0] - 1 > 0.001


def rotation(lage, i, monate=6, plaetze=2):
    """Teil Rotation: Entscheidung am Handelstag Nummer i, ergibt ETF -> Anteil an diesem Teil des Kontos."""
    stark = {}
    for s in FUENF:
        w = lage.werte(s, i, 200)
        if len(w) == 200 and w[-1] > sum(w) / 200:
            stark[s] = w[-1] / w[-1 - 21 * monate] - 1
    beste = sorted(stark, key=lambda s: -stark[s])[:plaetze]
    soll = {s: 1 / plaetze for s in beste}
    if geldmarkt_an(lage, i):
        soll[GELD] = 1 - len(beste) / plaetze
    return soll, stark


def soll_d(lage, i, anteil=0.70):
    """Zielanteile von D am Handelstag Nummer i."""
    e = i
    while (lage.tage[e].year, lage.tage[e].month) == (lage.tage[e - 1].year, lage.tage[e - 1].month):
        e -= 1                                                                 # zurück zum ersten Handelstag des Monats
    soll = {s: (1 - anteil) * x for s, x in rotation(lage, e)[0].items()}
    soll["SXRV.DE"] = soll.get("SXRV.DE", 0) + anteil * anteil_a(lage, lage.tage[i])[0]
    return soll


def soll_e(lage, i):
    """Zielanteile der besten Variante von E: Plätze nach 1 / Schwankung (63 Tage), darin H1 für jede Anlage einzeln."""
    platz = {s: 1 / abweichung(lage.werte(s, i, 64)) for s in FUENF}
    soll = {}
    for s, index in zip(FUENF, ("^NDX", "^GSPC", "^GDAXI", None, None)):
        c = lage.davor(index, lage.tage[i], 200) if index else lage.werte(s, i, 200)
        soll[s] = platz[s] / sum(platz.values()) * sum(c[-1] > sum(c[-n:]) / n for n in (50, 150, 200)) / 3
    if geldmarkt_an(lage, i):
        soll[GELD] = 1 - sum(soll.values())
    return soll


def konto(lage, regel, von, bis, schwelle, kosten=0.1, zeige=None):
    """Ein Konto Tag für Tag. Gibt Ø Monat, größten Rücksetzer, Calmar, Verkäufe und Aufträge zurück."""
    h = kosten / 200
    bar, stueck, hoch, tief, verkaeufe, auftraege = 1.0, {}, 1.0, 0.0, 0, []
    tage = [d for d in lage.tage if von <= str(d) <= bis]
    for d in tage:
        i = lage.nr[d]
        kurs = {s: lage.k[s][d][0] for s in FUENF + [GELD]}
        wert = bar + sum(n * kurs[s] for s, n in stueck.items())
        soll, kaeufe = regel(lage, i), {}
        for s in FUENF + [GELD]:
            ist, ziel = stueck.get(s, 0) * kurs[s] / wert, soll.get(s, 0)
            if ziel == 0 and ist > 0 or abs(ziel - ist) > schwelle:
                if ziel < ist:
                    menge = stueck[s] if ziel == 0 else (ist - ziel) * wert / kurs[s]
                    bar += menge * kurs[s] * (1 - h)
                    stueck[s] -= menge
                    if ist - ziel > STAUB:
                        verkaeufe += 1
                        auftraege.append((d, s, ist, ziel))
                else:
                    kaeufe[s] = (ziel - ist) * wert
        noetig = sum(kaeufe.values()) * (1 + h)
        f = min(1, bar / noetig) if noetig else 1
        for s, betrag in kaeufe.items():
            stueck[s] = stueck.get(s, 0) + betrag * f / kurs[s]
            bar -= betrag * f * (1 + h)
            if betrag * f / wert > STAUB:
                auftraege.append((d, s, None, soll[s]))
        ende = bar + sum(n * lage.k[s][d][1] for s, n in stueck.items())
        hoch = max(hoch, ende)
        tief = min(tief, ende / hoch - 1)
    jahre = (tage[-1] - tage[0]).days / 365.25
    rendite = ende ** (1 / jahre) - 1
    return dict(monat=100 * ((1 + rendite) ** (1 / 12) - 1), dd=100 * tief, calmar=rendite / -tief, verkaeufe=verkaeufe, auftraege=auftraege, von=tage[0], bis=tage[-1])


def halten(lage, i):
    return {"SXRV.DE": 1.0}


def zeige(name, k):
    print(f"  {name:28s} {k['monat']:.4f} %/Monat  {k['dd']:.3f} %  Calmar {k['calmar']:.4f}  {k['verkaeufe']} Verkäufe  {len(k['auftraege'])} Aufträge  ({k['von']} bis {k['bis']})")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    neu = "--neu" in sys.argv
    if neu and not (SIEGEL.exists() and json.loads(SIEGEL.read_text(encoding="utf-8"))["geoeffnet"]):
        print("Abgelehnt: Kurse ab 2021 sind für D versiegelt, solange das Siegel nicht geöffnet ist.")
        return 2
    lage = Lage("9999" if neu else "2020-12-31")
    P = ("2013-01-01", "2020-12-31")
    zeige("D 70 / 6 Monate / 2 Plätze", konto(lage, soll_d, *P, 0.05))
    zeige("D bei doppelten Kosten", konto(lage, soll_d, *P, 0.05, kosten=0.2))
    zeige("D, halber Einsatz", konto(lage, lambda l, i: {s: x / 2 for s, x in soll_d(l, i).items()}, *P, 0.025))
    zeige("E, beste Variante", konto(lage, soll_e, *P, 0.02))
    zeige("Nasdaq halten (SXRV.DE)", konto(lage, halten, *P, 1.0 - 1e-9))
    print("\nPrüfpunkte D (Signal für den Handelstag, Kurse nur bis zum Tag davor)")
    for wann in ("2013-01-02", "2015-09-01", "2020-03-02", "2020-04-01", "2020-12-01"):
        i = next(j for j, d in enumerate(lage.tage) if str(d) >= wann)
        soll, stark = rotation(lage, i)
        a = anteil_a(lage, lage.tage[i])
        print(f"  {lage.tage[i]}  A: a {a[1]:.3f}, s {a[2]:.1f} -> {100 * a[0]:.1f} %   Stärke: " + ", ".join(f"{s} {100 * x:.1f}" for s, x in sorted(stark.items(), key=lambda x: -x[1]))
              + "   Soll: " + ", ".join(f"{s} {100 * x:.1f} %" for s, x in soll_d(lage, i).items() if x))
    if neu:
        print("\nAb 2021 (Siegel geöffnet)")
        zeige("D 70 / 6 Monate / 2 Plätze", konto(lage, soll_d, "2021-01-01", "9999", 0.05))
        zeige("Nasdaq halten (SXRV.DE)", konto(lage, halten, "2021-01-01", "9999", 1.0 - 1e-9))
        x = soll_d(lage, len(lage.tage) - 1)
        print(f"  Soll am letzten Handelstag {lage.tage[-1]}: " + ", ".join(f"{s} {100 * y:.1f} %" for s, y in x.items() if y))
    return 0


if __name__ == "__main__":
    sys.exit(main())
