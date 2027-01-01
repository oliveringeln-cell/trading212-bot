"""
Bot-Engine: Hintergrund-Thread, der die Watchlist zyklisch abklappert,
Signale generiert, Risiko prüft, Orders platziert und alles im Journal protokolliert.

Zustands-Maschine (siehe state.BotStatus):
  STOPPED -> (Start) -> RUNNING -> (Pause) -> PAUSED -> (Resume) -> RUNNING
  RUNNING/PAUSED -> (Daily-Drawdown-Limit erreicht) -> DAILY_LIMIT_HIT (bis Tageswechsel)
  RUNNING/PAUSED/DAILY_LIMIT_HIT -> (Kill-Switch) -> STOPPED (+ Liquidation)

WICHTIG: Dies ist Software zur Automatisierung von echten Order-Ausführungen.
Sie stellt KEINE Anlageberatung dar. Automatisiertes Trading ist mit einem
erheblichen Verlustrisiko verbunden. Immer zuerst ausgiebig im "practice"
(Demo-)Modus von Trading212 testen!
"""
from __future__ import annotations

import bisect
import functools
import hashlib
import json
import logging
import math
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Callable, Collection, Optional

import pandas as pd

from app import state_file
from app.config import DEFAULT_SETTINGS, JOURNAL_DB_FILE, env_settings
from app.indicators import add_all_indicators, add_swing_indicators, last_swing_low
from app.broker_stop import BrokerStopGuard
from app.journal import Journal
from app.kalender import us_offen, us_schluss, vorheriger_handelstag, xetra_offen, xetra_schluss
from app.market_data import (DEFAULT_FETCH_TIMEOUT_SECONDS, MarketDataError, fetch_candles, fetch_next_earnings,
                             fetch_twelvedata_quote)
from app.notifications import notify
from app.risk_manager import RiskManager
from app.state import BotState, BotStatus
from app.strategy.base import SignalAction, Strategy
from app.strategy.ema_rsi_macd import EmaRsiMacdStrategy
from app.strategy.etf_ziel import ist_etf_trade
from app.strategy.swing_pullback import SwingPullbackStrategy, SwingSetup
from app.trading212_client import (OrderAusgang, OrderNotSentError, OrderStatusUnknownError, Trading212ApiError,
                                   Trading212Client, herkunft, order_ausgang, orders_laut_historie, von_mensch, zahl)

logger = logging.getLogger("bot_engine")

try:
    from zoneinfo import ZoneInfo
    _US_EASTERN = ZoneInfo("America/New_York")
    _EU_BERLIN = ZoneInfo("Europe/Berlin")
except Exception:  # pragma: no cover
    _US_EASTERN = None
    _EU_BERLIN = None

# Boersenschluss-Zeiten je Markt (Watchlist-Eintrag traegt optional "market": "US"|"EU",
# Default "US" fuer bestehende Eintraege ohne dieses Feld -> abwaertskompatibel).
# EU = Xetra/Frankfurt, regulaerer Handel Mo-Fr 09:00-17:30 CET/CEST (Deutsche Boerse).
_MARKET_SCHEDULES = {
    "US": {"timezone": _US_EASTERN, "open_hour": 9, "open_minute": 30, "close_hour": 16, "close_minute": 0},
    "EU": {"timezone": _EU_BERLIN, "open_hour": 9, "open_minute": 0, "close_hour": 17, "close_minute": 30},
}
# Handelsschluss in Minuten seit Mitternacht je Boersen-Zeitzone (Erkennung der noch unfertigen Tageskerze)
_TZ_CLOSE_MINUTES = {
    "America/New_York": 16 * 60,
    "Europe/Berlin": 17 * 60 + 30, "Europe/Paris": 17 * 60 + 30, "Europe/Amsterdam": 17 * 60 + 30,
    "Europe/Rome": 17 * 60 + 30, "Europe/Madrid": 17 * 60 + 30, "Europe/Brussels": 17 * 60 + 30,
}
_DEFAULT_MARKET = "US"
ANDERES_KONTO = ("Der Ordner data/ gehört zu einem anderen Konto bei Trading 212 als die Schlüssel in der .env. Der Bot handelt hier nicht, und "
                 "der Kill-Switch verkauft nichts nach diesem Journal. Neues Konto: Bot beenden, den Ordner data/ umbenennen (nicht löschen) "
                 "und neu starten. Ist es doch dasselbe Konto: data/konto.json löschen.")
KEINE_KONTONUMMER = ("Der Bot weiß nicht, ob der Ordner data/ zu diesem Konto gehört: Den Schlüssel in der .env kennt er noch nicht, und Trading 212 "
                     "nennt gerade keine Kontonummer dazu. ")
KILL_LAEUFT = ("Kill-Switch läuft. Das dauert meist unter einer Minute, manchmal ein paar Minuten. Bitte das Programm so lange nicht beenden, "
               "das Ergebnis steht dann hier.")
UHR_FALSCH_AB_S = 100     # so viele Sekunden darf die Uhr dieses Rechners von der bei Trading 212 abweichen (siehe _uhr_falsch). Unter 120 bleiben


def _einzeln(fn):
    """Kauf, Verkauf und Stop-Orders laufen nie gleichzeitig: Der Kill-Switch kommt aus dem Dashboard-Thread, waehrend der
    Bot-Thread mitten in einem Kauf stecken kann."""
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        with self._order_lock:
            return fn(self, *args, **kwargs)
    return wrapper


