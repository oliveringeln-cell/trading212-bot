"""Tests ganzer Ablaeufe: Kauf, Stop, Verkauf, Absturz, Neustart, Netzausfall. Jeder Test stellt einen Ablauf nach, bei dem
der Bot vorher doppelt gekauft, eine Position vergessen oder zu viel verkauft hat (Funde aus der Pruefung von PR #8).
Echter Client, echte Engine, nur Trading 212 ist nachgebaut (tests/nachbau_t212.py). Kein Netz, kein Konto.
Start:  python tests/test_ablaeufe.py             alle Tests
        python tests/test_ablaeufe.py test_n01    nur Tests, deren Name so beginnt"""
import contextlib, json, os, sqlite3, sys, threading, time
from types import SimpleNamespace

import httpx
import pandas as pd

from nachbau_t212 import (A, B, ECHTES_SLEEP, KURS, MELDUNGEN, SET, WL, Absturz, Uhr, be, bot, broker, gesperrt, im_journal, iso,
                          journal, kerzen, letzter_trade, tick)
from app.config import load_json, load_settings
from app.kalender import us_offen, vorheriger_handelstag
from app.state import BotStatus
from app.trading212_client import OrderStatusUnknownError, Trading212ApiError, order_ausgang

NUR_A = WL[:1]                                        # Watchlist mit nur einem Titel


def eigene(ordner, inhalt):
    """Ein Mensch bestaetigt Stuecke als seine eigenen (data/eigene_bestaende.json). Gespeichert "jetzt" nach der virtuellen Uhr."""
    datei = ordner / "eigene_bestaende.json"
    datei.write_text(inhalt if isinstance(inhalt, str) else json.dumps(inhalt), encoding="utf-8")
    os.utime(datei, (time.time(), time.time()))


def titel_der_meldungen():
    return [m[0] for m in MELDUNGEN]


def stirbt(e, stelle):
    """Laesst den Bot-Prozess beim naechsten Kauf an einer bestimmten Stelle sterben."""
    limit, eintrag = e.client.place_limit_order, e.journal.log_entry

    def tot(*a, **k):
        raise Absturz(stelle)

    def danach(fn):
        def wrapper(*a, **k):
            fn(*a, **k)
            raise Absturz(stelle)
        return wrapper
    if stelle == "vor dem Senden":
        e.client.place_limit_order = tot
    elif stelle == "direkt nach dem Senden":           # die Order-ID kennt der Bot noch nicht
        e.client.place_limit_order = danach(limit)
    elif stelle == "beim Warten auf die Ausfuehrung":
        e.client.get_position = tot
    elif stelle == "vor dem Journal-Eintrag":
        e.journal.log_entry = tot
    elif stelle == "nach dem Journal-Eintrag":
        e.journal.log_entry = danach(eintrag)
    try:
        e._tick(e.TEST_SET)
    except Absturz:
        return
    raise SystemExit(f"der Bot haette hier sterben muessen: {stelle}")


@contextlib.contextmanager
def nicht_schreibbar(name):
    """Datentraeger voll oder keine Rechte: Die Datei `name` in data/ laesst sich nicht schreiben."""
    echt = os.replace

    def replace(quelle, ziel, *a, **k):
        if os.path.basename(ziel) == name:
            raise OSError(28, "No space left on device")
        return echt(quelle, ziel, *a, **k)
    os.replace = replace
    try:
        yield
    finally:
        os.replace = echt


@contextlib.contextmanager
def journal_gesperrt(ordner):
    """Ein anderes Programm haelt journal.db im Schreibzugriff (z. B. ein Datenbank-Programm mit ungespeicherter Aenderung)."""
    echt = sqlite3.connect
    anderes = echt(ordner / "journal.db", isolation_level=None)
    anderes.execute("BEGIN IMMEDIATE")
    sqlite3.connect = lambda *a, **k: echt(*a, **{**k, "timeout": 0.02})      # sonst wartet SQLite jedes Mal 5 echte Sekunden
    try:
        yield
    finally:
        sqlite3.connect = echt
        anderes.execute("ROLLBACK"); anderes.close()


# ================================================================ Gegenprobe
def test_n00_normalfall():
    """Kaufen, halten, verkaufen ohne jede Stoerung. Das muss mit jeder Schutzregel weiter funktionieren."""
    b = broker(); e, o = bot(b)
    for _ in range(3):
        assert tick(e) == "ok"
    assert [x["type"] for x in b.orders] == ["LIMIT", "STOP"], b.orders
    assert im_journal(e) == b.bestand(A) > 0 and not gesperrt(o)
    t = journal(e)[0]
    b.kurs[A] = t["stop_loss"] - 0.01
    for _ in range(3):
        tick(e)
    assert b.bestand(A) == 0 and len(b.verkaeufe()) == 1
    assert [x["ticker"] for x in journal(e)] == [B] and im_journal(e, B) == b.bestand(B), "danach darf der naechste Titel kommen"
    assert len(b.stops()) == 1 and not gesperrt(o)
    print("OK N0: Normalfall: 1 Kauf, 1 Stop im Markt, 1 Verkauf, Journal und Broker gleich, dann der naechste Titel")


# ================================================================ N1) HTTP 408
def test_n01_http_408_ist_keine_ablehnung():
    """Trading 212 antwortet auf eine Order mit 408 (Zeit abgelaufen), hat sie aber angelegt."""
    b = broker(); e, o = bot(b)
    b.bei_post = lambda x: "408" if len(b.posts) == 1 else None
    tick(e)
    assert len(b.kaeufe()) == 1, f"{len(b.kaeufe())} Kauf-Orders: nach der Limit-Order ging noch eine Marktorder raus"
    assert im_journal(e) == b.bestand(A) > 0, "der Kauf ist angekommen und gehoert ins Journal"

    b = broker(); e, o = bot(b, settings={**SET, "entry_order_type": "market"})
    b.bei_post = lambda x: "408" if x["type"] == "MARKET" else None
    for _ in range(3):
        tick(e)
    assert len(b.kaeufe()) == 1 and im_journal(e) == b.bestand(A) > 0, "auch im Marktorder-Modus nur ein Kauf"
    print("OK N1: 408 gilt als unklar -> beim Broker nachsehen, nie eine zweite Order")


# ================================================================ N5) Harmlose Aussetzer
def test_n05a_verbindungsaufbau_zu_langsam():
    """Schon der Verbindungsaufbau laeuft in die Zeitgrenze: Die Order ging nie raus, das ist kein unklarer Kauf."""
    for art in ("connect_timeout", "pool_timeout"):
        b = broker(); e, o = bot(b, wl=NUR_A)
        b.bei_post = lambda x: art if len(b.posts) == 1 else None
        tick(e)
        assert len(b.posts) == 1 and not b.orders, f"{art}: in diesem Durchlauf kein zweiter Versuch"
        assert not gesperrt(o), f"{art}: gesperrt, obwohl sicher nichts gesendet wurde"
        tick(e)
        assert im_journal(e) == b.bestand(A) > 0, "im naechsten Durchlauf geht es normal weiter"
    print("OK N5a: Verbindung kam nicht zustande -> nichts gesendet, keine Sperre, naechster Durchlauf versucht es neu")


def test_n05b_storno_wird_wiederholt():
    """Limit-Order wird nicht ausgefuehrt, das Storno bekommt EINEN Serverfehler. Vorher blieb die Order im Markt liegen."""
    for art in ("502", "408"):
        b = broker(); e, o = bot(b, wl=NUR_A)
        b.fuellplan = lambda x: []
        b.bei_delete = lambda x, n: art if n == 1 else None
        for _ in range(3):
            tick(e)
        assert not b.offen(), f"{art}: die Kauf-Order liegt noch im Markt"
        assert not gesperrt(o) and b.bestand(A) == 0
    b = broker(); c = b.client()                      # dauerhaft kaputt: nach drei Versuchen ein Fehler, nie ein falsches "ok"
    b.fuellplan = lambda x: []; b.bei_delete = lambda x, n: "502"
    order = c.place_limit_order(A, 1.0, 100.0)
    try:
        c.cancel_order(order.order_id)
        raise SystemExit("das Storno muss einen Fehler melden")
    except Trading212ApiError as exc:
        assert exc.status_code == 502 and b.zaehler[("DELETE", f"/equity/orders/{order.order_id}")] == 3
    print("OK N5b: Storno mit Serverfehler wird bis zu dreimal versucht, bleibt es dabei, kommt ein Fehler")


def test_n05c_abgelehnte_order_ist_nicht_unklar():
    """Der Broker nimmt die Order an und lehnt sie eine Sekunde spaeter ab. Das steht so in der Historie."""
    b = broker(); e, o = bot(b, wl=NUR_A)
    b.fuellplan = lambda x: []
    b.bei_post = lambda x: Uhr.wecker.append((Uhr.mono + 1, lambda: x.update(status="REJECTED")))
    for _ in range(3):
        tick(e)
    assert len(b.posts) == 1 and b.bestand(A) == 0, b.posts
    assert not gesperrt(o), "eine klar abgelehnte Order darf die Einstiege nicht sperren"
    print("OK N5c: Order angenommen, dann abgelehnt -> sicher nichts gekauft, keine Sperre")


def test_n05d_historie_richtig_lesen():
    """Was wurde aus der Order? Die Antwort muss in alter und neuer Fassung der API stimmen und darf nie geraten sein."""
    class Historie:
        def __init__(self, *eintraege):
            self.liste = {"items": list(eintraege)}
        def get_order_history(self, limit=20):
            return self.liste

    def neu(status, stueck, menge=2.0, seite="BUY", **mehr):
        return {"order": {"id": 7, "ticker": A, "quantity": menge, "side": seite, "type": "LIMIT", "status": status,
                          "filledQuantity": stueck, "createdAt": iso(), **mehr}, "fill": {}}
    alt = {"id": 7, "ticker": A, "orderedQuantity": 2.0, "filledQuantity": 2.0, "type": "MARKET", "status": "FILLED", "dateCreated": iso()}
    jetzt = time.time()
    such = dict(ticker=A, menge=2.0, seit=jetzt - 60, bis=jetzt + 60)          # ohne Order-ID: Titel, Menge, Zeit
    for wie in (dict(order_id="7"), such):
        assert order_ausgang(Historie(alt), **wie).menge == 2.0
        assert order_ausgang(Historie(neu("FILLED", 2.0)), **wie).menge == 2.0
        assert order_ausgang(Historie(neu("CANCELLED", 0.5)), **wie).menge == 0.5, "erst teilweise gekauft, dann storniert"
        assert order_ausgang(Historie(neu("CANCELLED", 0.0)), **wie).menge == 0
        assert order_ausgang(Historie(neu("REJECTED", None)), **wie).menge == 0
        assert order_ausgang(Historie(neu("NEW", 0.0)), **wie) is None, "noch unterwegs ist kein Ergebnis"
        assert order_ausgang(Historie(), **wie) is None
    assert order_ausgang(Historie(neu("FILLED", 2.0)), order_id="8") is None
    for falsch in (neu("FILLED", 2.0, menge=2.5), neu("FILLED", 2.0, seite="SELL"), neu("FILLED", 2.0, ticker=B),
                   neu("FILLED", 2.0, createdAt=iso(jetzt - 300)), neu("FILLED", 2.0, createdAt=iso(jetzt + 300)),
                   neu("FILLED", 2.0, createdAt=None)):
        assert order_ausgang(Historie(falsch), **such) is None, falsch
    kaputt = Historie(); kaputt.liste = {"seltsam": True}
    try:
        order_ausgang(kaputt, order_id="7")
        raise SystemExit("unlesbare Historie muss ein Fehler sein, nicht 'steht nicht drin'")
    except Trading212ApiError:
        pass
    print("OK N5d: Historie: gekauft, teilweise gekauft, storniert, abgelehnt, noch offen, fremde Order, unlesbar")


# ================================================================ N2) Kaufsperre VOR dem Senden, Kauf nie vergessen (auch Punkt 8)
def test_n02a_absturz_mitten_im_kauf():
    """Der Prozess stirbt nach dem Senden (Fenster zu, Strom weg) und startet neu. Vorher: derselbe Titel wird noch einmal gekauft."""
    b = broker(); e, o = bot(b); tick(e)
    soll = journal(e)[0]                              # so sieht der Eintrag aus, wenn nichts passiert
    felder = ("quantity", "entry_price", "stop_loss", "initial_stop_loss", "take_profit", "signal_price", "atr_at_entry",
              "fx_rate", "yf_symbol", "t212_entry_order_id")
    for stelle in ("direkt nach dem Senden", "beim Warten auf die Ausfuehrung", "vor dem Journal-Eintrag", "nach dem Journal-Eintrag"):
        for dauer in (0.5, 12.0):                     # so lange braucht der Broker fuer die Ausfuehrung
            if dauer > 1 and "Journal" in stelle:
                continue
            b = broker(); e, o = bot(b)
            b.fuellplan = lambda x: [(dauer if len(b.kaeufe()) == 1 else 8.0, abs(x["quantity"]))]
            stirbt(e, stelle)
            Uhr.vor(15)                               # Bot-starten.command: Neustart nach 15 s
            e, _ = bot(b, o)
            for _ in range(3):
                tick(e)
            wo = f"Absturz {stelle}, Ausfuehrung nach {dauer:g} s"
            assert len(b.kaeufe()) == 1, f"{wo}: {len(b.kaeufe())} Kauf-Orders"
            assert b.hat() == [A] and im_journal(e) == b.bestand(A), f"{wo}: Journal {im_journal(e)}, Broker {b.bestand(A)}"
            t = journal(e)[0]
            assert {k: t[k] for k in felder} == {k: soll[k] for k in felder}, f"{wo}: {t}"
            assert len(b.stops()) == 1, f"{wo}: kein Stop im Markt"
            assert not gesperrt(o), f"{wo}: Sperre muss sich loesen, sobald der Kauf im Journal steht"
            assert any("nachgetragen" in m for m in titel_der_meldungen()) == (stelle != "nach dem Journal-Eintrag"), MELDUNGEN
    print("OK N2a: Absturz nach dem Senden -> Kauf wird nachgetragen, mit Stop und Ziel wie geplant, kein zweiter Kauf")


