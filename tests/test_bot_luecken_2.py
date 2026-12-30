"""Tests: noch mehr Ablaeufe im Swing-Teil und beim Kill-Switch.

Fortsetzung von test_bot_luecken.py. Hier stehen die Ablaeufe, in denen sich eingebaute Fehler zeigen, die vorher als folgenlos galten,
und die Stellen rund um Orders, Stops, Groesse und Sperren, die noch niemand gemessen hatte (gemeinsam/wissen/mutationstests.md).
Echte Engine und echter Client vor einem nachgebauten Broker (tests/bot_hilfen.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_luecken_2.py   (aus dem Projektordner, venv aktiv)"""
import sqlite3
import threading
import time

import httpx
from bot_hilfen import MELDUNGEN, S, UHR, Kurse, alle, be, bot, fehler, gemeldet, geschlossen, kaufsignal, nah, trade
from test_bot_luecken import AAA, DEPOT, beide, depot_hinkt, eintragen, mensch, minuten, position, verkauft, verschwindet
from test_bot_stop import BRUCH, trend_position

from app import state_file

HISTORIE, OFFENE = "/history/orders", "/equity/orders"


def kurz_davor(e, name: str, tut) -> None:
    """Direkt bevor der Bot das naechste Mal e.<name> aufruft, passiert tut()."""
    echt = getattr(e, name)

    def erst_das(*a, **k):
        setattr(e, name, echt)
        tut()
        return echt(*a, **k)
    setattr(e, name, erst_das)


def journal_gesperrt(e):
    """Verkaeufe lassen sich nicht eintragen, ein anderes Programm hat die Datenbank gesperrt. Rueckgabe: damit geht es wieder."""
    echt = e.journal.log_exit

    def gesperrt(*a, **k):
        raise sqlite3.OperationalError("database is locked")
    e.journal.log_exit = gesperrt
    return lambda: setattr(e.journal, "log_exit", echt)


# ================================================================ Der Mensch hat eigene verkauft, seine Datei stimmt noch nicht
def test_01_verkauf_geht_nicht_raus_nachdem_der_stop_storniert_ist():
    """Der Bot haelt 2, der Mensch 3. Er verkauft eine eigene, in seiner Datei steht noch 3. Der Bot startet neu, der Kurs faellt unter den Stop, und der
    Verkauf geht nicht raus. Bis eben waren die 2 des Bots fuer seinen Stop reserviert, sie sind also alle da. Das gilt auch eine Minute spaeter noch:
    Sonst verkaufte er dann nur eine und liesse die andere ohne Stop im Depot"""
    b, e, _ = beide([3.0, {AAA: 3.0}], [..., ..., ..., -1.0])
    e = bot(b, ordner=e.ordner)
    b.titel[AAA]["kurs"] = 94.9
    b.stoere("POST", "/market", "keine_verbindung", mal=2)
    minuten(e, 2)
    assert verkauft(b)[-1] == 2.0 and b.menge(AAA) == 2.0 and trade(e, AAA) is None, (verkauft(b), b.depot, MELDUNGEN)


def test_02_stop_loss_wartet_nicht_auf_die_historie():
    """Der Bot haelt 2 Aktien, ein Mensch hat eine desselben Titels gekauft und nicht eingetragen. Der Kurs faellt unter den Stop, die Order-Historie
    antwortet nicht. Der Stop im Markt lag bis eben noch dort, die 2 des Bots sind also da: Er verkauft sie sofort und wartet nicht drei Minuten"""
    b, e, _ = beide([], [])
    e.watchlist_getter = lambda: [{"yf_symbol": "AAA", "t212_ticker": AAA, "name": "AAA", "market": "US"}]
    mensch(b, 1.0)
    minuten(e, 2)
    b.titel[AAA]["kurs"] = 94.9
    b.stoere("GET", "/history/orders", 500, mal=999)
    minuten(e, 1)
    assert verkauft(b) == [2.0] and b.menge(AAA) == 1.0, (verkauft(b), b.depot, MELDUNGEN)


def test_03_stop_fuer_den_rest_neben_eigenen():
    """Der Stop im Markt verkauft nur 1,2 von 2,2 Stueck, den Rest der Order verwirft Trading 212. Daneben liegen 1,1 eigene des Menschen. Sobald die
    Historie das zeigt, stimmt das Journal wieder, und der Rest bekommt im selben Durchlauf einen neuen Stop, nicht erst eine Minute spaeter"""
    b, e = position(2.2, 1.1)
    UHR.vor(minutes=15)
    minuten(e, 1)
    b.historie_nach_s = 90.0
    b._fuehre_aus(b.stops(AAA)[0], 94.72, 1.2 / 2.2)
    for _ in range(5):
        e._tick(S)
        if trade(e, AAA)["quantity"] < 2.2:
            break
        UHR.vor(minutes=1)
    assert nah(trade(e, AAA)["quantity"], 1.0) and [o["quantity"] for o in b.stops(AAA)] == [-1.0], (trade(e, AAA)["quantity"], b.stops(AAA))


# ================================================================ Kauf mit Zwischenfall
def test_04_programmfehler_nach_dem_senden():
    """Die Kauf-Order ist raus, da stolpert der Bot ueber einen Programmfehler. Ob gekauft wurde, weiss er nicht: Er meldet es und kauft nichts
    Zweites. Im naechsten Durchlauf findet er den Kauf, traegt ihn ein und setzt den Stop"""
    x = kaufsignal()
    echt = x.e.client.place_limit_order

    def stolpert(*a, **k):
        echt(*a, **k)
        raise KeyError("Antwort anders als erwartet")
    x.e.client.place_limit_order = stolpert
    x.e._tick(x.st)
    assert len(x.b.kaeufe()) == 1 and trade(x.e, AAA) is None and gemeldet("unklar - bitte prüfen") == 1, MELDUNGEN
    x.e.client.place_limit_order = echt
    UHR.vor(minutes=1)
    x.e._tick(x.st)
    assert len(x.b.kaeufe()) == 1 and [-o["quantity"] for o in x.b.stops(AAA)] == [x.b.menge(AAA)] == [trade(x.e, AAA)["quantity"]]


