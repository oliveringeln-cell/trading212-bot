"""Funde aus dem Review von PR #26 (2026-12-29, Dilaras Claude) und aus der Nachpruefung am selben Tag, jeder als kleiner Ablauf: Journal-Fehler
mitten im Teilverkauf, ein Stop, den ein Mensch selbst gesetzt hat, ein fehlender Kontostand, eine unlesbare Konto-Datei, eine fehlende
Kontonummer, ein Programmende mitten im Kill-Switch, eine fehlende Liste der offenen Orders, ein neuer Stop auf Stuecken
eines Menschen. Die Funde zum ETF-Modus stehen in test_etf_befunde.py.
Echter Client, echte Engine, nur Trading 212 ist nachgebaut (tests/nachbau_t212.py). Kein Netz, kein Konto.
Start:  python tests/test_befunde_pr26.py             alle Tests
        python tests/test_befunde_pr26.py test_h1     nur Tests, deren Name so beginnt"""
import json
import pathlib
import sqlite3
import sys
import tempfile
import threading

import httpx

from nachbau_t212 import (A, KURS, MELDUNGEN, SET, Absturz, T212MitBuch, Uhr, be, bot, broker, gesperrt, im_journal, iso, journal, letzter_trade,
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
    for inhalt in ("{kaputt", "", "[]", '{"konto": null}'):
        b, e, o = gekauft()                           # dasselbe Konto: Im Depot liegt, was im Journal steht
        (o / "konto.json").write_text(inhalt, encoding="utf-8")
        e, _ = bot(b, o, wl=NUR_A)
        for _ in range(3):
            assert tick(e) == "ok"
        assert im_journal(e) == b.bestand(A) == 1.53 and len(b.stops()) == 1 and not meldung("anderes Konto"), (inhalt, MELDUNGEN)
        assert len(json.loads((o / "konto.json").read_text(encoding="utf-8"))["konto"]) == 16, inhalt

        (o / "konto.json").write_text(inhalt, encoding="utf-8")
        n = broker(T212MitBuch)                       # anderes Konto: Vom Journal liegt dort nichts, nur etwas von einem Menschen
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


def test_h6b_dasselbe_konto_macht_danach_normal_weiter():
    """Dasselbe Konto, nur die Kontonummer kommt spaet oder nie. Der Trade bleibt stehen, der Stop im Markt schuetzt. Kommt sie, geht es normal
    weiter. Der Kill-Switch verkauft auch ohne sie, und ein laufender Bot fragt nicht noch einmal."""
    b, e, o = gekauft()
    b.bei_get = nummer_kommt(4)                       # ein Abruf je Durchlauf
    e, _ = bot(b, o, wl=NUR_A)
    b.auto_stop = False
    b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
    ruhe = []
    for _ in range(8):
        assert tick(e) == "ok"
        ruhe.append(e.ruhe_grund)
    assert ruhe[0] == "Trading 212 nennt die Kontonummer nicht" and ruhe[-1] != ruhe[0], ruhe
    assert b.bestand(A) == 0 and not journal(e) and len(verkaufs_posts(b)) == 1 and not meldung("Kontonummer"), (b.bestand(A), journal(e), MELDUNGEN)

    b, e, o = gekauft()                               # laeuft schon: Eine Stoerung danach aendert nichts
    b.bei_get = nummer_kommt(10 ** 9)
    b.auto_stop = False
    b.kurs_setzen(A, round(journal(e)[0]["stop_loss"] - 0.01, 2))
    assert tick(e) == "ok" and b.bestand(A) == 0 and not journal(e), "die Nummer war schon bekannt"

    b, e, o = gekauft()                               # Kill-Switch gleich nach dem Neustart, die Nummer kommt nie
    b.bei_get = nummer_kommt(10 ** 9)
    e, _ = bot(b, o, wl=NUR_A)
    tick(e)
    r = e.kill()
    assert b.bestand(A) == 0 and not journal(e) and not r["errors"] and A in str(r["closed_positions"]), r
    print("OK H6b: dasselbe Konto -> weiter, sobald die Nummer da ist, der Kill-Switch verkauft auch ohne sie")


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


def test_h7b_programm_endet_waehrend_der_kill_switch_sucht():
    """Der Bot kauft gerade, da kommt der Kill-Switch, und dann endet das Programm. Nach dem Neustart bleibt der Bot aus, wie nach jedem
    Kill-Switch. Vorher stand in der Meldung nichts von dem Kauf: Die Stuecke lagen im Depot, und niemand wusste davon."""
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
                assert "Der Stop im Markt hat wohl gerade verkauft" in r["errors"][0] and not r["closed_positions"], (wo, r)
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


if __name__ == "__main__":
    wahl = sys.argv[1:]
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn) and fn.__module__ == __name__ and (not wahl or any(name.startswith(w) for w in wahl)):
            fn()
    print("ALLE TESTS DER BEFUNDE AUS PR #26 BESTANDEN")