def test_n02b_absturz_direkt_vor_dem_senden():
    """Ging die Order noch raus oder nicht? Das kann der Bot nicht wissen. Also: gesperrt bleiben und melden."""
    b = broker(); e, o = bot(b)
    stirbt(e, "vor dem Senden")
    e, _ = bot(b, o)
    for _ in range(3):
        tick(e)
    assert not b.posts and gesperrt(o) and not MELDUNGEN, "in den ersten Minuten sieht der Bot erst selbst nach"
    for _ in range(6):
        tick(e)
    assert not b.posts and titel_der_meldungen() == ["Trading212-Bot: Einstiege gesperrt"], MELDUNGEN
    (o / "order_unklar.json").unlink()                # der Mensch hat nachgesehen: nichts da
    tick(e)
    assert im_journal(e) == b.bestand(A) > 0 and not gesperrt(o)
    print("OK N2b: Absturz direkt vor dem Senden -> gesperrt, eine Meldung, nach der Freigabe geht es weiter")


def test_n02c_nach_dem_absturz_wartet_die_order_noch():
    """Die Limit-Order liegt nach dem Neustart noch unausgefuehrt beim Broker."""
    b = broker(); e, o = bot(b)
    b.fuellplan = lambda x: [] if len(b.kaeufe()) == 1 else [(0.5, abs(x["quantity"]))]
    stirbt(e, "beim Warten auf die Ausfuehrung")
    Uhr.vor(15)
    e, _ = bot(b, o)
    tick(e)
    assert b.orders[0]["status"] == "CANCELLED" and len(b.kaeufe()) == 1, "erst stornieren, im selben Durchlauf nichts Neues kaufen"
    tick(e); tick(e)
    assert len(b.kaeufe()) == 2 and b.hat() == [A] and im_journal(e) == b.bestand(A) and not gesperrt(o)
    assert not [x for x in b.offen() if x["quantity"] > 0]
    print("OK N2c: Limit-Order wartet nach dem Neustart noch -> storniert, danach normal weiter")


def test_n02d_journal_gesperrt():
    """Gekauft, aber das Journal laesst sich nicht beschreiben. Vorher: kein Stop, und in jedem Durchlauf ein neuer Kauf."""
    b = broker(); e, o = bot(b)
    with journal_gesperrt(o):
        for _ in range(3):
            tick(e)
        assert len(b.kaeufe()) == 1, f"{len(b.kaeufe())} Kauf-Orders"
        assert gesperrt(o) and not journal(e)
        assert len(b.stops()) == 1, "die Position muss trotzdem einen Stop im Markt haben"
        assert titel_der_meldungen().count("Trading212-Bot: Journal nicht beschreibbar") == 1, MELDUNGEN
    tick(e); tick(e)
    assert len(b.kaeufe()) == 1 and im_journal(e) == b.bestand(A) > 0 and not gesperrt(o)
    assert len(b.stops()) == 1 and len([x for x in b.orders if x["type"] == "STOP"]) == 1, "derselbe Stop, kein zweiter"
    print("OK N2d: Journal gesperrt -> Stop trotzdem im Markt, kein zweiter Kauf, Eintrag wird nachgeholt")


def test_n02e_sperre_nicht_speicherbar_heisst_nicht_kaufen():
    """Datentraeger voll: Der Bot koennte sich den Kauf nicht merken. Auch eine alte Freigabe ("gesperrt": false) aendert nichts."""
    for alt in (None, {"gesperrt": False, "ticker": "ALT_US_EQ", "grund": "vom Menschen freigegeben"}):
        b = broker(); e, o = bot(b)
        if alt:
            (o / "order_unklar.json").write_text(json.dumps(alt), encoding="utf-8")
        b.bei_post = lambda x: "weg" if len(b.posts) == 1 else None
        with nicht_schreibbar("order_unklar.json"):
            for _ in range(3):
                tick(e)
            assert not b.posts, "Kauf gesendet, obwohl die Sperre nicht gespeichert werden konnte"
            assert titel_der_meldungen() == ["Trading212-Bot: Kauf nicht möglich"], MELDUNGEN
        b.bei_post = lambda x: None
        tick(e)
        assert im_journal(e) == b.bestand(A) > 0 and not gesperrt(o), "Platz ist wieder da: es geht normal weiter"
    print("OK N2e: Sperre nicht speicherbar -> gar nicht erst kaufen, eine Meldung")


def test_n02f_alte_freigabe_hebelt_nichts_aus():
    b = broker(); e, o = bot(b)
    (o / "order_unklar.json").write_text(json.dumps({"gesperrt": False, "ticker": "ALT_US_EQ"}), encoding="utf-8")
    b.bei_post = lambda x: "weg" if len(b.posts) == 1 else None
    for _ in range(3):
        tick(e)
    assert len(b.posts) == 1 and gesperrt(o), "nach dem unklaren Kauf darf auch der naechste Titel nicht gekauft werden"
    print("OK N2f: eine alte Freigabe in der Datei gilt nicht fuer den naechsten Kauf")


# ================================================================ N3) Gekauft trotz Storno, Teilausfuehrung
def test_n03a_storno_und_trotzdem_gekauft():
    """Doku von Trading 212: Ein Storno ist nicht garantiert. Und "nicht gefunden" kann auch "schon ausgefuehrt" heissen."""
    for art in ("bestaetigt, aber zu spaet", "Antwort fehlt, dann 404"):
        for verzug in (0.0, 2.0, 8.0):                # so viele Sekunden hinkt das Depot hinterher
            b = broker(); e, o = bot(b)
            erste = lambda x: x is not None and x["id"] == 5001
            b.fuellplan = lambda x: [] if erste(x) else [(0.5, abs(x["quantity"]))]

            def fuellen(x):
                b.verzug = verzug; b.fuelle(x, x["quantity"]); b.verzug = 0.0

            def bei_delete(x, n):
                if not erste(x):
                    return None
                if art.startswith("bestaetigt"):
                    fuellen(x)
                    return "zu_spaet"
                if n == 1:
                    Uhr.wecker.append((Uhr.mono + 16.4, lambda: fuellen(x)))      # kurz vor dem zweiten Versuch
                    return "timeout"
            b.bei_delete = bei_delete
            for _ in range(3):
                tick(e)
            wo = f"Storno {art}, Depot {verzug:g} s verspaetet"
            assert b.hat() == [A] and len(b.kaeufe()) == 1, f"{wo}: Broker {b.hat()}, {len(b.kaeufe())} Kaeufe"
            assert im_journal(e) == b.bestand(A) and len(b.stops()) == 1 and not gesperrt(o), f"{wo}: Journal {im_journal(e)}"
    print("OK N3a: trotz Storno gekauft -> erkannt, im Journal, mit Stop, kein zweiter Titel")


def test_n03b_teilausfuehrung_und_storno_scheitert():
    """Erst 0,5 Stueck gekauft, der Rest laesst sich nicht stornieren. Vorher wurde er spaeter gekauft und gehoerte niemandem."""
    for rest_wird_gekauft in (True, False):
        b = broker(); e, o = bot(b, wl=NUR_A)
        b.fuellplan = lambda x: ([(1.0, 0.5)] + ([(160.0, x["quantity"] - 0.5)] if rest_wird_gekauft else [])
                                 if x["quantity"] > 0 else [(0.5, abs(x["quantity"]))])
        b.bei_delete = lambda x, n: "502" if x["quantity"] > 0 and n <= 6 else None
        tick(e)
        assert im_journal(e) == 0.5 == b.bestand(A), "der gekaufte Teil gehoert sofort ins Journal"
        assert gesperrt(o), "solange der Rest im Markt liegt, darf nichts anderes gekauft werden"
        for _ in range(5):
            tick(e)
        assert not [x for x in b.offen() if x["quantity"] > 0]
        assert im_journal(e) == b.bestand(A) == (1.53 if rest_wird_gekauft else 0.5), f"Journal {im_journal(e)}, Broker {b.bestand(A)}"
        assert [abs(x["quantity"]) for x in b.stops()] == [b.bestand(A)], "der Stop muss alles abdecken"
        assert not gesperrt(o)
        b.kurs[A] = journal(e)[0]["stop_loss"] - 0.01
        tick(e); tick(e)
        assert b.bestand(A) == 0 and not journal(e), "beim Ausstieg darf nichts liegen bleiben"
    print("OK N3b: Teil gekauft, Rest nicht stornierbar -> Teil im Journal, gesperrt, Rest wird nachgetragen oder storniert")


# ================================================================ N3) Bestand beim Broker gegen Journal (auch Punkt 9)
def test_n03c_unbekannte_stuecke_sperren_und_werden_gemeldet():
    """In einem Titel der Watchlist liegt beim Broker mehr als im Journal: verpasster Kauf oder von Hand gekauft."""
    b = broker(); e, o = bot(b)
    b.von_hand_kaufen(B, 2.0)
    tick(e)
    assert not b.posts, "sofort nichts Neues kaufen"
    assert not MELDUNGEN and not gesperrt(o), "gemeldet wird erst, wenn es im zweiten Durchlauf noch so ist"
    for _ in range(9):
        tick(e)
    assert not b.posts and gesperrt(o)
    assert len(MELDUNGEN) == 1 and '{"BBB_US_EQ": 2.0}' in MELDUNGEN[0][1], MELDUNGEN
    e, _ = bot(b, o)
    tick(e)
    assert not b.posts, "die Sperre gilt auch nach einem Neustart"
    eigene(o, {B: 2.0})                               # der Mensch: "gehoert mir"
    tick(e)
    assert not gesperrt(o) and not b.posts, "einen Durchlauf lang nur schauen: Erst zwei ohne unbekannte Stuecke zaehlen"
    tick(e)
    assert not gesperrt(o) and im_journal(e) == b.bestand(A) > 0, "danach handelt der Bot normal weiter"
    b.von_hand_kaufen(B, 1.0)                         # es kommt noch etwas dazu: Jetzt zaehlt nur, was darueber hinausgeht
    tick(e); tick(e)
    assert gesperrt(o) and '{"BBB_US_EQ": 3.0}' in MELDUNGEN[-1][1], MELDUNGEN[-1]
    b.kurs[A] = journal(e)[0]["stop_loss"] - 0.01     # offene Trades werden trotz Sperre weiter verwaltet
    tick(e)
    assert b.bestand(A) == 0 and b.bestand(B) == 3.0, "verkauft wird nur, was dem Bot gehoert"
    print("OK N3c: unbekannte Stuecke -> nichts kaufen, Sperre und Meldung, mit 'gehoert mir' geht es weiter")


def test_n03d_kein_kauf_in_titeln_mit_eigenen_stuecken():
    b = broker(); e, o = bot(b)
    b.von_hand_kaufen(A, 2.0); eigene(o, {A: 2.0})
    for _ in range(3):
        tick(e)
    assert b.bestand(A) == 2.0 and im_journal(e, B) == b.bestand(B) > 0 and not MELDUNGEN[2:], (b.pos, MELDUNGEN)
    print("OK N3d: eigene Stuecke in A -> der Bot laesst A in Ruhe und handelt den naechsten Titel")


def test_n03e_liste_der_eigenen_bestaende_unlesbar():
    for inhalt in ('{"AAA_US_EQ": 2,0}', '{"AAA_US_EQ": "zwei"}', "[]", ""):
        b = broker(); e, o = bot(b)
        b.von_hand_kaufen(A, 2.0); eigene(o, inhalt)
        for _ in range(4):
            tick(e)
        assert not b.posts and gesperrt(o), f"{inhalt!r}: im Zweifel gilt nichts als bestaetigt"
        assert titel_der_meldungen().count("Trading212-Bot: eigene_bestaende.json unlesbar") == 1, MELDUNGEN
        eigene(o, {A: 2})
        tick(e); tick(e)                              # erst zwei Durchlaeufe ohne unbekannte Stuecke zaehlen
        assert not gesperrt(o) and b.hat() == [A, B]
    print("OK N3e: Liste der eigenen Bestaende unlesbar -> gilt nicht, eine Meldung")


