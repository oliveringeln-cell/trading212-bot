"""Zweite Kursquelle im ETF-Modus: die Schlusskurse der US-Notenbank, falls Yahoo ausfällt oder sich irrt.
Der Bot läuft im Prüfstand nachbau_etf.py mit künstlichen Kursen. Kein Netzwerk, kein Konto, kein Schlüssel.
Start:  python tests/test_zweite_quelle.py   (aus dem Projektordner)"""
import io
import logging
import random
import ssl
import sys
import urllib.request
from datetime import date, datetime

import nachbau_etf as n              # zuerst: lädt die Abschirmung, stellt Uhr, Broker und Kurse nach
import certifi
import pandas as pd

from app import etf_modus as em, market_data as md

FRED = "fred:NASDAQ100"
TAG = date(2027, 1, 12)              # ein Dienstag, Xetra und Nasdaq haben offen
SAAT = 5                             # an diesem Tag will der Bot dort 27 % halten, und jeder falsche Schlusskurs ändert das Ziel
UNVERAENDERT = lambda tage, werte: (tage, werte)


# ================================================================ Hilfen
class Quellen(n.Yahoo):
    """Yahoo und die US-Notenbank nebeneinander, beide mit den echten Schlusskursen des Prüfstands. `yahoo` und `notenbank` ändern sie:
    eine Funktion (Tage, Kurse) -> (Tage, Kurse), oder eine Ausnahme, dann scheitert der Abruf."""

    def __init__(self, markt):
        super().__init__(markt, random.Random(1))
        self.yahoo = self.notenbank = UNVERAENDERT
        self.gefragt = []            # so oft und mit dieser Geduld wurde die Notenbank gefragt

    def __call__(self, symbol, timeframe, periode=None, timeout_seconds=20):
        if symbol == FRED:
            assert timeframe == "1d", timeframe
            self.gefragt.append(timeout_seconds)
            return self._geaendert(self.notenbank, *self._echt(), zone=None)
        df = super().__call__(symbol, timeframe, periode, timeout_seconds)
        if symbol != n.NDX:
            return df
        tage, werte = self._echt()
        laufend = df[[t.date() not in set(tage) for t in df.index]]            # die Kerze von heute, mit Absicht weit daneben
        return pd.concat([self._geaendert(self.yahoo, tage, werte, "America/New_York"), laufend])

    def _echt(self):
        heute = n.berlin().astimezone(n.NEW_YORK).date()
        paare = [(t, k) for t, k in zip(self.m.us, self.m.ndx) if t < heute][-503:]
        return [t for t, _ in paare], [k for _, k in paare]

    def _geaendert(self, wie, tage, werte, zone):
        if isinstance(wie, BaseException):
            raise wie
        tage, werte = wie(list(tage), list(werte))
        return self._rahmen([pd.Timestamp(t, tz=zone) for t in tage], werte)


def welt(saat=SAAT, yahoo=UNVERAENDERT, notenbank=UNVERAENDERT, **einstellungen):
    """Eine Welt am Morgen des 12.01.2027, der Bot hält noch nichts."""
    w = n.Welt(saat=saat, start=TAG, tage=30, pendel=True, etf_einsatz_pct=50.0, **einstellungen)
    w.y = n.be.fetch_candles = Quellen(w.m)
    w.y.yahoo, w.y.notenbank = yahoo, notenbank
    w.uhr(TAG, 560)                  # 9:20 Uhr
    return w


def ohne(*nummern):
    """Diese Schlusskurse fehlen (-1 = der von gestern)."""
    def f(tage, werte):
        weg = {k % len(tage) for k in nummern}
        return [t for k, t in enumerate(tage) if k not in weg], [x for k, x in enumerate(werte) if k not in weg]
    return f


def mal(faktor, *nummern):
    """Diese Schlusskurse sind falsch. Ohne Nummern: alle."""
    def f(tage, werte):
        return tage, [x * faktor if not nummern or k - len(werte) in nummern else x for k, x in enumerate(werte)]
    return f


def doppelt(tage, werte):
    return tage[:-1] + tage[-3:-2] + tage[-1:], werte[:-1] + werte[-3:-2] + werte[-1:]


def steht(tage, werte):
    return tage, werte[:-1] + werte[-2:-1]


def kurz(zahl):
    return lambda tage, werte: (tage[-zahl:], werte[-zahl:])