class BotEngine:
    # Anzahl aufeinanderfolgender API-Fehler im Haupt-Loop, ab der eine Desktop-
    # Benachrichtigung ausgeloest wird (statt schon beim ersten kurzen Netzwerk-
    # Aussetzer, z.B. "[Errno 8] nodename nor servname provided, or not known").
    _TICK_ERROR_NOTIFY_THRESHOLD = 3
    # So lange wartet der Kill-Switch hoechstens auf einen laufenden Kauf oder Verkauf, bevor er trotzdem verkauft.
    _KILL_WARTEZEIT_S = 90.0

    def __init__(self, client: Trading212Client, state: BotState,
                 settings_getter, watchlist_getter, dry_run: bool = False):
        """
        :param settings_getter: Callable[[], dict] – liest die aktuellen (per Dashboard änderbaren) Settings
        :param watchlist_getter: Callable[[], list] – liest die aktuelle Watchlist
        :param dry_run: wenn True, werden KEINE echten Orders gesendet (nur simuliert & geloggt) –
                        nützlich zum Testen der Logik unabhängig vom Trading212-Konto.
        """
        self.client = client
        self.state = state
        self.settings_getter = settings_getter
        self.watchlist_getter = watchlist_getter
        self.dry_run = dry_run

        self.journal = Journal(JOURNAL_DB_FILE)
        client.stueckelung_datei = JOURNAL_DB_FILE.parent / "stueckelung.json"
        self.broker_stops = BrokerStopGuard(client, JOURNAL_DB_FILE.parent / "broker_stops.json")
        self.risk_manager = RiskManager(settings_getter(), JOURNAL_DB_FILE.parent / "tagesstart.json")
        self._strategy_cache: tuple[str, Strategy] | None = None

        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()  # gesetzt = pausiert
        self._order_lock = threading.RLock()   # siehe _einzeln
        self._schalter_lock = threading.Lock() # Start und Notverkauf nacheinander
        self._kills = 0                        # so oft wurde der Kill-Switch gedrueckt (siehe start)
        self._kill_nachholen = False           # Notverkauf lief, ohne auf einen haengenden Kauf zu warten (siehe _run_loop)
        self._daily_limit_notified = False
        # Zaehlt aufeinanderfolgende Trading212-API-Fehler im Haupt-Loop (z.B. kurze
        # DNS-/Netzwerk-Aussetzer). Verhindert, dass jeder einzelne kurze Aussetzer
        # sofort eine Desktop-Benachrichtigung ausloest - erst ab einer Fehlerserie
        # wird tatsaechlich benachrichtigt (siehe _run_loop).
        self._consecutive_tick_errors = 0
        # Abgleich Journal <-> Broker: wie viele Ticks in Folge eine im Journal offene
        # Position beim Broker fehlt (siehe _reconcile_journal).
        self._missing_counts: dict[str, int] = {}
        # Ticker, die Trading212 als nicht existent meldet (404 entity-not-found): werden bis zum
        # Neustart uebersprungen statt bei jedem Durchlauf erneut Fehler/Benachrichtigungen zu erzeugen.
        self._invalid_tickers: set[str] = set()
        # Nach nicht ausgefuehrter Limit-Order: Ticker bis zu diesem Zeitpunkt (time.time()) nicht erneut versuchen.
        self._no_fill_until: dict[str, float] = {}
        # Unklarer Kauf: bis zur Pruefung durch einen Menschen keine neuen Einstiege (siehe _order_unklar_sperre).
        self._order_unklar_ram: Optional[dict] = None     # Kopie im Speicher, falls die Datei nicht schreibbar ist
        self._order_unklar_erinnert = 0.0                 # Zeitpunkt der letzten Erinnerung
        self._fremd_zaehler: dict[str, int] = {}          # Ticker -> Durchlaeufe in Folge mit unbekannten Stuecken beim Broker
        self._ohne_fremd = 0                              # Durchlaeufe in Folge ganz ohne unbekannte Stuecke
        self._fremd_da = False                            # eben noch welche gesehen: keine Einstiege (siehe _bestand_pruefen)
        self._teil_fehlt: dict[str, int] = {}             # Ticker -> Durchlaeufe in Folge, in denen dem Bot ein Teil seiner Stuecke fehlt
        self._beleg_unsicher: dict[str, int] = {}         # Ticker -> so oft war ein Verkauf von Hand nur halb belegt (siehe _handverkauf_buchen)
        # Ticker -> ((Stueck im Depot, eigene laut Datei, Stueck des Bots), seit wann es so ist, so oft hat die Order-Historie das nicht erklaert).
        # Nur Titel, bei denen die drei Zahlen nicht zusammenpassen (siehe _verkauf_offen). unendlich oft = bewiesen (siehe _stop_stornieren)
        self._stand: dict[str, tuple[tuple[float, float, float], float, float]] = {}
        self._aufgehalten: dict[str, float] = {}          # Ticker -> seit wann ein Verkauf auf den Handel eines Menschen wartet (time.monotonic)
        self.ruhe_grund = ""                              # warum gerade nichts gekauft wird (fuer die Anzeige). Leer = nichts spricht dagegen
        self._sperr_text: Optional[str] = None            # der Teil davon, um den sich ein Mensch kuemmern muss
        self._kill_fehler: Optional[str] = None           # was beim letzten Kill-Switch schiefging, steht bis zum Start im Dashboard
        # Ticker -> Verkauf, der raus ist, aber noch nicht im Journal steht (evtl. fehlte die Antwort). Siehe _verkaufen, _verkauf_lage.
        self._verkauf_unklar = state_file.Merkzettel(JOURNAL_DB_FILE.parent / "verkauf_unklar.json",
                                                     {"order_id": (str, type(None)), "zeit": (int, float), "grund": (str,), "menge": (int, float)})
        self._nicht_gebucht: set[str] = set()             # Verkauf steht fest, das Journal war aber nicht beschreibbar: kein Stop mehr
        self._gestartet = time.time()                     # davor kann ein anderer Prozess verkauft haben (siehe _ausgang_unklar)
        self._equity_guard_ram: Optional[dict] = None     # Stand des Not-Aus, falls equity_guard.json nicht schreibbar ist
        self._equity_vorher: Optional[float] = None       # Kontowert im Durchlauf davor (siehe _equity_kill_halt)
        self._konto: Optional[str] = None                 # Fingerabdruck des Kontos, zu dem die Schluessel gehoeren (siehe _konto_passt)
        self._konto_zuletzt: dict = {}                    # was zuletzt in data/konto.json stand (siehe _konto_lesen)
        self._ohne_kontonummer = 0                        # so viele Durchlaeufe in Folge war er nicht zu bekommen
        self._selten_gemeldet: dict[str, float] = {}      # Meldungen, die sonst jede Minute kaemen (siehe _notify_selten)
        self._settings_gut: Optional[dict] = None         # letzter gueltiger Stand der Einstellungen (siehe _einstellungen)
        self._settings_fehler: Optional[str] = None       # gesetzt = Einstellungen fehlerhaft, keine neuen Einstiege
        # Alter der letzten Kerze je Ticker in Minuten (Messung der Datenverzoegerung; Yahoo liefert Xetra ~15 Min. verzoegert).
        self._data_age: dict[str, float] = {}
        # --- Swing-Modus (Tageskerzen) ---
        self._swing_strategy: Optional[SwingPullbackStrategy] = None
        self._swing_daily: dict[str, pd.DataFrame] = {}                # yf_symbol -> Tageskerzen mit Indikatoren (nur abgeschlossene)
        self._swing_attempt: dict[str, tuple[str, float, bool]] = {}   # yf_symbol -> (Datum, Zeitpunkt, erfolgreich)
        self._swing_regime: dict[str, tuple[float, bool, str]] = {}    # Markt -> (gueltig bis, Marktfilter ok, Text)
        self._swing_exit_checked: dict[int, str] = {}                  # Trade-ID -> Datum der letzten Trend-Exit-Pruefung
        self._swing_validated = False
        self._td_key: str = env_settings.twelvedata_api_key        # leer = Twelve Data aus
        self._td_day: str = ""
        self._td_count = 0                                          # Abrufe heute
        self._td_recent: list[float] = []                           # Zeitpunkte der letzten Abrufe (Minutenlimit)
        self._swing_earnings: dict[str, tuple[str, object]] = {}      # yf_symbol -> (Datum der Abfrage, naechster Termin | None)
        self._earnings_warned: set = set()                            # (Trade-ID, Datum): Warnung bei offener Position schon gesendet
        self._swing_last_summary = 0.0
        self._fx_cache: dict[str, tuple[str, float]] = {}              # Waehrungspaar -> (Datum, Instrument->Konto-Faktor)
        self._etf = None                                               # ETF-Modus (app/etf_modus.py), erst bei Bedarf angelegt
        self._etf_sperre = threading.RLock()                           # und nur einmal (siehe _etf_modus)
        self._etf_warnung = ""                                         # Tag der letzten Warnung "ETF-Bestand ohne Verwaltung"

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    # Der zuletzt gedrueckte Knopf steht in data/schalter.json. Sonst wuesste der Bot nach einem Neustart (Update, Stromausfall) nicht
    # mehr, dass er pausiert oder per Kill-Switch gestoppt war, und finge mit auto_start von selbst wieder an zu kaufen.
    @staticmethod
    def _schalter_datei():
        return JOURNAL_DB_FILE.parent / "schalter.json"

    def _schalter_merken(self, knopf: str) -> None:
        """knopf: „start“, „pause“ oder „kill“. Ein Schreibfehler haelt keinen Knopf auf."""
        try:
            zeit = datetime.now(_EU_BERLIN or timezone.utc).strftime("%d.%m.%Y, %H:%M Uhr")
            state_file.schreiben(self._schalter_datei(), {"zuletzt": knopf, "zeit": zeit}, mit_sicherung=False)
        except Exception:
            logger.exception("schalter.json nicht schreibbar: Der Knopf „%s“ gilt nur bis zum naechsten Programmstart.", knopf)

    def _letzter_schalter(self) -> tuple[str, str]:
        """(Knopf, Zeitpunkt). Ohne Datei: „start“. Ist sie unlesbar, im Zweifel „pause“: offene Trades verwalten, nichts kaufen."""
        zustand, inhalt = state_file.lesen(self._schalter_datei())
        return "pause" if zustand == state_file.KAPUTT else str(inhalt.get("zuletzt") or "start"), str(inhalt.get("zeit") or "Zeit unbekannt")

    def start(self, auto: bool = False) -> None:
        """auto: Aufruf beim Programmstart (Einstellung auto_start), nicht vom Knopf. Dann gilt weiter, was ein Mensch zuletzt gedrueckt
        hat: Nach dem Kill-Switch bleibt der Bot aus, nach „Pause“ verwaltet er nur offene Trades."""
        if self.is_running():
            self._pause_event.clear()
            self.state.update(status=BotStatus.RUNNING)
            self._schalter_merken("start")
            return
        knopf, zeit = self._letzter_schalter() if auto else ("start", "")
        if knopf == "kill":
            self._bleibt_aus(f"Zuletzt wurde der Kill-Switch gedrückt ({zeit}).", immer=True)
            return
        # Nach dem Kill-Switch erst den alten Durchlauf und den Notverkauf zu Ende kommen lassen. Nie zwei Bot-Threads zugleich.
        alt, kills = self._thread, self._kills
        if alt is not None:
            alt.join(timeout=60)
        if (alt is not None and alt.is_alive()) or not self._schalter_lock.acquire(timeout=60):
            self.state.set_error("Nicht gestartet: Der alte Durchlauf läuft noch. Bitte in einer Minute noch einmal starten.")
            logger.warning("Start abgelehnt: der alte Durchlauf laeuft noch.")
            return
        try:
            if self._thread is not alt:
                return      # zweimal auf Start gedrueckt: Der erste Klick war schneller
            self._stop_event.clear()
            if self._kills != kills:
                self._stop_event.set()      # waehrend des Wartens kam noch ein Kill: Der letzte Knopf zaehlt
                return
            if knopf == "pause":
                self._pause_event.set()
            else:
                self._pause_event.clear()
            if not auto:
                self._schalter_merken("start")
            self._kill_fehler = None
            self.state.update(status=BotStatus.PAUSED if knopf == "pause" else BotStatus.RUNNING, last_error=None)
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()
        finally:
            self._schalter_lock.release()
        logger.info("Bot-Engine gestartet (dry_run=%s, zuletzt gedrueckt: %s)", self.dry_run, knopf)
        if knopf == "pause":
            notify("Trading212-Bot: Pause gilt weiter", f"Der Bot läuft nach dem Neustart wieder. Er war pausiert ({zeit}) und kauft deshalb "
                   "nichts, bis jemand im Dashboard auf Fortsetzen drückt. Offene Trades verwaltet er.")

    def ohne_auto_start(self) -> None:
        """Programmstart mit auto_start=false: Der Bot bleibt aus, das ist so gewollt. Gemeldet wird es nur, wenn noch etwas offen ist, um das
        sich jetzt niemand kuemmert."""
        knopf, zeit = self._letzter_schalter()
        self._bleibt_aus(f"Zuletzt wurde der Kill-Switch gedrückt ({zeit})." if knopf == "kill" else "auto_start steht auf false.", immer=False)

    def _bleibt_aus(self, grund: str, immer: bool) -> None:
        """Das Programm laeuft wieder, der Bot nicht: sagen, was dabei liegen bleibt."""
        offen, unterwegs = self._offene_titel(), self._noch_unterwegs()
        if not (immer or offen or unterwegs):
            return
        text = f"{grund} Der Bot bleibt aus, bis jemand im Dashboard auf Start drückt."
        if offen:
            text += f" Im Journal ist noch offen: {offen}. Bitte in der App nachsehen."
        if unterwegs:
            text += f" Als das Programm endete, war noch unterwegs: {'; '.join(unterwegs)}."
        logger.warning("Kein Auto-Start: %s", text)
        self.state.set_error(text)
        notify("Trading212-Bot: bleibt nach dem Neustart aus", text)

    def _offene_titel(self) -> str:
        """Was laut Journal noch offen ist, fuer Meldungen."""
        try:
            return ", ".join(sorted({t["ticker"] for t in self.journal.get_all_open_trades()}))
        except Exception:      # dann soll nicht auch noch die Meldung ausfallen
            logger.exception("Journal nicht lesbar.")
            return "unbekannt, data/journal.db ist nicht lesbar"

    def _noch_unterwegs(self) -> list[str]:
        """Orders, deren Ausgang beim Ende des Programms noch offen war, in Worten fuer den Menschen. Endet es mitten im Kill-Switch, steht
        ein Kauf von eben noch nicht im Journal, und der Bot bleibt danach aus: Dann muss ihn wenigstens diese Meldung nennen."""
        info, texte = self._order_unklar_lesen() or {}, []
        if isinstance(info.get("kauf"), dict):
            texte.append(f"{info.get('ticker', '?')}: Kauf noch ungeklärt, bitte in der Trading-212-App prüfen")
        try:
            return texte + self._etf_modus().offene_order_text()
        except Exception:
            logger.exception("Offene ETF-Orders nicht lesbar.")
            return texte

    def pause(self) -> None:
        self._pause_event.set()
        if not self.is_running():      # gestoppt bleibt gestoppt, sonst stimmt die Anzeige im Dashboard nicht
            return
        self.state.update(status=BotStatus.PAUSED)
        self._schalter_merken("pause")
        logger.info("Bot-Engine pausiert")

    def resume(self) -> None:
        self._pause_event.clear()
        if not self.is_running():
            return
        self.state.update(status=BotStatus.RUNNING)
        self._schalter_merken("start")
        logger.info("Bot-Engine fortgesetzt")

    def kill(self, liquidate_all: bool = False, nachgeholt: bool = False) -> dict:
        """Notfall-Stopp: hält die Loop an und schließt alle vom Bot geöffneten Positionen
        sofort per Market-Order. Mit liquidate_all=True werden zusätzlich auch alle
        anderen im Trading212-Portfolio vorhandenen Positionen verkauft (Vorsicht!).
        Steckt der Bot-Thread gerade in einem Kauf oder Verkauf, wird erst dessen Ergebnis abgewartet (meist Sekunden).
        nachgeholt: Aufruf aus _run_loop, nicht vom Knopf."""
        logger.warning("KILL-SWITCH %s (liquidate_all=%s)", "wird nachgeholt" if nachgeholt else "ausgelöst", liquidate_all)
        if not nachgeholt:
            self._kills += 1      # vor _stop_event: siehe start
        self._stop_event.set()
        self._pause_event.clear()
        self._kill_fehler = KILL_LAEUFT
        self.state.update(status=BotStatus.STOPPED, last_error=KILL_LAEUFT)

        try:
            settings = self._einstellungen()
        except Exception:      # kaputte settings.json darf den Notverkauf nicht verhindern: zuletzt gelesene Werte nehmen
            logger.exception("Kill-Switch: Einstellungen nicht lesbar, nutze die zuletzt gelesenen.")
            settings = self.risk_manager.settings
        with self._schalter_lock:
            if not nachgeholt:
                self._schalter_merken("kill")
            frei = self._order_lock.acquire(timeout=self._KILL_WARTEZEIT_S)
            self._kill_nachholen = not frei
            try:
                passt = self._konto_passt(not_aus=True)
                etf = self._kill_etf(settings, frei, liquidate_all) if passt else ([], [])
                offen = ([ANDERES_KONTO] if passt is False else [] if passt is None else
                         self._kill_kauf_klaeren(settings, bool(etf and etf[1])) if frei else
                         ["Ein Kauf oder Verkauf des Bots läuft noch (Verbindung?). Was dabei noch gekauft wird, verkauft der "
                          "Bot danach selbst. Bitte in der App prüfen."])
                closed, errors = self._liquidate_positions(liquidate_all, settings, etf, bool(passt))
                if passt is None:      # erst hier: vorher weiss niemand, ob etwas verkauft wird
                    nochmal = "Bitte gleich noch einmal drücken oder in der App verkaufen."
                    offen = [KEINE_KONTONUMMER + (
                        f"Er hat deshalb nichts verkauft. Laut Journal ist noch offen: {self._offene_titel() or 'nichts'}. {nochmal}"
                        if not liquidate_all else f"Verkauft ist nichts. {nochmal}" if not closed else
                        f"Weil es ausdrücklich verlangt war, hat er trotzdem {'nur einen Teil' if errors else 'alles'} verkauft, was im Depot lag: "
                        f"{', '.join(closed)}. Sein Journal bleibt, wie es war.")]
                errors = offen + errors + (self._kill_stops_pruefen() if passt else [])
            except Exception as exc:      # sollte nie vorkommen. Aber dann muss es jemand erfahren, statt dass hier fuer immer „läuft“ steht
                logger.exception("Kill-Switch abgebrochen.")
                closed, errors = [], [f"Der Notverkauf ist abgebrochen ({type(exc).__name__}: {exc}). Bitte in der App nachsehen, was noch da "
                                      "ist, und es dort verkaufen."]
            finally:
                if frei:
                    self._order_lock.release()
        notify(
            "Trading212-Bot: KILL-SWITCH ausgelöst",
            f"Bot gestoppt. Geschlossen: {', '.join(closed) if closed else 'keine Position'}."
            + (f" Fehler: {'; '.join(errors)}" if errors else ""),
            enabled=settings.get("desktop_notifications_enabled", True),
        )
        self._kill_fehler = f"Kill-Switch: {'; '.join(errors)}" if errors else None
        self.state.update(last_error=self._kill_fehler)
        return {"closed_positions": closed, "errors": errors}

    def herunterfahren(self, warten_s: float = 50.0) -> bool:
        """Das Programm endet gleich (Dienst gestoppt, Strg+C): laesst eine laufende Order noch fertig werden und danach keine neue mehr
        zu. Sonst laege ein gerade gekaufter Titel ohne Stop im Depot, bis der Bot wieder laeuft. Das zaehlt nicht als Knopf: Beim
        naechsten Start gilt auto_start wie immer. False = nach warten_s Sekunden war immer noch etwas unterwegs. Der naechste Start sieht
        dann nach, was daraus wurde, wie nach einem Absturz."""
        ende = time.monotonic() + warten_s
        logger.info("Bot-Engine wird beendet, wartet hoechstens %.0f s auf eine laufende Order.", warten_s)
        self._pause_event.set()                      # ab jetzt kein neuer Kauf, auch wenn der Bot-Thread die Sperre zuerst bekommt
        if self._stop_event.is_set() and self._thread is not None:
            self._thread.join(timeout=warten_s)      # nach dem Kill-Switch: Vielleicht holt der Bot-Thread gerade den Notverkauf nach
        if self._schalter_lock.acquire(timeout=max(0.0, ende - time.monotonic())):         # Reihenfolge wie in kill
            if self._order_lock.acquire(timeout=max(0.0, ende - time.monotonic())):
                logger.info("Bot-Engine beendet, keine Order unterwegs.")
                return True                          # beide Sperren bleiben zu, bis das Programm weg ist (hier ruft der Hauptthread)
            self._schalter_lock.release()
        logger.warning("Beim Beenden ist noch eine Order unterwegs. Der naechste Start sieht nach, was daraus wurde.")
        return False

    def _kill_etf(self, settings: dict, frei: bool, alles: bool) -> Optional[tuple[list[str], list[str]]]:
        """Notverkauf der ETF-Anteile: (verkaufte Titel, Meldungen). Das macht der ETF-Modus selbst, er weiss, welche seiner Orders
        noch unterwegs sind. None = Trockenlauf oder Programmfehler dort: Dann verkauft _liquidate_positions auch diese Anteile."""
        if self.dry_run:
            return None
        try:
            return self._etf_modus().not_aus(settings, frei, alles)
        except Exception:
            logger.exception("Kill-Switch: Notverkauf im ETF-Modus gescheitert, die Anteile werden wie jede andere Position verkauft.")
            return None

    def _kill_kauf_klaeren(self, settings: dict, etf_offen: bool = False) -> list[str]:
        """Kill-Switch mitten in einem Kauf: offene Kauf-Order stornieren und nachsehen, ob doch gekauft wurde. Ein gefundener
        Kauf steht danach im Journal und wird mitverkauft. Rueckgabe: Text, falls es ungeklaert bleibt.
        etf_offen: Der ETF-Modus hat seine ungeklaerte Order schon gemeldet.
        Kein Fehler hier darf den Notverkauf danach verhindern."""
        info: dict = {}
        try:
            for versuch in range(4):
                info = self._order_unklar_lesen()
                if (self.dry_run or not info or info.get("art") in ("bestand", "etf")
                        or (etf_offen and not isinstance(info.get("kauf"), dict))):
                    return []
                if versuch == 3 or not isinstance(info.get("kauf"), dict):
                    break
                if versuch:
                    time.sleep(3.0)
                try:
                    self._kauf_nachsehen(self.client.get_portfolio(), settings)
                except Exception:
                    logger.warning("Kill-Switch: Depot nicht abrufbar, der letzte Kauf ist noch ungeklaert.", exc_info=True)
        except Exception:
            logger.exception("Kill-Switch: Der letzte Kauf laesst sich nicht klaeren.")
        return [f"Der Kauf von {info.get('ticker', '?')} ist ungeklärt. Bitte in der App prüfen, ob dort Stücke oder eine Order liegen."]

    def _kill_stops_pruefen(self) -> list[str]:
        """Nach dem Notverkauf laeuft kein Bot mehr, der einen liegengebliebenen Stop spaeter noch stornieren koennte."""
        try:
            return [f"{tk}: Der Stop im Markt ließ sich nicht stornieren. Bitte in der App löschen, sonst verkauft er später "
                    f"Stücke, die dir gehören." for tk in self._verwaiste_stops_stornieren()]
        except Exception:
            logger.warning("Kill-Switch: Stops im Markt nicht pruefbar.", exc_info=True)
            return []

    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and not self._stop_event.is_set())

    # ------------------------------------------------------------------
    # Kernlogik
    # ------------------------------------------------------------------
    def _get_strategy(self, settings: dict) -> Strategy:
        # Aktuell eine Strategie fest verdrahtet, aber leicht erweiterbar:
        # hier z.B. nach settings["strategy_name"] verzweigen, sobald weitere
        # Strategien in app/strategy/ existieren.
        key = "ema_rsi_macd"
        if self._strategy_cache and self._strategy_cache[0] == key:
            strat = self._strategy_cache[1]
            strat.settings = settings
            return strat
        strat = EmaRsiMacdStrategy(settings)
        self._strategy_cache = (key, strat)
        return strat

    def _run_loop(self) -> None:
        # WICHTIG: der komplette Schleifenkörper (inkl. Settings-Einlesen) steht
        # in EINEM try/except. Vorher stand "settings = self.settings_getter()"
        # AUSSERHALB der Fehlerbehandlung -> ein Lesefehler (z.B. weil das Dashboard
        # gerade settings.json/watchlist.json speichert und die Datei kurz
        # unvollständig ist) hat den kompletten Hintergrund-Thread lautlos
        # beendet, ohne Fehlermeldung, ohne Neustart. Status blieb dabei auf dem
        # letzten Wert stehen bzw. zeigte nach einem Prozess-Neustart wieder
        # STOPPED an.
        interval = 60
        while not self._stop_event.is_set():
            settings, fehler = {}, None
            try:
                settings = self._einstellungen()
                self.risk_manager.settings = settings
                self._tick(settings)
                self._consecutive_tick_errors = 0
                fehler = self._settings_fehler or self._sperr_text
            except Trading212ApiError as exc:
                logger.exception("Trading212-API-Fehler im Bot-Loop")
                fehler = str(exc)
                self._consecutive_tick_errors += 1
                if self._consecutive_tick_errors % self._TICK_ERROR_NOTIFY_THRESHOLD == 0:
                    notify("Trading212-Bot: API-Fehler",
                           f"{exc} (seit {self._consecutive_tick_errors} Versuchen in Folge)",
                           enabled=settings.get("desktop_notifications_enabled", True))
                else:
                    logger.info(
                        "API-Fehler Nr. %s in Folge (Schwelle %s) - Benachrichtigung "
                        "unterdrueckt, koennte ein kurzer Netzwerk-Aussetzer sein.",
                        self._consecutive_tick_errors, self._TICK_ERROR_NOTIFY_THRESHOLD,
                    )
            except Exception as exc:  # Engine darf NIE unbehandelt crashen
                logger.exception("Unerwarteter Fehler im Bot-Loop")
                fehler = f"Unerwarteter Fehler: {exc}"
                notify("Trading212-Bot: Fehler", f"Unerwarteter Fehler: {exc}",
                       enabled=settings.get("desktop_notifications_enabled", True))

            self.state.touch_loop(self._kill_fehler if self._stop_event.is_set() else fehler)
            interval = min(max(5, int(settings.get("poll_interval_seconds", interval))), 86400)      # sehr grosse Werte: wait() wirft
            self._stop_event.wait(interval)
        if self._kill_nachholen:      # Ein haengender Kauf wurde erst nach dem Notverkauf fertig: jetzt mitverkaufen
            try:
                self.kill(nachgeholt=True)
            except Exception:
                logger.exception("Notverkauf nach dem Kill-Switch gescheitert.")
        self.state.update(status=BotStatus.STOPPED)      # der letzte Durchlauf kann nach dem Kill noch RUNNING gesetzt haben

    def _einstellungen(self) -> dict:
        """Liest die Einstellungen neu. Ist eine Datei unlesbar (Tippfehler, Konflikt nach git pull) oder steht in einem Zahlenfeld
        keine Zahl, gilt dafuer der letzte gueltige Stand: Offene Trades brauchen ihre Stops weiter. Neue Einstiege gibt es erst
        wieder, wenn der Fehler behoben ist. Wirft nur, wenn es noch gar keinen gueltigen Stand gibt."""
        gut, fehler = self._settings_gut, None
        try:
            settings = dict(self.settings_getter())
            for name, standard in DEFAULT_SETTINGS.items():
                wert = settings.get(name, standard)
                if type(standard) in (int, float) and (type(wert) not in (int, float) or not math.isfinite(wert)):
                    fehler = f"{name} muss eine Zahl sein, dort steht {wert!r}"
                    settings[name] = (gut or DEFAULT_SETTINGS).get(name, standard)
        except Exception as exc:
            if gut is None:
                raise
            settings, fehler = gut, str(exc)
        self._settings_gut, self._settings_fehler = settings, None
        if fehler:
            self._settings_fehler = (f"settings.json oder settings.local.json ist fehlerhaft ({fehler}). Offene Trades werden mit den "
                                     f"letzten gültigen Werten verwaltet. Neue Einstiege gibt es erst wieder, wenn das behoben ist.")
            logger.error(self._settings_fehler)
            self._notify_selten("settings", "Trading212-Bot: Einstellungen fehlerhaft", self._settings_fehler, settings, 6 * 3600)
        return settings

    def _watchlist_lesen(self, settings: dict) -> list[dict]:
        """Die Watchlist ohne unvollstaendige Eintraege. Unlesbar: leere Liste. Dann gibt es keine Einstiege, aber die offenen
        Trades werden weiter verwaltet, denn dafuer reicht das Journal."""
        try:
            alle = self.watchlist_getter()
            if not isinstance(alle, list):
                raise ValueError("keine Liste")
        except Exception as exc:
            alle, gut, fehler = [], [], f"unlesbar ({exc})"
        else:
            gut = [e for e in alle if isinstance(e, dict) and e.get("t212_ticker") and e.get("yf_symbol")]
            fehler = f"{len(alle) - len(gut)} Einträge ohne t212_ticker oder yf_symbol" if len(gut) < len(alle) else None
        if fehler:
            logger.error("watchlist.json: %s", fehler)
            self._notify_selten("watchlist", "Trading212-Bot: Watchlist fehlerhaft",
                                f"watchlist.json: {fehler}. Betroffene Titel kauft der Bot nicht, offene Trades verwaltet er weiter.",
                                settings, 6 * 3600)
        return gut

    def _tick(self, settings: dict) -> None:
        if str(settings.get("strategy_mode", "intraday")) == "etf":      # vor der ersten Abfrage: Der Mensch antwortet auch bei einem Ausfall
            self._etf_modus().freigabe_merken(settings)
        try:
            cash = self.client.get_account_cash()
        except Exception:
            self._tick_ohne_kontostand(settings)
            raise                      # gemeldet wird es wie jeder andere Fehler (siehe _run_loop)
        positions = self.client.get_portfolio()
        if self._stop_event.is_set():
            return      # Kill-Switch waehrend des Abrufs: nichts mehr anfangen
        equity = cash.total if cash.total else (cash.free + cash.invested)

        passt = self._konto_passt()      # vor allem anderen: Schon der Abgleich wuerde das Journal des anderen Kontos verderben
        self._ohne_kontonummer = self._ohne_kontonummer + 1 if passt is None else 0
        if not passt:
            if passt is None:
                self.ruhe_grund = "Trading 212 nennt die Kontonummer nicht"
                if self._ohne_kontonummer >= 5:      # ein, zwei Mal ist ein Aussetzer
                    ohne = sorted({t["ticker"] for t in self.journal.get_all_open_trades()
                                   if not ist_etf_trade(t) and self.broker_stops.record(t["ticker"]) is None})
                    kill = (", auch nicht mit dem Kill-Switch." if self._konto_zuletzt.get("schluessel") else
                            ". Der Kill-Switch verkauft trotzdem, wenn das Depot zum Journal passt.")
                    self._sperr_text = (KEINE_KONTONUMMER + f"So lange kauft und verkauft er nichts{kill} Offene Trades schützt nur der Stop im "
                                        "Markt. Er fragt in jedem Durchlauf wieder."
                                        + (f" Keinen Stop im Markt hat {', '.join(ohne)}. Bitte in der App nachsehen." if ohne else ""))
                    self._notify_selten("kontonummer", "Trading212-Bot: Kontonummer fehlt, der Bot ruht", self._sperr_text, settings, 6 * 3600)
            else:
                self.ruhe_grund, self._sperr_text = "anderes Konto als bisher", ANDERES_KONTO
                self._notify_selten("konto", "Trading212-Bot: anderes Konto als bisher", ANDERES_KONTO, settings, 24 * 3600)
            self._refresh_account_state()
            return
        self.risk_manager.register_equity_snapshot(equity)
        daily_limit_hit = self.risk_manager.check_daily_drawdown(equity)

        realized_pnl_today = self.journal.get_today_realized_pnl()
        self.state.update(
            account_cash={"free": cash.free, "total": cash.total, "invested": cash.invested, "ppl": cash.ppl},
            positions=[{"ticker": p.ticker, "quantity": p.quantity, "average_price": p.average_price,
                        "current_price": p.current_price, "ppl": p.ppl} for p in positions],
            today_realized_pnl=realized_pnl_today,
            equity_at_day_start=self.risk_manager.equity_at_day_start,
        )

        self._reconcile_journal(positions, settings, cash.invested)
        self._kauf_nachsehen(positions, settings)
        self._verwaiste_stops_stornieren()

        if daily_limit_hit:
            self.state.update(status=BotStatus.DAILY_LIMIT)
            if not self._daily_limit_notified:
                logger.warning("Tagesverlustlimit erreicht -> keine neuen Einstiege mehr heute.")
                grund = ("data/tagesstart.json war unlesbar, der Kontostand von heute früh fehlt"
                         if self.risk_manager.tagesstart_unlesbar else f"Limit {settings['daily_drawdown_limit_pct']}%")
                notify(
                    "Trading212-Bot: Daily-Drawdown-Limit erreicht" if not self.risk_manager.tagesstart_unlesbar
                    else "Trading212-Bot: heute keine neuen Einstiege",
                    f"Keine neuen Einstiege mehr heute ({grund}). "
                    f"Offene Positionen werden weiter mit SL/TP verwaltet.",
                    enabled=settings.get("desktop_notifications_enabled", True),
                )
                self._daily_limit_notified = True
        else:
            self._daily_limit_notified = False
            if not self._pause_event.is_set():
                self.state.update(status=BotStatus.RUNNING)

        # Alle drei Pruefungen laufen in jedem Durchlauf, auch wenn schon etwas anderes die Kaeufe verhindert: Sie melden sich selbst.
        not_aus = self._equity_kill_halt(equity, settings)
        unbekannt = self._bestand_pruefen(positions, settings)
        gesperrt = self._order_unklar_sperre(settings, positions)
        uhr_falsch = self._uhr_falsch(settings)
        not_aus_text = "Not-Aus (Freigabe: data/equity_guard.json löschen)"
        sperre_text = f"Kaufsperre: {(self._order_unklar_lesen() or {}).get('grund') or 'siehe data/order_unklar.json'}"
        self.ruhe_grund = "; ".join(text for gilt, text in (
            (daily_limit_hit, "Tagesverlust-Grenze"), (self._pause_event.is_set(), "Pause"), (self._settings_fehler, "Einstellungen fehlerhaft"),
            (not_aus, not_aus_text), (gesperrt, sperre_text), (unbekannt and not gesperrt, "im Depot liegen unbekannte Stücke"),
            (uhr_falsch, "die Uhr des Rechners geht falsch")) if gilt)
        # Ins Fehlerfeld des Dashboards kommt nur, was ohne einen Menschen nicht weitergeht. Eine Kaufsperre, die noch niemandem gemeldet
        # wurde, gehoert zu einem Kauf von eben und klaert sich meist selbst.
        sperren = [text for gilt, text in ((not_aus, not_aus_text), (gesperrt and self._order_unklar_erinnert, sperre_text)) if gilt]
        self._sperr_text = f"Keine neuen Käufe. {'; '.join(sperren)}" if sperren else None
        trading_paused = bool(self.ruhe_grund)

        modus = str(settings.get("strategy_mode", "intraday"))
        if modus == "etf":
            # Eine alte Swing-Position wird weiter mit Stop verwaltet, aber nicht mehr neu eroeffnet.
            if any(not ist_etf_trade(t) for t in self.journal.get_all_open_trades()):
                self._tick_swing(settings, positions, equity, cash.free, True)
            self._etf_modus().tick(settings, positions, cash.free, trading_paused)
            self._refresh_account_state()
            return
        self._etf_bestand_warnung(settings, positions)
        if modus == "swing":
            self._tick_swing(settings, positions, equity, cash.free, trading_paused)
            self._refresh_account_state()
            return

        watchlist = self.watchlist_getter()
        strategy = self._get_strategy(settings)
        open_trades_count = len(self.journal.get_all_open_trades())

        # Laufender Cash-Zaehler fuer DIESEN Tick: cash.free ist nur eine
        # Momentaufnahme vom Tick-Beginn. Ohne diese Nachfuehrung wuerde jedes
        # Symbol im selben Zyklus mit demselben (bereits verplanten) freien
        # Cash rechnen -> bei mehreren gleichzeitigen Kaufsignalen im selben
        # Tick (z.B. mehrere EU-Titel) fuehrte das zu "insufficient-free-for-
        # stocks-buy", weil Trading212 den tatsaechlich schon fuer den ersten
        # Kauf reservierten Betrag natuerlich nicht mehr hatte.
        free_cash_remaining = cash.free

        for entry in watchlist:
            yf_symbol = entry["yf_symbol"]
            t212_ticker = entry["t212_ticker"]
            market = entry.get("market", _DEFAULT_MARKET)
            flatten_now = self._should_flatten_now(settings, market)
            allowed_markets = settings.get("allowed_markets")
            if allowed_markets and market not in allowed_markets and self.journal.get_open_trade_for_ticker(t212_ticker) is None:
                self.state.set_signal(t212_ticker, "SKIP", f"Markt {market} aktuell nicht erlaubt (allowed_markets)", 0.0, {})
                continue
            if t212_ticker in self._invalid_tickers:
                self.state.set_signal(t212_ticker, "SKIP", "Ticker bei Trading212 nicht gefunden - bitte in watchlist.json korrigieren", 0.0, {})
                continue
            try:
                spent = self._process_symbol(
                    yf_symbol=yf_symbol,
                    t212_ticker=t212_ticker,
                    settings=settings,
                    strategy=strategy,
                    positions_by_ticker={p.ticker: p for p in positions},
                    trading_paused=trading_paused,
                    open_trades_count=open_trades_count,
                    equity=equity,
                    free_cash=free_cash_remaining,
                    flatten_now=flatten_now,
                )
                if spent:
                    free_cash_remaining -= spent
                    open_trades_count += 1
                    self._refresh_account_state()
            except MarketDataError as exc:
                logger.warning("Marktdaten-Fehler für %s: %s", yf_symbol, exc)
                self.state.set_signal(t212_ticker, "ERROR", str(exc), 0.0, {})
            except Trading212ApiError as exc:
                # Wichtig: NICHT den ganzen Tick abbrechen (sonst werden alle
                # nachfolgenden Watchlist-Symbole dieses Zyklus uebersprungen,
                # z.B. wenn ein einzelner Ticker bei Trading212 ungueltig ist).
                logger.warning("Trading212-API-Fehler für %s: %s", t212_ticker, exc)
                self.state.set_signal(t212_ticker, "ERROR", str(exc), 0.0, {})
                if exc.status_code == 404 and "entity-not-found" in str(exc):
                    self._invalid_tickers.add(t212_ticker)
                    notify(
                        f"Trading212-Bot: Ticker {t212_ticker} existiert nicht",
                        "Wird bis zum Neustart uebersprungen. Richtigen Ticker mit 'python check_tickers.py' suchen und in watchlist.json eintragen.",
                        enabled=settings.get("desktop_notifications_enabled", True),
                    )
                    continue
                notify(
                    f"Trading212-Bot: API-Fehler bei {t212_ticker}",
                    str(exc),
                    enabled=settings.get("desktop_notifications_enabled", True),
                )

        # Dashboard-Stand nach der Verarbeitung aktualisieren: der Snapshot oben stammt vom
        # Tick-Anfang, Kaeufe/Verkaeufe dieses Ticks waeren sonst bis zum naechsten Tick
        # (poll_interval_seconds) unsichtbar.
        self._refresh_account_state()

    def _tick_ohne_kontostand(self, settings: dict) -> None:
        """Trading 212 zeigt gerade keinen brauchbaren Kontostand. Gekauft wird dann nichts, aber die Stops offener Swing-Trades prueft der
        Bot trotzdem: Dafuer reicht das Depot. Wirft nie, der Aufrufer meldet schon den fehlenden Kontostand."""
        try:
            trades = [t for t in self.journal.get_all_open_trades() if not ist_etf_trade(t)]
            if not trades or str(settings.get("strategy_mode", "intraday")) not in ("swing", "etf"):
                return
            positions = self.client.get_portfolio()
            if self._stop_event.is_set() or not self._konto_passt():
                return
            self._reconcile_journal(positions, settings, investiert=math.inf)      # unbekannt: Ein leeres Depot ist dann kein Beweis
            self._swing_offene_verwalten(settings, positions, self._watchlist_lesen(settings))
        except Exception:
            logger.warning("Ohne Kontostand liessen sich auch die Stops nicht pruefen, es schuetzt der Stop im Markt.", exc_info=True)

    def _konto_lesen(self, datei) -> tuple[str, dict]:
        """Inhalt von data/konto.json. Virenscanner, Backup oder ein voller Datentraeger koennen sie unlesbar machen, oft nur fuer einen Moment. Dann
        gilt, was dieser Prozess zuletzt darin gelesen hat, sonst die Kopie daneben (konto.json.bak). Zaehlte sie sofort als kaputt, entschiede
        das Depot (siehe _konto_passt), und haelt ein Mensch im anderen Konto denselben Titel, passte es scheinbar.
        Fehlt sie, hat ein Mensch sie geloescht: Dann gilt beides nicht mehr."""
        zustand, inhalt = state_file.lesen(datei)
        if zustand != state_file.FEHLT and not inhalt.get("konto"):
            zustand, inhalt = state_file.KAPUTT, self._konto_zuletzt or state_file.lesen(state_file.sicherung(datei))[1]
        self._konto_zuletzt = inhalt if inhalt.get("konto") else {}
        return zustand, self._konto_zuletzt

    def _konto_schreiben(self, datei, inhalt: dict) -> None:
        try:
            for ziel in (datei, state_file.sicherung(datei)):
                state_file.schreiben(ziel, inhalt, mit_sicherung=False)
            self._konto_zuletzt = inhalt
        except Exception:
            logger.warning("data/konto.json nicht schreibbar, naechster Versuch im naechsten Durchlauf.", exc_info=True)

    def _konto_passt(self, not_aus: bool = False) -> Optional[bool]:
        """Gehoeren Journal, Stops und Zustand in data/ zu dem Konto, dessen Schluessel in der .env stehen? Nach einem Wechsel im selben
        Ordner (erst Uebungskonto, dann echtes Geld) hielte der Bot Stuecke eines Menschen fuer seine und wuerde sie verkaufen. In
        data/konto.json stehen nur Fingerabdruecke, nie die Kontonummer oder der Schluessel.
        Ein Schluessel gehoert immer zu genau einem Konto: Ist es noch derselbe, passt es, ohne nachzufragen. Bei einem neuen entscheidet
        die Kontonummer.
        None = nicht pruefbar, weil Trading 212 zu einem neuen Schluessel die Nummer nicht nennt. Dann laesst der Bot den Durchlauf aus und
        fragt im naechsten wieder, und auch der Kill-Switch verkauft nichts: Eine einzige Stoerung reichte sonst, um im falschen Konto zu
        handeln. Einmal bekannt, gilt die Nummer bis zum Programmende.
        Ohne die Datei (erster Start, oder ein Mensch hat sie geloescht) gehoert data/ zu dem Konto, dessen Schluessel gerade gelten.
        Sind sie und ihre Kopie unlesbar, entscheidet das Depot: Liegt dort nichts von dem, was im Journal offen ist, gilt es als anderes Konto,
        bis ein Mensch nachgesehen und die Datei geloescht hat. Wirft, wenn dann auch das Depot nicht abrufbar ist.
        not_aus: Der Kill-Switch verkauft nur dann nicht, wenn etwas gegen dieses Konto spricht: ein anderes Konto oder ein anderer Schluessel in der
        Datei, oder ein Depot ohne alles, was im Journal steht. Eine Stoerung allein haelt ihn nicht auf. Er schreibt die Datei auch nicht."""
        if self.dry_run:
            return True
        datei = JOURNAL_DB_FILE.parent / "konto.json"
        zustand, inhalt = self._konto_lesen(datei)
        bekannt, schluessel = inhalt.get("konto"), inhalt.get("schluessel")
        if bekannt and schluessel == self.client.schluessel:
            # Auch die Kopie muss stimmen. Fehlt sie oder ist sie alt, hilft sie nicht, wenn konto.json einmal kaputtgeht.
            if not not_aus and (zustand == state_file.KAPUTT or state_file.lesen(state_file.sicherung(datei))[1] != inhalt):
                self._konto_schreiben(datei, inhalt)
            return True
        try:
            if self._konto is None:
                nummer = self.client.get_account_info().get("id")
                if nummer:
                    self._konto = hashlib.sha256(f"{self.client.server}|{nummer}".encode()).hexdigest()[:16]
        except Exception:
            logger.warning("Trading 212 nennt keine Kontonummer.", exc_info=True)
        if bekannt and self._konto is not None:
            if bekannt != self._konto:
                return False
        elif zustand != state_file.FEHLT:
            if not_aus and bekannt and not schluessel:      # von vor PR #35: Dass jemand den Schluessel gewechselt hat, steht nirgends
                return True
            if self._konto is None and (bekannt or not not_aus):
                logger.warning("Schluessel unbekannt und keine Kontonummer: Nicht pruefbar, ob data/ zu diesem Konto gehoert.")
                return None
            try:
                offen, depot = {t["ticker"] for t in self.journal.get_all_open_trades()}, {p.ticker for p in self.client.get_portfolio()}
            except Exception:
                if not not_aus:
                    raise
                logger.warning("Kill-Switch: data/konto.json ist unlesbar, und Journal oder Depot antworten nicht. Er verkauft trotzdem.", exc_info=True)
                return True
            if offen and not offen & depot and (depot or not not_aus):      # ganz leer: vielleicht nur ein Aussetzer, und zu verlieren gibt es dort nichts
                logger.error("data/konto.json ist unlesbar, und vom Journal liegt nichts im Depot: Es gilt als anderes Konto.")
                return False
            logger.warning("data/konto.json war unlesbar und wird neu angelegt. Das Depot passt zum Journal.")
        if self._konto and not not_aus:
            self._konto_schreiben(datei, {"konto": self._konto, "schluessel": self.client.schluessel})
        return True

    @staticmethod
    def _equity_guard_lesen(path) -> Optional[dict]:
        """Gespeicherter Stand des Not-Aus. Ohne Datei (erster Start oder freigegeben): leerer Stand.
        None = Datei ist da, aber leer, halb oder unsinnig."""
        zustand, st = state_file.lesen(path)
        if zustand == state_file.KAPUTT:
            return None
        try:
            return {**st, "peak": float(st.get("peak") or 0.0), "halted": bool(st.get("halted", False)),
                    "ts": int(st.get("ts") or 0)}
        except (TypeError, ValueError):
            return None

    def _etf_modus(self):
        """Verwalter des ETF-Modus. Der Import steht hier, weil app/etf_modus.py selbst dieses Modul benutzt.
        Mit eigener Sperre: Fragen zwei Threads zugleich zum ersten Mal, gaebe es sonst zwei, und einer kennt die Order des anderen nicht."""
        with self._etf_sperre:
            if self._etf is None:
                from app.etf_modus import EtfModus
                self._etf = EtfModus(self)
            return self._etf

    def _etf_bestand_warnung(self, settings: dict, positions: list) -> None:
        """Der Bot laeuft in einem anderen Modus, haelt aber noch ETF-Anteile (oder eine ETF-Order ist noch ungeklaert):
        Gehandelt wird damit nichts mehr. Einmal am Tag melden. Offene Orders und Verkaeufe von Hand traegt er weiter ein."""
        if not (any(ist_etf_trade(t) for t in self.journal.get_all_open_trades()) or self._etf_modus().offene_order_text()):
            return
        try:
            self._etf_modus().nebenbei(settings, positions)
        except Exception:      # darf den eigentlichen Modus und seine Stops nie aufhalten
            logger.exception("ETF-Anteile: Abgleich mit dem Broker gescheitert, naechster Versuch im naechsten Durchlauf.")
        if self._etf_warnung == self._today_str():
            return
        self._etf_warnung = self._today_str()
        logger.warning("ETF-Anteile im Journal, aber strategy_mode ist nicht 'etf': Sie werden nicht verwaltet.")
        notify("Trading212-Bot: ETF-Anteile ohne Verwaltung", "strategy_mode steht nicht auf „etf“. Die ETF-Anteile bleiben "
               "liegen, bis der Modus zurückgestellt oder von Hand verkauft wird.",
               enabled=settings.get("desktop_notifications_enabled", True))

    def _equity_kill_halt(self, equity: float, settings: dict) -> bool:
        """Not-Aus: faellt das Eigenkapital um `equity_kill_pct` % unter sein bisheriges Hoch, gibt es KEINE neuen
        Einstiege mehr (offene Positionen werden weiter verwaltet). Der Zustand steht in data/equity_guard.json und
        gilt auch nach einem Neustart. Ist die Datei unlesbar, bleibt es im Zweifel gesperrt.
        Hoch und Ausloesen brauchen zwei Durchlaeufe in Folge: Ein einzelner falscher Kontowert (kurz nach einem Kauf ist das Bargeld evtl.
        schon weg und die Position noch nicht dabei) haelt nur diesen einen Durchlauf auf.
        Freigabe: Datei loeschen, dann zaehlt das Hoch ab dem heutigen Stand neu. Nur "halted" auf false zu setzen
        reicht nicht, solange das Konto noch unter der Grenze liegt."""
        pct = float(settings.get("equity_kill_pct", 0.0) or 0.0)
        if pct <= 0 or equity <= 0:
            return False
        path = JOURNAL_DB_FILE.parent / "equity_guard.json"
        st = self._equity_guard_ram or self._equity_guard_lesen(path)
        kaputt = st is None
        if kaputt:
            st = self._equity_guard_lesen(state_file.sicherung(path)) or {"peak": 0.0, "ts": 0}
            st.update(halted=True, grund="Datei war unlesbar, Sperre zur Sicherheit")
            logger.error("NOT-AUS: equity_guard.json ist unlesbar - zur Sicherheit keine neuen Einstiege.")
            self._notify_selten("not-aus", "Trading212-Bot: Not-Aus-Datei unlesbar",
                                "Zur Sicherheit kauft der Bot nichts Neues, offene Positionen verwaltet er weiter. "
                                "Nach der Prüfung data/equity_guard.json löschen.", settings, 0.0)
        vorher, self._equity_vorher = self._equity_vorher, equity
        peak = max(st["peak"], min(equity, vorher or 0.0)) or equity
        halted, grund, grenze = st["halted"], st.get("grund"), peak * (1 - pct / 100.0)
        nur_einmal = not halted and equity < grenze and not (vorher and vorher < grenze)
        if nur_einmal:
            logger.warning("Eigenkapital %.2f liegt mehr als %.0f %% unter dem Hoch %.2f. Zeigt das auch der naechste Durchlauf, gilt der "
                           "Not-Aus.", equity, pct, peak)
        elif not halted and equity < grenze:
            halted, grund = True, f"Konto mehr als {pct:g} % unter dem Hoch"
            logger.warning("NOT-AUS: Eigenkapital %.2f liegt mehr als %.0f %% unter dem Hoch %.2f - keine neuen Einstiege.",
                           equity, pct, peak)
            self._notify_selten("not-aus", "Trading212-Bot: NOT-AUS", f"Eigenkapital {equity:.2f} (Hoch {peak:.2f}, -{pct:.0f} %). Keine "
                                "neuen Einstiege. Wurde Geld abgehoben? Freigabe: data/equity_guard.json löschen.", settings, 0.0)
        elif halted and not kaputt:      # auch nach einem Neustart: Sonst wundert sich niemand, dass der Bot nie wieder kauft
            self._notify_selten("not-aus", "Trading212-Bot: Not-Aus gilt weiter", f"{grund or 'Grund unbekannt'}. Keine neuen Einstiege, offene "
                                "Positionen verwaltet der Bot. Freigabe: data/equity_guard.json löschen.", settings, 24 * 3600)
        new = {"peak": round(peak, 2), "halted": halted, "last_equity": round(equity, 2)}
        if halted and grund:
            new["grund"] = grund
        now_ts = int(time.time())
        new["ts"] = now_ts if now_ts - st["ts"] > 600 else st["ts"]      # Herzschlag fuer den Tagesbericht
        if kaputt or new != {k: st.get(k) for k in new}:
            try:
                state_file.schreiben(path, new)
                self._equity_guard_ram = None
            except Exception:
                if self._equity_guard_ram is None:
                    logger.exception("equity_guard.json nicht schreibbar - der Not-Aus gilt nur bis zum Neustart.")
                self._equity_guard_ram = new
        return halted or nur_einmal

    def _refresh_account_state(self) -> None:
        """Holt Cash und Portfolio frisch von Trading212 und schreibt sie in den Dashboard-State.
        Fehler hier duerfen den Handelszyklus nie stoeren."""
        try:
            cash = self.client.get_account_cash()
            positions = self.client.get_portfolio()
            self.state.update(
                account_cash={"free": cash.free, "total": cash.total, "invested": cash.invested, "ppl": cash.ppl},
                positions=[{"ticker": p.ticker, "quantity": p.quantity, "average_price": p.average_price,
                            "current_price": p.current_price, "ppl": p.ppl} for p in positions],
            )
        except Exception as exc:  # bewusst breit: reine Anzeige-Aktualisierung
            logger.debug("Dashboard-State-Refresh fehlgeschlagen: %s", exc)

    def _should_flatten_now(self, settings: dict, market: str = _DEFAULT_MARKET) -> bool:
        """Prueft, ob wir uns im Zwangs-Exit-Fenster vor Boersenschluss befinden - je nach
        `market` des Watchlist-Eintrags (siehe _MARKET_SCHEDULES). Unbekannte/fehlende
        Markt-Kennung faellt sicherheitshalber auf den US-Zeitplan zurueck."""
        minutes = int(settings.get("flatten_minutes_before_close", 0))
        schedule = _MARKET_SCHEDULES.get(market) or _MARKET_SCHEDULES[_DEFAULT_MARKET]
        tz = schedule["timezone"]
        if minutes <= 0 or tz is None:
            return False
        now_local = datetime.now(tz)
        close_minutes_today = schedule["close_hour"] * 60 + schedule["close_minute"]
        now_minutes = now_local.hour * 60 + now_local.minute
        return (close_minutes_today - now_minutes) <= minutes and now_local.weekday() < 5 and now_minutes < close_minutes_today

    def _process_symbol(self, *, yf_symbol: str, t212_ticker: str, settings: dict,
                         strategy: Strategy, positions_by_ticker: dict, trading_paused: bool,
                         open_trades_count: int, equity: float, free_cash: float,
                         flatten_now: bool) -> None:
        timeout_seconds = int(settings.get("market_data_timeout_seconds", DEFAULT_FETCH_TIMEOUT_SECONDS))
        df = fetch_candles(yf_symbol, settings["timeframe"], settings.get("lookback_period"),
                            timeout_seconds=timeout_seconds)
        # Boerse geschlossen (Wochenende, Nacht, Feiertag) oder Datenfeed haengt: der letzte Kurs ist alt.
        # Dann weder kaufen noch Stops auswerten - bei geschlossener Boerse ist ohnehin kein Handel moeglich.
        max_age = float(settings.get("max_data_age_minutes", 30))
        age_min = None
        if len(df) > 0:
            _ts = df.index[-1]
            _now = pd.Timestamp.now(tz=_ts.tz) if _ts.tzinfo else pd.Timestamp.now()
            age_min = (_now - _ts).total_seconds() / 60.0
            self._data_age[t212_ticker] = age_min
        if max_age > 0 and len(df) > 0:
            last_ts = df.index[-1]
            now_ts = pd.Timestamp.now(tz=last_ts.tz) if last_ts.tzinfo else pd.Timestamp.now()
            age_min = (now_ts - last_ts).total_seconds() / 60.0
            if age_min > max_age:
                self.state.set_signal(t212_ticker, "SKIP",
                                      f"Boerse geschlossen oder Kursdaten veraltet (letzte Kerze vor {age_min:.0f} Min.)",
                                      0.0, {})
                return None
        df = add_all_indicators(df, settings)
        current_price = float(df["close"].iloc[-1])
        current_atr = float(df["atr"].iloc[-1]) if "atr" in df else None
        swing_low = None
        if settings.get("structure_stop_enabled", False):
            swing_low = last_swing_low(
                df,
                pivot_window=int(settings.get("market_structure_pivot_window", 2)),
                lookback=int(settings.get("market_structure_lookback", 40)),
            )

        open_trade = self.journal.get_open_trade_for_ticker(t212_ticker)
        if open_trade is not None:
            open_trade = dict(open_trade)  # mutable Kopie, damit wir den Trailing-Stop lokal nachziehen können
        has_open_position = open_trade is not None

        # Yahoo-Kurse sind fuer Xetra ~15 Min. verzoegert. Fuer offene Positionen nutzt der Bot daher den
        # aktuellen Kurs des Brokers (Trading212) fuer Stop/Ziel/Trailing/Ausstieg - die Strategie-Signale
        # kommen weiter aus den Kerzen.
        signal_price_delayed = current_price
        if has_open_position:
            _pos = positions_by_ticker.get(t212_ticker)
            _live = float(getattr(_pos, "current_price", 0.0) or 0.0) if _pos is not None else 0.0
            if _live > 0:
                current_price = _live
            try:
                self.journal.update_extremes(open_trade["id"], current_price)
            except Exception:
                logger.debug("update_extremes fehlgeschlagen", exc_info=True)

        # 1) Zwangs-Ausstieg vor Börsenschluss (Daytrading -> keine Übernacht-Positionen)
        if flatten_now and has_open_position:
            self._exit_position(open_trade, t212_ticker, current_price, "Zwangs-Exit vor Börsenschluss (Daytrading-Regel)", settings,
                                signal_price=signal_price_delayed)
            return

        # 2) Trailing-Stop nachziehen (sichert Gewinne ab, bevor SL/TP geprüft wird)
        if has_open_position and settings.get("trailing_stop_enabled", True):
            new_stop = self.risk_manager.compute_trailing_stop(
                entry_price=open_trade["entry_price"], current_price=current_price,
                current_stop=open_trade["stop_loss"], atr_value=current_atr,
                initial_stop_loss=open_trade["initial_stop_loss"],
            )
            if new_stop > open_trade["stop_loss"]:
                self.journal.update_stop_loss(open_trade["id"], new_stop)
                logger.info("Trailing-Stop für %s nachgezogen: %.4f -> %.4f", t212_ticker, open_trade["stop_loss"], new_stop)
                open_trade["stop_loss"] = new_stop

        # 3) Stop-Loss / Take-Profit hat Vorrang vor jedem Strategiesignal
        if has_open_position:
            sl = open_trade["stop_loss"]
            tp = open_trade["take_profit"]
            if sl and current_price <= sl:
                self._exit_position(open_trade, t212_ticker, current_price, f"Stop-Loss ausgelöst ({sl:.4f})", settings,
                                    signal_price=signal_price_delayed)
                return
            if tp and current_price >= tp:
                self._exit_position(open_trade, t212_ticker, current_price, f"Take-Profit erreicht ({tp:.4f})", settings,
                                    signal_price=signal_price_delayed)
                return

        # 4) Strategiesignal auswerten
        signal = strategy.generate_signal(df, has_open_position=has_open_position)
        self.state.set_signal(t212_ticker, signal.action.value, signal.reason, signal.price, signal.indicators)

        if signal.action == SignalAction.SELL and has_open_position:
            self._exit_position(open_trade, t212_ticker, current_price, signal.reason, settings,
                                signal_price=signal_price_delayed)
            return

        if signal.action == SignalAction.BUY and not has_open_position:
            if trading_paused:
                # Vorher komplett stillschweigend ignoriert -> jetzt sichtbar loggen,
                # damit ein "verpasstes" Signal nachvollziehbar bleibt.
                logger.info(
                    "BUY-Signal für %s vorhanden, aber Trading pausiert (daily_limit_hit=%s, manuell pausiert=%s) "
                    "-> kein Einstieg. Grund: %s",
                    t212_ticker, self.risk_manager.daily_limit_hit, self._pause_event.is_set(), signal.reason,
                )
                return
            if flatten_now:
                # Kein Neueinstieg mehr innerhalb des Zwangs-Exit-Fensters vor Börsenschluss:
                # sonst wuerde die Position beim naechsten Tick (Poll-Intervall) sofort wieder
                # per Zwangs-Exit geschlossen, ohne jede Chance auf Entwicklung - nur Spread-Verlust.
                logger.info(
                    "BUY-Signal für %s vorhanden, aber innerhalb Zwangs-Exit-Fenster vor Börsenschluss "
                    "-> kein Einstieg. Grund: %s",
                    t212_ticker, signal.reason,
                )
                return
            if open_trades_count >= settings["max_open_positions"]:
                logger.info("Max. Anzahl offener Positionen erreicht, ignoriere BUY-Signal für %s", t212_ticker)
                return
            return self._enter_position(yf_symbol, t212_ticker, current_price, current_atr, equity, free_cash, signal.reason, settings,
                                        swing_low=swing_low)
        return 0.0

    @_einzeln
    def _enter_position(self, yf_symbol: str, t212_ticker: str, price: float, atr_value: Optional[float],
                         equity: float, free_cash: float, reason: str, settings: dict,
                         swing_low: Optional[float] = None) -> None:
        if time.time() < self._no_fill_until.get(t212_ticker, 0.0):
            return  # kuerzlich nicht ausgefuehrte Limit-Order: nicht jede Minute neu versuchen
        try:
            quantity_step = self.client.get_min_trade_quantity(t212_ticker)
        except Exception:
            logger.warning(
                "Konnte Mengen-Schrittgroesse fuer %s nicht ermitteln, nutze sicheren Fallback 1.0 "
                "(ganze Stueck - vermeidet 'quantity-precision-mismatch').",
                t212_ticker, exc_info=True,
            )
            quantity_step = 1.0

        round_trip_fee_pct = self._round_trip_fee_pct(t212_ticker, settings)
        # Gebuehrenbewusster Mindest-Stopabstand (nur Struktur-Stop): Ziel = rr x Stopabstand muss
        # die Rundtrip-Kosten x Sicherheitsfaktor decken, sonst wuerde der Fee-Check unten den
        # Einstieg verwerfen. 2% Aufschlag gegen Rundungsfehler.
        min_stop_pct = None
        if round_trip_fee_pct > 0 and settings.get("structure_stop_enabled", False):
            rr = max(settings.get("structure_target_rr", 2.0), 0.1)
            min_stop_pct = round_trip_fee_pct * settings.get("fee_safety_multiplier", 3.0) / rr * 1.02

        sizing = self.risk_manager.calculate_position_size(
            equity=equity, free_cash=free_cash, entry_price=price, atr_value=atr_value,
            quantity_step=quantity_step, swing_low=swing_low, min_stop_pct=min_stop_pct,
        )
        if sizing.quantity <= 0:
            logger.info("Positionsgröße für %s <= 0 (zu wenig Cash oder Risiko-Setting), kein Einstieg.", t212_ticker)
            return

        if round_trip_fee_pct > 0:
            tp_pct = ((sizing.take_profit_price / price) - 1) * 100 if price else 0.0
            fee_safety_multiplier = settings.get("fee_safety_multiplier", 3.0)
            min_required_tp_pct = round_trip_fee_pct * fee_safety_multiplier
            if tp_pct < min_required_tp_pct:
                logger.info(
                    "Kein Einstieg bei %s: Take-Profit-Ziel (%.3f%%) deckt die geschaetzten Rundtrip-Kosten "
                    "nicht ausreichend (%.3f%% FX-Gebühr x %.1f Sicherheitsfaktor = %.3f%% erforderlich). "
                    "Signal-Grund: %s",
                    t212_ticker, tp_pct, round_trip_fee_pct, fee_safety_multiplier, min_required_tp_pct, reason,
                )
                return

        eintrag = dict(ticker=t212_ticker, yf_symbol=yf_symbol, entry_reason=f"{reason} | {sizing.reason}",
                       stop_loss=sizing.stop_loss_price, take_profit=sizing.take_profit_price, initial_stop_loss=sizing.stop_loss_price,
                       signal_price=price, atr_at_entry=atr_value, data_age_min=self._data_age.get(t212_ticker),
                       entry_time=self._kaufzeit())
        filled = self._buy(t212_ticker, sizing.quantity, price, settings, plan=eintrag)
        if filled is None:
            return
        order_id, fill_qty, fill_price, order_note = filled
        if fill_qty != sizing.quantity:
            logger.warning("%s: nur %.4f von %.4f Stk ausgefuehrt.", t212_ticker, fill_qty, sizing.quantity)

        take_profit = self._rebase_target(price, fill_price, sizing.stop_loss_price, sizing.take_profit_price)
        self._kauf_ins_journal(settings, **{**eintrag, "quantity": fill_qty, "entry_price": fill_price, "take_profit": take_profit,
                                            "entry_reason": f"{eintrag['entry_reason']} | {order_note}", "t212_entry_order_id": order_id})
        logger.info("BUY %s x%.4f @ %.4f (Signal %.4f, SL=%.4f, TP=%.4f) dry_run=%s",
                    t212_ticker, fill_qty, fill_price, price, sizing.stop_loss_price, take_profit, self.dry_run)
        notify(
            f"Trading212-Bot: Kauf {t212_ticker}",
            f"{fill_qty:g} Stk @ {fill_price:.2f} | SL {sizing.stop_loss_price:.2f} | TP {take_profit:.2f}",
            enabled=settings.get("desktop_notifications_enabled", True),
        )
        return fill_qty * fill_price

    def _buy(self, t212_ticker: str, quantity: float, price: float, settings: dict, plan: Optional[dict] = None):
        """Kauft und gibt (order_id, menge, fill_preis, notiz) zurueck - oder None, wenn nichts gekauft wurde.
        'limit': Preisobergrenze = Signalpreis + entry_limit_buffer_pct. Wird nicht in
        entry_fill_timeout_seconds ausgefuehrt (Kurs schon davongelaufen), wird storniert -> kein Einstieg.
        Lehnt der Broker die Limit-Order ab, folgt eine Marktorder. Fill-Preis = echter Durchschnittskurs.
        Gekauft ist erst, was im Depot oder als ausgefuehrt in der Order-Historie steht. Das gilt auch fuer Marktorders.
        Ist unklar, ob beim Broker etwas gekauft wurde (OrderStatusUnknownError), wird NICHTS nachgekauft und
        alle neuen Einstiege ruhen, bis das geklaert ist (siehe _order_status_unknown und _kauf_nachsehen).
        `plan` = Felder fuer den Journal-Eintrag (Stop, Ziel, Grund ...). Damit kann der Kauf nach einem Absturz nachgetragen
        werden. WICHTIG: Kommt ein Kauf zurueck, muss der Aufrufer ihn mit _kauf_ins_journal eintragen, sonst bleibt gesperrt."""
        if self.dry_run:
            return None, quantity, price, "dry_run"
        if quantity * price * ((plan or {}).get("fx_rate") or 1.0) < self._MINDESTWERT:
            logger.info("Kein Kauf %s x%.6f, das ist weniger als der Mindestwert von 1 Euro je Order.", t212_ticker, quantity)
            return None
        if self._order_unklar_lesen() is not None:
            return None   # auch innerhalb desselben Durchlaufs: nach einem unklaren oder stornierten Kauf kein weiterer Kauf
        if self.broker_stops.record(t212_ticker) and not self.broker_stops.cancel(t212_ticker) and self.broker_stops.record(t212_ticker):
            logger.warning("Kauf %s: Der Stop eines frueheren Trades liegt noch im Markt - jetzt kein Kauf.", t212_ticker)
            return None
        if not self._depot_frei(t212_ticker, settings) or not self._kauf_vormerken(t212_ticker, quantity, plan, settings):
            return None
        self.broker_stops.geklaert(t212_ticker)      # gehoerte zu einem frueheren Trade
        try:
            gekauft = self._buy_inner(t212_ticker, quantity, price, settings)
        except OrderStatusUnknownError as exc:
            self._order_status_unknown(t212_ticker, exc, settings)
            return None
        except OrderNotSentError as exc:
            # Sicher nichts beim Broker: kein Kauf, keine Sperre. Der naechste Durchlauf prueft das Signal neu.
            self._kaufsperre_loesen()
            logger.warning("Kauf %s nicht gesendet (%s). Naechster Versuch im naechsten Durchlauf.", t212_ticker, exc)
            return None
        except Trading212ApiError:
            self._kaufsperre_loesen()              # vom Broker eindeutig abgelehnt: nichts gekauft
            raise
        except Exception as exc:                   # Programmfehler irgendwo nach dem Senden: Ausgang unklar
            logger.exception("Kauf %s: unerwarteter Fehler", t212_ticker)
            self._order_status_unknown(t212_ticker, exc, settings)
            return None
        if gekauft is None:
            # Storniert. Laut API-Doku ist ein Storno nicht garantiert: Die Order kann im selben Moment noch ausgefuehrt
            # werden. Deshalb bleibt gesperrt, bis _kauf_nachsehen im naechsten Durchlauf nachgesehen hat.
            self._kaufsperre_aendern(storniert=time.time())
        return gekauft

    # -- Kaufsperre ------------------------------------------------------------------------
    # Grund (Entscheidung Dilara 2026-12-18): Nach einem Kauf mit unbekanntem Ausgang liegt beim Broker vielleicht
    # eine Position, von der das Journal nichts weiss und die keinen Stop hat. Erlaubt ist hoechstens 1 Position.
    # Deshalb ruhen dann ALLE neuen Einstiege. Offene Trades werden weiter verwaltet.
    # Die Sperre steht in data/order_unklar.json und gilt deshalb auch nach einem Neustart. Sie wird VOR jedem Kauf
    # geschrieben (_kauf_vormerken). So geht ein Kauf auch dann nicht verloren, wenn der Bot mittendrin abstuerzt.
    # Der Bot loest sie nur in zwei Faellen selbst: Der Kauf steht im Journal, oder es wurde sicher nichts gekauft.
    # In allen anderen Faellen loest sie ein Mensch: nachsehen, dann Datei loeschen (oder "gesperrt" auf false setzen).
    @staticmethod
    def _order_unklar_datei():
        return JOURNAL_DB_FILE.parent / "order_unklar.json"

    def _order_unklar_lesen(self) -> Optional[dict]:
        """Aktive Sperre oder None. Ist die Datei da, aber unlesbar, gilt die Sperre (im Zweifel nicht kaufen)."""
        path = self._order_unklar_datei()
        try:
            if path.exists():
                info = json.loads(path.read_text(encoding="utf-8-sig"))      # manche Windows-Editoren setzen ein Zeichen (BOM) davor
                if isinstance(info, dict) and info.get("gesperrt") is False:
                    self._order_unklar_ram = None      # vom Menschen freigegeben
                    return None
                return info if isinstance(info, dict) else {"ticker": "?", "grund": "Datei unlesbar"}
        except Exception:
            logger.warning("order_unklar.json nicht lesbar - Sperre gilt.", exc_info=True)
            return {"ticker": "?", "grund": "Datei unlesbar"}
        if self._order_unklar_ram is not None and self._order_unklar_ram.get("gespeichert"):
            self._order_unklar_ram = None              # Datei wurde geloescht = freigegeben
        return self._order_unklar_ram                  # nur noch gesetzt, wenn die Datei nie geschrieben werden konnte (siehe _order_unklar_sperre)

    def _order_unklar_schreiben(self, info: dict) -> bool:
        """Speichert die Sperre. False = nur im Speicher (Datei nicht schreibbar), dann gilt sie bis zum Neustart."""
        self._order_unklar_ram = dict(info)
        try:
            state_file.schreiben(self._order_unklar_datei(), info, mit_sicherung=False)
        except Exception:
            logger.exception("order_unklar.json nicht schreibbar.")
            return False
        self._order_unklar_ram["gespeichert"] = True
        return True

    def _kaufsperre_setzen(self, t212_ticker: str, grund: str, art: str = "kauf_unklar", kauf: Optional[dict] = None) -> bool:
        """Sperrt alle neuen Einstiege, auch nach einem Neustart. False = nicht dauerhaft gespeichert.
        art: "kauf_unklar", "bestand" (beim Broker liegt mehr, als das Journal kennt) oder "etf" (siehe app/etf_modus.py).
        kauf: der vorgemerkte Kauf (siehe _kauf_vormerken), damit _kauf_nachsehen ihn spaeter klaeren kann."""
        self._order_unklar_erinnert = time.time()
        info = {"gesperrt": True, "art": art, "ticker": t212_ticker, "grund": grund[:500],
                "zeit": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        return self._order_unklar_schreiben({**info, "kauf": kauf} if kauf else info)

    def _kaufsperre_aendern(self, **felder) -> None:
        """Merkt sich mehr zum vorgemerkten Kauf (Order-ID, Zeitpunkt des Stornos). Die Sperre selbst bleibt."""
        info = self._order_unklar_lesen()
        if info and isinstance(info.get("kauf"), dict):
            self._order_unklar_schreiben({**info, "kauf": {**info["kauf"], **felder}})

    def _kaufsperre_loesen(self) -> None:
        """Der Kauf steht im Journal, oder es wurde sicher nichts gekauft."""
        self._order_unklar_ram = None
        try:
            state_file.loeschen(self._order_unklar_datei())
        except OSError:      # z. B. in einem Editor offen: naechster Versuch in _kauf_nachsehen
            logger.warning("order_unklar.json nicht loeschbar - Einstiege bleiben gesperrt.", exc_info=True)

    def _kauf_vormerken(self, t212_ticker: str, quantity: float, plan: Optional[dict], settings: dict) -> bool:
        """Schreibt die Sperre, BEVOR die Kauf-Order rausgeht. False = nicht speicherbar, dann darf nicht gekauft werden:
        Nach einem Absturz wuesste der Bot sonst nichts mehr von dem Kauf."""
        kauf = {"ts": time.time(), "menge": quantity, "order_id": None, "storniert": None, "plan": plan}
        if self._kaufsperre_setzen(t212_ticker, f"Kauf x{quantity:g} gestartet, Ergebnis steht noch nicht im Journal", kauf=kauf):
            self._order_unklar_erinnert = 0.0      # noch niemand benachrichtigt
            return True
        self._order_unklar_ram = None              # es ging nichts raus, also gibt es auch nichts zu sperren
        self._notify_selten("vormerken", "Trading212-Bot: Kauf nicht möglich",
                            f"{self._order_unklar_datei()} lässt sich nicht schreiben (Platte voll, keine Rechte, Datei "
                            f"woanders geöffnet?). Der Bot kauft nichts, bis das behoben ist.", settings, 6 * 3600)
        return False

    @staticmethod
    def _kaufzeit() -> str:
        """Als Kaufzeit zaehlt der Moment der Order, nicht der Eintrag ins Journal bis zu einer Minute spaeter: Verkauft ein Mensch die
        Stuecke dazwischen, sucht der Bot in der Historie sonst erst ab einem Zeitpunkt danach und findet es nie."""
        return datetime.now(timezone.utc).isoformat()

    def _kauf_ins_journal(self, settings: dict, **eintrag) -> bool:
        """Traegt einen Kauf ein und loest erst DANACH die Sperre. Wurde nur ein Teil gekauft, bleibt sie noch, bis
        _kauf_nachsehen den Rest geklaert hat. False = Journal nicht beschreibbar (Datenbank gesperrt, Platte voll).
        Dann bleibt gesperrt, und _kauf_nachsehen holt den Eintrag im naechsten Durchlauf nach."""
        try:
            self.journal.log_entry(**eintrag)
        except Exception as exc:
            logger.exception("Kauf %s ausgefuehrt, aber nicht ins Journal eingetragen.", eintrag["ticker"])
            self._order_unklar_erinnert = time.time()
            self._notify_selten("journal", "Trading212-Bot: Journal nicht beschreibbar",
                                f"{eintrag['ticker']} ist gekauft, steht aber noch nicht im Journal ({exc}). Der Bot holt das "
                                f"nach, sobald es geht, und kauft bis dahin nichts Neues.", settings)
            return False
        kauf = (self._order_unklar_lesen() or {}).get("kauf") or {}
        if not self.dry_run and not kauf.get("rest"):
            self._kaufsperre_loesen()
        return True

    @_einzeln
    def _kauf_nachsehen(self, positions: list, settings: dict) -> None:
        """Ist noch ein Kauf vorgemerkt? Dann wurde der Bot mitten im Kauf beendet, das Journal war gesperrt, die Order wurde
        gerade erst storniert oder nur teilweise ausgefuehrt, oder der Ausgang war unklar. Hier sieht der Bot nach, was
        daraus wurde. Was er nicht sicher erkennt, bleibt gesperrt, bis ein Mensch nachgesehen hat."""
        info = self._order_unklar_lesen()
        if self.dry_run or not info or not isinstance(info.get("kauf"), dict):
            return
        try:
            self._kauf_klaeren(info["ticker"], info["kauf"], positions, settings)
        except Exception:      # Netz weg, Journal gesperrt, Datei von Hand veraendert: naechster Durchlauf
            logger.warning("Vorgemerkter Kauf %s ist noch nicht geklaert.", info.get("ticker"), exc_info=True)

    def _kauf_klaeren(self, tk: str, kauf: dict, positions: list, settings: dict) -> None:
        oid, menge, ts = kauf.get("order_id"), float(kauf["menge"]), float(kauf["ts"])
        trade = self.journal.get_open_trade_for_ticker(tk)
        gebucht = sum(t["quantity"] for t in self.journal.get_trades(limit=50) if oid and str(t["t212_entry_order_id"]) == str(oid))
        if (trade is not None or gebucht) and not kauf.get("rest"):
            self._kaufsperre_loesen()      # steht schon im Journal (Absturz zwischen Eintrag und Freigabe)
            return

        # 1) Wartet die Order noch beim Broker, wird sie storniert. Was daraus wurde, zeigt der naechste Durchlauf.
        for o in self.client.get_open_orders() or []:
            if oid:
                unsere = str(o.get("id")) == str(oid)
            else:
                gesucht = {"ticker": tk, "quantity": menge, "limitPrice": kauf.get("limit")}
                unsere = Trading212Client._order_matches(o, str(o.get("type") or "").upper(), gesucht, ts - 120) == "yes"
            if unsere:
                self.client.cancel_order(str(o["id"]))
                self._kaufsperre_aendern(order_id=str(o["id"]), storniert=time.time())
                return

        # 2) Was sagt die Order-Historie? Ohne Order-ID (Absturz direkt nach dem Senden) zaehlen Titel, Menge und Zeit.
        geduld = 30.0
        try:
            ausgang = (order_ausgang(self.client, order_id=oid) if oid else
                       order_ausgang(self.client, ticker=tk, menge=menge, limit=kauf.get("limit"), seit=ts - 120, bis=ts + 600))
        except Exception:
            if not kauf.get("storniert"):
                raise
            logger.warning("Order-Historie nicht abrufbar, Storno %s wird am Bestand geprueft.", tk, exc_info=True)
            ausgang, geduld = None, 90.0      # nur das Depot kann es zeigen, und das kann eine Minute nachhinken
        da = next((p for p in positions if p.ticker == tk and p.quantity > 0), None)
        im_depot, im_journal = (da.quantity if da else 0.0), (trade["quantity"] if trade else 0.0)
        if ausgang is None:
            if kauf.get("laut_depot") and time.time() - ts < self.broker_stops.UNGEKLAERT_S:
                return                     # die Menge im Journal ist nur aus dem Depot geschaetzt: auf die Historie warten
            if kauf.get("storniert") and im_depot <= im_journal + 1e-4 and time.time() - float(kauf["storniert"]) >= geduld:
                self._kaufsperre_loesen()  # Storno bestaetigt, keine offene Order, auch jetzt nichts Neues im Depot
            return
        fehlt = ausgang.menge - gebucht
        if fehlt < -1e-4 and kauf.get("laut_depot") and trade is not None:
            self._kauf_berichtigen(trade, ausgang, trade["quantity"] + fehlt, settings)
        if fehlt <= 1e-4:
            if oid:                        # ohne Order-ID koennte das auch eine fruehere, stornierte Order gewesen sein
                self._kaufsperre_loesen()  # nichts (mehr) gekauft: storniert, abgelehnt oder schon eingetragen
            return
        if im_depot < (im_journal + fehlt) * 0.999:
            return                         # gekauft, aber noch nicht (ganz) im Depot zu sehen
        plan, stueck = kauf["plan"], im_journal + fehlt
        kurs = ((da.average_price if im_depot <= stueck * 1.001 else None)          # nur unsere Stuecke im Depot
                or self._extract_fill_price(ausgang.eintrag) or da.average_price)
        if trade is not None:
            self.journal.update_quantity(trade["id"], stueck, kurs)
            self._kaufsperre_loesen()
        else:
            self._kaufsperre_aendern(rest=False)
            ziel = self._rebase_target(plan["signal_price"], kurs, plan["stop_loss"], plan["take_profit"])
            if not self._kauf_ins_journal(settings, **{
                    **plan, "quantity": stueck, "entry_price": kurs, "take_profit": ziel,
                    "entry_reason": f"{plan['entry_reason']} | nach einer Unterbrechung nachgetragen",
                    "t212_entry_order_id": ausgang.order_id, "entry_time": datetime.fromtimestamp(ts, timezone.utc).isoformat()}):
                return
        logger.warning("Kauf %s nachgetragen: jetzt %g Stk @ %.4f im Journal.", tk, stueck, kurs)
        notify(f"Trading212-Bot: Kauf {tk} nachgetragen",
               f"{stueck:g} Stk @ {kurs:.2f} | Stop {plan['stop_loss']:.2f}. Der Bot war beim Kauf unterbrochen worden. "
               f"Der Kauf steht jetzt im Journal und wird normal verwaltet.",
               enabled=settings.get("desktop_notifications_enabled", True))

    def _kauf_berichtigen(self, trade: dict, ausgang: OrderAusgang, stueck: float, settings: dict) -> None:
        """Beim Kauf schwieg die Order-Historie, deshalb steht im Journal, was im Depot lag. Jetzt zeigt sie weniger: Im selben Moment hatte
        ein Mensch denselben Titel gekauft. Seine Stuecke muessen aus dem Journal, sonst verkauft der Bot sie irgendwann mit.
        stueck: So viele gehoeren wirklich dem Bot. 0 = seine Order hat gar nichts gekauft."""
        tk, vorher = trade["ticker"], trade["quantity"]
        if stueck > 1e-4:
            self.journal.update_quantity(trade["id"], stueck, self._extract_fill_price(ausgang.eintrag) or trade["entry_price"])
        else:
            stueck = 0.0
            self.broker_stops.cancel(tk)
            self.journal.log_exit(trade["id"], exit_price=trade["entry_price"], t212_exit_order_id=None,
                                  exit_reason="Abgleich: Die Order des Bots wurde nie ausgeführt, die Stücke hat ein Mensch gekauft")
        logger.warning("%s: laut Order-Historie hat der Bot %g Stueck gekauft, nicht %g. Journal berichtigt.", tk, stueck, vorher)
        notify(f"Trading212-Bot: Kauf {tk} berichtigt",
               f"Der Bot hat {stueck:g} Stück gekauft, nicht {vorher:g}. Die übrigen {vorher - stueck:g} hat im selben Moment jemand von Hand "
               f"gekauft, der Bot lässt sie liegen.", enabled=settings.get("desktop_notifications_enabled", True))

    def _kauf_nachrechnen(self, trade: dict, settings: dict) -> bool:
        """Dem Bot fehlen Stuecke. Steht im Journal mehr, als seine Order laut Historie gekauft hat? So kommt es dazu: Im selben Moment
        kauft ein Mensch denselben Titel, die Historie schweigt, und er gibt die Kaufsperre frei, bevor der Bot nachsehen konnte
        (_kauf_klaeren). True = Journal berichtigt."""
        oid = trade["t212_entry_order_id"]
        try:
            ausgang = order_ausgang(self.client, order_id=oid) if oid else None
        except Exception:
            logger.warning("Order-Historie nicht abrufbar, Kauf-Order %s.", oid, exc_info=True)
            return False
        kurs = self._extract_fill_price(ausgang.eintrag) if ausgang is not None else None
        if ausgang is None or (ausgang.menge and not 0.92 < (kurs or 0.0) / float(trade["entry_price"]) < 1.08):
            return False                      # noch nichts zu sehen, oder ein Aktiensplit dazwischen: Dann passen die Stueckzahlen nicht
        gebucht = sum(t["quantity"] for t in self.journal.get_trades(limit=50) if str(t["t212_entry_order_id"]) == str(oid))
        if gebucht - ausgang.menge <= 1e-4:
            return False
        self._kauf_berichtigen(trade, ausgang, trade["quantity"] - (gebucht - ausgang.menge), settings)
        return True

    def _order_status_unknown(self, t212_ticker: str, exc: Exception, settings: dict) -> None:
        """Kauf mit unklarem Ausgang: Sperre setzen, dauerhaft speichern, Mensch benachrichtigen."""
        alt = self._order_unklar_lesen() or {}
        kauf = alt.get("kauf") if alt.get("ticker") == t212_ticker else None
        if not self._kaufsperre_setzen(t212_ticker, str(exc), kauf=kauf):
            logger.error("Die Sperre gilt nur bis zum Neustart.")
        logger.error("Kauf %s: Ausgang unklar (%s). KEINE neuen Einstiege, bis das geklaert oder %s geloescht ist.",
                     t212_ticker, exc, self._order_unklar_datei())
        notify(f"Trading212-Bot: Kauf {t212_ticker} unklar - bitte prüfen",
               "Der Bot weiß nicht, ob gekauft wurde, und kauft bis zur Klärung nichts mehr. "
               + ("Erkennt er den Kauf später selbst, trägt er ihn nach und meldet das. " if kauf else "")
               + "Bitte in der App nachsehen: Eine Position oder Order dort steht NICHT im Journal und hat keinen Stop. "
                 "Danach data/order_unklar.json löschen.",
               enabled=settings.get("desktop_notifications_enabled", True))

    def _order_unklar_sperre(self, settings: dict, positions: list) -> bool:
        """True, solange die Kaufsperre gilt. Erinnert alle 6 Stunden und sagt dazu, ob beim Broker inzwischen eine
        Position in diesem Titel liegt."""
        info = self._order_unklar_lesen()
        if info is None:
            return False
        if self._order_unklar_ram is info:      # Die Platte war voll. Ohne Datei koennte niemand die Sperre freigeben: nachholen
            self._order_unklar_schreiben(info)
        kauf = info.get("kauf")
        if isinstance(kauf, dict) and not self._order_unklar_erinnert and time.time() - float(kauf.get("ts") or 0) < 300:
            return True      # gerade erst passiert: Meist klaert der Bot es im naechsten Durchlauf selbst
        if info.get("art") in ("bestand", "etf"):
            if time.time() - self._order_unklar_erinnert > 24 * 3600:
                self._order_unklar_erinnert = time.time()
                logger.warning("Einstiege gesperrt seit %s: %s", info.get("zeit", "?"), info.get("grund", ""))
                notify("Trading212-Bot: Einstiege gesperrt", info.get("grund", ""),
                       enabled=settings.get("desktop_notifications_enabled", True))
            return True
        if time.time() - self._order_unklar_erinnert > 6 * 3600:
            self._order_unklar_erinnert = time.time()
            tk = info.get("ticker", "?")
            fremd = (sum(p.quantity for p in positions if p.ticker == tk) - self._eigene_bestaende(settings).get(tk, 0.0)
                     - sum(abs(t["quantity"]) for t in self.journal.get_all_open_trades() if t["ticker"] == tk))
            lage = (f"Von {tk} ist erst ein Teil gekauft und im Journal, der Rest der Order lässt sich nicht stornieren."
                    if isinstance(kauf, dict) and kauf.get("rest")
                    else f"In {tk} liegen {fremd:g} Stück OHNE Eintrag im Journal und ohne Stop." if fremd > 1e-4
                    else f"In {tk} ist keine unbekannte Position zu sehen.")
            logger.warning("Einstiege gesperrt seit %s: Kauf %s unklar. %s Freigabe: %s loeschen.",
                           info.get("zeit", "?"), tk, lage, self._order_unklar_datei())
            notify("Trading212-Bot: Einstiege gesperrt", f"Kauf {tk} unklar. {lage} Bitte prüfen, dann data/order_unklar.json löschen.",
                   enabled=settings.get("desktop_notifications_enabled", True))
        return True

    # -- Bestand beim Broker gegen Journal ---------------------------------------------------
    # Liegt in einem Titel der Watchlist (im ETF-Modus auch im ETF) mehr, als das Journal kennt, hat der Bot einen Kauf verpasst,
    # oder ein Mensch hat von Hand gekauft. Beides kann der Bot nicht unterscheiden. Er kauft dann nichts Neues und verkauft
    # diese Stuecke auch nicht.
    # Ein Mensch kann sie als seine bestaetigen: data/eigene_bestaende.json, z. B. {"AAPL_US_EQ": 3.5}.
    # Danach zaehlt nur, was darueber hinausgeht. In einem Titel mit eigenen Stuecken kauft der Bot nichts dazu:
    # Er koennte sonst seine Stuecke und die des Menschen nicht mehr auseinanderhalten.
    def _eigene_bestaende(self, settings: dict) -> dict[str, float]:
        zustand, inhalt = state_file.lesen(JOURNAL_DB_FILE.parent / "eigene_bestaende.json")
        eigene = {tk: zahl(menge) for tk, menge in inhalt.items()}
        if zustand == state_file.KAPUTT or None in eigene.values():
            self._notify_selten("eigene_bestaende", "Trading212-Bot: eigene_bestaende.json unlesbar",
                                'Der Bot nimmt an, dass nichts davon bestätigt ist. Richtig sieht der Inhalt so aus: '
                                '{"AAPL_US_EQ": 3.5} (Kommazahlen mit Punkt).', settings, 24 * 3600)
        return {tk: menge for tk, menge in eigene.items() if menge and menge > 0}

    @staticmethod
    def _eigene_gespeichert() -> float:
        """Wann wurde data/eigene_bestaende.json zuletzt gespeichert? 0 = es gibt sie nicht."""
        try:
            return (JOURNAL_DB_FILE.parent / "eigene_bestaende.json").stat().st_mtime
        except OSError:
            return 0.0

    def _unbekannter_bestand(self, positions: list, settings: dict) -> dict[str, tuple[float, float]]:
        """{Titel der Watchlist: (Stueck beim Broker, davon laut Journal vom Bot)}, wo Journal und eigene Bestaende
        zusammen den Bestand nicht erklaeren. Im ETF-Modus auch der ETF, solange dort keine Order des Bots unterwegs ist."""
        eigene = self._eigene_bestaende(settings)
        vom_bot: dict[str, float] = {}
        for t in self.journal.get_all_open_trades():
            vom_bot[t["ticker"]] = vom_bot.get(t["ticker"], 0.0) + abs(t["quantity"])
        titel, etf = {e.get("t212_ticker") for e in self.watchlist_getter()}, set()
        if settings.get("strategy_mode") == "etf":
            etf = set((settings.get("etf_ticker") or {}).values()) - set(self._etf_modus().unterwegs())
        fremd = {}
        for p in positions:
            bot = vom_bot.get(p.ticker, 0.0)
            # Reste unter 1 Euro laesst der ETF-Modus liegen, dafuer nimmt Trading 212 keine Order an. Ab da fragt er: Was nicht im Journal
            # steht, verkauft er nie mit.
            spielraum = max(1e-4, 1.0 / p.current_price if p.current_price else 0.0) if p.ticker in etf else 1e-4
            if p.ticker in titel | etf and p.quantity - bot - eigene.get(p.ticker, 0.0) > spielraum:
                fremd[p.ticker] = (p.quantity, bot)
        return fremd

    def _bestand_pruefen(self, positions: list, settings: dict) -> bool:
        """True = keine neuen Einstiege, weil beim Broker Stuecke liegen, die niemandem zugeordnet sind. Ist das im zweiten
        Durchlauf in Folge so, wird dauerhaft gesperrt und gemeldet (einmal kann es eine Verspaetung sein)."""
        if self.dry_run:
            return False
        try:
            fremd, eigene = self._unbekannter_bestand(positions, settings), self._eigene_bestaende(settings)
        except Exception:      # z. B. watchlist.json kaputt: im Zweifel nichts kaufen, offene Trades laufen weiter
            logger.warning("Bestand beim Broker nicht pruefbar - keine neuen Einstiege.", exc_info=True)
            return True
        self._fremd_zaehler = {tk: self._fremd_zaehler.get(tk, 0) + 1 for tk in fremd}
        self._ohne_fremd = 0 if fremd else self._ohne_fremd + 1
        # Fehlen sie gleich im naechsten Durchlauf wieder, kam das Depot vielleicht nur unvollstaendig an. Kaufte der Bot jetzt, haette er nach dem
        # Einspielen einer aelteren Sicherung doppelt so viel wie geplant. Erst zwei Durchlaeufe ohne sie zaehlen.
        self._fremd_da = bool(fremd) or self._fremd_da and self._ohne_fremd < 2

        def text(tk: str) -> str:
            da, vom_bot = fremd[tk]
            zeile = json.dumps({**eigene, tk: round(da - vom_bot, 6)})
            return (f"Bei Trading 212 liegen {da:g} Stück {tk}, der Bot kennt {vom_bot:g}. Bis das geklärt ist, kauft er nichts "
                    f"Neues. Gehören sie dir? Dann diese Zeile in data/eigene_bestaende.json speichern: {zeile} "
                    f"(Hast du vorher Stücke des Bots verkauft, sind es so viele mehr: Zahl erhöhen.) "
                    f"Sonst in der App verkaufen, ein paar Minuten danach kauft der Bot von selbst wieder.")

        sperre = self._order_unklar_lesen()
        if sperre is not None:
            tk = sperre.get("ticker")
            try:
                seit = datetime.fromisoformat(sperre["zeit"]).timestamp()
            except (KeyError, TypeError, ValueError):
                seit = float("inf")
            bestaetigt = tk in eigene and self._eigene_gespeichert() >= seit and any(p.ticker == tk for p in positions)
            if sperre.get("art") == "bestand" and tk not in fremd and (bestaetigt or self._ohne_fremd >= 5):
                # Seit der Sperre bestaetigt, oder die Stuecke sind wieder weg: in der App verkauft, oder das Depot hinkte nur nach. Fuenf
                # Durchlaeufe lang, damit ein Aussetzer beim Abruf keine Sperre loest. Auch nicht, wenn schon frueher welche eingetragen waren.
                logger.info("%s: Journal und eigene Bestaende erklaeren das Depot wieder - Sperre geloest.", tk)
                self._kaufsperre_loesen()
            elif sperre.get("art") == "bestand" and self._fremd_zaehler.get(tk, 0) >= 2 and sperre.get("grund") != text(tk)[:500]:
                self._order_unklar_schreiben({**sperre, "grund": text(tk)[:500]})      # andere Menge: Die Erinnerung nennt die neue
            return self._fremd_da
        for tk in fremd:
            if self._fremd_zaehler[tk] < 2:
                continue
            grund = text(tk)
            self._kaufsperre_setzen(tk, grund, art="bestand")
            logger.error("Unbekannter Bestand: %s", grund)
            notify(f"Trading212-Bot: unbekannte Stücke {tk}", grund, enabled=settings.get("desktop_notifications_enabled", True))
            break
        return self._fremd_da

    def _depot_geprueft(self) -> list:
        """Das Depot, noch einmal frisch abgefragt: direkt vor einem Kauf, und bevor der ETF-Modus einen Verkauf von Hand austraegt. Kommt es leer an,
        obwohl laut Kontostand Geld in Wertpapieren steckt, gibt es einen Fehler statt einer leeren Liste. Nach dem Einspielen einer aelteren
        Sicherung kaufte der Bot sonst ein zweites Mal, was schon da liegt."""
        positions = self.client.get_portfolio()
        if not positions and self.client.get_account_cash().invested > self._MINDESTWERT:
            raise Trading212ApiError("es kam leer an, laut Kontostand steckt aber Geld in Wertpapieren")
        return positions

    def _depot_frei(self, t212_ticker: str, settings: dict) -> bool:
        """Letzter Blick ins Depot direkt vor dem Kauf (der Stand vom Beginn des Durchlaufs ist bis zu einer Minute alt).
        Liegt im Titel schon etwas, wird nicht gekauft: Sonst hielte der Bot fremde Stuecke fuer seinen Kauf. Kruemel bis 0,0001 Stueck zaehlen
        nicht: Nach einem Aktiensplit bleiben sie liegen, weil Trading 212 Orders nur mit wenigen Nachkommastellen annimmt."""
        try:
            positions = self._depot_geprueft()
            fremd = self._unbekannter_bestand(positions, settings)
        except Exception as exc:
            logger.warning("Kauf %s: Depot nicht abrufbar (%s) - jetzt kein Kauf.", t212_ticker, exc)
            return False
        if any(p.ticker == t212_ticker and p.quantity > 1e-4 for p in positions):
            self.state.set_signal(t212_ticker, "HOLD", "Setup ok, aber in diesem Titel liegen schon Stuecke im Depot - kein Kauf", 0.0, {})
            return False
        if t212_ticker in self._eigene_bestaende(settings):      # ein alter Eintrag: Danach passte keine Zahl mehr
            self.state.set_signal(t212_ticker, "HOLD", "Setup ok, aber der Titel steht noch in data/eigene_bestaende.json - kein Kauf", 0.0, {})
            self._notify_selten(f"alter-eintrag:{t212_ticker}", f"Trading212-Bot: kein Kauf von {t212_ticker}",
                                "Der Titel steht in data/eigene_bestaende.json, im Depot liegt davon aber nichts. Solange er dort steht, kauft der Bot "
                                "ihn nicht. Hast du keine mehr, bitte den Eintrag löschen.", settings, 24 * 3600)
            return False
        if fremd:
            logger.info("Kauf %s: unbekannte Stuecke im Depot (%s) - kein Kauf.", t212_ticker, ", ".join(fremd))
        return not fremd

    # Bei diesen Ablehnungen hilft eine Marktorder statt der Limit-Order nicht. Bei price-too-far waere sie gefaehrlich: Unser
    # Kurs ist dann weit vom echten entfernt (falsche Kursdaten, Aktiensplit), und es wuerde zu jedem Preis gekauft.
    _KEINE_MARKTORDER = ("price-too-far", "quantity-precision-mismatch", "min-quantity-exceeded", "max-position-quantity-exceeded")
    _MINDESTWERT = 1.0      # Euro je Order, darunter lehnt Trading 212 ab

    def _kauf_noch_erlaubt(self) -> None:
        """Direkt vor jedem Senden: Kill-Switch und Pause werden oft mitten in einem Durchlauf gedrueckt."""
        if self._stop_event.is_set() or self._pause_event.is_set():
            raise OrderNotSentError("Bot wurde gestoppt oder pausiert, nichts gesendet")

    def _buy_inner(self, t212_ticker: str, quantity: float, price: float, settings: dict):
        """Eigentlicher Kauf (siehe _buy). Wirft OrderStatusUnknownError, sobald unklar ist, ob gekauft wurde."""
        buffer_pct = float(settings.get("entry_limit_buffer_pct", 0.15))
        timeout = max(float(settings.get("entry_fill_timeout_seconds", 20)), 2.0)
        limit_price = round(price * (1 + buffer_pct / 100.0), 2)
        art = f"Limit-Order @ {limit_price:.2f}"
        if str(settings.get("entry_order_type", "limit")) != "limit":
            art = "Marktorder"
            self._kauf_noch_erlaubt()
            order = self.client.place_market_order(t212_ticker, quantity)
        else:
            self._kaufsperre_aendern(limit=limit_price)      # hilft beim Wiederfinden, falls die Antwort fehlt
            self._kauf_noch_erlaubt()
            try:
                order = self.client.place_limit_order(t212_ticker, quantity, limit_price)
            except (OrderStatusUnknownError, OrderNotSentError):
                # Unklar: Die Limit-Order liegt evtl. schon beim Broker, eine Marktorder hinterher waere ein Doppelkauf.
                # Nicht gesendet: kein Netz oder Rate-Limit, also kein Grund, auf die Preisgrenze zu verzichten.
                raise
            except Trading212ApiError as exc:
                if any(grund in str(exc) for grund in self._KEINE_MARKTORDER):
                    raise
                logger.warning("Limit-Order fuer %s abgelehnt (%s) - nutze Marktorder.", t212_ticker, exc)
                art = "Marktorder (Limit abgelehnt)"
                self._kauf_noch_erlaubt()
                order = self.client.place_market_order(t212_ticker, quantity)

        quantity = abs(order.menge) or quantity      # evtl. weniger als geplant (Stueckelung, siehe Trading212Client._place_order)
        self._kaufsperre_aendern(order_id=order.order_id, menge=quantity)
        # Ab hier liegt eine Order beim Broker. Kein Fehler darf dazu fuehren, dass sie vergessen wird:
        # Entweder wissen wir am Ende sicher "gekauft" oder "nicht gekauft", oder es gilt als unklar.
        # Angenommen heisst noch nicht ausgefuehrt, auch nicht bei einer Marktorder (Handel ausgesetzt, Boerse zu).
        beginn, gesendet, waited = time.monotonic(), time.time(), 0.0
        while True:
            try:
                pos = self.client.get_position(t212_ticker)
            except Exception as exc:   # kurzer Aussetzer beim Nachsehen: weiter warten, Order laeuft ja
                logger.warning("Position %s gerade nicht abrufbar: %s", t212_ticker, exc)
                pos = None
            if pos is not None and pos.quantity >= quantity * 0.999:
                if pos.quantity <= quantity * 1.001:
                    return order.order_id, pos.quantity, pos.average_price or price, f"{art} ausgefuehrt"
                # Mehr da als bestellt: Im selben Moment hat ein Mensch denselben Titel gekauft. Dann zaehlt nur die Order-Historie.
                gekauft = self._kauf_laut_historie(order.order_id, price)
                if gekauft is not None and gekauft[0] >= quantity * 0.999:
                    return order.order_id, *gekauft, f"{art} ausgefuehrt"
            if waited >= timeout or self._stop_event.is_set():      # beim Kill-Switch nicht weiter warten: stornieren
                break
            time.sleep(2.0)
            waited = max(waited + 2.0, time.monotonic() - beginn)   # auch die Abfragen dauern (hoechstens eine alle 5 s)

        storniert = False
        try:
            if order.order_id:
                self.client.cancel_order(order.order_id)
                storniert = True
        except Exception:
            logger.warning("Stornieren der Order %s nicht moeglich (evtl. gerade ausgefuehrt).", order.order_id, exc_info=True)

        # Nach dem Storno nachsehen, ob doch (teilweise) gekauft wurde. Klappte das Storno nicht, wurde die Order
        # vermutlich gerade ausgefuehrt: dann mehrmals nachsehen, bis die Position auftaucht.
        lesbar = False
        for versuch in range(3):
            time.sleep(1.0 if versuch == 0 else 3.0)
            try:
                pos = self.client.get_position(t212_ticker)
                lesbar = True
            except Exception as exc:
                logger.warning("Position %s nach dem Storno nicht abrufbar: %s", t212_ticker, exc)
                continue
            # Vor dem Kauf lag nichts im Depot. Hat ein Mensch die Datei seitdem gespeichert, hat er also gerade selbst gekauft.
            eigene = self._eigene_bestaende(settings).get(t212_ticker, 0.0) if self._eigene_gespeichert() >= gesendet - 2.0 else 0.0
            if pos is not None and pos.quantity - eigene > 1e-4:
                # Auch das kann ein Mensch gerade gekauft haben. Kennt die Historie die Order noch nicht, gilt erst einmal das Depot,
                # und _kauf_klaeren berichtigt es, sobald sie antwortet.
                laut_historie = self._kauf_laut_historie(order.order_id, price)
                menge, kurs = laut_historie or (min(round(pos.quantity - eigene, 6), quantity), pos.average_price or price)
                if not menge:
                    storniert = True                     # die Order selbst hat sicher nichts gekauft
                    break
                if laut_historie is None or menge < quantity * 0.999:      # der Rest kann noch ausgefuehrt werden: gesperrt bleiben, nachsehen
                    self._kaufsperre_aendern(rest=True, laut_depot=laut_historie is None, storniert=time.time() if storniert else None)
                return order.order_id, menge, kurs, f"{art} teilweise/spaet ausgefuehrt"
            if storniert:
                break   # storniert und keine Position: _kauf_nachsehen prueft im naechsten Durchlauf noch einmal
        if not storniert and lesbar:
            try:         # letzte Auskunft: Die Historie kennt abgelehnte Orders, und ausgefuehrte oft frueher als das Depot
                ausgang = order_ausgang(self.client, order_id=order.order_id) if order.order_id else None
            except Exception:
                logger.warning("Order-Historie nicht abrufbar, Kauf %s bleibt unklar.", t212_ticker, exc_info=True)
                ausgang = None
            if ausgang is not None and ausgang.menge:
                if ausgang.menge < quantity * 0.999:
                    self._kaufsperre_aendern(rest=True)
                return (order.order_id, ausgang.menge, self._extract_fill_price(ausgang.eintrag) or price,
                        f"{art} ausgefuehrt (laut Order-Historie)")
            storniert = ausgang is not None
        if not storniert or not lesbar:
            raise OrderStatusUnknownError(
                f"{art} {order.order_id} {t212_ticker} x{quantity:g}: "
                f"{'storniert, aber Position nicht abrufbar' if storniert else 'nicht stornierbar und keine Position zu sehen'}")
        cooldown_min = float(settings.get("entry_retry_cooldown_minutes", 5))
        self._no_fill_until[t212_ticker] = time.time() + cooldown_min * 60.0
        logger.info("Kein Einstieg bei %s: %s nicht ausgefuehrt, storniert. Neuer Versuch fruehestens in %.0f Min.",
                    t212_ticker, art, cooldown_min)
        notify(f"Trading212-Bot: Kein Einstieg {t212_ticker}",
               f"{art} nicht ausgeführt ({'Kurs über dem Limit' if art.startswith('Limit') else 'Handel ausgesetzt?'}), "
               f"Order storniert.", enabled=settings.get("desktop_notifications_enabled", True))
        return None

    def _kauf_laut_historie(self, order_id: Optional[str], sonst: float) -> Optional[tuple[float, float]]:
        """(gekaufte Stueck, Kurs) dieser Order, sobald sie erledigt in der Order-Historie steht. None = noch nicht, oder nicht abrufbar.
        sonst: Kurs, falls die Historie keinen nennt."""
        try:
            ausgang = order_ausgang(self.client, order_id=order_id) if order_id else None
        except Exception:
            logger.warning("Order-Historie nicht abrufbar, Kauf-Order %s.", order_id, exc_info=True)
            return None
        return None if ausgang is None else (ausgang.menge, self._extract_fill_price(ausgang.eintrag) or sonst)

    @staticmethod
    def _rebase_target(signal_price: float, fill_price: float, stop_loss: float, take_profit: float) -> float:
        """Stop und Ziel wurden vom Signalkurs berechnet, gekauft wird evtl. etwas hoeher/tiefer.
        Behaelt das geplante Chance/Risiko-Verhaeltnis (z.B. 1:2) bezogen auf den ECHTEN Kaufpreis."""
        risk_signal = signal_price - stop_loss
        risk_fill = fill_price - stop_loss
        if risk_signal <= 0 or risk_fill <= 0 or take_profit <= signal_price:
            return take_profit
        planned_rr = (take_profit - signal_price) / risk_signal
        return fill_price + planned_rr * risk_fill

    def _round_trip_fee_pct(self, t212_ticker: str, settings: dict) -> float:
        """Geschaetzte Rundtrip-Gebuehr in % (FX-Gebuehr 2x bei Nicht-Kontowaehrungs-Titeln).
        Eine einzige Stelle fuer Einstieg, Ausstieg, Liquidation und Abgleich."""
        try:
            is_fx = self.client.is_fx_trade(t212_ticker)
        except Exception:
            logger.warning("Konnte FX-Status fuer %s nicht ermitteln, gehe sicherheitshalber von FX-Gebuehr aus.",
                            t212_ticker, exc_info=True)
            is_fx = True
        return (settings.get("fx_fee_pct", 0.15) * 2) if is_fx else 0.0

    def _close_in_journal(self, open_trade, t212_ticker: str, price: float, reason: str,
                          order_id: Optional[str], settings: dict, signal_price: Optional[float] = None,
                          price_source: Optional[str] = None) -> Optional[float]:
        """Schliesst den Trade im Journal. Darf NIE die Engine-Logik abbrechen: der Broker-Verkauf
        ist zu diesem Zeitpunkt schon passiert. Bei einem Fehler (z.B. DB gesperrt) wird erneut
        versucht; scheitert auch das, bleibt der Trade offen und der Abgleich (_reconcile_journal)
        holt es im naechsten Tick nach. open_trade aus _nur_teil: Nur dieser Teil wird geschlossen, der Rest bleibt offen."""
        fx = self._journal_fx(open_trade, t212_ticker, settings)
        if not fx:
            reason, fx = f"{reason} | Wechselkurs unbekannt: P&L nicht in Kontowährung umgerechnet", 1.0
        last_exc: Optional[Exception] = None
        for attempt in range(3):
            try:
                fee_pct = self._round_trip_fee_pct(t212_ticker, settings)
                pnl = self.journal.log_exit(open_trade["id"], exit_price=price, exit_reason=reason,
                                            t212_exit_order_id=order_id, round_trip_fee_pct=fee_pct,
                                            exit_signal_price=signal_price, exit_price_source=price_source,
                                            fx_rate=fx, teil=dict(open_trade).get("teil"))
                self._nicht_gebucht.discard(t212_ticker)
                self._vermerk_erledigt(t212_ticker, order_id)
                return pnl
            except Exception as exc:
                last_exc = exc
                logger.exception("Journal-Eintrag fuer Verkauf %s fehlgeschlagen (Versuch %d/3)", t212_ticker, attempt + 1)
                time.sleep(0.5)
        self._nicht_gebucht.add(t212_ticker)
        self._notify_selten(f"schliessen:{t212_ticker}", f"Trading212-Bot: Journal-Fehler bei {t212_ticker}",
                            f"Verkauf ist erfolgt, Journal konnte nicht geschlossen werden ({last_exc}). "
                            f"Wird beim naechsten Durchlauf automatisch abgeglichen.", settings)
        return None

    def _vermerk_erledigt(self, t212_ticker: str, order_id: Optional[str]) -> None:
        """Ein Verkauf (Order `order_id`) steht im Journal, damit ist sein Vermerk in _verkauf_unklar erledigt. Gehoert der zu einer anderen
        Order, laeuft sie noch: Ist ein Rest des Trades offen, bleibt der Vermerk. Ist alles verkauft, wird sie storniert, sonst traefe
        sie spaeter Stuecke eines Menschen (der Stop im Markt hatte doch verkauft, das war nur noch nicht zu sehen). Wirft nie."""
        try:
            laeuft = (self._verkauf_unklar.get(t212_ticker) or {}).get("order_id")
            andere = bool(laeuft and order_id) and laeuft not in str(order_id).split(",")
            if andere and self.journal.get_open_trade_for_ticker(t212_ticker) is not None:
                return
            self._verkauf_unklar.pop(t212_ticker)
            if andere:
                logger.warning("%s ist schon verkauft (Order %s): Der zweite Verkauf %s wird storniert.", t212_ticker, order_id, laeuft)
                self.client.cancel_order(laeuft)
        except Exception:
            logger.warning("%s: Der zweite Verkauf war nicht stornierbar (evtl. schon ausgefuehrt).", t212_ticker, exc_info=True)

    @staticmethod
    def _extract_fill_price(item: dict) -> Optional[float]:
        """Liest den Ausfuehrungskurs aus einem Eintrag der Trading212-Orderhistorie (Format tolerant)."""
        if not isinstance(item, dict):
            return None
        order = item.get("order") if isinstance(item.get("order"), dict) else {}
        fill = item.get("fill") if isinstance(item.get("fill"), dict) else {}
        for src in (fill, item, order):
            for key in ("price", "fillPrice", "filledPrice", "averageFillPrice", "averagePrice"):
                v = src.get(key)
                if isinstance(v, (int, float)) and v > 0:
                    return float(v)
        for src in (item, order, fill):
            val, qty = src.get("filledValue"), src.get("filledQuantity") or src.get("quantity")
            if isinstance(val, (int, float)) and isinstance(qty, (int, float)) and qty:
                return abs(float(val) / float(qty))
        return None

    def _sell_fill_price(self, order_id: Optional[str], t212_ticker: str, quantity: float,
                         cash_before: Optional[float], fallback: float) -> tuple[float, str]:
        """Echter Verkaufskurs: 1) Orderhistorie von Trading212, 2) Kontostands-Aenderung, 3) Schaetzung."""
        for _ in range(4):
            time.sleep(1.0)
            if not order_id:
                break
            try:
                ausgang = order_ausgang(self.client, order_id=order_id)
            except Exception:
                continue
            if ausgang is None:                              # noch nicht zu sehen, oder sie laeuft noch
                continue
            try:  # Rohformat zum Nachpruefen ablegen
                (JOURNAL_DB_FILE.parent / "last_sell_history_item.json").write_text(
                    json.dumps(ausgang.eintrag, indent=2, default=str))
            except Exception:
                pass
            fp = self._extract_fill_price(ausgang.eintrag)
            if fp:
                return fp, "broker"
        if cash_before is not None and quantity:
            try:
                delta = self.client.get_account_cash().free - cash_before
                p = delta / abs(quantity)
                # Der Erloes steht in Euro da. Bei Dollar-Titeln waere das nahe der Paritaet ein falscher Dollar-Kurs.
                if p > 0 and fallback > 0 and abs(p / fallback - 1) < 0.03 and not self.client.is_fx_trade(t212_ticker):
                    return p, "kontostand"
            except Exception:
                pass
        return fallback, "schaetzung"

    def _broker_stop_on(self, settings: dict) -> bool:
        return (not self.dry_run) and bool(settings.get("swing_broker_stop_enabled", False))

    @_einzeln
    def _broker_stop_sync(self, trade: dict, ticker: str, stop: float, live: float, settings: dict, depot: Optional[float] = None) -> None:
        """Stop im Markt setzen/nachziehen (Fehler werden abgefangen, Software-Stop bleibt).
        depot: so viele Stueck liegen im Depot. Haelt ein Mensch denselben Titel, wird ein vorhandener Stop nicht nachgezogen, solange dort
        Stuecke fehlen und offen ist, warum, und auch nicht, wenn data/eigene_bestaende.json juenger als 10 Minuten ist. Er hat dann gerade
        gehandelt. Waren Stuecke des Bots dabei, und die Historie zeigt es noch nicht, traefe ein hoeherer Stop seine eigenen.
        Liegt gar keiner mehr (er musste ihn loeschen, um zu verkaufen), kommt erst ein neuer, wenn feststeht, was er verkauft hat (siehe
        _verkauf_offen). Auch nicht, wenn der Kurs schon unter dem Stop liegt: Gleich danach will der Bot verkaufen und stornierte ihn wieder, jede
        Minute von vorn."""
        if not self._broker_stop_on(settings) or not stop or self._stop_event.is_set():      # der Kill-Switch verkauft gleich
            return
        if ticker in self._nicht_gebucht:      # die Stuecke sind verkauft, nur das Journal weiss es noch nicht. Ein Stop traefe die eines Menschen
            return
        menge, eigene = float(trade["quantity"]), self._eigene_bestaende(settings).get(ticker, 0.0)
        if depot is not None and abs(depot - eigene - menge) <= 1e-4:      # der Abgleich eben hat das Journal berichtigt, jetzt passt es wieder
            self._stand.pop(ticker, None)
        unsicher = self._verkauf_offen(ticker)
        fehlt = depot is not None and depot - eigene < menge * 0.999 and ticker not in self._stand      # noch gar nicht nachgesehen, warum
        unruhig = unsicher or eigene > 0 and (fehlt or time.time() - self._eigene_gespeichert() < self.broker_stops.UNGEKLAERT_S)
        had = self.broker_stops.record(ticker) is not None
        res = self.broker_stops.sync(ticker, menge, float(stop), float(live), nachziehen=not unruhig,
                                     setzen=not unsicher and (had or live > stop),
                                     mensch=self._mensch_dabei(ticker, settings) or (depot or 0.0) > menge * 1.001,
                                     offset_pct=float(settings.get("swing_broker_stop_offset_pct", 0.3)))
        if res == "error":
            now = time.time()
            if now - getattr(self, "_bs_err_notified", 0.0) > 3600:
                self._bs_err_notified = now
                notify(f"Trading212-Bot: Stop im Markt fehlgeschlagen {ticker}",
                       "Der Stop konnte bei Trading212 nicht gesetzt werden. Der Software-Stop im Bot schützt weiter, "
                       "aber nur solange der Bot läuft.", enabled=settings.get("desktop_notifications_enabled", True))
        elif res in ("placed", "replaced") and not had:
            notify(f"Trading212-Bot: Stop im Markt {ticker}",
                   f"Stop-Order bei Trading212 aktiv (Stop {stop:.2f}).",
                   enabled=settings.get("desktop_notifications_enabled", True))

    def _verwaiste_stops_stornieren(self) -> list[str]:
        """Ein Stop im Markt ohne offenen Trade (sein Storno war gescheitert) muss weg: Er gilt unbefristet und wuerde spaeter
        Stuecke verkaufen, die einem Menschen gehoeren. Steht ein Kauf noch nicht im Journal, bleibt dessen Stop (nicht bei einer
        Sperre wegen unbekannter Stuecke, da liegen ja gerade fremde im Depot). Rueckgabe: Titel, bei denen das Storno wieder scheiterte."""
        if self.dry_run or not self.broker_stops.orders:
            return []
        sperre = self._order_unklar_lesen() or {}
        gebraucht = {t["ticker"] for t in self.journal.get_all_open_trades()} | {sperre.get("ticker") if sperre.get("art") != "bestand" else None}
        verwaist = [tk for tk in self.broker_stops.orders if tk not in gebraucht]
        for tk in verwaist:
            self.broker_stops.cancel(tk)
        return [tk for tk in verwaist if tk in self.broker_stops.orders]

    def _uhr_falsch(self, settings: dict) -> bool:
        """Geht die Uhr dieses Rechners falsch? Verglichen wird mit der Uhrzeit in den Antworten von Trading 212. Dann keine neuen Kaeufe:
        Das Handelsfenster stimmt nicht, und eine Order ohne Antwort waere spaeter nicht zu finden, denn gesucht wird auch nach der Zeit."""
        abstand = getattr(self.client, "uhr_abstand", None)
        if abstand is None or abs(abstand) <= UHR_FALSCH_AB_S:
            return False
        self._notify_selten("uhr", "Trading212-Bot: Uhr des Rechners geht falsch",
                            f"Sie geht {abs(abstand) / 60:.1f} Minuten {'nach' if abstand > 0 else 'vor'}. Bitte automatisch stellen lassen "
                            f"(Windows: Einstellungen, Zeit und Sprache. Mac: Systemeinstellungen, Allgemein, Datum & Uhrzeit). Bis dahin "
                            f"kauft der Bot nichts, und der ETF-Modus handelt gar nicht.", settings, 6 * 3600)
        return True

    def _notify_selten(self, key: str, titel: str, text: str, settings: dict, abstand_s: float = 3600.0) -> None:
        """Wie notify, aber je `key` hoechstens einmal pro `abstand_s`."""
        if time.time() - self._selten_gemeldet.get(key, 0.0) >= abstand_s:
            self._selten_gemeldet[key] = time.time()
            notify(titel, text, enabled=settings.get("desktop_notifications_enabled", True))

    def _verkauf_in_historie(self, trade, t212_ticker: str, stop: Optional[OrderAusgang] = None) -> Optional[OrderAusgang]:
        """Der ausgefuehrte Verkauf des Bots zu diesem Trade: zuerst die Orders, deren Nummer er kennt (sein Stop im Markt, sein letzter
        Verkauf), dann ein Verkauf, auf den keine Antwort kam, dann jede seiner Verkaufs-Orders mit genau dieser Menge seit dem Kauf, die
        noch zu keinem Trade gehoert (z. B. von vor einem Neustart). None = keiner zu finden. Was ein Mensch in der App verkauft hat,
        klaert _handverkauf. Verwirft der Broker den Rest einer Order oder hat der Bot nur einen Teil verkauft, ist die Menge im Ergebnis
        kleiner als die des Trades (siehe _nur_ein_teil). Wirft, wenn die Historie nicht abrufbar ist.
        stop: Ausgang des Stops, falls ihn der Aufrufer gerade gesehen hat. Hat er verkauft, gilt das, auch wenn die naechste Antwort
        der Historie wieder aelter ist und ihn nicht zeigt."""
        gebucht = {i for t in self.journal.get_trades(limit=50) for i in str(t["t212_exit_order_id"] or "").split(",")}
        if stop is not None and stop.menge and stop.order_id not in gebucht:
            return stop
        for order_id in self._offene_verkaeufe(t212_ticker):
            ausgang = order_ausgang(self.client, order_id=order_id, ohne=gebucht)
            if ausgang is not None and ausgang.menge:
                return ausgang
        suche = [(abs(trade["quantity"]), datetime.fromisoformat(trade["entry_time"]).timestamp() - 2.0)]
        vermerk = self._verkauf_unklar.get(t212_ticker)
        if vermerk and not vermerk["order_id"]:
            suche.insert(0, (vermerk["menge"], vermerk["zeit"] - 120.0))      # 120 s: Die Uhren gehen evtl. verschieden
        for menge, seit in suche:
            ausgang = order_ausgang(self.client, ticker=t212_ticker, menge=-menge, nur_ausgefuehrt=True, ohne=gebucht, seit=seit)
            if ausgang is not None:
                return ausgang
        return None

    def _offene_verkaeufe(self, t212_ticker: str) -> list[str]:
        """Nummern der Verkaufs-Orders des Bots, die noch zu keinem Trade gebucht sind: sein Stop im Markt, ein verschwundener Stop,
        sein letzter Verkauf."""
        nummern = ((self.broker_stops.record(t212_ticker) or {}).get("id"), self.broker_stops.verschwunden.get(t212_ticker, ("",))[0],
                   (self._verkauf_unklar.get(t212_ticker) or {}).get("order_id"))
        return [str(nr) for nr in nummern if nr]

    def _nur_ein_teil(self, tk: str, ausgang: OrderAusgang, menge: float) -> bool:
        """Hat diese Order weniger verkauft als `menge`? Ein Rest, den keine Order verkaufen kann, zaehlt nicht (siehe unverkaeuflich): Der Trade
        ist dann zu, und was liegen bleibt, meldet der Bot als unbekannte Stuecke."""
        return ausgang.menge < abs(menge) * 0.999 and not self.client.unverkaeuflich(tk, abs(menge) - ausgang.menge)

    def _stop_stornieren(self, t212_ticker: str, settings: dict, zahlen: Optional[tuple[float, float, float]] = None) -> None:
        """Storniert vor einem Verkauf den Stop im Markt, sonst sind die Stuecke fuer ihn reserviert. Auch wenn der Stop-Schalter
        inzwischen aus ist. HTTP 200 heisst aber nur „Storno angenommen“, der Stop kann im selben Moment noch ausgeloest haben. Haelt
        ein Mensch denselben Titel, wird deshalb nachgesehen: Einen zweiten Verkauf lehnt der Broker dann nicht ab, er nimmt die
        Stuecke des Menschen.
        zahlen: (Stueck im Depot, eigene laut Datei, Stueck des Bots), falls der Aufrufer sie gerade abgefragt hat. Sonst gelten die aus dem
        letzten Abgleich."""
        stop = self.broker_stops.record(t212_ticker)
        if not self.broker_stops.cancel(t212_ticker):
            if t212_ticker in self.broker_stops.orders and not self._stop_liegt_noch(t212_ticker):
                # Das Storno ist gescheitert, im Markt liegt er aber auch nicht mehr: Er hat wohl ausgeloest.
                self.broker_stops.unklar_merken(t212_ticker, stop["id"])
                self.broker_stops.forget(t212_ticker)
            return
        # Bis eben waren die Stuecke des Bots fuer seinen Stop reserviert, verkauft hat sie also niemand. Passt das Depot nicht zum Journal, stimmt die
        # Zahl in eigene_bestaende.json nicht. Das gilt, bis sich eine der drei Zahlen aendert: Geht der Verkauf gleich nicht raus, liegt ja auch kein
        # Stop mehr im Markt, und der naechste Versuch darf nicht wieder von vorn raetseln.
        # Es gilt nicht in den 10 Minuten, nachdem ein Mensch die Datei gespeichert hat. Reserviert ist nur eine Stueckzahl: Haelt er selbst genug, kann er
        # trotz des Stops so viele verkaufen, wie der Bot hat. Dann meint er dessen Stuecke, und seine Zahl stimmt. Liegt im Depot schon weniger als seine
        # Zahl, stimmt sie sicher nicht, oder das Depot zeigt seinen letzten Kauf noch nicht. Dann gilt der Stop auch in dieser Zeit.
        # abs: Eine Zeit in der Zukunft ist nicht frisch (Datei von einem anderen Rechner, Uhr verstellt).
        zahlen = zahlen or self._stand.get(t212_ticker, (None,))[0]
        frisch = abs(time.time() - self._eigene_gespeichert()) < self.broker_stops.UNGEKLAERT_S
        if zahlen and stop["qty"] >= zahlen[2] - 1e-6 and not (frisch and zahlen[0] >= zahlen[1] - 1e-4):
            self._stand[t212_ticker] = zahlen, time.monotonic(), math.inf
        if not self._mensch_dabei(t212_ticker, settings):
            return
        try:
            ausgang = order_ausgang(self.client, order_id=str(stop["id"]))        # ein Storno steht dort sofort (gemessen 2026-12-27)
            if ausgang is None or ausgang.menge:                                  # unklar, oder er hat trotzdem verkauft
                self.broker_stops.unklar_merken(t212_ticker, stop["id"])
        except Exception:
            # Fast immer hat das Storno geklappt, also nicht warten (Zeit 0). Zur Sicherheit geht aber nur weg, was ueber die Stuecke
            # des Menschen hinausgeht.
            logger.warning("Stop %s: nicht pruefbar, ob er noch etwas verkauft hat.", t212_ticker, exc_info=True)
            self.broker_stops.unklar_merken(t212_ticker, stop["id"], 0.0)

    def _mensch_dabei(self, t212_ticker: str, settings: dict) -> bool:
        """Haelt oder handelt ein Mensch denselben Titel? Dann lehnt der Broker einen Verkauf zu viel nicht ab, er nimmt dessen Stuecke.
        Auch wenn er sie nicht eingetragen hat: Im Depot liegt mehr als bekannt, oder er hat eben erst welche vom Bot verkauft."""
        return (t212_ticker in self._eigene_bestaende(settings) or t212_ticker in self._fremd_zaehler
                or t212_ticker in self._beleg_unsicher)

    def _stand_merken(self, tk: str, da: float, eigene: float, vom_bot: float, erklaert: Optional[bool]) -> None:
        """Im Depot liegt nicht, was Journal und eigene_bestaende.json erwarten lassen. erklaert: Zeigt die Order-Historie, warum? None = sie
        antwortet nicht. Dann gilt, was sie zu genau diesen Zahlen zuletzt gesagt hat. Zeigt sie nach zehn Minuten immer noch nichts, kommt auch
        nichts mehr: Das zaehlt wie _FEHLT_DURCHLAEUFE Antworten, denn nach dem Kill-Switch laeuft kein Durchlauf mehr."""
        alt, seit, oft = self._stand.get(tk, (None, 0.0, 0))
        if alt != (da, eigene, vom_bot):
            seit, oft = time.monotonic(), 0
        nichts = erklaert is False
        if erklaert or nichts and time.monotonic() - seit >= self.broker_stops.UNGEKLAERT_S:
            oft = max(oft, self._FEHLT_DURCHLAEUFE)
        self._stand[tk] = (da, eigene, vom_bot), seit, oft + nichts

    def _verkauf_offen(self, t212_ticker: str) -> bool:
        """Hat ein Mensch vielleicht gerade Stuecke des Bots verkauft? Der Beleg dafuer ist erst halb da, oder das Depot passt nicht zum Journal,
        und die Historie erklaert (noch) nicht, warum. Hat sie _FEHLT_DURCHLAEUFE Mal geantwortet und nichts dazu gezeigt, kommt auch nichts
        mehr. Dann hat er wohl eigene verkauft, und die Stuecke des Bots sind alle noch da."""
        return t212_ticker in self._beleg_unsicher or self._stand.get(t212_ticker, (None, 0.0, self._FEHLT_DURCHLAEUFE))[2] < self._FEHLT_DURCHLAEUFE

    def _ausgang_unklar(self, t212_ticker: str, eigene: float) -> bool:
        """Ist noch offen, was aus dem Stop oder dem letzten Verkauf des Bots wurde? Dann koennte der naechste Verkauf der zweite sein. Oder hat ein
        Mensch gerade Stuecke des Bots verkauft (siehe _verkauf_offen)?
        Haelt ein Mensch eigene Stuecke im selben Titel, gilt das auch 10 Minuten lang, wenn
        - der Bot eben erst gestartet ist: Der vorige Prozess kann kurz davor verkauft haben, und die Historie zeigt es evtl. noch nicht.
        - eigene_bestaende.json eben erst gespeichert wurde: Dann hat er gerade gehandelt, und seine Zahl ist frisch.
        Beides nicht, wenn der Stop des Bots bis eben im Markt lag und das als Beweis gilt (siehe _stop_stornieren)."""
        if t212_ticker in self.broker_stops.verschwunden or t212_ticker in self._verkauf_unklar or self._verkauf_offen(t212_ticker):
            return True
        if self._stand.get(t212_ticker, (None, 0.0, 0))[2] == math.inf:
            return False
        return eigene > 0 and time.time() - max(self._gestartet, self._eigene_gespeichert()) < self.broker_stops.UNGEKLAERT_S

    def _abwarten(self, t212_ticker: str) -> bool:
        """Der Ausgang ist unklar, und das Depot passt nicht zum Journal: Lohnt es sich, auf die Order-Historie zu warten? Hoechstens
        10 Minuten, nach einem Verkauf ohne Antwort wie nach einem verschwundenen Stop."""
        if time.time() - (self._verkauf_unklar.get(t212_ticker) or {}).get("zeit", 0.0) < self.broker_stops.UNGEKLAERT_S:
            return True
        try:
            return self.broker_stops.ungeklaert(t212_ticker)
        except Exception:
            logger.warning("Verkauf %s: Order-Historie nicht abrufbar.", t212_ticker, exc_info=True)
            return True

    def _gerade_gehandelt(self, t212_ticker: str) -> bool:
        """Hat ein Mensch in den letzten drei Minuten in diesem Titel gehandelt, und noch ist offen, was? Traegt er nichts als eigene ein, weiss der
        Bot auch nicht, welche Stuecke seine sind. Handelt er immer weiter, wartet ein Verkauf trotzdem zusammen hoechstens drei Minuten, denn der
        Kurs liegt schon unter dem Stop. Nur der Kill-Switch wartet gar nicht, er soll ja verkaufen."""
        jetzt = time.monotonic()
        if (not self._verkauf_offen(t212_ticker) or self._stop_event.is_set()
                or jetzt - self._stand.get(t212_ticker, (None, float("-inf"), 0))[1] >= 180.0):
            return False
        if jetzt - self._aufgehalten.get(t212_ticker, float("-inf")) > 1800.0:      # nach einer halben Stunde ist es ein neuer Fall
            self._aufgehalten[t212_ticker] = jetzt
        return jetzt - self._aufgehalten[t212_ticker] < 180.0

    def _verkauf_lage(self, trade, t212_ticker: str, settings: dict, notfall: bool = False) -> tuple[str, Optional[OrderAusgang]]:
        """Ging fuer diesen Trade schon ein Verkauf raus? Ein zweiter waere gefaehrlich: Haelt ein Mensch Stuecke desselben
        Titels, wuerden die mitverkauft. Auch nach einem Neustart weiss der Bot es nicht mehr, deshalb fragt er immer beim Broker.
        "wartet" = liegt noch dort (oder unklar und gerade nicht pruefbar): nichts senden, Trade offen lassen. Das gilt auch, wenn
        ein Mensch denselben Titel haelt und der Stop im Markt sich nicht stornieren laesst (er schuetzt ja weiter) oder verschwunden
        ist, ohne dass die Historie zeigt, warum. Ist er verschwunden, wird nach 10 Minuten trotzdem verkauft, aber hoechstens Depot
        minus eigene Stuecke (siehe _verkaufen). Sind keine eigenen eingetragen, reicht eine Minute. So lange kann das Depot nachhinken,
        danach zeigt es, ob der Stop verkauft hat.
        "verkauft" = ausgefuehrt, mit Ergebnis (evtl. nur ein Teil). "frei" = kein Verkauf unterwegs, es darf verkauft werden.
        Ist nur die Liste der offenen Orders nicht abrufbar, gilt trotzdem, was die Historie zeigt.
        notfall: Kill-Switch. Er verkauft auch, wenn der Stop noch im Markt liegt, und sagt dann, dass der weg muss."""
        frueher, eigene = self._verkauf_unklar.get(t212_ticker), t212_ticker in self._eigene_bestaende(settings)
        mensch = eigene or (not notfall and self._mensch_dabei(t212_ticker, settings))
        stop = self.broker_stops.record(t212_ticker) if mensch else None      # noch gemerkt: Storno gescheitert, er liegt vermutlich noch da
        stop_id, seit = (str(stop["id"]), time.time()) if stop else self.broker_stops.verschwunden.get(t212_ticker, ("", 0.0))
        warten = bool(stop_id) and time.time() - seit < (self.broker_stops.UNGEKLAERT_S if eigene else 60.0)
        ohne_liste: Optional[Exception] = None
        try:
            try:
                offen = [o for o in self.client.get_open_orders() or [] if isinstance(o, dict)]
            except Exception as exc:
                if not stop_id and not frueher:
                    raise                                      # nichts deutet auf einen frueheren Verkauf hin: nicht noch mehr abfragen
                offen, ohne_liste = [], exc
            for o in offen:                                    # der Bot verkauft nur per Marktorder. Stops zaehlen hier nicht.
                if (o.get("ticker") == t212_ticker and str(o.get("type") or "").upper() == "MARKET"
                        and (str(o.get("side") or "").upper() == "SELL" or (zahl(o.get("quantity")) or 0.0) < 0)):
                    return "wartet", None
            if notfall and any(str(o.get("id")) == stop_id for o in offen):
                stop_id, warten = "", False                    # liegt noch im Markt, hat also noch nichts verkauft
            if frueher and frueher["order_id"]:
                letzter = order_ausgang(self.client, order_id=frueher["order_id"])
                if letzter is None and time.time() - frueher["zeit"] < self.broker_stops.UNGEKLAERT_S:
                    return "wartet", None                      # angenommen, aber noch in keiner Liste
                if letzter is not None and not letzter.menge:
                    self._verkauf_unklar.pop(t212_ticker, None)      # verworfen, verkauft hat er nichts: Der naechste ist sicher kein zweiter
            stop_ausgang = order_ausgang(self.client, order_id=stop_id) if stop_id else None
            if warten and stop_ausgang is None:
                return "wartet", None                          # Stop liegt noch da, oder er hat ausgeloest und die Historie hinkt nach
            ausgang = self._verkauf_in_historie(trade, t212_ticker, stop_ausgang)
            if stop_ausgang is not None:                       # ausgeloest (dann ist es dieser Ausgang) oder storniert
                self.broker_stops.geklaert(t212_ticker)
                warten = False
            if ausgang is None and ohne_liste is not None:
                raise ohne_liste                               # verkauft ist nichts, aber vielleicht liegt noch ein Verkauf offen da
        except Exception:
            # Ohne Hinweis auf einen frueheren Verkauf trotzdem verkaufen: Ein Stop-Loss darf nicht an einer Abfrage scheitern. Nur kurz
            # nach einem Neustart neben eigenen Stuecken eines Menschen nicht: Ein Verkauf des vorigen Prozesses kann noch offen sein.
            logger.warning("Verkauf %s: offene Orders oder Historie nicht abrufbar.", t212_ticker, exc_info=True)
            neu = eigene and not notfall and time.time() - self._gestartet < self.broker_stops.UNGEKLAERT_S
            return ("wartet" if warten or neu or (frueher and not frueher.get("nachgesehen")) else "frei"), None
        return ("verkauft", ausgang) if ausgang is not None else ("frei", None)

    def _verkauf_lage_im_notfall(self, trade, t212_ticker: str, settings: dict) -> tuple[str, Optional[OrderAusgang]]:
        """Wie _verkauf_lage. Der Kill-Switch wartet aber hoechstens 15 Sekunden darauf, was aus einem verschwundenen Stop wurde."""
        for _ in range(3):
            lage, ausgang = self._verkauf_lage(trade, t212_ticker, settings, notfall=True)
            if lage != "wartet" or t212_ticker not in self.broker_stops.verschwunden:
                return lage, ausgang
            time.sleep(5.0)
        self.broker_stops.unklar_merken(t212_ticker, self.broker_stops.verschwunden[t212_ticker][0], 0.0)      # Wartezeit vorbei
        return self._verkauf_lage(trade, t212_ticker, settings, notfall=True)

    def _stop_hat_verkauft(self, t212_ticker: str, da: Optional[float], eigene: float, menge: float, settings: dict) -> bool:
        """Kill-Switch: Der Stop im Markt ist verschwunden. Hat er die `menge` Stueck des Bots schon verkauft? Ja, wenn von ihnen nichts mehr im
        Depot liegt, oder wenn die Historie antwortet und ihn nicht kennt: Ein Storno stuende dort sofort. Ja auch, wenn sie ihn erst jetzt als
        ausgefuehrt zeigt, beim Warten eben tat sie das noch nicht. Zeigt das Depot genau die Stuecke
        des Bots und keine eines Menschen, wird nicht gefragt, sondern verkauft: Sind sie doch schon weg, lehnt der Broker ab.
        da: Stueck im Depot, None = nicht abrufbar. eigene: So viele davon gehoeren einem Menschen."""
        if t212_ticker not in self.broker_stops.verschwunden:
            return False
        uebrig = menge if da is None else da - eigene
        if uebrig > menge * 0.999 and (da or 0.0) <= menge * 1.001 and not self._mensch_dabei(t212_ticker, settings):
            return False
        if uebrig <= 1e-4:
            return True
        try:
            ausgang = order_ausgang(self.client, order_id=self.broker_stops.verschwunden[t212_ticker][0])
            return ausgang is None or bool(ausgang.menge)
        except Exception:
            logger.warning("Kill-Switch: Order-Historie zu %s nicht abrufbar.", t212_ticker, exc_info=True)
            return False

    def _noch_im_depot(self, t212_ticker: str, settings: dict, order_id: Optional[str], gesendet: float) -> bool:
        """Liegen nach einem angenommenen Verkauf (order_id, gesendet = Stueckzahl) noch Stuecke im Depot, die niemand als eigene bestaetigt hat?
        Passte die Zahl in eigene_bestaende.json schon vorher nicht zum Depot, darf nur liegen bleiben, was dieser Verkauf uebrig laesst. Sonst
        gilt er bei einer zu hohen Zahl als erledigt, auch wenn Trading 212 ihn verworfen hat."""
        try:
            erlaubt, vorher = self._eigene_bestaende(settings).get(t212_ticker, 0.0), self._stand.get(t212_ticker, (None,))[0]
            if vorher:
                erlaubt = min(erlaubt, max(vorher[0] - gesendet, 0.0))
            pos = self.client.get_position(t212_ticker)
            if pos is None:                                   # ganz verkauft, oder das Depot kam nur leer an
                if self._wartet_noch(order_id):
                    return True
                time.sleep(3.0)                               # und ein zweiter Blick
                pos = self.client.get_position(t212_ticker)
            return pos is not None and pos.quantity > erlaubt + 1e-4
        except Exception:
            logger.warning("Position %s nach dem Verkauf nicht abrufbar.", t212_ticker, exc_info=True)
            return True

    def _wartet_noch(self, order_id: Optional[str]) -> bool:
        """Liegt diese Order noch offen beim Broker (Handel ausgesetzt, Boerse zu)? Nicht abrufbar: nein, dann zaehlt nur das Depot."""
        try:
            return any(isinstance(o, dict) and str(o.get("id")) == str(order_id) for o in self.client.get_open_orders() or [])
        except Exception:
            logger.warning("Order %s: offene Orders nicht abrufbar.", order_id, exc_info=True)
            return False

    def _ausgefuehrt(self, order_id: str, menge: float) -> float:
        """So viele Stueck dieser Verkaufs-Order wurden laut Order-Historie ausgefuehrt. Dort nicht zu finden: alle."""
        try:
            ausgang = order_ausgang(self.client, order_id=order_id)
        except Exception:
            logger.warning("Verkauf %s: ausgefuehrte Menge nicht abrufbar.", order_id, exc_info=True)
            return menge
        return ausgang.menge if ausgang is not None and 0 < ausgang.menge < menge * 0.999 else menge

    @staticmethod
    def _nur_teil(trade, menge: float) -> dict:
        """Der verkaufte Teil eines Journal-Eintrags, so wie _close_in_journal ihn schliesst. Der Rest bleibt als eigener Eintrag offen."""
        ganz = menge >= abs(trade["quantity"]) - 1e-6
        return dict(trade) if ganz else {**dict(trade), "quantity": menge, "teil": menge}

    def _teil_buchen(self, trade, t212_ticker: str, menge: float, price: float, reason: str, order_id: Optional[str], settings: dict,
                     signal_price: Optional[float], price_source: Optional[str]) -> Optional[dict]:
        """Nur `menge` Stueck des Trades sind verkauft, den Rest der Order hat der Broker verworfen. Bucht den Teil und meldet es.
        Rueckgabe: der Trade mit dem Rest, der offen bleibt. None = Journal nicht beschreibbar."""
        ganz = abs(trade["quantity"])
        if self._close_in_journal(self._nur_teil(trade, menge), t212_ticker, price, f"{reason} | nur {menge:g} von {ganz:g} Stück ausgeführt",
                                  order_id, settings, signal_price=signal_price, price_source=price_source) is None:
            return None
        logger.warning("%s: nur %g von %g Stueck verkauft (Order %s), der Rest bleibt offen.", t212_ticker, menge, ganz, order_id)
        # War es der Stop im Markt, ist er damit erledigt. Sonst wartet der Bot weiter auf ihn, und der Rest bekommt nie einen neuen.
        if str((self.broker_stops.record(t212_ticker) or {}).get("id")) == str(order_id):
            self.broker_stops.forget(t212_ticker)
        if self.broker_stops.verschwunden.get(t212_ticker, ("",))[0] == str(order_id):
            self.broker_stops.geklaert(t212_ticker)
        self._notify_selten(f"teil:{order_id}", f"Trading212-Bot: Verkauf {t212_ticker} nur zum Teil ausgeführt",
                            f"{menge:g} von {ganz:g} Stück sind verkauft. Der Trade bleibt mit dem Rest offen.", settings)
        return {**dict(trade), "quantity": ganz - menge}

    def _verkaufen(self, t212_ticker: str, quantity: float, eigene: float = 0.0, unklar: bool = False,
                   alles: bool = False, grund: str = "") -> tuple[Optional[str], float, float]:
        """Verkauft per Marktorder. Rueckgabe: (Order-ID, verkaufte Menge, Rest). Verkauft 0 = die Position ist beim Broker weg. Rest =
        so viele Stuecke des Bots liegen danach noch im Depot. Ist beides zusammen weniger als quantity, war weniger da als gedacht.

        Trading 212 antwortet in zwei sehr verschiedenen Faellen mit 'selling-equity-not-owned': Die Position ist weg,
        oder ihre Stuecke sind noch fuer eine andere Order reserviert (Storno des Stops gescheitert oder noch nicht
        durch). Deshalb erst nachsehen. Ist sie noch da, wird unser Stop storniert und genau EINMAL erneut gesendet.
        Das ist keine doppelte Order: Die erste wurde eindeutig abgelehnt. Hilft auch das nicht, kommt ein Fehler,
        der Trade bleibt offen und der naechste Durchlauf versucht es wieder.

        eigene: So viele Stuecke im Depot gehoeren einem Menschen. Sie bleiben liegen, wenn beim Broker weniger da ist, als der Bot
        verkaufen will, und bei unklar=True (siehe _ausgang_unklar) immer. Sonst wird genau die Menge des Bots verkauft: Immer „Depot
        minus eigene“ zu rechnen waere falsch, ist der Eintrag in eigene_bestaende.json veraltet, bliebe ein Teil der Position liegen.
        Passt bei unklar=True das Depot nicht zum Journal, wird erst abgewartet (_abwarten): Was da liegt, hat vielleicht gerade ein
        Mensch gekauft und noch nicht bestaetigt. Dasselbe gilt immer, wenn der Broker ablehnt, weil weniger da ist: Hat der Stop oder
        ein Verkauf kurz vor einem Neustart schon alles verkauft, gehoert der Rest einem Menschen. Hat ein Mensch Stuecke des Bots
        verkauft, gehoert er dem Bot. Meist steht das nach einer Minute in der Historie, dann bucht es der Abgleich. Findet der
        _FEHLT_DURCHLAEUFE lang nichts, wird der Rest verkauft.
        alles: Notverkauf samt der Stuecke des Menschen, dann ist egal, wem der Rest gehoert.
        grund: Damit steht der Verkauf in _verkauf_unklar, schon bevor er rausgeht und bis er im Journal steht. Stirbt der Bot
        dazwischen, weiss er es nach dem Neustart noch."""
        ganz = menge = abs(quantity)
        rest, frueher = 0.0, self._verkauf_unklar.get(t212_ticker)
        if alles:
            eigene, unklar = 0.0, False

        def vermerken(order_id: Optional[str]) -> None:
            if grund:
                self._verkauf_unklar[t212_ticker] = {"order_id": order_id, "zeit": time.time(), "grund": grund, "menge": menge}

        def nicht_senden(da: float) -> Trading212ApiError:
            return Trading212ApiError(f"Verkauf {t212_ticker} nicht gesendet: Im Depot liegen {da:g} Stück, erwartet waren {ganz + eigene:g}. "
                                      f"Vermutlich ist die Position des Bots schon verkauft (Stop im Markt?). Was noch da ist, gehört dann dir.")
        if unklar:
            try:
                pos = self.client.get_position(t212_ticker)
            except Exception:
                if eigene:
                    raise                                       # Trade offen lassen
                logger.warning("Verkauf %s: Depot nicht abrufbar, der Broker entscheidet.", t212_ticker, exc_info=True)
            else:
                da = pos.quantity if pos is not None else 0.0
                if abs(da - eigene - ganz) > ganz * 0.001 and (not eigene and self._gerade_gehandelt(t212_ticker) or self._abwarten(t212_ticker)):
                    raise nicht_senden(da)
                if eigene:
                    menge = min(menge, round(da - eigene, 6))
                    rest = ganz - menge
        for versuch in (1, 2):
            if menge <= 1e-6:
                raise Trading212ApiError(f"Verkauf {t212_ticker} nicht gesendet: Im Depot liegen nur noch die Stücke, die laut "
                                         f"data/eigene_bestaende.json dir gehören. Stimmt der Eintrag noch?")
            vermerken(None)
            try:
                order = self.client.place_market_order(t212_ticker, -menge)
                vermerken(order.order_id)
                return order.order_id, abs(order.menge) or menge, rest
            except OrderStatusUnknownError:
                raise                                           # Ist er angekommen? Der Vermerk bleibt.
            except Trading212ApiError as exc:
                if grund:                                       # eindeutig nicht verkauft: Es gilt wieder, was vorher galt
                    self._verkauf_unklar.pop(t212_ticker)
                    if frueher:
                        self._verkauf_unklar[t212_ticker] = frueher
                if "selling-equity-not-owned" not in str(exc):
                    raise
                pos = self.client.get_position(t212_ticker)     # nicht abrufbar -> Fehler, also Trade offen lassen
                laut_fehler = re.search(r"owned: ?(\d+(?:\.\d+)?)", str(exc))      # der Broker nennt den Bestand
                da = max(pos.quantity if pos is not None else 0.0, float(laut_fehler[1]) if laut_fehler else 0.0)
                fehlt = da < ganz - 1e-6                        # dem Bot fehlen Stuecke, selbst wenn alle im Depot seine waeren
                if da <= 0 or (fehlt and da - eigene <= 1e-6 and not unklar):
                    return None, 0.0, 0.0
                if da < ganz * 0.999 and not alles and (self._abwarten(t212_ticker)
                                                        or self._teil_fehlt.get(t212_ticker, 0) < self._FEHLT_DURCHLAEUFE):
                    raise nicht_senden(da) from exc
                if versuch == 2:
                    raise Trading212ApiError(
                        f"Verkauf {t212_ticker} abgelehnt, obwohl die Position noch da ist. "
                        f"Die Stücke sind vermutlich für eine andere Order reserviert.", exc.status_code) from exc
                logger.warning("Verkauf %s abgelehnt, die Position ist aber noch da: Stop stornieren, ein neuer Versuch.", t212_ticker)
                self.broker_stops.release(t212_ticker, quantity, mensch=not alles and (eigene > 0 or t212_ticker in self._fremd_zaehler))
                if alles and laut_fehler:                       # das Depot hinkt evtl. nach, dann nennt der Broker weniger
                    menge = min(menge, float(laut_fehler[1]) or menge)
                if fehlt:                                       # ein Mensch hat evtl. schon einen Teil verkauft
                    menge, rest = min(menge, round(da - eigene, 6)), 0.0

    @_einzeln
    def _exit_position(self, open_trade, t212_ticker: str, price: float, reason: str, settings: dict,
                       signal_price: Optional[float] = None, nur_klaeren: bool = False) -> bool:
        """Verkauft und schliesst den Trade im Journal. True = geschlossen. False = noch nicht verkauft, Trade bleibt offen.
        nur_klaeren: keinen neuen Verkauf senden, nur nachsehen, was aus dem letzten geworden ist."""
        quantity = open_trade["quantity"]
        order_id = None
        price_source = None
        lage, ausgang = "frei", None
        eigene = self._eigene_bestaende(settings).get(t212_ticker, 0.0)
        if not self.dry_run:
            if not nur_klaeren or self._mensch_dabei(t212_ticker, settings):      # nur nachsehen: Der Stop schuetzt weiter
                self._stop_stornieren(t212_ticker, settings)
            lage, ausgang = self._verkauf_lage(open_trade, t212_ticker, settings)
            if lage == "wartet":
                self._notify_selten(f"verkauf:{t212_ticker}", f"Trading212-Bot: Verkauf {t212_ticker} wartet",
                                    "Der Verkauf (oder der Stop im Markt) ist gesendet, aber noch nicht ausgeführt (Handel ausgesetzt?) "
                                    "oder gerade nicht prüfbar. Der Trade bleibt offen, der Bot sendet keinen zweiten.", settings)
                return False
            unklar, frueher = self._ausgang_unklar(t212_ticker, eigene), self._verkauf_unklar.pop(t212_ticker, None)
            if frueher and not frueher["order_id"] and time.time() - frueher["zeit"] < self.broker_stops.UNGEKLAERT_S:
                # Ohne Antwort, und die Historie zeigt nichts: wohl nie angekommen, oder sie hinkt nach. Noch 10 Minuten lang wird nur
                # verkauft, wenn das Depot dazu passt.
                self._verkauf_unklar[t212_ticker] = {**frueher, "nachgesehen": True}
        if lage == "frei" and not nur_klaeren and not self.dry_run and self._mensch_dabei(t212_ticker, settings):
            von_hand = self._handverkauf_buchen(open_trade, t212_ticker, None, quantity, settings)
            if von_hand is None:
                return False                                   # er hat in der letzten Minute verkauft: Naechster Durchlauf, dann steht fest, wie viel
            if von_hand:
                # Er hat seit dem Abgleich am Anfang dieses Durchlaufs Stuecke des Bots verkauft. Die volle Menge ginge jetzt auf seine Kosten.
                rest_trade = next((dict(t) for t in self.journal.get_all_open_trades() if t["id"] == open_trade["id"]), None)
                if rest_trade is None:
                    return True
                if rest_trade["quantity"] >= quantity:
                    return False                               # Journal nicht beschreibbar: naechster Durchlauf
                open_trade, quantity = rest_trade, rest_trade["quantity"]
        if lage == "verkauft" and self._nur_ein_teil(t212_ticker, ausgang, quantity):
            # Ein frueherer Verkauf ging nur zum Teil durch: erst diesen Teil buchen, dann den Rest wie gewohnt verkaufen.
            kurs = self._extract_fill_price(ausgang.eintrag)
            open_trade = self._teil_buchen(open_trade, t212_ticker, ausgang.menge, kurs or price, reason, ausgang.order_id, settings,
                                           signal_price, "broker" if kurs else "schaetzung")
            if open_trade is None:
                return False
            quantity, lage = open_trade["quantity"], "frei"
        if lage == "verkauft":
            order_id, kurs = ausgang.order_id, self._extract_fill_price(ausgang.eintrag)
            price, price_source = (kurs, "broker") if kurs else (price, "schaetzung")
            logger.warning("%s ist laut Order-Historie schon verkauft (Order %s) - kein zweiter Verkauf.", t212_ticker, order_id)
        elif nur_klaeren:
            return False
        elif not self.dry_run:
            try:
                cash_before = None
                try:
                    cash_before = self.client.get_account_cash().free
                except Exception:
                    pass
                if self._stop_event.is_set():
                    return False      # Kill-Switch gedrueckt: Der verkauft alles, was im Journal offen ist. Nie beide.
                order_id, menge, rest = self._verkaufen(t212_ticker, quantity, eigene, unklar, grund=reason)
            except OrderStatusUnknownError:
                # Unklar, ob verkauft wurde. Kein sofortiger zweiter Versuch hier. Der naechste Durchlauf sieht erst nach,
                # ob der Verkauf beim Broker wartet oder schon ausgefuehrt ist (_verkauf_lage).
                notify(f"Trading212-Bot: Verkauf {t212_ticker} unklar - bitte prüfen",
                       "Die Antwort von Trading 212 fehlte. Der Bot sieht im nächsten Durchlauf nach, was daraus wurde.",
                       enabled=settings.get("desktop_notifications_enabled", True))
                raise
            except Trading212ApiError as exc:
                if not self.client.unverkaeuflich(t212_ticker, quantity):
                    self._notify_selten(f"verkauf-nein:{t212_ticker}", f"Trading212-Bot: Verkauf {t212_ticker} klappt nicht",
                                        f"{exc} Der Trade bleibt offen, der Bot versucht es in jedem Durchlauf wieder. "
                                        f"Bitte in der App nachsehen.", settings)
                    raise
                menge = None                                    # das klappt nie: austragen, dann meldet der Bot sie als unbekannte Stuecke
            if menge is None:
                logger.warning("%s: %g Stueck sind zu wenig fuer eine Order, sie bleiben im Depot.", t212_ticker, quantity)
                reason = f"{reason} | {abs(quantity):g} Stück sind zu wenig für eine Order und liegen noch im Depot"
            elif menge == 0:
                logger.warning("%s beim Broker nicht (mehr) vorhanden - schliesse Journal-Eintrag ab.", t212_ticker)
                reason = f"{reason} | Position beim Broker bereits geschlossen (abgeglichen)"
            else:
                if menge + rest < abs(quantity) * 0.999:
                    reason = f"{reason} | nur noch {menge + rest:g} von {abs(quantity):g} Stück waren da"
                price, price_source = self._sell_fill_price(order_id, t212_ticker, menge, cash_before, price)
                if price_source == "schaetzung" and self._noch_im_depot(t212_ticker, settings, order_id, menge):
                    # Angenommen ist nicht ausgefuehrt: Der Handel kann ausgesetzt sein, oder der Broker verwirft die Order noch. Der
                    # Vermerk aus _verkaufen bleibt deshalb stehen.
                    self._notify_selten(f"verkauf:{t212_ticker}", f"Trading212-Bot: Verkauf {t212_ticker} wartet",
                                        "Trading 212 hat den Verkauf angenommen, aber noch nicht ausgeführt (Handel ausgesetzt?). "
                                        "Der Trade bleibt offen, bis er ausgeführt ist. Wird er verworfen, verkauft der Bot neu.", settings)
                    return False
                verkauft = self._ausgefuehrt(order_id, menge) if price_source == "broker" else menge
                if verkauft < menge or rest > abs(quantity) * 0.001:      # den Rest verkauft der naechste Durchlauf, oder er sagt, woran es liegt
                    self._teil_buchen(open_trade, t212_ticker, verkauft, price, reason, order_id, settings, signal_price, price_source)
                    return False

        pnl_abs = self._close_in_journal(open_trade, t212_ticker, price, reason, order_id, settings,
                                         signal_price=signal_price, price_source=price_source)
        if pnl_abs is None:
            return False
        logger.info("SELL %s x%.4f @ %.4f (%s) dry_run=%s netto_pnl=%.4f", t212_ticker, quantity, price, reason,
                    self.dry_run, pnl_abs)

        notify(
            f"Trading212-Bot: Verkauf {t212_ticker}",
            f"{quantity:g} Stk @ {price:.2f} | Grund: {reason} | P&L (netto, inkl. Gebühr): {pnl_abs:+.2f}",
            enabled=settings.get("desktop_notifications_enabled", True),
        )
        return True

    _FEHLT_DURCHLAEUFE = 10      # so oft in Folge muessen Stuecke ohne Beleg fehlen, bevor der Bot das ernst nimmt

    def _reconcile_journal(self, positions, settings: dict, investiert: float = 0.0) -> None:
        """Gleicht offene Journal-Trades mit dem Broker-Portfolio ab. Steht der Verkauf in der Order-Historie (Stop im Markt
        ausgeloest, in der App verkauft), wird der Trade mit dem echten Kurs geschlossen. Ohne solchen Beleg erst, wenn die
        Position beim Broker _FEHLT_DURCHLAEUFE lang ganz fehlt, auch ihr Stop nicht mehr im Markt liegt und der Kontostand nicht
        widerspricht (investiert: so viel Geld steckt laut Trading 212 in Wertpapieren). Schliesst der Bot zu frueh, wird es teuer:
        Das Depot kam nur leer oder verspaetet an, der Stop wird storniert, und er kauft die naechste Aktie."""
        if self.dry_run:
            return
        depot = {p.ticker: p for p in positions if abs(p.quantity) > 0}
        # ETF-Bestaende prueft app/etf_modus.py selbst (mehrere Eintraege je Ticker, Teilverkaeufe)
        open_trades = [dict(t) for t in self.journal.get_all_open_trades() if not ist_etf_trade(t)]
        open_tickers = {t["ticker"] for t in open_trades}
        for tk in list(self._missing_counts):
            if tk not in open_tickers or tk in depot:
                self._missing_counts.pop(tk, None)
        for zaehler in (self._teil_fehlt, self._beleg_unsicher, self._stand):
            for tk in set(zaehler) - open_tickers:
                zaehler.pop(tk)
        self._nicht_gebucht &= open_tickers
        for tk in set(self.broker_stops.verschwunden) - open_tickers:
            self.broker_stops.geklaert(tk)
        for tk in set(self._verkauf_unklar) - open_tickers:
            self._verkauf_unklar.pop(tk)
        for tk, verkauf in list(self._verkauf_unklar.items()):
            if verkauf.get("nachgesehen") and time.time() - verkauf["zeit"] >= self.broker_stops.UNGEKLAERT_S:
                self._verkauf_unklar.pop(tk)      # kam nie an
        # Eigene Stuecke eines Menschen im selben Titel zaehlen nicht als Bestand des Bots.
        eigene = self._eigene_bestaende(settings)
        for trade in open_trades:
            tk = trade["ticker"]
            vom_bot = sum(abs(t["quantity"]) for t in open_trades if t["ticker"] == tk)
            da = abs(depot[tk].quantity) if tk in depot else 0.0
            fehlt = vom_bot - (da - eigene.get(tk, 0.0))
            if fehlt <= 1e-4 and self._stop_verkauf_buchen(trade, tk, settings):
                continue
            if tk in depot and tk not in eigene and vom_bot == abs(trade["quantity"]) and self._split_buchen(trade, depot[tk], settings):
                continue
            verkauf_laeuft = tk in self._verkauf_unklar      # der eigene Verkauf ist noch nicht fertig, deshalb passt das Depot nicht
            if fehlt <= 1e-4:
                self._teil_fehlt.pop(tk, None)
                if fehlt >= -1e-4:
                    self._beleg_unsicher.pop(tk, None)
                    self._stand.pop(tk, None)
                elif not verkauf_laeuft:      # mehr da als bekannt: Hat er welche vom Bot verkauft und danach eigene gekauft?
                    self._handverkauf_buchen(trade, tk, da, vom_bot, settings)
                continue
            gebucht = self._abgleich_mit_historie(trade, tk, settings)
            if gebucht is None:
                self._stand_merken(tk, da, eigene.get(tk, 0.0), vom_bot, None)
            # Antwortet die Historie nicht (None), ist auch nicht ausgeschlossen, dass der Bot selbst verkauft hat: keinen Handverkauf vermuten.
            if gebucht or (gebucht is not None and not verkauf_laeuft and self._handverkauf_buchen(trade, tk, da, vom_bot, settings)):
                continue
            if tk in depot:
                if not verkauf_laeuft and not (gebucht is not None and self._kauf_nachrechnen(trade, settings)):
                    self._teil_fehlt_melden(trade, tk, min(fehlt, abs(trade["quantity"])), da < vom_bot - 1e-4, settings)
                continue
            self._missing_counts[tk] = self._missing_counts.get(tk, 0) + 1
            if self._missing_counts[tk] < self._FEHLT_DURCHLAEUFE:
                continue
            stop_da = self._stop_liegt_noch(tk)
            if stop_da or (not depot and investiert > self._MINDESTWERT):
                dagegen = "der Stop dazu liegt aber noch im Markt" if stop_da else "laut Kontostand steckt aber noch Geld in Wertpapieren"
                self._notify_selten(f"depot:{tk}", f"Trading212-Bot: {tk} fehlt im Depot",
                                    f"Trading 212 zeigt die Position gerade nicht, {dagegen}. Der Trade bleibt offen. "
                                    f"Bitte in der App nachsehen.", settings)
                continue
            sig = self.state.last_signals.get(tk) or {}
            price = sig.get("price") or 0.0
            note = "letzter Signal-Preis"
            if price <= 0:
                price = trade.get("stop_loss") or trade["entry_price"]
                note = "Stop-Preis als Naeherung"
            rec = self.broker_stops.record(tk)
            if rec:
                price = float(rec["price"])
                note = "Stop im Markt ausgeloest, Preis = Stop-Preis, tatsaechlicher Fill ggf. abweichend"
            reason = f"Abgleich: Position beim Broker nicht mehr vorhanden (Exit-Preis geschaetzt: {note})"
            logger.warning("Journal-Abgleich: %s offen im Journal, aber nicht beim Broker -> schliesse (%.4f)", tk, price)
            with self._order_lock:                  # siehe _abgleich_mit_historie
                if self._stop_event.is_set() or self._close_in_journal(trade, tk, price, reason, None, settings, price_source="schaetzung") is None:
                    continue
            self._missing_counts.pop(tk, None)      # den Stop raeumt _verwaiste_stops_stornieren weg
            notify(
                f"Trading212-Bot: Journal abgeglichen {tk}",
                "Position war beim Broker schon geschlossen, Journal wurde angepasst (Preis geschaetzt).",
                enabled=settings.get("desktop_notifications_enabled", True),
            )

    def _stop_verkauf_buchen(self, trade: dict, tk: str, settings: dict) -> bool:
        """Im Depot fehlt nichts, der Stop des Bots hat aber ausgeloest, oder er ist verschwunden. Zeigt die Order-Historie, dass er verkauft hat,
        ist der Trade zu: Was noch da liegt, hat ein Mensch gekauft und nicht eingetragen, oder das Depot hinkt nach. Ohne diesen Blick setzte der
        Bot nach zehn Minuten einen neuen Stop, und der verkaufte beim naechsten Rueckgang die Stuecke des Menschen. True = gebucht."""
        rec = self.broker_stops.record(tk) or {}
        nummer = rec["id"] if rec.get("ausgeloest") else self.broker_stops.verschwunden.get(tk, ("",))[0]
        if not nummer:
            return False
        try:
            gebucht = {nr for t in self.journal.get_trades(limit=50) for nr in str(t["t212_exit_order_id"] or "").split(",")}
            ausgang = order_ausgang(self.client, order_id=str(nummer), ohne=gebucht)      # gebucht: Er gehoerte zu einem frueheren Trade
        except Exception:
            logger.warning("Stop %s: Order-Historie nicht abrufbar.", tk, exc_info=True)
            return False
        kurs = self._extract_fill_price(ausgang.eintrag) if ausgang is not None and ausgang.menge else None
        if not kurs:
            return False
        with self._order_lock:                    # siehe _abgleich_mit_historie
            return not self._stop_event.is_set() and self._verkauf_aus_historie_buchen(trade, tk, ausgang, kurs, settings)

    def _stop_liegt_noch(self, tk: str) -> bool:
        """Liegt unser Stop zu diesem Titel noch offen beim Broker? Dann sind die Stuecke noch da. Nicht abrufbar: im Zweifel ja."""
        rec = self.broker_stops.record(tk)
        if not rec:
            return False
        try:
            return any(isinstance(o, dict) and str(o.get("id")) == str(rec["id"]) for o in self.client.get_open_orders() or [])
        except Exception:
            logger.warning("Stop %s: offene Orders nicht abrufbar.", tk, exc_info=True)
            return True

    def _split_buchen(self, trade: dict, pos, settings: dict) -> bool:
        """Aktiensplit: andere Stueckzahl, aber derselbe eingesetzte Betrag. Bei Kauf oder Verkauf von Hand aendert er sich. Das Journal
        wird angepasst, samt Stop. Sonst laege der Kurs unter dem alten Stop, und der Bot verkaufte einen Teil davon.
        Es zaehlt jeder Split ab 9 %, also auch 3 zu 2, 5 zu 4 und 11 zu 10. Je kleiner er ist, desto genauer muss der Betrag passen: Sonst ginge
        auch ein kleiner Kauf von Hand als Split durch, und der Bot hielte die Stuecke des Menschen fuer seine. Aus demselben Grund darf seit
        dem Kauf nichts gehandelt worden sein, was nicht im Journal steht (siehe _gehandelt)."""
        menge = abs(trade["quantity"])
        faktor, einsatz = pos.quantity / menge, menge * float(trade["entry_price"])
        spielraum = min(0.05, abs(faktor - 1) / 4)
        if abs(faktor - 1) < 0.09 or einsatz <= 0 or abs(pos.quantity * float(pos.average_price or 0.0) / einsatz - 1) > spielraum:
            return False
        if self._gehandelt(trade["ticker"], datetime.fromisoformat(trade["entry_time"]).timestamp() - 2.0, lambda: {
                nr for t in self.journal.get_trades(limit=50) for feld in ("t212_entry_order_id", "t212_exit_order_id") for nr in str(t[feld] or "").split(",")}):
            return False
        self.journal.scale_trade(trade["id"], faktor)
        logger.warning("Aktiensplit %s: aus %g werden %g Stueck.", trade["ticker"], menge, pos.quantity)
        notify(f"Trading212-Bot: Aktiensplit {trade['ticker']}",
               f"Aus {menge:g} wurden {pos.quantity:g} Stück bei gleichem Einsatz. Journal und Stop sind angepasst.",
               enabled=settings.get("desktop_notifications_enabled", True))
        return True

    def _gehandelt(self, tk: str, seit: float, bekannt: Callable[[], Collection[str]]) -> bool:
        """Wurde in diesem Titel seit `seit` gekauft oder verkauft, ohne dass es im Journal steht? Dann ist eine andere Stueckzahl beim selben
        Betrag kein Aktiensplit: Eben hat der Stop verkauft, oder ein Mensch in der App, und gleich danach hat ein Mensch fuer fast denselben
        Betrag gekauft. Was sich aufhebt, zaehlt nicht, und Kaeufe ueber die API auch nicht, die sind vom Bot. Was Trading 212 selbst gebucht
        hat, erst recht nicht: Das kann der Split sein. Antwortet die Historie nicht, gilt es als Split: Bliebe das Journal beim alten Stop,
        verkaufte der Bot nach einem echten sofort."""
        try:
            orders, schon = orders_laut_historie(self.client, tk, seit)[0], bekannt()
        except Exception:
            logger.warning("%s: sieht nach einem Aktiensplit aus. Ob gehandelt wurde, ist offen, die Order-Historie ist nicht abrufbar.", tk, exc_info=True)
            return False
        return abs(sum(v.menge if bestellt > 0 else -v.menge for v, bestellt, _ in orders
                       if v.order_id not in schon and herkunft(v.eintrag) != "SYSTEM"
                       and (bestellt < 0 or von_mensch(v.eintrag) is not False))) > 1e-4

    _VON_HAND = "Abgleich: von Hand verkauft"      # so heisst der Grund im Journal

    def _handverkauf(self, tk: str, vom_bot: float, depot: Optional[float], seit: float, bekannt: Collection[str], ersatzkurs: float,
                     settings: dict, schon: float = 0.0, ausgetragen: Collection[str] = (),
                     hatte: Callable[[float], float] = lambda wann: 0.0, vorher_eigene: bool = False,
                     geloescht: float = 0.0, anfangs: Optional[float] = None) -> tuple[float, str, float, bool, bool]:
        """Hat ein Mensch in der App oder auf der Webseite Stuecke des Bots verkauft? (Kurs, Order-IDs, Stueck, sicher, erklaert), 0 Stueck = nein.
        sicher = False: Die Historie erklaert nur einen Teil von dem, was im Depot fehlt, oder er hat die Datei erst in der letzten Minute
        gespeichert. Dann steht wohl noch nicht alles in der Historie, was er getan hat.
        erklaert: Zusammen mit seinen eigenen Orders passt jetzt genau, was im Depot liegt.
        Er kann im selben Titel eigene halten und dazwischen gekauft haben. Deshalb werden seine Orders seit dem Kauf des Bots
        nachgespielt: Bis zum letzten Speichern von data/eigene_bestaende.json gilt, was dort steht. So viele hatte er da selbst, was er
        darueber hinaus verkauft hat, waren Stuecke des Bots. Nach dem Speichern verkauft er zuerst eigene, dann die des Bots. Nur wenn
        er genau so viele verkauft, wie der Bot in dem Moment hielt, meint er die des Bots.
        Eigene aus der Zeit vor dem Kauf des Bots hat er nicht, der Bot kauft nur Titel, von denen nichts im Depot liegt. Ausnahme:
        vorher_eigene (ETF-Modus). Wie viele es beim Kauf waren, steht in anfangs. Bei None gilt die Datei. Hat er die seit dem Kauf geaendert,
        weiss es der Bot nicht mehr. Dann, oder wenn die Historie nicht so weit zurueckreicht, zaehlt hoechstens, was im Depot fehlt: Was dort ueber
        seine eigenen hinausgeht, gehoert dem Bot. Sonst gelten die Orders, das Depot kann ein paar Sekunden nachhinken. depot = None: nicht abgefragt.
        bekannt: Orders des Bots. schon, ausgetragen: Stueck und Order-IDs von Hand-Verkaeufen, die nicht mehr im Journal offen sind.
        hatte(Zeit): so viele Stueck hielt der Bot da. geloescht: Seit dann fehlt die Datei, vorher standen eigene darin. Zaehlt wie {} gespeichert.
        Im ETF-Modus zaehlt keine Order, die ueber die API kam: Die ist vom Bot, auch wenn er ihre Nummer nie erfahren hat.
        ersatzkurs: falls die Historie keinen Kurs nennt. Wirft, wenn sie nicht abrufbar ist."""
        seine, gespeichert = self._eigene_bestaende(settings).get(tk, 0.0), self._eigene_gespeichert() or geloescht
        eben = abs(time.time() - gespeichert) < 60.0                    # abs: Ein Zeitstempel in der Zukunft gilt nicht als frisch
        uhr = getattr(self.client, "uhr_abstand", None) or 0.0
        gespeichert += uhr if abs(uhr) > 5.0 else 0.0                   # nach der Uhr von Trading 212, wie seine Orders. Weniger ist nur ungenau gemessen
        # Seine Orders zaehlen schon kurz vor dem Eintrag im Journal: Er kann gekauft haben, waehrend die Order des Bots lief.
        gefunden, vollstaendig = orders_laut_historie(self.client, tk, seit - 300.0, bekannt)
        alle = [(ausgang, bestellt > 0, wann) for ausgang, bestellt, wann in reversed(gefunden)      # aelteste zuerst
                if not vorher_eigene or von_mensch(ausgang.eintrag) is not False]
        # anfangs: so viele eigene hatte er, als der Kauf des Bots ins Journal kam. Bis dahin konnte er nur eigene verkaufen.
        unbekannt = anfangs is None and vorher_eigene and gespeichert >= seit
        if anfangs is None:
            anfangs = seine if gespeichert < seit else 0.0
            for ausgang, kauf, wann in alle:
                if wann < seit and (wann > gespeichert or gespeichert >= seit):
                    anfangs = max(anfangs + (ausgang.menge if kauf else -ausgang.menge), 0.0)
        orders = [o for o in alle if o[2] >= seit]
        if gespeichert < seit:
            seine = anfangs
        if vorher_eigene and depot is not None:
            # Passt alles genau, wenn seine ersten Orders nach dem Speichern schon in der Datei standen? Dann fehlt dem Bot nichts: Er hat sie vorher
            # eingetragen, die Uhr hier ging damals falsch, oder er hat gleich zurueckgekauft, was er verkauft hatte.
            nach = [ausgang.menge if kauf else -ausgang.menge for ausgang, kauf, wann in orders if wann > gespeichert]
            for n in range(1, len(nach) + 1):
                stand = [seine + sum(nach[n:m]) for m in range(n, len(nach) + 1)]      # so viele hatte er dann nach jeder der uebrigen Orders
                if min(stand) > -1e-6 and abs(depot - vom_bot - stand[-1]) <= 1e-4:
                    return ersatzkurs, "", 0.0, False, True
        verkauft: list[tuple[float, OrderAusgang, float]] = []        # (wann, Order, davon Stuecke des Bots)
        vorher = [o for o in orders if o[2] <= gespeichert]
        offen = seine - anfangs + sum(-ausgang.menge if kauf else ausgang.menge for ausgang, kauf, _ in vorher)
        for ausgang, kauf, wann in reversed(vorher):
            if not kauf and offen > 1e-6:
                verkauft.append((wann, ausgang, min(offen, ausgang.menge)))
                offen -= ausgang.menge
        frisch = bool(verkauft) and eben
        for ausgang, kauf, wann in orders:
            if wann <= gespeichert:
                continue
            if not kauf and abs(ausgang.menge - hatte(wann)) <= 1e-4:
                verkauft.append((wann, ausgang, ausgang.menge))
                continue
            seine += ausgang.menge if kauf else -ausgang.menge
            if seine < -1e-6:
                verkauft.append((wann, ausgang, -seine))
            seine = max(seine, 0.0)
        belegt = sum(stueck for _, _, stueck in verkauft) - schon
        fehlt = vom_bot - max(depot - seine, 0.0) if depot is not None else belegt if vollstaendig else 0.0
        gerundet = abs(belegt - fehlt) <= abs(fehlt) * 0.002 + 1e-6
        orders_gelten = vollstaendig and not unbekannt
        menge = round(fehlt if gerundet else min(belegt, vom_bot if orders_gelten else fehlt), 6)
        menge = menge if menge > 1e-4 else 0.0
        erklaert = depot is not None and abs(depot - seine - (vom_bot - menge)) <= vom_bot * 0.002 + 1e-4
        if not menge:
            return ersatzkurs, "", 0.0, False, erklaert
        # Kurs und Nummern: die letzten Verkaeufe, bis die Menge voll ist. Davor kann er im selben Titel laengst eigene verkauft haben.
        neu, erloes, ids, rest = [v for v in verkauft if v[1].order_id not in ausgetragen] or verkauft, 0.0, [], menge
        for _, ausgang, stueck in sorted(neu, key=lambda v: v[0], reverse=True):
            if rest > 1e-6:
                erloes += min(stueck, rest) * (self._extract_fill_price(ausgang.eintrag) or ersatzkurs)
                ids.insert(0, ausgang.order_id)
                rest -= min(stueck, rest)
        return erloes / (menge - rest), ",".join(ids), menge, fehlt - menge <= 1e-4 and not frisch, erklaert

    def _beleg_handverkauf(self, trade: dict, tk: str, da: Optional[float], vom_bot: float, settings: dict,
                           vom_bot_verkauft: str = "") -> Optional[tuple[float, str, float, bool, bool]]:
        """_handverkauf fuer einen Trade aus dem Journal. da: Stueck im Depot (None = nicht abgefragt), vom_bot: so viele davon gehoeren
        laut Journal dem Bot. None = die Historie ist nicht abrufbar. vom_bot_verkauft: Nummer einer Order des Bots, die
        gerade erst gefunden wurde und noch nicht im Journal steht."""
        def nummern(t: dict, feld: str) -> set[str]:
            return set(str(t[feld] or "").split(",")) - {""}

        def hatte(wann: float) -> float:
            return sum(abs(t["quantity"]) for t in teile if not t["exit_time"] or datetime.fromisoformat(t["exit_time"]).timestamp() > wann)
        try:
            trades = [dict(t) for t in self.journal.get_trades(limit=50)]
            teile = [t for t in trades if t["ticker"] == tk and t["entry_time"] == trade["entry_time"]]      # derselbe Kauf
            von_hand = [t for t in teile if str(t["exit_reason"] or "").startswith(self._VON_HAND)]
            ausgetragen = {nr for t in von_hand for nr in nummern(t, "t212_exit_order_id")}
            bekannt = {nr for t in trades for feld in ("t212_entry_order_id", "t212_exit_order_id") for nr in nummern(t, feld)} - ausgetragen
            bekannt.add(vom_bot_verkauft)
            kurs = float((self.state.last_signals.get(tk) or {}).get("price") or 0.0) or float(trade["entry_price"])
            return self._handverkauf(tk, vom_bot, da, datetime.fromisoformat(trade["entry_time"]).timestamp() - 2.0,
                                     bekannt | set(self._offene_verkaeufe(tk)), kurs, settings, sum(abs(t["quantity"]) for t in von_hand),
                                     ausgetragen, hatte)
        except Exception:
            logger.warning("Verkauf %s: Order-Historie nicht abrufbar.", tk, exc_info=True)
            return None

    def _handverkauf_buchen(self, trade: dict, tk: str, da: Optional[float], vom_bot: float, settings: dict) -> Optional[bool]:
        """Hat ein Mensch Stuecke des Bots in der App verkauft, traegt der Bot sie aus und setzt den Stop fuer den Rest neu. False = dafuer
        gibt es keinen Beleg, None = der Beleg ist noch unsicher, oder der Kill-Switch laeuft. da, vom_bot: siehe _beleg_handverkauf.
        Ist der Beleg unsicher (siehe _handverkauf), wartet er bis zu vier Durchlaeufe auf die Historie. Mit einer zu kleinen Zahl laege der
        neue Stop zum Teil auf Stuecken des Menschen. Bis dahin bleibt der alte Stop, wie er ist."""
        beleg = self._beleg_handverkauf(trade, tk, da, vom_bot, settings)
        if da is not None:
            self._stand_merken(tk, da, self._eigene_bestaende(settings).get(tk, 0.0), vom_bot, beleg[4] if beleg else None)
        if not beleg or not beleg[2]:
            return False
        if not beleg[3]:
            self._beleg_unsicher[tk] = self._beleg_unsicher.get(tk, 0) + 1
            if self._beleg_unsicher[tk] < 5:
                logger.info("%s: Verkauf von Hand noch nicht vollstaendig in der Historie, warte.", tk)
                return None
        self._beleg_unsicher.pop(tk, None)
        weg = min(beleg[2], abs(trade["quantity"]))
        if self.client.unverkaeuflich(tk, abs(trade["quantity"]) - weg):
            weg = abs(trade["quantity"])          # der Rest ist zu klein fuer eine Order, siehe _nur_ein_teil
        with self._order_lock:                    # siehe _abgleich_mit_historie
            if self._stop_event.is_set():
                return None
            pnl = self._close_in_journal(self._nur_teil(trade, weg), tk, beleg[0], self._VON_HAND, beleg[1], settings, price_source="broker")
        if pnl is not None:
            self._teil_fehlt.pop(tk, None)
            rest = abs(trade["quantity"]) - weg
            logger.warning("%s: %g Stueck wurden von Hand verkauft, der Rest (%g) bleibt offen.", tk, weg, rest)
            notify(f"Trading212-Bot: {tk} {'zum Teil ' if rest > 1e-6 else ''}von Hand verkauft",
                   f"{weg:g} Stück des Bots wurden außerhalb des Bots verkauft (@ {beleg[0]:.2f}, P&L netto {pnl:+.2f}) und sind ausgetragen."
                   + (f" Die übrigen {rest:g} verwaltet er weiter, der Stop gilt jetzt für sie." if rest > 1e-6 else ""),
                   enabled=settings.get("desktop_notifications_enabled", True))
        return True

    def _teil_fehlt_melden(self, trade: dict, tk: str, fehlt: float, sicher: bool, settings: dict) -> None:
        """Dem Bot fehlen Stuecke, und niemand weiss, wo sie geblieben sind: nach _FEHLT_DURCHLAEUFE melden.
        sicher: Im Depot liegt weniger, als allein dem Bot gehoert. Sonst haelt ein Mensch eigene im selben Titel und hat wohl welche verkauft,
        ohne die Datei zu berichtigen. Waren es seine oder die des Bots? Das weiss nur er."""
        self._teil_fehlt[tk] = self._teil_fehlt.get(tk, 0) + 1
        if self._teil_fehlt[tk] >= self._FEHLT_DURCHLAEUFE:
            self._notify_selten(f"teil-fehlt:{tk}", f"Trading212-Bot: in {tk} fehlen Stücke",
                                f"Laut Journal gehören dem Bot {abs(trade['quantity']):g} Stück, davon fehlen im Depot {fehlt:g}. Einen Stop im "
                                f"Markt nimmt Trading 212 so nicht an, es schützt nur der Bot selbst. Bitte in der App nachsehen und den Rest "
                                f"dort verkaufen." if sicher else
                                f"Im Depot liegen {fehlt:g} Stück weniger, als dem Bot und laut data/eigene_bestaende.json dir gehören. Hast du "
                                f"eigene verkauft? Dann dort bitte die Zahl berichtigen. Waren es Stücke des Bots? Dann die Datei unverändert "
                                f"neu speichern, er trägt sie dann aus.", settings, 24 * 3600)

    def _abgleich_mit_historie(self, trade: dict, tk: str, settings: dict) -> Optional[bool]:
        """Stuecke des Bots fehlen im Depot: Zeigt die Order-Historie den Verkauf, wird der Trade mit dem echten Kurs geschlossen.
        None = Historie nicht abrufbar, oder der Kill-Switch laeuft. Er hat das Journal dann schon gelesen und traegt Verkaeufe selbst ein.
        Traegt der Bot-Thread jetzt noch einen ein, haelt der Kill-Switch dessen Order fuer eine fremde und verkauft ein zweites Mal."""
        try:
            ausgang = self._verkauf_in_historie(trade, tk)
        except Exception:
            logger.warning("Verkauf %s: Order-Historie nicht abrufbar.", tk, exc_info=True)
            return None
        kurs = self._extract_fill_price(ausgang.eintrag) if ausgang is not None else None
        if not kurs:
            return False
        with self._order_lock:
            return None if self._stop_event.is_set() else self._verkauf_aus_historie_buchen(trade, tk, ausgang, kurs, settings)

    def _verkauf_aus_historie_buchen(self, trade: dict, tk: str, ausgang: OrderAusgang, kurs: float, settings: dict) -> bool:
        """Traegt einen Verkauf ein, den _abgleich_mit_historie gefunden hat. False = Journal nicht beschreibbar."""
        rec = self.broker_stops.record(tk) or {}
        if str(rec.get("id")) == ausgang.order_id:
            reason = f"Stop-Loss im Markt ausgelöst ({float(rec['price']):.4f}), echter Kurs von Trading 212"
        elif ausgang.order_id == self.broker_stops.verschwunden.get(tk, ("",))[0]:
            reason = "Stop-Loss im Markt ausgelöst, echter Kurs von Trading 212"
        elif tk in self._verkauf_unklar:        # der eigene Verkauf, dessen Ausgang noch offen war
            reason = self._verkauf_unklar[tk]["grund"]
        else:
            reason = "Abgleich: beim Broker verkauft, echter Kurs von Trading 212"
        if self._nur_ein_teil(tk, ausgang, trade["quantity"]):
            return self._teil_buchen(trade, tk, ausgang.menge, kurs, reason, ausgang.order_id, settings, None, "broker") is not None
        pnl = self._close_in_journal(trade, tk, kurs, reason, ausgang.order_id, settings, price_source="broker")
        if pnl is None:
            return False
        logger.warning("Journal-Abgleich: %s ist beim Broker verkauft (Order %s @ %.4f).", tk, ausgang.order_id, kurs)
        notify(f"Trading212-Bot: Verkauf {tk}", f"{trade['quantity']:g} Stk @ {kurs:.2f} | Grund: {reason} | P&L (netto, inkl. Gebühr): {pnl:+.2f}",
               enabled=settings.get("desktop_notifications_enabled", True))
        return True

    def _liquidate_positions(self, liquidate_all: bool, settings: dict, etf: Optional[tuple[list[str], list[str]]] = None,
                             passt: bool = True) -> tuple[list[str], list[str]]:
        """Notverkauf (Kill-Switch). Erst alle Verkaeufe senden, dann erst buchen: Kein Problem mit Kurs, Wechselkurs
        oder Journal darf einen Verkauf verzoegern oder verhindern.
        etf: Ergebnis von _kill_etf, dessen Anteile sind schon erledigt. Bei None verkauft diese Funktion auch sie: je Titel EINE
        Order, auch wenn das Journal mehrere Eintraege dafuer hat (einer je Kauf).
        passt = False: Das Journal ist vielleicht von einem anderen Konto (siehe _konto_passt). Dann gehoert dem Bot hier nichts."""
        closed, errors = (list(etf[0]), list(etf[1])) if etf is not None else ([], [])
        # (Journal, Kurs vorher, [(Order-ID, Stueck, Kurs)]). Der Kurs steht nur bei Verkaeufen, die ein Mensch vorher in der App gemacht hat.
        verkauft: list[tuple[list[dict], float, list[tuple[Optional[str], float, Optional[float]]]]] = []
        abgerufen = True
        try:
            bestand = {p.ticker: p for p in self.client.get_portfolio()}      # Stand VOR den Verkaeufen
        except Exception as exc:
            logger.warning("Kill-Switch: Depot nicht abrufbar, verkaufe die Bot-Positionen trotzdem.", exc_info=True)
            bestand, abgerufen = {}, False
            if liquidate_all:
                errors.append(f"Portfolio-Abruf fehlgeschlagen, andere Positionen nicht verkauft: {exc}")

        try:
            offen = [dict(t) for t in self.journal.get_all_open_trades()] if passt else []
        except Exception as exc:      # journal.db beschaedigt oder von einem anderen Programm gesperrt
            logger.exception("Kill-Switch: Journal nicht lesbar.")
            offen, eigene_alle = self._bot_stuecke_ohne_journal(bestand, settings, mit_etf=etf is None), self._eigene_bestaende(settings)
            sicher = closed + [t["ticker"] for t in offen]
            rest = [f"{pos.quantity - eigene_alle.get(tk, 0.0):g} Stück {tk}" for tk, pos in bestand.items()
                    if tk not in sicher and pos.quantity - eigene_alle.get(tk, 0.0) > 1e-4]
            errors.append(f"Journal nicht lesbar ({exc}). Verkauft wird nur, was auch ohne Journal sicher dem Bot gehört: "
                          f"{', '.join(sicher) or 'nichts'}. " + (f"Im Depot liegen noch {', '.join(rest)}. Was davon der Bot gekauft hat, bitte in "
                                                                  f"der App verkaufen." if rest and not liquidate_all else
                                                                  "Bitte in der App prüfen, ob noch etwas liegt."))
        je_titel: dict[str, list[dict]] = {}
        bot_menge: dict[str, float] = {}
        for trade in offen:
            bot_menge[trade["ticker"]] = bot_menge.get(trade["ticker"], 0.0) + abs(trade["quantity"])
            if etf is None or not ist_etf_trade(trade):
                je_titel.setdefault(trade["ticker"], []).append(trade)
        for ticker, trades in je_titel.items():
            menge = sum(abs(t["quantity"]) for t in trades)
            try:
                orders: list[tuple[Optional[str], float, Optional[float]]] = [(None, menge, None)]
                if not self.dry_run:
                    gemerkt = self.broker_stops.record(ticker)
                    eigene = self._eigene_bestaende(settings).get(ticker, 0.0)
                    da = (bestand[ticker].quantity if ticker in bestand else 0.0) if abgerufen else None
                    self._stop_stornieren(ticker, settings, None if da is None else (da, eigene, menge))
                    # Ein frueherer Verkauf der ganzen Menge kann erst nach dem letzten Kauf gewesen sein.
                    letzter = max(trades, key=lambda t: t["entry_time"])
                    stop_weg = self.broker_stops.verschwunden.get(ticker, ("", 0.0))
                    if letzter["id"] is None and gemerkt and stop_weg[0] == str(gemerkt["id"]) and stop_weg[1]:
                        # Ohne Journal war nur dieser Stop der Beleg, dass die Stuecke dem Bot gehoeren.
                        errors.append(f"{ticker}: Der Stop im Markt ist weg. Er hat ausgelöst, oder jemand hat die Stücke des Bots verkauft. Der "
                                      f"Kill-Switch hat hier nichts gesendet. Bitte in der App prüfen.")
                        continue
                    lage, ausgang = self._verkauf_lage_im_notfall({**letzter, "quantity": menge}, ticker, settings)
                    if lage == "wartet":
                        errors.append(f"{ticker}: Ein Verkauf ist schon unterwegs, es wurde kein zweiter gesendet. Bitte in der App prüfen.")
                        continue
                    schon_weg = ausgang.menge if lage == "verkauft" else 0.0
                    orders = [(ausgang.order_id, schon_weg, None)] if schon_weg else []
                    if self._stop_hat_verkauft(ticker, da, eigene, menge - schon_weg, settings):
                        # Der Trade bleibt offen, nach dem naechsten Start bucht ihn der Abgleich mit dem echten Kurs.
                        warum = ("hat wohl gerade verkauft, gebucht wird es nach dem nächsten Start" if abgerufen else
                                 "ist weg, und das Depot ist nicht abrufbar. Ob er verkauft hat, ist offen")
                        errors.append(f"{ticker}: Der Stop im Markt {warum}. Der Kill-Switch hat hier nichts mehr gesendet. Bitte in der App prüfen.")
                        if liquidate_all:
                            bot_menge[ticker] = 0.0         # unten geht alles raus, was noch da ist
                        continue
                    if eigene or (da is not None and abs(menge - schon_weg - da) > 1e-4):
                        # Hat ein Mensch eben noch Stuecke des Bots in der App verkauft? Haelt er selbst welche, ginge die volle Menge jetzt
                        # auf seine Kosten.
                        beleg = self._beleg_handverkauf(letzter, ticker, da, menge - schon_weg, settings, ausgang.order_id if schon_weg else "")
                        if beleg and beleg[2]:
                            orders.append((beleg[1], min(beleg[2], menge - schon_weg), beleg[0]))
                            schon_weg += orders[-1][1]
                        if da is not None:
                            # Seit dem letzten Durchlauf kann ein Mensch gehandelt haben, vielleicht genau die Stuecke des Bots verkauft. Nach dem
                            # Kill-Switch laeuft kein Durchlauf mehr, der das merkt. Beim naechsten Druck gilt dann, was die Historie inzwischen zeigt.
                            self._stand_merken(ticker, da, eigene, menge - schon_weg, beleg[4] if beleg else None)
                    bot_menge[ticker] -= schon_weg          # liegt nicht mehr im Depot, zaehlt unten bei liquidate_all also nicht mit
                    if schon_weg < menge * 0.999:           # noch nichts verkauft, oder ein frueherer Verkauf ging nur zum Teil durch
                        order_id, gesendet, rest = self._verkaufen(ticker, menge - schon_weg, eigene, self._ausgang_unklar(ticker, eigene),
                                                                   liquidate_all, "Kill-Switch: Notfall-Liquidation")
                        if gesendet and ticker in self.broker_stops.verschwunden:
                            errors.append(f"{ticker}: Die Order-Historie zeigt nicht, was aus dem Stop im Markt wurde. Hatte er schon "
                                          f"verkauft, sind {gesendet:g} Stück zu viel verkauft. Bitte in der App prüfen.")
                        bot_menge[ticker] = gesendet or bot_menge[ticker]
                        fehlt = menge - schon_weg - gesendet - rest       # war gar nicht mehr im Depot: ohne Order austragen
                        if fehlt <= menge * 0.001:
                            gesendet, fehlt = gesendet + fehlt, 0.0       # nur gerundet
                        elif gesendet and self.client.unverkaeuflich(ticker, fehlt) and (da is None or da - eigene - gesendet > 1e-4):
                            errors.append(f"{ticker}: {fehlt:g} Stück liegen noch im Depot. So wenige nimmt Trading 212 nicht als Order an, bitte "
                                          f"in der App verkaufen.")
                        orders += [(nr, stueck, None) for nr, stueck in ((order_id, gesendet), (None, fehlt)) if stueck > 0]
                price = (bestand[ticker].current_price if ticker in bestand else 0.0) or trades[-1]["entry_price"]
                verkauft.append((trades, price, orders))
                closed.append(ticker)
            except Exception as exc:
                logger.exception("Fehler beim Liquidieren von %s", ticker)
                errors.append(f"{ticker}: {exc}{'' if ticker in self.broker_stops.orders else ' Die Position hat jetzt keinen Stop im Markt.'}"
                              + (" Im Depot liegt nicht, was der Bot erwartet, und die Order-Historie zeigt noch nicht, warum. Bitte in ein paar "
                                 "Minuten noch einmal drücken. Geht es auch nach 10 Minuten nicht, bitte in der App verkaufen."
                                 if self._verkauf_offen(ticker) or "nicht gesendet" in str(exc) else ""))
            finally:
                if ticker in self.broker_stops.verschwunden:      # Der Notverkauf wartet nicht darauf, nach dem naechsten Start gilt es wieder
                    self.broker_stops.unklar_merken(ticker, self.broker_stops.verschwunden[ticker][0])

        if liquidate_all:
            unterwegs = self._etf_modus().unterwegs() if etf is not None and passt else {}      # zaehlt, wenn das Journal nicht lesbar ist
            for pos in bestand.values():
                # Nur was nicht dem Bot gehoert: Seine Stuecke sind oben schon verkauft, stehen im Depot aber
                # evtl. noch (Boerse zu, Anzeige verzoegert).
                rest = abs(pos.quantity) - max(bot_menge.get(pos.ticker, 0.0), unterwegs.get(pos.ticker, 0.0))
                if rest <= 1e-6:
                    continue
                try:
                    if not self.dry_run:
                        self.broker_stops.cancel(pos.ticker)
                        self._verkaufen(pos.ticker, rest, alles=True)
                    closed.append(f"{pos.ticker} (extern/manuell gehalten)")
                except Exception as exc:
                    errors.append(f"{pos.ticker}: {exc}")

        for trades, price, orders in verkauft:
            ticker = trades[0]["ticker"]
            ganz = offen = sum(abs(t["quantity"]) for t in trades)
            for order_id, gesendet, von_hand in orders:
                kurs, source, menge = von_hand or price, "broker" if von_hand else None, min(gesendet, offen)
                if order_id and not von_hand:
                    kurs, source = self._sell_fill_price(order_id, ticker, menge, None, price)
                    if source == "schaetzung" and self._noch_im_depot(ticker, settings, order_id, gesendet):      # der Vermerk aus _verkaufen bleibt
                        closed.remove(ticker)
                        errors.append(f"{ticker}: Verkauf angenommen, aber noch nicht ausgeführt (Börse zu?). Bitte in der App prüfen. "
                                      f"Solange die Order dort offen ist, nicht zusätzlich von Hand verkaufen.")
                        break
                    menge = self._ausgefuehrt(order_id, menge)
                offen -= menge
                for trade in trades:
                    stueck = min(abs(trade["quantity"]), menge)
                    if trade["id"] is None or stueck <= 1e-6:      # ohne ID: Journal nicht lesbar, das Austragen holt spaeter der Abgleich nach
                        continue
                    teil = self._nur_teil(trade, stueck)
                    trade["quantity"], menge = abs(trade["quantity"]) - stueck, menge - stueck
                    grund = self._VON_HAND if von_hand else "Kill-Switch: Notfall-Liquidation"
                    if self._close_in_journal(teil, ticker, kurs, grund, order_id, settings, price_source=source) is None:
                        errors.append(f"{ticker}: verkauft, aber noch nicht im Journal geschlossen")
            else:
                if offen > ganz * 0.001:
                    closed.remove(ticker)
                    errors.append(f"{ticker}: nur {ganz - offen:g} von {ganz:g} Stück verkauft, der Rest liegt noch im Depot. Bitte in der App verkaufen.")

        return closed, errors

    def _bot_stuecke_ohne_journal(self, bestand: dict, settings: dict, mit_etf: bool = True) -> list[dict]:
        """Kill-Switch bei unlesbarem Journal: Was gehoert sicher dem Bot? Die Titel mit gemerktem Stop im Markt (genau diese
        Menge) und die ETF-Anteile, die sich der ETF-Modus gemerkt hat. Alles andere koennte ein Mensch gekauft haben."""
        menge = {tk: float(rec["qty"]) for tk, rec in self.broker_stops.orders.items()}
        if mit_etf:
            eigene = self._eigene_bestaende(settings)
            for tk, stueck in self._etf_modus().gemerkter_bestand().items():
                if tk in bestand:
                    menge[tk] = min(stueck, bestand[tk].quantity - eigene.get(tk, 0.0))
        jetzt = datetime.now(timezone.utc).isoformat()
        return [{"id": None, "ticker": tk, "quantity": m, "entry_price": 0.0, "entry_time": jetzt, "entry_reason": ""}
                for tk, m in menge.items() if m > 1e-6]

    # ==================================================================
    # Swing-Modus (Tageskerzen) - Strategie: app/strategy/swing_pullback.py
    # Ablauf je Zyklus: 1) offene Trades verwalten (Stops zuerst), 2) Tagesdaten schrittweise laden,
    # 3) Setups bewerten (Trend, Relative Staerke, Marktfilter), 4) Ausbruch pruefen und kaufen.
    # ==================================================================
    def _today_str(self) -> str:
        return datetime.now(_EU_BERLIN or timezone.utc).date().isoformat()

    def _get_swing_strategy(self, settings: dict) -> SwingPullbackStrategy:
        if self._swing_strategy is None:
            self._swing_strategy = SwingPullbackStrategy(settings)
        self._swing_strategy.settings = settings
        return self._swing_strategy

    @staticmethod
    def _market_for(t212_ticker: str, entry: Optional[dict]) -> str:
        if entry and entry.get("market"):
            return entry["market"]
        return "US" if "_US_EQ" in t212_ticker else "EU"

    def _session_minutes(self, market: str) -> tuple[bool, float, float]:
        """(Boerse jetzt offen, Minuten seit Handelsbeginn, Minuten bis Handelsschluss). Feiertage und halbe Handelstage kommen aus
        app/kalender.py (EU = Xetra). Ausserordentliche Schliessungen kennt er nicht, dafuer sorgt die Aktualitaet der Intraday-Kurse."""
        sched = _MARKET_SCHEDULES.get(market)
        if not sched or sched.get("timezone") is None:
            return False, 0.0, 0.0
        offen, schluss = (us_offen, us_schluss) if market == "US" else (xetra_offen, xetra_schluss)
        now = datetime.now(sched["timezone"])
        if not offen(now.date()):
            return False, 0.0, 0.0
        now_m = now.hour * 60 + now.minute + now.second / 60.0
        open_m, close_m = sched["open_hour"] * 60 + sched["open_minute"], schluss(now.date())
        return (open_m <= now_m < close_m), now_m - open_m, close_m - now_m

    @staticmethod
    def _swing_completed_bars(df: pd.DataFrame) -> pd.DataFrame:
        """Entfernt die noch laufende Tageskerze: nur abgeschlossene Tage duerfen Signale liefern."""
        if df is None or len(df) == 0:
            return df
        ts = df.index[-1]
        tz = getattr(ts, "tzinfo", None)
        now = pd.Timestamp.now(tz=ts.tz) if tz else pd.Timestamp.now()
        if ts.date() == now.date():
            close_m = _TZ_CLOSE_MINUTES.get(str(ts.tz) if tz else "", 17 * 60 + 30)
            if now.hour * 60 + now.minute < close_m + 20:
                return df.iloc[:-1]
        elif ts.date() > now.date():
            return df.iloc[:-1]
        return df

    @staticmethod
    def _swing_veraltet(df: Optional[pd.DataFrame]) -> Optional[str]:
        """Fehlen am Ende Tageskerzen? Dann der Grund als Text, sonst None. Erwartet wird mindestens der letzte Handelstag
        VOR heute, nach Uhr und Kalender der Boerse, von der die Kerzen stammen. Yahoo liefert manchmal tagelang keine
        neuen Kerzen: Ohne diese Pruefung kauft der Bot auf ein altes Signal. Nach einem ausserordentlichen freien Tag
        (z. B. Staatstrauer in den USA) kauft er dadurch einen Tag lang nichts, das kostet fast nichts."""
        if df is None or len(df) == 0:
            return "keine Tageskerzen"
        ts = df.index[-1]
        heute = pd.Timestamp.now(tz=ts.tz) if ts.tzinfo else pd.Timestamp.now()
        soll = vorheriger_handelstag(heute.date(), us_offen if str(ts.tz) == "America/New_York" else xetra_offen)
        if ts.date() >= soll:
            return None
        return f"Tagesdaten veraltet: letzte Kerze vom {ts:%d.%m.%Y}, erwartet {soll:%d.%m.%Y}"

    def _swing_needs_refresh(self, yf_symbol: str, today: str) -> bool:
        att = self._swing_attempt.get(yf_symbol)
        if att is None or att[0] != today:
            return True
        if att[2] and not self._swing_veraltet(self._swing_daily.get(yf_symbol)):
            return False
        return time.time() - att[1] > 900                     # gescheitert oder veraltet: nach 15 Min. erneut versuchen

    def _swing_attempted_today(self, yf_symbol: str, today: str) -> bool:
        att = self._swing_attempt.get(yf_symbol)
        return att is not None and att[0] == today

    def _swing_refresh_daily(self, yf_symbol: str, settings: dict) -> bool:
        today = self._today_str()
        timeout = int(settings.get("market_data_timeout_seconds", DEFAULT_FETCH_TIMEOUT_SECONDS))
        try:
            df = fetch_candles(yf_symbol, "1d", settings.get("swing_daily_period", "1y"), timeout_seconds=timeout)
            df = self._swing_completed_bars(df)
            if df is None or len(df) == 0:
                raise MarketDataError(f"Keine abgeschlossenen Tageskerzen fuer {yf_symbol}")
            self._swing_daily[yf_symbol] = add_swing_indicators(df, settings)
            veraltet = self._swing_veraltet(df)
            if veraltet:
                raise MarketDataError(veraltet)
            self._swing_attempt[yf_symbol] = (today, time.time(), True)
            return True
        except MarketDataError as exc:
            logger.warning("Swing: Tagesdaten fuer %s nicht brauchbar: %s", yf_symbol, exc)
            self._swing_attempt[yf_symbol] = (today, time.time(), False)
            return False
        except Exception:
            logger.exception("Swing: unerwarteter Fehler bei den Tagesdaten von %s", yf_symbol)
            self._swing_attempt[yf_symbol] = (today, time.time(), False)
            return False

    def _swing_validate_tickers(self, watchlist: list, settings: dict) -> None:
        """Einmalig: Ticker, die es bei Trading212 nicht gibt, ueberspringen (statt bei der Order zu scheitern)."""
        if self._swing_validated:
            return
        fn = getattr(self.client, "known_tickers", None)
        if fn is None:
            self._swing_validated = True
            return
        try:
            known = fn()
        except Exception:
            logger.warning("Swing: Instrumentenverzeichnis nicht ladbar - Ticker-Pruefung spaeter.", exc_info=True)
            return
        if not known or len(known) < 100:
            return
        self._swing_validated = True
        open_tickers = {t["ticker"] for t in self.journal.get_all_open_trades()}
        missing = sorted({e["t212_ticker"] for e in watchlist if e["t212_ticker"] not in known} - open_tickers)
        if missing:
            self._invalid_tickers.update(missing)
            logger.warning("Swing: %d Ticker bei Trading212 nicht gefunden, werden uebersprungen: %s",
                           len(missing), ", ".join(missing))
            notify("Trading212-Bot: Ticker nicht gefunden",
                   f"{len(missing)} Ticker uebersprungen: {', '.join(missing[:8])}{' ...' if len(missing) > 8 else ''}",
                   enabled=settings.get("desktop_notifications_enabled", True))

    def _swing_next_earnings(self, yf_symbol: str, settings: dict):
        """Naechster Earnings-Termin (date | None), einmal pro Tag und Symbol abgefragt. Bei Fehler: unbekannt (None)."""
        today = self._today_str()
        cached = self._swing_earnings.get(yf_symbol)
        if cached and cached[0] == today:
            return cached[1]
        timeout = int(settings.get("market_data_timeout_seconds", DEFAULT_FETCH_TIMEOUT_SECONDS))
        try:
            d = fetch_next_earnings(yf_symbol, timeout_seconds=timeout)
        except MarketDataError as exc:
            logger.warning("Swing: Earnings-Termin fuer %s nicht ermittelbar (%s) - Filter fuer heute ohne Wirkung.", yf_symbol, exc)
            d = None
        except Exception:
            logger.exception("Swing: Earnings-Abfrage fuer %s fehlgeschlagen", yf_symbol)
            d = None
        self._swing_earnings[yf_symbol] = (today, d)
        return d

    def _swing_earnings_soon(self, yf_symbol: str, settings: dict) -> Optional[str]:
        """Text 'Zahlen am TT.MM.' wenn Quartalszahlen innerhalb der Sperrfrist liegen, sonst None."""
        if not settings.get("swing_earnings_filter_enabled", True):
            return None
        days = int(settings.get("swing_earnings_block_days", 3))
        d = self._swing_next_earnings(yf_symbol, settings)
        if d is None:
            return None
        delta = (d - datetime.fromisoformat(self._today_str()).date()).days
        if 0 <= delta <= days:
            return f"Quartalszahlen am {d.strftime('%d.%m.')} (in {delta} Tag(en))"
        return None

    def _swing_regime_ok(self, market: str, settings: dict) -> tuple[bool, str]:
        """Marktfilter: Index ueber seiner steigenden SMA. Ohne Indexdaten: keine neuen Einstiege."""
        if not settings.get("swing_market_filter_enabled", True):
            return True, "Marktfilter aus"
        sym = (settings.get("swing_index_symbols") or {}).get(market)
        if not sym:
            return True, "kein Index konfiguriert"
        cached = self._swing_regime.get(market)
        if cached and time.time() < cached[0]:
            return cached[1], cached[2]
        timeout = int(settings.get("market_data_timeout_seconds", DEFAULT_FETCH_TIMEOUT_SECONDS))
        try:
            df = self._swing_completed_bars(fetch_candles(sym, "1d", "1y", timeout_seconds=timeout))
            veraltet = self._swing_veraltet(df)
            if veraltet:
                raise MarketDataError(veraltet)
            n = int(settings.get("swing_index_sma", 50))
            c = df["close"]
            if len(c) < n + 6:
                raise MarketDataError(f"zu wenig Indexdaten ({len(c)})")
            sma = c.rolling(n).mean()
            last, s_now, s_prev = float(c.iloc[-1]), float(sma.iloc[-1]), float(sma.iloc[-6])
            ok = last > s_now and s_now > s_prev
            text = (f"Index {sym}: Schluss {last:.0f} {'ueber' if last > s_now else 'unter'} SMA{n} {s_now:.0f}, "
                    f"SMA {'steigend' if s_now > s_prev else 'fallend'}")
            ttl = 3600
        except Exception as exc:  # Indexdaten fehlen/kaputt: sicherheitshalber keine neuen Einstiege
            ok, text, ttl = False, f"Index {sym} nicht auswertbar: {exc}", 300
        self._swing_regime[market] = (time.time() + ttl, ok, text)
        if not cached or cached[1] != ok:
            logger.info("Swing-Marktfilter %s: %s -> %s", market, "AN" if ok else "AUS", text)
        return ok, text

    def _swing_ranks(self, universe: list) -> dict[str, float]:
        """Relative Staerke: Perzentil-Rang (0-100) der Rendite im Rang-Fenster, je Markt."""
        groups: dict[str, dict[str, float]] = {}
        for e in universe:
            df = self._swing_daily.get(e["yf_symbol"])
            if df is None or len(df) == 0 or "ret_lb" not in df:
                continue
            r = df["ret_lb"].iloc[-1]
            if r == r:
                groups.setdefault(e.get("market", _DEFAULT_MARKET), {})[e["yf_symbol"]] = float(r)
        ranks: dict[str, float] = {}
        for vals in groups.values():
            arr = sorted(vals.values())
            n = len(arr)
            for sym, v in vals.items():
                ranks[sym] = 100.0 if n == 1 else 100.0 * bisect.bisect_left(arr, v) / (n - 1)
        return ranks

    def _td_quote(self, symbol: str, settings: dict) -> Optional[tuple[float, float]]:
        """Twelve-Data-Echtzeitkurs fuer US-Aktien (Preis, Alter in Min.) oder None (kein Key, Budget leer, Fehler)."""
        if not self._td_key:
            return None
        today = self._today_str()
        if self._td_day != today:
            self._td_day, self._td_count = today, 0
        if self._td_count >= int(settings.get("twelvedata_daily_budget", 700)):
            return None
        now = time.time()
        self._td_recent = [t for t in self._td_recent if now - t < 60.0]
        if len(self._td_recent) >= int(settings.get("twelvedata_max_per_minute", 7)):
            return None
        self._td_count += 1
        self._td_recent.append(now)
        try:
            return fetch_twelvedata_quote(symbol, self._td_key)
        except MarketDataError as exc:
            logger.warning("Swing: Twelve Data nicht verfuegbar (%s) - weiter mit Yahoo.", exc)
            return None
        except Exception:
            logger.exception("Swing: unerwarteter Fehler bei Twelve Data (%s)", symbol)
            return None

    def _swing_last_price(self, yf_symbol: str, settings: dict, market: str = "EU") -> tuple[float, float]:
        """(letzter Intraday-Kurs, Alter der Kerze in Minuten) - Yahoo, bei Xetra ca. 15 Min. verzoegert."""
        timeout = int(settings.get("market_data_timeout_seconds", DEFAULT_FETCH_TIMEOUT_SECONDS))
        max_age = float(settings.get("swing_max_intraday_age_min", 35))
        try:
            df = fetch_candles(yf_symbol, "5m", "1d", timeout_seconds=timeout)
            ts = df.index[-1]
            now = pd.Timestamp.now(tz=ts.tz) if ts.tzinfo else pd.Timestamp.now()
            price, age = float(df["close"].iloc[-1]), (now - ts).total_seconds() / 60.0
        except MarketDataError:
            # US: Twelve Data als Rueckfall, wenn Yahoo ausfaellt
            td = self._td_quote(yf_symbol, settings) if market == "US" else None
            if td is None:
                raise
            return td
        if market == "US" and age > max_age:
            td = self._td_quote(yf_symbol, settings)
            if td is not None and td[1] < age:
                return td
        return price, age

    def _fx_to_account(self, t212_ticker: str, market: str, settings: dict) -> Optional[float]:
        """Faktor Instrumentenwaehrung -> Kontowaehrung (z.B. USD->EUR). None = nicht ermittelbar (dann kein Einstieg)."""
        try:
            info = self.client.get_instrument_metadata(t212_ticker) or {}
            ic = (info.get("currencyCode") or "").upper()
            ac = (self.client.get_account_currency() or "").upper()
        except Exception:
            ic, ac = "", ""
        if not ic or not ac:
            return 1.0 if market == "EU" else None
        if ic == ac:
            return 1.0
        pair = f"{ac}{ic}=X"          # z.B. EURUSD=X = USD pro 1 EUR
        today = self._today_str()
        cached = self._fx_cache.get(pair)
        if cached and cached[0] == today:
            return cached[1]
        timeout = int(settings.get("market_data_timeout_seconds", DEFAULT_FETCH_TIMEOUT_SECONDS))
        try:
            rate = float(fetch_candles(pair, "1d", "5d", timeout_seconds=timeout)["close"].iloc[-1])
        except (MarketDataError, IndexError, KeyError, ValueError):
            return cached[1] if cached else None
        if rate <= 0:
            return None
        self._fx_cache[pair] = (today, 1.0 / rate)
        return 1.0 / rate

    def _journal_fx(self, open_trade, t212_ticker: str, settings: dict) -> Optional[float]:
        """Faktor Instrument -> Konto fuer die P&L im Journal: Tageskurs, sonst der beim Kauf gespeicherte Kurs.
        None = unbekannt. Nie still 1,0 annehmen: Nach einem Neustart ist der Zwischenspeicher leer, und ein
        USD-Gewinn stuende dann als EUR im Journal."""
        try:
            fx = self._fx_to_account(t212_ticker, self._market_for(t212_ticker, None), settings)
        except Exception:
            logger.warning("Wechselkurs fuer %s nicht abrufbar.", t212_ticker, exc_info=True)
            fx = None
        return fx or dict(open_trade).get("fx_rate")

    # ------------------------------------------------------------------
    def _swing_offene_verwalten(self, settings: dict, positions: list, watchlist: list) -> None:
        """Offene Swing-Trades: Stop nachziehen, Stop und Ziel pruefen, Trend-Ausstieg, Hinweis auf Quartalszahlen."""
        by_t212 = {e["t212_ticker"]: e for e in watchlist}
        positions_by_ticker = {p.ticker: p for p in positions}
        today, strat = self._today_str(), self._get_swing_strategy(settings)
        for trade in [dict(t) for t in self.journal.get_all_open_trades()]:
            if ist_etf_trade(trade):
                continue   # hat keinen Stop und keinen Trend-Exit, darum kuemmert sich nur der ETF-Modus
            try:
                self._manage_swing_trade(trade, by_t212.get(trade["ticker"]), positions_by_ticker, settings, strat)
            except (Trading212ApiError, MarketDataError) as exc:
                logger.warning("Swing: Fehler bei offenem Trade %s: %s", trade["ticker"], exc)
                self.state.set_signal(trade["ticker"], "ERROR", str(exc), 0.0, {})
            except Exception:
                logger.exception("Swing: unerwarteter Fehler bei offenem Trade %s", trade["ticker"])
            try:
                entry_open = by_t212.get(trade["ticker"])
                if entry_open and self.journal.get_open_trade_for_ticker(trade["ticker"]) is not None:
                    soon = self._swing_earnings_soon(entry_open["yf_symbol"], settings)
                    key = (trade["id"], today)
                    if soon and key not in self._earnings_warned:
                        self._earnings_warned.add(key)
                        logger.warning("Swing: offene Position %s - %s. Kurssprung ueber Nacht moeglich, Stop gilt nur bei laufendem Bot.",
                                       trade["ticker"], soon)
                        notify(f"Trading212-Bot: Zahlen bei offener Position {trade['ticker']}", soon,
                               enabled=settings.get("desktop_notifications_enabled", True))
            except Exception:
                logger.exception("Swing: Earnings-Pruefung fuer offenen Trade %s fehlgeschlagen", trade["ticker"])

    def _tick_swing(self, settings: dict, positions: list, equity: float, free_cash: float,
                    trading_paused: bool) -> None:
        watchlist = self._watchlist_lesen(settings)
        today = self._today_str()
        strat = self._get_swing_strategy(settings)

        # 1) Offene Trades zuerst: Stops und Ausstiege haben Vorrang vor allem anderen
        self._swing_offene_verwalten(settings, positions, watchlist)

        if not watchlist:
            return
        # 2) Universum und Tagesdaten (schrittweise, damit der Zyklus kurz bleibt)
        allowed = list(settings.get("swing_allowed_markets") or ["EU", "US"])
        self._swing_validate_tickers(watchlist, settings)
        universe = [e for e in watchlist
                    if e.get("market", _DEFAULT_MARKET) in allowed and e["t212_ticker"] not in self._invalid_tickers]
        if not universe:
            return
        batch = max(1, int(settings.get("swing_scan_batch", 8)))
        loaded = 0
        for e in universe:
            if loaded >= batch:
                break
            if self._swing_needs_refresh(e["yf_symbol"], today):
                self._swing_refresh_daily(e["yf_symbol"], settings)
                loaded += 1
        pending = [e for e in universe if not self._swing_attempted_today(e["yf_symbol"], today)]
        if pending:
            logger.info("Swing-Scan: Tagesdaten noch nicht komplett (%d von %d offen) - Bewertung folgt.",
                        len(pending), len(universe))
            return

        # 3) Setups bewerten
        open_tickers = {t["ticker"] for t in self.journal.get_all_open_trades()}
        open_count = len(open_tickers)
        max_open = int(settings.get("swing_max_open_positions", 3))
        top_pct = float(settings.get("swing_rs_top_pct", 40.0))
        cooldown_days = float(settings.get("swing_reentry_cooldown_days", 3))
        ranks = self._swing_ranks(universe)
        regimes = {m: self._swing_regime_ok(m, settings) for m in {e.get("market", _DEFAULT_MARKET) for e in universe}}
        candidates: list[tuple[float, dict, SwingSetup]] = []
        n_setups = n_veraltet = 0
        for e in universe:
            sym, t212 = e["yf_symbol"], e["t212_ticker"]
            market = e.get("market", _DEFAULT_MARKET)
            df = self._swing_daily.get(sym)
            if df is None or len(df) == 0:
                self.state.set_signal(t212, "ERROR", "Keine Tagesdaten (Yahoo)", 0.0, {})
                continue
            veraltet = self._swing_veraltet(df)               # auch Kerzen von gestern, wenn der Abruf heute gescheitert ist
            if veraltet:
                self.state.set_signal(t212, "SKIP", veraltet, 0.0, {})
                n_veraltet += 1
                continue
            try:
                setup = strat.evaluate(df)
            except Exception as exc:  # ein kaputter Datensatz darf nicht den ganzen Zyklus abbrechen
                logger.exception("Swing: Bewertung von %s fehlgeschlagen", sym)
                self.state.set_signal(t212, "ERROR", f"Bewertung fehlgeschlagen: {exc}", 0.0, {})
                continue
            price = setup.close or 0.0
            if not setup.armed:
                self.state.set_signal(t212, "HOLD", setup.reason, price, setup.metrics)
                continue
            n_setups += 1
            pct = ranks.get(sym)
            regime_ok, regime_text = regimes[market]
            block = None
            if t212 in open_tickers:
                block = "Position bereits offen"
            elif (min_adr_m := float((settings.get("swing_min_adr_pct_by_market") or {}).get(market, 0) or 0)) \
                    and float(setup.metrics.get("adr_pct", 0.0)) < min_adr_m:
                block = (f"Setup ok, aber zu traege fuer {market} "
                         f"(ADR {float(setup.metrics.get('adr_pct', 0.0)):.2f}% < {min_adr_m:.2f}%)")
            elif pct is None or pct < 100.0 - top_pct:
                block = f"Setup ok, aber Relative Staerke zu schwach (Rang {0.0 if pct is None else pct:.0f}%)"
            elif (setup.ret_lookback or 0.0) <= 0:
                block = "Setup ok, aber Rendite im Rang-Fenster negativ"
            elif not regime_ok:
                block = f"Setup ok, aber Marktfilter AUS ({regime_text})"
            elif cooldown_days > 0:
                last_exit = self.journal.get_last_exit_time(t212)
                if last_exit and datetime.now(timezone.utc) - last_exit < timedelta(days=cooldown_days):
                    block = f"Setup ok, aber Wiedereinstiegs-Sperre ({cooldown_days:g} Tage nach letztem Trade)"
            if block:
                self.state.set_signal(t212, "HOLD", block, price, setup.metrics)
                continue
            candidates.append((pct, e, setup))
            self.state.set_signal(t212, "BUY", f"Scharf: {setup.reason} | RS-Rang {pct:.0f}%", price,
                                  {**setup.metrics, "trigger": setup.trigger, "stop": setup.stop})

        if time.time() - self._swing_last_summary > 600:
            self._swing_last_summary = time.time()
            logger.info("Swing-Scan: %d Symbole (%d mit veralteten Tagesdaten), %d Setups, %d scharf | Marktfilter: %s | "
                        "offene Positionen %d/%d", len(universe), n_veraltet, n_setups, len(candidates),
                        "; ".join(f"{m}={'AN' if ok else 'AUS'}" for m, (ok, _) in regimes.items()),
                        open_count, max_open)

        # 4) Ausbruch pruefen und kaufen (staerkste Relative Staerke zuerst)
        if trading_paused or open_count >= max_open or not candidates:
            return
        candidates.sort(key=lambda c: c[0], reverse=True)
        delay = float(settings.get("swing_entry_delay_min", 30))
        end_before = float(settings.get("swing_entry_end_before_close_min", 30))
        max_age = float(settings.get("swing_max_intraday_age_min", 35))
        max_checks = max(1, int(settings.get("swing_max_trigger_checks", 6)))
        checks = 0
        free_cash_remaining = free_cash
        for pct, e, setup in candidates:
            if open_count >= max_open or checks >= max_checks:
                break
            sym, t212 = e["yf_symbol"], e["t212_ticker"]
            market = e.get("market", _DEFAULT_MARKET)
            is_open, since_open, to_close = self._session_minutes(market)
            if not is_open or since_open < delay or to_close < end_before:
                continue
            if time.time() < self._no_fill_until.get(t212, 0.0):
                continue
            soon = self._swing_earnings_soon(sym, settings)
            if soon:
                self.state.set_signal(t212, "HOLD", f"Setup ok, aber {soon} - kein Einstieg", setup.close or 0.0, setup.metrics)
                continue
            checks += 1
            try:
                price, age = self._swing_last_price(sym, settings, market)
                if age > max_age:
                    self.state.set_signal(t212, "SKIP", f"Intraday-Kurs veraltet ({age:.0f} Min.) - Boerse zu?", price, {})
                    continue
                ok, why = strat.check_trigger(setup, price)
                self.state.set_signal(t212, "BUY" if ok else "HOLD", why, price,
                                      {**setup.metrics, "trigger": setup.trigger, "stop": setup.stop})
                if not ok:
                    continue
                if market == "US":
                    # Echtzeit-Gegenpruefung unmittelbar vor dem Kauf (1 Abruf je tatsaechlichem Einstieg)
                    td = self._td_quote(sym, settings)
                    if td is not None and td[1] <= max_age:
                        price, age = td
                        ok, why = strat.check_trigger(setup, price)
                        if not ok:
                            self.state.set_signal(t212, "HOLD", f"Echtzeit-Kurs bestaetigt Ausbruch nicht: {why}", price,
                                                  {**setup.metrics, "trigger": setup.trigger, "stop": setup.stop})
                            continue
                spent = self._enter_swing(e, setup, price, age, equity, free_cash_remaining, settings)
                if spent:
                    free_cash_remaining -= spent
                    open_count += 1
                    self._refresh_account_state()
            except MarketDataError as exc:
                logger.warning("Swing: Intraday-Kurs fuer %s nicht ladbar: %s", sym, exc)
            except Trading212ApiError as exc:
                logger.warning("Swing: Trading212-API-Fehler bei %s: %s", t212, exc)
                self.state.set_signal(t212, "ERROR", str(exc), 0.0, {})
                if exc.status_code == 404 and "entity-not-found" in str(exc):
                    self._invalid_tickers.add(t212)
            except Exception:
                logger.exception("Swing: unerwarteter Fehler bei der Einstiegspruefung von %s", t212)

    # ------------------------------------------------------------------
    @_einzeln
    def _enter_swing(self, entry: dict, setup: SwingSetup, price: float, data_age: float,
                     equity: float, free_cash: float, settings: dict) -> float:
        """Kauf nach Ausbruch. Gibt den ausgegebenen Betrag in Kontowaehrung zurueck (0.0 = kein Einstieg)."""
        t212, sym = entry["t212_ticker"], entry["yf_symbol"]
        market = entry.get("market", _DEFAULT_MARKET)
        stop = float(setup.stop)
        if price <= stop:
            return 0.0
        fx = self._fx_to_account(t212, market, settings)
        if fx is None:
            logger.info("Swing: kein Einstieg bei %s - Wechselkurs nicht ermittelbar.", t212)
            return 0.0

        # Gebuehren-Check: der Stopabstand (= 1R) muss gross genug gegenueber den Rundtrip-Kosten sein
        fee_pct = self._round_trip_fee_pct(t212, settings)
        stop_pct = (price - stop) / price * 100.0
        min_ratio = float(settings.get("swing_min_stop_fee_ratio", 5.0))
        if fee_pct > 0 and stop_pct < fee_pct * min_ratio:
            logger.info("Swing: kein Einstieg bei %s - Stopabstand %.2f%% zu klein fuer Gebuehren (%.2f%% x %.1f).",
                        t212, stop_pct, fee_pct, min_ratio)
            return 0.0

        try:
            step = self.client.get_min_trade_quantity(t212)
        except Exception:
            logger.warning("Mengen-Schrittgroesse fuer %s unbekannt - Fallback 1.0", t212, exc_info=True)
            step = 1.0
        tp = price + float(settings.get("swing_tp_r_cap", 8.0)) * (price - stop)
        # Groesse auf den SCHLECHTESTEN Fall (Fuellung am Limit-Preis) auslegen, damit das Risiko je Trade
        # auch dann das Limit nicht ueberschreitet.
        worst_price = price * (1 + float(settings.get("swing_entry_limit_buffer_pct", 0.3)) / 100.0)
        sizing = self.risk_manager.calculate_swing_position_size(
            equity=equity, free_cash=free_cash, entry_price=worst_price, stop_price=stop,
            take_profit_price=tp, quantity_step=step, fx_rate=fx)
        if sizing.quantity <= 0 or sizing.quantity * price * fx < float(settings.get("swing_min_order_value", 2.0)):
            logger.info("Swing: kein Einstieg bei %s - Positionsgroesse zu klein (%s)", t212, sizing.reason)
            return 0.0

        order_settings = {**settings,
                          "entry_limit_buffer_pct": settings.get("swing_entry_limit_buffer_pct", 0.3),
                          "entry_retry_cooldown_minutes": settings.get("swing_retry_cooldown_minutes", 30)}
        eintrag = dict(ticker=t212, yf_symbol=sym, entry_reason=f"Swing-Pullback: {setup.reason} | {sizing.reason}",
                       stop_loss=stop, take_profit=tp, initial_stop_loss=stop, signal_price=price, atr_at_entry=setup.atr,
                       data_age_min=data_age, fx_rate=fx, entry_time=self._kaufzeit())
        filled = self._buy(t212, sizing.quantity, price, order_settings, plan=eintrag)
        if filled is None:
            return 0.0
        order_id, fill_qty, fill_price, note = filled
        tp = fill_price + float(settings.get("swing_tp_r_cap", 8.0)) * max(fill_price - stop, 0.0)
        self._kauf_ins_journal(settings, **{**eintrag, "quantity": fill_qty, "entry_price": fill_price, "take_profit": tp,
                                            "entry_reason": f"{eintrag['entry_reason']} | {note}", "t212_entry_order_id": order_id})
        logger.info("SWING-BUY %s x%.4f @ %.4f (Signal %.4f, Stop %.4f, Ziel-Cap %.4f) dry_run=%s",
                    t212, fill_qty, fill_price, price, stop, tp, self.dry_run)
        self._broker_stop_sync({"quantity": fill_qty}, t212, stop, fill_price, settings)
        notify(f"Trading212-Bot: Swing-Kauf {t212}",
               f"{fill_qty:g} Stk @ {fill_price:.2f} | Stop {stop:.2f} ({stop_pct:.1f}%)",
               enabled=settings.get("desktop_notifications_enabled", True))
        return fill_qty * fill_price * fx

    # ------------------------------------------------------------------
    def _manage_swing_trade(self, trade: dict, entry: Optional[dict], positions_by_ticker: dict,
                            settings: dict, strat: SwingPullbackStrategy) -> None:
        """Stop nachziehen (Breakeven, Chandelier), Stop/Ziel pruefen, einmal taeglich Trend-Exit pruefen.
        Kurs fuer Stops = Echtzeit-Kurs von Trading212 (nicht der verzoegerte Yahoo-Kurs)."""
        t212 = trade["ticker"]
        pos = positions_by_ticker.get(t212)
        live = float(getattr(pos, "current_price", 0.0) or 0.0) if pos is not None else 0.0
        if live <= 0:
            return  # keine Broker-Position: der Journal-Abgleich (_reconcile_journal) kuemmert sich darum
        if t212 in self._verkauf_unklar:      # was wurde aus dem letzten Verkauf? Erst danach geht es normal weiter
            if self._exit_position(trade, t212, live, self._verkauf_unklar[t212]["grund"], settings, signal_price=live, nur_klaeren=True):
                return
            unklar = self._verkauf_unklar.get(t212)
            daneben = pos.quantity - self._eigene_bestaende(settings).get(t212, 0.0) - abs(trade["quantity"])
            if unklar and (not unklar.get("nachgesehen") or abs(daneben) > abs(trade["quantity"]) * 0.001):
                return      # noch unterwegs, oder das Depot passt nicht zum Journal: Was da liegt, gehoert vielleicht nur einem Menschen
            trade = dict(self.journal.get_open_trade_for_ticker(t212) or trade)      # evtl. wurde gerade ein Teil gebucht
        sym = (entry or {}).get("yf_symbol") or trade.get("yf_symbol")
        market = self._market_for(t212, entry)
        try:
            self.journal.update_extremes(trade["id"], live)
        except Exception:
            logger.debug("update_extremes fehlgeschlagen", exc_info=True)

        entry_price = float(trade["entry_price"])
        stop = float(trade.get("stop_loss") or 0.0)
        initial = float(trade.get("initial_stop_loss") or stop)
        risk = entry_price - initial
        new_stop = stop
        if risk > 0:
            be_r = float(settings.get("swing_breakeven_r", 1.0))
            if be_r > 0 and live >= entry_price + be_r * risk:
                new_stop = max(new_stop, entry_price * (1 + float(settings.get("swing_breakeven_buffer_pct", 0.2)) / 100.0))
            atr_v = trade.get("atr_at_entry")
            trail_atr = float(settings.get("swing_trail_atr", 3.0))
            if atr_v and float(atr_v) > 0 and trail_atr > 0:
                hi = max(float(trade.get("max_price") or 0.0), live)
                new_stop = max(new_stop, hi - trail_atr * float(atr_v))
        if new_stop > stop + 1e-9:
            try:
                self.journal.update_stop_loss(trade["id"], new_stop)
            except Exception:      # Datenbank gesperrt, Platte voll: Der neue Stop gilt trotzdem, naechstes Mal wird er gespeichert
                logger.warning("Stop fuer %s nicht speicherbar.", t212, exc_info=True)
            logger.info("Swing: Stop fuer %s nachgezogen: %.4f -> %.4f (Kurs %.4f)", t212, stop, new_stop, live)
            trade["stop_loss"] = new_stop
            stop = new_stop

        self._broker_stop_sync(trade, t212, stop, live, settings, pos.quantity)

        if stop and live <= stop:
            self._exit_position(trade, t212, live, f"Stop-Loss ausgelöst ({stop:.4f})", settings, signal_price=live)
            return
        tp = trade.get("take_profit")
        if tp and live >= float(tp):
            self._exit_position(trade, t212, live, f"Take-Profit erreicht ({float(tp):.4f}, Sicherheitsziel)", settings,
                                signal_price=live)
            return

        # Trend-Exit: einmal pro Tag, wenn die Boerse offen ist und die Tagesdaten frisch sind
        is_open, since_open, bis_schluss = self._session_minutes(market)
        if not is_open or since_open < 5:
            return
        today = self._today_str()
        if self._swing_exit_checked.get(trade["id"]) == today:
            return
        if self._swing_needs_refresh(sym, today):
            self._swing_refresh_daily(sym, settings)
        att = self._swing_attempt.get(sym)
        df = self._swing_daily.get(sym)
        if not att or att[0] != today or not att[2] or self._swing_veraltet(df):
            if bis_schluss <= 60:
                self._notify_selten(f"trend:{t212}", f"Trading212-Bot: Trend-Ausstieg {t212} heute nicht geprüft",
                                    "Yahoo liefert keine aktuellen Tageskerzen. Der Stop gilt weiter. Geprüft wird, sobald die Kerzen da sind.",
                                    settings, 12 * 3600)
            return
        tz = (_MARKET_SCHEDULES.get(market) or {}).get("timezone") or timezone.utc
        try:
            entry_date = datetime.fromisoformat(trade["entry_time"]).astimezone(tz).date().isoformat()
        except Exception:
            entry_date = None
        should, why, _ = strat.trend_exit(df, entry_date=entry_date)
        if not should or self._exit_position(trade, t212, live, f"Swing-Exit: {why}", settings, signal_price=live):
            self._swing_exit_checked[trade["id"]] = today      # erst jetzt: ein gescheiterter Verkauf wird sonst nicht nachgeholt
