"""Watchlist ueber das Dashboard speichern und wieder laden: das Feld `market` darf nicht verloren gehen.
Kein Netzwerk, kein Konto, kein Bot-Start (TestClient ohne `with`, daher kein Startup/Auto-Start).
Schreibt nur in einen Temp-Ordner, die echte watchlist.json bleibt unberuehrt.
Start:  python tests/test_watchlist_api.py   (aus dem Projektordner, venv aktiv)"""
import json, pathlib, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import app.config as cfg
import app.main as main

REAL_WATCHLIST = (ROOT / "watchlist.json").read_bytes()
tmp = pathlib.Path(tempfile.mkdtemp()) / "watchlist.json"
cfg.WATCHLIST_FILE = tmp          # load_watchlist/save_watchlist lesen den Pfad zur Laufzeit
main.get_engine = lambda: (_ for _ in ()).throw(AssertionError("Test darf keine Engine bauen"))
client = TestClient(main.app)      # bewusst ohne `with`: kein Startup-Event, kein Auto-Start


def roundtrip(items):
    r = client.post("/api/watchlist", json=items)
    assert r.status_code == 200, r.text
    saved = json.loads(tmp.read_text(encoding="utf-8"))
    loaded = client.get("/api/watchlist").json()
    assert saved == loaded
    return loaded


# 1: US und EU kommen unveraendert zurueck
items = [
    {"yf_symbol": "AAPL", "t212_ticker": "AAPL_US_EQ", "name": "Apple Inc.", "market": "US"},
    {"yf_symbol": "SAP.DE", "t212_ticker": "SAPd_EQ", "name": "SAP", "market": "EU"},
]
assert roundtrip(items) == items
print("OK 1: Speichern -> Laden behaelt market US/EU")

# 2: fehlt market (alter Browser-Cache, Skript, neue Zeile), wird er wie im Bot aus dem Ticker
#    abgeleitet (_US_EQ -> US, sonst EU) statt pauschal "EU". Frueher: NVDA landete als EU
#    und wurde im Swing-Modus (nur US) still uebersprungen.
out = roundtrip([
    {"yf_symbol": "NVDA", "t212_ticker": "NVDA_US_EQ", "name": "NVIDIA"},
    {"yf_symbol": "ALV.DE", "t212_ticker": "ALVd_EQ", "name": "Allianz", "market": ""},
])
assert [i["market"] for i in out] == ["US", "EU"], out
print("OK 2: fehlender/leerer market -> aus Ticker abgeleitet wie in bot_engine._market_for")

# 3: Kleinschreibung wird vereinheitlicht, Unsinn abgelehnt (statt still falsch gespeichert)
assert roundtrip([{"yf_symbol": "F", "t212_ticker": "F_US_EQ", "name": "Ford", "market": "us"}])[0]["market"] == "US"
before = tmp.read_bytes()
r = client.post("/api/watchlist", json=[{"yf_symbol": "F", "t212_ticker": "F_US_EQ", "market": "ASIA"}])
assert r.status_code == 422, r.status_code
assert tmp.read_bytes() == before, "abgelehnte Anfrage darf nichts schreiben"
print("OK 3: market wird gross geschrieben, unbekannter Markt -> 422, Datei unveraendert")

# 4: zusaetzliche Felder eines Eintrags gehen beim Speichern nicht verloren
out = roundtrip([{"yf_symbol": "AAPL", "t212_ticker": "AAPL_US_EQ", "name": "Apple", "market": "US", "notiz": "x"}])
assert out[0].get("notiz") == "x", out
print("OK 4: unbekannte Zusatzfelder bleiben erhalten")

# 5: echte watchlist.json ueberlebt den kompletten Roundtrip ohne Aenderung
real = json.loads(REAL_WATCHLIST)
assert roundtrip(real) == real
assert (ROOT / "watchlist.json").read_bytes() == REAL_WATCHLIST
print("OK 5: echte watchlist.json (", len(real), "Eintraege) unveraendert nach Speichern -> Laden")

# 6: Dashboard schickt market aus einer sichtbaren Spalte (nicht nur verstecktes data-Attribut)
html = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
assert "wl-market" in html and "market: tr.querySelector('.wl-market').value" in html
print("OK 6: Dashboard hat eine Markt-Auswahl je Zeile und sendet deren Wert")

print("ALLE WATCHLIST-TESTS BESTANDEN")