def ziel(w):
    """Das Ziel, mit dem der Bot heute rechnet. None = er hat keins."""
    return w.zustand["ziel"][n.ETF] if w.zustand.get("tag") == TAG.isoformat() else None


def soll(w):
    return w.m.soll(TAG, 0.5)        # der Regeltext, unabhängig nachgebaut


def quelle(w):
    return "US-Notenbank" if "US-Notenbank" in str(w.zustand.get("grund")) else "Yahoo"


FEHLER = md.MarketDataError("kein Netz")


# ================================================================ Der Abruf selbst
def test_01_antwort_der_notenbank():
    """Feiertage stehen dort als Punkt oder leer. Kommt etwas anderes als eine Tabelle, ist das ein Kursfehler und kein Absturz. Die Kurse hier
    sind erfunden."""
    gefragt, zertifikate = [], []

    class Antwort(io.BytesIO):
        pass

    def antworte(inhalt):
        def urlopen(url, timeout, context):
            assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname, "nur mit geprüftem Zertifikat"
            gefragt.append((url, timeout))
            if isinstance(inhalt, Exception):
                raise inhalt
            return Antwort(inhalt.encode())
        urllib.request.urlopen = urlopen
    echt, kontext = urllib.request.urlopen, ssl.create_default_context
    ssl.create_default_context = lambda **k: zertifikate.append(k) or kontext(**k)
    try:
        antworte("observation_date,NASDAQ100\n2026-12-23,20100.250\n2026-12-24,20300.500\n2026-12-25,.\n2026-12-26,\n2026-12-28,20200.750\n")
        df = md._fetch_candles_impl(FRED, "1d", "2y")
        assert [str(t.date()) for t in df.index] == ["2026-12-23", "2026-12-24", "2026-12-28"]
        assert list(df.columns) == ["open", "high", "low", "close", "volume"] and df["close"].tolist() == [20100.25, 20300.5, 20200.75]
        assert zertifikate == [{"cafile": certifi.where()}], "auf dem Mac findet Python oft keine eigenen Zertifikate"
        url, geduld = gefragt[-1]
        assert url.startswith("https://fred.stlouisfed.org/graph/fredgraph.csv?id=NASDAQ100&cosd=20") and geduld <= 15, gefragt
        seit = datetime.strptime(url[-10:], "%Y-%m-%d")
        assert 735 <= (datetime.now() - seit).days <= 745, "zwei Jahre, so viel wie von Yahoo"
        for inhalt in ("<html><body>Wartung</body></html>", "", "observation_date,NASDAQ100\n", "observation_date,NASDAQ100\n2026-12-25,.\n", "nur eine Spalte\n1\n",
                       OSError("kein Netz"), "observation_date,NASDAQ100\nheute,20100.250\n", "observation_date,NASDAQ100\n12/23/2026,20100.250\n"):
            antworte(inhalt)
            try:
                md._fetch_candles_impl(FRED, "1d", "2y")
            except md.MarketDataError as exc:
                assert "US-Notenbank" in str(exc), exc
            else:
                raise AssertionError(f"das hätte scheitern müssen: {inhalt!r}")
        zahl = len(gefragt)
        try:
            md._fetch_candles_impl(FRED, "5m", "1d")
        except md.MarketDataError:
            assert len(gefragt) == zahl, "gar nicht erst fragen"
        else:
            raise AssertionError("5-Minuten-Kurse hat sie nicht")
    finally:
        urllib.request.urlopen, ssl.create_default_context = echt, kontext
    print("OK 01: Tabelle der Notenbank wird richtig gelesen, alles andere ist ein Kursfehler")


# ================================================================ Im Bot
def test_02_beide_gleich():
    """Der Normalfall: Beide sagen dasselbe, es gilt Yahoo, und niemand bekommt eine Meldung. Gefragt wird die Notenbank einmal am Tag."""
    for saat in range(1, 13):
        w = welt(saat)
        w.tick(30)
        assert abs(ziel(w) - soll(w)) < 1e-9 and quelle(w) == "Yahoo", (saat, ziel(w), soll(w))
        assert w.y.gefragt == [10], (saat, w.y.gefragt)
        assert not w.meldung("quelle") and not w.programmfehler
    print("OK 02: beide Quellen gleich -> alles wie bisher, die zweite wird einmal am Tag gefragt")


