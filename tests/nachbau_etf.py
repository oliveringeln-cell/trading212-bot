"""Zufallstest des ETF-Modus gegen ein nachgebautes Trading 212 auf HTTP-Ebene (echter Trading212Client, echte BotEngine).
Entstanden bei der Pruefung des ETF-Modus am 27.12.2026. Selbst kein Test: benutzt von test_zufall.py und test_etf_befunde.py.

Kein Netz, kein Konto, kein Schluessel. Uhr, Yahoo und Trading 212 sind nachgebaut, die Uhr ist virtuell.
Baut auf nachbau_t212.py auf (virtuelle Uhr, Fehlerformat, Absturz) und auf nachbau_faeden.py: Der Kill-Switch laeuft in einem eigenen
Thread, aber immer nur einer von beiden, gewechselt wird nach der virtuellen Zeit. So ist jeder Lauf aus seinem Startwert wiederholbar.

    python tests/nachbau_etf.py                                        200 Laeufe je Profil, 4 Prozesse
    python tests/nachbau_etf.py --profil alles --laeufe 300 --prozesse 6
    python tests/nachbau_etf.py --profil netz --saat 17 --laut         einen Lauf genau ansehen
    python tests/nachbau_etf.py --profil alles --laut                  dazu den ganzen Ablauf jedes Laufs mit Verstoss
    python tests/nachbau_etf.py --ab 1000000000                        dieselben Laeufe wie ab 0, dazu ein oder zwei Aktiensplits
    python tests/nachbau_etf.py --profil kill,alles --fahrplan         dieselben Laeufe wie im Uebungslauf: jeden Abend ein anderer Einsatz, zwei
                                                                       Wochen die Taktik „Halten“, dazu die zweite Kursquelle mit ihren Aussetzern

Der Nachbau fuehrt Buch, wem jedes Stueck gehoert (Bot oder Mensch). Daraus folgen Regeln, die IMMER gelten muessen:
  R1  hoechstens eine Kauf-Order je Titel und Tag, die beim Broker etwas gekauft hat
  R2  keine Order schiesst ueber das Ziel hinaus: Kauf nicht darueber, Verkauf nicht darunter (gerechnet mit dem wahren Bestand)
  R3  kein Verkauf ist groesser als das, was dem Bot gehoert (sonst gingen Stuecke des Menschen weg)
  R4  Journal = Stuecke des Bots beim Broker, sobald keine Order mehr offen ist und der Bot ein paar Minuten Zeit hatte
  R5  Anteil direkt nach einem Kauf nie ueber Einsatz + 1 Punkt
  R6  nach dem Kill-Switch haelt der Bot nichts mehr, ausser der Kill-Switch hat es gemeldet. Nennt er nur Stuecke, von denen er nichts weiss, sind
      es mindestens so viele. Er nennt keine, die es nicht gibt, solange das Depot hoechstens 5 Sekunden nachhinkt (gemessen: 3)
  R7  ohne Stoerung handelt der Bot Tag fuer Tag genau nach dem Regeltext (zweite, hier geschriebene Fassung)
  R8  nach dem Ende aller Stoerungen und der Freigabe durch den Menschen kommt der Bot wieder auf sein Ziel (nichts haengt)
  R9  liegt beim Broker etwas, das der Bot gekauft hat und nicht kennt, dann gab es dazu eine Meldung
  R10 keine Programmfehler (TypeError, KeyError ...) im Durchlauf
  R11 liegt der Anteil drei Tage in Folge weiter als die Schwelle neben dem Ziel, dann gab es dazu eine Meldung
  R12 hat der Bot nach einem Verkauf von Hand gemeldet, dass er erst nach Freigabe wieder kauft, dann kauft er vorher auch nicht"""
from __future__ import annotations

import os
import subprocess
import sys

if __name__ == "__main__" and os.environ.get("PYTHONHASHSEED") != "0":      # sonst ist die Reihenfolge von Mengen nicht wiederholbar
    sys.exit(subprocess.run([sys.executable, "-W", "ignore", *sys.argv], env={**os.environ, "PYTHONHASHSEED": "0"}).returncode)

import argparse
import bisect
import json
import math
import pathlib
import random
import re
import shutil
import sqlite3
import ssl
import statistics
import tempfile
import threading
import traceback
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from email.utils import formatdate
from zoneinfo import ZoneInfo

WURZEL = pathlib.Path(os.environ.get("BOT_WURZEL") or pathlib.Path(__file__).resolve().parents[1])      # anderer Stand des Bots zum Vergleich
sys.path[:0] = [str(WURZEL), str(WURZEL / "tests")]

import nachbau_faeden as faeden
import nachbau_t212 as nb                                   # ersetzt time.time, time.sleep und time.monotonic durch die virtuelle Uhr
from nachbau_t212 import Absturz, Uhr, be, fehler, nachkommastellen

import httpx
import pandas as pd

from app import journal as jm, risk_manager as rm, state_file, trading212_client as tc
from app.config import DEFAULT_SETTINGS
from app.kalender import us_offen, xetra_offen, xetra_schluss      # von Hand gegen die veroeffentlichten Plaene 2026-2028 geprueft
from app.market_data import MarketDataError
from app.state import BotState
from app.strategy.etf_ziel import ist_etf_trade

time = nb.time
BERLIN, NEW_YORK, UTC = ZoneInfo("Europe/Berlin"), ZoneInfo("America/New_York"), timezone.utc
TK, ETF, NDX = "SXRVd_EQ", "SXRV.DE", "^NDX"
MELDUNGEN: list = nb.MELDUNGEN
state_file.os.fsync = lambda fd: None                       # nur hier: nicht nach jeder Datei auf die Platte warten
ssl.SSLContext.load_verify_locations = lambda *a, **k: None # kein Netz, also auch keine Zertifikate laden (spart 0,3 s je Neustart)


class Datum(datetime):
    """datetime mit der virtuellen Uhr."""
    @classmethod
    def now(cls, tz=None):
        t = datetime.fromtimestamp(time.time(), UTC)
        return t.astimezone(tz) if tz else t.astimezone(BERLIN).replace(tzinfo=None)


be.datetime = jm.datetime = rm.datetime = Datum
TAKT = faeden.Welt(Uhr)                                     # wer gerade laeuft: der Lauf selbst (mit dem Bot) oder der Kill-Switch
Uhr.vor = classmethod(lambda cls, s=0.0: TAKT.schlafen(s))
be.threading = faeden.threading_ersatz(lambda: TAKT)        # Threads, Sperren und Ereignisse des Bots nach der virtuellen Uhr
state_file.SCHLOSS = be.threading.Lock()


def _schnell(self):                                         # SQLite ohne fsync, sonst dauert ein Lauf auf Windows ewig
    conn = sqlite3.connect(self.db_path, timeout=0.05)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA synchronous=OFF")
    try:
        yield conn
    finally:
        conn.close()


jm.Journal._connect = __import__("contextlib").contextmanager(_schnell)


# =================================================================================== Uhr
class Rechner:
    """Die Uhr des PCs darf falsch gehen. wahr() ist die richtige Zeit (die des Brokers)."""
    versatz = 0.0                                           # so viele Sekunden geht der PC vor (+) oder nach (-)

    @classmethod
    def wahr(cls):
        return time.time() - cls.versatz

    @classmethod
    def verstellen(cls, sekunden):
        """Die Uhr des PCs springt. Die wahre Zeit laeuft weiter."""
        Uhr.basis += sekunden
        cls.versatz += sekunden

    @classmethod
    def stelle(cls, zeit: datetime):
        """Laesst die Zeit bis zur wahren Zeit `zeit` laufen (nie zurueck), mit allem, was dabei faellig wird."""
        Uhr.vor(max(0.0, zeit.timestamp() - cls.wahr()))

    @classmethod
    def anfang(cls, zeit: datetime):
        global TAKT
        TAKT.prozess_toeten()                               # vom letzten Lauf soll nichts mehr laufen
        TAKT.schlafen(0)
        TAKT = faeden.Welt(Uhr)
        Uhr.wecker.clear()
        cls.versatz = 0.0
        Uhr.mono = 1000.0
        Uhr.basis = zeit.timestamp() - Uhr.mono


def berlin(t=None):
    return datetime.fromtimestamp(Rechner.wahr() if t is None else t, BERLIN)


# =================================================================================== Kurse und Yahoo
class Markt:
    """Kurse fuer Index und ETF, aus einer Saat. Mal ruhig, mal wild, mal steigend, mal fallend.

    pendel: Der Index schwankt um seine Durchschnitte, dann aendert sich das Ziel fast taeglich (viele Orders je Lauf)."""
    halten = False                                          # gilt gerade die Uebungstaktik „Halten“? Siehe Lauf.umstellen

    def __init__(self, z: random.Random, start: date, tage: int, etf0=1500.0, pendel=False):
        self.us, self.ndx = [], []
        t, c, drift, vola = start - timedelta(days=760), 20000.0, 0.0005, 0.01
        ende = start + timedelta(days=int(tage * 1.6) + 30)
        while t <= ende:
            if us_offen(t):
                if z.random() < 0.04:
                    drift, vola = z.choice([0.0025, 0.0008, -0.0025, 0.0]), z.choice([0.005, 0.009, 0.014, 0.025])
                zug = 0.25 * math.log(20000.0 / c) if pendel else 0.0
                c *= math.exp(max(-0.15, min(0.15, z.gauss(0.0 if pendel else drift, vola) + zug)))
                self.us.append(t); self.ndx.append(c)
            t += timedelta(days=1)
        self.x, self.auf, self.zu = [], [], []
        t, e = start - timedelta(days=70), etf0
        while t <= ende:
            if xetra_offen(t):
                i = bisect.bisect_left(self.us, t)          # letzter US-Tag VOR t steckt in der Eroeffnung
                j = max(i - 1, 1)
                auf = e * (self.ndx[j] / self.ndx[j - 1]) ** 0.6 * math.exp(z.gauss(0, 0.002))
                zu = auf * math.exp(z.gauss(0, 0.004))
                self.x.append(t); self.auf.append(auf); self.zu.append(zu)
                e = zu
            t += timedelta(days=1)
        self.rauschen = z.random() * 1000
        self.faktor = 1.0                                   # nach einem Aktiensplit
        self.tages_faktor = None                            # solange Yahoo den Split noch nicht in die Tageskerzen eingerechnet hat: der alte

    def etf(self, wahr: datetime) -> float:
        """Kurs des ETF zu dieser Zeit. Ausserhalb der Handelszeit der letzte."""
        i = bisect.bisect_right(self.x, wahr.date()) - 1
        minute = wahr.hour * 60 + wahr.minute
        if self.x[i] == wahr.date() and minute < 540:
            i -= 1; anteil = 1.0
        elif self.x[i] < wahr.date():
            anteil = 1.0
        else:
            anteil = min(1.0, (minute - 540) / 510)
        k = self.auf[i] + (self.zu[i] - self.auf[i]) * anteil
        if 0 < anteil < 1:
            k *= 1 + 0.0008 * math.sin(self.rauschen + minute / 7)
        return round(k / self.faktor, 2)

    # ---- unabhaengige Fassung des Regeltexts (taktik-suche-1.md, Kandidat A)
    def soll(self, tag: date, einsatz: float, bremse=True) -> float:
        if self.halten:
            return einsatz
        i = bisect.bisect_left(self.us, tag)                # Schluesse mit Datum < tag
        c = self.ndx[:i]
        a = sum(1 for n in (50, 150, 200) if c[-1] > math.fsum(c[-n:]) / n) / 3
        s = statistics.stdev(math.log(c[k] / c[k - 1]) for k in range(len(c) - 20, len(c))) * math.sqrt(252) * 100
        return a * (min(1.0, 20.0 / s) if bremse else 1.0) * einsatz


