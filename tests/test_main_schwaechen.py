"""Tests fuer drei Schwaechen in app/main.py (gefunden 2026-12-27, siehe uebergaben/offen/2026-12-27-oliver-an-dilara-bot-haertung.md):
1. ohne API-Schluessel: Journal und Statistik antworten, Knoepfe melden klar, woran es liegt (kein Fehler 500)
2. kaputtes Journal: Fehler 503 mit Grund statt 500
3. get_engine() legt auch bei gleichzeitigen Anfragen nur eine Engine an
Kein Netzwerk, kein Konto, kein Bot-Start. Arbeitet nur in einem Temp-Ordner.
Start:  python tests/test_main_schwaechen.py   (aus dem Projektordner, venv aktiv)"""
import os, pathlib, sys, tempfile, threading, time
for k in list(os.environ):
    if k.upper().startswith(("T212_", "ENABLE_LIVE", "DASHBOARD_")):
        del os.environ[k]
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app.bot_engine as be
import app.main as m
from fastapi.testclient import TestClient

m.env_settings.t212_api_key = m.env_settings.t212_api_secret = ""
m.env_settings.dashboard_username = ""
c = TestClient(m.app, raise_server_exceptions=False)


def neu(ordner=None):
    """Frischer Zustand: keine Engine, kein Client, eigener data-Ordner."""
    ordner = ordner or pathlib.Path(tempfile.mkdtemp(prefix="main_schwaechen_"))
    be.JOURNAL_DB_FILE = ordner / "journal.db"
    m._engine = m._client = m._nur_journal = None
    return ordner


class KeinNetz:
    """Steht fuer den Broker: jeder Aufruf scheitert, ohne Netz."""
    def __getattr__(self, name):
        raise m.Trading212ApiError("kein Netz im Test")


# 1 Ohne API-Schluessel
neu()
for pfad in ("/api/journal", "/api/stats", "/api/stats/detail", "/api/journal/export", "/api/status"):
    r = c.get(pfad)
    assert r.status_code == 200, (pfad, r.status_code, r.text)
assert c.get("/api/journal").json() == []
for pfad, inhalt in (("/api/pause", None), ("/api/resume", None), ("/api/kill", {"liquidate_all": False}), ("/api/start", None)):
    r = c.post(pfad, json=inhalt)
    assert r.status_code == 400 and "API-Key" in r.json()["detail"] and "geht nicht" in r.json()["detail"], (pfad, r.status_code, r.text)
assert m._engine is None, "ohne Schluessel wird keine Engine angelegt"
print("OK 1: ohne API-Schlüssel Journal und Statistik lesbar, Knöpfe mit klarer Meldung (400)")

# 2 Kaputtes Journal
ordner = neu()
(ordner / "journal.db").write_bytes(b"kaputt" * 1000)
m._client = KeinNetz()
for pfad in ("/api/journal", "/api/stats", "/api/stats/detail", "/api/journal/export"):
    r = c.get(pfad)
    assert r.status_code == 503 and "Journal nicht lesbar" in r.json()["detail"], (pfad, r.status_code, r.text)
for pfad, inhalt in (("/api/pause", None), ("/api/kill", {"liquidate_all": False}), ("/api/start", None)):
    r = c.post(pfad, json=inhalt)
    assert r.status_code == 503 and "journal.db" in r.json()["detail"] and "Trading-212-App" in r.json()["detail"], (pfad, r.status_code, r.text)
assert c.get("/api/status").status_code == 200
print("OK 2: kaputtes Journal -> 503 mit Grund, Status antwortet weiter")

# 2b Kill-Switch wirft mitten drin (Engine gibt es): 500 mit Hinweis auf die App statt nackter Fehlerseite
neu()
m._client = KeinNetz()
e = m.get_engine()
e.kill = lambda liquidate_all=False: (_ for _ in ()).throw(RuntimeError("Journal weg"))
r = c.post("/api/kill", json={"liquidate_all": False})
assert r.status_code == 500 and "Trading-212-App" in r.json()["detail"] and "RuntimeError" in r.json()["detail"], r.text
assert c.get("/api/journal").status_code == 200, "mit Engine kommt das Journal aus der Engine"
print("OK 2b: Fehler im Kill-Switch -> Meldung mit Hinweis auf die App")

# 3 Gleichzeitige erste Anfragen: genau eine Engine
neu()
m._client = KeinNetz()
echt, angelegt = m.BotEngine, []


class Langsam(echt):
    def __init__(self, *a, **k):
        angelegt.append(1)
        time.sleep(0.2)                      # breites Fenster: ohne Sperre legen alle Threads eine eigene an
        super().__init__(*a, **k)


m.BotEngine = Langsam
try:
    ergebnis = []
    threads = [threading.Thread(target=lambda: ergebnis.append(m.get_engine())) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
finally:
    m.BotEngine = echt
assert len(angelegt) == 1 and len({id(x) for x in ergebnis}) == 1 and ergebnis[0] is m._engine, (len(angelegt), len({id(x) for x in ergebnis}))
print("OK 3: acht gleichzeitige Anfragen -> eine Engine")
print("ALLE MAIN-TESTS BESTANDEN")
