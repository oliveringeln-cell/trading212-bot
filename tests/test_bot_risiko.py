"""Tests: Positionsgroesse, Wechselkurs, Tagesverlust-Limit und Kill-Switch.
Echte Engine und echter Client vor einem nachgebauten Broker (tests/bot_hilfen.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_risiko.py   (aus dem Projektordner, venv aktiv)"""
import json
import threading

from bot_hilfen import MELDUNGEN, S, UHR, Broker, Kurse, alle, be, bot, gemeldet, kaufe, kaufsignal, kerzen, nah, trade

from app.risk_manager import RiskManager, round_quantity_to_step
from app.state import BotStatus

AAA, EUR = "AAA_US_EQ", "BBBd_EQ"


# ================================================================ Positionsgroesse
def groesse(konto=1000.0, frei=1000.0, kurs=100.0, stop=95.0, schritt=0.01, fx=1.0, st=S):
    return RiskManager(st).calculate_swing_position_size(equity=konto, free_cash=frei, entry_price=kurs, stop_price=stop,
                                                         take_profit_price=140.0, quantity_step=schritt, fx_rate=fx)


def test_01_risiko_je_trade():
    """Der Verlust am Stop ist hoechstens 0,75 % vom Konto, und die erlaubte Groesse wird auch genutzt"""
    r = groesse()
    assert r.quantity == 1.5 and r.risk_amount == 7.5                     # 7,50 EUR Risiko / 5 EUR Abstand
    assert r.stop_loss_price == 95.0 and r.take_profit_price == 140.0
    assert groesse(stop=98.0).quantity == 3.75 and groesse(stop=90.0).quantity == 0.75
    assert groesse(konto=2000.0, frei=2000.0).quantity == 3.0
    assert groesse(fx=0.8).quantity == 1.87, "Dollar-Aktie: Abstand 5 USD = 4 EUR"


def test_02_grenzen():
    """Hoechstens 40 % des Kontos in einer Position, hoechstens 99 % des freien Geldes"""
    assert groesse(stop=99.0).quantity == 4.0                             # 40 % von 1000 = 400 EUR
    assert groesse(stop=99.0, fx=0.8).quantity == 5.0
    assert groesse(stop=99.0, frei=200.0).quantity == 1.98                # 99 % von 200 = 198 EUR
    assert groesse(stop=99.0, frei=200.0, fx=0.8).quantity == 2.47        # 198 EUR / 80 EUR
    assert groesse(frei=0.0).quantity == 0 and groesse(frei=-50.0).quantity == 0


def test_03_alle_grenzen_immer():
    """Quer durch viele Konten, Kurse und Stops: Keine Grenze wird je ueberschritten, eine wird immer ausgenutzt"""
    n = 0
    for konto in (150.0, 1000.0, 25000.0):
        for frei_teil in (0.1, 0.5, 1.0):
            for kurs in (0.8, 7.35, 99.9, 640.0):
                for abstand in (0.005, 0.02, 0.08, 0.3):
                    for fx in (1.0, 0.8, 1.17):
                        r = groesse(konto, konto * frei_teil, kurs, kurs * (1 - abstand), 0.0001, fx)
                        eur = r.quantity * kurs * fx
                        teil = (r.quantity * kurs * abstand * fx / (konto * 0.0075), eur / (konto * 0.4),
                                eur / (konto * frei_teil * 0.99))
                        assert max(teil) <= 1 + 1e-9, (konto, frei_teil, kurs, abstand, fx, teil)
                        assert max(teil) >= 0.95, "nicht unnoetig klein"
                        n += 1
    assert n == 432


def test_04_sonderfaelle():
    """Stop am oder ueber dem Kurs oder Kurs 0: kein Absturz, Grenzen gelten weiter"""
    assert groesse(stop=100.0).quantity == 4.0 and groesse(stop=105.0).quantity == 4.0
    assert groesse(kurs=0.0, stop=0.0).quantity == 0 and groesse(kurs=0.5, stop=0.45).quantity == 150.0
    r = RiskManager(S).calculate_swing_position_size(equity=1000.0, free_cash=1000.0, entry_price=100.0, stop_price=93.0,
                                                     take_profit_price=140.0)
    assert nah(r.quantity, 7.5 / 7, 1e-6), "ohne Angaben: feinste Schrittweite, gleiche Waehrung"


