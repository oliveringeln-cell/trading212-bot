"""Künstliche Uhr für den Replay.

Der Bot fragt an vielen Stellen nach der Zeit (datetime.now, date.today, time.time, time.monotonic,
time.sleep, pd.Timestamp.now). In den app-Modulen werden diese Namen durch Fassungen ersetzt, die unsere
künstliche Uhr lesen. sleep() wartet nicht, sondern stellt die Uhr vor. So laufen Jahre in Minuten.

Ersetzt wird nur innerhalb der app-Module (nicht im ganzen Python), und beim Verlassen des
`Zeitersatz`-Blocks ist alles wieder wie vorher.
"""
from __future__ import annotations

import datetime as _dt
import heapq
import itertools
import sys
import threading as _threading
import time as _time
import types
from typing import Callable, Optional
from zoneinfo import ZoneInfo

import pandas as _pd

UTC = _dt.timezone.utc


class Neustart(BaseException):
    """Der Bot-Prozess wird hart beendet (Absturz, Stromausfall, Dienst-Neustart).

    Absichtlich KEINE normale Exception: kein `except Exception` im Bot darf ihn abfangen,
    genau wie ein echter Stromausfall. Alles im Arbeitsspeicher ist danach weg, Dateien bleiben."""

    def __init__(self, pause_s: float = 30.0, grund: str = "Neustart"):
        super().__init__(grund)
        self.pause_s = float(pause_s)
        self.grund = grund


class BotHaengt(BaseException):
    """Der Bot kommt nicht mehr aus einem Durchlauf heraus (künstliche Zeit weit hinter dem Laufende)."""


class Uhr:
    """Künstliche Zeit in Sekunden seit 1970 (UTC). Läuft nur vorwärts."""

    def __init__(self, start: float, ende: Optional[float] = None, zone: str = "Europe/Berlin"):
        self.jetzt = float(start)
        self.start = float(start)
        self.ende = float(ende) if ende is not None else None
        self.zone = ZoneInfo(zone)
        self._mono_start = 86_400.0            # wie ein Rechner, der schon einen Tag läuft
        self._wecker: list = []
        self._nr = itertools.count()
        # Wird am Ende jedes Bot-Durchlaufs gerufen (statt des echten Wartens), siehe lauf.py
        self.takt_ende: Optional[Callable[["UhrEvent", float], None]] = None

    # -- Lesen ------------------------------------------------------------
    def time(self) -> float:
        return self.jetzt

    def monotonic(self) -> float:
        return self._mono_start + (self.jetzt - self.start)

    def datum(self, tz=None) -> _dt.datetime:
        return _dt.datetime.fromtimestamp(self.jetzt, tz or self.zone)

    # -- Stellen ----------------------------------------------------------
    def sleep(self, sekunden: float) -> None:
        if sekunden < 0:
            raise ValueError("sleep length must be non-negative")   # wie das echte time.sleep
        self.stelle(self.jetzt + float(sekunden))

    def stelle(self, ziel: float) -> None:
        """Stellt die Uhr auf `ziel` und löst unterwegs fällige Wecker in der richtigen Reihenfolge aus.
        Ein Wecker darf selbst Zeit verbrauchen oder einen Neustart auslösen."""
        while self._wecker and self._wecker[0][0] <= ziel:
            ts, _, fn = heapq.heappop(self._wecker)
            if ts > self.jetzt:
                self.jetzt = ts
            fn()
        if ziel > self.jetzt:
            self.jetzt = ziel
        if self.ende is not None and self.jetzt > self.ende + 6 * 3600:
            raise BotHaengt(f"Durchlauf endet nicht (Zeit {self.datum()})")

    def wecker(self, ts: float, fn: Callable[[], None]) -> None:
        """Ruft `fn` auf, sobald die Uhr `ts` erreicht."""
        heapq.heappush(self._wecker, (float(ts), next(self._nr), fn))


# ---------------------------------------------------------------------------
# Ersatz für threading.Event / Thread / RLock: alles läuft in EINEM Faden, reproduzierbar
# ---------------------------------------------------------------------------
class UhrEvent:
    """Wie threading.Event, aber wait() stellt die künstliche Uhr vor."""

    def __init__(self, uhr: Uhr):
        self._uhr = uhr
        self._an = False

    def set(self) -> None:
        self._an = True

    def clear(self) -> None:
        self._an = False

    def is_set(self) -> bool:
        return self._an

    isSet = is_set

    def wait(self, timeout: Optional[float] = None) -> bool:
        if self._an:
            return True
        if timeout is None:
            raise RuntimeError("Warten ohne Zeitlimit würde den Replay für immer anhalten")
        if self._uhr.takt_ende is not None:
            self._uhr.takt_ende(self, float(timeout))
        else:
            self._uhr.sleep(timeout)
        return self._an


