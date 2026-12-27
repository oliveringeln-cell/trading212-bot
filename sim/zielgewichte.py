"""Taktiken mit Zielgewicht: Aus Schlusskursen wird berechnet, welcher Anteil des Kontos in welchem ETF liegen soll.

Eine Taktik kennt keine Orders und kein Konto. Sie beantwortet nur eine Frage:
„Wie viel Prozent des Kontos gehoeren morgen in welchen ETF?“ Das Umschichten macht ein anderer Teil
(Papierhandel: sim/etf_papier.py). So rechnen Backtest, Papierhandel und spaeter der Bot mit derselben Regel.

Neue Taktik: Klasse mit den Feldern key, titel, signale, etfs, historie, schwelle und der Funktion ziel(schluss) anlegen
und unten in TAKTIKEN eintragen. schwelle = ab wie viel Abweichung vom Ziel gehandelt wird (0.10 = 10 Prozentpunkte).
"""
from __future__ import annotations

import numpy as np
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
    NAME = "H1 Nasdaq in Dritteln"

    def __init__(self, key: str = "h1_nasdaq", einsatz: float = 1.0):
        if not 0 < einsatz <= 1:
            raise ValueError("einsatz muss zwischen 0 und 1 liegen (kein Hebel)")
        self.key, self.einsatz = key, einsatz
        self.schwelle = 0.10 * einsatz             # halber Einsatz, halbe Schwelle
        self.titel = self.NAME + ("" if einsatz == 1 else f", Einsatz {einsatz:.0%}")
        self.signale, self.etfs, self.historie = (NASDAQ,), (NASDAQ_ETF,), max(self.LAENGEN)

    def ziel(self, schluss: dict[str, pd.Series]) -> tuple[dict[str, float], str]:
        c = schluss[NASDAQ].dropna()
        if len(c) < self.historie:
            raise ZuWenigDaten(f"{self.key}: {len(c)} Schlusskurse, {self.historie} noetig")
        letzter = float(c.iloc[-1])
        an = {n: letzter > float(c.iloc[-n:].mean()) for n in self.LAENGEN}
        text = f"Nasdaq {letzter:.0f}: " + ", ".join(f"SMA{n} {'drueber' if x else 'drunter'}" for n, x in an.items())
        return {NASDAQ_ETF: self.einsatz * sum(an.values()) / len(an)}, text


class H1Bremse(H1Drittel):
    """H1 mit Schwankungs-Bremse. Kandidat A der Taktik-Suche vom 2026-12-27 (Regeltext: wissen/taktik-suche-1.md).

    Ziel = Anteil aus H1 x min(1, 20 / Schwankung). Schwankung = Standardabweichung der letzten 20 Tagesrenditen (ln, der
    heutige Schluss zaehlt mit), aufs Jahr gerechnet, in Prozent. Schwankt der Nasdaq staerker als 20 % im Jahr, ist
    entsprechend weniger Geld im Markt. Das Ziel aendert sich fast taeglich, gehandelt wird nur ueber der Schwelle."""
    NAME = "H1 mit Schwankungs-Bremse"
    FENSTER, GRENZE = 20, 20.0                     # Tage, Prozent pro Jahr

    def __init__(self, key: str = "h1_bremse", einsatz: float = 1.0):
        super().__init__(key, einsatz)

    def ziel(self, schluss: dict[str, pd.Series]) -> tuple[dict[str, float], str]:
        ziel, text = super().ziel(schluss)
        c = schluss[NASDAQ].dropna().iloc[-self.FENSTER - 1:].to_numpy(float)
        schwankung = float(np.std(np.diff(np.log(c)), ddof=1) * np.sqrt(252) * 100)
        bremse = self.GRENZE / schwankung if schwankung > self.GRENZE else 1.0
        return {NASDAQ_ETF: ziel[NASDAQ_ETF] * bremse}, f"{text}, Schwankung {schwankung:.0f} %"


class Halten:
    """Vergleich: ETF am ersten Tag kaufen und liegen lassen. Jede Taktik muss sich daran messen."""
    signale, etfs, historie, schwelle = (NASDAQ,), (NASDAQ_ETF,), 1, 0.10

    def __init__(self, key: str = "halten_nasdaq"):
        self.key, self.titel = key, "Vergleich: Nasdaq-ETF halten"

    def ziel(self, schluss: dict[str, pd.Series]) -> tuple[dict[str, float], str]:
        if schluss[NASDAQ].dropna().empty:
            raise ZuWenigDaten(f"{self.key}: keine Kurse")
        return {NASDAQ_ETF: 1.0}, "immer investiert"


def TAKTIKEN() -> list:
    """Alle Taktiken, die im Papierhandel laufen. Reihenfolge = Reihenfolge im Bericht."""
    return [H1Bremse(), H1Bremse("h1_bremse_50", 0.5), H1Drittel(), Halten()]
