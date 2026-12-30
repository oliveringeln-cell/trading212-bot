"""Tests zur Haertung des Bots: Absturz, Neustart, kaputte Dateien, Kill-Switch mitten im Durchlauf.
Jeder Test stellt einen Ablauf nach, bei dem der Bot vorher falsch reagiert hat (Nummern wie im Pull Request).
Nur nachgebauter Broker (tests/fake_broker.py), kein Netzwerk, kein Konto.
Start:  python tests/test_haertung.py             alle Tests
        python tests/test_haertung.py test_01     nur Tests, deren Name so beginnt"""
import builtins, contextlib, io, json, logging, pathlib, sys, tempfile, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pandas as pd
from datetime import date, datetime, timezone

import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import app.bot_engine as be
import app.risk_manager as rm
from app.config import load_shared_settings
from app.state import BotState
from app.strategy.swing_pullback import SwingSetup
from fake_broker import FakeBroker

logging.disable(logging.CRITICAL)                 # die Tests loesen absichtlich viele Warnungen aus
ECHTES_SLEEP = time.sleep
time.sleep = lambda *_: None                      # Wartezeiten ueberspringen (gilt fuer alle Module)
MELDUNGEN = []
be.notify = lambda titel, text, **k: MELDUNGEN.append((titel, text))
be.fetch_next_earnings = lambda sym, timeout_seconds=20: None
EURUSD = 1.25                                     # 1 EUR = 1,25 USD, also 1 USD = 0,80 EUR
YAHOO = {"geht": True}


def kurse(symbol, timeframe, lookback=None, timeout_seconds=20):
    """Ersatz fuer den Yahoo-Abruf: kennt nur den Wechselkurs."""
    if not YAHOO["geht"] or symbol != "EURUSD=X":
        raise be.MarketDataError(f"Test: keine Daten fuer {symbol}")
    return pd.DataFrame({"close": [EURUSD]})


be.fetch_candles = kurse
S = {**load_shared_settings(), "desktop_notifications_enabled": False}      # echte Werte aus settings.json
T = "AAPL_US_EQ"
WATCHLIST = [{"yf_symbol": "AAPL", "t212_ticker": T, "market": "US"}, {"yf_symbol": "MSFT", "t212_ticker": "MSFT_US_EQ", "market": "US"}]


def ordner_neu():
    return pathlib.Path(tempfile.mkdtemp())


def bot(broker, ordner):
    """Neue Bot-Engine auf demselben data-Ordner = Neustart des Bots."""
    be.JOURNAL_DB_FILE = ordner / "journal.db"
    e = be.BotEngine(broker, BotState(), lambda: dict(S), lambda: [dict(w) for w in WATCHLIST], dry_run=False)
    e._session_minutes = lambda market: (False, 0.0, 0.0)      # Boerse zu: kein Trend-Exit, keine Einstiege
    return e


def offener_trade(e, ticker=T, menge=10.0, kauf=100.0, stop=96.0):
    e.journal.log_entry(ticker=ticker, yf_symbol=ticker.split("_")[0], quantity=menge, entry_price=kauf,
                        entry_reason="Test", stop_loss=stop, take_profit=kauf * 1.5, t212_entry_order_id="1",
                        initial_stop_loss=stop)
    return dict(e.journal.get_open_trade_for_ticker(ticker))


def kaufen(e, ticker=T, kurs=100.0, stop=96.0):
    """Laesst den Bot kaufen wie nach einem Ausbruch. Rueckgabe: ausgegebener Betrag in EUR (0 = kein Kauf)."""
    setup = SwingSetup(True, "Test-Setup", trigger=kurs, stop=stop, atr=2.0, close=kurs)
    return e._enter_swing({"t212_ticker": ticker, "yf_symbol": ticker.split("_")[0], "market": "US"}, setup, kurs, 1.0,
                          1000.0, e.client.bar, dict(S))


def letzter_trade(e):
    return dict(e.journal.get_trades(limit=1)[0])


class Absturz(BaseException):
    """Der Prozess stirbt. BaseException, damit kein `except Exception` im Bot ihn abfaengt."""


