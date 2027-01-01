"""Suche 12: Erholung auf A. Steigt Kandidat A nach einem tiefen Einbruch früher wieder ein, wird er dann besser?

  python -m sim.suche.runde12 eichen      Schritt 1: Passt die Probe? Nur gewürfelte und erfundene Ampeln, keine echte Variante
  python -m sim.suche.runde12 fehlalarm   Schritt 2: die 24 echten Regeln auf Zufallsmärkten, in denen es nichts zu finden gibt
  python -m sim.suche.runde12 lernen      Schritt 3: die 24 echten Varianten bis 2012 auf zehn Märkten und zehn US-Branchen, Kandidat wählen
  python -m sim.suche.runde12 pruefen     Schritt 4: 2013–2020 mit dem ETF und die lange Zeit bis 2020
  python -m sim.suche.runde12 text        Tabellen für den Bericht (runde12_text.py)

Schritt 1 und 2 liefen vor der Anmeldung, denn sie rechnen mit keiner echten Variante auf echten Kursen. Varianten, Auswahl, Proben und Bedingungen
stehen in gemeinsam/wissen/taktik-suche-12.md und waren angemeldet, bevor Schritt 3 lief. Jeder Schritt läuft erst, wenn der davor gespeichert
ist. Alles endet am 2020-12-31.

Die Regel: Lag der Index in den letzten 60 Handelstagen einmal mindestens 10, 15 oder 20 % unter seinem höchsten Schluss aus 250 Tagen, ist er in
der ERHOLUNGS-PHASE. Steht dort auch die AMPEL (ein schnelles Signal) auf grün, hält die Taktik mindestens ein oder zwei Drittel. Sonst ist sie A.
"""
from __future__ import annotations

import csv
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import NormalDist
from types import SimpleNamespace

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from sim.suche import branchen, daten, protokoll, pruefung, rechner, vergleich, zukunft
from sim.suche.bausteine import BAUSTEINE, _am_handelstag, gewichte, registriere, schwankung_je_jahr, schwelle, ueber_durchschnitt
from sim.suche.runde10 import Ort, _an_einem_ort, _kurz, _ort, grund, mit_zins, pruef_orte, zehn_maerkte
from sim.suche.vergleich import A
from sim.suche.welten import MAERKTE, VORLAUF, Korb, einzelmarkt
from sim.suche.zufall import Quelle

FAMILIE, IM_PROTOKOLL = "erholung_auf_a", "Erholung auf A"
PROTOKOLL = Path(__file__).resolve().parents[2] / "gemeinsam" / "wissen" / "suchprotokoll.csv"
SAAT, ZIEHUNGEN, ERFUNDENE, WELTEN, ERLAUBT = 12, 2000, 300, 300, 0.05
LERNEN_BIS, ENDE = "2012-12-31", "2020-12-31"
HOCH, ZURUECK = 250, 60                                          # Tage: höchster Schluss aus 250, Phase bis 60 Tage nach der letzten tiefen Stelle
CORONA = ("2020-02-01", "2020-06-30")


