"""Zufallsvergleich: dieselbe Suche auf Märkten, in denen es nichts zu finden gibt.

Zufallsmarkt (Block-Bootstrap, `mische`)
  - Die echte Zeit wird in Stücke von 4 Wochen zerlegt. Jedes Stück bekommt die Tagesbewegungen eines zufällig gezogenen
    anderen 4-Wochen-Stücks (gleiche Wochentage, ganze Handelstage mit Übernacht- und Tagesanteil).
  - Alle Märkte ziehen dasselbe Stück. So bleibt erhalten, was zusammen fällt und steigt.
  - Trends über mehr als vier Wochen, auf die alle unsere Regeln setzen, sind damit zerstört.
  - Schwankungs-Schübe bleiben: Jeder Tag wird auf die Schwankungs-Stärke gestreckt, die der Markt an diesem Datum
    wirklich hatte (Schätzung aus den 60 Tagen davor). 1929, 1987 und 2008 bleiben wilde Zeiten, nur die Richtung ist
    Zufall. „Weniger Einsatz, wenn es wild wird“ senkt also auch hier den Rücksetzer. Gefunden wird nur etwas, wenn
    Trends echt sind oder hohe Schwankung wirklich Verluste ankündigt.
  - Der Mittelwert jedes Marktes ist genau so hoch wie in seiner ganzen echten Geschichte (bis 2020). Halten lohnt sich
    im Zufallsmarkt also genauso.
  - Gezogen wird nur aus Zeiten, in denen es alle Märkte gab, die auch am Zielort da sind. Geldmarktzinsen bleiben echt.
Zusatzprobe (`ART["zusatzprobe"]`): Stücke von 12 Wochen, ohne Streckung. Sie lässt kurze Trends bis drei Monate stehen und
ist deshalb strenger als nötig. Sie wird nur berichtet.
Warum 4 Wochen: vorab an künstlichen Märkten geprüft (2026-12-27, vor jeder echten Rechnung). Fehlalarme ohne Trend bei
beiden Längen 0 bis 10 %. Ein eingebauter mäßiger Trend wird mit 4 Wochen in 60 bis 70 % der Fälle erkannt, mit 12 Wochen
nur in 30 bis 40 %.

p-Wert = Anteil der Zufalls-Suchen, deren bester Fund mindestens so gut ist wie der echte Kandidat:
  p = (1 + Zahl der mindestens so guten) / (1 + Zahl der Läufe). Bestanden bei p <= 5 %.
Strenger ab der vierten Familie (suchregeln.md, Schritt 4): p <= 1 % mit 4-Wochen-Stücken UND p <= 5 % in der Zusatzprobe mit
12-Wochen-Stücken, je mindestens 1.000 Suchen. Dort entscheiden also beide Vergleiche.
Familien mit Frühwarner (F, G, H, Suche 3) müssen zusätzlich die Verschiebe-Probe bestehen (p <= 5 %, 1.000 Suchen): Kurse echt,
Frühwarner echt, aber um Jahre gegeneinander verschoben. `vertauschung` (Zweijahres-Stücke vertauscht) wird nur berichtet.
Warum das nötig ist und wie die Zufallsmärkte dort entstehen: warner.py.
Familien, die unter mehreren Branchen auswählen (J, K, Suche 4), müssen zusätzlich die Probe `zufallswahl` bestehen (p <= 5 %, 1.000 Ziehungen):
dieselbe Regel an denselben Tagen mit demselben investierten Anteil, aber mit zufällig gewählten statt der stärksten Branchen. `lossuche` (die ganze
Suche mit Los statt Stärke) wird nur berichtet. Beides steht in branchen.py.
"""
from __future__ import annotations

import os

import numpy as np

from sim.suche.daten import SIEGEL_AB, Reihe, tag

ART = {"zufall": dict(block=28, schub=True), "zusatzprobe": dict(block=84, schub=False),      # block = Kalendertage
       "verschiebung": {}, "vertauschung": {}}                  # nur Familien mit Frühwarner
AUSWAHL_ART = ("zufallswahl", "lossuche")                       # nur Familien mit Auswahl unter Branchen (Suche 4)
NUMMER = {a: i for i, a in enumerate((*ART, *AUSWAHL_ART))}     # bestimmt den Zufall, neue Arten deshalb immer hinten anfügen
P_GRENZE = 0.05
ALTE_REGEL = ("trend_schwankung", "rotation", "evolution")      # vor dem 2026-12-27, 22:00 Uhr angemeldet
MIT_WARNER = ("marktbreite", "kreditklima", "angstkurve")       # Suche 3: zusätzlich die Verschiebe-Probe
MIT_AUSWAHL = ("branchen_rotation", "branchen_geteilt")         # Suche 4: zusätzlich zufällig gewählte Branchen
GEMISCHT = ("sp500", "nasdaq", "dax", "ftse", "nikkei", "hsi", "cac", "smi", "aex", "eur_je_usd", "gold", "anleihen")
LUECKEN = {"gold": ("1998-12-31", "2000-08-30")}


