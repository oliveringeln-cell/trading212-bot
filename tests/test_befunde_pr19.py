"""Funde aus der Pruefung von PR #19 (2026-12-28), jeder als kleiner Ablauf: Stuecke eines Menschen im selben Titel, ein Depot, das
leer oder verspaetet ankommt, Aktiensplit, Verkauf von Hand, teilweise ausgefuehrte Orders, Knoepfe nach einem Neustart, Meldungen.
Echter Client, echte Engine, nur Trading 212 ist nachgebaut (tests/nachbau_t212.py). Kein Netz, kein Konto.
Start:  python tests/test_befunde_pr19.py            alle Tests
        python tests/test_befunde_pr19.py test_a     nur Tests, deren Name so beginnt"""
import json, os, pathlib, sqlite3, sys, tempfile, threading, time

import httpx

from nachbau_t212 import (A, B, ECHTES_SLEEP, KURS, MELDUNGEN, SET, Absturz, T212MitBuch, Uhr, be, bot, broker, gesperrt, im_journal, journal,
                          letzter_trade, tick)
from test_ablaeufe import NUR_A, eigene, nicht_schreibbar, schleife, verkaufs_posts
from app.config import DEFAULT_SETTINGS
from app.state import BotStatus

ECHTES_SESSION_MINUTES = be.BotEngine._session_minutes

EIGEN = 5.0                                           # so viele Stuecke desselben Titels haelt der Mensch


def gekauft(mensch=0.0, bestaetigt=True, wl=NUR_A, **wie):
    """Bot hat A gekauft, sein Stop liegt im Markt. Wahlweise hat danach ein Mensch Stuecke desselben Titels gekauft."""
    b = broker(T212MitBuch); e, o = bot(b, wl=wl, **wie); tick(e)
    assert im_journal(e) == b.gehoert("bot") > 0 and len(b.stops()) == 1, MELDUNGEN
    if mensch:
        b.von_hand_kaufen(A, mensch)
        if bestaetigt:
            eigene(o, {A: mensch})
        tick(e); tick(e)
    MELDUNGEN.clear()
    return b, e, o


def starten(e, auto=False):
    """Start-Knopf oder auto_start. Der Bot-Thread laeuft hier nicht wirklich: Er liefe sonst neben tick() her und danach alle 60 Sekunden
    in die naechsten Tests hinein."""
    class Faden:
        def __init__(self, target=None, daemon=None):
            self.an = False
        def start(self):
            self.an = True
        def is_alive(self):
            return self.an
        def join(self, timeout=None):
            pass
    echt = be.threading.Thread
    be.threading.Thread = Faden
    try:
        e.start(auto=auto)
    finally:
        be.threading.Thread = echt


def stop_faellt(b):
    """Kurssprung unter den Stop im Markt: Er loest aus und verkauft die Stuecke des Bots."""
    b.kurs_setzen(A, round(b.stops()[0]["stopPrice"] - 0.05, 2))
    assert b.gehoert("bot") == 0


def nur_historie(antwort):
    """Nur die Order-Historie ist gestoert, alles andere antwortet."""
    return lambda pfad, n: antwort() if pfad == "/equity/history/orders" else None


def meldung(teil):
    return [f"{titel} | {text}" for titel, text in MELDUNGEN if teil in titel + text]


# ================================================================ A) Stuecke eines Menschen im selben Titel
def test_a1_stop_ausgeloest_und_die_historie_schweigt():
    """Der Stop hat die Stuecke des Bots verkauft, im Depot liegen nur noch die des Menschen. Die Historie zeigt das nicht sofort.
    Vorher verkaufte der Bot ein zweites Mal und nahm dafuer die Stuecke des Menschen."""
    for name, antwort, verzug in (("gesund", None, 0.0), ("HTTP 502", lambda: "502", 0.0), ("HTTP 429", lambda: httpx.Response(429, text=""), 0.0),
                                  ("Zeitueberschreitung", lambda: "timeout", 0.0), ("20 s verspaetet", None, 20.0), ("3 Minuten verspaetet", None, 180.0)):
        b, e, o = gekauft(EIGEN)
        kurs = round(b.stops()[0]["stopPrice"] - 0.05, 2)
        b.hist_verzug = verzug
        if antwort:
            b.bei_get = nur_historie(antwort)
        stop_faellt(b)
        for _ in range(3):
            tick(e)
            assert b.bestand(A) == EIGEN and not verkaufs_posts(b) and not b.stops(), f"{name}: {b.bestand(A)}, Stops {b.stops()}"
        b.bei_get = lambda pfad, n: None
        for _ in range(3):
            tick(e)
        z = letzter_trade(e)
        assert not journal(e) and z["exit_price"] == kurs and z["exit_price_source"] == "broker", f"{name}: {z}"
        assert b.bestand(A) == EIGEN and not b.offen(), name
    print("OK A1: Stop ausgeloest, Historie gestoert oder verspaetet -> kein zweiter Verkauf, spaeter echter Kurs im Journal")


def test_a2_stop_loest_genau_beim_storno_aus():
    """Software-Stop erreicht, der Bot storniert seinen Stop im Markt, genau da loest der aus (404). Historie 3 s verspaetet."""
    b, e, o = gekauft(EIGEN)
    b.hist_verzug = 3.0
    stopp = b.stops()[0]
    b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
    b.bei_delete = lambda x, n: b.kurs_setzen(A, round(stopp["stopPrice"] - 0.02, 2))
    tick(e)
    assert b.bestand(A) == EIGEN and not verkaufs_posts(b)
    tick(e); tick(e)
    assert b.bestand(A) == EIGEN and not journal(e) and letzter_trade(e)["exit_price_source"] == "broker"
    print("OK A2: Stop loest beim Storno aus -> der Bot wartet auf die Historie, die Stuecke des Menschen bleiben")


def test_a3_storno_bestaetigt_und_trotzdem_ausgeloest():
    """Trading 212 bestaetigt das Storno (HTTP 200), der Stop loest beim weiteren Kursfall trotzdem aus."""
    for mensch in (0.0, EIGEN):
        b, e, o = gekauft(mensch)
        stopp = b.stops()[0]
        b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
        b.bei_delete = lambda x, n: "zu_spaet" if x is stopp else None
        b.bei_post = lambda x: b.kurs_setzen(A, round(stopp["stopPrice"] - 0.02, 2)) if x["type"] == "MARKET" else None
        tick(e)
        if stopp in b.offen():
            b.kurs_setzen(A, round(stopp["stopPrice"] - 0.02, 2))
        for _ in range(4):
            tick(e)
        assert b.gehoert("mensch") == b.bestand(A) == mensch and b.gehoert("bot") == 0, f"Mensch {mensch:g}: Depot {b.bestand(A)}"
        assert not journal(e) and not b.offen(), f"Mensch {mensch:g}: {journal(e)}"
    print("OK A3: Storno bestaetigt, Stop loest trotzdem aus -> insgesamt nur einmal verkauft")


def journal_kaputt(e):
    def wirft(*a, **k):
        raise sqlite3.DatabaseError("database disk image is malformed")
    for name in ("get_all_open_trades", "get_trades", "get_open_trade_for_ticker", "get_today_realized_pnl"):
        setattr(e.journal, name, wirft)


def test_a4_kill_neben_stuecken_eines_menschen():
    """Kill-Switch, waehrend die Historie nicht antwortet, und mit unlesbarem Journal."""
    b, e, o = gekauft(EIGEN)                          # Stop hat gerade ausgeloest, Historie weg
    stop_faellt(b)
    b.bei_get = nur_historie(lambda: "502")
    r = e.kill()
    assert b.bestand(A) == EIGEN and not verkaufs_posts(b) and A in str(r["errors"]), r

    b, e, o = gekauft(EIGEN)                          # Stop hat ausgeloest, Journal unlesbar
    stop_faellt(b); journal_kaputt(e)
    r = e.kill()
    assert b.bestand(A) == EIGEN and "Journal nicht lesbar" in r["errors"][0], r

    b, e, o = gekauft(EIGEN)                          # Stop liegt noch, Journal unlesbar: genau die Menge des Bots geht weg
    journal_kaputt(e)
    r = e.kill()
    assert b.bestand(A) == b.gehoert("mensch") == EIGEN and b.gehoert("bot") == 0 and not b.offen(), r
    print("OK A4: Kill-Switch bei toter Historie oder kaputtem Journal -> nur Stuecke des Bots")


def test_a5_zweimal_kill_nach_verkauf_ohne_antwort():
    """Der erste Verkauf kam an, die Antwort fehlte, die Historie zeigt ihn erst nach 60 s. Der Knopf wird gleich noch einmal gedrueckt."""
    b, e, o = gekauft(EIGEN)
    b.hist_verzug = 60.0
    b.bei_post = lambda x: "timeout" if len(verkaufs_posts(b)) == 1 else None
    for i in (1, 2, 3):
        r = e.kill()
        assert b.bestand(A) == EIGEN and len(verkaufs_posts(b)) == 1 and r["errors"], f"Kill {i}: {r}, Depot {b.bestand(A)}"
    Uhr.vor(120)
    e, _ = bot(b, o, wl=NUR_A)                        # am naechsten Tag: Das Journal wird mit dem echten Kurs nachgefuehrt
    tick(e)
    assert not journal(e) and letzter_trade(e)["exit_price_source"] == "broker" and b.bestand(A) == EIGEN
    print("OK A5: Kill-Switch mehrmals nach einem Verkauf ohne Antwort -> es bleibt bei einem Verkauf")


def test_a6_mensch_kauft_waehrend_der_stop_ausloest():
    """Der Stop hat verkauft, die Historie hinkt 25 s nach, im selben Moment kauft ein Mensch denselben Titel (noch nicht bestaetigt).
    Weniger oder mehr als der Bot hatte: Er haelt die Stuecke nicht fuer den Rest seiner Position."""
    for menge in (0.8, EIGEN):
        for ohne_antwort in (False, True):            # statt des Stops: eigener Verkauf, dessen Antwort fehlte
            b, e, o = gekauft()
            b.hist_verzug = 25.0
            if ohne_antwort:
                b.bei_post = lambda x: "timeout" if x["type"] == "MARKET" and len(verkaufs_posts(b)) == 1 else None
                b.auto_stop = False
                b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
                b.hist_verzug = 100.0
                tick(e, pause=0)
                assert b.gehoert("bot") == 0
            else:
                stop_faellt(b)
            b.von_hand_kaufen(A, menge)
            for _ in range(4):
                tick(e)
            wo = f"Mensch kauft {menge:g}, eigener Verkauf ohne Antwort: {ohne_antwort}"
            assert b.bestand(A) == menge and b.gehoert("mensch") == menge, f"{wo}: Depot {b.bestand(A)}"
            z = letzter_trade(e)
            assert not journal(e) and z["exit_price_source"] == "broker", f"{wo}: {z}"
            assert meldung("unbekannte Stücke"), f"{wo}: {MELDUNGEN}"
    print("OK A6: Kauf eines Menschen im selben Moment -> seine Stuecke bleiben, auch unbestaetigt")


def test_a7_mensch_kauft_waehrend_der_bot_kauft():
    """Zwischen Order und Blick ins Depot kauft ein Mensch denselben Titel. Vorher standen seine Stuecke als Kauf des Bots im Journal,
    samt Stop darauf."""
    def mit_kauf(menge, plan, verzug=0.0):
        b = broker(T212MitBuch); e, o = bot(b, wl=NUR_A)
        b.hist_verzug = verzug
        b.fuellplan = lambda x: [(s, abs(x["quantity"]) * teil) for s, teil in plan] if x["quantity"] > 0 else [(0.5, abs(x["quantity"]))]
        b.bei_post = lambda x: Uhr.wecker.append((Uhr.mono + 0.6, lambda: b.von_hand_kaufen(A, menge))) if x["type"] == "LIMIT" else None
        tick(e)
        return b, e, o

    for verzug in (0.0, 30.0):
        for menge in (0.4, EIGEN, 40.0):
            b, e, o = mit_kauf(menge, [(0.5, 1.0)], verzug)      # ganz ausgefuehrt
            for _ in range(3):
                tick(e)
            wo = f"Mensch kauft {menge:g}, Historie {verzug:g} s"
            assert im_journal(e) == b.gehoert("bot") > 0 and [abs(x["quantity"]) for x in b.stops()] == [b.gehoert("bot")], f"{wo}: {journal(e)}"
            assert meldung("unbekannte Stücke") and gesperrt(o), wo
    for menge in (0.4, EIGEN):
        b, e, o = mit_kauf(menge, [])                 # Kurs lief davon, die Order des Bots kauft nichts
        for _ in range(3):
            tick(e)
        assert not journal(e) and not b.stops() and b.gehoert("bot") == 0 and b.bestand(A) == menge, f"{menge:g}: {journal(e)}"
        assert meldung("unbekannte Stücke"), MELDUNGEN
        b, e, o = mit_kauf(menge, [(0.5, 0.4)])       # nur zu 40 % ausgefuehrt, dann storniert
        for _ in range(3):
            tick(e)
        assert abs(im_journal(e) - b.gehoert("bot")) < 1e-6 and b.gehoert("bot") > 0, f"{menge:g}: {im_journal(e)} {b.gehoert('bot')}"
    print("OK A7: ein Mensch kauft waehrend des Kaufs -> ins Journal kommt nur, was die eigene Order gekauft hat")


def test_a8_mensch_verkauft_stuecke_des_bots():
    """Beide halten denselben Titel, der Mensch verkauft in der App Stuecke des Bots."""
    def verkauft(menge, historie=True, gespeichert=True):
        b, e, o = gekauft(0.5)
        if not historie:
            b.bei_get = nur_historie(lambda: "502")
        b.von_hand_verkaufen(A, menge)
        if gespeichert:                               # so soll er es machen: Danach sagt er noch einmal, was ihm gehoert
            Uhr.vor(5); eigene(o, {A: 0.5})
        return b, e, o

    b, e, o = verkauft(1.0)
    b.buchungen = [("AAA_US_EQ", m, w) for m, w in ((0.53, "bot"), (0.5, "mensch"))]      # so ist es wirklich verteilt
    tick(e); tick(e); tick(e)                         # die Datei ist frisch gespeichert, dann wartet er einen Durchlauf auf die Historie
    assert im_journal(e) == 0.53 and [abs(x["quantity"]) for x in b.stops()] == [0.53], (journal(e), b.stops())
    assert meldung("zum Teil von Hand verkauft") and not gesperrt(o), MELDUNGEN
    b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
    tick(e)
    assert not journal(e) and b.bestand(A) == 0.5, "der Rest des Bots ist verkauft, der Mensch hat seine noch"

    # Datei nicht neu gespeichert: Sicher ist nur, dass ein halbes Stueck des Bots weg ist. Beim Rest fragt er
    b, e, o = verkauft(1.0, gespeichert=False)
    for _ in range(12):
        tick(e)
    assert im_journal(e) == 1.03 and "neu speichern" in meldung("fehlen Stücke")[0], (journal(e), MELDUNGEN)
    eigene(o, {A: 0.5})
    tick(e); tick(e); tick(e)
    assert im_journal(e) == 0.53 and [abs(x["quantity"]) for x in b.stops()] == [0.53], (journal(e), b.stops())

    # Ohne Historie bleibt es unklar: melden. Beim Ausstieg gehen trotzdem nur Stuecke des Bots weg, und der Trade ist zu
    b, e, o = verkauft(1.0, historie=False)
    for _ in range(9):
        tick(e)
    assert im_journal(e) == 1.53 and not meldung("fehlen Stücke")
    tick(e)
    assert "davon fehlen im Depot 1." in meldung("fehlen Stücke")[0], MELDUNGEN
    b.auto_stop = False
    b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
    for _ in range(22):                               # der Stop ist weg, und die Historie sagt nicht, warum: 10 Minuten abwarten
        tick(e)
    assert b.bestand(A) == 0.5 and im_journal(e) == 1.0, (b.bestand(A), journal(e))
    assert meldung("klappt nicht"), MELDUNGEN
    b.bei_get = lambda pfad, n: None                  # die Historie ist wieder da und zeigt den Verkauf von Hand
    tick(e); tick(e)
    assert not journal(e) and [q for q, *_ in zu(e)] == [0.53, 1.0] and b.bestand(A) == 0.5, zu(e)

    # Dasselbe mit dem Kill-Switch: Er wartet hoechstens 15 Sekunden
    b, e, o = verkauft(1.0, historie=False)
    r = e.kill()
    assert b.bestand(A) == 0.5 and [abs(x["quantity"]) for x in verkaufs_posts(b)] == [0.53], (r, b.bestand(A))
    assert "0.53 Stück zu viel" in r["errors"][0] and "nur 0.53 von 1.53 Stück verkauft" in r["errors"][1], r
    print("OK A8: Mensch verkauft Stuecke des Bots -> ausgetragen, Stop angepasst, seine eigenen bleiben liegen")