def test_05_kaufsperre_laesst_sich_nicht_loeschen():
    """Der Kauf steht im Journal, aber data/order_unklar.json ist gerade in einem Editor offen und laesst sich nicht loeschen. Der Stop kommt
    trotzdem im selben Durchlauf in den Markt. Ist die Datei wieder frei, loest der Bot die Sperre selbst"""
    x = kaufsignal()
    datei, echt = x.e.ordner / "order_unklar.json", state_file.loeschen

    def offen(pfad):
        raise PermissionError("von einem anderen Programm geoeffnet")
    state_file.loeschen = offen
    try:
        x.e._tick(x.st)
    finally:
        state_file.loeschen = echt
    assert trade(x.e, AAA) and len(x.b.stops(AAA)) == 1 and datei.exists()
    UHR.vor(minutes=1)
    x.e._tick(x.st)
    assert not datei.exists() and not gemeldet("unklar"), MELDUNGEN


def test_06_historie_schweigt_fuenf_minuten_nach_dem_kauf():
    """Die Limit-Order des Bots kommt nicht zum Zug, und im selben Moment kauft ein Mensch eine halbe Aktie desselben Titels. Der Bot storniert
    und haelt die halbe erst einmal fuer seine, denn die Historie antwortet nicht. Antwortet sie nach fuenf Minuten, traegt er sie wieder aus und
    nimmt seinen Stop weg. Gaebe er vorher auf, verkaufte er sie irgendwann"""
    x = kaufsignal()
    x.b.limit_nach_s = 9999.0
    x.b.stoere("GET", HISTORIE, 500, mal=9999)
    kurz_davor(x.e.client, "cancel_order", lambda: mensch(x.b, 0.5))
    x.e._tick(x.st)
    assert trade(x.e, AAA)["quantity"] == 0.5, (trade(x.e, AAA), MELDUNGEN)
    UHR.vor(minutes=1)
    minuten(x.e, 5, x.st)
    assert trade(x.e, AAA)["quantity"] == 0.5 and len(x.b.stops(AAA)) == 1
    x.b.stoerungen.clear()
    minuten(x.e, 1, x.st)
    assert trade(x.e, AAA) is None and not x.b.stops(AAA) and x.b.menge(AAA) == 0.5 and not verkauft(x.b), (x.b.stops(AAA), x.b.gesendet)


def test_07_ziel_nach_dem_kauf():
    """Das Ziel rueckt mit dem echten Kaufkurs mit, im selben Verhaeltnis zum Stop. Liegt der Kaufkurs schon am oder unter dem Stop, oder gab es
    kein Ziel ueber dem Signalkurs, bleibt es, wie es war: Sonst laege es unter dem Kurs, und der Bot verkaufte sofort wieder"""
    ziel = be.BotEngine._rebase_target
    assert nah(ziel(100.0, 101.0, 95.0, 110.0), 113.0) and nah(ziel(100.0, 99.0, 95.0, 110.0), 107.0)
    for signal, gekauft, stop, geplant in ((100.0, 95.0, 95.0, 110.0), (100.0, 94.0, 95.0, 110.0), (95.0, 100.0, 95.0, 110.0),
                                           (100.0, 101.0, 95.0, 100.0), (100.0, 101.0, 95.0, 0.0)):
        assert ziel(signal, gekauft, stop, geplant) == geplant, (signal, gekauft, stop, geplant)


# ================================================================ Verkauf mit Zwischenfall
def test_08_depot_klemmt_beim_verkauf_neben_eigenen():
    """Der Stop im Markt hat die 2 Aktien des Bots verkauft, die Historie antwortet seitdem nicht. Daneben liegen 3 eigene des Menschen. Nach
    zehn Minuten verkauft der Bot, was ueber die eigenen hinausgeht. Kann er das Depot dafuer nicht abrufen, sendet er nichts: Sonst gingen 2
    Aktien des Menschen weg"""
    b, e = position(2.0, 3.0)
    UHR.vor(minutes=15)
    minuten(e, 1)
    b.kurs(AAA, 94.5)
    for _ in range(14):
        b.stoerungen.clear()
        b.stoere("GET", HISTORIE, 500, mal=999)
        b.stoere("GET", DEPOT, 500, mal=999, erst_nach=1)       # nur zu Beginn des Durchlaufs geht es
        minuten(e, 1)
    assert not verkauft(b) and b.menge(AAA) == 3.0 and trade(e, AAA), (verkauft(b), b.depot)


def test_09_mensch_verkauft_im_selben_moment():
    """Der Kurs faellt unter den Stop. Kurz bevor der Bot seine 2 Aktien verkauft, verkauft ein Mensch mit 3 eigenen in der App 4. Eine davon war
    vom Bot: Der verkauft im selben Durchlauf nur noch seine letzte. Hat der Mensch genau die 2 des Bots verkauft, sendet der Bot nichts mehr"""
    for menge, soll, rest in ((4.0, [1.0], 0.0), (2.0, [], 3.0)):
        b, e, _ = beide([3.0, {AAA: 3.0}], [..., ..., ...])
        b.titel[AAA]["kurs"] = 94.9
        kurz_davor(e, "_exit_position", lambda: mensch(b, -menge))
        minuten(e, 1)
        assert verkauft(b) == soll and b.menge(AAA) == rest and trade(e, AAA) is None, (menge, verkauft(b), b.depot, geschlossen(e))
        assert round(sum(t["quantity"] for t in geschlossen(e)), 6) == 2.0, geschlossen(e)


