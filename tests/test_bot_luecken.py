"""Tests: weitere Ablaeufe im Swing-Teil und beim Kill-Switch.

Ein Werkzeug hat absichtlich kleine Fehler in den Bot eingebaut (gemeinsam/wissen/mutationstests.md). Hier stehen die Ablaeufe, in
denen sich solche Fehler zeigen, die vorher kein Test bemerkt hat.
Echte Engine und echter Client vor einem nachgebauten Broker (tests/bot_hilfen.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_luecken.py   (aus dem Projektordner, venv aktiv)"""
import json

import httpx
from bot_hilfen import (MELDUNGEN, S, UHR, Broker, alle, bot, fehler, frisch, gemeldet, geschlossen, kaufe, kaufsignal, ohne_abfragepausen,
                        trade)

from app.trading212_client import Trading212ApiError

AAA, ETF = "AAA_US_EQ", "SXRVd_EQ"
KONTOSTAND, DEPOT = "/equity/account/cash", "/equity/portfolio"


def position(menge: float = 1.0, eigene: float = 0.0, **k):
    """Der Bot haelt `menge` Aktien zu 100 Dollar, sein Stop steht bei 95. Der Stop im Markt liegt schon beim Broker, bei 94,72.
    eigene = so viele Aktien desselben Titels hat ein Mensch dazugekauft und eingetragen."""
    b = Broker()
    e = bot(b, **k)
    kaufe(e, b, AAA, menge, 100.0, 95.0)
    if eigene:
        eintragen(e, {AAA: eigene})
        b.depot[AAA][0] += eigene
    e._tick(k.get("einstellungen") or S)
    assert len(b.stops(AAA)) == 1 and trade(e, AAA)["quantity"] == menge
    UHR.vor(minutes=2)
    MELDUNGEN.clear()
    b.gesendet.clear()
    return b, e


def eintragen(e, eigene: dict) -> None:
    """Der Mensch traegt ein, welche Stuecke ihm gehoeren."""
    (e.ordner / "eigene_bestaende.json").write_text(json.dumps(eigene), encoding="utf-8")


def ohne_kontostand(b, e, einstellungen: dict = S) -> Trading212ApiError:
    """Ein Durchlauf, bei dem Trading 212 den Kontostand nicht nennt. Diesen Fehler meldet der Bot."""
    b.stoere("GET", KONTOSTAND, (500, "Konto klemmt"), mal=9)
    exc = fehler(Trading212ApiError, e._tick, einstellungen)
    b.stoerungen.clear()
    return exc


def verkauft(b) -> list:
    """Die Verkaeufe des Bots, ohne Stops: [Stueck]"""
    return [-v["quantity"] for v in b.verkaeufe()]


# ================================================================ Trading 212 nennt den Kontostand nicht
def test_01_ohne_kontostand_stop_im_markt_hat_ausgeloest():
    """Kontostand fehlt, und der Stop im Markt hat gerade verkauft: Der Trade wird trotzdem gleich mit dem echten Kurs geschlossen"""
    b, e = position()
    b.kurs(AAA, 94.5)
    ohne_kontostand(b, e)
    assert trade(e, AAA) is None and geschlossen(e)[0]["exit_price"] == 94.5 and not verkauft(b), geschlossen(e)


def test_02_ohne_kontostand_nach_dem_kill_switch():
    """Kill-Switch, waehrend der Bot ohne Kontostand das Depot laedt: Danach fasst dieser Durchlauf nichts mehr an, auch nicht den Stop"""
    b, e = position()
    b.titel[AAA]["kurs"] = 94.9                                 # unter dem Stop des Bots, ueber dem im Markt
    echt = e.client.get_portfolio

    def gedrueckt():
        e._stop_event.set()
        return echt()
    e.client.get_portfolio = gedrueckt
    ohne_kontostand(b, e)
    assert len(b.stops(AAA)) == 1 and not verkauft(b) and trade(e, AAA), "ab hier verkauft nur noch der Kill-Switch"


