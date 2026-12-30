"""Laesst alle Tests laufen: jede Datei tests/test_*.py in einem eigenen Prozess, mehrere zugleich.

Start (aus dem Projektordner):
    python tests/alle.py                 alle Dateien
    python tests/alle.py swing etf       nur Dateien, deren Name eines der Woerter enthaelt
    python tests/alle.py --prozesse 3    hoechstens drei zugleich (sonst bis zu 8). Dauerhaft fuer einen Rechner: Umgebungsvariable TEST_PROZESSE=3

Am Ende steht, was rot ist, mit den letzten Zeilen der Ausgabe. Rueckgabewert 0 = alles gruen, sonst die Zahl der roten Dateien.
Dasselbe laeuft auf GitHub bei jedem Pull Request (.github/workflows/tests.yml), dort unter Linux mit den Versionen des Servers.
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
MINUTEN = 30                                    # laenger darf keine Datei brauchen


def lauf(datei: pathlib.Path) -> tuple[str, bool, float, str]:
    beginn = time.time()
    # Jede Datei bekommt einen eigenen Temp-Ordner, der danach verschwindet. Sonst bleiben nach jedem Durchgang hunderte Wegwerf-Ordner liegen.
    # Ein Rechenkern je Prozess reicht: Ohne die Grenze reserviert numpy in jedem Prozess Speicher fuer alle Kerne.
    with tempfile.TemporaryDirectory(prefix="bot-tests-", ignore_cleanup_errors=True) as temp:
        umgebung = {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", **os.environ, "PYTHONIOENCODING": "utf-8",
                    **{name: temp for name in ("BOT_TEST_TEMP", "TEMP", "TMP", "TMPDIR")}}
        try:
            r = subprocess.run([sys.executable, str(datei)], cwd=WURZEL, env=umgebung, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace", timeout=MINUTEN * 60)
            gut, ausgabe = r.returncode == 0, r.stdout
        except subprocess.TimeoutExpired as exc:
            gut, ausgabe = False, f"{exc.stdout or ''}\nnach {MINUTEN} Minuten abgebrochen"
    return datei.name, gut, time.time() - beginn, ausgabe


def aufruf(argv: list[str], umgebung) -> tuple[list[str], int]:
    """(Woerter fuer die Dateinamen, wie viele Dateien zugleich). Was in der Zeile steht, gilt vor der Umgebungsvariable."""
    woerter, zugleich = list(argv), umgebung.get("TEST_PROZESSE") or max(2, min(8, os.cpu_count() or 2))
    if "--prozesse" in woerter:
        i = woerter.index("--prozesse")
        zugleich = woerter[i + 1] if i + 1 < len(woerter) else ""
        del woerter[i:i + 2]
    if not str(zugleich).isdigit() or int(zugleich) < 1:
        raise SystemExit("Hinter --prozesse (oder in TEST_PROZESSE) muss eine Zahl ab 1 stehen.")
    return woerter, int(zugleich)


def main() -> int:
    woerter, zugleich = aufruf(sys.argv[1:], os.environ)
    dateien = [d for d in sorted((WURZEL / "tests").glob("test_*.py")) if not woerter or any(w in d.name for w in woerter)]
    if not dateien:
        print(f"Keine Testdatei passt zu: {' '.join(woerter)}")
        return 1
    zusammen, allein = [d for d in dateien if d.name not in ALLEIN], [d for d in dateien if d.name in ALLEIN]
    rot = []

    def zeige(ergebnis):
        name, gut, dauer, ausgabe = ergebnis
        print(f"{'gruen' if gut else 'ROT  '} {name} ({dauer:.0f} s)", flush=True)
        if not gut:
            rot.append(name)
            print("      " + "\n      ".join(ausgabe.strip().splitlines()[-25:]), flush=True)

    with ThreadPoolExecutor(max_workers=zugleich) as pool:
        for ergebnis in pool.map(lauf, zusammen):
            zeige(ergebnis)
    for d in allein:
        zeige(lauf(d))
    print(f"{len(dateien) - len(rot)} von {len(dateien)} Dateien gruen" + (f", rot: {', '.join(rot)}" if rot else ""))
    return len(rot)


if __name__ == "__main__":
    raise SystemExit(main())
