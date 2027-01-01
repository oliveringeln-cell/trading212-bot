"""Weitere Ablaeufe fuer den ETF-Modus (app/etf_modus.py).

Ein Werkzeug hat absichtlich kleine Fehler in den Bot eingebaut (gemeinsam/wissen/mutationstests.md). Hier stehen die Ablaeufe, in
denen sich solche Fehler zeigen, die vorher kein Test bemerkt hat. Broker, Uhr und Kurse kommen aus test_etf_modus.py.
Kein Netzwerk, kein Konto, kein echter API-Aufruf.
Start:  python tests/test_etf_luecken.py   (aus dem Projektordner)"""
import contextlib, dataclasses, json, pathlib, sqlite3, sys, tempfile, threading
from datetime import date, timedelta
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import pandas as pd

import schnelle_datenbank
import test_etf_modus as nachbau                      # nur die nachgebaute Welt, die Tests von dort laufen hier nicht mit
from test_etf_modus import ETF, MELDUNGEN, NDX, TK, Absturz, Boerse, Uhr, Zwei, be, em, meldung
from app import state_file
from app.journal import Journal
from app.trading212_client import Trading212ApiError

ETF2, TK2 = "SXR8.DE", "SXR8d_EQ"                     # ein zweiter ETF, nur im Test


_ORDNER = tempfile.TemporaryDirectory(prefix="etf-test-", ignore_cleanup_errors=True)      # verschwindet am Ende von selbst
tempfile.tempdir = _ORDNER.name                       # dort legt jede Welt ihren data-Ordner an
schnelle_datenbank.einschalten()


# ================================================================ nachgebaute Welt
class Broker(nachbau.FakeBroker):
    """Wie FakeBroker, dazu zwei Eigenheiten des echten Trading 212: Jede Order nennt ihre Herkunft (API = Bot, WEB = Mensch), und
    Depot und Order-Historie koennen hinterherhinken.
    depot_nach, historie_nach = so viele Sekunden nach der Ausfuehrung ist sie dort zu sehen."""

    def __init__(self, bar=1000.0):
        super().__init__(bar)
        self.depot_nach = self.historie_nach = 0.0
        self.herkunft = True                          # False: Die Orders nennen ihre Herkunft nicht
        self.alt = []                                 # (bis wann, Bestand, den das Depot so lange noch zeigt)

    def _zeile(self, nr, t, q, status, ausgefuehrt=0.0, kurs=None):
        zeile = super()._zeile(nr, t, q, status, ausgefuehrt, kurs)
        if self.herkunft:
            zeile["order"]["initiatedFrom"] = "WEB" if str(nr).startswith("hand") else "API"
        return zeile

    def _fuelle(self, nr, t, q, kurs=None, bestellt=None):
        vorher, zeilen = dict(self.pos), len(self.historie)
        super()._fuelle(nr, t, q, kurs, bestellt)
        if self.depot_nach:
            self.alt.append((Uhr.jetzt.timestamp() + self.depot_nach, vorher))
        for zeile in self.historie[zeilen:]:
            zeile["sichtbar_ab"] = Uhr.jetzt.timestamp() + self.historie_nach

    def _sichtbar(self) -> dict:
        """Der Bestand, wie ihn das Depot gerade zeigt: mit depot_nach noch der von vorher."""
        self.alt = [x for x in self.alt if x[0] > Uhr.jetzt.timestamp()]
        return self.alt[0][1] if self.alt else self.pos

    def get_account_cash(self):
        """Hinkt das Depot hinterher, nennt auch der Kontostand so lange das Geld in Wertpapieren von vorher."""
        konto = super().get_account_cash()
        konto.invested = sum(stueck * Boerse.kurs for stueck, _ in self._sichtbar().values())
        return konto

    def get_portfolio(self):
        echt = self.pos
        try:
            self.pos = self._sichtbar()
            return super().get_portfolio()
        finally:
            self.pos = echt

    def get_order_history(self, limit=20, cursor=None):
        alle = self.historie
        try:
            self.historie = [z for z in alle if z.get("sichtbar_ab", 0.0) <= Uhr.jetzt.timestamp()]
            return super().get_order_history(limit, cursor)
        finally:
            self.historie = alle


class Welt(nachbau.Welt):
    """Ein Rechner mit eigenem data-Ordner, 1.000 Euro auf dem Konto. Es ist Dienstag, 12.01.2027, 10 Uhr."""

    def __init__(self, bar=1000.0, dry_run=False, **settings):
        Kurse.index = Kurse.ohne_tag = Kurse.etf = Kurse.gestern = None
        Kurse.ohne_zone = False
        schnelle_datenbank.schliessen()               # die der Welt davor
        super().__init__(bar, dry_run, **settings)

    def neustart(self):
        if not isinstance(self.b, Broker):
            self.b = Broker(self.b.bar)
        super().neustart()

    def anzeige(self, tk=TK):
        """Was das Dashboard zu diesem Titel zeigt."""
        return self.e.state.last_signals[tk]

    def verkauft(self):
        """Geschlossene Journal-Eintraege, aelteste zuerst: [(Stueck, Kurs)]"""
        return [(round(t["quantity"], 6), round(t["exit_price"], 4)) for t in self.e.journal.get_trades(50)[::-1] if t["exit_time"]]


def aufstocken():
    """Der Bot hat am 12.01. fuer ein Sechstel des Kontostands gekauft, 1,66 Stueck zu 100 Euro. Jetzt ist es der 13.01., 10 Uhr, und er
    soll 3,34 dazukaufen."""
    w = Welt(); w.tick()
    assert w.orders == [1.66]
    Boerse.lage = "hoch"; Uhr.stelle("2027-01-13 10:00"); MELDUNGEN.clear()
    return w


def halten(ziel="hoch", bar=1000.0, **k):
    """Der Bot hat am 12.01. fuer den halben Kontostand gekauft, 5 Stueck zu 100 Euro. Jetzt ist es der 13.01., 10 Uhr, mit neuem Ziel.
    "hoch" = weiter der halbe Kontostand, "mitte" = ein Drittel davon, "tief" = alles verkaufen."""
    w = Welt(bar, **k)
    Boerse.lage = "hoch"; w.tick()
    assert w.orders == [bar / 200] and w.zustand["erledigt"]
    Boerse.lage = ziel; Uhr.stelle("2027-01-13 10:00"); MELDUNGEN.clear()
    return w


@contextlib.contextmanager
def zwei_etfs(**k):
    """Eine Welt mit zwei ETFs. Die Anteile stehen in Zwei.soll, der ganze Kontostand darf investiert sein."""
    echt, em.taktik = em.taktik, lambda key: Zwei()
    try:
        w = Welt(etf_ticker={ETF: TK, ETF2: TK2}, etf_einsatz_pct=100.0, **k)
        w.b.meta[TK2] = {"ticker": TK2, "isin": "IE00B5BMR087", "currencyCode": "EUR"}
        yield w
    finally:
        em.taktik = echt


@contextlib.contextmanager
def ersetzt(objekt, name, neu):
    """Ersetzt eine Funktion fuer die Dauer des Blocks."""
    echt = getattr(objekt, name)
    setattr(objekt, name, neu)
    try:
        yield echt
    finally:
        setattr(objekt, name, echt)


def morgen(w, mal=8):
    """Weiter geht es am naechsten Handelstag um 10 Uhr. Erst dann entscheidet der Bot, was aus einer Order wurde, die nirgends zu finden ist."""
    w.am((Uhr.jetzt + timedelta(days=1)).strftime("%Y-%m-%d 10:00"), mal)


def stirbt(w, was=None):
    """Das Programm stirbt im naechsten Durchlauf (oder in `was`), an der Stelle aus w.b.plan: "absturz" gleich nach der Order,
    "absturz_davor" kurz vorher."""
    try:
        (was or w.tick)()
    except Absturz:
        return
    raise AssertionError("das Programm lief weiter")


def faellt_aus(objekt, name, mal=1):
    """Die naechsten `mal` Aufrufe scheitern (Verbindung weg), danach geht es wieder."""
    echt, rest = getattr(objekt, name), [mal]

    def aufruf(*a, **k):
        if rest[0] > 0:
            rest[0] -= 1
            raise Trading212ApiError("503 gerade nicht erreichbar", 503)
        return echt(*a, **k)
    setattr(objekt, name, aufruf)


def nicht_erreichbar(*a, **k):
    """Ersatz fuer eine Abfrage, die gerade immer scheitert."""
    raise Trading212ApiError("503 gerade nicht erreichbar", 503)


def journal_gesperrt(*was, ab=1):
    """Diese Schreibzugriffe auf das Journal scheitern (ohne Angabe: Kaeufe und Verkaeufe). ab = erst ab dem wievielten Versuch."""
    stapel = contextlib.ExitStack()
    for name in was or ("log_entry", "log_exit"):
        def gesperrt(self, *a, _echt=getattr(Journal, name), _zaehler=[0], **k):
            _zaehler[0] += 1
            if _zaehler[0] >= ab:
                raise sqlite3.OperationalError("database is locked")
            return _echt(self, *a, **k)
        stapel.enter_context(ersetzt(Journal, name, gesperrt))
    return stapel


@contextlib.contextmanager
def journal_unlesbar(erst_nach=None):
    """Das Journal laesst sich weder lesen noch beschreiben. erst_nach: erst wenn dieser Zugriff einmal geklappt hat."""
    kaputt = [erst_nach is None]

    def verbinden(self):
        if kaputt[0]:
            raise sqlite3.DatabaseError("file is not a database")
        return echt(self)
    with ersetzt(Journal, "_connect", verbinden) as echt:
        if erst_nach is None:
            yield
            return

        def dann_kaputt(self, *a, **k):
            ergebnis = noch_gut(self, *a, **k)
            kaputt[0] = True
            return ergebnis
        with ersetzt(Journal, erst_nach, dann_kaputt) as noch_gut:
            yield


def platte_voll(passt=lambda path, data: True):
    """Merk-Dateien lassen sich nicht schreiben. passt: nur diese nicht."""
    echt = state_file.schreiben

    def schreiben(path, data, mit_sicherung=True):
        if passt(pathlib.Path(path), data):
            raise OSError(28, "No space left on device")
        echt(path, data, mit_sicherung)
    return ersetzt(state_file, "schreiben", schreiben)


def depot_nennt(w, **werte):
    """Das Depot nennt ab jetzt diese Werte, z. B. average_price=100.0 (Durchschnittskurs) oder current_price=0.0 (kein aktueller Kurs)."""
    echt = w.b.get_portfolio
    w.b.get_portfolio = lambda: [dataclasses.replace(p, **werte) for p in echt()]


class Kurse:
    """Andere Kurstabellen als in Boerse. index = nur so viele Schlusskurse des Nasdaq. ohne_tag = dieser Schluss fehlt darin.
    etf = die letzten Schlusskurse des ETF, neueste zuletzt. gestern = 5-Minuten-Kurse des ETF vom letzten Handelstag, ab 9 Uhr einer je Stunde.
    ohne_zone = Zeitangaben ohne Zeitzone (deutsche Zeit)."""
    index = ohne_tag = etf = gestern = None
    ohne_zone = False


def candles(symbol, timeframe, period=None, timeout_seconds=20):
    df = nachbau.fake_candles(symbol, timeframe, period, timeout_seconds)
    zeilen = [i for i, t in enumerate(df.index) if t.date() < Uhr.jetzt.date()]          # ohne die laufende Kerze von heute
    if symbol == NDX and Kurse.index is not None:
        df = df.iloc[zeilen[len(zeilen) - Kurse.index:]]
    elif symbol == NDX and Kurse.ohne_tag:
        df = df.iloc[[i for i, t in enumerate(df.index) if t.date() != Kurse.ohne_tag]]
    elif symbol != NDX and timeframe == "1d" and Kurse.etf:
        df["close"] = df["close"].astype(float)
        df.iloc[zeilen[-len(Kurse.etf):], df.columns.get_loc("close")] = Kurse.etf
    elif period == "5d" and Kurse.gestern:
        neun = pd.Timestamp(em.letzter_handelstag_vor(Uhr.jetzt.date(), symbol), tz="Europe/Berlin") + pd.Timedelta(hours=9)
        df = pd.concat([pd.DataFrame({"close": [x]}, index=[neun + pd.Timedelta(hours=i)]) for i, x in enumerate(Kurse.gestern)] + [df[["close"]]])
    elif Kurse.ohne_zone:
        df.index = df.index.tz_convert("Europe/Berlin").tz_localize(None)
    return df


be.fetch_candles = candles


# ================================================================ Handelsfenster, Uhr und Einstellungen
def test_01_handelsfenster_aus_den_einstellungen():
    """Das Fenster endet laut Einstellung um 12: Um 11:59 geht die Order noch raus, ab 12 keine mehr. Beginnt es um 11, geht um 10:59
    noch keine raus."""
    for uhrzeit, erwartet in (("11:59", [1.66]), ("12:00", []), ("12:01", []), ("16:00", [])):
        w = Welt(etf_handel_bis="12:00"); w.am(f"2027-01-12 {uhrzeit}")
        assert w.orders == erwartet, (uhrzeit, w.orders)
    w = Welt(etf_handel_von="11:00"); w.am("2027-01-12 10:59")
    assert not w.orders
    w.am("2027-01-12 11:00")
    assert w.orders == [1.66]
    print("OK 01: das Handelsfenster aus den Einstellungen gilt auf die Minute")


def test_02_einstellung_unbrauchbar():
    """Ein Tippfehler in den Einstellungen: Es wird nicht gehandelt, und es kommt eine Meldung, statt dass der Bot stolpert."""
    for falsch in ({"etf_ticker": "SXRVd_EQ"}, {"etf_ticker": None}, {"etf_handel_von": "neun"}, {"etf_handel_bis": None}, {"etf_taktik": "h9"}):
        w = Welt(**falsch); w.tick(3)
        assert not w.orders and sum("Einstellung falsch" in titel for titel, _ in MELDUNGEN) == 1, (falsch, w.orders, MELDUNGEN)
    print("OK 02: unbrauchbare Einstellungen -> kein Handel, eine Meldung")


def test_03_uhr_geht_falsch():
    """Die Uhr des Rechners geht zehn Minuten nach: Der Bot handelt nicht, auch keinen Verkauf. Stimmt sie wieder, geht es weiter.
    War sie der Grund fuer einen Tag ohne Handel, steht das abends in der Meldung."""
    w = halten("tief"); w.b.uhr_abstand = 600.0; w.tick(5)
    assert w.orders == [5.0] and meldung("Uhr des Rechners geht falsch")
    w.b.uhr_abstand = 0.0; w.tick()
    assert w.orders == [5.0, -5.0]
    w = Welt(); Boerse.kursalter = 120; w.tick()                         # erst fehlt ein frischer Kurs, spaeter geht auch noch die Uhr falsch
    w.b.uhr_abstand = 600.0; w.am("2027-01-12 16:50", 9)
    w.b.uhr_abstand = 0.0; w.am("2027-01-12 17:01")
    assert not w.orders and meldung("Grund: Die Uhr des Rechners geht falsch"), MELDUNGEN
    print("OK 03: Uhr falsch -> kein Handel, die Meldung am Abend nennt den Grund")


def test_04_plan_von_gestern_gilt_nicht():
    """Gestern liess sich der Kauf nicht senden. Heute fehlen die Kurse des Nasdaq noch: Dann wird nicht der Kauf von gestern nachgeholt."""
    w = Welt(); w.b.plan = ["nicht_gesendet"] * 5; w.am("2027-01-12 16:57", 5)
    assert not w.orders and w.zustand["schritte"][0]["art"] == "KAUF"
    Boerse.datenstand = date(2027, 1, 11); w.am("2027-01-13 10:00", 5)
    assert not w.orders, w.orders
    Boerse.datenstand, Boerse.lage = None, "tief"; w.am("2027-01-13 11:00", 5)
    assert not w.orders, "mit den neuen Kursen ist gar kein Kauf mehr noetig"
    print("OK 04: ohne Kurse von heute wird der Plan von gestern nicht ausgefuehrt")


def test_05_einsatz_null_oder_negativ():
    """etf_einsatz_pct auf 0 heisst: nichts im ETF. Der Bot verkauft alles und kauft nichts. Eine negative Zahl gilt wie 0."""
    for einsatz in (0, -20):
        w = Welt(etf_einsatz_pct=einsatz); Boerse.lage = "hoch"; w.tick(3)
        assert not w.orders and not MELDUNGEN, (einsatz, w.orders, MELDUNGEN)
        w = halten("hoch"); w.s["etf_einsatz_pct"] = einsatz; w.tick(3)
        assert w.orders == [5.0, -5.0] and not w.lose and not MELDUNGEN[1:], (einsatz, w.orders, MELDUNGEN)
    print("OK 05: Einsatz 0 oder negativ -> alles verkaufen, nichts kaufen")


# ================================================================ Mengen und Schritte
def test_06_order_unter_einem_euro():
    """Trading 212 nimmt keine Order unter 1 Euro an. Auch wenn swing_min_order_value auf 0 steht, sendet der Bot sie nicht."""
    for bar, erwartet in ((1.8, []), (3.2, [0.016])):                     # Er soll die Haelfte anlegen: 0,90 Euro und 1,60 Euro
        w = Welt(bar=bar, swing_min_order_value=0.0); w.b.erlaubt = w.b.gelernt = 4
        Boerse.lage = "hoch"; w.tick(3)
        assert w.orders == erwartet and meldung("Order zu klein") == (not erwartet), (bar, w.orders, MELDUNGEN)
        assert w.zustand["erledigt"]
    print("OK 06: keine Order unter 1 Euro, auch nicht mit der Einstellung 0")


def test_07_position_einmal_nicht_abrufbar():
    """Direkt nach dem Kauf laesst sich die Position einmal nicht abrufen: Der Bot sieht gleich noch einmal nach und bucht sofort."""
    w = Welt(); faellt_aus(w.b, "get_position"); w.tick()
    assert w.journal == 1.66 and w.zustand["absicht"] is None
    print("OK 07: ein Aussetzer beim Nachsehen haelt die Buchung nicht auf")


def test_08_neustart_und_order_verschwindet():
    """Trading 212 hat den Kauf angenommen, da startet der Bot neu, und die Order steht nirgends mehr. Sie koennte noch ausgefuehrt
    werden, also kommt am selben Tag kein zweiter Kauf. Erst am naechsten Tag entscheidet der Bestand."""
    w = Welt(); w.b.plan = ["wartet"]; w.tick(); w.b.offen = []; w.neustart(); w.tick(90)
    assert w.b.nr == 1 and not w.lose, w.b.nr
    w.am("2027-01-13 10:00", 8)
    assert w.b.nr == 2 and w.journal == 1.66
    print("OK 08: angenommene Order verschwunden, dazu ein Neustart -> am selben Tag kein zweiter Kauf")


def test_09_platte_voll_vor_dem_kauf():
    """Der Bot kann nicht aufschreiben, dass er gleich kauft (Platte voll). Dann kauft er nicht: Nach einem Absturz wuesste er sonst
    nichts mehr davon. Ist wieder Platz, kauft er genau einmal."""
    w = Welt()
    with platte_voll(lambda path, data: bool(data.get("absicht"))):
        try:
            w.tick()
        except OSError:
            pass                                      # die Engine meldet das als Fehler und macht im naechsten Durchlauf weiter
        assert w.b.nr == 0, "ohne Notiz auf der Platte geht keine Order raus"
    w.tick(20)
    assert w.orders == [1.66] and w.journal == 1.66
    print("OK 09: Platte voll -> kein Kauf ohne Notiz, danach genau einer")


def test_10_teilverkauf_vor_dem_kauf():
    """Zwei ETFs, vom ersten soll weniger da sein, vom zweiten mehr: Zuerst geht der Verkauf raus, auch wenn der erste ETF danach noch
    der groessere ist. In einer Pause geht nur der Verkauf raus, auch wenn er erst beim zweiten Mal klappt. Der Kauf wartet, und die
    Anzeige sagt das beim richtigen ETF."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.7, ETF2: 0.2}; w.e._pause_event.set(); w.tick(2)
        assert "Käufe ruhen" in w.anzeige(TK2)["reason"] and "Käufe ruhen" not in w.anzeige(TK)["reason"], "der kleinere Kauf ist zuerst dran"
        w.e._pause_event.clear(); w.tick(4)
        assert [(o["ticker"], o["stueck"]) for o in w.b.orders] == [(TK2, 2.0), (TK, 7.0)], w.b.orders
        Zwei.soll = {ETF: 0.5, ETF2: 0.4}; w.e._pause_event.set(); w.b.plan = ["nicht_gesendet"]; w.am("2027-01-13 10:00", 4)
        assert [(o["ticker"], round(o["stueck"], 6)) for o in w.b.orders[2:]] == [(TK, -2.0)], w.b.orders
        assert "Käufe ruhen" in w.anzeige(TK2)["reason"] and "Ziel 40%" in w.anzeige(TK2)["reason"], w.anzeige(TK2)
        assert "Käufe ruhen" not in w.anzeige(TK)["reason"]
        w.e._pause_event.clear(); w.tick(3)
        assert [(o["ticker"], round(o["stueck"], 6)) for o in w.b.orders[3:]] == [(TK2, 2.0)], w.b.orders
    print("OK 10: Verkauf vor Kauf, in der Pause nur der Verkauf")


def test_11_leeres_konto():
    """Auf dem Konto ist kein Geld: Der Bot stolpert nicht darueber und sagt abends, woran es lag."""
    w = Welt(bar=0.0); w.tick(3); w.am("2027-01-12 17:01")
    assert not w.orders and meldung("Grund: Kein Kapital auf dem Konto"), MELDUNGEN
    print("OK 11: leeres Konto -> kein Handel, Grund in der Meldung am Abend")


def test_12_trockenlauf_mit_weniger_geld():
    """Trockenlauf: 5 Stueck stehen nur im Journal. Hebt jemand das Geld vom Konto ab, zaehlen sie trotzdem als Kapital: 500 Euro,
    davon die Haelfte bleibt investiert."""
    w = Welt(dry_run=True); Boerse.lage = "hoch"; w.tick()
    assert w.journal == 5.0
    w.b.bar = 300.0; w.am("2027-01-13 10:00", 3)
    assert w.journal == 2.5 and not w.b.orders, w.journal
    print("OK 12: Trockenlauf rechnet das ausgegebene Geld ab, aber nie unter null")


def test_13_anzeige_im_dashboard():
    """Das Dashboard zeigt Ziel und heutigen Anteil mit einer Nachkommastelle. Fehlt ein brauchbarer Kurs, steht dort der Grund."""
    w = Welt(); w.tick()
    assert w.anzeige()["indicators"] == {"ziel_pct": 16.7, "ist_pct": 0.0} and w.anzeige()["action"] == "HOLD", w.anzeige()
    w = Welt(); Boerse.lage = "tief"; w.tick()                                              # nichts da, nichts zu kaufen
    assert w.anzeige()["indicators"] == {"ziel_pct": 0.0, "ist_pct": 0.0} and w.anzeige()["action"] == "HOLD", w.anzeige()
    w = halten("mitte"); Boerse.kurs = 105.0; w.tick()                  # 5 Stueck zu 105 = 525 von 1.025 Euro
    assert w.anzeige()["indicators"] == {"ziel_pct": 16.7, "ist_pct": 51.2}, w.anzeige()
    assert w.anzeige()["reason"].endswith("| Ziel 17%, heute 51%") and w.anzeige()["price"] == 105.0
    w = Welt(); Boerse.kursalter = 120; w.tick()
    assert w.anzeige()["action"] == "SKIP" and "120 Minuten alt" in w.anzeige()["reason"]
    print("OK 13: die Anzeige nennt Ziel, Anteil und Hindernis")


def test_14_nichts_zu_tun():
    """Der Bestand passt schon zum Ziel: Der Tag gilt als erledigt. Der Bot fragt dann auch keine Kurse mehr ab, und abends kommt keine
    Meldung ueber einen Tag ohne Handel."""
    w = halten("hoch"); w.tick()
    assert w.zustand["erledigt"] and w.orders == [5.0]
    abrufe = Boerse.abrufe; w.tick(3); w.am("2027-01-13 17:01", 2)
    assert Boerse.abrufe == abrufe
    assert not MELDUNGEN, MELDUNGEN
    print("OK 14: nichts zu tun ist kein Stillstand")


def test_15_neustart_zwischen_zwei_schritten():
    """Der Verkauf ist erledigt, der Kauf noch nicht, da startet der Bot neu: Jede Order geht genau einmal raus und wird einmal gemeldet."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.7, ETF2: 0.2}; w.tick(4)
        Zwei.soll = {ETF: 0.3, ETF2: 0.6}; MELDUNGEN.clear(); w.am("2027-01-13 10:00")
        w.neustart(); w.tick(4)
        assert [t for t, _ in MELDUNGEN] == [f"Trading212-Bot: Verkauf {TK}", f"Trading212-Bot: Kauf {TK2}"], MELDUNGEN
        assert len(w.b.orders) == 4 and round(w.b.pos[TK][0], 6) == 3.0 and round(w.b.pos[TK2][0], 6) == 6.0, w.b.pos
    print("OK 15: Neustart zwischen zwei Schritten -> jeder genau einmal")


# ================================================================ Papier, Kurse und Schlusskurse
def test_16_kurs_weit_neben_dem_letzten_schluss():
    """Der Kurs von Trading 212 liegt 20 % neben dem letzten Schluss: vermutlich ein Datenfehler, also auch kein Verkauf. 14 % kommen an
    wilden Tagen vor, da handelt der Bot."""
    for kurs, erwartet in ((120.0, [5.0]), (80.0, [5.0]), (114.0, [5.0, -5.0]), (86.0, [5.0, -5.0])):
        w = halten("tief"); Boerse.kurs, Boerse.schluss = kurs, 100.0; w.tick(3)
        assert w.orders == erwartet, (kurs, w.orders)
    print("OK 16: Kurs weit neben dem letzten Schluss -> kein Handel")


def test_17_der_letzte_schluss_zaehlt():
    """Der erste Kauf geht nur raus, wenn der Kurs zum Schluss von gestern passt. Was vorgestern oder vor einem Monat war, spielt keine
    Rolle."""
    for schluesse, erwartet in (([90.0, 90.0, 100.0], [1.66]), ([100.0, 100.0, 90.0], [])):
        w = Welt(); Kurse.etf = schluesse; w.tick(3)
        assert w.orders == erwartet and w.zustand["ziel"][ETF] > 0, (schluesse, w.orders)
    print("OK 17: verglichen wird mit dem Schluss von gestern")


def test_18_fuenf_minuten_kurse():
    """Yahoo schickt alle 5-Minuten-Kurse seit dem Morgen, die Zeiten evtl. ohne Zeitzone. Es zaehlt der neueste Kurs. Steigt er zuegig,
    aber stetig, ist das kein Ausreisser."""
    for ohne_zone in (False, True):
        w = Welt(); Kurse.ohne_zone = ohne_zone
        Boerse.kerzen = [100.0] * 12 + [101.0, 103.0, 104.0, 104.5, 105.0]; w.am("2027-01-12 12:00")
        assert w.orders == [1.58] and w.anzeige()["price"] == 105.0, (ohne_zone, w.orders)         # 166,67 Euro zu 105
    print("OK 18: der neueste 5-Minuten-Kurs zaehlt, mit und ohne Zeitzone")


def test_19_papier_einmal_am_tag_pruefen():
    """Vor der ersten Order des Tages prueft der Bot, ob der Ticker der richtige ETF ist. Danach braucht er die Liste von Trading 212 an
    diesem Tag nicht mehr. Am naechsten Tag schon: Ohne sie handelt er nicht, und abends steht das in der Meldung. Kommt sie waehrend der
    Pruefung zurueck, haelt er den ETF nicht fuer unbekannt, sondern kauft im naechsten Durchlauf."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.3, ETF2: 0.2}; w.tick()
        assert len(w.b.orders) == 1
        w.b.meta = {}; w.tick(2)
        assert len(w.b.orders) == 2, "zwischen zwei Schritten faellt die Liste aus: der zweite geht trotzdem raus"
        Zwei.soll = {ETF: 0.0, ETF2: 0.0}; w.am("2027-01-13 10:00", 3); w.am("2027-01-13 17:01")
        assert len(w.b.orders) == 2 and meldung("Grund: Die Instrumentenliste von Trading 212 ist nicht abrufbar"), MELDUNGEN
    w = Welt(); echt, w.b.get_instrument_metadata = w.b.get_instrument_metadata, lambda tk: None; w.tick()
    w.b.get_instrument_metadata = echt; w.tick()
    assert w.orders == [1.66] and not meldung("unbekannt"), (w.orders, MELDUNGEN)
    print("OK 19: das Papier wird einmal am Tag geprueft")


def test_20_papier_passt_nicht():
    """Der Ticker gehoert zu einem anderen Papier oder ist unbekannt: kein Handel, dafuer eine Meldung. Fehlt nur die ISIN oder die
    Waehrung in der Liste, verkauft der Bot trotzdem, was er haelt, auch weniger als ein ganzes Stueck."""
    w = halten("tief"); w.b.meta[TK]["isin"] = "US0000000000"; w.tick(3)
    assert w.orders == [5.0] and meldung("das falsche Papier") and meldung("ISIN US0000000000 statt IE00B53SZB19"), (w.orders, MELDUNGEN)
    for fehlt in ("isin", "currencyCode"):
        w = halten("tief", bar=100.0); w.b.meta[TK].pop(fehlt); w.tick(2)
        assert w.orders == [0.5, -0.5], (fehlt, w.orders)
    w = Welt(); w.b.meta = {"ABC_EQ": {"ticker": "ABC_EQ"}}; w.tick(3); w.am("2027-01-12 17:01")
    assert not w.orders and sum("unbekannt" in t for t, _ in MELDUNGEN) == 1 and meldung(f"Grund: Trading 212 kennt {TK} nicht"), MELDUNGEN
    print("OK 20: falsches oder unbekanntes Papier -> kein Handel. Fehlt nur eine Angabe, geht der Verkauf trotzdem")


def test_21_kurstabelle_unvollstaendig():
    """Die Kurstabelle des Nasdaq ist leer oder viel zu kurz: kein Handel, kein Absturz, und abends steht der Grund in der Meldung."""
    for anzahl, grund in ((0, "keine Schlusskurse"), (1, "Datenfehler"), (150, "200 noetig")):
        w = Welt(); Kurse.index = anzahl; w.tick(3); w.am("2027-01-12 17:01")
        assert not w.orders and meldung("Ziel noch keins. Grund: ") and meldung(grund), (anzahl, MELDUNGEN)
    print("OK 21: Kurstabelle leer oder zu kurz -> kein Handel, Grund in der Meldung")


def test_22_luecke_in_den_letzten_tagen():
    """Einer der letzten 21 Schlusskurse fehlt: Bis mittags wartet der Bot, ob Yahoo ihn nachtraegt. Danach handelt er mit der Luecke."""
    w = Welt(); Kurse.ohne_tag = date(2027, 1, 5); w.am("2027-01-12 11:45")
    assert not w.orders
    w.am("2027-01-12 12:00")
    assert w.orders == [1.66]
    print("OK 22: fehlt ein Schlusskurs, wird bis 12 Uhr gewartet und dann gehandelt")


def test_23_taktik_liefert_unsinn():
    """Die Taktik will an ihrem ersten Tag 180 % investieren: kein Handel und eine Meldung, der Bot laeuft weiter."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.9, ETF2: 0.9}; w.tick(3); w.am("2027-01-12 17:01")
        assert not w.b.orders and meldung("Taktik liefert Unsinn") and meldung("Ziel noch keins. Grund: unbekannt"), MELDUNGEN
    print("OK 23: unsinniges Ziel -> kein Handel")


def test_24_grund_von_gestern():
    """Gestern fehlten die Kurse den ganzen Tag. Heute sind sie da, aber der Bot steht bis zum Schluss in Pause. Endet die Pause erst
    danach, nennt die Meldung am Abend nicht mehr den Grund von gestern."""
    w = Welt(); Boerse.datenstand = date(2027, 1, 8); w.tick(); w.am("2027-01-12 17:01")
    assert meldung("Grund: ^NDX: letzter Schluss ist vom 2027-01-08"), MELDUNGEN
    Boerse.datenstand = None; MELDUNGEN.clear(); w.e._pause_event.set(); w.am("2027-01-13 10:00", 2)
    w.e._pause_event.clear(); w.am("2027-01-13 17:01")
    assert not w.orders and meldung("Ziel SXRV.DE 16.7%. Grund: unbekannt"), MELDUNGEN
    print("OK 24: der Grund von gestern steht nicht in der Meldung von heute")


def test_25_meldung_am_abend():
    """Ein Tag endet ohne Handel: Abends steht in der Meldung, was im Weg war. Auch wenn gestern alles erledigt war, und auch in einer
    Pause, denn verkaufen duerfte der Bot da. Hat er schon gemeldet, dass er fuer heute aufgibt, kommt abends keine zweite Meldung."""
    for pause in (False, True):
        w = halten("mitte"); Boerse.datenstand = date(2027, 1, 11)
        if pause:
            w.e._pause_event.set()
        w.tick(); w.am("2027-01-13 17:01")
        assert w.orders == [5.0] and meldung("Ziel noch keins. Grund: ^NDX"), (pause, MELDUNGEN)
        w = halten("mitte"); w.b.plan = ["nicht_gesendet"]
        if pause:
            w.e._pause_event.set()
        w.am("2027-01-13 16:59"); w.am("2027-01-13 17:01")
        assert w.orders == [5.0] and meldung(f"Ziel SXRV.DE 16.7%. Grund: VERKAUF {TK} ließ sich nicht senden"), (pause, MELDUNGEN)
    w = Welt(); w.b.plan = ["abgelehnt"]; w.am("2027-01-12 16:59"); w.am("2027-01-12 17:01")
    assert not w.orders and meldung(f"Grund: KAUF {TK}: Trading 212 lehnt ab: 400 abgelehnt"), MELDUNGEN
    w = Welt(); w.b.plan = ["abgelehnt"] * 3; w.am("2027-01-12 16:57", 6)
    assert w.b.nr == 3 and len(MELDUNGEN) == 1 and meldung("Für heute ist Schluss, morgen neuer Versuch"), MELDUNGEN
    print("OK 25: die Meldung am Abend nennt, was heute im Weg war")


# ================================================================ Bestand im Depot gegen Journal
def test_26_aktiensplit():
    """Aus 5 Stueck werden 10 halb so teure, oder 7,5, oder 2,5 doppelt so teure: Das Journal folgt, gehandelt wird nichts."""
    for stueck in (10.0, 7.5, 2.5):
        w = halten(); kurs = 500.0 / stueck
        w.b.pos[TK] = (stueck, kurs); Boerse.kurs = kurs; w.tick(2)
        assert w.journal == stueck and round(w.lose[0]["entry_price"], 6) == round(kurs, 6) and w.orders == [5.0], (stueck, w.journal, w.orders)
        assert meldung(f"Aus 5 wurden {stueck:g} Stück"), MELDUNGEN
    # Haelt der Mensch selbst welche, sagt der Betrag nichts: Er hatte 10 zu 250 Euro und hat 2,5 Stueck des Bots verkauft.
    w = halten(); w.eigene(10.0); w.b.pos[TK] = (12.5, 200.0); w.tick(12)
    assert w.journal == 5.0 and not meldung("Aktiensplit") and meldung("Bestand unklar"), (w.journal, MELDUNGEN)
    print("OK 26: Aktiensplit erkannt, aber nicht, wenn der Mensch eigene Stuecke im selben ETF hat")


def test_27_kurze_aussetzer_zaehlen_nicht_zusammen():
    """Das Depot kommt dreimal fuer ein paar Minuten leer zurueck, dazwischen stimmt es. Das ist kein fehlender Bestand: keine Frage."""
    w = halten()
    for _ in range(3):
        w.b.stoerung = True; w.tick(6)
        w.b.stoerung = False; w.tick()
    assert w.journal == 5.0 and not w.sperre.exists() and not MELDUNGEN, MELDUNGEN
    print("OK 27: kurze Aussetzer des Depots zaehlen nicht zusammen")


def test_28_verkauf_von_hand_in_zwei_schritten():
    """Der Mensch verkauft ein Stueck und eine Minute spaeter noch eins. Solange sich der Bestand aendert, wartet der Bot. Nach drei
    gleichen Blicken traegt er beide aus."""
    w = halten(); w.b.mensch(TK, -1.0); w.tick(); w.b.mensch(TK, -1.0); w.tick(2)
    assert w.journal == 5.0
    w.tick()
    assert w.journal == 3.0 and w.verkauft() == [(2.0, 100.0)], w.verkauft()
    print("OK 28: Verkauf von Hand in zwei Schritten -> einmal gebucht, wenn der Bestand steht")


def test_29_mensch_verkauft_und_kauft():
    """Der Mensch verkauft 3 Stueck des Bots und kauft danach eins fuer sich. Ausgetragen werden 3, nicht nur die 2, die im Depot fehlen."""
    w = halten(); w.b.mensch(TK, -3.0); Uhr.weiter(5); w.b.mensch(TK, 1.0); w.tick(3)
    assert w.journal == 2.0 and w.broker == 3.0 and meldung("3 Stück außerhalb des Bots verkauft"), (w.journal, MELDUNGEN)
    print("OK 29: Verkauf von Hand und danach ein eigener Kauf -> nur der Verkauf zaehlt")


def test_30_zweimal_von_hand_verkauft():
    """Der Mensch verkauft ein Stueck, der Bot bucht es. Spaeter verkauft er noch eins: Der erste Verkauf zaehlt nicht noch einmal."""
    w = halten(); w.b.mensch(TK, -1.0); w.tick(4)
    assert w.journal == 4.0
    w.b.mensch(TK, -1.0); w.tick(4)
    assert w.journal == 3.0 and w.verkauft() == [(1.0, 100.0), (1.0, 100.0)], w.verkauft()
    print("OK 30: zwei Verkaeufe von Hand nacheinander -> jeder einmal")


def test_31_beleg_kommt_nach_der_frage():
    """Ein Verkauf von Hand steht erst spaet in der Order-Historie, da hat der Bot schon gefragt. Er bucht ihn dann selbst. Der Mensch gibt
    die Kaeufe frei, und gleich darauf kommt das Depot leer an: Das ist keine Antwort auf die alte Frage, die Stuecke sind noch da."""
    w = halten(); w.b.historie_nach = 15 * 60; w.b.mensch(TK, -2.0); w.tick(12)
    assert w.journal == 5.0 and w.sperre.exists() and w.zustand["frage"] == TK
    w.tick(5)
    assert w.journal == 3.0 and meldung("2 Stück außerhalb des Bots verkauft") and w.zustand["frage"] is None, (w.journal, MELDUNGEN)
    w.sperre.unlink(); w.b.stoerung = True; w.tick(6)
    assert w.journal == 3.0, "ein leeres Depot loescht nicht das Journal"
    w.b.stoerung = False; w.tick(2); w.gleich()
    assert w.journal == 5.0, "danach stellt der Bot sein Ziel wieder her"
    print("OK 31: findet sich der Beleg doch noch, ist die Frage erledigt")