@contextlib.contextmanager
def schreiben_ersetzt(beim_oeffnen=None, beim_schreiben=None):
    """Stellt Fehler beim Schreiben von Dateien nach (Lesen geht normal weiter)."""
    echt = io.open

    def oeffnen(datei, mode="r", *a, **k):
        if "w" not in mode:
            return echt(datei, mode, *a, **k)
        if beim_oeffnen:
            raise beim_oeffnen
        f = echt(datei, mode, *a, **k)
        ganz = f.write

        def write(text):
            ganz(text[:len(text) // 2])
            f.close()
            raise beim_schreiben
        f.write = write
        return f
    io.open = builtins.open = oeffnen
    try:
        yield
    except Absturz:
        pass
    finally:
        io.open = builtins.open = echt


def absturz_beim_schreiben():
    """Die Datei, die gerade geschrieben wird, bleibt halb fertig liegen, dann stirbt der Prozess."""
    return schreiben_ersetzt(beim_schreiben=Absturz("Strom weg"))


def platte_voll():
    return schreiben_ersetzt(beim_oeffnen=OSError(28, "Kein Platz mehr auf dem Datentraeger"))


# ================================================================ 1) Not-Aus (equity_guard.json)
def test_01a_kaputte_not_aus_datei_gibt_nicht_frei():
    """Der Not-Aus hat ausgeloest, die Datei wird unlesbar. Vorher: Sperre weg, Hoch zurueckgesetzt."""
    for inhalt in ("", "{", "[]", "null", '{"peak": "abc", "halted": false}', '{"peak": NaN, "halted": false}'):
        ordner = ordner_neu()
        e = bot(FakeBroker(), ordner)
        datei = ordner / "equity_guard.json"
        assert e._equity_kill_halt(1000.0, S) is False
        assert e._equity_kill_halt(890.0, S) is True, "11 % unter dem Hoch muss sperren"
        e._equity_kill_halt(895.0, S)
        datei.write_text(inhalt)
        MELDUNGEN.clear()
        e = bot(FakeBroker(), ordner)
        assert e._equity_kill_halt(950.0, S) is True, f"Datei-Inhalt {inhalt!r} hat den Not-Aus geloest"
        assert json.loads(datei.read_text())["peak"] == 1000.0, "das alte Hoch muss aus der Sicherung kommen"
        assert len(MELDUNGEN) == 1, MELDUNGEN
        e._equity_kill_halt(951.0, S)
        assert len(MELDUNGEN) == 1, "nur einmal melden"
    print("OK 1a: Not-Aus-Datei leer/halb/unsinnig -> bleibt gesperrt, altes Hoch bleibt, eine Meldung")


def test_01b_absturz_beim_schreiben_der_not_aus_datei():
    ordner = ordner_neu()
    e = bot(FakeBroker(), ordner)
    e._equity_kill_halt(1000.0, S)
    e._equity_kill_halt(890.0, S)
    e._equity_kill_halt(890.0, S)      # erst der zweite Durchlauf in Folge loest ihn aus
    with absturz_beim_schreiben():
        e._equity_kill_halt(880.0, S)
    st = json.loads((ordner / "equity_guard.json").read_text())
    assert st["halted"] is True and st["peak"] == 1000.0
    print("OK 1b: Absturz mitten im Schreiben -> die vorige Fassung ist noch ganz da")


def test_01c_freigabe_geht_weiter_nur_durch_loeschen():
    """Was bleiben muss: Datei loeschen gibt frei. Die Sicherung daneben darf nicht heimlich wieder sperren."""
    ordner = ordner_neu()
    datei = ordner / "equity_guard.json"
    e = bot(FakeBroker(), ordner)
    e._equity_kill_halt(1000.0, S)
    assert e._equity_kill_halt(890.0, S) is True
    datei.write_text(json.dumps({**json.loads(datei.read_text()), "halted": False}))
    assert e._equity_kill_halt(890.0, S) is True, "halted=false allein reicht nicht, solange das Konto unter der Grenze liegt"
    datei.unlink()
    assert e._equity_kill_halt(890.0, S) is False, "Datei geloescht = freigegeben"
    assert json.loads(datei.read_text())["peak"] == 890.0
    print("OK 1c: Freigabe durch Loeschen geht weiter, halted=false allein reicht nicht")


def test_01d_not_aus_datei_nicht_schreibbar():
    """Datentraeger voll: Vorher vergass der Bot das Hoch nach jedem Durchlauf, der Not-Aus konnte nie ausloesen."""
    e = bot(FakeBroker(), ordner_neu())
    with platte_voll():
        assert e._equity_kill_halt(1000.0, S) is False
        assert e._equity_kill_halt(890.0, S) is True and e._equity_kill_halt(890.0, S) is True
        assert e._equity_kill_halt(990.0, S) is True, "der Not-Aus bleibt, auch wenn das Konto sich erholt"
    assert len(MELDUNGEN) == 1, "nicht in jedem Durchlauf melden"
    print("OK 1d: Datei nicht schreibbar -> Not-Aus gilt aus dem Speicher weiter")


# ================================================================ 2) Gemerkte Broker-Stops (broker_stops.json)
def test_02a_absturz_beim_merken_des_broker_stops():
    ordner, b = ordner_neu(), FakeBroker()
    b.halten(T, 10.0, 100.0, 110.0)
    e = bot(b, ordner)
    assert e.broker_stops.sync(T, 10.0, 96.0, 110.0) == "placed"
    nummer = e.broker_stops.record(T)["id"]
    with absturz_beim_schreiben():
        e.broker_stops._save()
    e = bot(b, ordner)
    assert (e.broker_stops.record(T) or {}).get("id") == nummer, "Nummer der Stop-Order nach dem Absturz vergessen"
    print("OK 2a: Absturz beim Schreiben -> der Bot kennt seinen Broker-Stop nach dem Neustart noch")


def test_02b_unsinnige_stop_datei_blockiert_nicht_den_verkauf():
    """Datei da, aber unbrauchbar: Vorher scheiterte danach jeder Stop und sogar der Verkauf an einem Folgefehler."""
    for inhalt in ("", "{", "[]", '{"AAPL_US_EQ": {}}', '{"AAPL_US_EQ": 7}'):
        ordner, b = ordner_neu(), FakeBroker()
        b.halten(T, 10.0, 100.0, 110.0)
        e = bot(b, ordner)
        trade = offener_trade(e)
        e.broker_stops.sync(T, 10.0, 96.0, 110.0)
        (ordner / "broker_stops.json").write_text(inhalt)
        e = bot(b, ordner)
        assert e.broker_stops.sync(T, 10.0, 96.0, 110.0) == "placed" and len(b.offen) == 1, f"Inhalt {inhalt!r}"
        e._exit_position(trade, T, 95.0, "Stop-Loss", S)
        assert T not in b.pos and not b.offen, f"Inhalt {inhalt!r}: nicht verkauft"
    print("OK 2b: Stop-Datei leer/halb/unsinnig -> vorhandener Stop wird beim Broker gefunden, Verkauf geht")


def test_02c_kurz_nach_dem_einschalten_des_rechners():
    """Die interne Uhr zaehlt ab dem Einschalten. Startet der Bot gleich mit, hielt er "vor 40 s" fuer "gerade erst geprueft"."""
    ordner, b = ordner_neu(), FakeBroker()
    b.halten(T, 10.0, 100.0, 110.0)
    e = bot(b, ordner)
    e.broker_stops.orders[T] = {"id": "weg", "price": 95.71, "qty": 10.0}      # diesen Stop hat jemand in der App geloescht
    b.historie = [{"order": {"id": "weg", "ticker": T, "type": "STOP", "side": "SELL", "quantity": 10.0, "status": "CANCELLED"}}]
    echt, time.monotonic = time.monotonic, lambda: 40.0
    try:
        assert e.broker_stops.sync(T, 10.0, 96.0, 110.0) == "placed" and len(b.offen) == 1, "Position ohne Stop im Markt"
        # Steht er auch in der Historie nicht, hat er vielleicht gerade ausgeloest: erst beim naechsten Nachsehen neu setzen.
        b.offen, b.historie = [], []
        for uhr, soll in ((400.0, "ok"), (500.0, "ok"), (701.0, "placed")):
            time.monotonic = lambda: uhr
            assert e.broker_stops.sync(T, 10.0, 96.0, 110.0) == soll and len(b.offen) == (soll == "placed"), uhr
    finally:
        time.monotonic = echt
    print("OK 2c: Rechner gerade erst gestartet -> fehlender Stop wird trotzdem sofort bemerkt und gesetzt")


# ================================================================ 3) Wechselkurs nach einem Neustart
def test_03a_usd_gewinn_nach_neustart_in_euro():
    ordner, b = ordner_neu(), FakeBroker()
    b.halten(T, 10.0, 100.0, 110.0)
    offener_trade(bot(b, ordner))
    e = bot(b, ordner)                                  # Neustart mit offener USD-Position
    e._exit_position(dict(e.journal.get_open_trade_for_ticker(T)), T, 110.0, "Test", S)
    soll = 10 * 10 * 0.8 - 10 * 100 * 0.8 * 0.003       # 100 USD Gewinn = 80 EUR, minus 0,3 % Gebuehr
    ist = letzter_trade(e)["pnl_abs"]
    assert abs(ist - soll) < 0.01, f"Gewinn {ist:.2f} statt {soll:.2f} EUR gebucht"
    assert abs(e.journal.get_today_realized_pnl() - soll) < 0.01, "auch der Tagesgewinn muss stimmen"
    print("OK 3a: USD-Gewinn wird auch nach einem Neustart in EUR gebucht")


def test_03b_ohne_yahoo_gilt_der_kurs_vom_kauf():
    ordner, b = ordner_neu(), FakeBroker()
    e = bot(b, ordner)
    assert kaufen(e) > 0
    menge = b.pos[T][0]
    YAHOO["geht"] = False
    e = bot(b, ordner)
    trade = dict(e.journal.get_open_trade_for_ticker(T))
    b.kurs[T] = 110.0
    e._exit_position(trade, T, 110.0, "Test", S)
    soll = menge * ((110.0 - trade["entry_price"]) - trade["entry_price"] * 0.003) * 0.8
    ist = letzter_trade(e)["pnl_abs"]
    assert abs(ist - soll) < 0.01, f"{ist:.2f} statt {soll:.2f} EUR"
    # Alter Trade ohne gespeicherten Kurs und Yahoo weg: laesst sich nicht umrechnen, muss aber dabeistehen
    b.halten(T, 10.0, 100.0, 110.0)
    e._exit_position(offener_trade(e), T, 110.0, "Test", S)
    assert "Wechselkurs" in letzter_trade(e)["exit_reason"], letzter_trade(e)["exit_reason"]
    print("OK 3b: Yahoo nicht erreichbar -> Kurs vom Kauf. Ist auch der unbekannt, steht es im Journal")


# ================================================================ 4) Kill-Switch: Verkauf und Buchung
def test_04a_kill_switch_bucht_in_euro():
    ordner, b = ordner_neu(), FakeBroker()
    b.halten(T, 10.0, 100.0, 110.0)
    e = bot(b, ordner)
    offener_trade(e)
    erg = e.kill()
    assert erg["closed_positions"] == [T] and not erg["errors"] and T not in b.pos, erg
    soll = 10 * 10 * 0.8 - 10 * 100 * 0.8 * 0.003
    ist = letzter_trade(e)["pnl_abs"]
    assert abs(ist - soll) < 0.01, f"Gewinn {ist:.2f} statt {soll:.2f} EUR gebucht"
    print("OK 4a: Kill-Switch bucht den Gewinn in EUR")


def test_04b_kill_switch_verkauft_auch_ohne_kursabfrage():
    """Im Notfall zaehlt der Verkauf. Vorher brach er ab, sobald nur die Kursabfrage davor scheiterte."""
    ordner, b = ordner_neu(), FakeBroker()
    b.halten(T, 10.0, 100.0, 110.0)
    e = bot(b, ordner)
    offener_trade(e)
    b.fehler["get_portfolio"] = [be.Trading212ApiError("kurz weg")] * 3
    erg = e.kill()
    assert T not in b.pos and erg["closed_positions"] == [T], f"nicht verkauft: {erg}"
    b.fehler.clear()
    # Einstellungen gerade nicht lesbar: verkauft wurde, dann muss der Trade auch im Journal zu sein
    b.halten(T, 10.0, 100.0, 110.0)
    offener_trade(e)
    def kaputt():
        raise ValueError("settings.json kaputt")
    e.settings_getter = kaputt
    erg = e.kill()
    assert T not in b.pos and e.journal.get_open_trade_for_ticker(T) is None, erg
    print("OK 4b: Kill-Switch verkauft und bucht auch ohne Kursabfrage und mit kaputten Einstellungen")


def test_04c_alles_verkaufen_verkauft_die_bot_position_nur_einmal():
    """Kill-Switch mit "alles verkaufen": Die gerade verkaufte Bot-Position ist im Depot noch kurz zu sehen."""
    ordner, b = ordner_neu(), FakeBroker()
    b.halten(T, 15.0, 100.0, 110.0)                     # 10 vom Bot, 5 von Hand gekauft
    b.halten("MSFT_US_EQ", 3.0, 50.0)                   # von Hand gekauft
    b.boerse_offen = False
    e = bot(b, ordner)
    offener_trade(e)
    erg = e.kill(liquidate_all=True)
    assert sorted(o[1:] for o in b.verkaeufe()) == [(T, -10.0), (T, -5.0), ("MSFT_US_EQ", -3.0)], b.verkaeufe()
    assert len(erg["errors"]) == 1 and "noch nicht ausgeführt" in erg["errors"][0], erg       # Boerse zu: gesendet, nicht verkauft
    print("OK 4c: 'Alles verkaufen' verkauft jedes Stueck genau einmal, auch von Hand gekaufte im selben Titel")


# ================================================================ 5) Verkauf abgelehnt, weil die Stuecke reserviert sind
def position_mit_stop(ordner=None, menge=10.0):
    """Offener Trade mit aktivem Broker-Stop, Kurs 95 (unter dem Software-Stop 96, ueber dem Broker-Stop)."""
    ordner, b = ordner or ordner_neu(), FakeBroker()
    b.halten(T, menge, 100.0, 110.0)
    e = bot(b, ordner)
    trade = offener_trade(e, menge=menge)
    assert e.broker_stops.sync(T, menge, 96.0, 110.0) == "placed"
    b.kurs[T] = 95.9
    return b, e, trade


def verkauf_versuchen(e, trade, settings=S):
    try:
        e._exit_position(trade, T, 95.9, "Stop-Loss ausgelöst", settings)
    except be.Trading212ApiError:
        pass                                             # so faengt es auch _tick_swing ab


def pruefe_verkauft(b, e):
    assert T not in b.pos, f"Position liegt noch beim Broker, Journal offen: {e.journal.get_open_trade_for_ticker(T) is not None}"
    assert e.journal.get_open_trade_for_ticker(T) is None and not b.offen


def test_05a_storno_gescheitert_position_bleibt_verwaltet():
    b, e, trade = position_mit_stop()
    b.fehler["cancel_order"] = [be.Trading212ApiError("Netz weg")]      # der Stop liegt also noch im Markt
    verkauf_versuchen(e, trade)
    pruefe_verkauft(b, e)
    print("OK 5a: Storno des Stops gescheitert -> nachsehen, noch einmal stornieren, verkaufen")


def test_05b_storno_noch_nicht_durch():
    b, e, trade = position_mit_stop()
    b.storno_verspaetet = 2                              # Storno angenommen, die Stuecke werden erst etwas spaeter frei
    verkauf_versuchen(e, trade)
    pruefe_verkauft(b, e)
    print("OK 5b: Storno braucht laenger -> zweiter Versuch klappt")


def test_05c_im_zweifel_bleibt_der_trade_offen():
    """Position gerade nicht abrufbar: nichts annehmen, naechster Durchlauf."""
    b, e, trade = position_mit_stop()
    b.fehler["cancel_order"] = [be.Trading212ApiError("Netz weg")]
    b.fehler["get_position"] = [be.Trading212ApiError("Netz weg")]
    verkauf_versuchen(e, trade)
    assert e.journal.get_open_trade_for_ticker(T) is not None, "Journal geschlossen, obwohl niemand nachsehen konnte"
    verkauf_versuchen(e, trade)
    pruefe_verkauft(b, e)
    print("OK 5c: Position nicht abrufbar -> Trade bleibt offen, der naechste Durchlauf verkauft")


def test_05d_fremde_order_blockiert():
    """Ein Mensch hat in der App selbst eine Verkaufs-Order liegen: nicht anfassen, aber melden."""
    ordner, b = ordner_neu(), FakeBroker()
    b.halten(T, 10.0, 100.0, 95.0)
    b.offen.append({"id": 7, "ticker": T, "quantity": 10.0, "type": "LIMIT", "side": "SELL", "status": "NEW", "limitPrice": 120.0})
    e = bot(b, ordner)
    trade = offener_trade(e)
    for _ in range(3):
        verkauf_versuchen(e, trade)
    assert e.journal.get_open_trade_for_ticker(T) is not None and T in b.pos
    assert [o["id"] for o in b.offen] == [7] and "7" not in b.storniert, "Order des Menschen darf nicht storniert werden"
    assert len(MELDUNGEN) == 1 and T in MELDUNGEN[0][0], MELDUNGEN
    print("OK 5d: fremde Order reserviert die Stuecke -> Trade bleibt offen, eine Meldung statt einer je Minute")


def test_05e_weniger_stuecke_als_im_journal():
    """Im Journal stehen 10, da sind 4, und die Historie erklaert es nicht. Hat ein Mensch 6 verkauft, sind die 4 vom Bot. Hat der Stop
    alle 10 verkauft, gehoeren sie einem Menschen. Also erst 10 Durchlaeufe lang nachsehen."""
    ordner, b = ordner_neu(), FakeBroker()
    b.halten(T, 4.0, 100.0, 95.0)
    e = bot(b, ordner)
    trade = offener_trade(e)
    for _ in range(10):
        verkauf_versuchen(e, trade)
        assert T in b.pos and e.journal.get_open_trade_for_ticker(T) is not None, "verkauft, bevor klar war, wem die 4 gehoeren"
        e._reconcile_journal(b.get_portfolio(), S)
    assert any("klappt nicht" in m[0] for m in MELDUNGEN) and any("fehlen Stücke" in m[0] for m in MELDUNGEN), MELDUNGEN
    verkauf_versuchen(e, trade)
    pruefe_verkauft(b, e)
    assert "4 von 10" in letzter_trade(e)["exit_reason"], letzter_trade(e)["exit_reason"]
    print("OK 5e: nur noch ein Teil da -> erst nachsehen, wer verkauft hat, dann geht der Rest weg und steht so im Journal")


def test_05f_stop_schalter_inzwischen_aus():
    b, e, trade = position_mit_stop()
    verkauf_versuchen(e, trade, {**S, "swing_broker_stop_enabled": False})
    pruefe_verkauft(b, e)
    print("OK 5f: Broker-Stop im Dashboard abgeschaltet -> alter Stop wird trotzdem vor dem Verkauf storniert")


def test_05g_kill_switch_mit_reservierten_stuecken():
    b, e, trade = position_mit_stop()
    b.fehler["cancel_order"] = [be.Trading212ApiError("Netz weg")]
    erg = e.kill()
    assert erg["closed_positions"] == [T] and not erg["errors"], erg
    pruefe_verkauft(b, e)
    print("OK 5g: Kill-Switch verkauft auch, wenn das erste Storno scheitert")


def test_05h_position_wirklich_weg():
    """Was bleiben muss: Ist die Position weg, wird das Journal geschlossen."""
    ordner, b = ordner_neu(), FakeBroker()
    e = bot(b, ordner)
    verkauf_versuchen(e, offener_trade(e))
    assert e.journal.get_open_trade_for_ticker(T) is None and "bereits geschlossen" in letzter_trade(e)["exit_reason"]
    offener_trade(e)
    erg = e.kill()
    assert e.journal.get_open_trade_for_ticker(T) is None and not erg["errors"], erg
    print("OK 5h: Position wirklich weg -> Journal wird geschlossen, auch beim Kill-Switch")


# ================================================================ 6) Tagesverlust-Grenze (3 % vom Tagesstart)
def konto(e, wert):
    """Ein Durchlauf mit diesem Kontowert. True = heute keine neuen Einstiege mehr."""
    e.risk_manager.register_equity_snapshot(wert)
    return e.risk_manager.check_daily_drawdown(wert)


def test_06a_neustart_setzt_den_tagesstart_nicht_zurueck():
    ordner = ordner_neu()
    e = bot(FakeBroker(), ordner)
    assert not konto(e, 1000.0) and not konto(e, 975.0)
    e = bot(FakeBroker(), ordner)
    assert konto(e, 965.0), "3,5 % unter dem Tagesstart, nach dem Neustart zaehlte aber 965 als neuer Start"
    e = bot(FakeBroker(), ordner)
    assert konto(e, 990.0), "Grenze war heute schon erreicht, das muss auch nach einem Neustart gelten"
    print("OK 6a: Tagesstart und erreichte Grenze gelten auch nach einem Neustart")


def test_06b_tageswechsel_nach_berliner_zeit():
    class RechnerInTokio(date):
        @classmethod
        def today(cls):
            return cls(2026, 1, tag["rechner"])
    class Uhr(datetime):
        @classmethod
        def now(cls, tz=None):
            return tag["utc"].astimezone(tz)
    tag = {"rechner": 15, "utc": datetime(2026, 1, 15, 14, 59, tzinfo=timezone.utc)}
    alt = {n: getattr(rm, n, None) for n in ("date", "datetime")}
    rm.date, rm.datetime = RechnerInTokio, Uhr
    try:
        e = bot(FakeBroker(), ordner_neu())
        assert not konto(e, 1000.0)
        tag.update(rechner=16, utc=datetime(2026, 1, 15, 15, 1, tzinfo=timezone.utc))     # Mitternacht in Tokio, 16:01 in Berlin
        assert not konto(e, 980.0)
        assert konto(e, 965.0), "Tagesstart mitten im US-Handel zurueckgesetzt, weil der Rechner eine andere Zeitzone hat"
        tag.update(utc=datetime(2026, 1, 15, 23, 1, tzinfo=timezone.utc))                  # 00:01 in Berlin: neuer Tag
        assert not konto(e, 965.0) and konto(e, 930.0), "neuer Tag in Berlin = neuer Startwert"
    finally:
        rm.date, rm.datetime = alt["date"], alt["datetime"]
    print("OK 6b: Der Tag wechselt um Mitternacht in Berlin, egal welche Zeitzone der Rechner hat")


def test_06c_kontowert_null_ist_keine_auskunft():
    """Eine leere Antwort ergibt Kontowert 0. Als Tagesstart schaltete das die Grenze fuer den ganzen Tag ab."""
    e = bot(FakeBroker(), ordner_neu())
    konto(e, 0.0); konto(e, 1000.0)
    assert konto(e, 965.0), "Grenze war fuer den ganzen Tag abgeschaltet"
    e = bot(FakeBroker(), ordner_neu())
    konto(e, 1000.0); konto(e, 0.0)
    assert not konto(e, 999.0), "eine einzelne leere Antwort darf nicht den ganzen Tag sperren"
    print("OK 6c: Kontowert 0 wird ignoriert, weder Grenze aus noch Fehlalarm")


def test_06d_tagesstart_datei_unlesbar():
    ordner = ordner_neu()
    e = bot(FakeBroker(), ordner)
    konto(e, 1000.0)
    for inhalt in ("", "{", "[]", '{"tag": "' + e._today_str() + '", "start": "viel"}'):
        (ordner / "tagesstart.json").write_text(inhalt)
        MELDUNGEN.clear()
        e = bot(FakeBroker(), ordner)
        e._tick_swing = lambda *a: None
        e._tick(dict(S))
        assert e.risk_manager.daily_limit_hit, f"{inhalt!r}: Startwert unbekannt, trotzdem Einstiege erlaubt"
        assert len(MELDUNGEN) == 1 and "unlesbar" in MELDUNGEN[0][1], MELDUNGEN
    print("OK 6d: Tagesstart unlesbar -> heute keine neuen Einstiege, mit Meldung")


# ================================================================ 7) Schrittweiten, die keine Zehnerpotenz sind
def test_07_stueckzahl_wird_nie_aufgerundet():
    """Falls Trading 212 wieder eine Schrittweite nennt: Bei 0,05 oder 0,5 wurde aufgerundet, also mehr gekauft als erlaubt."""
    for menge, schritt, soll in ((1.37, 0.05, 1.35), (1.37, 0.25, 1.25), (1.6, 0.5, 1.5), (0.7, 0.2, 0.6), (7.9, 2.5, 7.5),
                                 (0.29, 0.01, 0.29), (1.53, 1.0, 1.0), (5.9999, 0.001, 5.999), (0.00012, 0.00001, 0.00012),
                                 (0.4, 1.0, 0.0), (1234.567, 10.0, 1230.0)):
        ist = rm.round_quantity_to_step(menge, schritt)
        assert ist == soll, f"{menge} mit Schritt {schritt} ergibt {ist}, richtig ist {soll}"
    print("OK 7: Stueckzahl wird bei jeder Schrittweite abgerundet")


if __name__ == "__main__":
    wahl = sys.argv[1:]
    tests = [(n, f) for n, f in list(globals().items()) if n.startswith("test_") and callable(f)
             and (not wahl or any(n.startswith(w) for w in wahl))]
    for _, fn in tests:
        MELDUNGEN.clear(); YAHOO["geht"] = True
        fn()
    print(f"ALLE {len(tests)} HAERTUNGS-TESTS BESTANDEN")
