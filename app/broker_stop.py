"""Stop im Markt: haelt je offener Position eine Verkaufs-Stop-Order (GTC) bei Trading212.
Schuetzt auch dann, wenn der Bot/Mac ausfaellt. Der Software-Stop des Bots bleibt aktiv und liegt etwas
ueber dem Broker-Stop; der Broker-Stop greift nur, wenn der Bot nicht reagiert (Ausfall, Gap).
Alle Fehler werden abgefangen: schlaegt etwas fehl, laeuft der Bot mit dem Software-Stop weiter."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Optional

from app.trading212_client import OrderStatusUnknownError, Trading212ApiError

logger = logging.getLogger(__name__)


class BrokerStopGuard:
    VERIFY_EVERY_S = 300.0

    def __init__(self, client, state_file: Path):
        self.client = client
        self.file = Path(state_file)
        self.orders: dict[str, dict] = self._load()
        self._last_verify = 0.0
        self._last_try: dict[str, float] = {}
        # Ticker, bei denen das Setzen eines Stops mit unklarem Ausgang endete (Antwort fehlte).
        # Vor dem naechsten Versuch wird dort erst nach einer schon vorhandenen Stop-Order gesucht.
        self._unclear: set[str] = set()

    # -- Zustand --
    def _load(self) -> dict:
        try:
            return json.loads(self.file.read_text()) if self.file.exists() else {}
        except Exception:
            logger.warning("broker_stops.json nicht lesbar - starte leer.", exc_info=True)
            return {}

    def _save(self) -> None:
        try:
            self.file.write_text(json.dumps(self.orders, indent=1))
        except Exception:
            logger.warning("broker_stops.json nicht schreibbar.", exc_info=True)

    def record(self, ticker: str) -> Optional[dict]:
        return self.orders.get(ticker)

    def forget(self, ticker: str) -> None:
        if self.orders.pop(ticker, None) is not None:
            self._save()

    # -- Aktionen --
    def cancel(self, ticker: str) -> bool:
        """Storniert den Broker-Stop. True, wenn einer existierte (dann kurz warten, bis der Broker ihn freigibt)."""
        rec = self.orders.get(ticker)
        if not rec:
            return False
        try:
            self.client.cancel_order(str(rec["id"]))
        except Trading212ApiError as exc:
            logger.warning("Broker-Stop %s fuer %s nicht stornierbar (evtl. schon ausgeloest/weg): %s", rec["id"], ticker, exc)
        except Exception:
            logger.warning("Broker-Stop fuer %s: Storno fehlgeschlagen.", ticker, exc_info=True)
        self.forget(ticker)
        time.sleep(3.0)
        return True

    def _verify(self) -> None:
        """Prueft alle ~5 Min., ob die gemerkten Stop-Orders noch aktiv sind; fehlende werden vergessen (dann neu gesetzt)."""
        now = time.monotonic()
        if now - self._last_verify < self.VERIFY_EVERY_S or not self.orders:
            return
        self._last_verify = now
        try:
            pending = {str(o.get("id")) for o in self.client.get_open_orders() if isinstance(o, dict)}
        except Exception:
            logger.warning("Broker-Stops: offene Orders nicht abrufbar.", exc_info=True)
            return
        for tk, rec in list(self.orders.items()):
            if str(rec["id"]) not in pending:
                logger.warning("Broker-Stop %s fuer %s nicht mehr aktiv - wird neu gesetzt.", rec["id"], tk)
                self.forget(tk)

    def sync(self, ticker: str, quantity: float, software_stop: float, live_price: float,
             offset_pct: float = 0.3, min_raise_pct: float = 0.3) -> str:
        """Stellt sicher, dass ein Stop im Markt knapp unter dem Software-Stop liegt.
        Rueckgabe: 'ok' | 'placed' | 'replaced' | 'skip' | 'error'."""
        try:
            self._verify()
            price = round(float(software_stop) * (1 - offset_pct / 100.0), 2)
            qty = abs(float(quantity))
            if price <= 0 or qty <= 0 or (live_price and price >= live_price):
                return "skip"
            rec = self.orders.get(ticker)
            if rec and abs(rec["qty"] - qty) < 1e-6 and price <= rec["price"] * (1 + min_raise_pct / 100.0):
                return "ok"
            now = time.monotonic()
            if now - self._last_try.get(ticker, 0.0) < 60.0:
                return "skip"
            self._last_try[ticker] = now
            if ticker in self._unclear and self._adopt_open_stop(ticker, qty):
                return "placed"
            replaced = self.cancel(ticker) if rec else False
            try:
                res = self.client.place_stop_order(ticker, -qty, price)
            except OrderStatusUnknownError:
                # Der Stop liegt evtl. schon beim Broker. Beim naechsten Versuch erst nachsehen, statt einen
                # zweiten Stop zu setzen (_adopt_open_stop). Software-Stop schuetzt weiter.
                self._unclear.add(ticker)
                raise
            self._unclear.discard(ticker)
            if not res.order_id:
                logger.warning("Broker-Stop fuer %s ohne Order-ID zurueckgekommen: %s", ticker, res.raw)
                return "error"
            self.orders[ticker] = {"id": res.order_id, "price": price, "qty": qty, "ts": time.time()}
            self._save()
            logger.info("Broker-Stop %s: %s x%.4f @ %.2f (Order %s)", "ersetzt" if replaced else "gesetzt", ticker, qty, price, res.order_id)
            return "replaced" if replaced else "placed"
        except Exception:
            logger.warning("Broker-Stop fuer %s fehlgeschlagen - Software-Stop bleibt aktiv.", ticker, exc_info=True)
            return "error"

    def _adopt_open_stop(self, ticker: str, qty: float) -> bool:
        """Nach einem unklaren Stop-Versuch: Liegt bei Trading 212 schon eine offene Verkaufs-Stop-Order fuer
        diesen Ticker mit dieser Menge, wird sie uebernommen statt eine zweite zu setzen. True = uebernommen.
        Wirft bei Abruffehlern weiter (sync faengt das ab und meldet "error", ohne einen Stop zu setzen)."""
        for o in self.client.get_open_orders() or []:
            if not isinstance(o, dict) or o.get("ticker") != ticker:
                continue
            if str(o.get("type") or "STOP").upper() != "STOP":
                continue
            try:
                if abs(abs(float(o.get("quantity"))) - qty) > 1e-6:
                    continue
                stop_price = float(o.get("stopPrice"))
            except (TypeError, ValueError):
                continue
            self.orders[ticker] = {"id": str(o.get("id")), "price": stop_price, "qty": qty, "ts": time.time()}
            self._save()
            self._unclear.discard(ticker)
            logger.warning("Broker-Stop %s fuer %s nach unklarem Versuch beim Broker gefunden und uebernommen.",
                           o.get("id"), ticker)
            return True
        self._unclear.discard(ticker)   # sicher nichts da: normaler neuer Versuch ist erlaubt
        return False
