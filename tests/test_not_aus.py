"""Not-Aus, Kill-Switch, Start-Knopf und Schleife. Die Faelle stammen aus den Mutationstests (sim/mutation): Hier blieben absichtlich
eingebaute Fehler im Bot bisher unbemerkt. Echte Engine, nur Trading 212 ist nachgebaut (tests/nachbau_t212.py). Kein Netz, kein Konto.
Start:  python tests/test_not_aus.py            alle Tests
        python tests/test_not_aus.py test_n1    nur Tests, deren Name so beginnt"""
import json, sys, time

from nachbau_t212 import A, MELDUNGEN, SET, T212MitBuch, Uhr, bot, broker, im_journal, journal
from test_ablaeufe import NUR_A, nicht_schreibbar, schleife
from test_befunde_pr19 import gekauft, meldung, neuer_prozess
from app.state import BotStatus
from app.trading212_client import Trading212ApiError

S = {**SET, "equity_kill_pct": 10.0}


def wirft(fehler):
    def fn(*a, **k):
        raise fehler
    return fn


def lies(datei):
    return json.loads(datei.read_text(encoding="utf-8"))


# ================================================================ Schleife (_run_loop)
def test_n1_api_fehler_melden():
    """Ein einzelner Aussetzer ist keine Meldung wert, drei in Folge schon. Ein Durchlauf, der klappt, setzt die Zaehlung zurueck."""
    b, e, o = gekauft()
    echt, e._tick = e._tick, wirft(Trading212ApiError("HTTP 502"))
    schleife(e, 2)
    assert not meldung("API-Fehler") and e.state.last_error == "HTTP 502", (MELDUNGEN, e.state.last_error)
    schleife(e, 1)
    assert meldung("API-Fehler") == ["Trading212-Bot: API-Fehler | HTTP 502 (seit 3 Versuchen in Folge)"], MELDUNGEN
    schleife(e, 2)
    assert len(meldung("API-Fehler")) == 1
    schleife(e, 1)
    assert len(meldung("API-Fehler")) == 2 and "seit 6 Versuchen" in meldung("API-Fehler")[1]
    e._tick = echt
    schleife(e, 1)
    assert e.state.last_error is None
    MELDUNGEN.clear()
    e._tick = wirft(Trading212ApiError("HTTP 502"))
    schleife(e, 2)
    assert not meldung("API-Fehler"), "nach einem guten Durchlauf beginnt die Zaehlung bei null"
    print("OK N1: API-Fehler werden ab dem dritten in Folge gemeldet, danach jeder dritte")


def test_n2_programmfehler_melden():
    """Derselbe Fehler kommt hoechstens einmal in der Stunde, ein anderer gleich (volle Platte: sonst kaeme jede Minute eine Meldung)."""
    b, e, o = gekauft()
    e._tick = wirft(ValueError("kaputt"))
    assert len(schleife(e, 3)) == 3, "der Thread lebt weiter"
    assert meldung("Unerwarteter Fehler") == ["Trading212-Bot: Fehler | Unerwarteter Fehler: kaputt"], MELDUNGEN
    assert e.state.last_error == "Unerwarteter Fehler: kaputt"
    e._tick = wirft(ValueError("noch etwas"))
    schleife(e, 2)
    assert meldung("Unerwarteter Fehler")[1:] == ["Trading212-Bot: Fehler | Unerwarteter Fehler: noch etwas"], MELDUNGEN
    Uhr.vor(3600)
    schleife(e, 2)
    assert len(meldung("Unerwarteter Fehler: noch etwas")) == 2, MELDUNGEN
    print("OK N2: ein Programmfehler wird gemeldet, derselbe hoechstens einmal in der Stunde, die Schleife laeuft weiter")


def test_n3_pause_zwischen_zwei_durchlaeufen():
    b, e, o = gekauft()
    for wert, erwartet in ((30, 30), (1, 5), (5, 5), (6, 6), (86400, 86400), (99999, 86400)):
        e.settings_getter = lambda: {**SET, "poll_interval_seconds": wert}
        assert schleife(e, 2) == [erwartet] * 2, wert
        assert e.risk_manager.settings["poll_interval_seconds"] == wert, "auch das Risiko rechnet mit den neuen Einstellungen"
    e, _ = bot(b, o)                                   # noch nie gelesen und nicht lesbar: 60 Sekunden
    e.settings_getter = wirft(OSError("weg"))
    assert schleife(e, 2) == [60, 60] and "weg" in e.state.last_error
    print("OK N3: Pause wie eingestellt, mindestens 5 Sekunden, hoechstens ein Tag, ohne Einstellungen 60 Sekunden")


