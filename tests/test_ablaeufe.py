"""Tests ganzer Ablaeufe: Kauf, Stop, Verkauf, Absturz, Neustart, Netzausfall. Jeder Test stellt einen Ablauf nach, bei dem
der Bot vorher doppelt gekauft, eine Position vergessen oder zu viel verkauft hat (Funde aus der Pruefung von PR #8).
Echter Client, echte Engine, nur Trading 212 ist nachgebaut (tests/nachbau_t212.py). Kein Netz, kein Konto.
Start:  python tests/test_ablaeufe.py             alle Tests
        python tests/test_ablaeufe.py test_n01    nur Tests, deren Name so beginnt"""
import sys, time

from nachbau_t212 import (A, B, KURS, MELDUNGEN, SET, WL, Absturz, Uhr, be, bot, broker, gesperrt, im_journal, iso, journal,
                          kerzen, letzter_trade, tick)
from app.trading212_client import Trading212ApiError, order_ausgang

NUR_A = WL[:1]                                        # Watchlist mit nur einem Titel


# ================================================================ Gegenprobe
def test_n00_normalfall():
    """Kaufen, halten, verkaufen ohne jede Stoerung. Das muss mit jeder Schutzregel weiter funktionieren."""
    b = broker(); e, o = bot(b)
    for _ in range(3):
        assert tick(e) == "ok"
    assert [x["type"] for x in b.orders] == ["LIMIT", "STOP"], b.orders
    assert im_journal(e) == b.bestand(A) > 0 and not gesperrt(o)
    t = journal(e)[0]
    b.kurs[A] = t["stop_loss"] - 0.01
    for _ in range(3):
        tick(e)
    assert b.bestand(A) == 0 and len(b.verkaeufe()) == 1
    assert [x["ticker"] for x in journal(e)] == [B] and im_journal(e, B) == b.bestand(B), "danach darf der naechste Titel kommen"
    assert len(b.stops()) == 1 and not gesperrt(o)
    print("OK N0: Normalfall: 1 Kauf, 1 Stop im Markt, 1 Verkauf, Journal und Broker gleich, dann der naechste Titel")


# ================================================================ N1) HTTP 408
def test_n01_http_408_ist_keine_ablehnung():
    """Trading 212 antwortet auf eine Order mit 408 (Zeit abgelaufen), hat sie aber angelegt."""
    b = broker(); e, o = bot(b)
    b.bei_post = lambda x: "408" if len(b.posts) == 1 else None
    tick(e)
    assert len(b.kaeufe()) == 1, f"{len(b.kaeufe())} Kauf-Orders: nach der Limit-Order ging noch eine Marktorder raus"
    assert im_journal(e) == b.bestand(A) > 0, "der Kauf ist angekommen und gehoert ins Journal"

    b = broker(); e, o = bot(b, settings={**SET, "entry_order_type": "market"})
    b.bei_post = lambda x: "408" if x["type"] == "MARKET" else None
    for _ in range(3):
        tick(e)
    assert len(b.kaeufe()) == 1 and im_journal(e) == b.bestand(A) > 0, "auch im Marktorder-Modus nur ein Kauf"
    print("OK N1: 408 gilt als unklar -> beim Broker nachsehen, nie eine zweite Order")


# ================================================================ N5) Harmlose Aussetzer
def test_n05a_verbindungsaufbau_zu_langsam():
    """Schon der Verbindungsaufbau laeuft in die Zeitgrenze: Die Order ging nie raus, das ist kein unklarer Kauf."""
    for art in ("connect_timeout", "pool_timeout"):
        b = broker(); e, o = bot(b, wl=NUR_A)
        b.bei_post = lambda x: art if len(b.posts) == 1 else None
        tick(e)
        assert len(b.posts) == 1 and not b.orders, f"{art}: in diesem Durchlauf kein zweiter Versuch"
        assert not gesperrt(o), f"{art}: gesperrt, obwohl sicher nichts gesendet wurde"
        tick(e)
        assert im_journal(e) == b.bestand(A) > 0, "im naechsten Durchlauf geht es normal weiter"
    print("OK N5a: Verbindung kam nicht zustande -> nichts gesendet, keine Sperre, naechster Durchlauf versucht es neu")


