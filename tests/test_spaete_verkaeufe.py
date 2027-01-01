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


# ================================================================ E10: Kurssprung
def test_01_ziel_null_braucht_keinen_kurs():
    """Alles soll raus, und der Kurs liegt weit neben dem letzten Schluss bei Yahoo. Zu welchem Kurs verkauft wird, bestimmt ohnehin die Börse."""
    for name, stoerung in (("Absturz über Nacht", lambda w: sprung(w, 0.75)), ("Sprung nach oben", lambda w: sprung(w, 1.3)), ("zehnfach", lambda w: sprung(w, 10)),
                           ("Yahoos Schluss ist falsch", lambda w: w.m.zu.__setitem__(w.m.x.index(GESTERN), 1.0)), ("Yahoo ist weg", lambda w: setattr(w.y, "weg", lambda s, t: s == n.ETF)),
                           ("kein Kurs von Trading 212", kurs_fehlt), ("nichts davon", lambda w: None)):
        w = welt(50, 0); stoerung(w)
        bis(w, "09:18")
        assert w.b.bot == 0 and len(orders(w)) == 1 and w.zustand["erledigt"], (name, w.b.bot, w.meldungen)
        assert titel(w) == [f"Verkauf {n.TK}"], (name, w.meldungen)
        sauber(w)
    print("OK 01: Ziel 0 -> alles wird verkauft, egal wie weit der Kurs neben dem letzten Schluss liegt")


def test_02_teilverkauf_nach_einem_sprung():
    """Nur ein Teil soll raus. Dann bestimmt der Kurs die Stückzahl. Trading 212 und der frische 5-Minuten-Kurs von Yahoo sind sich einig, also stimmt er."""
    for name, stoerung in (("minus 20 %", lambda w: sprung(w, 0.8)), ("plus 25 %", lambda w: sprung(w, 1.25)),
                           ("Yahoos Schluss ist falsch", lambda w: w.m.zu.__setitem__(w.m.x.index(GESTERN), w.m.zu[w.m.x.index(GESTERN)] * 10))):
        w = welt(50, 20); stoerung(w)
        bis(w, "09:18")
        assert nahe(w, 20) and len(orders(w)) == 1 and w.zustand["erledigt"], (name, anteil(w), w.meldungen)
        assert titel(w) == [f"Verkauf {n.TK}"], (name, w.meldungen)
        sauber(w)
    # Über Nacht werden aus jedem Stück zehn. Yahoo hat es in den Schlusskursen noch nicht umgerechnet
    for soll in (20, 0):
        w = welt(50, soll)
        w.uhr(HEUTE, 555); w.b.split(10); w.m.tages_faktor = 1.0
        bis(w, "09:20")
        assert nahe(w, soll) and len(orders(w)) == 1, (anteil(w), w.meldungen)
        sauber(w)
    print("OK 02: nach einem Sprung verkauft er auch einen Teil, wenn Trading 212 und der 5-Minuten-Kurs von Yahoo zusammenpassen")


def test_03_ohne_bestaetigung_kein_teilverkauf():
    """Passt der 5-Minuten-Kurs nicht, ist er zu alt oder fehlt er, bleibt es wie bisher: kein Handel, um 17 Uhr der Grund. Sobald er passt, geht
    der Verkauf raus, spätestens zehn Minuten danach."""
    def kerzen(*paare):              # (so viele Minuten alt, Faktor zum Kurs bei Trading 212)
        return lambda w: lambda jetzt: [(jetzt - timedelta(minutes=alt), w.b.kurs * faktor) for alt, faktor in paare]
    frisch = [(35, 1.0), (30, 1.0), (25, 1.0), (20, 1.0)]
    for name, wie, verkauft in (
            ("noch der alte Kurs", kerzen((15, 1.25)), False), ("5,5 % daneben", kerzen((15, 1.055)), False), ("5,5 % darunter", kerzen((15, 0.945)), False),
            ("4,5 % daneben", kerzen((15, 1.045)), True), ("46 Minuten alt", kerzen((46, 1.0)), False), ("44 Minuten alt", kerzen((44, 1.0)), True),
            ("nur die letzte Kerze passt", kerzen(*[(alt, 1.25) for alt, _ in frisch], (15, 1.0)), False), ("alle passen", kerzen(*frisch, (15, 1.0)), True),
            ("keine Zahl", kerzen((15, float("nan"))), False)):
        w = welt(50, 20); sprung(w, 0.8); w.y.kerzen = wie(w)
        bis(w, "09:20"); w.uhr(HEUTE, 1015); w.tick(8)
        assert len(orders(w)) == verkauft and nahe(w, 20) == verkauft, (name, orders(w), anteil(w))
        if verkauft:
            assert titel(w) == [f"Verkauf {n.TK}"], (name, w.meldungen)
        else:
            assert titel(w) == ["heute nicht gehandelt"] and "unplausibel" in text(w, "nicht gehandelt"), (name, w.meldungen)
        sauber(w)
    w = welt(50, 20); sprung(w, 0.8); kurs_fehlt(w)      # Yahoo allein reicht nach einem Sprung nicht
    bis(w, "09:45"); w.uhr(HEUTE, 1015); w.tick(8)
    assert not orders(w) and "unplausibel" in text(w, "nicht gehandelt"), (orders(w), w.meldungen)
    w = welt(50, 20); sprung(w, 0.8); w.y.weg = lambda symbol, tf: tf == "5m"
    bis(w, "12:00")
    assert not orders(w) and w.y.abrufe < 60, ("gefragt wird nicht jede Minute", w.y.abrufe)
    w.y.weg = lambda symbol, tf: False
    bis(w, "12:11")
    assert nahe(w, 20) and len(orders(w)) == 1 and titel(w) == [f"Verkauf {n.TK}"], (orders(w), w.meldungen)
    sauber(w)
    print("OK 03: ohne einen frischen, passenden 5-Minuten-Kurs kein Teilverkauf. Kommt er später, geht der Verkauf dann raus")


