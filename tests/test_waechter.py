"""Der Wächter auf dem Server (server/waechter.py). Kein Netz, kein Konto, kein systemd: ntfy ist der Nachbau aus server/probe_ntfy.py, und die Uhr
stellt nur der Test. Auf nachgebauten Servern spielen ihn server/probe_echt.sh und server/probe.sh durch.
Start:  python tests/test_waechter.py"""
import contextlib
import copy
import http.server
import io
import json
import os
import pathlib
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

WURZEL = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WURZEL), str(WURZEL / "server")]
import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import dotenv
import echt_status
import probe_ntfy
import pruefe_echt
import uebung_status
import waechter as w
from app.kalender import xetra_offen

ECHT = dict(vars(w))
ECHTER_OEFFNER, ECHTES_FSYNC = urllib.request.build_opener, os.fsync
THEMA = "geheim-4711"
ADRESSE = f"https://ntfy.invalid/{THEMA}?auth=geheim-4712"
BERLIN = w.BERLIN
MIN = timedelta(minutes=1)


def um(text: str) -> datetime:
    """Eine deutsche Uhrzeit in Weltzeit, so wie der Wächter rechnet"""
    return datetime.fromisoformat(text).replace(tzinfo=BERLIN).astimezone(timezone.utc)


def lokal(t: datetime) -> str:
    return f"{t.astimezone(BERLIN):%Y-%m-%d %H:%M}"


class Welt:
    """Ein Server mit beiden Bots und einem Zeitgeber, dazu ein Handy. Ersetzt ist nur, was nach draußen geht: Uhr, systemctl, ss und Netz.

    Ohne „platte“ behält er auch den Zettel und die Adresse im Speicher: Auf Windows dauert jede Datei fast eine Millisekunde, und hier vergehen
    Monate. Dass der Zettel die Platte heil übersteht, prüfen test_12 und test_13."""

    def __init__(self, start: str, wacht=("echt",), platte: bool = False):
        self.jetzt, self.wacht, self.netz, self.server_an, self.platte, self.zettel = um(start), wacht, True, True, platte, {}
        self.ordner = pathlib.Path(tempfile.mkdtemp())
        self.ntfy = probe_ntfy.Ntfy(lambda: self.jetzt.timestamp())
        self.bots, self.ausgabe = {}, ""
        for nr, (name, bot) in enumerate(ECHT["BOTS"].items()):
            bot = bot._replace(ordner=self.ordner / name)
            (bot.ordner / "data").mkdir(parents=True)
            (self.ordner / f"{bot.dienst}-waechter").mkdir()
            self.bots[name] = SimpleNamespace(bot=bot, lebt=True, antwortet=True, an="enabled", fehler=None, letzter=self.jetzt, pid=str(1000 + nr), neustarts=0)
            (bot.ordner / ".env").write_text(f"PUSH_URL={ADRESSE}\n", encoding="utf-8")

    def __enter__(self):
        w.BOTS, w.ABLAGE = {name: b.bot for name, b in self.bots.items()}, self.ordner
        w.jetzt, w.befehl = lambda: self.jetzt, self.befehl
        if not self.platte:
            w.lesen = lambda name: copy.copy(self.zettel.get(name)) or w.Zettel()
            w.schreiben = lambda name, zettel: self.zettel.update({name: copy.copy(zettel)})
            w.push_url = lambda bot: ADRESSE
        urllib.request.build_opener, os.fsync = lambda *teile: SimpleNamespace(open=self.oeffnen), lambda nr: None
        return self

    def __exit__(self, *_):
        for name, wert in ECHT.items():
            setattr(w, name, wert)
        urllib.request.build_opener, os.fsync = ECHTER_OEFFNER, ECHTES_FSYNC
        shutil.rmtree(self.ordner, ignore_errors=True)

    # -------------------------------------------- was der Wächter zu sehen bekommt
    def befehl(self, *teile: str) -> str:
        b = next(b for b in self.bots.values() if b.bot.dienst in teile or f"sport = :{b.bot.port}" in teile)
        if teile[:2] == ("systemctl", "is-enabled"):
            return b.an
        if teile[:2] == ("systemctl", "show"):
            return str(b.neustarts) if "NRestarts" in teile else b.pid if b.antwortet else "0"
        return f'LISTEN 0 128 127.0.0.1:{b.bot.port} 0.0.0.0:* users:(("python",pid={b.pid},fd=7))' if b.antwortet else ""

    def oeffnen(self, anfrage, timeout):
        ziel = anfrage.full_url
        for b in self.bots.values():
            if ziel == f"http://127.0.0.1:{b.bot.port}/api/status":
                return io.BytesIO(json.dumps({"engine_thread_alive": b.lebt is not False, "last_error": b.fehler,
                                              "last_loop_at": b.letzter and b.letzter.isoformat()}).encode())
        assert ziel.startswith("https://ntfy.invalid/") and ziel.endswith("?auth=geheim-4712"), "das ging an die falsche Adresse"
        if not self.netz:
            raise urllib.error.URLError(OSError(f"Name or service not known: {ziel}"))
        code, inhalt = self.ntfy.beantworten(anfrage.get_method(), ziel.removeprefix("https://ntfy.invalid"), dict(anfrage.headers), (anfrage.data or b"").decode("utf-8"))
        if not code:
            raise TimeoutError(f"The read operation timed out: {ziel}")
        if code != 200:
            raise urllib.error.HTTPError(ziel, code, f"Fehler bei {ziel}", {}, None)
        return io.BytesIO((inhalt if isinstance(inhalt, str) else json.dumps(inhalt)).encode())

    # -------------------------------------------- was geschieht
    def rufen(self, name: str, was: str = "nachsehen") -> None:
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
            self.code = w.main([was, name])
        if aus.getvalue():
            zettel = w.zetteldatei(name).read_text(encoding="utf-8") if w.zetteldatei(name).exists() else self.zettel
            assert not re.search("geheim|ntfy.invalid", f"{aus.getvalue()} {zettel}"), "die Adresse ist wie ein Passwort: " + aus.getvalue()
            self.ausgabe += aus.getvalue()

    def lauf(self, name: str = "echt", was: str = "nachsehen") -> str:
        """Einmal den Wächter rufen. Gibt danach die Zeile für „status“ zurück."""
        self.rufen(name, was)
        return w.zustand(name)

    def vor(self, minuten: int, jede_minute=lambda: None) -> None:
        """So viel Zeit vergeht. Die Bots arbeiten jede Minute einen Durchlauf ab, und alle fünf Minuten kommt der Zeitgeber."""
        for _ in range(minuten):
            self.jetzt += MIN
            self.ntfy.zustellen()
            for b in self.bots.values():
                if b.lebt is True and b.antwortet and self.server_an:
                    b.letzter = self.jetzt
            for nr, name in enumerate(self.bots):
                if self.server_an and name in self.wacht and self.jetzt.minute % 5 == 2 * nr:
                    self.rufen(name)
            jede_minute()

    def bis(self, text: str, jede_minute=lambda: None) -> None:
        self.vor(round((um(text) - self.jetzt) / MIN), jede_minute)

    def absturz(self, name: str = "echt", weg: int = 1, jede_minute=lambda: None) -> None:
        """Der Bot stirbt, und nach so vielen Minuten startet ihn systemd neu"""
        b = self.bots[name]
        b.antwortet = False
        self.vor(weg, jede_minute)
        b.antwortet, b.neustarts = True, b.neustarts + 1

    def handy(self) -> list[tuple[str, str]]:
        """Was auf dem Handy ankam: (deutsche Zeit, Art der Meldung). Klein geschrieben: ohne zu klingeln"""
        return [(lokal(datetime.fromtimestamp(m["time"], timezone.utc)), probe_ntfy.kurz(m)) for m in self.ntfy.handy]

    def arten(self) -> list[str]:
        return [art for _, art in self.handy()]

    def alarm(self, name: str = "echt") -> datetime | None:
        """Wann der Alarm käme, der gerade bei ntfy liegt"""
        zeiten = [m["time"] for (_, kennung), m in self.ntfy.geplant.items() if kennung.startswith(f"waechter-{name}-")]
        assert len(zeiten) <= 1, "nie zwei Alarme nebeneinander"
        return datetime.fromtimestamp(zeiten[0], timezone.utc) if zeiten else None

    def knopf(self, name: str, was: str) -> None:
        (self.bots[name].bot.ordner / "data" / "schalter.json").write_text(json.dumps({"zuletzt": was, "zeit": "egal"}), encoding="utf-8")


def zwischen(t: str, von: str, bis: str) -> bool:
    return von <= t <= bis


def handelszeit(t: datetime) -> bool:
    l = t.astimezone(BERLIN)
    return xetra_offen(l.date()) and (8, 30) <= (l.hour, l.minute) <= (17, 30)


