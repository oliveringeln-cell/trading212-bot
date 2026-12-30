"""Die Fehler, die der Pruef-Agent am 27. und 28.12.2026 im ETF-Modus gefunden hat, einzeln nachgestellt.

Jeder Fall baut die Lage mit dem Nachbau von Trading 212 auf (tests/nachbau_etf.py: HTTP-Ebene, echter Client, echte Engine) und
sieht nach, ob der Fehler noch auftritt. Kein Netz, kein Konto, kein Schluessel.

    python tests/test_etf_befunde.py                    alle Faelle
    python tests/test_etf_befunde.py kasse kill_teil    einzelne, mit dem ganzen Ablauf
    python tests/test_etf_befunde.py --gruendlich       alle, die zeitlichen Faelle mit allen 30 Startsekunden statt mit 6

Tritt ein Fehler wieder auf, steht „FEHLER“ dahinter, und das Programm endet mit Exit-Code 1."""
from __future__ import annotations

import json
import os
import pathlib
import sqlite3
import sys
import time
from datetime import date, datetime, timedelta

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import httpx

import nachbau_etf as p
from nachbau_etf import ETF, NDX, TK, Absturz, Markt, Rechner, Uhr, Welt, be, berlin, naechster_handelstag
from app.etf_modus import HISTORIE_FRIST_S
from app.kalender import us_offen, xetra_offen

LAUT = False                                    # Ablauf mitdrucken
SCHRITT = 5                                     # zeitliche Faelle: nur jede fuenfte von 30 Startsekunden


def sag(*text):
    if LAUT:
        print(*text)


class FesterMarkt(Markt):
    """Index so gebaut, dass die Zahl der Durchschnitte unter dem Schluss vorgegeben ist. Der ETF kostet immer 1.500.

    plan: {US-Schlusstag: 0..3}. Ohne Eintrag gilt der letzte."""

    def __init__(self, start: date, tage=60, plan=None, standard=3, preis=1500.0):
        self.us, self.ndx, self.x, self.auf, self.zu = [], [], [], [], []
        self.faktor, self.rauschen, self.preis, self.glatt = 1.0, 0.0, preis, preis
        plan, t, stufe, n = dict(plan or {}), start - timedelta(days=760), standard, 0
        ende = start + timedelta(days=int(tage * 1.6) + 30)
        while t <= ende:
            if us_offen(t):
                if t < start - timedelta(days=5):
                    self.ndx.append(18000.0 + 5.0 * n)      # steigt langsam: SMA200 < SMA150 < SMA50
                else:
                    stufe = plan.get(t, stufe)
                    grenzen = sorted(sum(self.ndx[-(k - 1):]) / (k - 1) for k in (50, 150, 200))
                    self.ndx.append(grenzen[0] * 0.995 if stufe == 0 else grenzen[2] * 1.005 if stufe == 3 else
                                    (grenzen[stufe - 1] + grenzen[stufe]) / 2)
                self.us.append(t); n += 1
            t += timedelta(days=1)
        t = start - timedelta(days=70)
        while t <= ende:
            if xetra_offen(t):
                self.x.append(t); self.auf.append(preis); self.zu.append(preis)
            t += timedelta(days=1)

    def etf(self, wahr):
        return round(self.preis / self.faktor, 2)


START = date(2027, 1, 12)       # ein Dienstag


def welt(stufen=(3,), tage=40, start=START, **k):
    """stufen: Zahl der Durchschnitte unter dem Kurs an Tag 1, 2, 3 ... (0 bis 3), danach unveraendert."""
    plan, d = {}, start
    for s in stufen:
        v = d - timedelta(days=1)
        while not us_offen(v):
            v -= timedelta(days=1)
        plan[v] = s
        d = naechster_handelstag(d)
    k.setdefault("etf_taktik", "h1_nasdaq")
    k.setdefault("bar", 10000.0)
    return Welt(start=start, tage=tage, markt=FesterMarkt(start, tage, plan, stufen[0]), **k)


def tag(w, d, minute=560, n=8):
    w.uhr(d, minute); w.tick(n)


def folge(n, start=START):
    d, l = start, []
    for _ in range(n):
        l.append(d); d = naechster_handelstag(d)
    return l


def lage(w, text=""):
    b = w.b
    kapital = b.bar + b.bot * b.kurs
    a = w.zustand.get("absicht")
    sag(f"  {berlin():%d.%m. %H:%M:%S} {text}: Bot besitzt {b.bot:g}, Mensch {b.mensch:g}, Journal {w.journal:g}, Anteil {b.bot * b.kurs / kapital:.1%}, "
          f"Schritte {w.zustand.get('schritte')}, erledigt {w.zustand.get('erledigt')}, Absicht {'ja' if a else 'nein'}, Kaufsperre {w.sperre.exists()}")


def ablauf(w, ab=0):
    for z in w.b.protokoll[ab:]:
        sag("    ", z[:330])


def urteil(fehler, text):
    """fehler: Tritt der Fehler auf? text: woran man ihn sieht."""
    return bool(fehler), text


FAELLE = {}


def fall(fn):
    FAELLE[fn.__name__] = fn
    return fn


# ------------------------------------------------------------------------------------------------ Kontostand unvollstaendig
@fall
def kasse():
    """Eine einzige leere Antwort auf /equity/account/cash (HTTP 200) genau beim Planen: Der Bot haelt sein Bargeld fuer 0."""
    schlimm = []
    for name, antwort in {"leer": lambda: httpx.Response(200, text=""), "{}": lambda: httpx.Response(200, json={}),
                          "ohne free": lambda: httpx.Response(200, json={"total": 10000.0, "invested": 5000.0, "ppl": 0.0, "result": 0.0})}.items():
        w = welt((3, 3, 3))
        d = folge(3)
        tag(w, d[0]); lage(w, f"[{name}] nach Tag 1")
        n = len(w.b.protokoll)
        w.uhr(d[1], 560)
        einmal = [1]
        def stoer(pfad):
            if pfad == "/equity/account/cash" and einmal:
                einmal.clear(); return antwort()
        w.b.get_antwort = stoer
        w.tick(8)
        lage(w, f"[{name}] Tag 2, eine Antwort war unvollstaendig")
        ablauf(w, n)
        verkauft = [q for t, q, _ in w.b.posts if q < 0]
        schlimm.append(bool(verkauft))
        tag(w, d[2]); lage(w, f"[{name}] Tag 3")
        w.zu()
    return urteil(any(schlimm), f"Ziel und Bestand waren gleich, trotzdem verkauft: {schlimm} (leer, {{}}, ohne free)")


@fall
def kasse_kauf():
    """Dieselbe leere Antwort, wenn ein Kauf ansteht: Der Kauf entfaellt fuer den Tag, die Meldung nennt einen falschen Grund."""
    w = welt((3,))
    w.uhr(START, 560)
    ab = [0]
    def stoer(pfad):
        if pfad == "/equity/account/cash":
            ab[0] += 1
            if ab[0] == 1:
                return httpx.Response(200, json={})
    w.b.get_antwort = stoer
    # Erst ein Durchlauf mit echtem Stand waere noetig, damit kapital > 0 ist: hier haelt der Bot schon etwas
    w.tick(8); lage(w, "Tag 1")
    w.zu()
    w = welt((1, 3))
    d = folge(2)
    tag(w, d[0]); lage(w, "Tag 1 (Ziel 16,7 %)")
    w.uhr(d[1], 560)
    zaehler = [0]
    def stoer2(pfad):
        if pfad == "/equity/account/cash":
            zaehler[0] += 1
            return httpx.Response(200, json={}) if zaehler[0] == 1 else None
    w.b.get_antwort = stoer2
    n = len(w.b.protokoll)
    w.tick(8); lage(w, "Tag 2 (Ziel 50 %), eine leere Antwort"); ablauf(w, n)
    return urteil(any(q < 0 for _, q, _ in w.b.posts), "Ziel steigt von 16,7 auf 50 %, der Bot verkauft aber statt zu kaufen")


# ------------------------------------------------------------------------------------------------ Journal gesperrt beim Buchen eines Verkaufs
@fall
def journal_gesperrt():
    """Ein anderes Programm haelt beim Buchen eines Verkaufs eine Schreibsperre auf journal.db (oder die Platte ist voll)."""
    w = welt((3, 0, 0, 3, 3, 3))
    d = folge(6)
    tag(w, d[0]); lage(w, "Tag 1")
    n = len(w.b.protokoll)
    w.uhr(d[1], 560)
    fremd = sqlite3.connect(w.ordner / "journal.db", isolation_level=None)
    def sperren(wann, m, pfad):
        if wann == "nach" and m == "POST" and not fremd.in_transaction:
            fremd.execute("BEGIN IMMEDIATE")                # ab der Order bis zum Ende dieses Durchlaufs
    w.b.haken = sperren
    w.tick(1)
    if fremd.in_transaction:
        fremd.execute("ROLLBACK")
    w.b.haken = lambda *a: None
    fremd.close()
    lage(w, "Tag 2, Verkauf ausgefuehrt, Journal war gesperrt")
    w.tick(8); lage(w, "Tag 2, Sperre ist weg")
    for i in (2, 3):
        tag(w, d[i]); lage(w, f"Tag {i + 1}")
    w.neustart()
    for i in (4, 5):
        tag(w, d[i]); lage(w, f"Tag {i + 1} nach Neustart, Ziel 50 %")
    w.sperre.unlink(missing_ok=True)
    ablauf(w, n)
    return urteil(w.journal > 0.1 and w.b.bot == 0 and w.b.posts[-1][1] < 0, "Verkauft, aber das Journal fuehrt die Stuecke fuer immer weiter, der Bot handelt nie wieder")


@fall
def geld_vor_depot():
    """Der Mensch verkauft von Hand. Das Geld ist beim naechsten Durchlauf schon zu sehen, das Depot zeigt den Verkauf 40 s spaeter."""
    w = welt((3, 3, 3, 3, 3))
    d = folge(5)
    tag(w, d[0]); lage(w, "Tag 1")
    n = len(w.b.protokoll)
    w.b.verzug.update(pos=40, bar=0)
    w.uhr(d[1], 600); w.tick(2)
    Uhr.vor(-0.0)
    w.b.mensch_handelt(-w.b.bot)                            # direkt vor dem naechsten Durchlauf
    w.tick(6); lage(w, "Tag 2, alles von Hand verkauft")
    for i in (2, 3):
        tag(w, d[i]); lage(w, f"Tag {i + 1}")
    w.neustart(); w.sperre.unlink(missing_ok=True)
    tag(w, d[4]); lage(w, "Tag 5 nach Neustart, Sperrdatei geloescht (Ziel 50 %)"); ablauf(w, n)
    return urteil(w.journal > 0 and w.b.bot == 0, "Der Bot haelt den Verkauf fuer eine Stoerung und handelt nie wieder")


@fall
def bot_aus_und_abgehoben():
    """Der Bot ist aus. Der Mensch verkauft den ETF in der App und hebt das Geld ab. Danach startet er den Bot wieder."""
    w = welt((3, 3, 3, 3))
    d = folge(4)
    tag(w, d[0]); lage(w, "Tag 1")
    n = len(w.b.protokoll)
    w.uhr(d[1], 700)
    w.b.mensch_handelt(-w.b.bot); w.b.einzahlen(-4000)
    w.neustart()
    for i in (2, 3):
        tag(w, d[i]); lage(w, f"Tag {i + 1}, Bot laeuft wieder")
        w.sperre.unlink(missing_ok=True)
    ablauf(w, n)
    return urteil(w.journal > 0, "Journal behaelt die verkauften Stuecke, der Bot handelt nicht, kein Ausweg in der Doku")


# ------------------------------------------------------------------------------------------------ Absturz, Uhr geht vor, Teilausfuehrung
@fall
def uhr_teil():
    """Absturz direkt nach dem Senden, Uhr des PCs geht 8 s vor, die Order wird nur zum Teil ausgefuehrt."""
    erg = {}
    for vor in (0, 8):
        w = welt((3, 3, 3))
        d = folge(3)
        w.b.uhr = -vor                                      # aus Sicht des PCs ist der Broker 8 s zurueck
        w.b.naechste = ["teil"]
        gestorben = []
        def sterben(wann, m, pfad):
            if wann == "nach" and m == "POST" and not gestorben:
                gestorben.append(1); raise Absturz("nach dem Senden")
        w.b.haken = sterben
        w.uhr(d[0], 560)
        try:
            w.tick()
        except Absturz:
            Uhr.vor(30); w.neustart()
        w.tick(20)
        lage(w, f"[PC geht {vor} s vor] Tag 1")
        ablauf(w)
        tag(w, d[1]); lage(w, f"[PC geht {vor} s vor] Tag 2")
        erg[vor] = (len([1 for _, q, _ in w.b.posts if q > 0]), w.b.bot * w.b.kurs / (w.b.bar + w.b.bot * w.b.kurs), w.b.bot - w.journal)
        w.zu()
    return urteil(erg[8][0] > 1 and erg[8][2] > 0.01, f"(Kauf-Orders, Anteil, Stuecke ausserhalb des Journals): Uhr richtig {erg[0]}, 8 s vor {erg[8]}")


@fall
def stellen_gesenkt():
    """Trading 212 erlaubt fuer den ETF ploetzlich 3 statt 5 Nachkommastellen, kleines Konto. Die Order geht abgerundet noch einmal raus,
    genau danach a) Absturz, b) verlorene Antwort (der Mensch loescht am naechsten Tag die Sperre). Depot und Historie zeigen alles sofort."""
    erg = {}
    for art in ("Absturz", "Antwort verloren"):
        w = welt((3, 3, 3), bar=323.0)
        d = folge(3)
        w.b.stellen, w.b.naechste, gestorben = 3, ["sofort", "sofort"], []
        def sterben(wann, m, pfad):
            if wann == "nach" and m == "POST" and w.b.orders and not gestorben:
                gestorben.append(1); raise Absturz("nach dem zweiten Senden")
        if art == "Absturz":
            w.b.haken = sterben
        else:
            w.b.antwort = [None, "post_timeout_da"]
        w.uhr(d[0], 560)
        try:
            w.tick()
        except Absturz:
            Uhr.vor(30); w.neustart()
        w.tick(20); lage(w, f"[{art}] Tag 1")
        w.sperre.unlink(missing_ok=True)
        tag(w, d[1], n=20); lage(w, f"[{art}] Tag 2"); ablauf(w)
        erg[art] = (len([o for o in w.b.orders if o["quantity"] > 0]), round(w.b.bot * w.b.kurs / (w.b.bar + w.b.bot * w.b.kurs), 3), round(w.b.bot - w.journal, 5))
        w.zu()
    k, _, rest = erg["Absturz"]                              # die verlorene Antwort ist nur die Gegenprobe: Da findet der Client die Order selbst
    return urteil(k > 1 and rest > 0.01, f"(Kaeufe, Anteil, Stuecke ausserhalb des Journals): {erg}")


@fall
def wartet_lange():
    """Handel ausgesetzt: Die Kauf-Order wartet 13 Minuten beim Broker und wird dann ganz ausgefuehrt. Uhr richtig, kein Netzfehler,
    kein Absturz. Historie und Depot zeigen die Ausfuehrung ein paar Sekunden spaeter als die Liste der offenen Orders."""
    erg = {}
    for verzug in (0, 2, 5, 10, 20):
        doppelt = 0
        for i in range(0, 30, SCHRITT):                                 # die Ausfuehrung faellt auf verschiedene Sekunden im Minutentakt
            w = welt((3, 3))
            w.b.naechste = [[(780 + 2 * i, 1, None)]]
            w.b.verzug.update(hist=verzug, pos=verzug, bar=verzug)
            w.uhr(START, 560)
            w.tick(24)
            n = sum(1 for _, q, _ in w.b.posts if q > 0)
            if n > 1:
                doppelt += 1
                if doppelt == 1 and verzug in (5, 20):
                    lage(w, f"[{verzug} s Verzug] 24 Durchlaeufe spaeter"); ablauf(w)
                    tag(w, folge(2)[1]); lage(w, "Tag 2"); sag("    alle Meldungen zu fremden Stuecken:", [m[1:] for m in w.meldungen if "fremd" in m[1]])
            w.zu()
        erg[verzug] = doppelt
    return urteil(any(erg.values()), f"zweiter Kauf am selben Tag, je Verzug in Sekunden: {erg} von 30")


@fall
def verkauf_wartet_lange():
    """Wie wartet_lange, aber ein Teilverkauf (50 % -> 33 %). Depot, Geld und Historie zeigen die Ausfuehrung 10 s spaeter.
    Einmal ohne, einmal mit eigenen Stuecken des Menschen im selben ETF (in eigene_bestaende.json eingetragen)."""
    erg = {}
    for eigene in (0.0, 5.0):
        doppelt, falsch = [], []
        for i in range(0, 30, SCHRITT):
            w = welt((3, 2, 2))
            d = folge(3)
            if eigene:
                w.b.mensch, w.b.einstand = eigene, 1500.0; w.b._stand()
                (w.ordner / "eigene_bestaende.json").write_text(json.dumps({TK: eigene}), encoding="utf-8")
            tag(w, d[0])
            w.b.naechste = [[(780 + 2 * i, 1, None)]]
            w.b.verzug.update(hist=10, pos=10, bar=10)
            n, m = len(w.b.protokoll), len(w.meldungen)
            w.uhr(d[1], 560); w.tick(30)
            if len([q for _, q, _ in w.b.posts if q < 0]) > 1:
                doppelt.append(i)
            if any("von Hand verkauft" in t for _, t, _ in w.meldungen[m:]):
                falsch.append(i)
            if (doppelt, falsch) in (([i], []), ([], [i])):
                lage(w, f"[eigene {eigene:g}] Tag 2 (Ziel 33,3 %)"); ablauf(w, n)
                tag(w, d[2]); lage(w, f"[eigene {eigene:g}] Tag 3 (Ziel 33,3 %)")
            w.zu()
        erg[eigene] = (len(doppelt), len(falsch))
    return urteil(any(x for a in erg.values() for x in a), f"je 30 Faelle, (zweimal verkauft, falsch als „von Hand verkauft“ gebucht und gesperrt): {erg}")


@fall
def verkauf_alles_wartet_lange():
    """Wie wartet_lange, aber alles wird verkauft (Ziel 0). Das Geld ist sofort zu sehen, Depot und Historie 100 s spaeter. Kein Mensch greift ein.
    Danach ist das Ziel wieder 50 %. (Mit 20 s Verzug tritt es nicht auf.)"""
    haengt, geloest = [], []
    for i in range(0, 30, SCHRITT):
        w = welt((3, 0, 3, 3, 3, 3))
        d = folge(6)
        tag(w, d[0])
        w.b.naechste = [[(780 + 2 * i, 1, None)]]
        w.b.verzug.update(hist=100, pos=100, bar=0)
        n = len(w.b.protokoll)
        w.uhr(d[1], 560); w.tick(30)
        w.b.verzug.update(hist=0, pos=0, bar=0)
        for x in d[2:5]:
            tag(w, x)
        if w.b.bot == 0 and w.journal > 0:
            haengt.append(i)
            if len(haengt) == 1:
                lage(w, "Tag 5 (Ziel 50 %)"); ablauf(w, n)
            w.neustart(); tag(w, d[5])
            if w.journal == 0 or w.b.bot > 0:
                geloest.append(i)
                if len(geloest) == 1:
                    lage(w, "Tag 6 nach Neustart")
        w.zu()
    return urteil(bool(haengt), f"Bot haengt in {len(haengt)} von 30 Faellen tagelang mit „Bestand unklar“, ein Neustart loest es in {len(geloest)} davon")


@fall
def id_historie_spaet():
    """Order-ID bekannt, Teilausfuehrung mit Storno, die Historie zeigt die Order erst nach mehr als 10 Minuten."""
    w = welt((3, 3))
    d = folge(2)
    w.b.naechste = ["teil"]
    w.b.verzug["hist"] = 1200
    w.uhr(d[0], 560)
    w.tick(30); lage(w, "Tag 1"); ablauf(w)
    return urteil(len(w.b.posts) > 1, f"{len(w.b.posts)} Kauf-Orders, obwohl der Bestand nach der ersten schon gestiegen war")


@fall
def sperre_geloescht():
    """Antwort verloren, Teilausfuehrung, nicht in der Historie zu finden (Uhr des PCs 200 s vor). Der Mensch tut, was die Doku sagt."""
    w = welt((3, 3, 3))
    d = folge(3)
    w.b.uhr = -200                                          # so findet auch der Client die Order nicht (Fenster 120 s)
    w.b.naechste, w.b.antwort = ["teil"], ["post_timeout_da"]
    w.uhr(d[0], 560)
    w.tick(20); lage(w, "Tag 1")
    sag("   Mensch sieht nach und loescht data/order_unklar.json, wie es in etf-modus.md steht")
    w.sperre.unlink(missing_ok=True)
    w.tick(20); lage(w, "danach"); ablauf(w)
    return urteil(w.b.bot - w.journal > 0.01, f"Bot kauft noch einmal voll, {w.b.bot - w.journal:g} Stueck stehen nicht im Journal")


@fall
def erinnerung_falsch():
    """Bot haelt schon Stuecke. Ein Nachkauf bleibt unklar und wurde zum Teil ausgefuehrt (Uhr 8 s vor, Antwort verloren, Netz kurz weg).
    Nach 6 Stunden kommt die Erinnerung. Stimmt, was sie sagt?"""
    w = welt((1, 3, 3))
    d = folge(3)
    w.b.uhr = -8
    tag(w, d[0]); lage(w, "Tag 1 (Ziel 16,7 %)")
    n, m = len(w.b.protokoll), len(w.meldungen)
    w.b.naechste, w.b.antwort = ["teil"], ["post_timeout_da"]
    def aussetzer(pfad):                                    # direkt nach dem Senden ist das Netz 20 s weg, der Client kann nicht nachsehen
        if w.b.posts and w.b.posts[-1][2] == "post_timeout_da" and Rechner.wahr() - w.b.posts[-1][0] < 40:
            return httpx.Response(502, text="x")
    w.b.get_antwort = aussetzer
    w.uhr(d[1], 560); w.tick(12)
    lage(w, "Tag 2, Nachkauf unklar, zum Teil ausgefuehrt")
    for minute in range(600, 1000, 20):
        w.uhr(d[1], minute); w.tick(1)
    texte = [x for _, t, x in w.meldungen[m:] if "gesperrt" in t]
    sag("   Erinnerung:", texte)
    zuviel = w.b.bot - w.journal
    sag(f"   In Wirklichkeit liegen {w.b.bot:g} Stueck beim Broker, das Journal kennt {w.journal:g}: {zuviel:g} unbekannt")
    if w.sperre.exists():
        w.sperre.unlink()
    tag(w, d[2]); lage(w, "Tag 3, der Mensch hat order_unklar.json geloescht wie verlangt"); ablauf(w, n)
    return urteil(zuviel > 0.01 and any("keine unbekannte Position" in x for x in texte), "Die Erinnerung behauptet, es sei keine unbekannte Position zu sehen")


@fall
def unbekannt_still():
    """Beim Broker liegen Stuecke des ETF, das Journal hat dazu keinen Eintrag. Kommt eine Meldung?"""
    w = welt((3, 3, 0, 0))
    d = folge(4)
    w.b.bot = 3.0; w.b.einstand = 1500.0; w.b._stand()      # z. B. nach einem vergessenen Kauf oder mit neuem data-Ordner
    for i in range(4):
        tag(w, d[i]); lage(w, f"Tag {i + 1}")
    sag("   Meldungen:", [(t, x[:110]) for _, t, x in w.meldungen])
    gemeldet = {berlin(t).date() for t, _, text in w.meldungen if f"liegen 3 Stück {TK}" in text}
    return urteil(gemeldet != set(d), f"gemeldet nur an {sorted(map(str, gemeldet))}, nicht an jedem der vier Tage")


# ------------------------------------------------------------------------------------------------ Kill-Switch
@fall
def kill_teil():
    """Kill-Switch, waehrend ein TEILverkauf beim Broker wartet (Volatilitaetsunterbrechung)."""
    w = welt((3, 1))
    d = folge(2)
    tag(w, d[0]); lage(w, "Tag 1")
    n = len(w.b.protokoll)
    w.b.naechste = ["nie"]
    w.uhr(d[1], 560); w.tick(3); lage(w, "Tag 2, Teilverkauf wartet")
    r = w.e.kill()
    sag("   Kill-Switch meldet:", r)
    o = w.b.offen()[0]
    Uhr.vor(600); w.b.fuelle(o, 1)
    lage(w, "nach dem Kill, der Teilverkauf ist inzwischen ausgefuehrt"); ablauf(w, n)
    rest = w.b.bot * w.b.kurs
    return urteil(rest > 100, f"{w.b.bot:g} Stueck ({rest:.0f} €) liegen noch, dafuer gab es nie einen Verkauf. Meldung: {r['errors']}")


@fall
def kill_halb():
    """Ein Mensch verkauft in der App genau die Haelfte. Der Bot bucht das richtig. Spaeter wird der Kill-Switch gedrueckt."""
    w = welt((3, 3, 3))
    d = folge(3)
    w.b.stellen = 4
    w.s["etf_einsatz_pct"] = 50.0
    tag(w, d[0]); lage(w, "Tag 1")
    w.uhr(d[1], 540); w.tick(2)
    # gerade Stueckzahl, damit die Haelfte aufgeht (in der App: Schieberegler auf 50 %)
    haelfte = round(w.b.bot / 2, 5)
    w.b.mensch_handelt(-haelfte)
    w.tick(6); lage(w, "Tag 2, Mensch hat die Haelfte verkauft")
    n = len(w.b.protokoll)
    r = w.e.kill()
    sag("   Kill-Switch meldet:", r)
    Uhr.vor(600); lage(w, "10 Minuten nach dem Kill"); ablauf(w, n)
    return urteil(w.b.bot * w.b.kurs > 1 and not r["errors"], f"{w.b.bot:g} Stueck ({w.b.bot * w.b.kurs:.0f} €) liegen noch, Verkaufs-Orders des Kill-Switch: "
                  f"{sum(1 for z in w.b.protokoll[n:] if 'POST' in z)}. Meldung: {r}")


@fall
def kill_spaet_eigene():
    """Der Mensch haelt eigene Stuecke im selben ETF (bestaetigt in eigene_bestaende.json). Kill-Switch, die Verkaufs-Order wird erst
    nach 60 s ausgefuehrt, oder der Kill kommt abends und sie wartet bis zur naechsten Eroeffnung. Danach startet der Mensch den Bot wieder."""
    erg = {}
    for eigene, abends in ((0.0, False), (5.0, False), (5.0, True)):
        w = welt((3, 3, 3, 0))
        d = folge(4)
        if eigene:
            w.b.mensch, w.b.einstand = eigene, 1500.0; w.b._stand()
            (w.ordner / "eigene_bestaende.json").write_text(json.dumps({TK: eigene}), encoding="utf-8")
        tag(w, d[0]); lage(w, f"[eigene {eigene:g}] Tag 1")
        n = len(w.b.protokoll)
        if not abends:
            w.b.naechste = [[(60, 1, None)]]
        w.uhr(d[1], 1200 if abends else 560)
        r = w.e.kill()
        sag("   Kill-Switch meldet:", r)
        Uhr.vor(14 * 3600 if abends else 600); lage(w, "nach dem Kill, alles vom Bot ist verkauft")
        w.neustart()
        tag(w, d[2]); lage(w, "Tag 3, Bot laeuft wieder")
        if w.sperre.exists():
            w.sperre.unlink()
        tag(w, d[3]); lage(w, "Tag 4, Ziel 0"); ablauf(w, n)
        erg[f"eigene {eigene:g}, Kill {'abends' if abends else 'tagsueber'}"] = round(eigene - w.b.mensch, 5)
        w.zu()
    return urteil(any(x > 0.01 for x in erg.values()), f"verkaufte Stuecke, die dem Menschen gehoeren: {erg}")


@fall
def kill_teil_eigene():
    """Ein Teilverkauf des Bots ist gerade ausgefuehrt, Depot und Historie zeigen es 25 s spaeter. Genau dann kommt der Kill-Switch.
    Einmal ohne, einmal mit eigenen Stuecken des Menschen im selben ETF (in eigene_bestaende.json eingetragen)."""
    erg = {}
    for eigene in (0.0, 5.0):
        w = welt((3, 1))
        d = folge(2)
        if eigene:
            w.b.mensch, w.b.einstand = eigene, 1500.0; w.b._stand()
            (w.ordner / "eigene_bestaende.json").write_text(json.dumps({TK: eigene}), encoding="utf-8")
        tag(w, d[0])
        n = len(w.b.protokoll)
        w.b.verzug.update(pos=25, hist=25, bar=25)
        faden = []
        def druecken(wann, m, pfad):
            if wann == "nach" and m == "POST" and not faden:
                faden.append(w.kill_im_anderen_thread())
        w.b.haken = druecken
        w.uhr(d[1], 560); w.tick(1, pause=0)                # pause=0: die Uhr laeuft nur weiter, wenn der Kill-Switch wartet
        faden[0].join()
        sag("   Kill-Switch meldet:", w.kills[-1][1])
        w.b.haken = lambda *a: None
        Uhr.vor(600); lage(w, f"[eigene {eigene:g}] 10 Minuten nach dem Kill"); ablauf(w, n)
        erg[eigene] = (round(w.b.bot, 5), round(eigene - w.b.mensch, 5))
        w.zu()
    return urteil(erg[5.0][1] > 0.01 or erg[0.0][0] > 0.01, f"(Rest des Bots, zu viel verkaufte Stuecke des Menschen): {erg}")


