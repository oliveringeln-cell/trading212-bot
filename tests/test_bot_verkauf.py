"""Tests: Der Verkauf, der Not-Aus-Knopf (kill) und der Abgleich zwischen Journal und Broker.
Echte Engine und echter Client vor einem nachgebauten Broker (tests/bot_hilfen.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_verkauf.py   (aus dem Projektordner, venv aktiv)"""
import json

import httpx
from bot_hilfen import MELDUNGEN, S, UHR, Broker, alle, be, bot, fehler, geschlossen, gemeldet, kaufe, nah, trade

from app.state import BotStatus
from app.trading212_client import OrderStatusUnknownError, Trading212ApiError

AAA, EUR, FREMD, FUELL = "AAA_US_EQ", "BBBd_EQ", "FREMD_US_EQ", "FUELL1_US_EQ"
LANGE = be.BotEngine._FEHLT_DURCHLAEUFE                         # so viele Durchlaeufe lang muss eine Position ohne Beleg fehlen


def aufbau(ticker: str = AAA, menge: float = 2.0, kurs: float = 100.0, stop: float = 96.0, stop_im_markt: bool = True, **k):
    """Bot mit einer offenen Position (Kauf zu `kurs`) und Stop im Markt."""
    b = Broker()
    b.neu(AAA, 100.0)
    b.neu(EUR, 100.0, waehrung="EUR")
    e = bot(b, **k)
    e._fx_to_account(AAA, "US", S)                              # Wechselkurs des Tages ist geladen
    t = kaufe(e, b, ticker, menge, kurs, stop)
    if stop_im_markt:
        assert e.broker_stops.sync(ticker, menge, stop, kurs) == "placed"
    b.gesendet.clear()
    b.anfragen.clear()
    return b, e, t


# ================================================================ Normaler Verkauf
def test_01_verkauf_komplett():
    """Verkauf: Stop im Markt weg, alle Aktien genau einmal verkauft, Journal kennt echten Kurs und Gewinn in Euro"""
    b, e, t = aufbau()
    b.kurs(AAA, 96.0)
    b.rutsch = 0.9
    e._exit_position(t, AAA, 96.0, "Stop-Loss ausgeloest", S, signal_price=96.0)
    assert b.gesendet == [("market", {"ticker": AAA, "quantity": -2.0})] and not b.depot and not b.stops()
    z = geschlossen(e)[0]
    assert z["exit_price"] == 95.1 and z["exit_price_source"] == "broker" and z["exit_signal_price"] == 96.0
    assert z["t212_exit_order_id"] == str(b.orders[-1]["id"])
    # (95,1 - 100) x 2 Stueck x 0,8 = -7,84 EUR, minus Gebuehr 0,3 % von 160 EUR = 0,48 EUR
    assert nah(z["pnl_abs"], -8.32) and z["exit_reason"].startswith("Stop-Loss ausgeloest")
    assert gemeldet("-8.32") == 1 and gemeldet("Verkauf") == 1 and e.broker_stops.record(AAA) is None


def test_02_warten_bis_die_aktien_frei_sind():
    """Nach dem Storno des Stops gibt der Broker die Aktien verzoegert frei: Der Bot wartet das ab"""
    b, e, t = aufbau()
    b.freigabe_s = 2.9
    e._exit_position(t, AAA, 95.0, "Stop", S)
    assert not b.depot and "abgeglichen" not in geschlossen(e)[0]["exit_reason"]


def test_03_ohne_stop_im_markt():
    """Liegt kein Stop im Markt, wird sofort verkauft, ohne Storno und ohne Warten. Ausgeschaltet geht der Verkauf auch"""
    b, e, t = aufbau(stop_im_markt=False)
    start = UHR.jetzt
    e._exit_position(t, AAA, 95.0, "Stop", S)
    assert not b.depot and not any(m == "DELETE" for _, m, _, _ in b.anfragen)
    assert next(z for z, m, _, _ in b.anfragen if m == "POST") == start, "sofort verkaufen, nicht erst warten"
    b, e, t = aufbau()
    b.orders[0]["status"] = "CANCELLED"                         # von Hand in der App storniert, Schalter aus
    e._exit_position(t, AAA, 95.0, "Stop", {**S, "swing_broker_stop_enabled": False})
    assert not b.depot