def test_32_historie_beim_handverkauf_nicht_abrufbar():
    """Der Mensch hat verkauft, aber Trading 212 zeigt die Order-Historie gerade nicht: Der Bot wartet und bucht, sobald sie wieder da ist."""
    w = halten(); w.b.historie_weg = True; w.b.mensch(TK, -2.0); w.tick(6)
    assert w.journal == 5.0 and not w.sperre.exists()
    w.b.historie_weg = False; w.tick()
    assert w.journal == 3.0 and meldung("2 Stück außerhalb des Bots verkauft")
    print("OK 32: Historie weg -> der Verkauf von Hand wird spaeter gebucht")


def test_33_journal_beim_handverkauf_gesperrt():
    """Das Journal ist gerade gesperrt: Der Bot meldet nicht, es sei angepasst, und traegt den Verkauf spaeter genau einmal ein. Dasselbe,
    wenn der Mensch den Bestand bestaetigt hat."""
    w = halten(); w.b.mensch(TK, -2.0)
    with journal_gesperrt("log_exit"):
        w.tick(5)
        assert w.journal == 5.0 and not meldung("Journal ist angepasst"), MELDUNGEN
    w.tick()
    assert w.journal == 3.0 and w.verkauft() == [(2.0, 100.0)] and meldung("Das Journal ist angepasst")
    w = halten(); w.b.hand_sichtbar = False; w.b.mensch(TK, -2.0); w.tick(10); w.sperre.unlink()
    with journal_gesperrt("log_exit"):
        w.tick(2)
        assert w.journal == 5.0 and not meldung(f"{TK} angepasst") and w.zustand["frage"] == TK, MELDUNGEN
    w.tick()
    assert w.journal == 3.0 and w.verkauft() == [(2.0, 100.0)] and meldung(f"{TK} angepasst") and w.zustand["frage"] is None
    print("OK 33: Journal gesperrt -> keine falsche Meldung, spaeter genau einmal ausgetragen")


def test_34_verkauf_von_hand_gleich_nach_dem_kauf():
    """Eine Minute nach dem Kauf verkauft der Mensch 2 Stueck. Die Uhr von Trading 212 geht 90 Sekunden nach, dort steht der Verkauf also
    mit einer Zeit vor dem Kauf. Er zaehlt trotzdem."""
    w = Welt(); w.b.uhr = -90; Boerse.lage = "hoch"; w.tick(); w.b.mensch(TK, -2.0); w.tick(4)
    assert w.journal == 3.0 and meldung("2 Stück außerhalb des Bots verkauft"), (w.journal, MELDUNGEN)
    print("OK 34: Verkauf von Hand direkt nach dem Kauf, Uhren verschieden -> trotzdem erkannt")


def test_35_winzige_fehlmenge():
    """Von 50 Stueck fehlen 0,1 %, und ein Verkauf ist nicht zu finden: Nach zehn Minuten macht der Bot weiter. Hat er alles verkauft, ist
    auch das Journal leer: Zu den fehlenden 5 Euro fragt er spaeter nicht noch. Bei 0,3 % fragt er. Verkaufen soll er trotzdem alles, also
    verkauft er, was da ist. Die fehlenden 15 Euro bleiben im Journal, bis der Mensch geantwortet hat."""
    for fehlt, fragt in ((0.05, False), (0.15, True)):
        w = halten("tief", bar=10000.0); w.b.pos[TK] = (50.0 - fehlt, 100.0); w.tick(9)
        assert len(w.orders) == 1 and not w.sperre.exists(), (fehlt, w.orders)
        w.tick(4)
        assert w.sperre.exists() == fragt and w.orders[1:] == [fehlt - 50.0], (fehlt, w.orders)
        w.tick(12)
        assert w.journal == (fehlt if fragt else 0.0) and bool(meldung("Bestand unklar")) == fragt, (fehlt, w.lose, MELDUNGEN)
    print("OK 35: 0,1 % Fehlmenge haelt den Bot nicht auf, 0,3 % schon")


def test_36_winziger_bestand_und_leeres_depot():
    """Der Bot haelt nur noch einen Rest fuer 50 Cent, und das Depot kommt leer an. Er streicht ihn nicht einfach aus dem Journal."""
    w = halten(); w.e.journal.update_quantity(w.lose[0]["id"], 0.005, 100.0); w.b.pos[TK] = (0.005, 100.0)
    w.b.stoerung = True; w.tick(9)
    assert w.journal == 0.005 and not w.verkauft(), (w.journal, w.verkauft())
    print("OK 36: auch ein winziger Bestand verschwindet nicht wegen eines Aussetzers")


def test_37_kleiner_verkauf_von_hand():
    """Der Mensch verkauft Stuecke fuer 1,50 Euro. Das ist kein Rest vom Runden: Im Journal steht, dass es ein Verkauf von Hand war. Fehlt
    dagegen weniger als 1 Euro, wird das still ausgetragen."""
    w = halten(); w.b.mensch(TK, -0.015); w.tick(4)
    assert w.verkauft() == [(0.015, 100.0)] and "von Hand verkauft" in w.e.journal.get_trades(1)[0]["exit_reason"] and meldung("0.015 Stück")
    w = halten("hoch", bar=100.0); w.b.mensch(TK, -0.005); w.tick(4)                 # 0,5 Stueck, davon fehlen 1 %
    assert w.verkauft() == [(0.005, 100.0)] and "Rest unter 1 Euro" in w.e.journal.get_trades(1)[0]["exit_reason"] and not MELDUNGEN, MELDUNGEN
    print("OK 37: ab 1 Euro gilt ein Verkauf von Hand als solcher, darunter als Rest")


def test_38_neustart_nach_handelsschluss():
    """Abends startet der Bot neu und hat noch keinen Kurs. Dass 0,9 Stueck fehlen, sind trotzdem rund 100 Euro und kein Rest: Er fragt.
    Bestaetigt der Mensch das, gilt als Kurs der vom letzten Kauf."""
    w = Welt(); w.tick(); Boerse.lage, Boerse.kurs = "hoch", 110.0; w.am("2027-01-13 10:00")
    assert [t["entry_price"] for t in w.lose] == [100.0, 110.0]
    w.neustart(); w.b.hand_sichtbar = False; w.b.mensch(TK, -0.9); w.am("2027-01-13 19:00", 10)
    assert w.sperre.exists() and not w.verkauft(), w.verkauft()
    w.sperre.unlink(); w.tick(3)
    assert w.verkauft() == [(0.9, 110.0)], w.verkauft()
    print("OK 38: ohne aktuellen Kurs zaehlt der vom letzten Kauf")


def test_39_mehr_eigene_als_im_depot():
    """In eigene_bestaende.json stehen 10 Stueck, im Depot liegen aber nur 8, samt der 5 des Bots. Die Frage nennt genau diese Zahlen. Nach
    der Freigabe traegt der Bot seine 5 aus, nicht mehr."""
    w = halten(); w.eigene(10.0); w.b.pos[TK] = (8.0, 100.0); w.tick(10)
    assert meldung(f"Im Depot liegen 8 Stück {TK}. Davon sind laut eigene_bestaende.json 10 deine, dazu müssten 5 vom Bot kommen"), MELDUNGEN
    w.sperre.unlink(); w.tick(3)
    assert not w.lose and meldung("5 Stück sind aus dem Journal ausgetragen"), MELDUNGEN
    print("OK 39: mehr eigene eingetragen als da sind -> Frage mit den richtigen Zahlen")


def test_40_sperre_aus_anderem_grund():
    """Als der Bot fragen will, gilt schon eine Kaufsperre zu einem anderen Titel. Sie bleibt, wie sie ist. Wer sie loescht, hat damit nicht
    die Frage nach dem ETF beantwortet. Umgekehrt haelt eine neue fremde Sperre die Antwort nicht auf."""
    fremd = {"gesperrt": True, "art": "kauf_unklar", "ticker": "AAPL_US_EQ", "grund": "Kauf AAPL_US_EQ unklar"}
    w = halten(); w.sperre.write_text(json.dumps(fremd), encoding="utf-8"); w.b.hand_sichtbar = False; w.b.mensch(TK, -2.0); w.tick(12)
    assert json.loads(w.sperre.read_text(encoding="utf-8")) == fremd and w.journal == 5.0 and not w.zustand.get("frage")
    w.sperre.unlink(); w.tick(2)
    assert w.journal == 5.0 and w.sperre.exists() and w.zustand["frage"] == TK, "jetzt stellt er seine eigene Frage"
    w.sperre.write_text(json.dumps(fremd), encoding="utf-8"); w.tick(3)               # die eigene ist weg, dafuer gilt wieder die fremde
    assert w.journal == 3.0 and json.loads(w.sperre.read_text(encoding="utf-8")) == fremd
    print("OK 40: eine fremde Kaufsperre bleibt stehen und zaehlt weder als Frage noch als Antwort")


def test_41_frage_erledigt_sich():
    """Der Bot hat gefragt, dann stimmt der Bestand wieder. Er zieht die Frage zurueck. Hat der Mensch die Datei schon geloescht, stoert ihn
    das nicht. Steht dort inzwischen eine andere Sperre, bleibt sie: zu einer Aktie, zum anderen ETF, oder weil im selben ETF 4
    unbekannte Stuecke liegen."""
    for art, titel, dazu in ((None, None, 0.0), ("kauf_unklar", "AAPL_US_EQ", 0.0), ("etf", TK2, 0.0), ("bestand", TK, 4.0)):
        w = halten(); w.b.stoerung = True; w.tick(10)
        assert w.zustand["frage"] == TK and w.sperre.exists()
        w.sperre.unlink()
        if art:
            w.sperre.write_text(json.dumps({"gesperrt": True, "art": art, "ticker": titel, "grund": "anderer Grund"}), encoding="utf-8")
        w.b.stoerung = False; w.b.pos[TK] = (5.0 + dazu, 100.0); w.tick()
        assert w.zustand["frage"] is None and w.journal == 5.0 and w.sperre.exists() == bool(art), (art, titel, w.zustand)
    print("OK 41: stimmt der Bestand wieder, ist die Frage erledigt, fremde Sperren bleiben")


def test_42_erinnerung_an_die_offene_frage():
    """Die Frage bleibt zwei Tage unbeantwortet: Der Bot erinnert einmal am Tag daran."""
    w = halten(); w.b.hand_sichtbar = False; w.b.mensch(TK, -2.0); w.tick(10); MELDUNGEN.clear()
    w.tick(50, abstand=3600)
    assert sum("Einstiege gesperrt" in t for t, _ in MELDUNGEN) == 2 and w.journal == 5.0, MELDUNGEN
    print("OK 42: an eine offene Frage erinnert der Bot taeglich")


def test_43_antwort_genuegt_einmal():
    """Die Zustandsdatei ging verloren, die Sperre mit der Frage liegt noch da. Der Mensch muss trotzdem nur einmal antworten."""
    w = halten(); w.b.hand_sichtbar = False; w.b.mensch(TK, -2.0); w.tick(10)
    (w.ordner / "etf_modus.json").unlink(); w.neustart(); w.tick(11)
    assert w.sperre.exists() and w.journal == 5.0
    w.sperre.unlink(); w.tick(3)
    assert w.journal == 3.0
    print("OK 43: eine Antwort genuegt, auch wenn die Zustandsdatei verloren ging")


def test_44_zwei_etfs_einer_fehlt():
    """Beim ersten ETF stimmt alles, vom zweiten hat der Mensch ein Stueck verkauft: Das faellt trotzdem auf."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.4, ETF2: 0.4}; w.tick(4); w.b.mensch(TK, -1.0); w.tick(4)
        da = {t["ticker"]: round(t["quantity"], 6) for t in w.lose}
        assert da == {TK: 3.0, TK2: 4.0}, da
    print("OK 44: bei mehreren ETFs wird jeder geprueft")


def test_45_alles_weg_ohne_beleg():
    """Alle Stuecke fehlen ohne Erklaerung. Die Frage nennt beide Zahlen und sagt, wie der Mensch antwortet."""
    w = halten(); w.b.hand_sichtbar = False; w.b.mensch(TK, -5.0); w.tick(10)
    assert meldung(f"Im Journal stehen 5 Stück {TK}, im Depot liegen 0. ") and meldung("lösche data/order_unklar.json, dann übernimmt ihn der Bot")
    w.sperre.unlink(); w.tick(3)
    assert not w.lose and w.verkauft() == [(5.0, 100.0)]
    print("OK 45: alles weg -> Frage mit Zahlen und Anleitung")


# ================================================================ Orders mit unklarem Ausgang
def test_46_uhr_von_trading_212_geht_falsch():
    """Die Antwort auf den Kauf geht verloren, und nur die Haelfte wurde ausgefuehrt. Die Uhr von Trading 212 geht 90 Sekunden nach, die
    Order steht dort also mit einer Zeit vor dem Senden. Oder sie geht vor. Der Bot findet sie trotzdem gleich und bucht genau die
    Haelfte."""
    for uhr in (-90, 90):
        w = Welt(); w.b.uhr = uhr; w.b.plan = ["unklar_teil"]; w.tick()
        assert w.sperre.exists() and meldung("Findet er bis zum nächsten Handelstag nichts, entscheidet der Bestand im Depot")
        w.tick(5)
        assert w.journal == 0.83 and w.b.nr == 1 and not w.sperre.exists(), (uhr, w.journal, w.b.nr)
    print("OK 46: Order ohne Antwort wird auch gefunden, wenn die Uhren verschieden gehen")


def test_47_trading_212_verwirft_die_order():
    """Trading 212 nimmt den Kauf an und verwirft ihn dann: Der Bot versucht es noch einmal. Dass etwas geklaert ist, meldet er nur, wenn er
    die Order vorher als unklar gemeldet hatte."""
    for plan, geklaert in (("storniert", False), ("unklar_storniert", True)):
        w = Welt(); w.b.plan = [plan]; w.tick(6)
        assert w.orders == [1.66] and w.b.nr == 2 and meldung(f"KAUF {TK} geklärt") == geklaert, (plan, w.orders, MELDUNGEN)
    print("OK 47: verworfene Order -> neuer Versuch, Entwarnung nur nach einer Warnung")


def test_48_kurs_im_journal():
    """Ins Journal gehoert der echte Kurs der Order. Nennt ihn die Order-Historie nicht, folgt er beim Verkauf aus dem Kontostand und beim
    Kauf aus dem Durchschnittskurs im Depot. Passt der nicht, oder zeigt das Depot den Kauf noch nicht, gilt der Kurs vor der Order.
    Beim ersten Kauf ist der Durchschnittskurs genau der bezahlte. Dann passt er auch, wenn er 14 % neben dem Kurs von Yahoo liegt."""
    w = halten("tief"); w.b.ohne_kurs, w.b.aufschlag = True, 0.99; w.tick()
    assert w.verkauft() == [(5.0, 99.0)], w.verkauft()
    w = Welt(); w.b.aufschlag = 1.004; depot_nennt(w, average_price=100.0); w.tick()             # das Depot rundet, die Historie ist genau
    assert [round(t["entry_price"], 6) for t in w.lose] == [100.4], w.lose[0]["entry_price"]
    for schnitt, kurs in ((102.0, 102.0), (114.0, 114.0), (116.0, 100.0)):
        w = Welt(); w.b.ohne_kurs = True; depot_nennt(w, average_price=schnitt); w.tick()
        assert [round(t["entry_price"], 6) for t in w.lose] == [kurs], (schnitt, w.lose[0]["entry_price"])
    w = Welt(); w.b.ohne_kurs, w.b.depot_nach = True, 400.0; w.tick(5)                   # erster Kauf: Der Titel fehlt im Depot noch
    assert [t["entry_price"] for t in w.lose] == [100.0]
    w.tick(5); Boerse.lage = "hoch"; w.am("2027-01-13 10:00", 5)                         # zweiter: Das Depot zeigt noch die alte Menge
    assert [t["entry_price"] for t in w.lose] == [100.0, 100.0] and w.journal == 5.0, (w.journal, w.orders)
    print("OK 48: im Journal steht der echte Kurs, sonst der beste, den es gibt")


def test_49_order_verschwindet_ueber_nacht():
    """Trading 212 hat den Kauf angenommen, danach ist er nirgends mehr zu finden. Wurde er doch noch ausgefuehrt, steht das sicher erst am
    naechsten Handelstag im Depot. Vorher entscheidet der Bot nichts: nicht kurz nach Mitternacht und nicht spaet am selben Abend."""
    for gesendet, spaeter in (("2027-01-12 16:50", "2027-01-13 00:10"), ("2027-01-12 09:30", "2027-01-12 22:00")):
        w = Welt(); w.b.plan = ["wartet"]; w.am(gesendet); w.b.offen = []; w.tick(12); w.am(spaeter, 3)
        assert w.zustand["absicht"] and w.b.nr == 1 and not w.lose, (spaeter, w.zustand["absicht"])
        w.am("2027-01-13 10:00", 8)
        assert w.b.nr == 2 and w.journal == 1.66, (gesendet, w.b.nr)
    print("OK 49: ueber eine verschwundene Order entscheidet das Depot erst am naechsten Handelstag")


def test_50_order_eines_menschen_wartet():
    """Der Kauf des Bots kam nie an. Zugleich wartet in der App ein Kaufauftrag des Menschen ueber genauso viele Stuecke. Das ist nicht die
    Order des Bots: Auch der Kill-Switch storniert sie nicht."""
    w = Welt(); w.b.plan = ["unklar_weg"]; w.tick(); w.b.offen.append(w.b._zeile("hand1", TK, 1.66, "NEW")); w.tick(4)
    assert not meldung("wartet noch")
    res = w.e.kill()
    assert len(w.b.offen) == 1 and not w.b.orders and any("Der letzte Kauf (1.66 Stück) ist noch ungeklärt" in f for f in res["errors"]), res
    print("OK 50: die wartende Order eines Menschen haelt der Bot nicht fuer seine")


def test_51_unlesbarer_eintrag_in_der_orderliste():
    """In der Liste der offenen Orders steht etwas, das der Bot nicht lesen kann. Die eigene Order findet er trotzdem, und der Kill-Switch
    storniert sie."""
    w = Welt(); w.b.plan = ["unklar_wartet"]; w.tick(); echt = w.b.get_open_orders
    w.b.get_open_orders = lambda: ["kaputt", None, *echt()]; w.tick(3)
    assert meldung("wartet noch")
    res = w.e.kill()
    assert not w.b.offen and not w.b.orders and not res["errors"], res
    print("OK 51: ein unlesbarer Eintrag in der Orderliste stoert nicht")


def test_52_depot_leer_waehrend_der_verkauf_wartet():
    """Der Verkauf aller Stuecke wartet noch bei Trading 212, da kommt das Depot acht Minuten lang leer an. Verkauft ist deshalb noch
    nichts. Gebucht wird erst die Ausfuehrung, genau einmal. Dasselbe, wenn gleich nach dem Senden auch die Orderliste ausfaellt."""
    w = halten("tief"); w.b.plan = ["wartet"]; w.tick(); w.b.stoerung = True; w.tick(8)
    assert w.journal == 5.0 and w.zustand["absicht"], w.journal
    w.b.stoerung = False; w.tick(2); w.b.ausfuehren(); w.tick(2)
    assert not w.lose and w.verkauft() == [(5.0, 100.0)] and w.b.nr == 2
    w = halten("tief"); w.b.plan = ["wartet"]; echt = w.b.place_market_order

    def senden(t, q):
        order = echt(t, q); w.b.stoerung = True; faellt_aus(w.b, "get_open_orders", mal=99)
        return order
    w.b.place_market_order = senden; w.tick(2)
    assert w.journal == 5.0 and w.zustand["absicht"], w.verkauft()
    w.b.stoerung = False; del w.b.get_open_orders; w.b.ausfuehren(); w.tick(3)
    assert not w.lose and w.verkauft() == [(5.0, 100.0)] and w.b.nr == 2
    print("OK 52: leeres Depot ist kein Beweis fuer den Verkauf, solange die Order noch wartet")


def test_53_verkauf_kam_nie_an_trotz_kaufsperre():
    """Die Antwort auf den Verkauf ging verloren, er kam nie an. Zugleich gilt eine Kaufsperre zu einem anderen Titel. Die haelt den Verkauf
    nicht auf: Am selben Tag geht nichts mehr raus, am naechsten sendet der Bot ihn noch einmal."""
    w = halten("tief"); w.sperre.write_text(json.dumps({"gesperrt": True, "art": "kauf_unklar", "ticker": "AAPL_US_EQ"}), encoding="utf-8")
    w.b.plan = ["unklar_weg"]; w.tick(14)
    assert w.orders == [5.0] and w.b.nr == 2, w.orders
    morgen(w)
    assert w.orders == [5.0, -5.0] and not w.lose and w.sperre.exists(), w.orders
    print("OK 53: ein verlorener Verkauf wird am naechsten Tag wiederholt, auch bei einer Kaufsperre")


def test_54_absturz_und_ein_mensch_kauft():
    """Der Bot stuerzt beim Kauf ab, die Order wurde ausgefuehrt, steht aber noch nicht in der Historie. Der Mensch kauft 3 Stueck desselben
    ETF. Aus Depot und Historie folgt am naechsten Tag trotzdem: 1,66 gehoeren dem Bot."""
    w = Welt(); w.b.plan, w.b.historie_nach = ["absturz"], 1e9
    stirbt(w)
    w.neustart(); w.b.historie_nach = 0.0; w.b.mensch(TK, 3.0); w.tick(14)
    w.s["strategy_mode"] = "swing"; morgen(w)                                              # nur klaeren, nichts Neues senden
    assert w.journal == 1.66 and w.broker == 4.66 and w.b.nr == 1, (w.journal, w.broker, w.b.nr)
    print("OK 54: Absturz beim Kauf und ein Kauf von Hand -> gebucht wird nur der eigene")


# ================================================================ Zustandsdatei und Journal
def test_55_zustandsdatei_unvollstaendig():
    """Zu einer gesendeten Order fehlt in der Zustandsdatei eine Angabe (von Hand bearbeitet, andere Version des Bots). Dann weiss er nicht,
    was mit ihr ist, und kauft nichts, bis ein Mensch nachgesehen hat. Das gilt auch fuer die Verkaeufe des Kill-Switch."""
    w = Welt(); w.b.plan = ["wartet"]; w.tick(); st = w.zustand; a = st["absicht"]
    ohne = [{k: v for k, v in a.items() if k != feld} for feld in ("art", "ticker", "order_id", "unklar", "grund", "stueck", "kurs", "zeit",
                                                                   "vorher", "einstand", "journal_vorher", "ziel")]
    faelle = [{"absicht": x} for x in (*ohne, {**a, "ticker": ""}, {**a, "stueck": "viele"}, "kaputt", ["kaputt"])]
    faelle += [{"absicht": None, "notverkauf": x} for x in ([ohne[0]], [a, ohne[5]], ["kaputt"], "kaputt", {"art": "VERKAUF"})]
    for falsch in faelle:
        (w.ordner / "etf_modus.json").write_text(json.dumps({**st, **falsch}), encoding="utf-8")
        w.sperre.unlink(missing_ok=True); MELDUNGEN.clear(); w.neustart(); w.tick()
        assert w.sperre.exists() and meldung("Zustandsdatei unlesbar") and w.b.nr == 1, (falsch, MELDUNGEN)
    print("OK 55: unvollstaendige Angaben zu einer Order -> keine Kaeufe ohne einen Menschen")


def test_56_freigabe_nach_unlesbarer_datei():
    """Die Zustandsdatei war unlesbar, der Mensch hat nachgesehen und die Sperre geloescht: Der Bot kauft wieder, und die Sperre kommt nicht
    zurueck, auch nicht nach einem Neustart. Steht dort nur bei der Freigabe Unsinn, verkauft er weiter wie geplant."""
    w = Welt(); (w.ordner / "etf_modus.json").write_text("{kaputt", encoding="utf-8"); w.neustart(); w.tick(3)
    assert not w.orders and w.sperre.exists()
    w.sperre.unlink(); w.tick(2); w.neustart(); w.tick(2)
    assert w.orders == [1.66] and not w.sperre.exists(), w.orders
    w = halten("tief"); (w.ordner / "etf_modus.json").write_text(json.dumps({**w.zustand, "freigabe": "ja"}), encoding="utf-8")
    w.neustart(); w.tick(2)
    assert w.orders == [5.0, -5.0] and not w.lose, w.orders
    print("OK 56: nach der Freigabe geht es normal weiter")


def test_57_verkauf_ueber_zwei_kaeufe():
    """Der Bot hat 1,66 und 3,34 Stueck gekauft und verkauft 3,33: Der erste Kauf ist damit ganz erledigt, der zweite zur Haelfte. Klemmt
    das Journal nach dem ersten Eintrag, traegt er spaeter genau den Rest nach."""
    for klemmt in (False, True):
        w = Welt(); w.tick(); Boerse.lage = "hoch"; w.am("2027-01-13 10:00")
        assert [t["quantity"] for t in w.lose] == [1.66, 3.34]
        Boerse.lage = "mitte"; Uhr.stelle("2027-01-14 10:00")
        if klemmt:
            with journal_gesperrt("log_exit", ab=2):
                w.tick(2)
            assert w.verkauft() == [(1.66, 100.0)] and meldung("Journal nicht beschreibbar"), w.verkauft()
        w.tick(2)
        assert w.verkauft() == [(1.66, 100.0), (1.67, 100.0)] and [round(t["quantity"], 6) for t in w.lose] == [1.67], (klemmt, w.verkauft())
        w.gleich()
    # Der Mensch verkauft genau so viele, wie der erste Kauf hatte: Der zweite bleibt, wie er ist.
    w = Welt(); w.tick(); Boerse.lage = "hoch"; w.am("2027-01-13 10:00"); w.b.mensch(TK, -1.66); MELDUNGEN.clear(); w.tick(3)
    assert w.verkauft() == [(1.66, 100.0)] and [t["quantity"] for t in w.lose] == [3.34] and meldung("1.66 Stück außerhalb des Bots verkauft")
    assert not meldung("Journal-Fehler"), MELDUNGEN
    print("OK 57: verkauft wird aus dem aeltesten Kauf zuerst, nach einer Stoerung nur der Rest")


def test_58_absturz_zwischen_journal_und_zustandsdatei():
    """Der Kauf steht schon im Journal, da geht das Speichern der Zustandsdatei schief, und der Bot startet neu: Es bleibt bei genau einem
    Eintrag, ohne Stop und ohne Kursziel, denn beides hat diese Taktik nicht."""
    w = Welt()
    with platte_voll(lambda path, data: data.get("erledigt")):
        try:
            w.tick()
        except OSError:
            pass
    w.neustart(); w.tick(3)
    assert [t["quantity"] for t in w.lose] == [1.66] and w.b.nr == 1 and w.zustand["erledigt"], w.lose
    assert w.lose[0]["stop_loss"] == 0 and w.lose[0]["take_profit"] == 0
    print("OK 58: Absturz nach dem Eintrag ins Journal -> kein zweiter und kein leerer Eintrag")


def test_59_journal_und_platte_zugleich():
    """Der Kauf ist ausgefuehrt, aber weder das Journal noch die Zustandsdatei lassen sich beschreiben: eine Meldung, spaeter ein Eintrag."""
    w = Welt(); w.b.plan = ["wartet"]; w.tick(); w.b.ausfuehren()
    with journal_gesperrt(), platte_voll():
        w.tick(3)
    assert sum("Journal nicht beschreibbar" in t for t, _ in MELDUNGEN) == 1 and not w.lose, MELDUNGEN
    w.tick(2)
    assert [t["quantity"] for t in w.lose] == [1.66] and w.b.nr == 1
    print("OK 59: Journal und Zustandsdatei zugleich gesperrt -> eine Meldung, spaeter genau ein Eintrag")


# ================================================================ Kill-Switch
def nur_vier_unbekannt(fehler, eigene):
    """Der Kill-Switch hat nichts zu melden. Nur wenn der Mensch seine 4 Stueck nicht eingetragen hat, sagt er, dass sie noch da liegen."""
    return not fehler if eigene else len(fehler) == 1 and "liegen noch 4 Stück, von denen der Bot nichts weiß" in fehler[0]


def druecken(w):
    """Drueckt den Kill-Switch. Rueckgabe: (verkaufte Titel, Meldungen, wie lange es gedauert hat)"""
    beginn = Uhr.jetzt
    res = w.e.kill()
    return res["closed_positions"], res["errors"], (Uhr.jetzt - beginn).total_seconds()


@contextlib.contextmanager
def bot_haengt(w):
    """Der Bot-Thread haengt in einer Anfrage und gibt die gemeinsame Order-Sperre nicht frei."""
    w.e._KILL_WARTEZEIT_S = 0.05
    bereit, fertig = threading.Event(), threading.Event()

    def haengt():
        with w.e._order_lock:
            bereit.set()
            fertig.wait(20)
    t = threading.Thread(target=haengt, daemon=True)
    t.start()
    assert bereit.wait(10)
    try:
        yield
    finally:
        fertig.set()
        t.join(10)


def test_60_kill_weniger_als_ein_stueck():
    """Ein kleines Konto haelt nur ein halbes Stueck. Der Kill-Switch verkauft auch das. Danach steht keine Order mehr aus."""
    w = halten(bar=100.0); w.tick(); zu, fehler, _ = druecken(w)
    assert w.orders == [0.5, -0.5] and zu == [TK] and not fehler and not w.lose, (w.orders, zu, fehler)
    assert w.zustand["notverkauf"] == []
    MELDUNGEN.clear(); w.neustart(); w.tick(2)
    assert not meldung("Verkauf") and len(w.orders) == 2, "nach dem Neustart ist nichts mehr zu tun"
    print("OK 60: Kill-Switch verkauft auch weniger als ein Stueck")


def test_61_kill_neben_ungebuchtem_verkauf():
    """Der Bot hat gerade alles verkauft, nur das Journal liess sich noch nicht beschreiben. Der Kill-Switch verkauft nichts zum zweiten Mal
    und nennt den Titel als verkauft."""
    w = halten("tief"); w.eigene(4.0); w.b.pos[TK] = (9.0, 100.0)
    with journal_gesperrt():
        w.tick()
        assert w.orders == [5.0, -5.0] and w.journal == 5.0
        zu, fehler, _ = druecken(w)
    assert w.broker == 4.0 and w.b.nr == 2 and zu == [TK] and not fehler, (w.broker, zu, fehler)
    w.neustart(); w.tick(2)
    assert not w.lose and w.verkauft() == [(5.0, 100.0)] and w.broker == 4.0
    print("OK 61: verkauft, aber noch nicht gebucht -> der Kill-Switch verkauft nicht noch einmal")


def test_62_kill_nach_ungebuchtem_kauf():
    """Der Bot hat gerade gekauft, der Kauf steht aber noch nicht im Journal. Der Mensch hat selbst 4 Stueck desselben ETF gekauft und noch
    nicht eingetragen. Der Kill-Switch verkauft genau die Stuecke des Bots: beim ersten Kauf (auch bei einem kleinen Konto), wenn er
    schon welche hielt, und wenn der Kauf doch schon im Journal steht und der Bot erst danach haengen blieb. Nach dem Neustart kommt
    keine Order dazu."""
    for davor, bot, eingetragen in ((0.0, 1.66, False), (0.0, 0.16, False), (1.66, 5.0, False), (1.66, 5.0, True)):
        w = Welt(100.0 if bot < 1 else 1000.0)
        if davor:
            w.tick(); Boerse.lage = "hoch"; Uhr.stelle("2027-01-13 10:00")
        with journal_unlesbar(erst_nach="log_entry") if eingetragen else journal_gesperrt():
            w.tick()
        assert w.broker == bot and w.zustand["absicht"]["ausgefuehrt"] and w.journal == (bot if eingetragen else davor), (w.broker, w.journal)
        mensch(w, 4.0)
        with bot_haengt(w) if eingetragen else journal_gesperrt():
            _, _, dauer = druecken(w)
        assert round(w.broker, 6) == 4.0 and w.orders[-1] == -bot and dauer < 30, (davor, eingetragen, w.orders, dauer)
        nr = w.b.nr; w.neustart(); w.eigene(4.0); w.tick(3)
        assert w.b.nr == nr and round(w.broker, 6) == 4.0, (davor, eingetragen, w.orders)
        assert eingetragen or (not w.lose and round(sum(q for q, _ in w.verkauft()), 6) == bot), (davor, w.verkauft())
    print("OK 62: Kauf noch nicht im Journal -> der Kill-Switch verkauft ihn genau einmal mit")


def test_63_kill_wartet_nicht_endlos():
    """Der letzte Kauf ist nirgends zu finden: Der Kill-Switch sucht eine Weile und antwortet dann. Taucht der Kauf nach 20 Sekunden im
    Depot auf, verkauft er ihn noch."""
    w = Welt(); w.b.plan = ["unklar_weg"]; w.tick(); zu, fehler, dauer = druecken(w)
    assert not zu and dauer <= 60 and any("Der letzte Kauf (1.66 Stück) ist noch ungeklärt" in f for f in fehler), (dauer, fehler)
    w = Welt(); w.b.plan, w.b.depot_nach, w.b.historie_nach = ["unklar_da"], 80.0, 1e9; w.tick(); zu, fehler, dauer = druecken(w)
    assert w.orders == [1.66, -1.66], (w.orders, zu, fehler, dauer)
    print("OK 63: der Kill-Switch wartet auf einen verschollenen Kauf, aber hoechstens eine Minute")


def test_64_kill_verkauf_spaet_zu_sehen():
    """Der Verkauf des Kill-Switch steht erst nach 8 Sekunden im Depot und in der Historie: Er wartet darauf und meldet ihn als verkauft.
    Liegt die Order dagegen fest (Boerse zu), antwortet er zuegig, statt die ganze Zeit zu warten."""
    w = halten(); w.b.depot_nach = w.b.historie_nach = 8.0; zu, fehler, _ = druecken(w)
    assert w.orders == [5.0, -5.0] and zu == [TK] and not fehler, (zu, fehler)
    w = halten(); w.b.plan = ["wartet"]; zu, fehler, dauer = druecken(w)
    assert w.b.nr == 2 and not zu and dauer < 30 and any("5 Stück ist schon unterwegs" in f for f in fehler), (dauer, fehler)
    print("OK 64: der Kill-Switch wartet kurz auf die Ausfuehrung, aber nicht laenger als noetig")


def test_65_kill_depot_faellt_aus():
    """Der Mensch haelt 4 eigene Stuecke desselben ETF. Gleich nach dem Verkauf der 5 des Bots faellt die Abfrage des Depots aus, und die
    Historie nennt keinen Kurs. Verkauft wird trotzdem nur einmal, und als Kurs gilt der zuletzt bekannte."""
    w = halten(); w.b.pos[TK] = (9.0, 100.0); w.eigene(4.0); w.b.ohne_kurs = True; faellt_aus(w.b, "get_portfolio", mal=3)
    zu, fehler, _ = druecken(w)
    assert w.b.nr == 2 and w.broker == 4.0 and zu == [TK] and not fehler, (w.orders, zu, fehler)
    assert w.verkauft() == [(5.0, 100.0)], w.verkauft()
    print("OK 65: Depot nicht abrufbar -> der Kill-Switch verkauft laut Journal, aber nur einmal")


def test_66_kill_bei_voller_platte():
    """Die Platte ist voll, nur das Journal geht noch, und der Verkauf ist erst nach fuenf Sekunden zu sehen. Der Kill-Switch verkauft und
    bucht trotzdem genau einmal, ohne falsche Meldung. Die 4 Stuecke des Menschen bleiben, auch wenn er sie nicht eingetragen hat. Nur dann
    sagt er, dass sie noch da liegen."""
    for eigene in (4.0, 0.0):
        w = halten(); w.b.pos[TK] = (9.0, 100.0); w.eigene(eigene); w.b.depot_nach = w.b.historie_nach = 5.0
        with platte_voll():
            zu, fehler, _ = druecken(w)
            assert w.orders == [5.0, -5.0] and w.broker == 4.0 and zu == [TK] and not w.lose, (eigene, w.orders, zu, fehler)
            assert nur_vier_unbekannt(fehler, eigene) and not meldung("Journal nicht beschreibbar"), (eigene, fehler, MELDUNGEN)
    print("OK 66: volle Platte haelt den Kill-Switch nicht auf")


def test_67_absturz_im_kill_switch():
    """Der Verkauf des Kill-Switch ist raus, da stirbt das Programm. Nach dem Neustart bleibt der Bot aus, und seine Meldung nennt diesen
    Verkauf. Startet ihn jemand, bucht er ihn und verkauft nicht noch einmal, die 4 Stuecke des Menschen bleiben."""
    w = halten(); w.b.pos[TK] = (9.0, 100.0); w.eigene(4.0); w.b.plan = ["absturz"]
    stirbt(w, w.e.kill)
    assert len(w.zustand["notverkauf"]) == 1, "die Notiz liegt schon vor dem Senden auf der Platte"
    Boerse.lage = "tief"; w.neustart(); w.e.start(auto=True)
    assert not w.e.is_running() and meldung(f"war noch unterwegs: {TK}: ETF-Order"), MELDUNGEN
    w.tick(4)
    assert w.b.nr == 2 and w.broker == 4.0 and not w.lose and w.verkauft() == [(5.0, 100.0)], (w.orders, w.verkauft())
    print("OK 67: Absturz direkt nach dem Notverkauf -> spaeter gebucht, nicht wiederholt")


def test_68_kill_kurs_und_menge():
    """Nennt die Historie keinen Kurs, steht im Journal der Kurs von Trading 212 im Moment des Verkaufs, nicht der von heute frueh. Nimmt
    der Broker nur eine Nachkommastelle an, zaehlt, was wirklich verkauft wurde, und der Rest wird genannt."""
    w = halten(); w.tick(); Boerse.kurs = 97.0; w.b.ohne_kurs = True; zu, fehler, _ = druecken(w)
    assert w.verkauft() == [(5.0, 97.0)] and zu == [TK], (w.verkauft(), fehler)
    w = Welt(); w.tick(); w.b.erlaubt = 1; zu, fehler, _ = druecken(w)
    assert w.verkauft() == [(1.6, 100.0)] and w.journal == 0.06 and round(w.broker, 6) == 0.06, (w.verkauft(), w.journal)
    assert not zu and len(fehler) == 1 and "0.06 Stück sind NICHT verkauft" in fehler[0], (zu, fehler)
    w = Welt(); w.tick(); w.b.erlaubt, w.b.plan = 1, ["wartet"]; zu, fehler, _ = druecken(w)
    assert not zu and any("Verkauf von 1.6 Stück ist schon unterwegs" in f for f in fehler), fehler
    print("OK 68: Kurs und Menge des Notverkaufs stimmen im Journal")


def test_69_kill_unerwarteter_fehler():
    """Beim Senden passiert etwas Unerwartetes, der Verkauf ist aber raus und nach fuenf Sekunden auch zu sehen. Der Kill-Switch nimmt das
    an und sendet keinen zweiten: Die 4 Stuecke des Menschen bleiben, auch wenn er sie nicht eingetragen hat."""
    for eigene in (4.0, 0.0):
        w = halten(); w.b.pos[TK] = (9.0, 100.0); w.eigene(eigene); w.b.depot_nach = w.b.historie_nach = 5.0

        def senden(*a, _echt=w.b.place_market_order):
            _echt(*a)
            raise ValueError("Antwort nicht zu verstehen")
        w.b.place_market_order = senden; zu, fehler, _ = druecken(w)
        assert w.b.nr == 2 and w.broker == 4.0 and zu == [TK] and nur_vier_unbekannt(fehler, eigene) and not w.lose, (eigene, w.orders, zu, fehler)
    print("OK 69: unerwarteter Fehler beim Notverkauf -> gilt als gesendet, kein zweiter")


def test_70_kill_ohne_journal_und_abgelehnt():
    """Nach einem Neustart ist das Journal unlesbar, einen Kurs kennt der Bot nicht, und Trading 212 lehnt den Verkauf ab. Der Mensch
    erfaehrt, dass sein halbes Stueck noch da ist, samt Grund."""
    w = halten(bar=100.0); w.neustart(); w.b.plan = ["abgelehnt"] * 9
    with journal_unlesbar():
        zu, fehler, _ = druecken(w)
    assert not zu and any(f"{TK}: 0.5 Stück sind NICHT verkauft (400 abgelehnt)" in f for f in fehler), (zu, fehler)
    print("OK 70: Notverkauf abgelehnt, Kurs unbekannt -> der Mensch erfaehrt es")


def test_71_kill_laesst_reste_liegen():
    """Hinter der letzten erlaubten Nachkommastelle bleibt ein Rest fuer 30 Cent. Trading 212 nimmt dafuer keine Order an, also ist er keine
    Meldung wert. Er bleibt im Journal stehen, solange er im Depot liegt."""
    w = halten(); w.e.journal.update_quantity(w.lose[0]["id"], 5.003, 100.0); w.b.pos[TK] = (5.003, 100.0); zu, fehler, _ = druecken(w)
    assert w.orders == [5.0, -5.0] and zu == [TK] and not fehler, (w.orders, zu, fehler)
    assert w.journal == 0.003 and round(w.broker, 6) == 0.003, (w.journal, w.broker)
    print("OK 71: ein Rest unter 1 Euro ist kein Fehler")


def test_72_kill_ohne_brauchbaren_bestand():
    """Das Journal ist unlesbar, und auch die gemerkte Stueckzahl ist unbrauchbar. Dann verkauft der Bot nichts auf Verdacht: Im Depot
    koennten Stuecke des Menschen liegen."""
    w = halten(); st = w.zustand
    for gemerkt in ({TK: "viele"}, {TK: None}, "kaputt", None):
        (w.ordner / "etf_modus.json").write_text(json.dumps({**st, "bestand": gemerkt}), encoding="utf-8"); w.neustart()
        with journal_unlesbar():
            _, fehler, _ = druecken(w)
        assert w.b.nr == 1 and w.broker == 5.0 and any("in der App" in f for f in fehler), (gemerkt, w.orders, fehler)
    print("OK 72: ohne verlaesslichen Bestand verkauft der Kill-Switch nichts")


def test_73_kill_waehrend_der_bot_haengt():
    """Der Bot-Thread haengt noch in einer Anfrage und gibt die Order-Sperre nicht frei. Der Kill-Switch wartet nicht auf ihn, sondern
    verkauft und antwortet sofort."""
    w = halten()
    with bot_haengt(w):
        _, fehler, dauer = druecken(w)
    assert w.orders == [5.0, -5.0] and dauer < 10 and any("läuft noch" in f for f in fehler), (w.orders, dauer, fehler)
    print("OK 73: haengt der Bot, verkauft der Kill-Switch trotzdem sofort")


def test_74_kill_mit_zwei_etfs():
    """Zwei ETFs: Beim ersten bleibt der Verkauf liegen, der zweite ist verkauft. Jede Meldung steht beim richtigen Titel. Bleiben beide
    liegen und werden spaeter ausgefuehrt, bucht der Bot nach dem Neustart beide."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.4, ETF2: 0.3}; w.tick(4); senden = w.b.place_market_order

        def nur_einer_wartet(t, q):
            w.b.plan = ["wartet"] if t == TK2 else []
            return senden(t, q)
        w.b.place_market_order = nur_einer_wartet; zu, fehler, _ = druecken(w)
        assert zu == [TK] and len(fehler) == 1 and fehler[0].startswith(f"{TK2}: Verkauf von 3 Stück ist schon unterwegs"), (zu, fehler)
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.4, ETF2: 0.3}; w.tick(4); w.b.plan = ["wartet", "wartet"]; zu, fehler, _ = druecken(w)
        assert not zu and len(fehler) == 2 and w.b.nr == 4, (zu, fehler)
        w.b.ausfuehren(); Zwei.soll = {ETF: 0.0, ETF2: 0.0}; w.neustart(); w.tick(4)
        assert not w.lose and sorted(w.verkauft()) == [(3.0, 100.0), (4.0, 100.0)] and w.b.nr == 4, (w.verkauft(), w.b.nr)
    with zwei_etfs() as w:                             # die Order-Historie faellt aus: Dann zeigt das Depot etwas spaeter, dass beide weg sind
        Zwei.soll = {ETF: 0.4, ETF2: 0.3}; w.tick(4); w.b.historie_weg, w.b.depot_nach = True, 2.0; zu, fehler, _ = druecken(w)
        assert zu == [TK2, TK] and not fehler and not w.lose, (zu, fehler)
    print("OK 74: Kill-Switch mit zwei ETFs, jeder fuer sich")


