"""Lädt den Bot-Code aus einem Ordner und dichtet ihn ab: kein Netz, keine .env, keine Schlüssel.

Mit `--app <Ordner>` prüft derselbe Replay auch einen anderen Stand des Bots (z. B. einen Pull Request).
Der fremde Ordner wird nur gelesen: keine Zwischendateien, kein data/-Ordner. Versucht der Bot doch, dort zu schreiben,
bricht der Lauf mit einer Meldung ab (Schreibsperre).
"""
from __future__ import annotations

import hashlib
import importlib
import logging
import os
import pathlib
import platform
import socket
import sqlite3
import subprocess
import sys
import tempfile
import urllib.parse
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Optional

import httpx
import numpy as np
import pandas as pd
from curl_cffi import Curl

from sim.replay.uhr import Zeitersatz, _ModulErsatz

EIGENER_ORDNER = Path(__file__).resolve().parents[2]
_GEHEIM = ("T212_", "ENABLE_LIVE", "TWELVEDATA", "DASHBOARD_", "ALPACA", "LOG_LEVEL")
_MODULE = ("config", "indicators", "journal", "market_data", "notifications", "risk_manager", "state",
           "trading212_client", "broker_stop", "strategy.base", "strategy.swing_pullback", "bot_engine")
_NEUERE = ("state_file", "kalender", "strategy.etf_ziel", "etf_modus")      # gibt es erst in Ständen mit ETF-Modus


class NetzGesperrt(RuntimeError):
    """Im Replay darf nichts ins Internet."""


def _gesperrt(*a, **k):
    raise NetzGesperrt("Netzzugriff im Replay gesperrt")


@contextmanager
def ohne_netz():
    """Sperrt alle Netzverbindungen dieses Prozesses, solange der Block läuft. curl_cffi (damit fragt yfinance bei Yahoo an) geht nicht
    über Pythons socket und braucht deshalb eine eigene Sperre."""
    namen = [(socket.socket, "connect"), (socket.socket, "connect_ex"), (socket, "create_connection"), (socket, "getaddrinfo"), (Curl, "perform")]
    alt = [(o, n, getattr(o, n)) for o, n in namen]
    for o, n in namen:
        setattr(o, n, _gesperrt)
    try:
        yield
    finally:
        for o, n, w in alt:
            setattr(o, n, w)


# ---------------------------------------------------------------------------
# Schreibsperre: Der Ordner des geprüften Bots kann der des Live-Bots sein, mit echten Dateien in data/
# ---------------------------------------------------------------------------
class SchreibenGesperrt(PermissionError):
    """Der Bot wollte im Replay in seinen eigenen Ordner schreiben, eine .env lesen oder ein anderes Programm starten."""


_SPERRE: dict = {"ordner": None, "frei": None, "versucht": [], "waechter": False}
_SCHREIBFLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
# Ereignis -> so viele seiner ersten Angaben sind Pfade
_PFADE = {**dict.fromkeys(("open", "sqlite3.connect", "os.remove", "os.mkdir", "os.rmdir", "os.truncate", "os.chmod", "os.utime"), 1),
          **dict.fromkeys(("os.rename", "os.link", "os.symlink", "_winapi.CopyFile2"), 2)}
_PROGRAMME = ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.startfile")      # dort gilt die Sperre nicht


def _liegt_in(pfad: str, ordner: Optional[str]) -> bool:
    return ordner is not None and (pfad == ordner or pfad.startswith(ordner + os.sep))


def _norm(pfad) -> str:
    """Der wirkliche Ort, auch hinter Verknüpfungen und in der langen Schreibweise von Windows."""
    text = os.fsdecode(pfad)
    return os.path.normcase(os.path.realpath(text[4:] if text.startswith("\\\\?\\") else text))


def _sqlite_pfad(ziel) -> Optional[str]:
    """Die Datei hinter sqlite3.connect, auch als file:-Adresse. None = nur im Speicher oder nur zum Lesen."""
    text = os.fsdecode(ziel)
    if not text.lower().startswith("file:"):
        return None if text in ("", ":memory:") else text
    teile = urllib.parse.urlsplit(text)
    if urllib.parse.parse_qs(teile.query).get("mode", [""])[-1] in ("ro", "memory"):
        return None
    pfad = urllib.parse.unquote(teile.path)
    return pfad[1:] if os.name == "nt" and pfad[:1] == "/" and pfad[2:3] == ":" else pfad      # /C:/… -> C:/…


