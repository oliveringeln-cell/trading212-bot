"""Tests: Nur das Dashboard selbst darf Knöpfe drücken, keine andere Webseite im selben Browser (app/main.py, _nur_eigene_seite).
Kein Netzwerk, kein Konto, kein Bot-Start: Statt des Bots steht hier eine Attrappe, die mitschreibt, was gedrückt wurde.
Start:  python tests/test_fremde_seite.py   (aus dem Projektordner, venv aktiv)"""
import logging
import pathlib
import sys
import types

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import abschirmen  # noqa: F401,E402   zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import app.main as m  # noqa: E402
from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

logging.disable(logging.WARNING)                        # sonst steht hier zu jeder der rund 80 Anfragen eine Zeile
gedrueckt: list[str] = []
attrappe = types.SimpleNamespace(
    start=lambda: gedrueckt.append("start"), pause=lambda: gedrueckt.append("pause"), resume=lambda: gedrueckt.append("resume"),
    kill=lambda liquidate_all=False: gedrueckt.append("kill") or {"closed_positions": [], "errors": []})
m._engine_fuer = lambda was: attrappe
m.save_settings = lambda s: gedrueckt.append("settings")
m.save_watchlist = lambda w: gedrueckt.append("watchlist")
m.env_settings.dashboard_username = ""                  # so läuft es auf dem Mac: ohne Passwort, nur über 127.0.0.1
HIER = "127.0.0.1:8000"
c = TestClient(m.app, base_url=f"http://{HIER}", raise_server_exceptions=False)


def druecke(pfad: str, kopf: dict, json=None):
    """Gibt zurück: (Antwort, was dabei gedrückt wurde)"""
    gedrueckt.clear()
    return c.post(pfad, headers=kopf, json=json), list(gedrueckt)


# 1 Die eigene Seite, Programme ohne Browser (curl, Skripte auf dem Server) und der SSH-Tunnel (anderer Port am PC) dürfen alles
KNOEPFE = {"/api/start": "start", "/api/pause": "pause", "/api/resume": "resume"}
for pfad, name in KNOEPFE.items():
    for kopf in ({"Origin": f"http://{HIER}"}, {}, {"Host": "127.0.0.1:18010", "Origin": "http://127.0.0.1:18010"}, {"Host": "localhost:8000", "Origin": "http://localhost:8000"},
                 {"Host": "[::1]:8000", "Origin": "http://[::1]:8000"}, {"Host": "192.168.1.20:8000", "Origin": "http://192.168.1.20:8000"},
                 {"Host": "macbook.local:8000", "Origin": "http://MacBook.local:8000"}):
        antwort, was = druecke(pfad, kopf)
        assert antwort.status_code == 200 and was == [name], (pfad, kopf, antwort.status_code, antwort.text, was)
antwort, was = druecke("/api/kill", {"Origin": f"http://{HIER}"}, {"liquidate_all": False})
assert antwort.status_code == 200 and was == ["kill"], (antwort.text, was)
print("1  Eigene Seite, Tunnel, eigenes Netz und Skripte: wie bisher: OK")

# 2 Eine fremde Seite drückt nichts. Auch nicht eine, die auf demselben Rechner läuft, aber auf einem anderen Port, und keine, die ihren Namen verschweigt (null)
FREMD = ("https://fremde-seite.example", "http://127.0.0.1:3000", "http://localhost:8000", "http://127.0.0.1:80000", "http://127.0.0.1", "null", "")
for fremd in FREMD:
    for pfad in KNOEPFE:
        antwort, was = druecke(pfad, {"Origin": fremd})
        assert antwort.status_code == 403 and was == [], (fremd, pfad, antwort.status_code, was)
        assert "kommt nicht vom Dashboard" in antwort.json()["detail"], antwort.text
print("2  Fremde Seiten: abgelehnt, nichts gedrückt: OK")

# 3 Das gilt für jeden Knopf, auch für einen, den jemand später dazubaut: Jede Adresse, die etwas ändert, lehnt eine fremde Seite ab
aendernd = [(r.path, art) for r in m.app.routes if isinstance(r, APIRoute) for art in r.methods if art not in ("GET", "HEAD")]
assert {p for p, _ in aendernd} >= {*KNOEPFE, "/api/kill", "/api/settings", "/api/watchlist"}, aendernd
for pfad, art in aendernd:
    gedrueckt.clear()
    antwort = c.request(art, pfad, headers={"Origin": FREMD[0]}, json=[] if pfad == "/api/watchlist" else {})
    assert antwort.status_code == 403 and gedrueckt == [], (pfad, art, antwort.status_code, gedrueckt)
print(f"3  Alle {len(aendernd)} Adressen, die etwas ändern, sind geschützt: OK")

# 4 Eine fremde Seite, deren Name auf einmal auf diesen Rechner zeigt: Der Browser hält sie dann für das Dashboard. Sie bekommt nicht einmal den Status zu sehen
for wirt in ("fremde-seite.example", "fremde-seite.example:8000", "127.0.0.1.fremde-seite.example:8000", "local.example", "fremde-seite.example.:8000"):
    for pfad in ("/api/status", "/api/settings", "/api/journal", "/"):
        antwort = c.get(pfad, headers={"Host": wirt})
        assert antwort.status_code == 403, (wirt, pfad, antwort.status_code)
    antwort, was = druecke("/api/start", {"Host": wirt, "Origin": f"http://{wirt}"})
    assert antwort.status_code == 403 and was == [], (wirt, antwort.status_code, was)
print("4  Fremder Name auf diesem Rechner: abgelehnt, auch beim Ansehen: OK")

# 5 Ansehen bleibt überall erlaubt, wo es bisher ging. Und mit Passwort zählt weiter beides: die richtige Seite UND das Passwort
for kopf in ({}, {"Origin": f"http://{HIER}"}, {"Host": "localhost:8000"}, {"Host": "tradebot:8000"}):
    antwort = c.get("/api/status", headers=kopf)
    assert antwort.status_code == 200, (kopf, antwort.status_code, antwort.text)
m.env_settings.dashboard_username, m.env_settings.dashboard_password = "probe", "probe-passwort"
assert druecke("/api/start", {"Origin": f"http://{HIER}"})[0].status_code == 401
gedrueckt.clear()
assert c.post("/api/start", headers={"Origin": FREMD[0]}, auth=("probe", "probe-passwort")).status_code == 403 and gedrueckt == []
assert c.post("/api/start", headers={"Origin": f"http://{HIER}"}, auth=("probe", "probe-passwort")).status_code == 200 and gedrueckt == ["start"]
print("5  Ansehen geht wie bisher, und das Passwort gilt zusätzlich: OK")

print("\nALLE TESTS BESTANDEN")
