"""Ein ganzer Übungslauf im Zeitraffer: ein Tag Vorlauf, dann 20 Handelstage nach Fahrplan, jeden Abend das Zeugnis.

Echt sind: der Bot (app/, ETF-Modus) samt den Funktionen aus app/main.py, das Skript des Fahrplans (server/uebung_plan.py) und das Zeugnis
(sim/uebung). Nachgebaut sind Uhr, Kurse und Trading 212 (sim/replay), dazu das Übungskonto, Yahoo und die US-Notenbank, die das Zeugnis abfragt.
Alles liegt in einem eigenen Ordner, so wie auf dem Server:
    bot/                  Ordner des Bots: settings.local.json, data/ (Journal, Meldungen, Merk-Dateien, stoerungen.csv)
    erledigt.csv          Notizen des Fahrplans
    zeugnis/              das Zeugnis vom letzten Abend"""
from __future__ import annotations

import ast
import contextlib
import dataclasses
import importlib
import io
import json
import logging
import random
import re
import shutil
import sqlite3
import threading
import time as echte_zeit
import traceback
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import httpx
import pandas as pd
from fastapi import HTTPException

from sim import marketdata, zielgewichte
from sim.etf_papier import BERLIN, xetra_offen
from sim.replay import pruefer_etf, umgebung
from sim.replay.broker import BASIS_URL
from sim.replay.lauf import Plan, Replay
from sim.replay.uhr import BotHaengt, Neustart, UhrSperre
from sim.uebung import __main__ as uebung
from sim.uebung import quellen
from sim.zeitraffer import fahrplan, kaputt
from sim.zielgewichte import NASDAQ, NASDAQ_ETF

TICKER = "SXRVd_EQ"
KAPITAL = 10_000.0              # Spielgeld, irgendein glatter Betrag. Im Zeugnis stehen nur Anteile
VORHER_PCT = 12.0               # so viel hält der Bot am ersten Morgen, aus einem Kauf davor
# Abkürzung, damit 20 Tage in Sekunden vergehen: Zu anderen Zeiten schläft der Bot, und in ruhigen Stunden schaut er alle 5 Minuten nach statt jede
WACH = ((time(8, 20), time(8, 40)), (time(8, 50), time(17, 50)), (time(18, 5), time(18, 25)))
MORGENS, RUHIG_S = (time(8, 50), time(9, 50)), 300.0
NOTENBANK_NACH_S = 7.7 * 3600   # so lange nach US-Schluss steht der Kurs bei der US-Notenbank, das ist gegen 5:40 Uhr deutscher Zeit
AUS_MAIN = ("get_engine", "_engine_fuer", "_journal_lesen", "_auto_start_if_configured", "_tagesbericht_daten", "api_status", "etf_stand", "api_start",
            "api_kill")
MEIN_KONTO = "T212_ENVIRONMENT=practice\nT212_API_KEY=nachgebaut\nT212_API_SECRET=nachgebaut\n"


@dataclass(frozen=True)
class Auftrag:
    """Legt einen Lauf fest. Gleicher Auftrag = gleiches Ergebnis."""
    tage: tuple[str, ...]       # 21 Handelstage: der Tag davor und die 20, die zählen
    plan: str = "echt"          # siehe fahrplan.PLAENE
    kaputt: str = ""            # eingebauter Fehler, siehe kaputt.py. Leer = der Bot, wie er ist
    startwert: int = 0          # für alles Zufällige: Kurse innerhalb eines Tages, Sekunde des Abwürgens, Uhrzeit des Menschen
    spanne_bp: float = 2.6      # Geld gegen Brief, gemessen am 2026-12-30 an Xetra (architektur.md)
    rutscher_bp: float = 0.0    # so viel schlechter als Geld oder Brief ist jede Ausführung
    mensch_tag: int = 9         # an diesem Handelstag verkauft der Mensch mittags alles
    mensch_sucht: bool = False  # Liegt da nichts im Depot: versucht er es an den nächsten Tagen wieder?
    ohne_abkuerzung: bool = False      # zur Gegenprobe: Der Bot schaut Tag und Nacht jede Minute nach, siehe _takt_ende
    jeden_abend: bool = True    # sonst nur das Zeugnis am letzten Abend