def _waechter(ereignis: str, args: tuple) -> None:
    """Python ruft diese Funktion vor jedem Dateizugriff auf (sys.addaudithook), egal auf welchem Weg der Bot ihn macht.
    Ohne aktive Sperre tut sie nichts. Nicht zu sehen sind hier ctypes und in SQLite ATTACH und VACUUM INTO."""
    if _SPERRE["ordner"] is None:
        return
    if ereignis in _PROGRAMME:
        _verbieten("ein anderes Programm starten", str(args[0]))
    for nr, ziel in enumerate(args[:_PFADE.get(ereignis, 0)]):
        if ereignis == "sqlite3.connect" and ziel is not None:
            ziel = _sqlite_pfad(ziel)
        if ziel is None or isinstance(ziel, int):
            continue                                    # schon offene Datei, oder nichts zu schützen
        name = os.path.basename(os.fsdecode(ziel)).lower()
        if name.startswith(".env") and name != ".env.example" or name.endswith(".env"):      # auch .env.alt oder uebungskonto.env
            _verbieten(".env lesen", os.fsdecode(ziel))
        if ereignis == "_winapi.CopyFile2" and nr == 0:
            continue                                    # die Quelle wird nur gelesen
        if ereignis == "open":
            modus, flags = args[1], args[2]
            if not (any(z in modus for z in "wax+") if isinstance(modus, str) else flags & _SCHREIBFLAGS):
                continue                                # nur lesen
        pfad = _norm(ziel)
        if _liegt_in(pfad, _SPERRE["ordner"]) and not _liegt_in(pfad, _SPERRE["frei"]) and "__pycache__" not in pfad:
            _verbieten("Schreiben in den Ordner des Bots", pfad)


def _verbieten(was: str, ziel: str) -> None:
    _SPERRE["versucht"].append(ziel)
    raise SchreibenGesperrt(13, f"Im Replay gesperrt: {was}", ziel)


@contextmanager
def schreibsperre(ordner: Path, frei: Optional[Path] = None):
    """Solange der Block läuft, darf in `ordner` niemand schreiben, außer in den Unterordner `frei` (Ausgabe des Laufs).
    Ein Versuch ist ein Fehler, auch wenn der Bot ihn selbst abfängt und nur ins Log schreibt."""
    if not _SPERRE["waechter"]:
        sys.addaudithook(_waechter)                     # lässt sich nicht mehr abmelden, ist aber ohne Sperre untätig
        _SPERRE["waechter"] = True
    alt = {k: _SPERRE[k] for k in ("ordner", "frei", "versucht")}
    _SPERRE.update(ordner=_norm(ordner), frei=_norm(str(frei)) if frei is not None else None, versucht=[])
    try:
        yield
        if _SPERRE["versucht"]:
            raise SchreibenGesperrt(13, "Der Bot wollte im Replay in seinen eigenen Ordner schreiben (oder eine .env lesen, oder ein anderes "
                                        "Programm starten). Das muss in umgebung.bot_umgebung umgelenkt werden", _SPERRE["versucht"][0])
    finally:
        _SPERRE.update(alt)


def ohne_schluessel(m: SimpleNamespace) -> None:
    """Bricht ab, sobald der Bot echte Zugangsdaten kennt. Wird beim Laden und vor jedem Start des Bots geprüft."""
    if m.config.env_settings.t212_api_key or m.config.env_settings.is_live:
        raise RuntimeError("Der Bot hat Zugangsdaten geladen. Der Replay läuft nur ohne.")


