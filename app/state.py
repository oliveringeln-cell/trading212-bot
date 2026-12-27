"""
Thread-sicherer, gemeinsam genutzter Laufzeit-Status des Bots.

Die Bot-Engine läuft in einem eigenen Hintergrund-Thread; das FastAPI-Backend
liest/schreibt diesen Status aus den Request-Handlern heraus. Ein einfacher
threading.Lock genügt hier, da Zugriffe kurz und selten sind.
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from enum import Enum


class BotStatus(str, Enum):
    STOPPED = "STOPPED"     # initial / nach Kill-Switch, kein Handel
    RUNNING = "RUNNING"     # aktiv, sucht/verwaltet Trades
    PAUSED = "PAUSED"       # keine neuen Einstiege, offene Positionen werden weiter überwacht
    DAILY_LIMIT = "DAILY_LIMIT_HIT"  # Tagesverlustlimit erreicht, pausiert bis Tageswechsel


class BotState:
    def __init__(self):
        self._lock = threading.Lock()
        self.status: BotStatus = BotStatus.STOPPED
        self.last_loop_at: datetime | None = None
        self.last_error: str | None = None
        self.last_signals: dict[str, dict] = {}   # ticker -> {action, reason, price, indicators, time}
        self.account_cash: dict = {}
        self.positions: list[dict] = []
        self.today_realized_pnl: float = 0.0
        self.equity_at_day_start: float | None = None
        self.kill_switch_active_flag: bool = False

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "status": self.status.value,
                "last_loop_at": self.last_loop_at.isoformat() if self.last_loop_at else None,
                "last_error": self.last_error,
                "last_signals": dict(self.last_signals),
                "account_cash": dict(self.account_cash),
                "positions": list(self.positions),
                "today_realized_pnl": self.today_realized_pnl,
                "equity_at_day_start": self.equity_at_day_start,
            }

    def update(self, **kwargs) -> None:
        with self._lock:
            for k, v in kwargs.items():
                setattr(self, k, v)

    def set_signal(self, ticker: str, action: str, reason: str, price: float, indicators: dict) -> None:
        with self._lock:
            self.last_signals[ticker] = {
                "action": action,
                "reason": reason,
                "price": price,
                "indicators": indicators,
                "time": datetime.now(timezone.utc).isoformat(),
            }

    def touch_loop(self, fehler: str | None = None) -> None:
        """Ein Durchlauf ist zu Ende. fehler: Was schiefging, bleibt im Dashboard stehen, bis ein Durchlauf klappt."""
        with self._lock:
            self.last_loop_at = datetime.now(timezone.utc)
            self.last_error = fehler

    def set_error(self, message: str) -> None:
        with self._lock:
            self.last_error = message
