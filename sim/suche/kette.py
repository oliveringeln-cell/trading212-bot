"""Zwei Zusatzfragen auf Zufallsmärkten, beide nur Information.

  python -m sim.suche.kette zufall|zusatzprobe [--n 1000] [--prozesse 10]      ganze Kette, 4-Wochen- oder 12-Wochen-Stücke
  python -m sim.suche.kette gates [--n 1000] [--prozesse 10]                   wie oft besteht irgendeine Variante alle Gates?

**Ganze Kette hinter Familie D**, vorab angemeldet in gemeinsam/wissen/taktik-suche-2.md.
Der Zufallsvergleich von D zählt nur die 18 neuen Varianten. Die beiden Teile von D sind aber schon vorher ausgesucht worden, aus
540 und 216 Varianten und auf denselben Kursen. Hier läuft deshalb auf jedem Zufallsmarkt alles von vorn:
  1. Familie A, alle 540 Varianten: die beste nach der normalen Auswahlregel wird der Teil „A“
  2. Rotation, alle 216 Varianten: Filter, Gewichtung und Takt der besten auf „Lernen“ (so standen sie auch für D fest)
  3. Familie D mit diesen beiden Teilen, 18 Varianten, Handelsschwelle = die halbe Schwelle des gefundenen A
Verglichen wird der beste glatte Wert aus Schritt 3 mit dem echten Kandidaten D. Es sind dieselben Zufallsmärkte wie bei D.

**Gates auf Zufallsmärkten**, nicht vorab angemeldet, angeregt durch die Prüfung von Suche 1: Wie viel ist es wert, dass eine
Variante alle sechs Gates besteht? Gerechnet auf dem Euro-Korb aus Indexdaten 2013 bis 2020, für beide Familien.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import replace

import numpy as np

from sim.suche import bausteine, daten, protokoll, pruefung, rechner, suche, zufall
from sim.suche.familien.geteiltes_konto import FAMILIE as D
from sim.suche.familien.rotation import FAMILIE as B, ROTATION
from sim.suche.familien.trend_je_anlage import FAMILIE as E
from sim.suche.familien.trend_schwankung import FAMILIE as A
from sim.suche.mutation import raster
from sim.suche.welten import Korb, anleger_de

NUR_ROTATION = replace(B, raeume=[ROTATION])


def kette(R: dict, rng) -> dict:
    """Schritte 1 bis 3 auf einem Markt. Tauscht die beiden festen Teile von D nur für diese eine Rechnung aus."""
    a = suche.durchlauf(A, R, rng)["bester"]
    r = suche.durchlauf(NUR_ROTATION, R, rng)["top"][0]["taktik"]
    alt = bausteine.KANDIDAT_A, bausteine.rotation_teil
    bausteine.KANDIDAT_A = {b: a[b] for b in ("trend", "schwankung")}
    bausteine.rotation_teil = lambda p: {"rotation": {**r["rotation"], "monate": p["monate"], "anzahl": p["anzahl"]}, "geldmarkt": {}, "takt": r["takt"]}
    try:
        f = replace(D, raeume=[{**D.raeume[0], "schwelle": {"punkte": [a["schwelle"]["punkte"] / 2]}}])
        e = suche.durchlauf(f, R, rng)
    finally:
        bausteine.KANDIDAT_A, bausteine.rotation_teil = alt
    return dict(statistik=e["statistik"], bester=e["bester"], teil_a=a, teil_rotation=r)


def _ein_lauf(auftrag):
    nummer, art = auftrag
    if art not in zufall._Q:
        zufall._Q[art] = zufall.Quelle(daten.reihen(), art)
    rng = np.random.default_rng([suche.SAAT, nummer, list(zufall.ART).index(art)])
    return dict(nummer=nummer, **kette(zufall._Q[art].mische(rng), rng))


# ---------------------------------------------------------------------------
def bestehen(f, korb: Korb, von, bis) -> list[bool]:
    """Welche Varianten von f bestehen alle sechs Gates? Dieselben Regeln wie pruefung.gates, nur alle Varianten auf einmal gerechnet."""
    alle = [t for r in f.raeume for t in raster(r)]
    nr = {bausteine.schluessel(t): i for i, t in enumerate(alle)}
    w, s, ks = korb.welt, rechner.zeitraum(korb.welt.tage, von, bis), bausteine.nutzt(alle[0], korb)
    assert all(bausteine.nutzt(t, korb) == ks for t in alle)                    # ein Maßstab für alle
    W = np.stack([pruefung._erste_zeile(bausteine.gewichte(t, korb)[:s.stop], s.start) for t in alle], axis=1)[:, None]
    h = np.array([bausteine.schwelle(t) for t in alle])
    (e1, _, verkauft), (e2, _, _) = (rechner.lauf(w.on[s][:, None], w.idt[s][:, None], W, h, x * f.kosten) for x in (1, 2))
    k1, k2 = ([rechner.kennzahlen(e[:, 0, i], w.tage[s]) for i in range(len(alle))] for e in (e1, e2))
    ziel = max(pruefung._calmar(pruefung.konto(pruefung.fest(korb, x), korb, von, bis, 0.0, f.kosten)) for x in ([korb.kern], ks))
    c = np.array([pruefung._calmar(k) for k in k1])
    nachbar = np.array([min(c[nr[bausteine.schluessel(n)]] for n in f.nachbarn(t)) for t in alle])
    return [bool(c[i] > ziel and k1[i]["dd"] >= -20.0 and k1[i]["jahre_plus"] >= 0.60 and c[i] > 0 and nachbar[i] >= 0.70 * c[i]
                 and pruefung._calmar(k2[i]) > ziel and verkauft[0, i] >= f.min_trades) for i in range(len(alle))]


def _gates_lauf(auftrag):
    nummer, art = auftrag
    if art not in zufall._Q:
        zufall._Q[art] = zufall.Quelle(daten.reihen(), art)
    rng = np.random.default_rng([suche.SAAT, nummer, list(zufall.ART).index(art)])
    k = Korb(anleger_de(zufall._Q[art].mische(rng)))
    return {f.name: sum(bestehen(f, k, *pruefung.PRUEFEN)) for f in (D, E)}


def gates_auf_zufall(n: int, prozesse: int) -> dict:
    """Familie -> echte Zahl der bestandenen Varianten auf demselben Korb und, je Art, in wie vielen Zufallsmärkten mindestens eine besteht."""
    from concurrent.futures import ProcessPoolExecutor
    k = Korb(anleger_de(daten.reihen()))
    out = {f.name: {"echt": sum(bestehen(f, k, *pruefung.PRUEFEN))} for f in (D, E)}
    with ProcessPoolExecutor(min(prozesse, 20)) as ex:
        for art in zufall.ART:
            x = list(ex.map(_gates_lauf, [(i, art) for i in range(n)], chunksize=5))
            for f in out:
                y = np.array([z[f] for z in x])
                out[f][art] = dict(n=n, mindestens_eine=int((y > 0).sum()), im_mittel=float(y.mean()))
                print(f"  {f}, {art}: in {(y > 0).sum()} von {n} Zufallsmärkten besteht mindestens eine Variante alle Gates, im Mittel {y.mean():.2f} "
                      f"(echt, gleicher Korb: {out[f]['echt']})", flush=True)
    protokoll.speichere("alle", "gates_zufall", out)
    return out


def main(argv=None) -> int:
    from concurrent.futures import ProcessPoolExecutor
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="python -m sim.suche.kette")
    p.add_argument("art", choices=[*zufall.ART, "gates"])
    p.add_argument("--n", type=int, default=1000)
    p.add_argument("--prozesse", type=int, default=10)
    x = p.parse_args(argv)
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    if x.art == "gates":
        gates_auf_zufall(x.n, x.prozesse)
        return 0
    echt, name, t0 = protokoll.lade(D.name, "pruefen")["glatt_gesamt"], f"kette_{x.art}", time.time()
    da = (protokoll.lade(D.name, name) or {}).get("laeufe", [])                 # nach einem Abbruch geht es hier weiter
    with ProcessPoolExecutor(min(x.prozesse, 20)) as ex:
        for e in ex.map(_ein_lauf, [(k, x.art) for k in range(len(da), x.n)], chunksize=1):
            da.append(e)
            if len(da) % max(x.n // 10, 1) == 0:
                s = np.array([y["statistik"] for y in da])
                d = dict(p=zufall.p_wert(echt, s), n=len(s), echt=echt, mitte=float(np.median(s)), p95=float(np.quantile(s, 0.95)), hoechster=float(s.max()), laeufe=da)
                protokoll.speichere(D.name, name, d)
                print(f"  ganze Kette, {x.art}: {len(s)}/{x.n}  echt {echt:.2f}, Zufall Mitte {d['mitte']:.2f}, 95-%-Marke {d['p95']:.2f}, "
                      f"höchster {d['hoechster']:.2f}, p = {100 * d['p']:.2f} %  ({time.time() - t0:.0f} s)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
