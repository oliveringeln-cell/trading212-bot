"""Bewertungsformel der Suche. VOR der ersten Rechnung festgelegt (2026-12-27), danach nicht mehr geändert.

Frage hinter der Zahl: „Wie viel Prozent pro Jahr bringt die Taktik mehr als jemand, der einfach hält, aber mit so viel
weniger Einsatz, dass er denselben größten Rücksetzer erlebt?“

1. Zelle = eine Marktgruppe in einem Zeitblock (Lernen: 5 Jahre von 1928–1932 bis 2008–2012, Prüfen: 2013–2016 und
   2017–2020). Blöcke mit weniger als 3 Jahren Daten fallen weg.
2. Mehrwert je Markt und Block, in %-Punkten pro Jahr:
       M = R_taktik - max(0, R_halten) x min(1, D_taktik / D_halten)
   R = Jahresrendite, D = größter Rücksetzer im Block. „Halten“ ist derselbe Markt, bei Körben alle Risiko-Anlagen des
   Korbs zu gleichen Teilen (jährlich angeglichen). Fällt der Markt, ist Bargeld der Vergleich (0 %).
   Damit gilt: immer halten = höchstens 0, nie investieren = 0. Nur echtes Können beim Ein- und Aussteigen ist positiv,
   bloß weniger Einsatz bringt nichts. M wird bei +-15 gekappt, damit kein einzelner Block alles entscheidet.
3. Märkte einer Gruppe werden gemittelt (USA, Europa, Asien, Korb in Euro, Korb in Dollar), damit fünf ähnliche
   europäische Indizes nicht fünffach zählen.
4. Wert einer Taktik = 1/2 x Mittel aller Zellen + 1/2 x unteres Viertel aller Zellen - 0,05 je frei wählbare Zahl.
5. Glatter Wert = Mittel aus der Taktik und allen direkten Nachbarn (jede Zahl einen Schritt höher und tiefer).
   Ausgewählt wird nach dem glatten Wert: Mitte eines breiten guten Bereichs, nicht die Spitze.
"""
from __future__ import annotations

import numpy as np

from sim.suche import rechner
from sim.suche.bausteine import gewichte, schwelle, zahlen
from sim.suche.daten import tag

LERNEN = [(j, j + 4) for j in range(1928, 2013, 5)]
PRUEFEN = [(2013, 2016), (2017, 2020)]
MIN_JAHRE = 3.0
KAPPE = 15.0
STRAFE = 0.05
STUECK = 60                      # so viele Taktiken gehen gleichzeitig durch den Rechner


def _abschnitte(welt, bloecke):
    """[(Blocknummer, erster Index, letzter Index, Jahre)] je Block mit genug Daten."""
    out = []
    for b, (j0, j1) in enumerate(bloecke):
        a = max(int(np.searchsorted(welt.tage, tag(f"{j0}-01-01"))), welt.start, 1)
        z = int(np.searchsorted(welt.tage, tag(f"{j1}-12-31"), side="right")) - 1
        if z > a:
            jahre = (welt.tage[z] - welt.tage[a - 1]) / 365.25
            if jahre >= MIN_JAHRE:
                out.append((b, a, z, jahre))
    return out


def rendite_und_ruecksetzer(E: np.ndarray, a: int, z: int, jahre: float):
    """E (T,V): Jahresrendite und größter Rücksetzer (positiv) im Abschnitt a..z, Start = Schluss vor a."""
    s = E[a - 1:z + 1]
    r = (s[-1] / s[0]) ** (1 / jahre) - 1
    d = 1 - (s / np.maximum.accumulate(s, axis=0)).min(axis=0)
    return r, d


def mehrwert(r_t, d_t, r_h, d_h):
    """Formel aus Punkt 2, in %-Punkten pro Jahr."""
    with np.errstate(invalid="ignore", divide="ignore"):
        anteil = np.where(d_h > 1e-9, np.minimum(1.0, d_t / np.maximum(d_h, 1e-9)), 1.0)
    return np.clip(100 * (r_t - np.maximum(0.0, r_h) * anteil), -KAPPE, KAPPE)


class Pruefstand:
    """Körbe samt Stapel und Vergleichsmaßstab, einmal gebaut und für viele Taktiken benutzt."""

    def __init__(self, koerbe: list, bloecke=None, kosten: float = rechner.KOSTEN):
        self.koerbe, self.kosten = koerbe, kosten
        self.bloecke = bloecke or (LERNEN + PRUEFEN)
        self.stapel = rechner.stapeln(koerbe)
        gruppen = list(dict.fromkeys(k.gruppe for k in koerbe))
        self.ab = {id(k): _abschnitte(k.welt, self.bloecke) for k in koerbe}
        paare = sorted({(b, gruppen.index(k.gruppe)) for k in koerbe for b, *_ in self.ab[id(k)]})
        self.zellen = [(gruppen[g], self.bloecke[b]) for b, g in paare]
        self.nr = {p: i for i, p in enumerate(paare)}
        self.gruppen = gruppen
        self.lernen = np.array([z[1][1] <= 2012 for z in self.zellen])
        self._halten()

    def _halten(self):
        self.h = {}
        for st in self.stapel:
            W = st.tafel(1)
            for a, k in enumerate(st.koerbe):
                st.eintragen(W, a, 0, rechner.halten_gewichte(k))
            E, _, _ = rechner.lauf(st.on, st.idt, W, 0.0, self.kosten)
            for a, k in enumerate(st.koerbe):
                e = E[st.ab[a]:, a]
                self.h[id(k)] = {b: rendite_und_ruecksetzer(e, i, z, j) for b, i, z, j in self.ab[id(k)]}

    def zellwerte(self, taktiken: list[dict]) -> np.ndarray:
        """Mehrwert je Taktik und Zelle (V, Zellen)."""
        return np.concatenate([self._stueck(taktiken[i:i + STUECK]) for i in range(0, len(taktiken), STUECK)]) \
            if taktiken else np.zeros((0, len(self.zellen)))

    def _stueck(self, taktiken):
        V = len(taktiken)
        summe, zahl = np.zeros((V, len(self.zellen))), np.zeros(len(self.zellen))
        h = np.array([schwelle(t) for t in taktiken])
        for st in self.stapel:
            W = st.tafel(V)
            for a, k in enumerate(st.koerbe):
                for v, t in enumerate(taktiken):
                    st.eintragen(W, a, v, gewichte(t, k))
            E, _, _ = rechner.lauf(st.on, st.idt, W, h, self.kosten)
            for a, k in enumerate(st.koerbe):
                g = self.gruppen.index(k.gruppe)
                e = E[st.ab[a]:, a]
                for b, i, z, j in self.ab[id(k)]:
                    r_h, d_h = self.h[id(k)][b]
                    r, d = rendite_und_ruecksetzer(e, i, z, j)
                    summe[:, self.nr[(b, g)]] += mehrwert(r, d, r_h, d_h)
                    zahl[self.nr[(b, g)]] += 1
        return summe / zahl

    def wert(self, Z: np.ndarray, taktiken: list[dict], nur_lernen: bool = True) -> np.ndarray:
        """Punkt 4: eine Zahl je Taktik. nur_lernen=False nimmt alle Zellen bis 2020."""
        z = Z[:, self.lernen] if nur_lernen else Z
        strafe = np.array([STRAFE * zahlen(t) for t in taktiken])
        return 0.5 * z.mean(1) + 0.5 * np.quantile(z, 0.25, axis=1) - strafe
