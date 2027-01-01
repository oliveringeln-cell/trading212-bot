"""Suche 11: Dollar-Absicherung. Wird Kandidat A besser, wenn er bei steigendem Euro in den abgesicherten Nasdaq-100-ETF wechselt?

  python -m sim.suche.runde11 eichen      Schritt 1: Könnte ein guter Fund die Proben überhaupt bestehen? Erfundene Wechselkurse, keine echte Variante
  python -m sim.suche.runde11 lernen      Schritt 2: die 20 echten Varianten bis 2012
  python -m sim.suche.runde11 pruefen     Schritt 3: 2013–2020 mit dem ETF und die lange Zeit bis 2020, alle Proben
  python -m sim.suche.runde11 text        Tabellen für den Bericht (runde11_text.py)

Varianten, Proben und „besser als A“ stehen in gemeinsam/wissen/taktik-suche-11.md und waren angemeldet, bevor hier gerechnet wurde. Jeder
Schritt läuft erst, wenn der davor gespeichert ist. Alles endet am 2020-12-31.

Kandidat A entscheidet wie immer, WIE VIEL Nasdaq-100 im Depot liegt. Neu ist nur, in welchem von zwei ETFs: im normalen (er macht jede
Bewegung des Dollars mit) oder im abgesicherten (er macht sie nicht mit, dafür kostet oder bringt er den Zinsunterschied, siehe waehrung.py).
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np

from sim.suche import daten, waehrung
from sim.suche.bausteine import BAUSTEINE, TAGE_JE_MONAT, registriere
from sim.suche.vergleich import A
from sim.suche.welten import Korb, Welt, mehrmarkt

FAMILIE = "dollar_absicherung"
IM_PROTOKOLL = "Dollar-Absicherung (Zusatz zu A)"
PROTOKOLL = Path(__file__).resolve().parents[2] / "gemeinsam" / "wissen" / "suchprotokoll.csv"
LERNEN_BIS, ENDE = "2012-12-31", "2020-12-31"
KURS_AB = "1971-02-01"                        # ab hier sind beide Zinsen bekannt


# ---------------------------------------------------------------------------
# 1 Zwei Welten mit je zwei Anlagen: „nasdaq“ (normal) und „abgesichert“
def dollar_je_euro(R: dict) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Name -> (Tage, Kurs), nach oben heißt: Der Euro steigt. kassa: der amtliche Kurs (Frankfurt 13 Uhr, seit 1999 EZB 14:15 Uhr).
    zins: derselbe Kurs, dazu jeden Tag Zinsunterschied und Aufschlag. So liefe der abgesicherte ETF gegen den normalen."""
    fx = R["eur_je_usd"]
    i = int(np.searchsorted(fx.tage, daten.tag(KURS_AB)))
    t, k = fx.tage[i:], np.divide(1.0, fx.close[i:])
    return {"kassa": (t, k), "zins": (t, np.multiply(k, np.cumprod(waehrung.zins_faktor(t, R))))}


def _mit_kurs(w: Welt, R: dict) -> Korb:
    """Nur die ersten zwei Anlagen behalten und den Dollarkurs anheften: zu jedem Handelstag der letzte Kurs, der STRENG davor liegt."""
    w = Welt(w.name, w.gruppe, w.tage, w.rollen[:2], w.klassen[:2], w.on[:, :2], w.idt[:, :2], w.wert[:, :2], w.sig[:2], w.start)
    w.warner = {n: (k, np.searchsorted(t, w.tage, side="left") - 1) for n, (t, k) in dollar_je_euro(R).items()}
    return Korb(w)


def nachbau(R: dict) -> Korb:
    """Nasdaq in DM und Euro ab 1971. Die anderen Anlagen sind nur dabei, damit es genau dieselben Handelstage sind wie in den Suchen davor."""
    fx, na = R["eur_je_usd"], R["nasdaq"]
    return _mit_kurs(mehrmarkt("DE", "Korb in Euro", [
        ("nasdaq", "aktie", na, fx, na), ("abgesichert", "aktie", waehrung.abgesichert(na, R), None, na), ("sp500", "aktie", R["sp500"], fx, None),
        ("dax", "aktie", R["dax"], None, None), ("gold", "gold", R["gold"], None, None), ("anleihen", "anleihe", R["anleihen"], fx, None)], "1971-02-05"), R)