class UhrThread:
    """Wie threading.Thread, startet aber keinen echten Faden. Der Replay ruft lauf() selbst auf."""

    def __init__(self, group=None, target=None, name=None, args=(), kwargs=None, *, daemon=None):
        self._target, self._args, self._kwargs = target, args, kwargs or {}
        self.name, self.daemon = name or "Replay", daemon
        self.gestartet = False
        self.fertig = False

    def start(self) -> None:
        if self.gestartet:
            raise RuntimeError("threads can only be started once")
        self.gestartet = True

    def is_alive(self) -> bool:
        return self.gestartet and not self.fertig

    def join(self, timeout=None) -> None:
        return None

    def lauf(self) -> None:
        try:
            self._target(*self._args, **self._kwargs)
        finally:
            self.fertig = True


class UhrSperre:
    """Wie threading.RLock. Im gehärteten Bot kommt der Notfall-Knopf aus einem zweiten Faden und wartet auf dieser Sperre,
    bis ein laufender Kauf fertig ist. Hier gibt es nur einen Faden, der die Sperre immer sofort bekommt. Der Knopfdruck
    wird deshalb mit danach() vorgemerkt und läuft, sobald der Bot sie loslässt."""

    def __init__(self):
        self._tiefe = 0
        self._danach: list[Callable[[], None]] = []

    def besetzt(self) -> bool:
        return self._tiefe > 0

    def danach(self, fn: Callable[[], None]) -> None:
        self._danach.append(fn)

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        self._tiefe += 1
        return True

    def release(self) -> None:
        if not self._tiefe:
            raise RuntimeError("cannot release un-acquired lock")
        self._tiefe -= 1
        while not self._tiefe and self._danach:
            self._danach.pop(0)()

    def __enter__(self) -> bool:
        return self.acquire()

    def __exit__(self, typ, *rest) -> None:
        if typ is not None and issubclass(typ, (Neustart, BotHaengt)):
            self._danach.clear()                               # der Prozess ist weg, mit ihm der Knopfdruck
        self.release()


# ---------------------------------------------------------------------------
# Ersatz-Fassungen der Zeit-Bausteine
# ---------------------------------------------------------------------------
class _ModulErsatz(types.ModuleType):
    """Reicht alles an das echte Modul weiter, außer den ersetzten Namen."""

    def __init__(self, echt, **neu):
        super().__init__(echt.__name__)
        self.__dict__["_echt"] = echt
        self.__dict__.update(neu)

    def __getattr__(self, name):
        return getattr(self.__dict__["_echt"], name)


def _datetime_klasse(uhr: Uhr):
    echt = _dt.datetime

    class Meta(type):
        def __instancecheck__(cls, x):
            return isinstance(x, echt)

        def __subclasscheck__(cls, c):
            return issubclass(c, echt)

    class datetime(echt, metaclass=Meta):       # noqa: N801 - heißt absichtlich wie das Original
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return echt.fromtimestamp(uhr.jetzt, uhr.zone).replace(tzinfo=None)
            return echt.fromtimestamp(uhr.jetzt, tz)

        @classmethod
        def today(cls):
            return cls.now()

        @classmethod
        def utcnow(cls):
            return echt.fromtimestamp(uhr.jetzt, UTC).replace(tzinfo=None)

        @classmethod
        def fromtimestamp(cls, ts, tz=None):
            if tz is None:
                return echt.fromtimestamp(ts, uhr.zone).replace(tzinfo=None)
            return echt.fromtimestamp(ts, tz)

    return datetime


def _date_klasse(uhr: Uhr):
    echt = _dt.date

    class Meta(type):
        def __instancecheck__(cls, x):
            return isinstance(x, echt)

        def __subclasscheck__(cls, c):
            return issubclass(c, echt)

    class date(echt, metaclass=Meta):           # noqa: N801
        @classmethod
        def today(cls):
            return _dt.datetime.fromtimestamp(uhr.jetzt, uhr.zone).date()

    return date


