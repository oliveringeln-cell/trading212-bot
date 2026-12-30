"""Tests: weitere Ablaeufe im Swing-Teil und beim Kill-Switch.

Ein Werkzeug hat absichtlich kleine Fehler in den Bot eingebaut (gemeinsam/wissen/mutationstests.md). Hier stehen die Ablaeufe, in
denen sich solche Fehler zeigen, die vorher kein Test bemerkt hat.
Echte Engine und echter Client vor einem nachgebauten Broker (tests/bot_hilfen.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_luecken.py   (aus dem Projektordner, venv aktiv)"""
import json
import os
import threading

import httpx
from bot_hilfen import (MELDUNGEN, S, UHR, Broker, alle, be, bot, fehler, frisch, gemeldet, geschlossen, kaufe, kaufsignal, ohne_abfragepausen,
                        trade)
import schnelle_datenbank

from app import state_file
from app.trading212_client import Trading212ApiError

schnelle_datenbank.einschalten()
state_file.os.fsync = lambda fd: None                           # nur im Test: nicht nach jeder Datei auf die Festplatte warten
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
    datei = e.ordner / "eigene_bestaende.json"
    datei.write_text(json.dumps(eigene), encoding="utf-8")
    os.utime(datei, (UHR.jetzt, UHR.jetzt))                     # gespeichert "jetzt" nach der simulierten Uhr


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
def test_06_kontonummer_fehlt_nach_neuem_schluessel():
    """Neuer API-Schluessel, und Trading 212 nennt die Kontonummer beim ersten Durchlauf nicht: Es koennte ein anderes Konto sein, also
    kauft der Bot nichts. Eine Minute spaeter kennt er die Nummer und macht ohne Rueckfrage weiter"""
    for antwort in (lambda: httpx.Response(200, json={"currencyCode": "EUR"}), (500, "klemmt")):
        frisch()
        x = kaufsignal()
        x.e._konto_passt()                                      # legt konto.json fuer dieses Konto an
        datei = x.e.ordner / "konto.json"
        datei.write_text(json.dumps({"konto": json.loads(datei.read_text(encoding="utf-8"))["konto"]}), encoding="utf-8")
        x.b.stoere("GET", "/equity/account/info", antwort)
        e = bot(x.b, kurse=x.k, einstellungen=x.st, watchlist=x.wl, ordner=x.e.ordner)
        e._tick(x.st)
        assert not x.b.gesendet, x.b.gesendet
        UHR.vor(minutes=1)
        e._tick(x.st)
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
    """broker_stops.json ging verloren. Im Markt liegen zwei gleich grosse Stops, einer vom Menschen fuer seine Aktien, einer vom Bot, und
    davor steht in der Liste noch einer zu einem anderen Titel: Der Bot findet seinen und setzt keinen zweiten"""
    b, e = position(eigene=2.0)
    seiner = b.stops(AAA)[0]
    b.orders.insert(0, {**seiner, "id": 4000, "stopPrice": 80.0, "von": "WEB"})
    b.orders.insert(0, {**seiner, "id": 4001, "ticker": "BBB_US_EQ", "von": "WEB"})
    b._zeige = lambda o: {**Broker._zeige(o), "initiatedFrom": o.get("von", "API")}
    e.broker_stops.orders.clear()
    e._tick(S)
    assert e.broker_stops.record(AAA)["id"] == str(seiner["id"]) and len(b.stops(AAA)) == 2 and not b.gesendet, (e.broker_stops.orders, b.gesendet)


def test_13_neuer_stop_ohne_antwort():
    """Der alte Stop verschwand spurlos. Zum neuen fehlt die Antwort, und auch die Liste der Orders klemmt gerade. Eine Minute spaeter
    findet der Bot ihn dort. Damit ist die Sache geklaert, der Kill-Switch verkauft ohne Warnung"""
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
    """Der Bot haelt 1,3 Aktien, der Mensch 3,4 eigene: 4,7 minus 1,3 minus 3,4 ist fuer den Rechner nicht genau 0. Das sind keine
    unbekannten Stuecke, der Bot sperrt nichts"""
    b, e = position(1.3, eigene=3.4, watchlist=[{"yf_symbol": "AAA", "t212_ticker": AAA, "name": "AAA", "market": "US"}])
    assert 4.7 - 1.3 - 3.4 > 0 and b.menge(AAA) == 4.7
    for _ in range(3):
        e._tick(S)
        UHR.vor(minutes=1)
    assert not e.ruhe_grund and not gemeldet("unbekannte"), (e.ruhe_grund, MELDUNGEN)


# ================================================================ Kill-Switch ohne lesbares Journal
def journal_zerstoeren(e) -> None:
    schnelle_datenbank.schliessen()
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
    """Der Bot hat vor dem Neustart verkauft, die Order wartet noch (Handel ausgesetzt): Er sendet keinen zweiten, egal in welcher
    Schreibweise die Liste sie zeigt. Der wartende Kauf eines Menschen oder ein Verkauf eines anderen Titels haelt den Stop-Loss nicht
    auf"""
    for ohne, anders, wartet in (((), {}, True), (("side",), {}, True), ((), {"quantity": 1.0}, True), (("side",), {"quantity": -0.4}, True),
                                 ((), {"side": "BUY", "quantity": 1.0}, False), (("side",), {"quantity": 0.5}, False),
                                 ((), {"ticker": "BBB_US_EQ"}, False)):
        frisch()
        b, e = position()
        order = {"id": 900, "ticker": AAA, "type": "MARKET", "side": "SELL", "status": "NEW", "quantity": -1.0, "createdAt": "2026-03-10T15:01:00Z"}
        b.orders.append({k: v for k, v in {**order, **anders}.items() if k not in ohne})
        b.titel[AAA]["kurs"] = 94.9
        e._tick(S)
        ist = verkauft(b), bool(trade(e, AAA)), gemeldet("Verkauf AAA_US_EQ wartet")
        assert ist == (([], True, 1) if wartet else ([1.0], False, 0)), (ohne, anders, ist)


def verschwindet(b) -> None:
    """Die naechste Marktorder nimmt Trading 212 an, fuehrt sie aber nie aus und zeigt sie nirgends."""
    echt, verloren = b._neue_order, []

    def neue_order(art, body):
        if art == "MARKET" and not verloren:
            verloren.append(body)
            return httpx.Response(200, json={"id": 900, "status": "NEW", **body})
        return echt(art, body)
    b._neue_order = neue_order


