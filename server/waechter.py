"""Der Wächter: meldet aufs Handy, wenn ein Bot auf dem Server nicht mehr arbeitet. Ein Programm für beide Bots.

Ein totes Programm kann nicht mehr Bescheid sagen, ein toter Server erst recht nicht. Deshalb läuft es umgekehrt, wie beim Totmann-Knopf in der
Lokomotive: Der Alarm „Kein Lebenszeichen“ liegt schon fertig bei ntfy.sh und soll erst in einer Stunde aufs Handy. Alle fünf Minuten sieht dieses
Programm nach. Lebt der Bot, schiebt es den Alarm weiter nach hinten. Bleibt das aus, egal warum, stellt ntfy ihn von selbst zu.

    python3 waechter.py nachsehen echt      das ruft der Zeitgeber auf (tradebot-echt-waechter.timer)
    python3 waechter.py zustand   echt      eine Zeile für „status“
    python3 waechter.py absagen   echt      nimmt den Alarm zurück, bevor jemand den Wächter abschaltet
Statt „echt“ geht auch „uebung“.

Lebenszeichen heißt: Der Bot hat in den letzten 15 Minuten einen Durchlauf geschafft. Ist er abgestürzt und von selbst neu gestartet, zählt das erst
wieder, wenn er eine halbe Stunde durchhält. Sonst bliebe ein Bot für immer unbemerkt, der alle paar Minuten stirbt.
- Der Alarm kommt an Handelstagen zwischen 8:30 und 17:30 Uhr spätestens 60 Minuten nach dem letzten Lebenszeichen, sonst nach 3 Stunden.
  Zwischen 22 und 7:15 Uhr klingelt nichts, dann kommt er am Morgen.
- Lebt der Bot, meldet aber dauernd einen Fehler, schickt der Wächter selbst eine Meldung: nach 60 Minuten in der Handelszeit, sonst erst am
  nächsten Handelstag um 8:30 Uhr. Warum diese Frist, steht bei „spaetestens“.
- Jede Meldung kommt einmal. Arbeitet der Bot wieder, kommt genau eine Entwarnung.
- Hat ein Mensch den Bot ausgeschaltet, sagt der Wächter den Alarm ab.

Er stört den Bot nie: Er stellt ihm nur eine Frage, schreibt nichts in seinen Ordner und bekommt keinen Schlüssel von Trading 212. In den Meldungen
steht kein Betrag. Die Adresse PUSH_URL ist wie ein Passwort und erscheint nirgends, auch nicht in einem Fehlertext.
"""
from __future__ import annotations

import base64
import dataclasses
import json
import os
import re
import secrets
import subprocess
import sys
import traceback
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import NamedTuple
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")
ABLAGE = Path("/var/lib")                               # hier liegt sein Zettel (siehe Zettel)

STILL = timedelta(minutes=15)                           # älter darf der letzte Durchlauf nicht sein (dieselbe Zahl wie in echt_status.py)
DURCHHALTEN = timedelta(minutes=30)                     # so lange muss er nach einem Absturz laufen. Das ist kürzer als jede Frist: Ein einzelner löst nichts aus
IM_HANDEL = timedelta(minutes=60)                       # so lange nach dem letzten Lebenszeichen kommt der Alarm, an Handelstagen von 8:30 bis 17:30 Uhr
SONST = timedelta(hours=3)                              # und so lange zu jeder anderen Zeit
HANDEL = time(8, 30), time(17, 30)
NACHT = time(22, 0), time(7, 15)
HOECHSTENS = 100                                        # so oft ruft er am Tag höchstens bei ntfy an. Dort sind 250 Meldungen frei, für beide Bots zusammen
WARTEN_S = 10                                           # so lange wartet er auf eine Antwort
WAS_TUN = "Was jetzt zu tun ist, steht in betrieb.md unter „Alarm vom Wächter“."


class Bot(NamedTuple):
    dienst: str
    ordner: Path
    port: int
    wer: str
    von_wem: str