def test_a9_wessen_stuecke_waren_es():
    """Der Mensch haelt mehr eigene, als fehlen. Dann weiss nur er, wessen Stuecke er verkauft hat. Speichert er die Datei nach dem
    Verkauf neu, sagt er damit, dass seine Zahl stimmt."""
    b, e, o = gekauft(EIGEN)
    datei = o / "eigene_bestaende.json"
    Uhr.vor(60)
    b.von_hand_verkaufen(A, 1.0, stops_weg=False)
    for _ in range(12):
        tick(e)
    assert im_journal(e) == 1.53 and len(b.stops()) == 1, "nichts buchen, der Stop passt noch"
    assert "neu speichern" in meldung("fehlen Stücke")[0] and len(meldung("fehlen Stücke")) == 1, MELDUNGEN
    os.utime(datei, (time.time(), time.time()))       # unveraendert neu gespeichert: Es waren Stuecke des Bots
    tick(e); tick(e)
    assert im_journal(e) == 0.53 and [abs(x["quantity"]) for x in b.stops()] == [0.53], (journal(e), b.stops())

    b, e, o = gekauft(EIGEN)                          # Zahl berichtigt: Es waren seine
    b.von_hand_verkaufen(A, 1.0, stops_weg=False)
    eigene(o, {A: EIGEN - 1.0})
    for _ in range(12):
        tick(e)
    assert im_journal(e) == 1.53 and not meldung("fehlen Stücke") and len(b.stops()) == 1, MELDUNGEN
    print("OK A9: unklar, wessen Stuecke verkauft wurden -> Frage an den Menschen, seine Datei entscheidet")


def test_a10_verkauf_ohne_antwort_und_der_kurs_erholt_sich():
    """Der Stop-Loss ist verkauft, die Antwort fehlte, die Historie hinkt nach. Inzwischen steht der Kurs wieder ueber dem Stop: Der Bot
    darf keinen neuen Stop setzen, der laege auf den Stuecken des Menschen."""
    b, e, o = gekauft(EIGEN)
    stop = journal(e)[0]["stop_loss"]
    b.hist_verzug = 100.0
    b.bei_post = lambda x: "timeout" if x["type"] == "MARKET" and len(verkaufs_posts(b)) == 1 else None
    b.kurs[A] = round(stop - 0.01, 2)
    tick(e, pause=0)
    assert b.gehoert("bot") == 0
    b.kurs[A] = stop + 3.0
    for _ in range(3):
        tick(e)
        assert not b.stops() and b.bestand(A) == EIGEN and len(verkaufs_posts(b)) == 1, b.stops()
    tick(e); tick(e)
    assert not journal(e) and letzter_trade(e)["exit_price_source"] == "broker" and not b.stops() and b.bestand(A) == EIGEN
    print("OK A10: Verkauf ohne Antwort, Kurs erholt sich -> kein Stop auf fremde Stuecke")


def test_a11_teil_erst_beim_nachsehen_gebucht():
    """Verkauf ohne Antwort, nur zum Teil ausgefuehrt. Der Abgleich erreicht die Historie nicht, das Nachsehen gleich danach schon.
    Danach darf der Bot nur noch mit dem Rest rechnen, sonst verkauft er Stuecke des Menschen."""
    for erholt in (False, True):
        b, e, o = gekauft(EIGEN)
        b.auto_stop = False
        stop = journal(e)[0]["stop_loss"]
        teilverkauf(b, 0.4, 0.6)
        b.bei_post = lambda x: "timeout" if x["type"] == "MARKET" and len(verkaufs_posts(b)) == 1 else None
        b.kurs[A] = round(stop - 0.01, 2)
        tick(e, pause=0)
        assert im_journal(e) == 1.53 and b.gehoert("bot") == 0.92, (journal(e), b.gehoert("bot"))
        b.kurs[A] = stop + 3.0 if erholt else round(stop - 0.01, 2)
        abfragen = []
        def einmal_weg(pfad, n):
            if pfad == "/equity/history/orders":
                abfragen.append(pfad)
                return "502" if len(abfragen) <= 5 else None      # der Client versucht es mehrmals
            return None
        b.bei_get = einmal_weg
        for _ in range(4):
            tick(e)
            assert b.gehoert("mensch") == EIGEN and sum(abs(x["quantity"]) for x in b.stops()) <= b.gehoert("bot"), (b.buchungen, b.stops())
        if erholt:
            assert im_journal(e) == b.gehoert("bot") == 0.92 and [abs(x["quantity"]) for x in b.stops()] == [0.92], (journal(e), b.stops())
        else:
            assert not journal(e) and b.gehoert("bot") == 0 and b.bestand(A) == EIGEN, (journal(e), b.buchungen)
    print("OK A11: Teil erst beim Nachsehen gebucht -> weiter nur mit dem Rest")


def test_a12_alter_stop_und_neuer_kauf_im_selben_titel():
    """Der Stop hat ausgeloest, waehrend eine Sperre wegen fremder Stuecke im selben Titel galt. Vorher blieb er deshalb gemerkt, und der
    naechste Kauf in diesem Titel bekam nie einen eigenen Stop."""
    b, e, o = gekauft(settings={**SET, "swing_reentry_cooldown_days": 0})
    b.von_hand_kaufen(A, EIGEN)
    tick(e); tick(e)
    assert gesperrt(o)
    eigene(o, {})
    b.von_hand_verkaufen(A, EIGEN, stops_weg=False)
    stop_faellt(b)
    tick(e)
    assert not journal(e) and gesperrt(o)
    tick(e)
    assert e.broker_stops.record(A) is None, "der alte Stop ist vergessen, auch wenn die Sperre noch gilt"
    b.kurs_setzen(A, KURS[A])
    for _ in range(8):
        tick(e)
    assert not gesperrt(o) and im_journal(e) == b.gehoert("bot") > 0, (journal(e), MELDUNGEN)
    assert [abs(x["quantity"]) for x in b.stops()] == [b.gehoert("bot")], b.stops()

    # Das Storno des alten Stops scheitert: Er liegt noch im Markt. Dann kein neuer Kauf in diesem Titel, bis er weg ist
    b, e, o = gekauft(settings={**SET, "swing_reentry_cooldown_days": 0})
    alt = b.stops()[0]
    b.auto_stop = False
    b.bei_delete = lambda x, n: "502"
    b.kurs[A] = 170.0
    b.von_hand_verkaufen(A, b.gehoert("bot"), stops_weg=False)
    tick(e)
    assert not journal(e) and alt in b.stops()
    b.kurs[A] = KURS[A]
    for _ in range(3):
        tick(e)
        assert not journal(e) and b.stops() == [alt] and b.bestand(A) == 0
    b.bei_delete = lambda x, n: None
    tick(e); tick(e)
    assert alt not in b.stops() and im_journal(e) == b.bestand(A) > 0 and len(b.stops()) == 1, (journal(e), b.stops())
    print("OK A12: Stop eines frueheren Trades -> weg, bevor im selben Titel neu gekauft wird")


def test_a13_verkauft_und_gleich_wieder_gekauft():
    """Der Mensch verkauft Stuecke des Bots und kauft danach selbst welche, alles zwischen zwei Durchlaeufen. Im Depot fehlt dann weniger,
    als er verkauft hat. Vorher trug der Bot nur das Fehlende aus und hielt die neuen Stuecke des Menschen fuer seine."""
    # (Reihe der Orders des Menschen, danach gehoeren dem Bot)
    for reihe, bot_danach in (((-1.0, +0.4), 0.53), ((-1.0, +0.4, -0.4, +0.2), 0.53), ((+0.4, -1.4), 0.53), ((-0.5, +0.3, -0.8), 0.53),
                              ((-1.53, +0.5), 0.0), ((-1.0, -0.53, +0.5), 0.0)):
        b, e, o = gekauft()
        b.kurs[A] = 156.0
        for menge in reihe:
            (b.von_hand_kaufen if menge > 0 else b.von_hand_verkaufen)(A, abs(menge))
            Uhr.vor(2.0)
        mensch = round(sum(reihe) + 1.53 - bot_danach, 6)
        for _ in range(3):
            tick(e)
        assert im_journal(e) == bot_danach and round(b.bestand(A), 6) == round(bot_danach + mensch, 6), (reihe, journal(e), b.bestand(A))
        assert [abs(x["quantity"]) for x in b.stops()] == ([bot_danach] if bot_danach else []), (reihe, b.stops())
        assert bool(meldung("unbekannte Stücke")) == (mensch > 0) and bool(gesperrt(o)) == (mensch > 0), (reihe, MELDUNGEN)
        weg = [t["quantity"] for t in map(dict, e.journal.get_trades(limit=9)) if t["status"] == "closed"]
        assert round(sum(weg), 6) == round(1.53 - bot_danach, 6), (reihe, weg)
    print("OK A13: verkauft und gleich wieder gekauft -> im Journal steht nur, was wirklich noch dem Bot gehoert")


def test_a14_eigener_stop_ist_kein_verkauf_von_hand():
    """Der Stop hat ausgeloest, im Depot liegen nur noch die Stuecke des Menschen. Die Historie antwortet beim ersten Nachsehen nicht,
    gleich danach schon. Vorher hielt der Bot den eigenen Stop dann fuer einen Verkauf von Hand und fuehrte einen Rest weiter."""
    for ausfaelle in (1, 2, 3, 5):
        b, e, o = gekauft(0.4)
        kurs = round(b.stops()[0]["stopPrice"] - 0.05, 2)
        stop_faellt(b)
        abfragen = []
        def erst_weg(pfad, n):
            if pfad == "/equity/history/orders":
                abfragen.append(pfad)
                return "502" if len(abfragen) <= ausfaelle else None
            return None
        b.bei_get = erst_weg
        for _ in range(4):
            tick(e)
            assert b.bestand(A) == 0.4 and not verkaufs_posts(b) and im_journal(e) in (0, 1.53), (ausfaelle, journal(e), b.bestand(A))
        z = letzter_trade(e)
        assert not journal(e) and (z["quantity"], z["exit_price"]) == (1.53, kurs) and "von Hand" not in z["exit_reason"], z
        assert not meldung("von Hand verkauft"), MELDUNGEN
    print("OK A14: eigener Stop, Historie antwortet erst beim zweiten Mal -> kein Verkauf von Hand")


def test_a15_stop_trotz_storno_ausgefuehrt_und_dann_ein_netzfehler():
    """Trading 212 bestaetigt das Storno, der Stop hat aber schon verkauft. Der Bot sieht das in der Historie, die naechste Abfrage
    scheitert. Vorher hatte er es da schon wieder vergessen und verkaufte die Stuecke des Menschen, auch beim Kill-Switch."""
    for kill in (False, True):
        b, e, o = gekauft(EIGEN)
        stopp = b.stops()[0]
        b.auto_stop = False
        b.kurs[A] = round(journal(e)[0]["stop_loss"] - 0.01, 2)
        def storno(x, n):
            b.fuelle(stopp, abs(stopp["quantity"]))
            b.bei_get = lambda pfad, n: "502" if pfad == "/equity/orders" else None
            return "zu_spaet"                         # Antwort 200, verkauft ist trotzdem
        b.bei_delete = storno
        r = e.kill() if kill else tick(e)
        assert b.bestand(A) == EIGEN and not verkaufs_posts(b), (kill, r, b.bestand(A))
        b.bei_get = lambda pfad, n: None
        e = bot(b, o, wl=NUR_A)[0]
        tick(e); tick(e)
        assert not journal(e) and letzter_trade(e)["exit_price_source"] == "broker" and b.bestand(A) == EIGEN, letzter_trade(e)
    print("OK A15: Stop hat trotz Storno verkauft, dann ein Netzfehler -> kein zweiter Verkauf")


def test_a16_kill_direkt_nach_einem_verkauf_von_hand():
    """Der Mensch verkauft einen Teil der Bot-Position in der App und drueckt dann den Kill-Switch, bevor der Bot nachsehen konnte. Er
    haelt eigene im selben Titel. Vorher verkaufte der Kill-Switch die volle Menge, zum Teil also seine."""
    for menge, rest in ((1.0, 0.53), (1.53, 0.0)):
        for bestaetigt in (True, False):
            b, e, o = gekauft(EIGEN if bestaetigt else 0.0)
            b.kurs[A] = 157.0
            b.von_hand_verkaufen(A, menge)
            b.buchungen += [(A, menge, "mensch"), (A, -menge, "bot")]      # es waren Stuecke des Bots
            Uhr.vor(5)
            if bestaetigt:
                eigene(o, {A: EIGEN})
            else:                                     # er kauft danach selbst welche, ohne sie zu bestaetigen
                b.von_hand_kaufen(A, EIGEN)
            r = e.kill()
            assert b.gehoert("mensch") == b.bestand(A) == EIGEN and [abs(x["quantity"]) for x in verkaufs_posts(b)] == ([rest] if rest else []), (menge, r)
            assert not journal(e) and not r["errors"] and r["closed_positions"] == [A], (menge, r)
            weg = sorted((x["quantity"], x["exit_price"], "von Hand" in x["exit_reason"]) for x in map(dict, e.journal.get_trades(limit=9)))
            assert (menge, 157.0, True) in weg or menge == 1.53, weg
    print("OK A16: Kill-Switch direkt nach einem Verkauf von Hand -> er verkauft nur, was noch dem Bot gehoert")


def test_a17_frisch_gespeicherte_datei_gilt():
    """Der Mensch verkauft Stuecke des Bots, speichert die Datei, und sofort danach greift der Stop-Loss. Die Historie zeigt seinen
    Verkauf noch nicht. Der Bot weiss also nur aus der Datei, dass weniger ihm gehoert."""
    b, e, o = gekauft(EIGEN)
    b.auto_stop = False
    b.hist_verzug = 100.0
    b.von_hand_verkaufen(A, 1.0)
    b.orders[1].pop("_fertig")                        # sein Stop ist dafuer storniert worden, das steht sofort in der Historie
    b.buchungen += [(A, 1.0, "mensch"), (A, -1.0, "bot")]
    Uhr.vor(5); eigene(o, {A: EIGEN})
    b.kurs[A] = round(journal(e)[0]["stop_loss"] - 0.01, 2)
    for _ in range(4):
        tick(e)
        assert b.gehoert("mensch") == EIGEN, (b.buchungen, MELDUNGEN)
    assert b.bestand(A) == EIGEN and not journal(e) and not b.stops(), (b.bestand(A), journal(e))
    assert sorted(x["quantity"] for x in map(dict, e.journal.get_trades(limit=9))) == [0.53, 1.0]
    print("OK A17: Datei gerade gespeichert -> der Bot verkauft nur, was danach noch ihm gehoert")


