"""Bekannte Fehler im Bot, jeder mit einem Ablauf zum Nachspielen. Wird nie rot, damit die anderen Tests brauchbar bleiben.

Jede Funktion verlangt das RICHTIGE Verhalten. Solange der Fehler im Bot steckt, scheitert sie, und hier steht "OFFEN".
Steht "BEHOBEN" da: Funktion in die passende Datei tests/test_bot_*.py verschieben (als normalen Test) und hier streichen.
Beschreibung und Rangfolge: gemeinsam/wissen/mutationstests.md

Start:  python tests/test_bot_bekannte_fehler.py            alle Fehler
        python tests/test_bot_bekannte_fehler.py 3          nur Nummer 3, mit genauer Meldung

Kein Netz, kein Konto. Mutationstest: auslassen   (ein Test, der nie rot wird, kann keine Fehler erwischen)"""
import json
import sqlite3
import sys

import httpx
from bot_hilfen import (S, SIGNAL, UHR, Broker, Kurse, bot, frisch, geschlossen, kaufe, kaufsignal, kerzen, nah, trade)

from app.risk_manager import round_quantity_to_step

AAA, BBB = "AAA_US_EQ", "BBB_US_EQ"
BEKANNTE_FEHLER: list = []


class Aufbau(Exception):
    """Der Ablauf selbst passt nicht mehr zum Bot. Dann sagt das Ergebnis nichts aus."""


def sicher(bedingung, text: str) -> None:
    if not bedingung:
        raise Aufbau(text)


def fehler(schwere: str, stelle: str, titel: str):
    """stelle = Datei:Zeile auf Stand 4816c94"""
    def merke(fn):
        BEKANNTE_FEHLER.append((len(BEKANNTE_FEHLER) + 1, schwere, stelle, titel, fn))
        return fn
    return merke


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
@fehler("hoch", "bot_engine.py:1502", "Journal klemmt nach dem Kauf: Der Bot kauft in jedem Durchlauf noch einmal, ohne Eintrag und ohne Stop")
def kauf_ohne_journal():
    x = kaufsignal()

    def klemmt(**k):
        raise sqlite3.OperationalError("database or disk is full")
    x.e.journal.log_entry = klemmt
    for _ in range(4):
        x.e._tick(x.st)
        UHR.vor(minutes=1)
    sicher(x.b.menge(AAA) > 0, "kein Kauf")
    assert len(x.b.kaeufe()) == 1, f"{len(x.b.kaeufe())} Käufe, {x.b.menge(AAA):g} Stück, {len(x.b.stops())} Stops, {trade(x.e, AAA)} im Journal"


@fehler("hoch", "bot_engine.py:918", "Verkauf abgelehnt, weil der Broker die Aktien noch für den alten Stop reserviert: gilt als verkauft, Position bleibt ohne Stop")
def aktien_noch_reserviert():
    # Annahme fuer Nr. 2 bis 4: Trading 212 meldet reservierte Aktien mit demselben Text wie fehlende
    # ("selling-equity-not-owned"). Ungeprueft, im Uebungskonto nachsehen.
    b, e = offen_mit_stop()
    b.freigabe_s = 6.0                                                    # der Bot wartet nach dem Storno nur 3 Sekunden
    b.titel[AAA]["kurs"] = 94.0
    e._tick(S)
    sicher(any(art == "market" for art, _ in b.gesendet), "kein Verkaufsversuch")
    assert b.menge(AAA) == 0 or trade(e, AAA), f"Journal geschlossen, beim Broker liegen {b.menge(AAA):g} Stück, {len(b.stops())} Stops"


@fehler("hoch", "broker_stop.py:55", "Storno des Stops scheitert: Der Bot vergisst ihn, der Verkauf wird abgelehnt und gilt trotzdem als erledigt")
def storno_scheitert():
    b, e = offen_mit_stop()
    b.stoere("DELETE", "", (500, "Broker klemmt"), mal=9)
    b.titel[AAA]["kurs"] = 94.9                                           # unter dem Software-Stop, ueber dem im Markt
    e._tick(S)
    sicher(any(art == "market" for art, _ in b.gesendet), "kein Verkaufsversuch")
    assert b.menge(AAA) == 0 or trade(e, AAA), f"Journal geschlossen, beim Broker liegen {b.menge(AAA):g} Stück"


# ================================================================ Mittel
@fehler("mittel", "bot_engine.py:898", "Stop im Markt ausgeschaltet, während einer liegt: Er wird vor dem Verkauf nicht storniert, der Verkauf scheitert und gilt als erledigt")
def schalter_aus():
    b, e = offen_mit_stop()
    b.titel[AAA]["kurs"] = 94.9
    e._tick({**S, "swing_broker_stop_enabled": False})
    sicher(any(art == "market" for art, _ in b.gesendet), "kein Verkaufsversuch")
    assert b.menge(AAA) == 0 or trade(e, AAA), f"Journal geschlossen, beim Broker liegen {b.menge(AAA):g} Stück"


