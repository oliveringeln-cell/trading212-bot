"""
Taktiken mit Zielgewicht fuer den ETF-Modus.

Eine Taktik kennt weder Orders noch Konto. Sie beantwortet nur: „Welcher Anteil des Kapitals gehoert ab dem
naechsten Handelstag in welchen ETF?“ Das Umschichten uebernimmt app/etf_modus.py. Papierhandel und Backtest rechnen mit
denselben Regeln in sim/zielgewichte.py, ein Test vergleicht beide.

Neue Taktik: Klasse mit key, titel, signale, etfs, historie, schwelle und ziel(schluss) anlegen, unten in TAKTIKEN eintragen.
schwelle = ab wie viel Abweichung vom Ziel gehandelt wird, bei vollem Einsatz (0.10 = 10 Prozentpunkte).
Steht in der Klasse nur_uebung = True, verweigert der Bot die Taktik am echten Konto.
Neuer ETF: ISIN unten eintragen und den Trading-212-Ticker in der Einstellung etf_ticker ergaenzen.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

NASDAQ = "^NDX"          # Nasdaq-100, Kursindex in USD, Schluss 22 Uhr deutscher Zeit
NASDAQ_ETF = "SXRV.DE"   # iShares Nasdaq 100 UCITS ETF (thesaurierend), Xetra, EUR

# Damit der Bot nie das falsche Papier kauft: Vor der ersten Order wird die ISIN bei Trading 212 verglichen.
ISIN = {NASDAQ_ETF: "IE00B53SZB19"}

KENNUNG = "ETF-Ziel"     # so beginnt der Einstiegsgrund aller Trades des ETF-Modus im Journal


def ist_etf_trade(trade) -> bool:
    """Gehoert dieser Journal-Eintrag zum ETF-Modus?"""
    return str(trade["entry_reason"] or "").startswith(KENNUNG)


class ZuWenigDaten(ValueError):
    """Die Kurshistorie reicht nicht fuer eine Entscheidung. Dann wird NICHT gehandelt."""


class H1Drittel:
    """H1 „Nasdaq-100 in Dritteln“. Regel fest seit 2026-12-18, Beleg: gemeinsam/wissen/h1-nachrechnung-2026-12-27.md.

    Je ein Drittel ist investiert, solange der Schluss des Nasdaq-100 STRIKT ueber dem Durchschnitt der letzten
    50, 150 und 200 Schlusskurse liegt (letzter Schluss inklusive). Kein Stop, kein Hebel."""
    key = "h1_nasdaq"
    titel = "H1 Nasdaq in Dritteln"
    signale = (NASDAQ,)
    etfs = (NASDAQ_ETF,)
    schwelle = 0.10
    LAENGEN = (50, 150, 200)
    historie = max(LAENGEN)

    def ziel(self, schluss: dict[str, pd.Series]) -> tuple[dict[str, float], str]:
        c = schluss[NASDAQ].dropna()
        if len(c) < self.historie:
            raise ZuWenigDaten(f"{self.key}: {len(c)} Schlusskurse, {self.historie} noetig")
        letzter = float(c.iloc[-1])
        an = {n: letzter > float(c.iloc[-n:].mean()) for n in self.LAENGEN}
        text = f"Nasdaq {letzter:.0f}: " + ", ".join(f"SMA{n} {'drueber' if x else 'drunter'}" for n, x in an.items())
        return {NASDAQ_ETF: sum(an.values()) / len(an)}, text


class H1Bremse(H1Drittel):
    """H1 mit Schwankungs-Bremse. Kandidat A der Taktik-Suche vom 2026-12-27, Regeltext: gemeinsam/wissen/taktik-suche-1.md.

    Ziel = Anteil aus H1 x min(1, 20 / Schwankung). Schwankung = Standardabweichung der letzten 20 Tagesrenditen (ln, der
    letzte Schluss zaehlt mit), aufs Jahr gerechnet, in Prozent. Schwankt der Nasdaq staerker als 20 % im Jahr, ist
    entsprechend weniger Geld im Markt. Das Ziel aendert sich fast taeglich, gehandelt wird nur ueber der Schwelle."""
    key = "h1_bremse"
    titel = "H1 mit Schwankungs-Bremse"
    FENSTER, GRENZE = 20, 20.0           # Tage, Prozent pro Jahr

    def ziel(self, schluss: dict[str, pd.Series]) -> tuple[dict[str, float], str]:
        ziel, text = super().ziel(schluss)
        c = schluss[NASDAQ].dropna().iloc[-self.FENSTER - 1:].to_numpy(float)
        schwankung = float(np.std(np.diff(np.log(c)), ddof=1) * np.sqrt(252) * 100)
        bremse = self.GRENZE / schwankung if schwankung > self.GRENZE else 1.0
        return {NASDAQ_ETF: ziel[NASDAQ_ETF] * bremse}, f"{text}, Schwankung {schwankung:.0f} %"


class Halten:
    """NUR FUER DEN UEBUNGSLAUF: immer der volle Einsatz im ETF, egal was der Nasdaq macht.

    Wozu: Liegt der Nasdaq unter allen drei Durchschnitten, wollen H1 und die Bremse 0 %. Dann gibt der Bot wochenlang keine Order
    auf, und der Uebungslauf kommt nicht voran (gemeinsam/wissen/uebungslauf.md). Hiermit handelt er in jeder Marktlage, sobald
    jemand den Einsatz umstellt. Als Taktik taugt sie nicht: Sie macht jeden Einbruch voll mit."""
    key = "halten_nasdaq"
    titel = "Vergleich: Nasdaq-ETF halten"
    signale = (NASDAQ,)
    etfs = (NASDAQ_ETF,)
    schwelle = 0.10
    nur_uebung = True
    historie = 1

    def ziel(self, schluss: dict[str, pd.Series]) -> tuple[dict[str, float], str]:
        if schluss[NASDAQ].dropna().empty:
            raise ZuWenigDaten(f"{self.key}: keine Kurse")
        return {NASDAQ_ETF: 1.0}, "immer investiert"


TAKTIKEN = {t.key: t for t in (H1Bremse, H1Drittel, Halten)}


def taktik(key: str):
    if key not in TAKTIKEN:
        raise ValueError(f"Unbekannte ETF-Taktik '{key}'. Bekannt: {', '.join(TAKTIKEN)}")
    return TAKTIKEN[key]()
