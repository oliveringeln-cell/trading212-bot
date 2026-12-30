"""Tests zur Schnittstelle von Trading 212: Was der Broker wirklich antwortet (gemessen am 2026-12-27 im Uebungskonto) und wie
Client und Bot damit umgehen. Stueckelung, Mindestwert, Fehlertexte, Zeitformate.
Nur nachgebauter Broker (tests/nachbau_t212.py), kein Netz, kein Konto.
Start:  python tests/test_trading212_api.py [Namensanfang]"""
import json, pathlib, sqlite3, sys, tempfile
from datetime import datetime, timezone

import httpx

from nachbau_t212 import (A, ALTE_PFADE, KURS, MELDUNGEN, NEUE_PFADE, SET, WL, Uhr, bot, broker, fehler, gesperrt, im_journal, journal,
                          letzter_trade, tick, time)
from app.trading212_client import (OrderStatusUnknownError, Trading212ApiError, Trading212Client, order_ausgang, orders_laut_historie,
                                   von_mensch)

NUR_A = WL[:1]


def client(b, ordner=None):
    c = b.client()
    c.stueckelung_datei = pathlib.Path(ordner or tempfile.mkdtemp()) / "stueckelung.json"
    return c


def mengen(b):
    return [(x["type"], x["quantity"]) for x in b.posts]


# ================================================================ Stueckelung: wie viele Nachkommastellen sind erlaubt?
def test_s1_kleines_konto_kauft_bruchteile():
    """Der Broker nennt keine Schrittweite mehr (minTradeQuantity fehlt bei allen Titeln). Vorher rechnete der Bot dann mit
    ganzen Stuecken: Mit 200 Euro fiel jeder Trade in einer Aktie fuer 124 Euro aus."""
    b = broker(); b.cash = 200.0
    e, o = bot(b, wl=NUR_A)
    tick(e)
    assert len(b.kaeufe()) == 1, "kein Kauf, die Stueckzahl wurde auf 0 abgerundet"
    menge = b.kaeufe()[0]["quantity"]
    assert 0 < menge < 1 and round(menge, 2) == menge, menge
    assert im_journal(e) == b.bestand(A) == menge and [x["quantity"] for x in b.stops()] == [-menge]
    print("OK S1: fehlt die Schrittweite, kauft der Bot auf 0,01 Stueck genau")


def test_s2_erlaubte_stellen_werden_gelernt():
    """Der Titel erlaubt nur eine Nachkommastelle. Der Broker sagt das erst, wenn er die Order ablehnt."""
    b = broker(); b.stellen[A] = 1
    e, o = bot(b, wl=NUR_A)
    tick(e); tick(e)
    assert mengen(b) == [("LIMIT", 1.53), ("LIMIT", 1.5), ("STOP", -1.5)], mengen(b)
    assert im_journal(e) == b.bestand(A) == 1.5 and not gesperrt(o) and len(b.kaeufe()) == 1
    assert json.loads((o / "stueckelung.json").read_text(encoding="utf-8")) == {A: 1}

    b2 = broker(); b2.stellen[A] = 1                  # neues Konto, gleiche data/: Der Bot weiss es noch
    (o / "journal.db").unlink(); (o / "broker_stops.json").unlink()
    e, _ = bot(b2, o, wl=NUR_A)
    tick(e)
    assert mengen(b2) == [("LIMIT", 1.5), ("STOP", -1.5)], mengen(b2)
    print("OK S2: erlaubte Nachkommastellen aus der Ablehnung gelernt, einmal neu gesendet, danach gleich richtig")


