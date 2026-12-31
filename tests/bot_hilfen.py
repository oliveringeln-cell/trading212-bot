"""Gemeinsame Hilfen fuer tests/test_bot_*.py (selbst kein Test).

  UHR      Simulierte Zeit. Der Bot wartet nicht wirklich: sleep() stellt nur die Uhr vor. Dadurch sind die Tests schnell
           und haengen nicht davon ab, an welchem Wochentag sie laufen.
  Broker   Spielt Trading 212 auf HTTP-Ebene nach (Adressen und Feldnamen wie in der API-Doku). Davor sitzt der ECHTE
           Trading212Client. Geprueft wird also, was wirklich beim Broker ankaeme.
  Kurse    Spielt Yahoo (Tages- und 5-Minuten-Kerzen, Quartalszahlen) und Twelve Data (Echtzeitkurs) nach.
  bot()    Engine mit frischem Journal in einem Temp-Ordner.

Kein Netz, kein Konto, keine Werte aus .env.
"""
import json
import logging
import pathlib
import sqlite3
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import httpx
import pandas as pd

import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import app.bot_engine as be
import app.broker_stop as bs
import app.journal as jo
import app.risk_manager as rm
import app.trading212_client as tc
from app.config import DEFAULT_SETTINGS
from app.indicators import add_swing_indicators
from app.state import BotState
from app.strategy.swing_pullback import SwingPullbackStrategy

logging.disable(logging.CRITICAL)                         # die Tests loesen viele Fehler absichtlich aus
_TEMP = tempfile.TemporaryDirectory(prefix="bot-test-", ignore_cleanup_errors=True)     # verschwindet am Ende von selbst


def neuer_ordner() -> pathlib.Path:
    return pathlib.Path(tempfile.mkdtemp(dir=_TEMP.name))


NEW_YORK, BERLIN = ZoneInfo("America/New_York"), ZoneInfo("Europe/Berlin")


# ================================================================ Uhr
class Uhr:
    """Ersatz fuer das Modul time und fuer datetime.now() / date.today() im Bot."""

    def stelle(self, wann: str, zone=NEW_YORK) -> None:
        self.jetzt = datetime.fromisoformat(wann).replace(tzinfo=zone).timestamp()

    def vor(self, **dauer) -> None:                       # z. B. UHR.vor(minutes=5)
        self.jetzt += timedelta(**dauer).total_seconds()

    def wann(self, zone=timezone.utc) -> datetime:
        return datetime.fromtimestamp(self.jetzt, zone)

    # -- wie das Modul time --
    def time(self) -> float:
        return self.jetzt

    def monotonic(self) -> float:
        return self.jetzt - 1_700_000_000.0

    def sleep(self, sekunden: float) -> None:
        assert sekunden >= 0, f"negative Wartezeit {sekunden}"
        self.jetzt += sekunden


UHR = Uhr()


class _Datetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime.fromtimestamp(UHR.jetzt, tz)


class _Date(date):
    @classmethod
    def today(cls):
        return UHR.wann(BERLIN).date()


be.time = bs.time = tc.time = UHR
be.datetime = jo.datetime = rm.datetime = _Datetime
rm.date = _Date
be.pd = SimpleNamespace(DataFrame=pd.DataFrame, Timestamp=SimpleNamespace(
    now=lambda tz=None: pd.Timestamp(UHR.jetzt, unit="s", tz="UTC").tz_convert(tz or BERLIN) if tz
    else pd.Timestamp(UHR.wann(BERLIN).replace(tzinfo=None))))
be.env_settings = SimpleNamespace(twelvedata_api_key="")


def _schnelle_datenbank(pfad):
    """Echte SQLite-Datei, nur ohne Warten auf die Festplatte (sonst dauert jede Engine 0,2 Sekunden laenger)."""
    conn = sqlite3.connect(pfad)
    conn.execute("PRAGMA synchronous=OFF")
    conn.execute("PRAGMA journal_mode=MEMORY")
    return conn


jo.sqlite3 = SimpleNamespace(connect=_schnelle_datenbank, Row=sqlite3.Row)

MELDUNGEN: list = []                                      # was der Mensch zu sehen bekaeme: (Titel, Text)
be.notify = lambda titel, text="", **k: MELDUNGEN.append((titel, text))


def gemeldet(teil: str) -> int:
    """Wie viele Meldungen enthalten diesen Text?"""
    return sum(teil in titel or teil in text for titel, text in MELDUNGEN)