def test_03b_stop_verschwunden():
    """Der Stop liegt nicht mehr da, und niemand weiss warum: Hat er gerade verkauft? Erst nach einer Minute verkauft der Bot selbst"""
    b, e, t = aufbau()
    b.orders.clear()
    e._exit_position(t, AAA, 95.0, "Stop", S)
    assert b.menge(AAA) == 2.0 and trade(e, AAA) is not None and not b.verkaeufe()
    UHR.vor(seconds=61)
    e._exit_position(t, AAA, 95.0, "Stop", S)
    assert not b.depot and trade(e, AAA) is None and len(b.verkaeufe()) == 1


# ================================================================ Echter Verkaufskurs
def test_04_kurs_aus_der_historie():
    """Der Verkaufskurs kommt aus der Order-Historie, auch wenn sie erst nach einigen Sekunden aktuell ist"""
    for spaet in (0.0, 3.9):
        b, e, t = aufbau(stop_im_markt=False)
        b.rutsch, b.historie_nach_s = 1.0, spaet
        b._neue_order("MARKET", {"ticker": FUELL, "quantity": 1.0})
        e._exit_position(t, AAA, 100.0, "Test", S)
        z = geschlossen(e)[0]
        assert (z["exit_price"], z["exit_price_source"]) == (99.0, "broker"), (spaet, z["exit_price_source"])


def test_05_kurs_aus_dem_kontostand():
    """Schweigt die Historie, ergibt sich der Kurs aus der Kontostands-Aenderung, aber nur wenn er plausibel ist"""
    for rutsch, soll in ((1.0, (99.0, "kontostand")), (2.9, (97.1, "kontostand")), (3.1, (100.0, "schaetzung")),
                         (-2.9, (102.9, "kontostand")), (-3.1, (100.0, "schaetzung"))):
        b, e, t = aufbau(ticker=EUR, stop_im_markt=False)
        b.rutsch, b.historie_nach_s = rutsch, 9999
        e._exit_position(t, EUR, 100.0, "Test", S)
        z = geschlossen(e)[0]
        assert nah(z["exit_price"], soll[0]) and z["exit_price_source"] == soll[1], (rutsch, z["exit_price"])
    b, e, t = aufbau(ticker=EUR, kurs=0.5, stop=0.45, stop_im_markt=False)                 # auch bei Aktien unter 1 Euro
    b.rutsch, b.historie_nach_s = 0.005, 9999
    e._exit_position(t, EUR, 0.5, "Test", S)
    assert nah(geschlossen(e)[0]["exit_price"], 0.495) and geschlossen(e)[0]["exit_price_source"] == "kontostand"
    b, e, t = aufbau(stop_im_markt=False)                       # USD-Aktie, verkauft zu 100 Dollar = 80 Euro
    b.historie_nach_s = 9999
    e._exit_position(t, AAA, 98.0, "Test", S)
    assert geschlossen(e)[0]["exit_price"] in (98.0, 100.0), "geschaetzt oder umgerechnet, aber nie der Euro-Betrag als Dollar-Kurs"


