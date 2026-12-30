"""Tests: Was geht wirklich an Trading 212, und was passiert, wenn die Verbindung hakt?
Echter Client vor einem nachgebauten Broker (tests/bot_hilfen.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_orders.py   (aus dem Projektordner, venv aktiv)"""
import json

import httpx
from bot_hilfen import UHR, Broker, alle, fehler, nah, tc

from app.trading212_client import OrderNotSentError, OrderStatusUnknownError, Trading212ApiError

AAA = "AAA_US_EQ"


def aufbau(kurs: float = 100.0):
    b = Broker()
    b.neu(AAA, kurs, schritt=0.000001)
    return b, b.client()


def zeiten(b: Broker, pfad: str) -> list:
    """Wann (in Sekunden seit der ersten) kamen die Anfragen an diese Adresse?"""
    alle_ = [t for t, _, p, _ in b.anfragen if p.endswith(pfad)]
    return [round(t - alle_[0], 3) for t in alle_]


# ================================================================ Was wird gesendet?
def test_01_orders_kommen_genau_so_an():
    """Kauf, Verkauf, Limit und Stop kommen mit richtiger Menge, Richtung, Preis und Gueltigkeit an"""
    b, c = aufbau()
    r = c.place_market_order(AAA, 1.2345674)
    assert b.gesendet == [("market", {"ticker": AAA, "quantity": 1.234567})], b.gesendet
    assert r.order_id == "5000" and r.status == "FILLED" and b.menge(AAA) == 1.234567
    c.place_market_order(AAA, -1.234567)
    assert b.gesendet[-1] == ("market", {"ticker": AAA, "quantity": -1.234567}) and b.menge(AAA) == 0
    r = c.place_limit_order(AAA, 0.1234564, 99.12346)
    assert b.gesendet[-1] == ("limit", {"ticker": AAA, "quantity": 0.123456, "limitPrice": 99.1235, "timeValidity": "DAY"})
    assert r.status == "NEW", "Limit unter dem Kurs: Order liegt offen im Markt"
    c.place_market_order(AAA, 2.0)
    c.place_stop_order(AAA, -1.2345674, 95.12346)
    assert b.gesendet[-1] == ("stop", {"ticker": AAA, "quantity": -1.234567, "stopPrice": 95.1235,
                                       "timeValidity": "GOOD_TILL_CANCEL"}), "Stop muss bis zum Widerruf gelten, nicht nur heute"
    assert len(b.gesendet) == 5, "jede Order genau einmal"


def test_02_ablehnung_wird_nicht_wiederholt():
    """Lehnt der Broker eine Order ab (Fehler 400), geht sie kein zweites Mal raus und der Grund ist lesbar"""
    b, c = aufbau()
    exc = fehler(Trading212ApiError, c.place_market_order, AAA, -5.0)          # Verkauf ohne Bestand
    assert exc.status_code == 400 and exc.payload == {"code": "selling-equity-not-owned"} and "not-owned" in str(exc)
    assert len(b.gesendet) == 1 and not b.orders
    b.stoere("POST", "/market", (499, "kein json"))
    exc = fehler(Trading212ApiError, c.place_market_order, AAA, 1.0)
    assert exc.payload == "kein json" and exc.status_code == 499 and len(b.gesendet) == 2


# ================================================================ Antwort verloren: nachsehen statt nochmal senden
def test_03_antwort_weg_order_gefunden():
    """Antwort verloren: Der Bot wartet kurz, findet die Order beim Broker und sendet nicht noch einmal"""
    for art, senden in (("market", lambda c: c.place_market_order(AAA, 2.5)),       # steht nur in der Historie
                        ("limit", lambda c: c.place_limit_order(AAA, 2.5, 90.0))):  # liegt noch offen
        b, c = aufbau()
        b.historie_nach_s = 2.5                                                     # Broker zeigt sie erst verspaetet
        b.stoere("POST", art, "antwort_weg")
        r = senden(c)
        assert r.order_id == "5000" and len(b.gesendet) == 1, art
        gewartet = b.anfragen[1][0] - b.anfragen[0][0]
        assert 2.5 <= gewartet <= 3.5, f"nach etwa 3 Sekunden nachsehen, nicht nach {gewartet}"


