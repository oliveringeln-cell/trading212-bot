"""Suche 9: Messungen der Schwankung für Kandidat A (Bericht: gemeinsam/wissen/taktik-suche-9.md, Ablauf: runde9.py).

A hält den Anteil Trend-Drittel x min(1, 20 / s). Hier stehen alle Messungen, die s ersetzen können, und wie gut sie die Schwankung der nächsten
Tage vorhersagen. Alles in % pro Jahr, je Markt auf seinem eigenen Kalender. Jeder Wert nutzt nur Kurse bis zum Abend seines Tages.

Tageswert
  S   quadrierte Tagesrendite ln(Schluss / Vortagesschluss)²
  H   ln(Hoch / Tief)² / (4 ln 2) nach Parkinson, mit echter Spanne: Hoch und Tief schließen Schluss und Vortagesschluss ein. So zählen Kurslücken
      mit, und man braucht keine Eröffnung. Fehlen Hoch und Tief an einem Tag oder sind sie offensichtlich falsch, gilt dort S.
Messung = Wurzel(Mittel der Tageswerte x 252) x 100, die Kürzel erklärt `messe`.

Daten
  Hoch und Tief stehen in denselben Dateien wie die Schlusskurse und werden genauso gesäubert (daten._sauber). Alte Indexdaten haben oft unechte
  Werte. ECHT_AB nennt je Markt das erste brauchbare Jahr, `spannen_pruefen` rechnet es nach. Davor gibt es keine H-Messung.
  ^VIX (S&P 500) liegt schon auf der Platte. Der VXN (Nasdaq-100) kommt von FRED: Yahoo hat bis 2003-09-19 noch Werte nach der alten Formel der
  Börse, im Mittel 11 % höher. FRED hat ihn einheitlich nach der neuen Formel ab 2001-02-02. Gespeichert wird er nur bis Ende 2020.
Siegel: `reihen` gibt nur Kurse bis zum letzten Tag der übergebenen Kursreihen heraus, ab 2021 also nur, während das Siegel offen ist.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd

from sim.suche import quellen
from sim.suche.bausteine import _am_handelstag, gleitmittel, registriere, schwankung_je_jahr, ueber_durchschnitt
from sim.suche.daten import SIEGEL_AB, Reihe, _sauber, datum, tag
from sim.suche.welten import MAERKTE

SYMBOL = {"sp500": "^GSPC", "nasdaq": "^NDX", "dax": "^GDAXI", "ftse": "^FTSE", "cac": "^FCHI", "smi": "^SSMI", "aex": "^AEX", "nikkei": "^N225", "hsi": "^HSI"}
OPTION = {"sp500": "^VIX", "nasdaq": "messung/VXN"}
NAMEN = [n for n, _ in MAERKTE]
GRENZE_UNECHT = 0.20             # Anteil unechter Tage, ab dem ein Kalenderjahr wegfällt
SPANNE_FEHLER, RENDITE_FEHLER = 0.20, 0.05   # größere Spanne bei kleinerer Tagesrendite gilt als Datenfehler
BODEN = 1.0                      # % im Jahr: Messungen und Ziele darunter gelten als 1 %
VORHER = 500                     # so viele abgeschlossene Fenster braucht das Niveau und das Lernen der Gewichte
LERNEN_BIS = "2012-12-31"
# Erstes Kalenderjahr mit echtem Hoch und Tief, Ergebnis von `spannen_pruefen`. Fest eingetragen, damit die Einordnung eines Jahres nie von Kursen
# abhängt, die ein Test abschneidet
ECHT_AB = {"sp500": 1982, "nasdaq": 1985, "dax": 1994, "ftse": 1984, "cac": 1990, "smi": 1990, "aex": 1992, "nikkei": 1989, "hsi": 1990}
LAENGEN = (50, 150, 200)         # Durchschnitte von Kandidat A


# ---------------------------------------------------------------------------
# Rohdaten
def holen(neu: bool = False) -> dict:
    """Den VXN über quellen.py von FRED holen, nur bis Ende 2020: Was nicht auf der Platte liegt, kann vor dem Siegel niemand ansehen."""
    name, b = OPTION["nasdaq"], quellen.bestand()
    if neu or not (quellen.ordner() / quellen.dateiname(name)).exists():
        d = quellen._fred("VXNCLS")
        b[name] = quellen._ablegen(name, d[d.index < quellen.TITEL_BIS], "fred:VXNCLS", datetime.now().strftime("%Y-%m-%d_%H%M%S"))
        (quellen.ordner() / "bestand.json").write_text(json.dumps(b, indent=1, ensure_ascii=False), encoding="utf-8")
    return b.get(name)


def _roh(symbol: str, bis: int) -> pd.DataFrame:
    """Rohkerzen bis zum Tag `bis`. Ab 2021 nur, während das Siegel gerade offen ist."""
    if bis >= tag(SIEGEL_AB):
        from sim.suche import siegel
        if not siegel.offen():
            raise siegel.SiegelFehler(f"{symbol} ab 2021 ist versiegelt, genau wie die Kurse.")
    d = quellen.lies_forschung(symbol)
    return d[d.index <= datum(bis)]


def kerzen(markt: str, bis: int) -> pd.DataFrame:
    """Gesäuberte Tageskerzen eines Marktes, gleich gebaut wie die Kursreihe in daten.py (Nasdaq: vor dem Nasdaq-100 der Composite, umgerechnet)."""
    d = _sauber(SYMBOL[markt], _roh(SYMBOL[markt], bis))
    if markt == "nasdaq":
        ix = _sauber("^IXIC", _roh("^IXIC", bis))
        naht = d.index[0]
        alt = ix[ix.index < naht].copy()
        alt[["open", "high", "low", "close"]] *= d["close"].iloc[0] / ix["close"].loc[naht]
        d = pd.concat([alt, d])
    return d


def _tage(index) -> np.ndarray:
    return index.to_numpy().astype("datetime64[D]").astype(np.int64)


def reihen(R: dict) -> dict:
    """R samt Hoch und Tief ("hl:<Markt>": handel = Tageshoch, close = Tagestief) und Optionsreihen ("v:<Markt>"). Es sind gewöhnliche Reihen: Wer R
    kürzt, kürzt sie mit. Kurse nach dem letzten Tag des Marktes in R kommen nie dazu."""
    if "hl:sp500" in R:
        return R
    out = dict(R)
    for n in NAMEN:
        d = kerzen(n, int(R[n].tage[-1]))
        t = _tage(d.index)
        if not (np.array_equal(t, R[n].tage) and np.allclose(d["close"], R[n].close, rtol=1e-12)):
            raise ValueError(f"{n}: Hoch und Tief passen nicht zur Kursreihe")
        out["hl:" + n] = Reihe("hl:" + n, t, d["high"].to_numpy(float), d["low"].to_numpy(float), np.ones(len(t)))
        if n in OPTION:
            v = _roh(OPTION[n], int(R[n].tage[-1]))["close"].dropna()
            out["v:" + n] = Reihe("v:" + n, _tage(v.index), v.to_numpy(float), v.to_numpy(float), np.ones(len(v)))
    return out


def unechte_tage(d: pd.DataFrame) -> pd.Series:
    """Hoch oder Tief fehlt, Hoch = Tief, oder beide liegen genau auf Eröffnung, Schluss oder Vortagesschluss."""
    h, t = d["high"], d["low"]
    andere = [d["open"], d["close"], d["close"].shift(1)]
    auf = lambda x: np.any([np.isclose(x, y, rtol=1e-6) for y in andere], axis=0)
    return pd.Series(~(h > 0) | ~(t > 0) | np.isclose(h, t, rtol=1e-6) | (auf(h) & auf(t)), index=d.index)


def spannen_pruefen(bis: str = "2020-12-31") -> dict:
    """Je Markt und Kalenderjahr: Anteil unechter Tage und Tageswert H geteilt durch Tageswert S. Ein Jahr fällt weg, wenn mehr als 20 % der Tage
    unecht sind oder die Spanne im Mittel mehr Schwankung anzeigt als die Schlusskurse. `ab` = erstes Jahr, nach dem keines mehr wegfällt."""
    out = {}
    for n in NAMEN:
        d = kerzen(n, tag(bis))
        jahr = d.index.year
        c = d["close"].to_numpy(float)
        a = unechte_tage(d).groupby(jahr).mean()
        s = pd.Series(np.concatenate([[np.nan], np.log(c[1:] / c[:-1]) ** 2]), index=d.index)
        h = pd.Series(tageswert_h(c, d["high"].to_numpy(float), d["low"].to_numpy(float)), index=d.index)
        q = h.groupby(jahr).mean() / s.groupby(jahr).mean()
        weg = [int(j) for j in a.index if a[j] > GRENZE_UNECHT or q[j] > 1]
        b = d[jahr >= (max(weg) + 1 if weg else jahr[0])]
        ohne = ~(b["high"] > 0) | ~(b["low"] > 0) | np.isclose(b["high"], b["low"], rtol=1e-6)
        spanne = np.log(b["high"] / b["low"])
        fehler = (spanne > SPANNE_FEHLER) & (np.log(b["close"] / b["close"].shift(1)).abs() < RENDITE_FEHLER)
        out[n] = dict(von=str(d.index[0].date()), anteil={int(j): float(x) for j, x in a.items()}, verhaeltnis={int(j): float(x) for j, x in q.items()}, weg=weg,
                      ab=int(b.index[0].year), tage=len(b), ohne_spanne=int(ohne.sum()), datenfehler=[str(x.date()) for x in b.index[fehler]])
    return out


# ---------------------------------------------------------------------------
# Tageswerte und Messungen (jeder Wert nutzt nur Werte bis zu seinem eigenen Tag)
def tageswert_h(close: np.ndarray, hoch: np.ndarray, tief: np.ndarray) -> np.ndarray:
    """Parkinson mit echter Spanne, siehe Kopf der Datei. Ohne brauchbares Hoch und Tief gilt die quadrierte Tagesrendite."""
    vor = np.concatenate([[np.nan], close[:-1]])
    with np.errstate(invalid="ignore", divide="ignore"):
        r = np.log(close / vor)
        da = (hoch > 0) & (tief > 0) & ~np.isclose(hoch, tief, rtol=1e-6)
        oben, unten = (np.where(da, x, close) for x in (hoch, tief))
        spanne = np.log(np.maximum(np.maximum(oben, close), vor) / np.minimum(np.minimum(unten, close), vor))
        da &= ~((spanne > SPANNE_FEHLER) & (np.abs(r) < RENDITE_FEHLER))
    return np.where(da, spanne ** 2 / (4 * np.log(2)), r ** 2)


def _prozent(x: np.ndarray) -> np.ndarray:
    """Mittlerer Tageswert -> Schwankung in % pro Jahr."""
    return 100 * np.sqrt(252 * x)


def gewichtet(x: np.ndarray, lam: float, mindestens: int = 100) -> np.ndarray:
    """Mittel aller Werte bisher, jeder zählt lam-mal so viel wie der danach. Leer, solange nicht `mindestens` Werte da sind. Lücken nur am Anfang."""
    out, da = np.full(len(x), np.nan), np.isfinite(x)
    if da.any():
        i = int(np.argmax(da))
        if not da[i:].all():
            raise ValueError("Lücke in den Tageswerten")
        out[i:] = pd.Series(x[i:]).ewm(alpha=1 - lam, adjust=True, min_periods=mindestens).mean().to_numpy()
    return out


MISCHUNG = {"": (1, 5, 20), "10": (1, 5, 10), "60": (5, 20, 60), "120": (10, 40, 120)}
PARTNER = {"S": "S20", "H": "H20", "G": "HG94", "M": "HM"}                              # VS, VH, VG, VM
MESSUNGEN = ["S20", "S10", "S60", "SG94", "SG97", "SM", "SF", "H20", "H10", "H5", "HG94", "HG97", "HM", "HM60", "HF", "HL", "V", "VS", "VH", "VG", "VM", "VL"]
KURS, OPTIONEN = MESSUNGEN[:16], MESSUNGEN[16:]
LEITERN = {"S": (3, 5, 10, 20, 40, 60), "H": (3, 5, 10, 20, 40, 60), **{a: (90, 94, 97) for a in ("SG", "HG", "SF", "HF")}, "SM": ("10", "", "60", "120"), "HM": ("10", "", "60", "120"),
           **{a: (25, 50, 75) for a in ("VS", "VH", "VG", "VM")}, "HL": (10, 20, 40), "VL": (10, 20, 40)}
UEBLICH = {"SF": 94, "HF": 94, "HL": 20, "VL": 20, "VS": 50, "VH": 50, "VG": 50, "VM": 50}     # Zahl, wenn im Kürzel keine steht


def zerlege(art: str) -> tuple[str, object]:
    """Kürzel -> (Art, Zahl): "H20" -> ("H", 20), "HF" -> ("HF", 94), "HM60" -> ("HM", "60")"""
    m = re.fullmatch(r"([SH])(\d+)|(SG|HG|SF|HF|HL|VL|VS|VH|VG|VM)(\d*)|([SH]M)(10|60|120|)|(V)", art)
    if not m:
        raise ValueError(f"unbekannte Messung: {art}")
    if m[1]:
        return m[1], int(m[2])
    if m[3]:
        return m[3], int(m[4]) if m[4] else UEBLICH[m[3]]
    return (m[5], m[6]) if m[5] else ("V", None)


def nachbar_messungen(art: str) -> list[str]:
    """Dieselbe Messung einen Schritt kürzer und länger auf ihrer Leiter."""
    a, zahl = zerlege(art)
    if a == "V":
        return []
    i = LEITERN[a].index(zahl)
    return [a + str(LEITERN[a][j]) for j in (i - 1, i + 1) if 0 <= j < len(LEITERN[a])]


class Markt:
    """Ein Markt auf seinem eigenen Kalender, mit den Tageswerten S und H und, wenn es ihn gibt, dem Optionsindex v."""

    def __init__(self, r: Reihe, hl: Reihe, v: Reihe | None = None, echt_ab: int = 0):
        self.name, self.tage, self.close = r.name, r.tage, r.close
        self.r = np.concatenate([[np.nan], np.log(r.close[1:] / r.close[:-1])])
        self.s = self.r ** 2
        self.h = np.where(r.tage >= tag(f"{echt_ab or 1900}-01-01"), tageswert_h(r.close, hl.handel, hl.close), np.nan)
        self.v = None
        if v is not None:
            i = np.searchsorted(v.tage, r.tage, side="right") - 1                       # an einem Tag ohne Wert gilt der letzte davor
            self.v = np.where(i >= 0, v.close[np.maximum(i, 0)], np.nan) if len(v.tage) else np.full(len(r.tage), np.nan)

    def ziel(self, n: int) -> np.ndarray:
        """Schwankung der NÄCHSTEN n Tage, gerechnet wie bei A. Weiß etwas über die Zukunft, nur zum Bewerten."""
        out = np.full(len(self.close), np.nan)
        if len(out) > n:
            out[:-n] = schwankung_je_jahr(self.close, n)[n:]
        return np.maximum(out, BODEN)

    def trend(self) -> np.ndarray:
        """Trend-Drittel von A am Abend jedes Tages."""
        return sum(ueber_durchschnitt(self.close, n) for n in LAENGEN) / len(LAENGEN)


class Messer:
    """Alle Märkte aus R und jede Messung darauf, einmal gerechnet. Die gelernten Gewichte brauchen alle Märkte auf einmal."""

    def __init__(self, R: dict, echt_ab: dict | None = None):
        R, ab = reihen(R), ECHT_AB if echt_ab is None else echt_ab
        self.R = R
        self.markt = {n: Markt(R[n], R["hl:" + n], R.get("v:" + n), ab[n]) for n in NAMEN}
        self._merk: dict = {}

    def sigma(self, markt: str, art: str) -> np.ndarray:
        """Messung `art` am Abend jedes Tages, in % pro Jahr, leer solange sie nicht genug Vorgeschichte hat."""
        if (markt, art) not in self._merk:
            self._merk[markt, art] = np.maximum(self._messe(self.markt[markt], art), BODEN)
        return self._merk[markt, art]

    def _messe(self, m: Markt, art: str) -> np.ndarray:
        a, zahl = zerlege(art)
        if a == "S":
            return schwankung_je_jahr(m.close, zahl)
        if a == "V":
            return np.full(len(m.tage), np.nan) if m.v is None else m.v
        if a in ("HL", "VL"):
            return self._gelernt(m, a == "VL", zahl)
        if a[0] == "V":
            q = zahl / 100
            return np.exp(q * np.log(self.sigma(m.name, "V")) + (1 - q) * np.log(self.sigma(m.name, PARTNER[a[1]])))
        x = m.s if a[0] == "S" else m.h
        if a[1:] == "M":
            return _prozent(sum(_mittel(x, n) for n in MISCHUNG[zahl]) / 3)
        if a[1:] == "F":
            x = x * np.where(m.r < 0, 4 / 3, 2 / 3)
        return _prozent(_mittel(x, zahl) if a == "H" else gewichtet(x, zahl / 100))

    # gelernte Gewichte
    def _tafel(self, m: Markt, mit_v: bool) -> np.ndarray:
        """Spalten der Ausgleichsrechnung, alles Logarithmen: 1, Hoch-Tief aus 1, 5, 20, 60 Tagen, ihr langer Durchschnitt, dazu die Optionen."""
        x = [np.log(self.sigma(m.name, f"H{n}")) for n in (1, 5, 20, 60)]
        da = np.isfinite(x[2])
        zahl = np.cumsum(da)
        x.append(np.where(zahl >= 250, np.cumsum(np.where(da, x[2], 0.0)) / np.maximum(zahl, 1), np.nan))
        return np.column_stack([np.ones(len(m.tage)), *x] + ([np.log(self.sigma(m.name, "V"))] if mit_v else []))

    def lerngewichte(self, mit_v: bool, n: int) -> dict[int, np.ndarray]:
        """Jahr -> Gewichte, gelernt aus allen Fenstern, die am 1. Januar dieses Jahres schon abgeschlossen waren. Ab 2013 bleibt es bei denen von 2013."""
        def f():
            xx, xy, zahl = {}, {}, {}
            for m in self.markt.values():
                if (mit_v and m.v is None) or len(m.tage) <= n:
                    continue
                X, y = self._tafel(m, mit_v)[:-n], np.log(m.ziel(n)[:-n])
                fertig = pd.DatetimeIndex(m.tage[n:].astype("datetime64[D]")).year.to_numpy()
                gut = np.isfinite(X).all(1) & np.isfinite(y)
                for j in np.unique(fertig[gut]):
                    i = gut & (fertig == j)
                    xx[j], xy[j], zahl[j] = xx.get(j, 0) + X[i].T @ X[i], xy.get(j, 0) + X[i].T @ y[i], zahl.get(j, 0) + int(i.sum())
            out, A, b, z = {}, 0, 0, 0
            for j in sorted(xx):
                A, b, z = A + xx[j], b + xy[j], z + zahl[j]
                if z >= VORHER and j + 1 <= 2013:
                    out[j + 1] = np.linalg.solve(A, b)
            return out
        if ("b", mit_v, n) not in self._merk:
            self._merk["b", mit_v, n] = f()
        return self._merk["b", mit_v, n]

    def _gelernt(self, m: Markt, mit_v: bool, n: int) -> np.ndarray:
        b, out = self.lerngewichte(mit_v, n), np.full(len(m.tage), np.nan)
        if not b or (mit_v and m.v is None):
            return out
        X, jahr = self._tafel(m, mit_v), np.minimum(pd.DatetimeIndex(m.tage.astype("datetime64[D]")).year.to_numpy(), 2013)
        for j in np.unique(jahr):
            if j >= min(b):
                # Zeile für Zeile statt mit `@`: Das rundet je nach Prozessor und Zahl der Zeilen anders, dann änderten spätere Tage den letzten Bit der früheren
                out[jahr == j] = np.exp((X[jahr == j] * b[max(k for k in b if k <= j)]).sum(axis=1))
        return out


def _mittel(x: np.ndarray, n: int) -> np.ndarray:
    return x if n == 1 else gleitmittel(x, n)


# ---------------------------------------------------------------------------
# Wie gut ist eine Vorhersage?
def _bisher(x: np.ndarray, gut: np.ndarray, n: int) -> np.ndarray:
    """Mittel von x über alle guten Fenster, die am Abend des Tages schon abgeschlossen waren (n Tage her), leer unter VORHER Fenstern."""
    summe, zahl, out = np.cumsum(np.where(gut[:, None], x, 0.0), axis=0), np.cumsum(gut), np.full(x.shape, np.nan)
    if len(x) > n:
        out[n:] = np.where(zahl[:-n, None] >= VORHER, np.divide(summe[:-n], np.maximum(zahl[:-n, None], 1)), np.nan)
    return out


def fehler(m: Markt, sigma: np.ndarray, n: int) -> np.ndarray:
    """ln(eingetroffen) - ln(Vorhersage) je Tag und Messung (T, M), leer, wo etwas fehlt. sigma (T, M): Messungen, nur gemeinsame Tage zählen.
    Vorhersage = Messung x Faktor. Faktor = geometrisches Mittel aus eingetroffen / gemessen über alle vorher abgeschlossenen Fenster."""
    x = np.log(m.ziel(n))[:, None] - np.log(sigma)
    gut = np.isfinite(x).all(axis=1)
    return np.where(gut[:, None], x - _bisher(x, gut, n), np.nan)


def quadrat(m: Markt, sigma: np.ndarray, n: int) -> np.ndarray:
    """Das angemeldete Maß: quadrierter Fehler im Logarithmus."""
    return fehler(m, sigma, n) ** 2


def qlike(m: Markt, sigma: np.ndarray, n: int) -> np.ndarray:
    """Anderes Maß, nur zum Vergleich: v - ln(v) - 1 mit v = (eingetroffen / Vorhersage)², zu niedrige Vorhersagen wiegen schwerer. Der Faktor stellt
    v hier im Mittel aller vorher abgeschlossenen Fenster auf 1."""
    v = np.divide(m.ziel(n)[:, None], sigma) ** 2
    gut = np.isfinite(v).all(axis=1)
    v = np.divide(v, _bisher(v, gut, n))
    return np.where(gut[:, None], v - np.log(v) - 1, np.nan)


ZEITRAEUME = (10, 20)            # nächste Handelstage


def fehlerquadrate(messer: Messer, maerkte: list[str], arten: list[str], von, bis, mass=quadrat) -> dict:
    """(Markt, Zeitraum) -> (Tage, quadrierte Fehler (Tage, Messungen)). Jedes Fenster liegt ganz zwischen von und bis."""
    out = {}
    for name in maerkte:
        m = messer.markt[name]
        sigma = np.column_stack([messer.sigma(name, a) for a in arten])
        for n in ZEITRAEUME:
            e, ende = mass(m, sigma, n), np.full(len(m.tage), 10 ** 9)
            ende[:-n] = m.tage[n:]
            i = np.isfinite(e).all(axis=1) & (m.tage >= tag(von)) & (ende <= tag(bis))
            out[name, n] = m.tage[i], e[i]
    return out


def weg(q: dict, basis: int = 0, wurzel: bool = True) -> dict:
    """(Markt, Zeitraum) -> Weg zur Zukunft je Messung: 1 - typischer Fehler / typischer Fehler der Messung in Spalte `basis`."""
    je = {k: np.divide(e.mean(axis=0), e[:, basis].mean()) for k, (_, e) in q.items()}
    return {k: 1 - (np.sqrt(x) if wurzel else x) for k, x in je.items()}


def waehle(wege: np.ndarray) -> int | None:
    """Kleinste Nummer, die mindestens 90 % vom größten Weg schafft. Keiner über null: keine."""
    bester = float(np.max(wege))
    return int(np.argmax(wege >= 0.9 * bester)) if bester > 0 else None


def sicherheit(q: dict, neu: int, basis: int = 0, stueck: int = 60, laeufe: int = 10000, saat=9) -> dict:
    """Wie sicher ist der Vorsprung? Alle Märkte gemeinsam werden in Stücken von `stueck` Wochentagen neu gezogen (im Kreis, mit Zurücklegen).
    Gemessen wird jedes Mal der mittlere Weg über alle Märkte und Zeiträume."""
    a = min(int(t[0]) for t, _ in q.values())
    z = max(int(t[-1]) for t, _ in q.values())
    wochentag = lambda t: np.busday_count(np.datetime64(a, "D"), np.asarray(t).astype("datetime64[D]"))
    T = int(wochentag(z)) + 1
    S = np.zeros((2 * T + 1, len(q), 2))
    for j, (t, e) in enumerate(q.values()):
        x = np.zeros((T, 2))
        np.add.at(x, wochentag(t), e[:, [neu, basis]])
        S[1:, j] = np.cumsum(np.concatenate([x, x]), axis=0)
    rng, zahl = np.random.default_rng(saat), -(-T // stueck)
    ab = rng.integers(0, T, (laeufe, zahl))
    summe = np.zeros((laeufe, len(q), 2))
    for i in range(zahl):
        summe += S[ab[:, i] + stueck] - S[ab[:, i]]
    je = 1 - np.sqrt(summe[:, :, 0] / summe[:, :, 1])
    w = je.mean(axis=1)
    return dict(stueck=stueck, laeufe=laeufe, ueber_null=float((w > 0).mean()), von=float(np.quantile(w, 0.05)), mitte=float(np.median(w)), bis=float(np.quantile(w, 0.95)),
                je_zelle={f"{k[0]} {k[1]}": float((je[:, j] > 0).mean()) for j, k in enumerate(q)})


# ---------------------------------------------------------------------------
# In Kandidat A einsetzen
def gleicher_einsatz(m: Markt, neu: np.ndarray, alt: np.ndarray, ziel: float = 20.0, bis: str = LERNEN_BIS) -> float:
    """Faktor k, mit dem A bei min(1, ziel / (k x neu)) bis Ende 2012 im Mittel genauso viel investiert wie bei min(1, ziel / alt)."""
    i = np.isfinite(neu) & np.isfinite(alt) & (m.tage <= tag(bis)) & (np.arange(len(m.tage)) >= max(LAENGEN) - 1)
    a = m.trend()[i]
    soll = float((a * np.minimum(1, ziel / alt[i])).mean())
    lo, hi = np.log(0.1), np.log(10.0)
    for _ in range(60):
        k = (lo + hi) / 2
        lo, hi = (k, hi) if float((a * np.minimum(1, ziel / (np.exp(k) * neu[i]))).mean()) > soll else (lo, k)
    return float(np.exp((lo + hi) / 2))


def anheften(korb, messer: Messer):
    """Der Baustein `messung` findet seine Werte über die Welt."""
    korb.welt.messer = messer
    return korb


def bekannt(korb, k: int, x: np.ndarray) -> np.ndarray:
    """Wert vom Abend des Signaltags -> Wert, der an jedem Handelstag schon bekannt ist (streng davor)."""
    return _am_handelstag(korb.welt, k, x, np.nan)


def bremse(s: np.ndarray, ziel: float) -> np.ndarray:
    """min(1, ziel / s), ohne Messwert 0, wie bei A."""
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(np.isfinite(s), np.minimum(1.0, ziel / np.maximum(s, 1e-9)), 0.0)


def _baustein(W, p, korb):
    """Wie der Baustein `schwankung`, nur mit der Messung p["art"] mal p["faktor"]."""
    w = korb.welt
    for k in np.flatnonzero(korb.risiko):
        if (W[:, k] > 0).any():
            W[:, k] *= bremse(w.merke(("messung", k, p["art"]), lambda: bekannt(korb, k, w.messer.sigma(w.rollen[k], p["art"]))) * p["faktor"], p["ziel"])
    return W


registriere("messung", 2, _baustein, lambda p: 3)
