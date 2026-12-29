"""Eichung: Würden die drei Zufallsproben einen echten Frühwarner überhaupt finden?

  python -m sim.suche.eichung [--prozesse 2]      alle erfundenen Warner durchrechnen (rund 1,5 Stunden, macht nach einem Abbruch weiter), Tabelle zeigen

Die Familie Kreditklima bekommt statt der echten Reihen erfundene: dieselben Tagesänderungen in zufälliger Reihenfolge, dazu Wissen über
die Zukunft. Stufe 1 heißt: Fällt der S&P 500 in den nächsten 40 Handelstagen um 10 %, steht der Risikoaufschlag schon heute gut 10 %
höher (Stufe 2: gut 20 %). Stufe 0 weiß nichts. Danach läuft alles wie in echt: Suche, Gates, Kandidat, drei Proben. Kurse bis 2020.

Das ist keine Taktik und keine Variante der Suche: Der erfundene Warner schaut mit Absicht in die Zukunft. Es war nicht vorab angemeldet
und ändert am Urteil über die Familien nichts. Ergebnis: gemeinsam/wissen/taktik-suche-3.md
"""
from __future__ import annotations

import argparse
import os
import sys
from itertools import accumulate

import numpy as np
import pandas as pd

from sim.suche import daten, protokoll, pruefung, quellen, runde3, suche, zufall
from sim.suche.daten import SIEGEL_AB, kalender

VORAUS = 40                                                # so viele Handelstage sieht der erfundene Warner voraus
SUCHEN = 59                                                # Zufalls-Suchen je Probe (echt: 1.000). Kleinstes mögliches p = 1/60 = 1,7 %
FAELLE = {0.0: 60, 1.0: 12, 2.0: 12, 3.0: 12, 4.0: 12}     # Stufe -> Zahl der erfundenen Warner
GRENZE = {"zufall": 1.5 / 60, "zusatzprobe": 0.05, "verschiebung": 0.05}     # statt 1 % heißt es bei 4 Wochen: keine der 59 war mindestens so gut
_R: dict = {}