# ---------------------------------------------------------------- Wann?
def test_1_fristen():
    for ab, tot, fehler in (
            ("2027-01-04 10:00", "2027-01-04 11:00", "2027-01-04 11:00"),        # Montag im Handel: nach einer Stunde
            ("2027-01-04 08:30", "2027-01-04 09:30", "2027-01-04 09:30"),
            ("2027-01-04 17:30", "2027-01-04 18:30", "2027-01-04 18:30"),        # die letzte Minute der Handelszeit zählt noch dazu
            ("2027-01-04 17:31", "2027-01-04 20:31", "2027-01-05 08:30"),        # abends: nach drei Stunden
            ("2027-01-04 19:00", "2027-01-05 07:15", "2027-01-05 08:30"),        # 22 Uhr ist schon Nacht
            ("2027-01-04 18:59", "2027-01-04 21:59", "2027-01-05 08:30"),
            ("2027-01-05 02:00", "2027-01-05 07:15", "2027-01-05 08:30"),        # früh vor dem Handel: spätestens, wenn er beginnt
            ("2027-01-05 04:15", "2027-01-05 07:15", "2027-01-05 08:30"),
            ("2027-01-05 05:00", "2027-01-05 08:00", "2027-01-05 08:30"),
            ("2027-01-05 06:00", "2027-01-05 08:30", "2027-01-05 08:30"),
            ("2027-01-05 07:45", "2027-01-05 08:45", "2027-01-05 08:45"),
            ("2027-01-08 23:30", "2027-01-09 07:15", "2027-01-11 08:30"),        # Freitagnacht: Samstag früh. Ein Fehler hat Zeit bis Montag
            ("2027-01-09 12:00", "2027-01-09 15:00", "2027-01-11 08:30"),
            ("2027-01-10 20:00", "2027-01-11 07:15", "2027-01-11 08:30"),
            ("2027-03-26 10:00", "2027-03-26 13:00", "2027-03-30 08:30"),        # Karfreitag: kein Handel. Ostermontag auch nicht, und dazwischen wird die Uhr vorgestellt
            ("2027-03-27 23:00", "2027-03-28 07:15", "2027-03-30 08:30"),        # in dieser Nacht
            ("2027-10-30 23:00", "2027-10-31 07:15", "2027-11-01 08:30"),        # und hier zurückgestellt
            ("2027-12-31 11:00", "2027-12-31 14:00", "2028-01-03 08:30")):       # Silvester und Neujahr
        assert lokal(w.spaetestens(um(ab), xetra_offen, w.SONST)) == tot, (ab, lokal(w.spaetestens(um(ab), xetra_offen, w.SONST)))
        assert lokal(w.spaetestens(um(ab), xetra_offen)) == fehler, (ab, lokal(w.spaetestens(um(ab), xetra_offen)))
    assert w.wann(um("2027-03-28 03:30")) == "So 28.03. um 03:30 Uhr" and w.wann(um("2027-01-04 08:05")) == "Mo 04.01. um 08:05 Uhr"
    print("OK 1: Die Fristen stimmen im Handel, abends, nachts, am Wochenende, an Feiertagen und bei der Zeitumstellung")


def test_2_fristen_zwei_jahre_lang():
    """Dieselben Regeln, anders ausgerechnet, für jeden Zeitpunkt von 2027 und 2028 im Abstand von 7 Minuten."""
    ab, letztes = um("2027-01-01 00:00"), um("2027-01-01 00:00")
    while ab < um("2028-12-31 23:00"):
        ende, fehler = w.spaetestens(ab, xetra_offen, w.SONST), w.spaetestens(ab, xetra_offen)
        # Später darf der Alarm nie kommen: eine Stunde nach „ab“, wenn „ab“ oder diese Stunde in der Handelszeit liegt, sonst zum nächsten Handelsbeginn
        grenze = ab + 60 * MIN
        if not (handelszeit(ab) or handelszeit(grenze)):
            tag = grenze.astimezone(BERLIN).date()
            grenze = next(t for t in (um(f"{tag + timedelta(days=i)} 08:30") for i in range(9)) if t > grenze and xetra_offen(t.astimezone(BERLIN).date()))
        stunde = (ende.astimezone(BERLIN).hour, ende.astimezone(BERLIN).minute)
        assert (7, 15) <= stunde < (22, 0), ("klingelt nachts", lokal(ab), lokal(ende))
        assert min(grenze, ab + 180 * MIN) <= ende <= grenze, ("zu früh oder zu spät", lokal(ab), lokal(ende), lokal(grenze))
        assert ende >= letztes, ("ein späteres Lebenszeichen darf den Alarm nie vorziehen", lokal(ab))
        assert ab + 60 * MIN <= fehler <= max(grenze, ab + 60 * MIN) and xetra_offen(fehler.astimezone(BERLIN).date()), ("Fehler", lokal(ab), lokal(fehler))
        assert ende - ab < timedelta(hours=14), "so weit voraus plant ntfy noch (erlaubt sind drei Tage)"
        ab, letztes = ab + 7 * MIN, ende
    print("OK 2: Zwei Jahre lang kommt der Alarm nie nachts, nie zu spät und nie zu früh")


# ---------------------------------------------------------------- Lebt er?
def test_3_dieselbe_regel_wie_im_status():
    """Sagt „status“, dass er steht, darf der Wächter nicht „lebt“ sagen, und umgekehrt."""
    assert w.STILL == timedelta(minutes=echt_status.STILL_MIN) == timedelta(minutes=uebung_status.STILL_MIN)
    jetzt = datetime.now(timezone.utc)
    for alter_s in (None, -50, 0, 60, 14 * 60, 15 * 60 - 20, 15 * 60 + 20, 3600, 86400):
        for alive in (True, False, None):
            for fehler in (None, "", "API-Fehler"):
                for zone in (True, False):
                    zeit = None if alter_s is None else jetzt - timedelta(seconds=alter_s)
                    stand = {"engine_thread_alive": alive, "last_error": fehler, "last_loop_at": zeit and (zeit if zone else zeit.replace(tzinfo=None)).isoformat()}
                    assert (w.lebenszeichen(stand, jetzt) is None) == (echt_status.befund(stand)[0] == 1), stand
    assert w.lebenszeichen({}, jetzt) is None
    assert w.lebenszeichen({"engine_thread_alive": True, "last_loop_at": (jetzt + 60 * MIN).isoformat()}, jetzt) == jetzt, "aus der Zukunft kommt kein Lebenszeichen"
    print("OK 3: Der Wächter und der Status sind sich immer einig, ob der Bot arbeitet")


def test_4_nur_der_bot_wird_gefragt():
    """Auf seinem Port könnte ein fremdes Programm lauschen. Es bekäme das Passwort und könnte einen gesunden Bot vorspielen."""
    gesehen = []

    class Programm(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            gesehen.append((self.path, self.headers.get("Authorization")))
            self.send_response(self.server.code)
            self.end_headers()
            self.wfile.write(self.server.inhalt)

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Programm)
    server.code, server.inhalt = 200, b'{"status": "RUNNING"}'
    threading.Thread(target=server.serve_forever, daemon=True).start()
    bot = ECHT["BOTS"]["echt"]._replace(port=server.server_address[1])
    lauscht = f'LISTEN 0 128 127.0.0.1:{bot.port} 0.0.0.0:* users:(("python",pid=%s,fd=7),("python",pid=99,fd=8))'
    try:
        os.environ.update(DASHBOARD_USERNAME="echtbot", DASHBOARD_PASSWORD="geheim-ä", HTTP_PROXY="http://127.0.0.1:9", http_proxy="http://127.0.0.1:9")
        for pid, ss in (("0", lauscht % 0), ("", ""), ("77", ""), ("77", lauscht % 78), ("77", lauscht % 777), ("7", lauscht % 77)):
            w.befehl = lambda *teile: pid if teile[0] == "systemctl" else ss
            assert w.fragen(bot) == {} and not gesehen, (pid, ss)
        w.befehl = lambda *teile: "77" if teile == ("systemctl", "show", "-p", "MainPID", "--value", "tradebot-echt") else lauscht % 77
        assert w.fragen(bot) == {"status": "RUNNING"}
        assert gesehen == [("/api/status", "Basic ZWNodGJvdDpnZWhlaW0tw6Q=")], gesehen
        for server.code, server.inhalt in ((401, b"{}"), (500, b""), (200, b"<html>"), (200, b"[1]"), (200, b"")):
            assert w.fragen(bot) == {}, server.inhalt
        del os.environ["DASHBOARD_PASSWORD"]                                         # der Übungs-Bot hat keines
        w.fragen(bot)
        assert gesehen[-1] == ("/api/status", None)
    finally:
        for name in ("DASHBOARD_USERNAME", "DASHBOARD_PASSWORD", "HTTP_PROXY", "http_proxy"):
            os.environ.pop(name, None)
        w.befehl = ECHT["befehl"]
        server.shutdown()
        server.server_close()
    print("OK 4: Gefragt wird nur der Dienst des Bots, und nur er bekommt das Passwort")