def test_06_kurs_ohne_auskunft():
    """Historie und Kontostand nicht abrufbar: verkauft wird trotzdem, im Journal steht der geschaetzte Kurs"""
    b, e, t = aufbau(ticker=EUR, stop_im_markt=False)
    b.stoere("GET", "/history/orders", 500, mal=9)
    b.stoere("GET", "/account/cash", 500, mal=9)
    e._exit_position(t, EUR, 97.0, "Test", S)
    assert not b.depot and geschlossen(e)[0]["exit_price"] == 97.0 and geschlossen(e)[0]["exit_price_source"] == "schaetzung"
    b.stoere("GET", "/history/orders", 500, mal=9)
    b.anfragen.clear()
    assert e._sell_fill_price("1", EUR, 2.0, None, 97.0) == (97.0, "schaetzung")
    assert sum(p.endswith("/history/orders") for _, _, p, _ in b.anfragen) == 4, "bis zu 4-mal nachsehen"
    b.stoerungen.clear()
    assert e._sell_fill_price("1", EUR, 0.0, 500.0, 97.0) == (97.0, "schaetzung")          # Menge 0: nicht teilen
    # Ohne Order-Nummer ist die Historie nutzlos, gerechnet wird mit dem Kontostand
    b, e, t = aufbau(ticker=EUR, stop_im_markt=False)
    start = UHR.jetzt
    assert e._sell_fill_price(None, EUR, 2.0, b.geld - 198.0, 100.0) == (99.0, "kontostand")
    assert not any(p.endswith("/history/orders") for _, _, p, _ in b.anfragen) and UHR.jetzt - start < 1.5
    # Kontostand nur nach dem Verkauf nicht abrufbar: Der Verkauf steht trotzdem im Journal
    b, e, t = aufbau(ticker=EUR, stop_im_markt=False)
    b.historie_nach_s = 9999
    b.stoere("GET", "/account/cash", 500, erst_nach=1)
    e._exit_position(t, EUR, 97.0, "Test", S)
    assert geschlossen(e)[0]["exit_price"] == 97.0 and geschlossen(e)[0]["exit_price_source"] == "schaetzung"


def test_07_richtige_order_in_der_historie():
    """In der Historie wird die eigene Order an der Nummer erkannt, in jedem Format, das Trading 212 liefert"""
    b, e, t = aufbau(stop_im_markt=False)
    fertig = {"status": "FILLED", "quantity": -2.0}
    fremd = {"order": {"id": 1, **fertig}, "fill": {"price": 50.0}}
    for daten in ({"items": [fremd, {"order": {"id": 9, **fertig}, "fill": {"price": 99.5}}]}, [fremd, {"id": 9, **fertig, "fillPrice": 99.5}],
                  {"data": [fremd, "kaputt", {"id": "9", "order": {**fertig, "averagePrice": 99.5}}]},
                  # je Teilausfuehrung eine Zeile: Es zaehlt der mittlere Kurs aller Teile
                  {"items": [{"order": {"id": 9, **fertig}, "fill": {"price": 100.0, "quantity": -1.5}}, fremd,
                             {"order": {"id": 9, **fertig}, "fill": {"price": 98.0, "quantity": -0.5}}]}):
        b.stoere("GET", "/history/orders", lambda: httpx.Response(200, json=daten))
        assert e._sell_fill_price("9", AAA, 2.0, None, 77.0) == (99.5, "broker"), daten
    b.stoere("GET", "/history/orders", lambda: httpx.Response(200, json={"items": [fremd, {"id": 9, **fertig}]}), mal=4)
    assert e._sell_fill_price("9", AAA, 2.0, None, 77.0) == (77.0, "schaetzung"), "ohne Kurs nichts erfinden"
    ablage = e.ordner / "last_sell_history_item.json"           # der Eintrag wird zum Nachpruefen abgelegt
    assert json.loads(ablage.read_text()) == {"id": 9, **fertig}
    ablage.unlink()
    ablage.mkdir()                                              # Ablegen klappt nicht: Kurs trotzdem verwenden
    b.stoere("GET", "/history/orders", lambda: httpx.Response(200, json=[{"id": 9, **fertig, "price": 99.5}]))
    assert e._sell_fill_price("9", AAA, 2.0, None, 77.0) == (99.5, "broker")