@fall
def hand_datei_berichtigt():
    """Der Mensch haelt eigene Stuecke im selben ETF (eingetragen) und verkauft sie alle, dazu die Haelfte derer des Bots. Er berichtigt
    danach data/eigene_bestaende.json, einmal loescht er auch die Sperrdatei, einmal nicht. Spaeter verkauft er noch ein wenig vom Bot.
    Jeder Verkauf darf nur einmal zaehlen, und nur so weit, wie im Depot etwas fehlt."""
    erg, doppelt = {}, []
    for loeschen in (True, False):
        w = welt((3, 3, 3, 3))
        d, eigene, datei = folge(3), 9.0, w.ordner / "eigene_bestaende.json"

        def eintragen(zahl):
            datei.write_text(json.dumps(zahl), encoding="utf-8")
            os.utime(datei, (time.time(), time.time()))     # gespeichert nach der virtuellen Uhr
        w.b.mensch, w.b.einstand = eigene, 1500.0; w.b._stand()
        w.uhr(d[0], 550); eintragen({TK: eigene})
        tag(w, d[0]); lage(w, f"[Sperrdatei {'geloescht' if loeschen else 'bleibt'}] Tag 1")
        n = len(w.b.protokoll)
        w.uhr(d[1], 560); w.tick(2)
        w.b.mensch_handelt(-round(eigene + w.b.bot / 2, 5))
        w.tick(14); lage(w, "Tag 2, eigene und die Haelfte des Bots verkauft")
        eintragen({})
        if loeschen:
            w.sperre.unlink()
        w.tick(6); lage(w, "Tag 2, Datei berichtigt")
        zuerst = round(w.b.bot - w.journal, 5)
        w.uhr(d[1], 640); w.tick(1)
        w.b.mensch_handelt(-round(w.b.bot / 10, 5))
        w.tick(14); lage(w, "Tag 2, noch ein Zehntel vom Bot verkauft"); ablauf(w, n)
        erg["mit Loeschen" if loeschen else "nur Datei"] = (zuerst, round(w.b.bot - w.journal, 5))
        nummern = [t["t212_exit_order_id"] for t in w.e.journal.get_trades(limit=50) if t["t212_exit_order_id"]]
        doppelt += [nr for nr in set(nummern) if nummern.count(nr) > 1 or "," in nr]
        w.zu()
    return urteil(any(abs(x) > 0.001 for paar in erg.values() for x in paar) or doppelt,
                  f"(Bot besitzt minus Journal, nach dem ersten und zweiten Verkauf): {erg}, doppelt gezaehlte Orders: {doppelt}")


@fall
def antwort_gilt_fuer_das_depot_von_da():
    """Dem Bot fehlen Stuecke, er hat gefragt, und der Mensch antwortet. Bevor der Bot die Antwort liest (Programm aus, Trading 212 nicht
    erreichbar), handelt der Mensch noch einmal. Die Antwort gilt nur fuer das Depot, zu dem gefragt war. Vorher trug der Bot auch die neue
    Fehlmenge aus, „wie freigegeben“: Er vergass eigene Stuecke, oder er hielt ein neues des Menschen fuer seins."""
    schlimm = []
    for name, vorher, eigene, danach, am_ende in (      # verkauft (eigene, vom Bot), so viele traegt er ein, handelt er danach, hat er am Ende
            ("verkauft noch einmal eigene", (2.0, 0.0), 3.0, -1.0, 2.0),
            ("verkauft noch einmal genauso viele", (2.0, 0.0), 3.0, -2.0, 1.0),
            ("kauft danach fuer sich", (0.0, 1.0), 5.0, 0.4, 5.4),
            ("handelt nicht mehr", (5.0, 1.0), 0.0, 0.0, 0.0)):
        for aus in (False, True):                           # aus: Das Programm wird dazwischen neu gestartet
            w, d = welt((3,)), folge(3)
            w.b.mensch, w.b.einstand = 5.0, 1500.0; w.b._stand()
            w.uhr(d[0], 550); eigene_eintragen(w, 5.0)
            tag(w, d[0])
            w.uhr(d[1], 700)
            w.b.mensch_handelt(-sum(vorher)); w.b.einzahlen(-1500.0 * sum(vorher))      # das Geld hebt er ab, sonst kaufte der Bot davon nach
            if vorher[0] < 5.0 and vorher[1]:               # welche es waren, weiss nur er: Diese gehoerten dem Bot
                w.b.mensch, w.b.bot = 5.0 - vorher[0], w.b.bot - vorher[1]
            w.tick(14)
            gefragt = w.sperre.exists()
            eigene_eintragen(w, eigene); w.sperre.unlink(missing_ok=True)      # seine Antwort
            w.b.genommen = 0.0                              # was er ab jetzt kauft, gehoert ihm
            if danach:
                w.b.mensch_handelt(danach); w.b.einzahlen(1500.0 * danach)
            if aus:
                w.neustart()
            w.tick(5); lage(w, f"[{name}] 5 Minuten nach der Antwort")
            falsch = abs(w.b.bot - w.journal) > 1e-6 and not (vorher[1] and danach)      # dort steht der Verkauf noch aus, bis er wieder antwortet
            w.tick(12)
            noch_einmal = w.sperre.exists()
            if noch_einmal:                                 # zweite Frage: Er traegt ein, was ihm jetzt gehoert, und loescht die Datei
                eigene_eintragen(w, am_ende); w.sperre.unlink()
                w.tick(5)
            tag(w, d[2]); lage(w, "am naechsten Tag"); ablauf(w)
            if not gefragt or falsch or noch_einmal != bool(danach) or abs(w.b.mensch - am_ende) > 1e-6 or not passt(w):
                schlimm.append(f"{name}{', Neustart' if aus else ''}: gefragt {gefragt}, noch einmal {noch_einmal}, Bot {w.b.bot:g}, "
                               f"Journal {w.journal:g}, Mensch {w.b.mensch:g} (soll {am_ende:g}){', zwischendurch falsch' if falsch else ''}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 8: {schlimm}")


# ------------------------------------------------------------------------------------------------ Antwort auf eine Order verloren
def eigene_eintragen(w, stueck):
    datei = w.ordner / "eigene_bestaende.json"
    datei.write_text(json.dumps({TK: stueck}), encoding="utf-8")
    os.utime(datei, (time.time(), time.time()))             # gespeichert nach der virtuellen Uhr


@fall
def eigene_datei_geloescht():
    """Ein Mensch haelt 2 eigene Stuecke im selben ETF (eingetragen). Er verkauft sie und loescht data/eigene_bestaende.json, statt {} zu
    speichern. Am naechsten Tag verkauft er ein halbes Stueck des Bots. Vorher hielt der Bot auch den ersten Verkauf fuer einen seiner Stuecke:
    Er trug 2,5 aus statt 0,5, und der Kill-Switch liess 2 Stueck liegen, ohne es zu sagen."""
    erg = {}
    for wie in ("geloescht", "leer"):
        for aus in (False, True):                           # aus: Das Programm laeuft gerade nicht, waehrend er das tut
            w, d = welt((3,)), folge(3)
            w.b.mensch, w.b.einstand = 2.0, 1500.0; w.b._stand()
            w.uhr(d[0], 550); eigene_eintragen(w, 2.0)
            tag(w, d[0])
            w.uhr(d[1], 700)
            w.b.mensch_handelt(-2.0); w.b.einzahlen(-3000.0)      # das Geld hebt er ab, sonst kaufte der Bot davon nach
            if wie == "geloescht":
                (w.ordner / "eigene_bestaende.json").unlink()
            else:
                eigene_eintragen(w, 0.0)
            if aus:
                w.neustart()
            w.tick(4)
            w.uhr(d[2], 700); w.tick(2)
            w.b.mensch_handelt(-0.5); w.b.einzahlen(-750.0)
            w.tick(14); lage(w, f"[Datei {wie}, Programm aus: {aus}] ein halbes Stueck des Bots verkauft")
            vergessen = round(w.b.bot - w.journal, 5)
            r = w.e.kill(); sag("   ", r)
            erg[f"{wie}{', Programm aus' if aus else ''}"] = (vergessen, round(w.b.bot, 5), len(r["errors"]))
            w.zu()
    return urteil(any(x != (0.0, 0.0, 0) for x in erg.values()), f"(im Journal vergessen, nach dem Kill-Switch noch da, Fehler): {erg}")


@fall
def antwort_gilt_nur_fuer_die_gefragte_menge():
    """Ein Mensch hat seine Stuecke und einen Teil der des Bots verkauft und gibt das frei. Gleich danach kauft er wieder welche, traegt sie ein und
    verkauft sie noch einmal. Jetzt liegt im Depot dieselbe Zahl wie bei der Frage, in der Datei stehen aber noch seine neuen. Austragen darf der
    Bot hoechstens, was zur Frage fehlte. Sonst muss er noch einmal fragen."""
    schlimm = []
    for neu in (0.3, 1.0, 2.5):                             # so viele kauft und verkauft er nach der Freigabe. Vorher hatte er zwei
        for wieder in (1, 2, 6):                            # so viele Durchlaeufe spaeter verkauft er sie wieder
            w, d = welt((3,), bar=20000.0), folge(4)
            w.b.mensch, w.b.einstand = 2.0, 1500.0; w.b._stand()
            w.uhr(d[0], 550); eigene_eintragen(w, 2.0)
            tag(w, d[0])
            w.uhr(d[1], 560)
            w.b.mensch_handelt(-2.5)                        # seine zwei und ein halbes des Bots
            w.tick(14); lage(w, "Tag 2")
            gefragt = w.sperre.exists()
            w.uhr(d[1], 1030); eigene_eintragen(w, 0.0); w.sperre.unlink(missing_ok=True)
            w.uhr(d[2], 540); w.tick(1)
            w.b.mensch_handelt(neu); eigene_eintragen(w, neu)
            w.tick(wieder)
            w.b.mensch_handelt(-neu)
            w.tick(16); lage(w, f"Tag 3, {neu:g} Stueck, wieder verkauft nach {wieder}")
            w.uhr(d[2], 1030); eigene_eintragen(w, 0.0); w.sperre.unlink(missing_ok=True)
            tag(w, d[3], n=14); lage(w, "Tag 4"); ablauf(w)
            if not gefragt or not passt(w) or w.b.bot < 1 or w.b.mensch > 1e-6:
                schlimm.append(f"{neu:g} Stueck, wieder verkauft nach {wieder} Durchlaeufen: Bot {w.b.bot:g}, Journal {w.journal:g}, "
                               f"Mensch {w.b.mensch:g}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 9: {schlimm}")


