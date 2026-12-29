"""Funde aus dem Review von PR #26 (2026-12-29, Dilaras Claude), jeder als kleiner Ablauf: Journal-Fehler mitten im Teilverkauf, ein Stop,
den ein Mensch selbst gesetzt hat, ein fehlender Kontostand, eine unlesbare Konto-Datei. Die Funde zum ETF-Modus stehen in test_etf_befunde.py.
Echter Client, echte Engine, nur Trading 212 ist nachgebaut (tests/nachbau_t212.py). Kein Netz, kein Konto.
Start:  python tests/test_befunde_pr26.py             alle Tests
        python tests/test_befunde_pr26.py test_h1     nur Tests, deren Name so beginnt"""
import json
import sqlite3
import sys

import httpx

from nachbau_t212 import A, KURS, MELDUNGEN, SET, T212MitBuch, Uhr, bot, broker, gesperrt, im_journal, iso, journal, letzter_trade, tick
from test_ablaeufe import NUR_A, eigene, schleife, verkaufs_posts
from test_befunde_pr19 import EIGEN, gekauft, meldung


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


if __name__ == "__main__":
    wahl = sys.argv[1:]
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn) and fn.__module__ == __name__ and (not wahl or any(name.startswith(w) for w in wahl)):
            fn()
    print("ALLE TESTS DER BEFUNDE AUS PR #26 BESTANDEN")
