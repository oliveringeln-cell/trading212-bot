"""Papierhandel fuer Taktiken mit Zielgewicht (ETF), z. B. „H1 mit Schwankungs-Bremse“. Nur virtuelles Geld.

  python -m sim.etf_papier abend [--minuten 240] [--ordner PFAD]   alle Konten einmal abrechnen (fuer einen PC, siehe unten)
  python -m sim.etf_papier bericht [--ordner PFAD]                 Tabelle fuer den Bericht
  python -m sim.etf_papier abgleich [--ordner PFAD]                Papierkonto gegen Nachrechnung seit dem Start
  python -m sim.etf_papier backtest [--ab 2021-01-01]              Taktiken ueber alte Kurse (gleicher Code wie der Papierhandel)
PFAD ist der Ordner mit den Konten. Ohne Angabe: sim/data.

Kein Broker, keine Schluessel. Es gibt zwei Wege, die Konten zu fuehren, aber NIE beide im selben Ordner:
  - Dauerlauf: Der Dienst `tradebot-sim` ruft EtfPapier.lauf auf (sim/paper.py).
  - Einmal am Abend auf einem PC: der Befehl `abend`, am besten jeden Abend um 23:35 Uhr. Fehlen noch Kurse, versucht er es mit
    Pausen weiter, hoechstens --minuten lang. Exit-Code 0 = alles abgerechnet oder nichts zu tun, 1 = am Ende fehlt noch etwas.
    Protokoll: abend.log im Ordner der Konten.

ABLAUF EINES TAGES
  1. Abends nach US-Schluss (+90 Min., vorher aendert Yahoo den Nasdaq-Schluss noch) sind beide Tageskerzen fertig:
     ETF an Xetra und Nasdaq-100.
  2. Der Auftrag vom Vorabend wird abgerechnet: gehandelt zur Xetra-EROEFFNUNG dieses Tages.
  3. Das Konto wird mit dem Xetra-Schluss bewertet.
  4. Aus dem neuen Nasdaq-Schluss folgt das Ziel fuer den naechsten Xetra-Tag. Es wird gespeichert, BEVOR der
     naechste Kurs bekannt ist. Deshalb zaehlt dieser Papierhandel als echter Test. War der Dienst aus und das Ziel
     entstand erst nach der Eroeffnung, steht die Order in orders.csv als „nachgeholt“ und zaehlt nicht als Test.
Gehandelt wird je ETF, und nur, wenn sein Anteil am Konto um mehr als die Schwelle der Taktik vom Ziel abweicht (10 Punkte bei
vollem Einsatz, 5 beim Geteilten Konto). Ist das Ziel 0, wird immer alles verkauft. Erst kommen alle Verkaeufe, dann die Kaeufe.
Reicht das Geld nicht, werden alle Kaeufe im gleichen Verhaeltnis gekuerzt.

GETEILTES KONTO (Kandidat D, sechs ETFs): was dort anders ist
  - Das Ziel haengt auch von den ETF-Kursen ab. Deshalb wird es an jedem Tag neu gerechnet, an dem eine der beiden Boersen offen
    war, und auch nach einem US-Feiertag abgerechnet (am 31.5.2027 ist das der Abend, an dem sich die Rotation fuer Juni entscheidet).
  - Handelstag ist ein Tag, an dem die ersten fuenf ETFs alle einen Kurs haben. Fehlt nur der Geldmarkt-ETF, gilt sein letzter Kurs.
  - Ausschuettungen (nur IUSM, im Mai und im November): Yahoo liefert neben dem Schlusskurs einen zweiten, in den die
    Ausschuettungen eingerechnet sind („Adj Close“, hier die Spalte `wert`). Mit ihm rechnet die Rotation. Gehandelt und bewertet
    wird zum echten Kurs. Am Tag der Ausschuettung faellt der echte Kurs um den ausgezahlten Betrag. Dafuer bekommt das Konto vor
    dem Handel entsprechend mehr Stuecke, so als haette man das Geld sofort wieder angelegt. Jede Ausschuettung zaehlt genau
    einmal (Liste `ausschuettungen` in konto.json), auch wenn Yahoo sie erst Tage spaeter meldet. Bei allen anderen ETFs wird
    „Adj Close“ nicht benutzt: Ein Fehler darin saehe sonst wie eine Ausschuettung aus.
  - Die Rotation entscheidet einmal im Monat. Die Entscheidung steht in konto.json (`gemerkt`) und gilt bis zum naechsten Monat, auch
    wenn Yahoo die Kurse von damals spaeter noch aendert. Nur wenn die Kerze vom letzten Handelstag des Vormonats fehlt, wird sie
    jeden Abend neu gerechnet, bis die Kerze da ist.

STOERUNGEN
  - Xetra-Tageskerze fehlt bei Yahoo (kam 2026-12-18 und 12-21 vor): wird aus 5-Minuten-Kerzen gebaut (Eroeffnung
    exakt, Schluss im Mittel 0,07 % daneben, weil die Schlussauktion fehlt). Sie steht dann in ersatz.json, denn 5-Minuten-Kerzen
    gibt es nur 60 Tage lang, die Rotation schaut aber fast ein Jahr zurueck. Kommt Yahoos eigene Kerze nach, gilt die.
  - Auch die 5-Minuten-Kerzen kommen gerade nicht, oder der Nasdaq-100 hat keine Kerze fuer einen Tag, an dem der PC aus war: rund
    eine Viertelstunde lang neu versuchen (VERSUCHE). Danach wird ohne sie gerechnet, und das steht im Protokoll.
  - Kurssprung ueber 20 %: nichts abrechnen, melden, spaeter noch einmal. Yahoo stellt Aktiensplits oft erst Stunden
    spaeter um. Geprueft werden auch die letzten Schlusskurse des Nasdaq-100: Die Bremse rechnet mit den letzten 21, ein
    einziger falscher wuerde fast alles verkaufen und kurz darauf zurueckkaufen (groesster echter Sprung seit 1990: 18,8 %).
    Beim Geteilten Konto gilt das fuer alle Kurse, aus denen die Rotation rechnet.
  - Keine Eroeffnung an Xetra: Yahoo setzt dann als Eroeffnung den Vortagesschluss ein, gerechnet wird damit. Der Unterschied
    zum Schlusskurs desselben Tages ist winzig (2013 bis 2020: 1,083 statt 1,081 % im Monat). Beim Geteilten Konto steht im
    Regeltext, dass dann zum Schluss gehandelt wird. So rechnet es auch.
  - konto.json kaputt oder weg: es gilt der Stand vom Vortag (konto.alt.json), der fehlende Tag wird nachgerechnet. Soll ein Konto neu
    anfangen, muss deshalb sein ganzer Ordner weg.
  - Fehlt ein ETF, wartet nur das Konto, das ihn braucht.

Kosten: 0,05 % je Richtung (halber Spread eines grossen EUR-ETF, Annahme). Keine Waehrungsgebuehr, weil der ETF in
EUR gehandelt wird. Bargeld ohne Zinsen. Steuern nicht gerechnet.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import os
import shutil
import sys
import time
import traceback
from contextlib import contextmanager
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from sim import marketdata as md
from sim.marketdata import naechster_xetra_tag, xetra_offen
from sim.zielgewichte import TAKTIKEN, ZuWenigDaten

BERLIN = ZoneInfo("Europe/Berlin")
DATA = Path(__file__).resolve().parent / "data"
START_CAPITAL = 1000.0
KOSTEN = 0.0005          # je Richtung
HISTORIE = "2y"
NACH_US_SCHLUSS_MIN = 90 # so lange nach US-Schluss warten, bis der Schlusskurs des Nasdaq-100 endgueltig ist
SPRUNG = 0.20            # groesserer Kurssprung von Tag zu Tag: Split oder Datenfehler, nicht abrechnen
AUSSCHUETTUNG_MIN = 0.001 # weniger ist keine Ausschuettung, sondern ein ungenauer Kurs (die kleinste von IUSM seit 2014: 0,6 %)
AUSSCHUETTUNG_MAX = 0.10 # mehr auf einmal ist unglaubwuerdig (IUSM: rund 2 %), dann stimmt etwas mit den Kursen nicht
VERSUCHE = 5             # so oft versuchen, bevor ohne eine fehlende Kerze gerechnet wird (Pausen 1, 2, 4 und 8 Minuten, siehe _kerzen)
FENSTER_5M = 55          # so viele Tage zurueck werden fehlende Tageskerzen nachgebaut (Yahoo hat 5-Minuten-Kerzen fuer 60)
SELTEN_GEHANDELT = ("IUSM.DE",)      # siehe alle_tage_aus_5m
KERZE = ["open", "high", "low", "close", "volume"]
ORDER_FELDER = ["datum", "etf", "seite", "stueck", "kurs", "betrag_eur", "kosten_eur", "anteil_vorher", "anteil_nachher",
                "gewinn_eur", "nachgeholt", "grund"]


# ---------------------------------------------------------------------------
def _utc(zeit: datetime) -> str:
    """Uhrzeit als Text in UTC, damit man zwei Zeiten einfach vergleichen kann."""
    return zeit.astimezone(timezone.utc).isoformat(timespec="seconds")


def eroeffnung_nach(d: date) -> datetime:
    """Naechste Xetra-Eroeffnung nach dem Tag d (9 Uhr Berlin)."""
    return datetime.combine(naechster_xetra_tag(d), dtime(9, 0), BERLIN)


def tage_aus_5m(minuten: pd.DataFrame, ganze_tage=()) -> pd.DataFrame:
    """Xetra-Tageskerzen aus 5-Minuten-Kerzen. Tage, an denen Anfang oder Ende fehlt, werden weggelassen.
    ganze_tage: Tage, von denen man schon weiss, dass die Kurse vollstaendig sind (siehe alle_tage_aus_5m)."""
    b = minuten.tz_convert(BERLIN)
    tag = b.index.tz_localize(None).normalize()
    t = b.groupby(tag).agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"),
                           volume=("volume", "sum"))
    zeit = pd.Series(b.index.tz_localize(None), index=b.index).groupby(tag)
    ende = [dtime(13, 30) if (d.month, d.day) == (12, 30) else dtime(17, 0) for d in t.index]     # 30.12.: Schluss 14 Uhr
    ganz = [d in ganze_tage or (a.time() <= dtime(9, 30) and z.time() >= e) for d, a, z, e in zip(t.index, zeit.first(), zeit.last(), ende)]
    return t[ganz]


def alle_tage_aus_5m(minuten: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Dasselbe fuer mehrere ETFs auf einmal. IUSM wird so selten gehandelt, dass an manchen Tagen nach 17 Uhr nichts mehr passiert
    (13 von 60 Tagen, gemessen am 2026-12-30). Reichen die Kurse eines anderen ETF an diesem Tag bis zum Ende, ist die Antwort von
    Yahoo vollstaendig. Dann ist der letzte Handel von IUSM sein Schlusskurs (im Mittel 0,14 % daneben)."""
    fertig = {s: tage_aus_5m(m) for s, m in minuten.items()}
    ganze_tage = {d for t in fertig.values() for d in t.index}
    return {s: tage_aus_5m(minuten[s], ganze_tage) if s in SELTEN_GEHANDELT else t for s, t in fertig.items()}


