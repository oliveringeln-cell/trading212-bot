"""Umgebungstest: rechnet numpy hier richtig?

Gefunden 2026-12-27 bei der Einzelaktien-Suche: numpy 1.26.x auf Python 3.14 haelt eine lokale Variable
faelschlich fuer ein Zwischenergebnis und schreibt das Ergebnis von `a / b` in den Speicher von `a`.
Folge: Eingabedaten werden still ueberschrieben (z. B. Kurse nach einem Rolling-Hoch). numpy >= 2 ist
fuer Python 3.14 gebaut und rechnet richtig. Details: gemeinsam/wissen/fallen.md.

Start:  python tests/test_aktien_umgebung.py   (schlaegt in einer kaputten Umgebung fehl, mit Grund)
"""
import sys

import numpy as np


def _teile(a, b):
    c = a / b
    return c


def _probe():
    x = np.full(1_000_000, 2.0)
    _teile(x, np.full(1_000_000, 4.0))
    return float(x[0])


wert = _probe()
info = f"Python {sys.version.split()[0]}, numpy {np.__version__}"
assert wert == 2.0, (f"{info}: a / b hat a ueberschrieben ({wert} statt 2.0). numpy ist fuer dieses Python "
                     "zu alt. Rechnungen in dieser Umgebung sind nicht verlaesslich.")
print(f"OK: numpy rechnet richtig ({info})")