def test_20_angenommener_verkauf_verschwindet():
    """Trading 212 nimmt den Verkauf an, fuehrt ihn aber nie aus und zeigt ihn nirgends. Der Bot sagt einmal Bescheid und wartet zehn Minuten,
    dann verkauft er neu"""
    b, e = position()
    verschwindet(b)
    b.titel[AAA]["kurs"] = 94.9
    for minuten, soll in ((9, [1.0]), (4, [1.0, 1.0])):
        for _ in range(minuten):
            e._tick(S)
            UHR.vor(minutes=1)
        assert verkauft(b) == soll, (minuten, verkauft(b))
    assert not b.depot and trade(e, AAA) is None and gemeldet("Verkauf AAA_US_EQ wartet") == 1, MELDUNGEN


def test_21_neustart_neben_eigenen_aktien():
    """Der Bot ist gerade neu gestartet, und weder offene Orders noch Historie sind abrufbar. Haelt ein Mensch denselben Titel, wartet er
    zehn Minuten: Vielleicht hat der Bot kurz vor dem Neustart schon verkauft. Sonst verkauft er sofort, ein Stop-Loss scheitert nicht an
    einer Abfrage"""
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
    """Der Verkauf kam nie an, die Antwort fehlte. Der Bot hat nachgesehen und es noch einmal versucht, der Broker lehnte ab. Klemmen danach
    alle Listen, haelt ihn das nicht auf: Er weiss ja schon, dass nichts verkauft ist"""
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
    """Kill-Switch genau in dem Moment, in dem der Stop im Markt verkauft. Die Historie zeigt das erst nach einigen Sekunden: So lange
    wartet der Kill-Switch und verkauft nicht noch einmal, die 2 Aktien des Menschen bleiben"""
    b, e = position(eigene=2.0)
    b.historie_nach_s = 13.0
    b.kurs(AAA, 94.5)
    r = e.kill()
    assert not verkauft(b) and b.menge(AAA) == 2.0 and r == {"closed_positions": [AAA], "errors": []}, (verkauft(b), r)
    assert trade(e, AAA) is None and geschlossen(e)[0]["exit_price"] == 94.5


def test_24_kill_stop_spurlos_weg():
    """Der Stop im Markt ist weg, und die Historie kennt ihn nicht. Hat er schon verkauft? Liegt genau der Bestand des Bots im Depot,
    verkauft der Kill-Switch: Ist er doch schon weg, lehnt der Broker ab. Genauso, wenn das Depot nicht abrufbar ist und kein Mensch
    welche haelt. Liegt dort auch etwas von einem Menschen, sendet er nichts und sagt es"""
    for menge, im_depot, eigene, soll in ((1.0, 1.0, 0.0, [1.0]), (0.4, None, 0.0, [0.4]), (1.0, 3.0, 2.0, []), (1.0, 1.5, 0.0, []),
                                          (1.0, 2.0, 2.0, []), (1.0, 0.6, 0.0, [])):
        frisch()
        b, e = position(menge, eigene)
        b.stops(AAA)[0]["status"] = "WEG"
        if im_depot is None:
            b.stoere("GET", DEPOT, (500, "Depot klemmt"), mal=99)
        else:
            b.depot[AAA][0] = im_depot
        beginn = UHR.jetzt
        r = e.kill()
        assert verkauft(b) == soll and (r["closed_positions"] == [AAA]) == bool(soll), (im_depot, eigene, verkauft(b), r)
        assert any("hat wohl gerade verkauft" in x for x in r["errors"]) != bool(soll) and UHR.jetzt - beginn < 30, (r, UHR.jetzt - beginn)


def test_25_kill_ohne_auskunft():
    """Der Stop im Markt ist weg, und auch die Historie ist nicht abrufbar. Der Notverkauf geht vor: Der Kill-Switch verkauft die Aktie des
    Bots und warnt, dass es eine zu viel sein kann. Liegen nur noch die des Menschen da, sendet er nichts"""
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
    """Der Mensch hat genau so viele eigene Aktien wie der Bot und einen Stop dafuer. Der Bot laesst ihn in Ruhe und setzt seinen eigenen
    daneben, auch wenn das Depot die Position gerade nicht zeigt. Hat der Mensch keine eigenen, gilt sein Stop der Aktie des Bots: Den
    uebernimmt der Bot, ein zweiter haette nichts zu verkaufen"""
    for eigene, depot_leer in ((1.0, False), (1.0, True), (0.0, False), (0.0, True)):
        frisch()
        b, e = position(eigene=eigene)
        seiner = b.stops(AAA)[0]
        seiner["id"], seiner["stopPrice"], seiner["von"] = 4000, 80.0, "WEB"
        b._zeige = lambda o: {**Broker._zeige(o), "initiatedFrom": o.get("von", "API")}
        e.broker_stops.orders.clear()
        if depot_leer:
            e.client.get_position = lambda ticker: None
        assert e.broker_stops.sync(AAA, 1.0, 95.0, 100.0, mensch=eigene > 0) == "placed"
        assert len(b.stops(AAA)) == 1 + eigene and (e.broker_stops.record(AAA)["id"] == "4000") == (not eigene), (eigene, depot_leer, b.stops(AAA))


def test_27_depot_und_historie_widersprechen_sich():
    """Zum Verkauf fehlte die Antwort, er ist aber ausgefuehrt. Das Depot zeigt die Aktie noch, und die Liste der offenen Orders klemmt. Nur
    die Historie weiss es schon, also gilt sie: Der Trade wird gebucht, und es geht kein zweiter Verkauf raus"""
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
    """Ein Mensch hat den Stop des Bots in der App storniert. Beim Kill-Switch ist die Historie erst nicht abrufbar, dann zeigt sie das
    Storno: Verkauft ist also noch nichts. Der Kill-Switch verkauft die Aktie des Bots, die 2 des Menschen bleiben"""
    for ausfall in range(1, 9):
        frisch()
        b, e = position(eigene=2.0)
        b.stops(AAA)[0].update(status="CANCELLED", um=UHR.jetzt)
        b.stoere("GET", "/history/orders", 500, mal=ausfall)
        r = e.kill()
        assert verkauft(b) == [1.0] and b.menge(AAA) == 2.0 and r["closed_positions"] == [AAA], (ausfall, verkauft(b), r)


def test_29_kaufauftrag_ueber_einen_betrag():
    """In der App wartet ein Kauf des Menschen ueber 100 Dollar, die Liste nennt dazu keine Stueckzahl. Das ist kein Verkauf: Faellt die
    Aktie unter den Stop, verkauft der Bot sie trotzdem"""
    b, e = position()
    b.orders.append({"id": 900, "ticker": AAA, "type": "MARKET", "side": "BUY", "status": "NEW", "quantity": 1.0,
                     "createdAt": "2026-03-10T15:01:00Z"})
    b._zeige = lambda o: {**Broker._zeige(o), **({"quantity": None, "value": 100.0} if o["id"] == 900 else {})}
    b.titel[AAA]["kurs"] = 94.9
    e._tick(S)
    assert verkauft(b) == [1.0] and trade(e, AAA) is None, (verkauft(b), MELDUNGEN)