def test_05_stueckzahl_abrunden():
    """Stueckzahl wird auf die Schrittweite des Brokers abgerundet, nie aufgerundet"""
    for menge, schritt, soll in ((1.999, 0.01, 1.99), (1.999, 0.1, 1.9), (1.999, 1.0, 1.0), (0.999, 1.0, 0.0), (12.0, 5.0, 10.0),
                                 (0.123456789, 0.000001, 0.123456), (0.29, 0.01, 0.29), (0.3, 0.1, 0.3), (2.0, 0.0001, 2.0),
                                 (0.00009, 0.0001, 0.0), (1234.5678, 0.001, 1234.567)):
        assert round_quantity_to_step(menge, schritt) == soll, (menge, schritt, round_quantity_to_step(menge, schritt))
    for menge, schritt in ((0.0, 0.01), (-1.0, 0.01), (5.0, 0.0), (5.0, -0.1)):
        assert round_quantity_to_step(menge, schritt) == 0.0
    for i in range(1, 3000, 7):
        for schritt in (1.0, 0.1, 0.01, 0.001):
            r = round_quantity_to_step(i * 0.01237, schritt)
            assert r <= i * 0.01237 + 1e-9 and i * 0.01237 - r < schritt and nah(r / schritt, round(r / schritt), 1e-6)


# ================================================================ Wechselkurs
def fx_aufbau():
    b, k = Broker(), Kurse()
    b.neu(AAA, 100.0)
    b.neu(EUR, 100.0, waehrung="EUR")
    b.neu("OHNE_US_EQ", 100.0, waehrung="")
    return b, k, bot(b, kurse=k)


def test_06_wechselkurs():
    """Dollar-Kurse werden mit dem Tageskurs in Euro umgerechnet, Euro-Aktien gar nicht. Abruf einmal am Tag"""
    b, k, e = fx_aufbau()
    assert nah(e._fx_to_account(AAA, "US", S), 0.8) and e._fx_to_account(EUR, "EU", S) == 1.0
    k.tage["EURUSD=X"] = kerzen([1.0, 1.6])
    assert nah(e._fx_to_account(AAA, "US", S), 0.8) and k.abrufe == [("1d", "EURUSD=X")], "heute schon geladen"
    UHR.vor(days=1)
    assert nah(e._fx_to_account(AAA, "US", S), 1 / 1.6), "letzter Tageskurs zaehlt"
    b, k, e = fx_aufbau()
    k.tage["EURUSD=X"] = kerzen([0.95] * 5)
    assert nah(e._fx_to_account(AAA, "US", S), 1 / 0.95), "auch wenn der Dollar mehr wert ist als der Euro"


def test_07_wechselkurs_fehlt():
    """Kein Wechselkurs: kein Einstieg (None) statt eines geratenen Kurses. Der von gestern ist besser als keiner"""
    for kaputt in (be.MarketDataError("weg"), kerzen([0.0]), kerzen([-1.0]), kerzen([]), kerzen([1.0]).drop(columns="close"),
                   kerzen([1.0]).assign(close="n/a")):
        b, k, e = fx_aufbau()
        k.tage["EURUSD=X"] = kaputt
        assert e._fx_to_account(AAA, "US", S) is None, kaputt
    b, k, e = fx_aufbau()
    e._fx_to_account(AAA, "US", S)
    UHR.vor(days=1)
    k.tage["EURUSD=X"] = be.MarketDataError("weg")
    assert nah(e._fx_to_account(AAA, "US", S), 0.8)
    b, k, e = fx_aufbau()                                                 # Waehrung unbekannt: nur in der EU als Euro annehmen
    assert e._fx_to_account("OHNE_US_EQ", "US", S) is None and e._fx_to_account("OHNE_US_EQ", "EU", S) == 1.0
    e.client.get_account_currency = lambda: ""
    assert e._fx_to_account(AAA, "US", S) is None and e._fx_to_account(EUR, "EU", S) == 1.0
    e.client.get_instrument_metadata = lambda t: 1 / 0
    assert e._fx_to_account(AAA, "US", S) is None and e._fx_to_account(EUR, "EU", S) == 1.0


