"""Funde aus dem Review von PR #26 (2026-12-29, Dilaras Claude) und aus der Nachpruefung am selben Tag, jeder als kleiner Ablauf: Journal-Fehler
mitten im Teilverkauf, ein Stop, den ein Mensch selbst gesetzt hat, ein fehlender Kontostand, eine unlesbare Konto-Datei, eine fehlende
Kontonummer, ein Programmende mitten im Kill-Switch, eine fehlende Liste der offenen Orders, ein neuer Stop auf Stuecken
eines Menschen. Ab H15 die Funde aus der Pruefung von PR #35. Die Funde zum ETF-Modus stehen in test_etf_befunde.py.
Echter Client, echte Engine, nur Trading 212 ist nachgebaut (tests/nachbau_t212.py). Kein Netz, kein Konto.
Start:  python tests/test_befunde_pr26.py             alle Tests
        python tests/test_befunde_pr26.py test_h1     nur Tests, deren Name so beginnt"""
import contextlib
import json
import os
import pathlib
import sqlite3
import sys
import tempfile
import threading
import time

import httpx

from nachbau_t212 import (A, B, KURS, MELDUNGEN, SET, Absturz, T212MitBuch, Uhr, be, bot, broker, gesperrt, im_journal, iso, journal, letzter_trade,
                          tick)
from app import state_file
from test_ablaeufe import NUR_A, eigene, schleife, verkaufs_posts
from test_befunde_pr19 import EIGEN, gekauft, meldung, starten, stop_faellt


def alle_trades(e):
    return [dict(t) for t in e.journal.get_trades(limit=50)]


def schliessen_scheitert(ordner, ja=True):
    """Der Datentraeger laeuft genau beim Schliessen voll: Neue Zeilen im Journal gehen noch, einen Eintrag zu schliessen nicht mehr."""
    con = sqlite3.connect(ordner / "journal.db")
    con.execute("CREATE TRIGGER voll BEFORE UPDATE ON trades WHEN NEW.status = 'closed' BEGIN SELECT RAISE(ABORT, 'disk full'); END" if ja
                else "DROP TRIGGER voll")
    con.commit()
    con.close()


# ================================================================ H1) Journal-Fehler mitten im Teilverkauf
def test_h1_teilverkauf_und_das_journal_streikt():
    """Ein Teil der Position ist verkauft. Vorher teilte der Bot den Eintrag zuerst und schloss dann den verkauften Teil. Ging das zweite
    schief, standen zwei offene Eintraege da, und der Stop im Markt sprang in jedem Durchlauf zwischen ihren Mengen hin und her."""
    for wie in ("Mensch", "Bot"):
        b, e, o = gekauft()
        schliessen_scheitert(o)
        if wie == "Mensch":                           # er verkauft in der App die Haelfte der Stuecke des Bots
            b.von_hand_verkaufen(A, 0.76)
        else:                                         # der Verkauf des Bots geht nur zum Teil durch, den Rest verwirft der Broker
            b.fuellplan = lambda x: [(0.5, 0.76)] if x["quantity"] < 0 else [(0.5, abs(x["quantity"]))]

            def verwerfen(x):
                if x["type"] == "MARKET":
                    Uhr.wecker.append((Uhr.mono + 1.0, lambda: x.update(status="CANCELLED", _fertig=Uhr.mono)))
            b.bei_post = verwerfen
            b.auto_stop = False
            b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
        tick(e)
        b.bei_post, b.fuellplan = lambda x: None, lambda x: [(0.5, abs(x["quantity"]))]
        b.kurs_setzen(A, KURS[A])                     # der Kurs erholt sich, der Rest soll bleiben
        stops = len([x for x in b.posts if x["type"] == "STOP"])
        for _ in range(4):
            tick(e)
            assert len(alle_trades(e)) == 1 and im_journal(e) == 1.53, f"{wie}: halb geteilt, {[(t['quantity'], t['status']) for t in alle_trades(e)]}"
        neue = len([x for x in b.posts if x["type"] == "STOP"]) - stops
        assert neue <= 5 and len(verkaufs_posts(b)) == (wie == "Bot"), f"{wie}: {neue} neue Stops, {len(verkaufs_posts(b))} Verkaeufe"
        schliessen_scheitert(o, False)
        for _ in range(4):
            tick(e)
        stand = sorted((round(t["quantity"], 4), t["status"]) for t in alle_trades(e))
        assert stand == [(0.76, "closed"), (0.77, "open")] and b.bestand(A) == 0.77, f"{wie}: {stand}, im Depot {b.bestand(A)}"
        assert letzter_trade(e)["exit_price_source"] == "broker" and [abs(x["quantity"]) for x in b.stops()] == [0.77], f"{wie}: {b.stops()}"
        assert not gesperrt(o), MELDUNGEN
    print("OK H1: Journal-Fehler mitten im Teilverkauf -> kein halb geteilter Eintrag, spaeter genau einmal gebucht")


def test_h1b_teil_schliessen_ist_ein_schritt():
    """Journal.log_exit(teil=...): Der verkaufte Teil hat danach denselben Einstieg und seinen eigenen Gewinn, der Rest bleibt offen."""
    b, e, o = gekauft()
    nr = journal(e)[0]["id"]
    pnl = e.journal.log_exit(nr, exit_price=KURS[A] + 10.0, exit_reason="Test", t212_exit_order_id="77", exit_price_source="broker", fx_rate=0.8, teil=0.5)
    rest, teil = [t for t in alle_trades(e) if t["id"] == nr][0], [t for t in alle_trades(e) if t["id"] != nr][0]
    assert (rest["status"], round(rest["quantity"], 6)) == ("open", 1.03) and rest["exit_price"] is None and rest["pnl_abs"] is None, rest
    assert (teil["status"], teil["quantity"], teil["t212_exit_order_id"]) == ("closed", 0.5, "77"), teil
    assert all(teil[f] == rest[f] for f in ("ticker", "entry_time", "entry_price", "stop_loss", "t212_entry_order_id")), (teil, rest)
    assert abs(pnl - (KURS[A] + 10.0 - teil["entry_price"]) * 0.5 * 0.8) < 1e-6 and teil["pnl_abs"] == pnl, (pnl, teil)
    for menge in (0.0, -1.0, 1.03, 5.0):              # nichts, alles oder mehr ist kein Teil: Dann darf sich nichts aendern
        try:
            e.journal.log_exit(nr, exit_price=1.0, exit_reason="Test", t212_exit_order_id=None, teil=menge)
            raise SystemExit(f"teil={menge} haette scheitern muessen")
        except ValueError:
            pass
    assert len(alle_trades(e)) == 2 and round(im_journal(e), 6) == 1.03
    print("OK H1b: ein Teil wird in einem Schritt abgetrennt und geschlossen")


# ================================================================ H2) Ein Stop, den ein Mensch selbst gesetzt hat
def stop_vom_menschen(b, menge, kurs):
    b.nid += 1
    b.orders.append({"id": b.nid, "ticker": A, "quantity": -menge, "type": "STOP", "status": "NEW", "filledQuantity": 0.0, "side": "SELL",
                     "createdAt": iso(), "limitPrice": None, "stopPrice": kurs, "_mensch": True})
    return b.orders[-1]


def test_h2_stop_eines_menschen_mit_genau_der_menge_des_bots():
    """Der Bot kennt seinen Stop nicht mehr (broker_stops.json verloren, Neustart). Ein Mensch hat fuer eigene Stuecke desselben Titels
    einen Stop gesetzt, zufaellig ueber dieselbe Menge. Vorher hielt der Bot ihn fuer seinen, zog ihn nach und stornierte ihn."""
    for eigene_menge in (EIGEN, 0.0):
        b, e, o = gekauft(eigene_menge)
        menge = im_journal(e)
        b.stops()[0].update(status="CANCELLED", _fertig=Uhr.mono)
        (o / "broker_stops.json").unlink()
        seiner = stop_vom_menschen(b, menge, 90.0)
        e, _ = bot(b, o, wl=NUR_A)
        for _ in range(4):
            tick(e)
        vom_bot = [x for x in b.stops() if x is not seiner]
        if eigene_menge:                              # er gehoert zu den Stuecken des Menschen, der Bot setzt einen eigenen daneben
            assert seiner in b.stops() and len(vom_bot) == 1 and abs(vom_bot[0]["quantity"]) == menge, b.stops()
            b.auto_stop = False
            b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))      # Software-Stop: Der Bot verkauft und raeumt nur seinen weg
            for _ in range(3):
                tick(e)
            assert not journal(e) and b.gehoert("bot") == 0 and b.bestand(A) == EIGEN and b.stops() == [seiner], (journal(e), b.stops())
        else:                                         # er liegt auf den Stuecken des Bots, ein zweiter passt nicht daneben: uebernehmen
            assert len(b.stops()) == 1 and e.broker_stops.record(A) and im_journal(e) == menge, (b.stops(), e.broker_stops.orders)
    print("OK H2: Stop eines Menschen ueber genau die Menge des Bots -> bleibt liegen, wenn er eigene Stuecke haelt")


# ================================================================ H3) Kontostand fehlt
def test_h3_kontostand_fehlt_der_stop_gilt_trotzdem():
    """Trading 212 zeigt den Kontostand nicht, das Depot schon. Vorher brach der Durchlauf ganz am Anfang ab, und der Software-Stop
    wurde nicht geprueft. Lag dann auch kein Stop im Markt, lief der Verlust weiter."""
    for name, antwort in (("HTTP 502", lambda: "502"), ("Zeitueberschreitung", lambda: "timeout"), ("ohne freies Geld", lambda: httpx.Response(200, json={"total": 5.0}))):
        for modus in ("swing", "etf"):
            b, e, o = gekauft(settings={**SET, "strategy_mode": "swing"})
            e.TEST_SET["strategy_mode"] = modus
            b.auto_stop = False                       # der Stop im Markt loest nicht aus
            b.bei_get = lambda pfad, n: antwort() if pfad.startswith("/equity/account/") else None
            assert tick(e) != "ok" and im_journal(e) == b.bestand(A) == 1.53, f"{name}, {modus}: ueber dem Stop bleibt alles, wie es ist"
            b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
            for _ in range(2):
                assert tick(e) != "ok", "der fehlende Kontostand wird weiter gemeldet"
            assert b.bestand(A) == 0 and not journal(e) and len(verkaufs_posts(b)) == 1, f"{name}, {modus}: {journal(e)}"
            assert not b.stops() and len([x for x in b.posts if x["quantity"] > 0]) == 1, f"{name}, {modus}: kein Kauf ohne Kontostand"
    print("OK H3: Kontostand fehlt -> der Software-Stop verkauft trotzdem, gekauft wird nichts")


def test_h3b_ohne_kontostand_beweist_ein_leeres_depot_nichts():
    """Kontostand und Depot sind beide gestoert: leer, gar nicht da, oder der Kill-Switch kommt dazwischen. Nichts davon darf buchen."""
    for name, depot in (("leer", lambda: httpx.Response(200, json=[])), ("HTTP 502", lambda: "502")):
        b, e, o = gekauft()
        b.bei_get = lambda pfad, n: "502" if pfad.startswith("/equity/account/") else depot() if pfad in ("/equity/portfolio", "/equity/positions") else None
        for _ in range(5):
            assert tick(e) != "ok"
        assert im_journal(e) == 1.53 and not verkaufs_posts(b) and len(b.stops()) == 1 and not gesperrt(o), f"{name}: {journal(e)}"
        b.bei_get = lambda pfad, n: None
        assert tick(e) == "ok" and im_journal(e) == b.bestand(A) == 1.53, name
    b, e, o = gekauft()

    def druecken(pfad, n):
        if pfad.startswith("/equity/account/"):
            e._stop_event.set()                       # Kill-Switch, waehrend der Bot auf den Kontostand wartet
            return "502"
    b.bei_get, b.auto_stop = druecken, False
    b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
    tick(e)
    assert not verkaufs_posts(b) and im_journal(e) == 1.53, "ab jetzt verkauft nur noch der Kill-Switch"
    print("OK H3b: ohne Kontostand wird aus einem leeren Depot nichts geschlossen, nach dem Kill-Switch nichts mehr angefangen")


