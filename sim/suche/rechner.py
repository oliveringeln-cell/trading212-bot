"""Rechner: aus Zielgewichten wird ein Kontoverlauf.

Ablauf an jedem Handelstag t (das Zielgewicht kennt nur Schlusskurse vor t):
  1. Die Positionen laufen über Nacht bis zum Handelskurs (Eröffnung, sonst Schluss, siehe daten.py).
  2. Je Anlage: Ist-Anteil gegen Soll-Anteil. Gehandelt wird nur, wenn beide mehr als die Handelsschwelle auseinander
     liegen. Ausnahme: Ist das Soll 0, wird immer alles verkauft. Leeres Soll (NaN) = heute keine Entscheidung.
  3. Zuerst die Verkäufe, dann die Käufe, nie mehr als Geld da ist. Kosten = halbe Rundreise auf jeden Betrag.
  4. Danach laufen die Positionen bis zum Schluss.
Bargeld bringt 0 %. Kein Hebel (Summe der Zielgewichte höchstens 1), kein Leerverkauf.

`lauf` rechnet viele Taktiken auf vielen Welten gleichzeitig, `einfach` ist die langsame Schleife zur Gegenprobe.
"""
from __future__ import annotations

import numpy as np

from sim.suche.daten import datum, kalender

KOSTEN = 0.1                     # % je Rundreise (EUR-ETF an Xetra)
REST = 1e-9                      # Bleibt vom Bargeld ein Rechenrest von 1e-17 übrig, wird er „gekauft“ und später „verkauft“. Das ist kein
#                                  Verkauf, und wie oft es passiert, hängt vom Prozessor ab. Gezählt wird erst ab diesem Anteil vom Konto.


# ---------------------------------------------------------------------------
class Stapel:
    """Mehrere Welten in einer Tafel, hinten bündig (kürzere beginnen später). Fehlende Anlagen-Spalten bleiben leer."""

    def __init__(self, koerbe: list):
        self.koerbe = koerbe
        self.T = max(k.welt.T for k in koerbe)
        self.K = max(k.welt.K for k in koerbe)
        A = len(koerbe)
        self.on, self.idt = np.ones((self.T, A, self.K)), np.ones((self.T, A, self.K))
        self.ab = [self.T - k.welt.T for k in koerbe]
        for a, k in enumerate(koerbe):
            self.on[self.ab[a]:, a, :k.welt.K], self.idt[self.ab[a]:, a, :k.welt.K] = k.welt.on, k.welt.idt

    def tafel(self, V: int) -> np.ndarray:
        return np.zeros((self.T, len(self.koerbe), V, self.K))

    def eintragen(self, W: np.ndarray, a: int, v: int, w: np.ndarray) -> None:
        """Gewichte w (T der Welt, K der Welt) von Korb a und Taktik v in die Tafel schreiben."""
        W[self.ab[a]:, a, v, :w.shape[1]] = w


def stapeln(koerbe: list) -> list[Stapel]:
    """Einzelmärkte in einen Stapel (dafür gibt es eine schnellere Schleife), Körbe mit mehreren Anlagen in einen zweiten."""
    eins, mehr = [k for k in koerbe if k.welt.K == 1], [k for k in koerbe if k.welt.K > 1]
    return [Stapel(x) for x in (eins, mehr) if x]


def lauf(on, idt, W, schwelle, kosten: float = KOSTEN):
    """Schnelle Rechnung. on, idt: (T,A,K), W: (T,A,V,K), schwelle: Zahl oder (V,) in Anteilen (0,10 = 10 Punkte).
    Gibt (Konto zum Schluss (T,A,V), Umsatz (T-Summe) (A,V), Zahl der Verkäufe (A,V)) zurück."""
    T, A, V, K = W.shape
    c2 = kosten / 200.0
    h = np.broadcast_to(np.asarray(schwelle, float), (V,)).reshape(1, V)
    if K == 1:
        return _lauf1(on[:, :, 0], idt[:, :, 0], W[..., 0], h, c2)
    H, bar = np.zeros((A, V, K)), np.ones((A, V))
    E = np.empty((T, A, V))
    umsatz, verk = np.zeros((A, V)), np.zeros((A, V), int)
    h = h[..., None]
    with np.errstate(invalid="ignore"):
        for t in range(T):
            H *= on[t][:, None, :]
            G = bar + H.sum(-1)
            w = W[t]
            D = w * G[..., None] - H
            tun = (np.abs(D) > h * G[..., None]) | ((w == 0) & (H > 0))
            if tun.any():
                D = np.where(tun, D, 0.0)
                ab = np.minimum(D, 0.0)
                zu = np.maximum(D, 0.0)
                bar -= ab.sum(-1) * (1 - c2)
                H += ab
                bedarf = zu.sum(-1) * (1 + c2)
                f = np.where(bedarf > bar, np.maximum(bar, 0.0) / np.where(bedarf > 0, bedarf, 1.0), 1.0)
                zu *= f[..., None]
                H += zu
                bar -= bedarf * f
                umsatz += (zu.sum(-1) - ab.sum(-1)) / G
                verk += (ab < -REST * G[..., None]).sum(-1)
            H *= idt[t][:, None, :]
            E[t] = bar + H.sum(-1)
    return E, umsatz, verk


