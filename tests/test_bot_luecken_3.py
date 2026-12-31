"""Tests: neun Stellen im Bot, an denen kein Test einen Fehler bemerkt hätte.

Fortsetzung von test_bot_luecken_2.py. Heute macht der Bot an jeder dieser Stellen alles richtig. Eine spätere Änderung könnte dort aber Geld
kosten, ohne dass ein Test rot wird. Aufgefallen ist das bei der Prüfung der Mutationstests (gemeinsam/wissen/mutationstests.md): Diese Fehler
standen in der Liste derer, die nichts ändern, und das stimmte nicht. Der letzte Satz jedes Tests sagt, was sonst passiert.
Echter Client, echte Engine, nur Trading 212 ist nachgebaut (tests/nachbau_t212.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_luecken_3.py             alle Tests
        python tests/test_bot_luecken_3.py test_03     nur Tests, deren Name so beginnt"""
import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import sys

from nachbau_t212 import A, B, MELDUNGEN, SET, T212MitBuch, Uhr, bot, broker, gesperrt, im_journal, journal, tick
from test_ablaeufe import NUR_A, eigene, stirbt

from app import state_file

TITELLISTE = "/equity/metadata/instruments"


def minuten(e, anzahl):
    """So viele Durchläufe im Abstand von einer Minute, keiner darf stolpern."""
    for _ in range(anzahl):
        assert (r := tick(e)) == "ok", r


def neben_einem_menschen(stueck, in_datei=None, **mehr):
    """Der Bot hält AAA, sein Stop liegt im Markt. Seit einer Viertelstunde hält auch ein Mensch `stueck` davon und hat sie eingetragen (`in_datei`,
    sonst genau). Zurück kommen Broker, Bot, Ordner und die Stückzahl des Bots."""
    b = broker(T212MitBuch)
    e, o = bot(b, **mehr)
    minuten(e, 4)
    b.von_hand_kaufen(A, stueck)
    eigene(o, {A: in_datei or stueck})
    minuten(e, 15)
    assert [x["ticker"] for x in b.stops()].count(A) == 1 and im_journal(e) > 0
    return b, e, o, im_journal(e)


def verkauft(b, t=A):
    """Was der Bot am Markt verkauft hat, je Order die Stückzahl. Ohne Stops im Markt und ohne die Verkäufe des Menschen."""
    return [x["filledQuantity"] for x in b.verkaeufe() if x["ticker"] == t and not x.get("_mensch")]


def unter_den_stop(b, e, t=A):
    """Der Kurs fällt knapp unter den Stop im Journal. Der Stop im Markt liegt etwas tiefer und löst noch nicht aus."""
    b.kurs[t] = round(next(x["stop_loss"] for x in journal(e) if x["ticker"] == t) - 0.01, 2)


# ================================================================ Kaufsperre nach einem Absturz
def nach_absturz_beim_kauf():
    """Der Bot stirbt, direkt nachdem er einen Kauf gesendet hat, und startet neu. Die Nummer der Order kennt er nicht, deshalb gilt die Kaufsperre."""
    b = broker()
    e, o = bot(b, wl=NUR_A)
    stirbt(e, "direkt nach dem Senden")
    Uhr.vor(15)
    assert gesperrt(o)
    return b, o, bot(b, o, wl=NUR_A)[0]


def test_01_kaufsperre_laesst_sich_erst_spaeter_loeschen():
    """Der Bot trägt den Kauf nach, aber data/order_unklar.json ist gerade in einem anderen Programm offen und lässt sich nicht löschen. Eine Minute
    später ist sie frei, und die Sperre geht weg. Sonst bliebe sie für immer, und der Bot kaufte nie wieder etwas."""
    b, o, e = nach_absturz_beim_kauf()
    echt = state_file.loeschen

    def offen(pfad):
        raise PermissionError(13, "Der Prozess kann nicht auf die Datei zugreifen", str(pfad))
    state_file.loeschen = offen
    try:
        minuten(e, 1)
    finally:
        state_file.loeschen = echt
    assert im_journal(e) == b.bestand(A) > 0 and gesperrt(o), "eingetragen, aber noch gesperrt"
    minuten(e, 1)
    assert not gesperrt(o) and len(b.kaeufe()) == 1, MELDUNGEN