def test_30_kill_auch_das_depot_hinkt_nach():
    """Kill-Switch genau in dem Moment, in dem der Stop im Markt verkauft, und auch das Depot zeigt das erst nach acht Sekunden. So lange
    wartet der Kill-Switch. Sonst verkaufte er eine Aktie des Menschen"""
    b, e = position(eigene=2.0)
    ohne_abfragepausen(e)
    beginn, alt = UHR.jetzt, b._bearbeite("GET", DEPOT, None, {}).json()
    b.historie_nach_s = 8.0
    b.kurs(AAA, 94.5)
    b.stoere("GET", DEPOT, lambda: httpx.Response(200, json=alt) if UHR.jetzt - beginn < 8 else b._bearbeite("GET", DEPOT, None, {}), mal=99)
    r = e.kill()
    assert not verkauft(b) and b.menge(AAA) == 2.0 and r == {"closed_positions": [AAA], "errors": []}, (verkauft(b), r)


# ================================================================ Ein Mensch handelt denselben Titel in der App
def mensch(b, menge: float, von: str = "IOS", ohne_stop: bool = False) -> dict:
    """Ein Mensch kauft (+) oder verkauft (-) in der App. Sind dafuer nicht genug Aktien frei (oder mit ohne_stop), storniert er vorher den
    Stop des Bots. Jede seiner Orders geht einen Dollar teurer durch als die davor, daran sind sie im Journal zu erkennen."""
    if ohne_stop or -menge > b.frei(AAA):
        for o in b.stops(AAA):
            o.update(status="CANCELLED", um=UHR.jetzt)
    assert b._neue_order("MARKET", {"ticker": AAA, "quantity": menge}).status_code == 200
    b.orders[-1]["von"] = von
    b.titel[AAA]["kurs"] += 1.0
    return b.orders[-1]


def beide(waehrend: list, danach: list, haelt: float = 2.0, alte: float = 0.0, st: dict = S):
    """Der Bot kauft `haelt` Aktien. waehrend = was ein Mensch im selben Titel tut, solange dieser Kauf noch laeuft, danach = was er spaeter
    tut: Eine Zahl ist eine Order in der App, ein dict speichert eigene_bestaende.json, bei ... vergehen fuenf Minuten. alte = so viele
    Aktien hatte er schon vorher. st = die Einstellungen. Rueckgabe: Broker, Bot, die Orders des Menschen."""
    frisch()
    b = Broker(geld=5000.0)
    b._zeige = lambda o: {**Broker._zeige(o), "initiatedFrom": o.get("von", "API")}
    b.neu(AAA, 100.0, schritt=0.0001)
    e, seine = bot(b), []
    if alte:
        b.depot[AAA] = [alte, 100.0]

    def tut(schritte):
        for was in schritte:
            if was is ...:
                minuten(e, 5, st)
            elif isinstance(was, dict):
                eintragen(e, was)
            else:
                seine.append(mensch(b, was))
            UHR.vor(seconds=10)
    tut(waehrend)
    eigene, kurs = b.menge(AAA), b.titel[AAA]["kurs"]
    kaufe(e, b, AAA, haelt, 100.0, 95.0, vor_tagen=0)
    b.titel[AAA]["kurs"] = kurs
    b.depot[AAA][0] += eigene
    UHR.vor(minutes=1)
    minuten(e, 1, st)
    tut(danach)
    return b, e, seine


def minuten(e, anzahl: int, st: dict = S) -> None:
    for _ in range(anzahl):
        e._tick(st)
        UHR.vor(minutes=1)


def test_31_mensch_handelt_denselben_titel():
    """Ein Mensch kauft und verkauft in der App denselben Titel, waehrend der Bot kauft und danach: Ausgetragen wird genau, was er von den
    Aktien des Bots verkauft hat, mit Kurs und Nummer dieser Order. Der Stop gilt fuer den Rest, und der Bot selbst verkauft nichts"""
    for waehrend, danach, vom_bot, k in (             # vom_bot: {die wievielte Order des Menschen: so viele Aktien des Bots waren dabei}
            ([3.0], [-1.0], {}, {}),                                          # eigene gekauft, eine davon wieder verkauft
            ([3.0, {AAA: 3.0}], [-4.0], {1: 1.0}, {}),                        # gekauft und eingetragen, dann alle verkauft und eine vom Bot
            ([-5.0], [-1.0], {1: 1.0}, {"alte": 5.0}),                        # erst seine alten verkauft, spaeter eine vom Bot
            ([3.0], [-1.0, {AAA: 2.0}, 1.0], {}, {}),                         # eine eigene verkauft, eingetragen, noch eine gekauft
            ([3.0, {AAA: 3.0}], [-2.0, -3.0], {1: 2.0}, {}),                  # genau die des Bots verkauft, dann alle eigenen
            ([], [3.0, {AAA: 3.0}, -4.0], {1: 1.0}, {}),
            ([], [2.0], {}, {}),                                              # so viele gekauft, wie der Bot haelt
            ([], [3.0, -1.0, {AAA: 2.0}, -3.0], {2: 1.0}, {}),
            ([], [1.2, 2.4, -1.0, {AAA: 2.6}, -3.6], {3: 1.0}, {}),           # krumme Mengen: Rechenreste sind kein Verkauf
            ([], [2.3, {AAA: 2.3}, -1.1, -1.2, -1.0], {3: 1.0}, {}),
            ([], [5.0, -1.0, -0.5, {AAA: 5.0}], {1: 1.0, 2: 0.5}, {"haelt": 4.0}),      # laut Datei hat er noch alle fuenf
            ([], [-0.5, ..., -0.5], {0: 0.5, 1: 0.5}, {}),                    # zweimal eine halbe vom Bot, zu zwei Kursen
            ([], [5.0, {AAA: 5.0}, -0.1, {AAA: 5.0}, ..., -0.2], {1: 0.1, 2: 0.2}, {"haelt": 0.3}),      # zuletzt genau den Rest des Bots
            ([], [3.0, -4.0, {}], {1: 1.0}, {}),                              # erst nach dem Verkauf eingetragen: eine vom Bot war dabei
            ([], [3.0, -4.0, 2.0, {AAA: 2.0}], {1: 1.0}, {}),                 # ... und danach wieder zwei fuer sich gekauft
            ([], [3.0, -2.0, -2.0, {}], {2: 1.0}, {}),
            ([], [3.0, -2.5, -1.0, {}], {2: 0.5}, {}),                        # im letzten Verkauf steckt eine halbe vom Bot
            ([], [5.0, -2.0, -3.0, {}, ..., -1.0], {3: 1.0}, {"haelt": 4.0})):      # eigene gekauft und verkauft, spaeter eine vom Bot
        b, e, seine = beide(waehrend, danach, **k)
        minuten(e, 7)
        zu, rest = geschlossen(e), round(k.get("haelt", 2.0) - sum(vom_bot.values()), 6)
        ist = (round(sum(t["quantity"] for t in zu), 6), round(sum(t["quantity"] * t["exit_price"] for t in zu), 6),
               {nr for t in zu for nr in t["t212_exit_order_id"].split(",")})
        soll = (round(sum(vom_bot.values()), 6), round(sum(stueck * seine[i]["fillPrice"] for i, stueck in vom_bot.items()), 6),
                {str(seine[i]["id"]) for i in vom_bot})
        assert ist == soll, (waehrend, danach, ist, soll)
        assert [-o["quantity"] for o in b.stops(AAA)] == ([rest] if rest else []) and not b.verkaeufe(), (waehrend, danach, b.stops(AAA), b.gesendet)
        assert round((trade(e, AAA) or {"quantity": 0.0})["quantity"], 6) == rest, (waehrend, danach, trade(e, AAA))