def test_75_kill_neben_unklarem_kauf():
    """Der Bot haelt 1,66 Stueck, ein weiterer Kauf ist unklar. Der Kill-Switch verkauft die 1,66, dabei geht auch noch die Antwort
    verloren. Der Verkauf klaert nicht den Kauf: Dessen Sperre bleibt, und der Mensch soll nachsehen. Das steht genau einmal im Bericht,
    auch wenn es sonst nichts zu verkaufen gab."""
    w = aufstocken(); w.b.plan = ["unklar_weg", "unklar_da"]; w.tick()
    zu, fehler, _ = druecken(w)
    assert w.orders == [1.66, -1.66] and w.sperre.exists() and any("Der letzte Kauf (3.34 Stück) ist noch ungeklärt" in f for f in fehler), fehler
    w = Welt(); w.b.plan = ["unklar_weg"]; w.tick(); zu, fehler, _ = druecken(w)
    assert zu == [] and len(fehler) == 1 and "Der letzte Kauf (1.66 Stück) ist noch ungeklärt" in fehler[0], fehler
    print("OK 75: ein Notverkauf hebt die Sperre eines unklaren Kaufs nicht auf")


def test_76_kill_neben_wartendem_teilverkauf():
    """Ein Teilverkauf wartet bei Trading 212, der Kill-Switch verkauft den Rest. Dann werden beide ausgefuehrt, in der Historie steht aber
    erst der Teilverkauf. Das Depot ist leer, also sind beide verkauft."""
    w = halten("mitte"); w.b.plan = ["wartet", "wartet"]; w.tick(); zu, fehler, _ = druecken(w)
    assert not zu and [z["order"]["quantity"] for z in w.b.offen] == [-3.33, -1.67], w.b.offen
    w.b.ausfuehren(); w.b.historie[-1]["sichtbar_ab"] = 1e12; Boerse.lage = "tief"; w.neustart(); w.tick(9)
    assert not w.lose and sorted(w.verkauft()) == [(1.67, 100.0), (3.33, 100.0)] and w.b.nr == 3, (w.verkauft(), w.zustand)
    print("OK 76: Teilverkauf und Notverkauf laufen zugleich -> beide genau einmal gebucht")


# ================================================================ Nach dem Start: Kennt der Bot alle seine Verkaeufe?
def vergessen(w, *plan):
    """Der Kill-Switch verkauft bei voller Platte, gleich danach endet das Programm: Der Verkauf steht weder im Journal noch in der
    Zustandsdatei. Eine Stunde spaeter ist wieder Platz, und der Bot startet neu. plan: was mit den Orders passiert, siehe FakeBroker."""
    w.b.plan = list(plan)
    with platte_voll(), journal_gesperrt("log_exit"):
        w.e.kill()
    w.b.plan = []; Uhr.weiter(3600); MELDUNGEN.clear(); w.neustart()


def mit_eigenen(w):
    """Der Mensch haelt 4 eigene Stuecke desselben ETF und hat sie eingetragen."""
    w.b.pos[TK] = (w.broker + 4.0, 100.0); w.eigene(4.0)
    return w


def liste_zeigt(w, *weg, **anders):
    """In der Liste der offenen Orders fehlen diese Felder, andere haben einen anderen Wert. Dazu stehen dort Eintraege, die niemand lesen
    kann."""
    echt = type(w.b).get_open_orders
    w.b.get_open_orders = lambda: ["kaputt", None, *({k: v for k, v in {**o, **anders}.items() if k not in weg} for o in echt(w.b))]


def test_77_notverkauf_vergessen():
    """Der Bot hat seinen Notverkauf vergessen (Platte voll, Programm beendet). In der Order-Historie findet er ihn wieder und traegt ihn
    genau einmal nach. Er verkauft nichts zum zweiten Mal, die 4 Stuecke des Menschen bleiben. Auch wenn er inzwischen in einem anderen
    Modus laeuft, und auch bei einem kleinen Konto mit nur einem halben Stueck."""
    for modus, stueck in (("etf", 5.0), ("swing", 5.0), ("etf", 0.5)):
        w = mit_eigenen(halten(bar=stueck * 200)); Boerse.kurs = 98.0; vergessen(w); Boerse.lage, w.s["strategy_mode"] = "tief", modus
        assert w.journal == stueck and w.broker == 4.0
        w.tick(4)
        assert w.b.nr == 2 and w.broker == 4.0 and w.verkauft() == [(stueck, 98.0)], (modus, w.orders, w.verkauft())
        titel = [t for t, _ in MELDUNGEN if TK in t]
        assert titel == [f"Trading212-Bot: ETF-Modus: Verkauf von {TK} nachgetragen", f"Trading212-Bot: Verkauf {TK}"], MELDUNGEN
        assert meldung(f"ein Verkauf des Bots über {stueck:g} Stück") and w.e.journal.get_trades(1)[0]["exit_reason"] == em.NOTVERKAUF
        MELDUNGEN.clear(); w.neustart(); w.tick(3)
        assert not meldung(TK) and w.b.nr == 2, "nach dem naechsten Neustart ist nichts mehr nachzutragen"
    print("OK 77: vergessener Notverkauf wird gefunden und einmal nachgetragen")


def test_78_vergessener_notverkauf_wartet_noch():
    """Dasselbe nach Boersenschluss: Der Verkauf liegt noch als offene Order da. Der Bot wartet auf ihn, sendet keinen zweiten und bucht ihn
    nach der Ausfuehrung. Er erkennt ihn auch, wenn die Liste Verkaeufe ohne Minuszeichen zeigt oder Angaben darin fehlen."""
    for bar, weg, anders in ((1000.0, (), {}), (1000.0, (), {"quantity": 5.0}), (100.0, ("side", "type"), {})):
        w = halten(bar=bar); q = bar / 200; mit_eigenen(w); vergessen(w, "wartet"); liste_zeigt(w, *weg, **anders); Boerse.lage = "tief"; w.tick(5)
        assert w.b.nr == 2 and w.journal == q and meldung(f"über {q:g} Stück") and meldung("wartet noch"), (weg, anders, w.b.nr, MELDUNGEN)
        w.b.ausfuehren(); w.tick(3)
        assert w.b.nr == 2 and w.broker == 4.0 and w.verkauft() == [(q, 100.0)], (weg, anders, w.verkauft())
    print("OK 78: vergessener Notverkauf, der noch wartet -> kein zweiter, spaeter gebucht")


def test_79_herkunft_der_offenen_order_fehlt():
    """In der Liste der offenen Orders steht ein Verkauf, aber nicht, wer ihn gesendet hat. Der Bot raet nicht und handelt so lange nicht.
    Nach der Ausfuehrung steht die Herkunft in der Historie: Seinen eigenen traegt er als Notverkauf nach, den des Menschen als Verkauf
    von Hand."""
    for vom_bot in (True, False):
        w = halten()
        if vom_bot:
            vergessen(w, "wartet")
        else:
            w.b.offen.append(w.b._zeile("hand1", TK, -5.0, "NEW")); w.neustart()
        liste_zeigt(w, "initiatedFrom"); Boerse.lage, nr = "tief", w.b.nr; w.tick(5)
        assert w.b.nr == nr and w.journal == 5.0 and not MELDUNGEN, (vom_bot, w.orders, MELDUNGEN)
        w.am("2027-01-13 17:01")
        assert meldung("heute nicht gehandelt") and meldung("nennt ihre Herkunft nicht"), MELDUNGEN
        w.b.ausfuehren(); w.tick(5)
        assert w.b.nr == nr and w.verkauft() == [(5.0, 100.0)], (w.orders, w.verkauft())
        assert meldung("nachgetragen") == vom_bot and meldung("von Hand verkauft") != vom_bot, MELDUNGEN
    print("OK 79: Herkunft einer offenen Order unbekannt -> warten, bis sie in der Historie steht")


def test_80_fremde_orders_sind_nicht_vergessen():
    """Beim Start liegen Orders bei Trading 212, die der Bot nicht kennt: ein Verkauf aus der App, ein Limit-Auftrag eines anderen
    Programms, ein Verkauf eines anderen Titels. Keine davon ist sein vergessener Verkauf, er handelt normal weiter. Ebenso ein wartender
    Kauf, auch wenn die Liste nur seinen Betrag nennt und keine Stueckzahl."""
    for nr, tk, menge, art in (("hand1", TK, -4.0, "MARKET"), ("900", TK, -4.0, "LIMIT"), ("901", "AAPL_US_EQ", -4.0, "MARKET"),
                               ("902", TK, 0.5, "MARKET"), ("903", TK, None, "MARKET")):
        w = mit_eigenen(halten("tief")); w.b.offen.append(w.b._zeile(nr, tk, menge or 1.0, "NEW")); order = w.b.offen[0]["order"]; order["type"] = art
        if menge is None:
            order["value"] = order.pop("quantity") * 100.0
        w.neustart(); w.tick(3)
        assert w.orders == [5.0, -5.0] and not w.lose and not meldung("nachgetragen"), (nr, art, w.orders, MELDUNGEN)
    w = halten("hoch"); w.b.mensch(TK, -2.0); w.neustart(); w.tick(5)                # in der App verkauft, waehrend der Bot aus war
    assert w.verkauft() == [(2.0, 100.0)] and meldung("2 Stück außerhalb des Bots verkauft") and not meldung("nachgetragen"), MELDUNGEN
    print("OK 80: fremde Orders haelt der Bot nicht fuer seinen vergessenen Verkauf")


def test_81_historie_nach_dem_neustart_nicht_abrufbar():
    """Nach dem Neustart zeigt Trading 212 die Order-Historie nicht. Ob ein Verkauf vergessen ist, weiss der Bot dann nicht, also handelt er
    nicht, und abends steht das in der Meldung. Hat er einmal nachgesehen, haelt ihn ein Ausfall nicht mehr auf."""
    w = halten("tief"); w.neustart(); w.b.historie_weg = True; w.tick(3); w.am("2027-01-13 17:01")
    assert w.orders == [5.0] and meldung("Grund: Die Order-Historie ist nicht abrufbar"), (w.orders, MELDUNGEN)
    w.b.historie_weg = False; w.am("2027-01-14 10:00", 2)
    assert w.orders == [5.0, -5.0]
    w = halten("hoch"); w.neustart(); w.tick(); w.b.historie_weg = True; Boerse.lage = "tief"; w.am("2027-01-14 10:00", 2)
    assert w.orders == [5.0, -5.0], w.orders
    print("OK 81: ohne Order-Historie wird nach einem Neustart nicht gehandelt")


def test_82_noch_einmal_gedrueckt():
    """Nach dem Neustart drueckt der Mensch sicherheitshalber noch einmal auf den Kill-Switch, und die Platte ist immer noch voll. Es geht
    kein zweiter Verkauf raus, seine 4 Stuecke bleiben. Das gilt auch, wenn der erste noch auf die Boerse wartet. Hatte der erste nur die
    Haelfte geschafft, geht der Rest raus. Im Journal steht bei beiden Haelften der Kill-Switch als Grund, kein Verkauf von Hand."""
    for plan in ((), ("wartet",)):
        w = mit_eigenen(halten()); vergessen(w, *plan)
        with platte_voll(), journal_gesperrt("log_exit"):
            zu, fehler, _ = druecken(w)
        assert w.b.nr == 2 and w.broker == (9.0 if plan else 4.0), (plan, w.orders)
        assert (not zu and any("schon unterwegs" in f for f in fehler)) if plan else zu == [TK], (plan, zu, fehler)
    w = halten(); vergessen(w, "teil", *["abgelehnt"] * 9)
    with platte_voll():
        zu, fehler, _ = druecken(w)
    gruende = [t["exit_reason"] for t in w.e.journal.get_trades(5) if t["exit_time"]]
    assert w.orders == [5.0, -2.5, -2.5] and zu == [TK] and not fehler and gruende == [em.NOTVERKAUF] * 2, (w.orders, zu, fehler, gruende)
    print("OK 82: zweimal Kill-Switch bei voller Platte -> ein Verkauf")


def test_83_nur_der_vergessene_wird_nachgetragen():
    """In der Historie stehen zwei Verkaeufe, deren Nummern der Bot nicht kennt. Der erste ist laengst gebucht: Damals ging die Antwort
    verloren, die Historie zeigte ihn auch am naechsten Tag noch nicht, also hat das Depot entschieden. Der zweite ist ein halb ausgefuehrter
    Notverkauf, den er vergessen hat, und auch die Zustandsdatei ist weg. Nachgetragen wird nur der zweite. Auch auf einem kleinen Konto mit
    weniger als einem Stueck wird ein gebuchter Verkauf nicht noch einmal gebucht."""
    def spaet_in_der_historie(w):
        w.b.plan, w.b.historie_nach = ["ok", "unklar_da"][-len(w.b.pos):], 1e9; w.am("2027-01-13 10:00", 4); morgen(w)
        for zeile in w.b.historie:
            zeile["sichtbar_ab"] = 0.0
        w.b.historie_nach = 0.0
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.5, ETF2: 0.3}; w.tick(4); Zwei.soll = {ETF: 0.35, ETF2: 0.0}; spaet_in_der_historie(w)
        assert [(o["ticker"], round(o["stueck"], 6)) for o in w.b.orders[2:]] == [(TK2, -3.0), (TK, -1.5)] and w.journal == 3.5, w.b.orders
        vergessen(w, "teil", *["abgelehnt"] * 9); (w.ordner / "etf_modus.json").unlink(); w.neustart()
        assert w.journal == 3.5 and w.broker == 1.75
        Zwei.soll = {ETF: 0.175, ETF2: 0.0}; w.tick(5)
        assert w.journal == 1.75 and sorted(w.verkauft()) == [(1.5, 100.0), (1.75, 100.0), (3.0, 100.0)], w.verkauft()
    w = halten("mitte", bar=100.0); spaet_in_der_historie(w); (w.ordner / "etf_modus.json").unlink(); w.neustart(); w.tick(3); w.gleich()
    assert w.journal == 0.17 and w.verkauft() == [(0.33, 100.0)] and not meldung("nachgetragen"), (w.verkauft(), MELDUNGEN)
    print("OK 83: ein laengst gebuchter Verkauf ohne Nummer wird nicht noch einmal gebucht")


def test_84_fruehere_verkaeufe_verdecken_nichts():
    """Der Bot hat einen Notverkauf vergessen. Davor hatte er schon einmal alles verkauft und neu gekauft, oder der Mensch hatte von Hand
    verkauft. Das aendert nichts: Der vergessene wird gefunden."""
    w = halten("tief"); w.tick(); Boerse.lage = "hoch"; w.am("2027-01-14 10:00"); mit_eigenen(w); vergessen(w); Boerse.lage = "tief"; w.tick(4)
    assert w.verkauft() == [(5.0, 100.0), (5.0, 100.0)] and w.broker == 4.0 and w.b.nr == 4, (w.verkauft(), w.orders)
    w = halten(); w.b.mensch(TK, -2.0); w.tick(4)
    assert w.journal == 3.0
    vergessen(w); w.tick(4)
    assert sorted(w.verkauft()) == [(2.0, 100.0), (3.0, 100.0)] and meldung("ein Verkauf des Bots über 3 Stück"), (w.verkauft(), MELDUNGEN)
    print("OK 84: fruehere Verkaeufe verdecken den vergessenen nicht")


def test_85_vom_menschen_schon_bestaetigt():
    """Der vergessene Verkauf stand lange nicht in der Historie, der Bot hat gefragt, und der Mensch hat den Bestand im Depot bestaetigt.
    Taucht der Verkauf spaeter doch auf, zaehlt er nicht noch einmal, auch nicht nach einem Neustart. Und er gilt nie als Verkauf von
    Hand."""
    w = halten(); w.b.historie_nach = 1e9; vergessen(w, "teil", *["abgelehnt"] * 9); w.tick(5)
    for zeile in w.b.historie:
        zeile["sichtbar_ab"] = 0.0
    w.b.historie_nach = 0.0; w.tick(8)
    assert w.journal == 5.0 and w.broker == 2.5 and w.sperre.exists() and meldung("Bestand unklar") and not meldung("außerhalb des Bots"), MELDUNGEN
    w.sperre.unlink(); w.tick(3)
    assert w.verkauft() == [(2.5, 100.0)] and meldung("2.5 Stück sind aus dem Journal ausgetragen")
    w.neustart(); w.tick(5); w.gleich()
    assert w.verkauft() == [(2.5, 100.0)] and not meldung("nachgetragen"), (w.verkauft(), MELDUNGEN)
    print("OK 85: was der Mensch bestaetigt hat, wird nicht noch einmal ausgetragen")


def test_86_zwei_etfs_einer_bestaetigt():
    """Zwei ETFs: Den ersten hat der Mensch verkauft, und der Bot fragt danach. Dann verkauft der Kill-Switch den zweiten, und der Bot
    vergisst es. Der Mensch bestaetigt den Bestand im ersten, waehrend die Historie nicht abrufbar ist. Sobald sie wieder da ist, traegt
    der Bot auch seinen Notverkauf nach."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.4, ETF2: 0.3}; w.tick(4)
        w.b.hand_sichtbar = False; w.b.mensch(TK2, -3.0); w.tick(10)
        assert w.zustand["frage"] == TK2 and len(w.lose) == 2
        vergessen(w); w.b.historie_weg = True; w.sperre.unlink(); w.tick(3)
        assert w.verkauft() == [(3.0, 100.0)] and {t["ticker"] for t in w.lose} == {TK}, (w.verkauft(), MELDUNGEN)
        w.b.historie_weg = False; Zwei.soll = {ETF: 0.0, ETF2: 0.0}; w.tick(3)
        letzter = w.e.journal.get_trades(1)[0]
        assert not w.lose and len(w.orders) == 4 and (letzter["ticker"], letzter["exit_reason"]) == (TK, em.NOTVERKAUF), (w.orders, dict(letzter))
    print("OK 86: die Antwort zum einen ETF verdeckt nicht den vergessenen Verkauf im anderen")


def test_87_mehrere_vergessene():
    """Der Notverkauf ging in zwei Haelften raus, oder es waren zwei ETFs. Der Bot findet alle, ordnet sie dem richtigen Titel zu und bucht
    jeden einmal."""
    w = halten(); vergessen(w, "teil"); Boerse.lage = "tief"; w.tick(5)
    assert w.verkauft() == [(2.5, 100.0), (2.5, 100.0)] and not w.lose and w.b.nr == 3, (w.verkauft(), w.orders)
    assert sum("nachgetragen" in t for t, _ in MELDUNGEN) == 2, MELDUNGEN
    for plan in ((), ("wartet", "wartet")):
        with zwei_etfs() as w:
            Zwei.soll = {ETF: 0.4, ETF2: 0.3}; w.tick(4); vergessen(w, *plan); Zwei.soll = {ETF: 0.0, ETF2: 0.0}; w.tick(2)
            texte = [f"{titel} {text}" for titel, text in MELDUNGEN if "nachgetragen" in titel]
            assert len(texte) == 2 and f"{TK2} nachgetragen" in texte[0] and "über 3 Stück" in texte[0] and "über 4 Stück" in texte[1], (plan, texte)
            w.b.ausfuehren(); w.tick(3)
            assert not w.lose and w.b.nr == 4 and sorted(w.verkauft()) == [(3.0, 100.0), (4.0, 100.0)], (plan, w.verkauft(), w.b.nr)
    print("OK 87: mehrere vergessene Verkaeufe -> jeder einmal, beim richtigen Titel")


def test_88_zustandsdatei_verloren_waehrend_ein_verkauf_wartet():
    """Ein Teilverkauf wartet bei Trading 212, da geht die Zustandsdatei verloren, und der Bot startet neu. Er wird genau dann ausgefuehrt,
    waehrend der Bot nach ihm sucht, und steht deshalb unter den offenen Orders und in der Historie. Er zaehlt trotzdem nur einmal."""
    w = halten("mitte"); w.b.plan = ["wartet"]; w.tick(); (w.ordner / "etf_modus.json").unlink(); w.neustart(); echt = w.b.get_order_history

    def historie(*a, **k):
        w.b.ausfuehren()
        return echt(*a, **k)
    w.b.get_order_history = historie; w.tick(4); w.gleich()
    assert w.b.nr == 2 and w.verkauft() == [(3.33, 100.0)] and w.journal == 1.67, (w.b.nr, w.verkauft(), w.journal)
    print("OK 88: Zustandsdatei verloren -> der wartende Verkauf wird gefunden und zaehlt einmal")


def test_89_kill_waehrend_der_suche():
    """Der Bot sucht nach dem Start gerade in der Historie, da drueckt der Mensch auf den Kill-Switch, und der verkauft. Diesen Verkauf hat
    der Bot nicht vergessen, er wird nicht doppelt nachgetragen."""
    w = halten("mitte"); w.neustart(); w.e._KILL_WARTEZEIT_S = 0.05; echt, gedrueckt = w.b.get_order_history, []

    def historie(*a, **k):
        if not gedrueckt:
            gedrueckt.append(threading.Thread(target=w.e.kill)); gedrueckt[0].start(); gedrueckt[0].join(20)
        return echt(*a, **k)
    w.b.get_order_history = historie; w.tick()
    assert w.orders == [5.0, -5.0] and len(w.zustand["notverkauf"]) == 1 and not meldung("nachgetragen"), (w.orders, MELDUNGEN)
    Boerse.lage = "tief"; w.neustart(); w.tick(3)
    assert w.verkauft() == [(5.0, 100.0)] and w.b.nr == 2
    print("OK 89: Kill-Switch waehrend der Suche -> sein Verkauf gilt nicht als vergessen")


def test_90_trockenlauf_sucht_nicht():
    """Ein zweiter Rechner laeuft im Trockenlauf am selben Konto. Die echten Verkaeufe dort sind nicht seine, sein Papier-Bestand bleibt."""
    w = Welt(dry_run=True); Boerse.lage = "hoch"; w.tick()
    w.b.historie.append(w.b._zeile("900", TK, -5.0, "FILLED", -5.0, 100.0)); w.neustart(); w.tick(3)
    assert w.journal == 5.0 and not w.verkauft() and not meldung("nachgetragen"), MELDUNGEN
    print("OK 90: der Trockenlauf traegt keine echten Verkaeufe nach")


# ================================================================ Mehr oder weniger da als gedacht
def test_91_unbekannte_stuecke():
    """Im Depot liegt mehr vom ETF, als Journal und eigene Bestaende erklaeren. Bis 1 Euro ist das ein Rest, und der Bot kauft weiter.
    Darueber kauft er nichts und fragt, auch wenn Trading 212 gerade keinen Kurs nennt."""
    for mehr, kurs, kauft in ((0.005, 100.0, True), (0.015, 100.0, False), (0.5, 0.0, False)):
        w = Welt(); w.tick(); w.b.pos[TK] = (1.66 + mehr, 100.0); Boerse.lage = "hoch"
        depot_nennt(w, current_price=kurs); w.am("2027-01-13 10:00", 3)
        assert (len(w.orders) == 2) == kauft and w.sperre.exists() != kauft, (mehr, kurs, w.orders)
        assert meldung("unbekannte Stücke") != kauft, (mehr, kurs, MELDUNGEN)
    print("OK 91: unbekannte Stuecke ab 1 Euro -> keine Kaeufe, eine Frage")


def test_92_freigabe_zum_richtigen_etf():
    """Der Bot hat nach dem einen ETF gefragt, dann verkauft der Mensch Stuecke des anderen. Er loescht die Sperrdatei, und der erste
    Bestand stimmt wieder. Jetzt gilt die Sperre zum zweiten: Sie verschwindet nicht mit der erledigten Frage. Die Meldung sagt, wie man
    sie aufhebt."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.4, ETF2: 0.4}; w.tick(4); weg = w.b.pos.pop(TK); w.tick(10)
        assert w.zustand["frage"] == TK and w.sperre.exists()
        w.b.mensch(TK2, -1.0); w.tick(2); w.sperre.unlink(); w.b.pos[TK] = weg; w.tick()
        assert w.zustand["frage"] is None and json.loads(w.sperre.read_text(encoding="utf-8"))["ticker"] == TK2, MELDUNGEN
        assert meldung(f"In {TK2} wurden 1 Stück außerhalb des Bots verkauft. Der Bot kauft erst nach Freigabe wieder. "
                       "Freigabe: data/order_unklar.json löschen")
    print("OK 92: eine erledigte Frage hebt nicht die Sperre zum anderen ETF auf")


def test_93_kurs_beim_austragen():
    """Der ETF steht inzwischen bei 110 Euro. Traegt der Bot nach der Antwort des Menschen 2 fehlende Stuecke aus, steht im Journal dieser
    Kurs, nicht der vom Kauf."""
    w = halten(); Boerse.kurs = 110.0; w.tick(); w.b.hand_sichtbar = False; w.b.mensch(TK, -2.0); w.tick(10); w.sperre.unlink(); w.tick(3)
    assert w.verkauft() == [(2.0, 110.0)], w.verkauft()
    print("OK 93: ausgetragen wird zum letzten bekannten Kurs")


# ================================================================ Eine Order ist nirgends zu finden: Was sagt das Depot?
def mensch(w, menge):
    """Ein Mensch kauft (oder verkauft) in der App. Das Geld dafuer zahlt er vorher ein (oder hebt es danach ab), der Bot plant also nicht
    anders."""
    w.b.bar += menge * Boerse.kurs; w.b.mensch(TK, menge)


def vom_bot(w):
    """So viele Stueck gehoeren wirklich dem Bot: alles, was seine Orders gekauft haben, ohne das, was sie verkauft haben."""
    return round(sum(o["stueck"] for o in w.b.orders if not o["id"].startswith("hand")), 6)


def verschollen(w, plan, davor=(), danach=(), eigene=0.0, berichtigt=None, spaet=0.0, uhr=0, sichtbar=True, luecke=10, herkunft=True):
    """Gegen 10 Uhr sendet der Bot eine Order, und in der Order-Historie ist sie nie zu sehen. plan: siehe FakeBroker. Danach startet er
    neu. davor, danach: Orders eines Menschen kurz vorher (luecke: so viele Sekunden) und fuenf Minuten spaeter. sichtbar: Die stehen in
    der Historie. herkunft: ... und nennen ihre Herkunft. eigene: so viele Stueck hat er als seine eingetragen. berichtigt: ... und nach
    seinen Orders so viele. spaet: so viele Sekunden spaeter zeigt das Depot die Orders davor. uhr: so viele Sekunden geht die Uhr von
    Trading 212 vor."""
    w.eigene(eigene); w.b.uhr, w.b.depot_nach, w.b.hand_sichtbar, w.b.herkunft = uhr, spaet, sichtbar, herkunft; Uhr.weiter(-60)
    for menge in davor:
        mensch(w, menge); Uhr.weiter(luecke)
    w.b.depot_nach, w.b.historie_nach, w.b.plan = 0.0, 1e12, [plan]
    try:
        w.tick()
    except Absturz:
        pass
    w.b.historie_nach = 0.0; w.neustart(); w.e._pause_event.set(); Uhr.weiter(240)          # auf Pause: Er klaert, kauft aber nichts Neues
    for menge in danach:
        mensch(w, menge)
    if berichtigt is not None:
        w.eigene(berichtigt)
    return w


def test_95_verschollener_kauf_und_ein_mensch():
    """Beim Kauf stuerzt das Programm ab, und in der Order-Historie steht der Kauf nie. Im selben ETF handelt auch ein Mensch. Der Bot
    rechnet dessen Orders heraus und weiss am naechsten Tag, ob sein Kauf ausgefuehrt wurde. Egal ist, ob das Depot die Orders des
    Menschen vorher schon zeigte, ob die Uhren gleich gehen, ob die Orders ihre Herkunft nennen, und ob die Historie seine zeigt, solange
    er seine Stueckzahl berichtigt."""
    faelle = (dict(danach=(3.0,)), dict(danach=(0.5,)), dict(danach=(3.0, -1.0)), dict(davor=(3.0,), spaet=60.0),
              dict(davor=(3.0,), eigene=3.0, danach=(2.0,)), dict(davor=(3.0,), eigene=3.0, danach=(-0.5,)),
              dict(davor=(3.0,), eigene=3.0, danach=(2.0,), uhr=90),
              dict(davor=(3.0, 2.0), eigene=5.0, danach=(2.5,)), dict(danach=(3.0,), berichtigt=3.0, sichtbar=False),
              dict(danach=(3.0,), herkunft=False))
    for fall in faelle:
        for kam_an in (True, False):
            w = verschollen(Welt(), "absturz" if kam_an else "absturz_davor", **fall); w.tick(14)
            assert w.zustand["absicht"] and not w.lose, "am selben Tag entscheidet der Bot nichts"
            morgen(w)
            assert w.zustand["absicht"] is None, (fall, kam_an, w.zustand["absicht"])
            assert w.journal == vom_bot(w) == (1.66 if kam_an else 0.0), (fall, kam_an, w.journal)
    w = verschollen(Welt(), "absturz", danach=(1.66,)); morgen(w, 12)                      # der Mensch kauft zufaellig genauso viel
    assert w.journal == 1.66 and w.broker == 3.32
    print("OK 95: verschollener Kauf neben Orders eines Menschen -> der Bot bucht genau seine Stuecke")


def test_96_verschollener_verkauf_und_ein_mensch():
    """Dasselbe beim Verkauf: Der Bot will 3,33 seiner 5 Stueck verkaufen, die Antwort geht verloren. Der Mensch haelt 4 eigene und handelt
    auch. Kam der Verkauf an, wird er gebucht. Kam er nie an, bleibt alles im Journal, bis der Bot ihn wiederholt."""
    faelle = (dict(danach=(-1.0,)), dict(danach=(3.33,)), dict(danach=(-0.5, 2.0)), dict(davor=(-1.0,), spaet=60.0),
              dict(davor=(-1.0,), eigene=3.0, danach=(-0.5,)), dict(davor=(2.0,), eigene=6.0, danach=(-0.5,)),
              dict(danach=(-1.0,), berichtigt=3.0, sichtbar=False), dict(danach=(2.0,), berichtigt=6.0, sichtbar=False))
    for fall in faelle:
        for kam_an in (True, False):
            w = verschollen(mit_eigenen(halten("mitte")), "unklar_da" if kam_an else "unklar_weg", **{"eigene": 4.0, **fall}); w.tick(14)
            assert w.zustand["absicht"] and w.journal == 5.0, "am selben Tag entscheidet der Bot nichts"
            morgen(w)
            assert w.zustand["absicht"] is None and w.journal == vom_bot(w), (fall, kam_an, w.journal, w.zustand["absicht"])
            assert not kam_an or w.b.nr == 2, (fall, w.orders)
    print("OK 96: verschollener Verkauf neben Orders eines Menschen -> gebucht wird nur, was wirklich verkauft ist")


def test_97_teilverkauf_und_notverkauf_ohne_beleg():
    """Der Bot verkauft 3,33 seiner 5 Stueck, eine Minute spaeter verkauft der Kill-Switch die uebrigen 1,67. Keiner von beiden steht je in
    der Order-Historie, und das Depot zeigt sie erst nach zwei Minuten. Am Depot erkennt der Bot am naechsten Tag, welche ausgefuehrt
    wurden: beide, einer oder keiner."""
    for erster in (True, False):
        for zweiter in (True, False):
            w = mit_eigenen(halten("mitte")); w.b.depot_nach, w.b.historie_nach = 120.0, 1e12
            w.b.plan = ["unklar_da" if kam_an else "unklar_weg" for kam_an in (erster, zweiter)]; w.tick(); w.e.kill()
            assert w.b.nr == 3 and len(w.zustand["notverkauf"]) == 1 and w.zustand["absicht"], (w.b.nr, w.zustand)
            w.neustart(); w.s["strategy_mode"] = "swing"; w.tick(16); morgen(w)             # nur klaeren, nichts Neues senden
            assert not w.zustand["notverkauf"] and not w.zustand["absicht"] and w.b.nr == 3, w.zustand
            assert w.journal == vom_bot(w) == round(5.0 - 3.33 * erster - 1.67 * zweiter, 6), (erster, zweiter, w.journal, w.verkauft())
    print("OK 97: zwei Verkaeufe ohne Beleg -> das Depot zeigt, welcher ausgefuehrt wurde")


def test_98_notverkauf_ist_schon_gebucht():
    """Der Teilverkauf ueber 3,33 Stueck blieb ohne Antwort. Zwei Minuten spaeter verkauft der Kill-Switch die uebrigen 1,67, und das ist
    gleich gebucht. Dieser Verkauf erklaert spaeter nichts mehr, auch wenn im Depot noch 4 Stueck liegen, die der Mensch nicht
    eingetragen hat."""
    for kam_an in (True, False):
        w = halten("mitte"); w.b.pos[TK] = (9.0, 100.0); w.b.plan, w.b.historie_nach = ["unklar_da" if kam_an else "unklar_weg"], 1e12; w.tick(3)
        w.b.historie_nach = 0.0; Uhr.weiter(120); w.e.kill()
        assert w.verkauft() == [(1.67, 100.0)] and w.journal == 3.33, w.verkauft()
        w.neustart(); w.s["strategy_mode"] = "swing"; w.tick(14); morgen(w)
        assert w.journal == vom_bot(w) and not w.zustand["absicht"] and w.b.nr == 3, (kam_an, w.journal, w.zustand["absicht"])
    print("OK 98: ein schon gebuchter Notverkauf erklaert nicht den verschollenen Teilverkauf")