@fall
def ohne_antwort_dann_hand():
    """Der Bot verkauft einen Teil, die Antwort geht verloren. Er bucht ihn nach dem Bestand, ohne Order-ID. Am naechsten Tag verkauft
    der Mensch Stuecke des Bots. Nur die duerfen als Verkauf von Hand zaehlen, nicht noch einmal der des Bots."""
    erg = {}
    for hist in (0, 40, 7200):                              # so spaet zeigt die Historie eine Order (Sekunden)
        w = welt((3, 2, 2))
        d = folge(3)
        w.b.verzug["hist"] = hist
        tag(w, d[0])
        w.b.p = {"post_504_da": 1.0}
        tag(w, d[1]); lage(w, f"[Historie {hist} s spaeter] Tag 2, eigener Verkauf ohne Antwort")
        w.b.p = {}
        w.uhr(d[2], 560); w.tick(2)
        n = len(w.b.protokoll)
        w.b.mensch_handelt(-round(w.b.bot / 4, 5))
        w.tick(8 + hist // 60); lage(w, "Tag 3, ein Viertel von Hand verkauft"); ablauf(w, n)
        erg[hist] = (round(w.b.bot - w.journal, 5), sum("von Hand" in t for _, t, _ in w.meldungen))
        w.zu()
    return urteil(any(x != (0.0, 1) for x in erg.values()), f"Verzug der Historie: (Bot besitzt minus Journal, Meldungen dazu): {erg}")


@fall
def kill_nach_kauf_ohne_antwort():
    """Ein Kauf geht ohne Antwort durch, die Historie zeigt ihn 30 s spaeter. Er wird nach dem Bestand gebucht. Dann Kill-Switch, dessen
    Verkauf nie ankommt.
    Der Bot darf den Kauf dann nicht als Bewegung von jemand anderem verrechnen und Stuecke austragen, die noch da sind."""
    w = welt((1, 3, 3))
    d = folge(2)
    tag(w, d[0])
    w.b.p, w.b.verzug["hist"] = {"post_timeout_da": 1.0}, 30
    w.uhr(d[1], 560); w.tick(1); w.tick(1, pause=0); lage(w, "Tag 2, Kauf ohne Antwort gebucht")
    n = len(w.b.protokoll)
    w.b.p = {"post_timeout_weg": 1.0}
    r = w.e.kill()
    sag("   Kill-Switch meldet:", r)
    w.b.p = {}
    vorher = w.b.bot
    w.e._stop_event.clear(); w.e._pause_event.set()         # der Bot laeuft wieder an, kauft aber nichts
    w.tick(20); lage(w, "20 Minuten spaeter"); ablauf(w, n)
    return urteil(abs(w.b.bot - w.journal) > 1e-6 or w.b.bot != vorher, f"Bot besitzt {w.b.bot:g}, Journal {w.journal:g}")


@fall
def teilverkauf_ohne_beleg():
    """Verkauf ohne Antwort, nur zum Teil ausgefuehrt, die Historie zeigt stundenlang nichts. Zugleich kauft der Mensch denselben ETF
    und traegt es erst spaeter ein. Der Bestand allein sagt dann nicht, wie viel verkauft wurde: Der Bot muss warten."""
    w = welt((3, 0, 0, 0))
    d = folge(3)
    w.b.mensch, w.b.einstand = 2.0, 1500.0; w.b._stand()
    w.uhr(d[0], 550); eigene_eintragen(w, 2.0)
    tag(w, d[0]); lage(w, "Tag 1")
    n = len(w.b.protokoll)
    w.b.verzug["hist"] = 6 * 3600
    w.b.naechste, w.b.p = [[(0.5, 0.55, "CANCELLED")]], {"post_ohne_id": 1.0}
    w.uhr(d[1], 560); w.tick(3)
    w.b.p = {}
    w.b.mensch_handelt(1.0)
    w.tick(40); lage(w, "Tag 2, 40 Minuten spaeter")
    zuviel = [q for _, q, _ in w.b.posts if q < 0][1:]
    eigene_eintragen(w, 3.0)
    w.b.verzug["hist"] = 0
    tag(w, d[2], n=20); lage(w, "Tag 3"); ablauf(w, n)
    return urteil(zuviel or w.b.bot > 1e-6 or abs(w.b.mensch - 3.0) > 1e-6 or w.journal > 1e-6,
                  f"zweiter Verkauf vor dem Beleg: {zuviel}, am Ende Bot {w.b.bot:g}, Mensch {w.b.mensch:g} (soll 3), Journal {w.journal:g}")


# ------------------------------------------------------------------------------------------------ Uhr, Reste, Platte
@fall
def uhr_geht_falsch():
    """Die Uhr des Rechners geht 10 Minuten vor oder nach. Eine Order ohne Antwort waere dann nicht wiederzufinden, und das
    Handelsfenster stimmt nicht: Der Bot muss es melden, darf nicht handeln und macht weiter, sobald die Uhr stimmt."""
    schlimm = {}
    for versatz in (-600, 600):
        w = welt((3, 3))
        d = folge(2)
        Rechner.verstellen(versatz)
        tag(w, d[0], minute=600); lage(w, f"[Uhr {versatz:+d} s] Tag 1")
        meldung = [t for _, t, _ in w.meldungen if "Uhr" in t]
        vorher = len(w.b.posts)
        Rechner.verstellen(-versatz)
        tag(w, d[1]); lage(w, "Tag 2, Uhr richtig")
        schlimm[versatz] = (vorher, len(meldung), len(w.b.posts))
        w.zu()
    return urteil(any(x != (0, 1, 1) for x in schlimm.values()), f"(Orders mit falscher Uhr, Meldungen, Orders danach): {schlimm}")


@fall
def kill_bei_falscher_uhr():
    """Die Uhr des Rechners geht eine Stunde falsch. Der Bot handelt dann nicht, der Kill-Switch verkauft aber. a) Seine Order wird ausgefuehrt,
    nur die Antwort fehlt: Er muss sie in der Historie wiederfinden. b) Sie kommt nie an, und ein Mensch hat eine Viertelstunde davor denselben
    ETF gekauft, ohne es einzutragen: Das darf nicht als Verkauf des Bots zaehlen, auch wenn die Uhr inzwischen richtig geht."""
    schlimm = []
    for versatz in (-3600, 3600):
        for angekommen in (True, False):
            w, d = welt((3, 3, 3)), folge(3)
            tag(w, d[0])
            hatte = w.b.bot
            w.uhr(d[1], 600)
            Rechner.verstellen(versatz)
            w.tick(2)
            if not angekommen:
                w.b.mensch_handelt(0.4)
            Uhr.vor(900)
            w.b.antwort = ["post_504_da" if angekommen else "post_504_weg"]
            r = w.e.kill()
            Rechner.verstellen(-versatz)
            w.neustart()
            w.e._pause_event.set()
            tag(w, d[2], n=12)
            lage(w, f"[Uhr {versatz:+d} s, Order {'angekommen' if angekommen else 'verloren'}]"); sag("   ", r)
            gut = (w.b.bot <= 1e-6 and not r["errors"]) if angekommen else (w.b.bot == hatte and r["errors"])
            if not gut or abs(w.b.bot - w.journal) > 1e-6:
                schlimm.append(f"Uhr {versatz:+d} s, Order {'angekommen' if angekommen else 'verloren'}: Bot {w.b.bot:g} (vorher {hatte:g}), Journal {w.journal:g}, {r}")
            w.zu()
    return urteil(schlimm, f"{schlimm}")


@fall
def kill_bei_verstellter_uhr():
    """Die Uhr des Rechners geht Tage falsch, der Kill-Switch verkauft, und seine Order kommt nie an. Danach wird die Uhr gestellt. Ob die Order
    noch auftauchen kann, zaehlt nach der Zeit bei Trading 212: am selben Tag ja, am naechsten Handelstag nicht mehr. Vorher zaehlte die Uhr des
    Rechners. Ging sie fuenf Tage vor, ruhte der Bot fuenf Tage laenger, ohne etwas zu sagen. Ging sie nach, entschied er noch am selben Tag."""
    schlimm = []
    for tage in (-5, -2, 2, 5):
        for neustart in (True, False):
            w, d = welt((3, 3, 3, 3)), folge(3)
            tag(w, d[0])
            hatte = w.b.bot
            w.uhr(d[1], 600)
            Rechner.verstellen(tage * 86400)
            w.tick(2)
            w.b.antwort = ["post_504_weg"]
            r = w.e.kill()
            Rechner.verstellen(-tage * 86400)
            if neustart:
                w.neustart()
            else:
                w.e._stop_event.clear()
            w.e._pause_event.set()                          # nur klaeren, nichts Neues kaufen
            w.tick(30)
            am_tag = bool(w.zustand.get("notverkauf"))
            tag(w, d[2], n=14)
            danach = bool(w.zustand.get("notverkauf"))
            name = f"Uhr {tage:+d} Tage, {'Neustart' if neustart else 'ohne Neustart'}"
            lage(w, name); sag("   ", r)
            if not hatte or w.b.bot != hatte or w.journal != hatte or not r["errors"] or not am_tag or danach:
                schlimm.append(f"{name}: Bot {w.b.bot:g} (vorher {hatte:g}), Journal {w.journal:g}, am selben Tag noch offen {am_tag}, am naechsten Handelstag {danach}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 8: {schlimm}")


@fall
def rest_unter_einem_euro():
    """Im Depot fehlen 0,0005 Stueck (75 Cent), etwa vom Runden, und das sind mehr als 0,2 % vom Bestand. Dafuer darf der Bot
    niemanden fragen und nicht aufhoeren zu kaufen: Er traegt den Rest aus."""
    w = welt((3, 3, 3), bar=100.0)
    d = folge(2)
    tag(w, d[0])
    w.b._buche(-0.0005, 1500.0, "bot"); w.b._stand()
    tag(w, d[1], n=14); lage(w, "Tag 2")
    return urteil(w.sperre.exists() or abs(w.b.bot - w.journal) > 1e-6, f"Kaufsperre {w.sperre.exists()}, Bot {w.b.bot:g}, Journal {w.journal:g}")


@fall
def sperre_ohne_datei():
    """Die Platte ist voll, als der Bot Kaeufe sperrt (unbekannte Stuecke im Depot). Ohne Datei koennte niemand die Sperre
    freigeben. Sobald wieder Platz ist, muss sie da sein."""
    w = welt((1, 1, 1))
    d = folge(2)
    tag(w, d[0])
    voll, echt = [True], p.state_file.schreiben

    def schreiben(pfad, daten, mit_sicherung=True):
        if voll[0] and pathlib.Path(pfad).name == "order_unklar.json":
            raise OSError(28, "No space left on device")
        return echt(pfad, daten, mit_sicherung)
    p.state_file.schreiben = schreiben
    try:
        w.b.mensch_handelt(1.0)
        w.tick(4); waehrend = (w.sperre.exists(), w.e._order_unklar_lesen() is not None)
        voll[0] = False
        w.tick(1); lage(w, "wieder Platz")
        danach = w.sperre.exists()
        w.sperre.unlink(missing_ok=True); eigene_eintragen(w, 1.0)
        w.tick(1); frei = w.e._order_unklar_lesen() is None
    finally:
        p.state_file.schreiben = echt
    return urteil(waehrend != (False, True) or not danach or not frei, f"(Datei, Sperre) bei voller Platte {waehrend}, danach Datei {danach}, frei {frei}")


@fall
def kill_wartet_lange():
    """Eine Kauf-Order wartet seit 12 Minuten (Handel ausgesetzt). Kill-Switch: Das Storno kommt zu spaet, die Order wird gerade
    ausgefuehrt. Depot und Historie zeigen das 8 s spaeter."""
    w = welt((3,))
    w.b.naechste = ["nie"]
    w.uhr(START, 560); w.tick(13)
    lage(w, "Kauf wartet seit gut 12 Minuten")
    n = len(w.b.protokoll)
    w.b.verzug.update(pos=8, hist=8, bar=8)
    w.b.p = {"del_zu_spaet": 1.0}
    r = w.e.kill()
    sag("   Kill-Switch meldet:", r)
    Uhr.vor(600); lage(w, "10 Minuten nach dem Kill"); ablauf(w, n)
    return urteil(w.b.bot > 0 and not r["errors"], f"{w.b.bot:g} Stueck ({w.b.bot * w.b.kurs:.0f} €) liegen beim Broker, Journal {w.journal:g}, gemeldet: {r}")


@fall
def kill_teilausfuehrung():
    """Die Verkaufs-Order des Kill-Switch wird nur zum Teil ausgefuehrt, der Broker storniert den Rest."""
    w = welt((3,))
    tag(w, START); lage(w, "Tag 1")
    n = len(w.b.protokoll)
    w.b.naechste = [[(0.6, 0.7, "CANCELLED")]]              # 70 % ausgefuehrt, Rest sofort storniert
    r = w.e.kill()
    sag("   Kill-Switch meldet:", r)
    Uhr.vor(600); lage(w, "10 Minuten nach dem Kill"); ablauf(w, n)
    return urteil(w.b.bot * w.b.kurs > 100 and not r["errors"], f"{w.b.bot:g} Stueck liegen noch, Journal {w.journal:g}, gemeldet: {r}")


@fall
def kill_kaputte_absicht():
    """data/etf_modus.json ist lesbar, aber die Absicht darin ist unvollstaendig (von Hand bearbeitet, andere Version)."""
    erg = {}
    for modus in ("etf", "swing"):
        w = welt((3,))
        tag(w, START)
        w.s["strategy_mode"] = modus
        (w.ordner / "etf_modus.json").write_text(json.dumps({**w.zustand, "absicht": {"ticker": TK}}), encoding="utf-8")
        w.neustart()
        try:
            r = w.e.kill()
        except Exception as exc:
            r = f"ABGEBROCHEN {type(exc).__name__}: {exc}"
        erg[modus] = (r, w.b.bot)
        sag("  ", modus, r, "Bestand danach", w.b.bot)
        w.zu()
    return urteil(any(isinstance(r, str) and q > 0 for r, q in erg.values()), "Kill-Switch bricht ab, bevor er verkauft")


# ------------------------------------------------------------------------------------------------ Moduswechsel
@fall
def modus_von_hand():
    """ETF-Stuecke im Swing-Modus von Hand verkaufen, wie es die Meldung „ohne Verwaltung“ und die Doku empfehlen."""
    w = welt((3, 3, 3, 3, 3, 3), swing_max_open_positions=1)
    d = folge(6)
    tag(w, d[0]); lage(w, "Tag 1 (etf)")
    w.s["strategy_mode"] = "swing"
    tag(w, d[1], n=3); lage(w, "Tag 2 (swing)")
    w.b.mensch_handelt(-w.b.bot)
    for i in (2, 3):
        tag(w, d[i], n=6); lage(w, f"Tag {i + 1} (swing), Stuecke sind verkauft")
    warn = [f"{datetime.fromtimestamp(t, p.BERLIN):%d.%m.}" for t, ti, _ in w.meldungen if "ohne Verwaltung" in ti]
    offen = len(w.e.journal.get_all_open_trades())
    sag("   Warnung „ohne Verwaltung“ am:", warn, "| offene Eintraege im Journal:", offen, "| swing_max_open_positions:", w.s["swing_max_open_positions"])
    # Zurueck auf etf. Inzwischen hat der Swing-Teil Geld ausgegeben oder der Mensch hat abgehoben.
    w.b.einzahlen(-3000)
    w.s["strategy_mode"] = "etf"
    w.neustart()
    for i in (4, 5):
        tag(w, d[i]); lage(w, f"Tag {i + 1} (wieder etf, nach Neustart, 3.000 abgehoben)")
        w.sperre.unlink(missing_ok=True)                    # der Mensch hat nachgesehen und gibt frei
    ablauf(w)
    return urteil(offen >= 1 and w.journal > 0, "Journal behaelt die verkauften Stuecke, auch nach der Rueckkehr in den ETF-Modus")


# ------------------------------------------------------------------------------------------------ Stiller Stillstand
@fall
def still_yahoo():
    """Yahoo liefert SXRV.DE tagelang nicht. Das Ziel ist 0, der Kurs beim Broker ist da."""
    w = welt((3, 0, 0, 0, 0))
    d = folge(5)
    tag(w, d[0]); lage(w, "Tag 1")
    n = len(w.meldungen)
    w.y.weg = lambda symbol, tf: symbol == ETF
    for i in range(1, 5):
        for minute in (560, 660, 760, 900, 1000, 1030):
            tag(w, d[i], minute, n=3)
        lage(w, f"Tag {i + 1} (Ziel 0)")
    sag("   Meldungen seit Tag 2:", w.meldungen[n:])
    return urteil(w.b.bot > 0 and len(w.meldungen) == n, "4 Tage lang nicht verkauft (Ziel 0), keine einzige Meldung")


@fall
def start_nach_12():
    """Erster Start um 12:05 statt 11:30. Der erste Abruf des Index bei Yahoo scheitert ein einziges Mal, danach klappt alles."""
    def lauf(minute):
        w = welt((3,))
        einmal = [1]
        def weg(symbol, tf):
            if symbol == NDX and tf == "1d" and einmal:
                einmal.clear(); return True
            return False
        w.y.weg = weg
        tag(w, START, minute, n=3); w.neustart()
        for m in (minute + 12, minute + 60, 900, 1010):
            tag(w, START, m, n=3)
        lage(w, f"Start {minute // 60}:{minute % 60:02d}"); ablauf(w)
        return w
    frueh, spaet = lauf(690), lauf(725)
    sag("   Meldungen beim Start um 12:05:", spaet.meldungen)
    return urteil(frueh.b.bot > 0 and spaet.b.bot == 0, "Start 11:30: 10 Minuten spaeter gekauft. Start 12:05: den ganzen Tag kein Kauf, auch nicht nach Neustart")


@fall
def still_instrumente():
    """Die Instrumentenliste von Trading 212 ist nicht abrufbar (502), nach einem Neustart."""
    w = welt((3, 0, 0))
    d = folge(3)
    tag(w, d[0]); w.neustart()
    n = len(w.meldungen)
    w.b.get_antwort = lambda pfad: httpx.Response(502, text="x") if pfad.endswith("instruments") else None
    for i in (1, 2):
        for minute in (560, 760, 1000, 1030):
            tag(w, d[i], minute, n=3)
        lage(w, f"Tag {i + 1} (Ziel 0)")
    sag("   Meldungen seit Tag 2:", w.meldungen[n:])
    return urteil(w.b.bot > 0 and len(w.meldungen) == n, "2 Tage lang nicht verkauft (Ziel 0), keine Meldung")


@fall
def ticker_meldung_falsch():
    """Nach dem Start scheitert der erste Abruf der Instrumentenliste (502), der zweite direkt danach klappt."""
    w = welt((3,))
    einmal = [1]
    def stoer(pfad):
        if pfad.endswith("instruments") and einmal:
            einmal.clear(); return httpx.Response(502, text="x")
    w.b.get_antwort = stoer
    tag(w, START); ablauf(w)
    return urteil(w.meldung("Trading 212 kennt ihn nicht"), "Meldung „Ticker unbekannt, etf_ticker berichtigen“, obwohl der Ticker in der Liste steht")


@fall
def still_429():
    """Jede Order wird mit 429 (zu viele Anfragen) beantwortet, alles andere geht."""
    w = welt((3, 0, 0))
    d = folge(3)
    tag(w, d[0])
    n = len(w.meldungen)
    w.b.p = {"post_429": 1.0}
    for i in (1, 2):
        for minute in (560, 760, 1000, 1030):
            tag(w, d[i], minute, n=3)
        lage(w, f"Tag {i + 1} (Ziel 0)")
    sag("   Meldungen seit Tag 2:", w.meldungen[n:], "| gesendete Orders:", len(w.b.posts))
    return urteil(w.b.bot > 0 and len(w.meldungen) == n, "2 Tage lang nicht verkauft (Ziel 0), keine Meldung")


# ------------------------------------------------------------------------------------------------ Kurse
@fall
def yahoo_alt_falsch():
    """Ein einzelner falscher Schlusskurs, der aelter als 25 Tage ist (die Pruefung sieht nur die letzten 25 Tage)."""
    erg = []
    for tage_zurueck, faktor in ((60, 10.0), (60, 0.0), (100, 100.0), (180, 10.0)):
        w = welt((3, 3))
        d = folge(2)
        tag(w, d[0])
        class Y(p.Yahoo):
            def __call__(self, symbol, tf, periode=None, timeout_seconds=20):
                df = super().__call__(symbol, tf, periode, timeout_seconds)
                if symbol == NDX and tf == "1d":
                    df = df.copy(); df.iloc[-tage_zurueck, df.columns.get_loc("close")] *= faktor
                return df
        be.fetch_candles = Y(w.m, w.y.z)
        vorher = w.b.bot
        tag(w, d[1])
        ziel = w.zustand["ziel"][ETF]
        sag(f"   Schluss vor {tage_zurueck} Tagen x {faktor}: Soll laut Regel {w.m.soll(d[1], .5, False):.1%}, Bot rechnet {ziel:.1%}, Bestand {vorher:g} -> {w.b.bot:g}")
        erg.append(abs(ziel - w.m.soll(d[1], .5, False)) > 0.01)
        w.zu()
    return urteil(any(erg), "falscher Kurs veraendert das Ziel, der Bot handelt danach")


@fall
def yahoo_luecke():
    """Yahoo laesst Tage in der Mitte aus oder liefert einen Tag doppelt."""
    aus = []
    for name in ("30 Tage fehlen", "letzter Tag doppelt", "letzter Schluss = vorletzter"):
        w = welt((3, 3))
        d = folge(2)
        tag(w, d[0])
        class Y(p.Yahoo):
            def __call__(self, symbol, tf, periode=None, timeout_seconds=20):
                df = super().__call__(symbol, tf, periode, timeout_seconds)
                if symbol == NDX and tf == "1d":
                    df = df.copy()
                    if name.startswith("30"):
                        df = df.drop(df.index[-120:-90])
                    elif "doppelt" in name:
                        df = p.pd.concat([df, df.iloc[[-1]]])
                    else:
                        df.iloc[-1] = df.iloc[-2]
                return df
        be.fetch_candles = Y(w.m, w.y.z)
        tag(w, d[1])
        sag(f"   {name}: Tag {w.zustand['tag']}, Ziel {w.zustand['ziel']}, Grund {w.zustand['grund']}")
        aus.append(w.zustand["tag"] == d[1].isoformat() and w.zustand["ziel"] is not None)
        w.zu()
    return urteil(any(aus), f"gerechnet und gehandelt trotz Luecke/Doppel/stehendem Kurs: {aus}")


# ------------------------------------------------------------------------------------------------ Bestand
@fall
def neustart_leeres_depot():
    """Einzahlung seit der letzten Order, Neustart, und das Depot kommt dreimal als leere Liste."""
    w = welt((3, 3, 0, 0))
    d = folge(4)
    tag(w, d[0]); w.b.einzahlen(4000)
    w.s["etf_einsatz_pct"] = 35.0                           # damit am zweiten Tag nicht gehandelt wird
    w.neustart()
    w.uhr(d[1], 540)
    bis = Uhr.mono + 200                                    # gut 3 Minuten lang, also drei Durchlaeufe
    w.b.get_antwort = lambda pfad: httpx.Response(200, json=[]) if pfad == "/equity/portfolio" and Uhr.mono < bis else None
    w.tick(6); lage(w, "Tag 2 nach Neustart, 3 Minuten lang leeres Depot")
    w.sperre.unlink(missing_ok=True)
    for i in (2, 3):
        tag(w, d[i]); lage(w, f"Tag {i + 1}, Ziel 0")
    ablauf(w)
    return urteil(w.b.bot > 0 and w.journal == 0, "Bot hat seine Position vergessen und verkauft sie bei Ziel 0 nicht")


@fall
def ticker_gewechselt():
    """etf_ticker zeigt spaeter auf ein anderes Papier (z. B. andere Boerse, gleiche ISIN), die alten Stuecke liegen noch."""
    w = welt((3, 0, 0))
    d = folge(3)
    tag(w, d[0])
    n = len(w.meldungen)
    w.s["etf_ticker"] = {"SXRV.DE": "SXRVneu_EQ"}
    echt = w.b._get
    def get(req, pfad):
        r = echt(req, pfad)
        if pfad.endswith("instruments"):
            return httpx.Response(200, json=[*r.json(), {"ticker": "SXRVneu_EQ", "isin": "IE00B53SZB19", "currencyCode": "EUR", "type": "ETF"}])
        return r
    w.b._get = get
    w.neustart()
    for i in (1, 2):
        tag(w, d[i]); lage(w, f"Tag {i + 1} (Ziel 0, neuer Ticker)")
    sag("   Meldungen:", w.meldungen[n:])
    return urteil(w.b.bot > 0 and len(w.meldungen) == n, "alte Stuecke verwaltet niemand mehr, keine Meldung")


@fall
def kurs_steigt():
    """Voller Einsatz (100 %), erster Kauf mit dem 15 Minuten alten Kurs von Yahoo, der Kurs ist seitdem um 1,2 % gestiegen."""
    w = welt((3,), etf_einsatz_pct=100.0)
    w.uhr(START, 560)
    w.m.etf = lambda t: 1500.0 if t < p.datetime(2027, 1, 12, 9, 12, tzinfo=p.BERLIN) else 1518.0
    w.tick(20); lage(w, "Tag 1"); ablauf(w)
    return urteil(w.b.bot == 0, "Kauf dreimal abgelehnt (zu wenig Geld), an diesem Tag kein Einstieg")


# ------------------------------------------------------------------------------------------------ Pruefung vom 28.12.2026, zweite Runde
def passt(w):
    """Kennt das Journal genau die Stuecke, die beim Broker dem Bot gehoeren?"""
    return abs(w.b.bot - w.journal) <= 1e-3


@fall
def verkauf_und_leeres_depot():
    """Der Broker lehnt den taeglichen Verkauf ab oder fuehrt nur einen Teil aus. Ein einziger Blick ins Depot danach kommt leer an."""
    abgelehnt, teil = [(20, 0, "REJECTED")], [(0.6, 0.4, "CANCELLED")]
    schlimm = []
    for name, stufen, order, wann, art in (("abgelehnt, Depot immer da", (3, 0, 0, 0), abgelehnt, 0, "leer"), ("abgelehnt, 1. Blick leer", (3, 0, 0, 0), abgelehnt, 1, "leer"),
                                           ("abgelehnt, 1. Blick 502", (3, 0, 0, 0), abgelehnt, 1, "502"), ("abgelehnt, 3. Blick leer", (3, 0, 0, 0), abgelehnt, 3, "leer"),
                                           ("nur 40 % ausgefuehrt, 1. Blick leer", (3, 0, 0, 0), teil, 1, "leer"), ("Kauf, 1. Blick leer", (0, 3, 3, 3), "sofort", 1, "leer"),
                                           ("Kauf abgelehnt, 1. Blick leer", (1, 3, 3, 3), abgelehnt, 1, "leer")):
        w, d = welt(stufen), folge(4)
        tag(w, d[0])
        w.b.naechste = [order]
        blicke, gesendet = [], []

        def haken(davor, m, pfad):
            if davor == "nach" and m == "POST":
                gesendet.append(1)

        def stoer(pfad):
            if pfad == "/equity/portfolio" and gesendet:
                blicke.append(1)
                if len(blicke) == wann:
                    return httpx.Response(200, json=[]) if art == "leer" else httpx.Response(502, text="x")
        w.b.haken, w.b.get_antwort = haken, stoer
        tag(w, d[1], n=15)
        abends = passt(w)
        for x in d[2:]:
            tag(w, x)
        lage(w, name)
        if not abends or not passt(w):
            schlimm.append(name)
        w.zu()
    return urteil(schlimm, f"Journal und Bestand passen nicht: {schlimm}")


@fall
def kill_und_leeres_depot():
    """Kill-Switch: Sein Blick ins Depot scheitert oder kommt leer an, und die Order wird nur zum Teil ausgefuehrt."""
    schlimm = []
    for depot in ("da", "502", "leer"):
        for teil in (None, 0.7, 0.3):
            for eigene in (0.0, 2.0):
                w = welt((3,))
                if eigene:
                    w.b.mensch_handelt(eigene); eigene_eintragen(w, eigene)
                tag(w, START)
                if teil:
                    w.b.naechste = [[(0.6, teil, "CANCELLED")]]
                noch = [1] if depot != "da" else []

                def stoer(pfad):
                    if pfad in ("/equity/portfolio", "/equity/positions") and noch:
                        noch.clear()
                        return httpx.Response(200, json=[]) if depot == "leer" else httpx.Response(502, text="Bad Gateway")
                w.b.get_antwort = stoer
                r = w.e.kill()
                Uhr.vor(600)
                rest = w.b.bot * w.b.kurs
                name = f"Depot {depot}, ausgefuehrt {teil or 1:.0%}, Mensch {eigene:g}"
                sag(f"   {name}: {r}, Bot besitzt danach {w.b.bot:g}, Mensch {w.b.mensch:g}, Journal {w.journal:g}")
                still = rest > 1 and not r["errors"]
                w.neustart()
                tag(w, folge(2)[1], n=12)
                if still or w.b.mensch < eigene - 1e-6 or not passt(w):
                    schlimm.append(name + (" (Rest verschwiegen)" if still else ""))
                w.zu()
    return urteil(schlimm, f"Kill-Switch vergisst einen Rest: {schlimm}")


@fall
def kill_nach_teilverkauf_depot_spaet():
    """Der Bot hat gerade die Haelfte verkauft, der Kill-Switch verkauft die andere. Das Depot zeigt den ersten Verkauf erst nach 20
    Sekunden. Vom zweiten geht nur die Haelfte durch. Dann darf der erste nicht als Beleg fuer den zweiten zaehlen."""
    schlimm = []
    for eigene in (0.0, 2.0):
        for spaet in (0, 8, 20, 60):
            for teil in ([(0.6, 0.5, None), (20, 0, "CANCELLED")], [(0.6, 0.5, "CANCELLED")], "sofort"):
                w, d = welt((2, 1)), folge(3)
                if eigene:
                    w.b.mensch_handelt(eigene); eigene_eintragen(w, eigene)
                tag(w, d[0], n=12)
                w.uhr(d[1], 560)
                w.b.verzug.update(pos=spaet)
                w.b.naechste = ["sofort", teil]

                def druecken(wann, methode, pfad):
                    if wann == "nach" and methode == "POST":
                        w.e._stop_event.set()                    # gerade gedrueckt: Der Bot-Thread wartet nicht weiter
                w.b.haken = druecken
                w.tick(1, pause=0)
                w.b.haken = lambda *a: None
                r = w.e.kill()
                Uhr.vor(600)
                name = f"Mensch {eigene:g}, Depot {spaet} s spaeter, zweiter Verkauf {teil}"
                sag(f"   {name}: {r}, Bot besitzt danach {w.b.bot:g}, Mensch {w.b.mensch:g}, Journal {w.journal:g}")
                still = w.b.bot * w.b.kurs > 1 and not r["errors"]
                w.b.verzug.update(pos=0)
                w.neustart()
                tag(w, d[2], n=12)
                if still or w.b.mensch != eigene or not passt(w):
                    schlimm.append(name + (" (Rest verschwiegen)" if still else ""))
                w.zu()
    return urteil(schlimm, f"Kill-Switch haelt den Verkauf davor fuer seinen: {schlimm}")


@fall
def anderes_konto():
    """Erst Uebungskonto, dann echtes Konto, und der Ordner data/ blieb liegen. Im neuen Konto haelt ein Mensch denselben ETF."""
    schlimm = []
    for mensch, bar in ((5.0, 10000.0), (0.0, 1000.0)):
        w, d = welt((3, 3, 0, 0)), folge(4)
        tag(w, d[0])
        alt = w.journal
        w.b = p.T212(w.m, w.z, bar)                         # neue Schluessel, derselbe Ordner
        w.b.schluessel = "neu"
        w.b.get_antwort = lambda pfad: httpx.Response(200, json={"currencyCode": "EUR", "id": 2}) if pfad == "/equity/account/info" else None
        w.b.mensch, w.b.einstand = mensch, 1400.0
        w.b._stand()
        w.neustart()
        n = len(w.meldungen)
        for x in d[1:]:
            tag(w, x, n=12)
        r = w.e.kill()
        lage(w, f"anderes Konto, Mensch haelt {mensch:g}"); sag("   ", r, [x[1:] for x in w.meldungen[n:]])
        if w.b.posts or w.b.mensch != mensch or w.journal != alt:
            schlimm.append(f"Mensch {mensch:g} -> {w.b.mensch:g}, Orders {[q for _, q, _ in w.b.posts]}")
        gesagt = sum("anderes Konto" in titel for _, titel, _ in w.meldungen[n:])
        if gesagt != 3 or "umbenennen" not in str(r["errors"]):
            schlimm.append(f"einmal am Tag eine Meldung, der Kill-Switch sagt es auch: {gesagt} Meldungen, {r}")
        w.zu()
    return urteil(schlimm, f"handelt im anderen Konto nach dem alten Journal: {schlimm}")


@fall
def kill_ohne_kontonummer():
    """Neuer Schluessel im alten Ordner data/, Trading 212 nennt die Kontonummer nicht, jemand drueckt den Kill-Switch. Im neuen Konto haelt ein
    Mensch denselben ETF. Vorher verkaufte der Bot dessen Stuecke und antwortete ohne Fehler. Jetzt verkauft er nichts und sagt es. Mit dem
    alten Schluessel verkauft er auch ohne die Nummer."""
    schlimm = []

    for fremd in (True, False):
        for n in (0, 6):
            w, d = welt((3,)), folge(2)
            tag(w, d[0])
            alt = w.journal
            if fremd:
                w.b = p.T212(w.m, w.z, 10000.0)
                w.b.schluessel, w.b.mensch, w.b.einstand = "neu", 5.0, 1400.0
                w.b._stand()
            w.b.get_antwort = lambda pfad: httpx.Response(502, text="Bad Gateway") if pfad == "/equity/account/info" else None
            w.neustart()
            w.uhr(d[1], 600); w.tick(n)
            r = w.e.kill()
            lage(w, f"{'fremdes' if fremd else 'eigenes'} Konto, {n} Durchlaeufe davor"); sag("   ", r)
            if fremd and (w.b.posts or w.b.mensch != 5.0 or w.journal != alt or r["closed_positions"] or "nichts verkauft" not in str(r["errors"])):
                schlimm.append(f"fremdes Konto, {n} Durchlaeufe: Mensch 5 -> {w.b.mensch:g}, {r}")
            if not fremd and (w.b.bot > 1e-6 or r["errors"]):
                schlimm.append(f"eigenes Konto, {n} Durchlaeufe: Bot haelt noch {w.b.bot:g}, {r}")
            w.zu()
    return urteil(schlimm, f"Kill-Switch ohne Kontonummer: {schlimm}")


@fall
def kill_verkauf_nie_angekommen():
    """Der Verkauf des Kill-Switch kommt nie beim Broker an, die Antwort fehlt, und das Depot kommt eine halbe Minute lang leer an. Vorher galt
    das als Beleg: Der Kill-Switch meldete „verkauft“ und schloss das Journal, dabei lag noch alles da. Jetzt sagt er, dass der Ausgang offen
    ist, und nach dem naechsten Start weiss der Bot noch von seinen Stuecken."""
    schlimm = []
    for art in ("post_504_weg", "post_timeout_weg"):
        for von, bis in ((0, 30), (5, 35), (10, 40), (15, 45)):
            w, d = welt((3,)), folge(3)
            tag(w, d[0])
            w.uhr(d[1], 600)
            w.b.antwort, t0 = [art], Uhr.mono
            w.b.get_antwort = lambda pfad: httpx.Response(200, json=[]) if pfad == "/equity/portfolio" and von <= Uhr.mono - t0 < bis else None
            r = w.e.kill()
            w.b.get_antwort = lambda pfad: None
            lage(w, f"{art}, Depot leer von Sekunde {von} bis {bis}"); sag("   ", r)
            if w.b.bot > 1e-6 and (not r["errors"] or r["closed_positions"]):
                schlimm.append(f"{art} {von}-{bis}: {w.b.bot:g} Stueck liegen noch da, Antwort {r}")
            w.neustart()
            w.uhr(d[2], 700); w.tick(20)
            if abs(w.b.bot - w.journal) > 1e-5:
                schlimm.append(f"{art} {von}-{bis}: am naechsten Tag Bot {w.b.bot:g}, Journal {w.journal:g}")
            w.zu()
    return urteil(schlimm, f"Verkauf nie angekommen, Kill-Switch meldet verkauft: {schlimm}")


@fall
def kill_zweimal_bei_leerem_depot():
    """Der Verkauf des Kill-Switch kommt nie an, die Antwort fehlt, und das Depot kommt lange leer an. Nach elf Minuten drueckt der Mensch noch
    einmal. Vorher galt das leere Depot dann als Beleg: „verkauft“, dabei lag noch alles da. Jetzt sendet er neu. a) Das Depot war nur ein
    Aussetzer: Diesmal wird verkauft. b) Der erste Verkauf kam doch an, nur die Historie zeigt ihn erst Stunden spaeter: Trading 212 lehnt den
    zweiten ab, und der Bot traegt den ersten nach. c) Ein Mensch haelt eigene Stuecke, dann ist ein leeres Depot sicher falsch: Seine bleiben."""
    schlimm = []
    for kam_an in (False, True):
        for eigene in (0.0, 2.0):
            for neustart in (False, True):
                w, d = welt((3, 3, 3)), folge(3)
                if eigene:
                    w.b.mensch_handelt(eigene); w.uhr(d[0], 550); eigene_eintragen(w, eigene)
                tag(w, d[0])
                hatte = w.b.bot
                w.uhr(d[1], 600)
                w.b.antwort, seit = ["post_504_da" if kam_an else "post_504_weg"], []
                w.b.verzug.update(hist=4 * 3600)

                def stoer(pfad):                            # ab dem ersten Verkauf kommt das Depot eine Stunde lang leer an
                    if pfad in ("/equity/portfolio", "/equity/positions") and w.b.posts[-1][1] < 0:
                        seit.append(Uhr.mono)
                        return httpx.Response(200, json=[]) if Uhr.mono - seit[0] < 3600 else None
                w.b.get_antwort = stoer
                erst = w.e.kill()
                Uhr.vor(660)
                if neustart:
                    w.neustart()
                r = w.e.kill()
                rest = w.b.bot
                name = f"{'angekommen' if kam_an else 'verloren'}, Mensch {eigene:g}{', Neustart dazwischen' if neustart else ''}"
                sag(f"   {name}: erst {erst}, dann {r}, Bot besitzt {rest:g}, Mensch {w.b.mensch:g}, Journal {w.journal:g}")
                falsch = bool(rest * w.b.kurs > 1 and (not r["errors"] or r["closed_positions"]))      # „verkauft“, obwohl noch alles da liegt
                nichts_getan = not eigene and not kam_an and rest > 1e-6
                w.b.verzug.update(hist=0)
                if neustart:
                    w.neustart()
                else:
                    w.e._stop_event.clear()                 # im Dashboard wieder auf Start gedrueckt
                w.e._pause_event.set()
                tag(w, d[2], n=14); lage(w, "am naechsten Tag")
                if not hatte or not erst["errors"] or falsch or nichts_getan or w.b.mensch != eigene or abs(w.b.bot - w.journal) > 1e-6 or w.sperre.exists():
                    schlimm.append(f"{name}: gemeldet {r['closed_positions']} {[x[:90] for x in r['errors']]}, Bot {rest:g} -> {w.b.bot:g}, Journal {w.journal:g}, "
                                   f"Mensch {w.b.mensch:g} (soll {eigene:g}), Sperre {w.sperre.exists()}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 8: {schlimm}")


@fall
def formen_der_historie():
    """Die Order-Historie zeigt eine Zeile je Teilausfuehrung oder auch Orders, die noch laufen. In der Messung vom 28.12.2026 (50 Orders)
    kam beides nicht vor, ausgeschlossen ist es damit nicht."""
    schlimm = []
    for art in ("", "je Teil", "Teil allein", "ohne Summe"):
        for laufend in (False, True):
            for was, rest in (("Kauf", 5), ("Kauf", 90), ("Kauf", 400), ("Verkauf", 5), ("Verkauf", 90), ("Verkauf", 400), ("Mensch verkauft", 0)):
                w, d, mensch = welt((3, 3, 0, 0)), folge(4), 0.0
                w.b.historie_art, w.b.historie_laufend = art, laufend
                zwei = [[(0.6, 0.4, None), (rest, 1, None)]]
                w.b.naechste = zwei if was == "Kauf" else []
                tag(w, d[0], n=12)
                if was == "Verkauf":
                    mensch = 5.0
                    w.b.einzahlen(mensch * w.b.kurs); w.b.mensch_handelt(mensch); eigene_eintragen(w, mensch)
                    tag(w, d[1], n=12)
                    w.b.naechste = zwei
                    tag(w, d[2], n=14); tag(w, d[3], n=12)
                elif was == "Mensch verkauft":
                    w.b.mensch_handelt(-1.0, teile=2)
                    tag(w, d[1], n=14)
                name = f"Historie {art!r}, laufende {laufend}: {was}, Rest nach {rest} s"
                lage(w, name)
                orders = len([o for o in w.b.orders if o["wer"] == "bot"])
                if not passt(w) or w.b.mensch != mensch or orders != (2 if was == "Verkauf" else 1):
                    schlimm.append(f"{name}: Bot {w.b.bot:g}, Journal {w.journal:g}, Mensch {w.b.mensch:g}, {orders} Orders")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} Faelle, der erste: {schlimm[:1]}")


@fall
def verlorener_verkauf_und_leeres_depot():
    """Ein Teilverkauf kommt nie beim Broker an, die Antwort fehlt. Am naechsten Tag entscheidet der Bestand, beim Kill-Switch schon nach zehn
    Minuten, und genau dann kommt das Depot einmal leer an. Das belegt keinen Verkauf: Der Bot muss ihn neu senden, der Kill-Switch darf
    nichts vergessen."""
    schlimm = []
    for wie, blicke in (("Bot", range(6)), ("Kill-Switch", range(1))):
        for blick in blicke:                                # der wievielte Abruf nach Ablauf der Frist kommt leer an
            w, d = welt((3, 2, 2)), folge(3)
            tag(w, d[0])
            w.uhr(d[1], 560)
            w.b.p = {"post_timeout_weg": 1.0}
            w.tick(1)
            w.b.p = {}
            a, noch, scharf = w.zustand["absicht"], [blick + 1], [wie == "Kill-Switch"]

            def stoer(pfad):
                if pfad in ("/equity/portfolio", "/equity/positions") and noch and scharf[0] and time.time() - a["zeit"] >= HISTORIE_FRIST_S:
                    noch[0] -= 1
                    if not noch[0]:
                        noch.clear()
                        return httpx.Response(200, json=[])
            w.b.get_antwort = stoer
            if wie == "Bot":
                w.tick(30)
                zu_frueh = len(w.b.posts)                   # Kauf und ein Verkauf: am selben Tag nicht noch einer
                scharf[0] = True
                tag(w, d[2], n=12)
            else:
                zu_frueh = 2
                Uhr.vor(700)
                r = w.e.kill()
                sag("   Kill-Switch meldet:", r)
            name = f"{wie}, Abruf {blick + 1} leer"
            lage(w, name)
            verkauft = [o for o in w.b.orders if o["wer"] == "bot" and o["quantity"] < 0 and o["filled"] > 0]
            if (noch or zu_frueh != 2 or a["art"] != "VERKAUF" or not passt(w) or not verkauft
                    or (wie == "Kill-Switch" and w.b.bot > 1e-6 and not r["errors"])):
                schlimm.append(f"{name}: Bot {w.b.bot:g}, Journal {w.journal:g}, {len(verkauft)} Verkaeufe, {zu_frueh} Orders am ersten Tag, leerer Abruf benutzt {not noch}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} Faelle: {schlimm}")


@fall
def kleines_stueck_eines_menschen():
    """Ein Mensch haelt winzige 0,005 Stueck desselben ETF (7,50 Euro, weniger als 0,2 % vom Bestand des Bots). Der Bot verkauft alles,
    auch per Kill-Switch: Sie bleiben liegen, eingetragen oder nicht. Kennt er sie nicht, fragt er danach."""
    schlimm = []
    for wie in ("Ziel 0", "Kill-Switch"):
        for eingetragen in (True, False):
            w, d = welt((3, 3, 0)), folge(3)
            tag(w, d[0])
            hatte = w.b.bot
            w.b.mensch_handelt(0.005)
            if eingetragen:
                eigene_eintragen(w, 0.005)
            tag(w, d[1])
            gefragt = w.sperre.exists()
            if wie == "Ziel 0":
                tag(w, d[2], n=12)
            else:
                w.e.kill()
            name = f"{wie}, eingetragen {eingetragen}"
            lage(w, name)
            if hatte < 3 or w.b.bot > 1e-6 or w.journal > 1e-6 or abs(w.b.mensch - 0.005) > 1e-9 or gefragt == eingetragen:
                schlimm.append(f"{name}: Bot {w.b.bot:g}, Journal {w.journal:g}, Mensch {w.b.mensch:g} (soll 0.005), gefragt {gefragt}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 4: {schlimm}")


@fall
def winzig_weniger_im_depot():
    """Im Depot liegt ein Hauch weniger, als im Journal steht (0,005 Stueck, unter 0,2 %). Verkauft der Bot alles, dann genau das, was
    da ist: Mehr lehnt der Broker ab. Danach steht nichts mehr im Journal, und eingetragene Stuecke eines Menschen bleiben liegen."""
    schlimm = []
    for mensch in (0.0, 2.0):
        w, d = welt((3, 0, 0)), folge(3)
        if mensch:
            w.b.mensch, w.b.einstand = mensch, 1500.0; w.b._stand()
            w.uhr(d[0], 550); eigene_eintragen(w, mensch)
        tag(w, d[0])
        hatte = w.b.bot
        w.b._buche(-0.005, 1500.0, "bot"); w.b._stand()
        tag(w, d[1], n=12); lage(w, f"Mensch {mensch:g}")
        verkaeufe = [q for _, q, _ in w.b.posts if q < 0]
        if hatte < 2 or w.b.bot > 1e-6 or abs(w.b.mensch - mensch) > 1e-9 or len(verkaeufe) != 1 or (w.journal > 1e-6 and not mensch):
            schlimm.append(f"Mensch {mensch:g}: Bot {w.b.bot:g}, Journal {w.journal:g}, Mensch danach {w.b.mensch:g}, Verkaeufe {verkaeufe}")
        w.zu()
    return urteil(schlimm, f"{schlimm}")


# ------------------------------------------------------------------------------------------------ Review von PR #26, 29.12.2026
@fall
def kill_gleich_nach_kauf():
    """Kill-Switch direkt nach einem Kauf, den Depot und Historie erst Sekunden spaeter zeigen. Danach laeuft kein Bot mehr, der ihn
    verkauft: Was in der naechsten halben Minute auftaucht, geht noch mit weg. Taucht nichts auf, sagt es der Kill-Switch."""
    schlimm = []
    for stufe in (0, 1):                                    # haelt der Bot vorher nichts oder schon einen Teil?
        for spaet in (0, 8, 15, 25, 200):
            w, d = welt((stufe, 3)), folge(2)
            w.b.mensch, w.b.einstand = 2.0, 1500.0; w.b._stand()
            w.uhr(d[0], 550); eigene_eintragen(w, 2.0)
            tag(w, d[0])
            w.uhr(d[1], 560)
            w.b.verzug.update(pos=spaet, hist=spaet, bar=spaet)

            def druecken(wann, methode, pfad):
                if wann == "nach" and methode == "POST":
                    w.e._stop_event.set()                    # gerade gedrueckt: Der Bot-Thread wartet nicht weiter
            w.b.haken = druecken
            w.tick(1, pause=0)
            w.b.haken = lambda *a: None
            gekauft = [q for _, q, _ in w.b.posts if q > 0][-1]
            t0 = Uhr.mono
            r = w.e.kill()
            dauer = Uhr.mono - t0
            Uhr.vor(600)
            name = f"vorher Stufe {stufe}, Kauf nach {spaet} s zu sehen"
            sag(f"   {name}: {r}, Bot besitzt danach {w.b.bot:g}, Mensch {w.b.mensch:g}, {dauer:.0f} s")
            if (abs(w.b.bot - (gekauft if spaet == 200 else 0.0)) > 1e-6 or w.b.mensch != 2.0 or (spaet == 200) != ("Der letzte Kauf" in str(r["errors"]))
                    or dauer > 90):
                schlimm.append(f"{name}: Bot {w.b.bot:g}, Mensch {w.b.mensch:g}, {dauer:.0f} s, {r['errors']}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 10: {schlimm}")


