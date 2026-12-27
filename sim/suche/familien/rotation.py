"""Familie B: ETF-Rotation mit Ausweich-Anlagen.

Zwei Bauarten, beide gelernt auf acht Körben (deutscher Anleger ab 1971, US-Anleger ab 1962, je mit allen Anlagen, ohne
Gold, ohne Anleihen, ohne Nasdaq), gehandelt mit Euro-ETFs an Xetra:
  B1 Rotation: die 1 bis 3 stärksten aus Nasdaq, S&P 500, DAX, Gold, US-Staatsanleihen nach der Rendite über 3 bis 12
     Monate, jede nur, wenn sie den Filter besteht. Freie Plätze gehen in den Geldmarkt.
  B2 H1 und Ausweichen: H1 im Nasdaq, der freie Teil liegt in Gold und/oder Anleihen, solange die über ihrem
     Durchschnitt liegen, sonst im Geldmarkt oder bar.
Warum: Aktien, Gold und Anleihen fallen selten zusammen, und starke Anlagen bleiben oft einige Monate stark.
"""
from sim.suche.suche import Familie
from sim.suche.welten import Korb, handelswelt, koerbe

ROTATION = {
    "rotation": {"monate": [(3,), (3, 6), (6,), (3, 6, 12), (6, 12), (12,)], "anzahl": [1, 2, 3],
                 "filter": ["plus", "geldmarkt", "sma200"], "gewichtung": ["gleich", "risiko"]},
    "geldmarkt": {},
    "takt": {"takt": ["woche", "monat"]},
    "schwelle": {"punkte": [5]},
}
_H1 = {"trend": {"laengen": [(50, 150, 200)]}}
_AUSWEICH = {"ausweich": {"anlagen": [("gold",), ("gold", "anleihen"), ("anleihen",)], "filter": [100, 150, 200, "drittel"]}}
_SCHWELLE = {"schwelle": {"punkte": [5, 10, 20]}}
_WOCHE = {"takt": {"takt": ["woche"]}}

AUSWEICHEN = [{**_H1, **a, **g, **t, **_SCHWELLE} for a in (_AUSWEICH, {}) for g in ({"geldmarkt": {}}, {}) for t in ({}, _WOCHE)
              if a or g]

FAMILIE = Familie(
    name="rotation",
    titel="ETF-Rotation mit Ausweich-Anlagen",
    warum="Aktien, Gold und Anleihen fallen selten zusammen, und was mehrere Monate stark war, bleibt oft noch eine Weile stark.",
    raeume=[ROTATION, *AUSWEICHEN],                    # 216 + 4 x 36 + 2 x 3 = 366 Varianten
    welten=koerbe,
    handel=lambda R: Korb(handelswelt(R)),
    mischung=True,
    weitere={"Europa statt DAX (EXSA.DE)": lambda R: Korb(handelswelt(R, europa="EXSA.DE")),
             "lange US-Anleihen (IS04.DE)": lambda R: Korb(handelswelt(R, anleihen="IS04.DE")),
             "Euro-Anleihen (EUNH.DE)": lambda R: Korb(handelswelt(R, anleihen="EUNH.DE")),
             "ohne Anleihen": lambda R: Korb(handelswelt(R), ohne=("anleihen",)),
             "ohne Gold": lambda R: Korb(handelswelt(R), ohne=("gold",))},
)
