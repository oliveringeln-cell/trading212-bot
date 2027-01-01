"""Tests fuer den ETF-Modus (app/etf_modus.py, app/kalender.py, app/strategy/etf_ziel.py).

Der ganze Durchlauf der Engine laeuft echt (`BotEngine._tick`), nur Broker, Uhr und Kurse sind nachgebaut.
Kein Netzwerk, kein Konto, kein echter API-Aufruf.
Start:  python tests/test_etf_modus.py   (aus dem Projektordner)"""
import functools, json, math, os, pathlib, random, statistics, sys, tempfile, threading, types, warnings
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pandas as pd

warnings.filterwarnings("ignore", category=DeprecationWarning)
import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import app.bot_engine as be
from app import etf_modus as em, journal, risk_manager
from app.config import DEFAULT_SETTINGS
from app.kalender import letzter_handelstag_vor, us_feiertage, us_offen, xetra_offen, xetra_schluss
from app.market_data import MarketDataError
from app.state import BotState
from app.strategy.etf_ziel import TAKTIKEN, H1Bremse, H1Drittel, Halten, ZuWenigDaten, ist_etf_trade
from app.trading212_client import (AccountCash, OrderNotSentError, OrderResult, OrderStatusUnknownError, Position,
                                   Trading212ApiError, Trading212Client)

BERLIN = ZoneInfo("Europe/Berlin")
TK, ETF, NDX = "SXRVd_EQ", "SXRV.DE", "^NDX"
MELDUNGEN: list = []
be.notify = lambda titel, text, **k: MELDUNGEN.append((titel, text))


# ================================================================ nachgebaute Welt
class Uhr:
    """Ersetzt Datum und Zeit in der Engine. `stelle("2027-01-12 10:00")` setzt die Uhr (deutsche Zeit)."""
    jetzt = datetime(2027, 1, 12, 10, 0, tzinfo=BERLIN)

    @classmethod
    def stelle(cls, text):
        cls.jetzt = datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=BERLIN)

    @classmethod
    def weiter(cls, sekunden):
        cls.jetzt = cls.jetzt + timedelta(seconds=sekunden)


class FakeDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return Uhr.jetzt.astimezone(tz) if tz else Uhr.jetzt.replace(tzinfo=None)


be.datetime = journal.datetime = risk_manager.datetime = FakeDatetime
be.time.time = be.time.monotonic = lambda: Uhr.jetzt.timestamp()
be.time.sleep = Uhr.weiter


class Boerse:
    """Kurse. `lage` bestimmt das Signal: "hoch" = 3/3, "mitte" = 1/3, "tief" = 0."""
    lage = "mitte"
    kurs = 100.0            # ETF-Kurs jetzt
    schluss = None          # letzter ETF-Schluss (None = wie Kurs)
    datenstand = None       # letzter Tag in den Nasdaq-Daten (None = aktuell)
    kursalter = 15          # Minuten
    kerzen = None           # die letzten 5-Minuten-Kurse, neueste zuletzt (None = nur eine Kerze mit `kurs`)
    etf_stand = None        # letzter Tag in den Tageskursen des ETF (None = aktuell)
    gestern_5m = None       # letzter 5-Minuten-Kurs vom Handelstag davor (None = den Tag gibt es dort auch nicht)
    abrufe = 0

    @classmethod
    def zurueck(cls):
        cls.lage, cls.kurs, cls.schluss, cls.datenstand, cls.kursalter, cls.abrufe = "mitte", 100.0, None, None, 15, 0
        cls.kerzen = cls.etf_stand = cls.gestern_5m = None


@functools.lru_cache(maxsize=None)
def us_tage(bis):
    """Die letzten 320 US-Handelstage bis einschliesslich `bis`."""
    tage, t = [], bis
    while len(tage) < 320:
        if us_offen(t):
            tage.append(t)
        t -= timedelta(days=1)
    return tage[::-1]


def fake_candles(symbol, timeframe, period=None, timeout_seconds=20):
    if symbol.startswith("fred:"):          # die zweite Quelle hat eigene Tests (test_zweite_quelle.py), hier ist sie nie zu erreichen
        raise MarketDataError("US-Notenbank: im Test nicht erreichbar")
    Boerse.abrufe += 1
    heute = Uhr.jetzt.date()
    if timeframe == "5m":
        werte = Boerse.kerzen or [Boerse.kurs]
        idx = pd.DatetimeIndex([pd.Timestamp(Uhr.jetzt) - pd.Timedelta(minutes=Boerse.kursalter + 5 * i) for i in range(len(werte))][::-1])
        if period == "5d" and Boerse.gestern_5m:
            davor = pd.Timestamp(letzter_handelstag_vor(heute, ETF), tz="Europe/Berlin") + pd.Timedelta(hours=17, minutes=25)
            idx, werte = idx.insert(0, davor), [Boerse.gestern_5m, *werte]
    elif symbol == NDX:
        tage = us_tage(Boerse.datenstand or heute)          # enthaelt auch die laufende Kerze von heute
        idx = pd.DatetimeIndex(tage).tz_localize("America/New_York")
        fertig = [t for t in tage if t < heute]
        n = len(fertig)
        werte = {"hoch": [100.0 + i for i in range(n)],
                 "mitte": [200.0] * (n - 150) + [200.0 - i for i in range(100)] + [100.0] * 49 + [110.0],
                 "tief": [500.0 - i for i in range(n)]}[Boerse.lage]
        werte = werte + [werte[-1] * 10 if Boerse.lage == "tief" else 1.0] * (len(tage) - n)   # laufende Kerze: wuerde das Signal kippen
    else:
        tage = [t for t in (heute - timedelta(days=i) for i in range(30, -1, -1)) if xetra_offen(t) and t <= (Boerse.etf_stand or t)]
        idx = pd.DatetimeIndex([pd.Timestamp(t, tz="Europe/Berlin") for t in tage])
        werte = [Boerse.schluss or Boerse.kurs] * len(tage)
    return pd.DataFrame({k: werte for k in ("open", "high", "low", "close")} | {"volume": [1.0] * len(werte)}, index=idx)


be.fetch_candles = fake_candles
be.state_file.os.fsync = lambda fd: None          # nur im Test: nicht nach jeder Datei auf die Festplatte warten
echte_taktik = em.taktik


class Absturz(BaseException):
    """Programm stirbt (kein Exception, damit nichts im Bot ihn abfaengt)."""


class FakeBroker:
    """`plan` legt fest, was mit den naechsten Orders passiert (leer = "ok"):
    ok | unklar_da (ausgefuehrt, Antwort weg) | unklar_weg (nie angekommen) | nicht_gesendet | abgelehnt |
    wartet (liegt als offene Order, bis `ausfuehren()`) | teil (nur die Haelfte, Rest storniert) | storniert (angenommen, dann
    verworfen) | absturz (ausgefuehrt, Programm stirbt) | absturz_davor (Programm stirbt vor dem Senden)
    unklar_wartet, unklar_teil, unklar_storniert: wie ohne „unklar_“, aber die Antwort geht verloren
    erlaubt = Nachkommastellen, die der Broker annimmt. gelernt = was der Client davon schon weiss (siehe trading212_client.py).
    aufschlag = so viel teurer als der angezeigte Kurs wird ausgefuehrt. ohne_kurs = die Historie nennt keinen Kurs.
    hand_sichtbar = Orders eines Menschen stehen in der Order-Historie (so steht es in der API-Doku, gemessen ist es nicht).
    uhr = um so viele Sekunden geht die Uhr des Brokers vor (+) oder nach (-)."""

    def __init__(self, bar=1000.0):
        self.bar, self.pos, self.plan, self.orders, self.offen, self.historie = bar, {}, [], [], [], []
        self.erlaubt, self.gelernt, self.historie_weg = 2, 2, False
        self.aufschlag, self.ohne_kurs, self.uhr = 1.0, False, 0
        self.meta = {TK: {"ticker": TK, "isin": "IE00B53SZB19", "currencyCode": "EUR"}}
        self.konto = "EUR"
        self.stoerung = False            # Portfolio kommt leer zurueck
        self.nr, self.hand, self.hand_sichtbar = 0, 0, True

    server, schluessel = "demo.trading212.com", "test"

    # --- lesen
    def get_account_info(self):
        return {"id": 1, "currencyCode": "EUR"}

    def get_account_cash(self):
        wert = sum(q * Boerse.kurs for q, _ in self.pos.values())
        return AccountCash(free=self.bar, total=self.bar + wert, invested=wert, ppl=0.0, result=0.0, raw={})

    def get_portfolio(self):
        if self.stoerung:
            return []
        return [Position(ticker=t, quantity=q, average_price=avg, current_price=Boerse.kurs, ppl=0.0, raw={}) for t, (q, avg) in self.pos.items() if q > 1e-9]

    def get_position(self, t):
        return next((p for p in self.get_portfolio() if p.ticker == t), None)

    def get_instrument_metadata(self, t):
        return self.meta.get(t)

    def known_tickers(self):
        return set(self.meta) or None

    def erlaubte_stellen(self, t):
        return self.gelernt

    def menge_abrunden(self, t, q, stellen=None):
        f = 10 ** (self.gelernt if stellen is None else stellen)
        return math.copysign(math.floor(round(abs(q) * f, 6)) / f, q)

    def get_account_currency(self):
        return self.konto

    def is_fx_trade(self, t):
        return False

    def _zeile(self, nr, t, q, status, ausgefuehrt=0.0, kurs=None):
        """Eine Order so, wie Trading 212 sie in den Listen zeigt (gemessen 2026-12-27: Zeit in UTC, volle Sekunden)."""
        zeit = (Uhr.jetzt + timedelta(seconds=self.uhr)).astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        zeile = {"order": {"id": nr, "ticker": t, "type": "MARKET", "side": "SELL" if q < 0 else "BUY", "quantity": q,
                           "filledQuantity": ausgefuehrt, "status": status, "createdAt": zeit}}
        return zeile | ({"fill": {"price": kurs, "quantity": ausgefuehrt}} if kurs and not self.ohne_kurs else {})

    def get_open_orders(self):
        return [z["order"] for z in self.offen]

    def get_order_history(self, limit=20, cursor=None):
        if self.historie_weg:
            raise Trading212ApiError("503", 503)
        return {"items": self.historie[::-1][:limit]}

    # --- handeln
    def mensch(self, t, q, kurs=None):
        """Ein Mensch handelt in der App."""
        self.hand += 1
        self._fuelle(f"hand{self.hand}", t, q, kurs)

    def _fuelle(self, nr, t, q, kurs=None, bestellt=None):
        kurs = kurs or Boerse.kurs * self.aufschlag
        alt, avg = self.pos.get(t, (0.0, 0.0))
        if q < 0 and alt + q < -1e-6:
            raise Trading212ApiError("400 selling-equity-not-owned", 400)
        if q > 0 and q * kurs > self.bar + 1e-6:
            raise Trading212ApiError("400 insufficient-free-for-stocks-buy", 400)
        neu = round(alt + q, 9)
        self.pos[t] = (neu, (alt * avg + q * kurs) / neu if q > 0 else avg)
        if neu <= 1e-9:
            self.pos.pop(t)
        self.bar -= q * kurs
        self.orders.append(dict(id=nr, ticker=t, stueck=q, kurs=kurs, zeit=Uhr.jetzt))
        if self.hand_sichtbar or not nr.startswith("hand"):
            self.historie.append(self._zeile(nr, t, bestellt or q, "FILLED" if bestellt is None else "CANCELLED", q, kurs))

    def place_market_order(self, t, q):
        was = self.plan.pop(0) if self.plan else "ok"
        if was == "absturz_davor":
            raise Absturz()
        stumm = was in ("unklar_wartet", "unklar_teil", "unklar_storniert")
        was = was[7:] if stumm else was
        q = round(q, 6)
        if q != self.menge_abrunden(t, q, self.erlaubt):          # wie der echte Client: lernen, abrunden, einmal neu senden
            self.gelernt = self.erlaubt
            q = self.menge_abrunden(t, q)
        self.nr += 1
        nr = str(self.nr)
        if was == "nicht_gesendet":
            raise OrderNotSentError("keine Verbindung")
        if was == "abgelehnt":
            raise Trading212ApiError("400 abgelehnt", 400)
        if was == "unklar_weg":
            raise OrderStatusUnknownError("beim Broker nicht gefunden")
        if was == "wartet":
            self.offen.append(self._zeile(nr, t, q, "NEW"))
        elif was == "teil":
            self._fuelle(nr, t, q / 2, bestellt=q)
        elif was == "storniert":
            self.historie.append(self._zeile(nr, t, q, "CANCELLED"))
        else:
            self._fuelle(nr, t, q)
        if stumm or was == "unklar_da":
            raise OrderStatusUnknownError("Antwort verloren")
        if was == "absturz":
            raise Absturz()
        return OrderResult(order_id=nr, status="NEW", raw={}, menge=q)

    def cancel_order(self, nr):
        zeile = next((z for z in self.offen if z["order"]["id"] == nr), None)
        if zeile is None:
            raise Trading212ApiError("404 entity-not-found", 404)
        self.offen.remove(zeile)
        self.historie.append({"order": {**zeile["order"], "status": "CANCELLED"}})

    def ausfuehren(self):
        offen, self.offen = self.offen, []
        for z in offen:
            o = z["order"]
            self._fuelle(o["id"], o["ticker"], o["quantity"])
            self.historie[-1]["order"]["createdAt"] = o.get("createdAt")      # wann sie aufgegeben wurde, nicht wann ausgefuehrt


class Welt:
    """Ein Rechner mit eigenem data-Ordner. `neustart()` erzeugt die Engine neu, die Dateien bleiben.
    Die Ablaeufe werden mit H1 ohne Bremse geprueft (Ziel 0, 1/3 oder 3/3, leicht nachzurechnen), die Bremse extra ab Test 34."""

    def __init__(self, bar=1000.0, dry_run=False, **settings):
        Boerse.zurueck()
        MELDUNGEN.clear()
        Uhr.stelle("2027-01-12 10:00")                      # Dienstag
        self.ordner = pathlib.Path(tempfile.mkdtemp())
        self.b, self.dry = FakeBroker(bar), dry_run
        self.s = {**DEFAULT_SETTINGS, "strategy_mode": "etf", "desktop_notifications_enabled": False, "equity_kill_pct": 0.0,
                  "daily_drawdown_limit_pct": 50.0, "etf_taktik": "h1_nasdaq", **settings}
        self.neustart()

    def neustart(self):
        be.JOURNAL_DB_FILE = self.ordner / "journal.db"
        self.e = be.BotEngine(self.b, BotState(), lambda: self.s, lambda: [], dry_run=self.dry)

    def tick(self, n=1, abstand=60):
        for _ in range(n):
            be.JOURNAL_DB_FILE = self.ordner / "journal.db"
            self.e._tick(self.s)
            Uhr.weiter(abstand)

    def am(self, text, n=1):
        Uhr.stelle(text)
        self.tick(n)

    # --- Ablesen
    @property
    def lose(self):
        return [t for t in self.e.journal.get_all_open_trades() if ist_etf_trade(t)]

    @property
    def journal(self):
        return round(sum(t["quantity"] for t in self.lose), 9)

    @property
    def broker(self):
        return self.b.pos.get(TK, (0.0, 0.0))[0]

    @property
    def orders(self):
        return [o["stueck"] for o in self.b.orders]

    @property
    def zustand(self):
        return json.loads((self.ordner / "etf_modus.json").read_text(encoding="utf-8"))

    @property
    def sperre(self):
        return self.ordner / "order_unklar.json"

    def eigene(self, stueck):
        """Der Mensch traegt ein, wie viele Stuecke des ETF ihm gehoeren."""
        datei = self.ordner / "eigene_bestaende.json"
        datei.write_text(json.dumps({TK: stueck} if stueck else {}), encoding="utf-8")
        os.utime(datei, (Uhr.jetzt.timestamp(),) * 2)       # gespeichert nach der Uhr im Test

    def gleich(self):
        assert abs(self.journal - self.broker) < 1e-6, f"Journal {self.journal}, Broker {self.broker}"


