"""Pruefstand fuer ganze Ablaeufe: echter Trading212Client und echte BotEngine, nur Trading 212 selbst ist nachgebaut
(httpx.MockTransport, kein Netz, kein Konto, kein Schluessel). Entstanden bei der Pruefung von PR #8.
Selbst kein Test: benutzt von test_ablaeufe.py, test_befunde_pr19.py, nachbau_swing.py und nachbau_etf.py.
Felder, Zeitformate und Fehlertexte sind die echten, gemessen am 2026-12-27 im Uebungskonto. Nur `fill` (ausgefuehrte
Orders) und die Felder von /equity/positions sind noch nach der Doku nachgebaut.

Die Uhr ist virtuell: time.sleep() laesst nur die virtuelle Zeit laufen. So lassen sich Ablaeufe ueber Minuten in
Sekunden durchspielen, samt Ereignissen, die nebenher passieren (Order wird nach 12 s ausgefuehrt)."""
import json, logging, multiprocessing.connection, multiprocessing.pool, os, pathlib, sys, tempfile, time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

WURZEL = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))

# Alle Wegwerf-Ordner liegen in einem gemeinsamen Ordner, der am Ende des Programms verschwindet. Unterprozesse erben ihn, tests/alle.py gibt
# seinen eigenen vor. Ohne das lagen nach einem Tag Zufallslaeufe ueber 300.000 Ordner im Temp-Verzeichnis, und der Speicher wurde knapp.
if "BOT_TEST_TEMP" not in os.environ:
    _TEMP = tempfile.TemporaryDirectory(prefix="bot-test-", ignore_cleanup_errors=True)
    os.environ.update({name: _TEMP.name for name in ("BOT_TEST_TEMP", "TEMP", "TMP", "TMPDIR")})
    tempfile.tempdir = _TEMP.name

import httpx
import numpy as np
import pandas as pd


class Uhr:
    basis = time.time()
    mono = 1000.0
    wecker = []                                       # [(faellig_um, funktion)]

    @classmethod
    def vor(cls, s):
        ziel = cls.mono + max(float(s), 0.0)
        while True:
            faellig = sorted([w for w in cls.wecker if w[0] <= ziel], key=lambda w: w[0])
            if not faellig:
                break
            cls.wecker.remove(faellig[0])
            cls.mono = max(cls.mono, faellig[0][0])
            faellig[0][1]()
        cls.mono = ziel


ECHTES_SLEEP = time.sleep
# Python verwaltet mehrere Prozesse mit Wartezeiten. Dafuer gilt weiter die echte Uhr: Mit einer, die steht, enden nachbau_swing.py und
# nachbau_etf.py unter Linux und auf dem Mac nie.
multiprocessing.connection.time = multiprocessing.pool.time = SimpleNamespace(sleep=time.sleep, monotonic=time.monotonic)
time.sleep = lambda s=0: Uhr.vor(s)
time.monotonic = lambda: Uhr.mono
time.time = lambda: Uhr.basis + Uhr.mono

import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import app.bot_engine as be
import app.journal
from app.config import DEFAULT_SETTINGS
from app.indicators import add_swing_indicators
from app.state import BotState
from app.strategy.swing_pullback import SwingPullbackStrategy
from app.trading212_client import Trading212Client



class VirtuelleZeit(datetime):
    """datetime.now() nach der virtuellen Uhr. So schreibt das Journal Kauf- und Verkaufszeiten, die zu denen des Brokers passen."""
    @classmethod
    def now(cls, tz=None):
        return cls.fromtimestamp(time.time(), tz)


app.journal.datetime = VirtuelleZeit
# Auch der Bot nennt als Kaufzeit die virtuelle. Mit der echten laege sie weit vor allen Orders, und jede Order davor galte als eine danach.
be.BotEngine._kaufzeit = staticmethod(lambda: VirtuelleZeit.now(timezone.utc).isoformat())
logging.disable(logging.CRITICAL)
MELDUNGEN = []
be.notify = lambda titel, text="", **k: MELDUNGEN.append((titel, text))


