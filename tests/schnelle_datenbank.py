"""Hilfe fuer Tests: Das Journal bleibt eine echte SQLite-Datei, nur schneller.

Der Bot oeffnet journal.db fuer jeden Zugriff neu. Auf Windows dauert das so lange, dass ein Testlauf zum groessten Teil darauf wartet.
Hier bleibt die Verbindung nach close() fuer den naechsten Zugriff offen, und niemand wartet auf die Festplatte. Was bis zum close()
nicht gespeichert ist, ist wie sonst auch weg. Jeder Thread hat seine eigene Verbindung.

Benutzen:  import schnelle_datenbank; schnelle_datenbank.einschalten()
Bevor ein Test journal.db selbst anfasst (loeschen, beschaedigen, kopieren):  schnelle_datenbank.schliessen()"""
import atexit
import pathlib
import sqlite3
import sys
import threading
from types import SimpleNamespace

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
from app import journal

_OFFEN: dict = {}                                     # (Datei, Thread) -> Verbindung


class _Verbindung(sqlite3.Connection):
    def close(self):
        if self.in_transaction:
            self.rollback()


def _oeffne(pfad):
    wer = str(pfad), threading.get_ident()
    if wer not in _OFFEN:
        conn = _OFFEN[wer] = sqlite3.connect(pfad, factory=_Verbindung, check_same_thread=False)
        conn.execute("PRAGMA synchronous=OFF")
        conn.execute("PRAGMA journal_mode=WAL")
    return _OFFEN[wer]


def schliessen() -> None:
    """Schliesst alle offenen Verbindungen wirklich. Der naechste Zugriff oeffnet neu."""
    while _OFFEN:
        sqlite3.Connection.close(_OFFEN.popitem()[1])


def einschalten() -> None:
    journal.sqlite3 = SimpleNamespace(connect=_oeffne, Row=sqlite3.Row)
    atexit.register(schliessen)                       # sonst liesse sich der Testordner am Ende nicht loeschen
