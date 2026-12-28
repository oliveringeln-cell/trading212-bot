"""Familie D: Geteiltes Konto. Ein fester Teil läuft nach Kandidat A, der andere nach einer einfachen Rotation.

  Teil 1  Kandidat A, Regeltext unverändert (taktik-suche-1.md): Nasdaq in Dritteln mit Schwankungs-Bremse, Rest bar.
  Teil 2  Rotation aus Familie B: am ersten Handelstag des Monats die 2 oder 3 stärksten aus Nasdaq, S&P 500, DAX, Gold und
          US-Staatsanleihen, jede nur über ihrem eigenen 200-Tage-Durchschnitt, freie Plätze in den Geldmarkt.
Die Zielgewichte beider Teile werden zusammengezählt. Es gibt eine Handelsschwelle für das ganze Konto: 5 Punkte. Das ist
genau die Schwelle von A bei halbem Einsatz und die der Rotation in Familie B.
Frei sind nur drei Zahlen: Anteil von A, Rückblick der Rotation, Zahl der Plätze. Filter (200-Tage-Durchschnitt), gleich
große Plätze und der Monatstakt stammen von der Rotation mit dem besten Wert auf „Lernen“ in Familie B und stehen fest.
Gelernt und gehandelt wird auf denselben Körben und ETFs wie in Familie B.
"""
from sim.suche.familien.rotation import FAMILIE as B
from sim.suche.suche import Familie

RAUM = {
    "geteilt": {"anteil": [30, 50, 70], "monate": [(6,), (3, 6, 12), (12,)], "anzahl": [2, 3]},
    "schwelle": {"punkte": [5]},
}

FAMILIE = Familie(
    name="geteiltes_konto",
    titel="Geteiltes Konto",
    warum="A und die Rotation hatten ihre schlechtesten Zeiten zu verschiedenen Zeiten (A ab 2000, die Rotation 1985 bis 1988).",
    raeume=[RAUM],                                     # 3 x 3 x 2 = 18 Varianten
    welten=B.welten,
    handel=B.handel,
    mischung=True,
    weitere=B.weitere,
)
