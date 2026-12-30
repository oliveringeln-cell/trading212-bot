"""Gates und Zusatzfragen für einzelne Taktiken, gerechnet auf den echten Handels-ETFs in Euro.

Gates aus gemeinsam/wissen/suchregeln.md, alle nach Kosten, alle müssen gelten:
  calmar     Jahresrendite / größter Rücksetzer besser als Halten desselben Marktes. Familien mit mehreren Anlagen
             müssen zusätzlich die feste Mischung ihrer Anlagen schlagen (gleiche Teile, jährlich angeglichen).
  dd         größter Rücksetzer höchstens 20 %
  jahre      mindestens 60 % der Kalenderjahre im Plus
  nachbarn   jeder Nachbar (jede Zahl einen Schritt höher und tiefer) erreicht mindestens 70 % des Calmar
  kosten2    bei doppelten Kosten immer noch besser als Halten (und als die Mischung)
  trades     mindestens 30 Verkäufe (jeder Verkauf schließt eine Position ganz oder teilweise ab)
Jeder Zeitraum startet mit leerem Depot am ersten Handelstag, die Signale kennen aber die Kurse davor.
"""
from __future__ import annotations

import numpy as np

from sim.suche import rechner
from sim.suche.bausteine import gewichte, kurz, nutzt, schwelle, trend
from sim.suche.daten import SIEGEL_AB, datum, kalender, tag
from sim.suche.welten import Korb

PRUEFEN = ("2013-01-01", "2020-12-31")
VERSIEGELT = (SIEGEL_AB, "2100-01-01")
NOTBREMSE = (0.10, 21)           # Kill-Switch: 10 % unter dem Hoch alles verkaufen, 21 Handelstage Pause
KRISEN = [("1929–32", "1929-09-01", "1932-06-30"), ("1937/38", "1937-03-01", "1938-03-31"), ("1973/74", "1973-01-01", "1974-12-31"),
          ("1987", "1987-08-01", "1987-12-31"), ("2000–03", "2000-03-01", "2003-03-31"), ("2008", "2007-10-01", "2009-03-31"),
          ("2020", "2020-02-01", "2020-04-30"), ("2022", "2022-01-01", "2022-12-31")]


# ---------------------------------------------------------------------------
def _erste_zeile(W: np.ndarray, a: int) -> np.ndarray:
    """Gewichte ab Zeile a. Fällt der Start auf einen Tag ohne Entscheidung, gilt die letzte davor."""
    X = W[a:].copy()
    for k in range(X.shape[1]):
        if np.isnan(X[0, k]):
            v = W[:a + 1, k]
            v = v[~np.isnan(v)]
            X[0, k] = v[-1] if len(v) else 0.0
    return X


def konto(W: np.ndarray, korb: Korb, von, bis, h: float, kosten: float = rechner.KOSTEN, einsatz: float = 1.0, notbremse=None) -> dict:
    """Kontoverlauf und Kennzahlen im Zeitraum. einsatz 0,5 = halbe Gewichte, der Rest bleibt Bargeld."""
    w = korb.welt
    s = rechner.zeitraum(w.tage, von, bis)
    X = _erste_zeile(W[:s.stop], s.start) * einsatz
    on, idt, tage = w.on[s], w.idt[s], w.tage[s]
    if notbremse:
        r = rechner.einfach(on, idt, X, h * einsatz, kosten, notbremse)
        k = rechner.kennzahlen(r["konto"], tage, r["umsatz"], r["verkaeufe"])
        k["notbremse"] = [str(datum(tage[i]).date()) for i in r["ausgeloest"]]
        E = r["konto"]
    else:
        E, u, v = rechner.lauf(on[:, None], idt[:, None], X[:, None, None], h * einsatz, kosten)
        E = E[:, 0, 0]
        k = rechner.kennzahlen(E, tage, u[0, 0], v[0, 0])
    k["_konto"], k["_tage"] = E, tage
    return k


def fest(korb: Korb, ks: list[int]) -> np.ndarray:
    """Feste Mischung der Anlagen ks zu gleichen Teilen, jährlich angeglichen. Eine Anlage = einfaches Halten."""
    erlaubt = [korb.welt.rollen[k] for k in ks]
    return rechner.halten_gewichte(Korb(korb.welt, ohne=tuple(r for r in korb.welt.rollen if r not in erlaubt)))


def ohne_verlauf(k: dict) -> dict:
    return {a: b for a, b in k.items() if not a.startswith("_")}


def _calmar(k: dict) -> float:
    return np.inf if k["calmar"] is None else k["calmar"]


