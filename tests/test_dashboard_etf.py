"""Tests fuer das Feld "ETF-Modus" im Dashboard (EtfModus.stand, app.main.etf_stand, GET /api/status).
Kein Netzwerk, kein Konto, kein Bot-Start. Arbeitet nur in einem Temp-Ordner.
Start:  python tests/test_dashboard_etf.py   (aus dem Projektordner, venv aktiv)"""
import json, pathlib, sys, tempfile, threading, types
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import app.bot_engine as be
import app.main as m
from app.etf_modus import EtfModus
from app.state import BotState

TMP = pathlib.Path(tempfile.mkdtemp(prefix="dashboard_etf_test_"))
be.JOURNAL_DB_FILE = TMP / "journal.db"          # etf_modus.json liegt daneben
SETTINGS = {"strategy_mode": "etf", "etf_taktik": "h1_bremse", "etf_ticker": {"SXRV.DE": "SXRVd_EQ"}}


class KeineFragen:
    """Steht fuer den Broker: Das Dashboard darf ihn nie fragen."""
    def __getattr__(self, name):
        raise AssertionError(f"stand() hat den Broker gefragt: {name}")


def engine_mit(zustand: dict | None):
    if zustand is not None:
        (TMP / "etf_modus.json").write_text(json.dumps(zustand), encoding="utf-8")
    e = types.SimpleNamespace(_order_lock=threading.RLock(), state=BotState(), client=KeineFragen(), journal=KeineFragen())
    e._etf = EtfModus(e)
    e._etf_modus = lambda: e._etf
    e.is_running = lambda: False
    return e


# 1 Ohne ETF-Modus fehlt das Feld
assert m.etf_stand({"strategy_mode": "swing"}, None) is None
assert m.etf_stand({}, engine_mit(None)) is None
print("OK 1: ohne strategy_mode = etf kein Feld")

# 2 ETF-Modus, Engine noch nie angelegt: nur Taktik und Hinweis, nichts wird angelegt
r = m.etf_stand(SETTINGS, None)
assert r["taktik"] == "h1_bremse" and r["etfs"] == [] and r["unterwegs"] == [] and "läuft noch nicht" in r["hindernis"], r
print("OK 2: ohne Engine nur Taktik und Hinweis")

# 3 Leerer Zustand: Ziel fehlt, ETF aus den Einstellungen steht trotzdem da
r = m.etf_stand(SETTINGS, engine_mit(None))
assert r["tag"] is None and r["grund"] is None and r["erledigt"] is False and r["hindernis"] is None, r
assert r["etfs"] == [{"etf": "SXRV.DE", "ticker": "SXRVd_EQ", "ziel_pct": None, "ist_pct": None, "ist_zeit": None, "stueck": 0.0}], r
print("OK 3: leerer Zustand")

# 4 Ziel, Grund, Anteil jetzt, Order unterwegs, Hindernis
absicht = {"art": "KAUF", "ticker": "SXRVd_EQ", "stueck": 1.5, "kurs": 1000.0, "zeit": 1.0, "vorher": 0.0, "einstand": 0.0,
           "journal_vorher": 0.0, "ziel": 0.5, "order_id": "777", "unklar": False, "grund": "2/3 über Schnitt"}
e = engine_mit({"tag": "2027-01-12", "ziel": {"SXRV.DE": 0.3333}, "grund": "2/3 über Schnitt", "erledigt": False,
                "absicht": absicht, "notverkauf": [], "bestand": {"SXRVd_EQ": 2.0}})
e.state.set_signal("SXRVd_EQ", "HOLD", "x", 1000.0, {"ziel_pct": 33.3, "ist_pct": 99.9})   # alt, zaehlt nicht mehr
e.state.update(account_cash={"free": 7800.0}, positions=[{"ticker": "SXRVd_EQ", "quantity": 3.0, "current_price": 1000.0}])  # 1 Stueck vom Menschen
e.state.touch_loop()
e._etf._hindernis = "Kein Kapital auf dem Konto"
r = m.etf_stand(SETTINGS, e)
x = r["etfs"][0]
assert r["tag"] == "2027-01-12" and r["grund"] == "2/3 über Schnitt" and r["hindernis"] == "Kein Kapital auf dem Konto", r
assert x["ziel_pct"] == 33.3 and x["ist_pct"] == 20.4 and x["ist_zeit"] and x["stueck"] == 2.0, x
assert r["unterwegs"] == [{"art": "KAUF", "ticker": "SXRVd_EQ", "stueck": 1.5, "order_id": "777"}], r
json.dumps(r)                                     # muss als JSON rausgehen
print("OK 4: Ziel, Anteil jetzt, Order unterwegs, Hindernis")

# 4b Anteil jetzt nur, wenn Kurs und Bargeld bekannt sind
e.state.update(positions=[])
assert m.etf_stand(SETTINGS, e)["etfs"][0]["ist_pct"] is None, "ohne Kurs kein Anteil"
e.state.update(account_cash={}, positions=[{"ticker": "SXRVd_EQ", "quantity": 2.0, "current_price": 1000.0}])
assert m.etf_stand(SETTINGS, e)["etfs"][0]["ist_pct"] is None, "ohne Bargeld kein Anteil"
e.state.update(account_cash={"free": 7800.0})
print("OK 4b: ohne Kurs oder Bargeld kein Anteil, Stuecke eines Menschen zaehlen nicht")

# 5 Fehler beim Lesen legt das Dashboard nicht lahm
kaputt = types.SimpleNamespace(_etf_modus=lambda: (_ for _ in ()).throw(RuntimeError("weg")))
r = m.etf_stand(SETTINGS, kaputt)
assert r["taktik"] == "h1_bremse" and "RuntimeError" in r["hindernis"], r
print("OK 5: Lesefehler steht im Feld, kein Fehler 500")

# 6 /api/status: Feld nur im ETF-Modus
from fastapi.testclient import TestClient
alt_settings, alt_engine = m.load_settings, m._engine
try:
    m._engine = e
    m.load_settings = lambda: dict(SETTINGS)
    a = TestClient(m.app).get("/api/status")
    assert a.status_code == 200 and a.json()["etf"]["etfs"][0]["ist_pct"] == 20.4, a.text
    m.load_settings = lambda: {"strategy_mode": "swing"}
    a = TestClient(m.app).get("/api/status")
    assert a.status_code == 200 and "etf" not in a.json(), a.text
finally:
    m.load_settings, m._engine = alt_settings, alt_engine
print("OK 6: /api/status zeigt das Feld nur im ETF-Modus")
print("ALLE DASHBOARD-ETF-TESTS BESTANDEN")