def test_32_alle_des_bots_verkauft_und_eine_eigene():
    """Der Mensch verkauft genau die 2 Aktien des Bots und gleich danach eine eigene, die in der Historie noch fehlt. Dass die des Bots weg
    sind, steht trotzdem fest: Der naechste Durchlauf traegt sie aus und nimmt den Stop weg, sonst laege er auf den Aktien des Menschen"""
    b, e, seine = beide([], [3.0, {AAA: 3.0}, -2.0, -1.0])
    seine[-1]["um"] += 600
    UHR.vor(minutes=1)
    minuten(e, 1)
    assert trade(e, AAA) is None and not b.stops(AAA) and b.menge(AAA) == 2.0, (trade(e, AAA), b.stops(AAA))
    assert [(t["quantity"], t["exit_price"]) for t in geschlossen(e)] == [(2.0, 101.0)]


def test_33_verkauf_fuer_einen_betrag():
    """Der Mensch verkauft in der App fuer einen festen Betrag. Die Historie nennt 0,934579 Stueck, das Depot rundet auf vier Stellen: Im
    Journal steht danach, was im Depot liegt"""
    b, e, seine = beide([], [-0.9346])
    seine[0]["quantity"] = seine[0]["filledQuantity"] = -0.934579
    minuten(e, 2)
    assert abs(trade(e, AAA)["quantity"] - 1.0654) < 1e-6 and b.menge(AAA) == 1.0654, (trade(e, AAA), b.menge(AAA))
    assert abs(geschlossen(e)[0]["exit_price"] - seine[0]["fillPrice"]) < 1e-6, geschlossen(e)
    assert [o["quantity"] for o in b.stops(AAA)] == [-1.0654], b.stops(AAA)


def test_34_anderes_programm_verkauft():
    """Nicht die App, sondern ein anderes Programm mit demselben API-Schluessel verkauft eine Aktie des Bots: Auch die traegt er aus"""
    b, e, _ = beide([], [])
    order = mensch(b, -1.0, von="API")
    minuten(e, 3)
    assert trade(e, AAA)["quantity"] == 1.0 and geschlossen(e)[0]["t212_exit_order_id"] == str(order["id"]), (trade(e, AAA), geschlossen(e))


def handelt_viel_anderes(b) -> None:
    """Der Mensch handelt in fuenf Minuten 60 andere Titel. Die Historie nennt nur die letzten 50 Orders, was davor war, fehlt danach."""
    for i in range(60):
        b._neue_order("MARKET", {"ticker": f"FUELL{i}_US_EQ", "quantity": 1.0})
        UHR.vor(seconds=5)


def test_35_historie_reicht_nicht_bis_zum_kauf():
    """Der Mensch traegt 3 eigene ein, kauft noch 10 und handelt dann so viel anderes, dass die Historie diesen Kauf nicht mehr zeigt.
    Danach verkauft er 4 eigene. Das beweist nichts ueber die Aktien des Bots: Beim Stop-Loss verkauft er alle seine 2"""
    b, e, _ = beide([], [3.0, {AAA: 3.0}, ..., ..., 10.0, ...])
    handelt_viel_anderes(b)
    mensch(b, -4.0)
    minuten(e, 5)
    assert trade(e, AAA)["quantity"] == 2.0 and b.menge(AAA) == 11.0, (trade(e, AAA), b.menge(AAA))
    b.titel[AAA]["kurs"] = 94.9
    minuten(e, 15)
    assert verkauft(b) == [2.0] and trade(e, AAA) is None and b.menge(AAA) == 9.0, (verkauft(b), b.menge(AAA))


# ================================================================ Was der Mensch zu sehen bekommt, Order ohne Antwort
def test_36_anzeige_waehrend_des_kill_switch():
    """Ein Durchlauf haengt, da drueckt jemand den Kill-Switch. Wird der Durchlauf mitten im Notverkauf fertig, steht im Dashboard weiter,
    dass der Kill-Switch laeuft. Sonst beendet jemand das Programm zu frueh"""
    b, e = position()
    haengt, weiter, gezeigt = threading.Event(), threading.Event(), []
    depot, neue_order = e.client.get_portfolio, b._neue_order

    def depot_haengt():
        haengt.set()
        weiter.wait(20)
        raise Trading212ApiError("keine Antwort", 500)

    def notverkauf(art, body):
        weiter.set()
        durchlauf.join(20)
        gezeigt.append((durchlauf.is_alive(), e.state.last_error))
        return neue_order(art, body)
    e.client.get_portfolio = depot_haengt
    durchlauf = threading.Thread(target=e._run_loop, daemon=True)
    durchlauf.start()
    assert haengt.wait(20)
    e.client.get_portfolio, b._neue_order = depot, notverkauf
    r = e.kill()
    assert gezeigt == [(False, be.KILL_LAEUFT)] and r == {"closed_positions": [AAA], "errors": []} and e.state.last_error is None, (gezeigt, r)