def lade_app(app_ordner: Optional[str] = None) -> SimpleNamespace:
    """Importiert das Paket `app` aus `app_ordner` (Standard: dieses Repo). Pro Prozess nur ein Stand möglich."""
    ordner = Path(app_ordner or EIGENER_ORDNER).resolve()
    if not (ordner / "app" / "bot_engine.py").exists():
        raise FileNotFoundError(f"Kein Bot-Code gefunden: {ordner / 'app' / 'bot_engine.py'}")
    geladen = sys.modules.get("app")
    if geladen is not None:
        woher = Path(list(geladen.__path__)[0]).resolve().parent
        if woher != ordner:
            raise RuntimeError(f"In diesem Prozess ist schon der Bot aus {woher} geladen, gewünscht ist {ordner}")
    else:
        for k in list(os.environ):
            if k.upper().startswith(_GEHEIM):
                del os.environ[k]                       # Schlüssel dieses Rechners gehen den Replay nichts an
        if ordner != EIGENER_ORDNER:
            sys.pycache_prefix = str(Path(tempfile.gettempdir()) / "replay_pycache")
        echt_mkdir, cwd = pathlib.Path.mkdir, os.getcwd()

        def mkdir(self, *a, **k):                       # app/config.py legt beim Import data/ an: hier nicht nötig
            if ordner in Path(os.path.abspath(self)).parents:
                return None
            return echt_mkdir(self, *a, **k)
        leer = tempfile.mkdtemp(prefix="replay_leer_")  # hier liegt keine .env, der Bot liest sie aus dem Startordner
        sys.path.insert(0, str(ordner))
        try:
            pathlib.Path.mkdir = mkdir
            os.chdir(leer)
            with schreibsperre(ordner), ohne_netz():
                importlib.import_module("app.bot_engine")
                for n in _NEUERE:                       # der Bot lädt sie erst bei Bedarf, dann bekämen sie die echte Uhr
                    if (ordner / "app" / f"{n.replace('.', '/')}.py").exists():
                        importlib.import_module(f"app.{n}")
        finally:
            os.chdir(cwd)
            pathlib.Path.mkdir = echt_mkdir
            sys.path.remove(str(ordner))
            try:
                os.rmdir(leer)
            except OSError:
                pass
    m = SimpleNamespace(ordner=ordner, **{n.replace(".", "_"): importlib.import_module(f"app.{n}") for n in _MODULE},
                        **{n.replace(".", "_"): sys.modules.get(f"app.{n}") for n in _NEUERE})
    if Path(m.bot_engine.__file__).resolve().parents[1] != ordner:
        raise RuntimeError(f"Falscher Bot-Code geladen: {m.bot_engine.__file__}")
    ohne_schluessel(m)
    return m


def numpy_fehlerhaft() -> bool:
    """Trifft der numpy-Fehler 28681 diesen Rechner? Dann überschreibt `a - b` bei großen Feldern still das Feld a."""
    a, b = np.ones(100_000), np.ones(100_000)
    c = a - b
    return bool(a[0] != 1.0 or c[0] != 0.0)


def rechner_stand() -> str:
    """Womit gerechnet wurde. Zwei Rechner können sonst still verschiedene Ergebnisse liefern."""
    text = f"Python {platform.python_version()}, numpy {np.__version__}, pandas {pd.__version__}, {platform.system()} {platform.machine()}"
    return text + (". **Achtung:** Dieses numpy überschreibt mit diesem Python still Zwischenergebnisse (numpy-Fehler 28681), das Ergebnis "
                   "mit einem neueren numpy gegenrechnen" if numpy_fehlerhaft() else "")