def veraltet(k: pd.DataFrame, tag: str, zeile: list[float]) -> bool:
    """Gab es seit dieser nachgebauten Kerze einen Aktiensplit? Dann passt sie nicht mehr zu Yahoos Kursen und wird neu gebaut."""
    spaeter = k["close"][k.index > pd.Timestamp(tag)]
    return len(spaeter) > 0 and abs(zeile[3] / spaeter.iloc[0] - 1) > SPRUNG


def mit_ersatz(k: pd.DataFrame, ersatz: dict[str, list[float]]) -> pd.DataFrame:
    """Tageskerzen eines ETF, ergaenzt um die nachgebauten Tage {Datum: Kerze}. Hat Yahoo den Tag inzwischen selbst, gilt Yahoo."""
    neu = {pd.Timestamp(tag): zeile for tag, zeile in ersatz.items() if pd.Timestamp(tag) not in k.index and not veraltet(k, tag, zeile)}
    if neu:
        k = pd.concat([k, pd.DataFrame.from_dict(neu, orient="index", columns=KERZE)]).sort_index()
    if "wert" in k and k["wert"].isna().any():
        # Ein nachgebauter Tag hat noch keinen Wert mit Ausschuettungen. Bis zur naechsten Ausschuettung ist das Verhaeltnis
        # Wert / Schluss an allen Tagen gleich, also gilt das vom naechsten Tag. Am neuesten Tag ist es bei Yahoo immer 1.
        verhaeltnis = (k["wert"] / k["close"]).bfill().fillna(1.0)
        k = k.assign(wert=k["wert"].fillna(k["close"] * verhaeltnis))
    return k


def werte(k: pd.DataFrame) -> pd.Series:
    """Schlusskurse mit wieder angelegten Ausschuettungen. Liefert die Quelle sie nicht mit, sind es die normalen Schlusskurse."""
    return k["wert"] if "wert" in k else k["close"]


def ausschuettungen(k: pd.DataFrame) -> pd.Series:
    """Die Tage, an denen der ETF ausgeschuettet hat, mit dem Faktor, um den die Stueckzahl steigt, wenn man das Geld sofort wieder
    anlegt (IUSM am 2026-11-19: 1,0226). Zu erkennen am Verhaeltnis Wert / Schluss: Es springt genau dann nach oben."""
    if "wert" not in k:
        return pd.Series(dtype=float)
    verhaeltnis = k["wert"] / k["close"]
    faktor = verhaeltnis / verhaeltnis.shift(1)
    return faktor[faktor > 1 + AUSSCHUETTUNG_MIN]


# ---------------------------------------------------------------------------
def ziel_pruefen(ziel: dict[str, float]) -> None:
    if any(z < 0 for z in ziel.values()) or sum(ziel.values()) > 1 + 1e-9:
        raise ValueError(f"Zielanteile ungueltig (nur Long, kein Hebel): {ziel}")