def iso(t=None):
    return datetime.fromtimestamp(time.time() if t is None else t, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def fehler(status, typ, detail):
    """Fehlerantwort im Format von Trading 212."""
    return httpx.Response(status, json={"type": f"/api-errors/{typ}", "title": typ.replace("-", " ").capitalize(), "status": status,
                                        "detail": detail, "traceId": "0" * 32})


def nachkommastellen(menge):
    return max(0, -Decimal(repr(menge)).normalize().as_tuple().exponent)


# Diese Abfragen gibt es doppelt. Am 2026-12-27 antworteten beide Fassungen, die Doku nennt nur noch die neue.
ALTE_PFADE = ("/equity/portfolio", "/equity/account/cash", "/equity/account/info")
NEUE_PFADE = ("/equity/positions", "/equity/account/summary")


def historie_zeilen(order, teile, art, was="TRADE"):
    """Eine ausgefuehrte Order in der Order-Historie. Neueste Zeile zuerst, teile = [(Menge, Kurs), ...].
    Gemessen am 2026-12-28 an 50 Orders des echten Kontos: eine Zeile je Order, die ganze Menge steht unter `order` und unter `fill`,
    bei Verkaeufen mit Minuszeichen (art ""). Eine Teilausfuehrung war nicht dabei. Kaeme sie in mehreren Zeilen an, muesste der Bot
    auch damit zurechtkommen:
      "je Teil"      eine Zeile je Teilausfuehrung, unter `order` steht jedes Mal die ganze ausgefuehrte Menge
      "Teil allein"  eine Zeile je Teilausfuehrung, auch unter `order` steht nur die Menge dieser Zeile
      "ohne Summe"   eine Zeile je Teilausfuehrung, unter `order` fehlt die ausgefuehrte Menge
    was: steht als `fill.type` dabei, bei einem Aktiensplit STOCK_SPLIT (laut Doku, nicht gemessen)"""
    richtung = 1 if order["quantity"] > 0 else -1
    if not teile:
        return [{"order": order}]
    ganz = richtung * abs(order["filledQuantity"])
    if not art:
        return [{"order": {**order, "filledQuantity": ganz}, "fill": {"id": order["id"] * 100, "type": was, "price": teile[-1][1], "quantity": ganz}}]
    zeilen = []
    for nr, (menge, kurs) in reversed(list(enumerate(teile))):
        summe = {"je Teil": ganz, "Teil allein": richtung * menge, "ohne Summe": None}[art]
        zeilen.append({"order": {**order, "filledQuantity": summe},
                       "fill": {"id": order["id"] * 100 + nr, "type": was, "price": kurs, "quantity": richtung * menge}})
    return zeilen


class Absturz(BaseException):
    """Der Prozess stirbt (Strg+C, Fenster zu, Stromausfall): laeuft an jedem `except Exception` vorbei."""


class T212:
    """Trading 212 nach der API-Doku. Orders haben einen Lebenslauf, Positionen koennen verspaetet sichtbar werden.
    Diese Funktionen legen fest, was schieflaeuft (None = alles normal):
      bei_post(order)       -> "timeout" (kam an, Antwort fehlt) | "weg" (kam nie an) | "408" | "504" | "connect" |
                               "connect_timeout" | "pool_timeout" | "abgelehnt" | eine fertige Antwort (siehe fehler)
      bei_delete(order, n)  -> "timeout" | "502" | "408" | "zu_spaet" (200, die Order wird trotzdem ausgefuehrt)
      bei_get(pfad, n)      -> "timeout" | "502" | "connect" | eine fertige Antwort
      fuellplan(order)      -> [(nach_sekunden, menge), ...]"""

    def __init__(self, kurs):
        self.kurs = dict(kurs)                        # Ticker -> aktueller Kurs
        self.orders = []                              # alles, was je beim Broker angelegt wurde
        self.pos = {}                                 # Ticker -> [Menge, Einstand] (echter Bestand)
        self.sichtbar = {}                            # Ticker -> [Menge, Einstand] (was das Portfolio zeigt)
        self.verzug = 0.0                             # so viele Sekunden hinkt das Portfolio hinterher
        self.stand_nr, self.gezeigt = 0, {}
        self.cash = 1000.0                            # in EUR
        self.usd = 0.8                                # 1 USD in EUR (alle Titel hier sind in USD)
        self.stellen = {}                             # Ticker -> erlaubte Nachkommastellen (sonst 4 wie bei AAPL_US_EQ)
        self.posts = []                               # jede gesendete Order (auch nicht angekommene)
        self.letzter_post = {}                        # Order-Art -> wann zuletzt (hoechstens 1 Limit- und 1 Stop-Order je 2 s)
        self.nid = 5000
        self.zaehler = {}
        self.abgeschaltet = {}                        # Pfad -> HTTP-Code (404 oder 410): Den gibt es nicht mehr
        self.bei_post = lambda o: None
        self.bei_delete = lambda o, n: None
        self.bei_get = lambda pfad, n: None
        self.fuellplan = lambda o: [(0.5, abs(o["quantity"]))]

    # -- Bestand
    def von_hand_kaufen(self, t, menge):
        """Ein Mensch kauft in der App (ohne den Bot)."""
        self._bestand(t, menge, self.kurs[t])

    def _bestand(self, t, dq, px):
        m, ek = self.pos.get(t, [0.0, 0.0])
        neu = round(m + dq, 6)
        ek = (m * ek + dq * px) / neu if dq > 0 and neu > 0 else ek
        self.pos[t] = [neu, ek]
        self.cash -= dq * px * self.usd
        self.stand_nr = nr = self.stand_nr + 1

        def zeigen():
            if nr > self.gezeigt.get(t, 0):           # eine aeltere Anzeige ueberschreibt nie eine neuere
                self.gezeigt[t], self.sichtbar[t] = nr, [neu, ek]
        if self.verzug > 0:
            Uhr.wecker.append((Uhr.mono + self.verzug, zeigen))
        else:
            zeigen()

    def fuelle(self, o, menge):
        if o["status"] in ("CANCELLED", "REJECTED", "FILLED"):
            return
        o["filledQuantity"] = round(o["filledQuantity"] + menge, 6)
        o["status"] = "FILLED" if o["filledQuantity"] >= abs(o["quantity"]) - 1e-6 else "PARTIALLY_FILLED"
        o["_kurs"] = self.kurs[o["ticker"]]
        self._bestand(o["ticker"], menge if o["quantity"] > 0 else -menge, self.kurs[o["ticker"]])

    def von_hand_verkaufen(self, t, menge):
        """Ein Mensch verkauft in der App. Trading 212 gibt dafuer vorher den Stop frei."""
        for o in self.stops():
            if o["ticker"] == t:
                o["status"] = "CANCELLED"
        self.nid += 1
        o = {"id": self.nid, "ticker": t, "quantity": -menge, "type": "MARKET", "status": "NEW", "filledQuantity": 0.0, "side": "SELL",
             "createdAt": iso(), "limitPrice": None, "stopPrice": None, "_mensch": True}
        self.orders.append(o)
        self.fuelle(o, menge)

    def stop_ausloesen(self, t, kurs):
        """Der Stop im Markt loest aus und wird zu `kurs` ausgefuehrt."""
        self.kurs[t] = kurs
        o = next(x for x in self.offen() if x["ticker"] == t and x["type"] == "STOP")
        self.fuelle(o, abs(o["quantity"]))

    def offen(self):
        return [o for o in self.orders if o["status"] in ("NEW", "PARTIALLY_FILLED", "CANCELLING")]

    def reserviert(self, t):
        return sum(abs(o["quantity"]) - o["filledQuantity"] for o in self.offen() if o["ticker"] == t and o["quantity"] < 0)

    # -- HTTP
    def handler(self, req):
        Uhr.vor(0.15)
        pfad, m = req.url.path.replace("/api/v0", ""), req.method
        n = self.zaehler[(m, pfad)] = self.zaehler.get((m, pfad), 0) + 1
        if m == "GET":
            return self._get(req, pfad, n)
        if m == "POST" and pfad.startswith("/equity/orders/"):
            return self._post(req, pfad)
        if m == "DELETE" and pfad.startswith("/equity/orders/"):
            return self._delete(req, pfad, n)
        return httpx.Response(404, json={"pfad": pfad})

    def _get(self, req, pfad, n):
        return self._antwort(req, pfad, self.bei_get(pfad, n))

    def _antwort(self, req, pfad, was):
        """was: die Stoerung aus bei_get, None = gesund."""
        if was == "timeout":
            Uhr.vor(15)
            raise httpx.ReadTimeout("Antwort kam nicht", request=req)
        if was == "connect":
            raise httpx.ConnectError("[Errno 8] nodename nor servname provided", request=req)
        if was == "502":
            return httpx.Response(502, text="Bad Gateway")
        if isinstance(was, httpx.Response):
            return was
        if pfad in self.abgeschaltet:
            return httpx.Response(self.abgeschaltet[pfad], text="")
        kosten = sum(q * ek * self.usd for q, ek in self.pos.values())
        gewinn = sum(q * (self.kurs[t] - ek) * self.usd for t, (q, ek) in self.pos.items())
        if pfad == "/equity/account/cash":
            return httpx.Response(200, json={"free": self.cash, "total": self.cash + kosten + gewinn, "invested": kosten, "ppl": gewinn,
                                             "result": 12.5, "blocked": 0.0, "pieCash": 0.0})
        if pfad == "/equity/account/info":
            return httpx.Response(200, json={"currencyCode": "EUR", "id": 1})
        if pfad == "/equity/account/summary":
            return httpx.Response(200, json={
                "id": 1, "currency": "EUR", "totalValue": self.cash + kosten + gewinn,
                "cash": {"availableToTrade": self.cash, "reservedForOrders": 0.0, "inPies": 0.0},
                "investments": {"currentValue": kosten + gewinn, "totalCost": kosten, "unrealizedProfitLoss": gewinn,
                                "realizedProfitLoss": 12.5}})
        depot = [(t, q, ek, self.kurs[t], q * (self.kurs[t] - ek) * self.usd) for t, (q, ek) in self.sichtbar.items() if q > 0]
        if pfad == "/equity/portfolio":
            return httpx.Response(200, json=[{"ticker": t, "quantity": q, "averagePrice": ek, "currentPrice": k, "ppl": g}
                                             for t, q, ek, k, g in depot])
        if pfad == "/equity/positions":
            return httpx.Response(200, json=[{
                "instrument": {"ticker": t, "name": t, "isin": "US0000000000", "currency": "USD"}, "createdAt": "2026-12-28T15:30:10.123+01:00",
                "quantity": q, "quantityAvailableForTrading": q - self.reserviert(t), "quantityInPies": 0.0,
                "averagePricePaid": ek, "currentPrice": k,
                "walletImpact": {"currency": "EUR", "totalCost": q * ek * self.usd, "currentValue": q * k * self.usd, "unrealizedProfitLoss": g,
                                 "fxImpact": 0.0}} for t, q, ek, k, g in depot])
        if pfad == "/equity/orders":
            return httpx.Response(200, json=[self._json(o) for o in self.offen()])
        if pfad == "/equity/history/orders":
            fertig = [o for o in reversed(self.orders) if o not in self.offen()]
            anzahl = int(req.url.params.get("limit", 20))
            return httpx.Response(200, json={"items": [self._historie(o) for o in fertig][:anzahl], "nextPagePath": None})
        if pfad == "/equity/metadata/instruments":      # ohne minTradeQuantity: Das Feld fehlt bei allen 17.332 Titeln
            return httpx.Response(200, json=[{"ticker": t, "name": t, "type": "STOCK", "currencyCode": "USD", "maxOpenQuantity": 10000.0}
                                             for t in [*self.kurs, *(f"X{i}_US_EQ" for i in range(150))]])
        return httpx.Response(404, json={"pfad": pfad})

    def _post(self, req, pfad):
        b, typ = json.loads(req.content), pfad.rsplit("/", 1)[-1].upper()
        if typ != "MARKET" and Uhr.mono - self.letzter_post.get(typ, -99.0) < 2.0:
            return httpx.Response(429, headers={"x-ratelimit-reset": str(int(time.time()) + 2)}, text="")
        self.letzter_post[typ] = Uhr.mono
        self.nid += 1
        o = {"id": self.nid, "ticker": b["ticker"], "quantity": b["quantity"], "type": typ, "status": "NEW", "filledQuantity": 0.0,
             "side": "BUY" if b["quantity"] > 0 else "SELL", "createdAt": iso(), "limitPrice": b.get("limitPrice"),
             "stopPrice": b.get("stopPrice")}
        self.posts.append(o)
        was = self.bei_post(o)
        if was == "connect":
            raise httpx.ConnectError("[Errno 8] nodename nor servname provided", request=req)
        if was in ("connect_timeout", "pool_timeout"):
            Uhr.vor(15)
            raise (httpx.ConnectTimeout if was == "connect_timeout" else httpx.PoolTimeout)("timed out", request=req)
        if was == "weg":
            Uhr.vor(15)
            raise httpx.ReadTimeout("Antwort kam nicht", request=req)
        if isinstance(was, httpx.Response):
            return was
        if was == "abgelehnt":
            return fehler(400, "invalid-order", "Order type not supported for this instrument")
        kurs, stellen, da = self.kurs[o["ticker"]], self.stellen.get(o["ticker"], 4), self.bestand(o["ticker"])
        if nachkommastellen(o["quantity"]) > stellen:
            return fehler(400, "quantity-precision-mismatch", f"invalid quantity precision {stellen}")
        if o["quantity"] < 0 and abs(o["quantity"]) > da - self.reserviert(o["ticker"]) + 1e-9:
            return fehler(400, "selling-equity-not-owned", f"Selling more equities than owned, owned: {da:g}")
        if o["quantity"] > 0:                         # der Broker prueft das Geld, offene Kaeufe sind reserviert
            if o["quantity"] * kurs * self.usd < 1.0:
                return fehler(400, "min-quantity-exceeded", f"must trade at least {1 / (kurs * self.usd):.8f}")
            if typ == "LIMIT" and o["limitPrice"] < kurs * 0.55:
                return fehler(400, "price-too-far", "Price is too far from the market price")
            res = sum((x["quantity"] - x["filledQuantity"]) * (x["limitPrice"] or self.kurs[x["ticker"]]) * self.usd
                      for x in self.offen() if x["quantity"] > 0)
            if o["quantity"] * (o["limitPrice"] or kurs) * self.usd > self.cash - res + 1e-9:
                return fehler(400, "insufficient-free-for-stocks-buy", "Insufficient free funds")
        self.orders.append(o)
        if typ != "STOP":
            for s, menge in self.fuellplan(o):
                Uhr.wecker.append((Uhr.mono + s, lambda o=o, menge=menge: self.fuelle(o, menge)))
        if was == "timeout":
            Uhr.vor(15)
            raise httpx.ReadTimeout("Antwort kam nicht", request=req)
        if was == "408":
            Uhr.vor(5)
            return httpx.Response(408, json={"code": "Timed-out", "detail": "Timed-out"})
        if was == "504":
            Uhr.vor(5)
            return httpx.Response(504, text="Gateway Timeout")
        return httpx.Response(200, json=self._json(o))

    def _delete(self, req, pfad, n):
        o = next((x for x in self.orders if str(x["id"]) == pfad.rsplit("/", 1)[-1]), None)
        was = self.bei_delete(o, n)
        if was == "timeout":
            Uhr.vor(15)
            raise httpx.ReadTimeout("Antwort kam nicht", request=req)
        if was in ("502", "408"):
            return httpx.Response(int(was), text="Bad Gateway")
        if was == "zu_spaet":
            return httpx.Response(200)                # laut Doku nur: "Storno-Anfrage angenommen", nicht garantiert
        if o is None or o not in self.offen():
            return fehler(404, "entity-not-found", "Order not found")
        o["status"] = "CANCELLED"
        return httpx.Response(200)

    @staticmethod
    def _json(o, historie=False):
        """Order-Antwort und offene Orders: Millisekunden und Ortszeit. Historie: UTC, auf ganze Sekunden abgeschnitten."""
        zeit = datetime.fromisoformat(o["createdAt"].replace("Z", "+00:00"))
        zeit = (zeit.strftime("%Y-%m-%dT%H:%M:%S.000Z") if historie
                else zeit.astimezone(timezone(timedelta(hours=2))).isoformat(timespec="milliseconds"))
        von = o.get("_herkunft", "IOS" if o.get("_mensch") else "API")            # None: Das Feld fehlt
        return {**{k: v for k, v in o.items() if v is not None and not k.startswith("_")}, "createdAt": zeit, "strategy": "QUANTITY",
                "currency": "USD", "extendedHours": False, **({"initiatedFrom": von} if von else {}),
                "instrument": {"ticker": o["ticker"], "name": o["ticker"], "isin": "US0000000000", "currency": "USD"}}

    def _historie(self, o):
        order = self._json(o, historie=True)
        if not o["filledQuantity"]:
            return {"order": order}
        ganz = o["filledQuantity"] * (1 if o["quantity"] > 0 else -1)            # Verkaeufe mit Minuszeichen (gemessen 2026-12-28)
        return {"order": {**order, "filledQuantity": ganz}, "fill": {"id": o["id"] * 100, "type": "TRADE", "price": o["_kurs"], "quantity": ganz}}

    schluessel = "test"                               # ein anderer heisst: anderes Konto, oder ein neuer Schluessel fuer dasselbe

    def client(self):
        c = Trading212Client(self.schluessel, "test", "https://demo.invalid/api/v0")
        c._client = httpx.Client(base_url="https://demo.invalid/api/v0", transport=httpx.MockTransport(self.handler))
        return c

    # -- Auswertung
    def kaeufe(self):
        return [o for o in self.orders if o["quantity"] > 0]

    def verkaeufe(self):
        return [o for o in self.orders if o["quantity"] < 0 and o["type"] == "MARKET"]

    def stops(self):
        return [o for o in self.offen() if o["type"] == "STOP"]

    def bestand(self, t="AAA_US_EQ"):
        return self.pos.get(t, [0.0])[0]

    def hat(self):
        return sorted(t for t, (q, _) in self.pos.items() if q > 0)


class T212MitBuch(T212):
    """Fuehrt zusaetzlich Buch, wem jedes Stueck gehoert (Bot oder Mensch), und kennt weitere Eigenheiten:
      hist_verzug       erledigte Orders erscheinen erst nach so vielen Sekunden in der Order-Historie
      historie_art      so steht eine in Teilen ausgefuehrte Order in der Historie, siehe historie_zeilen
      historie_laufend  auch Orders, die noch laufen und erst zum Teil ausgefuehrt sind, stehen schon darin
      auto_stop         Verkaufs-Stops loesen aus, sobald der Kurs den Stop-Preis erreicht (kurs_setzen)"""

    def __init__(self, kurs):
        super().__init__(kurs)
        self.hist_verzug = 0.0
        self.historie_art, self.historie_laufend = "", False
        self.auto_stop = True
        self.buchungen = []                           # (Titel, Stueck mit Vorzeichen, "bot" oder "mensch")

    # -- Bestand
    def fuelle(self, o, menge):
        vorher = o["filledQuantity"]
        super().fuelle(o, menge)
        dazu = round(o["filledQuantity"] - vorher, 6)
        if dazu:
            o["_fertig"] = Uhr.mono
            o.setdefault("_teile", []).append((dazu, self.kurs[o["ticker"]]))
            self.buchungen.append((o["ticker"], dazu if o["quantity"] > 0 else -dazu, "mensch" if o.get("_mensch") else "bot"))

    def _von_hand(self, t, menge, teile=1):
        self.nid += 1
        o = {"id": self.nid, "ticker": t, "quantity": menge, "type": "MARKET", "status": "NEW", "filledQuantity": 0.0,
             "side": "BUY" if menge > 0 else "SELL", "createdAt": iso(), "limitPrice": None, "stopPrice": None, "_mensch": True}
        self.orders.append(o)
        for i in range(teile, 0, -1):
            self.fuelle(o, abs(menge) - o["filledQuantity"] if i == 1 else round(abs(menge) / teile, 2))

    def von_hand_kaufen(self, t, menge):
        self._von_hand(t, menge)

    def von_hand_verkaufen(self, t, menge, stops_weg=True, teile=1):
        """stops_weg: Trading 212 gibt die Stuecke des Stops nur frei, wenn sie fuer den Verkauf gebraucht werden.
        teile: In so vielen Teilen wird die Order ausgefuehrt."""
        for o in self.stops() if stops_weg else []:
            if o["ticker"] == t:
                o["status"], o["_fertig"] = "CANCELLED", Uhr.mono
        self._von_hand(t, -menge, teile)

    def kurs_setzen(self, t, kurs):
        """Kurs aendern. Liegt ein Verkaufs-Stop darueber, loest er aus (zum neuen Kurs, wie bei einem Kurssprung)."""
        self.kurs[t] = kurs
        for o in self.stops() if self.auto_stop else []:
            if o["ticker"] == t and kurs <= o["stopPrice"]:
                self.fuelle(o, abs(o["quantity"]) - o["filledQuantity"])

    def split(self, t, faktor, zeigt=""):
        """Aktiensplit: Aus 1 Stueck werden `faktor` Stueck zum entsprechend kleineren Kurs, bei 0.1 aus 10 eines. Offene Orders in dem Titel
        storniert Trading 212, und Bruchteile rechnet es genauso um wie ganze Stuecke (Hilfe-Seite „What is stock split“, gelesen 2026-12-30).
        zeigt: So steht er in der Order-Historie. Laut Doku gibt es dafuer die Art STOCK_SPLIT. Im Juni 2026 schrieb ein Nutzer im Forum, dass
        Zusammenlegungen dort fehlen. Gemessen haben wir es nicht:
          ""             gar nicht
          "tausch"       Verkauf der alten und Kauf der neuen Stuecke, von SYSTEM
          "ohne Absender" dasselbe, aber ohne initiatedFrom
          "differenz"    nur die Stuecke, die dazukamen oder wegfielen"""
        for o in self.offen():
            if o["ticker"] == t:
                o["status"], o["_fertig"] = "CANCELLED", Uhr.mono
        alt, ek = self.pos.get(t, [0.0, 0.0])
        neu, kurs = round(alt * faktor, 6), self.kurs[t]
        self.kurs[t] = round(kurs / faktor, 2)
        for depot in (self.pos, self.sichtbar):
            if t in depot:
                depot[t] = [round(depot[t][0] * faktor, 6), depot[t][1] / faktor]
        for menge, zu in {"": (), "differenz": ((neu - alt, self.kurs[t]),)}.get(zeigt, ((-alt, kurs), (neu, self.kurs[t]))) if alt else ():
            self.nid += 1
            self.orders.append({"id": self.nid, "ticker": t, "quantity": round(menge, 6), "type": "MARKET", "status": "FILLED", "filledQuantity": round(abs(menge), 6),
                                "side": "BUY" if menge > 0 else "SELL", "createdAt": iso(), "limitPrice": None, "stopPrice": None, "_system": True, "_kurs": zu,
                                "_fertig": Uhr.mono, "_teile": [(round(abs(menge), 6), zu)], "_herkunft": None if zeigt == "ohne Absender" else "SYSTEM",
                                "_art": "STOCK_SPLIT"})

    # -- HTTP
    def _get(self, req, pfad, n):
        was = self.bei_get(pfad, n)
        if was is not None or pfad != "/equity/history/orders" or pfad in self.abgeschaltet:
            return self._antwort(req, pfad, was)
        offen, zeilen = self.offen(), []
        for o in reversed(self.orders):
            if o in offen and not (self.historie_laufend and o["filledQuantity"]):
                continue
            if Uhr.mono - o.get("_fertig", float("-inf")) >= self.hist_verzug:      # ein Storno steht sofort drin
                zeilen += historie_zeilen(self._json(o, historie=True), o.get("_teile"), self.historie_art, o.get("_art", "TRADE"))
        return httpx.Response(200, json={"items": zeilen[:int(req.url.params.get("limit", 20))], "nextPagePath": None})

    # -- Auswertung
    def gehoert(self, wem, t="AAA_US_EQ"):
        """gekauft minus verkauft nach der Buchfuehrung des Brokers. wem: "bot" oder "mensch"."""
        return round(sum(m for tk, m, wer in self.buchungen if tk == t and wer == wem), 6)


# ---------------------------------------------------------------- Marktdaten (kuenstlich, wie in test_swing.py)
SET = {**DEFAULT_SETTINGS, **json.loads((WURZEL / "settings.json").read_text(encoding="utf-8")),
       "desktop_notifications_enabled": False, "swing_min_adr_pct_by_market": {}, "swing_rs_top_pct": 100.0}


def frame(closes, spread=0.006):
    end = pd.Timestamp(datetime.now()).normalize() - pd.Timedelta(days=1)
    idx = pd.bdate_range(end=end, periods=len(closes)).tz_localize("America/New_York")
    c = np.array(closes, float)
    o = np.concatenate([[c[0]], c[:-1]])
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * (1 + spread), "low": np.minimum(o, c) * (1 - spread),
                         "close": c, "volume": 1e6}, index=idx)