# ================================================================ H4) data/konto.json unlesbar
def test_h4_konto_datei_unlesbar():
    """Die Datei, an der der Bot ein anderes Konto erkennt, ist kaputt. Vorher legte er sie still neu an, also auch fuer das falsche Konto:
    Er haette dort nach dem alten Journal weitergehandelt."""
    def kaputt():
        for name in ("konto.json", "konto.json.bak") if auch_kopie else ("konto.json",):
            (o / name).write_text(inhalt, encoding="utf-8")

    for inhalt, auch_kopie in ((i, k) for i in ("{kaputt", "", "[]", '{"konto": null}') for k in (False, True)):
        b, e, o = gekauft()                           # dasselbe Konto: Im Depot liegt, was im Journal steht
        kaputt()
        e, _ = bot(b, o, wl=NUR_A)
        for _ in range(3):
            assert tick(e) == "ok"
        assert im_journal(e) == b.bestand(A) == 1.53 and len(b.stops()) == 1 and not meldung("anderes Konto"), (inhalt, MELDUNGEN)
        for name in ("konto.json", "konto.json.bak"):
            assert len(json.loads((o / name).read_text(encoding="utf-8"))["konto"]) == 16, (inhalt, name)

        kaputt()
        n = broker(T212MitBuch)                       # anderes Konto: Vom Journal liegt dort nichts, nur etwas von einem Menschen
        n.schluessel = "neu"
        n.von_hand_kaufen("BBB_US_EQ", 2.0)
        n.bei_get = lambda pfad, k: httpx.Response(200, json={"currencyCode": "EUR", "id": 4711}) if pfad == "/equity/account/info" else None
        x, _ = bot(n, o, wl=NUR_A)
        for _ in range(6):
            assert tick(x) == "ok"
        schleife(x)
        assert not n.posts and im_journal(x) == 1.53 and x.ruhe_grund == "anderes Konto als bisher", (inhalt, n.posts, x.ruhe_grund)
        assert len(meldung("anderes Konto als bisher")) == 1 and "data/konto.json löschen" in x.state.last_error, MELDUNGEN
        r = x.kill()
        assert r["closed_positions"] == [] and "anderen Konto" in r["errors"][0] and not n.posts, r
        (o / "konto.json").unlink()                   # der Mensch hat nachgesehen: Es ist doch dasselbe Konto
        n.bei_get = lambda pfad, k: None
        x, _ = bot(n, o, wl=NUR_A)
        tick(x)
        assert x.ruhe_grund != "anderes Konto als bisher", x.ruhe_grund

    b = broker(T212MitBuch); e, o = bot(b, wl=[])     # nichts offen: Dann ist es egal, der Bot faengt neu an
    (o / "konto.json").write_text("{kaputt", encoding="utf-8")
    assert tick(e) == "ok" and not meldung("anderes Konto") and len((o / "konto.json").read_text(encoding="utf-8")) > 20
    print("OK H4: konto.json unlesbar -> das Depot entscheidet, im Zweifel gilt es als anderes Konto")


# ================================================================ H5) Der Stop eines Menschen liegt auf den Stuecken des Bots
def test_h5_stop_eines_menschen_auf_stuecken_des_bots():
    """Wie H2, aber der Mensch haelt weniger eigene Stuecke, als sein Stop verkaufen wuerde. Der liegt also zum Teil auf denen des Bots, und
    ein zweiter passt nicht daneben. Vorher liess der Bot ihn liegen, weil ein Mensch ihn gesetzt hat. Danach waren seine Stuecke
    reserviert: Weder der Software-Stop noch der Kill-Switch konnten sie verkaufen."""
    for wie in ("Software-Stop", "Kill-Switch"):
        for eingetragen in (True, False):
            name = f"{wie}, eigene Stuecke {'eingetragen' if eingetragen else 'nicht eingetragen'}"
            b, e, o = gekauft(1.0, bestaetigt=eingetragen)
            b.auto_stop = False
            menge = im_journal(e)
            b.stops()[0].update(status="CANCELLED", _fertig=Uhr.mono)
            (o / "broker_stops.json").unlink()
            stop_vom_menschen(b, menge, 90.0)
            e, _ = bot(b, o, wl=NUR_A)
            for _ in range(4):
                tick(e)
            assert len(b.stops()) == 1 and e.broker_stops.record(A) and im_journal(e) == menge, (name, b.stops(), e.broker_stops.orders)
            if wie == "Kill-Switch":
                r = e.kill()
                assert A in str(r["closed_positions"]), (name, r)
            else:
                b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
                for _ in range(6):
                    tick(e)
            assert b.gehoert("bot") == 0 and b.bestand(A) == b.gehoert("mensch") == 1.0 and not b.stops(), (name, b.gehoert("bot"), b.bestand(A), b.stops())
            assert not journal(e), (name, journal(e))
    print("OK H5: Stop eines Menschen auf den Stuecken des Bots -> uebernommen, der Bot kann verkaufen")


# ================================================================ H6) Trading 212 nennt die Kontonummer nicht
def nummer_kommt(ab, nummer=1, code=502):
    """Die Kontonummer kommt erst beim ab-ten Abruf, vorher nur ein Fehler. Alles andere antwortet."""
    abrufe = []

    def antwort(pfad, n):
        if pfad != "/equity/account/info":
            return None
        abrufe.append(1)
        return httpx.Response(200, json={"currencyCode": "EUR", "id": nummer}) if len(abrufe) >= ab else httpx.Response(code, json={"code": "x"})
    return antwort


def test_h6_ohne_kontonummer_handelt_der_bot_nicht():
    """Neue Schluessel im selben Ordner data/ (erst Uebungskonto, dann echtes Geld), und ausgerechnet der erste Abruf der Kontonummer geht
    schief. Vorher galt dann im Zweifel „passt“: Eine einzige Stoerung reichte, und der Bot handelte im falschen Konto. Haelt dort ein Mensch
    denselben Titel, verkaufte der Bot dessen Stuecke."""
    for ab, code in ((2, 502), (3, 502), (5, 502), (10 ** 9, 403)):
        for titel in (A, "BBB_US_EQ"):
            b, e, o = gekauft()
            n = broker(T212MitBuch)
            n.schluessel = "neu"
            n.von_hand_kaufen(titel, 5.0)
            n.bei_get = nummer_kommt(ab, nummer=4711, code=code)
            x, _ = bot(n, o, wl=NUR_A)
            for i in range(12):
                tick(x)
                if i == 5:                            # im anderen Konto faellt der Kurs: Dort hat dieser Bot nichts zu verkaufen
                    n.kurs_setzen(A, 140.0)
            schleife(x)
            name = f"Nummer beim {ab}. Abruf, dort liegt {titel}"
            assert not n.posts and n.bestand(titel) == 5.0 and im_journal(x) == 1.53, (name, n.posts, journal(x))
            if ab > 1000:
                assert x.ruhe_grund == "Trading 212 nennt die Kontonummer nicht" and "keine Kontonummer" in x.state.last_error, (name, x.state.last_error)
                assert len(meldung("Kontonummer fehlt")) == 1, (name, MELDUNGEN)
            else:
                assert x.ruhe_grund == "anderes Konto als bisher" and not meldung("Kontonummer fehlt"), (name, x.ruhe_grund, MELDUNGEN)
    print("OK H6: Kontonummer fehlt -> der Bot handelt nicht, bis feststeht, dass es sein Konto ist")


def test_h6b_derselbe_schluessel_heisst_dasselbe_konto():
    """Nach einem Neustart mit demselben Schluessel braucht der Bot die Kontonummer nicht. Vorher ruhte er, bis sie kam, und der Kill-Switch
    wartete bis zu zwei Minuten auf sie. Bei einem neuen Schluessel fuer dasselbe Konto geht es weiter, sobald sie da ist."""
    for wie in ("Stop erreicht", "Kill-Switch"):
        b, e, o = gekauft()
        gefragt, nie = [], nummer_kommt(10 ** 9)
        b.bei_get = lambda pfad, n: gefragt.append((pfad, b.bestand(A) > 0)) or nie(pfad, n)
        e, _ = bot(b, o, wl=NUR_A)
        b.auto_stop = False
        if wie == "Kill-Switch":
            assert e.kill() == {"closed_positions": [A], "errors": []}, MELDUNGEN
        else:
            b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
            assert tick(e) == "ok"
        # Nach dem Verkauf fragt er beim Buchen noch nach der Kontowaehrung, das ist dieselbe Abfrage
        assert b.bestand(A) == 0 and not journal(e) and ("/equity/account/info", True) not in gefragt, (wie, b.bestand(A), journal(e), gefragt)

    b, e, o = gekauft()
    b.schluessel, b.bei_get = "neu", nummer_kommt(4)  # ein Abruf je Durchlauf
    e, _ = bot(b, o, wl=NUR_A)
    b.auto_stop = False
    b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
    ruhe = []
    for _ in range(8):
        assert tick(e) == "ok"
        ruhe.append(e.ruhe_grund)
    assert ruhe[0] == "Trading 212 nennt die Kontonummer nicht" and ruhe[-1] != ruhe[0], ruhe
    assert b.bestand(A) == 0 and not journal(e) and len(verkaufs_posts(b)) == 1 and not meldung("Kontonummer"), (b.bestand(A), journal(e), MELDUNGEN)
    b.bei_get = nummer_kommt(10 ** 9)                 # ab jetzt kennt er auch den neuen Schluessel
    e, _ = bot(b, o, wl=NUR_A)
    assert tick(e) == "ok" and e.ruhe_grund != "Trading 212 nennt die Kontonummer nicht", e.ruhe_grund
    print("OK H6b: derselbe Schluessel -> weiter ohne Kontonummer, ein neuer fuer dasselbe Konto -> weiter, sobald sie da ist")


# ================================================================ H7) Der Kill-Switch laeuft noch, oder das Programm endet mittendrin
def test_h7_kill_switch_sagt_dass_er_laeuft():
    """Nach dem Druecken stand im Dashboard sofort „gestoppt“, auch wenn der Bot noch ein, zwei Minuten verkaufte. Wer das Programm dann
    beendete, liess Stuecke im Depot liegen. Jetzt steht dort, dass er laeuft, und danach das Ergebnis, auch nach einem Programmfehler."""
    b, e, o = gekauft()
    waehrend = []
    b.bei_post = lambda x: waehrend.append(e.state.last_error)
    r = e.kill()
    assert waehrend == [be.KILL_LAEUFT] and not r["errors"] and e.state.last_error is None and b.bestand(A) == 0, (waehrend, r, e.state.last_error)

    b, e, o = gekauft()
    def kaputt(*a, **k):
        raise ValueError("unerwartet")
    e._liquidate_positions = kaputt
    r = e.kill()
    assert not r["closed_positions"] and "abgebrochen (ValueError: unerwartet)" in r["errors"][0], r
    assert "abgebrochen" in e.state.last_error and "läuft" not in e.state.last_error and "abgebrochen" in meldung("KILL-SWITCH")[0], (e.state.last_error, MELDUNGEN)
    assert e._order_lock.acquire(timeout=1) and e._schalter_lock.acquire(timeout=1), "die Sperren muessen wieder frei sein"
    print("OK H7: waehrend des Notverkaufs steht das da, danach das Ergebnis")


