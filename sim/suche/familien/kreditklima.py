"""Familie H (Suche 3), Kreditklima als Frühwarner.

Verlangen Anleger für Firmenanleihen plötzlich viel mehr Zins als für Staatsanleihen, rechnen sie mit Pleiten. Und eine umgekehrte
Zinskurve (kurze Zinsen höher als lange) ging in den USA den meisten Rezessionen voraus.
  aufschlag   Risikoaufschlag BAA10Y liegt mehr als 0 oder 5 % über seinem Durchschnitt aus 50, 100 oder 200 Tagen
  anstieg     er liegt mehr als 20, 30, 40 oder 50 % über seinem tiefsten Wert der letzten 252 Tage
  kurve       die Zinskurve T10Y3M war in den letzten 6, 12 oder 24 Monaten mindestens einmal unter 0
Alle Regeln sind Verhältnisse zur eigenen Vergangenheit, keine festen Prozentsätze: Welches Niveau „hoch“ ist, wüsste man erst im Rückblick.
Jede Regel gibt es dreimal: allein, und als Bremse auf Kandidat A mit Rest 0 oder 50 %. Werte von FRED zählen erst ab dem übernächsten
Handelstag. Gelernt wird auf denselben neun Märkten wie bei A, ab 1987. Gehandelt wird nur SXRV.DE.
"""
from functools import partial

from sim.suche import warner
from sim.suche.suche import Familie

NAME = "kreditklima"
FAMILIE = Familie(
    name=NAME,
    titel="Kreditklima",
    warum="Der Anleihemarkt merkt oft früher, wenn Firmen in Schwierigkeiten kommen. Steigt der Risikoaufschlag, fallen Aktien danach öfter.",
    raeume=warner.raeume([{"art": ["aufschlag"], "laenge": [50, 100, 200], "grenze": [0, 5]}, {"art": ["anstieg"], "grenze": [20, 30, 40, 50]},
                          {"art": ["kurve"], "laenge": [6, 12, 24], "grenze": [0]}]),     # 13 Regeln x 3 = 39 Varianten
    welten=partial(warner.maerkte, NAME),
    handel=partial(warner.handel, NAME),
    quelle=partial(warner.quelle, NAME),
)
