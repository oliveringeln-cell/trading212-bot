"""Störungen, durch die der ETF-Modus einen Verkauf einen Tag zu spät machte oder etwas nicht sagte (E10, E11, E12, E15 und E16 aus
gemeinsam/wissen/replay.md, dazu die Abfragen bei Yahoo). Der Bot läuft im Prüfstand nachbau_etf.py mit künstlichen Kursen. Kein Netzwerk,
kein Konto, kein Schlüssel.
Start:  python tests/test_spaete_verkaeufe.py   (aus dem Projektordner)"""
import json
import logging
import random
import sqlite3
import sys
from contextlib import contextmanager
from datetime import date, datetime, timedelta

import nachbau_etf as n              # zuerst: lädt die Abschirmung, stellt Uhr, Broker und Kurse nach
import httpx
import pandas as pd

GESTERN, HEUTE, MORGEN = date(2027, 1, 12), date(2027, 1, 13), date(2027, 1, 14)      # Dienstag bis Donnerstag, alle Börsen haben offen


# ================================================================ Hilfen
class Yahoo(n.Yahoo):
    """Wie im Prüfstand, dazu die Notenbank mit den richtigen Schlusskursen und einstellbare 5-Minuten-Kerzen."""
    kerzen = None                    # Funktion (jetzt) -> [(Zeit, Kurs), …] statt der einen Kerze, die der Prüfstand zeigt

    def __call__(self, symbol, timeframe, periode=None, timeout_seconds=20):
        if symbol.startswith("fred:"):
            paare = [(t, k) for t, k in zip(self.m.us, self.m.ndx) if t < n.berlin().astimezone(n.NEW_YORK).date()][-503:]
            return self._rahmen([pd.Timestamp(t) for t, _ in paare], [k for _, k in paare])
        if timeframe == "5m" and self.kerzen and not self.weg(symbol, timeframe):
            self.abrufe += 1
            n.Uhr.vor(1.2)
            zeiten, kurse = zip(*self.kerzen(n.berlin()))
            return self._rahmen([pd.Timestamp(t) for t in zeiten], list(kurse))
        return super().__call__(symbol, timeframe, periode, timeout_seconds)


def welt(vorher, soll, **einstellungen):
    """Gestern hat der Bot auf `vorher` % des Kapitals gekauft, heute soll er auf `soll` %. Es ist 9:15 Uhr. Not-Aus und Tagesverlust-Grenze sind
    aus dem Weg: Sie halten nach einem Kurssturz nur Käufe auf, und hier geht es darum, was der ETF-Modus selbst tut."""
    w = n.Welt(saat=1, start=GESTERN, tage=30, etf_taktik="halten_nasdaq", etf_einsatz_pct=vorher,
               **{"equity_kill_pct": 99.0, "daily_drawdown_limit_pct": 99.0, **einstellungen})
    w.m.halten = True
    w.y = n.be.fetch_candles = Yahoo(w.m, random.Random(1))
    if vorher:
        bis(w, "09:18", GESTERN)
        assert nahe(w, vorher) and w.journal == w.b.bot and w.zustand["erledigt"]
    w.meldungen.clear(); w.b.posts.clear()
    w.s["etf_einsatz_pct"] = soll
    w.uhr(HEUTE, 555)
    return w


def minute(uhrzeit):
    return int(uhrzeit[:2]) * 60 + int(uhrzeit[3:])


def bis(w, uhrzeit, tag=HEUTE, pause=60.0):
    """Der Bot läuft bis zu dieser Uhrzeit weiter. Steht die Uhr noch am Abend davor, geht es um 9:15 Uhr los."""
    w.uhr(tag, min(555, minute(uhrzeit)))
    ziel = datetime(tag.year, tag.month, tag.day, tzinfo=n.BERLIN) + timedelta(minutes=minute(uhrzeit))
    while n.berlin() < ziel:
        w.tick(pause=pause)


def sprung(w, faktor, ab=HEUTE):
    """Ab der Eröffnung an diesem Tag kostet der ETF `faktor` mal so viel."""
    i = w.m.x.index(ab)
    for kurse in (w.m.auf, w.m.zu):
        kurse[i:] = [k * faktor for k in kurse[i:]]


def kurs_fehlt(w):
    """Ab jetzt zeigt Trading 212 die Position, aber keinen Kurs dazu."""
    w.b.get_antwort = lambda pfad: httpx.Response(200, json=[{"ticker": n.TK, "quantity": w.b.menge, "averagePrice": w.b.einstand}] if w.b.menge else []) \
        if pfad == "/equity/portfolio" else None
    w.neustart()


def anteil(w):
    return w.b.bot * w.b.kurs / (w.b.bar + w.b.bot * w.b.kurs)


def nahe(w, prozent):
    return abs(anteil(w) - prozent / 100) < 0.01