# ---------------------------------------------------------------- Der Normalfall und die Zahl der Meldungen
def test_5_ruhe_und_rechnung():
    """Zwei Wochen mit Ostern und der Zeitumstellung, beide Bots gesund: Nichts klingelt, und für die Bots selbst bleiben genug Meldungen übrig."""
    with Welt("2027-03-22 00:00", wacht=("echt", "uebung")) as welt:
        knapp = []

        def pruefen():
            for name in welt.bots:
                if welt.alarm(name):
                    knapp.append(welt.alarm(name) - welt.jetzt)
                    assert welt.alarm(name) <= w.spaetestens(welt.bots[name].letzter, xetra_offen, w.SONST) + MIN, "der Alarm käme zu spät"
        welt.bis("2027-04-05 00:00", pruefen)
        assert welt.handy() == [] and welt.code == 0 and welt.alarm("echt") and welt.alarm("uebung") and len(welt.ntfy.geplant) == 2
        assert min(knapp) >= 40 * MIN, "bis zum Alarm muss Zeit für einen Neustart oder ein Update bleiben"
        am_tag = {date(1970, 1, 1) + timedelta(days=tag): n for tag, n in welt.ntfy.am_tag.items()}
        handel, frei = (max(n for tag, n in am_tag.items() if xetra_offen(tag) is offen) for offen in (True, False))
        assert len(am_tag) == 15 and handel <= 100 and frei <= 50, am_tag      # steht so auch in betrieb.md
    print(f"OK 5: Zwei Wochen lang klingelt nichts. Beide zusammen brauchen an Handelstagen höchstens {handel} der 250 Meldungen, sonst {frei}")


# ---------------------------------------------------------------- Der Alarm
def test_6_der_bot_ist_tot():
    # $2 = was geschieht, danach: Zeit, wann der Alarm frühestens und spätestens kommt
    def haengt(welt):
        welt.bots["echt"].lebt = None                       # antwortet noch, schafft aber keinen Durchlauf mehr

    def thread_tot(welt):
        welt.bots["echt"].lebt = False

    def dienst_tot(welt):
        welt.bots["echt"].antwortet = False

    def server_tot(welt):
        welt.server_an = False

    for passiert in (haengt, thread_tot, dienst_tot, server_tot):
        for start, von, bis in (("2027-01-04 10:03", "2027-01-04 10:43", "2027-01-04 11:03"),
                                ("2027-01-04 17:58", "2027-01-04 20:10", "2027-01-04 20:58"),
                                ("2027-01-08 23:00", "2027-01-09 07:15", "2027-01-09 07:15"),
                                ("2027-03-26 10:03", "2027-03-26 12:20", "2027-03-26 13:03"),        # Karfreitag
                                ("2027-03-27 21:00", "2027-03-28 07:15", "2027-03-28 07:15"),        # die Uhr wird vorgestellt
                                ("2027-10-30 21:00", "2027-10-31 07:15", "2027-10-31 07:15")):       # und zurück
            with Welt(start) as welt:
                welt.jetzt -= 300 * MIN
                welt.vor(300)
                passiert(welt)
                welt.vor(14 * 60)
                assert len(welt.handy()) == 1 and welt.arten() == ["ALARM"] and zwischen(welt.handy()[0][0], von, bis), (passiert.__name__, start, welt.handy())
                m = welt.ntfy.handy[0]
                zuletzt = re.search(r"Kein Lebenszeichen vom echten Bot\. (.*) lief er noch\. Was jetzt zu tun ist, steht in betrieb\.md", m["message"])[1]
                assert welt.bots["echt"].letzter - 45 * MIN <= um(f"{von[:4]}-{zuletzt[6:8]}-{zuletzt[3:5]} {zuletzt[13:18]}") <= welt.bots["echt"].letzter or "07:15" in von, zuletzt
                assert m["priority"] == "high"
                welt.vor(40 * 60)
                assert welt.arten() == ["ALARM"], "es bleibt bei einem"

                welt.server_an = welt.bots["echt"].antwortet = welt.bots["echt"].lebt = True
                welt.vor(12 * 60)                           # so kommt auch ein Morgen vor
                assert welt.arten() == ["ALARM", "ENTWARNUNG"] and welt.ntfy.handy[1]["message"] == "Entwarnung: Der echte Bot arbeitet wieder.", welt.handy()
                welt.vor(48 * 60)
                assert len(welt.handy()) == 2 and welt.alarm(), "danach passt er wieder auf"
                passiert(welt)
                welt.vor(24 * 60)
                assert welt.arten() == ["ALARM", "ENTWARNUNG", "ALARM"], "und meldet auch das nächste Mal"

    with Welt("2027-01-04 10:00") as welt:                  # Der Wächter selbst fällt aus, der Bot lebt: lieber ein Alarm zu viel
        welt.vor(60)
        welt.wacht = ()
        welt.vor(60)
        assert welt.arten() == ["ALARM"]
    print("OK 6: Bot hängt, Handel tot, Dienst tot, Server tot: genau ein Alarm zur richtigen Zeit, danach genau eine Entwarnung")


def test_7_wieder_da():
    """Kurze Ausfälle merkt niemand, und die Entwarnung weckt niemanden."""
    with Welt("2027-01-04 09:00") as welt:
        welt.vor(60)
        for dauer in (5, 12, 30, 38):                       # Neustart des Servers, Update, zwei Updates hintereinander
            welt.server_an = False
            welt.vor(dauer)
            welt.server_an = True
            welt.vor(60)
        assert welt.handy() == []
    with Welt("2027-01-04 15:00") as welt:                  # tot am Nachmittag, abends repariert, und gleich noch einmal
        welt.vor(20)
        welt.bots["echt"].antwortet = False
        welt.bis("2027-01-04 23:00")
        welt.bots["echt"].antwortet = True
        welt.bis("2027-01-05 07:00")
        assert welt.arten() == ["ALARM"] and w.zustand("echt").endswith("Die Entwarnung kommt am Morgen"), w.zustand("echt")
        welt.bis("2027-01-05 07:30")
        assert welt.arten() == ["ALARM", "ENTWARNUNG"] and welt.handy()[1][0] == "2027-01-05 07:15"
    print("OK 7: Ein Neustart und ein Update lösen nichts aus, und die Entwarnung wartet bis zum Morgen")


def test_8_dauernd_ein_fehler():
    for start, soll in (("2027-01-04 10:00", "2027-01-04 11:00"), ("2027-01-04 07:20", "2027-01-04 08:30"), ("2027-01-08 16:50", "2027-01-08 17:50"),
                        ("2027-01-08 18:00", "2027-01-11 08:30"), ("2027-03-25 20:00", "2027-03-30 08:30")):      # übers Wochenende und über Ostern
        with Welt(start) as welt:
            welt.vor(0)
            welt.bots["echt"].fehler = "API-Fehler: 4711.00 EUR"
            welt.lauf()
            welt.bis(soll.replace("08:30", "08:29").replace("50", "49").replace("11:00", "10:59"))
            assert welt.handy() == [], ("zu früh", start, welt.handy())
            welt.vor(120)
            assert [(t[:15], art) for t, art in welt.handy()] == [(soll[:15], "FEHLER")], (start, welt.handy())
            text = welt.ntfy.handy[0]["message"]
            assert text.startswith(f"Der echte Bot lebt, meldet aber seit {w.wann(um(start))} einen Fehler.") and "4711" not in text, text
            assert welt.ntfy.handy[0]["priority"] == "high" and "Das ging schon aufs Handy" in w.zustand("echt")
            welt.vor(3 * 1440)
            assert len(welt.handy()) == 1, "es bleibt bei einer Meldung"
            welt.bots["echt"].fehler = None
            welt.vor(1440)
            assert welt.arten() == ["FEHLER", "ENTWARNUNG"]

    with Welt("2027-01-04 09:00") as welt:
        for dauer in (30, 55):                              # zum Beispiel „Netz weg 30“ im Übungslauf
            welt.bots["echt"].fehler = "API-Fehler"
            welt.vor(dauer)
            welt.bots["echt"].fehler = None
            welt.vor(20)
        assert welt.handy() == [], "kurze Aussetzer meldet der Bot selbst"
        welt.bots["echt"].fehler = "Kaufsperre"
        welt.vor(100)
        welt.bots["echt"].antwortet = False                 # und in diesem Zustand stirbt er
        welt.vor(100)
        assert welt.arten() == ["FEHLER", "ALARM"], welt.handy()
        welt.bots["echt"].antwortet = True
        welt.vor(200)
        assert welt.arten() == ["FEHLER", "ALARM"], "noch meldet er einen Fehler, also keine Entwarnung und auch keine dritte Meldung"
        welt.bots["echt"].fehler = None
        welt.vor(10)
        assert welt.arten() == ["FEHLER", "ALARM", "ENTWARNUNG"]
    with Welt("2027-01-04 09:00") as welt:                  # andersherum: Nach dem Alarm läuft er wieder, aber nur mit Fehlern. Das ist etwas Neues, und warum die Entwarnung fehlt, will man wissen
        welt.bots["echt"].antwortet = False
        welt.vor(100)
        welt.bots["echt"].antwortet, welt.bots["echt"].fehler = True, "API-Fehler"
        welt.vor(100)
        assert welt.arten() == ["ALARM", "FEHLER"], welt.handy()
        welt.bots["echt"].fehler = None
        welt.vor(10)
        assert welt.arten() == ["ALARM", "FEHLER", "ENTWARNUNG"]
    print("OK 8: Ein Dauerfehler kommt einmal aufs Handy, im Handel nach einer Stunde, sonst am nächsten Handelstag um 8:30 Uhr")


