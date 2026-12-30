"""Tests: Der Stop. Software-Stop im Bot (nachziehen, ausloesen) und Stop-Order im Markt bei Trading 212.
Echte Engine und echter Client vor einem nachgebauten Broker (tests/bot_hilfen.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_stop.py   (aus dem Projektordner, venv aktiv)"""
import json
from types import SimpleNamespace

import httpx
from bot_hilfen import (BERLIN, MELDUNGEN, S, UHR, Broker, Kurse, alle, be, bot, bs, geschlossen, gemeldet, kaufe, kerzen, nah,
                        trade)

from app.indicators import add_swing_indicators

AAA, EUR = "AAA_US_EQ", "BBBd_EQ"
OHNE_MARKT_STOP = {**S, "swing_broker_stop_enabled": False}


def waechter(menge: float = 2.0, kurs: float = 110.0):
    """BrokerStopGuard mit `menge` Aktien im Depot."""
    b = Broker()
    b.neu(AAA, kurs)
    b.depot[AAA] = [menge, 100.0]
    e = bot(b)
    return b, e.broker_stops, e


# ================================================================ Stop im Markt: setzen und nachziehen
def test_01_stop_wird_gesetzt():
    """Der Stop im Markt gilt fuer alle Aktien, liegt 0,3 % unter dem Software-Stop und uebersteht einen Neustart"""
    b, w, e = waechter()
    assert w.sync(AAA, 2.0, 100.0, 110.0) == "placed"
    assert b.gesendet == [("stop", {"ticker": AAA, "quantity": -2.0, "stopPrice": 99.7, "timeValidity": "GOOD_TILL_CANCEL"})]
    neu = bs.BrokerStopGuard(b.client(), w.file)
    assert [neu.record(AAA)[k] for k in ("id", "price", "qty")] == ["5000", 99.7, 2.0]
    UHR.vor(seconds=61)
    assert neu.sync(AAA, 2.0, 100.0, 110.0) == "ok" and len(b.gesendet) == 1, "nach dem Neustart kein zweiter Stop"


def test_02_stop_im_markt_steigt_nur():
    """Der Stop im Markt wird ab +0,3 % nachgezogen, nie gesenkt, und es liegt nie mehr als einer im Markt"""
    b, w, e = waechter()
    w.sync(AAA, 2.0, 100.0, 110.0)
    for soll, stop, erwartet in ((99.7, 100.2, "ok"), (99.7, 100.29, "ok"), (99.7, 90.0, "ok"), (100.0, 100.3, "replaced"),
                                 (105.68, 106.0, "replaced"), (105.68, 100.0, "ok")):
        UHR.vor(seconds=61)
        assert w.sync(AAA, 2.0, stop, 110.0) == erwartet, (stop, erwartet)
        assert [o["stopPrice"] for o in b.stops()] == [soll], (stop, b.stops())
    assert len(b.gesendet) == 3
    # Grenze genau: 70,00 auf 70,21 sind 0,3 % (noch nicht), 997,00 auf 999,98 sind 0,299 %, auf 1000,00 sind es 0,301 %
    for kurs, alt, neu, erwartet in ((80.0, 70.21, 70.421, "ok"), (1100.0, 1000.0, 1002.989, "ok"), (1100.0, 1000.0, 1003.01, "replaced")):
        b, w, e = waechter(kurs=kurs)
        w.sync(AAA, 2.0, alt, kurs)
        UHR.vor(seconds=61)
        assert w.sync(AAA, 2.0, neu, kurs) == erwartet, (alt, neu, b.stops())


def test_03_menge_geaendert():
    """Aendert sich die Stueckzahl, wird der Stop im Markt angepasst"""
    b, w, e = waechter(menge=3.0)
    w.sync(AAA, 2.0, 100.0, 110.0)
    UHR.vor(seconds=61)
    assert w.sync(AAA, 3.0, 100.0, 110.0) == "replaced" and [o["quantity"] for o in b.stops()] == [-3.0]
    UHR.vor(seconds=61)
    assert w.sync(AAA, -1.0, 100.0, 110.0) == "replaced" and [o["quantity"] for o in b.stops()] == [-1.0]
    UHR.vor(seconds=61)
    assert w.sync(AAA, 1.0000001, 100.0, 110.0) == "ok", "Rundungsrest ist keine Aenderung"