def trend(seed, n=120, slope=0.45, start=100.0):
    r = np.random.default_rng(seed)
    return [start + slope * i + r.normal(0, 0.5) for i in range(n)]


def pullback(seed):
    b = trend(seed)
    return b + [b[-1] - 1.2, b[-1] - 2.6, b[-1] - 3.8, b[-1] - 3.3] + [b[-1] - 0.6]


A, B = "AAA_US_EQ", "BBB_US_EQ"                        # zwei Titel, beide mit scharfem Kaufsignal, A zuerst
TAGE = {"AAA": pullback(7), "BBB": pullback(9), "^GSPC": trend(22, n=130), "^GDAXI": trend(21, n=130)}
WL = [{"yf_symbol": s, "t212_ticker": f"{s}_US_EQ", "name": s, "market": "US"} for s in ("AAA", "BBB")]
SETUP = {s: SwingPullbackStrategy(SET).evaluate(add_swing_indicators(frame(TAGE[s]), SET)) for s in ("AAA", "BBB")}
assert all(x.armed for x in SETUP.values()), {k: v.reason for k, v in SETUP.items()}
KURS = {f"{s}_US_EQ": round(SETUP[s].trigger + 0.1 * SETUP[s].atr, 2) for s in SETUP}


def kerzen(sym, tf, period=None, timeout_seconds=20):
    if sym == "EURUSD=X":
        return frame([1.25] * 6)
    if tf == "1d":
        return frame(TAGE[sym])
    px = KURS[f"{sym}_US_EQ"]
    return pd.DataFrame({"open": px, "high": px, "low": px, "close": px, "volume": 1e3},
                        index=pd.DatetimeIndex([pd.Timestamp(datetime.now(timezone.utc)) - pd.Timedelta(minutes=3)]))