BOTS = {"echt": Bot("tradebot-echt", Path("/opt/tradebot-echt/bot"), 8011, "Der echte Bot", "vom echten Bot"),
        "uebung": Bot("tradebot-uebung", Path("/opt/tradebot/uebungsbot"), 8010, "Der Übungs-Bot", "vom Übungs-Bot")}

VERSATZ = timedelta()                                   # so viel geht seine Uhr vor. Nur für die Proben, sonst immer null
if os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("PROBE_UHR"):
    VERSATZ = timedelta(seconds=float(Path(os.environ["PROBE_UHR"]).read_text()))


# ---------------------------------------------------------------- Die Uhr
def jetzt() -> datetime:
    return datetime.now(timezone.utc) + VERSATZ


def uhr(tag: date, um: time) -> datetime:
    """Eine deutsche Uhrzeit. Gerechnet wird überall in Weltzeit, sonst wäre eine Frist in der Nacht der Zeitumstellung eine Stunde zu lang."""
    return datetime.combine(tag, um, BERLIN).astimezone(timezone.utc)


def wann(t: datetime) -> str:
    lokal = t.astimezone(BERLIN)
    return f"{('Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So')[lokal.weekday()]} {lokal:%d.%m.} um {lokal:%H:%M} Uhr"


def nachts(t: datetime) -> bool:
    um = t.astimezone(BERLIN).time()
    return um >= NACHT[0] or um < NACHT[1]


def spaetestens(ab: datetime, offen, sonst: timedelta | None = None) -> datetime:
    """Wann es eine Meldung geben muss, wenn seit „ab“ etwas nicht stimmt. offen: der Börsenkalender. sonst: die Frist außerhalb der Handelszeit.

    Ohne „sonst“ zählt nur der Handel. Das gilt für einen Bot, der lebt und Fehler meldet: Abends und am Wochenende kann er ohnehin nichts tun, und
    Trading 212 hat dann Wartungen. Wie lange die dauern, steht nirgends, jede feste Stundenzahl wäre geraten. Also erst am nächsten Handelstag
    um 8:30 Uhr, eine Dreiviertelstunde vor der ersten Order. In der Handelszeit sind es 60 Minuten: Kurze Aussetzer gehen vorher von selbst vorbei
    (und der Bot meldet sie selbst), und länger darf eine Position nicht unbeaufsichtigt sein, egal ob er tot ist oder nur nichts zustande bringt."""
    heute = ab.astimezone(BERLIN).date()
    tag = next(t for t in (heute + timedelta(days=i) for i in range(15)) if offen(t) and uhr(t, HANDEL[1]) >= ab)
    ende = max(ab + IM_HANDEL, uhr(tag, HANDEL[0]))
    if sonst:
        ende = min(ende, ab + sonst)
    if not nachts(ende):
        return ende
    lokal = ende.astimezone(BERLIN)
    return uhr(lokal.date() + timedelta(days=lokal.time() >= NACHT[0]), NACHT[1])


# ---------------------------------------------------------------- Der Bot
def befehl(*teile: str) -> str:
    return subprocess.run(teile, capture_output=True, encoding="utf-8", errors="replace", timeout=15).stdout.strip()


def fragen(bot: Bot) -> dict:
    """Was der Bot über sich sagt. Leer = Er antwortet nicht. Gefragt wird nur, wenn auf dem Port wirklich sein Dienst lauscht: Ein fremdes
    Programm bekäme sonst das Passwort des Dashboards und könnte einen gesunden Bot vorspielen."""
    pid = befehl("systemctl", "show", "-p", "MainPID", "--value", bot.dienst)
    if pid in ("", "0") or f"pid={pid}," not in befehl("ss", "-Hltnp", f"sport = :{bot.port}"):
        return {}
    kopf = {}
    if os.environ.get("DASHBOARD_PASSWORD"):            # nur der echte Bot hat eines
        zugang = f"{os.environ.get('DASHBOARD_USERNAME', '')}:{os.environ['DASHBOARD_PASSWORD']}"
        kopf["Authorization"] = "Basic " + base64.b64encode(zugang.encode()).decode()
    try:
        anfrage = urllib.request.Request(f"http://127.0.0.1:{bot.port}/api/status", headers=kopf)
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(anfrage, timeout=WARTEN_S) as antwort:
            stand = json.load(antwort)
        return stand if isinstance(stand, dict) else {}
    except Exception:
        return {}


