"""Befehl fuer die Mutationstests.

  python -m sim.mutation                                  alles pruefen (dauert, siehe Doku)
  python -m sim.mutation --datei broker_stop.py           nur eine Datei
  python -m sim.mutation --funktion _buy_inner            nur eine Funktion
  python -m sim.mutation --liste --funktion _buy_inner    nur zeigen, welche Fehler eingebaut wuerden
  python -m sim.mutation --nur-offene                     nur noch einmal pruefen, was beim letzten Mal offen blieb
  python -m sim.mutation --ausnahmen-pruefen              auch gleichwertig.json testen: Merkt es doch ein Test?
  python -m sim.mutation --vergleich vorher               Tabelle vorher/nachher aus zwei gespeicherten Ergebnissen

Ergebnisse: data/mutation/<name>.md (lesbar) und <name>.json. Der Name ist "ergebnis", bei --datei/--funktion "teil".
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from sim.mutation import bericht, lauf
from sim.mutation.ziele import ZIELE

WURZEL = Path(__file__).resolve().parents[2]
LISTE = Path(__file__).with_name("gleichwertig.json")      # Fehler, die nichts aendern, mit Begruendung (siehe lauf.gleichwertige)


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    p = argparse.ArgumentParser(prog="python -m sim.mutation", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--datei", action="append", default=[], help="nur diese Datei (Teil des Pfads genügt, mehrfach möglich)")
    p.add_argument("--funktion", action="append", default=[], help="nur diese Funktion (* erlaubt, mehrfach möglich)")
    p.add_argument("--prozesse", type=int, default=min(lauf.STANDARD_PROZESSE, max(1, (os.cpu_count() or 2) - 2)),
                   help=f"gleichzeitige Läufe, höchstens {lauf.MAX_PROZESSE} (ohne Angabe {lauf.STANDARD_PROZESSE}, auf kleineren Rechnern Kerne minus 2)")
    p.add_argument("--nur-offene", action="store_true", help="nur überlebte und ungetestete aus dem letzten Ergebnis")
    p.add_argument("--ausnahmen-pruefen", action="store_true", help="auch die Ausnahmen aus gleichwertig.json testen")
    p.add_argument("--liste", action="store_true", help="Fehler nur anzeigen, nichts ausführen")
    p.add_argument("--ohne-tests", action="append", default=[], metavar="MUSTER", help="Tests weglassen, z. B. test_bot_*.py")
    p.add_argument("--name", help="Name des Ergebnisses in data/mutation/")
    p.add_argument("--vergleich", metavar="NAME", help="gespeichertes Ergebnis NAME mit dem aktuellen vergleichen")
    a = p.parse_args(argv)

    teil = bool(a.datei or a.funktion)
    name = a.name or ("teil" if teil and not a.nur_offene else "ergebnis")
    if a.vergleich:
        vorher, nachher = bericht.lade(WURZEL, a.vergleich), bericht.lade(WURZEL, name)
        print(bericht.vergleiche(vorher, nachher), "\n")
        print(bericht.vergleiche(vorher, nachher, ("datei",)), "\n")
        print(bericht.vergleiche(vorher, nachher, ("datei", "funktion")))
        return 0

    mutanten = lauf.alle_mutanten(WURZEL, ZIELE, tuple(a.datei), tuple(a.funktion))
    if not mutanten:
        print("Keine passende Datei oder Funktion gefunden. Möglich sind die Ziele in sim/mutation/ziele.py.")
        return 2
    if a.liste:
        for m in mutanten:
            print(f"{m.datei}:{m.zeile} {m.funktion} [{m.art}]\n  vorher:  {m.vorher}\n  nachher: {m.nachher}")
        print(f"\n{len(mutanten)} Fehler.")
        return 0

    alt = {}
    if a.nur_offene:
        alt = {bericht.kennung(z): z for z in bericht.lade(WURZEL, name)}
        mutanten = [m for m in mutanten if alt.get(m.kennung, {}).get("status") not in (lauf.ERWISCHT,)]
    tests = lauf.finde_tests(WURZEL, tuple(a.ohne_tests))
    liste = json.loads(LISTE.read_text(encoding="utf-8"))
    stand = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=WURZEL, capture_output=True, text=True).stdout.strip()
    print(f"{len(mutanten)} Fehler, {len(tests)} Tests, {min(a.prozesse, lauf.MAX_PROZESSE)} Prozesse gleichzeitig.")
    try:
        erg = lauf.pruefe(WURZEL, mutanten, tests, a.prozesse, liste, ausnahmen_pruefen=a.ausnahmen_pruefen)
    except RuntimeError as e:
        print(f"Abbruch: {e}")
        return 1
    zeilen = erg.als_liste()
    if a.nur_offene:                                      # neue Ergebnisse in das alte einsetzen
        neu = {bericht.kennung(z): z for z in zeilen}
        alle = lauf.alle_mutanten(WURZEL, ZIELE)
        zeilen = [neu.get(m.kennung) or alt.get(m.kennung) for m in alle]
        zeilen = [z for z in zeilen if z]
    ziel = bericht.speichere(WURZEL, name, zeilen, {
        "stand": stand, "wann": datetime.now().strftime("%Y-%m-%d %H:%M"), "sekunden": erg.sekunden,
        "tests": sorted(erg.tests), "fehlalarme": erg.fehlalarme})

    geprueft = {m.kennung for m in mutanten}
    gezeigt = [z for z in zeilen if bericht.kennung(z) in geprueft]
    print("\n" + bericht.nach_funktion(gezeigt))
    print("\nNicht bemerkt:\n" + bericht.offene(gezeigt))
    print("\n" + bericht.nach_bereich(zeilen))
    for e in erg.ungueltig:
        print(f"UNGÜLTIGER Eintrag in gleichwertig.json, {e['problem']}: {e['funktion']}: {e['vorher']}  ->  {e['nachher']}")
    for m in erg.falsch:
        print(f"FALSCHER Eintrag in gleichwertig.json, {erg.durch[m.kennung]} merkt es: {m.funktion}: {m.vorher}  ->  {m.nachher}")
    if erg.fehlalarme:
        print("Hinweis: Tests mit Fehlalarm (siehe oben) sind unter Last wackelig. Was sie bemerkt haben, ist einzeln nachgerechnet.")
    print(f"\nGespeichert: {ziel}  ({erg.sekunden:.0f} s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