def test_03_ohne_kontostand_anderes_konto():
    """Der Ordner data/ gehoert zu einem anderen Konto, und der Kontostand fehlt: Die Aktien in diesem Konto verkauft der Bot nicht"""
    b, e = position()
    (e.ordner / "konto.json").write_text('{"konto": "0123456789abcdef"}', encoding="utf-8")
    e = bot(b, ordner=e.ordner)
    b.titel[AAA]["kurs"] = 90.0
    for _ in range(3):
        ohne_kontostand(b, e)
        UHR.vor(minutes=1)
    assert b.menge(AAA) == 1.0 and not b.gesendet and trade(e, AAA), b.gesendet


def test_04_ohne_kontostand_im_anderen_modus():
    """Kontostand fehlt im Intraday-Modus: Dessen Trades haben eigene Regeln, die Swing-Regeln verkaufen sie nicht"""
    b, e = position()
    b.titel[AAA]["kurs"] = 94.9
    ohne_kontostand(b, e, {**S, "strategy_mode": "intraday"})
    assert not verkauft(b) and len(b.stops(AAA)) == 1 and trade(e, AAA)
    ohne_kontostand(b, e)
    assert verkauft(b) == [1.0], "im Swing-Modus gilt der Stop des Bots auch ohne Kontostand"


def test_05_ohne_kontostand_und_ohne_depot():
    """Kontostand und Depot fehlen beide: Gemeldet wird der Kontostand, nicht der Fehler danach"""
    b, e = position()
    b.stoere("GET", DEPOT, (500, "Depot klemmt"), mal=9)
    assert "Konto klemmt" in str(ohne_kontostand(b, e))


# ================================================================ Gehoert data/ zu diesem Konto?
def test_06_kontonummer_fehlt_beim_start():
    """Nennt Trading 212 die Kontonummer beim ersten Durchlauf nicht, kauft der Bot nichts. Danach geht es ohne Rueckfrage weiter"""
    for antwort in (lambda: httpx.Response(200, json={"currencyCode": "EUR"}), (500, "klemmt")):
        frisch()
        x = kaufsignal()
        x.b.stoere("GET", "/equity/account/info", antwort)
        x.e._tick(x.st)
        assert not x.b.gesendet and not (x.e.ordner / "konto.json").exists(), "ohne Nummer wird auch nichts gemerkt"
        UHR.vor(minutes=1)
        x.e._tick(x.st)
        assert x.b.kaeufe() and not gemeldet("Konto"), MELDUNGEN


def test_07_konto_datei_nicht_schreibbar():
    """data/konto.json laesst sich nicht speichern (Platte voll): Der Bot verwaltet seine Position trotzdem weiter"""
    b = Broker()
    e = bot(b)
    kaufe(e, b, AAA, 1.0, 100.0, 95.0)
    (e.ordner / "konto.json.tmp").mkdir()                       # steht im Weg: Die Datei laesst sich nicht anlegen
    b.titel[AAA]["kurs"] = 94.9
    e._tick(S)
    assert verkauft(b) == [1.0] and not (e.ordner / "konto.json").exists()


def test_08_trockenlauf_mit_fremdem_ordner():
    """Im Trockenlauf wird nichts gesendet, da darf der Ordner data/ auch zu einem anderen Konto gehoeren"""
    x = kaufsignal(trocken=True)
    (x.e.ordner / "konto.json").write_text('{"konto": "0123456789abcdef"}', encoding="utf-8")
    x.e._tick(x.st)
    assert trade(x.e, AAA) and not x.b.gesendet, "der Trockenlauf kauft auf dem Papier"


# ================================================================ Verkauf abgelehnt, weil die Aktien reserviert sind
def test_09_storno_dauert_laenger():
    """Der Stop ist storniert, die Aktien sind aber erst nach 12 Sekunden frei: Der zweite Versuch wartet und klappt im selben Durchlauf"""
    b, e = position()
    b.freigabe_s = 12.0
    b.titel[AAA]["kurs"] = 94.9
    e._tick(S)
    assert verkauft(b) == [1.0, 1.0] and not b.depot and trade(e, AAA) is None, b.gesendet


def test_10_storno_scheitert_einmal():
    """Das Storno des Stops scheitert, deshalb wird der Verkauf abgelehnt. Der Bot storniert noch einmal und verkauft im selben Durchlauf,
    auch wenn der Stop fuer eine andere Menge im Markt liegt als verkauft wird"""
    for menge_im_markt in (1.0, 0.6):
        frisch()
        b, e = position()
        b.stops(AAA)[0]["quantity"] = -menge_im_markt
        b.stoere("DELETE", "", (500, "klemmt"), mal=3)          # so oft versucht es der Client bei einem Storno von sich aus
        b.titel[AAA]["kurs"] = 94.9
        e._tick(S)
        assert not b.depot and not b.stops(AAA) and trade(e, AAA) is None, (menge_im_markt, b.depot, b.stops())


