"""Eichung zu Suche 4: Könnte eine gute Branchen-Rotation diesen Ablauf überhaupt bestehen? (Lehre aus der Prüfung von Suche 3)

  python -m sim.suche.eichung4 [--prozesse 4]        erfundene Rotationen durchrechnen, Tabelle zeigen (rund 10 Minuten, macht nach einem Abbruch weiter)

Die erfundene Rotation ordnet die Branchen nicht nach der Stärke der letzten Monate, sondern nach der Rendite des NÄCHSTEN Monats, gemischt mit Zufall:
  Rangfolge = Stufe x Rang im nächsten Monat + Wurzel(1 - Stufe²) x Zufall          Stufe 0 weiß nichts, Stufe 1 alles
Danach läuft alles wie in echt: 90 Varianten, Gates mit den ETFs, Wahl des Kandidaten, alle drei Proben. Der Zufall ist je Monat und Branche derselbe
auf den French-Daten und bei den ETFs. In einem Zufallsmarkt ist der nächste Monat ein anderer, dort weiß sie also nichts. Deshalb sind die
Zufalls-Suchen für alle Stufen dieselben: Rangfolge ausgelost, Kurse aus den Zufallsmärkten von Familie J. Dazu die Los-Suche (`lossuche`): Rangfolge
ausgelost, Kurse echt. Sie rechnet ein, dass aus 90 Varianten die beste genommen wird. Die dritte Probe tut das nicht, sie prüft nur die eine Regel.

Wie viel sie wirklich weiß, sagt `wissen`: der Rang-Zusammenhang zwischen Rangfolge und Rendite bis zur nächsten Entscheidung, im Mittel über alle Monate
(0 = nichts, 1 = alles). Dieselbe Zahl gibt es für die echte Stärke. So sieht man, wie gut die echte Rotation sein müsste, um zu bestehen.

Das ist keine Taktik und keine Variante der Suche: Die erfundene Rotation schaut mit Absicht in die Zukunft. Sie entscheidet nichts. Kurse bis 2020.
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np

from sim.suche import branchen, daten, protokoll, pruefung, runde4, suche, zufall
from sim.suche.daten import kalender

STUFEN, FAELLE, SUCHEN = (0.0, 0.05, 0.1, 0.2, 0.4), 10, 1000
ARTEN = ("zufall", "zusatzprobe", "lossuche")
FAMILIE = "branchen_rotation"
_M: dict = {}


def kommender_monat(w) -> tuple[np.ndarray, np.ndarray]:
    """(Entscheidungstage, Rendite jeder Branche vom Handelskurs dieses Tages bis zum Handelskurs der nächsten Entscheidung). Kennt die Zukunft."""
    i = branchen.monatstage(w)
    handel = np.where([c == "branche" for c in w.klassen], w.wert / w.idt, np.nan)[i]
    return i, np.concatenate([handel[1:] / handel[:-1] - 1, np.full((1, w.K), np.nan)])


def raenge(X: np.ndarray) -> np.ndarray:
    """Rang je Zeile, auf Mittel 0 und Streuung 1 gebracht. Leere Felder bleiben leer."""
    da = np.isfinite(X)
    r = np.where(da, np.argsort(np.argsort(np.where(da, X, np.inf), axis=1, kind="stable"), axis=1, kind="stable"), np.nan)
    n = da.sum(1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        return (r - (n - 1) / 2) / np.sqrt((n ** 2 - 1) / 12)


def erfunden(saat: int, stufe: float):
    """Ersatz für branchen.staerke. Jeder Rückblick bekommt eigenen Zufall, das Wissen ist überall dasselbe."""
    def f(w, monate):
        i, kommt = kommender_monat(w)
        k = kalender(w.tage[i])
        zufall_ = np.random.default_rng([saat, *monate]).normal(size=(12 * 200, w.K))[(k.year - 1900) * 12 + k.month]
        out = np.full((w.T, w.K), np.nan)
        out[i] = stufe * np.nan_to_num(raenge(kommt)) + np.sqrt(1 - stufe ** 2) * zufall_
        return out
    return f


def wissen(w, monate) -> dict:
    """Rang-Zusammenhang zwischen Rangfolge und Rendite des nächsten Monats: Mittel über alle Monate und wie viele Standardfehler es über 0 liegt."""
    i, kommt = kommender_monat(w)
    ab = i >= w.start
    a, b = raenge(np.where(np.isfinite(kommt), branchen.staerke(w, monate)[i], np.nan))[ab], raenge(kommt)[ab]
    x = np.nanmean(np.where(np.isfinite(a) & np.isfinite(b), a * b, np.nan)[np.isfinite(a).sum(1) >= 5], axis=1)
    return dict(mittel=float(x.mean()), fehler=float(x.std(ddof=1) / np.sqrt(len(x))), monate=len(x))


# ---------------------------------------------------------------------------
def _lade() -> tuple:
    if not _M:
        _M["f"], _M["R"] = suche.lade_familie(FAMILIE), branchen.dazu(daten.reihen())
    return _M["f"], _M["R"]


def leere_suche(auftrag) -> float:
    """Dieselbe Suche mit ausgeloster Rangfolge, auf einem Zufallsmarkt oder (lossuche) auf den echten Kursen."""
    nr, art = auftrag
    f, R = _lade()
    if art not in _M:
        _M[art] = f.quelle(R, art)
    rng = np.random.default_rng([78, nr, zufall.NUMMER[art]])
    Z = _M[art].mische(rng)                                                    # bei der Los-Suche bleiben die Kurse echt
    return suche.durchlauf(f, {**Z, branchen.ERSATZ: erfunden(int(rng.integers(2 ** 62)), 0.0)}, None)["statistik"]


def ein_fall(auftrag) -> dict:
    """Eine erfundene Rotation durch den ganzen Ablauf. leer: Art -> Ergebnisse der leeren Suchen."""
    nr, stufe, leer, n = auftrag
    f, R = _lade()
    R = {**R, branchen.ERSATZ: erfunden(1000 * nr + 77, stufe)}
    e, korb = suche.durchlauf(f, R, None), f.handel(R)
    liste = [(pruefung.gates(f, t["taktik"], korb, *pruefung.PRUEFEN)["bestanden"], t["glatt_gesamt"], t["taktik"]) for t in e["top"]]
    _, wert, taktik = max([x for x in liste if x[0]] or liste, key=lambda x: x[1])                    # dieselbe Wahl wie der Befehl `pruefen`
    p = {a: zufall.p_wert(wert, leer[a]) for a in ARTEN}
    p["zufallswahl"] = f.wahl(taktik, R, n)["p"]
    a = runde4.besser_als_a(taktik, runde4.zeiten(f, R)).values()
    return dict(nr=nr, stufe=stufe, wissen=wissen(f.welten(R)[0].welt, taktik["branchen"]["monate"])["mittel"], wert=wert, gates=sum(x[0] for x in liste), p=p,
                besser=[bool(x[2]) for x in a], calmar=[x[0] / x[1] for x in a])


def tabelle(liste: list[dict]) -> str:
    """Je Stufe: Bei wie vielen erfundenen Rotationen ist das bestanden? Grenzen wie in echt."""
    grenze = {a: g["p"] for a, g in zufall.regel(FAMILIE).items()}
    t = ["| Stufe | Vorwissen | Fälle | Gates | 4 Wochen | 12 Wochen | zufällige Branchen | alle drei Proben | Gates und Proben | Los-Suche unter 5 % (nur Info) | besser als A in beiden Zeiträumen | Wert (Mitte) |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in sorted({x["stufe"] for x in liste}):
        l = [x for x in liste if x["stufe"] == s]
        gut, tor = np.array([[x["p"][a] <= g for a, g in grenze.items()] for x in l]), np.array([x["gates"] > 0 for x in l])
        z = [tor, *gut.T, gut.all(1), tor & gut.all(1), np.array([x["p"]["lossuche"] <= zufall.P_GRENZE for x in l]), np.array([all(x["besser"]) for x in l])]
        t.append(f"| {s:g} | {np.mean([x['wissen'] for x in l]):.3f} | {len(l)} | " + " | ".join(str(int(y.sum())) for y in z) + f" | {np.median([x['wert'] for x in l]):.2f} |")
    return "\n".join(t).replace(".", ",")


def main(argv=None) -> int:
    from concurrent.futures import ProcessPoolExecutor
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="python -m sim.suche.eichung4")
    p.add_argument("--prozesse", type=int, default=4)
    a = p.parse_args(argv)
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    d = protokoll.lade("alle", "eichung4") or dict(leer={}, faelle=[])
    with ProcessPoolExecutor(a.prozesse) as ex:
        for art in ARTEN:
            if len(d["leer"].get(art, [])) < SUCHEN:
                d["leer"][art] = list(ex.map(leere_suche, [(i, art) for i in range(SUCHEN)], chunksize=10))
                protokoll.speichere("alle", "eichung4", d)
        fertig = {(x["nr"], x["stufe"]) for x in d["faelle"]}
        offen = [(nr, s, d["leer"], SUCHEN) for nr in range(FAELLE) for s in STUFEN if (nr, s) not in fertig]
        for x in ex.map(ein_fall, offen, chunksize=1):
            d["faelle"].append(x)
            protokoll.speichere("alle", "eichung4", d)
    print("Zahl der erfundenen Rotationen, die bestehen\n" + tabelle(d["faelle"]))
    w = suche.lade_familie(FAMILIE).welten(branchen.dazu(daten.reihen()))[0].welt
    for monate in ((6,), (3, 6, 12), (12,)):
        x = wissen(w, monate)
        print(f"Echte Stärke, Rückblick {'/'.join(map(str, monate))}: Vorwissen {x['mittel']:.3f}, das sind {x['mittel'] / x['fehler']:.1f} Standardfehler über 0 ({x['monate']} Monate)".replace(".", ","))
    return 0


if __name__ == "__main__":
    sys.exit(main())