def test_08_kurs_in_allen_schreibweisen():
    """Ausfuehrungskurs lesen: bekannte Feldnamen oder Betrag geteilt durch Menge. Unsinn ergibt keinen Kurs"""
    lies = be.BotEngine._extract_fill_price
    for name in ("price", "fillPrice", "filledPrice", "averageFillPrice", "averagePrice"):
        for wo in (lambda v: {"fill": v}, lambda v: v, lambda v: {"order": v}):
            assert lies(wo({name: 12.5})) == 12.5, name
    assert lies({"fill": {"price": 12.5}, "price": 99.0, "order": {"price": 98.0}}) == 12.5, "Ausfuehrung zaehlt zuerst"
    assert lies({"filledValue": -25.0, "filledQuantity": 2}) == 12.5
    assert lies({"order": {"filledValue": 25.0, "quantity": -2}}) == 12.5
    assert lies({"fill": {"filledValue": 25, "filledQuantity": 2.0}}) == 12.5
    assert lies({"price": 0.5}) == 0.5
    for unsinn in (None, "x", {}, {"price": 0}, {"price": -5.0}, {"price": "12"}, {"filledValue": 25.0}, {"order": None},
                   {"filledValue": 25.0, "filledQuantity": 0}, {"filledValue": 25.0, "quantity": 0}, {"filledValue": "25", "quantity": 2},
                   {"filledValue": 25.0, "quantity": "2"}, {"fill": 5, "order": 6}):
        assert lies(unsinn) is None, unsinn


# ================================================================ Wenn beim Verkauf etwas schiefgeht
def test_09_position_ist_schon_weg():
    """Der Broker hat die Aktien nicht mehr (z. B. von Hand verkauft): Journal wird geschlossen, kein Dauerversuch"""
    b, e, t = aufbau(stop_im_markt=False)
    b.depot.clear()
    e._exit_position(t, AAA, 97.0, "Stop", S)
    z = geschlossen(e)[0]
    assert z["exit_price"] == 97.0 and "bereits geschlossen" in z["exit_reason"] and len(b.gesendet) == 1


def test_10_verkauf_scheitert():
    """Andere Fehler: Position bleibt im Journal offen, damit der naechste Durchlauf es wieder versucht"""
    b, e, t = aufbau(stop_im_markt=False)
    b.stoere("POST", "/market", (400, "market closed"))
    fehler(Trading212ApiError, e._exit_position, t, AAA, 97.0, "Stop", S)
    assert trade(e, AAA) is not None and b.menge(AAA) == 2.0 and not gemeldet("P&L"), "nicht als verkauft melden"
    b.stoere("POST", "/market", "verschluckt")
    fehler(OrderStatusUnknownError, e._exit_position, t, AAA, 97.0, "Stop", S)
    assert trade(e, AAA) is not None and gemeldet("Verkauf AAA_US_EQ unklar") == 1 and len(b.gesendet) == 2


def test_11_journal_klemmt():
    """Journal kurz gesperrt: bis zu 3 Versuche. Klappt es nie, bleibt der Trade offen und der Mensch erfaehrt es"""
    b, e, t = aufbau(stop_im_markt=False)
    echt, klemmt = e.journal.log_exit, {"mal": 2}
    def gesperrt(*a, **k):
        klemmt["mal"] -= 1
        if klemmt["mal"] >= 0:
            raise OSError("database is locked")
        return echt(*a, **k)
    e.journal.log_exit = gesperrt
    e._exit_position(t, AAA, 97.0, "Stop", S)
    assert trade(e, AAA) is None and not gemeldet("Journal-Fehler") and klemmt["mal"] == -1
    b, e, t = aufbau(stop_im_markt=False)
    versuche = []
    def klemmt_immer(*a, **k):
        versuche.append(UHR.jetzt)
        raise OSError("Platte voll")
    e.journal.log_exit = klemmt_immer
    vorher = len(MELDUNGEN)
    assert e._close_in_journal(t, AAA, 97.0, "Stop", None, S) is None and gemeldet("Platte voll") == 1
    assert len(versuche) == 3 and versuche[-1] - versuche[0] >= 1, "zwischen den Versuchen kurz warten"
    e._exit_position(t, AAA, 97.0, "Stop", S)
    assert trade(e, AAA) is not None and gemeldet("Journal-Fehler") == 1 and len(MELDUNGEN) == vorher + 1, "einmal melden, nicht jede Minute"