def test_04_serverfehler_und_leere_antwort_sind_unklar():
    """Serverfehler (500 und hoeher), leere oder unlesbare Antwort: gilt als unklar, nie als 'nicht gekauft'"""
    for was in (500, 502, 504, lambda: httpx.Response(200, text="<html>"), lambda: httpx.Response(200, json={"status": "NEW"}),
                lambda: httpx.Response(200, json=["?"]), lambda: httpx.Response(204)):
        b, c = aufbau()
        b.stoere("POST", "market", was)
        exc = fehler(OrderStatusUnknownError, c.place_market_order, AAA, 2.5)
        assert "nicht gefunden" in str(exc) and len(b.gesendet) == 1, str(exc)


def test_05_keine_verbindung_ein_zweiter_versuch():
    """Kam die Verbindung nie zustande, gibt es nach kurzer Pause genau einen zweiten Versuch"""
    b, c = aufbau()
    b.stoere("POST", "market", "keine_verbindung")
    assert c.place_market_order(AAA, 1.0).order_id == "5000" and b.menge(AAA) == 1.0
    assert 2.5 <= zeiten(b, "market")[1] <= 3.5
    b, c = aufbau()
    b.stoere("POST", "market", "keine_verbindung", mal=9)
    fehler(OrderNotSentError, c.place_market_order, AAA, 1.0)
    assert len(b.gesendet) == 2 and not b.orders


def test_06_rate_limit_bei_orders():
    """Zu viele Anfragen (429): bis zu 3 Versuche, danach steht fest, dass keine Order angelegt wurde"""
    b, c = aufbau()
    b.stoere("POST", "market", 429, mal=2)
    assert c.place_market_order(AAA, 1.0).order_id == "5000" and len(b.gesendet) == 3 and len(b.orders) == 1
    b, c = aufbau()
    b.stoere("POST", "market", 429, mal=9)
    exc = fehler(OrderNotSentError, c.place_market_order, AAA, 1.0)
    assert exc.status_code == 429 and len(b.gesendet) == 3 and not b.orders


# ================================================================ Ist das unsere Order?
def suche(menge: float, eintrag, liste: str = "historie", art: str = "market") -> str:
    """Order geht verloren, beim Broker steht nur `eintrag`. Haelt der Bot ihn fuer seine Order?"""
    b, c = aufbau()
    b.stoere("POST", art, "verschluckt")
    adresse = "/equity/orders" if liste == "offen" else "/equity/history/orders"
    b.stoere("GET", adresse, lambda: httpx.Response(200, json=[eintrag] if liste == "offen" else {"items": [eintrag]}))
    try:
        r = c.place_market_order(AAA, menge) if art == "market" else c.place_stop_order(AAA, menge, 90.0)
        assert r.order_id == "77"
        return "gefunden"
    except OrderStatusUnknownError as exc:
        return "nicht gefunden" if "nicht gefunden" in str(exc) else "unklar"
    finally:
        assert len(b.gesendet) == 1, "nie ein zweites Mal senden"


