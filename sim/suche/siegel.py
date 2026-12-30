"""Siegel: Kurse ab 2021-01-01 gibt es je Familie genau einmal, und nur für einen vorher festgeschriebenen Kandidaten.

Ablauf
  1. `festschreiben`  schreibt sim/suche/siegel/<familie>.json mit der Taktik, der Zahl der Varianten, den Gates auf
                      „Prüfen“ und dem p-Wert. Verweigert, wenn Gates oder Zufallsvergleich nicht bestanden sind.
  2. Datei committen  (ohne Commit geht es nicht weiter, so ist der Zeitpunkt für jeden nachprüfbar).
  3. `oeffnen`        vermerkt zuerst das Öffnen, rechnet dann ein einziges Mal und schreibt das Ergebnis dazu.
Ein zweites Öffnen wird verweigert, auch nach einem Absturz mitten im Lauf. Dann muss ein Mensch entscheiden.
"""
from __future__ import annotations

import json
import subprocess
from datetime import datetime
from pathlib import Path

from sim.suche.bausteine import kurz, schluessel

ORDNER = Path(__file__).resolve().parent / "siegel"
_AUSGESTELLT: set[int] = set()


class SiegelFehler(RuntimeError):
    pass


class Schluessel:
    """Gilt nur in dem Lauf, in dem `oeffnen` ihn ausgestellt hat."""

    def __init__(self, familie: str):
        self.familie = familie


def pruefe_schluessel(s) -> None:
    if not isinstance(s, Schluessel) or id(s) not in _AUSGESTELLT:
        raise SiegelFehler("Kurse ab 2021 sind versiegelt. Einziger Weg: python -m sim.suche siegel öffnen <familie>")


def offen() -> bool:
    """Läuft gerade die eine erlaubte Rechnung? Für Daten, die nicht über daten.reihen kommen (Frühwarner)."""
    return bool(_AUSGESTELLT)


def pfad(familie: str) -> Path:
    return ORDNER / f"{familie}.json"


def lies(familie: str) -> dict | None:
    p = pfad(familie)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _schreibe(familie: str, d: dict) -> Path:
    p = pfad(familie)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def festschreiben(familie: str, taktik: dict, beleg: dict) -> Path:
    """beleg braucht: varianten, gates_bestanden (bool), p (float), p_grenze (float), zufall_bestanden (bool). Alles andere wird mitgeschrieben.
    zufall_bestanden sperrt auch dann, wenn p allein gut aussieht (z. B. weil die Zusatzprobe fehlt oder nicht reicht). Fehlt die Angabe, gilt nein."""
    if lies(familie):
        raise SiegelFehler(f"{familie}: Es gibt schon einen festgeschriebenen Kandidaten ({pfad(familie)}). Ändern ist nicht erlaubt.")
    if not beleg.get("gates_bestanden"):
        raise SiegelFehler(f"{familie}: Gates auf „Prüfen“ nicht bestanden, das Siegel bleibt zu.")
    if not beleg.get("p", 1.0) <= beleg.get("p_grenze", 0.05) or not beleg.get("zufall_bestanden"):
        raise SiegelFehler(f"{familie}: Zufallsvergleich nicht bestanden (p = {beleg.get('p')}, Zusatzprobe {beleg.get('p_zusatzprobe')}), das Siegel bleibt zu.")
    return _schreibe(familie, dict(familie=familie, taktik=taktik, kurz=kurz(taktik), schluessel=schluessel(taktik),
                                   festgeschrieben=datetime.now().isoformat(timespec="seconds"), beleg=beleg,
                                   geoeffnet=None, ergebnis=None))


def _committet(p: Path) -> bool:
    """Datei ist im Git und seit dem Commit unverändert."""
    def git(*a):
        return subprocess.run(["git", *a, "--", p.name], cwd=p.parent, capture_output=True, text=True)
    return git("ls-files", "--error-unmatch").returncode == 0 and git("status", "--porcelain").stdout.strip() == ""


def oeffnen(familie: str, rechne, git_pruefen: bool = True) -> dict:
    """rechne(taktik, schluessel) -> Ergebnis (dict, als JSON speicherbar). Läuft genau einmal je Familie."""
    d = lies(familie)
    if not d:
        raise SiegelFehler(f"{familie}: kein festgeschriebener Kandidat. Erst: python -m sim.suche siegel festschreiben {familie}")
    if d["geoeffnet"]:
        raise SiegelFehler(f"{familie}: Siegel schon geöffnet am {d['geoeffnet']}. Ein zweiter Blick ist nicht erlaubt.")
    if schluessel(d["taktik"]) != d["schluessel"]:
        raise SiegelFehler(f"{familie}: Die Taktik in der Datei wurde nach dem Festschreiben geändert.")
    if git_pruefen and not _committet(pfad(familie)):
        raise SiegelFehler(f"{familie}: {pfad(familie).name} ist noch nicht committet. Erst committen, dann öffnen.")
    d["geoeffnet"] = datetime.now().isoformat(timespec="seconds")
    _schreibe(familie, d)
    from sim.suche.bausteine import aus_json
    s = Schluessel(familie)
    _AUSGESTELLT.add(id(s))
    try:
        d["ergebnis"] = rechne(aus_json(d["taktik"]), s)
    finally:
        _AUSGESTELLT.discard(id(s))
        _schreibe(familie, d)
    return d
