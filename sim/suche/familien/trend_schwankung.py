"""Familie A: Trend mit Schwankungs-Steuerung.

Einsatz = Trendanteil x min(1, Zielschwankung / gemessene Schwankung).
  Trendanteil: Anteil der drei Durchschnitte, über denen der Index-Schluss liegt.
  Schwankung:  Standardabweichung der letzten n Tagesrenditen, aufs Jahr gerechnet.
Warum: Hohe Schwankung kommt in Schüben und fällt oft mit Verlusten zusammen. 2000–2002 hätte das den Einsatz stark gesenkt.
Gelernt wird auf neun Aktienmärkten (USA, Europa, Asien), gehandelt der Nasdaq-100-ETF in Euro.
"""
from sim.suche.suche import Familie
from sim.suche.welten import handel_einzeln, maerkte

RAUM = {
    "trend": {"laengen": [(20, 50, 100), (50, 100, 150), (50, 150, 200), (100, 150, 200), (100, 200, 250), (150, 200, 250)]},
    "schwankung": {"fenster": [10, 20, 40, 60, 120], "ziel": [8, 10, 12, 15, 20, 25]},
    "schwelle": {"punkte": [5, 10, 20]},
}

FAMILIE = Familie(
    name="trend_schwankung",
    titel="Trend mit Schwankungs-Steuerung",
    warum="Hohe Schwankung kommt in Schüben und kündigt Verluste an. Wer dann weniger investiert ist, verliert weniger.",
    raeume=[RAUM],                                     # 6 x 5 x 6 x 3 = 540 Varianten
    welten=maerkte,
    handel=lambda R: handel_einzeln(R, "nasdaq"),
    weitere={"S&P 500 (SXR8.DE)": lambda R: handel_einzeln(R, "sp500"), "DAX (EXS1.DE)": lambda R: handel_einzeln(R, "dax"),
             "Anhang Hebel: Nasdaq 2x (LQQ.PA), nur Vorschlag": lambda R: handel_einzeln(R, "nasdaq", "LQQ.PA")},
)