class Depot:
    """Konto mit Bargeld und ETF-Stuecken. Rechnet Umschichtungen und den Gewinn je Verkauf (Durchschnittskurs)."""

    def __init__(self, bargeld: float = START_CAPITAL):
        self.bargeld = float(bargeld)
        self.stueck: dict[str, float] = {}
        self.einstand: dict[str, float] = {}      # Durchschnittskurs inkl. Kosten je ETF
        self.kurs: dict[str, float] = {}          # letzter Schluss je ETF
        self.kurs_tag: dict[str, str] = {}

    def wert(self, kurse: dict[str, float] | None = None) -> float:
        k = {**self.kurs, **(kurse or {})}
        return self.bargeld + sum(n * k[s] for s, n in self.stueck.items() if n)

    def anteil(self, etf: str, kurse: dict[str, float] | None = None) -> float:
        k = {**self.kurs, **(kurse or {})}
        w = self.wert(kurse)
        return self.stueck.get(etf, 0.0) * k[etf] / w if self.stueck.get(etf) and w > 0 else 0.0

    def umschichten(self, tag: str, ziel: dict[str, float], eroeffnung: dict[str, float], grund: str) -> list[dict]:
        """Stellt die ETFs in `ziel` zur Eroeffnung auf ihre Zielanteile, alle anderen bleiben, wie sie sind. Erst alle Verkaeufe,
        dann die Kaeufe. Reicht das Geld nicht, werden alle Kaeufe im gleichen Verhaeltnis gekuerzt."""
        ziel_pruefen(ziel)
        gesamt = self.wert(eroeffnung)
        orders = []
        # Wie viel Euro fehlen (plus) oder zu viel sind (minus), je ETF. Steht fest, bevor die erste Order laeuft.
        diff = {s: z * gesamt - self.stueck.get(s, 0.0) * eroeffnung[s] for s, z in ziel.items()}
        reihe = sorted(diff.items(), key=lambda x: x[1])
        for s, d in reihe:
            px, vorher = eroeffnung[s], self.anteil(s, eroeffnung)
            alles_raus = ziel[s] == 0.0
            if d < 0 or (alles_raus and self.stueck.get(s)):
                n = self.stueck[s] if alles_raus else min(-d / px, self.stueck[s])
                erloes, kosten = n * px * (1 - KOSTEN), n * px * KOSTEN
                gewinn = erloes - n * self.einstand[s]
                self.bargeld += erloes
                self.stueck[s] = 0.0 if alles_raus else self.stueck[s] - n
                orders.append(dict(datum=tag, etf=s, seite="VERKAUF", stueck=n, kurs=px, betrag_eur=n * px,
                                   kosten_eur=kosten, anteil_vorher=vorher, anteil_nachher=self.anteil(s, eroeffnung),
                                   gewinn_eur=gewinn, grund=grund))
        frei = self.bargeld / (1 + KOSTEN)                         # so viel Geld ist nach den Kosten zum Kaufen da
        noetig = sum(d for _, d in reihe if d > 0)
        for s, d in reihe:
            betrag = d if noetig <= frei else frei * (d / noetig)
            if d <= 0 or betrag <= 0:
                continue
            px, vorher = eroeffnung[s], self.anteil(s, eroeffnung)
            n, alt = betrag / px, self.stueck.get(s, 0.0)
            self.einstand[s] = (alt * self.einstand.get(s, 0.0) + betrag * (1 + KOSTEN)) / (alt + n)
            self.stueck[s] = alt + n
            self.bargeld -= betrag * (1 + KOSTEN)
            orders.append(dict(datum=tag, etf=s, seite="KAUF", stueck=n, kurs=px, betrag_eur=betrag,
                               kosten_eur=betrag * KOSTEN, anteil_vorher=vorher,
                               anteil_nachher=self.anteil(s, eroeffnung), gewinn_eur=None, grund=grund))
        return orders

    def wieder_anlegen(self, etf: str, mehr: float) -> None:
        """Eine Ausschuettung wird zu `mehr` zusaetzlichen Stuecken. Bezahlt hat man dafuer nichts, also sinkt der Einstand je Stueck."""
        alt = self.stueck.get(etf, 0.0)
        self.einstand[etf] = self.einstand.get(etf, 0.0) * alt / (alt + mehr)
        self.stueck[etf] = alt + mehr

    def als_dict(self) -> dict:
        return dict(bargeld=self.bargeld, stueck=self.stueck, einstand=self.einstand, kurs=self.kurs,
                    kurs_tag=self.kurs_tag)

    @classmethod
    def aus_dict(cls, d: dict) -> "Depot":
        x = cls(d["bargeld"])
        x.stueck, x.einstand, x.kurs, x.kurs_tag = (dict(d.get(k, {})) for k in ("stueck", "einstand", "kurs", "kurs_tag"))
        return x


# ---------------------------------------------------------------------------
class Konto:
    """Eine Taktik mit eigenem Depot. `tag_verarbeiten` ist der einzige Weg, wie Zeit vergeht:
    im Backtest fuer jeden alten Tag, im Papierhandel jeden Abend einmal."""

    def __init__(self, taktik, bargeld: float = START_CAPITAL):
        self.t = taktik
        # freiwillige Felder der Taktik, erklaert in sim/zielgewichte.py
        self.pflicht = getattr(taktik, "pflicht", taktik.etfs)
        self.nur_frische_eroeffnung = getattr(taktik, "nur_frische_eroeffnung", False)
        self.schuettet_aus = getattr(taktik, "schuettet_aus", ())
        self.gemerkt: dict = {}               # was sich die Taktik von Abend zu Abend merkt (Geteiltes Konto: die Rotation des Monats)
        self.depot = Depot(bargeld)
        self.auftrag: dict | None = None      # Ziel fuer den naechsten Xetra-Tag
        self.orders: list[dict] = []
        self.verlauf: list[tuple[str, float]] = []
        self.ausschuettungen: list[list] = [] # schon beruecksichtigt: [ETF, Tag, Faktor, zusaetzliche Stuecke]
        self.start = ""
        self.letzter_tag = ""

    def tag_verarbeiten(self, tag: pd.Timestamp, kerzen: dict[str, pd.DataFrame], jetzt: str = "") -> list[dict]:
        """kerzen: Tageskerzen je Symbol. Benutzt werden nur Zeilen bis einschliesslich `tag`.
        jetzt: Uhrzeit des Laufs (siehe _utc), nur im Papierhandel. Daran erkennt man nachgeholte Orders."""
        neu: list[dict] = []
        t = str(tag.date())
        if self.letzter_tag and t <= self.letzter_tag:
            return neu
        self._ausschuettungen_buchen(tag, kerzen)
        if all(tag in kerzen[s].index for s in self.pflicht):
            # 1. Auftrag von gestern zur heutigen Eroeffnung, nur fuer die ETFs, die zu weit vom Ziel weg sind
            if self.auftrag is not None:
                auf = {s: self._handelskurs(kerzen[s], tag) for s in self.t.etfs}
                ziel = {s: self.auftrag["ziel"].get(s, 0.0) for s in self.t.etfs}
                ziel_pruefen(ziel)
                dran = {s: z for s, z in ziel.items() if abs(z - self.depot.anteil(s, auf)) > self.t.schwelle
                        or (z == 0 and self.depot.stueck.get(s))}
                if dran:
                    neu = self.depot.umschichten(t, dran, auf, self.auftrag["grund"])
                    zu_spaet = bool(jetzt) and self.auftrag["erstellt"] >= _utc(eroeffnung_nach(tag.date() - timedelta(days=1)))
                    for o in neu:
                        o["nachgeholt"] = "ja" if zu_spaet else ""
                    self.orders += neu
            # 2. Bewertung zum Xetra-Schluss
            for s in self.t.etfs:
                bisher = kerzen[s].loc[:tag]
                self.depot.kurs[s], self.depot.kurs_tag[s] = float(bisher["close"].iloc[-1]), str(bisher.index[-1].date())
            self.verlauf.append((t, self.depot.wert()))
        # 3. Neues Ziel, sobald es an diesem Tag einen neuen Signal-Kurs gibt
        if any(tag in kerzen[s].index for s in self.t.signale):
            try:
                ziel, grund = self.neues_ziel(self.schlusskurse(kerzen, tag))
                self.auftrag = dict(ziel=ziel, grund=grund, signal_tag=t, erstellt=jetzt)
            except ZuWenigDaten:
                self.auftrag = None
        self.letzter_tag = t
        return neu

    def neues_ziel(self, schluss: dict[str, pd.Series]) -> tuple[dict[str, float], str]:
        """Das Ziel der Taktik aus diesen Schlusskursen. Eine Taktik, die nur einmal im Monat entscheidet, bekommt ihren Merkzettel dazu."""
        return self.t.ziel(schluss, self.gemerkt) if getattr(self.t, "merkt_sich", False) else self.t.ziel(schluss)

    def schlusskurse(self, kerzen: dict[str, pd.DataFrame], bis: pd.Timestamp | None = None) -> dict[str, pd.Series]:
        """Was die Taktik fuer ihr Ziel zu sehen bekommt: Schlusskurse bis einschliesslich `bis`, wo es Ausschuettungen gibt, samt diesen."""
        return {s: (werte(kerzen[s]) if s in self.schuettet_aus else kerzen[s]["close"]).loc[:bis] for s in self.t.signale}

    def _handelskurs(self, k: pd.DataFrame, tag: pd.Timestamp) -> float:
        """Kurs, zu dem der ETF an diesem Tag gehandelt wird: die Eroeffnung. Zwei Ausnahmen, beide nur beim Geteilten Konto:
        Der Geldmarkt-ETF hat an dem Tag gar keinen Kurs: Dann gilt sein letzter Schluss. Es gab keine frische Eroeffnung (Feld leer
        oder genau der Schluss vom Vortag, den Yahoo dann einsetzt): Dann wird zum Schluss dieses Tages gehandelt."""
        bisher = k.loc[:tag]
        schluss, auf = float(bisher["close"].iloc[-1]), float(bisher["open"].iloc[-1])
        if bisher.index[-1] != tag:
            return schluss
        if self.nur_frische_eroeffnung:
            vortag = float(bisher["close"].iloc[-2]) if len(bisher) > 1 else 0.0
            if not auf > 0 or abs(auf - vortag) <= 1e-9 * vortag:
                return schluss
        return auf

    def _ausschuettungen_buchen(self, tag: pd.Timestamp, kerzen: dict[str, pd.DataFrame]) -> None:
        """Ausschuettungen bis zu diesem Tag, die noch nicht beruecksichtigt sind, vor dem Handel in Stuecke umrechnen. Meist ist
        das genau die von heute. Meldet Yahoo sie erst spaeter, zaehlen die Stuecke, die am Morgen des Ausschuettungstags da waren."""
        for s in self.schuettet_aus:
            for ex, faktor in ausschuettungen(kerzen[s].loc[:tag].iloc[-30:]).items():
                ex_tag = str(ex.date())
                if any(etf == s and abs((ex - pd.Timestamp(x)).days) <= 10 for etf, x, *_ in self.ausschuettungen):
                    continue               # schon gebucht. Auch, wenn Yahoo den Tag nachtraeglich um ein paar Tage verschiebt
                seitdem = sum(o["stueck"] if o["seite"] == "KAUF" else -o["stueck"] for o in self.orders
                              if o["etf"] == s and o["datum"] >= ex_tag)
                mehr = (self.depot.stueck.get(s, 0.0) - seitdem) * (faktor - 1)
                if mehr > 1e-9:            # sonst war an dem Morgen nichts im Depot
                    self.depot.wieder_anlegen(s, mehr)
                self.ausschuettungen.append([s, ex_tag, float(faktor), max(mehr, 0.0)])

    def kurs_korrektur(self, kerzen: dict[str, pd.DataFrame]) -> list[str]:
        """Yahoo rechnet alte Kurse nach einem Aktiensplit um. Dann muss auch die Stueckzahl umgerechnet werden."""
        meldungen = []
        for s, tag in self.depot.kurs_tag.items():
            d, alt = kerzen.get(s), self.depot.kurs[s]
            if d is None or pd.Timestamp(tag) not in d.index:
                continue
            neu = float(d.at[pd.Timestamp(tag), "close"])
            f = alt / neu
            if abs(f - 1) > 0.2:
                self.depot.stueck[s] = self.depot.stueck.get(s, 0.0) * f
                self.depot.einstand[s] = self.depot.einstand.get(s, 0.0) / f
                self.depot.kurs[s] = neu
                meldungen.append(f"{s}: Split erkannt (Faktor {f:.4g}), Stueckzahl umgerechnet")
            elif abs(f - 1) > 0.002:
                meldungen.append(f"{s}: Yahoo hat den Schluss vom {tag} geaendert ({alt:.2f} -> {neu:.2f})")
        return meldungen


