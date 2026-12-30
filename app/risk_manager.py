"""
Risikomanagement: Positionsgrößen-Berechnung, Stop-Loss/Take-Profit, Daily-Drawdown-Limit.

Alle Berechnungen gehen von einem reinen Long-Only-Invest-Konto ohne Hebel aus:
Positionsgröße ist zusätzlich immer durch das verfügbare Cash (free) begrenzt,
da im Invest-Konto nicht auf Margin gekauft werden kann.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

from app import state_file

logger = logging.getLogger("risk_manager")

try:
    from zoneinfo import ZoneInfo
    _BERLIN = ZoneInfo("Europe/Berlin")
except Exception:  # pragma: no cover
    _BERLIN = timezone.utc


def _heute() -> str:
    """Handelstag in Berliner Zeit wie im Rest des Bots, unabhaengig von der Zeitzone des Rechners."""
    return datetime.now(_BERLIN).date().isoformat()


def round_quantity_to_step(quantity: float, step: float) -> float:
    """Rundet eine Stueckzahl auf ein gueltiges Vielfaches von `step` AB (nie auf).

    Trading212 lehnt Orders ab (Fehler 'quantity-precision-mismatch'), wenn die Stueckzahl
    mehr Nachkommastellen hat, als fuer das jeweilige Instrument erlaubt sind - und das ist
    von Aktie zu Aktie unterschiedlich (siehe Trading212Client.get_min_trade_quantity).
    Es wird bewusst ABgerundet statt normal gerundet, damit die Order nie teurer wird als
    das dafuer vorgesehene/verfuegbare Cash."""
    if quantity <= 0 or step <= 0:
        return 0.0
    steps = math.floor(quantity / step + 1e-9)  # kleine Toleranz gegen Float-Rundungsfehler
    result = steps * step
    decimals = max(0, -Decimal(repr(step)).normalize().as_tuple().exponent)      # 0.05 -> 2, 0.001 -> 3, 1 -> 0
    return round(max(result, 0.0), decimals)


@dataclass
class PositionSizeResult:
    quantity: float
    risk_amount: float
    stop_loss_price: float
    take_profit_price: float
    reason: str


class RiskManager:
    def __init__(self, settings: dict, tagesstart_datei: Optional[Path] = None):
        """tagesstart_datei: dort stehen Startwert des Tages und "Grenze erreicht", damit beides einen Neustart
        uebersteht (Bot: data/tagesstart.json). None = nur im Speicher."""
        self.settings = settings
        self._datei = tagesstart_datei
        self._day = ""
        self._equity_at_day_start: float | None = None
        self._daily_limit_hit = False
        self.tagesstart_unlesbar = False      # True: heute gesperrt, weil der Startwert von heute frueh nicht lesbar ist

    # ------------------------------------------------------------------
    # Daily-Drawdown-Tracking
    # ------------------------------------------------------------------
    def register_equity_snapshot(self, current_equity: float) -> None:
        """Vom Bot-Loop bei jedem Durchlauf aufrufen, um den Tagesstart-Wert zu setzen
        und ggf. beim Tageswechsel zurückzusetzen."""
        today = _heute()
        if current_equity <= 0 or (today == self._day and self._equity_at_day_start is not None):
            return      # Kontowert 0 = leere oder unvollstaendige Antwort, kein brauchbarer Startwert
        self._day, self._equity_at_day_start = today, current_equity
        self._daily_limit_hit = self.tagesstart_unlesbar = False
        zustand, st = state_file.lesen(self._datei) if self._datei else (state_file.FEHLT, {})
        try:
            if zustand == state_file.KAPUTT:
                raise ValueError("Datei unlesbar")
            if st and st["tag"] == today:     # Neustart im Lauf des Tages: weiter mit dem Startwert von heute frueh
                self._equity_at_day_start = float(st["start"])
                self._daily_limit_hit = bool(st["grenze_erreicht"])
                return
        except (KeyError, TypeError, ValueError):
            logger.error("tagesstart.json unlesbar - heute zur Sicherheit keine neuen Einstiege.")
            self._daily_limit_hit = self.tagesstart_unlesbar = True
        self._tagesstart_speichern()

    def _tagesstart_speichern(self) -> None:
        if self._datei is None:
            return
        try:
            state_file.schreiben(self._datei, {"tag": self._day, "start": self._equity_at_day_start,
                                               "grenze_erreicht": self._daily_limit_hit}, mit_sicherung=False)
        except Exception:
            logger.exception("tagesstart.json nicht schreibbar - die Tagesgrenze gilt nur bis zum Neustart.")

    def check_daily_drawdown(self, current_equity: float) -> bool:
        """Gibt True zurück, wenn das Tages-Verlustlimit erreicht/überschritten ist."""
        if self._equity_at_day_start is None or self._equity_at_day_start <= 0 or current_equity <= 0:
            return self._daily_limit_hit
        drawdown_pct = (self._equity_at_day_start - current_equity) / self._equity_at_day_start * 100
        if drawdown_pct >= self.settings["daily_drawdown_limit_pct"] and not self._daily_limit_hit:
            self._daily_limit_hit = True
            self._tagesstart_speichern()
        return self._daily_limit_hit

    @property
    def daily_limit_hit(self) -> bool:
        return self._daily_limit_hit

    @property
    def equity_at_day_start(self) -> float | None:
        return self._equity_at_day_start

    # ------------------------------------------------------------------
    # Stop-Loss / Take-Profit
    # ------------------------------------------------------------------
    def compute_stop_and_target(self, entry_price: float, atr_value: float | None,
                                swing_low: float | None = None,
                                min_stop_pct: float | None = None) -> tuple[float, float]:
        # Struktureller Stop: knapp unter dem letzten Pivot-Tief, begrenzt auf [min, max] x ATR.
        # Take-Profit = rr x tatsaechlicher Stopabstand -> echtes 1:rr je Trade.
        # min_stop_pct: Mindest-Stopabstand in % (gebuehrenbewusst, damit das Ziel die
        # Rundtrip-Kosten bei FX-Trades ueberhaupt decken kann).
        if (self.settings.get("structure_stop_enabled", False) and swing_low is not None
                and atr_value and atr_value > 0):
            buffer_atr = self.settings.get("structure_stop_buffer_atr", 0.5)
            raw_dist = entry_price - (swing_low - buffer_atr * atr_value)
            lo = self.settings.get("structure_stop_min_atr", 2.0) * atr_value
            hi = self.settings.get("structure_stop_max_atr", 4.0) * atr_value
            dist = min(max(raw_dist, lo), hi)
            if min_stop_pct:
                dist = max(dist, entry_price * min_stop_pct / 100)
            rr = self.settings.get("structure_target_rr", 2.0)
            return max(entry_price - dist, 0.01), entry_price + dist * rr

        mode = self.settings["stop_loss_mode"]
        if mode == "atr" and atr_value and atr_value > 0:
            sl = entry_price - atr_value * self.settings["atr_multiplier_sl"]
            tp = entry_price + atr_value * self.settings["atr_multiplier_tp"]
        else:
            sl = entry_price * (1 - self.settings["fixed_sl_pct"] / 100)
            tp = entry_price * (1 + self.settings["fixed_tp_pct"] / 100)
        return max(sl, 0.01), tp

    def compute_trailing_stop(self, *, entry_price: float, current_price: float,
                               current_stop: float, atr_value: float | None,
                               initial_stop_loss: float | None = None) -> float:
        """Zieht den Stop-Loss nach, wenn der Kurs sich seit dem Einstieg in unsere
        Richtung (nach oben) bewegt hat – sichert damit einen Teil des Gewinns ab.
        Gibt immer den GÜNSTIGEREN (höheren) der beiden Werte zurück, der Stop
        bewegt sich also nie nach unten.

        Kombiniert zwei unabhängige Mechanismen (der jeweils höhere/strengere Stop gewinnt):
        1. ATR-Trailing (bestehend): Stop folgt dem Kurs im Abstand atr_multiplier_sl * ATR.
        2. Breakeven-Lock (neu): Sobald der Kurs um mind. `breakeven_trigger_r` x das
           urspruengliche Risiko (Einstieg minus initialer Stop) im Plus liegt, wird der
           Stop mindestens auf Einstiegspreis + `breakeven_buffer_pct` gezogen - damit ist
           der Trade ab diesem Punkt garantiert kein Verlust mehr (Puffer deckt geschaetzte
           Gebuehren ab). Wichtig, weil der reine ATR-Trailing-Stop bei einer schnellen,
           aber nicht extremen Kursbewegung durchaus noch UNTER dem Einstiegspreis liegen
           kann, obwohl der Trade unrealisiert schon im Plus ist."""
        if current_price <= entry_price:
            return current_stop

        candidates = [current_stop]

        mode = self.settings["stop_loss_mode"]
        if mode == "atr" and atr_value and atr_value > 0:
            candidates.append(current_price - atr_value * self.settings["atr_multiplier_sl"])
        else:
            candidates.append(current_price * (1 - self.settings["fixed_sl_pct"] / 100))

        if initial_stop_loss is not None:
            initial_risk = entry_price - initial_stop_loss
            trigger_r = self.settings.get("breakeven_trigger_r", 1.0)
            if initial_risk > 0 and trigger_r > 0:
                trigger_price = entry_price + trigger_r * initial_risk
                if current_price >= trigger_price:
                    buffer_pct = self.settings.get("breakeven_buffer_pct", 0.15)
                    candidates.append(entry_price * (1 + buffer_pct / 100))

        return max(candidates)

    # ------------------------------------------------------------------
    # Positionsgröße für den Swing-Modus (Stop kommt aus dem Setup, nicht aus ATR-Faktoren)
    # ------------------------------------------------------------------
    def calculate_swing_position_size(self, *, equity: float, free_cash: float, entry_price: float,
                                       stop_price: float, take_profit_price: float,
                                       quantity_step: float = 0.000001,
                                       fx_rate: float = 1.0) -> "PositionSizeResult":
        """Stueckzahl so, dass ein Stop-Out genau `swing_risk_per_trade_pct` des Eigenkapitals kostet.
        Preise sind in der Waehrung des Instruments, Eigenkapital/Cash in Kontowaehrung:
        `fx_rate` rechnet Instrument -> Konto um (1.0 bei gleicher Waehrung, z.B. 0.86 fuer USD->EUR).
        Begrenzt durch freies Cash (mit Sicherheitspuffer) und durch swing_max_position_pct vom Eigenkapital."""
        risk_per_share_acct = max(entry_price - stop_price, 0.0001) * fx_rate
        price_acct = entry_price * fx_rate
        risk_pct = float(self.settings.get("swing_risk_per_trade_pct", 0.75))
        risk_amount = equity * risk_pct / 100
        raw_quantity = risk_amount / risk_per_share_acct

        cash_buffer_pct = self.settings.get("cash_safety_buffer_pct", 1.0)
        usable_free_cash = free_cash * (1 - cash_buffer_pct / 100)
        max_by_cash = usable_free_cash / price_acct if price_acct > 0 else 0.0
        cap_pct = float(self.settings.get("swing_max_position_pct", 40.0))
        max_by_equity = (equity * cap_pct / 100) / price_acct if price_acct > 0 else 0.0

        quantity = max(min(raw_quantity, max_by_cash, max_by_equity), 0.0)
        quantity = round_quantity_to_step(quantity, quantity_step)
        reason = (
            f"Risiko={risk_pct}% von {equity:.2f} = {risk_amount:.2f}; Risiko/Aktie={risk_per_share_acct:.4f} "
            f"-> {raw_quantity:.4f} Stk (Cash-Grenze {max_by_cash:.4f}, Positions-Grenze {max_by_equity:.4f}) "
            f"=> {quantity:.4f} Stk, FX {fx_rate:.4f}"
        )
        return PositionSizeResult(quantity=quantity, risk_amount=risk_amount,
                                  stop_loss_price=stop_price, take_profit_price=take_profit_price, reason=reason)

    # ------------------------------------------------------------------
    # Positionsgröße (Risk-per-Trade-Formel)
    # ------------------------------------------------------------------
    def calculate_position_size(self, *, equity: float, free_cash: float,
                                 entry_price: float, atr_value: float | None,
                                 quantity_step: float = 0.000001,
                                 swing_low: float | None = None,
                                 min_stop_pct: float | None = None) -> PositionSizeResult:
        stop_loss_price, take_profit_price = self.compute_stop_and_target(
            entry_price, atr_value, swing_low=swing_low, min_stop_pct=min_stop_pct)
        risk_per_share = max(entry_price - stop_loss_price, 0.0001)

        risk_amount = equity * (self.settings["risk_per_trade_pct"] / 100)
        raw_quantity = risk_amount / risk_per_share

        # Zusätzlich hart durch verfügbares Cash begrenzen (kein Margin-Trading im Invest-Konto).
        # Kleiner Sicherheitspuffer (cash_safety_buffer_pct), damit nicht 100% des freien Cash
        # verplant werden - sonst reicht das Cash nicht mehr, sobald der tatsächliche
        # Ausführungspreis auch nur minimal über dem zuletzt abgerufenen Kurs liegt
        # (Spread/kurze Kursbewegung) -> Trading212-Fehler 'insufficient-free-for-stocks-buy'.
        cash_buffer_pct = self.settings.get("cash_safety_buffer_pct", 1.0)
        usable_free_cash = free_cash * (1 - cash_buffer_pct / 100)
        max_affordable_qty = usable_free_cash / entry_price if entry_price > 0 else 0

        quantity = min(raw_quantity, max_affordable_qty)
        quantity = max(quantity, 0.0)

        # Trading212 erlaubt i.d.R. Bruchstueckaktien, aber jedes Instrument hat eine eigene
        # erlaubte Anzahl Nachkommastellen (siehe Trading212Client.get_min_trade_quantity) -
        # auf die vom Aufrufer uebergebene Schrittgroesse ABrunden statt pauschal auf 6 runden,
        # sonst lehnt Trading212 die Order mit 'quantity-precision-mismatch' ab.
        quantity = round_quantity_to_step(quantity, quantity_step)

        reason = (
            f"Risiko={self.settings['risk_per_trade_pct']}% von Eigenkapital {equity:.2f} "
            f"= {risk_amount:.2f}; Risiko/Aktie={risk_per_share:.4f} -> {raw_quantity:.4f} Stk "
            f"(begrenzt durch Cash auf {max_affordable_qty:.4f} Stk)"
        )

        return PositionSizeResult(
            quantity=quantity,
            risk_amount=risk_amount,
            stop_loss_price=stop_loss_price,
            take_profit_price=take_profit_price,
            reason=reason,
        )
