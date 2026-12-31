"""Übungslauf im Zeitraffer über viele alte Zeiträume.

  python -m sim.zeitraffer laeufe --datei ERGEBNIS.jsonl [--plan echt,halten] [--kaputt NAME,NAME] [--jedes 1] [--ab JJJJ-MM-TT] [--prozesse 3]
  python -m sim.zeitraffer bericht --datei ERGEBNIS.jsonl
  python -m sim.zeitraffer einer 2022-05-09 [--plan halten] [--kaputt NAME] [--ordner WOHIN]

laeufe   spielt jeden Plan auf jedem Fenster (alle Wochen seit 2011 mit lückenlosen Kursen) und schreibt je Lauf eine Zeile in die Datei. Steht ein
         Lauf dort schon, wird er übersprungen: Nach einem Abbruch einfach denselben Befehl noch einmal.
         --jedes 5 nimmt nur jedes fünfte Fenster, --nur-null nur die, in denen die echte Taktik am ersten Tag 0 % will.
         --kaputt baut dem Bot einen Fehler ein (Liste in kaputt.py), „alle“ nimmt jeden einmal.
bericht  zählt aus: wie oft SAUBER, welcher Punkt der Messlatte war es, was war nur zwischendurch verletzt. Und welche eingebauten Fehler das
         Zeugnis fand.
einer    ein einzelner Lauf mit allen Einzelheiten. Der Ordner mit Journal, Meldungen und Zeugnis bleibt liegen.

Gelesen wird nur das Kursarchiv (siehe gemeinsam/wissen/replay.md). Kein Netz, keine Schlüssel. Wozu: gemeinsam/wissen/uebungslauf.md"""
from __future__ import annotations

import argparse
import dataclasses
import functools
import json
import multiprocessing as mp
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from sim.replay.lauf import niedrige_prioritaet
from sim.zeitraffer import fenster, kaputt
from sim.zeitraffer.lauf import Auftrag, arbeite, spiele


def _kennung(auftrag: dict) -> str:
    return json.dumps({**auftrag, "tage": auftrag["tage"][1]}, sort_keys=True)


def lesen(datei: Path) -> list[dict]:
    return [json.loads(z) for z in datei.read_text(encoding="utf-8").splitlines()] if datei.exists() else []


def laeufe(auftraege: list[Auftrag], datei: Path, prozesse: int) -> None:
    fertig = {_kennung(e["auftrag"]) for e in lesen(datei) if "fehler" not in e}
    offen = [a for a in auftraege if _kennung(dataclasses.asdict(a)) not in fertig]
    print(f"{len(auftraege)} Läufe, {len(auftraege) - len(offen)} davon schon fertig", flush=True)
    datei.parent.mkdir(parents=True, exist_ok=True)
    niedrige_prioritaet()
    t0, zaehler = time.time(), Counter()
    with tempfile.TemporaryDirectory(prefix="zeitraffer-") as ordner, mp.get_context("spawn").Pool(prozesse, maxtasksperchild=60) as pool, \
            open(datei, "a", encoding="utf-8", newline="\n") as f:
        for nr, e in enumerate(pool.imap_unordered(functools.partial(arbeite, ordner=ordner), offen), 1):
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
            f.flush()
            zaehler[e.get("urteil") or "FEHLER"] += 1
            if nr % 25 == 0 or nr == len(offen):
                print(f"{nr} von {len(offen)} nach {(time.time() - t0) / 60:.0f} min: {dict(zaehler)}", flush=True)


