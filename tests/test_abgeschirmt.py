"""Prüft den Schirm um die Tests (abschirmen.py): Im Ordner des Live-Bots sind sie genauso grün wie überall und fassen dort nichts an.
1. Jede Datei in tests/, die den Bot lädt, lädt vorher den Schirm, selbst oder über eine Hilfe wie nachbau_t212.py.
2. In einem nachgestellten Live-Ordner (.env mit „live“, eigene Einstellungen, volles data/) sieht ein Test nichts davon.
3. Zwei Tests, die am 30.12.2026 auf dem Mac auffielen, sind dort grün. Danach ist in diesem Ordner keine Datei anders.
Kein Netzwerk, kein Konto, kein Schlüssel. Arbeitet nur in einem Temp-Ordner.
Start:  python tests/test_abgeschirmt.py   (aus dem Projektordner)"""
import ast
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"


# ================================================================ 1. Steht die Zeile überall?
def importe(datei):
    """Namen der geladenen Module in der Reihenfolge der Zeilen, nur der Teil vor dem ersten Punkt."""
    knoten = [k for k in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))) if isinstance(k, (ast.Import, ast.ImportFrom))]
    for k in sorted(knoten, key=lambda k: k.lineno):
        yield from (n.split(".")[0] for n in ([a.name for a in k.names] if isinstance(k, ast.Import) else [k.module or ""]))


def schirm_zuerst(datei):
    """True: Der Schirm kommt vor dem ersten Modul aus app/. False: danach oder gar nicht. None: Die Datei lädt den Bot nicht direkt."""
    for name in importe(datei):
        if name == "abschirmen":
            return True
        if name == "app":
            return False
        hilfe = TESTS / f"{name}.py"
        if hilfe.exists() and schirm_zuerst(hilfe):
            return True
    return None


stand = {d.name: schirm_zuerst(d) for d in sorted(TESTS.glob("*.py")) if d.name != "abschirmen.py"}
ohne = [name for name, gut in stand.items() if gut is False]
assert not ohne, f"Vor dem ersten „import app…“ fehlt die Zeile „import abschirmen“: {', '.join(ohne)}"
assert stand["test_swing.py"] and stand["test_etf_befunde.py"] and stand["test_sim.py"] is None, stand
probe = pathlib.Path(tempfile.mkdtemp()) / "probe.py"
probe.write_text("import json\nfrom app import journal\nimport abschirmen\n", encoding="utf-8")
assert schirm_zuerst(probe) is False, "die Zeile an der falschen Stelle fällt auf"
print(f"OK 1: alle {sum(1 for gut in stand.values() if gut)} Testdateien, die den Bot laden, laden vorher den Schirm")


# ================================================================ 2. Wirkt sie?
LIVE = pathlib.Path(tempfile.mkdtemp(prefix="live-ordner-")).resolve() / "trading212-bot"
for ordner in ("app", "tests"):
    shutil.copytree(ROOT / ordner, LIVE / ordner, ignore=shutil.ignore_patterns("__pycache__"))
shutil.copy(ROOT / "settings.json", LIVE)
(LIVE / ".env").write_text("T212_API_KEY=falscher-schluessel\nT212_API_SECRET=falsches-geheimnis\nT212_ENVIRONMENT=live\nENABLE_LIVE_TRADING=true\n"
                           "DASHBOARD_USERNAME=jemand\nDASHBOARD_PASSWORD=falsch\nPUSH_URL=https://push.invalid/geheim\n", encoding="utf-8")
(LIVE / "settings.local.json").write_text(json.dumps({"strategy_mode": "etf", "swing_risk_per_trade_pct": 9.0, "auto_start": True}), encoding="utf-8")
(LIVE / "watchlist.json").write_text("[]", encoding="utf-8")
(LIVE / "data").mkdir()
for name in ("journal.db", "bot.log", "notifications.jsonl", "schalter.json", "order_unklar.json", "equity_guard.json", "konto.json", "etf_modus.json"):
    (LIVE / "data" / name).write_text("gehört dem echten Bot\n", encoding="utf-8")


