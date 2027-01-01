"""Tests: das Mutationstest-Werkzeug sim/mutation/ an einem Mini-Projekt im Temp-Ordner. Kein Netz, kein Konto.
Start:  python tests/test_mutation.py   (aus dem Projektordner, venv aktiv, rund 10 Sekunden)

Mutationstest: auslassen   (dieser Text sagt dem Werkzeug, dass es diesen Test nicht selbst mitlaufen laesst)"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))

import sim.mutation.__main__ as befehl
from sim.mutation import bericht, lauf
from sim.mutation.mutanten import baue
from sim.mutation.ziele import ZIELE

# ================================================================ Mini-Projekt
RECHNER = '''import logging
logger = logging.getLogger("x")


def rabatt(menge, settings):
    """Ab 10 Stueck gibt es Rabatt (1 bis 5 Euro)."""
    if menge >= 10:
        logger.info("Rabatt fuer %d Stueck", menge + 0)
        return settings.get("rabatt", 5) * menge
    return 0


def obergrenze(x):
    return min(x, 100)


def nie_getestet(x):
    return x + 1


def runter(n):
    while n > 0:
        n -= 1
    return n


def doppelt(a, b):
    if a < 0:
        return 0
    if b < 0:
        return 0
    return a + b
'''
STARK = '''import sys, os
sys.path.insert(0, os.getcwd())
from app.rechner import rabatt
assert [rabatt(m, {"rabatt": 5}) for m in (9, 10, 11)] == [0, 50, 55]
'''
SCHWACH = '''import sys, os
sys.path.insert(0, os.getcwd())
from app.rechner import obergrenze, runter
assert obergrenze(5) == 5            # die Grenze selbst prueft niemand
assert runter(3) == 0
'''
UMGEBUNG = '''import os, socket, tempfile
voll = os.path.realpath               # auf dem Mac ist /var ein Verweis auf /private/var
assert voll(tempfile.mkdtemp()).startswith(voll(os.getcwd()) + "-temp"), "Temp-Dateien der Tests bleiben neben der Kopie und verschwinden mit ihr"
assert not os.path.exists(".env") and not os.path.exists("settings.local.json") and "T212_API_KEY" not in os.environ
try:
    socket.create_connection(("192.0.2.1", 80), 1)
except OSError as e:
    assert "gesperrt" in str(e), e
else:
    raise SystemExit("Netz ist offen")
'''
ZWEIFEL = '''import sys, os
sys.path.insert(0, os.getcwd())
from app.rechner import nie_getestet
richtig = nie_getestet(3) == 4
with open("mal", "a+") as f:            # der wievielte Lauf in dieser Kopie? 1 = Grundlauf
    f.write("x")
    f.seek(0)
    mal = len(f.read())
'''
TEMP = tempfile.TemporaryDirectory(prefix="mutation-test-", ignore_cleanup_errors=True)     # verschwindet am Ende
MINI_ZIELE = {"app/rechner.py": [("Größe", "*")], "app/gibt_es_nicht.py": [("Order", "*")]}


def mini_projekt() -> Path:
    w = Path(TEMP.name)
    for name, text in {"app/rechner.py": RECHNER, "app/config.py": 'DEFAULT_SETTINGS = {"rabatt": 5}\n', "tests/test_stark.py": STARK,
                       "tests/test_schwach.py": SCHWACH, "tests/test_umgebung.py": UMGEBUNG,
                       "tests/test_ohne_mich.py": f"# {lauf.AUSLASSEN}\nraise SystemExit(1)\n",
                       ".env": "T212_API_KEY=geheim\n", "settings.local.json": "{}\n"}.items():
        (w / name).parent.mkdir(exist_ok=True)
        (w / name).write_text(text, encoding="utf-8")
    return w


def fotografiere(w: Path) -> dict:
    return {str(p.relative_to(w)): p.read_bytes() for p in sorted(w.rglob("*")) if p.is_file()}


# ---------------------------------------------------------------- 1 Welche Fehler werden eingebaut?
def fehler(rumpf: str, einstellungen=frozenset()) -> set:
    """Alle eingebauten Fehler einer Funktion f als {(Art, Zeile vorher, Zeile nachher)}."""
    quelle = "def f(a, b, c, settings, client):\n" + "".join(f"    {z}\n" for z in rumpf.splitlines())
    return {(m.art, m.vorher, m.nachher) for m in baue("x.py", quelle.encode("utf-8"), [("Order", "*")], einstellungen)}


def nachher(rumpf: str, art: str, **k) -> set:
    return {n for x, _, n in fehler(rumpf, **k) if x == art}


assert nachher("return a < b", "Vergleich") == {"return a <= b", "return a >= b"}
assert nachher("return a == b", "Vergleich") == {"return a != b"} and nachher("return a in b", "Vergleich") == {"return a not in b"}
assert nachher("return a + b * c", "Rechnen") == {"return a - b * c", "return a + b / c"} and nachher("return -a", "Rechnen") == {"return a"}
assert nachher("a -= b\nreturn a", "Rechnen") == {"a += b"}
assert nachher("return a > 1 and b > 1", "Logik") == {"return a > 1 or b > 1", "return a > 1", "return b > 1"}
assert nachher("if not a:\n    b = c\nreturn b", "Logik") == {"if a:"}
assert nachher("if a:\n    b = c\nreturn b", "Logik") == {"if not (a):"}, "Bedingung umgedreht"
assert nachher("return a * 7", "Zahl") == {"return a * 8", "return a * 6", "return a * 14", "return a * 0"}
assert nachher("return a * 0.5", "Zahl") == {"return a * 1.5", "return a * -0.5", "return a * 1.0", "return a * 0.0"}
assert nachher("return True", "Wahrheitswert") == {"return False"}
assert nachher("return min(a, b)", "Grenze") == {"return max(a, b)", "return (a)", "return (b)"}
assert nachher("return client.x(a)", "Rueckgabe") == {"return None"}
assert nachher("for x in a:\n    if x:\n        continue\n    client.y(x)", "Schleife") == {"break"}
assert nachher("client.stop(a)\nreturn b", "Anweisung") == {"pass"}
assert nachher("try:\n    a = client.x()\nexcept (KeyError, ValueError):\n    a = b\nreturn a", "Fehlerfall") == {
    "except (KeyError, ValueError): raise", "except (ValueError,):", "except (KeyError,):"}
print("OK 1: Vergleiche, Rechenzeichen, Logik, Zahlen, Grenzen, Rueckgaben, Schleifen, Anweisungen und Fehlerfaelle werden verfaelscht")

# ---------------------------------------------------------------- 2 Was wird NICHT angefasst?
assert fehler('"""Mindestens 3 Stueck."""\nlogger.info("ab %d", a + 1)\nreturn') == set(), "Docstring und Log-Text"
nur_weg = fehler('notify(f"Kauf {a + 1}", "Stop bei " + str(b * 2), enabled=True)\nreturn')
assert {(x, n) for x, _, n in nur_weg} == {("Anweisung", "pass")}, "Meldung: Text bleibt, nur der ganze Aufruf faellt weg"
assert fehler('if a > 3:\n    logger.info("viel")\nreturn') == set(), "haengt nur ein Log-Text daran: egal"
assert nachher('return settings.get("stop", 3.0) * a', "Zahl", einstellungen={"stop"}) == set(), "Ersatzwert, den es immer gibt"
assert nachher('return settings.get("stop", 3.0) * a', "Zahl") == {'return settings.get("stop", %s) * a' % z for z in (4.0, 2.0, 6.0, 0.0)}
assert "return a > b + 2e-09" not in nachher("return a > b + 1e-9", "Zahl"), "Toleranz nicht verdoppeln"
assert nachher("time.sleep(3.0)\nreturn a", "Zahl") == set() and nachher("time.sleep(3.0)\nreturn a", "Anweisung") == {"pass"}
for rumpf, faellt_weg in (("if a:\n    return None\nclient.y()", {"return None", "client.y()"}),      # sonst liefe client.y() mit
                          ("try:\n    client.y()\nexcept KeyError:\n    if a:\n        return None", {"client.y()"})):
    assert {v for x, v, _ in fehler(rumpf) if x == "Anweisung"} == faellt_weg, "return None am Funktionsende ist egal, vorher nicht"
print("OK 2: Log-Texte, Meldungstexte, Docstrings, Ersatzwerte, Toleranzen und ein 'return None' am Ende bleiben unberuehrt")

# ---------------------------------------------------------------- 3 Echter Code: Ziele gibt es, nur gueltige Stellen
echt = lauf.alle_mutanten(WURZEL, ZIELE)
for datei in ZIELE:
    roh = (WURZEL / datei).read_bytes()
    stellen = [m for m in echt if m.datei == datei]
    assert stellen, f"{datei}: kein Ziel gefunden, sim/mutation/ziele.py ist veraltet"
    assert all(m.anwenden(roh) != roh and "logger." not in m.vorher for m in stellen)
assert len({m.kennung for m in echt}) == len(echt), "jede Kennung nur einmal"
print(f"OK 3: {len(echt)} Stellen im echten Code gefunden, in jeder Ziel-Datei welche, keine davon ein Log-Text")

# ---------------------------------------------------------------- 3b Die Ausnahmen: Jeder Eintrag meint genau eine Stelle
zweimal = [m for m in baue("x.py", RECHNER.encode("utf-8"), [("Order", "doppelt")]) if m.nachher == "return 1"]
assert [(m.vorher, m.nr, m.gleiche) for m in zweimal] == [("return 0", 0, 2), ("return 0", 1, 2)]
DOPPELT = {"funktion": "doppelt", "vorher": "return 0", "nachher": "return 1", "grund": "Test"}


def gilt(**felder) -> tuple[list, list]:
    """Welche der beiden gleichen Stellen nimmt der Eintrag aus, und was stimmt an ihm nicht?"""
    treffer, ungueltig = lauf.gleichwertige(zweimal, [{"datei": "x.py", **DOPPELT, **felder}])
    return [m.nr for m in zweimal if m.kennung in treffer], [e["problem"] for e in ungueltig]


assert gilt() == ([], ["die Stelle gibt es 2-mal, laut Eintrag 1-mal (siehe nr und von)"]), "ohne nr: welche ist gemeint?"
assert gilt(nr=0) == ([], ["die Stelle gibt es 2-mal, laut Eintrag 1-mal (siehe nr und von)"]), "nr ohne von genügt nicht"
assert gilt(nr=1, von=2) == ([1], []) and gilt(nr=[0, 1], von=2) == ([0, 1], [])
assert gilt(nr=1, von=3) == ([], ["die Stelle gibt es 2-mal, laut Eintrag 3-mal (siehe nr und von)"]), "eine Zeile ist weggefallen: neu zählen"
assert gilt(nr=2, von=2) == ([], ["nr 2 gibt es nicht, möglich ist 0 bis 1"])
assert gilt(vorher="return 5") == ([], ["passt auf keine Stelle mehr"])

ausnahmen = json.loads(befehl.LISTE.read_text(encoding="utf-8"))
treffer, ungueltig = lauf.gleichwertige(echt, ausnahmen)
# Ändert jemand den Bot, passt ein Teil der Liste nicht mehr zum Code. Das macht diesen Test nicht rot, sonst müsste jeder, der dort eine Zeile ändert,
# zuerst die Liste pflegen. Gefährlich ist es nicht: Ein veralteter Eintrag gilt nicht, der nächste Lauf nennt den Fehler wieder.
for e in ungueltig:
    print(f"  Hinweis, der Eintrag gilt nicht mehr ({e['problem']}): {e['funktion']}: {e['vorher']}  ->  {e['nachher']}")
gemeint = [(e["datei"], e["funktion"], e["vorher"], n, nr) for e in ausnahmen for n in (e["nachher"] if isinstance(e["nachher"], list) else [e["nachher"]])
           for nr in (e["nr"] if isinstance(e.get("nr"), list) else [e.get("nr", 0)])]
veraltet, da = {(e["datei"], e["funktion"], e["vorher"], e["nachher"]) for e in ungueltig}, {(m.datei, m.funktion) for m in echt}
gelten = [g for g in gemeint if g[:4] not in veraltet and g[:2] in da]
assert len(set(gemeint)) == len(gemeint), "ein Eintrag steht doppelt da"
assert len(gelten) == len(treffer), "genau die genannten Stellen zählen nicht, keine mehr"
assert all(e["grund"].strip() for e in ausnahmen), "jede Ausnahme braucht eine Begründung"
print(f"OK 3b: {len(gelten)} von {len(gemeint)} Ausnahmen in gleichwertig.json treffen genau die gemeinte Stelle, {len(gemeint) - len(gelten)} sind veraltet und gelten nicht")

# ---------------------------------------------------------------- 4 Lauf am Mini-Projekt
os.environ["T212_API_KEY"] = "geheim"                               # darf bei den Tests nicht ankommen
lauf.NIEDRIGE_PRIORITAET = False                                    # sonst kommt dieser Test auf einem vollen PC kaum dran
mini = mini_projekt()
vor_dem_lauf = fotografiere(mini)
mutanten = [m for m in lauf.alle_mutanten(mini, MINI_ZIELE) if m.nachher not in ("n += 1", "n -= 0")]    # eine Endlosschleife genuegt
tests = lauf.finde_tests(mini)
assert tests == ["tests/test_schwach.py", "tests/test_stark.py", "tests/test_umgebung.py"], tests
egal = [{"datei": "app/rechner.py", "funktion": "obergrenze", "vorher": "return min(x, 100)", "nachher": ["return min(x, 200)"], "grund": "Test"},
        {"datei": "app/rechner.py", "funktion": "obergrenze", "vorher": "gibt es nicht mehr", "nachher": "*", "grund": "Test"},
        {"datei": "app/rechner.py", "funktion": "rabatt", "vorher": "if menge >= 10:", "nachher": "if menge > 10:", "grund": "falsch"},
        {"datei": "app/rechner.py", **DOPPELT}]
ausgabe: list = []
erg = lauf.pruefe(mini, mutanten, tests, prozesse=8, gleichwertig=egal, melde=ausgabe.append, zeitgrenze_min=1.0, ausnahmen_pruefen=True)
status = {(m.funktion, m.nachher): erg.status[m.kennung] for m in mutanten}
durch = {(m.funktion, m.nachher): erg.durch.get(m.kennung, "") for m in mutanten}
offen = {k for k, s in status.items() if s == lauf.UEBERLEBT}

assert {s for (f, _), s in status.items() if f == "rabatt"} == {lauf.ERWISCHT}, "starker Test erwischt alles"
assert all("test_stark" in durch[k] for k in status if k[0] == "rabatt"), "und zwar der Test, der diese Zeilen ausfuehrt"
assert offen == {("obergrenze", "return (x)"), ("obergrenze", "return min(x, 101)"), ("obergrenze", "return min(x, 99)")}, offen
assert status[("obergrenze", "return max(x, 100)")] == lauf.ERWISCHT
assert {s for (f, _), s in status.items() if f == "nie_getestet"} == {lauf.UNGETESTET}
print("OK 4: starker Test erwischt alles, schwacher laesst genau die fehlende Grenze durch, nie Ausgefuehrtes ist 'ungetestet'")

# ---------------------------------------------------------------- 5 Endlosschleife, gleichwertig, Original
endlos = {k for k, t in durch.items() if "Zeitgrenze" in t}
assert endlos == {("runter", "pass")} and any("1 davon erwischt (echte Endlosschleifen: 1)" in z for z in ausgabe), (endlos, ausgabe)
assert status[("obergrenze", "return min(x, 200)")] == lauf.GLEICHWERTIG
assert [e["vorher"] for e in erg.ungueltig] == ["gibt es nicht mehr", "return 0"] and status[("doppelt", "return 1")] == lauf.UNGETESTET, "mehrdeutig: gilt nicht"
assert erg.fehlalarme == [] and "16 Läufe, 0 Fehlalarme" in ausgabe[-1], ausgabe[-1]
assert [m.nachher for m in erg.falsch] == ["if menge > 10:"], "eine Ausnahme, die ein Test doch bemerkt, faellt auf"
ungeprueft = lauf.pruefe(mini, erg.falsch, ["tests/test_stark.py"], prozesse=1, gleichwertig=egal, melde=ausgabe.append)
assert list(ungeprueft.status.values()) == [lauf.GLEICHWERTIG] and not ungeprueft.falsch, "ohne ausnahmen_pruefen gilt die Liste"
assert fotografiere(mini) == vor_dem_lauf, "im Projektordner selbst wird nichts geaendert"
try:
    lauf.kopiere(mini, mini)
    raise SystemExit("Kopie auf sich selbst muss abgelehnt werden")
except RuntimeError as e:
    assert "Nie im echten Arbeitsordner" in str(e)
(mini / "tests/test_rot.py").write_text("assert 1 == 2\n", encoding="utf-8")
try:
    lauf.pruefe(mini, mutanten[:1], ["tests/test_rot.py"], prozesse=1, melde=ausgabe.append)
    raise SystemExit("roter Grundlauf muss abbrechen")
except RuntimeError as e:
    assert "schon ohne eingebauten Fehler rot" in str(e)
(mini / "tests/test_rot.py").write_text(f"# {lauf.AUSLASSEN}\n", encoding="utf-8")
(mini / "tests/langsam.py").write_text("import time\ntime.sleep(1.5)\n", encoding="utf-8")
assert lauf.starte(mini, "tests/langsam.py", 1.0, lauf.umgebung(), ["app/rechner.py"]) == 0, "Rechenzeit zaehlt: Wer nur wartet, haengt nicht"
assert json.loads((mini / "zeilen_langsam.json").read_text(encoding="utf-8"))["rechenzeit"] < 1.4, "gemessen wird Rechenzeit, nicht die Uhr"
(mini / "tests/wartet_ewig.py").write_text("import time\ntime.sleep(600)\n", encoding="utf-8")
assert subprocess.run([sys.executable, str(lauf.STARTER), "5", "1", "tests/wartet_ewig.py"], cwd=mini).returncode == lauf.ZEIT_UM, "ewig warten endet trotzdem"
einer = [m for m in mutanten if m.nachher == "return x - 1"]
for fall, ende, soll, meldung in (
        ("haengt nur einmal", "while mal == 2: pass\n", lauf.UEBERLEBT, "0 davon erwischt (echte Endlosschleifen: 0)"),
        ("unter Last rot, allein gruen", "raise SystemExit(mal == 1 or not richtig)\n", lauf.ERWISCHT, "1 davon erwischt"),
        ("Fehlalarm bei der Kontrolle", "raise SystemExit(mal in (2, 3))\n", lauf.UEBERLEBT, "Fehlalarm: 1 Fehler einzeln nachgerechnet, 0 davon")):
    (mini / "tests/test_zweifel.py").write_text(ZWEIFEL + ende, encoding="utf-8")
    ausgabe.clear()
    zweifel = lauf.pruefe(mini, einer, ["tests/test_zweifel.py"], prozesse=1, melde=ausgabe.append, zeitgrenze_min=0.5)
    assert list(zweifel.status.values()) == [soll] and any(meldung in z for z in ausgabe), (fall, zweifel.status, ausgabe)
(mini / "tests/test_zweifel.py").write_text(f"# {lauf.AUSLASSEN}\n", encoding="utf-8")
print("OK 5: Endlosschleife wird abgebrochen. Im Zweifel (Zeit abgelaufen, Test wackelt unter Last, Fehlalarm) zaehlt nur das einzelne "
      "Nachrechnen. Gleichwertiges zaehlt nicht, der Projektordner bleibt unberuehrt")


# ---------------------------------------------------------------- 6 Befehl: Ergebnis, nur Offene nachpruefen, Vergleich
def rufe(*optionen) -> str:
    puffer = io.StringIO()
    with contextlib.redirect_stdout(puffer):
        code = befehl.main(list(optionen))
    return f"{puffer.getvalue()}Code {code}"


def zeile(text: str, *felder) -> bool:
    """Steht diese Tabellenzeile im Text? (Breite der Spalten egal)"""
    return any([x.strip() for x in z.strip("| ").split("|")] == list(felder) for z in text.splitlines())


befehl.WURZEL, befehl.ZIELE, befehl.LISTE = mini, MINI_ZIELE, mini / "ausnahmen.json"
befehl.LISTE.write_text(json.dumps([{"datei": "app/rechner.py", **DOPPELT}]), encoding="utf-8")
nur_doppelt = ("--funktion", "doppelt", "--name", "doppelt", "--prozesse", "1", "--ohne-tests", "test_[!s]*.py")
text = rufe(*nur_doppelt)
assert "UNGÜLTIGER Eintrag in gleichwertig.json, die Stelle gibt es 2-mal, laut Eintrag 1-mal" in text, text
assert not [z for z in bericht.lade(mini, "doppelt") if z["status"] == lauf.GLEICHWERTIG], "ein mehrdeutiger Eintrag nimmt nichts aus"
befehl.LISTE.write_text(json.dumps([{"datei": "app/rechner.py", **DOPPELT, "nr": 1, "von": 2}]), encoding="utf-8")
assert "UNGÜLTIG" not in (text := rufe(*nur_doppelt)), text
assert [z["nr"] for z in bericht.lade(mini, "doppelt") if z["status"] == lauf.GLEICHWERTIG] == [1], "nur die zweite der beiden gleichen Zeilen"
befehl.LISTE.write_text("[]", encoding="utf-8")
text = rufe("--datei", "rechner.py", "--funktion", "obergrenze", "--funktion", "nie_getestet", "--name", "vorher", "--prozesse", "6")
assert "Code 0" in text and "vorher:  return min(x, 100)\n    nachher: return min(x, 101)" in text, text
assert zeile(text, "rechner.py", "obergrenze", "Größe", "8", "4", "4", "0", "50 %"), text
assert zeile(text, "Größe", "12", "4", "4", "4", "33 %", "90 %", "NEIN"), text
gespeichert = json.loads((mini / "data/mutation/vorher.json").read_text(encoding="utf-8"))
assert len(gespeichert["mutanten"]) == 12 and (mini / "data/mutation/vorher.md").read_text(encoding="utf-8").startswith("# Mutationstests: vorher")

(mini / "tests/test_neu.py").write_text(SCHWACH.replace("import obergrenze, runter", "import obergrenze, nie_getestet").replace(
    "assert runter(3) == 0", "assert [obergrenze(x) for x in (99, 100, 101)] == [99, 100, 100] and nie_getestet(3) == 4"), encoding="utf-8")
(mini / "data/mutation/nachher.json").write_bytes((mini / "data/mutation/vorher.json").read_bytes())
text = rufe("--nur-offene", "--funktion", "obergrenze", "--funktion", "nie_getestet", "--name", "nachher", "--prozesse", "6")
assert text.startswith("8 Fehler, 4 Tests") and "Keiner. Jeder eingebaute Fehler wurde bemerkt." in text and zeile(text, "Größe", "12", "12", "0", "0", "100 %", "90 %", "ja"), text
text = rufe("--vergleich", "vorher", "--name", "nachher")
assert zeile(text, "Größe", "12", "33 %", "100 %", "0"), text
eins_egal = [{**z, "status": lauf.GLEICHWERTIG} if z["nachher"] == "return (x)" else z for z in bericht.lade(mini, "nachher")]
text = bericht.vergleiche(bericht.lade(mini, "vorher"), eins_egal)
assert zeile(text, "Größe", "11", "36 %", "100 %", "0"), "Gleichwertiges zaehlt vorher und nachher nicht mit: 4 von 11"
assert "Keine passende Datei" in (text := rufe("--funktion", "gibt_es_nicht")) and text.endswith("Code 2")
assert "nachher: return x - 1" in (text := rufe("--liste", "--funktion", "nie_getestet")) and "4 Fehler." in text
assert bericht.nach_datei(bericht.lade(mini, "nachher")).count("\n") == 2
print("OK 6: Tabelle, Liste der Ueberlebenden, gezieltes Nachpruefen und Vergleich vorher/nachher stimmen")

# ---------------------------------------------------------------- 7 Das echte Git bleibt aussen vor
with tempfile.TemporaryDirectory(prefix="mutation-git-", ignore_cleanup_errors=True) as tmp:
    projekt, kopie, nebenan = Path(tmp) / "projekt", Path(tmp) / "kopie", Path(tmp) / "nebenan"
    projekt.mkdir(), nebenan.mkdir()


    def git(ordner: Path, *befehl, env=None) -> str:
        r = subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false", *befehl],
                           cwd=ordner, env=env or lauf.umgebung(), capture_output=True, text=True, encoding="utf-8", check=True)
        return r.stdout.strip()


    git(projekt, "init", "-q")
    assert lauf.eigenes_git(projekt, Path(tmp) / "leer") is None, "ohne Commit gibt es nichts zu lesen"
    (projekt / "settings.json").write_text('{"stand": "committet"}', encoding="utf-8")
    git(projekt, "add", "settings.json"), git(projekt, "commit", "-q", "-m", "eins")
    (projekt / "settings.json").write_text('{"stand": "nur auf der Platte"}', encoding="utf-8")
    vorher = git(projekt, "rev-parse", "HEAD"), git(projekt, "status", "--porcelain")
    os.environ["GIT_DIR"] = str(projekt / ".git")                  # so kaeme das echte Verzeichnis versehentlich herein
    try:
        env = lauf.umgebung()
        lauf.kopiere(projekt, kopie, lauf.eigenes_git(projekt, Path(tmp) / "git"))
    finally:
        del os.environ["GIT_DIR"]
    assert json.loads(git(kopie, "show", "HEAD:settings.json", env=env)) == {"stand": "committet"}, "test_settings_split.py liest den letzten Commit"
    git(kopie, "commit", "-q", "--allow-empty", "-m", "ein Test committet", env=env)
    git(nebenan, "init", "-q", env=env), git(nebenan, "checkout", "-q", "-b", "eigener", env=env)      # legt sich selbst eins an, wie test_suche.py
    assert git(nebenan, "branch", "--show-current", env=env) == "eigener" != git(kopie, "branch", "--show-current", env=env)
    assert (git(projekt, "rev-parse", "HEAD"), git(projekt, "status", "--porcelain")) == vorher, "Commit eines Tests landet nicht im Projekt"
print("OK 7: Die Tests bekommen ein eigenes kleines Git-Verzeichnis. Committet einer etwas, bleibt das Projekt unberuehrt")

print("ALLE MUTATIONSTEST-TESTS BESTANDEN")