def etf(R: dict) -> Korb:
    """Der echte ETF SXRV.DE, daneben derselbe ETF ohne Dollar. Den echten abgesicherten gibt es erst seit September 2018."""
    x = R["SXRV.DE"]
    return _mit_kurs(mehrmarkt("ETF nasdaq", "Euro-ETF", [
        ("nasdaq", "aktie", x, None, R["nasdaq"]), ("abgesichert", "aktie", waehrung.abgesichert(x, R, R["eur_je_usd"]), None, R["nasdaq"])], "2010-11-02", start=1), R)


# ---------------------------------------------------------------------------
# 2 Baustein und Varianten
def anteile(k: np.ndarray, p: dict) -> np.ndarray:
    """Welcher Teil der Position gehört in den abgesicherten ETF? k: Dollar je Euro, Zeile = Tag, gern viele Welten nebeneinander.
    durchschnitt: Anteil der Durchschnitte, über denen der Kurs heute liegt. rueckblick: Anteil der Monatslängen, über die er gestiegen ist.
    Jeder Wert nutzt nur Kurse bis zu seinem eigenen Tag. Solange die Vorgeschichte nicht reicht, wird nicht abgesichert."""
    if p["art"] == "fest":
        return np.full(k.shape, float(p["anteil"]))
    s, laengen = np.zeros(k.shape), p["laengen"]
    if p["art"] == "durchschnitt":
        summe = np.cumsum(k, axis=0)
        for n in laengen:
            vor = np.concatenate([np.zeros((1, *k.shape[1:])), summe[:-n]])
            s[n - 1:] += k[n - 1:] > np.subtract(summe[n - 1:], vor) / n
    elif p["art"] == "rueckblick":
        for n in laengen:
            s[TAGE_JE_MONAT * n:] += k[TAGE_JE_MONAT * n:] > k[:-TAGE_JE_MONAT * n]
    else:
        raise ValueError(p["art"])
    return s / len(laengen)


def anteil_je_tag(p: dict, korb: Korb) -> np.ndarray:
    """Abgesicherter Anteil an jedem Handelstag."""
    w = korb.welt
    k, karte = w.warner[p.get("kurs", "kassa")]
    return w.merke(("absicherung", tuple(sorted(p.items()))), lambda: np.where(karte >= 0, anteile(k, p)[np.maximum(karte, 0)], 0.0))


def _absicherung(W, p, korb):
    """Die Position von A auf beide ETFs verteilen."""
    h, k, s = anteil_je_tag(p, korb), korb.kern, korb.rolle("abgesichert")
    W[:, s] = W[:, k] * h
    W[:, k] *= 1 - h
    return W


if "absicherung" not in BAUSTEINE:
    registriere("absicherung", 3, _absicherung, lambda p: len(p.get("laengen", ())))
    BAUSTEINE["absicherung"]["alle"] = True                      # nutzt beide ETFs, wichtig für den Vergleich mit der festen Mischung


def _v(kurs: str, art: str, *laengen) -> dict:
    return {**A, "absicherung": {"kurs": kurs, "art": art, "laengen": tuple(laengen)}}


DRITTEL = (50, 150, 200)
VARIANTEN = [_v(k, *x) for k in ("kassa", "zins") for x in [("durchschnitt", *DRITTEL)] + [("durchschnitt", n) for n in (50, 100, 150, 200, 250)]
             + [("rueckblick", m) for m in (3, 6, 12)] + [("rueckblick", 3, 6, 12)]]
KANDIDAT = VARIANTEN[0]
FEST = {"immer abgesichert": {**A, "absicherung": {"art": "fest", "anteil": 1.0}}, "immer zur Hälfte": {**A, "absicherung": {"art": "fest", "anteil": 0.5}}}


# ---------------------------------------------------------------------------
def angemeldet() -> bool:
    with PROTOKOLL.open(encoding="utf-8", newline="") as f:
        return any(z["familie"] == IM_PROTOKOLL for z in csv.DictReader(f, delimiter=";"))


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