def test_02_zweiter_absturz_beim_nachtragen():
    """Der Bot trägt den Kauf nach und stirbt gleich danach noch einmal, die Kaufsperre liegt noch da. Nach dem nächsten Start sieht er, dass der Kauf
    schon im Journal steht, und löst sie. Sonst bliebe sie für immer, und der Bot kaufte nie wieder etwas."""
    b, o, e = nach_absturz_beim_kauf()
    stirbt(e, "nach dem Journal-Eintrag")
    Uhr.vor(15)
    e, _ = bot(b, o, wl=NUR_A)
    assert im_journal(e) == b.bestand(A) > 0 and gesperrt(o), "eingetragen, aber noch gesperrt"
    minuten(e, 1)
    assert not gesperrt(o) and len(b.kaeufe()) == 1 and im_journal(e) == b.bestand(A), MELDUNGEN


# ================================================================ Ein Mensch hält denselben Titel
def test_03_der_mensch_hat_seine_zahl_gerundet():
    """Der Mensch hält 5,123456 Stück, in seiner Datei steht 5.1235. Er verkauft in der App so viele, wie der Bot hat (meint also dessen), und speichert
    die Datei noch einmal. Die Historie zeigt das erst nach zweieinhalb Minuten, vorher fällt der Kurs unter den Stop. Was jetzt noch im Depot
    liegt, gehört dem Menschen. Sonst verkaufte der Bot davon noch einmal so viele, wie er selbst hatte."""
    b, e, o, bot_hat = neben_einem_menschen(5.123456, in_datei=5.1235, wl=NUR_A)
    b.hist_verzug = 150.0
    b.von_hand_verkaufen(A, bot_hat, stops_weg=False)
    eigene(o, {A: 5.1235})
    unter_den_stop(b, e)
    minuten(e, 8)
    assert not verkauft(b) and b.bestand(A) == 5.123456 and not journal(e), (verkauft(b), b.pos, journal(e), MELDUNGEN)


def test_04_ein_ungeklaerter_titel_haelt_die_anderen_nicht_auf():
    """Der Mensch hat seine Aktie AAA verkauft und die Datei nicht berichtigt. Der Bot wartet dort auf ihn. In dieser Zeit verkauft der Stop im Markt BBB,
    und das steht eine Minute später im Journal. Sonst bliebe BBB für immer offen und nähme einem neuen Kauf den Platz weg."""
    b, e, _, bot_hat = neben_einem_menschen(1.0, settings={**SET, "swing_max_open_positions": 3})
    b.von_hand_verkaufen(A, 1.0, stops_weg=False)
    minuten(e, 15)
    assert [t["ticker"] for t in journal(e)] == [A, B] and len(b.stops()) == 2
    b.kurs_setzen(B, round(next(x["stopPrice"] for x in b.stops() if x["ticker"] == B) - 0.05, 2))
    assert b.bestand(B) == 0
    minuten(e, 1)
    assert [t["ticker"] for t in journal(e)] == [A] and im_journal(e) == b.bestand(A) == bot_hat, (journal(e), b.pos, MELDUNGEN)


def test_05_ein_frueherer_stop_zaehlt_nicht_mehr():
    """Der Stop im Markt verschwindet bei Trading 212 spurlos. Der Bot wartet zehn Minuten und setzt einen neuen. Stunden später verkauft der Mensch seine
    eigene Aktie und berichtigt die Datei nicht, dann fällt der Kurs unter den Stop: Der Bot verkauft alle seine Stücke. Sonst hielte er wegen des
    alten Stops eine zurück, und die läge ohne Stop im Depot."""
    b, e, _, bot_hat = neben_einem_menschen(1.0, wl=NUR_A)
    b.orders.remove(b.stops()[0])
    einstand = journal(e)[0]["entry_price"]
    for schritt in range(1, 9):                      # der Kurs steigt, beim Nachziehen fällt auf, dass der Stop weg ist
        b.kurs[A] = round(einstand * (1 + 0.02 * schritt), 2)
        minuten(e, 1)
    assert e.broker_stops.verschwunden and not b.stops()
    minuten(e, 30)
    assert len(b.stops()) == 1
    Uhr.vor(3 * 3600)
    minuten(e, 1)
    b.von_hand_verkaufen(A, 1.0, stops_weg=False)
    minuten(e, 20)
    unter_den_stop(b, e)
    minuten(e, 60)
    assert verkauft(b) == [bot_hat] and not b.bestand(A) and not journal(e), (verkauft(b), b.pos, journal(e), MELDUNGEN)