def regel(familie: str) -> dict:
    """Welche Vergleiche entscheiden? Art -> höchstes erlaubtes p und Mindestzahl der Suchen. Alle müssen bestanden sein."""
    if familie in ALTE_REGEL:
        return {"zufall": dict(p=P_GRENZE, suchen=0)}
    r = {"zufall": dict(p=0.01, suchen=1000), "zusatzprobe": dict(p=P_GRENZE, suchen=1000)}
    dritte = "verschiebung" if familie in MIT_WARNER else "zufallswahl" if familie in MIT_AUSWAHL else None
    return {**r, dritte: dict(p=P_GRENZE, suchen=1000)} if dritte else r


def urteil(familie: str, ergebnisse: dict) -> dict:
    """Art -> bestanden? ergebnisse: Art -> dict(p, n), fehlende Vergleiche gelten als nicht bestanden."""
    return {art: bool(art in ergebnisse and ergebnisse[art]["n"] >= g["suchen"] and ergebnisse[art]["p"] <= g["p"]) for art, g in regel(familie).items()}


class Quelle:
    """Echte Reihen, zerlegt in Tagesbewegungen (Logarithmus)."""

    def __init__(self, R: dict[str, Reihe], art: str = "zufall", namen=GEMISCHT):
        self.R, self.block, self.schub = R, ART[art]["block"], ART[art]["schub"]
        self.namen = [n for n in namen if n in R]
        self.ende = tag(SIEGEL_AB) - 1
        self.x = {}
        for n in self.namen:
            r = R[n]
            on, idt = np.zeros(len(r.tage)), np.log(r.close / r.handel)
            on[1:] = np.log(r.handel[1:] / r.close[:-1])
            div = np.log(r.div)
            ges = on + idt
            ges[0] = 0.0
            on[0] = idt[0] = div[0] = 0.0
            c1, c2 = np.cumsum(ges), np.cumsum(ges ** 2)
            s = np.full(len(ges), np.nan)
            m = 60
            s[m:] = np.sqrt(np.maximum((c2[m:] - c2[:-m]) / m - ((c1[m:] - c1[:-m]) / m) ** 2, 1e-12))
            s = np.concatenate([[np.nan], s[:-1]])                      # nur Vergangenheit
            s = np.where(np.isfinite(s), s, np.nanmedian(s))
            self.x[n] = dict(tage=r.tage, on=on, idt=idt, div=div, sigma=s, summe=np.cumsum(ges + div),
                             mittel=(ges + div)[1:].mean(), ab=int(r.tage[0]), start=float(r.close[0]))
        self.t0 = min(v["ab"] for v in self.x.values())
        self.t0 -= (self.t0 + 3) % 7                                    # Montag
        self.bloecke = np.arange(self.t0, self.ende + 1, self.block)
        self._ziele()

    def _luecke(self, n):
        return tuple(tag(d) for d in LUECKEN[n]) if n in LUECKEN else None

    def _ziele(self):
        """Je Zielblock: welche Reihen gibt es dort, und welche Startmontage kommen als Quelle in Frage?"""
        self.moeglich, self.muster = [], []
        merk, BLOCK = {}, self.block
        for T in self.bloecke:
            da = []
            for n in self.namen:
                l = self._luecke(n)
                if self.x[n]["ab"] <= T + BLOCK - 1 and not (l and l[0] <= T and T + BLOCK <= l[1]):
                    da.append(n)
            da = tuple(da)
            if da not in merk:
                a = max(self.x[n]["ab"] for n in da) + 1
                a += (self.t0 - a) % 7
                S = np.arange(a, self.ende - BLOCK + 2, 7)
                for n in da:
                    l = self._luecke(n)
                    if l:
                        S = S[(S + BLOCK <= l[0]) | (S >= l[1])]
                # Mittelwert der erlaubten Quelltage je Reihe
                mittel = {}
                for n in da:
                    v = self.x[n]
                    i, j = np.searchsorted(v["tage"], S), np.searchsorted(v["tage"], S + BLOCK)
                    s = np.concatenate([[0.0], v["summe"]])
                    mittel[n] = float((s[j] - s[i]).sum() / np.maximum((j - i).sum(), 1))
                merk[da] = (S, mittel)
            self.muster.append(da)
            self.moeglich.append(merk[da])

    def ziehe(self, rng) -> np.ndarray:
        """Je Zielblock der Montag, ab dem die Vorlage beginnt. Alle Reihen benutzen dieselbe Ziehung."""
        return np.array([S[int(rng.integers(len(S)))] for S, _ in self.moeglich])

    def weg(self, n: str, quelle: np.ndarray) -> tuple:
        """Reihe n auf die gezogenen Stücke umlegen: (Tage im Zufallsmarkt, Nummern der Vorlage-Tage, Ausgleich des Mittelwerts,
        Streckfaktor oder None, Nummer des Zielblocks)."""
        v = self.x[n]
        hier = np.array([i for i, da in enumerate(self.muster) if n in da])
        a = np.searchsorted(v["tage"], quelle[hier])
        b = np.searchsorted(v["tage"], quelle[hier] + self.block)
        idx = np.concatenate([np.arange(i, j) for i, j in zip(a, b)])
        wdh = b - a
        versatz = np.repeat(self.bloecke[hier] - quelle[hier], wdh)
        plus = np.repeat([v["mittel"] - self.moeglich[i][1][n] for i in hier], wdh)
        t = v["tage"][idx] + versatz
        gut = (t >= v["ab"]) & (t <= self.ende)
        l = self._luecke(n)
        if l:
            gut &= (t < l[0]) | (t >= l[1])
        t, idx, plus, f = t[gut], idx[gut], plus[gut], None
        if self.schub:
            i = np.clip(np.searchsorted(v["tage"], t, side="right") - 1, 0, len(v["tage"]) - 1)
            f = np.clip(v["sigma"][i] / v["sigma"][idx], 0.2, 5.0)
        return t, idx, plus, f, np.repeat(hier, wdh)[gut]

    def baue(self, n: str, weg: tuple) -> tuple[Reihe, float]:
        """Reihe aus dem umgelegten Weg. Dazu der Betrag, der jeden Tag für den genauen Mittelwert dazukommt."""
        v, (t, idx, plus, f, _) = self.x[n], weg
        on, idt, div = v["on"][idx], v["idt"][idx], v["div"][idx]
        if f is not None:
            on, idt = on * f, idt * f
        on = on + plus
        on[0] = idt[0] = div[0] = 0.0
        rest = v["mittel"] - (on + idt + div)[1:].mean()                 # ganze Reihe genau auf den echten Mittelwert
        on[1:] += rest
        lc = np.cumsum(on + idt)
        close = v["start"] * np.exp(lc)
        return Reihe(n, t, close * np.exp(-idt), close, np.exp(div)), rest

    def mische(self, rng) -> dict[str, Reihe]:
        """Ein Zufallsmarkt mit denselben Reihen, Kalenderzeiten und Startjahren wie der echte."""
        quelle, out = self.ziehe(rng), dict(self.R)
        for n in self.namen:
            out[n] = self.baue(n, self.weg(n, quelle))[0]
        return out