def test_a18_verkauft_und_danach_mehr_eigene_gekauft():
    """Der Mensch verkauft Stuecke des Bots und kauft danach mehr, als er verkauft hat. Im Depot liegt dann mehr als bekannt, trotzdem
    gehoert dem Bot weniger. Dazu Faelle, in denen der Bot nichts austragen darf: Er hat eigene gekauft und wieder verkauft."""
    # (Reihe der Orders des Menschen, danach gehoeren dem Bot)
    for reihe, bot_danach in (((-1.0, +4.0), 0.53), ((-1.53, +4.0), 0.0), ((+4.0, -5.0, +2.0), 0.53), ((+4.0, -1.0), 1.53), ((+2.0, -2.0, +3.0), 1.53),
                              ((+4.0, -4.0, +4.0, -0.5), 1.53)):
        for gespeichert in (False, True):             # Datei mit einem anderen Titel darin, waehrenddessen gespeichert
            b, e, o = gekauft()
            b.kurs[A] = 156.0
            for i, menge in enumerate(reihe):
                (b.von_hand_kaufen if menge > 0 else b.von_hand_verkaufen)(A, abs(menge))
                Uhr.vor(3.0)
                if gespeichert and i == 0:
                    eigene(o, {A: 4.0} if menge == 4.0 else {A: 2.0} if menge == 2.0 else {})
                    Uhr.vor(3.0)
            for _ in range(3):
                tick(e)
            assert im_journal(e) == bot_danach, (reihe, gespeichert, journal(e), b.bestand(A))
            assert [abs(x["quantity"]) for x in b.stops()] == ([bot_danach] if bot_danach else []), (reihe, b.stops())
    print("OK A18: verkauft und mehr gekauft -> der Bot traegt aus, was von ihm war, und nichts sonst")


def test_a19_neustart_waehrend_der_stop_ungeklaert_ist():
    """Der Stop hat ausgeloest, die Historie hinkt nach, und genau da startet der Bot neu. Die Stuecke im Depot gehoeren dem Menschen."""
    b, e, o = gekauft(EIGEN)
    stop_faellt(b)
    b.hist_verzug = 200.0
    tick(e, pause=0)
    assert e.broker_stops.verschwunden and not verkaufs_posts(b)
    for _ in range(3):
        e = bot(b, o, wl=NUR_A)[0]
        assert A in e.broker_stops.verschwunden, "auch nach dem Neustart weiss er noch davon"
        tick(e, pause=30)
        assert b.bestand(A) == EIGEN and not verkaufs_posts(b) and not b.stops()
    Uhr.vor(150)
    tick(e); tick(e)
    assert not journal(e) and letzter_trade(e)["exit_price_source"] == "broker" and b.bestand(A) == EIGEN
    assert not e.broker_stops.verschwunden and "_verschwunden" not in json.loads((o / "broker_stops.json").read_text(encoding="utf-8"))
    for kaputt in ({"_verschwunden": 5}, {"_verschwunden": {A: "x", B: [1], "C": [7, "x"]}}, {A: 3, "_verschwunden": None}):
        (o / "broker_stops.json").write_text(json.dumps(kaputt), encoding="utf-8")
        e = bot(b, o, wl=NUR_A)[0]
        assert not e.broker_stops.orders and set(e.broker_stops.verschwunden) <= {"C"}, kaputt
    print("OK A19: Neustart, waehrend der Stop ungeklaert ist -> kein zweiter Verkauf")


def test_a20_neustart_direkt_nach_einem_verkauf():
    """Der Bot sendet den Verkauf und stirbt, bevor er die Antwort hat. Der neue Prozess weiss nichts davon. Die Historie hinkt nach oder
    antwortet nicht, oder der Verkauf liegt noch offen beim Broker (Handel ausgesetzt). Im selben Titel haelt ein Mensch eigene Stuecke."""
    for fall in ("Historie hinkt nach", "Historie tot", "offen, Orders nicht abrufbar"):
        b, e, o = gekauft(EIGEN)
        Uhr.vor(900)                                  # die Datei des Menschen ist nicht mehr frisch
        b.auto_stop = False
        b.kurs[A] = round(journal(e)[0]["stop_loss"] - 0.01, 2)
        if "hinkt" in fall:
            b.hist_verzug = 200.0
        if "offen" in fall:
            b.fuellplan = lambda x: [(300.0, abs(x["quantity"]))]
        senden = e.client.place_market_order
        def stirbt(*a, **k):
            senden(*a, **k)
            raise Absturz()
        e.client.place_market_order = stirbt
        try:
            tick(e)
            raise SystemExit("Prozess lebt noch")
        except Absturz:
            pass
        b.bei_get = ((lambda pfad, n: "502" if pfad == "/equity/history/orders" else None) if "tot" in fall else
                     (lambda pfad, n: "502" if pfad == "/equity/orders" else None) if "offen" in fall else (lambda pfad, n: None))
        e = bot(b, o, wl=NUR_A)[0]
        for _ in range(3):
            tick(e)
            assert len(verkaufs_posts(b)) == 1 and b.bestand(A) >= EIGEN and not b.stops(), (fall, len(verkaufs_posts(b)), b.bestand(A), b.stops())
        b.bei_get = lambda pfad, n: None
        for _ in range(6):
            tick(e)
        assert len(verkaufs_posts(b)) == 1 and b.bestand(A) == EIGEN and not journal(e), (fall, b.bestand(A), journal(e))
        assert letzter_trade(e)["exit_price_source"] == "broker", (fall, letzter_trade(e))
    print("OK A20: Neustart direkt nach einem Verkauf -> kein zweiter, die Stuecke des Menschen bleiben")


def vom_bot_verkauft(b, menge, stops_weg=False):
    """Der Mensch verkauft in der App Stuecke des Bots. stops_weg: Er storniert dafuer den Stop, der sie reserviert."""
    b.von_hand_verkaufen(A, menge, stops_weg=stops_weg)
    b.buchungen += [(A, menge, "mensch"), (A, -menge, "bot")]


def test_a21_eigene_verkauft_und_der_rest_des_bots_ist_genau_so_gross():
    """Der Mensch hat seine Datei eben gespeichert und verkauft gleich danach einen Teil seiner eigenen Stuecke. Der Bot steigt aus und
    verkauft vorsichtig nur, was ueber die Zahl in der Datei hinausgeht. Der Rest ist dann immer genau so gross wie der Verkauf des
    Menschen. Vorher hielt der Bot diese Order fuer seine, schloss den Trade und vergass die Stuecke (Zufallstest 1001554, 1002109)."""
    for menge in (1.0, 0.4, 1.53):
        for kill in (False, True):
            b, e, o = gekauft(EIGEN)
            Uhr.vor(700)
            eigene(o, {A: EIGEN})
            Uhr.vor(3)
            b.von_hand_verkaufen(A, menge, stops_weg=False)
            b.auto_stop = False
            b.kurs[A] = round(journal(e)[0]["stop_loss"] - 0.01, 2)
            if menge == 1.53:                         # genau die Menge des Bots: Hier meint er dessen Stuecke, und die sind dann weg
                b.buchungen += [(A, menge, "mensch"), (A, -menge, "bot")]
            if kill:
                e.kill()
                starten(e)
            for _ in range(3):
                tick(e)
                assert im_journal(e) == b.gehoert("bot"), (menge, kill, journal(e), b.buchungen, MELDUNGEN)
            mensch = b.gehoert("mensch")
            assert mensch == (EIGEN if menge == 1.53 else EIGEN - menge), (menge, kill, b.buchungen)
            eigene(o, {A: mensch})                    # er berichtigt die Datei
            for _ in range(13):
                tick(e)
            assert not journal(e) and b.bestand(A) == mensch, (menge, kill, journal(e), b.bestand(A), MELDUNGEN)
    print("OK A21: eigene verkauft, der Rest des Bots ist zufaellig genau so gross -> nichts wird vergessen")


def test_a22_genau_die_menge_des_bots_verkauft():
    """Der Mensch haelt eigene und verkauft in der App genau so viele Stuecke, wie der Bot hat. Das sind die des Bots, auch ohne die Datei neu
    zu speichern. Er tut es mitten im Verkauf des Bots, also nach dem Abgleich: kein zweiter Verkauf auf seine Kosten."""
    for fall in ("vor dem Durchlauf", "mitten im Verkauf", "mitten im Kill-Switch", "mitten im Verkauf, nur ein Teil"):
        b, e, o = gekauft(EIGEN)
        Uhr.vor(900)
        b.auto_stop = False
        if fall == "vor dem Durchlauf":
            vom_bot_verkauft(b, 1.53)
            tick(e)
        else:
            teil = 1.0 if "Teil" in fall else 1.53
            def storno(x, n):                         # der Bot storniert gerade seinen Stop
                if len(b.orders) == vorher:
                    vom_bot_verkauft(b, teil)
                    if "Teil" in fall:
                        eigene(o, {A: EIGEN})         # nur ein Teil der Bot-Stuecke: Das muss er sagen
            vorher = len(b.orders)
            b.bei_delete = storno
            b.kurs[A] = round(journal(e)[0]["stop_loss"] - 0.01, 2)
            e.kill() if "Kill" in fall else tick(e)
        for _ in range(3):
            tick(e)
        assert b.bestand(A) == b.gehoert("mensch") == EIGEN and not journal(e), (fall, b.bestand(A), journal(e), MELDUNGEN)
        assert [abs(x["quantity"]) for x in verkaufs_posts(b)] == ([0.53] if "Teil" in fall else []), (fall, verkaufs_posts(b))
        z = [x for x in map(dict, e.journal.get_trades(limit=9)) if "von Hand" in x["exit_reason"]]
        assert len(z) == 1 and z[0]["exit_price_source"] == "broker" and (meldung("von Hand verkauft") or "Kill" in fall), (fall, z, MELDUNGEN)
    print("OK A22: genau die Stueckzahl des Bots verkauft -> es waren seine, auch mitten in seinem eigenen Verkauf")


def test_a23_unbestaetigte_stuecke_und_die_des_bots_sind_schon_weg():
    """Der Mensch hat eben selbst gekauft und noch nichts bestaetigt. Der Stop hat die Stuecke des Bots verkauft, Storno und Historie
    antworten gerade nicht. Oder der Kill-Switch hat sie verkauft, die Antwort fehlte, und das Programm startete neu. Vorher hielt der Bot
    die paar Stuecke im Depot fuer den Rest seiner eigenen und verkaufte sie (Zufallstest 1010207, 1010537)."""
    for mensch in (0.8, 20.0):
        b, e, o = gekauft()
        b.von_hand_kaufen(A, mensch)
        stop_faellt(b)
        b.bei_get = nur_historie(lambda: "502")
        b.bei_delete = lambda x, n: "502"
        for _ in range(3):
            tick(e)
            assert b.bestand(A) == mensch and not verkaufs_posts(b), (mensch, b.bestand(A), MELDUNGEN)
        b.bei_get, b.bei_delete = lambda pfad, n: None, lambda x, n: None
        tick(e); tick(e)
        assert not journal(e) and b.bestand(A) == mensch and letzter_trade(e)["exit_price_source"] == "broker", (mensch, journal(e))

    b, e, o = gekauft()
    b.hist_verzug = 200.0
    b.bei_post = lambda x: "timeout" if x["type"] == "MARKET" and x["quantity"] < 0 else None
    r = e.kill()
    assert A in str(r["errors"]) and b.gehoert("bot") == 0, r
    b.bei_post = lambda x: None
    b.von_hand_kaufen(A, 0.8)
    e = bot(b, o, wl=NUR_A)[0]                        # Neustart, er weiss nichts mehr von seinem Verkauf
    r = e.kill()
    assert b.bestand(A) == 0.8 and "gehört dann dir" in str(r["errors"]), (r, b.bestand(A))
    b.hist_verzug = 0.0
    starten(e)
    for _ in range(3):
        tick(e)
    assert not journal(e) and b.bestand(A) == 0.8 and letzter_trade(e)["exit_price_source"] == "broker", journal(e)
    print("OK A23: Stuecke des Bots schon verkauft, im Depot liegen unbestaetigte -> die bleiben")


def test_a24_stop_nachziehen_neben_einem_menschen():
    """Der Kurs steigt, der Bot will seinen Stop nachziehen. Hat ein Mensch gerade Stuecke des Bots verkauft (die Historie zeigt es noch
    nicht), oder hat der alte Stop beim Storno doch noch ausgeloest, laege der neue auf den Stuecken des Menschen (Zufallstest 1011036,
    1012133)."""
    hoch = 170.0
    for depot_spaet in (0.0, 40.0):                   # Teil der Bot-Stuecke von Hand verkauft
        b, e, o = gekauft(EIGEN)
        Uhr.vor(700)
        alt = b.stops()[0]
        b.hist_verzug, b.verzug = 300.0, depot_spaet
        vom_bot_verkauft(b, 1.0); eigene(o, {A: EIGEN})
        b.kurs_setzen(A, hoch)
        tick(e)
        assert [x["id"] for x in b.stops()] == [alt["id"]], (depot_spaet, "nachgezogen, obwohl Stuecke fehlen", b.stops())
        b.hist_verzug = b.verzug = 0.0
        tick(e); tick(e)
        assert im_journal(e) == b.gehoert("bot") == 0.53 and len(b.stops()) == 1, (depot_spaet, journal(e), b.stops())
        assert abs(b.stops()[0]["quantity"]) == 0.53 and b.stops()[0]["stopPrice"] > alt["stopPrice"] + 1, b.stops()
        b.kurs_setzen(A, b.stops()[0]["stopPrice"] - 0.1)
        tick(e); tick(e)
        assert not journal(e) and b.bestand(A) == b.gehoert("mensch") == EIGEN, (depot_spaet, b.bestand(A))

    b, e, o = gekauft(EIGEN)                          # Storno bestaetigt (HTTP 200), der alte Stop loest trotzdem noch aus
    Uhr.vor(700)
    alt = b.stops()[0]
    b.bei_delete = lambda x, n: "zu_spaet"
    b.kurs_setzen(A, hoch)
    tick(e)
    assert [x["id"] for x in b.posts if x["type"] == "STOP"] == [alt["id"]], "zweiter Stop, bevor klar ist, was aus dem ersten wurde"
    b.kurs_setzen(A, alt["stopPrice"] - 0.1)
    for _ in range(3):
        tick(e)
    assert not journal(e) and b.bestand(A) == b.gehoert("mensch") == EIGEN and not b.offen(), (b.bestand(A), journal(e), b.offen())
    print("OK A24: Stop nachziehen neben Stuecken eines Menschen -> erst wenn klar ist, was noch dem Bot gehoert")


def test_a25_vor_dem_kauf_des_bots_gehandelt():
    """Der Mensch kauft und verkauft einen Titel, Minuten spaeter kauft ihn der Bot, und der Mensch verkauft einen Teil davon in der App.
    Vorher zaehlte von den Orders vor dem Kauf nur sein Kauf, nicht sein Verkauf. Der Bot hielt den Teil deshalb fuer dessen eigene Stuecke
    und meldete nur, dass welche fehlen (Zufallstest 1021638)."""
    for vorher, datei in ((((15.0, 0.0),), False), (((15.0, 0.0), (0.0, 15.0)), False), (((15.0, 0.0), (0.0, 15.0)), True),
                          (((15.0, 0.0), (0.0, 9.0), (0.0, 6.0)), True), (((0.0, 0.0),), True)):
        b = broker(T212MitBuch)
        e, o = bot(b, wl=NUR_A)
        for kauf, verkauf in vorher:
            if kauf:
                b.von_hand_kaufen(A, kauf)
            if verkauf:
                b.von_hand_verkaufen(A, verkauf)
            Uhr.vor(40)
        if b.bestand(A):                              # er haelt noch welche: Der Bot kauft den Titel gar nicht erst
            tick(e)
            assert not journal(e) and b.bestand(A) == 15.0
            continue
        if datei:
            eigene(o, {})
        tick(e)
        assert im_journal(e) == b.gehoert("bot") == 1.53, (vorher, journal(e))
        Uhr.vor(15)
        vom_bot_verkauft(b, 0.5)
        if datei:
            eigene(o, {})
        for _ in range(3):
            tick(e)
        assert im_journal(e) == b.bestand(A) == b.gehoert("bot") == 1.03 and len(b.stops()) == 1, (vorher, datei, journal(e), MELDUNGEN)
        assert abs(b.stops()[0]["quantity"]) == 1.03 and meldung("von Hand verkauft"), (b.stops(), MELDUNGEN)
    print("OK A25: vor dem Kauf des Bots im selben Titel gehandelt -> ein Teilverkauf danach wird richtig ausgetragen")


