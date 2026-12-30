"""Tests Familie Nachkauf mit Safe Zone (ohne Netz, erfundene Kerzen)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import pandas as pd

from sim.suche import nachkauf as nk

# Kerzenmuster
o = np.array([10.0, 10.0, 9.0]); h = np.array([10.2, 10.1, 10.6]); l = np.array([9.0, 9.4, 8.9]); c = np.array([10.1, 9.5, 10.5])
g = nk.kerzen_go(o, h, l, c)
assert g[0] and not g[1] and g[2], g          # Tag 0 Hammer, Tag 2 Engulfing (Vortag rot, Eröffnung 9 <= 9,5, Schluss 10,5 >= 10)


def tage(werte):
    """Kerzen aus (open, high, low, close); ADX wird durch flache Vorlaufkerzen niedrig gehalten."""
    idx = pd.bdate_range("2010-01-04", periods=len(werte))
    return pd.DataFrame(werte, columns=["open", "high", "low", "close"], index=idx)


vor = [(100.0, 100.6, 99.6, 100.0) if i % 2 else (100.0, 100.4, 99.4, 100.0) for i in range(60)]   # Zickzack, ADX klein
hammer = (100.0, 100.2, 98.0, 100.1)
# Fall 1: Kauf, Kurs fällt 3 % mit Hammer -> Nachkauf, dann Stop 8 % unter dem Ø
fall = vor + [hammer, (100.0, 100.3, 99.6, 100.0), (99.0, 99.2, 96.5, 97.0), (97.0, 97.1, 95.0, 96.9),
              (97.0, 97.1, 96.5, 96.8), (96.0, 96.1, 85.0, 86.0), (86.0, 86.5, 85.5, 86.0)]
df = tage(fall)
r = nk.handeln(df, str(df.index[0].date()), str(df.index[-1].date()), nk.Regel(0.03, 0.08), 0.0, 0.0)
t = r["liste"][0]
assert t["nk"] == 1 and not t["safe"], t
assert abs(t["r"] - (((100.0 + 96.8) / 2 * 0.92) / ((100.0 + 96.8) / 2) - 1)) < 0.01, t   # rund -8 %
# Fall 2: Safe Zone. Kauf 100, Schluss 101,5 -> Boden 101; Absturz -> Verkauf zum Boden (Lücke: Eröffnung)
sz = vor + [hammer, (100.0, 101.6, 99.9, 101.5), (101.5, 101.6, 100.0, 100.5)]
df2 = tage(sz)
r2 = nk.handeln(df2, str(df2.index[0].date()), str(df2.index[-1].date()), nk.Regel(), 0.0, 0.0)
t2 = r2["liste"][0]
assert t2["safe"] and abs(t2["r"] - 0.01) < 1e-9, t2      # Stop max(101, 101,5 x 0,985 = 99,98) = 101
# Vorwissen-Probe und Siegel: Daten enden vor 2021
assert nk.SIEGEL_AB == pd.Timestamp("2021-01-01")
assert "app.trading212_client" not in sys.modules
print("ALLE NACHKAUF-TESTS BESTANDEN")
