"""Laesst die Tests gegen jeden Mutanten laufen: nur in Kopien im Temp-Ordner, parallel, mit Zeitgrenze.

Ablauf:
  1. Je Arbeiter eine Kopie des Projekts (ohne .env, ohne Daten, ohne lokale Einstellungen).
  2. Grundlauf ohne Fehler: Alle Tests muessen gruen sein. Dabei merken, welcher Test welche Zeilen ausfuehrt.
     Ein roter Test bekommt einen zweiten Versuch allein. Ist er dann gruen, gilt er als wackelig (siehe 4).
  3. Je Mutant: Fehler in die Kopie schreiben und die Tests laufen lassen, die diese Stelle ausfuehren. Beim ersten
     roten Test ist er erwischt. Fuehrt kein Test die Stelle aus: "ungetestet", ganz ohne Lauf.
  4. Zweifel: Auf einem vollen PC haengt auch mal ein gesunder Test oder ihm wird die Zeit zu knapp. Ist die Zeit
     abgelaufen oder ein wackeliger Test rot, zaehlt das noch nicht. Der Mutant wird am Ende einzeln nachgerechnet.
  5. Kontrolle: Zum Schluss laufen die beteiligten Tests noch einmal parallel auf unveraendertem Code, etwa so viele
     Laeufe wie Mutanten, hoechstens einer je Test und Kopie. Ist da einer rot, wird alles einzeln nachgerechnet,
     was er bemerkt hat.
"""
from __future__ import annotations

import fnmatch
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from sim.mutation.mutanten import Mutant, baue, einstellungen_lesen

ORDNER = ("app", "sim", "tests", "datahub", "server", "gemeinsam")     # was die Tests brauchen
NIE_KOPIEREN = ("__pycache__", "data", ".env*", "*.db", "*.log", "settings.local.json", ".git")
# Schluessel und Pfade zu echten Daten: nicht an die Tests geben
GEHEIM = ("T212_", "TWELVEDATA_", "ALPACA_", "DASHBOARD_", "ENABLE_LIVE_TRADING", "PUSH_", "KERZEN_")
AUSLASSEN = "Mutationstest: auslassen"                      # steht dieser Text im Test, laeuft er hier nicht mit
STARTER = Path(__file__).with_name("testlauf.py")
STANDARD_PROZESSE = 12                                      # ohne Angabe: Auf dem PC rechnen meist noch andere
MAX_PROZESSE = 32
NIEDRIGE_PRIORITAET = True                                  # alles andere auf dem PC geht vor
ZEITGRENZE_MIN = 15.0                                       # Sekunden Rechenzeit je Test, mindestens
GRUNDLAUF_MAX = 900.0                                       # so lange darf ein Test ohne eingebauten Fehler rechnen
ZEIT_UM = 99                                                # so endet testlauf.py, wenn die Zeit abgelaufen ist

ERWISCHT, UEBERLEBT, UNGETESTET, GLEICHWERTIG = "erwischt", "überlebt", "ungetestet", "gleichwertig"


@dataclass
class Ergebnis:
    mutanten: list[Mutant]
    status: dict[str, str] = field(default_factory=dict)        # Kennung -> erwischt / überlebt / ...
    durch: dict[str, str] = field(default_factory=dict)         # Kennung -> Test, der ihn erwischt hat
    tests: dict[str, float] = field(default_factory=dict)       # Test -> Sekunden Rechenzeit im Grundlauf
    fehlalarme: list[str] = field(default_factory=list)         # Tests, die ohne Fehler im Code rot waren
    ungueltig: list[dict] = field(default_factory=list)         # Eintraege in gleichwertig.json, die nicht gelten, Grund in "problem"
    falsch: list[Mutant] = field(default_factory=list)          # laut gleichwertig.json egal, aber ein Test merkt es
    sekunden: float = 0.0

    def als_liste(self) -> list[dict]:
        return [{"datei": m.datei, "funktion": m.funktion, "bereich": m.bereich, "art": m.art, "zeile": m.zeile,
                 "vorher": m.vorher, "nachher": m.nachher, "nr": m.nr, "status": self.status[m.kennung],
                 "test": self.durch.get(m.kennung, "")} for m in self.mutanten]