def test_37_programm_endet_im_kill_switch():
    """Das Programm endet im Kauf, nachdem jemand den Kill-Switch gedrueckt hat. Nach dem Neustart bleibt der Bot aus, und die Meldung nennt
    den offenen Kauf, auch wenn der ETF-Modus dazu gerade nichts sagen kann"""
    class Ende(BaseException):
        """Das Programm ist weg, an jedem `except Exception` vorbei"""

    def ende():
        raise Ende
    x = kaufsignal()
    x.b.stoere("POST", "/limit", ende)
    fehler(Ende, x.e._tick, x.st)
    x.e._schalter_merken("kill")
    e = bot(x.b, ordner=x.e.ordner)
    e._etf_modus().offene_order_text = ende_mit_fehler
    MELDUNGEN.clear()
    e.start(auto=True)
    assert not e.is_running() and gemeldet("bleibt nach dem Neustart aus") and gemeldet("AAA_US_EQ: Kauf noch ungeklärt"), MELDUNGEN


def ende_mit_fehler():
    raise RuntimeError("Programmfehler im ETF-Modus")


def test_38_stop_ohne_antwort_hinter_einem_bekannten():
    """Zwei Positionen brauchen einen Stop. Zum zweiten fehlt die Antwort: In der Liste der Orders steht er hinter dem ersten und hinter
    einem leeren Eintrag. Der Bot findet ihn dort sofort und setzt keinen dritten"""
    b = Broker()
    e = bot(b)
    kaufe(e, b, AAA, 1.0, 100.0, 95.0)
    kaufe(e, b, "BBB_US_EQ", 1.0, 100.0, 95.0)
    b.stoere("POST", "/stop", "antwort_weg", erst_nach=1)
    echt = e.client.get_open_orders
    e.client.get_open_orders = lambda: [None, *echt()]
    e._tick({**S, "swing_max_open_positions": 2})
    assert len(b.stops()) == 2 and {o["ticker"]: str(o["id"]) for o in b.stops()} == {tk: r["id"] for tk, r in e.broker_stops.orders.items()}, (
        b.stops(), e.broker_stops.orders)


def test_39_die_des_bots_verkauft_und_eigene_gekauft():
    """Der Mensch hat 3 eigene eingetragen und viel anderes gehandelt, die Historie reicht nicht mehr bis zum Kauf des Bots. Jetzt verkauft er
    genau dessen 2 Aktien und kauft gleich danach 5 fuer sich. Die 2 traegt der Bot aus. Sonst verkaufte er beim Stop-Loss 2 von seinen"""
    b, e, _ = beide([], [3.0, {AAA: 3.0}, ...])
    handelt_viel_anderes(b)
    verkauf = mensch(b, -2.0)
    UHR.vor(seconds=10)
    mensch(b, 5.0)
    minuten(e, 5)
    assert trade(e, AAA) is None and not b.stops(AAA) and b.menge(AAA) == 8.0, (trade(e, AAA), b.stops(AAA), b.menge(AAA))
    assert [(t["quantity"], t["exit_price"]) for t in geschlossen(e)] == [(2.0, verkauf["fillPrice"])], geschlossen(e)


def test_40_kill_nach_verschwundenem_verkauf():
    """Trading 212 hat den Verkauf angenommen, zeigt ihn aber nirgends. Da drueckt jemand den Kill-Switch: Er sendet keinen zweiten und sagt,
    dass schon einer unterwegs ist. Sonst verkauft der Mensch in der App womoeglich doppelt"""
    b, e = position()
    verschwindet(b)
    b.titel[AAA]["kurs"] = 94.9
    e._tick(S)
    UHR.vor(minutes=1)
    r = e.kill()
    assert verkauft(b) == [1.0] and trade(e, AAA) and r["closed_positions"] == [], (verkauft(b), r)
    assert len(r["errors"]) == 1 and "Ein Verkauf ist schon unterwegs, es wurde kein zweiter gesendet" in r["errors"][0], r


# ================================================================ Ein Mensch hat gerade eben gehandelt
def depot_hinkt(b, e, sekunden: float) -> None:
    """So viele Sekunden lang zeigt das Depot noch den Stand von jetzt."""
    echt, alt, bis = e.client.get_portfolio, e.client.get_portfolio(), UHR.jetzt + sekunden
    e.client.get_portfolio = lambda: alt if UHR.jetzt < bis else echt()


def test_41_datei_gerade_erst_gespeichert():
    """Der Mensch verkauft seine 3 eigenen und eine der 2 Aktien des Bots, gleich danach noch eine halbe, und leert dann seine Datei. Die
    letzte Order zeigt Trading 212 erst nach 50 Sekunden. Wer gerade die Datei gespeichert hat, hat gerade gehandelt: Der Bot wartet eine
    Minute, bevor er etwas austraegt. Bis dahin bleibt sein Stop, danach gilt der neue genau fuer den Rest"""
    b, e, _ = beide([], [3.0, {AAA: 3.0}, ...])
    stop = b.stops(AAA)[0]["id"]
    mensch(b, -4.0)
    UHR.vor(seconds=5)
    depot_hinkt(b, e, 50)
    mensch(b, -0.5)["um"] += 50
    eintragen(e, {})
    UHR.vor(seconds=20)
    e._tick(S)
    assert trade(e, AAA)["quantity"] == 2.0 and not geschlossen(e), (stop, geschlossen(e))
    UHR.vor(seconds=45)
    e._tick(S)
    assert [t["quantity"] for t in geschlossen(e)] == [1.5] and trade(e, AAA)["quantity"] == 0.5, geschlossen(e)
    assert [-o["quantity"] for o in b.stops(AAA)] == [0.5], b.stops(AAA)


def test_42_kill_gleich_nach_dem_verkauf_von_hand():
    """Der Mensch haelt 3 eigene, der Bot 2. Er verkauft in der App genau die 2 des Bots und drueckt gleich danach den Kill-Switch. Das Depot
    zeigt den Verkauf noch nicht, die Order-Historie schon: Es geht nichts mehr raus, seine 3 bleiben"""
    b, e, _ = beide([], [3.0, {AAA: 3.0}, ...])
    depot_hinkt(b, e, 30)
    mensch(b, -2.0)
    UHR.vor(seconds=2)
    b.gesendet.clear()
    r = e.kill()
    assert not b.verkaeufe() and b.menge(AAA) == 3.0 and trade(e, AAA) is None, (b.gesendet, b.menge(AAA), r)