def code_stand(app_ordner: Optional[str] = None) -> str:
    """Welcher Bot-Code wurde geprüft, mit welchem Replay? Für den Kopf jedes Berichts.
    Der Commit ist der letzte, der den Bot (app/, settings.json, watchlist.json) bzw. den Replay verändert hat."""
    ordner = Path(app_ordner or EIGENER_ORDNER).resolve()
    bot = ("app", "settings.json", "watchlist.json")

    def git(wo: Path, *a) -> str:
        r = subprocess.run(["git", "--no-optional-locks", "-C", str(wo), *a], capture_output=True, text=True, encoding="utf-8", errors="replace")
        return r.stdout.strip() if r.returncode == 0 else ""

    def stand(wo: Path, *pfade) -> str:
        s = git(wo, "log", "-1", "--format=%h vom %cs", "--", *pfade)
        return s + (" mit lokalen Änderungen" if s and git(wo, "status", "--porcelain", "--", *pfade) else "")

    def ausgepackt() -> str:
        """Ein mit `git archive` ausgepackter Ordner weiß nichts mehr von Git. Dann werden seine Dateien mit den letzten Ständen
        dieses Repos verglichen, über alle Branches. Zurück: der Commit, wenn alles übereinstimmt."""
        def blob(p: Path) -> str:
            daten = p.read_bytes().replace(bytes([13, 10]), bytes([10]))      # auf Windows packt git andere Zeilenenden aus
            return hashlib.sha1(f"blob {len(daten)}".encode() + bytes(1) + daten).hexdigest()
        da = {p.relative_to(ordner).as_posix(): blob(p) for p in [*(ordner / "app").rglob("*.*"), *(ordner / n for n in bot[1:])]
              if p.is_file() and "__pycache__" not in p.parts}
        for commit in git(EIGENER_ORDNER, "log", "--all", "-100", "--format=%h vom %cs", "--", *bot).splitlines():
            zeilen = [z.split(None, 3) for z in git(EIGENER_ORDNER, "ls-tree", "-r", commit.split()[0], "--", *bot).splitlines()]
            if zeilen and {z[3]: z[2] for z in zeilen} == da:
                return commit
        return ""
    try:
        app, replay, zweig = stand(ordner, *bot), stand(EIGENER_ORDNER, "sim/replay"), git(ordner, "rev-parse", "--abbrev-ref", "HEAD")
        if not app and (app := ausgepackt()):
            zweig = "keiner (ausgepackt)"
    except OSError:
        app = replay = zweig = ""
    return f"`{ordner.name}`, Branch {zweig}, Commit {app}, Replay-Commit {replay}" if app else f"`{ordner}`"


# ---------------------------------------------------------------------------
class _DauerVerbindung(sqlite3.Connection):
    """close() lässt die Datei offen. Das Journal öffnet sie sonst viele tausend Mal am simulierten Tag."""
    halter: Optional["SqliteErsatz"] = None

    def execute(self, sql, *a):
        if self.halter is not None and self.halter.vor_journal is not None and sql.lstrip()[:6].upper() in ("INSERT", "UPDATE", "DELETE"):
            self.halter.vor_journal()
        return super().execute(sql, *a)

    def close(self) -> None:
        if self.in_transaction:
            self.rollback()

    def wirklich_zu(self) -> None:
        sqlite3.Connection.close(self)


class SqliteErsatz:
    """sqlite3 fürs Journal: gleiche Datei, gleiche Befehle, nur ohne Warten auf die Festplatte."""

    def __init__(self):
        self._offen: dict[str, _DauerVerbindung] = {}
        self.modul = _ModulErsatz(sqlite3, connect=self.connect)
        # Einhängepunkte für Störungen: gerufen, bevor der Bot ins Journal bzw. in eine Merk-Datei schreibt. Ein Fehler darin verhindert es
        self.vor_journal: Optional[Callable[[], None]] = None
        self.vor_datei: Optional[Callable[[Path], None]] = None

    def connect(self, pfad, *a, **k):
        key = str(pfad)
        c = self._offen.get(key)
        if c is None:
            c = self._offen[key] = sqlite3.connect(key, factory=_DauerVerbindung)
            c.halter = self
            for pragma in ("synchronous=OFF", "journal_mode=MEMORY", "locking_mode=EXCLUSIVE"):
                c.execute(f"PRAGMA {pragma}")
        return c

    def alle_zu(self) -> None:
        for c in self._offen.values():
            c.close()
            c.wirklich_zu()
        self._offen.clear()