@fall
def kill_ohne_journal():
    """journal.db ist unlesbar, der Kill-Switch kommt. Im selben ETF haelt ein Mensch zwei Stueck, eingetragen oder nicht. Verkauft wird
    hoechstens, was sich der Bot gemerkt hat. Weiss er auch das nicht mehr, verkauft er nichts und sagt, was da liegt."""
    schlimm = []
    for eingetragen in (True, False):
        for gemerkt in (True, False):
            w, d = welt((3, 3)), folge(2)
            tag(w, d[0])
            w.b.mensch_handelt(2.0)
            if eingetragen:
                eigene_eintragen(w, 2.0)
            tag(w, d[1], n=4)
            hatte = w.b.bot
            if not gemerkt:
                (w.ordner / "etf_modus.json").unlink()
            w.neustart()
            (w.ordner / "journal.db").write_bytes(b"kein Journal mehr " * 500)
            r = w.e.kill()
            Uhr.vor(60)
            name = f"eingetragen {eingetragen}, gemerkt {gemerkt}"
            sag(f"   {name}: {r}, Bot besitzt danach {w.b.bot:g}, Mensch {w.b.mensch:g}")
            if (hatte < 2 or abs(w.b.bot - (0.0 if gemerkt else hatte)) > 1e-6 or w.b.mensch != 2.0 or r["closed_positions"] != ([TK] if gemerkt else [])
                    or "Journal nicht lesbar" not in str(r["errors"]) or (not gemerkt and TK not in str(r["errors"]))):
                schlimm.append(f"{name}: Bot {w.b.bot:g} von {hatte:g}, Mensch {w.b.mensch:g} (soll 2), {r}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 4: {schlimm}")


@fall
def kill_kauf_nicht_im_journal():
    """Ein Kauf ist ausgefuehrt, liess sich aber nicht ins Journal eintragen (gesperrt, danach evtl. unlesbar). Der Mensch sieht die Meldung
    und drueckt den Kill-Switch. Auch dieser Kauf muss weg. Ist das Journal repariert, stimmt es nach dem naechsten Start."""
    schlimm = []
    for stufe in (0, 1):
        for wie in ("gesperrt", "unlesbar"):
            w, d = welt((stufe, 3, 3)), folge(3)
            w.b.mensch, w.b.einstand = 2.0, 1500.0; w.b._stand()
            w.uhr(d[0], 550); eigene_eintragen(w, 2.0)
            tag(w, d[0])
            vorher, datei = w.b.bot, w.ordner / "journal.db"
            fremd = sqlite3.connect(datei, isolation_level=None)

            def sperren(wann, m, pfad):
                if wann == "nach" and m == "POST" and not fremd.in_transaction:
                    fremd.execute("BEGIN IMMEDIATE")
            w.b.haken = sperren
            w.uhr(d[1], 560); w.tick(2)
            w.b.haken = lambda *a: None
            hatte, offen = w.b.bot, w.zustand["absicht"]
            if wie == "unlesbar":
                fremd.execute("ROLLBACK"); fremd.close()
                heil = datei.read_bytes()
                datei.write_bytes(b"kein Journal mehr " * 500)
            r = w.e.kill()
            Uhr.vor(60)
            danach = (round(w.b.bot, 6), w.b.mensch)
            if wie == "unlesbar":
                datei.write_bytes(heil)
            else:
                fremd.execute("ROLLBACK"); fremd.close()
            w.neustart()
            w.e._pause_event.set()                          # nur nachtragen, nichts Neues kaufen
            tag(w, d[2], n=6)
            zu = [t for t in w.e.journal.get_trades(limit=50) if t["status"] == "closed"]
            name = f"vorher Stufe {stufe}, Journal {wie}"
            sag(f"   {name}: {r}, danach (Bot, Mensch) {danach}, im Journal geschlossen {[(t['quantity'], t['exit_reason']) for t in zu]}")
            if (not offen or not offen.get("ausgefuehrt") or hatte <= vorher or danach != (0.0, 2.0) or w.journal > 1e-6 or w.zustand["absicht"]
                    or w.zustand["notverkauf"] or abs(sum(t["quantity"] for t in zu) - hatte) > 1e-6 or "sind NICHT verkauft" in str(r["errors"])):
                schlimm.append(f"{name}: danach (Bot, Mensch) {danach}, Journal {w.journal:g}, geschlossen {sum(t['quantity'] for t in zu):g} von {hatte:g}, {r}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 4: {schlimm}")


# ------------------------------------------------------------------------------------------------ Grosse Zufallsrunden vom 29.12.2026
def gleich_nach_der_order(w):
    """Der Kill-Switch wird in dem Moment gedrueckt, in dem die Order des Bots rausgeht: Der Bot-Thread wartet nicht weiter."""
    def druecken(wann, methode, pfad):
        if wann == "nach" and methode == "POST":
            w.e._stop_event.set()
    w.b.haken = druecken
    w.tick(1, pause=0)
    w.b.haken = lambda *a: None


@fall
def kill_depot_spaeter_als_historie():
    """Kill-Switch gleich nach einem Kauf. Die Historie zeigt ihn schon, das Depot erst Sekunden spaeter. Der Kill-Switch verkauft zuerst, was
    das Depot zeigt, und den Rest, sobald der dort auftaucht. Taucht er nicht rechtzeitig auf, sagt er es. Im Journal bleibt er stehen."""
    schlimm = []
    for mensch in (0.0, 2.0):
        for spaet in (0, 5, 15, 30, 300):
            w, d = welt((1, 3)), folge(2)
            if mensch:
                w.b.mensch, w.b.einstand = mensch, 1500.0; w.b._stand()
                w.uhr(d[0], 550); eigene_eintragen(w, mensch)
            tag(w, d[0])
            hatte = w.b.bot
            w.uhr(d[1], 560)
            w.b.verzug.update(pos=spaet)
            gleich_nach_der_order(w)
            t0 = Uhr.mono
            r = w.e.kill()
            dauer = Uhr.mono - t0
            Uhr.vor(600)
            name = f"Mensch {mensch:g}, Depot {spaet} s spaeter"
            sag(f"   {name}: {r}, Bot besitzt danach {w.b.bot:g}, Mensch {w.b.mensch:g}, Journal {w.journal:g}, {dauer:.0f} s")
            liegt = w.b.bot * w.b.kurs > 1
            if (hatte < 1 or (liegt and (spaet < 300 or "NICHT verkauft" not in str(r["errors"]))) or w.b.mensch != mensch or not passt(w)
                    or dauer > 150):
                schlimm.append(f"{name}: Bot {w.b.bot:g}, Journal {w.journal:g}, Mensch {w.b.mensch:g}, {dauer:.0f} s, {r}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 10: {schlimm}")


@fall
def kill_verkauft_nichts_zweimal():
    """Ein Mensch haelt eigene Stuecke im selben ETF (eingetragen) und hat aus Versehen welche des Bots verkauft. Der Kill-Switch darf nur
    verkaufen, was ueber die eigenen hinausgeht, und das nur einmal. Auch wenn das Depot seinen Verkauf erst spaeter zeigt, die Order
    noch wartet oder die Antwort fehlt. Dass dem Bot etwas fehlt, sagt er."""
    schlimm = []
    for weg in (0.3, 0.5, 0.7):                             # so viel vom Bestand des Bots hat der Mensch verkauft
        for spaet in (0, 8, 25, 200):
            for wie in ("sofort", "wartet", "halb", "verloren", "ohne Antwort", "erst abgelehnt"):
                w, d = welt((3, 3)), folge(2)
                w.b.mensch, w.b.einstand = 4.0, 1500.0; w.b._stand()
                w.uhr(d[0], 550); eigene_eintragen(w, 4.0)
                tag(w, d[0])
                hatte = w.b.bot
                w.uhr(d[1], 540)
                w.b._buche(-round(hatte * weg, 5), 1500.0, "bot")
                Uhr.vor(300)
                w.b.verzug.update(pos=spaet)
                w.b.naechste = [{"wartet": [(90, 1, None)], "halb": [(0.6, 0.5, "CANCELLED")]}.get(wie, "sofort")]
                w.b.antwort = {"verloren": ["post_timeout_weg"], "ohne Antwort": ["post_504_da"], "erst abgelehnt": ["post_abgelehnt"]}.get(wie, [])
                r = w.e.kill()
                Uhr.vor(600)
                name = f"{weg:.0%} fehlen, Order {wie}, Depot {spaet} s spaeter"
                sag(f"   {name}: {r}, Bot besitzt danach {w.b.bot:g}, Mensch {w.b.mensch:g}, Journal {w.journal:g}")
                if hatte < 3 or w.b.mensch != 4.0 or "NICHT verkauft" not in str(r["errors"]) or (wie in ("sofort", "erst abgelehnt") and w.b.bot > 1e-6):
                    schlimm.append(f"{name}: Bot {w.b.bot:g}, Mensch {w.b.mensch:g} (soll 4), {r['errors']}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 72: {schlimm[:4]}")


@fall
def depot_mehrmals_leer():
    """Ein Verkauf kommt nie beim Broker an, die Antwort fehlt. Danach zeigt Trading 212 das Depot ein paar Minuten lang leer, nicht nur einmal,
    gleich danach oder am naechsten Morgen, wenn der Bestand entscheidet. Das belegt keinen Verkauf: Der Bot muss ihn neu senden."""
    schlimm = []
    for art, stufen in (("alles", (3, 0, 0)), ("einen Teil", (3, 1, 1))):
        for ab in (60, 610, 86400):                         # so viele Sekunden nach der Order beginnt die Stoerung. 86400 = beim ersten Blick morgen
            for minuten in (2, 3, 4):
                w, d = welt(stufen), folge(3)
                tag(w, d[0])
                hatte = w.b.bot
                w.uhr(d[1], 560)
                w.b.antwort = ["post_504_weg"]
                w.tick(1)
                a = w.zustand["absicht"]

                def stoer(pfad):
                    if pfad in ("/equity/portfolio", "/equity/positions") and ab <= time.time() - a["zeit"] < ab + 60 * minuten:
                        return httpx.Response(200, json=[])
                w.b.get_antwort = stoer
                w.tick(30)
                tag(w, d[2], n=14)
                name = f"verkauft {art}, Depot ab {ab} s fuer {minuten} min leer"
                lage(w, name)
                verkauft = [o["filled"] for o in w.b.orders if o["quantity"] < 0]
                if hatte < 3 or not passt(w) or len(verkauft) != 1 or abs(verkauft[0] - a["stueck"]) > 0.01:
                    schlimm.append(f"{name}: Bot {w.b.bot:g}, Journal {w.journal:g}, Verkaeufe {verkauft}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 18: {schlimm}")


@fall
def mensch_kauft_waehrend_order_wartet():
    """Der Kauf des Bots wartet 20 Minuten beim Broker. In der Zeit kauft ein Mensch denselben ETF. Spaeter verkauft er seine Stuecke wieder
    und dazu die Haelfte derer des Bots: Der Bot darf nur die Haelfte austragen."""
    schlimm = []
    for nach in (60, 900):                                  # so viele Sekunden nach der Order des Bots kauft der Mensch
        w, d = welt((0, 3, 3, 3)), folge(4)
        tag(w, d[0])
        w.uhr(d[1], 560)
        w.b.naechste = [[(1200, 1, None)]]
        w.tick(1)
        Uhr.vor(max(0.0, nach - 60))
        w.b.mensch_handelt(1.5)
        w.tick(30); lage(w, "Tag 2, beide haben gekauft")
        w.uhr(d[2], 560); w.tick(3)
        w.b.mensch_handelt(-1.5)
        w.tick(3)
        w.b.mensch_handelt(-round(w.b.bot / 2, 5))
        w.tick(12); lage(w, f"Tag 3, Mensch kaufte {nach} s nach der Order")
        if w.b.bot < 1 or not passt(w):
            schlimm.append(f"Mensch kaufte nach {nach} s: Bot {w.b.bot:g}, Journal {w.journal:g}")
        w.zu()
    return urteil(schlimm, f"{schlimm}")


@fall
def mensch_kauft_kurz_vor_verlorener_order():
    """Ein Mensch kauft oder verkauft denselben ETF kurz vor einer Order des Bots, die nie ankommt. Das Depot zeigte seine Order da schon, oder
    noch nicht. Beides darf der Bot nicht fuer die Ausfuehrung seiner eigenen halten."""
    schlimm = []
    for wie in ("Verkauf", "Kill-Switch"):
        for seine in (0.4, -0.4):
            for davor, spaet in ((90, 0), (20, 0), (20, 60)):      # Sekunden vor der Order, so viel spaeter zeigt sie das Depot
                w, d = welt((3, 1, 1)), folge(3)
                w.b.mensch, w.b.einstand = 2.0, 1500.0; w.b._stand()
                w.uhr(d[0], 550); eigene_eintragen(w, 2.0)
                tag(w, d[0])
                w.uhr(d[1], 540); w.tick(1)
                w.uhr(d[1], 560)
                Uhr.vor(-davor % 60)
                w.b.verzug.update(pos=spaet)
                w.b.antwort = ["post_504_weg"]
                w.b.mensch_handelt(seine)
                Uhr.vor(davor)
                if wie == "Verkauf":
                    w.tick(3 if seine > 0 and not spaet else 1)      # liegt mehr da, sieht der Bot erst dreimal hin
                else:
                    r = w.e.kill()
                    sag("   Kill-Switch meldet:", r)
                a = w.zustand.get("absicht") or (w.zustand.get("notverkauf") or [None])[0]
                w.b.verzug.update(pos=0)
                if wie == "Kill-Switch":
                    w.neustart()
                w.e._pause_event.set()                      # nur klaeren, danach keine Kaeufe
                w.tick(14)
                tag(w, d[2], n=12)
                name = f"{wie}, Mensch {seine:+g} Stueck {davor} s davor, im Depot {spaet} s spaeter"
                lage(w, name)
                if not a and spaet == 0 and seine > 0 or not passt(w):
                    schlimm.append(f"{name}: Bot {w.b.bot:g}, Journal {w.journal:g}, Order {'da' if a else 'fehlt'}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 12: {schlimm}")


@fall
def mensch_handelt_genauso_viel_wie_eine_verlorene_order():
    """Die Antwort auf eine Order fehlt, und sie kam nie an. Kurz danach kauft oder verkauft ein Mensch genau dieselbe Menge, etwa weil er in der
    Meldung gelesen hat, dass die Order unklar ist. Im Depot sieht das aus wie die Order des Bots. In der Historie steht, von wem es war, aber
    vielleicht erst ein, zwei Minuten spaeter. So lange darf der Bot nicht buchen."""
    schlimm, laeufe = [], 0
    for art, stufen in (("Kauf", (1, 3, 3)), ("Verkauf", (3, 1, 1))):
        for spaet, hinkt in ((30, 0), (400, 0), (20, 5), (35, 30), (50, 60), (95, 60), (95, 120), (125, 30), (400, 120)):
            laeufe += 1                                     # spaet: so viele Sekunden nach der Order handelt er, hinkt: so spaet zeigt es die Historie
            w, d = welt(stufen), folge(3)
            w.b.mensch, w.b.einstand = 5.0, 1500.0; w.b._stand()
            w.uhr(d[0], 550); eigene_eintragen(w, 5.0)
            tag(w, d[0])
            hatte = w.journal
            w.uhr(d[1], 560)
            w.b.antwort = ["post_504_weg"]
            w.b.verzug.update(hist=hinkt)
            w.tick(1)
            a = w.zustand.get("absicht") or {}
            Uhr.vor(spaet)
            menge = a.get("stueck", 0.0) * (1 if art == "Kauf" else -1)
            w.b.mensch_handelt(menge)
            w.tick(25); lage(w, f"[{art}] Tag 2, Mensch handelte {spaet} s danach, die Historie hinkt {hinkt} s")
            zwischen = w.journal
            eigene_eintragen(w, round(5.0 + menge, 5))      # am Abend traegt er es ein
            w.sperre.unlink(missing_ok=True)
            tag(w, d[2], n=14); lage(w, "Tag 3"); ablauf(w)
            if not menge or abs(zwischen - hatte) > 1e-6 or abs(w.b.mensch - 5.0 - menge) > 1e-5 or not passt(w):
                schlimm.append(f"{art}, {spaet} s danach, Historie {hinkt} s spaeter: am Tag selbst Journal {hatte:g} -> {zwischen:g}, danach Bot "
                               f"{w.b.bot:g}, Journal {w.journal:g}, Mensch {w.b.mensch:g} (soll {5.0 + menge:g})")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {laeufe}: {schlimm}")


@fall
def mensch_handelt_genauso_viel_wenn_der_bestand_entscheidet():
    """Wie eben, aber die Order ist schon so lange verschollen, dass das Depot entscheidet: am naechsten Handelstag, beim Kill-Switch schon nach zehn
    Minuten. Handelt der Mensch genau dann dieselbe Menge, darf der Bot auch da nicht beim ersten Blick buchen, denn die Historie zeigt gleich, von
    wem es war."""
    schlimm, laeufe = [], 0
    for art, stufen in (("Kauf", (1, 3, 3, 3)), ("Verkauf", (3, 1, 1, 1))):
        for wann, hinkt in (("morgens", 20), ("morgens", 100), ("nach Neustart", 20), ("nach Neustart", 100), ("Kill", 1), ("Kill", 4)):
            laeufe += 1                                     # hinkt: so viele Sekunden spaeter zeigt die Historie eine Order
            w, d = welt(stufen), folge(4)
            w.b.mensch, w.b.einstand = 5.0, 1500.0; w.b._stand()
            w.uhr(d[0], 550); eigene_eintragen(w, 5.0)
            tag(w, d[0])
            hatte = w.journal
            w.uhr(d[1], 560)
            w.b.antwort = ["post_504_weg"]
            w.b.verzug.update(hist=hinkt)
            w.tick(9)
            menge = (w.zustand.get("absicht") or {}).get("stueck", 0.0) * (1 if art == "Kauf" else -1)
            if wann == "Kill":
                Uhr.vor(300)
                w.b.mensch_handelt(menge)
                r = w.e.kill()
                eigene_eintragen(w, round(5.0 + menge, 5))
                gut = w.b.bot < 1e-3 or r["errors"]
                sag(f"    Antwort {r}")
                Uhr.vor(900)
                w.e._stop_event.clear(); w.e._pause_event.set()
                w.tick(14)
            else:
                w.tick(12)
                w.uhr(d[2], 560)
                if wann == "nach Neustart":
                    w.neustart(); w.tick(3)
                w.b.mensch_handelt(menge)
                w.tick(14)
                eigene_eintragen(w, round(5.0 + menge, 5))      # am Abend traegt er es ein
                gut = True
            w.sperre.unlink(missing_ok=True)
            tag(w, d[3], n=14)
            name = f"{art}, {wann}, Historie {hinkt} s spaeter"
            lage(w, f"[{name}]"); ablauf(w)
            if not menge or not gut or abs(w.b.mensch - 5.0 - menge) > 1e-5 or not passt(w):
                schlimm.append(f"{name}: Bot {w.b.bot:g} (hatte {hatte:g}), Journal {w.journal:g}, Mensch {w.b.mensch:g} (soll {5.0 + menge:g})")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {laeufe}: {schlimm}")


@fall
def kill_neben_halbem_kauf():
    """Ein Kauf ist erst zum Teil ausgefuehrt, das Depot zeigt den Teil schon, die Historie noch nicht. Der Kill-Switch storniert den Rest und
    verkauft, seine Order kommt nie an. Am naechsten Tag ist geklaert, was gekauft wurde: Verkauft ist deshalb noch nichts. Auch dann nicht,
    wenn ein Mensch in derselben Minute denselben ETF gekauft und es noch nicht eingetragen hat."""
    schlimm = []
    for spaet, mensch in ((0, 0), (60, 0), (0, 0.4), (60, 0.4)):      # spaet: zeigt das Depot den Teilkauf erst nach der Order des Kill-Switch?
        w, d = welt((1, 3, 3)), folge(3)
        tag(w, d[0])
        hatte = w.b.bot
        w.uhr(d[1], 560)
        w.b.verzug.update(pos=spaet, hist=600)
        w.b.naechste = [[(0.6, 0.3, None)]]
        gleich_nach_der_order(w)
        if mensch:
            w.b.mensch_handelt(mensch)
        Uhr.vor(5)
        w.b.antwort = ["post_504_weg"]
        r = w.e.kill()
        sag("   Kill-Switch meldet:", r)
        w.b.verzug.update(pos=0, hist=0)
        verkaeufe = [q for _, q, _ in w.b.posts if q < 0]
        w.neustart()
        w.e._pause_event.set()
        tag(w, d[2], n=12)
        lage(w, f"Depot {spaet} s spaeter, Mensch kauft {mensch:g}")
        if hatte < 1 or w.b.bot <= hatte or len(verkaeufe) != 1 or not r["errors"] or not passt(w):
            schlimm.append(f"Depot {spaet} s spaeter, Mensch kauft {mensch:g}: Bot {w.b.bot:g} (vorher {hatte:g}), Journal {w.journal:g}, "
                           f"Verkaeufe {verkaeufe}, {r}")
        w.zu()
    return urteil(schlimm, f"{schlimm}")


@fall
def kleiner_handverkauf():
    """Ein Mensch verkauft fuer 2 bis 9 Euro Stuecke des Bots, weniger als 0,2 % der Position. Der Bot muss es trotzdem merken. Sonst verkauft er
    spaeter so viel mehr, als ihm gehoert, und nimmt das von Stuecken, die der Mensch inzwischen selbst gekauft hat."""
    schlimm = []
    for menge, eingetragen in ((0.0015, True), (0.004, False), (0.006, True), (0.006, False)):
        w, d = welt((3, 3, 0)), folge(3)
        tag(w, d[0])
        hatte = w.b.bot
        w.uhr(d[1], 560); w.tick(2)
        w.b.mensch_handelt(-menge)
        w.tick(12); lage(w, f"{menge:g} von Hand verkauft")
        gemerkt = passt(w) and abs(w.b.bot - w.journal) < 1e-6
        w.sperre.unlink(missing_ok=True)                    # hat der Bot deshalb nachgefragt: freigegeben
        w.b.mensch_handelt(2.0)
        if eingetragen:
            eigene_eintragen(w, 2.0)
        tag(w, d[2], n=12); lage(w, "Tag 3, Bot verkauft alles")
        if hatte < 3 or menge > 0.002 * hatte or not gemerkt or w.b.bot > 1e-6 or abs(w.b.mensch - 2.0) > 1e-9 or w.journal > 1e-6:
            schlimm.append(f"{menge:g} Stueck, eigene {'eingetragen' if eingetragen else 'nicht eingetragen'}: gemerkt {gemerkt}, Bot {w.b.bot:g}, "
                           f"Mensch {w.b.mensch:g} (soll 2), Journal {w.journal:g}")
        w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 4: {schlimm}")


@fall
def handverkauf_nach_altem_verkauf():
    """Ein Mensch hatte zwei eigene Stuecke im selben ETF (eingetragen), verkaufte sie im Februar und loeschte die Datei. Im Juni verkauft er ein
    halbes Stueck des Bots. Ins Journal gehoeren Kurs und Nummer dieses Verkaufs, nicht der Schnitt aus beiden."""
    schlimm = []
    for wie in ("geloescht", "leer"):
        for teile in (1, 2):                                # im Juni ein Verkauf, oder zwei kurz nacheinander
            w, d = welt((3,), tage=170), folge(130)
            w.b.mensch, w.b.einstand = 2.0, 1400.0; w.b._stand()
            w.uhr(d[0], 550); eigene_eintragen(w, 2.0)
            tag(w, d[0])
            tag(w, d[20], 700, 3)
            w.b.mensch_handelt(-2.0); w.b.einzahlen(-3000.0)
            if wie == "geloescht":
                (w.ordner / "eigene_bestaende.json").unlink()
            else:
                eigene_eintragen(w, 0.0)
            w.tick(4)
            tag(w, d[110], 700, 3)
            hatte = w.b.bot
            for kurs in (1700.0, 1720.0)[:teile]:
                w.m.preis = kurs
                w.b.mensch_handelt(-0.5 / teile); w.b.einzahlen(-0.5 / teile * kurs)
            nummern = {str(o["id"]) for o in w.b.orders if o["wer"] == "mensch"}
            w.tick(14); lage(w, f"Datei {wie}, {teile} Verkauf/Verkaeufe im Juni")
            zu = [dict(x) for x in w.e.journal.get_trades(limit=20) if x["exit_time"]]
            gebucht = sum(x["quantity"] for x in zu)
            kurs = sum(x["quantity"] * x["exit_price"] for x in zu) / gebucht if gebucht else 0.0
            soll = 1700.0 if teile == 1 else 1710.0
            ids = {i for x in zu for i in str(x["t212_exit_order_id"] or "").split(",")}
            if abs(gebucht - 0.5) > 1e-6 or abs(kurs - soll) > 0.01 or abs(w.b.bot - (hatte - 0.5)) > 1e-6 or not passt(w) or len(ids) != teile:
                schlimm.append(f"Datei {wie}, {teile}: gebucht {gebucht:g} zu {kurs:.2f} (soll 0.5 zu {soll:.2f}), Nummern {sorted(ids)} von {sorted(nummern)}, "
                               f"Bot {w.b.bot:g}, Journal {w.journal:g}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 4: {schlimm}")


@fall
def eigener_verkauf_ohne_nummer():
    """Der Bot verkauft einen Teil, die Antwort fehlt, und er bucht ihn nach dem Bestand, ohne die Order-Nummer zu kennen. Tage spaeter verkauft
    ein Mensch ein Zehntel vom Rest. In der Historie stehen beide Verkaeufe. Zieht der Bot auch seinen eigenen ab, bleibt vom Rest nichts
    uebrig, und um die Stuecke kuemmert sich niemand mehr."""
    schlimm = []
    for tage in (1, 3, 5, 8):                               # so viele Handelstage liegen dazwischen
        w, d = welt((3, *(1,) * 10)), folge(10)
        tag(w, d[0])
        w.uhr(d[1], 560)
        w.b.verzug.update(hist=600)                         # die Historie zeigt den Verkauf erst, wenn er gebucht ist
        w.b.antwort = ["post_504_da"]
        w.tick(8)
        gebucht = passt(w) and any(not a["order_id"] for a in w.zustand.get("ohne_id") or [])
        w.b.verzug.update(hist=0)
        for x in d[2:1 + tage]:
            tag(w, x)
        w.uhr(d[1 + tage], 560); w.tick(1)
        w.b.mensch_handelt(-round(w.b.bot / 10, 5))
        n = len(w.meldungen)
        w.tick(12); lage(w, f"{tage} Tage spaeter ein Zehntel von Hand verkauft")
        if not gebucht or w.b.bot < 0.5 or not passt(w):
            schlimm.append(f"nach {tage} Tagen: ohne Nummer gebucht {gebucht}, Bot {w.b.bot:g}, Journal {w.journal:g}, {[x[40:200] for _, _, x in w.meldungen[n:]]}")
        w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 4: {schlimm}")


@fall
def kill_verkauf_so_gross_wie_der_kauf():
    """Der Bot hat fuer fast denselben Betrag nachgekauft, den er schon hielt, da kommt der Kill-Switch. Der Kauf ist noch nirgends zu sehen, und
    der Notverkauf kommt nie an. Taucht der Kauf dann gerade zwischen dem Blick ins Depot und dem in die Historie auf, ist das Depot von eben
    zu alt: Es sieht genau so aus, als waere der Verkauf ausgefuehrt."""
    schlimm, laeufe = [], 0
    for mehr in (3.0, 200.0) if SCHRITT == 1 else (3.0,):   # der Mensch zahlt ein, so sind Kauf und Bestand ein bisschen verschieden
        for spaet in range(40, 100, 1 if SCHRITT == 1 else 2):
            for weg in ("post_504_weg", "post_timeout_weg"):
                laeufe += 1
                w, d = welt((1, 2, 2)), folge(3)
                tag(w, d[0])
                hatte = w.b.bot
                w.b.einzahlen(mehr)
                w.uhr(d[1], 560)
                w.b.verzug.update(pos=spaet, hist=spaet)
                gleich_nach_der_order(w)
                w.b.antwort = [weg]
                r = w.e.kill()
                Uhr.vor(600)
                kauf = w.b.posts[1][1]
                name = f"Kauf {kauf:g} zu {hatte:g}, Depot {spaet} s spaeter, {weg}"
                sag(f"   {name}: {r}, Bot besitzt danach {w.b.bot:g}, Journal {w.journal:g}")
                w.b.verzug.update(pos=0, hist=0)
                w.neustart()
                w.e._pause_event.set()                      # nur klaeren, nichts Neues kaufen
                tag(w, d[2], n=12); lage(w, "am naechsten Tag")
                if hatte < 1 or not passt(w) or (w.b.bot * w.b.kurs > 1 and not r["errors"]):
                    schlimm.append(f"{name}: Bot {w.b.bot:g}, Journal {w.journal:g}, {r}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {laeufe}: {schlimm[:4]}")


