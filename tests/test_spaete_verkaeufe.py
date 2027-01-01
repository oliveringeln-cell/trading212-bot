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


# ================================================================ E11: Serverfehler beim Verkauf
def test_05_verkauf_ohne_antwort():
    """Trading 212 antwortet auf den Verkauf mit einem Serverfehler, und er kam nie an. Zwei Stunden lang ist nichts von ihm zu sehen, also geht er noch
    einmal raus. Dasselbe, wenn das Programm genau beim Senden endete."""
    for soll in (20, 0):
        w = welt(50, soll); w.b.antwort = ["post_504_weg"]
        bis(w, "09:30")
        assert titel(w) == [f"VERKAUF {n.TK} unklar"] and "zwei Stunden" in text(w, "unklar") and w.zustand["absicht"], w.meldungen
        bis(w, "11:14")
        assert len(orders(w)) == 1, orders(w)
        bis(w, "11:25")
        [erste, zweite] = orders(w)
        assert 7200 <= (zweite - erste).total_seconds() < 7200 + 300, orders(w)
        assert nahe(w, soll) and w.zustand["erledigt"] and titel(w)[1:] == [f"VERKAUF {n.TK} geklärt", f"Verkauf {n.TK}"], (anteil(w), w.meldungen)
        bis(w, "17:03", pause=300); bis(w, "10:00", MORGEN, 300)
        assert len(orders(w)) == 2 and len(w.meldungen) == 3, w.meldungen
        sauber(w)

    w = welt(50, 20); stirbt(w, w.tick)
    bis(w, "11:10")
    assert not orders(w) and "zwei Stunden" in text(w, "noch ungeklärt"), w.meldungen
    bis(w, "11:25")
    assert len(orders(w)) == 1 and nahe(w, 20), (orders(w), anteil(w))
    sauber(w)
    print("OK 05: Serverfehler beim Verkauf -> nach zwei Stunden ohne jede Spur geht er am selben Tag noch einmal raus")


