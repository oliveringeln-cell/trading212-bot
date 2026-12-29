"""Tests für sim/gegen/kandidat_d.py mit synthetischen Kursen, ohne Netz.
Aufruf: python tests/test_gegen_d.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim.gegen import kandidat_d as kd  # noqa: E402

K = kd.KOSTEN


def nah(a, b, tol=1e-9):
    assert abs(a - b) <= tol, f"{a} != {b}"


def markt(werte: dict, opens: dict | None = None, start="2019-01-01") -> kd.Markt:
    """werte: je ETF eine Liste Schlusswerte (gleich lang). Fehlende ETFs: konstant 100."""
    n = len(next(iter(werte.values())))
    idx = pd.bdate_range(start, periods=n)
    w = pd.DataFrame({s: werte.get(s, [100.0] * n) for s in kd.ALLE}, index=idx, dtype=float)
    o = pd.DataFrame({s: (opens or {}).get(s, w[s].values) for s in kd.ALLE}, index=idx,
                     dtype=float)
    fr = pd.DataFrame(True, index=idx, columns=list(kd.ALLE))
    return kd.Markt(idx, w, o, fr)


def test_rotation_staerke_filter_und_geld():
    n = 260
    steigt = list(np.linspace(100, 150, n))
    stark = list(np.linspace(100, 200, n))
    faellt = list(np.linspace(150, 100, n))
    m = markt({"SXR8.DE": steigt, "4GLD.DE": stark, "EXS1.DE": faellt, "IUSM.DE": steigt[:]})
    m.wert.loc[:, "IUSM.DE"] = np.linspace(100, 140, n)     # schwächer als SXR8
    rot = kd.rotation(m)
    d = [t for t in rot.attrs["info"]][-1]
    z = rot.loc[d]
    nah(z["4GLD.DE"], 0.15)
    nah(z["SXR8.DE"], 0.15)
    nah(z["IUSM.DE"], 0.0)
    nah(z["EXS1.DE"], 0.0)          # fällt: nicht zugelassen
    nah(z["XEON.DE"], 0.0)          # kein Platz frei
    # SXRV konstant = gleich dem Durchschnitt: nicht strikt darüber
    assert "SXRV.DE" not in rot.attrs["info"][d]["zugelassen"]
    print("OK 1: Stärke 126 Tage, Filter strikt über 200er-Durchschnitt, zwei Plätze")


def test_freier_platz_geldmarkt():
    n = 260
    geld = list(np.linspace(100, 101, n))      # über 63 Tage deutlich mehr als 0,1 %
    m = markt({"XEON.DE": geld, "SXR8.DE": list(np.linspace(100, 150, n))})
    rot = kd.rotation(m)
    d = list(rot.attrs["info"])[-1]
    nah(rot.loc[d, "SXR8.DE"], 0.15)
    nah(rot.loc[d, "XEON.DE"], 0.15)
    m2 = markt({"SXR8.DE": list(np.linspace(100, 150, n))})   # XEON flach
    rot2 = kd.rotation(m2)
    nah(rot2.loc[d, "XEON.DE"], 0.0)
    print("OK 2: freier Platz in XEON nur bei mehr als 0,1 % über 63 Tage")


def test_entscheidung_nur_am_monatsanfang():
    n = 300
    m = markt({"SXR8.DE": list(np.linspace(100, 150, n))})
    rot = kd.rotation(m)
    tage = list(rot.attrs["info"])
    assert all(t == m.tage[m.tage.to_period("M") == t.to_period("M")][0] for t in tage)
    print("OK 3: Rotation entscheidet nur am ersten Handelstag des Monats")


def test_schwelle_verkauf_vor_kauf_und_kuerzung():
    idx_n = 3
    m = markt({s: [100.0] * idx_n for s in kd.ALLE})
    soll = pd.DataFrame(0.0, index=m.tage, columns=list(kd.ALLE))
    soll.iloc[0, 0] = 0.6
    soll.iloc[0, 1] = 0.4
    soll.iloc[1, 0] = 0.63      # 3 Punkte: kein Auftrag
    soll.iloc[1, 1] = 0.4
    soll.iloc[2, 0] = 0.0       # Verkauf von SXRV
    soll.iloc[2, 1] = 0.4
    soll.iloc[2, 2] = 1.0       # Kauf EXS1 braucht mehr Geld als da: gekürzt
    e = kd.simuliere(m, soll, m.tage[0], m.tage[-1])
    arten = [(d.day, s, a) for d, s, a, *_ in e.auftraege]
    assert len([a for a in arten if a[0] == m.tage[1].day]) == 0
    tag3 = [a for a in arten if a[0] == m.tage[2].day]
    assert tag3[0][2] == "Verkauf" and tag3[-1][2] == "Kauf"
    assert e.anteile.iloc[-1].sum() <= 1 + 1e-12
    nah(e.anteile.iloc[-1]["SXRV.DE"], 0.0)
    assert e.anteile.iloc[-1]["EXS1.DE"] < 0.6
    print("OK 4: Schwelle 5 Punkte, erst Verkäufe, dann gekürzte Käufe")


def test_kein_scheinkauf_nach_verkauf():
    m = markt({s: [100.0, 100.0] for s in kd.ALLE}, opens={"SXRV.DE": [100.0, 137.0]})
    soll = pd.DataFrame(0.0, index=m.tage, columns=list(kd.ALLE))
    soll["SXRV.DE"] = [0.85, 0.333333]
    e = kd.simuliere(m, soll, m.tage[0], m.tage[-1])
    assert [a for _, _, a, *_ in e.auftraege] == ["Kauf", "Verkauf"]
    print("OK 5: Verkauf auf Soll erzeugt keinen zweiten Auftrag")


if __name__ == "__main__":
    test_rotation_staerke_filter_und_geld()
    test_freier_platz_geldmarkt()
    test_entscheidung_nur_am_monatsanfang()
    test_schwelle_verkauf_vor_kauf_und_kuerzung()
    test_kein_scheinkauf_nach_verkauf()
    print("Alle Tests für Kandidat D bestanden.")
