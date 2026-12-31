"""Suche 10: Kalender auf A. Macht Kandidat A an festen Tagen im Jahr mehr oder weniger, wird er dann besser?

  python -m sim.suche.runde10 eichen      Schritt 1: Passt die Probe? Muster an zufälligen Stellen und erfundene Kalender mit Vorwissen
  python -m sim.suche.runde10 lernen      Schritt 2: die 27 echten Varianten bis 2012 auf zehn Märkten, Kandidat wählen
  python -m sim.suche.runde10 pruefen     Schritt 3: 2013–2020 mit dem ETF und die lange Zeit bis 2020
  python -m sim.suche.runde10 text        Tabellen für den Bericht (runde10_text.py)

Varianten, Auswahlmaß, Proben und „besser als A“ stehen in gemeinsam/wissen/taktik-suche-10.md und waren angemeldet, bevor hier gerechnet
wurde. Jeder Schritt läuft erst, wenn der davor gespeichert ist. Alles endet am 2020-12-31.

Ein Muster gilt für eine SITZUNG (einen Handelstag). Gehandelt wird zur Eröffnung dieser Sitzung. Wo es nur Schlusskurse gibt, wird zum
Schluss gehandelt, dann gilt das Muster für die nächste Sitzung. Welcher Tag eine Sitzung ist, sagen nur die Regeln unten, nie die Kurse.
"""
from __future__ import annotations

import csv
import re
import sys
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from sim.suche import branchen, daten, faktor, protokoll, pruefung, rechner, vergleich, zukunft
from sim.suche.bausteine import BAUSTEINE, gewichte, registriere, schwankung, schwelle, trend
from sim.suche.vergleich import A
from sim.suche.welten import Korb, anleger_de, einzelmarkt, handel_einzeln, maerkte

FAMILIE = "kalender_auf_a"
IM_PROTOKOLL = "Kalender auf A"
PROTOKOLL = Path(__file__).resolve().parents[2] / "gemeinsam" / "wissen" / "suchprotokoll.csv"
FED = Path(__file__).with_name("fed_termine.csv")
SAAT, ZIEHUNGEN, ERFUNDENE, ERLAUBT = 10, 2000, 200, 0.05
LERNEN_BIS, ENDE = "2012-12-31", "2020-12-31"

# ---------------------------------------------------------------------------
# 1 Börsenkalender aus festen Regeln
# 12-25 fester Tag · 12-25+ fällt er auf Sonntag, ist Montag zu · 12-25± dazu ab 1954: fällt er auf Samstag, ist Freitag zu
# 12-25> der nächste freie Werktag · O-2 Tage vor oder nach Ostersonntag · 5Mo-1 letzter Montag im Mai · 11Mo1+1 Tag nach dem ersten Montag
# Sonderschließungen (Staatstrauer, Stürme, 2001-09-11, mittwochs 1968) kennt der Kalender nicht, in Hongkong auch nicht die Mondfeste.
IMMER = 9999
REGELN = {
    "New York": [(0, IMMER, "1-1+ O-2 7-4± 9Mo1 12-25±"), (0, 1953, "2-12+ 10-12+"), (0, 1970, "2-22± 5-30±"), (1971, IMMER, "2Mo3 5Mo-1"), (0, 1968, "11Mo1+1"),
                 (1972, 1972, "11Mo1+1"), (1976, 1976, "11Mo1+1"), (1980, 1980, "11Mo1+1"), (1934, 1953, "11-11+"), (0, 1938, "11Do-1"), (1939, 1939, "11-23"),
                 (1940, 1940, "11-21"), (1941, 1941, "11-20"), (1942, IMMER, "11Do4"), (1998, IMMER, "1Mo3"), (2022, IMMER, "6-19±")],
    "Frankfurt": [(0, IMMER, "1-1 O-2 O+1 5-1 12-24 12-25 12-26 12-31"), (0, 1999, "O+39 O+50 O+60"), (1990, 2000, "10-3"), (2011, 2021, "10-3"), (2015, 2021, "O+50")],
    "London": [(0, IMMER, "1-1> O-2 O+1 5Mo1 5Mo-1 8Mo-1 12-25> 12-26>")],
    "Paris": [(0, IMMER, "1-1 O-2 O+1 5-1 12-25"), (2000, IMMER, "12-26"), (0, 1998, "5-8 O+39 11-11"), (0, 1999, "8-15 11-1"), (0, 2000, "7-14"), (0, 2001, "O+50")],
    "Zürich": [(0, IMMER, "1-1 1-2 O-2 O+1 5-1 O+39 O+50 12-25 12-26"), (0, 2000, "8-1"), (2006, IMMER, "8-1"), (1998, IMMER, "12-24 12-31")],
    "Amsterdam": [(0, IMMER, "1-1 O-2 O+1 12-25 12-26"), (2002, IMMER, "5-1"), (0, 2000, "O+39"), (0, 2001, "4-30 O+50"), (0, 1999, "12-31")],
    "Tokio": [(0, IMMER, "1-1 1-2 1-3 12-31"), (0, 1972, "3-21 4-29 5-3 5-5 9-15 9-23 10-10 11-3 11-23"), (1973, IMMER, "3-21+ 4-29+ 5-3+ 5-5+ 9-23+ 11-3+ 11-23+"),
              (0, 1999, "1-15+"), (1973, 1999, "10-10+"), (2000, IMMER, "1Mo2 10Mo2"), (1967, IMMER, "2-11+"), (1988, IMMER, "5-4"), (1973, 2002, "9-15+"),
              (1996, 2002, "7-20+"), (2003, IMMER, "7Mo3 9Mo3"), (2016, IMMER, "8-11+"), (1989, 2018, "12-23+"), (2020, IMMER, "2-23+")],
    "Hongkong": [(0, IMMER, "1-1+ O-2 O+1 4-5+ 12-25> 12-26>"), (0, 1996, "8Mo-1"), (1997, IMMER, "7-1+ 10-1+"), (1999, IMMER, "5-1+")],
}
BOERSE = {"US-Gesamtmarkt": "New York", "sp500": "New York", "nasdaq": "New York", "dax": "Frankfurt", "ftse": "London", "cac": "Paris", "smi": "Zürich",
          "aex": "Amsterdam", "nikkei": "Tokio", "hsi": "Hongkong", "ETF nasdaq": "Frankfurt", "DE": "New York"}      # DE = Nasdaq in Euro: Sitzungen des Index
ERSTES, JAHRE = 1925, 104                                        # 26 Vierjahresblöcke, das zweite Jahr im Block ist das zweite Amtsjahr
_NULL = date(1970, 1, 1).toordinal()


def _tag(j: int, m: int, t: int) -> int:
    return date(j, m, t).toordinal() - _NULL


def _wt(t: int) -> int:
    return (t + 3) % 7                                           # 0 = Montag