def test_03b_vorerst_kein_neuer_stop():
    """Steht noch nicht fest, wie viele Stuecke dem Bot gehoeren (setzen=False), kommt kein neuer Stop, und ein vorhandener bleibt liegen"""
    b, w, e = waechter()
    assert w.sync(AAA, 2.0, 100.0, 110.0, setzen=False) == "skip" and not b.gesendet and w.record(AAA) is None
    UHR.vor(seconds=61)
    assert w.sync(AAA, 2.0, 100.0, 110.0) == "placed", "danach wieder ganz normal"
    UHR.vor(seconds=61)
    assert w.sync(AAA, 2.0, 105.0, 110.0, nachziehen=False, setzen=False) == "ok"
    assert len(b.gesendet) == 1 and [o["stopPrice"] for o in b.stops()] == [99.7]


def test_04_ersetzen_wartet_auf_freigabe():
    """Beim Ersetzen wartet der Bot, bis der Broker die Aktien des alten Stops freigibt"""
    b, w, e = waechter()
    b.freigabe_s = 2.9
    w.sync(AAA, 2.0, 100.0, 110.0)
    UHR.vor(seconds=61)
    assert w.sync(AAA, 2.0, 105.0, 110.0) == "replaced" and len(b.stops()) == 1


def test_05_unsinnige_stops():
    """Kein Stop auf oder ueber dem Kurs, keiner bei Kurs 0 oder ohne Aktien. Kurs unbekannt: trotzdem setzen"""
    b, w, e = waechter()
    for menge, stop, kurs in ((2.0, 100.0, 99.0), (2.0, 100.0, 99.7), (0.0, 100.0, 110.0), (2.0, 0.0, 110.0), (2.0, -5.0, 110.0)):
        assert w.sync(AAA, menge, stop, kurs) == "skip", (menge, stop, kurs)
    assert not b.gesendet
    assert w.sync(AAA, 2.0, 100.0, 99.71) == "placed"
    b, w, e = waechter()
    assert w.sync(AAA, 2.0, 100.0, 0.0) == "placed"
    b, w, e = waechter(menge=0.5, kurs=1.0)
    b.titel[AAA]["schritt"] = 0.1
    assert w.sync(AAA, 0.5, 0.9, 1.0) == "placed" and b.stops()[0]["stopPrice"] == 0.9, "auch Aktien unter 1 Euro"


def test_06_fehler_ohne_dauerfeuer():
    """Lehnt der Broker den Stop ab, laeuft der Bot weiter und versucht es fruehestens nach 60 Sekunden wieder"""
    b, w, e = waechter()
    b.stoere("POST", "/stop", (400, "nein"), mal=99)
    start = UHR.jetzt
    assert w.sync(AAA, 2.0, 100.0, 110.0) == "error" and w.record(AAA) is None
    versuche = len(b.gesendet)
    UHR.jetzt = start + 59
    assert w.sync(AAA, 2.0, 100.0, 110.0) == "skip" and len(b.gesendet) == versuche
    b.stoerungen.clear()
    UHR.jetzt = start + 60
    assert w.sync(AAA, 2.0, 100.0, 110.0) == "placed" and w.record(AAA)["id"] == "5000"
    b, w, e = waechter()                                        # Antwort ohne Nummer gilt als Fehler
    w.client.place_stop_order = lambda *a, **k: SimpleNamespace(order_id=None, raw={})
    assert w.sync(AAA, 2.0, 100.0, 110.0) == "error" and w.record(AAA) is None


