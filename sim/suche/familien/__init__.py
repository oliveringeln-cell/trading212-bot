"""Eine Datei je Such-Familie. Neue Familie: Datei anlegen, darin `FAMILIE = Familie(...)`, vorher im Suchprotokoll anmelden.

Kleinstes Beispiel (Einzelaktien brauchen nur eigene Welten, den Rest macht das Werkzeug):

    from sim.suche.suche import Familie
    from sim.suche.welten import Korb, mehrmarkt

    def _korb(R):                    # R: Name -> Reihe (daten.Reihe), auch aus einer eigenen Quelle
        return Korb(mehrmarkt("Aktien", "Aktien", [(n, "aktie", r, None, None) for n, r in R.items()], "2000-01-01"))

    FAMILIE = Familie(name="mein_name", titel="wie im Suchprotokoll", warum="...", kosten=0.5, min_trades=100, halten_alle=True,
                      raeume=[{"rotation": {"monate": [(3,), (6,), (12,)], "anzahl": [5, 10, 20], "filter": ["plus"],
                                            "gewichtung": ["gleich"]}, "takt": {"takt": ["woche", "monat"]}, "schwelle": {"punkte": [2, 5]}}],
                      welten=lambda R: [_korb(R)], handel=_korb)
"""
