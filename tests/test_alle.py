"""Prueft tests/alle.py selbst: Wie viele Prozesse laufen zugleich, und gilt die Grenze auch fuer Tests, die selbst Prozesse starten?
Start:  python tests/test_alle.py          (aus dem Projektordner, dauert ein paar Sekunden)"""
import ast
import contextlib
import io
import pathlib
import subprocess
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

# ---------------------------------------------------------------- --seit: Wovon haengen die Tests der Taktik-Suche ab?
PROJEKT = alle.WURZEL


def dateien_zu(modul):
    """Dateien im Projekt, die „import modul“ laedt (auch die __init__.py darueber)."""
    teile, gefunden = modul.split("."), set()
    for i in range(1, len(teile) + 1):
        ort = PROJEKT.joinpath(*teile[:i])
        gefunden |= {p for p in (ort.with_suffix(".py"), ort / "__init__.py") if p.is_file()}
    return gefunden | {p for p in (PROJEKT / "tests" / f"{teile[0]}.py",) if p.is_file()}


def geladen(start):
    """Alle Dateien des Projekts, die `start` direkt oder ueber andere Dateien laedt."""
    offen, fertig = {start}, set()
    while offen:
        datei = offen.pop()
        fertig.add(datei)
        for n in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Import):
                module = [a.name for a in n.names]
            elif isinstance(n, ast.ImportFrom):
                oben = ".".join(datei.relative_to(PROJEKT).parts[:-n.level]) if n.level else ""
                modul = ".".join(x for x in (oben, n.module) if x)
                module = [modul, *(f"{modul}.{a.name}" for a in n.names)]
            else:
                continue
            offen |= set().union(*(dateien_zu(m) for m in module)) - fertig
    return fertig


suche = sorted((PROJEKT / "tests").glob(f"{alle.SUCHE}*.py"))
gebraucht = {p.relative_to(PROJEKT).as_posix() for t in suche for p in geladen(t)}
assert len(suche) >= 9 and {"sim/suche/rechner.py", "sim/kerzen/archiv.py"} <= gebraucht, (len(suche), sorted(gebraucht))      # er findet sie wirklich
fehlt = sorted(p for p in gebraucht if not p.startswith(alle.SUCHE_BRAUCHT))
assert not fehlt, f"Diese Dateien fehlen in SUCHE_BRAUCHT (tests/alle.py), die Tests der Taktik-Suche laden sie: {fehlt}"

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

# ---------------------------------------------------------------- --seit in einem kleinen Repo
with tempfile.TemporaryDirectory(prefix="test-alle-", ignore_cleanup_errors=True) as temp:
    alle.WURZEL = pathlib.Path(temp)


    def git(*worte):
        return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false",
                               *worte], cwd=temp, check=True, capture_output=True, text=True).stdout.strip()


    def commit(pfad, text=TEST):
        ziel = alle.WURZEL / pfad
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_text(text, encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", pfad)
        return git("rev-parse", "HEAD")


    def gelaufen(*zeile):
        for p in alle.WURZEL.glob("*.zeit"):
            p.unlink()
        sys.argv, aus = ["alle.py", *zeile], io.StringIO()
        with contextlib.redirect_stdout(aus):
            rot = alle.main()
        return rot, {p.stem for p in alle.WURZEL.glob("*.zeit")}, aus.getvalue()


    git("init", "-q")
    commit("tests/test_a.py")
    commit("tests/test_suche.py")
    vor_suche = commit("tests/test_suche2.py")
    vor_bot = commit("sim/suche/rechner.py", "x = 1")
    commit("app/bot.py", "x = 1")
    assert gelaufen()[:2] == (0, {"test_a", "test_suche", "test_suche2"})                       # ohne --seit laeuft alles
    rot, lief, aus = gelaufen("--seit", vor_bot)
    assert (rot, lief) == (0, {"test_a"}) and "Ausgelassen: 2 Dateien" in aus and "1 von 1 Dateien gruen" in aus, (rot, lief, aus)
    assert gelaufen("--seit", vor_suche)[:2] == (0, {"test_a", "test_suche", "test_suche2"})    # an der Suche hat sich etwas geaendert
    for unbekannt in ("0" * 40, "gibtsnicht"):                                                  # im Zweifel laeuft alles
        assert gelaufen("--seit", unbekannt)[:2] == (0, {"test_a", "test_suche", "test_suche2"}), unbekannt
    assert gelaufen("--seit", vor_bot, "a", "--prozesse", "1")[:2] == (0, {"test_a"})           # zusammen mit den anderen Angaben
print("OK: tests/alle.py haelt die Grenze fuer die Zahl der Prozesse ein und laesst mit --seit nur weg, was nicht betroffen ist")
