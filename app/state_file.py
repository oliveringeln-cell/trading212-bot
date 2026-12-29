"""
Kleine Merk-Dateien in data/ (Not-Aus, Broker-Stops, Sperren) sicher lesen und schreiben.

Schreiben ist unteilbar: Der neue Inhalt geht erst komplett in eine temporaere Datei und ersetzt dann in EINEM
Schritt die alte (os.replace). Stirbt der Bot mittendrin, liegt noch die vorige Fassung da, nie eine halbe.
Die vorige lesbare Fassung bleibt zusaetzlich als <name>.bak daneben liegen.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

logger = logging.getLogger("state_file")

OK, FEHLT, KAPUTT = "ok", "fehlt", "kaputt"
SCHLOSS = threading.Lock()      # Bot-Thread und Kill-Switch schreiben dieselben Dateien. Die .tmp-Datei darf immer nur einer benutzen


def _keine_zahl(text: str):
    raise ValueError(f"{text} ist hier kein gueltiger Wert")     # NaN/Infinity wuerden jeden Vergleich aushebeln


def lesen(path: Path) -> tuple[str, dict]:
    """(OK, Inhalt), (FEHLT, {}) oder (KAPUTT, {}).
    KAPUTT = die Datei ist da, aber leer, halb geschrieben, nicht lesbar oder kein JSON-Objekt. Das ist etwas anderes
    als FEHLT: Wer beides gleich behandelt, vergisst eine Sperre."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"), parse_constant=_keine_zahl)
    except FileNotFoundError:
        return FEHLT, {}
    except Exception as exc:
        logger.warning("%s ist nicht lesbar: %s", Path(path).name, exc)
        return KAPUTT, {}
    return (OK, data) if isinstance(data, dict) else (KAPUTT, {})


def sicherung(path: Path) -> Path:
    """Pfad der vorigen Fassung."""
    return Path(path).with_name(Path(path).name + ".bak")


def schreiben(path: Path, data: dict, mit_sicherung: bool = True) -> None:
    """Schreibt `data` unteilbar. Wirft bei Fehlern (Datentraeger voll, keine Rechte): Der Aufrufer entscheidet,
    was dann gilt."""
    path = Path(path)
    with SCHLOSS:
        if mit_sicherung and lesen(path)[0] == OK:      # nur eine lesbare Fassung wird zur Sicherung
            try:
                _ersetzen(sicherung(path), path.read_text(encoding="utf-8-sig"))
            except OSError:
                logger.warning("Sicherung von %s nicht schreibbar.", path.name, exc_info=True)
        _ersetzen(path, json.dumps(data, ensure_ascii=False, indent=1, default=float))      # default: Zahlen aus numpy


def loeschen(path: Path) -> None:
    """Entfernt eine Merk-Datei (z. B. eine geloeste Sperre). Gibt es sie nicht, ist das in Ordnung."""
    _mit_geduld(lambda: Path(path).unlink(missing_ok=True))


class Merkzettel(dict):
    """{Name: Eintrag}, jede Aenderung steht sofort auch in der Datei. So weiss der Bot nach einem Neustart noch davon.
    felder: {Feld: erlaubte Typen}. Eintraege, die nicht dazu passen, gelten nicht, eine unlesbare Datei heisst: leer anfangen.
    Ein Schreibfehler haelt nichts auf, dann gilt nur der Stand im Speicher."""

    def __init__(self, path: Path, felder: dict[str, tuple]):
        self.path = Path(path)
        super().__init__({name: eintrag for name, eintrag in lesen(self.path)[1].items()
                          if isinstance(eintrag, dict) and all(isinstance(eintrag.get(feld), typen) for feld, typen in felder.items())})

    def __setitem__(self, name: str, eintrag: dict) -> None:
        super().__setitem__(name, eintrag)
        self._speichern()

    def pop(self, name: str, sonst=None):
        if name not in self:
            return sonst
        eintrag = super().pop(name)
        self._speichern()
        return eintrag

    def _speichern(self) -> None:
        try:
            schreiben(self.path, dict(self), mit_sicherung=False)
        except Exception:
            logger.warning("%s nicht schreibbar.", self.path.name, exc_info=True)


def _ersetzen(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())                        # erst wirklich auf der Platte, dann umbenennen
    _mit_geduld(lambda: os.replace(tmp, path))


def _mit_geduld(aktion) -> None:
    for versuch in range(5):
        try:
            aktion()
            return
        except PermissionError:                     # Windows: Virenscanner oder Editor haelt die Datei kurz offen
            if versuch == 4:
                raise
            time.sleep(0.1)
