"""Laesst alle Tests laufen: jede Datei tests/test_*.py in einem eigenen Prozess, mehrere zugleich.

Start (aus dem Projektordner):
    python tests/alle.py                 alle Dateien
    python tests/alle.py swing etf       nur Dateien, deren Name eines der Woerter enthaelt
    python tests/alle.py --prozesse 3    nie mehr als drei Prozesse zugleich (sonst bis zu 8 Dateien). Dauerhaft fuer einen Rechner: Umgebungsvariable
                                         TEST_PROZESSE=3. Jede Datei hat dann 90 statt 30 Minuten Zeit, etwa fuer die Sparkerne eines Macs
    python tests/alle.py --seit COMMIT   laesst die Tests der Taktik-Suche weg, wenn sich seit diesem Commit nichts geaendert hat, wovon sie
                                         abhaengen. Alle anderen laufen immer

Am Ende steht, was rot ist, mit den letzten Zeilen der Ausgabe. Rueckgabewert 0 = alles gruen, sonst die Zahl der roten Dateien.
Dasselbe laeuft auf GitHub bei jedem Pull Request, der mehr als Texte aendert (.github/workflows/tests.yml), dort unter Linux mit den
Versionen des Servers.
"""
import os
import pathlib
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

WURZEL = pathlib.Path(__file__).resolve().parents[1]
ALLEIN = ("test_marktdaten_prozess.py",)        # misst Zeiten, darf nicht unter Last laufen
MEHRERE = ("test_zufall.py",)                   # startet selbst mehrere Prozesse, laeuft bei einer festen Grenze deshalb auch allein
MINUTEN, MINUTEN_MIT_GRENZE = 30, 90            # laenger darf keine Datei brauchen
# Die Tests der Taktik-Suche brauchen ein Drittel der Rechenzeit und haengen nur an diesen Dateien. test_alle.py prueft, dass hier keine fehlt.
SUCHE, SUCHE_BRAUCHT = "test_suche", ("sim/suche/", "sim/kerzen/", "sim/marketdata.py", "sim/__init__.py", "tests/test_suche", "tests/alle.py",
                                      "requirements.txt", ".github/workflows/tests.yml", "gemeinsam/wissen/suchprotokoll.csv")


def lauf(datei: pathlib.Path, grenze: int = 0) -> tuple[str, bool, float, str]:
    """grenze: so viele Prozesse darf die Datei selbst starten, 0 = keine Vorgabe"""
    beginn, minuten = time.time(), MINUTEN_MIT_GRENZE if grenze else MINUTEN
    # Jede Datei bekommt einen eigenen Temp-Ordner, der danach verschwindet. Sonst bleiben nach jedem Durchgang hunderte Wegwerf-Ordner liegen.
    # Ein Rechenkern je Prozess reicht: Ohne die Grenze reserviert numpy in jedem Prozess Speicher fuer alle Kerne.
    with tempfile.TemporaryDirectory(prefix="bot-tests-", ignore_cleanup_errors=True) as temp:
        umgebung = {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", **os.environ, "PYTHONIOENCODING": "utf-8",
                    **{name: temp for name in ("BOT_TEST_TEMP", "TEMP", "TMP", "TMPDIR")}, **({"TEST_PROZESSE": str(grenze)} if grenze else {})}
        try:
            r = subprocess.run([sys.executable, str(datei)], cwd=WURZEL, env=umgebung, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace", timeout=minuten * 60)
            gut, ausgabe = r.returncode == 0, r.stdout
        except subprocess.TimeoutExpired as exc:
            gut, ausgabe = False, f"{exc.stdout or ''}\nnach {minuten} Minuten abgebrochen"
    return datei.name, gut, time.time() - beginn, ausgabe


def aufruf(argv: list[str], umgebung) -> tuple[list[str], int]:
    """(Woerter fuer die Dateinamen, feste Grenze fuer die Zahl der Prozesse, 0 = keine). Was in der Zeile steht, gilt vor der Umgebungsvariable."""
    woerter, grenze = list(argv), umgebung.get("TEST_PROZESSE") or None
    if "--prozesse" in woerter:
        i = woerter.index("--prozesse")
        grenze = woerter[i + 1] if i + 1 < len(woerter) else ""
        del woerter[i:i + 2]
    if grenze is not None and (not grenze.isdigit() or int(grenze) < 1):
        raise SystemExit("Hinter --prozesse (oder in TEST_PROZESSE) muss eine Zahl ab 1 stehen.")
    return woerter, int(grenze or 0)


def suche_betroffen(seit: str) -> bool:
    """Hat sich seit diesem Commit etwas geaendert, wovon die Tests der Taktik-Suche abhaengen? Im Zweifel ja."""
    r = subprocess.run(["git", "diff", "--name-only", seit, "HEAD", "--"], cwd=WURZEL, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode != 0 or any(zeile.startswith(SUCHE_BRAUCHT) for zeile in r.stdout.splitlines())


def main() -> int:
    zeile = sys.argv[1:]
    seit = zeile.pop(zeile.index("--seit") + 1) if "--seit" in zeile[:-1] else ""
    woerter, grenze = aufruf([w for w in zeile if w != "--seit"], os.environ)
    dateien = [d for d in sorted((WURZEL / "tests").glob("test_*.py")) if not woerter or any(w in d.name for w in woerter)]
    if seit and not suche_betroffen(seit):
        weg = [d for d in dateien if d.name.startswith(SUCHE)]
        dateien = [d for d in dateien if d not in weg]
        print(f"Ausgelassen: {len(weg)} Dateien der Taktik-Suche, seit {seit[:7]} hat sich dort nichts geaendert", flush=True)
    if not dateien:
        print(f"Keine Testdatei passt zu: {' '.join(woerter)}")
        return 1
    fuer_sich = ALLEIN + (MEHRERE if grenze else ())
    zusammen, allein = [d for d in dateien if d.name not in fuer_sich], [d for d in dateien if d.name in fuer_sich]
    rot = []

    def zeige(ergebnis):
        name, gut, dauer, ausgabe = ergebnis
        print(f"{'gruen' if gut else 'ROT  '} {name} ({dauer:.0f} s)", flush=True)
        if not gut:
            rot.append(name)
            print("      " + "\n      ".join(ausgabe.strip().splitlines()[-25:]), flush=True)

    with ThreadPoolExecutor(max_workers=grenze or max(2, min(8, os.cpu_count() or 2))) as pool:
        for ergebnis in pool.map(lambda d: lauf(d, grenze), zusammen):
            zeige(ergebnis)
    for d in allein:
        zeige(lauf(d, grenze))
    print(f"{len(dateien) - len(rot)} von {len(dateien)} Dateien gruen" + (f", rot: {', '.join(rot)}" if rot else ""))
    return len(rot)


if __name__ == "__main__":
    raise SystemExit(main())
