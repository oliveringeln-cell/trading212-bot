"""Tests: noch mehr Ablaeufe im Swing-Teil und beim Kill-Switch.

Fortsetzung von test_bot_luecken.py. Hier stehen die Ablaeufe, in denen sich eingebaute Fehler zeigen, die vorher als folgenlos galten,
und die Stellen rund um Orders, Stops, Groesse und Sperren, die noch niemand gemessen hatte (gemeinsam/wissen/mutationstests.md).
Echte Engine und echter Client vor einem nachgebauten Broker (tests/bot_hilfen.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_luecken_2.py   (aus dem Projektordner, venv aktiv)"""
import json
import sqlite3
import threading
import time
from datetime import datetime, timezone
from email.utils import format_datetime
from types import SimpleNamespace

import httpx
from bot_hilfen import MELDUNGEN, S, UHR, Broker, Kurse, alle, be, bot, fehler, frisch, gemeldet, geschlossen, kaufe, kaufsignal, kerzen, nah, trade
from test_bot_luecken import AAA, DEPOT, ETF, beide, depot_hinkt, eintragen, mensch, minuten, position, verkauft, verschwindet
from test_bot_stop import BRUCH, trend_position

from app import state_file
from app.strategy.etf_ziel import KENNUNG
from app.trading212_client import Trading212ApiError, Trading212Client, order_ausgang, orders_laut_historie

HISTORIE, OFFENE = "/history/orders", "/equity/orders"
BBB, CCC = "BBB_US_EQ", "CCC_US_EQ"


def kurz_davor(e, name: str, tut) -> None:
    """Direkt bevor der Bot das naechste Mal e.<name> aufruft, passiert tut()."""
    echt = getattr(e, name)

    def erst_das(*a, **k):
        setattr(e, name, echt)
        tut()
        return echt(*a, **k)
    setattr(e, name, erst_das)