def meldung(teil):
    return any(teil in titel or teil in text for titel, text in MELDUNGEN)


# ================================================================ Kalender und Taktik
def test_01_kalender():
    zu = ["2026-12-24", "2026-12-25", "2026-12-26", "2026-12-31", "2027-01-01", "2027-03-26", "2027-03-29", "2027-01-09"]
    auf = ["2026-12-23", "2026-12-28", "2026-12-30", "2027-01-04", "2027-05-17", "2027-10-04", "2027-03-25", "2027-03-30"]
    assert not any(xetra_offen(date.fromisoformat(d)) for d in zu) and all(xetra_offen(date.fromisoformat(d)) for d in auf)
    # Echte Feiertage der NYSE 2026 und 2027 (veroeffentlichter Kalender)
    assert us_feiertage(2026) == {date(2026, m, d) for m, d in ((1, 1), (1, 19), (2, 16), (4, 3), (5, 25), (6, 19), (7, 3), (9, 7), (11, 26), (12, 25))}
    assert us_feiertage(2027) == {date(2027, m, d) for m, d in ((1, 1), (1, 18), (2, 15), (3, 26), (5, 31), (6, 18), (7, 5), (9, 6), (11, 25), (12, 24))}
    assert date(2027, 12, 31) not in us_feiertage(2027) | us_feiertage(2028), "Neujahr am Samstag wird nicht vorgezogen"
    assert letzter_handelstag_vor(date(2026, 12, 28), NDX) == date(2026, 12, 24)       # US-Halbtag zaehlt
    assert letzter_handelstag_vor(date(2026, 12, 28), ETF) == date(2026, 12, 23)       # Xetra hat Heiligabend zu
    print("OK 1: Handelstage an Xetra und in den USA")


def test_02_taktik():
    t = H1Drittel()
    reihe = lambda w: {NDX: pd.Series([float(x) for x in w])}
    assert t.ziel(reihe(range(1, 301)))[0] == {ETF: 1.0}
    assert t.ziel(reihe(range(300, 0, -1)))[0] == {ETF: 0.0}
    assert abs(t.ziel(reihe([200] * 250 + [100] * 49 + [110]))[0][ETF] - 1 / 3) < 1e-12
    assert t.ziel(reihe([100] * 300))[0] == {ETF: 0.0}, "genau auf dem Durchschnitt gilt als drunter"
    try:
        t.ziel(reihe(range(199)))
        raise AssertionError("ZuWenigDaten erwartet")
    except ZuWenigDaten:
        pass
    print("OK 2: H1 liefert 0, 1/3 und 3/3, zu kurze Historie wird abgelehnt")


# ================================================================ Normalbetrieb
def test_03_kauf_einmal_am_tag():
    w = Welt()
    w.tick(5)
    assert w.orders == [1.66], w.orders                      # 1000 € x 50 % x 1/3 = 166,67 € -> 1,66 Stueck, abgerundet
    w.gleich()
    assert len(w.lose) == 1 and w.lose[0]["entry_price"] == 100.0 and w.lose[0]["yf_symbol"] == ETF
    assert w.zustand["erledigt"] and w.zustand["absicht"] is None and meldung("Kauf SXRVd_EQ")
    w.neustart(); w.tick(3)                                  # Neustart am selben Tag
    w.am("2027-01-13 10:00", 3)                              # naechster Tag, gleiches Ziel
    assert w.orders == [1.66]
    print("OK 3: ein Kauf in richtiger Groesse, kein zweiter nach Neustart oder am naechsten Tag")


def test_04_zielwechsel_und_teilverkauf():
    w = Welt()
    w.tick()
    Boerse.lage = "hoch"; w.am("2027-01-13 10:00", 3)        # 1/3 -> 3/3
    assert w.orders == [1.66, 3.34] and len(w.lose) == 2, w.orders
    Boerse.kurs = 104.0
    Boerse.lage = "mitte"; w.am("2027-01-14 10:00", 3)       # 3/3 -> 1/3: das aelteste Los geht zuerst
    w.gleich()
    kapital = w.b.bar + w.broker * 104.0
    assert abs(w.broker * 104.0 / kapital - 0.5 / 3) < 0.002, w.broker * 104.0 / kapital
    zu = [t for t in w.e.journal.get_trades(50) if t["status"] == "closed"]
    assert abs(sum(t["quantity"] for t in zu) - sum(-o for o in w.orders if o < 0)) < 1e-6
    assert all(t["entry_price"] == 100.0 and t["exit_price"] == 104.0 and t["pnl_abs"] > 0 for t in zu), [dict(t) for t in zu]
    assert abs(sum(t["pnl_abs"] for t in zu) - 4.0 * sum(t["quantity"] for t in zu)) < 1e-6
    print("OK 4: Aufstocken und Teilverkauf, aelteste Stuecke zuerst, Gewinn stimmt")


def test_05_alles_verkaufen():
    w = Welt()
    w.b.erlaubt = w.b.gelernt = 4
    w.tick()
    Boerse.lage = "tief"; w.am("2027-01-13 10:00", 3)
    assert w.broker == 0 and not w.lose and w.orders == [1.6666, -1.6666], w.orders
    w.am("2027-01-14 10:00", 3)
    assert len(w.orders) == 2
    print("OK 5: Ziel 0 verkauft den ganzen Bestand ohne Rest")


def test_06_schwelle():
    w = Welt(etf_einsatz_pct=100.0)
    Boerse.lage = "hoch"; w.tick()
    assert w.orders == [9.9], "Bargeldreserve 1 %"
    Boerse.lage = "mitte"; w.am("2027-01-13 10:00", 2)
    n = len(w.orders)
    Boerse.kurs = 125.0; Boerse.schluss = 125.0; w.am("2027-01-14 10:00", 2)     # Anteil 33 % -> 38 %: unter der Schwelle
    assert len(w.orders) == n
    Boerse.kurs = 170.0; Boerse.schluss = 170.0; w.am("2027-01-15 10:00", 2)     # Anteil 46 %: ueber 10 Punkte
    assert len(w.orders) == n + 1 and w.orders[-1] < 0
    w.gleich()
    # Halber Einsatz = halbe Schwelle: Aus 16,6 % werden bei 145 € 22,4 % (5,8 Punkte daneben), bei 135 € nur 21,2 %.
    for kurs, orders in ((135.0, 1), (145.0, 2)):
        w = Welt(); w.tick()
        Boerse.kurs = Boerse.schluss = kurs; w.am("2027-01-13 10:00", 2)
        assert len(w.orders) == orders, (kurs, w.orders)
    print("OK 6: erst ab 10 Prozentpunkten Abweichung wird nachgestellt, bei halbem Einsatz ab 5")


def test_07_fenster_und_feiertage():
    w = Welt()
    for zeit in ("2027-01-12 09:14", "2027-01-12 17:00", "2027-01-16 10:00", "2027-01-17 10:00", "2027-03-26 10:00", "2026-12-24 10:00", "2026-12-31 10:00"):
        w.am(zeit)
        assert not w.orders, zeit
    w.am("2027-01-18 09:15")
    assert len(w.orders) == 1
    # Kurzer Tag: Am letzten Handelstag des Jahres schliesst Xetra um 14 Uhr, letzte Order also vor 13:30.
    letzte = {d for j in range(2024, 2030) for d in (date(j, 12, t) for t in range(1, 32)) if xetra_offen(d) and xetra_schluss(d) == 14 * 60}
    assert letzte == {date(2024, 12, 30), date(2025, 12, 30), date(2026, 12, 30), date(2027, 12, 30), date(2028, 12, 29), date(2029, 12, 28)}, letzte
    assert {xetra_schluss(date(2027, m, 15)) for m in range(1, 13)} == {17 * 60 + 30}
    for zeit, orders in (("2026-12-30 13:30", 0), ("2026-12-30 16:00", 0), ("2026-12-30 13:29", 1)):
        w = Welt(); w.am(zeit)
        assert len(w.orders) == orders, (zeit, w.orders)
    print("OK 7: kein Handel vor 09:15, ab 17:00, am Wochenende, an Feiertagen und am 30.12. ab 13:30")


# ================================================================ Daten
def test_08_alte_kurse():
    w = Welt()
    Boerse.datenstand = date(2027, 1, 8)                     # Freitag, erwartet ist Montag, der 11.
    w.tick(5)
    assert not w.orders and Boerse.abrufe == 1, "neuer Versuch erst nach 10 Minuten"
    Uhr.stelle("2027-01-12 10:15"); Boerse.datenstand = None; w.tick()
    assert len(w.orders) == 1
    w = Welt()                                               # sie kommen erst am Nachmittag: dann wird am Nachmittag gehandelt
    Boerse.datenstand = date(2027, 1, 8); w.am("2027-01-12 12:00", 2)
    assert not w.orders and not MELDUNGEN
    Boerse.datenstand = None; w.am("2027-01-12 13:00", 2)
    assert len(w.orders) == 1 and not meldung("nicht gehandelt")
    w = Welt()                                               # sie kommen gar nicht: Meldung am Ende des Handelsfensters
    Boerse.datenstand = date(2027, 1, 8)
    for zeit in ("09:30", "12:00", "14:30", "16:59"):
        w.am(f"2027-01-12 {zeit}")
    assert not w.orders and not MELDUNGEN
    w.am("2027-01-12 17:00", 2)
    assert [x for x, _ in MELDUNGEN] == ["Trading212-Bot: ETF-Modus: heute nicht gehandelt"] and meldung("letzter Schluss ist vom 2027-01-08"), MELDUNGEN
    Boerse.datenstand = None; w.am("2027-01-13 10:00", 1)
    assert len(w.orders) == 1
    w = Welt(); w.am("2027-01-12 15:00")
    assert len(w.orders) == 1, "erst am Nachmittag gestartet: es wird trotzdem noch gehandelt"
    print("OK 8: veraltete Kurse -> bis zum Ende des Handelsfensters neu versuchen, sonst melden, am naechsten Tag weiter")


def test_09_laufende_kerze_zaehlt_nicht():
    for lage, orders in (("tief", []), ("hoch", [5.0])):     # die laufende Kerze wuerde das Signal jeweils umdrehen
        w = Welt()
        Boerse.lage = lage
        w.am("2027-01-12 16:30")
        assert w.orders == orders, (lage, w.orders)
    print("OK 9: die laufende US-Kerze von heute aendert das Signal nicht")


def test_10_kurs_pruefen():
    w = Welt()
    Boerse.kurs, Boerse.schluss = 120.0, 100.0; w.tick(2)
    assert not w.orders, "20 % Sprung"
    Boerse.kurs = 100.0; Boerse.kursalter = 60; w.tick(2)
    assert not w.orders, "Kurs eine Stunde alt"
    Boerse.kursalter = 15; w.tick()
    assert len(w.orders) == 1
    print("OK 10: unplausibler oder alter Kurs -> keine Order, danach normal weiter")


def test_11_falsches_papier():
    for feld, wert, text in (("isin", "IE00B5BMR087", "falsche Papier"), ("currencyCode", "USD", "handelt in USD")):
        w = Welt()
        w.b.meta[TK][feld] = wert; w.tick(3)
        assert not w.orders and meldung(text), (feld, MELDUNGEN)
    w = Welt()
    w.b.meta = {"ANDERS": {}}; w.tick(3)
    assert not w.orders and meldung("unbekannt")
    w = Welt()
    w.b.meta = {}; w.tick(3)                                 # Liste gerade nicht abrufbar: still warten
    assert not w.orders and not MELDUNGEN
    w = Welt(etf_ticker={}); w.tick(3)
    assert not w.orders and meldung("Einstellung falsch")
    w = Welt(etf_taktik="gibtsnicht"); w.tick(3)
    assert not w.orders and meldung("Unbekannte ETF-Taktik") and len(MELDUNGEN) == 1
    print("OK 11: falsche ISIN, Waehrung, Ticker oder Einstellung -> kein Handel, eine Meldung am Tag")


# ================================================================ Bremsen
def test_12_nur_verkaufen():
    def pause(w): w.e._pause_event.set()
    def tageslimit(w): w.s["daily_drawdown_limit_pct"] = 0.0001; w.e.risk_manager.equity_at_day_start = 1e9; w.e.risk_manager.current_day = None
    def notaus(w): w.s["equity_kill_pct"] = 10.0; (w.ordner / "equity_guard.json").write_text(json.dumps({"peak": 5000.0, "halted": True}))
    def sperre(w): w.sperre.write_text(json.dumps({"gesperrt": True, "ticker": "X"}), encoding="utf-8")
    for bremse in (pause, notaus, sperre):
        w = Welt(); bremse(w); w.tick(3)
        assert not w.orders, bremse.__name__
        assert "Käufe ruhen" in w.e.state.last_signals[TK]["reason"], (bremse.__name__, w.e.state.last_signals)
        abrufe = Boerse.abrufe; w.tick(5)
        assert Boerse.abrufe == abrufe, "waehrend der Bremse keine Kurse laden"
        w = Welt(); Boerse.lage = "hoch"; w.tick(); bremse(w)
        Boerse.lage = "mitte"; w.am("2027-01-13 10:00", 2)
        assert len(w.orders) == 2 and w.orders[1] < 0, (bremse.__name__, w.orders)
        w.gleich()
    print("OK 12: Pause, Not-Aus und Kaufsperre lassen Verkaeufe zu, aber keine Kaeufe")


def test_13_nie_mehr_als_bargeld():
    w = Welt(bar=1000.0, etf_einsatz_pct=500.0)              # Tippfehler in der Einstellung: trotzdem kein Hebel
    Boerse.lage = "hoch"; w.tick(3)
    assert w.orders == [9.9] and w.b.bar >= 0
    print("OK 13: hoechstens 100 % des Kapitals, 1 % Reserve bleibt")


# ================================================================ Stoerungen beim Senden
def test_14_kauf_unklar_angekommen():
    w = Welt()
    w.b.plan = ["unklar_da"]; w.tick()
    assert w.orders == [1.66] and w.sperre.exists() and meldung("unklar") and not w.lose, "solange unklar: gesperrt"
    w.tick()
    w.gleich()
    assert w.journal == 1.66 and not w.sperre.exists(), "Ausgang steht fest: gebucht, Sperre von selbst weg"
    w.neustart(); w.tick(3); w.am("2027-01-13 10:00", 3)
    assert w.orders == [1.66], "kein zweiter Kauf"
    # Eine Sperre aus einem anderen Grund bleibt stehen, auch wenn der ETF-Kauf geklaert ist.
    for fremd in ({"ticker": "X", "art": "kauf_unklar"}, {"ticker": TK, "art": "bestand"}):
        w = Welt(); w.b.plan = ["unklar_da"]; w.tick()
        w.sperre.write_text(json.dumps({"gesperrt": True, **fremd}), encoding="utf-8"); w.tick(3)
        assert w.journal == 1.66 and w.sperre.exists(), fremd
    print("OK 14: Kauf ohne Antwort, aber angekommen -> genau einmal gebucht, danach loest sich die Sperre selbst")