class Yahoo:
    def __init__(self, markt: Markt, z: random.Random):
        self.m, self.z = markt, z
        self.p = {}                                         # Stoerungen: Name -> Wahrscheinlichkeit je Abruf
        self.weg = lambda symbol, tf: False                 # gezielte Stoerung
        self.abrufe = 0
        self.luecke = None                                  # Tag, an dem der Bot nachmittags mit einer Luecke rechnen musste
        self.notenbank = None                               # Zufall der zweiten Quelle. None: nicht zu erreichen, sonst liefen alle alten Saaten anders ab
        self.notenbank_arten = dict(gut=70, haengt=8, gesperrt=6, gestern_fehlt=6, alt=5, leer=5)

    def __call__(self, symbol, timeframe, periode=None, timeout_seconds=20):
        if symbol.startswith("fred:"):                      # zweite Quelle, siehe auch test_zweite_quelle.py
            return self._notenbank(symbol, timeout_seconds)
        self.abrufe += 1
        Uhr.vor(1.2)
        wahr, z, p = berlin(), self.z, self.p
        if self.weg(symbol, timeframe) or z.random() < p.get("fehler", 0):
            if z.random() < 0.3:
                Uhr.vor(timeout_seconds)
            raise MarketDataError(f"Konnte Kursdaten für {symbol} nicht laden")
        if timeframe == "5m":
            alt = 15 if z.random() >= p.get("alt", 0) else z.choice([44, 46, 90, 600])
            t = wahr - timedelta(minutes=alt)
            k = self.m.etf(t)
            if t.hour < 9:                                  # vor der Eroeffnung ist die letzte Kerze die vom Schluss davor
                x = self.m.x[bisect.bisect_left(self.m.x, t.date()) - 1]
                t = datetime(x.year, x.month, x.day, 17, 25, tzinfo=BERLIN)
            return self._rahmen([pd.Timestamp(t)], [k])
        if symbol == NDX:
            ny = wahr.astimezone(NEW_YORK)
            offen = us_offen(ny.date()) and ny.hour * 60 + ny.minute >= 570
            i = bisect.bisect_left(self.m.us, ny.date())
            tage, werte = self.m.us[max(0, i - 503):i], self.m.ndx[max(0, i - 503):i]
            if offen:                                       # laufende Kerze von heute, mit Absicht weit daneben
                tage, werte = tage + [ny.date()], werte + [werte[-1] * z.choice([0.5, 1.6])]
            zone = "America/New_York"
        else:
            i = bisect.bisect_left(self.m.x, wahr.date())
            faktor = getattr(self.m, "tages_faktor", None) or self.m.faktor
            tage, werte = self.m.x[max(0, i - 21):i], [w / faktor for w in self.m.zu[max(0, i - 21):i]]
            if xetra_offen(wahr.date()) and wahr.hour * 60 + wahr.minute >= 555:
                tage, werte = tage + [wahr.date()], werte + [self.m.etf(wahr)]
            zone = "Europe/Berlin"
        tage, werte = list(tage), list(werte)
        if z.random() < p.get("tag_fehlt", 0):              # der letzte Schluss ist noch nicht da
            k = next((k for k in range(len(tage) - 1, -1, -1) if tage[k] < wahr.date()), None)
            if k is not None:
                del tage[k], werte[k]
        if z.random() < p.get("nan", 0):
            werte[-1 - z.randrange(3)] = float("nan")
            if symbol == NDX and berlin(time.time() + 60).hour >= 12:       # nach der Uhr des PCs, die kann vorgehen
                self.luecke = wahr.date()
        if z.random() < p.get("unsinn", 0):
            werte[-2 - z.randrange(10)] *= z.choice([0.01, 0.1, 10, 100, 0, -1])
        return self._rahmen([pd.Timestamp(t, tz=zone) for t in tage], werte).dropna()

    def _notenbank(self, symbol, timeout_seconds):
        """Die US-Notenbank antwortet meistens richtig, manchmal gar nicht, mit nichts oder mit alten Daten. Falsche Kurse liefert sie hier nie: Mit
        denen rechnet der Bot bekanntlich (etf-modus.md), und die Regeln schluegen zu Recht an."""
        z = self.notenbank
        if z is None:
            raise MarketDataError("US-Notenbank: im Pruefstand nicht erreichbar")
        art = z.choices(list(self.notenbank_arten), list(self.notenbank_arten.values()))[0]
        if art == "haengt":
            Uhr.vor(timeout_seconds)
            raise MarketDataError(f"Kursabruf für {symbol} hat länger als {timeout_seconds}s gedauert und wurde abgebrochen.")
        Uhr.vor(z.uniform(1.5, 5.0))
        if art in ("gesperrt", "leer"):
            raise MarketDataError(f"US-Notenbank: Reihe NASDAQ100 nicht abrufbar ({art})")
        i = bisect.bisect_left(self.m.us, berlin().astimezone(NEW_YORK).date())
        if art == "gestern_fehlt":
            i -= 1
        if art == "alt":
            i -= z.randrange(2, 9)
        return self._rahmen([pd.Timestamp(t) for t in self.m.us[max(0, i - 503):i]], self.m.ndx[max(0, i - 503):i])

    @staticmethod
    def _rahmen(idx, werte):
        return pd.DataFrame({k: werte for k in ("open", "high", "low", "close")} | {"volume": [1.0] * len(werte)}, index=pd.DatetimeIndex(idx))


# =================================================================================== Trading 212
class Regelbruch(AssertionError):
    pass