def test_n4_kill_nachholen():
    """Beim Kill-Switch hing noch ein Kauf. Ist der Durchlauf zu Ende, verkauft die Schleife noch einmal. Das ist kein neuer Knopfdruck."""
    b, e, o = gekauft()
    e._schalter_merken("kill")
    kills, e._kill_nachholen = e._kills, True
    schleife(e, 0)
    assert not journal(e) and b.bestand(A) == 0 and e.state.status == BotStatus.STOPPED and e._kills == kills, (journal(e), e._kills)

    b, e, o = gekauft()
    e._schalter_merken("start")
    r = e.kill(nachgeholt=True)
    assert r == {"closed_positions": [A], "errors": []} and lies(o / "schalter.json")["zuletzt"] == "start", "gilt nicht als Knopfdruck"
    kills = e._kills
    e.kill()
    assert e._kills == kills + 1 and lies(o / "schalter.json")["zuletzt"] == "kill"

    b, e, o = gekauft()
    e.kill, e._kill_nachholen = wirft(RuntimeError("kaputt")), True
    e.state.update(status=BotStatus.RUNNING)
    schleife(e, 0)
    assert e.state.status == BotStatus.STOPPED, "auch wenn der Notverkauf scheitert, steht im Dashboard nicht mehr „laeuft“"
    aufrufe = []
    e.kill, e._kill_nachholen = (lambda **k: aufrufe.append(k)), False
    schleife(e, 0)
    assert not aufrufe
    print("OK N4: haengender Kauf beim Kill -> die Schleife holt den Notverkauf nach, einmal und ohne neuen Knopfdruck")


# ================================================================ Start-Knopf
class Alt:
    """Der alte Bot-Thread, auf den start() wartet. danach: passiert, waehrend gewartet wird."""

    def __init__(self, lebt=False, danach=None):
        self.lebt, self.danach, self.gewartet = lebt, danach, []

    def join(self, timeout=None):
        self.gewartet.append(timeout)
        if self.danach:
            self.danach()

    def is_alive(self):
        return self.lebt


def gestoppt(alt):
    b, e, o = gekauft()
    e.kill()
    e._thread = alt
    MELDUNGEN.clear()
    return e, o


def test_n5_start():
    b, e, o = gekauft()
    e = neuer_prozess(b, o)
    e.pause()
    assert e.state.status == BotStatus.PAUSED
    e.start()                                          # laeuft schon, ist aber pausiert: Start heisst weiter
    assert e.state.status == BotStatus.RUNNING and not e._pause_event.is_set() and lies(o / "schalter.json")["zuletzt"] == "start"

    alt = Alt(lebt=True)                               # der alte Durchlauf haengt noch
    e, o = gestoppt(alt)
    e.start()
    assert alt.gewartet == [60] and e._thread is alt and not e.is_running() and "Nicht gestartet" in e.state.last_error
    assert lies(o / "schalter.json")["zuletzt"] == "kill" and e._schalter_lock.acquire(timeout=0), "die Sperre ist wieder frei"

    class Belegt:                                      # der Notverkauf laeuft noch
        gewartet = []

        def acquire(self, timeout=None):
            self.gewartet.append(timeout)
            return False
    alt = Alt()
    e, o = gestoppt(alt)
    e._schalter_lock = Belegt()
    e.start()
    assert Belegt.gewartet == [60] and e._thread is alt and "Nicht gestartet" in e.state.last_error

    anderer = Alt()                                    # zweimal gedrueckt, der erste Klick war schneller
    alt = Alt(danach=lambda: setattr(e, "_thread", anderer))
    e, o = gestoppt(alt)
    e.start()
    assert e._thread is anderer and e._stop_event.is_set() and e.state.status == BotStatus.STOPPED, "kein zweiter Bot-Thread"

    alt = Alt(danach=lambda: setattr(e, "_kills", e._kills + 1))      # waehrend des Wartens kommt noch ein Kill
    e, o = gestoppt(alt)
    e.start()
    assert e._thread is alt and e._stop_event.is_set() and e.state.status == BotStatus.STOPPED, "der letzte Knopf zaehlt"
    assert lies(o / "schalter.json")["zuletzt"] == "kill"
    print("OK N5: Start wartet auf den alten Durchlauf, startet nie doppelt und nie gegen einen spaeteren Kill")