def test_15_kauf_unklar_nie_angekommen():
    for freigabe in (True, False):
        w = Welt()
        w.b.plan = ["unklar_weg"]; w.tick(200)
        assert not w.orders and w.b.nr == 1 and w.zustand["absicht"]["unklar"] and w.sperre.exists(), "am selben Tag nie von selbst"
        w.neustart(); w.tick(3)
        assert w.b.nr == 1
        if freigabe:                                         # ein Mensch hat die Sperre geloescht: Vielleicht zeigt Trading 212 die Order erst spaeter
            w.sperre.unlink(); w.tick(30)
            assert w.b.nr == 1, "auch dann nicht am selben Tag"
        w.am("2027-01-13 10:00", 3)                          # am naechsten Tag zeigen Bestand, offene Orders und Historie nichts
        assert w.b.nr == 2 and w.orders == [1.66] and not w.sperre.exists() and meldung("geklärt"), (freigabe, w.orders)
        w.gleich()
    print("OK 15: Kauf nie angekommen -> neuer Versuch erst am naechsten Tag")


def test_16_verkauf_unklar():
    for was in ("unklar_da", "unklar_weg"):
        w = Welt(); Boerse.lage = "hoch"; w.tick()
        Boerse.lage = "tief"; w.b.plan = [was]; w.am("2027-01-13 10:00", 30)
        assert len(w.orders) == (2 if was == "unklar_da" else 1), "nie angekommen: am selben Tag geht nichts neu raus"
        w.am("2027-01-14 10:00", 3)
        assert [o for o in w.orders if o < 0] == [-5.0], (was, w.orders)
        assert not w.lose and w.broker == 0 and not w.sperre.exists()
    print("OK 16: Verkauf ohne Antwort -> Bestand und Historie entscheiden, genau ein Verkauf")


def test_17_absturz_nach_dem_senden():
    w = Welt()
    w.b.plan = ["absturz"]
    try:
        w.tick(); raise AssertionError("Absturz erwartet")
    except Absturz:
        pass
    assert w.orders == [1.66] and not w.lose
    w.neustart(); w.tick(3)
    w.gleich()
    assert w.orders == [1.66] and len(w.lose) == 1
    print("OK 17: Absturz zwischen Order und Journal -> nach dem Neustart einmal gebucht, nicht neu gekauft")


def test_18_absturz_zwischen_journal_und_zustand():
    for verkauf in (False, True):
        w = Welt()
        if verkauf:
            Boerse.lage = "hoch"; w.tick(); Boerse.lage = "mitte"; Uhr.stelle("2027-01-13 10:00")
        def stirb(self): raise Absturz()
        echt, em.EtfModus._schritt_fertig = em.EtfModus._schritt_fertig, stirb
        try:
            w.tick(); raise AssertionError("Absturz erwartet")
        except Absturz:
            pass
        finally:
            em.EtfModus._schritt_fertig = echt
        w.gleich()                                           # schon gebucht, Zustandsdatei weiss es noch nicht
        n = len(w.orders)
        w.neustart(); w.tick(3)
        w.gleich()
        assert len(w.orders) == n
    print("OK 18: Absturz zwischen Journal und Zustandsdatei -> keine doppelte Buchung")


def test_19_langsame_ausfuehrung():
    w = Welt()
    w.b.plan = ["wartet"]; w.tick(8)
    assert not w.orders and w.b.nr == 1 and meldung("wartet noch") and not w.lose
    w.b.ausfuehren(); w.tick(3)
    w.gleich()
    assert w.orders == [1.66] and w.b.nr == 1
    print("OK 19: Order bleibt liegen -> warten statt neu senden")


def test_20_teilausfuehrung():
    w = Welt(); w.b.plan = ["teil"]; w.tick(2)
    assert w.zustand["absicht"], "erst nach zwei Minuten in der Historie nachsehen"
    w.tick(6)
    w.gleich()
    assert w.b.nr == 1 and w.broker == 0.83 and w.zustand["erledigt"], "Kauf: der Rest wartet bis morgen"
    # Verkauf: Der Rest geht am selben Tag raus. Sonst bliebe die Position laenger im Markt, als die Taktik will.
    w = halten("tief"); w.b.plan = ["teil"]; w.tick(8)
    w.gleich()
    assert w.orders == [5.0, -2.5, -2.5] and not w.lose and w.zustand["erledigt"], w.orders
    # Aber nicht endlos: Nach drei Orders ist fuer heute Schluss, mit Meldung.
    w = halten("tief"); w.b.plan = ["teil"] * 9; w.tick(30)
    w.gleich()
    assert w.b.nr == 1 + 3 and 0 < w.broker < 0.7 and w.zustand["erledigt"] and meldung("klappt nicht") and meldung("hat nur"), (w.orders, MELDUNGEN)
    w.b.plan = []; w.am("2027-01-14 10:00", 5)
    assert w.broker < 0.01, "der Rest geht am naechsten Tag"
    print("OK 20: nur zur Haelfte ausgefuehrt -> genau diese Stuecke gebucht, beim Verkauf geht der Rest am selben Tag raus")


def test_21_ablehnungen():
    w = Welt()
    w.b.plan = ["abgelehnt"] * 3; w.tick(10)
    assert w.b.nr == 3 and not w.orders and meldung("klappt nicht")
    w.am("2027-01-13 10:00", 3)
    assert w.orders == [1.66]
    w = Welt(); w.b.plan = ["nicht_gesendet"] * 5; w.tick(7)
    assert w.orders == [1.66], "nicht gesendet zaehlt nicht als Fehlversuch"
    print("OK 21: drei Ablehnungen -> Schluss fuer heute, morgen neu")


def test_22_stueckelung():
    w = Welt(); w.b.erlaubt = 1; w.tick()                    # der Client kuerzt beim Senden von 1,66 auf 1,6
    w.gleich()
    assert w.orders == [1.6] and w.journal == 1.6 and w.b.nr == 1, "gebucht wird, was wirklich gesendet wurde"
    w = Welt(bar=100.0); w.b.erlaubt = w.b.gelernt = 0; w.tick(3)
    assert not w.orders and w.zustand["erledigt"] and meldung("zu klein")
    for bar, orders in ((11.0, 0), (13.0, 1)):               # 1,83 € und 2,17 €, Mindestwert 2 €
        w = Welt(bar=bar); w.b.erlaubt = w.b.gelernt = 4; w.tick(3)
        assert len(w.orders) == orders and w.zustand["erledigt"], (bar, w.orders)
    print("OK 22: Nachkommastellen: gebucht wird die gesendete Menge, eine zu kleine Order entfaellt")


# ================================================================ Mensch greift ein
def test_23_von_hand_verkauft():
    w = Welt(); Boerse.lage = "hoch"; w.tick(2)
    w.b.mensch(TK, -2.0, 101.0); w.tick(2)
    assert w.journal == 5.0, "erst nach drei Durchlaeufen"
    w.tick(2)
    w.gleich()
    assert w.journal == 3.0 and w.sperre.exists() and meldung("von Hand verkauft")
    zu = [t for t in w.e.journal.get_trades(50) if t["status"] == "closed"]
    assert len(zu) == 1 and abs(zu[0]["exit_price"] - 101.0) < 1e-6 and zu[0]["exit_price_source"] == "broker"
    w.am("2027-01-13 10:00", 3)
    assert w.orders == [5.0, -2.0], "der Bot kauft nicht gegen den Menschen an"
    w.sperre.unlink(); w.am("2027-01-14 10:00", 3)
    assert len(w.orders) == 3 and w.orders[2] > 0
    w.gleich()
    print("OK 23: Verkauf von Hand -> Journal angepasst, Kaeufe gesperrt bis zur Freigabe")


def test_24_stoerung_ist_kein_verkauf():
    w = Welt(); Boerse.lage = "hoch"; w.tick(2)
    w.b.stoerung = True; w.tick(9)
    assert w.journal == 5.0 and not MELDUNGEN[1:] and not w.sperre.exists(), "kurze Stoerung: still abwarten"
    w.tick(20)
    assert w.journal == 5.0 and w.sperre.exists() and meldung("Bestand in SXRVd_EQ unklar") and w.orders == [5.0]
    w.b.stoerung = False; w.tick()
    assert not w.sperre.exists() and w.zustand["frage"] is None, "Bestand stimmt wieder: Die Frage hat sich erledigt"
    Boerse.lage = "tief"; w.am("2027-01-13 10:00", 3)
    assert w.broker == 0 and not w.lose, "nach der Stoerung geht es normal weiter"
    print("OK 24: leeres Depot ohne Beleg fuer einen Verkauf -> nichts umbuchen, nichts kaufen, nach zehn Minuten fragen")


def test_25_fremde_stuecke():
    w = Welt(bar=2000.0)
    w.b.mensch(TK, 5.0)                                      # Mensch besitzt schon 5 Stueck
    w.tick(3)
    assert w.orders == [5.0] and w.sperre.exists() and meldung("unbekannte Stücke") and meldung(f'{{"{TK}": 5.0}}'), (w.orders, MELDUNGEN)
    assert meldung("Hast du vorher Stücke des Bots verkauft"), "ohne den Hinweis traegt er dann zu wenige ein"
    w.eigene(5.0); w.tick(3)                                 # er bestaetigt sie als seine: weiter geht es
    assert w.orders == [5.0, 2.5] and w.journal == 2.5 and not w.sperre.exists(), w.orders
    Boerse.lage = "tief"; w.am("2027-01-13 10:00", 3)
    assert w.broker == 5.0 and not w.lose, "nur die Stuecke des Bots werden verkauft"
    # Unbekannte Stuecke tauchen auf, wenn der Bot schon welche hat: Verkaeufe gehen weiter, aber nur seine eigenen.
    w = Welt(bar=2000.0); Boerse.lage = "hoch"; w.tick(); w.b.mensch(TK, 2.0); w.tick(3)
    assert w.sperre.exists() and meldung("unbekannte Stücke")
    Boerse.lage = "tief"; w.am("2027-01-13 10:00", 3)
    assert w.broker == 2.0 and not w.lose
    print("OK 25: unbekannte Stuecke im ETF -> keine Kaeufe, bis ein Mensch sie bestaetigt, und sie bleiben unberuehrt")


def test_26_kleine_order_auf_grossem_bestand():
    w = Welt(bar=2000.0)
    w.b.pos[TK] = (5000.0, 100.0); w.eigene(5000.0)          # riesiger eigener Bestand des Menschen
    w.b.plan = ["unklar_weg"]; w.tick(5)
    assert w.b.nr == 1 and w.journal == 0, "nicht ausgefuehrte Order darf nicht als ausgefuehrt gelten"
    w = Welt(bar=300.0); Boerse.kurs = 1500.0; w.b.erlaubt = w.b.gelernt = 5      # wie der echte ETF: 0,0333 Stueck
    w.b.plan = ["unklar_weg"]; w.tick(5)
    assert w.journal == 0 and w.b.nr == 1
    w.am("2027-01-13 10:00", 3)
    w.gleich(); assert w.orders == [0.03333], w.orders
    print("OK 26: kleine Orders werden genau geprueft, auch neben einem grossen Bestand")


def test_27_aktiensplit():
    for faktor in (10.0, 0.1):
        w = Welt(); Boerse.lage = "hoch"; w.tick(2)
        q, avg = w.b.pos[TK]
        w.b.pos[TK] = (q * faktor, avg / faktor); Boerse.kurs = 100.0 / faktor
        w.am("2027-01-13 10:00", 3)
        w.gleich()
        assert len(w.orders) == 1 and meldung("Aktiensplit") and not w.sperre.exists(), (faktor, w.orders)
        assert abs(w.lose[0]["entry_price"] - 100.0 / faktor) < 1e-9
    print("OK 27: Aktiensplit (10:1 und 1:10) -> Journal angepasst, keine Order")


# ================================================================ Zusammenspiel mit dem Rest des Bots
def test_28_alte_swing_position():
    w = Welt()
    w.b.pos["AAPL_US_EQ"] = (1.0, 200.0)
    w.e.journal.log_entry(ticker="AAPL_US_EQ", yf_symbol="AAPL", quantity=1.0, entry_price=200.0, entry_reason="Swing", stop_loss=150.0,
                          take_profit=300.0, t212_entry_order_id="1")
    aufrufe = []
    w.e._manage_swing_trade = lambda trade, *a, **k: aufrufe.append(trade["ticker"])
    w.tick(3)
    assert w.journal > 0 and set(aufrufe) == {"AAPL_US_EQ"}, "Swing-Code fasst nur die alte Aktie an"
    assert len(w.e.journal.get_all_open_trades()) == 2
    w.s["strategy_mode"] = "swing"; MELDUNGEN.clear(); w.tick(3)
    assert w.journal > 0 and sum("ohne Verwaltung" in t for t, _ in MELDUNGEN) == 1 and "SXRVd_EQ" not in aufrufe
    print("OK 28: alte Swing-Position bleibt verwaltet, ETF-Bestand im falschen Modus wird gemeldet")


def test_29_abgleich_schliesst_keine_etf_lose():
    w = Welt(); w.tick()
    for _ in range(5):
        w.e._reconcile_journal([], w.s)
    assert w.journal == 1.66
    print("OK 29: der allgemeine Journal-Abgleich fasst ETF-Anteile nicht an")


def test_30_not_aus():
    w = Welt(); Boerse.lage = "hoch"; w.tick()
    Boerse.lage = "mitte"; w.am("2027-01-13 10:00"); Boerse.lage = "hoch"; w.am("2027-01-14 10:00")
    assert len(w.lose) >= 2
    w.b.mensch(TK, 1.0)
    res = w.e.kill()
    assert abs(w.broker - 1.0) < 1e-6 and not w.lose and res["closed_positions"] == [TK], (w.broker, res)
    assert len(res["errors"]) == 1 and "liegen noch 1 Stück, von denen der Bot nichts weiß" in res["errors"][0], res      # der Mensch hat sie nicht eingetragen
    n = len(w.orders); Boerse.lage = "mitte"; w.am("2027-01-15 10:00")
    assert len(w.orders) == n, "nach dem Not-Aus sendet auch ein noch laufender Durchlauf nichts mehr"
    w = Welt(); w.b.plan = ["wartet"]; w.tick(2)
    assert not w.e.kill()["errors"] and not w.b.offen and not w.b.orders, "ein wartender Kauf wird storniert"
    # Der Verkauf bleibt liegen (Boerse zu): genau EINE Order ueber alle Lose, kein Eintrag wird voreilig geschlossen.
    w = Welt(); Boerse.lage = "mitte"; w.tick(); Boerse.lage = "hoch"; w.am("2027-01-13 10:00")
    w.b.plan = ["wartet"]; nr = w.b.nr
    res = w.e.kill()
    assert w.b.nr == nr + 1 and len(w.b.offen) == 1 and w.b.offen[0]["order"]["quantity"] == -5.0, w.b.offen
    assert len(w.lose) == 2 and any("noch nicht ausgeführt" in f for f in res["errors"]) and not res["closed_positions"], res
    res = w.e.kill()                                          # ein zweiter Druck auf den Knopf verkauft nicht noch einmal
    assert w.b.nr == nr + 1 and any("schon unterwegs" in f for f in res["errors"]), res
    print("OK 30: Not-Aus verkauft alle Lose mit einer Order, laesst fremde Stuecke liegen und sendet danach nichts mehr")


def test_31_trockenlauf():
    w = Welt(dry_run=True); w.tick(3)
    assert not w.b.orders and w.journal == 1.66
    w.am("2027-01-13 10:00", 3)
    assert w.journal == 1.66
    Boerse.lage = "hoch"; w.am("2027-01-14 10:00", 3)
    assert w.journal == 5.0, "auch im Trockenlauf ist das ausgegebene Geld weg"
    Boerse.lage = "tief"; w.am("2027-01-15 10:00", 3)
    assert not w.b.orders and not w.lose
    print("OK 31: Trockenlauf bucht nur im Journal")