def test_n03f_von_hand_gekauft_waehrend_der_bot_rechnet():
    """Zwischen Durchlauf-Beginn und Kauf liegen bis zu einer Minute. Der Bot sieht direkt vor dem Kauf noch einmal ins Depot."""
    for titel in (A, B):
        b = broker(); e, o = bot(b)

        def kurs(sym, tf, period=None, timeout_seconds=20):
            if tf == "5m" and not b.bestand(titel):
                b.von_hand_kaufen(titel, 1.0)
            return kerzen(sym, tf, period, timeout_seconds)
        be.fetch_candles = kurs
        tick(e)
        assert not b.posts, f"{titel} wurde gerade von Hand gekauft, der Bot kauft trotzdem"
    b = broker(); e, o = bot(b, wl=NUR_A)             # Depot direkt vor dem Kauf nicht abrufbar: nicht blind kaufen
    b.bei_get = lambda pfad, n: "502" if pfad == "/equity/portfolio" and n == 2 else None
    tick(e)
    assert not b.posts and not gesperrt(o)
    tick(e)
    assert im_journal(e) == b.bestand(A) > 0
    # Im Depot liegen Stuecke, von denen der Bot nichts weiss, und es kommt jedes Mal leer an. Der Kontostand verraet sie: nicht kaufen
    b = broker(); b.von_hand_kaufen(A, 1.0); e, o = bot(b, wl=NUR_A)
    b.bei_get = lambda pfad, n: httpx.Response(200, json=[]) if pfad == "/equity/portfolio" else None
    for _ in range(4):
        tick(e)
    assert not b.posts and not gesperrt(o), b.posts
    b.bei_get = lambda pfad, n: None
    tick(e); tick(e)
    assert not b.posts and gesperrt(o), (b.posts, MELDUNGEN)
    print("OK N3f: Depot wird direkt vor dem Kauf noch einmal geprueft, auch gegen den Kontostand")


# ================================================================ N6) "Bewusst behalten" fuehrte zum Doppelkauf
def test_n06_position_behalten_und_sperre_geloescht():
    """Unklarer Kauf, der Mensch behaelt die Position und loescht die Sperre (so stand es in betrieb.md)."""
    b = broker(); e, o = bot(b)
    b.bei_post = lambda x: "timeout" if len(b.posts) == 1 else None
    b.bei_get = lambda pfad, n: "502" if pfad == "/equity/orders" and len(b.posts) == 1 else None
    tick(e)
    assert gesperrt(o) and b.bestand(A) > 0 and not journal(e)
    (o / "order_unklar.json").unlink()
    for _ in range(3):
        tick(e)
    assert len(b.kaeufe()) == 1, f"{len(b.kaeufe())} Kaeufe: derselbe Titel wurde noch einmal gekauft"
    assert gesperrt(o) and "eigene_bestaende.json" in MELDUNGEN[-1][1], "die Meldung sagt, was jetzt zu tun ist"
    eigene(o, {A: b.bestand(A)})
    b.bei_get = lambda pfad, n: None
    tick(e); tick(e)                                  # erst zwei Durchlaeufe ohne unbekannte Stuecke zaehlen
    assert not gesperrt(o) and im_journal(e, B) == b.bestand(B) > 0 and im_journal(e, A) == 0
    print("OK N6: Position behalten -> kein Doppelkauf, nach 'gehoert mir' geht es mit dem naechsten Titel weiter")


# ================================================================ N9) "Angenommen" ist nicht "ausgefuehrt"
def test_n09a_marktorder_kauf_wartet():
    """Handel ausgesetzt: Die Marktorder ist angenommen, wird aber erst Minuten spaeter ausgefuehrt. Vorher stand sofort ein
    Kauf im Journal, der Abgleich schloss ihn wieder, und danach lag die Position ohne Eintrag und ohne Stop beim Broker."""
    for modus in ("limit", "market"):
        b = broker(); e, o = bot(b, settings={**SET, "entry_order_type": modus})
        b.bei_post = lambda x: "abgelehnt" if x["type"] == "LIMIT" and x["ticker"] == A else None
        b.fuellplan = lambda x: [(300.0 if x["type"] == "MARKET" and x["ticker"] == A and x["quantity"] > 0 else 0.5, abs(x["quantity"]))]
        tick(e)
        assert not journal(e) and b.bestand(A) == 0, f"{modus}: im Journal steht ein Kauf, den es nicht gibt"
        for _ in range(8):
            tick(e)
        assert b.hat() == [B] and im_journal(e, B) == b.bestand(B), f"{modus}: Broker {b.hat()}, Journal {journal(e)}"
        assert len(e.journal.get_trades()) == 1 and not gesperrt(o)
    print("OK N9a: Marktorder wartet -> storniert statt als gekauft eingetragen, danach der naechste Titel")


def test_n09b_kauf_ausgefuehrt_depot_hinkt_hinterher():
    """Storno: "nicht gefunden", die Position ist noch nicht zu sehen. Die Order-Historie weiss schon, dass gekauft wurde."""
    for modus, abgelehnt in (("limit", False), ("limit", True), ("market", False)):
        b = broker(); e, o = bot(b, settings={**SET, "entry_order_type": modus})
        b.verzug = 100.0                              # so lange zeigt das Depot den Kauf nicht
        b.bei_post = lambda x: "abgelehnt" if x["type"] == "LIMIT" and abgelehnt else None
        tick(e)
        assert im_journal(e) == b.bestand(A) > 0, f"{modus}: ausgefuehrt, aber nicht im Journal"
        assert journal(e)[0]["entry_price"] == KURS[A] and not gesperrt(o)
        assert not [m for m in titel_der_meldungen() if "unklar" in m], "kein Fehlalarm"
        b.verzug = 0.0
        for _ in range(3):
            tick(e)
        assert b.hat() == [A] and im_journal(e) == b.bestand(A) and len(b.stops()) == 1
    print("OK N9b: Depot hinkt hinterher -> der Kauf steht trotzdem mit echtem Kurs im Journal")


# ================================================================ N4) Unklarer Verkauf
def verkaufs_posts(b):
    """Alle gesendeten Verkaeufe (ohne Stops), auch solche, die nie angekommen sind."""
    return [x for x in b.posts if x["quantity"] < 0 and x["type"] == "MARKET"]


def gekauft(eigene_stuecke=0.0, **wie):
    """Bot hat A gekauft. Wahlweise haelt ein Mensch zusaetzlich eigene Stuecke desselben Titels."""
    b = broker(); e, o = bot(b, wl=NUR_A, **wie); tick(e)
    assert im_journal(e) == b.bestand(A) > 0
    if eigene_stuecke:
        b.von_hand_kaufen(A, eigene_stuecke); eigene(o, {A: eigene_stuecke})
    MELDUNGEN.clear()
    return b, e, o


def unter_den_stop(b, e):
    b.kurs[A] = round(journal(e)[0]["stop_loss"] - 0.01, 2)


def test_n04a_unklarer_verkauf_wartet_noch():
    """Der Verkauf kommt an, die Antwort fehlt, das Netz ist 80 s weg, die Order wartet (Handel ausgesetzt). Vorher ging im
    naechsten Durchlauf ein zweiter Verkauf raus. Haelt ein Mensch Stuecke desselben Titels, wurden auch die verkauft."""
    for eigene_stuecke in (0.0, 1.53):
        for neustart in (False, True):
            b, e, o = gekauft(eigene_stuecke)
            netz = {"zurueck": 0.0}

            def post(x):
                if x["type"] == "MARKET" and not netz["zurueck"]:
                    netz["zurueck"] = Uhr.mono + 80.0
                    return "timeout"
            b.bei_post = post
            b.bei_get = lambda pfad, n: "timeout" if Uhr.mono < netz["zurueck"] else None
            b.fuellplan = lambda x: [(400.0, abs(x["quantity"]))]
            unter_den_stop(b, e)
            tick(e)
            if neustart:
                e, _ = bot(b, o, wl=NUR_A)
            for _ in range(2):
                tick(e)
            wo = f"eigene Stuecke {eigene_stuecke:g}, Neustart {neustart}"
            assert len(verkaufs_posts(b)) == 1, f"{wo}: {len(verkaufs_posts(b))} Verkaeufe gesendet"
            assert len(journal(e)) == 1, f"{wo}: noch nicht verkauft, also bleibt der Trade offen"
            for _ in range(7):
                tick(e)
            assert b.bestand(A) == eigene_stuecke and len(verkaufs_posts(b)) == 1, f"{wo}: Bestand {b.bestand(A)}"
            assert not journal(e), f"{wo}: verkauft, aber im Journal noch offen"
            z = letzter_trade(e)
            assert z["exit_price"] == b.kurs[A] and z["exit_price_source"] == "broker", f"{wo}: {z['exit_price']}"
            assert z["exit_reason"].startswith("Stop-Loss"), f"{wo}: {z['exit_reason']}"      # der Grund uebersteht den Neustart
    print("OK N4a: unklarer Verkauf wartet noch beim Broker -> kein zweiter, eigene Stuecke bleiben unberuehrt")


def test_n04b_unklarer_verkauf_kam_nie_an():
    """Der Trade bleibt offen und der naechste Durchlauf verkauft. Auch eine Luecke in den Tests von PR #8."""
    b, e, o = gekauft()
    b.bei_post = lambda x: "weg" if x["type"] == "MARKET" and len(verkaufs_posts(b)) == 1 else None
    unter_den_stop(b, e)
    tick(e)
    assert len(journal(e)) == 1 and b.bestand(A) > 0, "unklar heisst nicht verkauft: der Trade bleibt offen"
    assert titel_der_meldungen() == [f"Trading212-Bot: Verkauf {A} unklar - bitte prüfen"], MELDUNGEN
    tick(e)
    assert b.bestand(A) == 0 and not journal(e) and len(b.verkaeufe()) == 1
    assert letzter_trade(e)["exit_price_source"] == "broker" and letzter_trade(e)["exit_reason"].startswith("Stop-Loss")
    print("OK N4b: unklarer Verkauf kam nie an -> Trade bleibt offen, der naechste Durchlauf verkauft")


def test_n04c_verkauft_aber_das_depot_hinkt_hinterher():
    """Die Order-Historie kennt den Verkauf schon, das Depot zeigt noch den alten Bestand (samt eigener Stuecke)."""
    for neustart in (False, True):
        b, e, o = gekauft(1.53)
        weg = {"bis": 0.0}

        def post(x):
            if x["type"] == "MARKET":
                weg["bis"] = Uhr.mono + 80.0
                return "timeout"
        b.bei_post = post
        b.bei_get = lambda pfad, n: "connect" if Uhr.mono < weg["bis"] else None
        b.verzug = 300.0
        unter_den_stop(b, e)
        tick(e)
        if neustart:
            e, _ = bot(b, o, wl=NUR_A)
        for _ in range(3):
            tick(e)
        assert b.bestand(A) == 1.53 and len(verkaufs_posts(b)) == 1, f"Bestand {b.bestand(A)}, {len(verkaufs_posts(b))} Verkaeufe"
        t = letzter_trade(e)
        assert not journal(e) and t["exit_price"] == b.kurs[A] and t["exit_price_source"] == "broker", t
    # Gegenprobe: gleich danach derselbe Titel mit derselben Menge. Der alte Verkauf darf nicht fuer den neuen Trade gelten.
    b, e, o = gekauft()
    alt = journal(e)[0]
    unter_den_stop(b, e)
    tick(e, pause=0)
    assert not journal(e)
    b.von_hand_kaufen(A, alt["quantity"])
    e.journal.log_entry(ticker=A, yf_symbol="AAA", quantity=alt["quantity"], entry_price=100.0, entry_reason="neu", stop_loss=99.0,
                        take_profit=200.0, t212_entry_order_id="1", entry_time=alt["entry_time"])
    assert e._verkauf_lage(journal(e)[0], A, e.TEST_SET) == ("frei", None)
    print("OK N4c: laut Historie schon verkauft -> kein zweiter Verkauf, Journal mit echtem Kurs geschlossen")


def test_n04d_nachsehen_klappt_nicht():
    """Offene Orders nicht abrufbar. Nach einem unklaren Verkauf: nichts senden. Sonst: trotzdem verkaufen, denn ein
    Stop-Loss darf nicht an einer Abfrage scheitern."""
    b, e, o = gekauft()
    b.bei_get = lambda pfad, n: "502" if pfad == "/equity/orders" else None
    unter_den_stop(b, e)
    tick(e)
    assert b.bestand(A) == 0 and not journal(e), "ohne Hinweis auf einen frueheren Verkauf wird verkauft"

    b, e, o = gekauft()
    b.bei_get = lambda pfad, n: "502" if pfad == "/equity/orders" else None
    b.bei_post = lambda x: "timeout" if x["type"] == "MARKET" else None
    b.fuellplan = lambda x: [(300.0, abs(x["quantity"]))]
    unter_den_stop(b, e)
    for _ in range(3):
        tick(e)
    assert len(verkaufs_posts(b)) == 1 and len(journal(e)) == 1, "nach einem unklaren Verkauf erst wieder senden, wenn man nachsehen kann"
    print("OK N4d: offene Orders nicht abrufbar -> nach unklarem Verkauf warten, sonst trotzdem verkaufen")