# ---------------------------------------------------------------------------
# Kopien und Umgebung
# ---------------------------------------------------------------------------
def kopiere(wurzel: Path, ziel: Path, git_ordner: Optional[Path] = None) -> None:
    if ziel.resolve() == wurzel.resolve():
        raise RuntimeError("Nie im echten Arbeitsordner mutieren")
    ziel.mkdir(parents=True)
    ignorieren = shutil.ignore_patterns(*NIE_KOPIEREN)
    for name in ORDNER:
        if (wurzel / name).is_dir():
            shutil.copytree(wurzel / name, ziel / name, ignore=ignorieren)
    for p in wurzel.iterdir():
        # .env.example ist nur die Vorlage ohne Schluessel, test_uebung.py liest sie
        if p.is_file() and (p.suffix in (".py", ".json") and p.name != "settings.local.json" or p.name == ".env.example"):
            shutil.copy2(p, ziel / p.name)
    if git_ordner:
        shutil.copytree(git_ordner, ziel / ".git")       # siehe eigenes_git()


def eigenes_git(wurzel: Path, ordner: Path) -> Optional[Path]:
    """Kleines Git-Verzeichnis nur fuer die Kopien, mit settings.json aus dem letzten Commit (test_settings_split.py liest sie dort).
    Das echte .git bekommen die Tests nie: Ein Test, der selbst etwas committet, wuerde sonst ins Projekt schreiben.
    Jede Kopie bekommt es als .git, so wie im Projekt. Ueber GIT_DIR ginge es auch, dann landete aber ein Test im falschen, der sich im
    Temp-Ordner selbst eines anlegt (test_suche.py)."""
    r = subprocess.run(["git", "show", "HEAD:settings.json"], cwd=wurzel, capture_output=True)
    if r.returncode != 0:
        return None                                # kein Git-Projekt oder keine settings.json
    ordner.mkdir()
    (ordner / "settings.json").write_bytes(r.stdout)
    absender = ["-c", "user.name=Mutationstest", "-c", "user.email=mutationstest@example.invalid", "-c", "commit.gpgsign=false"]
    for befehl in (["init", "-q"], ["add", "settings.json"], [*absender, "commit", "-q", "-m", "settings.json aus dem Projekt"]):
        subprocess.run(["git", *befehl], cwd=ordner, env=umgebung(), check=True, capture_output=True)
    return ordner / ".git"


def umgebung() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith((*GEHEIM, "GIT_"))}
    # Ohne diesen Schalter koennte Python eine alte uebersetzte Fassung (.pyc) statt des Mutanten laden.
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", GIT_OPTIONAL_LOCKS="0")
    # numpy legt sonst je Prozess fuer jeden Kern einen Puffer an (850 statt 80 MB): Bei 24 Prozessen geht dem PC der Speicher aus.
    env.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
    env.pop("PYTHONPATH", None)
    return env


def starte(kopie: Path, test: str, sekunden: float, env: dict, zeilen: Optional[list] = None) -> int:
    """Startet einen Test in der Kopie, hoechstens `sekunden` Rechenzeit.
    0 = gruen, ZEIT_UM = Zeit abgelaufen, alles andere = rot."""
    uhr = max(60.0, 20 * sekunden)             # auf der Uhr viel mehr: Auf einem vollen PC bekommt ein Test kaum Rechenzeit ab
    befehl = [sys.executable, "-X", "utf8", str(STARTER), str(sekunden), str(uhr), test]
    if zeilen:
        befehl += ["--zeilen", f"zeilen_{Path(test).stem}.json", *zeilen]
    flags = 0
    if os.name == "nt":
        flags = subprocess.CREATE_NO_WINDOW | (subprocess.BELOW_NORMAL_PRIORITY_CLASS if NIEDRIGE_PRIORITAET else 0)
    elif NIEDRIGE_PRIORITAET:
        befehl = ["nice", "-n", "10", *befehl]
    # Eigener Temp-Ordner je Lauf: Viele Tests lassen dort Dateien liegen. Neben der Kopie, denn im Ordner des Bots darf der Replay-Test nichts schreiben
    temp = kopie.with_name(f"{kopie.name}-temp")
    temp.mkdir(exist_ok=True)
    env = {**env, "TEMP": str(temp), "TMP": str(temp), "TMPDIR": str(temp)}
    try:
        return subprocess.run(befehl, cwd=kopie, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=uhr + 20, creationflags=flags).returncode
    except subprocess.TimeoutExpired:
        return ZEIT_UM
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def finde_tests(wurzel: Path, ohne: tuple = ()) -> list[str]:
    alle = []
    for p in sorted((wurzel / "tests").glob("test_*.py")):
        if any(fnmatch.fnmatch(p.name, m) for m in ohne) or AUSLASSEN in p.read_text(encoding="utf-8"):
            continue
        alle.append(f"tests/{p.name}")
    return alle