def test_s3_hoechstens_einmal_neu_senden():
    c = client(b := broker())
    b.stellen[A] = 1
    r = c.place_limit_order(A, 1.53, 200.0)
    assert (r.menge, c.erlaubte_stellen(A)) == (1.5, 1) and mengen(b) == [("LIMIT", 1.53), ("LIMIT", 1.5)]
    Uhr.vor(5)
    assert c.place_market_order(A, -1.47).menge == -1.4, "das Vorzeichen bleibt, abgerundet wird der Betrag"

    c = client(b := broker())                         # die Zahl fehlt im Text: eine Stelle weniger, nicht raten
    b.bei_post = lambda x: fehler(400, "quantity-precision-mismatch", "invalid quantity precision")
    for erwartet, gelernt in (([1.234, 1.23], 1), ([1.2, 1.0], 0), ([1.0], 0)):      # jede Ablehnung lehrt eine Stelle
        b.posts.clear()
        try:
            c.place_market_order(A, erwartet[0])
            raise SystemExit("beide Versuche wurden abgelehnt, das muss ein Fehler sein")
        except Trading212ApiError as exc:
            assert exc.status_code == 400 and not isinstance(exc, OrderStatusUnknownError), exc
        assert [x["quantity"] for x in b.posts] == erwartet and c.erlaubte_stellen(A) == gelernt, (b.posts, c.erlaubte_stellen(A))

    c = client(b := broker())                         # abgerundet bliebe nichts uebrig: nicht noch einmal senden
    b.stellen[A] = 0
    try:
        c.place_market_order(A, 0.53)
        raise SystemExit("0 Stueck lassen sich nicht kaufen")
    except Trading212ApiError:
        assert mengen(b) == [("MARKET", 0.53)] and c.erlaubte_stellen(A) == 0
    print("OK S3: genau ein neuer Versuch, nie aufgerundet, unlesbarer Text -> eine Stelle weniger")


def test_s4_zweiter_versuch_ohne_antwort():
    """Die abgerundete Order geht raus, die Antwort fehlt. Ab da gilt die Regel: nie noch einmal senden."""
    for was in ("timeout", "weg"):
        c = client(b := broker()); b.stellen[A] = 1
        b.bei_post = lambda x: was if x["quantity"] == 1.5 else None
        try:
            r = c.place_market_order(A, 1.53)
            assert was == "timeout" and r.menge == 1.5 and b.bestand(A) == 1.5
        except OrderStatusUnknownError:
            assert was == "weg"
        assert mengen(b) == [("MARKET", 1.53), ("MARKET", 1.5)]
    print("OK S4: fehlt die Antwort auf den zweiten Versuch, wird nachgesehen und nie ein drittes Mal gesendet")


def test_s5_abrunden():
    c = client(broker())
    c.stueckelung_datei.write_text(json.dumps({"FUENF": 5, "NULL": 0, "KAPUTT": "viel", "MINUS": -1}), encoding="utf-8")
    assert [c.erlaubte_stellen(t) for t in ("FUENF", "NULL", "KAPUTT", "MINUS", "UNBEKANNT")] == [5, 0, 2, 2, 2]
    for titel, menge, soll in (("X", 0.29, 0.29), ("X", 1.999, 1.99), ("X", -1.239, -1.23), ("X", 0.1 + 0.2, 0.3), ("X", 0.7 * 0.1, 0.07),
                               ("X", 1.1 * 3, 3.3), ("X", 0.004, 0.0), ("X", 12, 12.0), ("FUENF", 0.123459, 0.12345), ("FUENF", 0.12346, 0.12346),
                               ("NULL", 1.99, 1.0), ("NULL", -2.5, -2.0), ("X", 8.13, 8.13), ("X", 1e-7, 0.0)):
        assert c.menge_abrunden(titel, menge) == soll, (titel, menge, c.menge_abrunden(titel, menge))
    for n in range(1, 2000):                          # jede Zahl mit zwei Stellen bleibt, wie sie ist
        assert c.menge_abrunden("X", n / 100) == n / 100
    for zustand in ("", "[1]", "{"):                  # Datei kaputt: neu lernen, nicht abstuerzen
        c = client(broker()); c.stueckelung_datei.write_text(zustand, encoding="utf-8")
        assert c.erlaubte_stellen(A) == 2 and c.get_min_trade_quantity(A) == 0.01
    print("OK S5: Abrunden ohne Rechenfehler, Vorzeichen bleibt, unlesbare Eintraege zaehlen nicht")


def test_s6_verkauf_nimmt_den_bestand_des_brokers():
    """0,12346 Stueck im Depot, der Bot kennt fuer den Titel nur "2 Stellen". Der Verkauf darf keinen Rest liegen lassen."""
    c = client(b := broker()); b.stellen[A] = 5
    b.von_hand_kaufen(A, 0.12346)
    r = c.place_market_order(A, -c.get_position(A).quantity)
    Uhr.vor(1)
    assert r.menge == -0.12346 and b.bestand(A) == 0 and len(b.posts) == 1
    print("OK S6: verkauft wird die Stueckzahl, die der Broker meldet")


def test_s7_unter_einem_euro_wird_nichts_gesendet():
    b = broker(); b.cash = 0.95
    e, o = bot(b, settings={**SET, "swing_min_order_value": 0.1}, wl=NUR_A)
    (o / "stueckelung.json").write_text(json.dumps({A: 4}), encoding="utf-8")
    tick(e)
    assert not b.posts and not gesperrt(o), f"gesendet: {mengen(b)}"
    print("OK S7: Orders unter 1 Euro lehnt Trading 212 ab, der Bot sendet sie gar nicht erst")