def test_03_yahoo_faellt_aus():
    """Ohne die Notenbank gäbe es an diesem Tag kein Ziel, oder erst mittags."""
    for name, yahoo in (("Abruf scheitert", FEHLER), ("gestern fehlt", ohne(-1)), ("ein Tag davor fehlt", ohne(-7)), ("doppelter Tag", doppelt), ("Kurs steht", steht),
                        ("Sprung", mal(1.4, -3)), ("sechs Tage fehlen", ohne(*range(-90, -84))), ("nur ein halbes Jahr", kurz(125))):
        w = welt(SAAT, yahoo)
        assert soll(w) > 0.05, "hier muss er kaufen wollen"
        w.tick(3)
        assert ziel(w) is not None and abs(ziel(w) - soll(w)) < 1e-9 and quelle(w) == "US-Notenbank", (name, ziel(w), soll(w))
        assert w.b.bot > 0, (name, "gekauft wird gleich am Morgen")
        assert "Kurse von der US-Notenbank" in w.lose[0]["entry_reason"] and len(w.y.gefragt) == 1, (w.lose, w.y.gefragt)
        w.uhr(TAG, 1025); w.tick(2)
        assert not w.meldung("nicht gehandelt") and not w.meldung("quelle") and not w.programmfehler, w.meldungen
        w = welt(SAAT, yahoo, FEHLER)
        w.tick(3)
        assert ziel(w) is None and w.b.bot == 0, (name, "Gegenprobe: ohne zweite Quelle wie bisher")
        w.uhr(TAG, 1025); w.tick(2)
        assert w.meldung("nicht gehandelt") and not w.meldung("quelle"), w.meldungen
    # Ab mittags rechnet der Bot auch mit einer Lücke. Hat die andere Quelle den Tag, muss er das nicht
    for yahoo, notenbank, erwartet, stimmt in ((ohne(-7), UNVERAENDERT, "US-Notenbank", True), (ohne(-21), UNVERAENDERT, "US-Notenbank", True), (ohne(-7), FEHLER, "Yahoo", False),
                                               (UNVERAENDERT, ohne(-7), "Yahoo", True)):
        w = welt(SAAT, yahoo, notenbank)
        w.uhr(TAG, 780); w.tick(3)
        assert quelle(w) == erwartet and (abs(ziel(w) - soll(w)) < 1e-9) == stimmt and not w.meldung("quelle"), (erwartet, ziel(w), soll(w), w.meldungen)
    # Hängt alles an der Notenbank, wird sie so streng geprüft wie Yahoo: höchstens fünf fehlende Tage, und der heutige Kurs zählt nicht
    for zahl, taugt in ((5, True), (6, False)):
        w = welt(SAAT, FEHLER, ohne(*range(-90, -90 + zahl)))
        w.tick(3)
        assert (ziel(w) is not None) == taugt, (zahl, ziel(w))
    w = welt(SAAT, FEHLER, lambda tage, werte: (tage + [TAG], werte + [werte[-1] * 0.9]))
    w.tick(3)
    assert abs(ziel(w) - soll(w)) < 1e-9, (ziel(w), soll(w))
    print("OK 03: fällt Yahoo aus, handelt der Bot am selben Morgen mit den Kursen der Notenbank. Ohne beide wartet er und meldet es")