class _SpeicherPfad(type(Path())):
    """Dateipfad, dessen Textdateien im Arbeitsspeicher liegen. Der Bot schreibt equity_guard.json jede Minute, das
    wären im Replay Millionen Schreibvorgänge. Sobald jemand die Datei anders anfasst (umbenennen, öffnen), kommt der
    Inhalt vorher auf die Platte."""
    speicher: dict = {}

    def exists(self, **k) -> bool:
        return str(self) in self.speicher or super().exists(**k)

    def read_text(self, encoding=None, errors=None) -> str:
        e = self.speicher.get(str(self))
        return e[0] if e is not None else super().read_text(encoding, errors)

    def write_text(self, data, encoding=None, errors=None, newline=None) -> int:
        self.speicher[str(self)] = (data, encoding)
        return len(data)

    def __fspath__(self) -> str:
        self.auf_platte(str(self))
        return str(self)

    @classmethod
    def auf_platte(cls, name: Optional[str] = None) -> None:
        for k in ([name] if name is not None else list(cls.speicher)):
            e = cls.speicher.pop(k, None)
            if e is not None:
                Path(k).write_text(e[0], encoding=e[1])


def speicher_pfad(ordner: Path) -> Path:
    """Eigener Speicher je Lauf."""
    return type("SpeicherPfad", (_SpeicherPfad,), {"speicher": {}})(ordner)


class Meldungen:
    """Ersatz für app.notifications.notify: sammelt die Meldungen, statt sie anzuzeigen."""

    def __init__(self, uhr, weiter: Callable[[str, str], None]):
        self.uhr, self.weiter = uhr, weiter
        self.liste: list[tuple[float, str, str]] = []

    def notify(self, title: str, message: str, enabled: bool = True, sound: bool = True) -> None:
        self.liste.append((self.uhr.jetzt, title, message))
        self.weiter(title, message)


class LogFaenger(logging.Handler):
    """Fängt das Log des Bots ab und versieht es mit der künstlichen Zeit."""

    def __init__(self, uhr, ziel: Callable[[logging.LogRecord, str], None]):
        super().__init__(logging.INFO)
        self.uhr, self.ziel = uhr, ziel

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.ziel(record, record.getMessage())
        except Exception:                               # ein Fehler im Protokoll darf den Bot nicht stören
            self.handleError(record)


@contextmanager
def log_umleiten(faenger: LogFaenger):
    """Leitet das gesamte Python-Log um und stellt danach alles wieder her."""
    wurzel = logging.getLogger()
    alt, stufe = wurzel.handlers[:], wurzel.level
    leise = {n: logging.getLogger(n).level for n in ("httpx", "httpcore", "yfinance", "peewee", "asyncio")}
    wurzel.handlers[:] = [faenger]
    wurzel.setLevel(logging.INFO)
    for n in leise:
        logging.getLogger(n).setLevel(logging.WARNING)
    try:
        yield
    finally:
        wurzel.handlers[:] = alt
        wurzel.setLevel(stufe)
        for n, s in leise.items():
            logging.getLogger(n).setLevel(s)


# Der Bot rechnet jede Minute für 48 Titel dasselbe aus, obwohl sich die Tageskerzen nur einmal am Tag ändern.
# Die zwei folgenden Funktionen merken sich das Ergebnis, solange die Kerzentabellen dieselben sind. Beide Originale
# haben keine Nebenwirkungen, das Ergebnis ist also gleich. Abschaltbar mit --ohne-gedaechtnis, ein Test prüft beides.
def rang_gedaechtnis(bot_klasse):
    echt = bot_klasse._swing_ranks
    merk: dict = {}

    def _swing_ranks(self, universe):
        tabellen = [self._swing_daily.get(e["yf_symbol"]) for e in universe]
        alt = merk.get("tabellen")
        if alt is None or len(alt) != len(tabellen) or any(a is not b for a, b in zip(alt, tabellen)):
            merk["tabellen"], merk["raenge"] = tabellen, echt(self, universe)
        return dict(merk["raenge"])
    return _swing_ranks


def setup_gedaechtnis(strategie_klasse):
    echt = strategie_klasse.evaluate
    merk: dict[int, tuple] = {}

    def evaluate(self, d):
        e = merk.get(id(d))
        if e is not None and e[0] is d and e[1] == self.settings:      # nach Inhalt: neuere Bot-Stände lesen sie jede Minute neu
            return e[2]
        r = echt(self, d)
        if len(merk) > 400:
            merk.clear()
        merk[id(d)] = (d, dict(self.settings), r)
        return r
    return evaluate


