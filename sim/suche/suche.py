"""Ablauf einer Familie auf „Lernen“ und „Prüfen“: rechnen, glätten, auswählen.

Eine Familie ist eine kleine Datei in sim/suche/familien/ mit einer Variablen FAMILIE. Auswahlregel (vorab festgelegt):
  1. Alle Varianten auf „Lernen“ rechnen (Raster) oder züchten (mutation.evolution). Bewertung: wertung.py.
  2. Glatter Wert = Mittel aus der Variante und ihren direkten Nachbarn. Bei der Zucht werden dafür die 20 besten
     Varianten genommen und alle ihre Nachbarn nachgerechnet (zählen als Varianten mit).
  3. Die 20 Varianten mit dem höchsten glatten Wert auf „Lernen“ kommen in die Prüfung.
  4. Gates auf „Prüfen“ (2013–2020) mit den echten Euro-ETFs, siehe pruefung.py.
  5. Unter denen, die alle Gates bestehen, gewinnt der höchste glatte Wert über „Lernen“ und „Prüfen“ zusammen.
     Besteht keine, ist die Familie gescheitert und das Siegel bleibt zu.
Vergleichszahl für den Zufallsvergleich („Statistik“): der höchste glatte Wert über „Lernen“ und „Prüfen“ unter den 20.
In der Zufalls-Suche gibt es keine Gates, sie darf also immer ihren besten Fund nehmen. Das macht es dem echten
Kandidaten schwerer, nicht leichter.
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import numpy as np

from sim.suche import rechner
from sim.suche.bausteine import schluessel
from sim.suche.mutation import evolution, nachbarn, raster
from sim.suche.wertung import Pruefstand

TOP = 20
SAAT = 20261227


@dataclass
class Familie:
    name: str                       # Dateiname in sim/suche/familien/
    titel: str                      # wie im Suchprotokoll
    warum: str                      # warum es funktionieren sollte
    raeume: list                    # erlaubte Bausteine und Zahlen, siehe mutation.py (mehrere Räume = Vereinigung)
    welten: object                  # Funktion Reihen -> Liste von Körben, auf denen gelernt wird
    handel: object                  # Funktion Reihen -> Korb mit den echten Handels-ETFs (für Gates und Siegel)
    zucht: dict | None = None       # leer = Raster, sonst Einstellungen für mutation.evolution
    start: list = field(default_factory=list)
    mischung: bool = False          # Gate 1 zusätzlich gegen die feste Mischung der benutzten Anlagen
    halten_alle: bool = False       # Halten = alle Titel gleich gewichtet (Einzelaktien) statt des Kern-Marktes
    kosten: float = rechner.KOSTEN  # % je Rundreise
    min_trades: int = 30            # 100 bei Einzelaktien
    weitere: dict = field(default_factory=dict)   # Name -> Funktion Reihen -> Korb, nur für den Bericht
    quelle: object = None           # Funktion (Reihen, Art) -> Quelle der Zufallsmärkte, leer = zufall.Quelle (F, G, H: warner.py, J: branchen.py)
    wahl: object = None             # Funktion (Taktik, Reihen, Ziehungen) -> dritte Probe mit zufällig gewählten Branchen (nur J, K)
    vorstufe: object = None         # Funktion (Familie, Reihen) -> Familie, nur in Zufallsmärkten: erst Suche J, dann K mit deren Sieger (nur K)
    stand: object = None            # Funktion (Körbe, kosten) -> Prüfstand, leer = wertung.Pruefstand (nur J: gleiche Rechnung, andere Blöcke, schneller)

    def raum_von(self, taktik: dict) -> dict:
        """Der Raum, aus dem die Taktik stammt (für ihre Nachbarn)."""
        for r in self.raeume:
            if self.zucht or (set(r) == set(taktik) and all(_in(taktik[b][p], w) for b in r for p, w in r[b].items())):
                return r
        raise ValueError("Taktik gehört zu keinem Raum dieser Familie")

    def nachbarn(self, taktik: dict) -> list[dict]:
        return nachbarn(taktik, self.raum_von(taktik))


def _in(wert, leiter) -> bool:
    return wert in leiter


def lade_familie(name: str) -> Familie:
    return importlib.import_module(f"sim.suche.familien.{name}").FAMILIE


# ---------------------------------------------------------------------------
def durchlauf(f: Familie, R: dict, rng, melde=None) -> dict:
    """Eine komplette Suche. Läuft genauso auf echten Daten und auf Zufallsmärkten."""
    stand = (f.stand or Pruefstand)(f.welten(R), kosten=f.kosten)
    if f.zucht:
        alle, Z = evolution(f.raeume[0], stand, rng, f.start, melde=melde, **f.zucht)
        w = stand.wert(Z, alle)
        kandidaten = [alle[i] for i in np.argsort(-w, kind="stable")[:TOP]]
        da = {schluessel(t) for t in alle}
        neu = []
        for t in kandidaten:
            for n in f.nachbarn(t):
                if schluessel(n) not in da:
                    da.add(schluessel(n))
                    neu.append(n)
        if neu:
            alle, Z = alle + neu, np.concatenate([Z, stand.zellwerte(neu)])
    else:
        alle, da = [], set()
        for r in f.raeume:
            for t in raster(r):
                if schluessel(t) not in da:
                    da.add(schluessel(t))
                    alle.append(t)
        Z = stand.zellwerte(alle)
        kandidaten = alle
    nr = {schluessel(t): i for i, t in enumerate(alle)}
    lernen, gesamt = stand.wert(Z, alle), stand.wert(Z, alle, nur_lernen=False)
    kreis = [[nr[schluessel(t)]] + [nr[schluessel(n)] for n in f.nachbarn(t)] for t in kandidaten]
    glatt_l = np.array([lernen[k].mean() for k in kreis])
    glatt_g = np.array([gesamt[k].mean() for k in kreis])
    top = np.argsort(-glatt_l, kind="stable")[:TOP]
    bester = top[int(np.argmax(glatt_g[top]))]
    return dict(varianten=len(alle), statistik=float(glatt_g[bester]), bester_lernwert=float(glatt_l[top[0]]), bester=kandidaten[bester],
                top=[dict(taktik=kandidaten[i], glatt_lernen=float(glatt_l[i]), glatt_gesamt=float(glatt_g[i]),
                          lernen=float(lernen[nr[schluessel(kandidaten[i])]]), nachbarn=len(kreis[i]) - 1,
                          zellen=Z[nr[schluessel(kandidaten[i])]].tolist()) for i in top],
                alle=alle, lernen=lernen, gesamt=gesamt, zellen=stand.zellen, stand=stand)
