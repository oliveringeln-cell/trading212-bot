"""Tests: Keine doppelten Orders, wenn die Antwort von Trading 212 verloren geht.
Regel (Review Dilara 2026-12-18): Eine Order geht hoechstens einmal raus. Nach einem unklaren Kauf ruhen alle
neuen Einstiege, bis ein Mensch nachgesehen hat.
Nur Fake-Antworten (httpx.MockTransport), kein Netzwerk, kein Konto, kein echter API-Aufruf.
Start:  python tests/test_doppelte_orders.py   (aus dem Projektordner, venv aktiv)"""
import json, sys, pathlib, tempfile, time
from datetime import datetime, timezone
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import httpx

import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import app.bot_engine as be
import app.broker_stop as bs
import app.trading212_client as tc
from app.state import BotState
from app.trading212_client import (AccountCash, OrderNotSentError, OrderResult, OrderStatusUnknownError, Position,
                                   Trading212ApiError, Trading212Client)

tc.time.sleep = lambda *_: None          # Wartezeiten im Test ueberspringen (gilt fuer alle Module, time ist dasselbe Modul)
Trading212Client.ORDER_CHECK_WAIT_S = 0.0
MELDUNGEN = []
be.notify = lambda titel, text, **k: MELDUNGEN.append((titel, text))


