"""Die ganze Kette hinter Familie D auf Zufallsmärkten. Nur Information, vorab angemeldet in gemeinsam/wissen/taktik-suche-2.md.

  python -m sim.suche.kette zufall|zusatzprobe [--n 1000] [--prozesse 10]      4-Wochen- oder 12-Wochen-Stücke

Der Zufallsvergleich von D zählt nur die 18 neuen Varianten. Die beiden Teile von D sind aber schon vorher ausgesucht worden, aus
540 und 216 Varianten und auf denselben Kursen. Hier läuft deshalb auf jedem Zufallsmarkt alles von vorn:
  1. Familie A, alle 540 Varianten: die beste nach der normalen Auswahlregel wird der Teil „A“
  2. Rotation, alle 216 Varianten: Filter, Gewichtung und Takt der besten auf „Lernen“ (so standen sie auch für D fest)
  3. Familie D mit diesen beiden Teilen, 18 Varianten, Handelsschwelle = die halbe Schwelle des gefundenen A
Verglichen wird der beste glatte Wert aus Schritt 3 mit dem echten Kandidaten D. Es sind dieselben Zufallsmärkte wie bei D.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import replace

import numpy as np

from sim.suche import bausteine, daten, protokoll, suche, zufall
from sim.suche.familien.geteiltes_konto import FAMILIE as D
from sim.suche.familien.rotation import FAMILIE as B, ROTATION
from sim.suche.familien.trend_schwankung import FAMILIE as A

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


def main(argv=None) -> int:
    from concurrent.futures import ProcessPoolExecutor
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="python -m sim.suche.kette")
    p.add_argument("art", choices=list(zufall.ART))
    p.add_argument("--n", type=int, default=1000)
    p.add_argument("--prozesse", type=int, default=10)
    x = p.parse_args(argv)
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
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
