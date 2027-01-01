"""Tests: Stellen im Swing-Teil, an denen direkt Geld hängt und an denen bisher kein Test einen Fehler bemerkt hätte.

Fortsetzung von test_bot_luecken_3.py. Ein Werkzeug hat 12.445 kleine Fehler in den Bot eingebaut (gemeinsam/wissen/mutationstests.md). Die Abläufe
hier gehören zu denen, die an einer Stelle mit Geld saßen und keinem Test auffielen: Engine, Stop im Markt, Tagesverlust und Client. Die für den
ETF-Modus stehen in test_etf_luecken_3.py. Der letzte Satz jedes Tests sagt, was sonst passiert.
Echte Engine und echter Client vor einem nachgebauten Broker (tests/bot_hilfen.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_luecken_4.py             alle Tests
        python tests/test_bot_luecken_4.py test_03     nur Tests, deren Name so beginnt"""
import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import json
import sqlite3
import sys
from datetime import datetime

import httpx
from bot_hilfen import (BERLIN, MELDUNGEN, S, UHR, Broker, alle, bot, frisch, gemeldet, geschlossen, kaufe, kaufsignal, neuer_ordner, tc,
                        trade)
from test_bot_luecken import AAA, DEPOT, beide, depot_hinkt, eintragen, mensch, minuten, position, verkauft
from test_bot_luecken_2 import BBB, HISTORIE, journal_gesperrt, kurz_davor
from test_bot_stop import BRUCH, OHNE_MARKT_STOP, trend_position

import app.main as main
from app import tagesbericht


class Absturz(BaseException):
    """Das Programm endet genau hier, zum Beispiel bei einem Stromausfall. Kein „except Exception“ im Bot hält das auf."""


def stirbt(e, st: dict, wer, name: str, danach: bool = False) -> None:
    """Ein Durchlauf, in dem das Programm endet, sobald der Bot wer.<name> aufruft. danach=True: Der Aufruf selbst kommt noch durch."""
    echt = getattr(wer, name)

    def ende(*a, **k):
        if danach:
            echt(*a, **k)
        raise Absturz
    setattr(wer, name, ende)
    try:
        e._tick(st)
    except Absturz:
        return
    raise AssertionError(f"{name} kam in diesem Durchlauf nicht vor")


def neustart(x) -> None:
    """Eine Minute später läuft das Programm wieder, mit demselben Ordner data/. x kommt aus kaufsignal()."""
    UHR.vor(minutes=1)
    x.e = bot(x.b, kurse=x.k, einstellungen=x.st, watchlist=x.wl, ordner=x.e.ordner)


def gestartet(e) -> None:
    """Der Knopf „Start“ im Dashboard. Die Schleife im Hintergrund wartet hier nur, die Durchläufe macht der Test selbst."""
    e._run_loop = e._stop_event.wait
    e.start()
    assert e.is_running()


# ================================================================ Der Mensch hat seine Stückzahl gerundet eingetragen
# Die Regel dazu: BotEngine._stop_stornieren. Solange der Stop des Bots im Markt liegt, sind dessen Stücke sicher noch da, außer der Mensch hat gerade
# so viele verkauft und danach seine Datei gespeichert. Ob seine Zahl zum Depot passt, entscheidet BotEngine._rundung.
def nach_dem_verkauf_von_hand(seine: float, eingetragen: float):
    """Der Bot hält 1,5 Stück, der Mensch `seine`, in seiner Datei steht `eingetragen`. Er verkauft 1,5 in der App (meint also die des Bots) und
    speichert die Datei noch einmal. Die Historie zeigt das erst nach zweieinhalb Minuten, und der Kurs liegt jetzt knapp unter dem Stop des Bots."""
    frisch()
    b, e = position(1.5, seine)
    eintragen(e, {AAA: eingetragen})
    minuten(e, 15)
    b.historie_nach_s = 150.0
    mensch(b, -1.5)
    eintragen(e, {AAA: eingetragen})
    b.titel[AAA]["kurs"] = 94.9
    return b, e