def ostern(j: int) -> int:
    """Ostersonntag (Rechenregel von Meeus)."""
    a, b, c = j % 19, j // 100, j % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    n = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = h + n - 7 * ((a + 11 * h + 22 * n) // 451) + 114
    return _tag(j, m // 31, m % 31 + 1)


def schliesstage(boerse: str, j: int) -> set[int]:
    """Werktage, an denen die Börse nach ihren Regeln zu hat."""
    zu = set()
    for von, bis, liste in REGELN[boerse]:
        for x in liste.split() if von <= j <= bis else ():
            if x[0] == "O":
                t = ostern(j) + int(x[1:])
            elif y := re.fullmatch(r"(\d+)(Mo|Do)(-?\d)(\+1)?", x):
                m, wt, n = int(y[1]), {"Mo": 0, "Do": 3}[y[2]], int(y[3])
                erster = _tag(j, m, 1)
                t = erster + (wt - _wt(erster)) % 7 + 7 * (n - 1)
                if n < 0:
                    letzter = _tag(j + m // 12, m % 12 + 1, 1) - 1
                    t = letzter - (_wt(letzter) - wt) % 7
                t += 1 if y[4] else 0
            else:
                y = re.fullmatch(r"(\d+)-(\d+)([+±>]?)", x)
                t = _tag(j, int(y[1]), int(y[2]))
                if y[3] in ("+", "±") and _wt(t) == 6:
                    t += 1
                elif y[3] == "±" and _wt(t) == 5 and j >= 1954:
                    t -= 1
                while y[3] == ">" and (_wt(t) > 4 or t in zu):
                    t += 1
            if _wt(t) < 5:
                zu.add(t)
    return zu


@lru_cache(maxsize=None)
def boersentage(boerse: str) -> SimpleNamespace:
    """Alle Sitzungen 1925 bis 2028 mit ihrem Platz im Monat und im Jahr. vor = letzte Sitzung vor einem Schließtag."""
    werktage = np.arange(_tag(ERSTES, 1, 1), _tag(ERSTES + JAHRE, 1, 1))
    werktage = werktage[np.add(werktage, 3) % 7 < 5]                         # np.add statt +: siehe fallen.md, numpy 1.26 auf Python 3.14
    zu = np.array(sorted(set().union(*(schliesstage(boerse, j) for j in range(ERSTES, ERSTES + JAHRE)))))
    t = np.setdiff1d(werktage, zu)
    kal = daten.kalender(t)
    jahr = kal.year.to_numpy() - ERSTES
    monat = 12 * jahr + kal.month.to_numpy() - 1
    n_monat, n_jahr = np.bincount(monat, minlength=12 * JAHRE), np.bincount(jahr, minlength=JAHRE)
    vor = np.append(np.searchsorted(zu, t[1:]) > np.searchsorted(zu, t[:-1]), False)
    return SimpleNamespace(tage=t, jahr=jahr, monat=monat, n_monat=n_monat, n_jahr=n_jahr, ab_monat=np.cumsum(n_monat) - n_monat, ab_jahr=np.cumsum(n_jahr) - n_jahr, vor=vor)


def fed_tage() -> np.ndarray:
    """Planmäßige Entscheidungstage der US-Notenbank ab 1994."""
    return np.array([daten.tag(z.split(";")[0]) for z in FED.read_text(encoding="utf-8").splitlines() if z[:1].isdigit()])


# ---------------------------------------------------------------------------
# 2 Wo im Jahr, im Monat und im Vierjahresblock liegt eine Sitzung? Gehört sie zum Muster?
class Lage:
    def __init__(self, tage: np.ndarray, boerse: str, schluss: np.ndarray | None = None):
        """schluss: an diesen Tagen wird zum Schluss gehandelt, dann zählt die nächste Sitzung."""
        b, us = boersentage(boerse), boersentage("New York")
        c = np.asarray(tage).copy()
        if schluss is not None:
            c = np.where(schluss, b.tage[np.searchsorted(b.tage, c, side="right")], c)
        kal = daten.kalender(c)
        self.jahr = kal.year.to_numpy() - ERSTES
        self.monat = 12 * self.jahr + kal.month.to_numpy() - 1
        self.tag = kal.dayofyear.to_numpy() - 1
        self.jahrestage = np.where(kal.is_leap_year, 366, 365)
        self.blocktag = c - np.array([_tag(ERSTES + 4 * k, 1, 1) for k in range(JAHRE // 4)])[self.jahr // 4]
        self.n = b.n_monat[self.monat]
        self.rang = np.clip(np.searchsorted(b.tage, c, side="right") - 1 - b.ab_monat[self.monat], 0, self.n - 1)
        i = np.searchsorted(us.tage, c)                                        # erste US-Sitzung an oder nach diesem Tag
        self.us_jahr, self.us_rang = us.jahr[i], i - us.ab_jahr[us.jahr[i]]


def _ring(x, laenge, u):
    """Ein Muster im Kreis verschieben: u aus [0, 1) je Ring, 0 = die echte Stelle."""
    return (x - np.floor(np.multiply(u, laenge)).astype(np.int64)) % laenge


@lru_cache(maxsize=None)
def _termine(art: str, vor: int) -> np.ndarray:
    """(Jahr, Rang) -> gehört die US-Sitzung zum echten Muster? H: die letzten `vor` vor einem Schließtag, F: Entscheidungstag und `vor` davor."""
    us = boersentage("New York")
    k = np.flatnonzero(us.vor) if art == "H" else np.searchsorted(us.tage, fed_tage())
    an = np.zeros(len(us.tage), bool)
    for d in range(vor) if art == "H" else range(vor + 1):
        an[k - d] = True
    tafel = np.zeros((JAHRE, 270), bool)
    tafel[us.jahr, np.arange(len(us.tage)) - us.ab_jahr[us.jahr]] = an
    return tafel


@lru_cache(maxsize=None)
def _zahl(art: str) -> np.ndarray:
    """Zahl der Termine je Jahr."""
    us = boersentage("New York")
    return np.bincount(us.jahr[us.vor] if art == "H" else us.jahr[np.searchsorted(us.tage, fed_tage())], minlength=JAHRE)


def _termine_zufaellig(art: str, vor: int, u: np.ndarray) -> np.ndarray:
    """(Jahr, Rang, Ziehung): Das Jahr wird in so viele gleiche Stücke geteilt, wie es Termine gab. In jedem Stück liegt einer an zufälliger Stelle."""
    us, zahl, breit = boersentage("New York"), _zahl(art), vor if art == "H" else vor + 1
    tafel = np.zeros((JAHRE, 270, u.shape[-1]), bool)
    alle = np.arange(u.shape[-1])
    for j in np.flatnonzero(zahl):
        grenze = np.arange(zahl[j] + 1) * int(us.n_jahr[j]) // zahl[j]
        for i in range(zahl[j]):
            k = grenze[i] + np.floor(u[j, i] * (grenze[i + 1] - grenze[i] - breit + 1)).astype(np.int64)
            for d in range(breit):
                tafel[j, k + d, alle] = True
    return tafel


def _von_bis(ab: int, bis: int) -> tuple[np.ndarray, np.ndarray]:
    """Erster Tag des Monats ab und letzter des Monats bis, gezählt ab 0 im Jahr. Je zwei Werte: normales Jahr, Schaltjahr."""
    erster = [[(date(j + m // 12, m % 12 + 1, 1) - date(j, 1, 1)).days for j in (2001, 2004)] for m in (ab - 1, bis)]
    return np.array(erster[0]), np.array(erster[1]) - 1


def im_muster(p: dict, s: Lage, z: dict | None = None) -> np.ndarray:
    """(T,) am echten Platz oder (T, Ziehungen) an zufälligen Stellen: Gehört die Sitzung zum Muster? Bei SM: Wird an diesem Tag gebremst?"""
    art = p["art"]
    if art in ("H", "F"):
        tafel = _termine(art, p["vor"]) if z is None else _termine_zufaellig(art, p["vor"], z["feiertag" if art == "H" else "fed"])
        return tafel[s.us_jahr, s.us_rang]
    e = (lambda x: x) if z is None else (lambda x: x[:, None])                 # Spalte, damit jede Ziehung ihre eigene Verschiebung bekommt
    u = (lambda name, ring: 0.0) if z is None else (lambda name, ring: z[name][ring])
    if art != "M":
        ab, bis = _von_bis(p["ab"], p["bis"])
        if art == "W":                                                        # das zweite Jahr im Block ist nie ein Schaltjahr
            x = _ring(e(s.blocktag), 1461, u("wahl", s.jahr // 4))
            an = np.logical_and(x >= 365 + ab[0], x <= 365 + bis[0])
        else:
            lang = (s.jahrestage == 366).astype(int)
            x = _ring(e(s.tag), e(s.jahrestage), u("sommer", s.jahr))
            an = np.logical_and(x >= e(ab[lang]), x <= e(bis[lang]))
        if art != "SM":
            return an
    x = _ring(e(s.rang), e(s.n), u("monat", s.monat))
    fenster = np.logical_or(x < p["erste"], x >= e(s.n) - p["letzte"])
    return fenster if art == "M" else np.logical_and(an, np.logical_not(fenster))


def zufallszahlen(ziehungen) -> dict:
    """Dieselben Zahlen für alle Märkte und für alle Varianten einer Gruppe. Jede Ziehung hat ihren eigenen Startwert."""
    z = {n: [] for n in ("sommer", "monat", "feiertag", "fed", "wahl")}
    for i in ziehungen:
        rng = np.random.default_rng([SAAT, int(i)])
        for n, form in (("sommer", JAHRE), ("monat", 12 * JAHRE), ("feiertag", (JAHRE, 12)), ("fed", (JAHRE, 8)), ("wahl", JAHRE // 4)):
            z[n].append(rng.random(form))
    return {n: np.stack(x, -1) for n, x in z.items()}


# ---------------------------------------------------------------------------
# 3 Baustein und Varianten
GRUND = {**A["trend"], **A["schwankung"]}


def _v(**p) -> dict:
    return {"kalender_a": {**GRUND, **p}, "schwelle": dict(A["schwelle"])}


VARIANTEN = [_v(art="S", mal=m, ab=a, bis=b) for a in (5, 6) for b in (9, 10) for m in (0, 0.5, 0.75)] \
    + [_v(art="M", mal=m, letzte=n, erste=3) for n in (1, 4) for m in (0.5, 0.75, "voll")] \
    + [_v(art=a, vor=1, trend=t) for a in ("H", "F") for t in (True, False)] \
    + [_v(art="W", mal=m, ab=4, bis=9) for m in (0, 0.5)] + [_v(art="SM", mal=m, ab=5, bis=10, letzte=1, erste=3) for m in (0, 0.5, 0.75)]
GRUPPEN = {"S": "Sommerbremse", "M": "Monatswechsel", "H": "US-Feiertag", "F": "Fed-Tag", "W": "Wahlzyklus", "SM": "Sommer und Monatswechsel"}
MONAT = ("", "Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember")


def name(taktik: dict) -> str:
    """Lesbarer Name einer Variante."""
    p = taktik["kalender_a"]
    mal = f"A mal {str(p.get('mal')).replace('.', ',')}"
    if p["art"] in ("S", "SM", "W"):
        return {"S": f"{mal} von {MONAT[p['ab']]} bis {MONAT[p['bis']]}", "W": f"{mal} im zweiten Amtsjahr, {MONAT[p['ab']]} bis {MONAT[p['bis']]}",
                "SM": f"{mal} von {MONAT[p['ab']]} bis {MONAT[p['bis']]}, nicht am Monatswechsel"}[p["art"]]
    if p["art"] == "M":
        return f"letzte {p['letzte']} plus erste {p['erste']}: " + ("im Fenster auffüllen" if p["mal"] == "voll" else f"außerhalb {mal}")
    return {"H": "vor US-Feiertag", "F": "Fed-Tag und Tag davor"}[p["art"]] + " auffüllen, " + ("nur mit Trend" if p["trend"] else "immer")


def _nah(p: dict, q: dict) -> bool:
    """Direkte Nachbarn unter den 27: gleiche Gruppe, genau eine Angabe einen Schritt weiter. Auffüllen („voll“) ist kein Schritt von „mal 0,75“."""
    anders = [k for k in p if p[k] != q.get(k)]
    return p["art"] == q["art"] and len(anders) == 1 and (anders != ["mal"] or {p["mal"], q["mal"]} in ({0, 0.5}, {0.5, 0.75}))


P = [t["kalender_a"] for t in VARIANTEN]
GLATT = np.array([[float(i == j or _nah(p, q)) for j, q in enumerate(P)] for i, p in enumerate(P)])
GLATT /= GLATT.sum(1, keepdims=True)                             # glatter Wert = Mittel aus der Variante und ihren direkten Nachbarn


def soll(p: dict, an: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Zielgewicht aus Trend-Drittel a und Bremse b = min(1, Ziel / s). Kandidat A wäre a * b."""
    if p["art"] == "halten":
        return np.ones(np.broadcast_shapes(an.shape, a.shape))
    if p["art"] in ("S", "SM", "W"):
        return np.where(an, p["mal"], 1.0) * a * b
    if p["art"] == "M" and p["mal"] != "voll":
        return np.where(an, 1.0, p["mal"]) * a * b
    return np.where(np.logical_and(an, np.logical_or(a > 0, not p.get("trend", True))), 1.0, a) * b


def grund(p: dict, korb: Korb) -> tuple[np.ndarray, np.ndarray]:
    """Trend-Drittel und Bremse je Handelstag, beide aus Schlusskursen davor. Genau die Bausteine von Kandidat A."""
    w, k = korb.welt, korb.kern
    a = sum(trend(w, k, n) for n in p["laengen"]) / len(p["laengen"])
    s = schwankung(w, k, p["fenster"])
    with np.errstate(invalid="ignore", divide="ignore"):
        return a, np.where(np.isfinite(s), np.minimum(1.0, p["ziel"] / np.maximum(s, 1e-9)), 0.0)


def lage(korb: Korb) -> Lage:
    """Gehandelt wird zum Schluss, wenn das in mehr als der Hälfte der Tage dieses Jahres so ist (daten.py entscheidet es je Jahr). Beim ETF
    gilt immer die Eröffnung: Dort fehlt sie nur an einzelnen Tagen, und um 17:30 Uhr liegt der größte Teil der US-Sitzung noch vor ihm."""
    w = korb.welt

    def f():
        schluss = None
        if w.gruppe != "Euro-ETF":
            j = daten.kalender(w.tage).year.to_numpy()
            schluss = (np.bincount(j, w.idt[:, korb.kern] == 1) > 0.5 * np.bincount(j))[j]
        return Lage(w.tage, BOERSE[w.name], schluss)
    return w.merke("lage10", f)


def _kern_kalender(p, korb):
    a, b = grund(p, korb)
    W = np.zeros((korb.welt.T, korb.welt.K))
    W[:, korb.kern] = soll(p, im_muster(p, lage(korb)), a, b)
    return W


if "kalender_a" not in BAUSTEINE:
    registriere("kalender_a", 1, _kern_kalender, lambda p: 2 + len(p) - len(GRUND) - 1)


def nachbarn(taktik: dict) -> list[dict]:
    """Für das Gate: die acht Nachbarn von A, dazu jede Kalenderangabe einen Schritt weiter."""
    p, h = taktik["kalender_a"], taktik["schwelle"]["punkte"]
    out = [{**p, k: x} for k, y in (("laengen", ((50, 100, 150), (100, 150, 200))), ("fenster", (10, 40)), ("ziel", (15, 25))) for x in y]
    out = [{"kalender_a": q, "schwelle": {"punkte": h}} for q in out] + [{"kalender_a": p, "schwelle": {"punkte": x}} for x in (5, 20)]
    schritte = {k: [p[k] - 1, p[k] + 1] for k in ("ab", "bis", "letzte", "erste", "vor") if k in p}
    if "mal" in p and p["mal"] != "voll":
        stufen = (0, 0.5, 0.75, 1)                              # 1 wäre A selbst, das zählt nicht als Nachbar
        i = stufen.index(p["mal"])
        schritte["mal"] = [x for x in stufen[max(i - 1, 0):i + 2] if x not in (p["mal"], 1)]
    if "trend" in p:
        schritte["trend"] = [not p["trend"]]
    return out + [{"kalender_a": {**p, k: x}, "schwelle": {"punkte": h}} for k, y in schritte.items() for x in y if not (k in ("letzte", "vor") and x < (p["art"] == "H"))]


FAMILIE_GATES = SimpleNamespace(kosten=rechner.KOSTEN, halten_alle=False, mischung=False, min_trades=30, nachbarn=nachbarn)


# ---------------------------------------------------------------------------
# 4 Orte und schneller Rechner
@dataclass
class Ort:
    """Ein Markt in einem Zeitraum. Das Konto beginnt am ersten Tag leer, die Signale kennen die Kurse davor."""
    name: str
    korb: Korb
    s: slice

    @property
    def tage(self):
        return self.korb.welt.tage[self.s]

    @property
    def jahre(self):
        return (self.tage[-1] - self.tage[0]) / 365.25


def _ort(k: Korb, von=None, bis=ENDE, name: str | None = None) -> Ort:
    return Ort(name or k.name, k, rechner.zeitraum(k.welt.tage, von or daten.datum(k.welt.tage[k.welt.start]), bis))


def zehn_maerkte(R: dict, bis=ENDE) -> list[Ort]:
    """US-Gesamtmarkt seit 1927 und die neun Märkte aus den Runden davor, jeder ab seinem ersten Tag mit genug Vorlauf."""
    return [_ort(k, bis=bis) for k in [Korb(einzelmarkt(branchen.dazu(R)[branchen.F + branchen.GESAMT], "USA", "US-Gesamtmarkt"))] + maerkte(R)]


def nachbau(R: dict) -> Korb:
    """Nasdaq in Euro ab 1971, wie in den Runden davor."""
    return Korb(anleger_de(R), ohne=("sp500", "dax", "gold", "anleihen"))


def pruef_orte(R: dict) -> list[Ort]:
    """Die zwei Zeiträume aus „besser als A“: der echte ETF 2013–2020 und die lange Zeit bis 2020."""
    return [_ort(handel_einzeln(R, "nasdaq"), *pruefung.PRUEFEN, "ETF 2013–2020"), _ort(nachbau(R), name="Nasdaq in Euro 1972–2020")]


A_IMMER = _v(art="S", mal=1.0, ab=5, bis=9)                      # „mal 1“ ist Kandidat A
HALTEN = _v(art="halten")


def rechne(ort: Ort, taktiken: list[dict], muster: list[np.ndarray], kosten: float = rechner.KOSTEN) -> dict:
    """Viele Konten auf einmal, genau die Rechnung aus rechner._lauf1. Zuletzt kommt immer Kandidat A dazu, alle Felder haben also V + 1 Zeilen.
    muster[v]: (T,) oder (T, D) aus `im_muster`. ertrag: Tageserträge (T, V + 1, D), jahresende: Kontostand (Jahre, V + 1, D)."""
    w, k, s = ort.korb.welt, ort.korb.kern, ort.s
    taktiken, muster = [*taktiken, A_IMMER], [*muster, np.zeros(w.T, bool)]
    on, idt, T, V = w.on[s, k], w.idt[s, k], s.stop - s.start, len(taktiken)
    muster = [m[s] if m.ndim == 2 else m[s, None] for m in muster]
    D = max(m.shape[1] for m in muster)
    ab = [tuple(x[s, None] for x in grund(t["kalender_a"], ort.korb)) for t in taktiken]
    h, c2 = np.array([t["schwelle"]["punkte"] / 100 for t in taktiken])[:, None], kosten / 200
    H, bar, vorher, hoch, dd = np.zeros((V, D)), np.ones((V, D)), np.ones((V, D)), np.ones((V, D)), np.zeros((V, D))
    verkaeufe, orders, ertrag, ende = np.zeros((V, D), int), np.zeros((V, D), int), np.empty((T, V, D), np.float32), []
    jahr = daten.kalender(ort.tage).year.to_numpy()
    for t in range(T):
        if t % 256 == 0:
            r = slice(t, min(t + 256, T))
            W = np.empty((r.stop - t, V, D))
            for v, (x, m) in enumerate(zip(taktiken, muster)):
                W[:, v] = soll(x["kalender_a"], m[r], ab[v][0][r], ab[v][1][r])
        H *= on[t]
        G = bar + H
        ziel = W[t % 256]
        d = ziel * G - H
        d = np.where(np.logical_or(np.abs(d) > h * G, np.logical_and(ziel == 0, H > 0)), d, 0.0)
        weg = np.minimum(d, 0.0)
        bar -= weg * (1 - c2)
        H += weg
        dazu = np.minimum(np.maximum(d, 0.0), np.maximum(bar, 0.0) / (1 + c2))
        H += dazu
        bar -= dazu * (1 + c2)
        verkaeufe += weg < -rechner.REST * G
        orders += np.abs(weg + dazu) > rechner.REST * G
        H *= idt[t]
        E = bar + H
        ertrag[t] = E / vorher - 1
        hoch = np.maximum(hoch, E)
        dd = np.maximum(dd, 1 - E / hoch)
        vorher = E
        if t == T - 1 or jahr[t + 1] != jahr[t]:
            ende.append(E)
    return dict(ertrag=ertrag, jahresende=np.stack(ende), dd=dd, verkaeufe=verkaeufe, orders=orders, calmar=(E ** (1 / ort.jahre) - 1) / np.maximum(dd, 1e-9))


def vorsprung(ertrag: np.ndarray) -> np.ndarray:
    """(T, V + 1, D) -> (V, D): Punkte im Monat mehr als A (letzte Zeile), wenn beide gleich stark schwanken."""
    m, s = ertrag.mean(0, dtype=np.float64), ertrag.std(0, dtype=np.float64)
    return 2100 * (m[:-1] * s[-1:] / np.maximum(s[:-1], 1e-12) - m[-1:])


def zu_a(calmar: np.ndarray) -> np.ndarray:
    """Calmar geteilt durch den von A (letzte Zeile)."""
    a = calmar[-1:]
    return 1 + (calmar[:-1] - a) / np.abs(a)


def messen(orte: list[Ort], taktiken: list[dict], muster_je_ort) -> dict:
    """Der Vorsprung vor A in Punkten im Monat. muster_je_ort(ort) liefert die Muster der Varianten.
      depot (2, V, D)            Welt-Depot bis 2012 und 2013–2020: an jedem Tag das Mittel aller Märkte, die es schon gibt. Danach wird gewählt.
      ganz, neu (Märkte, V, D)   jeder Markt für sich, bis 2012 und 2013–2020
      halb (Märkte, 2, V, D)     bis 2012, erste und zweite Hälfte der Tage
    Enden die Orte schon 2012, fehlen neu und der zweite Teil von depot."""
    alle, grenze = np.unique(np.concatenate([o.tage for o in orte])), daten.tag(pruefung.PRUEFEN[0])
    summe, ganz, neu, halb = None, [], [], []
    for o in orte:
        x = rechne(o, taktiken, muster_je_ort(o))["ertrag"]
        c = int(np.searchsorted(o.tage, grenze))
        ganz.append(vorsprung(x[:c]))
        neu += [vorsprung(x[c:])] if c < len(x) else []
        halb.append(np.stack([vorsprung(x[:c // 2]), vorsprung(x[c // 2:c])]))
        summe = np.zeros((len(alle), *x.shape[1:]), np.float32) if summe is None else summe
        i = np.searchsorted(alle, o.tage)
        summe[i] = np.add(summe[i], x)                                          # an seinen Feiertagen zählt ein Markt mit 0
    summe /= np.sum([alle >= o.tage[0] for o in orte], 0)[:, None, None].astype(np.float32)
    c = int(np.searchsorted(alle, grenze))
    zeiten = [summe[:c], summe[c:]] if neu else [summe]
    return dict(depot=np.stack([vorsprung(x) for x in zeiten]), ganz=np.stack(ganz), halb=np.stack(halb), **(dict(neu=np.stack(neu)) if neu else {}))


def waehle(depot: np.ndarray, glatt: np.ndarray = GLATT) -> tuple[np.ndarray, np.ndarray]:
    """(glatter Wert (V, D), Nummer der gewählten Variante (D,)), nur aus der Zeit bis 2012."""
    g = np.einsum("ij,jd->id", glatt, depot[0])
    return g, g.argmax(0)


def ist_breit(x: dict, wahl: np.ndarray) -> np.ndarray:
    """Bedingung 1: Vorsprung über null in beiden Hälften (Mittel der Märkte) und in mindestens 7 von 10 Märkten."""
    d = np.arange(len(wahl))
    return np.logical_and((x["halb"].mean(0)[:, wahl, d] > 0).all(0), (x["ganz"][:, wahl, d] > 0).sum(0) >= 0.7 * len(x["ganz"]))


def in_beiden(depot: np.ndarray, wahl: np.ndarray) -> np.ndarray:
    """Probe 2: Vorsprung des Gewählten im Welt-Depot bis 2012 und 2013–2020, der kleinere von beiden."""
    return depot[:, wahl, np.arange(len(wahl))].min(0)


def anteil(null: np.ndarray, wert) -> np.ndarray:
    """p = (1 + Zahl der Ziehungen, die mindestens so gut sind) / (1 + Ziehungen)."""
    null = np.sort(np.asarray(null))
    return (1 + len(null) - np.searchsorted(null, np.asarray(wert) - 1e-12)) / (1 + len(null))


# ---------------------------------------------------------------------------
# 5 Die Probe: dieselben 27 Muster an zufälligen Stellen
def muster_zufall(o: Ort, z: dict) -> list[np.ndarray]:
    fertig, wo = {}, [tuple((a, b) for a, b in p.items() if a not in (*GRUND, "mal", "trend")) for p in P]       # gleiche Tage nur einmal rechnen
    for p, k in zip(P, wo):
        if k not in fertig:
            fertig[k] = im_muster(p, lage(o.korb), z)
    return [fertig[k] for k in wo]


def ziehen(R: dict, n: int = ZIEHUNGEN, paket: int = 50, sag=print) -> dict:
    """Je Ziehung alles aus `messen`, dazu der Calmar geteilt durch den von A in den zwei Zeiträumen aus „besser als A“."""
    orte, pruef, teile = zehn_maerkte(R), pruef_orte(R), []
    for i in range(0, n, paket):
        z = zufallszahlen(range(i, min(i + paket, n)))
        x = messen(orte, VARIANTEN, lambda o: muster_zufall(o, z))
        x["calmar"] = np.stack([zu_a(rechne(o, VARIANTEN, muster_zufall(o, z))["calmar"]) for o in pruef])
        teile.append(x)
        sag(f"Ziehung {min(i + paket, n)} von {n}")
    return {k: np.concatenate([x[k] for x in teile], -1) for k in teile[0]}


def massstaebe(null: dict) -> dict:
    """Was Muster an zufälligen Stellen erreichen. probe1 = bester glatter Wert, probe2 = der Gewählte in beiden Zeiten, gruppe = bester glatter Wert je Gruppe."""
    g, wahl = waehle(null["depot"])
    return dict(probe1=g.max(0), probe2=in_beiden(null["depot"], wahl), wahl=wahl, breit=ist_breit(null, wahl),
                gruppe={a: g[[p["art"] == a for p in P]].max(0) for a in GRUPPEN})


# ---------------------------------------------------------------------------
# 6 Erfundene Kalender mit Vorwissen
# Art -> (Gruppe, Trefferquoten). Treffer = Anteil der Stellen aus der besseren Hälfte, 50 % wäre kein Können
ARTEN = {"halbjahr": ("S", (0.55, 0.6, 0.75, 1.0)), "fenster": ("M", (0.6, 0.69, 0.75, 1.0)), "tage": ("H", (0.6, 0.75, 1.0)),
         "fed": ("F", (0.6, 0.7, 0.75, 1.0)), "wahl": ("W", (0.6, 0.75, 0.8, 1.0))}
ERFUNDEN = {"halbjahr": [_v(art="S", mal=m, ab=5, bis=10) for m in (0, 0.5, 0.75)], "fenster": [_v(art="M", mal=m, letzte=1, erste=3) for m in (0.5, 0.75, "voll")],
            "tage": [_v(art="H", vor=1, trend=t) for t in (True, False)], "fed": [_v(art="F", vor=1, trend=t) for t in (True, False)],
            "wahl": [_v(art="W", mal=m, ab=4, bis=9) for m in (0, 0.5)]}
STELLEN = 24                                                     # so viele Lagen des Monatsfensters werden verglichen


def _ertraege(R: dict) -> list[tuple]:
    """Je Markt: Lage der Tage nach Datum und Ertrag von Schluss zu Schluss (Logarithmus)."""
    out = []
    for o in zehn_maerkte(R):
        w = o.korb.welt
        out.append((Lage(w.tage, BOERSE[w.name]), np.append(0.0, np.diff(np.log(w.wert[:, o.korb.kern])))))
    return out


def _mittel(je_markt: list[np.ndarray]) -> np.ndarray:
    """Mittel der Märkte, die es zu der Zeit schon gibt."""
    x = np.stack(je_markt)
    da = np.isfinite(x)
    return np.divide(np.where(da, x, 0.0).sum(0), np.maximum(da.sum(0), 1))


def wissen(R: dict) -> dict:
    """Was am besten gewesen wäre. halbjahr: Ertrag je Monat, fenster: Ertrag je Monat und Lage, tage: Ertrag je US-Sitzung (Jahr, Rang)."""
    e = _ertraege(R)
    leer = [np.bincount(s.monat, minlength=12 * JAHRE) < 15 for s, _ in e]
    monat = _mittel([np.where(x, np.nan, np.bincount(s.monat, r, 12 * JAHRE)) for x, (s, r) in zip(leer, e)])
    p, fenster = ERFUNDEN["fenster"][0]["kalender_a"], []
    for g in range(STELLEN):
        z = dict(monat=np.full((12 * JAHRE, 1), (g + 0.5) / STELLEN))
        fenster.append(_mittel([np.where(x, np.nan, np.bincount(s.monat, r * im_muster(p, s, z)[:, 0], 12 * JAHRE)) for x, (s, r) in zip(leer, e)]))
    tage = []
    for s, r in e:
        x = np.full((JAHRE, 270), np.nan)
        x[s.us_jahr, s.us_rang] = r
        tage.append(x)
    return dict(halbjahr=monat, fenster=np.stack(fenster), tage=_mittel(tage))


def _griff(werte: np.ndarray, treffer: float, n: int, rng) -> np.ndarray:
    """n Stellen ziehen, mit der Wahrscheinlichkeit `treffer` aus der besseren Hälfte. werte: was jede Stelle gebracht hätte."""
    folge = np.argsort(np.negative(werte))
    h = len(folge) // 2
    return folge[np.where(rng.random(n) < treffer, rng.integers(h, size=n), h + rng.integers(len(folge) - h, size=n))]


def erfinde(art: str, treffer: float, w: dict, n: int, saat: int) -> dict:
    """n erfundene Kalender. halbjahr: Tafel (Monat, n), True = gebremst. Sonst Zufallszahlen, die an gute Stellen zeigen (wie aus `zufallszahlen`)."""
    rng = np.random.default_rng([SAAT, 1, saat])
    if art == "halbjahr":
        rang = np.argsort(np.argsort(w["halbjahr"].reshape(JAHRE, 12), 1), 1)                   # 0 = schwächster Monat des Jahres
        zahl = rng.binomial(6, treffer, (JAHRE, 1, n))
        wuerfel = rng.random((JAHRE, 12, n)) + (rang >= 6)[:, :, None]                          # erst die sechs schwächsten, dann die sechs stärksten, je gemischt
        platz = np.argsort(np.argsort(wuerfel, 1), 1)
        return dict(aus=np.logical_or(platz < zahl, np.logical_and(platz >= 6, platz < 12 - zahl)).reshape(12 * JAHRE, n))
    if art == "fenster":
        return dict(monat=np.stack([(_griff(x, treffer, n, rng) + 0.5) / STELLEN for x in w["fenster"].T]))
    if art == "wahl":                                                                           # die sechs Monate um k Monate im Vierjahresring verschoben, gut = schwach
        block = w["halbjahr"].reshape(JAHRE // 4, 48)
        summe = np.stack([block[:, (np.arange(15, 21) + k) % 48].sum(1) for k in range(48)], 1)
        return dict(wahl=np.stack([_griff(np.negative(x), treffer, n, rng) / 48 for x in summe]))
    gruppe, breit = ("H", 1) if art == "tage" else ("F", 2)
    us, zahl, u = boersentage("New York"), _zahl(gruppe), np.zeros((JAHRE, 12, n))
    for j in np.flatnonzero(zahl):
        grenze = np.arange(zahl[j] + 1) * int(us.n_jahr[j]) // zahl[j]
        for i in range(zahl[j]):
            x = np.convolve(w["tage"][j, grenze[i]:grenze[i + 1]], np.ones(breit), "valid")
            u[j, i] = (_griff(x, treffer, n, rng) + 0.5) / len(x)
    return {"feiertag" if gruppe == "H" else "fed": u}


def muster_erfunden(art: str, z: dict, o: Ort) -> np.ndarray:
    s = lage(o.korb)
    return z["aus"][s.monat] if art == "halbjahr" else im_muster(ERFUNDEN[art][0]["kalender_a"], s, z)


def _wirkung(art: str, z: dict, R: dict) -> float:
    """Wie groß ist der Effekt im Index, Mittel der zehn Märkte bis 2012 (Fed ab 1994)? Bei halbjahr und wahl Punkte im Monat (frei minus gebremst), sonst Punkte je Tag
    (Muster minus Rest)."""
    out = []
    for s, r in _ertraege(R):
        an = z["aus"][s.monat] if art == "halbjahr" else im_muster(ERFUNDEN[art][0]["kalender_a"], s, z)
        ok = np.logical_and(s.jahr <= 2012 - ERSTES, s.jahr >= (1994 if art == "fed" else 0) - ERSTES)[:, None]
        drin, sonst = np.logical_and(an, ok), np.logical_and(np.logical_not(an), ok)
        x = 100 * ((r[:, None] * drin).sum(0) / drin.sum(0) - (r[:, None] * sonst).sum(0) / sonst.sum(0))
        out.append((-21 * x if art in ("halbjahr", "wahl") else x).mean())
    return float(np.mean(out))


def eichen(R: dict, null: dict, n: int = ERFUNDENE, sag=print) -> dict:
    """Wie viele der erfundenen Kalender bestehen welche Bedingung? Ausgewählt und geprüft wird wie bei den echten Varianten."""
    m, w, orte, (etf, lang), out = massstaebe(null), wissen(R), zehn_maerkte(R), pruef_orte(R), {}
    halten = [pruefung._calmar(pruefung.konto(pruefung.fest(etf.korb, [etf.korb.kern]), etf.korb, *pruefung.PRUEFEN, 0.0, f * rechner.KOSTEN)) for f in (1, 2)]
    for nr, (art, (gruppe, stufen)) in enumerate(ARTEN.items()):
        t, V, d = ERFUNDEN[art], len(ERFUNDEN[art]), np.arange(n)
        nah = np.array([[i == j or _nah(p["kalender_a"], q["kalender_a"]) for j, q in enumerate(t)] for i, p in enumerate(t)])
        for k, treffer in enumerate(stufen):
            z = erfinde(art, treffer, w, n, 10 * nr + k)
            x = messen(orte, t, lambda o: [muster_erfunden(art, z, o)] * V)
            g, wahl = waehle(x["depot"], nah / nah.sum(1, keepdims=True))
            mit_nachbarn = [q for v in t for q in (v, *nachbarn(v)[:8])]                        # die acht von A. Beim Kalender gibt es hier nur den Faktor als Nachbarn
            y = rechne(etf, mit_nachbarn, [muster_erfunden(art, z, etf)] * len(mit_nachbarn))
            c, selbst = y["calmar"][:-1].reshape(V, 9, n), 9 * np.arange(V)
            stand = np.concatenate([np.ones((1, V, n)), y["jahresende"][:, selbst]])
            faktor = np.where(nah[:, :, None], c[None, :, 0], np.inf).min(1)
            doppelt = [rechne(o, t, [muster_erfunden(art, z, o)] * V, 2 * rechner.KOSTEN)["calmar"] for o in (etf, lang)]
            a = [zu_a(np.concatenate([c[:, 0], y["calmar"][-1:]])), zu_a(rechne(lang, t, [muster_erfunden(art, z, lang)] * V)["calmar"]), *map(zu_a, doppelt)]
            gates = dict(calmar=c[:, 0] > halten[0], dd=y["dd"][selbst] <= 0.20, jahre=(stand[1:] > stand[:-1]).mean(0) >= 0.6,
                         nachbarn=np.logical_and(c[:, 0] > 0, np.minimum(c.min(1), faktor) >= 0.7 * c[:, 0]), kosten2=doppelt[0][:-1] > halten[1], trades=y["verkaeufe"][selbst] >= 30)
            e = dict(probe1=anteil(m["probe1"], g.max(0)) <= ERLAUBT, probe2=anteil(m["probe2"], in_beiden(x["depot"], wahl)) <= ERLAUBT, gruppe=anteil(m["gruppe"][gruppe], g.max(0)) <= ERLAUBT,
                     breit=ist_breit(x, wahl), gates=np.stack(list(gates.values())).all(0)[wahl, d], besser=(np.stack(a) > 1).all(0)[wahl, d])
            e["alles"] = np.logical_and.reduce([e[b] for b in ("probe1", "probe2", "breit", "gates", "besser")])
            out[f"{art} {round(100 * treffer)}"] = dict(wirkung=_wirkung(art, z, R), vorsprung=float(np.median(x["depot"][0, wahl, d])), **{b: float(f.mean()) for b, f in e.items()},
                                                         je_gate={b: float(f[wahl, d].mean()) for b, f in gates.items()}, faktor=[float((wahl == i).mean()) for i in range(V)])
            sag(art, treffer, out[f"{art} {round(100 * treffer)}"])
    return out


# ---------------------------------------------------------------------------
# 7 Die echten Varianten
def echt(o: Ort, taktiken: list[dict]) -> list[np.ndarray]:
    """Die Muster an ihrem echten Platz. Halten hat keins."""
    return [np.zeros(o.korb.welt.T, bool) if t["kalender_a"]["art"] == "halten" else im_muster(t["kalender_a"], lage(o.korb)) for t in taktiken]


def lernen(R: dict, null: dict) -> dict:
    """Alle 27 bis 2012, nur diese Zeit. Danach steht der Kandidat fest, dazu die beste Sommer- und Monatswechsel-Variante für die Alltagsfragen."""
    orte, m, V, mit_halten = zehn_maerkte(R, LERNEN_BIS), massstaebe(null), len(VARIANTEN), VARIANTEN + [HALTEN]
    fehler = zukunft.pruefe(VARIANTEN, lambda r: [o.korb for o in zehn_maerkte(r)], R)
    if fehler:
        raise AssertionError(f"Blick in die Zukunft: {fehler}")
    x = {a: b[..., 0] for a, b in messen(orte, mit_halten, lambda o: echt(o, mit_halten)).items()}
    halten, g = float(x["depot"][0, V]), (GLATT * x["depot"][0, :V]).sum(1)      # ohne @: das rundet je nach Prozessor anders
    k = int(g.argmax())
    art = np.array([q["art"] for q in P])
    beste = {a: int(np.flatnonzero(art == a)[g[art == a].argmax()]) for a in GRUPPEN}
    zeilen = [dict(name=name(t), gruppe=P[v]["art"], vorsprung=x["depot"][0, v], glatt=g[v], p_allein=anteil(null["depot"][0, v], x["depot"][0, v]),
                   zufall_mitte=np.median(null["depot"][0, v]), haelften=x["halb"][:, :, v].mean(0).tolist(), maerkte_plus=int((x["ganz"][:, v] > 0).sum()),
                   maerkte=dict(zip([o.name for o in orte], x["ganz"][:, v].tolist()))) for v, t in enumerate(VARIANTEN)]
    return dict(kandidat=k, beste=beste, varianten=zeilen, halten=halten,
                probe1=anteil(m["probe1"], g[k]), probe1_a=anteil(m["probe1"], 0.0), probe1_halten=anteil(m["probe1"], halten),
                gruppen={a: dict(p=anteil(m["gruppe"][a], g[beste[a]]), wert=g[beste[a]], zufall_mitte=np.median(m["gruppe"][a])) for a in GRUPPEN},
                breit=bool(min(zeilen[k]["haelften"]) > 0 and zeilen[k]["maerkte_plus"] >= 7), breit_zufall=float(m["breit"].mean()))


def _kurz(k: dict) -> dict:
    return {a: k[a] for a in ("monat", "jahr", "dd", "calmar", "jahre_plus", "verkaeufe", "je_jahr")}


def gleich_tief(W: np.ndarray, o: Ort, h: float, ziel: float) -> dict:
    """Ø Monat, wenn der Einsatz so weit verkleinert wird, dass der größte Rücksetzer `ziel` (in %, negativ) nicht übersteigt. Nie mehr als 100 %."""
    unten, oben, gut = 0.0, 1.0, None
    for x in [1.0] + [None] * 14:
        x = x or (unten + oben) / 2
        k = pruefung.konto(W, o.korb, daten.datum(o.tage[0]), daten.datum(o.tage[-1]), h, einsatz=x)
        if k["dd"] >= ziel - 0.005:
            unten, gut = x, dict(einsatz=x, monat=k["monat"], dd=k["dd"])
            if x == 1.0:
                break
        else:
            oben = x
    return gut


def im_index(p: dict, R: dict, z: dict | None = None) -> dict:
    """Ertrag des Index an den Tagen des Musters und an den anderen, in % je Tag, bis 2012 und 2013–2020. depot: jeder Tag zählt gleich, je Tag das Mittel der
    Märkte. maerkte: jeder für sich. Fed ab 1994."""
    orte, e = zehn_maerkte(R), _ertraege(R)
    alle = np.unique(np.concatenate([o.tage for o in orte]))
    D = 1 if z is None else next(iter(z.values())).shape[-1]
    summe, zahl, je = np.zeros((2, len(alle), D)), np.zeros((2, len(alle), D)), []
    schnitte = [(alle >= daten.tag("1994-01-01" if p["art"] == "F" else "1900-01-01")) & (alle < daten.tag("2013-01-01")), alle >= daten.tag("2013-01-01")]
    for o, (s, r) in zip(orte, e):
        an = im_muster(p, s, z).reshape(len(r), -1)[o.s]
        i, r = np.searchsorted(alle, o.tage), r[o.s, None]
        for n, drin in enumerate((an, np.logical_not(an))):
            summe[n, i] = np.add(summe[n, i], np.where(drin, r, 0.0))
            zahl[n, i] = np.add(zahl[n, i], drin)
        je.append([[100 * float(r[np.logical_and(q[i], d[:, 0])].mean()) for d in (an, np.logical_not(an))] for q in schnitte] if z is None else None)
    gibt = np.sum([alle >= o.tage[0] for o in orte], 0)[None, :, None]
    summe, zahl = np.divide(summe, gibt), np.divide(zahl, gibt)
    depot = np.stack([100 * np.divide(summe[:, q].sum(1), zahl[:, q].sum(1)) for q in schnitte])               # (Zeit, Muster oder Rest, D)
    return dict(depot=depot, maerkte=dict(zip([o.name for o in orte], je)))


def index_wirkung(R: dict, n: int) -> dict:
    """Gibt es das Muster im Index überhaupt? Abstand Muster minus Rest, verglichen mit demselben Muster an zufälligen Stellen (wie oft mindestens so weit in die
    erwartete Richtung). Sommer und Wahl-Halbjahr sollen schwach sein, alle anderen Tage stark."""
    muster = {"Mai bis Oktober": dict(art="S", ab=5, bis=10), "letzte 1 plus erste 3": dict(art="M", letzte=1, erste=3),
              "letzte 4 plus erste 3": dict(art="M", letzte=4, erste=3), "vor US-Feiertag": dict(art="H", vor=1), "Fed-Tag und Tag davor": dict(art="F", vor=1),
              "zweites Amtsjahr, April bis September": dict(art="W", ab=4, bis=9)}
    out = {}
    for k, p in muster.items():
        e, richtung = im_index(p, R), -1 if p["art"] in ("S", "W") else 1
        null = np.concatenate([im_index(p, R, zufallszahlen(range(i, min(i + 100, n))))["depot"] for i in range(0, n, 100)], -1)
        abstand = [richtung * (x[:, 0] - x[:, 1]) for x in (null, e["depot"])]
        out[k] = dict(depot=e["depot"][:, :, 0].tolist(), maerkte=e["maerkte"], p=[anteil(abstand[0][j], abstand[1][j, 0]) for j in (0, 1)])
    return out


def mit_zins(R: dict, taktiken: dict) -> dict:
    """US-Gesamtmarkt 1927–2020, freies Geld ohne Zins und mit dem US-Geldmarktzins. Mit Zins rechnet das Konto in Geldmarkt-Einheiten (faktor.py)."""
    o = zehn_maerkte(R)[0]
    w, k, s = o.korb.welt, o.korb.kern, o.s
    d = branchen._french("F-F_Research_Data_Factors_daily", int(w.tage[-1]))
    zf = faktor.zinsfaktor(w, branchen._aus_renditen("zins", d.index.to_numpy().astype("datetime64[D]").astype(np.int64), d["RF"].to_numpy()))[s]
    out = {}
    for n, t in taktiken.items():
        W, h = gewichte(t, o.korb)[s, k][:, None, None, None], schwelle(t)
        for zins, f in ((False, np.ones(len(zf))), (True, zf)):
            E = rechner.lauf(np.divide(w.on[s, k], f)[:, None, None], w.idt[s, k][:, None, None], W, h)[0][:, 0, 0] * np.cumprod(np.append(1.0, f[1:]))
            out[f"{n}{', mit Zins' if zins else ''}"] = _kurz({"verkaeufe": None, **rechner.kennzahlen(E, o.tage)})
    return out


def _an_einem_ort(o: Ort, wer: dict) -> dict:
    """Alle Zahlen für den Bericht: Kennzahlen, doppelte Kosten, Handel zum Schluss und einen Tag später, Aufträge, Monat bei gleichem Rücksetzer (A mit halbem Einsatz)."""
    von, bis, fest = daten.datum(o.tage[0]), daten.datum(o.tage[-1]), pruefung.fest(o.korb, [o.korb.kern])
    ziel, d = pruefung.konto(gewichte(A, o.korb), o.korb, von, bis, schwelle(A), einsatz=0.5)["dd"], {}
    for n, t in wer.items():
        W, h = gewichte(t, o.korb), schwelle(t)
        zeit = vergleich.handelszeit(W, o.korb, von, bis, h)
        d[n] = dict(_kurz(zeit["eroeffnung"]), doppelt=_kurz(pruefung.konto(W, o.korb, von, bis, h, 2 * rechner.KOSTEN)), schluss=_kurz(zeit["schluss"]),
                    tag_spaeter=_kurz(zeit["tag_spaeter"]), orders_jahr=vergleich.auftraege(W, o.korb, von, bis, h)["je_jahr"], gleich_tief=gleich_tief(W, o, h, ziel))
    d["Halten"] = dict(_kurz(pruefung.konto(fest, o.korb, von, bis, 0.0)), doppelt=_kurz(pruefung.konto(fest, o.korb, von, bis, 0.0, 2 * rechner.KOSTEN)),
                       gleich_tief=gleich_tief(fest, o, 0.0, ziel))
    return d


def pruefen(R: dict, null: dict, wahl: dict, n: int = ZIEHUNGEN) -> dict:
    """Einmal: der Kandidat 2013–2020 und in der langen Zeit, daneben A, Halten und die beste Sommer- und Monatswechsel-Variante. Dann die anderen zur Ansicht."""
    k, m, (etf, lang), beste = wahl["kandidat"], massstaebe(null), pruef_orte(R), wahl["beste"]
    wer = {"Kandidat": VARIANTEN[k], "Sommer": VARIANTEN[beste["S"]], "Monatswechsel": VARIANTEN[beste["M"]], "A": A}
    fehler = zukunft.pruefe(VARIANTEN, lambda r: [o.korb for o in pruef_orte(r)], R)
    if fehler:
        raise AssertionError(f"Blick in die Zukunft: {fehler}")
    orte = {o.name: _an_einem_ort(o, wer) for o in (etf, lang)}
    gates = {x: pruefung.gates(FAMILIE_GATES, t, etf.korb, *pruefung.PRUEFEN) for x, t in wer.items() if x != "A"}
    start = {x: vergleich.startmonate(etf.korb, t, "2011-01", "2018-01", pruefung.PRUEFEN[1]) for x, t in wer.items()}
    zehn, mit_halten = zehn_maerkte(R), VARIANTEN + [HALTEN]
    x = {a: b[..., 0] for a, b in messen(zehn, mit_halten, lambda o: echt(o, mit_halten)).items()}
    alle = [(o, rechne(o, VARIANTEN, echt(o, VARIANTEN))) for o in (etf, lang)]
    beide = float(min(x["depot"][:, k]))
    zeilen = [dict(name=name(t), depot_neu=x["depot"][1, v], p_neu=anteil(null["depot"][1, v], x["depot"][1, v]), maerkte_neu=dict(zip([o.name for o in zehn], x["neu"][:, v].tolist())),
                   calmar=[float(a["calmar"][v, 0]) for _, a in alle], monat=[100 * (float(a["jahresende"][-1, v, 0]) ** (1 / (12 * o.jahre)) - 1) for o, a in alle],
                   dd=[-100 * float(a["dd"][v, 0]) for _, a in alle], orders_mehr=[float(a["orders"][v, 0] - a["orders"][-1, 0]) / o.jahre for o, a in alle],
                   zufall_ueber_a=[float((null["calmar"][j, v] > 1).mean()) for j in (0, 1)]) for v, t in enumerate(VARIANTEN)]
    besser = all(o["Kandidat"]["calmar"] > o["A"]["calmar"] and o["Kandidat"]["doppelt"]["calmar"] > o["A"]["doppelt"]["calmar"] for o in orte.values())
    d = dict(orte=orte, gates=gates, varianten=zeilen, probe2=anteil(m["probe2"], beide), probe2_wert=beide, probe2_a=anteil(m["probe2"], 0.0),
             probe2_halten=anteil(m["probe2"], float(min(x["depot"][:, len(VARIANTEN)]))),
             nachbarn={a: dict(zahl=len(g["nachbarn"]), ueber_halten=sum(q["calmar"] > g["massstab"]["halten"]["calmar"] for q in g["nachbarn"])) for a, g in gates.items()},
             startmonate={a: dict(zahl=q["zahl"], gate=q["gate"], doppelt=q["gate_doppelte_kosten"], ueber_a=sum(y[0] > start["A"]["je_start"][j][0] for j, y in q["je_start"].items()))
                          for a, q in start.items()},
             zins=mit_zins(R, wer), index=index_wirkung(R, n))
    d["bedingungen"] = {"1 beide Hälften, 7 von 10 Märkten": wahl["breit"], "2 Probe 1": bool(wahl["probe1"] <= ERLAUBT), "2 Probe 2": bool(d["probe2"] <= ERLAUBT),
                        "3 alle Gates": gates["Kandidat"]["bestanden"], "4 besser als A in beiden Zeiträumen": bool(besser)}
    d["besser_als_a"] = all(d["bedingungen"].values())
    d["siegel"] = "darf geöffnet werden" if d["besser_als_a"] and P[k]["art"] not in ("M", "SM") else "zu"
    return d


# ---------------------------------------------------------------------------
# 8 Schritte
def angemeldet() -> bool:
    with PROTOKOLL.open(encoding="utf-8", newline="") as f:
        return any(z["familie"] == IM_PROTOKOLL for z in csv.DictReader(f, delimiter=";"))


def _null() -> dict:
    """Die 2.000 Ziehungen, einmal gerechnet und gespeichert."""
    p = protokoll.ordner(FAMILIE) / "ziehungen.npz"
    if not p.exists():
        np.savez_compressed(p, **ziehen(daten.reihen(), sag=lambda *x: print(*x, flush=True)))
    with np.load(p) as d:
        return {k: d[k] for k in d.files}


def schritt_eichen() -> dict:
    if not angemeldet():
        raise SystemExit("Erst anmelden (suchprotokoll.csv), dann rechnen.")
    null = _null()
    m = massstaebe(null)
    e = eichen(daten.reihen(), null, sag=lambda *x: print(*x, flush=True))
    return dict(ziehungen=null["depot"].shape[-1], erfundene=ERFUNDENE, stufen=e, probe1_passt=bool(e["halbjahr 60"]["probe1"] >= 0.8),
                probe2_passt=bool(e["halbjahr 75"]["probe2"] >= 0.8), grenze1=float(np.quantile(m["probe1"], 0.95)), grenze2=float(np.quantile(m["probe2"], 0.95)),
                mitte1=float(np.median(m["probe1"])), mitte2=float(np.median(m["probe2"])),
                breit_zufall=float(m["breit"].mean()), gewaehlt={a: float(np.mean([P[i]["art"] == a for i in m["wahl"]])) for a in GRUPPEN})


def schritt_lernen() -> dict:
    e = protokoll.lade(FAMILIE, "eichen")
    if not (e and e["probe1_passt"] and e["probe2_passt"]):
        raise SystemExit("Erst `eichen`: Ohne passende Probe wird keine echte Variante gerechnet.")
    d = lernen(daten.reihen(), _null())
    protokoll.aufschreiben(FAMILIE, "lernen", VARIANTEN, lernen=[z["vorsprung"] for z in d["varianten"]])
    return d


def schritt_pruefen() -> dict:
    wahl = protokoll.lade(FAMILIE, "lernen")
    if not wahl:
        raise SystemExit("Erst `lernen`: Der Kandidat muss feststehen, bevor 2013–2020 gerechnet wird.")
    return pruefen(daten.reihen(), _null(), wahl)


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    schritte = {"eichen": schritt_eichen, "lernen": schritt_lernen, "pruefen": schritt_pruefen}
    schritt = sys.argv[1] if len(sys.argv) > 1 else ""
    if schritt in schritte:
        protokoll.speichere(FAMILIE, schritt, schritte[schritt]())
        print(f"gespeichert: {protokoll.ordner(FAMILIE) / schritt}.json")
        return 0
    if schritt == "text":
        from sim.suche import runde10_text
        print(runde10_text.text())
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
