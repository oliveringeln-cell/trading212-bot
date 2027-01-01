"""Kurse für den Replay: aus dem Kerzen-Archiv, immer nur das, was zum künstlichen Zeitpunkt bekannt war.

Drei Quellen für den Verlauf INNERHALB eines Tages, in dieser Reihenfolge:
  1. echte 5-Minuten-Kerzen (Archiv, ab 2026-10-21), wenn der Tag vollständig ist und zur Tageskerze passt
  2. echte Stundenkerzen (ab 2024-12) als Stützstellen, dazwischen erzeugt
  3. sonst nur aus der Tageskerze erzeugt: ein plausibler Verlauf, der Eröffnung, Hoch, Tief und Schluss exakt
     trifft und an echten 5-Minuten-Tagen geeicht ist. Startwert aus Titel und Datum, deshalb jedes Mal gleich.

Der Broker (broker.py) und der Kursabruf des Bots lesen denselben Verlauf. Die laufende Tageskerze enthält nur
den bisherigen Verlauf, so liefert Yahoo sie auch.

Titel mit der Endung „.DE“ handeln an Xetra: eigene Handelstage und Uhrzeiten, ein eigener Tagesgang, und der Bot sieht
ihre Kurse rund 15 Minuten verspätet (wie bei Yahoo). Alles andere handelt in New York.

Gelesen wird mit eigenem SQL statt mit sim/kerzen/archiv.lesen. Für unsere Titel kommt dasselbe heraus (geprüft
2026-12-27), nur an 17 Titel-Tagen mit Stundenkerzen rechnet `lesen` einen Aktiensplit nach. Diese Tage fallen hier
durch die 1-%-Regel (_verlauf_neu), dann gilt Quelle 3.
"""
from __future__ import annotations

import datetime as dt
import math
import os
import sqlite3
import zlib
from bisect import bisect_left, bisect_right
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterable, Optional
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

STANDARD_DB = Path.home() / "trading212-daten" / "kerzen.db"
INDEX = "^GSPC"
FX = "EURUSD=X"
NY = ZoneInfo("America/New_York")
BERLIN = ZoneInfo("Europe/Berlin")
LONDON = ZoneInfo("Europe/London")
UTC = dt.timezone.utc
BALKEN_S = 300.0
XETRA_VERZUG_S = 900.0                          # so alt sind Yahoos Xetra-Kurse
SPALTEN = ["open", "high", "low", "close", "volume"]
_STUFEN = (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000)
# Falsche Schlusskurse, wie Yahoo sie manchmal liefert: aus dem echten Schluss c und dem vom Vortag v
UNSINN = {"leer": lambda c, v: float("nan"), "null": lambda c, v: 0.0, "zehnmal zu hoch": lambda c, v: c * 10,
          "zehnmal zu tief": lambda c, v: c / 10, "der vom Vortag": lambda c, v: v}
# Zweite Quelle für die Schlusskurse des Nasdaq-100 (Bot ab PR #61): die US-Notenbank. Hier ein Nachbau aus dem eigenen Archiv, denn ihre Kurse
# dürfen wir nicht speichern. Name beim Bot -> Titel im Archiv
NOTENBANK = {"fred:NASDAQ100": "^NDX"}
NOTENBANK_UM = dt.timedelta(hours=5, minutes=40)      # so spät (deutsche Zeit) steht dort der Schluss des Tages davor
NOTENBANK_TAGE = 740                                  # so weit fragt der Bot zurück


# ---------------------------------------------------------------------------
# Archiv lesen (nur lesend)
# ---------------------------------------------------------------------------
def archiv_pfad(pfad: Optional[str] = None) -> Path:
    return Path(pfad or os.environ.get("KERZEN_DB") or STANDARD_DB)


def oeffne_archiv(pfad: Optional[str] = None) -> sqlite3.Connection:
    p = archiv_pfad(pfad)
    if not p.exists():
        raise FileNotFoundError(f"Kerzen-Archiv nicht gefunden: {p} (Pfad mit KERZEN_DB oder --db setzen)")
    # Die nächtliche Aktualisierung sperrt das Archiv einige Minuten lang. Dann warten, statt den Lauf abzubrechen.
    return sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, timeout=1800)


def _mitternacht_utc(tag: dt.date) -> int:
    return int(dt.datetime(tag.year, tag.month, tag.day, tzinfo=UTC).timestamp())


def lese_tage(con, symbole: Iterable[str], von: dt.date, bis: dt.date, quelle: str = "yahoo") -> dict[str, np.ndarray]:
    """Tageskerzen je Titel als Tabelle (Tag als Zahl, open, high, low, close, volume)."""
    out = {}
    for s in symbole:
        zeilen = con.execute(
            "SELECT ts, open, high, low, close, volume FROM kerzen WHERE symbol=? AND intervall='1d' AND quelle=? "
            "AND ts>=? AND ts<=? ORDER BY ts", (s, quelle, _mitternacht_utc(von), _mitternacht_utc(bis))).fetchall()
        if not zeilen:
            continue
        a = np.array(zeilen, dtype=float)
        a[:, 0] = [dt.datetime.fromtimestamp(z[0], UTC).date().toordinal() for z in zeilen]
        out[s] = saeubere(a)
    return out


def lese_fein(con, symbole: Iterable[str], intervall: str, von: dt.date, bis: dt.date,
              quelle: str = "yahoo") -> dict[str, dict[int, np.ndarray]]:
    """5m- oder 1h-Kerzen je Titel und Tag: {symbol: {tag: Tabelle(ts, o, h, l, c)}}."""
    out: dict[str, dict[int, np.ndarray]] = {}
    a, b = _mitternacht_utc(von), _mitternacht_utc(bis) + 86_400
    for s in symbole:
        zeilen = con.execute(
            "SELECT ts, open, high, low, close FROM kerzen WHERE symbol=? AND intervall=? AND quelle=? AND ts>=? AND ts<? "
            "ORDER BY ts", (s, intervall, quelle, a, b)).fetchall()
        tage: dict[int, list] = {}
        for z in zeilen:
            if None in z:
                continue
            tage.setdefault(dt.datetime.fromtimestamp(z[0], NY).date().toordinal(), []).append(z)
        if tage:
            out[s] = {d: np.array(v, dtype=float) for d, v in tage.items()}
    return out


