"""
Basis-Interface für Strategien.

Neue Strategien einfach als eigene Klasse implementieren, die von `Strategy`
erbt und `generate_signal()` überschreibt – der Rest der Bot-Engine bleibt
unverändert (Strategie ist per Konfiguration austauschbar, siehe bot_engine.py).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum

import pandas as pd


class SignalAction(str, Enum):
    BUY = "BUY"     # Long-Einstieg eröffnen
    SELL = "SELL"   # bestehende Long-Position schließen
    HOLD = "HOLD"   # nichts tun


@dataclass
class Signal:
    action: SignalAction
    reason: str
    price: float
    indicators: dict


class Strategy(ABC):
    """Abstrakte Basisklasse für alle Handelsstrategien."""

    name: str = "base"

    def __init__(self, settings: dict):
        self.settings = settings

    @abstractmethod
    def generate_signal(self, df: pd.DataFrame, has_open_position: bool) -> Signal:
        """
        Erhält einen mit Indikatoren angereicherten OHLCV-DataFrame (neueste Kerze = letzte Zeile)
        und gibt ein Handelssignal zurück.

        :param has_open_position: ob für dieses Instrument aktuell eine vom Bot eröffnete
                                   Long-Position offen ist (steuert BUY- vs. SELL-Logik).
        """
        raise NotImplementedError
