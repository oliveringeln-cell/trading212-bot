"""Familie K (Suche 4): ein Teil des Kontos läuft nach Kandidat A, der andere nach der in Familie J ausgewählten Branchen-Rotation.

Jeder Teil rechnet für sich, als wäre er ein eigenes Konto: A täglich mit 10 Punkten Handelsschwelle, die Branchen am ersten Handelstag des Monats mit
5 Punkten. An den Tagen, an denen ein Teil dort handeln würde, handelt das gemeinsame Konto dieselbe Anlage auf Anteil x Soll vom ganzen Konto. An
allen anderen Tagen bleibt sie liegen (leeres Feld in den Zielgewichten). Eine gemeinsame Schwelle für das ganze Konto wie bei Kandidat D ginge hier
nicht: Ein Branchen-Platz kann kleiner sein als 5 % vom Konto und würde dann nie gekauft.

Prüfwelten
  lang   Nasdaq und Branchen in Euro ab 1971, gewertet ab 1973. Branchen wie in branchen.py (French), Nasdaq wie in den Berichten zu A
  ETF    SXRV.DE und die Branchen-ETFs, für Gates und Siegel
Der US-Gesamtmarkt ist nur dabei, weil der Filter „markt“ ihn braucht. Gekauft wird er nie.

Zufallsmärkte: Nasdaq, Gesamtmarkt, Branchen und Dollarkurs aus denselben Stücken. Weil die Branchen-Regel selbst schon ausgesucht ist, läuft in jedem
Zufallsmarkt zuerst die ganze Suche J, dann K mit deren Sieger (`mit_sieger`).
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np

from sim.suche import branchen, rechner
from sim.suche.bausteine import BAUSTEINE, KANDIDAT_A, gewichte, registriere, zahlen
from sim.suche.branchen import BRANCHEN, ERSATZ, GESAMT, KURS, E, F, S
from sim.suche.welten import Korb, Welt, mehrmarkt
from sim.suche.wertung import Pruefstand
from sim.suche.zufall import Quelle

NAME = "a_und_branchen"
A = {**KANDIDAT_A, "schwelle": {"punkte": 10}}
KNOEPFE = ("monate", "anzahl", "filter", "gewichtung", "bremse")          # die Knöpfe von J


def branchen_teil(p: dict) -> dict:
    """Der Branchen-Teil als eigene Taktik, genau so, wie Familie J sie kennt."""
    return {"branchen": {k: p[k] for k in KNOEPFE}, "takt": {"takt": "monat"}, "schwelle": {"punkte": 5}}


def raum(regel_j: dict) -> dict:
    """Frei ist nur der Anteil von A."""
    return {NAME: {"anteil": [30, 50, 70], **{k: [regel_j[k]] for k in KNOEPFE}}}


# ---------------------------------------------------------------------------
# Prüfwelten
def welt_lang(R: dict) -> Welt:
    R = branchen.dazu(R)
    fx = R[KURS]                                                          # ab 1971 derselbe Kurs wie überall, im Zufallsmarkt der gewürfelte
    w = mehrmarkt("A und Branchen", "A und Branchen", [("nasdaq", "aktie", R["nasdaq"], fx, R["nasdaq"]), (GESAMT, "aktie", R[F + GESAMT], fx, R[F + GESAMT])]
                  + [(n, "branche", R[F + n], fx, R[F + n]) for n in BRANCHEN], "1971-02-05")
    w.ersatz = R.get(ERSATZ)
    return w


def welt_etf(R: dict) -> Welt:
    R = branchen.dazu(R)
    w = mehrmarkt("ETF A und Branchen", "Euro-ETF", [("nasdaq", "aktie", R["SXRV.DE"], None, R["nasdaq"]), (GESAMT, "aktie", R["SXR8.DE"], None, R[S + GESAMT])]
                  + [(n, "branche", R[E + n], None, R[S + n]) for n in BRANCHEN], "2010-11-02", start=1)
    w.ersatz = R.get(ERSATZ)
    return w


def lernkorb(R: dict) -> list[Korb]:
    return [Korb(welt_lang(R), ohne=(GESAMT,))]


def handel(R: dict) -> Korb:
    """Für die Gates. Halten = Nasdaq (SXRV.DE), feste Mischung = Nasdaq und alle Branchen zu gleichen Teilen."""
    return Korb(welt_etf(R), ohne=(GESAMT,))


# ---------------------------------------------------------------------------
# Baustein
def soll_a(korb: Korb) -> np.ndarray:
    """(T,) Soll von A an den Tagen, an denen A als eigenes Konto handeln würde, sonst leer."""
    w, k = korb.welt, korb.kern

    def f():
        W = gewichte(KANDIDAT_A, korb)[:, k]
        out = np.full(w.T, np.nan)
        for t, _, _ in rechner.einfach(w.on[:, [k]], w.idt[:, [k]], W[:, None], A["schwelle"]["punkte"] / 100)["auftraege"]:
            out[t] = W[t]
        return out
    return w.merke(("soll_a", korb.ohne), f)


def soll_branchen(korb: Korb, i: np.ndarray, ziele: np.ndarray, schwelle: float) -> np.ndarray:
    """ziele (Entscheidungen, V, Anlagen) -> dasselbe, leer überall dort, wo der Branchen-Teil als eigenes Konto nicht handeln würde."""
    tun: list = []
    rechner.lauf_selten(korb.welt.on, korb.welt.idt, i, ziele, schwelle, gehandelt=tun)
    return np.where(np.stack(tun), ziele, np.nan)


def zusammen(korb: Korb, anteil: float, i: np.ndarray, ziele: np.ndarray, schwelle: float = 0.05) -> np.ndarray:
    """Zielgewichte des gemeinsamen Kontos (T, V, Anlagen). i: Entscheidungstage des Branchen-Teils, ziele: sein Soll dort (Entscheidungen, V, Anlagen)."""
    W = np.full((korb.welt.T, *ziele.shape[1:]), np.nan)
    W[i] = (1 - anteil) * soll_branchen(korb, i, ziele, schwelle)
    W[:, :, korb.kern] = anteil * soll_a(korb)[:, None]
    return W


def _kern(p: dict, korb: Korb) -> np.ndarray:
    i = branchen.monatstage(korb.welt)
    return zusammen(korb, p["anteil"] / 100, i, branchen.auswahl(p, korb, i)[1][:, None])[:, 0]


# Gezählt werden alle Zahlen beider Teile (auch die festen von A) plus der Anteil, wie bei Kandidat D
registriere(NAME, 1, _kern, lambda p: zahlen(A) + zahlen(branchen_teil(p)) + 1)
BAUSTEINE[NAME]["alle"] = True


# ---------------------------------------------------------------------------
# Zufallsproben
def quelle(R: dict, art: str):
    R = branchen.dazu(R)
    return branchen.LosQuelle(R) if art == "lossuche" else Quelle(R, art, namen=["nasdaq", F + GESAMT, *(F + n for n in BRANCHEN), KURS])


def mit_sieger(f, R: dict):
    """Dieselbe Familie mit der Branchen-Regel, die in diesem (Zufalls-)Markt gewinnt."""
    from sim.suche import suche
    return replace(f, raeume=[raum(suche.durchlauf(suche.lade_familie("branchen_rotation"), R, None)["bester"]["branchen"])])


def zufallswahl(taktik: dict, korb: Korb, n: int, saat, kosten: float = rechner.KOSTEN, stueck: int = 50) -> dict:
    """Dritte Probe: Teil A bleibt genau gleich, im anderen Teil liegen jeden Monat zufällig gewählte statt der stärksten Branchen, an denselben Tagen
    und mit demselben Einsatz. Sonst alles wie branchen.zufallswahl: zwei Fassungen, es zählt das schlechtere p."""
    p, w, i, rng = taktik[NAME], korb.welt, branchen.monatstage(korb.welt), np.random.default_rng(saat)
    gut, W = branchen.auswahl(p, korb, i)
    staende = {"mit Kosten": Pruefstand([korb], kosten=kosten), "ohne Kosten": Pruefstand([korb], kosten=0.0)}
    zz = {a: [] for a in staende}
    for ab in range(0, n + 1, stueck):
        Z = branchen.losen(gut, W, min(stueck, n + 1 - ab), rng)
        if ab == 0:
            Z[:, 0] = W                                                   # die erste Spalte ist die echte Regel
        X = zusammen(korb, p["anteil"] / 100, i, Z)[:, None]
        for a, s in staende.items():
            zz[a].append(branchen.zellen(s, rechner.lauf(w.on[:, None], w.idt[:, None], X, 0.0, s.kosten)[0][:, 0]))
    return branchen.auswerten({a: s.wert(np.concatenate(zz[a]), [taktik] * (n + 1), nur_lernen=False) for a, s in staende.items()})