def test_99_halb_ausgefuehrt_ohne_beleg():
    """Der Kauf wurde nur zur Haelfte ausgefuehrt, und die Order-Historie zeigt ihn nie. Ein Mensch kauft 3 Stueck dazu: danach, kurz davor,
    oder drei Minuten davor. Heute entscheidet der Bot nichts mehr, am naechsten Handelstag bucht er genau die Haelfte."""
    for fall in (dict(danach=(3.0,)), dict(davor=(3.0,), spaet=60.0), dict(davor=(3.0,), eigene=3.0, luecke=180)):
        w = verschollen(Welt(), "unklar_teil", **fall); w.tick(20)
        assert not w.lose and w.zustand["absicht"] and w.sperre.exists() and meldung("zeigt sie aber nirgends"), (fall, w.journal, MELDUNGEN)
        w.am("2027-01-13 10:00", 8)
        assert w.journal == vom_bot(w) == 0.83 and w.broker == 3.83, (fall, w.journal, w.broker)
    print("OK 99: halb ausgefuehrt und nirgends zu finden -> am naechsten Tag zaehlt das Depot")


def test_100_depot_mal_leer_mal_nicht():
    """Der Verkauf aller Stuecke kam nie an, oder Trading 212 hat ihn angenommen und dann verloren. Es zeigt das Depot abwechselnd leer und
    richtig. Dass der ETF immer mal wieder fehlt, beweist keinen Verkauf: Nur mehrmals direkt nacheinander zaehlt. Am naechsten Tag verkauft
    der Bot noch einmal."""
    for plan in ("unklar_weg", "wartet"):
        w = halten("tief"); w.b.plan = [plan]; w.tick(); w.b.offen = []
        for leer in (True, True, True, True, False, True, True, True, True):
            w.b.stoerung = leer; w.tick()
        assert w.journal == 5.0 and not w.verkauft(), plan
        w.b.stoerung = False; w.tick(4); morgen(w)
        assert w.orders == [5.0, -5.0] and w.verkauft() == [(5.0, 100.0)], (plan, w.orders)
    print("OK 100: ein Depot, das ab und zu leer ankommt, gilt nicht als verkauft")


def test_101_offene_orders_nicht_abrufbar():
    """Der Kauf wartet bei Trading 212, und die Liste der offenen Orders ist eine Viertelstunde lang nicht abrufbar. Der Bot sendet nichts
    neu und bucht die Ausfuehrung spaeter genau einmal."""
    w = Welt(); w.b.plan = ["wartet"]; w.tick(); faellt_aus(w.b, "get_open_orders", mal=13); w.tick(15)
    assert w.b.nr == 1 and w.zustand["absicht"] and not w.lose
    w.tick(2); w.b.ausfuehren(); w.tick(2)
    assert meldung("wartet noch") and w.journal == 1.66 and w.b.nr == 1, (w.journal, w.b.nr)
    print("OK 101: offene Orders nicht abrufbar -> warten")


def test_102_teilkauf_und_journal_gesperrt():
    """Die Order wurde nur zur Haelfte ausgefuehrt. Als der Bot das in der Order-Historie sieht, ist das Journal gesperrt. Er vergisst die
    Haelfte nicht: Sobald das Journal wieder geht, steht sie darin, genau einmal."""
    for verkauf in (False, True):
        w = halten("mitte") if verkauf else Welt(); w.b.plan = ["teil"]; w.tick()
        with journal_gesperrt():
            w.tick(4)
        assert meldung("Journal nicht beschreibbar") and w.zustand["absicht"]["ausgefuehrt"][0] == (1.665 if verkauf else 0.83), w.zustand["absicht"]
        w.tick(3)
        assert w.journal == vom_bot(w) and (w.verkauft()[0] == (1.665, 100.0) if verkauf else w.journal == 0.83), (verkauf, w.journal, w.verkauft())
    print("OK 102: Teilausfuehrung bei gesperrtem Journal -> wird nachgetragen")


def test_103_notverkauf_neben_unklarem_kauf_kam_nie_an():
    """Der Bot haelt 1,66 Stueck, ein weiterer Kauf ist unklar, und auch der Notverkauf des Kill-Switch kommt nie an. Am selben Tag wartet
    der Bot auf beide, und die Kaufsperre bleibt. Am naechsten Tag steht fest, dass beide nie ankamen. Gemeldet wird das fuer den Kauf, und
    nur der zaehlt als gescheiterter Versuch: Danach kauft der Bot."""
    w = aufstocken(); w.b.plan = ["unklar_weg", "unklar_weg"]; w.tick(); w.e.kill()
    w.neustart(); MELDUNGEN.clear(); w.tick(14)
    assert len(w.zustand["notverkauf"]) == 1 and w.zustand["absicht"]["stueck"] == 3.34 and w.sperre.exists(), w.zustand
    assert w.journal == 1.66 and w.b.nr == 3 and not any(f"{TK} geklärt" in t for t, _ in MELDUNGEN), MELDUNGEN
    morgen(w)
    assert w.zustand["notverkauf"] == [] and w.orders == [1.66, 3.34] and w.journal == 5.0 and not w.sperre.exists(), (w.orders, w.zustand)
    assert [t for t, _ in MELDUNGEN if t.endswith(f"{TK} geklärt")] == [f"Trading212-Bot: ETF-Modus: KAUF {TK} geklärt"], MELDUNGEN
    print("OK 103: ein verlorener Notverkauf klaert nicht den Kauf davor")


def test_104_historie_faellt_lange_aus():
    """Die Order ist angenommen, aber weder im Depot noch unter den offenen Orders zu sehen, und die Order-Historie ist nicht abrufbar. In
    den ersten zehn Minuten wartet der Bot still, danach sagt er Bescheid. Er sendet nichts noch einmal."""
    w = Welt(); w.b.plan = ["wartet"]; w.tick(); w.b.offen = []; w.b.historie_weg = True; w.tick(8)
    assert not MELDUNGEN, MELDUNGEN
    w.tick(4)
    assert meldung("zeigt die Order-Historie gerade nicht") and w.b.nr == 1 and w.zustand["absicht"], MELDUNGEN
    print("OK 104: Order-Historie laenger als zehn Minuten weg -> eine Meldung")


def test_105_nummer_der_order_im_journal():
    """Die Antwort auf die Order geht verloren, und das Depot zeigt sie sofort oder erst viel spaeter. Der Bot findet sie in der
    Order-Historie, und im Journal steht dann ihre Nummer: beim Kauf und beim Verkauf."""
    for spaet in (0.0, 300.0):
        w = Welt(); w.b.plan, w.b.depot_nach = ["unklar_da"], spaet; w.tick(4)
        assert [t["t212_entry_order_id"] for t in w.lose] == ["1"], (spaet, w.lose)
        w = halten("mitte"); w.b.plan, w.b.depot_nach = ["unklar_da"], spaet; w.tick(4)
        fertig = [(t["quantity"], t["t212_exit_order_id"]) for t in w.e.journal.get_trades(9) if t["exit_time"]]
        assert fertig == [(3.33, "2")], (spaet, fertig)
    print("OK 105: die Nummer der gefundenen Order steht im Journal")


def test_106_kill_gleich_nach_dem_neustart():
    """Beim Kauf stirbt das Programm, bevor die Order raus ist. Eine Viertelstunde spaeter startet der Bot, und der Mensch drueckt sofort
    auf den Kill-Switch. Vielleicht zeigt Trading 212 die Order erst spaeter, also warnt er vor dem ungeklaerten Kauf. Passiert das erst am
    naechsten Tag, steht fest: Es ist nichts gekauft. Dann kommt keine Warnung, auch nicht, wenn der Mensch eigene Stuecke haelt."""
    for eigene in (False, True):
        for spaeter, gewarnt in ((900, True), (86400, False)):
            w = mit_eigenen(Welt()) if eigene else Welt(); w.b.plan = ["absturz_davor"]
            stirbt(w)
            Uhr.weiter(spaeter); w.neustart(); zu, fehler, dauer = druecken(w)
            assert not w.orders and bool(w.zustand["absicht"]) == gewarnt and dauer < (60 if gewarnt else 30), (zu, fehler, dauer)
            assert ("ist noch ungeklärt" in fehler[0] and len(fehler) == 1) if gewarnt else not fehler, (eigene, spaeter, fehler)
    print("OK 106: Kill-Switch nach einem Absturz vor dem Senden -> Warnung nur, solange der Kauf wirklich offen ist")


def test_107_historie_faellt_beim_entscheiden_aus():
    """Der Verkauf kam nie an. Genau als der Bot am naechsten Tag nach Depot und Historie entscheiden will, faellt die Historie aus. Er
    wartet, statt zu raten, und verkauft danach noch einmal."""
    w = halten("mitte"); w.b.plan = ["unklar_weg"]; w.tick(16)
    with ersetzt(em, "orders_laut_historie", nicht_erreichbar):
        morgen(w, 16)
    assert w.zustand["absicht"] and w.b.nr == 2 and w.journal == 5.0
    w.tick(3); w.gleich()
    assert w.orders == [5.0, -3.33], w.orders
    print("OK 107: ohne Historie wird ueber eine verschollene Order nicht entschieden")


def test_108_kill_switch_war_schneller():
    """Ein Verkauf hat gewartet und ist gerade ausgefuehrt. Der Bot-Thread will nachsehen, da ist der Kill-Switch schneller und bucht ihn.
    Danach ist der Bot-Thread dran, mit dem Depot von vorher: Er bucht und meldet nichts zum zweiten Mal."""
    w = halten("tief"); w.b.plan = ["wartet"]; w.tick(4); MELDUNGEN.clear(); w.b.ausfuehren(); etf = w.e._etf_modus(); echt = etf._absicht_klaeren

    def erst_der_kill(*a):
        etf._absicht_klaeren = echt; w.e.kill()
        return echt(*a)
    etf._absicht_klaeren = erst_der_kill; w.tick()
    assert w.verkauft() == [(5.0, 100.0)] and sum(t == f"Trading212-Bot: Verkauf {TK}" for t, _ in MELDUNGEN) == 1, MELDUNGEN
    print("OK 108: was der Kill-Switch schon geklaert hat, bucht der Bot-Thread nicht noch einmal")


# ================================================================ Kill-Switch: Depot und Journal passen gerade nicht zusammen
def nachgekauft(eigene=0.0, stellen=2, depot_nach=85.0, historie_nach=0.0, bar=1000.0):
    """Der Bot hat vor gut einer Minute nachgekauft, das Depot zeigt es noch nicht. eigene: so viele Stueck desselben ETF hat der Mensch
    eingetragen."""
    w = Welt(bar); w.b.erlaubt = w.b.gelernt = stellen; w.tick(); Boerse.lage = "hoch"; Uhr.stelle("2027-01-13 10:00")
    w.b.pos[TK] = (w.broker + eigene, 100.0); w.eigene(eigene); w.b.depot_nach, w.b.historie_nach = depot_nach, historie_nach; w.tick()
    w.b.depot_nach, w.b.historie_nach = 10.0, 0.0
    assert w.b.nr == 2 and w.zustand["absicht"] and w.journal == w.orders[0], "der Kauf ist noch nicht gebucht"
    return w


def test_94_kill_gleich_nach_dem_nachkauf():
    """Der Bot haelt 1,66 Stueck und hat eben 3,34 nachgekauft. Die Historie zeigt es schon, das Depot noch nicht. Der Kill-Switch verkauft
    erst, was zu sehen ist, und den Rest, sobald das Depot stimmt. Auch neben 4 Stuecken des Menschen, auch wenn die erste Order
    abgelehnt wird, und auch bei einem kleinen Konto, wenn das Depot gerade keinen Kurs nennt."""
    for eigene in (0.0, 4.0):
        for plan in ([], ["abgelehnt"]):
            w = nachgekauft(eigene); w.b.plan = plan; zu, fehler, dauer = druecken(w)
            assert w.orders == [1.66, 3.34, -1.66, -3.34] and w.broker == eigene and not w.lose, (eigene, plan, w.orders, fehler)
            assert zu == [TK] and not fehler and dauer < 40, (eigene, plan, zu, fehler, dauer)
        w = nachgekauft(eigene, bar=100.0); depot_nennt(w, current_price=0.0); zu, fehler, _ = druecken(w)
        assert w.orders == [0.16, 0.34, -0.16, -0.34] and w.broker == eigene and zu == [TK] and not fehler, (eigene, w.orders, zu, fehler)
    print("OK 94: Kill-Switch gleich nach einem Nachkauf -> alles vom Bot verkauft, sonst nichts")


def test_109_kill_nachdem_ein_mensch_stuecke_des_bots_verkauft_hat():
    """Ein Mensch hat in der App einen Teil der 5 Stueck des Bots verkauft, der Bot weiss es noch nicht. Der Kill-Switch verkauft genau den
    Rest, einmal. Zehn Sekunden lang zeigt das Depot diesen Verkauf nicht und sieht so aus, als waere noch etwas uebrig: Davon laesst er
    sich nicht taeuschen. Was fehlt, meldet er."""
    for eigene, weg in ((4.0, 2.0), (2.5, 2.5), (0.0, 2.0), (0.0, 2.5)):
        w = halten(); w.b.pos[TK] = (5.0 + eigene, 100.0); w.eigene(eigene); w.b.mensch(TK, -weg); w.b.depot_nach = 10.0
        zu, fehler, dauer = druecken(w)
        assert w.orders == [5.0, -weg, weg - 5.0] and w.b.nr == 2 and w.broker == eigene, (eigene, weg, w.orders, fehler)
        text = f"{TK}: {weg:g} Stück sind NICHT verkauft (nicht im Depot zu sehen). Bitte in der App nachsehen und dort verkaufen."
        assert not zu and fehler == [text], (zu, fehler)
        assert dauer < 60, dauer
    print("OK 109: von Hand schon verkauft -> der Kill-Switch nimmt nichts vom Menschen")


def test_110_kill_neben_wartendem_verkauf_und_zu_wenig_da():
    """Ein Teilverkauf ueber 3,33 Stueck wartet noch, da hat ein Mensch 4 der 5 Stueck des Bots verkauft. Das letzte nimmt schon der
    wartende Verkauf. Der Kill-Switch sendet nichts dazu, es traefe die 4 eigenen Stuecke des Menschen."""
    w = mit_eigenen(halten("mitte")); w.b.plan = ["wartet"]; w.tick(); w.b.mensch(TK, -4.0); _, fehler, _ = druecken(w)
    assert w.b.nr == 2 and w.broker == 5.0 and any("3.33 Stück ist schon unterwegs" in f for f in fehler), (w.orders, fehler)
    assert any("1.67 Stück sind NICHT verkauft" in f for f in fehler), fehler
    print("OK 110: ein wartender Verkauf und zu wenig im Depot -> nichts zusaetzlich")


def test_111_kill_ein_hauch_weniger_im_depot():
    """Im Depot liegen 0,003 Stueck weniger, als im Journal stehen. Der Kill-Switch verkauft, was da ist, ohne die 4 Stuecke des Menschen
    anzufassen, und haelt sich mit den 30 Cent nicht auf, auch nicht bei einem kleinen Konto. Hat der Mensch keine eigenen, ist das
    Journal danach leer. Storniert Trading 212 den Verkauf, versucht er es noch einmal. Dasselbe, wenn das Depot nach einem Nachkauf erst
    spaeter stimmt, und wenn ein Hauch mehr daliegt."""
    for eigene in (0.0, 4.0):
        for stueck in (5.0, 0.5):
            da = round(stueck - 0.003, 3)
            w = halten(bar=stueck * 200); w.b.erlaubt = w.b.gelernt = 3; w.b.pos[TK] = (da + eigene, 100.0); w.eigene(eigene)
            zu, fehler, dauer = druecken(w)
            assert w.orders == [stueck, -da] and round(w.broker, 6) == eigene, (eigene, w.orders)
            assert zu == [TK] and not fehler and dauer < 10, (eigene, zu, fehler, dauer)
            assert eigene or not w.lose, (stueck, w.journal)
        w = halten(); w.b.erlaubt = w.b.gelernt = 3; w.b.pos[TK] = (4.997 + eigene, 100.0); w.eigene(eigene); w.b.plan = ["storniert"]
        zu, fehler, dauer = druecken(w)
        assert w.orders == [5.0, -4.997] and w.b.nr == 3 and zu == [TK] and not fehler and dauer < 10, (eigene, w.orders, zu, fehler, dauer)
        for hauch in (-0.003, 0.003):
            w = nachgekauft(eigene, stellen=3); w.b.mensch(TK, hauch); zu, fehler, dauer = druecken(w)
            assert round(w.broker - eigene, 6) == max(hauch, 0.0) and zu == [TK] and not fehler, (eigene, hauch, w.orders, zu, fehler)
            assert dauer < 45, (eigene, hauch, dauer)
    print("OK 111: ein Hauch zu wenig oder zu viel im Depot stoert den Kill-Switch nicht")


def test_112_kill_wartet_nach_seinem_letzten_verkauf():
    """Der Nachkauf steht erst zehn Sekunden nach dem Druck auf den Kill-Switch in der Historie, und das Depot haengt noch laenger
    hinterher. Der Kill-Switch verkauft in drei Teilen. Er wartet nach jedem Verkauf neu, ob noch etwas auftaucht, nicht nur 40 Sekunden
    ab dem Druck. Das reicht auch, wenn das Depot den Nachkauf erst 36 Sekunden nach dem ersten Verkauf zeigt."""
    w = nachgekauft(depot_nach=100.0, historie_nach=88.0); w.b.depot_nach = 35.0; zu, fehler, dauer = druecken(w)
    assert not w.lose and w.broker == 0.0 and zu == [TK] and not fehler and 40 < dauer < 70, (w.orders, zu, fehler, dauer)
    w = nachgekauft(depot_nach=124.0, historie_nach=86.0); w.b.depot_nach = 0.0; zu, fehler, dauer = druecken(w)
    assert w.orders[2:] == [-1.66, -3.34] and zu == [TK] and not fehler and dauer < 60, (w.orders, zu, fehler, dauer)
    print("OK 112: der Kill-Switch wartet nach jedem Verkauf neu auf das Depot")


# ================================================================ Lange gewartet, neu gestartet, Platte voll
def test_113_order_wartet_lange_und_hinkt_dann_nach():
    """Der Verkauf wartet 20 Minuten bei Trading 212, seine Nummer kennt der Bot nicht (Antwort verloren). Dann wird er ausgefuehrt, aber
    sieben Minuten lang zeigen es weder Depot noch Historie. Der Bot sieht weiter nach und bucht ihn dann. Es geht kein zweiter Verkauf
    raus."""
    w = mit_eigenen(halten("mitte")); w.b.plan = ["unklar_wartet"]; w.tick(20)
    w.b.depot_nach = w.b.historie_nach = 420.0; w.b.ausfuehren(); w.tick(10)
    assert w.b.nr == 2 and w.journal == 1.67 and w.broker == 5.67 and w.verkauft() == [(3.33, 100.0)], (w.orders, w.journal)
    print("OK 113: eine Order, die lange wartet und dann erst spaet zu sehen ist, geht nicht zweimal raus")


def test_114_neustart_lange_nach_dem_absturz():
    """Der Bot stuerzt beim Kauf ab und startet erst eine halbe Stunde spaeter. Depot und Historie zeigen die Ausfuehrung noch drei Minuten
    lang nicht. Ein einziger Blick reicht dem Bot nicht: Er sieht ein paar Minuten lang nach und kauft nicht noch einmal, weder beim
    ersten Kauf noch beim Aufstocken. Gemeldet wird der Kauf genau einmal."""
    for neu, orders in ((Welt, [1.66]), (aufstocken, [1.66, 3.34])):
        w = neu(); w.b.plan, w.b.depot_nach, w.b.historie_nach = ["absturz"], 1980.0, 1980.0; stirbt(w)
        w.neustart(); Uhr.weiter(1800); w.tick(8); w.gleich()
        assert w.orders == orders and sum(t == f"Trading212-Bot: Kauf {TK}" for t, _ in MELDUNGEN) == 1, (w.orders, w.journal, MELDUNGEN)
    print("OK 114: nach einem spaeten Neustart entscheidet nicht der erste Blick")


def test_115_kill_storniert_den_kauf_bei_voller_platte():
    """Ein Kauf wartet bei Trading 212, und die Platte ist voll. Der Kill-Switch storniert ihn trotzdem, sonst wuerde er nach dem Stopp noch
    ausgefuehrt."""
    w = Welt(); w.b.plan = ["wartet"]; w.tick()
    with platte_voll():
        _, fehler, _ = druecken(w)
    assert not w.b.offen and not w.b.pos and not fehler, (w.b.offen, fehler)
    print("OK 115: volle Platte haelt das Storno nicht auf")


def test_116_jede_order_wird_einmal_gemeldet():
    """Wartet eine Order nur eine Minute, ist das keine Meldung wert, erst nach zwei Minuten. Ob nach einem Absturz oder einem gesperrten
    Journal: Kauf und Verkauf meldet der Bot genau einmal, auch wenn er sie erst Minuten spaeter bucht."""
    w = Welt(); w.b.plan = ["wartet"]; w.tick(2)
    assert not meldung("wartet noch")
    w.tick(2)
    assert meldung("wartet noch")
    for verkauf in (False, True):
        for was in ("absturz", "gesperrt"):
            w = halten("tief") if verkauf else Welt()
            if was == "absturz":
                w.b.plan = ["absturz"]
                stirbt(w)
                w.neustart(); Uhr.weiter(300); w.tick(3)
            else:
                with journal_gesperrt():
                    w.tick(4)
                w.tick(3)
            wort, stueck = ("Verkauf", 5.0) if verkauf else ("Kauf", 1.66)
            assert [t for t, _ in MELDUNGEN if t.endswith(TK) and "Fehler" not in t] == [f"Trading212-Bot: {wort} {TK}"], (verkauf, was, MELDUNGEN)
            assert w.journal == (0.0 if verkauf else stueck) and w.b.nr == (2 if verkauf else 1), (verkauf, was, w.journal, w.orders)
    print("OK 116: jede Order wird genau einmal gemeldet")


def test_117_kill_und_verschollener_kauf_im_anderen_etf():
    """Der Bot haelt 4 Stueck des einen ETF, und ein Kauf des anderen ist gerade verschollen. Der Kill-Switch verkauft die 4 Stueck, die
    Order wartet. Danach taucht der Kauf auf und wird gebucht, dann geht der Verkauf durch. Beides steht vollstaendig im Journal, der
    eine ETF bringt den anderen nicht durcheinander."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.4, ETF2: 0.0}; w.tick(2)
        Zwei.soll = {ETF: 0.4, ETF2: 0.3}; w.b.plan, w.b.depot_nach, w.b.historie_nach = ["unklar_da", "wartet"], 200.0, 200.0
        w.am("2027-01-13 10:00"); _, fehler, _ = druecken(w)
        assert [z["order"]["quantity"] for z in w.b.offen] == [-4.0], w.b.offen
        assert any(f.startswith(f"{TK2}: Der letzte Kauf (3 Stück) ist noch ungeklärt") for f in fehler), fehler
        Zwei.soll = {ETF: 0.0, ETF2: 0.3}; w.neustart(); w.b.depot_nach = w.b.historie_nach = 0.0; Uhr.weiter(200); w.tick(2)
        assert sorted((t["ticker"], t["quantity"]) for t in w.lose) == [(TK2, 3.0), (TK, 4.0)], w.lose
        w.b.ausfuehren(); w.tick(3)
        assert [(t["ticker"], t["quantity"]) for t in w.lose] == [(TK2, 3.0)], w.lose
        assert w.verkauft() == [(4.0, 100.0)] and w.b.nr == 3, (w.verkauft(), w.orders)
    print("OK 117: ein Kauf im einen ETF veraendert nicht die Buchung des Verkaufs im anderen")


def test_118_notverkauf_erst_abgelehnt():
    """Trading 212 lehnt den Verkauf des Kill-Switch fuenf Sekunden lang ab. Er versucht es mit kurzen Pausen noch zweimal und verkauft dann
    alles."""
    w = halten(); senden, beginn = w.b.place_market_order, Uhr.jetzt

    def erst_abgelehnt(t, q):
        if (Uhr.jetzt - beginn).total_seconds() < 5:
            raise Trading212ApiError("400 gerade nicht handelbar", 400)
        return senden(t, q)
    w.b.place_market_order = erst_abgelehnt; zu, fehler, _ = druecken(w)
    assert zu == [TK] and not fehler and w.orders == [5.0, -5.0], (zu, fehler, w.orders)
    print("OK 118: kurz abgelehnt -> der Kill-Switch versucht es noch einmal")


def test_119_kill_gleich_nach_dem_eigenen_verkauf():
    """Der Bot hat gerade selbst alles verkauft, zu sehen ist das erst nach eineinhalb Minuten. Kurz davor drueckt der Mensch den
    Kill-Switch: Der sieht ein paar Sekunden lang nach und nennt den Titel als verkauft, statt vor einer Order zu warnen, die laengst
    durch ist."""
    w = halten("tief"); w.b.depot_nach = w.b.historie_nach = 85.0; w.tick(); assert w.zustand["absicht"]
    zu, fehler, dauer = druecken(w)
    assert zu == [TK] and not fehler and dauer < 20 and w.orders == [5.0, -5.0] and not w.lose, (zu, fehler, dauer)
    print("OK 119: der eigene Verkauf von eben zaehlt als verkauft")


def test_120_schneller_takt():
    """Der Bot laeuft im Fuenf-Sekunden-Takt (poll_interval_seconds = 5). Viele schnelle Blicke zaehlen nicht wie viele Minuten: Kommt das
    Depot eine Minute lang leer an, waehrend der Verkauf noch wartet, gilt er nicht als ausgefuehrt, auch wenn zugleich die offenen
    Orders nicht abrufbar sind. Und startet der Bot eine halbe Stunde nach einem Absturz beim Kauf, wartet er ab, bis Depot und Historie
    nachgekommen sind, statt noch einmal zu kaufen. Das gilt auch beim Aufstocken."""
    for liste_weg in (False, True):
        w = halten("tief"); w.b.plan = ["wartet"]; w.tick(3); w.b.stoerung = True
        with ersetzt(w.b, "get_open_orders", nicht_erreichbar if liste_weg else w.b.get_open_orders):
            w.tick(12, abstand=5)
        assert w.journal == 5.0 and w.zustand["absicht"], (liste_weg, w.verkauft())
        w.b.stoerung = False; w.b.ausfuehren(); w.tick(3, abstand=5); w.gleich()
        assert w.orders == [5.0, -5.0] and not w.lose, (liste_weg, w.orders)
    for neu, orders in ((Welt, [1.66]), (aufstocken, [1.66, 3.34])):
        w = neu(); w.b.plan, w.b.depot_nach, w.b.historie_nach = ["absturz"], 1900.0, 1900.0; stirbt(w)
        Uhr.weiter(1800); w.neustart(); w.tick(40, abstand=5); w.gleich()
        assert w.orders == orders and w.zustand["erledigt"], (w.orders, w.journal)
    print("OK 120: im schnellen Takt wartet der Bot genauso lange")


def test_121_absturz_beim_kauf_neben_fremder_sperre():
    """Beim Kauf stirbt das Programm, bevor die Order raus ist. Nach dem Neustart gilt eine Kaufsperre wegen einer Aktie. Am naechsten Tag
    steht fest, dass der Bot nichts gekauft hat. Damit wartet er nicht, bis der Mensch die Sperre loescht."""
    w = Welt(); w.b.plan = ["absturz_davor"]
    stirbt(w)
    w.sperre.write_text(json.dumps({"gesperrt": True, "art": "kauf_unklar", "ticker": "AAPL_US_EQ"}), encoding="utf-8")
    w.neustart(); w.tick(16); morgen(w)
    assert w.zustand["absicht"] is None and not w.orders and w.sperre.exists(), w.zustand
    print("OK 121: ein nie gesendeter Kauf ist am naechsten Tag geklaert, auch neben einer fremden Sperre")


def test_122_halb_verkauft_und_das_depot_hinkt():
    """Trading 212 fuehrt nur die Haelfte des Verkaufs aus und verwirft den Rest. Der Bot verkauft den Rest gleich noch einmal, diese Order
    wartet. Erst jetzt zeigt das Depot den ersten Verkauf. Das ist noch nicht der zweite, auch nicht bei einem kleinen Konto."""
    for bar in (1000.0, 100.0):
        halb = bar / 400
        w = halten("tief", bar=bar); w.b.plan, w.b.depot_nach = ["teil", "wartet"], 240.0; w.tick(8)
        assert w.b.nr == 3 and w.journal == halb and w.zustand["absicht"], (w.orders, w.journal, w.verkauft())
        w.b.depot_nach = 0.0; w.b.ausfuehren(); w.tick(3)
        assert not w.lose and [q for q, _ in w.verkauft()] == [halb, halb] and w.b.nr == 3, (w.orders, w.verkauft())
    print("OK 122: ein nachhinkendes Depot macht aus dem ersten Teilverkauf nicht den zweiten")


def test_123_zwei_gleich_grosse_verkaeufe():
    """Ein Teilverkauf ueber 2,5 Stueck wartet bei Trading 212, da verkauft der Kill-Switch die anderen 2,5. Jede Order wird fuer sich
    verfolgt: Wird zuerst die zweite ausgefuehrt, ist nur sie gebucht. Kam die zweite nie an und klemmt das Journal, zaehlt die
    Ausfuehrung der ersten nicht fuer beide."""
    for zweite in ("wartet", "unklar_weg"):
        with zwei_etfs() as w:
            Zwei.soll = {ETF: 0.5, ETF2: 0.0}; w.tick(3); mit_eigenen(w)
            Zwei.soll = {ETF: 0.25, ETF2: 0.0}; w.b.plan = ["wartet", zweite]; w.am("2027-01-13 10:00"); druecken(w)
            assert w.b.nr == 3 and w.journal == 5.0, (w.b.nr, w.journal)
            Zwei.soll = {ETF: 0.0, ETF2: 0.0}; w.neustart()
            if zweite == "wartet":
                erste, w.b.offen = w.b.offen[:1], w.b.offen[1:]; w.b.ausfuehren(); w.b.offen = erste; w.tick(4)
                assert w.journal == 2.5 and w.b.nr == 3 and w.zustand["absicht"] and not w.zustand["notverkauf"], (w.journal, w.zustand)
                w.b.ausfuehren(); w.tick(3)
            else:
                with journal_gesperrt("log_exit"):
                    w.b.ausfuehren(); w.tick(14)
                w.tick(20)
                assert w.journal == vom_bot(w) == 2.5 and w.b.nr == 3, (w.orders, w.verkauft())
                morgen(w)                              # jetzt steht fest, dass die zweite nie ankam: Der Bot verkauft den Rest
            assert not w.lose and vom_bot(w) == 0.0 and w.broker == 4.0, (zweite, w.orders, w.verkauft(), w.broker)
    print("OK 123: zwei gleich grosse Verkaeufe werden nicht verwechselt")


def test_124_kauf_in_der_historie_aber_noch_nicht_im_depot():
    """Der Bot haelt 2,5 Stueck, ein Kauf ueber weitere 2,5 ist verschollen. Der Kill-Switch verkauft die 2,5, die Order wartet. Nun zeigt
    die Historie den Kauf, das Depot erst eine Minute spaeter. Gebucht wird nur der Kauf: Dass im Depot noch 2,5 fehlen, heisst nicht,
    dass der Verkauf durch ist."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.25, ETF2: 0.0}; w.tick(3); assert w.journal == 2.5
        Zwei.soll = {ETF: 0.5, ETF2: 0.0}; w.b.plan, w.b.depot_nach, w.b.historie_nach = ["unklar_da", "wartet"], 1e9, 1e9
        w.am("2027-01-13 10:00"); druecken(w)
        assert [z["order"]["quantity"] for z in w.b.offen] == [-2.5] and w.journal == 2.5, (w.b.offen, w.journal)
        w.neustart(); Uhr.weiter(300); w.tick(); w.b.historie[-1]["sichtbar_ab"] = 0.0; w.tick()
        assert w.journal == 5.0 and not w.verkauft(), w.verkauft()
        w.b.alt = []; w.tick(2)
        assert w.journal == 5.0 and w.zustand["notverkauf"], w.verkauft()
        w.b.depot_nach = w.b.historie_nach = 0.0; w.b.ausfuehren(); w.tick(3)
        assert w.journal == 2.5 and w.verkauft() == [(2.5, 100.0)] and w.b.nr == 3, (w.journal, w.verkauft())
    print("OK 124: ein eben gebuchter Kauf macht den wartenden Verkauf nicht fertig")


def test_125_kauf_nicht_gebucht_und_der_notverkauf_kam_nie_an():
    """Der Bot hat gerade 3,34 Stueck nachgekauft, aber das Journal klemmt. Der Kill-Switch verkauft alle 5, diese Order kommt nie an. Nach
    dem Neustart geht das Journal wieder. Der Kauf wird gebucht, und verkauft ist nichts: Der Bot haelt 5 Stueck. Ebenso, wenn im Depot
    noch 4 Stueck liegen, die der Mensch nicht eingetragen hat."""
    for fremd in (0.0, 4.0):
        w = aufstocken(); w.b.plan = ["ok", "unklar_weg"]
        with journal_gesperrt():
            w.tick(); w.b.pos[TK] = (w.broker + fremd, 100.0); druecken(w)
        assert w.b.nr == 3 and w.broker == 5.0 + fremd and w.journal == 1.66, (w.b.nr, w.broker, w.journal)
        w.neustart(); w.tick(16); morgen(w)
        assert w.journal == 5.0 and not w.verkauft() and w.zustand["notverkauf"] == [], (fremd, w.journal, w.verkauft(), w.zustand)
    print("OK 125: ein verlorener Notverkauf gilt nicht als halb ausgefuehrt, nur weil der Kauf davor spaet gebucht wurde")


def test_126_kill_halb_ausgefuehrt_neben_eigenen_stuecken():
    """Im Depot liegen neben den 5 Stueck des Bots auch 4 des Menschen, eingetragen oder nicht. Trading 212 fuehrt den Notverkauf nur zur
    Haelfte aus. Der Kill-Switch verkauft den Rest gleich hinterher, und die 4 bleiben. Sind sie nicht eingetragen, sagt er, dass sie noch da liegen."""
    for eigene in (4.0, 0.0):
        w = halten(); w.b.pos[TK] = (9.0, 100.0); w.eigene(eigene); w.b.plan = ["teil"]; zu, fehler, _ = druecken(w)
        assert w.orders == [5.0, -2.5, -2.5] and w.broker == 4.0 and zu == [TK] and not w.lose, (eigene, w.orders, zu, fehler)
        assert nur_vier_unbekannt(fehler, eigene), (eigene, fehler)
    print("OK 126: halb ausgefuehrter Notverkauf -> der Rest geht hinterher, die Stuecke des Menschen bleiben")


def test_127_kill_depot_ist_schneller_als_die_historie():
    """Der Kill-Switch kommt gleich nach einem Nachkauf und verkauft erst die 1,66 Stueck, die zu sehen sind. Dann zeigt das Depot Nachkauf
    und Verkauf auf einmal, die Historie den Verkauf erst nach 20 Sekunden. Sobald er feststeht, geht der Rest raus."""
    for eigene in (0.0, 4.0):
        w = nachgekauft(eigene); w.b.depot_nach, w.b.historie_nach = 0.0, 20.0; zu, fehler, _ = druecken(w)
        assert w.orders == [1.66, 3.34, -1.66, -3.34] and w.broker == eigene and not w.lose, (eigene, w.orders)
        assert zu == [TK] and not fehler, (eigene, zu, fehler)
    print("OK 127: das Depot ist schneller als die Historie -> der Rest geht trotzdem raus")


def test_128_abends_fehlt_der_verkauf():
    """Zwei ETFs: Vom ersten soll verkauft, vom zweiten gekauft werden. Der Bot steht auf Pause, der Verkauf laesst sich den ganzen Tag
    nicht senden. Abends kommt die Meldung, denn der Verkauf haette trotz Pause raus gemusst. Ist nur noch der Kauf uebrig, kommt keine:
    Dass Kaeufe ruhen, ist bekannt."""
    for verkauf_klappt in (False, True):
        with zwei_etfs() as w:
            Zwei.soll = {ETF: 0.7, ETF2: 0.2}; w.tick(4); Zwei.soll = {ETF: 0.5, ETF2: 0.4}; w.e._pause_event.set()
            w.b.plan = [] if verkauf_klappt else ["nicht_gesendet"] * 9; w.am("2027-01-13 16:57", 6)
            assert len(w.orders) == (3 if verkauf_klappt else 2), (verkauf_klappt, w.orders)
            assert meldung("heute nicht gehandelt") != verkauf_klappt, (verkauf_klappt, MELDUNGEN)
    print("OK 128: ein ausgefallener Verkauf wird abends gemeldet, auch in der Pause")


def test_129_uhren_gehen_weit_auseinander():
    """Beim Kauf stirbt das Programm. Die Uhr des Rechners ging da eine Viertelstunde nach, deshalb findet der Bot seine Order in der
    Historie nicht: Die Zeit passt nicht. Dazu kauft ein Mensch 3 Stueck. Die 1,66 im Depot, die keinem Menschen gehoeren, sind die des
    Bots, und er kauft nicht noch einmal."""
    w = Welt(); w.b.plan, w.b.uhr = ["absturz"], 900
    stirbt(w)
    w.b.uhr = 0; w.neustart(); mensch(w, 3.0); w.eigene(3.0); w.tick(16); morgen(w)
    assert w.b.nr == 1 and w.journal == 1.66 and w.broker == 4.66, (w.orders, w.journal, w.zustand["absicht"])
    print("OK 129: Uhren weit auseinander -> der Bot erkennt seinen Kauf am Depot")