def test_n09c_verkauf_wartet_oder_wird_verworfen():
    """Der Broker nimmt den Verkauf an, fuehrt ihn aber nicht aus. Vorher stand sofort "verkauft" im Journal, der Stop im
    Markt war storniert, und die Position lag unbeaufsichtigt weiter da."""
    b, e, o = gekauft()                               # a) wird nach 20 s verworfen
    b.fuellplan = lambda x: [] if len(verkaufs_posts(b)) == 1 else [(0.5, abs(x["quantity"]))]
    b.bei_post = lambda x: (Uhr.wecker.append((Uhr.mono + 20.0, lambda: x.update(status="REJECTED")))
                            if x["type"] == "MARKET" and len(verkaufs_posts(b)) == 1 else None)
    unter_den_stop(b, e)
    tick(e)
    assert len(journal(e)) == 1, "angenommen ist nicht ausgefuehrt: der Trade muss offen bleiben"
    assert titel_der_meldungen() == [f"Trading212-Bot: Verkauf {A} wartet"], MELDUNGEN
    tick(e)
    assert b.bestand(A) == 0 and not journal(e) and len(verkaufs_posts(b)) == 2, "verworfen ist eindeutig: neu verkaufen"
    assert letzter_trade(e)["exit_price_source"] == "broker"

    b, e, o = gekauft()                               # b) verworfen, und der Kurs hat sich erholt: Stop muss wieder in den Markt
    b.fuellplan = lambda x: []
    b.bei_post = lambda x: Uhr.wecker.append((Uhr.mono + 20.0, lambda: x.update(status="REJECTED"))) if x["type"] == "MARKET" else None
    unter_den_stop(b, e)
    tick(e)
    b.kurs[A] = KURS[A]
    tick(e); tick(e)
    assert len(journal(e)) == 1 and len(b.stops()) == 1 and len(verkaufs_posts(b)) == 1, "Position da, also auch ein Stop"

    for eigene_stuecke in (0.0, 1.53):                # c) Handel 5 Minuten ausgesetzt
        b, e, o = gekauft(eigene_stuecke)
        b.fuellplan = lambda x: [(300.0, abs(x["quantity"]))]
        unter_den_stop(b, e)
        for _ in range(4):
            tick(e)
            assert len(journal(e)) == 1 and len(verkaufs_posts(b)) == 1, "wartet: offen lassen, nichts nachsenden"
        for _ in range(4):
            tick(e)
        assert b.bestand(A) == eigene_stuecke and not journal(e) and len(verkaufs_posts(b)) == 1
        assert titel_der_meldungen().count(f"Trading212-Bot: Verkauf {A} wartet") == 1, MELDUNGEN
    print("OK N9c: Verkauf angenommen, aber nicht ausgefuehrt -> Trade bleibt offen, kein zweiter Verkauf, Stop kommt zurueck")


def test_n09d_kill_switch_verkauf_wartet():
    """Kill-Switch bei geschlossener Boerse: Die Verkaufs-Order liegt bis zur Eroeffnung beim Broker."""
    b, e, o = gekauft()
    b.fuellplan = lambda x: [(600.0, abs(x["quantity"]))]
    r = e.kill()
    assert r["closed_positions"] == [] and "noch nicht ausgeführt" in r["errors"][0], r
    assert len(journal(e)) == 1, "erst verkauft, dann im Journal schliessen"
    r = e.kill()                                      # noch einmal gedrueckt
    assert len(verkaufs_posts(b)) == 1 and "schon unterwegs" in r["errors"][0], r
    Uhr.vor(700)
    e, _ = bot(b, o, wl=NUR_A)
    tick(e); tick(e)
    assert b.bestand(A) == 0 and not journal(e)
    b, e, o = gekauft(1.53)                           # Netz wackelt, und der Mensch drueckt zweimal
    b.bei_post = lambda x: "timeout"
    b.bei_get = lambda pfad, n: "502" if pfad == "/equity/orders" else None
    b.fuellplan = lambda x: [(100.0, abs(x["quantity"]))]
    e.kill()
    r = e.kill()
    Uhr.vor(200)
    assert len(verkaufs_posts(b)) == 1 and b.bestand(A) == 1.53 and "schon unterwegs" in r["errors"][0], (b.bestand(A), r)
    print("OK N9d: Kill-Switch, Verkauf wartet -> ehrlich gemeldet, Journal erst zu, wenn wirklich verkauft")


def test_n09e_trend_ausstieg_wird_nachgeholt():
    """Der Trend-Ausstieg wird einmal am Tag geprueft. Scheitert der Verkauf dann am Netz, wurde er erst am naechsten Tag wiederholt."""
    b, e, o = gekauft()
    e._get_swing_strategy(SET).trend_exit = lambda df, entry_date=None: (True, "Schluss unter EMA", {})
    b.bei_post = lambda x: "connect_timeout" if x["type"] == "MARKET" and len(verkaufs_posts(b)) == 1 else None
    tick(e)
    assert b.bestand(A) > 0 and len(journal(e)) == 1
    tick(e)
    assert b.bestand(A) == 0 and not journal(e), "Verkauf ging nicht raus, also im naechsten Durchlauf noch einmal"
    assert letzter_trade(e)["exit_reason"].startswith("Swing-Exit")
    print("OK N9e: Trend-Ausstieg am Netz gescheitert -> naechster Durchlauf holt ihn nach")


# ================================================================ N7, N11, Punkt 11) Stop im Markt
def kurs_steigt(b, e):
    """Kurs steigt so weit, dass der Bot den Stop nachzieht."""
    t = journal(e)[0]
    b.kurs[A] = round(t["entry_price"] + 2.2 * (t["entry_price"] - t["initial_stop_loss"]), 2)


def test_n11_kein_zweiter_stop_neben_dem_alten():
    """Der Stop wird nachgezogen, aber der alte laesst sich nicht stornieren. Vorher setzte der Bot den neuen daneben. Haelt ein
    Mensch Stuecke desselben Titels, nimmt der Broker beide an, und im Ernstfall werden auch dessen Stuecke verkauft."""
    b, e, o = gekauft(1.53)
    Uhr.vor(700)                                      # 10 Minuten nach dem Speichern der eigenen Stuecke zieht er den Stop wieder nach
    alt = b.stops()[0]
    b.bei_delete = lambda x, n: "502" if x["type"] == "STOP" else None
    kurs_steigt(b, e)
    for _ in range(3):
        tick(e)
    assert [x["id"] for x in b.stops()] == [alt["id"]], f"{len(b.stops())} Stops im Markt"
    b.bei_delete = lambda x, n: None
    tick(e)
    assert len(b.stops()) == 1 and b.stops()[0]["stopPrice"] > alt["stopPrice"], "sobald das Storno klappt, wird ersetzt"
    print("OK N11: alter Stop nicht stornierbar -> kein zweiter daneben, spaeter ersetzt")


def test_p11_nach_dem_storno_sofort_neuer_versuch():
    """Zwischen Storno und neuem Stop ist die Position im Markt ungeschuetzt. Wird der neue abgelehnt, kam der naechste Versuch
    erst eine Minute spaeter. Eindeutig abgelehnt heisst: ein sofortiger zweiter Versuch ist keine doppelte Order."""
    stop_posts = lambda b: [x for x in b.posts if x["type"] == "STOP"]
    b, e, o = gekauft()
    b.bei_post = lambda x: "abgelehnt" if len(stop_posts(b)) == 2 else None
    kurs_steigt(b, e)
    tick(e, pause=0)
    assert len(b.stops()) == 1 and len(stop_posts(b)) == 3, f"{len(b.stops())} Stops nach dem Durchlauf"

    b, e, o = gekauft()                               # dauerhaft abgelehnt: ein zweiter Versuch, nicht mehr
    b.bei_post = lambda x: "abgelehnt" if x["type"] == "STOP" else None
    kurs_steigt(b, e)
    tick(e, pause=0)
    assert len(stop_posts(b)) == 3 and not b.stops()

    b, e, o = gekauft(1.53)                           # Antwort fehlt: Der Stop kann liegen, also auf keinen Fall sofort noch einer
    Uhr.vor(700)                                      # 10 Minuten nach dem Speichern der eigenen Stuecke zieht er den Stop wieder nach
    weg = {"bis": 0.0}

    def post(x):
        if len(stop_posts(b)) == 2:
            weg["bis"] = Uhr.mono + 50.0
            return "timeout"
    b.bei_post = post
    b.bei_get = lambda pfad, n: "connect" if Uhr.mono < weg["bis"] else None
    kurs_steigt(b, e)
    for _ in range(3):
        tick(e)
    assert len(stop_posts(b)) == 2 and len(b.stops()) == 1, f"{len(stop_posts(b))} Stops gesendet, {len(b.stops())} aktiv"
    print("OK P11: neuer Stop abgelehnt -> sofort ein zweiter Versuch, bei unklarem Ausgang nie")


def test_n07a_storno_scheitert_beim_ausstieg():
    """Der Stop laesst sich 90 s lang nicht stornieren, die Stuecke bleiben reserviert."""
    b = broker(); e, o = bot(b); tick(e)
    t0 = Uhr.mono
    b.bei_delete = lambda x, n: "502" if x["type"] == "STOP" and Uhr.mono < t0 + 90 else None
    b.kurs[A] = journal(e)[0]["take_profit"] + 1
    tick(e)
    assert [x["ticker"] for x in journal(e)] == [A], "nicht verkauft, also bleibt der Trade offen"
    for _ in range(3):
        tick(e)
    assert b.hat() == [B] and [x["ticker"] for x in journal(e)] == [B], f"Broker {b.hat()}"
    assert [x["ticker"] for x in b.stops()] == [B]
    print("OK N7a: Storno des Stops scheitert beim Ausstieg -> Trade bleibt offen, spaeter verkauft")


def test_n07b_stop_nicht_stornierbar_neben_eigenen_stuecken():
    """Im selben Titel liegen eigene Stuecke eines Menschen, das Storno des Stops scheitert. Verkauft der Bot trotzdem, liegt danach
    knapp unter dem Kurs ein Stop auf den Stuecken des Menschen. Also warten: Der Stop schuetzt die Position ja weiter."""
    b, e, o = gekauft(1.53)
    menge = journal(e)[0]["quantity"]
    b.bei_delete = lambda x, n: "502"
    unter_den_stop(b, e)
    tick(e); tick(e)
    assert len(journal(e)) == 1 and b.bestand(A) == round(1.53 + menge, 6) and len(b.stops()) == 1 and not verkaufs_posts(b)
    e, _ = bot(b, o, wl=NUR_A)                        # auch nach einem Neustart
    tick(e)
    assert len(journal(e)) == 1 and len(b.stops()) == 1 and not verkaufs_posts(b)
    b.bei_delete = lambda x, n: None
    tick(e)
    assert not journal(e) and b.bestand(A) == 1.53 and not b.stops() and not e.broker_stops.orders, "jetzt geht es normal weiter"
    print("OK N7b: Stop laesst sich nicht stornieren, ein Mensch haelt denselben Titel -> erst verkaufen, wenn er weg ist")


# ================================================================ N10) Beim Wiederfinden zaehlt auch der Preis
def test_n10_alter_stop_wird_nicht_fuer_den_neuen_gehalten():
    """Stop nachziehen: Das Storno ist bestaetigt, der alte steht aber noch in der Liste. Die Antwort auf den neuen fehlt.
    Vorher galt der alte als der neue. Der Bot glaubte dann an einen hoeheren Stop, als im Markt lag."""
    b, e, o = gekauft()
    alt = b.stops()[0]
    b.bei_delete = lambda x, n: "zu_spaet" if x is alt else None
    b.bei_post = lambda x: "weg" if x["type"] == "STOP" else None
    kurs_steigt(b, e)
    tick(e)
    gemerkt = e.broker_stops.record(A)
    assert gemerkt is None or gemerkt["price"] == alt["stopPrice"], f"im Markt {alt['stopPrice']}, der Bot glaubt {gemerkt['price']}"
    b.bei_post = b.bei_delete = lambda *a: None
    for _ in range(3):
        tick(e)
    assert len(b.stops()) == 1 and b.stops()[0]["stopPrice"] == e.broker_stops.record(A)["price"] > alt["stopPrice"]
    print("OK N10a: alter Stop mit gleicher Menge -> am Preis als der alte erkannt")


def test_n10b_fremde_limit_order_ist_nicht_unsere():
    """Ein Mensch hat eben selbst eine Limit-Order mit derselben Menge gestellt, nur zu einem anderen Preis."""
    b = broker(); e, o = bot(b, wl=NUR_A)
    b.fuellplan = lambda x: []

    def post(x):
        b.orders.append({**x, "id": 77, "limitPrice": round(x["limitPrice"] * 0.9, 2)})
        return "weg"
    b.bei_post = post
    tick(e)
    assert gesperrt(o) and any("unklar" in m for m in titel_der_meldungen())
    tick(e)
    assert b.orders[0]["status"] == "NEW", "die Order des Menschen darf der Bot nicht stornieren"
    b.fuelle(b.orders[0], b.orders[0]["quantity"])
    tick(e)
    assert not journal(e) and gesperrt(o), "und seine Stuecke auch nicht als eigenen Kauf eintragen"
    print("OK N10b: Limit-Order eines Menschen mit gleicher Menge -> am Preis erkannt, nicht angefasst")