def test_08_wechselkurs_im_journal():
    """Der Gewinn im Journal nutzt denselben Wechselkurs. Dafuer wird nie extra etwas abgerufen"""
    def gewinn(e, b, ticker):                                             # 2 Stueck zu 100 gekauft, zu 110 verkauft
        return e._close_in_journal(kaufe(e, b, ticker, 2.0, 100.0, 96.0), ticker, 110.0, "Test", None, {**S, "fx_fee_pct": 0.0})
    b, k, e = fx_aufbau()
    e._fx_to_account(AAA, "US", S)
    k.abrufe.clear()
    assert nah(gewinn(e, b, AAA), 16.0) and nah(gewinn(e, b, EUR), 20.0) and nah(gewinn(e, b, "OHNE_US_EQ"), 20.0) and not k.abrufe
    e.client.get_instrument_metadata = lambda t: 1 / 0                    # Waehrung nicht abrufbar: trotzdem eintragen
    assert nah(gewinn(e, b, AAA), 20.0)
    b, k, e = fx_aufbau()
    e._fx_to_account(AAA, "US", S)
    e.client.get_account_currency = lambda: None
    assert nah(gewinn(e, b, AAA), 20.0)


# ================================================================ Tagesverlust-Limit
def test_09_tagesverlust_limit():
    """Ab 3 % Verlust gegenueber dem Tagesbeginn ist Schluss fuer heute, auch wenn das Konto sich erholt"""
    r = RiskManager(S)
    assert r.check_daily_drawdown(500.0) is False and r.equity_at_day_start is None and r.daily_limit_hit is False
    r.register_equity_snapshot(1000.0)
    for konto, erreicht in ((1000.0, False), (1050.0, False), (970.01, False), (970.0, True), (990.0, True), (1200.0, True)):
        r.register_equity_snapshot(konto)
        assert r.check_daily_drawdown(konto) is erreicht and r.daily_limit_hit is erreicht, konto
        assert r.equity_at_day_start == 1000.0, "Tagesbeginn bleibt stehen"
    UHR.vor(days=1)                                                       # neuer Tag: neuer Startwert, Limit wieder frei
    r.register_equity_snapshot(960.0)
    assert r.equity_at_day_start == 960.0 and r.check_daily_drawdown(960.0) is False and r.daily_limit_hit is False
    assert r.check_daily_drawdown(931.3) is False and r.check_daily_drawdown(931.1) is True
    klein = RiskManager(S)
    klein.register_equity_snapshot(0.5)
    assert klein.check_daily_drawdown(0.4) is True, "gilt auch fuer winzige Konten"
    leer = RiskManager(S)
    leer.register_equity_snapshot(0.0)
    assert leer.check_daily_drawdown(0.0) is False, "Kontostand 0 beim Start: kein Absturz"


def drawdown(konto_start: float, konto_jetzt: float, st: dict = None):
    """Bot startet mit konto_start, verliert dann (fremde Position faellt) und bekommt ein Kaufsignal."""
    x = kaufsignal(einstellungen=st, geld=konto_start)
    signal = x.k.jetzt.pop("AAA")                                         # erst einmal kein Signal
    x.e._tick(x.st)
    assert not x.b.gesendet
    x.b.geld = konto_jetzt
    x.k.jetzt["AAA"] = signal
    return x


