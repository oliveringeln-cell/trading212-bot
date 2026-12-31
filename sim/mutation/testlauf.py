"""Startet EIN Testskript in einer Kopie des Projekts. Wird von lauf.py als eigener Prozess aufgerufen:

  python sim/mutation/testlauf.py <sekunden> <sekunden auf der Uhr> <test.py> [--zeilen <ausgabe.json> <datei> ...]

- Kein Netz: Verbindungen nach aussen werden abgelehnt, yfinance ist durch eine leere Attrappe ersetzt. Der eigene Rechner
  bleibt erreichbar, manche Tests starten dort einen kleinen Webserver.
- Not-Stopp: Nach <sekunden> Rechenzeit beendet sich der Prozess selbst (ein Mutant kann eine Endlosschleife bauen).
  Rechenzeit statt Uhrzeit: Ist der PC gerade ausgelastet, gilt ein langsamer Test sonst faelschlich als "erwischt".
  Die Grenze auf der Uhr ist viel weiter und faengt nur Tests, die ewig warten, ohne zu rechnen.
- --zeilen: schreibt auf, wie viel Rechenzeit der Test gebraucht und welche Zeilen der genannten Dateien er ausgefuehrt
  hat (sys.monitoring, Python 3.12).

Nutzt nur die Standardbibliothek und laedt nichts aus sim/, damit der Test eine frische Umgebung sieht.
"""
import json
import os
import runpy
import sys
import threading
import types
from time import monotonic, process_time, sleep     # vorab geholt: Manche Tests schalten time.sleep ab


def not_stopp(sekunden: float, uhr: float) -> None:
    """Beendet den Prozess nach <sekunden> Rechenzeit, spaetestens nach <uhr> Sekunden auf der Uhr."""
    ende = monotonic() + uhr
    while process_time() < sekunden and monotonic() < ende:
        sleep(0.1)
    os._exit(99)


def netz_sperren() -> None:
    import socket
    import ssl

    eigener_rechner = ("127.0.0.1", "::1", "localhost")

    def erlaubt(adresse) -> bool:
        return not isinstance(adresse, tuple) or str(adresse[0]) in eigener_rechner

    for name in ("connect", "connect_ex"):
        echt = getattr(socket.socket, name)

        def gesperrt(self, adresse, _echt=echt):
            if erlaubt(adresse):
                return _echt(self, adresse)
            raise OSError("Netz ist im Mutationslauf gesperrt")
        setattr(socket.socket, name, gesperrt)

    def kein_dns(host, *a, _echt=socket.getaddrinfo, **k):
        if (host.decode() if isinstance(host, bytes) else host) in eigener_rechner:
            return _echt(host, *a, **k)
        raise OSError("Netz ist im Mutationslauf gesperrt")
    socket.getaddrinfo = kein_dns

    # httpx laedt je Client alle Zertifikate (0,15 s). Ohne Netz braucht sie niemand.
    ssl.SSLContext.load_verify_locations = lambda *a, **k: None

    attrappe = types.ModuleType("yfinance")

    def kein_yahoo(*a, **k):
        raise RuntimeError("yfinance ist im Mutationslauf gesperrt")
    attrappe.Ticker = attrappe.download = kein_yahoo
    sys.modules["yfinance"] = attrappe


def zeilen_messen(dateien: list) -> dict:
    """Merkt sich je Datei die ausgefuehrten Zeilen. Jede Zeile meldet sich nur einmal, das kostet kaum Zeit."""
    schluessel = {os.path.normcase(os.path.realpath(d)): d for d in dateien}
    zwischen: dict = {}
    treffer: dict = {d: set() for d in dateien}
    mon = sys.monitoring
    mon.use_tool_id(mon.COVERAGE_ID, "mutation")

    def zeile(code, nr):
        f = code.co_filename
        if f not in zwischen:
            zwischen[f] = schluessel.get(os.path.normcase(os.path.realpath(f)))
        d = zwischen[f]
        if d is not None:
            treffer[d].add(nr)
        return mon.DISABLE

    mon.register_callback(mon.COVERAGE_ID, mon.events.LINE, zeile)
    mon.set_events(mon.COVERAGE_ID, mon.events.LINE)
    return treffer


def main() -> None:
    sekunden, uhr, test, rest = float(sys.argv[1]), float(sys.argv[2]), sys.argv[3], sys.argv[4:]
    threading.Thread(target=not_stopp, args=(sekunden, uhr), daemon=True).start()
    netz_sperren()
    treffer = zeilen_messen(rest[2:]) if rest[:1] == ["--zeilen"] else None
    sys.argv = [test]
    sys.path[0] = os.path.dirname(os.path.abspath(test))     # wie bei "python tests/test_x.py"
    try:
        runpy.run_path(test, run_name="__main__")
    finally:
        if treffer is not None:
            sys.monitoring.set_events(sys.monitoring.COVERAGE_ID, 0)
            with open(rest[1], "w", encoding="utf-8") as f:
                json.dump({"rechenzeit": process_time(), "zeilen": {d: sorted(z) for d, z in treffer.items()}}, f)


if __name__ == "__main__":
    main()