def test_12_gewinn_ohne_waehrungsgebuehr():
    """Euro-Aktie: keine Waehrungsgebuehr, kein Wechselkurs. Ist die Waehrung unklar, wird mit Gebuehr gerechnet"""
    b, e, t = aufbau(ticker=EUR, stop_im_markt=False)
    b.kurs(EUR, 110.0)
    e._exit_position(t, EUR, 110.0, "Ziel", S)
    assert nah(geschlossen(e)[0]["pnl_abs"], 20.0) and nah(geschlossen(e)[0]["pnl_pct"], 10.0)
    assert e._round_trip_fee_pct(EUR, S) == 0 and nah(e._round_trip_fee_pct(AAA, S), 0.3)
    e.client.is_fx_trade = lambda t: 1 / 0
    assert nah(e._round_trip_fee_pct(EUR, S), 0.3)


def test_13_trockenlauf():
    """Trockenlauf: kein Kontakt zum Broker, Journal wird mit dem uebergebenen Kurs geschlossen"""
    b, e, t = aufbau(stop_im_markt=False, trocken=True)
    e._exit_position(t, AAA, 97.0, "Stop", S)
    assert not b.gesendet and b.menge(AAA) == 2.0 and geschlossen(e)[0]["exit_price"] == 97.0
    assert not any(m == "DELETE" for _, m, _, _ in b.anfragen)


# ================================================================ Not-Aus-Knopf
def zwei_positionen(**k):
    b, e, t = aufbau(**k)
    kaufe(e, b, EUR, 3.0, 50.0, 45.0)
    b.depot[b.neu(FREMD, 20.0)] = [4.0, 18.0]                   # von Hand gekauft, nicht vom Bot
    b.neu("LEER_US_EQ", 1.0)
    b.depot["LEER_US_EQ"] = [0.0, 1.0]
    return b, e


def test_14_kill_verkauft_alles_vom_bot():
    """Not-Aus-Knopf: Bot gestoppt, alle Bot-Positionen verkauft, Stops storniert, fremde Aktien bleiben"""
    b, e = zwei_positionen()
    e.state.update(status=BotStatus.RUNNING)
    e._pause_event.set()
    b.titel[AAA]["kurs"] = 103.0
    r = e.kill()
    assert sorted(r["closed_positions"]) == [AAA, EUR] and r["errors"] == []
    assert b.menge(AAA) == 0 and b.menge(EUR) == 0 and b.menge(FREMD) == 4.0 and not b.stops()
    assert [o["quantity"] for _, o in b.gesendet] == [-2.0, -3.0]
    assert e._stop_event.is_set() and not e._pause_event.is_set() and e.state.status == BotStatus.STOPPED
    z = {x["ticker"]: x for x in geschlossen(e)}
    assert z[AAA]["exit_price"] == 103.0 and z[EUR]["exit_price"] == 50.0 and "Kill-Switch" in z[AAA]["exit_reason"]
    assert nah(z[EUR]["pnl_abs"], 0.0) and "0.30% Rundtrip" in z[AAA]["exit_reason"]
    assert gemeldet("KILL-SWITCH") == 1 and gemeldet(AAA) == 1


def test_15_kill_alles():
    """Mit liquidate_all werden auch von Hand gekaufte Aktien verkauft (auch Bruchstuecke mit Stop), jede genau einmal"""
    b, e = zwei_positionen()
    b.depot[FREMD] = [0.5, 18.0]
    assert e.broker_stops.sync(FREMD, 0.5, 15.0, 20.0) == "placed"
    b.gesendet.clear()
    r = e.kill(liquidate_all=True)
    assert not [t for t in b.depot if t != "LEER_US_EQ"] and len(b.gesendet) == 3 and not b.stops()
    assert any(FREMD in x for x in r["closed_positions"]) and not any("LEER" in x for x in r["closed_positions"] + r["errors"])
    assert e.kill(liquidate_all=True) == {"closed_positions": [], "errors": []}, "beim zweiten Druck ist nichts mehr da"