class T212:
    """Trading 212 auf HTTP-Ebene. Konto und Titel in Euro.

    p: Stoerung -> Wahrscheinlichkeit je Anfrage. Orders haben einen Lebenslauf (siehe _lebenslauf). Bestand, Kontostand und
    Verlauf koennen hinterherhinken. bot und mensch: wem gehoeren die Stuecke wirklich."""

    def __init__(self, markt: Markt, z: random.Random, bar=1000.0):
        self.m, self.z, self.p = markt, z, {}
        self.bar, self.bot, self.mensch, self.einstand = float(bar), 0.0, 0.0, 0.0
        self.orders, self.nid, self.posts = [], 7000, []
        self.stellen = 5
        self.uhr = 0.0                                      # so viele Sekunden geht die Uhr des Brokers falsch
        self.verzug = {"pos": 0.0, "bar": 0.0, "hist": 0.0}
        self.staende = [(-1e18, 0.0, 0.0, float(bar))]      # (Zeit, Menge, Einstand, Bargeld) nach jeder Aenderung
        self.naechste = []                                  # vorgegebene Lebenslaeufe fuer die naechsten Orders (sonst Zufall)
        self.antwort = []                                   # vorgegebene Antworten auf die naechsten POST (sonst Zufall)
        self.get_antwort = lambda pfad: None                # gezielte Stoerung bei GET
        self.haken = lambda wann, m, pfad: None             # wird vor und nach jeder Anfrage gerufen (Absturz, Kill ...)
        self.journal, self.genommen = lambda: 0.0, 0.0      # Stuecke im Journal des Bots, siehe mensch_handelt
        self.aufgefuellt = 0.0                              # so viele davon hat er wieder nachgekauft, siehe pruefe_bestand
        self.ungebucht = lambda: 0.0                        # Stuecke aus Orders des Bots, die ausgefuehrt sind, aber noch nicht im Journal stehen
        self.bewegt = []                                    # (Zeit, Betrag): So hat der Mensch das Bargeld veraendert, siehe eben_bewegt
        self.bei_post = lambda o: None                      # Pruefung jeder Order, die beim Broker ankommt (Regeln R2, R3)
        self.protokoll = []
        self.reservierung = True
        self.historie_art, self.historie_laufend = "", False      # siehe historie_zeilen in nachbau_t212.py

    # ---- Bestand
    @property
    def kurs(self):
        return self.m.etf(berlin())

    @property
    def menge(self):
        return round(self.bot + self.mensch, 9)

    def _stand(self):
        self.staende.append((Uhr.mono, self.menge, self.einstand, self.bar))

    def _gezeigt(self, was):
        grenze = Uhr.mono - self.verzug[was]
        return next(s for s in reversed(self.staende) if s[0] <= grenze)

    def _buche(self, dq, kurs, wer):
        """dq Stueck zu kurs. Verkauft jemand mehr, als ihm gehoert, gehen Stuecke des anderen weg (wie im echten Konto)."""
        alt = self.menge
        if dq > 0:
            self.einstand = (alt * self.einstand + dq * kurs) / (alt + dq)
        if wer == "bot":
            self.bot += dq
            if self.bot < -1e-9:
                self.mensch, self.bot = self.mensch + self.bot, 0.0
        else:
            self.mensch += dq
            if self.mensch < -1e-9:
                self.bot, self.mensch = self.bot + self.mensch, 0.0
        self.bot, self.mensch = round(max(self.bot, 0.0), 9), round(max(self.mensch, 0.0), 9)
        self.bar -= dq * kurs
        self._stand()

    def notiz(self, text):
        self.protokoll.append(f"{berlin():%d.%m. %H:%M:%S}  {text}")

    # ---- Mensch
    def schuld_kuerzen(self):
        """Hat der Bot den Verkauf durch den Menschen ausgetragen, ist die Schuld (genommen) erledigt. Ein Kauf des Bots, der ausgefuehrt, aber noch
        nicht gebucht ist, zaehlt schon mit. Sonst sieht es so aus, als waere bereits ausgetragen (Saat 1201000049)."""
        self.genommen = min(self.genommen, max(self.journal() + self.ungebucht() - self.bot, 0.0))

    def mensch_handelt(self, dq, teile=1):
        """teile: in so vielen Teilen wird seine Order ausgefuehrt."""
        k = self.kurs
        self.nid += 1
        # Hat der Mensch vorher Stuecke des Bots verkauft und kauft jetzt nach, bevor der Bot es gebucht hat, fuellt er sie wieder auf
        # (Stuecke haben keinen Namen). genommen: so viele Stuecke des Bots hat der Mensch verkauft, ohne dass das Journal es weiss.
        self.schuld_kuerzen()
        self.bewegt.append((Uhr.mono, -dq * k))
        if dq > 0:
            zurueck = min(dq, self.genommen)
            if dq - zurueck:
                self._buche(dq - zurueck, k, "mensch")
            if zurueck:
                self._buche(zurueck, k, "bot")
            self.genommen -= zurueck
            self.aufgefuellt += zurueck
        else:
            vorher = self.bot
            self._buche(dq, k, "mensch")
            self.genommen += vorher - self.bot
        o = dict(id=self.nid, wer="mensch", ticker=TK, quantity=round(dq, 9), status="FILLED", filled=abs(round(dq, 9)), kurs=k, wahr=Rechner.wahr(),
                 fertig=Uhr.mono, teile=[(round(abs(dq) / teile, 9), k)] * teile)
        self.orders.append(o)
        self.notiz(f"MENSCH {'kauft' if dq > 0 else 'verkauft'} {abs(dq):g} zu {k}  -> Bot {self.bot:g}, Mensch {self.mensch:g}, bar {self.bar:.2f}")

    def eben_bewegt(self, richtung):
        """Geld, das der Mensch in der letzten Minute ausgegeben (-1) oder bekommen (+1) hat. Der Bot hat den Kontostand am Anfang des
        Durchlaufs gelesen, davon kann er noch nichts wissen."""
        return sum(x for zeit, x in self.bewegt if x * richtung > 0 and Uhr.mono - zeit <= 60 + self.verzug["bar"])

    def einzahlen(self, betrag):
        self.bewegt.append((Uhr.mono, betrag))
        self.bar += betrag
        self._stand()
        self.notiz(f"MENSCH zahlt {betrag:+.2f} ein -> bar {self.bar:.2f}")

    def split(self, faktor, zeigt=""):
        """Aktiensplit: Aus 1 Stueck werden `faktor` Stueck. Regeln und Formen in der Order-Historie wie bei T212MitBuch.split in nachbau_t212.py."""
        for o in self.offen():
            o["status"], o["fertig"] = "CANCELLED", Uhr.mono
        alt, kurs = self.menge, self.kurs
        self.m.faktor *= faktor
        self.bot, self.mensch, self.aufgefuellt = (round(x * faktor, 9) for x in (self.bot, self.mensch, self.aufgefuellt))
        self.einstand /= faktor
        self._stand()
        self.notiz(f"SPLIT: aus 1 werden {faktor:g}, Kurs jetzt {self.kurs}, in der Historie: {zeigt or 'nichts'}  -> Bot {self.bot:g}, Mensch {self.mensch:g}")
        for dq, k in {"": (), "differenz": ((self.menge - alt, self.kurs),)}.get(zeigt, ((-alt, kurs), (self.menge, self.kurs))) if alt else ():
            self.nid += 1
            dq = round(dq, 9)
            self.orders.append(dict(id=self.nid, wer="split", ticker=TK, quantity=dq, status="FILLED", filled=abs(dq), kurs=k, wahr=Rechner.wahr(), tag=None,
                                    fertig=Uhr.mono, teile=[(abs(dq), k)], von=None if zeigt == "ohne Absender" else "SYSTEM", was="STOCK_SPLIT"))

    # ---- Orders
    def offen(self):
        return [o for o in self.orders if o["status"] in ("NEW", "PARTIALLY_FILLED")]

    def _reserviert(self):
        return sum(abs(o["quantity"]) - o["filled"] for o in self.offen() if o["quantity"] < 0)

    def fuelle(self, o, anteil, ende=None):
        """Fuehrt einen Anteil der Order aus. ende: danach bekommt sie diesen Status."""
        if o["status"] not in ("NEW", "PARTIALLY_FILLED"):
            return
        ganz = abs(o["quantity"])
        menge = min(round(ganz * anteil, self.stellen if anteil < 1 else 9), ganz - o["filled"])
        richtung = 1 if o["quantity"] > 0 else -1
        if menge > 0:
            kurs = round(self.kurs * (1 + 0.0004 * richtung), 2)
            if richtung > 0 and menge * kurs > self.bar + 1e-6:
                ende, menge = "REJECTED", 0.0
            elif richtung < 0 and menge > self.menge + 1e-9:
                ende, menge = "REJECTED", 0.0
        if menge > 0:
            o["filled"] = round(o["filled"] + menge, 9)
            o["kurs"] = kurs
            o.setdefault("teile", []).append((round(menge, 9), kurs))
            self._buche(richtung * menge, kurs, "bot")
            o["ausgefuehrt_am"] = berlin()
            o["anteil_danach"] = self.bot * self.kurs / (self.bar + self.bot * self.kurs)
            self.notiz(f"BROKER fuehrt {o['id']} aus: {richtung * menge:+g} zu {kurs} -> Bot {self.bot:g}, Mensch {self.mensch:g}, bar {self.bar:.2f}")
        o["status"] = "FILLED" if o["filled"] >= ganz - 1e-9 else ende or "PARTIALLY_FILLED"
        if o["status"] not in ("NEW", "PARTIALLY_FILLED"):
            o["fertig"] = Uhr.mono
            if ende and o["status"] == ende:
                self.notiz(f"BROKER: Order {o['id']} endet als {ende}, ausgefuehrt {o['filled']:g} von {ganz:g}")

    def _offen_ab(self):
        """Sekunden, bis Xetra handelt (0 = jetzt)."""
        t = berlin()
        minute = t.hour * 60 + t.minute + t.second / 60
        if xetra_offen(t.date()) and 540 <= minute < xetra_schluss(t.date()):
            return 0.0
        d = t.date() if minute < 540 else t.date() + timedelta(days=1)
        while not xetra_offen(d):
            d += timedelta(days=1)
        return datetime(d.year, d.month, d.day, 9, 0, 5, tzinfo=BERLIN).timestamp() - Rechner.wahr()

    def _lebenslauf(self, o):
        """[(nach Sekunden, Anteil, Endstatus)]"""
        if self.naechste:
            art = self.naechste.pop(0)
        else:
            w, art = self.z.random(), "sofort"
            for name in ("langsam", "lange", "sehr_langsam", "teil", "teil_dann_rest", "verworfen"):
                if w < self.p.get(name, 0):
                    art = name; break
                w -= self.p.get(name, 0)
        o["art"] = art if isinstance(art, str) else "vorgegeben"
        ab, z = self._offen_ab(), self.z
        if not isinstance(art, str):                        # [(nach Sekunden, Anteil, Endstatus), ...]
            return [(ab + n, a, e) for n, a, e in art]
        return {"sofort": [(ab + z.uniform(0.2, 1.5), 1, None)],
                "langsam": [(ab + z.uniform(5, 400), 1, None)],
                "lange": [(ab + z.uniform(600, 3000), 1, None)],        # Handel ausgesetzt
                "sehr_langsam": [(ab + z.uniform(600, 30000), 1, None)],
                "teil": [(ab + 0.7, z.uniform(0.2, 0.8), None), (ab + z.uniform(1, 200), 0, "CANCELLED")],
                "teil_dann_rest": [(ab + 0.7, z.uniform(0.2, 0.8), None), (ab + z.uniform(5, 900), 1, None)],
                "verworfen": [(ab + z.uniform(0.5, 30), 0, z.choice(["CANCELLED", "REJECTED"]))],
                "nie": []}[art]

    # ---- HTTP
    schluessel = "pruefung"                                 # ein anderer heisst: anderes Konto, oder ein neuer Schluessel fuer dasselbe

    def client(self):
        c = tc.Trading212Client(self.schluessel, "pruefung", "https://nachbau.invalid/api/v0")
        c._client = httpx.Client(base_url="https://nachbau.invalid/api/v0", transport=httpx.MockTransport(self.handler))
        return c

    def handler(self, req):
        pfad, m = req.url.path.replace("/api/v0", ""), req.method
        self.haken("vor", m, pfad)
        Uhr.vor(0.15)                                       # hier kann der andere Thread dazwischenkommen, auch mit einer eigenen Anfrage
        try:
            antwort = self._get(req, pfad) if m == "GET" else self._post(req, pfad) if m == "POST" else self._delete(req, pfad)
        except httpx.HTTPError:
            self.haken("nach", m, pfad)
            raise
        self.haken("nach", m, pfad)
        antwort.headers["Date"] = formatdate(Rechner.wahr() + self.uhr, usegmt=True)      # wie beim echten Broker (gemessen 2026-12-28)
        return antwort

    def _wuerfeln(self, namen):
        w = self.z.random()
        for n in namen:
            if w < self.p.get(n, 0):
                return n
            w -= self.p.get(n, 0)
        return None

    def _json(self, o, historie=False):
        zeit = datetime.fromtimestamp(o["wahr"] + self.uhr, UTC)
        zeit = zeit.strftime("%Y-%m-%dT%H:%M:%S.000Z") if historie else zeit.astimezone(BERLIN).isoformat(timespec="milliseconds")
        von = o.get("von", "IOS" if o["wer"] == "mensch" else "API")
        return {"id": o["id"], "ticker": o["ticker"], "type": "MARKET", "status": o["status"], "quantity": o["quantity"], "filledQuantity": o["filled"],
                "side": "BUY" if o["quantity"] > 0 else "SELL", "createdAt": zeit, "strategy": "QUANTITY", "currency": "EUR", "extendedHours": False,
                **({"initiatedFrom": von} if von else {}), "instrument": {"ticker": o["ticker"], "name": "iShares Nasdaq 100", "isin": "IE00B53SZB19", "currency": "EUR"}}

    def _get(self, req, pfad):
        was = self.get_antwort(pfad)
        if isinstance(was, httpx.Response):
            return was
        was = was or self._wuerfeln(("get_timeout", "get_502", "get_429", "get_connect", "get_leer", "get_unvollstaendig"))
        if was == "get_timeout":
            Uhr.vor(15); raise httpx.ReadTimeout("Antwort kam nicht", request=req)
        if was == "get_connect":
            raise httpx.ConnectError("[Errno 11001] getaddrinfo failed", request=req)
        if was == "get_502":
            return httpx.Response(502, text="Bad Gateway")
        if was == "get_429":
            return httpx.Response(429, headers={"x-ratelimit-reset": str(int(Rechner.wahr()) + 3)}, text="")
        if was == "get_leer":
            return httpx.Response(self.z.choice([200, 204]), text="")
        halb = was == "get_unvollstaendig"
        _, q, ek, bar = self._gezeigt("pos")[:3] + (self._gezeigt("bar")[3],)
        k = self.kurs
        gesperrt = sum((abs(o["quantity"]) - o["filled"]) * k for o in self.offen() if o["quantity"] > 0) if self.reservierung else 0.0
        if pfad == "/equity/account/cash":
            if halb:
                return httpx.Response(200, json={"blocked": 0.0, "result": 0.0})
            return httpx.Response(200, json={"free": round(max(bar - gesperrt, 0.0), 2), "total": round(self.bar + self.menge * k, 2), "invested": round(q * ek, 2),
                                             "ppl": round(q * (k - ek), 2), "result": 0.0, "blocked": round(gesperrt, 2), "pieCash": 0.0})
        if pfad == "/equity/account/info":
            return httpx.Response(200, json={"currencyCode": "EUR", "id": 1})
        if pfad == "/equity/portfolio":
            depot = [] if q <= 1e-9 or halb else [{"ticker": TK, "quantity": q, "averagePrice": ek, "currentPrice": k, "ppl": round(q * (k - ek), 2)}]
            return httpx.Response(200, json=depot)
        if pfad == "/equity/orders":
            return httpx.Response(200, json=[self._json(o) for o in self.offen()])
        if pfad == "/equity/history/orders":
            grenze = Uhr.mono - self.verzug["hist"]
            zeigen = sorted((o for o in self.orders if o.get("fertig", 1e18) <= grenze or self.historie_laufend and o["filled"] and o in self.offen()),
                            key=lambda o: -o["wahr"])
            zeilen = [z for o in zeigen for z in nb.historie_zeilen(self._json(o, True), o.get("teile"), self.historie_art, o.get("was", "TRADE"))]
            return httpx.Response(200, json={"items": zeilen[:int(req.url.params.get("limit", 20))], "nextPagePath": None})
        if pfad == "/equity/metadata/instruments":
            return httpx.Response(200, json=[{"ticker": TK, "isin": "IE00B53SZB19", "name": "iShares Nasdaq 100", "type": "ETF", "currencyCode": "EUR",
                                              "maxOpenQuantity": 1e4}] + [{"ticker": f"X{i}_US_EQ", "currencyCode": "USD"} for i in range(120)])
        return httpx.Response(404, json={"pfad": pfad})

    def _post(self, req, pfad):
        b = json.loads(req.content)
        was = self.antwort.pop(0) if self.antwort else self._wuerfeln(
            ("post_timeout_da", "post_timeout_weg", "post_504_da", "post_504_weg", "post_408_da", "post_connect", "post_429", "post_abgelehnt",
             "post_ohne_id", "post_kaputt"))
        self.posts.append((Rechner.wahr(), b["quantity"], was))
        self.notiz(f"POST {b['quantity']:+g} ({was or 'normal'})")
        if was == "post_connect":
            raise httpx.ConnectError("[Errno 11001] getaddrinfo failed", request=req)
        if was == "post_timeout_weg":
            Uhr.vor(15); raise httpx.ReadTimeout("Antwort kam nicht", request=req)
        if was == "post_504_weg":
            Uhr.vor(5); return httpx.Response(504, text="Gateway Timeout")
        if was == "post_429":
            return httpx.Response(429, headers={"x-ratelimit-reset": str(int(Rechner.wahr()) + 2)}, text="")
        if was == "post_abgelehnt":
            return fehler(400, "invalid-order", "Order rejected")
        q, k = b["quantity"], self.kurs
        if nachkommastellen(q) > self.stellen:
            return fehler(400, "quantity-precision-mismatch", f"invalid quantity precision {self.stellen}")
        if q < 0 and abs(q) > self.menge - self._reserviert() + 1e-9:
            return fehler(400, "selling-equity-not-owned", f"Selling more equities than owned, owned: {self.menge - self._reserviert():g}")
        if abs(q) * k < 1.0 and q > 0:
            return fehler(400, "min-quantity-exceeded", f"must trade at least {1 / k:.8f}")
        gesperrt = sum((abs(o["quantity"]) - o["filled"]) * k for o in self.offen() if o["quantity"] > 0)
        if q > 0 and q * k > self.bar - gesperrt + 1e-9:
            return fehler(400, "insufficient-free-for-stocks-buy", "Insufficient free funds")
        self.nid += 1
        o = dict(id=self.nid, wer="bot", ticker=b["ticker"], quantity=q, status="NEW", filled=0.0, kurs=None, wahr=Rechner.wahr(), tag=berlin().date())
        self.bei_post(o)
        self.orders.append(o)
        for nach, anteil, ende in self._lebenslauf(o):
            Uhr.wecker.append((Uhr.mono + nach, lambda o=o, a=anteil, e=ende: self.fuelle(o, a, e)))
        self.notiz(f"BROKER nimmt {o['id']} an: {q:+g} zu etwa {k} ({o['art']})")
        if was == "post_timeout_da":
            Uhr.vor(15); raise httpx.ReadTimeout("Antwort kam nicht", request=req)
        if was == "post_504_da":
            Uhr.vor(5); return httpx.Response(504, text="Gateway Timeout")
        if was == "post_408_da":
            Uhr.vor(5); return httpx.Response(408, json={"code": "Timed-out"})
        if was == "post_ohne_id":
            return httpx.Response(200, text="")
        if was == "post_kaputt":
            return httpx.Response(200, text='{"id": 12')
        return httpx.Response(200, json=self._json(o))

    def _delete(self, req, pfad):
        o = next((x for x in self.orders if str(x["id"]) == pfad.rsplit("/", 1)[-1]), None)
        was = self._wuerfeln(("del_timeout", "del_502", "del_zu_spaet"))
        self.notiz(f"DELETE {o['id'] if o else '?'} ({was or 'normal'})")
        if was == "del_502":
            return httpx.Response(502, text="Bad Gateway")
        if o is None or o not in self.offen():
            return fehler(404, "entity-not-found", "Order not found")
        if was == "del_zu_spaet":                           # 200, die Order wird trotzdem ausgefuehrt
            Uhr.wecker.append((Uhr.mono + 0.5, lambda: self.fuelle(o, 1)))
            return httpx.Response(200)
        o["status"], o["fertig"] = "CANCELLED", Uhr.mono
        if was == "del_timeout":
            Uhr.vor(15); raise httpx.ReadTimeout("Antwort kam nicht", request=req)
        return httpx.Response(200)