def im_kill_switch_beendet():
    """Der Bot kauft gerade, da kommt der Kill-Switch, und dann endet das Programm. Rueckgabe: (Broker, Ordner). Die Stuecke liegen im Depot,
    im Journal steht davon nichts."""
    b = broker(T212MitBuch)
    e, o = bot(b, wl=NUR_A)
    b.fuellplan = lambda x: [(150.0, abs(x["quantity"]))]
    b.bei_post = lambda x: e._stop_event.set()        # genau jetzt drueckt jemand den Kill-Switch
    b.hist_verzug = 600.0
    b.bei_delete = lambda x, n: "502"                 # das Storno klappt nicht
    tick(e)
    assert gesperrt(o) and not journal(e), (MELDUNGEN, journal(e))
    ende = Uhr.mono + 4.0

    def aus(pfad, n):
        if Uhr.mono > ende:
            raise Absturz()
    b.bei_get = aus
    try:
        e.kill()
        raise SystemExit("das Programm haette enden sollen")
    except Absturz:
        pass
    b.bei_get = lambda pfad, n: None
    Uhr.vor(300)
    assert b.gehoert("bot") == b.bestand(A) > 0
    MELDUNGEN.clear()
    return b, o


def test_h7b_programm_endet_waehrend_der_kill_switch_sucht():
    """Das Programm endet mitten im Kill-Switch. Nach dem Neustart bleibt der Bot aus, wie nach jedem Kill-Switch. Vorher stand in der Meldung
    nichts von dem Kauf davor: Die Stuecke lagen im Depot, und niemand wusste davon."""
    b, o = im_kill_switch_beendet()
    e, _ = bot(b, o, wl=NUR_A)
    starten(e, auto=True)
    text = meldung("bleibt nach dem Neustart aus")
    assert not e.is_running() and len(text) == 1 and f"noch unterwegs: {A}: Kauf noch ungeklärt" in text[0] and "noch unterwegs" in e.state.last_error, (text, e.state.last_error)
    starten(e)                                        # der Mensch startet ihn: Sobald die Historie den Kauf zeigt, bekommt er seinen Stop
    for _ in range(10):
        tick(e)
    assert im_journal(e) == b.bestand(A) > 0 and len(b.stops()) == 1, (journal(e), b.stops())

    b, e, o = gekauft()                               # nichts unterwegs: Dann steht auch nichts davon da
    b.bei_delete = lambda x, n: None
    e.kill()
    MELDUNGEN.clear()
    e, _ = bot(b, o, wl=NUR_A)
    starten(e, auto=True)
    assert "unterwegs" not in meldung("bleibt nach dem Neustart aus")[0], MELDUNGEN
    print("OK H7b: Programm endet mitten im Kill-Switch -> die Meldung nach dem Neustart nennt den offenen Kauf")


# ================================================================ H8) Zwei Threads schreiben dieselbe Datei
def test_h8_zwei_threads_schreiben_dieselbe_datei():
    """Bot-Thread und Kill-Switch speichern gleichzeitig. Beide schrieben in dieselbe Zwischendatei (.tmp). Wer sie zuerst umbenannte, nahm sie
    dem anderen weg, und dessen Speichern brach mit FileNotFoundError ab."""
    datei, fehler = pathlib.Path(tempfile.mkdtemp()) / "stand.json", []

    def schreiben(wer):
        for i in range(150):
            try:
                state_file.schreiben(datei, {"wer": wer, "nr": i, "text": "x" * 2000})
            except Exception as exc:
                fehler.append(f"{type(exc).__name__}: {exc}")
    beide = [threading.Thread(target=schreiben, args=(name,)) for name in ("Bot", "Kill-Switch")]
    for t in beide:
        t.start()
    for t in beide:
        t.join()
    assert not fehler, f"{len(fehler)} von 300 Mal gescheitert, z. B. {fehler[0]}"
    assert state_file.lesen(datei)[0] == state_file.OK and state_file.lesen(state_file.sicherung(datei))[0] == state_file.OK
    print("OK H8: zwei Threads schreiben dieselbe Datei -> keiner nimmt dem anderen die Zwischendatei weg")


# ================================================================ H9) Nur die Liste der offenen Orders faellt aus
def test_h9_liste_der_offenen_orders_faellt_aus():
    """Der Stop im Markt hat verkauft, und die Historie zeigt es, nur die Liste der offenen Orders ist gestoert. Vorher sah der Bot dann gar
    nicht erst in die Historie. Haelt ein Mensch Stuecke desselben Titels, verkaufte er die gleiche Menge noch einmal, auf dessen Kosten: der
    Kill-Switch nach 15 Sekunden, der Software-Stop nach zehn Minuten (Zufallstest 3000858)."""
    def ohne_liste(pfad, n):
        return "502" if pfad == "/equity/orders" else None
    for wer in ("Kill-Switch", "Software-Stop"):
        for bestaetigt in (True, False):
            b, e, o = gekauft(40.0, bestaetigt)
            kurs = round(b.stops()[0]["stopPrice"] - 0.05, 2)
            b.bei_get = ohne_liste
            stop_faellt(b)
            if wer == "Kill-Switch":
                assert e.kill() == {"closed_positions": [A], "errors": []}, (bestaetigt, MELDUNGEN)
            else:
                for _ in range(14):
                    tick(e)
            z = letzter_trade(e)
            assert b.bestand(A) == 40.0 and not verkaufs_posts(b), f"{wer}, bestaetigt {bestaetigt}: {40.0 - b.bestand(A):g} Stueck des Menschen verkauft"
            assert not journal(e) and (z["exit_price"], z["exit_price_source"]) == (kurs, "broker"), f"{wer}, bestaetigt {bestaetigt}: {z}"

    b, e, o = gekauft(40.0, False)                    # der Stop ist nur geloescht, nicht ausgeloest: Dann wird sofort verkauft, ohne zu warten
    b.auto_stop = False
    b.stops()[0].update(status="CANCELLED", _fertig=Uhr.mono)
    b.bei_get = ohne_liste
    b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
    tick(e)
    assert b.gehoert("bot") == 0 and b.bestand(A) == 40.0 and len(verkaufs_posts(b)) == 1 and not journal(e), (b.bestand(A), MELDUNGEN)

    b, e, o = gekauft()                               # gar kein Hinweis auf einen Verkauf: Der Notverkauf fragt nicht noch mehr ab
    gefragt = []
    b.bei_get = lambda pfad, n: gefragt.append((pfad, len(verkaufs_posts(b)))) or ohne_liste(pfad, n)
    r = e.kill()
    assert b.bestand(A) == 0 and len(verkaufs_posts(b)) == 1 and A in r["closed_positions"] and not r["errors"], r
    assert ("/equity/history/orders", 0) not in gefragt, f"vor dem Verkauf: {[pfad for pfad, verkauft in gefragt if not verkauft]}"
    print("OK H9: Liste der offenen Orders faellt aus -> die Historie zaehlt trotzdem, kein zweiter Verkauf")


def test_h9b_kill_gleich_nach_dem_stop_neben_einem_menschen():
    """Der Kurs faellt, der Stop loest aus, und jemand drueckt den Kill-Switch. Ein Mensch haelt eigene Stuecke im selben Titel. Die Historie
    antwortet, zeigt den Stop aber noch nicht, das Depot evtl. auch nicht. Vorher verkaufte der Kill-Switch nach 15 Sekunden die gleiche
    Menge noch einmal, auf Kosten des Menschen, und schrieb nur dazu, dass es zu viel sein kann."""
    for bestaetigt in (True, False):
        for depot_spaet in (0.0, 40.0):
            for depot_tot in (False, True):
                b, e, o = gekauft(40.0, bestaetigt)
                b.hist_verzug, b.verzug = 200.0, depot_spaet
                stop_faellt(b)
                kurs, wo = b.kurs[A], f"bestaetigt {bestaetigt}, Depot {depot_spaet:g} s spaeter, tot {depot_tot}"
                b.bei_get = lambda pfad, n: "502" if depot_tot and pfad in ("/equity/portfolio", "/equity/positions") else None
                r = e.kill()
                assert b.bestand(A) == 40.0 and not verkaufs_posts(b), f"{wo}: {40.0 - b.bestand(A):g} Stueck des Menschen verkauft, {r}"
                soll = "das Depot ist nicht abrufbar" if depot_tot else "Der Stop im Markt hat wohl gerade verkauft"      # nur sagen, was er weiss
                assert soll in r["errors"][0] and not r["closed_positions"], (wo, r)
                b.bei_get = lambda pfad, n: None
                Uhr.vor(200)
                e._stop_event.clear()                  # wieder gestartet: Jetzt zeigt die Historie den Verkauf
                for _ in range(3):
                    tick(e)
                z = letzter_trade(e)
                assert not journal(e) and (z["exit_price"], z["exit_price_source"]) == (kurs, "broker") and b.bestand(A) == 40.0, (wo, z)
    print("OK H9b: Kill-Switch gleich nach dem Stop, ein Mensch haelt denselben Titel -> kein zweiter Verkauf")


# ================================================================ H10) Kein neuer Stop, solange offen ist, was ein Mensch verkauft hat
def test_h10_kein_neuer_stop_auf_den_stuecken_eines_menschen():
    """Ein Mensch verkauft Stuecke des Bots in der App (dessen Stop muss dafuer weg), kauft gleich danach eigene im selben Titel und traegt
    sie ein. In der ersten Minute wartet der Bot, ob die Historie schon alles zeigt. Vorher setzte er in dieser Minute einen neuen Stop ueber
    die alte Menge. Der lag auf den Stuecken des Menschen, und fiel der Kurs genau dann, waren sie weg (Zufallstest 5000875)."""
    for teil in (1.0, 0.5):                           # er verkauft alle Stuecke des Bots oder die Haelfte
        for faellt in (False, True):                  # der Kurs faellt in dieser Minute unter den Stop
            b, e, o = gekauft()
            weg, stop = round(b.gehoert("bot") * teil, 2), journal(e)[0]["stop_loss"]
            rest, wo = round(b.gehoert("bot") - weg, 2), f"verkauft {teil:.0%}, Kurs faellt {faellt}"
            b.von_hand_verkaufen(A, weg)
            b.von_hand_kaufen(A, 40.0)
            eigene(o, {A: 40.0})
            tick(e, 5.0)
            assert not b.stops(), f"{wo}: neuer Stop ueber {b.stops()[0]['quantity']:g} Stueck, dem Bot gehoeren noch {rest:g}"
            if faellt:
                b.kurs_setzen(A, round(stop - 0.5, 2))
            for _ in range(5):
                tick(e)
            assert b.bestand(A) == 40.0 + (0 if faellt else rest), f"{wo}: im Depot {b.bestand(A):g} Stueck, 40 gehoeren dem Menschen"
            assert im_journal(e) == (0 if faellt else rest), f"{wo}: {journal(e)}"
            assert [abs(x["quantity"]) for x in b.stops()] == ([rest] if rest and not faellt else []), f"{wo}: {b.stops()}"
            assert meldung("von Hand verkauft") and not gesperrt(o), (wo, MELDUNGEN)
    print("OK H10: von Hand verkauft und gleich wieder eigene gekauft -> kein Stop des Bots auf Stuecken des Menschen")