# ================================================================ Stop im Markt: pruefen
def test_07_verschwundener_stop():
    """Alle 5 Minuten wird geprueft, ob der Stop noch im Markt liegt. Fehlt er, wird er neu gesetzt"""
    b, w, e = waechter()
    listen = lambda: sum(p.endswith("/equity/orders") for _, m, p, _ in b.anfragen)
    w.sync(AAA, 2.0, 100.0, 110.0)
    UHR.vor(seconds=301)
    assert w.sync(AAA, 2.0, 100.0, 110.0) == "ok"               # erste Pruefung: liegt noch da
    n, start = listen(), UHR.jetzt
    b.orders[0]["status"] = "CANCELLED"                         # von Hand in der App storniert
    for warte in (100, 200, 299):
        UHR.jetzt = start + warte
        assert w.sync(AAA, 2.0, 100.0, 110.0) == "ok" and listen() == n, "nicht oefter als alle 5 Minuten fragen"
    UHR.jetzt = start + 300
    assert w.sync(AAA, 2.0, 100.0, 110.0) == "placed" and len(b.stops()) == 1 and len(b.gesendet) == 2


def test_07b_stop_verschwunden_und_niemand_weiss_warum():
    """Weder offen noch in der Historie: Er hat wohl gerade ausgeloest. Ein neuer kommt erst, wenn es 5 Minuten spaeter noch so ist"""
    b, w, e = waechter()
    w.sync(AAA, 2.0, 100.0, 110.0)
    b.orders[0]["status"] = "WEG"
    UHR.vor(seconds=301)
    assert w.sync(AAA, 2.0, 100.0, 110.0) == "ok" and not b.stops()
    UHR.vor(seconds=300)
    assert w.sync(AAA, 2.0, 100.0, 110.0) == "placed" and len(b.stops()) == 1


def test_08_pruefung_ohne_auskunft():
    """Ist die Liste der offenen Orders nicht abrufbar, gilt der Stop weiter. Kein zweiter wird gesetzt"""
    b, w, e = waechter()
    w.sync(AAA, 2.0, 100.0, 110.0)
    UHR.vor(seconds=301)
    b.stoere("GET", "/equity/orders", 500)
    assert w.sync(AAA, 2.0, 100.0, 110.0) == "ok" and len(b.gesendet) == 1
    n = len(b.anfragen)
    UHR.vor(seconds=200)
    w.sync(AAA, 2.0, 100.0, 110.0)
    assert len(b.anfragen) == n, "auch nach einem Fehler erst in 5 Minuten wieder fragen"
    b.stoere("GET", "/equity/orders", lambda: httpx.Response(200, json=["Unsinn", {"id": 5000}]))
    UHR.vor(seconds=301)
    assert w.sync(AAA, 2.0, 100.0, 110.0) == "ok" and len(b.gesendet) == 1


def test_09_vorhandener_stop_wird_uebernommen():
    """Liegt schon ein passender Verkaufs-Stop beim Broker, wird er uebernommen statt ein zweiter gesetzt"""
    passt = {"id": 77, "ticker": AAA, "type": "STOP", "side": "SELL", "status": "NEW", "quantity": 2.0, "stopPrice": 97.5}
    ohne = lambda k: {x: y for x, y in passt.items() if x != k}
    for eintrag, uebernommen in (
            (passt, True), (ohne("type"), True), (ohne("side"), True), (ohne("status"), True), ({**passt, "quantity": -2.0}, True),
            ({**passt, "type": "stop", "side": "sell"}, True), ({**passt, "quantity": 2.0000005}, True),
            ({**passt, "ticker": "X_US_EQ"}, False), ({**passt, "type": "LIMIT"}, False), ({**passt, "side": "BUY"}, False),
            ({**passt, "status": "CANCELLED"}, False), ({**passt, "status": "cancelling"}, False),
            ({**passt, "status": "REJECTED"}, False), ({**passt, "quantity": 1.0}, False), ({**passt, "quantity": 2.00001}, False),
            (ohne("quantity"), False), ({**passt, "stopPrice": "?"}, False), ("Unsinn", False)):
        b, w, e = waechter()
        b.stoere("GET", "/equity/orders", lambda: httpx.Response(200, json=["kaputt", eintrag]))
        assert w.sync(AAA, 2.0, 100.0, 110.0) == "placed"
        assert bool(b.gesendet) != uebernommen, eintrag
        if uebernommen:
            r = bs.BrokerStopGuard(b.client(), w.file).record(AAA)
            assert (r["id"], r["price"], r["qty"]) == ("77", 97.5, 2.0), "auch nach einem Neustart bekannt"
        else:                                                   # der passende steht weiter hinten in der Liste
            b, w, e = waechter()
            b.stoere("GET", "/equity/orders", lambda: httpx.Response(200, json=[eintrag, {**passt, "id": 78}]))
            assert w.sync(AAA, 2.0, 100.0, 110.0) == "placed" and not b.gesendet and w.record(AAA)["id"] == "78", eintrag
    b, w, e = waechter()                                        # Liste nicht abrufbar: lieber keinen zweiten setzen
    b.stoere("GET", "/equity/orders", 500)
    assert w.sync(AAA, 2.0, 100.0, 110.0) == "error" and not b.gesendet


