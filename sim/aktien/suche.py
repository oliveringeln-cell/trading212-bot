"""Suche nach gemeinsam/wissen/suchregeln.md: Lernen -> Pruefen -> Zufallsvergleich -> (Siegel).
Plan vorab: gemeinsam/wissen/backtest-aktien-2026-12-27.md."""
from __future__ import annotations

import csv
import itertools
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

from . import rechnen as r
from .daten import CACHE, ROOT, Markt

FAMILIEN = {
    "c5": ("momentum", "Momentum Aktien 12-1"),
    "c6a": ("schwankung", "Geringe Schwankung Aktien"),
    "c6b": ("hoch", "Nähe 52-Wochen-Hoch Aktien"),
    "c6c": ("kombi", "Schwankung + 52-Wochen-Hoch Aktien"),
}
GITTER = {"N": [5, 10, 15, 20], "W": [189, 252, 315], "F": [0, 100, 150, 200, 250]}
ZEITEN = {"lernen": ("1998-01-01", "2012-12-31"), "pruefen": ("2013-01-01", "2020-12-31"),
          "siegel": ("2021-01-01", "2100-01-01")}
KOSTEN_SEITE = 0.0025          # 0,5 % je Rundreise
KANDIDATEN = 15                # oberstes Viertel von 60
PROTOKOLL = ROOT / "gemeinsam" / "wissen" / "suchprotokoll.csv"


def varianten():
    return [dict(N=n, W=w, F=f) for n, w, f in itertools.product(GITTER["N"], GITTER["W"], GITTER["F"])]


def key(v):
    return (v["N"], v["W"], v["F"])


def nachbarn(v):
    out = []
    for p, werte in GITTER.items():
        i = werte.index(v[p])
        for j in (i - 1, i + 1):
            if 0 <= j < len(werte):
                out.append({**v, p: werte[j]})
    return out


class Rahmen:
    """Vorberechnete Punkte und Trendfilter an den Signaltagen fuer eine Familie."""

    def __init__(self, m: Markt, art: str):
        self.m, self.art = m, art
        self.s = r.signaltage(m.tage)
        roh = np.where(m.gueltig, m.close, np.nan)
        self.punkte, self.ok, self.werte, self.ok_merkmal = {}, {}, {}, {}
        for w in GITTER["W"]:
            wert, ok_m = r.merkmale(roh, art, w)
            ok = ok_m & m.mitglied
            ws = wert[:, self.s] if wert.ndim == 3 else wert[self.s]
            self.ok[w] = ok[self.s]
            self.werte[w], self.ok_merkmal[w] = ws, ok_m[self.s]
            self.punkte[w] = r.punkte(ws, self.ok[w])
        self.trend = {f: r.trend(m.index, f)[self.s] for f in GITTER["F"]}
        # Vergleich: alle Stichtag-Mitglieder mit einem Jahr Verlauf
        _, okv = r.merkmale(roh, "schwankung", 252)
        self.ok_vergleich = (okv & m.mitglied)[self.s]
        fx = m.eurusd[:, None]
        self.preise = {"usd": (m.open, m.close), "eur": (m.open / fx, m.close / fx)}

    def fenster(self, zeit: str):
        a, b = (pd.Timestamp(x) for x in ZEITEN[zeit])
        t = self.m.tage
        ausf = self.s + 1
        js = np.nonzero((t[ausf] >= a) & (t[ausf] <= b))[0]
        ende = int(np.searchsorted(t, b, side="right") - 1)
        return js, ende

    def wahl(self, v: dict, zeit: str, punkte=None) -> list:
        js, _ = self.fenster(zeit)
        p = self.punkte[v["W"]] if punkte is None else punkte
        tr = self.trend[v["F"]]
        wahl = r.auswahl(p[js], v["N"])
        return [w if tr[j] else np.zeros(0, int) for w, j in zip(wahl, js)]

    def lauf(self, v: dict, zeit: str, waehrung: str, kosten=KOSTEN_SEITE, punkte=None) -> dict:
        js, ende = self.fenster(zeit)
        return self._sim(js, ende, self.wahl(v, zeit, punkte), waehrung, kosten)

    def vergleich(self, zeit: str, waehrung: str, kosten=KOSTEN_SEITE) -> dict:
        js, ende = self.fenster(zeit)
        p = np.where(self.ok_vergleich[js], 0.0, np.nan)
        return self._sim(js, ende, r.auswahl(p, None), waehrung, kosten)

    def _sim(self, js, ende, wahl, waehrung, kosten):
        O, C = self.preise[waehrung]
        ausf = self.s[js] + 1
        werte, trades = r.simulieren(O, C, ausf, wahl, kosten, ende)
        k = r.kennzahlen(werte, self.m.tage[ausf[0]: ende + 1], trades)
        k["titel_je_monat"] = float(np.mean([len(w) for w in wahl]))
        k["investiert"] = float(np.mean([len(w) > 0 for w in wahl]))
        return k