def test_01_der_mensch_hat_seine_zahl_aufgerundet():
    """Der Mensch hält 5,123456 Stück und trägt 5,13 ein. Er verkauft in der App die des Bots, und der Kurs fällt unter den Stop, bevor die Historie
    das zeigt. Was jetzt noch im Depot liegt, gehört dem Menschen. Das gilt auch für den Kill-Switch und auch, wenn er 5,1 statt 5,06 oder 5 statt
    4,996 einträgt. Sonst verkaufte der Bot von den Stücken des Menschen noch einmal so viele, wie er selbst hatte."""
    for seine, eingetragen in ((5.123456, 5.13), (5.123456, 5.124), (5.06, 5.1), (4.996, 5.0)):
        b, e = nach_dem_verkauf_von_hand(seine, eingetragen)
        minuten(e, 8)
        assert not verkauft(b) and b.menge(AAA) == seine, (eingetragen, verkauft(b), b.depot, MELDUNGEN)
        assert trade(e, AAA) is None and geschlossen(e)[0]["exit_price"] == 100.0, "ausgetragen zum Kurs, den der Mensch bekommen hat"

        b, e = nach_dem_verkauf_von_hand(seine, eingetragen)
        antwort = e.kill()
        assert not verkauft(b) and b.menge(AAA) == seine, (eingetragen, verkauft(b), b.depot, antwort)


def test_02_eine_zu_hohe_zahl_haelt_den_stop_nicht_auf():
    """Gegenprobe: Der Mensch hält 40 Stück und verkauft 2 davon. In der Datei lässt er 40 stehen und speichert sie noch einmal. Im Depot liegen jetzt
    39,5, seine und die des Bots zusammen. So weit rundet niemand, seine Zahl stimmt nicht mehr. Der Kurs fällt unter den Stop, und die Historie
    schweigt: Der Bot verkauft seine 1,5 sofort. Sonst wartete er bis zu zehn Minuten, und so lange läge kein Stop im Markt."""
    b, e = position(1.5, 40.0)
    minuten(e, 15)
    b.historie_nach_s = 3600.0
    mensch(b, -2.0)
    eintragen(e, {AAA: 40.0})
    b.titel[AAA]["kurs"] = 94.9
    minuten(e, 1)
    assert verkauft(b) == [1.5] and b.menge(AAA) == 38.0 and trade(e, AAA) is None, (verkauft(b), b.depot, MELDUNGEN)


# ================================================================ Start, Pause, Kill-Switch
def test_03_pause_gedrueckt_waehrend_der_bot_steht():
    """Der Bot steht, und jemand drückt auf Pause. Später drückt ein Mensch auf Start: Der Bot läuft und kauft beim nächsten Kaufsignal. Sonst stünde
    im Dashboard „läuft“, und er kaufte trotzdem nie etwas."""
    x = kaufsignal()
    x.e.pause()
    gestartet(x.e)
    minuten(x.e, 1, x.st)
    assert len(x.b.kaeufe()) == 1 and trade(x.e, AAA), (x.e.ruhe_grund, x.b.gesendet)


def tagesmeldung(e) -> str:
    """Der Text der Tagesmeldung, zusammengestellt wie in app/main.py."""
    main._engine, main.state = e, e.state
    return tagesbericht.bericht(UHR.wann(), S, *main._tagesbericht_daten(S))[1]


def test_04_tagesmeldung_nach_dem_neuen_start():
    """Jemand drückt den Kill-Switch, aber es gibt gerade keine Verbindung, und er verkauft nichts. Das steht in der Tagesmeldung. Danach drückt ein
    Mensch auf Start, und der Bot verwaltet die Aktie wieder. Ab da steht es dort nicht mehr. Sonst warnte sie jeden Tag vor etwas, das längst
    erledigt ist, und die nächste echte Warnung fiele nicht auf."""
    b, e = position()
    b.stoere("POST", "/market", "keine_verbindung", mal=9)
    e.kill()
    assert trade(e, AAA) and "Kill-Switch" in tagesmeldung(e), tagesmeldung(e)
    b.stoerungen.clear()
    gestartet(e)
    minuten(e, 1)
    assert "Kill-Switch" not in tagesmeldung(e), tagesmeldung(e)


def test_05_konto_datei_gleich_nach_dem_anlegen_unlesbar():
    """Der Bot hat data/konto.json gerade erst angelegt, da sind die Datei und ihre Kopie nicht mehr lesbar (Virenscanner, kaputte Platte). Er weiß
    noch, was er hineingeschrieben hat. Der Stop im Markt verkauft, und im nächsten Durchlauf steht das im Journal. Sonst hielte er das leere Depot
    für ein anderes Konto, ruhte und trüge den Verkauf nie ein."""
    b, e = position()
    for name in ("konto.json", "konto.json.bak"):
        assert (e.ordner / name).exists()
        (e.ordner / name).write_text("{", encoding="utf-8")
    b.kurs(AAA, 94.5)
    minuten(e, 1)
    assert trade(e, AAA) is None and geschlossen(e)[0]["exit_price"] == 94.5 and not gemeldet("Konto"), (trade(e, AAA), MELDUNGEN)