be.fetch_candles = kerzen
be.fetch_next_earnings = lambda sym, timeout_seconds=20: None


# ---------------------------------------------------------------- Bot
def broker(art=T212):
    """Frischer Broker, keine Reste aus dem vorigen Ablauf."""
    Uhr.wecker.clear()
    MELDUNGEN.clear()
    be.fetch_candles = kerzen
    return art(KURS)


def bot(b, ordner=None, settings=None, wl=None):
    """Startet den Bot. Gleicher Ordner = Neustart mit denselben Dateien."""
    ordner = ordner or pathlib.Path(tempfile.mkdtemp())
    be.JOURNAL_DB_FILE = ordner / "journal.db"
    st = settings or SET
    e = be.BotEngine(b.client(), BotState(), lambda: st, lambda: wl or WL, dry_run=False)
    e._session_minutes = lambda market: (True, 120.0, 200.0)
    e.TEST_SET = st
    return e, ordner


def tick(e, pause=60.0):
    """Ein Durchlauf wie in _run_loop (Fehler werden dort abgefangen, dann 60 s Pause)."""
    try:
        e.risk_manager.settings = e.TEST_SET
        e._tick(e.TEST_SET)
        r = "ok"
    except Exception as exc:
        r = f"{type(exc).__name__}: {exc}"
    Uhr.vor(pause)
    return r


def journal(e):
    return [dict(t) for t in e.journal.get_all_open_trades()]


def im_journal(e, t=A):
    return round(sum(x["quantity"] for x in journal(e) if x["ticker"] == t), 6)


def letzter_trade(e):
    return dict(e.journal.get_trades(limit=1)[0])


def gesperrt(ordner):
    return (ordner / "order_unklar.json").exists()