def test_43_ein_verkauf_steht_noch_nicht_in_der_historie():
    """Der Mensch verkauft zweimal eine halbe der 2 Aktien des Bots. Im Depot fehlen beide, die Historie zeigt zehn Minuten lang nur die
    zweite. Der Bot wartet ein paar Minuten auf die andere, dann traegt er die eine aus. Taucht die andere auf, traegt er auch sie aus. Jede
    steht mit ihrem eigenen Kurs und ihrer Nummer im Journal"""
    b, e, _ = beide([], [])
    spaet = mensch(b, -0.5)
    spaet["um"] += 600
    UHR.vor(seconds=10)
    sofort = mensch(b, -0.5)
    minuten(e, 3)
    assert not geschlossen(e), geschlossen(e)
    minuten(e, 4)
    soll = [(0.5, o["fillPrice"], str(o["id"])) for o in (spaet, sofort)]
    ist = lambda: sorted((t["quantity"], t["exit_price"], t["t212_exit_order_id"]) for t in geschlossen(e))
    assert ist() == soll[1:], ist()
    minuten(e, 8)
    assert ist() == soll and trade(e, AAA)["quantity"] == 1.0, ist()


def test_44_mehr_verkauft_als_im_depot_fehlt():
    """Der Mensch hat 3 eigene eingetragen und noch 1,5 dazugekauft. Diesen Kauf zeigt die Historie nicht mehr, so viel anderes hat er seitdem
    gehandelt. Jetzt verkauft er 4 und gleich danach noch eine. Im Depot fehlt eine halbe Aktie des Bots: Die gehoert zum letzten
    Verkauf, mit dessen Kurs und Nummer steht sie im Journal"""
    b, e, _ = beide([], [3.0, {AAA: 3.0}, ..., 1.5, ...])
    handelt_viel_anderes(b)
    mensch(b, -4.0)
    UHR.vor(seconds=10)
    letzter = mensch(b, -1.0)
    minuten(e, 6)
    ist = [(t["quantity"], t["exit_price"], t["t212_exit_order_id"]) for t in geschlossen(e)]
    assert ist == [(0.5, letzter["fillPrice"], str(letzter["id"]))] and trade(e, AAA)["quantity"] == b.menge(AAA) == 1.5, (ist, b.menge(AAA))


def test_45_verkauf_von_hand_und_gleich_danach_faellt_der_kurs():
    """Der Mensch haelt 3 eigene, der Bot 0,8. In der App storniert er den Stop des Bots und verkauft dessen 0,8. In der Historie steht das erst
    drei Minuten spaeter, und schon vorher faellt der Kurs unter den Stop. Der Bot weiss noch nicht, wessen Aktien fehlen, und verkauft nichts:
    Es waeren die des Menschen. Dann traegt er dessen Verkauf ein"""
    b, e, _ = beide([], [3.0, {AAA: 3.0}, ..., ..., ...], haelt=0.8)
    order = mensch(b, -0.8, ohne_stop=True)
    order["um"] += 180
    UHR.vor(seconds=5)
    minuten(e, 1)
    b.titel[AAA]["kurs"] = 94.9
    minuten(e, 8)
    assert not b.verkaeufe() and b.menge(AAA) == 3.0 and trade(e, AAA) is None, (verkauft(b), b.menge(AAA), trade(e, AAA))
    assert [(t["quantity"], round(t["exit_price"], 6)) for t in geschlossen(e)] == [(0.8, order["fillPrice"])], geschlossen(e)


def test_46_kill_ohne_depot_nach_dem_verkauf_von_hand():
    """Der Mensch haelt 3 eigene, der Bot 2. In der App storniert er den Stop des Bots, verkauft dessen 2 und drueckt den Kill-Switch. Das Depot ist
    gerade nicht abrufbar, in der Historie steht sein Verkauf aber schon: Es geht nichts mehr raus, seine 3 bleiben"""
    b, e, _ = beide([], [3.0, {AAA: 3.0}, ..., ..., ...])
    mensch(b, -2.0, ohne_stop=True)
    UHR.vor(seconds=5)
    b.stoere("GET", DEPOT, 500, mal=99)
    r = e.kill()
    assert not b.verkaeufe() and b.menge(AAA) == 3.0 and trade(e, AAA) is None, (verkauft(b), b.menge(AAA), r)


def test_47_verkauf_von_hand_ist_lange_her():
    """Der Mensch hat eine halbe Aktie des Bots verkauft, danach 3 fuer sich gekauft und dann so viel anderes gehandelt, dass die Historie nichts
    davon mehr zeigt. Stops im Markt sind abgeschaltet. Jetzt verkauft er 2 von seinen, und der Kurs faellt unter den Stop des Bots: Der
    verkauft seine 1,5 und keine mehr"""
    nur_software_stop = {**S, "swing_broker_stop_enabled": False}
    b, e, _ = beide([], [-0.5, ..., 3.0, {AAA: 3.0}, ...], st=nur_software_stop)
    handelt_viel_anderes(b)
    b.gesendet.clear()
    mensch(b, -2.0)
    b.titel[AAA]["kurs"] = 94.9
    minuten(e, 3, nur_software_stop)
    assert verkauft(b) == [1.5] and b.menge(AAA) == 1.0 and trade(e, AAA) is None, (b.gesendet, b.menge(AAA), trade(e, AAA))


# ================================================================ data/konto.json ist weg oder unlesbar
def fremdes_konto(e):
    """In der .env stehen jetzt die Schluessel eines anderen, leeren Kontos, und data/konto.json ist samt Kopie unlesbar."""
    for name in ("konto.json", "konto.json.bak"):
        (e.ordner / name).write_text("kaputt", encoding="utf-8")
    fremd = Broker()
    return fremd, bot(fremd, ordner=e.ordner)


def test_48_leeres_fremdes_konto():
    """Der Ordner data/ gehoert zu einem anderen Konto, in diesem liegt nichts. Der Bot ruht und traegt die Position im Journal nicht als
    verkauft aus. Das gilt auch, wenn vorher jemand den Kill-Switch gedrueckt hat: Der verkauft hier nichts und erklaert das Konto nicht
    fuer das richtige"""
    for kill in (False, True):
        frisch()
        fremd, e = fremdes_konto(position()[1])
        if kill:
            e.kill()
            e = bot(fremd, ordner=e.ordner)
        for _ in range(15):
            e._tick(S)
            UHR.vor(minutes=1)
        assert trade(e, AAA) and not fremd.stops() and gemeldet("anderes Konto"), (kill, geschlossen(e), MELDUNGEN)