def test_32_kaputte_zustandsdatei():
    # Schlimmster Fall: Der Kauf ist beim Broker, das Journal weiss nichts davon, und die Zustandsdatei ist weg.
    w = Welt(); w.b.plan = ["absturz"]
    try:
        w.tick()
    except Absturz:
        pass
    (w.ordner / "etf_modus.json").write_text("{kaputt", encoding="utf-8")
    w.neustart(); w.tick(3)
    assert w.orders == [1.66] and w.sperre.exists() and meldung("unlesbar"), w.orders
    w.neustart(); w.am("2027-01-13 10:00", 3)
    assert w.orders == [1.66], "auch nach dem Neustart und am naechsten Tag kein Kauf ohne Freigabe"
    # Verkaufen geht trotzdem.
    w = Welt(); Boerse.lage = "hoch"; w.tick()
    (w.ordner / "etf_modus.json").write_text("", encoding="utf-8")
    Boerse.lage = "tief"; w.neustart(); w.am("2027-01-13 10:00", 3)
    assert w.orders == [5.0, -5.0] and not w.lose
    print("OK 32: kaputte Zustandsdatei -> keine Kaeufe, bis ein Mensch nachgesehen hat, Verkaeufe gehen")


def test_33_zufall():
    """Viele Handelstage mit zufaelligen Kursen, Signalen, Stoerungen, Neustarts und einem Menschen, der nebenbei eigene
    Stuecke kauft und verkauft. Regeln, die immer gelten muessen: Journal = Broker minus Stuecke des Menschen, sobald keine
    Order offen ist; hoechstens ein ausgefuehrter Kauf je Tag; nie Schulden; nie ueber dem Einsatz."""
    for saat in range(4):
        z = random.Random(saat)
        w = Welt(etf_einsatz_pct=z.choice([50.0, 100.0]))
        tag, gesendet, fremd = date(2027, 1, 12), 0, 0.0
        wo = lambda: f"Saat {saat}, {tag}"
        for _ in range(250):
            while not xetra_offen(tag):
                tag += timedelta(days=1)
            Boerse.schluss = Boerse.kurs
            Boerse.kurs = round(Boerse.kurs * (1 + z.gauss(0.0003, 0.012)), 2)
            if z.random() < 0.3:
                Boerse.lage = z.choice(["hoch", "mitte", "tief"])
            vorher = len(w.b.orders)
            stoerungen = ["ok", "ok", "unklar_da", "unklar_weg", "nicht_gesendet", "abgelehnt", "wartet", "teil", "absturz"]
            w.b.plan = [z.choice(stoerungen) for _ in range(3)] if z.random() < 0.4 else []
            Uhr.stelle(f"{tag} 10:{z.randrange(10, 50)}")
            for _ in range(5):
                try:
                    w.tick()
                except Absturz:
                    w.neustart()
                if z.random() < 0.05:
                    w.neustart()
                if z.random() < 0.3:
                    w.b.ausfuehren()
            w.b.plan = []; w.b.ausfuehren()
            w.tick(3)                                        # Zeit zum Klaeren
            heute = w.b.orders[vorher:]
            assert w.b.bar > -1e-6, f"{wo()}: Schulden"
            assert sum(1 for o in heute if o["stueck"] > 0) <= 1, f"{wo()}: {heute}"
            if not w.zustand.get("absicht"):
                assert abs(w.broker - fremd - w.journal) < 1e-6, f"{wo()}: Broker {w.broker}, Mensch {fremd}, Journal {w.journal}"
                if fremd and z.random() < 0.3:               # der Mensch verkauft seine Stuecke wieder
                    w.b.mensch(TK, -fremd); fremd = 0.0; w.eigene(0)
                elif not fremd and z.random() < 0.05 and w.b.bar > 2 * Boerse.kurs:
                    w.b.mensch(TK, 1.0); fremd = 1.0
                    if z.random() < 0.7:                     # manchmal vergisst er, sie einzutragen
                        w.eigene(1.0)
            eigen = (w.broker - fremd) * Boerse.kurs
            assert eigen / (w.b.bar + eigen) <= w.s["etf_einsatz_pct"] / 100 + 0.12, f"{wo()}: Anteil {eigen / (w.b.bar + eigen):.0%}"
            if w.sperre.exists() and z.random() < 0.5:
                w.eigene(fremd); w.sperre.unlink()           # der Mensch hat nachgesehen, seine Stuecke eingetragen und freigegeben
            gesendet += len(heute)
            tag += timedelta(days=1)
        # Am Ende ohne Stoerung: Nach ein paar Tagen muss alles verkauft und im Journal geschlossen sein. Uebrig bleiben darf nur
        # ein Rest unter 0,01 Stueck (halbe Ausfuehrung einer Order mit zwei Nachkommastellen), und der steht auch im Journal.
        w.eigene(fremd); w.sperre.unlink(missing_ok=True)
        Boerse.lage = "tief"
        for _ in range(5):
            tag += timedelta(days=1)
            while not xetra_offen(tag):
                tag += timedelta(days=1)
            w.am(f"{tag} 10:00", 5)
        assert abs(w.broker - fremd - w.journal) < 1e-6 and w.journal < 0.01, f"{wo()}: Broker {w.broker}, Mensch {fremd}, Journal {w.journal}, {w.zustand}"
        assert gesendet >= 30, f"Saat {saat}: nur {gesendet} Orders, der Bot haengt irgendwo"
    print("OK 33: 4 x 250 Handelstage mit Stoerungen, Neustarts und Eingriffen von Hand, alle Regeln eingehalten")


# ================================================================ Schwankungs-Bremse und Signal
def bremse_von_hand(schluss):
    """Regeltext von Kandidat A, Schritt fuer Schritt nachgerechnet: Anteil der Durchschnitte, ueber denen der Schluss liegt,
    mal 20 % geteilt durch die Schwankung der letzten 20 Tage (hoechstens mal 1)."""
    c = [float(x) for x in schluss]
    drueber = sum(c[-1] > sum(c[-n:]) / n for n in (50, 150, 200)) / 3
    schwankung = statistics.stdev(math.log(c[i] / c[i - 1]) for i in range(len(c) - 20, len(c))) * math.sqrt(252) * 100
    return drueber * min(1.0, 20.0 / schwankung) if schwankung else drueber


def test_34_bremse():
    t, z = H1Bremse(), random.Random(7)
    assert DEFAULT_SETTINGS["etf_taktik"] == t.key and t.schwelle == 0.10
    gebremst = 0
    for _ in range(300):
        c = [100.0]
        for _ in range(z.choice([200, 201, 260])  - 1):
            c.append(c[-1] * math.exp(z.gauss(0.0005, 0.01)))
        for i in range(-20, 0):                               # die letzten 20 Tage mal ruhig, mal wild
            c[i] = c[i - 1] * math.exp(z.gauss(0.002, z.choice([0.003, 0.02, 0.05])))
        ziel = t.ziel({NDX: pd.Series(c)})[0][ETF]
        assert abs(ziel - bremse_von_hand(c)) < 1e-12, (ziel, bremse_von_hand(c))
        gebremst += 0 < ziel < H1Drittel().ziel({NDX: pd.Series(c)})[0][ETF]
    assert gebremst > 50, gebremst
    assert t.ziel({NDX: pd.Series([100.0] * 199 + [100.0])})[0] == {ETF: 0.0} and t.ziel({NDX: pd.Series(range(1000, 1300))})[0] == {ETF: 1.0}
    # Ganzer Durchlauf: 19 Tage ohne Bewegung, dann +10 %. Schwankung = ln(1,1) / Wurzel(20) x Wurzel(252) = 33,8 %.
    w = Welt(etf_taktik="h1_bremse"); w.tick(3)
    soll = 1000 * 0.5 / 3 * 20 / (math.log(1.1) / math.sqrt(20) * math.sqrt(252) * 100)
    assert w.orders == [math.floor(soll) / 100] == [0.98] and "Schwankung 34 %" in w.lose[0]["entry_reason"], (soll, w.orders)
    print("OK 34: Schwankungs-Bremse wie im Regeltext, 300 Zufallsreihen und ein ganzer Durchlauf")


def test_35_falscher_indexschluss():
    echt = be.fetch_candles
    def gestoert(tag, faktor):
        def f(symbol, timeframe, period=None, timeout_seconds=20):
            df = echt(symbol, timeframe, period, timeout_seconds)
            if symbol == NDX:
                df = df.copy(); fertig = len(df) - 1          # die letzte Zeile ist die laufende Kerze
                df.iloc[fertig - tag] = df.iloc[fertig - tag] * faktor
            return df
        return f
    try:
        for tag, faktor, handel in ((1, 1.3, False), (1, 0.7, False), (5, 0.7, False), (25, 10.0, False), (3, -1.0, False), (3, 0.0, False),
                                    (40, 1.3, False), (199, 0.7, False), (249, 1.3, False), (260, 1.3, True), (5, 1.0, True)):
            w = Welt(etf_taktik="h1_bremse"); Boerse.lage = "hoch"
            be.fetch_candles = gestoert(tag, faktor); w.tick(3)
            assert bool(w.orders) == handel, (tag, faktor, w.orders)
            w.am("2027-01-12 17:01", 2)
            assert meldung("heute nicht gehandelt") != handel, (tag, faktor)
    finally:
        be.fetch_candles = echt
    # Tage fehlen oder kommen doppelt, oder der letzte Schluss ist nur der vom Vortag noch einmal
    def fehlt(von, zahl):
        return lambda df: df.drop(df.index[len(df) - 1 - von:len(df) - 1 - von + zahl])
    def doppelt(df):
        return pd.concat([df.iloc[:-2], df.iloc[-3:-2], df.iloc[-2:]])
    def steht(df):
        df = df.copy(); df.iloc[-2] = df.iloc[-3]; return df
    # Fehlt einer der letzten 21 Schluesse, stimmt die Schwankung nicht. Bis mittags wird neu versucht, dann mit der Luecke gerechnet.
    for aendern, morgens, mittags in ((fehlt(100, 5), True, True), (fehlt(100, 6), False, False), (fehlt(22, 1), True, True), (fehlt(21, 1), False, True),
                                      (fehlt(4, 3), False, True), (doppelt, False, False), (steht, False, False)):
        w = Welt(); Boerse.lage = "hoch"
        be.fetch_candles = lambda symbol, *a, **k: aendern(echt(symbol, *a, **k)) if symbol == NDX else echt(symbol, *a, **k)
        try:
            w.tick(3)
            assert bool(w.orders) == morgens, (aendern, w.orders)
            w.am("2027-01-12 12:00", 2)
        finally:
            be.fetch_candles = echt
        assert bool(w.orders) == mittags, (aendern, w.orders)
    print("OK 35: falsche, fehlende, doppelte oder stehende Schlusskurse im letzten Jahr -> kein Handel, Meldung am Abend")


# ================================================================ Weitere Stoerungen
def test_36_storniert_vom_broker():
    w = Welt(); w.b.plan = ["storniert"]; w.tick(2)
    assert w.b.nr == 1 and w.zustand["absicht"]
    w.tick(3)
    assert w.b.nr == 2 and w.orders == [1.66], "laut Historie storniert: sofort neuer Versuch, nicht erst nach zehn Minuten"
    w.gleich()
    w = Welt(); w.b.plan = ["storniert"] * 5; w.tick(30)
    assert w.b.nr == 3 and not w.orders and w.zustand["erledigt"] and meldung("klappt nicht")
    print("OK 36: Broker storniert eine angenommene Order -> neuer Versuch, nach dreien Schluss fuer heute")


def test_37_absturz_vor_dem_senden():
    w = Welt(); w.b.plan = ["absturz_davor"]
    try:
        w.tick(); raise AssertionError("Absturz erwartet")
    except Absturz:
        pass
    assert w.zustand["absicht"] and not w.b.nr
    w.neustart(); w.tick(30)
    assert not w.orders, "die Absicht steht da, also koennte die Order draussen sein: am selben Tag nichts Neues"
    assert meldung("endete genau beim Senden") and len(MELDUNGEN) == 1, MELDUNGEN
    w.am("2027-01-13 10:00", 3)
    assert w.orders == [1.66] and meldung("geklärt"), MELDUNGEN
    w.gleich()
    print("OK 37: Absturz direkt vor dem Senden -> bis zum naechsten Tag nachsehen, dann genau ein Kauf")


def test_38_historie_weg():
    for was, soll in (("teil", 0.83), ("storniert", 1.66)):
        w = Welt(); w.b.plan = [was]; w.b.historie_weg = True; w.tick(20)
        assert w.b.nr == 1 and not w.lose and meldung("noch ungeklärt"), "ohne Historie nichts buchen und nichts neu senden"
        w.b.historie_weg = False; w.tick(3)
        w.gleich()
        assert w.journal == soll, (was, w.journal)
    w = Welt(); w.b.historie_weg = True; w.tick(3)            # normal ausgefuehrt: Der Bestand reicht als Beleg
    w.gleich(); assert w.orders == [1.66]
    print("OK 38: Order-Historie nicht abrufbar -> warten, bis der Ausgang feststeht")


def test_39_eigene_stuecke_bestaetigt():
    for datei, meldet in (({TK: 5.0}, False), ({TK: 3.0}, True), ({}, True)):
        w = Welt(bar=2000.0)
        w.b.mensch(TK, 5.0)
        (w.ordner / "eigene_bestaende.json").write_text(json.dumps(datei), encoding="utf-8")
        w.tick(3)
        assert w.journal == (0 if meldet else 2.5) and meldung("unbekannte Stücke") == w.sperre.exists() == meldet, (datei, MELDUNGEN)
        Boerse.lage = "tief"; w.am("2027-01-13 10:00", 3)
        assert w.broker == 5.0 and not w.lose
    print("OK 39: nur ganz bestaetigte eigene Stuecke geben den Kauf frei, und sie bleiben liegen")


def test_40_moduswechsel_mit_offener_order():
    w = Welt(); w.b.plan = ["wartet"]; w.tick(2)
    assert not w.lose
    w.s["strategy_mode"] = "swing"; MELDUNGEN.clear(); w.tick(3)
    assert sum("ohne Verwaltung" in t for t, _ in MELDUNGEN) == 1, MELDUNGEN
    w.b.ausfuehren(); w.s["strategy_mode"] = "etf"; w.tick(2)
    w.gleich(); assert w.b.nr == 1
    print("OK 40: anderer Modus, waehrend eine ETF-Order offen ist -> Meldung, spaeter genau einmal gebucht")


# ================================================================ Mehrere ETFs
class Zwei:
    """Nur fuer den Test: zwei ETFs, das Ziel steht in `soll`."""
    key, titel, signale, etfs, historie, schwelle = "test_zwei", "Test", (NDX,), (ETF, "SXR8.DE"), 1, 0.10
    soll = {}

    def ziel(self, schluss):
        return dict(self.soll), "Test"


