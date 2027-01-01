"""Rechenkern: Signale, Monatsrotation, Kennzahlen. Reine Funktionen auf numpy-Matrizen (Tage x Titel).

Ablauf je Monat: Signal am letzten Handelstag zum Schluss (Index s), Handel am naechsten Handelstag zur
Eroeffnung (s+1). Gleich gewichtet, Kosten je Seite auf den umgeschichteten Betrag.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SKIP = 21          # Momentum: letzter Monat bleibt draussen
MIN_ANTEIL = 0.9   # so viel echte Kurse muss das Fenster haben


def signaltage(tage: pd.DatetimeIndex) -> np.ndarray:
    """Indizes der letzten Handelstage je Monat (ohne den allerletzten Tag, dort fehlt der Folgetag)."""
    m = tage.year * 12 + tage.month
    letzte = np.nonzero(m[:-1] != m[1:])[0]
    return letzte


def _rolling(x: np.ndarray, w: int, fn: str) -> np.ndarray:
    df = pd.DataFrame(x)
    r = df.rolling(w, min_periods=int(MIN_ANTEIL * w))
    return getattr(r, fn)().to_numpy()


def merkmale(close_roh: np.ndarray, art: str, w: int) -> tuple[np.ndarray, np.ndarray]:
    """Taegliche Rohwerte (hoeher = besser) und Gueltigkeit fuer ein Signal.
    close_roh: Schlusskurse mit NaN, wo es keinen Kurs gibt (nicht vorgetragen)."""
    gueltig = ~np.isnan(close_roh)
    cf = pd.DataFrame(close_roh).ffill().to_numpy()
    if art == "momentum":
        n = _rolling(gueltig.astype(float), w + SKIP + 1, "sum")
        alt = np.roll(cf, w + SKIP, axis=0); alt[: w + SKIP] = np.nan
        jung = np.roll(cf, SKIP, axis=0); jung[:SKIP] = np.nan
        wert = jung / alt - 1.0
        ok = gueltig & (n >= MIN_ANTEIL * (w + SKIP + 1)) & ~np.isnan(wert)
        return wert, ok
    if art in ("schwankung", "hoch", "kombi"):
        ret = np.full_like(close_roh, np.nan)
        ret[1:] = close_roh[1:] / close_roh[:-1] - 1.0     # nur echte aufeinanderfolgende Kurse
        vol = _rolling(ret, w, "std")
        hoch = _rolling(close_roh, w, "max")
        nah = np.divide(close_roh, hoch)                    # statt /: siehe fallen.md, numpy 1.26 auf Python 3.14
        if art == "schwankung":
            return -vol, gueltig & ~np.isnan(vol)
        if art == "hoch":
            return nah, gueltig & ~np.isnan(nah)
        return np.stack([-vol, nah]), gueltig & ~np.isnan(vol) & ~np.isnan(nah)
    raise ValueError(art)


def rang(x: np.ndarray, ok: np.ndarray) -> np.ndarray:
    """Rang je Zeile (0 = schlechtester gueltiger), ungueltig = NaN."""
    y = np.where(ok, x, np.inf)
    r = np.argsort(np.argsort(y, axis=1, kind="stable"), axis=1).astype(float)
    r[~ok] = np.nan
    return r


def punkte(wert: np.ndarray, ok: np.ndarray) -> np.ndarray:
    """Punkte an den Signaltagen; bei 'kombi' Summe der Raenge."""
    if wert.ndim == 3:
        return rang(wert[0], ok) + rang(wert[1], ok)
    return np.where(ok, wert, np.nan)


def trend(index: np.ndarray, f: int) -> np.ndarray:
    if f == 0:
        return np.ones(len(index), bool)
    sma = pd.Series(index).rolling(f, min_periods=f).mean().to_numpy()
    return index > sma


def auswahl(p: np.ndarray, n: int | None) -> list[np.ndarray]:
    """Je Zeile die Spalten der n hoechsten Punkte (NaN = nicht waehlbar). n=None: alle gueltigen."""
    out = []
    for row in p:
        ok = np.nonzero(~np.isnan(row))[0]
        if n is None or len(ok) <= n:
            out.append(ok)
        else:
            top = ok[np.argpartition(-row[ok], n - 1)[:n]]
            out.append(np.sort(top))
    return out


def simulieren(O: np.ndarray, C: np.ndarray, ausf: np.ndarray, wahl: list, kosten_seite: float, ende: int):
    """Konto startet mit 1 in Geld zur Eroeffnung von ausf[0]. wahl[j]: Spalten fuer den Handel an ausf[j]
    (leer = alles in Geld). O, C vorgetragen (keine NaN bei gehaltenen Titeln).
    Gibt Tageswerte (Schluss, ab ausf[0] bis ende) und die Zahl abgeschlossener Trades zurueck."""
    a0 = ausf[0]
    werte = np.empty(ende - a0 + 1)
    cash, h_idx, h = 1.0, np.zeros(0, int), np.zeros(0)
    trades = 0
    for j, e in enumerate(ausf):
        po = O[e, h_idx]
        V = cash + float(h @ po)
        neu = np.asarray(wahl[j], int)
        cur = dict(zip(h_idx.tolist(), (h * po / V).tolist())) if V > 0 else {}
        ziel = 1.0 / len(neu) if len(neu) else 0.0
        umsatz = sum(abs(ziel - cur.get(k, 0.0)) for k in neu.tolist())
        umsatz += sum(w for k, w in cur.items() if k not in set(neu.tolist()))
        trades += sum(1 for k in h_idx.tolist() if k not in set(neu.tolist()))
        V -= kosten_seite * umsatz * V
        if len(neu):
            h_idx, h, cash = neu, (V * ziel) / O[e, neu], 0.0
        else:
            h_idx, h, cash = np.zeros(0, int), np.zeros(0), V
        b = ausf[j + 1] if j + 1 < len(ausf) else ende + 1
        werte[e - a0: b - a0] = cash + (C[e:b][:, h_idx] @ h if len(h_idx) else 0.0)
    return werte, trades


def kennzahlen(werte: np.ndarray, tage: pd.DatetimeIndex, trades: int) -> dict:
    """werte: Schlusswerte ab dem ersten Handelstag (Start 1 zur Eroeffnung)."""
    w = np.concatenate([[1.0], werte])
    jahre = (tage[-1] - tage[0]).days / 365.25
    cagr = w[-1] ** (1 / jahre) - 1 if jahre > 0 and w[-1] > 0 else -1.0
    dd = float(np.max(1 - w / np.maximum.accumulate(w)))
    s = pd.Series(werte, index=tage)
    je = s.groupby(s.index.year).last()
    vorher = np.concatenate([[1.0], je.to_numpy()[:-1]])
    jr = je.to_numpy() / vorher - 1
    monate = max(1.0, jahre * 12)
    return dict(cagr=cagr, monat=(w[-1] ** (1 / monate) - 1), dd=dd, calmar=(cagr / dd if dd > 0 else np.nan),
                jahre_plus=float(np.mean(jr > 0)), jahre=dict(zip(je.index.tolist(), jr.round(4).tolist())),
                trades=trades, ende=float(w[-1]))