def test_04_yahoo_irrt_sich():
    """Ein falscher Schluss unter 20 % fiel bisher niemandem auf."""
    for faktor, tag in ((1.03, -1), (0.9, -1), (1.004, -1), (0.95, -8), (1.05, -21)):
        w = welt(SAAT, mal(faktor, tag))
        w.tick(3)
        assert abs(ziel(w) - soll(w)) < 1e-9 and quelle(w) == "US-Notenbank", (faktor, tag, ziel(w), soll(w))
        [text] = [x for _, t, x in w.meldungen if "widersprechen" in t]
        t, k = w.y._echt()
        assert f"am {t[tag]} laut Yahoo bei {k[tag] * faktor:.2f}, laut US-Notenbank bei {k[tag]:.2f}. Es gelten die Kurse der US-Notenbank" in text, text
    w = welt(SAAT, mal(1.03, -2, -9))                      # zwei falsche Tage: genannt wird der jüngere
    w.tick(3)
    [text] = [x for _, titel, x in w.meldungen if "widersprechen" in titel]
    assert abs(ziel(w) - soll(w)) < 1e-9 and str(w.y._echt()[0][-2]) in text and str(w.y._echt()[0][-9]) not in text, text
    # Derselbe falsche Schluss bleibt 21 Handelstage im Blick. Gemeldet wird er einmal, auch über einen Neustart hinweg. Ein neuer wird wieder gemeldet,
    # und derselbe auch, wenn er zwischendurch richtig war
    w, tag, falsch, wann = welt(SAAT), TAG, {date(2027, 1, 11)}, []
    w.y.yahoo = lambda tage, werte: (tage, [k * 1.03 if t in falsch else k for t, k in zip(tage, werte)])
    for i in range(1, 11):
        if i == 3:
            w.neustart()
        if i == 5:
            falsch.add(date(2027, 1, 15))
        if i == 7:
            falsch.clear()
        if i == 9:
            falsch.add(date(2027, 1, 15))
        vorher = len(w.meldungen)
        w.uhr(tag, 560); w.tick(3)
        wann += [(i, x[:28]) for _, titel, x in w.meldungen[vorher:] if "widersprechen" in titel]
        assert abs(w.zustand["ziel"][n.ETF] - w.m.soll(tag, 0.5)) < 1e-9 and quelle(w) == ("US-Notenbank" if falsch else "Yahoo"), (i, w.zustand)
        w.uhr(tag, 1025); w.tick(2)
        tag = n.naechster_handelstag(tag)
    assert wann == [(1, "^NDX schloss am 2027-01-11 l"), (5, "^NDX schloss am 2027-01-15 l"), (9, "^NDX schloss am 2027-01-15 l")], wann
    # Gegenprobe: Allein mit Yahoo ergeben 3 % Fehler ein ganz anderes Ziel, hier 0 statt 27 %, und niemand merkt es
    w = welt(SAAT, mal(0.97, -1), FEHLER)
    w.tick(3)
    assert ziel(w) == 0 and soll(w) > 0.25 and quelle(w) == "Yahoo" and not w.meldung("quelle"), (ziel(w), soll(w))
    print("OK 04: widersprechen sich die beiden, gilt die Notenbank. Je falschem Schluss kommt eine Meldung mit Tag und beiden Kursen")


def test_05_kleine_und_alte_unterschiede():
    """Bis 0,2 % und bei Schlusskursen, die älter als 21 Handelstage sind, gilt Yahoo ohne Meldung: Am Ziel ändert das fast nichts."""
    logzeilen, echt = [], em.logger.info
    em.logger.info = lambda text, *a: logzeilen.append(text % a)
    for faktor, tag, gemeldet in ((1.0019, -1, False), (1.0021, -1, True), (0.9981, -1, False), (0.9979, -1, True), (1.05, -21, True), (1.05, -22, False), (1.05, -200, False)):
        w = welt(SAAT, mal(faktor, tag))
        logzeilen.clear()
        w.tick(3)
        assert any(f"am {w.y._echt()[0][tag]} bei Yahoo" in x for x in logzeilen) == (tag <= -22), (tag, logzeilen)      # ohne Meldung, aber nachlesbar
        assert w.meldung("widersprechen") == gemeldet and quelle(w) == ("US-Notenbank" if gemeldet else "Yahoo"), (faktor, tag, w.meldungen)
        assert ziel(w) is not None and w.b.bot > 0
    em.logger.info = echt
    print("OK 05: erst ab 0,2 % und nur bei den letzten 21 Schlusskursen gilt es als Widerspruch")