# ================================================================ H11) Kill-Switch, und niemand weiss, ob es das richtige Konto ist
def test_h11_kill_switch_mit_neuem_schluessel_ohne_kontonummer():
    """Neuer Schluessel im alten Ordner data/, und Trading 212 nennt die Kontonummer nicht. Vorher galt fuer den Kill-Switch trotzdem das alte
    Journal: War zu einem Trade kein Stop notiert, verkaufte er im anderen Konto Stuecke eines Menschen und antwortete ohne Fehler. Jetzt
    verkauft er nichts und sagt es."""
    for stop_notiert, durchlaeufe in ((True, 0), (True, 6), (False, 0), (False, 6)):
        b, e, o = gekauft()
        if not stop_notiert:
            (o / "broker_stops.json").unlink()
        n = broker(T212MitBuch)
        n.schluessel, n.bei_get = "neu", nummer_kommt(10 ** 9, nummer=4711)
        n.von_hand_kaufen(A, 5.0)
        x, _ = bot(n, o, wl=NUR_A)
        for _ in range(durchlaeufe):
            tick(x)
        r = x.kill()
        assert not n.posts and n.bestand(A) == 5.0 and im_journal(x) == 1.53, (stop_notiert, durchlaeufe, n.posts, r)
        assert r["closed_positions"] == [] and len(r["errors"]) == 1 and all(x in r["errors"][0] for x in ("keine Kontonummer", "nichts verkauft", A)), r
        assert "nichts verkauft" in x.state.last_error and "nichts verkauft" in meldung("KILL-SWITCH")[0], (x.state.last_error, MELDUNGEN)
        r = x.kill(liquidate_all=True)                # ausdruecklich alles, was in diesem Konto liegt: Dafuer braucht er das Journal nicht
        Uhr.vor(5)
        assert n.bestand(A) == 0 and im_journal(x) == 1.53, (stop_notiert, durchlaeufe, r)

    b, e, o = gekauft()                               # neuer Schluessel fuer dasselbe Konto: Beim zweiten Druck ist die Nummer da
    b.schluessel, b.bei_get = "neu", nummer_kommt(2)
    e, _ = bot(b, o, wl=NUR_A)
    r = e.kill()
    assert not verkaufs_posts(b) and len(b.stops()) == 1 and "noch einmal drücken" in r["errors"][0], (b.posts, r)
    assert e.kill() == {"closed_positions": [A], "errors": []} and b.bestand(A) == 0 and not journal(e), MELDUNGEN
    print("OK H11: Kill-Switch mit neuem Schluessel, die Kontonummer fehlt -> er verkauft nichts und sagt es")


# ================================================================ H12) Der Bot wartet auf die Kontonummer, und ein Trade hat keinen Stop
def test_h12_meldung_nennt_trades_ohne_stop():
    """Das Programm endete zwischen dem Storno des Stops und dem Verkauf, danach kam ein neuer Schluessel. Solange die Kontonummer fehlt, handelt
    der Bot nicht. In der Meldung stand nur, der Stop im Markt schuetze die offenen Trades. Dieser hat aber keinen."""
    for stop in (False, True):
        b, e, o = gekauft()
        if not stop:
            b.stops()[0].update(status="CANCELLED", _fertig=Uhr.mono)
            (o / "broker_stops.json").unlink()
        b.schluessel, b.bei_get = "neu", nummer_kommt(10 ** 9)
        e, _ = bot(b, o, wl=NUR_A)
        for _ in range(6):
            tick(e)
        schleife(e)
        for text in (meldung("Kontonummer fehlt")[0], e.state.last_error):
            assert (f"Keinen Stop im Markt hat {A}" in text) != stop, (stop, text)
    print("OK H12: der Bot wartet auf die Kontonummer -> die Meldung nennt Trades ohne Stop im Markt")


# ================================================================ H13) auto_start=false, und beim Programmende war noch etwas offen
def programmstart(e, **wie):
    """Startet das Programm mit dem echten Code aus app/main.py, auto_start steht auf false. e = None: Es gibt noch keinen Bot."""
    import app.main as m
    env, schluessel = m.env_settings, wie.get("schluessel", "test")
    merk = m._engine, m._client, m.load_settings, m.notify, env.t212_api_key, env.t212_api_secret
    m._engine, m._client, m.load_settings, m.notify = e, None, lambda: {**SET, "auto_start": False}, be.notify
    env.t212_api_key = env.t212_api_secret = schluessel
    m.state.update(last_error=None)
    MELDUNGEN.clear()
    try:
        m._auto_start_if_configured()
        return m._engine, m.state.last_error
    finally:
        m._engine, m._client, m.load_settings, m.notify, env.t212_api_key, env.t212_api_secret = merk


def test_h13_ohne_auto_start_faellt_nichts_unter_den_tisch():
    """auto_start steht auf false (so ist es auf dem Server): Nach einem Neustart bleibt der Bot aus. War beim Programmende noch etwas offen, erfuhr
    das vorher niemand, und das Fehlerfeld im Dashboard war leer."""
    b, o = im_kill_switch_beendet()
    e, _ = bot(b, o, wl=NUR_A)
    programmstart(e)
    text = meldung("bleibt nach dem Neustart aus")
    assert not e.is_running() and len(text) == 1 and "Kill-Switch gedrückt" in text[0] and f"noch unterwegs: {A}: Kauf noch ungeklärt" in text[0], MELDUNGEN
    assert "noch unterwegs" in e.state.last_error, e.state.last_error

    b, e, o = gekauft()                               # kein Kill-Switch, nur ein offener Trade: Den verwaltet jetzt niemand
    e, _ = bot(b, o, wl=NUR_A)
    programmstart(e)
    text = meldung("bleibt nach dem Neustart aus")
    assert not e.is_running() and len(text) == 1 and "auto_start steht auf false" in text[0] and f"noch offen: {A}" in text[0], MELDUNGEN

    e.kill()                                          # alles verkauft: Dann ist es, wie es sein soll, und keine Meldung wert
    e, _ = bot(b, o, wl=NUR_A)
    programmstart(e)
    assert not MELDUNGEN and e.state.last_error is None, (MELDUNGEN, e.state.last_error)
    assert programmstart(None, schluessel="") == (None, None) and not MELDUNGEN, "ohne Schluessel in der .env startet das Dashboard wie bisher"
    print("OK H13: auto_start=false -> nach dem Programmstart steht da, was noch offen ist")


# ================================================================ H14) Zwei Threads brauchen zugleich zum ersten Mal den ETF-Modus
def test_h14_nur_ein_verwalter_fuer_den_etf_modus():
    """Kurz nach dem Programmstart fragen der Bot-Thread und der Kill-Switch (oder das Dashboard) zum ersten Mal nach dem Verwalter des ETF-Modus.
    Vorher legte jeder seinen eigenen an. Einer davon wusste dann nichts von der Order, die der andere gesendet hatte."""
    from app.etf_modus import EtfModus
    e, _ = bot(broker(), wl=NUR_A)
    raus, echt = [], EtfModus.__init__

    def langsam(self, engine):
        echt(self, engine)
        threading.Event().wait(0.05)
    EtfModus.__init__ = langsam
    try:
        faeden = [threading.Thread(target=lambda: raus.append(e._etf_modus())) for _ in range(4)]
        for f in faeden:
            f.start()
        for f in faeden:
            f.join(10)
    finally:
        EtfModus.__init__ = echt
    assert len(raus) == 4 and all(x is e._etf_modus() for x in raus), f"{len({id(x) for x in raus})} verschiedene Verwalter"
    print("OK H14: zwei Threads fragen zugleich nach dem ETF-Modus -> es gibt nur einen Verwalter")


# ================================================================ H15) Von Hand verkauft, und die Historie zeigt es erst spaeter
def von_hand_verkauft(art, teil, durchlaeufe, pause, hinkt=0.0):
    """Ein Mensch storniert in der App den Stop des Bots, verkauft dessen Stuecke (alle oder die Haelfte) und haelt danach 40 eigene:
    "alt" = er hatte sie laengst eingetragen und speichert die Datei danach unveraendert neu (so steht es in betrieb.md),
    "neu" = er kauft sie gleich danach und traegt sie ein, "nie" = er kauft sie gleich danach und traegt nichts ein.
    Das Storno steht sofort in der Historie, Kauf und Verkauf erst nach `hinkt` Sekunden. Rueckgabe: b, e, Stop im Journal."""
    b, e, o = gekauft()
    if art == "alt":
        b.von_hand_kaufen(A, 40.0)
        eigene(o, {A: 40.0})
    for _ in range(durchlaeufe):
        tick(e)
    Uhr.vor(pause)
    b.hist_verzug, seine, stop = hinkt, b.stops(), journal(e)[0]["stop_loss"]
    b.von_hand_verkaufen(A, round(im_journal(e) * teil, 2))
    for x in seine:
        x.pop("_fertig", None)
    if art != "alt":
        b.von_hand_kaufen(A, 40.0)
    if art != "nie":
        eigene(o, {A: 40.0})
    return b, e, stop


def test_h15_von_hand_verkauft_und_die_historie_hinkt():
    """Der Stop des Bots ist weg, seine Stuecke sind verkauft, aber die Order-Historie zeigt noch keinen Beleg. Vorher setzte der Bot dann einen
    neuen Stop ueber die alte Menge, wenn er gerade nachsah, ob seiner noch liegt (alle fuenf Minuten). Fiel der Kurs, waren Stuecke des
    Menschen weg (Zufallstest 1871416)."""
    for art, hinkt in (("alt", 120.0), ("alt", 300.0), ("neu", 120.0), ("nie", 120.0)):
        for teil in (1.0, 0.5):
            for durchlaeufe in (3, 4, 5):
                for pause in (5.0, 45.0):
                    b, e, stop = von_hand_verkauft(art, teil, durchlaeufe, pause, hinkt)
                    Uhr.wecker.append((Uhr.mono + 90.0, lambda: b.kurs_setzen(A, round(stop - 0.5, 2))))
                    Uhr.vor(60.0 - pause)
                    for _ in range(9):
                        tick(e)
                    wo = f"{art}, {teil:.0%} verkauft, Historie {hinkt:g} s spaeter, {durchlaeufe} Durchlaeufe, Pause {pause:g}"
                    assert b.bestand(A) == 40.0, f"{wo}: im Depot {b.bestand(A):g} Stueck, 40 gehoeren dem Menschen"
                    assert not journal(e) and not b.stops(), f"{wo}: {journal(e)} {b.stops()}"
    print("OK H15: von Hand verkauft, die Historie zeigt es Minuten spaeter -> kein neuer Stop auf Stuecken des Menschen")