def test_41_zwei_etfs():
    T2 = "SXR8d_EQ"
    em.taktik = lambda key: Zwei()
    try:
        w = Welt(etf_ticker={ETF: TK, "SXR8.DE": T2}, etf_einsatz_pct=100.0)
        w.b.meta[T2] = {"ticker": T2, "isin": "IE00B5BMR087", "currencyCode": "EUR"}
        Zwei.soll = {ETF: 0.7, "SXR8.DE": 0.3}; w.tick(4)
        gesendet = lambda ab: [(o["ticker"], o["stueck"]) for o in w.b.orders[ab:]]
        assert gesendet(0) == [(T2, 3.0), (TK, 6.93)], w.b.orders                    # 1 % Bargeld bleibt uebrig
        Zwei.soll = {ETF: 0.0, "SXR8.DE": 1.0}; w.am("2027-01-13 10:00", 1)
        assert gesendet(2) == [(TK, -6.93)], "der Verkauf geht zuerst raus"
        w.neustart(); w.tick(3)                               # Neustart zwischen Verkauf und Kauf
        assert gesendet(3) == [(T2, 6.93)], w.b.orders[3:]
        assert abs(w.b.pos[T2][0] - 9.93) < 1e-9 and w.b.bar > 0 and {t["ticker"] for t in w.lose} == {T2}
        w.am("2027-01-14 10:00", 3)
        assert len(w.b.orders) == 4
        for falsch in ({ETF: 0.7, "SXR8.DE": 0.5}, {ETF: -0.1, "SXR8.DE": 0.5}, {ETF: 0.5}, {ETF: float("nan"), "SXR8.DE": 0.1}):
            Zwei.soll = falsch; MELDUNGEN.clear(); w.neustart(); w.am("2027-01-15 10:00", 3)
            assert len(w.b.orders) == 4 and len(MELDUNGEN) == 1 and meldung("Unsinn"), (falsch, MELDUNGEN)
    finally:
        em.taktik = echte_taktik
    print("OK 41: zwei ETFs: Verkauf zuerst, Kauf mit dem frei gewordenen Geld, auch nach einem Neustart")


# ================================================================ Luecken aus dem Mutationstest vom 2026-12-27
def test_42_antwort_weg_und_order_wartet():
    """Ohne Order-ID muss der Bot seine Order an Titel, Menge, Richtung und Zeit erkennen. Fehlt die Zeit, gilt sie als seine."""
    for kauf in (True, False):
        for ohne_zeit in (False, True):
            w = Welt()
            if not kauf:
                Boerse.lage = "hoch"; w.tick(); Boerse.lage = "tief"; Uhr.stelle("2027-01-13 10:00")
            n = w.b.nr
            w.b.plan = ["unklar_wartet"]; w.tick()
            if ohne_zeit:
                w.b.offen[0]["order"].pop("createdAt")
            w.tick(20)
            assert w.b.nr == n + 1 and meldung("wartet noch"), (kauf, ohne_zeit, w.b.nr)
            w.b.ausfuehren(); w.tick(6 if ohne_zeit else 2)       # ohne Uhrzeit zaehlt erst, dass der Titel mehrmals im Depot fehlt
            w.gleich()
            assert w.b.nr == n + 1 and w.broker == (1.66 if kauf else 0) and not w.sperre.exists(), (kauf, ohne_zeit)
    print("OK 42: Antwort verloren, Order liegt noch beim Broker -> warten, nie ein zweites Mal senden")


def test_43_antwort_weg_historie_klaert():
    for was, kaeufe in (("unklar_teil", [0.83]), ("unklar_storniert", [1.66])):
        w = Welt(); w.b.plan = [was]; w.tick(6)
        w.gleich()
        assert w.orders == kaeufe and not w.sperre.exists(), (was, w.orders)
        assert meldung("unklar") and meldung("geklärt") == (was == "unklar_storniert"), MELDUNGEN
    w = Welt(); Boerse.lage = "hoch"; w.tick(); Boerse.lage = "tief"; w.b.plan = ["unklar_teil"]; w.am("2027-01-13 10:00", 6)
    w.gleich()
    assert w.orders == [5.0, -2.5, -2.5] and w.b.nr == 3, "halb verkauft: gebucht, dann geht genau der Rest raus"
    print("OK 43: Antwort verloren, Historie kennt den Ausgang -> richtig gebucht, Sperre von selbst weg")


def test_44_kleiner_rest_wird_verkauft():
    class Fest(H1Drittel):
        soll = 0.12
        def ziel(self, schluss):
            return {ETF: self.soll}, "Test"
    em.taktik = lambda key: Fest()
    try:
        w = Welt(); w.tick(2)
        assert w.orders == [0.6]
        Boerse.kurs = Boerse.schluss = 70.0                   # noch 4,3 % des Kapitals, die Schwelle liegt bei 5
        w.am("2027-01-13 10:00", 2); assert len(w.orders) == 1
        Fest.soll = 0.0; w.am("2027-01-14 10:00", 2)
        assert w.orders == [0.6, -0.6] and not w.lose, "Ziel 0 heisst ganz raus, auch unter der Schwelle"
    finally:
        em.taktik = echte_taktik
    print("OK 44: Ziel 0 verkauft auch einen kleinen Bestand unter der Schwelle")


def test_45_rundung_zwischen_journal_und_broker():
    """Liegt ein Hauch weniger da als im Journal, verkauft der Bot, was da ist. Liegt mehr da, bleibt der Rest liegen: Verkauft wird nie
    mehr, als im Journal steht. Unter 1 Euro fragt er auch niemanden danach."""
    for broker, bleibt in ((1.659, 0.0), (1.661, 0.001)):     # z. B. nach einem Split anders gerundet
        w = Welt(); w.b.erlaubt = w.b.gelernt = 3; w.tick()
        assert w.journal == 1.666
        w.e.journal.update_quantity(w.lose[0]["id"], 1.66, 100.0)
        w.b.pos[TK] = (broker, 100.0)
        Boerse.lage = "tief"; w.am("2027-01-13 10:00", 3)
        assert abs(w.broker - bleibt) < 1e-9 and not w.lose and w.b.nr == 2 and not w.sperre.exists(), (broker, w.broker, w.journal)
    print("OK 45: Journal und Broker weichen in der dritten Stelle ab -> verkauft und geschlossen, nie mehr als im Journal")


def test_46_mensch_verkauft_vor_dem_bot():
    w = Welt(); Boerse.lage = "hoch"; w.tick()
    w.b.mensch("ANDERE", 0.0001)                     # stoert nicht
    w.b.mensch(TK, 3.0)                              # eigene Stuecke des Menschen
    Boerse.lage = "mitte"; w.b.plan = ["abgelehnt"]; w.am("2027-01-13 10:00")
    w.b.mensch(TK, -5.0)                             # er verkauft mehr als seine, dem Bot bleiben 3
    w.tick(5)
    w.gleich()
    assert w.broker == 1.67 and w.orders[-1] == -1.33, w.orders      # 3,00 - 1,33 = ein Sechstel von 1000 €. Nach dem alten Plan waeren es -3,34
    print("OK 46: Bestand aendert sich zwischen Plan und Verkauf -> die Menge wird neu gerechnet")


def test_47_kaufkurs_ohne_historie():
    w = Welt(); w.b.ohne_kurs = True; w.tick()
    Boerse.lage = "hoch"; w.b.aufschlag = 1.01; w.am("2027-01-13 10:00")
    assert [round(t["entry_price"], 2) for t in w.lose] == [100.0, 101.0], "aus dem Durchschnittskurs des Brokers gerechnet"
    w = Welt(); w.b.ohne_kurs = True; w.b.aufschlag = 1.2; w.tick()
    assert w.lose[0]["entry_price"] == 100.0, "unglaubhafter Durchschnittskurs: Es gilt der Kurs vor der Order"
    print("OK 47: Kaufkurs ohne Order-Historie kommt aus dem Durchschnittskurs, wenn er glaubhaft ist")


def test_48_uhren_gehen_verschieden():
    for uhr in (-900, 900):                                   # die Order traegt eine Zeit weit vor oder nach dem Senden
        w = Welt(); w.b.uhr = uhr; w.b.plan = ["unklar_wartet"]; w.tick(20)
        assert w.b.nr == 1 and len(w.b.offen) == 1 and not w.lose, (uhr, w.b.nr)
        w.b.ausfuehren(); w.tick(2)
        assert w.orders == [1.66] and w.journal == 1.66 and not w.sperre.exists(), (uhr, w.orders)
        w = Welt(); Boerse.lage = "hoch"; w.tick()            # dasselbe beim Verkauf: nie ein zweiter
        w.b.uhr = uhr; Boerse.lage = "tief"; w.b.plan = ["unklar_wartet"]; w.am("2027-01-13 10:00", 20)
        assert w.b.nr == 2 and len(w.b.offen) == 1, (uhr, w.b.nr)
    print("OK 48: eine wartende Order wird auch erkannt, wenn die Uhren verschieden gehen")


def kill_beim_warten(w):
    """Drueckt den Kill-Switch aus einem zweiten Thread, sobald der Bot im naechsten Durchlauf auf den Broker wartet.
    Liefert das Ergebnis des Kill-Switch."""
    ergebnis = {}
    knopf = threading.Thread(target=lambda: ergebnis.update(w.e.kill()), daemon=True)

    def warten(sekunden):
        if knopf.ident is None:
            knopf.start()
            assert w.e._stop_event.wait(10)
        Uhr.weiter(sekunden)
    be.time.sleep = warten
    try:
        w.tick()
        knopf.join(30)
        assert ergebnis, "der Kill-Switch haengt"
    finally:
        be.time.sleep = Uhr.weiter
    return ergebnis


def test_49_kill_mitten_in_der_order():
    w = Welt(); w.b.plan = ["wartet"]                         # der Kauf wartet beim Broker: stornieren
    vorher = Uhr.jetzt; res = kill_beim_warten(w)
    assert Uhr.jetzt - vorher < timedelta(seconds=75) and not meldung("wartet noch"), "nach dem Knopf wird nicht weiter gewartet"
    assert not w.b.offen and not w.b.orders and not w.lose and not res["errors"] and w.zustand["absicht"] is None, (res, w.b.offen)
    w = Welt()                                                # der Kauf ist gerade durch: erst buchen, dann verkaufen
    res = kill_beim_warten(w)
    assert w.orders == [1.66, -1.66] and not w.lose and res == {"closed_positions": [TK], "errors": []}, (res, w.orders)
    w = Welt(); Boerse.lage = "hoch"; w.tick()                # ein Verkauf wartet: kein zweiter daneben
    Boerse.lage = "tief"; w.b.plan = ["wartet"]; Uhr.stelle("2027-01-13 10:00")
    res = kill_beim_warten(w)
    assert w.b.nr == 2 and len(w.b.offen) == 1 and len(w.lose) == 1 and all(any(x in f for f in res["errors"]) for x in ("unterwegs", "noch ungeklärt")), res
    print("OK 49: Kill-Switch mitten in einer Order -> Kauf storniert oder mitverkauft, Verkauf nie doppelt")


def test_50_kill_nach_verlorener_antwort():
    for plan, orders, text in (("unklar_da", [1.66, -1.66], None), ("unklar_wartet", [], None), ("unklar_weg", [], "ungeklärt")):
        w = Welt(); w.b.plan = [plan]; w.tick()
        assert w.sperre.exists() and w.zustand["absicht"]
        res = w.e.kill()
        assert w.orders == orders and w.broker == 0 and not w.b.offen and not w.lose, (plan, w.orders, w.b.offen)
        assert (len(res["errors"]) == 1 and text in res["errors"][0]) if text else not res["errors"] and not w.sperre.exists(), (plan, res)
    print("OK 50: Kill-Switch nach einer verlorenen Antwort klaert erst den Ausgang, dann verkauft er")


def test_51_kill_oder_pause_beim_kursabruf():
    for knopf, danach in ((lambda e: e.kill(), []), (lambda e: e.pause(), [1.66])):
        w = Welt(); knopf_gedrueckt = []

        def kurse(symbol, timeframe, *a, **k):
            if timeframe == "5m" and not knopf_gedrueckt:
                knopf_gedrueckt.append(knopf(w.e))
            return fake_candles(symbol, timeframe, *a, **k)
        be.fetch_candles = kurse
        try:
            w.tick()
        finally:
            be.fetch_candles = fake_candles
        assert knopf_gedrueckt and w.b.nr == 0 and not w.zustand.get("absicht"), "nach dem Knopf geht nichts mehr raus"
        w.e._pause_event.clear(); w.tick(2)
        assert w.orders == danach, w.orders                   # nach dem Kill nie, nach der Pause im naechsten Durchlauf
    w = Welt(); Boerse.lage = "hoch"; w.tick()                # der Bot hat die Verkaufsmenge schon gerechnet, da kommt ihm der Kill zuvor
    w.b.mensch(TK, 5.0)                              # so viele Stuecke gehoeren einem Menschen
    Boerse.lage = "tief"; Uhr.stelle("2027-01-13 10:00")
    etf = w.e._etf; speichern = etf._speichern
    etf._speichern = lambda *a, **k: (speichern(*a, **k), w.e.kill() if etf.st.get("schritte") and not w.e._stop_event.is_set() else None)
    for _ in range(5):                                        # die ersten Durchlaeufe sieht er nach, woher die 5 Stuecke mehr kommen
        if not w.e._stop_event.is_set():
            w.tick()
    assert w.e._stop_event.is_set() and w.orders[-1] == -5.0 and w.broker == 5.0 and not w.lose, "nur einmal verkauft, die Stuecke des Menschen bleiben"
    print("OK 51: Kill-Switch oder Pause, waehrend Kurse geladen werden -> die Order geht nicht mehr raus")


def test_52_nachkommastellen_bekannt():
    c = Trading212Client("schluessel", "geheim", "practice")
    assert c.menge_abrunden(TK, 0.123456789) == 0.12345 and c.menge_abrunden("UNBEKANNT", 0.129) == 0.12
    c._stellen[TK] = 3                                        # aus einer Ablehnung gelernt: geht vor
    assert c.menge_abrunden(TK, -0.123456789) == -0.123
    print("OK 52: SXRV startet mit 5 Nachkommastellen, Gelerntes geht vor")


def test_54_grenzen_ueber_mehrere_tage():
    """Tagesgrenze: Kaeufe ruhen nur an diesem Tag. Not-Aus: Sie ruhen, bis ein Mensch die Datei loescht."""
    for grenze in ("daily_drawdown_limit_pct", "equity_kill_pct"):
        w = Welt(etf_einsatz_pct=100.0, **{grenze: 3.0}); w.tick()
        assert w.orders == [3.33]
        Boerse.lage = "hoch"; w.am("2027-01-13 09:00")                              # vor dem Handel: Startwert des Tages
        Boerse.kurs = 88.0; w.am("2027-01-13 10:00", 3)                             # Konto 4 % im Minus
        assert w.orders == [3.33] and "Käufe ruhen" in w.e.state.last_signals[TK]["reason"], (grenze, w.orders)
        w.neustart(); w.tick(2)
        assert w.orders == [3.33], (grenze, "nach einem Neustart gilt die Grenze weiter")
        w.am("2027-01-14 10:00", 2)
        if grenze == "equity_kill_pct":
            assert w.orders == [3.33], "Not-Aus gilt auch am naechsten Tag"
            (w.ordner / "equity_guard.json").unlink(); w.am("2027-01-15 10:00", 2)
        assert len(w.orders) == 2 and w.orders[1] > 6, (grenze, w.orders)
        w.gleich()
    print("OK 54: Tagesgrenze gilt einen Tag, der Not-Aus bis zur Freigabe")