def test_06_notenbank_taugt_nicht():
    """Die zweite Quelle ist nur eine Hilfe. Was auch immer mit ihr ist: Mit Yahoo läuft alles wie bisher, ohne Meldung."""
    for name, notenbank in (("kein Netz", FEHLER), ("hängt", md.MarketDataError("hat länger als 10s gedauert")), ("Programmfehler", KeyError("close")), ("noch einer", ZeroDivisionError()), ("und einer", TypeError("None")), ("noch nicht so weit", ohne(-1)),
                            ("Lücke", ohne(-4)), ("Datenfehler", mal(100.0, -2)), ("zu kurz", kurz(250)), ("leer", kurz(0)), ("steht", steht), ("keine Zahl", mal(float("nan"))),
                            ("null", mal(0.0, -5)), ("doppelt", doppelt)):
        w = welt(SAAT, notenbank=(lambda t, k: ([], [])) if name == "leer" else notenbank)
        w.tick(3)
        assert ziel(w) is not None and abs(ziel(w) - soll(w)) < 1e-9 and quelle(w) == "Yahoo", (name, ziel(w))
        assert w.b.bot > 0 and not w.meldung("quelle") and not w.programmfehler and not w.fehler, (name, w.meldungen, w.programmfehler)
        assert len(w.y.gefragt) == 1, (name, "nicht noch einmal am selben Tag")
    for zahl, taugt in ((250, False), (251, True)):        # eine halbe Antwort gilt auch dann nicht, wenn Yahoo fehlt
        w = welt(SAAT, FEHLER, kurz(zahl))
        w.tick(3)
        assert (ziel(w) is not None) == taugt, (zahl, ziel(w))
    print("OK 06: ist die Notenbank nicht zu gebrauchen, gilt Yahoo allein")


def test_07_etwas_ganz_anderes():
    """Meint die Reihe der Notenbank eines Tages etwas anderes, darf sie Yahoo nicht überstimmen."""
    def verschoben(tage, werte):                     # die Kurse stehen einen Tag zu früh, der letzte passt
        return tage, werte[1:] + werte[-1:]
    for name, notenbank in (("andere Einheit", mal(0.5)), ("fast alle Tage falsch", lambda t, k: (t, [x * (1 + (i % 7) / 100) for i, x in enumerate(k)]))):
        w = welt(SAAT, notenbank=notenbank)
        w.tick(3)
        assert abs(ziel(w) - soll(w)) < 1e-9 and quelle(w) == "Yahoo", (name, ziel(w), soll(w))
        assert w.meldung("zweite Kursquelle unbrauchbar") and w.meldung("Es gilt Yahoo") and not w.meldung("widersprechen"), (name, w.meldungen)
    w = welt(SAAT, notenbank=verschoben)                # der letzte Schluss gleicht dem vorletzten, das fällt schon bei der Prüfung auf
    w.tick(3)
    assert abs(ziel(w) - soll(w)) < 1e-9 and quelle(w) == "Yahoo"
    # Die Grenze: Bis zu jedem zehnten Tag sind es einzelne Fehler, darüber zwei verschiedene Dinge
    for zahl, gilt in ((25, "US-Notenbank"), (26, "Yahoo")):
        w = welt(SAAT, mal(1.01, *range(-zahl, 0)))
        w.tick(3)
        assert quelle(w) == gilt, (zahl, quelle(w))
    print("OK 07: passen die beiden an mehr als jedem zehnten Tag nicht zusammen, gilt Yahoo, und es kommt eine Meldung")


def test_08_mehrere_tage():
    """Eine Woche ohne Yahoo-Schlusskurse: jeden Tag ein richtiges Ziel (33, 50, 0, 50, 0 %). Danach gilt wieder Yahoo, und der Zusatz ist weg."""
    w = welt(34, FEHLER)
    tag, gesehen = TAG, []
    for i in range(8):
        if i == 5:
            w.y.yahoo = UNVERAENDERT
        w.uhr(tag, 560); w.tick(3)
        assert w.zustand["tag"] == tag.isoformat() and abs(w.zustand["ziel"][n.ETF] - w.m.soll(tag, 0.5)) < 1e-9, (tag, w.zustand)
        gesehen.append(quelle(w))
        w.uhr(tag, 1025); w.tick(2)
        tag = n.naechster_handelstag(tag)
    assert gesehen == ["US-Notenbank"] * 5 + ["Yahoo"] * 3, gesehen
    assert not w.meldung("nicht gehandelt") and not w.programmfehler
    print("OK 08: fünf Tage ohne Yahoo, jeden Tag das richtige Ziel, danach wieder Yahoo")