def erfunden(R: dict, nr: int, stufe: float, lies):
    """Liest wie `lies` (quellen.lies_forschung), nur Risikoaufschlag und Zinskurve sind erfunden. Gleiche Nummer = gleicher Zufall."""
    rng, sp, out = np.random.default_rng([77, nr]), R["sp500"], {}
    x = pd.Series(np.log(sp.close), index=kalender(sp.tage))
    kommt = (x.shift(-VORAUS) - x).fillna(0.0)                                  # Bewegung des S&P 500 in den nächsten 40 Tagen
    for s in ("FRED_BAA10Y", "FRED_T10Y3M"):
        d = lies(s)["close"]
        d = d[d.index < SIEGEL_AB]
        y = np.log(d.to_numpy()) if s == "FRED_BAA10Y" else d.to_numpy()
        k, c = np.polyfit(y[:-1], np.diff(y), 1)                                # Schritt = c + k x Stand + Rest, wie in warner.Zufallsstuecke
        rest = np.diff(y) - (c + k * y[:-1])
        von = rng.integers(0, len(rest) - 60, size=len(rest) // 60 + 1)         # die Reste in Stücken von 3 Monaten neu gemischt, manchmal gespiegelt
        rest = np.concatenate([rest[i:i + 60] for i in von])[:len(rest)] * rng.choice([-1.0, 1.0])
        y = np.fromiter(accumulate(rest.tolist(), lambda a, e: a + c + k * a + e, initial=float(y.mean())), float)
        if s == "FRED_BAA10Y":
            y = np.exp(y - stufe * kommt.reindex(d.index, method="ffill").fillna(0.0).to_numpy())
        out[s] = pd.DataFrame(dict(close=y), index=d.index)
    return lambda s: out[s] if s in out else lies(s)


def ein_fall(auftrag) -> dict:
    """Ein erfundener Warner durch den ganzen Ablauf (läuft in einem eigenen Prozess). p_zusatz: runde3.alle_verschoben, besser als A in beiden Zeiträumen."""
    nr, stufe, n = auftrag
    if not _R:
        _R.update(daten.reihen())
    R, f, lies = _R, suche.lade_familie("kreditklima"), quellen.lies_forschung
    quellen.lies_forschung = erfunden(R, nr, stufe, lies)
    try:
        e, korb = suche.durchlauf(f, R, None), f.handel(R)
        liste = [(pruefung.gates(f, t["taktik"], korb, *pruefung.PRUEFEN)["bestanden"], t["glatt_gesamt"], t["taktik"]) for t in e["top"]]
        _, wert, taktik = max([x for x in liste if x[0]] or liste, key=lambda x: x[1])                                   # dieselbe Wahl wie der Befehl `pruefen`
        p = {}
        for art in GRENZE:
            Q = f.quelle(R, art)
            p[art] = zufall.p_wert(wert, [suche.durchlauf(f, Q.mische(np.random.default_rng([5, nr, i])), None)["statistik"] for i in range(n)])
        gegen_a = list(runde3.besser_als_a(f.name, taktik, R).values())
        return dict(nr=nr, stufe=stufe, wert=wert, gates=sum(x[0] for x in liste), p=p, p_zusatz=runde3.alle_verschoben(f, R, n=2 * n)["p"][2],
                    besser=[bool(x[2]) for x in gegen_a], calmar=[x[0] / x[1] for x in gegen_a])
    finally:
        quellen.lies_forschung = lies


def tabelle(liste: list[dict]) -> str:
    """Je Stufe: In wie vielen Fällen ist das bestanden? „Alles“ = Gates, alle drei Proben und besser als A in beiden Zeiträumen, erst dann dürfte das Siegel auf."""
    t = ["| Stufe | Fälle | Gates | 4 Wochen | 12 Wochen | verschoben | alle drei Proben | besser als A in beiden Zeiträumen | alles | Zusatzfrage | Calmar der Regel geteilt durch den von A (Mitte), 2013–2020 / 1987–2020 |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in sorted({x["stufe"] for x in liste}):
        l = [x for x in liste if x["stufe"] == s]
        gut = np.array([[x["p"][a] <= g for a, g in GRENZE.items()] for x in l])
        tor, besser, zusatz = (np.array(y) for y in zip(*((x["gates"] > 0, all(x["besser"]), x["p_zusatz"] <= 0.05) for x in l)))
        z = [tor, *gut.T, gut.all(1), besser, tor & gut.all(1) & besser, zusatz]
        t.append(f"| {s:g} | {len(l)} | " + " | ".join(str(int(y.sum())) for y in z) + " | {:.2f} / {:.2f} |".format(*np.median([x["calmar"] for x in l], axis=0)))
    return "\n".join(t)


def main(argv=None) -> int:
    from concurrent.futures import ProcessPoolExecutor
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="python -m sim.suche.eichung")
    p.add_argument("--prozesse", type=int, default=2)
    a = p.parse_args(argv)
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    da = protokoll.lade("alle", "eichung") or []
    fertig = {(x["nr"], x["stufe"]) for x in da}
    offen = [(nr, s, SUCHEN) for nr in range(max(FAELLE.values())) for s, n in FAELLE.items() if nr < n and (nr, s) not in fertig]
    with ProcessPoolExecutor(a.prozesse) as ex:
        for x in ex.map(ein_fall, offen, chunksize=1):
            da.append(x)
            protokoll.speichere("alle", "eichung", da)
            if len(da) % 10 == 0:
                print(f"  {len(da)}/{sum(FAELLE.values())}", flush=True)
    print("Zahl der erfundenen Warner, die bestehen\n" + tabelle(da))
    return 0


if __name__ == "__main__":
    sys.exit(main())