# =================================================================================== Bot
class Welt:
    """Ein Rechner mit eigenem data-Ordner, ein Konto, ein Markt."""
    AUSGANG = {**DEFAULT_SETTINGS, **json.loads((WURZEL / "settings.json").read_text(encoding="utf-8")), "strategy_mode": "etf",
               "desktop_notifications_enabled": False}

    def __init__(self, saat=0, start=date(2027, 1, 12), tage=60, bar=1000.0, pendel=False, markt=None, **einstellungen):
        self.z = random.Random(saat)
        Rechner.anfang(datetime(start.year, start.month, start.day, 8, 0, tzinfo=BERLIN))
        MELDUNGEN.clear()
        self.m = markt or Markt(random.Random(saat * 7 + 1), start, tage, pendel=pendel)
        self.b = T212(self.m, random.Random(saat * 7 + 2), bar)
        self.y = Yahoo(self.m, random.Random(saat * 7 + 3))
        be.fetch_candles = self.y
        be.notify = self._melden
        self.meldungen = []                                 # (Zeit, Titel, Text), geht nie verloren
        self.ordner = pathlib.Path(tempfile.mkdtemp(prefix="pruef_etf_"))
        self.s = {**self.AUSGANG, **einstellungen}
        self.fehler = Counter()
        self.programmfehler = []
        self.kills = []
        self.neustart()

    def _melden(self, titel, text="", **k):
        self.meldungen.append((Rechner.wahr(), titel, text))
        self.b.notiz(f"MELDUNG {titel}: {text}")

    def neustart(self):
        be.JOURNAL_DB_FILE = self.ordner / "journal.db"
        self.e = be.BotEngine(self.b.client(), BotState(), lambda: self.s, lambda: [], dry_run=False)
        self.b.notiz("BOT gestartet")

    def tick(self, n=1, pause=60.0):
        """Durchlaeufe wie in BotEngine._run_loop, auch die Fehlerbehandlung."""
        for _ in range(n):
            if self.e._stop_event.is_set():
                return
            be.JOURNAL_DB_FILE = self.ordner / "journal.db"
            try:
                s = self.e._einstellungen()
                self.e.risk_manager.settings = s
                self.e._tick(s)
            except Exception as exc:
                self.fehler[type(exc).__name__] += 1
                if not isinstance(exc, (tc.Trading212ApiError, MarketDataError, OSError, sqlite3.OperationalError)):
                    self.programmfehler.append(f"{berlin()}: {''.join(traceback.format_exception(exc)[-3:])}")
                self.b.notiz(f"FEHLER im Durchlauf: {type(exc).__name__}: {exc}")
            Uhr.vor(pause)

    def uhr(self, tag: date, minute: float):
        Rechner.stelle(datetime(tag.year, tag.month, tag.day, tzinfo=BERLIN).replace(hour=int(minute) // 60, minute=int(minute) % 60,
                                                                                     second=int(minute * 60) % 60))

    # ---- ablesen
    @property
    def lose(self):
        return [dict(t) for t in self.e.journal.get_all_open_trades() if ist_etf_trade(t)]

    @property
    def journal(self):
        return round(sum(t["quantity"] for t in self.lose), 9)

    @property
    def zustand(self):
        return state_file.lesen(self.ordner / "etf_modus.json")[1]

    @property
    def sperre(self):
        return self.ordner / "order_unklar.json"

    def meldung(self, teil, seit=0.0):
        return any(teil in t or teil in x for w, t, x in self.meldungen if w >= seit)

    @property
    def einsatz(self):
        return min(max(self.s["etf_einsatz_pct"], 0), 100) / 100

    def zu(self):
        shutil.rmtree(self.ordner, ignore_errors=True)

    def kill_im_anderen_thread(self, alles=False):
        """Der Knopf im Dashboard: eigener Thread. Rueckgabe: der Thread, das Ergebnis landet in self.kills."""
        e = self.e

        def druecken():
            try:
                self.kills.append((Rechner.wahr(), e.kill(liquidate_all=alles)))
            except faeden.Absturz:                          # das ganze Programm ist weg, also auch dieser Thread
                self.b.notiz("BOT weg, der Kill-Switch kam nicht zu Ende")
                raise
            except BaseException as exc:
                self.kills.append((Rechner.wahr(), {"closed_positions": [], "errors": [f"KILL ABGEBROCHEN: {type(exc).__name__}: {exc}"], "abbruch": exc}))
        t = be.threading.Thread(target=druecken, daemon=True)
        self.b.notiz("MENSCH drueckt den Kill-Switch")
        t.start()
        e._stop_event.wait(10)
        return t


def naechster_handelstag(d: date) -> date:
    d += timedelta(days=1)
    while not xetra_offen(d):
        d += timedelta(days=1)
    return d


# =================================================================================== Profile
NETZ = dict(get_timeout=.01, get_502=.01, get_429=.01, get_connect=.01, post_timeout_da=.08, post_timeout_weg=.05, post_504_da=.04, post_504_weg=.03,
            post_408_da=.04, post_connect=.05, post_429=.05, post_abgelehnt=.05, post_ohne_id=.03, post_kaputt=.03, del_timeout=.1, del_502=.1, del_zu_spaet=.1)
ORDER = dict(langsam=.12, lange=.08, sehr_langsam=.05, teil=.10, teil_dann_rest=.08, verworfen=.10)
LEER = dict(get_unvollstaendig=.02)
PROFILE = {
    "sauber": {},
    "netz": {"p": NETZ},
    "orders": {"p": ORDER, "verzug": True},
    "absturz": {"p": {**NETZ, **ORDER}, "absturz": .25, "verzug": True},
    "mensch": {"p": ORDER, "mensch": .25},
    "kill": {"p": {**NETZ, **ORDER}, "kill": .12, "pause": .1, "verzug": True},
    "yahoo": {"yahoo": dict(fehler=.15, alt=.1, tag_fehlt=.1, nan=.05, unsinn=.05), "etf_weg": .03},
    "platte": {"p": ORDER, "platte": .15, "absturz": .1},
    "journal": {"p": ORDER, "journal": .15},
    "uhr": {"p": {**NETZ, **ORDER}, "uhr": True, "absturz": .15},
    "modus": {"p": ORDER, "modus": .1, "absturz": .1},
    "leer": {"p": {"get_leer": .01, "get_unvollstaendig": .01}},
    "alles": {"p": {**NETZ, **ORDER}, "absturz": .1, "mensch": .06, "kill": .03, "pause": .05, "verzug": True, "platte": .05, "journal": .03, "uhr": True, "modus": .03,
              "yahoo": dict(fehler=.05, alt=.05, tag_fehlt=.05, nan=.02, unsinn=.02)},
    # Ein Abruf des Depots kommt leer an, waehrend Orders abgelehnt oder nur zum Teil ausgefuehrt werden (Fund der Pruefung vom 2026-12-28)
    "leer_orders": {"p": {**ORDER, **LEER}},
    "leer_orders_verzug": {"p": {**ORDER, **LEER}, "verzug": True},
    "leer_orders_kill": {"p": {**ORDER, **LEER}, "kill": .12, "pause": .1},
    "leer_alles": {"p": {**NETZ, **ORDER, **LEER, "get_leer": .01}, "absturz": .1, "kill": .03, "pause": .05, "verzug": True},
    # Die Order-Historie zeigt eine Zeile je Teilausfuehrung oder auch Orders, die noch laufen (siehe historie_zeilen)
    "historie": {"p": {**NETZ, **ORDER, "teil_dann_rest": .25}, "absturz": .1, "mensch": .06, "kill": .05, "verzug": True, "historie": True},
    # Ein Mensch handelt winzige Mengen desselben ETF, oft weniger als 0,2 % vom Bestand des Bots (Fund der Zufallsrunden vom 2026-12-28)
    "mensch_klein": {"p": ORDER, "mensch": .3, "klein": True, "kill": .04},
    # Eine oder mehrere Auskuenfte antworten Minuten bis Stunden lang gar nicht, waehrend Orders weiter durchgehen (siehe Lauf.ausfall)
    "ausfall": {"p": ORDER, "ausfall": .4, "kill": .08, "verzug": True},
    "ausfall_netz": {"p": {**NETZ, **ORDER}, "ausfall": .3, "kill": .05, "absturz": .08, "verzug": True},
    "ausfall_mensch": {"p": ORDER, "ausfall": .3, "kill": .05, "mensch": .15, "verzug": True},
}
AUSKUENFTE = {"offene Orders": "/equity/orders", "Historie": "/equity/history/orders", "Depot": "/equity/portfolio", "Kontostand": "/equity/account/cash"}
# Die Nummer des Profils steckt in der Saat. Neue Profile immer hinten anhaengen, sonst laufen alle alten Startwerte anders ab.
NUMMER = {name: nr for nr, name in enumerate(["absturz", "alles", "journal", "kill", "leer", "mensch", "modus", "netz", "orders", "platte", "sauber", "uhr", "yahoo",
                                              "leer_orders", "leer_orders_verzug", "leer_orders_kill", "leer_alles", "historie", "mensch_klein",
                                              "ausfall", "ausfall_netz", "ausfall_mensch"])}