# ---------------------------------------------------------------- Kein Fehlalarm
def test_9_mit_absicht_aus():
    def stoppen(welt):
        welt.bots["echt"].antwortet, welt.bots["echt"].an = False, "disabled"

    def maskiert(welt):
        welt.bots["echt"].antwortet, welt.bots["echt"].an = False, "masked"

    def kill(welt):
        welt.bots["echt"].lebt = False
        welt.knopf("echt", "kill")

    def wieder_an(welt):
        welt.bots["echt"].antwortet = welt.bots["echt"].lebt = True
        welt.bots["echt"].an = "enabled"
        welt.knopf("echt", "start")

    for aus in (stoppen, maskiert, kill):
        with Welt("2027-01-04 10:00") as welt:
            welt.vor(60)
            aus(welt)
            assert "mit Absicht aus" in welt.lauf() and welt.alarm() is None, "der Alarm ist sofort abgesagt"
            anrufe = welt.ntfy.nummer
            welt.vor(3 * 1440)
            assert welt.handy() == [] and welt.ntfy.nummer == anrufe, "und danach ist Ruhe, auch bei ntfy"
            wieder_an(welt)
            welt.vor(5)
            assert welt.handy() == [] and welt.alarm(), "keine Entwarnung, denn es gab keinen Alarm"

            welt.bots["echt"].antwortet = False             # jetzt stirbt er wirklich, und erst nach dem Alarm schaltet ihn jemand aus
            welt.vor(90)
            aus(welt)
            welt.vor(90)
            assert welt.arten() == ["ALARM"] and "weg" not in welt.ntfy.handy[0], "die Meldung bleibt auf dem Handy stehen"
            wieder_an(welt)
            welt.vor(10)
            assert welt.arten() == ["ALARM", "ENTWARNUNG"]
            welt.bots["echt"].antwortet = False
            welt.vor(90)
            assert welt.arten()[2:] == ["ALARM"], "und der nächste klingelt wieder"

    with Welt("2027-01-04 10:00") as welt:                  # Der Dienst soll laufen, tut es aber nicht, und der letzte Knopf war „Start“ oder ist unlesbar
        for inhalt in (None, '{"zuletzt": "start"}', '{"zuletzt": "pause"}', "{halb", "[]", '{"zuletzt": null}', "{}"):
            if inhalt:
                (welt.bots["echt"].bot.ordner / "data" / "schalter.json").write_text(inhalt, encoding="utf-8")
            assert not w.mit_absicht_aus(w.BOTS["echt"]), inhalt
        welt.bots["echt"].an = "enabled-runtime"
        assert not w.mit_absicht_aus(w.BOTS["echt"])
        welt.bots["echt"].an, welt.bots["echt"].antwortet = "", False                # systemctl weiß es nicht
        welt.vor(70)
        assert welt.arten() == ["ALARM"], "im Zweifel ein Alarm"

    with Welt("2027-01-04 10:00") as welt:                  # eingeschaltet, aber er kommt nie hoch: Auch ohne ein einziges Lebenszeichen kommt ein Alarm
        welt.bots["echt"].antwortet, welt.bots["echt"].letzter = False, None
        welt.vor(70)
        assert welt.arten() == ["ALARM"] and "lief er noch" not in welt.ntfy.handy[0]["message"]

    with Welt("2027-01-04 10:00") as welt:                  # der eigene Befehl, bevor jemand den Wächter abschaltet
        welt.vor(20)
        assert welt.alarm() and "abgeschaltet" in welt.lauf(was="absagen") and welt.alarm() is None and welt.code == 0
        welt.wacht = ()
        welt.vor(1440)
        assert welt.handy() == []
    print("OK 9: Wer den Bot absichtlich anhält, sagt den Alarm damit ab. Ein toter Bot gilt nie als Absicht")


def test_10_zwei_bots():
    """Beide Bots benutzen dasselbe Thema. Der lebende darf den Alarm für den toten nicht verschieben und keine Entwarnung für ihn geben."""
    for tot, text in (("echt", "vom echten Bot"), ("uebung", "vom Übungs-Bot")):
        with Welt("2027-01-04 10:00", wacht=("echt", "uebung")) as welt:
            welt.vor(60)
            welt.bots[tot].antwortet = False
            welt.vor(120)
            assert welt.arten() == ["ALARM"] and text in welt.ntfy.handy[0]["message"], welt.handy()
            welt.bots[tot].antwortet = True
            welt.vor(10)
            assert welt.arten() == ["ALARM", "ENTWARNUNG"] and ("Der echte Bot" if tot == "echt" else "Der Übungs-Bot") in welt.ntfy.handy[1]["message"]
    print("OK 10: Jeder Bot hat seinen eigenen Alarm")


