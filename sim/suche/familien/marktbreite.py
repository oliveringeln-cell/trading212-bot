"""Familie F (Suche 3), Marktbreite als Frühwarner.

Vor großen Abstürzen steigen immer weniger Aktien mit, der Index wird nur noch von wenigen getragen. Gemessen an den S&P-500-Mitgliedern
zum damaligen Tag (breite.py):
  breite200    Anteil der Mitglieder über ihrem 200-Tage-Durchschnitt, Warnung unter 40, 50, 60 oder 70 %
  breite50     Anteil über ihrem 50-Tage-Durchschnitt, Mittel aus 10 Tagen, Warnung unter 30, 40, 50 oder 60 %
  hochtief10   neue 52-Wochen-Hochs minus neue 52-Wochen-Tiefs in % der Mitglieder, Mittel aus 10 Tagen, Warnung unter -2, 0 oder 2
Jede Regel gibt es dreimal: allein (bei Warnung raus, sonst ganz investiert), und als Bremse auf Kandidat A (bei Warnung bleibt vom Soll
nichts oder die Hälfte). Gelernt wird auf denselben neun Märkten wie bei A, aber erst ab 1999. Gehandelt wird nur SXRV.DE.
"""
from functools import partial

from sim.suche import warner
from sim.suche.suche import Familie

NAME = "marktbreite"
FAMILIE = Familie(
    name=NAME,
    titel="Marktbreite",
    warum="Vor großen Abstürzen steigen immer weniger Aktien mit. Das sieht man in den Einzelaktien, bevor der Index fällt.",
    raeume=warner.raeume([{"art": ["breite200"], "grenze": [40, 50, 60, 70]}, {"art": ["breite50"], "grenze": [30, 40, 50, 60]},
                          {"art": ["hochtief10"], "grenze": [-2, 0, 2]}]),                # 11 Regeln x 3 = 33 Varianten
    welten=partial(warner.maerkte, NAME),
    handel=partial(warner.handel, NAME),
    quelle=partial(warner.quelle, NAME),
)