# ---------------------------------------------------------------------------
# Mutanten auswaehlen
# ---------------------------------------------------------------------------
def alle_mutanten(wurzel: Path, ziele: dict, dateien: tuple = (), funktionen: tuple = ()) -> list[Mutant]:
    einstellungen = einstellungen_lesen(wurzel)
    aus: list[Mutant] = []
    for datei, regeln in ziele.items():
        if dateien and not any(d.replace("\\", "/") in datei for d in dateien):
            continue
        if (wurzel / datei).exists():
            aus += baue(datei, (wurzel / datei).read_bytes(), regeln, einstellungen)
    if funktionen:
        aus = [m for m in aus if any(fnmatch.fnmatchcase(m.funktion, f) or m.funktion.split(".")[-1] == f
                                     for f in funktionen)]
    return aus


def gleichwertige(mutanten: list[Mutant], liste: list[dict]) -> tuple[set[str], list[dict]]:
    """Kennungen der Mutanten, die laut Liste nichts am Verhalten aendern, und Eintraege, die nicht gelten (Grund in "problem").
    "nachher" ist eine Zeile, eine Liste von Zeilen oder "*" fuer jeden Fehler an dieser Stelle.

    Ein Eintrag gilt fuer eine Stelle. Steht dieselbe Zeile mehrmals in der Funktion, kann ein Fehler an der einen egal sein und an
    der anderen Geld kosten. Dann sagt "nr", welche gemeint ist (Zahl oder Liste, von oben gezaehlt ab 0), und "von", wie viele es
    gibt. Kommt spaeter eine gleiche Zeile dazu, stimmt "von" nicht mehr. Der Eintrag gilt dann nicht, bis jemand nachsieht."""
    treffer: set[str] = set()
    ungueltig = []
    da = {(m.datei, m.funktion) for m in mutanten}
    for e in [{**e, "nachher": n} for e in liste for n in (e["nachher"] if isinstance(e["nachher"], list) else [e["nachher"]])]:
        passend = [m for m in mutanten
                   if m.datei == e["datei"] and m.funktion == e["funktion"] and m.vorher == e["vorher"]
                   and e["nachher"] in ("*", m.nachher)]
        nummern, von = e.get("nr", 0), e.get("von", 1)
        nummern = nummern if isinstance(nummern, list) else [nummern]
        anders = {m.gleiche for m in passend} - {von}
        if not passend:
            if (e["datei"], e["funktion"]) in da:
                ungueltig.append({**e, "problem": "passt auf keine Stelle mehr"})
        elif anders:
            ungueltig.append({**e, "problem": f"die Stelle gibt es {max(anders)}-mal, laut Eintrag {von}-mal (siehe nr und von)"})
        elif not nummern or not all(0 <= nr < von for nr in nummern):
            ungueltig.append({**e, "problem": f"nr {e.get('nr')} gibt es nicht, möglich ist 0 bis {von - 1}"})
        else:
            treffer.update(m.kennung for m in passend if m.nr in nummern)
    return treffer, ungueltig


