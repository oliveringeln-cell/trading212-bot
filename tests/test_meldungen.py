"""Tests fuer die Meldungen im Dashboard (GET /api/notifications, liest data/notifications.jsonl).
Kein Netzwerk, kein Konto, kein Bot-Start. Arbeitet nur in einem Temp-Ordner.
Start:  python tests/test_meldungen.py   (aus dem Projektordner, venv aktiv)"""
import json, pathlib, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import app.main as m

TMP = pathlib.Path(tempfile.mkdtemp(prefix="meldungen_test_"))
datei = TMP / "notifications.jsonl"

# 1 Keine Datei -> leere Liste
assert m.letzte_meldungen(datei) == []
print("OK 1: fehlende Datei ergibt leere Liste")

# 2 Neueste zuerst, höchstens limit, kaputte Zeilen übersprungen
with open(datei, "w", encoding="utf-8") as f:
    for i in range(30):
        f.write(json.dumps({"ts": 1000 + i, "title": f"T{i}", "message": f"Text <b>{i}</b> „ä“"}, ensure_ascii=False) + "\n")
        if i == 25:
            f.write("kaputt{\n")
            f.write(json.dumps({"title": "ohne ts"}) + "\n")
r = m.letzte_meldungen(datei)
assert len(r) == 20 and r[0]["ts"] == 1029 and r[-1]["ts"] == 1010, r
assert r[0]["message"] == "Text <b>29</b> „ä“" and set(r[0]) == {"ts", "title", "message"}
assert len(m.letzte_meldungen(datei, 5)) == 5 and len(m.letzte_meldungen(datei, 1000)) == 30 and len(m.letzte_meldungen(datei, 0)) == 1
print("OK 2: neueste zuerst, Grenze 1..100, kaputte Zeilen übersprungen")

# 3 Große Datei: nur das Ende wird gelesen, die abgeschnittene erste Zeile fällt weg
alt = m._MELDUNGEN_LESEN_BYTES
m._MELDUNGEN_LESEN_BYTES = 500
try:
    r = m.letzte_meldungen(datei, 100)
    assert 0 < len(r) < 30 and r[0]["ts"] == 1029 and all(x["title"] == f"T{x['ts'] - 1000}" for x in r), r
finally:
    m._MELDUNGEN_LESEN_BYTES = alt
print("OK 3: große Datei, nur das Ende gelesen")

# 4 Endpunkt liefert dieselben Daten aus DATA_DIR
from fastapi.testclient import TestClient
echt = m.DATA_DIR
m.DATA_DIR = TMP
try:
    antwort = TestClient(m.app).get("/api/notifications?limit=3")
    assert antwort.status_code == 200 and [x["ts"] for x in antwort.json()] == [1029, 1028, 1027], antwort.text
finally:
    m.DATA_DIR = echt
print("OK 4: /api/notifications liefert die letzten Meldungen")
print("ALLE MELDUNGEN-TESTS BESTANDEN")