def test_04_kein_kauf_nach_einem_sprung():
    """Für Käufe bleibt alles, wie es war, auch wenn beide Kurse zusammenpassen: kein Kauf bei mehr als 15 % Abstand, um 17 Uhr der Grund. Dasselbe,
    wenn nach dem Sprung gar nichts zu tun ist (50 auf 50 %, die Abweichung bleibt unter der Schwelle)."""
    for vorher, soll, faktor in ((20, 50, 0.8), (20, 50, 1.25), (20, 20, 0.84), (50, 50, 1.16), (50, 50, 0.84)):
        w = welt(vorher, soll); sprung(w, faktor)
        bis(w, "09:45"); w.uhr(HEUTE, 1015); w.tick(8)
        assert not w.b.posts and w.zustand["schritte"] is None, (vorher, soll, faktor, w.b.posts, w.zustand)
        assert titel(w) == ["heute nicht gehandelt"] and "unplausibel" in text(w, "nicht gehandelt"), (vorher, soll, faktor, w.meldungen)
    w = welt(20, 50); sprung(w, 0.8)
    bis(w, "10:00"); sprung(w, 1 / 0.8)                  # der Spuk ist vorbei: gekauft wird gleich
    bis(w, "10:02")
    assert nahe(w, 50) and len(orders(w, "KAUF")) == 1 and not orders(w)
    # Der Kauf steht schon im Plan und wurde einmal abgelehnt. Dann springt der Kurs
    w = welt(20, 50); w.b.antwort = ["post_abgelehnt"]; w.tick()
    assert w.zustand["schritte"][0]["art"] == "KAUF" and len(w.b.posts) == 1
    sprung(w, 0.8); w.tick(5)
    assert len(w.b.posts) == 1 and not w.programmfehler, w.b.posts
    bis(w, "09:18", MORGEN)
    assert nahe(w, 50) and len(w.b.posts) == 2, "am nächsten Tag geht es weiter"
    sauber(w)
    print("OK 04: nach einem Sprung wird nicht gekauft, auch nicht, wenn beide Kurse zusammenpassen")


# ================================================================ E15: dreimal abgelehnt
def test_08_verkauf_dreimal_abgelehnt():
    """Nach drei Ablehnungen versucht er einen Verkauf weiter, einmal in der Stunde, bis das Handelsfenster zu ist."""
    for name, art in (("sofort abgelehnt", "post_abgelehnt"), ("angenommen und verworfen", "verworfen")):
        w = welt(50, 20); w.b.p = {art: 1.0}
        bis(w, "17:04")
        zeiten = orders(w)
        abstaende = [(b - a).total_seconds() for a, b in zip(zeiten, zeiten[1:])]
        assert len(zeiten) == 10 and max(abstaende[:2]) < 600 and all(3600 <= x < 4300 for x in abstaende[2:]), (name, zeiten)
        assert titel(w) == [f"VERKAUF {n.TK} klappt nicht", "heute nicht gehandelt"], (name, w.meldungen)
        assert "einmal in der Stunde" in text(w, "klappt nicht") and "Schluss" not in text(w, "klappt nicht"), w.meldungen
        assert f"VERKAUF {n.TK}: Trading 212 " in text(w, "nicht gehandelt"), w.meldungen
        w.b.p = {}
        bis(w, "09:18", MORGEN)
        assert nahe(w, 20) and len(orders(w)) == 11, (name, orders(w))
        sauber(w)
    # Mittags nimmt Trading 212 wieder an
    w = welt(50, 0); w.b.p = {"post_abgelehnt": 1.0}
    bis(w, "12:00"); w.b.p = {}
    bis(w, "13:10")
    assert w.b.bot == 0 and len(orders(w)) == 3 + 3 and w.zustand["erledigt"], orders(w)
    bis(w, "17:04", pause=300)
    assert titel(w) == [f"VERKAUF {n.TK} klappt nicht", f"Verkauf {n.TK}"], w.meldungen
    sauber(w)
    # Jedes Mal wird nur die Hälfte ausgeführt: Er verkauft nie zu viel und kommt Stück für Stück ans Ziel
    w = welt(50, 20); w.b.naechste = [[(1, 0.5, None), (20, 0, "CANCELLED")]] * 4
    bis(w, "11:40")
    assert nahe(w, 20) and anteil(w) > 0.195 and len(orders(w)) == 4 + 1, (orders(w), anteil(w))
    sauber(w)
    print("OK 08: dreimal abgelehnt -> ein Verkauf wird bis zum Ende des Handelsfensters stündlich weiter versucht")


def test_09_kauf_dreimal_abgelehnt():
    """Bei Käufen bleibt es bei drei Versuchen am Tag."""
    w = welt(20, 50); w.b.p = {"post_abgelehnt": 1.0}
    bis(w, "17:04")
    assert len(w.b.posts) == 3 and titel(w) == [f"KAUF {n.TK} klappt nicht"] and "Für heute ist Schluss" in text(w, "klappt nicht"), (w.b.posts, w.meldungen)
    w.b.p = {}
    bis(w, "09:18", MORGEN)
    assert nahe(w, 50) and len(w.b.posts) == 4
    print("OK 09: dreimal abgelehnt -> ein Kauf wird erst morgen wieder versucht")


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