# ================================================================ Not-Aus-Datei (equity_guard.json)
def test_n6_not_aus_datei_unlesbar():
    """Unlesbar heisst: im Zweifel gesperrt. Das bisherige Hoch kommt aus der Sicherung, der Grund steht danach in der Datei."""
    e, o = bot(broker(T212MitBuch), wl=NUR_A)
    datei = o / "equity_guard.json"
    e._equity_kill_halt(5000.0, S)
    assert "grund" not in lies(datei) and lies(datei)["ts"] == int(time.time()), lies(datei)
    e._equity_kill_halt(5100.0, S)
    datei.write_text("{halb", encoding="utf-8")
    assert e._equity_kill_halt(4950.0, S) is True
    st = lies(datei)
    assert st["halted"] is True and st["peak"] == 5000.0 and "unlesbar" in st["grund"] and st["last_equity"] == 4950.0, st
    assert len(meldung("Not-Aus-Datei unlesbar")) == 1
    Uhr.vor(25 * 3600)
    assert e._equity_kill_halt(4950.0, S) is True and lies(datei)["grund"] == st["grund"]
    assert "Datei war unlesbar" in meldung("Not-Aus gilt weiter")[0], MELDUNGEN

    e, o = bot(broker(T212MitBuch), wl=NUR_A)          # auch keine Sicherung: das Hoch ist der heutige Stand
    datei = o / "equity_guard.json"
    datei.write_text("", encoding="utf-8")
    assert e._equity_kill_halt(0.5, S) is True
    assert lies(datei)["peak"] == 0.5 and lies(datei)["ts"] == int(time.time()) and "unlesbar" in lies(datei)["grund"], lies(datei)
    print("OK N6: Not-Aus-Datei unlesbar -> gesperrt, das Hoch kommt aus der Sicherung, der Grund bleibt stehen")


def test_n7_not_aus_datei_nicht_schreibbar():
    e, o = bot(broker(T212MitBuch), wl=NUR_A)
    datei = o / "equity_guard.json"
    e._equity_kill_halt(5000.0, S)
    with nicht_schreibbar("equity_guard.json"):
        assert e._equity_kill_halt(4400.0, S) is True and e._equity_kill_halt(4400.0, S) is True and not lies(datei)["halted"]
        assert e._equity_kill_halt(4600.0, S) is True, "gilt auch ohne Datei weiter, solange der Bot laeuft"
    assert e._equity_kill_halt(4700.0, S) is True and lies(datei)["halted"] and lies(datei)["last_equity"] == 4700.0
    assert lies(datei)["grund"] == "Konto mehr als 10 % unter dem Hoch"
    datei.unlink()                                     # Freigabe
    assert e._equity_kill_halt(4700.0, S) is False and lies(datei)["peak"] == 4700.0, "die gemerkte Sperre darf nicht zurueckkommen"
    print("OK N7: Not-Aus-Datei nicht schreibbar -> er gilt trotzdem, wird nachgetragen, und die Freigabe klappt")


def test_n7b_ein_einzelner_falscher_kontowert():
    """Kurz nach einem Kauf kann das Bargeld schon weg sein und die Position im Gesamtwert noch fehlen. Vorher sperrte ein einziger solcher
    Wert den Bot, bis ein Mensch die Datei loescht. Ein zu hoher Wert hob das Hoch an, und der Not-Aus kam spaeter ohne Grund."""
    e, o = bot(broker(T212MitBuch), wl=NUR_A)
    datei = o / "equity_guard.json"
    for wert, ruht, gesperrt, hoch in ((5000.0, False, False, 5000.0), (2500.0, True, False, 5000.0), (5000.0, False, False, 5000.0),
                                       (9000.0, False, False, 5000.0), (5100.0, False, False, 5100.0), (4400.0, True, False, 5100.0),
                                       (4700.0, False, False, 5100.0), (4400.0, True, False, 5100.0), (4300.0, True, True, 5100.0),
                                       (5100.0, True, True, 5100.0)):
        assert e._equity_kill_halt(wert, S) is ruht, wert
        assert (lies(datei)["halted"], lies(datei)["peak"]) == (gesperrt, hoch), (wert, lies(datei))
    assert len(meldung("NOT-AUS")) == 1, MELDUNGEN
    MELDUNGEN.clear()
    e, o = bot(broker(T212MitBuch), wl=NUR_A)          # gleich nach dem Start: Der erste Wert ist noch nicht bestaetigt
    datei = o / "equity_guard.json"
    datei.write_text(json.dumps({"peak": 5000.0, "halted": False, "last_equity": 5000.0, "ts": 0}), encoding="utf-8")
    assert e._equity_kill_halt(4400.0, S) is True and not lies(datei)["halted"] and not MELDUNGEN
    assert e._equity_kill_halt(4400.0, S) is True and lies(datei)["halted"] and len(meldung("NOT-AUS")) == 1
    print("OK N7b: ein einzelner falscher Kontowert haelt nur einen Durchlauf auf, zwei in Folge sperren")


