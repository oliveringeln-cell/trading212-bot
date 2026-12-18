"""Tests: Keine doppelten Orders, wenn die Antwort von Trading 212 verloren geht.
Nur Fake-Antworten (httpx.MockTransport), kein Netzwerk, kein Konto, kein echter API-Aufruf.
Start:  python tests/test_doppelte_orders.py   (aus dem Projektordner, venv aktiv)"""
import json, sys, pathlib, tempfile, time
from datetime import datetime, timezone
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import httpx

import app.trading212_client as tc
import app.broker_stop as bs
from app.trading212_client import OrderStatusUnknownError, Trading212Client

tc.time.sleep = lambda *_: None          # Wartezeiten im Test ueberspringen
Trading212Client.ORDER_CHECK_WAIT_S = 0.0


def jetzt_iso(offset_s: float = 0.0) -> str:
    return datetime.fromtimestamp(time.time() + offset_s, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"


class FakeBroker:
    """Spielt Trading 212 nach. `plan` legt fest, was bei jedem Order-POST passiert:
    "ok"       -> Order wird angelegt, Antwort kommt an
    "timeout"  -> Order wird angelegt, Antwort geht verloren (der gefaehrliche Fall)
    "lost"     -> Verbindung bricht ab, bevor die Order ankommt
    "429"      -> Broker lehnt wegen Rate-Limit ab, keine Order
    "504"      -> Gateway-Timeout, Order wird trotzdem angelegt
    """

    def __init__(self, plan, history_format="items", open_orders=None, history=None):
        self.plan = list(plan)
        self.orders = []                       # alle Orders, die beim "Broker" angekommen sind
        self.posts = 0                         # wie oft eine Order gesendet wurde
        self.deletes = 0
        self.delete_plan = []
        self.history_format = history_format
        self.extra_open = list(open_orders or [])
        self.extra_history = list(history or [])
        self.next_id = 1000

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST" and path.startswith("/api/v0/equity/orders/"):
            self.posts += 1
            what = self.plan.pop(0) if self.plan else "ok"
            if what == "429":
                return httpx.Response(429, headers={"x-ratelimit-reset": "1"}, json={"code": "TooManyRequests"})
            if what == "lost":
                raise httpx.ConnectError("Verbindung weg", request=request)
            data = json.loads(request.content)
            typ = path.rsplit("/", 1)[-1].upper()
            self.next_id += 1
            order = {"id": self.next_id, "ticker": data["ticker"], "quantity": data["quantity"], "type": typ,
                     "status": "FILLED" if typ == "MARKET" else "NEW", "creationTime": jetzt_iso()}
            if "stopPrice" in data:
                order["stopPrice"] = data["stopPrice"]
            self.orders.append(order)
            if what == "timeout":
                raise httpx.ReadTimeout("Antwort kam nicht", request=request)
            if what == "504":
                return httpx.Response(504, text="Gateway Timeout")
            return httpx.Response(200, json=order)
        if request.method == "GET" and path == "/api/v0/equity/orders":
            offen = [o for o in self.orders if o["type"] != "MARKET"]
            return httpx.Response(200, json=self.extra_open + offen)
        if request.method == "GET" and path == "/api/v0/equity/history/orders":
            markt = [o for o in self.orders if o["type"] == "MARKET"] + self.extra_history
            if self.history_format == "items":
                return httpx.Response(200, json={"items": [{"order": o, "fill": {}} for o in markt]})
            return httpx.Response(200, json={"seltsam": True})
        if request.method == "DELETE":
            self.deletes += 1
            what = self.delete_plan.pop(0) if self.delete_plan else "404"
            if what == "lost":
                raise httpx.ReadTimeout("Antwort kam nicht", request=request)
            return httpx.Response(404, json={"code": "NotFound"})
        return httpx.Response(404, json={"pfad": path})


def client_for(broker: FakeBroker) -> Trading212Client:
    c = Trading212Client("test-key", "test-secret", "https://demo.invalid/api/v0")
    c._client = httpx.Client(base_url="https://demo.invalid/api/v0", transport=httpx.MockTransport(broker.handler))
    return c


# ---------------------------------------------------------------- Tests
def test_1_timeout_order_angekommen():
    b = FakeBroker(["timeout"])
    res = client_for(b).place_market_order("AAPL_US_EQ", 2.5)
    assert b.posts == 1, f"Order wurde {b.posts}x gesendet, erwartet 1x"
    assert len(b.orders) == 1
    assert res.order_id == str(b.orders[0]["id"])
    print("OK 1: Timeout bei Market-Order, Order kam an -> keine zweite Order, gefundene Order zurueck")


def test_2_timeout_order_nicht_angekommen():
    b = FakeBroker(["lost", "ok"])
    res = client_for(b).place_market_order("AAPL_US_EQ", 2.5)
    assert b.posts == 2 and len(b.orders) == 1, (b.posts, b.orders)
    assert res.order_id == str(b.orders[0]["id"])
    print("OK 2: Timeout, Order nicht angekommen -> genau eine neue Order")


def test_3_rate_limit_wird_wiederholt():
    b = FakeBroker(["429", "ok"])
    res = client_for(b).place_market_order("AAPL_US_EQ", 1.0)
    assert b.posts == 2 and len(b.orders) == 1 and res.order_id == str(b.orders[0]["id"])
    print("OK 3: 429 -> wird wie bisher wiederholt")


def test_4_zweimal_verloren_kein_dritter_versuch():
    b = FakeBroker(["lost", "lost", "ok"])
    try:
        client_for(b).place_market_order("AAPL_US_EQ", 1.0)
        raise AssertionError("OrderStatusUnknownError erwartet")
    except OrderStatusUnknownError:
        pass
    assert b.posts == 2, f"{b.posts} Sendeversuche, hoechstens 2 erlaubt"
    print("OK 4: zweimal keine Antwort -> kein dritter Versuch, klarer Fehler")


def test_5_historie_unlesbar_kein_neuer_versuch():
    b = FakeBroker(["lost", "ok"], history_format="kaputt")
    try:
        client_for(b).place_market_order("AAPL_US_EQ", 1.0)
        raise AssertionError("OrderStatusUnknownError erwartet")
    except OrderStatusUnknownError:
        pass
    assert b.posts == 1 and not b.orders
    print("OK 5: Historie nicht lesbar -> im Zweifel keine zweite Order")


def test_6_stop_order_504_und_alte_orders():
    # Eine alte Stop-Order (vor 10 Minuten) mit gleicher Menge darf nicht als "unsere" gelten.
    alt = {"id": 1, "ticker": "AAPL_US_EQ", "quantity": -2.0, "type": "STOP", "stopPrice": 90.0,
           "creationTime": jetzt_iso(-600)}
    b = FakeBroker(["504"], open_orders=[alt])
    res = client_for(b).place_stop_order("AAPL_US_EQ", -2.0, 95.0)
    assert b.posts == 1 and res.order_id == str(b.orders[0]["id"]) and res.order_id != "1"
    print("OK 6: 504 bei Stop-Order -> angelegte Order gefunden, alte gleich grosse Order ignoriert")


def test_7_ohne_zeitstempel_unklar():
    passt = {"id": 7, "ticker": "AAPL_US_EQ", "quantity": 1.0, "type": "MARKET"}   # keine Zeit
    b = FakeBroker(["lost", "ok"], history=[passt])
    try:
        client_for(b).place_market_order("AAPL_US_EQ", 1.0)
        raise AssertionError("OrderStatusUnknownError erwartet")
    except OrderStatusUnknownError:
        pass
    assert b.posts == 1
    print("OK 7: passende Order ohne lesbare Zeit -> unklar, keine zweite Order")


def test_8_storno_wiederholt_nicht_gefunden_ist_ok():
    b = FakeBroker([])
    b.delete_plan = ["lost", "404"]
    client_for(b).cancel_order("55")            # darf keinen Fehler werfen
    assert b.deletes == 2
    b2 = FakeBroker([])
    b2.delete_plan = ["404"]
    try:
        client_for(b2).cancel_order("55")
        raise AssertionError("404 ohne vorherigen Verbindungsfehler muss weiter ein Fehler sein")
    except tc.Trading212ApiError:
        pass
    print("OK 8: Storno nach Verbindungsfehler wiederholt, 'nicht gefunden' gilt als storniert")


def test_9_broker_stop_uebernimmt_statt_doppelt():
    bs.time.sleep = lambda *_: None
    b = FakeBroker(["timeout"], history_format="kaputt")
    c = client_for(b)
    # Offene Orders sind beim ersten Nachsehen kurz nicht abrufbar -> Ergebnis unklar.
    orig = c.get_open_orders
    calls = {"n": 0}
    def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise tc.Trading212ApiError("kurz weg")
        return orig()
    c.get_open_orders = flaky
    guard = bs.BrokerStopGuard(c, pathlib.Path(tempfile.mkdtemp()) / "stops.json")
    assert guard.sync("AAPL_US_EQ", 2.0, 100.0, 110.0) == "error"
    assert len(b.orders) == 1                  # Stop liegt trotz Fehler beim Broker
    guard._last_try.clear()                    # 60-s-Sperre im Test ueberspringen
    assert guard.sync("AAPL_US_EQ", 2.0, 100.0, 110.0) == "placed"
    assert b.posts == 1, f"{b.posts} Stop-Orders gesendet, erwartet 1"
    assert guard.record("AAPL_US_EQ")["id"] == str(b.orders[0]["id"])
    print("OK 9: Broker-Stop unklar -> beim naechsten Mal vorhandenen Stop uebernommen, kein zweiter")


def test_10_engine_kein_markt_nachkauf_nach_unklarer_limit_order():
    import app.bot_engine as be
    be.notify = lambda *a, **k: None
    be.time.sleep = lambda *_: None

    class FakeClient:
        def __init__(self):
            self.market = 0
        def place_limit_order(self, *a, **k):
            raise OrderStatusUnknownError("unklar")
        def place_market_order(self, *a, **k):
            self.market += 1

    eng = be.BotEngine.__new__(be.BotEngine)   # ohne Konstruktor: nur _buy wird getestet
    eng.dry_run = False
    eng.client = FakeClient()
    eng._no_fill_until = {}
    s = {"entry_order_type": "limit", "desktop_notifications_enabled": False}
    assert eng._buy("AAPL_US_EQ", 1.0, 100.0, s) is None
    assert eng.client.market == 0, "nach unklarer Limit-Order darf keine Marktorder folgen"
    assert eng._no_fill_until["AAPL_US_EQ"] == float("inf")
    print("OK 10: Engine: unklare Limit-Order -> keine Marktorder hinterher, Ticker gesperrt")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("ALLE TESTS GEGEN DOPPELTE ORDERS BESTANDEN")