# ================================================================ Kauf mit Zwischenfall
def test_06_ein_alter_stop_haelt_den_neuen_nicht_auf():
    """Vom vorigen Trade steht noch ein Stop in data/broker_stops.json, bei Trading 212 gibt es ihn längst nicht mehr. Der Bot kauft dieselbe Aktie
    wieder, und ihr Stop liegt noch im selben Durchlauf im Markt. Sonst wartete er zehn Minuten auf Nachricht vom alten, und so lange läge die Aktie
    ohne Stop da."""
    ordner = neuer_ordner()
    (ordner / "broker_stops.json").write_text(json.dumps({AAA: {"id": "777", "price": 90.0, "qty": 1.0, "ts": 0}}), encoding="utf-8")
    x = kaufsignal(ordner=ordner)
    minuten(x.e, 1, x.st)
    assert x.b.menge(AAA) > 0 and [-s["quantity"] for s in x.b.stops(AAA)] == [x.b.menge(AAA)], (x.b.depot, x.b.stops())


def test_07_der_mensch_verkauft_im_moment_des_kaufs():
    """Die Kauf-Order des Bots wartet zehn Sekunden. Kaum ist sie ausgeführt, verkauft ein Mensch die Aktien in der App, für 108,20. Der Bot sieht
    seinen Kauf erst danach, in der Order-Historie. Eine Minute später ist der Trade zu, mit dem echten Kurs. Sonst suchte er den Verkauf erst ab
    einem späteren Zeitpunkt, fände ihn nie, und nach zehn Minuten stünde ein geschätzter Kurs im Journal."""
    x = kaufsignal()
    x.b.limit_nach_s, echt = 10.0, x.b._fuehre_aus

    def gleich_wieder_verkauft(order, *a):
        x.b._fuehre_aus = echt
        echt(order, *a)
        x.b.titel[AAA]["kurs"] = 108.2
        mensch(x.b, -order["quantity"])
    x.b._fuehre_aus = gleich_wieder_verkauft
    minuten(x.e, 2, x.st)
    assert [t["exit_price"] for t in geschlossen(x.e)] == [108.2] and trade(x.e, AAA) is None, (trade(x.e, AAA), geschlossen(x.e))


def test_08_kauf_eingetragen_und_schon_wieder_verkauft():
    """Der Bot trägt seinen Kauf ins Journal ein, und genau danach endet das Programm. Ein Mensch verkauft die Aktien in der App. Nach dem Neustart
    trägt der Bot das ein, dann fällt die Order-Historie aus. Die Kaufsperre geht trotzdem weg, der Kauf steht ja im Journal, und er kauft die nächste
    Aktie, die ausbricht. Sonst bliebe die Sperre, solange die Historie schweigt."""
    x = kaufsignal({"swing_rs_top_pct": 100.0}, namen=("AAA", "BBB"))
    stirbt(x.e, x.st, x.e, "_kaufsperre_loesen")
    assert trade(x.e, AAA) and x.e._order_unklar_lesen() and not x.b.stops()
    mensch(x.b, -x.b.menge(AAA))
    neustart(x)
    kurz_davor(x.e, "_kauf_nachsehen", lambda: x.b.stoere("GET", HISTORIE, 500, mal=999))
    minuten(x.e, 1, x.st)
    assert [t["ticker"] for t in geschlossen(x.e)] == [AAA] and trade(x.e, BBB) and x.e._order_unklar_lesen() is None, x.e._order_unklar_lesen()


def test_09_zweiter_absturz_und_der_mensch_kauft_gleich_viele():
    """Das Programm endet direkt nach dem Senden, die Nummer der Order kennt der Bot nicht. Nach dem Neustart trägt er den Kauf nach, und das Programm
    endet noch einmal, bevor die Kaufsperre weg ist. Bis zum nächsten Start kauft ein Mensch genauso viele dazu. Im Journal steht weiter nur, was der
    Bot gekauft hat. Sonst zählte er denselben Kauf noch einmal und hielte die Aktien des Menschen für seine."""
    x = kaufsignal()
    stirbt(x.e, x.st, x.e.client, "place_limit_order", danach=True)
    neustart(x)
    stirbt(x.e, x.st, x.e, "_kaufsperre_loesen")
    gekauft = x.b.menge(AAA)
    assert trade(x.e, AAA)["quantity"] == gekauft > 0 and x.e._order_unklar_lesen()
    mensch(x.b, gekauft)
    neustart(x)
    minuten(x.e, 3, x.st)
    assert trade(x.e, AAA)["quantity"] == gekauft and [-s["quantity"] for s in x.b.stops(AAA)] == [gekauft], (trade(x.e, AAA), x.b.stops())


