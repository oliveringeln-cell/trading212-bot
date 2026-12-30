"""Prüfwelten: aus Reihen werden Rechen-Tafeln, auf denen eine Taktik Tag für Tag gerechnet wird.

Eine `Welt` hat einen gemeinsamen Kalender (Tage, an denen alle ihre Märkte offen waren) und je Anlage:
  on    Faktor vom letzten Schluss bis zum Handelskurs des Tages (über Nacht, mit Dividende und Wechselkurs)
  idt   Faktor vom Handelskurs bis zum Schluss desselben Tages
  wert  Wert der Anlage zum Schluss in der Währung der Welt, mit Dividenden (leer, solange es keine Kurse gibt)
  sig   Kursreihe für Trend und Schwankung auf ihrem EIGENEN Kalender, dazu für jeden Handelstag die Nummer des letzten
        Schlusses, der STRENG davor liegt. So kann nie ein Kurs vom selben Tag in die Entscheidung rutschen, und ein
        US-Schluss (22 Uhr) wirkt erst an der nächsten Xetra-Eröffnung.
  warner  seit Suche 3: Name -> (Werte, Karte wie bei sig) eines Frühwarners. Leer, außer warner.py hat etwas angeheftet.
Ein `Korb` ist eine Welt, in der einzelne Anlagen gesperrt sind (z. B. „ohne Gold“).
"""
from __future__ import annotations

import numpy as np

from sim.suche.daten import Reihe, _asof, tag

VORLAUF = 300                    # Handelstage, bevor eine Wertung beginnt (längster Durchschnitt 250 plus Reserve)
LUECKE_TAGE = 40                 # Kalendertage ohne Kurs, ab denen eine Anlage als „nicht kaufbar“ gilt


class Welt:
    def __init__(self, name, gruppe, tage, rollen, klassen, on, idt, wert, sig, start=None):
        self.name, self.gruppe, self.tage = name, gruppe, tage
        self.rollen, self.klassen = list(rollen), list(klassen)
        self.on, self.idt, self.wert, self.sig = on, idt, wert, sig
        self.da = np.isfinite(wert)
        self.start = min(VORLAUF, len(tage) - 1) if start is None else start
        self.cache: dict = {}
        self.warner: dict = {}

    @property
    def T(self):
        return len(self.tage)

    @property
    def K(self):
        return len(self.rollen)

    def merke(self, schluessel, f):
        """Zwischenspeicher für Signale, damit viele Taktiken sie nur einmal rechnen."""
        if schluessel not in self.cache:
            self.cache[schluessel] = f()
        return self.cache[schluessel]


class Korb:
    """Welt mit gesperrten Anlagen. kern = erste erlaubte Aktien-Anlage (die Reihenfolge der Rollen entscheidet)."""

    def __init__(self, welt: Welt, name: str | None = None, ohne: tuple = (), gruppe: str | None = None):
        self.welt, self.name, self.ohne = welt, name or welt.name, tuple(ohne)
        self.gruppe = gruppe or welt.gruppe
        self.aktiv = np.array([r not in self.ohne for r in welt.rollen])
        aktien = [k for k, c in enumerate(welt.klassen) if c == "aktie" and self.aktiv[k]]
        self.kern = aktien[0] if aktien else None
        self.risiko = np.array([c != "geld" for c in welt.klassen]) & self.aktiv
        geld = [k for k, c in enumerate(welt.klassen) if c == "geld" and self.aktiv[k]]
        self.geld = geld[0] if geld else None

    def rolle(self, name: str):
        """Nummer der Anlage, falls vorhanden und erlaubt."""
        if name in self.welt.rollen:
            k = self.welt.rollen.index(name)
            return k if self.aktiv[k] else None
        return None


