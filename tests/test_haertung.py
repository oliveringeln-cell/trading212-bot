"""Tests zur Haertung des Bots: Absturz, Neustart, kaputte Dateien, Kill-Switch mitten im Durchlauf.
Jeder Test stellt einen Ablauf nach, bei dem der Bot vorher falsch reagiert hat (Nummern wie im Pull Request).
Nur nachgebauter Broker (tests/fake_broker.py), kein Netzwerk, kein Konto.
Start:  python tests/test_haertung.py             alle Tests
        python tests/test_haertung.py test_01     nur Tests, deren Name so beginnt"""
import builtins, contextlib, io, json, pathlib, sys, tempfile, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pandas as pd

import app.bot_engine as be
from app.config import load_shared_settings
from app.state import BotState
from fake_broker import FakeBroker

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
        assert e._equity_kill_halt(890.0, S) is True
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


if __name__ == "__main__":
    wahl = sys.argv[1:]
    tests = [(n, f) for n, f in list(globals().items()) if n.startswith("test_") and callable(f)
             and (not wahl or any(n.startswith(w) for w in wahl))]
    for _, fn in tests:
        MELDUNGEN.clear(); YAHOO["geht"] = True
        fn()
    print(f"ALLE {len(tests)} HAERTUNGS-TESTS BESTANDEN")