# ---------------------------------------------------------------- ntfy macht nicht mit
def test_11_ntfy_gestoert():
    for art, grund in (("429", "HTTP 429"), ("403", "HTTP 403"), ("weg", "keine Verbindung, OSError"), ("503", "HTTP 503"), ("500", "HTTP 500"),
                       ("kaputt", "JSONDecodeError"), ("anders", "unverständliche Antwort"), ("stumm", "TimeoutError"), ("verloren", "TimeoutError")):
        ohne = art in ("500", "verloren")                   # Dann klingelt hier nichts: Der Alarm ist weg, oder er rückt weiter, obwohl die Antwort fehlt
        with Welt("2027-01-04 10:00") as welt:
            def stoerung(an):
                welt.ntfy.stoerung, welt.netz = ("" if art == "weg" or not an else art), not (an and art == "weg")
            welt.vor(60)
            stoerung(True)
            welt.vor(30)
            zeile, sicher = w.zustand("echt"), grund[:6] in ("HTTP 4", "keine ")      # nur dann ist klar, dass es beim alten Alarm blieb
            assert welt.code == 1 and f"ntfy macht gerade nicht mit ({grund})" in zeile and ("Der Alarm steht auf" if sicher else "KEIN VERLASS AUF DEN ALARM") in zeile, zeile
            stoerung(False)
            welt.vor(60)
            assert welt.handy() == [] and "rückt weiter" in w.zustand("echt") and welt.code == 0, "eine halbe Stunde macht nichts"
            stoerung(True)
            welt.vor(12 * 60)                               # den ganzen Tag: Dann kommt der Alarm, obwohl der Bot lebt
            assert "KEIN VERLASS AUF DEN ALARM" in w.zustand("echt") and welt.arten() == ["ALARM"][ohne:], (art, welt.handy(), w.zustand("echt"))
            stoerung(False)
            welt.bis("2027-01-05 09:00")
            assert welt.arten() == ["ALARM", "ENTWARNUNG"][ohne:] and welt.alarm(), (art, welt.handy())

            welt.vor(60)
            stoerung(True)                                  # und jemand schaltet den Bot aus, während es nicht geht
            welt.bots["echt"].antwortet, welt.bots["echt"].an = False, "disabled"
            assert ("kommt er zu Unrecht" if sicher else "KEIN VERLASS") in welt.lauf()
            stoerung(False)
            welt.vor(20)
            assert welt.alarm() is None and "mit Absicht aus" in w.zustand("echt"), "dann sagt ein späterer Lauf ab"
            welt.vor(1440)
            assert len(welt.handy()) == 2 - ohne
            welt.bots["echt"].an = "enabled"                # eingeschaltet, aber er kommt nicht hoch
            welt.vor(70)
            assert welt.arten()[2 - ohne:] == ["ALARM"], ("auch der nächste klingelt", art, welt.handy())

        # Der Bot stirbt, während ntfy nicht mitmacht. Der Alarm kommt trotzdem rechtzeitig, auch wenn ntfy den alten schon gelöscht und den neuen nicht gespeichert hat
        with Welt("2027-01-04 10:00") as welt:
            welt.vor(30)
            stoerung(True)
            welt.vor(20)
            welt.bots["echt"].antwortet = False
            welt.vor(5)
            stoerung(False)
            welt.vor(2 * 1440)
            assert welt.arten() == ["ALARM"] and zwischen(welt.handy()[0][0][11:], "11:15", "11:50"), (art, welt.handy())

    for zwischendurch_aus in (False, True):                 # Der Alarm klingelt, weil ntfy nicht antwortet. Vielleicht schaltet dann auch noch jemand den Bot aus und wieder an
        with Welt("2027-01-04 10:00") as welt:
            welt.vor(30)
            welt.ntfy.stoerung = "stumm"
            welt.vor(75)
            b = welt.bots["echt"]
            b.antwortet, b.an = not zwischendurch_aus, "disabled" if zwischendurch_aus else "enabled"
            welt.vor(20)
            b.antwortet, b.an, welt.ntfy.stoerung = True, "enabled", ""
            welt.vor(20)
            assert welt.arten() == ["ALARM", "ENTWARNUNG"] and welt.alarm(), welt.handy()
            b.antwortet = False
            welt.vor(70)
            assert welt.arten() == ["ALARM", "ENTWARNUNG", "ALARM"], ("stirbt er danach wirklich, klingelt es", zwischendurch_aus, welt.handy())

    for was in ("nachsehen", "absagen"):                    # Der Alarm ist gestellt, aber die Antwort ging verloren. Dann schaltet jemand den Bot oder den Wächter aus
        with Welt("2027-01-04 10:00") as welt:
            welt.ntfy.stoerung = "verloren"
            welt.vor(10)
            assert welt.alarm() and "KEIN VERLASS" in w.zustand("echt")
            welt.ntfy.stoerung, welt.bots["echt"].antwortet, welt.bots["echt"].an = "", False, "disabled"
            welt.vor(15 if was == "nachsehen" else 0)
            welt.lauf(was=was)
            assert welt.alarm() is None and welt.code == 0, "er sagt auch ab, was er nur vermutet"
            welt.wacht = ()
            welt.vor(1440)
            assert welt.handy() == []

    for art, oft in (("429", 1), ("503", 1), ("stumm", 1), ("500", 2), ("verloren", 2)):      # Die Meldung über den Fehler und die Entwarnung kommen an. Fehlt nur die Antwort, lieber zweimal als gar nicht
        with Welt("2027-01-04 09:00") as welt:
            welt.vor(5)
            welt.bots["echt"].fehler = "API-Fehler"
            welt.vor(60)
            welt.ntfy.stoerung = art                        # genau jetzt wäre die Meldung fällig
            welt.vor(40)
            assert welt.arten() == ["FEHLER"] * (oft - 1), (art, welt.handy())
            welt.ntfy.stoerung = ""
            welt.vor(40)
            assert welt.arten() == ["FEHLER"] * oft, ("und spätestens danach ist sie da", art, welt.handy())
            welt.bots["echt"].fehler = None
            welt.ntfy.stoerung = art
            welt.vor(20)
            welt.ntfy.stoerung = ""
            welt.vor(1440)
            assert welt.arten()[oft:] in (["ENTWARNUNG"], ["ENTWARNUNG"] * oft), (art, welt.handy())
    with Welt("2027-01-04 09:00") as welt:                  # und fehlen die Antworten den ganzen Tag, klingelt es trotzdem nicht dauernd
        welt.bots["echt"].fehler = "API-Fehler"
        welt.vor(60)
        welt.ntfy.stoerung = "verloren"
        welt.vor(8 * 60)
        welt.bots["echt"].fehler = None
        welt.vor(4 * 60)
        welt.ntfy.stoerung = ""
        welt.vor(1440)
        assert len(welt.handy()) <= 4, welt.handy()

    # Der Bot ist tot, und es liegt noch kein Alarm bereit. Egal, was ntfy tut: Er kommt, sobald es geht. Weiß niemand, ob er schon da war, kommt er nach einer Stunde noch einmal
    for art, dauer, von, bis, oft in (("verloren", 300, "11:05", "11:05", 6), ("verloren", 30, "11:05", "11:05", 1), ("stumm", 40, "11:05", "11:05", 1), ("stumm", 120, "12:50", "13:20", 1),
                                      ("429", 120, "13:00", "13:05", 1), ("503", 120, "12:50", "13:20", 1), ("500", 30, "11:05", "11:50", 1), ("500", 120, "12:50", "13:20", 1)):
        with Welt("2027-01-04 10:00") as welt:
            welt.bots["echt"].antwortet, welt.ntfy.stoerung = False, art
            welt.vor(dauer)
            welt.ntfy.stoerung = ""
            welt.vor(2 * 1440)
            assert welt.handy() and zwischen(welt.handy()[0][0][11:], von, bis) and len(welt.handy()) <= oft and welt.arten() == ["ALARM"] + ["alarm"] * (len(welt.handy()) - 1), (art, dauer, welt.handy())
            welt.bots["echt"].antwortet = True
            welt.vor(30)
            assert welt.arten()[-1] == "ENTWARNUNG" and welt.alarm(), (art, welt.handy())
    with Welt("2027-01-04 10:00") as welt:                  # die Frist läuft gerade ab, und unter 10 Sekunden plant ntfy nichts
        welt.bots["echt"].antwortet, welt.zettel["echt"] = False, w.Zettel(gestellt=welt.jetzt + timedelta(seconds=4))
        welt.lauf()
        assert welt.alarm() == welt.jetzt + timedelta(seconds=10) and welt.code == 0
    with Welt("2027-01-04 10:00") as welt:                  # „stoppen“, aber die Antwort auf das Absagen fehlt. Gleich danach startet jemand den Bot, und er stirbt sofort wieder
        welt.vor(30)
        b = welt.bots["echt"]
        b.antwortet, b.an, welt.ntfy.stoerung = False, "disabled", "verloren"
        welt.vor(5)
        b.an, welt.ntfy.stoerung = "enabled", ""
        welt.vor(120)
        assert welt.arten() == ["ALARM"], "der Alarm war abgesagt, also braucht es einen neuen"

    with Welt("2027-01-04 10:00") as welt:                  # ntfy kann nicht mehr planen und stellt alles gleich zu
        welt.vor(60)
        welt.ntfy.stoerung = "sofort"
        welt.vor(4 * 1440)
        falsch = [t for t, art in welt.handy()]
        assert welt.arten() == ["ALARM"] * 4 and [t[11:] for t in falsch] == ["11:05"] + ["12:00"] * 3, falsch      # höchstens einer am Tag, und nicht nachts
        assert "statt es zu planen" in w.zustand("echt")
        welt.ntfy.stoerung = ""
        welt.vor(1440)
        assert welt.arten()[4:] == ["ENTWARNUNG"] and welt.alarm()
    print("OK 11: Antwortet ntfy nicht, falsch oder mit Fehlern, holt ein späterer Lauf alles nach, und nichts klingelt dauernd")


def test_12_obergrenze():
    """Was auch immer schiefgeht: Die Meldungen des Bots selbst müssen noch durchkommen."""
    with Welt("2027-01-04 02:00", wacht=("echt", "uebung")) as welt:
        def vergessen():                                    # sein Gedächtnis leidet: Er glaubt jedes Mal, es sei kein Alarm gestellt
            for zettel in welt.zettel.values():
                zettel.gestellt = None
        welt.bis("2027-01-05 00:50", vergessen)
        assert welt.ntfy.heute() == 2 * w.HOECHSTENS <= 200 and f"schon {w.HOECHSTENS} Anrufe heute" in w.zustand("echt"), (welt.ntfy.heute(), w.zustand("echt"))
        welt.bis("2027-01-05 02:00")
        assert 0 < welt.ntfy.heute() < 10 and "rückt weiter" in w.zustand("echt"), "am nächsten Tag geht es weiter"

    with Welt("2027-01-04 02:00") as welt:                  # Ist ntfy einen Tag lang nicht erreichbar, darf das nicht mitzählen: Sonst passte er danach nicht auf
        welt.netz = False
        welt.bis("2027-01-04 20:00")
        welt.netz = True
        welt.vor(5)
        assert welt.alarm() and welt.ntfy.heute() == 1
    with Welt("2027-01-04 02:00") as welt:                  # und fehlen einen Tag lang nur die Antworten, zählt jeder Anruf. Auch das muss für den ganzen Tag reichen
        welt.ntfy.stoerung = "verloren"
        welt.bis("2027-01-05 00:45")
        assert 80 < welt.ntfy.heute() < w.HOECHSTENS
        welt.ntfy.stoerung = ""
        welt.vor(14)
        assert "rückt weiter" in w.zustand("echt")

    with Welt("2027-01-04 10:00", platte=True) as welt:     # die Platte ist voll: Was er sich nicht merken kann, tut er nicht
        welt.vor(20)
        vorher, offen = welt.ntfy.nummer, open

        def voll(datei, art="r", **rest):
            if "w" in art:
                raise OSError(28, f"No space left on device: {ADRESSE}")
            return offen(datei, art, **rest)
        w.open = voll
        welt.vor(30)
        del w.open
        assert welt.code == 1 and welt.ntfy.nummer == vorher and "Der Wächter ist gescheitert: OSError in Zeile" in welt.ausgabe, welt.ausgabe
        assert w.zustand("echt").startswith("Wächter: STEHT. Er hat zuletzt Mo 04.01. um 10:20 Uhr nachgesehen"), w.zustand("echt")
        welt.wacht = ()
        welt.vor(60)
        assert welt.arten() == ["ALARM"], "und dann kommt der Alarm"
    print("OK 12: Mehr als 100 Anrufe am Tag macht er nie, und ohne Gedächtnis gar keinen")


