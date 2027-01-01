"""Störungen für den Replay: zufällig, aber mit einem Startwert jederzeit genau wiederholbar.

Ein Störungslauf beginnt an einem zufälligen Tag mit eingeschaltetem Marktfilter und endet einige Handelstage nach
dem ersten Kauf. Die Störungen treffen bevorzugt die heiklen Momente: kurz nach einer Order, mit offener Position.
"""
from __future__ import annotations

import datetime as dt
import random
import zlib
from bisect import bisect_right
from collections import Counter
from typing import Optional

import httpx

from sim.replay.broker import Fill, Order
from sim.replay.kurse import INDEX, lese_tage, oeffne_archiv
from sim.replay.uhr import Neustart, UhrSperre

ARTEN = {
    "antwort_verloren": "Order angenommen, die Antwort kommt nie an",
    "netz_weg": "Netz 1 bis 90 Minuten weg, auch mitten im Kauf",
    "zu_viele_anfragen": "Serien von 429-Antworten",
    "serverfehler": "Serien von 5xx-Antworten, Orders mal angenommen, mal nicht",
    "yahoo_aus": "Yahoo antwortet nicht oder leer",
    "yahoo_alt": "Yahoo kennt nachts den letzten Handelstag noch nicht",
    "neustart": "Neustart an beliebiger Stelle, auch direkt nach einer Order",
    "spaet_sichtbar": "Positionen und Historie erscheinen bis zu 90 Sekunden später",
    "teilausfuehrung": "Orders werden nur in Teilen ausgeführt",
    "hand_verkauf": "Ein Mensch verkauft die Position oder einen Teil in der App",
    "stop_im_aus": "Broker-Stop löst aus, während der Bot aus ist",
    "kursluecke": "Kurssprung von 5 bis 35 Prozent mit offener Position",
    "kill_switch": "Kill-Switch löst aus (Schwelle im Test 1,5 %), danach Neustart, kaputte Datei oder Freigabe",
    "tageslimit": "Tageslimit erreicht (Schwelle im Test 0,4 %), danach Neustart",
    "aktiensplit": "Aktiensplit mit offener Position",
    "pause": "Mensch pausiert den Bot, danach startet der Prozess neu",
    "not_aus": "Notfall-Knopf, auch mitten im Kauf",
    "datei_kaputt": "Stromausfall beim Schreiben: broker_stops.json oder equity_guard.json ist leer oder abgeschnitten",
    "gemischt": "Vier Arten gleichzeitig",
}
_MISCHBAR = ("antwort_verloren", "netz_weg", "zu_viele_anfragen", "serverfehler", "yahoo_aus", "yahoo_alt", "neustart",
             "spaet_sichtbar", "teilausfuehrung", "hand_verkauf", "stop_im_aus", "kursluecke")
# Damit Kill-Switch und Tageslimit in einem kurzen Lauf überhaupt vorkommen, gelten dort engere Schwellen
EINSTELLUNGEN = {"kill_switch": {"equity_kill_pct": 1.5}, "tageslimit": {"daily_drawdown_limit_pct": 0.4}}
NACHLAUF = {"kill_switch": 25, "tageslimit": 20, "pause": 15}
NACHLAUF_NORMAL = 10
HOECHSTENS_TAGE = 60                       # Kalendertage ohne Kauf, dann endet der Lauf


def rng_fuer(*teile) -> random.Random:
    return random.Random(zlib.crc32("|".join(str(t) for t in teile).encode()))


def starttage(von: str, bis: str, db: Optional[str] = None) -> list[str]:
    """Handelstage, vor denen der Marktfilter an war (S&P 500 über steigender SMA50)."""
    con = oeffne_archiv(db)
    try:
        a = lese_tage(con, [INDEX], dt.date.fromisoformat(von) - dt.timedelta(days=120), dt.date.fromisoformat(bis))[INDEX]
    finally:
        con.close()
    c, ab, out = a[:, 4], dt.date.fromisoformat(von).toordinal(), []
    for i in range(56, len(a)):
        if a[i, 0] >= ab and c[i - 1] > c[i - 50:i].mean() > c[i - 55:i - 5].mean():
            out.append(dt.date.fromordinal(int(a[i, 0])).isoformat())
    return out