# ================================================================ Ablehnungen
def test_a1_kurs_passt_nicht_keine_marktorder():
    """Der Kurs aus den Kursdaten ist weit weg vom echten (z. B. nach einem Aktiensplit). Der Broker lehnt das Limit ab.
    Vorher schickte der Bot dann eine Marktorder: Kauf zu jedem Preis, mit einer Stueckzahl fuer den falschen Kurs."""
    b = broker(); e, o = bot(b, wl=NUR_A)
    b.kurs[A] = round(KURS[A] * 2.0, 2)
    tick(e); tick(e)
    assert not b.kaeufe(), f"gekauft zu {b.kurs[A]} statt {KURS[A]}: {mengen(b)}"
    assert not gesperrt(o) and not journal(e) and {x["type"] for x in b.posts} == {"LIMIT"}
    assert "price-too-far" in e.state.last_signals[A]["reason"], e.state.last_signals[A]
    print("OK A1: Limit zu weit vom Kurs -> kein Kauf, auch nicht per Marktorder")


def test_a2_menge_abgelehnt_ist_eindeutig():
    for art in ("max-position-quantity-exceeded", "min-quantity-exceeded", "quantity-precision-mismatch"):
        b = broker(); e, o = bot(b, wl=NUR_A)
        b.bei_post = lambda x: fehler(400, art, "invalid quantity precision 2")
        tick(e)
        assert not journal(e) and not gesperrt(o) and "MARKET" not in {x["type"] for x in b.posts}, (art, mengen(b), gesperrt(o))
    print("OK A2: Menge abgelehnt -> sicher nichts gekauft, keine Sperre, keine Marktorder hinterher")


def test_a3_verkauf_abgelehnt_wie_viel_ist_noch_da():
    """`selling-equity-not-owned` nennt den Bestand. owned: 0 und leeres Depot: weg. Mehr als 0: Der Trade bleibt offen, auch
    wenn das Depot die Position gerade nicht zeigt."""
    for besitz in ("0", "1.53"):
        b = broker(); e, o = bot(b, wl=NUR_A); tick(e)
        t = journal(e)[0]
        MELDUNGEN.clear()

        def bei_post(x):
            if x["type"] == "MARKET":
                b.sichtbar.clear()
                return fehler(400, "selling-equity-not-owned", f"Selling more equities than owned, owned: {besitz}")
        b.bei_post = bei_post
        b.kurs[A] = t["stop_loss"] - 0.01
        tick(e)
        assert bool(journal(e)) == (besitz != "0"), f"owned: {besitz}, Trade offen: {bool(journal(e))}"
    assert MELDUNGEN and "klappt nicht" in MELDUNGEN[-1][0], MELDUNGEN
    print("OK A3: owned: 0 -> Trade geschlossen, owned: 1.53 -> Trade bleibt offen, mit Meldung")


# ================================================================ Zeitformate
def test_z1_abgeschnittene_sekunden_in_der_historie():
    """In der Historie fehlen die Sekundenbruchteile, dort steht die Order also bis zu 1 s "zu frueh"."""
    for bruchteil in (0.05, 0.95):
        Uhr.vor(1.0 - (time.time() + 0.15) % 1.0 + bruchteil)
        c = client(b := broker()); b.bei_post = lambda x: "timeout"
        r = c.place_market_order(A, 1.0)              # die Antwort fehlt, die Order steht nur noch in der Historie
        assert r.order_id == str(b.orders[0]["id"]) and r.raw["createdAt"].endswith(":%02d.000Z" % int(b.orders[0]["createdAt"][17:19])), r.raw

    b = broker(); e, o = bot(b, wl=NUR_A); tick(e)    # verkauft in derselben Sekunde, in der der Kauf ins Journal kam
    b.stop_ausloesen(A, 130.0)
    stop = next(x for x in b.orders if x["type"] == "STOP")
    stop["createdAt"] = "2026-12-28T15:30:10.950Z"
    with sqlite3.connect(o / "journal.db") as db:
        db.execute("UPDATE trades SET entry_time = '2026-12-28T15:30:10.900000+00:00'")
    e.broker_stops.forget(A)
    tick(e)
    t = letzter_trade(e)
    assert (t["status"], t["exit_price"], t["exit_price_source"]) == ("closed", 130.0, "broker"), t
    print("OK Z1: Orders werden trotz abgeschnittener Sekunden wiedergefunden")


