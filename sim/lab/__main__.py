"""Taktik-Labor. Befehle:

  python -m sim.lab daten [--tage 95] [--quelle auto|alpaca|yahoo]   Kerzen laden (data/lab/lab.db)
  python -m sim.lab bestand                                           was liegt lokal
  python -m sim.lab run <taktik|alle> [--daten echt|zufall|beide] [--laeufe 10] [--seed 1]
                        [--start 2017-01-01] [--verzoegerung S] [--spread BP]
  python -m sim.lab kosten [taktik|alle] [--start 2017-01-01]        Kostenschwelle je Taktik
  python -m sim.lab zukunft [taktik|alle] [--start 2017-01-01]       Zukunftsblick-Test (abgeschnittene Daten)
  python -m sim.lab index [--neu]                                     Index-Hypothesen H1/H2 (Regeln im Modul)
  python -m sim.lab jahr [--neu]                                      alle Kandidaten auf den letzten 12 Monaten
  python -m sim.lab abschalter [--start 2017-01-01]                   Swing mit/ohne Abschalter (40 Schattentrades)
  python -m sim.lab liste                                             angeschlossene Taktiken
  python -m sim.lab abgleich [journal.db]                             Ausfuehrungsmodell gegen echte Kaeufe (Mac)

Bericht: data/lab/berichte/vergleich-<Zeit>.md und .csv (nicht im Repo).
Kein Broker, keine Orders, nur Rechnen.
"""
from __future__ import annotations

import argparse
import json
import sys


def main(argv=None) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(prog="python -m sim.lab", description="Taktik-Labor")
    sub = ap.add_subparsers(dest="cmd")
    a = sub.add_parser("daten"); a.add_argument("--tage", type=int, default=95); a.add_argument("--quelle", default="auto")
    sub.add_parser("bestand"); sub.add_parser("liste")
    r = sub.add_parser("run")
    r.add_argument("taktik"); r.add_argument("--daten", default="beide", choices=["echt", "zufall", "beide"])
    r.add_argument("--laeufe", type=int, default=10); r.add_argument("--seed", type=int, default=1)
    r.add_argument("--start", default="2017-01-01"); r.add_argument("--verzoegerung", type=float)
    r.add_argument("--spread", type=float)
    k = sub.add_parser("kosten"); k.add_argument("taktik", nargs="?", default="alle")
    k.add_argument("--start", default="2017-01-01")
    z = sub.add_parser("zukunft"); z.add_argument("taktik", nargs="?", default="alle")
    z.add_argument("--start", default="2017-01-01")
    ix = sub.add_parser("index"); ix.add_argument("--neu", action="store_true")
    jr = sub.add_parser("jahr"); jr.add_argument("--neu", action="store_true")
    ab = sub.add_parser("abschalter"); ab.add_argument("--start", default="2017-01-01")
    j = sub.add_parser("abgleich"); j.add_argument("journal", nargs="?")
    x = ap.parse_args(argv)

    if x.cmd == "daten":
        from sim.lab import daten
        print(json.dumps(daten.laden(x.tage, x.quelle), indent=1, ensure_ascii=False))
    elif x.cmd == "bestand":
        from sim.lab import daten
        print(json.dumps(daten.bestand(), indent=1, ensure_ascii=False))
    elif x.cmd == "liste":
        from sim.lab.taktiken import TAKTIKEN
        for k, T in TAKTIKEN.items():
            print(f"{k:16s} {T.kind:9s} {T.title}")
    elif x.cmd == "run":
        from sim.lab import daten, pruefung
        from sim.lab.ausfuehrung import lade_parameter
        from sim.lab.taktiken import waehle
        params = lade_parameter(verzoegerung_s=x.verzoegerung, spread_bps=x.spread)
        b = daten.bestand()
        meta = dict(tage=", ".join(f"{k} {v['von']} bis {v['bis']}" for k, v in b.items() if k.startswith("1d")),
                    minuten=", ".join(f"{k} {v['von']} bis {v['bis']}" for k, v in b.items()
                                      if k.startswith(("1m", "5m"))))
        zeilen = pruefung.run(waehle(x.taktik), x.daten, x.laeufe, x.seed, x.start, params)
        pcsv, pmd = pruefung.bericht(zeilen, params, meta)
        print(pmd.read_text(encoding="utf-8"))
        print(f"Bericht: {pmd}\nCSV:     {pcsv}")
    elif x.cmd == "kosten":
        from sim.lab import kosten
        from sim.lab.taktiken import waehle
        res = kosten.run(waehle(x.taktik), x.start)
        pj, pm = kosten.bericht(res, x.start)
        print(pm.read_text(encoding="utf-8"))
        print(f"Bericht: {pm}\nJSON:    {pj}")
    elif x.cmd == "zukunft":
        from sim.lab import zukunft
        from sim.lab.taktiken import waehle
        res = zukunft.run(waehle(x.taktik), x.start)
        print("BESTANDEN" if all(r["ok"] for r in res) else "NICHT BESTANDEN")
        if not all(r["ok"] for r in res):
            sys.exit(1)
    elif x.cmd == "index":
        from sim.lab import index_hypothesen as ih
        pj, pm = ih.bericht(ih.run(x.neu))
        print(pm.read_text(encoding="utf-8"))
        print(f"Bericht: {pm}\nJSON:    {pj}")
    elif x.cmd == "jahr":
        from sim.lab import letztes_jahr as lj
        pj, pm = lj.bericht(lj.run(x.neu))
        print(pm.read_text(encoding="utf-8"))
        print(f"Bericht: {pm}\nJSON:    {pj}")
    elif x.cmd == "abschalter":
        from sim.lab import abschalter
        print(json.dumps(abschalter.run(x.start), indent=1, ensure_ascii=False, default=str))
    elif x.cmd == "abgleich":
        from sim.lab import abgleich
        print(json.dumps(abgleich.auswerten(x.journal), indent=1, ensure_ascii=False, default=str))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
