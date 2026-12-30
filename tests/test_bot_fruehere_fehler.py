"""Fehler, die der Bot frueher hatte, jeder mit einem Ablauf zum Nachspielen. Kommt einer zurueck, wird dieser Test rot.

Gefunden beim Schreiben der Tests zu PR #17 (Stand 4816c94), behoben mit PR #19 und #26. Liste und Rangfolge von damals:
gemeinsam/wissen/mutationstests.md. Kein Netz, kein Konto.
Start:  python tests/test_bot_fruehere_fehler.py   (aus dem Projektordner, venv aktiv)"""
import sqlite3

import httpx
from bot_hilfen import S, SIGNAL, UHR, Broker, Kurse, alle, bot, fehler, frisch, geschlossen, kaufe, kaufsignal, kerzen, nah, trade

from app.risk_manager import round_quantity_to_step
from app.trading212_client import Trading212ApiError

AAA, BBB = "AAA_US_EQ", "BBB_US_EQ"


class Aufbau(Exception):
    """Der Ablauf selbst passt nicht mehr zum Bot. Dann sagt das Ergebnis nichts aus."""


def sicher(bedingung, text: str) -> None:
    if not bedingung:
        raise Aufbau(text)


def offen_mit_stop(einstellungen=None, **k):
    """Offene Position, 1 Stueck zu 100, Software-Stop 95, Stop im Markt liegt schon beim Broker."""
    b = Broker()
    e = bot(b, einstellungen=einstellungen)
    kaufe(e, b, AAA, 1.0, 100.0, 95.0, **k)
    e._tick(einstellungen or S)
    sicher(len(b.stops(AAA)) == 1, "Stop im Markt fehlt")
    UHR.vor(minutes=2)
    return b, e


# ================================================================ Hoch: Geld in Gefahr
def test_01_kauf_ohne_journal():
    """Journal klemmt nach dem Kauf: Es bleibt bei einem Kauf"""
    x = kaufsignal()

    def klemmt(**k):
        raise sqlite3.OperationalError("database or disk is full")
    x.e.journal.log_entry = klemmt
    for _ in range(4):
        x.e._tick(x.st)
        UHR.vor(minutes=1)
    sicher(x.b.menge(AAA) > 0, "kein Kauf")
    assert len(x.b.kaeufe()) == 1, f"{len(x.b.kaeufe())} Käufe, {x.b.menge(AAA):g} Stück, {len(x.b.stops())} Stops, {trade(x.e, AAA)} im Journal"


def test_02_aktien_noch_reserviert():
    """Verkauf abgelehnt, weil die Aktien noch reserviert sind: Der Trade bleibt offen, bis wirklich verkauft ist"""
    # Annahme fuer Nr. 2 bis 4: Trading 212 meldet reservierte Aktien mit demselben Text wie fehlende
    # ("selling-equity-not-owned"). Ungeprueft, im Uebungskonto nachsehen.
    b, e = offen_mit_stop()
    b.freigabe_s = 6.0                                                    # der Bot wartet nach dem Storno nur 3 Sekunden
    b.titel[AAA]["kurs"] = 94.0
    e._tick(S)
    sicher(any(art == "market" for art, _ in b.gesendet), "kein Verkaufsversuch")
    assert b.menge(AAA) == 0 or trade(e, AAA), f"Journal geschlossen, beim Broker liegen {b.menge(AAA):g} Stück, {len(b.stops())} Stops"


def test_03_storno_scheitert():
    """Storno des Stops scheitert: Der Trade gilt erst als geschlossen, wenn die Aktien weg sind"""
    b, e = offen_mit_stop()
    b.stoere("DELETE", "", (500, "Broker klemmt"), mal=9)
    b.titel[AAA]["kurs"] = 94.9                                           # unter dem Software-Stop, ueber dem im Markt
    e._tick(S)
    sicher(any(art == "market" for art, _ in b.gesendet), "kein Verkaufsversuch")
    assert b.menge(AAA) == 0 or trade(e, AAA), f"Journal geschlossen, beim Broker liegen {b.menge(AAA):g} Stück"


# ================================================================ Mittel
def test_04_schalter_aus():
    """Stop im Markt ausgeschaltet, während noch einer liegt: Er wird vor dem Verkauf trotzdem storniert"""
    b, e = offen_mit_stop()
    b.titel[AAA]["kurs"] = 94.9
    e._tick({**S, "swing_broker_stop_enabled": False})
    sicher(any(art == "market" for art, _ in b.gesendet), "kein Verkaufsversuch")
    assert b.menge(AAA) == 0 or trade(e, AAA), f"Journal geschlossen, beim Broker liegen {b.menge(AAA):g} Stück"