def test_n8_herzschlag():
    """ts zeigt dem Tagesbericht, dass der Bot lebt. Alle 10 Minuten reicht, sonst schriebe er jede Minute."""
    e, o = bot(broker(T212MitBuch), wl=NUR_A)
    datei = o / "equity_guard.json"
    e._equity_kill_halt(5000.0, S)
    erst = lies(datei)["ts"]
    Uhr.vor(600)
    e._equity_kill_halt(5000.0, S)
    assert lies(datei)["ts"] == erst
    Uhr.vor(1)
    e._equity_kill_halt(5000.0, S)
    assert lies(datei)["ts"] == erst + 601
    print("OK N8: Herzschlag alle 10 Minuten")


# ================================================================ Kill-Switch
def test_n9_nichts_haelt_den_notverkauf_auf():
    for fall in ("Stops nicht pruefbar", "Kauf nicht klaerbar", "ETF-Modus kaputt", "Einstellungen weg"):
        b, e, o = gekauft()
        if fall == "Stops nicht pruefbar":
            e._verwaiste_stops_stornieren = wirft(RuntimeError("kaputt"))
        elif fall == "Kauf nicht klaerbar":
            e._order_unklar_lesen = wirft(RuntimeError("kaputt"))
        elif fall == "ETF-Modus kaputt":
            e._etf_modus = wirft(RuntimeError("kaputt"))
        else:
            e._settings_gut, e.settings_getter, e.risk_manager.settings = None, wirft(OSError("weg")), dict(SET)
        r = e.kill()
        soll = ["Der Kauf von ? ist ungeklärt. Bitte in der App prüfen, ob dort Stücke oder eine Order liegen."] if "Kauf" in fall else []
        assert r == {"closed_positions": [A], "errors": soll} and b.bestand(A) == 0 and im_journal(e) == 0, (fall, r)
        assert e.state.status == BotStatus.STOPPED and not e.is_running()
    print("OK N9: Programmfehler rund um den Kill-Switch -> verkauft wird trotzdem")


def test_n10_ungeklaerter_kauf_beim_kill():
    """Dreimal nachsehen, dazwischen je 3 Sekunden, dann den Menschen fragen."""
    b, e, o = gekauft()
    e.client.get_portfolio = lambda: []                # ohne die Pausen des Clients zwischen zwei Anfragen
    kauf = {"ticker": A, "art": "kauf_unklar", "kauf": {"order_id": "1"}}
    rufe = []

    def klaeren(info, nach=99, **k):
        """nach: Nach so vielen Versuchen ist der Kauf geklaert."""
        rufe.clear()
        e._order_unklar_lesen = lambda: {} if len(rufe) >= nach else info
        e._kauf_nachsehen = lambda positionen, settings: rufe.append(Uhr.mono)
        start = Uhr.mono
        texte = e._kill_kauf_klaeren(SET, **k)
        return texte, [round(t - start) for t in rufe]
    texte, zeiten = klaeren(kauf)
    assert len(texte) == 1 and texte[0].startswith(f"Der Kauf von {A} ist ungeklärt") and zeiten == [0, 3, 6], (texte, zeiten)
    assert klaeren(kauf, nach=1) == ([], [0]) and klaeren(kauf, nach=3) == ([], [0, 3, 6]) and klaeren(kauf, etf_offen=True)[1] == [0, 3, 6]
    assert klaeren({}) == ([], []) and klaeren({**kauf, "art": "bestand"}) == ([], []) and klaeren({**kauf, "art": "etf"}) == ([], [])
    ohne = {"ticker": A, "art": "kauf_unklar"}         # niemand weiss, welche Order es war: sofort fragen
    assert len(klaeren(ohne)[0]) == 1 and klaeren(ohne)[1] == [] and klaeren(ohne, etf_offen=True) == ([], [])
    e.client.get_portfolio = wirft(Trading212ApiError("HTTP 502"))
    texte, zeiten = klaeren(kauf)
    assert len(texte) == 1 and not zeiten
    e.dry_run = True
    assert klaeren(kauf) == ([], [])
    print("OK N10: ungeklaerter Kauf beim Kill -> dreimal nachsehen, dann melden")


if __name__ == "__main__":
    wahl = sys.argv[1:]
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn) and fn.__module__ == __name__ and (not wahl or any(name.startswith(w) for w in wahl)):
            fn()
    print("ALLE TESTS ZU NOT-AUS, KILL-SWITCH UND START BESTANDEN")
