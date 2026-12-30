"""Taktiken mit Zielgewicht: Aus Schlusskursen wird berechnet, welcher Anteil des Kontos in welchem ETF liegen soll.

Eine Taktik kennt keine Orders und kein Konto. Sie beantwortet nur eine Frage:
„Wie viel Prozent des Kontos gehoeren morgen in welchen ETF?“ Das Umschichten macht ein anderer Teil
(Papierhandel: sim/etf_papier.py). So rechnen Backtest, Papierhandel und spaeter der Bot mit derselben Regel.

Neue Taktik: Klasse mit den Feldern key, titel, signale, etfs, historie, schwelle und der Funktion ziel(schluss) anlegen
und unten in TAKTIKEN eintragen. schwelle = ab wie viel Abweichung vom Ziel gehandelt wird (0.10 = 10 Prozentpunkte), bei
mehreren ETFs fuer jeden einzeln. Vier Felder sind freiwillig (Beispiel: GeteiltesKonto):
  pflicht                 ETFs, die alle einen Kurs haben muessen, damit der Tag als Handelstag zaehlt. Ohne Angabe: alle.
  nur_frische_eroeffnung  True = hat ein ETF keine eigene Eroeffnung, wird er zum Schlusskurs des Tages gehandelt.
  schuettet_aus           ETFs, die Geld auszahlen. Nur bei ihnen wird das eingerechnet. Ohne Angabe: keiner.
  merkt_sich              True = ziel bekommt zusaetzlich einen Merkzettel (ein dict, das mit dem Konto gespeichert wird).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from sim.marketdata import naechster_xetra_tag, xetra_offen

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


class GeteiltesKonto:
    """Kandidat D „Geteiltes Konto“ (Regeltext mit Pruefpunkten: wissen/taktik-suche-2.md). 70 % des Kontos laufen nach
    Kandidat A, mit den anderen 30 % haelt er die zwei staerksten von fuenf ETFs (Rotation).

    Rotation, gilt vom ersten Handelstag eines Monats bis zum naechsten, entscheidend ist der letzte Handelstag davor:
      - Staerke = Wert / Wert 126 Handelstage frueher - 1.
      - Zugelassen ist ein ETF nur, wenn sein Wert STRIKT ueber dem Durchschnitt seiner letzten 200 Werte liegt.
      - Die zwei staerksten zugelassenen bekommen je einen Platz, das sind 15 % des Kontos.
      - Bleibt ein Platz frei, geht er an den Geldmarkt-ETF, wenn der ueber 63 Handelstage mehr als 0,1 % gewonnen hat.
        Sonst bleibt das Geld bar.
    Handelstag = ein Tag, an dem die fuenf ETFs alle einen Schlusskurs haben. Wert = Schlusskurs mit wieder angelegten
    Ausschuettungen (nur IUSM schuettet aus).

    Entschieden wird mit allen Handelstagen VOR dem Ersten des Monats, in dem der naechste Handelstag liegt. Am Abend des letzten
    Handelstags im Monat ist das schon der neue Monat, sonst der laufende. Deshalb schadet weder ein Neustart noch ein Feiertag am
    Monatswechsel. Die Entscheidung kommt auf den Merkzettel `gemerkt` (steht in konto.json) und bleibt den ganzen Monat gleich, auch wenn
    Yahoo die Kurse von damals spaeter aendert. Fehlte dabei der letzte Handelstag, wird am naechsten Abend neu entschieden."""
    FUENF = (NASDAQ_ETF, "SXR8.DE", "EXS1.DE", "4GLD.DE", "IUSM.DE")      # Nasdaq, S&P 500, DAX, Gold, US-Staatsanleihen
    GELDMARKT = "XEON.DE"
    ANTEIL_A, PLATZ, PLAETZE = 0.70, 0.15, 2
    STAERKE_TAGE, SCHNITT_TAGE, GELDMARKT_TAGE, GELDMARKT_PLUS = 126, 200, 63, 0.001

    def __init__(self, key: str = "d_geteilt"):
        self.key, self.titel, self.schwelle = key, "Geteiltes Konto: 70 % H1 mit Bremse, 30 % Rotation", 0.05
        self.teil_a = H1Bremse()
        self.pflicht, self.etfs = self.FUENF, (*self.FUENF, self.GELDMARKT)
        self.signale = (NASDAQ, *self.etfs)
        self.historie = self.SCHNITT_TAGE + 25     # die letzte Entscheidung liegt bis zu 23 Handelstage zurueck
        self.nur_frische_eroeffnung, self.schuettet_aus, self.merkt_sich = True, ("IUSM.DE",), True

    def ziel(self, schluss: dict[str, pd.Series], gemerkt: dict | None = None) -> tuple[dict[str, float], str]:
        teil_a, text_a = self.teil_a.ziel(schluss)              # dieselbe Funktion wie Kandidat A, keine Kopie
        plaetze, staerke = self.rotation_des_monats(schluss, {} if gemerkt is None else gemerkt)
        ziel = {s: plaetze.get(s, 0.0) for s in self.etfs}
        ziel[NASDAQ_ETF] += self.ANTEIL_A * teil_a[NASDAQ_ETF]
        rang = ", ".join(f"{s} {x:+.1%}" for s, x in staerke.items()) or "kein ETF"
        return ({s: z for s, z in ziel.items() if z > 0},
                f"Teil A {teil_a[NASDAQ_ETF]:.0%} ({text_a}); Rotation {self.monat(schluss):%m/%Y}, zugelassen: {rang}")

    @staticmethod
    def monat(schluss: dict[str, pd.Series]) -> pd.Timestamp:
        """Der Erste des Monats, in dem der naechste Handelstag liegt."""
        heute = max(x.index[-1] for x in schluss.values() if len(x))
        return pd.Timestamp(naechster_xetra_tag(heute.date())).replace(day=1)

    def rotation_des_monats(self, schluss: dict[str, pd.Series], gemerkt: dict) -> tuple[dict[str, float], dict[str, float]]:
        """Wie `rotation`, aber hoechstens einmal im Monat gerechnet: Danach gilt, was auf dem Merkzettel steht."""
        erster = self.monat(schluss)
        if gemerkt.get("monat") != str(erster.date()):
            plaetze, staerke = self.rotation(schluss)
            letzter = erster - pd.Timedelta(days=1)
            while not xetra_offen(letzter.date()):
                letzter -= pd.Timedelta(days=1)
            if not all(letzter in schluss[s].dropna().index for s in self.pflicht):
                return plaetze, staerke                         # der entscheidende Kurs fehlt noch: morgen neu
            gemerkt.update(monat=str(erster.date()), plaetze=plaetze, staerke=staerke)
        return gemerkt["plaetze"], gemerkt["staerke"]

    def rotation(self, schluss: dict[str, pd.Series]) -> tuple[dict[str, float], dict[str, float]]:
        """Die Entscheidung fuer den Monat des naechsten Handelstags: (Platz je ETF als Anteil am ganzen Konto,
        Staerke aller zugelassenen ETFs, die staerkste zuerst)."""
        werte = pd.DataFrame({s: schluss[s] for s in self.pflicht}).dropna()          # nur Tage, an denen alle fuenf einen Wert haben
        werte = werte[werte.index < self.monat(schluss)]
        if len(werte) < self.SCHNITT_TAGE:
            raise ZuWenigDaten(f"{self.key}: {len(werte)} gemeinsame Handelstage vor dem Monatswechsel, {self.SCHNITT_TAGE} noetig")
        letzter, frueher = werte.iloc[-1], werte.iloc[-1 - self.STAERKE_TAGE]
        schnitt = werte.iloc[-self.SCHNITT_TAGE:].mean()
        staerke = {s: float(letzter[s] / frueher[s]) - 1 for s in self.pflicht if letzter[s] > schnitt[s]}
        staerke = dict(sorted(staerke.items(), key=lambda x: -x[1]))
        plaetze = {s: self.PLATZ for s in list(staerke)[:self.PLAETZE]}
        frei = self.PLAETZE - len(plaetze)
        # Fehlt beim Geldmarkt-ETF ein Tag, gilt sein letzter bekannter Kurs weiter
        geld = schluss[self.GELDMARKT].dropna().reindex(werte.index, method="ffill")
        if frei and float(geld.iloc[-1] / geld.iloc[-1 - self.GELDMARKT_TAGE]) - 1 > self.GELDMARKT_PLUS:
            plaetze[self.GELDMARKT] = frei * self.PLATZ
        return plaetze, staerke


def TAKTIKEN() -> list:
    """Alle Taktiken, die im Papierhandel laufen. Reihenfolge = Reihenfolge im Bericht, die letzte ist dort die Messlatte."""
    return [H1Bremse(), H1Bremse("h1_bremse_50", 0.5), GeteiltesKonto(), H1Drittel(), Halten()]