def test_05_not_aus_waehrend_kauf():
    """Kill-Switch mitten in einem Kauf: Danach liegt nichts mehr im Depot"""
    x = kaufsignal()
    x.b.limit_nach_s = 10.0
    echt, gedrueckt = UHR.sleep, []

    def schlafen(sekunden):                                               # Dashboard drueckt waehrend der Wartezeit auf Not-Aus
        echt(sekunden)
        if x.b.offen() and not gedrueckt:
            gedrueckt.append(x.e.kill())
    UHR.sleep = schlafen
    try:
        x.e._tick(x.st)
    finally:
        UHR.sleep = echt
    sicher(gedrueckt, "Not-Aus wurde nicht ausgeloest")
    assert x.b.menge(AAA) == 0, f"nach dem Not-Aus ({gedrueckt[0]}) liegen {x.b.menge(AAA):g} Stück im Depot"


def test_06_eigene_aktien():
    """Eigene Aktien eines Menschen im selben Titel verkauft der Bot nie"""
    x = kaufsignal()
    x.e._tick(x.st)
    sicher(x.b.kaeufe(), "ohne eigene Aktien muss der Bot kaufen")
    frisch()
    x = kaufsignal()
    x.b.depot[AAA] = [5.0, 90.0]                                          # von Hand gekauft
    x.b.limit_nach_s = 9999.0                                             # die Order des Bots wird nie ausgefuehrt
    x.e._tick(x.st)                                                       # hier gar nicht erst zu kaufen, waere auch richtig
    t = trade(x.e, AAA)
    x.b.titel[AAA]["kurs"] = 80.0
    UHR.vor(minutes=2)
    x.e._tick(x.st)
    assert x.b.menge(AAA) == 5.0, f"Journal: {t['quantity']:g} Stück zu {t['entry_price']:g}. Von 5 eigenen Aktien sind noch {x.b.menge(AAA):g} da"


def test_07_trend_verkauf_scheitert():
    """Trend-Verkauf scheitert an einer kurzen Störung: nächster Versuch im nächsten Durchlauf, nicht erst morgen"""
    b, k = Broker(), Kurse()
    e = bot(b, k)
    kaufe(e, b, AAA, 1.0, 100.0, 60.0, vor_tagen=5)
    k.tage["AAA"] = kerzen(list(SIGNAL) + [90.0])                         # Schluss weit unter der EMA10
    b.stoere("POST", "/market", (400, "voruebergehend nicht moeglich"))
    e._tick(S)
    sicher(len(b.verkaeufe()) == 1 and trade(e, AAA), "erster Versuch fehlt")
    for _ in range(30):
        UHR.vor(minutes=1)
        e._tick(S)
    assert b.menge(AAA) == 0, "eine halbe Stunde später immer noch nicht verkauft"


def test_08_tageslimit_nach_neustart():
    """Das Tagesverlust-Limit zählt auch den Verlust von vor einem Neustart"""
    b = Broker(geld=1000.0)
    e = bot(b)
    e._tick(S)
    b.geld = 975.0                                                        # -2,5 %
    UHR.vor(minutes=1)
    e._tick(S)
    sicher(not e.risk_manager.daily_limit_hit, "Limit zu frueh")
    neu = bot(b, ordner=e.ordner)
    neu._tick(S)
    b.geld = 955.0                                                        # -4,5 % seit heute Morgen
    UHR.vor(minutes=1)
    neu._tick(S)
    assert neu.risk_manager.daily_limit_hit, "4,5 % Tagesverlust, das Limit von 3 % greift nicht"


def test_09_kill_switch_datei_kaputt():
    """Datei des Not-Aus kaputt: Die Sperre gilt weiter"""
    b = Broker()
    e = bot(b)
    sicher([e._equity_kill_halt(konto, S) for konto in (1000.0, 880.0, 880.0)] == [False, True, True], "Not-Aus loest nicht aus")
    (e.ordner / "equity_guard.json").write_text('{"peak": 10', encoding="utf-8")
    assert e._equity_kill_halt(880.0, S), "nach -12 % sind Käufe wieder erlaubt, das Hoch ist jetzt 880"


def test_10_kill_switch_nicht_schreibbar():
    """Datei des Not-Aus nicht schreibbar: Er löst trotzdem aus"""
    b = Broker()
    e = bot(b)
    (e.ordner / "equity_guard.json").mkdir()
    for konto in (1000.0, 880.0, 880.0):
        e._equity_kill_halt(konto, S)
    assert e._equity_kill_halt(1000.0, S), "Konto war 12 % unter dem Hoch, keine Sperre, keine Meldung"