@fall
def kill_neben_gleich_grossem_teilverkauf():
    """Der Bot will die Haelfte verkaufen, die Antwort fehlt, und jemand drueckt den Kill-Switch. Der verkauft den Rest, fast genauso viele Stuecke
    oder genau gleich viele, und auch darauf kommt keine Antwort. Nur eine der beiden Orders kam an. Verwechselt der Bot sie, bucht er beide,
    und die Haelfte der Stuecke liegt da, ohne dass sich jemand um sie kuemmert."""
    schlimm, laeufe = [], 0
    for art, bar, stellen in (("fast gleich", 10000.0, 5), ("genau gleich", 7777.0, 3), ("Kill-Switch in zwei Teilen", 9900.0, 2)):
        for erste, zweite in (("post_504_weg", "post_504_da"), ("post_504_da", "post_504_weg")):
            for dauer, hist in ((0.6, 0), (0.6, 90000), (720, 0), (720, 90000)):      # Sekunden bis zur Ausfuehrung und bis zur Historie
                for umweg in (False, True) if not hist and stellen == 5 else (False,):      # der Kill-Switch braucht drei Versuche und sieht oefter nach
                    for neu in (False, True):               # startet das Programm danach neu?
                        laeufe += 1
                        w, d = welt((2, 1, 1), bar=bar), folge(3)
                        w.b.stellen = stellen
                        tag(w, d[0])
                        hatte, davor = w.b.bot, len(w.b.posts)
                        w.uhr(d[1], 560)
                        w.b.verzug.update(hist=hist)
                        w.b.antwort = [erste, *(["post_abgelehnt", "normal"] if umweg else []), zweite]
                        w.b.naechste = [[(25, 0, "CANCELLED")]] if umweg else []
                        w.b.naechste.insert(0 if "da" in erste else len(w.b.naechste), [(dauer, 1, None)])
                        gleich_nach_der_order(w)
                        r = w.e.kill()
                        a, b = -w.b.posts[davor][1], -w.b.posts[-1][1]
                        Uhr.vor(3600)
                        w.neustart() if neu else w.e._stop_event.clear()
                        w.s["strategy_mode"] = "swing"      # nur klaeren, nichts Neues kaufen oder verkaufen
                        w.tick(12); lage(w, "eine Stunde spaeter")
                        w.b.verzug.update(hist=min(hist, 3600))
                        tag(w, d[2], n=12); lage(w, "am naechsten Tag")
                        name = (f"{art}: Orders {a:g} ({erste}) und {b:g} ({zweite}) von {hatte:g}, ausgefuehrt nach {dauer:g} s, Historie {hist} s spaeter, "
                                f"Umweg {umweg}, Neustart {neu}")
                        sag(f"   {name}: {r}, Bot besitzt {w.b.bot:g}, Journal {w.journal:g}")
                        passt = {"fast gleich": a != b and abs(a - b) < 0.002 * a, "genau gleich": a == b}.get(art, True)
                        if not passt or not 0.4 * hatte < w.b.bot < 0.6 * hatte or not r["errors"] or abs(w.b.bot - w.journal) > 1e-5:
                            schlimm.append(f"{name}: Bot {w.b.bot:g}, Journal {w.journal:g}, {r}")
                        w.zu()
    # Das Depot zeigt den ersten Verkauf erst in dem Moment, in dem der Kill-Switch seine Menge ausrechnet. Der zweite kam nie an.
    for blick in (4, 5, 6):
        laeufe += 1
        w, d, n = welt((2, 1, 1), bar=7777.0), folge(3), [0]
        w.b.stellen = 3
        tag(w, d[0])
        w.uhr(d[1], 560)
        w.b.verzug.update(hist=90000, pos=600)
        w.b.antwort, w.b.naechste = ["post_504_da", "post_504_weg"], [[(0.6, 1, None)]]
        gleich_nach_der_order(w)

        def zeigen(wann, methode, pfad):
            n[0] += (wann, methode, pfad) == ("vor", "GET", "/equity/portfolio")
            if n[0] >= blick:
                w.b.verzug["pos"] = 0
        w.b.haken = zeigen
        w.e.kill()
        w.b.haken = lambda *a: None
        Uhr.vor(3600)
        w.e._stop_event.clear()
        w.s["strategy_mode"] = "swing"
        w.tick(12); tag(w, d[2], n=12); lage(w, f"Depot aktuell ab Blick {blick}")
        if abs(w.b.bot - w.journal) > 1e-5 or not w.b.bot:
            schlimm.append(f"Depot aktuell ab Blick {blick}: Bot {w.b.bot:g}, Journal {w.journal:g}")
        w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {laeufe}: {schlimm[:4]}")


@fall
def kill_bei_voller_platte_vergessen():
    """Der Kill-Switch verkauft, waehrend die Platte voll ist, und danach endet das Programm: Der Verkauf steht nirgends. Haelt ein Mensch denselben
    ETF, darf der Bot dessen Stuecke danach nicht verkaufen, weder nach der Taktik noch mit einem zweiten Kill-Switch."""
    schlimm, laeufe, voll, echt = [], 0, [False], (p.state_file.schreiben, p.jm.Journal.log_exit)
    vor_dem_start = "Kill-Switch vor dem ersten Durchlauf"  # sicherheitshalber noch einmal gedrueckt
    faelle = [(mensch, dauer, danach, True) for mensch in ("vorher", "nachher", "nie")      # wann kauft er drei Stueck?
              for dauer in (0.6, 1800, 7200)                # Ausfuehrung: sofort, nach dem Kill-Switch, erst nach dem Neustart
              for danach in ("Taktik verkauft", "Kill-Switch", vor_dem_start)]
    # Nennt die Liste der offenen Orders keine Herkunft (initiatedFrom), muss der Bot warten, bis der Verkauf in der Historie steht
    faelle += [(mensch, 7200, "Taktik verkauft", False) for mensch in ("vorher", "nachher", "nie")]

    def schreiben(*a, **k):
        if voll[0]:
            raise OSError(28, "No space left on device")
        return echt[0](*a, **k)

    def schliessen(*a, **k):
        if voll[0]:
            raise p.sqlite3.OperationalError("database or disk is full")
        return echt[1](*a, **k)
    p.state_file.schreiben, p.jm.Journal.log_exit = schreiben, schliessen
    try:
        for mensch, dauer, danach, herkunft in faelle:
            laeufe += 1
            w, d = welt((2, 2, 0)), folge(3)
            if not herkunft:
                w.b.get_antwort = lambda pfad, b=w.b: p.httpx.Response(200, json=[
                    {k: v for k, v in b._json(o).items() if k != "initiatedFrom"} for o in b.offen()]) if pfad == "/equity/orders" else None
            tag(w, d[0])
            w.uhr(d[1], 560)
            if mensch == "vorher":
                w.b.mensch_handelt(3.0)
            w.b.antwort, w.b.naechste, voll[0] = ["normal"], [[(dauer, 1, None)]], True
            w.e.kill()
            voll[0] = False
            Uhr.vor(3600)
            w.neustart()
            if danach == vor_dem_start:
                if mensch == "nachher":
                    w.b.mensch_handelt(3.0)
                w.e.kill()
                w.e._stop_event.clear()
            w.tick(12); lage(w, "nach dem Neustart")
            if mensch == "nachher" and danach != vor_dem_start:
                w.b.mensch_handelt(3.0)
            if danach == "Kill-Switch":
                w.tick(3); w.e.kill()
                w.e._stop_event.clear()
            tag(w, d[2], n=12); lage(w, "am naechsten Tag")
            if abs(w.b.mensch - (0.0 if mensch == "nie" else 3.0)) > 1e-6 or w.b.bot > 1e-5 or w.journal > 1e-5:
                schlimm.append(f"Mensch kauft {mensch}, Ausfuehrung nach {dauer:g} s, dann {danach}{'' if herkunft else ', ohne Herkunft'}: "
                               f"Mensch {w.b.mensch:g}, Bot {w.b.bot:g}, Journal {w.journal:g}")
            w.zu()
    finally:
        p.state_file.schreiben, p.jm.Journal.log_exit = echt
    return urteil(schlimm, f"{len(schlimm)} von {laeufe}: {schlimm[:4]}")


@fall
def vergessener_verkauf_und_kleiner_rest():
    """Trading 212 nimmt nur drei Nachkommastellen an, vom Bestand des Bots bleibt beim Verkauf ein Rest von gut einem Euro liegen. Den Verkauf
    macht der Kill-Switch bei voller Platte, nach dem Neustart findet ihn der Bot in der Historie. Dabei darf er den Rest nicht mit austragen."""
    schlimm = []
    for eigene in (0.0, 2.0):
        w, d = welt((3,)), folge(2)
        w.b.stellen = 3
        if eigene:
            w.b.mensch, w.b.einstand = eigene, 1500.0; w.b._stand()
            w.uhr(d[0], 550); eigene_eintragen(w, eigene)
        tag(w, d[0])
        w.uhr(d[1], 540); w.tick(1)
        w.b.bot = round(w.b.bot - 0.500156, 9); w.b._stand()      # Verkauf von Hand, schon gebucht: Es bleiben 0.000844 hinter der dritten Stelle
        for t in w.e.journal.get_all_open_trades():
            w.e.journal.scale_trade(t["id"], w.b.bot / float(t["quantity"]))
        w.uhr(d[1], 560)
        echt = p.state_file.schreiben, p.jm.Journal.log_exit

        def voll(*a, **k):
            raise OSError(28, "No space left on device")
        p.state_file.schreiben = p.jm.Journal.log_exit = voll
        try:
            r = w.e.kill()
        finally:
            p.state_file.schreiben, p.jm.Journal.log_exit = echt
        sag("   Kill-Switch meldet:", r)
        rest = w.b.bot
        w.neustart(); w.e._pause_event.set()                # der Bot laeuft wieder an, kauft aber nichts
        w.tick(14); lage(w, f"[eigene {eigene:g}] nach dem Neustart"); ablauf(w)
        unbekannt = [x for _, t, x in w.meldungen if "unbekannte" in t]
        if not 1.0 < rest * w.b.kurs < 2.0 or abs(w.journal - rest) > 1e-6 or unbekannt:
            schlimm.append(f"eigene {eigene:g}: Rest {rest:g} Stueck ({rest * w.b.kurs:.2f} €), Journal {w.journal:g}, Meldungen {unbekannt}")
        w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 2: {schlimm}")


@fall
def grund_warum_er_wartet():
    """Bei Trading 212 liegt ein Verkauf ueber die API, den der Bot nach einem Neustart nicht kennt. Nennt die Liste der offenen Orders keine Herkunft
    (initiatedFrom), wartet er zu Recht. Vorher stand als Grund da, die Order-Historie sei nicht abrufbar. Das gilt nur, wenn sie es ist."""
    schlimm = []
    for fehlt, soll in (("Herkunft", "Herkunft"), ("Historie", "Order-Historie ist nicht abrufbar")):
        w, d = welt((3, 1)), folge(2)
        tag(w, d[0])
        w.uhr(d[1], 560)
        w.b.naechste = [[(7200, 1, None)]]                  # wird erst zwei Stunden spaeter ausgefuehrt
        w.e.client.place_market_order(TK, -1.0)
        w.neustart()
        w.b.get_antwort = lambda pfad, b=w.b: (
            httpx.Response(200, json=[{k: v for k, v in b._json(o).items() if k != "initiatedFrom"} for o in b.offen()])
            if fehlt == "Herkunft" and pfad == "/equity/orders" else
            httpx.Response(502, text="Bad Gateway") if fehlt == "Historie" and pfad == "/equity/history/orders" else None)
        n = len(w.b.posts)
        w.tick(3)
        grund = w.e._etf_modus()._hindernis
        lage(w, f"{fehlt} fehlt"); sag("   ", grund)
        if soll not in grund or (fehlt == "Herkunft") == ("nicht abrufbar" in grund) or len(w.b.posts) != n:
            schlimm.append(f"{fehlt} fehlt: „{grund}“, neue Orders {len(w.b.posts) - n}")
        w.zu()
    return urteil(schlimm, f"falscher Grund: {schlimm}")


@fall
def absturz_beim_buchen_eines_handverkaufs():
    """Ein Mensch verkauft alle Stuecke des Bots, und waehrend der den Verkauf bucht, endet das Programm. Danach darf der Bot sie nicht ohne Freigabe
    zurueckkaufen. Hatte er vorher nach dem Bestand gefragt, ist die Frage damit vom Tisch: Sonst galt sie beim naechsten Kauf als laengst
    beantwortet, und er trug Stuecke aus, nach denen er nie gefragt hatte (Zufallsrunde vom 2026-12-29, Saat 222456)."""
    schlimm, laeufe, echt, bis_absturz = [], 0, (p.state_file.schreiben, p.jm.Journal.log_exit), [None]

    def schritt(wo):
        if bis_absturz[0] is not None:
            bis_absturz[0] -= 1
            if bis_absturz[0] == 0:
                raise Absturz(wo)

    def mit_schritt(fn, name):
        def f(*a, **k):
            schritt(f"vor {name}")
            r = fn(*a, **k)
            schritt(f"nach {name}")
            return r
        return f
    p.state_file.schreiben, p.jm.Journal.log_exit = mit_schritt(echt[0], "Datei"), mit_schritt(echt[1], "Journal")
    try:
        for gefragt in (False, True):
            for nr in range(1, 40):
                w, d, abgestuerzt = welt((3,)), folge(4), ""
                if gefragt:
                    w.b.mensch, w.b.einstand = 2.0, 1500.0; w.b._stand()
                    w.uhr(d[0], 550); eigene_eintragen(w, 2.0)
                tag(w, d[0])
                w.uhr(d[1], 560); w.tick(2)
                w.b.mensch_handelt(-(w.b.bot + w.b.mensch))
                if gefragt:                                 # Die 2 eigenen stehen noch in der Datei, also kann der Bot nicht wissen, wessen weg sind
                    w.tick(12)
                    assert w.sperre.exists() and w.zustand["frage"] == TK
                    (w.ordner / "eigene_bestaende.json").unlink()
                bis_absturz[0] = nr
                try:
                    w.tick(6)
                except Absturz as exc:
                    abgestuerzt = str(exc)
                bis_absturz[0] = None
                if not abgestuerzt:
                    w.zu()
                    break
                laeufe += 1
                fall_text = f"{'gefragt' if gefragt else 'nicht gefragt'}, Absturz {nr} ({abgestuerzt})"
                Uhr.vor(60)
                w.neustart()
                w.tick(8)
                tag(w, d[2]); lage(w, f"[{fall_text}] am naechsten Tag")
                if w.b.bot or w.journal or not w.sperre.exists():
                    schlimm.append(f"{fall_text}: ohne Freigabe Bot {w.b.bot:g}, Journal {w.journal:g}, Sperre {w.sperre.exists()}")
                    w.zu()
                    continue
                w.uhr(d[3], 550)
                eigene_eintragen(w, 1.0)                    # ein Irrtum: Er hat gar keine eigenen. Nach dem Kauf sieht es so aus, als fehlte ein Stueck
                w.sperre.unlink()
                tag(w, d[3], n=9); lage(w, "falsche Zahl in eigene_bestaende.json")
                if not w.b.bot or w.journal != w.b.bot:
                    schlimm.append(f"{fall_text}: gekauft {w.b.bot:g}, dann ohne Frage ausgetragen bis auf {w.journal:g}")
                w.tick(6)
                if not w.sperre.exists() or w.zustand["frage"] != TK:
                    schlimm.append(f"{fall_text}: fragt nicht nach dem fehlenden Stueck")
                w.zu()
    finally:
        p.state_file.schreiben, p.jm.Journal.log_exit = echt
    return urteil(schlimm or laeufe < 8, f"{len(schlimm)} von {laeufe}: {schlimm[:6]}")


@fall
def verkauf_ohne_nummer_nicht_nachgetragen():
    """Die Antwort auf einen Teilverkauf fehlte, der Bot buchte ihn nach dem Bestand und kennt seine Nummer nicht. Tage spaeter startet er neu und
    sucht nach vergessenen Verkaeufen. Diesen darf er nicht ein zweites Mal buchen."""
    schlimm = []
    for hist in (0, 90000):                                 # zeigt die Historie den Verkauf erst nach der Buchung?
        for pause in (1, 4):                                # Handelstage bis zum Neustart. Nach drei Tagen sucht der Bot die Nummer nicht mehr
            for zustand_weg in (False, True):
                w, d = welt((2, 1)), folge(3 + pause)
                tag(w, d[0])
                w.b.verzug.update(hist=hist)
                w.b.antwort, w.b.naechste = ["post_504_da"], [[(0.6, 1, None)]]
                tag(w, d[1], n=20)
                tag(w, d[2], n=12)
                hatte = (w.b.bot, w.journal)
                w.b.verzug.update(hist=0)
                Uhr.vor(pause * 86400)
                if zustand_weg:
                    (w.ordner / "etf_modus.json").unlink(missing_ok=True)
                w.neustart()
                tag(w, d[2 + pause], n=12); lage(w, "nach dem Neustart")
                if abs(w.b.bot - w.journal) > 1e-5 or abs(hatte[0] - w.b.bot) > 1e-6 or abs(hatte[0] - hatte[1]) > 1e-5:
                    schlimm.append(f"Historie {hist} s spaeter, {pause} Tage, Zustand weg {zustand_weg}: Bot {hatte[0]:g} -> {w.b.bot:g}, "
                                   f"Journal {hatte[1]:g} -> {w.journal:g}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 8: {schlimm[:4]}")


@fall
def platte_voll_vor_dem_senden():
    """Die Platte ist voll, als der Bot eine Order speichern will: Er sendet sie nicht. Drueckt danach jemand den Kill-Switch, muss alles verkauft
    werden. Haelt der Bot den Teil fuer schon unterwegs, bleibt er liegen. Ist wieder Platz, handelt er noch am selben Tag."""
    schlimm, voll, echt = [], [False], p.state_file.schreiben

    def schreiben(*a, **k):
        if voll[0]:
            raise OSError(28, "No space left on device")
        return echt(*a, **k)
    p.state_file.schreiben = schreiben
    try:
        for stufen in ((3, 2), (1, 3)):                     # ein Teilverkauf, ein Kauf
            for danach in ("Kill-Switch", "wieder Platz"):
                w, d = welt(stufen), folge(2)
                tag(w, d[0])
                hatte = w.b.bot
                w.uhr(d[1], 560); voll[0] = True
                w.tick(5)                                   # Plan, Schritte, Absicht: jedes Speichern scheitert
                gesendet = len(w.b.posts)
                r = {"errors": []}
                if danach == "Kill-Switch":
                    r = w.e.kill()
                    gut = w.b.bot < 1e-5 and not r["errors"]
                voll[0] = False
                if danach == "wieder Platz":
                    w.tick(4)
                    gut = len(w.b.posts) == gesendet + 1 and (w.b.bot - hatte) * (stufen[1] - stufen[0]) > 0 and passt(w)
                lage(w, f"{stufen}, {danach}"); ablauf(w)
                if gesendet != 1 or not gut:
                    schlimm.append(f"Stufe {stufen[0]} -> {stufen[1]}, {danach}: Bot {hatte:g} -> {w.b.bot:g}, Journal {w.journal:g}, Orders "
                                   f"{[q for _, q, _ in w.b.posts]}, {r['errors']}")
                w.zu()
    finally:
        p.state_file.schreiben = echt
    return urteil(schlimm, f"{len(schlimm)} von 4: {schlimm}")


@fall
def vergessener_verkauf_nach_spaet_gebuchtem():
    """Der Kill-Switch verkauft vor Boersenbeginn. Um neun wird die Order ausgefuehrt, nach dem Neustart bucht der Bot sie, und gleich danach kauft er
    wieder. Vergisst er spaeter einen Verkauf (Kill-Switch bei voller Platte), muss er ihn trotzdem finden: Der von vor dem Kauf zaehlt nicht mit."""
    schlimm, voll, echt = [], [False], (p.state_file.schreiben, p.jm.Journal.log_exit)

    def mit(fn):
        def ersatz(*a, **k):
            if voll[0]:
                raise OSError(28, "No space left on device")
            return fn(*a, **k)
        return ersatz
    p.state_file.schreiben, p.jm.Journal.log_exit = mit(echt[0]), mit(echt[1])
    try:
        for teil in (False, True):                          # verkauft der zweite Kill-Switch alles oder nur einen Teil?
            w, d = welt((3, 3, 3, 0)), folge(4)
            tag(w, d[0])
            w.uhr(d[1], 525)
            w.e.kill()                                      # wird um 09:00:05 ausgefuehrt
            w.uhr(d[1], 590); w.neustart(); w.tick(6); lage(w, "wieder gekauft")
            hatte = w.b.bot
            w.uhr(d[2], 560)
            w.b.naechste, voll[0] = [[(0.7, 0.4, None), (90, 0, "CANCELLED")] if teil else [(0.6, 1, None)]] * 3, True
            w.e.kill()
            voll[0], w.b.naechste = False, []
            Uhr.vor(1800)
            blieb = w.b.bot
            w.b.mensch_handelt(5.0)
            w.neustart(); w.tick(12); lage(w, "nach dem zweiten Neustart")
            zwischen = w.b.bot, w.journal
            tag(w, d[3], n=12); lage(w, "am naechsten Tag, Ziel 0"); ablauf(w)
            if (hatte < 1 or blieb > hatte * 0.7 or abs(zwischen[0] - zwischen[1]) > 1e-5 or abs(w.b.mensch - 5.0) > 1e-6 or w.b.bot > 1e-5
                    or w.journal > 1e-5):
                schlimm.append(f"{'ein Teil' if teil else 'alles'} verkauft: Bot {hatte:g} -> {blieb:g}, nach dem Neustart Bot {zwischen[0]:g}, Journal "
                               f"{zwischen[1]:g}, am Ende Bot {w.b.bot:g}, Journal {w.journal:g}, Mensch {w.b.mensch:g} (soll 5)")
            w.zu()
    finally:
        p.state_file.schreiben, p.jm.Journal.log_exit = echt
    return urteil(schlimm, f"{len(schlimm)} von 2: {schlimm}")


@fall
def mensch_handelt_waehrend_der_bestand_entscheidet():
    """Die Antwort auf eine Order fehlte, und sie kam nie an. Am naechsten Morgen entscheidet der Bestand. Kauft oder verkauft ein Mensch genau dann
    mehr als die gesuchte Menge, zeigt das Depot es eher als die Historie. Der Bot darf sich davon nichts gutschreiben, sondern wartet ein paar Minuten."""
    schlimm, laeufe = [], 0
    for art, stufen in (("Kauf", (1, 3)), ("Verkauf", (3, 1))):
        for nach in range(7):                               # so viele Durchlaeufe nach dem Neustart handelt er
            laeufe += 1
            w, d = welt(stufen), folge(4)
            w.b.mensch, w.b.einstand = 9.0, 1500.0; w.b._stand()
            w.uhr(d[0], 550); eigene_eintragen(w, 9.0)
            tag(w, d[0])
            hatte = w.journal
            w.uhr(d[1], 560)
            w.b.antwort = ["post_504_weg"]
            w.tick(2)
            menge = (w.zustand.get("absicht") or {}).get("stueck", 0.0) * (1.3 if art == "Kauf" else -1.3)
            w.b.verzug.update(hist=100)                     # die Historie zeigt alles erst nach 100 Sekunden
            w.uhr(d[2], 560); w.neustart(); w.tick(nach)
            w.b.mensch_handelt(menge)
            w.tick(14); lage(w, f"[{art}] Mensch handelte nach {nach} Durchlaeufen")
            am_tag = w.b.bot, w.journal
            w.uhr(d[2], 1030)                               # am Abend traegt er es ein
            eigene_eintragen(w, round(9.0 + menge, 5)); w.sperre.unlink(missing_ok=True)
            tag(w, d[3], n=12); lage(w, "am Tag danach"); ablauf(w)
            soll = 1 if art == "Kauf" else -1               # danach sendet der Bot seine Order noch einmal
            if (not menge or abs(am_tag[0] - am_tag[1]) > 1e-5 or abs(w.b.mensch - 9.0 - menge) > 1e-5 or not passt(w)
                    or (w.journal - hatte) * soll <= 0):
                schlimm.append(f"{art}, nach {nach} Durchlaeufen: am Tag selbst Bot {am_tag[0]:g}, Journal {am_tag[1]:g}, danach Bot {hatte:g} -> "
                               f"{w.b.bot:g}, Journal {w.journal:g}, Mensch {w.b.mensch:g} (soll {9.0 + menge:g})")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {laeufe}: {schlimm}")


@fall
def programm_endet_im_kill_switch():
    """Der Kill-Switch sucht noch nach dem Kauf von eben, da endet das Programm. Nach dem Neustart bleibt der Bot aus, und im Journal steht der Kauf
    nicht. Die Meldung muss ihn nennen, sonst weiss niemand von den Stuecken. Waehrend des Notverkaufs steht im Dashboard, dass er laeuft."""
    schlimm = []
    for stufe in (0, 1):
        for danach in (2, 12, 30):                          # so viele Sekunden nach dem Druecken endet das Programm
            w, d = welt((stufe, 3)), folge(2)
            tag(w, d[0])
            w.uhr(d[1], 560)
            w.b.verzug.update(pos=60, hist=60)
            gleich_nach_der_order(w)
            kauf, anfang, stand = w.b.posts[-1][1], Uhr.mono, []

            def weg(wann, methode, pfad):
                stand.append(w.e.state.last_error)
                if Uhr.mono - anfang > danach:
                    raise Absturz("Programm beendet")
            w.b.haken = weg
            try:
                w.e.kill()
                schlimm.append(f"Stufe {stufe}, {danach} s: der Kill-Switch war vorher fertig")
            except Absturz:
                pass
            w.b.haken = lambda *a: None
            Uhr.vor(300)
            n = len(w.meldungen)
            w.neustart()
            w.e.start(auto=True)
            text = " ".join(x for _, _, x in w.meldungen[n:])
            sag(f"   Stufe {stufe}, beendet nach {danach} s: {text}")
            if (w.b.bot < kauf or w.e.is_running() or f"noch unterwegs: {TK}: ETF-Order (KAUF {kauf:g})" not in text
                    or not stand or "Kill-Switch läuft" not in str(stand[0])):
                schlimm.append(f"Stufe {stufe}, {danach} s: Bot {w.b.bot:g}, Journal {w.journal:g}, Meldung „{text}“, im Dashboard „{stand[:1]}“")
            w.e._stop_event.set()
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 6: {schlimm}")


# ------------------------------------------------------------------------------------------------ Nachpruefung vom 30.12.2026
def mit_eigenen(w, stueck, d):
    """Der Mensch hat schon vor dem ersten Kauf des Bots eigene Stuecke im selben ETF, und sie sind eingetragen."""
    w.b.mensch, w.b.einstand = stueck, 1500.0; w.b._stand()
    w.uhr(d, 550); eigene_eintragen(w, stueck)


def fremde_aktie(w):
    """Im Depot liegen auch drei Aktien der Watchlist, die niemand eingetragen hat. Deshalb sperrt der Bot Kaeufe. Rueckgabe: die Liste davon,
    geleert sind sie verkauft. Die Watchlist gehoert zum laufenden Bot, nach einem Neustart also noch einmal aufrufen."""
    da, echt = [{"ticker": "AAPL_US_EQ", "quantity": 3.0, "averagePrice": 200.0, "currentPrice": 210.0, "ppl": 30.0}], type(w.b)._get

    def get(req, pfad):
        r = echt(w.b, req, pfad)
        return httpx.Response(200, json=[*r.json(), *da]) if pfad == "/equity/portfolio" and r.status_code == 200 else r
    w.b._get = get
    w.e.watchlist_getter = lambda: [{"t212_ticker": "AAPL_US_EQ", "yf_symbol": "AAPL"}]
    return da


def gekauft(w, ab):
    return [round(q, 5) for _, q, _ in w.b.posts[ab:] if q > 0]


@fall
def kauf_erst_nach_freigabe():
    """Ein Mensch verkauft ein Stueck des Bots, und der meldet: „Der Bot kauft erst nach Freigabe wieder.“ Das gilt auch, wenn vorher schon etwas
    anderes gesperrt war oder danach eine Frage dazukommt, die sich von selbst erledigt. Vorher ging die Sperre dabei verloren, und er kaufte
    das Stueck ohne Freigabe zurueck. Nach der Freigabe kauft er wieder."""
    schlimm = []
    for name in ("nur verkauft", "eigene nicht eingetragen", "andere Aktie nicht eingetragen", "Zustandsdatei war unlesbar", "anderer Kauf unklar",
                 "Depot danach leer", "Datei danach berichtigt"):
        for neustart in (False, True):                      # nach dem Verkauf startet das Programm neu
            w, d = welt((3,)), folge(8)
            tag(w, d[0])
            aktie = []
            w.uhr(d[1], 560)
            if name == "andere Aktie nicht eingetragen":
                aktie = fremde_aktie(w)
            if name == "Zustandsdatei war unlesbar":
                (w.ordner / "etf_modus.json").write_text("{kaputt", encoding="utf-8"); w.neustart()
            if name == "anderer Kauf unklar":               # noch vom Swing-Modus
                w.sperre.write_text(json.dumps({"gesperrt": True, "art": "kauf_unklar", "ticker": "AAPL_US_EQ", "grund": "Antwort fehlte",
                                                "zeit": "2027-01-12T10:00:00+00:00"}), encoding="utf-8")
            w.tick(4)
            w.uhr(d[1], 600)
            if name == "eigene nicht eingetragen":
                w.b.mensch_handelt(2.0)
                w.tick(4)
            war_gesperrt = w.sperre.exists()
            w.b.mensch_handelt(-1.0 - w.b.mensch)           # alle seine und ein Stueck des Bots
            w.tick(6)
            versprochen = any("kauft erst nach Freigabe wieder" in x for _, _, x in w.meldungen)
            n = len(w.b.posts)
            if neustart:
                w.neustart()
                if aktie:
                    aktie = fremde_aktie(w)
            if name == "Depot danach leer":                 # zwoelf Minuten lang: Der Bot fragt und zieht die Frage wieder zurueck
                bis = Uhr.mono + 720
                w.b.get_antwort = lambda pfad: httpx.Response(200, json=[]) if pfad == "/equity/portfolio" and Uhr.mono < bis else None
                w.tick(25)
            if name == "Datei danach berichtigt":           # kauft eigene, verkauft davon eins, wird gefragt und berichtigt die Datei
                w.b.mensch_handelt(2.0); eigene_eintragen(w, 2.0)
                w.tick(4)
                w.b.mensch_handelt(-1.0)
                w.tick(14)
                eigene_eintragen(w, 1.0)
            aktie.clear()                                   # verkauft: Seine Sperre dazu loest der Bot nach fuenf Durchlaeufen selbst
            for x in d[2:4]:
                tag(w, x, n=12)
            ohne = gekauft(w, n)
            w.uhr(d[4], 550)
            freigaben = 0
            while w.sperre.exists() and freigaben < 5:      # der Mensch loescht die Sperrdatei, wie es in der Meldung steht
                w.sperre.unlink(); freigaben += 1
                w.tick(2)
            tag(w, d[4], n=12); lage(w, f"[{name}{', Neustart' if neustart else ''}] nach der Freigabe"); ablauf(w)
            danach = gekauft(w, n)
            # Galt vorher schon eine Sperre aus einem anderen Grund, die der Bot auch selbst loesen koennte, braucht es zwei Freigaben
            erwartet = 2 if name == "anderer Kauf unklar" else 1
            if not versprochen or ohne or not danach or freigaben != erwartet or not passt(w) or war_gesperrt != (name not in (
                    "nur verkauft", "Depot danach leer", "Datei danach berichtigt")):
                schlimm.append(f"{name}{', Neustart' if neustart else ''}: ohne Freigabe gekauft {ohne}, danach {danach}, Freigaben {freigaben}, vorher gesperrt "
                               f"{war_gesperrt}, Bot {w.b.bot:g}, Journal {w.journal:g}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 14: {schlimm}")