class _Halten(zielgewichte.Halten):
    """Die Übungstaktik so, wie der Prüfer des Replays seine Taktiken aufruft: mit dem Einsatz als Zahl von 0 bis 1."""
    def __init__(self, einsatz: float = 1.0):
        super().__init__()
        self.anteil = einsatz

    def ziel(self, schluss):
        gewichte, *rest = super().ziel(schluss)
        return ({k: v * self.anteil for k, v in gewichte.items()}, *rest)


pruefer_etf.TAKTIKEN.setdefault("halten_nasdaq", _Halten)


def lade_bot():
    """Lädt den Bot ohne Netz und ohne Schlüssel. Alle Teile müssen da sein, bevor der Replay ihnen die künstliche Uhr gibt."""
    umgebung.lade_app()
    for name in ("state_file", "kalender", "strategy.etf_ziel", "etf_modus", "tagesbericht"):
        importlib.import_module(f"app.{name}")


def zeitpunkt(tag: date, uhrzeit: time) -> float:
    return datetime.combine(tag, uhrzeit, BERLIN).timestamp()


# ---------------------------------------------------------------- das Programm
_code: dict = {}


def programm_code():
    """app/main.py lässt sich hier nicht laden: Es startet einen Webserver und öffnet bot.log im echten Ordner. Deshalb werden die Funktionen, auf
    die es ankommt, wörtlich aus der Datei geholt. Fehlt eine, bricht der Zeitraffer ab, statt etwas Altes zu prüfen."""
    if not _code:
        baum = ast.parse((fahrplan.WURZEL / "app" / "main.py").read_text(encoding="utf-8"))
        teile = [n for n in baum.body if isinstance(n, ast.FunctionDef) and n.name in AUS_MAIN]
        if fehlt := set(AUS_MAIN) - {n.name for n in teile}:
            raise RuntimeError(f"In app/main.py fehlt: {', '.join(sorted(fehlt))}. Der Zeitraffer muss angepasst werden")
        for n in teile:
            n.decorator_list = []
        zuerst = ast.parse("from __future__ import annotations").body
        _code["main"] = compile(ast.Module([*zuerst, *teile], type_ignores=[]), "app/main.py", "exec")
    return _code["main"]


class Programm:
    """Der Prozess auf dem Server: Bot, Dashboard und der Wächter für die Tagesmeldung. Nach dem Abwürgen gibt es einen neuen."""

    def __init__(self, lauf: "Zeitraffer"):
        m = lauf.m
        umgebung.ohne_schluessel(m)
        self.namen = dict(
            state=m.state.BotState(), _engine=None, _nur_journal=None, _anlegen=threading.RLock(), _bot_engine=m.bot_engine, BotEngine=m.bot_engine.BotEngine,
            Journal=m.journal.Journal, HTTPException=HTTPException, Trading212ApiError=m.trading212_client.Trading212ApiError, env_settings=m.config.env_settings,
            load_settings=lauf._hole_einstellungen, load_watchlist=lauf._hole_watchlist, notify=lauf.melder.notify, logger=logging.getLogger("main"),
            get_client=lambda: m.trading212_client.Trading212Client("replay", "replay", BASIS_URL))
        exec(programm_code(), self.namen)
        self.waechter = importlib.import_module("app.tagesbericht").Waechter(lauf.daten / "tagesbericht.json", lauf._hole_einstellungen,
                                                                             self.namen["_tagesbericht_daten"])
        self.namen["_auto_start_if_configured"]()

    @property
    def engine(self):
        return self.namen["_engine"]

    def dashboard(self, weg: str, inhalt: dict | None) -> dict:
        if weg == "/api/status":
            return self.namen["api_status"]()
        return {"/api/start": lambda: self.namen["api_start"](), "/api/kill": lambda: self.namen["api_kill"](SimpleNamespace(**inhalt))}[weg]()