def test_a26_verkauft_aber_das_journal_ist_gesperrt():
    """Der Stop hat ausgeloest, die Historie zeigt es, aber das Journal ist gerade nicht beschreibbar. Der Trade sieht deshalb noch offen aus.
    Vorher setzte der Bot dafuer einen neuen Stop, und der lag auf den Stuecken des Menschen (Zufallstest 1022159)."""
    b, e, o = gekauft(EIGEN)
    Uhr.vor(700)
    stop_faellt(b)
    heil = e.journal.log_exit
    e.journal.log_exit = lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked"))
    for i in range(5):
        if i == 1:
            b.kurs_setzen(A, KURS[A])                 # Kurs wieder oben: Der Trade sieht aus wie ein ganz normaler ohne Stop
        tick(e)
        assert not b.stops() and not verkaufs_posts(b) and b.bestand(A) == EIGEN, (b.stops(), verkaufs_posts(b))
    assert len(journal(e)) == 1 and meldung("Journal-Fehler"), MELDUNGEN
    e.journal.log_exit = heil
    tick(e)
    assert not journal(e) and letzter_trade(e)["exit_price_source"] == "broker" and b.bestand(A) == EIGEN, (journal(e), letzter_trade(e))
    print("OK A26: verkauft, aber das Journal ist gesperrt -> kein neuer Stop auf den Stuecken des Menschen")


def test_a27_mensch_kauft_mit_und_die_historie_schweigt():
    """Der Bot bekommt nur einen Teil seiner Order (oder gar nichts), im selben Moment kauft ein Mensch denselben Titel, und die Order-Historie
    ist gerade nicht abrufbar. Dann kann der Bot nur nach dem Depot gehen. Sobald die Historie wieder antwortet, muss er das Journal
    berichtigen. Vorher blieben die Stuecke des Menschen darin, samt Stop darauf (Zufallstest 1022266)."""
    for teil in (0.4, 0.0):
        for bestaetigt in (True, False):
            b = broker(T212MitBuch); e, o = bot(b, wl=NUR_A)
            b.fuellplan = lambda x: ([(0.5, abs(x["quantity"]) * teil)] if teil else []) if x["quantity"] > 0 else [(0.5, abs(x["quantity"]))]

            def kauft_mit():
                b.von_hand_kaufen(A, 0.8)
                if bestaetigt:
                    eigene(o, {A: 0.8})
            b.bei_post = lambda x: Uhr.wecker.append((Uhr.mono + 0.6, kauft_mit)) if x["type"] == "LIMIT" else None
            b.bei_get = nur_historie(lambda: "502")
            tick(e)
            wo = f"Bot bekommt {teil:.0%}, {'bestaetigt' if bestaetigt else 'nicht bestaetigt'}"
            soll = b.gehoert("bot")
            assert abs(im_journal(e) - soll - (0.0 if bestaetigt else 0.8)) < 1e-6, (wo, journal(e))
            assert gesperrt(o), wo                    # die Menge ist noch nicht belegt
            b.bei_get = lambda pfad, n: None
            for _ in range(3):
                tick(e)
            assert abs(im_journal(e) - soll) < 1e-6 and b.gehoert("bot") == soll and b.gehoert("mensch") == 0.8, (wo, journal(e), MELDUNGEN)
            assert [round(abs(x["quantity"]), 6) for x in b.stops()] == ([round(soll, 6)] if soll else []), (wo, b.stops())
            assert bool(meldung("berichtigt")) == (not bestaetigt), (wo, MELDUNGEN)
            if not teil and not bestaetigt:
                z = letzter_trade(e)
                assert "nie ausgeführt" in z["exit_reason"] and z["pnl_abs"] == 0, z
    print("OK A27: ein Mensch kauft mit, und die Historie schweigt -> spaeter berichtigt, seine Stuecke bleiben liegen")


def test_a28_die_historie_zeigt_noch_nicht_alles():
    """Der Mensch hat frueher eigene gekauft und wieder verkauft. Jetzt kauft er neue und bestaetigt sie sofort, die Historie hinkt nach.
    Es sieht dann so aus, als haette er mit dem alten Verkauf Stuecke des Bots verkauft. Vorher trug der Bot sie aus und legte den Stop
    fuer die falsche Menge in den Markt (Zufallstest 1023465)."""
    for fall, historie, depot, verkauft in (("verkauft auch Stuecke des Bots", 25.0, 0.0, 1.0), ("Historie 150 s spaet", 150.0, 0.0, 1.0),
                                            ("kauft nur, das Depot ist auch spaet", 40.0, 40.0, 0.0)):
        b, e, o = gekauft()
        b.von_hand_kaufen(A, 2.0); Uhr.vor(75)
        b.von_hand_verkaufen(A, 2.0, stops_weg=False); eigene(o, {})
        Uhr.vor(100 + historie)
        alt = b.stops()[0]["id"]
        b.hist_verzug, b.verzug = historie, depot
        b.von_hand_kaufen(A, 0.8); eigene(o, {A: 0.8}); Uhr.vor(3)
        if verkauft:
            vom_bot_verkauft(b, verkauft); eigene(o, {A: 0.8})
        for _ in range(7):
            tick(e)
            soll = b.gehoert("bot")
            stop = b.stops()
            assert len(stop) == 1 and (stop[0]["id"] == alt or abs(stop[0]["quantity"]) == soll), (fall, stop, soll, MELDUNGEN)
        assert im_journal(e) == b.gehoert("bot") == (0.53 if verkauft else 1.53) and b.gehoert("mensch") == 0.8, (fall, journal(e))
        assert bool(meldung("von Hand verkauft")) == bool(verkauft), (fall, MELDUNGEN)
        b.hist_verzug = b.verzug = 0.0
        b.kurs_setzen(A, b.stops()[0]["stopPrice"] - 0.1)
        tick(e); tick(e)
        assert not journal(e) and b.bestand(A) == b.gehoert("mensch") == 0.8, (fall, b.bestand(A))

    # Bleibt es dabei, dass die Historie nur einen Teil erklaert (hier: Zahl in der Datei zu hoch), bucht er nach fuenf Durchlaeufen den Teil
    b, e, o = gekauft(EIGEN)
    Uhr.vor(900)
    eigene(o, {A: EIGEN + 0.3}); Uhr.vor(120)
    b.von_hand_verkaufen(A, EIGEN + 1.0, stops_weg=False)
    for i in range(6):
        tick(e)
        assert (im_journal(e) == 1.53) == (i < 4), (i, journal(e))
    assert im_journal(e) == 0.83, journal(e)          # laut seiner Datei waren 5,3 seine, also 0,7 vom Bot
    print("OK A28: Historie noch nicht vollstaendig -> erst warten, dann buchen. Der Stop liegt nie auf Stuecken des Menschen")


def test_a29_stop_loss_in_der_minute_des_handverkaufs():
    """Ein Mensch hat eben Stuecke des Bots verkauft und die Datei gespeichert, da greift der Stop-Loss. Die Historie ist dann evtl. noch
    nicht vollstaendig (siehe A28). Der Bot wartet einen Durchlauf, statt mit seiner alten Stueckzahl zu verkaufen
    (Zufallstests 1030889 und 1032182)."""
    b, e, o = gekauft(2.0)                             # verkauft alles vom Bot, danach eine eigene. Das Depot kommt 60 s verspaetet
    Uhr.vor(700)
    b.verzug = 60.0
    vom_bot_verkauft(b, b.gehoert("bot"), stops_weg=True); eigene(o, {A: 2.0}); Uhr.vor(60)
    b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] * 0.94, 2)); Uhr.vor(30)
    b.von_hand_verkaufen(A, 1.0, stops_weg=False); eigene(o, {A: 1.0}); Uhr.vor(6)
    for _ in range(4):
        tick(e)
        assert b.bestand(A) == b.gehoert("mensch") == 1.0 and not verkaufs_posts(b), (b.bestand(A), verkaufs_posts(b))
    assert not journal(e) and letzter_trade(e)["exit_reason"].startswith("Abgleich: von Hand verkauft"), letzter_trade(e)

    b, e, o = gekauft(2.0)                             # verkauft einen Teil vom Bot und kauft selbst nach, waehrend der Bot aus ist
    Uhr.vor(700)
    vom_bot_verkauft(b, 1.0, stops_weg=True); eigene(o, {A: 2.0}); Uhr.vor(5)
    b.von_hand_kaufen(A, 3.0)
    b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.5, 2)); Uhr.vor(40)
    wartet = 0
    for _ in range(4):
        tick(e)
        wartet += bool(journal(e))
        assert b.gehoert("mensch") == 5.0, (b.bestand(A), verkaufs_posts(b))
    assert not journal(e) and b.gehoert("bot") == 0 and wartet <= 1, (wartet, journal(e))
    print("OK A29: Stop-Loss kurz nach einem Verkauf von Hand -> hoechstens ein Durchlauf warten, dann genau der Rest des Bots")


def test_a30_kill_ohne_historie_neben_unbestaetigten_stuecken():
    """Der Stop ist weg, die Historie antwortet nicht, und im Depot liegen auch Stuecke eines Menschen, von denen der Bot nur einen Teil
    kennt. Der Kill-Switch verkauft trotzdem, die bestaetigten bleiben. Dass es zu viel gewesen sein kann, steht in der Antwort
    (Zufallstest 1033075)."""
    for ausgeloest in (True, False):
        b, e, o = gekauft(EIGEN)
        b.von_hand_kaufen(A, 40.0)
        b.bei_get = nur_historie(lambda: "502")
        if ausgeloest:
            stop_faellt(b)
        r = e.kill()
        assert b.bestand(A) == EIGEN + 40.0 - (1.53 if ausgeloest else 0.0), b.bestand(A)
        assert r["errors"][0].startswith(A) and "1.53 Stück zu viel" in r["errors"][0] and r["errors"][0] in e.state.last_error, r
    b, e, o = gekauft()                                # ohne Stuecke eines Menschen kann nichts zu viel weg: keine Warnung
    b.bei_get = nur_historie(lambda: "502")
    assert e.kill() == {"closed_positions": [A], "errors": []} and b.bestand(A) == 0
    print("OK A30: Kill-Switch ohne Order-Historie neben Stuecken eines Menschen -> verkauft, und sagt, dass es zu viel sein kann")


def test_a31_stop_weg_und_das_depot_hinkt_nach():
    """Der Stop hat eben ausgeloest, danach hat ein Mensch im selben Titel gekauft und es noch nicht eingetragen. Das Depot zeigt noch den
    alten Stand, die Historie antwortet nicht oder hinkt nach. Fuer den Bot passte alles zusammen, er verkaufte die Stuecke des Menschen.
    Jetzt wartet er eine Minute, dann zeigt es das Depot (Zufallstest 1040380)."""
    for fall in ("Historie tot", "Historie hinkt nach"):
        b, e, o = gekauft()
        b.verzug = 60.0
        if "tot" in fall:
            b.bei_get = nur_historie(lambda: "502")
        else:
            b.hist_verzug = 250.0
        stop_faellt(b); b.von_hand_kaufen(A, 40.0)
        for _ in range(4):
            tick(e)
            assert b.bestand(A) == 40.0 and not verkaufs_posts(b) and not b.stops(), (fall, b.bestand(A), MELDUNGEN)
        b.bei_get, b.hist_verzug = (lambda pfad, n: None), 0.0
        for _ in range(3):
            tick(e)
        assert not journal(e) and letzter_trade(e)["exit_price_source"] == "broker" and b.bestand(A) == 40.0, (fall, letzter_trade(e))

    b, e, o = gekauft()                                # Der Stop ist weg, weil ihn jemand geloescht hat, die Historie ist tot:
    b.auto_stop = False                                # Laenger als eine Minute haelt das den Stop-Loss nicht auf.
    b.stops()[0]["status"] = "CANCELLED"
    b.bei_get = nur_historie(lambda: "502")
    b.kurs[A] = round(journal(e)[0]["stop_loss"] - 0.01, 2)
    tick(e); tick(e)
    assert b.bestand(A) == 0 and len(verkaufs_posts(b)) == 1, (b.bestand(A), MELDUNGEN)
    print("OK A31: Stop eben verschwunden, Depot und Historie hinken nach -> hoechstens eine Minute warten, kein zweiter Verkauf")


def test_a32_verkauf_von_hand_neben_nicht_eingetragenen_stuecken():
    """Ein Mensch hat Stuecke des Bots verkauft und danach selbst welche gekauft, ohne sie einzutragen. Beim Abgleich am Anfang des
    Durchlaufs antwortet die Historie nicht, beim Stop-Loss gleich danach wieder. Dort sah der Bot nur nach, wenn eigene Stuecke
    eingetragen waren, und verkaufte sonst seine alte Stueckzahl (Zufallstest 1040279)."""
    b, e, o = gekauft()
    Uhr.vor(700)
    vom_bot_verkauft(b, 1.0, stops_weg=True); eigene(o, {}); Uhr.vor(70)
    b.von_hand_kaufen(A, 15.0)
    b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.5, 2))
    fehler = []
    b.bei_get = lambda pfad, n: fehler.append(1) or "502" if pfad == "/equity/history/orders" and len(fehler) < 3 else None
    tick(e)
    assert len(fehler) == 3 and b.gehoert("mensch") == 15.0, (len(fehler), b.bestand(A), MELDUNGEN)
    tick(e); tick(e)
    assert b.bestand(A) == b.gehoert("mensch") == 15.0 and not journal(e), (b.bestand(A), journal(e))
    assert [abs(x["quantity"]) for x in verkaufs_posts(b)] == [0.53], verkaufs_posts(b)
    print("OK A32: Verkauf von Hand, danach eigene gekauft und nicht eingetragen -> der Stop-Loss verkauft nur den Rest des Bots")


def test_a33_neustart_mit_offenem_verkauf():
    """Der Verkauf ist raus, aber weder Depot noch Historie zeigen ihn schon, da startet der Bot neu. Im selben Titel liegen Stuecke eines
    Menschen, die er nicht eingetragen hat. Vorher wusste der neue Prozess nichts vom Verkauf und sendete einen zweiten. Jetzt steht er in
    data/verkauf_unklar.json, schon bevor er rausgeht (Zufallstest 1040620)."""
    for fall in ("Kill, nur ein Teil ausgefuehrt", "stirbt nach dem Senden", "stirbt vor dem Senden"):
        b, e, o = gekauft()
        b.von_hand_kaufen(A, 2.0)
        b.hist_verzug, b.verzug = 200.0, 60.0
        if "Kill" in fall:
            b.auto_stop = False
            teilverkauf(b, 0.4, 0.6)
            r = e.kill()
            assert "noch nicht ausgeführt" in str(r["errors"]) and b.gehoert("bot") == 0.92, (r, b.bestand(A))
        else:
            b.auto_stop = False
            senden = e.client.place_market_order
            def stirbt(*a, **k):
                if "nach" in fall:
                    senden(*a, **k)
                raise Absturz()
            e.client.place_market_order = stirbt
            b.kurs[A] = round(journal(e)[0]["stop_loss"] - 0.01, 2)
            try:
                tick(e)
                raise SystemExit("Prozess lebt noch")
            except Absturz:
                pass
        b.von_hand_kaufen(A, 15.0)
        b.kurs[A] = round(journal(e)[0]["stop_loss"] - 0.02, 2)
        e = bot(b, o, wl=NUR_A)[0]
        assert A in e._verkauf_unklar, fall
        for _ in range(14):
            tick(e)
            assert b.gehoert("mensch") == 17.0, (fall, b.bestand(A), verkaufs_posts(b), MELDUNGEN)
        assert not journal(e) and b.bestand(A) == 17.0 and not e._verkauf_unklar, (fall, journal(e), b.bestand(A), MELDUNGEN)
        assert len(verkaufs_posts(b)) == (2 if "Teil" in fall else 1), (fall, verkaufs_posts(b))
        assert json.loads((o / "verkauf_unklar.json").read_text(encoding="utf-8")) == {}
    for kaputt in ("", "[1]", json.dumps({A: 5, B: {"zeit": 1.0}}), json.dumps({A: {"order_id": "7", "zeit": "x", "grund": "y"}})):
        (o / "verkauf_unklar.json").write_text(kaputt, encoding="utf-8")
        assert bot(b, o, wl=NUR_A)[0]._verkauf_unklar == {}, kaputt
    print("OK A33: Neustart, waehrend ein Verkauf unterwegs ist -> der Bot weiss noch davon und sendet keinen zweiten")


