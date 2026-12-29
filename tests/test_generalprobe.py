"""Tests für das nachgebaute Trading 212 der Generalprobe (sim/generalprobe/broker.py). Kein Netz, kein Konto, nur 127.0.0.1.
Die Regie hat eigene Tests: tests/test_generalprobe_regie.py
Start:  python tests/test_generalprobe.py   (aus dem Projektordner, rund 15 Sekunden)

Die Probe selbst braucht Kurse von Yahoo und läuft lange: python -m sim.generalprobe --plan kurz"""
import json
import pathlib
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")
from sim.generalprobe import broker

T = "SXRVd_EQ"
broker.GRENZEN = {k: (1000, 1) for k in broker.GRENZEN}       # Die Grenzen haben unten ihren eigenen Test


def frage(adresse, methode, pfad, inhalt=None, warten=30):
    """(HTTP-Code, Antwort, Kopfzeilen). Code 0 = Verbindung brach ab."""
    a = urllib.request.Request(adresse + pfad, None if inhalt is None else json.dumps(inhalt).encode(), {"Authorization": "Basic x"}, method=methode)
    try:
        with urllib.request.urlopen(a, timeout=warten) as r:
            text = r.read()
            return r.status, json.loads(text) if text else None, r.headers
    except urllib.error.HTTPError as e:
        text = e.read()
        return e.code, json.loads(text) if text else None, e.headers
    except OSError:
        return 0, None, {}


def konto(**mehr):
    k = broker.Konto(1000.0, lambda t: 100.0, verzug_depot=0.3, verzug_historie=0.6, **mehr)
    server, adresse = broker.starte(k)
    return k, adresse


def bis(bedingung, sekunden=8.0):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.05)
    return False


def test_kauf_und_verkauf():
    k, a = konto()
    code, o, kopf = frage(a, "POST", "/equity/orders/market", {"ticker": T, "quantity": 2.0})
    assert code == 200 and o["status"] == "NEW" and o["initiatedFrom"] == "API" and "Date" in kopf, (code, o)
    assert frage(a, "GET", "/equity/portfolio")[1] == [], "Die Ausführung dauert einen Moment"
    assert bis(lambda: frage(a, "GET", "/equity/portfolio")[1])
    p = frage(a, "GET", "/equity/portfolio")[1][0]
    assert p["ticker"] == T and p["quantity"] == 2.0 and p["averagePrice"] == 100.05, p
    geld = frage(a, "GET", "/equity/account/cash")[1]
    assert geld["free"] == 799.9 and geld["total"] == 999.9, geld
    assert bis(lambda: frage(a, "GET", "/equity/history/orders?limit=50")[1]["items"])
    zeile = frage(a, "GET", "/equity/history/orders?limit=50")[1]["items"][0]
    assert zeile["order"]["status"] == "FILLED" and zeile["fill"]["price"] == 100.05 and zeile["order"]["createdAt"].endswith(".000Z"), zeile
    frage(a, "POST", "/equity/orders/market", {"ticker": T, "quantity": -2.0})
    assert bis(lambda: k.bot[T] == 0)
    assert bis(lambda: len(frage(a, "GET", "/equity/history/orders?limit=50")[1]["items"]) == 2)
    neu = frage(a, "GET", "/equity/history/orders?limit=50")[1]["items"][0]
    assert neu["order"]["filledQuantity"] == neu["fill"]["quantity"] == -2.0, "Verkäufe stehen dort mit Minus"
    print("OK 1: Kauf und Verkauf, Depot, Geld und Historie wie an der echten Schnittstelle")


def test_ablehnungen():
    k, a = konto()
    for menge, art in ((0.123456, "quantity-precision-mismatch"), (-1.0, "selling-equity-not-owned"), (0.005, "min-quantity-exceeded"),
                       (11.0, "insufficient-free-for-stocks-buy")):
        code, inhalt, _ = frage(a, "POST", "/equity/orders/market", {"ticker": T, "quantity": menge})
        assert code == 400 and art in inhalt["type"], (menge, code, inhalt)
    assert frage(a, "DELETE", "/equity/orders/1")[0] == 404 and not k.orders
    print("OK 2: falsche Orders lehnt er mit den gemessenen Fehlern ab")


def test_boerse_zu():
    offen = [False]
    k, a = konto(boerse_offen=lambda t: offen[0])
    nr = frage(a, "POST", "/equity/orders/market", {"ticker": T, "quantity": 1.0})[1]["id"]
    time.sleep(3.0)
    assert k.bot[T] == 0 and [o["id"] for o in frage(a, "GET", "/equity/orders")[1]] == [nr]
    offen[0] = True
    assert bis(lambda: k.bot[T] == 1.0) and frage(a, "GET", "/equity/orders")[1] == []
    print("OK 3: Börse zu -> die Order wartet und geht zur Eröffnung")


def test_mensch():
    k, a = konto()
    k.mensch_handelt(T, 1.0)
    frage(a, "POST", "/equity/orders/market", {"ticker": T, "quantity": 2.0})
    assert bis(lambda: k.bot[T] == 2.0) and k.mensch[T] == 1.0
    k.mensch_handelt(T, -1.5)                                 # erst seine eigenen, dann ein halbes vom Bot
    assert k.mensch[T] == 0 and k.bot[T] == 1.5
    assert bis(lambda: any(z["order"]["initiatedFrom"] == "IOS" for z in frage(a, "GET", "/equity/history/orders?limit=50")[1]["items"]))
    print("OK 4: Er führt Buch, wem jedes Stück gehört")


def test_stoerungen():
    k, a = konto()
    k.stoere("502", 1.0)
    assert frage(a, "GET", "/equity/account/cash")[0] == 502
    k.stoere("abriss", 1.0)
    assert frage(a, "POST", "/equity/orders/market", {"ticker": T, "quantity": 1.0})[0] == 0 and not k.orders
    k.stoere("antwort_weg", 1.0)
    assert frage(a, "POST", "/equity/orders/market", {"ticker": T, "quantity": 1.0})[0] == 0 and len(k.orders) == 1
    assert bis(lambda: k.bot[T] == 1.0 and not k._gestoert() and frage(a, "GET", "/equity/portfolio")[1])
    k.stoere("leer", 1.0)
    assert frage(a, "GET", "/equity/portfolio")[1] == []
    k.stoere("antwort_spaet", 1.0)
    assert frage(a, "POST", "/equity/orders/market", {"ticker": T, "quantity": 1.0}, warten=1)[0] == 0 and len(k.orders) == 2
    assert k.aufrufe["POST /equity/orders/market"] == 3, "Gezählt wird jede abgeschickte Order, auch wenn sie nicht ankam"
    print("OK 5: Störungen: Serverfehler, Abriss, verlorene und späte Antwort (die Order kommt an), leeres Depot")


def test_grenzen():
    broker.GRENZEN["GET /equity/account/info"] = (1, 2)
    k, a = konto()
    assert frage(a, "GET", "/equity/account/info")[0] == 200
    code, _, kopf = frage(a, "GET", "/equity/account/info")
    assert code == 429 and 0 < int(kopf["x-ratelimit-reset"]) - time.time() < 4, (code, dict(kopf))
    assert k.zu_oft["GET /equity/account/info"] == 1
    time.sleep(2.1)
    assert frage(a, "GET", "/equity/account/info")[0] == 200
    print("OK 6: Zu viele Aufrufe -> 429 mit der Zeit, ab der es wieder geht")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and (len(sys.argv) < 2 or name in sys.argv[1:]):
            test()
    print("ALLE TESTS BESTANDEN")