def test_h15b_software_stop_waehrend_die_historie_ausfaellt():
    """Er hat die Haelfte der Stuecke des Bots verkauft und haelt 40 eigene. Der Bot hat das gesehen, der Beleg war aber noch unsicher. Dann antwortet
    die Order-Historie 25 Minuten lang nicht, und der Kurs faellt unter den Stop. Vorher verkaufte der Bot die volle Menge."""
    for faellt in (90.0, 900.0):
        for durchlaeufe in (4, 5, 6):
            b, e, stop = von_hand_verkauft("neu", 0.5, durchlaeufe, 5.0)
            Uhr.wecker.append((Uhr.mono + faellt, lambda: b.kurs_setzen(A, round(stop - 0.5, 2))))
            Uhr.vor(55.0)
            tick(e)
            bis = Uhr.mono + 1500.0
            b.bei_get = lambda pfad, n: "502" if pfad == "/equity/history/orders" and Uhr.mono < bis else None
            for _ in range(40):
                tick(e)
            wo = f"Kurs faellt nach {faellt:g} s, {durchlaeufe} Durchlaeufe"
            assert b.bestand(A) == 40.0 and not journal(e), f"{wo}: im Depot {b.bestand(A):g}, 40 gehoeren dem Menschen, {journal(e)}"
    print("OK H15b: Beleg noch unsicher, dann faellt die Historie aus -> der Bot verkauft nur, was sicher seins ist")


def test_h15c_fehlt_nur_die_zahl_in_der_datei_kommt_der_stop_wieder():
    """Gegenprobe: Der Mensch hat eigene Stuecke verkauft und die Datei nicht berichtigt. Der Stop des Bots liegt noch, dann bleibt er auch liegen.
    Hat ihn jemand storniert, wartet der Bot zehn Durchlaeufe auf einen Beleg. Danach setzt er ihn wieder."""
    for storniert in (False, True):
        b, e, o = gekauft()
        b.von_hand_kaufen(A, 40.0)
        eigene(o, {A: 40.0})
        for _ in range(3):
            tick(e)
        b.von_hand_verkaufen(A, 5.0, stops_weg=storniert)
        da = []
        for _ in range(25):
            tick(e)
            da.append(len(b.stops()))
        assert b.bestand(A) == 36.53 and im_journal(e) == 1.53, (storniert, b.bestand(A), journal(e))
        assert da[-1] == 1 and abs(b.stops()[0]["quantity"]) == 1.53 and (min(da) == (0 if storniert else 1)), (storniert, da)
        assert meldung("Hast du eigene verkauft?"), (storniert, MELDUNGEN)
    print("OK H15c: nur die Zahl in eigene_bestaende.json ist alt -> nach zehn Durchlaeufen liegt der Stop wieder")


# ================================================================ H16) Kill-Switch gleich nach dem Stop, und die Historie zeigt ihn gerade eben
def test_h16_kill_waehrend_der_stop_in_der_historie_auftaucht():
    """Der Stop hat ausgeloest, ein Mensch haelt eigene Stuecke im selben Titel, das Depot hinkt nach. Der Kill-Switch wartet 15 Sekunden auf die
    Historie. Tauchte der Stop erst beim letzten Blick darin auf, hiess das vorher „geklaert“, und er verkaufte dieselbe Menge noch einmal
    (Zufallstest 1870822)."""
    for zehntel in range(140, 260, 4):
        b, e, o = gekauft(45.0)
        b.hist_verzug, b.verzug = zehntel / 10, 30.0
        stop_faellt(b)
        Uhr.vor(2.0)
        r = e.kill()
        assert b.bestand(A) == 45.0 and not verkaufs_posts(b), f"Historie nach {zehntel / 10:g} s: {45.0 - b.bestand(A):g} Stueck des Menschen verkauft, {r}"
        Uhr.vor(200)
        e._stop_event.clear()
        for _ in range(3):
            tick(e)
        assert not journal(e) and b.bestand(A) == 45.0, (zehntel, journal(e))
    print("OK H16: der Stop taucht waehrend des Kill-Switch in der Historie auf -> er zaehlt als verkauft")


# ================================================================ H17) data/konto.json laesst sich kurz nicht lesen
@contextlib.contextmanager
def konto_gesperrt(mal=10 ** 9, auch_kopie=False):
    """Virenscanner, Backup oder Editor halten data/konto.json offen: Die naechsten `mal` Male laesst sie sich nicht lesen."""
    echt, uebrig = state_file.lesen, [mal]

    def lesen(pfad):
        name = pathlib.Path(pfad).name
        if name == "konto.json" and uebrig[0] > 0 or auch_kopie and name == "konto.json.bak":
            uebrig[0] -= name == "konto.json"
            return state_file.KAPUTT, {}
        return echt(pfad)
    state_file.lesen = lesen
    try:
        yield
    finally:
        state_file.lesen = echt


def test_h17_gesperrte_konto_datei_hebt_den_schutz_nicht_auf():
    """Neue Schluessel, derselbe Ordner data/: Der Bot hat das andere Konto erkannt und ruht. Dann laesst sich konto.json einen Moment nicht lesen.
    Vorher galt sie als kaputt, und das Depot entschied. Weil dort ein Mensch denselben Titel haelt, schien alles zu passen: Der Bot schrieb die
    Datei fuer das falsche Konto neu und verkaufte die Stuecke des Menschen."""
    for wer in ("Durchlauf", "nur der erste Blick", "Kill-Switch", "Neustart", "Neustart, Datei kaputt"):
        b, e, o = gekauft()
        davor = (o / "konto.json").read_text(encoding="utf-8")
        n = broker(T212MitBuch)
        n.schluessel, n.bei_get = "neu", nummer_kommt(1, nummer=4711)
        n.von_hand_kaufen(A, 5.0)
        x, _ = bot(n, o, wl=NUR_A)
        if not wer.startswith("Neustart"):
            for _ in range(3):
                tick(x)
            assert x.ruhe_grund == "anderes Konto als bisher", x.ruhe_grund
        if wer == "Neustart, Datei kaputt":
            (o / "konto.json").write_text("{kaputt", encoding="utf-8")
        with konto_gesperrt(1 if wer == "nur der erste Blick" else 0 if "kaputt" in wer else 10 ** 9):
            if wer == "Kill-Switch":
                r = x.kill()
                assert not r["closed_positions"] and "anderen Konto" in r["errors"][0], (wer, r)
            else:
                tick(x)
        n.kurs_setzen(A, 140.0)                       # hier wuerde der Bot nach seinem Journal verkaufen
        x._stop_event.clear()
        for _ in range(4):
            tick(x)
        assert not n.posts and n.bestand(A) == 5.0 and im_journal(x) == 1.53, (wer, n.posts, journal(x))
        assert x.ruhe_grund == "anderes Konto als bisher", (wer, x.ruhe_grund)
        if "kaputt" not in wer:
            assert (o / "konto.json").read_text(encoding="utf-8") == davor, (wer, "die Datei gehoert weiter zum alten Konto")
    print("OK H17: konto.json kurz nicht lesbar -> es gilt, was zuletzt darin stand")


def test_h17b_ohne_datei_und_ohne_nummer_wartet_der_bot():
    """Die Datei und ihre Kopie sind kaputt, und Trading 212 nennt keine Kontonummer. Dann weiss niemand, wessen Konto das ist: Der Bot wartet, bis die
    Nummer kommt. Der Kill-Switch verkauft trotzdem, wenn das Depot zum Journal passt oder nicht abrufbar ist."""
    for wer in ("Durchlauf", "Kill-Switch", "Kill-Switch, Depot 502", "Kill-Switch, Depot leer", "Kill-Switch, Journal gesperrt"):
        b, e, o = gekauft()
        for name in ("konto.json", "konto.json.bak"):
            (o / name).write_text("{kaputt", encoding="utf-8")
        nummer, einmal = nummer_kommt(6), [1]

        def stoeren(pfad, k):
            if pfad == "/equity/portfolio" and "Depot" in wer and einmal:
                einmal.clear()
                return "502" if "502" in wer else httpx.Response(200, json=[])
            return nummer(pfad, k)
        b.bei_get, b.auto_stop = stoeren, False
        e, _ = bot(b, o, wl=NUR_A)
        if wer == "Durchlauf":
            b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
            tick(e)
            assert e.ruhe_grund == "Trading 212 nennt die Kontonummer nicht" and b.bestand(A) == 1.53, (e.ruhe_grund, b.bestand(A))
            for _ in range(8):
                tick(e)
            assert b.bestand(A) == 0 and not journal(e), (b.bestand(A), journal(e))
            continue
        if "Journal" in wer:
            e.journal.get_all_open_trades = lambda: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked"))
        r = e.kill()
        assert b.bestand(A) == 0 and len(verkaufs_posts(b)) == 1, (wer, b.bestand(A), r)
        assert "abgebrochen" not in str(r["errors"]), (wer, r)
    print("OK H17b: konto.json kaputt und keine Kontonummer -> der Bot wartet, der Kill-Switch verkauft")


def test_h17c_konto_datei_von_vor_pr_35():
    """Bis PR #30 stand in konto.json nur das Konto, kein Schluessel. Nach dem Update ist nicht belegt, dass jemand den Schluessel gewechselt hat.
    Nennt Trading 212 dann keine Kontonummer, verkaufte der Kill-Switch vorher nichts, obwohl alles beim Alten war."""
    for wer in ("Kill-Switch", "Durchlauf"):
        b, e, o = gekauft()
        inhalt = json.loads((o / "konto.json").read_text(encoding="utf-8"))
        inhalt.pop("schluessel")
        (o / "konto.json").write_text(json.dumps(inhalt), encoding="utf-8")
        b.bei_get = nummer_kommt(10 ** 9)
        e, _ = bot(b, o, wl=NUR_A)
        if wer == "Kill-Switch":
            assert e.kill() == {"closed_positions": [A], "errors": []} and b.bestand(A) == 0, MELDUNGEN
        else:
            tick(e)
            assert e.ruhe_grund == "Trading 212 nennt die Kontonummer nicht", e.ruhe_grund
            b.bei_get = lambda pfad, n: None
            tick(e)
            assert e.ruhe_grund != "Trading 212 nennt die Kontonummer nicht", e.ruhe_grund
            assert json.loads((o / "konto.json").read_text(encoding="utf-8"))["schluessel"] == b.client().schluessel
    print("OK H17c: konto.json ohne Schluessel -> der Kill-Switch verkauft, der Bot wartet auf die Nummer")


def test_h18_alles_verkaufen_ohne_kontonummer_sagt_die_wahrheit():
    """„Alles im Depot verkaufen“ geht auch ohne Kontonummer. In der Antwort stand dann trotzdem, er habe nichts verkauft."""
    b, e, o = gekauft()
    b.schluessel, b.bei_get = "neu", nummer_kommt(10 ** 9)
    e, _ = bot(b, o, wl=NUR_A)
    r = e.kill(liquidate_all=True)
    Uhr.vor(5)
    assert b.bestand(A) == 0 and "nichts verkauft" not in str(r["errors"]) and "alles verkauft" in r["errors"][0], r
    print("OK H18: alles verkaufen ohne Kontonummer -> die Antwort stimmt")


def test_h18b_alles_verkaufen_und_verkauft_ist_nichts():
    """Wie H18, aber das Depot antwortet nicht, kommt leer an, oder Trading 212 lehnt den Verkauf ab. Die Antwort behauptete auch dann, er habe
    alles verkauft, denn sie stand schon vor dem Verkauf fest."""
    for wer in ("Depot 502", "Depot einmal leer", "Broker lehnt ab", "Broker lehnt einen von zwei ab"):
        b, e, o = gekauft()
        if "zwei" in wer:
            b.von_hand_kaufen(B, 2.0)
        b.schluessel, nummer = "neu", nummer_kommt(10 ** 9)

        def stoeren(pfad, n):
            if pfad == "/equity/portfolio" and wer.startswith("Depot"):
                return "502" if "502" in wer else httpx.Response(200, json=[])
            return nummer(pfad, n)
        b.bei_get = stoeren
        if "lehnt" in wer:
            b.bei_post = lambda x: "abgelehnt" if x["ticker"] == A else None
        e, _ = bot(b, o, wl=NUR_A)
        r = e.kill(liquidate_all=True)
        Uhr.vor(5)
        if "zwei" in wer:
            assert b.bestand(A) == 1.53 and b.bestand(B) == 0 and f"nur einen Teil verkauft, was im Depot lag: {B}" in r["errors"][0], r
            continue
        assert b.bestand(A) == 1.53 and not r["closed_positions"], (wer, r)
        assert "alles verkauft" not in str(r["errors"]) and "Verkauft ist nichts" in r["errors"][0], (wer, r)
    print("OK H18b: alles verkaufen, aber es ging nichts raus -> die Antwort sagt das")


