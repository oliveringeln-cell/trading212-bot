"""Familie C: Evolution. Die Bausteine aus A und B werden frei gemischt, verändert und gekreuzt.

Zusätzlich möglich: ein bis vier Trendlängen, ein Band um den Durchschnitt, Trend und Rotation zusammen, Handels-Takt.
Gelernt wird auf den neun Aktienmärkten UND den acht Körben (17 Prüfwelten in fünf Gruppen). Eine Mischung, die Gold oder
Anleihen braucht, muss sich also auch dort behaupten, wo es beides nicht gibt.
Umfang: 25 Generationen mit je 60 Varianten, danach alle Nachbarn der 20 besten.
"""
from sim.suche.familien.rotation import ROTATION, _AUSWEICH
from sim.suche.familien.trend_schwankung import RAUM as A
from sim.suche.mutation import Frei
from sim.suche.suche import Familie
from sim.suche.welten import Korb, handelswelt, koerbe, maerkte

RAUM = {
    "trend": {"laengen": Frei((20, 50, 100, 150, 200, 250), 1, 4), "band": [0, 1, 2, 3, 4]},
    "momentum": {"monate": [(3,), (3, 6), (6,), (3, 6, 12), (6, 12), (12,)]},
    "rotation": ROTATION["rotation"],
    "schwankung": A["schwankung"],
    "ausweich": _AUSWEICH["ausweich"],
    "geldmarkt": {},
    "takt": {"takt": ["woche", "monat"]},
    "schwelle": {"punkte": [5, 10, 20]},
}
H1 = {"trend": {"laengen": (50, 150, 200), "band": 0}, "schwelle": {"punkte": 5}}

FAMILIE = Familie(
    name="evolution",
    titel="Evolution Index-Regeln",
    warum="Vielleicht hilft erst die Kombination: Trend, Band, Schwankung, Ausweich-Anlage und Takt, automatisch gemischt.",
    raeume=[RAUM],
    welten=lambda R: maerkte(R) + koerbe(R),
    handel=lambda R: Korb(handelswelt(R)),
    zucht=dict(groesse=60, generationen=25, eltern=30),
    start=[H1, {**H1, "schwankung": {"fenster": 20, "ziel": 15}}, {**H1, "geldmarkt": {}},
           {"trend": {"laengen": (200,), "band": 4}, "schwelle": {"punkte": 5}},
           {"momentum": {"monate": (12,)}, "takt": {"takt": "monat"}, "schwelle": {"punkte": 5}},
           {"rotation": {"monate": (6,), "anzahl": 2, "filter": "plus", "gewichtung": "gleich"}, "takt": {"takt": "monat"},
            "schwelle": {"punkte": 5}}],
    mischung=True,
)