def zeit(vor_s: float) -> str:
    """Zeitstempel, vom Sendezeitpunkt aus gesehen `vor_s` Sekunden frueher."""
    t = UHR.jetzt - vor_s
    return tc.datetime.fromtimestamp(t, tc.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"


def test_07_eigene_order_wiedererkennen():
    """Nur Titel, Art, Menge, Richtung und Zeit zusammen machen eine Order zu 'unserer'. Im Zweifel: unklar"""
    def kauf(**x):
        return {"id": 77, "ticker": AAA, "type": "MARKET", "side": "BUY", "status": "FILLED", "quantity": 2.5,
                "createdAt": zeit(0), **x}
    ohne = lambda *weg, **x: {k: v for k, v in kauf(**x).items() if k not in weg}
    faelle = [
        # Kauf von 2,5 Stueck gesucht
        (2.5, kauf(), "gefunden"),
        (2.5, kauf(ticker="BBB_US_EQ"), "nicht gefunden"),
        (2.5, "kein Eintrag", "nicht gefunden"),
        (2.5, kauf(status="CANCELLED"), "nicht gefunden"),
        (2.5, kauf(status="cancelling"), "nicht gefunden"),
        (2.5, kauf(status="REJECTED"), "nicht gefunden"),
        (2.5, ohne("status"), "gefunden"),
        (2.5, kauf(type="LIMIT"), "nicht gefunden"),
        (2.5, kauf(type="market"), "gefunden"),
        (2.5, ohne("type"), "gefunden"),
        (2.5, kauf(quantity=2.500002), "nicht gefunden"),
        (2.5, kauf(quantity=2.4), "nicht gefunden"),
        (2.5, kauf(quantity=2.5000005), "gefunden"),            # Rundungsrest
        (2.5, ohne("quantity", orderedQuantity=2.5), "gefunden"),
        (2.5, ohne("quantity"), "unklar"),
        (2.5, kauf(quantity="viel"), "unklar"),
        (2.5, kauf(side="SELL"), "nicht gefunden"),
        (2.5, ohne("side"), "gefunden"),
        (2.5, ohne("side", quantity=-2.5), "nicht gefunden"),
        (2.5, ohne("createdAt"), "unklar"),
        (2.5, kauf(createdAt="gestern"), "unklar"),
        (2.5, ohne("createdAt", creationTime=zeit(0)), "gefunden"),
        (2.5, ohne("createdAt", dateCreated=zeit(0)), "gefunden"),
        (2.5, kauf(createdAt=zeit(120)), "gefunden"),           # Uhren duerfen 2 Minuten auseinanderliegen
        (2.5, kauf(createdAt=zeit(120.5)), "nicht gefunden"),
        # Verkauf von 2,5 Stueck gesucht
        (-2.5, kauf(side="SELL"), "gefunden"),
        (-2.5, kauf(side="sell", quantity=-2.5), "gefunden"),
        (-2.5, kauf(), "nicht gefunden"),                       # das war der Kauf
        (-2.5, ohne("side", quantity=-2.5), "gefunden"),
        (-2.5, ohne("side"), "unklar"),                         # Richtung nicht erkennbar
        # Bruchstuecke (unter 1 Stueck) nach denselben Regeln
        (0.5, kauf(quantity=0.5), "gefunden"),
        (0.5, ohne("side", quantity=-0.5), "nicht gefunden"),
        (-0.5, kauf(side="SELL", quantity=0.5), "gefunden"),
        (-0.5, ohne("side", quantity=0.5), "unklar"),
    ]
    jetzt = UHR.jetzt
    for menge, eintrag, soll in faelle:
        for verpackt in (False, True):                          # je nach API-Version unter "order" verpackt
            UHR.jetzt = jetzt
            ist = suche(menge, {"order": eintrag, "fill": {}} if verpackt else eintrag)
            assert ist == soll, (menge, eintrag, verpackt, ist, soll)


def test_08_offene_orders_zaehlen_mit():
    """Auch in der Liste der offenen Orders wird gesucht, mit denselben Regeln"""
    stop = {"id": 77, "ticker": AAA, "type": "STOP", "side": "SELL", "status": "NEW", "quantity": 2.5, "createdAt": zeit(0)}
    jetzt = UHR.jetzt
    for eintrag, soll in ((stop, "gefunden"), ({**stop, "createdAt": None}, "unklar"),
                          ({**stop, "status": "CANCELLED"}, "nicht gefunden")):
        UHR.jetzt = jetzt
        assert suche(-2.5, eintrag, liste="offen", art="stop") == soll, eintrag


def test_09_listen_nicht_lesbar_heisst_unklar():
    """Kann der Bot beim Broker nicht nachsehen, meldet er 'nicht pruefbar' statt 'nicht gefunden'"""
    kaputt = [("/equity/orders", 500), ("/equity/orders", lambda: httpx.Response(200, json={"a": 1})),
              ("/equity/history/orders", 500), ("/equity/history/orders", lambda: httpx.Response(200, json={"a": 1}))]
    for adresse, was in kaputt:
        b, c = aufbau()
        b.stoere("POST", "market", "verschluckt")
        b.stoere("GET", adresse, was)
        assert "nicht pruefbar" in str(fehler(OrderStatusUnknownError, c.place_market_order, AAA, 1.0)), adresse
    # andere Formate der Historie sind lesbar
    treffer = {"id": 77, "ticker": AAA, "type": "MARKET", "side": "BUY", "quantity": 1.0, "createdAt": zeit(0)}
    for daten in ([treffer], {"data": [treffer]}, {"items": [{"id": 1}, treffer]}):
        b, c = aufbau()
        b.stoere("POST", "market", "verschluckt")
        b.stoere("GET", "/equity/history/orders", lambda: httpx.Response(200, json=daten))
        assert c.place_market_order(AAA, 1.0).order_id == "77", daten


def test_10_zwanzig_letzte_orders():
    """Gesucht wird in den letzten 20 Orders. Eine fremde Order ohne Nummer bekommt keine erfundene"""
    b, c = aufbau()
    b.stoere("POST", "market", "antwort_weg")
    echt = b._bearbeite
    def dazwischen(methode, pfad, body, params):                    # 19 neuere Orders schieben unsere auf Platz 20
        if pfad == "/equity/history/orders" and len(b.orders) == 1:
            for _ in range(19):
                b._neue_order("MARKET", {"ticker": "FUELL1_US_EQ", "quantity": 1.0})
        return echt(methode, pfad, body, params)
    b._bearbeite = dazwischen
    assert c.place_market_order(AAA, 1.0).order_id == "5000" and b.anfragen[-1][3] == {"limit": "20"}
    b, c = aufbau()
    b.stoere("POST", "market", "verschluckt")
    ohne_nr = {"ticker": AAA, "type": "MARKET", "side": "BUY", "quantity": 1.0, "createdAt": zeit(0)}
    b.stoere("GET", "/equity/history/orders", lambda: httpx.Response(200, json=[ohne_nr]))
    r = c.place_market_order(AAA, 1.0)
    assert r.order_id is None and r.status == "UNKNOWN"
    c.get_order_history(limit=100, cursor="seite2")
    assert b.anfragen[-1][3] == {"limit": "50", "cursor": "seite2"}, "mehr als 50 erlaubt Trading 212 nicht"
    c.get_order_history()
    assert b.anfragen[-1][3] == {"limit": "20"}


def test_11_zeitstempel_lesen():
    """Zeitstempel des Brokers in allen Schreibweisen lesen, Unlesbares nicht raten"""
    soll = 1773154800.0                                              # 10.03.2026 15:00 UTC
    for text in ("2026-03-10T15:00:00Z", "2026-03-10T15:00:00.000Z", "2026-03-10T15:00:00.000000123Z", " 2026-03-10T15:00:00 ",
                 "2026-03-10T16:00:00+01:00", "2026-03-10T15:00:00+00:00"):
        assert tc._parse_time(text) == soll, text
    assert nah(tc._parse_time("2026-03-10T15:00:00.123456789Z"), soll + 0.123456, 1e-6)
    for text in (None, "", 0, 1773154800, "bald", ["2026-03-10T15:00:00Z"]):
        assert tc._parse_time(text) is None, text


# ================================================================ Abfragen und Stornos
def test_12_abfrage_wird_wiederholt():
    """Abfragen duerfen wiederholt werden: 3 Versuche mit wachsender Pause, dann ein Fehler, der die Ursache nennt"""
    b, c = aufbau()
    b.stoere("GET", "/account/cash", "verschluckt", mal=2)
    assert c.get_account_cash().free == 1000.0
    assert zeiten(b, "/account/cash") == [0.0, 1.5, 4.5]
    b, c = aufbau()
    b.stoere("GET", "/account/cash", "keine_verbindung", mal=9)
    assert "keine Verbindung" in str(fehler(Trading212ApiError, c.get_account_cash)) and len(b.anfragen) == 3


def test_13_rate_limit_wartet_so_lange_wie_noetig():
    """Bei 429 wartet der Bot bis zur genannten Zeit, mindestens 1,5 und hoechstens 15,5 Sekunden"""
    for kopf, soll in ((lambda: str(UHR.jetzt + 8), 8.5),          # Unix-Zeit, so schickt es Trading 212
                       (lambda: "3", 3.5), (lambda: "60", 15.5), (lambda: str(UHR.jetzt + 600), 15.5),
                       (lambda: str(UHR.jetzt - 50), 1.5), (lambda: "0", 1.5), (lambda: "bald", 2.5), (None, 2.5)):
        b, c = aufbau()
        b.stoere("GET", "/account/cash", lambda: httpx.Response(429, headers={"x-ratelimit-reset": kopf()} if kopf else {}))
        assert c.get_account_cash().free == 1000.0
        assert nah(zeiten(b, "/account/cash")[1], soll, 0.01), (soll, zeiten(b, "/account/cash"))
    b, c = aufbau()
    b.stoere("GET", "/account/cash", 429, mal=9)
    fehler(Trading212ApiError, c.get_account_cash)
    assert len(b.anfragen) == 3


def test_14_mindestabstand_zwischen_abfragen():
    """Der Bot haelt die Abfrage-Grenzen von Trading 212 ein (Kontostand 2 s, Depot und Orders 5 s, sonst 1 s)"""
    for abfrage, pfad, grenze in (("get_account_cash", "/account/cash", 2), ("get_portfolio", "/portfolio", 5),
                                  ("get_open_orders", "/equity/orders", 5), ("get_order_history", "/history/orders", 1),
                                  ("get_account_info", "/account/info", 1)):
        b, c = aufbau()
        for _ in range(3):
            getattr(c, abfrage)()
        t = zeiten(b, pfad)
        for abstand in (t[1] - t[0], t[2] - t[1]):
            assert grenze <= abstand <= grenze + 0.99, (pfad, t)
        UHR.vor(seconds=60)                                          # lange her: nicht warten
        vorher = UHR.jetzt
        getattr(c, abfrage)()
        assert UHR.jetzt == vorher, pfad
        c.get_instruments()                                          # andere Adresse: nicht warten
        assert UHR.jetzt == vorher, pfad


def test_15_fehlerantworten_bei_abfragen():
    """Fehlerantworten bei Abfragen werden gemeldet, leere Antworten sind leere Listen"""
    b, c = aufbau()
    for code in (400, 404, 500):
        b.stoere("GET", "/equity/orders", code)
        assert fehler(Trading212ApiError, c.get_open_orders).status_code == code
    b.stoere("GET", "/equity/orders", lambda: httpx.Response(204))
    assert c.get_open_orders() == []
    b.stoere("GET", "/history/orders", lambda: httpx.Response(200))
    assert c.get_order_history() == {}
    b.stoere("GET", "/equity/orders", lambda: httpx.Response(200, text="<html>"))
    fehler(json.JSONDecodeError, c.get_open_orders)
    b.stoere("GET", "/equity/orders", lambda: httpx.Response(399, json=[1]))     # unter 400 ist kein Fehler
    assert c.get_open_orders() == [1]


def test_16_storno():
    """Storno: trifft die richtige Order und wird nach einem Verbindungsfehler wiederholt. Fehler werden gemeldet"""
    b, c = aufbau()
    c.place_limit_order(AAA, 1.0, 90.0)
    c.place_limit_order(AAA, 1.0, 91.0)
    c.cancel_order("5000")
    assert [o["status"] for o in b.orders] == ["CANCELLED", "NEW"]
    assert fehler(Trading212ApiError, c.cancel_order, "5000").status_code == 404
    b.stoere("DELETE", "5001", "verschluckt")
    c.cancel_order("5001")
    assert not b.offen()
    b.stoere("DELETE", "5001", "verschluckt")
    b.stoere("DELETE", "5001", 409)                                  # anderer Fehler bleibt ein Fehler
    assert fehler(Trading212ApiError, c.cancel_order, "5001").status_code == 409
    b.stoere("GET", "/equity/orders", "verschluckt")                 # und bei Abfragen gilt die Ausnahme nicht
    b.stoere("GET", "/equity/orders", 404)
    assert fehler(Trading212ApiError, c.get_open_orders).status_code == 404


if __name__ == "__main__":
    alle(globals(), "Orders und Verbindung")
