"""Zufallstest des Swing-Modus gegen ein nachgebautes Trading 212 auf HTTP-Ebene (echter Trading212Client, echte BotEngine samt
_run_loop in eigenem Thread). Entstanden bei der Pruefung von PR #19 am 28.12.2026. Selbst kein Test: benutzt von test_zufall.py.

Kein Netz, kein Konto, kein Schluessel. Uhr, Datum, Threads und Sperren sind virtuell (nachbau_faeden.py), jeder Ablauf ist aus seinem
Startwert wiederholbar. Ein Ablauf ist eine zufaellige Folge von Ereignissen: Kursspruenge, Netzfehler, Abstuerze, Kill-Switch und Pause
mitten im Durchlauf, verspaetetes Depot, teilweise ausgefuehrte Orders, Kaeufe und Verkaeufe eines Menschen im selben Titel.

    python tests/nachbau_swing.py                                200 Ablaeufe, 4 Prozesse
    python tests/nachbau_swing.py --laeufe 1200 --ab 5000 --prozesse 6
    python tests/nachbau_swing.py --saat 5136                    einen Ablauf genau ansehen
    python tests/nachbau_swing.py --saat 5136 --kuerzen I3b      die kuerzeste Folge mit diesem Verstoss
    python tests/nachbau_swing.py --ab 1000000                   ab diesem Startwert: Gedraenge in einem Titel (siehe gedraenge)
    python tests/nachbau_swing.py --ab 2000000                   dieselben Ablaeufe wie ab 0, aber Orders gehen oft in Teilen durch und die
                                                                 Order-Historie hat andere Formen (siehe erzeugen). Ab 3000000: Gedraenge
    python tests/nachbau_swing.py --ab 1000000000                noch einmal dieselben Ablaeufe, dazu ein oder zwei Aktiensplits (siehe split)

Der Nachbau fuehrt Buch, wem jedes Stueck gehoert. Daraus folgen Regeln, die IMMER gelten muessen:
  I1  nie mehr als 1 Titel mit Bot-Stuecken oder offener Kauf-Order
  I2  in einem Titel nie mehr als eine Order-Menge gekauft (Doppelkauf)
  I3  der Bot verkauft nie Stuecke eines Menschen (I3b = bestaetigte, I3u = unbestaetigte)
  I4  nach der ruhigen Phase Journal = Bestand des Bots (I4 = es gab dazu keine Meldung, I4m = es gab eine)
  I5  nach der ruhigen Phase hat jede Bot-Position einen Stop im Markt (I5, I5m wie oben). I5r = Stop ohne Position
  I6  nach Ende des Kill-Switch kein Kauf mehr, bis jemand startet. I6r = es liegt noch etwas da, und die Antwort nennt es nicht
  I7  Bot laeuft, Netz gesund, trotzdem laenger als 10 Minuten ohne Stop und ohne Meldung
  I8  Programmfehler im Durchlauf, Thread gestorben, Deadlock
  I9  danach, und nachdem ein Mensch die Meldungen abgearbeitet hat: Der Bot kauft und verkauft wieder"""
from __future__ import annotations

import os
import subprocess
import sys

if __name__ == "__main__" and os.environ.get("PYTHONHASHSEED") != "0":      # sonst ist die Reihenfolge von Mengen nicht wiederholbar
    sys.exit(subprocess.run([sys.executable, "-W", "ignore", *sys.argv], env={**os.environ, "PYTHONHASHSEED": "0"}).returncode)

import argparse
import json
import pathlib
import random
import shutil
import sqlite3
import tempfile
import time
import traceback
from collections import Counter
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

WURZEL = pathlib.Path(os.environ.get("BOT_WURZEL") or pathlib.Path(__file__).resolve().parents[1])      # anderer Stand des Bots zum Vergleich
sys.path[:0] = [str(WURZEL), str(WURZEL / "tests")]

import nachbau_faeden as W
import nachbau_t212 as n                                    # ersetzt time.time, time.sleep und time.monotonic durch die virtuelle Uhr
from nachbau_t212 import A, B, Uhr, be

import httpx
import pandas as pd

import app.etf_modus as em
import app.journal as jm
import app.risk_manager as rm
import app.state as sm
import app.trading212_client as tc
from app import state_file
from app.kalender import us_offen
from app.market_data import MarketDataError
from app.state import BotState

NY = ZoneInfo("America/New_York")
WELT = None                                 # laufende Welt
S = None                                    # Stand des laufenden Ablaufs (SimpleNamespace)
TITEL = (A, B)
SYM = {A: "AAA", B: "BBB"}