def test_10_mensch_verkauft_im_selben_moment_und_das_journal_ist_gesperrt():
    """Wie eben, der Mensch verkauft genau die 2 des Bots. Der Bot kann es nicht eintragen, das Journal ist gerade gesperrt. Dann verkauft er in
    diesem Durchlauf nichts: Die 3 im Depot gehoeren dem Menschen. Eine Minute spaeter ist es eingetragen"""
    b, e, _ = beide([3.0, {AAA: 3.0}], [..., ..., ..., -2.0])
    geht_wieder = journal_gesperrt(e)
    assert e._exit_position(trade(e, AAA), AAA, 94.9, "Stop-Loss", S) is False, "nicht verkauft, der naechste Durchlauf versucht es wieder"
    assert not verkauft(b) and b.menge(AAA) == 3.0, (verkauft(b), b.depot)
    geht_wieder()
    minuten(e, 1)
    assert not verkauft(b) and trade(e, AAA) is None and geschlossen(e)[0]["quantity"] == 2.0, (verkauft(b), geschlossen(e))


def test_11_verkauf_angenommen_und_das_depot_klemmt():
    """Trading 212 nimmt den Verkauf an, fuehrt ihn aber nicht aus. Beim Nachsehen ist auch das Depot nicht abrufbar. Der Trade bleibt offen, sonst
    laege die Aktie ohne Stop im Depot, und niemand kuemmerte sich mehr darum"""
    b, e = position()
    verschwindet(b)
    b.titel[AAA]["kurs"] = 94.9
    b.stoere("GET", DEPOT, 500, mal=999, erst_nach=1)
    minuten(e, 1)
    assert verkauft(b) == [1.0] and trade(e, AAA) and gemeldet("Verkauf AAA_US_EQ wartet") == 1, MELDUNGEN


def test_12_wechselkurs_kaputt_nach_dem_verkauf():
    """Der Verkauf ist durch, da liefert Yahoo beim Wechselkurs Unsinn. Der Trade wird trotzdem geschlossen, sonst verkaufte der Bot beim
    naechsten Mal noch einmal. Dass der Gewinn nicht umgerechnet ist, steht dabei"""
    b, e = position()
    Kurse().tage["EURUSD=X"] = TypeError("None statt einer Zahl")
    b.titel[AAA]["kurs"] = 94.9
    minuten(e, 1)
    assert verkauft(b) == [1.0] and trade(e, AAA) is None and "Wechselkurs unbekannt" in geschlossen(e)[0]["exit_reason"], geschlossen(e)


def test_13_zweiter_verkauf_laesst_sich_nicht_mehr_stornieren():
    """Der Stop im Markt hat verkauft, der Bot hatte aber auch selbst noch einen Verkauf gesendet und will ihn stornieren. Das geht nicht mehr. Der
    Trade steht trotzdem einmal im Journal, mit dem Kurs des Stops, und der Bot meldet keinen Fehler im Journal"""
    b, e = position()
    e._verkauf_unklar[AAA] = {"order_id": "777", "zeit": UHR.jetzt, "grund": "Stop-Loss", "menge": 1.0}
    b.kurs(AAA, 94.5)
    minuten(e, 1)
    assert [(t["quantity"], t["exit_price"]) for t in geschlossen(e)] == [(1.0, 94.5)] and AAA not in e._verkauf_unklar, geschlossen(e)
    assert not gemeldet("Journal-Fehler") and any(m == "DELETE" and pfad.endswith("/777") for _, m, pfad, _ in b.anfragen), MELDUNGEN


def test_14_verschwundener_stop_hat_nur_einen_teil_verkauft():
    """Der Stop im Markt verkauft nur 1,2 von 2 Aktien, den Rest der Order verwirft Trading 212. Die Historie zeigt das erst nach einer halben Minute.
    So lange weiss der Bot nicht, wo sein Stop geblieben ist, und wartet, obwohl der Kurs unter dem Stop liegt. Sobald es feststeht, bucht er die
    1,2. Im selben Durchlauf verkauft er die uebrigen 0,8. Ist der Kurs wieder gestiegen, bekommen sie sofort einen neuen Stop, nicht erst nach
    zehn Minuten"""
    for kurs, verkauf, stops in ((94.9, [0.8], []), (97.0, [], [0.8])):
        b, e = position(2.0)
        b.historie_nach_s = 30.0
        b.titel[AAA]["kurs"] = 94.9
        b._fuehre_aus(b.stops(AAA)[0], 94.72, 0.6)
        e._tick(S)
        assert not verkauft(b) and AAA in e.broker_stops.verschwunden
        UHR.vor(seconds=60)
        b.titel[AAA]["kurs"] = kurs
        e._tick(S)
        assert verkauft(b) == verkauf and [-o["quantity"] for o in b.stops(AAA)] == stops, (kurs, verkauft(b), b.stops(AAA))
        assert (1.2, 94.72) in [(t["quantity"], t["exit_price"]) for t in geschlossen(e)], (kurs, geschlossen(e))


# ================================================================ Depot und Journal
def neben_anderen(b, ohne: bool = True) -> None:
    """Das Depot nennt nur noch einen anderen Titel. ohne = False: Der Titel des Bots ist auch wirklich weg."""
    b.depot["FUELL0_US_EQ"] = [1.0, 10.0]
    if ohne:
        b.stoere("GET", DEPOT, lambda: httpx.Response(200, json=[
            {"ticker": "FUELL0_US_EQ", "quantity": 1.0, "averagePrice": 10.0, "currentPrice": 10.0, "ppl": 0.0}]), mal=9999)
    else:
        del b.depot[AAA]