def test_n05b_storno_wird_wiederholt():
    """Limit-Order wird nicht ausgefuehrt, das Storno bekommt EINEN Serverfehler. Vorher blieb die Order im Markt liegen."""
    for art in ("502", "408"):
        b = broker(); e, o = bot(b, wl=NUR_A)
        b.fuellplan = lambda x: []
        b.bei_delete = lambda x, n: art if n == 1 else None
        for _ in range(3):
            tick(e)
        assert not b.offen(), f"{art}: die Kauf-Order liegt noch im Markt"
        assert not gesperrt(o) and b.bestand(A) == 0
    b = broker(); c = b.client()                      # dauerhaft kaputt: nach drei Versuchen ein Fehler, nie ein falsches "ok"
    b.fuellplan = lambda x: []; b.bei_delete = lambda x, n: "502"
    order = c.place_limit_order(A, 1.0, 100.0)
    try:
        c.cancel_order(order.order_id)
        raise SystemExit("das Storno muss einen Fehler melden")
    except Trading212ApiError as exc:
        assert exc.status_code == 502 and b.zaehler[("DELETE", f"/equity/orders/{order.order_id}")] == 3
    print("OK N5b: Storno mit Serverfehler wird bis zu dreimal versucht, bleibt es dabei, kommt ein Fehler")


def test_n05c_abgelehnte_order_ist_nicht_unklar():
    """Der Broker nimmt die Order an und lehnt sie eine Sekunde spaeter ab. Das steht so in der Historie."""
    b = broker(); e, o = bot(b, wl=NUR_A)
    b.fuellplan = lambda x: []
    b.bei_post = lambda x: Uhr.wecker.append((Uhr.mono + 1, lambda: x.update(status="REJECTED")))
    for _ in range(3):
        tick(e)
    assert len(b.posts) == 1 and b.bestand(A) == 0, b.posts
    assert not gesperrt(o), "eine klar abgelehnte Order darf die Einstiege nicht sperren"
    print("OK N5c: Order angenommen, dann abgelehnt -> sicher nichts gekauft, keine Sperre")


def test_n05d_historie_richtig_lesen():
    """Was wurde aus der Order? Die Antwort muss in alter und neuer Fassung der API stimmen und darf nie geraten sein."""
    class Historie:
        def __init__(self, *eintraege):
            self.liste = {"items": list(eintraege)}
        def get_order_history(self, limit=20):
            return self.liste

    def neu(status, stueck, menge=2.0, seite="BUY", **mehr):
        return {"order": {"id": 7, "ticker": A, "quantity": menge, "side": seite, "type": "LIMIT", "status": status,
                          "filledQuantity": stueck, "createdAt": iso(), **mehr}, "fill": {}}
    alt = {"id": 7, "ticker": A, "orderedQuantity": 2.0, "filledQuantity": 2.0, "type": "MARKET", "status": "FILLED", "dateCreated": iso()}
    jetzt = time.time()
    such = dict(ticker=A, menge=2.0, seit=jetzt - 60, bis=jetzt + 60)          # ohne Order-ID: Titel, Menge, Zeit
    for wie in (dict(order_id="7"), such):
        assert order_ausgang(Historie(alt), **wie).menge == 2.0
        assert order_ausgang(Historie(neu("FILLED", 2.0)), **wie).menge == 2.0
        assert order_ausgang(Historie(neu("CANCELLED", 0.5)), **wie).menge == 0.5, "erst teilweise gekauft, dann storniert"
        assert order_ausgang(Historie(neu("CANCELLED", 0.0)), **wie).menge == 0
        assert order_ausgang(Historie(neu("REJECTED", None)), **wie).menge == 0
        assert order_ausgang(Historie(neu("NEW", 0.0)), **wie) is None, "noch unterwegs ist kein Ergebnis"
        assert order_ausgang(Historie(), **wie) is None
    assert order_ausgang(Historie(neu("FILLED", 2.0)), order_id="8") is None
    for falsch in (neu("FILLED", 2.0, menge=2.5), neu("FILLED", 2.0, seite="SELL"), neu("FILLED", 2.0, ticker=B),
                   neu("FILLED", 2.0, createdAt=iso(jetzt - 300)), neu("FILLED", 2.0, createdAt=iso(jetzt + 300)),
                   neu("FILLED", 2.0, createdAt=None)):
        assert order_ausgang(Historie(falsch), **such) is None, falsch
    kaputt = Historie(); kaputt.liste = {"seltsam": True}
    try:
        order_ausgang(kaputt, order_id="7")
        raise SystemExit("unlesbare Historie muss ein Fehler sein, nicht 'steht nicht drin'")
    except Trading212ApiError:
        pass
    print("OK N5d: Historie: gekauft, teilweise gekauft, storniert, abgelehnt, noch offen, fremde Order, unlesbar")


if __name__ == "__main__":
    wahl = sys.argv[1:]
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn) and (not wahl or any(name.startswith(w) for w in wahl)):
            fn()
    print("ALLE ABLAUF-TESTS BESTANDEN")