def test_h18c_dashboard_verspricht_keinen_kill_switch_der_nichts_tut():
    """Ohne Kontonummer stand im Dashboard immer, auch der Kill-Switch verkaufe nichts. Sind konto.json und ihre Kopie kaputt, verkauft er aber doch,
    wenn das Depot zum Journal passt (siehe H17b)."""
    for kaputt in (True, False):
        b, e, o = gekauft()
        if kaputt:
            for name in ("konto.json", "konto.json.bak"):
                (o / name).write_text("{kaputt", encoding="utf-8")
        else:
            b.schluessel = "neu"
        b.bei_get = nummer_kommt(10 ** 9)
        e, _ = bot(b, o, wl=NUR_A)
        for _ in range(6):
            tick(e)
        assert ("auch nicht mit dem Kill-Switch" in e._sperr_text) == (not kaputt), (kaputt, e._sperr_text)
        assert bool(e.kill()["closed_positions"]) == kaputt, (kaputt, b.bestand(A))
    print("OK H18c: was im Dashboard ueber den Kill-Switch steht, stimmt")


# ================================================================ H19) In eigene_bestaende.json steht mehr, als der Mensch hat
def zahl_zu_hoch(art, durchlaeufe=40, neustart=None, faellt=True):
    """Der Bot haelt 1,53, sein Stop liegt laengst im Markt. In eigene_bestaende.json steht zu viel:
    "alt" = 40 Stueck, die es nicht mehr gibt. "alle" = Er haelt 3,47 und hat eingetragen, was die App anzeigt, also 5 samt denen des Bots.
    Danach laeuft der Bot `durchlaeufe` lang. neustart: Dann startet das Programm neu, und so viele Durchlaeufe sind seitdem gelaufen.
    Zuletzt faellt der Kurs knapp unter den Stop des Bots, der im Markt liegt noch etwas tiefer."""
    b, e, o = gekauft()
    seine = 0.0 if art == "alt" else 3.47
    if seine:
        b.von_hand_kaufen(A, seine)
    eigene(o, {A: 40.0 if art == "alt" else 5.0})
    for _ in range(durchlaeufe):
        tick(e)
    if neustart is not None:
        Uhr.vor(7200)
        e, _ = bot(b, o, wl=NUR_A)
        for _ in range(neustart):
            tick(e)
    assert im_journal(e) == 1.53 and len(b.stops()) == 1, (art, journal(e), b.stops())
    if faellt:
        b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] * 0.9985, 2))
    MELDUNGEN.clear()
    return b, e, o, seine


def verkauf_scheitert(b, wie, mal):
    """Die naechsten `mal` Verkaeufe gehen nicht raus."""
    offen = [mal]

    def post(x):
        if x["quantity"] < 0 and x["type"] == "MARKET" and offen[0] > 0:
            offen[0] -= 1
            return httpx.Response(429, headers={"x-ratelimit-reset": "2"}, text="") if wie == "429" else wie
    b.bei_post = post


def test_h19_zu_hohe_zahl_haelt_den_verkauf_nicht_auf():
    """Der Kurs faellt unter den Stop, der Bot storniert seinen Stop im Markt und will verkaufen. Bis eben waren seine Stuecke fuer diesen Stop
    reserviert, verkauft hat sie also niemand, egal was in der Datei steht. Vorher vergass er das: Ging der eine Verkauf nicht raus, oder war
    das Programm eben erst gestartet, wartete er 12 Minuten, ohne Stop im Markt."""
    for art in ("alt", "alle"):
        for wie, mal, neustart in (("connect", 2, None), ("429", 3, None), ("abgelehnt", 1, None), ("abgelehnt", 0, 1), ("abgelehnt", 0, 4),
                                   ("abgelehnt", 1, 1)):
            b, e, o, seine = zahl_zu_hoch(art, neustart=neustart)
            verkauf_scheitert(b, wie, mal)
            durchlaeufe = 0
            while journal(e) and durchlaeufe < 20:
                tick(e)
                durchlaeufe += 1
                b.kurs_setzen(A, round(b.kurs[A] * 0.998, 2))
            assert durchlaeufe <= 1 + (mal > 0), f"{art}, {mal} x {wie}, Neustart {neustart}: verkauft erst nach {durchlaeufe} Durchlaeufen"
            assert b.bestand(A) == seine and not b.stops(), (art, wie, neustart, b.bestand(A), b.stops())
    print("OK H19: zu hohe Zahl in eigene_bestaende.json -> der Bot verkauft seine Stuecke trotzdem gleich")


def test_h19b_zu_hohe_zahl_und_der_kill_switch():
    """Vorher verkaufte auch der Kill-Switch nichts, beim zweiten und dritten Druck auch nicht, nicht einmal mit „alles verkaufen“."""
    for art in ("alt", "alle"):
        for alles in (False, True):
            for wann in ("nach dem gescheiterten Verkauf", "gleich nach dem Programmstart", "der erste Druck scheitert"):
                b, e, o, seine = zahl_zu_hoch(art, neustart=None if wann.startswith("nach") else 0)
                wo = f"{art}, alles={alles}, {wann}"
                if wann.startswith("nach"):
                    verkauf_scheitert(b, "abgelehnt", 1)
                    tick(e)
                    assert journal(e) and not b.stops(), wo
                elif wann.startswith("der"):
                    verkauf_scheitert(b, "abgelehnt", 1)
                    r = e.kill(liquidate_all=alles)
                    assert "Order type not supported" in str(r["errors"]) and im_journal(e) == 1.53, (wo, r)
                    Uhr.vor(20)
                r = e.kill(liquidate_all=alles)
                Uhr.vor(5)
                assert b.bestand(A) == (0 if alles else seine) and not journal(e), f"{wo}: im Depot {b.bestand(A):g}, {r}"
                assert not r["errors"] and not b.stops(), (wo, r)
    print("OK H19b: zu hohe Zahl in eigene_bestaende.json -> der Kill-Switch verkauft trotzdem")


def test_h19c_verkauft_er_danach_die_stuecke_des_bots_bleiben_seine_liegen():
    """Gegenprobe: Der Verkauf des Bots scheitert, und sein Stop ist storniert. Jetzt verkauft ein Mensch die 1,53 in der App, wie es die Meldung sagt.
    Die Historie zeigt es erst zwei Minuten spaeter. Was dann noch im Depot liegt, gehoert ihm."""
    for art in ("stimmt", "alle"):
        for wer in ("Bot", "Kill-Switch"):
            for pause in (0.0, 30.0):
                if art == "alle":
                    b, e, o, seine = zahl_zu_hoch(art)
                else:                                 # die Zahl in der Datei stimmt
                    b, e, o = gekauft(40.0)
                    seine = 40.0
                    b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] * 0.9985, 2))
                verkauf_scheitert(b, "abgelehnt", 1)
                tick(e, pause)
                assert journal(e) and not b.stops(), (art, wer)
                b.hist_verzug = 120.0
                b.von_hand_verkaufen(A, 1.53, stops_weg=False)
                Uhr.vor(10)
                if wer == "Kill-Switch":
                    r = e.kill()
                    assert b.bestand(A) == seine, f"{art}, {wer}: {seine - b.bestand(A):g} Stueck des Menschen verkauft, {r}"
                    Uhr.vor(150)
                    r = e.kill()                      # jetzt zeigt es auch die Historie
                    assert not r["errors"], (art, r)
                for _ in range(5):
                    tick(e)
                assert b.bestand(A) == seine and not journal(e), f"{art}, {wer}, Pause {pause:g}: im Depot {b.bestand(A):g}, {journal(e)}"
    print("OK H19c: danach von Hand verkauft -> der Bot verkauft kein zweites Mal")


def test_h19d_eigene_verkauft_und_der_kill_switch_kommt_dazwischen():
    """Er haelt 40 eigene, storniert in der App den Stop des Bots und verkauft 5 davon. Die Zahl berichtigt er nicht. Der Kill-Switch gleich danach
    verkauft noch nichts, denn die Historie zeigt nicht, wessen Stuecke das waren. Beim naechsten Druck zeigt sie es. Vorher blieb es fuer immer
    bei der ersten Auskunft, denn nach dem Kill-Switch laeuft kein Durchlauf mehr. Steht es gar nicht in der Historie, gilt nach zehn Minuten
    wie sonst auch: Dann waren es seine."""
    for zeigt_es in (True, False):
        b, e, o = gekauft(40.0)
        for _ in range(11):
            tick(e)
        b.hist_verzug, seine = 120.0, b.stops()
        b.von_hand_verkaufen(A, 5.0)
        for x in seine:
            x.pop("_fertig", None)                    # das Storno steht sofort in der Historie
        if not zeigt_es:
            b.orders[-1]["ticker"] = "ANDERER_US_EQ"
        tick(e)
        r = e.kill()
        assert b.bestand(A) == 36.53 and "nicht gesendet" in str(r["errors"]), (zeigt_es, r)
        Uhr.vor(300)
        r = e.kill()
        assert b.bestand(A) == (35.0 if zeigt_es else 36.53), (zeigt_es, r)
        Uhr.vor(400)
        r = e.kill()
        Uhr.vor(5)
        assert b.bestand(A) == 35.0 and not journal(e) and not r["errors"], (zeigt_es, b.bestand(A), r)
    print("OK H19d: Kill-Switch, waehrend offen ist, wessen Stuecke verkauft wurden -> der naechste Druck sieht neu nach")


def test_h19e_von_hand_verkauft_und_gleich_der_kill_switch():
    """Er haelt 40 eigene, die Zahl stimmt. Er storniert in der App den Stop des Bots, verkauft dessen 1,53 und drueckt 20 Sekunden spaeter den
    Kill-Switch. Dazwischen lief kein Durchlauf, und die Historie zeigt seinen Verkauf noch nicht. Der Kill-Switch verkaufte dann 1,53 von seinen."""
    for hinkt in (0.0, 120.0):
        for depot in (0.0, 5.0):
            b, e, o = gekauft(40.0)
            for _ in range(12):
                tick(e)
            b.hist_verzug, b.verzug, seine = hinkt, depot, b.stops()
            b.von_hand_verkaufen(A, 1.53)
            for x in seine:
                x.pop("_fertig", None)                # das Storno steht sofort in der Historie
            Uhr.vor(20)
            r = e.kill()
            assert b.bestand(A) == 40.0, f"Historie {hinkt:g} s: {40.0 - b.bestand(A):g} Stueck des Menschen verkauft, {r}"
            assert bool(r["errors"]) == bool(hinkt) and (not hinkt or "noch einmal drücken" in r["errors"][0]), (hinkt, r)
            Uhr.vor(150)
            r = e.kill()
            assert b.bestand(A) == 40.0 and not journal(e) and not r["errors"], (hinkt, r, journal(e))
    print("OK H19e: von Hand verkauft und gleich danach Kill-Switch -> kein zweiter Verkauf")