def lauf_daten(startwert: int, art: str, tage: list[str]) -> dict:
    """Zeitraum und Einstellungen des Störungslaufs mit diesem Startwert."""
    von = rng_fuer("start", startwert).choice(tage)
    bis = (dt.date.fromisoformat(von) + dt.timedelta(days=HOECHSTENS_TAGE)).isoformat()
    return dict(von=von, bis=bis, nachlauf_tage=NACHLAUF.get(art, NACHLAUF_NORMAL),
                einstellungen=dict(EINSTELLUNGEN.get(art, {})), stoerung={"art": art, "startwert": startwert})


class Stoerer:
    # Im ETF-Modus gelten andere, siehe stoerungen_etf.py
    ARTEN, MISCHBAR = ARTEN, _MISCHBAR
    DATEIEN = ["broker_stops.json", "equity_guard.json"]

    def __init__(self, replay, konfig: dict):
        self.r = replay
        self.uhr, self.broker, self.kurse = replay.uhr, replay.broker, replay.kurse
        self.art = konfig["art"]
        if self.art not in self.ARTEN:
            raise ValueError(f"Unbekannte Störung {self.art}. Möglich: {', '.join(self.ARTEN)}")
        self.rng = rng_fuer("stoerung", self.art, konfig.get("startwert", 0))
        self.an = {self.art} if self.art != "gemischt" else set(self.rng.sample(self.MISCHBAR, 4))
        self.zaehler: Counter = Counter()
        self.netz_aus_bis = 0.0
        self.fehler_fenster: list[tuple[float, float, tuple, float]] = []
        self.yahoo_fenster: list[tuple[float, float, str, float]] = []
        self.kaeufe = 0
        self.kill_gestoert = False
        self.broker.stoerer = self
        self.broker.sicht_verzug = self._verzug
        self.broker.bei_fill.append(self._fill)
        self.kurse.stoerung = self._yahoo
        for art in sorted(self.an):
            plan = getattr(self, f"_plane_{art}", None)
            if plan is not None:
                plan()

    # -- Werkzeug ---------------------------------------------------------
    def _melde(self, art: str, text: str, ticker: str = "", im_broker: bool = False) -> None:
        """im_broker: Der Broker arbeitet gerade selbst (Ausführung läuft), dann nicht noch einmal anstoßen."""
        self.zaehler[art] += 1
        if not im_broker:
            self.broker.bis(self.uhr.jetzt)                       # damit der Ablauf in der richtigen Reihenfolge steht
        self.r.protokoll("Störung", art, ticker, text)

    def bilanz(self) -> dict:
        return {"art": self.art, "arten": sorted(self.an), "ausgeloest": dict(self.zaehler)}

    def _verteile(self, je_tag: float, fn, sitzung: float = 0.75) -> None:
        """Zufällige Zeitpunkte über den Lauf verteilt, im Mittel `je_tag` pro Handelstag."""
        K = self.r.kalender
        for t in K.tage:
            if not self.uhr.jetzt <= K.auf[t] <= self.r.ende:
                continue
            for _ in range(int(je_tag) + (self.rng.random() < je_tag % 1)):
                if self.rng.random() < sitzung:
                    ts = self.rng.uniform(K.auf[t], K.zu[t])
                else:
                    ts = self.rng.uniform(K.auf[t] - 9 * 3600, K.auf[t] + 15 * 3600)
                self.uhr.wecker(max(ts, self.uhr.jetzt), fn)

    def _danach(self, ts: float, tage_von: int, tage_bis: int, nachts: bool = False) -> float:
        """Zufälliger Zeitpunkt einige Handelstage nach `ts`, in der Sitzung oder nachts danach."""
        K = self.r.kalender
        i = min(max(bisect_right(K._auf, ts) - 1 + self.rng.randint(tage_von, tage_bis), 0), len(K.tage) - 1)
        if nachts:
            return max(ts + 1, K._zu[i] + self.rng.uniform(0.5, 12) * 3600)
        a, b = max(K._auf[i], ts + 1), K._zu[i]
        return self.rng.uniform(a, b) if b > a else ts + 1

    def _pause_s(self) -> float:
        a, b = self.rng.choice([(8, 60), (8, 60), (60, 900), (900, 4 * 3600), (4 * 3600, 26 * 3600), (26 * 3600, 80 * 3600)])
        return self.rng.uniform(a, b)

    def _starte_neu(self, grund: str, pause: Optional[float] = None) -> None:
        if self.r.laeuft:
            self.zaehler["neustart"] += 1
            raise Neustart(self._pause_s() if pause is None else pause, grund)

    # -- Netz und Server ----------------------------------------------------
    def _plane_netz_weg(self) -> None:
        self._verteile(0.3, lambda: self._netz_aus(self.rng.uniform(1, 90) * 60))

    def _netz_aus(self, dauer: float) -> None:
        self.netz_aus_bis = max(self.netz_aus_bis, self.uhr.jetzt + dauer)
        self._melde("netz_weg", f"Netz weg für {dauer / 60:.0f} min")

    def _plane_zu_viele_anfragen(self) -> None:
        self._verteile(0.6, lambda: self._fehlerserie((429,), self.rng.uniform(0.5, 10) * 60, 0.75))

    def _plane_serverfehler(self) -> None:
        self._verteile(0.4, lambda: self._fehlerserie((500, 502, 503, 504), self.rng.uniform(1, 20) * 60, 0.6))

    def _fehlerserie(self, codes: tuple, dauer: float, p: float) -> None:
        self.fehler_fenster.append((self.uhr.jetzt, self.uhr.jetzt + dauer, codes, p))
        self._melde("fehlerserie", f"{dauer / 60:.0f} min lang Antworten {'/'.join(map(str, codes))}")

    def _antwort(self, code: int) -> httpx.Response:
        self.uhr.sleep(0.1)
        if code == 429:
            return httpx.Response(429, headers={"x-ratelimit-reset": str(int(self.uhr.jetzt + self.rng.choice([1, 3, 10, 60])))},
                                  json={"code": "TooManyRequests"})
        return httpx.Response(code, text="<html><body>Bad Gateway</body></html>")

    def vor_anfrage(self, methode: str, pfad: str, koerper: dict, request: httpx.Request) -> Optional[httpx.Response]:
        """Bevor der Broker etwas sieht. Eine Antwort (oder Ausnahme) hier heißt: Der Broker weiß von nichts."""
        t, order = self.uhr.jetzt, methode == "POST"
        if t < self.netz_aus_bis:
            if order:
                self._melde("order_nicht_gesendet", f"kein Netz: {methode} {pfad} kommt nicht raus", koerper.get("ticker", ""))
            if self.rng.random() < 0.25:
                self.uhr.sleep(15.0)
                raise httpx.ConnectTimeout("timed out", request=request)
            self.uhr.sleep(0.05)
            raise httpx.ConnectError("[Errno 11001] getaddrinfo failed", request=request)
        for a, b, codes, p in self.fehler_fenster:
            if a <= t < b and self.rng.random() < p:
                code = self.rng.choice(codes)
                if order and code != 429 and self.rng.random() < 0.5:
                    break                                         # Order kommt an, die Antwort lautet trotzdem 5xx
                if order:
                    self._melde(f"order_{code}", f"{code} auf {methode} {pfad}, Order NICHT angelegt", koerper.get("ticker", ""))
                return self._antwort(code)
        if order and "zu_viele_anfragen" in self.an and self.rng.random() < 0.3:
            self._melde("order_429", f"429 auf {methode} {pfad}", koerper.get("ticker", ""))
            return self._antwort(429)
        if order and "serverfehler" in self.an and self.rng.random() < 0.15:
            self._melde("order_5xx", f"503 auf {methode} {pfad}, Order NICHT angelegt", koerper.get("ticker", ""))
            return self._antwort(503)
        return None

    def nach_anfrage(self, methode: str, pfad: str, koerper: dict, request: httpx.Request, status: int,
                     daten) -> Optional[httpx.Response]:
        """Der Broker hat die Anfrage bearbeitet, der Bot hat die Antwort noch nicht."""
        order, storno, tk, r = methode == "POST" and status == 200, methode == "DELETE" and status == 200, koerper.get("ticker", ""), self.rng
        if not (order or storno):
            return None
        was = "Order" if order else "Storno"
        if "antwort_verloren" in self.an and r.random() < (0.6 if order else 0.3):
            self._antwort_weg(was, pfad, tk, request)
        if "serverfehler" in self.an and r.random() < 0.3:
            self._melde("order_5xx", f"{was} {pfad} angenommen, Antwort lautet aber 504", tk)
            return self._antwort(504)
        if any(a <= self.uhr.jetzt < b and c[0] >= 500 for a, b, c, _ in self.fehler_fenster) and r.random() < 0.4:
            self._melde("order_5xx", f"{was} {pfad} angenommen, Antwort lautet aber 502", tk)
            return self._antwort(502)
        if order and "netz_weg" in self.an and r.random() < 0.35:
            if r.random() < 0.5:                                  # Netz fällt aus, bevor die Antwort da ist
                self._netz_aus(r.uniform(0.3, 20) * 60)
                raise httpx.ReadError("[WinError 10054] connection reset", request=request)
            self.uhr.wecker(self.uhr.jetzt + r.uniform(0.2, 25), lambda: self._netz_aus(r.uniform(0.3, 20) * 60))
        if order and self.an & {"neustart", "datei_kaputt"} and r.random() < 0.4:
            if r.random() < 0.4:
                self._stromausfall("direkt nach der Order, vor der Antwort")
            self.uhr.wecker(self.uhr.jetzt + r.uniform(0.3, 30), lambda: self._stromausfall("kurz nach der Order"))
        if order and "not_aus" in self.an and "KAUF" in self._letzte_order(tk) and r.random() < 0.35:
            self.uhr.wecker(self.uhr.jetzt + r.uniform(0.3, 9), self._not_aus)
        return None

    def _antwort_weg(self, was: str, pfad: str, tk: str, request: httpx.Request) -> None:
        self._melde("antwort_verloren", f"{was} {pfad} angenommen, Antwort geht verloren", tk)
        if self.rng.random() < 0.6:
            self.uhr.sleep(15.0)
            raise httpx.ReadTimeout("The read operation timed out", request=request)
        raise httpx.RemoteProtocolError("Server disconnected without sending a response.", request=request)

    def _letzte_order(self, tk: str) -> str:
        o = next((x for x in reversed(self.broker.orders.values()) if x.ticker == tk), None)
        return "" if o is None else "KAUF" if o.kauf else "VERKAUF"

    # -- Yahoo --------------------------------------------------------------
    def _plane_yahoo_aus(self) -> None:
        def aus():
            dauer = self.rng.choice([10, 30, 120, 600, 1800]) * 60 * self.rng.uniform(0.5, 1.5)
            art, p = self.rng.choice(["haengt", "leer"]), self.rng.choice([0.3, 0.7, 1.0])
            self.yahoo_fenster.append((self.uhr.jetzt, self.uhr.jetzt + dauer, art, p))
            self._melde("yahoo_aus", f"Yahoo {'antwortet nicht' if art == 'haengt' else 'liefert nichts'} "
                                     f"({p:.0%} der Abrufe) für {dauer / 60:.0f} min")
        self._verteile(0.35, aus)

    def _plane_yahoo_alt(self) -> None:
        K = self.r.kalender
        for t in K.tage:
            if self.uhr.jetzt <= K.auf[t] <= self.r.ende and self.rng.random() < 0.6:
                a = K.zu[t]                                       # ab Börsenschluss fehlt der Tag noch eine Weile
                b = a + self.rng.uniform(2.5, 18) * 3600
                self.yahoo_fenster.append((a, b, "veraltet", self.rng.choice([0.3, 1.0])))
                self.uhr.wecker(a, lambda b=b: self._melde("yahoo_alt", "Yahoo zeigt die neue Tageskerze erst um "
                                                           + self.r.protokoll.uhr_text(b)))

    def _yahoo(self, symbol: str, timeframe: str) -> Optional[str]:
        t = self.uhr.jetzt
        if t < self.netz_aus_bis:
            return "leer"
        for a, b, art, p in self.yahoo_fenster:
            if a <= t < b:
                if art == "veraltet":
                    if timeframe == "1d" and rng_fuer(symbol, int(a)).random() < p:
                        return "veraltet"
                elif timeframe != "twelvedata" and self.rng.random() < p:
                    return art
        return None

    # -- Prozess --------------------------------------------------------------
    def _plane_neustart(self) -> None:
        self._verteile(0.3, lambda: self._starte_neu("Neustart zu zufälliger Zeit"))

    def _plane_datei_kaputt(self) -> None:
        self._verteile(0.2, lambda: self._stromausfall("Stromausfall"))

    def _stromausfall(self, grund: str) -> None:
        if not self.r.laeuft:
            return
        if "datei_kaputt" in self.an:
            self._zerstoere(self.rng.choice(self.DATEIEN))
        self._starte_neu(grund)

    def _zerstoere(self, name: str) -> None:
        pfad = self.r.daten / name
        if not pfad.exists():
            return
        text = pfad.read_text()
        pfad.write_text("" if self.rng.random() < 0.5 else text[:len(text) // 2])
        self._melde("datei_kaputt", f"{name} ist nach dem Ausfall {'leer' if not pfad.read_text() else 'abgeschnitten'}")
        self.r.pruefer.datei_zerstoert(name)

    # -- Broker ---------------------------------------------------------------
    def _verzug(self, o: Order) -> float:
        if "spaet_sichtbar" not in self.an or self.rng.random() < 0.25:
            return 0.0
        s = self.rng.choice([3, 8, 15, 25, 40, 60, 90]) * self.rng.uniform(0.7, 1.0)
        self._melde("spaet_sichtbar", f"Ausführung von #{o.id} erst nach {s:.0f} s in Portfolio und Historie sichtbar",
                    o.ticker, im_broker=True)
        return s

    def neue_order(self, o: Order) -> None:
        if "teilausfuehrung" in self.an and o.herkunft == "API" and self.rng.random() < 0.7:
            nie = o.art == "LIMIT" and self.rng.random() < 0.5
            teile = [(self.rng.uniform(0.1, 0.8), 1e9 if nie else self.rng.uniform(1, 40))]
            if not nie and self.rng.random() < 0.4:
                teile.append((self.rng.uniform(0.05, 0.3), self.rng.uniform(1, 200)))
            o.teile = teile
            self._melde("teilausfuehrung", f"#{o.id} wird zuerst nur zu {teile[0][0]:.0%} ausgeführt"
                                           + (", der Rest nie" if nie else ""), o.ticker, im_broker=True)

    # -- Mit offener Position ---------------------------------------------------
    def _fill(self, o: Order, f: Fill) -> None:
        r = self.rng
        if not o.kauf:
            if "tageslimit" in self.an and f.eur > 0 and self.kaeufe and r.random() < 0.8:
                self.uhr.wecker(f.ts + r.uniform(60, 1800), lambda: self._starte_neu("Neustart nach dem Verlust", r.uniform(8, 120)))
            return
        if len(o.fills) > 1:
            return                                                # weitere Teilausführung desselben Kaufs
        self.kaeufe += 1
        tk, sym = o.ticker, o.sym
        if "hand_verkauf" in self.an and r.random() < 0.85:
            anteil = 1.0 if r.random() < 0.5 else r.uniform(0.2, 0.8)
            ts = f.ts + r.uniform(1, 120) if r.random() < 0.3 else self._danach(f.ts, 0, 5)
            self.uhr.wecker(ts, lambda: self._hand(tk, anteil))
        if "stop_im_aus" in self.an:
            aus = self._danach(f.ts, 0, 3, nachts=r.random() < 0.5)
            dauer = r.uniform(18, 76) * 3600
            self.uhr.wecker(aus, lambda: self._mit_position(tk, lambda: self._starte_neu("Rechner aus", dauer)))
            self._sprung(tk, sym, self._danach(aus + 60, 0, 1), r.uniform(0.75, 0.95))
        if "kursluecke" in self.an and r.random() < 0.9:
            faktor = r.uniform(0.65, 0.95) if r.random() < 0.7 else r.uniform(1.05, 1.35)
            self._sprung(tk, sym, self._danach(f.ts, 0, 4, nachts=r.random() < 0.6), faktor)
        if "kill_switch" in self.an and not self.kill_gestoert:
            self._sprung(tk, sym, self._danach(f.ts, 0, 2, nachts=r.random() < 0.6), r.uniform(0.55, 0.8))
            self.uhr.wecker(self._danach(f.ts, 3, 6), self._nach_kill)
        if "aktiensplit" in self.an:
            v = r.choice([2, 3, 4, 5, 10, 20, 0.5, 0.1])
            self.uhr.wecker(self._danach(f.ts, 0, 3, nachts=True), lambda: self._split(tk, v))
        if "not_aus" in self.an and r.random() < 0.6:
            self.uhr.wecker(self._danach(f.ts, 0, 5, nachts=r.random() < 0.3), self._not_aus)

    def _mit_position(self, tk: str, fn) -> None:
        if tk in self.broker.pos:
            fn()

    def _hand(self, tk: str, anteil: float) -> None:
        if self.broker.mensch_verkauft(tk, anteil):
            self.zaehler["hand_verkauf"] += 1

    def _sprung(self, tk: str, sym: str, ts: float, faktor: float) -> None:
        def los():
            self.broker.bis(self.uhr.jetzt)
            if tk in self.broker.pos:
                self._melde("kurssprung", f"Kurs springt um {(faktor - 1) * 100:+.0f} %", tk)
                self.kurse.schock(sym, self.uhr.jetzt, faktor)
        self.uhr.wecker(ts, los)

    def _split(self, tk: str, v: float) -> None:
        self.broker.bis(self.uhr.jetzt)
        if tk in self.broker.pos and not self.kurse.offen(self.broker.pos[tk].sym, self.uhr.jetzt):
            self.zaehler["aktiensplit"] += 1
            self.broker.aktiensplit(tk, v)

    def _nach_kill(self) -> None:
        """Der Kill-Switch hat ausgelöst: Datei kaputt, Freigabe durch einen Menschen oder nur ein Neustart."""
        if self.kill_gestoert or not self.r.pruefer.kill_aktiv or not self.r.laeuft:
            return
        self.kill_gestoert = True
        w = self.rng.random()
        if w < 0.4:
            self._zerstoere("equity_guard.json")
            self._starte_neu("Stromausfall")
        elif w < 0.7:
            self.zaehler["freigabe"] += 1
            self.r.gib_kill_frei("halted" if self.rng.random() < 0.5 else "datei")
        else:
            self._starte_neu("Neustart trotz aktivem Kill-Switch")

    # -- Knöpfe im Dashboard ------------------------------------------------------
    def _plane_pause(self) -> None:
        K = self.r.kalender
        i = bisect_right(K._auf, self.uhr.jetzt)
        ts = self._danach(K._auf[i], 0, 4)

        def pausieren():
            if not self.r.laeuft:
                return
            self.zaehler["pause"] += 1
            self.r.protokoll("Mensch", "pause", "", "drückt im Dashboard auf Pause")
            self.r.engine.pause()
            self.r.pruefer.pausiert_seit = self.uhr.jetzt
            if self.rng.random() < 0.75:
                self.uhr.wecker(self.uhr.jetzt + self.rng.uniform(0.2, 30) * 3600, lambda: self._starte_neu("Neustart während der Pause"))
            self.uhr.wecker(self.uhr.jetzt + 14 * 86_400, weiter)

        def weiter():
            self.r.protokoll("Mensch", "weiter", "", "hebt die Pause auf")
            self.r.pruefer.pausiert_seit = None
            if self.r.laeuft:
                self.r.engine.resume()
        self.uhr.wecker(ts, pausieren)

    def _not_aus(self) -> None:
        if not self.r.laeuft or self.r.engine._stop_event.is_set():
            return
        self.zaehler["not_aus"] += 1
        self.r.protokoll("Mensch", "not_aus", "", "drückt den Notfall-Knopf (alles verkaufen, Bot stoppen)")
        self.r.pruefer.not_aus_gedrueckt = True
        bot, alles = self.r.engine, self.rng.random() < 0.3
        sperre = next((s for s in vars(bot).values() if isinstance(s, UhrSperre) and s.besetzt()), None)
        if sperre is None:
            bot.kill(liquidate_all=alles)
        else:                                                 # gehärteter Bot, mitten im Kauf: Stopp-Zeichen sofort,
            bot._stop_event.set()                             # verkauft wird erst, wenn der Kauf fertig ist
            sperre.danach(lambda: bot.kill(liquidate_all=alles))

    def pause_nach_stopp(self) -> float:
        return self.rng.uniform(1, 40) * 3600

    def neustart_nach_stopp(self) -> bool:
        """Startet nach dem Notfall-Knopf zuerst das Programm von selbst neu (True) oder drückt ein Mensch auf Start?"""
        return False