def abdruck():
    return {p.relative_to(LIVE).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in LIVE.rglob("*") if p.is_file() and "__pycache__" not in p.parts}


def im_live_ordner(*befehl):
    """Startet Python im Live-Ordner. Was in der Umgebung dieses Tests steht, zählt dort nicht: Es ginge sonst der .env vor."""
    umgebung = {k: v for k, v in os.environ.items() if not k.upper().startswith(("T212_", "ENABLE_LIVE", "DASHBOARD_", "PUSH_URL"))}
    return subprocess.run([sys.executable, *befehl], cwd=LIVE, env={**umgebung, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"},
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", timeout=600)


r = im_live_ordner("-c", "from app.config import env_settings as e; print(e.is_live, e.t212_api_key)")
assert r.stdout.strip() == "True falscher-schluessel", f"Der nachgestellte Ordner ist gar nicht „live“: {r.stdout}"
vorher = abdruck()

(LIVE.parent / "blick.py").write_text('''
import os, subprocess, sys
sys.path.insert(0, os.path.join(os.getcwd(), "tests"))
import abschirmen
import app.bot_engine as be, app.main as m, app.notifications as n
from app.config import load_settings, load_watchlist
e = be.env_settings
assert e is m.env_settings and not e.is_live and "demo." in e.t212_base_url, e.t212_base_url
assert (e.t212_api_key, e.t212_api_secret, e.dashboard_username, e.dashboard_password, n._push_url()) == ("",) * 5
s = load_settings()
assert (s["strategy_mode"], s["swing_risk_per_trade_pct"]) == ("swing", 0.75), s
assert load_watchlist(), "die Standardliste, nicht die des Ordners"
m.logger.error("Fehler mit Absicht"); n.notify("Titel", "Text")
assert "Fehler mit Absicht" in (m.DATA_DIR / "bot.log").read_text(encoding="utf-8")
assert "Titel" in (m.DATA_DIR / "notifications.jsonl").read_text(encoding="utf-8")
assert not be.JOURNAL_DB_FILE.exists() and be.JOURNAL_DB_FILE.parent == m.DATA_DIR
kind = subprocess.run([sys.executable, "-c", "from app.config import env_settings as e; print(e.is_live, repr(e.t212_api_key))"], stdout=subprocess.PIPE, text=True)
live, schluessel = kind.stdout.split()
assert live == "False" and (schluessel == repr("") or os.name == "nt"), kind.stdout       # Windows gibt leere Variablen nicht weiter
print("ORDNER", abschirmen.ORDNER)
''', encoding="utf-8")
r = im_live_ordner(str(LIVE.parent / "blick.py"))
assert r.returncode == 0, r.stdout
wegwerf = pathlib.Path(r.stdout.split("ORDNER ")[-1].strip())
assert wegwerf.name.startswith("bot-test-daten-") and not wegwerf.exists(), f"{wegwerf} blieb liegen"
r = im_live_ordner("-c", "import sys; sys.path.insert(0, 'tests'); import app.journal, abschirmen")
assert r.returncode != 0 and "kommt zu spät, geladen ist schon: app.journal" in r.stdout, r.stdout
print("OK 2: im Live-Ordner sieht ein Test weder Schlüssel noch „live“ noch die Daten des Bots, auch nicht in Programmen, die er startet")


# ================================================================ 3. Zwei echte Tests, die auf dem Mac auffielen
for name in ("test_dashboard_etf_anteil.py", "test_main_schwaechen.py"):        # wurde rot / schrieb ins echte bot.log
    r = im_live_ordner(f"tests/{name}")
    assert r.returncode == 0, f"{name} ist im Live-Ordner rot:\n{r.stdout[-3000:]}"
nachher = abdruck()
anders = sorted(k for k in {**vorher, **nachher} if vorher.get(k) != nachher.get(k))
assert not anders, f"Im Live-Ordner hat sich etwas geändert: {anders}"
shutil.rmtree(LIVE.parent, ignore_errors=True)
print("OK 3: beide Tests sind im Live-Ordner grün, und dort ist danach keine Datei anders")
print("ALLE TESTS BESTANDEN")