def saeubere(a: np.ndarray) -> np.ndarray:
    """Lücken raus, Hoch/Tief so, dass Eröffnung und Schluss dazwischen liegen (Yahoo liefert selten Ausreißer)."""
    a = np.asarray(a, dtype=float)
    a = a[~np.isnan(a[:, 1:5]).any(axis=1) & (a[:, 1:5] > 0).all(axis=1)].copy()
    a[:, 2] = a[:, 1:5].max(axis=1)
    a[:, 3] = a[:, 1:5].min(axis=1)
    a[:, 5] = np.nan_to_num(a[:, 5])
    return a


# ---------------------------------------------------------------------------
# Handelskalender
# ---------------------------------------------------------------------------
def ist_halber_tag(tag: dt.date) -> bool:
    """US-Börse schließt um 13:00 New York: Tag nach Thanksgiving, 24.12., 3.7. (wenn der 4.7. Di bis Fr ist)."""
    if tag.month == 11 and tag.weekday() == 4 and 23 <= tag.day <= 29:
        return True
    if tag.month == 12 and tag.day == 24 and tag.weekday() < 4:
        return True
    return tag.month == 7 and tag.day == 3 and tag.weekday() < 4


class Kalender:
    """Handelstage der US-Börse. Welche Tage das sind, sagt der Index im Archiv (Feiertage fehlen dort)."""
    zone, zone_name, auf_um = NY, "America/New_York", (9, 30)

    @staticmethod
    def zu_um(tag: dt.date) -> tuple[int, int]:
        """Uhrzeit des Handelsschlusses (Stunde, Minute)."""
        return (13, 0) if ist_halber_tag(tag) else (16, 0)

    def __init__(self, tage: Iterable[int]):
        self.tage = sorted(set(int(t) for t in tage))
        self.auf: dict[int, float] = {}
        self.zu: dict[int, float] = {}
        for t in self.tage:
            d = dt.date.fromordinal(t)
            self.auf[t] = dt.datetime(d.year, d.month, d.day, *self.auf_um, tzinfo=self.zone).timestamp()
            self.zu[t] = dt.datetime(d.year, d.month, d.day, *self.zu_um(d), tzinfo=self.zone).timestamp()
        self._auf = [self.auf[t] for t in self.tage]
        self._zu = [self.zu[t] for t in self.tage]
        self.index = pd.DatetimeIndex([dt.date.fromordinal(t) for t in self.tage]).tz_localize(self.zone_name)
        self.stelle = {t: i for i, t in enumerate(self.tage)}

    def sitzung(self, ts: float) -> Optional[tuple[float, float]]:
        """(Eröffnung, Schluss) der gerade laufenden Sitzung oder None."""
        i = bisect_right(self._auf, ts) - 1
        if i >= 0 and ts < self._zu[i]:
            return self._auf[i], self._zu[i]
        return None

    def letzter_fertiger(self, ts: float) -> Optional[int]:
        i = bisect_right(self._zu, ts) - 1
        return self.tage[i] if i >= 0 else None

    def streiche(self, tag: int) -> None:
        """An diesem Tag bleibt die Börse zu (Störung). Nur für Tage, die noch nicht begonnen haben."""
        i = self.stelle[tag]
        for liste in (self.tage, self._auf, self._zu):
            del liste[i]
        del self.auf[tag], self.zu[tag]
        self.index = self.index.delete(i)
        self.stelle = {t: j for j, t in enumerate(self.tage)}


class XetraKalender(Kalender):
    """Handelstage an Xetra, 9:00 bis 17:30 Uhr. Welche Tage das sind, sagen die Tageskerzen des ETF im Archiv."""
    zone, zone_name, auf_um = BERLIN, "Europe/Berlin", (9, 0)

    @staticmethod
    def zu_um(tag: dt.date) -> tuple[int, int]:
        """Am letzten Handelstag des Jahres ist um 14 Uhr Schluss: am 30.12., sonst am Freitag davor."""
        letzter = tag.month == 12 and (tag.day == 30 or (tag.weekday() == 4 and tag.day in (28, 29)))
        return (14, 0) if letzter else (17, 30)


# ---------------------------------------------------------------------------
# Tagesverlauf
# ---------------------------------------------------------------------------
def _schwankung(n_tag: int, xetra: bool = False) -> np.ndarray:
    """Typische Schwankung je 5-Minuten-Kerze im Lauf des Tages: zur Eröffnung rund sechsmal so stark wie mittags.
    Gemessen an 1.782 echten Titel-Tagen (2026-10-21 bis 2026-12-24).
    Xetra: Der Nasdaq-ETF ist morgens ruhig, ab 14:30 Uhr (US-Zahlen) lebhafter und zur US-Eröffnung um 15:30 Uhr am
    stärksten. Gemessen an 45 echten Tagen von SXRV.DE (2026-10-22 bis 2026-12-23)."""
    i = np.arange(n_tag)
    if xetra:
        return np.where(i < 66, 0.6, np.where(i < 78, 1.0, 1.25 + 1.55 * np.exp((78.0 - i) / 3)))
    return 0.68 + 1.45 * np.exp(-i / 14) + 1.85 * np.exp(-i / 0.8) + 0.9 * np.exp(-(n_tag - 1.0 - i))