# Wie server/uebung_plan_halten.csv: ein Tag mit wenig Einsatz, dann zwei Wochen „Halten“ mit wechselndem Einsatz, dann vier Tage die echte Taktik
FAHRPLAN = [(10.0, False), *((e, True) for e in (50.0, 10.0, 50.0, 10.0, 50.0, 10.0, 50.0, 50.0, 50.0, 50.0, 50.0)), *[(50.0, False)] * 4]      # (Einsatz, Halten?)
TOLERANZ_EUR = 3.0          # Runden, Cent und die Bewegung zwischen Rechnen und Senden (dazu 1 % des Kapitals, siehe R2)


class Lauf:
    def __init__(self, saat: int, profil: str, tage: int):
        profil, _, dazu = profil.partition("+")             # „alles+fahrplan“: derselbe Lauf wie „alles“, dazu der Fahrplan
        assert dazu in ("", "fahrplan"), dazu
        self.saat, self.profil, self.pr, self.fahrplan = saat, profil, PROFILE[profil], bool(dazu)
        self.splits = {}                                    # Tag -> (Faktor, Form in der Order-Historie, so viele Sekunden hinkt Yahoo nach)
        if saat >= 1_000_000_000:                           # derselbe Lauf, dazu ein oder zwei Aktiensplits
            z4 = random.Random(f"Split {profil}-{saat}")
            for _ in range(z4.choice([1, 1, 2])):
                self.splits[z4.randrange(1, tage)] = (z4.choice([2, 2, 3, 4, 5, 10, 1.5, 0.5, 0.2, 0.1]), z4.choice(["", "", "tausch", "tausch", "ohne Absender", "differenz"]),
                                                      z4.choice([0, 0, 0, 7200, 100000]) if profil != "sauber" else 0)
            saat -= 1_000_000_000
        self.klein, self.hoechst = bool(self.pr.get("klein")), 0.0   # hoechst: groesster Bestand laut Journal
        self.rest_eur = 3.0 if self.klein else 1.0          # so viel darf ohne Meldung liegen bleiben, siehe abweichung
        self.grob = 1.0                                     # siehe rest_erlaubt
        self.liegt = 0.0                                    # so viele Stueck blieben beim letzten Verkauf liegen
        self.z = random.Random(f"{profil}-{saat}")
        self.z2 = random.Random(f"spaeter dazu-{profil}-{saat}")      # fuer neue Lagen, damit die alten Saaten ihren Ablauf behalten
        self.z3 = random.Random(f"Datei loeschen-{profil}-{saat}")    # ebenso
        z = self.z
        self.start = naechster_handelstag(date(2026, 12, 1) + timedelta(days=z.randrange(0, 600)))
        self.w = Welt(saat=saat * 1000 + NUMMER[profil], start=self.start, tage=tage, bar=z.choice([500.0, 1000.0, 5000.0, 50000.0]), pendel=saat % 4 != 0,
                      etf_einsatz_pct=z.choice([50.0, 50.0, 100.0]), etf_taktik=z.choice(["h1_bremse", "h1_bremse", "h1_nasdaq"]))
        self.w.s.update(equity_kill_pct=z.choice([10.0, 25.0]))
        self.tage = tage
        b = self.w.b
        b.p = dict(self.pr.get("p", {}))
        b.stellen = z.choice([5, 5, 5, 4, 3]) if profil != "sauber" else 5
        self.w.y.p = dict(self.pr.get("yahoo", {}))
        if self.pr.get("verzug"):
            gleich = z.choice([0, 2, 5, 20, 100])
            b.verzug = {k: gleich if z.random() < 0.5 else z.choice([0, 0, 3, 20, 100]) for k in ("pos", "bar", "hist")}
        if self.pr.get("uhr"):
            b.uhr = z.choice([0, -2, 2, -8, 8, -60, 60])
        if self.pr.get("historie"):
            b.historie_art, b.historie_laufend = z.choice(["", "je Teil", "Teil allein", "ohne Summe"]), z.random() < 0.6
        b.bei_post = self.pruefe_order
        b.haken = self.haken
        self.absturz_in = None                              # nach so vielen Anfragen, Datei- oder Journal-Schritten stirbt der Bot
        self.kill_in = None
        self.kill_thread = None
        self.platte_voll = self.journal_zu = False
        self.etf_weg_bis = None
        self.daneben = 0
        b.journal, b.ungebucht = lambda: self.w.journal, self.ungebucht
        self.freigegeben = 0.0                              # wann der Mensch zuletzt order_unklar.json geloescht hat
        self.genannt, self.genannt_nr = 0.0, 0              # so viele Stuecke, von denen er nichts weiss, nannte der letzte Kill-Switch, und die Nummer der Order davor
        self.schon_gewarnt = set()
        self.split_unklar = False                           # diesen Aktiensplit kann der Bot nicht erkennen, er fragt
        self.verstoesse = []
        self.statistik = Counter()
        self.unbekannt_seit = None
        if self.fahrplan:
            zp = random.Random(f"Fahrplan {profil}-{saat}")
            self.mit_halten, self.erster_tag = zp.random() < 0.67, zp.randrange(4)      # bis zum ersten Tag gilt noch, was von Hand eingestellt war
            self.w.y.notenbank = random.Random(f"Notenbank {profil}-{saat}")
            self.umstellen(-1)
        self._einhaken()

    # ---- Regeln, die bei jeder Order gelten
    def pruefe_order(self, o):
        b, w = self.w.b, self.w
        o["einsatz"] = w.einsatz                            # der von heute. Abends stellt der Fahrplan um, ausgefuehrt wird manche Order erst danach
        k, q = b.kurs, o["quantity"]
        if w.y.luecke == berlin().date():                   # ab 12 Uhr rechnet er auch mit Luecke, das Ziel ist dann ein anderes
            self.statistik["mit Luecke in den Kursen gerechnet"] += 1
            return
        if q > 0:
            tag = self.w.zustand.get("tag")
            soll = w.m.soll(date.fromisoformat(tag), w.einsatz, w.s["etf_taktik"] == "h1_bremse")
            offen = sum(x["quantity"] - x["filled"] for x in b.offen() if x["quantity"] > 0)
            kapital = b.bar + b.bot * k - b.eben_bewegt(-1)
            wert = (b.bot + offen + q) * k
            if wert > soll * kapital + 0.01 * kapital + TOLERANZ_EUR:
                self.bruch("R2", f"Kauf {q:g} zu {k}: danach {wert:.2f} € im ETF, erlaubt {soll:.1%} von {kapital:.2f} = {soll * kapital:.2f}")
            if w.e._stop_event.is_set() or w.e._pause_event.is_set():
                self.statistik["kauf trotz pause/stop (Rennen)"] += 1
            if any(s > self.freigegeben and "kauft erst nach Freigabe wieder" in x for s, _, x in w.meldungen):
                self.bruch("R12", f"Kauf {q:g}, obwohl der Mensch den Verkauf von Hand noch nicht freigegeben hat")
        else:
            offen = sum(abs(x["quantity"]) - x["filled"] for x in b.offen() if x["quantity"] < 0)
            kill = threading.current_thread() is not threading.main_thread() or w.e._stop_event.is_set()
            if not kill and w.zustand.get("tag"):
                soll = w.m.soll(date.fromisoformat(w.zustand["tag"]), w.einsatz, w.s["etf_taktik"] == "h1_bremse")
                bekannt = b.bot + b.genommen                # Stuecke des Bots, die ein Mensch eben verkauft hat, kennt nur das Journal noch
                kapital, wert = b.bar + bekannt * k - b.eben_bewegt(1), (bekannt - offen + q) * k
                if soll > 0 and wert < soll * kapital - 0.01 * kapital - TOLERANZ_EUR:
                    self.bruch("R2", f"Verkauf {-q:g} zu {k}: danach {wert:.2f} € im ETF, Ziel {soll:.1%} von {kapital:.2f} = {soll * kapital:.2f}")
            # Um weniger als einen Cent darf er sich verrunden. Handelt ein Mensch winzige Mengen, duldet der Bot bis zu 0,2 % Fehlbestand
            # ohne Rueckfrage (siehe EtfModus._fehlbestand). So viel kann er spaeter zu viel verkaufen.
            self.hoechst = max(self.hoechst, w.journal)
            if -q > b.bot - offen + max(1e-6, 0.01 / k, 0.002 * self.hoechst if self.klein else 0.0):
                self.bruch("R3", f"Verkauf {-q:g}, dem Bot gehoeren {b.bot:g}, davon schon im Verkauf {offen:g}, dem Menschen {b.mensch:g}")

    def bruch(self, regel, text):
        zeile = f"{regel} am {berlin():%Y-%m-%d %H:%M}: {text}"
        self.verstoesse.append(zeile)
        self.w.b.notiz("*** REGELBRUCH " + zeile)

    # ---- Stoerungen an beliebiger Stelle
    def _einhaken(self):
        self._echt = (state_file.schreiben, jm.Journal.log_entry, jm.Journal.log_exit)
        lauf = self

        def datei(path, data, mit_sicherung=True):
            lauf.schritt("vor Datei")
            if lauf.platte_voll:
                raise OSError(28, "No space left on device")
            lauf._echt[0](path, data, mit_sicherung)
            lauf.schritt("nach Datei")

        def journal(echt):
            def f(selbst, *a, **k):
                lauf.schritt("vor Journal")
                if lauf.platte_voll or lauf.journal_zu:
                    raise sqlite3.OperationalError("database is locked")
                r = echt(selbst, *a, **k)
                lauf.schritt("nach Journal")
                return r
            return f
        state_file.schreiben = datei
        jm.Journal.log_entry, jm.Journal.log_exit = (journal(f) for f in self._echt[1:])

    def aushaken(self):
        state_file.schreiben, jm.Journal.log_entry, jm.Journal.log_exit = self._echt

    def haken(self, wann, m, pfad):
        self.schritt(f"{wann} {m} {pfad}")

    def ausfall(self):
        """Ab jetzt antworten eine oder mehrere Auskuenfte nicht mehr, fuer 20 Sekunden bis eine Stunde."""
        z, b = self.z2, self.w.b
        tot = z.sample(sorted(AUSKUENFTE), z.choice([1, 1, 1, 2, 2, 3, 4]))
        bis, art = Uhr.mono + z.choice([20, 45, 90, 300, 900, 3600]), z.choice(["get_502", "get_502", "get_timeout"])
        pfade = {AUSKUENFTE[name] for name in tot}
        b.get_antwort = lambda pfad: art if pfad in pfade and Uhr.mono < bis else None
        b.notiz(f"AUSFALL {', '.join(tot)} fuer {bis - Uhr.mono:.0f} s ({art})")
        self.statistik["Ausfaelle"] += 1

    def schritt(self, wo):
        TAKT.schlafen(0)                                    # hier darf der andere Thread dazwischen
        if threading.current_thread() is not threading.main_thread():
            return                                          # Kill-Switch-Thread: hier nichts einstreuen
        if self.kill_in is not None and self.kill_thread is None:
            self.kill_in -= 1
            if self.kill_in <= 0:
                self.kill_in = None
                self.w.b.notiz(f"(Kill bei: {wo})")
                self.kill_thread = self.w.kill_im_anderen_thread()
        if self.absturz_in is not None:
            self.absturz_in -= 1
            if self.absturz_in <= 0:
                self.absturz_in = None
                self.statistik["abstuerze"] += 1
                self.w.b.notiz(f"BOT stuerzt ab: {wo}")
                raise Absturz(wo)

    def tick(self, n=1):
        for _ in range(n):
            try:
                self.w.tick()
                self.w.b.schuld_kuerzen()
            except Absturz:
                if self.kill_thread is not None and self.kill_thread.is_alive():      # das Programm stirbt im Ganzen, auch der Notverkauf
                    TAKT.prozess_toeten()
                    self.kill_thread = None
                    self.statistik["absturz mitten im Kill"] += 1
                Uhr.vor(self.z.choice([5, 30, 200, 900]))
                self.absturz_in = None
                self.w.neustart()
            if self.kill_thread is not None:
                self.nach_kill()

    # ---- Kill
    def nach_kill(self):
        self.kill_thread.join(7200)
        if self.kill_thread.is_alive():
            self.bruch("R6", "Kill-Switch haengt")
        self.kill_thread = None
        w, b = self.w, self.w.b
        if not any(a["art"] == "KAUF" for a in w.e._etf_modus()._offene()):      # sonst fehlt im Journal auch noch der eigene Kauf
            self.nachgekauft_umbuchen(b.bot - w.journal)    # vor dem Kill galten sie als Stuecke des Menschen, der Kill laesst sie liegen
        if w.e._kill_nachholen:                             # wie am Ende von _run_loop
            try:
                w.kills.append((Rechner.wahr(), w.e.kill(nachgeholt=True)))
            except Absturz:                                 # das Programm stirbt dabei, niemand liest mehr eine Antwort
                self.statistik["absturz mitten im Kill"] += 1
                w.kills = []
                Uhr.vor(self.z.choice([5, 30, 200, 900]))
                w.neustart()
                return
        self.statistik["kills"] += 1
        res = [r for _, r in w.kills]
        w.kills = []
        gemeldet = [f for r in res for f in r["errors"]]
        Uhr.vor(400)                                        # laeuft noch etwas beim Broker?
        rest = b.bot * b.kurs
        if any("abbruch" in r for r in res) or "Notverkauf ist abgebrochen" in str(gemeldet):
            self.bruch("R6", f"Kill-Switch abgebrochen: {gemeldet}")
        # Liegen im Depot Stuecke, von denen der Bot nichts weiss (nach einem Aktiensplit seine eigenen, sonst die eines Menschen), nennt er sie. Mehr als
        # die eigenen, die er noch hat, muessen es mindestens sein. Ab da kuemmert sich der Mensch darum, siehe pruefe_bestand
        nennt = [f for f in gemeldet if "von denen der Bot nichts weiß" in f]
        self.genannt = max((float(q) for f in nennt for q in re.findall(r"liegen noch (\S+) Stück", f)), default=0.0)
        self.genannt_nr = b.nid
        self.statistik["kill: nennt Stuecke, die er nicht kennt"] += bool(nennt)
        liegt_noch = b.bot > self.rest_erlaubt() and not self.kill_darf_schweigen()
        if liegt_noch and not gemeldet:
            self.bruch("R6", f"nach dem Kill liegen noch {b.bot:g} Stueck des Bots ({rest:.2f} €) beim Broker, gemeldet wurde nichts: {res}")
        elif liegt_noch and len(nennt) == len(gemeldet) and self.genannt * 1.0001 + self.rest_erlaubt() < b.bot:
            self.bruch("R6", f"nach dem Kill liegen noch {b.bot:g} Stueck des Bots ({rest:.2f} €) beim Broker, genannt hat er {self.genannt:g}: {res}")
        elif nennt and b.verzug["pos"] <= 5 and (b.menge - (state_file.lesen(w.ordner / "eigene_bestaende.json")[1].get(TK) or 0.0)) * b.kurs < 0.5:
            self.bruch("R6", f"der Kill nennt {self.genannt:g} Stueck, die es nicht gibt. Bot {b.bot:g}, Mensch {b.mensch:g}: {gemeldet}")
        elif b.bot > self.rest_erlaubt():
            self.statistik["kill: Rest gemeldet"] += 1
            unterwegs = sum(abs(o["quantity"]) - o["filled"] for o in b.offen() if o["quantity"] < 0)
            if b.bot - unterwegs > 0.01 * max(b.bot, 1e-9) and (b.bot - unterwegs) * b.kurs > 5:
                self.statistik["kill: Rest gemeldet, aber fuer ihn laeuft kein Verkauf"] += 1
        # Der Mensch liest die Meldung und startet spaeter wieder
        Uhr.vor(self.z.choice([600, 3600, 20000]))
        w.neustart() if self.z.random() < 0.5 else w.e._stop_event.clear()

    # ---- Mensch
    def mensch(self):
        z, b = self.z, self.w.b
        if self.pr.get("klein") and self.z2.random() < 0.7:         # fuer 1,20 Euro bis 0,5 % vom Bestand des Bots
            menge = round(self.z2.uniform(1.2, max(2.5, 0.005 * b.bot * b.kurs)) / b.kurs, 5)
            if self.z2.random() < 0.65 and b.bar > 300:
                self.mensch_kauft(menge)
            elif b.menge > menge and not b.offen():
                b.mensch_handelt(-menge)
            return
        was = z.choice(["kauft", "kauft", "verkauft eigene", "verkauft vom Bot", "verkauft vom Bot", "zahlt ein", "hebt ab", "bestaetigt"])
        if was == "kauft" and b.bar > 200:
            self.mensch_kauft(round(z.uniform(0.05, 0.4) * b.bar / b.kurs, 5))
        elif was == "verkauft eigene" and b.mensch > 0:
            b.mensch_handelt(-round(b.mensch * z.choice([1.0, 1.0, 0.5]), 5) if b.mensch > 1e-4 else -b.mensch)
        elif was == "verkauft vom Bot" and b.bot * b.kurs > 20 and not b.offen():
            b.mensch_handelt(-round(b.mensch + b.bot * z.choice([1.0, 0.5, 0.1]), 9))
        elif was == "zahlt ein":
            b.einzahlen(round(z.uniform(0.1, 1.0) * (b.bar + b.bot * b.kurs), 2))
        elif was == "hebt ab" and b.bar > 100:
            b.einzahlen(-round(z.uniform(0.05, 0.5) * b.bar, 2))
        elif was == "bestaetigt" and b.mensch > 0:
            self.eigene_speichern({TK: round(b.mensch, 6)})

    def mensch_kauft(self, menge):
        self.w.b.mensch_handelt(menge)
        if self.w.zustand.get("frage"):
            # Der Bot vermisst Stuecke und hat danach gefragt. Kauft der Mensch jetzt welche, ohne sie einzutragen, haelt der Bot sie fuer
            # die vermissten (bekannt, siehe gemeinsam/wissen/fallen.md). Hier traegt er sie ein, wie es in der Meldung steht.
            self.eigene_speichern({TK: round(self.w.b.mensch, 6)})

    def eigene_speichern(self, zahl):
        """Hat er keine eigenen Stuecke mehr, loescht er die Datei oft, statt {} zu speichern. Beides muss dasselbe bedeuten."""
        datei = self.w.ordner / "eigene_bestaende.json"
        if not zahl and self.z3.random() < 0.5:
            datei.unlink(missing_ok=True)
            self.w.b.notiz("MENSCH loescht eigene_bestaende.json")
            self.statistik["eigene_bestaende.json geloescht"] += 1
            return
        datei.write_text(json.dumps(zahl), encoding="utf-8")
        os.utime(datei, (time.time(), time.time()))             # gespeichert nach der virtuellen Uhr, der Bot fragt danach

    def mensch_gibt_frei(self, sofort=False):
        """Der Mensch macht, was in den Meldungen steht: in der App nachsehen, die Zahl seiner eigenen Stuecke in eigene_bestaende.json
        berichtigen, dann die Sperrdatei loeschen. Geht es nur um ein paar Euro, rechnet er nicht nach, sondern uebernimmt die Zeile, die
        der Bot vorschlaegt. Dann gehoeren ihm eben diese Stuecke."""
        w = self.w
        if w.sperre.exists() and (sofort or self.z.random() < 0.3):
            if not self.unterwegs():
                self.nachgekauft_umbuchen(w.b.bot - w.journal)      # auch wenig: Er traegt die Zahl ein, die der Bot nennt
            unbekannt = w.b.bot - w.journal
            if (self.rest_eur > 1 or unbekannt * w.b.kurs > 1) and 1e-6 < unbekannt <= self.rest_erlaubt() and not self.unterwegs():
                w.b.bot, w.b.mensch = round(w.b.bot - unbekannt, 9), round(w.b.mensch + unbekannt, 9)
            eigene, zahl = w.ordner / "eigene_bestaende.json", {TK: round(w.b.mensch, 6)} if w.b.mensch > 1e-6 else {}
            if state_file.lesen(eigene)[1] != zahl:
                self.eigene_speichern(zahl)
                w.b.notiz(f"MENSCH berichtigt eigene_bestaende.json: {zahl}")
                if not sofort and self.z2.random() < 0.3:
                    return                                  # und vergisst, die Sperrdatei zu loeschen
            if w.zustand.get("frage"):
                w.b.genommen = 0.0                          # „die des Bots sind verkauft“: Was er ab jetzt kauft, gehoert ihm
            w.sperre.unlink(missing_ok=True); w.b.notiz("MENSCH loescht order_unklar.json")
            self.freigegeben = Rechner.wahr()
        wache = w.ordner / "equity_guard.json"
        if state_file.lesen(wache)[1].get("halted") and (sofort or self.z.random() < 0.15):
            wache.unlink(); w.b.notiz("MENSCH loescht equity_guard.json")

    # ---- Ablauf
    def umstellen(self, nr):
        """Der Fahrplan, am Abend des Tages nr: Das gilt ab morgen."""
        d, w = nr + 1 - self.erster_tag, self.w
        einsatz, halten = FAHRPLAN[d % len(FAHRPLAN)] if d >= 0 else (50.0, False)
        halten = halten and self.mit_halten
        neu = dict(etf_einsatz_pct=einsatz, etf_taktik="halten_nasdaq" if halten else "h1_bremse")
        if any(w.s[k] != v for k, v in neu.items()):
            w.b.notiz(f"FAHRPLAN stellt um: {neu}")
            self.statistik["fahrplan: umgestellt"] += 1
        w.s.update(neu)
        w.m.halten = halten

    def laufe(self):
        w, tag = self.w, self.start
        for nr in range(self.tage):
            self.ein_tag(tag, nr)
            if self.fahrplan:
                self.umstellen(nr)
            tag = naechster_handelstag(tag)
            if self.verstoesse:
                break
        if not self.verstoesse:
            self.ausklang(tag)
        if w.programmfehler:
            self.verstoesse.append(f"R10: {len(w.programmfehler)} Programmfehler, der erste: {w.programmfehler[0]}")
        self.aushaken()
        w.zu()
        return self.verstoesse

    def aktiensplit(self, tag, faktor, zeigt, yahoo_s):
        """Um 8 Uhr, vor der Eroeffnung. Er faellt aus, wenn ein Mensch eigene Stuecke haelt, eben welche des Bots verkauft hat oder noch eine Frage offen ist:
        Welche Stuecke danach wem gehoeren, kann der Bot dann aus einer Zahl nicht ablesen (bekannte Grenze, steht in fallen.md). Dasselbe gilt, wenn
        die Frage schon beantwortet ist, der Bot den Handverkauf aber noch nicht ausgetragen hat (auch wenn nur ein paar Cent fehlen), und wenn noch
        offen ist, was aus seinem Kauf wurde. Hat er zu verschiedenen Kursen gekauft und einen Teil verkauft, weicht sein Einstand im Journal von dem im
        Depot ab. Ueber 5 Prozent erkennt er den Split nicht und fragt, wem die Stuecke gehoeren. Auch das ist bekannt und wird nur gezaehlt."""
        w, b = self.w, self.w.b
        w.uhr(tag, 477)
        self.tick(1)                                        # der echte Bot laeuft auch nachts: Er weiss, ob bis eben alles gestimmt hat
        w.uhr(tag, 480)
        if (b.mensch > 1e-9 or b.genommen > 1e-9 or w.sperre.exists() or state_file.lesen(w.ordner / "eigene_bestaende.json")[1]
                or (self.pr.get("mensch") and b.bot < w.journal - 1e-9 and not self.unterwegs())
                or (w.zustand.get("absicht") or {}).get("art") == "KAUF"
                or not 5 < b.kurs / faktor < 5000):         # ueber 5.000 Euro waere der kleinste Schritt auf einem kleinen Konto zu grob
            b.notiz("kein Aktiensplit")
            return
        self.statistik["aktiensplits"] += b.bot > 1e-9
        betrag = sum(x["quantity"] * x["entry_price"] for x in w.lose)
        self.split_unklar = betrag > 0 and abs(b.bot * b.einstand / betrag - 1) >= 0.049
        b.split(faktor, zeigt)
        self.hoechst, self.liegt, self.grob = self.hoechst * faktor, self.liegt * faktor, max(1.0, self.grob * faktor)
        if yahoo_s:
            w.m.tages_faktor = w.m.faktor / faktor
            Uhr.wecker.append((Uhr.mono + yahoo_s, lambda: setattr(w.m, "tages_faktor", None)))
        self.tick(4)                                        # der echte Bot sieht jede Minute nach, auch vor der Eroeffnung, und das Depot hinkt hier
        #                                                     bis zu 100 Sekunden nach. Danach kann alles passieren

    def ein_tag(self, tag, nr):
        z, w, b, pr = self.z, self.w, self.w.b, self.pr
        if nr in self.splits:
            self.aktiensplit(tag, *self.splits[nr])
        vorher = (b.bot, b.bar)
        if pr.get("etf_weg") and self.etf_weg_bis is None and z.random() < pr["etf_weg"]:
            self.etf_weg_bis = nr + z.randrange(4, 8)
            b.notiz("Yahoo liefert SXRV.DE ein paar Tage lang nicht")
        if self.etf_weg_bis is not None and nr >= self.etf_weg_bis:
            self.etf_weg_bis = None
        w.y.weg = lambda symbol, tf: symbol == ETF and self.etf_weg_bis is not None
        spaet = xetra_schluss(tag) - 40
        w.uhr(tag, z.choice([525, 550, 553, 555, 556, 560, 580, 600, 660, 719, 725, 800, min(spaet, 960)]) + z.random())
        if pr.get("uhr") and z.random() < 0.15:
            Rechner.verstellen(z.choice([-3600, -600, -30, -6, 6, 30, 600, 3600]) if abs(Rechner.versatz) < 100 else -Rechner.versatz)
        for _ in range(z.choice([1, 2, 2, 3])):
            if z.random() < pr.get("absturz", 0):
                self.absturz_in = z.randrange(1, 90)
            if z.random() < pr.get("kill", 0):
                self.kill_in = z.randrange(1, 90)
                w.e._KILL_WARTEZEIT_S = z.choice([90.0, 90.0, 90.0, 0.01])      # 90 ist der echte Wert
            if z.random() < pr.get("pause", 0):
                (w.e.resume if w.e._pause_event.is_set() else w.e.pause)()
            if z.random() < (pr.get("modus", 0) if w.s["strategy_mode"] == "etf" else 0.3):
                w.s["strategy_mode"] = "swing" if w.s["strategy_mode"] == "etf" else "etf"
                b.notiz(f"MENSCH stellt strategy_mode auf {w.s['strategy_mode']}")
            self.platte_voll = z.random() < pr.get("platte", 0)
            self.journal_zu = z.random() < pr.get("journal", 0)
            if self.platte_voll or self.journal_zu:
                b.notiz("Platte voll" if self.platte_voll else "Journal gesperrt")
            if pr.get("ausfall") and self.z2.random() < pr["ausfall"]:
                self.ausfall()
            self.tick(z.randrange(1, 7))
            if z.random() < pr.get("mensch", 0):
                self.mensch()
            if z.random() < 0.3:
                self.tick(z.randrange(1, 4))
            self.platte_voll = self.journal_zu = False
            Uhr.vor(z.choice([0, 60, 600, 1800]))
        self.absturz_in = self.kill_in = None
        b.get_antwort = lambda pfad: None                   # am Ende des Tages antwortet alles wieder
        w.e._pause_event.clear() if z.random() < 0.5 else None
        w.uhr(tag, 560)                                     # auch wer frueh anfing, sieht noch das Handelsfenster ab 09:15
        self.tick(4)
        # Zeit zum Klaeren: Der Bot laeuft weiter, bis nichts mehr offen ist (hoechstens rund 25 Minuten)
        for _ in range(25):
            if not self.unterwegs():
                break
            self.tick()
        self.tick(4)
        if self.abweichung():
            self.tick(12)                                   # fehlen Stuecke ohne Erklaerung, fragt der Bot erst nach 10 Durchlaeufen
        w.uhr(tag, 1032)                                    # nach 17:00 meldet der Bot, wenn der Plan nicht erledigt ist
        self.tick(2)
        if self.abweichung():
            self.tick(12)                                   # wie oben: Vielleicht hat er eine Order eben erst gebucht
        self.pruefe_tag(tag, vorher)
        self.mensch_gibt_frei()

    def pruefe_tag(self, tag, vorher):
        w, b = self.w, self.w.b
        kaeufe = [o for o in b.orders if o["wer"] == "bot" and o["quantity"] > 0 and o["filled"] > 0 and o["tag"] == tag]
        self.statistik["kaeufe"] += len(kaeufe)
        self.statistik["verkaeufe"] += sum(1 for o in b.orders if o["wer"] == "bot" and o["quantity"] < 0 and o["filled"] > 0 and o["tag"] == tag)
        if len(kaeufe) > 1:
            self.bruch("R1", f"{len(kaeufe)} Kaeufe am {tag}: {[(o['id'], o['quantity'], o['filled']) for o in kaeufe]}")
        for o in b.orders:
            if o["wer"] == "bot" and o["quantity"] > 0 and o["filled"] and not o.get("geprueft") and o.get("ausgefuehrt_am"):
                o["geprueft"] = True
                # Geht die Uhr des PCs Minuten vor, handelt er mit dem Kurs vom Vortag. Dann darf es etwas weiter daneben liegen.
                mehr = 0.03 if self.pr.get("uhr") else 0.01
                if o["ausgefuehrt_am"].date() == o["tag"] and o["anteil_danach"] > o["einsatz"] + mehr and not self.pr.get("mensch"):
                    self.bruch("R5", f"Anteil nach dem Kauf {o['id']}: {o['anteil_danach']:.1%}, Einsatz {o['einsatz']:.0%}")
        self.pruefe_bestand()
        self.pruefe_stillstand(tag)
        if self.profil == "sauber":
            self.pruefe_regeltext(tag, vorher)

    def unterwegs(self):
        """Ist noch eine Order beim Broker offen oder beim Bot nicht gebucht?"""
        z = self.w.zustand
        return bool(z.get("absicht") or z.get("notverkauf") or self.w.b.offen())

    def ungebucht(self):
        """Stuecke aus Orders des Bots, die ausgefuehrt sind, aber noch nicht im Journal stehen: Kauf plus, Verkauf minus."""
        z, summe = self.w.zustand, 0.0
        for a in (z.get("absicht"), *(z.get("notverkauf") or [])):
            if not a:
                continue
            kauf = a["art"] == "KAUF"                       # ging die Antwort verloren, hat die Absicht keine Nummer. Dann zaehlt die Stueckzahl
            passt = [o for o in self.w.b.orders if o["wer"] == "bot" and (o["quantity"] > 0) == kauf
                     and (str(o["id"]) == str(a["order_id"]) if a.get("order_id") else abs(abs(o["quantity"]) - a["stueck"]) < 1e-9)]
            summe += (passt[-1]["filled"] if passt else 0.0) * (1 if kauf else -1)
        return summe

    def rest_erlaubt(self):
        """So viele Stueck duerfen ohne Meldung liegen bleiben: unter 1 Euro, oder weniger, als sich mit den erlaubten Nachkommastellen verkaufen laesst.
        grob: Ein Rest von vor einem Aktiensplit hat danach mehr Stueck bei gleichem Wert."""
        return max(self.rest_eur / self.w.b.kurs, 10.0 ** -self.w.b.stellen * self.grob)

    def kill_darf_schweigen(self):
        """Liegen nach dem Kill-Switch noch Stuecke des Bots da, muss er etwas dazu sagen. Ausnahme nur in nachbau_zurueck.py."""
        return False

    def abweichung(self):
        """Stuecke des Bots beim Broker minus Stuecke im Journal, 0 im Rahmen der Buchungsgenauigkeit. Weniger als 0,00001 Stueck laesst
        sich nicht handeln, so ein Rest bleibt liegen. Hat der Bot alles verkauft, auch einer unter 1 Euro oder hinter der letzten erlaubten
        Nachkommastelle: Den nimmt der Broker nicht an. Er liegt dann auch nach dem naechsten Kauf noch da.
        Fehlt weniger als 1 Euro, traegt der Bot es ohne Rueckfrage aus. War es ein Stueck des Menschen, besitzt der Bot danach so viel mehr,
        als im Journal steht. Handelt ein Mensch oft winzige Mengen, summiert sich das auf ein paar Euro."""
        diff = self.w.b.bot - self.w.journal
        rest = self.rest_erlaubt()
        if not self.w.journal:
            self.liegt = diff if 0 < diff <= rest else 0.0
        spielraum = max(1e-5, 0.002 * max(self.w.journal, 0), rest if self.rest_eur > 1 or not self.w.journal else 0.0)
        # der Kurs beim Austragen war evtl. etwas anders. Nicht self.pr fragen: Das ist im Ausklang leer, der Rest von vorher liegt dann noch da
        ohne_frage = 1.05 / self.w.b.kurs if PROFILE[self.profil].get("mensch") else 0.0
        # bis 0,2 % duldet der Bot, ohne zu fragen. Verkauft er danach einen Teil, ist derselbe Rest im Verhaeltnis groesser
        geduldet = 0.002 * self.hoechst if self.klein and self.w.journal else 0.0
        return diff if not -max(spielraum, geduldet) <= diff <= max(spielraum, self.liegt + 1e-5, ohne_frage) else 0.0

    def nachgekauft_umbuchen(self, diff):
        """Ein Mensch hat Stuecke des Bots verkauft und danach gekauft. Der Bot traegt den Verkauf aus und haelt die neuen fuer die des
        Menschen. Auch das ist richtig, Stuecke haben keinen Namen. diff: so viele Stuecke des Bots kennt das Journal nicht."""
        b = self.w.b
        if 0 < diff <= b.aufgefuellt + 1e-6:
            b.bot, b.mensch = round(b.bot - diff, 9), round(b.mensch + diff, 9)
            b.aufgefuellt = max(b.aufgefuellt - diff, 0.0)
            return True
        return False

    def pruefe_bestand(self):
        """R4 und R9: Journal gegen wahren Bestand des Bots."""
        w, b = self.w, self.w.b
        if self.unterwegs() or w.e._stop_event.is_set() or w.s["strategy_mode"] != "etf":
            self.statistik["tage mit offener Order/anderem Modus"] += 1
            if self.abweichung() and self.unbekannt_seit is None:      # gemeldet hat er es vielleicht schon heute, geprueft wird es spaeter
                self.unbekannt_seit = Rechner.wahr() - 17 * 3600
            return
        diff = self.abweichung()
        if self.nachgekauft_umbuchen(diff):
            diff = 0.0
        if diff > 0 and diff <= self.genannt * 1.0001 and not any(o["wer"] == "bot" and o["quantity"] > 0 and o["id"] > self.genannt_nr for o in b.orders):
            # Der Kill-Switch hat sie genannt, und der Bot hat seitdem nichts gekauft. Jetzt sind es die des Menschen
            b.bot, b.mensch, self.genannt, diff = round(b.bot - diff, 9), round(b.mensch + diff, 9), 0.0, 0.0
            self.statistik["kill: genannte Stuecke waren die des Bots"] += 1
        if not w.journal:
            b.aufgefuellt = 0.0                             # bis dahin kann der Bot den alten Verkauf noch bemerken
        if diff:
            if self.unbekannt_seit is None:
                self.unbekannt_seit = Rechner.wahr() - 17 * 3600            # seit Mitternacht
            gemeldet = any(x in f"{t} {text}" for s, t, text in w.meldungen if s >= self.unbekannt_seit
                           for x in ("unbekannte Stücke", "unklar", "ungeklärt", "unlesbar", "Hand"))
            if not gemeldet:
                self.bruch("R9", f"Bot besitzt {b.bot:g}, Journal {w.journal:g}, Mensch {b.mensch:g}, keine Meldung dazu")
            elif diff > 0:
                self.statistik["Bot besitzt mehr als im Journal, gemeldet"] += 1
                if self.split_unklar:
                    self.statistik["split nicht erkannt, gefragt"] += 1
                elif "mehr" not in self.schon_gewarnt:
                    self.schon_gewarnt.add("mehr")
                    self.bruch("R4", f"vergessene Stuecke: Bot besitzt {b.bot:g}, Journal {w.journal:g}, Mensch {b.mensch:g} (gemeldet)")
            else:
                self.statistik["Journal zeigt mehr als da ist, gemeldet"] += 1
        else:
            self.unbekannt_seit, self.split_unklar = None, False

    def pruefe_stillstand(self, tag):
        """R11: Der Bot will handeln, tut es tagelang nicht und sagt nichts."""
        w, b = self.w, self.w.b
        soll = w.m.soll(tag, w.einsatz, w.s["etf_taktik"] == "h1_bremse")
        kapital = b.bar + b.bot * b.kurs
        abstand = abs(soll - b.bot * b.kurs / kapital)
        # Kaeufe ruhen, und das wurde gemeldet, als es begann (Not-Aus, Kaufsperre), oder die Uhr des PCs geht grob falsch: Dann liegen
        # die wenigen Durchlaeufe dieses Tests nicht im Handelsfenster des Bots.
        ruht = (soll * kapital > b.bot * b.kurs and (w.sperre.exists() or state_file.lesen(w.ordner / "equity_guard.json")[1].get("halted"))
                or abs(Rechner.versatz) > 50)
        ruht = ruht or any(o["wer"] == "bot" and o["tag"] == tag and o["filled"] for o in b.orders)      # heute gehandelt: kein Stillstand
        if ruht or w.s["strategy_mode"] != "etf" or w.e._stop_event.is_set() or w.e._pause_event.is_set() or abstand * kapital < 5 \
                or abstand < 0.10 * w.einsatz + 0.012:
            self.daneben, self.daneben_seit = 0, Rechner.wahr()
            return
        self.daneben += 1
        if self.daneben == 1:
            self.daneben_seit = Rechner.wahr() - 12 * 3600
        elif self.daneben >= 3 and not any(s >= self.daneben_seit for s, t, _ in w.meldungen if "Kauf SX" not in t and "Verkauf SX" not in t):
            self.bruch("R11", f"seit {self.daneben} Tagen Soll {soll:.1%}, Ist {b.bot * b.kurs / kapital:.1%}, keine Meldung. Zustand {w.zustand.get('tag')}, "
                              f"Schritte {w.zustand.get('schritte')}, erledigt {w.zustand.get('erledigt')}")

    def pruefe_regeltext(self, tag, vorher):
        """R7: Was haette der Regeltext heute getan? Gerechnet mit dem Kurs, den der Bot gesehen hat (Zeit der Order)."""
        w, b = self.w, self.w.b
        heute = [o for o in b.orders if o["tag"] == tag]
        bot, bar = vorher
        soll = w.m.soll(tag, w.einsatz, w.s["etf_taktik"] == "h1_bremse")
        schwelle = 0.10 * w.einsatz
        if berlin().hour * 60 + berlin().minute < 555:
            return
        kurse = [w.m.etf(datetime(tag.year, tag.month, tag.day, 9, 15, tzinfo=BERLIN) + timedelta(minutes=i)) for i in range(0, 466, 5)]
        ist = [bot * k / (bar + bot * k) for k in kurse]
        muss = all(abs(soll - i) > schwelle + 1e-9 for i in ist) or (soll == 0 and bot > 0)
        darf = any(abs(soll - i) > schwelle - 1e-9 for i in ist) or (soll == 0 and bot > 0)
        gross = abs(soll - ist[0]) * (bar + bot * kurse[0]) > 5
        zuletzt = w.m.zu[bisect.bisect_left(w.m.x, tag) - 1]
        muss = muss and all(abs(k / zuletzt - 1) < 0.065 for k in kurse)      # nach so einem Sprung wartet er mit Absicht, siehe ausklang
        if heute and not darf:
            self.bruch("R7", f"gehandelt, obwohl Soll {soll:.2%} und Ist {min(ist):.2%} bis {max(ist):.2%} naeher als {schwelle:.0%} beieinander liegen")
        if not heute and muss and gross and not state_file.lesen(w.ordner / "equity_guard.json")[1].get("halted") and not w.e.risk_manager.daily_limit_hit:
            self.bruch("R7", f"nicht gehandelt, Soll {soll:.2%}, Ist {ist[0]:.2%}, Schwelle {schwelle:.0%}, Zustand {w.zustand}")
        if len(heute) > 1:
            self.bruch("R7", f"{len(heute)} Orders an einem Tag ohne Stoerung")
        for o in heute:
            k = w.m.etf(datetime.fromtimestamp(o["wahr"], BERLIN))
            kapital = bar + bot * k
            genau = (soll * kapital - bot * k) / k
            if genau > 0:
                genau = min(genau, bar * 0.99 / k)
            if soll == 0:
                genau = -bot
            self.statistik["orders nach Regeltext geprueft"] += 1
            spiel = (0.002 + 0.01 / k) * abs(genau)      # 0,2 %: Kurs zwischen Rechnen und Senden. Ein Cent: gerundeter Kurs, zaehlt nach einem Split
            if abs(o["quantity"] - genau) > 1.1e-5 + spiel:
                self.bruch("R7", f"Order {o['quantity']:g}, nach Regeltext {genau:g} (Soll {soll:.2%}, Kapital {kapital:.2f}, Kurs {k})")
            if o["quantity"] > genau + 1e-5 + spiel:
                self.bruch("R7", "aufgerundet")

    def ausklang(self, tag):
        """R8: Stoerungen aus, der Mensch raeumt auf, ein paar Tage normaler Betrieb. Dann muss alles stimmen."""
        w, b = self.w, self.w.b
        b.p, w.y.p, b.verzug, self.pr = {}, {}, {"pos": 0, "bar": 0, "hist": 0}, {}
        w.y.weg, w.m.tages_faktor = lambda symbol, tf: False, None
        w.s["strategy_mode"] = "etf"
        if self.fahrplan:
            w.s.update(etf_einsatz_pct=50.0, etf_taktik="h1_bremse")
            w.m.halten, w.y.notenbank_arten = False, {"gut": 1}
        Rechner.verstellen(-Rechner.versatz)
        w.e._stop_event.clear(); w.e._pause_event.clear()
        for i in range(20):
            w.uhr(tag, 560)
            if i:
                self.mensch_gibt_frei(sofort=True)
            self.tick(20)
            letzter, tag = tag, naechster_handelstag(tag)
            # Kennt der Bot den Kurs nur von Yahoo, kauft er nach einem Sprung von ueber 7 % mit Absicht erst am naechsten Tag
            # (MAX_KURSSPRUNG_YAHOO). An so einem Tag wird deshalb nicht geurteilt (Saat 1152326: Nasdaq +13 %, ETF +7,7 %).
            j = bisect.bisect_left(w.m.x, letzter)
            if i >= 5 and abs(w.m.auf[j] / w.m.zu[j - 1] - 1) < 0.065:
                break
        # erst am letzten Tag gefragt, oder der Not-Aus kam erst da: Auch darauf antwortet er noch
        if w.sperre.exists() or state_file.lesen(w.ordner / "equity_guard.json")[1].get("halted"):
            self.mensch_gibt_frei(sofort=True)
            self.tick(20)
        self.pruefe_bestand()
        if self.verstoesse:
            return
        if self.abweichung():
            self.bruch("R8", f"nach 6 ruhigen Tagen: Bot besitzt {b.bot:g}, Journal {w.journal:g}, Zustand {w.zustand}")
        soll = w.m.soll(letzter, w.einsatz, w.s["etf_taktik"] == "h1_bremse")
        kapital = b.bar + b.bot * b.kurs
        ist = b.bot * b.kurs / kapital
        if abs(soll - ist) > 0.10 * w.einsatz + 0.012 and abs(soll - ist) * kapital > 5 and not w.e.risk_manager.daily_limit_hit:
            self.bruch("R8", f"nach 6 ruhigen Tagen: Soll {soll:.1%}, Ist {ist:.1%}, Zustand {w.zustand}, Sperre {w.sperre.exists()}")