def test_06_im_zweifel_erst_morgen():
    """Gibt es irgendein Zeichen, dass der erste Verkauf doch lief, oder könnte ein zweiter Stücke eines Menschen treffen, bleibt es dabei: Erst am
    nächsten Handelstag entscheidet der Bestand. Und nie geht mehr als ein zweiter raus."""
    def versteckt(w):                # ausgeführt, aber Depot und Historie zeigen es bis zum Abend nicht. Nur das Geld ist da
        w.b.antwort, w.b.verzug = ["post_504_da"], {"pos": 50000.0, "bar": 0.0, "hist": 50000.0}

    def mensch(w):                   # er hält denselben ETF und hat es eingetragen
        w.b.mensch_handelt(0.1)
        (w.ordner / "eigene_bestaende.json").write_text(json.dumps({n.TK: 0.1}), encoding="utf-8")
        w.b.antwort = ["post_504_weg"]

    def uebertrag(w):                # er bekommt Stücke von einer anderen Bank: mehr im Depot, aber keine Order und kein Geld
        w.b.antwort = ["post_504_weg"]
        n.Uhr.wecker.append((n.Uhr.mono + 3000, lambda: (setattr(w.b, "mensch", 0.1), w.b._stand())))

    def verschluckt(w):              # Trading 212 nennt eine Nummer, danach ist die Order nirgends mehr zu finden
        w.b.naechste = ["nie"]
        w.b.bei_post = lambda o: n.Uhr.wecker.append((n.Uhr.mono + 30, lambda: o.update(status="WEG")))

    def geld(betrag):
        def f(w):
            w.b.antwort = ["post_504_weg"]
            n.Uhr.wecker.append((n.Uhr.mono + 3000, lambda: w.b.einzahlen(betrag)))
        return f
    weg = lambda w: setattr(w.b, "antwort", ["post_504_weg"])
    for name, stoerung, ab, verkaeufe, danach in (
            ("ausgeführt, aber lange nicht zu sehen", versteckt, "09:15", 1, 1), ("ein Mensch hält denselben ETF", mensch, "09:15", 1, 2),
            ("ein Mensch überträgt Stücke", uebertrag, "09:15", 1, 2), ("angenommen und verschluckt", verschluckt, "09:15", 1, 2),
            ("Geld eingezahlt", geld(2.0), "09:15", 1, 2), ("Geld ausgezahlt", geld(-2.0), "09:15", 1, 2), ("ein paar Cent Zinsen", geld(0.4), "09:15", 2, 2),
            ("gesendet um 14:55", weg, "14:55", 2, 2), ("gesendet um 15:05, zu spät für heute", weg, "15:05", 1, 2)):
        w = welt(50, 20)
        w.uhr(HEUTE, minute(ab)); stoerung(w); w.tick()
        assert len(orders(w)) == 1, name
        bis(w, "17:40", pause=120)
        assert len(orders(w)) == verkaeufe and bool(w.zustand["absicht"]) == (verkaeufe == 1), (name, orders(w), w.meldungen)
        assert name[:10] != "angenommen" or "bis zum nächsten Handelstag" in text(w, "noch ungeklärt"), w.meldungen
        bis(w, "09:40", MORGEN)
        assert len(orders(w)) == danach and nahe(w, 20), (name, orders(w), anteil(w), w.meldungen)
        assert w.b.mensch == (0.1 if name.startswith("ein Mensch") else 0), (name, w.b.mensch)
        sauber(w)
    # Auch auf den zweiten kommt keine Antwort: Das sagt er noch einmal, und ein dritter geht heute nicht mehr raus
    w = welt(50, 20); w.b.antwort = ["post_504_weg", "post_504_weg"]
    bis(w, "17:40", pause=120)
    assert len(orders(w)) == 2 and titel(w) == [f"VERKAUF {n.TK} unklar", f"VERKAUF {n.TK} geklärt", f"VERKAUF {n.TK} unklar"], (orders(w), w.meldungen)
    bis(w, "09:18", MORGEN)
    assert len(orders(w)) == 3 and nahe(w, 20), (orders(w), anteil(w))
    sauber(w)
    # Vorher zweimal abgelehnt: Das aendert nichts. Nach dem dritten Fehlschlag gilt dann die Pause von einer Stunde
    w = welt(50, 20); w.b.antwort = ["post_abgelehnt", "post_abgelehnt", "post_504_weg", "post_504_weg"]
    bis(w, "17:40", pause=120)
    zeiten = orders(w)
    assert len(zeiten) == 4 and 3 * 3600 <= (zeiten[3] - zeiten[2]).total_seconds() < 3 * 3600 + 400, zeiten
    # Alles soll raus, der Verkauf kam nie an, und das Depot kommt stundenlang leer an. Das heißt nicht, dass er ausgeführt ist
    w = welt(50, 0); w.b.antwort = ["post_504_weg"]; w.tick()
    w.b.get_antwort = lambda pfad: httpx.Response(200, json=[]) if pfad == "/equity/portfolio" else None
    bis(w, "13:00")
    assert len(orders(w)) == 1 and w.zustand["absicht"] and w.journal == w.b.bot > 0, (orders(w), w.journal, w.meldungen)
    # Genau in der Minute, bevor der zweite rausginge, taucht der erste doch noch in der Historie auf. Depot und Geld zeigen ihn noch nicht
    w = welt(50, 20); w.b.antwort, w.b.verzug = ["post_504_da"], dict.fromkeys(("pos", "bar", "hist"), 30000.0)
    while n.berlin().hour < 13 and not w.zustand.get("neu_gesendet"):
        w.tick()
    w.b.verzug["hist"] = 0.0; w.tick(3); w.b.verzug = dict.fromkeys(("pos", "bar", "hist"), 0.0)
    bis(w, "17:04", pause=120)
    assert w.zustand["neu_gesendet"] and len(orders(w)) == 1 and nahe(w, 20), (orders(w), anteil(w), w.meldungen)
    sauber(w)
    # Ein Kauf geht am selben Tag nie noch einmal raus
    w = welt(20, 50); w.b.antwort = ["post_504_weg"]
    bis(w, "17:40", pause=120)
    assert len(w.b.posts) == 1 and "zwei Stunden" not in text(w, "unklar"), (w.b.posts, w.meldungen)
    # Die Zustandsdatei kennt das Bargeld von damals nicht
    w = welt(50, 20); w.b.antwort = ["post_504_weg"]; w.tick()
    w.e._etf_modus().st["absicht"]["bargeld"] = None
    bis(w, "17:40", pause=120)
    assert len(orders(w)) == 1 and not w.programmfehler, (orders(w), w.programmfehler)
    print("OK 06: bei jedem Zweifel wartet er wie bisher bis zum nächsten Handelstag, und höchstens einmal am Tag sendet er neu")