# ================================================================ Umbenannte Abfragen: alte und neue Fassung der Schnittstelle
def test_p1_nur_noch_die_neuen_pfade():
    """Trading 212 schaltet /equity/portfolio und /equity/account/* ab. Kauf, Stop und Verkauf muessen weiterlaufen."""
    for code in (404, 410):
        b = broker(); b.abgeschaltet = {p: code for p in ALTE_PFADE}
        e, o = bot(b, wl=NUR_A)
        r = tick(e)
        assert r == "ok" and im_journal(e) == b.bestand(A) == 1.53 and len(b.stops()) == 1, (code, r, mengen(b))
        assert e.client.get_account_currency() == "EUR" and abs(e.state.account_cash["free"] - b.cash) < 1e-6
        b.kurs[A] = journal(e)[0]["stop_loss"] - 0.01
        tick(e)
        assert not journal(e) and b.bestand(A) == 0 and letzter_trade(e)["exit_price"] == b.kurs[A]
        assert [b.zaehler[("GET", p)] for p in ALTE_PFADE] == [1, 1, 1], b.zaehler
    print("OK P1: gibt es die alten Pfade nicht mehr (404 oder 410), laeuft alles ueber die neuen. Gefragt wird nur einmal")


def test_p2_beide_fassungen_sagen_dasselbe():
    ergebnis = []
    for weg in (NEUE_PFADE, ALTE_PFADE):
        b = broker(); b.von_hand_kaufen(A, 2.0); b.kurs[A] += 10.0
        b.abgeschaltet = {p: 404 for p in weg}
        c = client(b)
        g, p, info = c.get_account_cash(), c.get_position(A), c.get_account_info()
        ergebnis.append([[round(x, 6) for x in (g.free, g.total, g.invested, g.ppl, g.result, p.quantity, p.average_price, p.current_price, p.ppl)],
                         p.ticker, info["currencyCode"]])
        assert g.ppl == p.ppl == 16.0 and g.result == 12.5 and p.average_price == KURS[A] and p.current_price == KURS[A] + 10.0
        assert abs(g.free + g.invested + g.ppl - g.total) < 1e-6
    assert ergebnis[0] == ergebnis[1], ergebnis
    print("OK P2: Kontostand, Gewinn, Einstand und Waehrung sind in beiden Fassungen gleich")


def test_p3_umschalten_mitten_im_trade():
    b = broker(); e, o = bot(b, wl=NUR_A); tick(e)
    assert im_journal(e) == 1.53
    for weg in (ALTE_PFADE, NEUE_PFADE, ALTE_PFADE):  # der gemerkte Pfad faellt spaeter auch aus: wieder der andere
        b.abgeschaltet = {p: 404 for p in weg}
        for _ in range(2):
            assert tick(e) == "ok" and im_journal(e) == b.bestand(A) == 1.53 and len(b.stops()) == 1
    b.abgeschaltet = {p: 404 for p in ALTE_PFADE + NEUE_PFADE}
    for _ in range(5):                                # gar keine Auskunft: nichts tun, vor allem den Trade nicht schliessen
        assert "404" in tick(e)
    assert len(b.posts) == 2 and im_journal(e) == 1.53
    b.abgeschaltet = {}
    assert tick(e) == "ok" and im_journal(e) == 1.53
    print("OK P3: Wechsel im laufenden Trade, auch zurueck. Gibt es keinen der Pfade, bleibt alles, wie es ist")


def test_p4_andere_fehler_schalten_nicht_um():
    for was in ("502", "timeout", httpx.Response(401, text=""), httpx.Response(403, text="")):
        b = broker(); c = client(b)
        b.bei_get = lambda pfad, n: was if pfad in ALTE_PFADE else None
        for abfrage in (c.get_account_cash, c.get_portfolio, c.get_account_info):
            try:
                abfrage()
                raise SystemExit(f"{was}: der Fehler wurde verschluckt")
            except Trading212ApiError:
                pass
        assert not any(pfad in NEUE_PFADE for _, pfad in b.zaehler), b.zaehler
    print("OK P4: nur 404 und 410 heissen \"gibt es nicht mehr\", jeder andere Fehler bleibt ein Fehler")