def test_13_zettel():
    with Welt("2027-01-04 10:00", platte=True) as welt:
        welt.vor(20)
        datei = w.zetteldatei("echt")
        gut = datei.read_text(encoding="utf-8")
        zettel = w.lesen("echt")
        w.schreiben("echt", zettel)
        assert w.lesen("echt") == zettel and datei.read_text(encoding="utf-8") == gut and len(list(datei.parent.iterdir())) == 1
        alarm = welt.alarm()
        for feld in json.loads(gut):                        # geschrieben von einer Fassung, die dieses Feld noch nicht kannte, dafür ein anderes
            datei.write_text(gut.replace(f'"{feld}"', '"ganz_anders"'), encoding="utf-8")
            assert w.lesen("echt").unklar and (feld == "kennung" or w.lesen("echt").kennung == zettel.kennung), feld
            if feld != "kennung":
                assert "rückt weiter" in welt.lauf() and abs(welt.alarm() - alarm) <= 15 * MIN and not w.lesen("echt").unklar, feld
        assert welt.handy() == []
        for nr, kaputt in enumerate(("", "{", "[]", "null", "7", "{}", gut.replace("2027-01-04T", "morgen "), "\x00" * 50, None), 1):
            if kaputt is None:
                datei.unlink()
                assert w.zustand("echt") == "Wächter: KEIN ALARM GESTELLT, er hat noch nie nachgesehen"
            else:
                datei.write_text(kaputt, encoding="utf-8")
            neu = w.lesen("echt")
            assert neu == w.Zettel(kennung=neu.kennung) and neu.kennung != zettel.kennung, kaputt
            assert "rückt weiter" in welt.lauf() and len(welt.ntfy.geplant) == nr + 1, "vom alten Alarm weiß er nichts mehr"
        welt.vor(120)
        assert set(welt.arten()) == {"ALARM"} and len(welt.handy()) == nr and welt.alarm(), "der klingelt noch einmal zu Unrecht, dann ist alles wie vorher"
        vorher = welt.ausgabe
        welt.lauf()
        assert welt.ausgabe == vorher, "ins Protokoll kommt nur, was neu ist"
        welt.wacht = ()
        welt.vor(16)
        assert w.zustand("echt").startswith("Wächter: STEHT")
    print("OK 13: Ein verlorener Zettel kostet höchstens einen falschen Alarm, einer von einer anderen Fassung gar nichts")


# ---------------------------------------------------------------- Die Adresse
def test_14_adresse():
    with tempfile.TemporaryDirectory() as ordner:
        bot = ECHT["BOTS"]["uebung"]._replace(ordner=pathlib.Path(ordner))
        assert w.push_url(bot) == ""
        for text in ("PUSH_URL=https://ntfy.sh/abc\n", "A=1\r\nPUSH_URL=https://ntfy.sh/abc\r\nB=2\r\n", "export PUSH_URL='https://ntfy.sh/abc'", 'PUSH_URL = "https://ntfy.sh/abc" # aufs Handy\n',
                     "PUSH_URL=https://ntfy.sh/alt\nPUSH_URL=https://ntfy.sh/abc   # neu\n", "#PUSH_URL=https://ntfy.sh/alt\n", "PUSH_URL=\n", "X=1\n", "PUSH_URL=\nX=https://ntfy.sh/falsch\n",
                     "PUSH_URL=https://ntfy.sh/abc\nPUSH_URL=\n", "XPUSH_URL=https://ntfy.sh/falsch\n", "﻿PUSH_URL=https://ntfy.sh/abc\n", "PUSH_URL=https://ntfy.sh/abc?auth=x=y&z#3\n"):
            datei = bot.ordner / ".env"
            datei.write_bytes(text.encode("utf-8"))
            soll = (dotenv.dotenv_values(datei, encoding="utf-8-sig").get("PUSH_URL") or "").strip()      # so liest sie der Bot
            assert w.push_url(bot) == soll, (text, w.push_url(bot), soll)
        os.environ["PUSH_URL"] = " https://ntfy.sh/umgebung "
        try:
            assert w.push_url(bot) == "https://ntfy.sh/umgebung", "was in der Umgebung steht, gilt zuerst, wie beim Bot"
        finally:
            del os.environ["PUSH_URL"]

    for url, teile in (("https://ntfy.sh/abc-D_9", ("https://ntfy.sh/abc-D_9", None)), ("https://ntfy.sh/abc/", ("https://ntfy.sh/abc", None)),
                       ("HTTPS://meins.example:8443/abc?auth=x", ("HTTPS://meins.example:8443/abc", "?auth=x")),
                       ("http://ntfy.sh/abc", None), ("https://ntfy.sh", None), ("https://ntfy.sh/", None), ("https://ntfy.sh/a/b", None), ("https://ntfy.sh/a b", None),
                       ("https://name:pw@ntfy.sh/abc", None), ("https://ntfy.sh/" + "a" * 65, None), ("https://ntfy.sh/äh", None), ("", None), ("x https://ntfy.sh/abc", None)):
        fund = w.NTFY.fullmatch(url)
        assert (fund and fund.groups()) == teile, url

    for inhalt, grund in (("", "PUSH_URL fehlt"), ("PUSH_URL=https://discord.invalid/api/geheim-4711/x", "PUSH_URL ist keine Adresse bei ntfy")):
        with Welt("2027-01-04 10:00", wacht=("uebung",), platte=True) as welt:
            (welt.bots["uebung"].bot.ordner / ".env").write_text(inhalt, encoding="utf-8")
            welt.vor(90)
            zeile = w.zustand("uebung")
            assert zeile.startswith(f"Wächter: KEIN ALARM GESTELLT, denn {grund}") and "merkt es niemand" in zeile and welt.code == 0 and not welt.ntfy.nummer, zeile
            (welt.bots["uebung"].bot.ordner / ".env").write_text(f"PUSH_URL={ADRESSE}", encoding="utf-8")
            welt.vor(5)
            assert welt.alarm("uebung"), "sobald die Adresse da ist, gilt sie"
    print("OK 14: Die Adresse liest er wie der Bot, und ohne sie sagt er deutlich, dass es keinen Alarm gibt")


def test_15_der_anruf_selbst():
    """Diesmal mit einem echten Server auf diesem Rechner: Was kommt dort an, und was geschieht bei Umleitung, Schweigen und Unsinn?"""
    gesehen = []

    class Dienst(http.server.BaseHTTPRequestHandler):
        def antworten(self):
            text = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            gesehen.append((self.command, self.path, self.headers.get("In"), self.headers.get("Priority"), text.decode("utf-8")))
            art = self.path.split("/")[1]
            if art == "stumm":
                return fertig.wait(5)
            if art == "zu":
                return None
            code = int(art) if art.isdigit() else 200
            self.send_response(code)
            if code == 302:
                self.send_header("Location", f"http://127.0.0.1:{self.server.server_address[1]}/woanders")
            self.end_headers()
            self.wfile.write({"gut": b'{"event": "message", "time": 5}', "liste": b"[1, 2]"}.get(art, b"<html>"))

        do_GET = do_POST = do_DELETE = antworten

        def log_message(self, *_):
            pass

    fertig, server = threading.Event(), http.server.ThreadingHTTPServer(("127.0.0.1", 0), Dienst)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    basis = f"http://127.0.0.1:{server.server_address[1]}"

    def scheitert(url: str) -> Exception:
        try:
            w.anrufen("POST", url, "x")
        except w.NtfyFehler as e:
            assert "127.0.0.1" not in str(e) and "geheim" not in str(e) and e.__cause__ is None and e.__suppress_context__, e
            return e
        raise AssertionError(f"{url} hätte scheitern müssen")

    try:
        w.WARTEN_S = 0.5
        assert w.anrufen("POST", f"{basis}/gut/k", "Kein Lebenszeichen „Übung“", {"In": "60s", "Priority": "high"}) == {"event": "message", "time": 5}
        assert gesehen.pop() == ("POST", "/gut/k", "60s", "high", "Kein Lebenszeichen „Übung“")
        assert w.anrufen("DELETE", f"{basis}/gut/k") and gesehen.pop()[0] == "DELETE"
        assert w.anrufen("POST", f"{basis}/liste", "x") == {}
        for art, typ, grund in (("404", w.Abgelehnt, "HTTP 404"), ("499", w.Abgelehnt, "HTTP 499"), ("500", w.NtfyFehler, "HTTP 500"), ("302", w.Abgelehnt, "HTTP 302"), ("kaputt", w.NtfyFehler, "JSONDecodeError"),
                                ("stumm", w.NtfyFehler, "TimeoutError"), ("zu", w.NtfyFehler, "RemoteDisconnected")):
            e = scheitert(f"{basis}/{art}/geheim")
            assert type(e) is typ and str(e) == grund, (art, type(e), e)
        assert "/woanders" not in [g[1] for g in gesehen], "er folgt keiner Umleitung"
        for url in ("http://127.0.0.1:1/geheim", "https://127.0.0.1:1/geheim", f"https://127.0.0.1:{server.server_address[1]}/geheim"):
            assert type(scheitert(url)) is w.Abgelehnt and str(scheitert(url)).startswith("keine Verbindung, "), url      # beim letzten ist die Leitung nicht verschlüsselt
        assert type(scheitert(f"{basis}/ge\nheim")) is w.NtfyFehler, "eine unmögliche Adresse"
    finally:
        fertig.set()
        w.WARTEN_S = ECHT["WARTEN_S"]
        server.shutdown()
        server.server_close()
    print("OK 15: Der Anruf kommt richtig an, folgt keiner Umleitung und verrät bei keinem Fehler die Adresse")


def test_16_absturz_verraet_nichts():
    with Welt("2027-01-04 10:00", platte=True) as welt:
        welt.vor(20)

        def absturz(*_):
            raise RuntimeError(f"etwas ging schief bei {ADRESSE}")
        for name in ("fragen", "schreiben", "kalender", "push_url"):
            setattr(w, name, absturz)
            welt.jetzt += 20 * MIN
            welt.bots["echt"].letzter = welt.jetzt
            welt.ausgabe = ""
            welt.lauf()                                     # prüft selbst, dass die Adresse nirgends steht
            assert welt.code == 1 and re.fullmatch(r"Der Wächter ist gescheitert: RuntimeError in Zeile \d+\n", welt.ausgabe), (name, welt.ausgabe)
            setattr(w, name, ECHT[name])
    print("OK 16: Auch ein Absturz nennt nur die Art des Fehlers und die Zeile")