def test_11_vergessener_stop_im_markt():
    """broker_stops.json ging verloren, der Stop liegt aber noch beim Broker und reserviert die Aktien. Muss der Bot verkaufen, findet er
    ihn, storniert ihn und verkauft im selben Durchlauf"""
    b, e = position()
    e.broker_stops.orders.clear()
    e._exit_position(trade(e, AAA), AAA, 94.9, "Stop-Loss", S)
    assert not b.depot and not b.stops(AAA) and trade(e, AAA) is None, (b.depot, b.stops())


def test_12_stop_des_bots_neben_dem_des_menschen():
    """broker_stops.json ging verloren. Im Markt liegen zwei gleich grosse Stops, einer vom Menschen fuer seine Aktien, einer vom Bot, und davor
    steht in der Liste noch einer zu einem anderen Titel: Der Bot findet seinen und setzt keinen zweiten"""
    b, e = position(eigene=2.0)
    seiner = b.stops(AAA)[0]
    b.orders.insert(0, {**seiner, "id": 4000, "stopPrice": 80.0, "von": "WEB"})
    b.orders.insert(0, {**seiner, "id": 4001, "ticker": "BBB_US_EQ", "von": "WEB"})
    b._zeige = lambda o: {**Broker._zeige(o), "initiatedFrom": o.get("von", "API")}
    e.broker_stops.orders.clear()
    e._tick(S)
    assert e.broker_stops.record(AAA)["id"] == str(seiner["id"]) and len(b.stops(AAA)) == 2 and not b.gesendet, (e.broker_stops.orders, b.gesendet)


def test_13_neuer_stop_ohne_antwort():
    """Der alte Stop verschwand spurlos. Zum neuen fehlt die Antwort, und auch die Liste der Orders klemmt gerade. Eine Minute spaeter findet
    der Bot ihn dort. Damit ist die Sache geklaert, der Kill-Switch verkauft ohne Warnung"""
    b, e = position()
    b.stops(AAA)[0]["status"] = "WEG"                           # weder offen noch in der Historie
    b.titel[AAA]["kurs"] = 106.0                                # bei diesem Kurs zieht der Bot ihn nach
    b.stoere("POST", "/stop", "antwort_weg")
    liste, geklemmt = e.client.get_open_orders, []

    def klemmt_einmal():
        if b.gesendet and not geklemmt:
            geklemmt.append(True)
            raise Trading212ApiError("502 klemmt", 502)
        return liste()
    e.client.get_open_orders = klemmt_einmal
    for _ in range(20):
        e._tick(S)
        UHR.vor(minutes=1)
    assert geklemmt and len(b.stops(AAA)) == 1 and e.broker_stops.record(AAA) and [art for art, _ in b.gesendet] == ["stop"], b.gesendet
    assert e.kill() == {"closed_positions": [AAA], "errors": []} and not b.depot and not b.stops()


# ================================================================ Mehrere offene Trades, eigene Aktien eines Menschen
def test_14_etf_neben_swing():
    """Im Swing-Modus liegen noch ETF-Anteile von frueher. Der Stop der Aktie, die danach gekauft wurde, gilt trotzdem"""
    b = Broker()
    b.neu(ETF, 100.0, waehrung="EUR")
    e = bot(b)
    b.depot[ETF] = [5.0, 100.0]
    e.journal.log_entry(ticker=ETF, yf_symbol="SXRV.DE", quantity=5.0, entry_price=100.0, entry_reason="ETF-Ziel 50%: Test", stop_loss=0.0,
                        take_profit=0.0, t212_entry_order_id="1")
    kaufe(e, b, AAA, 1.0, 100.0, 95.0)
    b.titel[AAA]["kurs"] = 94.9
    e._tick(S)
    assert trade(e, AAA) is None and b.menge(AAA) == 0 and b.menge(ETF) == 5.0 and trade(e, ETF), b.depot