@lru_cache(maxsize=128)
def _vorlagen(ab: int, n: int, n_tag: int, xetra: bool = False) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vorrat zufälliger Verläufe für die Kerzen ab … ab+n eines Tages, auf Tief = 0 und Hoch = 1 gebracht.
    Zurück: Punkte (Anzahl, n, 4), Lage von Eröffnung und Schluss (Anzahl, 2), ob das Tief zuerst kommt.

    Alle Rechnungen mit großen Feldern stehen hier absichtlich als np.add(a, b) statt a + b. Mit Python 3.14 und einem
    älteren numpy (1.26 im venv auf dem Mac) schreibt `a - b` das Ergebnis sonst still in `a` hinein, sobald das Feld über
    256 KB groß ist (numpy-Fehler 28681). Die Verläufe sprangen dadurch an jeder Kerzengrenze."""
    anzahl = 6000 if n > 40 else 3000
    rng = np.random.default_rng([2027, ab, n, n_tag])
    sig = _schwankung(n_tag, xetra)[ab:ab + n]
    ende = np.cumsum(np.multiply(rng.standard_normal((anzahl, n)), sig), axis=1)
    anf = np.concatenate([np.zeros((anzahl, 1)), ende[:, :-1]], axis=1)
    # Hoch und Tief innerhalb jeder Kerze nach dem Gesetz der Brownschen Brücke
    weg, summe = np.subtract(ende, anf), np.add(anf, ende)
    q = np.square(weg)

    def ausschlag() -> np.ndarray:
        return np.sqrt(np.subtract(q, np.multiply(2 * sig ** 2, np.log(np.subtract(1.0, rng.random((anzahl, n)))))))
    hoch = np.divide(np.add(summe, ausschlag()), 2)
    tief = np.divide(np.subtract(summe, ausschlag()), 2)
    erst_tief = np.less(rng.random((anzahl, n)), np.divide(1, np.add(1, np.exp(np.divide(np.multiply(-6.5, weg), np.subtract(hoch, tief))))))
    y = np.stack([anf, np.where(erst_tief, tief, hoch), np.where(erst_tief, hoch, tief), ende], axis=2)
    lo, hi = tief.min(axis=1)[:, None, None], hoch.max(axis=1)[:, None, None]
    y = np.divide(np.subtract(y, lo), np.subtract(hi, lo)).astype(np.float32)
    if not np.array_equal(anf[:, 1:], ende[:, :-1]) or not np.array_equal(y[:, 1:, 0], y[:, :-1, 3]):
        raise RuntimeError("Der erzeugte Tagesverlauf springt zwischen zwei Kerzen. Rechnet dieses numpy falsch? (numpy-Fehler 28681)")
    flach = y.reshape(anzahl, -1)
    return y, flach[:, [0, -1]].astype(float), flach.argmin(axis=1) < flach.argmax(axis=1)


def erzeuge_verlauf(o: float, h: float, l: float, c: float, n: int, rng, zuerst: Optional[str] = None, ab: int = 0,
                    n_tag: Optional[int] = None, xetra: bool = False) -> np.ndarray:
    """Plausibler Verlauf in n Balken zu je 4 Punkten (Anfang, Zwischenpunkt 1, Zwischenpunkt 2, Ende).

    Trifft Anfang, Hoch, Tief und Schluss exakt und verlässt [Tief, Hoch] nie. Dafür wird aus dem Vorrat ein Verlauf
    mit ähnlicher Lage von Eröffnung und Schluss gezogen und angepasst. Zeitpunkte der Extreme, Reihenfolge und
    Länge des Wegs passen damit zu echten 5-Minuten-Tagen (Messwerte: gemeinsam/wissen/replay.md).
    ab, n_tag: Lage im Tag, falls nur ein Teil erzeugt wird. zuerst='tief' erzwingt erst das Tief, dann das Hoch.
    xetra: Tagesgang der deutschen Börse, siehe _schwankung."""
    r = h - l
    if r <= 1e-12 * max(abs(h), 1.0):
        return np.full((n, 4), float(c))
    y, lage, tief_zuerst = _vorlagen(ab, n, n_tag or ab + n, xetra)
    op, cp = (o - l) / r, (c - l) / r
    d = (lage[:, 0] - op) ** 2 + (lage[:, 1] - cp) ** 2
    if zuerst is not None:
        d = np.where(tief_zuerst == (zuerst == "tief"), d, d + 100.0)
    nah = np.argpartition(d, 15)[:15]
    nah = nah[np.argsort(d[nah], kind="stable")]              # feste Reihenfolge, damit der Startwert genügt
    i = int(nah[int(rng.random() * 15)])
    v = y[i].astype(float).ravel()
    m = len(v) - 1
    kt, kh = int(v.argmin()), int(v.argmax())
    e1, e2 = min(kt, kh), max(kt, kh)
    j = np.arange(m + 1)
    if e1 > 0:                                                 # kleine Korrektur vor dem ersten Extrem ...
        v[:e1] += (op - v[0]) * (1 - j[:e1] / e1)
    if e2 < m:                                                 # ... und nach dem zweiten
        v[e2 + 1:] += (cp - v[m]) * (j[e2 + 1:] - e2) / (m - e2)
    if zuerst is not None:                                     # auf dem Weg zum ersten Extrem kein Ausflug zum anderen
        v[:e1] = np.minimum(v[:e1], op) if zuerst == "tief" else np.maximum(v[:e1], op)
    p = l + np.clip(v, 0.0, 1.0) * r
    e1, e2 = max(e1, 1), min(e2, m - 1)
    if e1 >= e2:                                               # nur bei winzigen Abschnitten möglich
        e1, e2 = 1, max(2, m - 1)
    p[e1], p[e2] = (l, h) if kt < kh else (h, l)
    p[0], p[m] = o, c
    return p.reshape(n, 4)


def verlauf_aus_kerzen(k: np.ndarray) -> np.ndarray:
    """Echte 5-Minuten-Kerzen (o, h, l, c) als Verlauf: steigende Kerze o-l-h-c, fallende o-h-l-c."""
    o, h, l, c = k[:, 0], k[:, 1], k[:, 2], k[:, 3]
    steigt = c >= o
    return np.stack([o, np.where(steigt, l, h), np.where(steigt, h, l), c], axis=1)


def angleichen(p: np.ndarray, o: float, h: float, l: float, c: float) -> np.ndarray:
    """Passt einen Verlauf aus feinen Kerzen an die Tageskerze an (kleine Abweichungen zwischen den Reihen)."""
    p = np.clip(p, l, h)
    p[0, 0], p[-1, 3] = o, c
    ih = int(p.max(axis=1).argmax())
    il = int(p.min(axis=1).argmin())
    a = 1 if p[ih, 1] >= p[ih, 2] else 2
    if p.max() < h:
        p[ih, a] = h
    if p.min() > l:
        p[il, (3 - a) if il == ih else (1 if p[il, 1] <= p[il, 2] else 2)] = l
    return p


class Tagesverlauf:
    """Kursverlauf eines Tages als Streckenzug (Zeit, Preis)."""

    __slots__ = ("t0", "n", "zeiten", "preise", "echt", "_balken", "_index")

    def __init__(self, t0: float, punkte: np.ndarray, echt: str):
        self.t0 = float(t0)
        self.n = len(punkte)
        self._balken = self._index = None
        anfang = self.t0 + BALKEN_S * np.arange(self.n)
        self.zeiten = (anfang[:, None] + np.array([0.0, 100.0, 200.0, 299.99])).ravel().tolist()
        self.preise = np.asarray(punkte, dtype=float).ravel().tolist()
        self.echt = echt                                     # '5m', '1h', 'erzeugt'

    def strecke(self, t: float) -> tuple[float, float, float, float]:
        """(von, bis, Preis am Anfang, Steigung) der Strecke, in der t liegt."""
        z, p = self.zeiten, self.preise
        i = bisect_right(z, t) - 1
        if i < 0:
            return z[0] - 1e9, z[0], p[0], 0.0
        if i >= len(z) - 1:
            return z[-1], z[-1] + 1e9, p[-1], 0.0
        return z[i], z[i + 1], p[i], (p[i + 1] - p[i]) / (z[i + 1] - z[i])

    def preis(self, t: float) -> float:
        a, _, p, s = self.strecke(t)
        return p + (t - a) * s if s else p

    def erste(self, lo: float, hi: float, grenze: float, unten: bool) -> Optional[tuple[float, float]]:
        """Erster Zeitpunkt in [lo, hi], an dem der Kurs `grenze` erreicht (unten: Kurs <= Grenze).
        Liegt er schon am Anfang jenseits der Grenze (Lücke), kommt der tatsächliche Kurs zurück."""
        v = 1.0 if unten else -1.0
        g = v * grenze
        p0 = self.preis(lo)
        if v * p0 <= g:
            return lo, p0
        z, p = self.zeiten, self.preise
        i = bisect_right(z, lo)
        ta, pa = lo, p0
        while True:
            fertig = i >= len(z) or z[i] > hi
            tb, pb = (hi, self.preis(hi)) if fertig else (z[i], p[i])
            if v * pb <= g:
                if tb - ta < 0.05:                            # Sprung zwischen zwei echten Kerzen
                    return tb, pb
                return ta + (tb - ta) * (pa - grenze) / (pa - pb), grenze
            if fertig:
                return None
            ta, pa = tb, pb
            i += 1

    def bisher(self, t: float, ab: Optional[float] = None) -> tuple[float, float, float, float]:
        """Offene Kerze von `ab` (Standard: Eröffnung) bis zum Zeitpunkt t: (open, high, low, letzter Kurs)."""
        i = 0 if ab is None else bisect_left(self.zeiten, ab)
        e = bisect_right(self.zeiten, t)
        jetzt = self.preis(t)
        teil = self.preise[i:e] or [jetzt]
        return teil[0], max(max(teil), jetzt), min(min(teil), jetzt), jetzt

    def balken(self) -> np.ndarray:
        """Alle 5-Minuten-Kerzen des Tages (open, high, low, close)."""
        if self._balken is None:
            if len(self.preise) == 4 * self.n:
                p = np.array(self.preise).reshape(self.n, 4)
                self._balken = np.stack([p[:, 0], p.max(axis=1), p.min(axis=1), p[:, 3]], axis=1)
            else:                                              # nach einem Kursschock gibt es zusätzliche Punkte
                self._balken = np.array([self.bisher(self.t0 + BALKEN_S * (i + 1) - 0.005, self.t0 + BALKEN_S * i)
                                         for i in range(self.n)])
        return self._balken

    def index(self, tz_name: str) -> pd.DatetimeIndex:
        if self._index is None:
            self._index = pd.to_datetime(self.t0 + BALKEN_S * np.arange(self.n), unit="s", utc=True).tz_convert(tz_name)
        return self._index


# ---------------------------------------------------------------------------
def _stufe(kurs: float) -> float:
    """Kleinster glatter Faktor, der den Kurs auf mindestens 30 $ bringt."""
    return float(next((f for f in _STUFEN if kurs * f >= 30.0), _STUFEN[-1]))


class _Titel:
    __slots__ = ("symbol", "tage", "auf", "zu", "roh", "mult", "werte", "idx", "faktor", "strecken", "tz", "tz_name", "xetra")


class Kurse:
    """Alle Kurse eines Laufs. Zeiten sind immer Unix-Sekunden (UTC)."""

    def __init__(self, uhr, tage: dict[str, np.ndarray], *, fuenf: Optional[dict] = None, stunden: Optional[dict] = None,
                 index: str = INDEX, fx: str = FX, startwert: int = 0, vorsichtig: bool = False,
                 lauf_ab: Optional[dt.date] = None, yahoo_dauer_s: float = 2.0, yahoo_verzug_s: float = 15.0,
                 preise_strecken: bool = True):
        if index not in tage:
            raise ValueError(f"Index {index} fehlt in den Kursdaten")
        self.uhr = uhr
        self.index, self.fx = index, fx
        self.startwert, self.vorsichtig = int(startwert), bool(vorsichtig)
        self.dauer_s, self.verzug_s = float(yahoo_dauer_s), float(yahoo_verzug_s)
        self.kalender = Kalender(tage[index][:, 0])
        deutsch = [a[:, 0] for s, a in tage.items() if s.endswith(".DE") and len(a)]
        self.xetra = XetraKalender(np.concatenate(deutsch)) if deutsch else None
        self._fuenf, self._stunden = fuenf or {}, stunden or {}
        self._cache: dict[tuple[str, int], Tagesverlauf] = {}
        self._umbau: dict[tuple[str, int], Tagesverlauf] = {}
        self._strecke: dict[str, tuple[float, float, float, float]] = {}
        self.titel: dict[str, _Titel] = {}
        ab = (lauf_ab or dt.date.fromordinal(self.kalender.tage[0])).toordinal()
        for s, a in tage.items():
            t = self._baue(s, a, ab, preise_strecken)
            if t is not None:
                self.titel[s] = t
        # Einhängepunkte: Störungen (stoerungen.py) und die Fehlerklasse des gerade geladenen Bots
        self.stoerung: Optional[Callable[[str, str], Optional[str]]] = None
        self.quartalszahlen: Optional[Callable[[str, dt.date], Optional[dt.date]]] = None
        self.Fehler: type = RuntimeError
        self.abrufe = 0
        self.geliefert: dict[str, tuple[float, dt.date]] = {}      # Titel -> (wann, Datum der letzten Tageskerze), für den Prüfer
        self.fehlt: dict[str, set[dt.date]] = {}                   # Störung: Tage, die der Kursabruf bei diesem Titel gerade auslässt
        self.unsinn: dict[str, dict[dt.date, str]] = {}            # Störung: Tage mit falschem Schlusskurs und was dort steht, siehe UNSINN
        self.falsch: dict[str, dict[dt.date, float]] = {}          # Störung: Tage, deren Schlusskurs um diesen Faktor danebenliegt
        self.schief: dict[str, float] = {}                         # Störung: Um diesen Faktor sind die 5-Minuten-Kerzen falsch

    # -- Aufbau -----------------------------------------------------------
    @classmethod
    def aus_archiv(cls, uhr, symbole: Iterable[str], von: dt.date, bis: dt.date, db: Optional[str] = None,
                   vorlauf_tage: int = 400, fein: bool = True, index: str = INDEX, **mehr) -> "Kurse":
        """Lädt alles für einen Lauf von `von` bis `bis`. Vorlauf: ein Jahr Tageskerzen für die Indikatoren.
        index: Er bestimmt die Handelstage der US-Börse. EUR/USD wird nur für Titel in Dollar geladen."""
        con = oeffne_archiv(db)
        try:
            symbole = list(symbole)
            nur_euro = bool(symbole) and all(s.endswith(".DE") for s in symbole)
            alle = list(dict.fromkeys(symbole + [index] + ([] if nur_euro else [FX])))
            tage = lese_tage(con, alle, von - dt.timedelta(days=vorlauf_tage), bis)
            aktien = [s for s in alle if s != FX]
            fuenf = lese_fein(con, aktien, "5m", von, bis) if fein else {}
            stunden = lese_fein(con, aktien, "1h", von, bis) if fein else {}
        finally:
            con.close()
        return cls(uhr, tage, fuenf=fuenf, stunden=stunden, lauf_ab=von, index=index, **mehr)

    def kalender_von(self, sym: str) -> Kalender:
        """Handelstage und Uhrzeiten der Börse, an der dieser Titel gehandelt wird."""
        return self.xetra if self.xetra is not None and sym.endswith(".DE") else self.kalender

    def verzug(self, sym: str) -> float:
        """So viele Sekunden hinkt der Kursabruf bei diesem Titel hinterher."""
        return XETRA_VERZUG_S if sym.endswith(".DE") else self.verzug_s

    def _baue(self, sym: str, a: np.ndarray, ab: int, strecken: bool) -> Optional[_Titel]:
        a = saeubere(a)
        T = _Titel()
        T.symbol, T.xetra = sym, sym.endswith(".DE")
        if sym == self.fx:
            T.tz, T.tz_name = LONDON, "Europe/London"
            T.tage = [int(x) for x in a[:, 0]]
            tage = [dt.date.fromordinal(x) for x in T.tage]
            T.auf = [dt.datetime(d.year, d.month, d.day, tzinfo=LONDON).timestamp() for d in tage]
            T.zu = [(dt.datetime(d.year, d.month, d.day, tzinfo=LONDON) + dt.timedelta(days=1)).timestamp() for d in tage]
            T.idx = pd.DatetimeIndex(tage).tz_localize("Europe/London")
        else:
            K = self.kalender_von(sym)
            a = a[[int(x) in K.stelle for x in a[:, 0]]]
            T.tz, T.tz_name = K.zone, K.zone_name
            T.tage = [int(x) for x in a[:, 0]]
            T.auf, T.zu = [K.auf[x] for x in T.tage], [K.zu[x] for x in T.tage]
            T.idx = K.index[[K.stelle[x] for x in T.tage]]
        if len(a) == 0:
            return None
        # Sehr kleine, split-bereinigte Altkurse (z. B. NVDA 2017: 2,60 $) strecken: Der Bot rundet Limit und
        # Stop auf Cent. Damals stand der Kurs bei rund 100 $, das Runden war also harmlos. In Prozent ändert
        # die Streckung nichts. Maßstab ist nur der letzte Kurs VOR dem Lauf, nie ein späterer.
        T.strecken = strecken and sym not in (self.fx, self.index)
        T.faktor = 1.0
        if T.strecken:
            vorher = np.flatnonzero(a[:, 0] < ab)
            T.faktor = _stufe(float(a[vorher[-1], 4] if len(vorher) else a[0, 1]))
        T.roh = a[:, 1:6].copy()
        T.mult = np.full(len(a), T.faktor)
        T.werte = T.roh.copy()
        T.werte[:, :4] *= T.faktor
        return T

    # -- Verlauf eines Tages ----------------------------------------------
    def _rng(self, sym: str, tag: int, zweck: str = ""):
        return np.random.default_rng(zlib.crc32(f"{self.startwert}|{sym}|{tag}|{zweck}".encode()))

    def verlauf(self, sym: str, k: int) -> Tagesverlauf:
        """Verlauf der k-ten Kerze des Titels."""
        tag = self.titel[sym].tage[k]
        v = self._umbau.get((sym, tag)) or self._cache.get((sym, tag))
        if v is None:
            v = self._verlauf_neu(sym, k)
            if len(self._cache) > 800:
                for key in list(self._cache)[:400]:
                    del self._cache[key]
            self._cache[(sym, tag)] = v
        return v

    def _verlauf_neu(self, sym: str, k: int) -> Tagesverlauf:
        T = self.titel[sym]
        tag = T.tage[k]
        o, h, l, c = (float(x) for x in T.roh[k, :4])
        auf, zu = T.auf[k], T.zu[k]
        n = int(round((zu - auf) / BALKEN_S))
        for quelle, echt in ((self._aus_5m, "5m"), (self._aus_1h, "1h")):
            punkte = quelle(sym, tag, auf, n)
            # Mehr als 1 % außerhalb der Tageskerze: Aktiensplit noch nicht eingerechnet oder eine Fehlspitze
            if punkte is not None and punkte.max() <= 1.01 * h and punkte.min() >= 0.99 * l:
                return Tagesverlauf(auf, angleichen(punkte, o, h, l, c) * T.mult[k], echt)
        return Tagesverlauf(auf, erzeuge_verlauf(o, h, l, c, n, self._rng(sym, tag), xetra=T.xetra) * T.mult[k], "erzeugt")

    def _aus_5m(self, sym, tag, auf, n) -> Optional[np.ndarray]:
        z = (self._fuenf.get(sym) or {}).get(tag)
        # Im ETF wird an Xetra nicht in jeder Kerze gehandelt, auch nicht immer in der ersten: Dort reichen drei Viertel.
        genug, spaetestens = (0.75 * n, 2) if self.titel[sym].xetra else (0.9 * n, 0)
        if z is None or len(z) < genug:
            return None
        platz = np.rint((z[:, 0] - auf) / BALKEN_S).astype(int)
        gut = (platz >= 0) & (platz < n)
        z, platz = z[gut], platz[gut]
        if len(z) < genug or platz[0] > spaetestens:
            return None
        k = np.full((n, 4), np.nan)
        k[platz] = z[:, 1:5]
        k[:platz[0]] = z[0, 1]                                 # vor dem ersten Handel: Kurs steht auf der Eröffnung
        for i in np.flatnonzero(np.isnan(k[:, 0])):           # fehlende Kerze: Kurs bleibt stehen (an halben Tagen die letzten zwei)
            k[i] = k[i - 1, 3]
        return verlauf_aus_kerzen(k)

    def _aus_1h(self, sym, tag, auf, n) -> Optional[np.ndarray]:
        z = (self._stunden.get(sym) or {}).get(tag)
        soll = math.ceil(n / 12)
        if z is None or len(z) != soll or abs(z[0, 0] - auf) > 1:
            return None
        teile = []
        for i in range(soll):
            o, h, l, c = z[i, 1:5]
            teile.append(erzeuge_verlauf(o, max(o, h, l, c), min(o, h, l, c), c, min(12, n - 12 * i),
                                         self._rng(sym, tag, f"h{i}"), ab=12 * i, n_tag=n, xetra=self.titel[sym].xetra))
        return np.concatenate(teile)

    # -- Kurs zu einem Zeitpunkt ------------------------------------------
    def kurs(self, sym: str, t: float) -> float:
        """Mittelkurs. Außerhalb der Handelszeit der letzte Kurs davor."""
        s = self._strecke.get(sym)
        if s is None or not (s[0] <= t < s[1]):
            s = self._finde_strecke(sym, t)
            self._strecke[sym] = s
        return s[2] + (t - s[0]) * s[3] if s[3] else s[2]

    def _finde_strecke(self, sym: str, t: float) -> tuple[float, float, float, float]:
        T = self.titel[sym]
        k = bisect_right(T.auf, t) - 1
        if k < 0:
            return -1e18, T.auf[0], float(T.werte[0, 0]), 0.0
        v = self.verlauf(sym, k)
        if t < T.zu[k]:
            a, b, p, s = v.strecke(t)
            return a, min(b, T.zu[k]), p, s
        bis = T.auf[k + 1] if k + 1 < len(T.auf) else 1e18
        return T.zu[k], bis, v.preise[-1], 0.0

    def bekannt(self, sym: str, t: float) -> bool:
        T = self.titel.get(sym)
        return T is not None and T.auf[0] <= t

    def offen(self, sym: str, t: float) -> bool:
        T = self.titel[sym]
        k = bisect_right(T.auf, t) - 1
        return k >= 0 and t < T.zu[k]

    def naechster_handel(self, sym: str, t: float) -> Optional[float]:
        """t, wenn gerade gehandelt wird, sonst die nächste Eröffnung dieses Titels (None: keine mehr im Archiv)."""
        T = self.titel[sym]
        k = bisect_right(T.zu, t)
        if k >= len(T.auf):
            return None
        return max(t, T.auf[k])

    def sitzungen(self, sym: str, a: float, b: float):
        """Alle Handelszeiten in [a, b] als (k, Eröffnung, von, bis)."""
        T = self.titel[sym]
        k = bisect_right(T.zu, a)
        while k < len(T.auf) and T.auf[k] <= b:
            yield k, T.auf[k], max(a, T.auf[k]), min(b, T.zu[k])
            k += 1

    def eurusd(self, t: float) -> float:
        """USD je 1 EUR."""
        return self.kurs(self.fx, t) if self.fx in self.titel else 1.0

    # -- Eingriffe während des Laufs --------------------------------------
    def schock(self, sym: str, ts: float, faktor: float) -> None:
        """Ab `ts` stehen alle Kurse dieses Titels bei Kurs * faktor (Kurslücke oder Absturz).
        Verändert nur die Zukunft; der Bot kann davon vorher nichts sehen."""
        T = self.titel[sym]
        k = bisect_right(T.auf, ts)
        T.mult[k:] *= faktor
        T.werte[k:, :4] = T.roh[k:, :4] * T.mult[k:, None]
        if k > 0 and ts < T.zu[k - 1]:                         # mitten in der Sitzung: Verlauf umbauen
            v = self.verlauf(sym, k - 1)
            i = bisect_right(v.zeiten, ts)
            p = v.preis(ts)
            neu = Tagesverlauf(v.t0, np.zeros((v.n, 4)), v.echt)
            neu.zeiten = v.zeiten[:i] + [ts, ts + 1.0] + [max(z, ts + 1.001) for z in v.zeiten[i:]]
            neu.preise = v.preise[:i] + [p, p * faktor] + [x * faktor for x in v.preise[i:]]
            self._umbau[(sym, T.tage[k - 1])] = neu
            T.werte[k - 1, :4] = [neu.preise[0], max(neu.preise), min(neu.preise), neu.preise[-1]]
        self._vergiss(sym, T.tage[k] if k < len(T.tage) else 10 ** 9)

    def split(self, sym: str, verhaeltnis: float) -> None:
        """Aktiensplit jetzt (Börse geschlossen): aus 1 Aktie werden `verhaeltnis`, der Kurs teilt sich.
        Yahoo rechnet auch die Vergangenheit um, deshalb ändern sich alle Kerzen dieses Titels."""
        T = self.titel[sym]
        T.mult /= verhaeltnis
        T.werte[:, :4] /= verhaeltnis
        for key, v in self._umbau.items():
            if key[0] == sym:
                v.preise = [p / verhaeltnis for p in v.preise]
        self._vergiss(sym, 0)

    def boerse_zu(self, sym: str, tag: int) -> None:
        """Die Börse dieses Titels bleibt an diesem Tag überraschend geschlossen: kein Handel, keine Kerzen. Offene Orders warten."""
        T = self.titel[sym]
        k = T.tage.index(tag)
        for liste in (T.tage, T.auf, T.zu):
            del liste[k]
        T.roh, T.mult, T.werte = (np.delete(a, k, axis=0) for a in (T.roh, T.mult, T.werte))
        T.idx = T.idx.delete(k)
        self.kalender_von(sym).streiche(tag)
        self._vergiss(sym, 0)

    def neu_strecken(self, sym: str) -> bool:
        """Ist der gestreckte Kurs inzwischen sehr klein oder sehr groß? Dann neuer Faktor nach dem letzten Kurs.
        Wirkt wie ein Aktiensplit, deshalb nur aufrufen, wenn der Titel weder Position noch Order hat."""
        T = self.titel[sym]
        k = bisect_right(T.zu, self.uhr.jetzt) - 1
        if not T.strecken or k < 0:
            return False
        kurs = float(T.werte[k, 3])
        if kurs >= 15.0 and (kurs <= 400.0 or T.faktor == 1.0):
            return False
        neu = _stufe(kurs / T.faktor)
        if neu == T.faktor:
            return False
        self.split(sym, T.faktor / neu)
        T.faktor = neu
        return True

    def _vergiss(self, sym: str, ab_tag: int) -> None:
        for key in [x for x in self._cache if x[0] == sym and x[1] >= ab_tag]:
            del self._cache[key]
        self._strecke.pop(sym, None)

    def nach_einstieg(self, sym: str, ts: float) -> None:
        """Vorsichtiger Modus: Nach einem Kauf kommt am selben Tag zuerst das Tagestief, dann das Hoch, dann der
        Schluss. So wird kein Gewinn gezählt, der nur an der günstigen Reihenfolge liegt. Echte 5-Minuten-Tage
        bleiben, wie sie sind. Die Tageskerze bleibt dabei exakt gleich."""
        if not self.vorsichtig or sym not in self.titel:
            return
        T = self.titel[sym]
        k = bisect_right(T.auf, ts) - 1
        if k < 0 or ts >= T.zu[k]:
            return
        v = self.verlauf(sym, k)
        if v.echt == "5m":
            return
        b = int((ts - v.t0) // BALKEN_S) + 1                    # ab der nächsten 5-Minuten-Kerze
        rest = v.n - b
        if rest < 2 or len(v.preise) != 4 * v.n:
            return
        _, h, l, c = (float(x) for x in T.werte[k, :4])
        p0 = v.preise[4 * b - 1]
        hoch = h if max(v.preise[:4 * b]) < h - 1e-9 else max(p0, c)
        neu = erzeuge_verlauf(p0, max(hoch, p0, c), l, c, rest, self._rng(sym, T.tage[k], "vorsichtig"), zuerst="tief",
                              ab=b, n_tag=v.n, xetra=T.xetra)
        punkte = np.concatenate([np.array(v.preise[:4 * b]).reshape(b, 4), neu])
        self._umbau[(sym, T.tage[k])] = Tagesverlauf(v.t0, punkte, "vorsichtig")
        self._strecke.pop(sym, None)

    # -- Kursabruf wie Yahoo ----------------------------------------------
    def tageskerzen(self, sym: str, zeitraum: str) -> pd.DataFrame:
        T = self._bekannter_titel(sym)
        t = self.uhr.jetzt - self.verzug(sym)
        k = bisect_right(T.zu, t)                              # so viele Tage sind abgeschlossen
        laufend = k < len(T.auf) and T.auf[k] <= t
        ende = k + (1 if laufend else 0)
        heute = dt.datetime.fromtimestamp(self.uhr.jetzt, T.tz).date()
        if zeitraum.endswith("mo"):
            i0 = bisect_left(T.tage, (heute - dt.timedelta(days=30 * int(zeitraum[:-2]))).toordinal())
        elif zeitraum.endswith("y"):
            i0 = bisect_left(T.tage, (pd.Timestamp(heute) - pd.DateOffset(years=int(zeitraum[:-1]))).date().toordinal())
        else:
            i0 = max(0, ende - int(zeitraum[:-1]))
        if ende <= i0:
            raise self.Fehler(f"Keine Kursdaten für {sym} erhalten (Symbol/Timeframe prüfen).")
        w = T.werte[i0:ende].copy()
        if laufend:                                            # nur der bisherige Verlauf, nie die fertige Kerze
            w[-1, :4] = self.verlauf(sym, k).bisher(t)
            # Volumen: Anteil am fertigen Tagesvolumen, also ein kleiner Blick in die Zukunft. Der Swing-Modus liest es nicht.
            w[-1, 4] = float(int(T.werte[k, 4] * (t - T.auf[k]) / (T.zu[k] - T.auf[k])))
        return pd.DataFrame(w, index=T.idx[i0:ende], columns=SPALTEN)

    def notenbankkurse(self, name: str) -> pd.DataFrame:
        """Schlusskurse, wie sie der Bot von der US-Notenbank bekommt: dieselben Tage und Zahlen wie bei Yahoo, Index ohne Zeitzone, sonst nichts
        (open, high und low wiederholen den Schluss, Volumen 0). Der Schluss von gestern steht dort erst um 5:40 Uhr."""
        T = self._bekannter_titel(NOTENBANK[name])
        jetzt = dt.datetime.fromtimestamp(self.uhr.jetzt, BERLIN)
        k = bisect_left(T.tage, (jetzt - NOTENBANK_UM).date().toordinal())
        i0 = bisect_left(T.tage, (jetzt.date() - dt.timedelta(days=NOTENBANK_TAGE)).toordinal())
        if k <= i0:
            raise self.Fehler(f"US-Notenbank: Reihe {name} ist leer")
        w = np.column_stack([T.werte[i0:k, 3]] * 4 + [np.zeros(k - i0)])
        return pd.DataFrame(w, index=pd.DatetimeIndex([dt.date.fromordinal(t) for t in T.tage[i0:k]]), columns=SPALTEN)

    def minutenkerzen(self, sym: str, zeitraum: str = "1d") -> pd.DataFrame:
        """5-Minuten-Kerzen der letzten Sitzung(en), die laufende Kerze mit dem bisherigen Verlauf."""
        T = self._bekannter_titel(sym)
        t = self.uhr.jetzt - self.verzug(sym)
        k = bisect_right(T.auf, t) - 1
        if k < 0:
            raise self.Fehler(f"Keine Kursdaten für {sym} erhalten (Symbol/Timeframe prüfen).")
        teile = []
        for j in range(max(0, k - int(zeitraum[:-1]) + 1), k + 1):
            v = self.verlauf(sym, j)
            m = int((t - v.t0) // BALKEN_S)                    # Nummer der laufenden Kerze
            voll = np.empty((min(m + 1, v.n), 5))
            voll[:, :4] = v.balken()[:len(voll)]
            voll[:, 4] = T.werte[j, 4] / v.n                   # wie oben: aus dem fertigen Tag, für Swing ohne Bedeutung
            if m < v.n:                                        # laufende Kerze: nur was bisher bekannt ist
                voll[-1, :4] = v.bisher(t, v.t0 + BALKEN_S * m)
            teile.append(pd.DataFrame(voll, columns=SPALTEN, index=v.index(T.tz_name)[:len(voll)]))
        return teile[0] if len(teile) == 1 else pd.concat(teile)

    def _bekannter_titel(self, sym: str) -> _Titel:
        T = self.titel.get(sym)
        if T is None:
            raise self.Fehler(f"Keine Kursdaten für {sym} erhalten (Symbol/Timeframe prüfen).")
        return T

    # Diese drei Funktionen treten an die Stelle der gleichnamigen in app/market_data.py
    def fetch_candles(self, symbol: str, timeframe: str, lookback_period: Optional[str] = None,
                      timeout_seconds: int = 20) -> pd.DataFrame:
        self.abrufe += 1
        art = self.stoerung(symbol, timeframe) if self.stoerung else None
        if art == "haengt":
            self.uhr.sleep(timeout_seconds)
            raise self.Fehler(f"Kursabruf für {symbol} hat länger als {timeout_seconds}s gedauert und wurde abgebrochen.")
        self.uhr.sleep(self.dauer_s)
        if art == "leer":
            raise self.Fehler(f"Keine Kursdaten für {symbol} erhalten (Symbol/Timeframe prüfen).")
        if timeframe == "1d":
            df = self.notenbankkurse(symbol) if symbol in NOTENBANK else self.tageskerzen(symbol, lookback_period or "2y")
            if art == "veraltet" and len(df) > 2:              # Yahoo hat den letzten Tag noch nicht eingetragen
                df = df.iloc[:-1]
            if self.fehlt.get(symbol):
                df = df[[t.date() not in self.fehlt[symbol] for t in df.index]]
            if self.falsch.get(symbol):
                df = df.copy()
                df["close"] *= [self.falsch[symbol].get(t.date(), 1.0) for t in df.index]
            letzter = df.index[-1]
            if self.unsinn.get(symbol):
                df = self._mit_unsinn(df, self.unsinn[symbol])
                letzter = df["close"].last_valid_index()
            self.geliefert[symbol] = (self.uhr.jetzt, letzter.date())
        elif timeframe == "5m":
            df = self.minutenkerzen(symbol, lookback_period or "1d")
            if symbol in self.schief:
                df[SPALTEN[:4]] *= self.schief[symbol]
        else:
            raise self.Fehler(f"Nicht unterstützter Timeframe im Replay: {timeframe}")
        if df.index[-1].timestamp() > self.uhr.jetzt:
            raise AssertionError(f"Zukunftsblick: {symbol} {timeframe} {df.index[-1]} liegt nach {self.uhr.datum()}")
        return df

    @staticmethod
    def _mit_unsinn(df: pd.DataFrame, tage: dict[dt.date, str]) -> pd.DataFrame:
        df, spalte = df.copy(), df.columns.get_loc("close")
        for i in range(1, len(df)):
            if (art := tage.get(df.index[i].date())) is not None:
                df.iat[i, spalte] = UNSINN[art](float(df.iat[i, spalte]), float(df.iat[i - 1, spalte]))
        return df

    def ohne_schluss(self, sym: str) -> set[dt.date]:
        """Tage, für die der Kursabruf gerade keinen Schlusskurs zeigt."""
        return self.fehlt.get(sym, set()) | {t for t, art in self.unsinn.get(sym, {}).items() if art == "leer"}

    def fetch_next_earnings(self, symbol: str, timeout_seconds: int = 20):
        """Archiv enthält keine Quartalszahlen-Termine: unbekannt, außer ein künstlicher Kalender ist gesetzt."""
        self.uhr.sleep(self.dauer_s)
        if self.stoerung and self.stoerung(symbol, "termine"):
            raise self.Fehler(f"Earnings-Termin fuer {symbol} nicht ladbar (Störung)")
        if self.quartalszahlen is None:
            return None
        return self.quartalszahlen(symbol, dt.datetime.fromtimestamp(self.uhr.jetzt, NY).date())

    def fetch_twelvedata_quote(self, symbol: str, api_key: str, timeout_seconds: int = 10) -> tuple[float, float]:
        self.uhr.sleep(0.5)
        if self.stoerung and self.stoerung(symbol, "twelvedata"):
            raise self.Fehler(f"Twelve-Data-Abruf fuer {symbol} fehlgeschlagen (Störung)")
        T = self._bekannter_titel(symbol)
        k = bisect_right(T.auf, self.uhr.jetzt) - 1
        if k < 0:
            raise self.Fehler(f"Twelve Data lieferte keinen Kurs fuer {symbol}")
        letzter = min(self.uhr.jetzt - 1.0, T.zu[k])
        return self.kurs(symbol, self.uhr.jetzt), max(0.0, (self.uhr.jetzt - letzter) / 60.0)