# ================================================================ Punkt 10) Der Stop im Markt hat ausgeloest
def eur(menge, ek, vk):
    """Netto-Gewinn in EUR: 1 EUR = 1,25 USD, 0,3 % Gebuehr auf den Einstand."""
    return menge * ((vk - ek) - ek * 0.003) * 0.8


def test_p10a_stop_ausgeloest_echter_kurs_im_journal():
    """Kurssprung nach unten: Der Stop liegt bei 148, ausgefuehrt wird bei 130. Vorher stand der Stop-Preis im Journal, der
    Verlust also viel zu klein. Damit stimmten auch Tagesgewinn und Statistik nicht."""
    b, e, o = gekauft()
    t = journal(e)[0]
    b.stop_ausloesen(A, 130.0)
    tick(e); tick(e)
    z = letzter_trade(e)
    assert not journal(e) and z["exit_price"] == 130.0 and z["exit_price_source"] == "broker", (z["exit_price"], z["exit_price_source"])
    assert abs(z["pnl_abs"] - eur(t["quantity"], t["entry_price"], 130.0)) < 0.01, z["pnl_abs"]
    assert z["exit_reason"].startswith("Stop-Loss im Markt") and z["t212_exit_order_id"] == str(b.orders[1]["id"]), z["exit_reason"]
    assert not b.offen() and not e.broker_stops.orders and not verkaufs_posts(b)
    print("OK P10a: Stop im Markt ausgeloest -> echter Verkaufskurs und Verlust im Journal")


def test_p10b_eigene_stuecke_im_selben_titel():
    """Kurzer Kurseinbruch: Der Stop hat die Stuecke des Bots verkauft, der Kurs steht wieder oben, die Stuecke des Menschen liegen
    noch da. Vorher hielt der Bot die fuer seine: Trade offen, neuer Stop auf fremde Stuecke, spaeter haette er sie verkauft."""
    for verzug in (0.0, 400.0):                       # das Depot zeigt die Ausfuehrung sofort oder erst nach Minuten
        for danach in (KURS[A], 130.0):
            b, e, o = gekauft(1.53)
            b.verzug = verzug
            b.stop_ausloesen(A, 147.5)
            b.kurs[A] = danach
            for _ in range(12):
                tick(e)
            wo = f"Depot {verzug:g} s verspaetet, Kurs danach {danach:g}"
            assert b.bestand(A) == 1.53 and not verkaufs_posts(b), f"{wo}: Bestand {b.bestand(A)}, Stuecke des Menschen verkauft"
            assert not b.stops(), f"{wo}: neuer Stop auf fremde Stuecke"
            assert not journal(e) and letzter_trade(e)["exit_price"] == 147.5, f"{wo}: {letzter_trade(e)}"
            assert not gesperrt(o), wo
    print("OK P10b: Stop ausgeloest, eigene Stuecke im selben Titel -> Trade zu, fremde Stuecke unberuehrt")


def test_p10c_stop_loest_im_selben_moment_aus():
    """Der Bot will gerade selbst verkaufen, da hat der Stop schon ausgeloest. Storno: 404. Dann erst nachsehen, nicht verkaufen."""
    for eigene_stuecke in (0.0, 1.53):
        b, e, o = gekauft(eigene_stuecke)
        stopp = b.stops()[0]
        b.verzug = 30.0

        def bei_delete(x, n):
            if x is stopp and stopp["status"] == "NEW":
                b.stop_ausloesen(A, 147.0)
        b.bei_delete = bei_delete
        unter_den_stop(b, e)
        tick(e)
        assert b.bestand(A) == eigene_stuecke and not verkaufs_posts(b), f"Bestand {b.bestand(A)}, {len(verkaufs_posts(b))} Verkaeufe"
        z = letzter_trade(e)
        assert not journal(e) and z["exit_price"] == 147.0 and z["exit_price_source"] == "broker", z
        tick(e); tick(e)
        assert not b.stops() and not e.broker_stops.orders
    print("OK P10c: Stop und Bot verkaufen gleichzeitig -> nur einmal verkauft, echter Kurs")


def test_p10d_in_der_app_verkauft():
    """Ein Mensch verkauft die Stuecke des Bots in der App."""
    b, e, o = gekauft()
    b.kurs[A] = 161.0
    b.von_hand_verkaufen(A, b.bestand(A))
    tick(e); tick(e)
    z = letzter_trade(e)
    assert not journal(e) and z["exit_price"] == 161.0 and z["exit_price_source"] == "broker", (z["exit_price"], z["exit_price_source"])
    assert z["exit_reason"].startswith("Abgleich"), z["exit_reason"]

    b, e, o = gekauft()                               # Historie nicht abrufbar: erst im zehnten Durchlauf mit dem Stop-Preis
    b.bei_get = lambda pfad, n: "502" if "history" in pfad else None
    stopp = b.stops()[0]["stopPrice"]
    b.stop_ausloesen(A, 130.0)
    for _ in range(9):
        tick(e)
    assert len(journal(e)) == 1, "ohne Beleg erst im zehnten Durchlauf"
    tick(e)
    z = letzter_trade(e)
    assert not journal(e) and z["exit_price"] == stopp and z["exit_price_source"] == "schaetzung" and "geschaetzt" in z["exit_reason"], z
    print("OK P10d: in der App verkauft -> echter Kurs. Historie nicht abrufbar -> nach zehn Durchlaeufen geschaetzt")


def test_p10e_mensch_verkauft_nur_eigene_stuecke():
    """eigene_bestaende.json ist nicht mehr aktuell. Der Trade des Bots muss trotzdem weiter verwaltet werden."""
    b, e, o = gekauft(1.53)
    b._bestand(A, -1.0, b.kurs[A])                    # 1,0 von 1,53 eigenen Stuecken sind weg
    vorher, alt = journal(e)[0]["stop_loss"], b.stops()[0]["stopPrice"]
    kurs_steigt(b, e)
    tick(e); tick(e); tick(e)
    assert len(journal(e)) == 1 and journal(e)[0]["stop_loss"] > vorher, "der Bot selbst zieht seinen Stop weiter nach"
    assert [x["stopPrice"] for x in b.stops()] == [alt], "der im Markt bleibt, wo er ist, bis die Zahl in der Datei stimmt"
    unter_den_stop(b, e)
    # Die Datei ist erst ein paar Minuten alt, ihre Zahl gilt also noch: Ein Teil bleibt liegen, hoechstens 10 Minuten nach dem Speichern
    tick(e)
    assert im_journal(e) == 1.0 and b.bestand(A) == 1.53, (journal(e), b.bestand(A))
    for _ in range(10):
        tick(e)
    assert not journal(e) and b.bestand(A) == 0.53, (journal(e), b.bestand(A))

    b, e, o = gekauft(1.53, settings={**SET, "swing_broker_stop_enabled": False})
    b._bestand(A, -1.0, b.kurs[A])
    tick(e); tick(e); tick(e)
    unter_den_stop(b, e)
    # Ohne Stop im Markt gilt dasselbe
    tick(e)
    assert im_journal(e) == 1.0 and b.bestand(A) == 1.53, (journal(e), b.bestand(A))
    for _ in range(10):
        tick(e)
    assert not journal(e) and b.bestand(A) == 0.53
    print("OK P10e: eigene Stuecke fehlen, der Verkauf des Bots steht nirgends -> Trade wird normal weiter verwaltet")


def test_p10f_stop_ausgeloest_waehrend_das_depot_hinterherhinkt():
    """Der Stop hat ausgeloest, das Depot zeigt die Stuecke aber noch. Genau jetzt prueft der Bot, ob sein Stop noch im Markt
    liegt. Setzt er einen neuen, liegt der auf den eigenen Stuecken eines Menschen."""
    b, e, o = gekauft(3.0)
    b.verzug = 30.0
    b.stop_ausloesen(A, 130.0)
    b.kurs[A] = KURS[A]                               # danach steht der Kurs wieder oben
    e.broker_stops._last_verify = float("-inf")       # die Pruefung kommt nur alle 5 Minuten
    tick(e)
    assert not b.stops(), f"neuer Stop auf fremde Stuecke: {b.stops()}"
    tick(e)
    t = letzter_trade(e)
    assert (t["status"], t["exit_price"], t["exit_price_source"]) == ("closed", 130.0, "broker") and b.bestand(A) == 3.0, t
    print("OK P10f: ausgeloester Stop wird nicht durch einen neuen ersetzt, auch wenn das Depot hinterherhinkt")


# ================================================================ N8) Kill-Switch waehrend eines Durchlaufs
class Knopf:
    """Der Kill-Switch im Dashboard: laeuft in einem eigenen Thread, waehrend der Bot-Thread mitten in etwas steckt."""
    def __init__(self, e):
        self.e, self.antwort = e, None
        self.thread = threading.Thread(target=self._druecken, daemon=True)

    def _druecken(self):
        self.antwort = self.e.kill()

    def druecken(self):
        """Druecken und den Bot-Thread weiterlaufen lassen, sobald der Stopp gesetzt ist."""
        if not self.thread.is_alive() and self.antwort is None:
            self.thread.start()
            assert self.e._stop_event.wait(10)

    def ergebnis(self):
        self.thread.join(60)
        assert self.antwort is not None, "der Kill-Switch haengt"
        return self.antwort


def test_n08a_kill_waehrend_der_kursabfrage():
    """Kill (oder Pause) kommt, waehrend der Bot Kurse laedt. Vorher ging die Kauf-Order danach trotzdem noch raus."""
    for was in ("kill", "pause"):
        b = broker(); e, o = bot(b)
        knopf = Knopf(e)

        def kurs(sym, tf, period=None, timeout_seconds=20):
            if tf == "5m":
                knopf.druecken() if was == "kill" else e.pause()
            return kerzen(sym, tf, period, timeout_seconds)
        be.fetch_candles = kurs
        tick(e)
        if was == "kill":
            assert knopf.ergebnis() == {"closed_positions": [], "errors": []}
        assert not b.posts, f"{was}: {len(b.posts)} Orders gingen danach noch raus"
        assert not journal(e) and not gesperrt(o)
    print("OK N8a: Kill oder Pause waehrend der Kursabfrage -> danach geht kein Kauf mehr raus")


def test_n08b_kill_mitten_im_kauf():
    """Kill, waehrend der Bot auf die Ausfuehrung wartet. Vorher meldete er "keine Position", und danach wurde gekauft."""
    for fall in ("wird nicht ausgefuehrt", "ausgefuehrt, dann Storno 404", "Storno bestaetigt, trotzdem ausgefuehrt"):
        b = broker(); e, o = bot(b)
        knopf = Knopf(e)
        b.fuellplan = lambda x: [(0.5, abs(x["quantity"]))] if x["quantity"] < 0 else []

        def bei_get(pfad, n):
            if pfad == "/equity/portfolio" and b.kaeufe():
                knopf.druecken()

        def bei_delete(x, n):
            if x["quantity"] > 0 and "404" in fall:
                b.fuelle(x, x["quantity"])
            if x["quantity"] > 0 and "trotzdem" in fall:
                Uhr.wecker.append((Uhr.mono + 2.0, lambda: b.fuelle(x, x["quantity"])))
                return "zu_spaet"
        b.bei_get, b.bei_delete = bei_get, bei_delete
        tick(e)
        antwort = knopf.ergebnis()
        Uhr.vor(120)
        assert b.bestand(A) == 0 and not b.offen(), f"{fall}: nach dem Kill liegen {b.bestand(A)} Stueck beim Broker, offen {b.offen()}"
        assert not journal(e) and not gesperrt(o), fall
        assert antwort == {"closed_positions": [] if "nicht" in fall else [A], "errors": []}, f"{fall}: {antwort}"
        assert len(b.kaeufe()) == 1 and not b.stops(), fall
    print("OK N8b: Kill mitten im Kauf -> wartet auf das Ergebnis, storniert oder verkauft mit")


def test_n08c_kill_mitten_im_verkauf():
    """Bot verkauft gerade selbst (Stop-Loss), da kommt der Kill-Switch. Im selben Titel liegen eigene Stuecke eines Menschen."""
    b, e, o = gekauft(1.53)
    knopf = Knopf(e)
    b.bei_post = lambda x: knopf.druecken() if x["type"] == "MARKET" else None
    unter_den_stop(b, e)
    tick(e)
    antwort = knopf.ergebnis()
    assert b.bestand(A) == 1.53 and len(verkaufs_posts(b)) == 1, f"Bestand {b.bestand(A)}, {len(verkaufs_posts(b))} Verkaeufe"
    assert not journal(e) and not antwort["errors"], antwort
    print("OK N8c: Kill mitten im Verkauf -> nur einmal verkauft, fremde Stuecke unberuehrt")