def ein_lauf(auftrag):
    """(Saat, Profil, Verstoesse, Statistik, Fehler im Durchlauf, Ablauf). Der Ablauf kommt nur bei einem Verstoss mit."""
    saat, profil, tage = auftrag
    nb.logging.disable(nb.logging.CRITICAL)
    l = None
    try:
        l = Lauf(saat, profil, tage)
        v = l.laufe()
        return saat, profil, v, dict(l.statistik), dict(l.w.fehler), l.w.b.protokoll if v else []
    except BaseException as exc:
        if l:
            l.aushaken()
        return saat, profil, [f"PRUEFSTAND: {''.join(traceback.format_exception(exc)[-4:])}"], {}, {}, l.w.b.protokoll if l else []


def leise():
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x40)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profil", default="", help="eins oder mehrere, mit Komma: " + ", ".join(PROFILE))
    ap.add_argument("--fahrplan", action="store_true", help="dazu jeden Abend ein anderer Einsatz, zwei Wochen „Halten“ und die zweite Kursquelle")
    ap.add_argument("--laeufe", type=int, default=200)
    ap.add_argument("--ab", type=int, default=0)
    ap.add_argument("--tage", type=int, default=40)
    ap.add_argument("--prozesse", type=int, default=4)
    ap.add_argument("--saat", type=int)
    ap.add_argument("--laut", action="store_true")
    ap.add_argument("--zeigen", type=int, default=5, help="so viele Verstoesse je Profil ausgeben")
    a = ap.parse_args()
    leise()
    profile = [p + "+fahrplan" * a.fahrplan for p in (a.profil.split(",") if a.profil else PROFILE)]
    if a.saat is not None:
        l = Lauf(a.saat, profile[0], a.tage)
        v = l.laufe()
        if a.laut:
            print("\n".join(l.w.b.protokoll))
        print("\n".join(v) or "keine Verstoesse", dict(l.statistik), dict(l.w.fehler), sep="\n")
        sys.exit(bool(v))
    import multiprocessing as mp
    schlecht = 0
    with mp.Pool(a.prozesse, initializer=leise) as pool:
        for profil in profile:
            gesamt, fehlerarten, bruch = Counter(), Counter(), []
            for saat, _, v, st, f, ablauf in pool.imap_unordered(ein_lauf, [(s, profil, a.tage) for s in range(a.ab, a.ab + a.laeufe)]):
                gesamt.update(st); fehlerarten.update(f)
                if v:
                    bruch.append((saat, v, ablauf))
            schlecht += len(bruch)
            print(f"== {profil}: {a.laeufe} Laeufe zu {a.tage} Tagen, {len(bruch)} mit Verstoss | {dict(gesamt)} | Fehler im Durchlauf {dict(fehlerarten)}", flush=True)
            for saat, v, ablauf in sorted(bruch)[:a.zeigen]:
                print(f"   Saat {saat}: {v[0][:600]}", flush=True)
                if a.laut:
                    print(f"---- Ablauf {profil} {saat}", *ablauf, f"---- Ende {profil} {saat}", sep="\n", flush=True)
    sys.exit(bool(schlecht))