def test_10_das_depot_zeigt_erst_einen_teil_des_kaufs():
    """Das Programm endet direkt nach dem Senden. Trading 212 führt die Order in zwei Teilen aus, und nach dem Neustart zeigt das Depot erst den
    ersten. Der Bot wartet, bis alles da ist, und trägt den Kauf dann mit dem richtigen Kurs ein. Sonst stünde im Journal der Kurs des ersten
    Teils."""
    x = kaufsignal()
    stirbt(x.e, x.st, x.e.client, "place_limit_order", danach=True)
    gekauft = x.b.menge(AAA)
    x.b.depot[AAA] = [round(gekauft * 0.4, 2), 108.0]
    neustart(x)
    minuten(x.e, 1, x.st)
    assert trade(x.e, AAA) is None and x.e._order_unklar_lesen(), trade(x.e, AAA)
    x.b.depot[AAA] = [gekauft, 108.3]
    minuten(x.e, 1, x.st)
    t = trade(x.e, AAA)
    assert t and (t["quantity"], t["entry_price"]) == (gekauft, 108.3) and [-s["quantity"] for s in x.b.stops(AAA)] == [gekauft], (t, x.b.stops())


def test_11_die_watchlist_ist_im_falschen_moment_unlesbar():
    """watchlist.json wird gerade gespeichert und ist einen Moment lang nicht lesbar, genau als der Bot nachsieht, ob im Depot fremde Stücke liegen.
    In diesem Durchlauf kauft er nichts, eine Minute später schon. Sonst kaufte er, obwohl diese Prüfung ausgefallen ist."""
    x = kaufsignal()
    echt = x.e.watchlist_getter

    def gerade_nicht():
        x.e.watchlist_getter = echt
        raise ValueError("watchlist.json ist leer")
    x.e.watchlist_getter = gerade_nicht
    minuten(x.e, 1, x.st)
    assert not x.b.gesendet, x.b.gesendet
    minuten(x.e, 1, x.st)
    assert len(x.b.kaeufe()) == 1 and trade(x.e, AAA)


def test_12_der_mensch_kauft_daneben_und_rundet():
    """Die Order des Bots wird nicht ausgeführt, er storniert sie. Kurz davor kauft ein Mensch für einen festen Betrag 0,123456 Stück derselben Aktie
    und trägt 0.1235 ein. Die Order-Historie antwortet nicht. Alles im Depot gehört laut Datei dem Menschen, der Bot hat also nichts gekauft. Sonst
    stünde im Journal ein Kauf über weniger als null Stück."""
    x = kaufsignal()
    x.b.limit_nach_s = 9999.0

    def mensch_kauft():
        x.b.depot[AAA] = [0.123456, 108.5]
        eintragen(x.e, {AAA: 0.1235})
        x.b.stoere("GET", HISTORIE, 500, mal=999)
    kurz_davor(x.e.client, "cancel_order", mensch_kauft)
    minuten(x.e, 3, x.st)
    assert not x.e.journal.get_trades() and not x.b.stops() and x.b.orders[0]["status"] == "CANCELLED", x.e.journal.get_trades()


def test_13_die_historie_antwortet_nur_einmal():
    """Die Order des Bots wird nicht ausgeführt. Kurz bevor er sie storniert, kauft ein Mensch eine halbe derselben Aktie, eingetragen hat er sie noch
    nicht. Die Order-Historie zeigt einmal, dass die Order des Bots nichts gekauft hat, danach antwortet sie nicht mehr. Das genügt: Die halbe Aktie
    gehört nicht dem Bot. Sonst sähe er noch einmal nach, hielte sie für seine und verkaufte sie irgendwann."""
    x = kaufsignal()
    x.b.limit_nach_s = 9999.0
    kurz_davor(x.e.client, "cancel_order", lambda: mensch(x.b, 0.5))
    echt = x.e._kauf_laut_historie

    def danach_stille(*a):
        antwort = echt(*a)
        x.b.stoere("GET", HISTORIE, 500, mal=999)
        return antwort
    x.e._kauf_laut_historie = danach_stille
    minuten(x.e, 5, x.st)
    assert not x.e.journal.get_trades() and not x.b.stops() and x.b.menge(AAA) == 0.5, (x.e.journal.get_trades(), x.b.stops())


# ================================================================ Abgleich: Stücke oder Stop sind weg
def spurlos_weg(order: dict) -> None:
    """Trading 212 zeigt diese Order nirgends mehr, weder bei den offenen noch in der Order-Historie."""
    order["status"] = "WEG"