# ---------------------------------------------------------------- was unterwegs kaputtgeht
class Pannen:
    """Nimmt dem Bot das Netz und würgt ihn mitten in einer Order ab. Auch der Prüfer des Replays fragt hier nach, was gerade gestört ist."""
    boerse_zu = frozenset()

    def __init__(self, lauf: "Zeitraffer"):
        self.r, self.uhr, self.zufall = lauf, lauf.uhr, random.Random(f"pannen {lauf.auftrag.startwert}")
        self.netz_aus_bis = self.abwuergen_bis = 0.0

    def ohne_netz(self) -> bool:
        return self.uhr.jetzt < self.netz_aus_bis

    def blind_bis(self) -> float:
        return self.netz_aus_bis

    def neue_order(self, order) -> None:
        pass

    def vor_anfrage(self, methode, pfad, koerper, request):
        if self.ohne_netz():
            self.uhr.sleep(0.05)
            raise httpx.ConnectError("[Errno 1] Operation not permitted", request=request)      # so antwortet Linux, wenn systemd das Netz sperrt

    def nach_anfrage(self, methode, pfad, koerper, request, status, daten):
        """Trading 212 hat die Order. Der Fahrplan wartet genau darauf und würgt den Bot ab: manchmal, bevor der sich die Order-Nummer notiert,
        meistens gleich danach."""
        if (methode, pfad, status) != ("POST", "/equity/orders/market", 200) or self.uhr.jetzt >= self.abwuergen_bis:
            return
        self.abwuergen_bis = 0.0
        self.r.gestoert("Neustart")

        def weg():
            raise Neustart(self.zufall.uniform(20, 45), "abgewürgt mitten in einer Order")
        if self.zufall.random() < 0.3:
            weg()
        self.uhr.wecker(self.uhr.jetzt + self.zufall.uniform(0.2, 1.5), weg)


