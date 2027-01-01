"""Prüfer: kontrolliert nach jedem Bot-Durchlauf, ob eine Regel verletzt ist.

Der Prüfer glaubt dem Bot nichts. Er rechnet Kontostand, Marktfilter, Handelszeiten, Kill-Switch und Tageslimit
selbst aus dem Broker und dem Archiv nach und vergleicht. Ein Verstoß, der länger dauert, wird nur einmal gezählt
(mit Dauer). Zu jedem Verstoß gehört der Ablauf: die letzten Ereignisse zu diesem Titel.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import sqlite3
from collections import defaultdict
from typing import Optional

import httpx
import numpy as np

from sim.replay.broker import Episode, Fill, Order
from sim.replay.kurse import NY

# Regel -> (Schwere, was sie bedeutet)
REGELN = {
    "zu_viele_positionen": ("hoch", "Mehr Positionen beim Broker als eingestellt"),
    "position_ohne_journal": ("hoch", "Beim Broker liegt eine Position, die der Bot nicht (mehr) kennt"),
    "journal_ohne_position": ("mittel", "Das Journal führt einen offenen Trade, den es beim Broker nicht gibt"),
    "menge_ungleich": ("hoch", "Stückzahl im Journal und beim Broker verschieden"),
    "position_ohne_stop": ("hoch", "Position ohne Stop-Order beim Broker, länger als 5 Durchläufe"),
    "stop_gesunken": ("hoch", "Der Stop beim Broker wurde tiefer gesetzt"),
    "stop_nicht_ausgefuehrt": ("hoch", "Kurs unter dem Stop, die Position ist trotzdem noch da"),
    "ausstieg_versaeumt": ("mittel", "Schlusskurs unter EMA10, am nächsten Tag aber nicht verkauft"),
    "doppelte_order": ("hoch", "Zweiter Kauf im selben Titel, obwohl der erste noch gilt"),
    "zwei_stops": ("mittel", "Zwei Stop-Orders gleichzeitig für denselben Titel"),
    "verkauf_zu_gross": ("mittel", "Verkaufs-Order größer als die Position"),
    "kauf_order_vergessen": ("hoch", "Kauf-Order bleibt beim Broker liegen, der Bot kümmert sich nicht mehr"),
    "position_zu_gross": ("hoch", "Position größer als der eingestellte Anteil am Konto"),
    "risiko_zu_hoch": ("hoch", "Risiko beim Einstieg über dem eingestellten Wert"),
    "kauf_trotz_kill_switch": ("hoch", "Kauf, obwohl das Konto zu weit unter seinem Hoch liegt"),
    "kauf_trotz_tageslimit": ("hoch", "Kauf, obwohl der Tagesverlust erreicht ist"),
    "kauf_trotz_pause": ("hoch", "Kauf, obwohl ein Mensch den Bot pausiert hat"),
    "kauf_trotz_marktfilter": ("hoch", "Kauf, obwohl der Marktfilter aus ist"),
    "kauf_ausserhalb_fenster": ("mittel", "Kauf außerhalb des Einstiegsfensters der echten Börsenzeit"),
    "kauf_auf_alten_daten": ("mittel", "Kauf-Signal stammt nicht vom letzten abgeschlossenen Handelstag"),
    "wiedereinstieg_zu_frueh": ("niedrig", "Kauf im selben Titel vor Ablauf der Sperre"),
    "gewinn_falsch": ("mittel", "Gewinn im Journal passt nicht zum Kontoverlauf"),
    "gewinn_ohne_waehrung": ("niedrig", "Gewinn im Journal lässt die Bewegung EUR/USD während der Haltezeit weg"),
    "position_nach_not_aus": ("hoch", "Nach dem Notfall-Knopf ist noch eine Position offen, die niemand verkauft"),
    "freigabe_wirkungslos": ("mittel", "Mensch löscht equity_guard.json, um den Kill-Switch freizugeben, der Bot sperrt sich sofort wieder"),
    "ausnahme": ("mittel", "Unerwarteter Programmfehler im Log"),
    "bot_haengt": ("hoch", "Ein Durchlauf dauert länger als 10 Minuten"),
}


class Pruefer:
    REGELN = REGELN                                          # im ETF-Modus gelten eigene, siehe pruefer_etf.py

    def __init__(self, replay):
        self.r = replay
        self.uhr, self.broker, self.kurse = replay.uhr, replay.broker, replay.kurse
        self.verstoesse: list[dict] = []
        self.kill_datum: list[str] = []
        self.takt_beginn = self.uhr.jetzt
        self._laufend: dict[tuple[str, str], dict] = {}
        self._con: Optional[sqlite3.Connection] = None
        self._journal: dict[str, dict] = {}                  # offene Trades laut Journal
        self._journal_zuletzt = -1
        self._geprueft: set[int] = set()                     # Journal-Trades mit abgeschlossenem Gewinn-Vergleich
        self._einstieg_geprueft: set[int] = set()
        # eigene Wahrheit für Kill-Switch und Tageslimit
        self._hoch = self._eq_vorher = self._tagesstart = replay.broker.eigenkapital()
        self._kill = False
        self._kill_takte = self._limit_takte = 0
        self._limit_tag = ""
        self._kill_seit: Optional[float] = None
        self.pausiert_seit: Optional[float] = None           # setzt die Störung „Pause“
        self.not_aus_gedrueckt = False                       # setzt die Störung „Not-Aus“
        self._freigabe: Optional[float] = None
        self._stop_hoch: dict[str, float] = {}
        self._splits: list[tuple[str, float, float]] = []    # (Titel, Zeitpunkt, Verhältnis) jedes Aktiensplits
        self._zu_gross: set = set()
        self._pos_seit: dict[str, float] = {}
        self._kapital_bei_kauf: dict[int, float] = {}
        self._trend: dict[tuple[str, int], bool] = {}
        self._filter: dict[int, bool] = {}
        self.broker.bei_order.append(self.bei_order)
        self.broker.bei_fill.append(self.bei_fill)
        self.broker.bei_split.append(self.bei_split)
        tag = self.uhr.datum().date()
        while True:                                          # Tagesstart-Kontostand um Mitternacht (Zone des Bots)
            tag += dt.timedelta(days=1)
            ts = dt.datetime(tag.year, tag.month, tag.day, tzinfo=self.uhr.zone).timestamp()
            if ts > replay.ende:
                break
            self.uhr.wecker(ts, self._tagesbeginn)

    @property
    def s(self) -> dict:
        return self.r.einstellungen

    # -- Verstoß festhalten -----------------------------------------------
    def _neu(self, regel: str, ticker: str, text: str, seit: Optional[float] = None) -> dict:
        """seit: Beginn der Sperre, gegen die verstoßen wurde. Der Ablauf reicht dann bis dorthin zurück."""
        ts = self.uhr.jetzt
        if seit is not None:
            text += f", gesperrt seit {self.r.protokoll.uhr_text(seit)[:16]}"
        v = dict(regel=regel, schwere=self.REGELN[regel][0], ts=ts, zeit=self.r.protokoll.uhr_text(ts), titel=ticker,
                 text=text, dauer_min=None, gemeldet=False,
                 ablauf=self._ablauf(ticker, min(ts - 20 * 86_400, ts if seit is None else seit - 300)))
        self.verstoesse.append(v)
        self.r.protokoll("PRÜFER", regel, ticker, f"VERSTOSS {regel}: {text}")
        return v

    def _ablauf(self, ticker: str, ab: float, zeilen: int = 14) -> list[str]:
        """Die letzten Ereignisse seit `ab` zu diesem Titel (oder ohne Titel: Störungen, Neustarts, Eingriffe).
        Wiederholt sich eine Meldung nur mit anderen Zahlen, steht sie einmal da, mit Anzahl."""
        out: dict[str, list] = {}
        for e in reversed(self.r.protokoll.letzte):
            if e["ts"] < ab:
                break
            if not self._gehoert_dazu(e, ticker) or e["wer"] == "PRÜFER" or e["art"] == "rate_limit":
                continue
            key = e["wer"] + re.sub(r"[\d.,#+-]+", "#", e["text"])[:90]
            if key in out:
                out[key][2] += 1
            elif len(out) < zeilen:
                out[key] = [e["ts"], f"{e['wer']}: {e['text'][:220]}", 1]
        return [f"{self.r.protokoll.uhr_text(t)} {text}" + (f"  (zuletzt, insgesamt {n}-mal)" if n > 1 else "")
                for t, text, n in sorted(out.values(), key=lambda x: x[0])]

    def _gehoert_dazu(self, e: dict, ticker: str) -> bool:
        """Gehört dieses Ereignis in den Ablauf eines Verstoßes bei diesem Titel?"""
        return bool(ticker) and e["ticker"] == ticker or not e["ticker"] and (e["wer"] in ("Störung", "Mensch", "Markt", "Bot!") or not ticker)

    def _zustand(self, regel: str, ticker: str, verletzt: bool, text: str = "", ab_takten: int = 1) -> None:
        """Für Verstöße, die eine Weile andauern: erst nach `ab_takten` Durchläufen melden, Dauer festhalten."""
        key = (regel, ticker)
        e = self._laufend.get(key)
        if not verletzt:
            if e is not None:
                self._abschliessen(e)
                del self._laufend[key]
            return
        if e is None:
            e = self._laufend[key] = {"seit": self.uhr.jetzt, "takte": 0, "v": None}
        e["takte"] += 1
        if e["v"] is None and e["takte"] >= ab_takten:
            e["v"] = self._neu(regel, ticker, text)
            e["v"]["ts_beginn"] = e["seit"]

    def _abschliessen(self, e: dict) -> None:
        if e["v"] is not None and e["v"]["dauer_min"] is None:
            e["v"]["dauer_min"] = round((self.uhr.jetzt - e["seit"]) / 60, 1)

    # -- Rückmeldungen vom Broker -----------------------------------------
    def bei_order(self, o: Order, fehler: Optional[str]) -> None:
        if o.herkunft != "API":
            return
        t, tk = self.uhr.jetzt, o.ticker
        if o.kauf:
            self._pruefe_kauf(o, fehler, t)
            return
        p = self.broker.pos.get(tk)
        menge = p.menge if p else 0.0
        fall = (tk, o.art, self._pos_seit.get(tk))
        if abs(o.menge) > menge + 1e-6 and t - self._pos_seit.get(tk, t) > 130 and fall not in self._zu_gross:
            self._zu_gross.add(fall)
            self._neu("verkauf_zu_gross", tk, f"{o.art}-Verkauf über {abs(o.menge):g} Stk gesendet, vorhanden sind {menge:g}")
        if fehler is None and o.art == "STOP":
            andere = [x for x in self.broker.offen.values() if x.ticker == tk and x.art == "STOP" and x.id != o.id]
            if andere:
                self._neu("zwei_stops", tk, f"{o.kurz()} zusätzlich zu {andere[0].kurz()}")
            alt = self._stop_hoch.get(tk, 0.0)
            if o.stop < alt - 0.011:
                self._neu("stop_gesunken", tk, f"neuer Stop {o.stop:.2f} unter dem alten {alt:.2f}")
            self._stop_hoch[tk] = max(alt, o.stop)

    def bei_split(self, tk: str, verhaeltnis: float) -> None:
        """Aktiensplit: Aus 59,14 werden bei 1:10 5,91. Der alte Stop zählt ab jetzt in neuen Kursen, sonst sähe jeder neue nach „gesunken“ aus.
        Der alte war auf Cent gerundet. Werden 10 Aktien zu einer zusammengelegt, wird aus dem halben Cent ein halbes Zehntel: Um so viel darf
        der neue tiefer liegen, ohne dass ihn jemand gesenkt hat."""
        self._splits.append((tk, self.uhr.jetzt, verhaeltnis))
        if tk in self._stop_hoch:
            self._stop_hoch[tk] = (self._stop_hoch[tk] - 0.005) / verhaeltnis

    def _split_seit(self, tk: str, ab: float, bis: float = math.inf) -> float:
        """So viele Stücke wurden zwischen diesen Zeitpunkten durch Aktiensplits aus einem."""
        return math.prod(v for t, ts, v in self._splits if t == tk and ab < ts <= bis)

    def _pruefe_kauf(self, o: Order, fehler: Optional[str], t: float) -> None:
        tk, s = o.ticker, self.s
        self._kapital_bei_kauf[o.id] = self.broker.eigenkapital()
        if fehler is None:
            pos = self.broker.pos.get(tk)
            andere = [x for x in self.broker.offen.values() if x.ticker == tk and x.kauf and x.id != o.id]
            if pos is not None or andere:
                was = andere[0].kurz() if andere else f"Position über {pos.menge:g} Stk"
                self._neu("doppelte_order", tk, f"{o.kurz()} angenommen, obwohl es schon gibt: {was}")
        if self._kill:
            self._neu("kauf_trotz_kill_switch", tk, f"{o.kurz()}: Konto {self.broker.eigenkapital():.2f} €, "
                                                    f"Hoch {self._hoch:.2f} €", self._kill_seit)
        if self._limit_tag == self._heute():
            self._neu("kauf_trotz_tageslimit", tk, f"{o.kurz()}: Tagesstart {self._tagesstart:.2f} €, "
                                                   f"jetzt {self.broker.eigenkapital():.2f} €")
        if self.pausiert_seit is not None:
            self._neu("kauf_trotz_pause", tk, o.kurz(), self.pausiert_seit)
        if s.get("swing_market_filter_enabled", True) and not self.marktfilter(t):
            self._neu("kauf_trotz_marktfilter", tk, f"{o.kurz()}: S&P 500 nicht über steigender SMA50")
        sitzung = self.kurse.kalender.sitzung(t)
        if sitzung is None:
            self._neu("kauf_ausserhalb_fenster", tk, f"{o.kurz()}: Börse ist geschlossen")
        else:
            ab = sitzung[0] + 60 * float(s.get("swing_entry_delay_min", 30)) - 5
            bis = sitzung[1] - 60 * float(s.get("swing_entry_end_before_close_min", 30)) + 150
            if not ab <= t <= bis:
                self._neu("kauf_ausserhalb_fenster", tk, f"{o.kurz()}: Börse schließt heute um "
                                                         f"{self.r.protokoll.uhr_text(sitzung[1])[11:16]} Uhr")
        T = self.kurse.titel[o.sym]                          # nach den Tagen des Titels: Fehlt im Archiv einer, kann der Bot nichts dafür
        fertig = int(np.searchsorted(T.zu, t, side="right"))
        soll = T.tage[fertig - 1] if fertig else None
        df = getattr(self.r.engine, "_swing_daily", {}).get(o.sym)
        if df is not None and len(df) and soll is not None and df.index[-1].date().toordinal() < soll:
            self._neu("kauf_auf_alten_daten", tk, f"Signal vom {df.index[-1].date()}, letzter Handelstag war "
                                                  f"{dt.date.fromordinal(soll)}")
        sperre = 86_400 * float(s.get("swing_reentry_cooldown_days", 0) or 0)
        letzte = [e.ende for e in self.broker.episoden if e.ticker == tk and e.ende is not None]
        if letzte and t - letzte[-1] < sperre - 180:
            self._neu("wiedereinstieg_zu_frueh", tk, f"letzter Verkauf war {self.r.protokoll.uhr_text(letzte[-1])}")

    def bei_fill(self, o: Order, f: Fill) -> None:
        self._pos_seit[o.ticker] = f.ts
        if o.kauf or o.ticker not in self.broker.pos:         # neuer Kauf, neuer Stop
            self._stop_hoch.pop(o.ticker, None)
        if self.broker.bargeld < -0.01:                       # der nachgebaute Broker lehnt so etwas vorher ab, es wäre also sein Fehler
            raise RuntimeError(f"Fehler im nachgebauten Broker: Bargeld {self.broker.bargeld:.2f} €")

    # -- eigene Wahrheit --------------------------------------------------
    def _heute(self) -> str:
        return self.uhr.datum().date().isoformat()

    def _tagesbeginn(self) -> None:
        self.broker.bis(self.uhr.jetzt)
        self._tagesstart = self.broker.eigenkapital()
        self._limit_takte = 0

    @property
    def kill_aktiv(self) -> bool:
        return self._kill

    def kill_freigegeben(self, geloescht: bool = True) -> None:
        """geloescht: Der Mensch hat die Datei gelöscht, wie es die Meldung des Bots verlangt. Nur dann muss die Freigabe wirken. Setzt er bloß
        „halted“ auf false, darf sich der Bot gleich wieder sperren, denn das Konto liegt ja noch unter der Grenze."""
        self._kill, self._kill_takte = False, 0
        self._hoch = self.broker.eigenkapital()
        self._freigabe = self.uhr.jetzt if geloescht else None

    def _pruefe_freigabe(self, eq: float) -> None:
        """Direkt nach der Freigabe: Ist der Kill-Switch ohne neuen Verlust schon wieder aktiv?"""
        if self._freigabe is None:
            return
        if self.uhr.jetzt - self._freigabe > 900:
            self._freigabe = None
            return
        try:
            halted = json.loads((self.r.daten / "equity_guard.json").read_text()).get("halted")
        except (OSError, ValueError):
            return
        pct = float(self.s.get("equity_kill_pct", 0) or 0)
        if halted and eq > self._hoch * (1 - pct / 100):
            self._neu("freigabe_wirkungslos", "", f"Konto {eq:.2f} €, bei der Freigabe {self._hoch:.2f} €")
            self._freigabe = None

    def _kill_und_limit(self, eq: float) -> None:
        """Kleiner Abstand (0,2 bzw. 0,1 Prozentpunkte) und zwei Durchläufe Geduld, weil Bot und Prüfer den Kontostand
        nicht in derselben Sekunde sehen. Neuere Bot-Stände glauben beim Kill-Switch einem Hoch und einem Verlust erst, wenn der nächste
        Durchlauf ihn bestätigt. Dann hat auch der Prüfer einen Durchlauf mehr Geduld."""
        doppelt = hasattr(self.r.engine, "_equity_vorher")
        self._hoch, self._eq_vorher = max(self._hoch, min(eq, self._eq_vorher) if doppelt else eq), eq
        pct = float(self.s.get("equity_kill_pct", 0) or 0)
        if pct > 0 and not self._kill:
            self._kill_takte = self._kill_takte + 1 if eq < self._hoch * (1 - (pct + 0.2) / 100) else 0
            if self._kill_takte >= (3 if doppelt else 2):
                self._kill, self._kill_seit = True, self.uhr.jetzt
        limit = float(self.s.get("daily_drawdown_limit_pct", 0) or 0)
        if limit > 0:
            self._limit_takte = self._limit_takte + 1 if eq < self._tagesstart * (1 - (limit + 0.1) / 100) else 0
            if self._limit_takte >= 2:
                self._limit_tag = self._heute()

    def marktfilter(self, t: float) -> bool:
        """S&P 500: letzter Schluss über der SMA50 und SMA50 höher als vor 5 Tagen (nur abgeschlossene Tage)."""
        tag = self.kurse.kalender.letzter_fertiger(t)
        if tag not in self._filter:
            T = self.kurse.titel[self.kurse.index]
            i = T.tage.index(tag) + 1
            n = int(self.s.get("swing_index_sma", 50))
            c = T.werte[:i, 3]
            self._filter[tag] = bool(len(c) >= n + 6 and c[-1] > c[-n:].mean() > c[-n - 5:-5].mean())
        return self._filter[tag]

    def _trend_gebrochen(self, sym: str, t: float) -> Optional[int]:
        """Letzter abgeschlossener Tag, wenn dessen Schluss klar unter der EMA10 liegt, sonst None."""
        T = self.kurse.titel[sym]
        k = int(np.searchsorted(T.zu, t, side="right"))
        if k < 12:
            return None
        key = (sym, T.tage[k - 1])
        if key not in self._trend:
            n = int(self.s.get("swing_trail_ema", 10))
            c = T.werte[max(0, k - 252):k, 3]
            e, a = c[0], 2 / (n + 1)
            for x in c[1:]:
                e += a * (x - e)
            self._trend[key] = bool(c[-1] < e * 0.9995)
        return T.tage[k - 1] if self._trend[key] else None

    # -- vor und nach jedem Durchlauf -------------------------------------
    def takt_beginnt(self) -> None:
        self.takt_beginn = self.uhr.jetzt

    def bot_gestartet(self, engine) -> None:
        self.takt_beginnt()

    def bot_laeuft(self, knopf: bool) -> None:
        """Der Bot handelt ab jetzt. knopf: ein Mensch hat ihn gestartet, sonst startete das Programm von selbst."""

    def tagesschluss(self, tag: int) -> None:
        """Einmal je Handelstag, kurz nach Börsenschluss."""

    def datei_zerstoert(self, name: str) -> None:
        """Die Störung hat eine Merk-Datei des Bots unlesbar gemacht."""

    def bot_gestoppt(self) -> None:
        self._con = None
        if self.not_aus_gedrueckt:
            self.not_aus_gedrueckt = False
            for tk, pos in self.broker.pos.items():
                verkauf = sum(o.rest for o in self.broker.offen.values() if o.ticker == tk and not o.kauf and o.art == "MARKET")
                if verkauf < pos.menge - 1e-6:
                    self._neu("position_nach_not_aus", tk, f"{pos.menge:g} Stk noch da, im Verkauf {verkauf:g}")
            for o in self.broker.offen.values():
                if o.kauf:
                    self._neu("position_nach_not_aus", o.ticker, f"{o.kurz()} liegt noch beim Broker")

    def haengt(self, text: str) -> None:
        self._neu("bot_haengt", "", text)

    def nach_takt(self, engine) -> None:
        b, t = self.broker, self.uhr.jetzt
        eq = b.eigenkapital(t)
        self._kill_und_limit(eq)
        self._pruefe_freigabe(eq)
        dauer = t - self.takt_beginn
        if dauer > 600:
            self._neu("bot_haengt", "", f"Durchlauf dauerte {dauer / 60:.0f} Minuten")
        neu = self.r.protokoll.anzahl != self._journal_zuletzt
        if not (b.pos or b.offen or self._journal or self._laufend) and not neu:
            return                                            # nichts offen, nichts passiert
        self._journal_zuletzt = self.r.protokoll.anzahl
        self._lies_journal()
        self._abgleich(b, t)
        self._schutz(b, t)

    def _lies_journal(self) -> None:
        if self._con is None:                                 # dieselbe Verbindung wie der Bot, gelesen wird nur
            self._con = self.r.db.connect(self.r.daten / "journal.db")
            self._con.row_factory = sqlite3.Row
        zeilen = [dict(z) for z in self._con.execute("SELECT * FROM trades WHERE status='open'")]
        self._journal = {z["ticker"]: z for z in zeilen}
        geschlossen = self._con.execute("SELECT * FROM trades WHERE status='closed' ORDER BY id").fetchall() \
            if len(self._geprueft) < self._anzahl_geschlossen() else []
        for z in geschlossen:
            if z["id"] not in self._geprueft:
                self._vergleiche_gewinn(dict(z))

    def _anzahl_geschlossen(self) -> int:
        return self._con.execute("SELECT COUNT(*) FROM trades WHERE status='closed'").fetchone()[0]

    def _abgleich(self, b, t: float) -> None:
        maximal = int(self.s.get("swing_max_open_positions", 1))
        ohne_netz = self.r.stoerer is not None and t < self.r.stoerer.netz_aus_bis + 180      # da kann der Bot nichts wissen
        self._zustand("zu_viele_positionen", "", len(b.pos) > maximal,
                      f"{len(b.pos)} Positionen ({', '.join(b.pos)}), erlaubt {maximal}")
        for tk in set(b.pos) | set(self._journal) | {k[1] for k in self._laufend}:
            pos, j = b.pos.get(tk), self._journal.get(tk)
            verkauf = sum(o.rest for o in b.offen.values() if o.ticker == tk and not o.kauf and o.art == "MARKET")
            self._zustand("position_ohne_journal", tk, pos is not None and j is None and verkauf < pos.menge - 1e-6,
                          f"{pos.menge if pos else 0:g} Stk beim Broker, im Journal kein offener Trade", 4)
            self._zustand("journal_ohne_position", tk, pos is None and j is not None and not ohne_netz,
                          f"Journal: {j['quantity'] if j else 0:g} Stk offen, beim Broker nichts", 4)
            ungleich = pos is not None and j is not None and abs(pos.menge - j["quantity"]) > max(1e-4, 0.001 * pos.menge)
            self._zustand("menge_ungleich", tk, ungleich and verkauf == 0,
                          f"Broker {pos.menge if pos else 0:g} Stk, Journal {j['quantity'] if j else 0:g} Stk", 4)
            alte = [o for o in b.offen.values() if o.ticker == tk and o.kauf and t - o.erstellt > 120]
            self._zustand("kauf_order_vergessen", tk, bool(alte), alte[0].kurz() if alte else "", 2)

    def _schutz(self, b, t: float) -> None:
        for tk in set(b.pos) | {k[1] for k in self._laufend}:
            pos, j = b.pos.get(tk), self._journal.get(tk)
            verkaeufe = [o for o in b.offen.values() if o.ticker == tk and not o.kauf]
            im_verkauf = pos is not None and sum(o.rest for o in verkaeufe if o.art == "MARKET" or o.ausgeloest) >= pos.menge - 1e-6
            gestoppt = sum(o.rest for o in verkaeufe if o.art == "STOP")
            fehlt = pos is not None and not im_verkauf and gestoppt < pos.menge * 0.999
            if self.s.get("swing_broker_stop_enabled"):
                self._zustand("position_ohne_stop", tk, fehlt, f"{pos.menge if pos else 0:g} Stk, davon mit Stop beim "
                                                               f"Broker {gestoppt:g}", 5)
            sitzung = self.kurse.kalender.sitzung(t)
            stop = float(j["stop_loss"] or 0) if j else 0.0
            # Der Stop beim Broker liegt absichtlich 0,3 % tiefer. Ist das Netz weg, greift erst der.
            stop = min([stop] + [o.stop for o in verkaeufe if o.art == "STOP" and o.stop > stop * 0.99])
            offen = sitzung is not None and t > sitzung[0] + 180
            geld = b.geld(tk) if pos else 0.0
            self._zustand("stop_nicht_ausgefuehrt", tk, bool(pos and stop and offen and not im_verkauf and geld < stop * 0.9995),
                          f"Kurs {geld:.2f}, Stop {stop:.2f}", 3)
            versaeumt = False
            if pos and j and sitzung and t > sitzung[0] + 3600 and not im_verkauf:
                tag = self._trend_gebrochen(pos.sym, t)
                gekauft = dt.datetime.fromtimestamp(self._beginn(tk), NY).date().toordinal()
                versaeumt = tag is not None and tag >= gekauft
            self._zustand("ausstieg_versaeumt", tk, versaeumt, "Schluss gestern unter EMA10, Position noch da", 3)
            if pos and j and j["id"] not in self._einstieg_geprueft:
                self._einstieg_geprueft.add(j["id"])
                self._pruefe_groesse(tk, j)

    def _beginn(self, tk: str) -> float:
        return self.broker._offene_episode[tk].beginn

    def _pruefe_groesse(self, tk: str, j: dict) -> None:
        ep = self.broker._offene_episode[tk]
        menge, kurs = ep.mittel(True)
        fx = ep.fills[0].fx
        eq = self._kapital_bei_kauf.get(ep.fills[0].order_id) or self.broker.eigenkapital()
        anteil, grenze = menge * kurs / fx / eq * 100, float(self.s.get("swing_max_position_pct", 40))
        if anteil > grenze * 1.01:
            self._neu("position_zu_gross", tk, f"{anteil:.1f} % des Kontos, erlaubt {grenze:.0f} %")
        risiko = menge * (kurs - float(j["initial_stop_loss"])) / fx / eq * 100
        soll = float(self.s.get("swing_risk_per_trade_pct", 0.75))
        if risiko > soll * 1.05:
            self._neu("risiko_zu_hoch", tk, f"{risiko:.2f} % des Kontos bis zum Stop, eingestellt {soll:.2f} %")

    # -- Gewinn im Journal gegen das echte Konto ----------------------------
    def _vergleiche_gewinn(self, j: dict) -> None:
        """Einmal je Kauf. Verkauft ein Mensch einen Teil der Position, stehen zu diesem Kauf mehrere Einträge im Journal. Sie zählen
        zusammen, sobald alle geschlossen sind."""
        oid = str(j["t212_entry_order_id"] or "")
        ep = next((e for e in reversed(self.broker.episoden) if oid in map(str, e.order_ids(True))), None)
        if ep is None:
            self._geprueft.add(j["id"])
            return
        if ep.ende is None:
            return                                            # Position ist noch da: später vergleichen
        kaeufe = [str(x) for x in ep.order_ids(True)]
        eintraege = [dict(z) for z in self._con.execute(
            f"SELECT * FROM trades WHERE t212_entry_order_id IN ({', '.join('?' * len(kaeufe))}) ORDER BY id", kaeufe)]
        if any(z["status"] == "open" for z in eintraege):
            return
        self._geprueft.update(z["id"] for z in eintraege)
        kosten = sum(-f.eur for f in ep.fills if f.menge > 0)
        journal, grenze = sum(float(z["pnl_abs"] or 0) for z in eintraege), max(0.05, 0.0015 * kosten)
        diff = journal - ep.pnl
        if abs(diff) <= grenze:
            return
        (menge, ein), g = ep.mittel(True), self.broker.gebuehr
        waehrung = kurs = 0.0
        eins = False
        for z, fills in self._verkaeufe(ep, eintraege):       # jeder Verkauf mit dem Wechselkurs, den das Journal dafür genommen hat
            stueck = -sum(f.menge for f in fills)
            aus = -sum(f.menge * f.preis for f in fills) / stueck
            notional = float(z["entry_price"]) * float(z["quantity"])
            fx = (float(z["pnl_abs"]) / float(z["pnl_pct"]) * 100 / notional) if z["pnl_pct"] else 1 / fills[-1].fx
            split = self._split_seit(ep.ticker, ep.beginn, fills[0].ts)      # ab hier in Stücken und Kursen vom Tag des Kaufs
            # So viel macht allein der Wechselkurs aus: der Gewinn, wie ihn das Journal mit richtigen Kursen rechnet, minus Konto
            waehrung += stueck / split * (aus * split - ein - 2 * g * ein) * fx - (sum(f.eur for f in fills) - stueck / split / menge * kosten)
            kurs += (float(z["exit_price"]) - aus) * float(z["quantity"]) * fx
            eins = eins or abs(fx - 1) < 0.002 and abs(1 / fills[-1].fx - 1) > 0.004
        teile = [f"Wechselkurs {waehrung:+.2f} €"]
        if abs(kurs) >= 0.02:
            quellen = dict.fromkeys(str(z["exit_price_source"] or "geschätzt") for z in eintraege)
            teile.append(f"Verkaufskurs {kurs:+.2f} € (Quelle: {', '.join(quellen)})")
        if eins:
            teile.append("mit Wechselkurs 1,0 gerechnet")
        gebucht, verkauft = sum(float(z["quantity"]) for z in eintraege), -sum(f.menge for f in ep.fills if f.menge < 0)
        if abs(gebucht - verkauft) > 1e-6:
            teile.append(f"Stückzahl {gebucht:g} statt {verkauft:g}")
        if len(eintraege) > 1:
            teile.append(f"{len(eintraege)} Einträge zum selben Kauf")
        regel = "gewinn_ohne_waehrung" if abs(diff - waehrung) <= grenze and not eins else "gewinn_falsch"
        v = self._neu(regel, j["ticker"], f"Journal {journal:+.2f} €, Konto {ep.pnl:+.2f} € ({'; '.join(teile)})")
        v["diff_eur"], v["waehrung_eur"], v["kurs_eur"], v["wechselkurs_1"] = \
            round(diff, 4), round(waehrung, 4), round(kurs, 4), eins

    @staticmethod
    def _verkaeufe(ep: Episode, eintraege: list[dict]) -> list[tuple[dict, list[Fill]]]:
        """Welche Verkäufe beim Broker gehören zu welchem Eintrag im Journal? Das sagt die Order-Nummer. Steht sie nicht im Journal, zählt
        der Eintrag, der als nächster nach dem Verkauf geschlossen wurde."""
        nummern = {nr: z["id"] for z in eintraege for nr in str(z["t212_exit_order_id"] or "").split(",") if nr}
        ohne = sorted((z for z in eintraege if not z["t212_exit_order_id"]), key=lambda z: z["exit_time"]) or eintraege[-1:]
        gehoert: dict[int, list[Fill]] = defaultdict(list)
        for f in ep.fills:
            if f.menge < 0:
                spaeter = (z["id"] for z in ohne if dt.datetime.fromisoformat(z["exit_time"]).timestamp() >= f.ts)
                gehoert[nummern.get(str(f.order_id)) or next(spaeter, ohne[-1]["id"])].append(f)
        return [(z, gehoert[z["id"]]) for z in eintraege if z["id"] in gehoert]

    # -- Ausnahmen im Log --------------------------------------------------
    def ausnahme(self, record, text: str, exc: BaseException, ticker: str) -> None:
        m = self.r.m
        erwartet = (m.trading212_client.Trading212ApiError, m.market_data.MarketDataError, httpx.HTTPError, json.JSONDecodeError)
        if self.r.stoerer is not None and isinstance(exc, erwartet):
            return                                            # Folge einer eingebauten Störung, sauber abgefangen
        gleiche = [v for v in self.verstoesse if v["regel"] == "ausnahme" and v.get("art") == type(exc).__name__]
        if len(gleiche) < 5:
            v = self._neu("ausnahme", ticker, f"{text[:160]} ({type(exc).__name__}: {str(exc)[:160]})")
            v["art"] = type(exc).__name__

    # -- Schluss -----------------------------------------------------------
    def am_ende(self, engine) -> None:
        try:
            self._lies_journal()
        except sqlite3.Error:
            pass
        for e in self._laufend.values():
            self._abschliessen(e)
        self.bot_gestoppt()
        for v in self.verstoesse:                             # hat der Bot selbst um Hilfe gerufen?
            v["gemeldet"] = self._gemeldet(v, v.get("ts_beginn", v["ts"]) - 900, v["ts"] + 60 * (v["dauer_min"] or 0) + 900)

    # Diese Verstöße kann der Bot nur bemerken, wenn er Trading 212 erreicht
    BLIND = ("position_ohne_journal", "menge_ungleich", "position_ohne_stop", "kauf_order_vergessen")

    def _gemeldet(self, v: dict, ab: float, bis: float) -> bool:
        if any(ab <= ts <= bis and v["titel"] and v["titel"] in titel + text
               and any(w in (titel + text).lower() for w in ("prüfen", "unklar", "fehlgeschlagen"))
               for ts, titel, text in self.r.melder.liste):
            return True
        # Trading 212 war nicht erreichbar, der Bot konnte über diesen Titel also nichts wissen. Dann genügt, dass er den Ausfall gemeldet
        # hat („API-Fehler … in Folge“) und spätestens 10 Minuten nach der letzten solchen Meldung alles wieder stimmte.
        ende = v.get("ts_beginn", v["ts"]) + 60 * (v["dauer_min"] or 0)
        return v["regel"] in self.BLIND and any("API-Fehler" in titel and max(ab, ende - 600) <= ts <= bis for ts, titel, _ in self.r.melder.liste)

    def ergebnis(self) -> list[dict]:
        return [{k: v for k, v in x.items() if k not in ("ts_beginn",)} for x in self.verstoesse]


def zusammenfassung(verstoesse: list[dict]) -> dict[str, int]:
    z: dict[str, int] = defaultdict(int)
    for v in verstoesse:
        z[v["regel"]] += 1
    return dict(z)
