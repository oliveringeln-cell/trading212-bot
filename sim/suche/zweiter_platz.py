"""Rechner für Suche 8: Kandidat A mit halbem Einsatz, daneben ein fester Platz, dessen Soll sich jeden Tag ändern darf.

Der Rechner aus Suche 6 (standbein.py) kennt nur einen festen Anteil der zweiten Anlage. Hier hat sie eine eigene Regel. Sonst ist alles gleich, und bei
gleichbleibendem Soll kommt genau dasselbe heraus (tests/test_suche8.py).

Ablauf an jedem Handelstag, 9 Uhr an Xetra (jedes Soll kennt nur Kurse davor):
  1. Beide Positionen laufen vom letzten Schluss (17:30) bis 9 Uhr. Montags steckt darin das ganze Wochenende.
  2. A handelt wie immer: ab 10 Punkten Abstand mal Einsatz, bei Soll 0 wird alles verkauft.
  3. Der Platz handelt nach derselben Logik: Soll = Platz mal Soll der Regel, gehandelt wird ab einem Zehntel des Platzes, bei Soll 0 wird alles verkauft.
  4. Erst Verkäufe, dann Käufe. A hat Vorrang: Fehlt Geld, wird aus dem Platz verkauft. Nie über 100 %, kein Kredit.
  5. Beide Positionen laufen bis 17:30. Dort wird der Kontostand für den Rücksetzer abgelesen.
Freies Geld bringt 0 %, mit `mit_zins` den Geldmarktzins in Euro, dann auch beim Vergleichskonto.

Wichtigste Zahl wie in Suche 6: Ø Monat bei gleichem größten Rücksetzer. Das ganze Depot wird mit `lam` größer oder kleiner gestellt, bis der größte
Rücksetzer so groß ist wie bei A allein mit halbem Einsatz im selben Zeitraum. Reicht das Geld nicht, bleibt es bei 100 %.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from sim.suche import rechner
from sim.suche.standbein import KOSTEN_A, SCHWELLE_A, Strecke

KOSTEN = (KOSTEN_A, 0.3)                    # % je Rundreise: Nasdaq-ETF, Bitcoin-ETP


@dataclass(frozen=True)
class Platz:
    """platz: Anteil am Konto, der der zweiten Anlage höchstens zusteht. regel: welche Spalte des Solls gilt. schwelle: gehandelt wird ab diesem Teil des Platzes."""
    name: str
    platz: float
    regel: int = 0
    einsatz: float = 0.5
    schwelle: float = 0.10

    @property
    def lam_max(self) -> float:
        """Größte Vergrößerung ohne Kredit."""
        return 1.0 / (self.einsatz + self.platz)


@dataclass
class Wege:
    """Die zweite Anlage auf den Handelstagen einer Strecke, für N Märkte. Felder mit N = 1 gelten für alle."""
    on: np.ndarray               # (T,N) Schluss des letzten Handelstags bis 9 Uhr, in Euro
    idt: np.ndarray              # (T,N) 9 Uhr bis 17:30
    soll: np.ndarray             # (T,N,C) Anteil des Platzes, der investiert sein soll, für C Regeln

    @property
    def N(self) -> int:
        return max(self.on.shape[1], self.soll.shape[1])

    def tage(self, s) -> "Wege":
        return Wege(self.on[s], self.idt[s], self.soll[s])

    def maerkte(self, z) -> "Wege":
        def nimm(x):
            return x if x.shape[1] == 1 else x[:, z]
        return Wege(nimm(self.on), nimm(self.idt), nimm(self.soll))


NUR_A = Platz("A halb", 0.0)


def fest(on: np.ndarray, idt: np.ndarray) -> Wege:
    """Eine Anlage, die immer den ganzen Platz füllt."""
    return Wege(on[:, None], idt[:, None], np.ones((len(on), 1, 1)))


def rechne(st: Strecke, V: list[Platz], w: Wege | None = None, lam=1.0, kosten=KOSTEN, mit_zins: bool = False, soll: np.ndarray | None = None, stand_an=None, buch: bool = False) -> dict:
    """Viele Märkte mal viele Plätze auf einmal. lam: Zahl oder (N,V).

    Gibt monat und dd (in %), verkaeufe, umsatz_a und umsatz_zwei je Jahr, je (N,V). stand_an: Nummern der Tage, deren Kontostand mit zurückkommt (stand, (Tage,N,V)).
    Mit buch dazu je Handelstag (T,N,V): konto (17:30), konto9 (9 Uhr, vor dem Handel), zwei9 (zweite Anlage um 9 Uhr vor dem Handel), zwei_nach (nach dem Handel), zwei (17:30), eins_nach (Nasdaq nach dem Handel)."""
    N, C, T = 1 if w is None else w.N, len(V), st.T
    lam = np.broadcast_to(np.asarray(lam, float), (N, C))
    e, p, h = (np.array([getattr(x, n) for x in V], float) for n in ("einsatz", "platz", "schwelle"))
    regel = np.array([x.regel for x in V])
    a, c1, c2 = st.soll if soll is None else soll, kosten[0] / 200.0, kosten[1] / 200.0
    ea, s1, pl, s2 = e * lam, SCHWELLE_A * e * lam, p * lam, h * p * lam
    H, Z, bar = np.zeros((N, C)), np.zeros((N, C)), np.ones((N, C))
    hoch, dd = np.ones((N, C)), np.zeros((N, C))
    verk, u1, u2 = np.zeros((N, C), int), np.zeros((N, C)), np.zeros((N, C))
    blatt = {k: np.empty((T, N, C)) for k in ("konto", "konto9", "zwei9", "zwei_nach", "zwei", "eins_nach")} if buch else None
    merken, stand = frozenset(() if stand_an is None else (int(x) for x in stand_an)), []
    for t in range(T):
        H *= st.on[t]
        if mit_zins:
            bar *= st.zins[t, 1]
        if w is not None:
            Z *= w.on[t][:, None]
        G = bar + H + Z
        if buch:
            blatt["konto9"][t], blatt["zwei9"][t] = G, Z
        d1 = a[t] * ea * G - H
        d1 = np.where((np.abs(d1) > s1 * G) | ((a[t] == 0) & (H > 0)), d1, 0.0)
        ziel = np.zeros((N, C)) if w is None else pl * w.soll[t][:, regel]
        d2 = ziel * G - Z
        d2 = np.where((np.abs(d2) > s2 * G) | ((ziel == 0) & (Z > 0)), d2, 0.0)
        ab1, zu1, ab2, zu2 = np.minimum(d1, 0.0), np.maximum(d1, 0.0), np.minimum(d2, 0.0), np.maximum(d2, 0.0)
        bar = bar - ab1 * (1 - c1) - ab2 * (1 - c2)
        H += ab1
        Z += ab2
        mehr = np.minimum(np.maximum(zu1 * (1 + c1) - bar, 0.0) / (1 - c2), Z)               # A hat Vorrang: Fehlendes kommt aus dem Platz
        Z -= mehr
        bar += mehr * (1 - c2)
        zu1 = np.minimum(zu1, np.maximum(bar, 0.0) / (1 + c1))
        H += zu1
        bar -= zu1 * (1 + c1)
        zu2 = np.minimum(zu2, np.maximum(bar, 0.0) / (1 + c2))
        Z += zu2
        bar -= zu2 * (1 + c2)
        verk += (ab1 < -rechner.REST * G).astype(int) + (ab2 - mehr < -rechner.REST * G)
        u1 += (zu1 - ab1) / G
        u2 += (zu2 - ab2 + mehr) / G
        if buch:
            blatt["zwei_nach"][t], blatt["eins_nach"][t] = Z, H
        H *= st.idt[t]
        if w is not None:
            Z *= w.idt[t][:, None]
        E = bar + H + Z
        np.maximum(hoch, E, out=hoch)
        np.minimum(dd, E / hoch - 1, out=dd)
        if t in merken:
            stand.append(E)
        if buch:
            blatt["konto"][t], blatt["zwei"][t] = E, Z
    out = dict(monat=100 * (E ** (1 / (12 * st.jahre)) - 1), dd=100 * dd, verkaeufe=verk, umsatz_a=u1 / st.jahre / 2, umsatz_zwei=u2 / st.jahre / 2, lam=np.array(lam))
    if stand:
        out["stand"] = np.array(stand)
    return out | blatt if buch else out


def massstab(st: Strecke, **kw) -> dict:
    """A allein mit halbem Einsatz im selben Zeitraum: Ø Monat und größter Rücksetzer, an denen alles gemessen wird."""
    x = rechne(st, [NUR_A], **kw)
    return dict(monat=float(x["monat"][0, 0]), dd=float(x["dd"][0, 0]))


def gleicher_ruecksetzer(st: Strecke, V: list[Platz], w: Wege | None, ziel, runden: int = 14, genau: float = 0.01, **kw) -> dict:
    """Das ganze Depot so groß stellen, dass der größte Rücksetzer `ziel` (in %, negativ, Zahl oder (N,V)) erreicht, höchstens aber 100 % des Geldes.

    Der Rücksetzer wächst fast im Gleichschritt mit der Größe, mit kleinen Sprüngen, wenn an der Handelsschwelle ein Auftrag kippt. Gesucht wird deshalb zwischen
    einer erlaubten und einer zu großen Stellung. Genommen wird die größte gerechnete, die `ziel` nicht unterschreitet."""
    N, C = 1 if w is None else w.N, len(V)
    ziel, oben = np.broadcast_to(np.asarray(ziel, float), (N, C)), np.broadcast_to(np.array([x.lam_max for x in V]), (N, C))
    lam, tief, hoch = np.minimum(1.0, oben), np.zeros((N, C)), np.full((N, C), np.inf)
    out, fertig = {k: np.zeros((N, C)) for k in ("monat", "dd", "verkaeufe", "umsatz_a", "umsatz_zwei", "lam")}, np.zeros((N, C), bool)
    for _ in range(runden):
        z = np.flatnonzero(~fertig.all(1))
        x = rechne(st, V, None if w is None else w.maerkte(z), lam[z], **kw)
        gut = np.zeros((N, C), bool)
        gut[z] = x["dd"] >= ziel[z] - genau
        voll = np.array(ziel)
        voll[z] = x["dd"]
        besser = gut & ~fertig & (lam > out["lam"])
        for k in out:
            y = np.zeros((N, C))
            y[z] = x[k]
            out[k] = np.where(besser, y, out[k])
        offen = ~fertig
        tief, hoch = np.where(offen & gut, np.maximum(tief, lam), tief), np.where(offen & ~gut, np.minimum(hoch, lam), hoch)
        fertig = fertig | (gut & ((voll <= ziel + genau) | (lam >= oben))) | (hoch - tief < 0.001 * oben)
        if fertig.all():
            break
        neu = np.minimum(lam * ziel / np.minimum(voll, -1e-6), oben)
        lam = np.where(fertig, lam, np.where((neu > tief) & (neu < hoch), neu, (tief + np.minimum(hoch, oben)) / 2))
    return out


def vorsprung(st: Strecke, V: list[Platz], w: Wege, mass: dict | None = None, **kw) -> np.ndarray:
    """Ø Monat bei gleichem größten Rücksetzer minus Ø Monat von A mit halbem Einsatz, in Prozentpunkten pro Monat, (N,V)."""
    mass = massstab(st, **kw) if mass is None else mass
    return gleicher_ruecksetzer(st, V, w, mass["dd"], **kw)["monat"] - mass["monat"]


def spaeter(st: Strecke, w: Wege) -> tuple[Strecke, Wege]:
    """Alles einen Handelstag später ausgeführt."""
    def schieb(x):
        return np.concatenate([x[:1], x[:-1]])
    return replace(st, soll=schieb(st.soll)), Wege(w.on, w.idt, schieb(w.soll))


def zum_schluss(st: Strecke, w: Wege) -> tuple[Strecke, Wege]:
    """Dasselbe Soll, aber gehandelt wird erst um 17:30 desselben Tages."""
    return replace(st, on=st.on * st.idt, idt=np.ones(st.T)), Wege(np.multiply(w.on, w.idt), np.ones_like(w.idt), w.soll)