def test_15_titel_fehlt_im_depot_und_die_offenen_orders_auch():
    """Das Depot nennt den Titel des Bots zwanzig Durchlaeufe lang nicht, und auch die offenen Orders sind nicht abrufbar. Liegt der Stop noch im
    Markt? Im Zweifel ja: Der Trade bleibt offen. Schloesse der Bot ihn, laege die Aktie danach ohne Stop im Depot"""
    b, e = position()
    neben_anderen(b)
    b.stoere("GET", OFFENE, 500, mal=9999)
    minuten(e, 20)
    assert trade(e, AAA) and len(b.stops(AAA)) == 1 and not verkauft(b), (geschlossen(e), b.stops(AAA))


def test_16_position_weg_und_das_journal_ist_gesperrt():
    """Die Aktie ist ohne Beleg aus dem Depot verschwunden. Im zehnten Durchlauf will der Bot den Trade schliessen, das Journal ist aber gesperrt.
    Dann meldet er auch nicht, dass es abgeglichen ist, und holt es im naechsten Durchlauf nach, nicht erst nach zehn weiteren"""
    b, e = position()
    neben_anderen(b, ohne=False)
    b.stops(AAA)[0]["status"] = "WEG"
    geht_wieder = journal_gesperrt(e)
    minuten(e, 12)
    assert trade(e, AAA) and not gemeldet("Journal abgeglichen"), MELDUNGEN
    geht_wieder()
    minuten(e, 1)
    assert trade(e, AAA) is None and gemeldet("Journal abgeglichen") == 1, MELDUNGEN


def test_17_kill_und_das_journal_ist_gesperrt():
    """Kill-Switch, und das Journal laesst sich nicht beschreiben. Verkauft wird trotzdem, und im Ergebnis steht, dass der Trade noch nicht
    geschlossen ist: Sonst haelt der Mensch alles fuer erledigt"""
    b, e = position()
    journal_gesperrt(e)
    r = e.kill()
    assert verkauft(b) == [1.0] and not b.depot and r["errors"] == [f"{AAA}: verkauft, aber noch nicht im Journal geschlossen"], r


def test_18_trend_ausstieg_nicht_geprueft():
    """Yahoo liefert den ganzen Tag keine Tageskerzen, der Trend-Ausstieg faellt also aus. In der letzten Stunde vor Handelsschluss sagt der Bot
    das einmal. Vorher nicht, da koennen die Kerzen noch kommen"""
    b, e = position()
    e.watchlist_getter = lambda: [{"yf_symbol": "AAA", "t212_ticker": AAA, "name": "AAA", "market": "US"}]
    UHR.stelle("2026-03-10 14:40:00")
    minuten(e, 15)
    assert not gemeldet("Trend-Ausstieg"), MELDUNGEN
    UHR.stelle("2026-03-10 15:00:00")
    minuten(e, 30)
    assert gemeldet(f"Trend-Ausstieg {AAA} heute nicht geprüft") == 1 and trade(e, AAA), MELDUNGEN


def test_20_teilverkauf_neben_eigenen_kommt_verspaetet_an():
    """Der Bot haelt 2, der Mensch 3. Der loescht in der App den Stop des Bots und verkauft eine eigene, in seiner Datei steht noch 3. Der Kurs faellt
    unter den Stop, die Historie antwortet nicht. Nach zehn Minuten verkauft der Bot nur eine, mehr ist nicht sicher seine. Trading 212 fuehrt die
    Order erst eine Minute spaeter aus, oder die Antwort darauf geht verloren. Der Bot erkennt sie an ihrer Nummer oder an ihrer Menge, traegt sie aus
    und verkauft noch seine letzte. Sonst hielte er beide fuer unverkauft und verkaufte eine des Menschen mit"""
    for antwort in (True, False):
        b, e, _ = beide([3.0, {AAA: 3.0}], [..., ..., ...])
        mensch(b, -1.0, ohne_stop=True)
        b.stoere("GET", HISTORIE, 500, mal=9999)
        b.titel[AAA]["kurs"], echt = 94.9, b._fuehre_aus
        if antwort:
            b._fuehre_aus = lambda *a: None
        else:
            b.stoere("POST", "/market", "antwort_weg")
        minuten(e, 14)
        assert verkauft(b) == [1.0] and trade(e, AAA)["quantity"] == 2.0, (antwort, verkauft(b), b.depot, MELDUNGEN)
        if antwort:
            b._fuehre_aus = echt
            echt(b.orders[-1], 94.9)
        b.stoerungen.clear()
        minuten(e, 3)
        assert verkauft(b) == [1.0, 1.0] and b.menge(AAA) == 2.0 and trade(e, AAA) is None, (antwort, verkauft(b), b.depot, trade(e, AAA), MELDUNGEN)


def test_21_storno_scheitert_und_der_stop_hat_schon_verkauft():
    """Der Stop im Markt hat eben die 2 des Bots verkauft, Depot und Historie zeigen es erst in zwei Minuten. Daneben liegen 3 eigene des Menschen. Der
    Bot will selbst verkaufen und vorher den Stop stornieren, aber das Storno scheitert an einem Serverfehler. In der Liste der offenen Orders steht
    der Stop nicht mehr: Er hat wohl ausgeloest, also wartet der Bot. Sonst verkaufte er 2 des Menschen"""
    b, e = position(2.0, 3.0)
    UHR.vor(minutes=15)
    minuten(e, 1)
    b.historie_nach_s = 120.0
    b.titel[AAA]["kurs"] = 94.5
    depot_hinkt(b, e, 120.0)
    b.kurs(AAA, 94.5)
    b.stoere("DELETE", f"/{b.orders[-1]['id']}", 500, mal=99)
    minuten(e, 2)
    assert not verkauft(b) and trade(e, AAA), (verkauft(b), MELDUNGEN)
    b.stoerungen.clear()
    minuten(e, 3)
    assert not verkauft(b) and b.menge(AAA) == 3.0 and [t["exit_price"] for t in geschlossen(e)] == [94.5], (verkauft(b), geschlossen(e))


