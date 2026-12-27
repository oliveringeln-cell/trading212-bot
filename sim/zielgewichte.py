"""Taktiken mit Zielgewicht: Aus Schlusskursen wird berechnet, welcher Anteil des Kontos in welchem ETF liegen soll.

Eine Taktik kennt keine Orders und kein Konto. Sie beantwortet nur eine Frage:
„Wie viel Prozent des Kontos gehoeren morgen in welchen ETF?“ Das Umschichten macht ein anderer Teil
(Papierhandel: sim/etf_papier.py). So rechnen Backtest, Papierhandel und spaeter der Bot mit derselben Regel.

Neue Taktik: Klasse mit den Feldern key, titel, signale, etfs, historie und der Funktion ziel(schluss) anlegen
und unten in TAKTIKEN eintragen.
"""
from __future__ import annotations

import pandas as pd

NASDAQ = "^NDX"          # Nasdaq-100, Kursindex in USD, Schluss 22 Uhr
NASDAQ_ETF = "SXRV.DE"   # iShares Nasdaq 100 UCITS ETF (thesaurierend), Xetra, EUR


class ZuWenigDaten(ValueError):
    """Die Kurshistorie reicht nicht fuer eine Entscheidung. Dann wird NICHT gehandelt."""


class H1Drittel:
    """H1 „Nasdaq-100 in Dritteln“ (Regel vorab fest seit 2026-12-18, wissen/backtest-kostenschwelle-2026-12-19.md).

    Je ein Drittel ist investiert, solange der Schluss des Nasdaq-100 STRIKT ueber dem Durchschnitt der letzten
    50, 150 und 200 Schlusskurse liegt (heutiger Schluss inklusive). Kein Stop. einsatz = 0.5 halbiert alles.

    Kleiner Unterschied zur angemeldeten Regel: Dort wird nur das Drittel gehandelt, das gerade kippt. Hier wird die ganze
    Position auf das neue Ziel gestellt. Seit 2021 macht das 1,202 statt 1,199 % pro Monat und -14,7 statt -15,0 % Drawdown."""
    LAENGEN = (50, 150, 200)

    def __init__(self, key: str = "h1_nasdaq", einsatz: float = 1.0):
        if not 0 < einsatz <= 1:
            raise ValueError("einsatz muss zwischen 0 und 1 liegen (kein Hebel)")
        self.key, self.einsatz = key, einsatz
        self.titel = "H1 Nasdaq in Dritteln" + ("" if einsatz == 1 else f", Einsatz {einsatz:.0%}")
        self.signale, self.etfs, self.historie = (NASDAQ,), (NASDAQ_ETF,), max(self.LAENGEN)

    def ziel(self, schluss: dict[str, pd.Series]) -> tuple[dict[str, float], str]:
        c = schluss[NASDAQ].dropna()
        if len(c) < self.historie:
            raise ZuWenigDaten(f"{self.key}: {len(c)} Schlusskurse, {self.historie} noetig")
        letzter = float(c.iloc[-1])
        an = {n: letzter > float(c.iloc[-n:].mean()) for n in self.LAENGEN}
        text = f"Nasdaq {letzter:.0f}: " + ", ".join(f"SMA{n} {'drueber' if x else 'drunter'}" for n, x in an.items())
        return {NASDAQ_ETF: self.einsatz * sum(an.values()) / len(an)}, text


class Halten:
    """Vergleich: ETF am ersten Tag kaufen und liegen lassen. Jede Taktik muss sich daran messen."""
    signale, etfs, historie = (NASDAQ,), (NASDAQ_ETF,), 1

    def __init__(self, key: str = "halten_nasdaq"):
        self.key, self.titel = key, "Vergleich: Nasdaq-ETF halten"

    def ziel(self, schluss: dict[str, pd.Series]) -> tuple[dict[str, float], str]:
        if schluss[NASDAQ].dropna().empty:
            raise ZuWenigDaten(f"{self.key}: keine Kurse")
        return {NASDAQ_ETF: 1.0}, "immer investiert"


def TAKTIKEN() -> list:
    """Alle Taktiken, die im Papierhandel laufen. Reihenfolge = Reihenfolge im Bericht."""
    return [H1Drittel(), H1Drittel("h1_nasdaq_50", 0.5), Halten()]