@fehler("mittel", "bot_engine.py:155", "Not-Aus während eines laufenden Kaufs: Die Order wird danach noch ausgeführt, die Position bleibt offen")
def not_aus_waehrend_kauf():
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


@fehler("mittel", "bot_engine.py:709", "Eigene Aktien im selben Titel gelten als Kauf des Bots: falsche Menge im Journal, beim Verkauf werden auch sie verkauft")
def eigene_aktien():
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


@fehler("mittel", "bot_engine.py:1589", "Trend-Verkauf scheitert (z. B. kurze Störung): nächster Versuch erst am nächsten Tag statt im nächsten Durchlauf")
def trend_verkauf_scheitert():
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


@fehler("mittel", "risk_manager.py:50", "Neustart setzt das Tagesverlust-Limit zurück: Der Verlust von vorher zählt nicht mehr (Neustart nach jedem Update)")
def tageslimit_nach_neustart():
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


@fehler("mittel", "bot_engine.py:358", "Kill-Switch-Datei kaputt (z. B. Stromausfall beim Schreiben): Die Sperre ist weg, der Bot kauft wieder")
def kill_switch_datei_kaputt():
    b = Broker()
    e = bot(b)
    sicher(not e._equity_kill_halt(1000.0, S) and e._equity_kill_halt(880.0, S), "Kill-Switch loest nicht aus")
    (e.ordner / "equity_guard.json").write_text('{"peak": 10', encoding="utf-8")
    assert e._equity_kill_halt(880.0, S), "nach -12 % sind Käufe wieder erlaubt, das Hoch ist jetzt 880"


@fehler("mittel", "bot_engine.py:374", "Kill-Switch-Datei nicht schreibbar: Das Hoch wird nie gemerkt, der Kill-Switch löst nie aus, und niemand erfährt es")
def kill_switch_nicht_schreibbar():
    b = Broker()
    e = bot(b)
    (e.ordner / "equity_guard.json").mkdir()
    e._equity_kill_halt(1000.0, S)
    assert e._equity_kill_halt(880.0, S), "Konto 12 % unter dem Hoch, keine Sperre, keine Meldung"


@fehler("mittel", "bot_engine.py:1273", "Nach einem Neustart fehlt der Wechselkurs im Journal: Gewinn und Verlust stehen in Dollar statt Euro")
def wechselkurs_nach_neustart():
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


@fehler("mittel", "bot_engine.py:990", "Not-Aus-Knopf: Journal rechnet Dollar-Gewinne als Euro und kennt den echten Verkaufskurs nicht")
def journal_nach_not_aus():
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


@fehler("mittel", "bot_engine.py:984", "Not-Aus-Knopf, während das Depot gerade nicht abrufbar ist: Es wird nichts verkauft, obwohl Verkaufen ginge")
def not_aus_ohne_depot():
    b, e = offen_mit_stop()
    b.stoere("GET", "/portfolio", 500, mal=9)
    r = e.kill()
    assert b.menge(AAA) == 0, f"{b.menge(AAA):g} Stück liegen noch da, gemeldet: {r['errors']}"


@fehler("mittel", "trading212_client.py:497", "Wiederholtes Storno, 'nicht gefunden' gilt als storniert: War die Order gerade ausgeführt, bleibt eine Position ohne Journal und Stop")
def storno_404_gilt_als_storniert():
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


@fehler("mittel", "trading212_client.py:280", "Trading 212 liefert keine Schrittweite mehr (gemeldet von Dilaras Claude): Es werden nur ganze Aktien gekauft, teure gar nicht")
def schrittweite_fehlt():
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
@fehler("niedrig", "risk_manager.py:54", "Meldet der Broker beim ersten Abruf des Tages Kontostand 0, ist das Tagesverlust-Limit den ganzen Tag aus")
def tagesstart_null():
    b = Broker(geld=1000.0)
    e = bot(b)
    b.stoere("GET", "/equity/account/cash", lambda: httpx.Response(200, json={}))
    e._tick(S)
    for geld in (1000.0, 940.0):                                          # -6 %
        UHR.vor(minutes=1)
        b.geld = geld
        e._tick(S)
    assert e.risk_manager.daily_limit_hit, "6 % Tagesverlust, das Limit von 3 % greift nicht"


@fehler("niedrig", "bot_engine.py:359", "Freigabe des Kill-Switch über \"halted\": false wirkt nicht, solange das Konto noch 10 % unter dem alten Hoch liegt")
def kill_switch_freigabe():
    b = Broker()
    e = bot(b)
    sicher(not e._equity_kill_halt(1000.0, S) and e._equity_kill_halt(880.0, S), "Kill-Switch loest nicht aus")
    datei = e.ordner / "equity_guard.json"
    datei.write_text(json.dumps({**json.loads(datei.read_text()), "halted": False}))
    assert not e._equity_kill_halt(880.0, S), "vom Menschen freigegeben, sofort wieder gesperrt"


