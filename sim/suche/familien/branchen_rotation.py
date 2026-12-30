"""Familie J (Suche 4), Branchen-Rotation: nur die stärksten US-Branchen halten, und nur solange es aufwärts geht.

Am ersten Handelstag des Monats werden zehn US-Branchen nach ihrer Rendite geordnet. Die stärksten 2, 3 oder 4 bekommen je einen Platz, freie
Plätze bleiben bar. An allen anderen Tagen wird nicht gehandelt.
Knöpfe (jede Liste eine Leiter, Nachbarn = ein Schritt):
  monate      Rückblick 6 Monate, Mittel aus 3/6/12, 12 Monate
  anzahl      2, 3, 4 Plätze
  filter      branche (jede nur über ihrem eigenen 200-Tage-Durchschnitt), markt (Gesamtmarkt in Dritteln wie Kandidat A)
  gewichtung  Plätze gleich groß oder nach 1 / Schwankung
  bremse      aus oder an (wie bei Kandidat A, je Branche)
Dazu ein zweiter Raum ganz ohne Filter, nur mit gleich großen Plätzen. Er zeigt, was die Auswahl für sich allein bringt.
Fest: Takt Monat, Schwelle 5 Punkte (wie in Familie B und D).
Gelernt wird auf den French-Daten seit Juli 1927, geprüft mit den ETFs. Einzelheiten zu Daten und Ausführung: branchen.py.
"""
from sim.suche import branchen
from sim.suche.suche import SAAT, Familie

FEST = {"takt": {"takt": ["monat"]}, "schwelle": {"punkte": [5]}}
RUECKBLICK, PLAETZE = [(6,), (3, 6, 12), (12,)], [2, 3, 4]

FAMILIE = Familie(
    name="branchen_rotation",
    titel="Branchen-Rotation",
    warum="Branchen laufen in Schüben: Was ein halbes bis ein Jahr stark war, bleibt oft noch einige Monate stark (Moskowitz/Grinblatt 1999).",
    raeume=[{"branchen": {"monate": RUECKBLICK, "anzahl": PLAETZE, "filter": ["branche", "markt"], "gewichtung": ["gleich", "risiko"], "bremse": ["aus", "an"]}, **FEST},
            {"branchen": {"monate": RUECKBLICK, "anzahl": PLAETZE, "filter": ["keiner"], "gewichtung": ["gleich"], "bremse": ["aus", "an"]}, **FEST}],     # 72 + 18 = 90 Varianten
    welten=branchen.lernkorb,
    handel=branchen.handel,
    mischung=True,
    quelle=branchen.quelle,
    stand=branchen.Monatsstand,
    wahl=lambda taktik, R, n: branchen.zufallswahl(taktik, branchen.lernkorb(R)[0], n, [SAAT, 5]),
)
