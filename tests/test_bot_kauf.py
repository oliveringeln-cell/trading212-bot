"""Tests: Der Kauf. Preisgrenze, Warten, Storno, Teilausfuehrung, Sperre nach unklarem Ausgang, Eintrag im Journal.
Echte Engine und echter Client vor einem nachgebauten Broker (tests/bot_hilfen.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_kauf.py   (aus dem Projektordner, venv aktiv)"""
import json

import httpx
from bot_hilfen import MELDUNGEN, S, UHR, Broker, Kurse, alle, be, bot, fehler, gemeldet, kaufe, nah, ohne_abfragepausen, trade

from app.strategy.swing_pullback import SwingSetup
from app.trading212_client import Trading212ApiError

AAA, EUR = "AAA_US_EQ", "BBBd_EQ"
BESTELL = {**S, "entry_limit_buffer_pct": 0.3, "entry_retry_cooldown_minutes": 30}      # so ruft der Swing-Weg _buy auf


def aufbau(kurs: float = 100.0, **k):
    MELDUNGEN.clear()
    b = Broker()
    b.neu(AAA, kurs)
    b.neu(EUR, kurs, waehrung="EUR")
    return b, bot(b, **k)


def gesperrt(e) -> bool:
    return e._order_unklar_sperre(S, [])


def unklar(e) -> bool:
    """Gilt der Kauf als unklar? Dann sind alle Einstiege gesperrt, und der Mensch wurde gewarnt."""
    return gesperrt(e) and gemeldet("unklar") > 0


# ================================================================ Kauf mit Preisgrenze
def test_01_kauf_mit_preisgrenze():
    """Gekauft wird mit Preisgrenze (Kurs + 0,3 %). Zurueck kommt der echte Kaufkurs, nicht der Signalkurs"""
    b, e = aufbau(kurs=100.1)
    order_id, menge, kurs, notiz = e._buy(AAA, 2.0, 100.0, BESTELL)
    assert b.gesendet == [("limit", {"ticker": AAA, "quantity": 2.0, "limitPrice": 100.3, "timeValidity": "DAY"})], b.gesendet
    assert (order_id, menge, kurs) == ("5000", 2.0, 100.1) and "Limit-Order @ 100.30" in notiz
    assert not unklar(e) and AAA not in e._no_fill_until
    for kurs, grenze in ((33.333, 33.43), (1000.0, 1003.0)):    # auf 2 Nachkommastellen
        b, e = aufbau(kurs=kurs)
        e._buy(AAA, 1.0, kurs, BESTELL)
        assert b.kaeufe()[0]["limitPrice"] == grenze


def test_02_warten_auf_die_ausfuehrung():
    """Wird die Order erst nach 19 Sekunden ausgefuehrt, zaehlt der Kauf. Gewartet wird rund 20 Sekunden bis 1 Minute"""
    b, e = aufbau()
    b.limit_nach_s = 19
    assert e._buy(AAA, 2.0, 100.0, BESTELL)[1] == 2.0
    assert not any(m == "DELETE" for _, m, _, _ in b.anfragen), "ausgefuehrte Order nicht stornieren"
    b, e = aufbau()
    b.limit_nach_s = 9999
    start = UHR.jetzt
    assert e._buy(AAA, 2.0, 100.0, BESTELL) is None
    storno = next(t for t, m, _, _ in b.anfragen if m == "DELETE")
    assert 20 <= storno - start <= 65, storno - start


def test_03_nicht_ausgefuehrt():
    """Laeuft der Kurs davon: Order storniert, kein Nachkauf ohne Preisgrenze, 30 Minuten Pause fuer diesen Titel"""
    b, e = aufbau(kurs=101.0)
    assert e._buy(AAA, 2.0, 100.0, BESTELL) is None
    assert [art for art, _ in b.gesendet] == ["limit"] and b.orders[0]["status"] == "CANCELLED" and not b.depot
    assert nah(e._no_fill_until[AAA] - UHR.jetzt, 30 * 60, 1) and not unklar(e)
    assert gemeldet("Kein Einstieg") == 1
    danach = [m for _, m, _, _ in b.anfragen]
    assert danach[danach.index("DELETE") + 1:] == ["GET"], "storniert und nichts im Depot: einmal nachsehen genuegt"
    b, e = aufbau(kurs=101.0)
    b.depot[AAA] = [0.0, 0.0]                                   # Titel steht im Depot, aber mit Bestand 0
    assert e._buy(AAA, 2.0, 100.0, BESTELL) is None and not unklar(e)