def test_a34_kill_gleich_nach_dem_stop():
    """Der Kurs stuerzt, der Stop loest aus, und der Mensch drueckt den Kill-Switch. Depot oder Historie zeigen den Verkauf noch nicht.
    Vorher verkaufte der Kill-Switch, was von dem Titel sonst noch da lag, oder trug den Trade zum Kaufkurs aus, also ohne den Verlust
    (Zufallstest 1041071)."""
    for mensch in (0.0, 0.7):                          # nicht eingetragene Stuecke
        for tot in (False, True):
            b, e, o = gekauft()
            if mensch:
                b.von_hand_kaufen(A, mensch)
            b.hist_verzug = 200.0
            stop_faellt(b)
            if tot:
                b.bei_get = nur_historie(lambda: "502")
            kurs = b.kurs[A]
            r = e.kill()
            text = "nicht gesendet: Im Depot liegen 0.7 Stück" if tot and mensch else "Der Stop im Markt hat wohl gerade verkauft"
            assert b.bestand(A) == mensch and not b.offen() and text in r["errors"][0] and not r["closed_positions"], (mensch, tot, r)
            assert len(journal(e)) == 1 and text in e.state.last_error
            e._stop_event.clear()                      # gleich wieder gestartet: Es bleibt dabei, bis die Historie den Verkauf zeigt
            for _ in range(2):
                tick(e)
                assert b.bestand(A) == mensch and not b.offen(), (mensch, tot, b.bestand(A), MELDUNGEN)
            b.bei_get = lambda pfad, n: None
            Uhr.vor(200)
            tick(e); tick(e)
            z = letzter_trade(e)
            assert not journal(e) and (z["exit_price"], z["exit_price_source"]) == (kurs, "broker") and b.bestand(A) == mensch, (mensch, tot, z)
    print("OK A34: Kill-Switch gleich nach dem Stop -> kein zweiter Verkauf, der echte Kurs kommt spaeter ins Journal")


def test_a35_zweiter_verkauf_wird_storniert():
    """Der Kill-Switch verkauft, weil die Historie nicht antwortet und das Depot den Verkauf durch den Stop noch nicht zeigt. Der Handel ist
    ausgesetzt, seine Order wartet beim Broker. Zeigt die Historie dann den Stop, muss sie weg: Sonst trifft sie spaeter Stuecke eines
    Menschen (Zufallstest 1043507)."""
    b, e, o = gekauft()
    b.von_hand_kaufen(A, 40.0)
    tick(e)
    b.hist_verzug = b.verzug = 60.0
    b.bei_get = nur_historie(lambda: "502")
    stop_faellt(b)
    b.fuellplan = lambda x: [(1200.0, abs(x["quantity"]))]
    r = e.kill()
    assert "1.53 Stück zu viel" in r["errors"][0] and len(b.offen()) == 1, (r, b.offen())
    b.bei_get = lambda pfad, n: None
    eigene(o, {A: 40.0})
    e = bot(b, o, wl=NUR_A)[0]
    Uhr.vor(60)
    tick(e); tick(e)
    assert not b.offen() and not journal(e) and not e._verkauf_unklar, (b.offen(), journal(e))
    Uhr.vor(1300)
    assert b.bestand(A) == 40.0 and letzter_trade(e)["exit_reason"].startswith("Stop-Loss im Markt ausgelöst"), (b.bestand(A), letzter_trade(e))

    b, e, o = gekauft()                                # Der Stop hat einen Teil verkauft, der Kill-Switch verkauft den Rest, und der wartet:
    b.auto_stop = False                                # Vom Rest muss der Bot auch nach einem Neustart noch wissen
    stopp = b.stops()[0]
    b.fuelle(stopp, 0.6); verworfen(stopp, 0.0); Uhr.vor(1)
    b.fuellplan = lambda x: [(1200.0, abs(x["quantity"]))]
    r = e.kill()
    e = bot(b, o, wl=NUR_A)[0]
    assert im_journal(e) == 0.93 and e._verkauf_unklar[A]["order_id"] == str(b.offen()[0]["id"]), (r, journal(e), e._verkauf_unklar)
    for _ in range(22):
        tick(e)
    assert b.bestand(A) == 0 and not journal(e) and not e._verkauf_unklar and len(verkaufs_posts(b)) == 1, (b.bestand(A), journal(e))
    print("OK A35: ueberfluessiger zweiter Verkauf wird storniert, von einem noetigen weiss der Bot auch nach dem Neustart")


def test_a36_teilverkauf_ohne_antwort():
    """Die Zahl in eigene_bestaende.json ist veraltet, deshalb verkauft der Bot vorsichtig nur einen Teil. Der kommt an, aber der Bot stirbt
    vor der Antwort, oder sie geht verloren. Vorher suchte er danach nur einen Verkauf der vollen Menge, fand keinen und verkaufte alles
    noch einmal, auch Stuecke des Menschen. Jetzt steht die gesendete Menge im Vermerk.
    Ohne Stop im Markt: Mit ihm weiss der Bot, dass seine Stuecke noch alle da sind (siehe H19), und verkauft gleich alles."""
    ohne_stop = {**SET, "swing_broker_stop_enabled": False}
    for fall in ("stirbt vor der Antwort", "Antwort verloren"):
        for verzug in (0.0, 45.0, 200.0):
            b, e, o = gekauft(EIGEN)
            ganz = b.gehoert("bot")
            e.broker_stops.cancel(A)
            b.auto_stop = False
            b.von_hand_verkaufen(A, 0.5)                 # eigene, die Datei berichtigt er nicht
            e = bot(b, o, ohne_stop, NUR_A)[0]; tick(e)  # frisch gestartet, deshalb neben eigenen Stuecken vorsichtig
            b.hist_verzug = b.verzug = verzug
            senden = e.client.place_market_order
            def stirbt(*a, **k):
                senden(*a, **k)
                raise Absturz()
            if "stirbt" in fall:
                e.client.place_market_order = stirbt
            else:
                b.bei_post = lambda x: "timeout" if x["type"] == "MARKET" else None
            b.kurs[A] = round(journal(e)[0]["stop_loss"] - 0.01, 2)
            try:
                tick(e)
            except Absturz:
                e = bot(b, o, ohne_stop, NUR_A)[0]
            b.bei_post = lambda x: None
            assert len(verkaufs_posts(b)) == 1 and abs(verkaufs_posts(b)[0]["quantity"]) < ganz, (fall, verkaufs_posts(b))
            for _ in range(20):
                tick(e)
                assert b.gehoert("mensch") == EIGEN - 0.5 and b.gehoert("bot") >= 0, (fall, verzug, b.gehoert("bot"), verkaufs_posts(b), MELDUNGEN)
            assert not journal(e) and b.bestand(A) == EIGEN - 0.5 and len(verkaufs_posts(b)) == 2, (fall, verzug, journal(e), b.bestand(A), verkaufs_posts(b))
    print("OK A36: Teilverkauf ohne Antwort -> der Bot findet ihn wieder und verkauft nur noch seinen Rest")


def test_a37_stop_bleibt_liegen_neben_nicht_eingetragenen_stuecken():
    """Der Software-Stop greift, aber der Stop im Markt laesst sich nicht stornieren (HTTP 502). Verkauft der Bot trotzdem, loest danach auch
    der Stop noch aus und nimmt Stuecke eines Menschen, die der nicht eingetragen hat (Zufallstest 1051304)."""
    b, e, o = gekauft()
    b.von_hand_kaufen(A, 17.0)
    tick(e); tick(e)
    b.bei_delete = lambda x, n: "502"
    b.kurs[A] = round(journal(e)[0]["stop_loss"] - 0.01, 2)
    for _ in range(3):
        tick(e)
        assert not verkaufs_posts(b) and len(b.stops()) == 1 and im_journal(e) == b.gehoert("bot") > 0, (verkaufs_posts(b), b.stops())
    assert meldung("wartet"), MELDUNGEN
    stop_faellt(b)                                       # der Stop hat bis hierher geschuetzt und verkauft jetzt
    b.bei_delete = lambda x, n: None
    for _ in range(3):
        tick(e)
    assert b.bestand(A) == b.gehoert("mensch") == 17.0 and not verkaufs_posts(b) and not journal(e) and not b.offen(), (b.bestand(A), journal(e))

    b, e, o = gekauft()                                  # klappt das Storno beim naechsten Mal, wird normal verkauft
    b.von_hand_kaufen(A, 17.0)
    tick(e); tick(e)
    b.bei_delete = lambda x, n: "502"
    b.auto_stop = False
    b.kurs[A] = round(journal(e)[0]["stop_loss"] - 0.01, 2)
    tick(e)
    b.bei_delete = lambda x, n: None
    tick(e); tick(e)
    assert b.bestand(A) == b.gehoert("mensch") == 17.0 and len(verkaufs_posts(b)) == 1 and not journal(e) and not b.offen(), b.bestand(A)
    print("OK A37: Stop im Markt nicht stornierbar neben Stuecken eines Menschen -> der Stop schuetzt weiter, kein zweiter Verkauf")


def test_a38_kill_im_kauf_und_nichts_ist_abrufbar():
    """Kill-Switch mitten im Kauf. Ein Teil ist gekauft, das Depot zeigt ihn erst nach einer Minute, die Historie antwortet nicht. Vorher
    galt der Kauf dann als storniert, und die Antwort des Kill-Switch sagte nichts von den Stuecken (Zufallstest 1051070)."""
    b = broker(T212MitBuch); e, o = bot(b, wl=NUR_A)
    b.verzug = 60.0
    b.fuellplan = lambda x: [(0.5, 0.5)] if x["type"] == "LIMIT" else [(0.5, abs(x["quantity"]))]
    b.bei_post = lambda x: e._stop_event.set()           # der Knopf, waehrend die Kauf-Order rausgeht
    tick(e, pause=0)
    assert b.gehoert("bot") == 0.5 and not journal(e), (b.bestand(A), journal(e))
    b.bei_post = lambda x: None
    b.bei_get = nur_historie(lambda: "timeout")
    MELDUNGEN.clear()
    r = e.kill()
    assert A in str(r["errors"]) and "ungeklärt" in str(r["errors"]) and meldung("ungeklärt"), r
    b.bei_get = lambda pfad, n: None
    b.verzug = 0.0
    Uhr.vor(120)
    e = bot(b, o, wl=NUR_A)[0]                           # nach dem naechsten Start findet er ihn und verwaltet ihn
    for _ in range(3):
        tick(e)
    assert im_journal(e) == b.gehoert("bot") == 0.5 and len(b.stops()) == 1, (journal(e), b.stops(), MELDUNGEN)
    print("OK A38: Kill mitten im Kauf, Depot verspaetet, Historie stumm -> die Antwort nennt den ungeklaerten Kauf")


def test_a39_bot_thread_bucht_nicht_waehrend_der_kill_switch_laeuft():
    """Der Stop hat verkauft, der Mensch kauft eigene nach. Der Kill-Switch hat das Journal schon gelesen, da traegt der Bot-Thread den
    Verkauf des Stops noch ein. Der Kill-Switch hielt ihn dadurch fuer fremd und verkaufte ein zweites Mal (Zufallstest 1051324)."""
    for was in ("Stop hat verkauft", "von Hand verkauft"):
        b, e, o = gekauft(EIGEN)
        if "Stop" in was:
            stop_faellt(b)
        else:
            vom_bot_verkauft(b, b.gehoert("bot"), stops_weg=True)
        b.von_hand_kaufen(A, 15.0)                       # noch nicht eingetragen
        gelesen, lesen = e.journal.get_all_open_trades(), e.journal.get_all_open_trades
        trade = dict(gelesen[0])
        e._stop_event.set()                              # Knopf gedrueckt. Der Durchlauf des Bot-Threads ist noch nicht zu Ende
        da = b.bestand(A)
        assert (e._abgleich_mit_historie(trade, A, SET) if "Stop" in was else e._handverkauf_buchen(trade, A, da, trade["quantity"], SET)) is None
        assert len(journal(e)) == 1, "waehrend des Kill-Switch traegt der Bot-Thread nichts ein"
        e.journal.get_all_open_trades = lambda: (setattr(e.journal, "get_all_open_trades", lesen), gelesen)[1]
        r = e.kill()
        assert not verkaufs_posts(b) and b.bestand(A) == b.gehoert("mensch") == EIGEN + 15.0, (was, r, b.bestand(A), verkaufs_posts(b))
        z = letzter_trade(e)
        assert not journal(e) and z["exit_price_source"] == "broker", (was, r, z)
    print("OK A39: Der Bot-Thread traegt nichts mehr ein, sobald der Kill-Switch laeuft -> kein zweiter Verkauf")


def test_a40_kill_ohne_journal():
    """Das Journal ist nicht lesbar. Dann beweist nur der gemerkte Stop im Markt, welche Stuecke dem Bot gehoeren. Ist der weg, hat er
    verkauft oder ein Mensch: nichts senden (Zufallstest 1051542). Und die Antwort nennt, was im Depot liegt (8884)."""
    b, e, o = gekauft()
    vom_bot_verkauft(b, b.gehoert("bot"), stops_weg=True)      # von Hand, Trading 212 gibt dafuer den Stop frei
    b.von_hand_kaufen(A, 40.0)
    journal_kaputt(e)
    r = e.kill()
    assert b.bestand(A) == 40.0 and not verkaufs_posts(b) and "Der Stop im Markt ist weg" in str(r["errors"]), r

    b, e, o = gekauft(EIGEN)                             # der Bot hat seinen Stop gerade selbst storniert, um zu verkaufen
    menge = b.gehoert("bot")
    e.broker_stops.cancel(A)
    journal_kaputt(e)
    r = e.kill()
    assert not verkaufs_posts(b) and f"{menge:g} Stück {A}" in r["errors"][0] and r["closed_positions"] == [], r
    print("OK A40: Kill ohne lesbares Journal -> verkauft nur bei liegendem Stop, die Antwort nennt den Rest im Depot")


def test_a41_die_historie_zeigt_den_stop_nur_einmal():
    """Der Stop hat verkauft. Eine Antwort der Order-Historie zeigt es, die naechste ist wieder aelter und zeigt es nicht. Der Bot fragte in
    einem Durchlauf zweimal, hielt den Stop fuer erledigt, fand keinen Verkauf und nahm die Stuecke des Menschen."""
    leer = httpx.Response(200, json={"items": [], "nextPagePath": None})
    for bestaetigt in (True, False):
        for zeigt in (1, 2, 3, 4):
            b, e, o = gekauft(EIGEN, bestaetigt)
            stop_faellt(b)
            abrufe = []
            b.bei_get = lambda pfad, n: leer if pfad == "/equity/history/orders" and (abrufe.append(1) or len(abrufe) != zeigt) else None
            for _ in range(4):
                tick(e)
            wo = f"bestaetigt {bestaetigt}, nur Abruf {zeigt} zeigt den Verkauf"
            assert len(abrufe) >= zeigt and b.bestand(A) == EIGEN and not verkaufs_posts(b), f"{wo}: Depot {b.bestand(A)}, Abrufe {len(abrufe)}"
            b.bei_get = lambda pfad, n: None
            for _ in range(4):
                tick(e)
            assert b.bestand(A) == EIGEN and not verkaufs_posts(b) and not journal(e) and letzter_trade(e)["exit_price_source"] == "broker", wo
    print("OK A41: die Historie zeigt den Verkauf des Stops nur in einer einzigen Antwort -> trotzdem kein zweiter Verkauf")