def test_10_tageslimit_stoppt_kaeufe():
    """Tageslimit erreicht: trotz Signal kein Kauf, eine Meldung am Tag, am naechsten Tag geht es weiter"""
    x = drawdown(1000.0, 969.0)
    for _ in range(3):
        x.e._tick(x.st)
    assert not x.b.gesendet and x.e.state.status == BotStatus.DAILY_LIMIT and gemeldet("Daily-Drawdown-Limit") == 1
    UHR.vor(days=1)
    x.e._tick(x.st)
    assert x.e.state.status == BotStatus.RUNNING and len(x.b.kaeufe()) == 1
    x.b.geld -= 50.0
    x.e._tick(x.st)
    assert gemeldet("Daily-Drawdown-Limit") == 2, "neuer Tag, neue Meldung"
    x = drawdown(1000.0, 975.0)                                           # unter dem Limit: Kauf erlaubt
    x.e._tick(x.st)
    assert len(x.b.kaeufe()) == 1 and x.e.state.status == BotStatus.RUNNING and gemeldet("Daily-Drawdown-Limit") == 2


def test_11_tageslimit_schuetzt_offene_positionen():
    """Auch nach dem Tageslimit arbeitet der Stop offener Positionen weiter"""
    x = drawdown(1000.0, 900.0)
    kaufe(x.e, x.b, "ALT_US_EQ", 1.0, 50.0, 45.0)
    x.b.titel["ALT_US_EQ"]["kurs"] = 44.0
    x.e._tick(x.st)
    assert trade(x.e, "ALT_US_EQ") is None and not x.b.kaeufe()


# ================================================================ Kill-Switch
def halt(e, konto, st=S) -> bool:
    return e._equity_kill_halt(konto, st)


def merker(e) -> dict:
    d = json.loads((e.ordner / "equity_guard.json").read_text())
    return {k: d[k] for k in ("peak", "halted", "last_equity", "ts")}     # weitere Felder sind erlaubt


def test_12_kill_switch():
    """Zwei Durchlaeufe lang mehr als 10 % unter dem Hoch: keine Kaeufe mehr. Auch nicht nach Erholung oder Neustart"""
    b = Broker()
    e = bot(b)
    for konto, soll in ((1000.0, False), (1100.0, False), (1100.0, False), (1000.0, False), (990.0, False), (989.9, True), (989.9, True),
                        (985.0, True), (1000.0, True), (1500.0, True)):
        assert halt(e, konto) is soll, konto
    assert gemeldet("NOT-AUS") == 1 and gemeldet("989.90") == 1
    assert halt(bot(b, ordner=e.ordner), 1500.0) is True, "Neustart hebt den Kill-Switch nicht auf"
    (e.ordner / "equity_guard.json").unlink()                             # Freigabe durch den Menschen
    assert halt(e, 989.9) is False and merker(e)["peak"] == 989.9


def test_12b_ein_einzelner_falscher_kontowert():
    """Ein einziger falscher Kontowert haelt nur diesen einen Durchlauf auf, sperrt nicht und zaehlt nicht als Hoch"""
    e = bot(Broker())
    for konto, soll in ((1000.0, False), (1000.0, False), (500.0, True), (1000.0, False), (9000.0, False), (1000.0, False), (901.0, False)):
        assert halt(e, konto) is soll, konto
    assert merker(e)["halted"] is False and merker(e)["peak"] == 1000.0 and not MELDUNGEN


def test_13_kill_switch_zustand():
    """Hoch, letzter Stand und Sperre stehen in equity_guard.json. Freigabe auch ueber \"halted\": false"""
    e = bot(Broker())
    start = int(UHR.jetzt)
    halt(e, 1000.004)
    assert merker(e) == {"peak": 1000.0, "halted": False, "last_equity": 1000.0, "ts": start}
    UHR.vor(seconds=600)
    halt(e, 1000.0)
    assert merker(e)["ts"] == start
    UHR.vor(seconds=1)
    halt(e, 1000.0)
    assert merker(e)["ts"] == start + 601, "Lebenszeichen alle 10 Minuten"
    UHR.vor(seconds=5)
    halt(e, 950.0)
    assert merker(e) == {"peak": 1000.0, "halted": False, "last_equity": 950.0, "ts": start + 601}
    halt(e, 800.0)
    assert merker(e)["halted"] is False, "erst der zweite Durchlauf zaehlt"
    halt(e, 800.0)
    assert merker(e)["halted"] is True
    (e.ordner / "equity_guard.json").write_text(json.dumps({**merker(e), "halted": False}))
    assert halt(e, 950.0) is False
    e = bot(Broker())
    halt(e, 1000.456)
    assert merker(e) == {"peak": 1000.46, "halted": False, "last_equity": 1000.46, "ts": int(UHR.jetzt)}, "auf den Cent"