def test_04_teilweise_ausgefuehrt():
    """Nur ein Teil ausgefuehrt: Rest storniert, weitergerechnet wird mit der wirklich gekauften Menge"""
    b, e = aufbau()
    b.limit_anteil = 0.4
    order_id, menge, kurs, notiz = e._buy(AAA, 2.0, 100.0, BESTELL)
    assert menge == 0.8 and kurs == 100.0 and "teilweise" in notiz and not unklar(e)
    # ein winziger Rundungsrest gilt als vollstaendig, 1 % Fehlmenge nicht
    for anteil, voll in ((0.9995, True), (0.999, True), (0.99, False)):
        b, e = aufbau()
        b.limit_anteil = anteil
        assert ("teilweise" not in e._buy(AAA, 2.0, 100.0, BESTELL)[3]) == voll, anteil


def test_05_kurs_fehlt_dann_signalkurs():
    """Liefert der Broker keinen Kaufkurs, gilt der Signalkurs (nie 0)"""
    for art, signal, anteil in (("limit", 100.0, 1.0), ("limit", 100.0, 0.4), ("market", 77.0, 1.0)):
        b, e = aufbau()
        b.limit_anteil = anteil
        echt = e.client.get_position
        def ohne_kurs(t):
            p = echt(t)
            if p:
                p.average_price = 0.0
            return p
        e.client.get_position = ohne_kurs
        assert e._buy(AAA, 2.0, signal, {**BESTELL, "entry_order_type": art})[2] == signal


# ================================================================ Storno klappt nicht
def test_06_storno_zu_spaet_aber_gekauft():
    """Order wird genau beim Storno ausgefuehrt: Der Kauf wird erkannt, auch wenn das Depot ihn erst spaeter zeigt"""
    for spaeter in (0, 1, 2):                                   # so oft zeigt das Depot danach noch nichts
        b, e = aufbau()
        b.limit_nach_s = 9999
        echt, zustand = b._bearbeite, {"leer": spaeter, "storno": False}
        def dazwischen(methode, pfad, body, params):
            if methode == "DELETE":                             # im letzten Moment ausgefuehrt
                b._fuehre_aus(b.orders[0], 100.2)
                zustand["storno"] = True
            if zustand["storno"] and pfad == "/equity/portfolio" and zustand["leer"] > 0:
                zustand["leer"] -= 1
                return httpx.Response(200, json=[])
            return echt(methode, pfad, body, params)
        b._bearbeite = dazwischen
        r = e._buy(AAA, 2.0, 100.0, BESTELL)
        assert r is not None and r[1] == 2.0 and r[2] == 100.2 and not unklar(e), (spaeter, r)


def test_07_unklar_sperrt():
    """Storno abgelehnt und keine Position zu sehen, oder Depot nach dem Storno nicht lesbar: alle Einstiege gesperrt"""
    b, e = aufbau(kurs=101.0)
    b.stoere("DELETE", "5000", 500, mal=9)
    assert e._buy(AAA, 2.0, 100.0, BESTELL) is None and unklar(e)
    assert [art for art, _ in b.gesendet] == ["limit"]
    assert "nicht stornierbar" in json.loads((e.ordner / "order_unklar.json").read_text(encoding="utf-8"))["grund"]
    b, e = aufbau(kurs=101.0)
    echt = e.client.cancel_order
    def storno_dann_netz_weg(oid):
        echt(oid)
        b.stoere("GET", "/portfolio", 500, mal=3)
    e.client.cancel_order = storno_dann_netz_weg
    assert e._buy(AAA, 2.0, 100.0, BESTELL) is None and unklar(e)
    # einmal lesbar genuegt: storniert und keine Position heisst sicher nicht gekauft
    b, e = aufbau(kurs=101.0)
    echt2 = e.client.cancel_order
    def storno_dann_kurz_weg(oid):
        echt2(oid)
        b.stoere("GET", "/portfolio", 500, mal=2)
    e.client.cancel_order = storno_dann_kurz_weg
    assert e._buy(AAA, 2.0, 100.0, BESTELL) is None and not unklar(e) and AAA in e._no_fill_until