def test_14_es_fehlen_stuecke_und_die_historie_stockt():
    """Dem Bot fehlt spurlos eine halbe von zwei Aktien. Er fragt die Order-Historie zweimal je Durchlauf, erst nach einem Verkauf, dann nach seinem
    Kauf, und die zweite Frage bleibt jedes Mal ohne Antwort. Nach zehn Durchläufen meldet er, dass etwas fehlt. Fällt der Kurs unter den Stop,
    verkauft er, was noch da ist. Sonst bräche jeder Durchlauf vorher ab, und der Bot verkaufte nie, oder niemand erführe davon."""
    b, e = position(2.0)
    b.depot[AAA][0], echt = 1.5, e._kauf_nachrechnen

    def ohne_antwort(*a):
        b.stoere("GET", HISTORIE, 500, mal=99)
        try:
            return echt(*a)
        finally:
            b.stoerungen.clear()
    e._kauf_nachrechnen = ohne_antwort
    minuten(e, 9)
    assert not gemeldet("fehlen Stücke")
    minuten(e, 2)
    assert gemeldet("fehlen Stücke") == 1 and trade(e, AAA)["quantity"] == 2.0, MELDUNGEN
    b.titel[AAA]["kurs"] = 94.9
    minuten(e, 2)
    assert verkauft(b)[-1] == 1.5 and not b.depot, (verkauft(b), b.depot, MELDUNGEN)


def test_15_aktie_und_stop_sind_weg_der_mensch_hat_eine_andere_order_offen():
    """Die Aktie des Bots und sein Stop sind bei Trading 212 verschwunden, und die Order-Historie zeigt nicht, warum. In einem anderen Titel wartet
    noch eine Kauf-Order des Menschen. Nach zehn Durchläufen schließt der Bot den Trade. Sonst hielte er jede offene Order für seinen Stop: Der Trade
    bliebe offen, und er kaufte nie wieder etwas."""
    b, e = position()
    spurlos_weg(b.stops(AAA)[0])
    del b.depot[AAA]
    b.neu(BBB, 50.0)
    assert b._neue_order("LIMIT", {"ticker": BBB, "quantity": 1.0, "limitPrice": 40.0}).status_code == 200
    minuten(e, 9)
    assert trade(e, AAA), "ein paar Minuten kann das Depot auch nur nachhinken"
    minuten(e, 2)
    assert trade(e, AAA) is None and len(b.offen()) == 1, MELDUNGEN


# ================================================================ Verkaufen
def haengt(b) -> None:
    """Die nächste Marktorder nimmt Trading 212 an, führt sie aber noch nicht aus (Handel ausgesetzt). Später: b._fuehre_aus(b.orders[-1], Kurs,
    Anteil)"""
    echt = b._fuehre_aus

    def noch_nicht(*a):
        b._fuehre_aus = echt
    b._fuehre_aus = noch_nicht


def teile(e) -> list:
    """Die geschlossenen Einträge im Journal, kleine zuerst: (Stück, Kurs)"""
    return sorted((t["quantity"], t["exit_price"]) for t in geschlossen(e))


def test_16_ein_teil_ist_verkauft_und_das_journal_ist_gesperrt():
    """Der Verkauf wartet bei Trading 212. Eine Minute später sind 0,4 von 1 Aktie verkauft, den Rest der Order hat Trading 212 verworfen. Genau dann
    ist das Journal einen Moment lang gesperrt. Danach trägt der Bot den Teil ein und verkauft den Rest, beides noch im selben Durchlauf. Sonst bräche
    der Durchlauf ab, oder der Rest läge eine Minute länger ohne Stop da, während der Kurs fällt."""
    b, e = position()
    b.titel[AAA]["kurs"] = 94.9
    haengt(b)
    minuten(e, 1)
    assert trade(e, AAA) and b.menge(AAA) == 1.0 and len(b.offen()) == 1
    b._fuehre_aus(b.orders[-1], 94.8, 0.4)
    auf, echt = journal_gesperrt(e), e._exit_position

    def danach_wieder_frei(*a, **k):
        try:
            return echt(*a, **k)
        finally:
            e._exit_position = echt
            auf()
    e._exit_position = danach_wieder_frei
    minuten(e, 1)
    assert not b.depot and trade(e, AAA) is None and teile(e) == [(0.4, 94.8), (0.6, 94.9)], (b.depot, teile(e), trade(e, AAA))