def test_07_nur_der_gewoehnliche_verkauf():
    """Die Ausnahme gilt nicht für Käufe und nicht für den Kill-Switch. Endet das Programm genau bei deren Order oder fehlt die Antwort, wartet der Bot
    wie bisher bis zum nächsten Handelstag und sagt es so."""
    for name, vorher, soll, tut in (("Kauf", 20, 50, lambda w: w.tick()), ("Kill-Switch", 50, 50, lambda w: w.e.kill())):
        for art in ("Absturz", "keine Antwort"):
            w = welt(vorher, soll)
            if art == "Absturz":
                stirbt(w, lambda: tut(w))
            else:
                w.b.antwort = ["post_504_weg"]; tut(w); w.neustart()
            gesendet = len(w.b.posts)
            bis(w, "17:40", pause=120)
            assert len(w.b.posts) == gesendet and (w.zustand["absicht"] or w.zustand["notverkauf"]), (name, art, w.b.posts, w.zustand)
            assert not any("zwei Stunden" in x for _, _, x in w.meldungen) and not any("geklärt" in x and "ungeklärt" not in x for x in titel(w)), (name, art, w.meldungen)
            if art == "Absturz":
                assert "bis zum nächsten Handelstag" in text(w, "noch ungeklärt"), (name, w.meldungen)
            assert not w.programmfehler, w.programmfehler
    print("OK 07: für Käufe und den Kill-Switch bleibt alles, wie es war")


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


# ================================================================ E12: volle Festplatte, gesperrtes Journal
def test_10_volle_platte():
    """Ohne Platz auf der Festplatte geht mit Absicht keine Order raus. Die Meldung dazu kommt einmal in der Stunde, und um 17 Uhr steht der Grund da."""
    def voll(*a, **k):
        raise OSError(28, "No space left on device")
    w = welt(50, 20)
    with ersetzt(n.state_file, "schreiben", voll):
        runden = Schleife(w, "17:05").runden
    fehler = [n.berlin(zeit) for zeit, t, _ in w.meldungen if t == "Trading212-Bot: Fehler"]
    assert runden > 400 and not w.b.posts, (runden, w.b.posts)
    assert len(fehler) == 8 and all((b - a).total_seconds() >= 3600 for a, b in zip(fehler, fehler[1:])), fehler
    assert "No space left on device" in text(w, "nicht gehandelt") and "unbekannt" not in text(w, "nicht gehandelt"), w.meldungen
    w.uhr(MORGEN, 555)
    Schleife(w, "09:20", MORGEN)
    assert nahe(w, 20) and titel(w, tag=MORGEN) == [f"Verkauf {n.TK}"], w.meldungen
    sauber(w)
    print("OK 10: volle Festplatte -> eine Meldung in der Stunde, um 17 Uhr der Grund, am nächsten Tag der Verkauf")


