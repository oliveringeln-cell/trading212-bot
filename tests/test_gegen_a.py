"""Tests für sim/gegen/kandidat_a.py mit synthetischen Kursen, ohne Netz.
Aufruf: python tests/test_gegen_a.py"""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim.gegen import kandidat_a as ka  # noqa: E402

K = ka.KOSTEN


def nah(a, b, tol=1e-9):
    assert abs(a - b) <= tol, f"{a} != {b}"


def kerzen(opens, closes, start="2020-01-06", volumen=100):
    idx = pd.bdate_range(start, periods=len(closes))
    df = pd.DataFrame({"Open": opens, "Close": closes, "Volume": volumen}, index=idx, dtype=float)
    return df.assign(frisch=ka.frisch(df))


def test_trend_strikt_und_heute_zaehlt_mit():
    close = pd.Series([100.0] * 220, index=pd.bdate_range("2019-01-01", periods=220))
    sig = ka.signal(close)
    assert sig["a"].iloc[198] != sig["a"].iloc[198]          # NaN: SMA200 noch nicht voll
    nah(sig["a"].iloc[-1], 0.0)                               # gleich dem Durchschnitt: nicht darunter
    close.iloc[-1] = 101.0
    sig = ka.signal(close)
    nah(sig["sma50"].iloc[-1], (49 * 100 + 101) / 50)         # heutiger Schluss zählt mit
    nah(sig["a"].iloc[-1], 1.0)
    print("OK 1: a zählt nur Durchschnitte strikt unter dem Schluss, heute zählt mit")


def test_schwankung_und_soll():
    rng = np.random.default_rng(1)
    r = rng.normal(0, 0.02, 230)
    close = pd.Series(100 * np.exp(np.cumsum(r)), index=pd.bdate_range("2019-01-01", periods=230))
    sig = ka.signal(close)
    lr = np.log(close.values[-20:] / close.values[-21:-1])
    s = math.sqrt(((lr - lr.mean()) ** 2).sum() / 19) * math.sqrt(252) * 100
    nah(sig["s"].iloc[-1], s)
    nah(sig["soll"].iloc[-1], sig["a"].iloc[-1] * min(1.0, 20 / s))
    print("OK 2: s = Std(20 Log-Renditen, n-1) x sqrt(252) x 100, Soll = a x min(1, 20/s)")


def test_kalender_strikt_vorher():
    us = pd.DataFrame({"soll": [0.1, 0.2, 0.3], "a": 1.0, "s": 10.0},
                      index=pd.to_datetime(["2020-01-02", "2020-01-03", "2020-01-07"]))
    xetra = pd.to_datetime(["2020-01-03", "2020-01-06", "2020-01-07", "2020-01-08"])
    z = ka.soll_fuer_handelstage(us, xetra)
    assert list(z["soll"]) == [0.1, 0.2, 0.2, 0.3]   # 01-06 kein US-Tag dazwischen, 01-07 US-Schluss erst abends
    print("OK 3: Xetra-Tag nimmt den letzten US-Schluss strikt davor")


def test_schwelle_und_genau_auf_soll():
    df = kerzen([100, 100, 100, 100], [100, 100, 100, 100])
    df = df.assign(frisch=True)
    soll = pd.Series([0.5, 0.59, 0.61, 0.52], index=df.index)
    e = ka.simuliere(df, soll)
    assert e.kaeufe == 2 and e.verkaeufe == 0, e.auftraege   # 0,59 und 0,52: < 10 Punkte, nichts
    kv = 1 - 0.5 * K                                           # Konto nach dem ersten Kauf
    kauf = 0.61 * kv - 0.5                                     # Kurswert des Nachkaufs
    nah(e.anteil.iloc[2], 0.61 * kv / (kv - kauf * K), 1e-12)
    nah(float(e.kurve.iloc[-1]), kv - kauf * K)
    print("OK 4: nur bei > 10 Punkten Abweichung, dann genau auf Soll; Kosten 0,05 % je Kauf")


def test_soll_null_verkauft_alles():
    df = kerzen([100, 100, 100], [100, 100, 100])
    df = df.assign(frisch=True)
    e = ka.simuliere(df, pd.Series([0.05, 0.05, 0.0], index=df.index))
    # 0,05 vom leeren Konto: 5 Punkte, kein Kauf. Dann 0: nichts zu verkaufen
    assert e.kaeufe == 0 and e.verkaeufe == 0
    e = ka.simuliere(df, pd.Series([0.5, 0.45, 0.0], index=df.index))
    assert e.kaeufe == 1 and e.verkaeufe == 1
    nah(e.anteil.iloc[-1], 0.0)
    nah(float(e.kurve.iloc[-1]), 1 - 0.5 * K - 0.5 * K)
    print("OK 5: Soll 0 verkauft alles, auch unter der Schwelle")


def test_kein_frischer_eroeffnungskurs_handelt_zum_schluss():
    df = kerzen([100, 100, 120], [100, 110, 130])    # Tag 2: Open == Vortagesschluss
    assert list(df["frisch"]) == [True, False, True]
    df.loc[df.index[2], "Volume"] = 0
    fr = ka.frisch(df)
    fr.iloc[0] = True
    df = df.assign(frisch=fr)
    assert list(df["frisch"]) == [True, False, False]
    soll = pd.Series([0.0, 1.0, 1.0], index=df.index)
    e = ka.simuliere(df, soll)
    assert e.auftraege[0][4] == "Schluss"
    nah(float(e.kurve.iloc[1]), 1 / (1 + K))          # zum Schluss 110 gekauft, bewertet zu 110
    print("OK 6: ohne frischen Eröffnungskurs (Open = Vortag oder Volumen 0) zum Schluss handeln")


def test_kennzahlen():
    idx = pd.to_datetime(["2020-01-01", "2020-06-01", "2021-01-01"])
    k = ka.kennzahlen(pd.Series([1.0, 0.8, 1.21], index=idx))
    jahre = 366 / 365.25
    nah(k["monat_tage"], 1.21 ** (1 / (12 * jahre)) - 1)
    nah(k["dd"], -0.2)
    nah(k["calmar"], (1.21 ** (1 / jahre) - 1) / 0.2)
    print("OK 7: Ø Monat, größter Rücksetzer, Calmar")


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("alle Tests grün")