def test_17_der_stop_eines_menschen_liegt_auf_der_aktie_des_bots():
    """Der Stop im Markt ist ausgeschaltet. Ein Mensch hat deshalb in der App selbst einen auf die Aktie des Bots gelegt. Der Kurs fällt unter den
    Stop des Bots, und Trading 212 lehnt den Verkauf ab, weil die Aktie für den Stop des Menschen reserviert ist. Genau jetzt kommt das Depot einmal
    leer an. Der Mensch hält keine eigenen, also storniert der Bot den Stop und verkauft. Sonst bliebe die Aktie liegen, während der Kurs weiter
    fällt."""
    b = Broker()
    b._zeige = lambda o: {**Broker._zeige(o), "initiatedFrom": o.get("von", "API")}
    e = bot(b, einstellungen=OHNE_MARKT_STOP)
    kaufe(e, b, AAA, 1.0, 100.0, 95.0)
    assert b._neue_order("STOP", {"ticker": AAA, "quantity": -1.0, "stopPrice": 90.0}).status_code == 200
    b.orders[-1]["von"] = "WEB"
    b.titel[AAA]["kurs"] = 94.9
    kurz_davor(e.broker_stops, "release", lambda: b.stoere("GET", DEPOT, lambda: httpx.Response(200, json=[])))
    minuten(e, 1, OHNE_MARKT_STOP)
    assert not b.depot and not b.stops() and trade(e, AAA) is None, (b.depot, b.stops(), MELDUNGEN)


def test_18_trend_ausstieg_und_kill_switch_im_selben_moment():
    """Die Aktie hat unter ihrem 10-Tage-Mittel geschlossen, der Bot will raus. Das prüft er nur einmal am Tag. Genau dann drückt jemand den
    Kill-Switch, und der Durchlauf überlässt ihm den Verkauf. Der Kill-Switch hat aber keine Verbindung und verkauft nichts. Eine Viertelstunde später
    drückt ein Mensch auf Start, und der Bot holt den Ausstieg nach. Sonst hielte er ihn für erledigt und die Aktien bis zum nächsten Tag."""
    b, e, _ = trend_position(BRUCH)
    b.titel[AAA]["kurs"] = 101.0
    kurz_davor(e, "_verkauf_lage", e._stop_event.set)
    e._tick(OHNE_MARKT_STOP)
    b.stoere("POST", "/market", "keine_verbindung", mal=9)
    e.kill()
    assert trade(e, AAA) and b.menge(AAA) == 2.0
    b.stoerungen.clear()
    UHR.vor(minutes=15)
    gestartet(e)
    minuten(e, 1, OHNE_MARKT_STOP)
    assert trade(e, AAA) is None and not b.depot, (b.depot, MELDUNGEN)


# ================================================================ Kill-Switch
def test_19_kill_nach_einem_verkauf_ohne_antwort():
    """Von 1,53 Aktien des Bots ist schon länger nur noch eine da. Der Kurs fällt unter den Stop, er verkauft sie, und die Antwort geht verloren. In
    der Minute danach kauft ein Mensch selbst eine, und jemand drückt den Kill-Switch. Dabei ist das Depot einmal nicht abrufbar. Trading 212 lehnt
    1,53 ab, und der Bot sendet nichts Zweites: Die eine Aktie im Depot kann auch dem Menschen gehören. Sonst verkaufte er sie ihm."""
    b, e = position(1.53)
    b.depot[AAA][0] = 1.0
    minuten(e, 12)
    b.historie_nach_s = 300.0
    b.titel[AAA]["kurs"] = 94.9
    b.stoere("POST", "/market", "antwort_weg", erst_nach=1)          # die erste Order über 1,53 lehnt Trading 212 ab
    minuten(e, 1)
    assert verkauft(b) == [1.53, 1.0] and not b.depot and trade(e, AAA), (verkauft(b), b.depot)
    mensch(b, 1.0)
    b.stoere("GET", DEPOT, 502, erst_nach=1)                         # der erste Blick ins Depot klappt noch
    antwort = e.kill()
    assert b.menge(AAA) == 1.0 and "nicht gesendet" in str(antwort["errors"]), (b.depot, antwort)


