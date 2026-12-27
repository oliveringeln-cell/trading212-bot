"""Mutieren: Taktiken verändern, kreuzen und die besten weiterzüchten.

Ein `raum` legt fest, welche Bausteine und Zahlen erlaubt sind:
  {"trend": {"laengen": [(50, 100, 150), (50, 150, 200)], "band": [0, 1, 2]}, "schwelle": {"punkte": [5, 10, 20]}}
Jede Liste ist eine Leiter. Ein Schritt = ein Platz höher oder tiefer auf der Leiter.
`Frei(leiter, von, bis)` steht für eine freie Auswahl von Zahlen aus der Leiter (z. B. ein bis vier Durchschnittslängen).
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass

import numpy as np

from sim.suche.bausteine import BAUSTEINE, schluessel


@dataclass(frozen=True)
class Frei:
    leiter: tuple
    von: int = 1
    bis: int = 4


# ---------------------------------------------------------------------------
def raster(raum: dict) -> list[dict]:
    """Alle Kombinationen eines Raums ohne freie Leitern. Jeder Baustein ist dabei."""
    felder = [(b, p, werte) for b, ps in raum.items() for p, werte in ps.items()]
    out = []
    for kombi in itertools.product(*[w for *_, w in felder]):
        t = {b: {} for b in raum}
        for (b, p, _), w in zip(felder, kombi):
            t[b][p] = w
        out.append(t)
    return out


def _mit(taktik: dict, b: str, p: str, w) -> dict:
    neu = {k: dict(v) for k, v in taktik.items()}
    neu[b][p] = w
    return neu


def _schritte(wert, leiter) -> list:
    """Werte einen Schritt neben `wert`."""
    if isinstance(leiter, Frei):
        out = []
        for i, x in enumerate(wert):
            j = leiter.leiter.index(x)
            for d in (-1, 1):
                if 0 <= j + d < len(leiter.leiter) and leiter.leiter[j + d] not in wert:
                    out.append(tuple(sorted(wert[:i] + (leiter.leiter[j + d],) + wert[i + 1:])))
        return out
    i = list(leiter).index(wert)
    return [leiter[j] for j in (i - 1, i + 1) if 0 <= j < len(leiter)]


def nachbarn(taktik: dict, raum: dict) -> list[dict]:
    """Jede Zahl einen Schritt höher und tiefer, alles andere bleibt."""
    out, da = [], set()
    for b, ps in taktik.items():
        for p, w in ps.items():
            if p in raum.get(b, {}):
                for neu in _schritte(w, raum[b][p]):
                    t = _mit(taktik, b, p, neu)
                    if schluessel(t) not in da:
                        da.add(schluessel(t))
                        out.append(t)
    return out


# ---------------------------------------------------------------------------
def _zufallswert(rng, leiter):
    if isinstance(leiter, Frei):
        n = int(rng.integers(leiter.von, leiter.bis + 1))
        return tuple(sorted(int(x) for x in rng.choice(leiter.leiter, size=n, replace=False)))
    return leiter[int(rng.integers(len(leiter)))]


def _neuer_baustein(rng, raum, b):
    return {p: _zufallswert(rng, w) for p, w in raum[b].items()}


def _kerne(raum):
    return [b for b in raum if BAUSTEINE[b]["stufe"] == 1]


def ordne(t: dict) -> dict:
    """Feste Reihenfolge, damit gleiche Taktiken gleich aussehen."""
    return {b: t[b] for b in sorted(t, key=lambda b: (BAUSTEINE[b]["stufe"], b))}


def zufaellig(rng, raum: dict, pflicht=("schwelle",)) -> dict:
    kerne = _kerne(raum)
    t = {b: _neuer_baustein(rng, raum, b) for b in [kerne[int(rng.integers(len(kerne)))], *pflicht]}
    for b in raum:
        if b not in t:
            chance = 0.2 if b in kerne else 0.5
            if rng.random() < chance:
                t[b] = _neuer_baustein(rng, raum, b)
    return ordne(t)


def mutiere(rng, taktik: dict, raum: dict, pflicht=("schwelle",)) -> dict:
    """Eine zufällige Änderung: Schritt (60 %), Baustein tauschen, hinzufügen oder entfernen."""
    t = {b: dict(p) for b, p in taktik.items()}
    kerne = [b for b in t if BAUSTEINE[b]["stufe"] == 1]
    fehlt = [b for b in raum if b not in t]
    weg = [b for b in t if b not in pflicht and (b not in kerne or len(kerne) > 1)]
    wurf = rng.random()
    if wurf < 0.60 or not (fehlt or weg):
        felder = [(b, p) for b in t for p in t[b] if p in raum[b] and (isinstance(raum[b][p], Frei) or len(raum[b][p]) > 1)]
        b, p = felder[int(rng.integers(len(felder)))]
        L, w = raum[b][p], t[b][p]
        if isinstance(L, Frei) and rng.random() < 0.4:                 # Länge dazu oder weg
            rest = [x for x in L.leiter if x not in w]
            if rest and len(w) < L.bis and (len(w) <= L.von or rng.random() < 0.5):
                t[b][p] = tuple(sorted(w + (rest[int(rng.integers(len(rest)))],)))
            elif len(w) > L.von:
                i = int(rng.integers(len(w)))
                t[b][p] = w[:i] + w[i + 1:]
        else:
            s = _schritte(w, L)
            if s:
                t[b][p] = s[int(rng.integers(len(s)))]
    elif wurf < 0.75 and fehlt:                                         # tauschen (gleiche Stufe) oder neu würfeln
        b = list(t)[int(rng.integers(len(t)))]
        gleich = [x for x in fehlt if BAUSTEINE[x]["stufe"] == BAUSTEINE[b]["stufe"]]
        if gleich and b not in pflicht:
            del t[b]
            b = gleich[int(rng.integers(len(gleich)))]
        t[b] = _neuer_baustein(rng, raum, b)
    elif wurf < 0.88 and fehlt:
        b = fehlt[int(rng.integers(len(fehlt)))]
        t[b] = _neuer_baustein(rng, raum, b)
    elif weg:
        del t[weg[int(rng.integers(len(weg)))]]
    return ordne(t)


def kreuze(rng, a: dict, b: dict, pflicht=("schwelle",)) -> dict:
    """Jeder Baustein kommt zufällig von einem der beiden Eltern (oder fehlt, wenn er dort fehlt)."""
    t = {}
    for name in dict.fromkeys([*a, *b]):
        quelle = a if rng.random() < 0.5 else b
        if name in quelle:
            t[name] = dict(quelle[name])
    if not any(BAUSTEINE[x]["stufe"] == 1 for x in t):
        k = next(x for x in a if BAUSTEINE[x]["stufe"] == 1)
        t[k] = dict(a[k])
    for name in pflicht:
        if name not in t:
            t[name] = dict(a[name])
    return ordne(t)


# ---------------------------------------------------------------------------
def evolution(raum: dict, stand, rng, start: list[dict], groesse: int = 60, generationen: int = 25, eltern: int = 30,
              pflicht=("schwelle",), melde=None):
    """Zucht auf „Lernen“. Rechnet genau groesse x generationen verschiedene Taktiken.

    Je Generation: 60 % Mutation (ein bis zwei Änderungen), 25 % Kreuzung, 15 % ganz neu. Eltern = die besten 30 bisher.
    Gibt (Taktiken, Zellwerte) aller gerechneten zurück."""
    alle, Z, bekannt = [], [], set()

    def nimm(t, neu):
        s = schluessel(t)
        if s not in bekannt:
            bekannt.add(s)
            neu.append(t)

    neu: list[dict] = []
    for t in start:
        nimm(ordne(t), neu)
    while len(neu) < groesse:
        nimm(zufaellig(rng, raum, pflicht), neu)
    for g in range(generationen):
        Z.append(stand.zellwerte(neu))
        alle += neu
        if g == generationen - 1:
            break
        w = stand.wert(np.concatenate(Z), alle)
        rang = np.argsort(-w, kind="stable")[:eltern]
        if melde:
            melde(g, float(w[rang[0]]), alle[rang[0]])
        neu = []
        while len(neu) < groesse:
            # bessere Eltern kommen häufiger dran
            i, j = (rang[int(min(rng.integers(len(rang)), rng.integers(len(rang))))] for _ in range(2))
            x = rng.random()
            if x < 0.60:
                k = mutiere(rng, alle[i], raum, pflicht)
                if rng.random() < 0.4:
                    k = mutiere(rng, k, raum, pflicht)
            elif x < 0.85:
                k = kreuze(rng, alle[i], alle[j], pflicht)
                if rng.random() < 0.5:
                    k = mutiere(rng, k, raum, pflicht)
            else:
                k = zufaellig(rng, raum, pflicht)
            nimm(k, neu)
    return alle, np.concatenate(Z)