def test_10_storno():
    """Storno trifft den eigenen Stop, wird vergessen und gespeichert. Ohne Stop passiert nichts, auch kein Warten"""
    b, w, e = waechter()
    start = UHR.jetzt
    assert w.cancel(AAA) is False and UHR.jetzt == start and not b.anfragen
    w.sync(AAA, 2.0, 100.0, 110.0)
    assert w.cancel(AAA) is True and not b.stops() and w.record(AAA) is None
    assert json.loads(w.file.read_text()) == {}
    for was in (500, "keine_verbindung"):                       # Fehler beim Storno bringen den Bot nicht zum Absturz
        b, w, e = waechter()
        w.sync(AAA, 2.0, 100.0, 110.0)
        b.stoere("DELETE", "5000", was, mal=3)
        w.cancel(AAA)                                           # gilt der Stop dann noch? siehe bekannter Fehler 3
    b, w, e = waechter()
    w.sync(AAA, 2.0, 100.0, 110.0)
    w.client.cancel_order = lambda oid: 1 / 0
    w.cancel(AAA)


def test_11_merkdatei_kaputt():
    """Merk-Datei unlesbar oder nicht schreibbar: Der Bot startet und arbeitet trotzdem"""
    b, w, e = waechter()
    w.file.write_text("{kaputt")
    assert bs.BrokerStopGuard(b.client(), w.file).orders == {}
    w.file = e.ordner / "fehlt" / "stops.json"
    assert w.sync(AAA, 2.0, 100.0, 110.0) == "placed" and w.record(AAA) is not None
    w.forget("GIBTSNICHT")


# ================================================================ Stop im Markt: Meldungen
def test_12_meldungen():
    """Der Mensch erfaehrt den ersten Stop im Markt, nicht jedes Nachziehen. Fehler hoechstens einmal je Stunde"""
    b, w, e = waechter()
    pos = {"quantity": 2.0}
    e._broker_stop_sync(pos, AAA, 100.0, 110.0, S)
    assert gemeldet("Stop im Markt AAA_US_EQ") == 1 and b.stops()[0]["stopPrice"] == 99.7
    UHR.vor(seconds=61)
    e._broker_stop_sync(pos, AAA, 105.0, 110.0, S)
    assert len(b.gesendet) == 2 and len(MELDUNGEN) == 1
    for sekunden, meldungen in ((1800, 1), (3600, 1), (3601, 2)):
        b, w, e = waechter()
        b.stoere("POST", "/stop", (400, "nein"), mal=9)
        MELDUNGEN.clear()
        start = UHR.jetzt
        e._broker_stop_sync(pos, AAA, 100.0, 110.0, S)
        versuche = len(b.gesendet)
        UHR.jetzt = start + sekunden
        e._broker_stop_sync(pos, AAA, 100.0, 110.0, S)
        assert gemeldet("Stop im Markt fehlgeschlagen") == meldungen and len(b.gesendet) > versuche, sekunden
    b, w, e = waechter()
    MELDUNGEN.clear()
    e._broker_stop_sync(pos, AAA, 100.0, 99.0, S)
    assert not b.gesendet and not MELDUNGEN, "Kurs schon unter dem Stop: keiner gesetzt, also auch keinen melden"