def test_130_verkauf_halb_eingetragen_dann_taucht_ein_kauf_auf():
    """Der Bot haelt 2 und 3 Stueck aus zwei Kaeufen, ein dritter Kauf ueber 3 ist verschollen. Der Kill-Switch verkauft die 5, beim
    Eintragen klemmt das Journal nach dem ersten Kauf. Zehn Minuten spaeter startet der Bot neu, und der dritte Kauf ist da. Im Journal
    stehen am Ende genau dessen 3 Stueck."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.2, ETF2: 0.0}; w.tick(3); Zwei.soll = {ETF: 0.5, ETF2: 0.0}; w.am("2027-01-13 10:00", 3)
        Zwei.soll = {ETF: 0.8, ETF2: 0.0}; w.b.plan, w.b.depot_nach, w.b.historie_nach = ["unklar_da"], 600.0, 600.0; w.am("2027-01-14 10:00")
        assert w.orders == [2.0, 3.0, 3.0] and w.journal == 5.0
        w.b.depot_nach = w.b.historie_nach = 0.0
        with journal_gesperrt("log_exit", ab=2):
            druecken(w)
        assert w.orders[3:] == [-5.0] and w.journal == 3.0 and w.zustand["notverkauf"], (w.orders, w.journal, w.zustand["notverkauf"])
        Uhr.weiter(600); w.neustart(); w.tick(4)
        assert [t["quantity"] for t in w.lose] == [3.0] and w.broker == 3.0, (w.lose, w.orders)
        assert sorted(w.verkauft()) == [(2.0, 100.0), (3.0, 100.0)], w.verkauft()
    print("OK 130: halb eingetragener Verkauf und ein spaeter Kauf -> das Journal stimmt")


def test_131_kommazahlen_gehen_nicht_glatt_auf():
    """Im Rechner ist 2,3 - 1,1 nicht genau 1,2. Von solchen Rechenresten bleibt im Journal nichts zurueck, weder ein offener noch ein
    geschlossener Eintrag ueber null Stueck: nicht beim Verkauf aus mehreren Kaeufen, nicht beim Verkauf von Hand, nicht nach einem
    Absturz zwischen Journal und Zustandsdatei."""
    def kaeufe(w, *anteile):
        for tag, anteil in enumerate(anteile, 12):
            Zwei.soll = {ETF: anteil, ETF2: 0.0}; w.am(f"2027-01-{tag} 10:00", 3)
        return [t["quantity"] for t in w.lose]
    with zwei_etfs() as w:
        assert kaeufe(w, 0.11, 0.23) == [1.1, 1.2]
        Zwei.soll = {ETF: 0.0, ETF2: 0.0}; w.am("2027-01-14 10:00", 3)
        assert not w.lose and w.verkauft() == [(1.1, 100.0), (1.2, 100.0)], (w.lose, w.verkauft())
    with zwei_etfs() as w:
        assert kaeufe(w, 0.12, 0.26, 0.55) == [1.2, 1.4, 2.9]
        w.b.mensch(TK, -2.6); w.tick(4)
        assert [t["quantity"] for t in w.lose] == [2.9] and w.verkauft() == [(1.2, 100.0), (1.4, 100.0)], (w.lose, w.verkauft())
    with zwei_etfs() as w:
        kaeufe(w, 0.11); Zwei.soll = {ETF: 0.23, ETF2: 0.0}; Uhr.stelle("2027-01-13 10:00")
        with platte_voll(lambda path, data: data.get("erledigt") or data.get("schritte") == []):
            try:
                w.tick()
            except OSError:
                pass
        w.neustart(); w.tick(3)
        assert [t["quantity"] for t in w.lose] == [1.1, 1.2] and w.b.nr == 2, w.lose
    with zwei_etfs() as w:                             # 1,2 + 1,4 ist im Rechner ein Hauch weniger als 2,6: Das ist nichts Fremdes im Depot
        kaeufe(w, 0.12, 0.26); depot_nennt(w, current_price=0.0); w.tick(5)
        assert w.broker == 2.6 and not w.sperre.exists() and not meldung("unbekannte Stücke"), (w.broker, MELDUNGEN)
    print("OK 131: Rechenreste hinterlassen keine leeren Eintraege im Journal")


def test_132_zweiter_verkauf_gleicht_dem_ersten():
    """Der Bot verkauft 2,5 seiner 5 Stueck. Die Antwort geht verloren, am Depot sieht er aber, dass es geklappt hat, und bucht. Eine Minute
    spaeter will der Kill-Switch die anderen 2,5 verkaufen, diese Order kommt nie an. In der Order-Historie steht ein passender Verkauf:
    Das ist der erste, nicht der zweite. Auch dann, wenn die Historie den ersten erst zeigt, nachdem er schon gebucht ist."""
    for spaet in (0.0, 100.0):
        with zwei_etfs() as w:
            Zwei.soll = {ETF: 0.5, ETF2: 0.0}; w.tick(3); Zwei.soll = {ETF: 0.25, ETF2: 0.0}
            w.b.plan, w.b.historie_nach = ["unklar_da", "unklar_weg"], spaet; w.am("2027-01-13 10:00"); w.tick(abstand=5)
            zu, fehler, _ = druecken(w)
            assert w.b.nr == 3 and w.verkauft() == [(2.5, 100.0)] and w.journal == vom_bot(w) == 2.5, (spaet, w.verkauft(), w.orders)
            assert not zu and any("2.5 Stück ist schon unterwegs" in f for f in fehler), (spaet, zu, fehler)
            w.neustart(); w.tick(16); morgen(w)
            assert w.journal == vom_bot(w) == 2.5 and w.zustand["notverkauf"] == [], (spaet, w.journal, w.orders, w.zustand)
    print("OK 132: ein schon gebuchter Verkauf gilt nicht als Beleg fuer den naechsten")


def test_133_kill_und_das_depot_kommt_zweimal_leer_an():
    """Der Bot verkauft den einen ETF, die Order wartet noch. Der Kill-Switch verkauft den anderen, der geht sofort durch. Danach kommen
    Depot und offene Orders fuenf Sekunden lang leer an. Zwei leere Blicke beweisen nichts: Der erste Verkauf gilt weiter als unterwegs
    und wird erst gebucht, wenn er ausgefuehrt ist."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.4, ETF2: 0.3}; w.tick(4); Zwei.soll = {ETF: 0.0, ETF2: 0.3}; w.b.plan = ["wartet"]; w.am("2027-01-13 10:00")
        senden, depot, liste, leer_bis = w.b.place_market_order, w.b.get_portfolio, w.b.get_open_orders, [Uhr.jetzt]

        def dann_leer(*a):
            leer_bis[0] = Uhr.jetzt + timedelta(seconds=5)
            return senden(*a)
        w.b.place_market_order = dann_leer
        w.b.get_portfolio = lambda: depot() if Uhr.jetzt >= leer_bis[0] else []
        w.b.get_open_orders = lambda: liste() if Uhr.jetzt >= leer_bis[0] else []
        zu, fehler, _ = druecken(w)
        assert zu == [TK2] and w.verkauft() == [(3.0, 100.0)] and w.journal == 4.0, (zu, w.verkauft(), w.journal)
        assert len(fehler) == 1 and fehler[0].startswith(f"{TK}: Verkauf von 4 Stück ist schon unterwegs"), fehler
        Zwei.soll = {ETF: 0.0, ETF2: 0.0}; w.neustart(); w.b.ausfuehren(); w.tick(3)
        assert not w.lose and w.b.nr == 4 and sorted(w.verkauft()) == [(3.0, 100.0), (4.0, 100.0)], (w.lose, w.verkauft(), w.orders)
    print("OK 133: zweimal leer angekommen -> noch nicht verkauft")


def test_134_zwei_gleich_grosse_notverkaeufe_und_ein_mensch():
    """Der Bot haelt von zwei ETFs je 4 Stueck, der Mensch auch. Der Kill-Switch verkauft die 8 des Bots, die Antworten gehen verloren. Das
    Depot zeigt es erst zwei Minuten spaeter, die Order-Historie nie. Inzwischen verkauft der Mensch von jedem eines seiner eigenen. Der
    Bot haelt beide Titel auseinander und bucht beide Verkaeufe."""
    with zwei_etfs() as w:
        def eigene(stueck):
            (w.ordner / "eigene_bestaende.json").write_text(json.dumps({TK: stueck, TK2: stueck}), encoding="utf-8")
        Zwei.soll = {ETF: 0.4, ETF2: 0.4}; w.tick(4); w.b.pos = {TK: (8.0, 100.0), TK2: (8.0, 100.0)}; eigene(4.0)
        w.b.plan, w.b.depot_nach, w.b.historie_nach = ["unklar_da", "unklar_da"], 120.0, 1e12; druecken(w)
        assert w.orders[2:] == [-4.0, -4.0] and len(w.lose) == 2, (w.orders, w.lose)
        w.b.depot_nach = w.b.historie_nach = 0.0; w.b.mensch(TK, -1.0); w.b.mensch(TK2, -1.0); eigene(3.0)
        w.s["strategy_mode"] = "swing"; w.neustart(); w.tick(16); morgen(w)                  # nur klaeren, nichts Neues senden
        assert not w.lose and w.verkauft() == [(4.0, 100.0)] * 2 and w.zustand["notverkauf"] == [], (w.lose, w.verkauft(), w.zustand)
    print("OK 134: zwei gleich grosse Verkaeufe in zwei ETFs werden nicht verwechselt")


def test_135_bot_haengt_nach_einem_teilverkauf():
    """Im Depot liegen 0,004 Stueck weniger als im Journal. Der Bot hat gerade zwei Drittel verkauft und haengt dann, gebucht ist noch
    nichts. Der Kill-Switch wartet nicht auf ihn und verkauft den ganzen Rest, der da ist."""
    w = halten("mitte"); w.b.erlaubt = w.b.gelernt = 3; w.b.pos[TK] = (4.996, 100.0); w.b.plan = ["unklar_da"]; w.tick()
    assert w.orders == [5.0, -3.333] and w.journal == 5.0, (w.orders, w.journal)
    with bot_haengt(w):
        druecken(w)
    assert w.b.nr == 3 and w.broker == 0.0, (w.orders, w.broker)
    print("OK 135: haengt der Bot nach einem Teilverkauf, geht trotzdem der ganze Rest raus")


def test_136_depot_hinkt_beim_zweiten_verkauf():
    """Der Mensch verkauft zweimal ein Stueck des Bots. Die Order-Historie zeigt beide, das Depot den zweiten erst fuenf Minuten spaeter. So lange
    wartet der Bot, auch wenn er gerade alles verkaufen will. Dann traegt er beide aus, ohne nach dem zweiten zu fragen, und verkauft genau die
    uebrigen 3."""
    for ziel, rest in (("hoch", 3.0), ("tief", 0.0)):
        w = halten(ziel); w.b.mensch(TK, -1.0); w.b.depot_nach = 300.0; w.b.mensch(TK, -1.0); w.b.depot_nach = 0.0; w.tick(4)
        assert w.journal == 5.0 and w.b.nr == 1 and not MELDUNGEN, (ziel, w.journal, w.orders, MELDUNGEN)
        w.tick(16)
        assert (2.0, 100.0) in w.verkauft() and w.journal == w.broker == rest, (ziel, w.journal, w.verkauft(), w.orders)
        assert not w.zustand.get("frage") and not meldung("Bestand in"), (ziel, MELDUNGEN)
    print("OK 136: das Depot hinkt nach -> beide Verkaeufe von Hand werden gebucht, sobald es sie zeigt")


def test_137_eigenes_stueck_teurer_verkauft():
    """Der Mensch kauft ein Stueck fuer sich, verkauft es zu 110 Euro wieder und verkauft dann 2 Stueck des Bots zu 95 Euro: Im Journal
    steht nur der Verkauf dieser beiden, mit ihrem Kurs."""
    w = halten(); w.b.mensch(TK, 1.0)
    for kurs, menge in ((110.0, -1.0), (95.0, -2.0)):
        Boerse.kurs = kurs; w.b.mensch(TK, menge)
    w.tick(4)
    assert w.verkauft() == [(2.0, 95.0)] and w.journal == 3.0, (w.verkauft(), w.journal)
    print("OK 137: eigenes Stueck gekauft und verkauft -> im Journal nur der Verkauf der Stuecke des Bots")


def test_138_kill_ohne_journal_mitten_im_kauf():
    """Der Bot hat 1,66 Stueck und kauft 3,34 dazu. Die Order wartet noch, da geht journal.db kaputt. Kaum ist sie ausgefuehrt, drueckt jemand
    den Kill-Switch: Er verkauft alle 5. Ist das Journal nach dem Neustart wieder da, bucht der Bot Kauf und Verkauf genau einmal. Die 4 Stueck des
    Menschen bleiben auch beim naechsten Verkaufssignal liegen."""
    w = aufstocken(); w.b.plan = ["wartet"]; w.tick(); mensch(w, 4.0)
    with journal_unlesbar():
        w.b.ausfuehren(); druecken(w)
    assert w.orders[-1] == -5.0 and w.b.nr == 3 and w.broker == 4.0, w.orders
    w.neustart(); w.tick(3)
    assert not w.lose and round(sum(q for q, _ in w.verkauft()), 6) == 5.0, (w.lose, w.verkauft())
    Boerse.lage = "tief"; w.am("2027-01-14 10:00", 3)
    assert w.b.nr == 3 and w.broker == 4.0, w.orders
    print("OK 138: Kill-Switch ohne Journal, waehrend ein Kauf ausgefuehrt wird -> spaeter alles genau einmal gebucht")


def test_139_kill_ohne_journal_und_ohne_kurs():
    """Im Depot liegen die 5 Stueck des Bots und 4 eigene des Menschen. Der hat eben 2 vom Bot verkauft, da startet der Bot neu, journal.db
    ist kaputt, und das Depot nennt keinen Kurs. Der Kill-Switch verkauft die 3, die vom Bot noch da sind. Die fehlenden 2 holt er sich
    nicht vom Menschen, auch wenn das Depot seinen Verkauf erst spaeter zeigt als die Historie. Fehlt nichts, meldet er auch nichts, obwohl
    1,1 und 2,2 Stueck beim Rechnen einen Hauch mehr als 3,3 ergeben."""
    w = mit_eigenen(halten()); w.b.mensch(TK, -2.0); w.neustart(); depot_nennt(w, current_price=0.0); w.b.depot_nach = 20.0
    with journal_unlesbar():
        zu, fehler, _ = druecken(w)
    assert w.orders == [5.0, -2.0, -3.0] and w.broker == 4.0, (w.orders, w.broker, fehler)
    assert not zu and any("2 Stück sind NICHT verkauft" in f for f in fehler), (zu, fehler)
    w = Welt(660.0); w.tick(); Boerse.lage = "hoch"; w.am("2027-01-13 10:00", 2)
    assert [t["quantity"] for t in w.lose] == [1.1, 2.2] and w.zustand["bestand"][TK] > 3.3, w.zustand
    w.neustart(); depot_nennt(w, current_price=0.0)
    with journal_unlesbar():
        _, fehler, _ = druecken(w)
    assert w.broker == 0.0 and not any("NICHT verkauft" in f for f in fehler), (w.orders, fehler)
    print("OK 139: Kill-Switch ohne Journal und ohne Kurs -> die Stuecke des Menschen bleiben")


def test_140_verkauft_und_der_mensch_kauft():
    """Der Bot verkauft seine 5 Stueck zu 100 Euro, die Antwort geht verloren, und die Order-Historie zeigt den Verkauf nie. Der Mensch
    kauft gleich danach 8 Stueck zu 101 Euro vom selben Geld. Ins Journal gehoert der Kurs vor dem Verkauf: Aus Kontostand und
    Durchschnittskurs laesst er sich jetzt nicht mehr ausrechnen."""
    w = verschollen(halten("tief"), "unklar_da"); Boerse.kurs = 101.0; w.b.mensch(TK, 8.0); w.tick(14); morgen(w)
    assert w.verkauft() == [(5.0, 100.0)] and not w.lose and w.broker == 8.0, (w.verkauft(), w.journal, w.broker)
    print("OK 140: der Kauf eines Menschen verfaelscht nicht den Kurs des Verkaufs")


def test_141_rest_bleibt_liegen_und_das_depot_kommt_leer_an():
    """Der Bot haelt 100,15 Stueck, Trading 212 nimmt aber nur noch eine Nachkommastelle an. Beim Kill-Switch kommt das Depot einmal leer an,
    dann geht der Verkauf durch: 100,1 Stueck. Die uebrigen 0,05 sind 5 Euro wert. Sie bleiben im Journal, und der Mensch erfaehrt davon."""
    w = halten(bar=20030.0); senden = w.b.place_market_order

    def danach_wieder_da(*a):
        w.b.stoerung = False
        return senden(*a)
    w.b.erlaubt, w.b.stoerung, w.b.place_market_order = 1, True, danach_wieder_da
    zu, fehler, _ = druecken(w)
    assert w.orders == [100.15, -100.1] and w.journal == 0.05, (w.orders, w.journal)
    assert not zu and len(fehler) == 1 and "0.05 Stück sind NICHT verkauft" in fehler[0], (zu, fehler)
    print("OK 141: ein Rest, der sich nicht verkaufen laesst, wird nicht als verkauft gebucht")


def test_142_mensch_verkauft_waehrend_der_notverkauf_wartet():
    """Der Bot haelt 5 Stueck, der Mensch 4 eigene. Er hat gerade 2 vom Bot verkauft, da drueckt jemand den Kill-Switch. Der verkauft die
    uebrigen 3, die Order wartet noch, und der Mensch verkauft auch noch ein eigenes. Das Depot hat sich also bewegt, ein zweiter Verkauf
    traefe aber die Stuecke des Menschen."""
    w = mit_eigenen(halten()); w.b.mensch(TK, -2.0); senden = w.b.place_market_order

    def dann_der_mensch(*a):
        ergebnis = senden(*a)
        w.b.mensch(TK, -1.0)
        return ergebnis
    w.b.plan, w.b.place_market_order = ["wartet"], dann_der_mensch
    zu, fehler, _ = druecken(w)
    assert w.b.nr == 2 and [z["order"]["quantity"] for z in w.b.offen] == [-3.0], (w.b.nr, w.b.offen)
    assert not zu and any("Verkauf von 3 Stück ist schon unterwegs" in f for f in fehler), (zu, fehler)
    print("OK 142: solange der Notverkauf wartet, kommt kein zweiter")


def test_143_zu_wenig_im_depot_und_das_journal_klemmt():
    """Im Depot liegen 0,1 von 100 Stueck weniger, als im Journal stehen. Das laesst sich gerade nicht beschreiben, oder es ist gleich nach
    einem Neustart gar nicht lesbar. Der Kill-Switch verkauft, was da ist. Fuer die 0,1 Stueck, die es nicht gibt, sendet er nichts mehr.
    Er nennt sie nur, es geht um 10 Euro."""
    for unlesbar in (True, False):
        w = halten(bar=20000.0); w.b.pos[TK] = (99.9, 100.0)
        if unlesbar:
            w.neustart()
        else:
            depot_nennt(w, current_price=0.0)
        with journal_unlesbar() if unlesbar else journal_gesperrt():
            zu, fehler, _ = druecken(w)
        assert w.orders == [100.0, -99.9] and w.b.nr == 2, (unlesbar, w.orders, w.b.nr)
        assert not zu and any("0.1 Stück sind NICHT verkauft (nicht im Depot zu sehen)" in f for f in fehler), (unlesbar, zu, fehler)
    print("OK 143: fuer Stuecke, die es nicht gibt, sendet der Kill-Switch keine Order")


def test_144_zweiter_notverkauf_nur_halb_ausgefuehrt():
    """Der Bot haelt 2 Stueck und hat eben 4 nachgekauft, das Depot zeigt es noch nicht. Der Kill-Switch verkauft erst die 2, dann die 4.
    Davon fuehrt Trading 212 nur die Haelfte aus. Jetzt liegen wieder genau 2 im Depot, wie ganz am Anfang: Auch die verkauft er noch.
    Bei einem kleinen Konto geht es mit einem Zehntel davon genauso."""
    for stueck in (2.0, 0.2):
        w = nachgekauft(bar=stueck * 600); w.b.plan = ["ok", "teil"]; zu, fehler, _ = druecken(w)
        assert [round(q, 6) for q in w.orders] == [stueck, 2 * stueck, -stueck, -stueck, -stueck], (stueck, w.orders, fehler)
        assert w.broker == 0.0 and not w.lose and zu == [TK] and not fehler, (stueck, zu, fehler)
    print("OK 144: der Rest einer halb ausgefuehrten Order geht auch noch raus")


def test_145_zwei_notverkaeufe_nur_einer_vergessen():
    """Der Kill-Switch verkauft bei voller Platte 2,5 von 5 Stueck, mehr nimmt Trading 212 nicht an, und das Programm endet. Nach dem
    Neustart drueckt der Mensch noch einmal, waehrend die Order-Historie ausfaellt. Der Rest geht zu 95 Euro raus und wird gebucht. Beim
    naechsten Start traegt der Bot nur den ersten Verkauf nach, mit dessen Kurs. Den zweiten kennt er schon."""
    w = halten(); vergessen(w, "teil", *["abgelehnt"] * 9); Boerse.kurs = 95.0; w.b.historie_weg = True; druecken(w)
    assert w.orders == [5.0, -2.5, -2.5] and w.journal == 2.5 and w.verkauft() == [(2.5, 95.0)], (w.orders, w.verkauft())
    w.b.historie_weg = False; w.neustart(); Boerse.lage = "tief"; w.tick(4)
    assert not w.lose and sorted(w.verkauft()) == [(2.5, 95.0), (2.5, 100.0)] and len(w.orders) == 3, (w.verkauft(), w.orders)
    print("OK 145: nachgetragen wird der vergessene Verkauf, nicht der bekannte")


def test_146_aktiensplit_und_fehlbestand_zugleich():
    """Ueber Nacht gab es beim einen ETF einen Aktiensplit, und der Mensch hat vom anderen ein Stueck des Bots verkauft. Von dem soll der Bot
    heute alles verkaufen. Er passt das Journal an den Split an, verkauft aber noch nichts: Sonst ginge ein Stueck des Menschen mit."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.4, ETF2: 0.3}; w.tick(4); mit_eigenen(w); w.b.mensch(TK, -1.0)
        w.b.pos[TK2] = (6.0, 50.0); Zwei.soll = {ETF: 0.0, ETF2: 0.3}; w.am("2027-01-13 10:00")
        assert w.b.nr == 2 and w.broker == 7.0 and w.journal == 4.0 + 6.0, (w.orders, w.lose)
    print("OK 146: ein Split im einen ETF verdeckt nicht, dass im anderen etwas fehlt")


def test_147_order_wird_mitten_im_nachsehen_ausgefuehrt():
    """Zwei ETFs: Der erste wird verkauft, vom Erloes wird der zweite gekauft. Der Verkauf wartet und wird ausgefuehrt, gleich nachdem der Bot
    Kontostand und Depot gelesen hat. Den Kauf rechnet er erst im naechsten Durchlauf, mit dem Geld aus dem Verkauf."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.9, ETF2: 0.0}; w.tick(3); Zwei.soll = {ETF: 0.0, ETF2: 0.9}; w.b.plan = ["wartet"]; w.am("2027-01-13 10:00", 3)
        liste = w.b.get_open_orders

        def gerade_ausgefuehrt():
            w.b.ausfuehren()
            return liste()
        w.b.get_open_orders = gerade_ausgefuehrt; w.tick(4)
        assert [(o["ticker"], o["stueck"]) for o in w.b.orders] == [(TK, 9.0), (TK, -9.0), (TK2, 9.0)], w.b.orders
    print("OK 147: nach einem Verkauf wird mit dem neuen Kontostand gerechnet")


def test_148_ziel_ueberlebt_den_neustart():
    """Am Morgen steht das Ziel fuer heute fest, der Kurs des ETF ist aber zu alt zum Kaufen. Der Bot startet neu, und jetzt fehlen bei Yahoo
    die Schlusskurse des Nasdaq. Das Ziel vom Morgen gilt weiter: Sobald es einen frischen Kurs gibt, kauft er."""
    w = Welt(); Boerse.kursalter = 120; w.tick()
    assert not w.orders
    w.neustart(); Boerse.kursalter, Boerse.datenstand = 15, date(2027, 1, 8); w.tick()
    assert w.orders == [1.66], (w.orders, MELDUNGEN)
    print("OK 148: das Ziel von heute gilt auch nach einem Neustart")


def test_149_reserve_aus_den_einstellungen():
    """In den Einstellungen stehen 2 % Reserve, und der Bot soll alles anlegen. Von 100.000 Euro bleiben genau 2.000 uebrig. Lehnt Trading 212
    den Kauf ab, versucht er es mit 1 % weniger."""
    for plan, erwartet in (([], 980.0), (["abgelehnt"], 970.0), (["abgelehnt"] * 2, 960.0)):
        w = Welt(bar=100000.0, etf_einsatz_pct=100.0, cash_safety_buffer_pct=2.0); Boerse.lage = "hoch"; w.b.plan = plan; w.tick(4)
        assert w.orders == [erwartet], (erwartet, w.orders)
    print("OK 149: die Reserve aus den Einstellungen gilt genau")


def test_150_kurssprung():
    """Der Kurs des ETF springt um 3 oder 5 %. Das kann ein Datenfehler bei Yahoo sein, und aus dem Kurs folgt die Stueckzahl. Der Bot kauft
    erst, wenn drei der letzten fuenf Kerzen den neuen Kurs zeigen, also nach rund einer Viertelstunde."""
    for neu in (103.0, 105.0):
        w = Welt()
        for kerzen in (1, 2, 3):
            Boerse.kerzen = [100.0] * 8 + [neu] * kerzen; w.tick(5)
            assert len(w.orders) == (kerzen == 3), (neu, kerzen, w.orders)
    print("OK 150: ein Kurssprung gilt erst, wenn drei Kerzen ihn zeigen")


def test_151_freigabe_gilt_auch_nach_dem_neustart():
    """Ein Mensch hat 2 der 5 Stueck verkauft, die Order-Historie zeigt es erst nach einer Viertelstunde. Der Bot hat bis dahin schon
    gefragt. Jetzt traegt er den Verkauf aus und will erst nach Freigabe wieder kaufen. Gleich danach startet er neu: Die Sperre bleibt."""
    w = halten(); w.b.historie_nach = 900.0; w.b.mensch(TK, -2.0); w.tick(12)
    assert w.zustand["frage"] == TK and not w.verkauft(), w.zustand
    for _ in range(9):
        if not w.verkauft():
            w.tick()
    w.neustart(); w.tick(3)
    assert w.orders == [5.0, -2.0] and w.journal == 3.0 and w.sperre.exists(), (w.orders, w.journal, w.sperre.exists())
    assert meldung("Der Bot kauft erst nach Freigabe wieder"), MELDUNGEN
    print("OK 151: die Sperre nach einem Verkauf von Hand ueberlebt den Neustart")


def test_152_rechner_im_ruhezustand():
    """Ein Teilverkauf wartet bei Trading 212, seine Nummer kennt der Bot nicht (Antwort verloren). Da geht der Rechner fuer eine halbe
    Stunde in den Ruhezustand. Beim Aufwachen ist der Verkauf gerade ausgefuehrt, Depot und Historie zeigen es erst nach zwei Minuten. Der
    Bot entscheidet nicht nach dem ersten Blick, es geht kein zweiter Verkauf raus."""
    w = mit_eigenen(halten("mitte")); w.b.plan = ["unklar_wartet"]; w.tick(6)
    Uhr.weiter(1800); w.b.depot_nach = w.b.historie_nach = 110.0; w.b.ausfuehren(); w.tick(5)
    assert w.b.nr == 2 and w.journal == 1.67 and w.broker == 5.67 and w.verkauft() == [(3.33, 100.0)], (w.orders, w.journal)
    print("OK 152: nach dem Ruhezustand entscheidet nicht der erste Blick")


# ================================================================ Der Bot wartet auf eine Antwort oder eine Freigabe
def test_153_sperrdatei_laesst_sich_nicht_schreiben():
    """Ein Mensch hat 2 der 5 Stueck des Bots verkauft, und der will erst nach Freigabe wieder kaufen. Die Sperrdatei laesst sich gerade nicht
    schreiben (in einem Editor offen). Auch nach einem Neustart kauft er die 2 nicht zurueck, und die Anzeige sagt, warum. Sobald es geht,
    schreibt er die Datei. Loescht der Mensch sie, kauft er wieder."""
    w = halten()
    with platte_voll(lambda path, data: path.name == "order_unklar.json"):
        w.b.mensch(TK, -2.0); w.tick(5)
        assert w.journal == 3.0 and not w.sperre.exists() and "Käufe ruhen" in w.anzeige()["reason"], (w.journal, w.anzeige())
        MELDUNGEN.clear(); w.neustart(); w.tick()
        assert "Käufe ruhen (ein Verkauf von Hand ist noch nicht freigegeben)" in w.anzeige()["reason"], w.anzeige()
        w.tick(2)
    w.tick(3)
    assert w.orders == [5.0, -2.0] and w.sperre.exists() and sum("Käufe bleiben gesperrt" in titel for titel, _ in MELDUNGEN) == 1, (w.orders, MELDUNGEN)
    w.sperre.unlink(); w.tick(3)
    assert w.orders[2:] == [2.0] and not w.sperre.exists() and not w.zustand["freigabe"], (w.orders, w.zustand)
    print("OK 153: ohne Freigabe kein Rueckkauf, auch wenn sich die Sperrdatei nicht schreiben liess")