def test_20_ein_teil_ist_schon_gebucht_und_das_journal_klemmt():
    """Der Stop im Markt hat 0,4 von 1 Aktie verkauft, den Rest der Order hat Trading 212 verworfen. Jemand drückt den Kill-Switch. Er verkauft die
    übrigen 0,6 und trägt beide Teile ein. Direkt nach dem ersten Eintrag ist das Journal einmal gesperrt. Jeder Teil steht trotzdem genau einmal
    darin, mit seinem Kurs. Sonst stünden die 0,4 doppelt da, und Gewinn und Verlust stimmten nicht."""
    b, e = position()
    b._fuehre_aus(b.stops(AAA)[0], 94.72, 0.4)
    b.titel[AAA]["kurs"], echt = 94.0, e.journal.log_exit

    def gesperrt():
        raise sqlite3.OperationalError("database is locked")

    def danach_einmal_gesperrt(*a, **k):
        ergebnis = echt(*a, **k)
        e.journal.log_exit = echt
        kurz_davor(e.journal, "get_open_trade_for_ticker", gesperrt)
        return ergebnis
    e.journal.log_exit = danach_einmal_gesperrt
    antwort = e.kill()
    assert not b.depot and teile(e) == [(0.4, 94.72), (0.6, 94.0)] and trade(e, AAA) is None, (b.depot, teile(e), antwort)


def test_21_kill_nach_einem_halb_ausgefuehrten_verkauf():
    """Der Stop im Markt ist spurlos verschwunden, und der Kurs fällt darunter. Der Bot verkauft selbst, Trading 212 führt 0,6 von 1,53 Aktien aus und
    verwirft den Rest. Dann drückt jemand den Kill-Switch, und er verkauft die übrigen 0,93. Sonst dächte er, der verschwundene Stop hätte sie
    verkauft, und sie lägen ohne Stop im Depot, obwohl der Bot jetzt aus ist."""
    b, e = position(1.53)
    spurlos_weg(b.stops(AAA)[0])
    b.titel[AAA]["kurs"] = 94.9
    minuten(e, 1)
    assert not b.gesendet, "eine Minute lang wartet er ab, ob der Stop verkauft hat"
    haengt(b)
    minuten(e, 1)
    assert verkauft(b) == [1.53]
    b._fuehre_aus(b.orders[-1], 94.8, 0.6 / 1.53)
    antwort = e.kill()
    assert verkauft(b) == [1.53, 0.93] and not b.depot and teile(e) == [(0.6, 94.8), (0.93, 94.9)], (verkauft(b), b.depot, teile(e), antwort)


def test_22_kill_und_der_mensch_hat_gerade_verkauft_und_gekauft():
    """Der Verkauf des Bots geht nur zum Teil durch, 0,6 von 1,53 Aktien. Dann klappt jemand den Rechner zu. Die übrigen 0,93 verkauft ein Mensch in
    der App und kauft sich gleich danach selbst 2,13. Eine Viertelstunde später läuft der Rechner wieder, und jemand drückt sofort den Kill-Switch. Er
    sieht in der Order-Historie, dass die Aktien des Bots alle weg sind, und verkauft nichts. Sonst verkaufte er 0,93 Aktien des Menschen."""
    b, e = position(1.53)
    b.titel[AAA]["kurs"] = 94.9
    haengt(b)
    minuten(e, 1)
    b._fuehre_aus(b.orders[-1], 94.8, 0.6 / 1.53)
    mensch(b, -0.93)
    mensch(b, 2.13)
    UHR.vor(minutes=15)
    antwort = e.kill()
    assert verkauft(b) == [1.53] and b.menge(AAA) == 2.13 and trade(e, AAA) is None, (verkauft(b), b.depot, teile(e), antwort)


def test_23_alles_verkaufen_trotz_stop_des_menschen():
    """Bot und Mensch halten je zwei Stück derselben Aktie, und der Mensch hat in der App selbst einen Stop auf seine gelegt. Jemand drückt den
    Kill-Switch mit „alles verkaufen“, und das Depot zeigt noch eine halbe Minute lang den alten Stand. Auch die des Menschen gehen raus, sein Stop
    wird dafür storniert. Sonst blieben sie liegen, obwohl ausdrücklich alles verkauft werden sollte."""
    b, e, _ = beide([], [2.0])
    e.watchlist_getter = lambda: [{"yf_symbol": "AAA", "t212_ticker": AAA, "name": "AAA", "market": "US"}]
    assert b._neue_order("STOP", {"ticker": AAA, "quantity": -2.0, "stopPrice": 80.0}).status_code == 200
    b.orders[-1]["von"] = "WEB"
    minuten(e, 3)
    depot_hinkt(b, e, 30)
    antwort = e.kill(liquidate_all=True)
    assert not b.depot and not b.stops() and trade(e, AAA) is None, (b.depot, b.stops(), antwort)