# ---------------------------------------------------------------------------
def gates(f, taktik: dict, korb: Korb, von, bis) -> dict:
    h = schwelle(taktik)
    W = gewichte(taktik, korb)
    t = konto(W, korb, von, bis, h, f.kosten)
    t2 = konto(W, korb, von, bis, h, 2 * f.kosten)
    massstab = {"halten": konto(fest(korb, list(np.flatnonzero(korb.risiko)) if f.halten_alle else [korb.kern]), korb, von, bis, 0.0, f.kosten)}
    ks = nutzt(taktik, korb)
    if f.mischung and len(ks) > 1:
        massstab["mischung"] = konto(fest(korb, ks), korb, von, bis, 0.0, f.kosten)
    ziel = max(_calmar(m) for m in massstab.values())
    nb = []
    for n in f.nachbarn(taktik):
        x = konto(gewichte(n, korb), korb, von, bis, schwelle(n), f.kosten)
        nb.append(dict(taktik=kurz(n), calmar=_calmar(x), monat=x["monat"], dd=x["dd"]))
    c = _calmar(t)
    schlechtester = min((n["calmar"] for n in nb), default=c)
    g = dict(calmar=c > ziel, dd=t["dd"] >= -20.0, jahre=t["jahre_plus"] >= 0.60, nachbarn=bool(c > 0 and schlechtester >= 0.70 * c),
             kosten2=_calmar(t2) > ziel, trades=t["verkaeufe"] >= f.min_trades)
    return dict(taktik=taktik, kurz=kurz(taktik), von=str(datum(t["_tage"][0]).date()), bis=str(datum(t["_tage"][-1]).date()),
                gates={k: bool(v) for k, v in g.items()}, bestanden=bool(all(g.values())), ergebnis=ohne_verlauf(t), doppelte_kosten=ohne_verlauf(t2),
                massstab={k: ohne_verlauf(v) for k, v in massstab.items()}, nachbar_min=float(schlechtester / c) if c > 0 else None, nachbarn=nb)


def zusatz(f, taktik: dict, korb: Korb, von, bis) -> dict:
    """Fragen, die kein Gate sind: halber Einsatz, Kill-Switch, Depot am letzten Tag."""
    h = schwelle(taktik)
    W = gewichte(taktik, korb)
    s = rechner.zeitraum(korb.welt.tage, von, bis)
    X = _erste_zeile(W[:s.stop], s.start)
    letzte = [X[:, k][~np.isnan(X[:, k])][-1] for k in range(X.shape[1])]
    leer = np.isnan(X)
    if (leer.any(1) & ~leer.all(1)).any():       # Familie K: Oft entscheidet nur ein Teil des Kontos. Für die anderen Anlagen gilt die letzte Entscheidung weiter
        X = np.stack([x[np.maximum.accumulate(np.where(np.isnan(x), 0, np.arange(len(x))))] for x in X.T], axis=1)
    return dict(einsatz_50=ohne_verlauf(konto(W, korb, von, bis, h, f.kosten, 0.5)),
                notbremse=ohne_verlauf(konto(W, korb, von, bis, h, f.kosten, 1.0, NOTBREMSE)),
                notbremse_50=ohne_verlauf(konto(W, korb, von, bis, h, f.kosten, 0.5, NOTBREMSE)),
                investiert=float(np.nanmean(np.nansum(X, axis=1)[~np.isnan(X).all(1)])),
                heute={r: round(float(g), 4) for r, g in zip(korb.welt.rollen, letzte)})


def krisen(taktik: dict, korb: Korb, kosten: float = rechner.KOSTEN, liste=KRISEN) -> list[dict]:
    """Ergebnis in den großen Einbrüchen, aus durchlaufenden Konten (die Regel war vorher schon investiert)."""
    w = korb.welt
    verlauf = {}
    for n, W, h in (("taktik", gewichte(taktik, korb), schwelle(taktik)), ("h1", h1_gewichte(korb), H1_SCHWELLE), ("halten", rechner.halten_gewichte(korb), 0.0)):
        verlauf[n] = rechner.lauf(w.on[:, None], w.idt[:, None], W[:, None, None], h, kosten)[0][:, 0, 0]
    out = []
    for name, von, bis in liste:
        s = rechner.zeitraum(w.tage, von, bis)
        if s.start < max(w.start, 1) or s.stop - s.start < 20 or w.tage[s.stop - 1] < tag(bis) - 40:
            continue
        z = dict(krise=name)
        for n, e in verlauf.items():
            x = e[s.start - 1:s.stop]
            z[n] = 100 * float(x[-1] / x[0] - 1)
            z[n + "_dd"] = 100 * float((x / np.maximum.accumulate(x) - 1).min())
        out.append(z)
    return out


def h1_gewichte(korb: Korb) -> np.ndarray:
    """H1 als Vergleich: je ein Drittel, solange der Schluss über SMA50, SMA150, SMA200 liegt."""
    w = korb.welt
    W = np.zeros((w.T, w.K))
    if korb.kern is None:                    # nur Branchen, kein Gesamtmarkt: Dort gibt es H1 nicht, die Zeile bleibt bei 0
        return W
    W[:, korb.kern] = sum(trend(w, korb.kern, n) for n in (50, 150, 200)) / 3
    return W