def test_13_stop_im_markt_ausgeschaltet():
    """Schalter aus, Trockenlauf oder kein Stop-Preis: kein Stop im Markt. Der Abstand kommt aus den Einstellungen"""
    b, w, e = waechter()
    e._broker_stop_sync({"quantity": 2.0}, AAA, 100.0, 110.0, OHNE_MARKT_STOP)
    e._broker_stop_sync({"quantity": 2.0}, AAA, 0.0, 110.0, S)
    e.dry_run = True
    e._broker_stop_sync({"quantity": 2.0}, AAA, 100.0, 110.0, S)
    assert not b.anfragen
    e.dry_run = False
    e._broker_stop_sync({"quantity": 2.0}, AAA, 100.0, 110.0, {**S, "swing_broker_stop_offset_pct": 1.0})
    assert b.stops()[0]["stopPrice"] == 99.0


# ================================================================ Software-Stop
def position(einstieg=100.0, stop=96.0, atr=2.0, ziel=None, st=S, vor_tagen=1.0, kurse=None, menge=2.0):
    b = Broker()
    b.neu(AAA, einstieg)
    e = bot(b, kurse=kurse, einstellungen=st)
    kaufe(e, b, AAA, menge, einstieg, stop, ziel=ziel, atr=atr, vor_tagen=vor_tagen)
    return b, e


def durchlauf(b, e, kurs: float, st=S, eintrag={"yf_symbol": "AAA", "market": "US"}):
    """Ein Blick des Bots auf die offene Position bei diesem Kurs. Gibt den Stop danach zurueck (None = verkauft)."""
    b.titel[AAA]["kurs"] = kurs
    t = trade(e, AAA)
    e._manage_swing_trade(t, eintrag, {p.ticker: p for p in e.client.get_portfolio()}, st, e._get_swing_strategy(st))
    t = trade(e, AAA)
    return t["stop_loss"] if t else None


def test_14_stop_loest_aus():
    """Kurs auf oder unter dem Stop: alles verkaufen. Knapp darueber: halten"""
    for kurs, verkauft in ((96.01, False), (96.0, True), (95.0, True)):
        b, e = position()
        assert (durchlauf(b, e, kurs) is None) == verkauft and b.menge(AAA) == (0 if verkauft else 2.0), kurs
        if verkauft:
            z = geschlossen(e)[0]
            assert "Stop-Loss" in z["exit_reason"] and z["exit_signal_price"] == kurs and z["exit_price"] == kurs


def test_15_gewinnziel():
    """Kurs auf oder ueber dem Sicherheitsziel: verkaufen. Ohne Ziel laeuft der Gewinn weiter"""
    for kurs, verkauft in ((131.9, False), (132.0, True), (140.0, True)):
        b, e = position(ziel=132.0, atr=None)
        assert (durchlauf(b, e, kurs) is None) == verkauft, kurs
    assert "Take-Profit" in geschlossen(e)[0]["exit_reason"] and geschlossen(e)[0]["exit_signal_price"] == 140.0
    b, e = position(ziel=0.0, atr=None)
    assert durchlauf(b, e, 500.0) is not None


def test_16_breakeven():
    """Ab 1R Gewinn liegt der Stop ueber dem Kaufkurs (+0,2 %): Aus dem Trade wird kein Verlust mehr"""
    for kurs, stop in ((103.99, 96.0), (104.0, 100.2), (105.0, 100.2)):
        b, e = position(atr=None)
        assert nah(durchlauf(b, e, kurs), stop), (kurs, stop)
    b, e = position(atr=None, st={**S, "swing_breakeven_r": 2.0})
    assert durchlauf(b, e, 107.9, {**S, "swing_breakeven_r": 2.0}) == 96.0
    assert nah(durchlauf(b, e, 108.0, {**S, "swing_breakeven_r": 2.0}), 100.2)
    b, e = position(atr=None)
    assert durchlauf(b, e, 120.0, {**S, "swing_breakeven_r": 0.0}) == 96.0, "0 schaltet das Nachziehen aus"
    b, e = position(einstieg=10.0, stop=9.5, atr=None)
    assert nah(durchlauf(b, e, 10.5), 10.02), "auch bei billigen Aktien (Abstand unter 1 Euro)"