def journal_gesperrt(e, was: str = "log_exit"):
    """Verkaeufe (mit "log_entry": Kaeufe) lassen sich nicht eintragen, ein anderes Programm hat die Datenbank gesperrt. Rueckgabe: damit geht es wieder."""
    echt = getattr(e.journal, was)

    def gesperrt(*a, **k):
        raise sqlite3.OperationalError("database is locked")
    setattr(e.journal, was, gesperrt)
    return lambda: setattr(e.journal, was, echt)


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
    nimmt seinen Stop weg. Gaebe er vorher auf, verkaufte er sie irgendwann. Als Kaufkurs gilt bis dahin der aus dem Depot, nicht der vom Signal"""
    x = kaufsignal()
    x.b.limit_nach_s, x.b.titel[AAA]["kurs"] = 9999.0, 108.2
    x.b.stoere("GET", HISTORIE, 500, mal=9999)
    kurz_davor(x.e.client, "cancel_order", lambda: mensch(x.b, 0.5))
    x.e._tick(x.st)
    assert (trade(x.e, AAA)["quantity"], trade(x.e, AAA)["entry_price"]) == (0.5, 108.2), (trade(x.e, AAA), MELDUNGEN)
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
    assert gemeldet(f"Verkauf {AAA}") == 1 and not gemeldet("Journal-Fehler") and any(m == "DELETE" and pfad.endswith("/777") for _, m, pfad, _ in b.anfragen), MELDUNGEN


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
        assert gemeldet("nur zum Teil ausgeführt") == 1, (kurs, MELDUNGEN)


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


def test_19_teilverkauf_neben_eigenen_kommt_verspaetet_an():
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


def test_20_storno_scheitert_und_der_stop_hat_schon_verkauft():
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


def test_21_kein_stop_solange_ein_verkauf_von_hand_nur_halb_belegt_ist():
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


def test_22_storno_bestaetigt_und_der_stop_hat_trotzdem_verkauft():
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


def test_23_stop_hat_verkauft_und_daneben_liegen_nicht_eingetragene():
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


def test_24_mensch_verkauft_die_des_bots_trotz_stop():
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


def test_25_stop_hat_verkauft_und_die_historie_zeigt_es_erst_nach_einer_halben_stunde():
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


def test_26_verkauf_angenommen_und_das_depot_kommt_leer_an():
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


def test_27_titel_steht_nicht_mehr_auf_der_watchlist():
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


def test_28_teilverkauf_des_stops_und_das_journal_ist_gesperrt():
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


def test_29_zweiter_versuch_laesst_den_stop_des_menschen_liegen():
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


def test_30_kill_switch_mitten_im_durchlauf():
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


def test_31_position_weg_und_kein_stop_gemerkt():
    """Eine Aktie ist aus dem Depot verschwunden, die Historie weiss nichts davon, etwa nach einer Uebernahme. Einen Stop dazu hat der Bot nicht. Nach zehn
    Durchlaeufen schliesst er den Trade. Sonst belegte der fuer immer einen Platz, und der Bot kaufte nichts mehr"""
    b, e = position()
    b.stops(AAA)[0].update(status="CANCELLED", um=UHR.jetzt)
    e.broker_stops.forget(AAA)
    del b.depot[AAA]
    minuten(e, 12)
    assert trade(e, AAA) is None and not verkauft(b), MELDUNGEN


def test_32_verkauf_abgelehnt_und_das_depot_kommt_leer_an():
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


def test_33_trend_ausstieg_wird_am_selben_tag_nachgeholt():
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
def test_34_kaputter_kaufvermerk_haelt_den_stop_nicht_auf():
    """In data/order_unklar.json fehlen Angaben zum vorgemerkten Kauf oder die Uhrzeit, die Datei wurde von Hand bearbeitet. Der Bot kauft nichts, verwaltet
    seine offene Aktie aber weiter: Faellt der Kurs unter den Stop, verkauft er. Sonst braeche jeder Durchlauf an dieser Stelle ab"""
    for sperre in ({"kauf": {"order_id": "1"}}, {"art": "bestand"}, {"art": "bestand", "zeit": 5}, {"art": "bestand", "zeit": "gestern"}):
        b, e = position()
        eintragen(e, {BBB: 1.0})
        e._order_unklar_schreiben({"gesperrt": True, "ticker": BBB, "grund": "Test", **sperre})
        b.titel[AAA]["kurs"] = 94.9
        minuten(e, 1)
        assert verkauft(b) == [1.0] and trade(e, AAA) is None and e._order_unklar_lesen(), (sperre, verkauft(b), trade(e, AAA))


def test_35_keine_verbindung_beim_kauf():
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


def test_36_kauf_storniert_und_die_historie_schweigt():
    """Die Limit-Order kommt nicht zum Zug, der Bot storniert sie. Die Historie antwortet nicht. Liegt auch anderthalb Minuten danach nichts Neues im Depot,
    ist sicher nichts gekauft, und die Kaufsperre geht weg. Sonst kaufte er gar nichts mehr, bis die Historie zurueck ist"""
    x = kaufsignal()
    x.b.limit_nach_s = 99999.0
    x.b.stoere("GET", HISTORIE, 500, mal=99999)
    minuten(x.e, 1, x.st)
    assert x.b.gesendet and x.e._order_unklar_lesen(), x.b.gesendet          # die Order kann im selben Moment noch ausgefuehrt worden sein
    minuten(x.e, 3, x.st)
    assert not x.b.depot and x.e._order_unklar_lesen() is None, x.e._order_unklar_lesen()


def test_37_programm_wird_beendet():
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
    b, e = position()
    e.kill()                                      # der Bot-Thread haengt laenger, als gewartet werden darf: Danach ist die Zeit schon um
    e._thread = SimpleNamespace(join=lambda timeout: UHR.vor(seconds=timeout + 1.5), is_alive=lambda: False)
    assert e.herunterfahren(5.0) is True


# ================================================================ Kauf: Absturz, fehlende Antwort, Sperre
def test_38_mensch_kauft_im_selben_moment_dieselbe_aktie():
    """Waehrend der Kauf des Bots laeuft, kauft ein Mensch fuenf Stueck derselben Aktie. Im Depot liegt dann mehr, als der Bot bestellt hat. Es zaehlt, was
    die Historie zu seiner Order sagt. Antwortet sie nicht, gilt hoechstens die bestellte Menge, und der Bot berichtigt sie, sobald es geht. Sonst stuenden
    Aktien des Menschen im Journal, und der Bot verkaufte sie irgendwann"""
    for was, anteil in (("alles gekauft", 1.0), ("halb gekauft", 0.5), ("nicht gekauft", 0.0), ("in der App storniert", 0.0)):
        for schweigt in (False, True):
            x = kaufsignal()
            x.b.limit_nach_s, x.b.limit_anteil, x.b.titel[AAA]["kurs"] = 1.0 if anteil else 9999.0, anteil, 108.6
            if schweigt:
                x.b.stoere("GET", HISTORIE, 500, mal=9999)

            def kauft():
                UHR.vor(seconds=1)
                x.b._limit_pruefen()
                if was == "in der App storniert":
                    x.b.orders[-1].update(status="CANCELLED", um=UHR.jetzt)
                x.b.titel[AAA]["kurs"] = 109.5
                mensch(x.b, 5.0)
            kurz_davor(x.e.client, "get_position", kauft)
            x.e._tick(x.st)
            bestellt, wo = x.b.gesendet[0][1]["quantity"], (was, "Historie schweigt" if schweigt else "Historie antwortet")
            t = trade(x.e, AAA)
            assert (t and t["quantity"]) == (bestellt if schweigt else round(bestellt * anteil, 6) or None), (wo, t)
            if not schweigt and anteil:
                assert t["entry_price"] == 108.6, (wo, t["entry_price"])
            if not schweigt and anteil == 1.0:
                assert not [m for _, m, _, _ in x.b.anfragen if m == "DELETE"], (wo, "wartet und storniert, obwohl schon alles gekauft ist")
            x.b.stoerungen.clear()
            UHR.vor(minutes=1)
            minuten(x.e, 3, x.st)
            t, soll = trade(x.e, AAA), round(bestellt * anteil, 6)
            assert (t["quantity"] if t else 0.0) == soll and x.b.menge(AAA) == round(5.0 + soll, 6), (wo, t, x.b.depot)
            assert [-o["quantity"] for o in x.b.stops(AAA)] == ([soll] if soll else []) and not verkauft(x.b), (wo, x.b.stops(AAA))
            assert not schweigt or anteil != 0.5 or t["entry_price"] == 108.6, (wo, t["entry_price"])


def test_39_kill_oder_pause_im_letzten_moment_vor_dem_kauf():
    """Jemand drueckt Pause oder den Kill-Switch, waehrend der Bot gerade kauft: direkt vor der Marktorder, oder waehrend Trading 212 die Limit-Order
    ablehnt. Danach geht keine Order mehr raus. Sonst haette der Bot nach dem Kill-Switch wieder eine Aktie, und niemand passte auf sie auf"""
    for art in ("market", "limit"):
        for schalter in ("_stop_event", "_pause_event"):
            x = kaufsignal({"entry_order_type": art})
            druecken = getattr(x.e, schalter).set
            if art == "market":
                kurz_davor(x.e, "_kauf_vormerken", druecken)
            else:
                x.b.stoere("POST", "/limit", lambda: druecken() or httpx.Response(400, json={"code": "limit-orders-not-allowed"}))
            x.e._tick(x.st)
            assert not x.b.depot and not [a for a, _ in x.b.gesendet if a == "market"] and not x.e._order_unklar_lesen(), (art, schalter, x.b.gesendet)


def test_40_kauf_angenommen_und_in_der_app_storniert():
    """Trading 212 nimmt den Kauf an, und ein Mensch storniert ihn in der App. Der Bot kann ihn dann nicht mehr selbst stornieren. Es kommt kein Trade ins
    Journal, auch keiner ueber null Stueck: Der belegte den einzigen Platz. Drueckt jemand den Kill-Switch, wartet der Bot nicht weiter auf den Kauf,
    sondern storniert ihn sofort"""
    x = kaufsignal()
    x.b.limit_nach_s = 9999.0
    kurz_davor(x.e.client, "get_position", lambda: x.b.orders[-1].update(status="CANCELLED", um=UHR.jetzt))
    minuten(x.e, 1, x.st)
    assert trade(x.e, AAA) is None and len(x.b.gesendet) == 1, (trade(x.e, AAA), x.b.gesendet)
    minuten(x.e, 2, x.st)
    assert trade(x.e, AAA) is None and x.e._order_unklar_lesen() is None, x.e._order_unklar_lesen()
    x = kaufsignal()
    x.b.limit_nach_s = 9999.0
    kurz_davor(x.e.client, "get_position", x.e._stop_event.set)
    x.e._tick(x.st)
    zeiten = {methode: um for um, methode, _, _ in x.b.anfragen if methode in ("POST", "DELETE")}
    assert zeiten["DELETE"] - zeiten["POST"] < 10.0, zeiten


def test_41_absturz_nach_dem_kauf():
    """Der Bot kauft und stuerzt ab, bevor der Kauf im Journal steht. Dort stehen aeltere Trades, einer davon aus dem Trockenlauf ohne Order-Nummer. Im Depot
    liegt noch eine andere Aktie, und bis zum Neustart kauft ein Mensch vielleicht dieselbe dazu. Der Bot traegt genau seinen Kauf nach, zum Kurs seiner
    Order, und setzt dafuer den Stop. Sonst laege seine Aktie ohne Stop im Depot"""
    for ohne_antwort in (False, True):
        for dazu in (0.0, 5.0):
            MELDUNGEN.clear()
            x = kaufsignal()
            x.b.neu(CCC, 50.0)
            x.b.depot[CCC] = [0.5, 50.0]
            for nr in ("77", None):
                x.e.journal.log_entry(ticker="BBB_US_EQ", yf_symbol="BBB", quantity=3.0, entry_price=100.0, entry_reason="frueher", stop_loss=95.0,
                                      take_profit=110.0, t212_entry_order_id=nr, entry_time="2026-01-05T15:00:00+00:00")
                x.e.journal.log_exit(x.e.journal.get_open_trade_for_ticker("BBB_US_EQ")["id"], exit_price=101.0, t212_exit_order_id=None, exit_reason="frueher")
            if ohne_antwort:
                x.b.stoere("POST", "/limit", "antwort_weg")
                for pfad in (OFFENE, HISTORIE):
                    x.b.stoere("GET", pfad, 500, mal=99)
                x.e._tick(x.st)
                x.b.stoerungen.clear()
            else:
                kurz_davor(x.e, "_kauf_ins_journal", absturz)
                fehler(KeyboardInterrupt, x.e._tick, x.st)
            assert trade(x.e, AAA) is None and x.b.depot[AAA][0] > 0
            if dazu:
                x.b.titel[AAA]["kurs"] = 109.5
                mensch(x.b, dazu)
            UHR.vor(minutes=1)
            e = bot(x.b, kurse=x.k, einstellungen=x.st, watchlist=x.wl, ordner=x.e.ordner)
            auf = journal_gesperrt(e, "log_entry")
            minuten(e, 1, x.st)
            assert not gemeldet("nachgetragen"), MELDUNGEN
            auf()
            minuten(e, 2, x.st)
            t, soll = trade(e, AAA), x.b.orders[0]["quantity"]
            assert t and t["quantity"] == soll and nah(t["entry_price"], 108.5), (ohne_antwort, dazu, t, MELDUNGEN)
            assert [-o["quantity"] for o in x.b.stops(AAA)] == [soll] and gemeldet("nachgetragen") == 1, (ohne_antwort, dazu, x.b.stops(AAA))


def test_42_antwort_auf_den_kauf_fehlt_und_die_order_liegt_noch_da():
    """Beim Kauf fehlt die Antwort, auch die offenen Orders sind nicht abrufbar. Die Order ist angekommen, aber noch nicht ausgefuehrt. Der Bot findet sie im naechsten Durchlauf und storniert sie, sonst
    kaufte sie irgendwann am Tag, lange nach dem Signal. Danach ist die Kaufsperre wieder weg. Die Kauforder eines Menschen im selben Titel bleibt liegen"""
    x = kaufsignal()
    x.b.limit_nach_s = 9999.0
    x.b.stoere("POST", "/limit", "antwort_weg")
    x.b.stoere("GET", OFFENE, 500, mal=99)
    x.e._tick(x.st)
    x.b.stoerungen.clear()
    assert x.b._neue_order("LIMIT", {"ticker": AAA, "quantity": 3.0, "limitPrice": 90.0}).status_code == 200
    assert x.e._order_unklar_lesen() and [o["status"] for o in x.b.orders] == ["NEW", "NEW"], x.b.orders
    UHR.vor(minutes=1)
    minuten(x.e, 3, x.st)
    assert [o["status"] for o in x.b.orders[:2]] == ["CANCELLED", "NEW"] and x.e._order_unklar_lesen() is None, (x.b.orders, x.e._order_unklar_lesen())


def test_43_erinnerung_an_die_kaufsperre():
    """Solange nichts gekauft werden darf, erinnert der Bot daran: alle 24 Stunden, wenn unbekannte Aktien im Depot liegen, alle 6, wenn ein Kauf unklar ist.
    Dann sagt er auch, ob in dem Titel etwas liegt, das niemandem gehoert. Stimmt die Zahl nicht, gibt ein Mensch die Sperre frei, und eine gekaufte Aktie bleibt
    ohne Stop. Laesst sich die Sperre nicht speichern, gilt sie trotzdem, und der Bot holt es nach: Ohne Datei koennte sie niemand freigeben"""
    b, e = position(2.0)
    e._kaufsperre_setzen(AAA, "Bei Trading 212 liegen 5 Stück", art="bestand")
    for _ in range(51):
        UHR.vor(hours=1)
        assert e._order_unklar_sperre(S, [])
    assert [text for titel, text in MELDUNGEN if "Einstiege gesperrt" in titel] == ["Bei Trading 212 liegen 5 Stück"] * 2, MELDUNGEN
    for titel, eigene, im_depot, erwartet in ((AAA, {}, 2.0, "keine unbekannte Position"), (AAA, {}, 3.0, "liegen 1 Stück OHNE"), (AAA, {AAA: 3.0}, 5.0, "keine unbekannte Position"),
                                              (AAA, {AAA: 2.0}, 5.0, "liegen 1 Stück OHNE"), ("BBB_US_EQ", {}, 1.0, "liegen 1 Stück OHNE")):
        b, e = position(2.0)
        eintragen(e, eigene)
        b.neu("BBB_US_EQ", 50.0)
        b.depot[titel] = [im_depot, 50.0]
        e._kaufsperre_setzen(titel, "Test")
        for _ in range(7):
            UHR.vor(hours=1)
            assert e._order_unklar_sperre(S, e.client.get_portfolio())
        texte = [text for t, text in MELDUNGEN if "Einstiege gesperrt" in t]
        assert len(texte) == 1 and erwartet in texte[0], (titel, eigene, im_depot, texte)
    b, e = position()
    datei, echt = e.ordner / "order_unklar.json", state_file.schreiben

    def voll(*a, **k):
        raise OSError("Platte voll")
    state_file.schreiben = voll
    try:
        assert not e._kaufsperre_setzen(AAA, "Test") and e._order_unklar_sperre(S, []) and not datei.exists()
    finally:
        state_file.schreiben = echt
    assert e._order_unklar_sperre(S, []) and datei.exists()
    datei.unlink()
    assert not e._order_unklar_sperre(S, [])


def test_44_unbekannte_aktien_die_zeile_fuer_die_datei():
    """Neben den 2 Aktien des Bots liegen 3, die niemand eingetragen hat. In der Meldung steht die fertige Zeile fuer data/eigene_bestaende.json mit genau 3.
    Wer sie mit einer zu grossen Zahl speichert, nimmt dem Bot seine Aktien weg: Er verkaufte sie dann auch am Stop nicht mehr"""
    b, e = position(2.0, watchlist=[{"yf_symbol": "AAA", "t212_ticker": AAA, "name": "AAA", "market": "US"}])
    b.depot[AAA][0] += 3.0
    minuten(e, 3)
    assert any('{"AAA_US_EQ": 3.0}' in text for _, text in MELDUNGEN) and e._order_unklar_lesen()["art"] == "bestand", MELDUNGEN


# ================================================================ Mehrere Titel, Kill-Switch mit Hindernissen
def zwei_titel(menge: float = 2.0):
    """Der Bot haelt AAA und BBB, je `menge` Aktien, fuer beide liegt ein Stop im Markt. Ein Mensch hat 7 Aktien von CCC."""
    b, e = position(menge)
    kaufe(e, b, BBB, menge, 100.0, 95.0)
    b.neu(CCC, 50.0)
    b.depot[CCC] = [7.0, 50.0]
    minuten(e, 1)
    assert len(b.stops(AAA)) == len(b.stops(BBB)) == 1
    return b, e


def test_45_titel_fehlt_im_depot_und_daneben_liegen_andere():
    """AAA fehlt eine Viertelstunde lang im Depot, andere Aktien sind zu sehen. Liegt der Stop dazu noch im Markt, sind die Stuecke noch da, und der Trade
    bleibt offen. Sonst naehme der Bot den Stop weg und kaufte die naechste Aktie. Ist auch der Stop weg, traegt er den Trade aus, obwohl noch Geld in
    anderen Aktien steckt, sonst waere der Platz fuer immer belegt. Was ein Mensch in der Zeit von BBB verkauft, traegt er wie immer aus. Drueckt in dem
    Moment jemand den Kill-Switch, bucht der Durchlauf nichts mehr, das macht dann der Kill-Switch"""
    for fall in ("Stop liegt noch", "Stop auch weg", "Kill-Switch"):
        b, e = zwei_titel()
        del b.depot[AAA]
        if fall != "Stop liegt noch":
            b.stops(AAA)[0].update(status="CANCELLED", um=UHR.jetzt)
            b.stoere("GET", OFFENE, lambda: httpx.Response(200, json=[{"id": 9, "ticker": CCC, "type": "LIMIT", "quantity": 1.0}]), mal=999)
        if fall == "Kill-Switch":
            minuten(e, 9)
            e._stop_event.set()
            e._reconcile_journal(e.client.get_portfolio(), S, 350.0)
            assert trade(e, AAA), geschlossen(e)
            continue
        minuten(e, 12)
        assert bool(trade(e, AAA)) == (fall == "Stop liegt noch"), (fall, MELDUNGEN)
        for o in b.stops(BBB):
            o.update(status="CANCELLED", um=UHR.jetzt)
        assert b._neue_order("MARKET", {"ticker": BBB, "quantity": -2.0}).status_code == 200
        minuten(e, 2)
        assert trade(e, BBB) is None and b.menge(CCC) == 7.0, (fall, geschlossen(e), MELDUNGEN)


def test_46_kill_switch_die_zweite_aktie_auch():
    """Bei AAA sendet der Kill-Switch nichts: Der Verkauf ist schon unterwegs, der Stop im Markt hat wohl gerade verkauft, oder das Journal ist nicht lesbar
    und der Stop weg. BBB verkauft er trotzdem. Sonst bliebe sie liegen, und nach dem Kill-Switch passt kein Durchlauf mehr auf sie auf"""
    for fall in ("unterwegs", "Stop hat verkauft", "ohne Journal"):
        b, e = zwei_titel()
        if fall == "unterwegs":
            echt, b._fuehre_aus = b._fuehre_aus, lambda *a: None
            b.titel[AAA]["kurs"] = 94.9
            minuten(e, 1)
            b._fuehre_aus = echt
            b.gesendet.clear()
        else:
            b.historie_nach_s = 9999.0
            b.kurs(AAA, 94.5)
        if fall == "ohne Journal":
            e.journal.get_all_open_trades = journal_kaputt
        r = e.kill()
        assert [(o["ticker"], -o["quantity"]) for art, o in b.gesendet if art == "market"] == [(BBB, 2.0)], (fall, b.gesendet, r)
        assert BBB in r["closed_positions"] and len([x for x in r["errors"] if x.startswith(AAA)]) == 1 and b.menge(CCC) == 7.0, (fall, r)


def journal_kaputt(*a, **k):
    raise sqlite3.DatabaseError("database disk image is malformed")


def test_47_kill_switch_ohne_journal_sagt_was_noch_da_ist():
    """Das Journal ist nicht lesbar. Der Kill-Switch verkauft, was sicher dem Bot gehoert, und nennt den Rest mit Stueckzahl. Was ein Mensch als seins eingetragen
    hat, zaehlt nicht dazu: Sonst verkaufte er in der App seine eigenen Aktien, weil der Bot es ihm gesagt hat"""
    for alles in (False, True):
        b, e = zwei_titel()
        b.neu("DDD_US_EQ", 50.0)
        b.depot["DDD_US_EQ"] = [4.0, 50.0]
        b.depot[AAA][0] += 1.0
        eintragen(e, {"DDD_US_EQ": 4.0, CCC: 5.0, AAA: 1.0})
        e.journal.get_all_open_trades = journal_kaputt
        r = e.kill(liquidate_all=alles)
        text = next(x for x in r["errors"] if "Journal nicht lesbar" in x)
        assert f"sicher dem Bot gehört: {AAA}, {BBB}." in text, r
        assert ("Im Depot liegen noch 2 Stück CCC_US_EQ. Was davon" in text) == (not alles) == ("ob noch etwas liegt" not in text), (alles, text)
        assert not b.depot if alles else b.depot == {AAA: [1.0, 100.0], CCC: [7.0, 50.0], "DDD_US_EQ": [4.0, 50.0]}, (alles, b.depot)
    b, e = position()
    e.journal.get_all_open_trades = journal_kaputt
    text = next(x for x in e.kill()["errors"] if "Journal nicht lesbar" in x)
    assert "ob noch etwas liegt" in text and not b.depot, text


def test_48_kill_switch_nach_unterbrochenem_kauf():
    """Der Bot ist mitten im Kauf abgestuerzt, die Aktie liegt im Depot, aber nicht im Journal. Jemand drueckt den Kill-Switch, und das Depot antwortet nicht
    gleich. Er versucht es noch einmal, findet den Kauf und verkauft ihn mit. Geht dabei oder beim Aufraeumen der Stops etwas schief, verkauft er
    trotzdem und sagt, was er verkauft hat"""
    x = kaufsignal()
    kurz_davor(x.e, "_kauf_ins_journal", absturz)
    fehler(KeyboardInterrupt, x.e._tick, x.st)
    UHR.vor(minutes=1)
    e = bot(x.b, kurse=x.k, einstellungen=x.st, watchlist=x.wl, ordner=x.e.ordner)
    kurz_davor(e, "_kill_kauf_klaeren", lambda: kurz_davor(e.client, "get_portfolio", kaputt))
    r = e.kill()
    assert not x.b.depot and r["closed_positions"] == [AAA], (x.b.depot, r)
    for name in ("_order_unklar_lesen", "_verwaiste_stops_stornieren"):
        b, e = position(2.0)
        kurz_davor(e, name, kaputt)
        r = e.kill()
        assert not b.depot and r["closed_positions"] == [AAA], (name, b.depot, r)


def kaputt(*a, **k):
    raise RuntimeError("kaputt")


def test_49_journal_gesperrt_und_die_naechste_aktie_faellt():
    """Der Stop im Markt hat AAA verkauft, das Journal laesst sich gerade nicht beschreiben. Im selben Durchlauf faellt BBB unter seinen Stop: Der Bot
    verkauft BBB trotzdem. Sonst schuetzte er keine Aktie mehr, solange die Datenbank gesperrt ist. Den Verkauf von AAA traegt er danach nach"""
    b, e = zwei_titel()
    b.kurs(AAA, 94.5)
    b.titel[BBB]["kurs"] = 94.9
    auf = journal_gesperrt(e)
    minuten(e, 1)
    assert [(o["ticker"], -o["quantity"]) for art, o in b.gesendet if art == "market"] == [(BBB, 2.0)] and trade(e, AAA), b.gesendet
    auf()
    minuten(e, 2)
    assert trade(e, AAA) is None and trade(e, BBB) is None and len(verkauft(b)) == 1 and b.depot == {CCC: [7.0, 50.0]}, (b.depot, verkauft(b))


def test_50_trend_ausstieg_waehrend_der_mensch_verkauft():
    """Der Bot will raus, weil der Trend gebrochen ist. In derselben Minute hat ein Mensch von der Aktie verkauft, und es steht noch nicht fest, ob welche des
    Bots dabei waren, oder das Journal laesst sich nicht beschreiben. Der Bot wartet und verkauft in der naechsten Minute. Sonst gaelte der Ausstieg als
    erledigt, und er hielte die Aktie bis zum naechsten Tag"""
    ohne = {**S, "swing_broker_stop_enabled": False}
    for antwort in (None, True):
        b, e, _ = trend_position(BRUCH)
        eintragen(e, {AAA: 3.0})
        b.depot[AAA][0] += 3.0
        b.titel[AAA]["kurs"] = 101.0
        UHR.vor(minutes=1)
        echt = e._handverkauf_buchen
        e._handverkauf_buchen = lambda *a: antwort
        e._tick(ohne)
        assert not verkauft(b) and trade(e, AAA), (antwort, verkauft(b))
        e._handverkauf_buchen = echt
        UHR.vor(minutes=1)
        minuten(e, 1, ohne)
        assert verkauft(b) == [2.0] and trade(e, AAA) is None and b.menge(AAA) == 3.0, (antwort, verkauft(b), b.depot)


def test_51_start_nach_dem_kill_switch():
    """Nach dem Kill-Switch haengt der alte Durchlauf noch in einer Abfrage. Wer jetzt auf Start drueckt, bekommt eine Meldung, und es startet nichts: Zwei
    Durchlaeufe zugleich kauften und verkauften alles doppelt. Kommt waehrend des Wartens noch ein Kill, bleibt der Bot aus. Sonst laeuft er wieder, auch
    eine Pause von vorher gilt nicht mehr, und nach einem Neustart des Programms bleibt es dabei"""
    b, e = position()
    e.kill()
    alt = e._thread = SimpleNamespace(join=lambda timeout: None, is_alive=lambda: True)
    e.start()
    assert e._thread is alt and e._stop_event.is_set() and "alte Durchlauf" in e.state.last_error, e.state.last_error
    b, e = position()
    e.kill()
    alt = e._thread = SimpleNamespace(join=lambda timeout: e.kill(), is_alive=lambda: False)
    e.start()
    assert e._thread is alt and e._stop_event.is_set() and e._letzter_schalter()[0] == "kill"
    b, e = position()
    e._thread = SimpleNamespace(is_alive=lambda: True, join=lambda timeout: UHR.vor(seconds=timeout))
    e.pause()
    ab = UHR.jetzt
    e.start()                                     # laeuft schon, Start heisst dann nur: Pause vorbei
    assert not e._pause_event.is_set() and UHR.jetzt == ab and e.state.last_error is None, e.state.last_error
    b, e = position()
    e.pause()
    e.kill()
    e._run_loop = lambda: None
    e.start()
    assert not e._pause_event.is_set() and not e._stop_event.is_set() and e._letzter_schalter()[0] == "start" and not gemeldet("Pause gilt weiter")


def test_52_schleife_meldet_fehler_und_nimmt_neue_einstellungen():
    """Die Schleife liest vor jedem Durchlauf die Einstellungen neu, auch fuer die Groesse der Kaeufe, und wartet so lange, wie dort steht. Antwortet Trading 212
    dreimal in Folge nicht, meldet sie das einmal, nicht bei jedem Aussetzer. Einen Programmfehler meldet sie sofort. Sonst erfaehrt niemand, dass der
    Bot gerade auf nichts aufpasst"""
    st = {**S, "poll_interval_seconds": 45, "risk_per_trade_pct": 0.5}
    b, e = position(einstellungen=st)
    st["risk_per_trade_pct"], geplant, gewartet = 0.25, ["", "api", "api", "", "api", "api", "api", "api", "fehler"], []

    def durchlauf(settings):
        assert e.risk_manager.settings["risk_per_trade_pct"] == 0.25
        was = geplant.pop(0)
        if not geplant:
            e._stop_event.set()
        if was:
            raise Trading212ApiError("Zeit abgelaufen") if was == "api" else ValueError("kaputt")
    e._tick, e._stop_event.wait = durchlauf, gewartet.append
    e._run_loop()
    assert gewartet == [45] * 9 and [titel.split(": ")[1] for titel, _ in MELDUNGEN] == ["API-Fehler", "Fehler"] and "seit 3 Versuchen" in MELDUNGEN[0][1], (gewartet, MELDUNGEN)


def test_53_der_kauf_steht_erst_nur_in_der_historie():
    """Der Kauf ist ausgefuehrt, das Depot zeigt ihn aber erst nach zwei Minuten. Stornieren geht nicht mehr, und die Historie kennt ihn: Der Bot traegt ihn
    mit dem echten Kurs ein. Mit dem Signalkurs stimmten Gewinn und Ziel nicht"""
    x = kaufsignal()
    x.b.titel[AAA]["kurs"], x.b.depot_nach_s = 108.6, 120.0
    x.e._tick(x.st)
    t = trade(x.e, AAA)
    assert (t["quantity"], t["entry_price"]) == (x.b.orders[0]["quantity"], 108.6), t


def test_54_historie_schweigt_laenger_als_zehn_minuten():
    """Der Bot hat seine Order storniert, im selben Moment hat ein Mensch eine halbe Aktie gekauft, und die Historie antwortet nicht. Nach zehn Minuten gibt der
    Bot die Kaufsperre frei: Im Depot liegt nichts Neues. Hat er den Trade vorher schon wieder verkauft, loest sich die Sperre, sobald die Historie antwortet.
    Sonst kaufte er nichts mehr, bis jemand die Datei loescht"""
    for verkaufen in (False, True):
        x = kaufsignal()
        x.b.limit_nach_s = 9999.0
        x.b.stoere("GET", HISTORIE, 500, mal=9999)
        kurz_davor(x.e.client, "cancel_order", lambda: mensch(x.b, 0.5))
        x.e._tick(x.st)
        UHR.vor(minutes=1)
        minuten(x.e, 2, x.st)
        assert trade(x.e, AAA)["quantity"] == 0.5 and x.e._order_unklar_lesen()["kauf"]["rest"] is True
        if verkaufen:
            x.k.jetzt["AAA"] = (99.0, 1.0)
            x.b.titel[AAA]["kurs"] = 99.0
            minuten(x.e, 2, x.st)
            assert trade(x.e, AAA) is None and x.e._order_unklar_lesen(), (trade(x.e, AAA), MELDUNGEN)
            x.b.stoerungen.clear()
            minuten(x.e, 1, x.st)
        else:
            minuten(x.e, 10, x.st)
            assert trade(x.e, AAA)["quantity"] == 0.5
        assert x.e._order_unklar_lesen() is None, (verkaufen, x.e._order_unklar_lesen())


def test_55_neustart_gleich_nachdem_der_stop_verschwunden_ist():
    """Der Stop im Markt hat die 2 Aktien des Bots verkauft, die Historie zeigt es erst nach fuenf Minuten. Daneben liegen 3, die niemand eingetragen hat. Der
    Bot wollte selbst verkaufen, fand seinen Stop nicht mehr und wird jetzt neu gestartet. Er weiss trotzdem noch, dass offen ist, was aus dem Stop wurde, und
    wartet auf die Historie. Sonst verkaufte er Aktien des Menschen. Steht in der Datei Unsinn, startet er trotzdem"""
    b, e = position(2.0)
    b.depot[AAA][0] += 3.0
    minuten(e, 2)
    b.historie_nach_s = 300.0
    b.kurs(AAA, 94.5)
    e._tick(S)
    e = bot(b, ordner=e.ordner)
    minuten(e, 7)
    assert not verkauft(b) and [t["exit_price"] for t in geschlossen(e)] == [94.5] and b.menge(AAA) == 3.0, (verkauft(b), geschlossen(e), b.depot)
    e.broker_stops.unklar_merken(BBB, "77")
    assert bot(b, ordner=e.ordner).broker_stops.verschwunden[BBB][0] == "77"
    for unsinn in (7, [1, 2, 3], "x", None, {}):
        (e.ordner / "broker_stops.json").write_text(json.dumps({"_verschwunden": {AAA: unsinn}, BBB: unsinn}), encoding="utf-8")
        assert bot(b, ordner=e.ordner).broker_stops.verschwunden == {}, unsinn


def test_56_etf_modus_und_eine_alte_swing_position():
    """Umgestellt auf den ETF-Modus, eine Aktie aus dem Swing-Modus ist noch offen. Der Bot passt weiter auf ihren Stop auf, kauft aber keine neuen Aktien, auch
    wenn ein Kaufsignal da ist. Im Swing-Modus haette er gekauft"""
    for modus in ("swing", "etf"):
        x = kaufsignal({"strategy_mode": modus, "swing_max_open_positions": 3})
        x.e._etf_modus = lambda: SimpleNamespace(tick=lambda *a: None, freigabe_merken=lambda *a: None, unterwegs=lambda: [], gemerkter_bestand=dict, offene_order_text=list)
        kaufe(x.e, x.b, CCC, 1.0, 100.0, 95.0)
        minuten(x.e, 1, x.st)
        assert len(x.b.kaeufe()) == (1 if modus == "swing" else 0) and trade(x.e, CCC), (modus, x.b.kaeufe())
        x.b.titel[CCC]["kurs"] = 94.9
        x.b.stops(CCC)[0].update(status="CANCELLED", um=UHR.jetzt)
        minuten(x.e, 2, x.st)
        assert trade(x.e, CCC) is None and verkauft(x.b) == [1.0], (modus, verkauft(x.b))


def test_57_unklarer_kauf_wird_nach_fuenf_minuten_gemeldet():
    """Der Bot hat seine Kauforder storniert, die Historie antwortet nicht, und im Depot liegen auf einmal 5 Aktien. Fuenf Minuten lang versucht er es selbst,
    dann sagt er Bescheid. Sonst erfuehre erst nach sechs Stunden jemand, dass der Bot nichts mehr kauft und die Aktien keinen Stop haben"""
    x = kaufsignal()
    x.b.limit_nach_s = 9999.0
    x.b.stoere("GET", HISTORIE, 500, mal=9999)
    x.e._tick(x.st)
    mensch(x.b, 5.0)
    UHR.vor(minutes=1)
    minuten(x.e, 3, x.st)
    assert x.e._order_unklar_lesen() and not gemeldet("Einstiege gesperrt") and x.e._sperr_text is None, (x.e._sperr_text, MELDUNGEN)
    minuten(x.e, 4, x.st)
    assert gemeldet("Einstiege gesperrt") == 1 and gemeldet("liegen 5 Stück OHNE Eintrag") == 1, MELDUNGEN
    assert x.e._sperr_text.startswith("Keine neuen Käufe. Kaufsperre: "), "das steht dann auch im Dashboard"


def test_58_verkauf_abgelehnt_und_die_datei_stimmt_nicht():
    """Der Bot haelt 2. In data/eigene_bestaende.json stehen 3 Aktien des Menschen, er hat aber nur eine oder gar keine. Der Kurs faellt unter den Stop, und
    Trading 212 lehnt den Verkauf erst einmal ab, weil die Aktien noch fuer den Stop reserviert sind. Die 2 sind noch da, also versucht der Bot es weiter. Hielte
    er sie fuer verkauft, laegen sie ohne Stop und ohne Eintrag im Depot. Fehlen wirklich welche, und niemand weiss warum, verkauft er nach zehn Minuten, was dann
    noch ihm gehoert"""
    for seine in (1.0, 0.0):
        b, e = position(2.0, 3.0)
        b.depot[AAA][0] = 2.0 + seine
        UHR.vor(minutes=15)
        minuten(e, 12)
        b.titel[AAA]["kurs"], b.freigabe_s = 94.9, 12.0
        minuten(e, 3)
        assert verkauft(b)[-1:] == [2.0] and b.menge(AAA) == seine and trade(e, AAA) is None, (seine, verkauft(b), b.depot, trade(e, AAA))
    b, e = position(2.0, 1.0)
    b.depot[AAA][0] = 1.5
    for o in b.stops(AAA):
        o.update(status="CANCELLED", um=UHR.jetzt)
    b.titel[AAA]["kurs"] = 94.9
    minuten(e, 14)
    assert b.menge(AAA) == 1.0 and trade(e, AAA) is None, (verkauft(b), b.depot, trade(e, AAA))
    assert not any("waren da" in t["exit_reason"] for t in geschlossen(e)), geschlossen(e)
    for eigene, weg, text in ((1.0, 0.5, "Im Depot liegen 0.5 Stück weniger"), (0.0, 0.5, "Laut Journal gehören dem Bot 2 Stück, davon fehlen im Depot 0.5."),
                              (3.0, 4.5, "Laut Journal gehören dem Bot 2 Stück, davon fehlen im Depot 2.")):
        b, e = position(2.0, eigene)
        b.depot[AAA][0] -= weg
        minuten(e, 14)
        assert gemeldet(text) == gemeldet("fehlen Stücke") == 1 and trade(e, AAA)["quantity"] == 2.0, (eigene, MELDUNGEN)


def test_59_verkauf_in_der_app_storniert():
    """Der Bot will am Stop verkaufen, und die Order wird storniert, bevor sie ausgefuehrt ist. Sobald die Historie das zeigt, verkauft er neu, spaetestens nach
    zwei Minuten, statt zehn Minuten zu warten. So lange laege die Aktie ohne Stop da"""
    b, e = position(2.0)
    b.titel[AAA]["kurs"], echt = 94.9, b._fuehre_aus
    b._fuehre_aus = lambda o, *a: o.update(status="CANCELLED", um=UHR.jetzt)
    minuten(e, 1)
    assert trade(e, AAA) and b.menge(AAA) == 2.0
    b._fuehre_aus = echt
    minuten(e, 2)
    assert verkauft(b) == [2.0, 2.0] and trade(e, AAA) is None and "waren da" not in geschlossen(e)[0]["exit_reason"], (verkauft(b), geschlossen(e))


def test_60_keine_alten_fassungen():
    """Kaufsperre, gemerkte Stops und der zuletzt gedrueckte Knopf haben keine Sicherungskopie. Der Bot naehme sie, sobald die Datei kaputt ist, und hielte sich
    an einen Stand von frueher: „Start“ statt „Kill-Switch“ oder einen Stop, den es nicht mehr gibt"""
    x = kaufsignal()
    minuten(x.e, 2, x.st)
    x.e._thread = SimpleNamespace(is_alive=lambda: True, join=lambda timeout: UHR.vor(seconds=timeout))
    x.e.pause()
    x.e.resume()
    x.e.kill()
    kopien = {p.name for p in x.e.ordner.glob("*.bak*")} - {"konto.json.bak", "equity_guard.json.bak"}
    assert trade(x.e, AAA) is None and len(x.b.kaeufe()) == 1 and not kopien, [p.name for p in x.e.ordner.iterdir()]


def test_61_stop_nachziehen_mit_hindernissen():
    """Der Kurs steigt, und der Bot ersetzt seinen Stop im Markt durch einen hoeheren. Der neue liegt danach sofort da, auch wenn die Historie gerade nicht
    antwortet (niemand sonst haelt den Titel, also muss er nicht nachsehen) oder Trading 212 die Aktien erst nach fuenf Sekunden freigibt und den ersten Versuch
    ablehnt. Auch der zweite Versuch ist ein Verkauf, kein Kauf. Laesst sich der alte nicht stornieren, bleibt er liegen, und das wird gemeldet"""
    for hindernis in ("historie", "freigabe", "storno"):
        b, e = position(2.0)
        minuten(e, 2)
        if hindernis == "historie":
            b.stoere("GET", HISTORIE, 500, mal=99)
        elif hindernis == "freigabe":
            b.freigabe_s = 5.0
        else:
            b.stoere("DELETE", f"/{b.stops(AAA)[0]['id']}", 500, mal=99)
        b.titel[AAA]["kurs"], e._bs_err_notified = 106.0, 0.0
        minuten(e, 1)
        assert bool(gemeldet("Stop im Markt fehlgeschlagen")) == (hindernis == "storno"), (hindernis, MELDUNGEN)
        if hindernis == "storno":
            assert len(b.stops(AAA)) == 1
            continue
        offen = [(o["type"], o["quantity"]) for o in b.orders if o["status"] not in ("FILLED", "CANCELLED", "REJECTED")]
        assert offen == [("STOP", -2.0)] and b.stops(AAA)[0]["stopPrice"] > 95.0, (hindernis, offen, b.stops(AAA))


def test_62_stop_hat_verkauft_und_der_kurs_steigt_wieder():
    """Der Bot haelt 2, ein Mensch ebenfalls 2, hat aber nichts eingetragen. Der Stop im Markt verkauft die 2 des Bots, gleich danach steht der Kurs wieder
    darueber. Im Depot liegen noch genauso viele, wie im Journal stehen, aber es sind die des Menschen. Der Bot weiss aus der Historie oder von Trading 212, dass
    sein Stop verkauft hat, und setzt keinen neuen. Der verkaufte beim naechsten Rueckgang die 2 des Menschen. In den offenen Orders fehlte der Stop vorher schon
    einmal kurz, das zaehlt nicht mehr"""
    for wie in ("abfrage", "storno", "fehlte schon einmal"):
        b, e = position(2.0)
        b.depot[AAA][0] += 2.0
        minuten(e, 1)
        if wie == "fehlte schon einmal":
            b.stoere("GET", OFFENE, lambda: httpx.Response(200, json=[]), mal=1)
        minuten(e, 11)
        assert len(b.stops(AAA)) == 1
        b.historie_nach_s, e._bs_err_notified = {"abfrage": 0.0, "storno": 200.0}.get(wie, 400.0), 0.0
        b.kurs(AAA, 94.5)
        if wie == "storno":
            minuten(e, 1)
        b.titel[AAA]["kurs"] = 96.0
        minuten(e, 8)
        if wie == "abfrage":                      # der Kurs steigt weiter, sonst zoege der Bot den Stop jetzt nach
            b.titel[AAA]["kurs"] = 106.0
            minuten(e, 20)
        assert not b.stops(AAA) and not verkauft(b) and b.menge(AAA) == 2.0, (wie, b.stops(AAA), verkauft(b), b.depot)
        assert not gemeldet("Stop im Markt fehlgeschlagen"), (wie, MELDUNGEN)


def test_63_zwei_titel_und_ein_stop_ist_geloescht():
    """Der Bot haelt AAA und BBB. Ein Mensch loescht in der App den Stop von BBB. Nach fuenf Minuten sieht der Bot nach seinen Stops und setzt ihn neu, egal, wie es
    um den von AAA steht: Er liegt noch, er hat gerade verkauft, er ist spurlos verschwunden, oder die Historie antwortet beim ersten Mal nicht"""
    for aaa in ("liegt", "verkauft", "verschwunden", "keine Antwort"):
        b, e = zwei_titel()
        b.stops(BBB)[0].update(status="CANCELLED", um=UHR.jetzt)
        if aaa == "verkauft":
            depot_hinkt(b, e, 900.0)
            b.kurs(AAA, 94.5)
            b.titel[AAA]["kurs"] = 96.0
        elif aaa != "liegt":
            b.stops(AAA)[0]["status"] = "WEG"
            if aaa == "keine Antwort":
                b.stoere("GET", HISTORIE, 500, mal=1)
        minuten(e, 7)
        assert len(b.stops(BBB)) == 1, (aaa, b.stops(BBB), e.broker_stops.orders)


def test_64_uhr_des_rechners_geht_falsch():
    """Die Uhr geht zehn Minuten nach. Der Bot kauft dann nichts und meldet es, denn das Handelsfenster stimmt nicht, und eine Order ohne Antwort waere nicht
    wiederzufinden. Offene Trades verkauft er trotzdem am Stop. Geht sie wieder richtig, kauft er. Gemeldet wird alle sechs Stunden"""
    x = kaufsignal()
    x.e.client.uhr_abstand = 600.0
    minuten(x.e, 5, x.st)
    assert not x.b.gesendet and gemeldet("Uhr des Rechners geht falsch") == 1 and "Uhr" in x.e.ruhe_grund, (x.b.gesendet, MELDUNGEN)
    x.e.client.uhr_abstand = 3.0
    minuten(x.e, 1, x.st)
    assert len(x.b.kaeufe()) == 1, x.b.gesendet
    b, e = position(2.0)
    e.client.uhr_abstand, b.titel[AAA]["kurs"] = -600.0, 94.9
    minuten(e, 1)
    assert verkauft(b) == [2.0] and trade(e, AAA) is None, (verkauft(b), MELDUNGEN)


def test_65_not_aus_gilt_weiter():
    """Das Konto liegt mehr als 10 % unter seinem Hoch, der Bot kauft nichts mehr. Das sagt er auch nach einem Neustart, einmal am Tag und mit Grund. Ist die
    Datei dazu kaputt, sperrt er zur Sicherheit, schreibt sie neu und sagt warum. Sonst wuesste niemand, warum er nie wieder kauft"""
    def neu(ordner=None):
        return bot(Broker(), **({"ordner": ordner} if ordner else {}))

    def stand(e) -> dict:
        return json.loads((e.ordner / "equity_guard.json").read_text(encoding="utf-8"))
    e = neu()
    e._equity_kill_halt(1000.0, S)
    e = neu(e.ordner)
    assert e._equity_kill_halt(800.0, S) and not stand(e)["halted"] and not MELDUNGEN, "ein einzelner Wert sperrt nur diesen Durchlauf"
    assert e._equity_kill_halt(800.0, S) and stand(e)["grund"] == "Konto mehr als 10 % unter dem Hoch" and gemeldet("NOT-AUS") == 1, (stand(e), MELDUNGEN)
    e = neu(e.ordner)
    MELDUNGEN.clear()
    for _ in range(3):
        assert e._equity_kill_halt(1500.0, S)
        UHR.vor(minutes=1)
    assert gemeldet("Not-Aus gilt weiter") == gemeldet("Konto mehr als 10 % unter dem Hoch. Keine neuen") == len(MELDUNGEN) == 1, MELDUNGEN
    UHR.vor(hours=24)
    assert e._equity_kill_halt(1500.0, S) and len(MELDUNGEN) == 2, MELDUNGEN
    e = neu()
    MELDUNGEN.clear()
    for konto in (1000.0, 1001.0):                # die Sicherung hat danach den ersten Stand
        e._equity_kill_halt(konto, S)
    for inhalt in ("{kaputt", '{"peak": [1]}'):
        (e.ordner / "equity_guard.json").write_text(inhalt, encoding="utf-8")
        assert e._equity_kill_halt(1000.0, S) and stand(e)["halted"] and "unlesbar" in stand(e)["grund"], (inhalt, stand(e))
    assert gemeldet("Not-Aus-Datei unlesbar") == len(MELDUNGEN) == 2, MELDUNGEN


def test_66_tagesstart_von_heute_ist_kaputt():
    """Der Startwert von heute frueh ist nicht lesbar: Heute kauft der Bot nichts mehr, denn er weiss nicht, wie viel er schon verloren hat. Der Durchlauf geht
    trotzdem weiter, sonst waeren die offenen Trades ohne Schutz. Morgen gilt wieder ein neuer Startwert"""
    for kaputt in ({"start": 1000.0}, {"start": None, "grenze_erreicht": False}, {"start": "viel", "grenze_erreicht": False}, None):
        b, e = position(2.0)
        datei = e.ordner / "tagesstart.json"
        heute = json.loads(datei.read_text(encoding="utf-8"))["tag"]
        datei.write_text("{" if kaputt is None else json.dumps(kaputt if "grenze_erreicht" not in kaputt else {"tag": heute, **kaputt}), encoding="utf-8")
        e = bot(b, ordner=e.ordner)
        b.titel[AAA]["kurs"] = 94.9
        minuten(e, 1)
        assert verkauft(b) == [2.0] and e.risk_manager.daily_limit_hit and "Tagesverlust" in e.ruhe_grund, (kaputt, verkauft(b), e.ruhe_grund)
        UHR.vor(days=1)
        minuten(e, 1)
        assert not e.risk_manager.daily_limit_hit and "Tagesverlust" not in e.ruhe_grund, (kaputt, e.ruhe_grund)


def test_67_kill_switch_verkauft_genau_was_dem_bot_gehoert():
    """Kill-Switch, waehrend die Zahlen nicht zusammenpassen: Die Datei des Menschen nennt zu viele Aktien, der Stop im Markt hat eben schon einen Teil verkauft,
    im Depot fehlt eine halbe, oder Journal und Historie sind beide nicht lesbar. Verkauft wird immer nur, was dem Bot gehoert, und zwar alles davon. Was
    uebrig bleibt, steht weiter im Journal und in der Antwort. Nach dem Kill-Switch laeuft kein Durchlauf mehr, der es nachholt"""
    b, e = position(2.0, 3.0)
    UHR.vor(minutes=15)
    b.depot[AAA][0] = 3.0                         # der Mensch hat nur eine, nicht drei
    r = e.kill()
    assert verkauft(b) == [2.0] and b.menge(AAA) == 1.0 and trade(e, AAA) is None and r["closed_positions"] == [AAA], (verkauft(b), b.depot, r)
    b, e = position(2.0)
    minuten(e, 1)
    b._fuehre_aus(b.stops(AAA)[0], 94.72, 0.25)
    r = e.kill()
    teile = sorted((t["quantity"], t["exit_price"]) for t in geschlossen(e))
    assert verkauft(b) == [1.5] and not b.depot and trade(e, AAA) is None and [t[0] for t in teile] == [0.5, 1.5] and teile[0][1] == 94.72, (teile, r)
    b, e = position(2.0, 3.0)
    UHR.vor(minutes=15)
    minuten(e, 1)
    b._fuehre_aus(b.stops(AAA)[0], 94.72, 0.25)
    r = e.kill()
    assert verkauft(b) == [1.5] and b.menge(AAA) == 3.0 and trade(e, AAA) is None, (verkauft(b), b.depot, r)
    b, e = position(2.0)
    minuten(e, 1)
    mensch(b, 3.0)                                # drei eigene, nirgends eingetragen
    b._fuehre_aus(b.stops(AAA)[0], 94.72, 0.25)
    r = e.kill()
    assert verkauft(b) == [1.5] and b.menge(AAA) == 3.0 and trade(e, AAA) is None, (verkauft(b), b.depot, r)
    b, e = position(2.0, 3.0)
    b.depot[AAA][0] = 4.5
    r = e.kill()
    assert verkauft(b) == [1.5] and b.menge(AAA) == 3.0 and trade(e, AAA)["quantity"] == 0.5, (verkauft(b), b.depot, r)
    assert not r["closed_positions"] and "nur 1.5 von 2 Stück verkauft" in r["errors"][0], r
    b, e = position(2.0, 3.0)
    UHR.vor(minutes=15)
    minuten(e, 1)
    e.journal.get_all_open_trades = journal_kaputt
    b.stoere("GET", HISTORIE, 500, mal=99)
    r = e.kill()
    assert verkauft(b) == [2.0] and b.menge(AAA) == 3.0 and AAA in r["closed_positions"], (verkauft(b), b.depot, r)


# ================================================================ Antworten von Trading 212
def test_68_uhrzeit_in_den_antworten():
    """In jeder Antwort von Trading 212 steht dessen Uhrzeit. Geht der Rechner zehn Minuten nach, merkt der Bot es daran und kauft nichts. Steht dort einmal
    Unsinn oder nichts, gilt der letzte Vergleich, und der Durchlauf geht weiter"""
    x = kaufsignal()
    echt, stand = x.b._bearbeite, {"abstand": 600.0}

    def mit_uhrzeit(*a):
        antwort = echt(*a)
        if "text" in stand:
            antwort.headers.update(stand["text"])
        else:
            antwort.headers["date"] = format_datetime(datetime.fromtimestamp(UHR.jetzt + stand["abstand"], timezone.utc), usegmt=True)
        return antwort
    x.b._bearbeite = mit_uhrzeit
    minuten(x.e, 2, x.st)
    assert 595 < x.e.client.uhr_abstand < 605 and not x.b.gesendet and gemeldet("Uhr des Rechners geht falsch"), (x.e.client.uhr_abstand, x.b.gesendet)
    for text in ({"date": "gestern"}, {}):
        stand["text"] = text
        minuten(x.e, 1, x.st)
        assert 595 < x.e.client.uhr_abstand < 605 and not x.b.gesendet, (text, x.e.client.uhr_abstand)
    del stand["text"]
    stand["abstand"] = 0.0
    minuten(x.e, 1, x.st)
    assert abs(x.e.client.uhr_abstand) < 2 and len(x.b.kaeufe()) == 1, (x.e.client.uhr_abstand, x.b.gesendet)


def test_69_halbe_antworten():
    """Trading 212 schickt ein Depot, in dem ein Titel oder eine Stueckzahl fehlt, oder etwas ganz anderes als eine Liste. Das ist ein Fehler, kein leeres
    Depot. Sonst hielte der Bot seine Aktie fuer verkauft, naehme den Stop weg und kaufte die naechste"""
    b, e = position(2.0)
    for depot in ([{"quantity": 2.0}], [{"ticker": AAA}], [{"instrument": {}, "quantity": 2.0}], [{"ticker": AAA, "quantity": "viel"}], {"ticker": AAA}, "weg"):
        b.stoere("GET", DEPOT, lambda: httpx.Response(200, json=depot), mal=1)
        assert "unbekanntem Format" in (text := str(fehler(Trading212ApiError, e.client.get_portfolio))) or "ohne Titel" in text, (depot, text)
    for konto in ("weg", ["weg"], {"free": 5.0}, {"cash": {"availableToTrade": 5.0}}):
        b.stoere("GET", "/equity/account/cash", lambda: httpx.Response(200, json=konto), mal=1)
        fehler(Trading212ApiError, e.client.get_account_cash)


def test_70_die_richtige_order_in_der_historie():
    """Der Bot sucht in der Historie eine Order, deren Nummer er nicht kennt. Zu spaete, stornierte und schon gebuchte ueberspringt er. Laeuft die neueste passende
    noch, wartet er, statt eine aeltere dafuer zu halten. Der Preis darf gerundet sein, mehr nicht. Schickt Trading 212 eine Zeile je Teilausfuehrung, zaehlen
    alle zusammen. Sonst buchte er einen Trade mit einer fremden Order aus oder verkaufte noch einmal"""
    def um(minute: int) -> float:
        return datetime(2026, 12, 28, 10, minute, tzinfo=timezone.utc).timestamp()

    def order(nr: int, minute: int, status: str = "FILLED", stueck=-2.0, kurs=100.0, **felder) -> dict:
        voll = status == "FILLED"
        return {"order": {"id": nr, "ticker": AAA, "type": "MARKET", "quantity": -2.0, "side": "SELL", "status": status, "filledQuantity": stueck if voll else 0.0,
                          "createdAt": f"2026-12-28T10:{minute:02d}:00Z", **felder}, **({"fill": {"quantity": stueck, "price": kurs}} if voll else {})}

    def suche(*zeilen, **k):
        c = SimpleNamespace(get_order_history=lambda limit: {"items": list(zeilen)})
        return order_ausgang(c, **({"ticker": AAA, "menge": -2.0, "seit": um(1), "bis": um(10), "nur_ausgefuehrt": True} | k))
    alle_orders = [order(5, 20), order(4, 8, "CANCELLED"), order(3, 6), order(2, 5), order(1, 0)]
    assert suche(*alle_orders, ohne={"3"}).order_id == "2" and suche(*alle_orders, ohne={"3", "2"}) is None
    assert suche(*alle_orders, nur_ausgefuehrt=False).order_id == "4" and suche(*alle_orders, nur_ausgefuehrt=False).menge == 0
    assert suche(order(7, 9, "CONFIRMED"), order(3, 6), nur_ausgefuehrt=False) is None
    teile = suche(order(8, 5, stueck=-0.5, kurs=10.0), order(8, 5, stueck=-1.5, kurs=20.0))
    assert teile.menge == 2.0 and nah(teile.eintrag["fill"]["price"], 17.5), teile
    ohne_kurs = suche(order(8, 5, stueck=-0.5, kurs=10.0), order(8, 5, stueck=-1.5, kurs=None))
    assert ohne_kurs.menge == 2.0 and nah(ohne_kurs.eintrag["fill"]["price"], 10.0), ohne_kurs
    assert suche(order(8, 5, stueck=-0.5, kurs=None), order(8, 5, stueck=-1.5, kurs=None)).menge == 2.0
    for gesendet, dort, passt in ((5.004, 5.0, "yes"), (1500.3, 1500.0, "yes"), (1500.0, 1501.0, "no"), (5.0, 5.01, "no")):
        o = {"ticker": AAA, "type": "LIMIT", "side": "BUY", "quantity": 1.0, "limitPrice": dort, "createdAt": "2026-12-28T10:05:00Z"}
        assert Trading212Client._order_matches(o, "LIMIT", {"ticker": AAA, "quantity": 1.0, "limitPrice": gesendet}, um(1)) == passt, (gesendet, dort)


def test_71_stueckelung_laesst_sich_nicht_speichern():
    """Der Bot will 1,55 Aktien verkaufen, Trading 212 erlaubt nur noch eine Nachkommastelle und lehnt ab. Der Bot sendet 1,5. Das klappt auch, wenn er sich die
    Stellen nicht merken kann, weil die Datei woanders offen ist. Sonst scheiterte jeder Verkauf und die Aktien laegen ohne Stop da"""
    b, e = position(1.55)
    b.titel[AAA].update(schritt=0.1, kurs=94.9)
    datei = e.client.stueckelung_datei
    datei.unlink(missing_ok=True)
    datei.mkdir()
    minuten(e, 1)
    assert verkauft(b) == [1.55, 1.5] and b.menge(AAA) == 0.05, (verkauft(b), b.depot)


def keine_antwort():
    raise Trading212ApiError("Trading 212 antwortet nicht")


def test_72_waehrung_unbekannt():
    """Kennt der Bot die Waehrung einer Aktie nicht, rechnet er mit der Umtauschgebuehr, lieber zu teuer als zu billig. Die Waehrung des Kontos fragt er einmal,
    ohne Antwort gilt Euro"""
    b, e = position()
    c = e.client
    assert c.is_fx_trade(AAA) and c.get_account_currency() == "EUR"
    for angaben, gebuehr in (({"currencyCode": "eur"}, False), ({"currencyCode": "USD"}, True), ({}, True), (None, True), (kaputt, True)):
        c.get_instrument_metadata = angaben if callable(angaben) else lambda ticker: angaben
        assert c.is_fx_trade(AAA) is gebuehr, angaben
    for konto, waehrung in ({"currencyCode": "gbp"}, "GBP"), ({}, "EUR"), (None, "EUR"):
        c._account_currency = None
        c.get_account_info = (lambda: konto) if konto is not None else keine_antwort
        assert c.get_account_currency() == waehrung and c.get_account_currency() == waehrung, konto


def test_73_verkauf_in_der_historie():
    """Dass eine Order ein Verkauf war, steht in der Historie zweimal: als Seite und als Minuszeichen. Fehlt eins davon, gilt das andere. Sonst zaehlte ein Verkauf
    des Menschen als Kauf. Eine Uhrzeit ohne Zeitzone ist UTC, nicht die Zeit des Rechners"""
    for order in ({"side": "SELL", "quantity": 2.0}, {"quantity": -2.0}, {"side": "SELL", "quantity": -2.0}):
        zeile = {"id": 1, "ticker": AAA, "status": "FILLED", "filledQuantity": 2.0, "creationTime": "2026-07-10T15:00:00", **order}
        gefunden, vollstaendig = orders_laut_historie(SimpleNamespace(get_order_history=lambda limit: {"items": [{"order": zeile}]}), AAA, 0.0)
        assert vollstaendig and [(ausgang.menge, bestellt, wann) for ausgang, bestellt, wann in gefunden] == [
            (2.0, -2.0, datetime(2026, 7, 10, 15, tzinfo=timezone.utc).timestamp())], (order, gefunden)


# ================================================================ Order ohne Antwort, Trockenlauf, unbekannte Aktien, alte Daten
def test_74_verkauf_ohne_antwort_und_der_kurs_steigt_wieder():
    """Der Bot haelt 2, ein Mensch 3 und hat nichts eingetragen. Der Bot verkauft am Stop, die Antwort bleibt aus, und die Historie zeigt den Verkauf erst nach
    fuenf oder erst nach sechzehn Minuten. Gleich danach steht der Kurs wieder ueber dem Stop. Im Depot liegen 3, mehr als im Journal stehen. Bis die Historie
    es klaert, sendet der Bot nichts und setzt auch keinen neuen Stop, denn der laege auf den 3 des Menschen. Kam der Verkauf dagegen nie an, sendet er ihn nach
    zwei Minuten neu, oder er setzt nach zehn Minuten einen neuen Stop, falls der Kurs wieder darueber steht"""
    for still in (5, 16):
        b, e = position(2.0)
        b.depot[AAA][0] += 3.0
        minuten(e, 12)
        b.historie_nach_s, b.titel[AAA]["kurs"] = still * 60.0, 94.9
        b.stoere("POST", "/equity/orders/market", "antwort_weg")
        minuten(e, 1)
        b.titel[AAA]["kurs"] = 96.0
        for minute in range(still - 2):
            minuten(e, 1)
            assert verkauft(b) == [2.0] and not b.stops(AAA) and trade(e, AAA), (still, minute, verkauft(b), b.stops(AAA))
        minuten(e, 4)
        assert verkauft(b) == [2.0] and not b.stops(AAA) and b.menge(AAA) == 3.0, (still, b.depot, b.stops(AAA))
        assert [t["exit_price"] for t in geschlossen(e)] == [94.9], (still, geschlossen(e))
    b, e = position(2.0)
    b.titel[AAA]["kurs"] = 94.9
    b.stoere("POST", "/equity/orders/market", "verschluckt")
    minuten(e, 1)
    b.titel[AAA]["kurs"] = 96.0
    minuten(e, 14)
    assert verkauft(b) == [2.0] and trade(e, AAA) and [o["quantity"] for o in b.stops(AAA)] == [-2.0], (verkauft(b), b.stops(AAA))
    b, e = position(2.0, 3.0)
    UHR.vor(minutes=15)
    minuten(e, 1)
    b.titel[AAA]["kurs"] = 94.9
    b.stoere("POST", "/equity/orders/market", "verschluckt")
    minuten(e, 3)
    assert verkauft(b) == [2.0, 2.0] and b.menge(AAA) == 3.0 and trade(e, AAA) is None, (verkauft(b), b.depot)


def test_75_trockenlauf_ruehrt_bei_trading_212_nichts_an():
    """Der Trockenlauf wird eingeschaltet, waehrend im Journal ein Trade offen ist und zwei Stops im Markt liegen, einer davon ohne Trade. Der Kurs faellt unter
    den Stop: Der Bot traegt den Verkauf nur ein. Er sendet und storniert nichts, auch nicht mit dem Kill-Switch"""
    for knopf in (False, True):
        b, e = zwei_titel()
        e.journal.log_exit(trade(e, BBB)["id"], exit_price=100.0, exit_reason="Test", t212_exit_order_id=None)
        e.dry_run, b.titel[AAA]["kurs"] = True, 94.9
        b.anfragen.clear()
        if knopf:
            e.kill(liquidate_all=True)
        minuten(e, 3)
        assert not [a for a in b.anfragen if a[1] != "GET"] and len(b.stops()) == 2 and trade(e, AAA) is None, (knopf, [a for a in b.anfragen if a[1] != "GET"])


def test_76_unbekannte_aktien_im_depot():
    """Auf der Watchlist stehen AAA und BBB, der Bot haelt keine davon. Ein Mensch kauft beide in der App und traegt nichts ein. Beim zweiten Mal sperrt der Bot
    seine Kaeufe und meldet es, einmal. Kauft der Mensch nach, nennt die Sperre die neue Zahl. Sie loest sich, wenn er die Aktien eintraegt oder verkauft. Ein
    alter Eintrag von vorher reicht nicht, und fehlen sie nur einmal in der Antwort, bleibt sie auch"""
    x = kaufsignal({"equity_kill_pct": 0.0, "daily_drawdown_limit_pct": 99.0})      # der Kontowert springt hier mit dem Depot
    b, e = x.b, x.e
    b.neu(BBB, 100.0)
    e.watchlist_getter = lambda: x.wl + [{"yf_symbol": "BBB", "t212_ticker": BBB, "market": "US"}]
    ab_in = lambda titel, menge: b.depot.update({titel: [menge, 100.0]})

    def sperre() -> str:
        return (e._order_unklar_lesen() or {}).get("grund") or ""
    eintragen(e, {AAA: 1.0})
    UHR.vor(minutes=20)
    ab_in(AAA, 3.0), ab_in(BBB, 2.0)
    minuten(e, 1, x.st)
    assert not sperre() and not b.gesendet
    minuten(e, 4, x.st)
    assert f"liegen 3 Stück {AAA}" in sperre() and gemeldet("unbekannte Stücke") == 1 and not b.gesendet, (sperre(), MELDUNGEN)
    ab_in(AAA, 4.0)
    minuten(e, 1, x.st)
    assert f"liegen 4 Stück {AAA}" in sperre() and gemeldet("unbekannte Stücke") == 1, (sperre(), MELDUNGEN)
    del b.depot[BBB]
    for aussetzer in ({}, {AAA: [1.0, 100.0]}):
        alles, b.depot = b.depot, aussetzer
        minuten(e, 1, x.st)
        b.depot = alles
        assert sperre() and not b.gesendet, ("ein Aussetzer loest keine Sperre", aussetzer)
        minuten(e, 1, x.st)
    eintragen(e, {AAA: 3.0})
    minuten(e, 3, x.st)
    assert f"liegen 4 Stück {AAA}" in sperre() and gemeldet("unbekannte Stücke") == 1, ("eine zu wenig eingetragen", sperre(), MELDUNGEN)
    eintragen(e, {AAA: 4.0})
    minuten(e, 1, x.st)
    assert not sperre() and not b.gesendet, sperre()
    ab_in(BBB, 2.0)
    minuten(e, 3, x.st)
    assert f"liegen 2 Stück {BBB}" in sperre() and gemeldet("unbekannte Stücke") == 2, (sperre(), MELDUNGEN)
    b.depot.clear()
    eintragen(e, {})
    minuten(e, 4, x.st)
    assert sperre() and not b.gesendet, sperre()
    minuten(e, 3, x.st)
    assert not sperre() and len(b.kaeufe()) == 1, (sperre(), b.gesendet, e.ruhe_grund)


def test_77_aktiensplit_und_danach_fehlt_eine():
    """Aus 2 Aktien zu 100 werden durch einen Split 4 zu 50, das Journal zieht mit. Danach fehlt im Depot eine, niemand weiss warum. In der Historie steht der Kauf
    noch mit 2 Stueck. Daraus darf der Bot nicht schliessen, dass er nur 2 gekauft hat, sonst vergaesse er die anderen"""
    b, e = position(2.0)
    assert b._neue_order("MARKET", {"ticker": AAA, "quantity": 2.0}).status_code == 200
    b.orders[-1]["id"] = int(trade(e, AAA)["t212_entry_order_id"])      # so steht der Kauf des Bots in der Historie
    for o in b.stops(AAA):
        o.update(status="CANCELLED", um=UHR.jetzt)
    b.depot[AAA], b.titel[AAA]["kurs"] = [4.0, 50.0], 50.0
    minuten(e, 1)
    assert trade(e, AAA)["quantity"] == 4.0 and nah(trade(e, AAA)["stop_loss"], 47.5) and gemeldet("Aktiensplit") == 1, dict(trade(e, AAA))
    b.depot[AAA][0] = 3.0
    minuten(e, 12)
    assert trade(e, AAA)["quantity"] == 4.0 and not verkauft(b) and gemeldet("davon fehlen im Depot 1.") == 1, (dict(trade(e, AAA)), MELDUNGEN)


def test_78_alte_tageskerzen():
    """Yahoo schickt fuer AAA nur Kerzen bis zur Vorwoche. Darauf kauft der Bot nichts, und er verkauft auch nichts, obwohl die letzte Kerze einen Trendbruch
    zeigt: Vielleicht ist die Aktie laengst wieder gestiegen. Die anderen Aktien der Watchlist prueft er trotzdem und kauft BBB"""
    x = kaufsignal({"swing_rs_top_pct": 100.0}, namen=("AAA", "BBB"))
    x.k.tage["AAA"] = kerzen(list(x.k.tage["AAA"]["close"]), bis="2026-03-02")
    minuten(x.e, 3, x.st)
    assert [o["ticker"] for o in x.b.kaeufe()] == [BBB] and "SKIP" in str(x.e.state.last_signals[AAA]), (x.b.gesendet, x.e.state.last_signals)
    b, e, k = trend_position(kerzen(BRUCH, bis="2026-03-02"), "14:55")
    minuten(e, 10)
    assert trade(e, AAA) and not verkauft(b) and gemeldet(f"Trend-Ausstieg {AAA} heute nicht geprüft") == 1, (verkauft(b), MELDUNGEN)


def test_79_mensch_verkauft_und_kauft_gleich_zurueck():
    """Der Mensch loescht den Stop des Bots, verkauft dessen 2 Aktien zum Teil in zwei Schritten und kauft sie gleich zurueck. Die Historie zeigte erst einen
    Schritt, also hat der Bot noch nichts ausgetragen. Jetzt passt wieder alles: Der Trade laeuft weiter, ein neuer Stop liegt nach spaetestens zehn Minuten im
    Markt und steigt mit dem Kurs. Sonst bliebe die Position bis zum naechsten Neustart ohne Stop im Markt"""
    b, e = position(2.0)
    minuten(e, 2)
    b.historie_nach_s = 60.0
    mensch(b, -1.0)
    UHR.vor(seconds=40)
    mensch(b, -0.5)
    UHR.vor(seconds=25)
    e._tick(S)
    assert trade(e, AAA)["quantity"] == 2.0 and not b.stops(AAA), (dict(trade(e, AAA)), b.stops(AAA))
    mensch(b, 1.5)
    b.titel[AAA]["kurs"] = 101.0
    minuten(e, 10)
    assert trade(e, AAA)["quantity"] == 2.0 and [o["quantity"] for o in b.stops(AAA)] == [-2.0], (dict(trade(e, AAA)), b.stops(AAA))
    b.titel[AAA]["kurs"] = 106.0
    minuten(e, 3)
    assert b.stops(AAA)[0]["stopPrice"] > 95.0 and not verkauft(b), b.stops(AAA)


def test_80_zweimal_von_hand_verkauft():
    """Der Mensch verkauft die Aktien des Bots von Hand, und einen Tag spaeter kauft der Bot dieselbe Aktie wieder. Auch die verkauft der Mensch. Beide Verkaeufe
    stehen mit ihrem echten Kurs im Journal. Zaehlte der erste beim zweiten Mal noch mit, haette der Bot fuer den zweiten keinen Beleg"""
    b, e = position(2.0)
    minuten(e, 1)
    mensch(b, -1.0), mensch(b, -1.0)
    minuten(e, 7)
    assert [(t["quantity"], t["exit_price"]) for t in geschlossen(e)] == [(2.0, 100.5)], geschlossen(e)
    assert gemeldet("von Hand verkauft") == 1 and not gemeldet("zum Teil") + gemeldet("Die übrigen"), MELDUNGEN      # es ist nichts uebrig
    UHR.vor(days=2)
    kaufe(e, b, AAA, 2.0, 100.0, 95.0)
    minuten(e, 2)
    b.titel[AAA]["kurs"] = 103.0
    mensch(b, -1.0), mensch(b, -1.0)
    minuten(e, 7)
    zeilen = [(t["quantity"], t["exit_price"], t["exit_price_source"]) for t in geschlossen(e)]
    assert zeilen == [(2.0, 103.5, "broker"), (2.0, 100.5, "broker")] and not b.stops(AAA), zeilen


def test_81_verkauf_haengt():
    """Der Bot verkauft am Stop, aber der Handel ist gerade ausgesetzt: Seine Order liegt eine Viertelstunde lang offen beim Broker. Daneben liegen 3 Aktien eines
    Menschen, eingetragen oder nicht, und der Kurs steht wieder ueber dem Stop. Der Bot sendet keinen zweiten Verkauf und legt keinen neuen Stop, sonst gingen am
    Ende auch Aktien des Menschen weg. Danach steht der echte Kurs im Journal"""
    for eingetragen in (0.0, 3.0):
        b, e = position(2.0, eingetragen)
        b.depot[AAA][0] = 5.0
        minuten(e, 12)
        b.titel[AAA]["kurs"], echt = 94.9, b._fuehre_aus
        b._fuehre_aus = lambda *a: None
        minuten(e, 1)
        b.titel[AAA]["kurs"] = 96.0
        for minute in range(15):
            minuten(e, 1)
            assert verkauft(b) == [2.0] and not b.stops(AAA) and trade(e, AAA), (eingetragen, minute, verkauft(b), b.stops(AAA))
        b._fuehre_aus = echt
        echt(next(o for o in b.orders if o["type"] == "MARKET"), 96.5)
        minuten(e, 3)
        assert verkauft(b) == [2.0] and not b.stops(AAA) and b.menge(AAA) == 3.0, (eingetragen, b.depot, b.stops(AAA))
        assert [t["exit_price"] for t in geschlossen(e)] == [96.5], (eingetragen, geschlossen(e))


def test_82_verkauf_ohne_antwort_und_das_depot_hinkt_nach():
    """Der Bot haelt 2, ein Mensch 3 und hat sie eingetragen. Der Bot verkauft, die Antwort bleibt aus, und gleich danach steht der Kurs wieder ueber dem Stop.
    Depot und Historie zeigen den Verkauf nicht, also haelt der Bot ihn nach einer Minute fuer verloren und legt einen neuen Stop. Sobald das Depot die 2 nicht
    mehr zeigt, storniert er ihn. Sonst verkaufte der beim naechsten Rutsch 2 Aktien des Menschen"""
    b, e = position(2.0, 3.0)
    UHR.vor(minutes=15)
    minuten(e, 1)
    b.historie_nach_s, b.titel[AAA]["kurs"] = 600.0, 94.9
    b.stoere("POST", "/equity/orders/market", "antwort_weg")
    echt, bis = e.client.get_portfolio, UHR.jetzt + 100.0
    alt = lambda: [SimpleNamespace(ticker=AAA, quantity=5.0, average_price=100.0, current_price=b.titel[AAA]["kurs"], ppl=0.0)]
    e.client.get_portfolio = lambda: alt() if UHR.jetzt < bis else echt()
    minuten(e, 1)
    b.titel[AAA]["kurs"] = 96.0
    minuten(e, 2)
    assert not b.stops(AAA) and trade(e, AAA), b.stops(AAA)
    b.kurs(AAA, 94.5)
    minuten(e, 12)
    assert verkauft(b) == [2.0] and b.menge(AAA) == 3.0 and [t["exit_price"] for t in geschlossen(e)] == [94.9], (verkauft(b), b.depot, geschlossen(e))


def test_83_kauf_ohne_antwort_und_die_aktien_liegen_schon_da():
    """Auf den Kauf fehlt die Antwort, im Depot liegen die Aktien schon, und die Historie zeigt nichts. In der Kaufsperre steht dann weiter, dass der Kauf ungeklaert
    ist. Stuende dort, der Mensch solle sie als seine eintragen, haette der Bot nie einen Trade dazu, und sie laegen ohne Stop da"""
    x = kaufsignal()
    x.b.historie_nach_s = 600.0
    x.b.stoere("POST", "/equity/orders/limit", "antwort_weg")
    minuten(x.e, 5, x.st)
    sperre = x.e._order_unklar_lesen()
    assert x.b.menge(AAA) and sperre["art"] == "kauf_unklar" and "eigene_bestaende" not in sperre["grund"], (x.b.depot, sperre)


def test_84_minuszeichen_bei_den_eigenen_aktien():
    """In data/eigene_bestaende.json steht -3. Der Bot tut, als stuende da nichts. Rechnete er damit, faende er 3 unbekannte Aktien und kaufte nichts mehr"""
    b, e = position(2.0)
    e.watchlist_getter = lambda: [{"yf_symbol": "AAA", "t212_ticker": AAA, "market": "US"}]
    eintragen(e, {AAA: -3.0})
    minuten(e, 15)
    assert e._order_unklar_lesen() is None and [o["quantity"] for o in b.stops(AAA)] == [-2.0], (e._order_unklar_lesen(), b.stops(AAA))


def test_85_neustart_und_das_journal_ist_unlesbar():
    """Das Programm startet neu, der Bot bleibt aus, und das Journal laesst sich nicht lesen. Dann kommt trotzdem eine Meldung: Vielleicht ist noch etwas offen"""
    _, e = position()
    e.journal.get_all_open_trades = kaputt
    e.ohne_auto_start()
    assert gemeldet("bleibt nach dem Neustart aus") == gemeldet("journal.db ist nicht lesbar") == 1, MELDUNGEN


def test_86_unvollstaendige_watchlist_und_fehlende_zeitzonen():
    """In der Watchlist fehlt bei einem Eintrag der Titel bei Trading 212: Die anderen kauft der Bot trotzdem. Kennt der Rechner die Zeitzone der Boerse nicht
    (Windows ohne das Paket tzdata), weiss der Bot nicht, ob sie offen ist, und kauft nichts"""
    uhrzeiten = be._MARKET_SCHEDULES["US"]
    for zone, kaeufe in ((uhrzeiten["timezone"], 1), (None, 0)):
        x = kaufsignal()
        x.e.watchlist_getter = lambda wl=x.wl: [{"yf_symbol": "BBB", "market": "US"}, *wl]
        UHR.stelle("2026-03-10T14:10", timezone.utc)
        be._MARKET_SCHEDULES["US"] = {**uhrzeiten, "timezone": zone}
        try:
            minuten(x.e, 3, x.st)
        finally:
            be._MARKET_SCHEDULES["US"] = uhrzeiten
        assert len(x.b.kaeufe()) == kaeufe and gemeldet("Watchlist fehlerhaft") == 1, (zone, x.b.gesendet, MELDUNGEN)
        MELDUNGEN.clear()


def test_87_aktiensplit_drei_zu_zwei():
    """Aus 2 Aktien zu 100 werden 3 zu 66,67. Auch das ist ein Aktiensplit: Journal und Stop ziehen mit. Sonst laege der Kurs unter dem alten Stop von 95, und
    der Bot verkaufte 2 von 3 ohne Grund"""
    b, e = position(2.0)
    for o in b.stops(AAA):
        o.update(status="CANCELLED", um=UHR.jetzt)
    b.depot[AAA], b.titel[AAA]["kurs"] = [3.0, 66.67], 66.67
    minuten(e, 3)
    assert trade(e, AAA)["quantity"] == 3.0 and nah(trade(e, AAA)["stop_loss"], 95.0 / 1.5) and not verkauft(b), (verkauft(b), geschlossen(e))


# ================================================================ Selten: Datei gesperrt, Neustart, abgelehnter Verkauf
def test_88_not_aus_und_die_datei_war_kurz_gesperrt():
    """Die Datei fuer den Not-Aus laesst sich einmal nicht schreiben, zum Beispiel weil ein anderes Programm sie gerade offen hat. Danach steigt das Konto auf
    1200 und faellt auf 1070, das sind mehr als 10 %. Der Bot muss ab da sperren und gesperrt bleiben. Hielte er am Stand von damals fest, kennte er nur das
    alte Hoch von 1000 und kaufte weiter"""
    e, echt = bot(Broker()), state_file.schreiben

    def gesperrt(datei, *a, **k):
        if "equity_guard" in str(datei):
            state_file.schreiben = echt
            raise PermissionError("Zugriff verweigert")
        return echt(datei, *a, **k)
    state_file.schreiben = gesperrt
    try:
        e._equity_kill_halt(1000.0, S)
    finally:
        assert state_file.schreiben is echt
    assert [e._equity_kill_halt(konto, S) for konto in (1200.0, 1200.0, 1070.0, 1070.0, 1190.0)] == [False, False, True, True, True], MELDUNGEN
    assert gemeldet("NOT-AUS") == 1, MELDUNGEN


def test_89_es_fehlen_aktien_und_der_kurs_faellt_erst_spaeter():
    """Von den 2 Aktien des Bots liegt nur noch eine halbe im Depot, daneben eine des Menschen. Niemand weiss, warum. Eine Viertelstunde spaeter faellt der Kurs
    unter den Stop. Trading 212 lehnt den Verkauf von 2 ab, dann verkauft der Bot die halbe, die noch ihm gehoert. Wollte er weiter 2 verkaufen, kaeme in jedem
    Durchlauf dieselbe Absage, und sein Rest laege ohne Stop da"""
    b, e = position(2.0, 1.0)
    UHR.vor(minutes=15)
    b.depot[AAA][0] = 1.5
    minuten(e, 14)
    assert not verkauft(b) and trade(e, AAA)
    b.titel[AAA]["kurs"] = 94.9
    minuten(e, 3)
    assert verkauft(b) == [2.0, 0.5] and b.menge(AAA) == 1.0 and trade(e, AAA) is None, (verkauft(b), b.depot, trade(e, AAA))


def test_90_neustart_gleich_nach_dem_verkauf():
    """Der Bot verkauft seine 2 Aktien, und bevor der Verkauf im Journal steht, startet das Programm neu. Die Historie zeigt ihn erst nach fuenf Minuten, das
    Depot erst mitten im ersten Durchlauf. Der Bot haelt den Trade also fuer offen, und der Kurs liegt unter dem Stop. Kurz nach einem Start verkauft er neben
    eigenen Aktien eines Menschen aber nur, was ueber dessen Zahl hinausgeht. Sonst ginge die Order durch, und verkauft waeren 2 der 3 Aktien des Menschen"""
    b, e = position(2.0, 3.0)
    UHR.vor(minutes=15)
    minuten(e, 1)
    b.titel[AAA]["kurs"] = 94.9
    e.broker_stops.cancel(AAA)
    UHR.vor(seconds=5)
    e = bot(b, ordner=e.ordner)
    neu, alt = e.client.get_portfolio, e.client.get_portfolio()
    e.client.get_portfolio = lambda: alt
    b.historie_nach_s = 300.0
    b._neue_order("MARKET", {"ticker": AAA, "quantity": -2.0})
    kurz_davor(e, "_verkaufen", lambda: setattr(e.client, "get_portfolio", neu))
    minuten(e, 7)
    assert not verkauft(b) and b.menge(AAA) == 3.0 and [t["exit_price"] for t in geschlossen(e)] == [94.9], (verkauft(b), b.depot, geschlossen(e))


def test_91_verkauft_und_daneben_liegt_der_stop_einer_anderen_aktie():
    """Der Bot verkauft am Stop. Das Depot zeigt es sofort, die Historie erst nach einer halben Minute. Dass noch der Stop einer anderen Aktie offen ist, hat damit
    nichts zu tun: Der Verkauf steht gleich im Journal, und niemand bekommt die Meldung, er sei noch nicht ausgefuehrt"""
    b, e = position(2.0)
    b.neu(BBB, 100.0)
    kaufe(e, b, BBB, 1.0, 100.0, 95.0)
    minuten(e, 2)
    b.historie_nach_s, b.titel[AAA]["kurs"] = 30.0, 94.9
    minuten(e, 1)
    assert verkauft(b) == [2.0] and trade(e, AAA) is None and b.stops(BBB) and not gemeldet("wartet"), (verkauft(b), trade(e, AAA), MELDUNGEN)


def test_92_kill_switch_und_der_stop_war_schneller():
    """Der Kill-Switch storniert den Stop und verkauft. Im selben Moment hat der Stop aber noch verkauft, und Trading 212 verwirft deshalb die zweite Order. Im
    Depot liegt nichts mehr, also ist der Trade zu. Meldete der Bot „0 von 2 verkauft, der Rest liegt noch im Depot“, suchte der Mensch Aktien, die es nicht
    mehr gibt"""
    b, e = position(2.0)
    minuten(e, 1)
    stop, echt = b.stops(AAA)[0], b._fuehre_aus

    def zu_spaet(o, *a):
        echt(stop, 94.72)
        o.update(status="REJECTED", filledQuantity=0, um=UHR.jetzt)
    b._fuehre_aus, zeige = zu_spaet, b._bearbeite

    def mit_verworfenen(methode, pfad, body, params):
        """Eine verworfene Order steht in der Historie, ausgefuehrt sind 0 Stueck."""
        if pfad != "/equity/history/orders":
            return zeige(methode, pfad, body, params)
        return httpx.Response(200, json={"items": [{"order": {**b._zeige(o), "filledQuantity": 0}} for o in b.orders if o["status"] == "REJECTED"]})
    b._bearbeite = mit_verworfenen
    r = e.kill()
    assert verkauft(b) == [2.0] and not b.depot and trade(e, AAA) is None and r["closed_positions"] == [AAA] and not r["errors"], (r, trade(e, AAA))


def etf_kauf(e, b, stueck: float, kurs: float) -> None:
    """Ein Kauf des ETF-Modus: Anteile im Depot und ein eigener Eintrag im Journal, ohne Stop."""
    b.neu(ETF, kurs, waehrung="EUR")
    b.depot[ETF] = [b.menge(ETF) + stueck, kurs]
    e.journal.log_entry(ticker=ETF, yf_symbol="SXRV.DE", quantity=stueck, entry_price=kurs, entry_reason=f"{KENNUNG}: Test", stop_loss=None, take_profit=None,
                        t212_entry_order_id=f"etf{stueck:g}")
    UHR.vor(minutes=1)


def test_93_kill_switch_zwei_kaeufe_desselben_etf():
    """Der Bot hat denselben ETF zweimal gekauft, 3 und 2 Anteile. Beim Kill-Switch stuerzt der Notverkauf des ETF-Modus ab, und der allgemeine Teil verkauft alle 5
    mit einer Order. Danach sind beide Kaeufe im Journal zu, jeder mit seiner eigenen Zahl. Landete alles beim ersten, bliebe der zweite offen, und der Bot
    glaubte nach dem naechsten Start, er habe noch 2"""
    b = Broker()
    e = bot(b, einstellungen={**S, "strategy_mode": "etf"})
    etf_kauf(e, b, 3.0, 90.0)
    etf_kauf(e, b, 2.0, 100.0)

    def abgestuerzt(*a):
        raise RuntimeError("Programmfehler im ETF-Modus")
    e._etf_modus().not_aus = abgestuerzt
    r = e.kill()
    assert verkauft(b) == [5.0] and trade(e, ETF) is None and sorted(t["quantity"] for t in geschlossen(e)) == [2.0, 3.0], (verkauft(b), geschlossen(e), r)
    assert r["closed_positions"] == [ETF] and not r["errors"], r


def test_94_kontonummer_fehlt_und_nur_die_aktie_hat_keinen_stop():
    """Trading 212 nennt die Kontonummer nicht, also ruht der Bot und sagt, welche Titel jetzt ganz ohne Schutz sind. Das ist die Aktie, deren Stop fehlt. Ein ETF
    hat nie einen Stop, der gehoert nicht in diese Warnung"""
    b, e = position(2.0)
    e.broker_stops.cancel(AAA)
    etf_kauf(e, b, 3.0, 90.0)
    e._konto_passt = lambda *a, **k: None
    minuten(e, 5)
    assert gemeldet(f"Keinen Stop im Markt hat {AAA}. Bitte") == 1, MELDUNGEN


def test_95_verkauf_ohne_antwort_und_der_zweite_wird_abgelehnt():
    """Der Bot verkauft, die Antwort bleibt aus. Depot und Historie zeigen den Verkauf erst nach ein paar Minuten, deshalb versucht er es noch einmal, und Trading
    212 lehnt ab. Der erste Verkauf bleibt vorgemerkt, und im Journal steht am Ende sein echter Kurs. Vergaesse der Bot ihn nach der Absage, hielte er die Aktien
    fuer verschwunden und truege den Trade mit einem geschaetzten Kurs aus"""
    b, e = position(2.0)
    minuten(e, 1)
    b.historie_nach_s, b.titel[AAA]["kurs"] = 200.0, 94.9
    b.stoere("POST", "/equity/orders/market", "antwort_weg")
    depot_hinkt(b, e, 150.0)
    minuten(e, 9)
    assert [(t["exit_price"], t["exit_price_source"]) for t in geschlossen(e)] == [(94.9, "broker")] and not b.depot, (geschlossen(e), b.depot)


def test_96_mensch_verkauft_im_selben_moment_fast_alles():
    """Der Bot haelt 2, der Mensch 3 und hat sie gerade eingetragen. Der Bot hat eben noch alle 5 im Depot gesehen und verkauft seine 2, im selben Moment verkauft der
    Mensch 4 in der App. Trading 212 lehnt den Bot ab. Er wartet, bis die Historie zeigt, was der Mensch verkauft hat: eine Aktie des Bots war dabei. Die traegt
    er aus, und fuer seine letzte liegt wieder ein Stop im Markt. Schloesse er den ganzen Trade sofort, bliebe die ohne Eintrag und ohne Stop liegen"""
    b, e = position(2.0, 3.0)
    b.titel[AAA]["kurs"], echt = 94.9, e.client.place_market_order

    def zu_spaet(*a, **k):
        e.client.place_market_order = echt
        mensch(b, -4.0)
        return echt(*a, **k)
    e.client.place_market_order = zu_spaet
    minuten(e, 1)
    assert trade(e, AAA) and not geschlossen(e), geschlossen(e)
    minuten(e, 5)
    assert [(t["quantity"], t["exit_price_source"]) for t in geschlossen(e)] == [(1.0, "broker")], geschlossen(e)
    assert trade(e, AAA)["quantity"] == b.menge(AAA) == 1.0 and [-o["quantity"] for o in b.stops(AAA)] == [1.0], (trade(e, AAA), b.stops(AAA))


def test_97_von_hand_verkauft_und_gleich_danach_der_kill_switch():
    """Der Mensch verkauft eine der 2 Aktien des Bots in zwei Orders zu 100 und 101 und drueckt gleich danach den Kill-Switch. Der verkauft die andere. Im Journal
    steht die erste mit dem echten mittleren Kurs von 100,50 und nicht mit dem, der beim Kill-Switch galt"""
    b, e = position(2.0)
    minuten(e, 1)
    mensch(b, -0.5), mensch(b, -0.5)
    UHR.vor(seconds=5)
    b.titel[AAA]["kurs"] = 90.0
    r = e.kill()
    zeilen = sorted((t["exit_price"], t["quantity"], t["exit_price_source"]) for t in geschlossen(e))
    assert zeilen == [(90.0, 1.0, "broker"), (100.5, 1.0, "broker")] and not b.depot and not r["errors"], (zeilen, r)


def test_98_schluessel_fehlt_und_verbindung_hakt():
    """Fehlt einer der beiden Schluessel, sagt der Client das sofort. Sonst liefe der Bot los, und jede Anfrage scheiterte. Kommt bei einer Abfrage einmal keine
    Verbindung zustande, fragt er gleich noch einmal, statt den ganzen Durchlauf ausfallen zu lassen"""
    for schluessel in (("", "geheim"), ("schluessel", ""), ("", "")):
        fehler(ValueError, Trading212Client, *schluessel, "https://demo.invalid/api/v0/")
    b, e = position(2.0)

    def keine_verbindung():
        raise httpx.ConnectTimeout("timed out")
    b.stoere("GET", "/equity/portfolio", keine_verbindung)
    b.titel[AAA]["kurs"] = 94.9
    minuten(e, 1)
    assert verkauft(b) == [2.0] and trade(e, AAA) is None, (verkauft(b), MELDUNGEN)


def test_99_start_gleich_nach_dem_kill_switch_und_der_stop_hatte_verkauft():
    """Der Stop im Markt verkauft die 2 des Bots, die Historie zeigt es erst nach fuenf Minuten. In dieser Zeit drueckt jemand den Kill-Switch und startet den Bot
    gleich wieder. Daneben liegen 3 Aktien eines Menschen, eingetragen (dann hinkt auch das Depot nach) oder nicht. Der Bot wartet auch nach dem Start noch auf
    die Historie. Sonst verkaufte er 2 Aktien des Menschen oder legte einen Stop auf sie"""
    for eingetragen in (True, False):
        b, e = position(2.0, 3.0 if eingetragen else 0.0)
        UHR.vor(minutes=15)
        minuten(e, 1)
        if eingetragen:
            depot_hinkt(b, e, 120.0)
        else:
            b.depot[AAA][0] += 3.0
            minuten(e, 12)
        b.historie_nach_s = 300.0
        b.kurs(AAA, 94.5)
        e.kill()
        depot = e.client.get_portfolio
        e = bot(b, ordner=e.ordner)
        e.client.get_portfolio = depot
        for kurs in (94.5, 96.0, 94.6):
            b.kurs(AAA, kurs)
            minuten(e, 1)
        minuten(e, 11)
        assert not verkauft(b) and b.menge(AAA) == 3.0, (eingetragen, verkauft(b), b.depot, b.stops(AAA))
        assert [(t["quantity"], t["exit_price"]) for t in geschlossen(e)] == [(2.0, 94.5)], (eingetragen, geschlossen(e))


def test_100_eben_eine_aktie_zu_viel_eingetragen():
    """Jemand hat gerade 3 eigene Aktien eingetragen, im Depot liegen aber nur die 2 des Bots. Die Zahl stimmt also nicht. Am Stop muss der Bot trotzdem sofort
    verkaufen. Glaubte er der Datei, wartete er damit bis zu zehn Minuten, ohne Stop im Markt"""
    b, e = position(2.0)
    minuten(e, 1)
    eintragen(e, {AAA: 3.0})
    b.kurs(AAA, 94.9)
    minuten(e, 1)
    assert verkauft(b) == [2.0] and trade(e, AAA) is None, (b.orders, MELDUNGEN)


def test_101_kill_switch_und_das_storno_klemmt_beim_erledigten_stop():
    """Der Stop im Markt hat eben alles verkauft. Dann drueckt jemand den Kill-Switch, und Trading 212 beantwortet das Storno nur mit Fehlern. Der Bot sieht nach:
    Der Stop liegt nicht mehr im Markt. Vergisst er ihn dann nicht, steht in der Antwort, der Mensch muesse ihn in der App noch loeschen"""
    b, e = position(2.0)
    minuten(e, 1)
    b.kurs(AAA, 94.5)
    b.stoere("DELETE", "", 500, mal=99)
    r = e.kill()
    assert not verkauft(b) and not b.depot and trade(e, AAA) is None and r["closed_positions"] == [AAA] and not r["errors"], r


def test_102_mensch_verkauft_seine_aktien_und_spaeter_kommt_der_stop():
    """Ein Mensch verkauft seine 3 Aktien und nimmt sie aus der Datei. Minuten spaeter verkauft der Stop die 2 des Bots. Gemeldet wird nur der Stop. Suchte der Bot
    danach noch nach einem Handverkauf, faende er den alten und schriebe, jemand habe seine Stuecke verkauft"""
    b, e = position(2.0, 3.0)
    minuten(e, 1)
    mensch(b, -3.0)
    eintragen(e, {})
    minuten(e, 5)
    b.kurs(AAA, 94.5)
    minuten(e, 2)
    assert trade(e, AAA) is None and not b.depot and gemeldet(f"Verkauf {AAA}") == 1 and not gemeldet("von Hand verkauft"), MELDUNGEN


def test_104_kill_switch_gut_eine_minute_nach_dem_stop():
    """Der Bot haelt 2, ein Mensch 3 nicht eingetragene. Der Stop im Markt verkauft die 2, und die Order-Historie antwortet nicht. Gut eine Minute spaeter drueckt
    jemand den Kill-Switch. Der Bot sendet nichts und meldet, dass im Depot nicht liegt, was er erwartet. Hielte er die Wartezeit fuer den Stop schon fuer
    vorbei, verkaufte er 2 Aktien des Menschen"""
    b, e = position(2.0)
    b.depot[AAA][0] += 3.0
    minuten(e, 12)
    b.stoere("GET", HISTORIE, 500, mal=999)
    b.kurs(AAA, 94.5)
    minuten(e, 1)
    UHR.jetzt += 70
    r = e.kill()
    assert not verkauft(b) and b.menge(AAA) == 3.0 and "nicht gesendet" in str(r["errors"]), (verkauft(b), b.depot, r)


# ================================================================ Absturz
def absturz(*a, **k):
    raise KeyboardInterrupt("Stromausfall")


def test_103_absturz_nach_dem_eintrag_eines_teilverkaufs():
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



# ================================================================ Der Stop hat verkauft, und im Depot fehlt trotzdem nichts
def stop_hat_verkauft(menschen: float):
    """Der Bot haelt 2 Aktien, ein Mensch `menschen` desselben Titels, nicht eingetragen. Der Kurs rutscht kurz ab, der Stop im Markt verkauft die 2 des Bots.
    Im selben Moment will auch der Bot verkaufen. Beim Storno heisst es, den Stop gibt es nicht mehr, und die Order-Historie zeigt den Verkauf erst nach 4
    Sekunden. Eine Minute spaeter steht der Kurs wieder ueber dem Stop"""
    frisch()
    b, e = position(2.0)
    b.depot[AAA][0] += menschen
    minuten(e, 12)
    b.historie_nach_s = 4.0
    b.kurs(AAA, 94.5)
    e._tick(S)
    b.titel[AAA]["kurs"] = 96.0
    UHR.vor(minutes=1)
    assert trade(e, AAA) and AAA in e.broker_stops.verschwunden and not b.stops(AAA)
    return b, e


def test_105_kein_neuer_stop_auf_aktien_eines_menschen():
    """Sein Stop hat verkauft, im Depot liegen aber noch 2 oder 3 Aktien eines Menschen. Eine Minute spaeter zeigt die Order-Historie den Verkauf, und der
    Trade ist zu, mit dem echten Kurs. Frueher sah der Bot nicht nach, denn es fehlte ja nichts. Nach zehn Minuten setzte er einen neuen Stop, und der
    verkaufte beim naechsten Rutsch die Aktien des Menschen"""
    for menschen in (2.0, 3.0):
        b, e = stop_hat_verkauft(menschen)
        minuten(e, 1)
        assert trade(e, AAA) is None and [(t["quantity"], t["exit_price"], t["exit_price_source"]) for t in geschlossen(e)] == [(2.0, 94.5, "broker")], geschlossen(e)
        assert geschlossen(e)[0]["exit_reason"].startswith("Stop-Loss im Markt ausgelöst"), geschlossen(e)
        minuten(e, 15)
        assert not b.stops(AAA), b.stops(AAA)
        b.kurs(AAA, 90.0)
        minuten(e, 3)
        assert b.menge(AAA) == menschen and not verkauft(b), (b.depot, verkauft(b))


def test_106_stop_hat_verkauft_und_der_kurs_ist_wieder_oben():
    """Wie eben, nur steht der Kurs beim naechsten Durchlauf schon wieder ueber dem Stop, der Bot will also gar nicht verkaufen. Alle fuenf Minuten sieht er nach
    seinem Stop, danach ist der Trade zu. Frueher blieb er offen und belegte den einzigen Platz, bis der Kurs wieder fiel"""
    b, e = position(2.0)
    b.depot[AAA][0] += 2.0
    minuten(e, 12)
    b.kurs(AAA, 94.5)
    b.titel[AAA]["kurs"] = 96.0
    minuten(e, 7)
    assert trade(e, AAA) is None and geschlossen(e)[0]["exit_price"] == 94.5 and b.menge(AAA) == 2.0 and not b.stops(AAA), (geschlossen(e), b.depot)


def test_107_stop_hat_nur_einen_teil_verkauft():
    """Der Stop verkauft nur 1,2 von 2 Aktien, den Rest der Order verwirft Trading 212. Daneben liegen 3 eines Menschen, nicht eingetragen, es fehlt also nichts.
    Ausgetragen werden genau die 1,2. Die uebrigen 0,8 bekommen einen neuen Stop, sobald sich das Depot zehn Minuten nicht geaendert hat"""
    b, e = position(2.0)
    b.depot[AAA][0] += 3.0
    minuten(e, 12)
    b._fuehre_aus(b.stops(AAA)[0], 94.72, 0.6)
    minuten(e, 16)
    assert nah(trade(e, AAA)["quantity"], 0.8) and [t["quantity"] for t in geschlossen(e)] == [1.2], (dict(trade(e, AAA)), geschlossen(e))
    assert [o["quantity"] for o in b.stops(AAA)] == [-0.8] and not verkauft(b), b.stops(AAA)


def test_108_stornierter_stop_ist_kein_verkauf():
    """Ein Mensch hat in der App den Stop des Bots storniert, er selbst haelt 2 Aktien desselben Titels. In der Order-Historie steht „storniert“. Der Trade bleibt
    offen und bekommt einen neuen Stop. Gaelte der alte als ausgeloest, blieben die 2 des Bots ohne Schutz liegen"""
    b, e = position(2.0)
    b.depot[AAA][0] += 2.0
    minuten(e, 1)
    stop = b.stops(AAA)[0]
    stop.update(status="CANCELLED", um=UHR.jetzt)
    e.broker_stops.cancel(AAA)                                  # der Bot wollte gerade verkaufen: „gibt es nicht mehr“
    assert e.broker_stops.verschwunden[AAA][0] == str(stop["id"])
    minuten(e, 12)
    assert trade(e, AAA)["quantity"] == 2.0 and [o["quantity"] for o in b.stops(AAA)] == [-2.0] and not verkauft(b), (geschlossen(e), b.stops(AAA))


def test_109_stop_hat_verkauft_und_die_historie_schweigt():
    """Wie bei 105, nur antwortet die Order-Historie fuenf Minuten lang nicht. So lange bleibt der Trade offen, und es kommt kein neuer Stop. Sobald sie antwortet,
    traegt der Bot den Verkauf ein"""
    b, e = stop_hat_verkauft(2.0)
    b.stoere("GET", HISTORIE, 500, mal=999)
    minuten(e, 5)
    assert trade(e, AAA) and not b.stops(AAA) and not geschlossen(e)
    b.stoerungen.clear()
    minuten(e, 1)
    assert trade(e, AAA) is None and geschlossen(e)[0]["exit_price"] == 94.5 and b.menge(AAA) == 2.0, geschlossen(e)


def test_110_der_stop_eines_frueheren_trades():
    """Der Stop hat verkauft, und das steht im Journal. Danach kauft der Bot dieselbe Aktie wieder. Aus dem alten Stop darf er nicht schliessen, auch der neue
    Trade sei schon verkauft: Sonst laege die Aktie ohne Stop und ohne Eintrag im Depot"""
    b, e = stop_hat_verkauft(2.0)
    alter_stop = e.broker_stops.verschwunden[AAA][0]
    minuten(e, 1)
    assert geschlossen(e)[0]["t212_exit_order_id"] == alter_stop
    b.titel[AAA]["kurs"] = 100.0
    kaufe(e, b, AAA, 1.0, 100.0, 95.0)
    e.broker_stops.unklar_merken(AAA, alter_stop)
    minuten(e, 12)
    assert trade(e, AAA)["quantity"] == 1.0 and len(geschlossen(e)) == 1 and [o["quantity"] for o in b.stops(AAA)] == [-1.0], (geschlossen(e), b.stops(AAA))


def test_111_kill_switch_waehrend_der_bot_nach_dem_stop_sieht():
    """Der Stop hat verkauft. Waehrend der Bot in der Order-Historie nachsieht, drueckt jemand den Kill-Switch. Ab da traegt nur noch der ein: Sonst hielte er die
    Order fuer eine fremde und verkaufte die 2 Aktien des Menschen"""
    b, e = stop_hat_verkauft(2.0)
    kurz_davor(e.client, "get_order_history", e._stop_event.set)
    e._tick(S)
    assert trade(e, AAA) and not geschlossen(e), geschlossen(e)
    r = e.kill()
    assert not verkauft(b) and b.menge(AAA) == 2.0 and trade(e, AAA) is None and geschlossen(e)[0]["exit_price"] == 94.5, (r, b.depot, geschlossen(e))


# ================================================================ Kleine Aktiensplits
def test_112_auch_kleine_aktiensplits():
    """Aus 0,55 Aktien werden bei einem Split 3 zu 2 genau 0,825. Der Rechner macht daraus aber den Faktor 1,4999999999999998, und das war dem Bot zu wenig. Auch 5
    zu 4, 4 zu 3, 6 zu 5, 11 zu 10 und das Zusammenlegen sind Splits: Journal und Stop ziehen mit, verkauft wird nichts. Sonst laege der Kurs unter dem
    alten Stop, der Bot verkaufte die alte Stueckzahl, und der Rest bliebe ohne Stop liegen. Der Einstand bei Trading 212 darf dabei etwas anders sein als der
    im Journal, hier bis 1,5 %"""
    assert 0.825 / 0.55 < 1.5
    for menge, neu, alt, mal in ((0.55, 3, 2, 1), (2.0, 5, 4, 1.015), (3.0, 4, 3, 1), (2.0, 6, 5, 1.015), (2.0, 11, 10, 1.015), (3.0, 2, 3, 1), (2.0, 4, 5, 0.985)):
        frisch()
        b, e = position(menge)
        for o in b.stops(AAA):
            o.update(status="CANCELLED", um=UHR.jetzt)
        danach, kurs = round(menge * neu / alt, 6), round(100.0 * alt / neu, 2)
        b.depot[AAA], b.titel[AAA]["kurs"] = [danach, kurs * mal], kurs
        minuten(e, 3)
        t = trade(e, AAA)
        assert t and nah(t["quantity"], danach) and nah(t["stop_loss"], 95.0 * alt / neu) and not verkauft(b), (neu, alt, t, verkauft(b))
        assert [int(danach * 100 + 1e-6) / 100] == [-o["quantity"] for o in b.stops(AAA)], (neu, alt, b.stops(AAA))      # Trading 212 nimmt zwei Stellen
        assert gemeldet("Aktiensplit") == 1 and not gemeldet("fehlen"), (neu, alt, MELDUNGEN)


def test_113_kauf_und_verkauf_von_hand_sind_kein_aktiensplit():
    """Ein Mensch kauft in der App einen kleinen oder groesseren Teil dazu, auch weit unter dem Einstand, oder er verkauft einen Teil. Dabei aendert sich der
    eingesetzte Betrag, also ist es kein Split: Das Journal bleibt bei 2. Sonst hielte der Bot die Aktien des Menschen fuer seine und verkaufte sie mit. Zuletzt
    ein Split 10 zu 1, und am selben Tag kauft der Mensch 10 Stueck zu 10: Auch die gehoeren nicht dem Bot"""
    for dazu, zu in ((0.2, 100.0), (0.2, 45.0), (0.5, 60.0), (1.2, 60.0), (2.0, 80.0), (-0.2, 100.0), (-0.5, 100.0), (-1.0, 100.0), (28.0, 100.0 / 28)):
        frisch()
        b, e = position(2.0)
        b.depot[AAA] = [2.0 + dazu, (200.0 + dazu * zu) / (2.0 + dazu) if dazu > 0 else 100.0]
        minuten(e, 3)
        assert trade(e, AAA)["quantity"] == 2.0 and not gemeldet("Aktiensplit") and not verkauft(b), (dazu, zu, dict(trade(e, AAA)), MELDUNGEN)


def test_114_kleiner_aktiensplit_und_danach_fehlt_ein_stueck():
    """Wie bei 77, nur mit kleinen Splits: Aus 2 Aktien werden 2,5, 2,4 oder 2,2. Danach fehlen im Depot 0,3, niemand weiss warum. In der Historie steht der Kauf noch mit
    2 Stueck zu 100. Daraus darf der Bot nicht schliessen, dass er nur 2 gekauft hat"""
    for neu, alt in ((5, 4), (6, 5), (11, 10)):
        frisch()
        b, e = position(2.0)
        assert b._neue_order("MARKET", {"ticker": AAA, "quantity": 2.0}).status_code == 200
        b.orders[-1]["id"] = int(trade(e, AAA)["t212_entry_order_id"])      # so steht der Kauf des Bots in der Historie
        for o in b.stops(AAA):
            o.update(status="CANCELLED", um=UHR.jetzt)
        danach, kurs = round(2.0 * neu / alt, 6), round(100.0 * alt / neu, 2)
        b.depot[AAA], b.titel[AAA]["kurs"] = [danach, kurs], kurs
        minuten(e, 1)
        assert nah(trade(e, AAA)["quantity"], danach), (neu, alt, dict(trade(e, AAA)))
        b.depot[AAA][0] = round(danach - 0.3, 6)
        minuten(e, 12)
        assert nah(trade(e, AAA)["quantity"], danach) and not gemeldet("berichtigt") and gemeldet("davon fehlen im Depot 0.3") == 1, (neu, alt, dict(trade(e, AAA)), MELDUNGEN)


def test_115_kauf_von_hand_gleich_nach_dem_stop_ist_kein_aktiensplit():
    """Der Stop verkauft die 2 Aktien des Bots, oder ein Mensch verkauft sie in der App. Bevor der Bot es merkt, kauft der Mensch 2,2 oder 1,8 davon fuer fast
    denselben Betrag, den der Bot eingesetzt hatte. Im Depot sieht das aus wie ein kleiner Split. In der Order-Historie stehen aber ein Verkauf und ein Kauf,
    also war es keiner: Der Trade ist zu, und was im Depot liegt, gehoert dem Menschen. Sonst hielte der Bot einen Teil davon fuer seinen und setzte einen Stop
    darauf (Zufallsrunde 11, Saat 23000275)"""
    for stop, menge, zu in ((True, 2.2, 90.0), (True, 1.8, 111.0), (False, 2.2, 91.0), (False, 1.8, 110.5)):
        frisch()
        b, e = position(2.0)
        b._zeige = lambda o: {**Broker._zeige(o), "initiatedFrom": "API" if o["type"] == "STOP" else "IOS"}
        minuten(e, 1)
        if stop:
            b.kurs(AAA, 94.5)
        else:
            for o in b.stops(AAA):
                o.update(status="CANCELLED", um=UHR.jetzt)
            assert b._neue_order("MARKET", {"ticker": AAA, "quantity": -2.0}).status_code == 200
        b.titel[AAA]["kurs"] = zu
        UHR.vor(seconds=5)
        assert b._neue_order("MARKET", {"ticker": AAA, "quantity": menge}).status_code == 200 and b.menge(AAA) == menge
        minuten(e, 30)
        assert not gemeldet("Aktiensplit") and trade(e, AAA) is None, (stop, menge, MELDUNGEN)
        assert [(t["quantity"], t["exit_price"]) for t in geschlossen(e)] == [(2.0, 94.5 if stop else 100.0)], (stop, menge, geschlossen(e))
        assert b.menge(AAA) == menge and not b.stops(AAA) and not verkauft(b), (stop, menge, b.depot, b.stops(AAA))


def test_116_aktiensplit_waehrend_die_historie_schweigt():
    """Aus 2 Aktien zu 100 werden 2,2 zu 90,91. Der Bot fragt in der Order-Historie nach, ob nur gehandelt wurde, und die antwortet nicht. Dann gilt es trotzdem als
    Split: Bliebe es beim alten Stop von 95, verkaufte er sofort"""
    b, e = position(2.0)
    for o in b.stops(AAA):
        o.update(status="CANCELLED", um=UHR.jetzt)
    b.depot[AAA], b.titel[AAA]["kurs"] = [2.2, 90.91], 90.91
    b.stoere("GET", HISTORIE, 500, mal=999)
    minuten(e, 3)
    assert nah(trade(e, AAA)["quantity"], 2.2) and gemeldet("Aktiensplit") == 1 and not b.verkaeufe(), (dict(trade(e, AAA)), MELDUNGEN)


def test_117_aktiensplit_und_andere_orders_in_der_historie():
    """Aus 2 Aktien zu 100 werden 2,2 zu 90,91. In der Order-Historie steht noch etwas, das mit der neuen Stueckzahl nichts zu tun hat: der Kauf des Bots, dessen Nummer
    er nie erfahren hat. Ein Verkauf eines Menschen von vor dem Kauf des Bots. Eine Aktie, die er danach gekauft und wieder verkauft hat. Oder ein Verkauf, der
    schon im Journal steht, denn der Bot hatte 2,5, und 0,5 davon hat der Mensch in der App verkauft. Jedes Mal ist es ein Split"""
    for was, orders in (("Kauf ohne Nummer", [(0, 2.0, "API")]), ("alter Verkauf", [(-86400, -1.0, "IOS")]),
                        ("hin und her", [(3600, 1.0, "IOS"), (7200, -1.0, "IOS")]), ("gebuchter Verkauf", [(3600, -0.5, "IOS")])):
        frisch()
        b, e = position(2.5 if was == "gebuchter Verkauf" else 2.0)
        gekauft = datetime.fromisoformat(trade(e, AAA)["entry_time"]).timestamp()
        for nr, (danach, menge, von) in enumerate(orders):
            wann = datetime.fromtimestamp(gekauft + danach, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"
            b.orders.insert(nr, {"id": 4000 + nr, "ticker": AAA, "type": "MARKET", "side": "BUY" if menge > 0 else "SELL", "status": "FILLED", "quantity": menge,
                                 "filledQuantity": menge, "fillPrice": 100.0, "um": gekauft + danach, "createdAt": wann, "von": von})
        b._zeige = lambda o: {**Broker._zeige(o), "initiatedFrom": o.get("von", "API")}
        if was == "gebuchter Verkauf":
            b.depot[AAA][0] = 2.0
            minuten(e, 3)
            assert trade(e, AAA)["quantity"] == 2.0 and geschlossen(e)[0]["t212_exit_order_id"] == "4000", (dict(trade(e, AAA)), geschlossen(e))
        for o in b.stops(AAA):
            o.update(status="CANCELLED", um=UHR.jetzt)
        b.depot[AAA], b.titel[AAA]["kurs"] = [2.2, 90.91], 90.91
        minuten(e, 3)
        assert nah(trade(e, AAA)["quantity"], 2.2) and gemeldet("Aktiensplit") == 1 and not verkauft(b), (was, dict(trade(e, AAA)), MELDUNGEN)


def test_118_der_aktiensplit_steht_selbst_in_der_historie():
    """Aus 2 Aktien zu 100 werden 2,2 zu 90,91. Laut Doku stehen Aktiensplits mit in der Order-Historie, gemessen hat es noch niemand. Vermutlich als Verkauf der
    alten 2 und Kauf der neuen 2,2, vielleicht auch nur mit den 0,2, die dazukamen. Vielleicht heisst die Art auch nicht "Aktiensplit", und nur der Absender verraet,
    dass Trading 212 selbst gebucht hat. Jedes Mal bleibt es ein Split, und der Bot verkauft nichts. Verkauft danach ein Mensch 0,5 in der App, traegt der Bot genau
    die aus: Die Zeilen des Splits sind kein Handel. Sonst hielte er die alten 2 fuer von Hand verkauft"""
    for art, von, zeilen in (("STOCK_SPLIT", "SYSTEM", (-2.0, 2.2)), ("STOCK_SPLIT", None, (-2.0, 2.2)), ("STOCK_SPLIT", "SYSTEM", (0.2,)),
                             ("STOCK_DISTRIBUTION", None, (0.2,)), ("TRADE", "SYSTEM", (-2.0, 2.2))):
        frisch()
        b, e = position(2.0)
        b._zeige = lambda o: {**Broker._zeige(o), **({"initiatedFrom": o.get("von", "API")} if o.get("von", "API") else {})}
        for o in b.stops(AAA):
            o.update(status="CANCELLED", um=UHR.jetzt)
        for menge in zeilen:
            b.orders.append({"id": 5000 + len(b.orders), "ticker": AAA, "type": "MARKET", "side": "BUY" if menge > 0 else "SELL", "status": "FILLED", "quantity": menge,
                             "filledQuantity": menge, "fillPrice": 100.0 if menge < 0 else 90.91, "um": UHR.jetzt, "von": von, "art": art,
                             "createdAt": UHR.wann().strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"})
        b.depot[AAA], b.titel[AAA]["kurs"] = [2.2, 90.91], 90.91
        minuten(e, 5)
        assert nah(trade(e, AAA)["quantity"], 2.2) and gemeldet("Aktiensplit") == 1 and not verkauft(b), (art, von, zeilen, dict(trade(e, AAA)), MELDUNGEN)
        assert [-o["quantity"] for o in b.stops(AAA)] == [2.2] and not geschlossen(e), (art, von, zeilen, b.stops(AAA))
        if art != "TRADE":
            mensch(b, -0.5)
            minuten(e, 5)
            assert [(t["quantity"], t["exit_price"]) for t in geschlossen(e)] == [(0.5, 90.91)] and nah(trade(e, AAA)["quantity"], 1.7), (art, von, zeilen, geschlossen(e))
            assert [-o["quantity"] for o in b.stops(AAA)] == [1.7] and not verkauft(b), (art, von, zeilen, b.stops(AAA))


def test_119_firma_uebernommen():
    """Die Firma wird uebernommen: Die 2 Aktien sind weg, Trading 212 zahlt 130 Dollar je Stueck und schreibt eine eigene Art in die Order-Historie. Das zaehlt wie ein
    Verkauf, mit diesem Kurs. Sonst schloesse der Bot den Trade erst nach zehn Minuten, und zum geschaetzten Kurs von 94,72"""
    b, e = position(2.0)
    b._zeige = lambda o: {**Broker._zeige(o), "initiatedFrom": o.get("von", "API")}
    mensch(b, -2.0, von="SYSTEM").update(art="CASH_AND_STOCK_ACQUISITION", fillPrice=130.0)
    minuten(e, 2)
    assert trade(e, AAA) is None and [(t["quantity"], t["exit_price"]) for t in geschlossen(e)] == [(2.0, 130.0)] and not verkauft(b), (geschlossen(e), MELDUNGEN)


def test_120_kruemel_nach_einem_aktiensplit():
    """Der Bot hatte 16,929 Aktien, nach einem Split 5 zu 4 sind es 21,16125. Orders nimmt Trading 212 bei vielen Titeln nur mit vier Stellen an, also bleiben nach dem
    Verkauf 0,00005 liegen. So ein Kruemel sperrt den Titel nicht: Beim naechsten Signal kauft der Bot wieder und setzt seinen Stop. Liegt mehr da, fragt er weiter,
    wem es gehoert"""
    for liegt in (0.00005, 0.01):
        frisch()
        x = kaufsignal()
        x.b.titel[AAA]["schritt"], x.b.depot[AAA] = 0.0001, [liegt, 100.0]
        x.e._tick(x.st)
        gekauft = [b["quantity"] for art, b in x.b.gesendet if art != "stop" and b["quantity"] > 0]
        assert len(gekauft) == (1 if liegt < 1e-4 else 0), (liegt, x.b.gesendet, MELDUNGEN)
        if gekauft:
            assert nah(trade(x.e, AAA)["quantity"], gekauft[0], 1e-4) and [-o["quantity"] for o in x.b.stops(AAA)] == gekauft, (trade(x.e, AAA), x.b.stops(AAA))


def test_121_rest_den_keine_order_verkaufen_kann():
    """Aus 0,55 Aktien werden bei einem Split 3 zu 2 genau 0,825. Trading 212 nimmt hier nur zwei Nachkommastellen an, der Stop im Markt verkauft also 0,82. Damit ist
    der Trade zu, ob der Bot es im naechsten Durchlauf merkt oder gerade selbst verkaufen will. Frueher blieb er mit 0,005 offen: Der Bot versuchte jede Minute, sie zu
    verkaufen, Trading 212 lehnte ab, und der Platz blieb belegt. Jetzt meldet er die 0,005 als unbekannte Stuecke, und ein Mensch verkauft sie in der App"""
    for danach in (60.0, 66.0):                                  # der Kurs steht unter dem Stop, oder schon wieder darueber
        frisch()
        b, e = position(0.55, watchlist=[{"yf_symbol": "AAA", "t212_ticker": AAA, "name": "AAA", "market": "US"}])
        for o in b.stops(AAA):
            o.update(status="CANCELLED", um=UHR.jetzt)
        b.depot[AAA], b.titel[AAA]["kurs"] = [0.825, 66.67], 66.67
        minuten(e, 3)
        assert nah(trade(e, AAA)["quantity"], 0.825) and [-o["quantity"] for o in b.stops(AAA)] == [0.82], (danach, dict(trade(e, AAA)), b.stops(AAA))
        b.kurs(AAA, 60.0)
        b.titel[AAA]["kurs"] = danach
        minuten(e, 8)
        assert trade(e, AAA) is None and [(round(t["quantity"], 6), t["exit_price"]) for t in geschlossen(e)] == [(0.825, 60.0)], (danach, geschlossen(e))
        assert nah(b.menge(AAA), 0.005) and not b.verkaeufe() and not gemeldet("klappt nicht"), (danach, b.depot, b.verkaeufe(), MELDUNGEN)
        assert gemeldet("unbekannte Stücke") == 1, (danach, MELDUNGEN)


def nach_split(**mehr):
    """Der Bot hat 0,55 Aktien, dann kommt ein Split 3 zu 2. Er hat jetzt 0,825, sein Stop liegt mit 0,82 im Markt: Trading 212 nimmt hier zwei Nachkommastellen an"""
    frisch()
    b, e = position(0.55, watchlist=[{"yf_symbol": "AAA", "t212_ticker": AAA, "name": "AAA", "market": "US"}], **mehr)
    for o in b.stops(AAA):
        o.update(status="CANCELLED", um=UHR.jetzt)
    b.depot[AAA], b.titel[AAA]["kurs"] = [0.825, 66.67], 66.67
    minuten(e, 3)
    assert nah(trade(e, AAA)["quantity"], 0.825) and [-o["quantity"] for o in b.stops(AAA)] == [0.82], (dict(trade(e, AAA)), b.stops(AAA))
    return b, e


def test_122_von_hand_verkauft_bis_auf_einen_rest():
    """Wie 121, aber ein Mensch verkauft die 0,82 in der App. Der Trade ist damit zu. Frueher verwaltete der Bot die uebrigen 0,005 weiter: Er versuchte jede Minute, sie zu
    verkaufen oder einen Stop dafuer zu setzen, und Trading 212 lehnte jedes Mal ab. Weiss der Bot nicht, wie viele Stellen erlaubt sind, versucht er es aber: Hier sind
    es drei, und die 0,005 gehen raus"""
    b, e = nach_split()
    b._zeige = lambda o: {**Broker._zeige(o), "initiatedFrom": o.get("von", "API")}
    mensch(b, -0.82)
    b.gesendet.clear()
    minuten(e, 12)
    assert trade(e, AAA) is None and [(round(t["quantity"], 6), t["exit_price"]) for t in geschlossen(e)] == [(0.825, 66.67)], (geschlossen(e), MELDUNGEN)
    assert not b.gesendet and gemeldet("unbekannte Stücke") == 1 and gemeldet("von Hand verkauft") == 1 and not gemeldet("klappt nicht"), (b.gesendet, MELDUNGEN)

    b, e = nach_split()
    b._zeige = lambda o: {**Broker._zeige(o), "initiatedFrom": o.get("von", "API")}
    mensch(b, -0.82)
    e.client._stellen.clear()
    b.titel[AAA].update(schritt=0.001, kurs=55.0)                # unter dem Stop, der Bot will verkaufen
    minuten(e, 12)
    assert trade(e, AAA) is None and not b.menge(AAA) and not gemeldet("unbekannte Stücke"), (b.depot, geschlossen(e), MELDUNGEN)


def test_123_ein_rest_steht_noch_im_journal():
    """Steht so ein Rest von 0,005 noch als offener Trade im Journal, etwa von einem aelteren Stand des Bots, und der Kurs liegt unter dem Stop: Der Bot versucht den Verkauf
    einmal, Trading 212 lehnt ab und nennt die erlaubten Stellen. Dann traegt er ihn aus und meldet die Stuecke, statt es jede Minute wieder zu versuchen. 0,015 Aktien
    verkauft er dagegen bis auf den Rest"""
    for liegt in (0.005, 0.015):
        b, e = nach_split()
        e.journal.scale_trade(trade(e, AAA)["id"], liegt / 0.825)
        for o in b.stops(AAA):
            o.update(status="CANCELLED", um=UHR.jetzt)
        e.broker_stops.forget(AAA)
        e.client._stellen.clear()                                # nach einem Neustart ohne data/stueckelung.json
        b.depot[AAA], b.titel[AAA]["kurs"] = [liegt, 66.67], 55.0
        b.gesendet.clear()
        minuten(e, 12)
        versuche = [k["quantity"] for art, k in b.gesendet if art == "market"]
        assert trade(e, AAA) is None and len(versuche) <= 2 and not gemeldet("klappt nicht"), (liegt, b.gesendet, geschlossen(e), MELDUNGEN)
        assert nah(b.menge(AAA), 0.005) and gemeldet("unbekannte Stücke") == 1, (liegt, b.depot, MELDUNGEN)
        if liegt == 0.005:
            grund = geschlossen(e)[-1]["exit_reason"]
            assert "0.005 Stück sind zu wenig für eine Order und liegen noch im Depot" in grund and "bereits geschlossen" not in grund, grund


def test_124_kill_switch_nennt_den_rest():
    """Der Kill-Switch verkauft 0,82 von 0,825. Was liegen bleibt, steht in seiner Antwort: Bei einem teuren Titel sind das schnell ein paar Euro, und danach laeuft kein Bot
    mehr, der es meldet. Frueher hiess es nur „Geschlossen“"""
    b, e = nach_split()
    r = e.kill()
    assert r["closed_positions"] == [AAA] and nah(b.menge(AAA), 0.005) and trade(e, AAA) is None, (r, b.depot)
    assert len(r["errors"]) == 1 and "0.005 Stück liegen noch im Depot" in r["errors"][0], r
    for eigene, liegt in ((0.0, 0.82), (5.0, 5.825)):            # der Rest ist gar nicht mehr da. Oder er liegt neben 5 eigenen des Menschen, und die bleiben liegen
        b, e = nach_split()
        b.depot[AAA] = [liegt, 66.67]
        eintragen(e, {AAA: eigene} if eigene else {})
        r = e.kill()
        rest = liegt - eigene - 0.82
        assert r["closed_positions"] == [AAA] and nah(b.menge(AAA), eigene + rest) and trade(e, AAA) is None, (eigene, r, b.depot)
        assert ["0.005 Stück liegen noch im Depot" in x for x in r["errors"]] == ([True] if eigene else []), (eigene, r)


def test_125_welche_reste_keine_order_verkaufen_kann():
    """Der Bot haelt einen Rest nur fuer unverkaeuflich, wenn die erlaubten Stellen feststehen: gemessen (AAPL: vier) oder aus einer Ablehnung gelernt. Sonst lohnt ein Versuch"""
    b, e = nach_split()
    c = e.client
    c._stellen.clear()
    assert c.unverkaeuflich("AAPL_US_EQ", 0.00009) and c.unverkaeuflich("AAPL_US_EQ", -0.00009) and not c.unverkaeuflich("AAPL_US_EQ", 0.0001)
    assert not c.unverkaeuflich(AAA, 0.00009)
    c._stellen[AAA] = 0
    assert c.unverkaeuflich(AAA, 0.9) and not c.unverkaeuflich(AAA, 1.0) and not c.unverkaeuflich(AAA, -1.5)


if __name__ == "__main__":
    alle(globals(), "noch mehr Ablaeufe im Swing-Teil")