def test_09_andere_taktik():
    """h1_nasdaq nutzt dieselben Kurse. Ein Signal ohne zweite Quelle läuft wie bisher."""
    w = welt(SAAT, FEHLER, etf_taktik="h1_nasdaq")
    w.tick(3)
    assert abs(ziel(w) - w.m.soll(TAG, 0.5, bremse=False)) < 1e-9 and quelle(w) == "US-Notenbank"
    echt = dict(em.ZWEITE_QUELLE)
    em.ZWEITE_QUELLE.clear()
    try:
        w = welt()
        w.tick(3)
        assert abs(ziel(w) - soll(w)) < 1e-9 and w.y.gefragt == [], w.y.gefragt
        w = welt(SAAT, FEHLER)
        w.tick(3)
        assert ziel(w) is None and w.y.gefragt == []
    finally:
        em.ZWEITE_QUELLE.update(echt)
    print("OK 09: gilt für beide Nasdaq-Taktiken, ohne Eintrag in ZWEITE_QUELLE bleibt alles beim Alten")


def test_10_zufall():
    """400 Morgen mit zufälligen Fehlern auf beiden Seiten. Regel: Taugt eine der beiden Quellen, stimmt das Ziel. Es sei denn, nur Yahoo ist da
    und irrt sich unbemerkt, das kann der Bot nicht wissen."""
    z, gut, zahl = random.Random(12), UNVERAENDERT, {}
    for i in range(400):
        kaputt = [FEHLER, ohne(-1), ohne(-z.randrange(2, 21)), doppelt, steht, mal(z.choice([0.3, 1.5]), -z.randrange(1, 200)), kurz(z.randrange(1, 199))]
        falsch = mal(z.choice([0.94, 0.98, 1.005, 1.03, 1.12]), -z.randrange(1, 22))
        yahoo, nb = z.choice([gut, gut, falsch, z.choice(kaputt)]), z.choice([gut, gut, z.choice(kaputt)])
        w = welt(z.randrange(1000), yahoo, nb)
        w.tick(2)
        lage = ("Yahoo gut" if yahoo is gut else "Yahoo falsch" if yahoo is falsch else "Yahoo weg", "Notenbank gut" if nb is gut else "Notenbank weg")
        zahl[lage] = zahl.get(lage, 0) + 1
        assert not w.programmfehler, w.programmfehler
        if lage == ("Yahoo weg", "Notenbank weg"):
            assert ziel(w) is None, (i, lage)
        elif lage != ("Yahoo falsch", "Notenbank weg"):
            assert ziel(w) is not None and abs(ziel(w) - soll(w)) < 1e-9, (i, lage, ziel(w), soll(w))
            assert w.meldung("widersprechen") == (lage[0] == "Yahoo falsch"), (i, lage, w.meldungen)
        w.zu()
    assert len(zahl) == 6 and min(zahl.values()) >= 10, zahl
    print("OK 10: 400 zufällige Morgen, das Ziel stimmt, sobald eine der beiden Quellen taugt")


def test_11_bleibt_weg():
    """Einen Tag ohne die Notenbank merkt niemand. Nach fünf Handelstagen in Folge kommt eine Meldung, nach den nächsten fünf wieder eine, auch über
    Neustarts hinweg. Gehandelt wird die ganze Zeit."""
    for yahoo_dann in (UNVERAENDERT, FEHLER):            # vier Tage weg, einer da, zehn weg. An dem einen Tag braucht er sie nicht, oder doch
        w, tag, wann = welt(34), TAG, []
        for i in range(1, 16):
            w.y.yahoo, w.y.notenbank = (yahoo_dann, UNVERAENDERT) if i == 5 else (UNVERAENDERT, FEHLER)
            if i in (8, 12):
                w.neustart()
            vorher = len(w.meldungen)
            w.uhr(tag, 560); w.tick(3)
            wann += [(i, x) for _, titel, x in w.meldungen[vorher:] if "zweite Kursquelle fehlt" in titel]
            assert abs(w.zustand["ziel"][n.ETF] - w.m.soll(tag, 0.5)) < 1e-9, (i, w.zustand)
            assert quelle(w) == ("US-Notenbank" if i == 5 and yahoo_dann is FEHLER else "Yahoo"), (i, w.zustand)
            w.uhr(tag, 1025); w.tick(2)
            tag = n.naechster_handelstag(tag)
        assert [i for i, _ in wann] == [10, 15], wann
        assert "5 Handelstagen in Folge" in wann[0][1] and "Zuletzt: kein Netz." in wann[0][1], wann
        assert sum("quelle" in titel for _, titel, _ in w.meldungen) == 2 and not w.programmfehler
    # Passen ihre Zahlen auf Dauer nicht zu Yahoo, kommt am ersten Tag eine Meldung, danach zählt sie wie eine, die fehlt
    w, tag = welt(34, notenbank=mal(0.5)), TAG
    for i in range(1, 7):
        w.uhr(tag, 560); w.tick(3)
        assert abs(w.zustand["ziel"][n.ETF] - w.m.soll(tag, 0.5)) < 1e-9 and quelle(w) == "Yahoo", (i, w.zustand)
        assert [titel.split("Kursquelle ")[1] for _, titel, _ in w.meldungen if "Kursquelle" in titel] == ["unbrauchbar"] + ["fehlt"] * (i >= 5), (i, w.meldungen)
        w.uhr(tag, 1025); w.tick(2)
        tag = n.naechster_handelstag(tag)
    # Steht in der Zustandsdatei Unsinn, geht es trotzdem weiter
    for unsinn in ("kaputt", 7, None, {"a": 1}, [{"a": 1}, None]):
        w = welt(SAAT, notenbank=FEHLER)
        w.e._etf_modus().st["ohne_zweite"] = unsinn
        w.tick(3)
        assert abs(ziel(w) - soll(w)) < 1e-9 and not w.programmfehler, (unsinn, w.programmfehler)
    print("OK 11: bleibt die Notenbank weg, kommt alle fünf Handelstage eine Meldung, und der Bot handelt weiter")