def test_16_kill_trotz_fehler():
    """Scheitert ein Verkauf, werden die anderen trotzdem verkauft. Der Fehler wird gemeldet, der Trade bleibt offen"""
    b, e = zwei_positionen()
    b.stoere("POST", "/market", (400, "market closed"))
    r = e.kill(liquidate_all=True)
    assert b.menge(AAA) == 2.0 and b.menge(EUR) == 0 and b.menge(FREMD) == 0
    assert len(r["errors"]) == 1 and r["errors"][0].startswith(AAA) and trade(e, AAA) is not None and gemeldet("market closed") == 1
    assert len(b.gesendet) == 3, "kein zweiter Versuch fuer AAA im selben Not-Aus"
    b, e = zwei_positionen()                                    # fremde Aktie laesst sich nicht verkaufen
    b.stoere("POST", "/market", (400, "market closed"), erst_nach=2)
    r = e.kill(liquidate_all=True)
    assert len(r["errors"]) == 1 and r["errors"][0].startswith(FREMD) and len(r["closed_positions"]) == 2
    b, e = zwei_positionen()                                    # Depot nicht lesbar
    b.stoere("GET", "/portfolio", 500, mal=99)
    r = e.kill(liquidate_all=True)
    for t in (AAA, EUR):
        assert b.menge(t) == 0 or any(x.startswith(t) for x in r["errors"]), "was liegen bleibt, wird gemeldet"
    assert b.menge(FREMD) == 4.0 and any("Portfolio-Abruf fehlgeschlagen" in x for x in r["errors"])


def test_17_kill_im_trockenlauf():
    """Not-Aus im Trockenlauf: Journal zu, aber keine einzige Order. Ohne Position gilt der Kaufkurs"""
    b, e = zwei_positionen(trocken=True, stop_im_markt=False)
    del b.depot[AAA]
    b.titel[EUR]["kurs"] = 55.0
    assert len(e.kill()["closed_positions"]) == 2 and not e.journal.get_all_open_trades()
    e.kill(liquidate_all=True)
    assert not b.gesendet
    z = {x["ticker"]: x for x in geschlossen(e)}
    assert z[AAA]["exit_price"] == 100.0 and z[EUR]["exit_price"] == 55.0
    b, e, _ = aufbau()
    b.depot.clear()
    e.journal.log_exit(1, exit_price=1.0, exit_reason="x", t212_exit_order_id=None)
    MELDUNGEN.clear()
    assert e.kill()["closed_positions"] == [] and gemeldet("keine Position") == 1


# ================================================================ Abgleich Journal und Broker
def abgleich(e, mal: int = 1):
    for _ in range(mal):
        e._reconcile_journal(e.client.get_portfolio(), S)


def test_18_abgleich_erst_nach_zehn_minuten():
    """Fehlt eine Position beim Broker ohne Beleg, wird sie erst nach 10 Durchlaeufen in Folge ausgetragen (leeres Depot, Aussetzer)"""
    assert LANGE == 10
    b, e, t = aufbau(stop_im_markt=False)
    depot = dict(b.depot)
    abgleich(e, LANGE + 1)
    assert trade(e, AAA) is not None, "Position ist da: nichts tun"
    b.depot.clear()
    abgleich(e, LANGE - 1)
    assert trade(e, AAA) is not None
    b.depot.update(depot)                                       # wieder da: Zaehler beginnt von vorn
    abgleich(e)
    b.depot.clear()
    abgleich(e, LANGE - 1)
    assert trade(e, AAA) is not None and not MELDUNGEN
    abgleich(e)
    assert trade(e, AAA) is None and gemeldet("Journal abgeglichen") == 1 and not b.gesendet
    abgleich(e, 3)
    assert len(MELDUNGEN) == 1