def bericht(alle: list[dict]) -> str:
    """Eine Tabelle je Plan, danach eine Zeile je eingebautem Fehler."""
    gruppen, aus = defaultdict(list), []
    for e in alle:
        gruppen[(e["auftrag"]["kaputt"], e["auftrag"]["plan"])].append(e)
    for (fehler, plan), es in sorted(gruppen.items()):
        if fehler:
            continue
        gut = [e for e in es if "fehler" not in e]
        aus += ["", f"## Plan „{plan}“, Bot wie er ist: {len(gut)} Läufe" + (f", {len(es) - len(gut)} abgebrochen" if len(gut) < len(es) else "")]
        for name, teil in (("alle", gut), ("Ziel am ersten Tag 0 %", [e for e in gut if e["tage"] and e["tage"][0]["ziel_zweite_rechnung_pct"] == 0]),
                           ("Ziel am ersten Tag über 0 %", [e for e in gut if e["tage"] and e["tage"][0]["ziel_zweite_rechnung_pct"] > 0])):
            if teil:
                acht = sum(len(e["orders"]) >= 8 for e in teil)
                aus.append(f"- {name}: {len(teil)}. {_zaehle(e['urteil'] for e in teil)}. Mindestens acht Orders: {acht}")
        for was in ("verletzt", "noch offen"):
            aus.append(f"- Am Ende {was}: " + _zaehle(p[0] for e in gut for p in e["punkte"] if p[1] == was))
        zwischendurch = Counter((nr, p) for e in gut for nr, (_, _, v) in enumerate(e["abende"], 1) for p in v if p not in e["verletzt"])
        aus.append("- Nur zwischendurch verletzt: " + (", ".join(f"{p} am Abend von Tag {nr}: {n}" for (nr, p), n in sorted(zwischendurch.items())) or "nichts"))
        aus.append("- Der Prüfer des Replays fand am Bot: " + _zaehle(v.split()[2].rstrip(":") for e in gut for v in e["pruefer"]))
    if any(fehler for fehler, _ in gruppen):
        aus += ["", "## Kaputte Bots", "| eingebauter Fehler | Plan | Läufe | wirkte in | davon NICHT SAUBER | NOCH OFFEN | SAUBER | verletzt war |",
                "|---|---|---|---|---|---|---|---|"]
    for (fehler, plan), es in sorted(gruppen.items()):
        if fehler:
            wirkte = [e for e in es if e.get("gewirkt")]
            urteile = Counter(e["urteil"] for e in wirkte)
            aus.append(f"| {fehler} | {plan} | {len(es)} | {len(wirkte)} | {urteile['NICHT SAUBER']} | {urteile['NOCH OFFEN']} | {urteile['SAUBER']} | "
                       f"{_zaehle(p for e in wirkte for p in e['verletzt'])} |")
    return "\n".join(aus)


def _zaehle(namen) -> str:
    return ", ".join(f"{name} {n}" for name, n in Counter(namen).most_common()) or "nichts"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m sim.zeitraffer", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("befehl", choices=["laeufe", "bericht", "einer"])
    p.add_argument("tag", nargs="?", type=date.fromisoformat, help="bei einer: der erste Handelstag")
    p.add_argument("--datei", type=Path)
    p.add_argument("--plan")
    p.add_argument("--kaputt", default="")
    p.add_argument("--ab", type=date.fromisoformat, default=date(fenster.ERSTES_JAHR, 1, 1))
    p.add_argument("--bis", type=date.fromisoformat, default=date.today() - timedelta(days=1))
    p.add_argument("--jedes", type=int, default=1)
    p.add_argument("--nur-null", action="store_true")
    p.add_argument("--spanne", type=float, default=Auftrag.spanne_bp)
    p.add_argument("--rutscher", type=float, default=Auftrag.rutscher_bp)
    p.add_argument("--mensch-sucht", action="store_true")
    p.add_argument("--prozesse", type=int, default=3)
    p.add_argument("--ordner", type=Path, default=Path(tempfile.gettempdir()))
    a = p.parse_args(argv)
    if a.befehl == "bericht":
        print(bericht(lesen(a.datei)))
        return 0
    fehler = list(kaputt.FEHLER) if a.kaputt == "alle" else a.kaputt.split(",")
    if fremd := set(fehler) - {"", *kaputt.FEHLER}:
        raise SystemExit(f"Diesen eingebauten Fehler gibt es nicht: {', '.join(fremd)}. Es gibt: {', '.join(kaputt.FEHLER)}")
    alle = [dict(f, nr=nr) for nr, f in enumerate(fenster.alle(a.bis))]
    mehr = dict(spanne_bp=a.spanne, rutscher_bp=a.rutscher, mensch_sucht=a.mensch_sucht)
    if a.befehl == "einer":
        f = next(f for f in alle if f["tage"][1] >= str(a.tag))
        e = spiele(Auftrag(tuple(f["tage"]), a.plan or "echt", fehler[0], startwert=f["nr"], **mehr), a.ordner, behalten=True)
        print(json.dumps({k: v for k, v in e.items() if k not in ("punkte", "tage", "orders")}, ensure_ascii=False, indent=1))
        print("\n".join(f"{name}: {ergebnis}. {zahl}" for name, ergebnis, zahl in e["punkte"]))
        return 0
    auswahl = [f for f in alle if f["tage"][1] >= str(a.ab) and (f["ziel"] == 0 or not a.nur_null)][::a.jedes]
    laeufe([Auftrag(tuple(f["tage"]), plan, k, startwert=f["nr"], **mehr) for f in auswahl for k in fehler for plan in (a.plan or "echt,halten").split(",")],
           a.datei, a.prozesse)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