def test_p4b_kontonummer_und_waehrung_mit_einer_abfrage():
    """/equity/account/info ist nur alle 30 Sekunden erlaubt (HTTP 429). Beim Programmstart braucht der Bot die Kontonummer und die Waehrung.
    Vorher fragte er zweimal, und die erste Order wartete eine halbe Minute."""
    for weg in (NEUE_PFADE, ALTE_PFADE):
        b = broker(); b.abgeschaltet = {p: 404 for p in weg}
        c = client(b)
        assert c.get_account_info()["id"]
        vorher = dict(b.zaehler)
        assert c.get_account_currency() == "EUR" and dict(b.zaehler) == vorher, b.zaehler
    b = broker(); c = client(b)                       # eine Antwort ohne Waehrung merkt er sich nicht als Waehrung
    b.bei_get = lambda pfad, n: httpx.Response(200, json={"id": 1}) if n == 1 else None
    assert c.get_account_info()["id"] == 1 and c.get_account_currency() == "EUR" and sum(b.zaehler.values()) == 2, b.zaehler
    print("OK P4b: Kontonummer und Waehrung kommen aus einer Abfrage")


def test_p5_unlesbares_depot_heisst_nicht_verkauft():
    """Kommt statt der Positionen eine leere oder fremde Antwort, darf der Bot den Trade nicht als "Position weg" schliessen."""
    for inhalt in (b"", b"{}", b'[{"quantity": 1.53, "currentPrice": 124.3}]', b'[{"ticker": "AAA_US_EQ", "currentPrice": 124.3}]',
                   b'[{"instrument": {"ticker": "AAA_US_EQ"}, "quantity": null}]'):
        b = broker(); e, o = bot(b, wl=NUR_A); tick(e)
        b.bei_get = lambda pfad, n: httpx.Response(200, content=inhalt) if pfad == "/equity/portfolio" else None
        for _ in range(6):
            tick(e)
        assert im_journal(e) == b.bestand(A) == 1.53 and len(b.posts) == 2, f"Antwort {inhalt}: im Journal {im_journal(e)}, im Depot 1.53"
        b.bei_get = lambda pfad, n: None
        assert tick(e) == "ok" and im_journal(e) == 1.53
    print("OK P5: eine unlesbare Antwort zaehlt nicht als leeres Depot")


def test_p6_halber_kontostand_ist_ein_fehler():
    """Fehlt das freie Geld oder der Gesamtwert, darf daraus keine Null werden: Mit 0 Euro Bargeld hielte der ETF-Modus seinen Anteil fuer
    doppelt so gross und verkaufte. Eine echte Null ist in Ordnung."""
    neu = {"cash": {"availableToTrade": 5.0}, "totalValue": 9.0}
    for pfad, inhalt in ((ALTE_PFADE, {}), (ALTE_PFADE, []), (ALTE_PFADE, {"free": 10.0}), (ALTE_PFADE, {"total": 10.0}),
                         (ALTE_PFADE, {"free": None, "total": 10.0}), (ALTE_PFADE, {"free": "viel", "total": 10.0}),
                         (NEUE_PFADE, {"cash": {}, "totalValue": 9.0}), (NEUE_PFADE, {"cash": {"availableToTrade": 5.0}})):
        b = broker(); c = client(b)
        b.abgeschaltet = {} if pfad is ALTE_PFADE else {p: 404 for p in ALTE_PFADE}
        b.bei_get = lambda p, n: httpx.Response(200, json=inhalt) if p in ("/equity/account/cash", "/equity/account/summary") else None
        try:
            raise SystemExit(f"{inhalt}: wurde als Kontostand genommen: {c.get_account_cash()}")
        except Trading212ApiError:
            pass
    for inhalt, frei, gesamt in (({"free": 0.0, "total": 0.0}, 0.0, 0.0), ({"free": 0, "total": 7.5}, 0.0, 7.5), (neu, 5.0, 9.0)):
        b = broker(); c = client(b)
        b.bei_get = lambda p, n: httpx.Response(200, json=inhalt) if p == "/equity/account/cash" else None
        g = c.get_account_cash()
        assert (g.free, g.total, g.invested, g.ppl) == (frei, gesamt, 0.0, 0.0), g
    print("OK P6: ein halber Kontostand ist ein Fehler, keine Null")