def lebenszeichen(stand: dict, um: datetime) -> datetime | None:
    """Wann der letzte Durchlauf fertig war. None = kein Lebenszeichen. Dieselbe Regel wie in echt_status.py und uebung_status.py: Was dort „er
    steht“ heißt, ist hier kein Lebenszeichen."""
    if not stand.get("engine_thread_alive") or not stand.get("last_loop_at"):
        return None
    letzter = datetime.fromisoformat(str(stand["last_loop_at"]))
    letzter = min(um, (letzter if letzter.tzinfo else letzter.replace(tzinfo=timezone.utc)) + VERSATZ)
    return letzter if um - letzter <= STILL else None


def neustarts(bot: Bot) -> int | None:
    """Wie oft ihn systemd nach einem Absturz neu gestartet hat. Startet ihn ein Mensch oder der ganze Server, fängt die Zählung bei null an."""
    zahl = befehl("systemctl", "show", "-p", "NRestarts", "--value", bot.dienst)
    return int(zahl) if zahl.isdecimal() else None


def mit_absicht_aus(bot: Bot) -> bool:
    """Hat ein Mensch den Bot ausgeschaltet, auf dem Server („stoppen“) oder mit dem Kill-Switch im Dashboard? Dann ist Stille in Ordnung.
    Im Zweifel nein: lieber ein Alarm zu viel als einer zu wenig."""
    if befehl("systemctl", "is-enabled", bot.dienst) in ("disabled", "masked"):
        return True
    try:
        knopf = json.loads((bot.ordner / "data" / "schalter.json").read_text(encoding="utf-8-sig"))
        return knopf["zuletzt"] == "kill"
    except (OSError, ValueError, KeyError, TypeError):
        return False


def kalender(bot: Bot):
    """Derselbe Kalender, nach dem der Bot handelt. Ist er gerade nicht lesbar, gilt jeder Montag bis Freitag: lieber zu streng."""
    sys.path.insert(0, str(bot.ordner))
    try:
        from app.kalender import xetra_offen
        return xetra_offen
    except Exception:
        return lambda tag: tag.weekday() < 5


# ---------------------------------------------------------------- ntfy
class NtfyFehler(Exception):
    """ntfy hat nicht getan, was es sollte. Der Text nennt nur die Art des Fehlers: In den Texten von Python steht manchmal die geheime Adresse."""


class Abgelehnt(NtfyFehler):
    """Sicher ist: ntfy hat nichts getan und zählt den Anruf nicht mit. Bei jedem anderen NtfyFehler weiß das niemand."""


class KeineUmleitung(urllib.request.HTTPRedirectHandler):
    """Die geheime Adresse geht nur an den Rechner, der in PUSH_URL steht, und an keinen, auf den er verweist."""

    def redirect_request(self, *_):
        return None


NTFY = re.compile(r"(https://[^/?#@\s]+/[-_A-Za-z0-9]{1,64})/?(\?\S*)?", re.IGNORECASE)      # https://ntfy.sh/THEMA, vielleicht mit ?auth=… dahinter


def push_url(bot: Bot) -> str:
    """Dieselbe Adresse, die auch der Bot benutzt (app/notifications.py): beim echten Bot aus der Umgebung, beim Übungs-Bot aus seiner .env.
    Steht sie dort zweimal, gilt die letzte Zeile."""
    if os.environ.get("PUSH_URL"):
        return os.environ["PUSH_URL"].strip()
    try:
        zeilen = re.findall(r"^[ \t]*(?:export[ \t]+)?PUSH_URL[ \t]*=(.*)", (bot.ordner / ".env").read_text(encoding="utf-8-sig"), re.MULTILINE)
    except (OSError, ValueError):
        return ""
    return re.sub(r"\s#.*", "", zeilen[-1]).strip().strip("'\"") if zeilen else ""


