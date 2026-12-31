"""Nachgebauter Broker fuer die Tests: verhaelt sich wie Trading 212, laeuft aber nur im Speicher.
Kein Netzwerk, kein Konto, kein Schluessel. Wird von test_haertung.py benutzt (selbst kein Test).

Das Wichtige an diesem Nachbau: Stuecke, die fuer eine offene Verkaufs-Order (z. B. den Broker-Stop) reserviert
sind, lassen sich nicht noch einmal verkaufen. Trading 212 antwortet dann mit 'selling-equity-not-owned', also mit
demselben Fehler wie bei einer Position, die es gar nicht gibt."""
import itertools
import time
from datetime import datetime, timezone

import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
from app.trading212_client import AccountCash, OrderResult, Position, Trading212ApiError


def iso(ts=None):
    return datetime.fromtimestamp(time.time() if ts is None else ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"


class FakeBroker:
    server, schluessel = "demo.trading212.com", "test"

    def __init__(self, waehrung="USD", bar=1000.0):
        self.waehrung = waehrung      # Waehrung der Aktien, das Konto ist immer EUR
        self.bar = bar                # freies Geld in EUR
        self.pos = {}                 # Ticker -> [Menge, Einstandskurs]
        self.kurs = {}                # Ticker -> aktueller Kurs
        self.fill_kurs = {}           # Ticker -> Kurs der naechsten Ausfuehrung (sonst aktueller Kurs)
        self.offen = []               # offene Orders
        self.historie = []            # erledigte Orders, neueste zuerst
        self.gesendet = []            # jede gesendete Order: (Art, Ticker, Menge)
        self.storniert = []           # Order-IDs, fuer die ein Storno ankam
        self.limit_fuellt = True      # Limit-Kauf wird sofort ausgefuehrt
        self.boerse_offen = True      # False: Marktorders warten bis zur Eroeffnung, die Position bleibt so lange sichtbar
        self.storno_verspaetet = 0    # so viele weitere Orders lang bleiben die Stuecke nach dem Storno reserviert
        self.fehler = {}              # Methodenname -> Liste: Ausnahme (wird geworfen) oder None (laeuft normal)
        self.nach_order = None        # Funktion, die direkt nach dem Annehmen einer Order laeuft (z. B. "Absturz")
        self._id = itertools.count(1001)

    # ---------------------------------------------------------------- Hilfen fuer die Tests
    def halten(self, ticker, menge, einstand, kurs=None):
        self.pos[ticker] = [menge, einstand]
        self.kurs[ticker] = einstand if kurs is None else kurs

    def verkaeufe(self):
        return [o for o in self.gesendet if o[0] == "MARKET" and o[2] < 0]

    def kaeufe(self):
        return [o for o in self.gesendet if o[2] > 0]

    def stop_ausloesen(self, ticker, kurs):
        """Der Broker-Stop loest aus und wird zu `kurs` ausgefuehrt."""
        order = next(o for o in self.offen if o["ticker"] == ticker and o["type"] == "STOP")
        self._ausfuehren(order, kurs)
        return order

    def boerse_oeffnet(self, kurs):
        """Wartende Marktorders werden zum Eroeffnungskurs ausgefuehrt."""
        self.boerse_offen = True
        for order in [o for o in self.offen if o["type"] == "MARKET"]:
            self._ausfuehren(order, kurs)

    def limit_nachtraeglich_fuellen(self, ticker):
        order = next(o for o in self.offen if o["ticker"] == ticker and o["type"] == "LIMIT")
        self._ausfuehren(order, order["limitPrice"])

    # ---------------------------------------------------------------- innen
    def _pruefe_fehler(self, name):
        plan = self.fehler.get(name)
        if plan:
            exc = plan.pop(0)
            if exc is not None:
                raise exc

    def _reserviert(self, ticker):
        return sum(o["quantity"] for o in self.offen if o["ticker"] == ticker and o["side"] == "SELL")

    def _ausfuehren(self, order, kurs):
        if order in self.offen:
            self.offen.remove(order)
        t, q = order["ticker"], order["quantity"] * (1 if order["side"] == "BUY" else -1)
        menge, einstand = self.pos.get(t, [0.0, 0.0])
        neu = round(menge + q, 6)
        if neu > 0:
            self.pos[t] = [neu, (menge * einstand + q * kurs) / neu if q > 0 else einstand]
        else:
            self.pos.pop(t, None)
        order.update(status="FILLED", filledQuantity=order["quantity"])
        self.historie.insert(0, {"order": order, "fill": {"price": kurs, "quantity": q, "filledAt": iso()}})

    def _neu(self, art, ticker, menge, **mehr):
        self._pruefe_fehler(f"place_{art.lower()}_order")
        self.gesendet.append((art, ticker, menge))
        for o in [o for o in self.offen if o["status"] == "CANCELLING"]:
            o["rest"] -= 1
            if o["rest"] <= 0:
                self.offen.remove(o)
        if menge < 0 and -menge > self.pos.get(ticker, [0.0])[0] - self._reserviert(ticker) + 1e-9:
            raise Trading212ApiError("Trading212-API-Fehler 400: {'code': 'SellingEquityNotOwned', "
                                     "'clarification': 'selling-equity-not-owned'}", 400)
        order = {"id": next(self._id), "ticker": ticker, "quantity": abs(menge), "type": art,
                 "side": "SELL" if menge < 0 else "BUY", "status": "NEW", "createdAt": iso(), **mehr}
        if (art == "MARKET" and self.boerse_offen) or (art == "LIMIT" and self.limit_fuellt):
            self._ausfuehren(order, self.fill_kurs.get(ticker, mehr.get("limitPrice", self.kurs.get(ticker, 100.0))))
        else:
            self.offen.append(order)
        if self.nach_order:
            self.nach_order(order)
        return OrderResult(order_id=str(order["id"]), status=order["status"], raw=order)

    # ---------------------------------------------------------------- Schnittstelle wie Trading212Client
    def place_market_order(self, ticker, menge):
        return self._neu("MARKET", ticker, menge)

    def place_limit_order(self, ticker, menge, limit_price, time_validity="DAY"):
        return self._neu("LIMIT", ticker, menge, limitPrice=limit_price)

    def place_stop_order(self, ticker, menge, stop_price, time_validity="GOOD_TILL_CANCEL"):
        return self._neu("STOP", ticker, menge, stopPrice=stop_price)

    def cancel_order(self, order_id):
        self._pruefe_fehler("cancel_order")
        self.storniert.append(str(order_id))
        order = next((o for o in self.offen if str(o["id"]) == str(order_id)), None)
        if order is None:
            raise Trading212ApiError("Trading212-API-Fehler 404 bei DELETE: not found", 404)
        if self.storno_verspaetet > 0:
            order.update(status="CANCELLING", rest=self.storno_verspaetet)
        else:
            self.offen.remove(order)
        self.historie.insert(0, {"order": {**order, "status": "CANCELLED", "filledQuantity": 0.0}})      # steht dort sofort (gemessen)

    def get_open_orders(self):
        self._pruefe_fehler("get_open_orders")
        return [dict(o) for o in self.offen]

    def get_order_history(self, limit=20, cursor=None):
        self._pruefe_fehler("get_order_history")
        return {"items": self.historie[:limit], "nextPagePath": None}

    def get_portfolio(self):
        self._pruefe_fehler("get_portfolio")
        return [Position(ticker=t, quantity=m, average_price=e, current_price=self.kurs.get(t, e), ppl=0.0, raw={})
                for t, (m, e) in self.pos.items()]

    def get_position(self, ticker):
        self._pruefe_fehler("get_position")
        return next((p for p in self.get_portfolio() if p.ticker == ticker), None)

    def get_account_info(self):
        return {"id": 1, "currencyCode": "EUR"}

    def get_account_cash(self):
        self._pruefe_fehler("get_account_cash")
        return AccountCash(free=self.bar, total=self.bar, invested=0.0, ppl=0.0, result=0.0, raw={})

    def get_instrument_metadata(self, ticker, **k):
        return {"ticker": ticker, "currencyCode": self.waehrung, "minTradeQuantity": 0.01}

    def get_account_currency(self):
        return "EUR"

    def is_fx_trade(self, ticker):
        return self.waehrung != "EUR"

    def get_min_trade_quantity(self, ticker):
        return 0.01

    def unverkaeuflich(self, ticker, menge):
        return False                                     # dieser Broker nimmt jede Stueckzahl an

    def known_tickers(self):
        return None