def test_h19f_nur_ein_stop_ueber_alles_beweist_etwas():
    """Lag der Stop nur ueber einen Teil der Stuecke im Markt, waren auch nur die reserviert."""
    for menge, bewiesen in ((1.53, True), (0.6, False)):
        b, e, o = gekauft()
        e.broker_stops.orders[A]["qty"] = menge
        e._stop_stornieren(A, SET, (41.0, 40.0, 1.53))
        assert not b.stops() and (A in e._stand and not e._verkauf_offen(A)) == bewiesen, (menge, e._stand)
    # Zehn Minuten ohne Erklaerung zaehlen nur, wenn die Historie auch antwortet. None = sie antwortet nicht.
    b, e, o = gekauft()
    for antwort, offen in ((False, True), (None, True), (False, False), (None, False)):
        e._stand_merken(A, 36.53, 40.0, 1.53, antwort)
        assert e._verkauf_offen(A) == offen, (antwort, e._stand)
        Uhr.vor(700)
    e._stand_merken(A, 35.0, 40.0, 1.53, None)
    assert e._verkauf_offen(A), "andere Zahlen, neue Frage"
    print("OK H19f: ein kleinerer Stop beweist nichts, zehn Minuten ohne Antwort auch nicht")


def test_h19g_kein_kauf_solange_der_titel_in_der_datei_steht():
    """In eigene_bestaende.json steht ein Titel, von dem nichts mehr im Depot liegt. Laut betrieb.md kauft der Bot ihn nicht, solange er dort steht.
    Er kaufte ihn trotzdem, und danach passte keine Zahl mehr."""
    b = broker(T212MitBuch)
    e, o = bot(b, wl=NUR_A)
    eigene(o, {A: 40.0})
    for _ in range(3):
        tick(e)
    grund = e.state.last_signals[A]["reason"]
    assert not b.posts and "eigene_bestaende.json" in grund, (b.posts, grund)
    eigene(o, {})                                     # der Mensch raeumt auf
    tick(e)
    assert im_journal(e) == 1.53 and len(b.stops()) == 1, (journal(e), MELDUNGEN)
    print("OK H19g: der Titel steht noch in eigene_bestaende.json -> kein Kauf, bis der Eintrag weg ist")


def test_h19h_zu_hohe_zahl_und_der_kurs_steigt():
    """Der Software-Stop steigt mit dem Kurs. Der Stop im Markt blieb liegen, wo er war, solange die Zahl in der Datei zu hoch war, also evtl.
    wochenlang. Faellt der Rechner aus, schuetzt aber nur er."""
    for art in ("alt", "alle"):
        b, e, o, seine = zahl_zu_hoch(art, faellt=False)
        for _ in range(15):
            b.kurs_setzen(A, round(b.kurs[A] * 1.01, 2))
            tick(e)
        software, im_markt = journal(e)[0]["stop_loss"], b.stops()[0]["stopPrice"]
        assert software > 165 and software * 0.99 < im_markt < software and len(b.stops()) == 1, (art, software, im_markt)
        b.kurs_setzen(A, round(im_markt - 0.1, 2))
        tick(e)
        assert not journal(e) and b.bestand(A) == seine, (art, journal(e), b.bestand(A))
    print("OK H19h: zu hohe Zahl in eigene_bestaende.json -> der Stop im Markt steigt trotzdem mit")


def test_h19i_zu_hohe_zahl_und_trading212_verwirft_den_verkauf():
    """Trading 212 nimmt den Verkauf an, fuehrt hoechstens einen Teil aus und verwirft den Rest. Die Historie zeigt das erst zwei Minuten spaeter, das Depot
    sofort. Der Bot zog davon aber die zu hohe Zahl aus der Datei ab, hielt alles fuer verkauft und trug den Trade aus. Der Kill-Switch meldete
    „geschlossen“, und seine Stuecke lagen ohne Stop weiter da (Zufallstest 13006514). Beim naechsten Druck verkauft er sie: Zeigt die Historie, dass
    die Order ganz verworfen wurde, kann es kein zweiter Verkauf sein. Ging ein Teil durch, muss der Mensch vorher die Zahl berichtigen."""
    for art in ("alt", "alle"):
        for wer, pause, berichtigt in (("Bot", 0, False), ("Kill-Switch", 150, False), ("Kill-Switch", 700, False), ("Kill-Switch", 150, True)):
            for teil in (0.0, 0.6) if wer == "Bot" or berichtigt else (0.0,):
                b, e, o, seine = zahl_zu_hoch(art)
                b.hist_verzug = 120.0
                b.fuellplan = lambda x, teil=teil: [(0.5, teil)] if teil else []
                b.bei_post = lambda x: Uhr.wecker.append((Uhr.mono + 1.0, lambda: x.update(status="CANCELLED", _fertig=Uhr.mono)))
                wo = f"{art}, {wer} {pause}, {teil:g} von 1.53 verkauft"
                if wer == "Bot":
                    tick(e)
                else:
                    r = e.kill()
                    assert not r["closed_positions"] and A in str(r["errors"]) and "nicht ausgeführt" in str(r["errors"]), (wo, r)
                assert round(b.bestand(A), 4) == round(seine + 1.53 - teil, 4) and im_journal(e) == 1.53, (wo, b.bestand(A), journal(e))
                b.bei_post, b.fuellplan = lambda x: None, lambda x: [(0.5, abs(x["quantity"]))]      # ab jetzt fuehrt er wieder aus
                if wer == "Bot":
                    for _ in range(3):
                        tick(e)
                else:                                 # der Mensch sieht in der App nach und drueckt noch einmal
                    Uhr.vor(pause)
                    if berichtigt:
                        eigene(o, {A: seine} if seine else {})
                    r = e.kill()
                    Uhr.vor(5)
                    assert not r["errors"], (wo, r)
                assert round(b.bestand(A), 4) == seine and not journal(e), (wo, b.bestand(A), journal(e))
    print("OK H19i: zu hohe Zahl, und der Verkauf wird verworfen -> der Bot haelt ihn nicht fuer erledigt")


# ================================================================ H20) Die Pause nach dem Handel eines Menschen
def test_h20_die_pause_schuetzt_die_stuecke_des_menschen():
    """Er verkauft die 1,53 des Bots, kauft gleich 40 eigene und traegt nichts ein. Der Kurs faellt sofort unter den Stop, die Historie zeigt beides erst
    nach fast drei Minuten. So lange wartet der Bot."""
    for sekunden in (5.0, 45.0):
        b, e, stop = von_hand_verkauft("nie", 1.0, 6, 5.0, 170.0)
        Uhr.wecker.append((Uhr.mono + sekunden, lambda: b.kurs_setzen(A, round(stop * 0.9985, 2))))
        Uhr.vor(55.0)
        for _ in range(8):
            tick(e)
        assert b.bestand(A) == 40.0 and not journal(e), f"nach {sekunden:g} s: im Depot {b.bestand(A):g}, 40 gehoeren dem Menschen, {journal(e)}"
    print("OK H20: verkauft, gekauft und nichts eingetragen -> der Bot wartet auf die Historie")


def test_h20b_die_pause_faengt_nicht_bei_jedem_handel_neu_an():
    """Der Kurs faellt unter den Stop, waehrend ein Mensch denselben Titel alle 50 Sekunden nachkauft und nichts eintraegt. Vorher begann die Pause jedes
    Mal von vorn, und der Bot verkaufte nie."""
    for hinkt in (60.0, 150.0, None):
        b, e, o = gekauft()
        b.cash = 1e6
        for _ in range(12):
            tick(e)
        if hinkt is None:
            b.bei_get = lambda pfad, n: "502" if pfad == "/equity/history/orders" else None
        else:
            b.hist_verzug = hinkt
        for x in b.stops():
            x["status"] = "CANCELLED"                 # sonst schuetzt der Stop im Markt
        weiter = [True]

        def nachkaufen():
            if weiter[0]:
                b.von_hand_kaufen(A, 1.0)
                Uhr.wecker.append((Uhr.mono + 50.0, nachkaufen))
        nachkaufen()
        b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.05, 2))
        beginn = Uhr.mono
        while b.gehoert("bot") and Uhr.mono - beginn < 1800.0:
            tick(e)
        weiter[0] = False
        # Antwortet die Historie gar nicht, wartet er bis zu 10 Minuten darauf, was aus seinem verschwundenen Stop wurde.
        assert Uhr.mono - beginn <= (360.0 if hinkt else 780.0) and b.gehoert("bot") == 0, f"Historie {hinkt}: {Uhr.mono - beginn:g} s, {b.gehoert('bot')}"
        assert len(verkaufs_posts(b)) == 1, (hinkt, verkaufs_posts(b))
    print("OK H20b: ein Mensch handelt dauernd -> der Verkauf wartet insgesamt hoechstens drei Minuten")


# ================================================================ H21) Die Kopie von konto.json
def test_h21_kopie_von_konto_json_wird_nachgeholt():
    """Beim Schreiben der Kopie hielt der Virenscanner sie fest. Danach blieb sie fuer immer alt oder fehlte. Stand noch das Uebungskonto darin und
    ging konto.json spaeter kaputt, ruhte der Bot, und auch der Kill-Switch verkaufte nichts."""
    b, e, o = gekauft()
    datei, kopie = o / "konto.json", o / "konto.json.bak"
    kopie.unlink()
    tick(e)
    assert kopie.exists() and kopie.read_text(encoding="utf-8") == datei.read_text(encoding="utf-8"), "die fehlende Kopie kommt wieder"

    uebung = json.dumps({"konto": "0" * 16, "schluessel": "1" * 16})
    kopie.write_text(uebung, encoding="utf-8")
    datei.unlink()                                    # der Mensch hat sie geloescht, wie es die Meldung sagt
    e, _ = bot(b, o, wl=NUR_A)
    echt, noch = state_file.schreiben, [1]

    def schreiben(ziel, inhalt, *a, **k):
        if str(ziel).endswith("konto.json.bak") and noch[0]:
            noch[0] -= 1
            raise PermissionError(13, "Der Prozess kann nicht auf die Datei zugreifen", str(ziel))
        return echt(ziel, inhalt, *a, **k)
    state_file.schreiben = schreiben
    try:
        tick(e)
        assert kopie.read_text(encoding="utf-8") == uebung, "der Test greift nicht"
        tick(e)
    finally:
        state_file.schreiben = echt
    assert kopie.read_text(encoding="utf-8") == datei.read_text(encoding="utf-8"), kopie.read_text(encoding="utf-8")
    datei.write_text("", encoding="utf-8")            # spaeter geht konto.json kaputt
    e, _ = bot(b, o, wl=NUR_A)
    r = e.kill()
    assert b.bestand(A) == 0 and not r["errors"], r
    print("OK H21: die Kopie von konto.json liess sich nicht schreiben -> der naechste Durchlauf holt es nach")