def test_15_eigene_aktien_mit_nachkommastellen():
    """Der Bot haelt 1,3 Aktien, der Mensch 3,4 eigene: 4,7 minus 1,3 minus 3,4 ist fuer den Rechner nicht genau 0. Das sind keine unbekannten
    Stuecke, der Bot sperrt nichts"""
    b, e = position(1.3, eigene=3.4, watchlist=[{"yf_symbol": "AAA", "t212_ticker": AAA, "name": "AAA", "market": "US"}])
    assert 4.7 - 1.3 - 3.4 > 0 and b.menge(AAA) == 4.7
    for _ in range(3):
        e._tick(S)
        UHR.vor(minutes=1)
    assert not e.ruhe_grund and not gemeldet("unbekannte"), (e.ruhe_grund, MELDUNGEN)


# ================================================================ Kill-Switch ohne lesbares Journal
def journal_zerstoeren(e) -> None:
    (e.ordner / "journal.db").write_bytes(b"kein Journal mehr " * 500)


def test_16_kill_ohne_journal_weniger_als_eine_aktie():
    """Journal unlesbar, der Bot haelt 0,4 Aktien mit Stop im Markt: Der Kill-Switch verkauft sie, die 2 Aktien des Menschen bleiben"""
    b, e = position(0.4, eigene=2.0)
    journal_zerstoeren(e)
    r = e.kill()
    assert verkauft(b) == [0.4] and b.menge(AAA) == 2.0 and r["closed_positions"] == [AAA], (r, b.depot)


def etf_ohne_journal(im_depot: float, eigene: float = 0.0, gemerkt: float = 5.0):
    """Der ETF-Modus hielt zuletzt `gemerkt` Stueck. Jetzt ist das Journal unlesbar, und auch der Notverkauf des ETF-Modus stuerzt ab."""
    frisch()
    b = Broker()
    b.neu(ETF, 100.0, waehrung="EUR")
    e = bot(b, einstellungen={**S, "strategy_mode": "etf"})
    (e.ordner / "etf_modus.json").write_text(json.dumps({"bestand": {ETF: gemerkt}}), encoding="utf-8")
    if eigene:
        eintragen(e, {ETF: eigene})
    if im_depot:
        b.depot[ETF] = [im_depot, 100.0]

    def abgestuerzt(*a):
        raise RuntimeError("Programmfehler im ETF-Modus")
    e._etf_modus().not_aus = abgestuerzt
    journal_zerstoeren(e)
    return b, e, e.kill()


def test_17_kill_ohne_journal_und_ohne_etf_modus():
    """Journal unlesbar und Notverkauf des ETF-Modus abgestuerzt: Verkauft wird, was sich der Bot gemerkt hat, nie Stuecke des Menschen"""
    for im_depot, eigene, soll in ((5.0, 0.0, 5.0),              # genau der Bestand des Bots
                                   (12.0, 4.0, 5.0),             # dazu 4 eingetragene und 3 unbekannte Stuecke: Die bleiben liegen
                                   (7.0, 4.0, 3.0),              # es ist weniger da als gemerkt: Die 4 des Menschen bleiben
                                   (4.0, 0.0, 4.0)):             # von Hand ist schon eins verkauft: Der Rest geht weg
        b, e, r = etf_ohne_journal(im_depot, eigene)
        assert verkauft(b) == [soll] and b.menge(ETF) == im_depot - soll and ETF in r["closed_positions"], (im_depot, eigene, r, b.gesendet)
    b, e, r = etf_ohne_journal(0.5, gemerkt=0.5)
    assert verkauft(b) == [0.5], "auch weniger als ein ganzes Stueck"
    for im_depot, eigene in ((0.0, 0.0), (4.0, 4.0)):            # nichts mehr da, oder nur noch die Stuecke des Menschen
        b, e, r = etf_ohne_journal(im_depot, eigene)
        assert not b.gesendet and ETF not in r["closed_positions"], (im_depot, r)