# ---------------------------------------------------------------------------
# 1 Signale aus Schlusskursen. x ist (T,) oder (T, D), jede Zeile kennt nur sich selbst und Zeilen davor
def extrem(x: np.ndarray, n: int, f) -> np.ndarray:
    """Größter (f = np.maximum) oder kleinster (np.minimum) der letzten n Werte, am Anfang der bis dahin. Blockweise vor und zurück, daher schnell."""
    T = len(x)
    m = -(-(T + n - 1) // n) * n
    y = np.full((m, *x.shape[1:]), -np.inf if f is np.maximum else np.inf)
    y[n - 1:n - 1 + T] = x
    y = y.reshape(m // n, n, *x.shape[1:])
    vor, rueck = f.accumulate(y, axis=1).reshape(m, *x.shape[1:]), f.accumulate(y[:, ::-1], axis=1)[:, ::-1].reshape(m, *x.shape[1:])
    return f(rueck[:T], vor[n - 1:n - 1 + T])


def tiefe(c: np.ndarray, n: int = HOCH) -> np.ndarray:
    """Wie weit liegt der Schluss unter dem höchsten der letzten n Tage? 0,15 = 15 %."""
    return 1 - np.divide(c, extrem(c, n, np.maximum))


def phase(c: np.ndarray, prozent: float, zurueck: int = ZURUECK) -> np.ndarray:
    """Erholungs-Phase: An mindestens einem der letzten `zurueck` Tage lag der Schluss mindestens `prozent` % unter dem Hoch."""
    return extrem(tiefe(c), zurueck, np.maximum) >= prozent / 100


def seit_hoch(c: np.ndarray, n: int = HOCH) -> np.ndarray:
    """(T,) Nummer des jüngsten Tages mit dem höchsten Schluss der letzten n Tage."""
    w = sliding_window_view(np.concatenate([np.full(n - 1, -np.inf), c]), n)
    return np.arange(len(c)) - np.argmax(w[:, ::-1], 1)


def tiefster_seit(x: np.ndarray, ab: np.ndarray) -> np.ndarray:
    """Kleinster Wert zwischen Zeile ab[t] und Zeile t."""
    stufe = np.log2(np.arange(len(x)) - ab + 1).astype(np.int64)
    out, m = np.empty_like(x), x.copy()                          # m[t] = kleinster der letzten 2^k Werte
    for k in range(int(stufe.max()) + 1):
        i = np.flatnonzero(stufe == k)
        out[i] = np.minimum(m[i], m[ab[i] + 2 ** k - 1])
        m[2 ** k:] = np.minimum(m[2 ** k:], m[:-2 ** k])
    return out


def ampel(x: np.ndarray, art: str, zahl: float, ab: np.ndarray | None = None) -> np.ndarray:
    """Das schnelle Signal, True = grün.
      D  Schluss über dem Durchschnitt der letzten `zahl` Tage
      H  grün ab dem höchsten Schluss der letzten `zahl` Tage, rot ab dem tiefsten
      T  mindestens `zahl` % über dem tiefsten Schluss seit dem 250-Tage-Hoch (ab = Nummer des Tages mit dem Hoch)
      immer  zum Vergleich: ganz ohne Signal"""
    if art == "D":
        s, n = np.concatenate([np.zeros((1, *x.shape[1:])), np.cumsum(x, axis=0)]), int(zahl)
        an = np.zeros(x.shape, bool)
        an[n - 1:] = x[n - 1:] > np.subtract(s[n:], s[:-n]) / n
        return an
    if art == "H":
        hoch, tief = x >= extrem(x, int(zahl), np.maximum), x <= extrem(x, int(zahl), np.minimum)
        zeile = np.arange(len(x)).reshape(-1, *[1] * (x.ndim - 1))
        i = np.maximum.accumulate(np.where(np.logical_or(hoch, tief), zeile, 0), axis=0)
        return np.take_along_axis(np.logical_and(hoch, np.logical_not(tief)), i, 0)
    if art == "T":
        return x >= (1 + zahl / 100) * tiefster_seit(x, ab)
    return np.ones(x.shape, bool)


# ---------------------------------------------------------------------------
# 2 Baustein, Varianten, Nachbarn
GRUND = {**A["trend"], **A["schwankung"]}
AMPELN = ("D", "H", "T")
ZAHL = {"D": 20, "H": 20, "T": 8, "immer": 0}


def _v(tiefe: int, ampel: str, drittel: int, bremse: bool = False) -> dict:
    return {"erholung_a": {**GRUND, "tiefe": tiefe, "zurueck": ZURUECK, "ampel": ampel, "zahl": ZAHL[ampel], "drittel": drittel, "bremse": bremse}, "schwelle": dict(A["schwelle"])}


VARIANTEN = [_v(t, s, d) for s in AMPELN for t in (10, 15, 20) for d in (1, 2)] + [_v(15, s, d, True) for s in AMPELN for d in (2, 3)]
IMMER = [_v(t, "immer", d) for t in (10, 15, 20) for d in (1, 2)]                                         # nur zum Vergleich, nicht wählbar
HALTEN = _v(0, "immer", 3)                                                                                # immer in der Phase, immer grün, immer drei Drittel
P = [t["erholung_a"] for t in VARIANTEN]
WELCHE = [AMPELN.index(p["ampel"]) for p in P]
EINGRIFF = np.array([p["drittel"] - 0.5 * p["bremse"] for p in P])                                        # ein Drittel < zwei mit Bremse < zwei ohne < drei mit
GLEICHSTAND = 0.70


def name(taktik: dict) -> str:
    """Lesbarer Name einer Variante."""
    p = taktik["erholung_a"]
    was = {"D": f"über dem {p['zahl']}-Tage-Schnitt", "H": f"{p['zahl']}-Tage-Hoch", "T": f"{p['zahl']} % über dem Tief", "immer": "ohne Ampel"}[p["ampel"]]
    return f"ab {p['tiefe']} % Einbruch, {was}, mindestens {('ein Drittel', 'zwei Drittel', 'drei Drittel')[p['drittel'] - 1]}" + (" mit Bremse" if p["bremse"] else "")


def _nah(p: dict, q: dict) -> bool:
    """Direkte Nachbarn unter den 24: gleiche Ampel, sonst genau eine Angabe einen Schritt weiter."""
    anders = [k for k in p if p[k] != q[k]]
    return len(anders) == 1 and (anders[0] == "bremse" or (anders[0], abs(p[anders[0]] - q[anders[0]]) if anders[0] != "ampel" else 0) in (("tiefe", 5), ("drittel", 1)))


GLATT = np.array([[float(i == j or _nah(p, q)) for j, q in enumerate(P)] for i, p in enumerate(P)])
GLATT /= GLATT.sum(1, keepdims=True)                             # glatter Wert = Mittel aus der Variante und ihren direkten Nachbarn


def nachbarn(taktik: dict) -> list[dict]:
    """Für das Gate: die acht Nachbarn von A, dazu jede Zahl der Erholungs-Regel einen Schritt höher und tiefer."""
    p, h = taktik["erholung_a"], taktik["schwelle"]["punkte"]
    zahl = {"D": (15, 25), "H": (15, 25), "T": (6, 10)}.get(p["ampel"], ())
    schritte = {"laengen": ((50, 100, 150), (100, 150, 200)), "fenster": (10, 40), "ziel": (15, 25), "tiefe": (p["tiefe"] - 5, p["tiefe"] + 5), "zurueck": (40, 80), "zahl": zahl,
                "drittel": [d for d in (p["drittel"] - 1, p["drittel"] + 1) if 1 <= d <= 3]}              # null Drittel wäre A selbst
    return [{"erholung_a": {**p, k: x}, "schwelle": {"punkte": h}} for k, y in schritte.items() for x in y] + [{"erholung_a": p, "schwelle": {"punkte": x}} for x in (5, 20)]


FAMILIE_GATES = SimpleNamespace(kosten=rechner.KOSTEN, halten_alle=False, mischung=False, min_trades=30, nachbarn=nachbarn)


def mehr(p: dict, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Soll bei grüner Ampel in der Phase. a = Trend-Drittel, b = Bremse. Ohne Bremse zählt der Mindestanteil ganz, mit Bremse wird auch er gekürzt."""
    m = p["drittel"] / 3
    return np.maximum(a, m) * b if p["bremse"] else np.maximum(np.multiply(a, b), m)


def _am_tag(korb: Korb, name: tuple, f) -> np.ndarray:
    """Wahrheitswert aus Schlusskursen -> am Handelstag bekannt (letzter Schluss streng davor)."""
    w, k = korb.welt, korb.kern
    return w.merke(("suche12", k, *name), lambda: _am_handelstag(w, k, f(w.sig[k][0]).astype(float), 0.0) > 0)


def in_phase(korb: Korb, prozent: float, zurueck: int = ZURUECK) -> np.ndarray:
    return _am_tag(korb, ("phase", prozent, zurueck), lambda c: phase(c, prozent, zurueck))


def gruen(korb: Korb, art: str, zahl: float) -> np.ndarray:
    return _am_tag(korb, ("ampel", art, zahl), lambda c: ampel(c, art, zahl, seit_hoch(c) if art == "T" else None))


def _kern_erholung(p, korb):
    a, b = grund(p, korb)
    an = np.logical_and(in_phase(korb, p["tiefe"], p["zurueck"]), gruen(korb, p["ampel"], p["zahl"]))
    W = np.zeros((korb.welt.T, korb.welt.K))
    W[:, korb.kern] = np.where(an, mehr(p, a, b), np.multiply(a, b))
    return W


if "erholung_a" not in BAUSTEINE:
    registriere("erholung_a", 1, _kern_erholung, lambda p: 4)


# ---------------------------------------------------------------------------
# 3 Orte und schneller Rechner
REIHE = [branchen.F + branchen.GESAMT, *(n for n, _ in MAERKTE), *(branchen.F + n for n in branchen.BRANCHEN)]
NASDAQ, ZEHN = REIHE.index("nasdaq"), 10
STIMMEN = np.array([1.0] * ZEHN + [1 / len(branchen.BRANCHEN)] * len(branchen.BRANCHEN))                  # zehn Märkte je eine Stimme, zehn Branchen zusammen eine


def zwanzig_orte(R: dict) -> list[Ort]:
    """US-Gesamtmarkt, neun Indizes, zehn US-Branchen. Reihenfolge wie REIHE."""
    X = branchen.dazu(R)
    return zehn_maerkte(R, ENDE) + [_ort(Korb(einzelmarkt(X[branchen.F + n], "USA", n)), bis=ENDE) for n in branchen.BRANCHEN]


def einbrueche(orte: list[Ort]) -> list[tuple[int, int]]:
    """Unabhängige Einbrüche, (erster, letzter Tag): Mehr als ein Drittel der Märkte ist zugleich in der Phase (15 %). Lücken unter 60 Handelstagen zählen nicht."""
    tage = np.unique(np.concatenate([o.tage for o in orte]))
    drin, da = np.zeros(len(tage)), np.zeros(len(tage))
    for o in orte:
        j = np.searchsorted(o.tage, tage, side="right") - 1
        drin += np.logical_and(j >= 0, in_phase(o.korb, 15)[o.s][np.maximum(j, 0)])
        da += j >= 0
    i = np.flatnonzero(drin > np.divide(da, 3))
    if not len(i):
        return []
    neu = np.flatnonzero(np.diff(i) >= 60)
    return [(int(tage[i[a]]), int(tage[i[b]])) for a, b in zip([0, *np.add(neu, 1)], [*neu, len(i) - 1])]


class Tafel:
    """Mehrere Orte auf einem gemeinsamen Kalender. Hat ein Markt zu, bewegt sich dort nichts und es wird nicht gehandelt.
    fenster: Zeitfenster (erster, letzter Tag), deren Erträge getrennt gesammelt werden. Überlappen sie, gilt das spätere."""

    def __init__(self, orte: list[Ort], fenster=()):
        self.orte, self.tage = orte, np.unique(np.concatenate([o.tage for o in orte]))
        U, M = len(self.tage), len(orte)
        self.zeile, self.on, self.idt, self.teile = np.full((U, M), -1), np.ones((U, M)), np.ones((U, M)), 1 + len(fenster)
        for m, o in enumerate(orte):
            i, k = np.searchsorted(self.tage, o.tage), o.korb.kern
            self.zeile[i, m] = np.arange(o.s.start, o.s.stop)
            self.on[i, m], self.idt[i, m] = o.korb.welt.on[o.s, k], o.korb.welt.idt[o.s, k]
        self.offen = self.zeile >= 0
        teil = np.zeros(U, np.int64)
        for n, (von, bis) in enumerate(fenster, 1):
            teil[np.logical_and(self.tage >= von, self.tage <= bis)] = n
        grenze, zeit = daten.tag(pruefung.PRUEFEN[0]), np.zeros((U, M), np.int64)          # 0 und 1 = erste und zweite Hälfte der Tage eines Orts bis 2012, 2 = ab 2013
        for m, o in enumerate(orte):
            c = int(np.searchsorted(o.tage, grenze))
            zeit[self.tage >= (o.tage[c // 2] if c else grenze), m] = 1
        zeit[self.tage >= grenze] = 2
        self.fach = 3 * teil[:, None] + zeit                                              # in dieses Fach kommt der Ertrag des Tages
        self.zahl = np.stack([np.logical_and(self.offen, self.fach == f).sum(0) for f in range(3 * self.teile)]).reshape(self.teile, 3, M)

    def holen(self, je_ort: list[np.ndarray]) -> np.ndarray:
        """Felder je Ort (T der Welt, ...) -> (Tage, Orte, ...), an geschlossenen Tagen 0."""
        out = np.zeros((len(self.tage), len(self.orte), *je_ort[0].shape[1:]), je_ort[0].dtype)
        for m, x in enumerate(je_ort):
            i = np.flatnonzero(self.offen[:, m])
            out[i, m] = x[self.zeile[i, m]]
        return out


def soll_aus(T: Tafel, taktiken: list[dict], ampeln: list[np.ndarray], welche) -> tuple:
    """(soll, V, D) für `rechne`: die Taktiken, zuletzt Kandidat A. ampeln: je Ort (Tage der Welt, Ampeln, D), welche[v] = Nummer der Ampel von Taktik v."""
    P, n1, n2 = [t["erholung_a"] for t in taktiken], ("laengen", "fenster", "ziel"), ("tiefe", "zurueck")
    gruende, phasen = (list(dict.fromkeys(tuple(p[k] for k in n) for p in Q)) for n, Q in ((n1, [*P, GRUND]), (n2, P)))
    teile = [[grund(dict(zip(n1, g)), o.korb) for g in gruende] for o in T.orte]
    a, b = (T.holen([np.stack([y[i] for y in x], 1) for x in teile]) for i in (0, 1))
    ph, an = T.holen([np.stack([in_phase(o.korb, *x) for x in phasen], 1) for o in T.orte]), T.holen(ampeln)
    i, j = np.array([gruende.index(tuple(p[k] for k in n1)) for p in [*P, GRUND]]), np.array([phasen.index(tuple(p[k] for k in n2)) for p in P])
    welche, V, D = np.asarray(welche), len(P) + 1, an.shape[-1]

    def soll(r):
        x, y = a[r], b[r]
        W = np.empty((r.stop - r.start, len(T.orte), V, D))
        np.copyto(W, np.multiply(x, y)[:, :, i, None])
        viel = np.stack([mehr(p, x[:, :, g], y[:, :, g]) for p, g in zip(P, i)], -1)[..., None]
        np.copyto(W[:, :, :-1], viel, where=np.logical_and(ph[r][:, :, j, None], an[r][:, :, welche, :]))
        return W
    return soll, V, D


def rechne(T: Tafel, soll, V: int, D: int, kosten: float = rechner.KOSTEN, h=0.10, genau: bool = False, stueck: int = 64) -> dict:
    """Viele Konten auf einmal, genau die Rechnung aus rechner._lauf1. soll(r) -> Zielgewichte (Tage in r, Orte, V, D), zuletzt steht immer Kandidat A.
    h: Handelsschwelle, eine Zahl oder je Taktik eine. s1, s2 (Teile, 3, Orte, V, D): Summen der Tageserträge und ihrer Quadrate je Fach der Tafel.
    genau: dazu größter Rücksetzer, Verkäufe, Aufträge und Kontostand an jedem Jahresende."""
    U, M = T.on.shape
    form, c2, h = (M, V, D), kosten / 200, np.broadcast_to(np.asarray(h, float), (V,))[:, None]
    H, bar, E, vorher = np.zeros(form), np.ones(form), np.ones(form), np.ones(form)
    G, d, x, y, tun, leer = np.empty(form), np.empty(form), np.empty(form), np.empty(form), np.empty(form, bool), np.empty(form, bool)
    s1, s2 = np.zeros((3 * T.teile, *form)), np.zeros((3 * T.teile, *form))
    lauf1, lauf2, jetzt = np.zeros(form), np.zeros(form), T.fach[0].copy()
    if genau:
        hoch, dd, verkaeufe, orders, ende = np.ones(form), np.zeros(form), np.zeros(form, int), np.zeros(form, int), []
        jahr = daten.kalender(T.tage).year.to_numpy()

    def ablegen(m):
        s1[jetzt[m], m] += lauf1[m]
        s2[jetzt[m], m] += lauf2[m]
        lauf1[m] = lauf2[m] = 0.0

    for t in range(U):
        if t % stueck == 0:
            W = soll(slice(t, min(t + stueck, U)))
        for m in np.flatnonzero(T.fach[t] != jetzt):
            ablegen(m)
            jetzt[m] = T.fach[t, m]
        ziel = W[t % stueck]
        np.multiply(H, T.on[t][:, None, None], out=H)
        np.add(bar, H, out=G)
        np.multiply(ziel, G, out=d)
        np.subtract(d, H, out=d)
        np.abs(d, out=x)
        np.multiply(G, h, out=y)
        np.greater(x, y, out=tun)
        np.logical_and(np.equal(ziel, 0), np.greater(H, 0), out=leer)
        np.logical_or(tun, leer, out=tun)
        np.logical_and(tun, T.offen[t][:, None, None], out=tun)
        np.multiply(d, tun, out=d)
        np.minimum(d, 0.0, out=x)                                # Verkäufe
        if genau:
            np.add(verkaeufe, x < np.multiply(-rechner.REST, G), out=verkaeufe)
            np.add(orders, x < np.multiply(-rechner.REST, G), out=orders)
        np.add(H, x, out=H)
        np.multiply(x, 1 - c2, out=x)
        np.subtract(bar, x, out=bar)
        np.maximum(d, 0.0, out=x)                                # Käufe, nie mehr als Geld da ist
        np.maximum(bar, 0.0, out=y)
        np.divide(y, 1 + c2, out=y)
        np.minimum(x, y, out=x)
        if genau:
            np.add(orders, x > np.multiply(rechner.REST, G), out=orders)
        np.add(H, x, out=H)
        np.multiply(x, 1 + c2, out=x)
        np.subtract(bar, x, out=bar)
        np.multiply(H, T.idt[t][:, None, None], out=H)
        np.add(bar, H, out=E)
        np.divide(E, vorher, out=y)
        np.subtract(y, 1.0, out=y)
        np.add(lauf1, y, out=lauf1)
        np.multiply(y, y, out=x)
        np.add(lauf2, x, out=lauf2)
        if genau:
            np.maximum(hoch, E, out=hoch)
            np.maximum(dd, 1 - np.divide(E, hoch), out=dd)
            if t == U - 1 or jahr[t + 1] != jahr[t]:
                ende.append(E.copy())
        E, vorher = vorher, E
    for m in range(M):
        ablegen(m)
    teile = (T.teile, 3, *form)
    out = dict(s1=s1.reshape(teile), s2=s2.reshape(teile), n=T.zahl)
    if genau:
        tage = np.array([o.tage[-1] - o.tage[0] for o in T.orte])[:, None, None]
        out.update(dd=dd, verkaeufe=verkaeufe, orders=orders, jahresende=np.stack(ende), calmar=(vorher ** (365.25 / tage) - 1) / np.maximum(dd, 1e-9))
    return out


# ---------------------------------------------------------------------------
# 4 Das Maß (Vorsprung vor A bei gleicher Schwankung) und die Auswahl
def vorsprung(n, s1: np.ndarray, s2: np.ndarray) -> np.ndarray:
    """Summen (..., V, D) -> (..., V - 1, D): Punkte im Monat mehr als A (letzte Zeile), wenn beide gleich stark schwanken."""
    n = np.maximum(np.asarray(n, float), 1)[..., None, None]
    m = np.divide(s1, n)
    s = np.sqrt(np.maximum(np.subtract(np.divide(s2, n), np.multiply(m, m)), 1e-18))
    return 2100 * (m[..., :-1, :] * s[..., -1:, :] / s[..., :-1, :] - m[..., -1:, :])


def auswerten(x: dict, ohne=()) -> dict:
    """Je Ort: ganz, neu (Orte, V, D) = bis 2012 und ab 2013. halb (2, Orte, V, D) = die zwei Hälften bis 2012. ohne: In diesen Teilen gelten die Erträge von A."""
    s1, s2, n = x["s1"], x["s2"], x["n"]
    if len(ohne):
        s1, s2 = s1.copy(), s2.copy()
        for j in ohne:
            s1[j], s2[j] = s1[j][..., -1:, :], s2[j][..., -1:, :]
    s1, s2, n = s1.sum(0), s2.sum(0), n.sum(0)
    return dict(ganz=vorsprung(n[:2].sum(0), s1[:2].sum(0), s2[:2].sum(0)), neu=vorsprung(n[2], s1[2], s2[2]), halb=vorsprung(n[:2], s1[:2], s2[:2]))


def mittel(je_ort: np.ndarray) -> np.ndarray:
    """(20 Orte, V, D) -> (V, D): zehn Märkte je eine Stimme, die zehn Branchen zusammen eine."""
    return np.einsum("m,mvd->vd", STIMMEN / STIMMEN.sum(), je_ort)


def waehle(bis2012: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(glatter Wert (V, D), Nummer der gewählten Variante (D,)), nur aus der Zeit bis 2012. Nicht die beste gewinnt: Unter allen, die mindestens 70 % des besten
    glatten Werts schaffen, ist es die mit dem kleinsten Eingriff (EINGRIFF), bei gleichem Eingriff die bessere."""
    g = np.einsum("ij,jd->id", GLATT, bis2012)
    best = g.max(0)
    klein = np.where(g >= np.where(best > 0, GLEICHSTAND * best, best), EINGRIFF[:, None], np.inf)
    return g, np.where(klein == klein.min(0), g, -np.inf).argmax(0)


def ist_breit(y: dict) -> np.ndarray:
    """(V, D) Bedingung 1: Vorsprung über null in beiden Hälften (Mittel der zehn Märkte) und in mindestens 7 von 10 Märkten."""
    return np.logical_and((y["halb"][:, :ZEHN].mean(1) > 0).all(0), (y["ganz"][:ZEHN] > 0).sum(0) >= 0.7 * ZEHN)


# ---------------------------------------------------------------------------
# 5 Würfel-Ampeln und erfundene Ampeln
LAGEN = 16                                                       # Trend-Drittel von A (0 bis 3) mal Tiefe des Einbruchs (keiner, ab 10, ab 15, ab 20 %)


def _quantil(p: np.ndarray) -> np.ndarray:
    """Zu welchem Wert der Normalverteilung gehört dieser Anteil?"""
    return np.array([NormalDist().inv_cdf(min(max(float(x), 0.01), 0.99)) for x in p])


def lage(c: np.ndarray) -> np.ndarray:
    """In welcher Lage ist A? Nummer 0 bis 15, aus dem Schlusskurs des Tages."""
    drittel = sum(ueber_durchschnitt(c, n) for n in GRUND["laengen"]).astype(np.int64)
    tief = extrem(tiefe(c), ZURUECK, np.maximum)
    return drittel + 4 * sum((tief >= x / 100).astype(np.int64) for x in (10, 15, 20))


class Wuerfel:
    """Ampeln ohne jedes Wissen: dieselben drei schnellen Signale, aber aus einem gewürfelten Kurs (zufall.Quelle, Stücke von 4 Wochen, alle Märkte
    dieselben). Tiefe Einbrüche, A und alle Erträge bleiben echt. Damit die Würfel-Ampel in jeder Lage von A gleich oft grün ist wie die echte,
    bekommt der gewürfelte Kurs je Lage ein festes Gefälle (`gefaelle`, in Tagesschwankungen je Tag). Es entsteht nur aus Häufigkeiten bis 2012."""

    def __init__(self, R: dict, quelle: Quelle | None = None, gefaelle: dict | None = None):
        self.quelle, self.m = quelle, []
        self.gefaelle = {a: np.zeros(LAGEN) if gefaelle is None else np.array(gefaelle[a], float) for a in AMPELN}
        X = branchen.dazu(R)
        for n in REIHE:
            c, t = X[n].close, X[n].tage
            s, r = schwankung_je_jahr(c, GRUND["fenster"]), np.append(0.0, np.diff(np.log(c)))
            alt, bis = np.arange(len(c)) >= VORLAUF, [daten.tag(x) for x in (LERNEN_BIS, ENDE)]
            self.m.append(SimpleNamespace(name=n, c=c, tage=t, lage=lage(c), ab=seit_hoch(c), zaehlt=np.logical_and(alt, t <= bis[0]), neu=np.logical_and.reduce([alt, t > bis[0], t <= bis[1]]),
                                          s=np.where(np.isfinite(s), s, np.nanmedian(s)) / 100 / np.sqrt(252), r=np.subtract(r, r.mean())))

    def pfade(self, saaten: list) -> list[np.ndarray]:
        """Je Markt (Tage, Ziehungen): gewürfelter Kurs (Logarithmus) ohne Anstieg, auf dem Kalender des Marktes."""
        Q, out = self.quelle, [np.empty((len(m.c), len(saaten))) for m in self.m]
        for d, saat in enumerate(saaten):
            stuecke = Q.ziehe(np.random.default_rng(saat))
            for m, L in zip(self.m, out):
                t, i, _, f, _ = Q.weg(m.name, stuecke)
                x = (Q.x[m.name]["on"][i] + Q.x[m.name]["idt"][i]) * f
                x[0] = 0.0
                x[1:] -= x[1:].mean()
                L[:, d] = np.cumsum(x)[np.maximum(np.searchsorted(t, m.tage, side="right") - 1, 0)]
        return out

    def ampel(self, m, L: np.ndarray, art: str, zahl: float, wissen: float = 0.0, vorlauf: int = 10, blind: int = 0) -> np.ndarray:
        """Ampel aus dem gewürfelten Kurs. wissen > 0: Dieser Teil seiner Bewegung ist der echte Kurs, wie er `vorlauf` Tage später sein wird (1 = ganz).
        blind: in den ersten Tagen nach einem neuen Tief (tiefster Schluss seit dem 250-Tage-Hoch) immer rot."""
        x = np.add(np.multiply(np.sqrt(1 - wissen), L), np.cumsum(self.gefaelle[art][m.lage] * m.s)[:, None])
        if wissen:
            x += np.sqrt(wissen) * np.cumsum(np.concatenate([m.r[vorlauf:], np.zeros(vorlauf)]))[:, None]
        an = ampel(np.exp(x), art, zahl, m.ab)
        if blind:
            n = np.arange(len(m.c))
            an &= (n - np.maximum.accumulate(np.where(m.c <= tiefster_seit(m.c, m.ab), n, 0)) >= blind)[:, None]
        return an

    def ampeln(self, L: list, **wie) -> list[np.ndarray]:
        """Je Markt (Tage, drei Ampeln, Ziehungen)."""
        return [np.stack([self.ampel(m, x, a, ZAHL[a], **wie) for a in AMPELN], 1) for m, x in zip(self.m, L)]

    def echt(self) -> list[np.ndarray]:
        """Die echten Ampeln in derselben Form, mit einer Ziehung."""
        return [np.stack([ampel(m.c, a, ZAHL[a], m.ab) for a in AMPELN], 1)[:, :, None] for m in self.m]

    def haeufigkeit(self, an: list) -> np.ndarray:
        """Anteil grün je Lage bis 2012, jeder Markt mit seinen Stimmen."""
        z, n = np.zeros(LAGEN), np.zeros(LAGEN)
        for w, m, x in zip(STIMMEN, self.m, an):
            y = x.reshape(len(x), -1).mean(1)
            z += w * np.bincount(m.lage[m.zaehlt], y[m.zaehlt], LAGEN)
            n += w * np.bincount(m.lage[m.zaehlt], minlength=LAGEN)
        return np.divide(z, np.maximum(n, 1e-9))

    def einstellen(self, saat: list, D: int = 30, runden: int = 12) -> dict:
        """Das Gefälle je Lage suchen, ausgehend vom jetzigen. Gibt je Ampel zurück, wie oft die echte und die gewürfelte grün ist."""
        L, probe, echt = self.pfade([[*saat, d] for d in range(D)]), {}, self.echt()
        for i, a in enumerate(AMPELN):
            ziel = self.haeufigkeit([x[:, i] for x in echt])
            for j in range(runden + 1):
                ist = self.haeufigkeit([self.ampel(m, x, a, ZAHL[a]) for m, x in zip(self.m, L)])
                if j < runden:
                    self.gefaelle[a] = np.clip(self.gefaelle[a] + 0.22 * (_quantil(ziel) - _quantil(ist)), -3, 3)
            probe[a] = dict(echt=ziel, gewuerfelt=ist)
        return probe


def am_handelstag(orte: list[Ort], je_reihe: list[np.ndarray]) -> list[np.ndarray]:
    """Felder auf dem Kalender der Schlusskurse -> am Handelstag bekannt, je Ort eins."""
    out = []
    for o, x in zip(orte, je_reihe):
        karte = o.korb.welt.sig[o.korb.kern][1]
        out.append(np.logical_and(x[np.maximum(karte, 0)], (karte >= 0).reshape(-1, *[1] * (x.ndim - 1))))
    return out


def abstand(maerkte: list, an: list[np.ndarray]) -> np.ndarray:
    """Wie viel stieg der Markt am Tag nach Grün mehr als am Tag nach Rot? Punkte im Jahr, (bis 2012 und 2013–2020, drei Ampeln, D), Mittel der Märkte.
    Gezählt wird nur in der Phase (15 %), solange A unter einem Drittel hält: Da macht die Ampel den Unterschied."""
    out = []
    for m, x in zip(maerkte, an):
        haelt = m.lage % 4 / 3 * np.minimum(1, GRUND["ziel"] / 100 / np.sqrt(252) / np.maximum(m.s, 1e-9))
        morgen, je = np.append(np.diff(np.log(m.c)), 0.0), []
        for wann in (m.zaehlt, m.neu):
            i = np.flatnonzero(np.logical_and.reduce([wann, m.lage >= 8, haelt < 1 / 3]))
            z, y = morgen[i].reshape(-1, *[1] * (x.ndim - 1)), x[i]
            je.append(25200 * np.subtract(*(np.where(f, z, 0.0).sum(0) / np.maximum(f.sum(0), 1) for f in (y, np.logical_not(y)))))
        out.append(je)
    return np.mean(out, 0)


# ---------------------------------------------------------------------------
# 6 Die ganze Suche auf einmal, für viele Ampeln nebeneinander
DREI = [(a, ZAHL[a]) for a in AMPELN]
MIT_NACHBARN = [q for t in VARIANTEN for q in (t, *nachbarn(t))]
AB = np.cumsum([0, *(1 + len(nachbarn(t)) for t in VARIANTEN)])                                          # Variante v steht an Platz AB[v], ihre Nachbarn direkt dahinter
ARTEN = list(dict.fromkeys((q["erholung_a"]["ampel"], q["erholung_a"]["zahl"]) for q in MIT_NACHBARN))    # drei Ampeln mit je drei Zahlen
GATES = ("calmar", "dd", "jahre", "nachbarn", "kosten2", "trades")
ZU_A = ("ETF", "lange Zeit", "ETF, doppelte Kosten", "lange Zeit, doppelte Kosten", "ETF, Februar bis Juni 2020 wie A")
BEDINGUNGEN = ("1 breit", "2 Probe 1", "2 Probe 2", "3 kein Einbruch trägt es allein", "4 alle Gates", "5 besser als A")
WISSEN = 4                                                       # die ersten vier fragen: Weiß die Ampel etwas? Die letzten zwei: Lohnt es sich beim ETF?


class Bank:
    """Alle Orte einer Welt: die zwanzig für Auswahl und Proben, dazu (etf) der ETF 2013–2020 und der Nasdaq in Euro 1972–2020."""

    def __init__(self, R: dict, quelle: Quelle | None = None, gefaelle: dict | None = None, etf: bool = True):
        self.orte, corona = zwanzig_orte(R), tuple(daten.tag(x) for x in CORONA)
        self.einbrueche = einbrueche(self.orte[:ZEHN])
        self.T = Tafel(self.orte, [*self.einbrueche, corona])
        self.lern_einbrueche = [j for j, (ab, _) in enumerate(self.einbrueche, 1) if ab < daten.tag(pruefung.PRUEFEN[0])]
        self.wuerfel = Wuerfel(R, quelle or Quelle(branchen.dazu(R), "zufall", namen=REIHE), gefaelle)
        if etf:
            self.etf, self.lang = pruef_orte(R)
            self.T_etf, self.T_lang = Tafel([self.etf]), Tafel([self.lang])
            self.in_corona = np.logical_and(self.etf.korb.welt.tage >= corona[0], self.etf.korb.welt.tage <= corona[1])
            self.halten = pruefung._calmar(pruefung.konto(pruefung.fest(self.etf.korb, [self.etf.korb.kern]), self.etf.korb, *pruefung.PRUEFEN, 0.0))


def echte_ampeln(orte: list[Ort], arten: list[tuple]) -> list[np.ndarray]:
    """Die echten Ampeln in der Form der gewürfelten: je Ort (Tage der Welt, Ampeln, 1)."""
    return [np.stack([gruen(o.korb, *a) for a in arten], 1)[:, :, None] for o in orte]


def auf_maerkten(T: Tafel, lern_einbrueche: list[int], ampeln: list[np.ndarray], taktiken: list[dict] = VARIANTEN, welche=WELCHE, genau: bool = False) -> dict:
    """Die Varianten auf den zwanzig Orten, alles (V, D). bis2012, ab2013: Vorsprung vor A, Mittel der Märkte. breit: Bedingung 1. ohne_einbruch: bis 2012, wenn im besten
    Einbruch die Erträge von A gelten. ohne_corona: 2013–2020 ebenso für Februar bis Juni 2020. ampeln: je Ort (Tage der Welt, Ampeln, D).
    genau: dazu je Markt (ganz, neu), je Hälfte (halb) und je Teil der Tafel (beitrag: Prozentpunkte mehr als A, Mittel der Märkte, die es da schon gab)."""
    x = rechne(T, *soll_aus(T, taktiken, ampeln, welche))
    y = auswerten(x)
    out = dict(bis2012=mittel(y["ganz"]), ab2013=mittel(y["neu"]), breit=ist_breit(y), ohne_einbruch=np.min([mittel(y["ganz"]), *(mittel(auswerten(x, [j])["ganz"]) for j in lern_einbrueche)], 0),
               ohne_corona=mittel(auswerten(x, [T.teile - 1])["neu"]))
    if genau:
        s, da = x["s1"].sum(1), STIMMEN * (x["n"].sum(1) > 0)
        out.update(ganz=y["ganz"], neu=y["neu"], halb=y["halb"][:, :ZEHN].mean(1),
                   beitrag=100 * np.einsum("jm,jmvd->jvd", np.divide(da, np.maximum(da.sum(1, keepdims=True), 1e-9)), s[:, :, :-1] - s[:, :, -1:]))
    return out


def im_etf(B: Bank, ampel_etf: np.ndarray, ampel_lang: np.ndarray) -> dict:
    """Gates und „besser als A“. ampel_etf: (Tage der Welt, ARTEN, D), ampel_lang ebenso. gates: (GATES, V, D). calmar: (ZU_A, V, D), Calmar geteilt durch den von A."""
    def zu_a(x):
        c, a = x["calmar"][0, :-1], x["calmar"][0, -1:]
        return 1 + (c - a) / np.abs(a)

    def lauf(T, an, taktiken, **wie):
        return rechne(T, *soll_aus(T, taktiken, [an], [ARTEN.index((t["erholung_a"]["ampel"], t["erholung_a"]["zahl"])) for t in taktiken]), h=[*map(schwelle, taktiken), schwelle(A)], genau=True, **wie)
    x, einzeln = lauf(B.T_etf, ampel_etf, MIT_NACHBARN), AB[:-1]
    c, doppelt = x["calmar"][0], [lauf(T, an, VARIANTEN, kosten=2 * rechner.KOSTEN) for T, an in ((B.T_etf, ampel_etf), (B.T_lang, ampel_lang))]
    stand = np.concatenate([np.ones((1, len(P), c.shape[-1])), x["jahresende"][:, 0, einzeln]])
    schwach = np.stack([c[a + 1:b].min(0) for a, b in zip(AB[:-1], AB[1:])])
    gates = dict(calmar=c[einzeln] > B.halten, dd=x["dd"][0, einzeln] <= 0.20, jahre=(stand[1:] > stand[:-1]).mean(0) >= 0.60, nachbarn=np.logical_and(c[einzeln] > 0, schwach >= 0.70 * c[einzeln]),
                 kosten2=doppelt[0]["calmar"][0, :-1] > B.halten, trades=x["verkaeufe"][0, einzeln] >= 30)
    wie_a = lauf(B.T_etf, np.logical_and(ampel_etf, np.logical_not(B.in_corona)[:, None, None]), VARIANTEN)
    return dict(gates=np.stack([gates[g] for g in GATES]), calmar=np.stack([zu_a(dict(calmar=x["calmar"][:, np.append(einzeln, len(c) - 1)])), zu_a(lauf(B.T_lang, ampel_lang, VARIANTEN)), *map(zu_a, doppelt), zu_a(wie_a)]))


def durchlauf(B: Bank, saaten: list, paket: int = 50, sag=None, **wie) -> dict:
    """Die ganze Suche mit Ampeln aus gewürfelten Kursen, je Saat einmal. wie: Vorwissen (`wissen`, `vorlauf`, `blind`), ohne Angabe Würfel-Ampeln."""
    teile, W = [], B.wuerfel
    for i in range(0, len(saaten), paket):
        L = W.pfade(saaten[i:i + paket])
        an, n = W.ampeln(L, **wie), np.stack([W.ampel(W.m[NASDAQ], L[NASDAQ], a, z, **wie) for a, z in ARTEN], 1)
        teile.append({**auf_maerkten(B.T, B.lern_einbrueche, am_handelstag(B.orte, an)), **im_etf(B, *am_handelstag([B.etf, B.lang], [n, n])), "abstand": abstand(W.m[:ZEHN], an)})
        if sag:
            sag(f"{min(i + paket, len(saaten))} von {len(saaten)}")
    return {k: np.concatenate([x[k] for x in teile], -1) for k in teile[0]}


def anteil(null: np.ndarray, wert) -> np.ndarray:
    """p = (1 + Zahl der Ziehungen, die mindestens so gut sind) / (1 + Ziehungen)."""
    null = np.sort(np.asarray(null))
    return (1 + len(null) - np.searchsorted(null, np.asarray(wert) - 1e-12)) / (1 + len(null))


def zweimal(x: dict, m: dict) -> np.ndarray:
    """(V, D) Für Probe 2: Wie viel besser als die mittlere Würfel-Ampel derselben Variante? Der kleinere Wert aus bis 2012 und 2013–2020."""
    return np.minimum(*(np.subtract(x[k], m[k][:, None]) for k in ("bis2012", "ab2013")))


def massstaebe(null: dict) -> dict:
    """Was die ganze Suche mit Würfel-Ampeln erreicht. probe1: bester glatter Wert bis 2012. probe2: `zweimal` beim Gewählten. Dazu je Variante die Mitte der Würfel-Ampeln."""
    g, k = waehle(null["bis2012"])
    m = dict(probe1=g.max(0), wahl=k, **{a: np.median(null[a], 1) for a in ("bis2012", "ab2013", "ohne_corona")})
    return dict(m, probe2=zweimal(null, m)[k, np.arange(len(k))])


def urteil(x: dict, m: dict) -> np.ndarray:
    """Die Bedingungen für jede Variante: (BEDINGUNGEN, V, D). Probe 1 vergleicht ihren glatten Wert mit dem besten jeder Würfel-Suche. Ohne ETF-Rechnung fehlen die letzten zwei."""
    u = [x["breit"], anteil(m["probe1"], waehle(x["bis2012"])[0]) <= ERLAUBT, anteil(m["probe2"], zweimal(x, m)) <= ERLAUBT,
         np.logical_and(x["ohne_einbruch"] > 0, x["ohne_corona"] > m["ohne_corona"][:, None])]
    return np.stack(u + ([x["gates"].all(0), (x["calmar"] > 1).all(0)] if "gates" in x else []))


# ---------------------------------------------------------------------------
# 7 Eichung: Kommen Ampeln mit Vorwissen durch, und Ampeln ohne Können nicht?
STUFEN = [(w, 0) for w in (0.025, 0.05, 0.1, 0.2, 1.0)] + [(w, 10) for w in (0.05, 0.1, 0.2)]              # (Vorwissen, blinde Tage nach einem neuen Tief)


def bilanz(x: dict, m: dict) -> dict:
    """Wie viele Suchen bestehen welche Bedingung? Es zählt die jeweils gewählte Variante."""
    k, u = waehle(x["bis2012"])[1], urteil(x, m)
    d = np.arange(len(k))
    w = u[:, k, d]
    return dict(zahl=len(k), bestehen=dict(zip(BEDINGUNGEN, w.mean(1).tolist())), weiss_etwas=w[:WISSEN].all(0).mean(), lohnt_sich=w[WISSEN:].all(0).mean(), alles=w.all(0).mean(),
                irgendeine=u.all(0).any(0).mean(), gates=dict(zip(GATES, x["gates"][:, k, d].mean(1).tolist())), zu_a=dict(zip(ZU_A, (x["calmar"][:, k, d] > 1).mean(1).tolist())),
                vorsprung=[float(np.median(x[a][k, d])) for a in ("bis2012", "ab2013")], abstand=np.median(x["abstand"], -1).tolist(), gewaehlt=np.bincount(k, minlength=len(P)).tolist())


def eichen(B: Bank, null: dict, sag=print) -> dict:
    m, out = massstaebe(null), {"gewürfelt": bilanz(null, massstaebe(null))}
    for nr, (w, b) in enumerate(STUFEN):
        x = durchlauf(B, [[SAAT, 3, nr, d] for d in range(ERFUNDENE if w < 1 else 1)], wissen=w, blind=b)          # bei vollem Wissen würfelt nichts mehr
        out[f"{w}{', blind' if b else ''}"] = e = bilanz(x, m)
        sag(w, b, {a: e[a] for a in ("weiss_etwas", "lohnt_sich", "alles", "vorsprung")})
    return out


_Q: dict = {}                                                    # Länge der Stücke -> Quelle der Zufallsmärkte, je Prozess einmal gebaut


def eine_welt(auftrag: tuple) -> dict:
    """Die 24 echten Regeln auf einem Zufallsmarkt (zufall.Quelle, Stücke von 4 Wochen oder 1 Woche). Dort weiß keine Ampel etwas. Verglichen wird wie auf den echten
    Märkten, mit 59 Würfel-Ampeln: p = Platz der echten Ampel unter den 60."""
    wochen, nr, gefaelle, ziehungen = auftrag
    if wochen not in _Q:
        Q = _Q[wochen] = Quelle(branchen.dazu(daten.reihen()), "zufall", namen=REIHE)
        Q.block = 7 * wochen
        Q.bloecke = np.arange(Q.t0, Q.ende + 1, Q.block)
        Q._ziele()
    R = _Q[wochen].mische(np.random.default_rng([SAAT, 4, wochen, nr]))
    B = Bank(R, Quelle(R, "zufall", namen=REIHE), gefaelle, etf=False)
    W = B.wuerfel
    W.einstellen([SAAT, 5, wochen, nr, 1], D=20, runden=4)
    x = auf_maerkten(B.T, B.lern_einbrueche, am_handelstag(B.orte, [np.concatenate(y, 2) for y in zip(W.echt(), W.ampeln(W.pfade([[SAAT, 5, wochen, nr, 0, d] for d in range(ziehungen)])))]))
    m, (g, k) = massstaebe(x), waehle(x["bis2012"])
    wert, k = g[k[0], 0], int(k[0])                              # Platz 0 ist die echte Ampel
    return dict(wochen=wochen, nummer=nr, kandidat=k, einbrueche=len(B.einbrueche), vorsprung=[float(x[a][k, 0]) for a in ("bis2012", "ab2013")], breit=bool(x["breit"][k, 0]),
                p1=anteil(m["probe1"][1:], wert), p2=anteil(m["probe2"][1:], m["probe2"][0]), ohne=bool(x["ohne_einbruch"][k, 0] > 0 and x["ohne_corona"][k, 0] > m["ohne_corona"][k]))


def fehlalarm(welten: list[dict]) -> dict:
    """Wie oft besteht eine Suche, obwohl es nichts zu finden gibt?"""
    out = {}
    for w in sorted({x["wochen"] for x in welten}):
        y = [x for x in welten if x["wochen"] == w]
        je = {"1 breit": [x["breit"] for x in y], "2 Probe 1": [x["p1"] <= ERLAUBT for x in y], "2 Probe 2": [x["p2"] <= ERLAUBT for x in y], "3 kein Einbruch trägt es allein": [x["ohne"] for x in y]}
        out[f"{w} Wochen" if w > 1 else "1 Woche"] = dict(zahl=len(y), bestehen={a: float(np.mean(b)) for a, b in je.items()}, weiss_etwas=float(np.all(list(je.values()), 0).mean()))
    return out


# ---------------------------------------------------------------------------
# 8 Die echten Varianten
ALLE = VARIANTEN + IMMER + [HALTEN]                              # Nummer 24 bis 29: im Einbruch immer, ohne Ampel. Nummer 30: immer voll
ALLE_WELCHE = WELCHE + [len(AMPELN)] * (len(IMMER) + 1)


def _mit_immer(orte: list[Ort]) -> list[np.ndarray]:
    return echte_ampeln(orte, DREI + [("immer", 0)])


def ohne_ampel(taktik: dict) -> dict:
    """Dieselbe Regel, aber die Ampel steht immer auf Grün: in der ganzen Phase mindestens dieser Anteil, mit derselben Bremse. Nur zum Vergleich."""
    return {**taktik, "erholung_a": {**taktik["erholung_a"], "ampel": "immer", "zahl": ZAHL["immer"]}}


def _tage(ab: int, bis: int) -> list[str]:
    return [str(daten.datum(t).date()) for t in (ab, bis)]


def lernen(R: dict, null: dict) -> dict:
    """Alle 24 bis 2012. Alle Kurse danach sind weggeschnitten. Am Ende steht der Kandidat fest."""
    fehler = zukunft.pruefe(VARIANTEN, zwanzig_koerbe, R)
    if fehler:
        raise AssertionError(f"Blick in die Zukunft: {fehler}")
    X = branchen.dazu(R)
    X = {n: X[n].bis(daten.tag(LERNEN_BIS)) for n in REIHE}
    orte, m, V, W = zwanzig_orte(X), massstaebe(null), len(VARIANTEN), Wuerfel(X)
    wann = einbrueche(orte[:ZEHN])
    x = {a: b[..., 0] for a, b in auf_maerkten(Tafel(orte, wann), list(range(1, len(wann) + 1)), _mit_immer(orte), ALLE, ALLE_WELCHE, genau=True).items()}
    g, k = (y[..., 0] for y in waehle(x["bis2012"][:V, None]))
    k = int(k)
    gruen_rot = abstand(W.m[:ZEHN], [y[:, :, 0] for y in W.echt()])[0]
    zeilen = [dict(name=name(t) if v < len(ALLE) - 1 else "Halten", vorsprung=x["bis2012"][v], haelften=x["halb"][:, v].tolist(), maerkte_plus=int((x["ganz"][:ZEHN, v] > 0).sum()),
                   maerkte=dict(zip([o.name for o in orte], x["ganz"][:, v].tolist())), ohne_besten_einbruch=x["ohne_einbruch"][v], einbrueche=x["beitrag"][1:, v].tolist(),
                   **(dict(glatt=g[v], p_allein=anteil(null["bis2012"][v], x["bis2012"][v]), zufall_mitte=m["bis2012"][v]) if v < V else {})) for v, t in enumerate(ALLE)]
    return dict(kandidat=k, bester=int(g.argmax()), varianten=zeilen, einbrueche=[_tage(*y) for y in wann], probe1=anteil(m["probe1"], g[k]), probe1_a=anteil(m["probe1"], 0.0),
                probe1_halten=anteil(m["probe1"], x["bis2012"][-1]), breit=bool(x["breit"][k]), breit_zufall=float(null["breit"][m["wahl"], np.arange(len(m["wahl"]))].mean()),
                abstand={a: dict(wert=gruen_rot[i], zufall_mitte=np.median(null["abstand"][0, i]), p=anteil(null["abstand"][0, i], gruen_rot[i])) for i, a in enumerate(AMPELN)})


def zwanzig_koerbe(R: dict) -> list[Korb]:
    return [o.korb for o in zwanzig_orte(R)]


def zwei_koerbe(R: dict) -> list[Korb]:
    return [o.korb for o in pruef_orte(R)]


ABSCHNITTE = {"US-Gesamtmarkt": [("1929–1932", "1929-09-01", "1932-12-31"), ("1937/38", "1937-03-01", "1938-12-31"), ("1973/74", "1973-01-01", "1975-03-31"), ("1987", "1987-08-01", "1988-03-31")],
              "Nasdaq in Euro 1972–2020": [("1973/74", "1973-01-01", "1975-03-31"), ("1987", "1987-08-01", "1988-03-31"), ("1990", "1990-07-01", "1991-03-31"), ("2000–2003", "2000-03-01", "2003-06-30"),
                                           ("2007–2009", "2007-10-01", "2009-12-31"), ("2011", "2011-07-01", "2012-03-31")],
              "ETF 2013–2020": [("2015/16", "2015-08-01", "2016-10-31"), ("2018/19", "2018-10-01", "2019-06-30"), ("2020", "2020-02-01", "2020-06-30")]}


def in_krisen(orte: list[Ort], wer: dict) -> dict:
    """Ergebnis und größter Rücksetzer in den bekannten Einbrüchen, aus durchlaufenden Konten: {Ort: {Abschnitt: {Name: (Ergebnis, Rücksetzer)}}}."""
    out = {}
    for o in orte:
        von, bis = daten.datum(o.tage[0]), daten.datum(o.tage[-1])
        konten = {n: pruefung.konto(gewichte(t, o.korb), o.korb, von, bis, schwelle(t)) for n, t in wer.items()}
        konten["Halten"] = pruefung.konto(pruefung.fest(o.korb, [o.korb.kern]), o.korb, von, bis, 0.0)
        out[o.name] = {titel: {n: vergleich.im_abschnitt(k, a, b) for n, k in konten.items()} for titel, a, b in ABSCHNITTE[o.name] if daten.tag(a) > o.tage[0]}
    return out


def wie_a(o: Ort, taktik: dict, von: str, bis: str) -> dict:
    """Kennzahlen, wenn in diesem Zeitfenster dasselbe gilt wie bei A."""
    t = o.korb.welt.tage
    W = np.where(np.logical_and(t >= daten.tag(von), t <= daten.tag(bis))[:, None], gewichte(A, o.korb), gewichte(taktik, o.korb))
    return _kurz(pruefung.konto(W, o.korb, daten.datum(o.tage[0]), daten.datum(o.tage[-1]), schwelle(taktik)))


def je_markt(orte: list[Ort], wer: dict) -> dict:
    """Kennzahlen in jedem Markt über seine ganze Zeit bis 2020, in seiner Währung: {Markt: {Name: {monat, dd, calmar}}}."""
    return {o.name: {n: {x: y for x, y in pruefung.konto(gewichte(t, o.korb), o.korb, daten.datum(o.tage[0]), daten.datum(o.tage[-1]), schwelle(t)).items() if x in ("monat", "dd", "calmar")}
                     for n, t in wer.items()} for o in orte}


def wuerfel_beim_nasdaq(null: dict, zu_a: np.ndarray, gates: np.ndarray, k: int) -> dict:
    """Nur zur Einordnung: Wie oft sehen Würfel-Ampeln beim Nasdaq so gut aus? zu_a (ZU_A, V), gates (GATES, V) = die echten Varianten."""
    so_gut = (null["calmar"][:2] >= zu_a[:2, k, None, None]).all(0)                          # ETF und lange Zeit zugleich mindestens so weit vor A wie der Kandidat
    besser = np.logical_and((null["calmar"] > 1).all(0), null["gates"].all(0))                # Bedingung 4 und 5
    return dict(so_gut=float(so_gut[k].mean()), so_gut_eine_der_24=float(so_gut.any(0).mean()), besser=float(besser[k].mean()), besser_eine_der_24=float(besser.any(0).mean()),
                besser_zahl=float(besser.sum(0).mean()), besser_echt=int(np.logical_and((zu_a > 1).all(0), gates.all(0)).sum()))


def eingriffe(o: Ort, taktik: dict) -> dict:
    """Wann will die Taktik mehr als A? Anteil der Tage, wie viele Male, um wie viele Punkte. je: für jeden Eingriff der erste Tag, die Zahl der Tage und
    wie viele Prozentpunkte er mehr brachte als A, gezählt bis zum Tag nach dem letzten (dann ist verkauft)."""
    W = [gewichte(t, o.korb) for t in (taktik, A)]
    d = np.subtract(*W)[o.s, o.korb.kern]
    an = d > 1e-12
    wechsel = np.flatnonzero(np.diff(an.astype(int), prepend=0, append=0))                   # Anfang, Ende, Anfang, Ende, ... (Ende = erster Tag danach)
    k = [np.append(1.0, pruefung.konto(w, o.korb, daten.datum(o.tage[0]), daten.datum(o.tage[-1]), schwelle(taktik))["_konto"]) for w in W]
    mehr_als_a = np.subtract(*(np.divide(x[1:], x[:-1]) for x in k))
    return dict(tage=float(an.mean()), zahl=int(an.sum()), male=len(wechsel) // 2, punkte=100 * float(d[an].mean()) if an.any() else 0.0,
                je=[(str(daten.datum(o.tage[a]).date()), int(b - a), 100 * float(mehr_als_a[a:b + 1].sum())) for a, b in zip(wechsel[::2], wechsel[1::2])])


def pruefen(R: dict, null: dict, wahl: dict) -> dict:
    """Einmal: der Kandidat 2013–2020 und in der langen Zeit, daneben A, Halten und dieselbe Regel ohne Ampel. Dann die anderen zur Ansicht."""
    fehler = zukunft.pruefe(VARIANTEN, zwei_koerbe, R)
    if fehler:
        raise AssertionError(f"Blick in die Zukunft: {fehler}")
    k, V, m, B = wahl["kandidat"], len(VARIANTEN), massstaebe(null), Bank(R)
    x = auf_maerkten(B.T, B.lern_einbrueche, _mit_immer(B.orte), ALLE, ALLE_WELCHE, genau=True)
    e = im_etf(B, *(echte_ampeln([o], ARTEN)[0] for o in (B.etf, B.lang)))
    u = urteil({**{a: x[a][:V] for a in ("bis2012", "ab2013", "breit", "ohne_einbruch", "ohne_corona")}, **e}, m)[..., 0]
    x, doppelt = {a: b[..., 0] for a, b in x.items()}, zweimal({a: x[a][:V] for a in ("bis2012", "ab2013")}, m)[:, 0]
    wer, orte = {"Kandidat": VARIANTEN[k], "ohne Ampel": ohne_ampel(VARIANTEN[k]), "A": A}, (B.etf, B.lang)
    ohne = auf_maerkten(B.T, B.lern_einbrueche, _mit_immer(B.orte), [wer["ohne Ampel"]], [len(AMPELN)], genau=True)
    gates = {n: pruefung.gates(FAMILIE_GATES, t, B.etf.korb, *pruefung.PRUEFEN) for n, t in wer.items() if n != "A"}
    start = {n: vergleich.startmonate(B.etf.korb, t, "2011-01", "2018-01", pruefung.PRUEFEN[1]) for n, t in wer.items()}
    einzeln = [(o, rechne(T, *soll_aus(T, ALLE, _mit_immer([o]), ALLE_WELCHE), genau=True)) for o, T in ((B.etf, B.T_etf), (B.lang, B.T_lang))]
    gruen_rot = abstand(B.wuerfel.m[:ZEHN], [y[:, :, 0] for y in B.wuerfel.echt()])[1]
    zeilen = [dict(name=name(t) if v < len(ALLE) - 1 else "Halten", ab2013=x["ab2013"][v], ohne_corona=x["ohne_corona"][v], maerkte_neu=dict(zip([o.name for o in B.orte], x["neu"][:, v].tolist())),
                   calmar=[y["calmar"][0, v, 0] for _, y in einzeln], monat=[100 * (y["jahresende"][-1, 0, v, 0] ** (1 / (12 * o.jahre)) - 1) for o, y in einzeln], dd=[-100 * y["dd"][0, v, 0] for _, y in einzeln],
                   orders_jahr=[y["orders"][0, v, 0] / o.jahre for o, y in einzeln], einbrueche=x["beitrag"][1:, v].tolist(),
                   **(dict(p_neu=anteil(null["ab2013"][v], x["ab2013"][v]), zufall_mitte=m["ab2013"][v], zufall_mitte_ohne_corona=m["ohne_corona"][v], bedingungen=u[:, v].tolist(), zu_a=e["calmar"][:, v, 0].tolist(),
                           gates=e["gates"][:, v, 0].tolist(), zufall_ueber_a=[float((null["calmar"][j, v] > 1).mean()) for j in range(len(ZU_A))]) if v < V else {})) for v, t in enumerate(ALLE)]
    fremd = {n: float(min(x["bis2012"][v] - m["bis2012"][k], x["ab2013"][v] - m["ab2013"][k])) if v is not None else float(min(-m["bis2012"][k], -m["ab2013"][k])) for n, v in (("a", None), ("halten", len(ALLE) - 1))}
    d = dict(orte={o.name: _an_einem_ort(o, wer) for o in orte}, gates=gates, varianten=zeilen, ohne_ampel=dict(bis2012=ohne["bis2012"][0, 0], ab2013=ohne["ab2013"][0, 0], einbrueche=ohne["beitrag"][1:, 0, 0].tolist()), einbrueche=[_tage(*y) for y in B.einbrueche] + [list(CORONA)],
             probe2=anteil(m["probe2"], doppelt[k]), probe2_wert=doppelt[k], **{f"probe2_{n}": anteil(m["probe2"], w) for n, w in fremd.items()},
             nachbarn={n: dict(zahl=len(g["nachbarn"]), ueber_halten=sum(q["calmar"] > g["massstab"]["halten"]["calmar"] for q in g["nachbarn"])) for n, g in gates.items()},
             startmonate={n: dict(zahl=q["zahl"], gate=q["gate"], doppelt=q["gate_doppelte_kosten"], ueber_a=sum(y[0] > start["A"]["je_start"][j][0] for j, y in q["je_start"].items())) for n, q in start.items()},
             wie_a={n: {f: wie_a(B.etf, t, *z) for f, z in (("Februar bis April 2020", ("2020-02-01", "2020-04-30")), ("Februar bis Juni 2020", CORONA))} for n, t in wer.items() if n != "A"},
             je_markt=je_markt(B.orte[:ZEHN], {n: wer[n] for n in ("Kandidat", "A")}), wuerfel_nasdaq=wuerfel_beim_nasdaq(null, e["calmar"][..., 0], e["gates"][..., 0], k),
             krisen=in_krisen([B.orte[0], B.lang, B.etf], wer), eingriffe={o.name: eingriffe(o, VARIANTEN[k]) for o in (*orte, *B.orte[:ZEHN])}, zins=mit_zins(R, wer),
             abstand={a: dict(wert=gruen_rot[i], zufall_mitte=np.median(null["abstand"][1, i]), p=anteil(null["abstand"][1, i], gruen_rot[i])) for i, a in enumerate(AMPELN)})
    d["bedingungen"] = dict(zip(BEDINGUNGEN, (bool(y) for y in u[:, k])))
    if d["bedingungen"]["4 alle Gates"] != gates["Kandidat"]["bestanden"]:
        raise AssertionError("Schneller Rechner und pruefung.gates sind sich nicht einig.")
    d["offene_spuren"] = [name(VARIANTEN[v]) for v in range(V) if v != k and u[:, v].all()]
    d["weiss_etwas"], d["lohnt_sich"] = bool(u[:WISSEN, k].all()), bool(u[WISSEN:, k].all())
    d["siegel"] = "darf geöffnet werden, entscheidet der Auftraggeber" if u[:, k].all() else "zu"
    return d


# ---------------------------------------------------------------------------
# 9 Schritte
def angemeldet() -> bool:
    with PROTOKOLL.open(encoding="utf-8", newline="") as f:
        return any(z["familie"] == IM_PROTOKOLL for z in csv.DictReader(f, delimiter=";"))


def _sag(*x):
    print(*x, flush=True)


def _null() -> dict:
    with np.load(protokoll.ordner(FAMILIE) / "ziehungen.npz") as d:
        return {k: d[k] for k in d.files}


def schritt_eichen() -> dict:
    """Erst die Würfel-Ampeln einstellen, dann 2.000 ganze Suchen mit ihnen, dann die erfundenen Ampeln."""
    B = Bank(daten.reihen())
    probe = B.wuerfel.einstellen([SAAT, 2])
    null = durchlauf(B, [[SAAT, 1, i] for i in range(ZIEHUNGEN)], sag=_sag)
    np.savez_compressed(protokoll.ordner(FAMILIE) / "ziehungen.npz", **null)
    m, e = massstaebe(null), eichen(B, null, _sag)
    return dict(gefaelle={a: x.tolist() for a, x in B.wuerfel.gefaelle.items()}, haeufigkeit={a: {b: y.tolist() for b, y in x.items()} for a, x in probe.items()},
                einbrueche=[_tage(*x) for x in B.einbrueche], stufen=e, grenzen={n: [float(np.median(m[n])), float(np.quantile(m[n], 1 - ERLAUBT))] for n in ("probe1", "probe2")},
                passt=bool(min(e["0.1"]["bestehen"][b] for b in BEDINGUNGEN[:WISSEN]) >= 0.8 and e["1.0"]["alles"] == 1))


def schritt_fehlalarm() -> dict:
    e = protokoll.lade(FAMILIE, "eichen")
    if not e:
        raise SystemExit("Erst `eichen`: Die Zufallsmärkte beginnen mit der Einstellung der Würfel-Ampeln von dort.")
    fertig = protokoll.lade(FAMILIE, "fehlalarm_teil") or []
    offen = [(w, nr, e["gefaelle"], 59) for nr in range(WELTEN) for w in (4, 1) if (w, nr) not in {(x["wochen"], x["nummer"]) for x in fertig}]
    with ProcessPoolExecutor(2) as ex:
        for i, x in enumerate(ex.map(eine_welt, offen), 1):
            fertig.append(x)
            if i % 20 == 0 or i == len(offen):
                protokoll.speichere(FAMILIE, "fehlalarm_teil", fertig)
                _sag(f"{len(fertig)} von {2 * WELTEN}", {a: round(y["bestehen"]["2 Probe 1"], 3) for a, y in fehlalarm(fertig).items()})
    return fehlalarm(fertig)


def schritt_lernen() -> dict:
    if not angemeldet():
        raise SystemExit("Erst anmelden (suchprotokoll.csv), dann rechnen.")
    e = protokoll.lade(FAMILIE, "eichen")
    if not (e and e["passt"] and protokoll.lade(FAMILIE, "fehlalarm")):
        raise SystemExit("Erst `eichen` und `fehlalarm`: Ohne passende Probe wird keine echte Variante gerechnet.")
    d = lernen(daten.reihen(), _null())
    protokoll.aufschreiben(FAMILIE, "lernen", VARIANTEN, lernen=[z["vorsprung"] for z in d["varianten"][:len(VARIANTEN)]])
    return d


def schritt_pruefen() -> dict:
    wahl = protokoll.lade(FAMILIE, "lernen")
    if not wahl:
        raise SystemExit("Erst `lernen`: Der Kandidat muss feststehen, bevor 2013–2020 gerechnet wird.")
    return pruefen(daten.reihen(), _null(), wahl)


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    schritte = {"eichen": schritt_eichen, "fehlalarm": schritt_fehlalarm, "lernen": schritt_lernen, "pruefen": schritt_pruefen}
    schritt = sys.argv[1] if len(sys.argv) > 1 else ""
    if schritt in schritte:
        protokoll.speichere(FAMILIE, schritt, schritte[schritt]())
        print(f"gespeichert: {protokoll.ordner(FAMILIE) / schritt}.json")
        return 0
    if schritt == "text":
        from sim.suche import runde12_text
        print(runde12_text.text())
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
