"""Familie G (Suche 3), Angst-Kurve als Frühwarner.

Der VIX misst, wie viel Schwankung der Optionsmarkt für die nächsten 30 Tage erwartet, der VIX3M für die nächsten drei Monate. Ist die
kurze Angst teurer als die mittlere, ist Stress im Markt.
  angst     100 x VIX / VIX3M, Tageswert oder Mittel aus 5 Tagen, Warnung über 95, 100 oder 105 (vor Juli 2006 Ersatz, siehe warner.py)
  vix126    100 x VIX / eigener 126-Tage-Durchschnitt, Warnung über 110, 125 oder 150
  vixreal   100 x VIX / tatsächliche Schwankung aus 20 Tagen, Warnung unter 90, 100 oder 110: Es schwankt mehr, als der Markt erwartet hat
Jede Regel gibt es dreimal: allein, und als Bremse auf Kandidat A mit Rest 0 oder 50 %. Gelernt wird auf denselben neun Märkten wie bei A,
ab August 1990. Gehandelt wird nur SXRV.DE.
"""
from functools import partial

from sim.suche import warner
from sim.suche.suche import Familie

NAME = "angstkurve"
FAMILIE = Familie(
    name=NAME,
    titel="Angst-Kurve",
    warum="Optionshändler zahlen kurzfristig mehr für Schutz, wenn sie schon Stress sehen. Das zeigt sich, bevor Durchschnitte reagieren.",
    raeume=warner.raeume([{"art": ["angst"], "laenge": [1, 5], "grenze": [95, 100, 105]}, {"art": ["vix126"], "grenze": [110, 125, 150]},
                          {"art": ["vixreal"], "grenze": [90, 100, 110]}]),               # 12 Regeln x 3 = 36 Varianten
    welten=partial(warner.maerkte, NAME),
    handel=partial(warner.handel, NAME),
    quelle=partial(warner.quelle, NAME),
)