def test_n08d_kill_wartet_nicht_ewig():
    """Der Bot-Thread haengt in einem Kauf (Netz tot). Dann verkauft der Kill-Switch, was er kennt, und sagt, was offen ist."""
    b, e, o = gekauft()
    e._KILL_WARTEZEIT_S = 0.2
    fertig = threading.Event()

    def haengt():
        with e._order_lock:
            fertig.wait(20)
    th = threading.Thread(target=haengt, daemon=True); th.start()
    r = e.kill()
    fertig.set(); th.join()
    assert r["closed_positions"] == [A] and b.bestand(A) == 0 and "läuft noch" in r["errors"][0], r

    b = broker(); e, o = bot(b)                       # vor dem Kill war ein Kauf unklar und ist es noch
    stirbt(e, "vor dem Senden")
    e, _ = bot(b, o)
    r = e.kill()
    assert r["closed_positions"] == [] and A in r["errors"][0] and "ungeklärt" in r["errors"][0], r
    print("OK N8d: Kill wartet begrenzt und nennt offene Kaeufe")


def test_n08e_start_direkt_nach_dem_kill():
    """Kill und gleich wieder Start, waehrend der alte Durchlauf noch laeuft. Vorher stand RUNNING im Dashboard, aber der alte
    Thread beendete sich danach, und es lief gar kein Bot mehr."""
    b = broker(); e, o = bot(b)
    im_durchlauf, weiter = threading.Event(), threading.Event()

    def kurs(sym, tf, period=None, timeout_seconds=20):
        if tf == "5m":
            im_durchlauf.set()
            assert weiter.wait(20)
        return kerzen(sym, tf, period, timeout_seconds)
    be.fetch_candles = kurs
    e.start()
    assert im_durchlauf.wait(20)
    alt = e._thread
    e.kill()
    assert e.state.status == BotStatus.STOPPED and not e.is_running()
    starten = threading.Thread(target=e.start, daemon=True); starten.start()
    weiter.set()
    starten.join(20); alt.join(20)
    assert e.is_running() and e._thread is not alt and e.state.status == BotStatus.RUNNING, (e.is_running(), e.state.status)
    e.kill(); e._thread.join(20)
    assert e.state.status == BotStatus.STOPPED and not e._thread.is_alive()
    print("OK N8e: Start direkt nach dem Kill -> wartet auf den alten Durchlauf, dann laeuft der Bot wirklich")


def test_n08f_status_nach_dem_kill():
    b = broker(); e, o = bot(b)
    knopf = Knopf(e)
    b.bei_get = lambda pfad, n: knopf.druecken() if pfad == "/equity/account/cash" else None
    tick(e)
    knopf.ergebnis()
    assert e.state.status == BotStatus.STOPPED and not b.posts, f"nach dem Kill steht {e.state.status} im Dashboard"
    e.resume()
    assert e.state.status == BotStatus.STOPPED, "Fortsetzen ohne laufenden Bot darf nicht RUNNING anzeigen"
    e.pause()
    assert e.state.status == BotStatus.STOPPED
    print("OK N8f: nach dem Kill bleibt STOPPED stehen, auch bei Pause und Fortsetzen")


def im_durchlauf_angehalten(e):
    """Startet den Bot und haelt ihn mitten im ersten Durchlauf an. Rueckgabe: Schalter, der ihn weiterlaufen laesst."""
    da, weiter = threading.Event(), threading.Event()

    def kurs(sym, tf, period=None, timeout_seconds=20):
        if tf == "5m":
            da.set()
            assert weiter.wait(20)
        return kerzen(sym, tf, period, timeout_seconds)
    be.fetch_candles = kurs
    e.start()
    assert da.wait(20)
    return weiter


def bot_threads(e):
    return [t for t in threading.enumerate() if getattr(t, "_target", None) == e._run_loop]


def test_n08g_start_und_kill_kurz_nacheinander():
    """Waehrend der alte Durchlauf noch ausklingt, wird mehrfach gedrueckt. Zwei Bot-Threads auf einem Konto waeren wie zwei
    Live-Instanzen: Jeder kauft fuer sich."""
    b = broker(); e, o = bot(b)
    weiter = im_durchlauf_angehalten(e)
    e.kill()
    starts = [threading.Thread(target=e.start, daemon=True) for _ in range(3)]
    for th in starts:
        th.start()
    ECHTES_SLEEP(0.3)
    weiter.set()
    for th in starts:
        th.join(30)
    laufend = len(bot_threads(e))
    assert laufend == 1 and e.is_running(), f"{laufend} Bot-Threads laufen gleichzeitig"
    e.kill(); e._thread.join(20)

    b = broker(); e, o = bot(b)                       # Kill, Start, wieder Kill: Der letzte Knopf zaehlt
    weiter = im_durchlauf_angehalten(e)
    e.kill()
    th = threading.Thread(target=e.start, daemon=True); th.start()
    ECHTES_SLEEP(0.3)
    e.kill()
    weiter.set(); th.join(30)
    assert not e.is_running() and e.state.status == BotStatus.STOPPED, "nach dem zweiten Kill lief der Bot weiter"
    for t in bot_threads(e):
        t.join(20)
    print("OK N8g: mehrfach Start -> genau ein Bot-Thread; Kill waehrend des Startens -> bleibt gestoppt")


def test_n08h_kill_waehrend_ein_kauf_nachgetragen_wird():
    """Nach einem Absturz traegt der Bot-Thread den Kauf gerade nach, da kommt der Kill-Switch und sieht denselben Kauf."""
    b = broker(); e, o = bot(b)
    stirbt(e, "vor dem Journal-Eintrag")
    e, _ = bot(b, o)
    knopf, zweiter = Knopf(e), threading.Event()

    def bei_get(pfad, n):
        if pfad == "/equity/history/orders":
            if threading.current_thread() is knopf.thread:
                zweiter.set()
            else:
                knopf.druecken()
                zweiter.wait(1.5)                     # so weit kommt der Kill-Switch nur, wenn er nicht wartet
    b.bei_get = bei_get
    tick(e)
    antwort = knopf.ergebnis()
    alle = e.journal.get_trades(limit=9)
    assert len(alle) == 1, f"{len(alle)} Eintraege fuer einen Kauf"
    assert antwort == {"closed_positions": [A], "errors": []} and b.bestand(A) == 0 and len(verkaufs_posts(b)) == 1, antwort
    print("OK N8h: Kill, waehrend ein Kauf nachgetragen wird -> ein Eintrag, ein Verkauf")


def test_n08i_kill_laesst_keinen_stop_zurueck():
    """Der Stop laesst sich nicht stornieren, verkauft wird trotzdem (im selben Titel liegen eigene Stuecke eines Menschen).
    Danach laeuft kein Bot mehr. Der vergessene Stop wuerde spaeter die eigenen Stuecke verkaufen."""
    b, e, o = gekauft(3.0)
    b.bei_delete = lambda x, n: "502" if n <= 3 else None      # erst beim zweiten Anlauf klappt es
    r = e.kill()
    assert r == {"closed_positions": [A], "errors": []} and not b.stops() and b.bestand(A) == 3.0, (r, b.stops())

    b, e, o = gekauft(3.0)
    b.bei_delete = lambda x, n: "502"
    r = e.kill()
    assert r["closed_positions"] == [A] and len(b.stops()) == 1
    assert len(r["errors"]) == 1 and A in r["errors"][0] and "Stop" in r["errors"][0], f"der Stop liegt noch im Markt, gesagt wird: {r}"
    assert "Stop" in e.state.last_error, "das muss auch im Dashboard stehen"
    e, _ = bot(b, o, wl=NUR_A)                        # laeuft der Bot spaeter wieder, raeumt er ihn weg
    tick(e)
    assert len(b.stops()) == 1
    b.bei_delete = lambda x, n: None
    tick(e)
    assert not b.stops() and b.bestand(A) == 3.0 and not e.broker_stops.orders, "ein Stop ohne offenen Trade muss weg"
    print("OK N8i: Kill storniert den Stop noch einmal oder sagt, dass er noch im Markt liegt. Der naechste Start raeumt ihn weg")


def test_n08j_haengender_kauf_wird_nach_dem_kill_noch_verkauft():
    """Der Kauf haengt so lange, dass der Kill-Switch nicht mehr auf ihn wartet. Danach kommt die Verbindung wieder, und es
    wurde doch gekauft. Der Bot ist dann gestoppt: Ohne Notverkauf bliebe die Position ganz ohne Schutz liegen."""
    b = broker(); e, o = bot(b)
    e._KILL_WARTEZEIT_S = 0.2
    haengt, weiter = threading.Event(), threading.Event()

    def bei_get(pfad, n):
        if pfad == "/equity/portfolio" and b.kaeufe() and not haengt.is_set():
            haengt.set()
            assert weiter.wait(20)
    b.bei_get = bei_get
    b.fuellplan = lambda x: [(0.1, abs(x["quantity"]))]
    e.start()
    assert haengt.wait(20)
    r = e.kill()
    assert r["closed_positions"] == [] and "läuft noch" in r["errors"][0] and not verkaufs_posts(b), r
    MELDUNGEN.clear()
    weiter.set(); e._thread.join(20)
    assert b.bestand(A) == 0 and not journal(e), f"nach dem Kill liegen {b.bestand(A)} Stueck ohne Stop und ohne Bot im Depot"
    assert len(b.kaeufe()) == len(verkaufs_posts(b)) == 1 and not b.stops() and not gesperrt(o)
    assert e.state.status == BotStatus.STOPPED and A in MELDUNGEN[-1][1] and "Fehler" not in MELDUNGEN[-1][1], MELDUNGEN
    print("OK N8j: ein haengender Kauf, der erst nach dem Kill fertig wird -> wird auch noch verkauft")


def test_n08k_kill_waehrend_der_bot_seinen_verkauf_vorbereitet():
    """Der Bot will gerade verkaufen und hat schon nachgesehen, dass noch kein Verkauf unterwegs ist. Kommt da der Kill-Switch
    und wartet nicht mehr, darf nur einer von beiden senden."""
    b, e, o = gekauft(1.53)
    e._KILL_WARTEZEIT_S = 0.2
    knopf, nachgesehen = Knopf(e), []

    def bei_get(pfad, n):
        if pfad == "/equity/history/orders":
            nachgesehen.append(1)
        elif pfad == "/equity/account/cash" and nachgesehen and knopf.antwort is None and not knopf.thread.is_alive():
            knopf.druecken(); knopf.thread.join(20)      # letzte Abfrage vor dem Senden
    unter_den_stop(b, e)
    b.bei_get = bei_get
    tick(e)
    assert b.bestand(A) == 1.53 and len(verkaufs_posts(b)) == 1, f"{len(verkaufs_posts(b))} Verkaeufe, von 1.53 eigenen Stuecken sind {b.bestand(A)} uebrig"
    assert not journal(e)
    print("OK N8k: Kill und eigener Verkauf im selben Moment -> genau ein Verkauf")


def test_n08l_geschlossen_bleibt_geschlossen():
    """Kill-Switch und Abgleich finden denselben Verkauf. Der zweite Eintrag darf den ersten nicht ueberschreiben."""
    b, e, o = gekauft()
    nr = journal(e)[0]["id"]
    pnl = e.journal.log_exit(nr, exit_price=150.0, exit_reason="Kill-Switch", t212_exit_order_id="1", exit_price_source="broker", fx_rate=0.8)
    noch_mal = e.journal.log_exit(nr, exit_price=99.0, exit_reason="Abgleich geschaetzt", t212_exit_order_id=None, exit_price_source="schaetzung")
    t = letzter_trade(e)
    assert (t["exit_price"], t["exit_reason"], t["exit_price_source"], t["pnl_abs"]) == (150.0, "Kill-Switch", "broker", pnl), t
    assert noch_mal == pnl
    print("OK N8l: ein geschlossener Trade wird nicht ueberschrieben")


# ================================================================ N12) Luecken, die vorher kein Test bemerkt haette
def stop_von_hand(b, t, menge, kurs=100.0):
    """Ein Mensch setzt in der App selbst einen Stop fuer seine eigenen Stuecke."""
    b.nid += 1
    b.orders.append({"id": b.nid, "ticker": t, "quantity": -menge, "type": "STOP", "status": "NEW", "filledQuantity": 0.0, "side": "SELL",
                     "createdAt": iso(), "limitPrice": None, "stopPrice": kurs})
    return b.nid


def test_n12a_andere_menge_ist_eine_andere_order():
    """20 s vorher wurde schon 1 Stueck desselben Titels gekauft. Die neue Order ging verloren: Die alte ist nicht die neue."""
    b = broker(); c = b.client()
    c.place_market_order(A, 1.0)
    Uhr.vor(20)
    b.bei_post = lambda x: "weg"
    try:
        r = c.place_market_order(A, 2.5)
        raise SystemExit(f"Order ueber {r.raw['quantity']} Stueck fuer die ueber 2.5 gehalten")
    except OrderStatusUnknownError:
        pass
    print("OK N12a: Order mit anderer Menge gilt nicht als die gesuchte")


