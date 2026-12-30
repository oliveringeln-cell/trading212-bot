"""Zukunftsblick-Test: Schaut eine Taktik heimlich in die Zukunft?

Alle Reihen werden an einem Stichtag physisch abgeschnitten, die Welten daraus neu gebaut und die Gewichte neu gerechnet.
Bis zum Stichtag müssen sie auf den letzten Bit genau dieselben sein wie mit den vollen Daten. Läuft automatisch für jede
Taktik, die eine Suche ausrechnet (suche.py), und noch einmal für jeden Kandidaten auf den Handels-ETFs.
"""
from __future__ import annotations

import numpy as np

from sim.suche.bausteine import gewichte, kurz
from sim.suche.daten import datum, tag

STICHTAGE = ("1987-10-19", "2002-07-24", "2011-08-08", "2016-02-11")


def gleiche_gewichte(W_voll, tage_voll, W_kurz, tage_kurz, bis: int) -> bool:
    """Vergleich auf den gemeinsamen Tagen bis zum Stichtag. Am Ende der gekürzten Welt können ein paar Tage zu viel
    stehen: Ob eine Börse an einem Tag nur geschlossen hatte, sieht man erst am nächsten Kurs."""
    _, i, j = np.intersect1d(tage_voll, tage_kurz, return_indices=True)
    ok = tage_voll[i] <= bis
    return np.array_equal(W_voll[i[ok]], W_kurz[j[ok]], equal_nan=True)


def pruefe(taktiken: list[dict], bau, R: dict, stichtage=STICHTAGE, hoechstens: int = 5) -> list[str]:
    """bau: Funktion Reihen -> Liste von Körben. Gibt die gefundenen Fehler zurück (leer = in Ordnung)."""
    fehler = []
    voll = bau(R)
    for s in stichtage:
        t = tag(s)
        # Anlagen, die es am Stichtag noch nicht gab, behalten nur ihren ersten Tag (er liegt nach dem Stichtag)
        for a, b in zip(voll, bau({n: r.bis(max(t, int(r.tage[0]))) for n, r in R.items()})):
            if b.welt.T < 2 or b.welt.tage[0] > t:
                continue
            for x in taktiken:
                if not gleiche_gewichte(gewichte(x, a), a.welt.tage, gewichte(x, b), b.welt.tage, t):
                    fehler.append(f"{a.name}, Stichtag {datum(t).date()}: {kurz(x)}")
                    if len(fehler) >= hoechstens:
                        return fehler
    return fehler
