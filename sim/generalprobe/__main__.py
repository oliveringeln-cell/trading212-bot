"""Generalprobe: das echte Programm im ETF-Modus gegen ein nachgebautes Trading 212, mit echten Kursen von Yahoo und in echter Zeit.

    python -m sim.generalprobe --stand HEAD --plan kurz      rund 55 Minuten, geht zu jeder Tageszeit (die Uhr des Bots wird verstellt)
    python -m sim.generalprobe --stand HEAD --plan tag       ein ganzer Handelstag in echter Zeit, morgens vor 9 Uhr starten
                                                             (oder am Abend davor mit --ab 08:50, dann wartet er so lange)

Was die Zufallstests nicht prüfen, prüft diese Probe: Programmstart, Dashboard, echte Verbindungen und Zeitgrenzen, der Kursabruf im
eigenen Prozess, Abbruch und Neustart des Programms. Sie braucht kein Konto und keinen Schlüssel, Trading 212 ist dabei gesperrt.
Ergebnis: data/generalprobe/<Zeit>/bericht.md, daneben der Ordner des Bots mit Log und Journal."""
from __future__ import annotations

import argparse
import datetime as dt
import html.parser
import io
import json
import os
import pathlib
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from zoneinfo import ZoneInfo

from sim.generalprobe import broker

WURZEL = pathlib.Path(__file__).resolve().parents[2]
BERLIN = ZoneInfo("Europe/Berlin")
TITEL, YAHOO = "SXRVd_EQ", "SXRV.DE"
EINSTELLUNGEN = {"strategy_mode": "etf", "etf_taktik": "h1_bremse", "etf_einsatz_pct": 50.0, "auto_start": True, "desktop_notifications_enabled": False}
WINDOWS = os.name == "nt"


class Kurs:
    """Der Kurs von SXRV wie bei Yahoo (rund 15 Minuten alt). Der Bot fragt dieselbe Quelle, deshalb passen beide zusammen."""

    def __init__(self):
        self.wert, self.zeit = 0.0, 0.0
        self._holen()
        threading.Thread(target=self._weiter, daemon=True).start()

    def _holen(self) -> None:
        import yfinance as yf
        for zeitraum, abstand in (("1d", "1m"), ("5d", "1d")):
            try:
                c = yf.Ticker(YAHOO).history(period=zeitraum, interval=abstand)["Close"].dropna()
                if len(c):
                    self.wert, self.zeit = float(c.iloc[-1]), time.time()
                    return
            except Exception as exc:                          # Yahoo antwortet nicht: Es gilt der letzte Kurs
                print("Kurs gerade nicht abrufbar:", type(exc).__name__, flush=True)
        if not self.wert:
            raise SystemExit(f"Yahoo liefert keinen Kurs für {YAHOO}, die Probe geht so nicht.")

    def _weiter(self) -> None:
        while True:
            time.sleep(120)
            self._holen()

    def __call__(self, titel: str) -> float:
        return round(self.wert, 2)


class Formular(html.parser.HTMLParser):
    """Liest aus der Seite des Dashboards die Felder des Formulars „Einstellungen“: {Name: (Art, erlaubte Werte einer Auswahl)}"""

    def __init__(self, seite: str):
        super().__init__()
        self.felder, self._drin, self._auswahl = {}, False, ""
        self.feed(seite)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self._drin = a.get("id") == "settings-form"
        elif self._drin and tag in ("input", "select") and a.get("name"):
            self.felder[a["name"]] = (a.get("type", "text") if tag == "input" else "auswahl", [])
            self._auswahl = a["name"] if tag == "select" else ""
        elif tag == "option" and self._auswahl:
            self.felder[self._auswahl][1].append(a.get("value"))

    def handle_endtag(self, tag):
        if tag == "form":
            self._drin = False
        elif tag == "select":
            self._auswahl = ""