def _lauf1(on, idt, W, h, c2):
    """Wie `lauf`, für Welten mit nur einer Anlage."""
    T, A, V = W.shape
    H, bar = np.zeros((A, V)), np.ones((A, V))
    E = np.empty((T, A, V))
    umsatz, verk = np.zeros((A, V)), np.zeros((A, V), int)
    with np.errstate(invalid="ignore"):
        for t in range(T):
            H *= on[t][:, None]
            G = bar + H
            w = W[t]
            D = w * G - H
            tun = (np.abs(D) > h * G) | ((w == 0) & (H > 0))
            if tun.any():
                D = np.where(tun, D, 0.0)
                ab = np.minimum(D, 0.0)
                zu = np.maximum(D, 0.0)
                bar -= ab * (1 - c2)
                H += ab
                zu = np.minimum(zu, np.maximum(bar, 0.0) / (1 + c2))
                H += zu
                bar -= zu * (1 + c2)
                umsatz += (zu - ab) / G
                verk += ab < -REST * G
            H *= idt[t][:, None]
            np.add(bar, H, out=E[t])
    return E, umsatz, verk


def lauf_selten(on, idt, tage, ziele, schwelle, kosten: float = KOSTEN, gehandelt: list | None = None):
    """Dasselbe Ergebnis wie `lauf`, nur viel schneller, wenn selten entschieden wird (Suche 4: einmal im Monat). Zwischen zwei
    Entscheidungen ändert sich keine Stückzahl, das Konto ist dort einfach Bargeld plus Stück mal Kurs.
    on, idt: (T,K) EINER Welt. tage: Nummern der Tage mit Entscheidung, aufsteigend. ziele: (Entscheidungen,V,K), ohne leere Felder.
    gehandelt: leere Liste, bekommt je Entscheidung ein Feld (V,K): Wurde diese Anlage gehandelt?
    Gibt (Konto zum Schluss (T,V), Umsatz (V,), Zahl der Verkäufe (V,)) zurück."""
    T, (_, V, K) = len(on), ziele.shape
    c2 = kosten / 200.0
    h = np.broadcast_to(np.asarray(schwelle, float), (V,))[:, None]
    schluss = np.cumprod(on * idt, axis=0)
    handel = np.divide(schluss, idt)                                        # Kurs, zu dem an diesem Tag gehandelt wird. Nicht `schluss / idt`: Mit altem
    #                                                                         numpy unter Python 3.14 stünden danach auch in schluss Handelskurse (fallen.md)
    stueck, bar = np.zeros((V, K)), np.ones(V)
    E, umsatz, verk = np.ones((T, V)), np.zeros(V), np.zeros(V, int)
    for j, t in enumerate(tage):
        H = stueck * handel[t]
        G = bar + H.sum(1)
        w = ziele[j]
        D = w * G[:, None] - H
        tun = (np.abs(D) > h * G[:, None]) | ((w == 0) & (H > 0))
        if gehandelt is not None:
            gehandelt.append(tun)
        if tun.any():
            D = np.where(tun, D, 0.0)
            ab, zu = np.minimum(D, 0.0), np.maximum(D, 0.0)
            bar = bar - ab.sum(1) * (1 - c2)
            bedarf = zu.sum(1) * (1 + c2)
            f = np.where(bedarf > bar, np.maximum(bar, 0.0) / np.where(bedarf > 0, bedarf, 1.0), 1.0)
            zu *= f[:, None]
            stueck = np.where(tun, (H + ab + zu) / handel[t], stueck)       # ganz verkauft bleibt genau 0
            bar = bar - bedarf * f
            umsatz += (zu.sum(1) - ab.sum(1)) / G
            verk += (ab < -REST * G[:, None]).sum(1)
        ende = tage[j + 1] if j + 1 < len(tage) else T
        E[t:ende] = bar + schluss[t:ende] @ stueck.T
    return E, umsatz, verk