def tage(kerzen: dict[str, pd.DataFrame], nach: str, bis: date) -> list[pd.Timestamp]:
    """Alle Tage, an denen irgendein Symbol eine Kerze hat, aufsteigend."""
    alle = sorted(set().union(*[set(g.index) for g in kerzen.values()]))
    return [d for d in alle if str(d.date()) > nach and d.date() <= bis]


def rechnen(taktik, kerzen: dict[str, pd.DataFrame], ab: str, bis: str = "2099-12-31") -> Konto:
    """Backtest mit genau dem Code des Papierhandels. Vor `ab` wird nur das Ziel gebildet, nicht gehandelt."""
    k = Konto(taktik)
    kz = {s: kerzen[s] for s in (*taktik.signale, *taktik.etfs)}
    vor = [d for d in tage(kz, "", date.fromisoformat(bis)) if str(d.date()) < ab
           and any(d in kz[s].index for s in taktik.signale)]
    if vor:                                                   # Ziel vom letzten Signaltag vor dem Start
        try:
            ziel, grund = k.neues_ziel(k.schlusskurse(kz, vor[-1]))
            k.auftrag = dict(ziel=ziel, grund=grund, signal_tag=str(vor[-1].date()))
        except ZuWenigDaten:
            pass
    k.start = ab
    for d in tage(kz, (date.fromisoformat(ab) - timedelta(days=1)).isoformat(), date.fromisoformat(bis)):
        k.tag_verarbeiten(d, kz)
    return k


def kennzahlen(verlauf: list[tuple[str, float]], start: float = START_CAPITAL) -> dict:
    if not verlauf:
        return dict(tage=0, rendite_pct=0.0, max_dd_pct=0.0, monat_pct=None, calmar=None)
    s = pd.Series({pd.Timestamp(t): v for t, v in verlauf}, dtype=float)
    jahre = (s.index[-1] - s.index[0]).days / 365.25
    dd = float((s / s.cummax().clip(lower=start) - 1).min())
    end = float(s.iloc[-1] / start)
    jahr = end ** (1 / jahre) - 1 if jahre > 0.25 else None     # unter 3 Monaten nicht hochrechnen
    return dict(tage=len(s), rendite_pct=(end - 1) * 100, max_dd_pct=dd * 100,
                monat_pct=None if jahr is None else ((1 + jahr) ** (1 / 12) - 1) * 100,
                calmar=None if jahr is None or dd >= 0 else jahr / -dd)


# ---------------------------------------------------------------------------
def _write_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, p)