# ---------------------------------------------------------------------------
# Lauf
# ---------------------------------------------------------------------------
def pruefe(wurzel: Path, mutanten: list[Mutant], tests: list[str], prozesse: int = STANDARD_PROZESSE,
           gleichwertig: Optional[list[dict]] = None, melde: Callable[[str], None] = print,
           zeitgrenze_min: float = ZEITGRENZE_MIN, ausnahmen_pruefen: bool = False) -> Ergebnis:
    """Prueft alle Mutanten. Aendert im Ordner `wurzel` nichts.
    ausnahmen_pruefen: auch die laut Liste gleichwertigen testen. Schlaegt ein Test an, ist der Eintrag falsch."""
    start = time.time()
    erg = Ergebnis(mutanten)
    prozesse = max(1, min(prozesse, MAX_PROZESSE))
    egal, erg.ungueltig = gleichwertige(mutanten, gleichwertig or [])
    dateien = sorted({m.datei for m in mutanten})
    original = {d: (wurzel / d).read_bytes() for d in dateien}
    with tempfile.TemporaryDirectory(prefix="mutation-", ignore_cleanup_errors=True) as tmp:
        env, git_ordner = umgebung(), eigenes_git(wurzel, Path(tmp) / "git")
        kopien: queue.Queue = queue.Queue()
        for i in range(prozesse):
            kopiere(wurzel, Path(tmp) / f"k{i}", git_ordner)
            kopien.put(Path(tmp) / f"k{i}")

        def mit_kopie(arbeit, *a):
            kopie = kopien.get()
            try:
                return arbeit(kopie, *a)
            finally:
                kopien.put(kopie)

        # 1. Grundlauf: gruen? wie lange? welche Zeilen?
        def grundlauf(kopie: Path, test: str) -> tuple[int, dict]:
            rc = starte(kopie, test, GRUNDLAUF_MAX, env, dateien)
            p = kopie / f"zeilen_{Path(test).stem}.json"
            return rc, json.loads(p.read_text(encoding="utf-8")) if rc == 0 else {}

        zeilen: dict[str, dict[str, set]] = {}
        wackelig: set[str] = set()                                 # unter Last rot, allein gruen
        with ThreadPoolExecutor(prozesse) as pool:
            messungen = list(pool.map(lambda t: mit_kopie(grundlauf, t), tests))
        for test, (rc, messung) in zip(tests, messungen):
            if rc != 0:
                wackelig.add(test)
                rc, messung = mit_kopie(grundlauf, test)           # zweiter Versuch, jetzt laeuft sonst nichts
            if rc != 0:
                raise RuntimeError(f"{test} ist schon ohne eingebauten Fehler rot (Code {rc}). Erst reparieren.")
            erg.tests[test] = messung["rechenzeit"]
            zeilen[test] = {d: set(v) for d, v in messung["zeilen"].items()}
        melde(f"Grundlauf: {len(tests)} Tests grün, zusammen {sum(erg.tests.values()):.0f} s Rechenzeit.")
        if wackelig:
            melde(f"Wackelig, nur allein grün: {', '.join(sorted(wackelig))}. Was sie bemerken, wird einzeln nachgerechnet.")

        # 2. Mutanten
        fuendig: dict[tuple, Counter] = defaultdict(Counter)       # welcher Test erwischt hier am meisten?
        fertig, schloss = Counter(), threading.Lock()
        zweifel: list[tuple[Mutant, list]] = []                    # zaehlt noch nicht, mit den noch offenen Tests
        beteiligt: set[str] = set()                                # Tests, die mindestens eine der Stellen ausfuehren

        def passende(m: Mutant) -> list[str]:
            """Tests, die diese Stelle ausfuehren. Vorne, wer in dieser Funktion schon viel bemerkt hat, hinten die wackeligen."""
            zuerst = fuendig[(m.datei, m.funktion)]
            return sorted((t for t in tests if any(m.spanne[0] <= z <= m.spanne[1] for z in zeilen[t][m.datei])),
                          key=lambda t: (t in wackelig, -zuerst[t], erg.tests[t]))

        def einer(kopie: Path, m: Mutant, allein: Optional[list] = None) -> None:
            """allein: Nachrechnen mit diesen Tests, waehrend sonst nichts laeuft. Dieses Ergebnis gilt."""
            folge = allein or passende(m)
            if not folge:
                erg.status[m.kennung] = UNGETESTET
                return
            beteiligt.update(folge)
            pfad = kopie / m.datei
            pfad.write_bytes(m.anwenden(original[m.datei]))
            try:
                for i, t in enumerate(folge):
                    grenze = max(zeitgrenze_min, 5 * erg.tests[t])
                    rc = starte(kopie, t, 2 * grenze if allein else grenze, env)
                    if rc == 0:
                        continue
                    if not allein and (rc == ZEIT_UM or t in wackelig):
                        zweifel.append((m, folge[i:]))             # die Tests davor waren gruen
                        return
                    erg.status[m.kennung] = ERWISCHT
                    erg.durch[m.kennung] = t + (" (Zeitgrenze)" if rc == ZEIT_UM else "")
                    fuendig[(m.datei, m.funktion)][t] += 1
                    return
                erg.status[m.kennung] = UEBERLEBT
            finally:
                pfad.write_bytes(original[m.datei])

        def lauf(m: Mutant) -> None:
            if m.kennung not in egal or ausnahmen_pruefen:
                mit_kopie(einer, m)
            art = erg.status.get(m.kennung, "Zweifel")
            with schloss:
                fertig[GLEICHWERTIG if m.kennung in egal and art != ERWISCHT else art] += 1
                n = sum(fertig.values())
                if n % 200 == 0 or n == len(mutanten):
                    melde(f"  {n}/{len(mutanten)} geprüft: {fertig[ERWISCHT]} erwischt, {fertig[UEBERLEBT]} überlebt, "
                          f"{fertig[UNGETESTET]} ungetestet ({time.time() - start:.0f} s)")

        with ThreadPoolExecutor(prozesse) as pool:
            list(pool.map(lauf, mutanten))

        # 3. Zweifel: jeden einzeln nachrechnen
        def einzeln(faelle: list[tuple[Mutant, list]], grund: str) -> None:
            for i, (m, folge) in enumerate(faelle, 1):
                erg.durch.pop(m.kennung, None)
                mit_kopie(einer, m, folge)
                if i % 25 == 0:
                    melde(f"  einzeln nachgerechnet: {i}/{len(faelle)} ({time.time() - start:.0f} s)")
            echt = [m for m, _ in faelle if erg.status[m.kennung] == ERWISCHT]
            endlos = sum("Zeitgrenze" in erg.durch[m.kennung] for m in echt)
            melde(f"{grund}: {len(faelle)} Fehler einzeln nachgerechnet, {len(echt)} davon erwischt (echte Endlosschleifen: {endlos}).")

        if zweifel:
            einzeln(zweifel, "Zeit abgelaufen oder Test wackelig")

        # 4. Kontrolle: Sind die Tests ohne Fehler auch unter Last immer gruen?
        def nochmal(auftrag):
            return mit_kopie(lambda k, t: (t, starte(k, t, max(60, 5 * erg.tests[t]), env)), auftrag)
        stabil = sorted(beteiligt - wackelig)
        runden = max(1, min(prozesse, len(mutanten) // max(1, len(stabil))))
        with ThreadPoolExecutor(prozesse) as pool:
            rot = erg.fehlalarme = [t for t, rc in pool.map(nochmal, stabil * runden) if rc != 0]
        melde(f"Kontrolle ohne Fehler im Code: {len(stabil) * runden} Läufe, {len(rot)} Fehlalarme"
              + (f" ({', '.join(sorted(set(rot)))})" if rot else "") + ".")
        wackelig.update(rot)
        if faelle := [(m, passende(m)) for m in mutanten if erg.durch.get(m.kennung) in rot]:
            einzeln(faelle, "Fehlalarm")
    for m in mutanten:
        if m.kennung in egal:
            if erg.status.get(m.kennung) == ERWISCHT:
                erg.falsch.append(m)
            else:
                erg.status[m.kennung] = GLEICHWERTIG
    for d in dateien:
        if (wurzel / d).read_bytes() != original[d]:
            melde(f"Achtung: {d} wurde während des Laufs von jemand anderem geändert.")
    erg.sekunden = time.time() - start
    return erg