def test_08_order_ohne_nummer():
    """Order ohne Nummer kann der Bot nicht stornieren: gilt als unklar"""
    b, e = aufbau(kurs=101.0)
    echt = e.client.place_limit_order
    def ohne_nummer(*a, **k):
        r = echt(*a, **k)
        r.order_id = None
        return r
    e.client.place_limit_order = ohne_nummer
    assert e._buy(AAA, 2.0, 100.0, BESTELL) is None and unklar(e)
    assert not any(m == "DELETE" for _, m, _, _ in b.anfragen)


def test_09_so_lange_liegt_die_order_im_markt():
    """Die Order bleibt so lange im Markt wie eingestellt (20 Sekunden), mindestens aber 2 Sekunden. Dann wird storniert"""
    for eingestellt in (20, 5, 0):
        b, e = aufbau(kurs=101.0)
        ohne_abfragepausen(e)
        start = UHR.jetzt
        assert e._buy(AAA, 2.0, 100.0, {**BESTELL, "entry_fill_timeout_seconds": eingestellt}) is None
        gewartet = next(t for t, m, _, _ in b.anfragen if m == "DELETE") - start
        assert max(eingestellt, 2) <= gewartet < max(eingestellt, 2) + 2, (eingestellt, gewartet)


def test_10_nachsehen_nach_dem_storno():
    """Nach dem Storno sieht der Bot nach 1 Sekunde ins Depot. Klappte das Storno nicht, noch einmal nach 4 und nach 7 Sekunden"""
    for sekunde in (1, 4, 7):
        b, e = aufbau()
        ohne_abfragepausen(e)
        b.limit_nach_s = 9999
        storno = []
        def storno_scheitert():
            storno.append(UHR.jetzt)
            b.orders[0]["ab"] = UHR.jetzt + sekunde - 0.1       # wird kurz vor diesem Blick ins Depot ausgefuehrt
            return httpx.Response(500, text="Fehler")
        b.stoere("DELETE", "5000", storno_scheitert, mal=9)
        r = e._buy(AAA, 2.0, 100.0, BESTELL)
        assert r is not None and r[1] == 2.0 and not unklar(e), sekunde
        assert UHR.jetzt - storno[-1] < sekunde + 0.5, "nicht laenger warten als noetig: So lange prueft niemand die Stops"
    b, e = aufbau()                                             # ein Teil wird im letzten Moment gekauft, das Depot zeigt ihn spaeter
    ohne_abfragepausen(e)
    b.limit_nach_s, b.depot_nach_s = 9999, 0.9
    echt = e.client.cancel_order
    def teil_gekauft_dann_storniert(nr):
        b._fuehre_aus(b.orders[0], 100.0, 0.4)
        b.orders[0]["status"] = "NEW"
        echt(nr)
    e.client.cancel_order = teil_gekauft_dann_storniert
    assert e._buy(AAA, 2.0, 100.0, BESTELL)[1] == 0.8


# ================================================================ Marktorder
def test_11_limit_abgelehnt_dann_marktorder():
    """Lehnt der Broker die Limit-Order ab, folgt genau eine Marktorder. Kaufkurs kommt aus dem Depot"""
    b, e = aufbau(kurs=100.4)
    b.stoere("POST", "/limit", (400, "limit orders not allowed"))
    order_id, menge, kurs, notiz = e._buy(AAA, 2.0, 100.0, BESTELL)
    assert [art for art, _ in b.gesendet] == ["limit", "market"] and b.gesendet[1][1]["quantity"] == 2.0
    assert (order_id, menge, kurs) == ("5000", 2.0, 100.4) and "Limit abgelehnt" in notiz
    b, e = aufbau()
    b.stoere("POST", "/limit", (400, "nein"))
    b.stoere("POST", "/market", (400, "auch nicht"))
    fehler(Trading212ApiError, e._buy, AAA, 2.0, 100.0, BESTELL)
    assert not b.depot and not gesperrt(e)