@fall
def verkauf_trotz_offener_frage():
    """Dem Bot fehlen Stuecke, er hat gefragt, und der Mensch antwortet tagelang nicht. Kaeufe ruhen so lange. Ein faelliger Verkauf darf aber nicht
    warten: Der Bot verkauft, was sicher seins ist, und nie Stuecke des Menschen. Nach der Antwort kommt der Rest dran. Vorher stand er bis zur
    Antwort ganz still, auch bei Ziel 0. Galt schon eine andere Sperre, erfuhr der Mensch nicht einmal von der Frage."""
    schlimm = []
    for name in ("eigene verkauft", "vom Bot verkauft", "andere Aktie gesperrt", "danach selbst gekauft", "ohne Beleg"):
        for stufe in (0, 1):                                # ab dem vierten Tag ist das Ziel 0 oder 16,7 % statt 50 %
            for neustart in (False, True):
                w, d = welt((3, 3, 3, stufe)), folge(8)
                if name != "ohne Beleg":
                    mit_eigenen(w, 5.0, d[0])
                tag(w, d[0])
                w.uhr(d[1], 560)
                if name == "andere Aktie gesperrt":
                    fremde_aktie(w)
                w.tick(4)
                hatte, weg = w.b.bot, 2.0 if name == "danach selbst gekauft" else 1.0
                if name == "ohne Beleg":                    # die Historie zeigt den Verkauf nie
                    echt = type(w.b)._get

                    def get(req, pfad):
                        r = echt(w.b, req, pfad)
                        if pfad != "/equity/history/orders" or r.status_code != 200:
                            return r
                        return httpx.Response(200, json={"items": [z for z in r.json()["items"] if "IOS" not in json.dumps(z)], "nextPagePath": None})
                    w.b._get = get
                w.b.mensch_handelt(-weg); w.b.einzahlen(-1500.0 * weg)      # das Geld hebt er ab
                if name in ("vom Bot verkauft", "danach selbst gekauft"):      # welche es waren, weiss nur er
                    w.b.mensch, w.b.bot = 5.0, w.b.bot - weg
                if name == "danach selbst gekauft":         # und traegt sie nicht ein
                    w.tick(3); w.b.genommen = 0.0
                    w.b.mensch_handelt(1.5); w.b.einzahlen(2250.0)
                seine, sicher = w.b.mensch, hatte - weg     # so viele sind auf jeden Fall vom Bot
                w.tick(14)
                gefragt = any("unklar" in x and "Bestand" in x for _, x, _ in w.meldungen)
                if neustart:
                    w.neustart()
                    if name == "andere Aktie gesperrt":
                        fremde_aktie(w)
                n = len(w.b.posts)
                tag(w, d[2], n=14)
                vorher_gehandelt = len(w.b.posts) - n
                tag(w, d[3], n=16); tag(w, d[3], 1032, 3)
                tag(w, d[4], n=14)
                kapital = w.b.bar + sicher * 1500.0         # damit rechnet der Bot: Bargeld und seine sicheren Stuecke
                verkauft = -sum(q for _, q, _ in w.b.posts[n:])
                soll = sicher if stufe == 0 else sicher - kapital_ziel(w, sicher, verkauft)
                lage(w, f"[{name}, Stufe {stufe}{', Neustart' if neustart else ''}] fuenfter Tag, noch keine Antwort")
                mensch_ok = abs(w.b.mensch - seine) < 1e-6
                eigene_eintragen(w, round(seine, 6)); w.sperre.unlink(missing_ok=True)      # seine Antwort: So viele sind meine
                w.b.genommen = 0.0
                tag(w, d[5], n=16); tag(w, d[6], n=8); lage(w, "nach der Antwort"); ablauf(w)
                anteil = w.b.bot * 1500.0 / (w.b.bar + w.b.bot * 1500.0)
                if (not gefragt or vorher_gehandelt or abs(verkauft - soll) > 0.01 or gekauft(w, n) and stufe == 0 or not mensch_ok
                        or abs(w.b.mensch - seine) > 1e-6 or not passt(w) or abs(anteil - stufe / 6) > 0.055):
                    schlimm.append(f"{name}, Ziel {stufe / 6:.0%}{', Neustart' if neustart else ''}: gefragt {gefragt}, ohne Antwort verkauft {verkauft:g} "
                                   f"(soll {soll:g}), am Ende Bot {w.b.bot:g} ({anteil:.0%}), Journal {w.journal:g}, Mensch {w.b.mensch:g} (soll {seine:g})")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 20: {schlimm}")


def kapital_ziel(w, sicher, verkauft):
    """So viele Stuecke behaelt der Bot bei Ziel 16,7 %, gerechnet mit dem Bargeld vor dem Verkauf und seinen sicheren Stuecken."""
    bar = w.b.bar - verkauft * 1500.0
    return (bar + sicher * 1500.0) / 6 / 1500.0


@fall
def falsch_berichtigt():
    """Der Mensch hat zwei eigene Stuecke verkauft und wird gefragt. Er berichtigt die Datei, vertut sich aber (3,5 statt 3). Der Bot muss ihm das
    gleich sagen, nicht erst am naechsten Tag."""
    w, d = welt((3,)), folge(3)
    mit_eigenen(w, 5.0, d[0])
    tag(w, d[0])
    w.uhr(d[1], 600)
    w.b.mensch_handelt(-2.0); w.b.einzahlen(-3000.0)
    w.tick(14)
    gefragt, n = w.sperre.exists(), len(w.meldungen)
    eigene_eintragen(w, 3.5)
    w.tick(14)
    texte = [x for _, t, x in w.meldungen[n:] if "unklar" in t]
    eigene_eintragen(w, 3.0)
    w.tick(4); lage(w, "richtig berichtigt"); ablauf(w)
    fehler = not gefragt or len(texte) != 1 or "3.5 deine" not in texte[0] or w.sperre.exists() or not passt(w)
    w.zu()
    return urteil(fehler, f"gefragt {gefragt}, Meldungen nach der falschen Zahl: {texte}, Sperre am Ende {w.sperre.exists()}")


@fall
def kill_zweimal_neben_uneingetragenen():
    """Im selben ETF liegen fuenf Stuecke eines Menschen, die er noch nicht eingetragen hat. Die Antwort auf den Verkauf des Kill-Switch fehlt, und die
    Historie hinkt Stunden hinterher. Nach elf Minuten drueckt er noch einmal. Kommt das Depot leer an, ging derselbe Verkauf vorher ein zweites Mal
    raus, auf Kosten des Menschen. Zeigt das Depot noch alles, kam der erste wohl nie an: Dann geht er neu raus, und der Bot sagt es dazu."""
    schlimm = []
    for kam_an in (True, False):
        for leer in (True, False):
            for neustart in (False, True):
                w, d = welt((3,)), folge(4)
                tag(w, d[0])
                w.b.mensch, w.b.einstand = 5.0, 1500.0; w.b._stand()      # geschenkt, damit das Bargeld gleich bleibt
                w.uhr(d[1], 560); w.tick(4)
                hatte, n, seit = w.b.bot, len(w.b.posts), Uhr.mono
                w.b.antwort = ["post_504_da" if kam_an else "post_504_weg"]
                w.b.verzug.update(hist=4 * 3600)
                if leer:
                    w.b.get_antwort = lambda pfad: httpx.Response(200, json=[]) if (pfad in ("/equity/portfolio", "/equity/positions") and len(w.b.posts) > n
                                                                                    and Uhr.mono - seit < 3600) else None
                erst = w.e.kill()
                Uhr.vor(660)
                if neustart:
                    w.neustart()
                r = w.e.kill()
                rest, orders = w.b.bot, [round(q, 5) for _, q, _ in w.b.posts[n:]]
                name = f"{'angekommen' if kam_an else 'nie angekommen'}, Depot {'leer' if leer else 'richtig'}{', Neustart' if neustart else ''}"
                sag(f"   {name}: erst {erst}, dann {r}, Bot {rest:g}, Mensch {w.b.mensch:g}")
                Uhr.vor(3700); w.b.verzug.update(hist=0)
                w.neustart(); w.e._stop_event.clear(); w.e._pause_event.set()      # danach laeuft er wieder, kauft aber nichts
                for x in d[2:]:
                    tag(w, x, n=14)
                lage(w, "zwei Tage spaeter"); ablauf(w)
                zweimal = not kam_an and not leer           # nur dann ist klar, dass der erste nicht ankam
                gesagt = any("noch einmal" in x for x in r["errors"])
                falsch = bool(rest * 1500 > 1 and not r["errors"])      # „verkauft“, obwohl noch etwas da liegt
                if (w.b.mensch != 5.0 or not hatte or len(orders) != (2 if zweimal else 1) or gesagt != zweimal or falsch or (zweimal and rest > 1e-6)
                        or abs(w.b.bot - w.journal) > 1e-4):
                    schlimm.append(f"{name}: Orders {orders}, gemeldet {r['closed_positions']} {[x[:120] for x in r['errors']]}, Bot {rest:g} -> {w.b.bot:g}, "
                                   f"Journal {w.journal:g}, Mensch {w.b.mensch:g} (soll 5)")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 8: {schlimm}")


@fall
def kill_nach_verlorenem_teilverkauf():
    """Der Bot verkauft einen Teil, die Antwort fehlt. Die Order kam an, Trading 212 zeigt sie aber 25 Minuten lang nirgends. Nach zwoelf Minuten
    drueckt jemand den Kill-Switch: Der haelt sie fuer verloren und verkauft alles. Liegen im selben ETF Stuecke eines Menschen, trifft es die. Das
    laesst sich nicht verhindern, aber vorher stand in der Antwort „Es wird kein zweiter gesendet“. Und taucht der Teilverkauf danach auf, traegt der
    Bot ihn jetzt auch ohne Neustart nach."""
    schlimm = []
    for mensch, eingetragen in ((0.0, False), (5.0, True), (5.0, False)):
        for neustart in (False, True):
            w, d = welt((3, 1)), folge(4)
            if eingetragen:
                mit_eigenen(w, mensch, d[0])
            tag(w, d[0])
            if mensch and not eingetragen:
                w.b.mensch, w.b.einstand = mensch, 1500.0; w.b._stand()      # geschenkt, damit das Bargeld gleich bleibt
            w.uhr(d[1], 560)
            w.b.antwort, n = ["post_504_da"], len(w.b.posts)
            w.b.verzug.update(pos=1500, hist=1500)
            w.tick(3)
            Uhr.vor(720)
            r = w.e.kill()
            w.b.verzug.update(pos=0, hist=0)
            Uhr.vor(1800)
            if neustart:
                w.neustart()
            w.e._stop_event.clear(); w.e._pause_event.set()
            w.tick(16)
            for x in d[2:]:
                tag(w, x, n=14)
            name = f"Mensch {mensch:g}{' eingetragen' if eingetragen else ''}{', Neustart' if neustart else ''}"
            lage(w, f"[{name}]"); sag(f"    Antwort {r}"); ablauf(w)
            orders = [round(q, 5) for _, q, _ in w.b.posts[n:]]
            gesagt = any("noch einmal" in x for x in r["errors"]) and not any("kein zweiter" in x for x in r["errors"])
            if len(orders) < 2 or not r["errors"] or gesagt != bool(mensch) or not passt(w) or (not mensch and w.sperre.exists()):
                schlimm.append(f"{name}: Orders {orders}, gemeldet {[x[:90] for x in r['errors']]}, Bot {w.b.bot:g}, Journal {w.journal:g}, Mensch {w.b.mensch:g}, "
                               f"Sperre {w.sperre.exists()}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 6: {schlimm}")


@fall
def kill_ohne_depot_bei_offener_frage():
    """Es fehlt ein Stueck des Bots, und er hat schon danach gefragt. Dann zeigt Trading 212 das Depot nicht, und jemand drueckt den Kill-Switch. Der
    verkaufte laut Journal, also mehr, als dem Bot gehoert. Liegen dort auch Stuecke eines Menschen, traf es die (Saat 511650). Liegt sonst nichts
    dort, lehnte Trading 212 die Order ganz ab, und alles blieb liegen. Jetzt gilt, was beim Fragen noch da war."""
    schlimm = []
    for mensch, danach in ((0.0, None), (2.0, None), (2.0, {})):      # danach: so hat er seine Datei nach der Frage berichtigt
        for stumm in ("nicht abrufbar", "leer"):
            for neustart in (False, True):
                w, d = welt((3,)), folge(4)
                if mensch:
                    mit_eigenen(w, mensch, d[0])
                tag(w, d[0])
                hatte = w.b.bot
                w.uhr(d[1], 560)
                w.b.verzug.update(hist=4 * 3600)
                w.b.mensch_handelt(-mensch - 1.0)           # seine eigenen und eines vom Bot
                w.tick(16)
                gefragt = any("unklar" in t for _, t, _ in w.meldungen)
                if danach is not None:
                    (w.ordner / "eigene_bestaende.json").write_text(json.dumps(danach), encoding="utf-8")
                    w.b.mensch, w.b.einstand = 1.5, 1500.0; w.b._stand()      # und noch einmal gekauft, das weiss der Bot nicht
                kaputt = httpx.Response(502, text="Bad Gateway") if stumm == "nicht abrufbar" else httpx.Response(200, json=[])
                w.b.get_antwort = lambda pfad: kaputt if pfad in ("/equity/portfolio", "/equity/positions") else None
                if neustart:
                    w.neustart()
                seine, n = w.b.mensch, len(w.b.posts)
                r = w.e.kill()
                name = f"Mensch hatte {mensch:g}{', Datei berichtigt, neu gekauft' if danach is not None else ''}, Depot {stumm}{', Neustart' if neustart else ''}"
                lage(w, f"[{name}]"); sag(f"    Antwort {r}"); ablauf(w)
                orders, soll = [round(q, 5) for _, q, _ in w.b.posts[n:]], round(hatte - 1 - (mensch if danach is None else 0.0), 5)
                if (not gefragt or orders != [-soll] or w.b.mensch != seine or abs(w.b.bot - (hatte - 1 - soll)) > 1e-4
                        or not any("NICHT verkauft" in x for x in r["errors"])):
                    schlimm.append(f"{name}: gefragt {gefragt}, Orders {orders} (soll {-soll}), gemeldet {[x[:80] for x in r['errors']]}, Bot {hatte:g} -> "
                                   f"{w.b.bot:g}, Mensch {seine:g} -> {w.b.mensch:g}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 12: {schlimm}")


@fall
def kill_kurz_vor_boersenschluss():
    """Kill-Switch um 17:28, die Antwort fehlt. Trading 212 fuehrt den Verkauf erst am naechsten Morgen aus und zeigt ihn dann noch eine Weile nirgends.
    Vorher galt er da schon als nie angekommen, weil er von vor Boersenschluss war: Der Bot verkaufte ein zweites Mal, auch Stuecke des Menschen."""
    schlimm = []
    for eigene in (0.0, 5.0):
        for spaeter in (0, 480, 720, 1500):                 # so viele Sekunden nach der Ausfuehrung zeigen es Depot und Historie
            w, d = welt((3, 3, 0)), folge(5)
            if eigene:
                mit_eigenen(w, eigene, d[0])
            tag(w, d[0]); tag(w, d[1], n=4)
            w.uhr(d[1], 1048)
            morgens = p.datetime(d[2].year, d[2].month, d[2].day, 9, 0, 5, tzinfo=p.BERLIN).timestamp() - Rechner.wahr()
            w.b.naechste, w.b.antwort, n = [[(morgens, 1, None)]], ["post_504_da"], len(w.b.posts)
            r = w.e.kill()
            w.b.verzug.update(pos=spaeter, hist=spaeter)
            w.uhr(d[2], 545)
            w.neustart(); w.e._stop_event.clear(); w.e._pause_event.clear()
            w.tick(60)
            for x in d[3:]:
                tag(w, x, n=14)
            lage(w, f"[Mensch {eigene:g}, {spaeter} s spaeter zu sehen]"); ablauf(w)
            orders = [round(q, 5) for _, q, _ in w.b.posts[n:]]
            if not r["errors"] or len(orders) != 1 or w.b.mensch != eigene or w.b.bot > 1e-6 or not passt(w) or w.sperre.exists():
                schlimm.append(f"Mensch {eigene:g}, {spaeter} s spaeter zu sehen: Orders {orders}, Bot {w.b.bot:g}, Journal {w.journal:g}, Mensch {w.b.mensch:g}, "
                               f"Sperre {w.sperre.exists()}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 8: {schlimm}")


@fall
def kurs_beim_ersten_kauf_weit_daneben():
    """Der Kurs von Yahoo liegt beim ersten Kauf mehrere Prozent neben dem echten, und die Order-Historie zeigt die Ausfuehrung erst spaeter. Was wirklich
    bezahlt wurde, steht als Durchschnittskurs im Depot. Vorher hielt der Bot den ab 5 % Abstand fuer falsch, trug seinen eigenen ein und sagte
    nichts. Wartete eine Order lange, hiess es, Yahoo sei schuld. Dabei war nur der Kurs weitergelaufen."""
    schlimm, echt = [], be.fetch_candles
    for spaeter in (0, 30, 300):                            # so viele Sekunden nach dem Depot zeigt es die Historie
        for daneben in (-6.5, -5.5, -3.0, -1.5, 1.5, 3.0, 5.5, 6.5):
            w = welt((3,))
            w.uhr(START, 560)
            yahoo = w.y
            be.fetch_candles = lambda s, tf, *a, **k: yahoo(s, tf, *a, **k) * (1 + daneben / 100 if tf == "5m" and s == ETF else 1)
            w.b.verzug.update(hist=spaeter)
            w.tick(8)
            preise = [round(t["entry_price"], 2) for t in w.lose]
            bezahlt = [o["kurs"] for o in w.b.orders if o["filled"]]
            gemeldet = any("zu anderem Kurs gekauft" in t for _, t, _ in w.meldungen)
            lage(w, f"[Yahoo {daneben:+g} %, Historie {spaeter} s spaeter]")
            if preise != bezahlt or not bezahlt or gemeldet != (abs(1 / (1 + daneben / 100) - 1) > 0.02):
                schlimm.append(f"Yahoo {daneben:+g} %, Historie {spaeter} s spaeter: im Journal {preise}, bezahlt {bezahlt}, gemeldet {gemeldet}")
            w.zu()
    be.fetch_candles = echt
    w, d = welt((1, 3)), folge(2)                           # haelt schon Stuecke, der Kurs kommt also von Trading 212
    tag(w, d[0])
    w.uhr(d[1], 560)
    w.b.naechste = [[(2700, 1, None)]]
    w.tick(10)
    w.m.preis = 1545.0
    w.tick(45); lage(w, "Order wartete 45 Minuten"); ablauf(w)
    texte = [x for _, t, x in w.meldungen if "zu anderem Kurs gekauft" in t]
    if len(texte) != 1 or "gewartet" not in texte[0]:
        schlimm.append(f"Order wartete 45 Minuten, der Kurs stieg um 3 %: {texte}")
    w.zu()
    return urteil(schlimm, f"{len(schlimm)}: {schlimm}")


@fall
def kill_neben_verlorenem_teilverkauf():
    """Der Bot verkauft einen Teil, die Antwort fehlt, die Order kam nie an. Kurz bevor er sie nach zehn Minuten aufgibt, drueckt jemand den
    Kill-Switch: Der verkauft den Rest, und Trading 212 fuehrt ihn erst nur zum Teil aus. Diese Bewegung im Depot hielt der Bot fuer den verlorenen
    Teilverkauf und buchte ihn. Am Ende lagen Stuecke im Depot, die nicht mehr im Journal standen (Saat 501754)."""
    schlimm, runden = [], 0
    for anteil, danach in ((0.6, 1), (0.6, "CANCELLED"), (0.3, 1), (0.5, 1), (0.9, 1)):      # so viel sofort, dann der Rest oder das Ende
        for zuvor in (565, 580, 588, 594, 598):             # so viele Sekunden vor dem Druck ging der Teilverkauf raus
            for verzug in (0, 300):                         # so lange zeigt die Historie Orders noch nicht
                w, d = welt((3, 2)), folge(4)
                tag(w, d[0])
                w.uhr(d[1], 560)
                w.b.verzug.update(hist=verzug)
                w.b.antwort, n = ["post_504_weg"], len(w.b.posts)
                while len(w.b.posts) == n:
                    w.tick(1)
                Uhr.vor(max(0.0, w.b.posts[n][0] + zuvor - Rechner.wahr()))
                w.b.naechste = [[(0.7, anteil, None), (400, 1, None) if danach == 1 else (60, 0, danach)]]
                r = w.e.kill()
                nach_kill = w.b.bot
                w.b.naechste = []
                Uhr.vor(1800)
                w.e._stop_event.clear(); w.e._pause_event.set()
                w.tick(16)
                for x in d[2:]:
                    tag(w, x, n=14)
                name = f"{anteil:.0%} sofort, dann {'der Rest' if danach == 1 else danach}, Druck nach {zuvor} s, Historie {verzug} s spaeter"
                lage(w, f"[{name}]"); sag(f"    Antwort {r}"); ablauf(w)
                runden += 1
                if not passt(w) or w.sperre.exists() or (nach_kill > 1e-3 and not r["errors"]):
                    schlimm.append(f"{name}: Bot {w.b.bot:g}, Journal {w.journal:g}, Sperre {w.sperre.exists()}, nach dem Druck noch {nach_kill:g} da, "
                                   f"gemeldet {[x[:90] for x in r['errors']]}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm}")


@fall
def erst_verkauft_dann_mehr_gekauft():
    """Ein Mensch verkauft in der App Stuecke des Bots und kauft gleich danach selbst welche, mehr als er verkauft hat. Im Depot fehlt dann nichts, es
    liegt mehr da. Der Bot fragte nur, wem das Mehr gehoert, und verkaufte am naechsten Tag laut Journal, also auch Stuecke des Menschen (Saat 500433).
    Oder er rechnete mit Stuecken, die er nicht mehr hatte (Saat 501849)."""
    schlimm, runden = [], 0
    for eingetragen, verkauft, gekauft, weg in ((0.0, 0.3, 2.0, 0.3), (2.0, 2.3, 5.0, 0.3), (2.0, 1.0, 5.0, 0.0), (0.0, 0.0, 2.0, 0.0)):      # weg: davon des Bots
        for dazwischen in (0, 2):                           # so viele Durchlaeufe zwischen Verkauf und Kauf
            for spaeter in (0, 1800):                       # so lange zeigt die Historie Orders noch nicht
                for danach in ("laeuft weiter", "Neustart", "erst am naechsten Tag"):
                    w, d = welt((3, 0)), folge(3)
                    if eingetragen:
                        mit_eigenen(w, eingetragen, d[0])
                    tag(w, d[0])
                    hatte = w.b.bot
                    w.b.verzug.update(hist=spaeter)
                    w.uhr(d[0], 720)
                    if verkauft:
                        w.b.mensch_handelt(-verkauft)
                    w.tick(dazwischen); Uhr.vor(20)
                    w.b.mensch_handelt(gekauft)
                    if danach == "Neustart":
                        w.neustart()
                    if danach != "erst am naechsten Tag":
                        w.tick(50)
                    name = f"{eingetragen:g} eingetragen, verkauft {verkauft:g}, {dazwischen} Durchlaeufe spaeter {gekauft:g} gekauft, Historie {spaeter} s, {danach}"
                    lage(w, f"[{name}]")
                    gemerkt = danach == "erst am naechsten Tag" or abs(w.journal - (hatte - weg)) < 1e-4
                    seine, n = w.b.mensch, len(w.b.posts)
                    w.b.verzug.update(hist=0)
                    tag(w, d[1], n=14)
                    lage(w, "naechster Tag"); ablauf(w)
                    orders = [round(q, 5) for _, q, _ in w.b.posts[n:]]
                    gesagt = sum("außerhalb des Bots verkauft" in x for _, _, x in w.meldungen)
                    runden += 1
                    if (not gemerkt or orders != [-round(hatte - weg, 5)] or w.b.mensch != seine or abs(w.b.bot) > 1e-4 or w.lose or gesagt != (weg > 0)):
                        schlimm.append(f"{name}: gemerkt {gemerkt}, Orders {orders} (soll {-round(hatte - weg, 5)}), Mensch {seine:g} -> {w.b.mensch:g}, "
                                       f"Bot {w.b.bot:g}, Journal {w.journal:g}, {gesagt} Mal gemeldet")
                    w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm}")


@fall
def zweiter_handverkauf():
    """Ein Mensch verkauft in einer Order alle eigenen Stuecke und einige des Bots, und spaeter noch einmal welche des Bots. Beim zweiten Mal zaehlte die
    erste Order nicht mit, der Bot hielt die eigenen Stuecke von damals fuer noch vorhanden. Hatte der Mensch seine Datei in der Zwischenzeit
    berichtigt, trug der Bot alles aus, was er noch hatte, und niemand verwaltete es mehr (Saat 522696)."""
    schlimm, runden = [], 0
    for datei in ("nie eine", "berichtigt", "geloescht"):
        for spaeter in (0, 1800):
            for neustart in (False, True):
                w, d = welt((3, 3, 3)), folge(4)
                if datei != "nie eine":
                    mit_eigenen(w, 2.0, d[0])
                tag(w, d[0])
                hatte = w.b.bot
                w.b.verzug.update(hist=spaeter)
                if datei != "nie eine":                      # er verkauft seine und berichtigt die Datei
                    w.uhr(d[0], 700)
                    w.b.mensch_handelt(-2.0)
                    pfad = w.ordner / "eigene_bestaende.json"
                    pfad.write_text("{}", encoding="utf-8")
                    os.utime(pfad, (time.time(), time.time()))      # gespeichert nach der virtuellen Uhr
                    if datei == "geloescht":
                        pfad.unlink()
                    w.tick(40)
                w.uhr(d[0], 800)
                w.b.mensch_handelt(1.0)                      # kauft neue, traegt sie nicht ein
                w.tick(40)
                w.b.mensch_handelt(-1.4)                     # die und 0,4 des Bots
                w.tick(50)
                erst = w.journal
                w.sperre.unlink(missing_ok=True)             # gibt frei
                if neustart:
                    w.neustart()
                w.uhr(d[1], 1000)
                w.b.mensch_handelt(-0.3)                     # noch einmal 0,3 des Bots
                w.tick(50)
                name = f"Datei {datei}, Historie {spaeter} s spaeter{', Neustart' if neustart else ''}"
                lage(w, f"[{name}]"); ablauf(w)
                runden += 1
                texte = [x for _, _, x in w.meldungen if "außerhalb des Bots verkauft" in x]
                if abs(erst - (hatte - 0.4)) > 1e-4 or abs(w.b.bot - (hatte - 0.7)) > 1e-4 or not passt(w) or len(texte) != 2 or "0.3 " not in texte[1]:
                    schlimm.append(f"{name}: Bot hatte {hatte:g}, nach dem ersten Mal im Journal {erst:g}, jetzt Bot {w.b.bot:g}, Journal {w.journal:g}, "
                                   f"gemeldet {[x[:60] for x in texte]}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm}")


# ------------------------------------------------------------------------------------------------ gefunden beim Schliessen der Testluecken, 30.12.2026
class Vergeben:
    """Statt der Order-Sperre des Bots: Sein Thread haengt in einer Anfrage und gibt sie nicht her."""
    def acquire(self, *a, **k):
        return False

    def __enter__(self):
        raise AssertionError("Der Kill-Switch wartet auf eine Sperre, die der haengende Bot-Thread haelt")

    def __exit__(self, *a):
        pass


