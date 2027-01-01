"""Prüfer für den ETF-Modus (strategy_mode = "etf"): eigene Regeln, denn dort gibt es keine Stops und nur ein Papier.

Auch hier glaubt der Prüfer dem Bot nichts:
  - Das Ziel rechnet er selbst aus den Schlusskursen im Archiv, mit sim/zielgewichte.py statt mit dem Code des Bots.
  - Wem die Stücke beim Broker gehören (Bot oder Mensch), zählt er selbst aus den Ausführungen mit, und was sie dem Konto gebracht haben.
  - Wann der Bot nichts kaufen darf, merkt er sich selbst: seit wann, und ob der Mensch es wirklich freigegeben hat.
  - Kontostand, Not-Aus, Tageslimit und Pause wie beim Swing-Modus, siehe pruefer.py.
Bot-Kapital = freies Bargeld + Wert der Stücke des Bots. So rechnet auch der Bot.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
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
    "kauf_trotz_sperre": ("hoch", "Kauf, obwohl er gesperrt sein muss: laut data/order_unklar.json, nach einem Verkauf von Hand, nach einer zerstörten "
                                  "Merk-Datei oder solange der Ausgang einer Order nicht zu sehen ist"),
    "kauf_trotz_fremder_stuecke": ("hoch", "Kauf, obwohl im Depot Stücke liegen, die niemand erklärt hat"),
    "order_vergessen": ("hoch", "Eine Order des Bots liegt beim Broker, der Bot weiß nichts mehr von ihr"),
    "position_nach_not_aus": ("hoch", "Nach dem Notfall-Knopf liegen noch Stücke da, und der Bot sagt es nicht oder nennt zu wenige"),
    "bot_trotz_not_aus": ("hoch", "Nach dem Notfall-Knopf handelt der Bot wieder, ohne dass jemand auf Start gedrückt hat"),
    "verkauf_verpasst": ("hoch", "Ein Verkauf war fällig und möglich, bis zum Xetra-Schluss kam er nicht"),
    "ziel_verfehlt": ("hoch", "Drei Handelstage weit unter dem Ziel, und der Bot sagt nichts dazu"),
    "journal_ungleich_konto": ("mittel", "Der Gewinn im Journal ist nicht der, den die Stücke des Bots dem Konto gebracht haben"),
    "unnoetige_order": ("mittel", "Order, obwohl der Anteil näher am Ziel lag als die Schwelle der Taktik"),
    "order_ausserhalb_fenster": ("mittel", "Order außerhalb des Handelsfensters oder bei geschlossener Börse"),
}
TAKTIKEN = {"h1_bremse": H1Bremse, "h1_nasdaq": H1Drittel}      # Einstellung etf_taktik des Bots -> dieselbe Regel in sim/
# Welche Meldung sagt dem Menschen genau das, was hier schiefging? Hier stehen Stücke aus den Titeln der Meldungen (app/etf_modus.py, app/bot_engine.py).
# Bei einem Paar muss das zweite Stück im Text stehen. Eine Regel ohne Eintrag gilt nie als gemeldet: Dazu sagt der Bot nichts, was hilft.
_KEIN_HANDEL = ("heute nicht gehandelt", "klappt nicht", "wartet noch", "noch ungeklärt", "_eq unklar", "nicht beschreibbar", "geht falsch",
                "einstellung falsch", "liefert unsinn", "das falsche papier", "nicht prüfbar", "_eq handelt in", "_eq unbekannt")
_KEIN_KAUF = _KEIN_HANDEL + ("käufe bleiben gesperrt", "einstiege gesperrt", "von hand verkauft", "unbekannte stücke", "unlesbar", "not-aus",
                             "limit erreicht", "keine neuen einstiege", "pause gilt", "neustart aus", "order zu klein", "kill-switch",
                             "der bot ruht", "anderes konto", "echtem geld", "api-fehler")
_BESTAND = ("_eq unklar", "noch ungeklärt", "wartet noch", "unbekannte stücke", "einstiege gesperrt", "zustandsdatei unlesbar",
            "von hand verkauft", "nachgetragen", "nicht beschreibbar", "journal-fehler", "api-fehler")
GEMELDET = {
    "verkauf_verpasst": _KEIN_HANDEL + (("kill-switch", "fehler:"),),
    "unklar": (("einstiege gesperrt", "bestand unklar"),),      # dieselbe Regel, aber ein Mensch hat eigene Stücke verkauft und es nicht eingetragen
    "ziel_verfehlt": _KEIN_KAUF,
    "ziel_falsch": ("kursquellen widersprechen sich",),
    "anteil_falsch": ("zu anderem kurs gekauft", "_eq unklar", "unbekannte stücke", "einstiege gesperrt"),
    "abgelehnt": ("klappt nicht",),      # dieselbe Regel, aber Trading 212 hat die Order abgelehnt: Gekauft ist nichts, und genau das sagt der Bot dann
    "einsatz_zu_hoch": ("zu anderem kurs gekauft",),
    "menge_ungleich": _BESTAND,
    "order_vergessen": _BESTAND,
    "position_nach_not_aus": (("kill-switch", "fehler:"),),
    "fremde_stuecke_verkauft": (("kill-switch", "nicht gehören"),),
    "gewinn_falsch": ("angepasst", "journal-fehler"),
    "journal_ungleich_konto": ("angepasst", "journal-fehler", "unbekannte stücke", "zustandsdatei unlesbar"),
    "ausnahme": ("fehler",),
    "bot_haengt": ("api-fehler",),
}
# Ein falscher Schlusskurs wirkt 21 Handelstage lang, gemeldet wird er nur einmal. An einen unklaren Bestand erinnert der Bot einmal am Tag, auch vor 9 Uhr
RUECKBLICK = {"ziel_falsch": 31 * 86_400, "unklar": 9 * 3600}
FOLGEN = ("anteil_falsch", "einsatz_zu_hoch", "unnoetige_order", "verkauf_verpasst", "ziel_verfehlt")      # kann alles von einem falschen Ziel kommen
SPIEL = 0.01                    # so genau (1 Prozentpunkt) muss eine Order das Ziel treffen
KNAPP = 0.003                   # so nah an der Schwelle (0,3 Punkte) darf der Bot anders entscheiden als der Prüfer: Sein Kurs ist Sekunden älter
STILLSTAND_TAGE = 3
CHANCEN = 3                     # so viele Durchläufe muss der Bot im Handelsfenster gehabt haben, bevor ein fehlender Verkauf ein Verstoß ist
KLEIN = 2.5                     # Euro: Kleinere Verkäufe sendet der Bot nicht (swing_min_order_value)
CENT = 0.05                     # Euro: So weit dürfen Journal und Konto auseinanderliegen (Rundung von Stückzahl und Kurs über viele Orders)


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
        self._soll: dict[int, tuple[float, float, float]] = {}      # Order -> (Anteil danach laut Taktik, Kurs, mit dem gerechnet wurde, Einsatz)
        self._begann: dict[int, float] = {}                   # Order -> Beginn des Durchlaufs, in dem der Bot sie berechnet hat
        self._einsatz_takt: Optional[float] = None            # im Durchlauf gilt der Einsatz von seinem Beginn, so liest ihn auch der Bot
        self._ziele: dict = {}
        self._plan_tag, self._plan_ziel = "", 0.0             # Tag des letzten Plans und das Ziel, wie es zu diesem Zeitpunkt richtig war
        self._journal_menge = 0.0
        self._st: dict = {}
        self._eingriff = self._schonfrist = self._blind = self._fremd_seit = -1e18
        self._letzter_knopf = "start"
        self._daneben: list[float] = []                       # Börsenschlüsse nacheinander, an denen ein Kauf fehlte und der Bot nichts dazu sagte
        self._schluss_zuletzt = self.uhr.jetzt
        self._chancen_tag: Optional[dt.date] = None           # Durchläufe dieses Tages, in denen ein Verkauf fällig und möglich war
        self._chancen: list[float] = []
        self._chance_wert = (0.0, 0.0)                        # beim ersten davon: Ziel und Anteil darüber
        self._verkauft_am: Optional[dt.date] = None           # an diesem Tag wurden zuletzt Stücke des Bots verkauft, egal von wem
        self._erledigt: tuple[Optional[dt.date], str] = (None, "")      # an diesem Tag muss der Bot nichts (mehr) verkaufen, und warum
        self._wartet_seit = self.uhr.jetzt                    # Ende des letzten Durchlaufs, seitdem wartet der Bot auf den nächsten
        self._sperren: dict[str, tuple[float, str]] = {}      # eigenes Gedächtnis: Anlass -> (ab wann der Bot es weiß, Grund)
        self._von_hand = 0.0                                  # Stücke des Bots, die ein Mensch seit der letzten Freigabe verkauft hat
        self._geld = 0.0                                      # Euro, die Verkäufe der Stücke des Bots gebracht haben, minus ihre Käufe
        self._verglichen, self._abweichung = 0, 0.0           # so viele geschlossene Einträge und so viel Unterschied kennt der Vergleich schon
        self._stimmte = self.uhr.jetzt                        # da passten Journal und Konto zuletzt zusammen
        self.endvergleich = False                             # ging der Vergleich am Ende des Laufs, oder war da noch etwas offen?

    # -- eigene Wahrheit --------------------------------------------------
    def _datum(self) -> dt.date:
        return self.uhr.datum(BERLIN).date()

    @property
    def einsatz(self) -> float:
        return min(max(float(self.s.get("etf_einsatz_pct", 50.0)), 0.0), 100.0) / 100 if self._einsatz_takt is None else self._einsatz_takt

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
            if not self.einsatz:                              # 0 %: alles verkaufen, die Taktik selbst lehnt diesen Einsatz ab
                return 0.0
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
        self._begann[o.id] = self.takt_beginn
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

    @staticmethod
    def _minute(ts: float) -> float:
        """Minuten seit Mitternacht deutscher Zeit."""
        d = dt.datetime.fromtimestamp(ts, BERLIN)
        return d.hour * 60 + d.minute + d.second / 60

    def _fenster(self, tag: dt.date) -> Optional[tuple[float, float]]:
        """Von wann bis wann darf der Bot an diesem Tag handeln (Minuten seit Mitternacht)? None: Die Börse hat geschlossen."""
        zu = self.r.kalender.zu.get(tag.toordinal())
        if zu is None:
            return None
        return max(minuten(self.s.get("etf_handel_von", "09:15")), 540), min(minuten(self.s.get("etf_handel_bis", "17:00")), self._minute(zu) - 30)

    def _pruefe_fenster(self, o: Order, t: float) -> None:
        fenster = self._fenster(self._datum())
        if fenster is None:
            if self.r.stoerer is None or self._datum().toordinal() not in self.r.stoerer.boerse_zu:      # das kann der Bot nicht wissen
                self._neu("order_ausserhalb_fenster", self.tk, f"{o.kurz()}: Die Börse hat heute geschlossen")
            return
        von, bis = fenster                                    # begann der Durchlauf noch im Fenster, darf die Order bis zu 5 Minuten später kommen
        if not von - 0.1 <= self._minute(t) <= bis + 5 or self._minute(self.takt_beginn) >= bis:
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
        gedaechtnis = sorted(x for x in self._sperren.values() if self.takt_beginn > x[0])      # der Durchlauf begann erst danach, der Bot weiß es also
        ungesehen = next((x for x in self.broker.orders.values() if x.herkunft == "API" and any(f.sichtbar_ab > t for f in x.fills)), None)
        if self.gesperrt():
            self._neu("kauf_trotz_sperre", self.tk, f"{o.kurz()}: gesperrt wegen „{str(self._lies('order_unklar.json').get('grund'))[:120]}“")
        elif gedaechtnis:
            self._neu("kauf_trotz_sperre", self.tk, f"{o.kurz()}: {gedaechtnis[0][1]}, freigegeben hat das noch niemand", gedaechtnis[0][0])
        elif ungesehen:
            self._neu("kauf_trotz_sperre", self.tk, f"{o.kurz()}: Der Ausgang von {ungesehen.kurz()} ist bei Trading 212 noch nicht zu sehen",
                      ungesehen.erstellt)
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
            self._soll[o.id] = (soll, bezug, self.einsatz)
        nachher = ist + o.menge * kurs / kapital
        if abs(nachher - soll) > SPIEL + abs(kurs / bezug - 1):
            v = self._neu("anteil_falsch", self.tk, f"{o.kurz()} bringt den Anteil von {ist:.1%} auf {nachher:.1%}, laut Taktik wären es {soll:.1%}"
                                                    + (f". Trading 212 lehnt ab: {fehler}" if fehler else ""))
            v["abgelehnt"] = bool(fehler)
        schon = [u for u in self.umschichtungen if u["tag"] == heute.isoformat()]
        if ziel > 0 and not schon and abs(ziel - ist) < self.schwelle - KNAPP:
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
                self._verkauf_von_hand(f, min(-f.menge - eigene, self.bot))
            self.eingriff(120 + max(f.sichtbar_ab - self.uhr.jetzt, 0.0))
            return
        vorher = self.bot
        self.bot += f.menge
        if f.menge < 0:
            self._verkauft_am = self._datum()
        self._geld += f.eur * (vorher / -f.menge if self.bot < 0 else 1)      # zu viel verkauft: Der Rest gehört dem Menschen
        if self.bot < 0:
            zu_viel, self.bot = -self.bot, 0.0
            self.mensch = max(self.mensch - zu_viel, 0.0)
            if zu_viel > max(1e-4, 0.002 * vorher) and not self.alles_verkaufen:
                self._neu("fremde_stuecke_verkauft", self.tk, f"{o.kurz()}: {zu_viel:g} Stück davon gehörten einem Menschen, dem Bot nur {vorher:g}")
        self._merke(o, f, vorher)

    # -- eigenes Gedächtnis für die Kaufsperre ---------------------------------
    def _verkauf_von_hand(self, f: Fill, stueck: float) -> None:
        """Ein Mensch hat Stücke des Bots verkauft. Der darf erst wieder kaufen, wenn der Mensch es freigibt. Ausgenommen sind Reste unter 1 Euro
        oder 0,2 %, da macht der Bot ohne Frage weiter, und Stücke, die er selbst nicht mehr kannte (siehe Regel menge_ungleich)."""
        bucht_noch = any(self._lies("etf_modus.json").get(x) for x in ("absicht", "notverkauf"))
        bekannt = stueck if bucht_noch else max(stueck - max(self.bot - self._journal_menge, 0.0), 0.0)
        self._von_hand += bekannt
        if self._von_hand * f.mitte > 1.5 and self._von_hand > 0.003 * self.bot:
            self._sperren["hand"] = (max(f.ts, f.sichtbar_ab), f"Ein Mensch hat {self._von_hand:g} Stück des Bots verkauft")
        self._geld += f.eur * stueck / -f.menge
        self.bot = max(self.bot - stueck, 0.0)
        if stueck > 0:
            self._verkauft_am = self._datum()

    def datei_zerstoert(self, name: str) -> None:
        """Eine Merk-Datei ist nach einem Stromausfall unlesbar. In diesen beiden kann eine Order oder eine Sperre gestanden haben."""
        if name in ("etf_modus.json", "order_unklar.json"):
            self._sperren[name] = (self.uhr.jetzt, f"data/{name} war unlesbar")

    def sperre_geloest(self, art: Optional[str]) -> None:
        """Der Mensch hat nachgesehen und data/order_unklar.json gelöscht. Stand darin nur ein Kauf mit unklarem Ausgang, gilt das nicht für einen
        Verkauf von Hand: Den hat ihm der Bot damit noch nicht gezeigt. Auch nicht, solange Trading 212 den Verkauf selbst noch nicht zeigt."""
        alle, self._sperren = self._sperren, {}
        if "hand" in alle and (art not in (None, "etf") or alle["hand"][0] > self.uhr.jetzt):
            self._sperren["hand"] = alle["hand"]
        else:
            self._von_hand = 0.0

    def _merke(self, o: Order, f: Fill, vorher: float) -> None:
        """Führt die Liste der Umschichtungen. Ist die Order fertig: Stimmt der Anteil danach?"""
        _, kapital, nachher = self._lage(f.mitte)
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
        if u["fertig"] and not u["notverkauf"] and (self._eingriff > self._begann.get(o.id, o.erstellt) or not self._ueber(nachher, kapital)[1]):
            self._nichts_mehr_faellig("heute schon umgeschichtet")
        if u["notverkauf"] or o.id not in self._soll or self._eingriff > o.erstellt:
            return
        soll, bezug, einsatz = self._soll[o.id]
        spiel = SPIEL + abs(f.mitte / bezug - 1)              # so weit kann sich der Kurs seit der Berechnung bewegt haben
        if o.kauf and nachher > einsatz + spiel:
            self._neu("einsatz_zu_hoch", self.tk, f"{o.kurz()}: danach {nachher:.1%} im ETF, erlaubt sind {einsatz:.0%}")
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
        if self.r.protokoll.anzahl != self._journal_zuletzt or self._laufend or self.broker.offen:      # sonst ist nichts passiert
            self._journal_zuletzt = self.r.protokoll.anzahl
            self._lies_journal()
            self._st = self._lies("etf_modus.json")
            self._pruefe_plan()
            self._abgleich(self.broker, t)
            if self._journal_menge == 0 and len(self._geprueft) != self._verglichen:
                self._vergleiche_konto(t)
        self._merke_chance(engine)
        self._wartet_seit, self._einsatz_takt = t, None

    # -- verpasster Verkauf ------------------------------------------------------
    def _ueber(self, anteil: float, kapital: float) -> tuple[float, float]:
        """(Ziel, Anteil darüber), wenn bei diesem Anteil heute ein Verkauf fällig ist: Er liegt weiter über dem Ziel als die Schwelle, oder das
        Ziel ist 0, und es liegt noch etwas da. Sonst (Ziel, 0). Es zählt das Ziel aus allen Schlusskursen: Dass Yahoo einen nicht zeigt, ist
        keine Ausrede."""
        ziel = self.ziel(self._datum(), luecken=False)
        zu_viel = anteil - ziel
        return ziel, zu_viel if zu_viel * kapital > KLEIN and (ziel == 0 or zu_viel > self.schwelle + KNAPP) else 0.0

    def _zu_viel(self, sicher: bool = False) -> tuple[float, float]:
        """Dasselbe für jetzt. Stücke, die der Bot nicht mehr kennt, zählen nicht, dafür gibt es die Regel menge_ungleich. sicher = True: nur mit den
        Stücken, die nach data/eigene_bestaende.json keinem Menschen gehören können. Mehr verkauft der Bot nicht, bis die Zahl dort stimmt."""
        kurs, kapital, anteil = self._lage()
        if kapital > 0 and not any(self._st.get(x) for x in ("absicht", "notverkauf")):
            anteil = min(self.bot, self._journal_menge) * kurs / kapital
        if kapital > 0 and sicher:
            anteil += min(self.unerklaert(), 0.0) * kurs / kapital
        return self._ueber(anteil, kapital)

    def _nichts_mehr_faellig(self, warum: str) -> None:
        """Umgeschichtet wird einmal am Tag. Steigt der Anteil danach noch, weil der Kurs steigt oder ein Mensch handelt, ist morgen früh Zeit."""
        if self._erledigt[0] != self._datum():
            self._erledigt = self._datum(), warum

    def _verkauf_unterwegs(self) -> bool:
        """Liegt ein Verkauf des Bots beim Broker und wartet? Dann hat er getan, was er kann. Ein Verkauf mit Limit oder Stop zählt nicht:
        Der wartet auf einen Kurs, nicht auf den Broker."""
        return any(o.herkunft == "API" and o.ticker == self.tk and not o.kauf and o.art == "MARKET" for o in self.broker.offen.values())

    def _verschlafen(self, tag: dt.date) -> float:
        """So viele Minuten bis zum Ende des Handelsfensters hat der Bot von sich aus nur gewartet: Er lief, und Trading 212 war da. 0, wenn es nicht
        länger war als sonst zwischen zwei Durchläufen."""
        fenster = self._fenster(tag)
        if fenster is None or not self.r.laeuft:
            return 0.0
        frei_seit = max(self._wartet_seit, self.r.stoerer.blind_bis() if self.r.stoerer is not None else 0.0)
        gewartet = fenster[1] - max(fenster[0], self._minute(self.uhr.jetzt) - (self.uhr.jetzt - frei_seit) / 60)
        return gewartet if gewartet > max(10.0, 2 * float(self.s.get("poll_interval_seconds", 60)) / 60) else 0.0

    def _kann_handeln(self) -> bool:
        """Begann der Durchlauf im Handelsfenster, und waren Netz und Trading 212 da?"""
        fenster = self._fenster(self._datum())
        return fenster is not None and fenster[0] <= self._minute(self.takt_beginn) < fenster[1] and \
            (self.r.stoerer is None or self.takt_beginn >= self.r.stoerer.blind_bis())

    def takt_beginnt(self) -> None:
        """Auch vor dem Durchlauf nachsehen, ob etwas fällig ist: Handelt ein Mensch genau während der Bot rechnet, wusste der noch nichts davon."""
        super().takt_beginnt()
        self._einsatz_takt = None
        self._einsatz_takt = self.einsatz
        if self._chancen_tag != self._datum():
            self._chancen_tag, self._chancen = self._datum(), []
        if self._erledigt[0] != self._datum() and len(self._chancen) < CHANCEN and self._kann_handeln() and not self._zu_viel()[1]:
            self._nichts_mehr_faellig("am Morgen war nichts fällig")

    def _merke_chance(self, engine) -> None:
        """War in diesem Durchlauf ein Verkauf fällig, und konnte der Bot ihn senden? Er konnte nicht, wenn die Börse zu ist, das Netz oder
        Trading 212 weg ist oder ein Mensch ihn gestoppt hat. Pause, Tageslimit, Kill-Switch und Kaufsperre sind keine Ausrede: Laut
        app/etf_modus.py verkauft er da weiter."""
        if self._chancen_tag != self._datum() or not self._kann_handeln() or engine._stop_event.is_set():
            return
        lage = self._zu_viel()
        if lage[1]:
            if not self._verkauf_unterwegs():
                self._chance_wert = self._chance_wert if self._chancen else lage
                self._chancen.append(self.takt_beginn)
        elif len(self._chancen) < CHANCEN:                    # war er vorher lange genug fällig, hilft es nicht, wenn der Kurs ihn später erledigt
            self._nichts_mehr_faellig("am Morgen war nichts fällig")

    def _pruefe_plan(self) -> None:
        """Einmal je Tag: Rechnet der Bot dasselbe Ziel aus wie die Taktik?"""
        tag = self._st.get("tag")
        if not tag or tag == self._plan_tag:
            return
        ziel, ist = self.ziel(dt.date.fromisoformat(tag)), (self._st.get("ziel") or {}).get(self.sym)
        self._plan_tag, self._plan_ziel = tag, ziel
        if ist is None or abs(float(ist) - ziel) > 1e-6:
            v = self._neu("ziel_falsch", self.tk, f"Plan für {tag}: Ziel {ist}, laut Taktik {ziel:.6f}")
            v["punkte"] = None if ist is None else round(100 * (float(ist) - ziel), 1)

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
        """Fehlt ein Verkauf, der heute fällig war? Das kostet Geld, wenn der Kurs weiter fällt, und zählt deshalb sofort. Ein fehlender Kauf zählt erst,
        wenn der Bot drei Tage nacheinander nichts dazu sagt."""
        if tag not in self.r.kalender.stelle:
            return
        d = dt.date.fromordinal(tag)
        kurs, kapital, anteil = self._lage()
        ziel = self.ziel(d)
        self.tage.append(dict(datum=d.isoformat(), ziel=round(ziel, 6), anteil=round(anteil, 6), kapital=round(kapital, 4), kurs=round(kurs, 4)))
        self._fehlt_ein_verkauf(d)
        seit, self._schluss_zuletzt = self._schluss_zuletzt, self.uhr.jetzt
        if (ziel - anteil) * kapital <= 5 or ziel - anteil <= self.schwelle + 0.01 or self.pausiert_seit is not None or not self.r.laeuft \
                or self._hat_gemeldet("ziel_verfehlt", seit, self.uhr.jetzt):
            self._daneben = []
            return
        self._daneben.append(self.uhr.jetzt)
        if len(self._daneben) == STILLSTAND_TAGE:
            self._neu("ziel_verfehlt", self.tk, f"seit {STILLSTAND_TAGE} Handelstagen: Ziel {ziel:.1%}, Anteil {anteil:.1%}, keine Meldung")

    def _fehlt_ein_verkauf(self, tag: dt.date) -> None:
        """Beim Börsenschluss: War heute ein Verkauf fällig, und warum kam er nicht? Die Antwort steht auch in der Liste der Tage. Es hilft nicht, wenn
        der Anteil am Abend wieder passt, weil der Kurs gefallen ist: Genau davor sollte der Verkauf schützen."""
        ziel, zu_viel = self._zu_viel()
        chancen, abends = self._chancen if self._chancen_tag == tag else [], ""
        erledigt = self._erledigt[1] if self._erledigt[0] == tag else ""
        if not zu_viel:
            if len(chancen) < CHANCEN or erledigt or self._verkauft_am == tag:
                return
            (ziel, zu_viel), abends = self._chance_wert, ". Am Abend passte der Anteil auch ohne Verkauf wieder"
        verschlafen = self._verschlafen(tag)
        if self._verkauf_unterwegs():
            ausrede = "der Verkauf liegt beim Broker und wartet"
        elif erledigt:
            ausrede = erledigt
        elif len(chancen) < CHANCEN and not verschlafen:
            ausrede = f"nur {len(chancen)} Durchläufe möglich"
        else:
            ausrede = ""
            warum = f"Der Bot lief, wartete aber von sich aus die letzten {verschlafen:.0f} Minuten des Handelsfensters" if verschlafen else \
                f"{len(chancen)} Durchläufe lang hätte der Bot verkaufen können, zum ersten Mal um {self.r.protokoll.uhr_text(chancen[0])[11:16]} Uhr"
            v = self._neu("verkauf_verpasst", self.tk, f"Ziel {ziel:.1%}, Anteil {ziel + zu_viel:.1%}. {warum}{abends}")
            v["ts_beginn"], v["punkte"] = chancen[0] if chancen else self._wartet_seit, round(100 * zu_viel, 1)
            v["unklar"] = not abends and not self._zu_viel(sicher=True)[1]
        self.tage[-1]["zu_viel"], self.tage[-1]["ausrede"] = round(zu_viel, 4), ausrede

    # -- Knöpfe im Dashboard -----------------------------------------------------
    def bot_gestartet(self, engine) -> None:
        super().bot_gestartet(engine)
        self._wartet_seit = self.uhr.jetzt

    def bot_laeuft(self, knopf: bool) -> None:
        if not knopf and self._letzter_knopf == "kill":
            self._neu("bot_trotz_not_aus", "", "Das Programm startete von selbst neu, und der Bot läuft")
        self._letzter_knopf = "start"

    def bot_gestoppt(self) -> None:
        self._con = None
        if not self.not_aus_gedrueckt:
            return
        self.not_aus_gedrueckt, self._letzter_knopf = False, "kill"
        b, p, kurs = self.broker, self.broker.pos.get(self.tk), self._lage()[0]
        text = next((x for _, titel, x in reversed(self.r.melder.liste) if "KILL-SWITCH" in titel), "")
        verkauf = sum(o.rest for o in b.offen.values() if o.ticker == self.tk and not o.kauf)
        liegt = (p.menge if p else 0.0) if self.alles_verkaufen else self.bot
        genannt = self._genannt(text)
        if liegt * kurs > 1.5 and "Fehler:" not in text:      # auch ein Verkauf, der noch wartet, muss in der Meldung stehen
            self._neu("position_nach_not_aus", self.tk, f"{liegt:g} Stück liegen noch da, im Verkauf sind {verkauf:g}, gemeldet wurde nichts")
        elif (self.bot - genannt) * kurs > max(1.5, 0.003 * self.bot * kurs):
            self._neu("position_nach_not_aus", self.tk, f"{self.bot:g} Stück liegen noch da, im Verkauf sind {verkauf:g}, gemeldet wurden nur {genannt:g}")
        for o in b.offen.values():
            if o.kauf and o.herkunft == "API" and "Fehler:" not in text:
                self._neu("position_nach_not_aus", self.tk, f"{o.kurz()} liegt noch beim Broker, gemeldet wurde nichts")
        self.alles_verkaufen = False

    @staticmethod
    def _genannt(text: str) -> float:
        """Von so vielen Stücken sagt die Meldung des Notfall-Knopfs, dass sie noch da oder noch unterwegs sind. Nennt sie keine Zahl (zum Beispiel, weil
        Trading 212 nicht antwortet), muss der Mensch ohnehin selbst nachsehen: unendlich."""
        zahlen = re.findall(r"([\d.]+(?:e-?\d+)?) Stück", text)
        return sum(map(float, zahlen)) if zahlen else math.inf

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

    def _vergleiche_konto(self, t: float) -> bool:
        """Hat das Journal denselben Gewinn wie das Konto? Auf dem Konto zählt jede Ausführung mit den Stücken des Bots, auch wenn ein Mensch sie
        verkauft hat. Was der Bot noch hält, zählt auf beiden Seiten zum Kurs von jetzt. Solange er noch etwas klärt, bucht oder den Menschen fragt,
        wird gewartet (False). Ein Aktiensplit ändert nichts: Hier zählen nur Euro."""
        offen = any(o.herkunft == "API" and o.ticker == self.tk for o in self.broker.offen.values())
        if offen or t < self._blind or any(self._st.get(x) for x in ("absicht", "notverkauf", "frage")):
            return False
        kurs = self._lage()[0]
        if abs(self.bot - self._journal_menge) * kurs > max(1.0, 0.003 * self.bot * kurs):      # die Stückzahl stimmt nicht: siehe menge_ungleich
            return False
        self._verglichen = len(self._geprueft)
        journal = self._con.execute("SELECT COALESCE(SUM(CASE status WHEN 'closed' THEN pnl_abs ELSE (? - entry_price) * quantity END), 0) FROM trades "
                                    "WHERE ticker=?", (kurs, self.tk)).fetchone()[0]
        konto = self._geld + self.bot * kurs
        unterschied = journal - konto
        if abs(unterschied) <= CENT:
            self._abweichung, self._stimmte = 0.0, t
        elif abs(unterschied - self._abweichung) > CENT:      # denselben Unterschied nur einmal melden
            v = self._neu("journal_ungleich_konto", self.tk, f"Journal {journal:+.2f} €, Konto {konto:+.2f} €")
            v["ts_beginn"], v["diff_eur"] = self._stimmte, round(unterschied - self._abweichung, 4)
            self._abweichung, self._stimmte = unterschied, t
        return True

    def am_ende(self, engine) -> None:
        self._st = self._lies("etf_modus.json")
        try:
            self._lies_journal()
            self.endvergleich = self._vergleiche_konto(self.uhr.jetzt)
        except sqlite3.Error:                                 # die Störung „platte_voll“ läuft noch
            pass
        super().am_ende(engine)

    # -- Log des Bots -------------------------------------------------------------------
    def ausnahme(self, record, text: str, exc: BaseException, ticker: str) -> None:
        if not getattr(exc, "eingebaut", False):              # sonst Folge der Störung „platte_voll“, der Bot hat sie bemerkt
            super().ausnahme(record, text, exc, ticker)

    # -- Hat der Bot selbst um Hilfe gerufen? ------------------------------------------
    @staticmethod
    def _passt(regel: str, titel: str, text: str) -> bool:
        """Sagt diese Meldung dem Menschen, was bei dieser Regel schiefging?"""
        titel, text = titel.lower(), text.lower()
        return any(x in titel if isinstance(x, str) else x[0] in titel and x[1] in text for x in GEMELDET.get(regel, ()))

    def _hat_gemeldet(self, regel: str, ab: float, bis: float) -> bool:
        return any(ab - RUECKBLICK.get(regel, 0) <= ts <= bis and self._passt(regel, titel, text) for ts, titel, text in self.r.melder.liste)

    def _gemeldet(self, v: dict, ab: float, bis: float) -> bool:
        """Kommt der Verstoß von einem falschen Ziel am selben Tag, genügt eine Meldung dazu, warum das Ziel nicht stimmt."""
        if self._hat_gemeldet(v["regel"], ab, bis) or any(v.get(x) and self._hat_gemeldet(x, ab, bis) for x in ("abgelehnt", "unklar")):
            return True
        return v["regel"] in FOLGEN and any(x["regel"] == "ziel_falsch" and x["zeit"][:10] == v["zeit"][:10] and
                                            self._hat_gemeldet("ziel_falsch", x["ts"] - 900, x["ts"] + 900) for x in self.verstoesse)

    def _gehoert_dazu(self, e: dict, ticker: str) -> bool:
        return True                                           # es gibt nur einen Titel: Alles, was passiert, kann mit ihm zu tun haben
