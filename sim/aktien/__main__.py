"""Einzelaktien-Suche (C5/C6). Befehle:

  python -m sim.aktien daten [--neu]                       Mitglieder + Kurse laden (data/aktien/), Abdeckung je Jahr
  python -m sim.aktien suche <c5|c6a|c6b|c6c> [--laeufe 200] [--kerne 1]
                                                            Lernen -> Pruefen -> Gates -> Zufallsvergleich
  python -m sim.aktien siegel <familie> --kandidat N,W,F    ein Lauf ab 2021, nur mit Kandidat im Protokoll

Plan und Regeln: gemeinsam/wissen/backtest-aktien-2026-12-27.md, gemeinsam/wissen/suchregeln.md.
Kein Broker, keine Orders, nur Rechnen. Lange Laeufe mit nice -n 15 und hoechstens der Haelfte der Kerne.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import daten, suche


def _umgebung_pruefen() -> None:
    """pandas 2.2.x / numpy 1.26 sind nicht fuer Python 3.14 gebaut. Auf dem Mac ueberschreiben sie dort
    beim Rolling fremden Speicher (gefunden 2026-12-27, wissen/fallen.md). Dann lieber gar nicht rechnen."""
    import numpy as np
    import pandas as pd
    if sys.version_info >= (3, 14) and (int(pd.__version__.split(".")[0]) < 3 or int(np.__version__.split(".")[0]) < 2):
        raise SystemExit(f"pandas {pd.__version__} / numpy {np.__version__} auf Python "
                         f"{sys.version.split()[0]}: bekannter Speicherfehler. Eigenes venv mit pandas>=3, "
                         "numpy>=2 nehmen (siehe gemeinsam/wissen/fallen.md).")


def _kurz(k):
    return (f"{k['monat']*100:+.2f} %/Monat, CAGR {k['cagr']*100:+.1f} %, DD {k['dd']*100:.1f} %, "
            f"Calmar {k['calmar']:.2f}, Jahre im Plus {k['jahre_plus']*100:.0f} %, Trades {k['trades']}")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m sim.aktien")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("daten"); a.add_argument("--neu", action="store_true")
    s = sub.add_parser("suche"); s.add_argument("familie", choices=list(suche.FAMILIEN))
    s.add_argument("--laeufe", type=int, default=200); s.add_argument("--kerne", type=int, default=1)
    g = sub.add_parser("siegel"); g.add_argument("familie", choices=list(suche.FAMILIEN))
    g.add_argument("--kandidat", required=True)
    x = ap.parse_args(argv)
    _umgebung_pruefen()
    if x.cmd == "daten":
        m = daten.markt(neu=x.neu)
        print(m.abdeckung().round(3).to_string())
        return
    m = daten.markt()
    if x.cmd == "suche":
        o = suche.suchen(m, x.familie, laeufe=x.laeufe, kerne=x.kerne)
        print(f"{o['name']}: gewaehlt {o['gewaehlt']} (Region-Median Calmar {o['region_median']:.2f})")
        print("  Pruefen EUR :", _kurz(o["pruefen"]))
        print("  2x Kosten   :", _kurz(o["doppelte_kosten"]))
        print("  Vergleich   :", _kurz(o["vergleich_pruefen"]))
        print("  Nachbarn    :", {k: round(v, 2) for k, v in o["nachbarn"].items()})
        print("  Gates       :", o["gates"], "->", o["gates_bestanden"])
        print("  Zufall      :", o["zufall"], "->", o["zufall_bestanden"])
        return
    n, w, f = (int(t) for t in x.kandidat.split(","))
    o = suche.siegel(m, x.familie, dict(N=n, W=w, F=f))
    print("Siegel EUR :", _kurz(o["siegel"]))
    print("2x Kosten  :", _kurz(o["doppelte_kosten"]))
    print("Vergleich  :", _kurz(o["vergleich"]))
    print(json.dumps(o["siegel"]["jahre"]))


if __name__ == "__main__":
    sys.exit(main())
