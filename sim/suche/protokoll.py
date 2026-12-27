"""Rohliste: jede auf echten Daten gerechnete Variante wird aufgeschrieben und gezählt.

Ablage: data/suche/<familie>/ (nicht im Repo, Pfad über die Umgebungsvariable SUCHE_DIR änderbar)
  varianten.csv   eine Zeile je gerechneter Variante, wird nur verlängert
  *.json          Ergebnisse der Schritte suche, pruefen, zufall (zufall_teil = Zwischenstand eines laufenden Vergleichs)
Zum Zählen gilt: verschiedene Varianten über alle Läufe. Wer dieselbe Suche zweimal startet, zählt sie nicht doppelt.
"""
from __future__ import annotations

import csv
import json
import os
from datetime import datetime
from pathlib import Path

from sim.suche.bausteine import schluessel

KOPF = ["zeit", "schritt", "taktik", "wert_lernen", "wert_bis_2020"]


def ordner(familie: str) -> Path:
    p = Path(os.environ.get("SUCHE_DIR") or Path(__file__).resolve().parents[2] / "data" / "suche") / familie
    p.mkdir(parents=True, exist_ok=True)
    return p


def aufschreiben(familie: str, schritt: str, taktiken: list[dict], lernen=None, alle=None) -> None:
    p = ordner(familie) / "varianten.csv"
    neu = not p.exists()
    zeit = datetime.now().isoformat(timespec="seconds")
    with p.open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        if neu:
            w.writerow(KOPF)
        for i, t in enumerate(taktiken):
            w.writerow([zeit, schritt, schluessel(t), "" if lernen is None else f"{lernen[i]:.4f}", "" if alle is None else f"{alle[i]:.4f}"])


def zaehle(familie: str) -> int:
    """Zahl der verschiedenen Varianten, die in dieser Familie je gerechnet wurden."""
    p = ordner(familie) / "varianten.csv"
    if not p.exists():
        return 0
    with p.open(encoding="utf-8", newline="") as f:
        return len({z["taktik"] for z in csv.DictReader(f, delimiter=";")})


def speichere(familie: str, name: str, d) -> Path:
    """Erst daneben schreiben, dann umbenennen: Ein Absturz beim Schreiben macht die alte Datei nicht kaputt."""
    p = ordner(familie) / f"{name}.json"
    neu = p.with_suffix(".neu")
    neu.write_text(json.dumps(d, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    os.replace(neu, p)
    return p


def lade(familie: str, name: str):
    p = ordner(familie) / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