def test_49_konto_datei_geloescht_und_der_stop_verkauft():
    """Ein Mensch hat data/konto.json geloescht, und beim ersten Durchlauf danach nennt Trading 212 die Kontonummer nicht. Eine Minute spaeter
    verkauft der Stop im Markt die einzige Position. Das leere Depot heisst nicht "anderes Konto": Der Bot traegt den Verkauf ein"""
    b, e = position()
    for name in ("konto.json", "konto.json.bak"):
        (e.ordner / name).unlink(missing_ok=True)
    e = bot(b, ordner=e.ordner)
    b.stoere("GET", "/equity/account/info", (500, "klemmt"))
    e._tick(S)
    UHR.vor(minutes=1)
    b.kurs(AAA, 94.5)
    e._tick(S)
    assert trade(e, AAA) is None and geschlossen(e)[0]["exit_price"] == 94.5 and not gemeldet("anderes Konto"), (geschlossen(e), MELDUNGEN)


def test_50_fremdes_konto_und_das_depot_klemmt():
    """Ob der Ordner data/ zu diesem Konto gehoert, zeigt nur noch das Depot, und genau diese Abfrage scheitert jedes Mal. Der Bot macht in dem
    Durchlauf nichts weiter: Er bucht nichts aus und sendet nichts"""
    fremd, e = fremdes_konto(position()[1])
    echt, dran = e.client.get_portfolio, [0]

    def jedes_zweite_mal_nicht():
        dran[0] += 1
        if dran[0] % 2 == 0:
            raise Trading212ApiError("503 gerade nicht erreichbar", 503)
        return echt()
    e.client.get_portfolio = jedes_zweite_mal_nicht
    for _ in range(15):
        assert "gerade nicht erreichbar" in str(fehler(Trading212ApiError, e._tick, S))
        UHR.vor(minutes=1)
    assert trade(e, AAA) and not fremd.gesendet, (geschlossen(e), fremd.gesendet)


def test_51_alter_eintrag_verhindert_den_kauf():
    """Der Mensch hat seine Aktien laengst verkauft, aber der Titel steht noch in eigene_bestaende.json. Der Bot kauft ihn nicht und sagt einmal,
    woran es liegt. Ist der Eintrag weg, kauft er im naechsten Durchlauf"""
    x = kaufsignal()
    eintragen(x.e, {AAA: 3.0})
    for _ in range(5):
        x.e._tick(x.st)
        UHR.vor(minutes=1)
    assert not x.b.gesendet and trade(x.e, AAA) is None, x.b.gesendet
    assert gemeldet(f"kein Kauf von {AAA}") == 1 and gemeldet("bitte den Eintrag löschen") == 1, MELDUNGEN
    eintragen(x.e, {})
    x.e._tick(x.st)
    assert len(x.b.kaeufe()) == 1 and trade(x.e, AAA), x.b.gesendet


def test_52_stop_nachziehen_nach_dem_eintragen():
    """Der Kurs steigt, der Bot will seinen Stop im Markt hoeher setzen. Hat ein Mensch gerade eine eigene Aktie im selben Titel eingetragen,
    wartet er damit zehn Minuten, denn dann hat der Mensch dort eben gehandelt. Betrifft der Eintrag einen anderen Titel, wartet er nicht"""
    for eigene, wartet in (({AAA: 1.0}, True), ({"BBB_US_EQ": 1.0}, False)):
        frisch()
        b, e = position()
        eintragen(e, eigene)
        b.depot[AAA][0] += eigene.get(AAA, 0.0)
        b.titel[AAA]["kurs"] = 106.0
        minuten(e, 8)
        assert (b.stops(AAA)[0]["stopPrice"] == 94.72) == wartet, (eigene, b.stops(AAA))
        minuten(e, 4)
        stop, = b.stops(AAA)
        assert stop["stopPrice"] > 99 and stop["quantity"] == -1.0 and not verkauft(b), (eigene, stop)


def test_53_eben_dazugekauft_und_noch_nicht_eingetragen():
    """Der Bot haelt 2 Aktien, der Stop im Markt ist ausgeschaltet. Ein Mensch kauft 3 im selben Titel, und weder die Historie noch
    eigene_bestaende.json zeigen das schon. Faellt gleich danach der Kurs, wartet der Bot mit dem Verkauf, bis der Kauf drei Minuten her ist.
    Ist er schon laenger her, hatte der Mensch vorher eine eigene eingetragen, oder ist es der Kill-Switch, wartet er nicht. Verkauft werden
    genau die 2 des Bots"""
    ohne = {**S, "swing_broker_stop_enabled": False}
    for her, eigene, kill, wartet in ((1, 0.0, False, True), (5, 0.0, False, False), (1, 1.0, False, False), (1, 0.0, True, False)):
        b, e, _ = beide([], [1.0, {AAA: 1.0}, ...] if eigene else [], st=ohne)
        mensch(b, 3.0)["um"] += 1800
        minuten(e, her, ohne)
        b.titel[AAA]["kurs"] = 90.0
        if kill:
            e.kill()
        else:
            e._tick(ohne)
        assert verkauft(b) == ([] if wartet else [2.0]), (her, eigene, kill, verkauft(b))
        if not kill:
            UHR.vor(minutes=1)
            minuten(e, 3, ohne)
        assert verkauft(b) == [2.0] and b.menge(AAA) == 3.0 + eigene and trade(e, AAA) is None, (her, eigene, kill, verkauft(b))


def test_54_alles_verkaufen_und_der_erste_versuch_wird_abgelehnt():
    """Kill-Switch mit „alles verkaufen“: 2 Aktien sind vom Bot, eine gehoert einem Menschen. Den ersten Verkauf lehnt Trading 212 ab: Die Aktien
    sind erst sechs Sekunden nach dem Storno des Stops frei, oder der Mensch hat eben 2 verkauft, und die Historie zeigt es noch nicht. Mal
    steht in der Ablehnung, wie viele da sind, mal nicht. Der zweite Versuch passt, und am Ende ist alles weg"""
    for eben_verkauft, text, versuche in ((False, None, [2.0, 2.0, 1.0]), (True, None, [2.0, 1.0]),
                                          (True, "selling-equity-not-owned, owned: 1.0", [2.0, 1.0])):
        frisch()
        b, e = position(2.0, eigene=1.0)
        b.freigabe_s = 6.0
        if eben_verkauft:
            mensch(b, -2.0)["um"] += 1800
        if text:
            b.stoere("POST", "/market", (400, text))
        r = e.kill(liquidate_all=True)
        assert verkauft(b) == versuche and not b.depot and not r["errors"] and trade(e, AAA) is None, (text, verkauft(b), b.depot, r)


