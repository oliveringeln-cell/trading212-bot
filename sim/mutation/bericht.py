"""Tabellen und Listen aus einem Ergebnis. Alles arbeitet auf der einfachen Liste aus Ergebnis.als_liste()."""
from __future__ import annotations

import json
from collections import Counter, OrderedDict
from pathlib import Path
from typing import Callable

from sim.mutation import ziele as Z
from sim.mutation.lauf import ERWISCHT, GLEICHWERTIG, UEBERLEBT, UNGETESTET

ORDNER = Path("data/mutation")


def kennung(z: dict) -> str:
    """Dieselbe Kennung wie Mutant.kennung, fuer gespeicherte Ergebnisse."""
    return f"{z['datei']}|{z['funktion']}|{z['vorher']}|{z['nachher']}|{z['nr']}"


def zaehle(zeilen: list[dict], schluessel: Callable[[dict], tuple]) -> "OrderedDict[tuple, Counter]":
    aus: OrderedDict = OrderedDict()
    for z in zeilen:
        aus.setdefault(schluessel(z), Counter())[z["status"]] += 1
    return aus


def eingebaut(c: Counter) -> int:
    """Gleichwertige zaehlen nicht mit: Sie aendern nichts, also kann kein Test sie bemerken."""
    return c[ERWISCHT] + c[UEBERLEBT] + c[UNGETESTET]


def prozent(c: Counter) -> float:
    n = eingebaut(c)
    return 100.0 * c[ERWISCHT] / n if n else 100.0


def _tabelle(kopf: list[str], zeilen: list[list], links: int = 1) -> str:
    """Markdown-Tabelle, im Terminal lesbar ausgerichtet. Die ersten `links` Spalten sind Text."""
    texte = [[str(x) for x in z] for z in [kopf] + zeilen]
    breite = [max(len(z[i]) for z in texte) for i in range(len(kopf))]

    def bau(z):
        return "| " + " | ".join(x.ljust(b) if i < links else x.rjust(b) for i, (x, b) in enumerate(zip(z, breite))) + " |"
    strich = "|" + "|".join("-" * (b + 2) if i < links else "-" * (b + 1) + ":" for i, b in enumerate(breite)) + "|"
    return "\n".join([bau(texte[0]), strich] + [bau(z) for z in texte[1:]])


def _spalten(c: Counter) -> list:
    return [eingebaut(c), c[ERWISCHT], c[UEBERLEBT], c[UNGETESTET], f"{prozent(c):.0f} %"]


KOPF = ["eingebaut", "erwischt", "überlebt", "ungetestet", "Quote"]


def ziel(bereich: str) -> int:
    return Z.ZIEL_PROZENT.get(bereich, Z.ZIEL_SONST)


def nach_bereich(zeilen: list[dict]) -> str:
    c = zaehle(zeilen, lambda z: (z["bereich"],))
    aus = [[b, *_spalten(c[(b,)]), f"{ziel(b)} %", "ja" if prozent(c[(b,)]) >= ziel(b) else "NEIN"]
           for b in Z.REIHENFOLGE if (b,) in c]
    aus.append(["gesamt", *_spalten(sum(c.values(), Counter())), "", ""])
    return _tabelle(["Bereich", *KOPF, "Ziel", "erreicht"], aus)


def nach_datei(zeilen: list[dict]) -> str:
    c = zaehle(zeilen, lambda z: (z["datei"],))
    return _tabelle(["Datei", *KOPF], [[d, *_spalten(x)] for (d,), x in c.items()])


def nach_funktion(zeilen: list[dict]) -> str:
    c = zaehle(zeilen, lambda z: (z["datei"], z["funktion"], z["bereich"]))
    return _tabelle(["Datei", "Funktion", "Bereich", *KOPF],
                    [[d.split("/")[-1], f, b, *_spalten(x)] for (d, f, b), x in c.items()], links=3)


def offene(zeilen: list[dict]) -> str:
    """Alle Fehler, die kein Test bemerkt hat, mit der Zeile vorher und nachher."""
    aus, letzte = [], None
    for z in zeilen:
        if z["status"] not in (UEBERLEBT, UNGETESTET):
            continue
        if (z["datei"], z["funktion"]) != letzte:
            letzte = (z["datei"], z["funktion"])
            aus.append(f"\n{z['datei']}  {z['funktion']}  [{z['bereich']}]")
        aus.append(f"  Z.{z['zeile']} {z['art']}, {z['status']}\n    vorher:  {z['vorher']}\n    nachher: {z['nachher']}")
    return "\n".join(aus).strip() or "Keiner. Jeder eingebaute Fehler wurde bemerkt."


def vergleiche(vorher: list[dict], nachher: list[dict], schluessel=("bereich",)) -> str:
    """Quote vorher und nachher. Was nachher als gleichwertig gilt, zaehlt auch vorher nicht mit."""
    egal = {kennung(z) for z in nachher if z["status"] == GLEICHWERTIG}
    a = zaehle([z for z in vorher if kennung(z) not in egal], lambda z: tuple(z[s] for s in schluessel))
    b = zaehle(nachher, lambda z: tuple(z[s] for s in schluessel))
    reihe = [(x,) for x in Z.REIHENFOLGE if (x,) in b] if schluessel == ("bereich",) else list(b)
    zeilen = [[*k, eingebaut(b[k]), f"{prozent(a[k]):.0f} %" if k in a else "-", f"{prozent(b[k]):.0f} %",
               b[k][UEBERLEBT] + b[k][UNGETESTET]] for k in reihe]
    sa, sb = sum(a.values(), Counter()), sum(b.values(), Counter())
    zeilen.append(["gesamt", *[""] * (len(schluessel) - 1), eingebaut(sb), f"{prozent(sa):.0f} %", f"{prozent(sb):.0f} %",
                   sb[UEBERLEBT] + sb[UNGETESTET]])
    return _tabelle([s.capitalize() for s in schluessel] + ["Fehler eingebaut", "vorher erwischt", "nachher erwischt",
                                                            "noch offen"], zeilen, links=len(schluessel))


# ---------------------------------------------------------------------------
def lade(wurzel: Path, name: str) -> list[dict]:
    return json.loads((wurzel / ORDNER / f"{name}.json").read_text(encoding="utf-8"))["mutanten"]


def speichere(wurzel: Path, name: str, zeilen: list[dict], kopf: dict) -> Path:
    ordner = wurzel / ORDNER
    ordner.mkdir(parents=True, exist_ok=True)
    (ordner / f"{name}.json").write_text(json.dumps({**kopf, "mutanten": zeilen}, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
    egal = [z for z in zeilen if z["status"] == GLEICHWERTIG]
    text = [f"# Mutationstests: {name}", "",
            f"Stand {kopf.get('stand', '')}, {kopf.get('wann', '')}, Dauer {kopf.get('sekunden', 0):.0f} s. "
            f"Tests: {', '.join(Path(t).name for t in kopf.get('tests', []))}", "",
            "## Nach Bereich", "", nach_bereich(zeilen), "", "## Nach Datei", "", nach_datei(zeilen), "",
            "## Nach Funktion", "", nach_funktion(zeilen), "",
            "## Nicht bemerkt", "", "```text", offene(zeilen), "```", "",
            f"## Gleichwertig (ausgenommen): {len(egal)}", "", "Begründungen: `sim/mutation/gleichwertig.json`.", ""]
    ziel_md = ordner / f"{name}.md"
    ziel_md.write_text("\n".join(text), encoding="utf-8")
    return ziel_md