def test_a42_kill_nach_einem_angebrochenen_stop():
    """Der Stop im Markt hat gerade einen Teil verkauft, ein Mensch haelt selbst Stuecke, dann kommt der Kill-Switch. Er zaehlte den Verkauf des
    eigenen Stops doppelt (auch noch als Verkauf eines Menschen), liess den Rest liegen und meldete die Position als geschlossen."""
    for mensch in (0.0, EIGEN):
        for teil in (0.61, 1.22):
            for rest_liegt in (True, False):
                b, e, o = gekauft(mensch)
                stopp = b.stops()[0]
                b.auto_stop = False
                b.kurs_setzen(A, round(stopp["stopPrice"] - 0.05, 2))
                b.fuelle(stopp, teil)
                if not rest_liegt:
                    stopp["status"] = "CANCELLED"
                r = e.kill()
                wo, rest = f"Mensch {mensch:g}, Stop hat {teil:g} von 1.53 verkauft, Rest liegt noch {rest_liegt}", round(1.53 - teil, 2)
                assert r == {"closed_positions": [A], "errors": []} and not journal(e), f"{wo}: {r}"
                assert b.gehoert("bot") == 0 and b.bestand(A) == mensch and not b.offen(), f"{wo}: Bot {b.gehoert('bot')}, Depot {b.bestand(A)}"
                assert [abs(x["quantity"]) for x in verkaufs_posts(b)] == [rest] and [round(q, 6) for q, *_ in zu(e)] == sorted([teil, rest]), f"{wo}: {zu(e)}"
    print("OK A42: Kill-Switch nach einem angebrochenen Stop -> verkauft genau den Rest, mit und ohne Stuecke eines Menschen")


def test_a43_rest_nach_angebrochenem_stop():
    """Der Stop im Markt wird zu 40 Prozent ausgefuehrt, den Rest verwirft der Broker, der Kurs erholt sich. Der Rest der Position bekam nie
    wieder einen Stop in den Markt: Der Bot wartete weiter auf den alten."""
    for vorlauf in range(6):                          # der Bot sieht nur alle paar Durchlaeufe nach, ob der Stop noch liegt
        for neustart in (False, True):
            b, e, o = gekauft()
            for _ in range(vorlauf):
                tick(e)
            stopp, soft = b.stops()[0], journal(e)[0]["stop_loss"]
            b.auto_stop = False
            b.kurs_setzen(A, round(stopp["stopPrice"] - 0.05, 2))
            b.fuelle(stopp, 0.61)
            stopp["status"] = "CANCELLED"
            b.kurs_setzen(A, round(soft * 1.03, 2))
            if neustart:
                e, _ = bot(b, o, wl=NUR_A)
            for _ in range(8):
                tick(e)
            wo = f"Vorlauf {vorlauf}, Neustart {neustart}"
            assert im_journal(e) == b.gehoert("bot") == 0.92 and [abs(x["quantity"]) for x in b.stops()] == [0.92], f"{wo}: {journal(e)} {b.stops()}"
            assert not verkaufs_posts(b) and not gesperrt(o), wo
    print("OK A43: Stop zum Teil ausgefuehrt, Rest verworfen, Kurs erholt -> der Rest bekommt in wenigen Minuten einen neuen Stop")


def test_a44_kill_order_abgelehnt_und_das_depot_kommt_leer_an():
    """Der Kill-Switch verkauft, der Broker lehnt die Order spaeter ab oder fuehrt nur einen Teil aus, und ein einziger Blick ins Depot kommt leer
    an (HTTP 200, leere Liste). Er hielt das fuer „alles verkauft“ und meldete die Position als geschlossen."""
    def einmal_leer(b, k):
        blicke = []
        return lambda pfad, n: httpx.Response(200, json=[]) if pfad == "/equity/portfolio" and (blicke.append(1) or len(blicke) == k) else None
    for teil in (0.0, 0.61):
        for spaet in (0.0, 10.0):                     # so lange hinkt die Order-Historie nach
            for k in (1, 2, 3, 4):
                b, e, o = gekauft()
                b.hist_verzug = spaet

                def plan(x):
                    verworfen(x, 20)
                    return [(0.5, teil)] if teil else []
                b.fuellplan, b.bei_get = plan, einmal_leer(b, k)
                r = e.kill()
                b.bei_get = lambda pfad, n: None
                Uhr.vor(600)
                rest = round(1.53 - teil, 2)
                wo = f"{teil:g} verkauft, {k}. Blick ins Depot leer, Historie {spaet:g} s spaeter"
                assert b.gehoert("bot") == rest and A in str(r["errors"]) and not r["closed_positions"], f"{wo}: {r}"
                assert im_journal(e) >= rest, f"{wo}: {journal(e)}"
    print("OK A44: Kill-Switch, Order abgelehnt, Depot einmal leer -> die Antwort sagt, dass noch etwas da ist")


def test_a45_stop_bleibt_beim_nachsehen_im_markt():
    """Ein Verkauf ohne Antwort kam nie an, der Kurs erholt sich. Zehn Minuten lang stornierte der Bot in jedem Durchlauf seinen Stop im Markt,
    nur um nachzusehen, und setzte ihn danach neu. Neben Stuecken eines Menschen nimmt er ihn weiter weg: Dort koennte er sie verkaufen."""
    b, e, o = gekauft()
    soft = journal(e)[0]["stop_loss"]
    b.bei_post = lambda x: "weg" if x["type"] == "MARKET" else None
    b.kurs_setzen(A, round(soft * 0.999, 2))
    tick(e)
    assert len(verkaufs_posts(b)) >= 1 and im_journal(e) == b.gehoert("bot") == 1.53
    b.bei_post = lambda x: None
    b.kurs_setzen(A, round(soft * 1.02, 2))
    tick(e); tick(e)                                  # hier darf er ihn noch einmal neu setzen
    stops, ohne = [x["id"] for x in b.stops()], []

    def messen():
        ohne.append(not b.stops())
        Uhr.wecker.append((Uhr.mono + 1, messen))
    messen()
    for _ in range(14):
        tick(e)
    assert len(stops) == 1 and [x["id"] for x in b.stops()] == stops and not any(ohne), f"{sum(ohne)} Sekunden ohne Stop, {len(b.posts)} Orders"
    assert im_journal(e) == b.gehoert("bot") == 1.53 and not gesperrt(o)
    print("OK A45: Verkauf kam nie an, Kurs erholt sich -> waehrend der Bot nachsieht, bleibt sein Stop im Markt")


def test_a46_anderes_konto_im_selben_ordner():
    """Erst Uebungskonto, dann echtes Geld, und der Ordner data/ blieb liegen: Das Journal nennt Stuecke, die dem Bot im neuen Konto nicht
    gehoeren. Haelt dort ein Mensch denselben Titel, hat der Bot dessen Stuecke verkauft."""
    b, e, o = gekauft()
    datei = o / "konto.json"
    merk = json.loads(datei.read_text(encoding="utf-8"))
    assert set(merk) == {"konto", "schluessel"} and all(len(x) == 16 for x in merk.values()), merk      # nur Fingerabdruecke

    def konto(nummer, server="demo.invalid", ordner=o, antwort=None):
        """Neustart mit anderen Schluesseln. Im neuen Konto hat ein Mensch genauso viele Stuecke, wie im Journal stehen."""
        n = broker(T212MitBuch)
        n.schluessel = "neu"
        n.von_hand_kaufen(A, 1.53)
        n.bei_get = lambda pfad, k: (antwort or httpx.Response(200, json={"currencyCode": "EUR", "id": nummer})) if pfad == "/equity/account/info" else None
        x, _ = bot(n, ordner, wl=NUR_A)
        x.client.server = server
        return n, x

    for nummer, server in ((987654321, "demo.invalid"), (1, "live.invalid")):
        n, x = konto(nummer, server)
        for kurs in (KURS[A], 100.0):                 # auch unter dem Stop-Loss: Es sind nicht seine Stuecke
            n.kurs_setzen(A, kurs)
            for _ in range(6):
                assert tick(x) == "ok"
        assert not n.posts and n.gehoert("mensch") == n.bestand(A) == 1.53 and im_journal(x) == 1.53, (n.posts, journal(x))
        schleife(x)
        assert x.ruhe_grund == "anderes Konto als bisher" and "data/ umbenennen" in x.state.last_error, (x.ruhe_grund, x.state.last_error)
        assert len(meldung("anderes Konto als bisher")) == 1 and str(nummer) * 3 not in str(MELDUNGEN), MELDUNGEN
        assert "987654321" not in str(MELDUNGEN) + datei.read_text(encoding="utf-8") + str(x.state.last_error), "nie die Kontonummer nennen"
        r = x.kill()
        assert r["closed_positions"] == [] and "anderen Konto" in r["errors"][0] and not n.posts and im_journal(x) == 1.53, r
        r = x.kill(liquidate_all=True)                # ausdruecklich alles im Konto verkaufen: Das meint dieses Konto
        Uhr.vor(5)
        assert n.bestand(A) == 0 and "anderen Konto" in r["errors"][0], (r, n.bestand(A))
        assert im_journal(x) == 1.53, "das Journal gehoert zum anderen Konto und bleibt, wie es ist"
    assert json.loads(datei.read_text(encoding="utf-8")) == merk

    e, _ = bot(b, o, wl=NUR_A)                        # zurueck zum ersten Konto: alles wie vorher
    b.bei_get = lambda pfad, k: None
    Uhr.wecker.clear()
    tick(e)
    assert im_journal(e) == b.gehoert("bot") == 1.53 and e.ruhe_grund != "anderes Konto als bisher"
    n, x = konto(7, antwort=httpx.Response(502, text="Bad Gateway"))
    tick(x)
    assert x.ruhe_grund == "Trading 212 nennt die Kontonummer nicht", "nicht abrufbar: abwarten, siehe test_h6 in test_befunde_pr26.py"
    n, x = konto(7)
    datei.unlink()                                    # ein Mensch gibt frei
    tick(x)
    assert x.ruhe_grund != "anderes Konto als bisher" and json.loads(datei.read_text(encoding="utf-8")) != merk
    print("OK A46: anderes Konto im selben Ordner -> der Bot handelt nicht, der Kill-Switch verkauft nichts nach dem alten Journal")


def test_a47_sperre_freigegeben_bevor_der_kauf_geklaert_ist():
    """Wie A27, aber der Mensch traegt seine Stuecke ein und loescht order_unklar.json, bevor die Historie wieder antwortet. Damit war der
    Vermerk weg, dass die Menge noch nicht belegt ist. Der Stop im Markt lag weiter auf Stuecken des Menschen und hat sie verkauft
    (Zufallstest 3000737)."""
    for teil in (0.4, 0.0):
        b = broker(T212MitBuch); e, o = bot(b, wl=NUR_A)
        b.fuellplan = lambda x: ([(0.5, abs(x["quantity"]) * teil)] if teil else []) if x["quantity"] > 0 else [(0.5, abs(x["quantity"]))]
        b.bei_post = lambda x: Uhr.wecker.append((Uhr.mono + 0.6, lambda: b.von_hand_kaufen(A, 0.8))) if x["type"] == "LIMIT" else None
        b.bei_get = nur_historie(lambda: "502")
        tick(e)
        soll = b.gehoert("bot")
        assert abs(im_journal(e) - soll - 0.8) < 1e-6 and gesperrt(o), (teil, journal(e))
        eigene(o, {A: 0.8})
        (o / "order_unklar.json").unlink()
        tick(e); tick(e)
        assert abs(im_journal(e) - soll - 0.8) < 1e-6, "ohne Historie ist noch nichts belegt"
        b.bei_get = lambda pfad, n: None
        for _ in range(3):
            tick(e)
        assert abs(im_journal(e) - soll) < 1e-6 and meldung("berichtigt"), (teil, journal(e), MELDUNGEN)
        assert [round(abs(x["quantity"]), 6) for x in b.stops()] == ([round(soll, 6)] if soll else []), (teil, b.stops())
        b.kurs_setzen(A, 140.0)
        tick(e)
        assert b.gehoert("mensch") == 0.8 and b.gehoert("bot") == 0 and not journal(e), (teil, b.besitz, journal(e))
    print("OK A47: Sperre zu frueh freigegeben -> der Bot rechnet seinen Kauf nach, sobald die Historie antwortet")


def test_a48_verkauf_wartet_und_das_depot_kommt_leer_an():
    """Der Broker nimmt den Verkauf an, fuehrt ihn aber nicht aus (Handel ausgesetzt), und das Depot kommt leer an. Zwei leere Blicke galten
    als „verkauft“: Der Kill-Switch meldete die Position als geschlossen, im Alltag trug der Bot den Trade aus."""
    for kill in (True, False):
        b, e, o = gekauft()
        b.fuellplan = lambda x: []
        b.bei_get = lambda pfad, n: httpx.Response(200, json=[]) if pfad == "/equity/portfolio" and verkaufs_posts(b) else None
        if kill:
            r = e.kill()
            assert not r["closed_positions"] and "noch nicht ausgeführt" in str(r["errors"]), r
        else:
            b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] * 0.999, 2))
            tick(e)
            assert meldung("wartet"), MELDUNGEN
        assert im_journal(e) == b.gehoert("bot") == 1.53 and len(verkaufs_posts(b)) == 1, (kill, journal(e))
        b.fuelle(next(x for x in b.offen() if x["type"] == "MARKET"), 1.53)      # der Handel geht weiter
        b.bei_get = lambda pfad, n: None
        if kill:
            starten(e)
        tick(e); tick(e)
        z = letzter_trade(e)
        assert not journal(e) and z["exit_price_source"] == "broker" and len(verkaufs_posts(b)) == 1 and b.bestand(A) == 0, (kill, z)
    print("OK A48: Verkauf wartet beim Broker, Depot leer -> gilt nicht als verkauft, gebucht wird erst die Ausfuehrung")


def test_a49_mensch_verkauft_bevor_der_kauf_im_journal_steht():
    """Bis ein Kauf im Journal steht, vergeht bis zu eine Minute. Verkauft ein Mensch die Stuecke dazwischen, lag sein Verkauf vor der Kaufzeit
    im Journal, und der Bot fand ihn nie: Der Trade blieb offen, der Stop lag auf Stuecken des Menschen (Zufallstest 2000408)."""
    b = broker(T212MitBuch); e, o = bot(b, wl=NUR_A)
    b.fuellplan = lambda x: [(0.5, round(abs(x["quantity"]) * 0.4, 2))] if x["quantity"] > 0 and not x.get("_mensch") else [(0.5, abs(x["quantity"]))]

    def mensch():
        b.von_hand_kaufen(A, 5.0)
        b.von_hand_verkaufen(A, b.gehoert("bot"))
        eigene(o, {A: 5.0})
    b.bei_post = lambda x: Uhr.wecker.append((Uhr.mono + 2, mensch)) if x["type"] == "LIMIT" else None

    def storno(x, n):                                 # das Storno kommt an, nur die Antwort fehlt. Beim zweiten Mal: 404
        if x["type"] == "LIMIT" and x in b.offen():
            x["status"], x["_fertig"] = "CANCELLED", Uhr.mono
            return "timeout"
    b.bei_delete = storno
    tick(e)
    b.bei_post = lambda x: None
    assert len(journal(e)) == 1 and b.gehoert("mensch") + b.gehoert("bot") == 5.0, (journal(e), MELDUNGEN)
    for _ in range(3):
        tick(e)
    assert not journal(e) and not b.stops() and b.bestand(A) == 5.0 and meldung("von Hand verkauft"), (journal(e), b.stops(), MELDUNGEN)
    assert letzter_trade(e)["exit_price_source"] == "broker"
    print("OK A49: von Hand verkauft, bevor der Kauf im Journal steht -> ausgetragen, kein Stop auf Stuecken des Menschen")


# ================================================================ B) Das Depot stimmt gerade nicht
def test_b1_depot_kommt_leer_an():
    """Trading 212 meldet ein leeres Depot (HTTP 200, []). Vorher schloss der Bot den Trade nach zwei Durchlaeufen, stornierte den Stop
    und kaufte die naechste Aktie."""
    for wie_lange in (2, 9, 25):
        b, e, o = gekauft(wl=None)
        stopp = b.stops()[0]["id"]
        b.bei_get = lambda pfad, n: httpx.Response(200, json=[]) if pfad == "/equity/portfolio" else None
        for _ in range(wie_lange):
            tick(e)
        assert [x["ticker"] for x in journal(e)] == [A] and [x["id"] for x in b.stops()] == [stopp], f"{wie_lange} Durchlaeufe: {journal(e)}"
        assert bool(meldung("fehlt im Depot")) == (wie_lange >= 10), MELDUNGEN
        b.bei_get = lambda pfad, n: None
        for _ in range(3):
            tick(e)
        assert b.hat() == [A] and im_journal(e) == b.bestand(A) and not gesperrt(o), wie_lange
    print("OK B1: leeres Depot -> Trade und Stop bleiben, nach zehn Durchlaeufen eine Meldung")