def anrufen(methode: str, url: str, text: str = "", kopf: dict | None = None) -> dict:
    """Ein Anruf bei ntfy. Gibt die Antwort zurück oder wirft NtfyFehler."""
    try:
        anfrage = urllib.request.Request(url, text.encode("utf-8") or None, kopf or {}, method=methode)
        with urllib.request.build_opener(KeineUmleitung).open(anfrage, timeout=WARTEN_S) as antwort:
            inhalt = json.loads(antwort.read(100_000))
        return inhalt if isinstance(inhalt, dict) else {}
    except urllib.error.HTTPError as e:
        # Ab 500 klemmt es bei ntfy selbst. Dann kann der alte Alarm schon gelöscht sein und der neue nicht gespeichert (so steht es in seinem Code)
        raise (Abgelehnt if e.code < 500 else NtfyFehler)(f"HTTP {e.code}") from None
    except urllib.error.URLError as e:
        raise Abgelehnt(f"keine Verbindung, {type(e.reason).__name__}") from None
    except Exception as e:                              # Es kam keine oder keine lesbare Antwort. Ob ntfy es getan hat, weiß niemand
        raise NtfyFehler(type(e).__name__) from None


# ---------------------------------------------------------------- Was er sich merkt
def neue_kennung() -> str:
    """Unter ihr liegt der Alarm bei ntfy und lässt sich verschieben und absagen. Hat er geklingelt, bekommt der nächste eine neue: Steht auf einem
    Android-Handy noch eine Meldung mit derselben Kennung, tauscht die App sie nur aus, ohne zu klingeln."""
    return secrets.token_hex(4)


@dataclass
class Zettel:
    """Nur Zeiten, Häkchen und eine Kennung, keine Adresse. Geht er verloren, fängt der Wächter neu an. Der alte Alarm klingelt dann noch einmal zu
    Unrecht, denn seine Kennung kennt niemand mehr."""
    kennung: str = dataclasses.field(default_factory=neue_kennung)
    gestellt: datetime | None = None                    # dann stellt ntfy den Alarm zu, wenn ihn niemand mehr verschiebt
    unklar: bool = True                                 # aber vielleicht liegt dort auch keiner oder ein anderer, denn ntfy hat nicht klar geantwortet
    tot_gemeldet: bool = False                          # der Alarm ist zugestellt, und seitdem gab es kein Lebenszeichen
    fehler_seit: datetime | None = None                 # der Bot lebt, meldet aber seitdem einen Fehler …
    fehler_gemeldet: bool = False                       # … und das steht schon auf dem Handy
    entwarnen: bool = False                             # es gab eine Meldung, die Entwarnung fehlt noch
    neustarts: int | None = None                        # so oft war er beim letzten Nachsehen schon abgestürzt …
    absturz: datetime | None = None                     # … und da fiel der letzte Absturz auf
    nachgesehen: datetime | None = None
    lage: str = ""                                      # in Worten, für „status“
    tag: str = ""                                       # an diesem Tag …
    anrufe: int = 0                                     # … hat er so oft bei ntfy angerufen
    pause_bis: datetime | None = None                   # vorher ruft er dort nicht mehr an …
    grund: str = ""                                     # … und zwar deshalb


def zetteldatei(name: str) -> Path:
    return ABLAGE / f"{BOTS[name].dienst}-waechter" / "zettel.json"


def lesen(name: str) -> Zettel:
    try:
        roh, felder = json.loads(zetteldatei(name).read_text(encoding="utf-8")), dataclasses.fields(Zettel)
        werte = {f.name: datetime.fromisoformat(roh[f.name]).astimezone(timezone.utc) if roh[f.name] and "datetime" in f.type else roh[f.name]
                 for f in felder if f.name in roh}
        # Fehlt etwas, hat ihn eine andere Fassung geschrieben. Dann gilt, was da ist, aber ob der Alarm wirklich so liegt, ist nicht sicher
        werte["unklar"] = werte.get("unklar", True) or len(werte) < len(felder)
        return Zettel(**werte)
    except (OSError, ValueError, TypeError):            # er fehlt oder ist kaputt
        return Zettel()