def test_12_kurs_am_feiertag():
    """Am 25. Dezember und an Neujahr war die Nasdaq zu. Steht dort trotzdem ein Kurs, zählt er nicht, egal bei welcher der beiden (bei der
    Notenbank gab es das Karfreitag 2019)."""
    def dazu(*neue):
        def f(tage, werte):
            alle = {**dict(zip(tage, werte)), **{t: max((x for x in zip(tage, werte) if x[0] < t))[1] * faktor for t, faktor in neue}}
            return sorted(alle), [alle[t] for t in sorted(alle)]
        return f
    weihnachten, neujahr, samstag = date(2026, 12, 25), date(2027, 1, 1), date(2027, 1, 9)
    for neue in ([(weihnachten, 1.0)], [(weihnachten, 1.02), (neujahr, 0.97)], [(samstag, 1.01)]):
        for saat in range(1, 9):
            for name, yahoo, notenbank, erwartet in (("Notenbank", UNVERAENDERT, dazu(*neue), "Yahoo"), ("Notenbank allein", FEHLER, dazu(*neue), "US-Notenbank"),
                                                     ("Yahoo", dazu(*neue), UNVERAENDERT, "Yahoo"), ("Yahoo allein", dazu(*neue), FEHLER, "Yahoo")):
                w = welt(saat, yahoo, notenbank)
                w.tick(2)
                assert abs(ziel(w) - soll(w)) < 1e-9 and quelle(w) == erwartet and not w.meldung("quelle"), (name, neue, saat, ziel(w), soll(w), quelle(w))
    print("OK 12: ein Kurs von einem Feiertag zählt nicht")


def test_13_kalender_nach_dem_symbol():
    """Welche Tage Handelstage waren, sagt das Yahoo-Symbol, nicht der Name der Quelle: Am 26.11.2026 (Thanksgiving) war nur die US-Börse zu,
    am 24.12.2026 nur Xetra."""
    tage = [date(2026, 11, 25), date(2026, 11, 26), date(2026, 12, 23), date(2026, 12, 24)]
    vorher, n.be.fetch_candles = n.be.fetch_candles, lambda symbol, *_, **__: pd.DataFrame({"close": [1.0, 2.0, 3.0, 4.0]}, index=pd.DatetimeIndex(tage))
    try:
        for symbol, kurse in (("^NDX", [1.0, 3.0, 4.0]), ("SXRV.DE", [1.0, 2.0, 3.0])):
            for quelle in ("", FRED):
                assert list(em.EtfModus._tageskurse(symbol, "2y", TAG, {}, quelle)) == kurse, (symbol, quelle)
    finally:
        n.be.fetch_candles = vorher
    print("OK 13: Den Feiertagskalender bestimmt das Symbol, nicht die Quelle")


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    for name, test in [(k, f) for k, f in list(globals().items()) if k.startswith("test_")]:
        test()
    print("\nALLE 13 TESTS ZUR ZWEITEN KURSQUELLE BESTANDEN")
    sys.exit(0)