def einfach(on, idt, W, schwelle: float, kosten: float = KOSTEN, notbremse: tuple | None = None) -> dict:
    """Langsame Schleife für EINE Taktik auf EINER Welt: on, idt, W je (T,K). Absichtlich ohne Vektoren.

    notbremse = (Anteil unter dem Hoch, Pause in Handelstagen): Liegt das Konto zum Schluss so weit unter dem Hoch, wird
    zum nächsten Handelskurs alles verkauft. Nach der Pause geht es weiter, das Hoch zählt ab dann neu.
    """
    T, K = len(W), len(W[0])
    c2 = kosten / 200.0
    H, bar = [0.0] * K, 1.0
    konto, auftraege, umsatz, verk = [], [], 0.0, 0
    hoch, pause, ausgeloest, letztes_soll = 1.0, 0, [], [0.0] * K
    for t in range(T):
        G = bar
        for k in range(K):
            H[k] *= float(on[t][k])
            G += H[k]
        soll = [float(x) for x in W[t]]
        for k in range(K):
            if soll[k] == soll[k]:
                letztes_soll[k] = soll[k]
        if pause > 0:                                   # Notbremse aktiv: alles raus
            soll = [0.0] * K
            pause -= 1
            if pause == 0:
                hoch = None                             # morgen neu einsteigen, neues Hoch
        elif hoch is None:
            soll, hoch = list(letztes_soll), G          # Wiedereinstieg nach der letzten gültigen Entscheidung
        kauf = [0.0] * K
        for k in range(K):
            if soll[k] != soll[k]:
                continue
            d = soll[k] * G - H[k]
            if abs(d) > schwelle * G or (soll[k] == 0 and H[k] > 0):
                if d < 0:
                    bar += -d * (1 - c2)
                    H[k] += d
                    umsatz += -d / G
                    verk += int(-d > REST * G)
                    auftraege.append((t, k, d / G))
                elif d > 0:
                    kauf[k] = d
        bedarf = sum(kauf) * (1 + c2)
        f = max(bar, 0.0) / bedarf if bedarf > max(bar, 0.0) else 1.0
        for k in range(K):
            if kauf[k] > 0:
                H[k] += kauf[k] * f
                bar -= kauf[k] * f * (1 + c2)
                umsatz += kauf[k] * f / G
                auftraege.append((t, k, kauf[k] * f / G))
        E = bar
        for k in range(K):
            H[k] *= float(idt[t][k])
            E += H[k]
        konto.append(E)
        if notbremse and pause == 0 and hoch is not None:
            hoch = max(hoch, E)
            if E <= hoch * (1 - notbremse[0]):
                ausgeloest.append(t)
                pause = notbremse[1]
    return dict(konto=np.array(konto), umsatz=umsatz, verkaeufe=verk, auftraege=auftraege, ausgeloest=ausgeloest)


# ---------------------------------------------------------------------------
# Vergleichsmaßstäbe
def halten_gewichte(korb) -> np.ndarray:
    """Alle erlaubten Risiko-Anlagen zu gleichen Teilen, am ersten Handelstag des Jahres wieder angeglichen.
    Bei nur einer Anlage ist das einfaches Halten."""
    w = korb.welt
    jahr = kalender(w.tage).year.to_numpy()
    neu = np.concatenate([[True], jahr[1:] != jahr[:-1]])
    da = w.da & korb.risiko
    # eine Anlage kommt erst dazu, wenn es sie am Vortag schon gab
    da = np.concatenate([da[:1], da[:-1] & da[1:]])
    n = da.sum(1, keepdims=True)
    W = np.where(da, 1.0 / np.maximum(n, 1), 0.0)
    if korb.risiko.sum() == 1:
        neu = np.concatenate([[True], (da[1:] != da[:-1]).any(1)])
    W[~neu] = np.nan
    return W