@contextmanager
def bot_umgebung(m: SimpleNamespace, uhr, kurse, broker, melder: Meldungen, datenordner: Path,
                 twelvedata: bool = False, gedaechtnis: bool = True):
    """Setzt alle Ersetzungen für einen Lauf und nimmt sie danach zurück."""
    kurse.Fehler = m.market_data.MarketDataError
    db = SqliteErsatz()
    datenordner = datenordner if isinstance(datenordner, _SpeicherPfad) else speicher_pfad(datenordner)

    def client(*a, **k):
        k.pop("transport", None)
        return httpx.Client(*a, transport=httpx.MockTransport(broker.http), **k)
    zusatz = {
        id(httpx): _ModulErsatz(httpx, Client=client),
        id(sqlite3): db.modul,
        id(Path): type(datenordner),                       # sonst läse der Bot an den Dateien im Speicher vorbei
        id(m.market_data.fetch_candles): kurse.fetch_candles,
        id(m.market_data.fetch_next_earnings): kurse.fetch_next_earnings,
        id(m.market_data.fetch_twelvedata_quote): kurse.fetch_twelvedata_quote,
        id(m.notifications.notify): melder.notify,
        id(m.config.JOURNAL_DB_FILE): datenordner / "journal.db",
        id(m.config.DATA_DIR): datenordner,
        id(m.market_data.yf): _ModulErsatz(SimpleNamespace(__name__="yfinance"), Ticker=_gesperrt, download=_gesperrt),
    }
    def ersetzen(pfad, text):
        if db.vor_datei is not None:
            db.vor_datei(pfad)
        pfad.write_text(text, encoding="utf-8")
    # Neuere Bot-Stände schreiben ihre Merk-Dateien über app/state_file.py. Auch die bleiben im Arbeitsspeicher.
    merk_dateien = {("app.state_file", "_ersetzen"): ersetzen}
    env, alt_key = m.config.env_settings, m.config.env_settings.twelvedata_api_key
    strat, bot = m.strategy_swing_pullback.SwingPullbackStrategy, m.bot_engine.BotEngine
    echt, echte_raenge = strat.evaluate, bot._swing_ranks
    try:
        env.twelvedata_api_key = "replay" if twelvedata else ""
        if gedaechtnis:
            strat.evaluate, bot._swing_ranks = setup_gedaechtnis(strat), rang_gedaechtnis(bot)
        with Zeitersatz(uhr, zusatz, merk_dateien), ohne_netz(), schreibsperre(m.ordner, datenordner):
            yield db
    finally:
        strat.evaluate, bot._swing_ranks = echt, echte_raenge
        env.twelvedata_api_key = alt_key
        db.alle_zu()
        datenordner.auf_platte()


class Protokoll:
    """Alles, was passiert, in zeitlicher Reihenfolge: Broker, Bot-Log, Störungen, Mensch.
    Die letzten Einträge bleiben im Speicher (für den „Ablauf“ eines Verstoßes), alle gehen in eine Textdatei."""

    def __init__(self, uhr, datei: Optional[Path] = None, merken: int = 4000):
        self.uhr = uhr
        self.letzte: deque = deque(maxlen=merken)
        self._f = open(datei, "w", encoding="utf-8") if datei else None
        self.anzahl = 0

    def __call__(self, wer: str, art: str, ticker: str = "", text: str = "", ts: Optional[float] = None, **mehr) -> None:
        ts = self.uhr.jetzt if ts is None else ts
        self.anzahl += 1
        self.letzte.append({"ts": ts, "wer": wer, "art": art, "ticker": ticker, "text": text, **mehr})
        if self._f is not None:
            self._f.write(f"{self.uhr_text(ts)} {wer:<8} {ticker + ' ' if ticker else ''}{text}\n")

    def uhr_text(self, ts: float) -> str:
        from datetime import datetime
        return datetime.fromtimestamp(ts, self.uhr.zone).strftime("%Y-%m-%d %H:%M:%S")

    def schliessen(self) -> None:
        if self._f is not None:
            self._f.close()
            self._f = None