def stirbt(w, tut):
    """Das Programm endet genau in dem Moment, in dem `tut` eine Order senden will, und startet neu. Sie kam nie an."""
    def haken(wann, methode, pfad):
        if methode == "POST":
            w.b.haken = lambda *a: None
            raise n.Absturz()
    w.b.haken = haken
    try:
        tut()
    except n.Absturz:
        pass
    assert not w.b.posts
    w.neustart()


def orders(w, art="VERKAUF"):
    """Wann ging so eine Order raus? Auch, wenn sie nie ankam."""
    return [n.berlin(zeit) for zeit, menge, _ in w.b.posts if (menge < 0) == (art == "VERKAUF")]


def titel(w, seit="00:00", tag=HEUTE):
    ab = datetime(tag.year, tag.month, tag.day, tzinfo=n.BERLIN).timestamp() + 60 * minute(seit)
    return [t.split(": ", 1)[1].replace("ETF-Modus: ", "") for zeit, t, _ in w.meldungen if zeit >= ab]


def text(w, teil):
    """Der Text der einen Meldung, in deren Titel `teil` steht."""
    [x] = [x for _, t, x in w.meldungen if teil in t]
    return x


def sauber(w):
    """Journal und Depot passen zusammen, niemand hat etwas verloren, kein Programmfehler."""
    assert w.journal == w.b.bot and not w.programmfehler, (w.journal, w.b.bot, w.programmfehler)


class Schleife:
    """Steht an der Stelle des Stopp-Ereignisses: Die echte Schleife des Bots (_run_loop) läuft damit bis zu dieser Uhrzeit."""

    def __init__(self, w, uhrzeit, tag=HEUTE):
        self.bis, self.runden = datetime(tag.year, tag.month, tag.day, tzinfo=n.BERLIN) + timedelta(minutes=minute(uhrzeit)), 0
        echt, w.e._stop_event = w.e._stop_event, self
        w.e._run_loop()
        w.e._stop_event = echt

    def is_set(self):
        return n.berlin() >= self.bis

    def wait(self, sekunden):
        self.runden += 1
        n.Uhr.vor(sekunden)


@contextmanager
def ersetzt(objekt, name, neu):
    echt = getattr(objekt, name)
    setattr(objekt, name, neu)
    try:
        yield
    finally:
        setattr(objekt, name, echt)


# ================================================================ E16: das Programm war aus
def aus(w, von, an, tag=HEUTE):
    """Der Strom ist weg, von dieser bis zu jener Uhrzeit. Danach läuft der Bot bis 19 Uhr."""
    bis(w, von, tag)
    w.uhr(tag, minute(an)); w.neustart()
    bis(w, "19:00", tag)


# ================================================================ Yahoo ganz weg, nichts im Depot
def test_15_yahoo_ganz_weg():
    """Der Bot hält nichts und will kaufen. Die Schlusskurse kommen von der Notenbank, den Kurs des ETF hat nur Yahoo, und Yahoo ist weg. Gefragt
    wird alle zehn Minuten, nicht jede Minute. Ist Yahoo wieder da, wird bald gekauft."""
    w = welt(0, 50); w.y.weg = lambda symbol, tf: True; w.y.abrufe = 0
    bis(w, "17:04")
    assert not w.b.posts and 40 <= w.y.abrufe <= 50, (w.b.posts, w.y.abrufe)
    assert titel(w) == ["heute nicht gehandelt"] and "Konnte Kursdaten" in text(w, "nicht gehandelt"), w.meldungen
    w = welt(0, 50); w.y.weg = lambda symbol, tf: True
    bis(w, "10:00"); w.y.weg = lambda symbol, tf: False
    bis(w, "10:12")
    assert nahe(w, 50) and len(w.b.posts) == 1, (anteil(w), w.b.posts)
    sauber(w)
    # Um 9:15 Uhr gibt es von heute manchmal noch keine Kerze. Darauf wartet er nicht zehn Minuten
    w = welt(0, 50); w.y.kerzen = lambda jetzt: [(jetzt - timedelta(minutes=15 if jetzt.minute >= 18 else 900), w.b.kurs)]
    bis(w, "09:20")
    assert nahe(w, 50) and len(w.b.posts) == 1, (anteil(w), w.b.posts)
    # Hält er etwas, kommt der Kurs von Trading 212, und alles läuft ohne Yahoo
    for soll in (20, 80):
        w = welt(50, soll); w.y.weg = lambda symbol, tf: True
        bis(w, "09:18")
        assert nahe(w, soll), (soll, anteil(w), w.meldungen)
    print("OK 15: fällt Yahoo ganz aus, fragt der Bot alle zehn Minuten statt jede Minute")


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    namen = [k for k in list(globals()) if k.startswith("test_") and (len(sys.argv) == 1 or k[5:7] in sys.argv[1:])]
    for name in namen:
        globals()[name]()
    print(f"\nALLE {len(namen)} TESTS ZU SPÄTEN VERKÄUFEN BESTANDEN")
    sys.exit(0)
