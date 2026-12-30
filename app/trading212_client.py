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
import hashlib
import logging
import math
import re
import time
from datetime import datetime, timezone
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Collection, Optional

import httpx

from app import state_file

logger = logging.getLogger("t212_client")


class Trading212ApiError(RuntimeError):
    def __init__(self, message: str, status_code: Optional[int] = None, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


class OrderStatusUnknownError(Trading212ApiError):
    """Eine Order wurde gesendet, aber es ist UNKLAR, ob sie beim Broker angekommen ist.

    Wer diesen Fehler bekommt, darf dieselbe Order NICHT noch einmal senden (auch nicht als
    andere Order-Art), sonst kann sie doppelt im Markt liegen. Ein Mensch muss bei Trading 212
    nachsehen. Weil es eine Unterklasse von Trading212ApiError ist, fangen alle bisherigen
    `except Trading212ApiError`-Stellen ihn weiterhin ab: der Bot stuerzt also nicht ab."""


class OrderNotSentError(Trading212ApiError):
    """Eine Order ist SICHER NICHT beim Broker angelegt worden: Die Verbindung kam gar nicht erst zustande,
    oder der Broker hat wegen zu vieler Anfragen (HTTP 429) abgelehnt. Ein spaeterer neuer Versuch ist sicher."""


class _AntwortUnklar(Exception):
    """Nur intern: Eine Order-Anfrage ist rausgegangen, die Antwort fehlt, ist unlesbar oder ein Serverfehler (408, 5xx).
    Dann weiss niemand, ob der Broker die Order angelegt hat. Wird in `_place_order` behandelt."""


class _NichtGesendet(Exception):
    """Nur intern: Die Verbindung zum Broker kam nie zustande (httpx.ConnectError). Die Order ist also nie
    rausgegangen, ein zweites Senden ist sicher. Wird in `_place_order` behandelt."""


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
    menge: float = 0.0   # wirklich gesendete Stueckzahl mit Vorzeichen. Kann kleiner sein als verlangt (siehe _place_order)


@dataclass
class OrderAusgang:
    """Was laut Order-Historie aus einer Order geworden ist (siehe order_ausgang)."""
    order_id: str
    menge: float        # ausgefuehrte Stueck. 0 = storniert oder abgelehnt, also sicher nichts gekauft oder verkauft
    eintrag: dict       # Rohdaten, z. B. fuer den Ausfuehrungskurs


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
        self.server = httpx.URL(self._base_url).host      # demo.trading212.com oder live.trading212.com
        self.schluessel = hashlib.sha256(f"{self.server}|{api_key}".encode()).hexdigest()[:16]      # nur ein Fingerabdruck (siehe BotEngine._konto_passt)
        self._client = httpx.Client(base_url=self._base_url, headers=self._headers, timeout=timeout)
        # Cache fuer Instrumenten-Metadaten (u.a. minTradeQuantity) - aendert sich praktisch
        # nie waehrend eines Bot-Laufs, daher nicht bei jeder Order neu abfragen.
        self._instruments_cache: dict[str, dict] | None = None
        self._instruments_cache_ts: float = 0.0
        self._account_currency: Optional[str] = None
        self._last_call: dict[str, float] = {}
        self.uhr_abstand: Optional[float] = None      # so viele Sekunden geht dieser Rechner nach (+) oder vor (-), siehe _uhr_vergleichen
        self._pfad: dict[str, str] = {}      # welcher Pfad zuletzt geantwortet hat (siehe _abfrage)
        # Gelernte Nachkommastellen je Titel (siehe erlaubte_stellen). Die Datei setzt BotEngine: data/stueckelung.json.
        self.stueckelung_datei: Optional[Path] = None      # None = nur im Speicher
        self._stellen: Optional[dict[str, int]] = None
        self._vergeben: set[str] = set()      # IDs aller Orders, die dieser Client gesendet hat (siehe _find_sent_order)

    # Wie lange nach einer verlorenen Order-Antwort gewartet wird, bevor wir beim Broker nachsehen.
    # Grund: Eine gerade angelegte Order taucht evtl. erst nach ein, zwei Sekunden in den Listen auf.
    ORDER_CHECK_WAIT_S = 3.0
    # Zeitfenster rueckwaerts ab dem ersten Sendeversuch, in dem eine gefundene Order als "unsere" zaehlt.
    # Grosszuegig, weil die Uhr des Rechners und die des Brokers etwas auseinanderliegen koennen.
    ORDER_MATCH_WINDOW_S = 120.0

    # -- internes Request-Handling mit einfachem Retry bei Rate-Limits (HTTP 429) --
    def _request(self, method: str, path: str, *, params: dict | None = None,
                 json_body: dict | None = None, max_retries: int = 3, is_order: bool = False) -> Any:
        """Schickt eine Anfrage an Trading 212 und gibt die Antwort (JSON) zurueck.

        Wiederholungen:
        - HTTP 429 (Rate-Limit): Der Broker hat die Anfrage abgelehnt, also ist nichts passiert.
          Warten und erneut senden ist hier immer sicher, auch bei Orders.
        - Verbindungsfehler (z. B. Timeout): Bei Abfragen (GET) und Stornos (DELETE) wird wiederholt.
          Bei Orders (is_order=True) NICHT: Die Order kann trotzdem angekommen sein. Dann wird
          `_AntwortUnklar` geworfen und `_place_order` sieht beim Broker nach.
          Ausnahme: Kam die Verbindung nie zustande (httpx.ConnectError), ging nichts raus -> `_NichtGesendet`.
          Dauerte schon der Verbindungsaufbau zu lange, ging auch nichts raus -> `OrderNotSentError`.
        - Serverfehler (408, 5xx): Nur Stornos werden wiederholt, denn zweimal stornieren schadet nicht.
        """
        last_exc: Exception | None = None
        # Mindestabstand je GET-Endpunkt (T212: cash 1 Aufruf/2 s, Kontostand neu, Positionen und offene Orders 1/5 s, sonst 1/1 s)
        if method.upper() == "GET":
            gap = (2.2 if path.endswith("/account/cash")
                   else 5.2 if path.endswith(("/portfolio", "/positions", "/account/summary", "/equity/orders")) else 1.1)
            last = self._last_call.get(path, 0.0)
            now = time.monotonic()
            if now - last < gap:
                time.sleep(gap - (now - last))
            self._last_call[path] = time.monotonic()
        for attempt in range(max_retries):
            try:
                resp = self._client.request(method, path, params=params, json=json_body)
            except httpx.HTTPError as exc:
                if is_order and isinstance(exc, httpx.ConnectError):
                    raise _NichtGesendet(f"{type(exc).__name__}: {exc}") from exc
                if is_order and isinstance(exc, (httpx.ConnectTimeout, httpx.PoolTimeout)):
                    raise OrderNotSentError(f"keine Verbindung zu Trading 212, nichts gesendet ({type(exc).__name__})") from exc
                if is_order:
                    # Nicht blind wiederholen: Die Order kann beim Broker angekommen sein,
                    # nur die Antwort ging verloren. Pruefung uebernimmt _place_order.
                    raise _AntwortUnklar(f"{type(exc).__name__}: {exc}") from exc
                last_exc = exc
                time.sleep(1.5 * (attempt + 1))
                continue
            self._uhr_vergleichen(resp)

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

            if is_order and (resp.status_code == 408 or resp.status_code >= 500):
                # Serverfehler (z. B. 502/504 Gateway-Timeout) oder 408 "Timed-out" (laut API-Doku bei jeder Order
                # moeglich): Auch hier kann die Order angekommen sein.
                raise _AntwortUnklar(f"HTTP {resp.status_code}")

            if method.upper() == "DELETE" and (resp.status_code == 408 or resp.status_code >= 500) and attempt + 1 < max_retries:
                time.sleep(1.5 * (attempt + 1))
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
            try:
                return resp.json()
            except ValueError as exc:
                if is_order:   # Der Broker hat "ok" gesagt, aber die Antwort ist unlesbar: Order liegt vermutlich dort
                    raise _AntwortUnklar(f"Antwort nicht lesbar: {exc}") from exc
                raise

        if is_order:   # hier kommt eine Order nur nach lauter 429-Antworten an: sicher nicht angelegt
            raise OrderNotSentError(f"Order nicht angenommen: {max_retries}x Rate-Limit (HTTP 429)", status_code=429)
        raise Trading212ApiError(f"Request fehlgeschlagen nach {max_retries} Versuchen: {last_exc}")

    def _uhr_vergleichen(self, resp: httpx.Response) -> None:
        """In jeder Antwort steht die Uhrzeit des Servers (Kopfzeile „Date“, gemessen 2026-12-28)."""
        try:
            self.uhr_abstand = parsedate_to_datetime(resp.headers["date"]).timestamp() - time.time()
        except (KeyError, TypeError, ValueError):
            pass                                  # steht nicht dabei: Dann gilt der letzte Vergleich

    # Trading 212 hat diese Abfragen umbenannt. Am 2026-12-27 antworteten beide Fassungen, die Doku nennt nur noch die neue.
    NEUER_PFAD = {"/equity/portfolio": "/equity/positions", "/equity/account/cash": "/equity/account/summary",
                  "/equity/account/info": "/equity/account/summary"}

    def _abfrage(self, alt: str) -> Any:
        """Fragt den alten Pfad. Gibt es ihn nicht mehr (HTTP 404 oder 410), dann den neuen. Welcher geantwortet hat, wird gemerkt
        und beim naechsten Mal zuerst gefragt. Jeder andere Fehler geht unveraendert an den Aufrufer."""
        erst = self._pfad.get(alt, alt)
        try:
            return self._request("GET", erst)
        except Trading212ApiError as exc:
            if exc.status_code not in (404, 410):
                raise
        dann = self.NEUER_PFAD[alt] if erst == alt else alt
        data = self._request("GET", dann)
        logger.warning("%s gibt es bei Trading 212 nicht mehr, ab jetzt %s.", erst, dann)
        self._pfad[alt] = dann
        return data

    def close(self) -> None:
        self._client.close()

    # ------------------------------------------------------------------
    # Account
    # ------------------------------------------------------------------
    def get_account_cash(self) -> AccountCash:
        """Kontostand. Fehlt das freie Geld oder der Gesamtwert (leere oder halbe Antwort), gibt es einen Fehler statt einer Null:
        Mit 0 Euro Bargeld hielte der ETF-Modus seinen Anteil fuer doppelt so gross und wuerde verkaufen."""
        data = self._abfrage("/equity/account/cash") or {}
        if not isinstance(data, dict):
            raise Trading212ApiError(f"Kontostand in unbekanntem Format: {str(data)[:200]}")
        werte = data
        if isinstance(data.get("cash"), dict):      # neue Fassung
            depot = data.get("investments") or {}
            werte = {"free": data["cash"].get("availableToTrade"), "total": data.get("totalValue"), "invested": depot.get("totalCost"),
                     "ppl": depot.get("unrealizedProfitLoss"), "result": depot.get("realizedProfitLoss")}
        if zahl(werte.get("free")) is None or zahl(werte.get("total")) is None:
            raise Trading212ApiError("Kontostand unvollstaendig: freies Geld oder Gesamtwert fehlt")
        return AccountCash(raw=data, **{feld: zahl(werte.get(feld)) or 0.0 for feld in ("free", "total", "invested", "ppl", "result")})

    def get_account_info(self) -> dict:
        """Kontonummer und Waehrung. Die Waehrung merkt er sich fuer get_account_currency: Diese Abfrage ist nur alle 30 Sekunden erlaubt."""
        data = self._abfrage("/equity/account/info") or {}
        info = data if "currencyCode" in data else {**data, "currencyCode": data.get("currency")}      # neue Fassung: "currency"
        self._account_currency = str(info["currencyCode"] or "").upper() or self._account_currency
        return info

    # ------------------------------------------------------------------
    # Portfolio / Positionen
    # ------------------------------------------------------------------
    def get_portfolio(self) -> list[Position]:
        """Alle Positionen im Depot. Ist die Antwort leer oder unlesbar, gibt es einen Fehler statt einer leeren Liste:
        Sonst hielte der Bot seine Position fuer verkauft und wuerde sie nicht mehr verwalten."""
        data = self._abfrage("/equity/portfolio")
        if not isinstance(data, list):
            raise Trading212ApiError(f"Positionen in unbekanntem Format: {str(data)[:200]}")
        positions = []
        for item in data:
            ticker = item.get("ticker") or (item.get("instrument") or {}).get("ticker")      # neue Fassung: unter "instrument"
            menge = zahl(item.get("quantity"))
            if not ticker or menge is None:
                raise Trading212ApiError(f"Position ohne Titel oder Stueckzahl: {str(item)[:200]}")
            wirkung = item.get("walletImpact") or {}
            positions.append(Position(
                ticker=ticker,
                quantity=menge,
                average_price=zahl(item.get("averagePrice", item.get("averagePricePaid"))) or 0.0,
                current_price=zahl(item.get("currentPrice")) or 0.0,
                ppl=zahl(item.get("ppl", wirkung.get("unrealizedProfitLoss"))) or 0.0,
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

    STELLEN_UNBEKANNT = 2
    # Am Uebungskonto gemessen (2026-12-27). Beim Nasdaq-ETF (rund 1.500 Euro je Stueck) waeren 0,01 Stueck schon 15 Euro.
    STELLEN_GEMESSEN = {"SXRVd_EQ": 5, "AAPL_US_EQ": 4, "SXR8d_EQ": 4, "EQQQm_EQ": 4, "XNASd_EQ": 3}

    def erlaubte_stellen(self, ticker: str) -> int:
        """So viele Nachkommastellen darf die Stueckzahl dieses Titels haben. Trading 212 nennt die Zahl nicht vorab, sondern nur
        im Fehler, wenn eine Order zu genau war. _place_order lernt sie daraus und merkt sie in data/stueckelung.json. Das
        Gelernte geht vor. Sonst gilt STELLEN_GEMESSEN, und wenn der Titel dort fehlt: 2 (0,01 Stueck)."""
        if self._stellen is None:
            inhalt = state_file.lesen(self.stueckelung_datei)[1] if self.stueckelung_datei else {}
            self._stellen = {tk: n for tk, n in inhalt.items() if type(n) is int and 0 <= n <= 8}      # Unlesbares neu lernen
        return self._stellen.get(ticker, self.STELLEN_GEMESSEN.get(ticker, self.STELLEN_UNBEKANNT))

    def menge_abrunden(self, ticker: str, menge: float) -> float:
        """Stueckzahl auf die erlaubten Stellen ABrunden (Richtung null, das Vorzeichen bleibt)."""
        return _abrunden(menge, self.erlaubte_stellen(ticker))

    def unverkaeuflich(self, ticker: str, menge: float) -> bool:
        """So wenig, dass Trading 212 keine Order dafuer annimmt? Das gibt es nach einem Aktiensplit: Dann hat die Stueckzahl oft mehr Stellen als
        erlaubt. True nur, wenn die erlaubten Stellen feststehen (aus einer Ablehnung gelernt oder gemessen). Sonst lohnt ein Versuch."""
        stellen = self.erlaubte_stellen(ticker)
        return (ticker in (self._stellen or {}) or ticker in self.STELLEN_GEMESSEN) and not _abrunden(menge, stellen)

    def _stellen_lernen(self, ticker: str, gesendet: float, fehler: Trading212ApiError) -> int:
        """Liest die erlaubten Stellen aus der Ablehnung ("invalid quantity precision 5"). Steht dort keine brauchbare Zahl,
        gilt eine Stelle weniger als gesendet."""
        bisher = max(0, -Decimal(repr(gesendet)).normalize().as_tuple().exponent)
        treffer = re.search(r"invalid quantity precision (\d+)", str(fehler))
        stellen = int(treffer[1]) if treffer and int(treffer[1]) < bisher else max(bisher - 1, 0)
        self.erlaubte_stellen(ticker)      # laedt die Datei, falls noch nicht geschehen
        self._stellen[ticker] = stellen
        logger.warning("%s: Trading 212 erlaubt %d Nachkommastellen bei der Stueckzahl (gesendet waren %d).", ticker, stellen, bisher)
        if self.stueckelung_datei:
            try:
                state_file.schreiben(self.stueckelung_datei, self._stellen, mit_sicherung=False)
            except Exception:
                logger.warning("stueckelung.json nicht schreibbar - gilt nur bis zum Neustart.", exc_info=True)
        return stellen

    def get_min_trade_quantity(self, ticker: str) -> float:
        """Schrittweite der Stueckzahl fuer einen Titel, z. B. 0.01.

        Frueher stand sie als minTradeQuantity in den Instrumentendaten. Seit Dezember 2026 fehlt das Feld bei allen Titeln.
        Dann gilt, was der Bot aus frueheren Ablehnungen gelernt hat, sonst 0,01 (siehe erlaubte_stellen). Ist das fuer einen
        Titel noch zu genau, lehnt der Broker die Order ab, und _place_order sendet sie abgerundet noch einmal."""
        wert = zahl((self.get_instrument_metadata(ticker) or {}).get("minTradeQuantity"))
        return wert if wert and wert > 0 else 10.0 ** -self.erlaubte_stellen(ticker)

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
        return self._place_order("MARKET", "/equity/orders/market", body)

    def place_limit_order(self, ticker: str, quantity: float, limit_price: float,
                           time_validity: str = "DAY") -> OrderResult:
        body = {
            "ticker": ticker,
            "quantity": round(quantity, 6),
            "limitPrice": round(limit_price, 4),
            "timeValidity": time_validity,
        }
        return self._place_order("LIMIT", "/equity/orders/limit", body)

    def place_stop_order(self, ticker: str, quantity: float, stop_price: float,
                         time_validity: str = "GOOD_TILL_CANCEL") -> OrderResult:
        """Stop-Order (loest bei Erreichen des Stop-Preises eine Market-Order aus).
        quantity < 0 = Verkaufs-Stop (Stop-Loss einer Long-Position)."""
        body = {"ticker": ticker, "quantity": round(quantity, 6), "stopPrice": round(stop_price, 4),
                "timeValidity": time_validity}
        return self._place_order("STOP", "/equity/orders/stop", body)

    # ------------------------------------------------------------------
    # Schutz gegen doppelte Orders
    # ------------------------------------------------------------------
    # Hintergrund: Trading 212 erkennt eine wiederholte Order-Anfrage nicht als Wiederholung
    # (Order-Anfragen sind laut API-Doku nicht "idempotent"). Geht nach dem Senden die Antwort
    # verloren (Timeout, Netz weg, Serverfehler), kann die Order trotzdem angelegt worden sein.
    # Einfach nochmal senden waere dann eine ZWEITE Order mit echtem Geld.
    #
    # Regel (Review Dilara 2026-12-18): Eine Order geht hoechstens EINMAL raus.
    #   1. Order senden. Kommt eine Antwort mit Order-ID: fertig.
    #   2. Keine/kaputte Antwort: kurz warten, dann beim Broker nachsehen (offene Orders, Order-Historie).
    #      - gefunden  -> diese Order zurueckgeben.
    #      - sonst     -> OrderStatusUnknownError. Auch "nicht gefunden" reicht NICHT fuer ein zweites Senden,
    #                     denn eine ausgefuehrte Order kann in den Listen verspaetet auftauchen.
    #   Zwei Ausnahmen, beide ohne Risiko fuer eine doppelte Order, je genau ein zweiter Versuch:
    #   Kam die Verbindung nie zustande (ConnectError), ist nichts rausgegangen. Danach OrderNotSentError.
    #   Hatte die Stueckzahl zu viele Nachkommastellen, hat der Broker sie abgelehnt. Dann abgerundet noch einmal.

    def _place_order(self, order_type: str, path: str, body: dict) -> OrderResult:
        """Sendet die Order. OrderResult.menge ist die wirklich gesendete Stueckzahl: Sie ist kleiner als verlangt, wenn der
        Broker weniger Nachkommastellen erlaubt."""
        name = f"{order_type} {body.get('ticker')} x{body.get('quantity')}"
        sent_at = time.time()
        for attempt in (1, 2):
            try:
                data = self._request("POST", path, json_body=body, is_order=True) or {}
                if isinstance(data, dict) and data.get("id") is not None:
                    self._vergeben.add(str(data["id"]))
                    return self._order_result(data, body["quantity"])
                raise _AntwortUnklar("Antwort ohne Order-ID")
            except Trading212ApiError as exc:
                if "quantity-precision-mismatch" not in str(exc):
                    raise
                weniger = _abrunden(body["quantity"], self._stellen_lernen(body["ticker"], body["quantity"], exc))
                if attempt == 2 or not weniger or weniger == body["quantity"]:
                    raise
                body = {**body, "quantity": weniger}
                name = f"{order_type} {body['ticker']} x{weniger}"
                time.sleep(2.0)      # Limit- und Stop-Orders: hoechstens eine je 2 s
            except _NichtGesendet as exc:
                if attempt == 1:
                    logger.warning("Order %s: keine Verbindung (%s), nichts gesendet. Ein zweiter Versuch folgt.", name, exc)
                    time.sleep(self.ORDER_CHECK_WAIT_S)
                    continue
                raise OrderNotSentError(f"Order {name}: keine Verbindung zu Trading 212, nichts gesendet ({exc})") from exc
            except _AntwortUnklar as exc:
                logger.warning("Order %s: Antwort fehlt oder ist unklar (%s). Sehe beim Broker nach ...", name, exc)
                break

        verdict, found = self._find_sent_order(order_type, body, sent_at)
        if verdict == "found":
            logger.warning("Order %s ist trotz fehlender Antwort beim Broker angekommen (Order %s).", name, found.order_id)
            found.menge = body["quantity"]
            self._vergeben.add(str(found.order_id))
            return found
        lage = "beim Broker nicht gefunden" if verdict == "missing" else "beim Broker nicht pruefbar"
        msg = (f"Order {name}: unklar, ob sie bei Trading 212 angekommen ist ({lage}). "
               f"Sie wird NICHT erneut gesendet. Bitte in der Trading-212-App pruefen.")
        logger.error(msg)
        raise OrderStatusUnknownError(msg)

    @staticmethod
    def _order_result(data: dict, menge: float = 0.0) -> OrderResult:
        return OrderResult(order_id=str(data.get("id")) if data.get("id") is not None else None,
                           status=data.get("status", "UNKNOWN"), raw=data, menge=menge)

    def _find_sent_order(self, order_type: str, body: dict, sent_at: float) -> tuple[str, Optional[OrderResult]]:
        """Sucht beim Broker nach der Order, deren Antwort verloren ging.
        Rueckgabe: ("found", Order) | ("missing", None) | ("unclear", None).
        "missing" gibt es nur, wenn BEIDE Listen (offene Orders und Historie) abrufbar waren
        und darin nichts Passendes steht. Bei jedem Zweifel lautet das Ergebnis "unclear".
        Eine Order, die der Bot schon kennt, ist es nicht: Er verkauft die Haelfte, und gleich darauf verkauft der Kill-Switch
        genauso viele Stuecke. Kommt die zweite Order nie an, stuende hier sonst noch einmal die erste."""
        time.sleep(self.ORDER_CHECK_WAIT_S)
        not_before = sent_at - self.ORDER_MATCH_WINDOW_S
        unclear = False

        # a) Offene Orders: Limit- und Stop-Orders liegen hier, solange sie nicht ausgefuehrt sind.
        try:
            open_orders = self.get_open_orders()
        except Exception:
            logger.warning("Offene Orders nicht abrufbar, Order-Status bleibt unklar.", exc_info=True)
            return "unclear", None
        if not isinstance(open_orders, list):
            return "unclear", None
        for item in open_orders:
            if isinstance(item, dict) and str(item.get("id")) in self._vergeben:
                continue
            match = self._order_matches(item, order_type, body, not_before)
            if match == "yes":
                return "found", self._order_result(item)
            if match == "maybe":
                unclear = True

        # b) Order-Historie: Market-Orders (und sofort ausgefuehrte Limit-Orders) stehen nur noch hier.
        try:
            history = self.get_order_history(limit=20)
        except Exception:
            logger.warning("Order-Historie nicht abrufbar, Order-Status bleibt unklar.", exc_info=True)
            return "unclear", None
        items = history.get("items") if isinstance(history, dict) else history
        if items is None and isinstance(history, dict):
            items = history.get("data")
        if not isinstance(items, list):
            logger.warning("Order-Historie in unbekanntem Format, Order-Status bleibt unklar: %s", str(history)[:300])
            return "unclear", None
        for item in items:
            # Die Historie liefert je nach API-Version die Order direkt oder verpackt unter "order".
            order = item.get("order") if isinstance(item, dict) and isinstance(item.get("order"), dict) else item
            if isinstance(order, dict) and str(order.get("id")) in self._vergeben:
                continue
            match = self._order_matches(order, order_type, body, not_before)
            if match == "yes":
                return "found", self._order_result(order)
            if match == "maybe":
                unclear = True

        return ("unclear", None) if unclear else ("missing", None)

    @staticmethod
    def _order_matches(order: Any, order_type: str, body: dict, not_before: float) -> str:
        """Ist `order` (aus einer Broker-Liste) die Order, die wir gesendet haben?
        "yes" = gleicher Ticker, gleiche Art, gleiche Menge, gleicher Preis und nach dem Senden angelegt.
        "maybe" = sieht passend aus, aber die Anlage-Zeit ist nicht lesbar.
        "no" = passt nicht, oder ein Mensch hat sie in der App oder auf der Webseite gesendet."""
        if not isinstance(order, dict) or order.get("ticker") != body.get("ticker") or von_mensch(order):
            return "no"
        if str(order.get("status") or "").upper() in ("CANCELLED", "CANCELLING", "REJECTED"):
            return "no"   # z. B. der gerade ersetzte alte Stop: gleiche Menge, aber nicht mehr aktiv
        typ = str(order.get("type") or "").upper()
        if typ and typ != order_type:
            return "no"
        qty_raw = order.get("quantity", order.get("orderedQuantity"))
        try:
            qty, soll = float(qty_raw), float(body.get("quantity"))
            # Betrag vergleichen: manche Listen zeigen Verkaeufe ohne Minuszeichen.
            if abs(abs(qty) - abs(soll)) > 1e-6:
                return "no"
        except (TypeError, ValueError):
            return "maybe"
        # Preis: Der eben ersetzte alte Stop hat dieselbe Menge. Nennt die Liste keinen Preis, entscheidet der Rest.
        for feld in ("limitPrice", "stopPrice"):
            gesendet, dort = zahl(body.get(feld)), zahl(order.get(feld))
            if gesendet and dort and abs(dort - gesendet) > max(0.005, gesendet * 0.0005):      # etwas Spielraum fuers Runden
                return "no"
        # Richtung: Ein Kauf und kurz danach ein Verkauf derselben Menge duerfen nicht verwechselt werden.
        side = str(order.get("side") or "").upper()          # laut API-Doku "BUY" oder "SELL"
        if side in ("BUY", "SELL"):
            if (side == "SELL") != (soll < 0):
                return "no"
        elif qty < 0 < soll:
            return "no"
        elif soll < 0 < qty:
            return "maybe"                                   # Verkauf gesucht, Richtung in der Liste nicht erkennbar
        created = _angelegt(order)
        if created is None:
            return "maybe"
        return "yes" if created >= not_before else "no"

    def cancel_order(self, order_id: str) -> None:
        """Storniert eine offene Order. Darf bei Verbindungsfehlern wiederholt werden: zweimal stornieren schadet nicht.
        Fehler 404 (entity-not-found) heisst nur "nicht mehr offen": storniert ODER ausgefuehrt. Trading 212 antwortet in
        beiden Faellen gleich (gemessen 2026-12-27). Der Aufrufer muss dann Bestand und Historie ansehen."""
        self._request("DELETE", f"/equity/orders/{order_id}")

    def get_open_orders(self) -> list[dict]:
        return self._request("GET", "/equity/orders") or []

    def get_order_history(self, limit: int = 20, cursor: Optional[str] = None) -> dict:
        params: dict[str, Any] = {"limit": min(limit, 50)}
        if cursor:
            params["cursor"] = cursor
        return self._request("GET", "/equity/history/orders", params=params) or {}


HISTORIE_ANZAHL = 50      # mehr gibt Trading 212 je Abfrage nicht her
# In diesen Zustaenden laeuft eine Order noch. Was bis dahin ausgefuehrt ist, zaehlt erst, wenn sie fertig ist.
LAEUFT_NOCH = {"LOCAL", "UNCONFIRMED", "CONFIRMED", "NEW", "PARTIALLY_FILLED", "REPLACING", "CANCELLING"}
# Diese Arten (fill.type) stehen laut Doku auch in der Order-Historie, gemessen hat es noch niemand: Trading 212 teilt Aktien oder schenkt welche
# dazu. Gehandelt hat dabei niemand. Eine Uebernahme (STOCK_ACQUISITION) steht nicht hier: Danach sind die Aktien weg wie nach einem Verkauf.
KEIN_HANDEL = {"STOCK_SPLIT", "STOCK_DISTRIBUTION", "CUSTOM_STOCK_DISTRIBUTION", "STOCK_DIVIDENDS", "SCRIP_STOCK_DIVIDENDS", "SPIN_OFF", "EQUITY_RIGHTS"}


def order_ausgang(client, *, order_id: Optional[str] = None, ticker: Optional[str] = None, menge: float = 0.0,
                  seit: float = 0.0, bis: float = float("inf"), nur_ausgefuehrt: bool = False,
                  ohne: Collection[str] = (), limit: Optional[float] = None) -> Optional[OrderAusgang]:
    """Sieht in der Order-Historie nach, was aus einer Order geworden ist. Gesucht wird ueber die Order-ID. Ist keine
    bekannt, dann ueber Titel, bestellte Menge (+ Kauf, - Verkauf), Limit-Preis und den Zeitraum, in dem sie angelegt wurde.
    None = steht (noch) nicht als erledigt in der Historie. Das heisst NICHT, dass nichts passiert ist.
    nur_ausgefuehrt: stornierte und abgelehnte Orders ueberspringen (z. B. ersetzte Stops derselben Menge).
    ohne: Order-IDs, die nicht gemeint sein koennen (gehoeren schon zu einem anderen Trade).
    Wirft, wenn die Historie nicht abrufbar oder nicht lesbar ist."""
    for item, order, stueck in _historie(client)[0]:
        if order_id is not None:
            if str(order_id) not in {str(item.get("id")), str(order.get("id")), str(order.get("parentOrder"))}:
                continue
        else:
            typ = str(order.get("type") or "").upper()        # jede Order-Art zaehlt, auch eine schon stornierte
            gesucht = {"ticker": ticker, "quantity": menge, "limitPrice": limit}
            if (Trading212Client._order_matches({**order, "status": None}, typ, gesucht, seit) != "yes"
                    or _angelegt(order) > bis):
                continue
        if (nur_ausgefuehrt and not stueck) or str(order.get("id")) in ohne:
            continue
        if stueck or str(order.get("status") or "").upper() in ("CANCELLED", "REJECTED"):
            return OrderAusgang(str(order.get("id")), abs(stueck), item)
        return None
    return None


def orders_laut_historie(client, ticker: str, seit: float,
                         ohne: Collection[str] = ()) -> tuple[list[tuple[OrderAusgang, float, float]], bool]:
    """Alle ausgefuehrten Orders eines Titels, neueste zuerst, egal wer sie gesendet hat (Bot, App, Webseite):
    [(Ausgang, bestellte Menge, angelegt um)], Verkaeufe mit Minuszeichen. ohne: Order-IDs, die nicht zaehlen (schon gebucht).
    Dazu: Reicht die Historie bis `seit` zurueck? Sonst fehlen evtl. die aeltesten davon.
    Wirft, wenn sie nicht abrufbar oder nicht lesbar ist."""
    gefunden, zuletzt = [], None
    orders, zeilen = _historie(client)
    for item, order, stueck in orders:
        zuletzt = _angelegt(order)
        bestellt = zahl(order.get("quantity", order.get("orderedQuantity"))) or stueck
        verkauf = str(order.get("side") or "").upper() == "SELL" or bestellt < 0
        if order.get("ticker") == ticker and stueck and str(order.get("id")) not in ohne and (_angelegt(order) or 0.0) >= seit:
            gefunden.append((OrderAusgang(str(order.get("id")), abs(stueck), item), -abs(bestellt) if verkauf else abs(bestellt), _angelegt(order) or 0.0))
    return gefunden, zeilen < HISTORIE_ANZAHL or (zuletzt is not None and zuletzt < seit)


def _historie(client) -> tuple[list[tuple[dict, dict, float]], int]:
    """Die letzten Orders, neueste zuerst: [(Rohdaten, Order, ausgefuehrte Stueck mit dem Vorzeichen des Brokers)], und die Zahl der
    Zeilen, die Trading 212 geschickt hat. Jede Order kommt nur einmal vor: Schickt er eine Zeile je Teilausfuehrung, zaehlen alle
    zusammen, mit dem mittleren Kurs. Eine Order, die noch laeuft, zaehlt mit 0 Stueck. Gemessen am 2026-12-28 an 50 Orders: eine Zeile
    je Order, Verkaeufe mit Minuszeichen. Eine Teilausfuehrung war nicht dabei, deshalb kommt der Bot mit beidem zurecht.
    Aktiensplits und Gratisaktien (KEIN_HANDEL) kommen hier nicht vor. Sonst hielte der Bot bei einem Split die alten Stuecke fuer von Hand
    verkauft und die neuen fuer von Hand gekauft."""
    history = client.get_order_history(limit=HISTORIE_ANZAHL)
    items = history.get("items", history.get("data")) if isinstance(history, dict) else history
    if not isinstance(items, list):
        raise Trading212ApiError(f"Order-Historie in unbekanntem Format: {str(history)[:200]}")
    je_order: dict[str, list[tuple[dict, dict, dict]]] = {}
    for platz, item in enumerate(items):
        if isinstance(item, dict):
            order = item["order"] if isinstance(item.get("order"), dict) else item      # je nach API-Version verpackt oder direkt
            fill = item["fill"] if isinstance(item.get("fill"), dict) else {}
            je_order.setdefault(str(order.get("id") or f"Zeile {platz}"), []).append((item, order, fill))
    orders = []
    for zeilen in je_order.values():
        gehandelt = [fill for _, _, fill in zeilen if str(fill.get("type") or "").upper() not in KEIN_HANDEL]
        if not gehandelt:
            continue
        item, order, fill = zeilen[0]
        zustand = {str(o.get("status") or "").upper() for _, o, _ in zeilen}
        teile = [(zahl(f.get("quantity")) or 0.0, zahl(f.get("price")) or 0.0) for f in gehandelt]
        # Unter filledQuantity steht die ganze Order oder nur der Teil dieser Zeile: Es gilt die groessere Zahl.
        stueck = max([*(zahl(o.get("filledQuantity")) or 0.0 for _, o, _ in zeilen), sum(menge for menge, _ in teile)], key=abs)
        if not stueck and "FILLED" in zustand:
            stueck = zahl(order.get("quantity", order.get("orderedQuantity"))) or 0.0
        if zustand <= LAEUFT_NOCH:
            stueck = 0.0
        mit_kurs = [(abs(menge), kurs) for menge, kurs in teile if menge and kurs]
        if len(zeilen) > 1 and mit_kurs:
            mittel = sum(menge * kurs for menge, kurs in mit_kurs) / sum(menge for menge, _ in mit_kurs)
            item = {**item, "fill": {**fill, "quantity": stueck, "price": mittel}}
        orders.append((item, order, stueck))
    return orders, len(items)


def herkunft(eintrag: dict) -> str:
    """Wer hat diese Order gegeben? Laut Doku API (der Bot), IOS, ANDROID, WEB, AUTOINVEST, INSTRUMENT_AUTOINVEST oder SYSTEM (Trading 212 selbst).
    Leer = steht nicht dabei. In der Order-Historie steht es in jeder Order (gemessen 2026-12-28)."""
    order = eintrag["order"] if isinstance(eintrag.get("order"), dict) else eintrag
    return str(order.get("initiatedFrom") or "").upper()


def von_mensch(eintrag: dict) -> Optional[bool]:
    """Kam diese Order aus der App oder von der Webseite (True) oder ueber die API, also vom Bot (False)? None = steht nicht dabei."""
    return herkunft(eintrag) != "API" if herkunft(eintrag) else None


def _abrunden(menge: float, stellen: int) -> float:
    # Dezimal statt binaer, sonst wird aus 0.29 (binaer 0.28999...) eine 0.28. round() faengt Rechenreste wie 0.7 * 0.1 ab.
    return float(Decimal(repr(round(float(menge), 9))).quantize(Decimal(1).scaleb(-stellen), rounding=ROUND_DOWN))


def zahl(value: Any) -> Optional[float]:
    """Zahl oder None, wenn der Wert fehlt oder unlesbar ist (auch bei NaN)."""
    try:
        zahl = float(value)
    except (TypeError, ValueError):
        return None
    return zahl if math.isfinite(zahl) else None


def _angelegt(order: dict) -> Optional[float]:
    """Wann die Order angelegt wurde. Das Feld heisst je nach API-Version anders."""
    return _parse_time(order.get("creationTime") or order.get("createdAt") or order.get("dateCreated"))


def _parse_time(value: Any) -> Optional[float]:
    """Wandelt einen Zeitstempel des Brokers (z. B. "2026-12-18T15:30:01.123Z") in Sekunden
    seit 1970 um. None, wenn der Wert fehlt oder nicht lesbar ist."""
    if not value or not isinstance(value, str):
        return None
    text = value.strip().replace("Z", "+00:00")
    # Python liest hoechstens 6 Nachkommastellen bei Sekunden; laengere werden gekuerzt.
    text = re.sub(r"(\.\d{6})\d+", r"\1", text)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)   # ohne Zeitzone: Broker-Zeit ist UTC
    return parsed.timestamp()
