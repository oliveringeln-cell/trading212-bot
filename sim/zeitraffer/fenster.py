"""Auf welchen alten Tagen der Übungslauf gespielt wird: alle Wochen seit 2011, für die im Archiv jede Kerze da ist."""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from sim.etf_papier import xetra_offen
from sim.gegen.kandidat_a import signal, soll_fuer_handelstage
from sim.replay.kurse import lese_tage, oeffne_archiv
from sim.zeitraffer.fahrplan import TAGE
from sim.zielgewichte import NASDAQ, NASDAQ_ETF

ERSTES_JAHR = 2011              # davor sind die Kurse des ETF im Archiv fehlerhaft (SXRV_AB in sim/gegen/kandidat_a.py)


def handelstage(ab: date, anzahl: int) -> list[date]:
    aus = []
    while len(aus) < anzahl:
        if xetra_offen(ab):
            aus.append(ab)
        ab += timedelta(days=1)
    return aus


def alle(bis: date, db: str | None = None) -> list[dict]:
    """Jede Woche ist ein Fenster: `tage` sind 21 Handelstage, der letzte vor der Woche und die 20 ab ihrem ersten. `ziel` ist, was die echte
    Taktik am ersten der 20 Tage will, bei vollem Einsatz in Prozent."""
    con = oeffne_archiv(db)
    try:
        kerzen = lese_tage(con, [NASDAQ, NASDAQ_ETF], date(ERSTES_JAHR - 2, 1, 1), bis)
    finally:
        con.close()
    index, da = kerzen[NASDAQ], {int(t) for t in kerzen[NASDAQ_ETF][:, 0]}
    soll = signal(pd.Series(index[:, 4], index=pd.DatetimeIndex([date.fromordinal(int(t)) for t in index[:, 0]])))
    aus, montag = [], date(ERSTES_JAHR, 1, 3)
    while montag < bis:
        tage = handelstage(montag, TAGE)
        davor = montag - timedelta(days=1)
        while not xetra_offen(davor):
            davor -= timedelta(days=1)
        if tage[-1] <= bis and {t.toordinal() for t in (davor, *tage)} <= da:
            aus.append(dict(tage=(str(davor), *map(str, tage))))
        montag += timedelta(days=7)
    ziele = soll_fuer_handelstage(soll, pd.DatetimeIndex([f["tage"][1] for f in aus]))["soll"]
    for f, z in zip(aus, ziele):
        f["ziel"] = round(float(z) * 100, 1)
    return aus
