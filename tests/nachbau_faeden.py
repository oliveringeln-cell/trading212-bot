"""Kooperativer Ablauf mit virtueller Zeit: Der Bot-Thread und jeder Knopf im Dashboard sind echte Threads, aber es laeuft immer
genau einer. Gewechselt wird nur an Haltepunkten: time.sleep, HTTP-Anfrage, Schreiben einer Datei, Datenbank-Commit, Warten auf
eine Sperre. Dadurch ist jeder Ablauf wiederholbar, und ein Deadlock faellt sofort auf (niemand hat mehr einen Weckzeitpunkt).

Ersetzt im Modul app.bot_engine den Namen `threading` durch die Klassen Schloss, Ereignis und Faden.
Entstanden bei der Pruefung von PR #19 (2026-12-28). Selbst kein Test: benutzt von nachbau_swing.py und nachbau_etf.py."""
import threading as echt
import traceback


class Absturz(BaseException):
    """Der Prozess stirbt: laeuft an jedem `except Exception` vorbei."""


class Deadlock(BaseException):
    pass


class Akteur:
    nr = 0

    def __init__(self, name, art):
        Akteur.nr += 1
        self.nr, self.name, self.art = Akteur.nr, name, art     # art: "regie" | "bot" | "knopf"
        self.sem = echt.Semaphore(0)
        self.weck = None
        self.abbruch = False
        self.fertig = False
        self.fehler = None
        self.reihe = 0
        self.prozess = None


class Welt:
    def __init__(self, uhr):
        self.uhr = uhr                      # nachbau_t212.Uhr: .mono und .wecker werden mitbenutzt
        self.regie = Akteur("Regie", "regie")
        self.aktuell = self.regie
        self.akteure = [self.regie]
        self.reihe = 0
        self.punkte = 0                     # Haltepunkte des Bot-Threads (fuer "am k-ten Haltepunkt")
        self.haken = []                     # [(punkt, funktion)]
        self.deadlock = None
        self.prozess = 0                    # Nummer des laufenden Bot-Prozesses

    # -- Zeit
    def schlafen(self, s=0.0):
        ich = self.aktuell
        if ich.abbruch:
            raise Absturz(ich.name)
        self._wecken(ich, self.uhr.mono + max(float(s), 0.0))
        if ich.art == "bot":
            self.punkte += 1
            faellig = [h for h in self.haken if h[0] <= self.punkte]
            for h in faellig:
                self.haken.remove(h)
                h[1]()
        self._wechsel(ich)

    def _wecken(self, a, zeit):
        self.reihe += 1
        a.weck, a.reihe = zeit, self.reihe

    def _waehle(self):
        """Der naechste Akteur mit dem fruehesten Weckzeitpunkt. Ereignisse beim Broker (uhr.wecker) davor zuerst.
        None = keiner hat mehr einen Weckzeitpunkt, also Deadlock."""
        while True:
            wartend = [a for a in self.akteure if a.weck is not None]
            if not wartend:
                return None
            a = min(wartend, key=lambda x: (x.weck, x.reihe))
            faellig = [w for w in self.uhr.wecker if w[0] <= a.weck]
            if faellig:
                w = min(faellig, key=lambda x: x[0])
                self.uhr.wecker.remove(w)
                self.uhr.mono = max(self.uhr.mono, w[0])
                w[1]()
                continue
            self.uhr.mono = max(self.uhr.mono, a.weck)
            a.weck = None
            return a

    def _wechsel(self, ich):
        naechster = self._waehle()
        if naechster is None:               # keiner hat mehr einen Weckzeitpunkt: alle warten aufeinander
            self.deadlock = [f"{a.name} wartet auf {getattr(a, 'wartet_auf', '?')}" for a in self.akteure if not a.fertig]
            naechster = self.regie
            if ich is self.regie:
                raise Deadlock(self.deadlock)
        if naechster is not ich:
            self.aktuell = naechster
            naechster.sem.release()
            if ich.fertig:
                return
            ich.sem.acquire()
        self.aktuell = ich
        if self.deadlock and ich is self.regie:
            raise Deadlock(self.deadlock)
        if ich.abbruch:
            raise Absturz(ich.name)

    # -- Threads
    def starten(self, name, art, ziel):
        a = Akteur(name, art)
        a.prozess = self.prozess
        self.akteure.append(a)

        def lauf():
            a.sem.acquire()
            try:
                if not a.abbruch:
                    ziel()
            except Absturz:
                pass
            except BaseException:
                a.fehler = traceback.format_exc()
            a.fertig = True
            self.akteure.remove(a)
            for w in getattr(a, "wer_wartet", []):
                self._wecken(w, self.uhr.mono)
            self._wechsel(a)
        echt.Thread(target=lauf, daemon=True).start()
        self._wecken(a, self.uhr.mono)
        return a

    def prozess_toeten(self):
        """Alle Threads des laufenden Bot-Prozesses sterben am naechsten Haltepunkt (dort, wo sie gerade stehen)."""
        for a in list(self.akteure):
            if a is not self.regie and a.prozess == self.prozess:
                a.abbruch = True
                self._wecken(a, self.uhr.mono)
        self.prozess += 1


