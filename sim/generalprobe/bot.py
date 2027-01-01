"""Startet das echte Programm (run.py) gegen das nachgebaute Trading 212. Ruft nur die Regie auf (__main__.py).

Am Code des Bots wird nichts geändert. Anders ist nur:
  1. die Adresse von Trading 212: der Server auf diesem Rechner (PROBE_BROKER)
  2. jede Verbindung zu einem Rechner mit „trading212“ im Namen ist gesperrt, als zweite Sicherung
     (nur in diesem Prozess: Der Kursabruf läuft in eigenen, die fragen aber nur Yahoo und kennen die Adresse von Trading 212 nicht)
  3. auf Wunsch geht die Uhr des Bots anders (PROBE_VERSATZ in Sekunden), damit die Probe auch abends einen Handelstag spielen kann
  4. keine Popups auf dem Mac, sie sähen aus wie die des echten Bots
  5. endet die Regie, endet auch der Bot (PROBE_LEITUNG)
Der Ordner des Bots ist das aktuelle Verzeichnis."""
import datetime as _dt
import os
import runpy
import socket
import sys
import threading
import time as _zeit
import types


def ende_mit_der_regie(port: int) -> None:
    """Hält eine Verbindung zur Regie offen. Endet die Regie, auch hart (Taskmanager, abgelaufenes Zeitlimit), schließt das Betriebssystem sie.
    Dann hört auch dieses Programm auf. Sonst liefe der Bot allein weiter und hielte den Port besetzt."""
    leitung = socket.create_connection(("127.0.0.1", port), timeout=10)
    leitung.settimeout(None)

    def warte():
        try:
            leitung.recv(1)                                   # Die Regie schickt nie etwas: Es geht erst weiter, wenn sie weg ist
        except OSError:
            pass
        os._exit(3)

    threading.Thread(target=warte, name="regie", daemon=True).start()


def sperre_trading212() -> None:
    echt = socket.getaddrinfo

    def ohne_broker(host, *a, **k):
        if "trading212" in str(host or "").lower():
            raise OSError("Generalprobe: Trading 212 ist gesperrt")
        return echt(host, *a, **k)

    socket.getaddrinfo = ohne_broker


def keine_popups() -> None:
    import app.notifications

    app.notifications.platform = types.SimpleNamespace(system=lambda: "Generalprobe")


def verstelle_uhr(versatz: float, datei: str = "") -> None:
    """Ersetzt in den Modulen des Bots die Uhr. Pausen und Zeitmessungen bleiben echt.
    Steht in der Datei (PROBE_UHR) später eine andere Zahl, gilt ab dann die: So kommt der nächste Tag, ohne dass der Bot neu startet."""
    stand = [versatz]

    def nachsehen():
        while True:
            try:
                with open(datei, encoding="ascii") as f:
                    stand[0] = float(f.read())
            except (OSError, ValueError):                     # die Regie schreibt gerade
                pass
            _zeit.sleep(0.5)

    if datei:
        threading.Thread(target=nachsehen, name="uhr", daemon=True).start()

    class Zeit:
        def __getattr__(self, name):
            return getattr(_zeit, name)

        @staticmethod
        def time():
            return _zeit.time() + stand[0]

    class Datum(_dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return _dt.datetime.fromtimestamp(_zeit.time() + stand[0], tz)

    ersatz = Zeit()
    for name, modul in list(sys.modules.items()):
        if name == "app" or name.startswith("app."):
            for feld, wert in list(vars(modul).items()):
                if wert is _zeit:
                    setattr(modul, feld, ersatz)
                elif wert is _dt.datetime:
                    setattr(modul, feld, Datum)


if __name__ == "__main__":      # Der Kursabruf startet eigene Prozesse, die diese Datei noch einmal laden: Dort soll nichts davon laufen
    ende_mit_der_regie(int(os.environ["PROBE_LEITUNG"]))
    sys.path.insert(0, os.getcwd())
    sperre_trading212()
    import app.config

    adresse = os.environ["PROBE_BROKER"]
    assert adresse.startswith("http://127.0.0.1:"), adresse
    app.config.EnvSettings.t212_base_url = property(lambda self: adresse)
    import app.main             # noqa: F401  Vorher laden, damit die Uhr in allen Teilen ersetzt wird

    keine_popups()
    versatz = float(os.environ.get("PROBE_VERSATZ") or 0.0)
    if versatz:
        verstelle_uhr(versatz, os.environ.get("PROBE_UHR", ""))
    runpy.run_path("run.py", run_name="__main__")