@fall
def kill_neben_halb_eingetragener_order():
    """Eine Order steht schon im Journal, ist in etf_modus.json aber noch nicht abgehakt: Das Journal faellt genau dazwischen aus, oder das Programm
    endet dort. Dann drueckt jemand den Kill-Switch, und der kann sie nicht vorher klaeren: Trading 212 zeigt das Depot gerade nicht, oder der
    Bot-Thread haengt. Spaeter zaehlte der Bot sie noch einmal, hielt verkaufte Stuecke fuer seine und verkaufte Stuecke eines Menschen."""
    schlimm, runden, stand, J = [], 0, [""], p.jm.Journal
    echt = {name: getattr(J, name) for name in ("log_entry", "log_exit", "_connect")}

    def eintragen(name):
        def f(self, *a, **k):
            nr = echt[name](self, *a, **k)
            if stand[0] == "Programm endet":
                stand[0] = ""
                raise Absturz("gleich nach dem Eintrag ins Journal")
            if stand[0] == "Journal faellt aus":
                stand[0] = "weg"
            return nr
        return f

    def verbinden(self):
        if stand[0] == "weg":
            raise sqlite3.OperationalError("unable to open database file")
        return echt["_connect"](self)
    J.log_entry, J.log_exit, J._connect = eintragen("log_entry"), eintragen("log_exit"), verbinden
    try:
        for stufen in ((1, 3, 0), (3, 1, 0)):               # Zukauf oder Teilverkauf, am naechsten Tag soll alles weg
            for wie in ("Journal faellt aus", "Programm endet"):
                for warum, sekunden in (("Bot haengt", 0), ("Depot weg", 8), ("Depot weg", 14), ("Depot weg", 25), ("Depot weg", 90)):
                    w, d = welt(stufen), folge(3)
                    tag(w, d[0])
                    w.uhr(d[1], 560)
                    stand[0], abgestuerzt = wie, False
                    try:
                        for _ in range(5):
                            w.tick(1)
                            if stand[0] != wie:
                                break
                    except Absturz:
                        abgestuerzt = True
                    stand[0] = ""
                    if abgestuerzt:
                        Uhr.vor(60); w.neustart()
                    hatte, offen = w.b.bot, w.zustand["absicht"]
                    assert offen and abs(w.journal - hatte) < 1e-6 and abgestuerzt == (wie == "Programm endet"), (offen, w.journal, hatte)
                    w.b.mensch_handelt(4.0)                 # eigene Stuecke, nicht eingetragen
                    if warum == "Bot haengt":
                        sperre, w.e._order_lock = w.e._order_lock, Vergeben()
                        r = w.e.kill()
                        w.e._order_lock = sperre
                    else:
                        ende = Uhr.mono + sekunden
                        w.b.get_antwort = lambda pfad: httpx.Response(503, text="") if pfad == "/equity/portfolio" and Uhr.mono < ende else None
                        r = w.e.kill()
                        w.b.get_antwort = lambda pfad: None
                    falsch = bool(r["closed_positions"]) and w.b.bot > 1e-6      # „geschlossen“, obwohl noch Stuecke des Bots da sind
                    Uhr.vor(60)
                    w.neustart()
                    w.tick(4)
                    tag(w, d[2], n=10)
                    zu = sum(t["quantity"] for t in w.e.journal.get_trades(limit=50) if t["status"] == "closed")
                    verkauft = -sum(q for _, q, _ in w.b.posts if q < 0)
                    name = f"{'Zukauf' if stufen[0] == 1 else 'Teilverkauf'}, {wie}, {warum}{f' {sekunden} s' if sekunden else ''}"
                    lage(w, f"[{name}]"); sag(f"    Antwort {r}"); ablauf(w)
                    runden += 1
                    if w.b.mensch != 4.0 or w.b.bot > 1e-6 or w.journal > 1e-6 or abs(zu - verkauft) > 1e-5 or w.e._etf_modus()._offene() or falsch:
                        schlimm.append(f"{name}: Mensch {w.b.mensch:g} (soll 4), Bot {w.b.bot:g}, Journal {w.journal:g}, verkauft {verkauft:g}, eingetragen {zu:g}, Antwort {r}")
                    w.zu()
    finally:
        for name, fn in echt.items():
            setattr(J, name, fn)
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm}")


@fall
def rest_vom_runden_neben_eigenen():
    """Im Depot liegt ein Hauch weniger als im Journal (vom Runden), und ein Mensch hat eigene Stuecke im selben ETF eingetragen. Verkaufte der Bot
    alles, blieb der Hauch im Journal stehen. Nach zehn Durchlaeufen fragte er danach und kaufte bis zur Antwort nichts mehr."""
    schlimm = []
    for eigene in (0.0, 2.0):
        for wie in ("Verkaufssignal", "Kill-Switch"):
            w, d = welt((3, 0, 3)), folge(3)
            if eigene:
                mit_eigenen(w, eigene, d[0])
            tag(w, d[0])
            w.b._buche(-0.0005, 1500.0, "bot"); w.b._stand()      # 75 Cent
            if wie == "Kill-Switch":
                w.uhr(d[0], 700)
                r = w.e.kill()
                Uhr.vor(60)
                w.neustart()
            tag(w, d[1], n=16)
            leer, gefragt = w.b.bot, w.sperre.exists() or w.journal > 0
            tag(w, d[2], n=16)
            name = f"{wie}, eigene {eigene:g}"
            lage(w, f"[{name}]"); ablauf(w)
            if leer > 1e-6 or gefragt or w.b.bot < 3 or not passt(w) or w.sperre.exists() or w.b.mensch != eigene or w.zustand.get("frage"):
                schlimm.append(f"{name}: nach dem Verkauf noch {leer:g}, gefragt {gefragt}, am naechsten Tag Bot {w.b.bot:g}, Journal {w.journal:g}, "
                               f"Mensch {w.b.mensch:g}, Sperre {w.sperre.exists()}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 4: {schlimm}")


@fall
def kill_verkauft_nichts_und_sagt_es():
    """journal.db ist unlesbar, und in etf_modus.json steht statt der gemerkten Stueckzahl keine Zahl. Der Kill-Switch verkauft nichts, meldete den ETF
    aber als geschlossen. Oder ein Kauf wartet noch bei Trading 212: Er wird storniert, verkauft ist damit nichts."""
    schlimm = []
    w, d = welt((3, 3)), folge(2)
    tag(w, d[0])
    pfad = w.ordner / "etf_modus.json"
    pfad.write_text(json.dumps({**json.loads(pfad.read_text(encoding="utf-8")), "bestand": {TK: "viele"}}), encoding="utf-8")
    w.neustart()
    (w.ordner / "journal.db").write_bytes(b"kein Journal mehr " * 500)
    r = w.e.kill()
    sag(f"   nichts mehr zu lesen: {r}, Bot {w.b.bot:g}")
    if w.b.bot < 3 or r["closed_positions"] or f"Im Depot liegen noch {w.b.bot:g} Stück {TK}" not in str(r["errors"]):
        schlimm.append(f"nichts mehr zu lesen: Bot {w.b.bot:g}, {r}")
    w.zu()
    w, d = welt((3, 3)), folge(2)
    w.b.naechste = [[(9000, 1, None)]]                      # der Kauf bleibt liegen
    w.uhr(d[0], 560); w.tick(2)
    r = w.e.kill()
    sag(f"   Kauf wartet: {r}, Bot {w.b.bot:g}, offen {[o['status'] for o in w.b.orders]}")
    if w.b.bot or r["closed_positions"] or w.b.offen():
        schlimm.append(f"Kauf wartet: Bot {w.b.bot:g}, {r}, noch offen {len(w.b.offen())}")
    w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 2: {schlimm}")


# ------------------------------------------------------------------------------------------------ Zufallsrunde 6, 30.12.2026
@fall
def orders_rund_um_das_speichern():
    """Zaehlt eine Order des Menschen schon zu der Zahl in data/eigene_bestaende.json, oder kam sie danach? Der Bot vergleicht die Zeiten. Die der Datei
    kommt von diesem Rechner, die der Order von Trading 212. Ging die Uhr hier nach, zaehlte ein eben eingetragener Kauf noch einmal. Beim naechsten
    Kauf trug der Bot dafuer eigene Stuecke aus, als haette der Mensch sie verkauft (Saat 613101). Ging sie vor, uebersah er einen Verkauf
    gleich nach dem Speichern. Genauso falsch war es, wenn der Mensch die Zahl schon vor dem Kauf eintrug oder etwas verkaufte und gleich zurueckkaufte."""
    erst = [2.0, "2", -2.0, "warten"]                       # Er hat zwei Stueck, traegt sie ein und verkauft sie eine halbe Stunde spaeter
    ablaeufe = [
        ("Uhr richtig", 0, 0.0, 4.0, [*erst, 1.5, "1.5", 2.5]),
        ("Uhr richtig, 0,5 des Bots verkauft", 0, 0.5, 2.5, [*erst, 1.5, "1.5", -2.0, 2.5]),
        ("Uhr geht nach", -660, 0.0, 4.0, [*erst, 1.5, "1.5", 2.5]),
        ("Uhr geht nach, 0,5 des Bots verkauft", -660, 0.5, 2.5, [*erst, 1.5, "1.5", -2.0, 2.5]),
        ("Uhr geht vor", 660, 0.0, 4.0, [*erst, 1.5, "1.5", 2.5]),
        ("Uhr geht vor, 0,5 des Bots verkauft", 660, 0.5, 2.5, [*erst, 1.5, "1.5", -2.0, 2.5]),
        ("Uhr ging nach und ist wieder gestellt", -660, 0.0, 4.0, [*erst, 1.5, "1.5", "stellen", 2.5]),
        ("Uhr ging vor und ist wieder gestellt", 660, 0.0, 4.0, [*erst, 1.5, "1.5", "stellen", 2.5]),
        ("Zahl vor dem Kauf eingetragen", 0, 0.0, 4.0, [*erst, "1.5", 1.5, 2.5]),
        ("alle und 0,5 des Bots verkauft, gleich zurueckgekauft", 0, 0.0, 3.0, [2.0, "2", -2.5, 2.5, 1.0]),
        ("alle und 0,5 des Bots verkauft, weniger zurueckgekauft", 0, 0.5, 3.2, [2.0, "2", -2.5, 2.2, 1.0]),
    ]
    schlimm, runden = [], 0
    for name, versatz, weg, seine, schritte in ablaeufe:    # weg: so viele Stuecke des Bots fehlen am Ende, seine: so viele eigene hat der Mensch dann
        for neustart in (False, True):
            w, d = welt((3, 0)), folge(2)
            tag(w, d[0])
            hatte = w.b.bot
            w.uhr(d[0], 600)
            Rechner.verstellen(versatz)
            for was in schritte:                            # eine Zahl = so viele handelt er, ein Text = diese Zahl traegt er ein
                Uhr.vor(120)
                if was == "warten":
                    Uhr.vor(1800)
                elif was == "stellen":
                    Rechner.verstellen(-Rechner.versatz)
                elif isinstance(was, str):
                    eigene_eintragen(w, float(was))
                else:
                    w.b.mensch_handelt(was)
            if neustart:
                w.neustart()
            w.tick(20)
            name += ", Neustart" if neustart else ""
            lage(w, f"[{name}]")
            gemerkt = w.journal
            Rechner.verstellen(-Rechner.versatz)
            eigene_eintragen(w, seine)                      # die Uhr stimmt wieder, die Datei auch
            tag(w, d[1], n=14)
            lage(w, "naechster Tag"); ablauf(w)
            gesagt = sum("außerhalb des Bots verkauft" in x for _, _, x in w.meldungen)
            runden += 1
            if abs(gemerkt - (hatte - weg)) > 1e-4 or abs(w.b.mensch - seine) > 1e-4 or abs(w.b.bot) > 1e-4 or w.lose or gesagt != (weg > 0):
                schlimm.append(f"{name}: Bot hatte {hatte:g}, im Journal danach {gemerkt:g} (soll {hatte - weg:g}), am naechsten Tag Bot {w.b.bot:g}, "
                               f"Journal {w.journal:g}, Mensch {w.b.mensch:g} (soll {seine:g}), {gesagt} Mal gemeldet")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm}")


@fall
def kill_gleich_nach_teilverkauf_neben_uneingetragenen():
    """Kill-Switch in der Sekunde, in der der Bot einen Teil verkauft hat. Das Depot zeigt diesen Verkauf noch nicht, und die Order des Kill-Switch kommt nie
    an. Am naechsten Tag entscheidet der Bestand. Haelt ein Mensch eigene Stuecke, die er nicht eingetragen hat, hielt der Bot den ersten Verkauf
    fuer einen Teil des zweiten und trug dieselben Stuecke noch einmal aus. Sie blieben fuer immer liegen (Saat 610354)."""
    schlimm, runden = [], 0
    for mensch in (0.0, 0.7):
        for spaet in (0, 20, 60):                           # so viele Sekunden hinkt das Depot nach
            for neustart in (False, True):
                w, d = welt((3, 2, 2)), folge(3)
                tag(w, d[0])
                hatte = w.b.bot
                w.uhr(d[0], 700)
                if mensch:
                    w.b.mensch_handelt(mensch)
                w.tick(6)
                w.b.verzug.update(pos=spaet)
                w.b.antwort = ["normal", "post_timeout_weg"]
                w.uhr(d[1], 560)
                gleich_nach_der_order(w)
                rest = w.b.bot
                r = w.e.kill()
                name = f"Mensch {mensch:g}, Depot {spaet} s spaeter{', Neustart' if neustart else ''}"
                sag(f"   [{name}] {r}")
                w.b.verzug.update(pos=0)
                if neustart:
                    w.neustart()
                else:
                    w.e._stop_event.clear()
                w.e._pause_event.set()                      # nur klaeren, nichts Neues kaufen
                w.tick(20)
                tag(w, d[2], n=14)
                lage(w, "naechster Tag"); ablauf(w)
                runden += 1
                orders = [round(q, 5) for _, q, _ in w.b.posts]
                if not 0 < rest < hatte or w.b.bot > rest or abs(w.journal - w.b.bot) > 1e-4 or w.zustand["notverkauf"] or w.b.mensch != mensch:
                    schlimm.append(f"{name}: Bot {hatte:g} -> {rest:g} -> {w.b.bot:g}, Journal {w.journal:g}, Mensch {w.b.mensch:g}, Orders {orders}, {r}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm}")


# ------------------------------------------------------------------------------------------------ letzte Pruefung und siebte Zufallsrunde, 30.12.2026
def stumm(*pfade, art="get_502"):
    """Trading 212 antwortet auf diese Abfragen nicht, alles andere geht."""
    return lambda pfad: art if pfad in pfade else None


@fall
def verkauf_ohne_historie_neben_uneingetragenen():
    """Ein Mensch kauft im selben ETF eigene Stuecke und traegt sie nicht ein. Seitdem antwortet die Order-Historie nicht. Am naechsten Tag steht ein Verkauf
    an. Der Bot wollte erst in der Historie nachsehen, ob seine Stuecke noch da sind, und wartete damit ohne Ende: Der Verkauf fiel aus, solange die
    Historie schwieg. Das Depot antwortete aber die ganze Zeit. Jetzt wartet er hoechstens ein paar Minuten."""
    schlimm, runden = [], 0
    for stufe in (0, 1):
        for art in ("get_502", "verboten"):
            for abends in (True, False):                    # er kauft am Abend davor oder eine Minute vor dem Handelsfenster
                w, d = welt((3, stufe)), folge(3)
                tag(w, d[0])
                hatte = w.b.bot
                w.uhr(d[0], 1100) if abends else w.uhr(d[1], 554)
                w.b.get_antwort = stumm("/equity/history/orders", art=httpx.Response(403, json={"code": "ForbiddenException"}) if art == "verboten" else art)
                w.b.mensch_handelt(2.0)
                w.tick(20)
                if abends:
                    w.uhr(d[1], 545)
                    w.tick(60)
                name = f"Ziel {stufe / 6:.0%}, Historie {art}, {'am Abend davor' if abends else 'kurz vorher'} gekauft"
                lage(w, f"[{name}]"); ablauf(w)
                runden += 1
                wann = [f"{datetime.fromtimestamp(z, p.BERLIN):%H:%M}" for z, q, _ in w.b.posts if q < 0]
                if len(wann) != 1 or wann[0] > "09:30" or not w.b.bot < hatte * (0.01 if stufe == 0 else 0.45) or w.b.mensch != 2.0:
                    schlimm.append(f"{name}: Verkauf um {wann}, Bot {hatte:g} -> {w.b.bot:g}, Mensch {w.b.mensch:g}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm}")


@fall
def kauf_abhaken_nach_gebuchtem_notverkauf():
    """Das Programm endet genau zwischen „Kauf steht im Journal“ und „Kauf erledigt“. Nach dem Neustart drueckt jemand den Kill-Switch, das Depot ist kurz
    nicht abrufbar, und beim Klaeren scheitert ein Blick in die Historie. Dann wird der Notverkauf zuerst gebucht, und das Journal ist leer. Beim
    Abhaken des Kaufs suchte der Bot dessen Zeit im Journal, fand nichts und brach ab, in jedem Durchlauf wieder. Er handelte nie mehr."""
    schlimm, runden, echt = [], 0, p.jm.Journal.log_entry
    for weg in (18, 26, 40):                                # so viele Sekunden zeigt Trading 212 das Depot nicht
        for fehler in (0, 1):                               # so oft scheitert danach die Historie
            scharf = [1]

            def eintragen(self, *a, **k):
                nr = echt(self, *a, **k)
                if scharf:
                    scharf.clear()
                    raise Absturz("gleich nach dem Eintrag ins Journal")
                return nr
            p.jm.Journal.log_entry = eintragen
            try:
                w, d = welt((3, 3, 0, 3)), folge(4)
                w.uhr(d[0], 560)
                try:
                    w.tick(5)
                    raise AssertionError("kein Absturz, der Test greift nicht")
                except Absturz:
                    pass
                Uhr.vor(60)
                w.neustart()
                ende, einmal = Uhr.mono + weg, [1] * fehler

                def stoer(pfad):
                    if pfad == "/equity/portfolio" and Uhr.mono < ende:
                        return httpx.Response(503, text="")
                    if pfad == "/equity/history/orders" and Uhr.mono >= ende and einmal and w.zustand.get("notverkauf"):
                        einmal.pop()
                        return httpx.Response(502, text="Bad Gateway")
                w.b.get_antwort = stoer
                w.e.kill()
                w.b.get_antwort = lambda pfad: None
                Uhr.vor(1800)
                w.neustart()                                # am selben Tag wird der Bot wieder gestartet
                w.tick(14)
                tag(w, d[1], n=14)
                name = f"Depot {weg} s weg, {fehler} Fehler in der Historie"
                lage(w, f"[{name}] naechster Tag"); ablauf(w)
                runden += 1
                if w.zustand.get("absicht") or w.zustand.get("notverkauf") or not passt(w) or not w.b.bot:
                    schlimm.append(f"{name}: Bot {w.b.bot:g}, Journal {w.journal:g}, Absicht offen {bool(w.zustand.get('absicht'))}")
                w.zu()
            finally:
                p.jm.Journal.log_entry = echt
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm}")


@fall
def kill_nach_laenger_leerem_depot():
    """Trading 212 zeigt das Depot laenger als zehn Durchlaeufe leer an (HTTP 200), obwohl alles noch da ist. Der Bot fragt nach den fehlenden Stuecken und merkt
    sich als Bestand 0. Der Kill-Switch rechnete dann mit dieser 0 und verkaufte nichts, beim zweiten Druck auch nicht. Ohne die Frage verkauft er
    in derselben Lage. Haelt ein Mensch dort eigene, bleiben sie liegen."""
    schlimm, runden = [], 0
    for mensch in (0.0, 2.0):
        for leer in (6, 14):                                # vor und nach der Frage
            for neustart in (False, True):
                w, d = welt((3,)), folge(3)
                if mensch:
                    mit_eigenen(w, mensch, d[0])
                tag(w, d[0])
                hatte = w.b.bot
                w.uhr(d[1], 560)
                w.b.get_antwort = lambda pfad: httpx.Response(200, json=[]) if pfad in ("/equity/portfolio", "/equity/positions") else None
                w.tick(leer)
                gefragt = w.zustand.get("frage") == TK
                if neustart:
                    w.neustart()
                r = w.e.kill()
                name = f"Mensch {mensch:g}, {leer} Durchlaeufe leer{', Neustart' if neustart else ''}"
                lage(w, f"[{name}]"); sag(f"    Antwort {r}"); ablauf(w)
                runden += 1
                if gefragt != (leer > 10) or w.b.bot or w.b.mensch != mensch:
                    schlimm.append(f"{name}: gefragt {gefragt}, Bot {hatte:g} -> {w.b.bot:g}, Mensch {w.b.mensch:g}, {r}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm}")


@fall
def handverkauf_kurz_vor_dem_nachkauf():
    """Ein Mensch verkauft vor dem Handelsfenster ein Stueck des Bots und gibt gleich frei. Der Bot traegt es aus und kauft keine zwei Minuten danach nach. Am
    naechsten Tag verkauft der Mensch noch einmal welche. Der Bot zog dann das Stueck von gestern davon ab, obwohl dessen Order vor dem letzten Kauf lag
    und in seiner Rechnung gar nicht vorkam. Im Journal stand zu viel, oder er merkte den zweiten Verkauf gar nicht."""
    schlimm, runden = [], 0
    for vorher in (2.5, 3.0, 12.0):                         # Minuten vor 09:15
        for menge in (0.5, 1.0, 1.7):
            w, d = welt((3,)), folge(3)
            tag(w, d[0])
            hatte = w.b.bot
            w.uhr(d[1], 555 - vorher)
            w.b.mensch_handelt(-1.0)
            Uhr.vor(5)
            for _ in range(12):
                w.tick(1)
                if w.journal < hatte - 0.5 and w.sperre.exists():
                    Uhr.vor(10)
                    w.sperre.unlink()
            w.tick(20)
            nachgekauft = w.b.bot
            w.uhr(d[1], 1060)                               # nach dem Handelsfenster
            w.b.mensch_handelt(-menge)
            w.tick(20)
            name = f"{vorher:g} Minuten vorher, dann {menge:g}"
            lage(w, f"[{name}]"); ablauf(w)
            runden += 1
            if nachgekauft < hatte - 0.5 or abs(w.b.bot - (nachgekauft - menge)) > 1e-4 or not passt(w):
                schlimm.append(f"{name}: Bot {hatte:g}, nach dem Kauf {nachgekauft:g}, am Ende {w.b.bot:g}, Journal {w.journal:g}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm}")


@fall
def verlorener_teilverkauf_vor_dem_kill_wird_gemeldet():
    """Ein Teilverkauf bekommt keine Antwort, fuenf Minuten spaeter kommt der Kill-Switch, und die Historie haengt Stunden nach. Danach ist offen, welcher der
    beiden Verkaeufe durchging, und der Bot handelt nicht, bis er es weiss. Er sagte es aber niemandem. Ohne den Kill-Switch sagt er es."""
    schlimm, runden = [], 0
    for anteil in (1, 0.6):                                 # so viel vom Notverkauf geht durch
        w, d = welt((3, 2, 2)), folge(3)
        tag(w, d[0])
        w.uhr(d[1], 560)
        w.b.verzug.update(hist=40000)
        w.b.antwort, n = ["post_504_weg"], len(w.b.posts)
        while len(w.b.posts) == n:
            w.tick(1)
        Uhr.vor(300)
        w.b.naechste = [[(0.7, anteil, None)] + ([(60, 0, "CANCELLED")] if anteil < 1 else [])]
        w.e.kill()
        w.b.naechste = []
        Uhr.vor(120)
        w.e._stop_event.clear(); w.e._pause_event.clear(); w.neustart()
        ab = Rechner.wahr()
        w.tick(60)
        texte = [t for z, t, _ in w.meldungen if z >= ab]
        sag(f"   [{anteil:.0%} des Notverkaufs] gemeldet {texte}, offen {len(w.e._etf_modus()._offene())}"); ablauf(w)
        runden += 1
        if w.e._etf_modus()._offene() and not any("ungeklärt" in t for t in texte):
            schlimm.append(f"{anteil:.0%} des Notverkaufs ausgefuehrt: {len(w.e._etf_modus()._offene())} Orders ungeklaert, gemeldet {texte}")
        w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm}")


@fall
def freigabe_und_gleich_neue_eigene():
    """Dem Bot fehlen Stuecke. Der Mensch berichtigt seine Datei und gibt frei, aber Trading 212 zeigt das Depot gerade nicht. Bis der Bot es wieder sieht, hat der
    Mensch neue eigene gekauft und eingetragen, nur das Depot zeigt den Kauf noch nicht. Der Bot zog die neue Zahl vom alten Bestand ab, trug wie
    freigegeben alles aus, was zu fehlen schien, und verwaltete den Rest seiner Stuecke nie wieder (Saat 732831). Richtig ist: Er fragt noch einmal,
    denn im Depot liegt etwas anderes als bei seiner Frage."""
    schlimm, runden = [], 0
    for spaet in (0, 30, 90):                               # so viele Sekunden hinkt das Depot nach
        for neu in (2.0, 6.0):
            for neustart in (False, True):
                w, d = welt((3,)), folge(3)
                mit_eigenen(w, 2.0, d[0])
                tag(w, d[0])
                hatte = w.b.bot
                w.uhr(d[1], 1060)                           # nach dem Handelsfenster, damit kein Kauf dazwischenkommt
                w.b.verzug.update(hist=4 * 3600)
                w.b.mensch_handelt(-3.5)                    # seine zwei und 1,5 vom Bot: Uebrig ist weniger, als in seiner Datei steht
                w.tick(14)
                gefragt = w.zustand.get("frage") == TK
                pfad = w.ordner / "eigene_bestaende.json"
                pfad.write_text("{}", encoding="utf-8")
                os.utime(pfad, (time.time(), time.time()))
                w.sperre.unlink(missing_ok=True)
                w.b.get_antwort = stumm("/equity/portfolio", "/equity/positions")
                w.tick(3)
                w.b.genommen = 0.0                          # was er ab jetzt kauft, gehoert ihm
                w.b.verzug.update(pos=spaet)
                w.b.mensch_handelt(neu); eigene_eintragen(w, neu)
                w.b.get_antwort = lambda pfad: None
                if neustart:
                    w.neustart()
                w.tick(14)
                name = f"kauft {neu:g}, Depot {spaet} s spaeter{', Neustart' if neustart else ''}"
                lage(w, f"[{name}]")
                nochmal, zwischen = w.sperre.exists(), w.journal
                w.sperre.unlink(missing_ok=True)            # die Zahl in der Datei stimmt, er gibt noch einmal frei
                w.tick(6); lage(w, "nach der zweiten Freigabe"); ablauf(w)
                runden += 1
                if not gefragt or not nochmal or zwischen != hatte or abs(w.b.bot - (hatte - 1.5)) > 1e-4 or not passt(w) or w.b.mensch != neu:
                    schlimm.append(f"{name}: gefragt {gefragt}, noch einmal {nochmal}, Bot {hatte:g} -> {w.b.bot:g}, Journal {zwischen:g}, dann "
                                   f"{w.journal:g}, Mensch {w.b.mensch:g}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm}")


@fall
def kaputte_freigabe_in_der_zustandsdatei():
    """data/etf_modus.json ist lesbar, aber der Eintrag „freigabe“ darin hat die falsche Form (von Hand bearbeitet, andere Version). Dann brach jeder Durchlauf
    ab, und der Bot handelte nie. Eine offene Order, die daneben richtig drinsteht, darf er dabei nicht vergessen."""
    schlimm = []
    for wert in (5, "x", [1, 2], {TK: 3}, {TK: [1]}, {TK: None}):
        for offen in (False, True):
            w, d = welt((3, 1)), folge(3)
            tag(w, d[0])
            hatte = w.b.bot
            if offen:                                       # der Verkauf am zweiten Tag liegt beim Broker, ausgefuehrt wird er erst nach 15 Minuten
                w.uhr(d[1], 560)
                w.b.naechste, n = [[(900, 1, None)]], len(w.b.posts)
                while len(w.b.posts) == n:
                    w.tick(1)
            absicht = w.zustand.get("absicht")
            (w.ordner / "etf_modus.json").write_text(json.dumps({**w.zustand, "freigabe": wert}), encoding="utf-8")
            w.neustart()
            behalten = w.e._etf_modus().st.get("absicht") == absicht
            tag(w, d[1], 600 if offen else 560, 20)
            tag(w, d[2], n=14)
            verkauft = [round(q, 5) for _, q, _ in w.b.posts if q < 0]
            name = f"freigabe {json.dumps(wert)}{', Order offen' if offen else ''}"
            lage(w, f"[{name}]"); ablauf(w)
            if not behalten or bool(absicht) != offen or len(verkauft) != 1 or not w.b.bot < hatte * 0.45 or not passt(w) or w.zustand.get("absicht"):
                schlimm.append(f"{name}: offene Order behalten {behalten}, Verkaeufe {verkauft}, Bot {hatte:g} -> {w.b.bot:g}, Journal {w.journal:g}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 12: {schlimm}")


@fall
def grund_von_vorhin_verschwindet():
    """Um 9:15 Uhr hat Yahoo noch keinen Kurs von heute, denn er kommt 15 Minuten spaeter. Der Bot kauft dann gegen 9:20 Uhr. Im Dashboard stand danach
    trotzdem den ganzen Tag „Im Weg: Keine Kursdaten“ (gefunden in der Generalprobe in echter Zeit). Klappt es dreimal nicht, bleibt der Grund stehen."""
    schlimm = []

    def im_weg(w):
        return w.e._etf_modus()._hindernis

    # 1. Fuenf Minuten kein Kurs, dann klappt der Kauf
    w, d = welt((3, 3)), folge(2)
    w.y.weg = lambda symbol, tf: symbol == ETF and tf == "5m" and berlin().hour * 60 + berlin().minute < 560
    w.uhr(d[0], 555); w.tick(2)
    vorher = im_weg(w)
    w.uhr(d[0], 561)
    while not w.b.posts and berlin().hour < 11:
        w.tick(1)
    unterwegs = im_weg(w)
    w.tick(6); lage(w, f"[kein Kurs bis 9:20] vorher {vorher!r}, danach {im_weg(w)!r}")
    if not vorher or unterwegs or im_weg(w) or not w.zustand.get("erledigt"):
        schlimm.append(f"kein Kurs bis 9:20: vorher {vorher!r}, mit der Order {unterwegs!r}, danach {im_weg(w)!r}")

    # 2. Der Tag ist erledigt, danach fehlen kurz Stuecke im Depot, und die Historie schweigt. Ist es geklaert, verschwindet auch dieser Grund
    w.uhr(d[0], 700)
    w.b.get_antwort = lambda pfad: httpx.Response(200, json=[]) if pfad == "/equity/portfolio" else None
    w.tick(1)
    mitten = im_weg(w)
    w.b.get_antwort = lambda pfad: None
    w.tick(3); lage(w, f"[Depot einmal leer] mittendrin {mitten!r}, danach {im_weg(w)!r}")
    if not mitten or im_weg(w):
        schlimm.append(f"Depot einmal leer: mittendrin {mitten!r}, danach {im_weg(w)!r}")
    w.zu()

    # 3. Trading 212 lehnt jeden Kauf ab: Nach drei Versuchen ist Schluss, und der Grund bleibt den ganzen Tag stehen
    w = welt((3, 3))
    w.b.antwort = ["post_abgelehnt"] * 9
    w.uhr(d[0], 560); w.tick(8)
    w.uhr(d[0], 900); w.tick(3); lage(w, f"[immer abgelehnt] {im_weg(w)!r}")
    if not w.zustand.get("erledigt") or "KAUF" not in im_weg(w):
        schlimm.append(f"immer abgelehnt: erledigt {w.zustand.get('erledigt')}, Grund {im_weg(w)!r}")
    w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 3: {schlimm}")