# ---------------------------------------------------------------------------
# Kennzahlen
def kennzahlen(konto: np.ndarray, tage: np.ndarray, umsatz: float | None = None, verkaeufe: int | None = None) -> dict:
    """Kennzahlen eines Kontos, das mit 1,0 startet. tage = Datum je Eintrag."""
    e = np.concatenate([[1.0], np.asarray(konto, float)])
    jahre = max((tage[-1] - tage[0]) / 365.25, 1e-9)
    cagr = e[-1] ** (1 / jahre) - 1
    hoch = np.maximum.accumulate(e)
    dd = e / hoch - 1
    mdd = float(dd.min())
    r = e[1:] / e[:-1] - 1
    vol = float(r.std() * np.sqrt(252))
    kal = kalender(tage)
    j = kal.year.to_numpy()
    enden = np.flatnonzero(np.concatenate([j[1:] != j[:-1], [True]]))
    stand = np.concatenate([[1.0], e[1:][enden]])
    je_jahr = {int(j[i]): float(stand[n + 1] / stand[n] - 1) for n, i in enumerate(enden)}
    # längste Zeit unter dem Hoch (in Monaten), eine noch offene Strecke zählt mit
    lang, seit = 0, tage[0]
    for t, unter in zip(tage, dd[1:] < -1e-12):
        if not unter:
            seit = t
        lang = max(lang, t - seit)
    f12 = e[252:] / e[:-252] - 1 if len(e) > 252 else np.array([])
    out = dict(monat=100 * ((1 + cagr) ** (1 / 12) - 1), jahr=100 * cagr, dd=100 * mdd,
               calmar=cagr / -mdd if mdd < 0 else None, sharpe=float(r.mean() / r.std() * np.sqrt(252)) if r.std() > 0 else None,
               schwankung=100 * vol, jahre_plus=float(np.mean([v > 0 for v in je_jahr.values()])), je_jahr={k: 100 * v for k, v in je_jahr.items()},
               schlecht12=100 * float(f12.min()) if len(f12) else None, mitte12=100 * float(np.median(f12)) if len(f12) else None,
               ziel12=float((f12 >= 0.127).mean()) if len(f12) else None, unter_hoch_monate=float(lang / 30.44),
               tage_ueber_10_unter=int((dd[1:] < -0.10).sum()), tage=len(tage))
    if umsatz is not None:
        out["umsatz_jahr"] = float(umsatz) / jahre / 2      # Käufe und Verkäufe zusammen zählen als eine Runde
    if verkaeufe is not None:
        out["verkaeufe"] = int(verkaeufe)
    return out


# ---------------------------------------------------------------------------
# H1 wörtlich (Stückzahlen je Drittel), nur zur Gegenprobe mit den veröffentlichten Zahlen
def h1_woertlich(signal, handel, von: str, bis: str, kosten: float = KOSTEN) -> dict:
    """signal: Tabelle mit `close` (^NDX). handel: Tabelle mit `open` und `close` (^NDX selbst oder SXRV.DE)."""
    import pandas as pd
    c = signal["close"]
    st = pd.concat([(c > c.rolling(n).mean()).astype(float) for n in (50, 150, 200)], axis=1).to_numpy()
    x = handel[(handel.index >= von) & (handel.index <= bis)]
    i = np.searchsorted(signal.index.to_numpy(), x.index.to_numpy(), side="left") - 1       # letzter Schluss VOR dem Handelstag
    h = kosten / 200
    bar, stueck, alt, konto = 1.0, [0.0] * 3, [0.0] * 3, []
    for j in range(len(x)):
        o, cl = float(x["open"].iloc[j]), float(x["close"].iloc[j])
        soll = st[i[j]] if i[j] >= 0 else [0, 0, 0]
        wert = bar + sum(stueck) * o
        for k in range(3):
            if alt[k] and not soll[k]:
                bar += stueck[k] * o * (1 - h)
                stueck[k] = 0.0
        for k in range(3):
            if soll[k] and not alt[k]:
                betrag = min(wert / 3, bar / (1 + h))
                stueck[k] = betrag / o
                bar -= betrag * (1 + h)
        alt = list(soll)
        konto.append(bar + sum(stueck) * cl * (1 - h))
    t = x.index.to_numpy().astype("datetime64[D]").astype(np.int64)
    return kennzahlen(np.array(konto), t)


def zeitraum(tage: np.ndarray, von, bis) -> slice:
    from sim.suche.daten import tag
    return slice(int(np.searchsorted(tage, tag(von))), int(np.searchsorted(tage, tag(bis), side="right")))


def spanne(tage) -> str:
    return f"{datum(tage[0]).date()} bis {datum(tage[-1]).date()}"
