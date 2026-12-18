"""Zufallsdaten fuer Robustheitstests. Reproduzierbar ueber einen Startwert (seed).

WICHTIG: Zufallsdaten pruefen die ROBUSTHEIT einer Taktik (bricht sie in anderen Marktphasen, bei Kurssprungen,
in anderer Reihenfolge der Tage ein?), NICHT ihren Gewinn. Ein Gewinn auf Zufallsdaten ist kein Beleg.

Tageskerzen (tage_bootstrap):
  1. Block-Bootstrap: Bloecke aufeinanderfolgender echter Handelstage (Standard 10 Tage) werden zufaellig
     gezogen und aneinandergereiht. Gezogen wird fuer ALLE Titel und den Index gemeinsam (gleiches Quelldatum),
     so bleiben Zusammenhaenge zwischen den Titeln erhalten. Jede Kerze wird relativ zum Vortagesschluss
     uebernommen (Eroeffnung, Hoch, Tief, Schluss als Faktor), also mit echten Luecken und Spannen.
  2. Die mittlere Tagesrendite der Quelle wird herausgerechnet, dann bekommt jede Phase ihre eigene Drift:
     steigend (+0,06 %/Tag, rund +16 %/Jahr), fallend (-0,08 %/Tag, rund -18 %/Jahr), seitwaerts (0).
     Phasenlaengen zufaellig 60-250 Handelstage.
  3. Kurssprunge: je Titel und Tag mit Wahrscheinlichkeit 1/250 eine Luecke, Groesse normalverteilt (8 %).
Minutenkerzen (minuten_bootstrap): ganze echte Handelstage werden zufaellig gezogen (fuer alle Titel gleich)
  und an den vorigen Schlusskurs angehaengt; Luecke zur Eroeffnung bleibt echt, dazu dieselben Kurssprunge.
Die Daten bekommen erfundene Daten ab 2040, damit sie nie mit echten verwechselt werden.
"""
from __future__ import annotations

from datetime import time as dtime

import numpy as np
import pandas as pd

from sim.marketdata import ET

DRIFT = {"steigend": 0.0006, "fallend": -0.0008, "seitwaerts": 0.0}
START_DATUM = "2040-01-02"


def phasen_folge(n: int, rng: np.random.Generator, vorgabe: list[tuple[str, int]] | None = None) -> list[tuple[str, int]]:
    """Zufaellige Folge von Marktphasen mit zusammen n Tagen (oder eine feste Vorgabe)."""
    if vorgabe:
        return vorgabe
    out, rest = [], n
    while rest > 0:
        k = int(min(rest, rng.integers(60, 251)))
        out.append((str(rng.choice(list(DRIFT))), k))
        rest -= k
    return out


def _drift_je_tag(phasen: list[tuple[str, int]], n: int) -> np.ndarray:
    d = np.concatenate([np.full(k, DRIFT[name]) for name, k in phasen])
    return d[:n] if len(d) >= n else np.concatenate([d, np.zeros(n - len(d))])