def _calmar(k):
    c = k["calmar"]
    return -np.inf if c is None or np.isnan(c) else c


def waehlen(lern: dict, pruef: dict):
    """Schritt 1+2 des Plans. lern/pruef: key -> Calmar. Gibt (key, Median der Region) zurueck."""
    kand = sorted(lern, key=lambda k: lern[k], reverse=True)[:KANDIDATEN]
    best, bestmed = None, -np.inf
    for k in kand:
        v = dict(N=k[0], W=k[1], F=k[2])
        reg = [pruef[k]] + [pruef[key(n)] for n in nachbarn(v)]
        med = float(np.median(reg))
        if med > bestmed:
            best, bestmed = k, med
    return best, bestmed


def umschlag(wahl: list) -> float:
    """Mittlerer Anteil neuer Titel je Monat, nur zwischen zwei investierten Monaten."""
    teile = [len(set(b) - set(a)) / len(b) for a, b in zip(wahl, wahl[1:]) if len(a) and len(b)]
    return float(np.mean(teile)) if teile else 0.0


def tausch_punkte(rahmen, w: int, perm: np.ndarray) -> np.ndarray:
    """Zufallsvergleich (Nachpruefung PR #31, 2026-12-29): Titel j bekommt den ganzen Signalverlauf von Titel
    perm[j]. Waehlbar bleibt j nur, wenn j Mitglied ist und der fremde Verlauf an dem Tag einen Wert hat.
    So hat der Zufall denselben Umschlag und dieselbe Abhaengigkeit zwischen den Fenstern W wie die Taktik,
    nur ohne Bezug zu den Kursen von j. Vorher (bis 2026-12-29) nutzten alle W dieselben Zufallszahlen,
    das waren real rund 20 statt 60 Varianten und zu leicht."""
    ws = rahmen.werte[w]
    ok = rahmen.ok[w] & rahmen.ok_merkmal[w][:, perm]
    return r.punkte(ws[..., perm], ok)


def _zufall_lauf(args):
    rahmen, run, seed = args
    rng = np.random.default_rng([seed, run])
    perm = rng.permutation(len(rahmen.m.titel))
    pkt = {w: tausch_punkte(rahmen, w, perm) for w in GITTER["W"]}
    lern, pruef = {}, {}
    for v in varianten():
        p = pkt[v["W"]]
        lern[key(v)] = _calmar(rahmen.lauf(v, "lernen", "usd", punkte=p))
        pruef[key(v)] = _calmar(rahmen.lauf(v, "pruefen", "eur", punkte=p))
    k, _ = waehlen(lern, pruef)
    return pruef[k]


_RAHMEN = None


def _init(rahmen):
    global _RAHMEN
    _RAHMEN = rahmen


def _zufall_worker(args):
    run, seed = args
    return _zufall_lauf((_RAHMEN, run, seed))