@fehler("niedrig", "risk_manager.py:25", "Schrittweiten wie 0,05, 0,25 oder 0,5: Stückzahl wird ungültig oder aufgerundet (Risiko über 0,75 %)")
def krumme_schrittweiten():
    falsch = []
    for menge, schritt in ((1.37, 0.05), (1.37, 0.25), (1.6, 0.5), (0.7, 0.2)):
        r = round_quantity_to_step(menge, schritt)
        if r > menge or abs(r / schritt - round(r / schritt)) > 1e-6:
            falsch.append(f"{menge:g} mit Schritt {schritt:g} ergibt {r:g}")
    assert not falsch, ", ".join(falsch)


@fehler("niedrig", "bot_engine.py:718", "Kauf-Order liegt bis zu 1 Minute im Markt statt der eingestellten 20 Sekunden: Die Wartezeit der Abfragen zählt nicht mit")
def order_liegt_zu_lange():
    x = kaufsignal()
    x.b.limit_nach_s = 9999.0
    x.e._tick(x.st)
    zeit = {m: t for t, m, p, _ in x.b.anfragen if m in ("POST", "DELETE")}
    dauer = zeit["DELETE"] - zeit["POST"]
    assert dauer <= 30, f"{dauer:.0f} Sekunden"


@fehler("niedrig", "bot_engine.py:1076", "Alte Tagesdaten gelten als frisch: Liefert Yahoo nur Kerzen bis vor zwei Wochen, kauft der Bot auf ein altes Signal")
def alte_tagesdaten():
    x = kaufsignal()
    x.k.tage["AAA"] = kerzen(SIGNAL, bis="2026-02-24")
    x.e._tick(x.st)
    assert not x.b.kaeufe(), "gekauft auf eine Signalkerze vom 24.02., heute ist der 10.03."


@fehler("niedrig", "bot_engine.py:918", "Teil von Hand verkauft: Der Bot will die alte Menge verkaufen, wird abgelehnt und vergisst den Rest")
def teilverkauf_von_hand():
    b, e = offen_mit_stop({**S, "swing_broker_stop_enabled": True})
    b._bearbeite("DELETE", f"/equity/orders/{b.stops(AAA)[0]['id']}", None, {})
    b.depot[AAA][0] = 0.4
    b.titel[AAA]["kurs"] = 94.0
    UHR.vor(minutes=10)
    e._tick(S)
    assert b.menge(AAA) == 0 or trade(e, AAA), f"Journal geschlossen, {b.menge(AAA):g} Stück liegen weiter beim Broker, {len(b.stops())} Stops"


@fehler("niedrig", "broker_stop.py:80", "Bei mehreren Positionen: Ausgelöster Stop im Markt wird vor dem Abgleich vergessen, das Journal bekommt einen geratenen Kurs")
def stop_vor_dem_abgleich_vergessen():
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


@fehler("niedrig", "bot_engine.py:862", "Euro und Dollar fast gleich viel wert: Der Verkaufserlös in Euro wird als Dollar-Kurs ins Journal geschrieben")
def kontostand_kurs_nahe_paritaet():
    b = Broker(usd=0.98)
    e = bot(b)
    kaufe(e, b, AAA, 1.0, 100.0, 95.0)
    b.titel[AAA]["kurs"] = 94.0
    b.stoere("GET", "/history/orders", 500, mal=99)
    e._tick(S)
    z = geschlossen(e)
    sicher(z, "nicht verkauft")
    assert nah(z[0]["exit_price"], 94.0, 0.01), f"Journal: {z[0]['exit_price']:g} ({z[0]['exit_price_source']}), verkauft zu 94 Dollar"


# ================================================================ Auswertung
def main() -> None:
    nur = int(sys.argv[1]) if len(sys.argv) > 1 else None
    stand = {"OFFEN": 0, "BEHOBEN": 0, "ABLAUF PASST NICHT MEHR": 0}
    for nr, schwere, stelle, titel, fn in BEKANNTE_FEHLER:
        if nur not in (None, nr):
            continue
        frisch()
        try:
            fn()
            art, text = "BEHOBEN", "Diesen Ablauf als normalen Test in tests/test_bot_*.py uebernehmen und hier streichen"
        except AssertionError as exc:
            art, text = "OFFEN", str(exc)
        except Exception as exc:                                          # auch das macht die Suite nicht rot, ist aber zu klaeren
            art, text = "ABLAUF PASST NICHT MEHR", f"{type(exc).__name__}: {exc}"
        stand[art] += 1
        print(f"{art} {nr:2} [{schwere}] {stelle}  {titel}\n      -> {text}")
    print("BEKANNTE FEHLER: " + ", ".join(f"{n} {art.lower()}" for art, n in stand.items() if n))


if __name__ == "__main__":
    main()
