"""Ein Replay-Lauf: der echte Bot läuft von Tag A bis Tag B über alte Kurse.

Getrieben wird die echte Schleife `BotEngine._run_loop`. Ihr Warten (`_stop_event.wait`) stellt die künstliche
Uhr vor. Zwischen den Durchläufen schaut der Prüfer nach. Außerhalb der Handelszeit springt die Uhr:
nötig sind nur ein kurzes Fenster nach Mitternacht (dann lädt der Bot die neuen Tageskerzen) und die Sitzung.

Zwei Betriebsarten, so wie der Bot sie kennt (Einstellung strategy_mode):
  swing  US-Titel der Watchlist, New Yorker Handelszeiten
  etf    ein ETF an Xetra nach einem Zielanteil (app/etf_modus.py), wach ist der Bot montags bis freitags 8:50 bis 17:45 Uhr
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import inspect
import json
import logging
import multiprocessing as mp
import os
import re
import sqlite3
import subprocess
import time as echte_zeit
import zlib
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

from sim.replay import umgebung
from sim.replay.broker import BASIS_URL, ETF, Broker
from sim.replay.kurse import NY, Kurse
from sim.replay.uhr import BotHaengt, Neustart, Uhr
from sim.zielgewichte import NASDAQ, NASDAQ_ETF

BERLIN = ZoneInfo("Europe/Berlin")
PROZESSE = max(1, min(10, (os.cpu_count() or 1) // 3))      # Standard: ein Drittel der Kerne, dort läuft vielleicht der Live-Bot
_TICKER = re.compile(r"\b[A-Z0-9]+(?:_[A-Z]{2})?[a-z]?_EQ\b")


@dataclass
class Plan:
    """Alles, was einen Lauf festlegt. Gleicher Plan = gleiches Ergebnis."""
    von: str
    bis: str
    ordner: str                                   # hierhin schreibt der Lauf (Journal, Log, Zustandsdateien)
    app: Optional[str] = None                     # Ordner mit dem Bot-Code, Standard: dieses Repo
    db: Optional[str] = None
    name: str = "lauf"
    kapital: float = 1000.0
    startwert: int = 0                            # Startwert für erzeugte Tagesverläufe
    zone: str = "Europe/Berlin"                   # Zeitzone des Rechners, auf dem der Bot läuft
    vorsichtig: bool = False                      # nach dem Kauf kommt zuerst das Tagestief
    fein: bool = True                             # echte 5m- und 1h-Kerzen benutzen, wo es sie gibt
    springen: bool = True
    nacht_min: float = 12.0
    bruchteile: bool = False                      # minTradeQuantity nennen (fehlt in der echten API), siehe broker.py
    spanne_bp: float = 4.0
    rutscher_bp: float = 5.0                      # je Ausführung, siehe broker.py
    twelvedata: bool = False
    kill_freigabe_tage: Optional[int] = None      # Mensch gibt den Kill-Switch nach n Tagen frei (None: nie)
    kill_freigabe_art: str = "datei"              # 'datei' löschen oder 'halted' auf false setzen
    einstellungen: dict = field(default_factory=dict)    # Abweichungen von settings.json
    stoerung: Optional[dict] = None               # siehe stoerungen.py
    nachlauf_tage: Optional[int] = None           # Lauf endet so viele Handelstage nach dem ersten Kauf
    zukunft_anders_ab: Optional[float] = None     # Zukunftsblick-Test: ab hier (Unix-Zeit) laufen alle Kurse anders
    protokoll: bool = True                        # vollständiges Log schreiben
    gedaechtnis: bool = True

    @property
    def etf(self) -> bool:
        """ETF-Modus? Steht er schon in settings.json des Bots, trägt ihn die Befehlszeile trotzdem hier ein (__main__.grundplan)."""
        return self.einstellungen.get("strategy_mode") == "etf"

    def annahmen(self) -> str:
        """Womit gerechnet wurde, für den Kopf jedes Berichts."""
        z = [f"Spanne {self.spanne_bp:g} bp, Rutscher {self.rutscher_bp:g} bp je Ausführung"]
        for an, text in ((self.vorsichtig, "nach jedem Kauf zuerst das Tagestief"), (not self.fein, "nur Tageskerzen"),
                         (self.etf, "ETF in Euro ohne Währungsgebühr, Yahoo-Kurs 15 Minuten alt"),
                         (self.bruchteile, "minTradeQuantity vorhanden (der Bot kauft Bruchteile)"),
                         (not self.bruchteile and not self.etf, "minTradeQuantity fehlt wie in der echten API"),
                         (self.kill_freigabe_tage is not None, f"Freigabe des Kill-Switch nach {self.kill_freigabe_tage} Tagen"),
                         (not self.springen, "auch nachts wach")):
            if an:
                z.append(text)
        return ", ".join(z)


def zeitfenster(von: dt.date, bis: dt.date, maerkte, nacht_min: float) -> list[tuple[float, float]]:
    """Zeiten, in denen der Bot wach sein muss (Unix-Sekunden), Montag bis Freitag. Auch an Feiertagen:
    Der Bot kennt keine Feiertage und soll auch dort geprüft werden."""
    out = []
    tag = von
    while tag <= bis:
        if tag.weekday() < 5:
            nacht = dt.datetime(tag.year, tag.month, tag.day, tzinfo=BERLIN).timestamp()
            out.append((nacht, nacht + nacht_min * 60))
            if "US" in maerkte:
                a = dt.datetime(tag.year, tag.month, tag.day, 9, 20, tzinfo=NY).timestamp()
                b = dt.datetime(tag.year, tag.month, tag.day, 16, 30, tzinfo=NY).timestamp()
                out.append((a, b))
        tag += dt.timedelta(days=1)
    return sorted(out)


def zeitfenster_etf(von: dt.date, bis: dt.date, luecken: set[str]) -> list[tuple[float, float]]:
    """ETF-Modus: montags bis freitags 8:50 bis 17:45 Uhr, auch an Feiertagen. Nachts tut der Bot in diesem Modus nichts.
    An Tagen ohne Kurse im Archiv (luecken) schläft er, denn so eine Störung gab es damals nicht."""
    tage = [von + dt.timedelta(days=i) for i in range((bis - von).days + 1)]
    return [(dt.datetime(t.year, t.month, t.day, 8, 50, tzinfo=BERLIN).timestamp(),
             dt.datetime(t.year, t.month, t.day, 17, 45, tzinfo=BERLIN).timestamp())
            for t in tage if t.weekday() < 5 and t.isoformat() not in luecken]


class Replay:
    def __init__(self, plan: Plan, *, daten: Optional[dict] = None, watchlist: Optional[list] = None,
                 einstellungen: Optional[dict] = None):
        """daten: fertige Kurs-Tabellen statt Archiv (Tests), siehe Kurse(tage=…)."""
        self.plan = plan
        self.m = umgebung.lade_app(plan.app)
        self.ordner = Path(plan.ordner).resolve()
        self.ordner.mkdir(parents=True, exist_ok=True)
        self.daten = umgebung.speicher_pfad(self.ordner)      # Zustandsdateien des Bots
        self.db: Optional[umgebung.SqliteErsatz] = None        # Journal-Datenbank, solange der Lauf läuft
        von, bis = dt.date.fromisoformat(plan.von), dt.date.fromisoformat(plan.bis)
        start = dt.datetime(von.year, von.month, von.day, tzinfo=BERLIN).timestamp()
        ende_tag = bis + dt.timedelta(days=1)
        self.ende = dt.datetime(ende_tag.year, ende_tag.month, ende_tag.day, tzinfo=BERLIN).timestamp() - 60
        self.uhr = Uhr(start, self.ende, plan.zone)
        # Gemeinsame Einstellungen des geprüften Bot-Stands. settings.local.json (dieser Rechner) zählt nicht.
        self.einstellungen = dict(einstellungen if einstellungen is not None else self.m.config.load_shared_settings())
        fremd = sorted(set(plan.einstellungen) - set(self.einstellungen))
        if fremd:
            raise ValueError(f"Diese Einstellung kennt der Bot nicht: {', '.join(fremd)}")
        self.einstellungen.update(plan.einstellungen)
        modus, maerkte = self.einstellungen.get("strategy_mode"), list(self.einstellungen.get("swing_allowed_markets") or [])
        self.etf = modus == "etf"
        if self.etf and self.m.etf_modus is None:
            raise ValueError("Dieser Bot-Stand kennt den ETF-Modus nicht (app/etf_modus.py fehlt). Mit --app den Ordner eines "
                             "neueren Stands angeben")
        if not self.etf and (modus != "swing" or maerkte != ["US"]):
            raise ValueError(f"Der Replay kann den ETF-Modus und den Swing-Modus mit US-Titeln, eingestellt ist {modus} mit {maerkte}")
        self.watchlist = watchlist if watchlist is not None else \
            json.loads((self.m.ordner / "watchlist.json").read_text(encoding="utf-8"))
        us = [e["yf_symbol"] for e in self.watchlist if e.get("market", "US") == "US"]
        mehr = dict(startwert=plan.startwert, vorsichtig=plan.vorsichtig)
        if self.etf:
            mehr["index"] = NASDAQ                 # er bestimmt die US-Handelstage, aus ihm rechnet der Bot das Ziel
        if daten is not None:
            self.kurse = Kurse(self.uhr, **daten, lauf_ab=von, **mehr)
        elif self.etf:                             # zwei Jahre Vorlauf, so viel holt der Bot auch von Yahoo
            self.kurse = Kurse.aus_archiv(self.uhr, [NASDAQ_ETF], von, bis, plan.db, vorlauf_tage=760, fein=plan.fein, **mehr)
        else:
            self.kurse = Kurse.aus_archiv(self.uhr, us, von, bis, plan.db, fein=plan.fein, **mehr)
        self.kalender = self.kurse.xetra if self.etf else self.kurse.kalender      # Börse, an der gehandelt wird
        self.broker = Broker(self.uhr, self.kurse, ([ETF] if self.etf else [])
                             + [e for e in self.watchlist if e.get("market", "US") == "US"]
                             + [e for e in self.watchlist if e.get("market", "US") != "US"], kapital=plan.kapital,
                             spanne_bp=plan.spanne_bp, rutscher_bp=plan.rutscher_bp, bruchteile=plan.bruchteile)
        self.protokoll = umgebung.Protokoll(self.uhr, self.ordner / "ablauf.log" if plan.protokoll else None)
        self.broker.protokoll = self.protokoll
        self.melder = umgebung.Meldungen(self.uhr, self._meldung)
        self.luecken: list[str] = self._luecken(von, bis) if self.etf else []
        self.fenster = zeitfenster_etf(von, bis, set(self.luecken)) if self.etf else zeitfenster(von, bis, maerkte, plan.nacht_min)
        self._fenster_start = [a for a, _ in self.fenster]
        self.uhr.takt_ende = self._takt_ende
        self.engine = None
        self.laeuft = False                        # läuft der Bot gerade (oder ist er aus)?
        self.takte = 0
        self.neustarts = 0
        self.konto: list[tuple[str, float]] = []
        self._wl_tag, self._wl = None, []
        self._kill_seit: Optional[float] = None
        self._mensch_tag = None
        self.log_fehler: list[dict] = []
        if self.etf:
            from sim.replay.pruefer_etf import PrueferEtf as Pruefer
            from sim.replay.stoerungen_etf import StoererEtf as Stoerer
        else:
            from sim.replay.pruefer import Pruefer
            from sim.replay.stoerungen import Stoerer
        self.pruefer = Pruefer(self)
        self.stoerer = Stoerer(self, plan.stoerung) if plan.stoerung else None
        if plan.zukunft_anders_ab is not None:
            for sym in self.kurse.titel:
                self.kurse.schock(sym, plan.zukunft_anders_ab, 0.6 + zlib.crc32(sym.encode()) % 800 / 1000)
        if plan.nachlauf_tage is not None:
            self.broker.bei_fill.append(self._erster_kauf)
        tag = von
        while tag <= bis:                          # Monatsanfang, kurz vor Mitternacht: Börse zu, Bot schläft
            if tag.day == 1 and tag > von:
                self.uhr.wecker(dt.datetime(tag.year, tag.month, tag.day, tzinfo=BERLIN).timestamp() - 30, self._neu_strecken)
            tag += dt.timedelta(days=1)
        for t in self.kalender.tage:               # Kontostand zu jedem Börsenschluss
            zu = self.kalender.zu[t]
            if start <= zu <= self.ende:
                self.uhr.wecker(zu + 1, lambda tag=t: self._tagesschluss(tag))

    def _luecken(self, von: dt.date, bis: dt.date) -> list[str]:
        """Tage, an denen Xetra nach dem Kalender von heute offen war, das Archiv aber keine Tageskerze des ETF hat. Das sind
        fehlende Daten und Feiertage, die Xetra vor 2022 noch hatte. Die Rechnung in sim/zielgewichte.py handelt dort auch nicht."""
        from sim.etf_papier import xetra_offen
        tage = (von + dt.timedelta(days=i) for i in range((bis - von).days + 1))
        return [t.isoformat() for t in tage if xetra_offen(t) and t.toordinal() not in self.kalender.stelle]

    # -- Was der Bot vom Replay bekommt -----------------------------------
    def _hole_einstellungen(self) -> dict:
        return self.einstellungen

    def _hole_watchlist(self) -> list:
        """Titel, die es zu diesem Zeitpunkt noch nicht an der Börse gab, fehlen. Im ETF-Modus handelt der Bot keinen davon."""
        if self.etf:
            return self.watchlist
        tag = int(self.uhr.jetzt // 86_400)
        if tag != self._wl_tag:
            self._wl_tag = tag
            self._wl = [e for e in self.watchlist
                        if e.get("market", "US") != "US" or self.kurse.bekannt(e["yf_symbol"], self.uhr.jetzt)]
        return self._wl

    def _baue_bot(self):
        umgebung.ohne_schluessel(self.m)
        client = self.m.trading212_client.Trading212Client("replay", "replay", BASIS_URL)
        return self.m.bot_engine.BotEngine(client=client, state=self.m.state.BotState(), dry_run=False,
                                           settings_getter=self._hole_einstellungen, watchlist_getter=self._hole_watchlist)

    def _meldung(self, titel: str, text: str) -> None:
        t = _TICKER.search(f"{titel} {text}")
        self.protokoll("Meldung", "meldung", t.group(0) if t else "", f"{titel}: {text}")
        if "NOT-AUS" in titel:
            self.pruefer.kill_datum.append(self.uhr.datum().date().isoformat())

    def _log(self, record: logging.LogRecord, text: str) -> None:
        if record.name in ("notifications",):
            return
        t = _TICKER.search(text)
        ticker = t.group(0) if t else ""
        fehler = ""
        if record.exc_info and record.exc_info[1] is not None:
            exc = record.exc_info[1]
            fehler = f" [{type(exc).__name__}: {exc}]"
            self.pruefer.ausnahme(record, text, exc, ticker)
        self.protokoll("Bot" if record.levelno < logging.WARNING else "Bot!", record.levelname.lower(), ticker, text + fehler)

    # -- Takt ---------------------------------------------------------------
    def _takt_ende(self, ereignis, timeout: float) -> None:
        """Ende eines Bot-Durchlaufs: prüfen, dann die Uhr bis zum nächsten Durchlauf stellen."""
        self.takte += 1
        self.broker.bis(self.uhr.jetzt)
        self.pruefer.nach_takt(self.engine)
        self._mensch_gibt_frei()
        ziel = self.uhr.jetzt + timeout
        if self.plan.springen:
            i = bisect_right(self._fenster_start, ziel) - 1
            if i < 0 or ziel >= self.fenster[i][1]:
                ziel = self._fenster_start[i + 1] if i + 1 < len(self.fenster) else self.ende
        self.uhr.stelle(min(ziel, self.ende))
        self.pruefer.takt_beginnt()
        if self.uhr.jetzt >= self.ende:
            ereignis.set()

    def _neu_strecken(self) -> None:
        belegt = {p.sym for p in self.broker.pos.values()} | {o.sym for o in self.broker.offen.values()}
        for sym in self.kurse.titel:
            if sym not in belegt:
                self.kurse.neu_strecken(sym)

    def _erster_kauf(self, order, fill) -> None:
        """Kurze Läufe: nach dem ersten Kauf nur noch einige Handelstage weiterrechnen."""
        self.broker.bei_fill.remove(self._erster_kauf)
        K = self.kalender
        i = bisect_right(K._auf, fill.ts) - 1 + self.plan.nachlauf_tage
        if i < len(K.tage):
            self.ende = self.uhr.ende = min(self.ende, K._zu[i] + 1800.0)

    def _tagesschluss(self, tag: int) -> None:
        self.broker.bis(self.uhr.jetzt)
        self.konto.append((dt.date.fromordinal(tag).isoformat(), round(self.broker.eigenkapital(mitte=self.etf), 4)))
        self.pruefer.tagesschluss(tag)

    def _mensch_gibt_frei(self) -> None:
        """Optional: ein Mensch gibt den Kill-Switch nach n Tagen wieder frei, so wie es im Bot-Code steht."""
        if self.plan.kill_freigabe_tage is None:
            return
        tag = int(self.uhr.jetzt // 86_400)
        if tag == self._mensch_tag:
            return
        self._mensch_tag = tag
        pfad = self.daten / "equity_guard.json"
        try:
            st = json.loads(pfad.read_text())
        except (OSError, ValueError):
            return
        if not st.get("halted"):
            self._kill_seit = None
            return
        if self._kill_seit is None:
            self._kill_seit = self.uhr.jetzt
        if self.uhr.jetzt - self._kill_seit < self.plan.kill_freigabe_tage * 86_400:
            return
        self._kill_seit = None
        self.gib_kill_frei(self.plan.kill_freigabe_art)

    def gib_kill_frei(self, art: str) -> None:
        """Freigabe durch einen Menschen: Er löscht die Datei, wie es die Meldung des Bots verlangt, oder er setzt nur "halted" auf false."""
        pfad = self.daten / "equity_guard.json"
        if not pfad.exists():
            return
        if art == "halted":
            st = json.loads(pfad.read_text())
            st["halted"] = False
            pfad.write_text(json.dumps(st))
            self.protokoll("Mensch", "freigabe", "", "gibt den Kill-Switch frei: halted auf false gesetzt")
        else:
            pfad.rename(pfad.with_name(f"equity_guard.freigegeben-{int(self.uhr.jetzt)}.json"))
            self.protokoll("Mensch", "freigabe", "", "gibt den Kill-Switch frei: equity_guard.json gelöscht")
        self.pruefer.kill_freigegeben(geloescht=art != "halted")

    # -- Lauf ---------------------------------------------------------------
    def _starte(self, knopf: bool) -> bool:
        """Startet den Bot so wie app/main.py. knopf: Ein Mensch drückt im Dashboard auf Start, das hebt auch eine Pause auf. Sonst ist das
        Programm von selbst da (erster Start oder nach einem Absturz), und main.py ruft start(auto=True) auf: Dann gilt weiter, was zuletzt
        gedrückt war. Ältere Bot-Stände kennen `auto` nicht. Zurück: läuft er? Nach dem Notfall-Knopf bleibt er beim Programmstart aus."""
        von_selbst = not knopf and "auto" in inspect.signature(self.engine.start).parameters
        self.engine.start(**({"auto": True} if von_selbst else {}))
        return self.engine._thread is not None

    def laufe(self) -> dict:
        t0 = echte_zeit.time()
        abbruch = None
        faenger = umgebung.LogFaenger(self.uhr, self._log)
        with umgebung.log_umleiten(faenger), \
                umgebung.bot_umgebung(self.m, self.uhr, self.kurse, self.broker, self.melder, self.daten,
                                      self.plan.twelvedata, self.plan.gedaechtnis) as db:
            self.db = db
            knopf = False                                    # drückt gleich ein Mensch auf Start?
            while self.uhr.jetzt < self.ende:
                try:
                    self.engine = self._baue_bot()
                    self.pruefer.bot_gestartet(self.engine)
                    if self._starte(knopf):                  # der echte Start
                        self.laeuft = True
                        self.pruefer.bot_laeuft(knopf)
                        self.engine._thread.lauf()           # hier läuft BotEngine._run_loop
                        self.laeuft = False
                        if self.uhr.jetzt >= self.ende:
                            break
                        # Der Bot wurde gestoppt (Notfall-Knopf): ein Mensch startet ihn später wieder
                        self.broker.bis(self.uhr.jetzt)      # was inzwischen ausgeführt ist, zählt schon
                        self.pruefer.bot_gestoppt()
                    db.alle_zu()
                    pause = self.stoerer.pause_nach_stopp() if self.stoerer else 3600.0
                    knopf = not (self.stoerer and self.stoerer.neustart_nach_stopp())
                    if knopf:
                        self.protokoll("Mensch", "start", "", "startet den gestoppten Bot wieder")
                    self.uhr.stelle(min(self.uhr.jetzt + pause, self.ende))
                except Neustart as n:
                    self.laeuft = knopf = False
                    self.neustarts += 1
                    db.alle_zu()
                    self.broker.bis(self.uhr.jetzt)
                    self.protokoll("Störung", "neustart", "", f"Bot-Prozess weg ({n.grund}), wieder da nach {dauer_text(n.pause_s)}")
                    self.pruefer.bot_gestoppt()
                    self.uhr.stelle(min(self.uhr.jetzt + n.pause_s, self.ende))
                except BotHaengt as exc:
                    self.laeuft = False
                    abbruch = str(exc)
                    self.pruefer.haengt(abbruch)
                    break
            self.broker.bis(self.uhr.jetzt)
            self.pruefer.am_ende(self.engine)
        self.protokoll.schliessen()
        from sim.replay import bericht
        erg = bericht.auswerten(self)
        erg.update(abbruch=abbruch, takte=self.takte, neustarts=self.neustarts, sekunden=round(echte_zeit.time() - t0, 1),
                   anfragen=self.broker.anfragen, kursabrufe=self.kurse.abrufe)
        return erg

    def journal_zeilen(self) -> list[dict]:
        pfad = self.ordner / "journal.db"
        if not pfad.exists():
            return []
        con = sqlite3.connect(pfad)
        try:
            con.row_factory = sqlite3.Row
            return [dict(r) for r in con.execute("SELECT * FROM trades ORDER BY id")]
        finally:
            con.close()

    def fingerabdruck(self) -> str:
        """Kurzer Code über alle Orders und Ausführungen. Zwei gleiche Läufe haben denselben."""
        daten = [(o.id, o.ticker, o.art, o.menge, o.limit, o.stop, round(o.erstellt, 3), o.status,
                  [(round(f.ts, 3), f.menge, round(f.preis, 6), round(f.eur, 6)) for f in o.fills])
                 for o in self.broker.orders.values()]
        return hashlib.sha256(json.dumps(daten).encode()).hexdigest()[:16]


def dauer_text(s: float) -> str:
    return f"{s:.0f} s" if s < 120 else f"{s / 60:.0f} min" if s < 7200 else f"{s / 3600:.1f} h"


# ---------------------------------------------------------------------------
# Mehrere Läufe parallel
# ---------------------------------------------------------------------------
def _arbeite(plan: Plan) -> dict:
    """Läuft in einem eigenen Prozess. Ein Fehler im Replay selbst soll die anderen Läufe nicht mitreißen."""
    try:
        return Replay(plan).laufe()
    except (Exception, Neustart, BotHaengt) as exc:      # die letzten zwei sind keine Exception, parallel() würde ewig warten
        import traceback
        return {"name": plan.name, "fehler": f"{type(exc).__name__}: {exc}", "spur": traceback.format_exc()[-3000:]}


def niedrige_prioritaet() -> None:
    """Der Replay rechnet nur mit, was andere Programme übrig lassen. Seine Unterprozesse erben das."""
    if os.name != "nt":
        os.nice(5)
        return
    import ctypes
    k = ctypes.WinDLL("kernel32")
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), subprocess.BELOW_NORMAL_PRIORITY_CLASS)


def parallel(plaene: list[Plan], prozesse: int = PROZESSE, melden=None) -> list[dict]:
    """Rechnet die Pläne in höchstens `prozesse` Prozessen. Ergebnis in der Reihenfolge der Pläne."""
    n = max(1, min(prozesse, len(plaene)))
    ergebnisse: list[Optional[dict]] = [None] * len(plaene)
    os.environ["PYTHONHASHSEED"] = "0"
    if n == 1:
        for i, p in enumerate(plaene):
            ergebnisse[i] = _arbeite(p)
            if melden:
                melden(i, ergebnisse[i])
        return ergebnisse
    with mp.get_context("spawn").Pool(n) as pool:
        offen = {i: pool.apply_async(_arbeite, (p,)) for i, p in enumerate(plaene)}
        while offen:
            for i in [i for i, r in offen.items() if r.ready()]:
                ergebnisse[i] = offen.pop(i).get()
                if melden:
                    melden(i, ergebnisse[i])
            echte_zeit.sleep(0.2)
    return ergebnisse


def jahre(von: str, bis: str) -> list[tuple[str, str]]:
    a, b = dt.date.fromisoformat(von), dt.date.fromisoformat(bis)
    out = []
    while a <= b:
        e = min(dt.date(a.year, 12, 31), b)
        out.append((a.isoformat(), e.isoformat()))
        a = e + dt.timedelta(days=1)
    return out


def plan_kopie(plan: Plan, **neu) -> Plan:
    return dataclasses.replace(plan, **neu)