# ================================================================ H22) Ohne Menschen: Der Stop fuer den Rest kommt im selben Durchlauf
def test_h22_stop_fuer_den_rest_kommt_sofort():
    """Der Stop im Markt wird nur zum Teil ausgefuehrt, den Rest verwirft Trading 212. Sobald die Historie das zeigt, stimmt das Journal wieder. Der neue
    Stop fuer den Rest kam trotzdem erst einen Durchlauf spaeter."""
    for hinkt in (30.0, 120.0):
        b, e, o = gekauft()
        for _ in range(3):
            tick(e)
        b.hist_verzug, s = hinkt, b.stops()[0]
        b.fuelle(s, 0.6)
        s["status"], s["_fertig"] = "CANCELLED", Uhr.mono
        for _ in range(10):
            tick(e, 0.0)
            if im_journal(e) == 0.93:
                break
            Uhr.vor(60.0)
        assert im_journal(e) == 0.93 and [abs(x["quantity"]) for x in b.stops()] == [0.93], (hinkt, journal(e), b.stops())
    print("OK H22: Stop nur zum Teil ausgefuehrt -> der Rest hat im selben Durchlauf wieder einen")


# ================================================================ H23) „Alles verkaufen“, kurz nachdem der Stop verkauft hat
def test_h23_alles_verkaufen_gleich_nach_dem_stop():
    """Der Stop hat gerade verkauft, die Historie zeigt es noch nicht. Dann laesst der Kill-Switch die Menge des Bots aus. Bei „alles verkaufen“ blieb
    dafuer genau so viel von den Stuecken des Menschen liegen."""
    for hinkt in (0.0, 70.0):
        for verzug in (0.0, 30.0):
            for vorher in (0.0, 20.0):
                b, e, o = gekauft(EIGEN)
                Uhr.vor(900)
                b.hist_verzug, b.verzug = hinkt, verzug
                stop_faellt(b)
                Uhr.vor(vorher)
                r = e.kill(liquidate_all=True)
                Uhr.vor(60)
                assert b.bestand(A) == 0, f"Historie {hinkt:g} s, Depot {verzug:g} s, Stop {vorher:g} s vorher: im Depot noch {b.bestand(A):g}, {r}"
    print("OK H23: alles verkaufen gleich nach dem Stop -> es bleibt nichts liegen")


# ================================================================ H24) Er verkauft so viele, wie der Bot hat, und laesst dessen Stop liegen
def journal_unlesbar(e):
    """Ein anderes Programm sperrt journal.db."""
    def fehler(*a, **k):
        raise sqlite3.OperationalError("database is locked")
    e.journal.get_all_open_trades = e.journal.get_open_trades = e.journal.get_trades = fehler


def test_h24_von_hand_verkauft_und_der_stop_blieb_liegen():
    """Er haelt 40 eigene, die Zahl stimmt. Er verkauft in der App die 1,53 des Bots, laesst dessen Stop liegen und speichert die Datei gleich danach,
    wie es in betrieb.md steht. Die Historie zeigt seinen Verkauf erst spaeter. Weil der Stop bis eben im Markt lag, hielt der Bot seine Stuecke fuer
    noch vorhanden und verkaufte 1,53 von den 40 (Zufallstest 15003292). Reserviert ist aber nur eine Stueckzahl: Wer selbst genug hat, kann trotz des
    Stops verkaufen."""
    for hinkt in (0.0, 60.0, 120.0):
        for wer in ("Kurs faellt", "Kill-Switch", "Kill-Switch, Journal gesperrt"):
            b, e, o = gekauft(40.0)
            for _ in range(12):
                tick(e)                               # die Datei ist jetzt aelter als 10 Minuten
            stopp = journal(e)[0]["stop_loss"]
            b.hist_verzug = hinkt
            b.von_hand_verkaufen(A, 1.53, stops_weg=False)
            Uhr.vor(5)
            eigene(o, {A: 40.0})
            Uhr.vor(5)
            if wer == "Kurs faellt":
                b.kurs_setzen(A, round(stopp * 0.9985, 2))      # unter dem Software-Stop, der im Markt liegt etwas tiefer
                for _ in range(14):
                    tick(e)
                assert not journal(e), (hinkt, journal(e))
            else:
                if "Journal" in wer:
                    journal_unlesbar(e)
                for pause in (0, 60):                 # er drueckt zweimal
                    Uhr.vor(pause)
                    e.kill()
                    Uhr.vor(8)
            assert b.bestand(A) == 40.0, f"{wer}, Historie {hinkt:g} s spaeter: {40.0 - b.bestand(A):g} Stueck des Menschen verkauft"
    print("OK H24: von Hand verkauft, der Stop des Bots blieb liegen -> seine eigenen bleiben unberuehrt")


def test_h24b_falsche_zahl_eben_gespeichert():
    """Gegenprobe: Er hat gerade eingetragen, was die App anzeigt, also seine 40 samt den 1,53 des Bots. Verkauft hat niemand. Dann wartet der Bot hoechstens
    10 Minuten nach dem Speichern. Der Kill-Switch auch, und er sagt, was zu tun ist."""
    for wer in ("Kurs faellt", "Kill-Switch"):
        b, e, o = gekauft(40.0)
        for _ in range(12):
            tick(e)
        eigene(o, {A: 41.53})
        tick(e)
        if wer == "Kurs faellt":
            b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] * 0.9985, 2))
            beginn = Uhr.mono
            while journal(e) and Uhr.mono - beginn < 1800.0:
                tick(e)
            assert 0 < Uhr.mono - beginn <= 690.0, f"verkauft erst nach {Uhr.mono - beginn:g} s"      # 10 Minuten und ein Durchlauf
        else:
            r = e.kill()
            assert b.bestand(A) == 41.53 and "nicht gesendet" in str(r["errors"]) and "auch nach 10 Minuten nicht" in str(r["errors"]), r
            Uhr.vor(600)
            r = e.kill()
            Uhr.vor(5)
            assert not r["errors"], r
        assert b.bestand(A) == 40.0 and not journal(e) and not b.stops(), (wer, b.bestand(A), journal(e), b.stops())
    print("OK H24b: eben eine zu hohe Zahl gespeichert -> der Bot verkauft spaetestens nach 10 Minuten")


# ================================================================ H25) Kein neuer Stop, wenn der Kurs schon darunter liegt
def test_h25_der_stop_pendelt_nicht():
    """Der Kurs liegt knapp unter dem Stop, die Zahl in der Datei ist zu hoch, und die Historie antwortet nicht. Dann darf der Bot nicht verkaufen, seinen Stop
    im Markt hat er dafuer aber schon storniert. Im naechsten Durchlauf legte er ihn neu und stornierte ihn gleich wieder, jede Minute von vorn. Erholt sich
    der Kurs, muss wieder einer liegen."""
    b, e, o = gekauft(40.0)
    for _ in range(12):
        tick(e)
    b.bei_get = lambda pfad, n: "502" if pfad == "/equity/history/orders" else None
    eigene(o, {A: 41.53})
    tick(e)
    b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] * 0.9985, 2))
    vorher = len(b.posts)
    for _ in range(30):
        tick(e)
    assert len(b.posts) == vorher and b.bestand(A) == 41.53, [(x["type"], x["quantity"]) for x in b.posts[vorher:]]
    b.kurs_setzen(A, KURS[A])
    b.bei_get = lambda pfad, n: None
    for _ in range(3):
        tick(e)
    assert [abs(x["quantity"]) for x in b.stops()] == [1.53] and im_journal(e) == 1.53 and not verkaufs_posts(b), (b.stops(), journal(e))
    print("OK H25: Kurs unter dem Stop, und der Bot muss noch warten -> er setzt und storniert nicht jede Minute einen Stop")


# ================================================================ H26) Datei eben gespeichert, die Zahl darin ist aber nachweislich zu hoch
def test_h26_eben_gespeichert_und_im_depot_liegt_weniger():
    """Seit H24 zaehlt der Stop im Markt 10 Minuten lang nicht als Beweis, wenn ein Mensch gerade eigene_bestaende.json gespeichert hat. Liegt im Depot aber
    weniger als seine Zahl, stimmt die sicher nicht (oder das Depot hinkt nach), und der Bot muss verkaufen. Sonst liess er seine Stuecke ohne Stop liegen."""
    # 1. Er verkauft 5 seiner 40 und speichert die alte Zahl, zum Beispiel weil er gerade einen anderen Titel eintraegt. Der Kurs faellt unter den Stop,
    #    bevor die Historie seinen Verkauf zeigt. (Zeigt sie ihn schon, haelt der Bot ihn wegen der falschen Zahl fuer einen Verkauf seiner Stuecke.)
    for hinkt in (60.0, 120.0, 300.0):
        b, e, o = gekauft(40.0)
        for _ in range(12):
            tick(e)                                   # die Datei ist jetzt aelter als 10 Minuten
        b.hist_verzug = hinkt
        b.von_hand_verkaufen(A, 5.0, stops_weg=False)
        Uhr.vor(5)
        eigene(o, {A: 40.0, B: 2.0})
        Uhr.vor(5)
        b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] * 0.9985, 2))
        tick(e)
        assert b.bestand(A) == 35.0 and not journal(e) and not b.stops(), (hinkt, b.bestand(A), journal(e))
        assert "Hand" not in letzter_trade(e)["exit_reason"], letzter_trade(e)      # verkauft hat der Bot, nicht der Mensch

    # 2. Er kauft 5 dazu und traegt sie richtig ein, das Depot zeigt sie erst nach 20 Sekunden. Der Kill-Switch verkauft beim ersten Druck.
    b, e, o = gekauft(40.0)
    for _ in range(12):
        tick(e)
    b.verzug = 20.0
    b.von_hand_kaufen(A, 5.0)
    Uhr.vor(3)
    eigene(o, {A: 45.0})
    Uhr.vor(5)
    r = e.kill()
    Uhr.vor(30)
    assert r["closed_positions"] == [A] and not r["errors"] and b.bestand(A) == 45.0, (r, b.bestand(A))

    # 3. Die Datei kam von einem anderen Rechner und ist laut Zeitstempel von morgen, die Zahl zaehlt die Stuecke des Bots mit
    b, e, o = gekauft(40.0)
    for _ in range(12):
        tick(e)
    eigene(o, {A: 41.53})
    os.utime(o / "eigene_bestaende.json", (time.time() + 86400,) * 2)
    for _ in range(3):
        tick(e)
    r = e.kill()
    Uhr.vor(8)
    assert r["closed_positions"] == [A] and b.bestand(A) == 40.0, (r, b.bestand(A))
    print("OK H26: Datei eben gespeichert, im Depot liegt aber weniger als die Zahl darin -> der Bot verkauft trotzdem sofort")


def test_h26b_kill_switch_sagt_dass_ein_zweiter_druck_hilft():
    """Die Zahl ist seit langem zu hoch, und er speichert sie unveraendert noch einmal. Der Kill-Switch verkauft dann 10 Minuten lang nichts. In der Antwort
    fehlte, dass man noch einmal druecken soll."""
    b, e, o = gekauft(40.0)
    eigene(o, {A: 41.53})
    for _ in range(25):
        tick(e)
    eigene(o, {A: 41.53})
    Uhr.vor(30)
    r = e.kill()
    assert b.bestand(A) == 41.53 and "nicht gesendet" in str(r["errors"]) and "noch einmal drücken" in str(r["errors"]), r
    Uhr.vor(600)
    r = e.kill()
    Uhr.vor(8)
    assert not r["errors"] and b.bestand(A) == 40.0, (r, b.bestand(A))
    print("OK H26b: Kill-Switch verkauft nichts, weil die Datei eben gespeichert wurde -> er sagt, dass ein zweiter Druck hilft")


if __name__ == "__main__":
    wahl = sys.argv[1:]
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn) and fn.__module__ == __name__ and (not wahl or any(name.startswith(w) for w in wahl)):
            fn()
    print("ALLE TESTS DER BEFUNDE AUS PR #26 BESTANDEN")