def test_22_kein_stop_solange_ein_verkauf_von_hand_nur_halb_belegt_ist():
    """Der Bot haelt 2, der Mensch 3. Der loescht in der App den Stop des Bots, der Bot merkt es. Bevor er einen neuen setzt, verkauft der Mensch die 2 des
    Bots und speichert seine Datei noch einmal. In der Historie steht vielleicht noch nicht alles, also traegt der Bot sie erst im naechsten Durchlauf
    aus. Bis dahin setzt er keinen Stop: Der laege auf den Stuecken des Menschen"""
    b, e, _ = beide([3.0, {AAA: 3.0}], [..., ..., ...])
    b.stops(AAA)[0].update(status="CANCELLED", um=UHR.jetzt)
    minuten(e, 1)
    assert e.broker_stops.record(AAA) is None and not b.stops(AAA)
    mensch(b, -2.0)
    UHR.vor(seconds=5)
    eintragen(e, {AAA: 3.0})
    e._tick(S)
    assert not b.stops(AAA) and trade(e, AAA), b.stops(AAA)
    UHR.vor(minutes=1)
    minuten(e, 1)
    assert not b.stops(AAA) and trade(e, AAA) is None and b.menge(AAA) == 3.0 and not verkauft(b), (b.stops(AAA), trade(e, AAA), verkauft(b))


def test_23_storno_bestaetigt_und_der_stop_hat_trotzdem_verkauft():
    """Der Bot will verkaufen und storniert vorher seinen Stop. Trading 212 bestaetigt das, im selben Moment hat der Stop die 2 des Bots aber noch
    verkauft. Die Historie zeigt es, ihre naechsten Antworten sind wieder aelter, und auch das Depot hinkt zwei Minuten nach. Daneben liegen 3 eigene des
    Menschen. Der Bot merkt sich, dass der Stop noch verkauft hat, und wartet. Sonst verkaufte er noch einmal 2, und das waeren die des Menschen"""
    b, e = position(2.0, 3.0)
    UHR.vor(minutes=15)
    minuten(e, 1)
    b.titel[AAA]["kurs"], stop = 94.9, b.stops(AAA)[0]
    depot_hinkt(b, e, 120.0)

    def zu_spaet():
        vorher = b._bearbeite("GET", "/equity/history/orders", None, {"limit": "50"}).json()
        b._fuehre_aus(stop, 94.72)
        b.stoere("GET", HISTORIE, lambda: httpx.Response(200, json=vorher), mal=4, erst_nach=1)
        return httpx.Response(200)
    b.stoere("DELETE", f"/{stop['id']}", zu_spaet)
    minuten(e, 6)
    assert not verkauft(b) and b.menge(AAA) == 3.0 and [t["exit_price"] for t in geschlossen(e)] == [94.72], (verkauft(b), b.depot, geschlossen(e))


def test_24_stop_hat_verkauft_und_daneben_liegen_nicht_eingetragene():
    """Ein Mensch hat 3 Stueck desselben Titels gekauft und nirgends eingetragen. Der Stop im Markt verkauft die 2 des Bots. Die Order-Historie antwortet
    ein paar Minuten lang nicht, oder sie zeigt den Verkauf erst nach acht Minuten. Im Depot liegen noch 3. Der Bot weiss, dass sein Stop verschwunden ist,
    und wartet auf die Historie. Sonst verkaufte er 2 des Menschen"""
    for antwortet in (False, True):
        b, e = position(2.0)
        b.depot[AAA][0] += 3.0
        minuten(e, 2)
        if antwortet:
            b.historie_nach_s = 480.0
        else:
            b.stoere("GET", HISTORIE, 500, mal=9999)
        b.kurs(AAA, 94.5)
        minuten(e, 7)
        assert not verkauft(b) and b.menge(AAA) == 3.0 and trade(e, AAA), (antwortet, verkauft(b), b.depot, trade(e, AAA))
        b.stoerungen.clear()
        minuten(e, 3)
        assert not verkauft(b) and [t["exit_price"] for t in geschlossen(e)] == [94.5], (antwortet, verkauft(b), geschlossen(e))


def test_25_mensch_verkauft_die_des_bots_trotz_stop():
    """Der Bot haelt 2, der Mensch 3. Ohne den Stop des Bots zu loeschen verkauft er 2, das geht, denn 3 sind frei. Er meint die des Bots und speichert
    seine Datei noch einmal: 3. Kurz darauf faellt der Kurs unter den Stop, die Historie zeigt seinen Verkauf erst nach fuenf Minuten. Der Bot storniert
    seinen Stop, und dass der noch dalag, beweist diesmal nichts: Er wartet auf die Historie und verkauft nichts. Sonst traefe es 2 des Menschen"""
    b, e, _ = beide([3.0, {AAA: 3.0}], [..., ..., ...])
    b.historie_nach_s = 300.0
    mensch(b, -2.0)
    UHR.vor(seconds=5)
    eintragen(e, {AAA: 3.0})
    b.titel[AAA]["kurs"] = 94.9
    minuten(e, 4)
    assert not verkauft(b) and b.menge(AAA) == 3.0 and trade(e, AAA), (verkauft(b), b.depot, trade(e, AAA), MELDUNGEN)
    minuten(e, 4)
    assert not verkauft(b) and b.menge(AAA) == 3.0 and trade(e, AAA) is None, (verkauft(b), b.depot, trade(e, AAA))


