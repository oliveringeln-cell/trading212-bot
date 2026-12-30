"""Tests: noch mehr Ablaeufe im Swing-Teil und beim Kill-Switch.

Fortsetzung von test_bot_luecken.py. Hier stehen die Ablaeufe, in denen sich eingebaute Fehler zeigen, die vorher als folgenlos galten,
und die Stellen rund um Orders, Stops, Groesse und Sperren, die noch niemand gemessen hatte (gemeinsam/wissen/mutationstests.md).
Echte Engine und echter Client vor einem nachgebauten Broker (tests/bot_hilfen.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_luecken_2.py   (aus dem Projektordner, venv aktiv)"""
import sqlite3

import httpx
from bot_hilfen import MELDUNGEN, S, UHR, Kurse, alle, be, bot, gemeldet, geschlossen, kaufsignal, nah, trade
from test_bot_luecken import AAA, DEPOT, beide, mensch, minuten, position, verkauft, verschwindet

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


if __name__ == "__main__":
    alle(globals(), "noch mehr Ablaeufe im Swing-Teil")