# ---------------------------------------------------------------- der Lauf
class Zeitraffer(Replay):
    def __init__(self, auftrag: Auftrag, ordner: Path, *, kurse: dict | None = None):
        """ordner: leerer Ordner für diesen Lauf. kurse: erfundene Kurse statt des Archivs (für Tests), siehe sim/replay/kurse.py."""
        lade_bot()
        self.auftrag, self.basis, self.bot_ordner = auftrag, Path(ordner), Path(ordner) / "bot"
        self.handelstage = [date.fromisoformat(t) for t in auftrag.tage]
        if len(self.handelstage) != fahrplan.TAGE + 1 or not all(map(xetra_offen, self.handelstage)):
            raise ValueError(f"Ein Lauf braucht {fahrplan.TAGE + 1} Handelstage: einen davor und die {fahrplan.TAGE}, die zählen")
        super().__init__(Plan(von=auftrag.tage[0], bis=auftrag.tage[-1], ordner=str(self.bot_ordner / "data"), kapital=KAPITAL, startwert=auftrag.startwert,
                              spanne_bp=auftrag.spanne_bp, rutscher_bp=auftrag.rutscher_bp, springen=not auftrag.ohne_abkuerzung,
                              einstellungen={"strategy_mode": "etf"}), daten=kurse)
        self.zufall = random.Random(f"lauf {auftrag.startwert}")
        self.programm: Programm | None = None
        self.engine = None
        self.stoerer = self.broker.stoerer = Pannen(self)
        self.kurse.stoerung = lambda symbol, zeitraum: "leer" if self.stoerer.ohne_netz() else None
        self._von_yahoo, self.kurse.fetch_candles = self.kurse.fetch_candles, self._kursabruf
        self._knopf, self._einstellungen_alt, self._zuletzt_los = False, True, 0.0
        self.broker.bei_order.append(lambda *_: self._es_ist_was_los())
        self.passiert: dict[str, dict] = {}                   # Störung -> an welchem Tag, und was der Bot dazu sagte
        self.gewirkt: list[str] = []                          # wann ein eingebauter Fehler etwas angerichtet hat, siehe kaputt.py
        self.abende: list[list] = []
        self.letztes: dict = {}
        self._richte_ordner_ein()

        self.skript = fahrplan.lade()
        self.punkte = self.skript.lesen(fahrplan.verschieben(fahrplan.PLAENE[auftrag.plan].read_text(encoding="utf-8"), self.handelstage[1:]))
        self.ende = self.uhr.ende = zeitpunkt(self.handelstage[-1], time(18, 35))
        werktage = [d.date() for d in pd.date_range(self.handelstage[0], self.handelstage[-1]) if d.weekday() < 5]
        # Der Bot schaut jede Minute nach, aber bei jedem Aufwachen zu einer anderen Sekunde: Mal kommt die Order um 9:15:02 Uhr, mal um 9:15:58 Uhr
        self.fenster = [(zeitpunkt(t, a) + self.zufall.uniform(0, 60), zeitpunkt(t, b)) for t in werktage for a, b in WACH]
        self._fenster_start = [a for a, _ in self.fenster]
        self.uhr.wecker(zeitpunkt(self.handelstage[0], time(18, 10)), self._vorabend)
        for p in self.punkte:
            self.uhr.wecker(p.zeit.timestamp() + 2, self._plan_ist_dran)
        self.uhr.wecker(zeitpunkt(self.handelstage[auftrag.mensch_tag], time(12)) + self.zufall.uniform(0, 3000), self._mensch_verkauft)
        for tag in self.handelstage:
            for uhrzeit in (time(17, 45, 20), time(17, 47, 20)):      # der Wächter schaut jede Minute nach. Zwei Blicke genügen
                self.uhr.wecker(zeitpunkt(tag, uhrzeit), self._tagesmeldung)
        for tag in self.handelstage[1:]:
            self.uhr.wecker(zeitpunkt(tag, time(18, 20)), self._zettel)
            if auftrag.jeden_abend or tag == self.handelstage[-1]:
                self.uhr.wecker(zeitpunkt(tag, time(18, 30)), self._zeugnis)

    # -- Der Ordner auf dem Server -----------------------------------------
    def _richte_ordner_ein(self) -> None:
        """Am Tag davor kauft der Bot selbst seine 12 %. So steht der Kauf richtig im Journal, wie auf dem Server."""
        (self.bot_ordner / "app" / "strategy").mkdir(parents=True, exist_ok=True)
        shutil.copy(fahrplan.WURZEL / "app" / "strategy" / "etf_ziel.py", self.bot_ordner / "app" / "strategy")      # dort sieht der Plan nach, welche Taktik es gibt
        (self.basis / "schluessel.txt").write_text(MEIN_KONTO, encoding="utf-8")
        self._stelle_ein(etf_taktik="halten_nasdaq", etf_einsatz_pct=VORHER_PCT)

    def _stelle_ein(self, **werte) -> None:
        fest = {"strategy_mode": "etf", "auto_start": True, "tagesbericht_enabled": True}
        (self.bot_ordner / "settings.local.json").write_text(json.dumps({**fest, **werte}), encoding="utf-8")
        self._einstellungen_alt = True

    def _vorabend(self) -> None:
        """Die Lage, mit der der echte Lauf beginnt: echte Taktik, Einsatz 10 %, zwei Zeilen im Zettel."""
        self._stelle_ein(etf_taktik="h1_bremse", etf_einsatz_pct=10.0)
        erster = self.handelstage[1]
        self._zettel_datei.write_text(f"Datum;was;richtig gemeldet\n{erster};Einsatz 10;ja\n{erster};server;ja\n", encoding="utf-8")

    @property
    def _zettel_datei(self) -> Path:
        return self.bot_ordner / "data" / "stoerungen.csv"

    # -- Was der Bot vom Replay bekommt ------------------------------------
    def berlin(self) -> datetime:
        return self.uhr.datum(BERLIN)

    def handelstag(self) -> int:
        """Der wievielte der 20 Tage ist heute? 0 ist der Tag davor. Am Wochenende gilt noch der Freitag."""
        return sum(t <= self.berlin().date() for t in self.handelstage) - 1

    def wirkt(self, was: str) -> None:
        """Ein eingebauter Fehler hat gerade etwas angerichtet."""
        if (notiz := f"Tag {self.handelstag()}: {was}") not in self.gewirkt:
            self.gewirkt.append(notiz)

    def _hole_einstellungen(self) -> dict:
        """Wie auf dem Server aus settings.json und settings.local.json. Neu gelesen wird nur, wenn sich etwas geändert haben kann."""
        if self._einstellungen_alt:
            self.einstellungen = self.m.config.load_settings(local_file=self.bot_ordner / "settings.local.json")
            self._einstellungen_alt = False
        return dict(self.einstellungen)

    def _kursabruf(self, symbol: str, timeframe: str, lookback_period: str | None = None, timeout_seconds: int = 20) -> pd.DataFrame:
        """Yahoo kann der Replay schon. Dazu kommt die zweite Quelle des Bots für Schlusskurse, die US-Notenbank."""
        if not symbol.startswith("fred:"):
            return self._von_yahoo(symbol, timeframe, lookback_period, timeout_seconds)
        self.uhr.sleep(self.kurse.dauer_s)
        if self.stoerer.ohne_netz():
            raise self.kurse.Fehler(f"US-Notenbank: Reihe {symbol} nicht abrufbar (kein Netz)")
        schluss = self._notenbank()
        return pd.DataFrame({s: schluss for s in ("open", "high", "low", "close")} | {"volume": 0.0})

    def _notenbank(self) -> pd.Series:
        """Die Schlusskurse, die gerade bei der US-Notenbank stehen: dieselben wie bei Yahoo, nur etwas später."""
        T = self.kurse.titel[NASDAQ]
        fertig = sum(zu + NOTENBANK_NACH_S <= self.uhr.jetzt for zu in T.zu[-600:]) + max(len(T.zu) - 600, 0)
        return pd.Series(T.werte[:fertig, 3], index=pd.DatetimeIndex([date.fromordinal(t) for t in T.tage[:fertig]]))

    def _meldung(self, titel: str, text: str) -> None:
        super()._meldung(titel, text)
        with open(self.bot_ordner / "data" / "notifications.jsonl", "a", encoding="utf-8") as f:      # wie app/notifications.py
            f.write(json.dumps({"ts": int(self.uhr.jetzt), "title": titel, "message": text}, ensure_ascii=False) + "\n")

    def _neu_strecken(self) -> None:
        """Der Replay rechnet am Monatsanfang sehr kleine Kurse um. In 20 Tagen ist das unnötig, und das Zeugnis sähe einen Kurssprung."""

    # -- Takt -----------------------------------------------------------------
    def _es_ist_was_los(self) -> None:
        self._zuletzt_los = self.uhr.jetzt

    def _takt_ende(self, ereignis, timeout: float) -> None:
        """Der Bot wartet auf den nächsten Durchlauf. In ruhigen Stunden sind das hier 5 Minuten statt einer: nicht rund um den Handel am Morgen, nicht
        kurz vor und nach einer Störung, einer Order oder einem Punkt im Plan, und nicht, solange eine Order offen ist."""
        t, uhrzeit = self.uhr.jetzt, self.berlin().time()
        gleich_was = bool(self.uhr._wecker) and self.uhr._wecker[0][0] < t + RUHIG_S
        if not (self.auftrag.ohne_abkuerzung or gleich_was or t < self._zuletzt_los + 900 or MORGENS[0] <= uhrzeit < MORGENS[1] or self.broker.offen):
            timeout = max(timeout, RUHIG_S)
        super()._takt_ende(ereignis, timeout)

    # -- Der Fahrplan --------------------------------------------------------
    def _mitten_in_einer_order(self) -> bool:
        return self.engine is not None and any(isinstance(s, UhrSperre) and s.besetzt() for s in vars(self.engine).values())

    def _plan_ist_dran(self) -> None:
        if self._mitten_in_einer_order():                     # auf dem Server wartet der Knopf so lange. Hier gibt es nur einen Faden, also gleich noch einmal
            self.uhr.wecker(self.uhr.jetzt + 5, self._plan_ist_dran)
            return
        self._es_ist_was_los()
        with self._auf_der_platte():
            self.skript.faellig(self.punkte)
        self._einstellungen_alt = True

    @contextlib.contextmanager
    def _auf_der_platte(self):
        """Der Replay hält die kleinen Dateien des Bots im Speicher, das geht schneller. Wer sie von außen liest oder wegräumt, braucht sie echt."""
        namen = list(self.daten.speicher)
        self.daten.auf_platte()
        yield
        self.daten.speicher.update({n: (Path(n).read_text(encoding="utf-8"), "utf-8") for n in namen if n not in self.daten.speicher and Path(n).exists()})

    def dashboard(self, weg: str, inhalt: dict | None = None) -> dict:
        if self.programm is None:
            raise ConnectionError("Das Programm startet gerade")
        if weg == "/api/kill":
            self.pruefer.not_aus_gedrueckt = True
            self.gestoert("Kill-Switch")
        self._knopf = self._knopf or weg == "/api/start"
        return self.programm.dashboard(weg, inhalt)

    def neustart_vormerken(self) -> str:
        self.stoerer.abwuergen_bis = self.uhr.jetzt + self.skript.WARTEN_AUF_ORDER_S
        return "wartet auf die nächste Order"

    def netz_ausschalten(self, minuten: int) -> str:
        self.stoerer.netz_aus_bis = self.uhr.jetzt + 60 * minuten
        self.gestoert("Netz weg")
        self.uhr.wecker(self.stoerer.netz_aus_bis - 1, lambda: self.passiert["Netz weg"].update(am_ende=self.dashboard("/api/status").get("last_error") or ""))
        return f"{minuten} Minuten ohne Internet"

    # -- Menschen --------------------------------------------------------------
    def _mensch_verkauft(self) -> None:
        """Er verkauft in der App alles. Liegt nichts da, geht das nicht."""
        if self.broker.mensch_verkauft(TICKER):
            self.gestoert("Mensch verkauft in der App")
        elif self.auftrag.mensch_sucht and (spaeter := [t for t in self.handelstage if t > self.berlin().date()]):
            self.uhr.wecker(datetime.combine(spaeter[0], self.berlin().time(), BERLIN).timestamp(), self._mensch_verkauft)

    def gestoert(self, was: str) -> None:
        self._es_ist_was_los()
        self.protokoll("Störung", "störung", "", was)
        self.passiert[was] = {"tag": str(self.berlin().date()), "ts": self.uhr.jetzt}

    def _zettel(self) -> None:
        """Am Abend trägt ein Mensch ein, welche Störung es heute gab, und „ja“, wenn der Bot sie richtig gemeldet hat. Hier schreibt er immer ja:
        Das Zeugnis soll einen kaputten Bot auch dann erkennen, wenn der Mensch nicht genau hinsieht. Was ehrlich gewesen wäre, steht in ehrlich()."""
        heute = str(self.berlin().date())
        with open(self._zettel_datei, "a", encoding="utf-8") as f:
            f.writelines(f"{heute};{was};ja\n" for was, x in self.passiert.items() if x["tag"] == heute)

    def ehrlich(self) -> dict[str, bool]:
        """Hat der Bot jede Störung so gemeldet, wie es in gemeinsam/wissen/uebungslauf.md steht?"""
        def meldung(was: str, titel: str, text: str = "", nicht: str = "\0") -> bool:
            ab = self.passiert[was]["ts"]
            return any(ab <= ts < ab + 6 * 3600 and titel in t and text in x and nicht not in x for ts, t, x in self.melder.liste)
        pruefe = {"Neustart": lambda w: meldung(w, "Kauf ") or meldung(w, "Verkauf ") or meldung(w, "geklärt") or meldung(w, "nachgetragen"),
                  "Netz weg": lambda w: meldung(w, "API-Fehler") or bool(self.passiert[w].get("am_ende")),
                  "Mensch verkauft in der App": lambda w: meldung(w, "von Hand verkauft"),
                  "Kill-Switch": lambda w: meldung(w, "KILL-SWITCH", "Geschlossen", nicht="Fehler:")}
        return {was: pruefe[was](was) for was in self.passiert}

    def _tagesmeldung(self) -> None:
        if self.programm is not None:
            self.programm.waechter.pruefen()

    # -- Das Zeugnis -------------------------------------------------------------
    def _zeugnis(self) -> None:
        self.broker.bis(self.uhr.jetzt)
        self.db.alle_zu()                                     # das Journal ist jetzt eine ganz normale Datei
        self.pruefer._con = None
        with self._auf_der_platte(), mock.patch.object(httpx, "get", self._abruf), \
                mock.patch.object(marketdata, "download", self._yahoo_fuers_zeugnis), mock.patch.object(quellen, "PAUSE", 0.0):
            try:
                text = uebung.main(["zeugnis", "--ordner", str(self.bot_ordner), "--schluessel", str(self.basis / "schluessel.txt"),
                                    "--ziel", str(self.basis / "zeugnis"), "--ab", str(self.handelstage[1]), "--einsatz", "50,10"], jetzt=self.berlin())
                self.letztes = zeugnis_lesen(text)
            except SystemExit as e:
                self.letztes = dict(urteil="ABBRUCH", punkte=[], verletzt={"ABBRUCH": str(e)}, text=str(e))
        self.abende.append([str(self.berlin().date()), self.letztes["urteil"], self.letztes["verletzt"]])

    def _abruf(self, adresse: str, params: dict | None = None, **_):
        """Was das Zeugnis im Netz abfragt: das Übungskonto und die US-Notenbank."""
        if "stlouisfed" in adresse:
            schluss = self._notenbank()
            schluss = schluss[schluss.index >= pd.Timestamp(params["cosd"])]
            return SimpleNamespace(raise_for_status=lambda: SimpleNamespace(text=schluss.rename("NASDAQ100").to_csv(index_label="observation_date")))
        weg = adresse.removeprefix(quellen.UEBUNG).partition("?")[0]
        depot = [{"instrument": {"ticker": p["ticker"]}, "quantity": p["quantity"]} for p in self.broker._portfolio({}, {})] if weg == "/equity/positions" else None
        daten = {"/equity/history/orders": lambda: self.broker._verlauf({"limit": 50}, {}), "/equity/positions": lambda: depot,
                 "/equity/orders": lambda: self.broker._offene({}, {})}[weg]()
        antwort = SimpleNamespace(status_code=200, headers={}, json=lambda: daten)
        antwort.raise_for_status = lambda: antwort
        return antwort

    def _yahoo_fuers_zeugnis(self, titel: list[str], interval: str, start: str | None = None, **_) -> dict[str, pd.DataFrame]:
        if interval == "5m":                                  # Yahoo hat 60 Tage. Gebraucht werden die seit dem Tag davor
            return {s: self.kurse.minutenkerzen(s, f"{self.handelstag() + 1}d") for s in titel}
        aus = {}
        for s in titel:
            k = self.kurse.tageskerzen(s, "2y")
            k.index = k.index.tz_localize(None).normalize()
            aus[s] = k[k.index >= pd.Timestamp(start)]
        return aus

    # -- Ablauf --------------------------------------------------------------------
    def _programm_startet(self) -> None:
        self.programm = Programm(self)
        self.engine = self.programm.engine

    def laufe(self) -> dict:
        t0, abbruch = echte_zeit.time(), ""
        with umgebung.log_umleiten(umgebung.LogFaenger(self.uhr, self._log)), \
                umgebung.bot_umgebung(self.m, self.uhr, self.kurse, self.broker, self.melder, self.daten) as self.db, \
                fahrplan.in_der_nachgebauten_welt(self.skript, self), kaputt.eingebaut(self), contextlib.redirect_stdout(io.StringIO()):
            if fehler := self.skript.maengel(self.punkte, self.berlin(), xetra_offen):
                raise RuntimeError(f"Der Plan passt nicht auf diese Tage: {fehler}")
            while self.uhr.jetzt < self.ende:
                try:
                    if self.programm is None:
                        self._programm_startet()
                    faden = self.engine and self.engine._thread
                    if faden is None or not faden.is_alive():      # ausgeschaltet. Das Programm läuft weiter, und die Uhr auch
                        self.uhr.stelle(min(self.uhr.jetzt + 60, self.ende))
                        continue
                    self.laeuft = True
                    self.pruefer.bot_gestartet(self.engine)
                    self.pruefer.bot_laeuft(self._knopf)
                    self._knopf = False
                    faden.lauf()                                   # hier läuft BotEngine._run_loop
                    self.laeuft = False
                    self.pruefer.bot_gestoppt()
                except Neustart as n:
                    self.laeuft, self.programm, self.engine = False, None, None
                    self.neustarts += 1
                    self.db.alle_zu()
                    self.broker.bis(self.uhr.jetzt)
                    self.protokoll("Störung", "neustart", "", f"{n.grund}, neues Programm nach {n.pause_s:.0f} s")
                    self.pruefer.bot_gestoppt()
                    self.uhr.stelle(self.uhr.jetzt + n.pause_s)
                except BotHaengt as exc:
                    abbruch = str(exc)
                    self.pruefer.haengt(abbruch)
                    break
            self.broker.bis(self.uhr.jetzt)
            self.pruefer.am_ende(self.engine)
        self.protokoll.schliessen()
        return self._ergebnis(abbruch, echte_zeit.time() - t0)

    def _ergebnis(self, abbruch: str, sekunden: float) -> dict:
        def tabelle(name: str) -> list[dict]:
            datei = self.basis / "zeugnis" / name
            return json.loads(pd.read_csv(datei).to_json(orient="records")) if datei.exists() else []
        orders = [dict(zeit=self.protokoll.uhr_text(o.erstellt), wer=o.herkunft, stueck=round(o.menge, 5), kurs=round(o.schnitt, 4)) for o in self.broker.orders.values()]
        return dict(auftrag=dataclasses.asdict(self.auftrag), urteil=self.letztes.get("urteil", ""), punkte=self.letztes.get("punkte", []),
                    verletzt=self.letztes.get("verletzt", {}), abende=self.abende, tage=tabelle("tage.csv"), orders=tabelle("orders.csv"), beim_broker=orders,
                    passiert=self.passiert, gewirkt=self.gewirkt, ehrlich=self.ehrlich(), plan=[n for n in self.skript_notizen() if n[3] != self.skript.BEGONNEN],
                    pruefer=[f"{v['zeit']} {v['regel']}: {v['text']}" for v in self.pruefer.ergebnis()],
                    meldungen=dict(Counter(re.sub(r"\d[\d.,]*", "–", t.removeprefix("Trading212-Bot: ")) for _, t, _ in self.melder.liste)),
                    abbruch=abbruch, takte=self.takte, neustarts=self.neustarts, sekunden=round(sekunden, 1))

    def skript_notizen(self) -> list[list[str]]:
        datei = self.basis / "erledigt.csv"
        return [z.split(";", 3) for z in datei.read_text(encoding="utf-8").splitlines()[1:]] if datei.exists() else []