# ---------------------------------------------------------------------------
def einzelmarkt(r: Reihe, gruppe: str, name: str | None = None) -> Welt:
    """Welt mit einer einzigen Anlage in ihrer Heimatwährung."""
    tr = r.tr
    h = tr * r.handel / r.close
    on = np.ones(len(tr))
    on[1:] = h[1:] / tr[:-1]
    karte = np.arange(len(tr)) - 1
    return Welt(name or r.name, gruppe, r.tage, [r.name], ["aktie"], on[:, None], (tr / h)[:, None], tr[:, None],
                [(r.close, karte)])


def _gemeinsamer_kalender(reihen: list[Reihe], von: int) -> np.ndarray:
    """Tage, an denen jede Anlage einen Kurs hat, die es zu der Zeit gibt."""
    alle = np.unique(np.concatenate([r.tage for r in reihen]))
    alle = alle[alle >= von]
    ok = np.ones(len(alle), bool)
    for r in reihen:
        i = np.searchsorted(r.tage, alle, side="right") - 1
        vor = np.where(i >= 0, r.tage[np.maximum(i, 0)], -10**9)
        nach = np.where(i + 1 < len(r.tage), r.tage[np.minimum(i + 1, len(r.tage) - 1)], 10**9)
        kurs = vor == alle
        aktiv = kurs | ((i >= 0) & (nach - vor <= LUECKE_TAGE))
        ok &= kurs | ~aktiv
    return alle[ok]


def mehrmarkt(name: str, gruppe: str, anlagen: list[tuple], von, start=None) -> Welt:
    """Welt mit mehreren Anlagen.

    anlagen: (rolle, klasse, Reihe, Umrechnung, Signalreihe). Umrechnung = Reihe oder None, mit der der Kurs malgenommen
    wird. Signalreihe = eigene Kursreihe für Trend und Schwankung, None = Wert der Anlage in der Währung der Welt.
    """
    kal = _gemeinsamer_kalender([a[2] for a in anlagen if a[1] != "geld"], tag(von))
    T, K = len(kal), len(anlagen)
    on, idt, wert, sig = np.ones((T, K)), np.ones((T, K)), np.full((T, K), np.nan), []
    for k, (rolle, klasse, r, fx, s) in enumerate(anlagen):
        i = np.searchsorted(r.tage, kal, side="right") - 1
        jung = (i >= 0) & (kal - r.tage[np.maximum(i, 0)] <= LUECKE_TAGE)
        kurs = i >= 0 if klasse == "geld" else (i >= 0) & (r.tage[np.maximum(i, 0)] == kal)
        gut = kurs & jung
        j = np.maximum(i, 0)
        f = np.ones(T) if fx is None else _asof(kal, fx.tage, fx.close)
        c = np.where(gut, r.tr[j] * f, np.nan)
        h = np.where(gut, r.tr[j] * r.handel[j] / r.close[j] * f, np.nan)
        wert[:, k] = c
        a = np.ones(T)
        a[1:] = h[1:] / c[:-1]
        on[:, k] = np.where(np.isfinite(a), a, 1.0)
        b = c / h
        idt[:, k] = np.where(np.isfinite(b), b, 1.0)
        # erster Tag nach einer Lücke: kein gültiger Vortag, Bewegung des Tages zählt nicht
        neu = np.isfinite(c) & ~np.isfinite(np.concatenate([[np.nan], c[:-1]]))
        on[neu, k], idt[neu, k] = 1.0, 1.0
        if s is None:
            sig.append((wert[:, k], np.arange(T) - 1))
        else:
            sig.append((s.close, np.searchsorted(s.tage, kal, side="left") - 1))
    return Welt(name, gruppe, kal, [a[0] for a in anlagen], [a[1] for a in anlagen], on, idt, wert, sig, start)


# ---------------------------------------------------------------------------
# Die Welten der Suche (nur Indexdaten, lange Historie)
MAERKTE = [("sp500", "USA"), ("nasdaq", "USA"), ("dax", "Europa"), ("ftse", "Europa"), ("cac", "Europa"), ("smi", "Europa"),
           ("aex", "Europa"), ("nikkei", "Asien"), ("hsi", "Asien")]