def test_154_zwei_verkaeufe_von_hand_eine_freigabe():
    """Ein Mensch verkauft von beiden ETFs des Bots je ein Stueck. Zu beiden kommt eine Meldung, und der Bot kauft keines zurueck, auch nicht
    nach einem Neustart. Der Mensch loescht die Sperrdatei einmal: Das gilt fuer beide."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.4, ETF2: 0.3}; w.tick(4)
        w.b.mensch(TK, -1.0); w.b.mensch(TK2, -1.0); MELDUNGEN.clear(); w.am("2027-01-13 10:00", 6)
        w.neustart(); w.tick(3)
        assert meldung(f"{TK} von Hand verkauft") and meldung(f"{TK2} von Hand verkauft") and len(w.b.orders) == 4, (w.b.orders, MELDUNGEN)
        w.sperre.unlink(); w.tick(4)
        assert sorted((o["ticker"], round(o["stueck"], 6)) for o in w.b.orders[4:]) == [(TK2, 1.0), (TK, 1.0)] and not w.sperre.exists(), w.b.orders
    print("OK 154: zwei Verkaeufe von Hand, eine Freigabe")


def gefragt(w, verkauft=2.0, gekauft=0.0):
    """Der Mensch haelt 4 eigene Stuecke desselben ETF. Er verkauft welche, eigene oder die des Bots, das weiss nur er. gekauft: So viele hat
    er danach noch gekauft und nicht eingetragen. Der Bot fragt nach und wartet auf die Antwort."""
    mensch(mit_eigenen(w), -verkauft); w.tick(2)
    if gekauft:
        mensch(w, gekauft)
    w.tick(10)
    assert w.zustand["frage"] == TK and w.sperre.exists(), w.zustand
    return w


def test_155_frage_offen_und_alles_soll_raus():
    """Dem Bot fehlen 2 von 5 Stueck. Er hat gefragt, der Mensch hat noch nicht geantwortet, und heute soll alles verkauft werden. Der Bot
    verkauft die 3, die sicher ihm gehoeren. Sagt der Mensch, es waren seine eigenen, kommen am selben Tag die uebrigen 2 dran. Sagt er, es waren
    die des Bots, ist das Journal danach leer. Hat er inzwischen selbst welche gekauft und nicht eingetragen, bleiben auch die liegen."""
    for gekauft in (0.0, 1.5):
        for antwort in ("meine", "die des Bots"):
            w = gefragt(halten("tief"), gekauft=gekauft); w.tick(3)
            assert vom_bot(w) == 2.0 and w.b.orders[-1]["stueck"] == -3.0, (gekauft, w.orders)
            if antwort == "meine":
                w.eigene(2.0 + gekauft)
            else:
                w.eigene(4.0 + gekauft); w.sperre.unlink()
            w.tick(5)
            assert w.journal == 0.0 and vom_bot(w) == (0.0 if antwort == "meine" else 2.0), (gekauft, antwort, w.journal, w.orders)
            assert w.broker == (2.0 if antwort == "meine" else 4.0) + gekauft and not w.sperre.exists(), (gekauft, antwort, w.broker)
    print("OK 155: solange die Frage offen ist, verkauft der Bot nur, was sicher seins ist")


def test_156_frage_offen_und_ein_teil_soll_raus():
    """Dasselbe, wenn nur ein Teil verkauft werden soll: Der Bot rechnet mit seinen 3 sicheren Stuecken. Nach der Antwort (es waren eigene des
    Menschen) rechnet er am selben Tag neu, und am Ende ist genauso viel verkauft wie ohne die Frage. Ist dabei nichts zu verkaufen, sondern
    zu kaufen, wartet er: Die Anzeige sagt, dass der Bestand unklar ist."""
    w = gefragt(halten("mitte")); w.tick(3)
    assert w.b.orders[-1]["stueck"] == -1.66 and vom_bot(w) == 3.34, w.orders          # 500 Euro und 3 Stueck: ein Sechstel davon bleibt
    w.eigene(2.0); w.tick(4)
    assert w.b.orders[-1]["stueck"] == -1.67 and vom_bot(w) == w.journal == 1.67 and w.broker == 3.67, w.orders
    w = gefragt(halten("hoch")); w.tick(3)
    assert "Käufe ruhen" in w.anzeige()["reason"] and "Bestand unklar" in w.anzeige()["reason"] and vom_bot(w) == 5.0, (w.anzeige(), w.orders)
    print("OK 156: ein Teilverkauf rechnet mit den sicheren Stuecken und nach der Antwort neu")


def test_157_frage_offen_ohne_historie():
    """Der Bot weiss nur aus der Order-Historie, ob der Mensch inzwischen eigene Stuecke dazugekauft hat. Ist sie nicht abrufbar, oder stehen
    dort nur noch andere, neuere Orders, verkauft er nichts. Ist sie wieder da, verkauft er. Was der Mensch gekauft und eingetragen hat, als
    noch alles stimmte, zaehlt nicht noch einmal ab."""
    w = halten("tief"); w.b.historie_weg = True; gefragt(w); w.tick(5)
    assert vom_bot(w) == 5.0, w.orders
    w.b.historie_weg = False; w.tick(3)
    assert vom_bot(w) == 2.0, w.orders
    w = halten("tief"); mit_eigenen(w); mensch(w, -2.0)
    w.b.historie += [w.b._zeile(f"hand{i}", "AAPL_US_EQ", 1.0, "FILLED", 1.0, 200.0) for i in range(100, 150)]; w.tick(16)
    assert w.zustand["frage"] == TK and vom_bot(w) == 5.0, w.orders
    w = halten("tief"); Uhr.stelle("2027-01-13 07:30"); mensch(w, 4.0); w.eigene(4.0); w.tick(20)
    mensch(w, -2.0); w.am("2027-01-13 10:00", 14)
    assert w.zustand["frage"] == TK and vom_bot(w) == 2.0, w.orders
    print("OK 157: ohne vollstaendige Historie wird bei offener Frage nichts verkauft")


# ================================================================ Wessen Order war das?
def nach_der_naechsten_order(w, was):
    """`was` passiert direkt nach der naechsten Order des Bots."""
    echt = w.b.place_market_order

    def senden(t, q):
        w.b.place_market_order = echt
        try:
            return echt(t, q)
        finally:
            was()
    w.b.place_market_order = senden


def test_158_mensch_kauft_genauso_viel():
    """Trading 212 nimmt den Kauf ueber 1,66 Stueck an und verwirft ihn gleich wieder, oder er wartet noch. In derselben Minute kauft ein
    Mensch genau 1,66 Stueck. Im Depot sieht das aus wie der Kauf des Bots, aber die Order-Historie und die offenen Orders wissen es besser:
    Ins Journal kommt nur, was der Bot wirklich gekauft hat."""
    w = Welt(); w.b.plan = ["storniert"]; nach_der_naechsten_order(w, lambda: mensch(w, 1.66)); w.tick(7)
    assert w.journal == vom_bot(w) == 0.0 and w.sperre.exists(), (w.journal, w.orders)          # unbekannte Stuecke
    w.eigene(1.66); w.tick(3)
    assert w.journal == vom_bot(w) == 1.66 and w.broker == 3.32, (w.journal, w.orders)
    w = Welt(); w.b.plan = ["wartet"]; nach_der_naechsten_order(w, lambda: mensch(w, 1.66)); w.tick(4)
    assert w.journal == 0.0 and meldung("wartet noch"), (w.journal, MELDUNGEN)
    w.eigene(1.66); w.b.ausfuehren(); w.tick(3)
    assert w.journal == vom_bot(w) == 1.66 and w.b.nr == 1, (w.journal, w.orders)
    print("OK 158: die Stuecke eines Menschen haelt der Bot nicht fuer seine")


def test_159_historie_zeigt_erst_einen_teil():
    """Eine Order wird in zwei Schritten ausgefuehrt. Das Depot zeigt schon alles, die Historie erst die erste Haelfte: Gebucht wird alles.
    Anders, wenn Trading 212 nur die Haelfte verkauft hat und das Depot gleich danach leer ankommt: Verkauft ist die Haelfte, der Rest geht
    noch einmal raus."""
    w = Welt(); echt = w.b.get_order_history

    def erst_die_haelfte(*a, **k):
        return {"items": [{"order": {**z["order"], "filledQuantity": 0.83}, "fill": {**z["fill"], "quantity": 0.83}} for z in echt(*a, **k)["items"]]}
    w.b.get_order_history = erst_die_haelfte; w.tick(2)
    assert w.journal == 1.66 and w.b.nr == 1, (w.journal, w.orders)
    w = halten("tief"); w.b.plan = ["teil"]; nach_der_naechsten_order(w, lambda: setattr(w.b, "stoerung", True)); w.tick(6)
    assert w.verkauft() == [(2.5, 100.0)] and w.b.nr == 2, (w.verkauft(), w.orders)
    w.b.stoerung = False; w.tick(3)
    assert w.verkauft() == [(2.5, 100.0)] * 2 and not w.lose and w.broker == 0.0, (w.verkauft(), w.orders)
    print("OK 159: das Depot ist manchmal schneller als die Historie, ein leeres beweist nichts")


def test_160_notverkauf_vor_ostern():
    """Gruendonnerstag, 17:05 Uhr: Der Kill-Switch verkauft, die Antwort geht verloren, und die Order ist nirgends zu sehen. Karfreitag und
    Ostermontag ist die Boerse zu, also wird sie erst am Dienstag ausgefuehrt, und das zeigt Trading 212 erst eine halbe Stunde spaeter. Bis
    dahin sendet der Bot keinen zweiten Verkauf: Der traefe die 4 Stuecke des Menschen."""
    w = mit_eigenen(halten()); w.am("2027-03-25 10:00", 2); Boerse.lage = "tief"
    Uhr.stelle("2027-03-25 17:05"); w.b.plan = ["unklar_wartet"]
    with ersetzt(w.b, "get_open_orders", lambda: []):
        w.e.kill(); w.neustart()
        for tag in ("2027-03-26", "2027-03-27", "2027-03-29"):
            w.am(f"{tag} 10:00", 8)
        Uhr.stelle("2027-03-30 09:00"); w.b.depot_nach = w.b.historie_nach = 1800.0; w.b.ausfuehren(); w.am("2027-03-30 09:16", 8)
        assert w.b.nr == 2 and w.journal == 5.0, (w.orders, w.journal)
        w.am("2027-03-30 09:31", 3)
    assert w.b.nr == 2 and w.verkauft() == [(5.0, 100.0)] and w.broker == 4.0, (w.orders, w.verkauft())
    print("OK 160: ueber einen Notverkauf vor Ostern entscheidet das Depot erst nach dem naechsten Handelstag")


# ================================================================ Freigabe neben anderen Sperren
def test_161_frage_erledigt_sich_die_freigabe_fehlt_weiter():
    """Ein Mensch hat 2 der 5 Stueck des Bots verkauft, der kauft erst nach Freigabe wieder. Bevor sie kommt, verkauft der Mensch eines
    seiner 4 eigenen, ohne es einzutragen. Der Bot fragt nach. Der Mensch berichtigt die Zahl, und die Frage ist erledigt. Die Freigabe fehlt
    aber immer noch: Der Bot kauft nichts zurueck, bis der Mensch die Sperrdatei loescht."""
    w = halten(); mensch(w, -2.0); w.tick(5)
    assert w.journal == 3.0 and w.sperre.exists()
    mit_eigenen(w); w.tick(2); mensch(w, -1.0); w.tick(12)
    assert w.zustand["frage"] == TK, w.zustand
    w.eigene(3.0); w.tick(4)
    assert w.zustand["frage"] is None and w.sperre.exists() and "außerhalb des Bots verkauft" in w.sperre.read_text(encoding="utf-8"), MELDUNGEN
    assert w.b.nr == 1, w.orders
    w.sperre.unlink(); w.tick(3)
    assert w.b.nr == 2 and w.journal == 4.0 and not w.sperre.exists(), w.orders          # der halbe Kontostand, der ist kleiner als vorher
    print("OK 161: erledigt sich eine Frage, fehlt die Freigabe von vorher immer noch")


def test_162_verkauf_von_hand_neben_einem_unklaren_kauf():
    """Der Bot lief vorher im Swing-Modus, und dort ist der Ausgang eines Kaufs noch offen: Dafuer gibt es schon eine Sperrdatei. Jetzt
    verkauft ein Mensch 2 der 5 Stueck des ETF. Klaert sich der andere Kauf, loescht der Bot dessen Sperre selbst. Das ist keine Freigabe: Die
    Sperre fuer den ETF kommt nach, und er kauft nichts zurueck. Auch wenn das Programm endet, gleich nachdem er den Verkauf eingetragen
    hat."""
    for neustart in (False, True):
        w = halten(); w.e._kaufsperre_setzen("AAPL_US_EQ", "Antwort verloren"); mensch(w, -2.0)
        while w.journal == 5.0:
            w.tick()
        if neustart:
            w.neustart()
        w.tick(3)
        assert w.journal == 3.0 and "Antwort verloren" in w.sperre.read_text(encoding="utf-8")
        w.e._kaufsperre_loesen(); w.tick(4)
        assert w.sperre.exists() and TK in w.sperre.read_text(encoding="utf-8") and w.orders == [5.0, -2.0], w.orders
        w.sperre.unlink(); w.tick(3)
        assert w.b.nr == 2 and w.journal == 4.0 and not w.sperre.exists(), w.orders
    print("OK 162: der Bot loest seine eigene Sperre, das ist keine Freigabe fuer einen Verkauf von Hand")


def test_163_eine_freigabe_genuegt():
    """In einem Titel der Watchlist liegen Aktien, die der Bot nicht kennt, deshalb kauft er nichts. Dann verkauft ein Mensch 2 der 5 Stueck
    des ETF. In der Sperrdatei steht jetzt der Verkauf. Der Mensch traegt die Aktien als seine ein und loescht die Datei einmal: Das genuegt,
    der Bot kauft wieder. Auch wenn sie sich erst abends schreiben liess und das Programm gleich nach der Freigabe endet."""
    w = halten(); w.b.pos["AAPL_US_EQ"] = (3.0, 100.0)
    w.e.watchlist_getter = lambda: [{"t212_ticker": "AAPL_US_EQ", "yf_symbol": "AAPL", "market": "US"}]; w.tick(3)
    assert "AAPL_US_EQ" in w.sperre.read_text(encoding="utf-8")
    mensch(w, -2.0); w.tick(5)
    assert w.journal == 3.0 and f"In {TK} wurden 2 Stück" in w.sperre.read_text(encoding="utf-8"), w.sperre.read_text(encoding="utf-8")
    (w.ordner / "eigene_bestaende.json").write_text(json.dumps({"AAPL_US_EQ": 3.0}), encoding="utf-8")
    w.sperre.unlink(); w.tick(2); morgen(w, 2)
    assert w.b.nr == 2 and not w.sperre.exists(), (w.orders, MELDUNGEN)
    w = halten()
    with platte_voll(lambda path, data: path.name == "order_unklar.json"):
        mensch(w, -2.0); w.tick(5)
    w.am("2027-01-13 18:00")
    assert w.sperre.exists()
    with platte_voll():
        w.sperre.unlink(); w.tick()
    w.tick(); w.neustart(); w.tick(2)
    assert not w.sperre.exists(), "die Freigabe gilt schon"
    morgen(w, 2)
    assert w.b.nr == 2, w.orders
    print("OK 163: eine Freigabe genuegt")


def test_164_kill_gibt_einen_verkauf_verloren():
    """Ein Verkauf ueber 5 Stueck kam nie an, und nach 20 Minuten drueckt der Mensch den Kill-Switch. Der sendet ihn noch einmal. Der Mensch haelt
    im selben ETF 4 eigene: Zeigt Trading 212 den ersten Verkauf nur sehr spaet, waeren beide ausgefuehrt. Das steht im Bericht, auch wenn
    der zweite erst noch wartet. Drueckt er spaeter noch einmal, steht es nicht mehr dort, und ohne eigene Stuecke auch nicht. Liegt der erste
    noch offen da, sendet der Kill-Switch keinen zweiten und sagt auch das."""
    w = halten("tief"); w.b.plan = ["wartet"]; w.tick(20)
    assert "Es wird kein zweiter gesendet" in w.e.kill()["errors"][0] and w.b.nr == 2
    for eigene in (True, False):
        for wartet in (True, False):
            w = halten("tief")
            if eigene:
                mit_eigenen(w)
            w.b.plan = ["unklar_weg", "wartet" if wartet else "ok"]; w.tick(20)
            assert w.b.nr == 2
            texte = w.e.kill()["errors"]
            assert w.b.nr == 3 and any("Der Verkauf von 5 Stück von vorhin war bei Trading 212 nirgends zu finden" in t for t in texte) == eigene, texte
            assert any("schon unterwegs" in t for t in texte) == wartet and not any("kein zweiter gesendet" in t for t in texte), texte
            assert len(texte) == eigene + wartet
            w.b.ausfuehren(); Uhr.weiter(60); texte = w.e.kill()["errors"]
            assert not texte and not w.lose and w.b.nr == 3 and w.broker == (4.0 if eigene else 0.0), (texte, w.orders)
    print("OK 164: gibt der Kill-Switch einen Verkauf verloren und sendet ihn neu, sagt er es")


# ================================================================ Stueckzahl und Merken beim Senden
def test_165_ein_hauch_mehr_oder_weniger_im_depot():
    """Im Depot liegt ein halbes Hundertstel Stueck weniger oder mehr, als Journal und eigene Stuecke des Menschen ergeben (vom Runden). Soll alles
    verkauft werden, geht das nie auf Kosten des Menschen: Fehlt etwas, verkauft der Bot entsprechend weniger. Liegt mehr da, bleibt es liegen.
    Ein Nachkauf wird davon nicht kleiner."""
    for im_depot, verkauft in ((8.995, 4.99), (9.005, 5.0), (9.01, 5.0)):
        w = mit_eigenen(halten("tief")); w.b.pos[TK] = (im_depot, 100.0); w.tick(2)
        assert w.orders == [5.0, -verkauft] and w.broker >= 4.0, (im_depot, w.orders, w.broker)
    w = halten(); w.b.pos[TK] = (4.995, 100.0); w.b.bar += 1000.0; w.tick(2)
    assert w.orders == [5.0, 5.0], w.orders
    print("OK 165: ein Hauch weniger im Depot geht nicht auf Kosten des Menschen")


def test_166_neustart_direkt_nach_dem_senden():
    """Das Programm startet neu, gleich nachdem eine Order rausging. Was es ueber sie wusste, steht in der Zustandsdatei: Ihre Nummer, dann
    zaehlt der Verkauf noch am selben Tag, auch wenn die Order-Historie zwei Stunden hinterherhinkt. Dass sie gar nicht gesendet wurde, dann
    geht sie gleich noch einmal raus. Dass die Antwort fehlte, dann hebt der Bot die Kaufsperre selbst auf, sobald er den Kauf findet."""
    w = halten("tief"); w.b.historie_nach = 7200.0; w.tick(); w.neustart(); w.tick(7)
    assert w.verkauft() == [(5.0, 100.0)] and w.orders == [5.0, -5.0], (w.verkauft(), w.orders)
    w = Welt(); w.b.plan = ["nicht_gesendet"]; w.tick(); w.neustart(); w.tick(2)
    assert w.orders == [1.66] and w.journal == 1.66, w.orders
    w = Welt(); w.b.plan = ["unklar_da"]; w.tick(); assert w.sperre.exists()
    w.neustart(); w.tick(8)
    assert w.orders == [1.66] and w.journal == 1.66 and not w.sperre.exists(), (w.orders, w.journal)
    print("OK 166: nach einem Neustart weiss der Bot, was aus der letzten Order wurde")


def test_167_kleinste_order_aus_den_einstellungen():
    """swing_min_order_value steht auf 200 Euro: Ein Kauf ueber 166 Euro geht nicht raus, einer ueber 500 Euro schon."""
    w = Welt(swing_min_order_value=200.0); w.tick(2)
    assert not w.orders and meldung("Order zu klein"), (w.orders, MELDUNGEN)
    Boerse.lage = "hoch"; morgen(w, 2)
    assert w.orders == [5.0], w.orders
    print("OK 167: die kleinste Order aus den Einstellungen gilt")


# ================================================================ Noch einmal: vergessene Verkaeufe
def ohne_nummer(w):
    """Der naechste Verkauf wird ausgefuehrt, aber die Antwort geht verloren, und in der Order-Historie steht er nie. Am naechsten Handelstag
    zeigt das Depot, dass er ausgefuehrt ist. Im Journal steht er dann ohne Nummer."""
    w.b.plan, w.b.historie_nach = ["unklar_da"], 1e12; w.tick(2)
    w.b.historie_nach = 0.0; morgen(w, 12)


def test_168_gebuchte_verkaeufe_verdecken_den_vergessenen_nicht():
    """Der Bot hat einen Notverkauf vergessen und sucht nach dem Neustart in der Historie. Im Journal stehen auch andere Verkaeufe. Die
    darf er nicht dagegen aufrechnen, sonst faende er den vergessenen nicht und verkaufte dieselben Stuecke noch einmal: einen von vor dem
    letzten Kauf, einen im anderen ETF, einen, den nur der Mensch bestaetigt hat, und einen, der gleich vor dem letzten Kauf rausging."""
    w = halten("tief"); ohne_nummer(w)
    assert w.verkauft() == [(5.0, 100.0)] and w.e.journal.get_trades(1)[0]["t212_exit_order_id"] is None
    Boerse.lage = "hoch"; morgen(w, 2); mit_eigenen(w); vergessen(w); Boerse.lage = "tief"; w.tick(4)
    assert w.verkauft() == [(5.0, 100.0)] * 2 and w.b.nr == 4 and w.broker == 4.0, (w.verkauft(), w.orders)
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.4, ETF2: 0.3}; w.tick(4); Zwei.soll = {ETF: 0.4, ETF2: 0.0}; Uhr.stelle("2027-01-13 10:00"); ohne_nummer(w)
        assert w.verkauft() == [(3.0, 100.0)], w.verkauft()
        vergessen(w); Zwei.soll = {ETF: 0.0, ETF2: 0.0}; w.tick(4)
        assert not w.lose and w.b.nr == 4 and w.verkauft() == [(3.0, 100.0), (4.0, 100.0)], (w.verkauft(), w.b.nr)
    w = mit_eigenen(halten()); w.tick(); mensch(w, -2.0); w.tick(12); w.sperre.unlink(); w.tick(3)
    assert w.verkauft() == [(2.0, 100.0)] and w.journal == 3.0
    vergessen(w); Boerse.lage = "tief"; w.tick(4)
    assert sorted(w.verkauft()) == [(2.0, 100.0), (3.0, 100.0)] and not w.lose and w.b.nr == 2, (w.verkauft(), w.orders)
    w = halten(); w.b.depot_nach = w.b.historie_nach = 40.0; w.e.kill(); w.b.depot_nach = w.b.historie_nach = 0.0
    Uhr.stelle("2027-01-13 10:01"); Uhr.weiter(10); w.neustart(); w.tick(3)              # 10:01 Uhr gebucht, 10:02 Uhr kauft er schon wieder
    assert w.verkauft() == [(5.0, 100.0)] and w.journal == 5.0
    mit_eigenen(w); vergessen(w); Boerse.lage = "tief"; w.tick(4)
    assert w.verkauft() == [(5.0, 100.0)] * 2 and w.b.nr == 4 and w.broker == 4.0, (w.verkauft(), w.orders)
    print("OK 168: schon gebuchte Verkaeufe verdecken den vergessenen nicht")


def test_169_neustart_am_naechsten_tag_im_schnellen_takt():
    """Das Programm stuerzte beim Kauf ab und startet erst am naechsten Tag, im Fuenf-Sekunden-Takt. Trading 212 zeigt den Kauf anderthalb Minuten
    nach dem Start. Der Bot sieht erst zwei Minuten lang nach, bevor er ihn fuer nie angekommen haelt: Es bleibt bei einem Kauf. Das gilt auch
    beim Aufstocken."""
    for neu, orders in ((Welt, [1.66]), (aufstocken, [1.66, 3.34])):
        w = neu(); w.b.plan, w.b.depot_nach, w.b.historie_nach = ["absturz"], 86490.0, 86490.0; stirbt(w)
        Uhr.weiter(86400); w.neustart(); w.tick(40, abstand=5)
        assert w.orders == orders and w.journal == sum(orders), (w.orders, w.journal)
    print("OK 169: auch im schnellen Takt entscheidet nicht der erste Blick")


# ================================================================ Eigene Stuecke des Menschen, anderer Modus
def test_170_eigene_datei_geloescht():
    """Ein Mensch haelt 4 eigene Stuecke im selben ETF und hat sie eingetragen. Er verkauft sie und loescht die Datei, statt eine leere zu
    speichern. Am naechsten Tag verkauft er 2 Stuecke des Bots. Ausgetragen werden genau die 2, nicht auch seine eigenen von gestern. Das gilt
    auch, wenn das Programm dazwischen neu startet. Kamen seine 4 ohne Order ins Depot (Uebertrag von einer anderen Bank), geht die Rechnung
    nicht auf: Dann raet der Bot nicht, sondern fragt."""
    for geloescht, neu, gekauft in ((True, True, True), (True, False, True), (False, True, True), (False, False, True), (True, False, False)):
        w = halten(); w.tick(2)
        if gekauft:
            mensch(w, 4.0); w.eigene(4.0)
        else:
            mit_eigenen(w)
        w.tick(2); mensch(w, -4.0)
        if geloescht:
            (w.ordner / "eigene_bestaende.json").unlink()
        else:
            w.eigene(0.0)
        for _ in range(2):
            if neu:
                w.neustart()
            w.tick(2)
        assert w.journal == 5.0 and not w.sperre.exists(), (geloescht, neu, w.verkauft())
        morgen(w, 2); mensch(w, -2.0); w.tick(5)
        if gekauft:
            assert w.verkauft() == [(2.0, 100.0)] and w.journal == 3.0, (geloescht, neu, w.verkauft())
        else:
            assert w.journal == 5.0 and not MELDUNGEN, (w.verkauft(), MELDUNGEN)
            w.tick(6)
            assert w.zustand["frage"] == TK and w.journal == 5.0 and meldung("im Depot liegen 3"), (w.verkauft(), MELDUNGEN)
    print("OK 170: eigene Stuecke verkauft und die Datei geloescht -> der Bot haelt sie nicht fuer seine")


def test_171_verkauf_von_hand_im_anderen_modus():
    """Der Bot laeuft im Swing-Modus und haelt noch 5 Stueck des ETF. Ein Mensch verkauft 2 davon. Das kommt ins Journal, sperrt aber keine
    Kaeufe, denn im ETF kauft gerade niemand. Dann kauft er 4 fuer sich und traegt sie nicht ein. Ist das Journal spaeter unlesbar, verkauft
    der Kill-Switch die 3 uebrigen des Bots, nicht 5: Die 4 des Menschen bleiben."""
    w = halten(); w.s["strategy_mode"] = "swing"; w.tick(); mensch(w, -2.0); w.tick(5)
    assert w.verkauft() == [(2.0, 100.0)] and w.journal == 3.0 and not w.sperre.exists(), (w.verkauft(), MELDUNGEN)
    mensch(w, 4.0); w.tick(2)
    with journal_unlesbar():
        w.e.kill()
    assert w.b.orders[-1]["stueck"] == -3.0 and w.broker == 4.0, w.orders
    print("OK 171: Verkauf von Hand im anderen Modus -> gebucht, keine Sperre, der Kill-Switch kennt den neuen Bestand")


def test_172_alte_antwort_gilt_nicht_fuer_den_naechsten_kauf():
    """Ein Mensch hat alle 5 Stueck verkauft, ohne dass ein Beleg zu finden ist. Der Bot fragt, der Mensch bestaetigt, die 5 sind ausgetragen, und
    genau da endet das Programm. Nach dem Neustart kauft der Bot wieder, und der Mensch verkauft auch diese Stuecke sofort. Der Bot fragt
    neu: Die alte Antwort galt nur fuer damals."""
    w = halten(); w.b.hand_sichtbar = False; mensch(w, -5.0); w.tick(12)
    assert w.zustand["frage"] == TK
    echt = state_file.schreiben

    def schreiben(path, data, mit_sicherung=True):
        if not w.lose:
            raise Absturz()
        echt(path, data, mit_sicherung)
    w.sperre.unlink(); w.tick(2)
    with ersetzt(state_file, "schreiben", schreiben):
        stirbt(w)
    assert not w.lose and w.zustand["frage"] == TK
    w.neustart(); w.tick(); neu = w.journal
    assert neu > 0 and w.broker == neu, w.orders
    mensch(w, -neu); w.tick(12)
    assert w.journal == neu and w.zustand["frage"] == TK and w.sperre.exists(), (w.verkauft(), w.zustand)
    print("OK 172: jede Antwort gilt nur einmal")


def test_173_gestern_verschollen_heute_kill():
    """Gestern sollten 4 von 6 Stueck verkauft werden, die Antwort ging verloren. Heute frueh ist die Order-Historie nicht erreichbar, da
    verkauft der Kill-Switch die uebrigen 2. Danach zeigt die Historie den ersten Verkauf nie, den zweiten erst nach einer halben Stunde.
    Kam der erste nie an, waren es die 2 vom Kill-Switch, und das bucht der Bot gleich. Wurde der erste zur Haelfte ausgefuehrt und der zweite nie,
    koennten es auch die vom Kill-Switch sein: Dann wartet er bis zum naechsten Morgen und bucht 2 vom ersten."""
    for erster, zweiter in (("unklar_weg", "ok"), ("unklar_teil", "unklar_weg")):
        w = mit_eigenen(halten("mitte", bar=1200.0)); w.b.plan, w.b.historie_nach = [erster, zweiter], 1e12; w.tick()
        Uhr.stelle("2027-01-14 10:00"); w.b.historie_nach = 1800.0
        with ersetzt(w.b, "get_order_history", nicht_erreichbar):
            druecken(w)
        assert w.b.nr == 3 and w.journal == 6.0 and vom_bot(w) == 4.0, (w.b.nr, w.journal, w.orders)
        w.s["strategy_mode"] = "swing"; w.neustart(); w.tick(14)                             # nur klaeren, nichts Neues senden
        klar = erster == "unklar_weg"
        assert w.journal == (4.0 if klar else 6.0) and bool(w.zustand["absicht"]) != klar, (erster, w.journal, w.zustand)
        w.tick(24); morgen(w)
        assert w.journal == vom_bot(w) == 4.0 and not w.zustand["absicht"] and not w.zustand["notverkauf"], (erster, w.journal, w.zustand)
        assert w.broker == 8.0 and w.b.nr == 3
    print("OK 173: Teilverkauf von gestern und Notverkauf von heute werden nicht verwechselt")


def test_174_notverkauf_neben_einem_kauf_im_depot():
    """Der Bot kauft 3,34 Stueck nach, die Antwort geht verloren, das Depot zeigt sie sofort, die Order-Historie erst nach zehn Minuten.
    Gleichzeitig kauft ein Mensch 2 Stueck. Der Kill-Switch verkauft, was sicher dem Bot gehoert, 1,66 Stueck. Von diesem Verkauf ist
    nirgends etwas zu sehen. Am naechsten Tag weiss der Bot trotzdem, ob er ankam: Den Kauf und den des Menschen rechnet er heraus."""
    for kam_an in (False, True):
        w = aufstocken(); w.b.plan, w.b.historie_nach = ["unklar_da", "unklar_da" if kam_an else "unklar_weg"], 600.0; w.tick()
        w.b.historie_nach = 0.0; mensch(w, 2.0); w.b.historie_nach = 1e12; druecken(w)
        assert w.b.nr == 3 and w.journal == 1.66 and w.zustand["absicht"] and len(w.zustand["notverkauf"]) == 1, (w.b.nr, w.zustand)
        w.s["strategy_mode"] = "swing"; w.neustart(); w.tick(20)
        assert w.journal == 5.0 and not w.zustand["absicht"] and len(w.zustand["notverkauf"]) == 1, (w.journal, w.zustand)
        morgen(w)
        assert w.journal == vom_bot(w) == (3.34 if kam_an else 5.0) and not w.zustand["notverkauf"], (kam_an, w.journal, w.zustand)
    print("OK 174: ein Kauf, den das Depot schon zeigte, verfaelscht nicht den Notverkauf")


def test_175_angenommen_aber_nirgends_zu_sehen():
    """Trading 212 nimmt den Verkauf an und fuehrt ihn aus, zeigt das aber zwanzig Minuten lang nirgends: nicht im Depot, nicht bei den offenen
    Orders, nicht in der Historie. Nach zwoelf Minuten drueckt der Mensch den Kill-Switch. Der Bot verkauft dieselben 5 Stueck nicht noch
    einmal, das traefe die 4 des Menschen. Auch wenn die Antwort verloren ging und die Order vorher kurz offen dalag."""
    for plan in ("ok", "unklar_wartet"):
        w = mit_eigenen(halten("tief")); w.b.depot_nach = w.b.historie_nach = 1200.0; w.b.plan = [plan]; w.tick()
        if plan == "unklar_wartet":
            w.tick(2); assert w.zustand["absicht"]["zuletzt_offen"]; w.b.ausfuehren()
        Uhr.weiter(720); zu, fehler, _ = druecken(w)
        assert w.b.nr == 2 and zu == [] and len(fehler) == 1 and "Es wird kein zweiter gesendet" in fehler[0], (plan, w.orders, zu, fehler)
        w.s["strategy_mode"] = "swing"; w.neustart(); w.tick(15)
        assert not w.lose and w.b.nr == 2 and w.broker == 4.0, (plan, w.journal, w.orders)
    print("OK 175: angenommen, aber nirgends zu sehen -> auch der Kill-Switch verkauft nicht noch einmal")


def test_176_zweimal_gedrueckt_und_ein_mensch_kauft():
    """Beim Kill-Switch geht die Antwort verloren, verkauft ist aber alles. Das Depot zeigt es erst nach einer Minute. Der Mensch kauft danach
    2 eigene Stueck, die Order-Historie zeigt nur seine Order. Zwoelf Minuten spaeter drueckt er noch einmal: Jetzt meldet der Bot den
    Titel als geschlossen, und die 2 bleiben."""
    w = mit_eigenen(halten()); w.b.plan, w.b.historie_nach, w.b.depot_nach = ["unklar_da"], 1e12, 60.0; druecken(w)
    assert w.journal == 5.0 and len(w.zustand["notverkauf"]) == 1, (w.journal, w.zustand)
    w.b.historie_nach = w.b.depot_nach = 0.0; mensch(w, 2.0); Uhr.weiter(720)
    zu, fehler, _ = druecken(w)
    assert zu == [TK] and not w.lose and w.b.nr == 2 and w.broker == 6.0, (zu, fehler, w.journal, w.orders)
    print("OK 176: zweiter Druck auf den Kill-Switch -> der Verkauf von vorhin ist gebucht, der Kauf des Menschen bleibt")


def test_177_depot_hinkt_und_der_notverkauf_kam_nie_an():
    """Der Bot hat 3,33 seiner 5 Stueck verkauft und gebucht, das Depot zeigt aber noch 5. In dem Moment verkauft der Kill-Switch den Rest,
    und die Order kommt nie an. Am naechsten Tag liegen genau die 1,67 da, die im Journal stehen. Also ist nichts verkauft."""
    w = halten("mitte"); w.b.depot_nach = 300.0; w.b.plan = ["ok", "unklar_weg"]; w.tick(3)
    assert w.verkauft() == [(3.33, 100.0)] and w.journal == 1.67, w.verkauft()
    druecken(w)
    assert w.b.nr == 3 and len(w.zustand["notverkauf"]) == 1, (w.b.nr, w.zustand)
    w.s["strategy_mode"] = "swing"; w.neustart(); w.tick(10); morgen(w)
    assert w.journal == vom_bot(w) == 1.67 and w.b.nr == 3 and not w.zustand["notverkauf"], (w.journal, w.zustand)
    print("OK 177: das Depot hinkte, der Notverkauf kam nie an -> die 1,67 Stueck bleiben im Journal")


def test_178_mensch_kauft_waehrend_der_bot_entscheidet():
    """Der Kauf ueber 1,66 Stueck kam nie an. Am naechsten Morgen kauft der Mensch selbst 1 Stueck, kurz bevor der Bot entscheidet. Das Depot
    zeigt es sofort, die Order-Historie erst nach zwei Minuten. Der Bot haelt das nicht fuer einen Teil seines Kaufs, sondern sieht erst
    noch ein paar Mal nach."""
    w = verschollen(Welt(), "absturz_davor"); w.tick(14)
    Uhr.stelle("2027-01-13 09:59"); w.b.historie_nach = 120.0; mensch(w, 1.0); Uhr.weiter(60); w.tick(8)
    assert not w.lose and w.zustand["absicht"] is None and w.broker == 1.0, (w.journal, w.zustand)
    print("OK 178: der Kauf eines Menschen von eben wird nicht zum halben Kauf des Bots")


def test_179_verkauf_ohne_beleg_und_der_mensch_vergisst_die_datei():
    """Der Bot verkauft 3,33 seiner 5 Stueck, die Antwort geht verloren, und die Order-Historie zeigt es nie. Der Mensch verkauft eines seiner
    4 eigenen, auch das steht dort nicht, und er traegt es nicht ein. Der Bot bucht genau seine 3,33 und fragt nach dem einen. Berichtigt
    der Mensch die Datei, ist alles wieder richtig."""
    w = verschollen(mit_eigenen(halten("mitte")), "unklar_da", eigene=4.0, danach=(-1.0,), sichtbar=False); morgen(w, 24)
    assert w.verkauft() == [(3.33, 100.0)] and w.journal == vom_bot(w) == 1.67, (w.verkauft(), w.journal)
    assert w.sperre.exists() and meldung("Davon sind laut eigene_bestaende.json 4 deine"), MELDUNGEN
    w.eigene(3.0); w.tick(2)
    assert not w.sperre.exists() and w.journal == 1.67 and w.b.nr == 2, (w.journal, w.orders)
    print("OK 179: gebucht wird hoechstens die Menge der Order, nach dem Rest fragt der Bot")


def test_180_die_freigabe_gilt_nur_fuer_die_zahlen_von_eben():
    """Dem Bot fehlen 2 von 5 Stueck, der Mensch haelt 4 eigene. Der Bot fragt, der Mensch loescht die Sperrdatei: Es waren die des Bots.
    Bevor der sie austraegt, verkauft der Mensch noch eines oder aendert seine Zahl noch einmal. Dann stimmt die Antwort nicht mehr, und
    der Bot fragt neu. Auch wenn er dazwischen neu startet. Wurde er in der Wartezeit aktualisiert und weiss nicht mehr, zu welchem Depot
    er gefragt hatte, gilt die Antwort."""
    for was in ("verkauft", "zahl", "zahl und neustart"):
        w = gefragt(halten()); w.sperre.unlink()
        if was == "verkauft":
            mensch(w, -1.0)
        else:
            w.eigene(3.5); w.tick()
            if "neustart" in was:
                w.neustart()
            w.eigene(3.0)
        w.tick(5)
        assert w.journal == 5.0 and w.zustand["frage"] == TK, (was, w.journal, w.zustand)
        w.tick(8)
        assert w.sperre.exists() and w.zustand["frage_depot"] == w.broker, (was, w.zustand)
        w.sperre.unlink(); w.tick(3)
        assert w.verkauft() == [(3.0 if was == "verkauft" else 1.0, 100.0)] and w.zustand["frage"] is None, (was, w.verkauft(), w.zustand)
    w = gefragt(halten()); alt = w.zustand; del alt["frage_depot"]
    (w.ordner / "etf_modus.json").write_text(json.dumps(alt), encoding="utf-8"); w.neustart(); w.sperre.unlink(); w.tick(4)
    assert w.verkauft() == [(2.0, 100.0)] and w.zustand["frage"] is None, (w.verkauft(), w.zustand)
    print("OK 180: aendert sich nach der Freigabe noch etwas, fragt der Bot neu")


def test_181_was_ist_sicher_seins():
    """Dem Bot fehlen Stuecke, und heute soll alles verkauft werden. Sicher ihm gehoert nur, was ueber die 4 eingetragenen Stuecke des Menschen
    und ueber dessen neue Kaeufe hinausgeht. Auch wenn der nur 0,8 Stueck gekauft hat, gleich nachdem zuletzt alles stimmte, wenn der Bot
    inzwischen neu gestartet ist und in der Order-Historie viele alte Orders stehen, oder wenn weniger da liegt, als dem Menschen allein
    gehoert."""
    def frueh():
        w = mit_eigenen(halten("tief")); Uhr.stelle("2027-01-13 08:45"); w.tick(2)           # vor dem Handelsfenster stimmt noch alles
        return w
    w = frueh(); mensch(w, -2.0); w.tick(); mensch(w, 0.8); w.tick(12); w.am("2027-01-13 10:00", 2)
    assert w.zustand["frage"] == TK and w.b.orders[-1]["stueck"] == -3.0 and w.broker == 4.8, w.orders
    w = frueh(); mensch(w, -0.5); w.tick(12); w.am("2027-01-13 10:00", 2)
    assert w.zustand["frage"] == TK and w.b.orders[-1]["stueck"] == -4.5 and w.broker == 4.0, w.orders
    w = frueh(); mensch(w, -2.0); w.tick(12); w.neustart(); Uhr.stelle("2027-01-11 10:00")
    w.b.historie[:0] = [w.b._zeile(f"alt{i}", "AAPL_US_EQ", 1.0, "FILLED", 1.0, 200.0) for i in range(120)]; w.am("2027-01-13 10:00", 12)
    assert w.zustand["frage"] == TK and w.b.orders[-1]["stueck"] == -3.0 and w.broker == 4.0, w.orders
    w = frueh(); mensch(w, -6.0); w.tick(12); w.am("2027-01-13 10:00", 3)
    assert w.zustand["frage"] == TK and vom_bot(w) == 5.0 and w.broker == 3.0, w.orders
    print("OK 181: verkauft wird nur, was sicher dem Bot gehoert")


def test_182_kill_und_die_uhr_geht_falsch():
    """Die Uhr des Rechners geht eine halbe Stunde nach. Der Bot handelt dann nicht, der Kill-Switch verkauft trotzdem. Die Antwort geht
    verloren, und das Depot zeigt den Verkauf erst spaeter. In der Order-Historie findet der Bot ihn sofort, obwohl dort eine andere Zeit
    steht. Kam der Verkauf nie an, sendet ihn der zweite Druck nach zwoelf Minuten noch einmal."""
    for kam_an in (True, False):
        w = mit_eigenen(halten()); w.b.uhr, w.b.uhr_abstand = 1800, 1800.0
        w.b.plan, w.b.depot_nach = ["unklar_da" if kam_an else "unklar_weg"], 300.0
        zu, fehler, _ = druecken(w)
        assert (zu == [TK] and not fehler and not w.lose) if kam_an else (zu == [] and fehler), (kam_an, zu, fehler)
        w.b.depot_nach = 0.0; Uhr.weiter(720); druecken(w)
        assert not w.lose and vom_bot(w) == 0.0 and w.broker == 4.0 and w.b.nr == (2 if kam_an else 3), (kam_an, w.orders)
    print("OK 182: die Uhr geht falsch -> der Kill-Switch findet seinen Verkauf trotzdem")


def test_183_order_wartet_ueber_nacht_und_hinkt_dann_nach():
    """Am Dienstag um 16:50 sendet der Bot einen Verkauf ueber 5 Stueck, die Antwort geht verloren. Er bleibt ueber Nacht liegen und wird am
    Mittwoch um 9:20 ausgefuehrt. Depot und Order-Historie zeigen das erst nach einer halben Stunde. Bis dahin wartet der Bot: Er verkauft
    die 5 nicht noch einmal, das traefe die 4 Stuecke des Menschen."""
    w = mit_eigenen(halten("tief")); w.b.plan = ["unklar_wartet"]; w.am("2027-01-13 16:50", 3)
    assert w.zustand["absicht"]["zuletzt_offen"] and w.b.nr == 2
    w.am("2027-01-14 09:15", 5); w.b.depot_nach = w.b.historie_nach = 1800.0; w.b.ausfuehren(); w.tick(40)
    assert w.b.nr == 2 and not w.lose and w.broker == 4.0, (w.orders, w.journal)
    print("OK 183: eine Order von gestern wird erst heute ausgefuehrt und hinkt nach -> kein zweiter Verkauf")


def test_184_nach_der_antwort_ist_es_ein_normaler_tag():
    """Dem Bot fehlen Stuecke, er fragt, und der Mensch berichtigt seine Zahl. Danach rechnet der Bot einmal neu und ist fuer heute fertig:
    Steigt der Kurs mittags um 14 %, handelt er nicht noch einmal, und abends meldet er nicht, es sei nichts passiert. Lehnt Trading 212
    seine Order ab, versucht er es so oft wie an jedem anderen Tag, dreimal."""
    w = gefragt(halten("mitte")); w.tick(3); w.eigene(2.0); w.tick(4)
    assert w.b.nr == 3 and vom_bot(w) == 1.67, w.orders
    Boerse.kurs = 114.0; w.am("2027-01-13 12:00", 5); w.am("2027-01-13 17:05", 2)
    assert w.b.nr == 3 and not meldung("heute nicht gehandelt"), (w.orders, MELDUNGEN)
    w = gefragt(halten("mitte")); w.tick(3); w.eigene(2.0); vorher = w.b.nr; w.b.plan = ["abgelehnt"] * 9; w.tick(12)
    assert w.b.nr - vorher == 3 and meldung("Für heute ist Schluss"), (w.b.nr, MELDUNGEN)
    print("OK 184: nach der Antwort rechnet der Bot einmal neu, mehr nicht")


def test_185_in_zwei_etfs_fehlt_etwas():
    """Der Bot haelt von zwei ETFs je 4 Stueck, der Mensch auch. Der Mensch verkauft vor Handelsbeginn 2 vom ersten, dazu fragt der Bot. Kurz
    nach neun verkauft er auch 2 vom zweiten. Gleich danach soll alles raus. Der Bot wartet, bis auch beim zweiten klar ist, was sicher ihm
    gehoert, dann verkauft er von beiden 2. Dem Menschen bleiben je 4."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.4, ETF2: 0.4}; w.tick(4); w.b.pos = {TK: (8.0, 100.0), TK2: (8.0, 100.0)}
        (w.ordner / "eigene_bestaende.json").write_text(json.dumps({TK: 4.0, TK2: 4.0}), encoding="utf-8")
        Zwei.soll = {ETF: 0.0, ETF2: 0.0}; Uhr.stelle("2027-01-13 08:50"); w.tick(2); w.b.mensch(TK, -2.0); w.tick(12)
        assert w.zustand["frage"] == TK and w.b.nr == 2, (w.zustand, w.orders)
        Uhr.stelle("2027-01-13 09:13"); w.b.mensch(TK2, -2.0); w.tick(6)
        assert w.b.nr == 2, w.orders
        w.tick(12)
        assert w.b.nr == 4 and w.b.pos[TK][0] == w.b.pos[TK2][0] == 4.0, (w.orders, w.b.pos)
    print("OK 185: solange in einem Titel unklar ist, was ihm gehoert, verkauft der Bot nichts")


def test_186_nachkauf_zu_anderem_kurs():
    """Der Bot kauft 3,34 Stueck nach und bezahlt 101 statt 100 Euro. Die Order-Historie zeigt es noch nicht. Aus den Durchschnittskursen vorher
    und nachher ergibt sich, was er bezahlt hat, und so steht es im Journal. Nennt das Depot einen Durchschnitt, der nicht sein kann, gilt der
    Kurs, mit dem der Bot gerechnet hat. Kostet es 3 Euro mehr als gerechnet, erfaehrt es der Mensch, bei einem Euro nicht."""
    for genannt, bezahlt in ((None, 101.0), (106.0, 100.0), (170.0, 100.0)):
        w = aufstocken(); w.b.historie_nach, w.b.aufschlag = 1e12, 1.01
        if genannt:
            nach_der_naechsten_order(w, lambda: depot_nennt(w, average_price=genannt))
        w.tick(2)
        assert [round(t["entry_price"], 4) for t in w.lose] == [100.0, bezahlt], (genannt, w.lose)
    for teurer, gemeldet in ((1.01, False), (1.03, True)):
        w = aufstocken(); w.b.aufschlag = teurer; w.tick(2)
        assert w.orders == [1.66, 3.34] and meldung("zu anderem Kurs gekauft") == gemeldet, (teurer, MELDUNGEN)
    print("OK 186: ein Nachkauf steht mit dem bezahlten Kurs im Journal")


# ================================================================ Die Antwort von Trading 212 fehlt
def test_187_kauf_kam_nie_an_und_ein_mensch_kauft_genauso_viel():
    """Die Antwort auf den Kauf geht verloren, oder das Programm stuerzt kurz vor dem Senden ab: Er kam nie an. Gleich danach kauft ein Mensch
    genauso viel. Die Order-Historie zeigt dessen Kauf sofort oder erst nach drei Minuten. Der Bot haelt ihn weder heute noch morgen fuer
    seinen. Sobald der Mensch ihn eingetragen hat, kauft der Bot selbst."""
    for plan in ("unklar_weg", "absturz_davor"):
        for nach in (0.0, 180.0):
            w = Welt(); w.b.plan, w.b.historie_nach = [plan], nach
            if plan == "unklar_weg":
                w.tick()
            else:
                stirbt(w); w.neustart()
            mensch(w, 1.66); w.tick(14)
            assert not w.lose and w.b.nr <= 1, (plan, nach, w.lose)
            morgen(w)
            assert not w.lose and w.zustand["absicht"] is None, (plan, nach, w.lose, w.zustand)
            w.eigene(1.66); w.tick(8)
            assert w.journal == vom_bot(w) == 1.66 and w.broker == 3.32, (plan, nach, w.journal, w.orders)
    print("OK 187: kauft ein Mensch genauso viel wie der verlorene Kauf, haelt der Bot das nicht fuer seinen")