def test_55_gleiche_regel_wie_im_papierhandel():
    """Bot (app/strategy/etf_ziel.py) und Papierhandel (sim/zielgewichte.py) haben je eine eigene Fassung der Regel, damit der Bot
    nichts aus sim/ braucht. Aendert jemand nur eine davon, schlaegt dieser Test an."""
    from sim import zielgewichte as papier
    z = random.Random(11)
    for bot, sim in ((H1Bremse(), papier.H1Bremse()), (H1Drittel(), papier.H1Drittel())):
        for feld in ("key", "titel", "signale", "etfs", "historie", "schwelle"):
            assert getattr(bot, feld) == getattr(sim, feld), (bot.key, feld)
        ziele = set()
        for _ in range(200):
            c = [100.0]
            for _ in range(z.choice([199, 200, 250])):
                c.append(c[-1] * math.exp(z.gauss(0.0003, z.choice([0.005, 0.02]))))
            schluss = {NDX: pd.Series(c)}
            assert bot.ziel(schluss) == sim.ziel(schluss), (bot.key, c[-3:])
            ziele.add(round(bot.ziel(schluss)[0][ETF], 2))
        assert len(ziele) >= (4 if bot.key == "h1_nasdaq" else 30), ziele
        zu_kurz = {NDX: pd.Series([100.0] * 199)}
        for t, fehler in ((bot, ZuWenigDaten), (sim, papier.ZuWenigDaten)):
            try:
                t.ziel(zu_kurz)
                raise AssertionError("ZuWenigDaten erwartet")
            except fehler:
                pass
    print("OK 55: Bot und Papierhandel rechnen dasselbe Ziel, 400 Zufallsreihen")


def test_56_not_aus_mit_kaputtem_journal():
    """journal.db ist beschaedigt. Vorher brach der Kill-Switch mit einem Fehler ab und verkaufte gar nichts. Jetzt gilt, was sich der
    ETF-Modus gemerkt hat, in jedem Modus. Ist auch das weg, verkauft er nichts und nennt, was da liegt."""
    for mode in ("etf", "swing"):
        for gemerkt in (True, False):
            w = Welt(); w.tick()
            w.b.mensch(TK, 1.5)
            w.eigene(1.5)
            assert w.zustand["bestand"] == {TK: 1.66}, w.zustand
            if not gemerkt:
                (w.ordner / "etf_modus.json").unlink(); w.neustart()
            (w.ordner / "journal.db").write_bytes(b"kein Journal mehr " * 500)
            w.s["strategy_mode"] = mode
            res = w.e.kill()
            assert abs(w.broker - (1.5 if gemerkt else 3.16)) < 1e-6, (mode, gemerkt, w.broker, res)
            assert len(res["errors"]) == 1 and "Journal nicht lesbar" in res["errors"][0], res
            text = f"gehört: {TK}. " if gemerkt else f"gehört: nichts. Im Depot liegen noch 1.66 Stück {TK}."
            assert text in res["errors"][0] and res["closed_positions"] == ([TK] if gemerkt else []), res
    print("OK 56: Not-Aus mit kaputtem Journal verkauft den gemerkten ETF-Bestand, ohne ihn nichts")


def test_56b_gemerkter_bestand():
    """Der Bestand in etf_modus.json folgt dem Journal: nach Kauf, Verkauf, Verkauf von Hand und in einem anderen Modus."""
    merkt = lambda w: {tk: round(q, 9) for tk, q in w.zustand["bestand"].items()}
    w = Welt(); Boerse.lage = "hoch"; w.tick()
    assert merkt(w) == {TK: 5.0}
    Boerse.lage = "mitte"; w.am("2027-01-13 10:00", 2)
    assert merkt(w) == {TK: w.journal} and 0 < w.journal < 2
    w.b.mensch(TK, -1.0); w.tick(5)
    assert merkt(w) == {TK: w.journal} and abs(w.journal - 0.67) < 0.02, (merkt(w), w.journal)
    w.s["strategy_mode"] = "swing"; w.b.mensch(TK, -w.broker); w.tick(5)
    assert merkt(w) == {} and not w.lose, "auch im anderen Modus"
    w = Welt(); w.tick(); nr = w.lose[0]["id"]            # mehrere Eintraege, einer davon wird ausserhalb geaendert
    w.e.journal.update_quantity(nr, 1.5, 100.0); w.b.pos[TK] = (1.5, 100.0); w.tick()
    assert merkt(w) == {TK: 1.5}
    print("OK 56b: der gemerkte Bestand folgt dem Journal")


# ================================================================ Befunde der Pruefung vom 2026-12-27
def halten(ziel="hoch", **k):
    """Eine Welt, in der der Bot schon 5 Stueck haelt. Danach ist der 13.01., 10 Uhr, mit neuem Ziel."""
    w = Welt(**k); Boerse.lage = "hoch"; w.tick()
    assert w.orders == [5.0] and w.zustand["erledigt"]
    Boerse.lage = ziel; Uhr.stelle("2027-01-13 10:00"); MELDUNGEN.clear()
    return w


def test_57_kill_neben_teilverkauf():
    """Ein Teilverkauf wartet beim Broker, da kommt der Kill-Switch: Nur der Rest geht zusaetzlich raus, nie dieselben Stuecke."""
    for eigene in (0.0, 4.0):
        w = halten("mitte")
        if eigene:
            w.b.pos[TK] = (5.0 + eigene, 100.0); w.eigene(eigene)
        w.b.plan = ["wartet"]; w.tick(4)
        teil = -w.b.offen[0]["order"]["quantity"]
        assert 0 < teil < 5.0 and w.zustand["absicht"]["zuletzt_offen"]
        res = w.e.kill()
        assert [round(-x, 9) for x in w.orders[1:]] == [round(5.0 - teil, 9)] and len(w.b.offen) == 1, (w.orders, w.b.offen)
        assert not res["closed_positions"] and len(res["errors"]) == 1 and "schon unterwegs" in res["errors"][0], res
        assert abs(w.journal - teil) < 1e-9, "der Rest ist gebucht, der wartende Teil noch nicht"
        w.b.ausfuehren(); w.neustart(); w.am("2027-01-14 10:00", 2)
        assert not [q for q in w.orders if q < 0][2:] and abs(w.journal - (w.broker - eigene)) < 1e-6, (w.orders, w.journal, w.broker)
        zu = [x for x in w.e.journal.get_trades(50) if x["status"] == "closed"]
        assert abs(sum(x["quantity"] for x in zu) - 5.0) < 1e-6 and sum("Kill-Switch" in x["exit_reason"] for x in zu) == 1, [dict(x) for x in zu]
    print("OK 57: Kill-Switch neben einem wartenden Teilverkauf -> nur der Rest wird zusaetzlich verkauft")


def test_58_kill_wird_spaeter_ausgefuehrt():
    """Boerse zu: Der Verkauf des Kill-Switch wartet, der Bot ist aus. Nach dem naechsten Start wird er gebucht, die eigenen Stuecke
    des Menschen bleiben liegen. Das muss auch nach einem Neustart klappen, also in der Zustandsdatei stehen."""
    for ausgang in ("ausgefuehrt", "storniert"):
        w = halten("mitte")
        w.b.pos[TK] = (8.0, 100.0); w.eigene(3.0)
        w.b.plan = ["wartet"]; res = w.e.kill()
        assert w.b.offen[0]["order"]["quantity"] == -5.0 and not res["closed_positions"] and len(w.zustand["notverkauf"]) == 1, res
        nr = w.b.nr
        assert "schon unterwegs" in w.e.kill()["errors"][0] and w.b.nr == nr, "ein zweiter Druck sendet nichts"
        if ausgang == "ausgefuehrt":
            w.b.ausfuehren()
        else:
            w.b.cancel_order(str(nr))
        Boerse.lage = "tief"; w.neustart(); w.am("2027-01-14 10:00", 8)
        assert abs(w.broker - 3.0) < 1e-9 and not w.lose and not w.zustand["notverkauf"], (ausgang, w.broker, w.journal, w.orders)
        assert w.b.nr == nr + (ausgang == "storniert"), "storniert: Der Bot verkauft nach seinem Plan (Ziel 0) selbst"
    print("OK 58: Verkauf des Kill-Switch wartet -> nach dem Start gebucht oder nachgeholt, eigene Stuecke bleiben")


def test_59_kill_teilausfuehrung_und_ablehnung():
    w = halten(); w.b.plan = ["teil"]
    res = w.e.kill()
    assert w.orders == [5.0, -2.5, -2.5] and not w.lose and res == {"closed_positions": [TK], "errors": []}, (w.orders, res)
    w = halten(); w.b.plan = ["abgelehnt"]                    # einmal abgelehnt: noch einmal versuchen
    assert w.e.kill() == {"closed_positions": [TK], "errors": []} and w.broker == 0
    w = halten(); w.b.plan = ["abgelehnt"] * 9
    res = w.e.kill()
    assert w.b.nr == 4 and not res["closed_positions"] and w.journal == 5.0 and not w.zustand["notverkauf"], (w.b.nr, res)
    assert len(res["errors"]) == 1 and "5 Stück sind NICHT verkauft" in res["errors"][0] and "abgelehnt" in res["errors"][0], res
    w = halten(); w.b.plan = ["unklar_weg"]                   # Antwort fehlt: kein zweiter Verkauf auf Verdacht
    res = w.e.kill()
    assert w.b.nr == 2 and "ungeklärt" in res["errors"][0] and w.zustand["notverkauf"][0]["unklar"], res
    w = halten(); w.b.pos.clear()                             # im Depot ist nichts zu sehen: trotzdem versuchen und es sagen
    res = w.e.kill()
    assert w.b.nr == 4 and not res["closed_positions"] and "NICHT verkauft" in res["errors"][0], res
    print("OK 59: Kill-Switch wird nur zum Teil ausgefuehrt oder abgelehnt -> neuer Versuch, was liegen bleibt, wird gemeldet")


def test_60_mensch_hat_die_haelfte_verkauft():
    """Der Mensch hat vorher genau die Haelfte verkauft. Der Kill-Switch darf diesen Verkauf nicht fuer seinen halten."""
    w = halten(); w.b.mensch(TK, -2.5); w.tick(4)
    assert w.journal == 2.5 and w.sperre.exists()
    assert w.e.kill() == {"closed_positions": [TK], "errors": []} and w.orders == [5.0, -2.5, -2.5] and w.broker == 0
    print("OK 60: Kill-Switch verwechselt einen frueheren Verkauf von Hand nicht mit seinem")


def test_61_journal_gesperrt():
    """Die Order ist ausgefuehrt, das Journal laesst sich aber nicht beschreiben: merken, nachholen, so lange nicht handeln."""
    for kauf in (True, False):
        w = Welt() if kauf else halten("tief")
        echt = (w.e.journal.log_entry, w.e.journal.log_exit)
        def gesperrt(*a, **k): raise OSError("database is locked")
        w.e.journal.log_entry = w.e.journal.log_exit = gesperrt
        w.tick(5)
        n = len(w.orders)
        assert n == (1 if kauf else 2) and w.zustand["absicht"]["ausgefuehrt"] and meldung("Journal nicht beschreibbar"), (kauf, w.orders)
        assert sum("nicht beschreibbar" in x for x, _ in MELDUNGEN) == 1, "eine Meldung, nicht jede Minute"
        w.e.journal.log_entry, w.e.journal.log_exit = echt
        w.tick(2)
        w.gleich()
        assert len(w.orders) == n and w.zustand["absicht"] is None and w.zustand["erledigt"], (kauf, w.orders)
        preise = [x["entry_price"] if kauf else x["exit_price"] for x in w.e.journal.get_trades(5)]
        assert preise[0] == 100.0, preise
    print("OK 61: Journal gesperrt beim Buchen -> spaeter genau einmal nachgetragen, keine zweite Order")


def test_62_verkauf_von_hand_ohne_beleg():
    """Der Verkauf steht nicht in der Order-Historie. Dann raet der Bot nicht, sondern fragt. Loescht der Mensch die Datei, gilt das Depot."""
    w = halten(); w.b.hand_sichtbar = False
    w.b.mensch(TK, -2.0); w.tick(9)
    assert w.journal == 5.0 and not w.sperre.exists() and not MELDUNGEN
    w.tick()
    assert w.sperre.exists() and w.zustand["frage"] == TK and meldung("Im Journal stehen 5 Stück SXRVd_EQ, im Depot liegen 3"), MELDUNGEN
    w.neustart(); w.tick(5)
    assert w.journal == 5.0 and w.orders == [5.0, -2.0], "ohne Antwort passiert nichts, auch nach einem Neustart"
    w.sperre.unlink(); w.tick(2)
    assert w.journal == 5.0, "nach der Freigabe sieht er noch dreimal hin, ob das Depot dabei bleibt"
    w.tick()
    w.gleich()
    assert w.journal == 3.0 and not w.sperre.exists() and w.zustand["frage"] is None and meldung("angepasst")
    w.tick(2)
    assert w.orders == [5.0, -2.0, 2.0], "danach geht es normal weiter"
    print("OK 62: Bestand fehlt ohne Beleg -> der Mensch entscheidet, ob der Bestand im Depot gilt")


def test_63_eigene_und_bot_stuecke_im_selben_etf():
    """Mit eigenen Stuecken im selben ETF weiss nur der Mensch, wessen Stuecke verkauft wurden. Der Bot bucht nichts von selbst."""
    for berichtigt in (True, False):
        w = halten(); w.b.pos[TK] = (9.0, 100.0); w.eigene(4.0); w.tick(2)
        assert not w.sperre.exists() and w.orders == [5.0]
        w.b.mensch(TK, -1.0); w.tick(12)
        assert w.journal == 5.0 and w.sperre.exists() and meldung("Davon sind laut eigene_bestaende.json 4 deine"), MELDUNGEN
        if berichtigt:                                        # er hat eines von seinen verkauft
            w.eigene(3.0); w.tick()
        else:                                                 # er hat eines vom Bot verkauft
            w.sperre.unlink(); w.tick(3)
        assert w.journal == (5.0 if berichtigt else 4.0) and not w.sperre.exists() and w.zustand["frage"] is None, (berichtigt, w.journal)
        Boerse.lage = "tief"; w.am("2027-01-14 10:00", 2)
        assert w.broker == (3.0 if berichtigt else 4.0) and not w.lose, (berichtigt, w.broker)
    print("OK 63: eigene Stuecke im selben ETF -> bei fehlenden Stuecken fragt der Bot, statt zu buchen")


def test_64_order_verschwunden():
    """Trading 212 hat die Order angenommen, zeigt sie aber nirgends. Am selben Tag wird nichts neu gesendet und nichts geraten."""
    for was, soll in (("wartet", 0.0), ("teil", 0.83)):
        w = Welt(); w.b.plan = [was]; w.tick()
        w.b.offen, w.b.historie = [], []
        w.tick(120)
        assert w.b.nr == 1 and not w.lose and w.zustand["absicht"] and meldung("zeigt sie aber nirgends"), (was, w.b.nr)
        w.am("2027-01-13 10:00")
        if soll:                                              # 0,83 von 1,66: Das koennte auch ein Mensch gewesen sein, also erst noch ein paar Blicke
            w.tick(3); assert w.journal == 0.0 and w.zustand["absicht"] and w.b.nr == 1, "zu frueh gebucht"
            w.tick()
        assert w.b.nr == 1 and w.journal == soll, "der Bestand zeigt eine Teilausfuehrung: genau die wird gebucht"
        w.tick(2)
        assert w.b.nr == 2 and w.orders == ([0.83, 0.83] if soll else [1.66]) and w.zustand.get("verworfen") == (None if soll else ["1"]), w.orders
        w.gleich()
    # Taucht sie doch noch auf, gilt die Historie.
    w = Welt(); w.b.plan = ["teil"]; w.tick(); weg, w.b.historie = w.b.historie, []; w.tick(30)
    assert not w.lose
    w.b.historie = weg; w.tick(2)
    w.gleich(); assert w.journal == 0.83 and w.b.nr == 1
    print("OK 64: angenommene Order nirgends zu finden -> warten, am naechsten Tag entscheidet der Bestand")