def schreiben(name: str, zettel: Zettel) -> None:
    """Erst daneben schreiben, dann in einem Zug austauschen: So liest niemand einen halben Zettel, auch nicht nach einem Stromausfall."""
    ziel = zetteldatei(name)
    with open(ziel.with_suffix(".neu"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(dataclasses.asdict(zettel), f, ensure_ascii=False, indent=1, default=datetime.isoformat)
        f.flush()
        os.fsync(f.fileno())
    os.replace(ziel.with_suffix(".neu"), ziel)


# ---------------------------------------------------------------- Einmal nachsehen
class Wache:
    def __init__(self, name: str):
        self.name, self.bot, self.um, self.zettel, self.url = name, BOTS[name], jetzt(), lesen(name), push_url(BOTS[name])

    def ntfy(self, methode: str, erwartet: str, text: str = "", kennung: str = "", kopf: dict | None = None) -> dict:
        """Ruft ntfy an, zählt mit und prüft, ob die Antwort passt. Mit kennung geht es um den geplanten Alarm."""
        z, heute = self.zettel, f"{self.um:%Y-%m-%d}"   # in Weltzeit, so zählt auch ntfy
        if z.tag != heute:
            z.tag, z.anrufe = heute, 0
        if z.pause_bis and self.um < z.pause_bis:
            raise Abgelehnt(z.grund)
        if z.anrufe >= HOECHSTENS:
            raise Abgelehnt(f"schon {HOECHSTENS} Anrufe heute")
        # Erst notieren, dann anrufen. Ist die Platte voll, geht also nichts raus, und der Alarm kommt. Andersherum vergäße er, wie oft er schon
        # angerufen hat, und verbrauchte die Meldungen, die auch der Bot braucht
        vorher, z.unklar = z.unklar, z.unklar or kennung != ""
        z.anrufe += 1
        schreiben(self.name, z)
        basis, rest = NTFY.fullmatch(self.url).groups()
        try:
            antwort = anrufen(methode, f"{basis}{kennung and '/'}{kennung}{rest or ''}", text, kopf)
            if antwort.get("event") != erwartet or not isinstance(antwort.get("time"), (int, float)):
                raise NtfyFehler("unverständliche Antwort")
        except Abgelehnt:
            z.anrufe, z.unklar = z.anrufe - 1, vorher
            raise
        except NtfyFehler as e:
            # Vielleicht hat ntfy es getan, vielleicht nicht. Also noch einmal, aber erst in einer Viertelstunde: So reichen die 100 Anrufe für den
            # ganzen Tag, und fehlt nur die Antwort, klingelt es höchstens zwei- oder dreimal statt dauernd
            z.pause_bis, z.grund = self.um + timedelta(minutes=15), str(e)
            raise
        return antwort

    def kennung(self) -> str:
        """Jeder Bot hat seine eigene, sonst verschöbe der lebende Übungs-Bot auch den Alarm für den toten echten."""
        return f"waechter-{self.name}-{self.zettel.kennung}"

    def keiner_mehr(self) -> None:
        """Bei ntfy liegt jetzt sicher kein Alarm mehr: Er hat geklingelt oder ist abgesagt."""
        self.zettel.gestellt, self.zettel.unklar, self.zettel.kennung = None, False, neue_kennung()

    def stellen(self, leben: datetime | None) -> None:
        """Stellt den Alarm so spät, wie er nach diesem Lebenszeichen kommen darf, oder verschiebt ihn dorthin. Ohne Lebenszeichen läuft die Frist ab
        dem ersten Versuch: Ginge jedes Mal nur die Antwort verloren, schöbe er den Alarm sonst immer weiter, und er käme nie."""
        z = self.zettel
        neu = (not leben and z.gestellt) or spaetestens(leben or self.um, kalender(self.bot), SONST)
        # Jeder Anruf zählt bei ntfy. Verschoben wird deshalb erst, wenn ein Fünftel der Frist um ist: im Handel alle 15 Minuten, sonst alle 40
        if z.gestellt and not z.unklar and -timedelta(minutes=5) < neu - z.gestellt < (neu - self.um) / 5:
            return
        rest = max(10, int((neu - self.um).total_seconds()))      # unter 10 Sekunden plant ntfy nichts
        gesehen = f"{wann(leben)} lief er noch. " if leben else ""
        try:
            antwort = self.ntfy("POST", "message", f"Kein Lebenszeichen {self.bot.von_wem}. {gesehen}{WAS_TUN}", self.kennung(),
                                {"In": f"{rest}s", "Priority": "high"})
        except Abgelehnt:
            raise
        except NtfyFehler:                              # vielleicht liegt er jetzt dort
            z.gestellt = z.gestellt or neu
            raise
        z.gestellt, z.unklar = neu, False
        if antwort["time"] < self.um.timestamp() + rest / 2:      # er ging gleich aufs Handy. Ohne Pause käme jetzt alle fünf Minuten ein falscher Alarm
            self.keiner_mehr()
            z.tot_gemeldet, z.entwarnen = not leben, True
            z.pause_bis, z.grund = uhr(self.um.astimezone(BERLIN).date() + timedelta(days=1), time(12)), "es stellt alles gleich zu, statt es zu planen"
            raise NtfyFehler(z.grund)

    def absagen(self) -> None:
        if self.zettel.gestellt or self.zettel.unklar:
            self.ntfy("DELETE", "message_delete", kennung=self.kennung())
            self.keiner_mehr()

    def aufhoeren(self) -> str:
        """Gleich schaltet jemand den Wächter ab. Einen nächsten Versuch gibt es also nicht, deshalb auch mitten in einer Pause."""
        self.zettel.pause_bis = None
        self.absagen()
        return "Kein Alarm gestellt, der Wächter ist abgeschaltet"

    def haelt_durch(self) -> bool:
        """Ist er in der letzten halben Stunde nicht abgestürzt? Wer ihn von Hand neu startet, setzt die Zählung zurück, und dann zählt er gleich wieder."""
        z, zahl = self.zettel, neustarts(self.bot)
        if zahl is not None:
            if z.neustarts is not None and zahl != z.neustarts:
                z.absturz = self.um if zahl > z.neustarts else None
            z.neustarts = zahl
        return not z.absturz or self.um - z.absturz >= DURCHHALTEN

    def nachsehen(self) -> str:
        """Sieht nach, tut das Nötige und sagt in Worten, was jetzt gilt."""
        z, stand, haelt_durch = self.zettel, fragen(self.bot), self.haelt_durch()
        leben = lebenszeichen(stand, self.um)
        if z.gestellt and z.gestellt <= self.um:        # niemand hat ihn rechtzeitig verschoben, also hat ntfy ihn zugestellt
            z.gestellt, z.tot_gemeldet, z.entwarnen = None, True, True
            if not z.unklar:
                self.keiner_mehr()
        return self.er_lebt(leben, bool(stand.get("last_error"))) if leben and haelt_durch else self.er_schweigt(bool(leben))

    def er_schweigt(self, abgestuerzt: bool) -> str:
        """abgestuerzt: Gerade läuft er wieder, aber noch keine halbe Stunde."""
        z = self.zettel
        if mit_absicht_aus(self.bot):
            z.fehler_seit, z.fehler_gemeldet = None, False
            self.absagen()
            z.tot_gemeldet = False
            return "Kein Alarm gestellt, denn der Bot ist mit Absicht aus"
        # Solange der Bot laufen soll, liegt ein Alarm bereit, oder er hat schon geklingelt. Ist eins davon unklar: lieber noch ein Alarm als keiner
        if z.unklar or not (z.gestellt or z.tot_gemeldet):
            self.stellen(None)
        if abgestuerzt:
            return (f"Der Bot ist {wann(z.absturz)} abgestürzt und neu gestartet. Hält er jetzt {DURCHHALTEN.seconds // 60} Minuten durch, ist es gut. Der Alarm "
                    + (f"steht auf {wann(z.gestellt)}" if z.gestellt else "ging schon aufs Handy"))
        return "KEIN LEBENSZEICHEN vom Bot. Der Alarm " + (f"kommt {wann(z.gestellt)} aufs Handy" if z.gestellt else "ging schon aufs Handy")

    def er_lebt(self, leben: datetime, fehler: bool) -> str:
        z = self.zettel
        z.fehler_seit, z.fehler_gemeldet = (z.fehler_seit or self.um, z.fehler_gemeldet) if fehler else (None, False)
        if z.tot_gemeldet:
            self.absagen()                              # falls unter der Kennung, die schon geklingelt hat, vielleicht noch einer liegt
            z.tot_gemeldet = False
        self.stellen(leben)                             # auch mit Fehler: Stirbt er mittendrin, soll der Alarm kommen
        text = f"Der Alarm steht auf {wann(z.gestellt)} und rückt weiter, solange der Bot arbeitet"
        if fehler:
            if not z.fehler_gemeldet and not nachts(self.um) and self.um >= spaetestens(z.fehler_seit, kalender(self.bot)):
                self.ntfy("POST", "message", f"{self.bot.wer} lebt, meldet aber seit {wann(z.fehler_seit)} einen Fehler. Vielleicht handelt er gerade "
                          f"nicht. {WAS_TUN}", kopf={"Priority": "high"})
                z.fehler_gemeldet = z.entwarnen = True
            return f"{text}. Er meldet aber seit {wann(z.fehler_seit)} einen Fehler" + (". Das ging schon aufs Handy" if z.fehler_gemeldet else "")
        if z.entwarnen and not nachts(self.um):
            self.ntfy("POST", "message", f"Entwarnung: {self.bot.wer} arbeitet wieder.")
            z.entwarnen = False
        return text + (". Die Entwarnung kommt am Morgen" if z.entwarnen else "")

    def machen(self, was) -> int:
        """Ruft was() auf und merkt sich, was es sagt. Rückgabewert 1 = ntfy hat nicht mitgemacht. Dann versucht es der nächste Lauf wieder."""
        z, vorher, ergebnis = self.zettel, self.zettel.lage, 0
        if not NTFY.fullmatch(self.url):
            z.lage = ("KEIN ALARM GESTELLT, denn PUSH_URL " + ("ist keine Adresse bei ntfy (https://ntfy.sh/THEMA)" if self.url else "fehlt")
                      + ". Stirbt der Server, merkt es niemand")
        else:
            try:
                z.lage = was()
            except NtfyFehler as e:
                z.lage, ergebnis = (f"Der Alarm steht auf {wann(z.gestellt)}, aber ntfy macht gerade nicht mit ({e}). Bleibt das so, kommt er zu Unrecht"
                                    if z.gestellt and not z.unklar else f"KEIN VERLASS AUF DEN ALARM, denn ntfy macht gerade nicht mit ({e})"), 1
        z.nachgesehen = self.um
        schreiben(self.name, z)
        if z.lage != vorher:                            # ins Protokoll kommt nur, was neu ist
            print(z.lage, flush=True)
        return ergebnis


def zustand(name: str) -> str:
    z, um = lesen(name), jetzt()
    if not z.nachgesehen:
        return "Wächter: KEIN ALARM GESTELLT, er hat noch nie nachgesehen"
    if um - z.nachgesehen > STILL:
        return f"Wächter: STEHT. Er hat zuletzt {wann(z.nachgesehen)} nachgesehen, seitdem passt niemand auf"
    return f"Wächter: {z.lage}"


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("nachsehen", "zustand", "absagen") or argv[1] not in BOTS:
        print(__doc__)
        return 2
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        print("Nicht als root: Der Kalender kommt aus dem Ordner des Bots, und root führt nie Code von dort aus")
        return 2
    try:
        if argv[0] == "zustand":
            print(zustand(argv[1]))
            return 0
        wache = Wache(argv[1])
        return wache.machen(wache.nachsehen if argv[0] == "nachsehen" else wache.aufhoeren)
    except Exception as e:                              # Ein Fehlertext könnte die geheime Adresse enthalten, deshalb nur Art und Zeile
        zeile = [stelle.lineno for stelle in traceback.extract_tb(e.__traceback__) if stelle.filename == __file__][-1]
        print(f"Der Wächter ist gescheitert: {type(e).__name__} in Zeile {zeile}", flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