class EtfPapier:
    """Alle Zielgewicht-Taktiken im Papierhandel, je Taktik ein Ordner sim/data/<key>/ (konto.json, orders.csv, equity.csv).
    Daneben liegt ersatz.json mit den nachgebauten Tageskerzen."""

    def __init__(self, taktiken: list | None = None, ordner: Path | None = None, log=print, holen=None, holen_5m=None):
        self.ordner = ordner or DATA
        self.log = log
        self.holen = holen or (lambda syms, start=None: md.download(syms, "1d", wert=True, **(dict(start=start) if start else dict(period=HISTORIE))))
        self.holen_5m = holen_5m or (lambda syms: md.download(syms, "5m", period="60d"))
        self.konten = []
        self.ruht: list = []             # Taktiken mit unlesbarem Konto
        self.gruende: dict[str, str] = {}      # warum ein Konto beim letzten Versuch nicht abgerechnet wurde
        self.versuche: dict[str, int] = {}     # Konto -> Versuche hintereinander, bei denen Kerzen fehlten, siehe _kerzen
        self.ohne_5m: dict[str, str] = {}      # ETF -> warum beim letzten Versuch keine 5-Minuten-Kerzen kamen
        for t in (taktiken if taktiken is not None else TAKTIKEN()):
            try:
                self.konten.append(self._laden(Konto(t)))
            except Exception as e:       # ein kaputtes Konto darf den Dienst nicht aufhalten
                self.ruht.append(t)
                self.log(f"FEHLER {t.key}: konto.json und Reserve unlesbar ({type(e).__name__}: {e}). Taktik ruht, Dateien bleiben liegen.")
        self.ersatz = self._ersatz_laden()
        self.naechster_versuch = 0.0
        self.pause = 60.0

    # -- Dateien -------------------------------------------------------------
    def _pfad(self, k: Konto) -> Path:
        return self.ordner / k.t.key / "konto.json"

    def _laden(self, k: Konto) -> Konto:
        p, reserve = self._pfad(k), self._pfad(k).with_name("konto.alt.json")
        if p.exists() or reserve.exists():
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                k.depot = Depot.aus_dict(d["depot"])
            except Exception as e:
                d = json.loads(reserve.read_text(encoding="utf-8"))
                k.depot = Depot.aus_dict(d["depot"])
                self.log(f"FEHLER {k.t.key}: konto.json {'unlesbar' if p.exists() else 'fehlt'} ({type(e).__name__}). Weiter mit der Reserve, Stand {d['letzter_tag']}")
            k.auftrag, k.orders, k.verlauf = d["auftrag"], d["orders"], [tuple(x) for x in d["verlauf"]]
            k.start, k.letzter_tag = d["start"], d["letzter_tag"]
            k.ausschuettungen, k.gemerkt = d.get("ausschuettungen", []), d.get("gemerkt", {})      # fehlen in Konten von vor dem 2026-12-30
        return k

    def _ersatz_laden(self) -> dict[str, dict[str, list[float]]]:
        """Die nachgebauten Tageskerzen: {ETF: {Datum: Kerze}}. Ist die Datei kaputt, werden die letzten 55 Tage neu nachgebaut."""
        p = self.ordner / "ersatz.json"
        if not p.exists():
            return {}
        try:
            return {s: dict(je_tag) for s, je_tag in json.loads(p.read_text(encoding="utf-8")).items()}
        except Exception as e:
            self.log(f"FEHLER ersatz.json unlesbar ({type(e).__name__}: {e}), nachgebaute Kerzen werden neu geholt")
            return {}

    def _speichern(self, k: Konto) -> None:
        try:
            brauchbar = "depot" in json.loads(self._pfad(k).read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):           # noch keine da oder kaputt: Dann bleibt die Reserve, wie sie ist
            brauchbar = False
        if brauchbar:
            shutil.copyfile(self._pfad(k), self._pfad(k).with_name("konto.alt.json"))      # Reserve, siehe _laden
        _write_json(self._pfad(k), dict(
            taktik=k.t.key, titel=k.t.titel, art="zielgewicht", aktualisiert=datetime.now(timezone.utc).isoformat(),
            konto_eur=round(k.depot.wert(), 2), start=k.start, letzter_tag=k.letzter_tag, auftrag=k.auftrag,
            depot=k.depot.als_dict(), ausschuettungen=k.ausschuettungen, gemerkt=k.gemerkt, orders=k.orders, verlauf=k.verlauf))
        ordner = self._pfad(k).parent
        try:
            with (ordner / "orders.csv").open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=ORDER_FELDER, delimiter=";", extrasaction="ignore")
                w.writeheader()
                w.writerows(k.orders)
            with (ordner / "equity.csv").open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["zeit", "konto_eur"])
                w.writerows((t, round(v, 4)) for t, v in k.verlauf)
        except OSError as e:             # z. B. gerade in Excel offen. Das Konto selbst steht schon in konto.json, das genuegt
            self.log(f"{k.t.key}: Tabelle nicht geschrieben, vielleicht in Excel offen ({e}). Sie kommt beim naechsten Mal neu.")

    # -- Takt ------------------------------------------------------------------
    def offene(self, now_utc: datetime) -> list[tuple[Konto, date]]:
        """Konten, die noch nicht bis zum letzten fertigen Handelstag abgerechnet sind, jeweils mit diesem Tag."""
        out = []
        for k in self.konten:
            if any(s in k.t.etfs for s in k.t.signale):      # Geteiltes Konto: Tage, an denen nur Xetra offen war, zaehlen mit
                fd = md.last_final_day(now_utc, NACH_US_SCHLUSS_MIN, lambda d: md.is_trading_day(d) or xetra_offen(d))
            else:
                fd = md.last_final_day(now_utc, NACH_US_SCHLUSS_MIN)
            # Erststart erst am Abend: Tagsueber waere der Kaufkurs von heute frueh schon bekannt
            if k.letzter_tag < str(fd) and (k.letzter_tag or now_utc < eroeffnung_nach(fd)):
                out.append((k, fd))
        return out

    def lauf(self, now_utc: datetime | None = None) -> bool:
        """Vom Dauerlauf alle paar Sekunden aufgerufen. Tut nur etwas, wenn ein Handelstag neu abgeschlossen ist.
        Rueckgabe: True, wenn mindestens eine Taktik abgerechnet wurde."""
        now_utc = now_utc or datetime.now(timezone.utc)
        offen = self.offene(now_utc)
        if not offen or now_utc.timestamp() < self.naechster_versuch:
            return False
        try:
            kerzen = md.drop_unfinished_daily(self.holen(sorted({s for k, _ in offen for s in (*k.t.signale, *k.t.etfs)})), max(fd for _, fd in offen))
        except Exception as e:
            self.gruende = {k.t.key: f"Abruf bei Yahoo gescheitert ({type(e).__name__}: {e})" for k, _ in offen}
            self._spaeter(now_utc, f"FEHLER Abruf ETF-Taktiken: {type(e).__name__}: {e}")
            return False
        self._luecken_fuellen(offen, kerzen)
        fertig, self.gruende = 0, {}
        for k, fd in offen:
            try:                         # jede Taktik fuer sich: eine kaputte oder ein fehlender Titel haelt die anderen nicht auf
                neu = copy.deepcopy(k)   # erst wenn alles geklappt hat und gespeichert ist, gilt der neue Stand
                self._abrechnen(neu, self._kerzen(k, kerzen, fd, now_utc), fd, now_utc)
                self.konten[self.konten.index(k)] = neu
                fertig += 1
            except Exception as e:       # RuntimeError: eigene Meldung in Klartext. Alles andere ist ein Programmfehler, da hilft sein Name
                self.gruende[k.t.key] = str(e) if type(e) is RuntimeError else f"{type(e).__name__}: {e}"
        if self.gruende:
            self._spaeter(now_utc, " | ".join(f"FEHLER {', '.join(konten)}: {grund}" for grund, konten in _zusammen(self.gruende).items()))
        else:
            self.pause, self.naechster_versuch = 60.0, 0.0
        return fertig > 0

    def _spaeter(self, now_utc: datetime, grund: str) -> None:
        """Nicht in jedem Takt neu bei Yahoo fragen: Pause verdoppeln, hoechstens 30 Minuten."""
        self.log(f"{grund} | naechster Versuch fruehestens in {self.pause:.0f} s")
        self.naechster_versuch = now_utc.timestamp() + self.pause
        self.pause = min(self.pause * 2, 1800.0)

    def _fehlende_tage(self, k: Konto, fd: date, etf: str, kerze: pd.DataFrame) -> list[pd.Timestamp]:
        """Xetra-Tage ohne Tageskerze, die dieses Konto braucht: alle seit der letzten Abrechnung, dazu deren Tag selbst (an seinem Schluss
        faellt ein Aktiensplit auf). Rechnet die Taktik aus dem ETF auch ihr Ziel (Geteiltes Konto), dazu die letzten Wochen. Aeltere
        Tage lassen sich nicht mehr nachbauen."""
        ab = date.fromisoformat(k.letzter_tag) if k.letzter_tag else fd
        if etf in k.t.signale:
            ab = min(ab, fd - timedelta(days=FENSTER_5M))
        return [d for d in pd.date_range(ab, fd) if xetra_offen(d.date()) and d not in kerze.index]

    def _luecken_fuellen(self, offen: list[tuple[Konto, date]], kerzen: dict, merken: bool = True) -> None:
        """Fehlende Xetra-Tageskerzen aus 5-Minuten-Kerzen bauen und in self.ersatz legen. Hoechstens ein Zusatzabruf je Lauf, fuer alle
        ETFs zusammen. Klappt er nicht, fehlt die Kerze eben, und _kerzen entscheidet, was das fuer jedes Konto heisst."""
        fehlt: dict[str, set] = {}
        self.ohne_5m = {}
        for k, fd in offen:
            for s in k.t.etfs:
                if s in kerzen:
                    da = {tag for tag, zeile in self.ersatz.get(s, {}).items() if not veraltet(kerzen[s], tag, zeile)}
                    fehlt.setdefault(s, set()).update(d for d in self._fehlende_tage(k, fd, s, kerzen[s]) if str(d.date()) not in da)
        if not any(fehlt.values()):
            return
        try:
            gebaut = alle_tage_aus_5m(self.holen_5m(sorted(fehlt)))
        except Exception as e:
            self.log(f"5-Minuten-Kerzen nicht geladen ({type(e).__name__}: {e})")
            self.ohne_5m = dict.fromkeys(fehlt, "der Abruf der 5-Minuten-Kerzen ist gescheitert")
            return
        self.ohne_5m = {s: "auch 5-Minuten-Kerzen kamen keine" for s in fehlt if s not in gebaut}
        neue = 0
        for s in sorted(set(fehlt) & set(gebaut)):
            neu = gebaut[s][gebaut[s].index.isin(sorted(fehlt[s]))]
            if len(neu):
                self.ersatz.setdefault(s, {}).update({str(d.date()): [float(r[x]) for x in KERZE] for d, r in neu.iterrows()})
                self.log(f"{s}: Tageskerze fehlt bei Yahoo, aus 5-Minuten-Kerzen gebaut: {', '.join(str(d.date()) for d in neu.index)}")
                neue += len(neu)
        if neue and merken:
            try:
                _write_json(self.ordner / "ersatz.json", self.ersatz)
            except OSError as e:         # Gerechnet wird trotzdem damit, nur steht die Kerze beim naechsten Start nicht mehr da
                self.log(f"FEHLER ersatz.json nicht gespeichert ({type(e).__name__}: {e})")

    def _kerzen(self, k: Konto, kerzen: dict, fd: date, now_utc: datetime) -> dict[str, pd.DataFrame]:
        """Kerzen fuer eine Taktik, geprueft. Fehlt eine, die es geben muesste: Fehler, dann spaeter noch einmal.
        Fehlt eine aus den Tagen davor (der PC war aus, oder das Konto startet gerade), koennte man ohne sie rechnen, aber vielleicht
        falsch. Also erst ein paar Mal neu versuchen (VERSUCHE). Danach wird ohne sie gerechnet, und das steht im Protokoll: Sonst hinge
        das Konto fuer immer, wenn Yahoo sie nie liefert."""
        kz, luecken = {}, []
        us_tag = fd
        while not md.is_trading_day(us_tag):                  # nur am Abend eines US-Feiertags ein anderer Tag als fd
            us_tag -= timedelta(days=1)
        for s in k.t.signale:
            if s not in k.t.etfs and (s not in kerzen or pd.Timestamp(us_tag) not in kerzen[s].index):
                raise RuntimeError(f"Tageskerze {us_tag} fuer {s} noch nicht bei Yahoo")
            if s not in k.t.etfs and k.letzter_tag:            # jeder Schluss seit der letzten Abrechnung war ein eigenes Ziel
                aus = [d for d in pd.date_range(k.letzter_tag, us_tag)[1:] if md.is_trading_day(d.date()) and d not in kerzen[s].index]
                if aus:
                    luecken.append(f"{s}: Bei Yahoo fehlt die Tageskerze {_tage_text(aus)}, damit auch das Ziel fuer den Handelstag danach")
            if s in kerzen and len(kerzen[s]) < k.t.historie:  # abgeschnittene Antwort, nicht als „kein Signal“ verbuchen
                raise RuntimeError(f"nur {len(kerzen[s])} Kerzen fuer {s}, {k.t.historie} noetig")
        spaet = now_utc.astimezone(BERLIN) >= datetime.combine(fd + timedelta(days=1), dtime(8, 0), BERLIN)
        for s in dict.fromkeys((*k.t.signale, *k.t.etfs)):    # jeder Titel einmal, auch wenn er Signal und ETF zugleich ist
            if s not in kerzen:
                raise RuntimeError(f"keine Kurse fuer {s}")
            kz[s] = kerzen[s] if s not in k.t.etfs else mit_ersatz(kerzen[s], self.ersatz.get(s, {}))
            kz[s] = kz[s][kz[s].index <= pd.Timestamp(fd)]
            if s in k.t.etfs and xetra_offen(fd) and pd.Timestamp(fd) not in kz[s].index:
                if s not in k.pflicht:
                    self.log(f"{s}: keine Xetra-Kerze fuer {fd} bei Yahoo, es gilt der letzte Kurs")
                elif not spaet:
                    raise RuntimeError(f"Xetra-Kerze {fd} fuer {s} noch nicht bei Yahoo")
                else:
                    self.log(f"{s}: keine Xetra-Kerze fuer {fd} bei Yahoo, der Auftrag gilt am naechsten Handelstag")
        for s in [s for s in k.pflicht if s in self.ohne_5m]:
            aus = [d for d in self._fehlende_tage(k, fd, s, kz[s]) if k.letzter_tag < str(d.date()) < str(fd)]
            if aus:
                luecken.append(f"{s}: Bei Yahoo fehlt die Tageskerze {_tage_text(aus)}, {self.ohne_5m[s]}")
        self.versuche[k.t.key] = self.versuche.get(k.t.key, 0) + 1 if luecken else 0
        if 0 < self.versuche[k.t.key] < VERSUCHE:
            raise RuntimeError(" / ".join(luecken))
        for text in luecken:
            self.log(f"{k.t.key}: {text}. Nach {VERSUCHE} Versuchen wird ohne sie gerechnet")
        return kz

    def _abrechnen(self, k: Konto, kz: dict, fd: date, now_utc: datetime) -> None:
        jetzt = _utc(now_utc)
        meldungen = k.kurs_korrektur(kz)
        self._sprung_pruefen(k, kz, fd)
        if not k.letzter_tag:
            # Erster Lauf: nichts nachspielen, nur das Ziel fuer den naechsten Xetra-Tag bilden
            ziel, grund = k.neues_ziel(k.schlusskurse(kz))
            k.auftrag = dict(ziel=ziel, grund=grund, signal_tag=str(fd), erstellt=jetzt)
            k.start = k.letzter_tag = str(fd)
            for s in k.t.etfs:
                k.depot.kurs[s], k.depot.kurs_tag[s] = float(kz[s]["close"].iloc[-1]), str(kz[s].index[-1].date())
            meldungen = [f"gestartet mit {k.depot.wert():.0f} EUR, Ziel ab naechstem Handelstag: {_ziel_text(ziel)} ({grund})"]
        else:
            gebucht = len(k.ausschuettungen)
            for d in pd.date_range(k.letzter_tag, fd)[1:-1]:  # die Tage dazwischen: Kam ein Kurs auch spaeter nicht, soll man es lesen koennen
                ohne = [s for s in k.pflicht if d not in kz[s].index]
                if ohne and xetra_offen(d.date()):
                    meldungen.append(f"{', '.join(ohne)}: auch spaeter keine Xetra-Kerze fuer {d.date()}, an diesem Tag wurde nicht gehandelt")
            for d in tage(kz, k.letzter_tag, fd):
                meldungen += [f"{o['seite']} {o['stueck']:.4f} {o['etf']} zu {o['kurs']:.2f} am {o['datum']}"
                              f"{' (nachgeholt)' if o['nachgeholt'] else ''}, Anteil {o['anteil_vorher']:.0%} -> "
                              f"{o['anteil_nachher']:.0%} ({o['grund']})" for o in k.tag_verarbeiten(d, kz, jetzt)]
            meldungen += [f"Ausschuettung {s} am {tag}: {faktor - 1:.2%}, wieder angelegt in {mehr:.4f} Stueck"
                          for s, tag, faktor, mehr in k.ausschuettungen[gebucht:] if mehr]
            k.letzter_tag = max(k.letzter_tag, str(fd))
            meldungen.append(f"bis {fd} abgerechnet, Konto {k.depot.wert():.2f} EUR, Ziel "
                             f"{_ziel_text(k.auftrag['ziel']) if k.auftrag else 'keins (zu wenig Daten)'}")
        self._speichern(k)
        for m in meldungen:
            self.log(f"{k.t.key}: {m}")

    @staticmethod
    def _sprung_pruefen(k: Konto, kz: dict, fd: date) -> None:
        """Springt ein ETF um mehr als 20 %, ist das ein Split, den Yahoo noch nicht ueberall eingerechnet hat, oder ein
        Datenfehler. Dann nicht abrechnen, sondern warten, bis die Kurse zusammenpassen. Dasselbe gilt fuer die Schlusskurse,
        aus denen die Taktik ihr Ziel bildet: geprueft ab 25 Boersentagen vor dem letzten abgerechneten Tag, bei ETFs (Rotation)
        so weit zurueck, wie die Taktik schaut. Eine Ausschuettung ist kein Sprung (rund 2 %)."""
        for s, c in k.schlusskurse(kz).items():
            c = c.dropna()
            zurueck = k.t.historie if s in k.t.etfs else 25
            c = c.iloc[max(0, int((c.index <= pd.Timestamp(k.letzter_tag or fd)).sum()) - zurueck):]
            sprung = c.pct_change().abs()
            if (c <= 0).any() or (sprung > SPRUNG).any():
                tag = c.index[c <= 0][0] if (c <= 0).any() else sprung.idxmax()
                raise RuntimeError(f"{s}: Schlusskurs {c[tag]:.2f} am {tag.date()} passt nicht zum Vortag: Datenfehler, nicht abgerechnet")
        for s in k.t.etfs:
            alt = k.depot.kurs.get(s)
            for d in tage({s: kz[s]}, k.depot.kurs_tag.get(s, ""), fd) if alt else []:
                for feld in ("open", "close"):
                    neu = float(kz[s].at[d, feld])
                    if feld == "open" and not neu > 0 and k.nur_frische_eroeffnung:
                        continue                              # keine Eroeffnung: wird zum Schluss gehandelt
                    if abs(neu / alt - 1) > SPRUNG:
                        raise RuntimeError(f"{s} springt am {d.date()} von {alt:.2f} auf {neu:.2f}: Split oder Datenfehler, nicht abgerechnet")
                    alt = neu
        for s in k.schuettet_aus:
            for d, faktor in ausschuettungen(kz[s]).items():
                if faktor > 1 + AUSSCHUETTUNG_MAX and str(d.date()) > k.start:
                    raise RuntimeError(f"{s}: Ausschuettung von {faktor - 1:.0%} am {d.date()} ist unglaubwuerdig: Datenfehler, nicht abgerechnet")

    def lebenszeichen(self) -> list[str]:
        return [f"{k.t.key} {k.depot.wert():.2f}" + "".join(f" [{s} {k.depot.anteil(s):.0%}]" for s in k.t.etfs
                if k.depot.stueck.get(s)) for k in self.konten]