def test_65_lange_wartende_order():
    """Die Order wartet eine halbe Stunde und wird dann ausgefuehrt. Depot und Historie zeigen das erst spaeter. Kein zweiter Kauf."""
    w = Welt(); w.b.plan = ["wartet"]; w.tick(30)
    w.b.offen = []; w.tick(5)                                 # nicht mehr offen, aber auch noch nirgends sonst zu sehen
    assert w.b.nr == 1 and not w.lose
    w.b._fuelle("1", TK, 1.66); w.tick(2)
    w.gleich(); assert w.b.nr == 1 and w.orders == [1.66]
    print("OK 65: lange wartende Order -> gerechnet wird ab dem letzten Lebenszeichen")


def test_66_meldung_bei_stillstand():
    w = halten("tief"); w.b.meta = {}; w.tick(3)
    assert w.orders == [5.0] and not MELDUNGEN
    w.am("2027-01-13 17:01", 3)
    assert [x for x, _ in MELDUNGEN] == ["Trading212-Bot: ETF-Modus: heute nicht gehandelt"] and meldung("Instrumentenliste"), MELDUNGEN
    for tag in ("2027-01-14", "2027-01-15"):                  # jeden Tag eine, solange es klemmt
        MELDUNGEN.clear(); w.am(f"{tag} 10:00", 2); w.am(f"{tag} 17:01", 2)
        assert len(MELDUNGEN) == 1, MELDUNGEN
    MELDUNGEN.clear(); w.am("2027-01-16 17:30", 2)
    assert not MELDUNGEN, "am Wochenende nicht"
    w = halten("tief"); w.tick(3); MELDUNGEN.clear(); w.am("2027-01-13 17:01", 2)
    assert not MELDUNGEN, "gehandelt: keine Meldung"
    w = Welt(); w.e._pause_event.set(); w.tick(3); w.am("2027-01-12 17:01", 2)
    assert not MELDUNGEN, "nur der Kauf ruht wegen der Pause: keine Meldung"
    w = Welt(); w.am("2027-01-12 17:01", 2)
    assert not MELDUNGEN, "der Bot lief heute gar nicht im Handelsfenster"
    print("OK 66: ein Tag mit Hindernis endet mit einer Meldung, ein normaler nicht")


def test_67_anderer_modus_bucht_weiter():
    for was in ("hand", "kauf"):
        w = halten() if was == "hand" else Welt()
        if was == "kauf":
            w.b.plan = ["wartet"]; w.tick(2)
        w.s["strategy_mode"] = "swing"
        if was == "hand":
            w.b.mensch(TK, -5.0); w.tick(4)
            assert not w.lose and meldung("von Hand verkauft") and not w.sperre.exists(), "im anderen Modus wird deswegen nichts gesperrt"
        else:
            w.b.ausfuehren(); w.tick(2)
            w.gleich(); assert w.journal == 1.66
        n = w.b.nr; w.tick(5)
        assert w.b.nr == n, "gesendet wird nichts"
    w = halten(); w.s["strategy_mode"] = "swing"              # ein Fehler dort darf den Swing-Modus nicht aufhalten
    w.e._etf.nebenbei = lambda *a: 1 / 0
    gelaufen = []; w.e._tick_swing = lambda *a, **k: gelaufen.append(1)
    w.tick(2); assert len(gelaufen) == 2
    print("OK 67: in einem anderen Modus werden offene ETF-Orders und Verkaeufe von Hand trotzdem gebucht")


def test_68_kurs_und_geld():
    def ohne_yahoo(symbol, *a, **k):
        if symbol == ETF:
            raise MarketDataError("Yahoo liefert nichts")
        return fake_candles(symbol, *a, **k)
    be.fetch_candles = ohne_yahoo
    try:
        w = Welt(); w.tick(3)
        assert not w.orders, "ohne Kurs kein erster Kauf"
        be.fetch_candles = fake_candles; w = halten("tief"); be.fetch_candles = ohne_yahoo; w.tick(2)
        assert w.orders == [5.0, -5.0], "liegt der ETF im Depot, reicht der Kurs von Trading 212"
    finally:
        be.fetch_candles = fake_candles
    # Der Kurs ist seit dem letzten Stand von Yahoo gestiegen: Nach einer Ablehnung bleibt je Versuch 1 % mehr Geld uebrig.
    w = Welt(etf_einsatz_pct=100.0); Boerse.lage = "hoch"; w.b.aufschlag = 1.015; w.tick(4)
    assert w.b.nr == 2 and w.orders == [9.8] and w.b.bar >= 0, (w.b.nr, w.orders)
    print("OK 68: Kurs von Trading 212 reicht, wenn Yahoo ausfaellt, und nach einer Ablehnung wird weniger gekauft")


def test_69_ticker_gewechselt_und_unvollstaendige_absicht():
    w = halten(); w.s["etf_ticker"] = {ETF: "NEU_EQ"}; w.b.meta["NEU_EQ"] = {"ticker": "NEU_EQ", "isin": "IE00B53SZB19", "currencyCode": "EUR"}
    w.tick(2)
    assert meldung("SXRVd_EQ ohne Verwaltung") and w.journal >= 5.0
    for feld in ("vorher", "zeit", "art", "order_id"):
        w = Welt(); w.b.plan = ["wartet"]; w.tick()
        st = w.zustand; st["absicht"].pop(feld)
        (w.ordner / "etf_modus.json").write_text(json.dumps(st), encoding="utf-8")
        w.neustart(); w.tick(3)
        assert w.b.nr == 1 and w.sperre.exists() and meldung("unlesbar") and w.zustand["absicht"] is None, feld
        fehler = w.e.kill()["errors"]
        assert len(fehler) == 1 and "wartete noch ein Kauf über 1.66 Stück, von dem der Bot nichts wusste" in fehler[0], (feld, fehler)
    print("OK 69: Ticker gewechselt -> Meldung. Halbe Absicht in der Datei -> gesperrt, der Kill-Switch laeuft trotzdem")


def test_70_erinnerung_nennt_die_menge():
    """Der Bot haelt schon Stuecke, ein Nachkauf ist unklar und zur Haelfte da: Die Erinnerung muss die Stuecke nennen."""
    w = halten("hoch"); w.b.pos[TK] = (7.0, 100.0)
    w.e._kaufsperre_setzen(TK, "Test"); w.e._order_unklar_erinnert = 1.0; MELDUNGEN.clear()
    assert w.e._order_unklar_sperre(w.s, w.b.get_portfolio()) and meldung("liegen 2 Stück OHNE Eintrag"), MELDUNGEN
    w.eigene(2.0); w.e._order_unklar_erinnert = 1.0; MELDUNGEN.clear()
    assert w.e._order_unklar_sperre(w.s, w.b.get_portfolio()) and meldung("keine unbekannte Position"), MELDUNGEN
    print("OK 70: Erinnerung vergleicht Stueckzahlen, nicht nur, ob der Titel im Journal steht")


def test_71_echtes_geld_nur_mit_freigabe():
    """Am echten Konto handelt der Modus nur, wenn etf_echtgeld wirklich auf true steht. Klaeren und Kill-Switch laufen immer."""
    uebung = be.env_settings
    echt = types.SimpleNamespace(is_live=True, twelvedata_api_key="")
    try:
        for wert in (False, None, 1, "true", "ja"):
            be.env_settings = uebung; w = halten("tief"); w.s["etf_echtgeld"] = wert
            be.env_settings = echt; w.tick(5)
            assert w.orders == [5.0] and sum("kein Handel mit echtem Geld" in x for x, _ in MELDUNGEN) == 1, (wert, w.orders, MELDUNGEN)
        assert w.e.kill() == {"closed_positions": [TK], "errors": []} and w.broker == 0, "der Kill-Switch fragt nicht nach der Freigabe"
        be.env_settings = uebung; w = Welt(); w.b.plan = ["wartet"]; w.tick(2)
        be.env_settings = echt; w.b.ausfuehren(); w.tick(3)
        w.gleich(); assert w.journal == 1.66, "eine schon gesendete Order wird trotzdem gebucht"
        w = Welt(etf_echtgeld=True); w.tick(2)
        assert w.orders == [1.66]
    finally:
        be.env_settings = uebung
    print("OK 71: echtes Geld -> gehandelt wird nur mit etf_echtgeld = true")


def test_72_letzter_schluss_null():
    def null(symbol, timeframe, *a, **k):
        df = fake_candles(symbol, timeframe, *a, **k)
        return df * 0.0 if symbol == ETF and timeframe == "1d" else df
    be.fetch_candles = null
    try:
        w = Welt(); w.tick(3); w.am("2027-01-12 17:01")
        assert not w.orders and meldung("heute nicht gehandelt") and meldung("unplausibel"), (w.orders, MELDUNGEN)
    finally:
        be.fetch_candles = fake_candles
    print("OK 72: letzter Schluss 0 -> kein Handel, kein Absturz")


def test_73_frage_mit_neuen_zahlen():
    """Aendert sich der Bestand, nachdem der Bot gefragt hat, fragt er mit den neuen Zahlen noch einmal. Eine unlesbare Sperrdatei ist
    keine Antwort, eine geloeschte schon."""
    w = halten(); w.b.hand_sichtbar = False
    grund = lambda: json.loads(w.sperre.read_text(encoding="utf-8"))["grund"]
    w.b.mensch(TK, -2.0); w.tick(12)
    assert "im Depot liegen 3" in grund() and meldung("im Depot liegen 3")
    w.b.mensch(TK, -1.0); MELDUNGEN.clear(); w.tick(12)
    assert "im Depot liegen 2" in grund() and len(MELDUNGEN) == 1 and meldung("im Depot liegen 2"), (grund(), MELDUNGEN)
    w.sperre.write_text("kaputt", encoding="utf-8"); w.tick(5)
    assert w.journal == 5.0, "eine unlesbare Datei gilt nicht als Freigabe"
    w.sperre.unlink(); w.tick(3)
    assert w.journal == 2.0 and w.zustand["frage"] is None
    # Stimmt der Bestand wieder, zieht der Bot die Frage zurueck.
    w = halten(); w.b.hand_sichtbar = False; w.b.mensch(TK, -2.0); w.tick(12)
    assert w.sperre.exists()
    w.b.mensch(TK, 2.0); w.tick(2)
    assert not w.sperre.exists() and w.journal == 5.0 and w.zustand["frage"] is None
    print("OK 73: neue Zahlen -> neue Frage. Unlesbare Sperre ist keine Freigabe")


def abgestuerzt(plan, **k):
    """Eine Welt, in der der Bot beim ersten Kauf (1,66 Stueck) abgestuerzt ist und neu gestartet wurde."""
    w = Welt(**k); w.b.plan = [plan]
    try:
        w.tick()
        raise AssertionError("kein Absturz")
    except Absturz:
        pass
    w.neustart()
    return w


def test_74_mensch_kauft_waehrend_die_order_unklar_ist():
    """Absturz vor dem Senden, dann kauft ein Mensch denselben ETF in der App. Der Bot darf dessen Stuecke nicht fuer seine halten."""
    w = abgestuerzt("absturz_davor"); w.b.mensch(TK, 3.0); w.tick(20)
    assert w.journal == 0 and w.b.nr == 0 and w.zustand["absicht"], "am selben Tag bleibt offen, wessen Stuecke das sind"
    w.am("2027-01-13 10:00", 5)
    assert w.journal == 0 and w.b.nr == 0 and w.sperre.exists() and meldung("unbekannte Stücke"), (w.journal, w.orders, MELDUNGEN)
    w.eigene(3.0); w.tick(3)
    assert w.journal == 1.16 and w.broker == 4.16 and not w.sperre.exists(), "bestaetigt: Er kauft nur seinen Anteil, die 3 bleiben aussen vor"
    # Halb ausgefuehrt, die Order ist nirgends zu finden, dazu kauft ein Mensch: Gebucht wird nur, was nicht von ihm ist.
    w = Welt(); w.b.plan = ["teil"]; w.tick()
    w.b.historie = []; w.b.mensch(TK, 3.0); w.tick(20); w.am("2027-01-13 10:00", 8)
    assert w.journal == 0.83 and w.b.nr == 1 and w.sperre.exists(), (w.journal, w.broker)
    print("OK 74: Kauf eines Menschen waehrend einer ungeklaerten Order wird nicht dem Bot zugeschrieben")


def test_75_abgerundet_neu_gesendet():
    """Der Broker erlaubt ploetzlich weniger Nachkommastellen, der Client sendet abgerundet neu, dann stuerzt der Bot ab. In der Absicht
    steht noch die alte Menge. Die Order muss trotzdem als seine erkannt werden."""
    w = Welt(); w.b.erlaubt = 1; w.b.plan = ["absturz"]
    try:
        w.tick()
    except Absturz:
        pass
    w.neustart()
    assert w.zustand["absicht"]["stueck"] == 1.66 and w.broker == 1.6
    w.tick(20)
    w.gleich(); assert w.b.nr == 1 and w.journal == 1.6 and not w.sperre.exists(), (w.b.nr, w.journal, MELDUNGEN)
    print("OK 75: abgerundet neu gesendet, dann Absturz -> richtig gebucht, kein zweiter Kauf")


def test_76_erst_oft_genug_nachsehen():
    """Der Bot war bis zum naechsten Tag aus. Beim ersten Blick nach dem Start zeigt das Depot die Ausfuehrung noch nicht. Ein Blick reicht nicht."""
    for doch_da in (True, False):
        w = abgestuerzt("absturz_davor"); w.am("2027-01-13 10:00", 3)
        assert w.b.nr == 0 and w.zustand["absicht"], "nach drei Blicken wird noch gewartet"
        if doch_da:
            w.b._fuelle("77", TK, 1.66)
        w.tick(5)
        w.gleich(); assert w.orders == [1.66] and w.b.nr == (0 if doch_da else 1), "nirgends zu finden: Dann war es wirklich nichts, und er kauft"
    print("OK 76: nach einem Neustart entscheidet nicht der erste Blick ins Depot")


def test_77_nie_vor_neun_uhr():
    w = Welt(etf_handel_von="07:00")
    for zeit in ("07:30", "08:59"):
        w.am(f"2027-01-12 {zeit}")
    assert not w.orders
    w.am("2027-01-12 09:00")
    assert len(w.orders) == 1
    print("OK 77: etf_handel_von zu frueh eingestellt -> trotzdem keine Order vor Xetra-Beginn")


def test_78_anzeige_nennt_den_grund():
    """Kaeufe ruhen: In der Anzeige steht, warum. Sonst sucht der Mensch in den Protokollen."""
    grund = lambda w: w.e.state.last_signals[TK]["reason"]
    w = Welt(); w.e._pause_event.set(); w.tick(2)
    assert "Käufe ruhen (Pause)" in grund(w), grund(w)
    w = Welt(); w.b.pos["AAPL_US_EQ"] = (3.0, 100.0); w.e.watchlist_getter = lambda: [{"t212_ticker": "AAPL_US_EQ", "yf_symbol": "AAPL", "market": "US"}]
    w.tick(4)
    assert not w.orders and "Käufe ruhen" in grund(w) and "3 Stück AAPL_US_EQ" in grund(w), grund(w)
    print("OK 78: ruhen die Kaeufe, nennt die Anzeige den Grund")


