"""
Trading212 Public-API-Client (Equity / Invest-Konto, KEIN CFD).

Basiert auf der offiziellen Doku: https://docs.trading212.com/api
Wichtige Eckpunkte (Stand der Recherche – die Beta-API kann sich ändern,
im Zweifel die aktuelle Doku prüfen!):
  - Base-URLs: https://demo.trading212.com/api/v0 (Practice) /
               https://live.trading212.com/api/v0 (Live)
  - Auth: HTTP Basic Auth mit "API_KEY:API_SECRET" (Base64-kodiert)
  - Unterstützt werden nur "Invest"- und "Stocks & Shares ISA"-Konten,
    keine CFD-Konten, kein Leerverkauf (Short).
  - Ticker-Format: z.B. "AAPL_US_EQ"
  - Die API liefert KEINE historischen Kerzendaten -> dafür yfinance (siehe market_data.py)

Alle Methoden werfen bei HTTP-Fehlern eine Trading212ApiError mit Klartext-Meldung.
"""
from __future__ import annotations

import base64
import logging
import time
from dataclasses import dataclass
from typing import Any, Optional

import httpx

logger = logging.getLogger("t212_client")


class Trading212ApiError(RuntimeError):
    def __init__(self, message: str, status_code: Optional[int] = None, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


@dataclass
class AccountCash:
    free: float
    total: float
    invested: float
    ppl: float          # unrealisierter Gewinn/Verlust offener Positionen
    result: float        # realisierter Tages-P&L (falls von der API geliefert)
    raw: dict


@dataclass
class Position:
    ticker: str
    quantity: float
    average_price: float
    current_price: float
    ppl: float
    raw: dict


@dataclass
class OrderResult:
    order_id: Optional[str]
    status: str
    raw: dict


class Trading212Client:
    """Dünner, robuster Wrapper um die Trading212 Equity-API."""

    def __init__(self, api_key: str, api_secret: str, base_url: str, timeout: float = 15.0):
        if not api_key or not api_secret:
            raise ValueError("T212 API-Key und API-Secret müssen gesetzt sein (.env prüfen).")
        credentials = f"{api_key}:{api_secret}".encode("utf-8")
        auth_header = base64.b64encode(credentials).decode("ascii")
        self._headers = {
            "Authorization": f"Basic {auth_header}",
            "Content-Type": "application/json",
        }
        self._base_url = base_url.rstrip("/")
        self._client = httpx.Client(base_url=self._base_url, headers=self._headers, timeout=timeout)
        # Cache fuer Instrumenten-Metadaten (u.a. minTradeQuantity) - aendert sich praktisch
        # nie waehrend eines Bot-Laufs, daher nicht bei jeder Order neu abfragen.
        self._instruments_cache: dict[str, dict] | None = None
        self._instruments_cache_ts: float = 0.0
        self._account_currency: Optional[str] = None
        self._last_call: dict[str, float] = {}

    # -- internes Request-Handling mit einfachem Retry bei Rate-Limits (HTTP 429) --
    def _request(self, method: str, path: str, *, params: dict | None = None,
                 json_body: dict | None = None, max_retries: int = 3) -> Any:
        last_exc: Exception | None = None
        # Mindestabstand je GET-Endpunkt (T212: cash 1 Aufruf/2 s, portfolio 1/5 s, sonst 1/1 s)
        if method.upper() == "GET":
            gap = 2.2 if path.endswith("/account/cash") else 5.2 if path.endswith("/portfolio") else 1.1
            last = self._last_call.get(path, 0.0)
            now = time.monotonic()
            if now - last < gap:
                time.sleep(gap - (now - last))
            self._last_call[path] = time.monotonic()
        for attempt in range(max_retries):
            try:
                resp = self._client.request(method, path, params=params, json=json_body)
            except httpx.HTTPError as exc:
                last_exc = exc
                time.sleep(1.5 * (attempt + 1))
                continue

            if resp.status_code == 429:
                reset = resp.headers.get("x-ratelimit-reset", "")
                try:
                    val = float(reset)
                    # Trading212 liefert hier einen Unix-Zeitstempel, keine Sekunden
                    wait_s = (val - time.time()) if val > 1e9 else val
                except (TypeError, ValueError):
                    wait_s = 2.0
                wait_s = min(max(wait_s, 1.0), 15.0) + 0.5
                logger.warning("Rate-Limit erreicht (%s), warte %.1fs ...", path, wait_s)
                time.sleep(wait_s)
                continue

            if resp.status_code >= 400:
                try:
                    payload = resp.json()
                except Exception:
                    payload = resp.text
                raise Trading212ApiError(
                    f"Trading212-API-Fehler {resp.status_code} bei {method} {path}: {payload}",
                    status_code=resp.status_code,
                    payload=payload,
                )

            if resp.status_code == 204 or not resp.content:
                return None
            return resp.json()

        raise Trading212ApiError(f"Request fehlgeschlagen nach {max_retries} Versuchen: {last_exc}")

    def close(self) -> None:
        self._client.close()

    # ------------------------------------------------------------------
    # Account
    # ------------------------------------------------------------------
    def get_account_cash(self) -> AccountCash:
        data = self._request("GET", "/equity/account/cash") or {}
        return AccountCash(
            free=float(data.get("free", 0.0)),
            total=float(data.get("total", 0.0)),
            invested=float(data.get("invested", 0.0)),
            ppl=float(data.get("ppl", 0.0)),
            result=float(data.get("result", 0.0)),
            raw=data,
        )

    def get_account_info(self) -> dict:
        return self._request("GET", "/equity/account/info") or {}

    # ------------------------------------------------------------------
    # Portfolio / Positionen
    # ------------------------------------------------------------------
    def get_portfolio(self) -> list[Position]:
        data = self._request("GET", "/equity/portfolio") or []
        positions = []
        for item in data:
            positions.append(Position(
                ticker=item.get("ticker", ""),
                quantity=float(item.get("quantity", 0.0)),
                average_price=float(item.get("averagePrice", 0.0)),
                current_price=float(item.get("currentPrice", 0.0)),
                ppl=float(item.get("ppl", 0.0)),
                raw=item,
            ))
        return positions

    def get_position(self, ticker: str) -> Optional[Position]:
        for p in self.get_portfolio():
            if p.ticker == ticker:
                return p
        return None

    # ------------------------------------------------------------------
    # Instrumente (Metadaten – u.a. zum Prüfen/Suchen gültiger Ticker)
    # ------------------------------------------------------------------
    def get_instruments(self) -> list[dict]:
        return self._request("GET", "/equity/metadata/instruments") or []

    def get_instrument_metadata(self, ticker: str, *, max_age_seconds: float = 3600.0) -> Optional[dict]:
        """Liefert die Metadaten (u.a. minTradeQuantity/maxOpenQuantity) fuer einen Ticker.
        Die komplette Instrumentenliste wird gecacht (aendert sich praktisch nie waehrend
        eines Bot-Laufs) und nur alle `max_age_seconds` neu von der API geholt."""
        now = time.time()
        if self._instruments_cache is None or (now - self._instruments_cache_ts) > max_age_seconds:
            try:
                instruments = self.get_instruments()
                self._instruments_cache = {i.get("ticker"): i for i in instruments}
                self._instruments_cache_ts = now
            except Trading212ApiError:
                logger.warning(
                    "Konnte Instrumenten-Metadaten nicht aktualisieren, nutze ggf. alten Cache.",
                    exc_info=True,
                )
                if self._instruments_cache is None:
                    return None
        return self._instruments_cache.get(ticker)

    def known_tickers(self) -> Optional[set]:
        """Alle bei Trading212 handelbaren Ticker (aus dem gecachten Instrumentenverzeichnis).
        None, wenn das Verzeichnis nicht geladen werden konnte. Nutzt den vorhandenen Cache, damit
        das Rate-Limit des Instrumenten-Endpunkts nicht unnoetig belastet wird."""
        self.get_instrument_metadata("")  # laedt/aktualisiert den Cache bei Bedarf
        if not self._instruments_cache:
            return None
        return set(self._instruments_cache.keys())

    def get_min_trade_quantity(self, ticker: str) -> float:
        """Kleinste handelbare Stueckzahl / Mengen-Schrittgroesse fuer ein Instrument.

        Trading212 lehnt Kauf-/Verkaufsorders mit zu vielen Nachkommastellen mit dem Fehler
        'quantity-precision-mismatch' ab - und zwar pro Instrument unterschiedlich (manche
        Aktien erlauben z.B. nur 4 Nachkommastellen, andere 5 oder nur ganze Stueck). Die
        von Trading212 gelieferte minTradeQuantity gibt genau diese Schrittgroesse vor.
        Fallback, falls keine Metadaten verfuegbar sind (z.B. Netzwerkfehler oder Ticker
        nicht in der lokal gecachten Instrumentenliste gefunden): 1.0 (ganze Stueck) - das
        ist der einzige Wert, der garantiert fuer JEDES Instrument ein gueltiges Vielfaches
        ist, egal wie fein/grob die tatsaechlich erlaubte Praezision ist (0.0001 waere z.B.
        falsch fuer ein Instrument, das nur ganze Stuecke oder nur 2 Nachkommastellen
        erlaubt). Konsequenz im Fallback-Fall: die Positionsgroesse wird ggf. auf 0
        abgerundet und der Trade faellt aus - das ist beabsichtigt und sicherer als ein
        von Trading212 abgelehnter 'quantity-precision-mismatch'-Order-Versuch."""
        info = self.get_instrument_metadata(ticker)
        if info:
            raw = info.get("minTradeQuantity")
            try:
                value = float(raw)
                if value > 0:
                    return value
            except (TypeError, ValueError):
                pass
        logger.warning("Keine minTradeQuantity fuer %s gefunden, nutze sicheren Fallback 1.0 (ganze Stueck).", ticker)
        return 1.0

    def get_account_currency(self) -> str:
        """Kontowaehrung (ISO 4217, z.B. 'EUR'), gecacht - aendert sich praktisch nie.
        Fallback bei Fehler: 'EUR' (Kontostand wird im Dashboard in Euro angezeigt)."""
        if self._account_currency is None:
            try:
                info = self.get_account_info()
                currency = (info.get("currencyCode") or "").upper()
                self._account_currency = currency or "EUR"
            except Trading212ApiError:
                logger.warning("Konnte Kontowaehrung nicht ermitteln, nutze Fallback EUR.", exc_info=True)
                self._account_currency = "EUR"
        return self._account_currency

    def is_fx_trade(self, ticker: str) -> bool:
        """True, wenn das Instrument in einer anderen Waehrung als das Konto notiert ist.
        In dem Fall berechnet Trading212 pro Trade-Bein (Kauf UND Verkauf) eine FX-Gebuehr
        von 0,15% (Stand 2026, siehe Trading212-Hilfecenter). Bei Unsicherheit (Metadaten
        nicht ermittelbar) wird sicherheitshalber von einem FX-Trade ausgegangen, damit
        Kosten eher ueber- als unterschaetzt werden."""
        try:
            info = self.get_instrument_metadata(ticker)
            instrument_currency = (info.get("currencyCode") if info else None) or ""
            instrument_currency = instrument_currency.upper()
            if not instrument_currency:
                return True
            return instrument_currency != self.get_account_currency()
        except Exception:
            logger.warning("Konnte Waehrung fuer %s nicht ermitteln, gehe sicherheitshalber von FX-Gebuehr aus.",
                            ticker, exc_info=True)
            return True

    # ------------------------------------------------------------------
    # Orders
    # ------------------------------------------------------------------
    def place_market_order(self, ticker: str, quantity: float) -> OrderResult:
        """quantity > 0 = Kauf (Long-Einstieg), quantity < 0 = Verkauf (Ausstieg)."""
        body = {"ticker": ticker, "quantity": round(quantity, 6)}
        data = self._request("POST", "/equity/orders/market", json_body=body) or {}
        return OrderResult(order_id=str(data.get("id")) if data.get("id") is not None else None,
                            status=data.get("status", "UNKNOWN"), raw=data)

    def place_limit_order(self, ticker: str, quantity: float, limit_price: float,
                           time_validity: str = "DAY") -> OrderResult:
        body = {
            "ticker": ticker,
            "quantity": round(quantity, 6),
            "limitPrice": round(limit_price, 4),
            "timeValidity": time_validity,
        }
        data = self._request("POST", "/equity/orders/limit", json_body=body) or {}
        return OrderResult(order_id=str(data.get("id")) if data.get("id") is not None else None,
                            status=data.get("status", "UNKNOWN"), raw=data)

    def place_stop_order(self, ticker: str, quantity: float, stop_price: float,
                         time_validity: str = "GOOD_TILL_CANCEL") -> OrderResult:
        """Stop-Order (loest bei Erreichen des Stop-Preises eine Market-Order aus).
        quantity < 0 = Verkaufs-Stop (Stop-Loss einer Long-Position)."""
        body = {"ticker": ticker, "quantity": round(quantity, 6), "stopPrice": round(stop_price, 4),
                "timeValidity": time_validity}
        data = self._request("POST", "/equity/orders/stop", json_body=body) or {}
        return OrderResult(order_id=str(data.get("id")) if data.get("id") is not None else None,
                           status=data.get("status", "UNKNOWN"), raw=data)

    def cancel_order(self, order_id: str) -> None:
        self._request("DELETE", f"/equity/orders/{order_id}")

    def get_open_orders(self) -> list[dict]:
        return self._request("GET", "/equity/orders") or []

    def get_order_history(self, limit: int = 20, cursor: Optional[str] = None) -> dict:
        params: dict[str, Any] = {"limit": min(limit, 50)}
        if cursor:
            params["cursor"] = cursor
        return self._request("GET", "/equity/history/orders", params=params) or {}