def jetzt_iso(offset_s: float = 0.0) -> str:
    return datetime.fromtimestamp(time.time() + offset_s, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"


class FakeBroker:
    """Spielt Trading 212 nach (Feldnamen wie in der API-Doku: createdAt, side, timeInForce).
    `plan` legt fest, was bei jedem Order-POST passiert:
    "ok"          -> Order wird angelegt, Antwort kommt an
    "timeout"     -> Order wird angelegt, Antwort geht verloren (der gefaehrliche Fall)
    "weg"         -> Antwort geht verloren, die Order kam auch nicht an
    "keine_verb"  -> Verbindung kommt gar nicht erst zustande, es geht nichts raus
    "429"         -> Broker lehnt wegen Rate-Limit ab, keine Order
    "504"         -> Gateway-Timeout, Order wird trotzdem angelegt
    "muell"       -> Order wird angelegt, Antwort ist kein lesbares JSON
    "ohne_id"     -> Order wird angelegt, Antwort enthaelt keine Order-ID
    """

    def __init__(self, plan, history_format="items", open_orders=None, history=None, zeitfeld="createdAt"):
        self.plan = list(plan)
        self.orders = []                       # alle Orders, die beim "Broker" angekommen sind
        self.posts = 0                         # wie oft eine Order gesendet wurde
        self.deletes = 0
        self.delete_plan = []
        self.history_format = history_format
        self.extra_open = list(open_orders or [])
        self.extra_history = list(history or [])
        self.zeitfeld = zeitfeld
        self.next_id = 1000

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST" and path.startswith("/api/v0/equity/orders/"):
            self.posts += 1
            what = self.plan.pop(0) if self.plan else "ok"
            if what == "429":
                return httpx.Response(429, headers={"x-ratelimit-reset": "1"}, json={"code": "TooManyRequests"})
            if what == "keine_verb":
                raise httpx.ConnectError("Verbindung kam nicht zustande", request=request)
            if what == "weg":
                raise httpx.ReadTimeout("Antwort kam nicht", request=request)
            data = json.loads(request.content)
            typ = path.rsplit("/", 1)[-1].upper()
            self.next_id += 1
            order = {"id": self.next_id, "ticker": data["ticker"], "quantity": abs(data["quantity"]), "type": typ,
                     "side": "SELL" if data["quantity"] < 0 else "BUY",
                     "status": "FILLED" if typ == "MARKET" else "NEW", self.zeitfeld: jetzt_iso()}
            if "stopPrice" in data:
                order["stopPrice"] = data["stopPrice"]
            self.orders.append(order)
            if what == "timeout":
                raise httpx.ReadTimeout("Antwort kam nicht", request=request)
            if what == "504":
                return httpx.Response(504, text="Gateway Timeout")
            if what == "muell":
                return httpx.Response(200, text="<html>kein json</html>")
            if what == "ohne_id":
                return httpx.Response(200, json={"status": "NEW"})
            return httpx.Response(200, json=order)
        if request.method == "GET" and path == "/api/v0/equity/orders":
            offen = [o for o in self.orders if o["type"] != "MARKET"]
            return httpx.Response(200, json=self.extra_open + offen)
        if request.method == "GET" and path == "/api/v0/equity/history/orders":
            markt = [o for o in self.orders if o["type"] == "MARKET"] + self.extra_history
            if self.history_format == "items":
                return httpx.Response(200, json={"items": [{"order": o, "fill": {}} for o in markt], "nextPagePath": None})
            return httpx.Response(200, json={"seltsam": True})
        if request.method == "DELETE":
            self.deletes += 1
            what = self.delete_plan.pop(0) if self.delete_plan else "404"
            if what == "weg":
                raise httpx.ReadTimeout("Antwort kam nicht", request=request)
            return httpx.Response(404, json={"code": "NotFound"})
        return httpx.Response(404, json={"pfad": path})


def client_for(broker: FakeBroker) -> Trading212Client:
    c = Trading212Client("test-key", "test-secret", "https://demo.invalid/api/v0")
    c._client = httpx.Client(base_url="https://demo.invalid/api/v0", transport=httpx.MockTransport(broker.handler))
    return c


def erwarte(fehlerklasse, fn, *args):
    try:
        fn(*args)
    except fehlerklasse as exc:
        assert type(exc) is fehlerklasse, f"{type(exc).__name__} statt {fehlerklasse.__name__}"
        return exc
    raise AssertionError(f"{fehlerklasse.__name__} erwartet")


# ================================================================ Client: hoechstens einmal senden
def test_01_timeout_order_angekommen():
    for feld in ("createdAt", "creationTime"):          # neuer und alter Feldname der API
        b = FakeBroker(["timeout"], zeitfeld=feld)
        res = client_for(b).place_market_order("AAPL_US_EQ", 2.5)
        assert b.posts == 1, f"Order wurde {b.posts}x gesendet, erwartet 1x"
        assert len(b.orders) == 1 and res.order_id == str(b.orders[0]["id"])
    print("OK 1: Antwort verloren, Order kam an -> gefunden, nicht noch einmal gesendet")


def test_02_nicht_gefunden_heisst_nicht_nochmal_senden():
    b = FakeBroker(["weg", "ok"])
    exc = erwarte(OrderStatusUnknownError, client_for(b).place_market_order, "AAPL_US_EQ", 2.5)
    assert b.posts == 1 and "nicht gefunden" in str(exc), (b.posts, str(exc))
    print("OK 2: Antwort verloren, Order nicht zu finden -> trotzdem kein zweites Senden, Fehler 'unklar'")


def test_03_rate_limit_wird_wiederholt():
    b = FakeBroker(["429", "ok"])
    res = client_for(b).place_market_order("AAPL_US_EQ", 1.0)
    assert b.posts == 2 and len(b.orders) == 1 and res.order_id == str(b.orders[0]["id"])
    b = FakeBroker(["429"] * 5)
    erwarte(OrderNotSentError, client_for(b).place_market_order, "AAPL_US_EQ", 1.0)
    assert not b.orders and b.posts == 3
    print("OK 3: 429 -> Wiederholung wie bisher, danach 'sicher nicht gesendet'")


def test_04_keine_verbindung_genau_ein_zweiter_versuch():
    b = FakeBroker(["keine_verb", "ok"])
    res = client_for(b).place_market_order("AAPL_US_EQ", 1.0)
    assert b.posts == 2 and len(b.orders) == 1 and res.order_id == str(b.orders[0]["id"])
    b = FakeBroker(["keine_verb", "keine_verb", "ok"])
    erwarte(OrderNotSentError, client_for(b).place_market_order, "AAPL_US_EQ", 1.0)
    assert b.posts == 2 and not b.orders
    b = FakeBroker(["keine_verb", "weg", "ok"])          # zweiter Versuch geht raus, Antwort fehlt -> unklar, Schluss
    erwarte(OrderStatusUnknownError, client_for(b).place_market_order, "AAPL_US_EQ", 1.0)
    assert b.posts == 2
    print("OK 4: Verbindung kam nie zustande -> genau ein zweiter Versuch, dann 'sicher nicht gesendet'")


def test_05_historie_unlesbar():
    b = FakeBroker(["weg", "ok"], history_format="kaputt")
    exc = erwarte(OrderStatusUnknownError, client_for(b).place_market_order, "AAPL_US_EQ", 1.0)
    assert b.posts == 1 and "nicht pruefbar" in str(exc)
    print("OK 5: Historie nicht lesbar -> unklar, kein zweites Senden")


def test_06_stop_order_504_und_alte_orders():
    alt = {"id": 1, "ticker": "AAPL_US_EQ", "quantity": 2.0, "side": "SELL", "type": "STOP", "stopPrice": 90.0,
           "createdAt": jetzt_iso(-600)}                 # 10 Minuten alt: nicht unsere
    storniert = {**alt, "id": 2, "status": "CANCELLED", "createdAt": jetzt_iso(-20)}   # gerade ersetzt: nicht aktiv
    b = FakeBroker(["504"], open_orders=[alt, storniert])
    res = client_for(b).place_stop_order("AAPL_US_EQ", -2.0, 95.0)
    assert b.posts == 1 and res.order_id == str(b.orders[0]["id"]) and res.order_id not in ("1", "2")
    print("OK 6: 504 bei Stop-Order -> eigene Order gefunden, alte und stornierte ignoriert")


def test_07_ohne_zeitstempel_unklar():
    passt = {"id": 7, "ticker": "AAPL_US_EQ", "quantity": 1.0, "side": "BUY", "type": "MARKET"}   # keine Zeit
    b = FakeBroker(["weg", "ok"], history=[passt])
    erwarte(OrderStatusUnknownError, client_for(b).place_market_order, "AAPL_US_EQ", 1.0)
    assert b.posts == 1
    print("OK 7: passende Order ohne lesbare Zeit -> unklar")


def test_08_kauf_und_verkauf_nicht_verwechseln():
    # Gerade erst gekauft, jetzt Verkauf derselben Menge mit verlorener Antwort: Der Kauf darf nicht als Verkauf gelten.
    kauf = {"id": 8, "ticker": "AAPL_US_EQ", "quantity": 3.0, "side": "BUY", "type": "MARKET", "status": "FILLED",
            "createdAt": jetzt_iso(-30)}
    b = FakeBroker(["weg"], history=[kauf])
    erwarte(OrderStatusUnknownError, client_for(b).place_market_order, "AAPL_US_EQ", -3.0)
    ohne_side = {k: v for k, v in kauf.items() if k != "side"}      # Richtung nicht erkennbar -> auch nicht "gefunden"
    b = FakeBroker(["weg"], history=[ohne_side])
    erwarte(OrderStatusUnknownError, client_for(b).place_market_order, "AAPL_US_EQ", -3.0)
    print("OK 8: Kauf derselben Menge kurz vorher gilt nicht als der gesuchte Verkauf")


def test_08b_zwei_gleich_grosse_orders_nacheinander():
    # Der Bot verkauft die Haelfte, gleich darauf der Kill-Switch genauso viele Stuecke. Kam die zweite nie an, ist die erste nicht die Antwort.
    for erste in ("ok", "timeout"):                     # ihre Nummer stand in der Antwort oder kam aus der Suche
        b = FakeBroker([erste, "weg", "timeout"])
        c = client_for(b)
        nr = c.place_market_order("AAPL_US_EQ", -3.0).order_id
        erwarte(OrderStatusUnknownError, c.place_market_order, "AAPL_US_EQ", -3.0)
        dritte = c.place_market_order("AAPL_US_EQ", -3.0).order_id      # die kam an: gefunden wird sie, nicht die erste
        assert nr == str(b.orders[0]["id"]) and dritte == str(b.orders[1]["id"]), (nr, dritte, b.orders)
    b = FakeBroker(["ok", "weg"])                        # genauso bei Stop-Orders, die noch offen in der Liste stehen
    c = client_for(b)
    c.place_stop_order("AAPL_US_EQ", -3.0, 90.0)
    erwarte(OrderStatusUnknownError, c.place_stop_order, "AAPL_US_EQ", -3.0, 90.0)
    print("OK 8b: Eine Order, die der Bot schon kennt, gilt nicht als Antwort auf die naechste gleich grosse")


def test_09_antwort_unlesbar_oder_ohne_id():
    for was in ("muell", "ohne_id"):
        b = FakeBroker([was])
        res = client_for(b).place_limit_order("AAPL_US_EQ", 1.0, 100.0)
        assert b.posts == 1 and res.order_id == str(b.orders[0]["id"]), was
    print("OK 9: Antwort unlesbar oder ohne Order-ID -> Order beim Broker gefunden")


def test_10_storno_nicht_gefunden_heisst_nur_nicht_mehr_offen():
    """404 kommt nach einem gelungenen Storno genauso wie nach einer Ausfuehrung. Der Client darf daraus kein "storniert" machen."""
    for plan in (["weg", "404"], ["404"]):
        b = FakeBroker([])
        b.delete_plan = list(plan)
        try:
            client_for(b).cancel_order("55")
            raise SystemExit(f"{plan}: 404 muss beim Aufrufer ankommen")
        except Trading212ApiError as exc:
            assert exc.status_code == 404 and b.deletes == len(plan)
    print("OK 10: Storno nach Verbindungsfehler wiederholt, 'nicht gefunden' heisst nur: nicht mehr offen")


# ================================================================ Broker-Stop
def test_11_broker_stop_uebernimmt_statt_doppelt():
    b = FakeBroker(["timeout"], history_format="kaputt")
    c = client_for(b)
    orig, calls = c.get_open_orders, {"n": 0}
    def flaky():                                 # erst leer (noch kein Stop), dann kurz weg, dann normal
        calls["n"] += 1
        if calls["n"] == 2:
            raise Trading212ApiError("kurz weg")
        return orig()
    c.get_open_orders = flaky
    datei = pathlib.Path(tempfile.mkdtemp()) / "stops.json"
    guard = bs.BrokerStopGuard(c, datei)
    assert guard.sync("AAPL_US_EQ", 2.0, 100.0, 110.0) == "error"
    assert len(b.orders) == 1                    # Stop liegt trotz Fehler beim Broker
    guard._last_try.clear()                      # 60-s-Sperre im Test ueberspringen
    assert guard.sync("AAPL_US_EQ", 2.0, 100.0, 110.0) == "placed"
    assert b.posts == 1, f"{b.posts} Stop-Orders gesendet, erwartet 1"
    assert guard.record("AAPL_US_EQ")["id"] == str(b.orders[0]["id"])
    # Neustart mit verlorener Merk-Datei: vorhandener Stop wird gefunden, kein zweiter gesetzt
    datei.unlink()
    neu = bs.BrokerStopGuard(client_for(b), datei)
    assert neu.sync("AAPL_US_EQ", 2.0, 100.0, 110.0) == "placed" and b.posts == 1
    assert neu.record("AAPL_US_EQ")["id"] == str(b.orders[0]["id"])
    print("OK 11: Broker-Stop unklar oder Merk-Datei weg -> vorhandener Stop uebernommen, kein zweiter")


# ================================================================ Engine
class FakeClient:
    """Broker fuer die Engine: `limit` = was beim Senden der Limit-Order passiert, `fuellt` = Order wird ausgefuehrt."""
    server, schluessel = "demo.trading212.com", "test"
    def __init__(self, limit=None, fuellt=True):
        self.limit, self.fuellt = limit, fuellt
        self.gesendet, self.markt, self.storno = [], 0, 0
        self.pos = {}
        self.pos_fehler = 0          # so viele Positions-Abfragen schlagen fehl
        self.storno_fehler = False
    def place_limit_order(self, ticker, qty, preis, **k):
        self.gesendet.append(ticker)
        if self.limit is not None:
            raise self.limit
        if self.fuellt:
            self.pos[ticker] = qty
        return OrderResult(order_id=f"L{len(self.gesendet)}", status="NEW", raw={})
    def place_market_order(self, ticker, qty):
        self.markt += 1
        self.pos[ticker] = self.pos.get(ticker, 0) + qty
        return OrderResult(order_id="M1", status="FILLED", raw={})
    def cancel_order(self, oid):
        self.storno += 1
        if self.storno_fehler:
            raise Trading212ApiError("Storno ging nicht")
    def get_portfolio(self):
        return [Position(t, q, 100.0, 100.0, 0.0, {}) for t, q in self.pos.items()]
    def get_position(self, ticker):
        if self.pos_fehler > 0:
            self.pos_fehler -= 1
            raise Trading212ApiError("Netz weg")
        return next((p for p in self.get_portfolio() if p.ticker == ticker), None)
    def get_account_info(self):
        return {"id": 1, "currencyCode": "EUR"}
    def get_account_cash(self):
        return AccountCash(free=1000.0, total=1000.0, invested=0.0, ppl=0.0, result=0.0, raw={})
    def get_open_orders(self):
        return []
    def get_order_history(self, limit=20):
        return {"items": []}


S = {"entry_order_type": "limit", "entry_fill_timeout_seconds": 4, "desktop_notifications_enabled": False}


def engine(client, ordner=None):
    ordner = ordner or pathlib.Path(tempfile.mkdtemp())
    be.JOURNAL_DB_FILE = ordner / "journal.db"
    return be.BotEngine(client, BotState(), lambda: S, lambda: [], dry_run=False), ordner


def test_12_unklarer_kauf_sperrt_alle_einstiege_bis_ein_mensch_freigibt():
    MELDUNGEN.clear()
    c = FakeClient(limit=OrderStatusUnknownError("unklar"))
    e, ordner = engine(c)
    assert e._buy("AAPL_US_EQ", 1.0, 100.0, S) is None
    assert c.markt == 0, "nach unklarer Limit-Order darf keine Marktorder folgen"
    assert MELDUNGEN and "unklar" in MELDUNGEN[0][0]
    # anderer Titel, gleicher Durchlauf: auch gesperrt
    c.limit = None
    assert e._buy("MSFT_US_EQ", 1.0, 100.0, S) is None and c.gesendet == ["AAPL_US_EQ"]
    assert e._order_unklar_sperre(S, []) is True
    # Neustart: Sperre gilt weiter
    e2, _ = engine(c, ordner)
    assert e2._order_unklar_sperre(S, []) is True and e2._buy("MSFT_US_EQ", 1.0, 100.0, S) is None
    # Freigabe durch den Menschen: Datei loeschen
    (ordner / "order_unklar.json").unlink()
    for x in (e, e2):
        assert x._order_unklar_sperre(S, []) is False
    assert e2._buy("MSFT_US_EQ", 1.0, 100.0, S)[1] == 1.0
    print("OK 12: unklarer Kauf -> keine Marktorder, ALLE Einstiege gesperrt, auch nach Neustart, bis die Datei weg ist")


def test_13_freigabe_per_wert_und_kaputte_datei():
    c = FakeClient(limit=OrderStatusUnknownError("unklar"))
    e, ordner = engine(c)
    e._buy("AAPL_US_EQ", 1.0, 100.0, S)
    datei = ordner / "order_unklar.json"
    info = json.loads(datei.read_text(encoding="utf-8"))
    for schreibweise in ("utf-8", "utf-8-sig"):       # mit "-sig" speichern manche Windows-Editoren
        datei.write_text(json.dumps({**info, "gesperrt": False}), encoding=schreibweise)
        assert e._order_unklar_sperre(S, []) is False, schreibweise
    datei.write_text("{kaputt", encoding="utf-8")
    assert e._order_unklar_sperre(S, []) is True, "unlesbare Datei muss sperren, nicht freigeben"
    print("OK 13: Freigabe auch ueber \"gesperrt\": false, kaputte Datei sperrt")


def test_14_datei_nicht_schreibbar_heisst_nicht_kaufen():
    c = FakeClient(limit=OrderStatusUnknownError("unklar"))
    e, ordner = engine(c)
    e._order_unklar_datei = lambda: ordner / "gibt" / "es" / "nicht" / "order_unklar.json"
    assert e._buy("AAPL_US_EQ", 1.0, 100.0, S) is None and not c.gesendet and c.markt == 0
    assert e._order_unklar_sperre(S, []) is False, "es ging nichts raus, also ist auch nichts unklar"
    e._order_status_unknown("AAPL_US_EQ", OrderStatusUnknownError("unklar"), S)      # unklar und nicht speicherbar
    assert e._order_unklar_sperre(S, []) is True and e._buy("MSFT_US_EQ", 1.0, 100.0, S) is None and not c.gesendet
    print("OK 14: Datei nicht schreibbar -> gar nicht erst kaufen. Eine Sperre gilt dann aus dem Speicher (bis zum Neustart)")


def test_15_nicht_gesendet_ist_kein_drama():
    c = FakeClient(limit=OrderNotSentError("kein Netz"))
    e, _ = engine(c)
    assert e._buy("AAPL_US_EQ", 1.0, 100.0, S) is None
    assert c.markt == 0, "kein Netz ist kein Grund fuer eine Marktorder ohne Preisgrenze"
    assert e._order_unklar_sperre(S, []) is False
    c.limit = None
    assert e._buy("AAPL_US_EQ", 1.0, 100.0, S)[1] == 1.0
    print("OK 15: sicher nicht gesendet -> kein Kauf, keine Sperre, spaeter neuer Versuch")


def test_16_abfrage_bricht_nach_angenommener_order_ab():
    # Kurzer Aussetzer: Order wurde ausgefuehrt, die ersten Abfragen scheitern -> Kauf wird trotzdem erkannt
    c = FakeClient(); c.pos_fehler = 2
    e, _ = engine(c)
    r = e._buy("AAPL_US_EQ", 1.0, 100.0, S)
    assert r is not None and r[1] == 1.0
    assert e._order_unklar_sperre(S, []) is True, "gesperrt, bis der Kauf im Journal steht"
    e._kauf_ins_journal(S, ticker="AAPL_US_EQ", yf_symbol="AAPL", quantity=r[1], entry_price=r[2], entry_reason=r[3],
                        stop_loss=90.0, take_profit=130.0, t212_entry_order_id=r[0])
    assert e._order_unklar_sperre(S, []) is False
    # Dauerhaft weg: Order liegt evtl. beim Broker -> stornieren, sperren, nichts nachkaufen
    c = FakeClient(); c.pos_fehler = 99
    e, _ = engine(c)
    assert e._buy("AAPL_US_EQ", 1.0, 100.0, S) is None
    assert c.storno == 1 and e._order_unklar_sperre(S, []) is True
    print("OK 16: Netz bricht nach angenommener Order ab -> erkannt oder gesperrt, nie vergessen")


def test_17_storno_scheitert_und_keine_position():
    c = FakeClient(fuellt=False); c.storno_fehler = True
    e, _ = engine(c)
    assert e._buy("AAPL_US_EQ", 1.0, 100.0, S) is None and e._order_unklar_sperre(S, []) is True
    # normaler Fall zum Vergleich: Storno klappt -> gesperrt nur bis zum Nachsehen im naechsten Durchlauf, keine Meldung
    MELDUNGEN.clear()
    c = FakeClient(fuellt=False)
    e, _ = engine(c)
    assert e._buy("AAPL_US_EQ", 1.0, 100.0, S) is None and e._order_unklar_sperre(S, []) is True
    assert e._no_fill_until["AAPL_US_EQ"] > time.time()
    e._kauf_nachsehen([], S)
    assert e._order_unklar_sperre(S, []) is True, "nur Sekunden nach dem Storno ist es noch nicht sicher"
    e._kaufsperre_aendern(storniert=time.time() - 60)
    e._kauf_nachsehen([], S)
    assert e._order_unklar_sperre(S, []) is False and len(MELDUNGEN) == 1 and "Kein Einstieg" in MELDUNGEN[0][0], MELDUNGEN
    print("OK 17: Order nicht stornierbar und keine Position -> gesperrt. Normales Storno -> eine Minute spaeter geht es weiter")


def test_18_erinnerung_nennt_position_ohne_stop():
    MELDUNGEN.clear()
    c = FakeClient(limit=OrderStatusUnknownError("unklar"))
    e, _ = engine(c)
    e._buy("AAPL_US_EQ", 1.0, 100.0, S)
    e._order_unklar_erinnert = time.time() - 7 * 3600
    c.pos["AAPL_US_EQ"] = 1.0
    e._order_unklar_sperre(S, c.get_portfolio())
    assert "OHNE Eintrag im Journal" in MELDUNGEN[-1][1], MELDUNGEN[-1]
    n = len(MELDUNGEN)
    e._order_unklar_sperre(S, c.get_portfolio())
    assert len(MELDUNGEN) == n, "nicht in jedem Durchlauf erinnern"
    print("OK 18: Erinnerung nennt die unbekannte Position, aber nur alle 6 Stunden")


def test_19_sperre_wirkt_im_ganzen_durchlauf():
    """_tick mit Swing-Modus: gesperrt heisst trading_paused=True, offene Trades werden weiter verwaltet."""
    c = FakeClient()
    e, ordner = engine(c)
    gesehen = []
    e._tick_swing = lambda settings, pos, eq, cash, paused: gesehen.append(paused)
    st = {**S, "strategy_mode": "swing", "daily_drawdown_limit_pct": 3.0, "equity_kill_pct": 10.0}
    e.risk_manager.settings = st
    e._tick(st)
    (ordner / "order_unklar.json").write_text(json.dumps({"gesperrt": True, "ticker": "X"}), encoding="utf-8")
    e._tick(st)
    assert gesehen == [False, True], gesehen
    print("OK 19: Sperre wirkt im Durchlauf wie eine Pause fuer neue Einstiege")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("ALLE TESTS GEGEN DOPPELTE ORDERS BESTANDEN")