def test_b2_depot_zeigt_den_kauf_spaet():
    for verzug in (5, 30, 90, 180, 300):
        b = broker(T212MitBuch); b.verzug = float(verzug)
        e, o = bot(b)
        for _ in range(9):
            tick(e)
        assert b.hat() == [A] and im_journal(e) == b.bestand(A) and len(b.stops()) == 1 and not gesperrt(o), f"{verzug} s: {b.hat()} {journal(e)}"
    print("OK B2: das Depot zeigt den Kauf erst nach Minuten -> eine Position, im Journal, mit Stop")


def test_b3_depot_zeigt_den_verkauf_spaet():
    """Danach liegt scheinbar noch etwas im Depot. Die Sperre muss sich von selbst loesen, sonst kauft der Bot nie wieder."""
    b, e, o = gekauft(wl=None)
    b.verzug = 200.0
    b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
    for _ in range(4):
        tick(e)
    assert not journal(e) and gesperrt(o) and meldung("unbekannte Stücke"), "solange unklar ist, wem die Stuecke gehoeren, kein Kauf"
    b.verzug = 0.0
    for _ in range(9):
        tick(e)
    assert not gesperrt(o) and [x["ticker"] for x in journal(e)] == [B] and b.gehoert("bot", B) > 0
    print("OK B3: das Depot zeigt den Verkauf spaet -> gesperrt, loest sich danach selbst")


def test_b4_aktiensplit():
    """Aus 1 mach 10 (oder umgekehrt): andere Stueckzahl, anderer Kurs, derselbe Wert. Der alte Stop ist weg."""
    for faktor in (10.0, 2.0, 0.5):
        b, e, o = gekauft()
        vorher = journal(e)[0]
        b.auto_stop = False
        menge, ek = b.pos[A]
        b.pos[A] = b.sichtbar[A] = [round(menge * faktor, 6), ek / faktor]
        b.kurs[A] = round(b.kurs[A] / faktor, 2)
        b.stops()[0]["status"] = "CANCELLED"
        for _ in range(4):
            tick(e)
        t = journal(e)[0]
        assert not verkaufs_posts(b) and abs(t["quantity"] - vorher["quantity"] * faktor) < 1e-6, f"{faktor}: {t}"
        for feld in ("entry_price", "stop_loss", "take_profit"):
            assert abs(t[feld] - vorher[feld] / faktor) < 0.01, (faktor, feld, t[feld])
        s = b.stops()
        assert len(s) == 1 and abs(s[0]["quantity"]) == t["quantity"] and s[0]["stopPrice"] < b.kurs[A], s
        assert meldung("Aktiensplit") and not gesperrt(o), MELDUNGEN
    print("OK B4: Aktiensplit -> Journal und Stop angepasst, nichts verkauft")


def test_b5_teil_von_hand_verkauft():
    """Ein Mensch verkauft in der App einen Teil der Position. Vorher wusste der Bot es nicht und bekam keinen Stop mehr in den Markt."""
    b, e, o = gekauft()
    b.kurs[A] = 157.0
    b.von_hand_verkaufen(A, 0.5)
    tick(e); tick(e)
    assert im_journal(e) == 1.03 and [abs(x["quantity"]) for x in b.stops()] == [1.03], (journal(e), b.stops())
    teil = [t for t in map(dict, e.journal.get_trades(limit=5)) if t["status"] == "closed"]
    assert [(t["quantity"], t["exit_price"], t["exit_price_source"]) for t in teil] == [(0.5, 157.0, "broker")], teil
    b.kurs_setzen(A, round(b.stops()[0]["stopPrice"] - 0.5, 2))
    tick(e)
    assert not journal(e) and b.bestand(A) == 0 and letzter_trade(e)["quantity"] in (1.03, 0.5)
    print("OK B5: Teil von Hand verkauft -> mit echtem Kurs ausgetragen, Stop gilt fuer den Rest")


def test_b6_depot_und_orders_leer():
    """Depot UND offene Orders kommen lange leer an. Nur der Kontostand sagt noch, dass Geld in Aktien steckt. Vorher trug der Bot den
    Trade nach zehn Durchlaeufen aus und kaufte die naechste Aktie. Die alte lag danach ohne Stop da."""
    b, e, o = gekauft(wl=None)
    stopp = b.stops()[0]["id"]
    b.bei_get = lambda pfad, n: httpx.Response(200, json=[]) if pfad in ("/equity/portfolio", "/equity/orders") else None
    for _ in range(25):
        tick(e)
    assert [x["ticker"] for x in journal(e)] == [A] and b.hat() == [A], (journal(e), b.hat())
    assert "steckt aber noch Geld" in meldung("fehlt im Depot")[0], MELDUNGEN
    b.bei_get = lambda pfad, n: None
    for _ in range(3):
        tick(e)
    assert im_journal(e) == b.bestand(A) and [x["id"] for x in b.stops()] == [stopp] and not gesperrt(o)

    # Gegenprobe: Die Aktie ist wirklich weg, ohne Order (Uebernahme gegen Bargeld). Dann ist auch kein Geld mehr angelegt.
    b, e, o = gekauft(wl=NUR_A)
    b.auto_stop = False
    menge, ek = b.pos.pop(A)
    b.sichtbar.pop(A, None)
    b.cash += menge * ek * b.usd
    b.stops()[0]["status"] = "CANCELLED"
    for _ in range(9):
        tick(e)
    assert [x["ticker"] for x in journal(e)] == [A], "neun Durchlaeufe lang noch abwarten"
    tick(e); tick(e)
    assert letzter_trade(e)["status"] == "closed" and meldung("Journal abgeglichen"), (journal(e), MELDUNGEN)
    print("OK B6: Depot und Orders leer, aber laut Kontostand investiert -> Trade und Stop bleiben. Wirklich weg -> ausgetragen")


# ================================================================ C) Orders, die nur zum Teil ausgefuehrt werden
def verworfen(o, nach):
    """Der Broker verwirft nach so vielen Sekunden den Rest einer Order."""
    Uhr.wecker.append((Uhr.mono + nach, lambda: o.update(status="CANCELLED")))


def teilverkauf(b, teil, nach):
    """Der erste Verkauf wird nur zu `teil` ausgefuehrt, `nach` Sekunden spaeter verwirft der Broker den Rest. Weitere gehen durch."""
    def plan(x):
        if x["quantity"] > 0 or len(verkaufs_posts(b)) > 1:
            return [(0.5, abs(x["quantity"]))]
        verworfen(x, nach)
        return [(0.5, round(abs(x["quantity"]) * teil, 2))]
    b.fuellplan = plan


def zu(e):
    return sorted((t["quantity"], t["exit_price"], t["exit_price_source"]) for t in map(dict, e.journal.get_trades(limit=9)) if t["status"] == "closed")


def test_c1_verkauf_nur_zum_teil_ausgefuehrt():
    """Vom Stop-Loss werden 0,61 von 1,53 Stueck ausgefuehrt, der Rest wird verworfen: sofort oder erst nach Minuten, auch ueber
    einen Neustart hinweg, mit und ohne Stuecke eines Menschen im selben Titel."""
    for mensch in (0.0, EIGEN):
        for nach in (0.6, 200.0):
            for neustart in (False, True):
                b, e, o = gekauft(mensch)
                b.auto_stop = False
                teilverkauf(b, 0.4, nach)
                b.kurs_setzen(A, kurs := round(journal(e)[0]["stop_loss"] - 0.01, 2))
                tick(e)
                if neustart:
                    e, _ = bot(b, o, wl=NUR_A)
                for _ in range(8):
                    tick(e)
                wo = f"Mensch {mensch:g}, verworfen nach {nach:g} s, Neustart {neustart}"
                assert b.bestand(A) == mensch and b.gehoert("bot") == 0, f"{wo}: Depot {b.bestand(A)}"
                assert not journal(e) and zu(e) == [(0.61, kurs, "broker"), (0.92, kurs, "broker")], f"{wo}: {zu(e)} {journal(e)}"
                assert not b.offen() and not gesperrt(o), wo
    print("OK C1: Verkauf nur zum Teil ausgefuehrt -> Teil gebucht, Rest verkauft, beides mit echtem Kurs")


def test_c2_kill_nur_zum_teil_ausgefuehrt():
    b, e, o = gekauft(EIGEN)
    teilverkauf(b, 0.4, 0.6)
    r = e.kill()
    assert r["closed_positions"] == [] and "nur 0.61 von 1.53 Stück verkauft" in r["errors"][0], r
    assert im_journal(e) == b.gehoert("bot") == 0.92 and b.gehoert("mensch") == EIGEN
    assert "0.61 von 1.53" in e.state.last_error, "der Fehler steht im Dashboard"
    r = e.kill()                                      # noch einmal gedrueckt: genau der Rest
    assert r == {"closed_positions": [A], "errors": []} and not journal(e) and b.bestand(A) == EIGEN, (r, b.bestand(A))
    assert abs(verkaufs_posts(b)[-1]["quantity"]) == 0.92
    print("OK C2: Kill-Switch nur zum Teil ausgefuehrt -> sagt es, der Rest bleibt im Journal, der naechste Kill verkauft genau ihn")


def test_c3_kill_nach_einem_frueheren_teilverkauf():
    """Der Stop-Loss lief gerade nur zum Teil durch, gebucht ist er noch nicht. Dann kommt der Kill-Switch."""
    for mensch in (0.0, EIGEN):
        b, e, o = gekauft(mensch)
        b.auto_stop = False
        teilverkauf(b, 0.4, 30.0)
        b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
        tick(e)
        assert im_journal(e) == 1.53, "noch offen: Die Order wartete am Ende des Durchlaufs noch"
        r = e.kill()
        assert r == {"closed_positions": [A], "errors": []} and not journal(e), r
        assert b.bestand(A) == mensch and [abs(x["quantity"]) for x in verkaufs_posts(b)] == [1.53, 0.92], verkaufs_posts(b)
        assert [q for q, *_ in zu(e)] == [0.61, 0.92]
    print("OK C3: Kill-Switch nach einem Teilverkauf -> verkauft nur den Rest")


def test_c4_stop_im_markt_nur_zum_teil_ausgefuehrt():
    """40 % des Stops sind ausgefuehrt, der Rest liegt noch oder wird verworfen."""
    for mensch in (0.0, EIGEN):
        for rest_liegt in (True, False):
            b, e, o = gekauft(mensch)
            stopp = b.stops()[0]
            b.auto_stop = False
            b.kurs_setzen(A, round(stopp["stopPrice"] - 0.05, 2))
            b.fuelle(stopp, 0.61)
            if not rest_liegt:
                stopp["status"] = "CANCELLED"
            for _ in range(4):
                tick(e)
            wo = f"Mensch {mensch:g}, Rest liegt noch {rest_liegt}"
            assert b.bestand(A) == mensch and b.gehoert("bot") == 0 and not b.offen(), f"{wo}: {b.bestand(A)} {b.offen()}"
            assert not journal(e) and [q for q, *_ in zu(e)] == [0.61, 0.92], f"{wo}: {zu(e)} {journal(e)}"
    print("OK C4: Stop im Markt nur zum Teil ausgefuehrt -> Teil einmal gebucht, Rest verkauft")


# ================================================================ D) Knoepfe und Neustart
def neuer_prozess(b, o, monkey=None, **wie):
    """Neustart des Programms mit auto_start."""
    e, _ = bot(b, o, wl=NUR_A, **wie)
    starten(e, auto=True)
    return e


def test_d1_pause_und_kill_ueberstehen_einen_neustart():
    """Vorher startete der Bot nach einem Update oder Stromausfall mit auto_start von selbst und kaufte, obwohl ein Mensch ihn
    pausiert oder gestoppt hatte."""
    zuletzt = lambda o: json.loads((o / "schalter.json").read_text(encoding="utf-8"))["zuletzt"]
    b = broker(T212MitBuch); e, o = bot(b, wl=NUR_A)
    e = neuer_prozess(b, o)                           # noch nie ein Knopf gedrueckt
    assert e.is_running() and e.state.status == BotStatus.RUNNING and not (o / "schalter.json").exists()

    e.pause()
    assert zuletzt(o) == "pause"
    e = neuer_prozess(b, o)
    assert e.is_running() and e.state.status == BotStatus.PAUSED and meldung("Pause gilt weiter"), MELDUNGEN
    tick(e)
    assert not b.posts and e.ruhe_grund == "Pause" and e.state.status == BotStatus.PAUSED, "pausiert heisst: kein Kauf"
    e.resume()
    tick(e)
    assert zuletzt(o) == "start" and im_journal(e) == b.gehoert("bot") > 0, "nach Fortsetzen geht es weiter"

    e.pause()                                         # Pause: Der offene Trade wird auch nach dem Neustart verwaltet
    e = neuer_prozess(b, o)
    b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
    tick(e)
    assert not journal(e) and b.bestand(A) == 0

    MELDUNGEN.clear()
    e.kill()
    assert zuletzt(o) == "kill"
    e = neuer_prozess(b, o)
    assert not e.is_running() and e.state.status == BotStatus.STOPPED and "Kill-Switch" in e.state.last_error, e.state.last_error
    assert meldung("bleibt nach dem Neustart aus") and "Im Journal" not in meldung("bleibt nach dem Neustart aus")[0]
    e = neuer_prozess(b, o)                           # auch beim zweiten Mal
    assert not e.is_running()

    (o / "schalter.json").write_text("{kaputt", encoding="utf-8")
    e = neuer_prozess(b, o)
    assert e.is_running() and e.state.status == BotStatus.PAUSED, "unlesbar: im Zweifel nichts kaufen, aber offene Trades verwalten"
    with nicht_schreibbar("schalter.json"):
        e.pause(); e.resume(); r = e.kill()           # kein Knopf scheitert daran
    assert r["errors"] == [] and not e.is_running()
    print("OK D1: Pause und Kill-Switch gelten nach einem Neustart weiter, unlesbare Datei zaehlt als Pause")


def test_d2_fehler_des_kill_switch_bleiben_sichtbar():
    b, e, o = gekauft()
    b.bei_post = lambda x: "connect" if x["type"] == "MARKET" else None
    r = e.kill()
    assert len(r["errors"]) == 1 and "keinen Stop im Markt" in r["errors"][0], r
    assert e.state.last_error == f"Kill-Switch: {r['errors'][0]}" and e.state.status == BotStatus.STOPPED
    schleife(e, 0)                                    # der letzte Durchlauf des Bot-Threads darf den Fehler nicht wegwischen
    assert "Kill-Switch" in e.state.last_error
    e = neuer_prozess(b, o)                           # Programm neu gestartet: bleibt aus und nennt, was noch offen ist
    assert not e.is_running() and f"noch offen: {A}" in e.state.last_error, e.state.last_error
    b.bei_post = lambda x: None
    r = e.kill()
    assert r == {"closed_positions": [A], "errors": []} and e.state.last_error is None and b.bestand(A) == 0, r
    print("OK D2: Fehler des Kill-Switch stehen im Dashboard, bis er geklappt hat oder jemand startet")


def test_d3_auto_start_scheitert():
    """journal.db ist beschaedigt. Vorher stand das nur in der Logdatei, im Dashboard sah alles normal gestoppt aus."""
    import app.main as m
    b, e, o = gekauft()
    (o / "journal.db").write_bytes(b"kaputt" * 500)
    merk = m._engine, m._client, m.load_settings, m.notify
    m._engine, m._client, m.load_settings, m.notify = None, b.client(), lambda: {**SET, "auto_start": True}, be.notify
    try:
        m._auto_start_if_configured()
        assert "Auto-Start fehlgeschlagen" in m.state.last_error and meldung("Auto-Start fehlgeschlagen"), (m.state.last_error, MELDUNGEN)
    finally:
        m._engine, m._client, m.load_settings, m.notify = merk
    print("OK D3: gescheiterter Auto-Start steht im Dashboard und kommt als Meldung")