def _tage_text(tage_: list[pd.Timestamp]) -> str:
    """„2027-01-11, 2027-01-12“. Bei vielen Tagen nur die ersten und die Zahl."""
    text = ", ".join(str(d.date()) for d in tage_[:5])
    return text if len(tage_) <= 5 else f"{text} und {len(tage_) - 5} weitere"


def _zusammen(gruende: dict[str, str]) -> dict[str, list[str]]:
    """{Grund: [Konten]}: Haben mehrere Konten denselben Grund, steht er nur einmal im Protokoll."""
    je: dict[str, list[str]] = {}
    for konto, grund in gruende.items():
        je.setdefault(grund, []).append(konto)
    return je


def _ziel_text(ziel: dict[str, float]) -> str:
    return ", ".join(f"{s} {z:.0%}" for s, z in ziel.items()) or "alles Bargeld"


# ---------------------------------------------------------------------------
def bericht_zeilen(ordner: Path | None = None) -> list[str]:
    """Abschnitt fuer den gemeinsamen Bericht (sim/paper.py report)."""
    from sim.metrics import fmt
    L = ["## ETF-Taktiken mit Zielgewicht (Papier)", "",
         "Je 1.000 € Start, Kosten 0,05 % je Richtung, Handel zur Xetra-Eröffnung nach dem Signal. Messlatte ist die letzte Zeile.", "",
         "| Taktik | Start | Konto | seit Start | Max-DD | investiert | Ziel nächster Tag | Orders | Signal |",
         "|---|---|---|---|---|---|---|---|---|"]
    for t in TAKTIKEN():
        p = (ordner or DATA) / t.key / "konto.json"
        if not p.exists():
            L.append(f"| {t.titel} | noch nicht gestartet | | | | | | | |")
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            dep = Depot.aus_dict(d["depot"])
        except Exception as e:
            L.append(f"| {t.titel} | konto.json unlesbar ({type(e).__name__}) | | | | | | | |")
            continue
        z = kennzahlen([tuple(x) for x in d.get("verlauf", [])])
        a = d.get("auftrag") or {}
        L.append(f"| {t.titel} | {d.get('start', '–')} | {fmt(dep.wert())} € | {fmt(z['rendite_pct'], 2, ' %')} | "
                 f"{fmt(z['max_dd_pct'], 1, ' %')} | {fmt(sum(dep.anteil(s) for s in t.etfs) * 100, 0, ' %')} | "
                 f"{_ziel_text(a.get('ziel', {})) if a else '–'} | {len(d.get('orders', []))} | {a.get('grund', '–')} |")
    return L + ["", f"Das Ziel ändert sich fast täglich, gehandelt wird erst ab einem Mindestabstand oder bei Ziel 0. {_schwellen_text()}"]