# ---------------------------------------------------------------------------
_Q: dict = {}


def _ein_lauf(auftrag):
    """Eine komplette Suche auf einem Zufallsmarkt (läuft in einem eigenen Prozess)."""
    familie, nummer, art = auftrag
    from sim.suche import daten, suche
    f = suche.lade_familie(familie)
    if (familie, art) not in _Q:
        _Q[familie, art] = (f.quelle or Quelle)(daten.reihen(), art)
    rng = np.random.default_rng([suche.SAAT, nummer, NUMMER[art]])
    X = _Q[familie, art].mische(rng)
    if f.vorstufe:                                              # K: Auch die Branchen-Regel aus J wird in diesem Zufallsmarkt neu gesucht
        f = f.vorstufe(f, X)
    e = suche.durchlauf(f, X, rng)
    return dict(nummer=nummer, statistik=e["statistik"], lernen=e["bester_lernwert"], varianten=e["varianten"], bester=e["bester"])


def laeufe(familie: str, n: int, art: str = "zufall", prozesse: int = 10, ab: int = 0, melde=print, sichern=None) -> list[dict]:
    """n Zufalls-Suchen mit den Nummern ab, ab + 1, ... Gleiche Nummer = gleicher Zufallsmarkt, auch nach einem Neustart.
    sichern(liste) wird nach jedem Zehntel mit allem gerufen, was bis dahin fertig ist."""
    from concurrent.futures import ProcessPoolExecutor
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")              # wird nicht gebraucht und kostet sonst je Prozess rund 0,7 GB
    out = []
    with ProcessPoolExecutor(min(int(prozesse), 20)) as ex:
        for i, r in enumerate(ex.map(_ein_lauf, [(familie, k, art) for k in range(ab, ab + n)], chunksize=1)):
            out.append(r)
            if (i + 1) % max(n // 10, 1) == 0:
                if sichern:
                    sichern(out)
                if melde:
                    melde(f"  {familie} {art}: {i + 1}/{n}")
    return out


def p_wert(echt: float, zufall: list[float]) -> float:
    z = np.asarray(zufall, float)
    return float((1 + (z >= echt).sum()) / (1 + len(z)))