def test_d4_programm_endet_mitten_im_kauf():
    """Der Dienst wird gestoppt (Update, Neustart des Servers), waehrend der Bot auf die Ausfuehrung eines Kaufs wartet. Vorher war das
    Programm sofort weg: Die Stuecke lagen ohne Stop im Depot, bis der Bot wieder lief."""
    import app.main as m
    b = broker(T212MitBuch); e, o = bot(b, wl=NUR_A)
    im_kauf, weiter = threading.Event(), threading.Event()

    def bei_get(pfad, n):
        if pfad == "/equity/portfolio" and b.kaeufe() and not im_kauf.is_set():
            im_kauf.set()
            assert weiter.wait(20)
    b.bei_get = bei_get
    merk, m._engine = m._engine, None
    try:
        m._sauber_beenden()                           # Dashboard lief, der Bot nie: nichts zu tun
        m._engine = e
        e.start()
        assert im_kauf.wait(20)
        # Im echten Programm beendet der Hauptthread, und der lebt bis zum Schluss. Auch hier endet dieser Thread deshalb nicht: Unter Linux
        # bekaeme sonst der naechste seine Nummer und kaeme damit durch die Sperre.
        beendet, schluss = threading.Event(), threading.Event()
        threading.Thread(target=lambda: (m._sauber_beenden(), beendet.set(), schluss.wait(60)), daemon=True).start()
        assert not beendet.wait(0.3) and not im_journal(e), "das Beenden wartet auf den Kauf"
        weiter.set()
        assert beendet.wait(20)
    finally:
        m._engine = merk
    assert im_journal(e) == b.gehoert("bot") > 0 and len(b.stops()) == 1, (journal(e), b.stops())
    # Danach geht keine Order mehr raus, auch kein Verkauf: Der Bot-Thread wuerde sonst mitten darin beendet.
    verkauf = threading.Thread(target=lambda: e._exit_position(journal(e)[0], A, 100.0, "Test", SET), daemon=True); verkauf.start()
    ECHTES_SLEEP(0.3)
    assert verkauf.is_alive() and not verkaufs_posts(b)
    schluss.set()
    e._stop_event.set()
    e = neuer_prozess(b, o)                           # kein Druck auf einen Knopf: Der naechste Start laeuft wie immer
    assert e.is_running() and e.state.status == BotStatus.RUNNING, e.state.last_error
    print("OK D4: Programm endet mitten im Kauf -> erst fertig kaufen, buchen und den Stop setzen, danach keine Order mehr")


def test_d5_programm_endet_nach_dem_kill_switch():
    """Kill-Switch, waehrend ein Kauf haengt: Der Bot-Thread verkauft ihn, sobald er fertig ist. Wird das Programm genau dann beendet,
    wartet es auch darauf. Und es wartet nie ewig."""
    b = broker(T212MitBuch); e, o = bot(b, wl=NUR_A)
    e._KILL_WARTEZEIT_S = 0.2
    haengt, weiter = threading.Event(), threading.Event()

    def bei_get(pfad, n):
        if pfad == "/equity/portfolio" and b.kaeufe() and not haengt.is_set():
            haengt.set()
            assert weiter.wait(20)
    b.bei_get = bei_get
    e.start()
    assert haengt.wait(20)
    r = e.kill()
    assert "läuft noch" in r["errors"][0] and not verkaufs_posts(b), r
    assert e.herunterfahren(0.2) is False and e._schalter_lock.acquire(timeout=5), "nach Ablauf der Zeit gibt es auf"
    e._schalter_lock.release()
    ergebnis = []
    ende = threading.Thread(target=lambda: ergebnis.append(e.herunterfahren(20)), daemon=True); ende.start()
    weiter.set(); ende.join(25)
    assert ergebnis == [True] and b.bestand(A) == 0 and len(verkaufs_posts(b)) == 1 and not journal(e), (ergebnis, b.bestand(A), journal(e))
    print("OK D5: Programm endet direkt nach dem Kill-Switch -> der nachgeholte Notverkauf wird noch fertig")


# ================================================================ E) Meldungen
def test_e1_zeile_aus_der_mac_meldung_ist_brauchbar():
    """Die Meldung nennt eine Zeile fuer data/eigene_bestaende.json. Auf dem Mac standen darin einfache Anfuehrungszeichen, so
    abgeschrieben war die Datei unlesbar. AppleScript versteht \\" und \\\\."""
    from app import notifications as nt
    skripte = []
    merk = nt.__file__, nt.platform.system, nt.subprocess.run
    nt.__file__ = str(pathlib.Path(tempfile.mkdtemp()) / "app" / "notifications.py")
    nt.platform.system, nt.subprocess.run = lambda: "Darwin", lambda cmd, **k: skripte.append(cmd[-1])
    try:
        nt.notify('Titel "A"', 'Datei C:\\x speichern: {"AAA_US_EQ": 3.5} Danke')
    finally:
        nt.__file__, nt.platform.system, nt.subprocess.run = merk
    assert skripte == ['display notification "Datei C:\\\\x speichern: {\\"AAA_US_EQ\\": 3.5} Danke" with title "Titel \\"A\\"" sound name "Glass"'], skripte
    print("OK E1: Anfuehrungszeichen und Backslash kommen in der Mac-Meldung richtig an")


def test_e2_das_dashboard_nennt_den_grund():
    """Der Bot kauft nichts: Dann steht da, warum. Ins Fehlerfeld kommt nur, was ohne einen Menschen nicht weitergeht."""
    b, e, o = gekauft()
    b.kurs[B] = 150.0
    e.pause()
    schleife(e)
    assert e.ruhe_grund == "" or e.ruhe_grund == "Pause"
    e._pause_event.set()
    schleife(e)
    assert e.ruhe_grund == "Pause" and e.state.last_error is None
    e._pause_event.clear()
    b.von_hand_kaufen(A, 2.0)
    schleife(e)
    assert e.ruhe_grund == "im Depot liegen unbekannte Stücke" and e.state.last_error is None, "einmal kann es eine Verspaetung sein"
    schleife(e)
    assert e.ruhe_grund.startswith("Kaufsperre: Bei Trading 212 liegen 3.53 Stück") and "eigene_bestaende.json" in e.state.last_error, e.state.last_error
    eigene(o, {A: 2.0})
    schleife(e); schleife(e)
    assert e.ruhe_grund == "" and e.state.last_error is None and not gesperrt(o), (e.ruhe_grund, e.state.last_error)
    (o / "equity_guard.json").write_text(json.dumps({"peak": 99999.0, "halted": True, "ts": 0}), encoding="utf-8")
    MELDUNGEN.clear()
    schleife(e, 3)
    assert e.ruhe_grund == "Not-Aus (Freigabe: data/equity_guard.json löschen)" and "Not-Aus" in e.state.last_error
    assert len(meldung("Not-Aus gilt weiter")) == 1, MELDUNGEN
    Uhr.vor(24 * 3600)
    schleife(e)
    assert len(meldung("Not-Aus gilt weiter")) == 2, "einmal am Tag erinnern"
    print("OK E2: Grund fuer ruhende Kaeufe steht im Dashboard, Not-Aus erinnert taeglich")


# ================================================================ F) Handelszeiten
def test_f1_feiertag_und_halber_handelstag():
    """An einem US-Feiertag und nach 13 Uhr New Yorker Zeit an einem halben Tag ist die Boerse zu. Vorher hielt der Bot sie fuer offen: Er
    kaufte noch kurz vor Schluss und verkaufte am Feiertag (der Verkauf ging erst am naechsten Handelstag durch)."""
    e, _ = bot(broker(T212MitBuch), wl=NUR_A)
    echt = be.datetime
    ergebnis = {}
    try:
        for wann, market, erwartet in (("2026-12-23T12:45", "US", (True, 195.0, 195.0)), ("2026-12-24T12:45", "US", (True, 195.0, 15.0)),
                                       ("2026-12-24T13:00", "US", (False, 210.0, 0.0)), ("2026-11-27T12:59", "US", (True, 209.0, 1.0)),
                                       ("2026-07-03T11:00", "US", (False, 0.0, 0.0)), ("2026-07-02T15:59", "US", (True, 389.0, 1.0)),
                                       ("2026-12-26T11:00", "US", (False, 0.0, 0.0)), ("2026-12-24T11:00", "EU", (False, 0.0, 0.0)),
                                       ("2026-12-30T13:45", "EU", (True, 285.0, 15.0)), ("2026-12-29T13:45", "EU", (True, 285.0, 225.0)),
                                       ("2026-05-01T11:00", "EU", (False, 0.0, 0.0)), ("2026-07-03T11:00", "EU", (True, 120.0, 390.0)),
                                       ("2026-12-24T11:00", "XX", (False, 0.0, 0.0))):
            class Fest(echt):
                @classmethod
                def now(cls, tz=None, _wann=wann):
                    return cls.fromisoformat(_wann).replace(tzinfo=tz)
            be.datetime = Fest
            ergebnis[wann, market] = ECHTES_SESSION_MINUTES(e, market), erwartet
    finally:
        be.datetime = echt
    for fall, (ist, soll) in ergebnis.items():
        assert ist == soll, (fall, ist, soll)
    print("OK F1: Feiertage und halbe Handelstage -> die Boerse gilt als zu, der Handelsschluss stimmt")


# ================================================================ G) So koennte die Order-Historie auch aussehen
# Gemessen am 2026-12-28 an 50 Orders: eine Zeile je Order (art ""). Eine Order in mehreren Teilen war nicht dabei. Kaeme sie in einer Zeile je
# Teil an, mit oder ohne Summe, oder stuenden dort auch Orders, die noch laufen: Der Bot muss mit allem zurechtkommen.
FORMEN = [(art, laufend) for art in ("", "je Teil", "Teil allein", "ohne Summe") for laufend in (False, True)]


def in_teilen(b, *wann, anteil=0.4):
    """Jede Order geht in zwei Teilen durch, wann = nach so vielen Sekunden."""
    def plan(x):
        erst = round(abs(x["quantity"]) * anteil, 2)
        return [(wann[0], erst), (wann[1], round(abs(x["quantity"]) - erst, 6))]
    b.fuellplan = plan


def mit_form(art, laufend):
    b = broker(T212MitBuch)
    b.historie_art, b.historie_laufend = art, laufend
    return b


def test_g1_kauf_in_zwei_teilen():
    for art, laufend in FORMEN:
        for was in ("normal", "Antwort fehlt", "Absturz"):
            b = mit_form(art, laufend)
            in_teilen(b, 0.3, 0.6)
            e, o = bot(b, wl=NUR_A)
            if was == "Antwort fehlt":
                b.bei_post = lambda x: "timeout" if x["quantity"] > 0 else None
            if was == "Absturz":
                def sterben(pfad, n):
                    if b.kaeufe():
                        raise Absturz()
                b.bei_get = sterben
            try:
                tick(e); tick(e)
            except Absturz:
                b.bei_get = lambda pfad, n: None
                Uhr.vor(20)
                e, _ = bot(b, o, wl=NUR_A)
            for _ in range(12):
                tick(e)
            wo = f"Historie {art!r}, laufende {laufend}, {was}"
            assert im_journal(e) == b.gehoert("bot") > 0 and len(b.kaeufe()) == 1, f"{wo}: Bot {b.gehoert('bot')}, Journal {im_journal(e)}"
            assert [abs(x["quantity"]) for x in b.stops()] == [im_journal(e)] and not gesperrt(o), f"{wo}: {b.stops()} {MELDUNGEN}"
    print("OK G1: Kauf in zwei Teilen, acht Formen der Historie -> genau die Menge im Journal und im Stop")


def test_g2_verkauf_in_zwei_teilen():
    """Der Stop-Loss geht in zwei Teilen zu zwei Kursen durch, daneben liegen Stuecke eines Menschen."""
    for art, laufend in FORMEN:
        for wann in ((0.3, 0.6), (0.5, 40.0), (0.5, 400.0)):
            for mensch in (0.0, EIGEN):
                b, e, o = gekauft(mensch)
                b.historie_art, b.historie_laufend, b.auto_stop = art, laufend, False
                in_teilen(b, *wann)
                erster = round(journal(e)[0]["stop_loss"] - 0.01, 2)
                zweiter = round(erster - 2.0, 2)
                b.kurs_setzen(A, erster)
                Uhr.wecker.append((Uhr.mono + 30, lambda: b.kurs_setzen(A, zweiter)))      # vor dem zweiten Teil faellt der Kurs weiter
                for _ in range(14):
                    tick(e)
                wo = f"Historie {art!r}, laufende {laufend}, Teile nach {wann} s, Mensch {mensch:g}"
                assert b.gehoert("bot") == 0 and b.bestand(A) == mensch, f"{wo}: Bot {b.gehoert('bot')}, Depot {b.bestand(A)}"
                assert len([x for x in verkaufs_posts(b)]) == 1 and not journal(e) and not gesperrt(o), f"{wo}: {verkaufs_posts(b)} {journal(e)}"
                z = zu(e)
                soll = round((0.61 * erster + 0.92 * (erster if wann[1] < 30 else zweiter)) / 1.53, 4)
                assert sum(q for q, *_ in z) == 1.53 and {s for *_, s in z} == {"broker"}, f"{wo}: {z}"
                assert not art or abs(sum(q * k for q, k, _ in z) / 1.53 - soll) < 0.01, f"{wo}: {z}, Mittel {soll}"
    print("OK G2: Verkauf in zwei Teilen, acht Formen der Historie -> eine Order, mittlerer Kurs, Stuecke des Menschen bleiben")


def test_g3_kill_in_zwei_teilen():
    for art, laufend in FORMEN:
        for wann in ((0.3, 0.6), (0.5, 40.0)):
            for mensch in (0.0, EIGEN):
                b, e, o = gekauft(mensch)
                b.historie_art, b.historie_laufend = art, laufend
                in_teilen(b, *wann)
                r = e.kill()
                Uhr.vor(120)
                wo = f"Historie {art!r}, laufende {laufend}, Teile nach {wann} s, Mensch {mensch:g}"
                assert b.gehoert("bot") == 0 and b.bestand(A) == mensch and len(verkaufs_posts(b)) == 1, f"{wo}: {r}, Depot {b.bestand(A)}"
                r = e.kill()                          # noch einmal: nichts mehr da, also auch nichts mehr zu verkaufen
                assert b.bestand(A) == mensch and len(verkaufs_posts(b)) == 1 and not journal(e), f"{wo}: {r}"
    print("OK G3: Kill-Switch in zwei Teilen, acht Formen der Historie -> genau die Stuecke des Bots")


def test_g4_mensch_verkauft_in_mehreren_teilen():
    """Ein Mensch verkauft in der App Stuecke des Bots, die Order geht in mehreren Teilen durch. Zaehlt der Bot sie je Zeile, traegt er zu viel aus,
    und der Rest liegt ohne Eintrag und ohne Stop im Depot."""
    for art, laufend in FORMEN:
        for menge, teile in ((0.76, 2), (0.46, 3), (0.5, 1)):
            b, e, o = gekauft()
            b.historie_art, b.historie_laufend = art, laufend
            b.von_hand_verkaufen(A, menge, teile=teile)
            for _ in range(4):
                tick(e)
            wo, rest = f"Historie {art!r}, laufende {laufend}, {menge:g} in {teile} Teilen", round(1.53 - menge, 2)
            assert im_journal(e) == b.bestand(A) == rest and [abs(x["quantity"]) for x in b.stops()] == [rest], f"{wo}: {journal(e)} {b.stops()}"
            assert not verkaufs_posts(b) and not gesperrt(o), f"{wo}: {MELDUNGEN}"
    print("OK G4: Mensch verkauft in mehreren Teilen, acht Formen der Historie -> genau diese Menge ausgetragen, Stop fuer den Rest")


if __name__ == "__main__":
    assert DEFAULT_SETTINGS and KURS
    wahl = sys.argv[1:]
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn) and fn.__module__ == __name__ and (not wahl or any(name.startswith(w) for w in wahl)):
            fn()
    print("ALLE TESTS DER BEFUNDE AUS PR #19 BESTANDEN")