def _schwellen_text() -> str:
    """„Mindestabstand: 10 Punkte bei …, 5 Punkte bei …“, direkt aus den Taktiken, damit der Text immer zur Rechnung passt."""
    je: dict[float, list[str]] = {}
    for t in TAKTIKEN():
        je.setdefault(round(t.schwelle * 100, 1), []).append(f"„{t.titel}“" + (" (je ETF)" if len(t.etfs) > 1 else ""))
    return "Mindestabstand: " + "; ".join(f"{punkte:g} Punkte bei {', '.join(namen)}" for punkte, namen in sorted(je.items(), reverse=True)) + "."


def _laden_lang(ab: str) -> dict[str, pd.DataFrame]:
    """Lange Historie fuer den Backtest: zuerst Kerzen-Archiv auf diesem Rechner. Was dort fehlt, kommt von Yahoo. Auch ETFs mit
    Ausschuettungen (IUSM), denn die Spalte `wert` hat nur Yahoo."""
    syms = sorted({s for t in TAKTIKEN() for s in (*t.signale, *t.etfs)})
    db = Path(os.environ.get("KERZEN_DB") or Path.home() / "trading212-daten" / "kerzen.db")
    out = {}
    if db.exists():
        import sqlite3
        con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        for s in syms:
            g = pd.read_sql("select ts, open, high, low, close, volume from kerzen where symbol=? and intervall='1d' "
                            "order by ts", con, params=(s,))
            g.index = pd.to_datetime(g.pop("ts"), unit="s").dt.normalize()
            g = g.dropna(subset=["open", "close"])
            if len(g) and not con.execute("select count(*) from dividenden where symbol=?", (s,)).fetchone()[0]:
                out[s] = g[~g.index.duplicated(keep="last")]
        con.close()
    fehlt = [s for s in syms if s not in out]
    if fehlt:
        start = (date.fromisoformat(ab) - timedelta(days=400)).isoformat()
        try:
            out.update(md.download(fehlt, "1d", start=start, wert=True))
        except Exception as e:                                # ohne Netz geht wenigstens, was im Archiv liegt
            print(f"Yahoo liefert nichts ({type(e).__name__}: {e}), es fehlen: {', '.join(fehlt)}")
    return out


def backtest(ab: str) -> str:
    from sim.metrics import fmt
    kerzen = _laden_lang(ab)
    L = [f"# ETF-Taktiken, Backtest ab {ab} (gleicher Code wie der Papierhandel)", "",
         "| Taktik | Ø Monat | Max-DD | Calmar | Rendite gesamt | Orders |", "|---|---|---|---|---|---|"]
    for t in TAKTIKEN():
        fehlt = [s for s in (*t.signale, *t.etfs) if s not in kerzen]
        if fehlt:
            L.append(f"| {t.titel} | keine Kurse für {', '.join(dict.fromkeys(fehlt))} | | | | |")
            continue
        k = rechnen(t, kerzen, ab)
        z = kennzahlen(k.verlauf)
        L.append(f"| {t.titel} | {fmt(z['monat_pct'], 2, ' %')} | {fmt(z['max_dd_pct'], 1, ' %')} | {fmt(z['calmar'])} | "
                 f"{fmt(z['rendite_pct'], 1, ' %')} | {len(k.orders)} |")
    return "\n".join(L)


