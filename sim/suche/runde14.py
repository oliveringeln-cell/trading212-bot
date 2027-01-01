"""Suche 14: Orders von A besser timen. Hilft es, eine fällige Order ein paar Tage zurückzuhalten, wenn der Markt gerade stark in ihre
Richtung gelaufen ist?

  python -m sim.suche.runde14 eichen [Prozesse]    Schritt 1: Könnte ein guter Fund bestehen? Nur erfundene Kurse, ohne und mit Umkehr

Regel, Varianten, Auswahlmaß, Proben, Bedingungen und die Abbruch-Regel stehen in gemeinsam/wissen/taktik-suche-14.md und waren angemeldet, bevor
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

from sim.suche import daten, protokoll, pruefung, rechner
from sim.suche.bausteine import schwankung_je_jahr, ueber_durchschnitt
from sim.suche.runde10 import PROTOKOLL, Ort, anteil, pruef_orte, vorsprung, waehle, zehn_maerkte
from sim.suche.vergleich import A

FAMILIE = "orders_von_a"
IM_PROTOKOLL = "Orders von A timen"
SAAT, ZIEHUNGEN, FASSUNGEN, PAKET, ERLAUBT = 14, 2000, 400, 25, 0.05
CORONA = ("2020-02-01", "2020-06-30")                            # ein einziger Absturz darf das Ergebnis nicht tragen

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


def echt(o: Ort, **grund) -> SimpleNamespace:
    """Die echten Kurse eines Marktes."""
    w, k = o.korb.welt, o.korb.kern
    close, karte = w.sig[k]
    return kurse(o.name, w.tage, w.on[:, [k]], w.idt[:, [k]], *signale(close[:, None], karte, **grund), o.s)


def rechne(k: SimpleNamespace, regeln: list[dict], kosten: float = rechner.KOSTEN, schwelle: float = SCHWELLE, einsatz: float = 1.0, konto: bool = False) -> SimpleNamespace:
    """Viele Konten auf einmal, Rechnung wie in rechner._lauf1, dazu das Warten. Zuletzt kommt immer A dazu (wartet nie), alle Felder haben V + 1 Zeilen.
    anteil (T, V + 1, D): nach dem Handel. kosten (T, V + 1, D): Anteil vom Konto. konto=True: dazu Kontostand, größter Rücksetzer und Calmar."""
    r = [*regeln, dict(seite="", n=1, grenze=0.0, tage=0, ende="a")]
    nr = np.array([MASSE.index(x["n"]) for x in r])
    grenze, hoechstens = np.array([x["grenze"] for x in r])[:, None], np.array([x["tage"] for x in r])[:, None]
    verkauf, kauf, gegen = (np.array([f(x) for x in r])[:, None] for f in (lambda x: "V" in x["seite"], lambda x: "K" in x["seite"], lambda x: x["ende"] == "b"))
    (T, D), V, h, c2 = k.on.shape, len(r), schwelle * einsatz, kosten / 200
    H, bar, hoch, dd = np.zeros((V, D)), np.ones((V, D)), np.ones((V, D)), np.zeros((V, D))
    zaehler, richtung = np.zeros((V, D), int), np.zeros((V, D))
    a, c, E = np.empty((T, V, D), np.float32), np.empty((T, V, D), np.float32), np.empty((T, V, D)) if konto else None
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
            groesse += np.where(beginnt, np.abs(d) / G, 0.0)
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
                E[t] = bar + H
                hoch = np.maximum(hoch, E[t])
                dd = np.maximum(dd, 1 - E[t] / hoch)
    out = SimpleNamespace(anteil=a, kosten=c, verkaeufe=verkaeufe, orders=orders, zahl=zahl, gewartet=gewartet, groesse=groesse)
    if konto:
        out.konto, out.dd, out.calmar = E, dd, (E[-1] ** (1 / k.jahre) - 1) / np.maximum(dd, 1e-9)
    return out


def ertrag(k: SimpleNamespace, x: SimpleNamespace) -> np.ndarray:
    """Tageserträge (T, V + 1, D) von Handelskurs zu Handelskurs."""
    return x.anteil * k.weg[:, None].astype(np.float32) - x.kosten


# ---------------------------------------------------------------------------
# 2 Vorsprung vor A im Welt-Depot, und dieselben Wartezeiten zur falschen Zeit
VERSCHIEBEN = (60, 1000)                                         # so viele Tage vor oder zurück, in „Prüfen“ bis ans Ende des Zeitraums


def messen(maerkte: list[SimpleNamespace], regeln: list[dict]) -> SimpleNamespace:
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


def proben(x: SimpleNamespace, n: int = ZIEHUNGEN, wahl_aus: slice = slice(None)) -> SimpleNamespace:
    """Auswahl und beide Proben für 24 Varianten (wahl_aus). In jeder Ziehung wird wie in echt gewählt. Felder je Welt (D,)."""
    d = np.arange(x.depot.shape[2])
    depot = x.depot[:, wahl_aus]
    g, wahl = waehle(depot, GLATT)
    zieh = verschiebungen(len(x.alle) - x.schnitt, n)
    teil = SimpleNamespace(**{**vars(x), "summe": x.summe[:, [*range(x.summe.shape[1] - 1)[wahl_aus], -1]],
                              "teile": [SimpleNamespace(i=m.i, weg=m.weg, mehr=m.mehr[:, wahl_aus], gespart=m.gespart[:, wahl_aus]) for m in x.teile]})
    lernen, neu = falsche_zeit(teil, zieh[0], 0), falsche_zeit(teil, zieh[1], 1)
    glatt = np.einsum("ij,jds->ids", GLATT, lernen)
    w = glatt.argmax(0)                                                                     # (D, Ziehungen)
    holen = lambda y: np.take_along_axis(y, w[None], 0)[0]
    null1, null2 = glatt.max(0), np.minimum(holen(lernen), holen(neu))
    beide = depot[:, wahl, d].min(0)
    return SimpleNamespace(glatt=g, wahl=wahl, beide=beide, null1=null1, null2=null2, p1=np.array([anteil(null1[j], g[wahl[j], j]) for j in d]),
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
# 4 Schritte
def angemeldet() -> bool:
    with PROTOKOLL.open(encoding="utf-8", newline="") as f:
        return any(z["familie"] == IM_PROTOKOLL for z in csv.DictReader(f, delimiter=";"))


def schritt_eichen() -> dict:
    if not angemeldet():
        raise SystemExit("Erst anmelden (suchprotokoll.csv), dann rechnen.")
    return eichen(int(sys.argv[2]) if len(sys.argv) > 2 else 2, sag=lambda *x: print(*x, flush=True))


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    schritte = {"eichen": schritt_eichen}
    schritt = sys.argv[1] if len(sys.argv) > 1 else ""
    if schritt in schritte:
        protokoll.speichere(FAMILIE, schritt, schritte[schritt]())
        print(f"gespeichert: {protokoll.ordner(FAMILIE) / schritt}.json")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