def test_11_wechselkurs_nach_neustart():
    """Gewinn und Verlust stehen auch nach einem Neustart in Euro im Journal"""
    x = kaufsignal()
    x.e._tick(x.st)
    t = trade(x.e, AAA)
    sicher(t, "kein Kauf")
    neu = bot(x.b, x.k, x.st, x.wl, ordner=x.e.ordner)
    UHR.vor(minutes=5)
    x.b.titel[AAA]["kurs"] = 90.0
    neu._tick(x.st)
    z = geschlossen(neu)
    sicher(z, "nicht verkauft")
    soll = (90.0 - t["entry_price"]) * t["quantity"] * 0.8
    assert nah(z[0]["pnl_abs"], soll, 0.5), f"Journal: {z[0]['pnl_abs']:.2f}, wirklich {soll:.2f} Euro (vor Gebühr)"


def test_12_journal_nach_not_aus():
    """Kill-Switch: Im Journal stehen der echte Verkaufskurs und der Gewinn in Euro"""
    x = kaufsignal()
    x.e._tick(x.st)
    t = trade(x.e, AAA)
    sicher(t, "kein Kauf")
    x.b.titel[AAA]["kurs"], x.b.rutsch = 100.0, 2.0                       # verkauft wird zu 98
    x.e.kill()
    z = geschlossen(x.e)[0]
    soll = (98.0 - t["entry_price"]) * t["quantity"] * 0.8
    assert nah(z["exit_price"], 98.0) and nah(z["pnl_abs"], soll, 0.5), \
        f"Journal: Kurs {z['exit_price']:g}, {z['pnl_abs']:.2f}. Wirklich: Kurs 98, {soll:.2f} Euro (vor Gebühr)"


def test_13_not_aus_ohne_depot():
    """Kill-Switch, während das Depot nicht abrufbar ist: Verkauft wird trotzdem"""
    b, e = offen_mit_stop()
    b.stoere("GET", "/portfolio", 500, mal=9)
    r = e.kill()
    assert b.menge(AAA) == 0, f"{b.menge(AAA):g} Stück liegen noch da, gemeldet: {r['errors']}"


def test_14_storno_404_gilt_als_storniert():
    """Order beim Storno gerade ausgeführt: Der Kauf steht im Journal, oder der Bot sperrt sich"""
    x = kaufsignal()
    x.b.limit_nach_s = 9999.0
    echt = x.b._bearbeite

    def bearbeite(methode, pfad, body, params):
        if methode == "DELETE":                                           # genau jetzt wird die Order ausgefuehrt
            o = x.b.offen()[0]
            x.b._fuehre_aus(o, 108.5)
            x.b.sichtbar_ab = UHR.jetzt + 8.0
        if pfad == "/equity/portfolio" and UHR.jetzt < getattr(x.b, "sichtbar_ab", 0.0):
            return httpx.Response(200, json=[])                           # das Depot zeigt sie erst 8 Sekunden spaeter
        return echt(methode, pfad, body, params)
    x.b._bearbeite = bearbeite
    x.b.stoere("DELETE", "", "keine_verbindung")
    x.e._tick(x.st)
    sicher(x.b.menge(AAA) > 0, "Order nicht ausgefuehrt")
    gesperrt = x.e._order_unklar_lesen() is not None
    assert gesperrt or trade(x.e, AAA), f"{x.b.menge(AAA):g} Stück im Depot, kein Eintrag im Journal, keine Sperre, {len(x.b.stops())} Stops"


def test_15_schrittweite_fehlt():
    """Trading 212 liefert keine Schrittweite: Der Bot kauft trotzdem Bruchteile"""
    x = kaufsignal(geld=500.0)
    echt = x.b._bearbeite

    def ohne_schrittweite(methode, pfad, body, params):
        if pfad == "/equity/metadata/instruments":
            return httpx.Response(200, json=[{"ticker": t, "currencyCode": i["waehrung"]} for t, i in x.b.titel.items()])
        return echt(methode, pfad, body, params)
    x.b._bearbeite = ohne_schrittweite
    x.e._tick(x.st)
    assert x.b.menge(AAA) > 0, "Signal da, Konto 500 Euro, erlaubt wären 0,56 Stück: kein Kauf"