def test_12_einstellung_marktorder():
    """Einstellung 'market': direkt Marktorder. Depot kurz nicht lesbar: mehrfach nachsehen, sonst Signalkurs"""
    st = {**BESTELL, "entry_order_type": "market"}
    b, e = aufbau(kurs=100.4)
    order_id, menge, kurs, notiz = e._buy(AAA, 2.0, 100.0, st)
    assert (order_id, menge, kurs) == ("5000", 2.0, 100.4) and notiz.startswith("Marktorder")
    assert [art for art, _ in b.gesendet] == ["market"]
    for mal, erlaubt in ((3, [100.4]), (4, [100.0, 100.4])):
        b, e = aufbau(kurs=100.4)
        echt = b._neue_order
        def danach_gestoert(*a):                                # ab der Order ist das Depot eine Weile nicht lesbar
            b.stoere("GET", "/portfolio", 500, mal=mal)
            return echt(*a)
        b._neue_order = danach_gestoert
        assert e._buy(AAA, 2.0, 100.0, st)[2] in erlaubt, mal
    b, e = aufbau(kurs=100.4)
    ohne_abfragepausen(e)
    b.depot_nach_s = 2.5                                        # das Depot zeigt den Kauf verspaetet
    assert e._buy(AAA, 2.0, 100.0, st)[2] == 100.4


def test_13_trockenlauf():
    """Trockenlauf (dry_run): kein einziger Kontakt zum Broker"""
    b, e = aufbau(trocken=True)
    assert e._buy(AAA, 2.0, 100.0, BESTELL) == (None, 2.0, 100.0, "dry_run")
    assert not b.anfragen


# ================================================================ Sperre nach unklarem Kauf
def test_14_sperre_erinnert_alle_6_stunden():
    """Solange die Sperre gilt, wird der Mensch alle 6 Stunden erinnert. Eine unbekannte Position wird genannt"""
    b, e = aufbau()
    b.stoere("POST", "/limit", "verschluckt")
    assert e._buy(AAA, 2.0, 100.0, BESTELL) is None
    info = json.loads((e.ordner / "order_unklar.json").read_text(encoding="utf-8"))
    assert info["gesperrt"] is True and info["ticker"] == AAA and info["zeit"].startswith("2026-03-10T15:0") and info["grund"]
    MELDUNGEN.clear()
    depot = lambda: e.client.get_portfolio()
    b.depot.update({AAA: [0.0, 0.0], EUR: [5.0, 100.0]})        # Bestand 0 und andere Aktien sind nicht gemeint
    UHR.vor(hours=6)
    positionen = depot()
    assert e._order_unklar_sperre(S, positionen) and not MELDUNGEN, "nach genau 6 Stunden noch ruhig"
    UHR.vor(seconds=1)
    assert e._order_unklar_sperre(S, positionen) and gemeldet("keine unbekannte Position") == 1
    b.depot[AAA] = [2.0, 100.0]
    UHR.vor(hours=5, minutes=59)
    assert e._order_unklar_sperre(S, depot()) and len(MELDUNGEN) == 1
    UHR.vor(minutes=2)
    e._order_unklar_sperre(S, depot())
    assert gemeldet("OHNE Eintrag im Journal") == 1
    kaufe(e, b, AAA, 2.0, 100.0, 96.0)                          # vom Menschen nachgetragen: bekannt
    kaufe(e, b, "ANDERE_US_EQ", 2.0, 100.0, 96.0)
    UHR.vor(hours=7)
    e._order_unklar_sperre(S, depot())
    assert gemeldet("OHNE Eintrag im Journal") == 1 and gemeldet("keine unbekannte Position") == 2