def test_17_stop_folgt_dem_hoch():
    """Der Stop folgt dem hoechsten Kurs im Abstand von 3 Tagesspannen (ATR) und sinkt nie"""
    b, e = position(ziel=999.0)
    verlauf = [(101.0, 96.0), (103.0, 97.0), (108.0, 102.0), (104.0, 102.0), (110.0, 104.0), (105.0, 104.0), (104.5, 104.0)]
    for kurs, stop in verlauf:
        assert nah(durchlauf(b, e, kurs), stop), (kurs, stop, trade(e, AAA)["stop_loss"])
    assert durchlauf(b, e, 104.0) is None, "Rueckfall auf den nachgezogenen Stop: verkauft"
    assert "104.0000" in geschlossen(e)[0]["exit_reason"]
    t = geschlossen(e)[0]
    assert t["max_price"] == 110.0 and t["min_price"] == 100.0
    # Hoch zwischen zwei Durchlaeufen (steht im Journal), Kurs schon wieder tiefer
    b, e = position(ziel=999.0)
    e.journal.update_extremes(trade(e, AAA)["id"], 112.0)
    assert nah(durchlauf(b, e, 107.0), 106.0)
    b, e = position(ziel=999.0)
    assert nah(durchlauf(b, e, 108.0, {**S, "swing_trail_atr": 0.0}), 100.2), "0 schaltet das Folgen aus, Breakeven bleibt"
    b, e = position(ziel=999.0, atr=0.5)
    assert nah(durchlauf(b, e, 103.0), 101.5), "auch bei kleiner Tagesspanne"
    b, e = position(ziel=999.0)
    assert nah(durchlauf(b, e, 103.0, {**S, "swing_trail_atr": 1.0}), 101.0), "Abstand 1 ATR"
    b, e = position(ziel=999.0)
    gespeichert, echt = [], e.journal.update_stop_loss
    e.journal.update_stop_loss = lambda nr, stop: (gespeichert.append(stop), echt(nr, stop))
    for kurs in (108.0, 108.0, 105.0):
        durchlauf(b, e, kurs)
    assert gespeichert == [102.0], "bleibt der Stop gleich, wird er nicht bei jedem Durchlauf neu gespeichert"


def test_18_nachgezogener_stop_gilt_sofort():
    """Ein nachgezogener Stop zaehlt noch im selben Durchlauf und wird gleich im Markt nachgezogen"""
    b, e = position(ziel=999.0)
    assert nah(durchlauf(b, e, 101.0), 96.0) and b.stops()[0]["stopPrice"] == 95.71
    UHR.vor(seconds=61)
    assert nah(durchlauf(b, e, 108.0), 102.0) and [o["stopPrice"] for o in b.stops()] == [101.69]
    b, e = position(ziel=999.0, st=OHNE_MARKT_STOP)
    e.journal.update_extremes(trade(e, AAA)["id"], 112.0)
    assert durchlauf(b, e, 105.0, OHNE_MARKT_STOP) is None, "Hoch 112 zieht den Stop auf 106, Kurs 105 loest ihn aus"
    assert "106.0000" in geschlossen(e)[0]["exit_reason"]


def test_19_kein_kurs_kein_verkauf():
    """Kein Kurs oder keine Position beim Broker: nichts tun, vor allem nicht zum Kurs 0 verkaufen"""
    b, e = position()
    assert durchlauf(b, e, 0.0) == 96.0
    b.depot.clear()
    assert durchlauf(b, e, 90.0) == 96.0 and not b.gesendet
    b, e = position(einstieg=0.8, stop=0.7, atr=None, menge=1.0)
    assert durchlauf(b, e, 0.75) == 0.7 and durchlauf(b, e, 0.7) is None, "auch bei Aktien unter 1 Euro"