# ================================================================ Order-Historie: Wer hat wie viel verkauft?
def test_h1_orders_laut_historie():
    class Historie:
        def __init__(self, inhalt): self.inhalt = inhalt
        def get_order_history(self, limit=50): return self.inhalt

    def order(nr, menge, ausgefuehrt, wann, verpackt, **felder):
        o = {"id": nr, "ticker": A, "quantity": menge, "side": "SELL" if menge < 0 else "BUY", "status": "FILLED", "filledQuantity": ausgefuehrt,
             "createdAt": f"2026-12-28T10:{wann:02d}:00Z", **felder}
        return {"order": o, "fill": {"quantity": ausgefuehrt, "price": 100.0 + nr}} if verpackt else {**o, "fillPrice": 100.0 + nr}

    um = lambda minute: datetime(2026, 12, 28, 10, minute, tzinfo=timezone.utc).timestamp()
    for verpackt in (True, False):
        liste = [order(7, -2.0, -2.0, 30, verpackt), order(6, 3.0, 3.0, 25, verpackt), order(5, -4.0, -1.5, 20, verpackt, status="CANCELLED"),
                 order(4, -1.0, 0.0, 15, verpackt, status="CANCELLED"), order(3, -9.0, -9.0, 14, verpackt, ticker="ZZZ_US_EQ"),
                 order(2, -1.0, -1.0, 5, verpackt)]
        for inhalt in ({"items": liste}, {"data": liste}, liste):
            c = Historie(inhalt)
            sicht = [(a.order_id, a.menge, bestellt, wann) for a, bestellt, wann in orders_laut_historie(c, A, um(10))[0]]
            assert sicht == [("7", 2.0, -2.0, um(30)), ("6", 3.0, 3.0, um(25)), ("5", 1.5, -4.0, um(20))], sicht
            assert [a.order_id for a, *_ in orders_laut_historie(c, A, um(0), {"7", "5"})[0]] == ["6", "2"]
            assert orders_laut_historie(c, A, um(40)) == ([], True)
    # Mehr als 50 gibt es nicht auf einmal: Reicht das bis zum gefragten Zeitpunkt zurueck?
    voll = Historie({"items": [order(100 - i, -1.0, -1.0, 59 - i, True) for i in range(50)]})      # aelteste um 10:10 Uhr
    assert orders_laut_historie(voll, A, um(11))[1] is True and orders_laut_historie(voll, A, um(5))[1] is False
    for kaputt in ({}, {"items": None}, "", None):
        try:
            orders_laut_historie(Historie(kaputt), A, 0.0)
            raise SystemExit(f"{kaputt!r} zaehlte als leere Historie")
        except Trading212ApiError:
            pass
    print("OK H1: Historie je Titel: ausgefuehrte Menge, bestellte Menge mit Vorzeichen, Zeitpunkt, neueste zuerst")


def test_h2_order_aus_der_app_ist_nie_unsere():
    """Jede Order nennt ihre Herkunft (initiatedFrom, gemessen 2026-12-28). Gleiche Menge, gleicher Preis, gleiche Zeit: Kam sie aus der App,
    ist es trotzdem nicht die, die der Bot sucht. Fehlt das Feld, zaehlt wie bisher der Rest."""
    b = broker(); c = client(b)
    b.von_hand_kaufen(A, 5.0); b.von_hand_verkaufen(A, 2.0)
    assert order_ausgang(c, ticker=A, menge=-2.0, nur_ausgefuehrt=True) is None
    assert [von_mensch(a.eintrag) for a, *_ in orders_laut_historie(c, A, 0.0)[0]] == [True], "steht aber mit seiner Herkunft in der Historie"
    c.place_market_order(A, -2.0); Uhr.vor(1)
    assert order_ausgang(c, ticker=A, menge=-2.0, nur_ausgefuehrt=True).menge == 2.0
    grund = {"ticker": A, "type": "MARKET", "quantity": 2.0, "createdAt": "2026-12-28T10:00:00Z"}
    for herkunft, mensch, passt in (("API", False, "yes"), ("IOS", True, "no"), ("ANDROID", True, "no"), ("WEB", True, "no"), ("SYSTEM", True, "no"),
                                    ("", None, "yes"), (None, None, "yes")):
        o = {**grund, "initiatedFrom": herkunft}
        assert von_mensch(o) is mensch and von_mensch({"order": o}) is mensch, herkunft
        assert Trading212Client._order_matches(o, "MARKET", {"ticker": A, "quantity": 2.0}, 0.0) == passt, herkunft
    assert von_mensch(grund) is None
    print("OK H2: eine Order aus der App oder von der Webseite gilt nie als die des Bots")


if __name__ == "__main__":
    wahl = sys.argv[1:]
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn) and (not wahl or any(name.startswith(w) for w in wahl)):
            fn()
    print("ALLE TESTS ZUR API VON TRADING 212 BESTANDEN")