def test_11_gesperrtes_journal():
    """Ein anderes Programm hält journal.db fest, der Durchlauf endet schon vor dem ETF-Modus. Kommt zwischendurch ein anderer Fehler, sagt er auch den."""
    w, fehler = welt(50, 20), sqlite3.OperationalError("database is locked")

    def gesperrt():
        raise fehler
    with ersetzt(w.e.journal, "get_today_realized_pnl", gesperrt):
        Schleife(w, "10:00")
        fehler = ValueError("etwas anderes")
        Schleife(w, "10:10")
        fehler = sqlite3.OperationalError("database is locked")
        Schleife(w, "10:12")
        assert w.e.state.last_error == "Unerwarteter Fehler: database is locked", w.e.state.last_error
        assert [x for _, _, x in w.meldungen] == ["Unerwarteter Fehler: database is locked", "Unerwarteter Fehler: etwas anderes"], w.meldungen
        Schleife(w, "10:20")
        assert len(w.meldungen) == 3, w.meldungen
    Schleife(w, "10:25")
    assert nahe(w, 20) and not w.e.state.last_error and titel(w)[3:] == [f"Verkauf {n.TK}"], w.meldungen
    sauber(w)
    print("OK 11: gesperrtes Journal -> dieselbe Meldung höchstens einmal in der Stunde, eine andere sofort")


# ================================================================ E16: das Programm war aus
def aus(w, von, an, tag=HEUTE):
    """Der Strom ist weg, von dieser bis zu jener Uhrzeit. Danach läuft der Bot bis 19 Uhr."""
    bis(w, von, tag)
    w.uhr(tag, minute(an)); w.neustart()
    bis(w, "19:00", tag)


def test_12_strom_weg():
    """Der Verkauf steht im Plan, wird zweimal abgelehnt, dann ist der Strom weg, bis das Handelsfenster zu ist. Oder das Programm war den ganzen Tag aus,
    dann gibt es noch gar keinen Plan. Beides sagt er einmal, auch nach weiteren Neustarts. Am nächsten Morgen hat er noch nichts versäumt."""
    for von, an, soll in (("09:17", "18:15", 20), ("09:10", "18:15", 20), ("09:10", "17:01", 0), ("09:10", "18:15", 50), ("09:10", "18:15", 54)):
        w = welt(50, soll); w.b.p = {"post_abgelehnt": 1.0}
        aus(w, von, an)
        w.neustart(); w.tick(3); w.neustart(); w.tick(3)
        if soll in (50, 54):         # nichts zu tun, auch nicht bei einer Abweichung unter der Schwelle. Den Plan dafür macht er nur einmal
            assert not w.meldungen and not w.b.posts and w.y.abrufe < 20, (von, soll, w.meldungen, w.y.abrufe)
            continue
        assert titel(w) == ["heute nicht gehandelt"], (von, an, soll, w.meldungen)
        assert f"Ziel {n.ETF} {soll:.1f}%. Grund: Der Bot war in der Handelszeit nicht durchgehend an" in text(w, "nicht gehandelt"), w.meldungen
        w.b.p = {}; w.uhr(MORGEN, 480); w.tick(3)
        bis(w, "09:18", MORGEN)
        assert nahe(w, soll) and titel(w, tag=MORGEN) == [f"Verkauf {n.TK}"], (anteil(w), w.meldungen)
        sauber(w)
    for vorher, soll, faktor in ((20, 50, 1), (50, 50, 1.3)):      # auch ein versäumter Kauf zählt, oder wenn der Anteil nur durch den Kurs zu groß ist
        w = welt(vorher, soll); sprung(w, faktor)
        aus(w, "09:10", "18:15")
        assert titel(w) == ["heute nicht gehandelt"] and not w.b.posts, (vorher, soll, faktor, w.meldungen)
    print("OK 12: war das Programm in der Handelszeit aus und gab es etwas zu tun, sagt er es danach einmal")