def test_20_alte_trades():
    """Trades ohne gespeicherten Anfangs-Stop oder mit Stop ueber dem Kaufkurs machen keinen Unsinn"""
    b, e = position(atr=None)
    with e.journal._connect() as c:
        c.execute("UPDATE trades SET initial_stop_loss=NULL")
        c.commit()
    assert nah(durchlauf(b, e, 104.0), 100.2), "Anfangs-Stop fehlt: aktueller Stop zaehlt"
    b, e = position(stop=100.0, ziel=999.0)                     # kein Risiko mehr: nicht weiter nachziehen
    assert durchlauf(b, e, 101.0) == 100.0 and durchlauf(b, e, 120.0) == 100.0
    b, e = position(stop=0.0, ziel=999.0, atr=None)
    assert durchlauf(b, e, 101.0) == 0.0 and not b.gesendet, "ohne Stop im Journal keinen erfinden"
    b, e = position(einstieg=0.8, stop=0.7, atr=0.02, menge=1.0)
    with e.journal._connect() as c:
        c.execute("UPDATE trades SET max_price=NULL")           # Hoechstkurs fehlt: aktueller Kurs zaehlt
        c.commit()
    assert nah(durchlauf(b, e, 0.8), 0.74)
    b, e = position()
    e.journal.update_extremes = lambda *a: 1 / 0                # Messwerte klemmen: Stop arbeitet trotzdem
    assert durchlauf(b, e, 95.0) is None


# ================================================================ Ausstieg bei Trendbruch
HOCH = [100 + 0.5 * i for i in range(80)]                       # steigt gleichmaessig
BRUCH = HOCH + [120.0]                                          # letzter Schlusskurs weit unter dem 10-Tage-Mittel


def trend_position(tage, uhrzeit="11:00", **k):
    UHR.stelle(f"2026-03-10 {uhrzeit}:00")
    kurse = Kurse()
    kurse.tage["AAA"] = kerzen(tage) if isinstance(tage, list) else tage
    b, e = position(kurse=kurse, atr=None, ziel=999.0, st=OHNE_MARKT_STOP, **k)
    return b, e, kurse


def test_21_trendbruch():
    """Schliesst die Aktie unter ihrem 10-Tage-Mittel, wird am naechsten Handelstag verkauft. Sonst nicht"""
    b, e, k = trend_position(BRUCH)
    assert durchlauf(b, e, 101.0, OHNE_MARKT_STOP) is None and "Swing-Exit" in geschlossen(e)[0]["exit_reason"]
    assert geschlossen(e)[0]["exit_signal_price"] == 101.0 and not b.depot
    b, e, k = trend_position(HOCH)
    assert durchlauf(b, e, 101.0, OHNE_MARKT_STOP) == 96.0
    assert k.abrufe.count(("1d", "AAA")) == 1
    for _ in range(3):
        durchlauf(b, e, 101.0, OHNE_MARKT_STOP)
    assert k.abrufe.count(("1d", "AAA")) == 1, "Tagesdaten nur einmal am Tag"
    k.tage["AAA"] = kerzen(BRUCH)
    e._swing_daily.clear(), e._swing_attempt.clear()
    assert durchlauf(b, e, 101.0, OHNE_MARKT_STOP) == 96.0, "heute schon geprueft"
    UHR.vor(days=1)
    assert durchlauf(b, e, 101.0, OHNE_MARKT_STOP) is None, "am naechsten Tag wird neu geprueft"


def test_22_trendbruch_nur_bei_offener_boerse():
    """Trend-Verkauf nur bei offener Boerse und fruehestens 5 Minuten nach Beginn. Der Stop gilt immer"""
    for zeit, verkauft in (("09:29", False), ("09:34", False), ("09:35", True), ("15:59", True), ("16:00", False)):
        b, e, k = trend_position(BRUCH, zeit)
        assert (durchlauf(b, e, 101.0, OHNE_MARKT_STOP) is None) == verkauft, zeit
    b, e, k = trend_position(BRUCH, "09:31")
    assert durchlauf(b, e, 95.0, OHNE_MARKT_STOP) is None