def threading_ersatz(welt_holen):
    """Modul-Ersatz fuer `threading` in app.bot_engine. welt_holen() liefert die laufende Welt."""

    class Schloss:
        wieder = False

        def __init__(self):
            self.halter, self.tiefe, self.warten = None, 0, []

        def acquire(self, blocking=True, timeout=-1):
            w = welt_holen()
            ich = w.aktuell
            ende = None if timeout is None or timeout < 0 else w.uhr.mono + timeout
            while True:
                if self.halter is None:
                    self.halter, self.tiefe = ich, 1
                    return True
                if self.wieder and self.halter is ich:
                    self.tiefe += 1
                    return True
                if not blocking or (ende is not None and w.uhr.mono >= ende):
                    return False
                self.warten.append(ich)
                ich.wartet_auf = f"{type(self).__name__} von {self.halter.name}"
                if ende is None:
                    ich.weck = None
                else:
                    w._wecken(ich, ende)
                try:
                    w._wechsel(ich)
                finally:
                    if ich in self.warten:
                        self.warten.remove(ich)

        def release(self):
            self.tiefe -= 1
            if self.tiefe == 0:
                self.halter = None
                for a in self.warten:       # wie in echt: Der Wartende wird nur geweckt, das Schloss kann vorher wieder weg sein
                    welt_holen()._wecken(a, welt_holen().uhr.mono)

        def __enter__(self):
            self.acquire()
            return self

        def __exit__(self, *a):
            self.release()

    class RSchloss(Schloss):
        wieder = True

    class Ereignis:
        def __init__(self):
            self.an, self.warten = False, []

        def is_set(self):
            return self.an

        def set(self):
            self.an = True
            for a in self.warten:
                welt_holen()._wecken(a, welt_holen().uhr.mono)

        def clear(self):
            self.an = False

        def wait(self, timeout=None):
            w = welt_holen()
            ich = w.aktuell
            if self.an:
                return True
            self.warten.append(ich)
            ich.wartet_auf = "Ereignis"
            if timeout is None:
                ich.weck = None
            else:
                w._wecken(ich, w.uhr.mono + timeout)
            try:
                w._wechsel(ich)
            finally:
                self.warten.remove(ich)
            return self.an

    class Faden:
        def __init__(self, target=None, daemon=None, args=(), kwargs=None, name=None):
            self.ziel, self.akteur = (lambda: target(*args, **(kwargs or {}))), None

        def start(self):
            self.akteur = welt_holen().starten("Bot-Thread", "bot", self.ziel)

        def is_alive(self):
            return self.akteur is not None and not self.akteur.fertig

        def join(self, timeout=None):
            w = welt_holen()
            ich, ende = w.aktuell, None if timeout is None else w.uhr.mono + timeout
            while self.is_alive() and (ende is None or w.uhr.mono < ende):
                self.akteur.__dict__.setdefault("wer_wartet", []).append(ich)
                ich.wartet_auf = "Ende des Bot-Threads"
                if ende is None:
                    ich.weck = None
                else:
                    w._wecken(ich, ende)
                try:
                    w._wechsel(ich)
                finally:
                    if ich in self.akteur.wer_wartet:
                        self.akteur.wer_wartet.remove(ich)

    class Modul:
        Lock, RLock, Event, Thread = Schloss, RSchloss, Ereignis, Faden
        current_thread = staticmethod(echt.current_thread)
    return Modul
