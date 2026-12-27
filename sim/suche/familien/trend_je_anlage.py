"""Familie E: Trend je Anlage.

Nasdaq, S&P 500, DAX, Gold und US-Staatsanleihen bekommen je einen festen Platz im Konto, gleich groß oder nach 1 / Schwankung
(63 Tage). Jeder Platz ist zu dem Anteil investiert, zu dem die Anlage über ihren drei eigenen Durchschnitten liegt (wie H1,
nur für jede Anlage einzeln). Freies Geld geht in den Geldmarkt, nie an die anderen Anlagen.
Die Durchschnitts-Trios sind die sechs aus Familie A. Die Handelsschwellen sind die 10 und 20 Punkte aus Familie A, auf ein
Fünftel des Kontos umgerechnet: 2 und 4 Punkte.
Gelernt und gehandelt wird auf denselben Körben und ETFs wie in Familie B.
"""
from sim.suche.familien.rotation import FAMILIE as B
from sim.suche.familien.trend_schwankung import RAUM as A
from sim.suche.suche import Familie

RAUM = {
    "trend_je_anlage": {"laengen": A["trend"]["laengen"], "gewichtung": ["gleich", "risiko"]},
    "geldmarkt": {},
    "schwelle": {"punkte": [2, 4]},
}

FAMILIE = Familie(
    name="trend_je_anlage",
    titel="Trend je Anlage",
    warum="Aktien, Gold und Anleihen fallen selten zusammen, und lange Abstürze laufen unter dem eigenen Durchschnitt.",
    raeume=[RAUM],                                     # 6 x 2 x 2 = 24 Varianten
    welten=B.welten,
    handel=B.handel,
    mischung=True,
    weitere=B.weitere,
)