def test_14_kill_switch_ohne_wirkung():
    """Wert 0 schaltet den Kill-Switch ab. Ein Kontostand 0 (leere Antwort) loest ihn nicht aus"""
    e = bot(Broker())
    aus = {**S, "equity_kill_pct": 0.0}
    assert halt(e, 1000.0, aus) is False and halt(e, 100.0, aus) is False
    assert not (e.ordner / "equity_guard.json").exists()
    halt(e, 1000.0)
    assert halt(e, 0.0) is False and halt(e, -5.0) is False and merker(e)["last_equity"] == 1000.0
    fein = {**S, "equity_kill_pct": 0.5}
    e = bot(Broker())
    assert halt(e, 1000.0, fein) is False and halt(e, 995.0, fein) is False and halt(e, 994.9, fein) is True
    e = bot(Broker())
    assert halt(e, 0.5) is False and halt(e, 0.4) is True, "gilt auch fuer winzige Konten"
    e = bot(Broker())
    (e.ordner / "equity_guard.json").write_text("{kaputt")                # unlesbar oder nicht schreibbar: kein Absturz
    halt(e, 1000.0)
    e = bot(Broker())
    (e.ordner / "equity_guard.json").mkdir()
    halt(e, 1000.0)


def test_15_kill_switch_stoppt_kaeufe():
    """Kill-Switch im ganzen Durchlauf: trotz Signal kein Kauf, der Stop offener Positionen arbeitet weiter"""
    x = drawdown(1000.0, 899.0, st={"daily_drawdown_limit_pct": 50.0})
    kaufe(x.e, x.b, "ALT_US_EQ", 0.01, 50.0, 45.0)
    x.b.titel["ALT_US_EQ"]["kurs"] = 44.0
    x.e._tick(x.st)
    assert not gemeldet("NOT-AUS") and not x.b.kaeufe() and trade(x.e, "ALT_US_EQ") is None
    x.e._tick(x.st)
    assert gemeldet("NOT-AUS") == 1 and not x.b.kaeufe()
    x.b.geld = 2000.0
    x.e._tick(x.st)
    assert not x.b.kaeufe()
    x = drawdown(1000.0, 901.0, st={"daily_drawdown_limit_pct": 50.0})    # knapp darueber: Kauf erlaubt
    x.e._tick(x.st)
    assert len(x.b.kaeufe()) == 1


# ================================================================ Der ganze Durchlauf
def test_16_pause():
    """Pause: keine Kaeufe, der Status bleibt PAUSED. Nach dem Fortsetzen wird wieder gekauft"""
    x = kaufsignal()
    x.e._thread = threading.current_thread()                    # als liefe die Schleife: Pausieren geht nur, wenn der Bot laeuft
    x.e.pause()
    x.e._tick(x.st)
    assert not x.b.gesendet and x.e.state.status == BotStatus.PAUSED
    x.e.resume()
    x.e._tick(x.st)
    assert len(x.b.kaeufe()) == 1 and x.e.state.status == BotStatus.RUNNING


