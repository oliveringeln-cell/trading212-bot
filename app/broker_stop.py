"""Stop im Markt: haelt je offener Position eine Verkaufs-Stop-Order (GTC) bei Trading212.
Schuetzt auch dann, wenn der Bot/Mac ausfaellt. Der Software-Stop des Bots bleibt aktiv und liegt etwas
ueber dem Broker-Stop; der Broker-Stop greift nur, wenn der Bot nicht reagiert (Ausfall, Gap).
Alle Fehler werden abgefangen: schlaegt etwas fehl, laeuft der Bot mit dem Software-Stop weiter."""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Optional

from app import state_file
from app.trading212_client import OrderNotSentError, OrderStatusUnknownError, Trading212ApiError, order_ausgang, von_mensch, zahl

logger = logging.getLogger(__name__)


class BrokerStopGuard:
    VERIFY_EVERY_S = 300.0
    UNGEKLAERT_S = 600.0      # so lange wird hoechstens auf Auskunft gewartet, was aus einem verschwundenen Stop wurde
    VERSCHWUNDEN = "_verschwunden"      # unter diesem Namen stehen sie in broker_stops.json

    def __init__(self, client, state_file: Path):
        self.client = client
        self.file = Path(state_file)
        # verschwunden: Ticker -> (Order-ID, Zeit). Der Stop war beim Storno schon weg, hat also vermutlich ausgeloest. Bis die
        # Order-Historie das zeigt, sind die Stuecke im Depot vielleicht nur noch die eines Menschen (siehe BotEngine._verkauf_lage).
        self.orders, self.verschwunden = self._load()
        self._last_verify = float("-inf")
        self._last_try: dict[str, float] = {}

    # -- Zustand --
    def _load(self) -> tuple[dict[str, dict], dict[str, tuple[str, float]]]:
        """Unlesbare Datei oder Eintraege: leer starten. Liegt doch ein Stop beim Broker, findet ihn _adopt_open_stop."""
        zustand, data = state_file.lesen(self.file)
        if zustand == state_file.KAPUTT:
            logger.warning("broker_stops.json nicht lesbar - starte leer, vorhandene Stops werden beim Broker gesucht.")
        weg = data.get(self.VERSCHWUNDEN)
        return ({tk: rec for tk, rec in data.items() if isinstance(rec, dict) and {"id", "price", "qty"} <= rec.keys()},
                {tk: (str(wert[0]), zahl(wert[1]) or 0.0) for tk, wert in (weg.items() if isinstance(weg, dict) else ())
                 if isinstance(wert, list) and len(wert) == 2})

    def _save(self) -> None:
        try:
            state_file.schreiben(self.file, {**self.orders, **({self.VERSCHWUNDEN: self.verschwunden} if self.verschwunden else {})},
                                 mit_sicherung=False)
        except Exception:
            logger.warning("broker_stops.json nicht schreibbar.", exc_info=True)

    def record(self, ticker: str) -> Optional[dict]:
        return self.orders.get(ticker)

    def forget(self, ticker: str) -> None:
        if self.orders.pop(ticker, None) is not None:
            self._save()

    def unklar_merken(self, ticker: str, order_id, zeit: Optional[float] = None) -> None:
        """Was aus diesem Stop wurde, ist unklar (siehe verschwunden). Gespeichert, denn der Bot kann gleich neu starten.
        zeit=0: nicht auf Auskunft warten, nur vorsichtig verkaufen."""
        self.verschwunden[ticker] = (str(order_id), time.time() if zeit is None else zeit)
        self._save()

    def geklaert(self, ticker: str) -> None:
        if self.verschwunden.pop(ticker, None) is not None:
            self._save()

    # -- Aktionen --
    def cancel(self, ticker: str) -> bool:
        """Storniert den Broker-Stop. True = storniert (dann kurz warten, bis der Broker die Stuecke freigibt). False = es gab
        keinen, er hat schon ausgeloest (404), oder das Storno ist gescheitert. Nur im letzten Fall bleibt er gemerkt:
        Er liegt vermutlich noch im Markt und darf nicht vergessen werden."""
        rec = self.orders.get(ticker)
        if not rec:
            return False
        try:
            self.client.cancel_order(str(rec["id"]))
        except Exception as exc:
            logger.warning("Broker-Stop %s fuer %s nicht stornierbar (evtl. schon ausgeloest/weg): %s", rec["id"], ticker, exc)
            if getattr(exc, "status_code", None) == 404:
                self.unklar_merken(ticker, rec["id"])
                self.forget(ticker)
            return False
        self.forget(ticker)
        time.sleep(3.0)
        return True

    def release(self, ticker: str, quantity: float, mensch: bool = False) -> None:
        """Nach einem abgelehnten Verkauf, obwohl die Position noch da ist: Liegt unser Stop doch noch beim Broker
        (Storno gescheitert), erneut stornieren. Sonst nur kurz warten, bis das Storno dort durch ist. mensch: siehe _adopt_open_stop."""
        if ticker in self.orders or self._adopt_open_stop(ticker, abs(quantity), mensch):
            self.cancel(ticker)
        else:
            time.sleep(3.0)

    def _verify(self) -> None:
        """Prueft alle ~5 Min., ob die gemerkten Stop-Orders noch aktiv sind; fehlende werden vergessen (dann neu gesetzt).
        Hat ein Stop ausgeloest, bleibt er gemerkt und es kommt kein neuer: Die Stuecke sind verkauft, nur das Depot zeigt es
        noch nicht. Den Rest macht der Abgleich (_reconcile_journal)."""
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
            if str(rec["id"]) in pending:
                rec.pop("vermisst", None)
                continue
            try:
                ausgang = order_ausgang(self.client, order_id=rec["id"])
            except Exception:
                logger.warning("Broker-Stop %s fuer %s: Order-Historie nicht abrufbar.", rec["id"], tk, exc_info=True)
                continue
            if ausgang is not None and ausgang.menge:
                logger.warning("Broker-Stop %s fuer %s hat ausgeloest.", rec["id"], tk)
                rec["ausgeloest"] = True
                continue
            if ausgang is None and not rec.get("vermisst"):
                # Weder offen noch in der Historie. Ein Storno stuende dort sofort, also hat er wohl gerade ausgeloest. Haelt ein
                # Mensch denselben Titel, laege ein neuer Stop auf dessen Stuecken: erst neu setzen, wenn es beim naechsten Mal noch so ist.
                logger.warning("Broker-Stop %s fuer %s ist verschwunden, was daraus wurde, ist noch unklar.", rec["id"], tk)
                rec["vermisst"] = True
                continue
            logger.warning("Broker-Stop %s fuer %s nicht mehr aktiv - wird neu gesetzt.", rec["id"], tk)
            self.forget(tk)

    def ungeklaert(self, ticker: str) -> bool:
        """Verschwand der letzte Stop, ohne dass die Historie schon zeigt, was daraus wurde? Dann noch keinen neuen setzen: Hat er
        ausgeloest, laege der neue auf den Stuecken eines Menschen. Wirft, wenn die Historie nicht abrufbar ist."""
        order_id, seit = self.verschwunden.get(ticker, ("", 0.0))
        if not order_id or time.time() - seit > self.UNGEKLAERT_S:
            return False
        ausgang = order_ausgang(self.client, order_id=order_id)
        if ausgang is not None and not ausgang.menge:
            self.geklaert(ticker)      # storniert: Die Stuecke des Bots sind noch da
            return False
        return True

    def sync(self, ticker: str, quantity: float, software_stop: float, live_price: float,
             offset_pct: float = 0.3, min_raise_pct: float = 0.3, mensch: bool = False, nachziehen: bool = True,
             setzen: bool = True) -> str:
        """Stellt sicher, dass ein Stop im Markt knapp unter dem Software-Stop liegt.
        mensch: Im selben Titel liegen auch Stuecke eines Menschen. nachziehen=False: Liegt schon einer da, bleibt er, wo er ist.
        setzen=False: keinen neuen setzen, es steht noch nicht fest, wie viele Stuecke dem Bot gehoeren.
        Rueckgabe: 'ok' | 'placed' | 'replaced' | 'skip' | 'error'."""
        try:
            lag_da = ticker in self.orders
            self._verify()
            if lag_da and ticker not in self.orders and mensch:
                return "skip"      # Jemand hat ihn storniert, vielleicht um gleich zu verkaufen: einen neuen erst mit frischem Depot
            price = round(float(software_stop) * (1 - offset_pct / 100.0), 2)
            qty = abs(float(quantity))
            if price <= 0 or qty <= 0 or (live_price and price >= live_price):
                return "skip"
            rec = self.orders.get(ticker)
            if rec and rec.get("ausgeloest"):
                return "skip"
            if rec and abs(rec["qty"] - qty) < 1e-6 and (not nachziehen or price <= rec["price"] * (1 + min_raise_pct / 100.0)):
                return "ok"
            now = time.monotonic()
            if now - self._last_try.get(ticker, float("-inf")) < 60.0:
                return "skip"
            self._last_try[ticker] = now
            if not rec and self.ungeklaert(ticker):
                return "skip"
            # Kein Stop gemerkt? Dann erst beim Broker nachsehen, ob doch schon einer liegt: nach einem unklaren
            # Versuch (Antwort fehlte), nach einem Neustart oder wenn broker_stops.json verloren ging.
            if not rec and self._adopt_open_stop(ticker, qty, mensch):
                return "placed"
            replaced = self.cancel(ticker)
            if rec and not replaced:
                # Der alte liegt noch im Markt ("error") oder hat gerade ausgeloest ("skip"): keinen zweiten daneben setzen.
                return "error" if ticker in self.orders else "skip"
            if replaced and mensch:
                # HTTP 200 heisst nur „Storno angenommen“. Hat der alte im selben Moment noch ausgeloest, laege der neue auf den Stuecken
                # des Menschen. Also erst nachsehen, was aus dem alten wurde.
                self.unklar_merken(ticker, rec["id"])
                if self.ungeklaert(ticker):
                    return "skip"
            if not setzen:
                return "skip"
            try:
                res = self.client.place_stop_order(ticker, -qty, price)
            except (OrderStatusUnknownError, OrderNotSentError):      # unklar: nie sofort neu senden, erst beim naechsten Mal suchen
                raise
            except Trading212ApiError as exc:
                # Eindeutig abgelehnt, z. B. weil das Storno beim Broker noch nicht durch ist. Es liegt also nichts im Markt.
                # Genau ein sofortiger zweiter Versuch, sonst waere die Position eine Minute lang ungeschuetzt.
                logger.warning("Broker-Stop fuer %s abgelehnt (%s) - ein zweiter Versuch.", ticker, exc)
                time.sleep(3.0)
                res = self.client.place_stop_order(ticker, -qty, price)
            if not res.order_id:
                logger.warning("Broker-Stop fuer %s ohne Order-ID zurueckgekommen: %s", ticker, res.raw)
                return "error"
            self.orders[ticker] = {"id": res.order_id, "price": price, "qty": qty, "ts": time.time()}
            self.verschwunden.pop(ticker, None)
            self._save()
            logger.info("Broker-Stop %s: %s x%.4f @ %.2f (Order %s)", "ersetzt" if replaced else "gesetzt", ticker, qty, price, res.order_id)
            return "replaced" if replaced else "placed"
        except Exception:
            logger.warning("Broker-Stop fuer %s fehlgeschlagen - Software-Stop bleibt aktiv.", ticker, exc_info=True)
            return "error"

    def _reichen_seine(self, ticker: str, qty: float) -> bool:
        """Haelt der Mensch neben den qty Stuecken des Bots noch mindestens qty eigene? Ist der Titel im Depot nicht zu sehen: im Zweifel ja."""
        position = self.client.get_position(ticker)
        return position is None or position.quantity - qty >= qty - 1e-6

    def _adopt_open_stop(self, ticker: str, qty: float, mensch: bool = False) -> bool:
        """Liegt bei Trading 212 schon eine offene Verkaufs-Stop-Order fuer diesen Ticker mit dieser Menge, wird sie
        uebernommen statt eine zweite zu setzen. True = uebernommen.
        mensch: Im selben Titel liegen auch Stuecke eines Menschen. Dann gehoert ein Stop, den er selbst gesetzt hat, zu seinen, auch wenn
        die Menge zufaellig passt: Der Bot liesse ihn sonst spaeter verschwinden. Hat er weniger eigene, als der Stop verkaufen wuerde,
        liegt der auf denen des Bots. Dann wird er uebernommen, denn ein zweiter passt nicht daneben, und beim Verkaufen stuende er im Weg.
        Wirft bei Abruffehlern weiter (sync faengt das ab und meldet "error", ohne einen Stop zu setzen)."""
        for o in self.client.get_open_orders() or []:
            if not isinstance(o, dict) or o.get("ticker") != ticker:
                continue
            if str(o.get("type") or "STOP").upper() != "STOP" or str(o.get("side") or "SELL").upper() != "SELL":
                continue
            if str(o.get("status") or "").upper() in ("CANCELLED", "CANCELLING", "REJECTED"):
                continue
            try:
                if abs(abs(float(o.get("quantity"))) - qty) > 1e-6:
                    continue
                stop_price = float(o.get("stopPrice"))
            except (TypeError, ValueError):
                continue
            if mensch and von_mensch(o) and self._reichen_seine(ticker, qty):
                continue
            self.orders[ticker] = {"id": str(o.get("id")), "price": stop_price, "qty": qty, "ts": time.time()}
            self.verschwunden.pop(ticker, None)
            self._save()
            logger.warning("Broker-Stop %s fuer %s lag schon beim Broker und wurde uebernommen.", o.get("id"), ticker)
            return True
        return False