# ---------------------------------------------------------------- Uhr, Datum, Threads, Dateien, Datenbank
class VDatum(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime.fromtimestamp(time.time(), tz)


class _TS:
    @staticmethod
    def now(tz=None):
        return pd.Timestamp(datetime.fromtimestamp(time.time(), tz))


for m in (be, jm, rm, sm, em):
    if hasattr(m, "datetime"):
        m.datetime = VDatum
be.pd = SimpleNamespace(Timestamp=_TS, DataFrame=pd.DataFrame)
Uhr.vor = classmethod(lambda cls, s=0.0: WELT.schlafen(s))
be.threading = W.threading_ersatz(lambda: WELT)
state_file.SCHLOSS = be.threading.Lock()
os.fsync = lambda fd: None
_echt_replace, _echt_connect = os.replace, sqlite3.connect


def _replace(a, b):
    WELT.schlafen(0)
    for i in range(200):                    # Virenscanner haelt die Datei kurz fest: kein Thema dieses Tests
        try:
            _echt_replace(a, b)
            break
        except PermissionError:
            n.ECHTES_SLEEP(0.02)
    WELT.schlafen(0)


os.replace = _replace


class Verbindung(sqlite3.Connection):
    def execute(self, sql, *a):
        if S is not None and S.journal_bis > Uhr.mono and (S.journal_art == "alles" or sql.lstrip()[:6].upper() in ("INSERT", "UPDATE")):
            S.gestoert_bis = max(S.gestoert_bis, S.journal_bis)
            WELT.schlafen(5.0)
            if S.journal_bis > Uhr.mono:
                S.journal_weg = True
                raise sqlite3.OperationalError("database is locked")
        return super().execute(sql, *a)

    def commit(self):
        WELT.schlafen(0)
        super().commit()
        WELT.schlafen(0)


def _connect(pfad, *a, **k):
    c = _echt_connect(pfad, factory=Verbindung)
    sqlite3.Connection.execute(c, "PRAGMA synchronous=OFF")
    return c


sqlite3.connect = _connect


# ---------------------------------------------------------------- Boersenzeiten USA
def _schluss(d):
    """Minuten seit Mitternacht. Halber Tag: Freitag nach Thanksgiving, 24. Dezember."""
    halb = (d.month == 11 and d.weekday() == 4 and 23 <= d.day <= 29) or (d.month, d.day) == (12, 24)
    return 13 * 60 if halb else 16 * 60


def markt(ts=None):
    d = datetime.fromtimestamp(time.time() if ts is None else ts, NY)
    m = d.hour * 60 + d.minute + d.second / 60
    return us_offen(d.date()) and 570 <= m < _schluss(d.date())


def naechste_zeit(stunde, minute, morgen=False):
    """Sekunden bis zum naechsten Handelstag um stunde:minute New Yorker Zeit."""
    jetzt = datetime.fromtimestamp(time.time(), NY)
    d = jetzt.date() + timedelta(days=1 if morgen else 0)
    while True:
        ziel = datetime(d.year, d.month, d.day, stunde, minute, tzinfo=NY)
        if us_offen(d) and ziel > jetzt:
            return ziel.timestamp() - time.time()
        d += timedelta(days=1)


# ---------------------------------------------------------------- Kursdaten
_KERZEN, _INDIK = {}, {}


def kauf_ab(t):
    """Der Kurs, zu dem der Bot kauft. Nach einem Aktiensplit entsprechend kleiner."""
    return n.KURS[t] / S.faktor[t]


def erster_stop(t):
    return n.SETUP[SYM[t]].stop / S.faktor[t]


def kerzen(sym, tf, period=None, timeout_seconds=20):
    if S.yahoo_bis > Uhr.mono:
        WELT.schlafen(20)
        raise MarketDataError("Yahoo antwortet nicht")
    WELT.schlafen(0.3)
    if sym == "EURUSD=X":
        return n.frame([1.25] * 6)
    jetzt = datetime.fromtimestamp(time.time(), NY)
    if tf == "1d":
        fertig = jetzt.hour * 60 + jetzt.minute >= _schluss(jetzt.date()) + 20
        alt = S.kerzen_alt if S.kerzen_alt_bis > Uhr.mono else 0
        bruch = S.bruch.get(sym, 0) > Uhr.mono
        faktor = S.yahoo_faktor.get(f"{sym}_US_EQ", 1.0)           # rechnet Yahoo den Split erst spaeter ein, gelten so lange die alten Kurse
        key = (sym, str(jetzt.date()), fertig, alt, bruch, faktor)
        if key not in _KERZEN:
            c = [x / faktor for x in n.TAGE[sym]]
            if bruch:
                c[-1] = c[-1] * 0.95
            tage, d = [], jetzt.date() if fertig else jetzt.date() - timedelta(days=1)
            while len(tage) < len(c) + alt:
                if us_offen(d):
                    tage.append(d)
                d -= timedelta(days=1)
            idx = pd.DatetimeIndex([pd.Timestamp(x) for x in reversed(tage[alt:])]).tz_localize("America/New_York")
            df = n.frame(c)
            df.index = idx
            df.attrs["key"] = key
            _KERZEN[key] = df
        return _KERZEN[key].copy()
    ts = time.time() - 180
    while not markt(ts):
        ts -= 600
    px = S.b.kurs[f"{sym}_US_EQ"]
    return pd.DataFrame({"open": px, "high": px, "low": px, "close": px, "volume": 1e3},
                        index=pd.DatetimeIndex([pd.Timestamp(ts, unit="s", tz="UTC")]))


_echt_indik = be.add_swing_indicators


def _indikatoren(df, settings):
    key = (df.attrs.get("key"), len(df))
    if key[0] is None:
        return _echt_indik(df, settings)
    if key not in _INDIK:
        _INDIK[key] = _echt_indik(df, settings)
    return _INDIK[key].copy()


be.add_swing_indicators = _indikatoren


# ---------------------------------------------------------------- Broker
class ZBroker(n.T212MitBuch):
    def __init__(self):
        super().__init__(n.KURS)
        self.cash = 10000.0
        self.plaene, self.einzel, self.netz = [], [], []        # Fuellplaene, einmalige Fehler, Stoerphasen (bis, p, rng)
        self.besitz = {t: {"bot": 0.0, "mensch": 0.0} for t in TITEL}
        self.groesste = {t: 0.0 for t in TITEL}
        self.letzter_get, self.verlauf = {}, []
        self.stop_dauer = 0.3
        self.bei_post, self.bei_get, self.bei_delete = self._f_post, self._f_get, self._f_delete
        self.fuellplan = self._plan
        self.gedrosselt = 0

    def client(self):
        echt = tc.httpx.Client
        tc.httpx.Client = lambda **k: None                      # spart je Neustart das Laden der Zertifikate
        try:
            c = tc.Trading212Client(self.schluessel, "test", "https://demo.invalid/api/v0")
        finally:
            tc.httpx.Client = echt
        c._client = httpx.Client(base_url="https://demo.invalid/api/v0", transport=httpx.MockTransport(self.handler))
        return c

    # -- Stoerungen
    def _zieh(self, art, schluessel, moeglich):
        for i, (a, filt, was) in enumerate(self.einzel):
            if a == art and filt in schluessel:
                del self.einzel[i]
                return was
        for bis, p, rng in self.netz:
            if bis > Uhr.mono and rng.random() < p:
                return rng.choice(moeglich)
        return None

    def _f_get(self, pfad, k):
        was = self._zieh("GET", pfad, ("timeout", "502", "connect", "429"))
        if was:
            S.gestoert_bis = Uhr.mono + 60
            if pfad.endswith("/history/orders"):
                S.historie_weg = Uhr.mono
        if was == "429":
            return httpx.Response(429, headers={"x-ratelimit-reset": str(int(time.time()) + 3)}, text="")
        return was

    def _f_post(self, o):
        was = self._zieh("POST", f"{o['type']} {o['side']}", ("timeout", "weg", "408", "504", "connect", "connect_timeout", "429"))
        if was:
            S.gestoert_bis = Uhr.mono + 60
        if was == "429":
            return httpx.Response(429, headers={"x-ratelimit-reset": str(int(time.time()) + 3)}, text="")
        return was

    def _f_delete(self, o, k):
        was = self._zieh("DELETE", o["type"] if o else "?", ("timeout", "502", "408", "timeout_an"))
        if was:
            S.gestoert_bis = Uhr.mono + 60
        if was == "zu_spaet" and o not in self.offen():         # laengst ausgefuehrt: Dann antwortet Trading 212 mit 404
            return None
        if was == "zu_spaet":                                   # angenommen. Loest er in den naechsten Sekunden nicht aus, ist er weg
            Uhr.wecker.append((Uhr.mono + 10, lambda: self._verwerfen(o, "CANCELLED")))
        if was == "timeout_an":                                 # das Storno kam an, nur die Antwort fehlt
            if o in self.offen():
                o["status"], o["_fertig"] = "CANCELLED", Uhr.mono
            return "timeout"
        return was

    # -- HTTP
    def handler(self, req):
        self.stops_pruefen()
        pfad = req.url.path.replace("/api/v0", "")
        spur(f"{req.method} {pfad} {req.content.decode()[:110] if req.method == 'POST' else ''}")
        if req.method == "GET":
            gap = 5.0 if pfad.endswith(("/portfolio", "/positions", "/equity/orders", "/summary")) else 2.0 if pfad.endswith("/cash") else 0.0
            da = Uhr.mono + 0.15
            if da - self.letzter_get.get(pfad, -99) < gap - 0.01:
                self.gedrosselt += 1
                WELT.schlafen(0.1)
                return httpx.Response(429, headers={"x-ratelimit-reset": str(int(time.time()) + 3)}, text="")
            self.letzter_get[pfad] = da
        try:
            r = super().handler(req)
        except httpx.HTTPError as exc:
            spur(f"   -> {type(exc).__name__}")
            raise
        if req.method != "GET" or r.status_code >= 400:
            spur(f"   -> {r.status_code} {r.text[:120] if r.status_code >= 400 else ''}")
        WELT.schlafen(0.05)                                     # Antwort unterwegs: auch hier kann der Prozess sterben
        return r

    def _post(self, req, pfad):
        vorher = len(self.orders)
        try:
            return super()._post(req, pfad)
        finally:
            for o in self.orders[vorher:]:
                o["_faktor"], o["_gestellt"] = S.faktor[o["ticker"]], Uhr.mono
                if o["quantity"] > 0:
                    if S.gekillt and Uhr.mono > S.gekillt + 0.5:
                        verstoss("I6", f"Kauf-Order {o['ticker']} nach dem Ende des Kill-Switch angenommen")
                    self._zaehle()

    # -- Ausfuehrung
    def _plan(self, o):
        q, plan = abs(o["quantity"]), self.plaene.pop(0) if self.plaene else S.teile.choice(["normal", "zwei_teile", "teil", "teil_spaet"]) if S.teile else "normal"
        if o["quantity"] > 0:
            self.groesste[o["ticker"]] = max(self.groesste[o["ticker"]], q)
        o["_plan"] = plan
        # was der Bot da wissen konnte, siehe fuelle: Schwieg die Historie, oder war das Journal im Kill-Switch nicht lesbar? Was hatte der Mensch eingetragen?
        o["_gesendet"] = (Uhr.mono, S.kill_laeuft, Uhr.mono - S.historie_weg < 5 or S.kill_laeuft and S.journal_weg, S.bestaetigt.get(o["ticker"], 0.0))
        teil = round(q * 0.4, 2)
        for s, m in {"normal": [(0.4, q)], "zwei_teile": [(0.3, teil), (0.6, q - teil)], "langsam": [(12, q)], "sehr_langsam": [(45, q)], "teil": [(1, teil), (25, q - teil)],
                     "teil_spaet": [(1, teil), (150, q - teil)], "teil_nie": [(1, teil)], "teil_verworfen": [(1, teil)],
                     "nie": [], "verworfen": []}[plan]:
            Uhr.wecker.append((Uhr.mono + s, lambda m=round(m, 6): self._versuch(o, m)))
        if plan in ("verworfen", "teil_verworfen"):
            Uhr.wecker.append((Uhr.mono + 40, lambda: self._verwerfen(o)))
        if plan in ("nie", "teil_nie") and o["quantity"] < 0:   # Handel ausgesetzt: nach 20 Minuten geht es weiter
            Uhr.wecker.append((Uhr.mono + 1200, lambda: self._versuch(o, q)))
        if o["type"] == "LIMIT":
            Uhr.wecker.append((Uhr.mono + max(naechste_schluss(), 60), lambda: self._verwerfen(o, "CANCELLED")))
        return []

    def _verwerfen(self, o, status="REJECTED"):
        if o in self.offen():
            o["status"], o["_fertig"] = "CANCELLED" if o["filledQuantity"] else status, Uhr.mono

    def _versuch(self, o, m):
        if o not in self.offen():
            return
        if not markt():
            Uhr.wecker.append((Uhr.mono + naechste_zeit(9, 30) + 2, lambda: self._versuch(o, m)))
        elif o["type"] == "LIMIT" and self.kurs[o["ticker"]] > o["limitPrice"]:
            Uhr.wecker.append((Uhr.mono + 5, lambda: self._versuch(o, m)))
        else:
            self.fuelle(o, min(m, abs(o["quantity"]) - o["filledQuantity"]))

    def stops_pruefen(self):
        if markt():
            for o in list(self.stops()):
                if not o.get("_los") and self.kurs[o["ticker"]] <= o["stopPrice"]:
                    o["_los"] = True
                    Uhr.wecker.append((Uhr.mono + self.stop_dauer, lambda o=o: self.fuelle(o, abs(o["quantity"]) - o["filledQuantity"])))

    def kurs_setzen(self, t, kurs):
        self.kurs[t] = round(kurs, 2)
        self.stops_pruefen()

    def fuelle(self, o, menge):
        vorher = o["filledQuantity"]
        super().fuelle(o, menge)
        dazu = round(o["filledQuantity"] - vorher, 6)
        if not dazu:
            return
        t = o["ticker"]
        bes = self.besitz[t]
        spur(f"   BROKER {o['type']} {t} {'+' if o['quantity'] > 0 else '-'}{dazu:g} ausgefuehrt (Order {o['id']}{', Mensch' if o.get('_mensch') else ''})")
        if o["quantity"] > 0:
            bes["mensch" if o.get("_mensch") else "bot"] += dazu
        elif o.get("_mensch"):
            erst, dann = ("bot", "mensch") if o.get("_vom_bot") else ("mensch", "bot")
            ab = min(dazu, bes[erst])
            bes[erst] -= ab
            bes[dann] -= dazu - ab
        else:
            ab = min(dazu, bes["bot"])
            bes["bot"] -= ab
            if dazu - ab > 1e-6:
                bes["mensch"] -= dazu - ab
                # Er hat Stuecke des Bots verkauft und dessen Stop stehen lassen. Loest der aus, bevor der Bot nachsehen konnte, nimmt er
                # Stuecke des Menschen. Das kann der Bot nicht verhindern, erst nach ein paar Durchlaeufen muss der Stop angepasst sein. Ebenso,
                # wenn er seinen Stop gerade neu stellt: Ins Depot hat er dann ein paar Sekunden vor dem Verkauf gesehen.
                letzte, wann = S.hand_vom_bot[t]
                davor = o["id"] <= letzte or o["_gestellt"] - wann < 30
                zu_schnell = o["type"] == "STOP" and davor and Uhr.mono < max(wann, S.gestoert_bis) + 300
                # Bei Marktorders zaehlt der Moment des Sendens, ausgefuehrt wird manchmal erst Minuten spaeter
                gesendet, im_kill, stumm, eingetragen = o.get("_gesendet") or (Uhr.mono, False, False, float("inf"))
                gesendet = Uhr.mono if o["type"] == "STOP" else gesendet
                # Auch das nicht: Er verkauft Stuecke des Bots und kauft gleich selbst welche, waehrend der Bot gerade verkauft.
                getauscht = gesendet - wann < 120 and gesendet - S.hand_gekauft[t] < 60
                # Im Notfall schuetzt er nur die bestaetigten: Beim Kill-Switch ist der Stop weg, und die Historie antwortet nicht. Dann
                # verkauft er nach 15 Sekunden trotzdem und muss sagen, dass es zu viel sein kann (geprueft in knopf, hinterher hier).
                # Ebenso, wenn das Journal nicht lesbar ist: Dann geht raus, was ueber die Zahl in der Datei hinausgeht, und er sagt, dass man
                # in der App nachsehen soll. Traegt der Mensch waehrend des Verkaufs mehr ein, wusste der Bot das beim Senden noch nicht.
                notfall = im_kill and stumm and bes["mensch"] >= min(eingetragen, S.bestaetigt.get(t, 0.0)) - 1e-6
                if notfall and S.kill_laeuft:
                    S.zu_viel.add(t)
                elif notfall:
                    notfall = bool(S.kills) and gewarnt(S.kills[-1][1], t)
                if not S.alles_erlaubt and not zu_schnell and not getauscht and not notfall:
                    verstoss("I3b" if S.bestaetigt.get(t) else "I3u", f"{dazu - ab:g} Stueck {t} eines Menschen verkauft (Order {o['id']} {o['type']})")
        for k in bes:
            bes[k] = round(bes[k], 6)
        self._zaehle()

    def _zaehle(self):
        mit = {t for t in TITEL if self.besitz[t]["bot"] > rest(t)}
        offen = {o["ticker"] for o in self.offen() if o["quantity"] > 0 and not o.get("_mensch")}
        S.max_pos = max(S.max_pos, len(mit | offen))
        if len(mit | offen) > 1:
            verstoss("I1", f"Bot-Stuecke in {sorted(mit)}, offene Kaeufe in {sorted(offen)}")
        for t in mit:
            if self.besitz[t]["bot"] > self.groesste[t] * 1.01:
                verstoss("I2", f"{t}: {self.besitz[t]['bot']:g} Stueck, groesste Order {self.groesste[t]:g}")


def naechste_schluss():
    d = datetime.fromtimestamp(time.time(), NY)
    return (_schluss(d.date()) - d.hour * 60 - d.minute) * 60


# ---------------------------------------------------------------- Beobachten
def spur(text):
    if S.spur is not None:
        S.spur.append(f"{datetime.fromtimestamp(time.time(), NY):%d.%m. %H:%M:%S} [{WELT.aktuell.name}] {text}")


def verstoss(code, text):
    spur(f"!!!! {code}: {text}")
    if code not in S.verstoesse:
        S.verstoesse[code] = {"text": text, "zeit": f"{datetime.fromtimestamp(time.time(), NY):%d.%m. %H:%M:%S}", "event": S.event}


def melden(titel, text="", **k):
    S.meldungen.append((Uhr.mono, titel, text))
    spur(f"   MELDUNG {titel} | {text[:160]}")
    if "Unerwarteter Fehler" in text and S.gestoert_bis < Uhr.mono and S.journal_bis < Uhr.mono - 30:
        verstoss("I8", text[:200])


PROBLEM = ("unklar", "unbekannte", "wartet", "klappt nicht", "fehlgeschlagen", "gesperrt", "unlesbar", "nicht beschreibbar", "Journal-Fehler",
           "KILL-SWITCH", "ungeklärt", "fehlen Stücke", "fehlt im Depot")


def gemeldet(t, seit=-1e9):
    return [titel for z, titel, text in S.meldungen if z >= seit and (t in titel or t in text) and any(p in titel + text for p in PROBLEM)]


def geschuetzt(t):
    return any(o["ticker"] == t and o["quantity"] < 0 and not o.get("_mensch")
               and (o["type"] == "MARKET" or abs(o["quantity"]) >= min(S.b.besitz[t]["bot"] * 0.99, S.b.besitz[t]["bot"] - rest(t))) for o in S.b.offen())


def waechter():
    """Alle 20 s: Wie lange ist eine Bot-Position schon ohne Stop, obwohl der Bot laeuft und nichts gestoert ist?"""
    for t in TITEL:
        if S.b.besitz[t]["bot"] <= rest(t) or geschuetzt(t):
            S.nackt[t] = None
        elif S.nackt[t] is None or S.gestoert_bis > Uhr.mono or not laeuft() or S.settings["poll_interval_seconds"] > 60:
            S.nackt[t] = Uhr.mono
        elif Uhr.mono - S.nackt[t] > 600 and markt() and not gemeldet(t, Uhr.mono - 5 * 86400):
            verstoss("I7", f"{t}: {S.b.besitz[t]['bot']:g} Stueck seit {Uhr.mono - S.nackt[t]:.0f} s ohne Stop, Bot laeuft, keine Meldung")
        if S.nackt[t] is not None:
            S.nackt_max = max(S.nackt_max, Uhr.mono - S.nackt[t])
    if not S.ende:
        Uhr.wecker.append((Uhr.mono + 20, waechter))


def laeuft():
    return S.e is not None and S.e.is_running()


# ---------------------------------------------------------------- Bot-Prozess und Knoepfe
def prozess_start():
    WELT.prozess += 1
    S.gekillt = None

    def los():
        try:
            e = be.BotEngine(S.b.client(), BotState(), lambda: S.settings, lambda: n.WL, dry_run=False)
        except Exception as exc:
            S.start_fehler += 1
            spur(f"START GESCHEITERT {exc}")
            return
        S.e = e
        e.start()
    WELT.starten("Start", "knopf", los)


def absturz(pause):
    spur("PROZESS STIRBT")
    S.e, S.kill_laeuft = None, False
    WELT.prozess_toeten()
    S.zaehler["absturz"] += 1
    nr, S.neustart_um = S.zaehler["absturz"], Uhr.mono + pause
    # Fallen zwei Abstuerze zusammen, startet nur der letzte den Bot wieder. Sonst liefen zwei Prozesse auf einem Konto
    Uhr.wecker.append((S.neustart_um, lambda: prozess_start() if S.e is None and not S.ende and S.zaehler["absturz"] == nr else None))


def gewarnt(antwort, t):
    """Sagt die Antwort des Kill-Switch, dass vom Titel t vielleicht zu viel verkauft wurde?"""
    return any(t in text and ("zu viel" in text or "Journal nicht lesbar" in text) for text in antwort["errors"])


def knopf(name, alles=False):
    e = S.e
    if e is None:
        return
    spur(f"KNOPF {name}{' ALLES' if alles else ''}")
    S.zaehler[name] = S.zaehler.get(name, 0) + 1

    def druecken():
        if name == "kill":
            if alles:
                S.alles_erlaubt = True
            S.kill_laeuft, S.journal_weg = True, False
            r = e.kill(liquidate_all=alles)
            S.kill_laeuft = False
            for t in S.zu_viel:
                if not gewarnt(r, t):
                    verstoss("I3b", f"Kill-Switch hat Stuecke eines Menschen in {t} verkauft und sagt es nicht: {r}")
            S.zu_viel.clear()
            if "Notverkauf ist abgebrochen" in str(r["errors"]):
                verstoss("I8", f"Programmfehler im Kill-Switch: {r['errors']}")
            S.kills.append((Uhr.mono, r))
            S.gekillt = Uhr.mono if not laeuft() and S.e is e else None
            spur(f"KILL FERTIG {r}")
        elif name == "start":
            kills = S.zaehler["kill"]
            e.start()
            if S.zaehler["kill"] == kills:                      # Start wurde nach dem letzten Kill gedrueckt: Der spaetere Knopf gilt
                S.gekillt = None
        else:
            getattr(e, name)()
    WELT.starten(name, "knopf", druecken)


def am_punkt(k, fn):
    """Fuehrt fn am k-ten Haltepunkt des Bot-Threads ab jetzt aus. Laeuft kein Bot: sofort."""
    if laeuft():
        WELT.haken.append((WELT.punkte + k, fn))
    else:
        fn()


# ---------------------------------------------------------------- Der Mensch
def eigene_schreiben():
    """Hat er keine eigenen Stuecke, loescht er die Datei oft, statt {} zu speichern. Beides muss dasselbe bedeuten."""
    S.bestaetigt = {t: m for t, m in ((t, S.b.besitz[t]["mensch"]) for t in TITEL) if m > 1e-4}
    datei = S.ordner / "eigene_bestaende.json"
    S.datei_um = Uhr.mono
    if not S.bestaetigt and S.loeschen.random() < 0.5:
        datei.unlink(missing_ok=True)
        spur("MENSCH loescht eigene_bestaende.json")
        return
    datei.write_text(json.dumps(S.bestaetigt), encoding="utf-8")
    os.utime(datei, (time.time(), time.time()))                 # der Bot fragt, wann die Datei zuletzt gespeichert wurde
    spur(f"MENSCH schreibt eigene_bestaende.json {S.bestaetigt}")


def freigabe():
    """Ein Mensch arbeitet die Meldung richtig ab: Eigene Stuecke bestaetigen, vergessene Bot-Stuecke verkaufen, Sperre loeschen."""
    datei = S.ordner / "order_unklar.json"
    if not datei.exists() or S.e is None:
        return
    try:
        offen = {t: sum(x["quantity"] for x in S.e.journal.get_all_open_trades() if x["ticker"] == t) for t in TITEL}
    except Exception:
        return
    for t in TITEL:
        zu_viel = round(S.b.besitz[t]["bot"] - offen[t], 6)
        for o in S.b.offen():
            if o["ticker"] == t and o["quantity"] > 0:
                o["status"], o["_fertig"] = "CANCELLED", Uhr.mono
        if zu_viel > 1e-4 and markt():
            hand_verkauf(t, zu_viel, vom_bot=True)
    eigene_schreiben()
    datei.unlink(missing_ok=True)
    S.zaehler["freigabe"] += 1
    spur("MENSCH loescht order_unklar.json")


def hand_verkauf(t, menge, vom_bot=False):
    b = S.b
    if menge <= 1e-6 or not markt():
        return
    if vom_bot:
        S.hand_vom_bot[t] = (b.nid, Uhr.mono)
    elif abs(menge - b.besitz[t]["bot"]) <= 1e-4:                # genau so viele, wie der Bot hat: Ob er dessen Stuecke meint, weiss nur er
        S.mehrdeutig[t] = menge
    if menge > b.bestand(t) - b.reserviert(t) + 1e-9:
        for o in b.offen():
            if o["ticker"] == t and o["quantity"] < 0:
                o["status"], o["_fertig"] = "CANCELLED", Uhr.mono
    b.nid += 1
    o = {"id": b.nid, "ticker": t, "quantity": -menge, "type": "MARKET", "status": "NEW", "filledQuantity": 0.0, "side": "SELL",
         "createdAt": n.iso(), "limitPrice": None, "stopPrice": None, "_mensch": True, "_vom_bot": vom_bot}
    b.orders.append(o)
    for i in range(S.teile.choice([1, 2, 3]) if S.teile else 1, 0, -1):
        offen = menge - o["filledQuantity"]
        b.fuelle(o, offen if i == 1 else min(round(menge / 3, 2), offen))    # min: ein Rest von 0.016 in drei Teilen zu 0.01 waere mehr, als da ist


# ---------------------------------------------------------------- Ereignisse
def stop_von(t):
    s = [o for o in S.b.orders if o["type"] == "STOP" and o["ticker"] == t]
    return s[-1]["stopPrice"] * s[-1].get("_faktor", 1.0) / S.faktor[t] if s else erster_stop(t) * 0.997


def ereignis(ev):
    b, name, a = S.b, ev[1], ev[2:]
    if name in ("hand_kauf", "hand_verkauf"):
        WELT.schlafen(max(S.datei_um + 3 - Uhr.mono, 0))        # zwischen zwei Handgriffen vergehen ein paar Sekunden
        if S.kill_laeuft:
            spur("MENSCH wartet auf den Kill-Switch und handelt so lange nicht")
            return
    spur(f"-- EREIGNIS {name} {a}")
    if name == "kurs":
        t, art = a
        k, stop0, sp = kauf_ab(t), erster_stop(t), stop_von(t)
        b.kurs_setzen(t, {"trigger": k, "neutral": (k + stop0) / 2, "soft": sp * 1.001, "stop": sp * 0.9985, "gap": sp * 0.94,
                          "hoch1": k + 1.3 * (k - stop0), "hoch3": k + 3.5 * (k - stop0), "ziel": k + 9 * (k - stop0)}[art])
    elif name == "stopp_und_zurueck":                           # Stop loest aus, der Kurs springt sofort zurueck
        t = a[0]
        alt = b.kurs[t]
        f = S.faktor[t]
        b.kurs_setzen(t, stop_von(t) * 0.999)
        Uhr.wecker.append((Uhr.mono + 2, lambda: b.kurs_setzen(t, alt * f / S.faktor[t])))
    elif name == "fehler":
        b.einzel += [tuple(a[:3])] * a[3]
    elif name == "netz":
        b.netz.append((Uhr.mono + a[0], a[1], random.Random(a[2])))
        S.gestoert_bis = max(S.gestoert_bis, Uhr.mono + a[0] + 60)
    elif name == "plan":
        b.plaene.append(a[0])
    elif name == "depot":
        b.verzug = a[0]
        S.gestoert_bis = max(S.gestoert_bis, Uhr.mono + a[1] + 2 * a[0])
        Uhr.wecker.append((Uhr.mono + a[1], lambda: setattr(b, "verzug", 0.0)))
    elif name == "historie":
        b.hist_verzug = a[0]
        S.gestoert_bis = max(S.gestoert_bis, Uhr.mono + a[1] + a[0])
        Uhr.wecker.append((Uhr.mono + a[1], lambda: setattr(b, "hist_verzug", 1.0)))
    elif name == "absturz":
        am_punkt(a[0], lambda: absturz(a[1]))
    elif name == "kill":
        am_punkt(a[0], lambda: knopf("kill", a[1]))
    elif name in ("pause", "resume", "start"):
        am_punkt(a[0], lambda: knopf(name))
    elif name == "hand_kauf":
        if split_offen(a[0]):
            spur(f"MENSCH kauft nicht: Den Split in {a[0]} hat der Bot noch nicht verbucht (siehe split)")
        elif markt():
            b.von_hand_kaufen(a[0], a[1])
            S.hand_gekauft[a[0]] = Uhr.mono
            if a[2] is not None:
                Uhr.wecker.append((Uhr.mono + a[2], eigene_schreiben))
    elif name == "hand_verkauf":
        t, art = a[:2]
        bes = b.besitz[t]
        if art.startswith("bot") and any(o["ticker"] == t and o["type"] == "MARKET" and o["quantity"] < 0 for o in b.offen()):
            spur("MENSCH sieht in der App, dass der Verkauf des Bots noch offen ist, und verkauft nicht zusaetzlich")
        elif art == "eigene":
            hand_verkauf(t, bes["mensch"])
        elif art == "eigene_teil":
            hand_verkauf(t, round(bes["mensch"] / 2, 2))
        elif art == "bot":
            hand_verkauf(t, bes["bot"], vom_bot=True)
        elif art == "bot_teil":
            hand_verkauf(t, round(bes["bot"] / 2, 2), vom_bot=True)
        if a[2] or (art.startswith("bot") and bes["mensch"] > 1e-4):
            eigene_schreiben()                                  # verkauft er Stuecke des Bots und hat selbst welche, muss er das sagen
    elif name == "journal":
        S.journal_bis, S.journal_art = Uhr.mono + a[0], a[1]
        S.gestoert_bis = max(S.gestoert_bis, S.journal_bis + 60)
    elif name == "kerzen_alt":
        S.kerzen_alt, S.kerzen_alt_bis = a[0], Uhr.mono + a[1]
        if S.e is not None:
            S.e._swing_attempt.clear()
    elif name == "yahoo":
        S.yahoo_bis = Uhr.mono + a[0]
    elif name == "bruch":
        S.bruch[SYM[a[0]]] = Uhr.mono + a[1]
        if S.e is not None:
            S.e._swing_attempt.clear()
            S.e._swing_exit_checked.clear()
    elif name == "nacht":
        nacht()
    elif name == "split":
        split(*a)
    elif name == "freigabe":
        freigabe()


def nacht():
    """Bis zum naechsten Handelstag, 10:05 Uhr New York. Der Bot laeuft weiter, nur seltener (sonst dauert der Test zu lange)."""
    S.settings["poll_interval_seconds"] = 2400
    warten = naechste_zeit(10, 5, morgen=True)
    WELT.schlafen(warten - 2500)
    S.settings["poll_interval_seconds"] = 60
    WELT.schlafen(2500)


def split_offen(t):
    """Weiss der Bot von dem Aktiensplit in t noch nichts? Dann steht im Journal noch die alte Stueckzahl."""
    if not S.grob[t]:
        return False
    try:
        j = sum(x["quantity"] for x in S.e.journal.get_all_open_trades() if x["ticker"] == t)
    except Exception:                                           # der Bot laeuft gerade nicht, oder das Journal ist nicht lesbar
        return S.b.besitz[t]["bot"] > rest(t)
    return abs(j - S.b.besitz[t]["bot"]) > max(rest(t), 0.01 * j)


def split(t, faktor, zeigt, minuten, yahoo_s):
    """Aktiensplit vor dem naechsten Handelstag: so viele Minuten vor der Eroeffnung, bei -1 eine Minute danach. zeigt: siehe T212MitBuch.split.
    yahoo_s: So lange zeigt Yahoo noch die alten Tageskerzen. Haelt ein Mensch in dem Titel Stuecke, faellt der Split aus: Welche Stuecke
    danach wem gehoeren, kann der Bot aus einer Zahl nicht ablesen (bekannte Grenze, steht in fallen.md). Aus demselben Grund kauft er dort
    erst wieder, wenn der Bot den Split verbucht hat (split_offen)."""
    b, eroeffnung = S.b, Uhr.mono + naechste_zeit(9, 30, morgen=True)

    def warten_bis(sekunden):
        WELT.schlafen(max(eroeffnung + sekunden - Uhr.mono, 0))
    b.einzel = []                                               # sonst verteilten sich ein paar Fehler hintereinander ueber die ganze Nacht
    S.settings["poll_interval_seconds"] = 2400
    warten_bis(min(-2500, -minuten * 60))
    if minuten * 60 < 2500:                                     # siehe nacht: Spaetestens zur Eroeffnung sieht er wieder jede Minute nach
        S.settings["poll_interval_seconds"] = 60
    warten_bis(-minuten * 60)
    if b.besitz[t]["mensch"] > 1e-4 or S.bestaetigt.get(t):
        spur(f"kein Split in {t}: Dort haelt ein Mensch Stuecke")
    elif not 5 < b.kurs[t] / faktor < 5000:                     # ganze Cent waeren sonst zu grob
        spur(f"kein Split in {t}: Der Kurs waere danach {b.kurs[t] / faktor:g}")
    else:
        S.zaehler["split"] += b.besitz[t]["bot"] > 1e-4
        S.faktor[t] *= faktor
        S.grob[t] = max(1.0, S.grob[t] * faktor)
        b.split(t, faktor, zeigt)
        b.besitz[t]["bot"] = round(b.besitz[t]["bot"] * faktor, 6)
        b.groesste[t] *= faktor
        spur(f"SPLIT {t}: aus 1 werden {faktor:g}, Kurs jetzt {b.kurs[t]:g}, Bot haelt {b.besitz[t]['bot']:g}, in der Historie: {zeigt or 'nichts'}")
        Uhr.wecker.append((Uhr.mono + yahoo_s, lambda: S.yahoo_faktor.update({t: S.faktor[t]})))      # kam inzwischen noch ein Split, gleich beide
    warten_bis(-2500)
    S.settings["poll_interval_seconds"] = 60
    warten_bis(2100)


GET_WEGE = ("/portfolio", "/equity/orders", "/history/orders", "/account/cash")


def gedraenge(seed):
    """Fast alles passiert innerhalb weniger Minuten im selben Titel: Ein Mensch haelt oder kauft dort Stuecke, der Stop loest aus,
    Antworten fehlen, Orders gehen nur zum Teil durch, Historie und Depot hinken nach. Da lagen am 28.12.2026 die meisten Fehler."""
    r = random.Random(seed)
    sz = {"seed": seed, "start": r.choice(["2027-01-12", "2027-03-11", "2027-06-16", "2026-12-28"]), "sperrfrist": r.choice([0, 0, 3]),
          "order": "limit", "b_kurs": "neutral", "ev": []}
    if r.random() < 0.7:
        sz["ev"].append([r.choice([30, 60, 75]), "hand_kauf", A, r.choice([0.8, 2.0, 5.0, 15.0, 40.0]), r.choice([None, 0, 0, 0, 30])])
    bauen = {
        "kurs": (18, lambda: (A, r.choice(["stop", "stop", "stop", "stop", "gap", "soft", "trigger", "trigger", "hoch1", "hoch3"]))),
        "stopp_und_zurueck": (6, lambda: (A,)),
        "fehler": (20, lambda: r.choice([
            ("POST", "MARKET SELL", r.choice(["timeout", "weg", "408", "504"]), r.choice([1, 1, 2])),
            ("POST", "MARKET SELL", r.choice(["timeout", "weg", "connect", "429"]), 1),
            ("GET", "/history/orders", r.choice(["timeout", "502", "429"]), r.randint(1, 8)),
            ("GET", r.choice(["/portfolio", "/equity/orders"]), r.choice(["timeout", "502", "429"]), r.randint(1, 5)),
            ("DELETE", "STOP", r.choice(["timeout_an", "zu_spaet", "zu_spaet", "timeout", "502"]), r.randint(1, 3))])),
        "plan": (12, lambda: (r.choice(["langsam", "sehr_langsam", "teil", "teil_spaet", "teil_nie", "nie", "verworfen", "teil_verworfen", "teil_verworfen"]),)),
        "historie": (12, lambda: (r.choice([5, 10, 25, 60, 120, 200]), r.choice([60, 200, 600]))),
        "depot": (6, lambda: (r.choice([3, 10, 25, 60]), r.choice([60, 200]))),
        "hand_kauf": (7, lambda: (A, r.choice([0.8, 2.0, 5.0, 15.0, 40.0]), r.choice([None, 0, 0, 30, 200]))),
        "hand_verkauf": (8, lambda: (A, r.choice(["eigene", "eigene_teil", "bot", "bot_teil"]), r.random() < 0.7)),
        "kill": (5, lambda: (r.randint(0, 60), False)),
        "start": (5, lambda: (r.randint(0, 20),)),
        "absturz": (5, lambda: (r.choice([1, 2, 3, 5, 8, 13, 21, 34, 55]) + r.randint(0, 4), r.choice([5, 30, 300]))),
        "journal": (2, lambda: (r.choice([10, 60, 200]), r.choice(["schreiben", "alles"]))),
        "freigabe": (4, lambda: ()),
    }
    namen, gewichte = list(bauen), [bauen[k][0] for k in bauen]
    for _ in range(r.randint(4, 12)):
        name = r.choices(namen, gewichte)[0]
        sz["ev"].append([r.choice([0, 0, 1, 1, 3, 10, 30, 60, 75]), name, *bauen[name][1]()])
    return sz


def erzeugen(seed):
    if seed >= 1_000_000_000:                                   # derselbe Ablauf, dazu Aktiensplits
        r, sz = random.Random(f"Split {seed}"), erzeugen(seed - 1_000_000_000)
        for _ in range(r.choice([1, 1, 1, 2])):
            sz["ev"].insert(r.randint(0, len(sz["ev"])), [r.choice([0, 3, 30, 75]), "split", r.choice([A, A, A, B]), r.choice([2, 2, 3, 4, 10, 1.5, 1.25, 1.2, 1.1, 0.5, 0.2, 0.1]),
                                                          r.choice(["", "", "tausch", "tausch", "ohne Absender", "differenz"]), r.choice([390, 390, 60, 1, -1]),
                                                          r.choice([0, 0, 0, 3600, 30000, 90000])])
        return {**sz, "seed": seed, "stellen": r.choice([4, 4, 3, 2])}
    if seed >= 2_000_000:                                       # derselbe Ablauf, aber Orders gehen oft in Teilen durch, und die Historie sieht anders aus
        r = random.Random(f"Historie {seed}")
        return {**erzeugen(seed - 2_000_000), "seed": seed, "historie": r.choice(["je Teil", "Teil allein", "ohne Summe"]), "laufend": r.random() < 0.6}
    if seed >= 1_000_000:
        return gedraenge(seed)
    r = random.Random(seed)
    sz = {"seed": seed, "start": r.choice(["2027-01-12", "2027-01-15", "2027-03-11", "2027-03-25", "2027-06-16", "2027-11-23", "2026-12-28", "2027-10-28"]),
          "sperrfrist": r.choice([0, 0, 3]), "order": r.choice(["limit"] * 5 + ["market"]), "b_kurs": r.choice(["trigger", "neutral"]), "ev": []}
    t_ = lambda: r.choice([A, A, A, B])
    bauen = {
        "kurs": (18, lambda: (t_(), r.choice(["trigger", "trigger", "neutral", "soft", "stop", "stop", "gap", "hoch1", "hoch3", "ziel"]))),
        "stopp_und_zurueck": (3, lambda: (t_(),)),
        "fehler": (12, lambda: r.choice([
            ("GET", r.choice(GET_WEGE), r.choice(["timeout", "502", "connect", "429"]), r.randint(1, 4)),
            ("POST", r.choice(["LIMIT BUY", "MARKET SELL", "STOP SELL", "MARKET BUY"]), r.choice(["timeout", "weg", "408", "504", "connect", "connect_timeout", "429", "abgelehnt"]), r.randint(1, 3)),
            ("DELETE", r.choice(["STOP", "LIMIT"]), r.choice(["timeout", "502", "408", "timeout_an", "zu_spaet"]), r.randint(1, 4))])),
        "netz": (5, lambda: (r.choice([30, 90, 200, 400]), r.choice([0.1, 0.3, 0.6, 1.0]), r.randrange(10**6))),
        "plan": (8, lambda: (r.choice(["langsam", "sehr_langsam", "teil", "teil_spaet", "teil_nie", "nie", "verworfen", "teil_verworfen"]),)),
        "depot": (4, lambda: (r.choice([3, 10, 25, 60]), r.choice([60, 200, 600]))),
        "historie": (4, lambda: (r.choice([3, 10, 25, 60]), r.choice([60, 200, 600]))),
        "absturz": (8, lambda: (r.choice([1, 2, 3, 5, 8, 13, 21, 34, 55]) + r.randint(0, 4), r.choice([5, 30, 300, 3000]))),
        "kill": (6, lambda: (r.randint(0, 60), r.random() < 0.15)),
        "start": (6, lambda: (r.randint(0, 20),)),
        "pause": (2, lambda: (r.randint(0, 40),)),
        "resume": (3, lambda: (r.randint(0, 20),)),
        "hand_kauf": (6, lambda: (t_(), r.choice([0.5, 2.0, 5.0, 40.0]), r.choice([None, 0, 0, 30, 200]))),
        "hand_verkauf": (4, lambda: (t_(), r.choice(["eigene", "eigene", "eigene_teil", "bot", "bot_teil"]), r.random() < 0.7)),
        "journal": (3, lambda: (r.choice([10, 60, 200]), r.choice(["schreiben", "alles"]))),
        "kerzen_alt": (2, lambda: (r.choice([1, 2, 5]), r.choice([300, 3000, 90000]))),
        "yahoo": (2, lambda: (r.choice([60, 300, 1500]),)),
        "bruch": (3, lambda: (t_(), r.choice([300, 3000, 90000]))),
        "nacht": (4, lambda: ()),
        "freigabe": (6, lambda: ()),
    }
    namen, gewichte = list(bauen), [bauen[k][0] for k in bauen]
    for _ in range(r.randint(3, 14)):
        name = r.choices(namen, gewichte)[0]
        sz["ev"].append([r.choice([0, 1, 3, 10, 30, 60, 75, 100, 200, 400]), name, *bauen[name][1]()])
    return sz


# ---------------------------------------------------------------- Ablauf
def ruhe(minuten=14):
    """Alles gesund, der Bot laeuft einfach weiter."""
    b = S.b
    b.einzel, b.netz, b.plaene, b.verzug, b.hist_verzug = [], [], [], 0.0, 1.0
    S.journal_bis = S.yahoo_bis = S.kerzen_alt_bis = min(Uhr.mono, S.journal_bis)
    S.bruch, S.yahoo_faktor = {}, dict(S.faktor)
    WELT.haken.clear()
    if S.e is not None:
        S.e._swing_attempt.clear()
    WELT.schlafen(120)
    if S.e is None:
        WELT.schlafen(max(S.neustart_um - Uhr.mono, 0) + 60)
    if S.e is None:                                             # Start war gescheitert (Journal gesperrt): Mensch startet noch einmal
        prozess_start()
    if not markt() or naechste_schluss() < (minuten + 5) * 60:
        nacht()
    WELT.schlafen(minuten * 60)


def rest(t):
    """So viele Stuecke des Bots duerfen nach einem Verkauf noch daliegen. Nach einem Aktiensplit hat die Stueckzahl oft mehr Nachkommastellen, als eine
    Order haben darf. So ein Rest laesst sich weder verkaufen noch mit einem Stop absichern. Der Bot meldet ihn als unbekannte Stuecke, und der Mensch
    verkauft ihn in der App (test_120 bis test_124 in test_bot_luecken_2.py). Fragt der Bot gerade nach etwas anderem, oder steht in eigene_bestaende.json
    noch eine zu hohe Zahl, meldet er ihn erst spaeter oder gar nicht. Beim naechsten Split wird der Rest mehr (S.grob)."""
    return max(1e-4, S.grob[t] * 10.0 ** -S.b.stellen[t])


def pruefen_nach_kill():
    b = S.b
    fehler = " ".join(" ".join(r["errors"]) for _, r in S.kills)
    for t in TITEL:
        if b.besitz[t]["bot"] > rest(t) and t not in fehler and "läuft noch" not in fehler:
            verstoss("I6r", f"nach dem Kill-Switch liegen noch {b.besitz[t]['bot']:g} Stueck {t}, die Antwort nennt sie nicht: {fehler[:150]}")


def kauf_laeuft():
    """Kauft der Bot gerade? Dann liegt ein Teil schon im Depot, ins Journal kommt er erst, wenn die Order fertig ist und der Bot nachgesehen hat."""
    return any(o["quantity"] > 0 and not o.get("_mensch") and (o in S.b.offen() or Uhr.mono - o.get("_fertig", -1e9) < 30) for o in S.b.orders)


def pruefen():
    b = S.b
    offen = [dict(x) for x in S.e.journal.get_all_open_trades()]
    for t in TITEL:
        j, d = round(sum(x["quantity"] for x in offen if x["ticker"] == t), 6), b.besitz[t]["bot"]
        m = gemeldet(t)
        if t in S.mehrdeutig and m and abs(j - d) > 1e-4 and abs(j + S.mehrdeutig[t] - d) <= 1e-4:
            pass                                                # der Bot hielt den Verkauf fuer einen seiner Stuecke und fragt nun nach dem Rest
        elif abs(j - d) > rest(t):
            verstoss("I4m" if m else "I4", f"{t}: Journal {j:g}, Bot-Bestand {d:g}, Mensch {b.besitz[t]['mensch']:g}, Meldungen {sorted(set(m))}")
        elif d > rest(t) and not geschuetzt(t):
            verstoss("I5m" if m else "I5", f"{t}: {d:g} Stueck ohne Stop im Markt, Meldungen {sorted(set(m))}")
        reste = [o["id"] for o in b.stops() if o["ticker"] == t and not o.get("_mensch")]
        if d <= 1e-4 and reste:
            verstoss("I5r", f"{t}: Stop {reste} liegt noch im Markt, obwohl der Bot nichts mehr haelt")


def lebendig():
    """Ein Mensch hat alle Meldungen abgearbeitet. Kauft und verkauft der Bot wieder?"""
    b = S.b
    freigabe()
    WELT.schlafen(200)
    freigabe()
    if json.loads((S.ordner / "equity_guard.json").read_text()).get("halted"):
        S.zaehler["not_aus"] += 1
        return
    S.settings["swing_reentry_cooldown_days"] = 0
    for _ in range(2):
        leer = {t for t in TITEL if b.besitz[t]["bot"] <= 1e-4}
        for t in TITEL:                                         # alte Positionen durch einen Kursfall beenden, sonst kein Kaufsignal
            ruhig = (kauf_ab(t) + erster_stop(t)) / 2            # unter der Einstiegsmarke, sonst kauft er gleich wieder
            b.kurs_setzen(t, min(stop_von(t) * 0.99, ruhig) if t not in leer else ruhig)
        WELT.schlafen(400)
        if not any(b.besitz[t]["bot"] > 1e-4 for t in leer):     # sonst hat er genau in dem Moment gekauft, als der Kurs sprang: noch ein Kursfall
            break
    nacht()
    if json.loads((S.ordner / "equity_guard.json").read_text()).get("halted") or S.e.state.status.name == "DAILY_LIMIT":
        S.zaehler["not_aus"] += 1                               # der Kursfall selbst hat das Kapital gedrueckt (auch durch Stuecke des Menschen)
        return
    if any(1e-4 < b.besitz[t]["bot"] <= rest(t) for t in TITEL):
        freigabe()                                              # siehe rest
        WELT.schlafen(200)
    frei = [t for t in TITEL if b.besitz[t]["mensch"] <= 1e-4 and b.besitz[t]["bot"] <= 1e-4]
    if any(b.besitz[t]["bot"] > rest(t) for t in TITEL):
        verstoss("I9", f"Bot verkauft nach dem Kursfall nicht: {b.besitz}")
        return
    if not frei or b.cash < 4000:                               # der Mensch hat das Geld ausgegeben
        S.zaehler["kein_titel_frei"] += 1
        return
    t = frei[0]
    for x in TITEL:
        b.kurs_setzen(x, (kauf_ab(x) + erster_stop(x)) / 2)
    b.kurs_setzen(t, kauf_ab(t))
    WELT.schlafen(420)
    for _ in range(14):                                         # mitten im Durchlauf steht im Dashboard kurz nur das Kaufsignal: noch einmal hinsehen
        if b.besitz[t]["bot"] > 1e-4 or "steht noch in data/eigene_bestaende.json" in str((S.e.state.last_signals.get(t) or {}).get("reason")):
            break
        WELT.schlafen(5)
    if b.besitz[t]["bot"] <= 1e-4 and "steht noch in data/eigene_bestaende.json" in str((S.e.state.last_signals.get(t) or {}).get("reason")):
        eigene_schreiben()                                      # er hat seine Stuecke laengst verkauft und liest jetzt im Dashboard, woran es liegt
        WELT.schlafen(420)
    if b.besitz[t]["bot"] <= 1e-4 and S.e.state.status.name == "DAILY_LIMIT":
        S.zaehler["not_aus"] += 1
        return
    if b.besitz[t]["bot"] <= 1e-4:
        grund = (S.e.state.last_signals.get(t) or {}).get("reason", "")
        sperre = (S.ordner / "order_unklar.json").read_text(encoding="utf-8")[:200] if (S.ordner / "order_unklar.json").exists() else ""
        verstoss("I9", f"Bot kauft {t} trotz Signal nicht: {grund} {sperre} Status {S.e.state.status} last_error {S.e.state.last_error}")
        return
    if not geschuetzt(t):
        verstoss("I9", f"neuer Kauf {t} ohne Stop")
    b.kurs_setzen(t, stop_von(t) * 1.001)
    WELT.schlafen(400)
    if b.besitz[t]["bot"] > rest(t) or any(x["ticker"] == t for x in S.e.journal.get_all_open_trades()):
        verstoss("I9", f"Bot verkauft {t} unter dem Stop nicht: {b.besitz[t]}")
        return
    S.zaehler["lebendig"] += 1


def lauf(sz, mit_spur=False):
    global WELT, S
    Uhr.wecker.clear()
    Uhr.mono = 1000.0
    j, m, t = map(int, sz["start"].split("-"))
    Uhr.basis = datetime(j, m, t, 10, 5, tzinfo=NY).timestamp() - 1000.0
    WELT = W.Welt(Uhr)
    S = SimpleNamespace(b=None, e=None, ordner=pathlib.Path(tempfile.mkdtemp(prefix="zufall_")), verstoesse={}, meldungen=[], spur=[] if mit_spur else None,
                        event=-1, journal_bis=0.0, journal_art="", journal_weg=False, gestoert_bis=0.0, yahoo_bis=0.0, kerzen_alt=0, kerzen_alt_bis=0.0, bruch={},
                        nackt={t: None for t in TITEL}, nackt_max=0.0, ende=False, start_fehler=0, kills=[], gekillt=None, alles_erlaubt=False,
                        bestaetigt={}, max_pos=0, neustart_um=0.0, datei_um=-1e9, kill_laeuft=False, hand_vom_bot={t: (0, -1e9) for t in TITEL}, zu_viel=set(), historie_weg=-1e9,
                        hand_gekauft={t: -1e9 for t in TITEL}, mehrdeutig={}, teile=random.Random(sz["seed"]) if sz.get("historie") else None,
                        loeschen=random.Random(f"Datei loeschen {sz['seed']}"), faktor={t: 1.0 for t in TITEL}, yahoo_faktor={},
                        grob={t: 0.0 for t in TITEL},                      # siehe rest, 0 = noch kein Aktiensplit
                        zaehler={"absturz": 0, "kill": 0, "freigabe": 0, "not_aus": 0, "lebendig": 0, "kein_titel_frei": 0, "split": 0},
                        settings={**n.SET, "swing_reentry_cooldown_days": sz["sperrfrist"], "entry_order_type": sz["order"], "poll_interval_seconds": 60})
    be.notify, be.fetch_candles, be.fetch_next_earnings = melden, kerzen, lambda s, timeout_seconds=20: None
    be.JOURNAL_DB_FILE = S.ordner / "journal.db"
    b = S.b = ZBroker()
    b.hist_verzug = 1.0
    b.historie_art, b.historie_laufend = sz.get("historie", ""), sz.get("laufend", False)
    b.stellen = dict.fromkeys(TITEL, sz.get("stellen", 4))
    if sz["b_kurs"] == "neutral":
        b.kurs[B] = round((n.KURS[B] + n.SETUP["BBB"].stop) / 2, 2)
    try:
        waechter()
        prozess_start()
        WELT.schlafen(75)
        for i, ev in enumerate(sz["ev"]):
            S.event = i
            WELT.schlafen(ev[0])
            ereignis(ev)
        S.event = 100
        WELT.schlafen(30)
        ruhe()
        if S.e is not None and not S.e.is_running():
            if S.gekillt:
                pruefen_nach_kill()
            knopf("start")
            WELT.schlafen(150)
        if S.e is not None:
            knopf("resume")
        S.event = 101
        ruhe()
        nacht()
        WELT.schlafen(420)
        if any(gemeldet(t) for t in TITEL):                     # er macht, was in den Meldungen steht. Danach muss alles stimmen
            freigabe()
            eigene_schreiben()
            WELT.schlafen(900)
        for _ in range(60):                                     # hoechstens fuenf Minuten, so lange dauert kein Kauf
            if not kauf_laeuft():
                break
            WELT.schlafen(5)
        pruefen()
        S.event = 102
        lebendig()
    except W.Deadlock as d:
        verstoss("I8", f"DEADLOCK {d}")
        WELT.deadlock = None
    except Exception:
        verstoss("X", traceback.format_exc()[-900:])
    finally:
        S.ende = True
        for a in WELT.akteure:
            if a.fehler:
                verstoss("I8", f"Thread {a.name} gestorben: {a.fehler[-500:]}")
        WELT.haken.clear()
        for _ in range(50):
            if len(WELT.akteure) == 1:
                break
            for a in WELT.akteure[1:]:
                a.abbruch = True
                WELT._wecken(a, Uhr.mono)
            try:
                WELT.schlafen(0)
            except W.Deadlock:
                WELT.deadlock = None
        shutil.rmtree(S.ordner, ignore_errors=True)
    return S


def kurz(sz, s):
    return {"seed": sz["seed"], "verstoesse": s.verstoesse, "kaeufe": sum(1 for o in s.b.kaeufe() if not o.get("_mensch") and not o.get("_system")), "zaehler": s.zaehler,
            "max_pos": s.max_pos, "nackt_max": round(s.nackt_max), "gedrosselt": s.b.gedrosselt, "start_fehler": s.start_fehler}


def kuerzen(sz, code):
    """Streicht Ereignisse, solange derselbe Verstoss bleibt."""
    def geht(z):
        return code in lauf(z).verstoesse
    assert geht(sz), "Verstoss nicht wiederholbar"
    geaendert = True
    while geaendert:
        geaendert = False
        for i in reversed(range(len(sz["ev"]))):
            z = {**sz, "ev": sz["ev"][:i] + sz["ev"][i + 1:]}
            if geht(z):
                sz, geaendert = z, True
        for feld, wert in (("order", "limit"), ("sperrfrist", 3), ("b_kurs", "neutral"), ("start", "2027-01-12")):
            if sz[feld] != wert and geht({**sz, feld: wert}):
                sz, geaendert = {**sz, feld: wert}, True
    return sz



def ein_lauf(saat):
    sz, t0 = erzeugen(saat), time.perf_counter()
    return {**kurz(sz, lauf(sz)), "sek": round(time.perf_counter() - t0, 2)}


def leise():
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)      # unter normal


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--laeufe", type=int, default=200)
    ap.add_argument("--ab", type=int, default=0)
    ap.add_argument("--prozesse", type=int, default=4)
    ap.add_argument("--saaten", default="", help="statt --laeufe und --ab: Startwerte mit Komma")
    ap.add_argument("--saat", type=int, help="einen Ablauf mit Spur zeigen")
    ap.add_argument("--kuerzen", default="", help="mit --saat: Ereignisse streichen, solange dieser Verstoss bleibt")
    ap.add_argument("--ausgabe", default="", help="Datei: eine JSON-Zeile je Ablauf")
    a = ap.parse_args()
    leise()
    if a.saat is not None:
        sz = kuerzen(erzeugen(a.saat), a.kuerzen) if a.kuerzen else erzeugen(a.saat)
        print(json.dumps(sz))
        s = lauf(sz, mit_spur=True)
        print("\n".join(s.spur))
        print(json.dumps(kurz(sz, s), ensure_ascii=False, indent=1))
        sys.exit(bool(s.verstoesse))
    import multiprocessing as mp
    saaten = [int(x) for x in a.saaten.split(",")] if a.saaten else list(range(a.ab, a.ab + a.laeufe))
    summe, arten, schlecht = Counter(), Counter(), []
    with mp.Pool(a.prozesse, initializer=leise) as pool, open(a.ausgabe or os.devnull, "w", encoding="utf-8") as datei:
        for z in pool.imap_unordered(ein_lauf, saaten):
            datei.write(json.dumps(z, ensure_ascii=False) + "\n")
            datei.flush()
            summe.update({**z["zaehler"], "kaeufe": z["kaeufe"]})
            arten.update(z["verstoesse"].keys())
            if z["verstoesse"]:
                schlecht.append(z)
    print(f"{len(saaten)} Ablaeufe, {len(schlecht)} mit Verstoss {dict(arten)} | {dict(summe)}")
    for z in sorted(schlecht, key=lambda z: z["seed"])[:20]:
        for art, v in z["verstoesse"].items():
            print(f"   Saat {z['seed']} {art} (Ereignis {v['event']}, {v['zeit']}): {v['text'][:400]}")
    sys.exit(bool(schlecht))
