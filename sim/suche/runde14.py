"""Suche 14: Orders von A besser timen. Hilft es, eine fällige Order ein paar Tage zurückzuhalten, wenn der Markt gerade stark in ihre
Richtung gelaufen ist?

  python -m sim.suche.runde14 eichen [Prozesse]    Schritt 1: Könnte ein guter Fund bestehen? Nur erfundene Kurse, ohne und mit Umkehr
  python -m sim.suche.runde14 zufall [Prozesse]    Schritt 2: dieselbe Suche in 2.000 erfundenen Kursverläufen ohne Umkehr, der Maßstab für die Proben
  python -m sim.suche.runde14 lernen               Schritt 3: die 24 echten Varianten bis 2012 auf zehn Märkten, Kandidat wählen
  python -m sim.suche.runde14 pruefen              Schritt 4: 2013–2020 mit dem ETF und die lange Zeit bis 2020
  python -m sim.suche.runde14 erklaeren [Prozesse] nur für den Bericht: Was wäre ohne Umkehr zu erwarten, und dreht der Markt an den Tagen, an denen A handelt?

Jeder Schritt läuft erst, wenn der davor gespeichert ist. Regel, Varianten, Auswahlmaß, Proben, Bedingungen und die Abbruch-Regel stehen in gemeinsam/wissen/taktik-suche-14.md und waren angemeldet, bevor
hier gerechnet wurde. Alles endet am 2020-12-31.

Gemessen wird von Handelskurs zu Handelskurs: Ertrag eines Tages = Anteil nach dem Handel mal Weg bis zum nächsten Handelskurs, minus Kosten.
"""
from __future__ import annotations

import csv
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from types import SimpleNamespace

import numpy as np

from sim.suche import branchen, daten, protokoll, pruefung, rechner, vergleich, zukunft
from sim.suche.bausteine import schwankung_je_jahr, ueber_durchschnitt
from sim.suche.runde10 import PROTOKOLL, Ort, anteil, pruef_orte, vorsprung, waehle, zehn_maerkte
from sim.suche.vergleich import A
from sim.suche.welten import Korb, einzelmarkt

FAMILIE = "orders_von_a"
IM_PROTOKOLL = "Orders von A timen"
SAAT, ZIEHUNGEN, FASSUNGEN, PAKET, ERLAUBT = 14, 2000, 400, 25, 0.05
LERNEN_BIS = "2012-12-31"
CORONA = ("2020-02-01", "2020-06-30")                            # ein einziger Absturz darf das Ergebnis nicht tragen
ABSTURZ = ("2020-02-01", "2020-04-30")                           # Pflichtangabe aus suchregeln.md: In dieser Zeit gilt dasselbe wie bei A

# ---------------------------------------------------------------------------
# 1 Die Regel
GRUND = {**A["trend"], **A["schwankung"]}                        # Durchschnitte, Fenster und Ziel der Schwankung von Kandidat A
SCHWELLE = A["schwelle"]["punkte"] / 100
SEITEN = {"V": "nur Verkäufe", "K": "nur Käufe", "VK": "Käufe und Verkäufe"}
MASSE = (1, 2, 3, 4)                                             # so viele Tage kann das Maß zurückschauen (2 und 4 nur als Nachbarn)


def varianten(ende: str) -> list[dict]:
    """Die 24. ende: a = warten, bis das Maß die Grenze nicht mehr überschreitet, b = warten bis zur Gegenbewegung."""
    return [dict(seite=s, n=n, grenze=g, tage=m, ende=ende) for s in SEITEN for n in (1, 3) for g in (1.0, 1.5) for m in (2, 4)]


def _nah(p: dict, q: dict) -> bool:
    return p["seite"] == q["seite"] and sum(p[k] != q[k] for k in ("n", "grenze", "tage")) == 1


_P = varianten("a")
GLATT = np.array([[float(i == j or _nah(p, q)) for j, q in enumerate(_P)] for i, p in enumerate(_P)])
GLATT = GLATT / GLATT.sum(1, keepdims=True)                      # jede Zeile: die Variante und ihre drei Nachbarn zu gleichen Teilen


def signale(close: np.ndarray, karte: np.ndarray, laengen=GRUND["laengen"], fenster=GRUND["fenster"], ziel=GRUND["ziel"]) -> tuple:
    """Aus Schlusskursen (T, D) wird für jeden Handelstag (karte = Nummer des letzten Schlusses davor): das Soll von A, das Maß „stark gelaufen“ für 1 bis 4
    Tage und die übliche Tages-Schwankung. Genau die Bausteine von A, das Maß nimmt immer die 20 Tage."""
    T, D = close.shape
    soll, z, s = np.zeros((len(karte), D)), np.full((len(karte), len(MASSE), D), np.nan), np.full((len(karte), D), np.nan)
    gut, i = karte >= 0, np.maximum(karte, 0)
    for d in range(D):
        c = close[:, d]
        x = schwankung_je_jahr(c, fenster)
        with np.errstate(invalid="ignore", divide="ignore"):
            a = sum(ueber_durchschnitt(c, n) for n in laengen) / len(laengen) * np.where(np.isfinite(x), np.minimum(1.0, ziel / np.maximum(x, 1e-9)), 0.0)
            tag = (x if fenster == GRUND["fenster"] else schwankung_je_jahr(c, GRUND["fenster"])) / (100 * np.sqrt(252))
            soll[:, d], s[:, d] = np.where(gut, a[i], 0.0), np.where(gut, tag[i], np.nan)
            for j, n in enumerate(MASSE):
                m = np.full(T, np.nan)
                m[n:] = np.log(c[n:] / c[:-n]) / (np.maximum(tag[n:], 1e-9) * np.sqrt(n))
                z[:, j, d] = np.where(gut, m[i], np.nan)
    return soll, z, s


def kurse(name: str, tage, on, idt, soll, z, s, ab: slice) -> SimpleNamespace:
    """Ein Markt in einem Zeitraum, alles (T, D). Das Konto beginnt am ersten Tag leer, die Signale kennen die Kurse davor."""
    on, idt, tage = on[ab], idt[ab], tage[ab]
    weg = idt.copy()
    weg[:-1] *= on[1:]                                           # vom Handelskurs heute bis zum Handelskurs morgen
    return SimpleNamespace(name=name, tage=tage, on=on, idt=idt, soll=soll[ab], z=z[ab], s=s[ab], weg=weg - 1, jahre=(tage[-1] - tage[0]) / 365.25)


def echt(o: Ort, spaeter: int = 0, **grund) -> SimpleNamespace:
    """Die echten Kurse eines Marktes. spaeter: So viele Tage nach dem Signal wird erst gehandelt (nur für die Alltagsfrage)."""
    w, k = o.korb.welt, o.korb.kern
    close, karte = w.sig[k]
    x = signale(close[:, None], karte, **grund)
    if spaeter:
        x = [np.concatenate([np.repeat(y[:1], spaeter, 0), y[:-spaeter]]) for y in x]
    return kurse(o.name, w.tage, w.on[:, [k]], w.idt[:, [k]], *x, o.s)