def test_26_stop_hat_verkauft_und_die_historie_zeigt_es_erst_nach_einer_halben_stunde():
    """Der Stop im Markt verkauft die 2 des Bots, daneben liegen 3 eigene, die der Mensch eingetragen hat. Die Historie antwortet, zeigt den Verkauf aber
    erst nach einer halben Stunde. Nach zehn Minuten wartet der Bot nicht mehr darauf, verkauft aber hoechstens, was neben den 3 noch da ist, also nichts.
    Sonst verkaufte er 2 des Menschen"""
    b, e = position(2.0, 3.0)
    UHR.vor(minutes=15)
    minuten(e, 1)
    b.historie_nach_s = 1800.0
    b.kurs(AAA, 94.5)
    minuten(e, 25)
    assert not verkauft(b) and b.menge(AAA) == 3.0 and trade(e, AAA), (verkauft(b), b.depot, trade(e, AAA))
    minuten(e, 10)
    assert not verkauft(b) and [t["exit_price"] for t in geschlossen(e)] == [94.5], (verkauft(b), geschlossen(e))


def test_27_verkauf_angenommen_und_das_depot_kommt_leer_an():
    """Trading 212 hat den Verkauf angenommen, ausgefuehrt ist er nicht: Er liegt noch offen da, oder der Broker verwirft ihn gerade. In dem Moment kommt
    das Depot leer an. Das heisst nicht, dass alles verkauft ist. Der Trade bleibt offen, sonst laegen die Aktien ohne Stop und ohne Eintrag im Depot"""
    for verworfen in (False, True):
        b, e = position(2.0)
        b.titel[AAA]["kurs"], leer = 94.9, []
        b._fuehre_aus = lambda *a: None

        def depot_leer():
            bis = UHR.jetzt + (2.9 if verworfen else 60.0)
            echt = b._bearbeite

            def bearbeite(methode, pfad, *rest):
                if pfad.endswith(DEPOT) and UHR.jetzt < bis:
                    leer.append(pfad)
                    return httpx.Response(200, json=[])
                return echt(methode, pfad, *rest)
            b._bearbeite = bearbeite
            if verworfen:
                b.orders[-1]["status"] = "REJECTED"
        kurz_davor(e, "_noch_im_depot", depot_leer)
        e._tick(S)
        assert leer and trade(e, AAA) and not geschlossen(e), (verworfen, leer, geschlossen(e))


def test_28_titel_steht_nicht_mehr_auf_der_watchlist():
    """Der Bot haelt noch 2 Stueck einer Aktie, die nicht mehr auf der Watchlist steht. Nach unbekannten Stuecken sucht er dort nicht mehr. Ein Mensch
    hat 2 dazugekauft und nicht eingetragen. Der Kurs bricht kurz ein und steigt dann, der Bot will seinen Stop hoeher setzen. Trading 212 bestaetigt das
    Storno, der alte Stop hat aber gerade verkauft. Im Depot liegt mehr, als dem Bot gehoert, also sieht er erst nach, was aus dem alten wurde. Sonst
    laege der neue Stop auf den Stuecken des Menschen"""
    b, e = position(2.0)
    e.watchlist_getter = lambda: [{"t212_ticker": "BBB_US_EQ", "yf_symbol": "BBB", "enabled": True}]
    b.depot[AAA][0] += 2.0
    minuten(e, 12)
    b.titel[AAA]["kurs"], stop, b.historie_nach_s = 106.0, b.stops(AAA)[0], 120.0

    def zu_spaet():
        b._fuehre_aus(stop, 94.72)
        return httpx.Response(200)
    b.stoere("DELETE", f"/{stop['id']}", zu_spaet)
    e._tick(S)
    assert b.menge(AAA) == 2.0 and not b.stops(AAA), (b.depot, b.stops(AAA))
    UHR.vor(minutes=1)
    minuten(e, 5)
    assert b.menge(AAA) == 2.0 and not b.stops(AAA) and not verkauft(b), (b.depot, b.stops(AAA), verkauft(b))


def test_29_teilverkauf_des_stops_und_das_journal_ist_gesperrt():
    """Der Stop im Markt verkauft nur 1,2 von 2 Stueck, daneben liegen 3 eigene, und das Depot hinkt nach. Das Journal laesst sich nicht beschreiben. Solange
    der Bot die 1,2 nicht austragen kann, sendet er nichts. Sonst verkaufte er jede Minute noch einmal den Rest, bald aus den Stuecken des Menschen. Danach
    traegt er sie zum echten Kurs aus und verkauft im selben Durchlauf die uebrigen 0,8"""
    b, e = position(2.0, 3.0)
    UHR.vor(minutes=15)
    minuten(e, 1)
    b.titel[AAA]["kurs"] = 94.9
    depot_hinkt(b, e, 260.0)
    b._fuehre_aus(b.stops(AAA)[0], 94.72, 0.6)
    auf = journal_gesperrt(e)
    minuten(e, 3)
    assert not verkauft(b) and trade(e, AAA)["quantity"] == 2.0, (verkauft(b), trade(e, AAA)["quantity"])
    auf()
    e._tick(S)
    teile = sorted((t["quantity"], t["exit_price"], t["exit_price_source"]) for t in geschlossen(e))
    assert verkauft(b) == [0.8] and b.menge(AAA) == 3.0 and teile == [(0.8, 94.9, "broker"), (1.2, 94.72, "broker")], (verkauft(b), b.depot, teile)