def test_17_kontostand_ohne_summe():
    """Fehlt die Gesamtsumme vom Broker, zaehlt freies Geld plus investiertes. Danach richtet sich die Groesse"""
    x = kaufsignal()
    x.b.neu("HAND_US_EQ", 100.0); x.b.depot["HAND_US_EQ"] = [4.0, 100.0]      # darin stecken die 400 Euro: Stuecke eines Menschen in einem anderen Titel
    echt = x.e.client.get_account_cash
    def ohne_summe():
        c = echt()
        c.free, c.invested, c.total = 600.0, 400.0, 0.0
        return c
    x.e.client.get_account_cash = ohne_summe
    x.e._tick(x.st)
    assert x.b.kaeufe()[0]["quantity"] == 1.12 and x.e.risk_manager.equity_at_day_start == 1000.0


def test_18_anzeige_im_dashboard():
    """Das Dashboard zeigt Konto, Positionen, Gewinn von heute und Tagesbeginn, nach einem Kauf sofort den neuen Stand"""
    x = kaufsignal()
    kaufe(x.e, x.b, "ALT_US_EQ", 1.0, 50.0, 45.0)
    x.e.journal.log_exit(1, exit_price=60.0, exit_reason="x", t212_exit_order_id=None)
    x.b.depot.clear()
    gesehen = []
    echt = x.e._tick_swing
    x.e._tick_swing = lambda *a: (gesehen.append(x.e.state.snapshot()), echt(*a))
    x.e._tick(x.st)
    vorher, nachher = gesehen[0], x.e.state.snapshot()
    assert vorher["account_cash"] == {"free": 1000.0, "total": 1000.0, "invested": 0.0, "ppl": 0.0} and vorher["positions"] == []
    assert vorher["today_realized_pnl"] == 10.0 and vorher["equity_at_day_start"] == 1000.0
    assert nachher["account_cash"]["free"] < 1000.0
    assert nachher["positions"] == [{"ticker": AAA, "quantity": 1.12, "average_price": 108.5, "current_price": 108.5, "ppl": 0.0}]
    x.b.stoere("GET", "/account/cash", 500, mal=9)                        # Anzeige klemmt: kein Absturz
    x.e._refresh_account_state()
    x = kaufsignal()
    kaufe(x.e, x.b, "ALT_US_EQ", 1.0, 50.0, 45.0)
    x.b.titel["ALT_US_EQ"]["kurs"] = 44.0                                 # Stop erreicht: im selben Durchlauf verkauft
    del x.k.jetzt["AAA"]
    x.e._tick(x.st)
    assert trade(x.e, "ALT_US_EQ") is None and x.e.state.snapshot()["positions"] == []


def test_19_abgleich_laeuft_im_durchlauf_mit():
    """Der Abgleich mit dem Broker ist Teil jedes Durchlaufs: Eine verschwundene Position blockiert nicht auf Dauer"""
    x = kaufsignal(einstellungen={"swing_reentry_cooldown_days": 0})
    kaufe(x.e, x.b, "ALT_US_EQ", 1.0, 50.0, 45.0)
    x.b.depot.clear()
    for _ in range(be.BotEngine._FEHLT_DURCHLAEUFE - 1):
        x.e._tick(x.st)
        assert not x.b.kaeufe(), "eine Position ist noch eingetragen, mehr ist nicht erlaubt"
        UHR.vor(minutes=1)
    x.e._tick(x.st)
    assert trade(x.e, "ALT_US_EQ") is None and len(x.b.kaeufe()) == 1


def test_20_unklarer_kauf_sperrt_den_durchlauf():
    """Nach einem unklaren Kauf kauft der Bot auch einen anderen Titel nicht, bis ein Mensch freigibt"""
    x = kaufsignal(namen=("AAA", "BBB"), einstellungen={"swing_rs_top_pct": 100.0})
    x.b.stoere("POST", "/limit", "verschluckt")
    for _ in range(3):
        x.e._tick(x.st)
    assert len(x.b.gesendet) == 1 and gemeldet("unklar - bitte prüfen") == 1
    (x.e.ordner / "order_unklar.json").unlink()
    x.e._tick(x.st)
    assert len(x.b.gesendet) == 3, "nach der Freigabe: ein Kauf und sein Stop"


if __name__ == "__main__":
    alle(globals(), "Risiko und Kill-Switch")