# ================================================================ Kill-Switch
def test_06_kill_switch_verschweigt_keinen_rest():
    """Der Stop im Markt hat gerade 0,4 Stück verkauft, den Rest hat Trading 212 verworfen. Da drückt jemand den Kill-Switch, und auch der bekommt nur 0,7 Stück
    los. Er sagt, dass noch welche im Depot liegen, und im Journal bleiben sie offen. Sonst hieße es „verkauft“, und der Rest läge ohne Stop
    im Depot, ohne dass es jemand weiß."""
    b = broker(T212MitBuch)
    e, _ = bot(b, wl=NUR_A)
    minuten(e, 2)
    stop = b.stops()[0]
    b.fuelle(stop, 0.4)
    stop["status"] = "CANCELLED"

    def nur_ein_teil(order):
        Uhr.wecker.append((Uhr.mono + 0.6, lambda: order.update(status="CANCELLED")))
        return [(0.5, 0.7)]
    b.fuellplan = nur_ein_teil
    r = e.kill()
    assert verkauft(b) == [0.7] and im_journal(e) == b.bestand(A) > 0, (verkauft(b), b.pos, journal(e))
    assert not r["closed_positions"] and "der Rest liegt noch im Depot" in str(r["errors"]), r


# ================================================================ Die Titelliste von Trading 212
def test_07_titelliste_laesst_sich_nicht_auffrischen():
    """Der Bot hat die Titelliste schon einmal geladen. Zwei Stunden später will er sie auffrischen, und Trading 212 antwortet mit einem Fehler. AAA bricht aus,
    und er kauft mit der alten Liste. Sonst kaufte er nichts, solange die Störung dauert, und niemand erführe davon."""
    b = broker()
    e, _ = bot(b, wl=NUR_A)
    boerse_offen, e._session_minutes = e._session_minutes, lambda markt: (False, 0.0, 0.0)
    minuten(e, 3)
    assert TITELLISTE in {pfad for _, pfad in b.zaehler} and not b.posts, "geladen, aber noch nichts gekauft"
    Uhr.vor(2 * 3600)
    b.bei_get = lambda pfad, nr: "502" if pfad == TITELLISTE else None
    e._session_minutes = boerse_offen
    minuten(e, 3)
    assert len(b.kaeufe()) == 1 and im_journal(e) == b.bestand(A) > 0, MELDUNGEN


def test_08_titelliste_war_noch_nie_da():
    """Der Bot ist gerade erst gestartet, und Trading 212 gibt die Titelliste nicht heraus. Ein Titel aus dem Markt EU bricht aus. Der Bot kauft ihn auf zwei
    Stellen genau, so wie sonst auch. Sonst kaufte er nur ganze Stücke, also viel weniger als gerechnet, bei teuren Titeln gar nichts."""
    b = broker()
    b.bei_get = lambda pfad, nr: "502" if pfad == TITELLISTE else None
    e, _ = bot(b, settings={**SET, "swing_allowed_markets": ["EU", "US"]}, wl=[{**NUR_A[0], "market": "EU"}])
    minuten(e, 3)
    assert e.client.get_min_trade_quantity(A) == 0.01
    assert len(b.kaeufe()) == 1 and im_journal(e) == b.bestand(A) != int(b.bestand(A)), (b.pos, MELDUNGEN)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn) and (not sys.argv[1:] or name.startswith(tuple(sys.argv[1:]))):
            fn()
            print("OK:", name)
    print("ALLE TESTS BESTANDEN: neun Stellen, an denen kein Test einen Fehler bemerkt hätte")
