"""Prueft tests/alle.py selbst: Wie viele Prozesse laufen zugleich, und gilt die Grenze auch fuer Tests, die selbst Prozesse starten?
Start:  python tests/test_alle.py          (aus dem Projektordner, dauert ein paar Sekunden)"""
import contextlib
import io
import pathlib
import sys
import tempfile

import alle

# ---------------------------------------------------------------- Aufruf
for zeile, umgebung, soll in (([], {}, ([], 0)), (["swing", "etf"], {}, (["swing", "etf"], 0)), (["--prozesse", "3"], {}, ([], 3)),
                              (["etf", "--prozesse", "3", "swing"], {}, (["etf", "swing"], 3)), ([], {"TEST_PROZESSE": "2"}, ([], 2)),
                              (["--prozesse", "5"], {"TEST_PROZESSE": "2"}, ([], 5)), ([], {"TEST_PROZESSE": ""}, ([], 0))):
    assert alle.aufruf(zeile, umgebung) == soll, (zeile, umgebung, alle.aufruf(zeile, umgebung))
for zeile, umgebung in ((["--prozesse"], {}), (["--prozesse", "viele"], {}), (["--prozesse", "0"], {}), ([], {"TEST_PROZESSE": "halb"})):
    try:
        alle.aufruf(zeile, umgebung)
    except SystemExit as exc:
        assert "Zahl ab 1" in str(exc), exc
    else:
        raise AssertionError(f"{zeile} {umgebung}: das ist keine gueltige Grenze")

# ---------------------------------------------------------------- Ein kleines Projekt mit sechs Tests, die nur Beginn und Ende aufschreiben
TEST = """import os, pathlib, sys, time
beginn = time.time()
time.sleep(0.6)
hier = pathlib.Path(__file__)
(hier.parents[1] / (hier.stem + ".zeit")).write_text(f"{beginn} {time.time()} {os.environ.get('TEST_PROZESSE', '-')}")
sys.exit(hier.stem == "test_b")
"""


def durchlauf(*zeile):
    """(Rueckgabewert, Ausgabe, {Datei: (Beginn, Ende, Grenze in der Umgebung)})"""
    with tempfile.TemporaryDirectory(prefix="test-alle-", ignore_cleanup_errors=True) as temp:
        alle.WURZEL = pathlib.Path(temp)
        (alle.WURZEL / "tests").mkdir()
        for name in ("test_a", "test_b", "test_c", "test_d", "test_marktdaten_prozess", "test_zufall"):
            (alle.WURZEL / "tests" / f"{name}.py").write_text(TEST, encoding="utf-8")
        sys.argv, aus = ["alle.py", *zeile], io.StringIO()
        with contextlib.redirect_stdout(aus):
            rot = alle.main()
        zeiten = {p.stem: p.read_text().split() for p in alle.WURZEL.glob("*.zeit")}
        return rot, aus.getvalue(), {n: (float(a), float(b), g) for n, (a, b, g) in zeiten.items()}


def zugleich(zeiten, name):
    """Diese Tests liefen gleichzeitig mit `name`."""
    a, b, _ = zeiten[name]
    return {n for n, (x, y, _) in zeiten.items() if n != name and x < b and a < y}


rot, aus, z = durchlauf("--prozesse", "2")
assert rot == 1 and "5 von 6 Dateien gruen, rot: test_b.py" in aus, (rot, aus)
assert {g for _, _, g in z.values()} == {"2"}, z                               # die Grenze kommt bei jedem Test an, auch bei denen mit eigenen Prozessen
assert all(len(zugleich(z, n)) <= 1 for n in z) and not zugleich(z, "test_zufall") and not zugleich(z, "test_marktdaten_prozess"), z
rot, aus, z = durchlauf()
assert rot == 1 and {g for _, _, g in z.values()} <= {"-", alle.os.environ.get("TEST_PROZESSE")}, (rot, z)
assert not zugleich(z, "test_marktdaten_prozess"), z                           # misst Zeiten, laeuft immer allein
rot, aus, z = durchlauf("marktdaten", "zufall", "--prozesse", "1")
assert rot == 0 and set(z) == {"test_marktdaten_prozess", "test_zufall"} and "2 von 2 Dateien gruen" in aus, (rot, aus)
print("OK: tests/alle.py haelt die Grenze fuer die Zahl der Prozesse ein")
