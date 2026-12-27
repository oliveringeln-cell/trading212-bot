"""Tests für sim/gegen/h1.py mit synthetischen Kursen. Aufruf: python tests/test_gegen_h1.py"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim.gegen import h1  # noqa: E402

F = h1.KOSTEN_SEITE


def nah(a, b, tol=1e-12):
    assert abs(a - b) <= tol, f"{a} != {b}"


def tage(n, start="2020-01-01"):
    return pd.bdate_range(start, periods=n)


def test_signal_strikt_ueber_sma():
    close = pd.Series([1.0] * 49 + [1.0, 2.0], index=tage(51))
    s = h1.signale(close, laengen=(50,))
    assert pd.isna(s[50].iloc[48])        # weniger als 50 Werte: kein Signal
    assert s[50].iloc[49] == 0.0          # gleich dem SMA: nicht darüber
    assert s[50].iloc[50] == 1.0
    print("OK 1: Signal nur bei Schluss > SMA, ohne Vorlauf kein Signal")


def test_handel_naechste_eroeffnung():
    idx = tage(260)
    close = pd.Series(100.0, index=idx)
    close.iloc[220:] = 110.0                       # Schluss Tag 220 springt über alle SMAs
    opens = close.shift(1).fillna(100.0) + 1.0      # Eröffnung immer anders als Schluss
    ziel = h1.signale(close).shift(1)
    teil = slice(210, 260)
    e = h1.simuliere(opens.iloc[teil], close.iloc[teil], ziel.iloc[teil])
    assert e.kaeufe == 3 and e.verkaeufe == 0
    # Tag 220 (Signal) noch ganz in bar, Tag 221 investiert
    nah(e.kurve.iloc[220 - 210], 1.0)
    o = float(opens.iloc[221])
    einheiten = 3 * (1 / 3) / (1 + F) / o
    nah(e.kurve.iloc[221 - 210], einheiten * 110.0, 1e-9)
    print("OK 2: Signal vom Schluss, Kauf erst zur nächsten Eröffnung zu deren Preis")


def test_kosten_rundreise_und_nur_wechselndes_drittel():
    idx = tage(4)
    p = pd.Series(100.0, index=idx)
    ziel = pd.DataFrame({50: [0, 1, 1, 0], 150: [0, 0, 0, 0], 200: [0, 0, 0, 0]},
                        index=idx, dtype=float)
    e = h1.simuliere(p, p, ziel)
    assert e.kaeufe == 1 and e.verkaeufe == 1
    erwartet = 2 / 3 + (1 / 3) / (1 + F) * (1 - F)
    nah(float(e.kurve.iloc[-1]), erwartet)
    assert 0.00033 < 1 - erwartet < 0.000334      # ≈ 0,1 % von einem Drittel
    print("OK 3: Rundreise kostet 0,1 % des Drittels, andere Drittel unberührt")


def test_kauf_hoechstens_vorhandenes_geld():
    idx = tage(3)
    opens = pd.Series([100.0, 100.0, 400.0], index=idx)
    closes = opens.copy()
    ziel = pd.DataFrame({50: [1, 1, 1], 150: [1, 1, 1], 200: [0, 0, 1]}, index=idx, dtype=float)
    e = h1.simuliere(opens, closes, ziel)
    # Tag 3: Konto = 1/3 bar + 2/3/(1+F)*4 → 1/3 Konto > bar → nur das Bargeld wird investiert
    assert e.kaeufe == 3
    assert e.anteil_investiert > 0
    letzte = float(e.kurve.iloc[-1])
    invest = 2 * (1 / 3) / (1 + F) / 100 * 400 + (1 / 3) / (1 + F)
    nah(letzte, invest, 1e-12)
    print("OK 4: Kaufbetrag höchstens vorhandenes Geld, kein negatives Bargeld")


def test_fremdsignal_kalender():
    us = pd.DataFrame({"Close": [1.0] * 199 + [2.0, 0.5]},
                      index=pd.bdate_range("2020-01-01", periods=201))
    t_an, t_aus = us.index[199], us.index[200]
    handel = pd.DatetimeIndex([t_an, t_an + pd.Timedelta(days=1), t_aus + pd.Timedelta(days=1)])
    z = h1.ziel_aus_fremdsignal(us, handel)
    assert pd.isna(z.iloc[0][200])        # US-Schluss am selben Datum liegt nach Xetra-Eröffnung
    assert z.iloc[1][200] == 1.0 and z.iloc[1][50] == 1.0
    assert z.iloc[2][50] == 0.0
    print("OK 5: Fremdsignal nur aus US-Schlüssen vor dem Xetra-Handelstag")


def test_halten_kosten():
    idx = tage(3)
    p = pd.Series([100.0, 120.0, 150.0], index=idx)
    e = h1.halten(p, p)
    nah(float(e.kurve.iloc[-1]), 1.5 / (1 + F))
    k = h1.kennzahlen(e)
    assert k["dd"] == 0.0 or k["dd"] > -0.001
    print("OK 6: Halten kauft zur ersten Eröffnung mit Kosten")


if __name__ == "__main__":
    test_signal_strikt_ueber_sma()
    test_handel_naechste_eroeffnung()
    test_kosten_rundreise_und_nur_wechselndes_drittel()
    test_kauf_hoechstens_vorhandenes_geld()
    test_fremdsignal_kalender()
    test_halten_kosten()
    print("ALLE GEGEN-H1-TESTS BESTANDEN")