def test_30_zweiter_versuch_laesst_den_stop_des_menschen_liegen():
    """Der Bot haelt 2, der Mensch auch 2, eingetragen oder nicht, und fuer seine liegt ein eigener Stop im Markt. Der Bot will verkaufen, Trading 212
    lehnt ab: Die Stuecke sind nach dem Storno noch nicht frei. Vor dem zweiten Versuch sucht der Bot nach einem vergessenen Stop von sich. Den des
    Menschen laesst er liegen, obwohl die Menge gleich ist, sonst waeren dessen Stuecke ohne Schutz. Nur bei „Alles verkaufen“ muss auch der weg"""
    for eingetragen, alles in ((True, False), (False, False), (True, True)):
        b, e, _ = beide([], [2.0, {AAA: 2.0} if eingetragen else ..., ..., ..., ...])
        assert b._neue_order("STOP", {"ticker": AAA, "quantity": -2.0, "stopPrice": 80.0}).status_code == 200
        b.orders[-1]["von"], seiner = "IOS", b.orders[-1]["id"]
        e.watchlist_getter = lambda: [{"t212_ticker": AAA}]
        b.titel[AAA]["kurs"], b.freigabe_s = 94.9, 2.0 if alles else 12.0
        if alles:
            antwort = e.kill(liquidate_all=True)
            assert not b.depot and not b.stops(AAA), (b.depot, b.stops(AAA), antwort)
        else:
            minuten(e, 2)
            assert [o["id"] for o in b.stops(AAA)] == [seiner] and b.menge(AAA) == 2.0 and trade(e, AAA) is None, (eingetragen, b.stops(AAA), b.depot)


def test_31_kill_switch_mitten_im_durchlauf():
    """Jemand drueckt den Kill-Switch, waehrend der Bot gerade selbst verkaufen oder einen neuen Stop setzen will. Ab da handelt nur noch der Kill-Switch,
    der Durchlauf sendet nichts mehr. Sonst ginge der Verkauf zweimal raus, oder es laege ein neuer Stop auf den Stuecken des Menschen"""
    b, e = position(2.0)
    b.titel[AAA]["kurs"] = 94.9
    kurz_davor(e, "_verkauf_lage", e._stop_event.set)
    e._tick(S)
    assert not verkauft(b) and trade(e, AAA), verkauft(b)
    b, e = position(2.0, 3.0)
    b.stops(AAA)[0].update(status="CANCELLED", um=UHR.jetzt)
    e.broker_stops.forget(AAA)
    kurz_davor(e, "_broker_stop_sync", e.kill)
    e._tick(S)
    assert verkauft(b) == [2.0] and not b.stops(AAA) and b.menge(AAA) == 3.0, (verkauft(b), b.stops(AAA))


def test_32_position_weg_und_kein_stop_gemerkt():
    """Eine Aktie ist aus dem Depot verschwunden, die Historie weiss nichts davon, etwa nach einer Uebernahme. Einen Stop dazu hat der Bot nicht. Nach zehn
    Durchlaeufen schliesst er den Trade. Sonst belegte der fuer immer einen Platz, und der Bot kaufte nichts mehr"""
    b, e = position()
    b.stops(AAA)[0].update(status="CANCELLED", um=UHR.jetzt)
    e.broker_stops.forget(AAA)
    del b.depot[AAA]
    minuten(e, 12)
    assert trade(e, AAA) is None and not verkauft(b), MELDUNGEN


def test_33_verkauf_abgelehnt_und_das_depot_kommt_leer_an():
    """Trading 212 lehnt den Verkauf ab, weil die Aktien noch reserviert sind, und nennt dabei den Bestand. Genau da kommt das Depot leer an. Der Bot glaubt
    der Ablehnung und versucht es noch einmal. Sonst stuende im Journal „schon geschlossen“, und die Aktien laegen ohne Stop im Depot"""
    b, e = position(2.0)
    b.titel[AAA]["kurs"] = 94.9

    def nein():
        b.stoere("GET", DEPOT, lambda: httpx.Response(200, json=[]))
        return httpx.Response(400, json={"code": "selling-equity-not-owned", "detail": "Selling more equities than owned, owned: 2"})
    b.stoere("POST", "/market", nein)
    minuten(e, 2)
    assert verkauft(b) == [2.0, 2.0] and not b.depot and trade(e, AAA) is None, (verkauft(b), b.depot, trade(e, AAA))


def test_34_trend_ausstieg_wird_am_selben_tag_nachgeholt():
    """Die Aktie hat unter ihrem 10-Tage-Mittel geschlossen, der Bot will raus. Das prueft er nur einmal am Tag. Trading 212 nimmt den Verkauf an und
    verwirft ihn dann, fuehrt nur die Haelfte aus, oder es liegt noch ein Verkauf des Menschen offen da. Der Ausstieg gilt erst als erledigt, wenn alles
    verkauft ist. Sonst hielte der Bot die Aktien bis zum naechsten Tag"""
    ohne = {**S, "swing_broker_stop_enabled": False}
    for was in ("verworfen", "halb", "wartet"):
        b, e, _ = trend_position(BRUCH)
        b.titel[AAA]["kurs"], echt = 101.0, b._fuehre_aus
        if was == "verworfen":
            b._fuehre_aus = lambda o, *a: o.update(status="REJECTED", um=UHR.jetzt)
        elif was == "halb":
            b._fuehre_aus = lambda o, kurs, anteil=1.0: echt(o, kurs, 0.5)
        else:
            b._fuehre_aus = lambda *a: None
            assert b._neue_order("MARKET", {"ticker": AAA, "quantity": -0.5}).status_code == 200
        e._tick(ohne)
        assert trade(e, AAA) and b.depot, was
        b._fuehre_aus = echt
        if was == "wartet":
            b.orders[-1].update(status="CANCELLED", um=UHR.jetzt)
        UHR.vor(minutes=1)
        minuten(e, 12, ohne)
        assert trade(e, AAA) is None and not b.depot, (was, b.depot, trade(e, AAA), MELDUNGEN)


