"""Schnittstelle fuer Taktiken im Labor und das Verzeichnis der angeschlossenen Taktiken.

So schliesst man eine neue TAGES-Taktik an (Beispiele in sim/tactics.py):

    class MeineTaktik:
        key = "meine_taktik"          # kurzer Name fuer die Kommandozeile
        kind = "daily"
        title = "Meine Taktik"
        def prepare(self, data, idx):            # data: {Titel: Tageskerzen}, idx: ^GSPC-Tageskerzen
            ...                                   # -> {Titel: DataFrame mit Indikatoren}, nur Vergangenheit nutzen!
        def signals(self, dt, ind, engine):      # nach Tagesschluss dt: Kaufauftraege fuer morgen
            return [Order(sym, "open" | "stop", rank=..., stop=... oder stop_atr=..., atr=..., trigger=...)]
        def on_close(self, pos, df, i):          # nach Tagesschluss: pos.stop nachziehen oder pos.flag_exit setzen
            ...
        def target(self, entry, stop, order):    # festes Ziel (Limit) oder None
            return None

    und unten in TAKTIKEN eintragen. Die Tages-Engine (sim/engine.py) uebernimmt Fuellung, Stops, Groesse,
    Kosten; das Ausfuehrungsmodell (sim/lab/ausfuehrung.py) rechnet die echten Kurse.

INTRADAY-Taktiken brauchen eine eigene Engine mit start_day(tag, historie), on_bars(kerzen_des_tages) und
end_day() wie sim/intraday.py (ORB). Eintrag mit kind = "intraday" und einer Funktion run(daten5m, konto).
"""
from __future__ import annotations

from sim.intraday import OrbRvol, run_intraday_backtest
from sim.tactics import Donchian55, GapDrift, IbsReversal, SwingPullback


class OrbLab(OrbRvol):
    """ORB-RVOL als Labor-Taktik: laeuft ueber die Intraday-Engine aus sim/intraday.py."""

    @staticmethod
    def run(daten5m, konto):
        return run_intraday_backtest(daten5m, konto)


TAKTIKEN = {T.key: T for T in (SwingPullback, OrbLab, Donchian55, IbsReversal, GapDrift)}


def waehle(name: str) -> list:
    """'alle' oder ein Schluessel (auch mehrere mit Komma)."""
    if name in ("alle", "all"):
        return list(TAKTIKEN.values())
    out = []
    for n in name.split(","):
        if n not in TAKTIKEN:
            raise SystemExit(f"Unbekannte Taktik '{n}'. Vorhanden: {', '.join(TAKTIKEN)}")
        out.append(TAKTIKEN[n])
    return out
