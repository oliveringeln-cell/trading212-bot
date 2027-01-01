"""Tests für die Regie der Generalprobe (sim/generalprobe/__main__.py und bot.py): Merkt sie, wenn etwas nicht stimmt, und räumt sie auf?
Statt des Bots startet ein kleines Ersatzprogramm. Kein Netz, kein Konto, nur 127.0.0.1.
Start:  python tests/test_generalprobe_regie.py   (aus dem Projektordner, rund zwei Minuten)"""
import argparse
import atexit
import contextlib
import json
import os
import pathlib
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, HTTPServer

WURZEL = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))
sys.stdout.reconfigure(encoding="utf-8")
import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
from sim.generalprobe import __main__ as gp
from sim.generalprobe import bot, broker

# HTTPServer fragt beim Start nach dem Namen des Rechners. Auf dem Mac bei GitHub kommt die Antwort erst nach 35 Sekunden, so lange wartet
# hier kein Test. Gebraucht wird der Name nicht.
socket.getfqdn = lambda name="": name

T = gp.TITEL

# Das Ersatzprogramm: ein Dashboard, das sagt, was in data/verhalten.json steht.
ERSATZ = f"""
import json, os, pathlib, signal, sys, time
sys.path.insert(0, {str(WURZEL)!r})
from http.server import BaseHTTPRequestHandler, HTTPServer
from sim.generalprobe.bot import ende_mit_der_regie
import socket; socket.getfqdn = lambda name="": name
ende_mit_der_regie(int(os.environ["PROBE_LEITUNG"]))
v = lambda: json.loads(pathlib.Path("data/verhalten.json").read_text())
class A(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = json.dumps(v().get("einstellungen", {{}}) if self.path == "/api/settings" else
                       dict(status=v().get("status", "RUNNING"), last_loop_at="2026-01-01" if v().get("steht") else repr(time.time()),
                            last_error=v().get("fehler"))).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
def ende(*a):
    if v().get("raeumt_auf"): print("Bot-Engine beendet, keine Order unterwegs.", flush=True)
    os._exit(0)
signal.signal(signal.SIGBREAK if os.name == "nt" else signal.SIGTERM, ende)
HTTPServer(("127.0.0.1", int(os.environ["DASHBOARD_PORT"])), A).serve_forever()
"""


def freier_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Regie(gp.Probe):
    """Die echte Regie, nur ohne Yahoo und ohne den Bot aus Git."""
    neustart_nach, port_geduld, runde_geduld = 0.5, 1.0, 5.0

    def __init__(self, port: int = 0):
        self.a = types.SimpleNamespace(port=port or freier_port(), plan="kurz", bar=1000.0)
        self.python, self.ordner = sys.executable, pathlib.Path(tempfile.mkdtemp(prefix="regie_"))
        atexit.register(shutil.rmtree, self.ordner, ignore_errors=True)
        self.bot_ordner = self.ordner / "bot"
        self.daten = self.bot_ordner / "data"
        self.daten.mkdir(parents=True)
        self.programm = self.ordner / "ersatz.py"
        self.programm.write_text(ERSATZ, encoding="utf-8")
        self.zeilen, self.fehler, self.starts, self.prozess, self.soll_laufen = [], 0, 0, None, False
        self.versatz, self.stand, self.beginn, self.kurs = 0.0, "test", time.monotonic(), types.SimpleNamespace(wert=100.0)
        self.konto = broker.Konto(1000.0, lambda t: 100.0)
        self.adresse = "http://127.0.0.1:1/api/v0"
        self.verhalten()
        threading.Thread(target=self._aufpassen, daemon=True).start()

    def verhalten(self, **v) -> None:
        (self.daten / "verhalten.json").write_text(json.dumps(v), encoding="utf-8")

    def laeuft(self) -> bool:
        return warte(lambda: self.status() == "RUNNING")

    def schluss(self) -> None:
        self.soll_laufen = False
        if self.prozess is not None:
            self.prozess.kill()


def warte(bedingung, sekunden: float = 30.0) -> bool:
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.1)
    return False