def test_55_zwei_mal_am_selben_tag_im_selben_titel():
    """Der Bot haelt 2 Aktien, der Stop im Markt ist ausgeschaltet. Ein Mensch kauft eine und traegt nichts ein, der Kurs faellt unter den Stop, und
    der Bot wartet. Der Kurs erholt sich. Vierzig Minuten spaeter verkauft der Mensch die 2 des Bots, kauft 4 fuer sich, und der Kurs faellt
    wieder. In der Historie steht das erst zwei Minuten spaeter. Das ist ein neuer Fall, der Bot wartet noch einmal: Jetzt zu verkaufen hiesse,
    2 Aktien des Menschen zu verkaufen. Dann traegt er dessen Verkauf ein"""
    ohne = {**S, "swing_broker_stop_enabled": False}
    b, e, _ = beide([], [], st=ohne)
    mensch(b, 1.0)["um"] += 1200
    minuten(e, 1, ohne)
    b.titel[AAA]["kurs"] = 90.0
    minuten(e, 1, ohne)
    assert not verkauft(b) and trade(e, AAA), "der erste Fall: Er wartet"
    b.titel[AAA]["kurs"] = 100.0
    minuten(e, 40, ohne)
    seiner = mensch(b, -2.0)
    seiner["um"] += 120
    mensch(b, 4.0)["um"] += 120
    b.titel[AAA]["kurs"] = 90.0
    minuten(e, 8, ohne)
    assert not verkauft(b) and b.menge(AAA) == 5.0 and trade(e, AAA) is None, (verkauft(b), b.menge(AAA), trade(e, AAA))
    assert [(t["quantity"], t["exit_price"]) for t in geschlossen(e)] == [(2.0, seiner["fillPrice"])], geschlossen(e)


def test_56_in_der_ablehnung_steht_dass_nur_noch_die_des_menschen_da_ist():
    """Der Bot haelt 2 Aktien, ein Mensch eine eigene, der Stop im Markt ist ausgeschaltet. Der Kurs faellt unter den Stop, und im selben Moment
    verkauft der Mensch in der App die 2 des Bots. Depot und Historie zeigen das noch nicht, nur in der Ablehnung von Trading 212 steht, dass
    noch eine Aktie da ist. Das ist die des Menschen: Der Bot versucht es nicht mit einer kleineren Zahl. Er wartet und traegt den Verkauf
    ein, sobald er in der Historie steht"""
    ohne = {**S, "swing_broker_stop_enabled": False}
    b, e, _ = beide([], [1.0, {AAA: 1.0}, ..., ..., ...], st=ohne)
    b.titel[AAA]["kurs"] = 94.9
    depot_hinkt(b, e, 60)
    seiner = mensch(b, -2.0)
    seiner["um"] += 120
    b.stoere("POST", "/market", (400, "selling-equity-not-owned, owned: 1.0"))
    e._tick(ohne)
    assert verkauft(b) == [2.0, 2.0] and b.menge(AAA) == 1.0 and trade(e, AAA), (verkauft(b), b.menge(AAA), trade(e, AAA))
    UHR.vor(minutes=1)
    minuten(e, 8, ohne)
    assert verkauft(b) == [2.0, 2.0] and b.menge(AAA) == 1.0 and trade(e, AAA) is None, (verkauft(b), b.menge(AAA), trade(e, AAA))
    assert [(t["quantity"], t["exit_price"]) for t in geschlossen(e)] == [(2.0, seiner["fillPrice"])], geschlossen(e)


def test_57_kill_zweimal_erst_ein_teil_und_die_zahl_ist_zu_hoch():
    """Der Bot haelt 2 Aktien, der Mensch hat noch eine eigene, in seiner Datei stehen aber 3. Beim Kill-Switch verkauft Trading 212 nur eine halbe und
    verwirft den Rest, die Historie zeigt es eine Minute spaeter. Beim zweiten Druck weiss der Bot von der halben. Zu den uebrigen 1,5 passt die Zahl
    in der Datei nicht: Er verkauft nichts und nennt in der Antwort den Grund. Ist sie berichtigt, gehen beim dritten Druck genau diese 1,5
    raus, und beide Verkaeufe stehen im Journal"""
    b, e, _ = beide([], [3.0, {AAA: 3.0}, ..., -1.0, -1.0, ..., ..., ...])
    assert b.menge(AAA) == 3.0 and trade(e, AAA)["quantity"] == 2.0
    b.historie_nach_s, echt = 60.0, b._fuehre_aus
    b._fuehre_aus = lambda o, kurs: echt(o, kurs, 0.25)
    b.gesendet.clear()
    r = e.kill()
    assert verkauft(b) == [2.0] and b.menge(AAA) == 2.5 and not r["closed_positions"] and "noch nicht ausgeführt" in str(r["errors"]), r
    b._fuehre_aus = echt
    UHR.vor(minutes=2)
    r = e.kill()
    assert verkauft(b) == [2.0] and trade(e, AAA) and not r["closed_positions"] and "Im Depot liegen 2.5 Stück" in str(r["errors"]), (r, verkauft(b))
    eintragen(e, {AAA: 1.0})
    UHR.vor(minutes=1)
    r = e.kill()
    assert verkauft(b) == [2.0, 1.5] and b.menge(AAA) == 1.0 and r == {"closed_positions": [AAA], "errors": []}, (r, verkauft(b))
    assert sorted(t["quantity"] for t in geschlossen(e)) == [0.5, 1.5] and trade(e, AAA) is None, geschlossen(e)


def test_58_verkauft_neben_aktien_die_niemand_eingetragen_hat():
    """Der Bot haelt 2 Aktien, ein Mensch hat 3 im selben Titel gekauft und nicht eingetragen. Der Stop-Loss geht einen halben Dollar unter dem Kurs
    durch, die Historie zeigt es eine Minute spaeter. Danach liegen noch 3 Aktien da, die laut Datei niemandem gehoeren. Der Bot haelt den
    Verkauf deshalb nicht gleich fuer erledigt: Er sieht in der Historie nach, und im Journal steht der echte Kurs, kein geschaetzter"""
    ohne = {**S, "swing_broker_stop_enabled": False}
    b, e, _ = beide([], [3.0, ..., ...], st=ohne)
    b.historie_nach_s, b.rutsch = 60.0, 0.5
    b.titel[AAA]["kurs"] = 94.9
    minuten(e, 4, ohne)
    ist = [(t["quantity"], t["exit_price"], t["exit_price_source"]) for t in geschlossen(e)]
    assert ist == [(2.0, 94.4, "broker")] and verkauft(b) == [2.0] and b.menge(AAA) == 3.0 and trade(e, AAA) is None, (ist, b.gesendet)


if __name__ == "__main__":
    alle(globals(), "weitere Ablaeufe im Swing-Teil")