def test_23_trendbruch_vor_dem_kauf_zaehlt_nicht():
    """Kerzen von vor dem Kauftag loesen keinen Verkauf aus, die Kerze des Kauftags schon"""
    for vor_tagen, verkauft in ((0.02, False), (1.0, True)):
        b, e, k = trend_position(BRUCH, vor_tagen=vor_tagen)
        assert (durchlauf(b, e, 101.0, OHNE_MARKT_STOP) is None) == verkauft, vor_tagen
    b, e, k = trend_position(BRUCH, vor_tagen=0.02)
    with e.journal._connect() as c:
        c.execute("UPDATE trades SET entry_time='kaputt'")
        c.commit()
    assert durchlauf(b, e, 101.0, OHNE_MARKT_STOP) is None, "Kaufzeit unlesbar: im Zweifel raus"


def test_24_trendbruch_ohne_daten():
    """Tagesdaten nicht ladbar: halten und spaeter erneut pruefen, nicht auf Verdacht verkaufen"""
    b, e, k = trend_position(be.MarketDataError("Yahoo weg"))
    assert durchlauf(b, e, 101.0, OHNE_MARKT_STOP) == 96.0
    k.tage["AAA"] = kerzen(BRUCH)
    UHR.vor(minutes=10)
    assert durchlauf(b, e, 101.0, OHNE_MARKT_STOP) == 96.0, "erst nach 15 Minuten wieder laden"
    UHR.vor(minutes=6)
    assert durchlauf(b, e, 101.0, OHNE_MARKT_STOP) is None
    b, e, k = trend_position(HOCH)                              # gestern geladen, heute klappt es nicht
    durchlauf(b, e, 101.0, OHNE_MARKT_STOP)
    UHR.vor(days=1)
    e._swing_daily["AAA"] = add_swing_indicators(kerzen(BRUCH), S)
    k.tage["AAA"] = be.MarketDataError("Yahoo weg")
    assert durchlauf(b, e, 101.0, OHNE_MARKT_STOP) == 96.0, "alte Tagesdaten sind keine Pruefung fuer heute"


def test_25_titel_nicht_mehr_auf_der_watchlist():
    """Steht der Titel nicht mehr auf der Watchlist, wird die Position trotzdem weiter verwaltet"""
    for eintrag in (None, {"yf_symbol": "AAA"}):                # nicht mehr da, oder ohne Angabe zum Markt
        b, e, k = trend_position(BRUCH)
        assert durchlauf(b, e, 101.0, OHNE_MARKT_STOP, eintrag=eintrag) is None
    # Euro-Aktie ohne Watchlist-Eintrag: deutsche Boersenzeiten (12 Uhr Berlin offen, New York noch zu)
    UHR.stelle("2026-03-10 12:00:00", BERLIN)
    k = Kurse()
    k.tage["BBB"] = kerzen(BRUCH, zone=BERLIN)
    b = Broker()
    b.neu(EUR, 100.0, waehrung="EUR")
    e = bot(b, kurse=k, einstellungen=OHNE_MARKT_STOP)
    t = kaufe(e, b, EUR, 1.0, 100.0, 96.0, yf="BBB", ziel=999.0)
    e._manage_swing_trade(t, None, {p.ticker: p for p in e.client.get_portfolio()}, OHNE_MARKT_STOP,
                          e._get_swing_strategy(OHNE_MARKT_STOP))
    assert not b.depot


def test_26_nur_ein_verkauf():
    """Treffen Stop oder Gewinnziel und Trendbruch am selben Tag zusammen, wird genau einmal verkauft"""
    for kurs, grund in ((95.0, "Stop-Loss"), (999.0, "Take-Profit")):
        b, e, k = trend_position(BRUCH)
        assert durchlauf(b, e, kurs, OHNE_MARKT_STOP) is None and len(b.gesendet) == 1, kurs
        assert grund in geschlossen(e)[0]["exit_reason"] and gemeldet("Verkauf AAA_US_EQ") == 1
        MELDUNGEN.clear()


if __name__ == "__main__":
    alle(globals(), "Stop")
