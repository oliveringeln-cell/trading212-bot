"""Störungen für den ETF-Modus. Werkzeug und die einfachen Arten (Netz, Server, Yahoo, Neustart) kommen aus stoerungen.py.

Der ETF-Modus handelt nur alle paar Wochen. Damit ein kurzer Lauf überhaupt etwas trifft, beginnt er kurz vor einer
Umschichtung: Am ersten Tag kauft der Bot, 2 bis 6 Handelstage später ändert sich das Ziel so stark, dass er wieder
handeln muss (`zweite`). Die Störungen liegen meist rund um 9:15 Uhr oder direkt an einer Order.

Zu jedem Lauf gehört ein Mensch. Er sieht einmal am Tag nach und tut nach 0,4 bis 3 Tagen, was in den Meldungen des Bots
steht: Sperre lösen, eigene Stücke eintragen, Not-Aus freigeben, Pause aufheben.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import sqlite3
from bisect import bisect_left
from pathlib import Path
from typing import Optional

import httpx
import pandas as pd

from sim.replay.broker import ETF, Fill, Order
from sim.replay.kurse import BERLIN, NOTENBANK, UNSINN, XETRA_VERZUG_S, lese_tage, oeffne_archiv
from sim.replay.stoerungen import Stoerer, rng_fuer
from sim.replay.uhr import UhrSperre
from sim.zielgewichte import NASDAQ, NASDAQ_ETF, H1Bremse

ARTEN = {
    "antwort_verloren": "Order angenommen, die Antwort kommt nie an",
    "netz_weg": "Netz 1 bis 90 Minuten weg, auch mitten in der Order",
    "zu_viele_anfragen": "Serien von 429-Antworten",
    "serverfehler": "Serien von 5xx-Antworten, Orders mal angenommen, mal nicht",
    "yahoo_aus": "Yahoo antwortet nicht oder leer",
    "schluss_spaet": "Der Nasdaq-Schluss von gestern steht erst im Lauf des Tages bei Yahoo",
    "schluss_fehlt": "Einer der letzten 21 Nasdaq-Schlusskurse fehlt tagelang",
    "yahoo_unsinn": "Ein Schlusskurs ist leer, null, zehnfach oder der vom Vortag",
    "kurs_falsch": "Yahoo zeigt für den ETF heute einen Kurs, der 2 bis 20 % daneben liegt",
    "neustart": "Neustart an beliebiger Stelle, auch direkt nach einer Order",
    "kurz_vor_schluss": "Rechner aus, erst kurz vor Ende des Handelsfensters wieder an",
    "spaet_sichtbar": "Ausführungen erscheinen Sekunden bis Stunden später in Depot und Historie",
    "teilausfuehrung": "Orders werden nur zum Teil ausgeführt, der Rest später oder nie",
    "order_haengt": "Order angenommen, aber erst Minuten bis einen Tag später ausgeführt, oder vom Broker verworfen",
    "boerse_zu": "Xetra bleibt am Tag der Umschichtung überraschend geschlossen",
    "hand_verkauf": "Ein Mensch verkauft die Stücke des Bots oder einen Teil davon in der App",
    "hand_kauf": "Ein Mensch kauft denselben ETF in der App, auch im selben Moment wie der Bot",
    "geld_bewegt": "Ein Mensch zahlt Geld ein oder hebt welches ab",
    "kursluecke": "Kurssprung des ETF um -25 bis +20 Prozent",
    "kill_switch": "Not-Aus löst aus (Schwelle im Test 1,5 %) vor einem fälligen Kauf, danach kaputte Datei, Freigabe oder Neustart",
    "tageslimit": "Tageslimit erreicht (Schwelle im Test 0,4 %) am Morgen eines fälligen Kaufs, danach Neustart",
    "aktiensplit": "Aktiensplit des ETF über Nacht",
    "pause": "Mensch pausiert den Bot vor einer fälligen Umschichtung, danach startet der Prozess neu",
    "not_aus": "Notfall-Knopf, auch mitten in der Order, oft mit einem zweiten Problem; danach startet mal das Programm von selbst, mal ein Mensch",
    "datei_kaputt": "Stromausfall beim Schreiben: eine der Merk-Dateien ist leer oder abgeschnitten",
    "platte_voll": "Festplatte voll oder journal.db von einem anderen Programm gesperrt, auch direkt nach einer Order",
    "uhr_falsch": "Die Uhr des Rechners geht bis zu 110 Sekunden falsch, dazu eine Order mit Problem",
    "depot_leer": "Trading 212 meldet das Depot ein- bis dreimal leer, obwohl Stücke darin liegen, dazu eine Order mit Problem",
    "historie_je_teil": "Orders werden in zwei Teilen ausgeführt, und die Historie zeigt je Teil eine Zeile (ob es das gibt, ist nicht gemessen)",
    "gemischt": "Vier Arten gleichzeitig",
}
# Ohne --art sagt der Startwert, welche dieser 30 Arten drankommt (Startwert modulo 30). Deshalb bleibt die Liste, wie sie ist: Sonst löste ein
# alter Startwert plötzlich etwas anderes aus. Neue Arten kommen in ARTEN dazu, gerechnet werden sie nur mit --art
STANDARD = list(ARTEN)
ARTEN |= {
    "notenbank_aus": "Die US-Notenbank (zweite Quelle für den Nasdaq-100) ist Stunden bis zwei Wochen nicht zu erreichen",
    "notenbank_spaet": "Der Nasdaq-Schluss von gestern steht bei der Notenbank erst gegen Mittag",
    "notenbank_falsch": "Einer der letzten 21 Nasdaq-Schlusskurse der Notenbank liegt 0,1 bis 3 % daneben",
    "schluss_falsch": "Yahoos letzter Nasdaq-Schluss liegt 0,3 bis 10 % daneben",
}
_ZWEITE = next(iter(NOTENBANK))            # so heißt die zweite Quelle beim Bot
_MISCHBAR = ("antwort_verloren", "netz_weg", "zu_viele_anfragen", "serverfehler", "yahoo_aus", "schluss_spaet", "neustart", "kurz_vor_schluss",
             "spaet_sichtbar", "teilausfuehrung", "order_haengt", "boerse_zu", "hand_verkauf", "hand_kauf", "geld_bewegt", "kursluecke",
             "yahoo_unsinn", "platte_voll", "depot_leer")
_ORDER_PROBLEM = ("antwort_verloren", "teilausfuehrung", "order_haengt", "spaet_sichtbar")      # der Ausgang einer Order bleibt eine Weile offen
EINSTELLUNGEN = {"kill_switch": {"equity_kill_pct": 1.5}, "tageslimit": {"daily_drawdown_limit_pct": 0.4}}
NACHLAUF = {"kill_switch": 18, "pause": 14, "hand_kauf": 14, "hand_verkauf": 14}
NACHLAUF_NORMAL = 12                       # Handelstage nach dem ersten Kauf
HOECHSTENS_TAGE = 45                       # Kalendertage, falls es nie zu einem Kauf kommt
NUR_VOR_KAUF = ("tageslimit", "kill_switch")      # hier muss die zweite Umschichtung ein Kauf sein, sonst gibt es nichts zu verhindern


def starttage(von: str, bis: str, db: Optional[str] = None) -> list[dict]:
    """Starttage, nach denen der Bot bald ein zweites Mal umschichtet: {von, zweite, richtung}. Überschlagen mit Eröffnungskursen,
    der Bot selbst kann an Grenzfällen einen Tag danebenliegen."""
    con = oeffne_archiv(db)
    try:
        a = lese_tage(con, [NASDAQ, NASDAQ_ETF], dt.date.fromisoformat(von) - dt.timedelta(days=420), dt.date.fromisoformat(bis))
    finally:
        con.close()
    index, etf, taktik = a[NASDAQ], a[NASDAQ_ETF], H1Bremse()
    schluss, tage = pd.Series(index[:, 4]), [int(x) for x in index[:, 0]]
    ab, ziele, out = dt.date.fromisoformat(von).toordinal(), {}, []

    def ziel(tag: int) -> float:
        i = bisect_left(tage, tag)
        if i not in ziele:
            ziele[i] = taktik.ziel({NASDAQ: schluss.iloc[max(0, i - 260):i]})[0][NASDAQ_ETF]
        return ziele[i]
    for i in range(len(etf) - 7):
        start = int(etf[i, 0])
        if start < ab or ziel(start) < 0.25:
            continue
        z0, auf = ziel(start), etf[i, 1]
        for j in range(1, 7):
            tag, wert = int(etf[i + j, 0]), z0 * etf[i + j, 1] / auf
            anteil, z = wert / (1 - z0 + wert), ziel(tag)
            if abs(z - anteil) > taktik.schwelle + 0.003 or z == 0:
                if j >= 2:
                    out.append(dict(von=dt.date.fromordinal(start).isoformat(), zweite=dt.date.fromordinal(tag).isoformat(),
                                    richtung="KAUF" if z > anteil else "VERKAUF"))
                break
    return out


def lauf_daten(startwert: int, art: str, tage: list[dict]) -> dict:
    """Zeitraum und Einstellungen des Störungslaufs mit diesem Startwert. Mal ist der Einsatz 50, mal 100 Prozent."""
    zufall = rng_fuer("start_etf", startwert)
    t = zufall.choice([x for x in tage if art not in NUR_VOR_KAUF or x["richtung"] == "KAUF"])
    bis = (dt.date.fromisoformat(t["von"]) + dt.timedelta(days=HOECHSTENS_TAGE)).isoformat()
    einsatz = {"strategy_mode": "etf", "etf_einsatz_pct": zufall.choice([50.0, 100.0])}
    return dict(von=t["von"], bis=bis, nachlauf_tage=NACHLAUF.get(art, NACHLAUF_NORMAL), einstellungen={**einsatz, **EINSTELLUNGEN.get(art, {})},
                stoerung={"art": art, "startwert": startwert, "zweite": t["zweite"]})


class StoererEtf(Stoerer):
    ARTEN, MISCHBAR = ARTEN, _MISCHBAR
    DATEIEN = ["etf_modus.json", "equity_guard.json", "tagesstart.json", "order_unklar.json", "schalter.json"]

    def __init__(self, replay, konfig: dict):
        self.tk, self.sym = ETF["t212_ticker"], NASDAQ_ETF
        self.zweite = dt.date.fromisoformat(konfig["zweite"]).toordinal() if konfig.get("zweite") else 0
        self.boerse_zu: set[int] = set()                      # Tage, an denen die Börse überraschend zu bleibt
        self.mensch = rng_fuer("mensch", konfig["art"], konfig.get("startwert", 0))
        self._faellig_ab: dict[str, float] = {}
        self.platte_bis = self.journal_bis = 0.0              # bis dahin lassen sich Dateien bzw. das Journal nicht schreiben
        self.leer_noch = 0                                    # so viele Abfragen des Depots kommen noch leer zurück
        self.notenbank_fenster: list[tuple[float, float, str]] = []      # (von, bis, wie): solange antwortet die Notenbank nicht
        super().__init__(replay, konfig)
        self._plane_mensch()

    # -- Werkzeug ---------------------------------------------------------
    def _tag(self, versatz: int = 0) -> int:
        """Der Tag der zweiten Umschichtung (oder `versatz` Handelstage daneben)."""
        K = self.r.kalender
        erster = bisect_left(K._auf, self.r.uhr.start)
        i = bisect_left(K.tage, self.zweite) if self.zweite else erster + 3
        return K.tage[min(max(i + versatz, erster), len(K.tage) - 1)]

    def _verteile(self, je_tag: float, fn, sitzung: float = 0.25) -> None:
        """Zufällige Zeitpunkte: 60 % rund um 9:15 Uhr, der Rest über den Tag oder nachts. Am ersten Tag und am Tag der zweiten
        Umschichtung dreimal so viele."""
        K, wichtig = self.r.kalender, {self._tag(), self._tag(-10 ** 6)}
        for t in K.tage:
            if not self.uhr.jetzt <= K.auf[t] <= self.r.ende:
                continue
            n = je_tag * (3 if t in wichtig else 1)
            for _ in range(int(n) + (self.rng.random() < n % 1)):
                w = self.rng.random()
                if w < 0.6:
                    ts = K.auf[t] + self.rng.uniform(480, 2700)
                elif w < 0.6 + sitzung:
                    ts = self.rng.uniform(K.auf[t], K.zu[t])
                else:
                    ts = self.rng.uniform(K.auf[t] - 9 * 3600, K.auf[t] + 15 * 3600)
                self.uhr.wecker(max(ts, self.uhr.jetzt), fn)

    def _bis_zur_zweiten(self) -> float:
        """Zufälliger Zeitpunkt zwischen dem ersten Kauf und dem Morgen der zweiten Umschichtung."""
        K = self.r.kalender
        return self.rng.uniform(K.auf[self._tag(-10 ** 6)] + 3600, K.auf[self._tag()] + 600)

    def blind_bis(self) -> float:
        """Bis dahin konnte der Bot den Broker nicht zuverlässig fragen (für den Prüfer)."""
        return max([self.netz_aus_bis] + [b for a, b, _, _ in self.fehler_fenster if a <= self.uhr.jetzt])

    def _sprung(self, tk: str, sym: str, ts: float, faktor: float) -> None:
        super()._sprung(tk, sym, ts, faktor)
        self.uhr.wecker(ts, lambda: self.r.pruefer.eingriff(XETRA_VERZUG_S))

    def _verlust(self, ts: float, von: float, bis: float) -> None:
        """Kurssprung nach unten, der das ganze Konto um `von` bis `bis` Prozent drückt."""
        pct = self.rng.uniform(von, bis)

        def los():
            self.broker.bis(self.uhr.jetzt)
            p = self.broker.pos.get(self.tk)
            anteil = p.menge * self.broker.geld(self.tk) / self.broker.eigenkapital() if p else 0.0
            if anteil > 0.05:
                faktor = max(0.6, 1 - pct / 100 / anteil)
                self._melde("kurssprung", f"Kurs springt um {(faktor - 1) * 100:+.1f} %", self.tk)
                self.kurse.schock(self.sym, self.uhr.jetzt, faktor)
                self.r.pruefer.eingriff(XETRA_VERZUG_S)
        self.uhr.wecker(ts, los)

    # -- Kurse und Börse ------------------------------------------------------
    def _yahoo(self, symbol: str, timeframe: str) -> Optional[str]:
        """Die Notenbank ist ein anderer Server als Yahoo: Sie hat ihre eigenen Ausfälle, nur ohne Netz sind beide weg."""
        if symbol != _ZWEITE:
            return super()._yahoo(symbol, timeframe)
        if self.uhr.jetzt < self.netz_aus_bis:
            return "leer"
        return next((wie for von, bis, wie in self.notenbank_fenster if von <= self.uhr.jetzt < bis), None)

    def _schluss_weg(self, tag: dt.date, von: float, bis: float, art: str, text: str, quelle: str = NASDAQ) -> None:
        """Yahoo (oder die Notenbank) zeigt den Nasdaq-Schluss dieses Tages von `von` bis `bis` nicht."""
        fehlt = self.kurse.fehlt.setdefault(quelle, set())

        def weg():
            fehlt.add(tag)
            self._melde(art, text + self.r.protokoll.uhr_text(bis))
        self.uhr.wecker(max(von, self.uhr.jetzt), weg)
        self.uhr.wecker(max(bis, self.uhr.jetzt), lambda: fehlt.discard(tag))

    def _plane_schluss_spaet(self) -> None:
        K, us = self.r.kalender, self.kurse.kalender
        for t in K.tage:
            if self.uhr.jetzt <= K.auf[t] <= self.r.ende and (t == self._tag() or self.rng.random() < 0.5):
                letzter = us.tage[bisect_left(us.tage, t) - 1]
                self._schluss_weg(dt.date.fromordinal(letzter), us.zu[letzter], K.auf[t] + self.rng.uniform(-0.3, 9) * 3600, "schluss_spaet",
                                  f"Yahoo zeigt den Nasdaq-Schluss vom {dt.date.fromordinal(letzter)} erst um ")

    def _plane_schluss_fehlt(self) -> None:
        K, us = self.r.kalender, self.kurse.kalender
        tag = us.tage[bisect_left(us.tage, self._tag()) - self.rng.randint(2, 20)]
        von = max(us.zu[tag] + 8 * 3600, self.uhr.jetzt)
        self._schluss_weg(dt.date.fromordinal(tag), von, K.auf[self._tag(self.rng.randint(0, 5))] + 14 * 3600, "schluss_fehlt",
                          f"Yahoo lässt den Nasdaq-Schluss vom {dt.date.fromordinal(tag)} aus bis ")

    def _plane_yahoo_unsinn(self) -> None:
        """Beim Nasdaq einer der letzten 21 Schlusskurse, beim ETF nur der letzte (die anderen benutzt der Bot nicht)."""
        K = self.r.kalender
        for t in K.tage:
            if not self.uhr.jetzt <= K.auf[t] <= self.r.ende or t != self._tag() and self.rng.random() < 0.6:
                continue
            sym = self.rng.choice([NASDAQ, NASDAQ, NASDAQ, self.sym])
            zurueck = 1 if sym == self.sym or self.rng.random() < 0.7 else self.rng.randint(2, 20)
            tage = self.kurse.kalender.tage if sym == NASDAQ else K.tage
            tag = dt.date.fromordinal(tage[bisect_left(tage, t) - zurueck])
            art = self.rng.choice([x for x in UNSINN if x != "der vom Vortag" or zurueck == 1])      # mitten drin merkt das niemand
            self._unsinn(sym, tag, art, K.auf[t] - 1800, K.auf[t] + self.rng.uniform(-0.3, 9) * 3600)

    def _unsinn(self, sym: str, tag: dt.date, art: str, von: float, bis: float) -> None:
        tage = self.kurse.unsinn.setdefault(sym, {})

        def an():
            tage[tag] = art
            self._melde("yahoo_unsinn", f"Yahoo zeigt als Schluss von {sym} am {tag} bis {self.r.protokoll.uhr_text(bis)}: {art}")
        self.uhr.wecker(max(von, self.uhr.jetzt), an)
        self.uhr.wecker(max(bis, self.uhr.jetzt), lambda: tage.pop(tag, None))

    def _plane_kurs_falsch(self) -> None:
        """Den Kurs von Yahoo nimmt der Bot nur, solange er keinen ETF hält, also vor allem beim ersten Kauf. Danach nennt ihn der Broker."""
        K = self.r.kalender
        for t in K.tage:
            if self.uhr.jetzt <= K.auf[t] <= self.r.ende and (t == self._tag(-10 ** 6) or self.rng.random() < 0.5):
                faktor = 1 + self.rng.uniform(0.02, 0.2) * (-1 if self.rng.random() < 0.6 else 1)
                self._schief(faktor, K.auf[t], K.auf[t] + self.rng.uniform(0.3, 9) * 3600)

    def _schief(self, faktor: float, von: float, bis: float) -> None:
        def an():
            self.kurse.schief[self.sym] = faktor
            self._melde("kurs_falsch", f"Yahoo zeigt den ETF bis {self.r.protokoll.uhr_text(bis)} um {(faktor - 1) * 100:+.1f} % falsch", self.tk)
        self.uhr.wecker(max(von, self.uhr.jetzt), an)
        self.uhr.wecker(max(bis, self.uhr.jetzt), lambda: self.kurse.schief.pop(self.sym, None))

    def _plane_notenbank_aus(self) -> None:
        """Mal fehlt sie nur an einem Morgen, mal länger als fünf Handelstage: Dann muss der Bot es melden."""
        for _ in range(self.rng.choice([1, 2])):
            von = max(self.r.kalender.auf[self._tag(self.rng.randint(-3, 0))] + self.rng.uniform(-6, 0.2) * 3600, self.uhr.jetzt)
            dauer, wie = self.rng.choice([3, 10, 30, 80, 250]) * self.rng.uniform(0.5, 1.5) * 3600, self.rng.choice(["haengt", "leer"])
            self.notenbank_fenster.append((von, von + dauer, wie))
            self.uhr.wecker(von, lambda bis=von + dauer: self._melde("notenbank_aus", "Die US-Notenbank ist nicht zu erreichen bis "
                                                                     + self.r.protokoll.uhr_text(bis)))

    def _plane_notenbank_spaet(self) -> None:
        K, us = self.r.kalender, self.kurse.kalender
        for t in K.tage:
            if self.uhr.jetzt <= K.auf[t] <= self.r.ende and (t == self._tag() or self.rng.random() < 0.5):
                letzter = us.tage[bisect_left(us.tage, t) - 1]
                self._schluss_weg(dt.date.fromordinal(letzter), us.zu[letzter], K.auf[t] + self.rng.uniform(1, 6) * 3600, "notenbank_spaet",
                                  f"Die US-Notenbank zeigt den Nasdaq-Schluss vom {dt.date.fromordinal(letzter)} erst um ", _ZWEITE)

    def _falscher_schluss(self, quelle: str, tag: dt.date, faktor: float, von: float, bis: float, art: str) -> None:
        """In dieser Quelle liegt der Nasdaq-Schluss dieses Tages von `von` bis `bis` um diesen Faktor daneben."""
        falsch = self.kurse.falsch.setdefault(quelle, {})

        def an():
            falsch[tag] = faktor
            self._melde(art, f"{'Die US-Notenbank' if quelle == _ZWEITE else 'Yahoo'} zeigt den Nasdaq-Schluss vom {tag} um {(faktor - 1) * 100:+.2f} % "
                             f"falsch, bis {self.r.protokoll.uhr_text(bis)}")
        self.uhr.wecker(max(von, self.uhr.jetzt), an)
        self.uhr.wecker(max(bis, self.uhr.jetzt), lambda: falsch.pop(tag, None))

    def _plane_notenbank_falsch(self) -> None:
        """Der Fehler steht dort oft schon vor dem ersten Kauf und bleibt bis zu fünf Tage nach der zweiten Umschichtung stehen."""
        K, us = self.r.kalender, self.kurse.kalender
        tag = us.tage[bisect_left(us.tage, self._tag()) - self.rng.randint(1, 21)]
        faktor = 1 + self.rng.choice([-1, 1]) * self.rng.uniform(0.001, 0.03)
        self._falscher_schluss(_ZWEITE, dt.date.fromordinal(tag), faktor, us.zu[tag], K.auf[self._tag(self.rng.randint(0, 5))] + 14 * 3600, "notenbank_falsch")

    def _plane_schluss_falsch(self) -> None:
        """Kleine Fehler sind so häufig wie große. Mal berichtigt Yahoo ihn noch am selben Tag, mal erst nach einigen Tagen."""
        K, us = self.r.kalender, self.kurse.kalender
        for t in K.tage:
            if not self.uhr.jetzt <= K.auf[t] <= self.r.ende or t != self._tag() and self.rng.random() < 0.7:
                continue
            letzter = us.tage[bisect_left(us.tage, t) - 1]
            faktor = 1 + self.rng.choice([-1, 1]) * math.exp(self.rng.uniform(math.log(0.003), math.log(0.1)))
            dauer = self.rng.uniform(0.3, 9) + (0 if self.rng.random() < 0.6 else 24 * self.rng.randint(1, 6))
            self._falscher_schluss(NASDAQ, dt.date.fromordinal(letzter), faktor, us.zu[letzter], K.auf[t] + dauer * 3600, "schluss_falsch")

    def _plane_boerse_zu(self) -> None:
        tag = self._tag() if self.rng.random() < 0.7 else self._tag(self.rng.choice([-1, 1]))
        if tag != self._tag(-10 ** 6):                         # nicht der erste Tag des Laufs
            self.boerse_zu.add(tag)
            zu = self.r.kalender.auf[tag]
            self.kurse.boerse_zu(self.sym, tag)
            self.uhr.wecker(zu, lambda: self._melde("boerse_zu", "Xetra bleibt heute überraschend geschlossen"))

    def _plane_kursluecke(self) -> None:
        for _ in range(self.rng.choice([1, 2])):
            faktor = self.rng.uniform(0.75, 0.97) if self.rng.random() < 0.6 else self.rng.uniform(1.03, 1.2)
            ts = self.r.kalender.auf[self._tag()] + self.rng.uniform(-3600, 1500) if self.rng.random() < 0.4 else \
                self._danach(self.r.kalender.auf[self._tag(-10 ** 6)], 0, 6, nachts=self.rng.random() < 0.5)
            self._sprung(self.tk, self.sym, ts, faktor)

    # -- Rechner --------------------------------------------------------------
    def _plane_kurz_vor_schluss(self) -> None:
        """Der Bot ist erst in den letzten Minuten des Handelsfensters wieder da, manchmal zu spät."""
        K = self.r.kalender
        for t in {self._tag(), self._tag(self.rng.choice([-1, 1]))} | ({self._tag(-10 ** 6)} if self.rng.random() < 0.3 else set()):
            mitternacht = dt.datetime.combine(dt.date.fromordinal(t), dt.time(0), BERLIN).timestamp()
            fenster_ende = min(mitternacht + 17 * 3600, K.zu[t] - 1800)
            aus, an = K.auf[t] - 1200, fenster_ende + self.rng.uniform(-25, 6) * 60
            self.uhr.wecker(max(aus, self.uhr.jetzt + 1), lambda dauer=an - max(aus, self.uhr.jetzt + 1): self._starte_neu("Rechner aus", dauer))

    def _plane_platte_voll(self) -> None:
        self._verteile(0.25, self._platte)

    def _platte(self) -> None:
        dauer, nur_journal = self.rng.choice([3, 20, 60, 240, 1500]) * 60 * self.rng.uniform(0.5, 1.5), self.rng.random() < 0.5
        self.journal_bis = max(self.journal_bis, self.uhr.jetzt + dauer)
        if not nur_journal:
            self.platte_bis = max(self.platte_bis, self.uhr.jetzt + dauer)
        self.r.db.vor_journal, self.r.db.vor_datei = self._journal_zu, self._datei_zu
        self._melde("platte_voll", f"{'journal.db ist gesperrt' if nur_journal else 'Festplatte voll'} für {dauer / 60:.0f} min")

    @staticmethod
    def _eingebaut(fehler: Exception) -> Exception:
        """Kennzeichnet einen Fehler als Teil der Störung. Schreibt der Bot ihn ins Log, ist das für den Prüfer in Ordnung."""
        fehler.eingebaut = True
        return fehler

    def _journal_zu(self) -> None:
        if self.uhr.jetzt < self.platte_bis:
            raise self._eingebaut(sqlite3.OperationalError("database or disk is full"))
        if self.uhr.jetzt < self.journal_bis:
            self.uhr.sleep(5.0)                               # so lange wartet Python auf eine gesperrte Datenbank
            raise self._eingebaut(sqlite3.OperationalError("database is locked"))

    def _datei_zu(self, pfad: Path) -> None:
        if self.uhr.jetzt < self.platte_bis:
            raise self._eingebaut(OSError(28, "No space left on device", pfad.name))

    def _plane_uhr_falsch(self) -> None:
        """Eine falsche Uhr fällt nur auf, wenn der Bot in der Order-Historie nachsehen muss. Deshalb kommt ein zweites Problem dazu."""
        self.broker.uhr_versatz = self.rng.choice([-1, 1]) * self.rng.choice([2, 8, 30, 60, 110])
        self.an.add(self.rng.choice(["antwort_verloren", "hand_verkauf", "spaet_sichtbar", "teilausfuehrung"]))
        self._melde("uhr_falsch", f"Die Uhr des Rechners geht {abs(self.broker.uhr_versatz):.0f} s {'nach' if self.broker.uhr_versatz > 0 else 'vor'}")

    def _stromausfall(self, grund: str) -> None:
        if not self.r.laeuft:
            return
        if "datei_kaputt" in self.an:
            self._zerstoere(self.rng.choice([n for n in self.DATEIEN if (self.r.daten / n).exists()] or self.DATEIEN))
        self._starte_neu(grund)

    # -- Broker ---------------------------------------------------------------
    def _plane_depot_leer(self) -> None:
        """Allein richtet ein leeres Depot wenig an. Heikel wird es, wenn zugleich der Ausgang einer Order offen ist oder gerade eine
        rausgeht: Dann merkt sich der Bot einen falschen Bestand von vorher."""
        if self.art != "gemischt":
            self.an.add(self.rng.choice(_ORDER_PROBLEM))
        self._verteile(0.3, self._depot_leer)
        if self.rng.random() < 0.5:
            self.uhr.wecker(max(self.r.kalender.auf[self._tag()] + self.rng.uniform(780, 900), self.uhr.jetzt), self._depot_leer)

    def _depot_leer(self) -> None:
        self.leer_noch = self.rng.choice([1, 1, 2, 3])

    def _plane_historie_je_teil(self) -> None:
        self.broker.historie_je_teil = self.rng.choice(["Summe", "Teil"])
        self.an.add(self.rng.choice(["antwort_verloren", "hand_verkauf"]))      # sonst sieht der Bot kaum in die Historie
        self._melde("historie_je_teil", "Die Historie zeigt je Teilausführung eine Zeile, filledQuantity ist "
                                        + ("die ganze Menge der Order" if self.broker.historie_je_teil == "Summe" else "nur die Menge dieses Teils"))

    def _plane_not_aus(self) -> None:
        if self.rng.random() < 0.7:
            self.an.add(self.rng.choice([*_ORDER_PROBLEM, "depot_leer"]))

    def _erste(self) -> bool:
        """Ist es die erste Order des Bots? In einem kurzen Lauf gibt es nur zwei oder drei, die erste trifft es deshalb immer."""
        return sum(o.herkunft == "API" for o in self.broker.orders.values()) <= 1

    def _verzug(self, o: Order) -> float:
        if "spaet_sichtbar" not in self.an or self.rng.random() < 0.2 and not self._erste():
            return 0.0
        s = self.rng.choice([3, 8, 15, 25, 40, 60, 90, 200, 900, 5000, 30000]) * self.rng.uniform(0.7, 1.0)
        self._melde("spaet_sichtbar", f"Ausführung von #{o.id} erst nach {s:.0f} s in Depot und Historie sichtbar", o.ticker, im_broker=True)
        return s

    def neue_order(self, o: Order) -> None:
        r, t = self.rng, self.uhr.jetzt
        if "historie_je_teil" in self.an:                     # auch die Orders des Menschen
            o.teile = [(r.uniform(0.2, 0.8), r.uniform(0.2, 5))]
        if o.herkunft != "API":
            return
        if "order_haengt" in self.an and (r.random() < 0.7 or self._erste()):
            dauer = r.choice([120, 400, 900, 3600, 3 * 3600, 20 * 3600]) * r.uniform(0.7, 1.3)
            o.wirksam = t + dauer
            self._melde("order_haengt", f"#{o.id} wird frühestens in {dauer / 60:.0f} min ausgeführt", o.ticker, im_broker=True)
            if r.random() < 0.3:
                self.uhr.wecker(t + dauer * r.uniform(0.3, 0.95), lambda: self.broker.verwirf_rest(o.id, "vom Broker verworfen"))
        if "teilausfuehrung" in self.an and (r.random() < 0.7 or self._erste()):
            rest_weg = r.random() < 0.4
            o.teile = [(r.uniform(0.1, 0.9), 1e9 if rest_weg else r.uniform(1, 400))]
            if not rest_weg and r.random() < 0.4:
                o.teile.append((r.uniform(0.05, 0.3), r.uniform(1, 400)))
            self._melde("teilausfuehrung", f"#{o.id} wird zuerst nur zu {o.teile[0][0]:.0%} ausgeführt" + (", der Rest nie" if rest_weg else ""),
                        o.ticker, im_broker=True)
            if rest_weg:
                self.uhr.wecker(o.wirksam + r.uniform(2, 900), lambda: self.broker.verwirf_rest(o.id, "Rest vom Broker verworfen"))

    def nach_anfrage(self, methode: str, pfad: str, koerper: dict, request: httpx.Request, status: int, daten) -> Optional[httpx.Response]:
        if pfad == "/equity/portfolio" and daten and self.leer_noch > 0:
            self.leer_noch -= 1
            self._melde("depot_leer", "Trading 212 meldet ein leeres Depot, obwohl Stücke darin liegen")
            return httpx.Response(200, json=[])
        if methode == "POST" and status == 200 and "depot_leer" in self.an and self.rng.random() < 0.6:
            self._depot_leer()
        if methode == "POST" and status == 200 and "hand_kauf" in self.an and self.rng.random() < 0.35:
            self.uhr.wecker(self.uhr.jetzt + self.rng.uniform(0.5, 90), self._kauft)
        if methode == "POST" and status == 200 and "platte_voll" in self.an and self.rng.random() < 0.6:
            self._platte()                                    # die Order ist raus, aber der Bot kann sie nicht aufschreiben
        if methode == "POST" and status == 200 and "antwort_verloren" in self.an and self._erste():
            self._antwort_weg("Order", pfad, self.tk, request)
        return super().nach_anfrage(methode, pfad, koerper, request, status, daten)

    def _fill(self, o: Order, f: Fill) -> None:
        r = self.rng
        if o.herkunft != "API" or len(o.fills) > 1:
            return
        self.kaeufe += o.kauf
        if "hand_verkauf" in self.an and o.kauf and (r.random() < 0.75 or self._erste()):
            anteil = 1.0 if r.random() < 0.4 else r.uniform(0.05, 0.8)
            ts = f.ts + r.uniform(1, 200) if r.random() < 0.4 else self._danach(f.ts, 0, 5, nachts=r.random() < 0.2)
            self.uhr.wecker(ts, lambda: self._hand(self.tk, anteil))
        if "aktiensplit" in self.an and self.kaeufe == 1 and not self.zaehler["split_geplant"]:
            self.zaehler["split_geplant"] = 1
            v = r.choice([2, 3, 4, 5, 10, 20, 0.5, 0.1])
            self.uhr.wecker(self._danach(f.ts, 0, 4, nachts=True), lambda: self._split(self.tk, v))
        if "not_aus" in self.an and (r.random() < 0.5 or not self._erste() and not self.zaehler["not_aus"]):
            self.uhr.wecker(self._danach(f.ts, 0, 4, nachts=r.random() < 0.3), self._not_aus)

    # -- Mensch in der App -------------------------------------------------------
    def _plane_hand_kauf(self) -> None:
        for _ in range(self.rng.choice([1, 1, 2])):
            self.uhr.wecker(self._danach(self.uhr.jetzt, 0, 7, nachts=self.rng.random() < 0.2), self._kauft)

    def _kauft(self) -> None:
        if self.broker.mensch_kauft(self.tk, self.rng.uniform(0.05, 0.5)):
            self.zaehler["hand_kauf"] += 1

    def _plane_geld_bewegt(self) -> None:
        K = self.r.kalender

        def bewege(teil: float):
            if abs(betrag := self.broker.geld_bewegen(teil * self.broker.eigenkapital())) > 0:
                self.zaehler["geld_bewegt"] += 1
                self.r.pruefer.eingriff()
            return betrag
        for _ in range(self.rng.choice([1, 2, 3])):
            t = self._tag(self.rng.randint(-3, 3))
            ts = K.auf[t] + (self.rng.uniform(600, 1500) if self.rng.random() < 0.5 else self.rng.uniform(0, 13 * 3600))
            teil = self.rng.uniform(0.05, 1.0) if self.rng.random() < 0.5 else -self.rng.uniform(0.03, 0.5)
            self.uhr.wecker(ts, lambda teil=teil: bewege(teil))

    # -- Sperren ------------------------------------------------------------------
    def _plane_kill_switch(self) -> None:
        self._verlust(self._bis_zur_zweiten(), 1.9, 6)
        self.uhr.wecker(self._danach(self.r.kalender.auf[self._tag()], 1, 5), self._nach_kill)

    def _nach_kill(self) -> None:
        if self.kill_gestoert or not self.r.pruefer.kill_aktiv or not self.r.laeuft:
            return
        self.kill_gestoert = True
        w = self.rng.random()
        if w < 0.5:
            self._zerstoere("equity_guard.json")
            self._starte_neu("Stromausfall")
        elif w < 0.75:
            self.zaehler["freigabe"] += 1
            self.r.gib_kill_frei("datei")                     # „halted“ auf false reicht laut Bot-Code nicht, solange der Verlust noch da ist
        else:
            self._starte_neu("Neustart trotz aktivem Kill-Switch")

    def _plane_tageslimit(self) -> None:
        auf = self.r.kalender.auf[self._tag()]
        self._verlust(auf - 1800, 0.7, 3.5)                    # der Bot ist noch nicht wach, die Börse eröffnet dann tiefer
        for _ in range(2):
            if self.rng.random() < 0.7:
                self.uhr.wecker(auf + self.rng.uniform(100, 2400), lambda: self._starte_neu("Neustart nach dem Verlust", self.rng.uniform(8, 600)))

    # -- Knöpfe im Dashboard ------------------------------------------------------
    def _plane_pause(self) -> None:
        def pausieren():
            if not self.r.laeuft:
                self.uhr.wecker(self.uhr.jetzt + 600, pausieren)
                return
            self.zaehler["pause"] += 1
            self.r.protokoll("Mensch", "pause", "", "drückt im Dashboard auf Pause")
            self.r.engine.pause()
            self.r.pruefer.pausiert_seit = self.uhr.jetzt
            for _ in range(2):
                if self.rng.random() < 0.7:
                    self.uhr.wecker(self.uhr.jetzt + self.rng.uniform(0.02, 40) * 3600, lambda: self._starte_neu("Neustart während der Pause"))

        def weiter():
            if not self.r.laeuft:
                self.uhr.wecker(self.uhr.jetzt + 900, weiter)
                return
            self.r.protokoll("Mensch", "weiter", "", "hebt die Pause auf")
            self.r.pruefer.pausiert_seit = None
            self.r.engine.resume()
        self.uhr.wecker(self._bis_zur_zweiten(), pausieren)
        self.uhr.wecker(self._danach(self.r.kalender.auf[self._tag()], 1, 4), weiter)

    def _not_aus(self) -> None:
        if not self.r.laeuft or self.r.engine._stop_event.is_set():
            return
        bot, alles = self.r.engine, self.rng.random() < 0.2
        self.zaehler["not_aus"] += 1
        self.r.protokoll("Mensch", "not_aus", "", "drückt den Notfall-Knopf (alles verkaufen, Bot stoppen)")
        self.r.pruefer.not_aus_gedrueckt, self.r.pruefer.alles_verkaufen = True, alles
        sperre = next((s for s in vars(bot).values() if isinstance(s, UhrSperre) and s.besetzt()), None)
        if sperre is None:
            bot.kill(liquidate_all=alles)
        else:                                                 # mitten in der Order: Stopp-Zeichen sofort, verkauft wird, wenn sie fertig ist
            bot._stop_event.set()
            sperre.danach(lambda: bot.kill(liquidate_all=alles))

    def neustart_nach_stopp(self) -> bool:
        return self.rng.random() < 0.5

    # -- Der Mensch, der die Meldungen liest ----------------------------------------
    def _plane_mensch(self) -> None:
        tag = self.uhr.datum(BERLIN).date()
        while (ts := dt.datetime.combine(tag, dt.time(9, 10), BERLIN).timestamp() + self.mensch.uniform(0, 12) * 3600) < self.r.ende:
            self.uhr.wecker(ts, self._sieht_nach)
            tag += dt.timedelta(days=1)

    def _faellig(self, was: str, da: bool) -> bool:
        """Besteht dieses Problem schon so lange, dass der Mensch es heute anpackt?"""
        if not da:
            self._faellig_ab.pop(was, None)
            return False
        return self.uhr.jetzt >= self._faellig_ab.setdefault(was, self.uhr.jetzt + self.mensch.uniform(0.4, 3) * 86_400)

    def _sieht_nach(self) -> None:
        self.broker.bis(self.uhr.jetzt)
        P = self.r.pruefer
        wache = self.r.daten / "equity_guard.json"
        if self._faellig("sperre", P.gesperrt()):
            self._loest_sperre()
        halted = wache.exists() and P._lies("equity_guard.json").get("halted") is not False
        if self._faellig("not-aus", halted and ("kill_switch" not in self.an or self.kill_gestoert)):
            self.r.gib_kill_frei("datei")
        if self._faellig("pause", self.r.laeuft and self.r.engine._pause_event.is_set() and P.pausiert_seit is None):
            self.r.protokoll("Mensch", "weiter", "", "drückt auf Fortsetzen, pausiert hatte er den Bot nicht")
            self.r.engine.resume()

    def _loest_sperre(self) -> None:
        """Macht, was in der Meldung steht. Vorher sieht er in der App nach, was dort wirklich liegt."""
        P, p, sperre = self.r.pruefer, self.broker.pos.get(self.tk), self.r.daten / "order_unklar.json"
        if any(o.herkunft == "APP" for o in self.broker.offen.values()):
            return                                            # sein eigener Auftrag von gestern Abend wartet noch auf die Börse
        if (art := P._lies("order_unklar.json").get("art")) != "bestand":
            if P.mensch > 1e-6 or (self.r.daten / "eigene_bestaende.json").exists():
                self._erklaert(P.mensch)
            self.r.protokoll("Mensch", "freigabe", "", "hat nachgesehen und löscht order_unklar.json")
            sperre.unlink(missing_ok=True)
            P.sperre_geloest(art)                             # ab jetzt darf der Bot wieder kaufen
        elif P.mensch > 1e-6 and self.mensch.random() < 0.6:
            self._erklaert(P.mensch)
            if self.mensch.random() < 0.4:                    # später verkauft er sie doch, ohne die Datei zu berichtigen
                self.uhr.wecker(self._danach(self.uhr.jetzt, 1, 5), lambda: self._verkauft_eigene(self.mensch.choice([1.0, 0.5])))
        elif P.mensch > 1e-6:
            self._verkauft_eigene(1.0)
        elif p is not None:                                   # Stücke, die der Bot selbst gekauft und vergessen hat: Der Prüfer zählt das
            self._hand(self.tk, min(1.0, max(0.0, p.menge - P._journal_menge) / p.menge))

    def _verkauft_eigene(self, teil: float) -> None:
        p, eigene = self.broker.pos.get(self.tk), self.r.pruefer.mensch
        if p is not None and eigene > 1e-6:
            self._hand(self.tk, min(1.0, teil * eigene / p.menge))

    def _erklaert(self, stueck: float) -> None:
        """Trägt seine eigenen Stücke in data/eigene_bestaende.json ein. Der Bot liest auch, wann die Datei gespeichert wurde."""
        pfad = Path(str(self.r.daten / "eigene_bestaende.json"))
        pfad.write_text(json.dumps({self.tk: round(stueck, 6)} if stueck > 1e-6 else {}), encoding="utf-8")
        os.utime(pfad, (self.uhr.jetzt, self.uhr.jetzt))
        self.r.protokoll("Mensch", "eigene", "", f"trägt {stueck:g} eigene Stück in eigene_bestaende.json ein")