def maerkte(R: dict[str, Reihe]) -> list[Korb]:
    """Neun Aktienmärkte einzeln, jeder in seiner Währung. Frei liegendes Geld bringt nichts."""
    return [Korb(einzelmarkt(R[n], g)) for n, g in MAERKTE]


def anleger_de(R: dict[str, Reihe]) -> Welt:
    """Deutscher Anleger ab 1971: alles in DM bzw. Euro."""
    fx = R["eur_je_usd"]
    return mehrmarkt("DE", "Korb in Euro", [
        ("nasdaq", "aktie", R["nasdaq"], fx, R["nasdaq"]), ("sp500", "aktie", R["sp500"], fx, R["sp500"]),
        ("dax", "aktie", R["dax"], None, R["dax"]), ("gold", "gold", R["gold"], None, None),
        ("anleihen", "anleihe", R["anleihen"], fx, None), ("geldmarkt", "geld", R["geldmarkt_de"], None, None)],
        "1971-02-05")


def anleger_us(R: dict[str, Reihe]) -> Welt:
    """US-Anleger ab 1962: alles in Dollar, mit der Zeit steigender Zinsen bis 1981."""
    fx = R["eur_je_usd"]
    inv = Reihe("usd_je_eur", fx.tage, 1 / fx.close, 1 / fx.close, np.ones(len(fx.tage)))
    ab71 = Reihe("gold", *(x[R["gold"].tage >= tag("1971-08-23")] for x in (R["gold"].tage, R["gold"].handel, R["gold"].close, R["gold"].div)))
    return mehrmarkt("US", "Korb in Dollar", [
        ("nasdaq", "aktie", R["nasdaq"], None, R["nasdaq"]), ("sp500", "aktie", R["sp500"], None, R["sp500"]),
        ("gold", "gold", ab71, inv, None), ("anleihen", "anleihe", R["anleihen"], None, None),
        ("geldmarkt", "geld", R["geldmarkt_us"], None, None)], "1962-01-02")


KOERBE = [("alle", ()), ("ohne Gold", ("gold",)), ("ohne Anleihen", ("anleihen",)), ("ohne Nasdaq", ("nasdaq",))]


def koerbe(R: dict[str, Reihe]) -> list[Korb]:
    """Beide Anleger, je vier Körbe. So gewinnt keine Regel, die nur von einer einzigen Anlage lebt."""
    return [Korb(w, f"{w.name} {n}", ohne) for w in (anleger_de(R), anleger_us(R)) for n, ohne in KOERBE]


# ---------------------------------------------------------------------------
# Handelswelt: echte Euro-ETFs an Xetra, für die Gates und das Siegel
def handelswelt(R: dict[str, Reihe], anleihen: str = "IUSM.DE", europa: str = "EXS1.DE") -> Welt:
    """Signale der Aktien vom Index (US-Schluss am Vortag), gehandelt wird der ETF an der Xetra-Eröffnung."""
    eu = R["dax"] if europa == "EXS1.DE" else None
    return mehrmarkt("ETF", "Euro-ETF", [
        ("nasdaq", "aktie", R["SXRV.DE"], None, R["nasdaq"]), ("sp500", "aktie", R["SXR8.DE"], None, R["sp500"]),
        ("dax", "aktie", R[europa], None, eu), ("gold", "gold", R["4GLD.DE"], None, None),
        ("anleihen", "anleihe", R[anleihen], None, None), ("geldmarkt", "geld", R["XEON.DE"], None, None)],
        "2010-11-02", start=1)


EINZEL_ETF = {"nasdaq": "SXRV.DE", "sp500": "SXR8.DE", "dax": "EXS1.DE"}


def handel_einzeln(R: dict[str, Reihe], markt: str, etf: str | None = None) -> Korb:
    """Nur ein Aktien-ETF in Euro, Signal vom Index."""
    etf = etf or EINZEL_ETF[markt]
    return Korb(mehrmarkt("ETF " + markt, "Euro-ETF", [(markt, "aktie", R[etf], None, R[markt])], "2010-11-02", start=1))