# ================================================================ Ging schon ein Verkauf raus?
def test_18_orderliste_klemmt_nach_unklarem_verkauf():
    """Zum Verkauf fehlte die Antwort, er ist aber ausgefuehrt. Danach klemmt die Liste der offenen Orders, die Historie zeigt ihn: Er wird
    gleich gebucht, und es geht kein zweiter raus. Der traefe die 2 Aktien des Menschen"""
    b, e = position(eigene=2.0)
    b.historie_nach_s = 60.0
    b.titel[AAA]["kurs"] = 94.9
    b.stoere("POST", "/market", "antwort_weg")
    e._tick(S)
    assert verkauft(b) == [1.0] and trade(e, AAA) and gemeldet("Verkauf AAA_US_EQ unklar"), MELDUNGEN
    UHR.vor(minutes=1)
    b.stoere("GET", "/equity/orders", 500, mal=99)
    e._tick(S)
    assert verkauft(b) == [1.0] and trade(e, AAA) is None and b.menge(AAA) == 2.0 and geschlossen(e)[0]["exit_price"] == 94.9


def test_19_verkauf_wartet_schon():
    """Der Bot hat vor dem Neustart verkauft, die Order wartet noch (Handel ausgesetzt): Er sendet keinen zweiten, egal in welcher Schreibweise
    die Liste sie zeigt. Der wartende Kauf eines Menschen oder ein Verkauf eines anderen Titels haelt den Stop-Loss nicht auf"""
    for ohne, anders, wartet in (((), {}, True), (("side",), {}, True), ((), {"quantity": 1.0}, True), (("side",), {"quantity": -0.4}, True),
                                 ((), {"side": "BUY", "quantity": 1.0}, False), (("side",), {"quantity": 0.5}, False),
                                 ((), {"ticker": "BBB_US_EQ"}, False)):
        frisch()
        b, e = position()
        order = {"id": 900, "ticker": AAA, "type": "MARKET", "side": "SELL", "status": "NEW", "quantity": -1.0, "createdAt": "2026-03-10T15:01:00Z"}
        b.orders.append({k: v for k, v in {**order, **anders}.items() if k not in ohne})
        b.titel[AAA]["kurs"] = 94.9
        e._tick(S)
        assert (verkauft(b), bool(trade(e, AAA)), gemeldet("Verkauf AAA_US_EQ wartet")) == (([], True, 1) if wartet else ([1.0], False, 0)), (ohne, anders)


def test_20_angenommener_verkauf_verschwindet():
    """Trading 212 nimmt den Verkauf an, fuehrt ihn aber nie aus und zeigt ihn nirgends. Zehn Minuten lang wartet der Bot, dann verkauft er neu"""
    b, e = position()
    echt, verloren = b._neue_order, []

    def neue_order(art, body):
        if art == "MARKET" and not verloren:
            verloren.append(body)
            return httpx.Response(200, json={"id": 900, "status": "NEW", **body})
        return echt(art, body)
    b._neue_order = neue_order
    b.titel[AAA]["kurs"] = 94.9
    for minuten, soll in ((9, [1.0]), (4, [1.0, 1.0])):
        for _ in range(minuten):
            e._tick(S)
            UHR.vor(minutes=1)
        assert verkauft(b) == soll, (minuten, verkauft(b))
    assert not b.depot and trade(e, AAA) is None


def test_21_neustart_neben_eigenen_aktien():
    """Der Bot ist gerade neu gestartet, und weder offene Orders noch Historie sind abrufbar. Haelt ein Mensch denselben Titel, wartet er zehn
    Minuten: Vielleicht hat der Bot kurz vor dem Neustart schon verkauft. Sonst verkauft er sofort, ein Stop-Loss scheitert nicht an einer Abfrage"""
    for eigene in (2.0, 0.0):
        frisch()
        b, e = position(eigene=eigene)
        e = bot(b, ordner=e.ordner)
        b.titel[AAA]["kurs"] = 94.9
        for pfad in ("/equity/orders", "/history/orders"):
            b.stoere("GET", pfad, 500, mal=999)
        e._tick(S)
        assert verkauft(b) == ([] if eigene else [1.0]), (eigene, verkauft(b))
        UHR.vor(minutes=11)
        e._tick(S)
        assert verkauft(b) == [1.0] and b.menge(AAA) == eigene, (eigene, verkauft(b))