# ================================================================ Einstellungen
# So faehrt der Bot (Stand Dezember 2026). Bewusst hier festgeschrieben: Aendert jemand settings.json, bleiben die
# Tests gueltig. Sie pruefen, ob der Bot sich an seine Einstellungen haelt, nicht welche gerade gelten.
S = {**DEFAULT_SETTINGS, "strategy_mode": "swing", "swing_allowed_markets": ["US"], "swing_max_open_positions": 1,
     "swing_risk_per_trade_pct": 0.75, "swing_max_position_pct": 40.0, "swing_broker_stop_enabled": True,
     "swing_max_chase_atr": 1.0, "equity_kill_pct": 10.0, "daily_drawdown_limit_pct": 3.0,
     "swing_min_adr_pct_by_market": {"US": 3.0}, "entry_order_type": "limit", "entry_fill_timeout_seconds": 20,
     "desktop_notifications_enabled": False}


# ================================================================ Broker
class Broker:
    """Trading 212 zum Testen: Konto in Euro, jede Aktie mit eigener Waehrung, Schrittweite und Kurs.

    Verhaelt sich in den Punkten echt, an denen Geld haengt:
    - Aktien, fuer die eine Stop-Order offen ist, sind reserviert. Ein zweiter Verkauf wird abgelehnt.
    - Nach dem Storno sind sie erst `freigabe_s` Sekunden spaeter wieder frei.
    - Eine Limit-Order wird nur ausgefuehrt, wenn der Kurs nicht ueber dem Limit liegt.
    """

    def __init__(self, geld: float = 1000.0, usd: float = 0.8):
        self.geld = geld                     # freies Geld in EUR
        self.usd = usd                       # 1 USD in EUR
        self.titel: dict = {}                # Ticker -> Waehrung, Schrittweite, Kurs
        self.depot: dict = {}                # Ticker -> [Menge, Einstandskurs]
        self.orders: list = []               # alle Orders, die je angekommen sind
        self.gesendet: list = []             # jede Order-Anfrage: (Art, Nachricht), auch abgelehnte
        self.anfragen: list = []             # (Zeit, Methode, Pfad, Parameter)
        self.stoerungen: list = []
        self.gesperrt: dict = {}             # Ticker -> [(bis wann, Menge)] nach einem Storno
        self.freigabe_s = 2.0
        self.limit_nach_s = 0.0              # so lange braucht eine Limit-Order bis zur Ausfuehrung
        self.limit_anteil = 1.0              # so viel davon wird ausgefuehrt
        self.rutsch = 0.0                    # Verkauf so viel schlechter als der Kurs (USD je Aktie)
        self.historie_nach_s = 0.0           # Ausfuehrungen erscheinen erst nach so vielen Sekunden in der Historie
        self.depot_nach_s = 0.0              # und Kaeufe erst nach so vielen Sekunden im Depot
        self.gekauft_um: dict = {}           # Ticker -> Zeitpunkt des letzten Kaufs
        for i in range(120):
            self.neu(f"FUELL{i}_US_EQ", 10.0)

    def neu(self, ticker: str, kurs: float, waehrung: str = "USD", schritt: float = 0.01) -> str:
        self.titel[ticker] = {"waehrung": waehrung, "schritt": schritt, "kurs": kurs}
        return ticker

    # -- Zustand --
    def in_eur(self, ticker: str) -> float:
        return self.usd if self.titel[ticker]["waehrung"] == "USD" else 1.0

    def menge(self, ticker: str) -> float:
        return round(self.depot.get(ticker, [0.0])[0], 6)

    def stops(self, ticker: str = "") -> list:
        return [o for o in self.orders if o["type"] == "STOP" and o["status"] == "NEW" and ticker in ("", o["ticker"])]

    def offen(self) -> list:
        return [o for o in self.orders if o["status"] == "NEW"]

    def verkaeufe(self) -> list:
        return [b for art, b in self.gesendet if b["quantity"] < 0 and art != "stop"]

    def kaeufe(self) -> list:
        return [b for art, b in self.gesendet if b["quantity"] > 0]

    def frei(self, ticker: str) -> float:
        gesperrt = sum(m for bis, m in self.gesperrt.get(ticker, []) if bis > UHR.jetzt)
        return self.menge(ticker) - sum(-o["quantity"] for o in self.stops(ticker)) - gesperrt

    def wert(self) -> float:
        return self.geld + sum(m * self.titel[t]["kurs"] * self.in_eur(t) for t, (m, _) in self.depot.items())

    # -- Markt --
    def kurs(self, ticker: str, kurs: float) -> None:
        """Neuer Kurs. Loest eine Stop-Order im Markt aus, wie an der echten Boerse."""
        self.titel[ticker]["kurs"] = kurs
        for o in self.stops(ticker):
            if kurs <= o["stopPrice"]:
                self._fuehre_aus(o, kurs)

    def _fuehre_aus(self, o: dict, kurs: float, anteil: float = 1.0) -> None:
        t, m = o["ticker"], round(o["quantity"] * anteil, 6)
        vorher, einstand = self.depot.get(t, [0.0, 0.0])
        if m > 0:
            einstand = (vorher * einstand + m * kurs) / (vorher + m)
            self.gekauft_um[t] = UHR.jetzt
        self.depot[t] = [round(vorher + m, 6), einstand]
        if self.depot[t][0] <= 0:
            del self.depot[t]
        self.geld -= m * kurs * self.in_eur(t)
        o.update(status="FILLED", fillPrice=kurs, filledQuantity=m, um=UHR.jetzt)

    def _limit_pruefen(self) -> None:
        for o in self.offen():
            if o["type"] == "LIMIT" and UHR.jetzt >= o["ab"] and self.titel[o["ticker"]]["kurs"] <= o["limitPrice"]:
                self._fuehre_aus(o, self.titel[o["ticker"]]["kurs"], self.limit_anteil)

    # -- Stoerungen --
    def stoere(self, methode: str, pfad: str, was, mal: int = 1, erst_nach: int = 0) -> None:
        """Die naechsten `mal` passenden Anfragen gehen schief. was:
        "keine_verbindung"  es geht gar nichts raus
        "verschluckt"       Anfrage geht verloren, Antwort fehlt
        "antwort_weg"       Anfrage kommt an und wirkt, nur die Antwort fehlt
        502                 so eine Fehlerantwort kommt, die Anfrage wirkt nicht
        (400, "text")       dasselbe mit Text
        funktion            ihre httpx.Response kommt zurueck, die Anfrage wirkt nicht"""
        self.stoerungen.append({"methode": methode, "pfad": pfad, "was": was, "mal": mal, "erst": erst_nach})

    def _stoerung(self, methode: str, pfad: str):
        for s in self.stoerungen:
            if s["methode"] == methode and pfad.endswith(s["pfad"]) and s["mal"] > 0:
                if s["erst"] > 0:
                    s["erst"] -= 1
                    continue
                s["mal"] -= 1
                return s["was"]
        return None

    # -- HTTP --
    def antworte(self, r: httpx.Request) -> httpx.Response:
        pfad = r.url.path.removeprefix("/api/v0")
        self.anfragen.append((UHR.jetzt, r.method, pfad, dict(r.url.params)))
        body = json.loads(r.content) if r.content else None
        if r.method == "POST":
            self.gesendet.append((pfad.rsplit("/", 1)[-1], body))
        self._limit_pruefen()
        was = self._stoerung(r.method, pfad)
        if was == "keine_verbindung":
            raise httpx.ConnectError("keine Verbindung", request=r)
        if was == "verschluckt":
            raise httpx.ReadTimeout("keine Antwort", request=r)
        if callable(was):
            return was()
        if isinstance(was, (int, tuple)):
            code, text = was if isinstance(was, tuple) else (was, "Fehler")
            return httpx.Response(code, text=text)
        antwort = self._bearbeite(r.method, pfad, body, dict(r.url.params))
        if was == "antwort_weg":
            raise httpx.ReadTimeout("keine Antwort", request=r)
        return antwort

    def _bearbeite(self, methode: str, pfad: str, body, params: dict) -> httpx.Response:
        ok = lambda daten: httpx.Response(200, json=daten)
        if methode == "POST":
            return self._neue_order(pfad.rsplit("/", 1)[-1].upper(), body)
        if methode == "DELETE":
            o = next((o for o in self.offen() if str(o["id"]) == pfad.rsplit("/", 1)[-1]), None)
            if o is None:
                return httpx.Response(404, json={"code": "NotFound"})
            o.update(status="CANCELLED", um=UHR.jetzt)
            if o["type"] == "STOP":
                self.gesperrt.setdefault(o["ticker"], []).append((UHR.jetzt + self.freigabe_s, -o["quantity"]))
            return httpx.Response(204)
        if pfad == "/equity/account/cash":
            return ok({"free": self.geld, "total": self.wert(), "invested": self.wert() - self.geld, "ppl": 0.0, "result": 0.0})
        if pfad == "/equity/account/info":
            return ok({"currencyCode": "EUR", "id": 4711})      # ohne Kontonummer ruht der Bot (BotEngine._konto_passt)
        if pfad == "/equity/portfolio":
            return ok([{"ticker": t, "quantity": m, "averagePrice": e, "currentPrice": self.titel[t]["kurs"], "ppl": 0.0}
                       for t, (m, e) in self.depot.items() if UHR.jetzt - self.gekauft_um.get(t, 0.0) >= self.depot_nach_s])
        if pfad == "/equity/orders":
            return ok([self._zeige(o) for o in self.offen()])
        if pfad == "/equity/history/orders":
            anzahl = int(params.get("limit", 20))
            if not 1 <= anzahl <= 50:
                return httpx.Response(400, json={"code": "limit"})
            # Eine stornierte Order steht dort sofort, ohne "fill" (im Uebungskonto gemessen am 28.12.2026).
            fertig = [o for o in self.orders if o["status"] == "CANCELLED"
                      or o["status"] == "FILLED" and UHR.jetzt - o["um"] >= self.historie_nach_s]
            return ok({"items": [{"order": {**self._zeige(o), "filledQuantity": o.get("filledQuantity", 0)},
                                  **({"fill": {"price": o["fillPrice"], "quantity": o["filledQuantity"],
                                               **({"type": o["art"]} if "art" in o else {})}} if o["status"] == "FILLED" else {})}
                                 for o in fertig[::-1][:anzahl]]})
        if pfad == "/equity/metadata/instruments":
            return ok([{"ticker": t, "currencyCode": x["waehrung"], "minTradeQuantity": x["schritt"]}
                       for t, x in self.titel.items()])
        return httpx.Response(404, json={"pfad": pfad})

    @staticmethod
    def _zeige(o: dict) -> dict:
        return {k: v for k, v in o.items() if k in ("id", "ticker", "type", "side", "status", "quantity", "stopPrice",
                                                    "limitPrice", "createdAt")}

    def _neue_order(self, art: str, b: dict) -> httpx.Response:
        t, m = b["ticker"], b["quantity"]
        nein = lambda text: httpx.Response(400, json={"code": text})
        if t not in self.titel:
            return httpx.Response(404, json={"code": "entity-not-found"})
        schritt, kurs = self.titel[t]["schritt"], self.titel[t]["kurs"]
        if abs(m / schritt - round(m / schritt)) > 1e-6 or m == 0:
            return nein("quantity-precision-mismatch")
        if m < 0 and -m > self.frei(t) + 1e-9:
            return nein("selling-equity-not-owned")
        if m > 0 and m * (b.get("limitPrice") or kurs) * self.in_eur(t) > self.geld + 1e-9:
            return nein("insufficient-free-for-stocks-buy")
        o = {**b, "id": 5000 + len(self.orders), "type": art, "side": "BUY" if m > 0 else "SELL", "status": "NEW",
             "createdAt": UHR.wann().strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z", "ab": UHR.jetzt + self.limit_nach_s}
        self.orders.append(o)
        if art == "MARKET":
            self._fuehre_aus(o, kurs if m > 0 else kurs - self.rutsch)
        if art == "STOP" and kurs <= b["stopPrice"]:
            self._fuehre_aus(o, kurs)
        self._limit_pruefen()
        return httpx.Response(200, json=self._zeige(o))

    def client(self) -> tc.Trading212Client:
        """Der echte Client, nur seine Leitung endet hier statt bei Trading 212."""
        echt = httpx.Client
        tc.httpx.Client = lambda **k: echt(transport=httpx.MockTransport(self.antworte), **k)
        try:
            return tc.Trading212Client("schluessel", "geheim", "https://demo.invalid/api/v0/")
        finally:
            tc.httpx.Client = echt


class _NieGefragt(dict):
    def get(self, *a):
        return float("-inf")


def ohne_abfragepausen(e: be.BotEngine) -> None:
    """Der Client haelt zwischen zwei Depot-Abfragen von sich aus 5 Sekunden Abstand. Ohne diesen Abstand zaehlt nur, wie
    lange der Bot selbst wartet."""
    e.client._last_call = _NieGefragt()


# ================================================================ Kurse
def kerzen(schluss: list, spanne: float = 0.02, bis: str = "", zone=NEW_YORK) -> pd.DataFrame:
    """Tageskerzen bis `bis` (sonst bis gestern, siehe _bis_gestern). spanne = Abstand Tief/Hoch zum Schlusskurs (0.02 = 2 %)."""
    c = pd.Series([float(x) for x in schluss], index=_tage(bis or _gestern(zone), len(schluss), zone))
    d = pd.DataFrame({"open": c, "high": c * (1 + spanne), "low": c * (1 - spanne), "close": c, "volume": 1e6})
    d.attrs["laeuft_mit"] = None if bis else zone
    return d


def _tage(ende, anzahl: int, zone) -> pd.DatetimeIndex:
    return pd.bdate_range(end=pd.Timestamp(ende), periods=anzahl).tz_localize(zone)


def _gestern(zone) -> date:
    return UHR.wann(zone).date() - timedelta(days=1)


def _bis_gestern(d: pd.DataFrame) -> pd.DataFrame:
    """Kerzen ohne festes Ende laufen mit der Uhr mit: Stellt ein Test sie einen Tag weiter, gibt es auch bei Yahoo eine Kerze mehr."""
    d = d.copy()
    if d.attrs.get("laeuft_mit"):
        d.index = _tage(_gestern(d.attrs["laeuft_mit"]), len(d), d.attrs["laeuft_mit"])
    return d


class Kurse:
    """Yahoo und Twelve Data zum Testen. Ein Exception-Objekt statt Daten bedeutet: Der Abruf scheitert."""

    def __init__(self, usd: float = 0.8):
        self.tage: dict = {"EURUSD=X": kerzen([1 / usd] * 5)}
        self.jetzt: dict = {}                # Symbol -> (Kurs, Alter der letzten 5-Minuten-Kerze in Minuten)
        self.echtzeit: dict = {}             # Symbol -> (Kurs, Alter in Minuten)
        self.termine: dict = {}              # Symbol -> naechste Quartalszahlen (date)
        self.abrufe: list = []               # (Quelle, Symbol)
        be.fetch_candles = self.fetch_candles
        be.fetch_next_earnings = self.fetch_next_earnings
        be.fetch_twelvedata_quote = self.fetch_twelvedata_quote

    @staticmethod
    def _oder_fehler(wert, symbol: str):
        if wert is None:
            raise be.MarketDataError(f"kein Kurs fuer {symbol}")
        if isinstance(wert, Exception):
            raise wert
        return wert

    def fetch_candles(self, symbol, timeframe, lookback_period=None, timeout_seconds=20):
        self.abrufe.append((timeframe, symbol))
        if timeframe == "1d":
            return _bis_gestern(self._oder_fehler(self.tage.get(symbol), symbol))
        kurs, alter = self._oder_fehler(self.jetzt.get(symbol), symbol)
        zeit = pd.DatetimeIndex([pd.Timestamp(UHR.jetzt - alter * 60 - x, unit="s", tz="UTC") for x in (300, 0)])
        return pd.DataFrame({"open": kurs, "high": kurs, "low": kurs, "close": [kurs * 0.9, kurs], "volume": 1.0}, index=zeit)

    def fetch_next_earnings(self, symbol, timeout_seconds=20):
        self.abrufe.append(("zahlen", symbol))
        wert = self.termine.get(symbol)
        if isinstance(wert, Exception):
            raise wert
        return wert

    def fetch_twelvedata_quote(self, symbol, api_key, timeout_seconds=10):
        self.abrufe.append(("twelvedata", symbol))
        return self._oder_fehler(self.echtzeit.get(symbol), symbol)


# ================================================================ Bot
def bot(broker: Broker, kurse: Kurse = None, einstellungen: dict = None, watchlist: list = None, ordner=None,
        trocken: bool = False) -> be.BotEngine:
    """Engine mit echtem Client vor dem Test-Broker. `ordner` angeben = Neustart mit den alten Daten."""
    ordner = ordner or neuer_ordner()
    be.JOURNAL_DB_FILE = ordner / "journal.db"
    if kurse is None:
        Kurse(broker.usd)
    st = einstellungen if einstellungen is not None else S
    e = be.BotEngine(broker.client(), BotState(), lambda: st, lambda: watchlist or [], dry_run=trocken)
    e.ordner = ordner
    return e


def kaufe(e: be.BotEngine, broker: Broker, ticker: str, menge: float, kurs: float, stop: float, ziel: float = None,
          atr: float = None, yf: str = None, vor_tagen: float = 1.0) -> dict:
    """Legt einen offenen Trade an, wie ihn der Bot nach einem Kauf hat: Aktien im Depot und Eintrag im Journal."""
    if ticker not in broker.titel:
        broker.neu(ticker, kurs)
    broker.depot[ticker] = [menge, kurs]
    broker.titel[ticker]["kurs"] = kurs
    UHR.jetzt -= vor_tagen * 86400
    e.journal.log_entry(ticker=ticker, yf_symbol=yf or ticker.split("_")[0], quantity=menge, entry_price=kurs,
                        entry_reason="Swing-Pullback: Test", stop_loss=stop,
                        take_profit=ziel if ziel is not None else kurs + 8 * (kurs - stop), t212_entry_order_id="1",
                        initial_stop_loss=stop, signal_price=kurs, atr_at_entry=atr, data_age_min=1.0)
    UHR.jetzt += vor_tagen * 86400
    return trade(e, ticker)


# -- Szenario "Kaufsignal liegt an" --
STEIGT = [100 + 0.5 * i for i in range(90)]
FAELLT = [200 - 0.5 * i for i in range(90)]


def signalreihe(start: float = 80.0) -> list:
    """Aufwaertstrend im Zickzack, drei Tage Ruecksetzer, ein Tag Erholung: so sieht ein Kaufsignal aus."""
    c = [start]
    for i in range(80):
        c.append(c[-1] + (1.4 if i % 2 == 0 else -0.7))
    for x in (-1.5, -2.0, -1.5, 3.0):
        c.append(c[-1] + x)
    return c


SIGNAL = signalreihe()


def kaufsignal(einstellungen: dict = None, geld: float = 1000.0, namen: tuple = ("AAA",), **k) -> SimpleNamespace:
    """Boerse offen, Index steigt, der Kurs jeder Aktie in `namen` steht knapp ueber ihrem Ausloeser.
    Der naechste Durchlauf muss kaufen, wenn nichts dagegen spricht."""
    st = {**S, **(einstellungen or {})}
    b, kurse = Broker(geld=geld), Kurse()
    kurse.tage["^GSPC"] = kerzen(STEIGT)
    setup = SwingPullbackStrategy(st).evaluate(add_swing_indicators(kerzen(SIGNAL), st))
    assert setup.armed, setup.reason
    for i, n in enumerate(namen):
        reihe = list(SIGNAL)
        reihe[-64] *= 1 + 0.02 * i           # Kurs vor 3 Monaten: der erste Name hat die hoechste Rendite
        kurse.tage[n] = kerzen(reihe)
        kurse.jetzt[n] = (108.5, 1.0)
        b.neu(f"{n}_US_EQ", 108.5)
    wl = [{"yf_symbol": n, "t212_ticker": f"{n}_US_EQ", "name": n, "market": "US"} for n in namen]
    e = bot(b, kurse=kurse, einstellungen=st, watchlist=wl, **k)
    return SimpleNamespace(b=b, k=kurse, e=e, st=st, wl=wl, trigger=setup.trigger, stop=setup.stop, atr=setup.atr)


def trade(e: be.BotEngine, ticker: str):
    """Offener Trade aus dem Journal als dict, oder None."""
    t = e.journal.get_open_trade_for_ticker(ticker)
    return dict(t) if t is not None else None


def geschlossen(e: be.BotEngine) -> list:
    """Alle geschlossenen Trades, neuester zuerst."""
    return [dict(t) for t in e.journal.get_trades() if t["status"] == "closed"]


# ================================================================ Pruefen und Starten
def nah(a, b, tol: float = 1e-6) -> bool:
    return a is not None and b is not None and abs(a - b) <= tol


def fehler(art, fn, *a, **k):
    """fn muss genau diese Fehlerart werfen. Gibt den Fehler zurueck."""
    try:
        fn(*a, **k)
    except art as exc:
        assert type(exc) is art, f"{type(exc).__name__} statt {art.__name__}: {exc}"
        return exc
    raise AssertionError(f"{art.__name__} erwartet, kam aber nicht")


def frisch() -> None:
    """Vor jedem Test: Dienstag, 11 Uhr in New York (Boerse offen), keine alten Meldungen."""
    UHR.stelle("2026-03-10 11:00:00")
    MELDUNGEN.clear()


def alle(namen: dict, titel: str) -> None:
    frisch()
    for name, fn in list(namen.items()):
        if name.startswith("test_") and callable(fn):
            frisch()
            fn()
            print("OK:", (fn.__doc__ or name).strip().splitlines()[0])
    print(f"ALLE TESTS BESTANDEN: {titel}")


frisch()