def besetzt(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(2)
        return s.connect_ex(("127.0.0.1", port)) == 0


def test_fremdes_programm_auf_dem_port():
    anfragen = []

    class Fremd(BaseHTTPRequestHandler):
        def do_GET(self):
            anfragen.append(self.path)
            self.send_response(200)
            self.end_headers()
        do_POST = do_GET

        def log_message(self, *a):
            pass

    fremd = HTTPServer(("127.0.0.1", 0), Fremd)
    threading.Thread(target=fremd.serve_forever, daemon=True).start()
    p = Regie(fremd.server_port)
    try:
        p.starten()
        raise AssertionError("Auf dem Port antwortet ein anderes Programm, trotzdem ging es los")
    except RuntimeError as exc:
        assert "antwortet schon ein anderes Programm" in str(exc), exc
    assert p.prozess is None and p.status() == "keine Antwort", "Ohne eigenes Programm fragt die Regie niemanden"
    try:
        p.http("/api/kill", {})
        raise AssertionError("Kill-Switch an ein fremdes Programm")
    except OSError:
        pass
    assert not anfragen, anfragen
    fremd.shutdown()
    for port in (8000, 8010):
        try:
            gp.Probe(argparse.Namespace(port=port, python=sys.executable))
            raise AssertionError(f"Port {port} darf die Probe nie benutzen")
        except SystemExit as exc:
            assert str(port) in str(exc)
    print("OK 1: Antwortet auf dem Port schon ein anderer, geht nichts los, und er bekommt keinen Knopfdruck")


def test_neustart_genau_einmal():
    p = Regie()
    p.starten()
    assert p.laeuft()
    p.abwuergen()
    assert warte(lambda: p.starts == 2 and p.status() == "RUNNING"), "Nach einem Absturz startet er von selbst wieder"
    p.beenden()
    echt = p._start

    def langsam():                                            # Virenscanner oder volle Platte: Der Start dauert länger als eine Runde des Aufpassers
        time.sleep(1.5)
        echt()

    p._start = langsam
    p.starten()
    time.sleep(4)
    assert p.starts == 3 and p.status() == "RUNNING", f"{p.starts} Starts, erwartet 3"
    p._start, p.neustart_nach = echt, 2.0
    p.abwuergen()
    assert warte(lambda: sum("Neustart in 2 s" in z for z in p.zeilen) == 1)
    p.starten()                                               # Die Regie kommt dem Aufpasser zuvor
    time.sleep(6)
    assert p.starts == 4 and p.fehler == 0 and p.status() == "RUNNING", p.zeilen
    p.schluss()
    print("OK 2: Nach einem Absturz startet genau ein neues Programm, auch wenn der Start lange dauert")


def test_zu_viele_orders():
    p = Regie()
    p.soll = 1
    p.konto.aufrufe["POST /equity/orders/market"] = 1
    assert p.stimmt("wie erwartet") and p.fehler == 0
    p.konto.aufrufe["POST /equity/orders/market"] = 2         # zählt auch, wenn die Order nie ankam oder abgelehnt wurde
    assert not p.stimmt("einmal zu viel bestellt") and p.fehler == 1 and "2 statt 1" in p.zeilen[-1], p.zeilen
    assert p.stimmt("danach wieder in Ordnung") and p.fehler == 1, "Derselbe Fehler soll nur einmal zählen"
    p.konto.bot[T] = 0.5
    zeit, gp.time = gp.time, types.SimpleNamespace(**{n: getattr(time, n) for n in dir(time) if n[0] != "_"} | {"sleep": lambda s: None})
    try:
        assert not p.stimmt("Journal passt nicht") and p.fehler == 2
    finally:
        gp.time = zeit
    print("OK 3: Eine Order zu viel und ein falsches Journal fallen auf, und zwar einmal")


def test_laeuft_nur_scheinbar():
    p = Regie()
    p.starten()
    assert p.laeuft()
    p.kein_handel(1, "gesund")
    assert p.fehler == 0, p.zeilen
    p.verhalten(steht=True)
    p.kein_handel(1, "der Bot-Thread hängt")
    assert p.fehler == 1, p.zeilen
    p.verhalten(fehler="KeyError")
    p.kein_handel(1, "jeder Durchlauf scheitert")
    assert p.fehler == 2 and "KeyError" in "".join(p.zeilen), p.zeilen
    p.verhalten(status="STOPPED")
    p.kein_handel(1, "er steht")
    assert p.fehler == 3, p.zeilen
    p.schluss()
    print("OK 4: RUNNING allein genügt nicht: hängt der Bot oder scheitert jeder Durchlauf, ist das ein Fehler")


def test_sauber_beendet():
    p = Regie()
    for raeumt_auf in (True, False):
        p.verhalten(raeumt_auf=raeumt_auf)
        p.starten()
        assert p.laeuft()
        p.sauber_beenden()
        assert p.fehler == int(not raeumt_auf), p.zeilen
    print("OK 5: „Sauber beendet“ gilt nur, wenn der Bot selbst sagt, dass keine Order mehr unterwegs ist")


def test_schlaf_abgebrochen():
    p = Regie()
    p.starten()
    assert p.laeuft()

    def abbruch(s):
        if s == 60:
            raise KeyboardInterrupt
        time.sleep(s)

    zeit, gp.time = gp.time, types.SimpleNamespace(**{n: getattr(time, n) for n in dir(time) if n[0] != "_"} | {"sleep": abbruch})
    try:
        p.schlaf(60)
        raise AssertionError("Strg+C kam nicht an")
    except KeyboardInterrupt:
        pass
    finally:
        gp.time = zeit
    assert p.laeuft(), "Das angehaltene Programm muss wieder laufen"
    p.schluss()
    print("OK 6: Strg+C während „Der Rechner schläft“ lässt kein angehaltenes Programm zurück")


def test_regie_weg():
    helfer = ("import sys, time; sys.path[:0] = [{0!r}, {1!r}]; from test_generalprobe_regie import Regie; p = Regie(); p.starten(); "
              "print(p.laeuft(), p.a.port, p.ordner, flush=True); time.sleep(60)").format(str(WURZEL), str(WURZEL / "tests"))
    regie = subprocess.Popen([sys.executable, "-W", "ignore", "-c", helfer], stdout=subprocess.PIPE, text=True)
    lief, port, ordner = regie.stdout.readline().split(maxsplit=2)
    assert lief == "True" and besetzt(int(port))
    regie.kill()
    regie.wait()
    weg = warte(lambda: not besetzt(int(port)))
    shutil.rmtree(ordner.strip(), ignore_errors=True)
    assert weg, "Die Regie ist weg, der Bot läuft allein weiter und hält den Port besetzt"
    print("OK 7: Endet die Regie hart, endet auch der Bot")


def test_umgebung_ohne_schluessel():
    fremd = {"T212_API_KEY": "echt", "T212_API_SECRET": "echt", "ENABLE_LIVE_TRADING": "true", "PUSH_URL": "https://x", "TWELVEDATA_API_KEY": "echt",
             "DASHBOARD_PASSWORD": "echt", "t212_irgendwas": "echt"}
    vorher = dict(os.environ)
    os.environ.update(fremd)
    try:
        env = Regie()._umgebung()
    finally:
        os.environ.clear()
        os.environ.update(vorher)
    assert "echt" not in env.values() and "https://x" not in env.values(), "Ein Schlüssel dieses Rechners käme beim Probe-Bot an"
    assert env["ENABLE_LIVE_TRADING"] == "false" and env["T212_ENVIRONMENT"] == "practice" and env["PROBE_BROKER"].startswith("http://127.0.0.1:")
    print("OK 8: Der Bot bekommt keinen Schlüssel dieses Rechners, und Live-Handel ist aus")


def test_sperre_und_popups():
    echt = socket.getaddrinfo
    bot.sperre_trading212()
    try:
        for host in ("live.trading212.com", "demo.trading212.com", b"LIVE.TRADING212.COM"):
            try:
                socket.getaddrinfo(host, 443)
                raise AssertionError(f"{host} ist erreichbar")
            except OSError as exc:
                assert "gesperrt" in str(exc), exc
        assert socket.getaddrinfo("127.0.0.1", 80)
    finally:
        socket.getaddrinfo = echt
    import app.notifications
    platform, app.notifications.platform = app.notifications.platform, types.SimpleNamespace(system=lambda: "Darwin")
    bot.keine_popups()
    try:
        assert app.notifications.platform.system() != "Darwin"
    finally:
        app.notifications.platform = platform
    print("OK 9: Trading 212 ist gesperrt, Popups auf dem Mac sind aus")


def test_heute_nicht_spielbar():
    p = Regie()
    p.starten()
    for ziel, spielbar in ((0.0, False), (0.04, False), (0.114, True)):      # bis zur Schwelle kauft der Bot nichts
        (p.daten / "etf_modus.json").write_text(json.dumps({"ziel": {gp.YAHOO: ziel}, "schwelle": 0.05, "grund": "Test"}), encoding="utf-8")
        assert p.will_kaufen() == spielbar, ziel
        if not spielbar:
            try:
                p.erster_kauf(5)
                raise AssertionError("Ohne Kauf gibt es nichts zu prüfen")
            except gp.NichtSpielbar as exc:
                p.nicht_spielbar = str(exc)
    assert p.fehler == 0 and p.abschluss() == 2, p.zeilen
    assert "Heute nicht spielbar" in (p.ordner / "bericht.md").read_text(encoding="utf-8")
    p.fehler = 1
    assert p.abschluss() == 1, "Ein Fehler geht vor"
    print("OK 10: Will die Taktik heute nicht kaufen, sagt die Probe das, statt „Alles in Ordnung“ zu melden")


def test_startzeit():
    kal = types.SimpleNamespace(xetra_offen=lambda tag: tag.weekday() < 5)
    p, jetzt = Regie(), time.time()
    samstag, montag = 1798297200.0, 1798470000.0              # 26.12.2026 und 28.12.2026, je 16:00 Uhr in Berlin
    for zeit, plan, ab, wort in ((samstag, "tag", "", "Börse zu"), (samstag, "tag", "17:00", "Börse zu"), (montag, "tag", "", "vor 9:10"),
                                 (montag, "tag", "09:30", "vor 9:10"), (samstag, "kurz", "", ""), (montag, "tag", "08:50", "wartet")):
        p.a = types.SimpleNamespace(plan=plan, ab=ab)
        versuch = {"zeit": zeit, "schlaf": 0}

        def schlafe(s):
            versuch["zeit"] += s
            versuch["schlaf"] += s

        class Datum(gp.dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return gp_dt.datetime.fromtimestamp(versuch["zeit"], tz)

        gp_time, gp_dt = gp.time, gp.dt
        gp.time = types.SimpleNamespace(time=lambda: versuch["zeit"], sleep=schlafe)
        gp.dt = types.SimpleNamespace(datetime=Datum, time=gp_dt.time, timedelta=gp_dt.timedelta)
        try:
            p._startzeit(kal)
            text = "wartet" if versuch["schlaf"] else ""
        except SystemExit as exc:
            text = str(exc)
        finally:
            gp.time, gp.dt = gp_time, gp_dt
        assert (wort in text) if wort else text == "", (plan, ab, text)
        if wort == "wartet":
            assert abs(versuch["schlaf"] - (16 * 3600 + 50 * 60)) < 2, versuch["schlaf"] / 3600
    assert time.time() - jetzt < 5
    print("OK 11: Der Plan „tag“ fängt nur an einem Handelstag und vor dem ersten Handel an, --ab wartet bis zum nächsten Morgen")


def test_spieltage():
    import pandas as pd
    tage = [gp.dt.date(2026, 12, n) for n in (14, 15, 16, 17, 18, 21, 22, 23, 28, 29)]
    kal = types.SimpleNamespace(letzter_handelstag_vor=lambda tag, s: max(t for t in tage if t < tag), xetra_offen=lambda tag: tag in tage)
    taktik = types.SimpleNamespace(schwelle=0.10, ziel=lambda schluss: ({gp.YAHOO: float(schluss["X"].iloc[-1])}, ""))      # Ziel = letzter Schluss davor

    def reihe(werte):
        return pd.Series(werte, index=pd.DatetimeIndex([pd.Timestamp(t, tz="Europe/Berlin") for t in tage]))

    ziel = reihe([0.3, 0.3, 0.3, 0.0, 0.3, 0.1, 0.3, 0.3, 0.3, 0.3])
    etf = reihe([90.0, 100, 100, 100, 100, 100, 100, 100, 100, 100])
    # Der 15. scheidet aus, weil der Kurs von heute zu weit neben dem Schluss davor liegt, der 18. und der 22., weil die Taktik nicht will
    erwartet = [16, 17, 21, 23, 28, 29]
    assert [t.day for t in gp.Probe._kauftage(tage[1:], kal, taktik, {"X": ziel, gp.YAHOO: etf}, 100.0)] == erwartet
    # Fehlt bei Yahoo der Schluss vom 22., geht der 23. nicht
    ohne = etf[[t.day != 22 for t in etf.index]]
    assert [t.day for t in gp.Probe._kauftage(tage[1:], kal, taktik, {"X": ziel, gp.YAHOO: ohne}, 100.0)] == [n for n in erwartet if n != 23]
    # Will die Taktik an weniger als drei Tagen kaufen, spielt die Probe mit der Ersatztaktik. Aber nur, wenn jede Fassung sie kennt und es hilft
    def nimm(will, kennen, etf_kurse, von="alt"):
        p = Regie()
        (p.bot_ordner / "settings.local.json").write_text('{"etf_taktik": "h1_bremse", "etf_einsatz_pct": 50}')
        p.a.von, p.a.stand, p.kurs = von, "neu", types.SimpleNamespace(wert=100.0)
        taktiken = {k: types.SimpleNamespace(key=k, signale=("X",), schwelle=0.10, ziel=lambda schluss, z=z: ({gp.YAHOO: z(schluss)}, ""))
                    for k, z in (("h1_bremse", lambda schluss: float(schluss["X"].iloc[-1])), (gp.ERSATZTAKTIK, lambda schluss: 1.0))}
        p._letzte_handelstage, p._kennt = (lambda kal: tage[1:]), (lambda stand, taktik: taktik == gp.ERSATZTAKTIK and stand in kennen)
        vorher, gp.tagesschluss = gp.tagesschluss, {"X": reihe(will), gp.YAHOO: etf_kurse}.get
        try:
            erg = p._waehle_tage(kal, types.SimpleNamespace(taktik=taktiken.get))
        finally:
            gp.tagesschluss = vorher
        ersetzt = p.eingestellt() == {"etf_taktik": gp.ERSATZTAKTIK, "etf_einsatz_pct": 50}
        assert ersetzt == bool(p.hinweis) and (ersetzt or p.eingestellt()["etf_taktik"] == "h1_bremse"), (p.eingestellt(), p.hinweis)
        return [t.day for t in erg], ersetzt

    nie, zweimal, fern = [0.0] * 10, [0.0] * 7 + [0.3, 0.3, 0.0], reihe([100.0] * 7 + [50, 50, 50])
    assert nimm([0.3] * 10, ("alt", "neu"), etf) == ([23, 28, 29], False), "die eigentliche Taktik kauft oft genug"
    assert nimm(zweimal, ("alt", "neu"), etf) == ([23, 28, 29], True), "zwei Tage sind zu wenig, sonst bliebe etwas ungeprüft"
    assert nimm(nie, ("alt", "neu"), etf) == ([23, 28, 29], True) and nimm(nie, ("neu",), etf, von="") == ([23, 28, 29], True)
    assert nimm(nie, ("neu",), etf) == ([], False) and nimm(zweimal, ("alt",), etf) == ([28, 29], False), "eine Fassung kennt sie nicht"
    assert nimm(zweimal, ("alt", "neu"), reihe([50.0] * 7 + [100, 100, 100])) == ([28, 29], False), "hilft nicht: An den anderen Tagen liegt der Kurs zu weit weg"
    assert nimm(nie, ("alt", "neu"), fern)[0] == [21, 22, 23], "auch die Ersatztaktik braucht Tage mit passendem Kurs"
    assert gp.Probe._kennt("HEAD", "h1_bremse") and not gp.Probe._kennt("HEAD", "gibt_es_nicht") and not gp.Probe._kennt("gibt-es-nicht", "h1_bremse")
    p = Regie()
    p.spieltage, p.tag, getan = [1], 0, []                    # nur ein Handelstag taugt: Die beiden gestörten Käufe fallen aus und stehen im Bericht
    for name in ("starten", "erster_kauf", "absturz", "einstellungen_speichern", "pause_ueberlebt_absturz", "schlaf", "ausfall", "mensch_kauft",
                 "mensch_verkauft", "kill", "sauber_beenden_und_neu", "wieder_an", "kein_handel", "feierabend"):
        setattr(p, name, lambda *a, _name=name, **k: getan.append((_name, k)))
    p.plan_kurz()
    assert len(p.ausgelassen) == 2 and [n for n, _ in getan].count("kill") == 1, getan
    assert p.abschluss() == 0 and "Nicht geprüft: Programm mitten im Kauf" in (p.ordner / "bericht.md").read_text(encoding="utf-8")
    p.spieltage, p.ausgelassen, getan[:] = [1, 2, 3], (), []

    def neu(*a, naechster_tag=False, **k):
        p.tag += naechster_tag

    p.sauber_beenden_und_neu = neu
    p.plan_kurz()
    assert not p.ausgelassen and p.tag == 2 and [n for n, _ in getan].count("kill") == 3, getan
    assert [k for n, k in getan if n == "wieder_an"] == [{"kauf": True, "absturz": True}, {"kauf": True, "antwort_weg": True}, {"kauf": False}], getan
    print("OK 12: Die Probe nimmt Handelstage, an denen die Taktik kaufen will, notfalls die Ersatztaktik. Fehlt ein Tag, steht das im Bericht")


@contextlib.contextmanager
def flott():
    """Die Regie sieht alle zwei Sekunden nach. Hier genügt ein Zehntel davon."""
    zeit, gp.time = gp.time, types.SimpleNamespace(**{n: getattr(time, n) for n in dir(time) if n[0] != "_"} | {"sleep": lambda s: time.sleep(min(s, 0.2))})
    try:
        yield
    finally:
        gp.time = zeit


def halter(p: Regie, stueck: float = 0.5, hoch: float = 1000.0) -> None:
    """Der Bot hält Stücke: Journal, Zustand, Not-Aus und Log, wie sie nach dem ersten Kauf aussehen"""
    db = sqlite3.connect(p.daten / "journal.db")
    db.execute("CREATE TABLE trades (id INTEGER PRIMARY KEY, ticker, quantity, entry_price, status, exit_price, pnl_abs, t212_entry_order_id)")
    db.execute("INSERT INTO trades VALUES (1, ?, ?, 100.0, 'open', NULL, NULL, '60300458162')", (T, stueck))
    db.commit()
    db.close()
    (p.daten / "etf_modus.json").write_text(json.dumps({"bestand": {T: stueck}, "tag": "2026-12-30", "ziel": {gp.YAHOO: 0.05}, "schwelle": 0.01, "erledigt": True}))
    (p.daten / "equity_guard.json").write_text(json.dumps({"peak": hoch, "halted": False, "last_equity": 1000.0}))
    (p.daten / "bot.log").write_text("2026-12-30 12:58:00,000 [WARNING] etf_modus: kommt vor\n")


def test_fassung_tauschen():
    p = Regie()
    (p.bot_ordner / "settings.local.json").write_text('{"etf_einsatz_pct": 10}')
    (p.bot_ordner / "app" / "alt").mkdir(parents=True)
    for alt in ("app/alt/weg.py", "weg.txt"):
        (p.bot_ordner / alt).write_text("gibt es im neuen Stand nicht mehr")
    name = p._auspacken("HEAD")
    assert name and "HEAD" not in name and (p.bot_ordner / "app" / "etf_modus.py").exists() and (p.bot_ordner / "run.py").exists()
    assert not (p.bot_ordner / "app" / "alt").exists() and not (p.bot_ordner / "weg.txt").exists(), "Vom alten Stand ist etwas übrig"
    assert (p.daten / "verhalten.json").exists() and (p.bot_ordner / "settings.local.json").read_text() == '{"etf_einsatz_pct": 10}'
    print("OK 13: Beim Wechsel der Fassung verschwindet der alte Code, data/ und die Einstellungen bleiben")


def test_wechsel():
    """Der Bot „nach dem Wechsel“ macht jeweils etwas falsch. Die Regie muss es merken."""
    def sql(befehl):
        def tu(p):
            db = sqlite3.connect(p.daten / "journal.db")
            db.execute(befehl)
            db.commit()
            db.close()
        return tu

    def schreib(name, text):
        return lambda p: (p.daten / name).write_text(text)

    def wache(**anders):
        return schreib("equity_guard.json", json.dumps({"peak": 1000.0, "halted": False, "last_equity": 1000.0} | anders))

    def bestellt(p):
        p.konto.aufrufe["POST /equity/orders/market"] += 1

    faelle = [("nichts", lambda p: None, 0, ""), ("eine neue Einstellung", lambda p: p.verhalten(raeumt_auf=True, einstellungen={"a": 1, "neu": 2}), 0, "kennt: neu"),
              ("der Kurs steigt", wache(peak=1003.0), 0, ""),
              ("Einstellung verstellt", lambda p: p.verhalten(raeumt_auf=True, einstellungen={"a": 5}), 1, "Einstellungen"),
              ("Kaufkurs verändert", sql("UPDATE trades SET entry_price = 90"), 1, "Journal"),
              ("Zustand vergessen", schreib("etf_modus.json", "{}"), 1, "Zustand"), ("Höchststand vergessen", wache(peak=900.0), 1, "Höchststand"),
              ("Not-Aus verschwunden", lambda p: (p.daten / "equity_guard.json").unlink(), 1, "Höchststand"),
              ("Höchststand höher als das Konto", wache(peak=1100.0), 1, "Höchststand"),
              ("das Prüfprogramm sagt nein", lambda p: pruefprogramm.write_text("import sys; sys.exit(1)"), 1, "Prüfprogramm"),
              ("Not-Aus", wache(halted=True), 1, "Not-Aus"), ("Kaufsperre", schreib("order_unklar.json", "{}"), 1, "Kaufsperre"),
              ("Fehler im Log", schreib("bot.log", "2026-12-30 13:00:00,000 [ERROR] etf_modus: neu\n"), 1, "Fehler im Log"), ("eine Order", bestellt, 1, "1 statt 0"),
              ("bleibt stehen", lambda p: p.verhalten(raeumt_auf=True, einstellungen={"a": 1}, status="STOPPED"), 2, "STOPPED")]
    p = Regie()
    warten, p.warte = p.warte, lambda was, bed, s, *w: warten(was, bed, min(s, 6), *w)
    p.konto.bot[T], p.kurs = 0.5, lambda titel: 100.0         # 1.000 Euro und ein halbes Stück zu 100
    pruefprogramm = p.bot_ordner / "server" / "uebung_status.py"
    pruefprogramm.parent.mkdir()
    p._auspacken, p._port_frei = (lambda stand: (tu(p), stand)[1]), lambda: None      # Windows braucht zwei Sekunden, um „der Port ist frei“ zu sagen
    for name, tu, fehler, wort in faelle:
        for x in ("journal.db", "order_unklar.json"):
            (p.daten / x).unlink(missing_ok=True)
        halter(p)
        pruefprogramm.write_text("import sys; sys.exit(0)")
        p.verhalten(raeumt_auf=True, einstellungen={"a": 1})
        p.fehler, p.soll, p.zeilen[:] = 0, 0, []
        p.konto.aufrufe.clear()
        p.starten()
        assert p.laeuft(), name
        with flott():
            p.wechsel("neu", sekunden=0.2)
        text = "\n".join(p.zeilen)
        assert p.fehler == fehler and wort in text, (name, p.fehler, text)
        p.beenden()
    p.verhalten(raeumt_auf=True, einstellungen={"a": 1})
    pruefprogramm.write_text("import sys; sys.exit(0)")
    p.starten()                                               # Vier Minuten geht alles gut, dann bleibt er stehen
    assert p.laeuft()
    tu, p.fehler, p.soll, stimmt = (lambda p: None), 0, p.bestellt(), p.stimmt
    p.stimmt = lambda was: (p.verhalten(raeumt_auf=True, einstellungen={"a": 1}, steht=True), stimmt(was))[1]
    with flott():
        p.wechsel("neu", sekunden=240)
    p.stimmt = stimmt
    assert p.fehler == 1 and "auch nach 240 Sekunden" in "\n".join(z for z in p.zeilen if "FEHLER" in z), p.zeilen
    p.beenden()
    p.verhalten(raeumt_auf=True, einstellungen={"a": 1})
    p.starten()                                               # Nach dem Kill-Switch muss er aus bleiben, auch in der anderen Fassung
    assert p.laeuft()
    tu, p.fehler, p.soll = (lambda p: None), 0, p.bestellt()
    with flott():
        p.wechsel("neu", "STOPPED", 0.2)
    assert p.fehler == 2, "Er läuft, obwohl er aus bleiben muss: " + str(p.zeilen)
    p.schluss()
    print(f"OK 14: Nach dem Wechsel der Fassung muss alles sein wie vorher: {len(faelle) - 2} Fehler gemerkt, 3 erlaubte Änderungen nicht")


def test_kopie_der_daten():
    quelle, p = Regie(), Regie()
    halter(quelle, 0.4)
    for name in ("konto.json", "konto.json.bak", "bot.log", "notifications.jsonl"):
        (quelle.daten / name).write_text("{}")
    shutil.rmtree(p.daten)
    p.kurs = p.konto.kurs = lambda titel: 200.0
    p._uebernehmen(quelle.daten)
    assert sorted(x.name for x in p.daten.iterdir()) == ["equity_guard.json", "etf_modus.json", "journal.db", "notifications.jsonl", "verhalten.json"]
    depot, geld = p.konto.get("/equity/portfolio", {}), p.konto.get("/equity/account/cash", {})
    assert [(z["ticker"], z["quantity"], z["averagePrice"]) for z in depot] == [(T, 0.4, 100.0)] and p.konto.mensch[T] == 0
    assert geld["total"] == 1000.0 and geld["free"] == 920.0, geld
    letzte = p.konto.get("/equity/history/orders", {"limit": ["50"]})["items"]
    assert [(z["order"]["id"], z["order"]["initiatedFrom"], z["fill"]["quantity"]) for z in letzte] == [(60300458162, "API", 0.4)]
    assert p.stimmt("Journal und Konto passen zusammen") and not p.bestellt()
    p.lade = lambda pfad: b"" if pfad == "/api/journal/export" else b"da"
    p.dashboard()
    assert p.fehler == 1, "Im Journal steht etwas, aber zum Herunterladen gibt es nichts"
    db = sqlite3.connect(p.daten / "journal.db")
    db.execute("DELETE FROM trades")
    db.commit()
    db.close()
    p.dashboard()
    assert p.fehler == 1, "Noch nie gehandelt, da gibt es auch nichts herunterzuladen"
    # Ungewöhnliche Daten: ein Kauf ohne Order-Nummer, dazu kein Not-Aus (so ist es gleich nach einer Freigabe) oder einer ohne letzten Kontostand
    db = sqlite3.connect(quelle.daten / "journal.db")
    db.execute("UPDATE trades SET t212_entry_order_id = NULL")
    db.commit()
    db.close()
    for wache, gesamt in ((None, 1080.0), ({"peak": 1005.0, "halted": False}, 1005.0)):
        (quelle.daten / "equity_guard.json").unlink(missing_ok=True)
        if wache:
            (quelle.daten / "equity_guard.json").write_text(json.dumps(wache))
        p = Regie()
        shutil.rmtree(p.daten)
        p.kurs = p.konto.kurs = lambda titel: 200.0
        p._uebernehmen(quelle.daten)
        assert p.konto.get("/equity/account/cash", {})["total"] == gesamt, (wache, p.konto.get("/equity/account/cash", {}))
        assert p.konto.get("/equity/portfolio", {})[0]["quantity"] == 0.4 and p.stimmt("Journal und Konto passen zusammen")
        assert [z["order"]["id"] for z in p.konto.get("/equity/history/orders", {"limit": ["50"]})["items"]] == [900_000_000]
    print("OK 15: Mit einer Kopie von data/ hat das nachgebaute Konto denselben Bestand und genauso viel Geld")


def test_weniger_einsatz():
    p = Regie()
    halter(p)
    p.kurs, p.konto.kurs = (lambda titel: 100.0), (lambda titel: 100.0)
    p.konto.bar = 950.0                                       # 0,5 Stück zu 100 Euro von zusammen 1.000 sind 5 %
    heute = f"{gp.dt.datetime.now(gp.BERLIN):%Y-%m-%d}"
    faelle = [(0.01, 0.01, 0.1, 0, 0, ""), (0.01, 0.01, 0.1, 0, 0, "schnell"),   # schnell: verkauft, bevor die Regie zum ersten Mal nachsieht
              (0.01, 0.01, 0.5, 2, 0, ""), (0.045, 0.045, 0.5, 0, 1, ""), (0.045, 0.045, 0.5, 1, 1, "verstellt"),
              (0.25, 0.05, 0.5, 1, 1, "rechnet mit dem alten Einsatz weiter"), (0.0, 0.0, 0.0, 0, 0, "will nichts mehr halten"),
              (0.0, 0.0, 0.001, 1, 0, "lässt einen Krümel liegen"), (0.0, 0.0, 0.5, 2, 0, "müsste alles verkaufen und tut nichts")]
    for ziel, gerechnet, bleibt, fehler, ausgelassen, wie in faelle:
        p.konto.bot[T], p.konto.bar, p.fehler, p.ausgelassen, p.soll = 0.5, 950.0, 0, (), p.bestellt()
        einst = p.bot_ordner / "settings.local.json"
        einst.write_text('{"strategy_mode": "etf", "etf_einsatz_pct": 50}')
        p.rechne_ziel = lambda prozent: gerechnet if prozent == 10 else 1.0
        p.http = lambda pfad: {"etf_einsatz_pct": 50} if wie == "verstellt" else json.loads(einst.read_text())

        def neuer_tag():
            (p.daten / "etf_modus.json").write_text(json.dumps({"tag": heute, "ziel": {gp.YAHOO: ziel}, "schwelle": 0.01, "erledigt": bleibt == 0.5}))
            if bleibt != 0.5:
                p.konto.aufrufe["POST /equity/orders/market"] += 1
                threading.Timer(1.0, verkauft).start() if wie != "schnell" else verkauft()

        def verkauft():
            p.konto.bar += (0.5 - bleibt) * 100
            p.konto.bot[T] = bleibt
            db = sqlite3.connect(p.daten / "journal.db")
            db.execute("UPDATE trades SET quantity = ?", (bleibt,))
            db.commit()
            db.close()
            (p.daten / "etf_modus.json").write_text(json.dumps({"tag": heute, "ziel": {gp.YAHOO: ziel}, "schwelle": 0.01, "erledigt": True}))

        p.ueber_nacht = neuer_tag                             # ohne Neustart, wie auf dem Server
        db = sqlite3.connect(p.daten / "journal.db")
        db.execute("UPDATE trades SET quantity = 0.5")
        db.commit()
        db.close()
        with flott():
            p.weniger_einsatz(10)
        assert json.loads(einst.read_text()) == {"strategy_mode": "etf", "etf_einsatz_pct": 10} and [x.name for x in p.bot_ordner.iterdir() if "neu" in x.name] == []
        assert p.fehler == fehler and len(p.ausgelassen) == ausgelassen, (ziel, bleibt, wie, p.fehler, p.zeilen)
    print("OK 16: Nach dem Senken des Einsatzes muss er gelten, auch beim Ziel. Genau ein Verkauf muss kommen, und der Anteil muss passen")


def test_rechnen_und_kaufen():
    """Was die Regie selbst rechnet: das Ziel für heute, den nächsten echten Handelstag, den Kauf nach dem Kill-Switch und die Preise im Journal"""
    import pandas as pd
    p = Regie()
    tage = pd.DatetimeIndex([pd.Timestamp(2026, 12, n, tz="America/New_York") for n in (28, 29, 30, 31)])
    p.schluss = {"X": pd.Series([0.1, 0.2, 0.3, 0.4], index=tage)}
    p.versatz = gp.dt.datetime(2026, 12, 31, 10, 2, tzinfo=gp.BERLIN).timestamp() - time.time()
    taktik = types.SimpleNamespace(signale=("X", "NEU"), ziel=lambda k: ({gp.YAHOO: float(k["X"].iloc[-1]) + len(k["NEU"])}, ""))
    fest = types.SimpleNamespace(signale=("X",), ziel=lambda k: ({gp.YAHOO: 1.0}, ""))
    frueher = types.SimpleNamespace(signale=("X",), ziel=lambda k: ({gp.YAHOO: 0.5}, ""))
    p._modul = lambda datei, stand="": types.SimpleNamespace(taktik={"h1_bremse": frueher if stand else taktik, gp.ERSATZTAKTIK: fest}.get)
    (p.bot_ordner / "settings.local.json").write_text('{"etf_taktik": "h1_bremse"}')
    vorher, gp.tagesschluss = gp.tagesschluss, lambda symbol: pd.Series([1.0], index=tage[:1])
    try:
        assert abs(p.rechne_ziel(10) - 0.13) < 1e-9, "Schluss vom 30.12. (0,3) plus ein Kurs des neuen Signals, davon 10 %"
        p.einstellen(etf_taktik=gp.ERSATZTAKTIK)
        assert abs(p.rechne_ziel(10) - 0.10) < 1e-9, "immer investiert, davon 10 %"

        # Die alte Fassung rechnet mit. Kommt sie auf etwas anderes, ist das ein Hinweis, kein Fehler. Kennt sie die Taktik nicht, geht es nicht
        def hinweise(taktik_jetzt, neu, plan="umstieg", kennt=True):
            p.a.plan, p.a.von, p._kennt, p.zeilen[:] = plan, "alt", (lambda stand, t: kennt and stand == "alt"), []
            p.einstellen(etf_taktik=taktik_jetzt)
            p.alte_formel(10, neu)
            return " ".join(p.zeilen)

        assert "käme für diesen Tag auf 5.00% statt 13.00%" in hinweise("h1_bremse", 0.13), p.zeilen
        assert not hinweise("h1_bremse", 0.05) and not hinweise(gp.ERSATZTAKTIK, 0.10), "beide gleich: kein Wort"
        assert not hinweise("h1_bremse", 0.13, kennt=False) and not hinweise("h1_bremse", 0.13, plan="kurz")
        assert "lässt sich nicht vergleichen" in hinweise("gibt_es_nicht", 0.13) and p.fehler == 0
    finally:
        gp.tagesschluss = vorher
    alt = gp.Probe._modul(types.SimpleNamespace(bot_ordner=p.bot_ordner, ordner=p.ordner), "app/strategy/etf_ziel.py", "HEAD")      # aus Git, im Ordner liegt nichts
    assert alt.taktik("h1_bremse").key == "h1_bremse" and not (p.bot_ordner / "app").exists()

    # Der nächste echte Handelstag: nur wenn gerade nirgends gehandelt wird und alle Schlusskurse da sind
    kal = gp.Probe._modul(types.SimpleNamespace(bot_ordner=WURZEL), "app/kalender.py")
    jetzt = {}

    class Datum(gp.dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return jetzt["zeit"].astimezone(tz)

    def kurse(xetra, usa):
        return {gp.YAHOO: pd.Series([1.0], index=[pd.Timestamp(xetra, tz="Europe/Berlin")]), "^NDX": pd.Series([1.0], index=[pd.Timestamp(usa, tz="America/New_York")])}

    gp_dt = gp.dt
    try:
        gp.dt = types.SimpleNamespace(datetime=Datum, date=gp_dt.date, time=gp_dt.time, timedelta=gp_dt.timedelta)
        for zeit, xetra, usa, tag in (("2026-12-31 23:10", "2026-12-30", "2026-12-31", "2027-01-04"),       # Xetra zu, USA fertig
                                      ("2026-12-31 21:00", "2026-12-30", "2026-12-31", None),               # in den USA läuft es noch
                                      ("2027-01-03 20:00", "2026-12-30", "2026-12-31", "2027-01-04"),       # Sonntagabend
                                      ("2027-01-04 07:00", "2026-12-30", "2026-12-31", "2027-01-04"),       # Montag früh: heute
                                      ("2027-01-04 10:00", "2027-01-04", "2026-12-31", None),
                                      ("2027-01-04 17:40", "2027-01-04", "2027-01-04", None),
                                      ("2027-01-04 22:20", "2027-01-04", "2027-01-04", "2027-01-05"),
                                      ("2027-01-04 22:20", "2027-01-04", "2026-12-31", None),               # Yahoo hat den Schluss aus den USA noch nicht
                                      ("2027-01-18 22:20", "2027-01-18", "2027-01-15", "2027-01-19")):      # Feiertag in den USA
            jetzt["zeit"] = gp_dt.datetime.fromisoformat(zeit).replace(tzinfo=gp.BERLIN)
            erg = gp.Probe._naechster_tag(kal, kurse(xetra, usa))
            assert str(erg) == str(tag), (zeit, erg, tag)
    finally:
        gp.dt = gp_dt

    # Der Kauf am Tag nach dem Kill-Switch trifft das Ziel, das die Regie gerechnet hat
    p = Regie()
    (p.bot_ordner / "settings.local.json").write_text('{"etf_einsatz_pct": 10}')
    p.kurs, p.rechne_ziel, getan = (lambda titel: 100.0), (lambda prozent: prozent / 1000), []
    p.sauber_beenden_und_neu = lambda soll, naechster_tag: getan.append((soll, naechster_tag, json.loads((p.bot_ordner / "settings.local.json").read_text())))
    p.wieder_an = lambda sekunden, kauf: getan.append(kauf)
    for stueck, bar, fehler in ((0.5, 950.0, 0), (0.0, 1000.0, 1), (0.6, 940.0, 1)):
        p.konto.bot[T], p.konto.bar, p.fehler, getan[:] = stueck, bar, 0, []
        p.mehr_einsatz(50)
        assert p.fehler == fehler and getan == [("STOPPED", True, {"etf_einsatz_pct": 50}), True], (stueck, p.fehler, getan)

    # Preise im Journal: ein Kauf in zwei Teilen verkauft. Ein halber Preis und ein vergessener Verkauf fallen auf
    def order(menge, kurs):
        return dict(herkunft="API", status="FILLED", menge=menge, voll=abs(menge), kurs=kurs)

    halter(p)
    p.konto.orders[:] = [order(0.5, 100.0), order(-0.2, 110.0), order(-0.3, 120.0), dict(order(5.0, 1.0), herkunft="IOS"), dict(order(7.0, 1.0), status="REJECTED")]
    for preise, fehler in (((110.0, 120.0), 0), ((110.05, 120.05), 0), ((110.0, 60.0), 1), ((110.0, None), 1)):
        db = sqlite3.connect(p.daten / "journal.db")
        db.execute("DELETE FROM trades")
        for i, (stueck, preis) in enumerate(zip((0.2, 0.3), preise)):
            db.execute("INSERT INTO trades VALUES (?, ?, ?, 100.0, ?, ?, NULL, '1')", (i, T, stueck, "closed" if preis else "open", preis))
        db.commit()
        db.close()
        p.fehler = 0
        p.preise_stimmen()
        assert p.fehler == fehler, (preise, p.zeilen[-1])
    print("OK 18: Die Regie rechnet Ziel, Kauf und Preise selbst nach und kennt den nächsten echten Handelstag")


UHRPROBE = """
import datetime, pathlib, sys, time, types
sys.path.insert(0, sys.argv[1])
from sim.generalprobe import bot
app = types.ModuleType("app")
app.time, app.datetime = time, datetime.datetime
sys.modules["app"] = app
datei = pathlib.Path(sys.argv[2])
vor = lambda: (app.time.time() - time.time(), app.datetime.now().timestamp() - time.time())
stimmt = lambda soll: all(abs(v - soll) < 1 for v in vor())
bot.verstelle_uhr(3600.0, str(datei))
assert stimmt(3600), vor()
datei.write_text("90000")
ende = time.monotonic() + 10
while not stimmt(90000) and time.monotonic() < ende:
    time.sleep(0.1)
assert stimmt(90000), vor()
datei.write_text("halb geschr")
time.sleep(1.2)
assert stimmt(90000), "Eine halb geschriebene Datei darf die Uhr nicht ändern"
"""


def test_tag_ohne_neustart():
    p = Regie()
    jetzt = gp.dt.datetime.now(gp.BERLIN)
    try:
        p.starten()
        assert p.laeuft() and float((p.ordner / "uhr.txt").read_text()) == 0.0
        p.spieltage, p.tag, starts = [jetzt, jetzt + gp.dt.timedelta(days=1)], 0, p.starts
        p.ueber_nacht()
        assert p.tag == 1 and p.starts == starts and p.status() == "RUNNING", "Der Bot läuft durch"
        assert abs(float((p.ordner / "uhr.txt").read_text()) - 86400) < 60 and abs(p.versatz - 86400) < 60
    finally:
        p.schluss()
    subprocess.run([sys.executable, "-c", UHRPROBE, str(WURZEL), str(p.ordner / "probe.txt")], check=True, timeout=60)
    print("OK 19: Der nächste Tag kommt auch ohne Neustart: Die Uhr des Bots springt, während er läuft")


def test_plan_umstieg():
    p, getan = Regie(), []
    for name in ("starten", "erster_kauf", "kein_handel", "wechsel", "kill", "preise_stimmen", "feierabend", "warte"):
        setattr(p, name, lambda *a, _name=name, **k: getan.append((_name, *a[:2], *k.values()) if _name == "wechsel" else (_name,)))

    def neuer_tag(name, bestand):
        def tu(prozent):
            getan.append((name, prozent))
            p.tag, p.konto.bot[T] = p.tag + 1, bestand
        return tu

    p.weniger_einsatz, p.mehr_einsatz = neuer_tag("weniger_einsatz", 0.0), neuer_tag("mehr_einsatz", 0.5)
    p.einstellen = lambda **werte: getan.append(("einstellen", werte))
    p.a.von, p.a.stand, p.a.daten = "alt", "neu", ""
    hin_und_her = [("wechsel", "neu", 240), ("wechsel", "alt"), ("wechsel", "neu")]
    aus = [("kill",), ("wechsel", "alt", "STOPPED"), ("wechsel", "neu", "STOPPED")]
    anfang, zurueck = [("starten",), ("erster_kauf",), *hin_und_her], [("weniger_einsatz", 10), *hin_und_her[1:]]
    ende, montag = [("preise_stimmen",), ("feierabend",)], gp.dt.datetime(2027, 1, 4, 10, 2, tzinfo=gp.BERLIN)
    for spieltage, morgen, erwartet, ausgelassen in (
            ([1, 2, 3], montag, [*anfang, *zurueck, *aus, ("mehr_einsatz", 50), ("einstellen", {"etf_taktik": "h1_bremse"}), ("weniger_einsatz", 10), ("kein_handel",), *ende], 0),
            ([1, 2, 3], None, [*anfang, *zurueck, *aus, ("mehr_einsatz", 50), *ende], 0),                  # die Kurse von heute stehen noch nicht fest
            ([1, 2], montag, [*anfang, *zurueck, *aus, *ende], 1),                                          # Tage, an denen die Taktik kaufen will, fehlen
            ([1], montag, [*anfang, *aus, *ende], 2)):
        getan[:], p.spieltage, p.tag, p.morgen, p.ausgelassen, p.konto.bot[T] = [], list(spieltage), 0, morgen, (), 0.0
        p.zeilen[:] = []
        p.plan_umstieg()
        assert getan == erwartet and len(p.ausgelassen) == ausgelassen, (spieltage, morgen, getan, p.ausgelassen)
        # update.sh sucht genau diesen Hinweis: Dann gilt ein grüner Lauf nicht für später
        hinweis = [z.split("| HINWEIS ")[1] for z in p.zeilen if "| HINWEIS " in z]
        assert [h.split(":")[0] for h in hinweis] == ["den nächsten echten Handelstag spielt die Probe diesmal nicht vor"] * (("weniger_einsatz", 10) not in erwartet[-4:]), hinweis
        assert not hinweis or ("hält gerade nichts" in hinweis[0]) == bool(morgen), hinweis
        assert p.spieltage == spieltage + [montag] * (("weniger_einsatz", 10) in erwartet[-4:]), p.spieltage
    for morgen, fehlt in ((montag, 0), (None, 1)):                # bis zum nächsten echten Handelstag galt die Ersatztaktik. Fehlt der, kam die eigentliche nie dran
        getan[:], p.spieltage, p.tag, p.morgen, p.ausgelassen, p.konto.bot[T], p.hinweis = [], [1, 2, 3], 0, morgen, (), 0.0, "Gespielt wird mit der Ersatztaktik"
        p.plan_umstieg()
        assert len(p.ausgelassen) == fehlt and all("h1_bremse" in was for was in p.ausgelassen), p.ausgelassen
    getan[:], p.spieltage, p.tag, p.morgen, p.ausgelassen, p.konto.bot[T], p.hinweis = [], [1, 2, 3], 0, montag, (), 0.0, ""
    p._kennt = lambda stand, taktik: (stand, taktik) == ("neu", gp.ERSATZTAKTIK)                            # kennt die neue Fassung „Halten“, gilt es einen Tag lang
    p.plan_umstieg()
    assert getan == [*anfang, *zurueck, *aus, ("einstellen", {"etf_taktik": gp.ERSATZTAKTIK}), ("mehr_einsatz", 50), ("einstellen", {"etf_taktik": "h1_bremse"}),
                     ("weniger_einsatz", 10), ("kein_handel",), *ende], getan
    getan[:], p.a.daten, p.ausgelassen = [], "ordner", ()
    p.plan_umstieg()
    assert getan == [("starten",), ("warte",), ("kein_handel",), *hin_und_her, ("feierabend",)] and not p.ausgelassen, getan
    vorher = sys.argv
    for falsch in (["--plan", "umstieg"], ["--von", "HEAD"], ["--plan", "kurz", "--daten", "x"], ["--plan", "tag", "--von", "HEAD", "--daten", "x"]):
        sys.argv = ["generalprobe", *falsch]
        try:
            gp.main()
            raise AssertionError(f"{falsch} darf nicht loslaufen")
        except SystemExit as exc:
            assert exc.code == 2, exc
        finally:
            sys.argv = vorher
    print("OK 17: Der Plan „umstieg“ geht vor, zurück und wieder vor, auch einen Tag später und nach dem Kill-Switch")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and (len(sys.argv) < 2 or name in sys.argv[1:]):
            test()
    print("ALLE TESTS BESTANDEN")