def test_15_neustart_erinnert_sofort():
    """Nach einem Neustart meldet sich die Sperre sofort, danach wieder nur alle 6 Stunden"""
    b, e = aufbau()
    (e.ordner / "order_unklar.json").write_text('{"gesperrt": true, "ticker": "AAA_US_EQ"}', encoding="utf-8")
    e2 = bot(b, ordner=e.ordner)
    for _ in range(3):
        assert e2._order_unklar_sperre(S, [])
    assert gemeldet("Einstiege gesperrt") == 1
    assert e2._buy(AAA, 1.0, 100.0, BESTELL) is None and not b.gesendet
    for inhalt in ("[1, 2]", "kaputt", '"text"'):               # Datei da, aber Unsinn: im Zweifel gesperrt
        (e.ordner / "order_unklar.json").write_text(inhalt, encoding="utf-8")
        assert e2._order_unklar_sperre(S, []), inhalt
    (e.ordner / "order_unklar.json").write_text('{"gesperrt": false}', encoding="utf-8")
    assert not e2._order_unklar_sperre(S, [])


def test_16_freigabe_wirkt_auch_ohne_datei():
    """Sperre nur im Speicher (Datei nicht schreibbar): gilt weiter. Einmal gespeichert, hebt Loeschen sie auf"""
    b, e = aufbau()
    richtig = e._order_unklar_datei()
    def platte_voll():                                          # ab jetzt laesst sich nichts mehr speichern, und die Antwort fehlt
        e._order_unklar_datei = lambda: e.ordner / "fehlt" / "order_unklar.json"
        raise httpx.ReadTimeout("keine Antwort")
    b.stoere("POST", "/limit", platte_voll)
    e._buy(AAA, 1.0, 100.0, BESTELL)
    assert gesperrt(e) and unklar(e)
    e._order_unklar_datei = lambda: richtig
    richtig.write_text('{"gesperrt": false}', encoding="utf-8")            # Mensch gibt frei
    assert not gesperrt(e)
    richtig.unlink()
    assert not gesperrt(e), "Freigabe muss auch die Kopie im Speicher aufheben"


# ================================================================ Einstieg im Swing-Weg
def setup(stop: float = 96.0, trigger: float = 100.0) -> SwingSetup:
    return SwingSetup(True, "Pullback-Setup: Test", trigger=trigger, stop=stop, atr=2.5, close=99.0, ret_lookback=0.2)


def steige_ein(b, e, ticker=AAA, kurs=100.0, stop=96.0, geld=1000.0, frei=1000.0, st=S, markt="US") -> float:
    return e._enter_swing({"t212_ticker": ticker, "yf_symbol": ticker.split("_")[0], "market": markt}, setup(stop), kurs, 3.0,
                          geld, frei, st)


def test_17_einstieg_haelt_das_risiko_ein():
    """Ein Einstieg riskiert hoechstens 0,75 % vom Konto, auch wenn zum schlechtesten erlaubten Preis gekauft wird"""
    for konto, stueck in ((1000.0, 2.18), (100000.0, 218.02)):
        b, e = aufbau()
        b.geld = konto
        ausgegeben = steige_ein(b, e, geld=konto, frei=konto)
        menge = b.kaeufe()[0]["quantity"]
        verlust = menge * (100.3 - 96.0) * 0.8                  # Kauf am Limit, Verkauf am Stop, in Euro
        assert 0.0074 < verlust / konto <= 0.0075, (konto, verlust)
        assert menge == stueck == b.menge(AAA) and nah(ausgegeben, stueck * 100.0 * 0.8)


def test_18_journal_kennt_den_echten_kauf():
    """Im Journal stehen echte Menge, echter Kurs, Stop, Ziel (8R) und Order-Nummer. Stop liegt sofort im Markt"""
    b, e = aufbau(kurs=100.2)
    b.limit_anteil = 0.5
    ausgegeben = steige_ein(b, e)
    t = trade(e, AAA)
    assert t["quantity"] == 1.09 and t["entry_price"] == 100.2 and t["signal_price"] == 100.0
    assert t["stop_loss"] == t["initial_stop_loss"] == 96.0 and nah(t["take_profit"], 100.2 + 8 * 4.2)
    assert t["atr_at_entry"] == 2.5 and t["data_age_min"] == 3.0 and t["t212_entry_order_id"] == "5000"
    assert t["yf_symbol"] == "AAA" and t["entry_reason"].startswith("Swing-Pullback: Pullback-Setup")
    assert nah(ausgegeben, 1.09 * 100.2 * 0.8)
    stop = b.stops(AAA)
    assert len(stop) == 1 and stop[0]["quantity"] == -1.09 and stop[0]["stopPrice"] == 95.71      # 96 minus 0,3 %
    assert gemeldet("Swing-Kauf") == 1 and gemeldet("Stop im Markt") == 1