def rechne(k: SimpleNamespace, regeln: list[dict], kosten: float = rechner.KOSTEN, schwelle: float = SCHWELLE, einsatz=1.0, konto: bool = False) -> SimpleNamespace:
    """Viele Konten auf einmal, Rechnung wie in rechner._lauf1, dazu das Warten. Zuletzt kommt immer A dazu (wartet nie), alle Felder haben V + 1 Zeilen.
    einsatz: eine Zahl oder eine je Spalte (D,), 0,5 = alles halb so groß.
    anteil (T, V + 1, D): nach dem Handel. kosten (T, V + 1, D): Anteil vom Konto. konto=True: dazu Kontostand, größter Rücksetzer und Calmar."""
    r = [*regeln, dict(seite="", n=1, grenze=0.0, tage=0, ende="a")]
    nr = np.array([MASSE.index(x["n"]) for x in r])
    grenze, hoechstens = np.array([x["grenze"] for x in r])[:, None], np.array([x["tage"] for x in r])[:, None]
    verkauf, kauf, gegen = (np.array([f(x) for x in r])[:, None] for f in (lambda x: "V" in x["seite"], lambda x: "K" in x["seite"], lambda x: x["ende"] == "b"))
    (T, D), V, h, c2 = k.on.shape, len(r), schwelle * einsatz, kosten / 200
    H, bar, hoch, dd = np.zeros((V, D)), np.ones((V, D)), np.ones((V, D)), np.zeros((V, D))
    zaehler, richtung = np.zeros((V, D), int), np.zeros((V, D))
    a, c, E = np.empty((T, V, D), np.float32), np.empty((T, V, D), np.float32), np.empty((T, V, D)) if konto else None
    neu = np.empty((T, V, D), np.float32) if konto else None                                # so groß sind die Orders, die an diesem Tag zu warten beginnen
    verkaeufe, orders, zahl, gewartet = (np.zeros((V, D), int) for _ in range(4))
    groesse = np.zeros((V, D))
    with np.errstate(invalid="ignore"):
        for t in range(T):
            H *= k.on[t]
            G = bar + H
            ziel = k.soll[t] * einsatz
            d = ziel * G - H
            faellig = np.logical_or(np.abs(d) > h * G, np.logical_and(ziel == 0, H > 0))
            jetzt = np.where(faellig, np.sign(d), 0.0)                                      # -1 Verkauf, +1 Kauf, 0 nichts fällig
            zaehler = np.where(jetzt == richtung, zaehler, 0)                               # andere Richtung: alles beginnt neu
            m = k.z[t][nr] * jetzt                                                          # über 0: Der Markt lief gerade in Richtung der Order
            darf = np.where(jetzt < 0, verkauf, np.logical_and(kauf, jetzt > 0))
            weiter = np.where(np.logical_and(gegen, zaehler > 0), m > 0, m > grenze)
            warten = np.logical_and(np.logical_and(darf, zaehler < hoechstens), weiter)
            beginnt = np.logical_and(warten, zaehler == 0)
            zahl += beginnt
            start = np.where(beginnt, np.abs(d) / G, 0.0)
            groesse += start
            gewartet += warten
            zaehler, richtung = np.where(warten, zaehler + 1, 0), np.where(warten, jetzt, 0.0)
            d = np.where(np.logical_and(faellig, np.logical_not(warten)), d, 0.0)
            weg = np.minimum(d, 0.0)
            bar -= weg * (1 - c2)
            H += weg
            dazu = np.minimum(np.maximum(d, 0.0), np.maximum(bar, 0.0) / (1 + c2))
            H += dazu
            bar -= dazu * (1 + c2)
            verkaeufe += weg < -rechner.REST * G
            orders += np.abs(weg + dazu) > rechner.REST * G
            stand = bar + H
            a[t], c[t] = H / stand, 1 - stand / G
            H *= k.idt[t]
            if konto:
                neu[t], E[t] = start, bar + H
                hoch = np.maximum(hoch, E[t])
                dd = np.maximum(dd, 1 - E[t] / hoch)
    out = SimpleNamespace(anteil=a, kosten=c, verkaeufe=verkaeufe, orders=orders, zahl=zahl, gewartet=gewartet, groesse=groesse)
    if konto:
        out.neu, out.konto, out.dd, out.calmar = neu, E, dd, (E[-1] ** (1 / k.jahre) - 1) / np.maximum(dd, 1e-9)
    return out


def ertrag(k: SimpleNamespace, x: SimpleNamespace) -> np.ndarray:
    """Tageserträge (T, V + 1, D) von Handelskurs zu Handelskurs."""
    return x.anteil * k.weg[:, None].astype(np.float32) - x.kosten


# ---------------------------------------------------------------------------
# 2 Vorsprung vor A im Welt-Depot, und dieselben Wartezeiten zur falschen Zeit
VERSCHIEBEN = (60, 1000)                                         # so viele Tage vor oder zurück, in „Prüfen“ bis ans Ende des Zeitraums