def _ab_start(k: Konto) -> Konto:
    """Dasselbe Konto, als waere es seit dem Start nie abgerechnet worden: So zaehlen alle fehlenden Tage seit dem Start."""
    x = Konto(k.t)
    x.letzter_tag = k.start
    return x


def abgleich(ordner: Path | None = None, holen=None, holen_5m=None) -> str:
    """Rechnet das Papierkonto seit dem Start nach. Weicht es ab, stimmt etwas mit Kursen oder Code nicht."""
    ep = EtfPapier(ordner=ordner, log=lambda m: None, holen=holen, holen_5m=holen_5m)
    aktiv = [k for k in ep.konten if k.start]
    if not aktiv:
        return "Noch kein Papierkonto gestartet."
    von = date.fromisoformat(min(k.start for k in aktiv)) - timedelta(days=400)       # genug fuer den 200-Tage-Durchschnitt
    kerzen = ep.holen(sorted({s for k in aktiv for s in (*k.t.signale, *k.t.etfs)}), von.isoformat())
    # Fehlende Tage fuellen wie im Papierhandel: gemerkte Kerzen, sonst neu gebaut. Hier wird nur gelesen, nichts gespeichert
    ep._luecken_fuellen([(_ab_start(k), date.fromisoformat(k.letzter_tag)) for k in aktiv], kerzen, merken=False)
    kerzen = {s: mit_ersatz(g, ep.ersatz.get(s, {})) for s, g in kerzen.items()}
    L = []
    for k in aktiv:
        ab = (date.fromisoformat(k.start) + timedelta(days=1)).isoformat()
        soll = rechnen(k.t, kerzen, ab, k.letzter_tag).depot.wert() if k.verlauf else START_CAPITAL
        ist = k.depot.wert()
        ok = abs(ist / soll - 1) < 0.002
        L.append(f"{'OK      ' if ok else 'PRUEFEN '} {k.t.key}: Papier {ist:.2f} EUR, Nachrechnung {soll:.2f} EUR ({(ist / soll - 1) * 100:+.2f} %)")
    return "\n".join(L)


# ---------------------------------------------------------------------------
@contextmanager
def _sperre(datei: Path):
    """Laesst je Ordner nur einen Abendlauf zu. Ergebnis: True = frei, dieser Lauf ist dran.
    Das Betriebssystem haelt die Datei fest, solange das Programm laeuft, und gibt sie danach von selbst frei, auch nach einem
    Absturz oder Stromausfall. Deshalb kann nie eine alte Sperre liegen bleiben, die Datei selbst darf stehen bleiben."""
    with datei.open("a+b") as f:
        try:
            if os.name == "nt":          # Windows
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:                        # Mac, Linux
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            frei = True
        except OSError:
            frei = False
        try:
            yield frei
        finally:
            if frei and os.name == "nt":
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def abend(minuten: float, ordner: Path | None = None, holen=None, holen_5m=None, uhr=None, warten=time.sleep) -> int:
    """Alle Papierkonten bis zum letzten fertigen Handelstag abrechnen, dann aufhoeren. Fehlen noch Kurse, mit den Pausen aus
    _spaeter weiter versuchen, hoechstens `minuten` lang. Rueckgabe = Exit-Code: 0 alles abgerechnet oder nichts zu tun, 1 es fehlt etwas.
    uhr und warten sind nur fuer die Tests da (sonst muessten sie stundenlang warten)."""
    ordner = Path(ordner or DATA)
    ordner.mkdir(parents=True, exist_ok=True)
    uhr = uhr or (lambda: datetime.now(timezone.utc))

    def log(text: str) -> None:
        zeile = f"{uhr().astimezone(BERLIN):%Y-%m-%d %H:%M:%S} {text}"
        print(zeile, flush=True)
        try:
            with (ordner / "abend.log").open("a", encoding="utf-8") as f:
                f.write(zeile + "\n")
        except OSError as e:             # Protokoll gesperrt oder Platte voll: Abgerechnet wird trotzdem
            print(f"abend.log nicht geschrieben ({e})", flush=True)

    with _sperre(ordner / "abend.sperre") as frei:
        if not frei:
            log("In diesem Ordner laeuft schon ein Abendlauf. Dieser hier macht nichts.")
            return 0
        try:
            p = EtfPapier(ordner=ordner, log=log, holen=holen, holen_5m=holen_5m)
            ende = uhr() + timedelta(minutes=minuten)
            etwas_zu_tun = bool(p.offene(uhr()))
            while p.offene(uhr()):
                p.lauf(uhr())
                jetzt = uhr()
                if not p.offene(jetzt) or jetzt >= ende:
                    break
                weiter = min(p.naechster_versuch, ende.timestamp())
                warten(max(weiter - jetzt.timestamp(), 1.0))
                if uhr() >= ende:
                    p.naechster_versuch = 0.0                 # die Zeit ist um: ein letzter Versuch, ohne die lange Pause abzuwarten
            fehlt = [f"{', '.join(titel)} ({grund})" for grund, titel in _zusammen(
                {f"{k.t.titel} bis {fd}": p.gruende.get(k.t.key, "nicht abgerechnet") for k, fd in p.offene(uhr())}).items()]
            fehlt += [f"{t.titel} (konto.json und Reserve unlesbar)" for t in p.ruht]
            if fehlt:
                log("Es fehlt noch: " + "; ".join(fehlt))
                return 1
            log(f"{'Fertig.' if etwas_zu_tun else 'Nichts zu tun.'} {_stand_text(p, uhr())}")
            return 0
        except Exception:                # Programmfehler: Er soll im Protokoll stehen, mit der Stelle im Code
            log(f"FEHLER, abgebrochen: {traceback.format_exc()}")
            return 1


def _stand_text(p: EtfPapier, now_utc: datetime) -> str:
    """Bis wann ist abgerechnet, und wann lohnt sich der naechste Aufruf? Fuer jemanden, der den Befehl zu frueh startet."""
    neu = [k.t.titel for k in p.konten if not k.letzter_tag]
    text = [f"Alle Konten sind bis {min(k.letzter_tag for k in p.konten if k.letzter_tag)} abgerechnet."] if len(neu) < len(p.konten) else []
    if neu:
        text.append(f"Noch nicht gestartet: {', '.join(neu)}. Sie starten erst am Abend, denn der Kaufkurs von heute frueh ist schon bekannt.")
    heute = md.now_et(now_utc).date()
    if md.is_trading_day(heute) or xetra_offen(heute):
        fertig = md.session_times(heute)[1] + timedelta(minutes=NACH_US_SCHLUSS_MIN)
        if now_utc < fertig:
            text.append(f"Der heutige Tag laesst sich ab {fertig.astimezone(BERLIN):%H:%M} Uhr abrechnen.")
    return " ".join(text)


def main(argv: list[str]) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    a = argparse.ArgumentParser(prog="python -m sim.etf_papier", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("befehl", nargs="?", choices=["abend", "bericht", "abgleich", "backtest"])
    a.add_argument("--minuten", type=float, default=240, help="abend: hoechstens so lange auf fehlende Kurse warten (mindestens 20, sonst kommt es nie zu VERSUCHE Versuchen)")
    a.add_argument("--ordner", type=Path, help="abend, bericht, abgleich: Ordner mit den Konten")
    a.add_argument("--ab", default="2021-01-01", help="backtest: erster Tag")
    x = a.parse_args(argv[1:])
    if x.befehl == "abend":
        return abend(x.minuten, x.ordner)
    if x.befehl == "backtest":
        print(backtest(x.ab))
    elif x.befehl == "abgleich":
        print(abgleich(x.ordner))
    elif x.befehl == "bericht":
        print("\n".join(bericht_zeilen(x.ordner)))
    else:
        a.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