# ================================================================ Niedrig
def test_16_tagesstart_null():
    """Kommt der erste Kontostand des Tages leer an, gilt das Tagesverlust-Limit trotzdem"""
    b = Broker(geld=1000.0)
    e = bot(b)
    b.stoere("GET", "/equity/account/cash", lambda: httpx.Response(200, json={}))
    fehler(Trading212ApiError, e._tick, S)                                # die Schleife faengt das ab und versucht es wieder
    for geld in (1000.0, 940.0):                                          # -6 %
        UHR.vor(minutes=1)
        b.geld = geld
        e._tick(S)
    assert e.risk_manager.daily_limit_hit, "6 % Tagesverlust, das Limit von 3 % greift nicht"


def test_17_krumme_schrittweiten():
    """Schrittweiten wie 0,05, 0,25 oder 0,5: Die Stückzahl passt und wird nie aufgerundet"""
    falsch = []
    for menge, schritt in ((1.37, 0.05), (1.37, 0.25), (1.6, 0.5), (0.7, 0.2)):
        r = round_quantity_to_step(menge, schritt)
        if r > menge or abs(r / schritt - round(r / schritt)) > 1e-6:
            falsch.append(f"{menge:g} mit Schritt {schritt:g} ergibt {r:g}")
    assert not falsch, ", ".join(falsch)


def test_18_order_liegt_zu_lange():
    """Eine Kauf-Order liegt höchstens 30 Sekunden im Markt"""
    x = kaufsignal()
    x.b.limit_nach_s = 9999.0
    x.e._tick(x.st)
    zeit = {m: t for t, m, p, _ in x.b.anfragen if m in ("POST", "DELETE")}
    dauer = zeit["DELETE"] - zeit["POST"]
    assert dauer <= 30, f"{dauer:.0f} Sekunden"


def test_19_alte_tagesdaten():
    """Tageskerzen von vor zwei Wochen sind kein Kaufsignal"""
    x = kaufsignal()
    x.k.tage["AAA"] = kerzen(SIGNAL, bis="2026-02-24")
    x.e._tick(x.st)
    assert not x.b.kaeufe(), "gekauft auf eine Signalkerze vom 24.02., heute ist der 10.03."


def test_20_teilverkauf_von_hand():
    """Ein Mensch hat einen Teil verkauft: Der Bot verkauft den Rest oder behält den Trade offen"""
    b, e = offen_mit_stop({**S, "swing_broker_stop_enabled": True})
    b._bearbeite("DELETE", f"/equity/orders/{b.stops(AAA)[0]['id']}", None, {})
    b.depot[AAA][0] = 0.4
    b.titel[AAA]["kurs"] = 94.0
    UHR.vor(minutes=10)
    e._tick(S)
    assert b.menge(AAA) == 0 or trade(e, AAA), f"Journal geschlossen, {b.menge(AAA):g} Stück liegen weiter beim Broker, {len(b.stops())} Stops"


def test_21_stop_vor_dem_abgleich_vergessen():
    """Stop im Markt ausgelöst, zwei Positionen: Im Journal steht der Kurs des Stops"""
    st = {**S, "swing_max_open_positions": 2}
    b = Broker()
    e = bot(b, einstellungen=st)
    for t in (AAA, BBB):
        kaufe(e, b, t, 1.0, 100.0, 95.0)
    e._tick(st)
    sicher(len(b.stops()) == 2, "Stops fehlen")
    e.state.set_signal(AAA, "HOLD", "", 99.0, {})                         # letzter bekannter Kurs
    UHR.vor(minutes=6)
    b.kurs(AAA, 94.0)                                                     # Stop im Markt (94,72) loest aus
    for _ in range(2):
        e._tick(st)
        UHR.vor(minutes=1)
    z = geschlossen(e)
    sicher(z and z[0]["ticker"] == AAA, "nicht ausgetragen")
    assert nah(z[0]["exit_price"], 94.72, 1.0), f"Journal: verkauft zu {z[0]['exit_price']:g}, der Stop lag bei 94,72"


def test_22_kontostand_kurs_nahe_paritaet():
    """Euro und Dollar fast gleich viel wert: Im Journal steht trotzdem der Dollar-Kurs"""
    b = Broker(usd=0.98)
    e = bot(b)
    kaufe(e, b, AAA, 1.0, 100.0, 95.0)
    b.titel[AAA]["kurs"] = 94.0
    b.stoere("GET", "/history/orders", 500, mal=99)
    e._tick(S)
    z = geschlossen(e)
    sicher(z, "nicht verkauft")
    assert nah(z[0]["exit_price"], 94.0, 0.01), f"Journal: {z[0]['exit_price']:g} ({z[0]['exit_price_source']}), verkauft zu 94 Dollar"


if __name__ == "__main__":
    alle(globals(), "Frühere Fehler")