def tage_bootstrap(data: dict[str, pd.DataFrame], idx: pd.DataFrame, tage: int = 756, block: int = 10,
                   seed: int = 1, phasen: list[tuple[str, int]] | None = None, sprung_p: float = 1 / 250,
                   sprung_sigma: float = 0.08) -> tuple[dict[str, pd.DataFrame], pd.DataFrame, dict]:
    rng = np.random.default_rng(seed)
    alle = dict(data)
    alle["__INDEX__"] = idx
    # Quelltage: an denen alle Titel Kurse haben; Titel mit zu kurzer Historie fallen weg
    lang = {s: g for s, g in alle.items() if len(g) >= 750 or s == "__INDEX__"}
    gemeinsam = sorted(set.intersection(*[set(g.index) for g in lang.values()]))
    gemeinsam = pd.DatetimeIndex(gemeinsam)
    if len(gemeinsam) < block * 5:
        raise ValueError("zu wenig gemeinsame Quelltage fuer den Bootstrap")
    fak = {}
    for s, g in lang.items():
        g = g.reindex(gemeinsam)
        pc = g["close"].shift(1)
        f = pd.DataFrame({k: g[k] / pc for k in ("open", "high", "low", "close")}).iloc[1:]
        f["volume"] = g["volume"].iloc[1:]
        lr = np.log(f["close"])
        f_adj = np.exp(-lr.mean())                      # mittlere Rendite der Quelle herausrechnen
        fak[s] = (f[["open", "high", "low", "close"]].to_numpy() * f_adj, f["volume"].to_numpy())
    n_src = len(gemeinsam) - 1
    zieh = []
    while len(zieh) < tage:
        a = int(rng.integers(0, n_src - block))
        zieh.extend(range(a, a + block))
    zieh = np.array(zieh[:tage])
    ph = phasen_folge(tage, rng, phasen)
    drift = np.exp(_drift_je_tag(ph, tage))
    datum = pd.bdate_range(START_DATUM, periods=tage)
    out = {}
    for s, (F, V) in fak.items():
        f = F[zieh] * drift[:, None]
        if s != "__INDEX__" and sprung_p > 0:
            j = rng.random(tage) < sprung_p
            f[j] *= np.exp(rng.normal(0, sprung_sigma, j.sum()))[:, None]
        start = float(lang[s]["close"].iloc[-1])           # Startkurs = letzter echter Schluss
        close = start * np.cumprod(f[:, 3])
        pc = np.concatenate([[start], close[:-1]])
        o, h, l = pc * f[:, 0], pc * f[:, 1], pc * f[:, 2]
        h = np.maximum.reduce([h, o, close]); l = np.minimum.reduce([l, o, close])
        out[s] = pd.DataFrame({"open": o, "high": h, "low": l, "close": close, "volume": V[zieh]}, index=datum)
    idx_new = out.pop("__INDEX__")
    info = dict(seed=seed, tage=tage, block=block, phasen=ph, titel=len(out), sprung_p=sprung_p,
                quelle=f"{gemeinsam[0].date()} bis {gemeinsam[-1].date()}")
    return out, idx_new, info


def minuten_bootstrap(minuten: dict[str, pd.DataFrame], tage: int = 63, seed: int = 1, sprung_p: float = 1 / 250,
                      sprung_sigma: float = 0.08) -> tuple[dict[str, pd.DataFrame], dict]:
    """Ganze Handelstage (Minuten- oder 5-Min.-Kerzen) zufaellig ziehen und aneinanderhaengen."""
    rng = np.random.default_rng(seed)
    tage_je = {s: {d: x for d, x in g.groupby(g.index.date)} for s, g in minuten.items() if not g.empty}
    alle_tage = sorted(set.union(*[set(v) for v in tage_je.values()]))
    # nur Quelltage, an denen fast alle Titel Daten haben
    quell = [d for d in alle_tage if sum(d in v for v in tage_je.values()) >= 0.9 * len(tage_je)]
    if len(quell) < 5:
        raise ValueError("zu wenig Minuten-Tage fuer den Bootstrap")
    zieh = [quell[int(i)] for i in rng.integers(1, len(quell), tage)]   # ab Tag 2 (Vortag fuer die Luecke)
    datum = pd.bdate_range(START_DATUM, periods=tage)
    out = {}
    for s, v in tage_je.items():
        # Vortagesschluss je Quelltag einmal vorrechnen (schneller als bei jedem Zug zu suchen)
        vor_close, last = {}, None
        for d in alle_tage:
            if d in v:
                vor_close[d] = last
                last = float(v[d]["close"].iloc[-1])
        cur = None
        teile = []
        for neu, src in zip(datum, zieh):
            x = v.get(src)
            if x is None:
                continue
            pc = vor_close.get(src)
            src_pc = pc if pc is not None else float(x["open"].iloc[0])
            if cur is None:
                cur = src_pc
            faktor = cur / src_pc
            if sprung_p > 0 and rng.random() < sprung_p:
                faktor *= float(np.exp(rng.normal(0, sprung_sigma)))
            y = x[["open", "high", "low", "close"]] * faktor
            y["volume"] = x["volume"].to_numpy()
            # gleiche Uhrzeit, neues (erfundenes) Datum
            sek = (x.index.hour * 3600 + x.index.minute * 60 + x.index.second).to_numpy()
            y.index = (pd.Timestamp(neu.date()) + pd.to_timedelta(sek, unit="s")).tz_localize(ET)
            teile.append(y)
            cur = float(y["close"].iloc[-1])
        if teile:
            out[s] = pd.concat(teile)
    return out, dict(seed=seed, tage=tage, quelltage=len(quell), titel=len(out))
