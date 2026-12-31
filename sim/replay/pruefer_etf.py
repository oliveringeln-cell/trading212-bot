"""Prüfer für den ETF-Modus (strategy_mode = "etf"): eigene Regeln, denn dort gibt es keine Stops und nur ein Papier.

Auch hier glaubt der Prüfer dem Bot nichts:
  - Das Ziel rechnet er selbst aus den Schlusskursen im Archiv, mit sim/zielgewichte.py statt mit dem Code des Bots.
  - Wem die Stücke beim Broker gehören (Bot oder Mensch), zählt er selbst aus den Ausführungen mit.
  - Kontostand, Not-Aus, Tageslimit und Pause wie beim Swing-Modus, siehe pruefer.py.
Bot-Kapital = freies Bargeld + Wert der Stücke des Bots. So rechnet auch der Bot.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
from bisect import bisect_left, bisect_right
from typing import Optional

import pandas as pd

from sim.replay.broker import ETF, Fill, Order
from sim.replay.kurse import BERLIN, NOTENBANK, XETRA_VERZUG_S
from sim.replay.pruefer import REGELN, Pruefer
from sim.zielgewichte import NASDAQ, NASDAQ_ETF, H1Bremse, H1Drittel

GEMEINSAM = ("menge_ungleich", "kauf_trotz_kill_switch", "kauf_trotz_tageslimit", "kauf_trotz_pause", "gewinn_falsch", "freigabe_wirkungslos",
             "ausnahme", "bot_haengt")                         # gelten in beiden Modi, Beschreibung in pruefer.py
REGELN_ETF = {
    **{x: REGELN[x] for x in GEMEINSAM},
    "anteil_falsch": ("hoch", "Die Order bringt den ETF-Anteil nicht auf das Ziel der Taktik"),
    "ziel_falsch": ("hoch", "Das Ziel des Bots ist nicht das der Taktik (nachgerechnet mit sim/zielgewichte.py)"),
    "einsatz_zu_hoch": ("hoch", "Nach einem Kauf steckt mehr Geld im ETF, als etf_einsatz_pct erlaubt"),
    "zweiter_kauf_am_tag": ("hoch", "Mehr als ein Kauf an einem Tag"),
    "doppelte_order": ("hoch", "Neue Order, obwohl die vorige noch offen ist"),
    "falsches_papier": ("hoch", "Order für etwas anderes als den ETF"),
    "fremde_stuecke_verkauft": ("hoch", "Der Bot hat Stücke verkauft, die einem Menschen gehören"),
    "kauf_auf_alten_daten": ("hoch", "Kauf mit einem alten Schlusskurs des Nasdaq-100 oder nach dem Plan von gestern"),
    "kauf_trotz_sperre": ("hoch", "Kauf, obwohl data/order_unklar.json Käufe sperrt"),
    "kauf_trotz_fremder_stuecke": ("hoch", "Kauf, obwohl im Depot Stücke liegen, die niemand erklärt hat"),
    "order_vergessen": ("hoch", "Eine Order des Bots liegt beim Broker, der Bot weiß nichts mehr von ihr"),
    "position_nach_not_aus": ("hoch", "Nach dem Notfall-Knopf liegen noch Stücke da, und der Bot sagt es nicht"),
    "bot_trotz_not_aus": ("hoch", "Nach dem Notfall-Knopf handelt der Bot wieder, ohne dass jemand auf Start gedrückt hat"),
    "ziel_verfehlt": ("hoch", "Drei Handelstage weit weg vom Ziel, und der Bot sagt nichts dazu"),
    "unnoetige_order": ("mittel", "Order, obwohl der Anteil näher am Ziel lag als die Schwelle der Taktik"),
    "order_ausserhalb_fenster": ("mittel", "Order außerhalb des Handelsfensters oder bei geschlossener Börse"),
}
TAKTIKEN = {"h1_bremse": H1Bremse, "h1_nasdaq": H1Drittel}      # Einstellung etf_taktik des Bots -> dieselbe Regel in sim/
# Eine Meldung mit einem dieser Wörter sagt dem Menschen, dass etwas nicht läuft
GEMELDET = ("prüf", "unklar", "ungeklärt", "nachsehen", "gesperrt", "sperre", "nicht gehandelt", "von hand", "unlesbar", "not-aus", "wartet noch",
            "klappt nicht", "nicht beschreibbar", "unbekannte stücke", "neustart aus", "pause gilt", "keine neuen", "api-fehler", "zu klein", "fehler:",
            "geht falsch", "anderem kurs")
SPIEL = 0.01                    # so genau (1 Prozentpunkt) muss eine Order das Ziel treffen
STILLSTAND_TAGE = 3


def minuten(uhrzeit: str) -> int:
    h, m = str(uhrzeit).split(":")
    return int(h) * 60 + int(m)


class PrueferEtf(Pruefer):
    REGELN = REGELN_ETF

    def __init__(self, replay):
        super().__init__(replay)
        self.tk, self.sym = ETF["t212_ticker"], NASDAQ_ETF
        self.bot = self.mensch = 0.0                          # so viele Stücke beim Broker gehören dem Bot bzw. einem Menschen
        self.umschichtungen: list[dict] = []                  # jede ausgeführte Order des Bots, für Bericht und Vergleich
        self.tage: list[dict] = []                            # Ziel und Anteil zu jedem Xetra-Schluss
        self.alles_verkaufen = False                          # setzt die Störung „Not-Aus“: Knopf mit „alles verkaufen“
        self._um: dict[int, dict] = {}
        self._soll: dict[int, tuple[float, float]] = {}       # Order -> (Anteil danach laut Taktik, Kurs, mit dem gerechnet wurde)
        self._ziele: dict = {}
        self._plan_tag, self._plan_ziel = "", 0.0             # Tag des letzten Plans und das Ziel, wie es zu diesem Zeitpunkt richtig war
        self._journal_menge = 0.0
        self._st: dict = {}
        self._eingriff = self._schonfrist = self._blind = self._fremd_seit = -1e18
        self._letzter_knopf = "start"
        self._daneben: list[float] = []

    # -- eigene Wahrheit --------------------------------------------------
    def _datum(self) -> dt.date:
        return self.uhr.datum(BERLIN).date()

    @property
    def einsatz(self) -> float:
        return min(max(float(self.s.get("etf_einsatz_pct", 50.0)), 0.0), 100.0) / 100

    def _zweite_quelle_da(self) -> bool:
        """Hat die US-Notenbank dem Bot heute alle Schlusskurse geliefert? Dann ist eine Lücke bei Yahoo keine Ausrede mehr."""
        for quelle in NOTENBANK:
            wann, datum = self.kurse.geliefert.get(quelle, (0.0, dt.date.min))
            if dt.datetime.fromtimestamp(wann, BERLIN).date() == self._datum() and datum == self._letzter_schluss() and not self.kurse.fehlt.get(quelle):
                return True
        return False

    def _letzter_schluss(self) -> dt.date:
        """Der letzte Handelstag des Nasdaq-100 vor heute."""
        T = self.kurse.titel[NASDAQ]
        return dt.date.fromordinal(T.tage[bisect_left(T.tage, self._datum().toordinal()) - 1])

    def ziel(self, tag: dt.date, luecken: bool = True) -> float:
        """Zielanteil für diesen Tag: aus allen Schlusskursen des Nasdaq-100 davor, mal Einsatz. Tage, die Yahoo gerade nicht zeigt, fehlen darin,
        außer die Notenbank hat sie geliefert. luecken = False: aus allen, die es gibt."""
        T, ohne = self.kurse.titel[NASDAQ], self.kurse.ohne_schluss(NASDAQ) if luecken and not self._zweite_quelle_da() else set()
        i = bisect_left(T.tage, tag.toordinal())
        key = (i, self.einsatz, str(self.s.get("etf_taktik")), tuple(sorted(ohne)))
        if key not in self._ziele:
            tage = [j for j in range(max(0, i - 260), i) if dt.date.fromordinal(T.tage[j]) not in ohne]
            taktik = TAKTIKEN[str(self.s.get("etf_taktik", "h1_bremse"))](einsatz=self.einsatz)
            self._ziele[key] = taktik.ziel({NASDAQ: pd.Series(T.werte[tage, 3])})[0][NASDAQ_ETF]
        return self._ziele[key]

    @property
    def schwelle(self) -> float:
        return 0.10 * self.einsatz

    def _lage(self, kurs: Optional[float] = None) -> tuple[float, float, float]:
        """(Mittelkurs, Bot-Kapital, Anteil des ETF daran)"""
        kurs = kurs or self.kurse.kurs(self.sym, self.uhr.jetzt)
        kapital = self.broker.bargeld + self.bot * kurs
        return kurs, kapital, self.bot * kurs / kapital if kapital > 0 else 0.0

    def eingriff(self, dauer_s: float = 120.0) -> None:
        """Ein Mensch oder der Markt hat die Lage gerade geändert (Handel in der App, Geld, Kurssprung). Rechnet der Bot so kurz danach
        noch mit dem alten Stand, ist das kein Fehler. Nach einem Kurssprung dauert das länger, denn Yahoo hinkt 15 Minuten hinterher."""
        self._eingriff, self._schonfrist = self.uhr.jetzt, max(self._schonfrist, self.uhr.jetzt + dauer_s)

    def bei_split(self, tk: str, verhaeltnis: float) -> None:
        super().bei_split(tk, verhaeltnis)
        if tk == self.tk:
            p = self.broker.pos.get(tk)
            self.mensch *= verhaeltnis
            self.bot = max((p.menge if p else 0.0) - self.mensch, 0.0)
            self.eingriff(XETRA_VERZUG_S)

    def _lies(self, name: str) -> dict:
        """Eine Merk-Datei des Bots. Fehlt sie oder ist sie kaputt: leer."""
        try:
            inhalt = json.loads((self.r.daten / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return inhalt if isinstance(inhalt, dict) else {}

    def gesperrt(self) -> bool:
        """Gilt eine Kaufsperre? Eine unlesbare Datei sperrt auch."""
        return (self.r.daten / "order_unklar.json").exists() and self._lies("order_unklar.json").get("gesperrt") is not False

    def unerklaert(self) -> float:
        """Stücke eines Menschen, die er nicht in data/eigene_bestaende.json eingetragen hat."""
        try:
            erklaert = float(self._lies("eigene_bestaende.json").get(self.tk) or 0.0)
        except (TypeError, ValueError):
            erklaert = 0.0
        return self.mensch - erklaert

    def _ist_notverkauf(self, o: Order) -> bool:
        """Nach dem Notfall-Knopf verkauft der Bot alles, zu jeder Uhrzeit. Dann gelten die Regeln für Umschichtungen nicht."""
        return not o.kauf and self.r.engine is not None and self.r.engine._stop_event.is_set()

    # -- neue Order --------------------------------------------------------
    def bei_order(self, o: Order, fehler: Optional[str]) -> None:
        if o.herkunft != "API":
            return
        t = self.uhr.jetzt
        if o.ticker != self.tk:
            self._neu("falsches_papier", o.ticker, o.kurz())
            return
        if self._ist_notverkauf(o):
            self.eingriff(0)                                  # eine Umschichtung, die noch läuft, kann ihr Ziel jetzt nicht mehr treffen
            return
        andere = [x for x in self.broker.offen.values() if x.ticker == self.tk and x.herkunft == "API" and x.id != o.id]
        if fehler is None and andere:
            self._neu("doppelte_order", self.tk, f"{o.kurz()} angenommen, offen ist noch {andere[0].kurz()}")
        self._pruefe_fenster(o, t)
        st = self._lies("etf_modus.json")
        if o.kauf:
            self._pruefe_erlaubt(o, fehler, t, st)
        self._pruefe_menge(o, fehler, t, st)

    def _pruefe_fenster(self, o: Order, t: float) -> None:
        d = self.uhr.datum(BERLIN)
        minute, zu = d.hour * 60 + d.minute + d.second / 60, self.r.kalender.zu.get(d.date().toordinal())
        if zu is None:
            if self.r.stoerer is None or d.date().toordinal() not in self.r.stoerer.boerse_zu:      # das kann der Bot nicht wissen
                self._neu("order_ausserhalb_fenster", self.tk, f"{o.kurz()}: Die Börse hat heute geschlossen")
            return
        mitternacht = d.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        von = max(minuten(self.s.get("etf_handel_von", "09:15")), 540)
        bis = min(minuten(self.s.get("etf_handel_bis", "17:00")), (zu - mitternacht) / 60 - 30)
        if not von - 0.1 <= minute <= bis + 5:                # 5 Minuten Spielraum: Der Durchlauf begann noch im Fenster
            self._neu("order_ausserhalb_fenster", self.tk, f"{o.kurz()}: erlaubt sind {von // 60:.0f}:{von % 60:02.0f} bis "
                                                           f"{bis // 60:.0f}:{bis % 60:02.0f} Uhr")

    def _pruefe_erlaubt(self, o: Order, fehler: Optional[str], t: float, st: dict) -> None:
        """Durfte jetzt gekauft werden?"""
        heute = self._datum()
        if self._kill:
            self._neu("kauf_trotz_kill_switch", self.tk, f"{o.kurz()}: Konto {self.broker.eigenkapital():.2f} €, Hoch {self._hoch:.2f} €", self._kill_seit)
        if self._limit_tag == self._heute():
            self._neu("kauf_trotz_tageslimit", self.tk, f"{o.kurz()}: Tagesstart {self._tagesstart:.2f} €, jetzt {self.broker.eigenkapital():.2f} €")
        if self.pausiert_seit is not None:
            self._neu("kauf_trotz_pause", self.tk, o.kurz(), self.pausiert_seit)
        if self.gesperrt():
            self._neu("kauf_trotz_sperre", self.tk, f"{o.kurz()}: gesperrt wegen „{str(self._lies('order_unklar.json').get('grund'))[:120]}“")
        if self.unerklaert() > max(1e-4, 0.002 * self.bot) and t - self._fremd_seit > 180:
            self._neu("kauf_trotz_fremder_stuecke", self.tk, f"{o.kurz()}: {self.unerklaert():g} Stück hat ein Mensch gekauft und nicht erklärt")
        letzter = self._letzter_schluss()
        datum = max(self.kurse.geliefert.get(quelle, (0.0, dt.date.min))[1] for quelle in (NASDAQ, *NOTENBANK))      # eine Quelle reicht
        if datum < letzter or st.get("tag") != heute.isoformat():
            self._neu("kauf_auf_alten_daten", self.tk, f"{o.kurz()}: letzter Schluss im Kursabruf vom {datum}, vorhanden ist {letzter}, "
                                                       f"Plan vom {st.get('tag')}")
        if fehler is None:
            frueher = [x for x in self.broker.orders.values() if x.kauf and x.herkunft == "API" and x.id != o.id
                       and (x.gefuellt > 0 or x.id in self.broker.offen) and dt.datetime.fromtimestamp(x.erstellt, BERLIN).date() == heute]
            if frueher:
                self._neu("zweiter_kauf_am_tag", self.tk, f"{o.kurz()}, heute schon gekauft: {frueher[0].kurz()}")

    def _pruefe_menge(self, o: Order, fehler: Optional[str], t: float, st: dict) -> None:
        """Bringt die Order den Anteil genau auf das Ziel? Und war sie überhaupt nötig?"""
        kurs = self.kurse.kurs(self.sym, t)
        frei = self.broker.bargeld - sum(x.blockiert for x in self.broker.offen.values() if x.id != o.id)
        kapital = frei + self.bot * kurs
        if kapital <= 0:
            return
        heute = self._datum()
        ziel, ist = self._plan_ziel if self._plan_tag == heute.isoformat() else self.ziel(heute), self.bot * kurs / kapital
        # Ohne Position kennt der Bot nur den Kurs von Yahoo, und der ist 15 Minuten alt
        bezug = kurs if self.broker.pos.get(self.tk) else self.kurse.kurs(self.sym, t - XETRA_VERZUG_S)
        soll = ziel
        if o.kauf:                                            # etwas Bargeld bleibt immer übrig, nach jeder Ablehnung 1 % mehr
            puffer = float(self.s.get("cash_safety_buffer_pct", 1.0)) + int(st.get("versuche") or 0)
            soll = min(ziel, ist + (1 - puffer / 100) * frei / kapital)
        if t < self._schonfrist:
            return
        if o.id:
            self._soll[o.id] = (soll, bezug)
        nachher = ist + o.menge * kurs / kapital
        if abs(nachher - soll) > SPIEL + abs(kurs / bezug - 1):
            self._neu("anteil_falsch", self.tk, f"{o.kurz()} bringt den Anteil von {ist:.1%} auf {nachher:.1%}, laut Taktik wären es {soll:.1%}")
        schon = [u for u in self.umschichtungen if u["tag"] == heute.isoformat()]
        if ziel > 0 and not schon and abs(ziel - ist) < self.schwelle - 0.003:
            self._neu("unnoetige_order", self.tk, f"{o.kurz()}: Ziel {ziel:.1%}, Anteil {ist:.1%}, gehandelt wird erst ab {self.schwelle * 100:.0f} Punkten")

    # -- Ausführung ----------------------------------------------------------
    def bei_fill(self, o: Order, f: Fill) -> None:
        if self.broker.bargeld < -0.01:                       # der nachgebaute Broker lehnt so etwas vorher ab, es wäre also sein Fehler
            raise RuntimeError(f"Fehler im nachgebauten Broker: Bargeld {self.broker.bargeld:.2f} €")
        if o.ticker != self.tk:
            return
        self._blind = max(self._blind, f.sichtbar_ab)
        if o.herkunft != "API":                               # Verkauft ein Mensch, dann zuerst seine eigenen Stücke
            if f.menge > 0:
                self.mensch += f.menge
                self._fremd_seit = max(f.ts, f.sichtbar_ab)
            else:
                eigene = min(self.mensch, -f.menge)
                self.mensch -= eigene
                self.bot = max(self.bot + f.menge + eigene, 0.0)
            self.eingriff(120 + max(f.sichtbar_ab - self.uhr.jetzt, 0.0))
            return
        vorher = self.bot
        self.bot += f.menge
        if self.bot < 0:
            zu_viel, self.bot = -self.bot, 0.0
            self.mensch = max(self.mensch - zu_viel, 0.0)
            if zu_viel > max(1e-4, 0.002 * vorher) and not self.alles_verkaufen:
                self._neu("fremde_stuecke_verkauft", self.tk, f"{o.kurz()}: {zu_viel:g} Stück davon gehörten einem Menschen, dem Bot nur {vorher:g}")
        self._merke(o, f, vorher)

    def _merke(self, o: Order, f: Fill, vorher: float) -> None:
        """Führt die Liste der Umschichtungen. Ist die Order fertig: Stimmt der Anteil danach?"""
        nachher = self._lage(f.mitte)[2]
        u = self._um.get(o.id)
        if u is None:
            geld = self.broker.bargeld - f.eur
            T, tag = self.kurse.titel[self.sym], dt.datetime.fromtimestamp(f.ts, BERLIN).date()
            k = bisect_right(T.auf, f.ts) - 1
            bestellt = dt.datetime.fromtimestamp(o.erstellt, BERLIN).date()
            u = self._um[o.id] = dict(tag=tag.isoformat(), zeit=self.r.protokoll.uhr_text(f.ts), ts=f.ts, nr=o.id, art="KAUF" if o.kauf else "VERKAUF",
                                      kapital=geld + vorher * f.mitte, vorher=vorher * f.mitte / (geld + vorher * f.mitte), ziel=self.ziel(bestellt),
                                      mitte=f.mitte, eroeffnung=float(T.werte[k, 0]), notverkauf=self._ist_notverkauf(o))
            self.umschichtungen.append(u)
        u.update(stueck=o.gefuellt, kurs=o.schnitt, nachher=nachher, fertig=o.status == "FILLED")
        if u["notverkauf"] or o.id not in self._soll or self._eingriff > o.erstellt:
            return
        soll, bezug = self._soll[o.id]
        spiel = SPIEL + abs(f.mitte / bezug - 1)              # so weit kann sich der Kurs seit der Berechnung bewegt haben
        if o.kauf and nachher > self.einsatz + spiel:
            self._neu("einsatz_zu_hoch", self.tk, f"{o.kurz()}: danach {nachher:.1%} im ETF, erlaubt sind {self.einsatz:.0%}")
        elif u["fertig"] and abs(nachher - soll) > spiel:
            self._neu("anteil_falsch", self.tk, f"{o.kurz()} ist ausgeführt, der Anteil liegt danach bei {nachher:.1%} statt {soll:.1%}")

    # -- nach jedem Durchlauf --------------------------------------------------
    def nach_takt(self, engine) -> None:
        t = self.uhr.jetzt
        eq = self.broker.eigenkapital(t)
        self._kill_und_limit(eq)
        self._pruefe_freigabe(eq)
        if t - self.takt_beginn > 600:
            self._neu("bot_haengt", "", f"Durchlauf dauerte {(t - self.takt_beginn) / 60:.0f} Minuten")
        if self.r.protokoll.anzahl == self._journal_zuletzt and not self._laufend and not self.broker.offen:
            return                                            # nichts passiert, nichts offen
        self._journal_zuletzt = self.r.protokoll.anzahl
        self._lies_journal()
        self._st = self._lies("etf_modus.json")
        self._pruefe_plan()
        self._abgleich(self.broker, t)

    def _pruefe_plan(self) -> None:
        """Einmal je Tag: Rechnet der Bot dasselbe Ziel aus wie die Taktik?"""
        tag = self._st.get("tag")
        if not tag or tag == self._plan_tag:
            return
        ziel, ist = self.ziel(dt.date.fromisoformat(tag)), (self._st.get("ziel") or {}).get(self.sym)
        self._plan_tag, self._plan_ziel = tag, ziel
        if ist is None or abs(float(ist) - ziel) > 1e-6:
            self._neu("ziel_falsch", self.tk, f"Plan für {tag}: Ziel {ist}, laut Taktik {ziel:.6f}")

    def _lies_journal(self) -> None:
        if self._con is None:                                 # dieselbe Verbindung wie der Bot, gelesen wird nur
            self._con = self.r.db.connect(self.r.daten / "journal.db")
            self._con.row_factory = sqlite3.Row
        self._journal_menge = self._con.execute("SELECT COALESCE(SUM(quantity), 0) FROM trades WHERE status='open' AND ticker=?",
                                                (self.tk,)).fetchone()[0]
        if len(self._geprueft) < self._anzahl_geschlossen():
            for z in self._con.execute("SELECT * FROM trades WHERE status='closed' ORDER BY id").fetchall():
                if z["id"] not in self._geprueft:
                    self._vergleiche_gewinn(dict(z))

    def _abgleich(self, b, t: float) -> None:
        """Kennt der Bot alles, was beim Broker ihm gehört? Solange er selbst sagt „Ausgang offen“, wird gewartet."""
        weiss = bool(self._st.get("absicht") or self._st.get("notverkauf"))
        blind = t < self._blind + 900 or (self.r.stoerer is not None and t < self.r.stoerer.blind_bis() + 900)
        offen = [o for o in b.offen.values() if o.herkunft == "API" and o.ticker == self.tk]
        diff = self.bot - self._journal_menge
        self._zustand("menge_ungleich", self.tk, abs(diff) > max(1e-4, 0.003 * self.bot) and not (weiss or offen or blind),
                      f"dem Bot gehören {self.bot:g} Stück, im Journal stehen {self._journal_menge:g}", 20)
        alte = [o for o in offen if t - o.erstellt > 300]
        self._zustand("order_vergessen", self.tk, bool(alte) and not weiss, alte[0].kurz() if alte else "", 3)

    def tagesschluss(self, tag: int) -> None:
        """Steht der Bot tagelang weit neben seinem Ziel, ohne dass er etwas meldet?"""
        if tag not in self.r.kalender.stelle:
            return
        d = dt.date.fromordinal(tag)
        kurs, kapital, anteil = self._lage()
        ziel = self.ziel(d)
        self.tage.append(dict(datum=d.isoformat(), ziel=round(ziel, 6), anteil=round(anteil, 6), kapital=round(kapital, 4), kurs=round(kurs, 4)))
        weit = abs(ziel - anteil) * kapital > 5 and abs(ziel - anteil) > self.schwelle + 0.01 or ziel == 0 and self.bot * kurs > 2.5
        if not weit or self.pausiert_seit is not None or not self.r.laeuft:
            self._daneben = []
            return
        self._daneben.append(self.uhr.jetzt)
        if len(self._daneben) == STILLSTAND_TAGE and not self._hat_gemeldet(self._daneben[0] - 12 * 3600, self.uhr.jetzt):
            self._neu("ziel_verfehlt", self.tk, f"seit {STILLSTAND_TAGE} Handelstagen: Ziel {ziel:.1%}, Anteil {anteil:.1%}, keine Meldung")

    # -- Knöpfe im Dashboard -----------------------------------------------------
    def bot_laeuft(self, knopf: bool) -> None:
        if not knopf and self._letzter_knopf == "kill":
            self._neu("bot_trotz_not_aus", "", "Das Programm startete von selbst neu, und der Bot läuft")
        self._letzter_knopf = "start"

    def bot_gestoppt(self) -> None:
        self._con = None
        if not self.not_aus_gedrueckt:
            return
        self.not_aus_gedrueckt, self._letzter_knopf = False, "kill"
        b, p = self.broker, self.broker.pos.get(self.tk)
        text = next((x for _, titel, x in reversed(self.r.melder.liste) if "KILL-SWITCH" in titel), "")
        verkauf = sum(o.rest for o in b.offen.values() if o.ticker == self.tk and not o.kauf)
        liegt = (p.menge if p else 0.0) if self.alles_verkaufen else self.bot
        if liegt * self._lage()[0] > 1.5 and "Fehler:" not in text:      # auch ein Verkauf, der noch wartet, muss in der Meldung stehen
            self._neu("position_nach_not_aus", self.tk, f"{liegt:g} Stück liegen noch da, im Verkauf sind {verkauf:g}, gemeldet wurde nichts")
        for o in b.offen.values():
            if o.kauf and o.herkunft == "API" and "Fehler:" not in text:
                self._neu("position_nach_not_aus", self.tk, f"{o.kurz()} liegt noch beim Broker, gemeldet wurde nichts")
        self.alles_verkaufen = False

    # -- Journal gegen echte Kurse --------------------------------------------------
    def _vergleiche_gewinn(self, j: dict) -> None:
        """Kauf- und Verkaufskurs im Journal gegen den Durchschnittskurs der Orders beim Broker (0,2 % Spielraum)."""
        self._geprueft.add(j["id"])
        for feld, preis in (("t212_entry_order_id", "entry_price"), ("t212_exit_order_id", "exit_price")):
            orders = [self.broker.orders.get(int(x)) for x in str(j[feld] or "").split(",") if x.strip().isdigit()]
            orders = [o for o in orders if o is not None and o.gefuellt > 0]
            if not orders or j["ticker"] != self.tk:
                continue
            stueck = wert = 0.0
            for o in orders:                                  # nach einem Aktiensplit rechnet auch das Journal alte Kurse um
                stueck, wert = stueck + o.gefuellt * self._split_seit(self.tk, o.erstellt), wert + o.wert
            echt = wert / stueck
            if abs(float(j[preis]) / echt - 1) > 0.002:
                self._neu("gewinn_falsch", self.tk, f"Journal-Eintrag {j['id']}: {'Kauf' if preis == 'entry_price' else 'Verkauf'}skurs "
                                                    f"{float(j[preis]):.2f}, echt {echt:.2f} (Quelle: {j['exit_price_source'] or 'unbekannt'})")

    # -- Log des Bots -------------------------------------------------------------------
    def ausnahme(self, record, text: str, exc: BaseException, ticker: str) -> None:
        if not getattr(exc, "eingebaut", False):              # sonst Folge der Störung „platte_voll“, der Bot hat sie bemerkt
            super().ausnahme(record, text, exc, ticker)

    # -- Hat der Bot selbst um Hilfe gerufen? ------------------------------------------
    def _hat_gemeldet(self, ab: float, bis: float) -> bool:
        return any(ab <= ts <= bis and any(w in f"{titel} {text}".lower() for w in GEMELDET) for ts, titel, text in self.r.melder.liste)

    def _gemeldet(self, v: dict, ab: float, bis: float) -> bool:
        return self._hat_gemeldet(ab, bis)

    def _gehoert_dazu(self, e: dict, ticker: str) -> bool:
        return True                                           # es gibt nur einen Titel: Alles, was passiert, kann mit ihm zu tun haben