def _timestamp_klasse(uhr: Uhr):
    echt = _pd.Timestamp

    class Meta(type):
        def __instancecheck__(cls, x):
            return isinstance(x, echt)

        def __subclasscheck__(cls, c):
            return issubclass(c, echt)

        def __call__(cls, *a, **k):
            if a and a[0] in ("now", "today") and len(a) == 1:
                return cls.now(k.get("tz"))
            return echt(*a, **k)

        def __getattr__(cls, name):
            return getattr(echt, name)

    class Timestamp(metaclass=Meta):
        @staticmethod
        def now(tz=None):
            if tz is None:
                return echt(uhr.jetzt, unit="s", tz="UTC").tz_convert(uhr.zone).tz_localize(None)
            return echt(uhr.jetzt, unit="s", tz=tz)

        @staticmethod
        def today(tz=None):
            return Timestamp.now(tz)

        @staticmethod
        def utcnow():
            return echt(uhr.jetzt, unit="s", tz="UTC")

    return Timestamp


def ersatz_tabelle(uhr: Uhr) -> dict[int, object]:
    """id(Original) -> Ersatz, für alles, was in app-Modulen auf die Zeit zugreift."""
    dtk, dk = _datetime_klasse(uhr), _date_klasse(uhr)

    def lokal(sek=None):
        ts = uhr.jetzt if sek is None else sek
        return _dt.datetime.fromtimestamp(ts, uhr.zone).timetuple()

    zeit = _ModulErsatz(
        _time, time=uhr.time, monotonic=uhr.monotonic, perf_counter=uhr.monotonic, sleep=uhr.sleep,
        time_ns=lambda: int(uhr.jetzt * 1e9), monotonic_ns=lambda: int(uhr.monotonic() * 1e9),
        localtime=lokal, gmtime=lambda sek=None: _time.gmtime(uhr.jetzt if sek is None else sek),
        strftime=lambda fmt, t=None: _time.strftime(fmt, t if t is not None else lokal()),
    )
    faeden = _ModulErsatz(_threading, Event=lambda: UhrEvent(uhr), Thread=UhrThread, RLock=UhrSperre)
    return {
        id(_time): zeit,
        id(_time.time): uhr.time,
        id(_time.sleep): uhr.sleep,
        id(_time.monotonic): uhr.monotonic,
        id(_dt): _ModulErsatz(_dt, datetime=dtk, date=dk),
        id(_dt.datetime): dtk,
        id(_dt.date): dk,
        id(_pd): _ModulErsatz(_pd, Timestamp=_timestamp_klasse(uhr)),
        id(_pd.Timestamp): _timestamp_klasse(uhr),
        id(_threading): faeden,
        id(_threading.Event): faeden.Event,
        id(_threading.Thread): UhrThread,
        id(_threading.RLock): UhrSperre,
    }


class Zeitersatz:
    """Tauscht die Zeit-Bausteine in allen geladenen app-Modulen aus und stellt sie danach wieder her.

    `zusatz` nimmt weitere Ersetzungen auf, z. B. {id(httpx): …}. `namen` ersetzt gezielt Namen in
    einem Modul, z. B. {("app.bot_engine", "notify"): …}."""

    def __init__(self, uhr: Uhr, zusatz: Optional[dict[int, object]] = None,
                 namen: Optional[dict[tuple[str, str], object]] = None, paket: str = "app"):
        self.tabelle = {**ersatz_tabelle(uhr), **(zusatz or {})}
        self.namen = dict(namen or {})
        self.paket = paket
        self._alt: list[tuple[object, str, object]] = []

    def anwenden(self) -> None:
        for modname, mod in list(sys.modules.items()):
            if mod is None or not (modname == self.paket or modname.startswith(self.paket + ".")):
                continue
            for name, wert in list(vars(mod).items()):
                neu = self.tabelle.get(id(wert))
                if neu is not None:
                    self._setze(mod, name, neu)
        for (modname, name), neu in self.namen.items():
            mod = sys.modules.get(modname)
            if mod is not None and hasattr(mod, name) and getattr(mod, name) is not neu:
                self._setze(mod, name, neu)

    def _setze(self, mod, name, neu) -> None:
        self._alt.append((mod, name, getattr(mod, name)))
        setattr(mod, name, neu)

    def __enter__(self) -> "Zeitersatz":
        self.anwenden()
        return self

    def __exit__(self, *exc) -> None:
        for mod, name, alt in reversed(self._alt):
            setattr(mod, name, alt)
        self._alt.clear()