def test_19_kein_einstieg():
    """Kein Einstieg: Kurs am Stop, kein Wechselkurs, zu wenig Geld, Kauf nicht zustande gekommen"""
    b, e = aufbau()
    for ticker, markt in ((AAA, "US"), (EUR, "EU")):
        for kurs in (96.0, 95.0):                               # auf dem Stop, unter dem Stop
            assert steige_ein(b, e, ticker=ticker, markt=markt, kurs=kurs) == 0, (ticker, kurs)
    assert steige_ein(b, e, frei=2.0) == 0 and steige_ein(b, e, frei=0.0) == 0
    assert not b.gesendet
    b, e = aufbau(kurse=Kurse())
    be.fetch_candles = lambda *a, **k: (_ for _ in ()).throw(be.MarketDataError("kein Kurs"))
    assert steige_ein(b, e) == 0 and not b.gesendet
    b, e = aufbau(kurs=105.0)
    assert steige_ein(b, e) == 0 and trade(e, AAA) is None and not b.stops()


def test_20_mindestgroesse():
    """Orders unter 2 Euro werden nicht gesendet, ab 2 Euro schon"""
    for frei, gekauft in ((2.5, 0.03), (2.0, 0)):               # 0,03 Stueck = 2,40 EUR; 0,02 Stueck = 1,60 EUR
        b, e = aufbau()
        steige_ein(b, e, frei=frei)
        assert b.menge(AAA) == gekauft, (frei, b.menge(AAA))
    b, e = aufbau(kurs=250.0)                                   # genau 2,00 EUR: 0,01 Stueck zu 250 USD
    b.usd = 0.8
    assert steige_ein(b, e, kurs=250.0, stop=240.0, frei=2.1) > 0 and b.menge(AAA) == 0.01
    b, e = aufbau()                                             # Mindestwert aus, Geld reicht nicht fuer 0,01 Stueck
    assert steige_ein(b, e, frei=0.5, st={**S, "swing_min_order_value": 0.0}) == 0.0 and not b.gesendet, "nie 0 Stueck bestellen"


def test_21_gebuehren_check():
    """USD-Aktie: Stopabstand muss mindestens 5-mal die Gebuehr sein (1,5 %). Euro-Aktie ohne Gebuehr: egal"""
    for ticker, stop, erlaubt in ((AAA, 98.6, False), (AAA, 98.51, False), (AAA, 98.5, True), (AAA, 98.49, True), (EUR, 98.6, True)):
        b, e = aufbau()
        ausgegeben = steige_ein(b, e, ticker=ticker, stop=stop, markt="US" if ticker == AAA else "EU")
        assert bool(b.gesendet) == erlaubt and (ausgegeben > 0 if erlaubt else ausgegeben == 0), (ticker, stop, ausgegeben)
    b, e = aufbau()                                             # Waehrung unklar: lieber mit Gebuehr rechnen
    e.client.is_fx_trade = lambda t: 1 / 0
    steige_ein(b, e, ticker=EUR, stop=98.6, markt="EU")
    assert not b.gesendet


def test_22_schrittweite_unbekannt():
    """Schrittweite nicht abrufbar: nur ganze Stuecke kaufen"""
    b, e = aufbau()
    e.client.get_min_trade_quantity = lambda t: 1 / 0
    steige_ein(b, e, geld=1500.0, frei=1500.0)
    assert b.menge(AAA) == 3.0, "3,27 abgerundet auf 3"


def test_23_kauf_unter_dem_stop_ziel():
    """Faellt der Kurs beim Kauf unter den Stop, liegt das Ziel nicht unter dem Kaufkurs"""
    b, e = aufbau(kurs=95.0)
    steige_ein(b, e)
    assert trade(e, AAA)["take_profit"] == 95.0 and trade(e, AAA)["stop_loss"] == 96.0


if __name__ == "__main__":
    alle(globals(), "Kauf")