def test_13_kein_durchkommen():
    """Das Programm lief, kam aber in der ganzen Handelszeit nicht bis zum ETF-Modus: Trading 212 antwortet nicht, oder das Journal ist gesperrt. Am
    Abend geht es wieder. Dann sagt er einmal, dass er nicht gehandelt hat, und nennt den Fehler. War nichts zu tun, sagt er nichts."""
    def wartung(w):
        w.b.get_antwort = lambda pfad: httpx.Response(503, text="Wartung")
        return lambda: setattr(w.b, "get_antwort", lambda pfad: None)

    def gesperrt(w):
        def wirft():
            raise sqlite3.OperationalError("database is locked")
        echt, w.e.journal.get_today_realized_pnl = w.e.journal.get_today_realized_pnl, wirft
        return lambda: setattr(w.e.journal, "get_today_realized_pnl", echt)
    for stoerung, grund in ((wartung, "503"), (gesperrt, "database is locked")):
        for soll in (20, 50):
            w = welt(50, soll); wieder_gut = stoerung(w)
            Schleife(w, "18:00"); wieder_gut(); w.meldungen.clear(); Schleife(w, "18:30")
            assert titel(w) == ["heute nicht gehandelt"] * (soll == 20) and not w.b.posts, (grund, soll, w.meldungen)
            assert soll == 50 or (f"Ziel {n.ETF} 20.0%" in text(w, "nicht gehandelt") and grund in text(w, "nicht gehandelt")), w.meldungen
    print("OK 13: kam der Bot den ganzen Tag nicht zum Handeln, steht am Abend der Fehler als Grund da")


def test_14_strom_weg_ohne_grund_zur_meldung():
    """Nichts versäumt: schon gehandelt, schon gemeldet, Wochenende, leeres Konto, Käufe ruhen sowieso, allererster Start, Trockenlauf mit erledigtem
    Kauf."""
    w = welt(50, 20)
    aus(w, "09:20", "18:15")
    assert titel(w) == [f"Verkauf {n.TK}"], w.meldungen
    w = welt(50, 20); w.b.p = {"post_abgelehnt": 1.0}
    bis(w, "17:04", pause=300); w.neustart(); w.tick(3)
    assert titel(w).count("heute nicht gehandelt") == 1, w.meldungen
    samstag = date(2027, 1, 16)
    w = welt(50, 20); w.uhr(samstag, 540)
    aus(w, "09:10", "18:15", samstag)
    assert not w.meldungen and not w.b.posts, w.meldungen
    w = welt(50, 0); bis(w, "09:18"); w.b.einzahlen(-w.b.bar); w.meldungen.clear(); w.s["etf_einsatz_pct"] = 50
    aus(w, "09:10", "18:15", MORGEN)
    assert w.zustand["tag"] == str(MORGEN) and not w.b.bar and "heute nicht gehandelt" not in titel(w, tag=MORGEN) and not w.programmfehler, w.meldungen
    w = welt(20, 50)
    w.uhr(HEUTE, 1095); w.neustart(); w.e._pause_event.set(); w.tick(5)
    assert not w.meldungen, w.meldungen
    w = n.Welt(saat=1, start=HEUTE, tage=30, etf_taktik="halten_nasdaq", etf_einsatz_pct=50.0)
    w.uhr(HEUTE, 1095); w.tick(5)
    assert not w.meldungen and not w.zustand.get("tag"), w.meldungen
    w = welt(0, 50); w.e.dry_run = True; bis(w, "09:18")      # Trockenlauf: Das Bargeld beim Broker bleibt, wie es war
    assert titel(w) == [f"Kauf {n.TK}"] and not w.b.posts, w.meldungen
    w.uhr(MORGEN, 1095); w.neustart(); w.e.dry_run = True; w.tick(5)
    assert not titel(w, tag=MORGEN), w.meldungen
    print("OK 14: kein falscher Alarm nach einem Neustart am Abend")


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
