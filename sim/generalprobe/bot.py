"""Startet das echte Programm (run.py) gegen das nachgebaute Trading 212. Ruft nur die Regie auf (__main__.py).

Am Code des Bots wird nichts geändert. Anders ist nur:
  1. die Adresse von Trading 212: der Server auf diesem Rechner (PROBE_BROKER)
  2. jede Verbindung zu einem Rechner mit „trading212“ im Namen ist gesperrt, als zweite Sicherung
  3. auf Wunsch geht die Uhr des Bots anders (PROBE_VERSATZ in Sekunden), damit die Probe auch abends einen Handelstag spielen kann
Der Ordner des Bots ist das aktuelle Verzeichnis."""
import datetime as _dt
import os
import runpy
import socket
import sys
import time as _zeit


def sperre_trading212() -> None:
    echt = socket.getaddrinfo

    def ohne_broker(host, *a, **k):
        if "trading212" in str(host or "").lower():
            raise OSError("Generalprobe: Trading 212 ist gesperrt")
        return echt(host, *a, **k)

    socket.getaddrinfo = ohne_broker


def verstelle_uhr(versatz: float) -> None:
    """Ersetzt in den Modulen des Bots die Uhr. Pausen und Zeitmessungen bleiben echt."""
    class Zeit:
        def __getattr__(self, name):
            return getattr(_zeit, name)

        @staticmethod
        def time():
            return _zeit.time() + versatz

    class Datum(_dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return _dt.datetime.fromtimestamp(_zeit.time() + versatz, tz)

    ersatz = Zeit()
    for name, modul in list(sys.modules.items()):
        if name == "app" or name.startswith("app."):
            for feld, wert in list(vars(modul).items()):
                if wert is _zeit:
                    setattr(modul, feld, ersatz)
                elif wert is _dt.datetime:
                    setattr(modul, feld, Datum)


if __name__ == "__main__":      # Der Kursabruf startet eigene Prozesse, die diese Datei noch einmal laden: Dort soll nichts davon laufen
    sys.path.insert(0, os.getcwd())
    sperre_trading212()
    import app.config

    adresse = os.environ["PROBE_BROKER"]
    assert adresse.startswith("http://127.0.0.1:"), adresse
    app.config.EnvSettings.t212_base_url = property(lambda self: adresse)
    import app.main             # noqa: F401  Vorher laden, damit die Uhr in allen Teilen ersetzt wird

    versatz = float(os.environ.get("PROBE_VERSATZ") or 0.0)
    if versatz:
        verstelle_uhr(versatz)
    runpy.run_path("run.py", run_name="__main__")