def test_19_abgleich_kurs():
    """Kurs beim Austragen: der des Stops im Markt, sonst letzter bekannter Kurs, sonst Stop-Preis, sonst Kaufkurs"""
    b, e, t = aufbau()                                          # Stop im Markt hat waehrend eines Ausfalls verkauft
    e.state.set_signal(AAA, "HOLD", "", 98.0, {})
    b.kurs(AAA, 95.0)
    assert not b.depot
    abgleich(e, 2)
    z = geschlossen(e)[0]
    assert z["exit_price"] in (95.0, 95.71) and "im Markt" in z["exit_reason"], "echter Kurs oder Stop-Preis, nicht die alten 98"
    b, e, t = aufbau(stop_im_markt=False)
    b.depot.clear()
    e.state.set_signal(AAA, "HOLD", "", 98.0, {})
    abgleich(e, LANGE)
    assert geschlossen(e)[0]["exit_price"] == 98.0
    b, e, t = aufbau(kurs=0.8, stop=0.7, stop_im_markt=False)   # auch bei Aktien unter 1 Euro
    b.depot.clear()
    e.state.set_signal(AAA, "HOLD", "", 0.75, {})
    abgleich(e, LANGE)
    assert geschlossen(e)[0]["exit_price"] == 0.75
    b, e, t = aufbau(stop_im_markt=False)
    b.depot.clear()
    abgleich(e, LANGE)
    assert geschlossen(e)[0]["exit_price"] == 96.0 and "Stop-Preis als Naeherung" in geschlossen(e)[0]["exit_reason"]
    b, e, t = aufbau(stop_im_markt=False, stop=0.0)
    b.depot.clear()
    abgleich(e, LANGE)
    assert geschlossen(e)[0]["exit_price"] == 100.0


def test_20_abgleich_nur_fehlende():
    """Nur der fehlende Titel wird ausgetragen, alle anderen bleiben offen. Im Trockenlauf passiert nichts"""
    b, e = zwei_positionen(stop_im_markt=False)
    del b.depot[AAA]
    abgleich(e, LANGE)
    assert trade(e, AAA) is None and trade(e, EUR) is not None
    b.depot.clear()
    b.depot[EUR] = [0.0, 50.0]                                  # Bestand 0 zaehlt nicht als Position
    abgleich(e, LANGE)
    assert trade(e, EUR) is None
    b, e = zwei_positionen(stop_im_markt=False)                 # der erste ist da, der zweite fehlt
    del b.depot[EUR]
    abgleich(e, LANGE)
    assert trade(e, AAA) is not None and trade(e, EUR) is None
    b, e = zwei_positionen(stop_im_markt=False)                 # beide fehlen
    b.depot.clear()
    abgleich(e, LANGE)
    assert not e.journal.get_all_open_trades()
    b, e = zwei_positionen(stop_im_markt=False, trocken=True)
    b.depot.clear()
    abgleich(e, LANGE + 1)
    assert len(e.journal.get_all_open_trades()) == 2


def test_21_abgleich_nach_neuem_kauf():
    """Neu gekauft, und das Depot hinkt nach: Der Trade bleibt offen, auch wenn derselbe Titel frueher schon einmal fehlte"""
    def neu_gekauft_und_noch_nicht_im_depot(b, e):
        kaufe(e, b, AAA, 1.0, 100.0, 96.0)
        b.depot.clear()
        abgleich(e)
        assert trade(e, AAA) is not None
    b, e, t = aufbau(stop_im_markt=False)
    b.depot.clear()
    abgleich(e, LANGE)                                          # beim ersten Mal gefehlt und ausgetragen
    assert trade(e, AAA) is None
    neu_gekauft_und_noch_nicht_im_depot(b, e)
    b, e, t = aufbau(stop_im_markt=False)
    b.depot.clear()
    abgleich(e)                                                 # einmal gefehlt, dann normal verkauft
    e.journal.log_exit(t["id"], exit_price=97.0, exit_reason="Test", t212_exit_order_id=None)
    abgleich(e)
    neu_gekauft_und_noch_nicht_im_depot(b, e)


def test_22_neuer_kauf_nach_ausgeloestem_stop():
    """Hat der Stop im Markt verkauft, bekommt der naechste Kauf im selben Titel sofort wieder einen eigenen Stop"""
    b, e, t = aufbau()
    e._tick(S)
    assert len(b.stops()) == 1
    b.kurs(AAA, 95.0)
    for _ in range(2):
        UHR.vor(minutes=1)
        e._tick(S)
    assert trade(e, AAA) is None and not b.stops()
    kaufe(e, b, AAA, 2.0, 95.0, 91.0)
    e._tick(S)
    assert [(o["quantity"], o["stopPrice"]) for o in b.stops()] == [(-2.0, 90.73)]


if __name__ == "__main__":
    alle(globals(), "Verkauf, Not-Aus-Knopf, Abgleich")