def test_n12b_nur_der_eigene_stop_wird_uebernommen():
    """broker_stops.json ging verloren. Beim Broker liegen auch Stops eines Menschen: anderer Titel oder andere Menge."""
    for eigener_da in (True, False):
        b, e, o = gekauft(0.5)
        nr, menge = b.stops()[0]["id"], im_journal(e)
        fremde = {stop_von_hand(b, A, 0.5), stop_von_hand(b, B, menge)}
        if not eigener_da:
            b.stops()[0]["status"] = "CANCELLED"      # in der App geloescht
        (o / "broker_stops.json").unlink()
        e, _ = bot(b, o, wl=NUR_A)
        tick(e)
        unsere = [(x["id"], x["ticker"], x["quantity"]) for x in b.stops() if x["id"] not in fremde]
        assert len(unsere) == 1 and unsere[0][1:] == (A, -menge), f"eigener Stop: {unsere or 'KEINER'}"
        assert (unsere[0][0] == nr) == eigener_da and e.broker_stops.record(A)["id"] == str(unsere[0][0])
        assert fremde <= {x["id"] for x in b.stops()}, "Stops eines Menschen nicht anfassen"
    print("OK N12b: nach Verlust der Datei wird nur der eigene Stop uebernommen, sonst ein neuer gesetzt")


def test_n12c_unklare_marktorder_sperrt():
    """Marktorder ohne Antwort, und auch das Nachsehen klappt nicht. Gilt fuer beide Wege zur Marktorder."""
    for wie in ("Einstellung market", "Limit abgelehnt"):
        b = broker()
        e, o = bot(b, settings={**SET, "entry_order_type": "market"} if "market" in wie else None, wl=NUR_A)
        netz = {"weg": True}
        b.bei_post = lambda x: "abgelehnt" if x["type"] == "LIMIT" else "timeout" if x["quantity"] > 0 and x["type"] == "MARKET" else None
        b.bei_get = lambda pfad, n: "timeout" if netz["weg"] and pfad in ("/equity/history/orders", "/equity/orders") else None
        for _ in range(3):
            tick(e)
        assert len(b.kaeufe()) == 1 and gesperrt(o) and not journal(e), f"{wie}: {len(b.kaeufe())} Kaeufe, Sperre {gesperrt(o)}"
        netz["weg"] = False
        tick(e); tick(e)
        assert len(b.kaeufe()) == 1 and im_journal(e) == b.bestand(A) > 0 and not gesperrt(o) and len(b.stops()) == 1, wie
    print("OK N12c: unklare Marktorder -> gesperrt, spaeter nachgetragen, nie ein zweiter Kauf")


def test_n12d_teil_gekauft_rest_storniert():
    """0,5 Stueck ausgefuehrt, dann laeuft der Kurs davon, der Rest wird storniert. Der Teil muss mit Stop ins Journal."""
    b = broker(); e, o = bot(b, wl=NUR_A)
    b.fuellplan = lambda x: [(1.0, 0.5)] if x["quantity"] > 0 else [(0.5, abs(x["quantity"]))]
    for _ in range(3):
        assert tick(e) == "ok"
    assert b.bestand(A) == im_journal(e) == 0.5 and len(b.kaeufe()) == 1, f"Broker {b.bestand(A)}, Journal {im_journal(e)}"
    assert [x["quantity"] for x in b.stops()] == [-0.5] and not gesperrt(o) and b.kaeufe()[0]["status"] == "CANCELLED"
    print("OK N12d: Teilausfuehrung, Rest storniert -> Teil steht mit Stop im Journal")


def test_n12e_storno_gescheitert_und_spurlos():
    """Limit-Order nicht ausgefuehrt, Storno gescheitert, danach steht sie in keiner Liste und die Historie ist weg. Ein
    gescheitertes Storno darf nie als "storniert, also nichts gekauft" enden, auch nicht nach ein paar Minuten."""
    b = broker(); e, o = bot(b, wl=NUR_A)
    b.fuellplan = lambda x: []

    def bei_delete(x, n):
        x["status"] = "PENDING_CANCEL"                # nicht mehr in der Liste offener Orders
        return "502"
    b.bei_delete = bei_delete
    b.bei_get = lambda pfad, n: "timeout" if pfad == "/equity/history/orders" else None
    for _ in range(6):
        tick(e)
    assert len(b.kaeufe()) == 1 and gesperrt(o), f"{len(b.kaeufe())} Kauf-Orders, Sperre {gesperrt(o)}"
    assert any("unklar" in t for t in titel_der_meldungen()), MELDUNGEN
    print("OK N12e: Storno gescheitert und Order nirgends zu finden -> gesperrt, bis ein Mensch nachsieht")


# ================================================================ Punkt 14) Kaputte Dateien, waehrend ein Trade offen ist
class Runden:
    """Laesst die echte Schleife (_run_loop) genau n Durchlaeufe machen. Gewartet wird mit der virtuellen Uhr."""

    def __init__(self, n):
        self.n, self.pausen = n, []

    def is_set(self):
        return self.n <= 0

    def set(self):
        self.n = 0

    def wait(self, s):
        if s > threading.TIMEOUT_MAX:
            raise OverflowError("timestamp out of range for platform time_t")      # so antwortet das echte Event.wait
        Uhr.vor(s); self.pausen.append(s); self.n -= 1


def schleife(e, n=1):
    echt, e._stop_event = e._stop_event, Runden(n)
    e._run_loop()
    runden, e._stop_event = e._stop_event, echt
    return runden.pausen


def mit_dateien(kaufen=True, wl=WL):
    """Bot, der settings.json, settings.local.json und watchlist.json wirklich liest. Auf Wunsch mit offenem Trade in A."""
    b = broker(); e, o = bot(b)
    (o / "settings.json").write_text(json.dumps(SET), encoding="utf-8")
    (o / "watchlist.json").write_text(json.dumps(wl), encoding="utf-8")
    e.settings_getter = lambda: load_settings(o / "settings.json", o / "settings.local.json")
    e.watchlist_getter = lambda: load_json(o / "watchlist.json", WL)
    if kaufen:
        schleife(e)
        assert im_journal(e) == b.bestand(A) == 1.53 and not e.state.last_error, e.state.last_error
        MELDUNGEN.clear()
    return b, e, o


KONFLIKT = '{\n<<<<<<< HEAD\n  "swing_risk_per_trade_pct": 0.75,\n=======\n  "swing_risk_per_trade_pct": 0.5,\n>>>>>>> origin/main\n}'


def test_p14a_einstellungen_kaputt():
    """git pull mit Konflikt in settings.json, oder ein Tippfehler von Hand. Vorher fiel damit jeder Durchlauf ganz aus: Der Stop
    des offenen Trades wurde nicht mehr geprueft, und eine Meldung kam jede Minute."""
    for datei, inhalt, stichwort in (("settings.json", KONFLIKT, "line 2"), ("settings.json", "", "line 1"),
                                     ("settings.local.json", '{"swing_trail_atr": 3,0}', "line 1"),
                                     ("settings.local.json", '{"swing_trail_atr": "3,0"}', "swing_trail_atr"),
                                     ("settings.local.json", '{"swing_breakeven_r": null}', "swing_breakeven_r")):
        b, e, o = mit_dateien()
        (o / datei).write_text(inhalt, encoding="utf-8")
        unter_den_stop(b, e)
        schleife(e, 5)
        assert not journal(e) and b.bestand(A) == 0, f"{datei} {inhalt[:28]!r}: Kurs unter dem Stop, aber nicht verkauft"
        assert len(b.kaeufe()) == 1, "mit fehlerhaften Einstellungen wird nichts Neues gekauft"
        hinweise = [m for m in MELDUNGEN if "Einstellungen" in m[0]]
        assert len(hinweise) == 1 and stichwort in hinweise[0][1], (len(MELDUNGEN), hinweise)
        assert stichwort in (e.state.last_error or ""), f"im Dashboard steht: {e.state.last_error}"
        (o / datei).write_text(json.dumps(SET), encoding="utf-8")
        schleife(e, 2)
        assert [x["ticker"] for x in b.kaeufe()] == [A, B] and e.state.last_error is None, "nach der Korrektur geht es von selbst weiter"
    b, e, o = mit_dateien()                           # es gilt der letzte gueltige Wert (2.5), nicht der Standard aus config.py (3.0)
    for inhalt in ('{"swing_trail_atr": 2.5}', '{"swing_trail_atr": "2,5"}'):
        (o / "settings.local.json").write_text(inhalt, encoding="utf-8")
        assert e._einstellungen()["swing_trail_atr"] == 2.5, inhalt
    print("OK P14a: Einstellungen fehlerhaft -> offene Trades laufen mit den letzten gueltigen Werten weiter, keine neuen Einstiege")


def test_p14b_neustart_mit_einer_kaputten_zahl():
    """Beim Start gibt es noch keinen letzten gueltigen Stand. Der offene Trade braucht seinen Stop trotzdem."""
    b, e, o = mit_dateien()
    e2, _ = bot(b, o)
    e2.settings_getter, e2.watchlist_getter = e.settings_getter, e.watchlist_getter
    (o / "settings.local.json").write_text('{"swing_trail_atr": "3,0", "poll_interval_seconds": "60 s"}', encoding="utf-8")
    unter_den_stop(b, e2)
    schleife(e2, 3)
    assert not journal(e2) and b.bestand(A) == 0 and len(b.kaeufe()) == 1, "Kurs unter dem Stop, aber nicht verkauft"

    (o / "settings.local.json").write_text("{", encoding="utf-8")      # gar nichts lesbar: kein Handel, aber der Thread lebt
    e3, _ = bot(b, o)
    e3.settings_getter = e.settings_getter
    posts = len(b.posts)
    assert len(schleife(e3, 3)) == 3 and len(b.posts) == posts and "line 1" in e3.state.last_error, e3.state.last_error
    print("OK P14b: Neustart mit einer kaputten Zahl -> dafuer gilt der Standardwert, der Stop wird geprueft")


def test_p14c_watchlist_kaputt():
    for inhalt in ("", KONFLIKT, "null", '{"a": 1}', '["AAA_US_EQ"]', '[{"name": "Eintrag ohne Ticker"}]'):
        b, e, o = mit_dateien()
        (o / "watchlist.json").write_text(inhalt, encoding="utf-8")
        unter_den_stop(b, e)
        schleife(e, 5)
        assert not journal(e) and b.bestand(A) == 0, f"watchlist.json {inhalt[:28]!r}: Kurs unter dem Stop, aber nicht verkauft"
        assert len(b.kaeufe()) == 1 and len([m for m in MELDUNGEN if "Watchlist" in m[0]]) == 1, MELDUNGEN
        (o / "watchlist.json").write_text(json.dumps(WL), encoding="utf-8")
        schleife(e, 2)
        assert [x["ticker"] for x in b.kaeufe()] == [A, B]
    b, e, o = mit_dateien(kaufen=False, wl=[{"name": "Eintrag ohne Ticker"}, *WL])
    schleife(e, 2)
    assert im_journal(e) == b.bestand(A) == 1.53, "ein kaputter Eintrag darf die anderen nicht aufhalten"
    print("OK P14c: Watchlist fehlerhaft -> offene Trades laufen weiter. Nur ein Eintrag fehlerhaft -> der wird uebersprungen")


def test_p14d_nachgezogener_stop_nicht_speicherbar():
    """Das Journal ist gerade nicht beschreibbar (Datenbank gesperrt, Platte voll), waehrend der Stop nachgezogen wird."""
    b, e, o = gekauft()
    alt = b.stops()[0]["stopPrice"]
    kurs_steigt(b, e)
    with journal_gesperrt(o):
        tick(e)
        assert len(b.stops()) == 1 and b.stops()[0]["stopPrice"] > alt, "der Stop im Markt blieb auf dem alten Stand"
    tick(e)
    neu = journal(e)[0]["stop_loss"]
    assert neu > alt, "gespeichert wird er, sobald es wieder geht"

    b, e, o = gekauft()                               # der Kurs faellt sofort wieder, unter den neuen Stop
    kurs_steigt(b, e)
    with sqlite3.connect(o / "journal.db") as db:
        db.execute("UPDATE trades SET max_price = ?", (b.kurs[A],))
    b.kurs[A] = round(journal(e)[0]["entry_price"] - 0.3, 2)
    with journal_gesperrt(o):
        tick(e)
    assert b.bestand(A) == 0 and len(verkaufs_posts(b)) == 1, "Kurs unter dem nachgezogenen Stop, aber nicht verkauft"
    tick(e)
    assert not journal(e) and letzter_trade(e)["exit_price"] == b.kurs[A] and len(verkaufs_posts(b)) == 1
    print("OK P14d: Stop nicht speicherbar -> er gilt trotzdem, auch im Markt")


def test_p14e_unsinnige_pause_beendet_den_bot_nicht():
    for wert in ('"schnell"', "null", "1000000000000", "Infinity", "-5"):
        b, e, o = mit_dateien()
        (o / "settings.local.json").write_text('{"poll_interval_seconds": %s}' % wert, encoding="utf-8")
        pausen = schleife(e, 3)
        assert len(pausen) == 3 and all(5 <= p <= 86400 for p in pausen), (wert, pausen)
        assert im_journal(e) == 1.53
    print("OK P14e: unsinniger Wert bei poll_interval_seconds -> der Bot laeuft weiter")


def test_p14f_fehler_bleibt_im_dashboard_sichtbar():
    b, e, o = mit_dateien()
    b.bei_get = lambda pfad, n: "502" if pfad == "/equity/portfolio" else None
    schleife(e, 2)
    assert "502" in (e.state.last_error or ""), f"das Depot ist nicht abrufbar, im Dashboard steht: {e.state.last_error}"
    b.bei_get = lambda pfad, n: None
    schleife(e)
    assert e.state.last_error is None
    print("OK P14f: ein Fehler im Durchlauf bleibt im Dashboard stehen, bis ein Durchlauf klappt")