def test_24_alles_verkaufen_und_das_depot_hinkt_nach():
    """Der Bot hält fünf Aktien. Ein Mensch verkauft in der App eine davon und gleich darauf noch eine, das Depot zeigt erst die erste, die
    Order-Historie noch keine. Jemand drückt den Kill-Switch mit „alles verkaufen“. Trading 212 lehnt fünf ab und nennt dabei, wie viele noch da sind:
    drei. Die verkauft er. Sonst versuchte er es mit vier, Trading 212 lehnte wieder ab, und alles bliebe liegen, ohne Stop."""
    b, e = position(5.0)
    b.historie_nach_s = 300.0
    mensch(b, -1.0)
    depot_hinkt(b, e, 60)
    mensch(b, -1.0)
    b.stoere("POST", "/market", (400, '{"code": "selling-equity-not-owned", "detail": "Selling more equities than owned, owned: 3.0"}'))
    antwort = e.kill(liquidate_all=True)
    assert verkauft(b)[:2] == [5.0, 3.0] and not b.depot, (verkauft(b), b.depot, antwort)


# ================================================================ Tagesverlust, Client
def test_25_tagesstart_laesst_sich_nicht_speichern():
    """data/tagesstart.json lässt sich nicht anlegen (Platte voll, keine Rechte). Der Kurs liegt unter dem Stop, und der Bot verkauft trotzdem gleich
    im ersten Durchlauf. Sonst bräche jeder Durchlauf vorher ab, und seine Aktien schützte nur noch der Stop im Markt."""
    b = Broker()
    e = bot(b)
    kaufe(e, b, AAA, 1.0, 100.0, 95.0)
    (e.ordner / "tagesstart.json.tmp").mkdir()                       # steht im Weg: Die Datei lässt sich nicht anlegen
    b.titel[AAA]["kurs"] = 94.9
    minuten(e, 1)
    assert verkauft(b) == [1.0] and trade(e, AAA) is None and not (e.ordner / "tagesstart.json").exists(), (verkauft(b), MELDUNGEN)


def test_26_das_storno_klappt_erst_nach_vier_sekunden():
    """Neben der einen Aktie des Bots liegen drei eines Menschen. Der Kurs fällt unter den Stop, und Trading 212 nimmt das Storno des Stops im Markt
    vier Sekunden lang nicht an. Der Bot lässt zwischen seinen drei Versuchen immer mehr Zeit, der dritte klappt, und er verkauft im selben Durchlauf.
    Sonst gäbe er nach zwei Sekunden auf und verkaufte erst eine Minute später, zu einem schlechteren Kurs."""
    b, e = position(1.0, 3.0)
    minuten(e, 15)
    b.titel[AAA]["kurs"], echt, versuche = 94.9, b._bearbeite, []

    def storno_klemmt(methode, *rest):
        if methode == "DELETE":
            versuche.append(UHR.jetzt)
            if UHR.jetzt < versuche[0] + 4.0:
                return httpx.Response(500, text="klemmt")
        return echt(methode, *rest)
    b._bearbeite = storno_klemmt
    minuten(e, 1)
    assert verkauft(b) == [1.0] and b.menge(AAA) == 3.0 and trade(e, AAA) is None, (verkauft(b), versuche, MELDUNGEN)


class DeutscherRechner(datetime):
    """So rechnet Python auf einem Rechner mit deutscher Zeit, egal wo dieser Test läuft."""

    def timestamp(self):
        return super().timestamp() if self.tzinfo else self.replace(tzinfo=BERLIN).timestamp()


def test_27_uhrzeit_ohne_zeitzone():
    """Trading 212 nennt Uhrzeiten in Weltzeit, mit einem Z am Ende. Fehlt das Z einmal, gilt das weiter. Der Bot läuft auf einem Rechner mit
    deutscher Zeit, und auf einen Verkauf fehlt die Antwort. Er sucht ihn nach Menge und Uhrzeit in der Order-Historie und findet ihn sofort. Sonst
    läge die Zeit eine Stunde daneben, er fände seine eigene Order nicht und hielte den Verkauf für unklar."""
    b, e = position()
    b._zeige = lambda o: {**Broker._zeige(o), "createdAt": o["createdAt"].rstrip("Z")}
    b.titel[AAA]["kurs"] = 94.9
    b.stoere("POST", "/market", "antwort_weg")
    tc.datetime = DeutscherRechner
    try:
        minuten(e, 1)
    finally:
        tc.datetime = datetime
    assert verkauft(b) == [1.0] and trade(e, AAA) is None and not gemeldet("unklar"), (verkauft(b), trade(e, AAA), MELDUNGEN)


if __name__ == "__main__":
    alle({name: fn for name, fn in globals().items() if name.startswith(tuple(sys.argv[1:]) or "test_")},
         "Stellen mit Geld, an denen kein Test einen Fehler bemerkt hätte")