def test_22_verkauf_kam_nie_an():
    """Der Verkauf kam nie an, die Antwort fehlte. Der Bot hat nachgesehen und es noch einmal versucht, der Broker lehnte ab. Klemmen danach alle
    Listen, haelt ihn das nicht auf: Er weiss ja schon, dass nichts verkauft ist"""
    b, e = position()
    b.titel[AAA]["kurs"] = 94.9
    for stoerung in ("verschluckt", (400, "market closed")):
        b.stoere("POST", "/market", stoerung)
        e._tick(S)
        UHR.vor(minutes=1)
    assert verkauft(b) == [1.0, 1.0] and b.menge(AAA) == 1.0
    for pfad in ("/equity/orders", "/history/orders"):
        b.stoere("GET", pfad, 500, mal=999)
    e._tick(S)
    assert verkauft(b) == [1.0, 1.0, 1.0] and not b.depot and trade(e, AAA) is None, verkauft(b)


# ================================================================ Kill-Switch, waehrend der Stop im Markt verschwindet
def test_23_kill_waehrend_der_stop_verkauft():
    """Kill-Switch genau in dem Moment, in dem der Stop im Markt verkauft. Die Historie zeigt das erst nach einigen Sekunden: So lange wartet der
    Kill-Switch und verkauft nicht noch einmal, die 2 Aktien des Menschen bleiben"""
    b, e = position(eigene=2.0)
    b.historie_nach_s = 13.0
    b.kurs(AAA, 94.5)
    r = e.kill()
    assert not verkauft(b) and b.menge(AAA) == 2.0 and r == {"closed_positions": [AAA], "errors": []}, (verkauft(b), r)
    assert trade(e, AAA) is None and geschlossen(e)[0]["exit_price"] == 94.5


def test_24_kill_stop_spurlos_weg():
    """Der Stop im Markt ist weg, und die Historie kennt ihn nicht. Hat er schon verkauft? Liegt genau der Bestand des Bots im Depot, verkauft der
    Kill-Switch: Ist er doch schon weg, lehnt der Broker ab. Liegt dort auch etwas von einem Menschen, sendet er nichts und sagt es"""
    for im_depot, eigene, soll in ((1.0, 0.0, [1.0]), (3.0, 2.0, []), (1.5, 0.0, []), (2.0, 2.0, []), (0.6, 0.0, [])):
        frisch()
        b, e = position(eigene=eigene)
        b.stops(AAA)[0]["status"] = "WEG"
        b.depot[AAA][0] = im_depot
        beginn = UHR.jetzt
        r = e.kill()
        assert verkauft(b) == soll and (r["closed_positions"] == [AAA]) == bool(soll), (im_depot, eigene, verkauft(b), r)
        assert any("hat wohl gerade verkauft" in x for x in r["errors"]) != bool(soll) and UHR.jetzt - beginn < 30, (r, UHR.jetzt - beginn)


def test_25_kill_ohne_auskunft():
    """Der Stop im Markt ist weg, und auch die Historie ist nicht abrufbar. Der Notverkauf geht vor: Der Kill-Switch verkauft die Aktie des Bots und
    warnt, dass es eine zu viel sein kann. Liegen nur noch die des Menschen da, sendet er nichts"""
    for im_depot, soll in ((3.0, [1.0]), (2.0, [])):
        frisch()
        b, e = position(eigene=2.0)
        b.stops(AAA)[0]["status"] = "WEG"
        b.depot[AAA][0] = im_depot
        b.stoere("GET", "/history/orders", 500, mal=999)
        r = e.kill()
        assert verkauft(b) == soll and b.menge(AAA) == 2.0 and any("zu viel verkauft" in x for x in r["errors"]) == bool(soll), (im_depot, r)
        assert any("hat wohl gerade verkauft" in x for x in r["errors"]) != bool(soll), (im_depot, r)


def test_26_stop_des_menschen_ueber_dieselbe_menge():
    """Der Mensch hat genau so viele eigene Aktien wie der Bot und einen Stop dafuer. Der Bot laesst ihn in Ruhe und setzt seinen eigenen daneben,
    auch wenn das Depot die Position gerade nicht zeigt"""
    for depot_leer in (False, True):
        frisch()
        b, e = position(eigene=1.0)
        seiner = b.stops(AAA)[0]
        seiner["id"], seiner["stopPrice"], seiner["von"] = 4000, 80.0, "WEB"
        b._zeige = lambda o: {**Broker._zeige(o), "initiatedFrom": o.get("von", "API")}
        e.broker_stops.orders.clear()
        if depot_leer:
            e.client.get_position = lambda ticker: None
        assert e.broker_stops.sync(AAA, 1.0, 95.0, 100.0, mensch=True) == "placed"
        assert len(b.stops(AAA)) == 2 and e.broker_stops.record(AAA)["id"] != "4000", (depot_leer, b.stops(AAA))