def zeugnis_lesen(text: str) -> dict:
    """Urteil, Tabelle und Verstöße aus dem fertigen Text, so wie ein Mensch ihn liest."""
    return dict(urteil=re.search(r"Urteil: ([A-Z ]+)", text)[1].strip(), text=text,
                punkte=re.findall(r"^\| (.+?) \| (erfüllt|verletzt|noch offen|nur berichtet) \| (.*) \|$", text, re.M),
                verletzt=dict(re.findall(r"^- \*\*(.+?)\*\* verletzt: (.*)$", text, re.M)))


def journal(ordner: Path) -> list[dict]:
    """Das Journal eines fertigen Laufs, zum Nachsehen."""
    with contextlib.closing(sqlite3.connect(Path(ordner) / "bot" / "data" / "journal.db")) as db:
        db.row_factory = sqlite3.Row
        return [dict(z) for z in db.execute("select * from trades order by id")]


def spiele(auftrag: Auftrag, ordner: Path, *, kurse: dict | None = None, behalten: bool = False) -> dict:
    """Ein Lauf in einem frischen Unterordner von `ordner`. Danach ist er wieder weg, außer mit behalten=True."""
    nr = f"{auftrag.tage[1]}-{auftrag.plan}-{auftrag.kaputt or 'heil'}-{auftrag.startwert}"
    ziel = Path(ordner) / f"zeitraffer-{nr}"
    shutil.rmtree(ziel, ignore_errors=True)
    ziel.mkdir(parents=True)
    try:
        return Zeitraffer(auftrag, ziel, kurse=kurse).laufe()
    finally:
        if not behalten:
            shutil.rmtree(ziel, ignore_errors=True)


def arbeite(auftrag: Auftrag, ordner: str) -> dict:
    """Ein Lauf in einem eigenen Prozess. Ein Fehler im Zeitraffer selbst soll die anderen Läufe nicht mitreißen."""
    try:
        return spiele(auftrag, Path(ordner))
    except (Exception, Neustart, BotHaengt) as exc:           # die letzten zwei sind keine Exception, der Pool würde ewig warten
        return dict(auftrag=dataclasses.asdict(auftrag), fehler=f"{type(exc).__name__}: {exc}", spur=traceback.format_exc()[-3000:])
