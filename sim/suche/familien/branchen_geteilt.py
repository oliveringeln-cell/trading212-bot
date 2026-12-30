"""Familie K (Suche 4): A und Branchen im geteilten Konto. Ein fester Teil läuft nach Kandidat A, der andere nach der Rotation aus Familie J.

  Teil 1  Kandidat A, Regeltext unverändert (taktik-suche-1.md): Nasdaq in Dritteln mit Schwankungs-Bremse, täglich, Rest bar.
  Teil 2  die Branchen-Rotation, die Familie J ausgewählt hat (30.12.2026, vor der ersten Rechnung von K): am ersten Handelstag des Monats die drei
          stärksten von zehn US-Branchen, jede nur über ihrem eigenen 200-Tage-Durchschnitt, freie Plätze bar.
Frei ist nur eine Zahl, der Anteil von A. Wie beide Teile in einem Konto handeln, steht in geteilt.py.
"""
from sim.suche import geteilt
from sim.suche.suche import SAAT, Familie

SIEGER_J = {"monate": (3, 6, 12), "anzahl": 3, "filter": "branche", "gewichtung": "gleich", "bremse": "aus"}

FAMILIE = Familie(
    name="branchen_geteilt",
    titel="A und Branchen im geteilten Konto",
    warum="A und die Branchen-Rotation sollen ihre schlechten Zeiten zu verschiedenen Zeiten haben, wie die beiden Teile von Kandidat D.",
    raeume=[geteilt.raum(SIEGER_J)],                   # 3 Varianten
    welten=geteilt.lernkorb,
    handel=geteilt.handel,
    mischung=True,
    quelle=geteilt.quelle,
    vorstufe=geteilt.mit_sieger,
    wahl=lambda taktik, R, n: geteilt.zufallswahl(taktik, geteilt.lernkorb(R)[0], n, [SAAT, 7]),
)