class Probe:
    def __init__(self, a):
        self.a, self.python = a, a.python
        self.ordner = pathlib.Path(a.ziel or WURZEL / "data" / "generalprobe" / time.strftime("%Y-%m-%d_%H%M%S"))
        self.bot_ordner = self.ordner / "bot"
        self.daten = self.bot_ordner / "data"
        self.zeilen, self.fehler, self.starts, self.prozess = [], 0, 0, None
        self.soll_laufen = False
        self._auspacken()
        kal = self._kalender()
        self.spieltage = self._spieltage(kal) if a.plan == "kurz" else []
        self.versatz = self.spieltage[0].timestamp() - time.time() if self.spieltage else 0.0
        self.kurs = Kurs()
        self.konto = broker.Konto(a.bar, self.kurs, self.uhr, lambda t: self._boerse_offen(kal, t))
        self.server, self.adresse = broker.starte(self.konto)
        threading.Thread(target=self._aufpassen, daemon=True).start()

    # ---- Vorbereiten
    def _auspacken(self) -> None:
        """Der Bot bekommt einen eigenen Ordner mit genau dem Stand, der geprüft wird. Keine .env, kein altes Journal."""
        self.bot_ordner.mkdir(parents=True)
        self.stand = subprocess.run(["git", "-C", str(WURZEL), "rev-parse", "--short", self.a.stand], capture_output=True, text=True, check=True).stdout.strip()
        archiv = subprocess.run(["git", "-C", str(WURZEL), "archive", "--format=zip", self.a.stand], capture_output=True, check=True).stdout
        zipfile.ZipFile(io.BytesIO(archiv)).extractall(self.bot_ordner)
        (self.bot_ordner / "settings.local.json").write_text(json.dumps(EINSTELLUNGEN, indent=2), encoding="utf-8")
        if (self.bot_ordner / ".env").exists() or not (self.bot_ordner / "app" / "etf_modus.py").exists():
            raise SystemExit("Der Stand kennt den ETF-Modus nicht, oder eine .env liegt darin. Abgebrochen.")

    def _kalender(self):
        sys.path.insert(0, str(self.bot_ordner))
        from app import kalender                             # braucht nichts vom Rest des Bots
        sys.path.pop(0)
        return kalender

    @staticmethod
    def _boerse_offen(kal, t: float) -> bool:
        z = dt.datetime.fromtimestamp(t, BERLIN)
        return kal.xetra_offen(z.date()) and 540 <= z.hour * 60 + z.minute < kal.xetra_schluss(z.date())

    @staticmethod
    def _spieltage(kal) -> list[dt.datetime]:
        """Der Bot soll glauben, es sei 10:02 Uhr, erst am vorletzten und dann am letzten Handelstag. Für beide gibt es schon alle Schlusskurse
        der Tage davor."""
        jetzt = dt.datetime.now(BERLIN)
        tag, tage = jetzt.date(), []
        while len(tage) < 2:
            if kal.xetra_offen(tag) and (tag != jetzt.date() or jetzt.hour >= 10):
                tage.insert(0, dt.datetime.combine(tag, dt.time(10, 2), BERLIN))
            tag -= dt.timedelta(days=1)
        return tage

    def uhr(self) -> float:
        return time.time() + self.versatz

    # ---- Programm starten und beenden
    def _aufpassen(self) -> None:
        """Wie uebungsbot-starten.py und der Dienst auf dem Server: Endet das Programm von selbst, startet es nach 15 Sekunden wieder."""
        while True:
            time.sleep(1)
            if self.soll_laufen and self.prozess is not None and self.prozess.poll() is not None:
                self.sage(f"Programm beendet (Code {self.prozess.returncode}), Neustart in 15 s")
                time.sleep(15)
                if self.soll_laufen:
                    self._start()

    def _start(self) -> None:
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("T212_", "ENABLE_LIVE", "DASHBOARD_", "TWELVEDATA_", "PUSH_"))}
        env.update(T212_API_KEY="generalprobe", T212_API_SECRET="kein-echter-schluessel", T212_ENVIRONMENT="practice", ENABLE_LIVE_TRADING="false",
                   DASHBOARD_HOST="127.0.0.1", DASHBOARD_PORT=str(self.a.port), PROBE_BROKER=self.adresse, PROBE_VERSATZ=str(self.versatz),
                   PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        self.daten.mkdir(exist_ok=True)
        with open(self.daten / "konsole.log", "ab") as log:
            log.write(f"\n=== Start {self.starts + 1} um {time.strftime('%H:%M:%S')} ===\n".encode())
            log.flush()
            self.prozess = subprocess.Popen([self.python, "-W", "ignore", str(pathlib.Path(__file__).with_name("bot.py"))], cwd=self.bot_ordner, env=env,
                                            stdout=log, stderr=log, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0)
        self.starts += 1

    def starten(self) -> None:
        self.soll_laufen = True
        self._start()

    def abwuergen(self) -> None:
        """Wie ein Stromausfall: Das Programm endet mitten in der Arbeit. Danach startet es von selbst wieder."""
        self.prozess.kill()

    def beenden(self) -> float:
        """Sauber beenden (Strg+C bzw. Dienst gestoppt). Gibt die Dauer in Sekunden zurück."""
        self.soll_laufen, beginn = False, time.monotonic()
        self.prozess.send_signal(signal.CTRL_BREAK_EVENT if WINDOWS else signal.SIGTERM)
        try:
            self.prozess.wait(90)
        except subprocess.TimeoutExpired:
            self.prozess.kill()
        return time.monotonic() - beginn

    # ---- Nachsehen
    def http(self, pfad: str, inhalt: dict | None = None, warten: float = 15.0):
        daten = None if inhalt is None else json.dumps(inhalt).encode()
        anfrage = urllib.request.Request(f"http://127.0.0.1:{self.a.port}{pfad}", daten, {"Content-Type": "application/json"},
                                         method="GET" if inhalt is None else "POST")
        with urllib.request.urlopen(anfrage, timeout=warten) as antwort:
            return json.loads(antwort.read())

    def dashboard(self) -> None:
        """Jede Seite des Dashboards antwortet, auch im ETF-Modus."""
        kaputt = []
        for pfad in ("/", "/api/status", "/api/settings", "/api/watchlist", "/api/journal", "/api/stats", "/api/stats/detail", "/api/journal/export",
                     "/api/notifications", "/api/health"):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.a.port}{pfad}", timeout=15) as antwort:
                    if not antwort.read():
                        kaputt.append(f"{pfad} ist leer")
            except OSError as exc:
                kaputt.append(f"{pfad}: {exc}")
        self.pruefe("alle Seiten des Dashboards antworten", not kaputt, ", ".join(kaputt))

    def status(self) -> str:
        try:
            return str(self.http("/api/status")["status"])
        except (OSError, ValueError, KeyError):
            return "keine Antwort"

    def journal(self) -> float:
        """So viele Stück hält der Bot laut seinem Journal."""
        datei = self.daten / "journal.db"
        if not datei.exists():
            return 0.0
        with sqlite3.connect(f"file:{datei.as_posix()}?mode=ro", uri=True, timeout=5) as db:
            return float(db.execute("SELECT COALESCE(SUM(quantity), 0) FROM trades WHERE status = 'open'").fetchone()[0])

    def zustand(self) -> dict:
        try:
            return json.loads((self.daten / "etf_modus.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def meldungen(self, seit: int = 0) -> list[dict]:
        datei = self.daten / "notifications.jsonl"
        return [json.loads(z) for z in datei.read_text(encoding="utf-8").splitlines()][seit:] if datei.exists() else []

    def eigene(self, stueck: float) -> None:
        """Ein Mensch trägt seine eigenen Stücke ein."""
        datei = self.daten / "eigene_bestaende.json"
        datei.write_text(json.dumps({TITEL: stueck} if stueck else {}), encoding="utf-8")
        os.utime(datei, (self.uhr(), self.uhr()))

    # ---- Protokoll
    def sage(self, text: str) -> None:
        z = dt.datetime.fromtimestamp(self.uhr(), BERLIN)
        print(f"{z:%H:%M:%S}  {text}", flush=True)
        self.zeilen.append(f"{z:%d.%m. %H:%M:%S} | {text}")

    def pruefe(self, was: str, ok: bool, dazu: str = "") -> bool:
        self.fehler += not ok
        self.sage(f"{'OK    ' if ok else 'FEHLER'} {was}{': ' + dazu if dazu else ''}")
        return ok

    def warte(self, was: str, bedingung, sekunden: float) -> bool:
        ende, beginn = time.monotonic() + sekunden, time.monotonic()
        while time.monotonic() < ende:
            try:
                if bedingung():
                    return self.pruefe(was, True, f"nach {time.monotonic() - beginn:.0f} s")
            except (OSError, sqlite3.Error, ValueError):
                pass
            time.sleep(2)
        return self.pruefe(was, False, f"nach {sekunden:.0f} s noch nicht")

    def stimmt(self, was: str) -> bool:
        """Journal = Stücke, die dem Bot wirklich gehören. Bis zu 60 Sekunden Geduld, die Anzeige beim Broker hinkt nach."""
        for _ in range(30):
            j, b = self.journal(), self.konto.bot[TITEL]
            if abs(j - b) < 1e-6:
                return self.pruefe(was, True, f"Journal {j:g} = Konto {b:g}, Mensch {self.konto.mensch[TITEL]:g}")
            time.sleep(2)
        return self.pruefe(was, False, f"Journal {j:g}, Konto {b:g}, Mensch {self.konto.mensch[TITEL]:g}")

    def orders(self, herkunft: str = "API") -> list[dict]:
        return [o for o in self.konto.orders if o["herkunft"] == herkunft]

    # ---- Bausteine
    def erster_kauf(self, geduld: float) -> None:
        self.warte("Programm läuft, Dashboard antwortet", lambda: self.status() == "RUNNING", 120)
        self.warte("erster Kauf ausgeführt", lambda: self.konto.bot[TITEL] > 0, geduld)
        self.stimmt("Journal nach dem ersten Kauf")
        ziel = float((self.zustand().get("ziel") or {}).get(YAHOO) or 0.0)
        gesamt = self.konto.bar + self.konto.bot[TITEL] * self.kurs(TITEL)
        anteil = self.konto.bot[TITEL] * self.kurs(TITEL) / gesamt
        self.pruefe("Anteil trifft das Ziel", abs(anteil - ziel) < 0.01, f"{anteil:.1%} gekauft, Ziel {ziel:.1%}, {self.zustand().get('grund')}")
        self.pruefe("genau eine Order", len(self.orders()) == 1, ", ".join(f"{o['menge']:g} zu {o['kurs']}" for o in self.orders()))
        self.dashboard()

    def kein_handel(self, sekunden: float, was: str) -> None:
        vorher = len(self.orders())
        time.sleep(sekunden)
        self.pruefe(was, len(self.orders()) == vorher and self.status() == "RUNNING", f"{len(self.orders()) - vorher} neue Orders, Status {self.status()}")
        self.stimmt("Journal danach")

    def absturz(self, danach_s: float) -> None:
        self.sage("REGIE  Programm wird abgewürgt (wie Stromausfall)")
        n = self.starts
        self.abwuergen()
        self.warte("Programm ist von selbst wieder da", lambda: self.starts > n and self.status() == "RUNNING", 90)
        self.kein_handel(danach_s, "nach dem Neustart nichts doppelt gekauft")

    def pause_ueberlebt_absturz(self) -> None:
        self.sage("REGIE  Pause im Dashboard, dann wird das Programm abgewürgt")
        self.http("/api/pause", {})
        self.warte("Bot pausiert", lambda: self.status() == "PAUSED", 90)
        n = self.starts
        self.abwuergen()
        self.warte("nach dem Neustart immer noch pausiert", lambda: self.starts > n and self.status() == "PAUSED", 90)
        self.http("/api/resume", {})
        self.warte("Weiter gedrückt, Bot läuft", lambda: self.status() == "RUNNING", 90)

    def einstellungen_speichern(self) -> None:
        """Jemand drückt im Dashboard auf „Einstellungen speichern“, ohne etwas zu ändern. Gesendet wird genau das, was das Formular enthält.
        Kennt eine Auswahl den heutigen Wert nicht, schickt der Browser einen leeren: Dann ginge die Einstellung verloren."""
        vorher = self.http("/api/settings")
        with urllib.request.urlopen(f"http://127.0.0.1:{self.a.port}/", timeout=15) as antwort:
            felder = Formular(antwort.read().decode("utf-8")).felder
        gesendet, unbekannt = {}, []
        for name, (art, erlaubt) in felder.items():
            wert = vorher.get(name)
            if art == "auswahl" and str(wert) not in erlaubt:
                unbekannt.append(f"{name} = {wert}")
                wert = ""
            gesendet[name] = bool(wert) if art == "checkbox" else wert
        self.http("/api/settings", gesendet)
        nachher = self.http("/api/settings")
        anders = [f"{k}: {vorher.get(k)} -> {nachher.get(k)}" for k in sorted({*vorher, *nachher}) if vorher.get(k) != nachher.get(k)]
        self.pruefe("Einstellungen gespeichert, ohne etwas zu ändern: alles bleibt, wie es war", len(felder) > 10 and not anders and not unbekannt,
                    f"{len(felder)} Felder" + "".join(f", {x}" for x in (*unbekannt, *anders)))

    def schlaf(self, sekunden: float, danach_s: float = 100) -> None:
        """Der Rechner schläft: Das Programm steht still und macht danach weiter, als wäre nichts gewesen. Seine Verbindungen sind dann alt."""
        try:
            import psutil
        except ImportError:
            self.sage("AUS    „Der Rechner schläft“ übersprungen, psutil fehlt (pip install psutil)")
            return
        self.sage(f"REGIE  Der Rechner schläft {sekunden:.0f} s")
        haupt = psutil.Process(self.prozess.pid)
        alle = [haupt, *haupt.children(recursive=True)]      # unter Windows startet die venv das eigentliche Python als Kind
        for prozess in alle:
            prozess.suspend()
        time.sleep(sekunden)
        for prozess in alle:
            prozess.resume()
        self.kein_handel(danach_s, "nach dem Aufwachen läuft er normal weiter")

    def ausfall(self, art: str, sekunden: float, danach_s: float = 100) -> None:
        self.sage(f"REGIE  Trading 212 gestört ({art}) für {sekunden:.0f} s")
        self.konto.stoere(art, sekunden)
        time.sleep(sekunden)
        self.kein_handel(danach_s, f"nach der Störung „{art}“ läuft er normal weiter")

    def mensch_kauft(self, stueck: float) -> None:
        self.sage(f"REGIE  Ein Mensch kauft {stueck:g} Stück in der App und trägt sie nicht ein")
        n = len(self.meldungen())
        self.konto.mensch_handelt(TITEL, stueck)
        self.warte("Bot meldet unbekannte Stücke und sperrt Käufe", lambda: any("unbekannte Stücke" in m["title"] for m in self.meldungen(n))
                   and (self.daten / "order_unklar.json").exists(), 300)
        self.eigene(stueck)
        self.warte("eingetragen, Sperre ist von selbst weg", lambda: not (self.daten / "order_unklar.json").exists(), 300)
        self.stimmt("Journal danach")

    def mensch_verkauft(self, stueck: float) -> None:
        """Ein Mensch verkauft in der App Stücke, die der Bot gekauft hat. Hat er selbst keine, findet der Bot den Verkauf in der Order-Historie
        und trägt ihn aus. Hat er eigene, kann der Bot nicht wissen, wessen Stücke weg sind: Er fragt, und der Mensch gibt frei."""
        sperre, hat_eigene, n = self.daten / "order_unklar.json", self.konto.mensch[TITEL] > 0, len(self.meldungen())
        self.sage(f"REGIE  Ein Mensch verkauft {stueck:g} Stück des Bots in der App, {'er hat auch eigene' if hat_eigene else 'eigene hat er keine'}")
        self.konto.mensch[TITEL] = round(self.konto.mensch[TITEL] + stueck, 9)        # mensch_handelt nimmt zuerst seine eigenen
        self.konto.bot[TITEL] = round(self.konto.bot[TITEL] - stueck, 9)
        self.konto.mensch_handelt(TITEL, -stueck)

        def gemeldet(wort: str) -> bool:
            return any(wort in m["title"] for m in self.meldungen(n))

        if hat_eigene:
            self.warte("Bot fragt, wessen Stücke das waren, und sperrt Käufe", lambda: gemeldet("unklar") and sperre.exists(), 1200)
            sperre.unlink(missing_ok=True)                     # so gibt der Mensch frei
            self.warte("freigegeben, der Bot trägt sie aus", lambda: gemeldet("angepasst"), 300)
        else:
            self.warte("Bot findet den Verkauf, trägt ihn aus und sperrt Käufe", lambda: gemeldet("von Hand verkauft") and sperre.exists(), 900)
            sperre.unlink(missing_ok=True)
        self.stimmt("Journal danach")

    def kill(self) -> None:
        self.sage("REGIE  Kill-Switch im Dashboard")
        beginn, mensch = time.monotonic(), self.konto.mensch[TITEL]
        antwort = self.http("/api/kill", {"liquidate_all": False}, 240)
        self.pruefe("Kill-Switch antwortet", not antwort.get("errors"), f"nach {time.monotonic() - beginn:.0f} s, {antwort}")
        self.pruefe("alles vom Bot verkauft, nichts vom Menschen", self.konto.bot[TITEL] == 0 and self.konto.mensch[TITEL] == mensch,
                    f"Bot {self.konto.bot[TITEL]:g}, Mensch {self.konto.mensch[TITEL]:g} (vorher {mensch:g})")
        self.stimmt("Journal nach dem Kill-Switch")
        self.pruefe("Bot steht", self.status() == "STOPPED", self.status())

    def sauber_beenden_und_neu(self, soll: str, naechster_tag: bool = False) -> None:
        self.sage("REGIE  Programm sauber beenden und neu starten")
        dauer = self.beenden()
        self.pruefe("sauber beendet", dauer < 80, f"nach {dauer:.0f} s")
        if naechster_tag:
            self.versatz = self.spieltage[1].timestamp() - time.time()
            self.sage("REGIE  Das Programm war über Nacht aus, jetzt ist der nächste Handelstag")
        n = len(self.meldungen())
        self.starten()
        self.warte(f"nach dem Neustart: {soll}", lambda: self.status() == soll, 120)
        time.sleep(5)
        neu = [m["title"] for m in self.meldungen(n)]
        if soll == "STOPPED":
            self.pruefe("Bot bleibt aus und sagt es", any("bleibt nach dem Neustart aus" in t for t in neu), str(neu))

    def wieder_an(self, sekunden: float, kauf: bool, antwort_weg: bool = False) -> None:
        """Start im Dashboard. kauf: Heute ist noch nichts gehandelt, also genau ein Kauf. Sonst keiner, der nächste kommt erst morgen.
        antwort_weg: Die Order kommt an, aber die Antwort geht verloren. Der Bot muss sie in der Historie finden und darf nicht noch einmal kaufen."""
        self.sage("REGIE  Start im Dashboard" + (", die Antwort auf die nächste Order geht verloren" if antwort_weg else ""))
        vorher = len(self.orders())
        if antwort_weg:
            self.konto.stoere("antwort_weg", sekunden)
        self.http("/api/start", {})
        self.warte("Bot läuft wieder", lambda: self.status() == "RUNNING", 60)
        time.sleep(sekunden)
        neu = self.orders()[vorher:]
        self.pruefe("genau ein Kauf" if kauf else "heute kein zweiter Kauf", len(neu) == int(kauf),
                    f"{len(neu)} Orders, für heute {'fertig' if self.zustand().get('erledigt') else 'nicht fertig'}")
        self.stimmt("Journal danach")

    # ---- Pläne
    def plan_kurz(self) -> None:
        self.starten()
        self.erster_kauf(600)
        self.absturz(150)
        self.einstellungen_speichern()
        self.pause_ueberlebt_absturz()
        self.schlaf(150)
        self.ausfall("502", 90)
        self.ausfall("haengt", 60)
        self.ausfall("abriss", 60)
        self.ausfall("leer", 90)
        self.mensch_verkauft(0.01)
        self.mensch_kauft(0.05)
        self.mensch_verkauft(0.01)
        self.kill()
        self.sauber_beenden_und_neu("STOPPED", naechster_tag=True)
        self.wieder_an(300, kauf=True, antwort_weg=True)
        self.sauber_beenden_und_neu("RUNNING")
        self.kein_handel(150, "nach dem letzten Neustart nichts doppelt gekauft")
        self.dashboard()
        self.beenden()

    def plan_tag(self) -> None:
        """Ein Handelstag in echter Zeit. Zwischen den Störungen läuft er lange ungestört."""
        def bis(uhrzeit: str) -> None:
            ziel = dt.datetime.combine(dt.datetime.now(BERLIN).date(), dt.time.fromisoformat(uhrzeit), BERLIN).timestamp()
            while time.time() < ziel:
                time.sleep(min(30, max(0.5, ziel - time.time())))

        self.starten()
        self.warte("Programm läuft, Dashboard antwortet", lambda: self.status() == "RUNNING", 120)
        bis("09:14")
        self.pruefe("vor 9:15 Uhr kein Handel", not self.orders(), f"{len(self.orders())} Orders")
        self.erster_kauf(3600)
        self.kein_handel(1800, "eine halbe Stunde ungestört")
        self.absturz(600)
        self.einstellungen_speichern()
        self.pause_ueberlebt_absturz()
        self.schlaf(1200, 300)
        self.ausfall("502", 300, 300)
        self.ausfall("abriss", 600, 300)
        self.ausfall("leer", 300, 300)
        self.mensch_verkauft(0.01)
        self.mensch_kauft(0.05)
        self.mensch_verkauft(0.01)
        bis("12:30")
        self.stimmt("Journal am Mittag")
        self.kill()
        self.sauber_beenden_und_neu("STOPPED")
        self.wieder_an(900, kauf=False)
        self.sauber_beenden_und_neu("RUNNING")
        self.dashboard()
        bis("17:40" if self.a.bis_abend else "14:10")
        self.stimmt("Journal am Abend")
        self.pruefe("Bot läuft am Abend noch", self.status() == "RUNNING", self.status())
        self.beenden()

    # ---- Schluss
    def abschluss(self) -> int:
        self.soll_laufen = False
        if self.prozess is not None and self.prozess.poll() is None:
            self.prozess.kill()
        log = (self.daten / "bot.log").read_text(encoding="utf-8", errors="replace") if (self.daten / "bot.log").exists() else ""
        ausnahmen = log.count("Traceback (most recent call last)")
        spanne = max(time.monotonic() - self.beginn, 1.0) / 60
        z = [f"# Generalprobe, Plan {self.a.plan}", "", f"Bot-Stand `{self.stand}`, {self.starts} Programmstarts, {spanne:.0f} Minuten, "
             f"Uhr des Bots {self.versatz / 3600:+.1f} h, Startgeld {self.a.bar:.0f} € (nachgebaut), Kurs von {YAHOO} {self.kurs.wert:.2f} €.", "",
             f"**{'Alles in Ordnung' if not self.fehler else f'{self.fehler} Prüfungen mit Fehler'}**", "", "| Zeit | Ereignis |", "|---|---|"]
        z += [f"| {t} |" for t in self.zeilen]
        z += ["", "## Meldungen des Bots", *[f"- {m['title']}: {m['message']}" for m in self.meldungen()],
              "", "## Anfragen an Trading 212", *[f"- {k}: {n} ({n / spanne:.1f} je Minute)" + (f", davon {self.konto.zu_oft[k]} zu früh (429)" if self.konto.zu_oft[k] else "")
                                                  for k, n in self.konto.aufrufe.most_common()],
              "", f"Tracebacks im Log: {ausnahmen}"]
        (self.ordner / "bericht.md").write_text("\n".join(z) + "\n", encoding="utf-8")
        print(f"\n{'Alles in Ordnung' if not self.fehler else f'{self.fehler} FEHLER'}. Bericht: {self.ordner / 'bericht.md'}", flush=True)
        return 1 if self.fehler else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stand", default="HEAD", help="Commit oder Branch des Bots, der geprüft wird")
    ap.add_argument("--plan", choices=("kurz", "tag"), default="kurz")
    ap.add_argument("--bar", type=float, default=1000.0)
    ap.add_argument("--port", type=int, default=8020, help="Port für das Dashboard des Probe-Bots")
    ap.add_argument("--python", default=sys.executable, help="Python-Umgebung für den Bot, am besten dieselbe wie im Einsatz")
    ap.add_argument("--ziel", default="", help="Ordner für das Ergebnis")
    ap.add_argument("--bis-abend", action="store_true", help="Plan tag: bis nach Handelsschluss laufen lassen")
    ap.add_argument("--ab", default="", help="Uhrzeit, zu der es losgeht, zum Beispiel 08:50 (ist sie heute vorbei: morgen)")
    a = ap.parse_args()
    if a.ab:
        start = dt.datetime.combine(dt.datetime.now(BERLIN).date(), dt.time.fromisoformat(a.ab), BERLIN)
        start += dt.timedelta(days=start.timestamp() <= time.time())
        print(f"Warte bis {start:%d.%m. %H:%M} Uhr", flush=True)
        while time.time() < start.timestamp():
            time.sleep(min(60, max(0.5, start.timestamp() - time.time())))
    p = Probe(a)
    p.beginn = time.monotonic()
    p.sage(f"Generalprobe {p.stand}, Plan {p.a.plan}, Uhr des Bots {p.versatz / 3600:+.1f} h, Kurs {p.kurs.wert:.2f}")
    try:
        getattr(p, f"plan_{p.a.plan}")()
    except (KeyboardInterrupt, Exception) as exc:
        p.pruefe("Ablauf", False, f"abgebrochen: {type(exc).__name__}: {exc}")
    return p.abschluss()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