def test_188_teilverkauf_ohne_historie():
    """Der Bot verkauft 3,33 seiner 5 Stueck. Das Depot zeigt es sofort, die Order-Historie erst nach einer Stunde. Der Verkauf steht trotzdem
    gleich im Journal, und der Kill-Switch verkauft eine Minute spaeter genau den Rest. Auch wenn kurz vorher ein Mensch ein Stueck fuer sich
    gekauft hat und nur das schon in der Historie steht."""
    w = halten("mitte"); w.b.historie_nach = 3600.0; w.tick()
    assert w.verkauft() == [(3.33, 100.0)] and w.zustand["absicht"] is None, (w.verkauft(), w.zustand)
    zu, fehler, _ = druecken(w)
    assert zu == [TK] and not fehler and not w.lose and w.broker == 0.0 and w.b.nr == 3, (zu, fehler, w.orders)
    w = halten(); mensch(w, 1.0); w.eigene(1.0); w.b.historie_nach = 3600.0; zu, fehler, _ = druecken(w)
    assert zu == [TK] and not fehler and not w.lose and w.broker == 1.0, (zu, fehler, w.orders)
    print("OK 188: ein Teilverkauf wird nach dem Depot gebucht, wenn die Historie hinkt")


def test_189_kleines_konto_und_zwei_gleich_grosse_verkaeufe():
    """Ein Konto mit 100 Euro. Der Bot verkauft 0,25 seiner 0,5 Stueck, 20 Sekunden spaeter der Kill-Switch die anderen 0,25. Diese Order kommt
    nie an. Erst jetzt zeigt das Depot den ersten Verkauf. Der Kill-Switch haelt das nicht fuer den zweiten, sondern meldet ihn als ungeklaert."""
    with zwei_etfs(bar=100.0) as w:
        Zwei.soll = {ETF: 0.5, ETF2: 0.0}; w.tick(3); Zwei.soll = {ETF: 0.25, ETF2: 0.0}
        w.b.plan, w.b.depot_nach = ["ok", "unklar_weg"], 22.0; Uhr.stelle("2027-01-13 10:00"); w.tick(abstand=1); zu, fehler, _ = druecken(w)
        assert w.b.nr == 3 and not zu and len(fehler) == 1 and "schon unterwegs" in fehler[0], (w.b.nr, zu, fehler)
        w.neustart(); w.tick(16)
        assert w.verkauft() == [(0.25, 100.0)] and w.journal == vom_bot(w) == 0.25, (w.verkauft(), w.journal)
    print("OK 189: auch bei einem kleinen Konto zaehlt ein Verkauf nicht fuer zwei")


def test_190_weniger_nachkommastellen_und_die_antwort_fehlt():
    """Trading 212 nimmt fuer diesen ETF nur eine Nachkommastelle an. Statt 1,66 Stueck gehen 1,6 raus, und die Antwort geht verloren. Der Bot
    rechnet mit den 1,6 und traegt den Kauf in den naechsten Minuten ein."""
    w = Welt(); w.b.erlaubt, w.b.plan = 1, ["unklar_da"]; w.tick(4)
    assert w.journal == w.broker == 1.6 and w.zustand["absicht"] is None and w.b.nr == 1, (w.journal, w.zustand)
    print("OK 190: abgerundet neu gesendet und keine Antwort -> gebucht wird die abgerundete Menge")


def test_191_depot_leer_genau_beim_entscheiden():
    """Der Verkauf aller 5 Stueck kam nie an. Am naechsten Tag sieht der Bot noch ein paar Minuten nach, dann entscheidet der Bestand. In einer
    dieser Minuten kommt das Depot leer an. Egal in welcher: Er haelt die Stuecke nicht fuer verkauft, sondern verkauft sie noch einmal."""
    for minute in range(8):
        w = halten("tief"); w.b.plan = ["unklar_weg"]; w.tick(16); Uhr.stelle("2027-01-14 10:00")
        for i in range(12):
            w.b.stoerung = i == minute; w.tick()
            assert w.journal >= vom_bot(w), (minute, i, w.journal, w.orders)
        assert w.orders == [5.0, -5.0] and w.verkauft() == [(5.0, 100.0)], (minute, w.orders, w.verkauft())
    print("OK 191: ein leeres Depot im falschen Moment macht aus einem verlorenen Verkauf keinen ausgefuehrten")


def test_192_noch_einmal_gedrueckt_und_das_depot_ist_leer():
    """Der Notverkauf kam nie an. Zwoelf Minuten spaeter drueckt der Mensch noch einmal, da kommt das Depot gerade leer an. Haelt nur der Bot
    diesen ETF, verkauft der Kill-Switch sofort: Was nicht mehr da ist, wuerde Trading 212 ablehnen. Haelt der Mensch auch welche, ob
    eingetragen, nicht eingetragen oder eben erst gekauft, dann fehlen die ja auch. Das Depot stimmt also nicht, und der Kill-Switch wartet,
    bis es wieder stimmt."""
    for fall, ihm in (("nur der Bot", 0.0), ("eingetragen", 4.0), ("nicht eingetragen", 4.0), ("eben gekauft", 0.5)):
        w = halten(); w.b.plan = ["unklar_weg"]
        if fall == "eingetragen":
            mit_eigenen(w)
        elif fall == "nicht eingetragen":
            w.b.pos[TK] = (9.0, 100.0)
        druecken(w)
        if fall == "eben gekauft":
            mensch(w, ihm); w.eigene(ihm)
        assert w.b.nr == 2 and w.journal == 5.0, (fall, w.orders)
        Uhr.weiter(720); w.b.stoerung = True; zu, fehler, _ = druecken(w)
        if ihm:
            assert w.b.nr == 2 and not zu and len(fehler) == 1 and "kein zweiter gesendet" in fehler[0], (fall, w.b.nr, zu, fehler)
            w.b.stoerung = False; zu, _, _ = druecken(w)
        assert w.b.nr == 3 and zu == [TK] and w.verkauft() == [(5.0, 100.0)] and w.broker == ihm, (fall, w.b.nr, zu, w.orders)
    print("OK 192: noch einmal gedrueckt, das Depot ist leer -> verkauft wird nur, wenn es kein Stueck des Menschen treffen kann")


def test_193_gestern_angenommen_heute_kill_und_das_depot_ist_leer():
    """Gestern hat Trading 212 einen Verkauf ueber 3,33 der 5 Stueck angenommen und ausgefuehrt, aber nirgends gezeigt. Heute drueckt der Mensch
    den Kill-Switch, und das Depot kommt leer an. Die 3,33 gelten als verkauft, es geht genau der Rest raus. Alle 5 noch einmal zu senden,
    haette Trading 212 abgelehnt, und der Rest laege noch da."""
    for plan in ("ok", "unklar_wartet"):
        w = halten("mitte"); w.b.depot_nach = w.b.historie_nach = 1e12; w.b.plan = [plan]; w.tick(4); w.b.ausfuehren()
        assert w.journal == 5.0 and w.broker == 1.67, (plan, w.journal, w.orders)
        w.b.depot_nach = w.b.historie_nach = 0.0; w.b.stoerung = True; Uhr.stelle("2027-01-14 10:00"); zu, fehler, _ = druecken(w)
        assert w.orders == [5.0, -3.33, -1.67] and zu == [TK] and not fehler and not w.lose, (plan, w.orders, zu, fehler)
    print("OK 193: was Trading 212 gestern angenommen hat, sendet der Kill-Switch heute nicht noch einmal")


def test_194_verloren_gegeben_und_dann_doch_noch_da():
    """Der Notverkauf wurde ausgefuehrt, aber Trading 212 zeigt ihn nirgends, bis der Bot ihn verloren gibt: beim zweiten Druck nach zwoelf Minuten
    oder am naechsten Tag. Kurz darauf steht er doch in der Order-Historie. Der Bot laeuft seit der Zeit davor ohne Neustart. Er traegt den
    Verkauf ein und fragt den Menschen nicht, wo die Stuecke geblieben sind."""
    def weiter():
        w.e._stop_event.clear(); w.e._pause_event.clear()                 # der Mensch drueckt auf Start
    for wann in ("zweiter Druck", "naechster Tag"):
        w = mit_eigenen(halten()); w.tick(); w.b.plan, w.b.depot_nach, w.b.historie_nach = ["unklar_da"], 1e12, 1e12; druecken(w)
        w.b.depot_nach = w.b.historie_nach = 0.0
        assert w.b.nr == 2 and w.journal == 5.0, (wann, w.orders)
        if wann == "zweiter Druck":
            Uhr.weiter(720); druecken(w)
        else:
            weiter(); Uhr.stelle("2027-01-14 10:00")
            while w.zustand["notverkauf"]:
                w.tick()
        w.b.alt = []
        for zeile in w.b.historie:
            zeile["sichtbar_ab"] = 0.0
        weiter(); w.tick(14)
        assert w.verkauft()[0] == (5.0, 100.0) and vom_bot(w) == w.journal, (wann, w.verkauft(), w.orders, w.zustand)
        assert w.zustand.get("frage") is None and not meldung("Bestand in"), (wann, MELDUNGEN)
    print("OK 194: ein verloren gegebener Verkauf taucht doch noch auf -> er wird eingetragen")


def test_195_erst_verworfen_dann_keine_antwort():
    """Trading 212 verwirft den ersten Notverkauf. Der Kill-Switch versucht es gleich noch einmal, diesmal geht die Antwort verloren, und zu
    sehen ist der Verkauf erst nach einer Minute. In der Historie steht bis dahin nur der verworfene, genauso gross. Der Kill-Switch haelt den
    nicht fuer den zweiten und verkauft kein drittes Mal: Das traefe die 6 Stuecke des Menschen."""
    w = halten("tief"); w.b.pos[TK] = (11.0, 100.0); w.eigene(6.0)
    w.b.plan, w.b.depot_nach, w.b.historie_nach = ["storniert", "unklar_da"], 60.0, 60.0; druecken(w)
    assert w.b.nr == 3 and w.broker == 6.0, w.orders
    w.neustart(); w.tick(4)
    assert w.verkauft() == [(5.0, 100.0)] and w.b.nr == 3 and w.broker == 6.0, (w.verkauft(), w.orders)
    print("OK 195: ein verworfener Verkauf wird nicht mit dem naechsten verwechselt")


def test_196_journal_klemmt_bei_kauf_und_notverkauf():
    """Der Bot hat 3,34 Stueck nachgekauft, kann das aber nicht eintragen, das Journal ist gesperrt. Der Kill-Switch verkauft alle 5. Das Depot zeigt
    den Verkauf erst nach einer Minute, die Order-Historie nach einer Stunde. Nach dem Neustart geht das Journal wieder: Beides steht nach ein
    paar Minuten darin, der Bot wartet nicht auf die Historie."""
    for neu in (aufstocken, lambda: mit_eigenen(aufstocken())):
        w = neu(); eigene = w.broker - 1.66
        with journal_gesperrt():
            w.tick(); w.b.depot_nach, w.b.historie_nach = 60.0, 3600.0; druecken(w)
        assert w.b.nr == 3 and w.journal == 1.66 and w.broker == eigene, (w.orders, w.journal)
        w.neustart(); w.s["strategy_mode"] = "swing"; w.tick(9)                              # nur klaeren, nichts Neues senden
        assert not w.lose and sorted(w.verkauft()) == [(1.66, 100.0), (3.34, 100.0)] and not w.zustand["notverkauf"], (w.verkauft(), w.zustand)
    print("OK 196: Kauf und Notverkauf stehen bald nach dem Neustart im Journal, auch ohne Historie")


def test_197_teilverkauf_spaet_belegt_und_fremde_stuecke():
    """Im Depot liegen neben den 5 Stueck des Bots 4 des Menschen, nicht eingetragen. Der Bot verkauft 3,33, die Antwort geht verloren. Der Kill-Switch
    verkauft gleich danach die uebrigen 1,67, auch ohne Antwort. Den ersten Verkauf zeigt die Order-Historie nach zehn Minuten, den zweiten
    nie. Am naechsten Tag steht trotzdem fest: Beide sind ausgefuehrt."""
    w = halten("mitte"); w.b.pos[TK] = (9.0, 100.0); w.b.plan, w.b.historie_nach = ["unklar_da", "unklar_da"], 600.0; w.tick(3, abstand=1)
    w.b.historie_nach = 1e12; druecken(w)
    assert w.b.nr == 3 and w.broker == 4.0 and w.journal == 5.0, (w.orders, w.journal)
    w.s["strategy_mode"] = "swing"; w.neustart(); w.tick(14)
    assert w.verkauft() == [(3.33, 100.0)] and len(w.zustand["notverkauf"]) == 1, (w.verkauft(), w.zustand)
    morgen(w)
    assert sorted(w.verkauft()) == [(1.67, 100.0), (3.33, 100.0)] and not w.lose and not w.zustand["notverkauf"], (w.verkauft(), w.zustand)
    print("OK 197: zwei Verkaeufe neben Stuecken eines Menschen, einer davon ohne Beleg -> beide gebucht")


def test_198_verkauf_von_hand_neben_unbekannten_stuecken():
    """Im ersten ETF liegt ein Stueck mehr, als der Bot kennt, deshalb ruhen die Kaeufe. Dann verkauft der Mensch vom zweiten ETF 2 Stueck des
    Bots. Die Sperrdatei nennt jetzt diesen Verkauf. Der Mensch traegt das Stueck im ersten als seines ein und loescht die Sperrdatei einmal:
    Damit ist beides erledigt, und der Bot kauft wieder."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.4, ETF2: 0.3}; w.tick(4); w.b.bar += 100.0; w.b.mensch(TK, 1.0); w.am("2027-01-13 10:00", 3)
        assert "liegen" in json.loads(w.sperre.read_text(encoding="utf-8"))["grund"] and meldung(f"unbekannte Stücke {TK}"), MELDUNGEN
        w.b.mensch(TK2, -2.0); w.tick(6)
        assert f"In {TK2} wurden 2 Stück außerhalb des Bots verkauft" in json.loads(w.sperre.read_text(encoding="utf-8"))["grund"], w.zustand
        w.eigene(1.0); w.sperre.unlink(); w.am("2027-01-14 10:00", 6)
        assert not w.sperre.exists() and not w.zustand["freigabe"] and w.b.orders[-1]["ticker"] == TK2 and w.b.orders[-1]["stueck"] > 0, w.b.orders
    print("OK 198: einmal freigeben genuegt auch neben unbekannten Stuecken")


def test_199_kill_am_sonntag():
    """Am Sonntag drueckt der Mensch auf den Kill-Switch, die Antwort geht verloren, und die Order ist nirgends zu sehen. Ausgefuehrt wird sie
    fruehestens am Montag, also entscheidet der Bot am Montag noch nichts. Am Dienstag steht fest, dass sie nie ankam."""
    w = mit_eigenen(halten()); w.b.plan = ["unklar_weg"]; Uhr.stelle("2027-01-17 12:00"); druecken(w)
    w.s["strategy_mode"] = "swing"; w.neustart(); w.tick(12); w.am("2027-01-18 10:00", 12)
    assert w.b.nr == 2 and len(w.zustand["notverkauf"]) == 1, (w.orders, w.zustand)
    w.am("2027-01-19 10:00", 8)
    assert w.zustand["notverkauf"] == [] and w.journal == vom_bot(w) == 5.0 and w.broker == 9.0, (w.journal, w.zustand)
    print("OK 199: Notverkauf am Sonntag -> am Montag wartet der Bot noch, am Dienstag entscheidet das Depot")


def test_200_absturz_vor_dem_senden_der_mensch_erfaehrt_es():
    """Kurz bevor der Kauf rausgeht, stuerzt das Programm ab. Nach dem Neustart erfaehrt der Mensch, dass der Bot wartet und warum. Am
    naechsten Tag steht fest, dass nichts gekauft ist: Auch das kommt als Meldung, und der Bot kauft. Fehlt nur die Antwort von Trading 212,
    steht all das schon in der ersten Meldung, und an dem Tag kommt keine zweite."""
    w = Welt(); w.b.plan = ["absturz_davor"]; stirbt(w); w.neustart(); w.tick(16)
    assert [t for t, _ in MELDUNGEN] == [f"Trading212-Bot: ETF-Modus: KAUF {TK} noch ungeklärt"], MELDUNGEN
    assert meldung("Das Programm endete genau beim Senden"), MELDUNGEN
    morgen(w)
    assert meldung(f"KAUF {TK} geklärt") and meldung("Der Bot versucht es noch einmal") and w.orders == [1.66], (MELDUNGEN, w.orders)
    w = Welt(); w.b.plan = ["unklar_weg"]; w.tick(16)
    assert [t for t, _ in MELDUNGEN] == [f"Trading212-Bot: ETF-Modus: KAUF {TK} unklar"], MELDUNGEN
    print("OK 200: Absturz vor dem Senden -> der Mensch erfaehrt, dass der Bot wartet, und am naechsten Tag das Ergebnis")


def test_201_schluss_von_gestern_fehlt_bei_yahoo():
    """Es ist Dienstag, und Yahoo hat den Schlusskurs vom Montag noch nicht. Dann gilt der letzte 5-Minuten-Kurs vom Montag, nicht der vom
    Morgen. Gibt es auch den nicht, kauft der Bot nichts, und abends steht in der Meldung, von wann der letzte Schluss ist. Eine 0 als
    Schluss vom Freitag ist ein Datenfehler: auch dann kein Kauf, und die Meldung nennt den Grund."""
    freitag, montag = date(2027, 1, 8), date(2027, 1, 11)
    for kurse, orders in (([100.0, 104.0, 110.0], [1.48]), ([110.0, 104.0, 100.0], [])):
        w = Welt(); Boerse.etf_stand, Boerse.schluss, Boerse.kurs, Kurse.gestern = freitag, 100.0, 112.0, kurse; w.tick(2)
        assert w.orders == orders, (kurse, w.orders)
    for schluss, kurse, grund in ((100.0, None, f"letzter Schluss ist vom {freitag}, erwartet {montag}"),
                                  (0.0, [100.0], f"Schluss vom {montag} fehlt, und der letzte 5-Minuten-Kurs 100.00 passt nicht zum {freitag} (0.00)")):
        w = Welt(); Boerse.etf_stand, Kurse.etf, Kurse.gestern = freitag, [schluss], kurse; w.tick(2); w.am("2027-01-12 17:01")
        assert not w.orders and meldung(grund), (schluss, MELDUNGEN)
    print("OK 201: fehlt der Schluss von gestern, gilt der letzte 5-Minuten-Kurs von gestern, sonst gibt es keinen Kauf")


# ================================================================ Ein Mensch verkauft Stuecke des Bots und kauft selbst welche
def verkauft_und_kauft(w, verkauft=2.0, gekauft=4.0):
    """Ein Mensch verkauft in der App Stuecke des Bots und kauft gleich danach mehr fuer sich, ohne es einzutragen. Im Depot liegt dann nicht
    weniger, sondern mehr, als der Bot erwartet."""
    mensch(w, -verkauft); Uhr.weiter(5); mensch(w, gekauft)


def test_202_erst_verkauft_dann_mehr_gekauft():
    """Ein Mensch verkauft 2 der 5 Stueck des Bots und kauft gleich danach 4 fuer sich. Im Depot liegen 7, auf den ersten Blick fehlt dem Bot
    nichts. Heute soll er alles verkaufen. Er wartet, bis das Depot drei Durchlaeufe lang gleich bleibt, findet den Verkauf dann in der
    Order-Historie, traegt die 2 aus und verkauft seine 3. Die 4 des Menschen bleiben, auch wenn der sie in zwei Schritten gekauft hat."""
    w = halten("tief"); verkauft_und_kauft(w); w.tick(2)
    assert w.journal == 5.0 and w.b.nr == 1, (w.journal, w.orders)
    w.tick()
    assert w.journal == 3.0 and w.b.nr == 1 and meldung("2 Stück außerhalb des Bots verkauft"), (w.journal, w.orders, MELDUNGEN)
    w.tick(4)
    assert w.b.nr == 2 and w.orders[-1] == -3.0 and w.broker == 4.0 and not w.lose, w.orders
    w = halten("tief"); verkauft_und_kauft(w, 2.0, 3.0); w.tick(2); mensch(w, 1.0); w.tick(2)
    assert w.journal == 5.0 and w.b.nr == 1, "seit der letzten Bewegung erst zweimal nachgesehen"
    w.tick(5)
    assert w.b.nr == 2 and w.orders[-1] == -3.0 and w.broker == 4.0 and not w.lose, w.orders
    print("OK 202: erst Stuecke des Bots verkauft, dann mehr gekauft -> der Bot verkauft nur noch seine")


def test_203_mehr_gekauft_als_verkauft_und_die_freigabe():
    """Dasselbe an einem Tag, an dem der Bot nichts tun muss: Die 2 Stueck kauft er erst nach Freigabe zurueck. Dass der Mensch seine 4 eintraegt,
    ist noch keine. Im Swing-Modus sperrt so ein Verkauf nichts, denn im ETF kauft da gerade niemand."""
    for modus in ("etf", "swing"):
        w = halten(); w.s["strategy_mode"] = modus; verkauft_und_kauft(w); w.tick(4)
        assert w.verkauft() == [(2.0, 100.0)] and w.journal == 3.0, (modus, w.verkauft())
        w.eigene(4.0); w.tick(4)
        assert w.sperre.exists() == (modus == "etf") and w.b.nr == 1, (modus, w.orders, MELDUNGEN)
    w = halten(); verkauft_und_kauft(w); w.tick(4); w.eigene(4.0); w.sperre.unlink(); w.tick(3)
    assert w.b.nr == 2 and w.orders[-1] == 1.0 and w.journal == 4.0 and w.broker == 8.0, (w.orders, w.journal)     # wieder der halbe Kontostand
    print("OK 203: mehr gekauft als verkauft -> zurueckgekauft wird erst nach Freigabe")


def test_204_mehr_im_depot_und_die_historie_fehlt():
    """Dasselbe, aber die Order-Historie ist gerade nicht abrufbar: Der Bot soll alles verkaufen, wartet aber, denn nur sie zeigt, wem was
    gehoert. Zeigt sie den Verkauf erst nach acht Minuten, traegt er ihn beim naechsten Blick aus. Er sieht alle zehn Minuten nach, nicht
    oefter, Trading 212 erlaubt dort nur wenige Anfragen. Hat der Mensch nur gekauft und der Bot schon einmal nachgesehen, haelt ihn ein
    spaeterer Ausfall nicht auf."""
    w = halten("tief"); verkauft_und_kauft(w); w.b.historie_weg = True; w.tick(8)
    assert w.journal == 5.0 and w.b.nr == 1, (w.journal, w.orders)
    w.b.historie_weg = False; w.tick(6)
    assert (2.0, 100.0) in w.verkauft() and w.orders[-1] == -3.0 and w.broker == 4.0, (w.verkauft(), w.orders)
    w = halten(); w.b.historie_nach = 480.0; verkauft_und_kauft(w); w.tick(4)
    assert w.journal == 5.0, w.verkauft()
    w.tick(10)
    assert w.verkauft() == [(2.0, 100.0)] and w.journal == 3.0, (w.verkauft(), w.journal)
    w = halten(); mensch(w, 2.0); w.tick(3); echt, abfragen = w.b.get_order_history, []
    w.b.get_order_history = lambda *a, **k: abfragen.append(1) or echt(*a, **k); w.tick(8)
    assert not abfragen, len(abfragen)
    w.b.historie_weg = True; Boerse.lage = "tief"; morgen(w, 1)
    assert w.orders[-1] == -5.0 and w.broker == 2.0, w.orders
    w.b.historie_weg = False; w.tick(3)
    assert not w.lose and w.b.nr == 2 and w.verkauft() == [(5.0, 100.0)], (w.orders, w.verkauft())
    print("OK 204: fehlt die Order-Historie, wartet der Bot, zeigt sie den Verkauf spaeter, traegt er ihn dann aus")


def test_205_journal_klemmt_beim_austragen():
    """Ein Mensch hat 2 Stueck des Bots verkauft, das Journal ist aber gerade gesperrt. Zurueckkaufen darf der Bot sie schon jetzt nicht. Gemeldet und
    eingetragen wird es, sobald das Journal wieder geht: genau einmal, auch wenn der Mensch danach mehr gekauft hat, als er verkauft hatte."""
    for gekauft in (0.0, 4.0):
        w = halten(); mensch(w, -2.0)
        if gekauft:
            mensch(w, gekauft)
        with journal_gesperrt("log_exit"):
            w.tick(6)
            assert w.journal == 5.0 and w.sperre.exists() and not meldung("von Hand verkauft"), (gekauft, w.journal, MELDUNGEN)
        w.tick(5)
        assert w.verkauft() == [(2.0, 100.0)] and w.journal == 3.0 and w.b.nr == 1, (gekauft, w.verkauft(), w.orders)
        assert sum("von Hand verkauft" in titel for titel, _ in MELDUNGEN) == 1, (gekauft, MELDUNGEN)
    print("OK 205: klemmt das Journal, wird ein Verkauf von Hand spaeter genau einmal eingetragen")


def test_206_eigene_und_stuecke_des_bots_in_einer_order():
    """Der Mensch hat schon 2 eigene Stuecke, als der Bot 5 kauft. Er verkauft 3 auf einmal, seine 2 und eines vom Bot, und berichtigt seine
    Datei: Der Bot traegt genau eines aus. Am naechsten Tag verkauft der Mensch noch eines vom Bot: wieder genau eines, auch nach einem
    Neustart. Von beiden Verkaeufen erfaehrt er. Dasselbe, wenn er seine 2 erst nach dem Bot gekauft und nie eingetragen hat."""
    for eingetragen in (True, False):
        for neustart in (False, True):
            w = Welt(); Boerse.lage = "hoch"; Uhr.stelle("2027-01-12 09:30")
            if eingetragen:
                mensch(w, 2.0); w.eigene(2.0)
            w.am("2027-01-12 10:00")
            if not eingetragen:
                mensch(w, 2.0)
            assert w.journal == 5.0 and w.broker == 7.0, (eingetragen, w.orders)
            w.am("2027-01-13 10:00"); mensch(w, -3.0)
            if eingetragen:
                w.eigene(0.0)
            w.tick(4)
            assert w.verkauft() == [(1.0, 100.0)] and w.journal == 4.0, (eingetragen, neustart, w.verkauft())
            if neustart:
                w.neustart()
            morgen(w, 2); mensch(w, -1.0); w.tick(4)
            assert w.verkauft() == [(1.0, 100.0)] * 2 and w.journal == w.broker == 3.0, (eingetragen, neustart, w.verkauft(), w.broker)
            assert sum(f"{TK} von Hand verkauft" in titel for titel, _ in MELDUNGEN) == 2 and w.b.nr == 1, (eingetragen, neustart, MELDUNGEN)
    print("OK 206: eigene und Stuecke des Bots zusammen verkauft -> ausgetragen wird nur, was dem Bot gehoerte, auch beim zweiten Mal")


def test_207_nach_der_antwort_zaehlt_neu():
    """Dem Bot fehlt ein Stueck, einen Beleg gibt es nicht. Der Mensch sagt, dass sein Depot stimmt, und haelt dabei selbst 4. Am naechsten Tag
    verkauft er 5 auf einmal, seine 4 und noch eines vom Bot, und berichtigt seine Datei. Auch jetzt traegt der Bot genau eines aus: Er zaehlt ab
    der Antwort, nicht ab seinem Kauf, da hatte der Mensch noch keine eigenen."""
    w = halten(); w.b.hand_sichtbar = False; mensch(w, 4.0); w.eigene(4.0); w.tick(2); mensch(w, -1.0); w.tick(12)
    assert w.zustand["frage"] == TK and w.journal == 5.0, w.zustand
    w.e._pause_event.set(); w.sperre.unlink(); w.tick(3)                  # auf Pause, damit er heute nichts dazukauft
    assert w.journal == 4.0 and w.broker == 8.0 and meldung("1 Stück sind aus dem Journal ausgetragen"), (w.journal, MELDUNGEN)
    w.b.hand_sichtbar = True; morgen(w, 2); mensch(w, -5.0); w.eigene(0.0); w.tick(5)
    assert w.journal == w.broker == 3.0 and w.verkauft() == [(1.0, 100.0)] * 2 and not w.zustand["frage"], (w.journal, w.verkauft(), MELDUNGEN)
    print("OK 207: nach der Antwort des Menschen zaehlt der Bot von da an neu")


# ================================================================ Kill-Switch neben halb Erledigtem
def test_208_kill_neben_halb_abgehaktem_kauf():
    """Der Bot kauft 3,34 Stueck nach. Das steht schon im Journal, da faellt es aus, und der Kauf ist noch nicht abgehakt. Ein Mensch kauft 4 fuer
    sich. Jetzt drueckt jemand den Kill-Switch: Der Bot-Thread haengt gerade, oder Trading 212 zeigt zehn Sekunden lang kein Depot. Verkauft
    werden genau die 5 des Bots, und das Journal ist danach leer. Auch am naechsten Tag, wenn alles verkauft werden soll, bleiben die 4 liegen."""
    for haengt in (True, False):
        w = aufstocken()
        with journal_unlesbar(erst_nach="log_entry"):
            w.tick()
        mensch(w, 4.0)
        assert w.journal == 5.0 and w.zustand["absicht"] and w.broker == 9.0, (w.journal, w.zustand)
        if haengt:
            with bot_haengt(w):
                druecken(w)
        else:
            faellt_aus(w.b, "get_portfolio", mal=4); druecken(w)
        assert w.orders[-1] == -5.0 and w.b.nr == 3, (haengt, w.orders)
        w.neustart(); w.tick(3)
        assert not w.lose and round(sum(q for q, _ in w.verkauft()), 6) == 5.0, (haengt, w.lose, w.verkauft())
        Boerse.lage = "tief"; morgen(w, 4)
        assert w.b.nr == 3 and w.broker == 4.0 and w.zustand["notverkauf"] == [], (haengt, w.orders, w.zustand)
    print("OK 208: Kill-Switch neben einem halb abgehakten Kauf -> verkauft wird genau, was dem Bot gehoert")


def test_209_kill_neben_halb_abgehaktem_teilverkauf():
    """Dasselbe nach einem Teilverkauf: 3,33 der 5 Stueck sind verkauft und im Journal ausgetragen, abgehakt ist das noch nicht. Der Bot-Thread
    haengt, und jemand drueckt den Kill-Switch, sicherheitshalber gleich zweimal. Der verkauft die uebrigen 1,67 genau einmal, von den 4 des
    Menschen nichts. Lehnt Trading 212 das ab, steht in der Antwort, was noch da liegt, und der ETF gilt nicht als verkauft."""
    for abgelehnt in (False, True):
        w = halten("mitte")
        with journal_unlesbar(erst_nach="log_exit"):
            w.tick()
        assert w.journal == 1.67 and w.zustand["absicht"] and w.broker == 1.67, (w.journal, w.zustand)
        mensch(w, 4.0); w.b.plan = ["abgelehnt"] * 2 if abgelehnt else []
        with bot_haengt(w):
            druecken(w); zu, fehler, _ = druecken(w)
        if abgelehnt:
            assert not zu and any("1.67 Stück sind NICHT verkauft" in f for f in fehler) and w.broker == 5.67, (zu, fehler)
        else:
            assert w.orders == [5.0, -3.33, 4.0, -1.67] and w.broker == 4.0, w.orders
        w.neustart(); w.e._pause_event.set(); w.tick(4)
        assert w.journal == w.broker - 4.0 and w.zustand["absicht"] is None and w.zustand["notverkauf"] == [], (abgelehnt, w.journal, w.zustand)
    print("OK 209: Kill-Switch neben einem halb abgehakten Teilverkauf -> verkauft den Rest oder nennt ihn")


def test_210_kill_ohne_depot_waehrend_der_bot_fragt():
    """Ein Mensch haelt 4 eigene Stuecke und hat 2 verkauft, der Bot hat gefragt, wessen das waren. Bevor eine Antwort kommt, drueckt jemand den
    Kill-Switch, und Trading 212 zeigt gerade kein Depot, oder ein leeres. Der Bot verkauft die 3, die sicher ihm gehoeren, und nennt die
    uebrigen 2. Von den 4 des Menschen nimmt er nichts, auch wenn dessen Zahl inzwischen anders in der Datei steht, und auch nicht, wenn
    jemand gleich noch einmal drueckt, waehrend der Verkauf noch wartet. Mehr als seine 5 verkauft er nie."""
    for leer in (False, True):
        for berichtigt, verkauft in ((None, 3.0), (6.0, 1.0), (0.0, 5.0)):
            w = gefragt(halten())
            if berichtigt is not None:
                w.eigene(berichtigt)
            w.b.get_portfolio, w.b.plan = (lambda: []) if leer else nicht_erreichbar, ["wartet"]
            druecken(w); zu, fehler, dauer = druecken(w)
            assert w.b.offen[0]["order"]["quantity"] == -verkauft and w.b.nr == 2 and not zu, (leer, berichtigt, w.b.offen, zu)
            rest = f"{5.0 - verkauft:g} Stück sind NICHT verkauft"
            assert any(rest in f for f in fehler) == (verkauft < 5) and dauer < 60, (leer, berichtigt, fehler)
    print("OK 210: Kill-Switch ohne Depot bei offener Frage -> verkauft wird nur, was sicher dem Bot gehoert")


def test_211_kill_ohne_verkauf_heisst_nicht_geschlossen():
    """Der Kill-Switch verkauft nichts: Ein Kauf wartet noch, und er storniert ihn. Oder das Programm endete, kurz bevor ein Kauf rausging. Dann
    meldet er den ETF nicht als verkauft."""
    w = Welt(); w.b.plan = ["wartet"]; w.tick(); zu, fehler, _ = druecken(w)
    assert not zu and not fehler and not w.b.offen and not w.orders, (zu, fehler, w.orders)
    w = Welt(); w.b.plan = ["absturz_davor"]; stirbt(w); w.neustart(); Uhr.weiter(900); zu, fehler, _ = druecken(w)
    assert not zu and any("Der letzte Kauf (1.66 Stück) ist noch ungeklärt" in f for f in fehler) and not w.orders, (zu, fehler)
    print("OK 211: nichts verkauft -> der Kill-Switch meldet auch nichts als verkauft")


def test_212_ein_hauch_zu_wenig_neben_eigenen():
    """Im Depot liegen 0,003 Stueck weniger, als im Journal stehen (vom Runden), dazu 4 eigene des Menschen. Der Bot verkauft alles, auf ein
    Signal hin oder mit dem Kill-Switch. Die 30 Cent sind danach auch aus dem Journal, und der Bot fragt niemanden danach."""
    for signal in (True, False):
        w = halten("tief" if signal else "hoch"); w.b.erlaubt = w.b.gelernt = 3; w.b.pos[TK] = (8.997, 100.0); w.eigene(4.0)
        if signal:
            w.tick(16)
        else:
            druecken(w); w.s["strategy_mode"] = "swing"; w.neustart(); w.tick(16)
        assert w.orders == [5.0, -4.997] and round(w.broker, 6) == 4.0 and not w.lose, (signal, w.orders, w.journal)
        assert not w.sperre.exists() and not w.zustand.get("frage"), (signal, MELDUNGEN)
    print("OK 212: ein Rest vom Runden neben eigenen Stuecken ist keine Frage wert")


def test_213_historie_zeigt_nur_die_zweite_order_des_menschen():
    """Ein Mensch kauft 4 Stueck fuer sich und verkauft 2 davon wieder. Die Order-Historie zeigt zuerst nur den Verkauf, den Kauf erst nach fuenf
    Minuten. Bis dahin sieht es so aus, als haette er 2 vom Bot verkauft. Das Depot passt aber nicht dazu, also traegt der Bot nichts aus: Seine 5
    bleiben im Journal und werden am naechsten Tag genau so verkauft."""
    w = halten(); w.b.historie_nach = 300.0; mensch(w, 4.0); w.b.historie_nach = 0.0; mensch(w, -2.0); w.tick(16)
    assert w.journal == 5.0 and w.verkauft() == [] and w.broker == 7.0, (w.journal, w.verkauft())
    Boerse.lage = "tief"; morgen(w, 4)
    assert w.orders[-1] == -5.0 and w.broker == 2.0 and not w.lose, w.orders
    print("OK 213: zeigt die Order-Historie erst einen Teil, traegt der Bot nichts aus")


def test_214_zurueckgekauft_und_wieder_verkauft():
    """Ein Mensch verkauft 2 der 5 Stueck des Bots und gibt sie frei. Am naechsten Tag kauft der Bot nach, danach verkauft der Mensch noch einmal
    eines. Das erste Mal ist laengst erledigt und zaehlt nicht mehr mit: Der Bot traegt genau dieses eine aus."""
    w = halten(); mensch(w, -2.0); w.tick(4); w.sperre.unlink(); morgen(w, 3); hatte = w.journal
    assert w.b.nr == 2 and hatte == w.broker == 4.0, (w.orders, hatte)          # der halbe Kontostand, der ist jetzt kleiner
    morgen(w, 2); mensch(w, -1.0); w.tick(4)
    assert w.journal == w.broker == 3.0 and (1.0, 100.0) in w.verkauft() and not meldung("Bestand unklar"), (w.journal, w.verkauft(), MELDUNGEN)
    print("OK 214: ein frueherer Verkauf von Hand zaehlt nach dem naechsten Kauf nicht mehr mit")


def test_215_kill_neben_halb_ausgefuehrtem_teilverkauf():
    """Der Bot verkauft 3,33 der 5 Stueck, die Order wartet bei Trading 212. Jemand drueckt den Kill-Switch. Der schickt die uebrigen 1,67 hinterher,
    aber die Antwort geht verloren, und diese Order kommt nie an. Eine Viertelstunde spaeter sind von der ersten genau 1,67 ausgefuehrt. Beim
    zweiten Druck sieht das aus, als waere es die zweite gewesen. Der Bot raet nicht. Ist die erste ganz ausgefuehrt, verkauft er beim dritten
    Druck die 1,67, die noch da liegen."""
    w = halten("mitte"); w.b.plan = ["wartet", "unklar_weg"]; w.tick(); druecken(w)
    assert w.b.nr == 3 and w.broker == 5.0, (w.orders, w.b.offen)
    Uhr.weiter(900); w.b.pos[TK] = (3.33, 100.0); zu, fehler, _ = druecken(w)
    assert not zu and any("Verkauf von 1.67 Stück ist schon unterwegs" in f for f in fehler) and w.b.nr == 3, (zu, fehler)
    w.b.pos[TK] = (5.0, 100.0); w.b.ausfuehren(); Uhr.weiter(60); zu, fehler, _ = druecken(w)
    assert zu == [TK] and w.orders == [5.0, -3.33, -1.67] and w.broker == 0.0 and not w.lose, (zu, fehler, w.orders, w.journal)
    print("OK 215: Kill-Switch neben einem halb ausgefuehrten Teilverkauf -> es wird nicht geraten, welche Order es war")


def test_216_kill_nachdem_der_kauf_doch_ankam():
    """Der Bot kauft 3,34 Stueck nach. Bevor das im Depot zu sehen ist, drueckt jemand den Kill-Switch. Der verkauft die 1,66 von vorher, aber
    diese Order kommt nie an, und die Antwort geht verloren. Eine Viertelstunde spaeter liegen 5 Stueck im Depot, nur die Order-Historie zeigt
    noch nichts. Beim zweiten Druck gehen alle 5 raus."""
    w = aufstocken(); w.b.depot_nach, w.b.historie_nach, w.b.plan = 600.0, 3600.0, ["ok", "unklar_weg"]; w.tick(); druecken(w)
    assert w.orders == [1.66, 3.34] and w.b.nr == 3 and w.journal == 1.66, (w.orders, w.journal)
    w.b.depot_nach = 0.0; Uhr.weiter(900); zu, fehler, _ = druecken(w)
    assert w.orders == [1.66, 3.34, -5.0] and w.broker == 0.0, (w.orders, zu, fehler)
    print("OK 216: kam der Kauf doch noch an, verkauft der Kill-Switch beim zweiten Druck alles")


def test_217_zwei_halbe_verkaeufe_ohne_beleg():
    """Der Bot verkauft 3,33 der 5 Stueck, gleich danach der Kill-Switch die uebrigen 1,67. Beide werden nur zum Teil ausgefuehrt, zusammen 1,5 Stueck,
    und Trading 212 zeigt keine der beiden irgendwo. Am naechsten Handelstag gilt das Depot: Der Bot traegt genau diese 1,5 aus und handelt
    weiter. Jetzt soll alles raus, also verkauft er die 3,5, die noch da liegen."""
    w = halten("mitte"); w.b.plan = ["wartet", "wartet"]; w.tick(); druecken(w); w.b.offen = []; w.b.pos[TK] = (3.5, 100.0)
    w.neustart(); w.tick(20)
    assert w.journal == 5.0 and w.b.nr == 3, (w.journal, w.b.nr)
    Boerse.lage = "tief"; morgen(w, 14)
    assert sorted(w.verkauft()) == [(1.5, 100.0), (3.5, 100.0)] and w.orders[-1] == -3.5 and w.broker == 0.0 and not w.lose, (w.verkauft(), w.orders)
    print("OK 217: zwei halb ausgefuehrte Verkaeufe ohne Beleg -> am naechsten Tag gilt das Depot, und es geht weiter")


def test_218_kill_am_morgen_nach_einem_verlorenen_kauf():
    """Der Mensch haelt 4 eigene Stuecke. Gestern wollte der Bot nachkaufen, der Kauf kam nie an. Heute drueckt jemand gleich als Erstes den
    Kill-Switch. Der verkauft die 1,66 des Bots und hat nichts weiter zu melden, vor allem keinen Verkauf, den es nie gab."""
    w = mit_eigenen(aufstocken()); w.b.plan = ["unklar_weg"]; w.tick(3); Uhr.stelle("2027-01-14 09:30"); zu, fehler, _ = druecken(w)
    assert zu == [TK] and not fehler and w.orders == [1.66, -1.66] and w.broker == 4.0 and not w.lose, (zu, fehler, w.orders)
    print("OK 218: ein Kauf von gestern kam nie an -> der Kill-Switch verkauft den Rest und meldet nichts Falsches")


def test_219_kill_ohne_depot_und_der_bot_hat_nur_noch_wenige():
    """Der Mensch hat keine eigenen Stuecke. Von den 5 des Bots fehlen 2, und einen Beleg dafuer gibt es nicht. Der Bot hat gefragt. Danach kauft der
    Mensch 4 fuer sich, ohne es einzutragen. Beim Kill-Switch zeigt Trading 212 kein Depot. Der Bot verkauft genau die 3, die bei seiner Frage noch
    da lagen. Die 4 des Menschen bleiben liegen."""
    w = halten(); w.b.hand_sichtbar = False; mensch(w, -2.0); w.tick(12)
    assert w.zustand["frage"] == TK and w.journal == 5.0, w.zustand
    mensch(w, 4.0); w.b.get_portfolio = nicht_erreichbar; zu, fehler, _ = druecken(w)
    assert w.broker == 4.0 and w.b.nr == 2 and vom_bot(w) == 2.0, w.orders
    assert not zu and any("2 Stück sind NICHT verkauft" in f for f in fehler), (zu, fehler)
    print("OK 219: Kill-Switch ohne Depot -> nie mehr, als bei der offenen Frage noch da lag")


def test_220_veraltete_zahl_neben_einem_grossen_bestand():
    """Ein grosses Konto: Der Bot haelt 500 Stueck, der Mensch 3. In dessen Datei stehen aber noch 4. Jetzt soll alles raus. Nach dieser Rechnung sind
    nur 499 vom Bot, also verkauft er 499. Das letzte Stueck, 100 Euro, verschwindet nicht still aus dem Journal: Der Bot fragt danach, und
    stimmt die Zahl am naechsten Tag, verkauft er es."""
    w = halten("tief", bar=100000.0); w.b.pos[TK] = (503.0, 100.0); w.eigene(4.0); w.tick(13)
    assert w.orders == [500.0, -499.0] and w.journal == 1.0, (w.orders, w.journal)
    w.tick(12)
    assert w.zustand["frage"] == TK and meldung("dazu müssten 1 vom Bot kommen"), MELDUNGEN
    w.eigene(3.0); morgen(w, 3)
    assert w.orders[-1] == -1.0 and w.broker == 3.0 and not w.lose, (w.orders, w.journal)
    print("OK 220: eine veraltete Zahl kostet kein Stueck des Bots")


def test_221_in_einem_etf_zu_viel_im_anderen_zu_wenig():
    """Zwei ETFs, von jedem haelt der Bot 4 Stueck. Von einem hat ein Mensch 4 eigene und verkauft 2, vom anderen kauft er eines dazu und traegt es nicht
    ein. In derselben Minute soll der Bot beide ganz verkaufen. Er sieht erst in beiden nach: Vom zweiten gehen seine 4 raus, vom ersten nur
    die 2, die sicher ihm gehoeren."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.4, ETF2: 0.4}; w.tick(4)
        w.b.pos[TK] = (8.0, 100.0); w.eigene(4.0); Zwei.soll = {ETF: 0.0, ETF2: 0.0}; Uhr.stelle("2027-01-13 10:00")
        mensch(w, -2.0); w.b.mensch(TK2, 1.0); w.tick(16)
        je = {tk: [round(o["stueck"], 6) for o in w.b.orders if o["ticker"] == tk and not o["id"].startswith("hand")] for tk in (TK, TK2)}
        assert je == {TK: [4.0, -2.0], TK2: [4.0, -4.0]}, (je, MELDUNGEN)
        assert w.zustand["frage"] == TK and w.broker == 4.0 and round(w.b.pos[TK2][0], 6) == 1.0, (w.zustand, w.b.pos)
    print("OK 221: in einem ETF zu viel, im anderen zu wenig -> der Bot handelt erst, wenn er beide geprueft hat")