def test_p14g_kill_mit_einer_kaputten_zahl():
    """Die Gebuehr steht als Text in den Einstellungen. Der Notverkauf ging schon vorher raus, der Trade blieb aber im Journal offen."""
    b, e, o = mit_dateien()
    (o / "settings.local.json").write_text('{"fx_fee_pct": "0,15"}', encoding="utf-8")
    r = e.kill()
    assert r == {"closed_positions": [A], "errors": []} and b.bestand(A) == 0 and not journal(e), r
    (o / "settings.local.json").write_text("{", encoding="utf-8")
    assert e.kill() == {"closed_positions": [], "errors": []}
    print("OK P14g: Kill-Switch mit fehlerhaften Einstellungen -> verkauft und bucht richtig")


def test_p14h_kill_mit_kaputtem_journal():
    """journal.db ist beschaedigt. Vorher brach der Kill-Switch mit einem Fehler ab und verkaufte gar nichts."""
    for alles in (False, True):
        b, e, o = gekauft(eigene_stuecke=2.0)              # 2 Stueck desselben Titels gehoeren einem Menschen
        journal_ok = (o / "journal.db").read_bytes()
        (o / "journal.db").write_bytes(b"kein Journal mehr " * 500)
        MELDUNGEN.clear()
        r = e.kill(liquidate_all=alles)
        assert A in r["closed_positions"] and any("Journal nicht lesbar" in f for f in r["errors"]), r
        assert round(b.bestand(A), 6) == (0.0 if alles else 2.0), "verkauft werden soll genau die Menge des Bots"
        assert not b.stops() and any("Journal nicht lesbar" in m[1] for m in MELDUNGEN), MELDUNGEN
        assert not any("Journal-Fehler" in m[0] for m in MELDUNGEN), "eine Meldung genuegt"
        (o / "journal.db").write_bytes(journal_ok)         # Sicherung eingespielt: der Abgleich traegt den Verkauf nach
        e._verkauf_unklar.clear()
        neu, _ = bot(b, o)
        neu.pause()                                        # hier geht es nur um den Abgleich, nicht um neue Kaeufe
        for _ in range(3):
            assert tick(neu) == "ok"
        assert not journal(neu) and letzter_trade(neu)["exit_price_source"] == "broker", "der Abgleich traegt den Verkauf nach"
        assert round(b.bestand(A), 6) == (0.0 if alles else 2.0), "und verkauft dabei nichts mehr"
    print("OK P14h: Kill-Switch mit kaputtem Journal -> verkauft die Bot-Stuecke mit Stop im Markt, meldet den Rest")


# ================================================================ Kleine Fehler aus PR #17 (Nr. 19 und 23)
def test_p19_kauf_order_wartet_nur_so_lange_wie_eingestellt():
    """entry_fill_timeout_seconds = 20. Gezaehlt wurden nur die Pausen, nicht die Abfragen: Die Order lag fast eine Minute im Markt."""
    b = broker(); e, o = bot(b, wl=NUR_A)
    b.fuellplan = lambda x: []
    zeiten = {}
    b.bei_post = lambda x: zeiten.setdefault("kauf", Uhr.mono) and None
    b.bei_delete = lambda x, n: zeiten.setdefault("storno", Uhr.mono) and None
    tick(e)
    dauer = zeiten["storno"] - zeiten["kauf"]
    assert 18 <= dauer <= 28, f"die Order lag {dauer:.0f} Sekunden im Markt"
    assert not journal(e) and b.bestand(A) == 0
    print(f"OK P19: Kauf-Order wird nach {dauer:.0f} Sekunden storniert (eingestellt sind 20)")


def test_p23_euro_und_dollar_fast_gleich():
    """1 USD = 0,98 EUR, und die Order-Historie ist gerade nicht abrufbar. Dann schaetzt der Bot den Verkaufskurs aus dem
    Kontostand. Der ist in Euro: Im Journal stand ein um 2 % falscher Dollar-Kurs."""
    b, e, o = gekauft()
    b.usd = 0.98
    b.bei_get = lambda pfad, n: "502" if pfad == "/equity/history/orders" else None
    b.kurs[A] = round(journal(e)[0]["stop_loss"] - 0.01, 2)
    for _ in range(3):
        tick(e)
    z = letzter_trade(e)
    assert not journal(e) and b.bestand(A) == 0 and len(b.verkaeufe()) == 1
    assert z["exit_price"] == b.kurs[A], f"verkauft zu {b.kurs[A]} USD, im Journal steht {z['exit_price']:.2f} ({z['exit_price_source']})"
    print("OK P23: Kontostand in Euro gilt nicht als Dollar-Kurs, auch wenn beide fast gleich viel wert sind")


# ================================================================ Punkt 20) Yahoo liefert keine neuen Tageskerzen
def kerzen_bis(ziel, nur=None):
    """Wie `kerzen`, aber die letzte Tageskerze ist die vom Tag `ziel` (nur fuer das Symbol `nur`, ohne Angabe fuer alle)."""
    def abruf(sym, tf, period=None, timeout_seconds=20):
        df = kerzen(sym, tf, period, timeout_seconds)
        if tf == "1d" and sym != "EURUSD=X" and nur in (None, sym):
            df.index = pd.bdate_range(end=ziel, periods=len(df)).tz_localize("America/New_York")
        return df
    return abruf


def us_handelstag(zurueck):
    """0 = der letzte Handelstag vor heute (dessen Kerze muss da sein), 1 = der davor, ..."""
    tag = pd.Timestamp.now(tz="America/New_York").date()
    for _ in range(zurueck + 1):
        tag = vorheriger_handelstag(tag, us_offen)
    return tag


def test_p20a_kein_kauf_auf_ein_altes_signal():
    b = broker(); e, o = bot(b, wl=NUR_A)
    abrufe = []
    alt = kerzen_bis(us_handelstag(9))
    be.fetch_candles = lambda sym, tf, *a, **k: (abrufe.append(sym) if tf == "1d" else None) or alt(sym, tf, *a, **k)
    for _ in range(10):
        assert tick(e) == "ok"
    s = e.state.last_signals[A]
    assert not b.kaeufe(), "gekauft auf eine Signalkerze, die fast zwei Wochen alt ist"
    assert s["action"] == "SKIP" and "veraltet" in s["reason"] and f"{us_handelstag(0):%d.%m.%Y}" in s["reason"], s
    assert abrufe.count("AAA") == 1, f"erst nach 15 Minuten wieder fragen, nicht {abrufe.count('AAA')} Mal in 10 Minuten"
    be.fetch_candles = kerzen_bis(us_handelstag(0))
    for _ in range(8):
        tick(e)
    assert len(b.kaeufe()) == 1 and im_journal(e) == b.bestand(A) > 0, "Yahoo liefert wieder: jetzt darf gekauft werden"
    print("OK P20a: Tageskerzen fast zwei Wochen alt -> kein Kauf, Grund im Dashboard, nach 15 Minuten neuer Versuch")


def test_p20b_ein_tag_zu_wenig_ist_schon_zu_alt():
    for zurueck, kaeufe in ((0, 1), (1, 0)):
        b = broker(); e, o = bot(b, wl=NUR_A)
        be.fetch_candles = kerzen_bis(us_handelstag(zurueck), nur="AAA")
        tick(e)
        assert len(b.kaeufe()) == kaeufe, f"letzte Kerze {zurueck} Handelstage zu alt: {len(b.kaeufe())} Kaeufe"
    print("OK P20b: letzte Kerze vom letzten Handelstag -> Kauf, vom Handelstag davor -> kein Kauf")


def test_p20c_abruf_scheitert_und_nur_alte_kerzen_im_speicher():
    """Der Bot laeuft tagelang durch. Heute scheitert der Abruf, im Speicher liegen noch die Kerzen von gestern."""
    b = broker(); e, o = bot(b, wl=NUR_A)
    be.fetch_candles = kerzen_bis(us_handelstag(1), nur="AAA")
    e._swing_refresh_daily("AAA", SET)

    def gestoert(sym, tf, *a, **k):
        if tf == "1d" and sym == "AAA":
            raise be.MarketDataError("Yahoo antwortet nicht")
        return kerzen(sym, tf, *a, **k)
    be.fetch_candles = gestoert
    for _ in range(20):
        assert tick(e) == "ok"
    assert e._swing_daily["AAA"] is not None and not b.kaeufe(), "gekauft auf das Signal von vorgestern"
    print("OK P20c: Abruf gescheitert, nur Kerzen vom Vortag im Speicher -> kein Kauf")


def test_p20d_alter_index_schaltet_den_marktfilter_aus():
    b = broker(); e, o = bot(b, wl=NUR_A)
    be.fetch_candles = kerzen_bis(us_handelstag(1), nur="^GSPC")
    tick(e)
    s = e.state.last_signals[A]
    assert not b.kaeufe() and "Marktfilter AUS" in s["reason"] and "veraltet" in s["reason"], s
    be.fetch_candles = kerzen
    for _ in range(6):
        tick(e)
    assert len(b.kaeufe()) == 1, "Index wieder aktuell: jetzt darf gekauft werden"
    print("OK P20d: Index-Kerzen veraltet -> Marktfilter aus, kein Kauf, nach 5 Minuten neuer Versuch")


def test_p20e_kein_trend_ausstieg_auf_alten_kerzen():
    """Die Pruefung laeuft einmal am Tag. Auf alten Kerzen darf sie weder verkaufen noch als erledigt gelten."""
    b = broker(); e, o = bot(b, wl=NUR_A)
    tick(e)
    assert im_journal(e) == b.bestand(A) > 0
    gefragt = []
    e._get_swing_strategy(SET).trend_exit = lambda df, entry_date=None: gefragt.append(1) or (True, "Schluss unter EMA", {})
    e._swing_attempt.clear(); e._swing_exit_checked.clear()
    be.fetch_candles = kerzen_bis(us_handelstag(1), nur="AAA")
    for _ in range(5):
        assert tick(e) == "ok"
    assert not gefragt and b.bestand(A) > 0, "Trend-Ausstieg auf alten Kerzen entschieden"
    assert len(b.stops()) == 1, "der Stop im Markt schuetzt weiter"
    be.fetch_candles = kerzen
    for _ in range(15):
        tick(e)
    assert gefragt and b.bestand(A) == 0 and not journal(e), "Kerzen wieder aktuell: Ausstieg noch am selben Tag nachholen"
    print("OK P20e: Trend-Ausstieg wartet auf aktuelle Kerzen und wird am selben Tag nachgeholt, der Stop bleibt liegen")


def test_p20f_feiertage_und_uhren():
    """(Zeitzone der Kerzen, Uhrzeit dort, letzte Kerze, ist das zu alt?)"""
    ny, de = "America/New_York", "Europe/Berlin"
    faelle = [(ny, "2026-12-28 10:00", "2026-12-24", False),      # Freitag 25.12. war frei
              (ny, "2026-12-28 10:00", "2026-12-23", True),
              (de, "2026-12-28 10:00", "2026-12-23", False),      # Xetra war vom 24. bis 27.12. zu
              (de, "2026-12-28 10:00", "2026-12-22", True),
              (ny, "2026-12-28 20:00", "2026-12-24", False),      # in Berlin ist schon der 29., in New York noch nicht
              (ny, "2026-12-29 00:01", "2026-12-24", True),
              (ny, "2026-04-07 10:00", "2026-04-02", True),       # Ostermontag handelt New York
              (de, "2026-04-07 10:00", "2026-04-02", False),      # Xetra nicht
              (ny, "2026-07-06 10:00", "2026-07-02", False),      # 4. Juli faellt auf Samstag, Freitag ist frei
              (ny, "2026-07-03 10:00", "2026-07-02", False),      # am Feiertag selbst
              (de, "2026-06-15 18:00", "2026-06-15", False)]      # die Kerze von heute ist schon da
    echt = be.pd
    try:
        for tz, uhr, kerze, zu_alt in faelle:
            jetzt = pd.Timestamp(uhr, tz=tz)
            be.pd = SimpleNamespace(DataFrame=pd.DataFrame, Timestamp=SimpleNamespace(now=lambda tz=None: jetzt.tz_convert(tz)))
            df = pd.DataFrame({"close": [1.0]}, index=pd.DatetimeIndex([kerze]).tz_localize(tz))
            assert bool(be.BotEngine._swing_veraltet(df)) == zu_alt, (tz, uhr, kerze, be.BotEngine._swing_veraltet(df))
    finally:
        be.pd = echt
    assert be.BotEngine._swing_veraltet(None) and be.BotEngine._swing_veraltet(pd.DataFrame()), "gar keine Kerzen gilt als veraltet"
    print("OK P20f: Wochenenden, Feiertage (USA und Xetra) und Zeitzonen machen aktuelle Kerzen nicht alt")


if __name__ == "__main__":
    wahl = sys.argv[1:]
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn) and (not wahl or any(name.startswith(w) for w in wahl)):
            fn()
    print("ALLE ABLAUF-TESTS BESTANDEN")