@fall
def kill_nach_kauf_in_zwei_teilen():
    """Ein Kauf wird in zwei Teilen ausgefuehrt. Die Historie zeigt ihn schon ganz, das Depot erst den ersten Teil, und genau da drueckt jemand den
    Kill-Switch. Er verkauft, was zu sehen ist, und dieser Verkauf kommt nie an. Am naechsten Tag liegt alles noch da. Der Bot hielt den Verkauf trotzdem
    fuer ausgefuehrt, trug die Stuecke aus und fragte, wem sie gehoeren (Zufallstest, Profil kill, Saaten 700106 und 700295)."""
    schlimm, runden = [], 0
    for teil in (0.27, 0.5, 0.6, 0.8):
        for neustart in (False, True):
            for angekommen in (False, True):                # Gegenprobe: Kam er an und die Historie zeigt es nie, muss der Bot die Stuecke austragen
                if angekommen and teil == 0.5:              # genau die Haelfte: Das Depot sieht aus wie vorher, er fragt zu Recht nach
                    continue
                w, d = welt((3, 3, 3)), folge(3)
                w.uhr(d[0], 560)
                w.b.naechste = [[(1, teil, None), (200, 1, None)]]
                w.b.verzug.update(pos=60)
                w.tick(3)
                ganz = w.b.orders[-1]["quantity"]
                while w.b.bot < ganz - 1e-9:
                    Uhr.vor(1)
                w.b.antwort = ["post_504_da" if angekommen else "post_504_weg"]
                if angekommen:                              # die Historie zeigt ab jetzt nichts Neues mehr
                    w.b.bei_post = lambda o: w.b.verzug.update(hist=10**9)
                r = w.e.kill()
                name = f"erster Teil {teil:.0%}{', Neustart' if neustart else ''}{', Verkauf kam an' if angekommen else ''}"
                sag(f"   [{name}] {r}")
                verkauf = [round(q, 5) for _, q, _ in w.b.posts if q < 0]
                w.b.verzug.update(pos=0)
                if neustart:
                    w.neustart()
                else:
                    w.e._stop_event.clear()
                w.e._pause_event.set()                      # nur klaeren, nichts Neues kaufen
                w.tick(10)
                tag(w, d[1], n=14); lage(w, "naechster Tag"); ablauf(w)
                runden += 1
                # der erste Verkauf ging ueber den ersten Teil. Was danach noch an Verkaeufen kommt, ist in Ordnung, nur muss das Journal stimmen
                if len(verkauf) != 1 or not passt(w) or w.zustand["notverkauf"] or any("unbekannte Stücke" in t for _, t, _ in w.meldungen):
                    schlimm.append(f"{name}: Kauf {ganz:g}, Verkauf {verkauf}, Bot {w.b.bot:g}, Journal {w.journal:g}, {[t for _, t, _ in w.meldungen][-3:]}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm}")


@fall
def kill_nach_neuen_eigenen():
    """Der Mensch verkauft in der App alles, seine eigenen und die des Bots. Der Bot fragt nach. Danach kauft er neue fuer sich und traegt sie ein. Kommt gleich
    danach der Kill-Switch, und das Depot zeigt den Kauf noch nicht oder antwortet gar nicht, verkaufte der Bot dieselbe Menge noch einmal, aus den neuen."""
    schlimm, runden = [], 0
    for vorher, neu in ((2.0, 5.0), (5.0, 5.0), (5.0, 9.0), (0.0, 5.0)):      # 5 und 5: Die Zahl in der Datei aendert sich dabei nicht
        for freigabe in (False, True):
            for depot in ("20 s spaeter", "HTTP 502"):
                w, d = welt((3, 3), bar=10000.0), folge(2)
                mit_eigenen(w, vorher, d[0])
                tag(w, d[0])
                hatte = w.b.bot
                w.uhr(d[1], 600)
                w.b.verzug.update(hist=1800)                # sonst faende er den Verkauf in der Historie und fragte nicht
                w.b.mensch_handelt(-w.b.menge)
                w.b.mensch, w.b.bot = 0.0, 0.0
                w.b.einzahlen(20000.0)
                w.tick(14)
                gefragt = w.zustand.get("frage") == TK and w.zustand.get("frage_depot") == 0
                if freigabe:
                    w.sperre.unlink()
                w.b.genommen = 0.0                          # was er ab jetzt kauft, gehoert ihm
                w.b.verzug.update(pos=20 if "20" in depot else 0)
                w.b.mensch_handelt(neu); Uhr.vor(3)
                eigene_eintragen(w, neu); Uhr.vor(2)
                if "502" in depot:
                    bis = Uhr.mono + 30
                    w.b.get_antwort = lambda pfad: "get_502" if pfad in ("/equity/portfolio", "/equity/positions") and Uhr.mono < bis else None
                antworten = []
                for pause in (0, 60):                       # er drueckt zweimal
                    Uhr.vor(pause)
                    antworten.append(w.e.kill())
                    Uhr.vor(25)
                runden += 1
                name = f"hatte {vorher:g}, kauft {neu:g}, Depot {depot}{', Freigabe' if freigabe else ''}"
                lage(w, f"[{name}]"); sag(f"    {antworten}"); ablauf(w)
                if not gefragt or abs(w.b.menge - neu) > 1e-9 or "NICHT verkauft" not in str(antworten[0]["errors"]):
                    schlimm.append(f"{name}: gefragt {gefragt}, Bot hatte {hatte:g}, dem Menschen fehlen {neu - w.b.menge:g}, {antworten[0]}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm}")


@fall
def nach_der_freigabe_fragt_er_gleich_noch_einmal():
    """Dem Bot fehlt ein Stueck, er hat gefragt. Am naechsten Tag steht ein Verkauf an. Der Mensch handelt noch einmal fuer sich, traegt es richtig ein und gibt
    frei. Die Zahlen passen dann nicht mehr zur Frage, und solange der Bot darueber nachdenkt, verkauft er nichts: Das duerfen nicht wieder zehn Minuten sein."""
    schlimm, runden = [], 0
    for handelt in (1.0, -1.0):
        w, d = welt((3, 3, 0), bar=10000.0), folge(3)
        mit_eigenen(w, 5.0, d[0])
        tag(w, d[0])
        w.uhr(d[1], 990)
        w.b.mensch_handelt(-1.0)                            # eines vom Bot, seine fuenf behaelt er
        w.b.mensch, w.b.bot = 5.0, round(w.b.menge - 5.0, 5)
        w.tick(14)
        gefragt = w.zustand.get("frage") == TK
        w.uhr(d[2], 600)
        w.b.mensch_handelt(handelt); Uhr.vor(3)
        eigene_eintragen(w, 5.0 + handelt)
        w.sperre.unlink(missing_ok=True)
        ab, beginn = len(w.b.posts), Uhr.mono
        while len(w.b.posts) == ab and Uhr.mono - beginn < 1800:
            w.tick(1)
        nach = (Uhr.mono - beginn) / 60
        for _ in range(40):                                 # die Zahlen stimmen, also gibt der Mensch jedes Mal gleich frei
            w.sperre.unlink(missing_ok=True)
            w.tick(1)
        runden += 1
        name = f"handelt {handelt:+g}"
        lage(w, f"[{name}] Verkauf nach {nach:.0f} min"); ablauf(w)
        if not gefragt or nach > 5 or w.b.bot > 1e-4 or not passt(w) or abs(w.b.mensch - 5.0 - handelt) > 1e-9:
            schlimm.append(f"{name}: gefragt {gefragt}, Verkauf nach {nach:.0f} min, Bot {w.b.bot:g}, Journal {w.journal:g}, Mensch {w.b.mensch:g}")
        w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm}")


def fehlt_eins(w, seine, minute, tag_, hist=0):
    """Der Mensch hat ein Stueck des Bots verkauft, seine eigenen behaelt er. Welches weg ist, weiss nur er. Rueckgabe: Hat der Bot gefragt?"""
    w.uhr(tag_, minute)
    w.b.verzug.update(hist=hist)
    w.b.mensch_handelt(-1.0)
    w.b.mensch, w.b.bot = seine, round(w.b.menge - seine, 5)
    w.b.genommen = 0.0                                      # was er ab jetzt kauft, gehoert ihm
    w.tick(14)
    return w.zustand.get("frage") == TK and w.sperre.exists()


@fall
def leeres_depot_gleich_nach_der_freigabe():
    """Dem Bot fehlt ein Stueck, er hat gefragt, und der Mensch gibt frei. Genau dann kommt das Depot ein paar Minuten lang leer an. Nach drei Durchlaeufen hielt
    der Bot das fuer neue Zahlen, fragte noch einmal („im Depot liegen 0“) und vergass dabei die richtige: Der Kill-Switch verkaufte dann ein Stueck des
    Menschen mit, und ein faelliger Verkauf fiel an dem Tag aus. Ein leeres Depot ist meist nur ein Aussetzer, also wartet er jetzt so lange wie sonst."""
    schlimm, runden = [], 0
    for seine in (5.0, 0.0):
        for leer in (3, 4, 6, 9):
            for was in ("Kill-Switch", "Verkauf", "nichts"):
                w, d = welt((3, 3, 0 if was == "Verkauf" else 3), bar=10000.0), folge(3)
                if seine:
                    mit_eigenen(w, seine, d[0])
                tag(w, d[0])
                gefragt = fehlt_eins(w, seine, 990, d[1], 0 if seine else 10**7)      # ohne eigene faende er den Verkauf sonst selbst
                if was == "Verkauf":
                    w.uhr(d[2], 560)
                    w.b.verzug.update(hist=0)
                bot, ab, vorher, r = w.b.bot, len(w.b.posts), len(w.meldungen), {}
                w.sperre.unlink(missing_ok=True)            # die Freigabe
                w.b.get_antwort = lambda pfad: httpx.Response(200, json=[]) if pfad in ("/equity/portfolio", "/equity/positions") else None
                w.tick(leer)
                if was == "Kill-Switch":
                    r = w.e.kill(); Uhr.vor(60); w.b._stand()
                w.b.get_antwort = lambda pfad: None
                if was != "Kill-Switch":
                    w.tick(15)
                verkauft = -sum(min(q, 0.0) for _, q, _ in w.b.posts[ab:])      # nach der Freigabe darf er auch wieder kaufen
                nochmal = [x for _, _, x in w.meldungen[vorher:] if "liegen 0 " in x]
                runden += 1
                name = f"eigene {seine:g}, {leer} Durchlaeufe leer, {was}"
                lage(w, f"[{name}] verkauft {verkauft:g} von {bot:g}. {r}"); ablauf(w)
                if (not gefragt or nochmal or w.b.mensch != seine or abs(verkauft - (0.0 if was == "nichts" else bot)) > 1e-4
                        or was != "Kill-Switch" and not passt(w)):
                    schlimm.append(f"{name}: gefragt {gefragt}, noch einmal {len(nochmal)}, verkauft {verkauft:g} von {bot:g}, Mensch {seine:g} -> {w.b.mensch:g}, "
                                   f"Journal {w.journal:g}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm[:4]}")


@fall
def spaet_eingetragener_kauf_um_die_freigabe():
    """Dem Bot fehlt ein Stueck, er hat gefragt, und im selben ETF liegen eigene des Menschen. Um die Freigabe herum kauft der Mensch noch etwas fuer sich und traegt
    es erst Minuten spaeter ein. Auch die Order-Historie zeigt den Kauf erst dann. Der Bot fragt gleich noch einmal, hielt das Neue so lange aber fuer
    seins, und ein faelliger Verkauf nahm es mit. Jetzt verkauft er bis dahin nicht mehr, als bei der Frage davor sicher war."""
    schlimm, runden = [], 0
    for danach in (False, True):                            # er kauft vor oder nach der Freigabe
        for historie in (240, 420):
            for kauf in (0.5, 0.25):
                for neustart in (False, True):
                    w, d = welt((3, 3, 0), bar=10000.0), folge(3)
                    mit_eigenen(w, 5.0, d[0])
                    tag(w, d[0])
                    gefragt = fehlt_eins(w, 5.0, 990, d[1])
                    w.uhr(d[2], 600)
                    w.b.verzug.update(hist=historie)
                    bot, ab = w.b.bot, len(w.b.posts)
                    for schritt in (("frei", "kauf") if danach else ("kauf", "frei")):
                        if schritt == "frei":
                            w.sperre.unlink(missing_ok=True)
                        else:
                            w.b.mensch_handelt(kauf); Uhr.vor(3)
                        if danach and schritt == "frei":
                            w.tick(1)
                    if neustart:
                        w.neustart()
                    w.tick(5)
                    eigene_eintragen(w, 5.0 + kauf)
                    w.tick(25)
                    name = f"kauft {kauf:g} {'nach' if danach else 'vor'} der Freigabe, Historie {historie} s spaeter{', Neustart' if neustart else ''}"
                    verkauft = -sum(q for _, q, _ in w.b.posts[ab:])
                    lage(w, f"[{name}] verkauft {verkauft:g} von {bot:g}")
                    w.sperre.unlink(missing_ok=True)        # die Zahlen stimmen, er gibt noch einmal frei
                    w.tick(8); lage(w, "nach der zweiten Freigabe"); ablauf(w)
                    runden += 1
                    if not gefragt or abs(verkauft - bot) > 1e-4 or abs(w.b.mensch - 5.0 - kauf) > 1e-6 or not passt(w):
                        schlimm.append(f"{name}: gefragt {gefragt}, verkauft {verkauft:g} von {bot:g}, Mensch {5.0 + kauf:g} -> {w.b.mensch:g}, Journal {w.journal:g}")
                    w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm[:4]}")


@fall
def kill_neben_verkauf_bei_offener_frage():
    """Dem Bot fehlt ein Stueck, er hat danach gefragt, und im selben ETF liegen eigene Stuecke eines Menschen. Gerade laeuft ein faelliger Verkauf, da
    drueckt jemand den Kill-Switch. Der verkaufte alles aus dem Journal bis auf den laufenden Verkauf, also auch das Stueck, das fehlt. Damit
    traf er eins des Menschen (Saat 823419). Jetzt verkauft er nur, was nach dem laufenden Verkauf sicher noch vom Bot da ist."""
    schlimm = []
    for stufe in (1, 0):                                    # am dritten Tag soll der Bot einen Teil verkaufen oder alles
        for dauer in (20, 900):                             # Sekunden, bis der laufende Verkauf ausgefuehrt ist
            for nachkauf in (0.0, 0.5):                     # so viele kauft der Mensch nach der Frage noch und traegt sie ein
                for neustart in (False, True):
                    w, d = welt((3, 3, stufe)), folge(4)
                    mit_eigenen(w, 5.0, d[0])
                    tag(w, d[0])
                    hatte = w.b.bot
                    w.uhr(d[1], 560); w.tick(4)
                    w.b.mensch_handelt(-1.0); w.b.einzahlen(-1500.0)      # das Geld hebt er ab
                    w.b.mensch, w.b.bot = 5.0, hatte - 1.0  # es war eins vom Bot. Das weiss nur er
                    w.tick(14)
                    gefragt = any("unklar" in x and "Bestand" in x for _, x, _ in w.meldungen)
                    if nachkauf:
                        w.b.genommen = 0.0
                        w.b.mensch_handelt(nachkauf); w.b.einzahlen(1500.0 * nachkauf)
                        eigene_eintragen(w, 5.0 + nachkauf)
                        w.tick(14)
                    if neustart:
                        w.neustart()
                    seine, sicher, n = w.b.mensch, w.b.bot, len(w.b.posts)
                    w.uhr(d[2], 560)
                    w.b.naechste = [[(dauer, 1, None)]]
                    for _ in range(20):                     # bis der faellige Verkauf hinausgeht, dann sofort der Kill-Switch
                        if len(w.b.posts) == n:
                            gleich_nach_der_order(w)
                    laufend = -sum(q for _, q, _ in w.b.posts[n:])
                    r = w.e.kill()
                    Uhr.vor(3600); w.b._stand()
                    name = f"Ziel {stufe / 6:.0%}, ausgefuehrt nach {dauer} s, Nachkauf {nachkauf:g}{', Neustart' if neustart else ''}"
                    verkauft = -sum(q for _, q, _ in w.b.posts[n:])
                    lage(w, f"[{name}]"); sag(f"    laufend {laufend:g}, zusammen {verkauft:g} von sicheren {sicher:g}. Antwort {r}"); ablauf(w)
                    if (not gefragt or laufend <= 0 or abs(w.b.mensch - seine) > 1e-4 or abs(verkauft - sicher) > 1e-4
                            or not any("NICHT verkauft" in x or "unterwegs" in x for x in r["errors"])):
                        schlimm.append(f"{name}: gefragt {gefragt}, laufend {laufend:g}, zusammen verkauft {verkauft:g} (soll {sicher:g}), Mensch {seine:g} -> "
                                       f"{w.b.mensch:g}, gemeldet {[x[:90] for x in r['errors']]}")
                    w.zu()
    return urteil(schlimm, f"{len(schlimm)} von 16: {schlimm[:4]}")


def leeres_depot(w, an=True):
    """Ab jetzt antwortet Trading 212 auf die Frage nach dem Depot mit einer leeren Liste (an=False: wieder richtig)."""
    leer = httpx.Response(200, json=[])
    w.b.get_antwort = lambda pfad: leer if an and pfad in ("/equity/portfolio", "/equity/positions") else None


@fall
def kill_im_leeren_depot_nach_neuem_eintrag():
    """Dem Bot fehlt ein Stueck, er hat gefragt, der Mensch gibt frei, und dann kommt das Depot minutenlang leer an. Waehrenddessen verkauft der Mensch eins von
    seinen, traegt es ein und drueckt den Kill-Switch. Der rechnete mit dem Depot von der Frage und der neuen Zahl des Menschen, hielt dessen verkauftes Stueck
    fuer seins und verkaufte noch eins von ihm. Jetzt verkauft er dann nichts und sagt es."""
    schlimm, runden = [], 0
    for leer in (3, 4, 6, 9):
        for frei in (True, False):
            w, d = welt((3, 3), bar=10000.0), folge(2)
            mit_eigenen(w, 5.0, d[0])
            tag(w, d[0])
            gefragt = fehlt_eins(w, 5.0, 600, d[1])
            if frei:
                w.sperre.unlink(missing_ok=True)
            leeres_depot(w)
            w.tick(leer)
            w.b.mensch_handelt(-1.0); Uhr.vor(3); eigene_eintragen(w, 4.0); Uhr.vor(2)
            ab = len(w.b.posts)
            r = w.e.kill(); Uhr.vor(60); w.b._stand()
            runden += 1
            name = f"{leer} Durchlaeufe leer, {'nach' if frei else 'ohne'} Freigabe"
            lage(w, f"[{name}] verkauft {[q for _, q, _ in w.b.posts[ab:]]}. {r}"); ablauf(w)
            if not gefragt or abs(w.b.mensch - 4.0) > 1e-6 or w.b.bot > 1e-4 and not any("NICHT verkauft" in x for x in r["errors"]):
                schlimm.append(f"{name}: gefragt {gefragt}, Mensch 4 -> {w.b.mensch:g}, Bot {w.b.bot:g}, Antwort {[x[:80] for x in r['errors']]}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm[:4]}")


@fall
def verkauf_am_selben_tag_wenn_bei_der_frage_nichts_sicher_war():
    """Heute ist ein Verkauf faellig, und dem Bot fehlt ein Stueck. Bei seiner Frage danach kam das Depot leer an, oder die Zahl des Menschen war noch zu hoch.
    Nach der Freigabe fragt er noch einmal. „Hoechstens, was bei der Frage davor sicher war“ hiess dann: nichts. Der Verkauf galt als erledigt und ging erst
    am naechsten Handelstag raus. Jetzt wartet der Bot nur, bis die Order-Historie sicher alles zeigt, und verkauft noch am selben Tag."""
    schlimm, runden = [], 0
    for fall_ in ("Depot leer", "Zahl zu hoch"):
        for stufe in (0, 1):
            w, d = welt((3, 3, stufe), bar=10000.0), folge(3)
            mit_eigenen(w, 5.0, d[0])
            tag(w, d[0])
            if fall_ == "Depot leer":
                seine = 5.0
                leeres_depot(w)
                gefragt = fehlt_eins(w, seine, 990, d[1])
                w.uhr(d[2], 570)
                w.sperre.unlink(missing_ok=True)
                leeres_depot(w, False)
            else:                                           # vier verkauft, drei davon waren seine. In der Datei stehen noch fuenf
                seine = 2.0
                w.uhr(d[1], 990)
                w.b.mensch_handelt(-4.0); w.b.mensch, w.b.bot, w.b.genommen = seine, round(w.b.menge - seine, 5), 0.0
                w.tick(14)
                gefragt = w.zustand.get("frage") == TK and w.sperre.exists()
                w.uhr(d[2], 570)
                w.sperre.unlink(missing_ok=True)
                w.tick(2)
                eigene_eintragen(w, seine)
            bot, ab = w.b.bot, len(w.b.posts)
            w.tick(30)
            verkauft = -sum(min(q, 0.0) for _, q, _ in w.b.posts[ab:])
            soll = bot if stufe == 0 else 0.0               # beim Teilverkauf haengt die Menge vom Ziel ab: Hauptsache, er geht heute raus
            runden += 1
            name = f"{fall_}, Ziel {stufe}/6"
            lage(w, f"[{name}] verkauft {verkauft:g} von {bot:g}"); ablauf(w)
            if not gefragt or verkauft <= 0 or verkauft < soll - 1e-4 or verkauft > bot + 1e-4 or abs(w.b.mensch - seine) > 1e-6:
                schlimm.append(f"{name}: gefragt {gefragt}, verkauft {verkauft:g} von {bot:g}, Mensch {seine:g} -> {w.b.mensch:g}")
            w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm[:4]}")


@fall
def kill_zweimal_im_leeren_depot():
    """Dem Bot fehlt ein Stueck, er hat gefragt, und jetzt kommt das Depot leer an. Er hat gerade schon etwas verkauft: der Kill-Switch beim ersten Druck, oder
    ein faelliger Teilverkauf. Dann rechnete der (naechste) Druck noch mit dem Depot von der Frage, als laege das Verkaufte noch da, und nahm fuer das fehlende
    Stueck eins des Menschen. Jetzt zieht der Bot ab, was er seit der Frage selbst verkauft hat."""
    schlimm, runden = [], 0
    for davor in ("Kill-Switch", "Teilverkauf"):
        for leer in (0, 1, 3, 6):
            for pause in (10, 60):
                w, d = welt((3, 3, 1), bar=10000.0), folge(3)
                mit_eigenen(w, 5.0, d[0])
                tag(w, d[0])
                gefragt = fehlt_eins(w, 5.0, 990, d[1])
                hatte, n = w.b.bot, len(w.b.posts)
                if davor == "Kill-Switch":
                    w.sperre.unlink(missing_ok=True)
                    leeres_depot(w)
                    w.tick(leer)
                    w.e.kill()
                    Uhr.vor(pause)
                else:
                    w.uhr(d[2], 560)
                    for _ in range(20):                     # bis der faellige Teilverkauf hinausgeht und gebucht ist
                        if len(w.b.posts) == n:
                            w.tick(1)
                    leeres_depot(w)
                    w.tick(leer)
                    Uhr.vor(pause)
                ging = len(w.b.posts) > n
                r = w.e.kill(); Uhr.vor(60); w.b._stand()
                verkauft = -sum(q for _, q, _ in w.b.posts[n:])
                runden += 1
                name = f"erst {davor}, {leer} Durchlaeufe leer, Pause {pause} s"
                lage(w, f"[{name}] verkauft {verkauft:g} von {hatte:g}. {r}"); ablauf(w)
                if not gefragt or not ging or abs(w.b.mensch - 5.0) > 1e-6 or abs(verkauft - hatte) > 1e-4:
                    schlimm.append(f"{name}: gefragt {gefragt}, davor verkauft {ging}, zusammen {verkauft:g} von {hatte:g}, Mensch 5 -> {w.b.mensch:g}")
                w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm[:4]}")


@fall
def kill_zweimal_waehrend_der_erste_verkauf_laeuft():
    """Der Mensch hat eben ein Stueck des Bots verkauft, der hat noch nicht danach gefragt. Jemand drueckt den Kill-Switch, und dessen Verkauf wartet (Boerse
    zu). Beim zweiten Druck zeigte das Depot die wartenden Stuecke noch, und der Kill-Switch nahm sie fuer das fehlende. Am Morgen ging so eins des Menschen
    mit raus. Jetzt merkt er sich, dass etwas fehlte, solange der erste Verkauf laeuft. Hat Trading 212 den verworfen, verkauft der zweite Druck wie gewohnt."""
    schlimm, runden = [], 0
    for wann, minute, leben in (("abends", 1055, None), ("tagsueber", 600, [(900, 1, None)]), ("verworfen", 600, [(70, 0, "CANCELLED")])):
        for her in (2, 5):                                  # Durchlaeufe seit dem Verkauf des Menschen
            for pause in (5, 120):
                for neustart in (False, True):
                    if wann == "verworfen" and pause == 5:
                        continue                            # da laeuft der erste noch
                    w, d = welt((3, 3), bar=10000.0), folge(3)
                    mit_eigenen(w, 5.0, d[0])
                    tag(w, d[0])
                    w.uhr(d[1], minute - her - 1)
                    w.b.mensch_handelt(-1.0); w.b.mensch, w.b.bot, w.b.genommen = 5.0, round(w.b.menge - 5.0, 5), 0.0
                    w.tick(her)
                    w.uhr(d[1], minute)
                    hatte, n = w.b.bot, len(w.b.posts)
                    if leben:
                        w.b.naechste = [leben]
                    w.e.kill(); Uhr.vor(pause)
                    if neustart:
                        w.neustart()
                    r = w.e.kill()
                    w.uhr(d[2], 700); w.b._stand()
                    verkauft = hatte - w.b.bot
                    runden += 1
                    name = f"{wann}, {her} Durchlaeufe danach, Pause {pause} s{', Neustart' if neustart else ''}"
                    lage(w, f"[{name}] Orders {[q for _, q, _ in w.b.posts[n:]]}, verkauft {verkauft:g} von {hatte:g}. {r}"); ablauf(w)
                    if abs(w.b.mensch - 5.0) > 1e-6 or abs(verkauft - hatte) > 1e-4 or not any("NICHT verkauft" in x for x in r["errors"]):
                        schlimm.append(f"{name}: Orders {[q for _, q, _ in w.b.posts[n:]]}, verkauft {verkauft:g} von {hatte:g}, Mensch 5 -> {w.b.mensch:g}, "
                                       f"Antwort {[x[:70] for x in r['errors']]}")
                    w.zu()
    return urteil(schlimm, f"{len(schlimm)} von {runden}: {schlimm[:4]}")


# ------------------------------------------------------------------------------------------------ kleine Konten
@fall
def kleine_konten():
    """Konten ab 100 Euro: stimmt die Menge, und was passiert bei Mini-Orders?"""
    for bar in (100.0, 250.0, 500.0, 500.01, 1234.56):
        for stellen in (5, 3, 2):
            w = welt((3, 2, 1, 0), bar=bar)
            w.b.stellen = stellen
            zeile = []
            for x in folge(4):
                tag(w, x)
                kap = w.b.bar + w.b.bot * w.b.kurs
                zeile.append(f"{w.b.bot * w.b.kurs / kap:.2%}")
            sag(f"   {bar:>8} €, {stellen} Stellen: Ziel 50/33,3/16,7/0 -> {zeile}, Orders {[q for _, q, _ in w.b.posts]}, Meldungen {[t[16:60] for _, t, _ in w.meldungen if 'Kauf' not in t and 'Verkauf' not in t]}")
            w.zu()
    return urteil(False, "nur zum Ansehen")


if __name__ == "__main__":
    p.leise(); p.nb.logging.disable(p.nb.logging.CRITICAL)
    namen = [a for a in sys.argv[1:] if not a.startswith("--")]
    LAUT, SCHRITT = bool(namen), 1 if "--gruendlich" in sys.argv else SCHRITT
    schlecht = 0
    for name in namen or FAELLE:
        sag(f"\n===== {name}")
        fehler, text = FAELLE[name]()
        schlecht += fehler
        print(f"{'FEHLER' if fehler else 'OK'}  {name}: {FAELLE[name].__doc__.strip().splitlines()[0]}" + (f"\n        {text}" if fehler else ""))
    print(f"\n{len(namen or FAELLE) - schlecht} Faelle in Ordnung, {schlecht} mit Fehler")
    sys.exit(1 if schlecht else 0)