def test_222_angenommener_verkauf_verschwindet_und_das_depot_kommt_leer():
    """Trading 212 hat den Verkauf aller Stuecke angenommen, danach ist er nirgends mehr zu finden, ausgefuehrt wurde er nie. Am naechsten
    Morgen kommt das Depot beim ersten Blick leer an. Das beweist keinen Verkauf: Der Bot bucht nichts aus, sieht wieder hin und verkauft dann."""
    w = halten("tief"); w.b.plan = ["wartet"]; w.tick(); w.b.offen = []; w.tick(12)
    assert w.journal == 5.0 and w.zustand["absicht"], w.zustand
    w.b.stoerung = True; morgen(w, 1); w.b.stoerung = False
    assert w.journal == 5.0, w.verkauft()
    w.tick(8)
    assert w.orders == [5.0, -5.0] and w.verkauft() == [(5.0, 100.0)] and not w.broker and not meldung("unbekannte"), (w.orders, w.verkauft(), MELDUNGEN)
    print("OK 222: ein leeres Depot am naechsten Morgen beweist keinen Verkauf")


def test_223_sperrdatei_kaputt_gespeichert_waehrend_einer_frage():
    """Zwei Stueck des Bots fehlen, und er fragt danach. Der Mensch oeffnet die Sperrdatei und speichert sie halb leer. Das ist keine Antwort:
    Der Bot traegt nichts aus und kauft nichts. Erst wenn die Datei weg ist, gelten die zwei als verkauft."""
    w = halten(); w.b.hand_sichtbar = False; w.b.mensch(TK, -2.0); w.tick(10)
    assert w.zustand["frage"] == TK and w.sperre.exists()
    w.sperre.write_text('{"gesperrt": tr', encoding="utf-8"); w.tick(4)
    assert w.zustand["frage"] == TK and w.journal == 5.0 and vom_bot(w) == 5.0, (w.zustand, w.orders)
    w.sperre.unlink(); w.tick(3)
    assert w.journal == 3.0 and not w.zustand["frage"], w.zustand
    print("OK 223: eine kaputte Sperrdatei ist keine Antwort auf die Frage")


def test_224_nach_dem_kill_switch_keine_falsche_erklaerung():
    """Die Antwort auf den Verkauf des Kill-Switch geht verloren, oder beim Senden passiert etwas Unerwartetes. Angekommen ist er nie. Dass das offen
    ist, hat der Mensch schon erfahren. Startet der Bot danach wieder, wartet er bis zum naechsten Handelstag. Er behauptet dabei nicht, das
    Programm sei beim Senden abgestuerzt. Dann steht fest, dass nichts verkauft ist, und er macht mit seinem Plan weiter."""
    for unerwartet in (False, True):
        w = halten(); w.b.plan = ["unklar_weg"]
        if unerwartet:
            def senden(*a, _echt=w.b.place_market_order):
                with contextlib.suppress(Exception):
                    _echt(*a)
                raise ValueError("Antwort nicht zu verstehen")
            w.b.place_market_order = senden
        zu, fehler, _ = druecken(w)
        assert not zu and any("Verkauf von 5 Stück ist schon unterwegs" in f and "ungeklärt" in f for f in fehler), (unerwartet, zu, fehler)
        w.neustart(); w.tick(14)
        assert w.zustand["notverkauf"] and w.journal == 5.0 and not meldung("Das Programm endete genau beim Senden"), (unerwartet, w.zustand, MELDUNGEN)
        morgen(w)
        assert w.zustand["notverkauf"] == [] and w.zustand["erledigt"] and w.journal == w.broker == 5.0 and w.b.nr == 2, (unerwartet, w.zustand, w.orders)
    print("OK 224: nach dem Kill-Switch erklaert der Bot eine verlorene Antwort nicht mit einem Absturz")


def test_225_datei_geloescht_statt_geleert():
    """Der Mensch hat 2 eigene Stuecke, der Bot 5. Gekauft hat die noch eine aeltere Version des Bots, die sich nicht gemerkt hat, wie viele der
    Mensch da schon hatte. Der verkauft jetzt seine 2 und loescht eigene_bestaende.json, statt {} zu speichern. Am Tag darauf verkauft er
    eines vom Bot. Ausgetragen wird genau dieses eine, nicht auch noch seine 2. Ein Neustart dazwischen aendert daran nichts."""
    for neustart in (False, True):
        w = Welt(); Boerse.lage = "hoch"; Uhr.stelle("2027-01-12 09:00"); mensch(w, 2.0); w.eigene(2.0); w.am("2027-01-12 10:00")
        alt = w.zustand; del alt["daneben"]; state_file.schreiben(w.ordner / "etf_modus.json", alt); w.neustart()
        morgen(w, 2); mensch(w, -2.0); (w.ordner / "eigene_bestaende.json").unlink(); w.tick(3)
        assert w.journal == w.broker == 5.0, (w.journal, w.broker)
        if neustart:
            w.neustart()
        morgen(w, 2); mensch(w, -1.0); w.tick(4)
        assert w.verkauft() == [(1.0, 100.0)] and w.journal == w.broker == 4.0, (neustart, w.verkauft(), w.broker)
    print("OK 225: Datei geloescht statt geleert -> ausgetragen wird nur, was dem Bot gehoerte")


def test_226_zwei_gleich_grosse_verkaeufe_kurz_nacheinander():
    """Der Bot verkauft 2,5 seiner 5 Stueck, und kurz darauf drueckt jemand den Kill-Switch. Das Depot zeigt den ersten Verkauf da noch nicht. Die Order
    ueber die anderen 2,5 kommt nie an, und die Antwort darauf geht verloren. Am naechsten Handelstag entscheidet das Depot: Verkauft ist nur
    die eine Haelfte. Die andere bleibt im Journal, und der Bot haelt sie nicht fuer Stuecke eines Menschen."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.5, ETF2: 0.0}; w.tick(3)
        Zwei.soll = {ETF: 0.25, ETF2: 0.0}; w.b.plan, w.b.depot_nach = ["ok", "unklar_weg"], 300.0; w.am("2027-01-13 10:00"); druecken(w)
        assert w.orders == [5.0, -2.5] and w.b.nr == 3, w.orders
        w.neustart(); w.tick(16); morgen(w)
        assert w.journal == w.broker == 2.5 and w.verkauft() == [(2.5, 100.0)], (w.journal, w.broker, w.verkauft())
        assert not w.sperre.exists() and not meldung("unbekannte Stücke"), MELDUNGEN
    print("OK 226: zwei gleich grosse Verkaeufe kurz nacheinander -> gebucht wird nur der, den es gab")


def test_227_kill_ohne_depot_verkauft_nicht_zweimal():
    """Wie in 210: Offen ist, wessen 2 Stueck fehlen, 4 gehoeren dem Menschen, und das Depot kommt leer an oder gar nicht. Diesmal geht der Notverkauf
    sofort durch und steht gleich in der Historie. Der Kill-Switch sieht danach noch einmal nach, was uebrig ist. Verkaufen darf er davon
    nichts mehr, es koennten die Stuecke des Menschen sein. Er nennt den Rest."""
    for leer in (False, True):
        for berichtigt, verkauft in ((None, 3.0), (6.0, 1.0)):
            w = gefragt(halten())
            if berichtigt is not None:
                w.eigene(berichtigt)
            w.b.get_portfolio = (lambda: []) if leer else nicht_erreichbar
            zu, fehler, _ = druecken(w)
            assert w.orders == [5.0, -2.0, -verkauft] and not zu, (leer, berichtigt, w.orders, zu)
            assert any(f"{5.0 - verkauft:g} Stück sind NICHT verkauft" in f for f in fehler), (leer, berichtigt, fehler)
    print("OK 227: Kill-Switch ohne Depot bei offener Frage -> ein Verkauf, auch wenn er gleich durchgeht")


def test_228_bis_zum_abend_war_der_bestand_unklar():
    """Heute will der Bot verkaufen. Erst fehlen noch Kurse, dann zeigt das Depot bis zum Abend 2 Stueck zu wenig, und die Order-Historie antwortet
    nicht. Kurz nach Handelsschluss ist alles wieder da. Die Meldung am Abend nennt, woran es lag: am Bestand, nicht an den Kursen."""
    w = halten("tief"); Boerse.datenstand = date(2027, 1, 11); w.tick(); Boerse.datenstand = None
    w.b.pos[TK], w.b.historie_weg = (3.0, 100.0), True; w.tick(40, abstand=600)
    assert w.orders == [5.0] and not meldung("heute nicht gehandelt"), MELDUNGEN
    w.b.pos[TK], w.b.historie_weg = (5.0, 100.0), False; w.am("2027-01-13 17:01")
    assert w.orders == [5.0] and meldung("Grund: Der Bestand im Depot ist noch nicht geklärt"), MELDUNGEN
    print("OK 228: der Bestand war bis zum Abend unklar -> das steht in der Meldung")


def test_229_ein_hauch_zu_wenig_und_der_mensch_verkauft():
    """Im Depot liegen 4,995 Stueck, im Journal stehen 5: So ein halber Euro vom Runden stoert den Bot nicht. Jetzt verkauft der Mensch 2 davon, und
    genau das steht in der Order-Historie. Der Bot traegt die 2 aus und meldet es. Er fragt nicht nach, nur weil der halbe Euro noch fehlt."""
    w = halten(); w.b.pos[TK] = (4.995, 100.0); w.tick(2)
    assert w.journal == 5.0 and not MELDUNGEN, (w.journal, MELDUNGEN)
    mensch(w, -2.0); w.tick(12)
    assert w.verkauft() == [(2.0, 100.0)] and w.journal == 3.0 and not w.zustand.get("frage"), (w.verkauft(), MELDUNGEN)
    assert meldung("2 Stück außerhalb des Bots verkauft") and len(MELDUNGEN) == 1 and vom_bot(w) == 5.0, MELDUNGEN
    print("OK 229: ein Hauch zu wenig im Depot -> ein Verkauf von Hand wird trotzdem gebucht")


def test_230_beim_eintragen_ging_die_uhr_nach():
    """Der Bot haelt 5 Stueck und ist gerade aus. Ein Mensch hat 2 eigene gekauft, eingetragen und wieder verkauft. Spaeter kauft er 1,5 und traegt auch die
    ein. Dabei geht die Uhr des Rechners elf Minuten nach: Es sieht aus, als haette er die Zahl schon vor dem Kauf gespeichert. Er verkauft die
    1,5 wieder und kauft 2,1 andere. Dann laeuft der Bot wieder, und die Uhr stimmt. Von seinen 5 fehlt keins, also traegt er auch keins aus."""
    w = halten()
    mensch(w, 2.0); Uhr.weiter(120); w.eigene(2.0); Uhr.weiter(120); mensch(w, -2.0); Uhr.weiter(1800)
    mensch(w, 1.5); Uhr.weiter(120 - 660); w.eigene(1.5); Uhr.weiter(660 + 120)
    mensch(w, -1.5); Uhr.weiter(120); mensch(w, 2.1); Uhr.weiter(120)
    w.neustart(); w.tick(20)
    assert not w.verkauft() and w.journal == vom_bot(w) == 5.0 and not meldung("von Hand verkauft"), (w.verkauft(), MELDUNGEN)
    w.eigene(2.1); Boerse.lage = "tief"; morgen(w)
    assert vom_bot(w) == 0.0 and w.broker == 2.1 and not w.lose, (w.orders, w.broker)
    print("OK 230: Uhr ging beim Eintragen nach -> dem Bot fehlt nichts, er traegt nichts aus")


def test_231_zweimal_gleich_viel_und_der_zweite_verkauf_fehlt_in_der_historie():
    """Der Bot verkauft zweimal gleich viele Stuecke: erst die eine Haelfte und am Tag darauf die andere, oder von zwei ETFs kurz nacheinander alles.
    Auf den zweiten Verkauf kommt keine Antwort, und in der Order-Historie taucht er nie auf. Im Depot fehlen die Stuecke aber. Am naechsten
    Handelstag bucht der Bot ihn deshalb aus. Mit dem ersten Verkauf verwechselt er ihn nicht, und er fragt nicht nach."""
    for zwei_titel in (False, True):
        with zwei_etfs() as w:
            Zwei.soll = {ETF: 0.4, ETF2: 0.4} if zwei_titel else {ETF: 0.5, ETF2: 0.0}; w.tick(4)
            Zwei.soll = {ETF: 0.0, ETF2: 0.0} if zwei_titel else {ETF: 0.25, ETF2: 0.0}; w.am("2027-01-13 10:00", 1 if zwei_titel else 4)
            assert len(w.b.orders) == (3 if zwei_titel else 2) and not w.zustand["absicht"], (zwei_titel, w.b.orders, w.zustand)
            w.b.plan, w.b.historie_nach = ["unklar_da"], 1e12
            if zwei_titel:
                w.tick(12)
            else:
                Zwei.soll = {ETF: 0.0, ETF2: 0.0}; w.am("2027-01-14 10:00", 12)
            menge = w.b.orders[-1]["stueck"]
            assert menge == w.b.orders[-2]["stueck"] < 0 and not w.b.pos and w.zustand["absicht"], (zwei_titel, w.b.orders, w.zustand)
            morgen(w, 12)
            verkauft = [stueck for stueck, _ in w.verkauft()]
            assert verkauft == [-menge, -menge] and not w.e.journal.get_all_open_trades() and not w.zustand.get("frage"), (zwei_titel, verkauft, MELDUNGEN)
            assert not w.sperre.exists() and len(w.b.orders) == (4 if zwei_titel else 3), (zwei_titel, w.b.orders)
    print("OK 231: zweimal gleich viel verkauft, der zweite fehlt in der Historie -> gebucht wird er trotzdem")


def ohne_daten(w):
    """Der Server war weg, und der Bot faengt mit leerem data-Ordner neu an. Mit einer aelteren Sicherung ist es dasselbe: Von allem danach weiss er
    nichts."""
    schnelle_datenbank.schliessen()
    for datei in w.ordner.iterdir():
        datei.unlink()
    w.neustart(); MELDUNGEN.clear()


def test_232_kill_switch_nach_einer_aelteren_sicherung():
    """Der Bot hat 1,66 Stueck gekauft und weiss davon nichts mehr. Der Kill-Switch verkauft sie nicht, es koennten die eines Menschen sein. Er nennt sie
    aber, statt nur „keine Position“ zu sagen. Was der Mensch als seines eingetragen hat, zaehlt nicht mit. In einem anderen Modus nennt er sie nur, wenn
    der Bot laut Sicherung schon im ETF-Modus lief. Mit „alles verkaufen“ ist danach nichts mehr zu nennen. Kann er gar nicht ins Depot sehen, sagt
    er auch das."""
    for modus, eigene, nennt in (("etf", 0.0, 1.66), ("etf", 1.0, 0.66), ("etf", 1.66, 0.0), ("swing", 0.0, 0.0), ("swing, frueher etf", 0.0, 1.66)):
        w = Welt(); w.tick(); ohne_daten(w)
        if "frueher" in modus:
            (w.ordner / "etf_modus.json").write_text(json.dumps({"tag": "2027-01-11"}), encoding="utf-8"); w.neustart()
        if eigene:
            w.eigene(eigene)
        w.s["strategy_mode"] = modus.split(",")[0]
        res = w.e.kill()
        assert res["closed_positions"] == [] and w.broker == 1.66, (modus, eigene, res, w.broker)
        assert len(res["errors"]) == bool(nennt), (modus, eigene, res)
        assert not nennt or f"liegen noch {nennt:g} Stück, von denen der Bot nichts weiß" in res["errors"][0], (modus, eigene, res)
    for mal, text in ((3, "liegen noch 1.66 Stück"), (99, "Das Depot war nicht abrufbar")):      # Er versucht es viermal. Klappt es nie, sagt er das
        w = Welt(); w.tick(); ohne_daten(w); faellt_aus(w.b, "get_portfolio", mal)
        res = w.e.kill()
        assert res["closed_positions"] == [] and w.broker == 1.66 and w.e._stop_event.is_set(), (mal, res)
        assert len(res["errors"]) == 1 and text in res["errors"][0], (mal, res)
    w = halten(); w.b.get_portfolio = nicht_erreichbar        # von diesen 5 weiss er und verkauft sie. Ob dort noch mehr liegt, weiss er nicht
    assert "Das Depot war nicht abrufbar" in str(w.e.kill()["errors"]) and w.orders == [5.0, -5.0], w.orders
    w = Welt(); w.tick(); ohne_daten(w)
    res = w.e.kill(liquidate_all=True)
    assert not w.b.pos and len(res["closed_positions"]) == 1 and not res["errors"], (res, w.b.pos)
    print("OK 232: Kill-Switch nach einer aelteren Sicherung -> er nennt die Stuecke, von denen der Bot nichts mehr weiss")


def test_233_ein_vergessener_kauf_wartet_noch():
    """Ein Kauf wartet beim Broker, da faellt der Server aus, und danach weiss der Bot nichts mehr davon. Er kauft kein zweites Mal, solange die Order
    dort liegt, und nennt am Abend den Grund. Wird sie doch noch ausgefuehrt, fragt er nach den Stuecken. Loescht sie jemand, kauft er selbst.
    Ob sie ausgefuehrt oder geloescht wurde, weiss er erst, wenn das Depot nachgekommen ist. Darauf wartet er fuenf Minuten.
    Die Order eines Menschen haelt ihn nicht auf."""
    for ausgang in ("ausgefuehrt", "spaet im Depot", "geloescht", "bis zum Abend"):
        w = Welt(); w.b.plan = ["wartet"]; w.tick()
        assert not w.b.pos and len(w.b.offen) == 1, (w.b.pos, w.b.offen)
        ohne_daten(w); w.tick(3)
        assert w.b.nr == 1 and not w.b.orders, (ausgang, w.b.orders)
        if ausgang == "ausgefuehrt":
            w.b.ausfuehren(); w.tick(5)
            assert w.b.nr == 1 and w.orders == [1.66] and meldung("unbekannte Stücke"), (w.b.orders, MELDUNGEN)
        elif ausgang == "spaet im Depot":
            w.b.depot_nach = w.b.historie_nach = 200; w.b.ausfuehren(); w.tick(8)
            assert w.b.nr == 1 and w.orders == [1.66] and meldung("unbekannte Stücke"), (w.b.orders, MELDUNGEN)
        elif ausgang == "geloescht":
            w.b.offen.clear(); w.tick(4)
            assert w.b.nr == 1 and not w.b.orders, w.b.orders
            w.tick(2)
            assert w.b.nr == 2 and w.orders == [1.66] and w.journal == 1.66, (w.b.orders, w.journal)
        else:
            w.am("2027-01-12 17:05", 2)
            assert w.b.nr == 1 and meldung("nicht gehandelt") and "wartet schon eine Order" in str(MELDUNGEN), MELDUNGEN
    w = Welt()
    with ersetzt(w.b, "get_open_orders", nicht_erreichbar):
        w.tick(2)
        assert not w.b.orders, w.b.orders                 # ob dort eine wartet, weiss er nicht: noch nicht kaufen
    w.tick()
    assert w.orders == [1.66], w.orders
    w = Welt(); w.b.offen.append(w.b._zeile("hand9", TK, 1.0, "NEW")); w.tick()
    assert w.orders == [1.66], w.orders
    print("OK 233: ein vergessener Kauf wartet noch beim Broker -> kein zweiter")


def test_234_unbekannte_stuecke_fehlen_im_naechsten_depot():
    """Nach einem Ausfall weiss der Bot nichts mehr von seinen 1,66 Stueck. Im ersten Durchlauf sieht er sie im Depot und kauft nicht. Im zweiten
    kommt das Depot leer an. Er kauft trotzdem nicht, sonst haette er doppelt so viel wie geplant. Danach fragt er nach den Stuecken.
    Hat ein Mensch eigene Stuecke, die nicht eingetragen sind, und verkauft sie gleich wieder, kauft der Bot nach zwei Durchlaeufen ohne sie."""
    w = Welt(); w.tick(); ohne_daten(w); w.tick()
    w.b.stoerung = True; w.tick(); w.b.stoerung = False
    assert w.orders == [1.66], w.orders
    w.tick(3)
    assert w.orders == [1.66] and meldung("unbekannte Stücke"), (w.orders, MELDUNGEN)
    w = Welt(); mensch(w, 1.0); w.tick()
    mensch(w, -1.0); w.tick()
    assert w.orders == [1.0, -1.0], w.orders
    w.tick()
    assert w.orders == [1.0, -1.0, 1.66] and not meldung("unbekannte Stücke"), (w.orders, MELDUNGEN)
    print("OK 234: unbekannte Stuecke, und das naechste Depot kommt leer an -> kein zweiter Kauf")


def blicke(w, *reihe):
    """So kommt das Depot bei den naechsten Abfragen an: "da" = richtig, "leer" = ohne die Stuecke. Die letzte Angabe gilt auch danach."""
    echt, rest = w.b.get_portfolio, list(reihe)
    w.b.get_portfolio = lambda: echt() if (rest.pop(0) if len(rest) > 1 else rest[0]) == "da" else []


def test_235_letzter_blick_ins_depot_vor_dem_kauf():
    """Nach einem Ausfall weiss der Bot nichts mehr von seinen 1,66 Stueck, und gleich die erste Abfrage des Depots kommt leer an. Direkt vor dem Kauf
    sieht er noch einmal hin, findet sie und kauft nicht. Ist das Depot genau dann nicht abrufbar, kauft er auch nicht. Danach geht es normal weiter."""
    w = Welt(); w.tick(); ohne_daten(w); blicke(w, "leer", "da"); w.tick()
    assert w.orders == [1.66], w.orders
    w.tick(2)
    assert w.orders == [1.66] and meldung("unbekannte Stücke"), (w.orders, MELDUNGEN)
    w = Welt(); echt, rufe = w.b.get_portfolio, []

    def zweite_scheitert():
        rufe.append(1)
        return nicht_erreichbar() if len(rufe) == 2 else echt()
    w.b.get_portfolio = zweite_scheitert; w.tick()
    hindernis = w.e._etf_modus().stand(w.s)["hindernis"] or ""
    assert w.b.nr == 0 and "Das Depot ist gerade nicht abrufbar" in hindernis, (w.orders, hindernis)
    w.tick()
    assert w.orders == [1.66], w.orders
    print("OK 235: direkt vor dem Kauf liegen doch schon Stuecke im Depot -> kein zweiter Kauf")


def test_236_kill_switch_und_das_depot_kommt_unvollstaendig_an():
    """Im Depot liegen 1,66 Stueck, von denen der Bot nichts mehr weiss. Der Kill-Switch sieht mindestens zweimal hin und nennt sie, auch wenn sie in
    einer der Antworten fehlen. Sind sie nach 5 und nach 8 Sekunden weg, war es nur ein Verkauf von eben, und er nennt sie nicht."""
    for reihe, nennt, sekunden in ((("da",), True, 5), (("da", "leer", "da"), True, 8), (("leer", "da"), True, 5), (("da", "leer", "leer"), False, 8),
                                   (("leer",), False, 5)):
        w = Welt(); w.tick(); ohne_daten(w); blicke(w, *reihe)
        _, fehler, dauer = druecken(w)
        assert ("liegen noch 1.66 Stück" in str(fehler)) == nennt and len(fehler) == nennt and dauer == sekunden, (reihe, fehler, dauer)
    w = halten(); w.b.pos[TK] = (7.0, 100.0); w.tick(3)               # 2 davon kennt er nicht, und danach fehlen sie einmal
    blicke(w, "da", "da", "leer", "da"); zu, fehler, _ = druecken(w)
    assert w.orders == [5.0, -5.0] and "liegen noch 2 Stück" in str(fehler), (w.orders, zu, fehler)
    w = halten(); w.b.pos[TK] = (7.0, 100.0); w.tick(3); w.b.depot_nach = 60.0       # das Depot zeigt auch seine 5 noch lange: Die zaehlen nicht mit
    zu, fehler, _ = druecken(w)
    assert zu == [TK] and w.orders == [5.0, -5.0] and "liegen noch 2 Stück" in str(fehler), (w.orders, zu, fehler)
    with zwei_etfs() as w:                                              # zwei ETFs, und in zwei Antworten fehlt jedes Mal ein anderer
        Zwei.soll = {ETF: 0.5, ETF2: 0.25}; w.tick(4); ohne_daten(w)
        echt, reihe = w.b.get_portfolio, iter([{TK, TK2}, {TK}, {TK2}, {TK, TK2}])
        w.b.get_portfolio = lambda: (lambda da: [p for p in echt() if p.ticker in da])(next(reihe))
        _, fehler, _ = druecken(w)
        assert len(fehler) == 2 and TK in str(fehler) and TK2 in str(fehler), fehler
    print("OK 236: Kill-Switch sieht mehrmals ins Depot -> eine unvollstaendige Antwort verschweigt nichts")


def test_237_kill_switch_und_ein_vergessener_kauf_wartet_noch():
    """Ein Kauf wartet beim Broker, da faellt der Server aus, und danach weiss der Bot nichts mehr davon. Der Kill-Switch storniert ihn und sagt es.
    Geht das nicht, oder nennt Trading 212 die Herkunft nicht, soll der Mensch nachsehen. Orders des Menschen bleiben, wie sie sind, und
    den eigenen Kauf, von dem der Bot weiss, storniert er wie bisher."""
    for fall, text, wartet in (("", "Er ist storniert", 0), ("geht nicht", "ließ sich nicht stornieren", 1), ("ohne Herkunft", "Ist er nicht von dir", 1)):
        w = Welt(); w.b.herkunft = fall != "ohne Herkunft"; w.b.plan = ["wartet"]; w.tick(); ohne_daten(w)
        if fall == "geht nicht":
            w.b.cancel_order = nicht_erreichbar
        zu, fehler, _ = druecken(w)
        assert not zu and len(w.b.offen) == wartet and not w.b.orders, (fall, zu, w.b.offen)
        assert len(fehler) == 1 and "wartete noch ein Kauf über 1.66 Stück" in fehler[0] and text in fehler[0], (fall, fehler)
    w = Welt(); w.b.offen += [w.b._zeile("hand9", TK, 1.0, "NEW"), w.b._zeile("7", TK, -1.0, "NEW"), w.b._zeile("8", "AAPL_US_EQ", 1.0, "NEW")]
    _, fehler, _ = druecken(w)
    assert not fehler and len(w.b.offen) == 3, (fehler, w.b.offen)       # ein Kauf des Menschen, ein Verkauf, ein anderer Titel
    w = Welt(); w.b.plan = ["wartet"]; w.tick(); _, fehler, _ = druecken(w)
    assert not fehler and not w.b.offen and not w.b.orders, (fehler, w.b.offen)
    w = Welt(); w.b.plan = ["wartet"]; w.tick(); w.b.cancel_order = nicht_erreichbar; _, fehler, _ = druecken(w)
    assert len(fehler) == 1 and "Der letzte Kauf (1.66 Stück) ist noch ungeklärt" in fehler[0], fehler
    print("OK 237: Kill-Switch, und ein vergessener Kauf wartet noch -> storniert und gesagt")


def test_238_das_depot_kommt_zweimal_leer_an():
    """Nach einem Ausfall weiss der Bot nichts mehr von seinen 1,66 Stueck, und das Depot kommt leer an, auch beim letzten Blick vor dem Kauf. Laut
    Kontostand steckt aber Geld in Wertpapieren. Dann kauft er nicht, auch ueber viele Durchlaeufe, und nennt am Abend den Grund. Kommt das Depot wieder
    richtig an, fragt er nach den Stuecken. Ist nur der Kontostand nicht abrufbar, wartet er auch. Ein Rest unter 1 Euro haelt ihn nicht auf, und ein
    Depot, das wirklich leer ist, erst recht nicht."""
    w = Welt(); w.tick(); ohne_daten(w); blicke(w, "leer"); w.tick(12)
    hindernis = w.e._etf_modus().stand(w.s)["hindernis"] or ""
    assert w.orders == [1.66] and "es kam leer an, laut Kontostand steckt aber Geld in Wertpapieren" in hindernis, (w.orders, hindernis)
    w.am("2027-01-12 17:05", 2)
    assert w.orders == [1.66] and meldung("nicht gehandelt") and "es kam leer an" in str(MELDUNGEN), (w.orders, MELDUNGEN)
    w = Welt(); w.tick(); ohne_daten(w); blicke(w, *["leer"] * 8, "da"); w.tick(4)
    assert w.orders == [1.66] and not meldung("unbekannte Stücke"), (w.orders, MELDUNGEN)
    w.tick(3)
    assert w.orders == [1.66] and meldung("unbekannte Stücke"), (w.orders, MELDUNGEN)
    for invested, kauft in ((0.0, True), (0.99, True), (1.01, False), (None, False)):
        w = Welt(); echt = w.b.get_account_cash
        # Der Durchlauf selbst bekommt den richtigen Kontostand, nur die Frage direkt vor dem Kauf diesen hier. Sie kommt gleich nach dem Depot.
        letzte = []
        w.b.get_portfolio = lambda b=w.b, depot=w.b.get_portfolio: letzte.append("depot") or depot()

        def kontostand():
            if letzte.count("depot") < 2:
                return echt()
            if invested is None:
                nicht_erreichbar()
            konto = echt(); konto.invested = invested
            return konto
        w.b.get_account_cash = kontostand; w.tick()
        assert w.orders == ([1.66] if kauft else []), (invested, w.orders)
    print("OK 238: das Depot kommt zweimal leer an, laut Kontostand steckt aber Geld darin -> kein zweiter Kauf")


def test_239_leeres_depot_ist_kein_verkauf_von_hand():
    """Nach dem Einspielen einer aelteren Sicherung weiss der Bot von 5 Stueck, aber nicht mehr von 5 weiteren. Die verkauft der Mensch in der App,
    danach passt alles wieder. Spaeter kommt das Depot ein paar Minuten leer an, und in der Historie steht dieser Verkauf von Hand. Der Bot traegt
    seine 5 deshalb nicht aus, sondern fragt nach zehn Durchlaeufen. Die Frage erledigt sich, sobald das Depot wieder da ist. Fehlen sie nur in drei
    Durchlaeufen und sind beim frischen Blick wieder da, passiert gar nichts. In einem anderen Modus gilt dasselbe. Verkauft der Mensch wirklich
    alles, ist es nach drei Durchlaeufen ausgetragen, wie bisher."""
    def nach_der_sicherung(modus="etf"):
        w = halten(); w.b.place_market_order(TK, 5.0); w.b.mensch(TK, -5.0); w.s["strategy_mode"] = modus      # der Kauf steht in keiner Datei
        w.am("2027-01-13 12:00", 2)
        assert w.journal == w.broker == 5.0 and not w.sperre.exists(), (w.journal, w.broker, MELDUNGEN)
        return w
    for modus in ("etf", "swing"):
        w = nach_der_sicherung(modus); blicke(w, "leer"); w.tick(8)
        assert w.journal == 5.0 and not meldung(f"{TK} von Hand verkauft") and not w.sperre.exists(), (modus, w.journal, MELDUNGEN)
        w.tick(6)
        assert w.journal == 5.0 and w.sperre.exists() and meldung("unklar"), (modus, w.journal, MELDUNGEN)
        del w.b.get_portfolio; w.tick(2)                # ab jetzt wieder das richtige Depot
        assert w.journal == w.broker == 5.0 and not w.sperre.exists(), (modus, w.journal, MELDUNGEN)
        w = nach_der_sicherung(modus); w.b.mensch(TK, -5.0); w.tick(4)
        assert w.journal == 0.0 and meldung(f"{TK} von Hand verkauft"), (modus, w.journal, MELDUNGEN)
    w = nach_der_sicherung(); blicke(w, *["leer"] * 5, "da"); w.tick(2)
    w.tick()                                                          # der dritte Durchlauf beginnt leer, der frische Blick nicht
    assert w.journal == 5.0 and not MELDUNGEN, (w.journal, MELDUNGEN)
    print("OK 239: das Depot kommt leer an, und in der Historie steht ein alter Verkauf von Hand -> nichts austragen")


if __name__ == "__main__":
    for name, test in sorted((n, t) for n, t in globals().items() if n.startswith("test_")):
        test()
    print("ALLE TESTS BESTANDEN")