def messen(maerkte: list[SimpleNamespace], regeln: list[dict], teile: bool = True) -> SimpleNamespace:
    """Alle Märkte rechnen und zum Welt-Depot zusammenlegen: an jedem Tag das Mittel aller Märkte, die es schon gibt.
      depot (2, V, D)          bis 2012 und 2013–2020. Danach wird gewählt.
      ohne_corona (V, D)       2013–2020 ohne Februar bis Juni 2020
      ganz, neu (Märkte, V, D) jeder Markt für sich, halb (Märkte, 2, V, D): erste und zweite Hälfte bis 2012
      teile                    je Markt, was die Probe braucht"""
    alle, grenze = np.unique(np.concatenate([k.tage for k in maerkte])), daten.tag(pruefung.PRUEFEN[0])
    gibt = np.sum([alle >= k.tage[0] for k in maerkte], 0).astype(np.float32)
    summe, out = None, SimpleNamespace(ganz=[], neu=[], halb=[], teile=[], alle=alle, laeufe=[])
    for k in maerkte:
        x = rechne(k, regeln)
        r, c, i = ertrag(k, x), int(np.searchsorted(k.tage, grenze)), np.searchsorted(alle, k.tage)
        out.ganz.append(vorsprung(r[:c]))
        out.neu += [vorsprung(r[c:])] if c < len(r) else []
        out.halb.append(np.stack([vorsprung(r[:c // 2]), vorsprung(r[c // 2:c])]))
        summe = np.zeros((len(alle), *r.shape[1:]), np.float32) if summe is None else summe
        summe[i] = np.add(summe[i], r)                                                      # an seinen Feiertagen zählt ein Markt mit 0
        s = np.where(k.s > 0, k.s, np.nanmean(k.s, 0))
        mehr = x.anteil[:, :-1] - x.anteil[:, -1:]                                          # Anteil mehr oder weniger als A, nur wegen des Wartens
        zeit, billiger = (slice(0, c), slice(c, None)), (x.kosten[:, -1:] - x.kosten[:, :-1]) / gibt[i, None, None]
        if teile:
            out.teile.append(SimpleNamespace(i=i, mehr=(mehr * s[:, None]).astype(np.float32), weg=k.weg / s / gibt[i, None], gespart=np.stack([billiger[q].sum(0) for q in zeit])))
        nutzen = np.stack([(mehr[q] * k.weg[q][:, None]).sum(0) for q in zeit])
        out.laeufe.append(SimpleNamespace(name=k.name, zahl=x.zahl, gewartet=x.gewartet, groesse=x.groesse, orders=x.orders, nutzen=nutzen, jahre=k.jahre))
    summe /= gibt[:, None, None]
    c = int(np.searchsorted(alle, grenze))
    corona = np.logical_and(alle >= daten.tag(CORONA[0]), alle <= daten.tag(CORONA[1]))
    zeiten = [summe[:c], summe[c:]] if c < len(alle) else [summe]
    out.depot = np.stack([vorsprung(x) for x in zeiten])
    out.ohne_corona = vorsprung(summe[c:][np.logical_not(corona[c:])]) if c < len(alle) else None
    out.ganz, out.halb, out.neu = np.stack(out.ganz), np.stack(out.halb), np.stack(out.neu) if out.neu else None
    out.summe, out.schnitt = summe, c
    return out


def falsche_zeit(x: SimpleNamespace, zieh: np.ndarray, fenster: int) -> np.ndarray:
    """Vorsprung im Welt-Depot (V, D, Ziehungen), wenn alle Wartezeiten um zieh Tage verschoben sind. fenster 0 = bis 2012, 1 = 2013–2020.
    Jeder Markt dreht sich in seinem eigenen Zeitraum im Kreis, alle um gleich viele Tage. Was das Warten an einem Tag ausmacht, ist Anteil mal Weg. Die
    Summe über alle Tage für jede Verschiebung auf einmal ist eine Faltung, die rechnet die schnelle Fourier-Transformation."""
    von, bis = (0, x.schnitt) if fenster == 0 else (x.schnitt, len(x.alle))
    depot = x.summe[von:bis].astype(float)
    a = depot[:, -1]                                                                        # A im Welt-Depot (Tage, D)
    L, (V, D) = bis - von, (depot.shape[1] - 1, depot.shape[2])
    mittel, gemeinsam, gespart = np.zeros((V, D, len(zieh))), np.zeros((V, D, len(zieh))), np.zeros((V, D))
    for m in x.teile:
        drin = np.logical_and(m.i >= von, m.i < bis)
        ab = max(von, m.i[0])
        n = bis - ab                                                                        # so viele Tage lang gibt es diesen Markt im Zeitraum
        e, w = np.zeros((V, D, n)), np.zeros((D, n))
        e[:, :, m.i[drin] - ab] = np.moveaxis(m.mehr[drin], 0, -1)
        w[:, m.i[drin] - ab] = m.weg[drin].T
        gespart += m.gespart[fenster] / L
        F, platz = np.conj(np.fft.rfft(e)), np.mod(zieh, n)
        mittel += np.fft.irfft(F * np.fft.rfft(w), n)[:, :, platz]
        gemeinsam += np.fft.irfft(F * np.fft.rfft(w * a[ab - von:].T), n)[:, :, platz]
    ma, va = a.mean(0)[None, :, None], a.var(0)[None, :, None]
    mittel, gemeinsam = mittel / L, gemeinsam / L
    unterschied = (depot[:, :-1] - depot[:, -1:]).var(0)[:, :, None]
    s = np.sqrt(np.maximum(va + 2 * (gemeinsam - mittel * ma) + unterschied, 1e-12))
    return 2100 * ((ma + mittel + gespart[:, :, None]) * np.sqrt(va) / s - ma)


def verschiebungen(tage_pruefen: int, n: int = ZIEHUNGEN, saat: int = SAAT) -> np.ndarray:
    """(2, n): wie viele Tage wird in „Lernen“ und in „Prüfen“ verschoben?"""
    rng = np.random.default_rng([saat, 99])
    lernen = rng.integers(VERSCHIEBEN[0], VERSCHIEBEN[1] + 1, n) * rng.choice([-1, 1], n)
    return np.stack([lernen, rng.integers(VERSCHIEBEN[0], tage_pruefen - VERSCHIEBEN[0] + 1, n)])


def suche(depot: np.ndarray) -> tuple:
    """Die ganze Auswahl: (glatte Werte (V, D), Nummer der gewählten Variante, ihr glatter Wert, ihr Vorsprung in beiden Zeiträumen, der kleinere)."""
    g, wahl = waehle(depot, GLATT)
    d = np.arange(len(wahl))
    return g, wahl, g[wahl, d], depot[:, wahl, d].min(0)


def proben(x: SimpleNamespace, n: int = ZIEHUNGEN, wahl_aus: slice = slice(None)) -> SimpleNamespace:
    """Auswahl und beide Proben gegen die falsche Zeit, für 24 Varianten (wahl_aus). In jeder Ziehung wird wie in echt gewählt. Felder je Welt (D,)."""
    d = np.arange(x.depot.shape[2])
    g, wahl, wert, beide = suche(x.depot[:, wahl_aus])
    zieh = verschiebungen(len(x.alle) - x.schnitt, n)
    teil = SimpleNamespace(**{**vars(x), "summe": x.summe[:, [*range(x.summe.shape[1] - 1)[wahl_aus], -1]],
                              "teile": [SimpleNamespace(i=m.i, weg=m.weg, mehr=m.mehr[:, wahl_aus], gespart=m.gespart[:, wahl_aus]) for m in x.teile]})
    lernen, neu = falsche_zeit(teil, zieh[0], 0), falsche_zeit(teil, zieh[1], 1)
    glatt = np.einsum("ij,jds->ids", GLATT, lernen)
    w = glatt.argmax(0)                                                                     # (D, Ziehungen)
    holen = lambda y: np.take_along_axis(y, w[None], 0)[0]
    null1, null2 = glatt.max(0), np.minimum(holen(lernen), holen(neu))
    return SimpleNamespace(glatt=g, wahl=wahl, beide=beide, null1=null1, null2=null2, p1=np.array([anteil(null1[j], wert[j]) for j in d]),
                           p2=np.array([anteil(null2[j], beide[j]) for j in d]))


def breit(x: SimpleNamespace, wahl: np.ndarray, wahl_aus: slice = slice(None)) -> np.ndarray:
    """Bedingung 1: Vorsprung über null in beiden Hälften (Mittel der Märkte) und in mindestens 7 von 10 Märkten."""
    d = np.arange(len(wahl))
    return np.logical_and((x.halb[:, :, wahl_aus].mean(0)[:, wahl, d] > 0).all(0), (x.ganz[:, wahl_aus][:, wahl, d] > 0).sum(0) >= 0.7 * len(x.ganz))


# ---------------------------------------------------------------------------
# 3 Erfundene Kurse: keine Umkehr, oder so viel, wie die Literatur misst
# Baltussen/van Bekkum/Da 2019, Tabellen 1 und 2: Gleichlauf mit dem Vortag und gewichtetes Mittel aus vier Tagen (4, 3, 2, 1 Fünftel), vor und nach dem 3. März 1999
BRUCH = "1999-03-03"
GEMESSEN = {"sp500": (0.103, 0.050, -0.076, -0.141), "nasdaq": (0.071, 0.026, -0.065, -0.111), "dax": (0.066, 0.012, -0.016, -0.042), "ftse": (0.053, 0.031, -0.037, -0.091),
            "cac": (0.043, 0.020, -0.030, -0.074), "smi": (0.047, 0.027, 0.027, -0.016), "aex": (0.014, -0.005, -0.008, -0.033), "nikkei": (0.042, 0.030, -0.031, -0.077),
            "hsi": (0.059, 0.086, -0.012, -0.012)}
GEMESSEN["US-Gesamtmarkt"] = GEMESSEN["sp500"]
STUFEN = {"keine Umkehr": (0.0, False), "halb so stark wie seit 1999": (0.5, False), "wie gemessen, vor und nach 1999": (1.0, True), "wie seit 1999, immer": (1.0, False),
          "doppelt so stark wie seit 1999": (2.0, False)}


def je_tag(name: str) -> np.ndarray:
    """(2, 4): Gleichlauf mit dem Tag davor und dem zweiten bis vierten Tag davor, vor und nach 1999. Für den zweiten bis vierten gibt es nur das gewichtete Mittel."""
    a1, m1, a2, m2 = GEMESSEN[name]
    return np.array([[a, *[(5 * m - 4 * a) / 6] * 3] for a, m in ((a1, m1), (a2, m2))])


def _trend(x: np.ndarray, breite: int = 60) -> np.ndarray:
    """Mittel aus den 60 Tagen davor, dem Tag selbst und den 60 danach, am Rand aus so vielen, wie es gibt."""
    s, t = np.concatenate([[0.0], np.cumsum(x)]), np.arange(len(x))
    a, b = np.maximum(t - breite, 0), np.minimum(t + breite + 1, len(x))
    return (s[b] - s[a]) / (b - a)


@lru_cache(maxsize=1)
def vorlage() -> SimpleNamespace:
    """Die echten Reihen, zerlegt in langsamen Trend und Rest, einmal je Prozess. Hier wird nichts nach Orders gemessen."""
    R = daten.reihen()
    maerkte, (etf, lang) = zehn_maerkte(R), pruef_orte(R)
    teile = []
    for o in maerkte:
        w = o.korb.welt
        on, idt, close = w.on[:, 0], w.idt[:, 0], w.sig[0][0]
        b = np.log(idt)
        a = np.concatenate([[0.0], np.log(close[1:] / close[:-1]) - b[1:]])                 # Nacht, ohne Dividende
        offen = b != 0                                                                      # an diesen Tagen gibt es eine echte Eröffnung
        ma, mb = _trend(a), _trend(b)
        nacht = np.where(offen, np.var((a - ma)[offen]) / max(np.var((a - ma)[offen]) + np.var((b - mb)[offen]), 1e-12), 1.0) if offen.any() else np.ones(len(a))
        m, nach = ma + mb, w.tage >= daten.tag(BRUCH)
        schein = np.stack([_gleichlauf_von(m[q], np.var((a + b)[q])) for q in (np.logical_not(nach), nach)])      # so viel Gleichlauf steckt schon im langsamen Trend
        teile.append(SimpleNamespace(o=o, name=o.name, tage=w.tage, close=close, offen=offen, ma=ma, mb=mb, ua=a - ma, ub=b - mb, nacht=nacht, schein=schein, nach=nach,
                                     div=np.log(on) - a, karte=w.sig[0][1]))
    return SimpleNamespace(teile=teile, etf=etf, lang=lang, tage=np.unique(np.concatenate([m.tage for m in teile])))


def _gleichlauf_von(x: np.ndarray, varianz: float) -> np.ndarray:
    """Gleichlauf mit 1 bis 4 Tagen Abstand, gemessen an einer vorgegebenen Varianz."""
    return np.array([np.mean(x[k:] * x[:-k]) - x.mean() ** 2 for k in range(1, 5)]) / varianz


def _wirkung(gleichlauf: np.ndarray) -> np.ndarray:
    """Wie stark muss jeder der vier Tage davor nachwirken, damit genau dieser Gleichlauf entsteht? (Yule-Walker)"""
    r = np.concatenate([[1.0], gleichlauf[:3]])
    return np.linalg.solve(np.array([[r[abs(i - j)] for j in range(4)] for i in range(4)]), gleichlauf)


def erfinden(m: SimpleNamespace, vorzeichen: np.ndarray, staerke: float, wechsel: bool) -> SimpleNamespace:
    """Kurse eines Marktes (T, D): Jeder Tag behält seine Größe, sein Vorzeichen gegenüber dem langsamen Trend ist gelost. Dann holt jeder Tag einen festen Teil der
    letzten vier Bewegungen zurück."""
    T, D = vorzeichen.shape
    g = staerke * je_tag(m.name)
    zurueck = np.where(m.nach[:, None], *(-_wirkung(x - s) for x, s in ((g[1], m.schein[1]), (g[0] if wechsel else g[1], m.schein[0]))))       # (T, 4)
    roh, e, schub = vorzeichen * (m.ua + m.ub)[:, None], np.zeros((T + 4, D)), np.empty((T, D))
    for t in range(T):
        schub[t] = -(zurueck[t, ::-1, None] * e[t:t + 4]).sum(0)
        e[t + 4] = roh[t] + schub[t]
    a, b = (x[:, None] + vorzeichen * y[:, None] for x, y in ((m.ma, m.ua), (m.mb, m.ub)))
    a = np.where(m.offen[:, None], a, a + b) + m.nacht[:, None] * schub                     # Tage ohne echte Eröffnung bleiben es: alles bis zum Schluss
    b = np.where(m.offen[:, None], b, 0.0) + (1 - m.nacht)[:, None] * schub
    lauf = np.cumsum(a + b, 0)
    close = m.close[0] * np.exp(lauf - lauf[:1])
    return SimpleNamespace(on=np.exp(a + m.div[:, None]), idt=np.exp(b), close=close, schluss=close / m.close[:, None], handel=close / np.exp(b) / (m.close / np.exp(m.mb + m.ub))[:, None])


def erfundene_orte(v: SimpleNamespace, vorzeichen: np.ndarray, staerke: float, wechsel: bool) -> tuple[list, list]:
    """Die zehn Märkte und die zwei Prüf-Orte (ETF, Nasdaq in Euro) in D erfundenen Fassungen. Der ETF folgt dem erfundenen Nasdaq: Zur Eröffnung in Frankfurt steckt
    der letzte US-Schluss ganz drin, um 17:30 Uhr dazu die halbe laufende US-Sitzung. Der Wechselkurs bleibt echt."""
    maerkte, nasdaq = [], None
    for m in v.teile:
        x = erfinden(m, vorzeichen[np.searchsorted(v.tage, m.tage)], staerke, wechsel)
        sig = signale(x.close, m.karte)
        maerkte.append(kurse(m.name, m.tage, x.on, x.idt, *sig, m.o.s))
        nasdaq = x if m.name == "nasdaq" else nasdaq
    orte, T = [], len(nasdaq.close)
    for o in (v.etf, v.lang):
        w, k = o.korb.welt, o.korb.kern
        karte = w.sig[k][1]
        vor = nasdaq.schluss[np.maximum(karte, 0)]
        if o is v.etf:
            handel, schluss = vor, np.sqrt(vor * nasdaq.schluss[np.minimum(karte + 1, T - 1)])
        else:
            handel, schluss = nasdaq.handel[np.minimum(karte + 1, T - 1)], nasdaq.schluss[np.minimum(karte + 1, T - 1)]
        on, idt = w.on[:, [k]] * handel, w.idt[:, [k]] * schluss / handel
        on[1:] /= schluss[:-1]
        orte.append(kurse(o.name, w.tage, on, idt, *signale(nasdaq.close, karte), o.s))
    return maerkte, orte


def eine_eichung(auftrag: tuple) -> dict:
    """Ein Paket erfundener Fassungen durch die ganze Suche: Auswahl, Proben, Bedingungen, für beide Warte-Arten (Felder (2, D))."""
    stufe, paket = auftrag
    v, (staerke, wechsel) = vorlage(), STUFEN[stufe]
    rng = np.random.default_rng([SAAT, paket])                                              # in jeder Stufe dieselben Lose: Der Unterschied ist nur die Umkehr
    maerkte, (etf, lang) = erfundene_orte(v, rng.choice([-1.0, 1.0], (len(v.tage), PAKET)), staerke, wechsel)
    regeln = [*varianten("a"), *varianten("b")]
    x, d, out = messen(maerkte, regeln), np.arange(PAKET), {}
    einfach = [rechne(k, regeln, konto=True) for k in (etf, lang)]
    doppelt = [rechne(k, regeln, 2 * rechner.KOSTEN, konto=True) for k in (etf, lang)]
    e = ertrag(etf, einfach[0])
    ruhig = np.logical_not(np.logical_and(etf.tage >= daten.tag(CORONA[0]), etf.tage <= daten.tag(CORONA[1])))
    im_etf, ohne = vorsprung(e), vorsprung(e[ruhig])
    mehr = 2100 * (e[:, :-1].mean(0, dtype=float) - e[:, -1:].mean(0, dtype=float))                            # Punkte im Monat mehr als A, wie es auf dem Konto steht
    nutzen = ((einfach[0].anteil[:, :-1] - einfach[0].anteil[:, -1:]) * etf.weg[:, None]).sum(0) / np.maximum(einfach[0].groesse[:-1], 1e-9)
    welt_nutzen = sum(l.nutzen.sum(0) for l in x.laeufe) / sum(l.groesse[:-1] for l in x.laeufe)
    for ende, q in (("a", slice(0, 24)), ("b", slice(24, 48))):
        p = proben(x, wahl_aus=q)
        nr = p.wahl + q.start
        besser = np.stack([y.calmar[nr, d] > y.calmar[-1] for y in (*einfach, *doppelt)])
        f = dict(breit=breit(x, p.wahl, q), probe1=p.p1 <= ERLAUBT, probe2=p.p2 <= ERLAUBT, besser=besser.all(0), tief=einfach[0].dd[nr, d] <= 20 / 15.6 * einfach[0].dd[-1],
                 ohne_corona=np.logical_and(ohne[nr, d] > 0, x.ohne_corona[nr, d] > 0))
        f["alles"] = np.logical_and.reduce(list(f.values()))
        f["beide_proben"] = np.logical_and(f["probe1"], f["probe2"])
        zahlen = dict(p1=p.p1, p2=p.p2, wert1=p.glatt.max(0), wert2=p.beide, wahl=p.wahl, depot=x.depot[:, nr, d].T, im_etf=im_etf[nr, d], mehr_im_etf=mehr[nr, d], nutzen_etf=100 * nutzen[nr, d],
                      nutzen_welt=100 * welt_nutzen[nr, d], orders=einfach[0].zahl[nr, d] / etf.jahre, tage=einfach[0].gewartet[nr, d] / np.maximum(einfach[0].zahl[nr, d], 1),
                      besser_einzeln=besser.T, mehr_alle=mehr[q].T, calmar_a=np.stack([y.calmar[-1] for y in einfach], 1))
        out[ende] = {**f, **zahlen}
    # Kontrolle: Wie viel Gleichlauf steckt wirklich in den erfundenen Kursen? (Mittel über die Fassungen, seit 1999, Tag 1 bis 4)
    out["gleichlauf"] = {m.name: _gleichlauf(k, m.tage[m.o.s] >= daten.tag(BRUCH)) for m, k in zip(v.teile, maerkte)}
    return out


def _gleichlauf(k: SimpleNamespace, nach: np.ndarray) -> list:
    r = np.log(k.on * k.idt)
    def eins(q):
        x = r[q] - r[q].mean(0)
        return [float(((x[n:] * x[:-n]).mean(0) / x.var(0)).mean()) for n in range(1, 5)]
    return [eins(np.logical_not(nach)) if (~nach).sum() > 500 else None, eins(nach)]


def eichen(prozesse: int = 2, fassungen: int = FASSUNGEN, sag=print) -> dict:
    """Alle Stufen. Zurück kommen Anteile, die jede Bedingung bestehen, und was die Umkehr dem Konto brächte."""
    auftraege = [(s, p) for s in STUFEN for p in range(fassungen // PAKET)]
    with ProcessPoolExecutor(prozesse) as pool:
        teile = {}
        for a, t in zip(auftraege, pool.map(eine_eichung, auftraege)):
            teile.setdefault(a[0], []).append(t)
            sag(a, {e: int(t[e]["alles"].sum()) for e in "ab"})
    roh = {s: {e: {k: np.concatenate([t[e][k] for t in x]) for k in x[0][e]} for e in "ab"} for s, x in teile.items()}
    np.savez_compressed(protokoll.ordner(FAMILIE) / "eichung_roh.npz", **{f"{s}|{e}|{k}": w for s, x in roh.items() for e, y in x.items() for k, w in y.items()})
    bedingungen = ("breit", "probe1", "probe2", "beide_proben", "besser", "tief", "ohne_corona", "alles")
    out = {s: {e: dict({k: float(y[k].mean()) for k in bedingungen}, **{k: float(np.mean(y[k])) for k in ("im_etf", "mehr_im_etf", "nutzen_etf", "nutzen_welt", "orders", "tage")},
                       depot=y["depot"].mean(0).tolist(), besser_einzeln=y["besser_einzeln"].mean(0).tolist(), gewaehlt=np.bincount(y["wahl"], minlength=24).tolist())
                   for e, y in x.items()} for s, x in roh.items()}
    return dict(fassungen=fassungen, stufen=out, gleichlauf={s: x[0]["gleichlauf"] for s, x in teile.items()})


# ---------------------------------------------------------------------------
# 4 Der strenge Maßstab: dieselbe Suche in Kursen ohne Umkehr
ENDE = "b"                                                       # Ergebnis der Eichung: warten bis zur Gegenbewegung
VARIANTEN = varianten(ENDE)


def ein_zufall(paket: int) -> dict:
    """Ein Paket erfundener Kursverläufe ohne Umkehr, mit anderen Losen als in der Eichung."""
    v = vorlage()
    rng = np.random.default_rng([SAAT, 1000 + paket])
    maerkte, _ = erfundene_orte(v, rng.choice([-1.0, 1.0], (len(v.tage), PAKET)), 0.0, False)
    x = messen(maerkte, VARIANTEN, teile=False)
    _, wahl, wert, beide = suche(x.depot)
    return dict(depot=x.depot, wert1=wert, wert2=beide, wahl=wahl, breit=breit(x, wahl))


def zufall(prozesse: int = 2, n: int = ZIEHUNGEN, sag=print) -> dict:
    with ProcessPoolExecutor(prozesse) as pool:
        x = []
        for i, t in enumerate(pool.map(ein_zufall, range(n // PAKET))):
            x.append(t)
            sag("Paket", i + 1, "von", n // PAKET)
    return {k: np.concatenate([t[k] for t in x], -1) for k in x[0]}


# ---------------------------------------------------------------------------
# 5 Die echten Varianten
ZEITEN = [("1927–1949", "1927-01-01", "1949-12-31"), ("1950–1969", "1950-01-01", "1969-12-31"), ("1970–1979", "1970-01-01", "1979-12-31"), ("1980–1989", "1980-01-01", "1989-12-31"),
          ("1990–1999", "1990-01-01", "1999-12-31"), ("2000–2009", "2000-01-01", "2009-12-31"), ("2010–2012", "2010-01-01", "2012-12-31"), ("2013–2020", "2013-01-01", "2020-12-31")]


def name(p: dict) -> str:
    return f"{SEITEN[p['seite']]}, Maß {p['n']} Tag{'e' * (p['n'] > 1)}, Grenze {p['grenze']:.1f}, höchstens {p['tage']} Tage".replace(".", ",")


def zukunftsblick(bau, R: dict, stichtage=zukunft.STICHTAGE) -> list[str]:
    """Wie zukunft.pruefe, nur alle 24 Varianten auf einmal: Am Stichtag wird abgeschnitten, bis dahin müssen alle Anteile auf den letzten Bit gleich bleiben."""
    anteile = lambda k: rechne(echt(Ort(k.name, k, slice(0, k.welt.T))), VARIANTEN).anteil[:, :, 0]
    fehler, voll = [], [(k, anteile(k)) for k in bau(R)]
    for s in stichtage:
        t = daten.tag(s)
        for (a, W), b in zip(voll, bau({n: r.bis(max(t, int(r.tage[0]))) for n, r in R.items()})):
            if b.welt.T > 1 and b.welt.tage[0] <= t and not zukunft.gleiche_gewichte(W, a.welt.tage, anteile(b), b.welt.tage, t):
                fehler.append(f"{a.name}, Stichtag {s}")
    return fehler


def _ort(k: Korb, von=None, bis=LERNEN_BIS) -> Ort:
    return Ort(k.name, k, rechner.zeitraum(k.welt.tage, von or daten.datum(k.welt.tage[k.welt.start]), bis))


def je_zeit(maerkte: list[SimpleNamespace], x: SimpleNamespace) -> dict:
    """Je Zeitabschnitt, Felder (Varianten, D): Vorsprung im Welt-Depot, und um wie viel % der Kurs je wartender Order im Schnitt zurückkam (alle Märkte zusammen),
    dazu ihre Zahl."""
    summen, out = {n: [0.0, 0.0, 0] for n, *_ in ZEITEN}, {}
    for k in maerkte:
        y = rechne(k, VARIANTEN, konto=True)
        for n, von, bis in ZEITEN:
            q, s = rechner.zeitraum(k.tage, von, bis), summen[n]
            s[0] = s[0] + ((y.anteil[q, :-1] - y.anteil[q, -1:]) * k.weg[q][:, None]).sum(0)
            s[1], s[2] = s[1] + y.neu[q, :-1].sum(0), s[2] + (y.neu[q, :-1] > 0).sum(0)
    for n, von, bis in ZEITEN:
        q = rechner.zeitraum(x.alle, von, bis)
        if q.stop - q.start >= 250:
            out[n] = dict(vorsprung=vorsprung(x.summe[q]), umkehr=100 * summen[n][0] / np.maximum(summen[n][1], 1e-9), zahl=summen[n][2])
    return out


def _liste(zeiten: dict) -> dict:
    return {n: {a: b[:, 0].tolist() for a, b in z.items()} for n, z in zeiten.items()}


def halten_im_depot(maerkte: list[SimpleNamespace], x: SimpleNamespace, s: slice) -> float:
    """Derselbe Vorsprung für „alle Märkte einfach halten“: Was bekäme eine Regel ohne Können in derselben Probe?"""
    gibt, beide = np.sum([x.alle >= m.tage[0] for m in maerkte], 0), np.zeros((len(x.alle), 2, 1))
    beide[:, 1, 0] = x.summe[:, -1, 0]
    for m in maerkte:
        i = np.searchsorted(x.alle, m.tage)
        beide[i, 0, 0] += m.weg[:, 0] / gibt[i]
    return float(vorsprung(beide[s])[0, 0])


def lernen(R: dict, null: dict, n: int = ZIEHUNGEN) -> dict:
    """Alle 24 bis 2012, nur diese Zeit. Danach steht der Kandidat fest."""
    orte = zehn_maerkte(R, LERNEN_BIS)
    fehler = zukunftsblick(lambda r: [o.korb for o in zehn_maerkte(r)], R)
    if fehler:
        raise AssertionError(f"Blick in die Zukunft: {fehler}")
    maerkte = [echt(o) for o in orte]
    x = messen(maerkte, VARIANTEN)
    g, wahl, wert, _ = suche(x.depot)
    k = int(wahl[0])
    falsch = np.einsum("ij,js->is", GLATT, falsche_zeit(x, verschiebungen(2000, n)[0], 0)[:, 0]).max(0)
    zeilen = [dict(name=name(p), vorsprung=x.depot[0, v, 0], glatt=g[v, 0], p_allein=anteil(null["depot"][0, v], x.depot[0, v, 0]), zufall_mitte=np.median(null["depot"][0, v]),
                   haelften=x.halb[:, :, v, 0].mean(0).tolist(), maerkte_plus=int((x.ganz[:, v, 0] > 0).sum()), maerkte={o.name: float(w) for o, w in zip(orte, x.ganz[:, v, 0])},
                   umkehr=100 * sum(l.nutzen[0, v, 0] for l in x.laeufe) / sum(l.groesse[v, 0] for l in x.laeufe), wartende_orders=float(np.mean([l.zahl[v, 0] / l.jahre for l in x.laeufe])),
                   tage=sum(l.gewartet[v, 0] for l in x.laeufe) / sum(l.zahl[v, 0] for l in x.laeufe), weniger_orders=float(np.mean([(l.orders[-1, 0] - l.orders[v, 0]) / l.jahre for l in x.laeufe])))
              for v, p in enumerate(VARIANTEN)]
    industrie = {}
    for b in branchen.BRANCHEN:
        m = echt(_ort(Korb(einzelmarkt(branchen.dazu(R)[branchen.F + b], "USA", b))))
        industrie[b] = vorsprung(ertrag(m, rechne(m, VARIANTEN)))[:, 0].tolist()
    werte = {"Kandidat": float(wert[0]), "A unverändert": 0.0, "Halten": halten_im_depot(maerkte, x, slice(None))}
    return dict(kandidat=k, regel=VARIANTEN[k], varianten=zeilen, werte=werte, probe1={a: dict(falsche_zeit=anteil(falsch, w), ohne_umkehr=anteil(null["wert1"], w)) for a, w in werte.items()},
                zufall1=dict(falsche_zeit=np.quantile(falsch, (0.5, 0.95)).tolist(), ohne_umkehr=np.quantile(null["wert1"], (0.5, 0.95)).tolist()), breit=bool(breit(x, wahl)[0]),
                breit_zufall=float(null["breit"].mean()), zeiten=_liste(je_zeit(maerkte, x)), branchen=industrie)


def nachbarn(p: dict) -> list[tuple[dict, float, dict]]:
    """Für das Gate: (Zahlen von A, Schwelle, Regel). Die acht Nachbarn von A, dazu Maß, Grenze und Wartezeit je einen Schritt weiter."""
    grund = [({k: x}, SCHWELLE, p) for k, y in (("laengen", ((50, 100, 150), (100, 150, 200))), ("fenster", (10, 40)), ("ziel", (15, 25))) for x in y] + [({}, x, p) for x in (0.05, 0.20)]
    schritte = [("n", x) for x in (p["n"] - 1, p["n"] + 1)] + [("grenze", p["grenze"] + x) for x in (-0.5, 0.5)] + [("tage", p["tage"] + x) for x in (-1, 1)]
    return grund + [({}, SCHWELLE, {**p, k: x}) for k, x in schritte if k != "n" or x in MASSE]


def kennzahlen(k: SimpleNamespace, x: SimpleNamespace, v: int) -> dict:
    """Die üblichen Zahlen für das Konto in Zeile v (-1 = A)."""
    y = rechner.kennzahlen(x.konto[:, v, 0], k.tage, None, int(x.verkaeufe[v, 0]))
    return dict({a: y[a] for a in ("monat", "jahr", "dd", "calmar", "schwankung", "jahre_plus", "verkaeufe", "je_jahr")}, orders_jahr=float(x.orders[v, 0]) / k.jahre)


def halten(o: Ort, kosten: float = rechner.KOSTEN, einsatz: float = 1.0) -> dict:
    return pruefung.konto(pruefung.fest(o.korb, [o.korb.kern]), o.korb, daten.datum(o.tage[0]), daten.datum(o.tage[-1]), 0.0, kosten, einsatz)


def gates(o: Ort, regel: dict | None) -> dict:
    """Die sechs Gates aus pruefung.gates. regel None = Kandidat A selbst."""
    k, v, wer = echt(o), 0 if regel else -1, [regel] if regel else []
    t, t2 = (kennzahlen(k, rechne(k, wer, f * rechner.KOSTEN, konto=True), v) for f in (1, 2))
    ziel, nb = halten(o)["calmar"], []
    for grund, schwelle, r in nachbarn(regel or VARIANTEN[0]):
        if regel or grund or schwelle != SCHWELLE:
            q = echt(o, **grund)
            nb.append(float(rechne(q, [r] if regel else [], schwelle=schwelle, konto=True).calmar[v, 0]))
    g = dict(calmar=t["calmar"] > ziel, dd=t["dd"] >= -20.0, jahre=t["jahre_plus"] >= 0.60, nachbarn=bool(t["calmar"] > 0 and min(nb) >= 0.70 * t["calmar"]), kosten2=t2["calmar"] > ziel,
             trades=t["verkaeufe"] >= 30)
    return dict(gates={a: bool(b) for a, b in g.items()}, bestanden=bool(all(g.values())), halten=ziel, nachbarn=nb, nachbar_min=min(nb) / t["calmar"], nachbarn_ueber_halten=sum(x > ziel for x in nb))


def faelle(k: SimpleNamespace, x: SimpleNamespace, v: int) -> list[dict]:
    """Jeder Zeitraum, in dem Variante v einen anderen Anteil hält als A: von, bis, wer wartet, wie viel Anteil, was es dem Konto brachte (in %), was der Markt tat."""
    mehr = (x.anteil[:, v, 0] - x.anteil[:, -1, 0]).astype(float)
    wirkung = mehr * k.weg[:, 0] - (x.kosten[:, v, 0] - x.kosten[:, -1, 0])
    an = np.concatenate([[False], np.abs(mehr) > 0.005, [False]])
    ab, bis = np.flatnonzero(~an[:-1] & an[1:]), np.flatnonzero(an[:-1] & ~an[1:])
    return [dict(von=str(daten.datum(k.tage[a]).date()), bis=str(daten.datum(k.tage[b - 1]).date()), tage=int(b - a), wartet="Verkauf" if mehr[a] > 0 else "Kauf", anteil=100 * float(mehr[a]),
                 wirkung=100 * float(wirkung[a:min(b + 1, len(mehr))].sum()), markt=100 * float(np.prod(1 + k.weg[a:b, 0]) - 1)) for a, b in zip(ab, bis)]


def spalten(k: SimpleNamespace, n: int) -> SimpleNamespace:
    """Derselbe Markt n-mal nebeneinander."""
    return SimpleNamespace(**{a: np.repeat(b, n, -1) if isinstance(b, np.ndarray) and b.ndim > 1 else b for a, b in vars(k).items()})


def gleich_tief(k: SimpleNamespace, regeln: list[dict], v: int, ziel: float) -> dict:
    """Ø Monat beim größten Einsatz, mit dem der größte Rücksetzer `ziel` (in %, negativ) nicht übersteigt. Nie mehr als 100 %. Erst grob in ganzen Prozent gesucht, dann fein."""
    x = np.linspace(0.01, 1, 100)
    for _ in range(2):
        y = rechne(spalten(k, len(x)), regeln, einsatz=x, konto=True)
        i = int(np.flatnonzero(-100 * y.dd[v] >= ziel - 0.005).max())
        gut = dict(einsatz=float(x[i]), monat=100 * (float(y.konto[-1, v, i]) ** (1 / (12 * k.jahre)) - 1), dd=-100 * float(y.dd[v, i]))
        if x[i] == 1:
            break
        x = np.linspace(x[i], min(1.0, x[i] + 0.01), 51)
    return gut


def an_einem_ort(o: Ort, wer: dict) -> dict:
    """Alle Zahlen für den Bericht. wer: Name -> Regel, A und Halten kommen immer dazu."""
    regeln, k, schluss, spaeter = list(wer.values()), echt(o), echt(Ort(o.name, vergleich.zum_schluss(o.korb), o.s)), echt(o, 1)
    wie_a = SimpleNamespace(**{**vars(k), "z": np.where(np.logical_and(k.tage >= daten.tag(ABSTURZ[0]), k.tage <= daten.tag(ABSTURZ[1]))[:, None, None], np.nan, k.z)})     # ohne Maß wartet niemand
    x = {n: rechne(q, regeln, f * rechner.KOSTEN, konto=True) for n, q, f in (("einfach", k, 1), ("doppelt", k, 2), ("schluss", schluss, 1), ("tag_spaeter", spaeter, 1), ("absturz_wie_a", wie_a, 1))}
    ruhig = np.logical_not(np.logical_and(k.tage >= daten.tag(CORONA[0]), k.tage <= daten.tag(CORONA[1])))
    e, ziel, d = ertrag(k, x["einfach"]), kennzahlen(k, rechne(k, [], einsatz=0.5, konto=True), -1)["dd"], {}
    voll, ohne = vorsprung(e)[:, 0], vorsprung(e[ruhig])[:, 0]
    for v, n in enumerate([*wer, "A"]):
        v = -1 if n == "A" else v
        d[n] = dict(kennzahlen(k, x["einfach"], v), **{z: kennzahlen(k, x[z], v) for z in ("doppelt", "schluss", "tag_spaeter", "absturz_wie_a")}, gleich_tief=gleich_tief(k, regeln, v, ziel),
                    anteil=100 * float(x["einfach"].anteil[:, v, 0].mean(dtype=float)))
        if v >= 0:
            f = faelle(k, x["einfach"], v)
            mehr = 2100 * (e[:, v, 0] - e[:, -1, 0]).astype(float)
            d[n] |= dict(vorsprung=float(voll[v]), ohne_corona=float(ohne[v]), mehr=float(mehr.mean()), mehr_ohne_corona=float(mehr[ruhig].mean()), faelle=len(f), geholfen=sum(q["wirkung"] > 0 for q in f),
                         schlimmste=sorted(f, key=lambda q: q["wirkung"])[:3], beste=sorted(f, key=lambda q: -q["wirkung"])[:3], wartende_orders=float(x["einfach"].zahl[v, 0]) / k.jahre,
                         tage=float(x["einfach"].gewartet[v, 0]) / max(int(x["einfach"].zahl[v, 0]), 1),
                         umkehr=100 * float(((x["einfach"].anteil[:, v, 0] - x["einfach"].anteil[:, -1, 0]) * k.weg[:, 0]).sum() / x["einfach"].groesse[v, 0]))
    h, h2 = halten(o), halten(o, 2 * rechner.KOSTEN)
    d["Halten"] = {a: h[a] for a in ("monat", "jahr", "dd", "calmar", "jahre_plus", "je_jahr")} | dict(doppelt=dict(calmar=h2["calmar"]))
    return d


def startmonate(korb: Korb, wer: dict, erster: str = "2011-01", letzter: str = "2018-01", bis: str = pruefung.PRUEFEN[1]) -> dict:
    """Hängt das Ergebnis am Startmonat? Jeder Monat ist einmal der Anfang. Calmar gegen Halten und gegen A, mit einfachen und doppelten Kosten.
    Alle Starts laufen nebeneinander: Vor seinem Start hält ein Konto nichts und wartet auf nichts."""
    monate = np.arange(np.datetime64(erster, "M"), np.datetime64(letzter, "M") + np.timedelta64(1, "M"))
    k = spalten(echt(Ort("Start", korb, rechner.zeitraum(korb.welt.tage, f"{erster}-01", bis))), len(monate))
    ab = np.searchsorted(k.tage, [daten.tag(f"{m}-01") for m in monate])
    noch_nicht = np.arange(len(k.tage))[:, None] < ab
    k.soll, k.z, k.jahre = np.where(noch_nicht, 0.0, k.soll), np.where(noch_nicht[:, None], np.nan, k.z), (k.tage[-1] - k.tage[ab]) / 365.25
    je = [rechne(k, list(wer.values()), f * rechner.KOSTEN, konto=True).calmar for f in (1, 2)]                # (wer + A, Starts)
    k.soll = np.where(noch_nicht, 0.0, 1.0)
    halten = rechne(k, [], konto=True).calmar[-1]
    return dict(zahl=len(monate), **{n: dict(gate=int((je[0][v] > halten).sum()), doppelt=int((je[1][v] > halten).sum()), ueber_a=int((je[0][v] > je[0][-1]).sum()),
                                             ueber_a_doppelt=int((je[1][v] > je[1][-1]).sum())) for v, n in enumerate([*wer, "A"])})


def pruefen(R: dict, null: dict, wahl: dict, n: int = ZIEHUNGEN) -> dict:
    """Einmal: der Kandidat 2013–2020 und in der langen Zeit, daneben A und Halten. Dann zur Ansicht die anderen 23, ausführlich die bis 2012 beste jeder anderen Seite."""
    k, (etf, lang) = wahl["kandidat"], pruef_orte(R)
    fehler = zukunftsblick(lambda r: [o.korb for o in pruef_orte(r)], R)
    if fehler:
        raise AssertionError(f"Blick in die Zukunft: {fehler}")
    wer = {"Kandidat": VARIANTEN[k]}
    for s in SEITEN:
        if s != VARIANTEN[k]["seite"]:
            wer[SEITEN[s]] = VARIANTEN[max((v for v, p in enumerate(VARIANTEN) if p["seite"] == s), key=lambda v: wahl["varianten"][v]["glatt"])]
    orte = {o.name: an_einem_ort(o, wer) for o in (etf, lang)}
    zehn = zehn_maerkte(R)
    maerkte = [echt(o) for o in zehn]
    x = messen(maerkte, VARIANTEN)
    if int(suche(x.depot)[1][0]) != k:
        raise AssertionError("Mit den Daten bis 2020 käme ein anderer Kandidat heraus: Der Schritt `lernen` passt nicht dazu.")
    zieh = verschiebungen(len(x.alle) - x.schnitt, n)
    bis12, neu = falsche_zeit(x, zieh[0], 0)[:, 0], falsche_zeit(x, zieh[1], 1)[:, 0]
    nr = np.einsum("ij,js->is", GLATT, bis12).argmax(0)
    falsch2, beide = np.minimum(bis12[nr, np.arange(n)], neu[nr, np.arange(n)]), float(x.depot[:, k, 0].min())
    alle, zeiten = [(o, echt(o)) for o in (etf, lang)], _liste(je_zeit(maerkte, x))
    einfach, doppelt = ([rechne(q, VARIANTEN, f * rechner.KOSTEN, konto=True) for _, q in alle] for f in (1, 2))
    zeilen = [dict(name=name(p), depot_neu=float(x.depot[1, v, 0]), p_neu=anteil(null["depot"][1, v], x.depot[1, v, 0]), ohne_corona=float(x.ohne_corona[v, 0]),
                   calmar=[float(y.calmar[v, 0]) for y in einfach], calmar_doppelt=[float(y.calmar[v, 0]) for y in doppelt], monat=[kennzahlen(q, y, v)["monat"] for (_, q), y in zip(alle, einfach)],
                   dd=[-100 * float(y.dd[v, 0]) for y in einfach], umkehr_neu=zeiten["2013–2020"]["umkehr"][v]) for v, p in enumerate(VARIANTEN)]
    a = [float(y.calmar[-1, 0]) for y in (*einfach, *doppelt)]
    besser = [all(c > b for c, b in zip((*z["calmar"], *z["calmar_doppelt"]), a)) for z in zeilen]
    tor = {**{w: gates(etf, p) for w, p in wer.items()}, "A": gates(etf, None)}
    p2 = {w: dict(falsche_zeit=anteil(falsch2, y), ohne_umkehr=anteil(null["wert2"], y)) for w, y in (("Kandidat", beide), ("A unverändert", 0.0), ("Halten", min(halten_im_depot(maerkte, x, q) for q in (slice(0, x.schnitt), slice(x.schnitt, None)))))}
    d = dict(orte=orte, gates=tor, varianten=zeilen, calmar_a=a, besser_als_a_alle=besser, probe2=p2, probe2_wert=beide, zufall2=dict(falsche_zeit=np.quantile(falsch2, (0.5, 0.95)).tolist(),
             ohne_umkehr=np.quantile(null["wert2"], (0.5, 0.95)).tolist()), depot=x.depot[:, k, 0].tolist(), depot_ohne_corona=float(x.ohne_corona[k, 0]),
             maerkte={w: {o.name: float(y) for o, y in zip(zehn, x.neu[:, VARIANTEN.index(p), 0])} for w, p in wer.items()}, schlimmste_welt={n: {o.name: sorted(faelle(m, rechne(m, [p]), 0), key=lambda q: q["wirkung"])[:3] for o, m in zip(zehn, maerkte)} for n, p in wer.items()},
             startmonate=startmonate(etf.korb, wer), zeiten=zeiten, wer=wer)
    e = orte[etf.name]["Kandidat"]
    d["bedingungen"] = {"1 beide Hälften, 7 von 10 Märkten": wahl["breit"], "2 Probe 1, falsche Zeit": bool(wahl["probe1"]["Kandidat"]["falsche_zeit"] <= ERLAUBT),
                        "2 Probe 1, ohne Umkehr": bool(wahl["probe1"]["Kandidat"]["ohne_umkehr"] <= ERLAUBT), "2 Probe 2, falsche Zeit": bool(p2["Kandidat"]["falsche_zeit"] <= ERLAUBT),
                        "2 Probe 2, ohne Umkehr": bool(p2["Kandidat"]["ohne_umkehr"] <= ERLAUBT), "3 alle Gates": tor["Kandidat"]["bestanden"], "4 besser als A in beiden Zeiträumen": besser[k],
                        "5 auch ohne Februar bis Juni 2020": bool(min(e["ohne_corona"], d["depot_ohne_corona"]) > 0)}
    d["besser_als_a"] = all(d["bedingungen"].values())
    return d


# ---------------------------------------------------------------------------
# 6 Warum? Nur für den Bericht, entscheidet nichts
ABSCHNITTE = [("bis Februar 1999", "1926-01-01", "1999-03-02"), ("März 1999 bis 2012", BRUCH, LERNEN_BIS), ("2013–2020", *pruefung.PRUEFEN)]
USA = ("US-Gesamtmarkt", "sp500", "nasdaq")


def ein_vergleich(paket: int) -> dict:
    """Ein Paket Kursverläufe ohne Umkehr: Wie viel „Umkehr“ je Order ist allein vom üblichen Auf und Ab zu erwarten, je Zeitabschnitt?"""
    v = vorlage()
    rng = np.random.default_rng([SAAT, 2000 + paket])
    maerkte, _ = erfundene_orte(v, rng.choice([-1.0, 1.0], (len(v.tage), PAKET)), 0.0, False)
    return je_zeit(maerkte, messen(maerkte, VARIANTEN, teile=False))


def orders_von(k: SimpleNamespace) -> np.ndarray:
    """(T,) -1 Verkauf, +1 Kauf, 0 nichts: die Orders von A, abgelesen am Anteil vor und nach dem Handel."""
    a, w = rechne(k, []).anteil[:, 0, 0].astype(float), k.weg[:, 0]
    vorher = np.concatenate([[0.0], a[:-1] * (1 + w[:-1]) / (1 + a[:-1] * w[:-1])])
    return np.where(np.abs(a - vorher) > 1e-4, np.sign(a - vorher), 0.0)


def danach(maerkte: list[SimpleNamespace], n: int = 1, grenze: float = 1.0, tage: int = 2) -> dict:
    """Weg der nächsten Tage ab dem Handelskurs, minus der übliche Weg desselben Marktes in dieser Zeit, in %: nach jeder starken Bewegung, und nur an den Tagen, an denen A dann auch
    handeln will. Alle Fälle der Märkte zusammen: (Mittel, Zufallsbereich ±, Zahl). Warten hilft, wenn nach einem Rückgang ein Plus steht und nach einem Anstieg ein Minus."""
    out = {}
    for abschnitt, von, bis in ABSCHNITTE:
        werte, gleich = {x: [] for x in ("Rückgang", "Rückgang, A verkauft", "Anstieg", "Anstieg, A kauft")}, {}
        for k in maerkte:
            q = rechner.zeitraum(k.tage, von, bis)
            if q.stop - q.start < 250:
                continue
            lauf, m, order, tag = np.concatenate([[0.0], np.cumsum(np.log1p(k.weg[:, 0]))]), k.z[q, MASSE.index(n), 0], orders_von(k)[q], np.log(k.on[q, 0] * k.idt[q, 0])
            i = np.arange(len(k.tage))[q]
            w = lauf[np.minimum(i + tage, len(k.tage))] - lauf[i]
            w, tag = 100 * (w - w.mean()), tag - tag.mean()
            gleich[k.name] = float((tag[1:] * tag[:-1]).mean() / tag.var())
            for x, ja in (("Rückgang", m < -grenze), ("Rückgang, A verkauft", np.logical_and(m < -grenze, order < 0)), ("Anstieg", m > grenze), ("Anstieg, A kauft", np.logical_and(m > grenze, order > 0))):
                werte[x].append(np.stack([w[ja], k.tage[q][ja] // 7]))
        mittel = lambda y: float(np.mean(y)) if y else None
        out[abschnitt] = dict(gleichlauf_usa=mittel([y for x, y in gleich.items() if x in USA]), gleichlauf_andere=mittel([y for x, y in gleich.items() if x not in USA]))
        for x, y in werte.items():
            y = np.concatenate(y, 1)
            woche = np.unique(y[1], return_inverse=True)[1]                                 # Fälle derselben Woche zählen als einer: Die Märkte laufen gemeinsam
            out[abschnitt][x] = (float(y[0].mean()), float(np.sqrt((np.bincount(woche, y[0] - y[0].mean()) ** 2).sum()) / y.shape[1]), y.shape[1])
    return out


def erklaeren(R: dict, prozesse: int = 2, n: int = 200) -> dict:
    """Je Zeitabschnitt und Seite (Mittel ihrer acht Varianten): echte Umkehr je Order und echter Vorsprung, daneben, was ohne Umkehr zu erwarten wäre (Mitte, 5 und 95 %)."""
    maerkte = [echt(o) for o in zehn_maerkte(R)]
    echte = je_zeit(maerkte, messen(maerkte, VARIANTEN, teile=False))
    with ProcessPoolExecutor(prozesse) as pool:
        ohne = list(pool.map(ein_vergleich, range(n // PAKET)))
    zeiten = {}
    for z, e in echte.items():
        zeiten[z] = {}
        for s in SEITEN:
            v = [i for i, p in enumerate(VARIANTEN) if p["seite"] == s]
            zeiten[z][SEITEN[s]] = {a: dict(echt=float(e[a][v].mean()), ohne_umkehr=np.quantile(np.concatenate([o[z][a][v].mean(0) for o in ohne]), (0.5, 0.05, 0.95)).tolist()) for a in ("umkehr", "vorsprung")}
    return dict(verlaeufe=n, zeiten=zeiten, danach={f"{m} Tag{'e' * (m > 1)}, Grenze {g}": danach(maerkte, m, g) for m in (1, 3) for g in (1.0, 1.5)})


# ---------------------------------------------------------------------------
# 7 Schritte
def angemeldet() -> bool:
    with PROTOKOLL.open(encoding="utf-8", newline="") as f:
        return any(z["familie"] == IM_PROTOKOLL for z in csv.DictReader(f, delimiter=";"))


def _prozesse() -> int:
    return int(sys.argv[2]) if len(sys.argv) > 2 else 2


def _null() -> dict:
    p = protokoll.ordner(FAMILIE) / "zufall.npz"
    if not p.exists():
        raise SystemExit("Erst `zufall`: Ohne Maßstab wird keine echte Variante gerechnet.")
    with np.load(p) as d:
        return {k: d[k] for k in d.files}


def schritt_eichen() -> dict:
    if not angemeldet():
        raise SystemExit("Erst anmelden (suchprotokoll.csv), dann rechnen.")
    return eichen(_prozesse(), sag=lambda *x: print(*x, flush=True))


def schritt_zufall() -> dict:
    if not protokoll.lade(FAMILIE, "eichen"):
        raise SystemExit("Erst `eichen`.")
    x = zufall(_prozesse(), sag=lambda *x: print(*x, flush=True))
    np.savez_compressed(protokoll.ordner(FAMILIE) / "zufall.npz", **x)
    return dict(verlaeufe=len(x["wert1"]), grenze1=float(np.quantile(x["wert1"], 0.95)), grenze2=float(np.quantile(x["wert2"], 0.95)), breit=float(x["breit"].mean()),
                gewaehlt=np.bincount(x["wahl"], minlength=len(VARIANTEN)).tolist())


def schritt_lernen() -> dict:
    d = lernen(daten.reihen(), _null())
    protokoll.aufschreiben(FAMILIE, "lernen", [{"orders_von_a": p} for p in VARIANTEN], lernen=[z["vorsprung"] for z in d["varianten"]])
    return d


def schritt_pruefen() -> dict:
    wahl = protokoll.lade(FAMILIE, "lernen")
    if not wahl:
        raise SystemExit("Erst `lernen`: Der Kandidat muss feststehen, bevor 2013–2020 gerechnet wird.")
    return pruefen(daten.reihen(), _null(), wahl)


def schritt_erklaeren() -> dict:
    if not protokoll.lade(FAMILIE, "pruefen"):
        raise SystemExit("Erst `pruefen`.")
    return erklaeren(daten.reihen(), _prozesse())


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    schritte = {"eichen": schritt_eichen, "zufall": schritt_zufall, "lernen": schritt_lernen, "pruefen": schritt_pruefen, "erklaeren": schritt_erklaeren}
    schritt = sys.argv[1] if len(sys.argv) > 1 else ""
    if schritt in schritte:
        protokoll.speichere(FAMILIE, schritt, schritte[schritt]())
        print(f"gespeichert: {protokoll.ordner(FAMILIE) / schritt}.json")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