H1_SCHWELLE = 0.17               # mehr als ein halbes Drittel: handelt nur, wenn ein Drittel wechselt


# ---------------------------------------------------------------------------
def monatsstaende(k: dict) -> dict:
    """Kontostand am Ende jedes Monats (für Grafiken)."""
    m = kalender(k["_tage"]).strftime("%Y-%m")
    return {a: round(float(b), 5) for a, b in zip(m, k["_konto"])}          # der letzte Tag des Monats gewinnt


def vorsprung(verlauf: dict, gegen: str, laeufe: int = 20000, stueck: int = 3) -> dict:
    """Wie sicher ist der Vorsprung? Die Monate werden in 3-Monats-Stücken neu zusammengewürfelt, für beide Konten gleich.
    Ergebnis: Anteil der Fälle, in denen die Taktik vorn liegt. Rücksetzer hier nur an Monatsenden gemessen."""
    rng = np.random.default_rng(1)
    T = len(verlauf["taktik"])
    i = (rng.integers(0, T, (-(-T // stueck), 1, laeufe)) + np.arange(stueck)[None, :, None]).reshape(-1, laeufe)[:T] % T
    k = {}
    for n in ("taktik", gegen):
        e = np.array([1.0, *verlauf[n].values()])
        for art, r in (("echt", (e[1:] / e[:-1])[:, None]), ("gewuerfelt", (e[1:] / e[:-1])[i])):
            x = np.concatenate([np.ones((1, r.shape[1])), np.cumprod(r, axis=0)])
            jahr, dd = x[-1] ** (12 / T) - 1, (1 - x / np.maximum.accumulate(x, axis=0)).max(0)
            k[n, art] = jahr, dd, jahr / np.maximum(dd, 1e-9)
    a, b = k["taktik", "gewuerfelt"], k[gegen, "gewuerfelt"]
    return dict(rendite=float((a[0] > b[0]).mean()), dd=float((a[1] < b[1]).mean()), calmar=float((a[2] > b[2]).mean()),
                calmar_monatsenden=float(k["taktik", "echt"][2][0]), calmar_monatsenden_gegen=float(k[gegen, "echt"][2][0]))


def paar(f, taktik, korb, von, bis, massstab) -> dict:
    """Taktik, H1 und Vergleichsmaßstab in derselben Welt und Zeit."""
    return dict(taktik=ohne_verlauf(konto(gewichte(taktik, korb), korb, von, bis, schwelle(taktik), f.kosten)),
                h1=ohne_verlauf(konto(h1_gewichte(korb), korb, von, bis, H1_SCHWELLE, f.kosten)),
                halten=ohne_verlauf(konto(massstab, korb, von, bis, 0.0, f.kosten)))


def maerkte_seit_beginn(f, taktik: dict, R: dict, bis) -> dict:
    """Je Lern-Welt die ganze Geschichte bis `bis`, ab dem ersten Tag mit genug Vorlauf."""
    out = {}
    for k in f.welten(R):
        von = datum(k.welt.tage[k.welt.start])
        out[f"{k.name} ab {von.year}"] = paar(f, taktik, k, von, bis, rechner.halten_gewichte(k))
    return out


def vollbild(f, taktik: dict, R: dict, von, bis) -> dict:
    """Alles, was über eine Taktik in einem Zeitraum zu sagen ist. Genau diese Rechnung läuft beim Öffnen des Siegels."""
    korb = f.handel(R)
    ks = nutzt(taktik, korb)
    konten = {"taktik": konto(gewichte(taktik, korb), korb, von, bis, schwelle(taktik), f.kosten),
              "h1": konto(h1_gewichte(korb), korb, von, bis, H1_SCHWELLE, f.kosten),
              "halten": konto(fest(korb, [korb.kern]), korb, von, bis, 0.0, f.kosten)}
    if len(ks) > 1:
        konten["mischung"] = konto(fest(korb, ks), korb, von, bis, 0.0, f.kosten)
    weitere, maerkte = {}, {}
    for name, bau in f.weitere.items():
        k = bau(R)
        weitere[name] = paar(f, taktik, k, von, bis, fest(k, nutzt(taktik, k)))
    for k in f.welten(R):
        s = rechner.zeitraum(k.welt.tage, von, bis)
        if s.stop - s.start > 250 and s.start >= max(k.welt.start, 1):
            maerkte[k.name] = paar(f, taktik, k, von, bis, rechner.halten_gewichte(k))
    return dict(gates=gates(f, taktik, korb, von, bis), h1=ohne_verlauf(konten["h1"]), halten=ohne_verlauf(konten["halten"]),
                mischung=ohne_verlauf(konten["mischung"]) if "mischung" in konten else None, zusatz=zusatz(f, taktik, korb, von, bis),
                weitere=weitere, maerkte=maerkte, krisen=krisen(taktik, korb, f.kosten),
                verlauf={n: monatsstaende(k) for n, k in konten.items()}, bis=str(datum(konten["taktik"]["_tage"][-1]).date()))