# ================================================================ Kaufvermerk, Beenden
def test_35_kaputter_kaufvermerk_haelt_den_stop_nicht_auf():
    """In data/order_unklar.json fehlen Angaben zum vorgemerkten Kauf, die Datei wurde von Hand bearbeitet. Der Bot kauft nichts, verwaltet seine offene
    Aktie aber weiter: Faellt der Kurs unter den Stop, verkauft er. Sonst braeche jeder Durchlauf an dieser Stelle ab"""
    b, e = position()
    e._kaufsperre_setzen("BBB_US_EQ", "Test", kauf={"order_id": "1"})
    b.titel[AAA]["kurs"] = 94.9
    minuten(e, 1)
    assert verkauft(b) == [1.0] and trade(e, AAA) is None and e._order_unklar_lesen(), (verkauft(b), trade(e, AAA))


def test_36_keine_verbindung_beim_kauf():
    """Beim Kauf kommt keine Verbindung zustande, es ging sicher nichts raus. Der Bot gibt den Vermerk gleich frei und kauft im naechsten Durchlauf. Unter
    einem Euro nimmt Trading 212 keine Order an, die sendet er gar nicht erst"""
    x = kaufsignal()
    assert x.e._buy(AAA, 0.005, 100.0, x.st) is None and not x.b.gesendet and not x.e._order_unklar_lesen(), x.b.gesendet
    x.b.stoere("POST", "/limit", "keine_verbindung", mal=99)
    x.e._tick(x.st)
    assert not x.b.depot and not x.e._order_unklar_lesen(), x.e._order_unklar_lesen()
    x.b.stoerungen.clear()
    UHR.vor(minutes=1)
    x.e._tick(x.st)
    assert x.b.menge(AAA) and trade(x.e, AAA), x.b.gesendet


def test_37_kauf_storniert_und_die_historie_schweigt():
    """Die Limit-Order kommt nicht zum Zug, der Bot storniert sie. Die Historie antwortet nicht. Liegt auch anderthalb Minuten danach nichts Neues im Depot,
    ist sicher nichts gekauft, und die Kaufsperre geht weg. Sonst kaufte er gar nichts mehr, bis die Historie zurueck ist"""
    x = kaufsignal()
    x.b.limit_nach_s = 99999.0
    x.b.stoere("GET", HISTORIE, 500, mal=99999)
    minuten(x.e, 1, x.st)
    assert x.b.gesendet and x.e._order_unklar_lesen(), x.b.gesendet          # die Order kann im selben Moment noch ausgefuehrt worden sein
    minuten(x.e, 3, x.st)
    assert not x.b.depot and x.e._order_unklar_lesen() is None, x.e._order_unklar_lesen()


def test_38_programm_wird_beendet():
    """Der Dienst wird gestoppt. Laeuft gerade eine Order, wartet der Bot auf sie, aber nicht laenger als erlaubt. Ab dem ersten Moment kauft er nichts Neues.
    Auch nach dem Kill-Switch und ganz ohne Wartezeit endet er sauber"""
    def besetzt(schloss, sekunden: float):
        belegt = threading.Event()

        def halten():
            with schloss:
                belegt.set()
                time.sleep(sekunden)
        faden = threading.Thread(target=halten)
        faden.start()
        belegt.wait()
        return faden
    for name in ("_schalter_lock", "_order_lock"):
        for haelt, warten, fertig in ((0.2, 20.0, True), (0.6, 0.1, False)):
            x = kaufsignal()
            faden = besetzt(getattr(x.e, name), haelt)
            assert x.e.herunterfahren(warten) is fertig, (name, haelt, warten)
            faden.join()
            if not fertig:
                x.e._tick(x.st)
                assert not x.b.gesendet, (name, x.b.gesendet)
    b, e = position()
    e.kill()
    assert e.herunterfahren(0.0) is True


# ================================================================ Absturz
def absturz(*a, **k):
    raise KeyboardInterrupt("Stromausfall")


def test_19_absturz_nach_dem_eintrag_eines_teilverkaufs():
    """Der Stop im Markt verkauft nur 1,2 von 2 Aktien. Der Bot traegt sie aus und stuerzt ab, bevor er den erledigten Stop vergisst. Nach dem Neustart
    liegt der Kurs unter dem Stop: Er verkauft die uebrigen 0,8. Zaehlte der alte Stop dabei noch einmal, gaelten sie als schon verkauft und laegen ohne
    Stop und ohne Eintrag im Depot"""
    b, e = position(2.0)
    b._fuehre_aus(b.stops(AAA)[0], 94.72, 0.6)
    e.broker_stops.forget = absturz
    fehler(KeyboardInterrupt, e._tick, S)
    assert trade(e, AAA)["quantity"] == 0.8 and not verkauft(b), geschlossen(e)
    b.titel[AAA]["kurs"] = 94.9
    minuten(bot(b, ordner=e.ordner), 1)
    assert verkauft(b) == [0.8] and not b.depot and sorted(t["quantity"] for t in geschlossen(e)) == [0.8, 1.2], (verkauft(b), b.depot, geschlossen(e))


if __name__ == "__main__":
    alle(globals(), "noch mehr Ablaeufe im Swing-Teil")