def test_17_aufruf():
    def ruf(*worte):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            return w.main(list(worte)), aus.getvalue()
    with Welt("2027-01-04 10:00") as welt:
        for worte in ((), ("echt",), ("nachsehen",), ("nachsehen", "papier"), ("loeschen", "echt"), ("nachsehen", "echt", "x")):
            assert ruf(*worte)[0] == 2 and "Totmann-Knopf" in ruf(*worte)[1], worte
        welt.vor(5)
        assert ruf("zustand", "echt") == (0, w.zustand("echt") + "\n") and welt.ntfy.heute() == 1
        vorher, w.os.geteuid = getattr(os, "geteuid", None), lambda: 0
        try:
            assert ruf("nachsehen", "echt")[0] == 2 and "Nicht als root" in ruf("nachsehen", "echt")[1]
        finally:
            if vorher:
                os.geteuid = vorher
            else:
                del os.geteuid

    # so, wie der Dienst ihn ruft: abgeschottet und ohne die Pakete des Bots. Der Kalender kommt aus dem Ordner des Bots
    probe = ("import sys, importlib.util, pathlib; from datetime import date; s = importlib.util.spec_from_file_location('w', sys.argv[1]); w = importlib.util.module_from_spec(s); "
             "sys.modules['w'] = w; s.loader.exec_module(w); k = w.kalender(w.BOTS['echt']._replace(ordner=pathlib.Path(sys.argv[2]))); "
             "print(k(date(2027, 3, 26)), k(date(2027, 3, 27)), k(date(2027, 3, 30)), w.VERSATZ.total_seconds())")
    with tempfile.TemporaryDirectory() as leer:
        uhr = pathlib.Path(leer) / "uhr"
        uhr.write_text("3600", encoding="utf-8")
        for ordner, umgebung, soll in ((WURZEL, {}, "False False True 0.0"), (leer, {}, "True False True 0.0"),      # ohne Kalender zählt auch Karfreitag als Handelstag
                                       (WURZEL, {"PROBE_UHR": str(uhr)}, "False False True 0.0"), (WURZEL, {"PROBE_UHR": str(uhr), "GITHUB_ACTIONS": "true"}, "False False True 3600.0")):
            r = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", probe, str(WURZEL / "server" / "waechter.py"), str(ordner)], capture_output=True, encoding="utf-8",
                               env={k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", "PROBE_UHR")} | umgebung)
            assert r.stdout.strip() == soll, (ordner, umgebung, r.stdout, r.stderr)
    print("OK 17: Falsche Aufrufe und root weist er ab, und die verstellte Uhr gibt es nur in der Probe")


def test_18_dienste():
    """Die Dateien für systemd passen zum Programm und zu den Diensten der Bots."""
    def lies(name):
        roh = (WURZEL / "server" / name).read_bytes()
        assert b"\r" not in roh, f"{name} braucht Linux-Zeilenenden"
        return [z for z in roh.decode("utf-8").splitlines() if z and not z.startswith("#")]
    for name, bot in w.BOTS.items():
        dienst, geber, der_bot = lies(f"{bot.dienst}-waechter.service"), lies(f"{bot.dienst}-waechter.timer"), lies(f"{bot.dienst}.service")
        nutzer = next(z for z in der_bot if z.startswith("User="))
        assert nutzer in dienst and nutzer.replace("User", "Group") in dienst, "nur derselbe Benutzer sieht, wer auf dem Port lauscht"
        assert f"StateDirectory={bot.dienst}-waechter" in dienst and {"ProtectSystem=strict", "NoNewPrivileges=yes", "ProtectHome=yes", "Type=oneshot", "TimeoutStartSec=60"} <= set(dienst)
        assert not any(z.startswith(("ReadWritePaths", "WorkingDirectory", "Restart")) for z in dienst), "er schreibt nichts in den Ordner des Bots"
        aufruf = next(z for z in dienst if z.startswith("ExecStart="))
        ort = f"{bot.ordner.as_posix()}/server/waechter.py" if name == "echt" else "/usr/local/sbin/uebungsbot-waechter"
        assert aufruf == f"ExecStart=/usr/bin/python3 -I -B -X utf8 {ort} nachsehen {name}", aufruf
        takt = next(z for z in geber if z.startswith("OnCalendar="))
        assert re.fullmatch(r"OnCalendar=\*:[0-4]/5", takt) and "WantedBy=timers.target" in geber, takt
        assert any(f"DASHBOARD_PORT={bot.port}" in z for z in der_bot) and f"WorkingDirectory={bot.ordner.as_posix()}" in der_bot
    takte = {next(z for z in lies(f"{bot.dienst}-waechter.timer") if z.startswith("OnCalendar=")) for bot in w.BOTS.values()}
    assert len(takte) == 2, "nicht beide in derselben Sekunde"
    echt = lies("tradebot-echt-waechter.service")
    weg = next(z for z in echt if z.startswith("UnsetEnvironment=")).removeprefix("UnsetEnvironment=").split()
    assert set(weg) == set(pruefe_echt.PFLICHT), "alles, womit man handeln könnte, sieht der Wächter nicht"
    assert [z for z in echt if z.startswith("EnvironmentFile=")] == [z for z in lies("tradebot-echt.service") if z.startswith("EnvironmentFile=")]
    assert not any(z.startswith("Environment") for z in lies("tradebot-uebung-waechter.service"))
    print("OK 18: Die Dienste passen zum Programm, und der Wächter bekommt keinen Schlüssel von Trading 212")


# ---------------------------------------------------------------- Alles durcheinander
def test_19_zufall(laeufe: int = 40):
    """Wochen, in denen zufällig alles Mögliche passiert. Geprüft wird jede Minute, was ein Mensch erwarten darf, ohne das Programm zu fragen."""
    for nr in range(laeufe):
        zufall = random.Random(nr)
        start = zufall.choice(("2027-01-04 00:00", "2027-03-22 00:00", "2027-10-25 00:00", "2027-12-20 00:00"))
        with Welt(start) as welt:
            b, lange, t = welt.bots["echt"], timedelta(hours=15), welt.jetzt      # lange: so lange kann ein Alarm höchstens bei ntfy liegen
            s = SimpleNamespace(aus=None, an_seit=t, gesehen=t, gut=t, krank=None, tot=t, fehlerhaft=t, server_weg=t, stoerung=t - 9 * lange, ruhe_seit=t, gezaehlt=0, alarm=None, fehler=None,
                                offen="", verwaist=[], was=[], neustarts=None, absturz=None, wackelt=t)

            def pruefen():
                t, leben = welt.jetzt, b.letzter
                wo = (nr, lokal(t), "lebte zuletzt", lokal(leben), s.was[-6:])
                # Geht der Server aus, solange ntfy gestört ist, kann das auch niemand mehr klären
                s.stoerung = t if welt.ntfy.stoerung or not welt.netz or (not welt.server_an and t - s.stoerung <= 21 * MIN) else s.stoerung
                s.tot, s.fehlerhaft, s.server_weg = s.tot if leben == t else t, t if b.fehler else s.fehlerhaft, s.server_weg if welt.server_an else t
                if t.minute % 5 == 0 and welt.server_an and b.neustarts != s.neustarts:      # das fällt dem Wächter jetzt auf
                    s.neustarts, s.absturz = b.neustarts, t if b.neustarts > (s.neustarts or 0) and s.neustarts is not None else None
                wackelt = s.absturz and t - s.absturz < 30 * MIN                              # so lange zählt er noch nicht wieder
                s.wackelt = t if wackelt else s.wackelt
                for m, (zeit, art) in zip(welt.ntfy.handy[s.gezaehlt:], welt.handy()[s.gezaehlt:]):
                    s.gezaehlt += 1
                    assert "07:15" <= zeit[11:] < "22:00", ("nachts", wo)
                    if m["sequence_id"] in s.verwaist:      # ein Alarm, den seit dem verlorenen Zettel niemand mehr kennt
                        continue
                    assert art != "alarm" or s.offen == "ALARM", ("ohne zu klingeln, obwohl es etwas Neues ist", wo)
                    if art == "ENTWARNUNG":
                        assert s.offen or s.stoerung > s.ruhe_seit, ("Entwarnung ohne Meldung", wo)
                        assert t - leben <= 15 * MIN and not b.fehler, ("Entwarnung, aber er arbeitet nicht", wo)
                        s.offen, s.ruhe_seit = "", t
                    elif art == "FEHLER":
                        assert b.fehler and t - s.gut >= 60 * MIN and (not s.fehler or s.stoerung >= s.fehler), ("Fehler zu früh oder zweimal gemeldet", wo)
                        s.offen, s.fehler = art, t
                    else:
                        if t - s.stoerung > lange:
                            assert t - s.gesehen >= 40 * MIN and (not s.aus or t - s.aus <= 5 * MIN), ("Fehlalarm", wo)
                            assert not s.alarm or s.gesehen > s.alarm, ("zweiter Alarm, ohne dass er dazwischen gelebt hat", wo)
                        s.offen, s.alarm = "ALARM", t
                # Im Handel, er soll laufen, ntfy geht, und er ist seit über einer Stunde tot oder stürzt so lange immer wieder ab: Dann steht ein Alarm auf
                # dem Handy. Meldet er so lange Fehler, auch. Und arbeitet er wieder, kommt die Entwarnung
                fest = min(leben, s.gesehen) if wackelt else leben
                if handelszeit(t) and not s.aus and t - fest > 61 * MIN:
                    vorher_gut = max(s.an_seit, s.stoerung + 20 * MIN) < fest       # dann lag ein Alarm bereit, und was danach geschah, ist egal
                    danach_gut = t - max(s.an_seit + 5 * MIN, s.stoerung + 20 * MIN, s.server_weg + 5 * MIN) > 61 * MIN      # oder es war Zeit genug, einen zu stellen
                    assert s.offen == "ALARM" or not (vorher_gut or danach_gut), ("KEIN ALARM", vorher_gut, wo)
                if handelszeit(t) and b.fehler and s.krank and t > max(s.krank + 60 * MIN, s.tot + 5 * MIN, s.wackelt + 5 * MIN, s.server_weg + 5 * MIN, s.stoerung + 20 * MIN):
                    assert s.offen, ("ein Dauerfehler blieb unbemerkt", wo)
                if "07:40" <= lokal(t)[11:] < "22:00" and t - max(s.tot, s.wackelt, s.fehlerhaft, s.stoerung) > 21 * MIN:
                    assert not s.offen, ("die Entwarnung fehlt", wo)
                if t.minute % 5 == 0 and welt.server_an:    # das hat der Wächter gerade gesehen
                    antwortet = not wackelt and b.antwortet and b.lebt is not False and t - leben <= 15 * MIN
                    s.gesehen = leben if antwortet else s.gesehen
                    if s.aus or (antwortet and not b.fehler):      # Erst danach zählt ein Fehler neu. Dass er zwischendurch tot war, ändert nichts: Sonst bliebe ein Bot unbemerkt, der immer wieder abstürzt
                        s.gut, s.krank, s.fehler = t, None, None
                    elif antwortet:
                        s.krank = s.krank or t

            for _ in range(70):
                was = zufall.choice(("stirbt", "haengt", "lebt", "lebt", "lebt", "fehler", "fehler weg", "server aus", "server an", "server an", "stoppen", "starten", "kill",
                                     "ntfy weg", "ntfy da", "ntfy da", "ntfy da", "zettel weg", "update", "absturz", "absturz"))
                s.was.append(f"{lokal(welt.jetzt)} {was}")
                if was == "stirbt":
                    b.antwortet = False
                elif was == "haengt":
                    b.lebt = None if b.lebt else b.lebt
                elif was == "lebt" and not s.aus:
                    b.lebt = b.antwortet = True
                elif was == "fehler" and not b.fehler:
                    b.fehler, b.fehler_seit = "API-Fehler", welt.jetzt
                elif was == "fehler weg":
                    b.fehler = None
                elif was in ("server aus", "server an"):
                    b.neustarts = b.neustarts if welt.server_an else 0      # danach zählt systemd von vorn
                    welt.server_an = was == "server an"
                elif was == "stoppen" and welt.server_an:
                    b.antwortet, b.lebt, b.an, s.aus = False, False, "disabled", s.aus or welt.jetzt
                    welt.lauf()
                elif was == "kill" and welt.server_an and b.antwortet and not s.aus:      # im Dashboard. Davon erfährt der Wächter erst beim nächsten Lauf
                    b.lebt, s.aus = False, welt.jetzt
                    welt.knopf("echt", "kill")
                elif was == "starten" and welt.server_an:
                    b.an, b.lebt, b.antwortet, b.neustarts, s.aus, s.an_seit = "enabled", True, True, 0, None, welt.jetzt
                    welt.knopf("echt", "start")
                elif was == "ntfy weg":
                    art = zufall.choice(("429", "500", "503", "stumm", "kaputt", "verloren", "weg"))
                    welt.netz, welt.ntfy.stoerung = art != "weg", art * (art != "weg")
                elif was == "ntfy da":
                    welt.netz, welt.ntfy.stoerung = True, ""
                elif was == "zettel weg" and welt.server_an and welt.netz and not welt.ntfy.stoerung and zufall.random() < 0.3:
                    welt.zettel.clear()                     # damit weiß er auch nicht mehr, was er schon gemeldet hat und wo der alte Alarm liegt
                    s.verwaist += [kennung for _, kennung in welt.ntfy.geplant]
                    s.offen, s.alarm, s.fehler, s.krank, s.stoerung, s.gut, s.neustarts, s.absturz = "", None, None, None, welt.jetzt, welt.jetzt, None, None
                elif was == "update" and welt.server_an and b.antwortet and b.lebt:
                    b.antwortet = False
                    welt.vor(zufall.randint(1, 15), pruefen)
                    b.antwortet, b.neustarts = True, 0
                elif was == "absturz" and welt.server_an and b.antwortet and b.lebt:
                    for _ in range(zufall.choice((1, 1, 2, 15))):
                        welt.absturz("echt", zufall.randint(1, 10), pruefen)
                        welt.vor(zufall.randint(1, 25), pruefen)
                welt.vor(zufall.choice((6, 20, 50, 70, 100, 200, 400, 900)), pruefen)      # mindestens 6: So sieht ihn in jedem Zustand mindestens ein Lauf
    print(f"OK 19: {laeufe}-mal anderthalb Wochen Durcheinander: kein toter Bot ohne Alarm, kein Alarm ohne toten Bot, nichts in der Nacht")


def test_20_stuerzt_immer_wieder_ab():
    """Zwischen zwei Abstürzen schafft er jedes Mal einen Durchlauf. Zählte das als Lebenszeichen, bliebe er für immer unbemerkt: Nach ein paar Abstürzen
    wartet systemd vor jedem Neustart zehn Minuten, und dann ist er fast nur noch tot."""
    for lebt, weg in ((1, 10), (4, 10), (5, 1), (10, 10), (25, 5), (25, 10)):
        for start, von, bis in (("2027-01-04 10:03", "2027-01-04 10:43", "2027-01-04 11:03"), ("2027-01-08 23:00", "2027-01-09 07:15", "2027-01-09 07:15")):
            with Welt(start) as welt:
                welt.jetzt -= 300 * MIN
                welt.vor(300)
                for _ in range(12 * 60 // (lebt + weg)):
                    welt.absturz(weg=weg)
                    welt.vor(lebt)
                assert welt.arten() == ["ALARM"] and zwischen(welt.handy()[0][0], von, bis), (lebt, weg, welt.handy())
                assert "abgestürzt und neu gestartet" in welt.lauf() and "ging schon aufs Handy" in w.zustand("echt"), w.zustand("echt")
                welt.vor(24 * 60)                           # jetzt hält er durch
                assert welt.arten() == ["ALARM", "ENTWARNUNG"] and welt.alarm() > welt.jetzt, (lebt, weg, welt.handy())

    for minute in range(20):                                # Ein einzelner Absturz löst nichts aus, egal wann, auch wenn systemd danach zehn Minuten wartet
        for weg in (1, 10):
            with Welt("2027-01-04 09:00") as welt:
                welt.vor(60 + minute)
                welt.absturz(weg=weg)
                welt.vor(5)
                assert "abgestürzt und neu gestartet. Hält er jetzt 30 Minuten durch, ist es gut. Der Alarm steht auf Mo 04.01. um 1" in w.zustand("echt"), w.zustand("echt")
                welt.vor(30)
                assert "rückt weiter" in w.zustand("echt"), w.zustand("echt")
                welt.vor(60)
                assert welt.handy() == [], (minute, weg, welt.handy())

    with Welt("2027-01-04 09:00") as welt:
        b = welt.bots["echt"]
        b.neustarts = 7                                     # so findet er ihn vor, wenn ihn jemand einschaltet. Das ist kein neuer Absturz
        assert "rückt weiter" in welt.lauf()
        for _ in range(9):
            welt.absturz(weg=10)
            welt.vor(3)
        assert welt.arten() == ["ALARM"]
        b.neustarts = ""                                    # systemctl antwortet nicht: Dann bleibt es bei dem, was er schon weiß
        assert "abgestürzt" in welt.lauf()
        b.neustarts = 0                                     # Ein Mensch hat ihn neu gestartet: Dann zählt er sofort
        welt.vor(5)
        assert welt.arten() == ["ALARM", "ENTWARNUNG"] and "rückt weiter" in w.zustand("echt"), welt.handy()
        b.antwortet, b.an, b.neustarts = False, "disabled", 1      # abgestürzt, und gleich darauf schaltet ihn jemand aus
        assert "mit Absicht aus" in welt.lauf() and welt.alarm() is None
    print("OK 20: Ein Bot, der immer wieder abstürzt, gilt als tot. Ein einzelner Absturz löst nichts aus")


if __name__ == "__main__":
    gewaehlt = sys.argv[1:]
    for name, test in list(globals().items()):
        if name.startswith("test_") and (not gewaehlt or any(name.startswith(f"test_{nr}_") for nr in gewaehlt)):
            test()
    print("ALLE TESTS BESTANDEN")