def suchen(m: Markt, fam: str, laeufe: int = 200, kerne: int = 1, seed: int = 20261227) -> dict:
    art, name = FAMILIEN[fam]
    R = Rahmen(m, art)
    lern, pruef, alle = {}, {}, []
    for v in varianten():
        kl = R.lauf(v, "lernen", "usd")
        kp = R.lauf(v, "pruefen", "eur")
        lern[key(v)], pruef[key(v)] = _calmar(kl), _calmar(kp)
        alle.append(dict(**v, lernen=kl, pruefen=kp))
    k, med = waehlen(lern, pruef)
    v = dict(N=k[0], W=k[1], F=k[2])
    kp = R.lauf(v, "pruefen", "eur")
    k2 = R.lauf(v, "pruefen", "eur", kosten=2 * KOSTEN_SEITE)
    ver = R.vergleich("pruefen", "eur")
    ver_l = R.vergleich("lernen", "usd")
    nb = {str(key(n)): pruef[key(n)] for n in nachbarn(v)}
    gates = {
        "calmar_ueber_vergleich": kp["calmar"] > ver["calmar"],
        "dd_hoechstens_20": kp["dd"] <= 0.20,
        "jahre_plus_60": kp["jahre_plus"] >= 0.60,
        "nachbarn_70": all(c >= 0.7 * kp["calmar"] for c in nb.values()),
        "doppelte_kosten": k2["calmar"] > ver["calmar"],
        "trades_100": kp["trades"] >= 100,
    }
    # Zufallsvergleich: Signalverlauf eines anderen Titels (tausch_punkte), Umschlag zur Kontrolle
    ziel = umschlag(R.wahl(v, "pruefen"))
    g0 = np.random.default_rng([seed, 0])
    umschlag_zufall = umschlag(R.wahl(v, "pruefen", punkte=tausch_punkte(R, v["W"], g0.permutation(len(m.titel)))))
    if kerne > 1:
        import multiprocessing as mp
        with mp.get_context("fork").Pool(kerne, initializer=_init, initargs=(R,)) as pool:
            null = pool.map(_zufall_worker, [(i, seed) for i in range(laeufe)])
    else:
        null = [_zufall_lauf((R, i, seed)) for i in range(laeufe)]
    null = np.array(null)
    p = float((1 + np.sum(null >= kp["calmar"])) / (1 + len(null)))
    out = dict(familie=fam, name=name, gewaehlt=v, region_median=med, pruefen=kp, doppelte_kosten=k2,
               vergleich_pruefen=ver, vergleich_lernen=ver_l, nachbarn=nb, gates=gates,
               gates_bestanden=all(gates.values()), zufall=dict(laeufe=laeufe, p=p, art="tausch", umschlag_strategie=ziel,
                                                                umschlag_zufall=umschlag_zufall,
                                                                q95=float(np.quantile(null, 0.95)),
                                                                median=float(np.median(null))),
               zufall_bestanden=p < 0.05,
               varianten=[dict(N=a["N"], W=a["W"], F=a["F"],
                               lernen={x: a["lernen"][x] for x in ("cagr", "dd", "calmar", "trades")},
                               pruefen={x: a["pruefen"][x] for x in ("cagr", "dd", "calmar", "trades")})
                          for a in alle])
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / f"ergebnis-{fam}.json").write_text(json.dumps(out, indent=1, default=float))
    return out


def kandidat_im_protokoll(fam: str) -> str | None:
    name = FAMILIEN[fam][1]
    with open(PROTOKOLL, encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter=";"):
            if row["familie"] == name and row["wer"] == "Dilara" and row["kandidat"]:
                return row["kandidat"]
    return None


def siegel(m: Markt, fam: str, v: dict) -> dict:
    """Ein Lauf ab 2021. Nur mit vorher im Protokoll eingetragenem Kandidaten, nur einmal."""
    erl = CACHE / f"siegel-{fam}.json"
    if erl.exists():
        raise SystemExit(f"Siegel fuer {fam} ist schon geoeffnet: {erl}")
    k = kandidat_im_protokoll(fam)
    soll = f"N={v['N']} W={v['W']} F={v['F']}"
    if k is None or soll not in k:
        raise SystemExit(f"Kandidat '{soll}' steht nicht im Protokoll (dort: {k!r}). Erst eintragen und committen.")
    R = Rahmen(m, FAMILIEN[fam][0])
    out = dict(familie=fam, kandidat=v, siegel=R.lauf(v, "siegel", "eur"),
               doppelte_kosten=R.lauf(v, "siegel", "eur", kosten=2 * KOSTEN_SEITE),
               vergleich=R.vergleich("siegel", "eur"))
    erl.write_text(json.dumps(out, indent=1, default=float))
    return out