def test_27_depot_und_historie_widersprechen_sich():
    """Zum Verkauf fehlte die Antwort, er ist aber ausgefuehrt. Das Depot zeigt die Aktie noch, und die Liste der offenen Orders klemmt. Nur die Historie
    weiss es schon, also gilt sie: Der Trade wird gebucht, und es geht kein zweiter Verkauf raus"""
    b, e = position(eigene=2.0)
    vorher = b._bearbeite("GET", DEPOT, None, {}).json()
    b.historie_nach_s = 60.0
    b.titel[AAA]["kurs"] = 94.9
    b.stoere("POST", "/market", "antwort_weg")
    e._tick(S)
    assert verkauft(b) == [1.0] and trade(e, AAA)
    UHR.vor(minutes=1)
    b.stoere("GET", "/equity/orders", 500, mal=99)
    b.stoere("GET", DEPOT, lambda: httpx.Response(200, json=[{**p, "currentPrice": 94.9} for p in vorher]), mal=99)
    e._tick(S)
    assert verkauft(b) == [1.0] and trade(e, AAA) is None and geschlossen(e)[0]["exit_price"] == 94.9, (verkauft(b), MELDUNGEN)


def test_28_kill_stop_von_hand_storniert():
    """Ein Mensch hat den Stop des Bots in der App storniert. Beim Kill-Switch ist die Historie erst nicht abrufbar, dann zeigt sie das Storno: Verkauft
    ist also noch nichts. Der Kill-Switch verkauft die Aktie des Bots, die 2 des Menschen bleiben"""
    for ausfall in range(1, 9):
        frisch()
        b, e = position(eigene=2.0)
        b.stops(AAA)[0].update(status="CANCELLED", um=UHR.jetzt)
        b.stoere("GET", "/history/orders", 500, mal=ausfall)
        r = e.kill()
        assert verkauft(b) == [1.0] and b.menge(AAA) == 2.0 and r["closed_positions"] == [AAA], (ausfall, verkauft(b), r)


def test_29_kaufauftrag_ueber_einen_betrag():
    """In der App wartet ein Kauf des Menschen ueber 100 Dollar, die Liste nennt dazu keine Stueckzahl. Das ist kein Verkauf: Faellt die Aktie unter den
    Stop, verkauft der Bot sie trotzdem"""
    b, e = position()
    b.orders.append({"id": 900, "ticker": AAA, "type": "MARKET", "side": "BUY", "status": "NEW", "quantity": 1.0, "createdAt": "2026-03-10T15:01:00Z"})
    b._zeige = lambda o: {**Broker._zeige(o), **({"quantity": None, "value": 100.0} if o["id"] == 900 else {})}
    b.titel[AAA]["kurs"] = 94.9
    e._tick(S)
    assert verkauft(b) == [1.0] and trade(e, AAA) is None, (verkauft(b), MELDUNGEN)


def test_30_kill_auch_das_depot_hinkt_nach():
    """Kill-Switch genau in dem Moment, in dem der Stop im Markt verkauft, und auch das Depot zeigt das erst nach acht Sekunden. So lange wartet der
    Kill-Switch. Sonst verkaufte er eine Aktie des Menschen"""
    b, e = position(eigene=2.0)
    ohne_abfragepausen(e)
    beginn, alt = UHR.jetzt, b._bearbeite("GET", DEPOT, None, {}).json()
    b.historie_nach_s = 8.0
    b.kurs(AAA, 94.5)
    b.stoere("GET", DEPOT, lambda: httpx.Response(200, json=alt) if UHR.jetzt - beginn < 8 else b._bearbeite("GET", DEPOT, None, {}), mal=99)
    r = e.kill()
    assert not verkauft(b) and b.menge(AAA) == 2.0 and r == {"closed_positions": [AAA], "errors": []}, (verkauft(b), r)


if __name__ == "__main__":
    alle(globals(), "weitere Ablaeufe im Swing-Teil")