def test_79_erster_kauf_nur_zu_einem_glaubhaften_kurs():
    """Haelt der Bot noch nichts, folgt die Stueckzahl aus dem Kurs von Yahoo. Vorher reichte es, wenn er hoechstens 15 % neben dem letzten
    Schluss lag, egal von wann der war: Ein falscher Kurs machte den Kauf um so viel zu gross oder zu klein."""
    faelle = {"alter Schluss": dict(etf_stand=date(2027, 1, 8)), "8 % ueber dem Schluss": dict(kurs=108.0, schluss=100.0),
              "8 % darunter": dict(kurs=92.0, schluss=100.0), "Ausreisser nach unten": dict(kerzen=[100.0, 100.1, 99.9, 100.0, 97.0]),
              "Ausreisser nach oben": dict(kerzen=[100.0, 100.1, 99.9, 100.0, 103.0]), "nicht lesbar": dict(kerzen=[100.0, float("nan")])}
    for name, stoerung in faelle.items():
        w = Welt()
        for feld, wert in stoerung.items():
            setattr(Boerse, feld, wert)
        w.tick(3)
        assert not w.orders and not w.zustand.get("absicht") and not w.zustand.get("erledigt"), (name, w.orders)
        Boerse.zurueck(); w.tick()
        assert w.orders == [1.66], (name, "ist der Kurs wieder glaubhaft, kauft er gleich", w.orders)
    for name, gut in {"5 % ueber dem Schluss": dict(kurs=105.0, schluss=100.0), "Bewegung in den letzten Kerzen": dict(kerzen=[99.0, 99.5, 100.0, 100.5, 101.0]),
                      "erst zwei Kerzen": dict(kerzen=[100.0, 100.5])}.items():
        w = Welt()
        for feld, wert in gut.items():
            setattr(Boerse, feld, wert)
        w.tick()
        assert len(w.orders) == 1, name
    w = Welt(); w.tick()                                      # er haelt etwas: Es gilt der Kurs des Brokers, zu dem wird auch gehandelt
    Boerse.lage, Boerse.kurs, Boerse.schluss, Boerse.etf_stand = "hoch", 110.0, 100.0, date(2027, 1, 8); w.am("2027-01-13 10:00")
    assert len(w.orders) == 2 and w.orders[1] > 2, w.orders
    w = Welt(); w.am("2027-01-04 10:00")                       # nach Neujahr ist der letzte Schluss vom 30.12.
    assert w.orders == [1.66], w.orders
    print("OK 79: erster Kauf nur mit frischem Schluss, hoechstens 7 % daneben, ohne Ausreisser")


def test_80_isin_fehlt():
    """Nennt Trading 212 keine ISIN, laesst sich nicht pruefen, ob der Ticker der gemeinte ETF ist: nichts Neues kaufen. Haelt der Bot
    ihn schon, war er es ja: Dann handelt er weiter, vor allem verkaufen muss gehen."""
    w = Welt(); w.b.meta[TK].pop("isin"); w.tick(3)
    assert not w.orders and meldung("nicht prüfbar") and len([t for t, _ in MELDUNGEN if "nicht prüfbar" in t]) == 1, (w.orders, MELDUNGEN)
    w.b.meta[TK]["isin"] = "IE00B53SZB19"; w.tick()
    assert w.orders == [1.66]
    w.b.meta[TK].pop("isin"); Boerse.lage = "tief"; w.neustart(); w.am("2027-01-13 10:00", 2)
    assert w.orders == [1.66, -1.66] and w.broker == 0, w.orders
    print("OK 80: ISIN fehlt -> kein erster Kauf, ein gehaltener ETF wird weiter gehandelt")


def verstecken(w):
    """Ab jetzt zeigt Trading 212 weder im Depot noch in der Historie etwas Neues. Rueckgabe: Funktion, die alles wieder zeigt."""
    depot, historie = w.b.get_portfolio(), list(w.b.historie)
    w.b.get_portfolio = lambda: list(depot)
    w.b.get_order_history = lambda limit=20, cursor=None: {"items": historie[::-1][:limit]}

    def zeigen():
        del w.b.get_portfolio, w.b.get_order_history
    return zeigen


def test_81_ausfuehrung_erst_spaet_zu_sehen():
    """Trading 212 zeigt eine Ausfuehrung lange weder im Depot noch in der Historie. Der Bot hielt sie nach zehn Minuten fuer nie angekommen und
    sendete dieselbe Order noch einmal (Replay, Fehler E8)."""
    def kauf():
        return Welt()

    def verkauf():                                            # ein Mensch hat vier eigene: Ein zweiter Verkauf traefe die
        w = halten("mitte"); w.b.pos[TK] = (9.0, 100.0); w.eigene(4.0)
        return w
    for name, bau, wie, soll in (("Kauf, Absturz beim Senden", kauf, "absturz", [1.66]), ("Verkauf, Absturz beim Senden", verkauf, "absturz", [5.0, -3.33]),
                                 ("Verkauf, Antwort fehlt", verkauf, "unklar_da", [5.0, -3.33]), ("Kauf, Antwort fehlt", kauf, "unklar_da", [1.66])):
        w = bau(); zeigen = verstecken(w); w.b.plan = [wie]
        try:
            w.tick()
        except Absturz:
            w.neustart()
        w.tick(45)
        assert w.orders == soll, (name, w.orders)
        zeigen(); w.tick(3)
        assert w.orders == soll and abs(w.journal - sum(soll)) < 1e-6 and w.zustand["erledigt"] and not w.sperre.exists(), (name, w.orders, w.journal)
    # Eine Order wartet ueber Nacht und wird morgens ausgefuehrt. Gezaehlt wird ab dem letzten Lebenszeichen, nicht ab dem Senden.
    w = Welt(); w.b.plan = ["wartet"]; w.am("2027-01-12 16:50", 9); w.am("2027-01-13 08:57", 3)
    assert w.zustand["absicht"] and not w.orders
    zeigen = verstecken(w); w.b.ausfuehren(); w.tick(45)
    assert w.b.nr == 1 and not w.lose, (w.orders, w.journal)
    zeigen(); w.tick(3)
    w.gleich(); assert w.orders == [1.66] and w.b.nr == 1
    # Kill-Switch nach Boersenschluss, danach ist der Rechner aus: Ausgefuehrt wird erst am naechsten Handelstag, am 15.01. ist Freitag.
    w = halten(); w.b.pos[TK] = (9.0, 100.0); w.eigene(4.0); w.b.plan = ["wartet"]; Uhr.stelle("2027-01-15 20:00")
    assert "schon unterwegs" in w.e.kill()["errors"][0]
    Uhr.stelle("2027-01-18 09:01"); zeigen = verstecken(w); w.b.ausfuehren(); w.neustart(); w.tick(45)
    assert w.orders == [5.0, -5.0] and w.journal == 5.0, (w.orders, w.journal)
    zeigen(); w.tick(2)
    assert w.orders[:2] == [5.0, -5.0] and all(q > 0 for q in w.orders[2:]), w.orders
    # Der Kill-Switch wartet nicht bis morgen: Einen Verkauf, den Trading 212 nie bestaetigt hat, sendet er nach zehn Minuten neu.
    w = halten("tief"); w.b.plan = ["unklar_weg"]; w.tick(20)
    assert w.orders == [5.0] and w.zustand["absicht"]
    assert w.e.kill() == {"closed_positions": [TK], "errors": []} and w.orders == [5.0, -5.0] and w.broker == 0, w.orders
    print("OK 81: Ausfuehrung lange nicht zu sehen -> am selben Tag geht dieselbe Order nie ein zweites Mal raus")


def test_82_tageskerze_von_gestern_fehlt():
    """Yahoo traegt die Tageskerze des ETF manchmal erst Tage spaeter nach (18., 21. und 28.12.2026). Die 5-Minuten-Kerzen des Tages gibt es
    dann schon, und deren letzter Kurs reicht zum Pruefen (Replay, Fehler E7)."""
    freitag = date(2027, 1, 8)                                # die Kerze vom Montag fehlt, heute ist Dienstag
    for name, stand, soll in (("Kurs passt", dict(gestern_5m=99.0, schluss=98.0), 1),
                              ("heute 8 % ueber gestern", dict(gestern_5m=92.0, schluss=95.0), 0),
                              ("gestern passt nicht zum Tag davor", dict(gestern_5m=100.0, schluss=80.0), 0),
                              ("gestern gibt es auch in den 5-Minuten-Kerzen nicht", dict(schluss=100.0), 0)):
        w = Welt(); Boerse.etf_stand = freitag
        for feld, wert in stand.items():
            setattr(Boerse, feld, wert)
        w.tick(2)
        assert len(w.orders) == soll, (name, w.orders)
    w = Welt(); Boerse.etf_stand, Boerse.gestern_5m, Boerse.kerzen = freitag, 97.0, [100.0, 100.1]; w.tick()
    assert len(w.orders) == 1, "Kerzen von gestern zaehlen nicht zur Mitte der letzten fuenf: Ueber Nacht darf der Kurs springen"
    # Nichts zu halten und nichts da: Dafuer braucht der Bot keinen Kurs. Vorher meldete er am Abend „heute nicht gehandelt“.
    w = Welt(); Boerse.lage, Boerse.etf_stand = "tief", freitag; w.tick(2)
    assert w.zustand["erledigt"] and not w.orders and "Ziel 0%" in w.e.state.last_signals[TK]["reason"], w.e.state.last_signals
    w.am("2027-01-12 17:05", 2)
    assert not MELDUNGEN, MELDUNGEN
    print("OK 82: Tageskerze von gestern fehlt -> der letzte 5-Minuten-Kurs von gestern reicht zum Pruefen")


def test_83_depot_kommt_leer_an_neben_eigenen_stuecken():
    """Der Mensch hat vier eigene Stuecke eingetragen und kauft spaeter noch eins. Der Bot sperrt. Kam das Depot danach ein einziges Mal leer an, hob
    er die Sperre auf und kaufte neben Stuecken, die niemand erklaert hat (Replay, Fehler E9)."""
    w = Welt(bar=2000.0); w.b.mensch(TK, 4.0); w.eigene(4.0); w.b.mensch(TK, 1.0); w.tick(3)
    assert w.orders == [4.0, 1.0] and w.sperre.exists() and meldung("unbekannte Stücke")
    w.b.stoerung = True; w.tick(); w.b.stoerung = False
    assert w.sperre.exists(), "ein leeres Depot belegt nichts"
    w.tick(3)
    assert w.orders == [4.0, 1.0] and w.sperre.exists()
    w.eigene(5.0); w.tick(2)                                  # er bestaetigt es: weiter geht es, gleich
    assert w.orders == [4.0, 1.0, 2.5] and not w.sperre.exists(), w.orders
    # Er verkauft das fuenfte wieder: Die Zahl in der Datei stimmt dann von selbst, nach fuenf Durchlaeufen kauft der Bot.
    w = Welt(bar=2000.0); w.b.mensch(TK, 4.0); w.eigene(4.0); w.b.mensch(TK, 1.0); w.tick(3); w.b.mensch(TK, -1.0); w.tick(4)
    assert w.sperre.exists() and len(w.orders) == 3
    w.tick(3)
    assert not w.sperre.exists() and len(w.orders) == 4, w.orders
    print("OK 83: eigene Stuecke eingetragen, spaeter mehr gekauft -> ein leeres Depot hebt die Sperre nicht auf")


def test_84_kauf_zu_einem_anderen_kurs():
    """Der Kurs von Yahoo war falsch, aber nicht so sehr, dass es auffaellt. Aus ihm folgt die Stueckzahl. Der Kurs der Ausfuehrung zeigt es:
    Dann sagt der Bot Bescheid (Replay, Rest von E1)."""
    for aufschlag, soll in ((1.05, True), (0.95, True), (1.015, False), (1.0, False)):
        w = Welt(); w.b.aufschlag = aufschlag; w.tick(2)
        assert len(w.orders) == 1 and meldung("anderem Kurs") == soll, (aufschlag, MELDUNGEN)
    print("OK 84: Ausfuehrung mehr als 2 % neben dem Kurs von Yahoo -> Meldung")


def test_85_halten_nur_im_uebungskonto():
    """Die Uebungstaktik „Halten“ will immer den vollen Einsatz. So handelt der Bot im Uebungslauf auch, wenn der Nasdaq unter allen
    drei Durchschnitten liegt. Am echten Konto verweigert er sie, auch mit Freigabe fuer echtes Geld."""
    from sim import zielgewichte as papier
    assert [k for k, t in TAKTIKEN.items() if getattr(t, "nur_uebung", False)] == ["halten_nasdaq"], "die echten Taktiken bleiben erlaubt"
    for feld in ("key", "titel", "signale", "etfs", "historie", "schwelle"):
        assert getattr(Halten(), feld) == getattr(papier.Halten(), feld), feld
    assert Halten().ziel({NDX: pd.Series([5.0])}) == papier.Halten().ziel({NDX: pd.Series([5.0])}) == ({ETF: 1.0}, "immer investiert")

    def einsatz(w, prozent, wann):
        w.s["etf_einsatz_pct"] = prozent; w.am(wann, 3); w.gleich()
    w = Welt(etf_taktik="halten_nasdaq"); Boerse.lage = "tief"; w.tick(3)
    assert w.orders == [5.0], w.orders                       # 1000 € x 50 %, obwohl H1 hier 0 % will
    einsatz(w, 10.0, "2027-01-13 10:00"); einsatz(w, 50.0, "2027-01-14 10:00")
    assert w.orders == [5.0, -4.0, 4.0], w.orders
    w.s["etf_taktik"] = "h1_bremse"; w.am("2027-01-15 10:00", 3)
    assert w.orders == [5.0, -4.0, 4.0, -5.0] and w.broker == 0, "zurueck bei der echten Taktik geht er aus dem Markt"
    Boerse.datenstand = date(2027, 1, 14); w.s["etf_taktik"] = "halten_nasdaq"; w.am("2027-01-18 10:00", 3)
    assert len(w.orders) == 4, "auch hier gilt: ohne aktuelle Kurse kein Handel"

    uebung = be.env_settings
    try:
        w = Welt(etf_taktik="halten_nasdaq", etf_echtgeld=True); w.tick(3)
        assert w.orders == [5.0]
        be.env_settings = types.SimpleNamespace(is_live=True, twelvedata_api_key="")
        einsatz(w, 10.0, "2027-01-13 10:00")
        assert w.orders == [5.0] and meldung("Einstellung falsch") and meldung("nur für das Übungskonto"), (w.orders, MELDUNGEN)
        w.s["etf_taktik"] = "h1_nasdaq"; w.am("2027-01-14 10:00", 3)
        assert len(w.orders) == 2, "mit einer echten Taktik geht es weiter"
        w.s["etf_taktik"] = "halten_nasdaq"
        assert w.e.kill()["closed_positions"] == [TK] and w.broker == 0, "der Kill-Switch fragt nicht nach der Taktik"
    finally:
        be.env_settings = uebung
    print("OK 85: „Halten“ handelt im Uebungskonto in jeder Marktlage, am echten Konto nie")


def test_53_order_nur_mit_sperre():
    """Senden und Klaeren geschieht immer unter der gemeinsamen Order-Sperre. Sonst koennte der Kill-Switch dazwischenkommen."""
    w = Welt(); gesperrt = {"place_market_order": [], "get_open_orders": []}
    for name, liste in gesperrt.items():
        echt = getattr(w.b, name)
        setattr(w.b, name, lambda *a, echt=echt, liste=liste: (liste.append(w.e._order_lock._is_owned()), echt(*a))[1])
    w.b.plan = ["wartet"]; w.tick(5)
    assert all(liste and all(liste) for liste in gesperrt.values()), gesperrt
    assert not w.e._order_lock._is_owned(), "und danach wieder frei"
    print("OK 53: Orders gehen nur unter der gemeinsamen Sperre raus")


if __name__ == "__main__":
    for name, test in sorted((n, t) for n, t in globals().items() if n.startswith("test_")):
        test()
    print("ALLE TESTS BESTANDEN")
